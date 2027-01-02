import sys,importlib.util,json
from pathlib import Path
import numpy as np
from scipy.io import wavfile
w=Path(__file__).resolve().parent
def module(name,path):
 spec=importlib.util.spec_from_file_location(name,path)
 mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
 return mod
old=module('baseline',w.parent/'work36/installed2/app/llm_bridge/tts/lip_sync.py')
new=module('candidate',w/'lip_trial.py')
audio,sr=old.load_wav_mono(w/'voice0/zh.wav')
N=len(audio)
suite={'zh':audio,'repeat8':np.tile(audio,8),'quiet':np.random.default_rng(7).normal(0.,0.00020,sr*8).astype(np.float32),
'constant':np.full(sr*4,.03,dtype=np.float32)}
out={}
for name,signal in suite.items():
 rows={}
 for variant,mod in [('before',old),('after',new)]:
  data=mod.extract_lip_sync_timeline(signal,sr,fps=60)
  frames=data['frames']
  opens=np.array([f['mouth_open'] for f in frames])
  start=[f.get('sample',i*round(sr/60)) for i,f in enumerate(frames)]
  drift=max(abs(s/sr-i/60)*1000 for i,s in enumerate(start))
  times=np.arange((len(signal)*60+sr-1)//sr)*sr//60
  rms=np.sqrt(np.add.reduceat(signal.astype(float)**2,times)/np.diff(np.r_[times,len(signal)]))
  n=min(len(opens),len(times))
  corr=None
  if opens.std()>1e-5 and rms.std()>1e-5:
   corr=float(np.corrcoef(opens[:n],rms[:n]**.72)[0,1])
  rows[variant]=dict(frames=len(frames),time_error_ms=round(drift,5),max_open=round(float(opens.max()),4),open_fraction=round(float((opens>.1).mean()),4),correlation=round(corr,4) if corr else None)
  if name=='zh' and variant=='after':(w/'voice0/new.json').write_text(json.dumps(data),'utf8')
 out[name]=rows
 print(name,rows)
(w/'voice0/timing-ab.json').write_text(json.dumps(out,indent=2),'utf8')
