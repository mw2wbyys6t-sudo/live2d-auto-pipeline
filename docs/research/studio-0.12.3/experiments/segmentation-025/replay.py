from pathlib import Path
import numpy as np,cv2,sys,types,importlib.util,json
cv2.setNumThreads(2)
O=Path(__file__).resolve().parent
R=O.parent.parent/'studio-main'
S=R/'core'/'segment_engine'
def mod(name,path):
 spec=importlib.util.spec_from_file_location(name,path)
 m=importlib.util.module_from_spec(spec)
 sys.modules[name]=m
 spec.loader.exec_module(m)
 return m
sys.modules['core']=types.ModuleType('core')
sys.modules['core.segment_engine']=types.ModuleType('core.segment_engine')
ps=mod('core.segment_engine.part_split',S/'part_split.py')
old=mod('prev',O.parent/'installed-0.10.14/app/core/segment_engine/part_split.py')
ge=mod('core.segment_engine.garment_edges',S/'garment_edges.py')
from study import dataset,brief,crops,metrics
def info(f,action,obj):
 if action=='return' and f.f_code.co_name in ['hanging_wrist','neckline_bow']:
  loc=f.f_locals
  print(f.f_code.co_name,'line',f.f_lineno,'vars', {k:round(v,2) for k,v in loc.items() if k in ['slope','h','height','wrist','shade','level','half']})
  if 'trim' in loc:print('trim',loc['trim'])
  if 'body' in loc:
   y,x=np.nonzero(loc['body']);print('bow',len(y),[y.min(),y.max(),x.min(),x.max()],(loc['body'] & loc['body'][:,::-1]).sum()/len(y))
 return info
checks={}
for k in ['reference','Nova','Kenney-female','Lucy']:
 m,a=dataset(k);sz=(a.shape[1],a.shape[0]);print(k)
 orig,_=old.split_garment_details(m,sz,a)
 sys.settrace(info)
 result,derived=ps.split_garment_details(m,sz,a)
 sys.settrace(None)
 delta={n:int((result.get(n,False)!=orig.get(n,False)).sum()) for n in set(orig)|set(result) if not np.array_equal(result.get(n),orig.get(n))}
 print('diff',delta)
 checks[k]=delta
 if k=='reference':
  metrics(result);crops(result,a,'edited.png')
for k in checks:
 if k!='reference':assert not checks[k]
(O/'replay.json').write_text(json.dumps(checks,indent=2))
