from pathlib import Path
import sys, json
import numpy as np
O=Path(__file__).resolve().parent
R=O.parent.parent/'studio-main'
sys.path.insert(0,str(R))
from scripts import studio_segment_52 as s
from core.segment_engine import part_split as ps
from PIL import Image
print('code',s.__file__, ps.__file__,flush=True)
assert Path(s.__file__).resolve().is_relative_to(R)
image=O.parent.parent/'validation-013/licensed-art/Lucy.png'
img,_=s._ensure_transparent_foreground(Image.open(image))
scale=1024/max(img.size)
img=img.resize(tuple(round(v*scale) for v in img.size), Image.Resampling.LANCZOS)
a=np.asarray(img.convert("RGBA"))
raw,parsing=s.refine(a,s.SelfSplitSegmenter().segment(img),'professional')
print('parsing',parsing,flush=True)
assert parsing['device']=='cpu'
raw=s._ensure_hair_front_split(raw)
raw,_=s.sanitize_eye_midline(raw)
raw,_=s.sanitize_mouth_bounds(raw)
parts,_=s.extract_standard_sublayers(raw,a)
for k in ('face_shadow','neck_shadow'):
 parts.pop(k,None)
np.savez_compressed(O/'raw-lucy.npz',rgba=a,**parts)
parts,_=ps.split_limb_parts(parts,img.size)
parts,_=ps.split_eye_parts(parts,a)
parts,_=ps.split_hair_parts(parts)
parts,_=ps.split_garment_details(parts,img.size,a)
np.savez_compressed(O/'split-lucy.npz',rgba=a,**parts)
for name,mask in parts.items():
 if name.startswith(('arm','hand','cuff')):
  y,x=np.where(mask);print(name,len(y),x.min(),x.max(),y.min(),y.max())
