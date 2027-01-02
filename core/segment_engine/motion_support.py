"""Occlusion repair driven by the *revealed* region, not blanket dilation.

Only on a new automatic split. Underpaint an empty pixel in an existing
support layer only under an opaque, later-drawn part. Preserve every source
pixel, the silhouette, the neutral stack and the motion of the occluder.
"""
from __future__ import annotations
from pathlib import Path
import numpy as np
from PIL import Image


def _runs(mask):
    rows, edges = np.nonzero(np.diff(mask, axis=1, prepend=False, append=False))
    return np.column_stack((rows[::2], edges[::2], edges[1::2])).tolist()


def _shift(m, dx, dy):
    result = np.zeros_like(m)
    h, w = m.shape
    if abs(dx) < w and abs(dy) < h:
        result[max(0, dy):min(h, h+dy), max(0, dx):min(w, w+dx)] = m[
            max(0, -dy):min(h, h-dy), max(0, -dx):min(w, w-dx)]
    return result


def _components(mask, contact, minimum=3):
    import cv2
    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8))
    if count <= 1:
        return np.zeros_like(mask)
    on = np.zeros(count, bool)
    on[labels[contact]] = True
    on[0] = False
    return on[labels] & (stats[labels, 4] >= minimum)


def _continue(layer, hole, radius):
    """Use the nearest *interior* color field with a soft harmonic pass.

    Border ink belongs to the existing layer, never to the new flat base.
    The alpha taper is confined to the newly predicted side of the seam.
    """
    import cv2
    yy, xx = np.where(hole)
    if not len(xx):
        return np.zeros_like(hole)
    pad = int(radius+8)
    region = np.s_[max(0, yy.min()-pad):yy.max()+pad+1, max(0, xx.min()-pad):xx.max()+pad+1]
    tile = layer[region]
    allowed = hole[region] & (tile[..., 3] == 0)
    solid = tile[..., 3] > 215
    contacts = cv2.dilate(solid.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    allowed = _components(allowed, contacts)
    if not allowed.any():
        return np.zeros_like(hole)
    inside = cv2.erode(solid.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    if inside.sum() < 12:
        return np.zeros_like(hole)
    dist, labels = cv2.distanceTransformWithLabels((~inside).astype(np.uint8), cv2.DIST_L2,
                                                   5, labelType=cv2.DIST_LABEL_PIXEL)
    allowed &= dist <= radius + 1.5
    allowed = _components(allowed, contacts)
    if not allowed.any():
        return np.zeros_like(hole)
    colors = np.zeros((int(labels.max())+1, 3), np.uint8)
    clean = cv2.medianBlur(tile[..., :3], 3)
    colors[labels[inside]] = clean[inside]
    prediction = colors[labels].astype(np.float32)
    for _ in range(min(10, int(radius))):
        smooth = cv2.GaussianBlur(prediction, (3, 3), .78)
        prediction[allowed] = .18 * prediction[allowed] + .82 * smooth[allowed]
    tile[allowed, :3] = np.clip(np.rint(prediction[allowed]), 0, 255).astype(np.uint8)
    # Do not extend past the gesture envelope or make a hard new outside edge.
    field = cv2.distanceTransform((allowed | solid).astype(np.uint8), cv2.DIST_L2, 3)
    tile[allowed, 3] = np.clip(field[allowed]*151, 0, 255).astype(np.uint8)
    result = np.zeros_like(hole)
    result[region] = allowed
    return result


def _score(front, support, scale):
    # Include vertical movement and diagonals; the release peel metric is
    # computed separately by the existing QA code at the requested fixed shift.
    dx, dy = max(2, round(.105*scale)), max(2, round(.056*scale))
    uncovered = front & ~support
    hits = np.zeros(front.shape, np.uint8)
    for x, y in ((dx, 0), (-dx, 0), (0, dy), (0, -dy),
                 (dx, dy), (dx, -dy), (-dx, dy), (-dx, -dy)):
        hits += np.uint8(uncovered & ~_shift(front, x, y))
    return hits, (dx, dy)


def repair(directory: Path, entries: list[dict], source: np.ndarray):
    """Infer short continuations of rear hair, the forehead and a coat.
    Return compact diagnostics plus a sparse ledger for provenance only.
    """
    import cv2
    visible = {e["name"]: (i, directory / e["file"]) for i, e in enumerate(entries)
               if e.get("visible", True) and e.get("opacity", 255) == 255}
    report = {"version": 1, "changed": {}, "applied": False}
    masks = {}
    if "face" not in visible:
        return {**report, "reason": "missing_face"}, masks
    with Image.open(visible["face"][1]) as face:
        box = face.convert("RGBA").getchannel("A").getbbox()
    if not box or box[2]-box[0] < 18:
        return {**report, "reason": "weak_face"}, masks
    fw = min(box[2]-box[0], (box[3]-box[1])*1.35)
    # A trustworthy local support cannot be inferred from a frame-wide skin
    # fragment. This also prevents allocating a huge propagation neighborhood.
    if fw < 18 or fw > .93*source.shape[1]:
        return {**report, "reason": "weak_face"}, masks
    fg = source[..., 3] > 235
    inside = cv2.distanceTransform(fg.astype(np.uint8), cv2.DIST_L2, 3)
    results = {}
    for group in ("hair", "sleeve"):
        front_names = [k for k in visible if
                       (k.startswith(("hair_front", "hair_side", "bang")) if group == "hair"
                        else k.startswith(("tucked_sleeve", "sleeve")))]
        if not front_names:
            continue
        first = min(visible[name][0] for name in front_names)
        donors = (["hair_back", "hair_back_right", "hair_back_left", "face"] if group == "hair"
                  else ["clothes_top"])
        donors = [k for k in donors if k in visible and visible[k][0] < first]
        if not donors:
            continue
        front = np.zeros_like(fg)
        opaque = np.zeros_like(fg)
        support = np.zeros_like(fg)
        for name, (index, file) in visible.items():
            if index >= first and name not in front_names:
                continue
            with Image.open(file) as im:
                alpha = np.asarray(im.getchannel("A"))
            if name in front_names:
                front |= alpha > 16
                opaque |= alpha == 255
            else:
                support |= alpha > 0
        risk, shift = _score(front, support, fw)
        area = int(front.sum())
        if area == 0:
            continue
        # Receding external silhouette is expected when hair sways. Never
        # paint into the background or behind translucent flyaways.
        allowed = (risk > 0) & opaque & (inside > max(1.8, .016*fw))
        if group == "hair" and not any(k.startswith("hair_back") for k in donors):
            # A hairline can hide the forehead. A long lock cannot justify
            # stretching cheek colour beneath it down to the shoulder.
            y, x = np.ogrid[:fg.shape[0], :fg.shape[1]]
            cx, cy = (box[0]+box[2])*.5, box[1]+(box[3]-box[1])*.48
            allowed &= ((x-cx)/(.56*fw))**2+((y-cy)/(.62*(box[3]-box[1])))**2<=1
            allowed &= y < cy
        initial = int(allowed.sum())
        # Multi-source closest attachment: rear-hair halves must not cross.
        closest = np.full(fg.shape, np.inf, np.float32)
        owner = np.full(fg.shape, -1, np.int16)
        for idx, k in enumerate(donors):
            with Image.open(visible[k][1]) as im:
                solid = np.asarray(im.getchannel("A")) > 215
            if not solid.any():
                continue
            distance = cv2.distanceTransform((~solid).astype(np.uint8), cv2.DIST_L2, 5)
            if k == "face":
                y, x = np.ogrid[:fg.shape[0], :fg.shape[1]]
                distance[(y > box[1]+(box[3]-box[1])*.54) |
                         (x < box[0]-.04*fw) | (x > box[2]+.04*fw)] = np.inf
                if len(donors) > 1:
                    distance += .065*fw
            take = allowed & (distance < closest)
            owner[take] = idx
            closest[take] = distance[take]
        for idx, k in enumerate(donors):
            hole = owner == idx
            if hole.sum() < 3:
                continue
            with Image.open(visible[k][1]) as im:
                layer = np.array(im.convert("RGBA"))
            radius = np.clip(fw * (.105 if k == "face" else .122), 3, 30)
            predicted = _continue(layer, hole, radius)
            n = int(predicted.sum())
            if n:
                if (predicted & ~opaque).any():
                    raise ValueError("补全区域超出前景保护范围")
                Image.fromarray(layer).save(visible[k][1])
                support |= predicted
                masks[k] = _runs(predicted)
                report["changed"][k] = n
        results[group] = {"motion_px": [int(i) for i in shift], "area": area, "eligible": initial,
                          "before": int(risk.sum()), "after": int(risk[~support].sum())}
    report.update(applied=bool(masks), regions=results)
    return report, masks

