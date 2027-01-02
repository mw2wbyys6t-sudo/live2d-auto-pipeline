"""Reconcile clothing and face evidence before cutting individual joints.

The coarse human parser sees a shirt/coat/dress but does not know which
pixels should be attached to a face, a drape or a moving arm. Require local
shape or colour agreement before transferring visible pixels. Invisible
geometry is never inferred by this pass. Only called on fresh portraits.
"""
from __future__ import annotations

import cv2
import numpy as np


def _near(source, amount):
    radius = max(1, round(amount))
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2*radius+1,)*2)
    return cv2.dilate(np.uint8(source), kernel) > 0


def _regions(source, minimum):
    count, identity, stats, _ = cv2.connectedComponentsWithStats(np.uint8(source))
    for i in range(1, count):
        if stats[i, 4] >= minimum:
            yield identity == i


def _move(target, name, region):
    # region may alias the source array; record the transfer before clearing.
    region = np.array(region, dtype=bool, copy=True)
    if not region.any():
        return 0
    prior = target.setdefault(name, np.zeros_like(region))
    region &= ~prior
    for mask in target.values():
        mask[region] = False
    prior[region] = True
    return int(region.sum())


def _span(masks, names, where):
    out = np.zeros_like(where)
    for key in names:
        if key in masks:
            out |= masks[key]
    return out


def _shirt_under_hair(parts, fg, labels, strong, jaw, mid, width, rgb):
    """Prevent vertical shirt panels from swinging with the back hair.

    Both adjacent textile and reliable labels are necessary. Never delete a
    lock on the sole basis of how far it extends below the jaw.
    """
    if "hair_back" not in parts or "clothes_top" not in parts:
        return {}
    y, x = np.ogrid[:fg.shape[0], :fg.shape[1]]
    panel = parts["hair_back"] & (y > jaw + .06*width)
    shirt = parts["clothes_top"]
    textile = strong & np.isin(labels, (5, 6, 7)) & fg
    if (panel & textile).sum() < max(32, .29 * parts["hair_back"].sum()):
        return {}
    result = {}
    for piece in _regions(panel, max(12, .045*width**2)):
        if (piece & textile).sum() < .62 * piece.sum():
            continue
        seam = _near(piece, .05*width) & shirt
        if seam.sum() < .28*width:
            continue
        xs = np.where(piece)[1]
        embedded = abs(float(np.median(xs)) - mid) < .48*width
        if not embedded:
            continue
        hair = (labels == 2) & strong & parts["hair_back"] & (y < jaw)
        # An unbroken trail of matching hair color can cross a dress panel.
        if hair.sum() > 40:
            center = np.median(rgb[piece], 0)
            delta = np.linalg.norm(np.median(rgb[hair], 0) - center)
            if delta < 35 and np.linalg.norm(np.median(rgb[seam], 0) - center) > 32:
                continue
        key = "clothes_inner" if ((labels == 5) & piece).sum() > .55*piece.sum() else "clothes_top"
        result[key] = result.get(key, 0) + _move(parts, key, piece)
    return result


