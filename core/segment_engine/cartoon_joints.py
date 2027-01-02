"""Recover a shaded neck and two hanging palms in flat-colour full-body art.

Require the complete set of cues. Never fill a hole or create pixels here:
ownership changes only on visible, uniquely assigned source pixels.
"""
from __future__ import annotations

import cv2
import numpy as np


def _neck(parts, axis, gap, tone, gain):
    face, shirt = parts["face"], parts["clothes_top"]
    chin = int(np.nonzero(face)[0].max())
    mouth_end = int(np.nonzero(parts["mouth"])[0].max())
    y, x = np.ogrid[:face.shape[0], :face.shape[1]]
    zone = ((np.abs(x - axis) < .74 * gap) & (y > mouth_end)
            & (y >= chin - .45 * gap) & (y <= chin + .55 * gap))
    # Follow the actual jaw cast shadow across the segmentation boundary.
    shadow = (face ^ shirt) & zone & tone & (gain > .60) & (gain < .93)
    _, labels, stats, _ = cv2.connectedComponentsWithStats(shadow.astype(np.uint8))
    ids = np.flatnonzero(stats[1:, 4] >= max(48, .08 * gap**2)) + 1
    if len(ids) != 1:
        return None
    neck = labels == ids[0]
    left, top, w, h, n = map(int, stats[ids[0]])
    if (not (.36 * gap < w < 1.38 * gap and .12 * gap < h < .68 * gap)
            or w <= h or n < .42 * w * h or abs(left + w / 2 - axis) > .22 * gap
            or (neck & face).sum() < .08 * n or (neck & shirt).sum() < .28 * n
            or top <= 0 or top + h >= face.shape[0]):
        return None
    # A continuous transition from lit face into shadow, then a contrasting
    # neckline. Reject isolated patches of a similarly coloured garment.
    xs = np.flatnonzero(neck.any(axis=0))
    above = neck[:, xs].argmax(0) - 1
    below = len(neck) - neck[::-1, xs].argmax(0)
    lit = face[above, xs] & tone[above, xs] & (gain[above, xs] >= .93)
    collar = shirt[below, xs] & ~tone[below, xs]
    if lit.mean() < .48 or collar.mean() < .55:
        return None
    return neck


def _palm(arm, tone, gain):
    # The palm is the wider distal lobe after a narrow, skin-coloured shaft.
    # No fixed fractional cut if the wrist or closed silhouette is absent.
    y, x = np.nonzero(arm)
    if not len(x) or y.max() + 1 == arm.shape[0] or x.min() == 0 or x.max() + 1 == arm.shape[1]:
        return None
    top, end = int(y.min()), int(y.max()) + 1
    h = end - top
    if h < 55:
        return None
    widths = arm.sum(axis=1)
    if np.any(widths[top:end] == 0):
        return None
    lo, hi = top + round(.51 * h), top + round(.79 * h)
    wrist = hi - 1 - int(np.argmin(widths[lo:hi][::-1]))
    half = max(2, round(.035 * h))
    narrow = widths[wrist]
    if narrow < 5 or widths[wrist-half:wrist+1].max() > narrow * 1.2:
        return None
    widest = np.percentile(widths[wrist+1:end], 85)
    if (not 1.30 * narrow <= widest <= 2.4 * narrow
            or not .72 * widest <= end - wrist <= 1.6 * widest
            or widths[end-1] > .72 * widest):
        return None
    skin = arm & tone & (gain > .60) & (gain < 1.13)
    shaft = slice(wrist-half, wrist+1)
    palm = arm.copy()
    palm[:wrist] = False
    if (skin[shaft].sum() < .85 * arm[shaft].sum() or skin[wrist:].sum() < .92 * palm.sum()
            or skin[top:lo].sum() > .22 * arm[top:lo].sum()
            or cv2.connectedComponents(palm.astype(np.uint8))[0] != 2):
        return None
    return palm, wrist, int(narrow)


