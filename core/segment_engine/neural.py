"""Local ONNX portrait processing. Never use pixels from a covering layer as seeds."""
from functools import lru_cache
from pathlib import Path
import os
import numpy as np
from PIL import Image


@lru_cache(maxsize=2)
def session(path):
    import onnxruntime as ort
    from .inference_guard import cpu_threads
    options = ort.SessionOptions()
    options.intra_op_num_threads = min(os.cpu_count() or 2, cpu_threads(4))
    options.enable_cpu_mem_arena = False
    return ort.InferenceSession(str(path), options, providers=["CPUExecutionProvider"])


def model(name):
    for directory in os.environ.get("LIVE2D_MODELS_DIR", "models").split(os.pathsep):
        if directory.strip():
            path = Path(directory.strip()) / (name + ".onnx")
            if path.is_file():
                return session(path.resolve())
    return None


def source_evidence(name, visible, parsing, raster):
    """Quantify agreement with the coarse parser, separately from fine ownership.

    SCHP labels have no pupil, sleeve or cuff class. Report the support of
    their enclosing semantic family, never a fabricated fine-part probability.
    """
    if not raster or not visible.any():
        return {}
    ids, confidence = raster[:2]
    contour = raster[2] if len(raster)>2 else {}
    tag = name.lower()
    classes = ()
    family = ""
    for labels, group, prefixes in (
        ((2,1), "hair", ("hair","bang","ribbon","headwear")),
        ((13,), "face", ("eye","iris","irides","mouth","lip","nose","face","brow","tooth","teeth","tongue","ear")),
        ((13,5,6,11,7), "neckline", ("neck","collar")),
        ((14,15,3), "hand", ("hand","finger")),
        ((14,15,5,7,6,3), "arm_or_sleeve", ("arm","cuff","sleeve")),
        ((18,19,8), "footwear", ("boot","shoe","foot","sock")),
        ((16,17,8,9,18,19), "leg_or_trousers", ("thigh","calf","leg","stocking")),
        ((5,6,7,10,11), "upper_garment", ("clothes_top","torso","chest")),
        ((6,9,12,5,7,10), "lower_garment", ("skirt","clothes_bottom","waist","belt")),
    ):
        if tag.startswith(prefixes):
            classes, family = labels, group
            break
    if not classes and tag not in contour:
        return {}
    inside = ids[visible]
    supported = np.isin(inside, classes)
    count = int(supported.sum())
    record = {"family": family, "scope": "coarse_class_only",
              "visible_pixels": int(len(inside)), "supported_pixels": count,
              "support_fraction": round(count/len(inside), 5),
              "mean_support": round(float((confidence[visible]*supported).mean()),5)}
    if tag in contour:
        direct = contour[tag][visible]
        supported = int(direct.sum())
        # Keep SCHP evidence separate. Its ontology has neither neck nor jewellery.
        return {"family": "neckline" if tag=="neck" else "ornament",
                "scope": "jaw_and_skin" if tag=="neck" else "radial_edge",
                "visible_pixels": int(len(inside)), "supported_pixels": supported,
                "support_fraction":round(supported/len(inside),5),
                "mean_support":round(supported/len(inside),5), "coarse":record}
    if family == "face" and parsing.get("landmark_box"):
        x0,y0,x1,y1 = parsing["landmark_box"]
        yy,xx = np.where(visible)
        record["landmark_box_coverage"] = round(float(
            ((xx>=x0)&(xx<x1)&(yy>=y0)&(yy<y1)).mean()),5)
    return record


