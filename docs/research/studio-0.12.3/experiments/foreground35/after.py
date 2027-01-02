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
from scripts import studio_segment_52 as studio
import hashlib
cv2.setNumThreads(1)
def desc(a):
 fg=a[:,:,3]>8;h,w=fg.shape
 frame=np.concatenate([a[0],a[-1],a[:,0],a[:,-1]])[:,:3]
 return dict(size=[w,h],pixels=int(fg.sum()),edges=[int(fg[0].sum()),int(fg[-1].sum()),int(fg[:,0].sum()),int(fg[:,-1].sum())],sha=hashlib.sha256(a.tobytes()).hexdigest(),frame_dev=float(np.percentile(np.max(np.abs(frame-np.median(frame,axis=0)),axis=1),90)))
stats={};old=load(r/'before.json')
for k in ('ranger','patch','mascot','nona','demo','clean','explorer','aviator','merged'):
 im=Image.open(cases[k]).convert('RGBA')
 o=r/'after'/k;o.mkdir(parents=True,exist_ok=True)
 e={};cut,num=studio._ensure_transparent_foreground(im,evidence=e);cut.save(o/'cutout.png')
 s=studio.SelfSplitSegmenter()
 q=s.segment(cut)
 np.savez_compressed(o/'masks.npz',**q)
 stats[k]={'source':desc(np.asarray(im)),'cut':desc(np.asarray(cut)),'face':s.last_report['face_source'],'areas':{n:int(v.sum()) for n,v in q.items()}}
 print(k,stats[k]['source']['frame_dev'],stats[k]['cut']['pixels'],stats[k]['cut']['edges'],s.last_report['face_source'])
 prior=dict(np.load(r/'before'/k/'masks.npz'))
 changed={n:int((prior.get(n,False)^q.get(n,False)).sum()) for n in set(q)|set(prior)}
 same=old[k]['cut']['sha']==stats[k]['cut']['sha'] and set(prior)==set(q) and not any(changed.values())
 stats[k].update(evidence=e,identical=same,changed=changed)
 print(k,'IDENTICAL',same,'METHOD',e['method'],e.get('decision'),e['clipped_edges'],e['review_required'])
 save(r/'after.json',stats)
 if k in ('nona','demo','mascot','clean','explorer','merged'):assert same and not e['review_required']
 else:assert not same and e['method']=='local_onnx' and e['review_required']
 del q,cut,im
 gc.collect()
