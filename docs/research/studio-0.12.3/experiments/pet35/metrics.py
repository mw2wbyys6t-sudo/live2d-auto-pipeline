from pathlib import Path
import sys,json,cv2,numpy as np
from PIL import Image
cv2.setNumThreads(1)
out=Path(__file__).resolve().parent
layers=out.parent/'pet34/current-mascot/layers'
if len(sys.argv)==1:
 def mask(n):return np.asarray(Image.open(layers/(n+'.png')))[:,:,3]>128
 cols=['arm_upper_R','clothes_top','arm_upper_L','arm_lower_L','clothes_bottom','accessories']
 imgs={name:mask(name) for name in cols}
 for side in ('L','R'):
    a=imgs['arm_upper_'+side]; b=imgs['clothes_top']
    y,x=np.nonzero(a&b)
    print(side,'overlap',len(x),*[f(arr) for arr in (x,y) for f in (np.min,np.median,np.max)] if len(x) else [])
 def ranges(a):
    edges=np.where(np.diff(np.r_[0,a,0]))[0]
    return ','.join('%d–%d'%(i,j) for i,j in edges.reshape(-1,2) if j-i>2)
 print(*cols)
 for row in range(245,366,5):print(row,*[ranges(imgs[n][row]) or '-' for n in cols])
for label in sys.argv[1:]:
 d=json.loads((out/label/'data.json').read_bytes())
 print('total',label,sum(r['isolated'] for r in d),max(r['isolated'] for r in d))
 for r in d[::6]:print(r['i'],round(r['params']['ParamArmRA'],1),round(r['params']['ParamArmLA'],1),r['isolated'], r['shape'][:4])
