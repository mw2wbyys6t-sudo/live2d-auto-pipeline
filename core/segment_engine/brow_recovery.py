"""Recover a visible brow pair from hard face/eye masks before sclera splitting.

Only reassign existing image pixels. Hair, the eye core and partial pairs are
left alone. The result is evidence for review, never a synthetic hidden brow.
"""
from __future__ import annotations

import numpy as np


def _stroke(rgb, donors, skin, cx, cy, gap):
    import cv2

    # The top of an eye mask can include the brow. Use the lower quartile of
    # its rows as a reference instead. Require skin above AND below the stroke.
    x0, x1 = round(cx - .40 * gap), round(cx + .40 * gap) + 1
    y0, y1 = round(cy - .93 * gap), round(cy - .11 * gap) + 1
    if x0 < 0 or y0 < 0 or x1 > rgb.shape[1] or y1 > rgb.shape[0]:
        return None
    colors = rgb[y0:y1, x0:x1].astype(np.float32)
    region = donors[y0:y1, x0:x1]
    luma = np.array([.299, .587, .114], np.float32)
    intensity = colors @ luma
    tone = skin @ luma
    support = (region & (intensity >= tone - 36)
               & (np.max(np.abs(colors - skin), axis=2) < 70)).astype(np.uint8)
    span = max(3, round(.14 * gap))
    kernel = np.ones((span, 1), np.uint8)
    above = cv2.dilate(support, kernel, anchor=(0, span - 1))
    below = cv2.dilate(support, kernel, anchor=(0, 0))
    offset = cy - (np.arange(y0, y1)[:, None])
    dark = (region & (intensity < tone - 40) & ((above & below) > 0)
            & (offset > .26 * gap) & (offset < .79 * gap))
    count, labels, stats, centers = cv2.connectedComponentsWithStats(dark.astype(np.uint8))
    matches = []
    for label in range(1, count):
        x, y, w, h, area = map(int, stats[label])
        mx, my = centers[label] + (x0, y0)
        # Evaluate the minimum length on the same pixel lattice as the
        # measured bounding box (e.g. a 13.05 px minimum maps to 13 px).
        if not (max(6, round(.15 * gap)) <= w <= .74 * gap and h <= .18 * gap
                and w >= 1.7 * h and .32 * gap < cy - my < .68 * gap
                and abs(mx - cx) <= .24 * gap and area >= 8
                and area <= w * max(2, .105 * gap)):
            continue
        stroke = labels == label
        if np.percentile(stroke.sum(axis=0)[x:x+w], 90) > max(3, .15 * gap):
            continue
        yy, xx = np.nonzero(stroke)
        matches.append((yy + y0, xx + x0, np.median(colors[stroke], axis=0)))
    # Multiple competing ridges can be eyeliner, a crease or a frame.
    return matches[0] if len(matches) == 1 else None


def _detached_eye_pixels(eye, y, x, cx, cy, gap):
    """Find the isolated eye-mask island around the brow, never the main lid."""
    import cv2

    x0, x1 = round(cx - .40 * gap), round(cx + .40 * gap) + 1
    y0, y1 = round(cy - .93 * gap), round(cy - .11 * gap) + 1
    local = eye[y0:y1, x0:x1].astype(np.uint8)
    local[y-y0, x-x0] = 1
    _, labels = cv2.connectedComponents(local)
    island = labels == labels[y[0]-y0, x[0]-x0]
    # Do not cut a connected eyelash or an out-of-crop mark in half.
    if island[[0, -1], :].any() or island[:, [0, -1]].any():
        return None
    iy, ix = np.nonzero(island)
    if (len(ix) > 2 * len(x) or np.ptp(iy) > .2 * gap
            or iy.max() + y0 >= cy - .24 * gap):
        return None
    return iy+y0, ix+x0


