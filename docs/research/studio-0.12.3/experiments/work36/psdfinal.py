from pathlib import Path
import os, json, subprocess, shutil
from PIL import Image
w=Path(__file__).resolve().parent
base=w.parents[1]/'Pygmalion-Examples-0.12.2'
exe=w/'installed2/pygmalion-studio.exe'
env=dict(os.environ,LOCALAPPDATA=str(w/'psd-env'))
for name in ['Nona','Demo','Mascot','Explorer']:
 dest=base/name
 layers=dest/json.loads((dest/'project.json').read_text(encoding='utf8'))['layers']
 out=w/'psd-final'/name
 out.mkdir(exist_ok=True,parents=True)
 back=out/'back'
 back.mkdir(exist_ok=True)
 def run(*argv):
  sub=subprocess.run([exe,*argv],timeout=100,env=env,capture_output=True)
  if sub.returncode:raise RuntimeError(sub.stderr[-350:])
 run('--psd',layers,out)
 file=next(out.glob('*.psd'))
 run('--import-psd',file,back)
 imported=next(back.rglob('layers.json'))
 a,b=[json.loads(f.read_text(encoding='utf8')) for f in [layers,imported]]
 expected={t['name']:t for t in a['layers']}
 actual={t['name']:t for t in b['layers']}
 print(name,len(expected),len(actual),a['canvas'],b['canvas'],'order',list(expected)==list(actual),'missing',list(expected.keys()-actual.keys())[:5])
 assert len(expected)==len(actual) and a['canvas']==b['canvas']
 def img(parent,t):
  with Image.open(parent/t['file']) as p:
   x=p.convert("RGBA")
   return (p.size,x.convert('RGBa').tobytes())
 changed=[k for k in expected if k not in actual or img(layers.parent,expected[k])!=img(imported.parent,actual[k])]
 print(name,'changed RGBA premultiplied',len(changed),changed[:4])
 assert not changed and list(expected)==list(actual)
 print(name,'bytes',file.stat().st_size, 'old', (w.parents[1]/'Pygmalion-Examples-0.12.1'/name/(name+'.psd')).stat().st_size)
 assert file.read_bytes()==(dest/(name+'.psd')).read_bytes()
