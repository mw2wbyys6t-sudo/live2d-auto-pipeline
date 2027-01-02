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
 return raw_session(*args,**kwargs)
ort.InferenceSession=single
from core.segment_engine.isnet_onnx import OnnxForegroundModel
path=Path(os.environ['LIVE2D_MODELS_DIR'])/'rembg'/'isnet-anime.onnx'
model=OnnxForegroundModel(path,providers=['CPUExecutionProvider'])
print(model.probe())
def test(k):
 source=Image.open(cases[k]).convert('RGB');a=np.asarray(source)
 cut=Image.open(r/'before'/k/'cutout.png')
 t=time.monotonic();fg=model.predict(source)
 print(k,'px',fg.sum(),'L,R,T,B',fg[:,0].sum(),fg[:,-1].sum(),fg[0].sum(),fg[-1].sum(),'time',round(time.monotonic()-t,2))
 pred=source.convert('RGBA');pred.putalpha(Image.fromarray(fg.astype('uint8')*255))
 pred.save(r/f'{k}-isnet.png')
 w,h=source.size
 board=Image.new('RGB',(3*w,h),(136,131,123));board.paste(source);board.paste(cut,(w,0),cut);board.paste(pred,(2*w,0),pred)
 board.thumbnail((1200,550));board.save(r/f'{k}-isnet-compare.png')
for k in ('ranger','patch','aviator','demo','mascot','clean'):
 test(k);gc.collect()