def _covered_skirt(parts, fg, labels, strong, rgb, center):
    """Support a continuous dress/coat, not fictitious shins or a tail.

    Require a long central, filled silhouette. Examine lower garment on
    both sides; separated feet or skin-colored legs invalidate this rule.
    """
    rows = np.flatnonzero(fg.any(axis=1))
    h = int(np.ptp(rows))+1
    top, last = int(rows[0]), int(rows[-1])
    ys, xs = np.ogrid[:fg.shape[0], :fg.shape[1]]
    band = (ys >= top+.72*h) & (ys <= top+.94*h)
    sample = band & fg
    if sample.sum() < .014*h*h:
        return {}
    mid = np.median(np.nonzero(sample)[1])
    if abs(mid-center) > .18*h:
        return {}
    leg = strong & np.isin(labels, (9, 12, 16, 17, 18, 19))
    if (sample & leg).sum() > .07*sample.sum():
        return {}
    near_axis = sample & (abs(xs-mid)<.029*h)
    if near_axis.sum() < .010*h*h:
        return {}
    dress = strong & (labels==6)
    coat = strong & (labels==7)
    wide_tail = parts.get("tail", fg & False)
    # At least one input must see a broad textile at the bottom. Refuse to
    # combine an actual trailing tail outside the principal garment.
    long_coat = ((wide_tail & sample & coat).sum() > .175*sample.sum()
                 and wide_tail.sum() > .19*fg.sum() and last == fg.shape[0]-1)
    if (sample & dress).sum()<.52*sample.sum() and not long_coat:
        return {}
    # The torso or its adjacent trim must continue into the skirt.
    levels = np.flatnonzero((fg & (dress|coat)).sum(1) >= .06*h)
    if not len(levels) or levels[0] > top+.62*h:
        return {}
    fabric = _span(parts, ("clothes_bottom", "clothes_top"), fg)
    lower = fg & (ys >= top+.54*h)
    if long_coat:
        lower = fg & (ys >= top+.38*h)
    # Keep disconnected shoes, side objects and chromatically independent
    # hem ornaments intact. Only reassign connected, supported material.
    out = {}
    if long_coat:
        for piece in _regions(wide_tail, .018*fg.sum()):
            if (piece & coat).sum()>.47*piece.sum() and (_near(piece,2)&fabric).sum()>.23*h:
                out["outer_panel"] = out.get("outer_panel",0)+_move(parts,"clothes_bottom",piece)
        fabric |= parts.get("clothes_bottom",False)
        # A second outer panel can have a different hue in shadow.
        for piece in _regions(parts.get("tail",fg & False),.006*fg.sum()):
            ys0=np.flatnonzero(piece.any(1))
            if (ys0.size>.18*h and ys0[0]>top+.33*h and
                    (piece&_near(fabric,3)).sum()>.11*ys0.size):
                out["outer_panel"]=out.get("outer_panel",0)+_move(parts,"clothes_bottom",piece)
                fabric |= piece
    for key in ("legwear","footwear","legs","accessories"):
        if key not in parts:
            continue
        for piece in _regions(parts[key] & lower, 1):
            near = _near(piece, .006*h) & fabric
            supported = (piece & (dress|coat)).sum()
            if not near.any() or (piece&leg).sum() > .25*piece.sum():
                continue
            delta = np.linalg.norm(np.median(rgb[piece], 0)-np.median(rgb[near], 0))
            if (supported>.58*piece.sum() or (delta<68 and near.sum()>.075*piece.sum())
                    or (long_coat and near.sum()>.20*piece.sum())):
                out[key]=out.get(key,0)+_move(parts,"clothes_bottom",piece)
                fabric |= piece
    return out


