import os,time,subprocess,psutil,statistics,json
from pathlib import Path
from PIL import Image
here=Path(__file__).resolve().parent
out=here/'bench'
out.mkdir(exist_ok=True)
results=[]
for pair in range(3):
 for name in ('Nona','Demo','Mascot','Explorer'):
  src=next((here.parents[1]/'Pygmalion-Examples-0.12.2'/name).glob('pygmalion-*/layers.json'))
  for v in (("old","new") if pair%2==0 else ("new","old")):
   exe=(here.parent/'work35/installed2/pygmalion-studio.exe' if v=='old' else here/'installed2/pygmalion-studio.exe')
   dest=out/(v+'-'+name)
   env=dict(os.environ,LOCALAPPDATA=str(out/v),LIVE2D_DATA_DIR=str(out/(v+'-data')),PYTHONDONTWRITEBYTECODE="1")
   start=time.monotonic()
   process=subprocess.Popen([str(exe),'--audit-25d',str(src),str(dest)],env=env,creationflags=subprocess.CREATE_NO_WINDOW,stdout=subprocess.DEVNULL)
   p=psutil.Process(process.pid);peak=0
   while process.poll() is None:
    try:peak=max(peak,p.memory_info().private)
    except psutil.NoSuchProcess:break
    time.sleep(0.01)
   assert process.wait()==0
   finished=time.monotonic()
   result=json.loads((dest/'audit_25d_report.json').read_text(encoding='utf8'))
   n_inv=result['total_inverted_tris_across_all_42_frames'];assert v=='old' or n_inv==0
   assert result['xpbd_3600_nan_nodes']==0
   assert len(list(dest.glob('*.png')))==42
   results.append(dict(name=name,inverted=n_inv,version=v,pair=pair,private_peak_MiB=round(peak/1048576,1),s=round(finished-start,3),nine_ms=statistics.median(i["frame_ms"] for i in result["nine_dir"]),max_frame_ms=round(result["max_frame_ms_sw_512"],3)))
   print(results[-1],flush=True)
   (here/'bench.json').write_text(json.dumps(results,indent=2))
