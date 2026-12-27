"""Rasterize evaluated workbench ArtMeshes for reproducible inspection.

Usage: python -m scripts.render_pose MODEL_DIRECTORY frames.json OUTPUT_DIRECTORY
The vertex stream is produced by web/scripts/pose-geometry.mjs, not a second
implementation of parameter interpolation.
"""
import json
from pathlib import Path
import sys

import cv2
from numba import njit
import numpy as np
from PIL import Image


@njit(cache=True)
def draw(out, xy, uv, idx, tex, opacity, scale, dx, dy, stamp, layer):
    h, w = out.shape[:2]
    th, tw = tex.shape[:2]
    for off in range(0,len(idx),3):
        a,b,c=idx[off]*2,idx[off+1]*2,idx[off+2]*2
        x1,y1=xy[a]*scale+dx,xy[a+1]*scale+dy
        x2,y2=xy[b]*scale+dx,xy[b+1]*scale+dy
        x3,y3=xy[c]*scale+dx,xy[c+1]*scale+dy
        D=(x2-x1)*(y3-y1)-(x3-x1)*(y2-y1)
        if abs(D)<1e-10:
            continue
        for j in range(max(0,int(min(y1,y2,y3))),min(h,int(max(y1,y2,y3))+1)):
            y=j+.5-y1
            for i in range(max(0,int(min(x1,x2,x3))),min(w,int(max(x1,x2,x3))+1)):
                if stamp[j,i]==layer:
                    continue
                x=i+.5-x1
                r=(x*(y3-y1)-y*(x3-x1))/D
                s=(y*(x2-x1)-x*(y2-y1))/D
                if r<-.000001 or s<-.000001 or r+s>1.000001:
                    continue
                t=1-s-r
                u=(uv[a]*t+uv[b]*r+uv[c]*s)*tw-.5
                v=(uv[a+1]*t+uv[b+1]*r+uv[c+1]*s)*th-.5
                u=max(0.,min(u,tw-1.0001))
                v=max(0.,min(v,th-1.0001))
                X,Y=int(u),int(v)
                U,V=u-X,v-Y
                stamp[j,i]=layer
                for k in (3,0,1,2):
                    f=((1.-U)*(1.-V)*tex[Y,X,k]+U*(1.-V)*tex[Y,X+1,k]+
                        (1.-U)*V*tex[Y+1,X,k]+U*V*tex[Y+1,X+1,k])
                    if k==3:
                        alpha=f*opacity/255.
                        bg=out[j,i,3]*(1.-alpha)/255.
                        if alpha<=.00001:
                            break
                        out[j,i,3]=(alpha+bg)*255.
                    else:
                        out[j,i,k]=(alpha*f+bg*out[j,i,k])/max(1e-7,alpha+bg)


def render(folder, frames_path, output):
    folder,output=Path(folder),Path(output)
    output.mkdir(parents=True,exist_ok=True)
    doc=json.loads(next(folder.glob('*.bindings.json')).read_text('utf8'))
    frames=json.loads(Path(frames_path).read_text('utf8'))
    model=json.loads(next(folder.glob('*.model3.json')).read_text('utf8'))
    tex=[np.array(Image.open(folder/f).convert('RGBA')) for f in model["FileReferences"]["Textures"]]
    layers=sorted(doc['meshes'],key=lambda m:m['drawOrder'])
    arrays={m['id']:(np.array(m['uvs']),np.array(m['indices'],np.int64)) for m in layers}
    w,h=int(doc['canvas']['width']),int(doc['canvas']['height'])
    # One fixed camera for a whole dance clip. Keep neutral and diagnostic
    # views on the native canvas so their pixels remain comparable.
    x0,y0,x1,y1=0.,0.,float(w),float(h)
    for name,data in frames.items():
        if not name.startswith('dance@'):
            continue
        for opacity,vertices in data.values():
            if opacity<=.001 or not vertices:
                continue
            x0=min(x0,min(vertices[::2]))
            y0=min(y0,min(vertices[1::2]))
            x1=max(x1,max(vertices[::2]))
            y1=max(y1,max(vertices[1::2]))
    pad=max(12,round(.024*h))
    report=[]
    for name,data in frames.items():
        scale=1. if name=='rest' or name.startswith('Param') or name.startswith('corner') else .5
        H,W=int(scale*h),int(scale*w)
        dx,dy=0.,0.
        if name.startswith('dance@'):
            dx,dy=round((-x0+pad)*scale),round((-y0+pad)*scale)
            W,H=round((x1-x0+2*pad)*scale),round((y1-y0+2*pad)*scale)
            W+=W%2
            H+=H%2
        out=np.zeros((H,W,4),np.float32)
        stamp=np.zeros((H,W),np.int32)
        for no,m in enumerate(layers,1):
            opacity,positions=data[m["id"]]
            if opacity<.0001:
                continue
            uv,idx=arrays[m['id']]
            draw(out,np.asarray(positions),uv,idx,tex[m['texture']],opacity,scale,dx,dy,stamp,no)
        image=Image.fromarray(np.round(np.clip(out,0,255)).astype(np.uint8))
        label=name.replace("=","_").replace(",","_")
        image.save(output/(label+'.png'),compress_level=2)
        alpha=out[...,3]
        count,labels,stats,_=cv2.connectedComponentsWithStats((alpha<16).astype('uint8'))
        # Enclosed holes may include intentional negative spaces. Preserve
        # their actual boxes rather than assuming they are all defects.
        boxes=[list(map(int,s)) for s in stats[1:] if s[4]>=5 and s[0]>0 and s[1]>0 and s[0]+s[2]<W and s[1]+s[3]<H]
        report.append(dict(name=name,scale=scale,canvas=[W,H],offset=[dx,dy],opaque=int((alpha>=16).sum()),
                           enclosed=sorted(boxes,key=lambda b:-b[4])[:25]))
    (output/'silhouettes.json').write_text(json.dumps(report,indent=2),'utf8')


if __name__=="__main__":
    render(*sys.argv[1:])
