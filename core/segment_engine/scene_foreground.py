"""Offline arbitration between an existing silhouette and a scene cutout."""

from pathlib import Path

import numpy as np
from PIL import Image


def perimeter_spread(rgba):
    """90th percentile of the largest channel deviation from the border median."""
    a = np.asarray(rgba)
    border = np.concatenate((a[0], a[-1], a[1:-1, 0], a[1:-1, -1]))[:, :3]
    return float(np.percentile(abs(border-np.median(border, axis=0)).max(axis=1), 90))


def recover_matte_edges(original, current):
    """Remove false white edges in a freshly cut, flat-background drawing.

    For a local straight colour edge C = a*F + (1-a)*B, the ratio of
    max-channel distances to the background estimates coverage. Only apply
    it on the outside of a strong stroke. Do not spill onto the inside of
    a white sleeve or recompute alpha supplied by the artist.
    """
    import cv2
    source = np.asarray(original.convert("RGBA"))
    if (source[..., 3].min() < 250 or perimeter_spread(source) > 12
            or original.size != current.size):
        return current, {}
    edge = np.concatenate((source[0], source[-1], source[1:-1, 0], source[1:-1, -1]))
    bg = np.median(edge[:, :3], axis=0).astype(np.float32)
    if bg.min() < 185:
        return current, {}
    data = np.array(current.convert("RGBA"))
    visible = data[..., 3] > 8
    if not (.012 < visible.mean() < .94):
        return current, {}
    # Work in narrow bands. Do not assume pixels hidden by an authored
    # alpha channel contain the background colour.
    rgb = source[..., :3].astype(np.float32)
    distance = np.max(np.abs(rgb-bg), axis=2)
    reach = cv2.distanceTransform(visible.astype(np.uint8), cv2.DIST_L2, 5)
    candidates = visible & (reach <= 2.3)
    continuation = cv2.dilate(np.uint8(visible), np.ones((5, 5), np.uint8)) > 0
    ink = (distance > 62) & continuation
    # Closing and opening a silhouette can cut off tapered line endings.
    # Restore only strokes that touch the interior, never an isolated dot.
    count, labels = cv2.connectedComponents(ink.astype(np.uint8))
    supported = np.zeros(count, bool)
    supported[np.unique(labels[ink & visible])] = True
    extra = ~visible & ink & supported[labels]
    band = candidates | extra
    reference = cv2.dilate(distance, np.ones((3, 3), np.uint8))
    band &= (reference > 58) | (distance < 13)
    if not band.any():
        return current, {}
    ratio = np.clip(distance[band]/np.maximum(reference[band], 1), 0, 1)
    # A thin dark boundary already carries alpha in its RGB signal.
    # A flat solid stroke should be opaque, even on a blurred silhouette.
    ratio[distance[band] < 14] = 0
    ratio[distance[band] > 210] = 1
    ratio[ratio > .92] = 1
    data[band, 3] = np.rint(255*ratio).astype(np.uint8)
    color = bg + (rgb[band]-bg)/np.maximum(.14, ratio[:, None])
    data[band, :3] = np.rint(color.clip(0, 255)).astype(np.uint8)
    return Image.fromarray(data), {
        "edge_pixels": int(band.sum()), "restored": int(extra.sum()),
        "removed": int((visible & (data[..., 3] <= 8)).sum()),
    }


def _clipped_edges(fg):
    edges = []
    for name, line in (("top", fg[0]), ("bottom", fg[-1]),
                       ("left", fg[:, 0]), ("right", fg[:, -1])):
        spans = np.flatnonzero(np.diff(np.r_[0, line, 0])).reshape(-1, 2)
        if len(spans) and np.max(spans[:, 1]-spans[:, 0]) >= max(5, .045*len(line)):
            edges.append(name)
    return edges


def _local_mask(original):
    """Use local files only. Never trigger a model download or load a second model."""
    from .isnet_onnx import OnnxForegroundModel, default_search_dirs, find_model

    roots = [path for d in default_search_dirs() for path in (Path(d)/"rembg", Path(d))]
    path = find_model(roots)
    if path is None:
        return None, ""
    model = OnnxForegroundModel(path, providers=["CPUExecutionProvider"], single_thread=True)
    return model.predict(original), path.name


def _evidence(fg, contrast):
    import cv2

    count = int(fg.sum())
    if not count:
        return {"area": 0, "supported": 0., "dominant": 0., "roughness": 0.}
    binary = fg.astype(np.uint8)
    _, _, stats, _ = cv2.connectedComponentsWithStats(binary)
    rim = cv2.morphologyEx(binary, cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8)) > 0
    return {
        "area": count,
        "supported": round(float((contrast[rim] >= 55).mean()), 4) if rim.any() else 0.,
        "dominant": round(float(stats[1:, cv2.CC_STAT_AREA].max()/count), 4),
        "roughness": round(float(rim.sum()/np.sqrt(count)), 3),
    }


