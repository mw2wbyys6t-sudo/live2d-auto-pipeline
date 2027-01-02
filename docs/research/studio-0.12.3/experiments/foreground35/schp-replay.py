from pathlib import Path
import json, sys, os, time, gc
sys.path.insert(0,str(Path.cwd()))
import numpy as np
from PIL import Image, ImageDraw
import cv2
cv2.setNumThreads(1)
r=Path('../acceptance/foreground35')
cases={'mascot':'native/studio/assets/mascot.png','demo':'docs/assets/demo_input.png','nona':'docs/assets/demos/nona_input.png','ranger':'../acceptance/patch33/ranger.png','aviator':'../acceptance/patch33/aviator.png','private':'../acceptance/reference-024-psd/automatic-rest.png'}
def load(p):return json.loads(p.read_text('utf8'))
def save(p,d):p.write_text(json.dumps(d,ensure_ascii=False,indent=2),encoding='utf8')

cases['merged']=r/'merged-input.png'
cases.update(patch=r.parent/'art34/patch.png',clean=r.parent/'work34/clean.png',explorer=r.parent/'work34/explorer.png',merged=r.parent/'layers034/merged-input.png')
import onnxruntime as ort
raw_session=ort.InferenceSession
def single(*args,**kwargs):
 opt=kwargs.get('sess_options') or ort.SessionOptions()
 opt.inter_op_num_threads=opt.intra_op_num_threads=1
 opt.enable_cpu_mem_arena=False
 kwargs['sess_options']=opt
 return raw_session(*args[:1],**kwargs)
ort.InferenceSession=single
from core.segment_engine.neural import parse
from core.segment_engine.self_split import SelfSplitSegmenter
for k in ('ranger','patch','aviator'):
 im=Image.open(r/f'{k}-isnet.png');a=np.array(im)
 q=SelfSplitSegmenter().segment(im)
 alt,info=parse(q,a,a[:,:,3]>8)
 labels,conf=info.pop('_raster')
 print(k,info)
 np.savez_compressed(r/(k+'-schp.npz'),labels=labels,conf=conf,**q)
 for n in ('clothes_top','clothes_bottom','arms','tail','legwear','footwear','hands','accessories'):
  if n in q:
   a1,b=np.unique(labels[q[n]],return_counts=True);print(n,dict(zip(a1.tolist(),b.tolist())))
