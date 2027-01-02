from pathlib import Path
import numpy as np,cv2,sys,json,zlib,struct
cv2.setNumThreads(1)
from PIL import Image
root=Path(__file__).resolve().parent
for d in sys.argv[1:]:
  with (root/d/'frames.bin').open('rb') as f:
   dist={}
   for i in range(612):
    data=f.read(struct.unpack('<I',f.read(4))[0])
    a=np.frombuffer(zlib.decompress(data),np.uint8).reshape(720,556,4)
    l=sorted(cv2.connectedComponentsWithStats((a[:,:,3]>=128).astype(np.uint8))[2][1:].tolist(),key=lambda a:-a[-1])[1:]
    for x,y,w,h,p in l:
     key=(int(y/50)*50,int(x/50)*50)
     if key not in dist:dist[key]=[p,1,i]
     else:
      dist[key][1]+=1
      if p>dist[key][0]:
       dist[key][0]=p;dist[key][2]=i
   print(sorted(dist.items(),key=lambda a:-a[1][0])[:20])
img=np.asarray(Image.open(root/'yunet/cutout.png').convert('RGBA'))
print('origbg', np.median(img[img[:,:,3]==0],axis=0))
for k in [(380,543),(371,540),(300,543),(253,639),(243,649),(377,534),(425,314),(365,315),(466,419),(231,315)]:print(k, img[k[1],k[0]])
for name in ['clothes_bottom','sock_L','sock_R','clothes_top','accessories','thigh_L','thigh_R']:
 mask=np.array(Image.open(root/f'yunet/layers/{name}.png'))[:,:,3]>8
 a,b,c,_=cv2.connectedComponentsWithStats(mask.astype(np.uint8))
 for j,stats in enumerate(c[1:]):
  if stats[4]<7:continue
  p=img[b==j+1]
  print(name,stats,np.median(p,axis=0),p[:,0].max(),p[:,0].min())
