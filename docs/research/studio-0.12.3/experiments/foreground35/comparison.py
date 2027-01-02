from pathlib import Path
import json, sys, os, time, gc
sys.path.insert(0,str(Path.cwd()))
import numpy as np
from PIL import Image, ImageDraw
import cv2
cv2.setNumThreads(1)
r=Path('../acceptance/foreground35')
cases={'mascot':'native/studio/assets/mascot.png','demo':'docs/assets/demo_input.png','nona':'docs/assets/demos/nona_input.png','ranger':'../acceptance/patch33/ranger.png','aviator':'../acceptance/patch33/aviator.png','private':'../acceptance/reference-024-psd/automatic-rest.png'}
def load(p):return json.loads(p.read_text('utf8'))
def save(p,d):p.write_text(json.dumps(d,ensure_ascii=False,indent=2),encoding='utf8')

cases['merged']=r/'merged-input.png'
cases.update(patch=r.parent/'art34/patch.png',clean=r.parent/'work34/clean.png',explorer=r.parent/'work34/explorer.png',merged=r.parent/'layers034/merged-input.png')
from scripts.studio_build_deploy import run_layer_qa
results={}
board=Image.new('RGB',(320*4,502*2),(125,126,126));draw=ImageDraw.Draw(board)
def source_stack(path):
 d=load(path/'layers.json')
 frame=Image.new('RGBA',(320,480))
 for e in d['layers']:
  if not e.get('visible',True):continue
  im=Image.open(path/e['file']).convert('RGBA')
  opacity=e.get('opacity',255)
  if opacity!=255:im.putalpha(im.getchannel('A').point(lambda x:x*opacity//255))
  frame.alpha_composite(im)
 return frame
for i,k in enumerate(('ranger','patch')):
 root=r/(k+'-build')
 d=root/'layers'
 report=load(root/'build_deploy_report.json')
 earlier=r.parent/'layers034/after/ranger' if k=='ranger' else r.parent/'art34/patch-compiled/layers'
 old=source_stack(earlier)
 new=source_stack(d)
 assert load(d/'layers.json')['foreground']==load(d/'summary.json')['foreground']==report['foreground']
 assert report['binding_audit']['source_review_required'] and not report['binding_audit']['full_body']
 assert report['foreground']['clipped_edges']==['bottom','left']
 names=[e['name'] for e in load(d/'layers.json')['layers']]
 assert not any(n.startswith(('tail','boot','footwear','legwear','sock','hand')) for n in names)
 old16=run_layer_qa(earlier,None,16);new16=run_layer_qa(d,None,16)
 old10=run_layer_qa(earlier,None,10);new10=run_layer_qa(d,None,10)
 def measure(f):
  q=np.array(f.getchannel('A'))>8
  return dict(pixels=int(q.sum()),clear_background=int(q[:,125:].sum()),coat_core=int(q[225:465,19:77].sum()))
 print(k,'old scene vs current',measure(old),measure(new))
 print(k,'peel',old16['peel_test_max_exposed_hole_ratio'],new16['peel_test_max_exposed_hole_ratio'],old10['peel_test_max_exposed_hole_ratio'],new10['peel_test_max_exposed_hole_ratio'])
 b=report['binding_audit'];m=report['dynamic_mesh_audit']
 print(k,report['layer_count'],report['total_vertices'],report['total_triangles'],report['cubism_runtime_ready'],b['weighted_vertex_count'],b['vertex_count'],b['compiled_deformer_count'],m['flipped_before'],m['flipped_after'],m['passed'])
 results[k]=dict(earlier=earlier.as_posix(),current=d.as_posix(),before=measure(old),after=measure(new),old16=old16,new16=new16,old10=old10,new10=new10)
 for j,(label,im) in enumerate([('source',Image.open(cases[k]).convert('RGBA')),('0.12 layers',old),('new cutout',Image.open(r/'after'/k/'cutout.png').convert('RGBA')),('new layers',new)]):
  x,y=320*j,502*i
  board.paste(im,(x,y+22),im);draw.text((x+5,y+3),k+'   '+label)
board.save(r/'comparison.png')
save(r/'comparison.json',results)