def _choose(original, old, candidate, info):
    """Require a coherent subject and visual support for changing its outline."""
    import cv2

    if candidate.shape != old.shape or not .02 <= candidate.mean() <= .92:
        return "uncertain"
    gray = cv2.cvtColor(np.asarray(original), cv2.COLOR_RGBA2GRAY)
    kernel = np.ones((3, 3), np.uint8)
    # Evaluate both silhouettes on the *same* source pixels. A one-pixel
    # registration tolerance avoids penalising an anti-aliased ink contour.
    contrast = cv2.dilate(cv2.morphologyEx(gray, cv2.MORPH_GRADIENT, kernel), kernel)
    base = _evidence(old, contrast)
    learned = _evidence(candidate, contrast)
    overlap = int((candidate & old).sum())
    iou = overlap / (base["area"]+learned["area"]-overlap)
    info.update(silhouette=base, candidate=learned, agreement_iou=round(iou, 4))
    if iou > .92:
        return "agree"
    if (learned["dominant"] < .78 or learned["supported"] < .42
            or overlap < .16*min(learned["area"], base["area"])):
        return "uncertain"
    improvement = learned["supported"]-base["supported"]
    smoother = learned["roughness"] <= .86*base["roughness"]
    if improvement >= .04 or (smoother and improvement >= -.025):
        return "local_model"
    return "uncertain"


def scene_foreground(original, current, *, transparent=False):
    """Return an RGBA cutout plus a separate whole-character review decision.

    A cutout can be good even when the source doesn't contain the entire
    character. Keep it editable and flag the missing context for delivery.
    """
    import cv2

    info = {"method": "source_alpha" if transparent else "silhouette", "reason": ""}
    spread = perimeter_spread(original)
    info["border_spread"] = round(spread, 2)
    mask = np.asarray(current.getchannel("A")) > 128
    if not transparent and min(original.size) >= 64 and spread > 48:
        try:
            candidate, name = _local_mask(original)
            if candidate is None:
                decision = "missing"
            else:
                info["candidate_name"] = name
                decision = _choose(original, mask, candidate, info)
        except Exception as exc:
            decision = "unavailable"
            info["error_type"] = type(exc).__name__
        info["decision"] = decision
        if decision == "local_model":
            # Feather towards the inside only. Outside pixels in a forest or
            # street image carry real texture, not a removable constant matte.
            mask = candidate
            data = np.array(original)
            soft = cv2.GaussianBlur(mask.astype(np.uint8)*255, (3, 3), .7)
            data[..., 3] = np.where(mask, np.minimum(data[..., 3], soft), 0)
            current = Image.fromarray(data)
            info["method"] = "local_onnx"
        elif decision != "agree":
            info["reason"] = {
                "missing": "背景复杂，未找到本地前景模型。请先检查人物轮廓或改用透明底原图。",
                "unavailable": "背景复杂，本地前景模型无法运行。请检查人物轮廓或改用透明底原图。",
                "uncertain": "不同抠图结果的轮廓差异较大，请先检查人物和背景的边界。",
            }[decision]
    edges = _clipped_edges(mask)
    if edges:
        names = {"top": "上", "bottom": "下", "left": "左", "right": "右"}
        where = "、".join(names[n] for n in edges)
        info["reason"] += f"人物紧贴画布{where}边，可能被裁切。制作全身模型前请换用完整立绘。"
    if not mask.any():
        info["reason"] = "没有找到可见人物，请更换立绘或检查透明度。"
    info.update(clipped_edges=edges, review_required=bool(info["reason"]))
    return current, info


def recover_truncated_clothing(parts, rgba, foreground):
    """Keep a continuous, clipped coat from producing stray feet and tails.

    Clipping alone is insufficient. Require a broad single run along the
    bottom edge and direct support from the surrounding garment. A protrusion
    with a separate outline, or an accessory adjacent to the hands, stays put.
    """
    import cv2

    if ("bottom" not in foreground["clipped_edges"] or "clothes_bottom" not in parts
            or foreground.get("decision") != "local_model"):
        return parts
    fg = rgba[..., 3] > 128
    h, w = fg.shape
    runs = np.flatnonzero(np.diff(np.r_[0, fg[-1], 0])).reshape(-1, 2)
    cloth = parts["clothes_bottom"]
    if (len(runs) != 1 or fg[-1].sum() < max(24, w*.13)
            or cloth[-1].sum() < .56*fg[-1].sum() or cloth.sum() < .22*fg.sum()):
        return parts

    out = dict(parts)
    recovered = {}
    kernel = np.ones((3, 3), np.uint8)
    for key in ("tail", "legwear", "footwear", "hands"):
        mask = parts.get(key)
        if mask is None or not mask.any():
            continue
        rows = np.nonzero(mask)[0]
        size = rows.size
        span = int(np.ptp(rows))+1
        if rows.min() < .65*h or size > .22*cloth.sum():
            continue
        edge = (cv2.dilate(mask.astype(np.uint8), kernel) > 0) & ~mask
        contact = edge & cloth
        if not contact.any() or (edge & fg & ~cloth).sum() > .08*contact.sum():
            continue
        if key == "tail":
            # A real independent appendage is rarely flush with a matching
            # fabric down nearly its full length, right to the cropped edge.
            if (not mask[-1].any() or contact.any(axis=1).sum() < .82*span
                    or mask[-1].sum() > .35*fg[-1].sum()):
                continue
            shade = np.median(rgba[mask, :3], axis=0)
            nearby = np.median(rgba[contact, :3], axis=0)
            if np.linalg.norm(shade-nearby) > 42:
                continue
        elif (size > .018*cloth.sum() or (edge & ~fg).sum() > .10*contact.sum()
              or (key == "hands" and (size > .003*cloth.sum() or span > .025*h))):
            continue
        cloth = cloth | mask
        out.pop(key)
        recovered[key] = int(size)
    if recovered:
        out["clothes_bottom"] = cloth
        foreground["garment_recovered_px"] = recovered
    return out
