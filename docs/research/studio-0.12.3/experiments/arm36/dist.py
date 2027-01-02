import numpy as np,cv2,sys,json
from pathlib import Path
from PIL import Image
cv2.setNumThreads(1)
root=Path(__file__).resolve().parent
folder=root/sys.argv[1]
layers=folder/'layers'
img=np.asarray(Image.open(folder/'cutout.png').convert("RGBA"))
rgb=img[:,:,:3]; fg=img[:,:,3]>8
def layer(name):
 p=layers/(name+'.png')
 if not p.exists():return np.zeros(fg.shape,bool)
 return np.asarray(Image.open(p).convert("RGBA"))[:,:,3]>32
def info(name, mask):
 n,l,stats,ctr=cv2.connectedComponentsWithStats(mask.astype(np.uint8))
 print(name, 'pixels',int(mask.sum()), 'stats', sorted(stats[1:].tolist(),key=lambda a:-a[-1])[:4])
 return l
info('fg',fg)
face=layer('face')
cr=cv2.cvtColor(rgb,cv2.COLOR_RGB2YCrCb).astype(np.int16)
print('skin ref',np.median(cr[face],axis=0),'hair',np.median(cr[layer('hair_front')],axis=0))
t=np.median(cr[face],axis=0)
skin=(np.linalg.norm(cr[:,:,1:]-t[1:],axis=2)<19)&(cr[:,:,1]>137)&(cr[:,:,0]>t[0]*.61)&fg
info('skin',skin)
m=cv2.morphologyEx(skin.astype(np.uint8),cv2.MORPH_CLOSE,cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(5,5)))>0
info('closed',m)
for name in ('clothes_top','clothes_bottom','arm_upper_R','arm_lower_R','cuff_R','hand_R','waistband','skirt_inner','hair_back','accessories'):info(name,layer(name))
def ext(v):
 indices=np.flatnonzero(np.diff(np.r_[0,v,0]))
 return ','.join('%d-%d'%(l,r)for l,r in indices.reshape(-1,2) if r-l>=2) or '-'
hair_target=np.median(cr[layer('hair_front')],axis=0)
hair=(np.linalg.norm(cr[:,:,1:]-hair_target[1:],axis=2)<16)&(cr[:,:,0]>t[0]*.35)&fg
print('y fg skin hair upper lower shirt skirt')
for y in range(190,541,10):
 print(y,*[ext(v[y,:300]) for v in [fg,m,hair,layer('arm_upper_R'),layer('arm_lower_R'),layer('clothes_top'),layer('clothes_bottom')]])
p=img.copy();p[~fg]=0
Image.fromarray(p).save(folder/'alpha.png')
