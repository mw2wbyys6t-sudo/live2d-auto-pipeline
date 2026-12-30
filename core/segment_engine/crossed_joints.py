"""Conservative wrist ownership for a raised hand in front of a crossing sleeve.

Accept only a connected, already sided arm pair with a visible raised hand,
a contrasting cuff against the shoulder and two supported crossing contours.
Retain the original names on abstention. Never infer a hidden palm.
"""
from __future__ import annotations

import numpy as np


def _coherent(mask):
    import cv2

    _, _, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8))
    return len(stats) > 1 and stats[1:, 4].max() >= .985 * mask.sum()


def _raised_wrist(raised, hand, rgba):
    """Undo the rectangular palm extension into a darker upper sleeve."""
    touch = raised[1:] & hand[:-1]
    y = int(touch.sum(1).argmax()) + 1
    cols = np.flatnonzero(touch[y-1])
    width = len(cols)
    if width < 16 or np.ptp(cols) != width-1:
        return None
    top = y - round(.60 * width)
    if top < 0:
        return None
    roi = np.s_[top:y, cols[0]:cols[-1]+1]
    patch = hand[roi]
    if not patch[:, -1].all():
        return None
    lum = rgba[roi][:, :, :3].mean(2)
    middle = np.median(lum[:, round(.31*width):round(.57*width)])
    if middle < 140 or np.median(lum[:, -1]) > middle * .60:
        return None
    dark = patch & (lum < middle * .57) & (np.arange(width) >= .60 * width)
    if dark.any(axis=1).mean() < .90:
        return None
    edge = np.where(dark.any(axis=1), dark.argmax(axis=1), width)
    # A curved dark seam runs across the glove near its base. Use the
    # supported outer contour on either side instead of cutting into it.
    band = max(2, round(.06 * width))
    line = np.linspace(np.median(edge[:band]), np.median(edge[-band:]), len(edge))
    supported = np.abs(edge-line) <= .05 * width
    if supported.mean() < .70 or not .62 * width <= line[-1] <= .92 * width:
        return None
    edge = np.where(supported, edge, np.rint(line))
    move = patch & (np.arange(width) > edge[:, None])
    if move.sum() < .04 * width**2:
        return None
    new_hand, new_arm = hand.copy(), raised.copy()
    new_hand[roi] &= ~move
    new_arm[roi] |= move
    return new_hand, new_arm, int(move.sum())


def _ridge(ink, contrast, thickness):
    """Trace one nearly vertical seam through the crossing, or abstain."""
    import cv2

    kernel = np.ones((2 * round(.065 * thickness) + 1, 3), np.uint8)
    joined = cv2.morphologyEx(ink.astype(np.uint8), cv2.MORPH_CLOSE, kernel)
    _, labels, stats, _ = cv2.connectedComponentsWithStats(joined)
    candidates = []
    for i, (_, _, w, h, _) in enumerate(stats[1:], 1):
        if not (.48 * thickness <= h <= 1.30 * thickness
                and w < .28 * thickness and h >= 3 * w):
            continue
        valid = (labels == i) & ink
        rows = np.flatnonzero(valid.any(axis=1))
        if len(rows) < .70 * h:
            continue
        xs = np.where(valid[rows], contrast[rows], -1.).argmax(axis=1)
        trace = np.rint(np.interp(np.arange(len(ink)), rows, xs)).astype(int)
        candidates.append((trace, int(rows[0]), int(rows[-1]), len(rows)))
    return candidates[0] if len(candidates) == 1 else None


