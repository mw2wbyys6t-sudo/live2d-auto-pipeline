"""Exercise the real portrait-to-runtime path without external image APIs."""
import json, sys, time, re
from pathlib import Path
from PIL import Image
from core.segment_engine.semantic import SemanticSegmenter
from core.workflow import WorkflowEngine
from core.psd.creator import PSDCreator
from live2d_builder.pipeline import Live2DBuilder
from psd_tools import PSDImage

def run(source,dest,detail="high"):
    start=time.perf_counter()
    out=Path(dest).resolve()
    out.mkdir(exist_ok=True,parents=True)
    image=Image.open(source).convert('RGBA')
    folder=str(out/'layers')
    result=SemanticSegmenter(device='cpu',model_type='isnet').layer(image,folder,portrait_detail=detail)
    print("PARTS",result['method'],[l['name'] for l in result['layers']],flush=True)
    engine=WorkflowEngine.__new__(WorkflowEngine)
    engine.psd_creator=PSDCreator()
    exports=engine._export_layers(folder,result,image)
    print('EXPORT',exports['psd'],flush=True)
    psd=PSDImage.open(str(out/'layers'/'character.psd'))
    print('PSD',psd.size,len(list(psd.descendants())),flush=True)
    layers={l['name']:Image.open(l['path']).convert('RGBA') for l in result['layers']}
    name=re.sub(r"[^A-Za-z0-9_-]", "_", Path(source).stem).strip("_") or "Portrait"
    builder=Live2DBuilder(str(out/'model'),name)
    data=builder.build(layers,layer_opacity={l['name']:l.get('rest_opacity',1) for l in result['layers']},joints=engine._joints_from_layer_result(result))
    print('BUILD',str(data)[:1100],flush=True)
    perf={'elapsed_seconds':round(time.perf_counter()-start,3)}
    try:
        import psutil
        perf["peak_working_set_bytes"]=getattr(psutil.Process().memory_info(),"peak_wset",None)
    except ImportError:
        pass
    summary={'perf':perf,'method':result['method'],'parts':list(layers),'manifest':exports['manifest'],'build':data}
    (out/'audit.json').write_text(json.dumps(summary,default=str,ensure_ascii=False,indent=2),'utf8')

if __name__=='__main__':run(*sys.argv[1:])
