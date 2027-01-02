"""Recover a second lip stroke from actual face pixels without mirroring texture."""
from typing import Optional

import numpy as np
from PIL import Image


def recover_smile(layers: dict) -> Optional[dict]:
    """Return two replacement images or abstain. Source images remain immutable.

    Narrow broken smiles are sometimes classified as two objects. A single
    asymmetrical stroke is not enough evidence to erase skin. Require paired
    eyes, a matching connected component across their midline, compatible
    thickness/colour and opaque samples above and below the stroke.
    """
    face, mouth = layers.get("face"), layers.get("mouth")
    if face is None or mouth is None or face.size != mouth.size:
        return None
    if face.mode != "RGBA" or mouth.mode != "RGBA":
        return None
    bounds = mouth.getchannel("A").getbbox()
    if not bounds:
        return None
    x, y, end, bottom = bounds
    width, height = end - x, bottom - y
    if width < 4 or height > .52 * width or height > 48:
        return None
    for pair in (("eyewhite_left", "eyewhite_right"), ("eye_pupil_L", "eye_pupil_R"),
                 ("eyes_left", "eyes_right")):
        if not all(k in layers and layers[k].mode == "RGBA" and layers[k].size == face.size
                   for k in pair):
            continue
        boxes = [layers[k].getchannel("A").getbbox() for k in pair]
        if all(boxes):
            break
    else:
        return None
    (lx, ly), (rx, ry) = sorted(((a + c) / 2, (b + d) / 2) for a, b, c, d in boxes)
    span = rx - lx
    if not .065 * span <= width <= .34 * span or abs(ly - ry) > .13 * span:
        return None
    if not .25 * span < (y + bottom - ly - ry) / 2 < 1.35 * span:
        return None
    mid = (lx + rx) / 2
    off = mid - (x + end) / 2
    if not .42 * width <= abs(off) <= 1.12 * width:
        return None

    pad = max(1, round(.35 * height))
    x0 = max(0, int(mid - .46 * span))
    x1 = min(face.width, int(mid + .46 * span + 1))
    y0, y1 = y - pad, bottom + pad
    if y0 < pad * 2 or y1 + 2 * pad > face.height or end > x1 or x < x0:
        return None
    f = np.asarray(face.crop((x0, y0 - 2 * pad, x1, y1 + 2 * pad)))
    m = np.asarray(mouth.crop((x0, y0, x1, y1)))
    src = m[..., 3] > 128
    if src.sum() < 5:
        return None
    face_patch = f[2 * pad:-2 * pad]
    top = np.median(f[:2 * pad, :, :3], axis=0)
    base = np.median(f[-2 * pad:, :, :3], axis=0)
    weight = (np.arange(len(m))[:, None, None] + 1) / (len(m) + 1)
    skin = top[None] * (1 - weight) + base[None] * weight
    ink = np.median(m[src, :3], axis=0)
    contrast = np.mean(skin[src] - ink)
    if contrast < 9:
        return None
    xs = np.arange(x0, x1) + .5
    half = (xs >= end) & (xs > mid) if off > 0 else (xs < x) & (xs < mid)
    # Exclude outlines, already separated pixels and large local gradients.
    valid = ((f[..., 3] == 255).all(0) & half &
             (np.max(np.abs(top - base), axis=1) <= 22))
    mask = ((np.mean(skin - face_patch[..., :3], axis=2) >= max(6., contrast * .23))
            & valid[None] & (m[..., 3] == 0))
    if mask.sum() > src.sum() * 3:
        return None
    import cv2
    n, labels, stats, centres = cv2.connectedComponentsWithStats(mask.astype("uint8"))
    matches = []
    for i in range(1, n):
        a, t, w, h, area = stats[i]
        cx, cy = centres[i]
        if not (.54 * width <= w <= 1.46 * width and .5 * height <= h <= 1.6 * height
                and .42 * src.sum() <= area <= 1.8 * src.sum() and w >= 1.65 * h
                and abs(cx + x0 + .5 - mid - off) <= .55 * width
                and abs(cy + .5 - len(m) / 2) <= .48 * height):
            continue
        candidate = labels == i
        colour = np.median(face_patch[candidate, :3], axis=0)
        if np.linalg.norm(ink - colour) <= max(21., .54 * contrast):
            matches.append(candidate)
    if len(matches) != 1:
        return None
    take = matches[0]
    new_face, new_mouth = face.copy(), mouth.copy()
    # Moving opaque samples and replacing only the area now occluded keeps
    # neutral compositing exact while allowing the mouth to deform separately.
    f2, m2 = face_patch.copy(), m.copy()
    m2[take] = face_patch[take]
    f2[take, :3] = np.rint(skin[take]).astype("uint8")
    new_face.paste(Image.fromarray(f2), (x0, y0))
    new_mouth.paste(Image.fromarray(m2), (x0, y0))
    return {"face": new_face, "mouth": new_mouth}
