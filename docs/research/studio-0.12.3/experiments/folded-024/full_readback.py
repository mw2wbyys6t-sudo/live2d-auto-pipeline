from pathlib import Path
from PIL import Image
import numpy as np,json,sys,hashlib
O=Path(__file__).resolve().parent
A=O.parent
p=O/(sys.argv[1] if len(sys.argv)>1 else 'Lucy-cpu')
def read(p):return json.loads(p.read_text(encoding='utf8'))
def get(p):return np.array(Image.open(p).convert('RGBA'))
def blend(src):
 manifest=read(src/'layers.json')
 out=Image.new("RGBA",tuple(manifest["canvas"]))
 for entry in manifest['layers']:
  if entry.get('visible',True):
   assert entry.get('opacity',255)==255
   out.alpha_composite(Image.open(src/entry['file']).convert('RGBA'))
 return np.array(out)
after=blend(p)
newu,newl,newh=[get(p/(n+'.png')) for n in ['arm_upper_R','arm_lower_R','hand_R']]
src=np.load(O/'split-lucy.npz'); y,x=np.where(src['arm_R'][1:]&src['hand_R'][:-1]);y+=1
proof={'layers':str(p/'layers.json'),'sha256':hashlib.sha256((p/'layers.json').read_bytes()).hexdigest(),
  'folded_material':read(p/'layer_provenance.json')['layers']['arm_lower_R'].get('folded_material'),
  'wrist_samples':len(y),'lower_wrist_samples':int((newl[y,x,3]>0).sum()),'upper_wrist_samples':int((newu[y,x,3]>0).sum()),
  'contact_lower':bool(newl[415,243,3]>0),'contact_upper':bool(newu[415,243,3]>0),
  'shoulder_lower':bool(newl[385,270,3]>0),'shoulder_upper':bool(newu[385,270,3]>0),
  'contact_rgb_equal':bool(np.array_equal(newl[y,x,:3],src['rgba'][y,x,:3]))}
raw=src['arm_R']
original=src['rgba']
pair=np.array(Image.alpha_composite(Image.fromarray(newu),Image.fromarray(newl)))
assert np.array_equal(pair[raw],original[raw])
proof['original_arm_rgba_exact']=True
proof['original_arm_pixels']=int(raw.sum())
proof['missing_arm_pixels']=int(np.count_nonzero(raw&(pair[:,:,3]==0)))
for name,folder in [('baseline',A/'automatic-diffusion-020/Lucy-auto-waist'),('installed',A/'installed-flow-023/Lucy'),('isolated',O/'Lucy-isolated')]:
 before=blend(folder)
 old=get(folder/'hand_R.png')
 changed=np.any(before!=after,axis=2)
 identical=[]
 for row in read(folder/'layers.json')['layers']:
  old_layer=get(folder/row['file'])
  later=get(p/row['file'])
  if np.array_equal(old_layer,later):identical.append(row['name'])
  else:print(name,row['name'],'different',np.any(old_layer!=later,axis=2).sum())
 ys,xs=np.where(changed)
 proof[name]={'changed_rgba_pixels':int(changed.sum()),'changed_alpha_pixels':int((before[:,:,3]!=after[:,:,3]).sum()),
  'identical_layer_count':len(identical),'hand_unchanged':bool(np.array_equal(old,newh)),
  'diff_bounds':list(map(int,[xs.min(),ys.min(),xs.max(),ys.max()])) if len(xs) else None}
 assert np.array_equal(before[:,:,:3],after[:,:,:3])
 assert np.array_equal(after[changed],original[changed])
 doubled=np.rint(255-np.square(255.-original[changed,3])/255).astype(np.uint8)
 assert np.array_equal(doubled,before[changed,3])
 proof[name].update(changed_rgb_pixels=0,new_alpha_matches_source=True,old_alpha_matches_double_blend=True)
 if name=='installed':
  diagnostic=after.copy();diagnostic[changed]=[255,0,0,255]
  Image.fromarray(diagnostic).crop((140,280,340,620)).resize((400,680)).save(p.parent/(p.name+'-diff.png'))
print(proof)
(p.parent/(p.name+'-readback.json')).write_text(json.dumps(proof,indent=2,ensure_ascii=False),encoding='utf8')
assert proof['wrist_samples']==proof['lower_wrist_samples'] and proof['upper_wrist_samples']==0
assert not proof['shoulder_lower'] and proof['shoulder_upper'] and proof['contact_rgb_equal']
assert proof['installed']['changed_rgba_pixels']==proof['baseline']['changed_rgba_pixels']==47
assert proof['installed']['identical_layer_count']==36 and proof['installed']['hand_unchanged']
if p.name=='Lucy-final':
 for row in read(p/'layers.json')['layers']:
  assert np.array_equal(get(p/row['file']),get(O/'Lucy-cpu'/row['file']))
 print('Candidate and final PNGs equal for all 38 layers')
