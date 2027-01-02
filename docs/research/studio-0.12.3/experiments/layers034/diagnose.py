from pathlib import Path
import json, sys, os, time, gc
sys.path.insert(0,str(Path.cwd()))
import numpy as np
from PIL import Image, ImageDraw
import cv2
cv2.setNumThreads(1)
r=Path('../acceptance/layers034')
cases={'mascot':'native/studio/assets/mascot.png','demo':'docs/assets/demo_input.png','nona':'docs/assets/demos/nona_input.png','ranger':'../acceptance/patch33/ranger.png','aviator':'../acceptance/patch33/aviator.png','private':'../acceptance/reference-024-psd/automatic-rest.png'}
def load(p):return json.loads(p.read_text('utf8'))
def save(p,d):p.write_text(json.dumps(d,ensure_ascii=False,indent=2),encoding='utf8')

cases['merged']=r/'merged-input.png'
from collections import defaultdict
from PIL import ImageChops
def offset(a,dx,dy=0):
    b=Image.new('RGBA',a.size)
    b.paste(a,(dx,dy));return b
def split_rois(d,roi,func):
    info=load(d/'layers.json')
    w,h=roi[2]-roi[0],roi[3]-roi[1]
    out=defaultdict(lambda:Image.new('RGBA',(w,h)))
    for layer in info['layers']:
        if not layer['visible']:continue
        key=func(layer['name'])
        with Image.open(d/layer['file']) as src:im=src.convert('RGBA').crop(roi)
        if layer['opacity']!=255: im.putalpha(im.getchannel("A").point(lambda x:x*layer['opacity']//255))
        out[key].alpha_composite(im)
        out['stack'].alpha_composite(im)
    return out
def alpha(a):return np.asarray(a.getchannel('A'))>128
def sheet(rows,fn,scale=2):
    w,h=rows[0][0].size
    im=Image.new('RGB',(w*len(rows[0]),h*len(rows)),(126,139,142))
    for i,row in enumerate(rows):
        for j,a in enumerate(row):
            im.paste(a,(w*j,h*i),a)
    im.resize((im.width*scale,im.height*scale),Image.Resampling.NEAREST).save(r/fn)
def ver(k,v):return r/('lined' if v=='after' and (r/'lined'/k/'qa.json').is_file() else v)/k
def head(n):
    if n.startswith(('hair_back','neck')):return 'rear'
    if n.startswith(('face','eyes','mouth','iris','irides','eye','brow','nose','lip','hair_front','hair_side','cheek','tear','teeth')):return 'head'
    return 'body'
def leg(n):
    if n=='skirt_side':return 'lining'
    if n.startswith(('thigh','calf','leg','boot','shoe','stocking','sock','footwear')):return 'leg'
    return 'body'
metrics={}
for k,roi in [('nona',(180,38,330,190)),('demo',(210,90,400,270)),('merged',(139,132,355,360)),('mascot',(968,57,1234,323)),('ranger',(0,86,166,270)),('aviator',(45,115,264,320)),('private',(139,132,355,360))]:
    rows=[]
    metrics[k]={}
    for v in ('before','after'):
        d=ver(k,v)
        qa=load(d/'qa.json')
        info=metrics[k][v]={name:qa.get(name) for name in ('layer_count','recompose_psnr_db','peel_test_max_exposed_hole_ratio','coverage_ratio','contract_passed','seconds')}
        layers=split_rois(d,roi,head)
        rear,headart=layers['rear'],layers['head']
        base=Image.alpha_composite(rear,layers['body'])
        lum=np.asarray(rear)[...,:3].mean(axis=2)
        exposed=np.zeros(lum.shape,bool)
        row=[layers['stack'],rear]
        for dx in (-16,16):
            translated=offset(headart,dx)
            new=alpha(rear)&alpha(headart)&~alpha(translated)&~alpha(layers['body'])
            exposed|=new
            row.append(Image.alpha_composite(base,translated))
        info.update(reveal_pixels=int(exposed.sum()), dark_reveal=int((exposed&(lum<34)).sum()))
        rows.append(row)
    if k!='private':sheet(rows,k+'-reveal.png',1 if k=='mascot' else 2)
    print(k,[(t['layer_count'],t['recompose_psnr_db'],t['peel_test_max_exposed_hole_ratio'],t['reveal_pixels'],t['dark_reveal'],t['contract_passed']) for t in metrics[k].values()])
rows=[];hems=[]
roi=(917,718,1328,972)
reference=alpha(Image.open(ver('mascot','after')/'cutout.png').convert('RGBA').crop(roi));reference[:55]=False
for v in ('before','after'):
    d=ver('mascot',v)
    q=split_rois(d,roi,leg)
    row=[q['stack'],q['body']]
    stationary=np.zeros_like(reference)
    for dx in (-28,28):
        shifted=offset(q['leg'],dx)
        moved=Image.alpha_composite(q['body'],shifted)
        uncovered=reference&~alpha(offset(Image.open(ver('mascot','after')/'cutout.png').convert('RGBA').crop(roi),dx))
        stationary|=uncovered&alpha(q['body'])&~alpha(shifted)
        row.append(moved)
    metrics['mascot'][v]['boot_ghost_px']=int(stationary.sum())
    print(v,'ghost',stationary.sum())
    rows.append(row)
    q=split_rois(d,(962,417,1226,560),leg)
    still=Image.alpha_composite(q['lining'],q['body'])
    moved=Image.alpha_composite(Image.alpha_composite(q['lining'],offset(q['leg'],14,5)),q['body'])
    recovered=(alpha(q['stack']) & ~alpha(Image.alpha_composite(offset(q['leg'],14,5),q['body'])) & alpha(moved))
    missing=alpha(q['stack']) & ~alpha(moved)
    print(v,'lining',alpha(q['lining']).sum(),'recovered',recovered.sum(),'missing',missing.sum())
    metrics['mascot'][v].update(lining_recovered=int(recovered.sum()),lining_missing=int(missing.sum()))
    hems.append([q['stack'],still,moved])
sheet(rows,'boot-ghost.png',1)
sheet(hems,'hem-drift.png',2)
save(r/'comparison.json',metrics)
