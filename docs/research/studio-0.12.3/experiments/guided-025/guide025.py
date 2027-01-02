"""Per-project assistance for the verified, user-provided PSD only. No artist layer export."""
from pathlib import Path
import os,sys,hashlib,uuid,json
from collections import Counter
import numpy as np
from PIL import Image,ImageDraw
from scipy.ndimage import distance_transform_edt, label as labeling
D=Path(__file__).resolve().parent
B=D.parent/'reference-024-psd'
A=D.parent/'segmentation-025/reference-cpu'
sys.path.insert(0,str(B))
from artist_psd import opened,structure,read,sha,ChannelID
def write(path,obj):
 path.write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding='utf8')
meta=read(B/'source.json')
rows=read(B/'structure.json')
base=read(A/'layers.json')
prev=read(A.parent/'comparison.json')
assert len(base['layers'])==46 and base['parsing']['engine']=='anime_body_52'
assert next(r for r in base['layers'] if r['name']=='mouth_cavity')['mouth_fit']=='jaw_v1'
assert sha((B/'embedded-preview-1024.png').read_bytes())==meta['preview']['preview_sha256']
ref=np.asarray(Image.open(B/'embedded-preview-1024.png').convert('RGBA'))
H,W=ref.shape[:2]
YY,XX=np.mgrid[:H,:W]
source_mask=ref[:,:,3]>=128
mat={'手':'hand','柚子':'sleeve','尾巴':'tail','长裙后':'skirt','长裙':'skirt','后发':'hair','下侧发':'hair','前发':'hair','前发 未拆分':'hair','女仆发饰':'headwear','发饰':'headwear','脸':'face','腿':'leg','脖子':'neck','领子':'collar','胸':'top','胸衣':'top','腰部衣服':'top','上身':'top','耳朵':'ear','身后蝴蝶结':'bow'}
def authored(row):
 p=row['path']
 if p[1]=='五官':
  return {'左眼':'eye','右眼':'eye','嘴':'mouth','鼻子':'face'}.get(p[2],'misc')
 return mat.get(p[1],'misc')
def category(name):
 return {'hair':'hair','face':'face','neck':'neck','eyelid':'eye','eye':'eye','eyewhite':'eye','irides':'eye','mouth':'mouth','cheek':'face','tear':'eye','headwear':'headwear','arm':'sleeve','cuff':'sleeve','hand':'hand','clothes':'skirt' if name=='clothes_bottom' else 'top','waistband':'top','collar':'collar','skirt':'skirt','boot':'leg','calf':'leg','thigh':'leg','tail':'tail','ear':'ear','ribbon':'bow','brow':'eye'}[name.split('_')[0]]
codes=['void','misc','tail','skirt','leg','top','hand','sleeve','collar','hair','eye','mouth','face','neck','ear','headwear','bow']
def part(row):
 p=row['path']
 if row['group'] or not row['effective_visible'] or len(p)<2:return ''
 i=row['index']
 sel=authored(row)
 if sel=='tail':return 'tail'
 if sel=='ear':return 'ear_R' if '←' in p[2] else 'ear_L'
 if sel=='bow':
  if i==53:return 'collar_rear'
  return 'ribbon_bow_back_R' if i<=49 else 'ribbon_bow_back_L'
 if sel=='collar':return 'collar'
 if sel=='hand':
  if i in [56,66]:base='arm_upper'
  elif i in [57,67]:base='arm_lower'
  else:base='hand'
  return base+('_R' if '←' in p[2] else '_L')
 if sel=='sleeve':
  slot=((i-77)%15)+77
  if slot in [77,78,80,87,88,89,90]:base='cuff'
  elif slot in [79]:base='arm_lower'
  else:base='arm_upper'
  return base+('_R' if '←' in p[2] else '_L')
 if sel=='eye' and row['name'].startswith('眉毛'):return 'brow_left' if i==469 else 'brow_right'
 return ''
def maps():
 psd,s=opened(False)
 assert meta['psd_sha256']==s['psd_sha256']=='cf933caa1fb5cde193433097174c9e7ba7e9febcc2ffe406a3d26fdcdeecb55e'
 assert rows==structure(psd)
 core=np.zeros((H,W),np.uint16)
 mask=np.zeros((H,W),np.uint8)
 shapes={}
 xx=((np.arange(W)+.5)*psd.width/W).astype(int)
 yy=((np.arange(H)+.5)*psd.height/H).astype(int)
 nodes=list(psd.descendants())
 assert len(nodes)==len(rows)
 for layer,r in zip(nodes,rows):
  assert layer.name==r['name']
  if r['group'] or not r['effective_visible'] or not r['pixels'] or r['clipped']:continue
  if r['path'][1] in ('组 13','组 14') or r['opacity']<128:continue
  l,t,x2,y2=r['bounds']
  x=np.flatnonzero((xx>=l)&(xx<x2))
  y=np.flatnonzero((yy>=t)&(yy<y2))
  if not len(x) or not len(y):continue
  ch=layer.topil(channel=ChannelID.TRANSPARENCY_MASK,apply_icc=False)
  assert ch is not None and ch.size==(x2-l,y2-t)
  alpha=np.asarray(ch)[np.ix_(yy[y]-t,xx[x]-l)]
  ch.close()
  hit=alpha.astype(np.uint16)*r['opacity']>=128*255
  sel=np.ix_(y,x)
  mask[sel]=np.where(hit,codes.index(authored(r)),mask[sel])
  core[sel]=np.where(hit,r['index'],core[sel])
  name=part(r)
  if not name:
   name={'后发':'rear_guide','前发':'front_guide','前发 未拆分':'front_guide','下侧发':'front_guide',
         '脖子':'neck','上身':'clothes_top','腰部衣服':'clothes_top','胸':'clothes_top','胸衣':'clothes_top',
         '脸':'face','长裙':'skirt_inner','长裙后':'skirt_inner','腿':'leg_guide','女仆发饰':'headwear'}.get(r['path'][1],'')
  if name:
   if name not in shapes:shapes[name]=np.zeros((H,W),bool)
   shapes[name][sel]|=hit
 valid=source_mask&(mask>0)
 assert valid.sum()==199944
 for cat in codes[1:]:
  assert int(((mask==codes.index(cat))&valid).sum())==prev['region_proxy'][cat]['ref'],cat
 return core,mask,shapes
def count(m):return int(np.count_nonzero(m))
def bounds(m):
 y,x=np.nonzero(m)
 if not len(y):return None
 return [int(x.min()),int(y.min()),int(x.max()+1),int(y.max()+1)]
def nearest(m):
 return distance_transform_edt(~m,return_indices=True)
def measure(t,v):
 a=count(t);b=count(v);c=count(t&v)
 return dict(ref=a,out=b,matched=c,precision=round(c/b,5) if b else None,
             recall=round(c/a,5) if a else None,iou=round(c/(a+b-c),5) if a+b else None)
if __name__=='__main__':
 core,mask,shapes=maps()
 for name in shapes:
  m=np.array([part(r)==name if len(r['path'])>1 else False for r in rows])[core]&source_mask
  print(name,count(m),count(shapes[name]),bounds(m),[(i,n) for i,n in Counter(core[m].tolist()).most_common(5)])
