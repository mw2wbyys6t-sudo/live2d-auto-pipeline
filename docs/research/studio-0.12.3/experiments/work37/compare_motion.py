from pathlib import Path
from PIL import Image,ImageDraw
w=Path(__file__).resolve().parent
arr=[w/'base'/'rebuilt']+[w/'ablate'/x/'build' for x in ['rig37','neg37','pos37']]
dest=Image.new('RGB',(1200,422),'#30344A')
for n,p in enumerate(arr):
 pics=list(p.rglob('pose-0.png')) or list(p.rglob('worst.png'))
 print([i.name for i in p.rglob('*.png')][:15])
 img=Image.open(pics[0]);img.thumbnail((300,390));dest.paste(img,(n*300,20),img)
 ImageDraw.Draw(dest).text((n*300+6,4),['Before','After 1.5','After -8','After 12'][n])
dest.save(w/'motion37.png')
