from pathlib import Path
import cv2,numpy as np,sys,zlib,json,struct
cv2.setNumThreads(1)
out=Path(__file__).resolve().parent
totals={}
for name in ['live-before','live-after']:
    rows=json.loads((out/name/'data.json').read_bytes())
    with (out/name/'frames.bin').open('rb') as f:
        metrics={alpha:[] for alpha in (32,96,128,192,224)}
        for i in range(612):
            size=struct.unpack('<I',f.read(4))[0]
            pixels=np.frombuffer(zlib.decompress(f.read(size)),np.uint8).reshape(720,556,4)
            for alpha, samples in metrics.items():
                st=cv2.connectedComponentsWithStats((pixels[:,:,3]>=alpha).astype(np.uint8))[2][1:]
                sizes=sorted(st[:,4].tolist(),reverse=True)
                samples.append(sum(sizes[1:]))
                if alpha==128:
                    assert sizes[1:]==rows[i]['fragments']
                    if name=='live-after' and len(sizes)>1:
                        print('leftover',i,st.tolist())
        for alpha,samples in metrics.items():
            totals.setdefault(name,{})[alpha]=dict(frames=sum(bool(x)for x in samples),pixels=sum(samples),worst=max(samples))
    print(name,totals[name],flush=True)
(out/'thresholds.json').write_text(json.dumps(totals,indent=2))
