from pathlib import Path
import numpy as np,cv2,sys,json,zlib,struct
cv2.setNumThreads(1)
from PIL import Image
root=Path(__file__).resolve().parent
folder=root/sys.argv[1]
a=np.array(Image.open(folder/'18.png').convert("RGBA"))
l=sorted(cv2.connectedComponentsWithStats((a[:,:,3]>=128).astype(np.uint8))[2][1:].tolist(),key=lambda a:-a[-1])[1:]
x,y,w,h,p=l[0]
print(l, a[y,x])
Image.fromarray(a).crop((x-18,y-18,x+18,y+18)).resize((288,288),Image.Resampling.NEAREST).save(folder/'stray.png')
for part in ['thigh_R','thigh_L','clothes_bottom','calf_R']:
 img=np.asarray(Image.open(root/sys.argv[2]/f'layers/{part}.png').convert('RGBA'))
 m=img[:,:,3]>8
 n,ids,stats,centroid=cv2.connectedComponentsWithStats(m.astype(np.uint8))
 print(part,'max',sorted(stats[1:].tolist(),key=lambda a:-a[-1])[:8])
 x=img.shape[1]//2
 q=Image.fromarray(img).crop((200,500,400,680)).resize((400,360),Image.Resampling.NEAREST)
 q.save(folder/f'{part}.png')
