import json
from pathlib import Path
base=Path(__file__).resolve().parent
a,b=map(lambda p:json.loads(p.read_bytes()), [base.parent/'work35/Demo/data.json',base/'posesrun1/data.json'])
def summary(rows):
 return dict(frames=len(rows),with_pixels=sum(bool(r["fragments"]) for r in rows),at_least_64=sum(max([0]+r["fragments"])>=64 for r in rows),peak=max(sum(r['fragments']) for r in rows),total=sum(sum(r['fragments']) for r in rows),edge=sum(bool(r['edge']) for r in rows),blank=sum(r['main']==0 for r in rows),peak_arm=max(abs(r["params"].get("ParamArmRA",0.))for r in rows))
result=dict(before=summary(a),after=summary(b),same_timing=len(a)==len(b) and all((x['group'],x['i'])==(y['group'],y['i']) for x,y in zip(a,b)),same_ids=all(x["params"].keys()==y["params"].keys() for x,y in zip(a,b)),max_err=max(abs(x['params'][k]-y['params'][k]) for x,y in zip(a,b) for k in x["params"] if k in y["params"]))
print(result)
(base/'comparison.json').write_text(json.dumps(result,indent=2))
