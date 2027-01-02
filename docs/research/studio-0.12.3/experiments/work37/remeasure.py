import sys,os
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from segments import *
from drivers.live2d_runtime.motion_review import run_check
for k in sys.argv[1:]:
 p=w/'figures'/k
 m=next((p/'model').glob('*.model3.json'))
 r=run_check(p,m)
 print(k,r['state'],r.get('frames'),r.get('large'),r.get('missing_clips'),flush=True)
 (p/'remeasured.json').write_text(json.dumps(r,indent=2),'utf-8')
 assert r.get('frames')
