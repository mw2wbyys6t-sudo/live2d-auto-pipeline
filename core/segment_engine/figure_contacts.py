"""Visible clothing joins in confirmed full-body portrait parses.

These helpers return masks in source coordinates. They never fill an absent
hand, cut across authored layers or introduce a new user-facing split mode.
"""
from __future__ import annotations

import cv2
import numpy as np


def divide_trousers(lower, rgb, waist, shoe, span):
    """Estimate the seam from the feet up, independently of the face centre.

    A row votes with the mid-point of an empty cleft or contrasting piping.
    Votes are regularised against the shoe centre so stripes on a single leg
    cannot pull the seam across the other leg.
    """
    boot_y, boot_x = np.nonzero(lower[shoe:])
    if len(boot_x) < 48 or shoe <= waist or span < 28:
        return None
    bottom = int(boot_y.max()) + shoe
    center = float(np.percentile(boot_x, [2, 98]).mean())
    width = lower.shape[1]
    r = max(5, round(.13*span))
    c = round(center)
    if c-2*r < 0 or c+2*r >= width:
        return None
    allrows = np.arange(waist, bottom+1)
    mid = np.arange(c-r, c+r+1)
    inside = np.ix_(allrows, mid)
    luma = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype(np.int16)
    # A white outline on both black legs, or a dark crease on light cloth.
    ref = luma[inside]
    a = ref - luma[np.ix_(allrows, mid-2*r)]
    b = ref - luma[np.ix_(allrows, mid+2*r)]
    contrast = np.minimum(np.abs(a), np.abs(b))
    lines = (contrast > 58) & ((a > 0) == (b > 0))
    gap = ~lower[inside]
    active = lower[allrows, c-2*r] & lower[allrows, c+2*r]
    votes = np.full(len(allrows), np.nan)
    for k in np.flatnonzero(active):
        pixels = np.flatnonzero(gap[k] if gap[k].any() else lines[k])
        if not pixels.size or pixels[0] == 0 or pixels[-1] == 2*r:
            continue
        left, right = mid[pixels[0]], mid[pixels[-1]]
        if right-left > r*1.6 or abs((left+right)*.5-center) > r*.73:
            continue
        votes[k] = .5*(left+right+1)
    good = np.isfinite(votes)
    if good.mean() < .15:
        return None
    pivot = float(np.median(votes[good]))
    if abs(pivot-center) > .09*span:
        return None
    track = np.interp(allrows, allrows[good], votes[good])
    track = cv2.medianBlur(track.astype(np.float32)[:, None], 5).ravel()
    # Suppress high-frequency jitter while following a slight bend.
    track = cv2.GaussianBlur(track[:, None], (1, 0), sigmaX=1,
                             sigmaY=max(1, span*.016)).ravel()
    x = np.arange(width)[None, :]
    left = np.zeros_like(lower)
    left[allrows] = lower[allrows] & (x >= np.rint(track)[:, None])
    right = lower & ~left
    for part in (left, right):
        if (part[shoe:].sum() < .22*len(boot_x) or
                part[waist:shoe].sum() < .22*lower[waist:shoe].sum()):
            return None
    return left, right, {"center": round(pivot, 2), "supported_rows": int(good.sum())}


