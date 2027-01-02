from pathlib import Path
import sys,json,shutil,time,subprocess,os,hashlib
w=Path(__file__).resolve().parent
internal=w.parent/"work36/installed2"
exp=w/'ablate'
exp.mkdir(exist_ok=True)
j=lambda p:json.loads(p.read_bytes())
orig=w/'base/edited-backup/layers'
def launch(label,editing=None,caps=False,slivers=False,keep=False):
 d=exp/label;d.mkdir()
 layers=d/'layers';shutil.copytree(orig,layers)
 if editing is not None:(layers/'studio-bindings.json').write_text(json.dumps(editing),'utf8')
 app=d/'app'
 shutil.copytree(internal/'app',app)
 p=app/'live2d_builder/pipeline.py';s=p.read_text('utf8')
 if caps:s=s.replace('if (not studio_bindings and "clothes_top"','if ("clothes_top"')
 if slivers:s=s.replace('if not studio_bindings:\n            layers, slivers','if True:\n            layers, slivers')
 if keep:s=s.replace('self._joint_positions[bone] = centre','self._joint_positions[bone] = self._joint_positions[bone]')
 p.write_text(s,'utf8')
 env=dict(os.environ,PYGMALION_ROOT=str(app),LIVE2D_MODELS_DIR=str(internal/'models'),LOCALAPPDATA=str(w/'base/profile'),LIVE2D_DATA_DIR=str(w/'base/data'),PYTHONDONTWRITEBYTECODE='1')
 start=time.monotonic()
 with (d/'run.log').open('wb')as log:
  child=subprocess.run([internal/'python/python.exe','-B','-u',app/'scripts/studio_build_deploy.py','build','--layers',layers,'--out',d/'build','--name','Nona','--peel-shift','16','--check-motion'],cwd=app,env=env,stdout=log,stderr=log,timeout=480)
 print(label,child.returncode,round(time.monotonic()-start,3),flush=True)
 if child.returncode:print((d/'run.log').read_text('utf8',errors='replace')[-538:]);return
 x=j(d/'build/build_deploy_report.json')
 result={k:v for k,v in x['motion_review'].items() if k not in ('samples','folder')}
 result['pose']=x['motion_review']['samples'][0]
 print(result,flush=True)
 (d/'result.json').write_text(json.dumps(result,indent=2),'utf8')
if __name__=='__main__':
 edits=j(orig/'studio-bindings.json')
 for key in sys.argv[1:]:
  if key=='density':launch(key,{'parts':{'boot_L':{'density':'High'}}})
  if key=='body':launch(key,{'body':edits['body']})
  if key=='local':launch(key,{'parts':edits['parts']})
  if key=='caps':launch(key,caps=True)
  if key=='nocentre':launch(key,caps=True,keep=True)
  if key=='slivers':launch(key,slivers=True)
  if key=='both':launch(key,caps=True,slivers=True)
