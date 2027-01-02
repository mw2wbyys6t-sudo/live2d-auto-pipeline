from pathlib import Path
import json,sys,time,hashlib
import numpy as np
O=Path(__file__).resolve().parent
R=O.parent.parent/'studio-main'
sys.path.insert(0,str(R))
from core.optional_runtime import activate
activate("diffusion")
import cv2,torch
cv2.setNumThreads(2);torch.set_num_threads(2);torch.set_num_interop_threads(1)
assert not torch.cuda.is_available()
from scripts import studio_segment_52 as s
from core.segment_engine import part_split as ps
from PIL import Image
print('code',s.__file__,ps.__file__,flush=True)
assert Path(s.__file__).resolve().is_relative_to(R)
inputs={'reference':O.parent/'reference-024-psd/embedded-preview-1024.png'}
for k in ['Nova','Kenney-female','Lucy']:
 inputs[k]=Path(json.loads((O.parent/'segmentation-pro-gpu'/k/'summary.json').read_text(encoding='utf8'))['input'])
if __name__=='__main__':
 for k in sys.argv[1:]:
  image=inputs[k]
  print('start',k,image,image.is_file(),flush=True)
  t=time.monotonic()
  img,_=s._ensure_transparent_foreground(Image.open(image))
  if 1024<max(img.size):
   scale=1024/max(img.size)
   img=img.resize(tuple(round(v*scale) for v in img.size),Image.Resampling.LANCZOS)
  a=np.asarray(img.convert('RGBA'))
  raw,parsing=s.refine(a,s.SelfSplitSegmenter().segment(img),'professional')
  assert parsing['device']=='cpu'
  raw=s._ensure_hair_front_split(raw)
  raw,_=s.sanitize_eye_midline(raw)
  raw,_=s.sanitize_mouth_bounds(raw)
  parts,_=s.extract_standard_sublayers(raw,a)
  for key in ('face_shadow','neck_shadow'):parts.pop(key,None)
  np.savez_compressed(O/f'{k}.raw.npz',rgba=a,**parts)
  parts,_=ps.split_limb_parts(parts,img.size)
  parts,_=ps.split_eye_parts(parts,a)
  parts,_=ps.split_hair_parts(parts)
  np.savez_compressed(O/f'{k}.npz',rgba=a,**parts)
  print('saved',k,parsing,round(time.monotonic()-t,1),flush=True)
