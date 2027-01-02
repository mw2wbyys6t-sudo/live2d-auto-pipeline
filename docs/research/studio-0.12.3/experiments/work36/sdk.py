import os,sys
from pathlib import Path
sys.path.insert(0,str(Path.cwd()))
import live2d.v3 as sdk, pygame,numpy as np
from drivers.live2d_runtime.native import CubismModelSession
from drivers.live2d_runtime.probe_display import create_surface
from OpenGL import GL
import cv2
w,h=556,720
pygame.display.init()
pygame.display.gl_set_attribute(pygame.GL_ALPHA_SIZE,8)
create_surface(pygame,(w,h));sdk.init();sdk.glInit()
s=CubismModelSession(w,h)
s.load_model(sys.argv[1])
m=s._model
print('SDK', [k for k in dir(m) if 'Part' in k or 'Drawable' in k or 'Hit' in k or 'Position' in k])
print('parts',m.GetPartIds()[:50])
if hasattr(m,'GetDrawableIds'):print(m.GetDrawableIds()[:50])
s.set_auto_blink(False);s.set_auto_breath(False);s.stop_all_motions();s.set_scale(.82)
m.SetOffset(-.04,-.02)
GL.glViewport(0,0,w,h)
s.start_motion("dance",0)
for i in range(121):
 s.update(1/60)
 GL.glClearColor(0.,0.,0.,0.)
 GL.glClear(GL.GL_COLOR_BUFFER_BIT)
 s.draw()
 if i in [0,99,117]:
  im=np.frombuffer(GL.glReadPixels(0,0,w,h,GL.GL_RGBA,GL.GL_UNSIGNED_BYTE),np.uint8).reshape(h,w,4)[::-1]
  _,lab,stats,centers=cv2.connectedComponentsWithStats((im[:,:,3]>=128).astype('uint8'))
  for l in np.argsort(-stats[1:,4])[:4]+1:
   mask=lab==l
   y,x=np.unravel_index(cv2.distanceTransform(mask.astype('uint8'),cv2.DIST_L2,3).argmax(),mask.shape)
   print(i,stats[l],x,y,m.HitPart(float(x),float(y),False) if hasattr(m, 'HitPart') else '')
s.close();sdk.glRelease();sdk.dispose();pygame.display.quit()
