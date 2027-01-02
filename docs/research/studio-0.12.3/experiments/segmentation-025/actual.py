from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from capture import *
from core.segment_engine import garment_edges as ge
assert Path(ge.__file__).resolve().is_relative_to(R)
for n in [ps,ge]:
 print(n.__file__,hashlib.sha256(Path(n.__file__).read_bytes()).hexdigest(),flush=True)
for k in sys.argv[1:]:
 print('start',k,inputs[k],flush=True)
 r=s.run_segment_52(inputs[k],O/(k+'-cpu'),max_side=1024,mode='professional',completion='auto')
 print('done',k,r['layer_count'],r['elapsed_sec'],r['parsing']['device'],r['completion_method_counts'],flush=True)
 assert r['parsing']['device']=='cpu'
