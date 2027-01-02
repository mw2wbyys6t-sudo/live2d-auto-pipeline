from pathlib import Path
import sys,json
import numpy as np
from PIL import Image
O=Path(__file__).resolve().parent
R=O.parent.parent/'studio-main'
sys.path.insert(0,str(R))
from core.segment_engine.part_split import split_limb_segments
from core.segment_engine.folded_arm import evaluate_folded_elbow
def read(p):return json.loads(p.read_text(encoding='utf8'))
src=np.load(O/'split-lucy.npz')
image=src['rgba']; arm=src['arm_R']; hand=src['hand_R']
records={}
masks,warnings=split_limb_segments({'arm_R':arm,'hand_R':hand,'clothes_top':src['clothes_top']},records,image)
raw=records['arm_R']
assert raw['status']=='passed' and len(raw['angles_tested'])==13
proof=raw['folded_material']
final=O/'Lucy-final'
u,l=(np.asarray(Image.open(final/(n+'.png')))[:,:,3]>0 for n in ('arm_upper_R','arm_lower_R'))
emitted=evaluate_folded_elbow('arm_R',u,l,arm,proof)
assert emitted['status']=='passed'
assert np.array_equal(arm,masks['arm_upper_R']|masks['arm_lower_R'])
assert not np.any((masks['arm_upper_R']&masks['arm_lower_R']) & (image[:,:,3]<255))
assert np.all((u|l)[arm])
assert not np.any((u&l) & arm & (image[:,:,3]<255))
actual=read(final/'layer_provenance.json')['layers']['arm_lower_R']['folded_material']
assert proof==actual
bad=l.copy(); x,y=proof['elbow'];r=proof['overlap_radius_px']; bad[y-r:y+r+1,x-r:x+r+1]=False
reject=evaluate_folded_elbow('arm_R',u,bad,arm,proof)
assert reject['status']=='rejected' and reject['gap_max_px']>3
assert not np.array_equal(bad,l)
report={'raw':raw,'exported':emitted,'deliberately_broken_control':reject,'source_rgba_visible_pixels':int(arm.sum())}
(O/'geometry.json').write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf8')
for tag,record in [('raw',raw),('exported',emitted),('broken',reject)]:
 print(tag,record['status'],record['gap95_px'],record['gap_max_px'],record['crack_px'],len(record['angles_tested']),min(v['shared_cap_pixels']/v['cap_pixels'] for v in record['per_angle'].values()))
