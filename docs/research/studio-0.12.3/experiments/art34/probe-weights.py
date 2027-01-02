import sys,os
from pathlib import Path
sys.path.insert(0,str(Path.cwd()))
from core.image_gen.studio_art import _pipeline
print("weights begin",flush=True)
pipeline,mapped=_pipeline()
print("loaded",pipeline[1],mapped)
