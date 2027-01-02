import sys,os
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from segments import *
from core.segment_engine.head_parse import _model
def run(tag):
 source=Image.open(w/(tag+'-cut.png')).convert('RGBA')
 a=np.array(source)
 mask=a[:,:,3]>112
 yy,xx=np.where(mask)
 y0=yy.min();x0=int(np.median(xx[yy < y0+.15*np.ptp(yy)]))
 side=int(np.ptp(yy)*.46)
 net=_model()
 sheet=Image.new('RGB',(768,256))
 result=[]
 for j, k in enumerate([1.,.8,.61]):
  sz=int(side*k)
  x=max(0,x0-sz//2);y=max(0,y0-int(.05*sz))
  sl=np.s_[y:y+sz,x:x+sz]
  rgb=np.where(mask[sl][...,None],a[sl][:,:,:3],245).astype('uint8')
  data=cv2.resize(rgb,(512,512)).astype('float32')/255.
  p=net.run(['probabilities'],{'pixel_values':data.transpose((2,0,1))[None]})[0][0]
  lbl=p.argmax(0)
  tmp=cv2.resize(lbl.astype(np.uint8),(sz,sz),interpolation=cv2.INTER_NEAREST)
  yx=np.mgrid[:sz,:sz]
  info=[]
  for cat in range(1,7):
   comps=cv2.connectedComponentsWithStats((tmp==cat).astype(np.uint8))[2][1:]
   info.append((cat, [[int(i[0]+x),int(i[1]+y),int(i[2]),int(i[3]),int(i[4])] for i in sorted(comps,key=lambda i:-i[4])[:3] if i[4]>5]))
  result.append(info)
  lut=np.uint8([[45,50,71],[116,81,160],[251,189,35],[231,95,134],[121,187,225],[102,182,170],[174,114,86]])
  overlay=(.61*lut[tmp]+.39*cv2.resize(rgb,(sz,sz))).astype(np.uint8)
  sheet.paste(Image.fromarray(overlay).resize((256,256)),(j*256,0))
 sheet.save(w/(tag+'-head.png'))
 (w/(tag+'-head.json')).write_text(json.dumps(result))
 print(tag,result[0],flush=True)
for tag in sys.argv[1:]:
 if not (w/(tag+'-cut.png')).exists(): analyze(w/(tag+'.png'),tag)
 run(tag)
