"""Use an exposed forearm to disambiguate long hair, sleeves and split hands.

Called on a fresh automatic composition only. Classification must agree on
both sides before replacing any pixels. No source or previous edit is modified.
"""
from pathlib import Path

import cv2
import numpy as np
from PIL import Image


_SIDES = ("R", "L")
_ARM = ("arm_upper", "arm_lower", "hand", "cuff")
_REQUIRED = {"face", "hair_front", "hair_back", "hair_back_right", "clothes_top"}
_REQUIRED.update(f"{part}_{side}" for side in _SIDES for part in _ARM[:3])


def _components(mask):
    _, labels, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8))
    return labels, stats[1:]


def _dominant(mask):
    labels, stats = _components(mask)
    return labels == (1 + stats[:, 4].argmax()) if len(stats) else mask


def _brush(mask, radius, operation=cv2.MORPH_DILATE):
    size = 2 * max(1, round(radius)) + 1
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (size, size))
    return cv2.morphologyEx(mask.astype(np.uint8), operation, kernel) > 0


def _close_color(ycc, sample, tolerance):
    u = ycc[:, :, 1].astype(np.float32) - float(sample[1])
    v = ycc[:, :, 2].astype(np.float32) - float(sample[2])
    return u * u + v * v <= tolerance * tolerance