def _crossed_cuff(raised, far, rgba):
    """Use the dark elbow outline and a second, bright-sided wrist seam."""
    ys, xs = np.nonzero(far)
    if len(xs) < 500:
        return None
    start, span = int(xs.min()), int(np.ptp(xs))
    col = start + round(.30 * span)
    rows = np.flatnonzero(far[:, col])
    if len(rows) < 16 or len(rows) < .90 * np.ptp(rows):
        return None
    thickness = int(np.ptp(rows)) + 1
    if not .08 * span < thickness < .38 * span or rows[0] < ys.min() + .55 * np.ptp(ys):
        return None
    y0, y1 = int(rows[0])-round(.6*thickness), int(rows[-1])+round(.4*thickness)
    x0, x1 = start-round(.75*thickness), start+round(1.2*thickness)
    if min(y0, x0) < 0 or y1 > len(far) or x1 > far.shape[1]:
        return None
    roi = np.s_[y0:y1, x0:x1]
    union = raised[roi] | far[roi]
    active = union & (rgba[roi][:, :, 3] >= 250)
    lum = rgba[roi][:, :, :3].mean(2)
    stride = max(2, round(.05 * thickness))
    inside = np.s_[:, stride:-stride]
    flank = np.zeros_like(lum)
    flank[inside] = np.minimum(lum[:, :-2*stride], lum[:, 2*stride:])
    active[inside] &= active[:, :-2*stride] & active[:, 2*stride:]
    contrast = flank - lum
    offset = (np.arange(x0, x1)-start) / thickness
    proximal = _ridge(active & (contrast > 15) & (flank > 65)
                      & (offset > -.45) & (offset < .06), contrast, thickness)
    distal = _ridge(active & (contrast > 35) & (flank > 145)
                    & (offset > .04) & (offset < .96), contrast, thickness)
    if proximal is None or distal is None:
        return None
    outer, top, bottom, support1 = proximal
    wrist, a, b, support2 = distal
    if (min(bottom, b)-max(top, a) < .2 * thickness
            or np.min(wrist-outer) < .2 * thickness
            or np.max(wrist-outer) > 1.05 * thickness):
        return None
    xx = np.arange(x1-x0)
    # The dark outline also runs up the back of the elbow. Only follow it
    # close to the second seam, where both sleeve surfaces meet.
    top = max(top, a-round(.25 * thickness))
    cuff = np.zeros_like(far)
    cuff[roi] = (union & (xx > outer[:, None]) & (xx <= wrist[:, None])
                 & (np.arange(y1-y0)[:, None] >= top))
    if (not .16 * thickness**2 <= cuff.sum() <= 1.15 * thickness**2
            or not (cuff & raised).any() or not (cuff & far).any()):
        return None
    # The original vertical split often leaves a thin disconnected tip of
    # the horizontal sleeve above its wrist. Return that tip to the elbow.
    new_far = far.copy()
    new_far[roi] &= xx > wrist[:, None]
    new_far[:y0, :x0+wrist[0]+1] = False
    if (far & ~new_far & ~cuff).sum() > .25 * cuff.sum():
        return None
    new_raised = (raised | far) & ~(new_far | cuff)
    return new_raised, new_far, cuff, (support1, support2)


