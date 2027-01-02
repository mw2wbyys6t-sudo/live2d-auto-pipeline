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


def _upper_recovery(old, candidate, info):
    """A compact, connected crown above a shared torso and a rejected
    border-wide floor are independent evidence. Do not reward a taller
    silhouette alone: a false-positive light or prop is often detached.
    """
    import cv2
    h, w = old.shape
    if min(h, w) < 90 or not old.any() or not candidate.any():
        return False
    first = lambda m: int(np.flatnonzero(m.sum(axis=1) >= max(3, w * .025))[0]) if (
        m.sum(axis=1) >= max(3, w * .025)).any() else h
    top, prior = first(candidate), first(old)
    if not .045*h <= prior-top <= .31*h or prior > .45*h:
        return False
    # Large surfaces that reach both outer sides low in the frame.
    old_rows = old[round(.72*h):].mean(axis=1)
    candidate_rows = candidate[round(.72*h):].mean(axis=1)
    floor = (old_rows > .72) & (candidate_rows < .6*old_rows)
    if floor.sum() < .027*h:
        return False
    _, labels, stats, _ = cv2.connectedComponentsWithStats(candidate.astype(np.uint8))
    main = labels == 1 + np.argmax(stats[1:, cv2.CC_STAT_AREA])
    upper = main[top:prior]
    y, x = np.nonzero(upper)
    if len(x) < .003*h*w or not .05*w < np.ptp(x) < .62*w:
        return False
    midline = float(np.median(x))
    band = max(1, int((prior-top)*.22))
    # The neck must touch both silhouettes, inside the new upper component.
    shared = (main & old)[prior:prior+band]
    common = np.where(shared)[1]
    if len(common) < band * .015*w or abs(float(np.median(common))-midline) > .14*w:
        return False
    info["upper_recovery"] = {"added_rows": prior-top, "removed_floor_rows": int(floor.sum()),
                              "connection_pixels": len(common)}
    return True


def _border_loss(original, current):
    """A dominant matte and a contrasting boundary run hidden by a border
    palette are independent indications of a cropped garment or limb.
    """
    import cv2
    rgba = np.asarray(original)
    border = np.concatenate((rgba[0], rgba[-1], rgba[1:-1, 0], rgba[1:-1, -1]))[:, :3]
    matte = np.median(border, axis=0)
    if (np.abs(border - matte).max(1) < 18).mean() < .58:
        return False
    for edge, keep in ((rgba[0], current[0]), (rgba[-1], current[-1]),
                       (rgba[:, 0], current[:, 0]), (rgba[:, -1], current[:, -1])):
        lost = (~keep & (np.abs(edge[:, :3] - matte).max(1) > 46)).astype(np.uint8)
        if lost.sum() < max(6, .055 * len(edge)):
            continue
        width = max(5, round(.028 * len(edge)))
        if cv2.erode(lost[None, :], np.ones((1, width), np.uint8)).any():
            return True
    return False


def _margin_recovery(old, candidate, info):
    """Require a visible bridge to the original subject, not just new
    pixels near a border. Leave disconnected props and noise out of the
    proposed body; they are recoverable from the retained original.
    """
    import cv2
    if not old.any() or not candidate.any() or old.shape != candidate.shape:
        return None
    _, ids, stats, _ = cv2.connectedComponentsWithStats(candidate.astype(np.uint8))
    tally = np.bincount(ids[old].ravel(), minlength=len(stats))
    k = 1 + int(tally[1:].argmax())
    if tally[k] < .89 * old.sum() or tally[k] < .47 * stats[k, cv2.CC_STAT_AREA]:
        return None
    subject = ids == k
    add = subject & ~old
    radius = max(2, round(.026 * min(old.shape)))
    core = cv2.erode(np.uint8(add), np.ones((radius, radius), np.uint8))
    if not core.any() or add.sum() < old.sum() * .018:
        return None
    _, labels, stats, _ = cv2.connectedComponentsWithStats(add.astype(np.uint8))
    # Retain a component only when it adds a substantial missing edge,
    # reaches inward continuously and is supported at the cut surface.
    inner = (cv2.dilate(np.uint8(old & subject), np.ones((5, 5), np.uint8)) > 0) & add
    supported = np.bincount(labels[inner], minlength=len(stats))
    solid = np.bincount(labels[core > 0], minlength=len(stats))
    supported = (supported >= 2 * radius) & (solid >= radius ** 2)
    supported[0] = False
    valid = supported[labels]
    if not _clipped_edges(valid):
        return None
    omitted = int((candidate & ~subject).sum())
    info["boundary_recovery"] = {"restored": int(add.sum()), "detached": omitted,
                                  "supported": int(valid.sum())}
    return subject


def _multiple_figures(fg):
    """Look for *both* sustained separate crowns and several leg columns.
    Wide hats, ears and trailing ribbons alone are not convincing evidence.
    """
    if not fg.any():
        return False
    rows = np.flatnonzero(fg.any(axis=1))
    cols = np.flatnonzero(fg.any(axis=0))
    if len(rows)<120 or len(cols)<100:
        return False
    crop = fg[rows[0]:rows[-1]+1, cols[0]:cols[-1]+1]
    h,w = crop.shape
    if w < .48*h:
        return False

    def runs(line, relative):
        spans = np.flatnonzero(np.diff(np.r_[0, line, 0])).reshape(-1, 2)
        return spans[(spans[:,1]-spans[:,0])>=max(4,relative*w)]

    upper = lower = 0
    for row in crop[round(h*.02):round(h*.2)]:
        spans = runs(row, .082)
        if len(spans)>=2 and spans[-1].mean()-spans[0].mean()>.29*w:
            upper += 1
    if upper < max(5, .04*h):
        return False
    for row in crop[round(h*.58):round(h*.94)]:
        spans = runs(row, .052)
        if len(spans)>=4 and spans[-1].mean()-spans[0].mean()>.49*w:
            lower += 1
    return lower>=max(5,.064*h)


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
    if (learned["dominant"] >= .95 and learned["supported"] >= .68 and improvement >= -.04
            and iou >= .48 and learned["roughness"] < base["roughness"]
            and _upper_recovery(old, candidate, info)):
        return "local_model"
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
    missing_border = not transparent and min(original.size) >= 64 and _border_loss(original, mask)
    if not transparent and min(original.size) >= 64 and (spread > 48 or missing_border):
        try:
            candidate, name = _local_mask(original)
            if candidate is None:
                decision = "missing"
            else:
                info["candidate_name"] = name
                decision = _choose(original, mask, candidate, info)
                if missing_border:
                    subject = _margin_recovery(mask, candidate, info)
                    if subject is not None:
                        candidate, decision = subject, "local_model"
                    elif spread <= 48 and decision != "agree":
                        # A perimeter hint alone must never replace a clean drawing.
                        decision = "uncertain"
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
    if _multiple_figures(mask):
        info["multiple_figures"] = True
        info["reason"] += "画面可能有多个相连的人物，请用原画编辑器圈出要制作的角色。"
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
