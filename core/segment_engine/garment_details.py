"""Local cloth and hand contacts for cropped and layered illustrations."""
import cv2
import numpy as np

from .material_contacts import _move, _near, _regions, _span


def _sweep_distance(mask, seeds):
    """Intrinsic 8-neighbour distance, restricted to the visible skin."""
    y, x, w, h = _bounds(mask)
    area = mask[y:y+h, x:x+w]
    wave = seeds[y:y+h, x:x+w] & area
    values = np.full(area.shape, -1, np.int32)
    n = 0
    kernel = np.ones((3, 3), np.uint8)
    while wave.any():
        values[wave] = n
        wave = (cv2.dilate(np.uint8(wave), kernel) > 0) & area & (values < 0)
        n += 1
        if n > 3*(w+h):
            break
    depth = np.full(mask.shape, -1, np.int32)
    depth[y:y+h, x:x+w] = values
    return depth


def _bounds(mask):
    x, y, w, h = cv2.boundingRect(np.uint8(mask))
    return y, x, w, h


def _loose_object(fg, rgb, limb, tip, width, mid, side):
    """A compact coloured object held at a visible fingertip."""
    y, x = np.ogrid[:fg.shape[0], :fg.shape[1]]
    reach = (x-mid)*(1 if side=="L" else -1) > .75*width
    intensity = np.ptp(rgb, axis=2)
    vivid = reach & (intensity > 95) & fg & ~limb & _near(tip, .66*width)
    close = cv2.morphologyEx(np.uint8(vivid),cv2.MORPH_CLOSE,np.ones((3,3),np.uint8))
    for m in _regions(close, .065*width**2):
        _,_,w,h = _bounds(m)
        if min(w,h)<.20*width or max(w,h)>.81*width or m.sum()<.45*w*h:
            continue
        if (_near(m, 4) & tip).sum() < .065*tip.sum():
            continue
        return _near(m,2) & fg & reach & ~limb
    return fg & False


def _bend_cut(distance, wrist, radius):
    """Find a supported bend along the sleeve-to-wrist centreline.

    Wavefront distance, rather than canvas Y, stays monotone when a
    character raises a hand. A straight limb keeps the usual elbow fit.
    """
    y, x = np.where((distance >= 0) & (distance <= wrist))
    if wrist < max(18, 3*radius) or not len(y):
        return None
    steps = distance[y, x]
    span = max(2, round(radius*.40))
    kernel = np.ones(2*span+1)
    def smooth(weights):
        return np.convolve(np.bincount(steps, weights, minlength=wrist+1), kernel, mode="same")
    count = smooth(None)
    centers = np.column_stack((smooth(x), smooth(y))) / np.maximum(1, count[:, None])
    a, b = centers[span], centers[-span-1]
    chord = b-a
    length = np.linalg.norm(chord)
    if length < radius:
        return None
    normal = np.array([-chord[1], chord[0]]) / length
    scores = abs((centers-a) @ normal)
    start = max(span+1, round(wrist*.18))
    stop = min(wrist-span, round(wrist*.76))
    if start >= stop:
        return None
    cut = int(np.argmax(scores[start:stop]))+start
    v, u = a-centers[cut], b-centers[cut]
    scale = np.linalg.norm(u)*np.linalg.norm(v)
    if (scores[cut] < max(.14*wrist, 1.05*radius) or scale < 2*radius**2
            or np.dot(v, u) < -.66*scale):
        return None
    return cut


def bridge_hanging_cuff(parts, proposals, labels, fg, width, side):
    """Recover an ink-bounded sleeve misclassified as loose trim by the waist.

    The lifted arm and the coat must be left alone. Require continuous
    original trim from an actual arm to a palm on the same side.
    """
    hand = parts.get("hand_"+side)
    arm = parts.get("arm_"+side)
    if arm is None:
        arm = parts.get("arms")
    trim = proposals.get("accessories")
    if hand is None or arm is None or trim is None or not hand.any():
        return 0
    py, px = np.where(hand)
    wrist = int(py.min())
    center = float(np.median(px[py < wrist+max(3, .16*width)]))
    y, x = np.ogrid[:fg.shape[0],:fg.shape[1]]
    radius = max(3,round(.07*width))
    window = (abs(x-center) < .54*width) & (y < wrist+radius)
    stem = arm & window & (y < wrist-radius)
    # Ignore disconnected, skin-coloured specks near a finger.
    main = max(_regions(stem, .11*width*width), key=lambda m:m.sum(), default=None)
    if main is None:
        return 0
    start = int(np.nonzero(main)[0].max())+1
    gap = wrist-start
    if not .19*width < gap < 1.85*width:
        return 0
    movable = _span(parts, ("clothes_top", "clothes_bottom", "accessories", "legs"), fg)
    corridor = window & (y >= start-radius) & trim & movable
    for piece in _regions(corridor, .04*width*width):
        profile = piece[start:wrist].sum(1)
        if (np.count_nonzero(profile) < .90*gap
                or not .085*width <= np.median(profile) <= .56*width
                or not (_near(piece,radius) & hand).any()
                or not (_near(piece,radius) & main).any()
                or np.mean(np.isin(labels[piece], (5,6,7))) < .66):
            continue
        # Keep the inner ink line, never the adjacent coat panel.
        bridge = cv2.morphologyEx(np.uint8(piece | hand | main), cv2.MORPH_CLOSE,
                                  np.ones((radius*2+1, 3), np.uint8)) > 0
        patch = piece | (bridge & window & movable & (y >= start-radius) & (y <= wrist+radius))
        key = "arm_"+side if "arm_"+side in parts else "arms"
        return _move(parts, key, patch)
    return 0


