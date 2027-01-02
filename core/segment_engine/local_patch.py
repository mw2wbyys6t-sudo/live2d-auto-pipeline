"""Local inpainting for the manual layer editor. Input and output are PNGs."""
import base64
import io

import cv2
import numpy as np
from PIL import Image

from .amodal import AmodalCompleter
from .inference_guard import inference_slot


def decode(data, mode):
    prefix = "data:image/png;base64,"
    if not data.startswith(prefix):
        raise ValueError("PNG 格式不正确")
    with Image.open(io.BytesIO(base64.b64decode(data[len(prefix):], validate=True))) as im:
        if im.format != "PNG" or im.width * im.height > 16777216:
            raise ValueError("PNG 格式或尺寸不正确")
        return np.array(im.convert(mode))


def encode(pixels):
    stream = io.BytesIO()
    Image.fromarray(pixels).save(stream, format="PNG")
    return "data:image/png;base64," + base64.b64encode(stream.getvalue()).decode("ascii")


def _seam(rgb, known, target):
    # Estimate a colour residual only at a boundary shared with this layer.
    # Neither transparent pixels nor the potential foreground occluder vote.
    weights = known.astype(np.float32)
    count = cv2.boxFilter(weights, -1, (3, 3), normalize=False, borderType=cv2.BORDER_CONSTANT)
    seam = target & (count > 0)
    total = cv2.boxFilter(rgb * weights[..., None], -1, (3, 3), normalize=False,
                          borderType=cv2.BORDER_CONSTANT)
    return seam, total[seam] / count[seam, None] - rgb[seam]


def _match_colour(rgb, known, target):
    # Shift smooth colour channels, then feather the residual towards the
    # interior. Preserve the model's high-frequency lines inside the hole.
    seam, delta = _seam(rgb, known, target)
    if len(delta) < 4:
        return rgb
    offset = np.clip(np.median(delta, axis=0), -24, 24)
    spread = np.median(np.abs(delta - offset), axis=0)
    offset *= np.clip(1 - spread / 20, 0, 1)
    residual = np.zeros(rgb.shape, np.float32)
    residual[seam] = np.clip(delta - offset, -48, 48)
    den = cv2.GaussianBlur(seam.astype(np.float32), (0, 0), 1.6)
    weighted = cv2.GaussianBlur(residual, (0, 0), 1.6)
    blend = weighted[target] / np.maximum(den[target, None], .18)
    out = rgb.copy()
    out[target] = np.clip(np.rint(rgb[target] + offset + .8 * blend), 0, 255)
    return out


def _measure(rgb, known, target):
    evidence = AmodalCompleter.content_evidence(rgb, known, target)
    return {"score": evidence["content_score"], "semantic_flags": evidence["semantic_flags"],
            "boundary_rgb_mae": AmodalCompleter._boundary_rgb_mae(rgb, known, target),
            "evidence": evidence}


def _rank(info):
    # Prefer continuity among candidates with comparable content scores.
    score, mae = info["score"], info["boundary_rgb_mae"]
    return (score if score is not None else -1, -mae if mae is not None else -256)


def _risk(rgb, known, target, disagreement):
    # This is a review aid, not a probability or a correctness guarantee.
    seam, delta = _seam(rgb, known, target)
    broken = np.zeros_like(target, np.uint8)
    broken[seam] = np.abs(delta).mean(axis=1) > AmodalCompleter.BOUNDARY_TOLERANCE
    distance = cv2.distanceTransform((~known).astype(np.uint8), cv2.DIST_L2, 5)
    unsupported = distance > max(8, min(32, max(cv2.boundingRect(target.astype(np.uint8))[2:]) * .3))
    return target & (unsupported | (cv2.dilate(broken, np.ones((3, 3), np.uint8)) > 0) | disagreement)


