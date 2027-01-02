"""Combine *visible* ownership hypotheses for fresh Studio portraits only.

Pixels move between owners. Never paint new pixels, split a hidden limb or
apply the rules to saved/edited layers. Occlusion completion runs afterwards.
"""
from __future__ import annotations

import os
from pathlib import Path

import cv2
import numpy as np

from . import figure_head


def _mask(parts, keys, fg):
    result = np.zeros_like(fg)
    for name in keys:
        if name in parts:
            result |= parts[name]
    return result


def _put(parts, name, mask):
    if mask.any():
        for layer in parts.values():
            layer[mask] = False
        parts.setdefault(name, np.zeros_like(mask))
        parts[name] |= mask


def _expand(mask, radius):
    return cv2.dilate(mask.astype(np.uint8), cv2.getStructuringElement(
        cv2.MORPH_ELLIPSE, (radius*2+1, radius*2+1))) > 0


def _assign_near(parts, fg):
    owner = np.zeros(fg.shape, np.int32)
    for i, mask in enumerate(parts.values(), 1):
        owner[mask & fg] = i
    missing = (owner == 0) & fg
    if missing.any() and owner.any():
        _, seeds = cv2.distanceTransformWithLabels(np.uint8(owner == 0), cv2.DIST_L2, 5,
                                                    labelType=cv2.DIST_LABEL_PIXEL)
        lut = np.zeros(int(seeds.max())+1, np.int32)
        placed = owner > 0
        lut[seeds[placed]] = owner[placed]
        owner[missing] = lut[seeds[missing]]
    return {key: owner == i for i, key in enumerate(parts, 1) if (owner == i).any()}


def crown_support(parts, root, initial, alpha, fw, fh):
    blank = np.zeros_like(root)
    front = parts["hair_front"]
    if front.sum() < .20*fw*fh or root.sum() < .10*fw*fh:
        return blank
    face_y,face_x = np.where(parts["face"])
    y0 = int(face_y.min())
    cx = .5*(face_x.min()+face_x.max())
    yy,xx = np.ogrid[:root.shape[0],:root.shape[1]]
    cap = front & (alpha==255) & (yy<y0+.47*fh) & (yy>y0-.7*fh) & (abs(xx-cx)<1.03*fw)
    if cap.sum()<.22*fw*fh or cap[:y0].sum()<.09*fw*fh:
        return blank
    # Exclude spikes and avoid crossing exposed gaps in the silhouette.
    radius = max(1,min(5,round(.025*fw)))
    cap &= cv2.distanceTransform(np.uint8(alpha==255),cv2.DIST_L2,5)>radius
    rear = [p for name,p in parts.items() if name.startswith("hair_back") and p.any()]
    if len(rear)>1:
        left = float(np.median(np.nonzero(root)[1])) < cx
        cap &= xx < cx+radius if left else xx > cx-radius
    contact = _expand(root|initial,2)
    added = np.zeros_like(root)
    for _,n,blob in figure_head._components(cap & ~root, max(25,.035*fw*fh)):
        if n<root.sum()*2.5 and (blob & contact).sum()>max(5,.04*fw):
            added |= blob
    return added