def exposed_arms(parts, fg, labels, strong, rgb, jaw, mid, width):
    """Undo leg/arm inversion in a waist-up drawing, requiring two
    supported arms and a continuous garment at the cropped bottom.
    """
    h,w=fg.shape
    if ((fg[-1] & (labels[-1]==6)).sum()<.14*w or width<.16*h
            or not {"clothes_top","clothes_bottom","legs"}<=parts.keys()):
        return {}
    y,x=np.ogrid[:h,:w]
    r,g,b=np.moveaxis(rgb.astype(np.int16),2,0)
    body=fg & (y>jaw+.08*width)
    skin=body & (r>128) & (r-g>7) & (g-b>-7) & (r-b>16) & (r-b<142)
    evidence=strong & np.isin(labels,(14,15))
    limbs={}
    for m in _regions(skin,.050*width**2):
        yy,xx=np.nonzero(m)
        center=float(np.median(xx))
        if (abs(center-mid)<.40*width or (m&evidence).sum()<.45*m.sum()
                or max(np.ptp(xx),np.ptp(yy))<.45*width):
            continue
        side="L" if center>mid else "R"
        sleeve=fg & (labels==5) & (rgb.min(-1)>115)
        contact=m & _near(sleeve,max(3,.07*width))
        if not contact.any():
            continue
        d=_sweep_distance(m,contact)
        length=d.max()
        radius=float(cv2.distanceTransform(np.uint8(m),cv2.DIST_L2,5).max())
        if length<max(.32*width,2.5*radius) or radius<.025*width:
            continue
        # Restrict the wrist cut to the distal quarter. Estimate cross
        # section with a short moving window to reject line-art pinholes.
        sizes=np.bincount(d[m])
        k=max(2,round(radius*.6))
        smoothed=np.convolve(sizes,np.ones(2*k+1),mode="same")
        lo,hi=max(1,round(length*.67)),min(round(length*.90),length-k)
        if lo>=hi:
            continue
        # The absolute minimum frequently falls in the last finger,
        # especially on a cropped hand. Require enough distal area for a
        # palm instead of turning an isolated fingertip into a wrist.
        eligible=np.flatnonzero(np.cumsum(sizes[::-1])[::-1] >= .105*m.sum())
        if not len(eligible):
            continue
        hi=min(hi,int(eligible[-1])+1)
        lo=min(lo,hi-max(3,round(radius*.45)))
        if lo<.48*length:
            continue
        wrist=lo+int(smoothed[lo:hi].argmin())
        limb=_near(m,1)&body&((~_near(~skin,1))|evidence|skin)
        palm=limb & _near(d>wrist,1)
        prop=_loose_object(fg,rgb,limb,palm,width,mid,side)
        if max(16,.055*m.sum())<palm.sum()<.45*m.sum():
            bend = _bend_cut(d, wrist, radius)
            lower = None
            if bend is not None:
                # Recover the ink outline beside the wavefront as well.
                lower = limb & ~palm & _near(d >= bend, 1)
                if min(lower.sum(), (limb & ~palm & ~lower).sum()) < .085*limb.sum():
                    lower = None
            limbs[side]=(limb,palm,prop,lower)
    if len(limbs)!=2:
        return {}
    transfers={}
    cleanup=_span(parts,("legs","arms","hands"),fg)
    _move(parts,"clothes_top",cleanup & (y>=jaw))
    _move(parts,"hair_back",cleanup & (y<jaw))
    for side,(limb,palm,prop,lower) in limbs.items():
        if lower is not None:
            transfers["arm_upper_"+side]=_move(parts,"arm_upper_"+side,limb & ~palm & ~lower)
            transfers["arm_lower_"+side]=_move(parts,"arm_lower_"+side,lower)
        else:
            transfers["arm_"+side]=_move(parts,"arm_"+side,limb & ~palm)
        transfers["hand_"+side]=_move(parts,"hand_"+side,palm)
        if prop.any():
            transfers["held_item_"+side]=_move(parts,"held_item_"+side,prop)
    # Return the sleeves and bib above the garment break to the blouse.
    band=parts["clothes_bottom"] & ((labels==5) | ((y<jaw+.98*width)&(rgb.min(-1)>150)))
    _move(parts,"clothes_top",band)
    return transfers