def _include_stroke_edges(picked, island, rgb, donors, skin):
    """Recover the edge of a thick stroke and dark pixels of its isolated tip."""
    import cv2

    y, x, color = picked
    iy, ix = island
    y0, y1 = int(iy.min())-1, int(iy.max())+2
    x0, x1 = int(ix.min())-1, int(ix.max())+2
    core = np.zeros((y1-y0, x1-x0), np.uint8)
    core[y-y0, x-x0] = 1
    # Limit antialias recovery to one vertical pixel inside a proven column.
    edge = cv2.dilate(core, np.ones((3, 1), np.uint8))
    edge[iy-y0, ix-x0] = 1
    luma = np.array([.299, .587, .114], np.float32)
    dark = (rgb[y0:y1, x0:x1] @ luma < skin @ luma - 24)
    yy, xx = np.nonzero(edge & dark & donors[y0:y1, x0:x1])
    return yy+y0, xx+x0, color


def recover_brow_masks(parts, rgba):
    """Return a shallow copy with verified ownership, or the original on ambiguity."""
    eyes = ("eyes_left", "eyes_right")
    if ("face" not in parts or not all(k in parts for k in eyes)
            or any(k.startswith(("eyebrow_", "brow_")) for k in parts)
            or rgba.ndim != 3 or rgba.shape[-1] != 4 or rgba.dtype != np.uint8):
        return parts, None
    shape = rgba.shape[:2]
    if any(not isinstance(m, np.ndarray) or m.dtype != np.bool_ or m.shape != shape
           for m in parts.values()):
        return parts, None
    old = parts.get("eyebrows")
    if old is not None and old.sum() > 3:
        return parts, None
    face = parts["face"]
    if face.sum() < 100:
        return parts, None
    anchors = []
    for name in eyes:
        y, x = np.nonzero(parts[name])
        if len(x) < 32:
            return parts, None
        anchors.append((float(np.median(x)), float(np.quantile(y, .75)), name))
    anchors.sort()
    gap = anchors[1][0] - anchors[0][0]
    if gap < 24 or abs(anchors[0][1] - anchors[1][1]) > .2 * gap:
        return parts, None
    rgb = rgba[:, :, :3]
    skin = np.median(rgb[face], axis=0).astype(np.float32)
    donors = face | parts[eyes[0]] | parts[eyes[1]]
    names = {"face", *eyes, "eyebrows", "face_shadow"}
    if old is not None:
        donors |= old
    donors &= rgba[:, :, 3] >= 250
    for name, mask in parts.items():
        if name not in names:
            donors[mask] = False
    selected, islands = {}, {}
    # Follow part_split's avatar convention, where L is on the viewer's right.
    for (cx, cy, name), target in zip(anchors, ("eyebrow_R", "eyebrow_L")):
        picked = _stroke(rgb, donors, skin, cx, cy, gap)
        if picked is None:
            return parts, None
        y, x, _ = picked
        eye = parts[name]
        if (len(x) > .40 * eye.sum()
                or np.count_nonzero(eye[round(cy - .20 * gap):]) < 24):
            return parts, None
        island = _detached_eye_pixels(eye, y, x, cx, cy, gap)
        if island is None or not donors[island].all():
            return parts, None
        islands[name] = island
        selected[target] = _include_stroke_edges(picked, island, rgb, donors, skin)
    (ya, xa, ca), (yb, xb, cb) = selected.values()
    if (max(len(xa), len(xb)) > 2.4 * min(len(xa), len(xb))
            or np.max(np.abs(ca - cb)) > 58
            or abs((anchors[0][1] - ya.mean()) - (anchors[1][1] - yb.mean())) > .10 * gap):
        return parts, None

    updated = dict(parts)
    pair = np.zeros(shape, bool)
    report = {"method": "paired_visible_strokes_v1", "review_required": True,
              "prior_pixels": int(old.sum()) if old is not None else 0, "parts": {},
              "eye_gap": gap, "skin_rgb": skin.tolist(), "returned_to_face": {}}
    for target, (y, x, _) in selected.items():
        mask = np.zeros(shape, bool)
        mask[y, x] = True
        pair |= mask
        updated[target] = mask
        report["parts"][target] = {
            "pixels": len(x),
            "bbox": [int(x.min()), int(y.min()), int(x.max()+1), int(y.max()+1)],
            "from_eye_masks": sum(int(parts[k][mask].sum()) for k in eyes),
        }
    for name in ("face", *eyes, "face_shadow"):
        if name in parts:
            updated[name] = parts[name] & ~pair
    if "face_shadow" in parts:
        report["shadow_pixels_removed"] = int(parts["face_shadow"][pair].sum())
    # A few skin pixels often flank a mislabelled brow in the original eye
    # mask. Keeping them would stretch the iris/eyelid bounds above the eye.
    for name, (y, x) in islands.items():
        fringe = updated[name][y, x]
        updated["face"][y[fringe], x[fringe]] = True
        updated[name][y, x] = False
        report["returned_to_face"][name] = int(fringe.sum())
    if old is not None:
        updated.pop("eyebrows")
        # Reassign single-pixel noise to the adjacent eye or face, never
        # silently discard a source pixel when replacing a tiny detection.
        for y, x in zip(*np.nonzero(old & ~pair)):
            if any(updated[k][y, x] for k in updated if k != "face_shadow"):
                continue
            nearby = np.s_[max(0, y-1):y+2, max(0, x-1):x+2]
            owner = next((k for k in eyes if updated[k][nearby].any()), "face")
            updated[owner][y, x] = True
    return updated, report