def parse(parts, image, fg):
    import cv2
    net = model("schp")
    if net is None:
        return parts, {"backend": "rules", "reason": "schp.onnx missing"}
    h, w = fg.shape
    if image.shape[:2] != (h,w):
        raise ValueError("SCHP foreground does not match input canvas")
    frame = image[..., :3][..., ::-1]
    fg = fg.astype(bool)

    def infer(background, keep_aspect):
        # The LIP checkpoint expects BGR. Use an aspect-preserving input and
        # a second contrast view only where the model misses known foreground.
        size = (473,473)
        if keep_aspect:
            scale = 473 / max(h,w)
            size = max(1,int(round(w*scale))), max(1,int(round(h*scale)))
        source = np.where(fg[...,None],frame,background).astype("uint8")
        resized = cv2.resize(source,size,interpolation=cv2.INTER_AREA)
        src = np.full((473,473,3), background, np.uint8)
        x0,y0 = (473-size[0])//2,(473-size[1])//2
        region = np.s_[y0:y0+size[1],x0:x0+size[0]]
        src[region] = resized
        x = (src / 255. - [.406, .456, .485]) / [.225, .224, .229]
        scores = net.run(["logits"], {"pixel_values": x.transpose(2, 0, 1)[None].astype("float32")})[0][0]
        scores -= scores.max(axis=0)
        probs = 1. / np.exp(scores).sum(axis=0)
        ids = scores.argmax(axis=0).astype("uint8")
        ids[probs < .60] = 0
        labels = cv2.resize(ids[region], (w,h), interpolation=cv2.INTER_NEAREST)
        weights = cv2.resize(probs[region], (w,h), interpolation=cv2.INTER_LINEAR)
        labels[~fg] = 0
        return labels, weights

    labels, conf = infer(245,False)
    supported = int(np.count_nonzero(labels))
    views = [{"background":245, "mode":"square", "supported":supported}]
    if supported < .94*np.count_nonzero(fg):
        alt, strength = infer(30,True)
        # Resolve only background/part disagreements by default. Replacing an
        # existing prediction needs a decisive margin and high confidence.
        use = (alt>0) & ((labels==0) | ((strength>conf+.24) & (strength>.93)))
        labels[use], conf[use] = alt[use], strength[use]
        views.append({"background":30, "mode":"letterbox", "supported":int(np.count_nonzero(alt)),
                      "selected_pixels":int(use.sum())})
    # Secondary upper-body crop for small faces, collars and shoulder joints.
    # Use the actual foreground extent, not a fixed canvas anatomy.
    upper_y, upper_x = np.nonzero(fg)
    if len(upper_y)>0 and np.ptp(upper_y) > 1.38*np.ptp(upper_x):
        top = max(0, int(upper_y.min()) - round(.015*h))
        bottom = min(h,top+round(.46*np.ptp(upper_y)))
        cols = np.where(fg[top:bottom])[1]
        if len(cols) and bottom-top >= 160:
            left = max(0,int(cols.min()) - round(.025*w))
            right = min(w,int(cols.max())+round(.025*w)+1)
            region = np.s_[top:bottom,left:right]
            crop = np.where(fg[region][...,None],frame[region],116).astype("uint8")
            x = (cv2.resize(crop,(473,473),interpolation=cv2.INTER_AREA) /
                 255.-[.406,.456,.485])/[.225,.224,.229]
            scores = net.run(["logits"], {"pixel_values": x.transpose(2,0,1)[None].astype("float32")})[0][0]
            scores -= scores.max(axis=0)
            probs = 1. / np.exp(scores).sum(axis=0)
            ids = scores.argmax(axis=0).astype("uint8")
            ids[probs < .60] = 0
            size = right-left,bottom-top
            alt = cv2.resize(ids,size,interpolation=cv2.INTER_NEAREST)
            alt[~fg[region]]=0
            strength = cv2.resize(probs,size,interpolation=cv2.INTER_LINEAR)
            changes = ((labels[region]==0) & (alt>0))
            labels[region][changes] = alt[changes]
            conf[region][changes] = strength[changes]
            views.append({"background":116, "mode":"upper_body", "supported":int(np.count_nonzero(alt)),
                          "selected_pixels":int(changes.sum())})
    out = {k: v.copy() for k, v in parts.items()}
    changes = {}
    yy, xx = np.where(fg)
    if not yy.size:
        return parts, {"backend": "schp", "changed": {}}
    y = (np.arange(h)[:, None] - yy.min()) / max(1, np.ptp(yy))
    center = (float(xx.min()) + xx.max()) / 2
    lateral = abs(np.arange(w)[None, :] - center) / max(1, np.ptp(xx))
    # Reassign only coarse regions near a matching existing component.
    # Explicit eyes, eyebrows, mouth, hair strands and silhouette stay intact.
    def transfer(name, sources, condition, radius):
        if name not in out or not out[name].any():
            return
        near = cv2.dilate(out[name].astype('uint8'), np.ones((radius, radius), 'uint8')) > 0
        for key in sources:
            if key not in out:
                continue
            delta = condition & near & out[key] & ~out[name]
            count = int(delta.sum())
            if count and count < .65 * out[key].sum():
                out[key][delta] = False
                out[name][delta] = True
                changes[name] = changes.get(name, 0) + count
    r = max(5, int(h * .043) | 1)
    transfer("hair_front", ["face", "clothes_top"], (labels == 2) & (y < .15), r)
    transfer("hair_back", ["clothes_top", "neck"], (labels == 2) & (y > .12), r)
    transfer("face", ["hair_back", "hair_front"], (labels == 13) & (y < .20) & (lateral < .12), r//2|1)
    transfer("hands", ["clothes_top"], np.isin(labels, [3,14,15]) & (y > .38) & (lateral > .21), r)
    transfer("arms", ["clothes_top","clothes_bottom"], np.isin(labels,[14,15]) & (lateral > .19), r)
    transfer("footwear", ["legs","legwear"], np.isin(labels,[18,19]) & (y > .72), r)
    transfer("clothes_bottom", ["legs","legwear","clothes_top"], np.isin(labels,[9,12]) & (y > .32), r)
    transfer("clothes_top", ["clothes_bottom","neck"], np.isin(labels,[5,7]) & (y < .55), r)
    # A continuous coat can cross a high contrast belt. Use the learned
    # jacket hem to correct the coarse waist estimate on trouser outfits.
    coat = (labels==7) & (lateral<.18)
    pants = (labels==9) & (y>.4)
    if (coat.sum()>.035*fg.sum() and pants.sum()>.07*fg.sum()
            and pants.sum()>3*(labels==12).sum() and "clothes_bottom" in out):
        waist = int(np.percentile(np.where(coat)[0],97))
        delta = out["clothes_bottom"] & (np.arange(h)[:,None]<waist)
        if "clothes_top" in out and delta.sum()<.9*out["clothes_bottom"].sum():
            out["clothes_bottom"][delta]=False
            out["clothes_top"][delta]=True
            changes["coat_hem"]=int(delta.sum())
    garment = "unknown"
    if pants.sum()>.07*fg.sum() and pants.sum()>3*(labels==12).sum():
        garment = "trousers"
    elif (labels==12).sum()>.025*fg.sum():
        garment = "skirt"
    from .full_body import refine_hem
    changes.update(refine_hem(out,image,garment))
    return out, {"backend":"schp-lip-20-int8", "changed":changes, "garment":garment,
                 "views": views, "_raster": (labels, conf),
                 "confident_pixels":int(np.count_nonzero(labels))}


def generate(rgb, known, hole, base):
    import cv2
    net = model("lama")
    if net is None or hole.sum() < 16:
        return None
    # Square crop with an edge-extended underpainting outside the layer.
    ys, xs = np.where(known | hole)
    n = max(int(np.ptp(xs)), int(np.ptp(ys))) + 17
    x = (int(xs.min()) + int(xs.max()) - n)//2
    y = (int(ys.min()) + int(ys.max()) - n)//2
    region = np.s_[max(y,0):min(y+n,hole.shape[0]),max(x,0):min(x+n,hole.shape[1])]
    crop = base[region].copy()
    # The square may extend beyond the prepared inpainting context.
    visible_y,visible_x=np.nonzero((known | hole)[region])
    t,b,l,r=visible_y.min(),visible_y.max()+1,visible_x.min(),visible_x.max()+1
    crop=cv2.copyMakeBorder(crop[t:b,l:r],int(t),int(len(crop)-b),int(l),
                            int(crop.shape[1]-r),cv2.BORDER_REPLICATE)
    k = known[region]
    crop[k] = rgb[region][k]
    m = hole[region].astype('uint8')
    top, left = max(0,-y), max(0,-x)
    padding = (top,n-top-len(m),left,n-left-m.shape[1])
    frame = cv2.copyMakeBorder(crop,*padding,cv2.BORDER_REPLICATE)
    mask = cv2.copyMakeBorder(m,*padding,cv2.BORDER_CONSTANT)
    # Preserve thin occlusions when a large layer is reduced to model size.
    # Nearest-neighbour can sample entirely between one-pixel-wide holes.
    if n > 512:
        mask = (cv2.resize(mask.astype('float32'), (512, 512),
                           interpolation=cv2.INTER_AREA) > 0).astype('uint8')
    else:
        mask = cv2.resize(mask,(512,512),interpolation=cv2.INTER_NEAREST)
    if not mask.any():
        return None
    data = cv2.resize(frame,(512,512)).astype('float32') / 255
    # Mask *after* resampling. Bilinear sampling of a zeroed crop mixes
    # black into valid context beside the nearest-neighbour mask, causing
    # LaMa to extend dark halos across the hair, jaw and collar.
    data[mask > 0] = 0
    out = net.run(None, {"image":data.transpose(2,0,1)[None], "mask":mask[None,None].astype('float32')})[0]
    if not np.isfinite(out).all():
        raise ValueError("LaMa emitted non-finite colors")
    pred = cv2.resize(out[0].transpose(1,2,0),(n,n))[top:top+len(m),left:left+m.shape[1]]
    # Feather only on the inside of the occlusion to avoid seams.
    blend = np.clip(cv2.distanceTransform(m,cv2.DIST_L2,5)/4,0,1)[...,None]
    blended = np.clip(pred*blend + base[region]*(1-blend),0,255).astype('uint8')
    result = base.copy()
    result[region][m>0] = blended[m>0]
    return result


def refine_head(parts, rgb, fg, anchors):
    """Recover a missed hair mass and isolate ink strokes around tracked eyes."""
    if anchors is None or anchors.source != "yunet":
        return parts
    import cv2
    x0,y0,x1,y1 = anchors.box
    w,h = x1-x0, y1-y0
    if min(w,h)<45:
        return parts
    y,x = np.ogrid[:fg.shape[0],:fg.shape[1]]
    cx = (x0+x1)/2
    eye = anchors.eye_mid[1]
    head = fg & (abs(x-cx)<w*1.18) & (y<y1)
    old = parts.get("hair_back",False) | parts.get("hair_front",False)
    if np.count_nonzero(old & head)<.68*w*h or "hair_back" not in parts:
        contour = ((x-cx)/(.52*w))**2 + ((y-(y0+.49*h))/(.55*h))**2
        hair = head & ((contour>1) | (y < y0+.11*h))
        hair &= (y<eye+.21*h) | (np.abs(x-cx)>.49*w)
        # Keep the front fringe separate from the side and rear locks.
        front = hair & (y < eye-.14*h) & (abs(x-cx)<.6*w)
        back = hair & ~front
        if min(front.sum(),back.sum()) > .04*w*h:
            for key in list(parts):
                parts[key] &= ~hair
            parts["hair_front"]=front
            parts["hair_back"]=back
            parts["face"] = head & (contour<1) & ~hair
    # Limit oversized eye regions to the neighborhood of the detected
    # landmark. Keep the surrounding complexion on the face base.
    for key in ("eyes_left","eyes_right"):
        if key in parts and parts[key].sum()>.055*w*h:
            cols = np.where(parts[key])[1]
            ex,ey = min((anchors.left_eye,anchors.right_eye),key=lambda pt:abs(pt[0]-np.median(cols)))
            window = (abs(x-ex)<w*.192) & (y>ey-h*.057) & (y<ey+h*.11)
            if (window & parts[key]).sum()>.005*w*h:
                parts[key] &= window
    gray = cv2.cvtColor(rgb[...,:3],cv2.COLOR_RGB2GRAY)
    brows = np.zeros_like(fg)
    for ex,ey in [anchors.left_eye,anchors.right_eye]:
        zone = (abs(x-ex)<w*.18) & (y>ey-h*.19) & (y<ey-h*.048) & fg
        if zone.sum()<25:
            continue
        cutoff = np.percentile(gray[zone],65)-24
        dark = zone & (gray < cutoff)
        count,labels,stats,centers = cv2.connectedComponentsWithStats(dark.astype('uint8'))
        candidates = [i for i in range(1,count) if stats[i,2]>.08*w and
                      stats[i,2]>1.6*stats[i,3] and stats[i,4]>=6]
        if candidates:
            idx = min(candidates,key=lambda i:abs(centers[i,1]-ey+.108*h)+abs(centers[i,0]-ex)*.4)
            brows |= labels==idx
    if brows.any():
        for key in ("eyes_left","eyes_right","hair_front","hair_back"):
            if key in parts:
                parts[key] &= ~brows
        parts["eyebrows"]=parts.get("eyebrows",False) | brows
    return {key:mask for key,mask in parts.items() if mask.any()}

def refine_neck(parts, image, fg, anchors, report, evidence=None):
    """Trace a two-sided chin stroke, then grow the neck from under the jaw.

    SCHP/LIP has no separate neck class and often leaves a scarf or a shadow
    entirely unlabelled. Retain the previous masks for ambiguous profiles.
    """
    import cv2
    if anchors is None or anchors.source != 'yunet' or not all(k in parts for k in
            ('face','mouth','neck','clothes_top')) or not parts['mouth'].any():
        return parts
    ys,xs = np.where(parts['mouth'])
    d = float(anchors.eye_distance)
    cx, my = round((xs.min()+xs.max())/2), int(ys.max())
    if (d < 23 or abs(cx-anchors.eye_mid[0]) > .22*d or np.ptp(xs)>d
            or abs(anchors.left_eye[1]-anchors.right_eye[1]) > .25*d
            or abs(my-anchors.mouth_mid[1]) > .34*d):
        return parts
    h,w = fg.shape
    side = round(2.4*d)
    if cx<side//2 or cx>=w-side//2 or my+1.55*d>=h:
        return parts
    y0, x0 = max(0,my-round(.48*d)), max(0,cx-side)
    region = np.s_[y0:min(h,my+round(3*d)), x0:min(w,cx+side+1)]
    rgb = np.ascontiguousarray(image[region][...,:3])
    active = fg[region].astype(bool)
    light = cv2.cvtColor(rgb,cv2.COLOR_RGB2GRAY).astype('float32')
    sy,sx = np.indices(light.shape)
    step = max(2,round(.038*d))
    above, below = np.roll(light,step,axis=0), np.roll(light,-step,axis=0)
    stroke = np.maximum(0,.63*above+.37*below-light) * active
    # Search both strokes together. A strong feature on just one side is not a chin.
    dx = np.arange(-round(.40*d),round(.40*d)+1)
    centers = np.arange(my-y0+round(.25*d),my-y0+round(1.04*d))
    scores = cv2.GaussianBlur(np.minimum(stroke,92.),(3,3),.72)
    options = []
    for shift in range(-round(.11*d),round(.11*d)+1):
        cols = cx-x0+shift+dx
        for slope in np.arange(.25,1.16,.05):
            rows = np.rint(centers[:,None]-slope*np.abs(dx)).astype(int)
            values = scores[rows,cols]
            quality = np.minimum(values[:,dx<0].mean(1),values[:,dx>0].mean(1))
            rank = .52*quality+.48*values.mean(1)-.5*abs(shift)
            best = int(rank.argmax())
            options.append((rank[best],int(centers[best]),slope,cx-x0+shift))
    score, chin, slope, mid = max(options)
    line = np.rint(chin-slope*np.abs(np.arange(light.shape[1])-mid)).astype(int)
    offsets = np.arange(-step,step+1)[:,None]
    rows = np.clip(line+offsets,0,light.shape[0]-1)
    support = stroke[rows,np.arange(light.shape[1])]
    line += offsets[(support-5*abs(offsets)).argmax(0),0]
    traced = (support.max(0)[dx+mid] > 19)
    if score < 12 or traced.mean() < .60:
        return parts
    # Estimate the neck sides from actual vertical contrast on both sides.
    strokes = (.5*(np.roll(light,step,axis=1)+np.roll(light,-step,axis=1))-light)
    top = chin-round(.11*d)
    bottom = chin+round(.19*d)
    edge = np.maximum(0,strokes[top:bottom]).mean(0)
    limits = []
    for sign in (-1,1):
        cols = mid+sign*np.arange(round(.24*d),round(.94*d))
        limits.append(int(cols[edge[cols].argmax()]))
    left,right = limits
    if (min(edge[left],edge[right])<10 or
            abs((left+right)/2-mid)>.20*d or right-left<.52*d):
        return parts
    half = (right-left)/2
    if half>.57*d:
        # Wide jaws and beards can be round under the mouth, then steep
        # near the ears. Follow the ink separately from centre to each side.
        for sign in (-1,1):
            last = chin
            for x in range(mid, mid+sign*round(1.08*d), sign):
                ratio = abs(x-mid) / half
                if ratio>1.18 and abs(x-mid)>.77*d:
                    break
                ys = np.arange(max(1,last-3),min(last+2,len(light)-1))
                guide = chin-slope*abs(x-mid)
                if ratio > .40:
                    guide = min(guide, chin-.72*(abs(x-mid)-.1*d))
                ink = .42*stroke[ys,x] - .48*light[ys,x]
                rank = ink-6*abs(ys-last+.6)-1.5*abs(ys-guide)
                last = int(ys[rank.argmax()])
                line[x] = last
    # Validate the colour transition relative to this character, including
    # dark complexions and bright backlighting. Do not hard-code skin hues.
    below_jaw = (sy > line) & active
    band = (sx>=left)&(sx<=right)
    inner = below_jaw & band & (abs(sx-mid)<.53*half) & (sy>=chin+step) & (sy<=chin+.12*d)
    if inner.sum()<12:
        return parts
    lab = cv2.cvtColor(rgb,cv2.COLOR_RGB2LAB).astype('float32')
    sample = np.median(lab[inner],axis=0)
    dist = lab-sample
    chroma = np.linalg.norm(dist[...,1:],axis=-1)
    observed = (chroma < max(9,min(18,np.percentile(chroma[inner],90)+6))) & (abs(dist[...,0])<68)
    neck_area = band & below_jaw & (sy<chin+1.27*d)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(2*step+1,)*2)
    candidates = cv2.morphologyEx((neck_area & observed).astype('uint8'),cv2.MORPH_CLOSE,kernel)
    _, labels = cv2.connectedComponents(candidates)
    seeds = labels[inner]
    if not np.any(seeds>0):
        return parts
    selected = int(np.bincount(seeds[seeds>0]).argmax())
    neck = (labels==selected) & neck_area
    # Stop a column at the first continuous break in the observed neck.
    # A lace collar may match the skin under warm light. Stop at a
    # continuous edge that changes the local colour distribution.
    spread = np.maximum(stroke,cv2.dilate(stroke, np.ones((1,3),'uint8')))
    cut = (spread>33) & (sy>chin+.095*d) & (sy>line+step*2)
    neck &= np.cumsum(cut,axis=0)==0
    gaps = np.cumsum(neck_area & ~neck & (sy>chin+step),axis=0)
    neck &= gaps<step+1
    depth = np.max(np.where(neck,sy,0),axis=0)
    depth = cv2.medianBlur(depth.astype('float32')[None,:],5)[0]
    depth = np.maximum(depth,np.minimum(chin+step,line+.16*d))
    neck = neck_area & (sy<=depth)
    if neck.sum()<.095*d*d or (neck & observed).sum() < .56*neck.sum():
        return parts
    out = {k:m.copy() for k,m in parts.items()}
    previous = out['neck'][region].copy()
    out['neck'][region][:] = False
    out['clothes_top'][region] |= previous
    face = (sy<=line) & (sy>=my-y0+1) & active & (((abs(sx-mid)<half) | parts["face"][region]))
    for mask in out.values():
        mask[region][face | neck] = False
    out['face'][region] |= face
    out['neck'][region] |= neck
    extras = out['face'][region] & below_jaw & (sy>my-y0)
    out['face'][region][extras] = False
    hair = out.get('hair_back',out['clothes_top'])[region]
    # Thin or absent side hair leaves room for a high jacket or fur collar.
    coat = below_jaw & (sy>=my-y0+.14*d) & ~neck
    cloth = out['clothes_top'][region]
    overlap = cv2.dilate(cloth.astype('uint8'),np.ones((step*4+1,)*2,'uint8'))>0
    overlap |= (sx>=left-2)&(sx<=right+2)&(sy>chin)
    hair |= extras & ~overlap
    cloth |= extras & overlap
    # A wide shoulder line below short hair is often a coat or scarf.
    if half>.65*d:
        move = hair & coat & (sy>chin-.51*d) & (abs(sx-mid)>half)
        cloth |= move
        hair[move] = False
    report['jaw']={'scale':d,'chin':[int(mid+x0),int(chin+y0)],'width':right-left,
        'edge_samples':int(len(traced)), 'traced':int(traced.sum()),
        'skin_pixels':int(np.count_nonzero(neck&observed)),
        'neck_pixels':int(neck.sum()), 'extent':[int(left+x0),int(right+x0),int(depth.max()+y0)]}
    if evidence is not None:
        covered = np.zeros_like(fg,dtype=bool)
        covered[region] = neck & observed
        evidence['neck'] = covered
    return out


