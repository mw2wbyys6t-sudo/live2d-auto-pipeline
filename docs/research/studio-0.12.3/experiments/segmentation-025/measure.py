from pathlib import Path
import sys,json
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D.parent/'reference-024-psd'))
from artist_psd import opened,read,save,O,ChannelID,structure,sha
from collections import Counter
from PIL import Image,ImageDraw
import numpy as np
A=D/'reference-cpu'
rows=read(O/'structure.json')
ref=Image.open(O/'embedded-preview-1024.png').convert('RGBA')
W,H=ref.size
source=read(O/'source.json')
psd,meta=opened(False)
assert source['psd_sha256']==meta['psd_sha256'] and structure(psd)==rows
assert source['preview']['preview_sha256']==sha((O/'embedded-preview-1024.png').read_bytes())
groups={'手':'hand','柚子':'sleeve','尾巴':'tail','长裙后':'skirt','长裙':'skirt','后发':'hair','下侧发':'hair','前发':'hair','前发 未拆分':'hair','女仆发饰':'headwear','发饰':'headwear','脸':'face','腿':'leg','脖子':'neck','领子':'collar','胸':'top','胸衣':'top','腰部衣服':'top','上身':'top','耳朵':'ear','身后蝴蝶结':'bow'}
def authored(row):
 p=row['path']
 if p[1]=='五官':
  return {'左眼':'eye','右眼':'eye','嘴':'mouth','鼻子':'face'}.get(p[2],'misc')
 return groups.get(p[1],'misc')
def automatic(name):
 return {'hair':'hair','face':'face','neck':'neck','eyelid':'eye','eye':'eye','eyewhite':'eye','irides':'eye','mouth':'mouth','cheek':'face','tear':'eye','headwear':'headwear','arm':'sleeve','cuff':'sleeve','hand':'hand','clothes':'skirt' if name=='clothes_bottom' else 'top','waistband':'top','collar':'collar','skirt':'skirt','boot':'leg','calf':'leg','thigh':'leg'}[name.split('_')[0]]
def counts(nodes):
 return dict(total=len(nodes),visible=sum(x['effective_visible'] for x in nodes),visible_raster=sum(x['effective_visible'] and x['pixels'] for x in nodes))
def stat(mask):return int(np.count_nonzero(mask))
def measure(truth,test):
 t=stat(truth);n=stat(test);tp=stat(truth&test)
 return dict(ref=t,out=n,matched=tp,precision=round(tp/n,5) if n else None,recall=round(tp/t,5) if t else None,iou=round(tp/(t+n-tp),5) if n+t else None)
codes=['void','misc','tail','skirt','leg','top','hand','sleeve','collar','hair','eye','mouth','face','neck','ear','headwear','bow']
psd_map=np.zeros((H,W),dtype=np.uint8)
hidden_ref={c:np.zeros((H,W),dtype=bool) for c in ['hair','face','neck','top']}
hidden_out={c:np.zeros((H,W),dtype=bool) for c in hidden_ref}
xx=((np.arange(W)+.5)*psd.width/W).astype(int)
yy=((np.arange(H)+.5)*psd.height/H).astype(int)
leaves=[r for r in rows if not r['group']]
summary=dict(author=counts(leaves),by_path={'/'.join(g['path']):counts([r for r in leaves if r['path'][:len(g['path'])]==g['path']]) for g in rows if g['group'] and g['depth']<3})
scans=Counter()
nodes=list(psd.descendants())
assert len(nodes)==len(rows)
for layer,r in zip(nodes,rows):
 assert layer.name==r['name']
 if r['group'] or not r['effective_visible'] or not r['pixels']:continue
 if r['clipped']:scans['skip_clipped']+=1;continue
 if r['path'][1] in ('组 13','组 14'):scans['skip_masked_or_faint_group']+=1;continue
 if r['opacity']<128:scans['skip_faint']+=1;continue
 l,t,x2,y2=r['bounds']
 x=np.flatnonzero((xx>=l)&(xx<x2))
 y=np.flatnonzero((yy>=t)&(yy<y2))
 if not len(x) or not len(y):scans['skip_outside']+=1;continue
 ch=layer.topil(channel=ChannelID.TRANSPARENCY_MASK,apply_icc=False)
 if ch is None:scans['missing_alpha']+=1;continue
 assert ch.size==(x2-l,y2-t)
 alpha=np.asarray(ch)[np.ix_(yy[y]-t,xx[x]-l)]
 ch.close()
 hit=alpha.astype(np.uint16)*r['opacity']>=128*255
 sel=np.ix_(y,x)
 psd_map[sel]=np.where(hit,codes.index(authored(r)),psd_map[sel])
 if authored(r) in hidden_ref:
  hidden_ref[authored(r)][sel]|=hit
 scans['sampled']+=1
