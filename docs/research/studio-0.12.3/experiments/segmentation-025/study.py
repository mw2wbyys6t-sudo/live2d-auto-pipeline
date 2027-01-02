import numpy as np,cv2,sys,json
from pathlib import Path
from PIL import Image,ImageDraw
O=Path(__file__).resolve().parent
sys.path.insert(0,str(O.parent.parent/'studio-main'))
from core.segment_engine import part_split as ps
cv2.setNumThreads(2)
R=O.parent/'reference-guided-024/native-input/layers'
def dataset(k):
 a=dict(np.load(O/f'{k}.npz'))
 return a,a.pop('rgba')
def metrics(masks):
 for n in ['hand_R','cuff_R','hand_L','cuff_L','collar','arm_R','arm_L']:
  arr=img(n)
  if n.startswith('arm_'):
   arr=img('arm_lower_'+n[-1]) | img('arm_upper_'+n[-1])
  if n not in masks: continue
  m=masks[n]
  print(n,'ref',int(arr.sum()),'before',int(m.sum()),'hit',int((m&arr).sum()),'iou',round(float((m&arr).sum()/(m|arr).sum()),4))
def img(n):
 p=R/(n+'.png')
 return (np.asarray(Image.open(p))[:,:,3]>=128) if p.is_file() else None
def brief(m,a):
 for n,x in m.items():
  if n.startswith(('arm','hand','neck','face','clothes_top','cuff','collar')):
   y,c=np.nonzero(x)
   if not len(y):continue
   print(n,len(c),[int(k) for k in [c.min(),y.min(),c.max(),y.max()]],np.median(a[x,:3],0))
def crops(m,a,path):
 pairs={'arm_R':[255,140,80],'hand_R':[80,255,128],'cuff_R':[128,128,255],'collar':[80,248,240],'clothes_top':[244,110,140]}
 x=a.copy()
 for n,c in pairs.items():
  if n in m:x[m[n],:3]=(x[m[n],:3]*.3+.7*np.asarray(c)).astype('uint8')
 out=Image.new('RGB',(900,740),'#444451')
 for i,y in enumerate([a,x]):
  out.paste(Image.fromarray(y[430:535,75:183]).resize((432,420)),(i*450,0))
  out.paste(Image.fromarray(y[235:345,170:320]).resize((450,330)),(i*450,410))
 out.save(O/path)
if __name__=='__main__':
 for k in sys.argv[1:]:
  m,a=dataset(k)
  print(k,'source')
  brief(m,a)
  final,_=ps.split_garment_details(m,(a.shape[1],a.shape[0]),a)
  print(k,'result')
  brief(final,a)
  if k=='reference':
   metrics(final);crops(final,a,'sample.png')
