from pathlib import Path
from PIL import Image
import json,sys
w=Path(__file__).resolve().parent
for item in sys.argv[1:]:
 file=next((w/'ablate'/item/'build').glob('motion-check-*/frames/motion-check.json'))
 doc=json.loads(file.read_bytes())
 print(item,doc.get('envelope'),doc['scale'],doc['offset'])
 for i in range(2):
  alpha=Image.open(file.parent/f'pose-{i}.png').getchannel('A')
  print('  ',i,alpha.getbbox(),alpha.point([0]*128+[255]*128).getbbox())
