"""Isolate jaw tag, one-texel padding, and previous package by identical timeline samples."""
from pathlib import Path
import cv2,json,numpy as np
from PIL import Image,ImageDraw
cv2.setNumThreads(2)
D=Path(__file__).resolve().parent
def read(p):return json.loads(p.read_text(encoding='utf8'))
def load(k,i):return cv2.imread(str(D/k/f'frame_{i:04}.png'),-1)
def report(k):return read(D/k/'motion_render_report.json')
ref=report('restored-025')
for k in ['guided-v1','no-jaw-v2','auto-025','../reference-guided-024/render-restored']:
 assert [v['parameters'] for v in report(k)['frames']]==[v['parameters'] for v in ref['frames']]
pre=read(D/'native-input/layers/layers.json')
off=read(D/'ablation-input/layers/layers.json')
for r in pre['layers']:
 if r['name']=='mouth_cavity':assert r.pop('mouth_fit')=='jaw_v1'
 assert (D/'native-input/layers'/r['file']).read_bytes()==(D/'ablation-input/layers'/r['file']).read_bytes()
assert pre==off
changed=[];under=[];boxes=[];measures={};total=0
for i in range(240):
 after=load('restored-025',i);before=load('no-jaw-v2',i);plain=load('guided-v1',i)
 assert np.array_equal(after[:,:,3],plain[:,:,3])
 yy,xx=np.nonzero(np.any(after!=before,axis=2))
 if len(yy):
  boxes.append([int(xx.min()),int(yy.min()),int(xx.max()+1),int(yy.max()+1)])
  changed.append(i);total+=len(yy)
 if i in [0,49,165]:
  measures[i]={}
  for n,pix in [('without_padding',plain),('padded',after)]:
   measures[i][n]=[round(float(pix[row,164:208,:3].mean()),3) for row in [322,323,324,335,336,337]]
arr=np.array(boxes)
data=dict(changed_frames_jaw_only=len(changed),jaw_changed_pixels=int(total),all_jaw_changes_inside=[int(arr[:,0].min()),int(arr[:,1].min()),int(arr[:,2].max()),int(arr[:,3].max())],row_indices=[322,323,324,335,336,337],sample_luma=measures,padding_same_alpha_frames=240)
print(data)
(D/'controlled.json').write_text(json.dumps(data,indent=2))
sheet=Image.new('RGB',(840,494),'#1b2131');draw=ImageDraw.Draw(sheet)
for j,(k,t) in enumerate([('no-jaw-v2','Mouth / original'),('restored-025','Mouth / jaw_v1')]):
 for i,f in enumerate([49,165]):
  im=Image.open(D/k/f'frame_{f:04d}.png').crop((145,145,228,196)).resize((405,246),Image.Resampling.NEAREST)
  draw.text((j*420+7,4),t+' / 49',font_size=16)
  if i==0:sheet.paste(im,(j*420+7,28),im)
for j,(k,t) in enumerate([('guided-v1','Cloth / original'),('restored-025','Cloth / padded RGB')]):
 im=Image.open(D/k/'frame_0000.png').crop((131,300,244,350)).resize((405,180),Image.Resampling.NEAREST)
 draw.text((j*420+7,283),t+' / 0',font_size=16)
 sheet.paste(im,(j*420+7,307),im)
sheet.save(D/'changes.png')
