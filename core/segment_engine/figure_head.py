"""Recover a stylised head when human facial landmarks are absent or unreliable.

Use the packaged anime parser on two crops. Only a repeated, face-supported
pair of eyes can seed a new coordinate system. No skin-tone classifier, fixed
canvas-height face or fabricated eye / lip pixels.
"""
from __future__ import annotations

import numpy as np


def _components(mask, minimum):
    import cv2
    n, ids, stats, centers = cv2.connectedComponentsWithStats(mask.astype("uint8"))
    for i in sorted(range(1, n), key=lambda k: -int(stats[k, 4])):
        if stats[i, 4] < minimum:
            break
        yield centers[i], int(stats[i, 4]), ids == i


def _window(rgb, fg, net, center, top, length):
    import cv2
    h, w = fg.shape
    x0, y0 = max(0, round(center-length*.5)), max(0, round(top-.05*length))
    x1, y1 = min(w, x0+length), min(h, y0+length)
    if min(y1-y0, x1-x0) < 48:
        return None
    sl = np.s_[y0:y1, x0:x1]
    pixels = np.where(fg[sl][..., None], rgb[sl], 245).astype("uint8")
    tensor = cv2.resize(pixels, (512, 512)).astype("float32") / 255.
    probs = net.run(["probabilities"], {"pixel_values": tensor.transpose(2, 0, 1)[None]})[0][0]
    if probs.ndim != 3 or probs.shape[0] != 7 or not np.isfinite(probs).all():
        return None
    # Resize label and peak probability independently to bound allocations at 4K.
    size = x1-x0, y1-y0
    labels = cv2.resize(probs.argmax(0).astype("uint8"), size, interpolation=cv2.INTER_NEAREST)
    score = cv2.resize(probs.max(0), size)
    active = fg[sl]
    labels[~active] = 0
    eyes = list(_components((labels == 2) & (score > .48), max(12, length**2*.001)))[:6]
    if len(eyes) < 2:
        return None
    y, x = np.ogrid[:size[1], :size[0]]
    candidates = []
    for i, ((lx, ly), ln, left) in enumerate(eyes):
        for (rx, ry), rn, right in eyes:
            d = rx-lx
            if (not .15*length <= d <= .55*length or abs(ly-ry) > .21*d
                    or not .35 < rn/ln < 2.85 or not .025 < (ln+rn)/(d*d) < .95):
                continue
            cx, cy = (lx+rx)*.5, (ly+ry)*.5
            if not .15*length < cy < .81*length or abs(cx+x0-center) > .22*length:
                continue
            support = (labels == 4) & (score > .54) & (abs(x-cx) < .84*d) & (y > cy-.74*d) & (y < cy+1.15*d)
            chin = support & (abs(x-cx) < .34*d) & (y > cy+.18*d)
            if support.sum() < .36*d*d or chin.sum() < .10*d*d:
                continue
            jaw = float(np.percentile(np.nonzero(chin)[0], 98))
            if not .38*d <= jaw-cy <= 1.13*d:
                continue
            candidates.append((float((ln+rn)*d), dict(left=left, right=right, x=float(cx+x0),
                y=float(cy+y0), d=float(d), chin=jaw+y0, box=(x0,y0,x1,y1), scores=score, labels=labels)))
    return max(candidates, key=lambda v: v[0])[1] if candidates else None


def _agree(a, b):
    if not a or not b:
        return False
    d = a["d"]
    return (abs(a["d"]-b["d"]) < .18*d and np.hypot(a["x"]-b["x"], a["y"]-b["y"]) < .105*d
            and abs(a["chin"]-b["chin"]) < .18*d)


def locate(rgb, fg):
    """Return evidence for two independent crop scales, or abstain."""
    from .head_parse import _model
    rows, cols = np.nonzero(fg)
    if not rows.size:
        return None
    height = int(np.ptp(rows)+1)
    top = int(rows.min())
    if height < 164:
        return None
    center = float(np.median(cols[rows < top + height*.15]))
    net = _model()
    if net is None:
        return None
    a = _window(rgb, fg, net, center, top, round(height*.46))
    if a is None or a["d"] < height*.075:
        return None
    b = _window(rgb, fg, net, center, top, round(height*.368))
    if not _agree(a, b):
        return None
    a["pair_error"] = round(float(np.hypot(a["x"]-b["x"], a["y"]-b["y"]) / a["d"]), 5)
    return a