def tucked_sleeves(parts, rgb, waist):
    """Find two contrasting outer sleeves ending *inside* a coat silhouette.

    A pocket pose has no visible palm. Keep each sleeve on the torso rather
    than creating free elbow joints from a dark coat or a long scarf tail.
    """
    top = parts["clothes_top"]
    band = parts["collar"]
    yy, xx = np.ogrid[:top.shape[0], :top.shape[1]]
    end = np.nonzero(band)[0].max()
    length = waist-end
    if length < 48:
        return {}
    area = top & (yy >= end-.20*length) & (yy < waist)
    ys, xs = np.where(area)
    if xs.size < .25*length**2:
        return {}
    lo, hi = np.percentile(xs, [1, 99])
    center, width = .5*(lo+hi), hi-lo
    if not .76*length < width < 2.1*length:
        return {}
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB).astype(np.float32)
    body = area & (abs(xx-center)<.14*width) & (yy>end+.08*length)
    if body.sum() < .04*width*length:
        return {}
    torso = np.median(lab[body], axis=0)
    matches = {}
    for sign, name in [(-1, "tucked_sleeve_R"), (1, "tucked_sleeve_L")]:
        side = (xx-center)*sign
        sample = area & (side>.385*width) & (yy > end+.15*length) & (yy < end+.56*length)
        if sample.sum() < .012*width*length:
            return {}
        palette = np.median(lab[sample], axis=0)
        if np.linalg.norm(palette-torso)<24:
            return {}
        near = np.linalg.norm(lab-palette, axis=2)
        far = np.linalg.norm(lab-torso, axis=2)
        candidate = area & (side>.255*width) & (near < 43) & (near+3 < far)
        n, ids, stats, _ = cv2.connectedComponentsWithStats(candidate.astype(np.uint8))
        if n < 2:
            return {}
        component = ids == 1+int(np.argmax(stats[1:, 4]))
        row, col = np.where(component)
        if (component.sum() < .053*width*length or np.ptp(row)<.55*length or
                row.max()>waist-.045*length or row.min()>end+.20*length or
                np.ptp(col)>.25*width):
            return {}
        matches[name] = component, palette
    a, b = matches.values()
    if np.linalg.norm(a[1]-b[1])>23 or min(a[0].sum(), b[0].sum()) < .40*max(a[0].sum(), b[0].sum()):
        return {}
    return {k:m for k,(m,_) in matches.items()}


