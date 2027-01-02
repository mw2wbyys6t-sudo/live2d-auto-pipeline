import sys,os
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from segments import *
from core.segment_engine.figure_fusion import fuse
from core.segment_engine.standard_hierarchy import extract_standard_sublayers
label=sys.argv[1]
for tag in sys.argv[2:]:
 target=w/(tag+'-cut.png')
 if not target.exists():analyze(w/(tag+'.png'),tag)
 im=Image.open(target)
 base=dict(np.load(w/(tag+'-base.npz')))
 out,info=fuse(im,base,json.loads((w/(tag+'-base.json')).read_text())["info"])
 print(tag, {k:v for k,v in info.items() if k!='changes'}, {k:n for k,n in info.get("changes",{}).items() if n>0},flush=True)
 (w/(tag+label+'.json')).write_text(json.dumps(info,indent=2))
 sheet(out,im,w/(tag+label+'.png'))
 full,stats=extract_standard_sublayers(out,np.asarray(im))
 sheet(full,im,w/(tag+label+'-detail.png'))
 np.savez_compressed(w/(tag+label+'.npz'),**out)
