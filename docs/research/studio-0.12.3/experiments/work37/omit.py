import sys,os
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import runpy
sys.path.insert(0,str(Path.cwd()))
import core.segment_engine.figure_fusion as fusion
import scripts.studio_segment_52 as s
fusion.fuse=lambda image,base,evidence:(base,dict(method='control_omitted'))
fusion.crown_support=lambda parts,root,initial,alpha,fw,fh:root&False
runpy.run_path('scripts/studio_build_deploy.py',run_name='__main__')