def _paired_trousers(parts, fg, labels, strong, mid, rgb):
    """Recover individually visible legs when jacket and trousers match.

    Use the gap between columns and a label transition at both boot tops.
    An existing limb split has priority. A hand at the side of a leg is
    expressly excluded from the boot/leg ownership test.
    """
    if any(k.startswith(("leg_", "boot_")) for k in parts):
        return {}
    rows = np.flatnonzero(fg.any(1))
    h = int(np.ptp(rows))+1
    y,x = np.ogrid[:fg.shape[0],:fg.shape[1]]
    pants = fg & strong & (labels==9)
    footwear = fg & strong & np.isin(labels,(18,19))
    if min(pants.sum(),footwear.sum()) < .006*h*h:
        return {}
    pr = np.nonzero(pants)[0]
    upper = int(np.percentile(pr, 2))
    low = int(rows[-1])
    if not .20*h <= low-upper <= .50*h:
        return {}
    cols = np.where(footwear)[1]
    cx = (float(np.percentile(cols,95))+float(np.percentile(cols,5)))*.5
    if abs(cx-mid)>.10*h or (fg[upper:low, round(cx)].mean()>.30):
        return {}
    limbs = []
    for sign,side in ((1,"L"),(-1,"R")):
        area = fg & (y>=upper) & ((x-cx)*sign>0)
        candidates = list(_regions(area, .007*h*h))
        if not candidates:
            return {}
        piece = max(candidates, key=lambda m: int((m & pants).sum()))
        # A hand is occasionally tangent to the jacket/leg seam.
        piece &= ~((labels==14)|(labels==15))
        if ((piece & pants).sum()<.25*piece.sum() or
                (piece & footwear).sum()<.09*piece.sum() or
                (piece & (pants|footwear)).sum()<.69*piece.sum()):
            return {}
        shoe = int(np.percentile(np.nonzero(piece&footwear)[0],4))
        if min(low-shoe, shoe-upper) < .045*h:
            return {}
        # Nearest local horizontal contrast peak prevents cutting into the boot.
        contrast = []
        for j in range(max(upper+3,shoe-round(.025*h)),min(low-3,shoe+round(.025*h)+1)):
            before=rgb[j-3:j][piece[j-3:j]]
            after=rgb[j:j+3][piece[j:j+3]]
            if len(before) and len(after):
                contrast.append((float(np.linalg.norm(np.median(before,0)-np.median(after,0))),j))
        if contrast and max(contrast)[0]>24:
            shoe=max(contrast)[1]
        limbs.append((piece,shoe,side))
    out={}
    for piece,shoe,side in limbs:
        out["leg_"+side] = _move(parts, "leg_"+side, piece & (y<shoe))
        out["boot_"+side] = _move(parts, "boot_"+side, piece & (y>=shoe))
    # Reclaim only the upper area confirmed to belong to the jacket.
    upper_coat = _span(parts,("clothes_bottom","accessories","legs","legwear"),fg)
    _move(parts,"clothes_top",upper_coat & (y<upper) & _near(labels==7,4))
    return out



def _undershirt(parts, fg, labels, strong, rgb, jaw, mid, width):
    """Identify an open cloak or jacket and the panel visible between it."""
    if "clothes_top" not in parts or "clothes_inner" in parts:
        return 0
    top=parts["clothes_top"]
    if (top & (labels==7) & strong).sum()<.20*top.sum():
        return 0
    y,x=np.ogrid[:fg.shape[0],:fg.shape[1]]
    window=(y>=jaw)&(abs(x-mid)<.79*width)
    bright=(rgb.min(-1)>172)&(np.ptp(rgb,axis=-1)<53)
    core=top & window & bright
    if core.sum()<.2*width*width:
        return 0
    visible=[]
    for m in _regions(core,.035*width*width):
        if np.ptp(np.nonzero(m)[0])>.36*width and abs(np.median(np.nonzero(m)[1])-mid)<.38*width:
            visible.append(m)
    if not visible:
        return 0
    shirt=np.logical_or.reduce(visible)
    if not .08*top.sum()<shirt.sum()<.60*top.sum():
        return 0
    if min((top & (rgb.max(-1)<140) & ((x-mid)*s>.42*width)).sum() for s in (-1,1))<.13*width*width:
        return 0
    # Include enclosed buttons and ink; exclude the independently lifted hand.
    fill=shirt.astype(np.uint8)
    contours,_=cv2.findContours(fill,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)
    cv2.drawContours(fill,contours,-1,1,cv2.FILLED)
    return _move(parts,"clothes_inner",top & (fill>0))


