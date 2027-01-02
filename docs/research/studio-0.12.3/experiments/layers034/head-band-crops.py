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
from core.segment_engine import self_split as ss
data=load(r/'head-band-compare.json')
keys=['clean','explorer','clean15','explorer2']
proof=Image.new('RGB',(873,792),'#30313a')
dr=ImageDraw.Draw(proof)
for j,k in enumerate(keys):
 obs=data[k];im=Image.open(obs['path']).convert('RGBA')
 if (np.asarray(im.getchannel('A'))>250).mean()>.98:
  from scripts.studio_segment_52 import _ensure_transparent_foreground
  im,_=_ensure_transparent_foreground(im)
 import hashlib
 assert hashlib.sha256(im.tobytes()).hexdigest()==obs['sha256']
 orig=ss._recover_small_eye_pair
 try:
  ss._recover_small_eye_pair=lambda x,*args:x
  before=ss.SelfSplitSegmenter().segment(im.copy())
 finally:ss._recover_small_eye_pair=orig
 after=ss.SelfSplitSegmenter().segment(im.copy())
 a,b=obs['after']['layers']['eyes_left']['bbox'],obs['after']['layers']['eyes_right']['bbox']
 x0,y0,x1,y1=a[0],min(a[1],b[1]),b[2],max(a[3],b[3])
 pad=(x1-x0)//3
 roi=(x0-pad,y0-pad,x1+pad,y1+pad)
 src=np.asarray(im)[:,:,:3]
 for i,(label,masks) in enumerate([('input',{}),('before',before),('after',after)]):
  show=src.copy()
  for eye,color in (('eyes_left',(20,255,50)),('eyes_right',(30,210,245))):
   if eye in masks:
    q=masks[eye]
    assert hashlib.sha256(np.packbits(q).tobytes()).hexdigest()==obs[label]['layers'][eye]['digest']
    show[q]=show[q]*.45+np.array(color)*.55
  tile=Image.fromarray(show).crop(roi).resize((286,171),Image.Resampling.NEAREST)
  dr.text((i*291+4,j*198+3),k+'  '+label)
  proof.paste(tile,(i*291,j*198+21))
proof.save(r/'head-band-crops.png')