def _lip(rgb, face, cx, cy, d, jaw):
    """Recover a connected weak ink stroke. Do not treat a lone nose dot as a lip."""
    import cv2
    y, x = np.ogrid[:face.shape[0], :face.shape[1]]
    band = face & (abs(x-cx) < .31*d) & (y > cy+.39*(jaw-cy)) & (y < jaw-.13*(jaw-cy))
    luma = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    if band.sum() < 12:
        return np.zeros_like(face)
    # Default anchors on even kernels shift a closing by one pixel. Preserve
    # both ends of very short strokes when intersecting with the original ink.
    height = max(3, round(.08*d) | 1)
    width = max(3, round(.13*d) | 1)
    local = cv2.morphologyEx(luma, cv2.MORPH_CLOSE, np.ones((height, 1), np.uint8))
    ink = band & (luma < np.percentile(luma[band], 68)-10) & (cv2.subtract(local,luma) > 9)
    grouped = cv2.morphologyEx(ink.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((1, width), np.uint8))
    for (x0, _), _, component in _components(grouped, max(3, .08*d)):
        ys, xs = np.where(component & ink)
        if (xs.size and abs(x0-cx) < .14*d and .105*d <= np.ptp(xs) <= .60*d
                and np.ptp(xs) > 1.65*np.ptp(ys)):
            return component & ink
    return np.zeros_like(face)


def regions(a, rgb, fg):
    """Use predictions to separate the jaw, eye sockets and rim of the hairstyle."""
    import cv2
    x0, y0, x1, y1 = a["box"]
    sl = np.s_[y0:y1,x0:x1]
    cx, cy, jaw, d = a["x"]-x0, a["y"]-y0, a["chin"]-y0, a["d"]
    y, x = np.ogrid[:y1-y0,:x1-x0]
    lab = a["labels"]
    active = fg[sl]
    face = (lab == 4) & (abs(x-cx) < .89*d) & (y >= cy-1.04*d) & (y <= jaw+.04*d)
    eyes = a["left"] | a["right"]
    face |= (lab == 3) & (abs(x-cx) < .48*d) & (y > cy) & (y <= jaw)
    # Keep the outline of the chin with its skin, including the thin ink.
    closed = cv2.morphologyEx(np.uint8(face | eyes), cv2.MORPH_CLOSE, np.ones((3,3),np.uint8)) > 0
    face |= closed & ~eyes & active
    face &= ~eyes
    hair = active & (lab == 1) & (abs(x-cx)<1.76*d)
    hair &= (y < jaw+.04*d) | ((abs(x-cx) > .51*d) & (y < jaw+.83*d))
    # A loose end below the chin must connect upwards. Do not absorb a cape.
    n, ids = cv2.connectedComponents(hair.astype(np.uint8))
    accepted = np.zeros(n,bool)
    accepted[np.unique(ids[hair & (y < cy+.10*d)])] = True
    hair &= accepted[ids] & ~(face | eyes)
    front = hair & ((y < cy-.17*d) | ((y < cy+.37*d) & (abs(x-cx)<.77*d)))
    mouth = _lip(rgb[sl], face, cx, cy, d, jaw)
    result = {}
    for key, region in (("face",face & ~mouth),("eyes_left",a["left"]),("eyes_right",a["right"]),
                        ("mouth",mouth),("hair_front",front),("hair_back",hair & ~front)):
        if region.any():
            result[key]=np.zeros_like(fg)
            result[key][sl]=region
    return result