def folded_gesture(parts, rgb, head):
    """Restore a single visible curled hand in front of dark drapery.

    A weak arm/hand parser often labels only the finger joints, a cuff and
    several brass buttons. Require a dense joint cluster, local skin, and
    contoured short strokes. Never release a lone button as a moving palm.
    """
    if not {"arms", "hands", "clothes_top", "face"} <= parts.keys():
        return {}
    cx, _ = head["center"]
    jaw, d = head["jaw"], head["distance"]
    arms, hands = parts["arms"], parts["hands"]
    seeds = arms | hands
    if d < 28 or not .038*d*d < seeds.sum() < .38*d*d:
        return {}
    y, x = np.ogrid[:seeds.shape[0], :seeds.shape[1]]
    zone = (y>jaw+.12*d) & (y<jaw+1.62*d) & (abs(x-cx)>.22*d) & (abs(x-cx)<1.45*d)
    size = max(3, round(.085*d) | 1)
    near = cv2.dilate(np.uint8(seeds & zone), np.ones((size, size), np.uint8))
    n, ids, stats, _ = cv2.connectedComponentsWithStats(near)
    if n < 2:
        return {}
    winning = ids == 1 + int(np.argmax(stats[1:, 4]))
    vote = seeds & winning
    if vote.sum()<.50*seeds.sum() or (hands & vote).sum()<max(6, .23*hands.sum()):
        return {}
    rows, cols = np.nonzero(vote)
    w, h = np.ptp(cols)+1, np.ptp(rows)+1
    if not (.22*d < w < .81*d and .25*d < h < .85*d and .52 < h/w < 1.95):
        return {}
    skin = np.median(rgb[parts["face"]], axis=0)
    close = np.linalg.norm(rgb.astype(np.float32)-skin, axis=2) < 48
    box = (parts["clothes_top"] | seeds) & zone & (y <= rows.max()+1)
    r = max(2, round(.085*d))
    local = cv2.dilate(np.uint8(vote), np.ones((2*r+1, 2*r+1), np.uint8)) > 0
    pigment = local & close & box
    if pigment.sum() < .29*w*h:
        return {}
    # Finger creases are gaps within the skin tone. Fill only those inside
    # the observed contour, preserving every original line and nail pixel.
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (size, size))
    hull = cv2.morphologyEx(np.uint8(vote | pigment), cv2.MORPH_CLOSE, k)
    region = (cv2.dilate(hull, np.ones((3,3), np.uint8))>0) & box
    sat, value = np.moveaxis(cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)[:, :, 1:], 2, 0)
    trim = (sat > 76) & (value > 142) & ~close
    region &= ~trim
    # Stop at the curving glove seam. A tiny extra piece of white shirt
    # beyond it can have exactly the same colour as the palm.
    shape = np.zeros_like(region, np.uint8)
    cv2.fillConvexPoly(shape, cv2.convexHull(np.stack([cols, rows], axis=1).astype(np.int32)), 1)
    region &= cv2.dilate(shape, np.ones((5, 5), np.uint8)) > 0
    n, components, sizes, _ = cv2.connectedComponentsWithStats(np.uint8(region))
    if n < 2:
        return {}
    region = components == 1+int(np.argmax(sizes[1:,4]))
    if (region & vote).sum() < .75*vote.sum():
        return {}
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    edge = cv2.Canny(gray, 60, 136) > 0
    inside = cv2.erode(hull, np.ones((5,5), np.uint8)) > 0
    if (inside & edge).sum() < max(7, .048*w*h):
        return {}
    # Confirm that an actual sleeve continues below, away from the fingers.
    bottom = box | parts["clothes_top"]
    strip = bottom & (abs(x-np.median(cols))<w*.44) & (y>rows.max()) & (y<rows.max()+.25*d)
    if (strip & close).sum()<.055*d*d:
        return {}
    side = "R" if np.median(cols)<cx else "L"
    out = {"folded_hand_"+side: region}
    # Preserve a coloured stand collar without taking a horizontal strip
    # across the upper edge of a moving cape.
    upper = (parts["clothes_top"] | parts.get("neck", False)) & (abs(x-cx)<.68*d) & (y>=jaw-.12*d) & (y<jaw+.58*d)
    material = upper & (sat>64) & (value>136) & ~region
    joined = cv2.morphologyEx(np.uint8(material), cv2.MORPH_CLOSE, np.ones((3,size), np.uint8))
    blobs, marks, sizes, _ = cv2.connectedComponentsWithStats(joined)
    if blobs>1:
        collar = (marks == 1+int(np.argmax(sizes[1:,4]))) & material
        rr, cc = np.nonzero(collar)
        if (collar.sum()>.065*d*d and cc.min()<cx-.14*d and cc.max()>cx+.14*d
                and rr.min()<jaw+.20*d and np.ptp(cc)<1.22*d):
            out["collar"] = (cv2.dilate(collar.astype(np.uint8), np.ones((3,3),np.uint8))>0
                             ) & upper & ~region
    return out


