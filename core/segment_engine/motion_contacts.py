"""Correct local ownership at high-confidence contacts, before splitting sides.

Nothing here paints visible detail. A successful correction transfers original
pixels between semantic owners, so their union and RGBA values stay intact.
"""

import numpy as np
from PIL import Image


def clean_dark_backdrop(original, cutout):
    """Trim gradual dark halos only if connected to a nearly flat perimeter.

    Input must be the original opaque artwork. A bounded floating-range fill
    walks low-contrast gradients, but cannot cross line art or reach enclosed
    shadows. Never change an artist-supplied alpha channel.
    """
    import cv2

    src = np.asarray(original)
    if src.ndim != 3 or src.shape[2] != 4 or src[:, :, 3].min() < 251:
        return cutout, 0
    h, w = src.shape[:2]
    if min(h, w) < 64 or cutout.size != (w, h):
        return cutout, 0
    frame = np.concatenate((src[0], src[-1], src[:, 0], src[:, -1]))[:, :3]
    base = np.median(frame, axis=0)
    if base.max() > 105 or np.percentile(abs(frame - base).max(axis=1), 90) > 10:
        return cutout, 0

    alpha = np.asarray(cutout.getchannel("A"))
    area = int((alpha > 8).sum())
    if area < 0.03 * h * w:
        return cutout, 0
    rgb = np.ascontiguousarray(src[:, :, :3])
    mask = np.ones((h+2, w+2), np.uint8)
    # Bound the total colour drift as well as the neighbour-to-neighbour
    # step to avoid flooding across a smooth change of material.
    mask[1:-1, 1:-1] = cv2.inRange(
        rgb, np.maximum(0, base-42), np.minimum(255, base+42)) == 0
    flags = 4 | cv2.FLOODFILL_MASK_ONLY | (255 << 8)
    for x, y in ((0, 0), (w-1, 0), (0, h-1), (w-1, h-1)):
        if alpha[y, x] <= 8 and not mask[y+1, x+1]:
            cv2.floodFill(rgb, mask, (x, y), 0, (3,)*3, (3,)*3, flags)
    remove = (mask[1:-1, 1:-1] == 255) & (alpha > 8)
    count = int(remove.sum())
    if not .015 * area < count < .35 * area:
        return cutout, 0
    out = np.array(cutout)
    out[remove] = 0
    return Image.fromarray(out), count


def _boot_lip(component, height):
    """Find a sustained narrow-to-wide transition, ignoring short ribbons."""
    widths = component.sum(axis=1)
    radius = max(3, round(height * .018))
    rows = np.arange(round(height * .11), round(height * .30))
    window = np.lib.stride_tricks.sliding_window_view(widths, radius)
    above = np.median(window[rows-radius], axis=1)
    below = np.median(window[rows], axis=1)
    broad = (below > 1.50*above) & (below-above > .020*height)
    broad &= (above > .018*height) & (below < .15*height)
    if not broad.any():
        return None
    # Start at the first real widening near the strongest transition,
    # not the row where the median happens to cross the threshold.
    i = np.argmax((below-above)*broad)
    start = rows[i]-radius
    changes = np.flatnonzero(widths[start:rows[i]+radius] > 1.12*above[i])
    return int(start + changes[0]) if changes.size else None


def _trace_thigh(garment, skin_distance, columns, height):
    """Follow exposed skin back to the hem, bridging short garter stripes."""
    import cv2

    width = len(columns)
    if not .025*height < width < .11*height:
        return None
    center = np.median(columns)
    matched = garment & (skin_distance < 76)
    # Only accept rows supported near the independent trouser/leg endpoint.
    x = np.arange(garment.shape[1])
    zone = abs(x-center) < width
    strong = np.flatnonzero((matched & zone).sum(axis=1) > .42*width)
    if not strong.size or len(garment)-strong[-1] > .06*height:
        return None
    breaks = np.flatnonzero(np.diff(strong) > .028*height)
    strong = strong[breaks[-1]+1:] if breaks.size else strong
    if len(strong) < .035*height:
        return None
    # The cast shadow immediately below the hem is darker than the face.
    # Include it only beside confirmed skin and inside the traced corridor.
    near = garment & (skin_distance < 125) & zone
    near[:max(0, strong[0]-round(.014*height))] = False
    rows = np.flatnonzero(near.sum(axis=1) >= .34*width)
    left, right = [], []
    for y in rows:
        xs = np.flatnonzero(near[y])
        gaps = np.flatnonzero(np.diff(xs) > .14*width)
        runs = np.split(xs, gaps+1)
        span = max(runs, key=len)
        if .84*width <= len(span) <= 1.55*width and abs(np.mean(span)-center) < .8*width:
            left.append((y, span[0]))
            right.append((y, span[-1]))
    if len(left) < .035*height:
        return None
    y = np.arange(len(garment))
    # Do not follow isolated pale marks inside a strap. Interpolate across
    # missing rows using the intact contours on either side of the stripe.
    widths = np.subtract(np.array(right)[:, 1], np.array(left)[:, 1])
    keep = widths >= .92*np.median(widths)
    lo = np.interp(y, *np.array(left)[keep].T)
    hi = np.interp(y, *np.array(right)[keep].T)
    inside = (x >= lo[:, None]-1) & (x <= hi[:, None]+1)
    # Only add contiguous supported shadow at the upper edge.
    supported = cv2.morphologyEx(near.astype(np.uint8), cv2.MORPH_OPEN, np.ones((4, 3), np.uint8))
    onset = np.where(supported.any(axis=0), supported.argmax(axis=0)-1, len(near))
    return garment & inside & (y[:, None] >= onset) & (y[:, None] >= left[0][0]-round(.018*height))