def _leg_pair(fg, lab, sem, cx, top, bottom):
    """Locate a continuous opening between the feet and the actual fabric transition."""
    height = bottom-top+1
    y, x = np.ogrid[:fg.shape[0], :fg.shape[1]]
    ankle = fg & (y > bottom-height*.075)
    if ankle.sum() < .001*fg.sum():
        return None
    xs = np.nonzero(ankle)[1]
    cx0 = round(.5*(np.percentile(xs, 2)+np.percentile(xs, 98)))
    if abs(cx0-cx) > .12*height:
        return None
    gap = (~fg[:,cx0] & (fg[:,:cx0].sum(1) > .013*height)
           & (fg[:,cx0:].sum(1) > .013*height))
    rows = np.arange(top+round(.49*height),bottom+1)
    starts = [j for j in rows if gap[j] and bottom-j >= height*.115 and gap[j:bottom].mean() > .88
              and gap[j:j+max(4,height//17)].mean() > .94]
    if not starts:
        return None
    start = int(starts[0])
    # Prefer a neural garment boundary only if confirmed by a sharp width change.
    width = fg.sum(1)
    reach = max(3,round(height*.022))
    lo = max(top+int(.41*height), start-reach*2)
    choices = np.arange(lo,min(start+reach,bottom-reach))
    if not len(choices):
        return None
    ydrop = int(choices[np.argmax(width[choices-reach]-width[choices+reach])])
    if width[ydrop-reach] < 1.36 * width[ydrop+reach]:
        return None
    if sem.get("garment") == "trousers":
        return None
    hem = min(start,max(ydrop, start-reach))
    # Follow each shoe up through connected pixels only. This avoids capturing
    # hanging ribbons and diagonal edges of a skirt as a bendable knee.
    pair = np.zeros_like(fg)
    for side in [x < cx0, x >= cx0]:
        lower = fg & side & (y >= start)
        items = figure_head._components(lower, max(40, .0008*height**2))
        main = next((m for _,_,m in items if m[bottom-height//15:].any()),None)
        if main is None:
            return None
        sy, sx = np.nonzero(main)
        if sy.min() > start+height*.025 or np.ptp(sx) > .25*height:
            return None
        upper = main & (y < start+reach)
        if upper.sum() < 5:
            return None
        palette = np.median(lab[upper],axis=0)
        ref = np.nonzero(upper)[1]
        for j in range(start-1, hem-1, -1):
            matching = (np.linalg.norm(lab[j]-palette,axis=1) < 34) & fg[j] & side[0]
            matching &= abs(x[0]-np.median(ref)) < max(6,.62*np.ptp(ref))
            if matching.sum() < .27*np.ptp(ref):
                break
            main[j] |= matching
        pair |= main
    # Both sides must exhibit a corresponding change of garment or width.
    palette = np.array([np.median(lab[j,pair[j]],axis=0) if pair[j].any() else [0]*3
                        for j in range(start,bottom+1)])
    length = len(palette)
    step = max(2,round(length*.035))
    points = np.arange(max(step,round(length*.115)),round(length*.87))
    if length < 42 or not points.size:
        return None
    change = np.linalg.norm(palette[points+step]-palette[points-step],axis=1)
    if change.max() <= 28:
        return None
    cut = int(points[np.argmax(change)])
    if cut < length*.36:
        # The colour jump can be the top of a tall boot. Keep the shaft on
        # the shin and locate the foot by its simultaneous widening on both
        # sides. Never create an ankle just because a height ratio was met.
        widths = np.stack([(pair & side).sum(axis=1)[start:bottom+1]
                           for side in (x < cx0, x >= cx0)])
        search = np.arange(round(.50*length), round(.87*length))
        ratio = (widths[:,search+step] / np.maximum(1,widths[:,search-step])).min(axis=0)
        if ratio.max() < 1.13:
            return None
        cut = int(search[np.argmax(ratio)])
    boot = start+cut
    return pair & (y<boot),pair & (y>=boot),start,boot


def _bare_arms(rgb, lab, head, fg, jaw, d, cx, waist, hem):
    """Find paired exposed arms, using this drawing's face as a colour reference."""
    if not head.get("face",np.zeros(1,bool)).any():
        return None
    y, x = np.ogrid[:fg.shape[0],:fg.shape[1]]
    skin = np.median(lab[head["face"]],axis=0)
    band = (y>jaw+.46*d) & (y<min(hem,waist+1.25*d))
    hints = band & fg & (np.linalg.norm(lab.astype(np.float32)-skin, axis=2)<24)
    arms = np.zeros_like(fg)
    hands = np.zeros_like(fg)
    spans = []
    for direction in [-1,1]:
        outer = (x-cx)*direction
        mask = hints & (outer > .46*d) & (outer < 2.15*d)
        close = cv2.morphologyEx(mask.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((3,3),np.uint8))>0
        for (_, _), _, region in figure_head._components(close, .075*d*d):
            rows, cols = np.nonzero(region)
            span = np.ptp(rows)
            if (not (.78*d < span < 2.65*d) or np.ptp(cols) > 1.18*d
                    or not (rows.min() < waist < rows.max()+.15*d)
                    or np.mean(abs(cols-cx)) < .70*d):
                continue
            # The visible wrist is the narrow transition before the flare of the hand.
            last = int(rows.max())
            start = int(rows.min())
            counts = region.sum(1)
            zone = np.arange(start+int(.59*span), start+int(.79*span)+1)
            ref = np.median(counts[start+int(.2*span):start+int(.65*span)])
            if ref < .09*d or ref > .47*d:
                continue
            # Prefer the final local minimum before the palm widens. A row
            # clipped by the cuff must not pull one wrist much higher.
            wrist = int(zone[np.argmin(abs(counts[zone]-.88*ref)+.42*abs(zone-start-.70*span))])
            limb = _expand(region,max(1,round(.04*d))) & fg
            # Include outline ink on the fingertips without entering the skirt.
            limb |= _expand(limb,1) & (rgb.max(2)<115) & fg
            arms |= limb & (y<wrist)
            hands |= limb & (y>=wrist)
            spans.append((last-start,wrist))
            break
    if len(spans)<2 or min(v[0] for v in spans) < max(v[0] for v in spans)*.58:
        return None
    if abs(spans[0][1]-spans[1][1]) > .45*d:
        return None
    return arms,hands


def _compact(base, learned, a, rgba, fg, sem, report):
    rgb = rgba[:,:,:3].copy()
    lab = cv2.cvtColor(rgb,cv2.COLOR_RGB2LAB)
    y,x = np.ogrid[:fg.shape[0],:fg.shape[1]]
    top, bottom = [int(v) for v in np.flatnonzero(fg.any(1))[[0,-1]]]
    cx, d, jaw = a["x"],a["d"],a["chin"]
    head = figure_head.regions(a,rgb,fg)
    head_mask = _mask(head,head,fg)
    result = {key:m.copy() for key,m in base.items()}
    # A provisional face can extend into the lapels or move a shirt into
    # back hair. Retire only labels for which a bilateral replacement exists.
    for key in ("eyes_left","eyes_right","face","nose","eyebrows","mouth","neck","hair_front","hair_back"):
        result.pop(key,None)
    for m in result.values():
        m[y[:,0] <= jaw] = False
    report["head"] = dict(source="anime_pair",center=[round(cx,2),round(a["y"],2)],
                          pair_error=a["pair_error"],distance=round(d,2),jaw=round(jaw,2),
                          lip_pixels=int(head.get("mouth",np.zeros(1)).sum()))
    free = fg & ~head_mask
    # Supply short unclassified discontinuities, not painted regions, to
    # nearest credible head samples. Preserve existing props outside the head.
    contact = _expand(head_mask,max(2,round(.085*d)))
    gap = free & (y<=jaw+1) & (contact | (abs(x-cx)<.64*d))
    torso = free & ~gap & (y>jaw) & (y<jaw+1.6*d)
    if "clothes_top" in learned:
        _put(result,"clothes_top",torso & learned["clothes_top"])
    neck_zone = (abs(x-cx)<.22*d) & (y>jaw) & (y<jaw+.29*d) & free
    neck_skin = np.median(lab[head["face"]],axis=0)
    neck = neck_zone & (np.linalg.norm(lab.astype(np.float32)-neck_skin,axis=2)<39)
    if neck.sum() > .012*d*d:
        _put(result,"neck",neck)
    pair = _leg_pair(fg, lab, sem, cx, top, bottom)
    if pair is not None:
        legs, feet, start, shoe = pair
        # Locate the waist by the transition between garment colour samples,
        # supported by a change in the centre strip, not a fixed body fraction.
        zone = np.arange(round(jaw+.24*(start-jaw)),round(jaw+.68*(start-jaw)))
        core = (abs(x-cx)<.52*d) & fg
        colors = np.array([np.median(lab[j,core[j]],axis=0) if core[j].any() else [0]*3 for j in zone])
        radius = max(3,round(.12*d))
        if len(zone)>2*radius:
            delta = np.linalg.norm(colors[2*radius:]-colors[:-2*radius],axis=1)
            # Take the middle of the actual colour transition rather than
            # its leading edge in the symmetric gradient window.
            peak = int(delta.argmax())
            plateau = np.flatnonzero((delta>.93*delta.max()) &
                                     (abs(np.arange(len(delta))-peak) <= 2*radius))
            waist = int(zone[radius+int(np.median(plateau) if plateau.size else peak)])
            link = _bare_arms(rgb, lab, head, free, jaw, d, cx, waist, start)
            if link is not None and delta.max()>20:
                arm, hand = link
                for key in ("legs","footwear","legwear","arms","hands","clothes_top","clothes_bottom"):
                    result.pop(key,None)
                _put(result,"clothes_top",free & (y>jaw) & (y<waist) & ~neck)
                # Follow the collar and tie using the central contrasting
                # ink island bounded by the surrounding shirt colour.
                band = (y > jaw) & (y < waist) & free
                sample = band & (abs(x-cx) < .69*d) & (abs(x-cx) > .38*d)
                if sample.sum() > .08*d*d:
                    tone = np.median(lab[sample],axis=0)
                    different = np.linalg.norm(lab.astype(np.float32)-tone,axis=2) > 38
                    trim = band & (abs(x-cx)<.47*d) & (y<jaw+.96*d) & different & ~neck
                    for (_,center_y),_,island in figure_head._components(trim,.04*d*d):
                        if center_y < jaw+.66*d and np.nonzero(island)[0].min() < jaw+.34*d:
                            _put(result,"collar",island)
                _put(result,"clothes_bottom",free & (y>=waist))
                _put(result,"legs",legs)
                _put(result,"footwear",feet)
                _put(result,"arms",arm)
                _put(result,"hands",hand)
                # Allocate ink beyond the ends of the lapels to the closest
                # lock only if its pigment agrees with the lower lock itself.
                # Resolve the actual region between projecting locks. Connect
                # each end to colour-compatible ink on its own side only.
                rear = head.get("hair_back")
                if rear is not None:
                    shade = np.median(lab[rear & (y>=a["y"])],axis=0) if (rear & (y>=a["y"])).any() else np.median(lab[rear],axis=0)
                    support = (np.linalg.norm(lab.astype(np.float32)-shade,axis=2)<39)
                    support &= fg & (y<waist) & (abs(x-cx)>.60*d) & (y>jaw) & ~(hand|arm)
                    adjacent = _expand(rear, max(2,round(.06*d)))
                    for _,_,m in figure_head._components(support, .015*d*d):
                        if (m & adjacent).any():
                            head["hair_back"] |= m
                    # A sleeve and a long lock often share outline ink. Keep
                    # outer strands that cross the shoulder with the moving hair.
                    region = fg & (y>jaw) & (y<jaw+1.23*d) & ~(arm|hand|neck)
                    outer = region & (abs(x-cx)>1.03*d)
                    dark = np.linalg.norm(lab.astype(np.float32)-shade,axis=2)<53
                    root = head["hair_back"] | (outer & dark)
                    end = (outer & _expand(root,max(2,round(.065*d))) &
                           (abs(x-cx)>1.13*d))
                    head["hair_back"] |= end
                    tint = region & (abs(x-cx)<.54*d) & (y<jaw+.34*d) & dark
                    head["hair_back"] |= tint & _expand(head["hair_back"],3)
                report["body"] = dict(waist=waist,hem=start,boots=shoe,hand_pixels=int(hand.sum()))
    if "body" not in report:
        # Do not classify a cape as long hair when the head prediction ends
        # above the shoulders. Retain body detail from the visible parser.
        for key in ("clothes_top","clothes_bottom","arms","hands","legs","legwear","footwear"):
            if key in learned:
                _put(result,key,learned[key] & free & ~gap & (y>jaw+.11*d))
    for k,v in head.items():
        _put(result,k,v)
    for v in result.values():
        v[gap]=False
    return _assign_near(result,fg)


def _trousers(parts, learned, rgba, fg, anchor, report):
    """A single pair of trouser legs, even if the hems touch at the centre.

    The garment classifier must agree with a bilateral transition in the
    original pixels. Wide cape wings and held items stay above the leg split.
    """
    if report.get("garment") != "trousers" or not {"clothes_bottom","clothes_top","legwear"} <= set(learned):
        return
    y,x = np.ogrid[:fg.shape[0],:fg.shape[1]]
    rows = np.flatnonzero(fg.any(1))
    height = int(np.ptp(rows))+1
    top,bot = int(rows.min()),int(rows.max())
    low = learned["legwear"] & (y > top+.72*height)
    if low.sum()<.004*height*height:
        return
    xs = np.nonzero(low)[1]
    cx = int(round(.5*(np.percentile(xs,3)+np.percentile(xs,97))))
    span = np.percentile(xs,97)-np.percentile(xs,3)
    if (abs(cx-anchor[0])>.15*height or not .075*height<span<.42*height
            or min(low[:,:cx].sum(),low[:,cx:].sum())<.28*low.sum()):
        return
    # Estimate the top of the trousers by the first sustained colour change
    # on BOTH thighs, avoiding the shirt's centre buttons and the outside coat.
    bands = [((x-cx)*sign>.08*span)&((x-cx)*sign<.32*span) for sign in (-1,1)]
    start = int(np.percentile(np.nonzero(learned["clothes_bottom"])[0],3))
    stop = int(np.percentile(np.nonzero(low)[0],6))
    lead = max(3,round(.018*height))
    # A small facial edit can shift an upstream coarse garment boundary
    # by many rows. Prefer the two leg palettes to an unstable upper bound.
    rows = np.arange(max(top+round(.44*height),start-round(.12*height)),
                     min(top+round(.78*height),stop-2*lead))
    if len(rows)<lead*2 or rows[0]<lead:
        return
    rgb = rgba[:,:,:3]
    values=[]
    for band in bands:
        samples = rgb[:,band[0]]
        before = np.median(samples[rows-lead],axis=1)
        after = np.median(samples[rows+lead],axis=1)
        values.append(np.linalg.norm(after-before,axis=1))
    signal = np.minimum(*values)
    if signal.max()<30:
        return
    match = (signal>.82*signal.max()) & (abs(rows-rows[signal.argmax()])<2*lead)
    waist = int(np.median(rows[match]))
    # A wool jacket can end on a much darker waistband. Recover the start
    # of that band when its hue is continuous with the trousers below it.
    strip=rgb[:,(bands[0]|bands[1])[0]]
    hue=cv2.cvtColor(strip,cv2.COLOR_RGB2HSV)
    vivid=hue[:,:,1]>126
    center=np.exp(2j*np.pi*hue[:,:,0].astype(float)/180)
    means=(center*vivid).sum(1)/np.maximum(1,vivid.sum(1))
    bottom_color=np.mean(means[waist+lead:waist+2*lead])
    upper_color=np.mean(means[waist-3*lead:waist-2*lead])
    if abs(bottom_color)>.70 and abs(bottom_color-upper_color)>.75:
        for j in range(max(top,waist-2*lead),waist):
            if (abs(means[j:waist+lead]-bottom_color)<.45).mean()>.96:
                waist=j
                break
    if not .18*height < bot-waist < .52*height:
        return
    # Preserve a dark cape if a different pigment surrounds both sides of
    # the trouser panels, even though the parser lumps it in with the pants.
    support = learned["clothes_bottom"]|learned["legwear"]|learned.get("legs",False)
    lower = fg & (y>=waist)
    samples = lower & (y<stop) & (bands[0]|bands[1])
    if samples.sum()<100:
        return
    palette = np.median(rgb[samples],axis=0)
    width_cap = max(.61*span,.09*height)
    outside = lower & (abs(x-cx)>width_cap) & (y<stop+lead)
    curtain = outside & (np.linalg.norm(rgb.astype(np.float32)-palette,axis=2)>31)
    # Only a connected drape which contacts the clothing on both sides of
    # the waist may be longer than the trouser waistline.
    cape = np.zeros_like(fg)
    for (_,cy),count,region in figure_head._components(curtain,.0015*height**2):
        if np.where(region)[0].min()<=waist+lead and cy<stop:
            cape |= region
    lower &= ~cape
    if (support & lower).sum()<.63*lower.sum():
        return
    last = bot-waist
    line = np.arange(waist+int(last*.53),min(bot-lead,waist+int(last*.93)))
    widths = np.array([(lower & side).sum(1) for side in (x<cx,x>=cx)])
    if not line.size:
        return
    gain = np.min(widths[:,line+lead]/np.maximum(1,widths[:,line-lead]),axis=0)
    if gain.max()>1.15:
        shoe = int(line[np.argmax(gain)])
    else:
        # A pair of flat boots can lack a heel flare. Only accept a
        # corresponding bilateral colour change near the ankles.
        evidence=[]
        for band in bands:
            color=np.median(rgb[:,band[0]],axis=1)
            evidence.append(np.linalg.norm(color[line+lead]-color[line-lead],axis=1))
        change=np.minimum(*evidence)
        if change.max()<25:
            return
        shoe=int(line[np.argmax(change)])
    if min((lower & side & (y>=shoe)).sum() for side in (x<cx,x>=cx))<.0009*height**2:
        return
    # Existing edited projects never enter this method. Attach the top strip
    # mislabelled as trousers to the shirt, then keep the trouser legs mobile.
    for name in ("legwear","footwear","legs","clothes_bottom"):
        if name in parts:
            patch=parts[name] & (y<waist)
            _put(parts,"clothes_top",patch)
    # When a dark cape touches dark trousers, the outline itself can be
    # misread as a thin leg. A lower limb must continue to its own ankle.
    if cape.any():
        limit = (y < stop+lead) & (abs(x-cx)>width_cap)
        edge = limit & lower & _expand(cape, max(2,round(.015*span)))
        cape |= edge
        lower &= ~edge
        for _,count,m in figure_head._components(lower,1):
            if not m[shoe:].any() and count < .10*lower.sum():
                cape |= m
                lower &= ~m
    _put(parts,"clothes_top",cape)
    from .figure_contacts import divide_trousers, folded_gesture
    report["trousers"]=dict(waist=waist,boots=shoe,cape_pixels=int(cape.sum()))
    pair = divide_trousers(lower, rgb, waist, shoe, span)
    if pair is None:
        _put(parts,"legs",lower & (y<shoe))
        _put(parts,"footwear",lower & (y>=shoe))
    else:
        left, right, evidence = pair
        report["trousers"]["seam"] = evidence
        for side, panel in (("L", left), ("R", right)):
            _put(parts,"leg_"+side,panel & (y<shoe))
            _put(parts,"boot_"+side,panel & (y>=shoe))
    if cape.any() and "head" in report:
        recovered = folded_gesture(parts, rgb, report["head"])
        if recovered:
            fragments = _mask(parts, ("arms", "hands"), fg)
            _put(parts, "clothes_top", fragments)
            for name, pixels in recovered.items():
                _put(parts, name, pixels)
            report["folded"] = {name:int(m.sum()) for name,m in recovered.items()}


def _restore_face(parts, learned, anchor, fg, rgba, report):
    """Repair an implausible geometric face when YuNet and parsing concur."""
    if not {"face","clothes_top"}<=set(learned) or anchor.source!="yunet":
        return
    face = learned["face"]
    y,x=np.ogrid[:fg.shape[0],:fg.shape[1]]
    cx,cy=anchor.eye_mid
    d=anchor.eye_distance
    near=abs(x-cx)<d*1.18
    h=anchor.box[3]-anchor.box[1]
    left=_mask(learned,("eyes_left","irides_left","eyewhite_left","eyelash_upper_L","eyelash_lower_L"),fg)
    right=_mask(learned,("eyes_right","irides_right","eyewhite_right","eyelash_upper_R","eyelash_lower_R"),fg)
    if min(left.sum(),right.sum())<.017*d*d or d<20:
        return
    eyes=left|right
    lip=learned.get("mouth")
    if lip is None or not lip.any() or not fg.any():
        return
    align=(abs(x-cx)<.52*d)&(y>cy+.21*h)&(y<anchor.box[3]-.08*h)
    lip=lip & align
    if lip.sum()<4 or np.ptp(np.nonzero(lip)[1])<.18*d:
        return
    if ((near & (abs(y-cy)<.26*h) & eyes).sum() < .90*eyes.sum()
            or not .48*d*d < face.sum() < 5*d*d):
        return
    for k in ("eyes_left","eyes_right","eyebrows","nose","mouth","neck","face"):
        parts.pop(k,None)
    _put(parts,"clothes_top",learned["clothes_top"] & (y>=cy+.35*h))
    # Enforce face/coat colour separation below the actual eyes only. This
    # excludes a bright scarf which can otherwise rotate rigidly with the jaw.
    face=face & near & (y<anchor.box[3])
    _put(parts,"face",face)
    for k in ("eyebrows","nose"):
        if k in learned:
            m=learned[k] & near & (abs(y-cy)<.30*h)
            if m.sum()>.004*d*d:
                _put(parts,k,m)
    # A sparse line drawing can confuse sideburns with a socket, and a
    # small chin crease with the lip. Recheck the actual bilateral ink.
    from .figure_contacts import line_features
    detail = line_features(parts, rgba[..., :3], fg, anchor, left, right, lip)
    if detail:
        left, right, lip = detail
    _put(parts,"mouth",lip)
    _put(parts,"eyes_left",left)
    _put(parts,"eyes_right",right)
    report["face_recovery"]={"lip_pixels":int(lip.sum()),"eyes":[int(left.sum()),int(right.sum())]}


def _local_evidence(base, learned, anchor, rgba, fg, report):
    """Adjudicate only near boundaries where appearance and local parsing agree.

    Keep full original fingers and loose objects. A different model covering
    the same area is not by itself evidence to replace an entire sleeve.
    """
    result = {k:v.copy() for k,v in base.items()}
    # Lock face details, limb roots, and any user-independent prop.
    hair = _mask(base, ("hair_front","hair_back"), fg)
    shirt = _mask(base, ("clothes_top","clothes_bottom","neck","arms","legs"), fg)
    d = max(8, anchor.eye_distance)
    cx,cy = anchor.eye_mid
    y,x = np.ogrid[:fg.shape[0],:fg.shape[1]]
    radius = max(2,round(.18*d))
    if hair.any() and shirt.any():
        lab = cv2.cvtColor(rgba[:,:,:3],cv2.COLOR_RGB2LAB).astype(np.float32)
        # Colours come from confident interiors. Match several brightness
        # bands to retain shadows on saturated locks. Keep the threshold
        # relative to the competing garment, especially on navy uniforms.
        known = hair & _mask(learned,("hair_front","hair_back"),fg) & (y<cy+d*1.2)
        target = _mask(learned,("hair_front","hair_back"),fg) & shirt
        target &= (abs(x-cx)>.66*d) & (y>cy-.46*d) & _expand(hair,round(d*1.6))
        known_shirt = shirt & _mask(learned,("clothes_top","arms","clothes_bottom"),fg)
        if target.sum()>5 and known.sum()>40 and known_shirt.sum()>60:
            def distance(palette, samples):
                levels=np.quantile(palette[:,0],[.1,.32,.55,.8,.96])
                swatches=[np.median(palette[abs(palette[:,0]-q)<=9],axis=0)
                          for q in levels if (abs(palette[:,0]-q)<=9).sum()>4]
                if not swatches:
                    swatches=[np.median(palette,axis=0)]
                return np.linalg.norm(samples[:,None]-np.stack(swatches)[None],axis=-1).min(1)
            hair_delta=distance(lab[known], lab[target])
            fabric_delta=distance(lab[known_shirt],lab[target])
            seed=np.zeros_like(hair)
            seed[target]=(hair_delta<30)&(hair_delta+9<fabric_delta)
            connected=_expand(hair,radius)
            for _,count,m in figure_head._components(seed,max(4,round(.012*d*d))):
                if (m & connected).any() and count<.3*hair.sum():
                    _put(result,"hair_back",m)
    for key in ("eyes_left","eyes_right"):
        if key not in base or key not in learned or "face" not in result:
            continue
        old,new=base[key],learned[key]
        # Keep iris ink already selected. Import only supported pixels of the
        # same socket with a contrasting local stroke or iris hue.
        if .60*old.sum() <= new.sum() <= 2*old.sum() and (old & new).sum() > .45*old.sum():
            nearby=new & result["face"] & _expand(old,max(1,round(.12*d)))
            if nearby.any():
                skin=np.median(rgba[result["face"],:3],axis=0)
                contrast=np.linalg.norm(rgba[nearby,:3]-skin,axis=1)
                nearby[nearby]=contrast>45
                _put(result,key,nearby)
    report["method"]="semantic_boundary_fusion"
    return _assign_near(result,fg)


def _separate_neckwear(parts,rgba,fg,report):
    """Look for a high-chroma scarf crossing the neckline with a trailing end."""
    if not {"face","clothes_top","mouth"} <= set(parts) or "collar" in parts:
        return
    y,x = np.ogrid[:fg.shape[0],:fg.shape[1]]
    rows,cols = np.where(parts["mouth"])
    if rows.size<4:
        return
    cx, my = float(np.median(cols)),float(np.median(rows))
    ys, xs = np.where(parts["face"])
    if ys.size<100:
        return
    width=int(np.ptp(xs))+1
    height=int(np.ptp(ys))+1
    # A strongly distinct band must be present on both sides of the neck,
    # with enough shirt below it. Restrict to the segmented upper costume.
    hsv=cv2.cvtColor(rgba[:,:,:3],cv2.COLOR_RGB2HSV)
    region=(parts["clothes_top"] | parts["face"] | parts.get("hair_back",False))
    nearby=region & (abs(x-cx)<.39*width) & (y>ys.max()) & (y<ys.max()+.32*height)
    vivid=(hsv[:,:,1]>146)&(hsv[:,:,2]>88)
    if (vivid & nearby).sum()<.035*width*height:
        return
    hues=hsv[:,:,0].astype(np.int16)
    counts=np.bincount(hues[nearby & vivid],minlength=180)
    hue=int(np.argmax(counts))
    delta=np.minimum(abs(hues-hue),180-abs(hues-hue))
    selected=(delta<13) & (hsv[:,:,1]>114) & (hsv[:,:,2]>41) & region & (y>my-.23*height)
    broad=cv2.morphologyEx(selected.astype("uint8"), cv2.MORPH_CLOSE,
                           np.ones((max(3,(width//26) | 1),)*2,np.uint8))>0
    for (_,cy),n,mask in figure_head._components(broad & region,.04*width*height):
        span=mask & nearby
        if (span.sum()<.025*width*height or not (span & (x<cx-.13*width)).any()
                or not (span & (x>cx+.13*width)).any()):
            continue
        ys0,xs0=np.nonzero(mask)
        if np.ptp(xs0)<.54*width or np.ptp(xs0)>1.65*width or cy>ys.max()+.82*height:
            continue
        # Do not put a whole long scarf on a short neck deformer. Keep the
        # descending tail on the clothing and separate the neck band only.
        band = mask & (y<ys.max()+.43*height) & (abs(x-cx)<.72*width)
        if band.sum() > .48*parts["clothes_top"].sum():
            continue
        _put(parts,"collar",band)
        report["collar_pixels"]=int(band.sum())
        if "trousers" in report and not any(k in parts for k in ("arms", "hands", "sleeves")):
            from .figure_contacts import tucked_sleeves
            panels = tucked_sleeves(parts, rgba[..., :3], report["trousers"]["waist"])
            for name, pixels in panels.items():
                _put(parts, name, pixels)
            if panels:
                report["tucked"] = {name:int(m.sum()) for name,m in panels.items()}
                from .figure_contacts import scarf_drape
                panel = scarf_drape(parts,rgba[..., :3],report["trousers"]["waist"])
                if panel is not None:
                    _put(parts,"scarf_drape",panel)
                    report["drape_pixels"] = int(panel.sum())
                # A dark outline at the very edge belongs to the nearest
                # sleeve or scarf. It must not seed completion of the coat.
                remaining = parts["clothes_top"]
                n, ids, stats, _ = cv2.connectedComponentsWithStats(np.uint8(remaining))
                if n>1:
                    small = (stats[:,4]<.035*remaining.sum())[ids] & remaining
                    for k in ("tucked_sleeve_L","tucked_sleeve_R","scarf_drape","collar","face"):
                        if k in parts:
                            piece = remaining & small & _expand(parts[k],3)
                            _put(parts,k,piece)
        break


def _learned(image):
    from .semantic import SemanticSegmenter
    engine = SemanticSegmenter(device="cpu",model_type="isnet")
    engine._request_detail = "standard"
    masks = engine.segment(image)
    # Keep the raw parsing maps in memory just for this cut. Never serialize
    # logits in the user manifest or run the human parser a second time.
    evidence = dict(engine._parsing)
    evidence["_contacts"] = getattr(engine, "_portrait_raster", None)
    return masks,evidence,engine._anchors


def fuse(image, base, evidence):
    """Return a validated visible partition and a compact audit record."""
    info = {"method":"edge_components","changes":{}}
    roots = [Path(p) for p in os.environ.get("LIVE2D_MODELS_DIR","models").split(os.pathsep) if p]
    available = any((root/name).is_file() for root in roots for name in
                    ("anime-head.onnx", "schp-lip.onnx", "schp.onnx", "rembg/isnet-anime.onnx"))
    if not base or not available:
        info["reason"]="no_local_weights" if base else "no_visible_parts"
        return base,info
    rgba = np.asarray(image.convert("RGBA"))
    fg = rgba[...,3]>8
    yy = np.flatnonzero(fg.any(1))
    if not len(yy) or np.ptp(yy)<164 or fg.mean()>.95:
        info["reason"]="no_silhouette"
        return base,info
    try:
        learned, parsing, anchors = _learned(image)
        info["torso_parser"] = str(parsing.get("backend","unknown"))
        info["garment"] = str(parsing.get("garment","unknown"))
        info["head_parser"] = str(parsing.get("head_parser",{}).get("state","none"))
        box = evidence.get("face_box") or [0,0,0,0]
        large = box[2]-box[0] > .14*np.ptp(yy)
        head = figure_head.locate(rgba[:,:,:3],rgba[...,3]>128) if large or evidence.get("face_source") != "yunet" else None
        # Extremely small dot eyes can be genuine. When a landmark detector
        # and the detailed portrait parser both support a smile, prefer their
        # higher-resolution mouth over the paired-eye fallback.
        if (head and "mouth" not in base and learned.get("mouth",fg & False).sum()>=6
                and anchors and anchors.source=="yunet" and info["head_parser"]=="applied"
                and head["left"].sum()+head["right"].sum()<.20*head["d"]**2):
            head=None
        if head is not None:
            proposed = _compact(base, learned, head, rgba, fg, parsing, info)
            if not proposed:
                info.update(method="edge_components", reason="partition_mismatch")
                return base, info
            locks = figure_head.temple_locks(proposed,rgba[..., :3],info["head"])
            if locks:
                info["locks"] = locks
            _trousers(proposed,learned,rgba,fg,(head["x"],head["y"]),info)
            proposed = _assign_near(proposed,fg)
            info["method"]="anime_pair_body_fusion"
        elif anchors is not None and (info["head_parser"]=="applied" or parsing.get("_contacts") is not None):
            proposed = _local_evidence(base,learned,anchors,rgba,fg,info)
            if large and evidence.get("face_source")!="yunet" and "mouth" not in base:
                _restore_face(proposed,learned,anchors,fg,rgba,info)
            _trousers(proposed,learned,rgba,fg,anchors.eye_mid,info)
            if "face_recovery" in info:
                _separate_neckwear(proposed,rgba,fg,info)
            proposed = _assign_near(proposed,fg)
        else:
            info["reason"]="unconfirmed_landmarks"
            return base,info
        if (not proposed or any(m.shape != fg.shape for m in proposed.values())
                or not np.array_equal(_mask(proposed,proposed,fg),fg)
                or sum(int(m.sum()) for m in proposed.values())!=int(fg.sum())):
            info.update(method="edge_components",reason="partition_mismatch")
            return base,info
        if parsing.get("_contacts") is not None and anchors is not None:
            from .material_contacts import resolve
            proposed = resolve(proposed,rgba,fg,parsing["_contacts"],anchors.box,info,anchors)
        info["changes"]={name:int((base.get(name,False)^proposed.get(name,False)).sum())
                         for name in sorted(set(base)|set(proposed))}
        return proposed,info
    except (RuntimeError,ValueError,ArithmeticError,IndexError,KeyError,ImportError,OSError,cv2.error) as exc:
        info.update(method="edge_components",reason="fusion_unavailable",failure=type(exc).__name__)
        return base,info