def line_features(parts, rgb, fg, anchor, left, right, lip):
    """Recheck a line-art expression using paired compact eye ink as scale."""
    from .figure_fusion import _mask, _put, _expand
    from .figure_head import _components

    cx, cy = anchor.eye_mid
    d = anchor.eye_distance
    y, x = np.ogrid[:fg.shape[0], :fg.shape[1]]
    mono = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    ink = (mono<110) & fg & (abs(y-cy)<.62*d) & (abs(x-cx)<.92*d)
    eyes = []
    for side, sockets in ((-1, left), (1, right)):
        zone = ink & ((x-cx)*side>.15*d)
        possible = []
        for (ix,iy), area, blob in _components(zone, .009*d*d):
            if not .29*d < (ix-cx)*side < .71*d or abs(iy-cy) > .26*d:
                continue
            iy0, ix0 = np.nonzero(blob)
            if (area>.083*d*d or not .08*d<np.ptp(iy0)<.32*d
                    or not .09*d<np.ptp(ix0)<.40*d or (blob&sockets).sum() < .5*area):
                continue
            possible.append((ix, iy, blob))
        if len(possible)!=1:
            return None
        eyes.append(possible[0])
    if abs(eyes[0][1]-eyes[1][1]) > .13*d:
        return None
    my = float(np.median(np.nonzero(lip)[0]))
    face = parts["face"]
    base = float(np.percentile(mono[face], 65))
    if base<175 or not .38*d < my-cy < 1.08*d:
        return None
    mouth = (face|lip) & (abs(y-my)<.115*d) & (abs(x-cx)<.59*d)
    local = cv2.morphologyEx(mono,cv2.MORPH_CLOSE,np.ones((max(3,round(.10*d)|1),1),np.uint8))
    line = mouth & (mono<base-23) & (cv2.subtract(local,mono)>15)
    line &= _expand(lip, max(3,round(.15*d))) | lip
    if line.sum()<6 or np.ptp(np.nonzero(line)[1])<.28*d:
        return None
    support = _mask(parts, ("hair_front","hair_back","eyebrows"), fg) | face | left | right
    brows = np.zeros_like(fg)
    for px, py, _ in eyes:
        band = ink & (abs(x-px)<.28*d) & (y>py-.53*d) & (y<py-.18*d)
        for (_, by), size, blob in _components(band,.006*d*d):
            yy, xx = np.nonzero(blob)
            if yy.min()<=py-.51*d or np.ptp(xx)<.18*d or np.ptp(yy)>.22*d:
                continue
            brows |= _expand(blob, 1) & (mono<base-24)
            break
    # Most of the "rear hair" in a dot-eye portrait with a small cap can
    # be disconnected parts of the ears. Keep them attached to the face.
    back = parts.get("hair_back")
    if back is not None and back.sum()<.30*d*d:
        _put(parts, "hair_front", back & (y<cy-.22*d))
        _put(parts, "face", back.copy())
    forehead = parts.get("eyebrows")
    if forehead is not None:
        _put(parts,"hair_front",forehead & (y<cy-.31*d))
        _put(parts,"face",forehead.copy())
    _put(parts,"face",left | right | lip)
    _put(parts,"eyebrows",brows & support)
    result = []
    for px, py, blob in eyes:
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
        rim = cv2.morphologyEx(np.uint8(blob), cv2.MORPH_CLOSE, kernel)>0
        result.append(_expand(rim,1) & fg & (abs(y-py)<.18*d))
    return result[0],result[1],line


def support_for(layer, visible, parts, alpha):
    """Hidden substrate for a coat seam, a closed fist or a temple turn.

    Grow only behind opaque, touching foreground. The thin outer rim and
    gaps between the body and clothes must stay transparent. Reach follows
    the observed width of a sleeve or face instead of the canvas dimensions.
    """
    result = np.zeros_like(visible)
    if not visible.any():
        return result
    if layer == "clothes_top":
        targets = [m for k,m in parts.items() if k.startswith(("tucked_sleeve_", "folded_hand_", "scarf_drape")) and m.any()]
    elif layer == "face" and ({"hair_side_L","hair_side_R"} <= parts.keys()
                              or any(k.startswith("tucked_sleeve_") for k in parts)):
        targets = [m for k,m in parts.items() if k.startswith(("hair_front", "hair_side")) and m.any()]
    else:
        return result
    if not targets:
        return result
    sy, sx = np.nonzero(visible)
    width = int(np.ptp(sx))+1
    height = int(np.ptp(sy))+1
    if min(width,height)<20:
        return result
    clearance = cv2.distanceTransform(np.uint8(alpha==255), cv2.DIST_L2, 5)
    distance = cv2.distanceTransform(np.uint8(~visible), cv2.DIST_L2, 5)
    y,x = np.ogrid[:visible.shape[0],:visible.shape[1]]
    for target in targets:
        if not (target & (distance <= 3)).any():
            continue
        if layer == "face":
            center = .5*(sx.max()+sx.min())
            forehead = sy.min()+.20*height
            # Never stretch the chin into the side locks.
            allowance = ((x-center)/(.52*width))**2 + ((y-forehead)/(.61*height))**2 <= 1
            domain = target & allowance & (distance<.37*height) & (clearance>max(2,.04*width))
        else:
            thickness = cv2.distanceTransform(np.uint8(target),cv2.DIST_L2,5)
            scale = float(thickness.max())
            if scale < 4:
                continue
            if "scarf_drape" in parts:
                # The cloth can pass over an entire half of the jacket.
                # Extend continuously behind the panel up to the free outer
                # garment edge, keeping the outline and fringe independent.
                panel = parts["scarf_drape"]
                fabric = target | panel
                window = (y>=np.nonzero(panel)[0].min()) & (y<=sy.max())
                domain = fabric & window & (distance < min(1.14*height, 1.1*width))
                domain &= clearance>max(2, .15*scale)
            elif scale <= .32*width:
                domain = target & (distance < min(.25*width,1.55*scale))
                domain &= clearance>max(2,.17*scale)
            else:
                continue
        n, labels = cv2.connectedComponents(np.uint8(domain & ~visible))
        contact = np.zeros(n,bool)
        contact[np.unique(labels[domain & ~visible & (distance<=3)])] = True
        result |= contact[labels]
    return result & ~visible