def _pose_contacts(parts, fg, labels, strong, rgb, jaw, mid, width):
    """Support two distinct hand contacts: a visible palm next to the face
    and one at the tip of a hanging sleeve. Only central skin seeds are
    used. Gloved hands or ambiguous silhouettes retain their original role.
    """
    h=int(np.ptp(np.nonzero(fg)[0]))+1
    y,x=np.ogrid[:fg.shape[0],:fg.shape[1]]
    red,green,blue = np.moveaxis(rgb.astype(np.int16),2,0)
    skin=(red>119)&(red-green>=6)&(green+16>=blue)&(red-blue>=10)
    hand=fg & np.isin(labels,(14,15)) & strong & skin
    old=_span(parts,("legs","arms","hands","accessories","clothes_top","clothes_bottom"),fg)
    clean=hand & old & (y>=jaw-.08*width)
    out={}
    for m in _regions(clean, max(25,.032*width*width)):
        yy,xx=np.where(m)
        if (np.ptp(yy)>.19*h or np.ptp(xx)>.14*h or m.sum()>.026*fg.sum()
                or abs(np.median(xx)-mid)<.36*width):
            continue
        side="L" if np.median(xx)>=mid else "R"
        # Never change an existing independent hand on this side.
        if "hand_"+side in parts or "folded_hand_"+side in parts:
            continue
        if (m & parts.get("hands",False)).sum()>.35*m.sum():
            continue
        near=_near(m,max(2,.045*width)) & fg
        region = near & old & (skin | (np.isin(labels,(14,15)) & (red>100)))
        if np.median(yy)<jaw+.74*width and (near & (labels==7)).any():
            key="folded_hand_"+side
        elif (np.median(yy)>jaw+.30*h and
              (near & _span(parts,("arms","clothes_top","clothes_bottom"),fg)).any()):
            key="hand_"+side
        else:
            continue
        out[key]=out.get(key,0)+_move(parts,key,region)
    return out


def resolve(proposed, rgba, fg, raster, box, report, anchor=None):
    """Refine an exact visible partition or return the unmodified proposal."""
    if raster is None or len(raster)<2 or len(box)!=4 or not fg.any():
        return proposed
    labels, confidence = raster[:2]
    x0, _, x1, jaw = map(int,box)
    width = x1-x0
    if labels.shape!=fg.shape or confidence.shape!=fg.shape or width<20:
        return proposed
    strong = confidence >= .48
    rgb=rgba[:,:,:3]
    mid=(x0+x1)*.5
    parts={k:np.array(m,dtype=bool,copy=True) for k,m in proposed.items()}
    changes={}
    changes["hair_and_shirt"]=_shirt_under_hair(parts,fg,labels,strong,jaw,mid,width,rgb)
    changes["covered_skirt"]=_covered_skirt(parts,fg,labels,strong,rgb,mid)
    if not changes["covered_skirt"]:
        changes["legs"]=_paired_trousers(parts,fg,labels,strong,mid,rgb)
    changes["under_cloak"]=_undershirt(parts,fg,labels,strong,rgb,jaw,mid,width)
    if changes.get("legs") or changes["hair_and_shirt"]:
        changes["palm"]=_pose_contacts(parts,fg,labels,strong,rgb,jaw,mid,width)
        from .garment_details import bridge_hanging_cuff
        for side in ("L", "R"):
            if "hand_"+side in changes["palm"]:
                changes["sleeve_"+side] = bridge_hanging_cuff(parts,proposed,labels,fg,width,side)
    from .garment_details import exposed_arms, bow, restore_facial_features
    if changes.get("covered_skirt"):
        changes["arms"]=exposed_arms(parts,fg,labels,strong,rgb,jaw,mid,width)
    changes["neckwear"]=bow(parts,fg,rgb,jaw,mid,width)
    changes["face"]=restore_facial_features(parts,fg,rgb,labels,strong,box,anchor)
    if changes.get("legs"):
        # Assign tiny stray islands to the nearest garment, never to a
        # second set of duplicate leg bones.
        for key in ("legs","legwear","footwear","clothes_bottom"):
            if key in parts and parts[key].sum()<.009*fg.sum():
                for piece in _regions(parts[key],1):
                    neighbours=[(int((_near(piece,2)&m).sum()),k) for k,m in parts.items() if k in (
                        "leg_L","leg_R","clothes_top","hand_L","hand_R","boot_R","boot_L")]
                    if neighbours and max(neighbours)[0]:
                        _move(parts,max(neighbours)[1],piece)
    changes={k:v for k,v in changes.items() if v}
    if not changes:
        return proposed
    parts={k:m for k,m in parts.items() if m.any()}
    count=sum(int(m.sum()) for m in parts.values())
    if count!=int(fg.sum()) or not np.array_equal(_span(parts, parts.keys(), fg),fg):
        report["contact_review"]="partition_mismatch"
        return proposed
    report["contact_transfers"]=changes
    return parts