def split_neckwear(parts, image, report):
    """Look for a small closed radial contour on the chest, with a textured core."""
    import cv2
    jaw = report.get('jaw')
    if not jaw or 'clothes_top' not in parts or 'brooch' in parts:
        return
    cx,cy = jaw['chin']
    d = float(jaw['scale'])
    h,w = parts['clothes_top'].shape
    bottom = jaw['extent'][-1]
    rx = round(.67*d)
    region = np.s_[cy:min(h,cy+round(1.8*d)), max(0,cx-rx):min(w,cx+rx+1)]
    cloth = parts['clothes_top'][region]
    chip = image[region][...,:3]
    mid = cx-region[1].start
    gray = cv2.cvtColor(chip,cv2.COLOR_RGB2GRAY).astype('float32')
    edge = cv2.Canny(chip,56,130)
    lab = cv2.cvtColor(chip,cv2.COLOR_RGB2LAB).astype('float32')
    yy,xx = np.indices(gray.shape)
    # Search an ellipse family; the radial support must surround the whole
    # object. This discards edges of the lapel and flat printed buttons.
    ang = np.arange(48)*np.pi/24
    choices = []
    start,stop = max(1,bottom-cy+round(.10*d)),min(len(gray),round(1.18*d))
    if start>=stop or mid<.49*d or chip.shape[1]-mid<.49*d:
        return
    step=max(1,int(np.ceil(d/70)))
    for ar in (1.,1.3,1.6):
        vs,us,rs = np.mgrid[start:stop:step,
                             mid-round(.09*d):mid+round(.09*d)+1:step,
                             max(4,round(.14*d)):round(.31*d):step]
        us,vs,rs = (a.reshape(-1,1) for a in (us,vs,rs))
        if not len(us):
            continue
        valid = (vs-rs*ar>0)&(vs+rs*ar<len(gray)-1)
        vs,us,rs = (a[valid][:,None] for a in (vs,us,rs))
        if not len(us):
            continue
        uv = np.rint(us+rs*np.cos(ang)).astype('int32')
        vv = np.rint(vs+ar*rs*np.sin(ang)).astype('int32')
        rim = cv2.dilate(edge,np.ones((3,3),'uint8'))[vv,uv]>0
        inner = gray[np.rint(vs+ar*(rs-step*2)*np.sin(ang)).astype(int),
                     np.rint(us+(rs-step*2)*np.cos(ang)).astype(int)]
        center = gray[vs,us]
        lum = gray[vv,uv]
        contrast = np.maximum(0,center-lum)
        score = .48*rim.mean(1)+.32*rim.reshape(-1,6,8).mean(2).min(1)
        score += .20*np.minimum(contrast/80.,1.).mean(1)
        score += .48*np.minimum((inner-lum).clip(0)/70.,1.).mean(1)
        score -= .09*np.abs(us[:,0]-mid)/(.11*d)
        corelab=lab[np.rint(vs+ar*.45*rs*np.sin(ang)).astype(int),
                    np.rint(us+.45*rs*np.cos(ang)).astype(int),1:].mean(1)
        delta=np.linalg.norm(corelab-lab[vv,uv,1:].mean(1),axis=1)
        score += .15*np.clip(delta/24,0,1.) + .32*(rs[:,0]/d-.15)/.16
        score -= .32*np.abs(vs[:,0]-(bottom-cy+.34*d))/d
        for idx in np.argsort(-score)[:8]:
            choices.append((score[idx],int(us[idx,0]),int(vs[idx,0]),int(rs[idx,0]),ar))
    for score,ax,ay,r,ar in sorted(choices,reverse=True):
        dist = np.hypot(xx-ax,(yy-ay)/ar)/r
        inside = dist<=1.
        outer = (dist>1.12)&(dist<1.4)
        observed = float(cloth[inside].mean())
        if not outer.any():
            continue
        chroma = np.linalg.norm(lab[inside,1:].mean(0)-lab[outer,1:].mean(0))
        detail = (edge[dist<.84]>0).mean()
        if score < 1.1 or observed < .93 or chroma<8 or detail<.25:
            continue
        visible = inside & cloth
        parts['brooch'] = np.zeros_like(parts['clothes_top'])
        parts['brooch'][region] = visible
        cloth[visible] = False
        report['brooch'] = {'center':[ax+region[1].start,cy+ay], 'radii':[r,round(r*ar)],
            'edge_fraction':round(float((edge[abs(dist-1)<.12]>0).mean()),4),
            'inside_chroma_difference':round(float(chroma),3)}
        break