def bow(parts,fg,rgb,jaw,mid,width):
    """A saturated central knot with two connected lateral wings."""
    if "neckwear" in parts or "collar" in parts or width<36:
        return 0
    y,x=np.ogrid[:fg.shape[0],:fg.shape[1]]
    near=(abs(x-mid)<.39*width)&(y>=jaw-.12*width)&(y<jaw+.47*width)
    fabric=_span(parts,("clothes_top","neck","clothes_inner"),fg)
    pixels=near & fabric & (np.ptp(rgb,axis=2)>105)
    for m in _regions(cv2.morphologyEx(np.uint8(pixels),cv2.MORPH_CLOSE,np.ones((3,3),np.uint8)),.025*width**2):
        top,left,w,h=_bounds(m)
        if (not .28*width<w<.71*width or not .10*width<h<.40*width
                or abs(left+w*.5-mid)>.125*width or w<1.25*h):
            continue
        profile=m[:,left:left+w].sum(0)
        center=float(np.mean(profile[round(.41*w):round(.59*w)]))
        outer=min(np.max(profile[:round(.35*w)]),np.max(profile[-round(.35*w):]))
        if center<.18*h or outer<1.16*center:
            continue
        return _move(parts,"neckwear",_near(m,1)&fg&fabric)
    return 0


def restore_facial_features(parts,fg,rgb,labels,strong,box,anchor):
    """Limit a nose mask to the nose region. Recover missing eye ink on
    a small face only from two independently supported sockets.
    """
    if not anchor or anchor.source!="yunet":
        return {}
    x0,y0,x1,y1=box
    w,h=x1-x0,y1-y0
    eyes=sorted((anchor.left_eye,anchor.right_eye))
    ex,ey=np.mean(eyes,axis=0)
    d=eyes[1][0]-eyes[0][0]
    y,x=np.ogrid[:fg.shape[0],:fg.shape[1]]
    out={}
    nose=parts.get("nose")
    if nose is not None:
        valid=(abs(x-ex)<.28*w)&(y>ey+.012*h)&(y<y1-.05*h)
        if (nose&~valid).sum()>.52*nose.sum():
            out["nose_removed"]=int(nose.sum())
            _move(parts,"hair_front",nose & ((labels==2)|(y<ey)))
            _move(parts,"face",nose)
    if "eyes_left" in parts or "eyes_right" in parts or d<12:
        return out
    mono=cv2.cvtColor(rgb,cv2.COLOR_RGB2GRAY)
    active=fg & (abs(x-ex)<.60*w) & (y>ey-.26*h) & (y<y1)
    local=active & strong & (labels==13)
    if local.sum()<.09*w*h or np.median(rgb[local].mean(1))<151:
        return out
    candidates=[]
    for side,(px,py) in enumerate(eyes):
        zone=active & (abs(x-px)<.20*w)&(abs(y-py)<.168*h)
        blobs=[]
        for m in _regions((mono<105)&zone,.003*w*h):
            sy,sx=np.where(m)
            cx,cy=np.mean(sx),np.mean(sy)
            if (.075*w<np.ptp(sx)<.34*w and .076*h<np.ptp(sy)<.31*h
                    and abs(cx-px)<.165*w and abs(cy-py)<.135*h):
                blobs.append(m)
        if len(blobs)!=1:
            return out
        candidates.append(blobs[0])
    if min(m.sum() for m in candidates)<.38*max(m.sum() for m in candidates):
        return out
    rows=[np.mean(np.where(m)[0]) for m in candidates]
    if abs(rows[0]-rows[1])>.09*h or (candidates[0]&candidates[1]).any():
        return out
    skin=active & (rgb.min(-1)>127) & (np.ptp(rgb,axis=2)<75) & (abs(x-ex)<.47*w)
    _move(parts,"face",(skin|local) & ~parts.get("mouth",np.zeros_like(fg)))
    for side,m in zip(("eyes_left","eyes_right"),candidates):
        # Fill highlight holes without duplicating the dark iris on the face.
        contour,_=cv2.findContours(np.uint8(m),cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)
        fill=m.astype(np.uint8)
        cv2.drawContours(fill,contour,-1,1,cv2.FILLED)
        out[side]=_move(parts,side,_near(fill>0,1)&active)
    return out
