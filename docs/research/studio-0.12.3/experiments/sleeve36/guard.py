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
r=Path('../acceptance/sleeve36')
root=r.parent/'work35'
samples={}
for model,d in [('explorer','explorer-compiled'),('demo','demo-compiled'),('mascot','mascot-compiled'),('nona','complete'),('ranger','ranger-compiled')]:
 p=root/'reach-check'/d
 rep=load(p/'build_deploy_report.json')
 samples[model]=(Path(rep['input_image']),p/'layers')
import shutil, hashlib
from core.segment_engine.sleeve_ownership import repair
extra={}
for key,(src,d) in samples.items():
 if key=='explorer':continue
 dest=r/'guard'/key
 dest.mkdir(parents=True,exist_ok=True)
 info=load(d/'layers.json')
 cut=r.parent/'foreground35/after'/key/'cutout.png'
 a=np.asarray(Image.open(cut if cut.is_file()else src).convert("RGBA"))
 for e in info['layers']:shutil.copyfile(d/e['file'],dest/e['file'])
 record={e['name']:e for e in info['layers']}
 res=repair(dest,a,record)
 match=all((d/e['file']).read_bytes()==(dest/e['file']).read_bytes()for e in info['layers'])
 print(key,res,match,len(record))
 extra[key]=dict(evidence=res,unchanged=match,count=len(record))
 assert match and not res['applied']
save(r/'guard.json',extra)
