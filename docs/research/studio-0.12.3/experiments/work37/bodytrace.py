import sys,os
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from segments import *
import inspect
def track_return(frame,event,arg):
 if frame.f_code.co_name=="_leg_pair" and event=="return":
  print(frame.f_lineno,{key:(str(a)[:95] if not isinstance(a,np.ndarray) else (a.tolist() if a.size<8 else (a.shape,a.min(),a.max()))) for key,a in frame.f_locals.items() if key in ("width","height","cx0","start","starts","ydrop","hem","change","length","main","sy","sx","j","ref","top","bottom","gap","palette","reach")})
 return track_return
sys.settrace(track_return)
from core.segment_engine.figure_fusion import _mask,_leg_pair,_bare_arms,figure_head
for tag in sys.argv[1:]:
 p=w/(tag+'-cut.png')
 if not p.exists():analyze(w/(tag+'.png'),tag)
 a=np.array(Image.open(p));rgb=a[:,:,:3];base=dict(np.load(w/(tag+'-base.npz')))
 fg=_mask(base,base,a[:,:,3]>10)&(a[:,:,3]>8)
 box=json.loads((w/(tag+'-sem.json')).read_text())['info']
 top,bottom=np.flatnonzero(fg.any(1))[[0,-1]]
 lab=cv2.cvtColor(rgb,cv2.COLOR_RGB2LAB)
 head=figure_head.locate(rgb,fg)
 print(tag,'head',head and (head['x'],head['d'],head['chin']))
 if not head:continue
 cx,d,jaw=head["x"],head["d"],head["chin"]
 r=figure_head.regions(head,rgb,fg);free=fg&~_mask(r,r,fg)
 legs=_leg_pair(fg,lab,box,cx,int(top),int(bottom))
 print('legs',legs and (legs[0].sum(),legs[1].sum(),legs[2:]))
 if not legs:legs=(0,0,413)
 start=legs[2]; y,x=np.ogrid[:fg.shape[0],:fg.shape[1]]
 zone=np.arange(round(jaw+.24*(start-jaw)),round(jaw+.68*(start-jaw)))
 core=(abs(x-cx)<.52*d)&fg
 col=np.array([np.median(lab[j,core[j]],axis=0) if core[j].any() else [0]*3 for j in zone])
 radius=max(3,round(.12*d));delta=np.linalg.norm(col[2*radius:]-col[:-2*radius],axis=1)
 waist=int(zone[radius+delta.argmax()])
 print('waist',waist,delta.max(),[(int(z),col[i].astype(int).tolist()) for i,z in enumerate(zone) if i%10==0])
 for threshold in (24,45):
  skin=np.median(lab[r['face']],axis=0)
  band=(y>jaw+.46*d)&(y<min(start,waist+1.25*d))
  hints=band&free&(np.linalg.norm(lab.astype(np.float32)-skin,axis=2)<threshold)
  for direction in [-1,1]:
   outer=(x-cx)*direction
   close=cv2.morphologyEx(np.uint8(hints&(outer>.46*d)&(outer<2.15*d)),cv2.MORPH_CLOSE,np.ones((3,3),np.uint8))
   print('arms',threshold,direction,cv2.connectedComponentsWithStats(close)[2][1:].tolist()[:7])
 link=_bare_arms(rgb,lab,r,free,jaw,d,cx,waist,start)
 print('pred',link and [int(z.sum()) for z in link])