def _peeled_edge(mask, distance):
    """Pixels that become uncovered by moving this part to either side."""
    covered = np.zeros_like(mask)
    if 2*distance < mask.shape[1]:
        covered[:, distance:-distance] = mask[:, 2*distance:] & mask[:, :-2*distance]
    return mask & ~covered


def repair_lower_contacts(parts, rgba):
    """Group a displaced boot shaft and the exposed legs with their joints.

    Only paired independent legs, with actual footwear seeds, allow a repair.
    Long skirts, touching boots and ambiguous hems keep the input partition.
    """
    import cv2

    stats = {"boot_recovered_px": 0, "hem_recovered_px": 0}
    if not {"footwear", "legs", "clothes_bottom", "face"} <= parts.keys():
        return stats
    if rgba.shape[2] < 4 or not parts["face"].any():
        return stats
    fg = rgba[:, :, 3] > 8
    ys = np.flatnonzero(fg.any(axis=1))
    if not ys.size or ys[-1]-ys[0] < 200:
        return stats
    h = int(ys[-1]-ys[0]+1)
    start, end = int(ys[0]) + round(.58*h), int(ys[-1])+1
    _, ids, boxes, _ = cv2.connectedComponentsWithStats(fg[start:end].astype(np.uint8))
    seeds = parts["footwear"][start:end]
    legs = parts["legs"][start:end]
    pair = []
    for i in np.unique(ids[seeds]):
        if not i or boxes[i, 1] != 0 or boxes[i, 3] < .36*h:
            continue
        component = ids == i
        if (seeds & component).sum() < .002*h*h or (legs & component).sum() < .005*h*h:
            continue
        pair.append(component)
    if len(pair) != 2:
        return stats

    lips = [_boot_lip(m, h) for m in pair]
    if None not in lips and abs(lips[0]-lips[1]) < .04*h:
        # Only transfer pixels that would otherwise stay behind when a boot
        # moves. Never take from hair, props, or an existing separate stocking.
        transfer = np.zeros_like(fg)
        for mask, lip in zip(pair, lips):
            transfer[start+lip:end] |= mask[lip:]
        donors = ("legs", "accessories")
        # A high-contrast shaft can be labelled as a tail. Accept only an
        # isolated false positive fully contained in one paired boot. Real
        # tails extending to the torso or beyond the boots are untouched.
        tail = parts.get("tail")
        if tail is not None and tail.any():
            first = int(np.flatnonzero(tail.any(axis=1))[0])
            for mask, lip in zip(pair, lips):
                if (first >= start+lip-round(.01*h)
                        and (tail[start:end] & mask).sum() == tail.sum()):
                    donors += ("tail",)
                    if first < start+lip:
                        transfer[first:start+lip] |= mask[first-start:lip]
                    break
        eligible = parts["legs"] | parts.get("accessories", False)
        if "tail" in donors:
            eligible |= tail
        # Rehearse a short sideways motion on the original mask. Only
        # repair if both candidate boots expose material on the wrong layer.
        step = max(2, round(.018*h))
        edge = _peeled_edge(transfer[start:end], step)
        misplaced = edge & ~seeds
        transfer &= eligible
        exposed = misplaced & transfer[start:end]
        stats.update(boot_peel_shift_px=step, boot_static_edge_before_px=int(misplaced.sum()),
                     boot_static_edge_after_px=int(misplaced.sum()))
        if all((m & transfer[start:end]).sum() > .003*h*h and
               (m & exposed).sum() > .001*h*h for m in pair):
            for name in donors:
                if name in parts:
                    parts[name] = parts[name] & ~transfer
                    if not parts[name].any():
                        del parts[name]
            parts["footwear"] = parts["footwear"] | transfer
            stats["boot_recovered_px"] = int(transfer.sum())
            stats["boot_static_edge_after_px"] = int((edge & ~parts["footwear"][start:end]).sum())

    hem = np.s_[start-round(.17*h):start]
    garment = parts["clothes_bottom"][hem]
    if not garment.any():
        return stats
    skin = np.median(rgba[parts["face"], :3], axis=0).astype(np.float32)
    distance = np.linalg.norm(rgba[hem][:, :, :3]-skin, axis=2)
    traces = [_trace_thigh(garment, distance, np.flatnonzero(m[0]), h) for m in pair]
    if any(t is None or not t.any() for t in traces):
        return stats
    tops = [np.flatnonzero(t.any(axis=1))[0] for t in traces]
    if abs(tops[0]-tops[1]) > .045*h or (traces[0] & traces[1]).any():
        return stats
    reclaim = np.zeros_like(fg)
    reclaim[hem] = traces[0] | traces[1]
    parts["clothes_bottom"] = parts["clothes_bottom"] & ~reclaim
    parts["legs"] = parts["legs"] | reclaim
    stats["hem_recovered_px"] = int(reclaim.sum())
    return stats