def temple_locks(parts, rgb, head):
    """Follow the two temporal locks from the crown into the fringe.

    Only used after the same eye pair was confirmed at two scales. Keep
    long dark rear locks behind the face. Left means the *character's*
    left, as in the arm and rear hair chains. No straight horizontal cuts.
    """
    import cv2
    if not {"hair_front","hair_back","face"} <= parts.keys():
        return None
    cx, cy = head["center"]
    jaw, d = head["jaw"], head["distance"]
    y, x = np.ogrid[:rgb.shape[0], :rgb.shape[1]]
    hair = parts["hair_front"] | parts["hair_back"]
    crown = hair & (abs(x-cx)<.64*d) & (y<cy-.69*d)
    if crown.sum() < .15*d*d or parts["hair_back"].sum() < .24*d*d:
        return None
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB)
    palette = np.median(lab[crown], axis=0)
    delta = np.linalg.norm(lab.astype(np.float32)-palette, axis=2)
    # Only a sustained difference below the cheek can seed the back colour.
    low = hair & (y>cy+.29*d) & (abs(x-cx)>.63*d)
    if low.sum() < .09*d*d:
        return None
    shade = np.median(lab[low], axis=0)
    separate = np.linalg.norm(shade-palette)>38
    other = np.linalg.norm(lab.astype(np.float32)-shade, axis=2)
    top = max(0,round(cy-1.33*d))
    end = min(len(hair),round(jaw+.12*d)+1)
    rise = (cy-np.arange(top,end))/d
    # Prefer a real crease near the transition. Blend over rows to avoid
    # following high-contrast individual lashes or an isolated highlight.
    nominal = .655+.55*np.maximum(0,rise-.26)**1.3
    nominal += .135*np.clip(-rise-.02,0,.75)
    mono = cv2.cvtColor(rgb,cv2.COLOR_RGB2GRAY)
    ink = cv2.subtract(cv2.morphologyEx(mono, cv2.MORPH_CLOSE,
                       np.ones((1,max(3,round(.12*d)|1)),np.uint8)),mono)
    locks = {}
    back = np.zeros_like(hair)
    for side, sign in (("L",1),("R",-1)):
        dist = (x-cx)*sign
        margin = np.abs(dist/d-nominal[:,None])
        supported = (hair[top:end] & (margin<.15) & (ink[top:end]>19))
        strength = np.where(supported,ink[top:end].astype(float)/120-3*margin,-1.)
        seam = np.argmax(strength,axis=1)
        track = np.where(strength.max(1)>.12,(seam-cx)*sign,d*nominal)
        track = cv2.GaussianBlur(track.astype(np.float32)[:,None],(1,0),sigmaX=1,
                                 sigmaY=max(1,d*.042)).ravel()
        candidate = np.zeros_like(hair)
        candidate[top:end] = hair[top:end] & (dist>=track[:,None])
        # Finish at the taper, not the horizontal chin line. Once below
        # the eyes no part of the back curtain belongs to the bangs.
        candidate |= hair & (y >= end) & (dist>.36*d)
        candidate |= hair & (y > cy+.28*d) & (dist>0) & (dist<.95*d)
        if separate:
            # Where the underlying hair darkens, follow the pigment across
            # the jaw while preserving the outer stroke with the front lock.
            # A single crease is too thin to seed a whole rear lock. Use
            # the last sustained interior colour transition, then smooth
            # its row position so an isolated highlight cannot open a hole.
            support = hair & (other+9<delta) & (y>cy-.39*d) & (dist>.26*d) & (dist<1.23*d)
            steps = max(3,round(.062*d) | 1)
            core = cv2.morphologyEx(support.astype(np.uint8), cv2.MORPH_OPEN,
                                    np.ones((steps,steps),np.uint8)) > 0
            rows = np.flatnonzero(core.any(1))
            if len(rows)<.33*d:
                return None
            limit = np.where(core,dist,0).max(1)
            smooth = cv2.GaussianBlur(np.interp(np.arange(len(hair)),rows,limit[rows]).astype(
                        np.float32)[:,None],(1,0),sigmaX=1,sigmaY=max(1,.052*d))
            blend = np.clip((y-rows[0]+.12*d)/(.23*d),0,1)
            floor = .76*d*np.clip((y-cy-.02*d)/(.32*d),0,1)
            boundary = np.maximum(floor,smooth*blend)
            # Preserve the tapered highlight until the natural dark-to-
            # light edge, even when it crosses the fitted silhouette.
            shade_mask = (other < delta+2) | (y>cy+.55*d)
            seed = candidate & shade_mask & (dist<boundary+.05*d)
            seeds = cv2.morphologyEx(np.uint8(seed),cv2.MORPH_OPEN,np.ones((3,3),np.uint8))
            contact = cv2.dilate(seeds, np.ones((3,3),np.uint8))>0
            rear = seed & contact
            candidate &= ~rear
            back |= rear
        strand = np.zeros_like(hair)
        for _, _, region in _components(candidate, max(10,.016*d*d)):
            ry = np.nonzero(region)[0]
            if ry.min()<cy-.14*d and ry.max()>cy-.22*d:
                strand |= region
        if strand.sum()<max(170,.085*d*d) or strand.sum()>.32*hair.sum():
            return None
        locks["hair_side_"+side] = strand
        back |= candidate & ~strand & (y>cy)
    reserved = locks["hair_side_L"]|locks["hair_side_R"]
    back |= hair & ~reserved & (y>cy+.29*d)
    if separate:
        back |= hair & ~reserved & (other+12<delta) & (y>cy+.05*d)
    front = hair & ~(back|reserved)
    # A disconnected outline below the fringe must follow its neighbour
    # through a side turn rather than levitate with the top cap.
    n, ids, stats, centers = cv2.connectedComponentsWithStats(front.astype(np.uint8))
    for i in range(1,n):
        if stats[i,4]<.04*d*d and centers[i,1]>cy-.17*d:
            crumb = ids==i
            side = "R" if centers[i,0]<cx else "L"
            locks["hair_side_"+side] |= crumb
            front &= ~crumb
    if front.sum()<.34*hair.sum():
        return None
    # Short bobs sometimes end at the jaw. In that case the real tips are
    # side locks; do not turn a few remaining specks into a rear hair mass.
    if back.sum()<max(95,.095*d*d):
        for side, sign in (("L",1),("R",-1)):
            locks["hair_side_"+side] |= back & ((x-cx)*sign>0)
        front |= back & (x==cx)
        back = np.zeros_like(back)
    parts.update(locks, hair_front=front, hair_back=back)
    return {k:int(v.sum()) for k,v in locks.items()}