def restore_brow_base(layer, source, face, pair, report, margin):
    """Replace only the proven strokes with skin, including light grey brows.

    The general face eraser preserves light hair. For recovered strokes we have
    stronger evidence: the two exposed skin samples in each vertical column.
    Keep the neutral appearance of adjacent face pixels and all original alpha.
    """
    import cv2

    y, x = np.nonzero(pair)
    span = max(4, round(.20 * report["eye_gap"]))
    skin = np.asarray(report["skin_rgb"], dtype=np.float32)
    luma = np.array([.299, .587, .114], np.float32)
    rgb = source[..., :3]

    def sample(direction):
        rows = (y[:, None] + direction * np.arange(1, span)).clip(0, face.shape[0]-1)
        colors = rgb[rows, x[:, None]].astype(np.float32)
        valid = (face[rows, x[:, None]] & (source[rows, x[:, None], 3] >= 250)
                 & (colors @ luma >= skin @ luma - 10)
                 & (np.max(np.abs(colors - skin), axis=2) < 70))
        which = valid.argmax(axis=1)
        return colors[np.arange(len(y)), which], which + 1, valid.any(axis=1)

    upper, du, has_upper = sample(-1)
    lower, dl, has_lower = sample(1)
    # For a stroke against a fringe only one side may still be exposed.
    fill = (upper * dl[:, None] + lower * du[:, None]) / (du + dl)[:, None]
    fill[~has_upper] = lower[~has_upper]
    fill[~has_lower] = upper[~has_lower]
    ok = has_upper | has_lower
    layer[y[ok], x[ok], :3] = np.rint(fill[ok]).astype(np.uint8)
    # The skin bridge between brow and eyelid can be thinner than the two
    # overlapping erase margins. Restore it from the original face mask.
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (4*margin+1, 4*margin+1))
    edge = cv2.dilate(pair.astype(np.uint8), kernel).astype(bool) & face & ~pair
    layer[edge, :3] = rgb[edge]
    report["face_base"] = {"method": "skin_column_interpolation", "pixels": int(ok.sum()),
                           "retained_face_fill": int((~ok).sum()),
                           "restored_adjacent_pixels": int(edge.sum())}


def clean_lid_margin(lid, face, skin_mask, skin, solid, eye_alpha):
    """Cover residual sclera on the hidden lid, never on the neutral portrait."""
    import cv2

    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    rim = cv2.dilate(solid.astype(np.uint8), kernel).astype(bool)
    rim &= skin_mask & ~solid & (face[..., 3] >= 250)
    y, x = np.nonzero(rim)
    residue = np.max(np.abs(face[y, x, :3].astype(np.int16) - skin), axis=1) > 30
    lid[y[residue], x[residue], :3] = skin
    lid[y[residue], x[residue], 3] = 255
    return {"method": "face_tone_hidden_lid", "covered_eye_pixels": int(solid.sum()),
            "near_opaque_pixels": int((solid & (eye_alpha < 255)).sum()),
            "corrected_skin_margin": int(residue.sum())}
