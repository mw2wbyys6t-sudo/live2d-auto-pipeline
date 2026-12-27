"""Contour-guided correction after learned foreground extraction.

Only enable on a frontal silhouette with sustained negative space between
the legs. Keep arbitrary poses on the original segmentation path.
"""
import numpy as np
import cv2


def refine_hem(out, rgba, garment):
    """Connect the skirt to the photographed edge above each stocking.

    Coarse parsing can allocate lace to a thigh or a triangular wedge of
    fabric to the gap between the legs. Trace the first material transition
    on a column up from the leg. Do nothing for trousers or unusual poses.
    """
    if garment=='trousers' or not {'clothes_bottom','legs'} <= set(out):
        return {}
    legs, skirt = out['legs'],out['clothes_bottom']
    if not legs.any() or not skirt.any():
        return {}
    combined = legs | skirt
    h,w = legs.shape
    span = int(np.ptp(np.where(combined)[0]))
    skip = max(3,round(.017*span))
    if span<140:
        return {}
    rows = np.flatnonzero(legs.sum(1)>max(5, .34*legs.sum(1).max()))
    if not len(rows):
        return {}
    start = max(0,rows[0]-skip*6)
    end = min(rows[-1],rows[0]+skip*8)
    if end-start < 5*skip:
        return {}
    widths = combined.sum(1)
    indices = np.arange(start+skip,end-skip)
    scores = widths[indices-skip]-widths[indices+skip]
    cut = int(indices[scores.argmax()])
    if widths[cut-skip] < 1.35*widths[cut+skip]:
        return {}
    ref = min(cut+3*skip,end-1)
    stripe = combined[ref:min(h,ref+skip)].any(0)
    edges = np.flatnonzero(np.diff(np.r_[0,stripe,0])).reshape(-1,2)
    edges = [(l,r) for l,r in edges if r-l>skip]
    if len(edges)!=2:
        return {}
    slab = np.s_[start:ref+1,:]
    lab = cv2.cvtColor(rgba[slab][...,:3],cv2.COLOR_RGB2LAB).astype('float32')
    proposal = np.zeros_like(combined[slab])
    for l,r in edges:
        band = lab[-skip:,l:r][combined[slab][-skip:,l:r]]
        if not len(band):
            return {}
        median = np.median(band,axis=0)
        # Observe each column separately to preserve outline ink and shading.
        pad = max(3,round(.18*(r-l)))
        lo,hi = max(0,l-pad),min(w,r+pad)
        local = lab[:,lo:hi]
        dist = np.linalg.norm(local-median,axis=2)
        match = (dist<max(38,np.percentile(np.linalg.norm(band-median,axis=1),93)+12)) & combined[slab][:,lo:hi]
        match = cv2.morphologyEx(match.astype('uint8'),cv2.MORPH_CLOSE,
                                  np.ones((3,3),'uint8')).astype(bool)
        run = cv2.morphologyEx(match.astype('uint8'),cv2.MORPH_OPEN,
                                np.ones((max(3,skip//2),1),'uint8'))
        num,cc,stats,_ = cv2.connectedComponentsWithStats(run)
        if num<=1:
            return {}
        main = int(np.bincount(cc[-skip:][cc[-skip:]>0]).argmax()) if np.any(cc[-skip:]) else 0
        if not main or stats[main,1]<skip or stats[main,1]>len(lab)-skip:
            return {}
        region=cc==main
        # Check column starts individually. The scalloped hem can have
        # several different heights in a single image row.
        region &= match
        valid = region.any(0)
        if valid.sum()<5:
            return {}
        heads = region.argmax(0)
        smooth = cv2.medianBlur(heads.astype("float32")[None,:],5)[0]
        heads = np.where(valid, np.maximum(heads, smooth-2), len(lab))
        region = (np.arange(len(lab))[:,None]>=heads)&combined[slab][:,lo:hi]
        # Keep linework on both sides of a connected leg.
        ys = np.where(region.any(1))[0]
        for j in ys:
            ix = np.flatnonzero(region[j])
            a,b = max(0,ix[0]-2),min(hi-lo,ix[-1]+3)
            keep = region[j].copy()
            keep[a:ix[0]]=True
            keep[ix[-1]+1:b]=True
            # Include outline ink and side pixels once the leg is clear.
            if j+start>cut+skip*1.45:
                keep[:]=True
            proposal[j,lo:hi]=combined[start+j,lo:hi]&keep
    for j in range(cut-start+skip,len(proposal)):
        if widths[start+j]<=max(5,np.median(widths[ref-skip:ref])*1.08):
            proposal[j] = combined[start+j]
    if proposal.sum()<.42*legs[slab].sum() or proposal.sum()>1.8*legs[slab].sum():
        return {}
    changed = int((proposal!=legs[slab]).sum())
    legs[slab] = proposal
    skirt[slab] = combined[slab] & ~proposal
    return {'hem_edge_pixels':changed,'hem_transition_row':cut}


def _restore_distal_hands(parts, refined, fg, cx):
    """Keep a supported wrist when silhouette tracing follows hair or a sleeve."""
    if "hands" not in parts or "arms" not in parts:
        return
    columns = np.arange(fg.shape[1])[None, :]
    for side in (columns < cx, columns >= cx):
        if "hands" in refined and (refined["hands"] & side).any():
            continue
        arm = parts["arms"] & side & fg
        candidates = parts["hands"] & side & fg
        rows = np.flatnonzero(arm.any(axis=1))
        if not len(rows) or not candidates.any():
            continue
        # Skin fragments above a sleeve break can be labelled as hands. Require
        # a distal component touching the forearm and extending beyond its tip.
        count, labels, stats, _ = cv2.connectedComponentsWithStats(candidates.astype("uint8"))
        adjacent = cv2.dilate(arm.astype("uint8"), np.ones((3, 3), "uint8")).astype(bool)
        supported = []
        for index in range(1, count):
            _, top, width, height, area = stats[index]
            if top <= np.median(rows) or top + height - 1 <= rows[-1]:
                continue
            if area < 12 or min(width, height) < 3 or height > len(rows) / 2:
                continue
            if np.count_nonzero(adjacent & (labels == index)) >= 2:
                supported.append(index)
        if len(supported) != 1:
            continue
        hand = labels == supported[0]
        # Revert only the affected limb. Restore old ownership of strands
        # swallowed by the contour trace, leaving torso/leg refinements intact.
        displaced = refined["arms"] & side & ~(arm | candidates)
        for key, original in parts.items():
            if key not in ("arms", "hands") and (original & displaced).any():
                reassigned = original & displaced
                refined.setdefault(key, np.zeros_like(fg))[reassigned] = True
                refined["arms"][reassigned] = False
                displaced &= ~reassigned
        for mask in refined.values():
            mask[arm | hand] = False
        refined["arms"] |= arm
        refined.setdefault("hands", np.zeros_like(fg))[hand] = True


def refine_body(parts, rgba, foreground):
    if not {'face','clothes_bottom','arms'} <= parts.keys():
        return parts
    alpha = rgba[..., 3]
    fg = (alpha > 10) if (alpha == 0).mean() > .05 else foreground
    if fg is None or not fg.any():
        return parts
    fg = fg.astype(bool)
    yy, xx = np.nonzero(fg)
    top, bottom = int(yy.min()), int(yy.max())
    h = bottom-top+1
    if h < 320 or h < 1.48 * (xx.max()-xx.min()):
        return parts
    y, x = np.ogrid[:fg.shape[0], :fg.shape[1]]
    rows = (y-top)/h
    lower = fg & (rows>.7)
    xs = np.where(lower)[1]
    if not xs.size:
        return parts
    cx = int((np.percentile(xs, 2)+np.percentile(xs, 98))/2)
    gap = ~fg[:,cx] & fg[:,:cx].any(1) & fg[:,cx:].any(1)
    splits = np.where((rows[:,0]>.39) & (rows[:,0]<.79) & gap)[0]
    start = next((int(j) for j in splits if gap[j:j+h//9].mean()>.94),None)
    if start is None or gap[start:bottom].mean()<.70:
        return parts
    # Fit the hem to outward width collapse rather than a fixed canvas fraction.
    widths = fg.sum(1)
    radius = max(2,h//100)
    ys = np.arange(max(top+int(h*.37),start-h//16), start+1)
    hem = int(ys[np.argmax(widths[ys-radius]-widths[ys+radius])])
    if widths[hem-radius] < widths[hem+radius]*1.2:
        hem = start
    # Detect garment transitions on both legs using robust per-row Lab medians.
    lab = cv2.cvtColor(rgba[:,:,:3],cv2.COLOR_RGB2LAB)
    palette = np.array([np.median(lab[j,fg[j]],axis=0) if widths[j] else [0]*3
                        for j in range(hem,bottom+1)])
    idx = np.arange(int(len(palette)*.46),int(len(palette)*.86))
    contrast = np.linalg.norm(palette[idx+radius]-palette[idx-radius],axis=1)
    boot = hem+int(idx[contrast.argmax()]) if contrast.max()>22 else bottom+1
    if boot > bottom:
        band = np.arange(int(hem+.54*(bottom-hem)),int(hem+.82*(bottom-hem)))
        if band.size:
            widening = widths[band+radius] / np.maximum(1,widths[band-radius])
            if widening.max()>1.48:
                boot = int(band[widening.argmax()])
    legs = fg & (y>=hem)
    # A horizontal cut through a curved hem can leave strips of fabric at
    # both sides of a leg. Only keep pixels connected to the moving limb.
    if widths[max(top,hem-radius)] > 1.4*widths[min(hem+radius,bottom)]:
        j = min(hem+2*radius,bottom)
        for side in (x<cx,x>=cx):
            stripe = fg[j:min(j+radius,bottom+1)] & side
            _, lx = np.where(stripe)
            if len(lx) < radius*3:
                continue
            mid = np.median(lx)
            spread = max(6., np.ptp(lx)*.63)
            legs &= ~(side & (y<j) & (abs(x-mid)>spread))
            # Follow the dominant limb colour upwards to the irregular outline.
            ref = np.median(lab[j:min(j+radius,bottom+1)][stripe],axis=0)
            for i in range(j-1,max(top,hem-2*radius),-1):
                possible = fg[i] & side[0] & (abs(x[0]-mid)<spread)
                match = possible & (np.linalg.norm(lab[i]-ref,axis=1) < 32.)
                if match.sum() < .22*spread:
                    break
                legs[i,possible]=match[possible]

    # Keep separate hands and detached sleeves out of the skirt.
    arms = np.zeros_like(fg)
    for j in range(top+int(.22*h),hem):
        spans = np.flatnonzero(np.diff(np.r_[0,fg[j],0])).reshape(-1,2)
        for a,b in spans:
            if (b<cx-.045*h or a>cx+.045*h) and b-a<.13*h:
                arms[j,a:b]=True
    if arms.sum()<.012*fg.sum():
        return parts
    # A trouser crotch can sit above the fingertips. Follow each isolated
    # component across that row instead of binding fingertips to a thigh.
    if arms[hem-1].any():
        num, regions, stats, _ = cv2.connectedComponentsWithStats(legs.astype('uint8'))
        touching = cv2.dilate(arms[hem-1:hem].astype('uint8'),
                              np.ones((1,5),'uint8'))[0].astype(bool)
        for label in np.unique(regions[hem,touching]):
            if label == 0 or stats[label,cv2.CC_STAT_HEIGHT] > h*.18:
                continue
            extension = regions == label
            arms |= extension
            legs &= ~extension
    # Find the waist from the narrow section between the sleeves. A flared
    # skirt widens towards its hem. Trousers do not share that profile.
    torso=fg & ~arms & (y<hem)
    torso_width=torso.sum(1)
    lo,hi=top+int(.24*h), min(top+int(.48*h),hem-int(.06*h))
    waist=None
    if hi-lo > .03*h:
        smooth=np.convolve(torso_width,np.ones(2*radius+1)/(2*radius+1),'same')
        candidates=np.flatnonzero((np.arange(len(smooth))>=lo)&
                                  (np.arange(len(smooth))<hi)&(smooth>.07*h))
        if candidates.size:
            narrow=candidates[np.argmin(smooth[candidates])]
            wide=np.median(smooth[max(narrow,hem-int(.07*h)):hem-radius])
            if wide > 1.48*smooth[narrow]:
                waist=int(narrow)
    traced = np.zeros_like(fg)
    # Above the armpit a wide sleeve touches the torso. Continue its
    # inside edge up to the shoulder using the first stable detached span.
    for side in (x < cx, x >= cx):
        width = (arms & side).sum(1)
        run = max(4, int(h*.009))
        widths_ok = (width>.024*h) & (width<.128*h)
        stable = np.flatnonzero(np.convolve(widths_ok.astype(float), np.ones(run),
                                           "valid") >= .9*run)
        stable = stable[(stable>top+.235*h) & (stable<top+.395*h)]
        if not stable.size:
            continue
        j = int(stable[0])
        # Do not leave a one-row gap that disconnects the traced shoulder.
        j += int(np.flatnonzero(widths_ok[j:j+run])[0])
        # Follow the inboard edge of a sustained gap between the sleeve
        # and torso, tolerating a few tiny detached strands.
        sample = [float(np.min(abs(np.where(arms[i] & side[0])[0]-cx)))
                  for i in range(j,j+run) if widths_ok[i]]
        if not sample:
            continue
        inner = min(float(sample[0]), float(np.median(sample)))
        if not .033*h < inner < .18*h:
            continue
        traced |= side
        face_y = np.where(parts["face"])[0]
        chin = np.percentile(face_y, 98) if face_y.size else top
        shoulder = int(np.clip(chin+.017*h, top+.164*h, top+.184*h))
        for i in range(shoulder,j):
            mix = (i-shoulder)/max(1,j-shoulder)
            limit = inner*(.84+.16*mix)
            arms[i] |= (fg[i] & side[0] & (abs(x[0]-cx)>limit))
    # Ignore skirt ornaments detached below the fingertips when estimating
    # wrist height. They retain their original class on the body.
    for side in (x < cx, x >= cx):
        n, regions, stats, _ = cv2.connectedComponentsWithStats((arms & side).astype('uint8'))
        if n > 1:
            main = 1 + stats[1:,cv2.CC_STAT_AREA].argmax()
            end = stats[main,cv2.CC_STAT_TOP] + stats[main,cv2.CC_STAT_HEIGHT]
            arms[(y>end+int(.01*h)) & side] = False
    out = {k:v & fg & ~(legs|arms) for k,v in parts.items()}
    # Remove old distal labels that leaked onto face or skirt.
    for key in ("hands","legwear","footwear","legs"):
        out.pop(key,None)
    # Skin at distal end of each detached limb, preserving linework around fingers.
    r,g,b = rgba[:,:,:3].astype(np.int16).transpose(2,0,1)
    skin = arms & (r>b+12) & (r>g+6) & (r>135)
    hands = np.zeros_like(fg)
    for side in [x<cx,x>=cx]:
        region=arms & side
        ry=np.where(region)[0]
        if not ry.size: continue
        cut=ry.max()-.22*(ry.max()-ry.min())
        count=(skin & side).sum(1)
        matches=np.where((count>h*.005)&(np.arange(len(count))>cut))[0]
        if matches.size:
            hands |= region & (y>=matches[0])
    # Isolated sleeve highlights and spurious skin patches must not extend
    # the arm bounding box up into the face or across the elbow cut.
    # Remove old arm fragments attached to the torso on the traced side.
    out['clothes_top'] = out.get('clothes_top',False) | (out['arms'] & traced)
    candidates = (out['arms'] & ~traced) | (arms & ~hands)
    out['arms'] = np.zeros_like(fg)
    for side in [x<cx,x>=cx]:
        count, comps, stats, _ = cv2.connectedComponentsWithStats(
            (candidates & side).astype(np.uint8))
        if count>1:
            out['arms'] |= comps == (1+stats[1:,cv2.CC_STAT_AREA].argmax())
    if not out['arms'].any():
        return parts
    if waist is not None:
        body=(out['clothes_top']|out['clothes_bottom']) & ~out['arms']
        out['clothes_top']=body & (y<waist)
        out['clothes_bottom']=body & (y>=waist)
    out['hands']=out.get('hands',False)|hands
    out['legs']=legs & (y<boot)
    out['footwear']=legs & (y>=boot)
    # Assign any unmatched alpha fringes to their nearest labelled region.
    labels=np.zeros(fg.shape,np.int32)
    names=list(out)
    for n,name in enumerate(names,1):
        labels[out[name]]=n
    holes=fg & (labels==0)
    if holes.any():
        _, nearest=cv2.distanceTransformWithLabels((labels==0).astype('uint8'),cv2.DIST_L2,5,labelType=cv2.DIST_LABEL_PIXEL)
        lookup=np.r_[0,labels[labels>0]]
        labels[holes]=lookup[nearest[holes]]
    refined = {name: labels == n for n, name in enumerate(names, 1) if (labels == n).any()}
    if "arms" in refined:
        _restore_distal_hands(parts, refined, fg, cx)
    return {name: mask for name, mask in refined.items() if mask.any()}