def scarf_drape(parts, rgb, waist):
    """Separate one coloured hanging panel connected to a confirmed scarf.

    Propagate the collar hue downwards through outlines and short fringe
    gaps. Require a free end, a shoulder contact and contrasting torso.
    """
    collar, body = parts["collar"], parts["clothes_top"]
    if not collar.any() or not body.any():
        return None
    y0, x0 = np.nonzero(collar)
    ch = int(np.ptp(y0))+1
    cw = int(np.ptp(x0))+1
    start = int(y0.max())
    h = waist-start
    if ch<15 or h<.6*ch or cw<40:
        return None
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    hue, sat, val = np.moveaxis(hsv.astype(np.int16), 2, 0)
    vivid = (sat>126) & (val>64)
    votes = np.bincount(hue[collar & vivid], minlength=180)
    if not votes.sum() or votes.max() < .15*collar.sum():
        return None
    delta = np.abs(hue-votes.argmax())
    same = (np.minimum(delta,180-delta)<10) & vivid
    rows, cols = np.ogrid[:body.shape[0], :body.shape[1]]
    placket = (rows>start+.12*h) & (rows<waist-.09*h) & (abs(cols-np.median(x0))<.11*cw)
    if (placket & body & ~same).sum()<.036*h*cw:
        return None
    reach = max(3, round(.046*cw)|1)
    area = body & (rows>=start-.14*ch) & (rows<waist)
    patch = cv2.morphologyEx(np.uint8(same & area),cv2.MORPH_CLOSE,
                             np.ones((reach,reach),np.uint8))
    count, ids, stats, centers = cv2.connectedComponentsWithStats(patch)
    joint = cv2.dilate(np.uint8(collar),np.ones((reach,reach),np.uint8))>0
    for i in sorted(range(1,count),key=lambda i:-stats[i,4]):
        x,y,w,n,size = stats[i]
        if not (.11*cw<=w<=.72*cw and n>=.48*h and y<=start+.05*h and y+n<waist):
            continue
        ink = (ids==i) & area
        if (ink & joint).sum() < .28*w or size > .6*body.sum():
            continue
        # Follow the colour through narrow dark decorative strokes inside
        # the cloth, but exclude isolated dabs on another cuff.
        out = ink.copy()
        for j in range(y,y+n):
            pixels = np.flatnonzero(ink[j])
            if len(pixels)>1:
                out[j,pixels[0]:pixels[-1]+1] = True
        rim = cv2.dilate(out.astype(np.uint8),np.ones((3,3),np.uint8))>0
        out |= rim & ((val<42) | (sat>130))
        return out & area
    return None
