import sys,os
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from segments import *
from segments import _ensure_transparent_foreground
from core.segment_engine.figure_fusion import fuse
from core.segment_engine.standard_hierarchy import extract_standard_sublayers
from core.segment_engine.self_split import SelfSplitSegmenter
cv2.setNumThreads(1)
for tag in sys.argv[2:]:
 src=w/(tag+'.png')
 if not src.is_file():continue
 img,_=_ensure_transparent_foreground(Image.open(src))
 seg=SelfSplitSegmenter()
 old=seg.segment(img)
 masks,report=fuse(img,old,seg.last_report or {})
 print(tag,{k:v for k,v in report.items() if k not in ('changes','torso_parser','head_parser','garment')},flush=True)
 label=w/(tag+'-'+sys.argv[1])
 label.with_suffix('.json').write_text(json.dumps(report,indent=2))
 sheet(masks,img,label.with_suffix('.png'))
 np.savez_compressed(label.with_suffix('.npz'),**masks)
 full,stats=extract_standard_sublayers(masks,np.asarray(img))
 sheet(full,img,w/(tag+'-'+sys.argv[1]+'detail.png'))
