import sys,os
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from segments import *
from core.segment_engine.figure_head import locate, regions
for k in sys.argv[1:]:
 f=w/(k+'-cut.png')
 if not f.exists():analyze(w/(k+'.png'),k)
 img=Image.open(f)
 a=np.array(img)
 head=locate(a[:,:,:3],a[:,:,3]>100)
 if head:
  m=regions(head,a[:,:,:3],a[:,:,3]>100)
  print(k,str({p:round(head[p],3) for p in ("x","y","d","chin","pair_error")}), {n:int(mask.sum()) for n,mask in m.items()})
  sheet(m,img,w/(k+'-recovery.png'))
 else:print(k,'abstain')
