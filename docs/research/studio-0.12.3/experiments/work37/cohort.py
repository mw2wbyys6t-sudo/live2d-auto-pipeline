import sys,os
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import json,time,subprocess,hashlib
root=Path.cwd()
w=Path(__file__).resolve().parent
archives=w.parent/'work36/reach-check'
os.environ.update(PYGMALION_ROOT=str(root),LIVE2D_MODELS_DIR=str(w/'stage/models'),LIVE2D_DATA_DIR=str(w/'base/data'),LIVE2D_PROBE_VISIBLE='0')
def source(tag):
 if tag=='Atlas': return w/'atlas02.png'
 if tag=='Courier':return w/'courier06.png'
 if tag=='Guide':return w/'guide03.png'
 if tag=='Mender':return w/'guide-detail.png'
 if tag=='AtlasRaw':return w/'atlas01.png'
 if tag in ('Demo','Nona','Explorer','Mascot'):
  return Path(json.loads((archives/('complete' if tag=='Nona' else tag.lower()+'-compiled')/'build_deploy_report.json').read_text('utf8'))['input_image'])
 return w/(tag+'.png')
if __name__=='__main__':
 group=sys.argv[1]
 records=[]
 for label in sys.argv[2:]:
    inp=source(label)
    if not inp.is_file():print(label,'no source',flush=True);continue
    prefix=label.lower()+'-'+group
    out=w/'figures'/prefix
    if out.exists():print(label,'already used',flush=True);continue
    start=time.monotonic()
    cmd=[sys.executable,'-B','-u',str(root/'scripts/studio_build_deploy.py'),'build','--input',str(inp),'--out',str(out),'--name',label,'--check-motion']
    if group.startswith('abl'):
        cmd[3:4]=[str(w/'omit.py')]
    log=w/(prefix+'.log')
    with log.open('wb') as fd:
     try:rc=subprocess.run(cmd,cwd=root,timeout=660,stdout=fd,stderr=fd).returncode
     except subprocess.TimeoutExpired:rc=-1
    record={'tag':label,'group':group,'source_sha256':hashlib.sha256(inp.read_bytes()).hexdigest(),'rc':rc,'seconds':round(time.monotonic()-start,2)}
    f=out/'build_deploy_report.json'
    if f.is_file():
     j=json.loads(f.read_text('utf8'));r=j.get('motion_review') or {};a=j.get('layer_qa') or {};b=j.get('binding_audit') or {}
     record.update(layers=j['layer_count'],runtime=j['cubism_runtime_ready'],vertices=j['total_vertices'],PSNR=a.get('recompose_psnr_db'),peel=a.get('peel_test_max_exposed_hole_ratio'),coverage=a.get('coverage_ratio'),missing=b.get('missing_or_inactive'),large=r.get('large'),max_outside=r.get('maximum_outside'),edge=r.get('edge'),frames=r.get('frames'),flips=(j.get('dynamic_mesh_audit') or {}).get('flipped_after'))
    else: print(log.read_text('utf8',errors='ignore')[-425:])
    records.append(record)
    print(json.dumps(record),flush=True)
    (w/('cohort-'+group+'.json')).write_text(json.dumps(records,indent=2))
