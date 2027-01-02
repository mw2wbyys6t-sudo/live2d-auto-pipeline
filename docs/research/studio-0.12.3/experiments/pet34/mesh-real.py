import sys,json,time
from pathlib import Path
import numpy as np
sys.path.insert(0,str(Path.cwd()))
from live2d_builder.exporter.bindings_recompile import bindings_to_rig_spec
from live2d_builder.mesh.dynamic_quality import inspect_rig
out=Path(__file__).resolve().parent
for path in (out.parent/'patch33/reach-check').glob('*/model/*.bindings.json'):
 spec=bindings_to_rig_spec(json.loads(path.read_bytes()))
 t=time.perf_counter()
 final,report=inspect_rig(spec)
 print(path.parent.parent.name,round(time.perf_counter()-t,3),report)
 (out/(path.parent.parent.name+'-audit.json')).write_text(json.dumps(report,indent=2))
