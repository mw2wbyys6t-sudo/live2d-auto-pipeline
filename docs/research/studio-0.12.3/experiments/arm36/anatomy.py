from pathlib import Path
import numpy as np,cv2,sys,json
cv2.setNumThreads(1)
from PIL import Image
root=Path(__file__).resolve().parent
img=np.asarray(Image.open(root/'yunet/cutout.png').convert('RGBA'))
for source in sys.argv[1:]:
 doc=json.loads((root/source/'layers/layers.json').read_bytes())
 composite=Image.new('RGBA',(img.shape[1],img.shape[0]))
 for layer in doc['layers']:
  if not layer['visible']:continue
  name=layer['name']
  p=Image.open(root/source/'layers'/layer['file']).convert('RGBA')
  composite.alpha_composite(p)
  mask=np.asarray(p)[:,:,3]>8
  stats=sorted(cv2.connectedComponentsWithStats(mask.astype(np.uint8))[2][1:].tolist(),key=lambda a:-a[-1])
  if name.startswith(('arm','hand','clothes','skirt','hair_back','waist','access','thigh','sock')):
   print(name,stats[:4], 'skin overdraw',np.count_nonzero(mask&(np.max(np.abs(np.asarray(p).astype(np.int16)[:,:,:3]-img[:,:,:3]),axis=2)>30)))
 over=np.asarray(composite)
 holes=(over[:,:,3]<32)&(img[:,:,3]>128)
 diff=(np.max(np.abs(over.astype(np.int16)[:,:,:3]-img[:,:,:3]),axis=2)>30)&(over[:,:,3]>32)&(img[:,:,3]>128)
 for name,mask in [('holes',holes),('diff',diff)]:
  print(name,mask.sum(),sorted(cv2.connectedComponentsWithStats(mask.astype(np.uint8))[2][1:].tolist(),key=lambda a:-a[-1])[:10])
 check=np.array(composite)
 check[holes]=[255,0,0,255];check[diff]=[0,255,0,255]
 Image.fromarray(check).crop((130,172,510,550)).resize((760,756)).save(root/source/'diff.png')
