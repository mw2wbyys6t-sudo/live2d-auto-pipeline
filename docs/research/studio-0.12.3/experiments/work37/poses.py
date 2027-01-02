import sys,os
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from segments import *
import pygame,live2d.v3 as sdk
from drivers.live2d_runtime.native import CubismModelSession
from drivers.live2d_runtime.probe_display import create_surface
from OpenGL import GL
cv2.setNumThreads(1)
pygame.display.init()
pygame.display.gl_set_attribute(pygame.GL_ALPHA_SIZE,8)
W,H=576,768
create_surface(pygame,(W,H));sdk.init();sdk.glInit()
def run(tag):
    root=w/'figures'/tag/'model'
    if tag=='Nona0':root=w/'ablate/currentLip2/build/model'
    if tag=='ref':root=w/'reference'
    path=next(root.glob('*.model3.json'))
    s=CubismModelSession(W,H)
    s.load_model(str(path))
    s.set_auto_blink(False);s.set_auto_breath(False);s.stop_all_motions();s.set_scale(.90)
    m=s._model
    def frame():
        GL.glClearColor(0.,0.,0.,0.);GL.glClear(GL.GL_COLOR_BUFFER_BIT)
        s.draw()
        data=GL.glReadPixels(0,0,W,H,GL.GL_RGBA,GL.GL_UNSIGNED_BYTE)
        return Image.frombytes("RGBa",(W,H),data).transpose(Image.Transpose.FLIP_TOP_BOTTOM).convert('RGBA')
    s.update(1/60)
    book=Image.new('RGB',(W*5,2*H),(45,49,65))
    attrs=set(s.parameter_ids)
    p=w/'figures'/tag/'frames';p.mkdir(exist_ok=True,parents=True)
    def save(i,a):
        a.save(p/(str(i)+'.png'))
        book.paste(a,((i%5)*W,(i//5)*H),a)
    poses=[{},dict(AngleX=-30,AngleY=-24,BodyAngleX=8,AngleZ=12,MouthOpenY=.65),dict(AngleX=30,AngleY=23,BodyAngleX=-7,AngleZ=-14,EyeROpen=.1),dict(EyeLOpen=0,EyeROpen=0,AngleY=-14,MouthForm=1,MouthOpenY=.73),dict(AngleX=0,AngleY=0)]
    for i,pose in enumerate(poses):
        for name in set().union(*(p.keys() for p in poses)):
            key="Param"+name
            if key in attrs:s.set_parameter(key,float(pose.get(name,1 if 'Eye' in name else 0)))
        save(i,frame())
    if tag!='ref':
        for group,indices in [('dance',[24,46,85]),('wave',[48,105])]:
            if not s.get_motions().get(group):
                print(tag,group,'unavailable')
                continue
            s.stop_all_motions();s.start_motion(group,0)
            for k in range(max(indices)+1):
                s.update(1/60)
                if k in indices:
                    i+=1;save(i,frame())
    book.thumbnail((1500,850));book.save(w/(tag+'-poses.jpg'),quality=95)
    print(tag, len(attrs), flush=True)
    del m,s
try:
 for tag in sys.argv[1:]:run(tag)
finally:
 sdk.dispose();pygame.display.quit()
