import sys,os
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from segments import *

from PIL import Image
import numpy as np, json, cv2
from core.segment_engine import figure_fusion, figure_head
from core.segment_engine.figure_fusion import _learned,_bare_arms,_leg_pair
p=Path(r'../acceptance/work37/atlas02.png')
im=Image.open(p).convert('RGBA')
rgba=np.asarray(im); fg=rgba[...,3]>8
learned, parsing, anchors=_learned(im)
print("size",rgba.shape,"parsing",parsing)
print("learned", {k:int(v.sum()) for k,v in learned.items()})
a=figure_head.locate(rgba[...,:3],rgba[...,3]>128)
print("anchor",a)
head=figure_head.regions(a,rgba[...,:3],fg)
print("head", {k:int(v.sum()) for k,v in head.items()})
ys=np.flatnonzero(fg.any(1)); top,bottom=int(ys[0]),int(ys[-1]); cx,d,jaw=a["x"],a["d"],a["chin"]
lab=cv2.cvtColor(rgba[...,:3],cv2.COLOR_RGB2LAB)
pair=_leg_pair(fg,lab,parsing,cx,top,bottom)
print("pair",None if pair is None else [int(x.sum()) if hasattr(x,'sum') else x for x in pair])
if pair:
  legs,feet,start,shoe=pair
  zone=np.arange(round(jaw+.24*(start-jaw)),round(jaw+.68*(start-jaw)))
  core=(abs(np.arange(rgba.shape[1])[None,:]-cx)<.52*d)&fg
  colors=np.array([np.median(lab[j,core[j]],axis=0) if core[j].any() else [0]*3 for j in zone])
  radius=max(3,round(.12*d))
  delta=np.linalg.norm(colors[2*radius:]-colors[:-2*radius],axis=1)
  peak=int(delta.argmax()); plateau=np.flatnonzero((delta>.93*delta.max())&(abs(np.arange(len(delta))-peak)<=2*radius))
  waist=int(zone[radius+int(np.median(plateau) if plateau.size else peak)])
  free=fg & ~figure_fusion._mask(head,head,fg)
  print("start/waist/delta",start,waist,float(delta.max()),"free",int(free.sum()))
  link=_bare_arms(rgba[...,:3],lab,head,free,jaw,d,cx,waist,start)
  print("link",None if link is None else [int(x.sum()) for x in link])
