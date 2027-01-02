import sys,os,json,time
from pathlib import Path
w=Path(__file__).resolve().parent
app=Path.cwd()
sys.path.insert(0,str(app))
os.environ["LIVE2D_MODELS_DIR"]=str(w/'stage/models')
from PIL import Image,ImageDraw
import numpy as np, cv2
from scripts.studio_segment_52 import _ensure_transparent_foreground
from core.segment_engine.semantic import SemanticSegmenter
from core.segment_engine.self_split import SelfSplitSegmenter
def sheet(parts,img,target):
 files=[(k,v) for k,v in parts.items() if v.any()];h=141;ww=122
 book=Image.new('RGB',(ww*6,h*((len(files)+5)//6)),(36,42,63));draw=ImageDraw.Draw(book)
 a=np.array(img.convert("RGBA"))
 for i,(key,mask) in enumerate(files):
  a[:,:,3]=np.uint8(mask)*255
  im=Image.fromarray(a)
  box=im.getbbox()
  if box: im=im.crop(box)
  im.thumbnail((ww-5,h-27))
  x,y=ww*(i%6),h*(i//6)
  book.paste(im,(x+(ww-im.width)//2,y+14),im)
  draw.text((x+1,y+1),key,fill=(244,240,254))
  if box: draw.text((x+2,y+h-14),','.join(str(i) for i in box),fill=(151,163,182))
 book.save(target)
def analyze(src,k):
 info={}
 im=Image.open(src).convert("RGBA")
 im.thumbnail((1152,1152))
 img,_=_ensure_transparent_foreground(im,evidence=info)
 for segmenter,tag in [(SelfSplitSegmenter(),"base"),(SemanticSegmenter("cpu","isnet"),"sem")]:
  before=time.perf_counter()
  segmenter._request_detail="standard"
  p=segmenter.segment(img)
  rep=getattr(segmenter,"_parsing",getattr(segmenter,"last_report",None))
  j={'anchor':str(getattr(segmenter,'_anchors',None)),'info':rep,'fg':info,'source':str(src)}
  print(k,tag,round(time.perf_counter()-before,2),str(j)[:350],flush=True)
  prefix=k+'-'+tag
  (w/(prefix+'.json')).write_text(json.dumps(j,default=str,indent=2),'utf8')
  np.savez_compressed(w/(prefix+'.npz'),**p)
  sheet(p,img,w/(prefix+'.png'))
 img.save(w/(k+'-cut.png'))
if __name__=='__main__':
 for k in sys.argv[1:]:
  if k in ('Nona','Explorer','Mascot','Demo'):
   src=Path(json.loads((w.parent/'work36/reach-check'/({'Nona':'complete'}.get(k,k.lower()+'-compiled'))/'build_deploy_report.json').read_text('utf8'))['input_image'])
  else:src=w/(k+'.png')
  analyze(src,k)
