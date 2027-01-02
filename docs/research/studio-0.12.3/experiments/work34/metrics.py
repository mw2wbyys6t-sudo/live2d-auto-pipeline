from pathlib import Path
from PIL import Image
import json, cv2, numpy as np
root=Path(__file__).resolve().parent
cv2.setNumThreads(1)
def read(p):return json.loads(p.read_text(encoding="utf8"))
data={"startup":{},"display":{},"checks":{},"models":{},"frames":{}}
for file in root.glob('*-samples.log'):
    runs=[json.loads(line) for line in file.read_text(encoding="utf8").splitlines() if line.strip()]
    data["startup"][file.stem]={"count":len(runs),"alive":sum(t["alive"] for t in runs),"private_peak_MiB":round(max(x["bytes"] for x in runs)/1048576,2),"working_peak_MiB":round(max(x["working"] for x in runs)/1048576,2),"cpu_s":runs[-1]["cpu"]}
for v in ("baseline","after"):
    checks={}
    for case in ("dark","light","narrow","dpi"):
        files=sorted((root/v/case).glob("*.png"))
        sizes=set()
        for f in files:
            with Image.open(f) as im:
                sizes.add(im.size);im.verify()
        checks[case]={"count":len(files),"size":sorted(sizes)}
    data["checks"][v]=checks
    for name in ("motion","face","layers","pet","preview","rig"):
        a=cv2.imread(str(root/v/'dark'/(name+'.png')))
        hsv=cv2.cvtColor(a,cv2.COLOR_BGR2HSV)
        mask=cv2.inRange(hsv,(74,13,92),(99,102,254))
        num,lbl,stats,cent=cv2.connectedComponentsWithStats(cv2.morphologyEx(mask,cv2.MORPH_CLOSE,np.ones((5,5),np.uint8)))
        hair=max((list(map(int,r)) for r in stats[1:] if r[2]>9 and r[3]>11),key=lambda x:x[-1])
        data["display"].setdefault(name,{})[v]={"hair":hair}
for f in (root/'reach-check').glob('*/build_deploy_report.json'):
    report=read(f)
    d={k:report[k] for k in ('layer_count','total_vertices','total_triangles','deformer_count','parameter_count','expression_count','physics_settings_count','elapsed_seconds','validation_valid','cubism_runtime_ready','uncovered_pixels_total','mesh_issues')}
    d["dynamic"]={k:v for k,v in report['dynamic_mesh_audit'].items() if type(v) in (int,float,bool)}
    d["weighted"]=report['binding_audit']['weighted_vertex_count']
    d["full_body"]=report['binding_audit']['full_body']
    d["peel"]=report['layer_qa']['peel_test_max_exposed_hole_ratio']
    data["models"][f.parent.name]=d
for f in [*root.glob('*-*/audit_25d_report.json'),*(root/'reach-check').glob('*-preview/audit_25d_report.json')]:
    b=read(f)
    data["frames"][f.parent.name]={k:b.get(k) for k in ('triangle_count','max_frame_ms_sw_512','total_inverted_tris_across_all_42_frames','xpbd_3600_nan_nodes')}
(root/'metrics.json').write_text(json.dumps(data,indent=2,ensure_ascii=False),encoding="utf8")
print(data["checks"])
