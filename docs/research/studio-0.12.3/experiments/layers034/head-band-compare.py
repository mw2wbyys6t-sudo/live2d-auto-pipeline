from pathlib import Path
import json, sys, os, time, gc
sys.path.insert(0,str(Path.cwd()))
import numpy as np
from PIL import Image, ImageDraw
import cv2
cv2.setNumThreads(1)
r=Path('../acceptance/layers034')
cases={'mascot':'native/studio/assets/mascot.png','demo':'docs/assets/demo_input.png','nona':'docs/assets/demos/nona_input.png','ranger':'../acceptance/patch33/ranger.png','aviator':'../acceptance/patch33/aviator.png','private':'../acceptance/reference-024-psd/automatic-rest.png'}
def load(p):return json.loads(p.read_text('utf8'))
def save(p,d):p.write_text(json.dumps(d,ensure_ascii=False,indent=2),encoding='utf8')

cases['merged']=r/'merged-input.png'
import hashlib
from core.segment_engine import self_split as ss
assert Path(ss.__file__).resolve().is_relative_to(Path.cwd())
real=ss._recover_small_eye_pair
def measure(mask):
 y,x=np.where(mask)
 return dict(size=int(len(y)),bbox=(list(map(int,(x.min(),y.min(),x.max()+1,y.max()+1))) if len(y) else None),
     digest=hashlib.sha256(np.packbits(mask).tobytes()).hexdigest())
def once(im,ena):
 calls=[]
 def probe(parts,*args):
  q=real(parts,*args) if ena else parts
  calls.append(q is not parts)
  return q
 ss._recover_small_eye_pair=probe
 try:
  seg=ss.SelfSplitSegmenter()
  parts=seg.segment(im.copy())
  return parts,dict(source=seg.last_report.get("face_source"),called=len(calls),applied=any(calls),layers={k:measure(v) for k,v in parts.items()})
 finally:ss._recover_small_eye_pair=real
print('source',ss.__file__,sys.executable,'threads',cv2.getNumThreads())
out={}
for key in ('mascot','nona','demo','merged','private','aviator','ranger','clean','explorer','clean15','explorer2'):
 if key in cases:
  path=r/('lined' if key in {'mascot','nona','demo'} else 'after')/key/'cutout.png'
  im=Image.open(path).convert('RGBA')
 else:
  path=r.parent/'work34'/(key+'.png')
  if not path.exists():continue
  im=Image.open(path).convert('RGBA')
  if (np.asarray(im.getchannel('A'))>250).mean()>.98:
   from scripts.studio_segment_52 import _ensure_transparent_foreground
   im,_=_ensure_transparent_foreground(im)
  if max(im.size)>1536:
   im.thumbnail((1536,1536),Image.Resampling.LANCZOS)
 base,bc=once(im,False);current,cc=once(im,True)
 changed={n:int(np.count_nonzero(base.get(n,False)^current.get(n,False))) for n in sorted(set(base)|set(current))}
 changed={k:v for k,v in changed.items() if v}
 union_delta=int(np.count_nonzero(np.logical_or.reduce(list(base.values()))^np.logical_or.reduce(list(current.values()))))
 result=out[key]=dict(path=path.as_posix(),dimensions=im.size,sha256=hashlib.sha256(im.tobytes()).hexdigest(),before=bc,after=cc,changed=changed,union_delta=union_delta,identical=not changed and set(base)==set(current))
 print(key,cc['source'],cc['called'],cc['applied'],len(current),changed,union_delta)
 save(r/'head-band-compare.json',out)
 del base,current,im
 gc.collect()
assert all(out[k]['identical'] for k in cases)
assert not any(t['union_delta'] for t in out.values())