def refine_landmarks(parts, image, fg, anchors, report):
    """Resolve ownership near a confirmed frontal face, in source coordinates."""
    import cv2
    if anchors is None or anchors.source != "yunet" or "face" not in parts:
        return parts
    x0, y0, x1, y1 = anchors.box
    d = float(anchors.eye_distance)
    if d < 24 or abs(anchors.right_eye[1]-anchors.left_eye[1]) > .25*d:
        return parts
    h, w = fg.shape
    y, x = np.ogrid[:h, :w]
    cx, ey = anchors.eye_mid
    # Undo assignments to garment/limb classes inside the head, before
    # generating collar, sleeves and any other geometric sublayers.
    head = fg & (y < y1 - .15*d) & (abs(x-cx) < 1.36*d)
    out = {k: m.copy() for k, m in parts.items()}
    for key in ('arms','hands','clothes_top','clothes_bottom','neck'):
        if key in out:
            invalid = out[key] & head
            face = invalid & (y > ey-.46*d) & (abs(x-cx)<1.02*d)
            out[key][invalid] = False
            out['face'] |= face
            hair = 'hair_front' if 'hair_front' in out else 'hair_back'
            if hair in out:
                out[hair] |= invalid & ~face
            else:
                out['face'] |= invalid
    rgb = image[...,:3]
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    report['landmark_box'] = list(map(int,anchors.box))
    report['features'] = {}
    for side, (ax, ay) in zip(('left','right'),(anchors.right_eye,anchors.left_eye)):
        roi = np.s_[max(0,round(ay-.58*d)):min(h,round(ay+.40*d)),
                    max(0,round(ax-.61*d)):min(w,round(ax+.61*d))]
        patch = rgb[roi].astype('float32')
        lum = gray[roi].astype('float32')
        if min(lum.shape)<14:
            continue
        v,u = np.indices(lum.shape)
        v = (v+roi[0].start-ay)/d
        u = (u+roi[1].start-ax)/d
        valid = fg[roi] & (np.abs(u)<.52) & (np.abs(v)<.25)
        # Hue-agnostic iris seeding: detect any chromatic (blue, green, violet,
        # amber, brown, red, gold) or dark-iris island bounded by lighter sclera,
        # instead of cold-only (B/G > R) channels.
        r, g, b = patch.transpose(2, 0, 1)
        max_c = np.maximum(np.maximum(r, g), b)
        min_c = np.minimum(np.minimum(r, g), b)
        chroma = max_c - min_c
        # Compare against local skin/sclera brightness so warm amber/brown eyes stand out
        seeds = valid & (lum > 22) & (lum < 218) & (np.abs(u) < 0.39) & (
            (chroma > 16) | (lum < 120)
        )
        k = max(1,round(d*.036))
        joined = cv2.morphologyEx(seeds.astype('uint8'), cv2.MORPH_CLOSE,
                                  cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(k*2+1,)*2))
        count,ids,stats,centers=cv2.connectedComponentsWithStats(joined)
        candidates=[]
        for i in range(1,count):
            l,t,bw,bh,area=stats[i]
            ix,iy=centers[i]
            dist=np.hypot(u[round(iy),round(ix)],v[round(iy),round(ix)])
            if (.10*d <= bw <= .52*d and .07*d <= bh <= .49*d
                    and dist<.33 and .38<bw/bh<2.55 and area>.006*d*d):
                candidates.append((area/(1+dist*4),i))
        if not candidates:
            continue
        idx=max(candidates)[1]
        l,t,bw,bh,_=map(int,stats[idx])
        ix=l+(bw-1)*.5
        iy=t+(bh-1)*.5
        Y,X=np.indices(lum.shape)
        dx=X-ix
        dy=Y-iy
        rx,ry=max(3,.52*bw),max(3,.54*bh)
        core=((dx/rx)**2+(dy/ry)**2 <= 1.04) | (ids==idx)
        # Require a light sclera on at least one side for an open eye.
        opening=(dx/(rx+.185*d))**2+(dy/(ry+.01*d))**2 <= 1
        white=opening & ~core & (lum>155) & (r-b<28)
        if white.sum()<.005*d*d:
            continue
        lid_area=(abs(dx)<rx+.22*d) & (dy<=-.48*ry) & (dy>=-ry-.11*d)
        stroke=lid_area & (lum < min(143,float(np.percentile(lum[opening],68))-20)) & ~core
        count,labels,stats,_=cv2.connectedComponentsWithStats(stroke.astype('uint8'))
        lash=np.zeros_like(opening)
        for i in range(1,count):
            if stats[i,2]>=.10*d and stats[i,4]>=d*.07:
                lash |= labels==i
        # Keep the sclera contiguous around occluding irises. The hidden
        # underpainting is generated later, never copied from the iris.
        outline=opening & (white | core | ((lum<110)&(dy>0)))
        outline=cv2.morphologyEx(outline.astype('uint8'),cv2.MORPH_CLOSE,
                                 np.ones((3,3),'uint8')).astype(bool)
        iris=core & valid
        sclera=outline & ~iris & ~lash & fg[roi]
        if min(sclera.sum(),iris.sum())<9:
            continue
        # Eyebrows are thin connected arcs above the lash. Reject full
        # hair strokes and old eyebrow pixels intersecting the eyelid.
        zone=(abs(dx)<.36*d) & (dy<-ry-.105*d) & (dy>-ry-.49*d) & fg[roi]
        brow=np.zeros_like(zone)
        if zone.any():
            ink = zone & (lum<np.percentile(lum[zone],72)-25)
            n,labels,stats,centers=cv2.connectedComponentsWithStats(ink.astype('uint8'))
            choices=[(stats[i,2]/(1+abs(centers[i,0]-ix)/d),i) for i in range(1,n)
                     if stats[i,2]>.11*d and stats[i,2]>1.55*stats[i,3] and stats[i,4]>=4]
            if choices:
                candidate=labels==max(choices)[1]
                # Reject vertical hair crossing the brow. Follow the best
                # supported horizontal ridge in the candidate.
                hist=candidate.sum(1)
                center=int(np.argmax(np.convolve(hist, [1,2,1],mode='same')))
                brow=candidate & (abs(Y-center)<=max(2,round(.057*d)))
            elif 'eyebrows' in out:
                brow=out['eyebrows'][roi] & zone & (lum<np.percentile(lum[zone],72)-14)
        if not brow.any() and 'eyebrows' in out:
            brow=out['eyebrows'][roi] & zone
        # Keep the lower lash line with the moving eye instead of baking
        # isolated dark ink from the socket into the face underneath.
        boundary = cv2.dilate((iris|sclera).astype("uint8"),
                              np.ones((5,5),"uint8")).astype(bool)
        lower = boundary & (dy>ry*.12) & (dy<ry+.09*d) & valid & ~iris & ~lash
        if lower.any():
            near = cv2.dilate(boundary.astype("uint8"),np.ones((7,7),"uint8")).astype(bool)
            threshold = np.percentile(lum[near&valid],80)-29
            edge = lower & (lum < threshold)
            if edge.sum() >= max(5,.08*d) and edge.sum() < .075*d*d:
                sclera &= ~edge
            else:
                edge = np.zeros_like(lash)
        else:
            edge = np.zeros_like(lash)
        eye_key='eyes_'+side
        if eye_key in out:
            old=out.pop(eye_key)
            out['face'] |= old & head
        if 'eyebrows' in out:
            old=out['eyebrows'][roi]
            out['face'][roi] |= old
            old[abs(u)<.49]=False
        masks={'irides_'+side:iris, 'eyewhite_'+side:sclera,
               'eyelash_upper_'+side[0].upper():lash & fg[roi],
               'eyelash_lower_'+side[0].upper():edge & fg[roi], 'eyebrows':brow}
        owner=iris|sclera|lash|edge|brow
        for m in out.values():
            m[roi][owner]=False
        for key,mask in masks.items():
            if mask.any():
                if key not in out:
                    out[key]=np.zeros_like(fg)
                out[key][roi] |= mask
        report['features'][side]={'iris_seed_pixels':int((seeds & iris).sum()),
            'iris_center':[float(ix+roi[1].start),float(iy+roi[0].start)],
            'sclera_pixels':int(sclera.sum()),'upper_lash_pixels':int(lash.sum())}
    # Search for the lip line around the mouth landmarks. A high contrast
    # horizontal line is stronger evidence than isolated strokes on the chin.
    mx,my=anchors.mouth_mid
    search=fg & (abs(x-mx)<.56*d)&(abs(y-my)<.25*d)
    if search.any():
        threshold=np.percentile(gray[search],72)-25
        ink=search & (gray<threshold)
        connected=cv2.morphologyEx(ink.astype('uint8'),cv2.MORPH_CLOSE,
                                   np.ones((1,max(3,round(d*.08)|1)),'uint8'))
        n,labs,stats,centers=cv2.connectedComponentsWithStats(connected)
        candidates=[(stats[i,2]/(1+abs(centers[i,1]-my)/d),i) for i in range(1,n)
                    if .29*d < stats[i,2] < 1.1*d and stats[i,2]>2.45*stats[i,3]
                    and abs(centers[i,0]-mx)<.2*d]
        if candidates:
            m=(labs==max(candidates)[1]) & ink
            for key in ('mouth','nose'):
                if key in out and (key=='mouth' or np.any(out[key]&m)):
                    out['face'] |= out.pop(key)
            for mask in out.values():
                mask[m]=False
            out['mouth']=m
            if 'nose' not in out:
                nx,ny=anchors.nose
                zone=(abs(x-nx)<.14*d)&(abs(y-ny)<.12*d)&fg&~m
                if zone.any():
                    nasal=zone & (gray<np.percentile(gray[zone],80)-18)
                    if 2<=nasal.sum()<.025*d*d:
                        out['nose']=nasal
                        out['face'] &= ~nasal
            report['lip_line_pixels']=int(m.sum())
    return {k:m for k,m in out.items() if m.any()}
