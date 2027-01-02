import sys,os
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from segments import *
from segments import _ensure_transparent_foreground
for tag in ('guide-detail','atlas02','courier06','guide03','violet07'):
 p=w/(tag+'.png')
 if not p.exists():continue
 info={};src=Image.open(p);cut,_=_ensure_transparent_foreground(src,evidence=info)
 a=np.asarray(cut);aa=a[:,:,3]
 old=w/(tag+'-cut.png')
 if old.is_file():
  o=np.asarray(Image.open(old))
  for data in [o,a]:
   # brightness on the inner side of a one pixel exterior ring
   alpha=data[:,:,3]>8
   border=(cv2.erode(alpha.astype('uint8'),np.ones((3,3),'uint8'))==0) & alpha
   print(tag,int(np.count_nonzero(border&(data[:,:,:3].min(2)>209))),np.round(np.sum(data[border,:3].mean(1)*data[border,3]/255)/border.sum(),3), (data[320:356,290:324,3]>8).sum())
 cut.save(w/(tag+'-refine.png'))
 preview=Image.new('RGB',src.size,(35,39,58));preview.paste(cut,(0,0),cut);preview.save(w/(tag+'-matte.png'))
 print(tag,info.get('matte'))
