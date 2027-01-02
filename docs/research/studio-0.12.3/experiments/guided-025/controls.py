"""Private controls for the same CLI settings and textures."""
from pathlib import Path
import shutil,json
D=Path(__file__).resolve().parent
src=D.parent/'segmentation-025/reference-cpu'
def load(p):return json.loads(p.read_text(encoding='utf8'))
def write(p,v):p.write_text(json.dumps(v,ensure_ascii=False,indent=2),encoding='utf8')
project=load(D.parent/'motion-study-024/native-input/project.json')
assert project['layers']=='layers/layers.json' and not project['source']
for name,origin in [('auto-input',src),('ablation-input',D/'native-input/layers')]:
 folder=D/name;dest=folder/'layers'
 dest.mkdir(parents=True,exist_ok=True)
 ls=load(origin/'layers.json')
 for r in ls['layers']:
  assert Path(r['file']).name==r['file']
  if name=='ablation-input' and r['name']=='mouth_cavity':
   assert r.pop('mouth_fit')=='jaw_v1'
  shutil.copyfile(origin/r['file'],dest/r['file'])
 write(dest/'layers.json',ls)
 write(folder/'project.json',project)
 print(name,len(ls['layers']),flush=True)
