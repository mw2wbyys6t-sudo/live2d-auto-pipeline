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
result={}
try:
 for who,file in [('Nona',w/'ablate/currentRelease/build/model/Nona.model3.json'),("reference",next((w/'reference').rglob("*.model3.json")))]:
  s=CubismRenderer(650,850);s.load_model(str(file))
  ids={}
  for i,k in enumerate(s.parameter_ids):
   p=s._model.GetParameter(i)
   if i==0:print(who,[a for a in dir(p) if not a.startswith('_')])
   ids[k]=[float(p.min),float(p.max),float(s._model.GetParameterValue(i))]
  result[who]=ids
  print(who,len(ids),{k:v for k,v in ids.items() if any(word in k.lower() for word in ['mouth','vowel','lip','jaw'])})
  s._model.SetScale(.86)
  for idx,jaw in enumerate([0.,1.,1.,0.,0.]):
   GL.glClearColor(0.,0.,0.,0.);GL.glClear(GL.GL_COLOR_BUFFER_BIT)
   s.draw({'ParamMouthOpenY':jaw,'ParamEyeLOpen':1.,'ParamEyeROpen':1.})
   data=GL.glReadPixels(0,0,650,850,GL.GL_RGBA,GL.GL_UNSIGNED_BYTE)
   img=Image.frombytes("RGBa",(650,850),data).transpose(Image.Transpose.FLIP_TOP_BOTTOM).convert('RGBA')
   img.save(w/'voice0'/f'{who}-{idx}.png')
  s.close()
 (w/'voice0/ids.json').write_text(json.dumps(result,ensure_ascii=False),'utf8')
finally:
 sdk.glRelease();sdk.dispose();pygame.display.quit()