def recover_crossed_joints(parts, rgba):
    """Transfer original pixels only. Coordinates in the report use the input canvas."""
    required = {"arm_L", "arm_R", "hands", "clothes_top", "face"}
    if (not required <= parts.keys()
            or any(k.startswith(("hand_", "cuff_", "arm_upper_", "arm_lower_")) for k in parts)
            or rgba.ndim != 3 or rgba.shape[2] != 4 or rgba.dtype != np.uint8
            or any(not isinstance(parts[k], np.ndarray) or parts[k].dtype != np.bool_
                   or parts[k].shape != rgba.shape[:2] for k in required)):
        return parts, None
    hy, hx = np.nonzero(parts["hands"])
    _, tx = np.nonzero(parts["clothes_top"])
    if len(hy) < 100 or len(tx) < 300 or not parts["face"].any():
        return parts, None
    mid = np.median(tx)
    side, other, step = ("R", "L", 1) if np.median(hx) < mid else ("L", "R", -1)
    near_key, far_key = f"arm_{side}", f"arm_{other}"
    raised, far, hand = (parts[k][:, ::step] for k in (near_key, far_key, "hands"))
    ay, _ = np.nonzero(raised)
    if (len(ay) < 500 or np.ptp(ay) < 60 or np.median(hy) >= ay.min() + .15 * np.ptp(ay)
            or np.mean((hx-mid)*step < 0) < .98 or (raised & far).any()
            or ((raised | far) & hand).any() or not _coherent(hand)):
        return parts, None
    image = rgba[:, ::step]
    trimmed = _raised_wrist(raised, hand, image)
    if trimmed is None:
        return parts, None
    new_hand, raised, restored = trimmed
    partition = _crossed_cuff(raised, far, image)
    if partition is None:
        return parts, None
    near, other_arm, cuff, support = partition
    if not all(_coherent(m) for m in (near, other_arm, new_hand, cuff)):
        return parts, None
    from .folded_arm import partition_folded_arm
    folded = partition_folded_arm(near, new_hand, image)
    if folded is None:
        return parts, None
    result = dict(parts)
    del result["hands"]
    for key, mask in ((near_key, near), (far_key, other_arm), (f"hand_{side}", new_hand),
                      (f"cuff_{other}", cuff)):
        result[key] = np.ascontiguousarray(mask[:, ::step])
    y, x = np.nonzero(result[f"cuff_{other}"])
    report = {
        "method": "crossed_wrist_contours_v1", "review_required": True,
        "raised_hand": f"hand_{side}", "returned_to_upper_arm": restored,
        "wrist_contact_width": folded[2]["wrist_contact_width"],
        "material_edge_support": folded[2]["material_edge_support"],
        "crossed_cuff": f"cuff_{other}", "cuff_pixels": len(x),
        "cuff_bbox": [int(x.min()), int(y.min()), int(x.max()+1), int(y.max()+1)],
        "elbow_edge_rows": support[0], "wrist_edge_rows": support[1],
        "unverified_hand": f"hand_{other}",
        "parts": ["arm_upper_L", "arm_upper_R", "arm_lower_L", "arm_lower_R",
                  f"hand_{side}", f"cuff_{other}"],
    }
    return result, report


def folded_foreground(parts, side, lower):
    """Keep the old lower mask only where a completed shirt can cover it.

    The material split already includes the real forearm and the elbow disk.
    A straight-arm fallback copied in full would also duplicate upper-arm ink.
    Require a raised hand and a crossing cuff touching both arms.
    """
    other = "L" if side == "R" else "R"
    required = (f"arm_{side}", f"hand_{side}", f"arm_{other}", f"cuff_{other}", "clothes_top")
    if f"hand_{other}" in parts or not all(k in parts for k in required):
        return lower
    import cv2

    near, hand, far, cuff, shirt = (np.asarray(parts[k], dtype=bool) for k in required)
    if any(m.shape != lower.shape or not m.any() for m in (near, hand, far, cuff, shirt)):
        return lower
    y, _ = np.nonzero(near)
    if (np.median(np.nonzero(hand)[0]) >= y.min() + .15 * np.ptp(y)
            or np.median(np.nonzero(cuff)[0]) <= np.percentile(y, 75)):
        return lower
    border = cv2.dilate(cuff.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)
    if not (near & border).any() or not (far & border).any():
        return lower
    # Preserve every column/row spanning the shirt, plus its amodal cut
    # margin. Continue this overlap down to the elbow to avoid loose islands.
    rows = np.maximum.accumulate(shirt, axis=1) & np.maximum.accumulate(shirt[:, ::-1], axis=1)[:, ::-1]
    cols = np.maximum.accumulate(shirt, axis=0) & np.maximum.accumulate(shirt[::-1], axis=0)[::-1]
    domain = cv2.dilate(shirt.astype(np.uint8), np.ones((25, 25), np.uint8)).astype(bool)
    protected = lower & (domain | rows | cols)
    return lower & np.maximum.accumulate(protected, axis=0)