def _track(labels, old, torso_x, height):
    """Demand a nearly vertical run linking the two previously segmented joints."""
    upper, lower, hand, cuff = old
    counts = np.bincount(labels[upper | lower])
    if len(counts) < 2:
        return None
    core = labels == (1 + counts[1:].argmax())
    y, x = np.nonzero(core)
    start, end = int(y.min()), int(y.max())
    length = end - start + 1
    if (length < height * .14 or length > height * .4
            or np.ptp(x) > length * .52
            or np.count_nonzero(core & upper) < core.sum() * .18
            or np.count_nonzero(core & lower) < core.sum() * .13):
        return None
    width = float(np.median(core[start:start + length // 2].sum(axis=1)))
    if not .03 * length < width < .28 * length:
        return None
    # A real hand cannot simultaneously lie by the sleeve and the fingertips.
    touched = hand & _brush(core, .12 * width)
    n = hand.sum()
    if (not n or touched.sum() < .55 * n
            or touched[:start + length // 3].sum() < .07 * n
            or touched[end - length // 4:].sum() < .07 * n
            or len(_components(hand)[1]) < 2):
        return None
    if cuff.any() and np.count_nonzero(cuff & _brush(core, width * .14)) < .7 * cuff.sum():
        return None
    direction = -1 if np.median(x) < torso_x else 1
    if ((x - torso_x) * direction < width).any():
        return None
    return core, start, end, width, direction


def _trace(track, old, textile, hair, foreground, back, stray):
    """Split by the outside contour of the arm, then join hair to its root."""
    core, start, end, width, direction = track
    upper, lower, hand, cuff = old
    rows, cols = np.ogrid[:core.shape[0], :core.shape[1]]
    sleeve = _dominant(textile & upper & (rows <= start + .5 * width))
    if sleeve.sum() < width * width * .45:
        return None
    sleeve = _brush(sleeve, .08 * width)
    arm = _brush(core, .07 * width) | sleeve
    tip = rows >= end - .22 * (end - start)
    arm |= (hand | cuff | lower) & tip & _brush(core, .16 * width)
    arm = _dominant(_brush(arm, width * .14, cv2.MORPH_CLOSE) & foreground)
    if (arm & sleeve).sum() < .7 * sleeve.sum() or (arm & core).sum() < .95 * core.sum():
        return None

    # Each scan line must reach hair on the outside of the *same* arm.
    shoulder = int(np.flatnonzero(arm.any(axis=1))[0])
    edge = (arm if direction == -1 else arm[:, ::-1]).argmax(axis=1)
    distance = cols if direction == -1 else arm.shape[1] - 1 - cols
    outside = (distance < edge[:, None]) & (rows >= shoulder) & (rows <= end)
    exterior = outside & (upper | lower | cuff | hand | stray)
    matches = exterior & hair
    if (matches.sum() < width * (end - start) * .4
            or matches.sum() < .35 * exterior.sum()
            or (upper & matches).sum() < width ** 2 * .45
            or (matches & stray).sum() < width ** 2):
        return None

    # Reject thin protrusions such as a leader line ending in a caption. Fill
    # the dark linework between coloured strands only inside the silhouette.
    hits = matches if direction == -1 else matches[:, ::-1]
    valid = np.flatnonzero(hits.any(axis=1))
    rim = np.interp(np.arange(len(hits)), valid, hits[valid].argmax(axis=1))
    margin = max(2, round(.16 * width))
    locks = (outside & (distance >= rim[:, None] - margin)
             & (rows <= valid[-1] + margin) & foreground)
    joined = _dominant(_brush(back | locks, .12 * width, cv2.MORPH_CLOSE) & foreground)
    if (joined & matches).sum() < .93 * matches.sum() or (joined & back).sum() < .95 * back.sum():
        return None

    # Keep a real shared band around both pivots, especially if the hand is
    # partially hidden behind a flared garment. Locate the narrow wrist first.
    span = end - start
    region = np.arange(start + round(span * .72), start + round(span * .90))
    wrist = int(region[arm[region].sum(axis=1).argmin()])
    elbow = (shoulder + wrist) // 2
    if elbow <= start or wrist <= elbow + width:
        return None
    overlap = max(2, round(width * .25))
    parts = {
        "arm_upper": arm & (rows < elbow + overlap),
        "arm_lower": arm & (rows >= elbow - overlap) & (rows < wrist + overlap),
        "hand": arm & (rows >= wrist - overlap),
    }
    if any(_dominant(m).sum() < m.sum() * .98 for m in parts.values()):
        return None
    evidence = dict(skin_pixels=int(core.sum()), hair_pixels=int(matches.sum()),
                    shoulder=shoulder, elbow=elbow, wrist=wrist, fingertip=end)
    return parts, joined, exterior | locks | arm, evidence


def _underpaint(pixels, source, root, hair, cover, direction, width):
    """Continue local strand colours under the moving arm, never the outline."""
    target = pixels[:, ::direction]
    visible = (root & hair)[:, ::direction]
    hidden = cover[:, ::direction]
    strip = max(2, round(width * .85))
    swatches = np.zeros((len(target), strip, 4), np.float32)
    starts = np.full(len(target), -1, np.int32)
    for row in np.flatnonzero(hidden.any(axis=1) & visible.any(axis=1)):
        start = hidden[row].argmax()
        near = np.flatnonzero(visible[row, :start])
        if not near.size or near[-1] < start - width:
            continue
        sample = near[-strip:]
        column = np.linspace(len(sample) - 1, 0, strip).astype(int)
        swatches[row, :, :3] = target[row, sample[column], :3]
        swatches[row, :, 3] = 1
        starts[row] = start
    # Normalized filtering in strand-aligned coordinates avoids repeating
    # sleeve outlines and suppresses high-frequency transverse bands.
    smooth = cv2.GaussianBlur(swatches, (0, 0), max(.8, width * .09),
                              sigmaY=max(1., width * .3))
    extra = 0
    populated = np.flatnonzero(starts >= 0)
    for row in populated:
        start = starts[row]
        # Ease the hidden strand to a tip near its last observed scanline.
        length = min(strip, int((populated[-1] - row) * .65))
        run = np.flatnonzero(hidden[row, start:start + length])
        color = smooth[row, run, :3] / smooth[row, run, 3:]
        target[row, start + run, :3] = np.clip(color, 0, 255).astype(np.uint8)
        target[row, start + run, 3] = source[row, ::direction][start + run, 3]
        extra += len(run)
    return extra


def _stray_skirt(mask, rgba, width, legs):
    """Discard only off-garment flecks clinging to the lower limbs."""
    labels, stats = _components(mask)
    if len(stats) < 2 or not legs.any():
        return mask
    largest = int(stats[:, 4].argmax())
    bottom = int(stats[largest, 1] + stats[largest, 3])
    close_to_leg = _brush(legs, width * .2)
    background = rgba[::4, ::4][rgba[::4, ::4, 3] == 0, :3]
    background = np.median(background, axis=0) if len(background) else None
    remove = []
    for i, (x, y, w, h, area) in enumerate(stats):
        if i == largest or y < bottom - width * .25 or area > width ** 2 * .5:
            continue
        roi = np.s_[y:y+h, x:x+w]
        island = labels[roi] == i + 1
        if not (close_to_leg[roi] & island).any():
            continue
        colors = rgba[roi][island]
        if (area < width ** 2 * .07 or np.median(colors[:, 3]) < 128
                or (background is not None
                    and np.linalg.norm(background - np.median(colors[:, :3], axis=0)) < 40)):
            remove.append(i + 1)
    return mask & ~np.isin(labels, remove)


def repair(output_dir: Path, rgba: np.ndarray, composed: dict) -> dict:
    """Reassign pixels in newly auto-composed PNGs, or return a no-op reason."""
    def skip(reason):
        return {"applied": False, "reason": reason}

    if (not isinstance(composed, dict) or not _REQUIRED.issubset(composed)
            or not isinstance(rgba, np.ndarray) or rgba.dtype != np.uint8
            or rgba.ndim != 3 or rgba.shape[2] != 4 or min(rgba.shape[:2]) < 64):
        return skip("missing_arm_evidence")
    if any(isinstance(v, dict) and (v.get("manual") or v.get("locked") or v.get("edited"))
           for v in composed.values()):
        return skip("preserve_user_edits")
    output_dir = Path(output_dir)
    foreground = rgba[:, :, 3] > 8
    occupied = np.flatnonzero(foreground.any(axis=1))
    if len(occupied) < 64:
        return skip("insufficient_foreground")
    height = int(np.ptp(occupied)) + 1
    masks = {}
    legs = {"thigh_R", "thigh_L", "calf_R", "calf_L", "sock_L", "sock_R"}
    for name in _REQUIRED | legs | {"cuff_R", "cuff_L", "accessories", "clothes_bottom", "waistband"}:
        if name not in composed:
            masks[name] = np.zeros_like(foreground)
            continue
        path = output_dir / f"{name}.png"
        meta = composed[name]
        origin = meta.get("path") if isinstance(meta, dict) else meta
        if (path.is_symlink() or not path.is_file() or path.stat().st_nlink != 1
                or (origin and Path(origin).resolve() != path.resolve())):
            return skip("missing_composed_png")
        with Image.open(path) as im:
            if im.size != foreground.shape[::-1] or "A" not in im.getbands():
                return skip("unexpected_format")
            masks[name] = np.asarray(im.getchannel("A")) > 8
        if name in _REQUIRED and not masks[name].any():
            return skip("empty_layer")

    ycc = cv2.cvtColor(rgba[:, :, :3], cv2.COLOR_RGB2YCrCb)
    face = np.median(ycc[masks["face"]], axis=0)
    fringe = np.median(ycc[masks["hair_front"]], axis=0)
    shirt = np.median(ycc[masks["clothes_top"]], axis=0)
    if (face[1] < 133 or np.linalg.norm(face[1:] - fringe[1:]) < 28
            or np.linalg.norm(fringe[1:] - shirt[1:]) < 16):
        return skip("ambiguous_palette")
    skin = (_close_color(ycc, face, 19) & (ycc[:, :, 1] > 134)
            & (ycc[:, :, 0] > .61 * face[0]) & foreground)
    labels, _ = _components(_brush(skin, .0024 * height, cv2.MORPH_CLOSE))
    hair = _close_color(ycc, fringe, 18) & (ycc[:, :, 0] > face[0] * .35)
    textile = (_close_color(ycc, shirt, 15) & (ycc[:, :, 0] > .65 * shirt[0])
               & ~skin & foreground)
    torso_x = float(np.median(np.nonzero(masks["clothes_top"])[1]))
    roots = sorted(("hair_back_right", "hair_back"),
                   key=lambda name: np.median(np.nonzero(masks[name])[1]))
    spill = ("waistband", "clothes_bottom", "accessories")
    stray = masks["waistband"] | masks["clothes_bottom"] | masks["accessories"]
    moved = np.zeros_like(foreground)
    changes, details, backing = {}, {}, {}
    shirt_mask = masks["clothes_top"].copy()
    for side in _SIDES:
        old = [masks[f"{key}_{side}"] for key in _ARM]
        track = _track(labels, old, torso_x, height)
        if track is None:
            return skip("no_split_hand_and_exposed_arm")
        root = roots[int(track[-1] > 0)]
        if root in changes:
            return skip("not_bilateral")
        result = _trace(track, old, textile, hair, foreground, masks[root], stray)
        if result is None:
            return skip("uncertain_sleeve_or_hair")
        parts, changes[root], covered, details[side] = result
        changes.update({f"{name}_{side}": mask for name, mask in parts.items()})
        # Amodal shirt extrapolation can sit *above* the exposed arm when the
        # old proximal hand fragment is moved back to the hand. Trim it too.
        shirt_mask &= ~(parts["arm_upper"] & _brush(track[0], track[3] * .24))
        backing[root] = (parts["arm_upper"] | parts["arm_lower"], -track[-1], track[3])
        moved |= covered

    if not np.array_equal(shirt_mask, masks["clothes_top"]):
        changes["clothes_top"] = _dominant(shirt_mask)
    width = float(np.mean([v[2] for v in backing.values()]))
    lower_limbs = np.logical_or.reduce([masks[k] for k in legs])
    for name in spill:
        mask = masks[name]
        if not (mask & moved).any():
            continue
        rest = mask & ~moved
        if name == "clothes_bottom":
            rest = _stray_skirt(rest, rgba, width, lower_limbs)
        if name == "accessories" and rest.sum() < .03 * mask.sum():
            # An independent earring or badge must survive. Only collapse
            # slivers touching the repaired area, not arbitrary small details.
            rest &= ~_brush(moved, width * .15)
        changes[name] = rest
    for side in _SIDES:
        sock, thigh = f"sock_{side}", f"thigh_{side}"
        island = masks[sock] & ~_dominant(masks[sock])
        if (0 < island.sum() < width ** 2 * .2 and masks[thigh].any()
                and (island & _brush(masks[thigh], width * .25)).sum() > .75 * island.sum()):
            changes[sock] = masks[sock] & ~island
            changes[thigh] = masks[thigh] | island
    merged = [f"cuff_{side}" for side in _SIDES if f"cuff_{side}" in composed]
    removed = [name for name, mask in changes.items() if not mask.any()] + merged
    added = 0
    for name, mask in changes.items():
        if name in removed:
            continue
        path = output_dir / f"{name}.png"
        if name in spill or name in legs or name == "clothes_top":
            with Image.open(path) as im:
                pixels = np.array(im.convert("RGBA"))
            extra = mask & ~masks[name]
            pixels[extra] = rgba[extra]
        else:
            pixels = rgba.copy()
        pixels[~mask] = 0
        if name in backing:
            added += _underpaint(pixels, rgba, mask, hair, *backing[name])
        Image.fromarray(pixels).save(path)
    # Only current automatic output slots, never directory scans, imports,
    # arbitrary paths from metadata, or layers outside this composition.
    for name in removed:
        (output_dir / f"{name}.png").unlink()
        composed.pop(name)
    return {"applied": True, "reason": "bilateral_exposed_arm_and_hair",
            "sides": details, "changed": sorted(changes), "merged": merged,
            "removed_layers": sorted(removed),
            "hidden_hair_pixels": added}
