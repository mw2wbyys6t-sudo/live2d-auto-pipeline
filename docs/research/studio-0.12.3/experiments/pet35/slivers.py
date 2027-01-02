from pathlib import Path
from PIL import Image
import numpy as np,cv2
cv2.setNumThreads(1)
out=Path(__file__).resolve().parent
layers=out.parent/'pet34/current-mascot/layers'
for src in ['clothes_bottom','clothes_top','waistband','accessories','skirt_hem_L','arm_upper_R']:
 im=np.asarray(Image.open(layers/(src+'.png')))
 a=im[:,:,3]>0
 n,l,st,c=cv2.connectedComponentsWithStats(a.astype(np.uint8))
 print(src,sorted(st[1:].tolist(),key=lambda s:s[4],reverse=True)[:30])
for x,y in [(976,360),(1206,335)]:
 print('crop',x,y)
 for name in ['arm_lower_R','arm_upper_R','arm_upper_L','arm_lower_L','clothes_top','clothes_bottom','accessories','waistband','skirt_inner']:
  a=np.asarray(Image.open(layers/(name+'.png')))[y-34:y+34,x-24:x+24,3]>0
  if a.any():print(name,'blocks',[(X+x-24,Y+y-34,W,H,N)for X,Y,W,H,N in cv2.connectedComponentsWithStats(a.astype('uint8'))[2][1:].tolist()][:10])
