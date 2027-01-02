from pathlib import Path
import json,sys
w=Path(__file__).resolve().parent
sys.path.insert(0,str(Path.cwd()))
import pygame,live2d.v3 as sdk
from drivers.live2d_runtime.native import CubismRenderer
from drivers.live2d_runtime.probe_display import create_surface
from OpenGL import GL
import numpy as np
from PIL import Image
pygame.display.init()
pygame.display.gl_set_attribute(pygame.GL_ALPHA_SIZE,8)
create_surface(pygame,(650,850));sdk.init();sdk.glInit()
out=Image.new('RGB',(1280,480))
label=sys.argv[1] if len(sys.argv)>1 else 'currentLip2'
try:
 for row,folder in enumerate(['currentRelease',label,'reference']):
  file=next((w/'reference').rglob('*.model3.json')) if row==2 else w/'ablate'/folder/'build/model/Nona.model3.json'
  s=CubismRenderer(650,850);s.load_model(str(file))
  m=s._model;m.SetScale(.86);m.Update()
  for i,(jaw,form,size) in enumerate([(0,0,0),(.12,0,0),(.26,0,0),(.6,0,0),(1,0,0),(.7,1,.6),(.7,-.5,-.7),(0,0,0)]):
   GL.glClearColor(0.,0.,0.,0.);GL.glClear(GL.GL_COLOR_BUFFER_BIT)
   for name,v in [('ParamMouthOpenY',jaw),('ParamMouthForm',form),('ParamMouthSize' if row<2 else 'MouthPuckerWiden',size)]:
    s.set_parameter(name,v)
   m.Draw()
   data=GL.glReadPixels(0,0,650,850,GL.GL_RGBA,GL.GL_UNSIGNED_BYTE)
   img=Image.frombytes("RGBa",(650,850),data).transpose(Image.Transpose.FLIP_TOP_BOTTOM).convert('RGBA')
   x,y=((331,176) if row<2 else (325,228))
   out.paste(img.crop((x-20,y-20,x+20,y+20)).resize((160,160),3),(i*160,row*160))
  s.close()
 out.save(w/'voice0'/('probe-'+label+'.png'))
finally:
 sdk.glRelease();sdk.dispose();pygame.display.quit()