@inference_slot()
def repair(image, selection, part="", strategy="auto", context="", prompt="", seed=19,
           candidate_count=1, compact=False):
    if strategy not in ("auto", "lama", "classical", "sd15"):
        raise ValueError("未知的补画模式")
    if type(candidate_count) is not int or not 1 <= candidate_count <= (3 if strategy == "sd15" else 1):
        raise ValueError("SD 1.5 支持 1 到 3 张候选，其余模式仅支持 1 张")
    layer = decode(image, "RGBA")
    mask = decode(selection, "L") >= 128
    if mask.shape != layer.shape[:2] or not mask.any():
        raise ValueError("请先绘制要重画的区域")
    h, w = mask.shape
    x, y, bw, bh = cv2.boundingRect(mask.astype(np.uint8))
    pad = max(32, min(192, max(bw, bh)))
    left, top = max(0, x-pad), max(0, y-pad)
    box = np.s_[top:min(h,y+bh+pad), left:min(w,x+bw+pad)]
    inner = np.s_[y-top:y-top+bh, x-left:x-left+bw]
    local = layer[box].copy()
    target = mask[box]
    known = (local[...,3] > 32) & ~target
    candidates = []
    if strategy == "sd15":
        from .sd15_inpaint import generate
        reference = decode(context, "RGBA") if context else None
        for i in range(candidate_count):
            # Every render goes through the same safety check. Do not return
            # partial results if inference or validation fails for any seed.
            output, info = generate(layer, mask, context=reference, part=part, prompt=prompt,
                                    seed=seed if i == 0 else (seed + i * 22) & 0x7fffffff)
            rgb = output[box][..., :3].copy()
            del output
            rgb[~(target | known)] = 0
            raw = _measure(rgb, known, target)
            corrected = _match_colour(rgb, known, target)
            adjusted = _measure(corrected, known, target)
            # Score comparisons can return numpy.bool_, which the desktop
            # worker cannot serialize even after a successful generation.
            use_adjusted = bool(_rank(adjusted) > _rank(raw))
            info.update(adjusted if use_adjusted else raw)
            info.update(colour_matched=use_adjusted, raw_score=raw["score"],
                        raw_boundary_rgb_mae=raw["boundary_rgb_mae"])
            candidates.append((info, (corrected if use_adjusted else rgb)[target]))
    else:
        if known.sum() < 24:
            raise ValueError("选区周围没有足够的可见像素，请缩小选区或靠近已有轮廓")
        worker = AmodalCompleter(device="cpu")
        output = np.asarray(worker.complete(Image.fromarray(local), known, target,
                            part=part if part in ("face", "hair_back") else "", strategy=strategy))
        info = worker.last_completion_info or {}
        candidates.append(({"method": worker.last_method, "pixels": int(target.sum()),
                            "correction": info.get("correction"), "fallback": info.get("fallback_reason"),
                            "outside_selection_unchanged": True, "review_required": True,
                            **_measure(output[..., :3], known, target)}, output[target, :3]))

    candidates.sort(key=lambda item: _rank(item[0]), reverse=True)
    disagreement = np.zeros_like(target)
    if len(candidates) > 1:
        disagreement[target] = np.ptp([p for _, p in candidates], axis=0).mean(axis=1) > 24
    results = []
    for i, (info, pixels) in enumerate(candidates):
        # Rebuild strictly from the original. Never trust a model's unselected
        # pixels, including RGB under fully transparent areas of the layer.
        local[target, :3] = pixels
        local[target, 3] = 255
        risk = _risk(local[..., :3], known, target, disagreement)
        info.update(review_pixels=int(risk.sum()), rect=[x, y, bw, bh])
        if risk.any():
            info["risk_png"] = encode(risk[inner].astype(np.uint8) * 255)
        info["compact"] = bool(compact or i > 0)
        if info["compact"]:
            info["png"] = encode(local[inner])
        else:
            layer[box] = local
            info["png"] = encode(layer)
        results.append(info)
    return {**results[0], "alternatives": results[1:], "candidate_count": len(results)}
