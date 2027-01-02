"""Conservative, image-supported boundaries for an already segmented garment.

Only return a partition when local materials agree with the existing anatomy.
Neither routine can claim a pixel from an unrelated mask.
"""
from __future__ import annotations

import numpy as np


def hanging_wrist(arm, hand, face, rgba):
    """Recover a hanging palm and trace a bright trim across a dark sleeve.

    A hand hint can be only a fingertip, or a horizontal cut through a tilted
    wrist. A separated skin patch and a transverse trim allow a better cut.
    Keep gloves, bare arms, raised wrists and unsupported silhouettes intact.
    """
    import cv2

    if any(m is None or m.shape != arm.shape or not m.any() for m in (arm, hand, face)):
        return None
    if (rgba.ndim != 3 or rgba.shape[2] < 3 or rgba.shape[:2] != arm.shape
            or np.any(hand & arm)):
        return None
    y, x = np.nonzero(arm | hand)
    h = int(np.ptp(y)) + 1
    y0 = int(y.min())
    if h < 48 or np.median(np.nonzero(hand)[0]) < y0 + .70 * h:
        return None
    roi = np.s_[y0:y.max()+1, x.min():x.max()+1]
    hint = hand[roi]
    limb = hint | arm[roi]
    rgb = rgba[roi][..., :3].astype(np.float32)
    skin = np.median(rgba[..., :3][face], axis=0)
    diff = rgb - skin
    chroma = np.linalg.norm(diff - diff.mean(2, keepdims=True), axis=2)
    near = (np.linalg.norm(diff, axis=2) < 95) & (chroma < 21)
    yy, xx = np.indices(limb.shape)
    seeds = near & limb & (yy > .55 * h)
    if (seeds & hint).sum() < max(6, .18 * hint.sum()):
        return None

    # Preserve fingers separated by ink lines but require connection to the
    # hand hint. White lace above the wrist is not part of this component.
    pad = max(1, round(.009 * h))
    kernel = np.ones((2*pad+1,)*2, np.uint8)
    skin_band = cv2.morphologyEx(seeds.astype(np.uint8), cv2.MORPH_CLOSE, kernel)
    _, ids = cv2.connectedComponents(skin_band)
    votes = np.bincount(ids[seeds & hint])
    if len(votes) <= 1:
        return None
    palm = seeds & (ids == 1 + np.argmax(votes[1:]))
    if (palm.sum() < max(15, .045 * limb.sum()) or yy[palm].min() < .58*h
            or yy[palm].max() < .90*h or np.ptp(yy[palm]) < .09*h):
        return None

    # Project along the distal shaft. Fit using the central silhouette, not
    # the finger direction, which can be splayed to one side of the wrist.
    start = int(yy[palm].min())
    shaft = limb & (yy >= start-.30*h) & (yy < start-.03*h)
    if shaft.sum() < .08*limb.sum() or np.ptp(yy[shaft]) < .18*h:
        return None
    slope = np.polyfit(yy[shaft], xx[shaft], 1)[0]
    if abs(slope) > 1.35:
        return None
    along = (yy + slope*xx) / np.hypot(1., slope)
    wrist = np.percentile(along[palm], 2)
    depth = wrist - along
    luma = rgb.mean(2)
    sleeve = limb & (depth > .01*h) & (depth < .32*h)
    if not sleeve.any():
        return None
    shade = np.median(luma[sleeve])
    if np.median(luma[palm]) - shade < 65:
        return None

    # Locate a bright, narrow crosswise band between two darker fabrics.
    # Ignore isolated buttons and collars that are just a pale sleeve.
    bins = np.rint(depth).astype(int)
    in_range = limb & (bins >= 0) & (bins <= round(.32*h))
    n = np.bincount(bins[in_range], minlength=round(.32*h)+1)
    bright = in_range & (luma >= shade+80)
    votes = np.bincount(bins[bright], minlength=len(n))
    solid = (votes >= .42*n) & (n >= max(4, .55*n.max()))
    # Gold piping or the first palm pixels at depth zero are not the trim.
    trim = np.flatnonzero(solid & (np.arange(len(n)) >= .045*h))
    if len(trim) < max(2, .013*h):
        return None
    if trim.min() < .06*h or trim.max() > .27*h or np.ptp(trim) > .11*h:
        return None
    # Keep outline and nail colours. Never grow across the sleeve edge.
    reach = cv2.dilate(palm.astype(np.uint8), kernel).astype(bool)
    fingers = limb & ((depth <= 0) | (reach & (depth <= pad)))
    cuff = limb & ~fingers & (depth <= trim.max() + pad)
    rest = limb & ~(cuff | fingers)
    if not (.06*limb.sum() < fingers.sum() < .33*limb.sum()
            and .05*limb.sum() < cuff.sum() < .30*limb.sum() and rest.any()):
        return None
    if (fingers & hint).sum() < .62*hint.sum():
        return None
    result = []
    for local in (rest, cuff, fingers):
        full = np.zeros_like(arm, dtype=bool)
        full[roi] = local
        result.append(full)
    return tuple(result)


def neckline_bow(seed, garment, rgb, center, height):
    """Include a connected, bilateral dark bow on a lighter neckline.

    A tie must reach across the neck centre and end within a bounded
    garment area. A dark shirt, placket or single shoulder is not a bow.
    """
    import cv2

    if height < 24:
        return seed
    h, w = seed.shape
    ys = np.nonzero(seed)[0]
    if not len(ys):
        return seed
    mid = int(round(center))
    half = round(.57 * height)
    if mid < half or mid+half >= w:
        return seed
    y0 = int(ys.min())
    roi = np.s_[y0:min(h, y0+round(1.10*height)), mid-half:mid+half+1]
    local = garment[roi]
    lum = rgb[roi][..., :3].mean(2)
    level = np.median(lum[seed[roi]])
    if level < 155:
        return seed
    ink = local & (lum < level - 62)
    radius = max(1, round(height*.017))
    kernel = np.ones((2*radius+1,)*2, np.uint8)
    net = cv2.morphologyEx(ink.astype(np.uint8), cv2.MORPH_CLOSE, kernel)
    _, labels = cv2.connectedComponents(net)
    ids = labels[ink & seed[roi]]
    if not ids.size:
        return seed
    body = labels == np.argmax(np.bincount(ids))
    by, bx = np.nonzero(body)
    if (len(by) < .16 * height**2 or len(by) > .59 * height**2
            or np.ptp(by) < .43 * height or np.ptp(bx) < .45 * height
            or by.max() >= len(local)-1 or bx.min() == 0 or bx.max() == 2*half
            or (body & body[:, ::-1]).sum() < .58*len(by)):
        return seed
    if (local & ~body).sum() < .30*len(by) or body.sum() > .30*garment.sum():
        return seed
    # Enclosed reflections, gems and light collar corners move with the
    # material. Do not bridge the open area between the two hanging ends.
    connected = (body | seed[roi]).astype(np.uint8)
    contours, _ = cv2.findContours(connected, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    cv2.drawContours(connected, contours, -1, 1, cv2.FILLED)
    expanded = seed.copy()
    expanded[roi] |= local & connected.astype(bool)
    return expanded
