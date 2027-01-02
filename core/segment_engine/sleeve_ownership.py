"""Repair high-confidence bilateral sleeve breaks in freshly composed PNGs.

Use independent signals: palms, cloth, an intervening accessory, the outer
silhouette on both sides and a pinch at each wrist. Ambiguous poses are left
alone. The caller runs this on newly generated layers, never on edited PSDs.
"""
from pathlib import Path

import cv2
import numpy as np
from PIL import Image


def _components(mask):
    _, labels, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8))
    return labels, stats[1:]


def _main(mask):
    labels, stats = _components(mask)
    return labels == (1 + stats[:, 4].argmax()) if len(stats) else mask


def _near(mask, radius):
    return cv2.dilate(mask.astype(np.uint8), np.ones((3, 3), np.uint8),
                      iterations=max(1, round(radius))) > 0


def _profile(alpha, start, stop):
    """From either outside edge, track opaque runs towards the torso."""
    span = stop - start
    view = alpha[start:stop]
    if not view.any(axis=1).all():
        return None
    outside = []
    widths = []
    xs = np.arange(view.shape[1])
    for slab in (view, view[:, ::-1]):
        edge = slab.argmax(axis=1)
        inside = np.where((xs > edge[:, None]) & ~slab, xs, len(xs)).min(axis=1)
        outside.append(edge)
        widths.append(inside - edge)
    left, right = outside[0], len(xs) - 1 - outside[1]
    center = (left + right) / 2
    if (np.percentile(abs(center - np.median(center)), 90) > .045 * span
            or min(left.min(), outside[1].min()) < 1):
        return None
    # Estimate a missing interior opening from the opposite sleeve. Require
    # exposed, clearly separated wrists on *both* sides further down.
    row = np.arange(span)
    short = np.minimum(*widths)
    valid = (short < .34 * span) & (short < (right - left) * .38)
    candidates = np.flatnonzero((row > .18 * span) & valid)
    wrists = (row > .72 * span) & (row < .93 * span)
    if (not len(candidates) or candidates[0] > .55 * span
            or valid[wrists].mean() < .9
            or (np.maximum(*widths)[wrists] < .3 * span).mean() < .85
            or right[wrists].mean() - right[:span // 5].mean() < .12 * span):
        return None

    split = int(candidates[0])
    # Ignore brief broken outlines when locating the sleeve bulge.
    smooth = np.convolve(np.minimum(short, .35 * span), np.ones(5) / 5, 'same')
    search = (row > split + 2) & (row < .7 * span) & valid
    if not search.any():
        return None
    peak = int(np.argmax(np.where(search, smooth, 0)))
    if smooth[peak] < max(.1 * span, 1.35 * np.median(short[wrists])):
        return None
    narrow = np.flatnonzero((row > peak) & (smooth < smooth[peak] * .65))
    if not len(narrow) or not .5 * span < narrow[0] < .82 * span:
        return None
    return left, right, widths, split, peak, int(narrow[0])


def _trace(rgba, profile, start, stop, direction):
    """Recover one hanging arm between the shoulder line and its fingertip."""
    span = stop - start
    left, right, widths, split, peak, wrist = profile
    outer = left if direction == 1 else right
    own, other = widths[::direction]
    row = np.arange(span)
    # Across a trapped background pocket the visible run includes the whole
    # chest. Borrow width only for those rows, keeping natural asymmetry.
    unreliable = (own > .36 * span) | (own > (right - left) * .4)
    width = np.where(unreliable, np.minimum(own, other) + 1, own)
    first = np.median(width[split:split+4])
    inner = outer + direction * width
    shoulder = outer[0] + direction * (right[0] - left[0]) * .12
    inner[:split] = np.linspace(shoulder, outer[split] + direction * first,
                                split, endpoint=False)
    alpha = rgba[..., 3] > 8
    xs = np.arange(alpha.shape[1])
    distance = (xs - inner[:, None]) * direction
    arm = np.zeros_like(alpha)
    arm[start:stop] = alpha[start:stop] & (distance < 0)
    arm = _main(arm)
    # Include narrow finger clefts beyond the first run on the last rows.
    # Foreground pixels only, without painting over the transparent cleft.
    fingers = arm[start+wrist:stop]
    fingers |= (_near(fingers, .023*span) & alpha[start+wrist:stop]
                & (distance[wrist:] <= .04*span))

    elbow = round((split + peak) * .5)
    yy = np.arange(len(alpha))[:, None] - start
    cloth = arm & (yy >= split) & (yy < wrist)
    palm = arm & (yy > wrist + (span-wrist)*.4)
    if min(cloth.sum(), palm.sum()) < 20:
        return None
    fabric = np.median(rgba[cloth, :3], axis=0)
    skin = np.median(rgba[palm, :3], axis=0)
    # Require different materials, and a warm exposed palm. In particular,
    # do not bisect bare arms, long locks, gloves or a second piece of fabric.
    if (skin[0]-skin[2] < 8 or skin[0] < 100
            or skin[0]-skin[2] - (fabric[0]-fabric[2]) < 12):
        return None
    end = wrist + (span-wrist)//2
    colors = []
    for i in range(wrist, end):
        sample = rgba[start+i, arm[start+i], :3]
        colors.append(np.median(sample, axis=0) if len(sample) else fabric)
    handlike = np.linalg.norm(np.asarray(colors)-skin, axis=1) < 40
    onset = np.flatnonzero(handlike[1:] & handlike[:-1])
    if not len(onset) or onset[0] < max(2, round(.018 * span)):
        return None
    palm_start = wrist + int(onset[0])
    # The actual cloth overlaps in the bend rather than a painted flat cap.
    pad = max(2, round(.055 * span))
    joint = max(2, round(.035 * span))
    # Taper the overlap towards the two outside edges to avoid a rectangular
    # corner on the silhouette when the arm bends through a large angle.
    radius = np.maximum(1., abs(inner-outer) * .5)
    side = (xs - (outer+inner)[:, None]*.5) / radius[:, None]
    cap = pad * np.sqrt(np.maximum(0., 1.-side**2))
    upper = arm.copy()
    upper[start:stop] &= row[:, None] <= elbow + cap
    lower = arm & (yy <= palm_start + joint)
    lower[start:stop] &= row[:, None] >= elbow - cap
    hand = arm & (yy >= palm_start - joint)
    cuff = arm & (yy >= wrist - joint) & (yy < palm_start)
    socket = np.zeros_like(alpha)
    taper = np.clip(1. - row / max(1, split), 0, 1)
    socket[start:stop] = (distance >= -(.065 * span * taper[:, None]))
    socket &= upper & (yy < split)
    return dict(arm_upper=upper, arm_lower=lower, hand=hand, cuff=cuff), socket, skin


def _matte_pocket(rgba, profile, start, stop):
    """Remove only near-white plugs matching a transparent opposite gap."""
    left, right, widths, split, peak, wrist = profile
    view = rgba[start:stop]
    opaque = view[..., 3] > 8
    row, col = np.indices(opaque.shape)
    reflected = left[:, None] + right[:, None] - col
    mirror = opaque[row, np.clip(reflected, 0, opaque.shape[1]-1)]
    radius = np.minimum(col-left[:, None], right[:, None]-col)
    inside = (radius >= np.minimum(*widths)[:, None]) & (radius < (right-left)[:, None]*.45)
    candidate = opaque & ~mirror & inside & (row >= split) & (row < wrist)
    rgb = view[..., :3]
    white = (rgb.min(axis=-1) >= 233) & (np.ptp(rgb, axis=2) < 17)
    labels, stats = _components(candidate)
    gap = np.zeros(rgba.shape[:2], bool)
    for i, (x, y, w, h, area) in enumerate(stats, 1):
        if area < max(12, .002 * (stop-start)**2) or h < .09*(stop-start):
            continue
        region = labels == i
        if white[region].mean() >= .72:
            gap[start:stop] |= _near(region, max(1, .018*(stop-start))) & white & opaque
    return gap


def repair(output_dir: Path, rgba: np.ndarray, composed: dict) -> dict:
    """Repair split sleeves after composition, returning only JSON-safe facts."""
    unchanged = {"applied": False}
    if not isinstance(composed, dict) or rgba.ndim != 3 or rgba.shape[2] != 4:
        return unchanged
    sides = ("L", "R")
    arms = {f"{key}_{side}" for key in ("arm_upper", "arm_lower", "hand") for side in sides}
    needed = arms | {"accessories", "clothes_top", "clothes_bottom", "face"}
    if not needed.issubset(composed):
        return unchanged
    paths = {key: Path(output_dir) / (key + ".png") for key in
             (needed | {"cuff_L", "cuff_R", "waistband", "skirt_inner"})
             if key in composed}
    pixels, masks = {}, {}
    for key, path in paths.items():
        if path.is_symlink() or not path.is_file():
            return unchanged
        with Image.open(path) as img:
            if img.size != (rgba.shape[1], rgba.shape[0]):
                return unchanged
            pixels[key] = np.array(img.convert("RGBA"))
        masks[key] = pixels[key][..., 3] > 8
        if not masks[key].any():
            return unchanged
    tops = [int(np.nonzero(masks[k])[0].min()) for k in
            ("arm_upper_L", "arm_upper_R", "clothes_top")]
    tips = [int(np.nonzero(masks["hand_"+s])[0].max()) for s in sides]
    start, stop = min(tops), max(tips) + 1
    span = stop-start
    if (span < 52 or np.ptp(tops) > .16*span or np.ptp(tips) > .12*span
            or any(np.nonzero(masks["hand_"+s])[0].min() < start + .55*span for s in sides)):
        return unchanged

    # An accessory must actually bridge the separated forearm and palm.
    labels, stats = _components(masks["accessories"])
    broken = []
    for side in sides:
        hand = masks["hand_"+side]
        lower = masks["arm_lower_"+side]
        if (hand & _near(lower, .055*span)).any():
            continue
        near_hand = set(np.unique(labels[_near(hand, .03*span)]))
        near_lower = set(np.unique(labels[_near(lower, .045*span)]))
        if any(stats[i-1, 4] > .006*span**2 for i in (near_hand & near_lower)-{0}):
            broken.append(side)
    if not broken:
        return unchanged
    fg = rgba[..., 3] > 8
    profile = _profile(fg, start, stop)
    if profile is None:
        return unchanged
    face_mask = masks["face"] & fg
    if not face_mask.any():
        return unchanged
    face = np.median(rgba[face_mask, :3], axis=0)
    traces, all_arms, sockets = {}, np.zeros_like(fg), np.zeros_like(fg)
    left, right = profile[:2]
    midpoint = np.median(left + right) / 2
    directions = set()
    for side in sides:
        hand = masks["hand_"+side]
        direction = 1 if np.median(np.nonzero(hand)[1]) < midpoint else -1
        trace = _trace(rgba, profile, start, stop, direction)
        if trace is None:
            return unchanged
        parts, socket, sample = trace
        area = parts["arm_upper"] | parts["arm_lower"] | parts["hand"]
        if (np.linalg.norm(sample - face) > 110 or direction in directions
                or any((area & masks[k+"_"+side]).sum() < fraction * masks[k+"_"+side].sum()
                       for k, fraction in (("hand", .78), ("arm_lower", .55), ("arm_upper", .16)))):
            return unchanged
        directions.add(direction)
        all_arms |= area
        sockets |= socket
        traces.update({k+"_"+side: v for k, v in parts.items() if k+"_"+side in masks})
    acc = masks["accessories"]
    if (acc & all_arms).sum() < .45 * acc.sum():
        return unchanged
    gap = _matte_pocket(rgba, profile, start, stop) & ~all_arms
    # Small antialiased pieces of the inner sleeve edge can survive on
    # clothing layers after the main sleeve changes owner. Reassign only
    # detached pieces touching the new forearm and bound by the opening.
    previous = np.logical_or.reduce([masks[k] for k in traces])
    border = previous & ~all_arms & ~gap
    for name in ("clothes_top", "clothes_bottom", "waistband"):
        if name not in masks:
            continue
        ids, details = _components(masks[name] & ~all_arms & ~gap)
        small = np.r_[False, details[:, 4] < .001*span**2]
        border |= small[ids]
    rim = border & _near(gap, 2) & fg
    gap |= rim & (rgba[..., :3].min(axis=2) >= 238)
    rim &= ~gap
    for side in sides:
        for segment in ("arm_lower_", "arm_upper_"):
            part = traces[segment+side]
            recovered = rim & _near(part, 1)
            part |= recovered
            all_arms |= recovered
    # Keep independent jewellery. Rejoin small skirt slivers only when both
    # surrounded by fabric and contiguous with that fabric in the source.
    skirt = masks["clothes_bottom"]
    hems = np.zeros_like(fg)
    touching = set(np.unique(labels[all_arms]))
    for i, (_, _, _, _, size) in enumerate(stats, 1):
        if size > .01*span**2 or i in touching:
            continue
        patch = labels == i
        contact = _near(patch, 1) & ~patch & fg
        if (contact.sum() >= 5 and (contact & skirt).sum() >= .65 * contact.sum()
                and np.nonzero(patch)[0].min() > start + .75*span):
            hems |= patch
    # Anything incorrectly included in the upper arms belongs back under
    # the chest. Do not invent skin, colours or alpha beyond the source.
    old_upper = masks["arm_upper_L"] | masks["arm_upper_R"]
    returning = previous & fg & ~all_arms & ~gap
    top = returning & old_upper
    updated = {}
    for name, mask in traces.items():
        layer = np.zeros_like(rgba)
        layer[mask] = rgba[mask]
        updated[name] = layer
    for name in ("clothes_top", "clothes_bottom", "skirt_inner", "waistband", "accessories"):
        if name not in pixels:
            continue
        layer = pixels[name]
        layer[all_arms | gap] = 0
        if name == "clothes_top":
            layer[top | sockets] = rgba[top | sockets]
        elif name == "clothes_bottom":
            restore = (returning & ~top) | hems
            layer[restore] = rgba[restore]
        elif name == "accessories":
            layer[hems] = 0
        updated[name] = layer
    # Only the automatic accessory layer may disappear, and only when every
    # one of its visible pixels has a new owner. Never write an empty limb.
    removed = [k for k, layer in updated.items() if not (layer[..., 3] > 8).any()]
    if removed and (removed != ["accessories"] or (acc & ~(all_arms | hems)).any()):
        return unchanged
    for name, layer in updated.items():
        if name not in removed:
            Image.fromarray(layer).save(paths[name])
    if removed:
        (Path(output_dir) / "accessories.png").unlink()
        composed.pop("accessories")
    return {"applied": True, "separated_palms": broken,
            "recovered_accessory_px": int((acc & all_arms).sum()),
            "recovered_torso_px": int(top.sum()), "returned_hem_px": int(hems.sum()),
            "removed_matte_px": int(gap.sum()), "removed_layers": removed,
            "arm_overlap_px": {s: int((traces["arm_upper_"+s] & traces["arm_lower_"+s]).sum())
                               for s in sides}}
