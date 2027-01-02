from pathlib import Path
import sys,runpy,json,io,os
from PIL import ImageDraw,Image
sys.path.insert(0,str(Path.cwd()))
from core.optional_runtime import activate
activate('diffusion')
from core.image_gen import studio_edit
old=studio_edit.Edit.prepare
def frame(data,size):
 e=old(data,size)
 w,h=size
 e.mask=Image.new('L',(w,h),0)
 d=ImageDraw.Draw(e.mask)
 def side(t,half):return [(w*(.5-half),t*h),(w*(.5+half),t*h)]
 a=[side(t,s) for t,s in ((.065,.108),(.11,.192),(.2,.211),(.28,.29),(.54,.327),(.73,.266),(.87,.205),(.94,.22))]
 d.polygon([r for l,r in a]+[l for l,r in reversed(a)],fill=255)
 return e
studio_edit.Edit.prepare=staticmethod(frame)
runpy.run_path('core/image_gen/studio_art.py',run_name="__main__")