summary['reference_scan']=dict(scans)
del nodes,psd
merged=Image.new('RGBA',(W,H))
output=read(A/'layers.json')['layers']
auto_map=np.zeros((H,W),dtype=np.uint8)
auto_idx=np.zeros((H,W),dtype=np.uint8)
cat_counts=Counter()
for i,layer in enumerate(output,1):
 if not layer['visible']: continue
 img=Image.open(A/layer['file']).convert('RGBA')
 assert img.size==ref.size and layer['opacity']==255
 merged.alpha_composite(img)
 cat=automatic(layer['name'])
 cat_counts[cat]+=1
 hit=np.asarray(img.getchannel('A'))>=128
 auto_map[hit]=codes.index(cat)
 auto_idx[hit]=i
 if cat in hidden_out:hidden_out[cat]|=hit
merged.save(D/'automatic-rest.png')
summary['automatic']=dict(visible_layers_by_region=dict(cat_counts),total=len(output),visible=sum(r['visible'] for r in output),review=[r['name'] for r in output if r.get('review_required')],completion_pixels={r['name']:r['completed_pixels'] for r in output if r.get('completed')})
orig=np.asarray(ref).astype(float);got=np.asarray(merged).astype(float)
source_mask=orig[:,:,3]>=128
output_mask=got[:,:,3]>=128
both=(orig[:,:,3]>=240)&(got[:,:,3]>=240)
err=np.abs(orig[:,:,:3]-got[:,:,:3])
pix=np.max(err,axis=2)
summary['rest_metrics']=dict(alpha128=measure(source_mask,output_mask),author_proxy_coverage_on_foreground=measure(source_mask,psd_map>0),both_alpha240=stat(both),rgb_mae_opaque=float(err[both].mean()),opaque_max_channel_difference_over_16=stat((pix>16)&both),opaque_max_channel_difference_over_64=stat((pix>64)&both),alpha_mae=float(np.abs(orig[:,:,3]-got[:,:,3]).mean()))
summary['region_proxy']={}
valid=source_mask&(psd_map>0)
summary['hidden_shape_proxy']={}
for cat,shape in hidden_ref.items():
 eligible=valid&(psd_map!=codes.index(cat))&(auto_map!=codes.index(cat))
 summary['hidden_shape_proxy'][cat]=measure(shape&eligible,hidden_out[cat]&eligible)
summary['hand_proxy']={}
for side,area in [('screen_left',np.arange(W)<W//2),('screen_right',np.arange(W)>=W//2)]:
 mask=area&valid
 summary['hand_proxy'][side]=measure(mask&(psd_map==codes.index('hand')),mask&(auto_map==codes.index('hand')))
 summary['hand_proxy'][side]['as']={output[k-1]['name'] if k else 'void':v for k,v in Counter(auto_idx[mask&(psd_map==codes.index('hand'))].tolist()).most_common()}
print('hidden proxy',summary['hidden_shape_proxy'],'hand proxy',summary['hand_proxy'])
for cat in [*codes[1:],'arm_hand','top_collar_neck','head']:
 ids=[codes.index(x) for x in {'arm_hand':['sleeve','hand'],'top_collar_neck':['top','collar','neck'],'head':['headwear','ear','face','eye','mouth','hair']}.get(cat,[cat])]
 src=np.isin(psd_map,ids)&valid
 out=np.isin(auto_map,ids)&valid
 summary['region_proxy'][cat]={**measure(src,out),'as':{codes[k]:v for k,v in Counter(auto_map[src].tolist()).most_common(5)}}
 summary['region_proxy'][cat]['as_layer']={output[k-1]['name'] if k else 'void':v for k,v in Counter(auto_idx[src].tolist()).most_common()}
(D/'comparison.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf8')
print('main',summary['author'],scans,summary['automatic'],summary['rest_metrics'])
for k,r in summary['region_proxy'].items():print(k,r)
for p in ['身体/五官/左眼','身体/五官/右眼','身体/五官/嘴','按键/表情','按键/动作']:print(p,summary['by_path'].get(p))
sheet=Image.new('RGB',(W*2,H+30),'#27283c')
draw=ImageDraw.Draw(sheet)
for i,(s,img) in enumerate([('Embedded composite',ref),('AUTO restack',merged)]):
 draw.text((i*W+10,10),s)
 sheet.paste(img,(i*W,30),img)
sheet.save(D/'private-comparison.png')



before=read(O/'comparison.json')
for c,r in summary['region_proxy'].items():
 if r.get('iou')!=before['region_proxy'][c].get('iou'):print('changed',c,before['region_proxy'][c]['iou'],r['iou'])
a,b=read(O/'professional-auto/layers.json')['layers'],read(A/'layers.json')['layers']
assert {r['name'] for r in a}=={r['name'] for r in b}
print('changed PNGs',[r['name'] for r in b if not np.array_equal(np.asarray(Image.open(O/'professional-auto'/r['file'])),np.asarray(Image.open(A/r['file'])))])
