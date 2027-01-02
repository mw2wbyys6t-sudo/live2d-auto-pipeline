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
d=r/'final/layers'
doc=load(d/'layers.json')
report=load(d.parent/'build_deploy_report.json')
board=Image.new('RGBA',tuple(doc['canvas']))
orig=Image.open(samples['explorer'][0]).convert('RGBA')
a=np.asarray(orig)
sidecar=load(d/'summary.json')
assert doc['ownership']==sidecar['ownership']
assert not (d/'accessories.png').exists()
panel=Image.new('RGB',(936,528),(63,66,78))
part_names=['arm_upper_R','arm_upper_L','arm_lower_R','arm_lower_L','cuff_L','hand_R','hand_L','clothes_top','clothes_bottom','skirt_inner']
images={'source':orig}
for e in doc['layers']:
 layer=Image.open(d/e['file']).convert('RGBA')
 if e['visible']: board.alpha_composite(layer)
 if e['name'] in part_names: images[e['name']]=layer
images['stack']=board
for i,k in enumerate(['source','stack']+part_names):
 sub=images[k].crop((79,115,307,289));ox=i%4*234;oy=i//4*176
 panel.paste(sub,(ox,oy),sub)
 ImageDraw.Draw(panel).text((ox+2,oy+2),k)
panel.save(r/'panels-final.png')
board.save(r/'rest.png')
b=np.array(board)
source=a[:,:,3]>8
active=b[:,:,3]>8
lost=source&~active
retained=source&active
delta=np.abs(a.astype('int16')-b.astype('int16'))
counts=dict(active=int(active.sum()),source=int(source.sum()),lost=int(lost.sum()),white=int((lost&(a[:,:,:3].min(axis=-1)>220)).sum()),retained_diff_gt10=int((retained&(delta[:,:,:3].max(axis=-1)>10)).sum()),gained=int((active&~source).sum()))
print(counts,doc['ownership'])
print(report['layer_qa'])
counts['ownership']=doc['ownership']
counts['islands']={}
for k in part_names:
 p=np.asarray(images[k])
 counts['islands'][k]=sorted(cv2.connectedComponentsWithStats((p[:,:,3]>8).astype('uint8'))[2][1:,4].tolist(),reverse=True)
print(counts['islands'])
save(r/'rest.json',counts)
