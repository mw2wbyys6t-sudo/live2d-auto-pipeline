import sys,json
from pathlib import Path
import numpy as np
sys.path.insert(0,str(Path.cwd()))
from live2d_builder.exporter.bindings_recompile import bindings_to_rig_spec
out=Path(__file__).resolve().parent
def cross(v,t):
 a,b,c=v[t].transpose(1,0,2)
 x=b-a;y=c-a
 return x[:,0]*y[:,1]-x[:,1]*y[:,0]
if __name__=="__main__":
 for path in (out.parent/'patch33/reach-check').glob('*/model/*.bindings.json'):
  spec=bindings_to_rig_spec(json.loads(path.read_bytes()))
  flips=singles=degens=total=0;worst={}
  counts=[0,0]
  for mesh in spec.meshes:
   t=np.asarray(mesh.triangles)
   a=cross(np.asarray(mesh.vertices),t)
   degens+=int((np.abs(a)<1e-8).sum())
   counts[0]+=1
   if mesh.keyform_shapes:counts[1]+=1
   for s in mesh.keyform_shapes:
    b=cross(np.asarray(s.vertices),t)
    f=int((a*b<0).sum())
    total+=1;flips+=f;singles+=int(((np.abs(b)<1e-8)&(np.abs(a)>1e-8)).sum())
    if f:worst[mesh.mesh_id]=f+worst.get(mesh.mesh_id,0)
  print(path.stem,counts,total,flips,singles,degens,sorted(worst.items(),key=lambda p:-p[1])[:8])
