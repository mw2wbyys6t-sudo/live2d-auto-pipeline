from pathlib import Path
import sys,json,zlib,struct,hashlib
from PIL import Image,ImageDraw
import numpy as np,cv2
cv2.setNumThreads(1)
root=Path(__file__).resolve().parent
ver=sys.argv[1]
def read(p):return json.loads(p.read_bytes())
report=read(root/ver/'build_deploy_report.json')
print('Report',report['layer_count'],report['binding_audit']['full_body'],report['dynamic_mesh_audit']['flipped_after'],report['cubism_runtime_ready'],report['layer_qa']['recompose_psnr_db'],report['layer_qa']['peel_test_max_exposed_hole_ratio'])
old=root.parent/'work35/Explorer'
new=root/(ver+'live')
dest=Image.new('RGB',(180*8,470),(68,70,89))
frames=[0,42,117,173,205,340,475,589]
stats={}
for j,folder in enumerate([old,new]):
 rows=read(folder/'data.json')
 assert len(rows)==612
 area=np.array([sum(z['fragments'])for z in rows])
 sizes=np.array([max([0]+z['fragments'])for z in rows])
 stats[folder.name]=dict(frames=len(rows),any=int((area>0).sum()),gt10=int((area>10).sum()),gt50=int((area>50).sum()),peak=int(area.max()),largest=int(sizes.max()),edge=sum(z['edge']for z in rows),peak_frames=[int(k) for k in area.argsort()[-5:]],right_angle=max(abs(z['params'].get('ParamArmRA',0)) for z in rows))
 with (folder/'frames.bin').open('rb') as fh:
  for i,z in enumerate(rows):
   size=struct.unpack('<I',fh.read(4))[0]
   if i not in frames and i not in stats[folder.name]['peak_frames']:
    fh.seek(size,1);continue
   a=np.frombuffer(zlib.decompress(fh.read(size)),np.uint8).reshape(720,556,4)
   if i in frames:
    pic=Image.fromarray(a);pic.thumbnail((180,230))
    ox=180*frames.index(i);oy=235*j
    dest.paste(pic,(ox,oy),pic)
    ImageDraw.Draw(dest).text((ox+2,oy+2),str(i)+' / '+str(area[i]))
   if i in stats[folder.name]['peak_frames']:
    cc=sorted(cv2.connectedComponentsWithStats((a[...,3]>=128).astype('uint8'))[2][1:].tolist(),key=lambda t:-t[4])[1:]
    stats[folder.name]['cc_'+str(i)]=cc
    if i==area.argmax():Image.fromarray(a).save(root/(folder.name+'-peak.png'))
 print({k:v for k,v in stats[folder.name].items()if not k.startswith('cc_')})
for clip in ['dance','wave']:
 a=next((root.parent/'work35/reach-check/explorer-compiled/model/motions').glob('*_'+clip+'_00.motion3.json'))
 b=next((root/ver/'model/motions').glob('*_'+clip+'_00.motion3.json'))
 stats[clip]=dict(old=hashlib.sha256(a.read_bytes()).hexdigest(),new=hashlib.sha256(b.read_bytes()).hexdigest(),identical=a.read_bytes()==b.read_bytes())
 print(clip,stats[clip]['identical'])
dest.save(root/(ver+'-compare.png'))
dest.thumbnail((940,430));dest.save(root/(ver+'-mini.png'))
(root/(ver+'-stats.json')).write_text(json.dumps(stats,indent=2),'utf8')