def overlap_boot_cuff(calf, cuff):
    """Continue the calf texture under an opaque cuff at a horizontal cut.

    Returns the number of supported new pixels. The occluded band mirrors
    the leg, never the boot, so it cannot duplicate a lace during rotation.
    """
    if calf is None or cuff is None or calf.shape != cuff.shape:
        return 0
    rows = np.flatnonzero((calf[..., 3] > 128).any(axis=1))
    cuff_rows = np.flatnonzero((cuff[..., 3] > 128).any(axis=1))
    if not rows.size or not cuff_rows.size or rows[-1]+1 != cuff_rows[0]:
        return 0
    seam = int(cuff_rows[0])
    columns = calf[seam-1, :, 3] == 255
    width = int(columns.sum())
    if width < 8 or (columns & (cuff[seam, :, 3] == 255)).sum() < width*.65:
        return 0
    depth = min(round(width*.4), len(cuff_rows), len(rows))
    dst = calf[seam:seam+depth]
    src = calf[seam-depth:seam][::-1]
    protected = cuff[seam:seam+depth, :, 3] == 255
    extend = protected & (dst[..., 3] == 0) & (src[..., 3] == 255) & columns
    extend = np.logical_and.accumulate(extend, axis=0)
    dst[extend] = src[extend]
    return int(extend.sum())


def make_skirt_lining(parts, rgba):
    """Interpolate fabric *behind* paired thighs under an overhanging hem.

    Both edges on each row must be bounded by adjacent opaque skirt texels.
    No material is created outside the original fully opaque leg coverage.
    """
    if "skirt_side" in parts or not {"thigh_L", "thigh_R", "clothes_bottom"} <= parts.keys():
        return None
    skirt = parts["clothes_bottom"].copy()
    for name, mask in parts.items():
        if name.startswith(("skirt_hem", "skirt_inner")):
            skirt |= mask
    skirt &= rgba[..., 3] == 255
    hem_rows = np.flatnonzero(skirt.any(axis=1))
    if not hem_rows.size:
        return None
    bands = []
    for name in ("thigh_L", "thigh_R"):
        leg = parts[name] & (rgba[..., 3] == 255)
        rows = np.flatnonzero(leg.any(axis=1))
        if not rows.size or hem_rows[-1]-rows[0] < 8:
            return None
        width = int(np.median(leg[rows].sum(axis=1)))
        if width < 8:
            return None
        band = []
        for y in rows[rows <= hem_rows[-1]]:
            xs = np.flatnonzero(leg[y])
            left, right = xs[0], xs[-1]+1
            if right-left > width*1.7:
                continue
            gap = max(5, width//3)
            a = np.flatnonzero(skirt[y, max(0, left-gap):left]) + max(0, left-gap)
            b = np.flatnonzero(skirt[y, right:right+gap]) + right
            if min(len(a), len(b)) < 3 or max(left-a[-1], b[0]-right) > max(3, width//10):
                continue
            # Skip the dark outline where possible, sample interior cloth.
            start = np.median(rgba[y, a[:-1], :3], axis=0)
            end = np.median(rgba[y, b[1:], :3], axis=0)
            band.append((y, xs, start, end))
        if len(band) < max(8, width//3):
            return None
        bands.append(band)
    out = np.zeros_like(rgba)
    for band in bands:
        for y, xs, start, end in band:
            out[y, xs, :3] = np.linspace(start, end, len(xs))
            out[y, xs, 3] = 255
    return out
