def _slant_path(colors, expected, radius, side):
    # Trace an ink edge with a bounded horizontal step, anchored at
    # shoulder and wrist. Ignore alpha-only edges of the rough cutout.
    strength = np.linalg.norm(np.diff(colors.astype(np.float32), axis=1), axis=2)
    x = np.arange(strength.shape[1])
    distance = (x[None,:]-expected[:,None])/radius
    scores = np.minimum(1., strength/53.) - .55*distance**2 + side*.10*distance
    scores[np.abs(distance)>1.4] = -1e5
    prior = scores[0]
    back = np.zeros(scores.shape, dtype=np.int32)
    offsets = np.arange(-3,4)
    previous = np.clip(x[None,:]+offsets[:,None], 0, len(x)-1)
    cost = .055*(offsets[:,None]**2)
    for i in range(1,len(scores)):
        links=prior[previous]-cost
        best=links.argmax(0)
        back[i] = previous[best,x]
        prior = scores[i]+links[best,x]
    path=np.empty(len(scores),dtype=int)
    path[-1]=prior.argmax()
    for i in range(len(path)-1,0,-1):
        path[i-1]=back[i,path[i]]
    support = np.mean(strength[np.arange(len(path)),path] > 17)
    return path, support

def recover_diagonal(parts,rgba):
    import cv2
    if not {"clothes_top","face","tail"}<=parts.keys():
        return parts
    ty, tx=np.nonzero(parts['clothes_top'])
    fy, fx=np.nonzero(parts['face'])
    if min(tx.size, fx.size)<150 or parts['face'].dtype!=bool:
        return parts
    scale=int(np.ptp(fx))+1
    if scale<45 or not .5*scale<np.ptp(ty)<3*scale:
        return parts
    face_x=np.median(fx)
    skin=np.median(rgba[parts['face'],:3],axis=0)
    result=dict(parts)
    for side in ('L','R'):
        arm,hand='arm_'+side,'hand_'+side
        if not {arm,hand}<=parts.keys() or "arm_upper_"+side in parts or "arm_lower_"+side in parts:
            continue
        if parts[arm].dtype!=bool or parts[hand].dtype!=bool:
            continue
        count,ids,boxes,centers=cv2.connectedComponentsWithStats(parts[hand].astype(np.uint8))
        if count<5:
            continue
        for i in (np.argsort(-boxes[1:,4])+1):
            x,y,w,h,size=map(int,boxes[i])
            if size<max(80,.025*scale*scale):
                break
            cx,cy=centers[i]
            if not (.26*scale<=w<=.85*scale and 1.05<h/w<2.4 and size<.60*parts[hand].sum()):
                continue
            if not (1.3*scale<abs(cx-face_x)<2.6*scale and 1.6*scale<cy-ty.min()<3.9*scale):
                continue
            palm=ids==i
            if np.linalg.norm(np.median(rgba[palm,:3],0)-skin)>38:
                continue
            # Require the hand to be embedded in a conflicting garment
            # prediction and a trailing ribbon below the real fingertips.
            rim=cv2.dilate(palm.astype(np.uint8),np.ones((7,7),np.uint8))>0
            if (parts["tail"]&rim).sum()<.10*size or parts[arm][y+h:].sum()<.15*parts[arm].sum():
                continue
            sign=np.sign(cx-face_x)
            start=round(ty.min()+.33*scale)
            stop=min(len(rgba),round(y+.12*scale))
            if stop-start<1.3*scale:
                continue
            wrist=np.median(np.nonzero(palm[y:y+max(3,h//4)])[1])
            shoulder=face_x+sign*.49*scale
            x0=max(0,int(min(shoulder,wrist)-.82*scale))
            x1=min(rgba.shape[1],int(max(shoulder,wrist)+.82*scale))
            crop=rgba[start:stop,x0:x1,:3]
            t=np.linspace(0.,1.,len(crop))
            line=(1.-t)*shoulder+t*wrist-x0
            widths=np.interp(t,[0,.22,.55,.85,1],[.08,.34,.32,.31,.19])*scale
            left,ls=_slant_path(crop,line-widths,.26*scale,-1)
            right,rs=_slant_path(crop,line+widths,.26*scale,1)
            if min(ls,rs)<.55 or np.mean(right-left>.28*scale)<.76:
                continue
            candidates=parts[arm]|parts[hand]
            for key in ("hair_back","clothes_top","clothes_bottom","accessories","tail"):
                if key in parts:
                    candidates|=parts[key]
            # Extend into contiguous shaded fingers even where their darker
            # outlines were labelled as cloth. Require skin-like RGB.
            box=np.s_[y:min(y+h+4,len(rgba)), max(0,x-w//3):x+w+w//3]
            matched=np.linalg.norm(rgba[box][:,:,:3].astype(float)-skin,axis=2)<110
            _,labels=cv2.connectedComponents((matched&candidates[box]).astype(np.uint8))
            touches=np.unique(labels[palm[box]])
            palm[box]|=np.isin(labels,touches[touches!=0])
            palm=(cv2.dilate(palm.astype(np.uint8),np.ones((5,5),np.uint8))>0)&candidates
            sleeve=np.zeros_like(palm)
            xx=np.arange(x1-x0)
            sleeve[start:stop,x0:x1]=(xx>=left[:,None])&(xx<=right[:,None]+1)
            sleeve&=candidates&~palm
            if (sleeve&parts[arm]).sum()<.10*sleeve.sum() or not np.any(sleeve&rim):
                continue
            active=palm|sleeve
            trim=(parts[arm]|parts[hand])&~active
            for key in ("hair_back","clothes_top","clothes_bottom","accessories","tail"):
                if key in result:
                    result[key]=result[key]&~active
            result["accessories"]=result.get("accessories",False)|trim
            result[hand]=palm
            result[arm]=sleeve
            break
    return result
