import sys,os
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from segments import *
from PIL import Image
import numpy as np,cv2
from core.utils.image_utils import cutout_by_silhouette
from scripts.studio_segment_52 import _remove_enclosed_bg_pockets
for tag in ('guide-detail','atlas02','courier06'):
 im=Image.open(w/(tag+'.png'));cut=cutout_by_silhouette(im);a=np.asarray(cut);b=np.asarray(_remove_enclosed_bg_pockets(cut)[0])
 m=(a[:,:,3]>0)&(b[:,:,3]==0)
 n,labels,st,ctr=cv2.connectedComponentsWithStats(m.astype('uint8'),connectivity=4)
 print(tag,'candidates')
 for k in range(1,n):
  rect=st[k];x,y,ww,hh,area=rect;obj=labels==k
  idx=cv2.distanceTransform((a[:,:,3]>8).astype('uint8'),cv2.DIST_L2,5)[obj]
  print(list(map(int,st[k])),idx.min(),np.percentile(idx,75),a[obj,:3].mean(0).astype(int))