def recover_cartoon_joints(parts, rgba):
    """Return disjoint donor replacements, or preserve all input masks on ambiguity."""
    keys = {"face", "eyes_left", "eyes_right", "mouth", "clothes_top", "arms"}
    if (not keys.issubset(parts) or any(k.startswith(("hand", "neck", "arm_")) for k in parts)
            or not isinstance(rgba, np.ndarray) or rgba.dtype != np.uint8
            or rgba.ndim != 3 or rgba.shape[2] != 4
            or any(not isinstance(v, np.ndarray) or v.dtype != np.bool_
                   or v.shape != rgba.shape[:2] for v in parts.values())
            or any(parts[k].sum() < 16 for k in keys)):
        return parts, None
    rgb = rgba[:, :, :3]
    cheek = rgb[parts["face"]]
    skin = np.median(cheek, axis=0).astype(np.float32)
    if (len(cheek) < 200 or np.ptp(skin) < 22
            or np.mean(np.max(np.abs(cheek - skin), axis=1) <= 3) < .40):
        return parts, None
    eyes = [np.median(np.nonzero(parts[k]), axis=1) for k in ("eyes_left", "eyes_right")]
    axis = float((eyes[0][1] + eyes[1][1]) / 2)
    gap = float(abs(eyes[0][1] - eyes[1][1]))
    if gap < 20 or abs(eyes[0][0] - eyes[1][0]) > .18 * gap:
        return parts, None
    # Use the character's own colour, allowing multiplicative light/shadow.
    gain = np.einsum("ijk,k->ij", rgb, skin) / (skin @ skin)
    tone = rgba[:, :, 3] > 0
    for i in range(3):
        tone &= np.abs(rgb[:, :, i] - gain * skin[i]) < 16
    neck = _neck(parts, axis, gap, tone, gain)
    if neck is None:
        return parts, None

    _, labels, stats, centers = cv2.connectedComponentsWithStats(parts["arms"].astype(np.uint8))
    ids = np.flatnonzero(stats[1:, 4] >= .08 * parts["arms"].sum()) + 1
    if len(ids) != 2:
        return parts, None
    # Character left lies on screen right, as in part_split.split_mask_sides.
    ids = sorted(ids, key=lambda i: centers[i, 0])
    palms = {}
    for side, i, sign in zip(("R", "L"), ids, (-1, 1)):
        if sign * (centers[i, 0] - axis) < .58 * gap:
            return parts, None
        candidate = _palm(labels == i, tone, gain)
        if candidate is None:
            return parts, None
        palms["hand_" + side] = candidate
    (a, ya, wa), (b, yb, wb) = palms.values()
    if (abs(ya - yb) > .30 * gap or max(wa, wb) > 1.5 * min(wa, wb)
            or max(a.sum(), b.sum()) > 1.5 * min(a.sum(), b.sum())
            or min(ya, yb) <= np.nonzero(neck)[0].max()):
        return parts, None
    moved = a | b | neck
    if ((rgba[:, :, 3][moved] == 0).any()
            or any(np.any(v & moved) for k, v in parts.items()
                   if k not in {"face", "clothes_top", "arms"})
            or np.any(neck & parts["arms"])
            or np.any((a | b) & (parts["face"] | parts["clothes_top"]))):
        return parts, None

    updated = dict(parts, neck=neck, hand_R=a, hand_L=b, arms=parts["arms"] & ~(a | b),
                   face=parts["face"] & ~neck, clothes_top=parts["clothes_top"] & ~neck)
    report = {"method": "paired_wrist_and_jaw_shadow_v1", "review_required": True,
              "skin_rgb": skin.tolist(), "parts": {}}
    for key in ("neck", "hand_L", "hand_R"):
        mask = updated[key]
        y, x = np.nonzero(mask)
        donors = {name: int((mask & parts[name]).sum()) for name in ("face", "clothes_top", "arms")}
        row = {"pixels": len(x), "bbox": [int(x.min()), int(y.min()), int(x.max()+1), int(y.max()+1)],
               "from_masks": {name: count for name, count in donors.items() if count}}
        if key in palms:
            row.update(wrist_y=palms[key][1], wrist_width=palms[key][2])
        report["parts"][key] = row
    return updated, report
