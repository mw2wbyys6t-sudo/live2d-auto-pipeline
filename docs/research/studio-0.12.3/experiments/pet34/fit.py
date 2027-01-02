from pathlib import Path
import os,sys
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root.parent/'studio-main'))
from drivers.desktop_pet.native_window import NativePetWindow
from drivers.live2d_runtime.native import CubismRenderer
import live2d.v3 as sdk
import numpy as np
import ctypes
from PIL import Image
w=NativePetWindow(400,500)
w.show()
sdk.init();sdk.glInit()
r=CubismRenderer(400,500)
r.load_model(str(root/'patch33/release-check/mascot-compiled/model/mascot.model3.json'))
r._model.Update()
for i,(s,x,y) in enumerate([(1,0,0),(.4,0,0),(.4,.1,.1),(.9,-.7,0),(.9,-.65,0)]):
 r._model.SetScale(s);r._model.SetOffset(x,y)
 w.clear();r._model.Draw()
 w._gl.glReadPixels(0,0,w.width,w.height,w._gl.GL_BGRA,w._gl.GL_UNSIGNED_BYTE,ctypes.byref(w._read_buf))
 im=Image.fromarray(w._read_np[::-1][...,[2,1,0,3]])
 im.save(root/f'pet34/fit{i}.png')
 print(s,x,y,im.getbbox())
r.close();sdk.glRelease();sdk.dispose();w.close()
