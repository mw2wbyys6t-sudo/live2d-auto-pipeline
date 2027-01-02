"""Private reproducibility check on untouched 0.10.13 output and mirrored source."""
from pathlib import Path
from PIL import Image
import numpy as np,json,cv2,sys,hashlib,shutil
O=Path(__file__).resolve().parent
A=O.parent
R=A.parent/'studio-main'
sys.path.insert(0,str(R))
from core.segment_engine.folded_arm import partition_folded_arm

def read(p): return json.loads(p.read_text(encoding='utf-8-sig'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def get(p):return np.array(Image.open(p).convert('RGBA'))
def blend(src,manifest):
 out=Image.new("RGBA",tuple(manifest["canvas"]))
 for entry in manifest['layers']:
  if entry.get('visible',True):
   assert entry.get('opacity',255)==255
   out.alpha_composite(Image.open(src/entry['file']).convert('RGBA'))
 return np.array(out)
def main():
 d=np.load(O/'split-lucy.npz')
 raw=d['arm_R'];hand=d['hand_R'];image=d['rgba']
 proof={}
 result=partition_folded_arm(raw,hand,image)
 assert result
 a,b,proof=result
 assert np.array_equal(a|b,raw)
 assert np.all(image[a&b,3]==255)
 assert a[385,270] and not b[385,270]
 assert hand[414,243] and b[415,243] and not a[415,243]
 assert a[370:415].sum()==raw[370:415].sum()
 for value in [a,b]:
  assert cv2.connectedComponents(value.astype(np.uint8),connectivity=8)[0]==2
 mirrored=partition_folded_arm(raw[:,::-1],hand[:,::-1],image[:,::-1])
 assert np.array_equal(mirrored[0][:,::-1],a) and np.array_equal(mirrored[1][:,::-1],b)
 assert mirrored[2]['elbow'][0]==raw.shape[1]-1-proof['elbow'][0]
 proof.update(mirrored_exact=True,contact_upper=False,contact_lower=True,shoulder_upper=True,shoulder_lower=False,
    raw_complete_coverage=True,raw_shared_opaque_only=True,
    source_image_sha256=sha(A.parent/'validation-013/licensed-art/Lucy.png'))
 controls=[]
 for name,folder in [('Nova',A/'automatic-diffusion-020/Nova-materials'),('Kenney',A/'boundary-015/verified/Kenney-female')]:
  manifest=read(folder/'layers.json')
  rgba=blend(folder,manifest)
  for side in 'LR':
   u=folder/f'arm_upper_{side}.png';l=folder/f'arm_lower_{side}.png';h=folder/f'hand_{side}.png'
   arm=(get(u)[:,:,3]>0)|(get(l)[:,:,3]>0)
   touch=get(h)[:,:,3]>0 if h.exists() else None
   unchanged=partition_folded_arm(arm,touch,rgba) is None
   assert unchanged,(name,side)
   controls.append(dict(name=name,side=side,hand_file=h.exists(),unchanged=unchanged))
 proof['controls']=controls
 for name,F in [('Lucy',A/'automatic-diffusion-020/Lucy-auto-waist'),('Lucy-installed',A/'installed-flow-023/Lucy')]:
  manifest=read(F/'layers.json')
  folder=O/(name+'-isolated')
  folder.mkdir(exist_ok=True)
  before=blend(F,manifest)
  upper=get(F/'arm_upper_R.png');lower=get(F/'arm_lower_R.png')
  source=(upper[:,:,3]>0)|(lower[:,:,3]>0)
  hand=get(F/'hand_R.png')[:,:,3]>0
  split=partition_folded_arm(source,hand,image,foreground=lower[:,:,3]>0)
  assert split
  u,l,info=split
  assert np.array_equal(u|l,source)
  stack=Image.alpha_composite(Image.fromarray(upper),Image.fromarray(lower))
  expected=np.array(stack)
  after_u=np.zeros_like(upper);after_l=np.zeros_like(lower)
  after_u[u]=expected[u];after_l[l]=expected[l]
  assert np.all(expected[u&l,3]==255)
  assert np.array_equal(np.array(Image.alpha_composite(Image.fromarray(after_u),Image.fromarray(after_l))),expected)
  for row in manifest['layers']:
   k=row['name']
   if k in ('arm_upper_R','arm_lower_R'):
    Image.fromarray(after_u if k=='arm_upper_R' else after_l).save(folder/row['file'])
    for key in list(row):
     if key.startswith('completion_'):del row[key]
    row.update(status='derived',provenance='folded_cuff_material_edge',review_required=True,folded_material=info)
   else:shutil.copyfile(F/row['file'],folder/row['file'])
  manifest['review_required']=True
  manifest['completion_evidence_scope']='source_manifest'
  manifest['completion_evidence_status']='source_pixels_changed'
  (folder/'layers.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf8')
  after=blend(folder,manifest)
  info.update(rest_rgba_differences=int(np.any(before!=after,axis=2).sum()),
              rest_alpha_differences=int(np.count_nonzero(before[:,:,3]!=after[:,:,3])),
              input_sha256=sha(F/'layers.json'),output_sha256=sha(folder/'layers.json'),
              hand_unchanged=sha(F/'hand_R.png')==sha(folder/'hand_R.png'),
              output_path=str(folder/'layers.json'))
  proof[name]=info
 (O/'partition-readback.json').write_text(json.dumps(proof,ensure_ascii=False,indent=2),encoding='utf8')
 print(json.dumps(proof,ensure_ascii=False,indent=2))
 assert proof['Lucy']['rest_rgba_differences']==proof['Lucy-installed']['rest_rgba_differences']==0

if __name__=='__main__':main()
