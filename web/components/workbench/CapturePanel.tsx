import {useEffect,useRef,useState} from 'react';
import {usePreviewRuntime} from '../../lib/preview-runtime';

type Pose=Record<string,number>;
export default function CapturePanel(){
  const rt=usePreviewRuntime();
  const [url,setUrl]=useState('');
  const raw=useRef<Pose[]>([]);
  const [ready,setReady]=useState(false);
  const [message,setMessage]=useState('');
  useEffect(()=>()=>{if(url) URL.revokeObjectURL(url);},[url]);
  useEffect(()=>{
    raw.current=[];setReady(false);
    if(!rt.trackingOn)return;
    function receive(event:Event){
      const pose=(event as CustomEvent).detail;
      if(!Number.isFinite(pose.ParamAngleX))return;
      raw.current=[...raw.current.slice(-14),pose];
      setReady(raw.current.length===15);
    }
    window.addEventListener('studio:raw-pose',receive);
    return ()=>window.removeEventListener('studio:raw-pose',receive);
  },[rt.trackingOn]);
  function calibrate(reset:boolean){
    const pose:Pose={};
    if(!reset)for(const axis of ['ParamAngleX','ParamAngleY','ParamAngleZ']){
      const samples=raw.current.map(p=>p[axis]).filter(Number.isFinite).sort((a,b)=>a-b);
      if(samples.length)pose[axis]=samples[Math.floor(samples.length/2)];
    }
    window.dispatchEvent(new CustomEvent('studio:neutral',{detail:pose}));
    setMessage(reset?'已清除偏置':'头部中立姿势已更新');
  }
  return <section className="studio-capture">
    <h3>本地视频对照</h3>
    <label className="btn-soft cursor-pointer">选择参考视频<input className="sr-only" type="file" accept="video/*" onChange={e=>{
      const file=e.target.files?.[0];if(file)setUrl(URL.createObjectURL(file));
    }}/></label>
    {url&&<video src={url} muted controls playsInline/>}
    <h3>原生面捕 · {rt.trackingOn?'采集中':'未启动'}</h3>
    <button className="btn-soft" onClick={()=>void rt.toggleTracking()}>{rt.trackingOn?'结束采集':'开启摄像头'}</button>
    <button disabled={!ready} className="btn-mint" onClick={()=>calibrate(false)}>校准头部</button>
    <button onClick={()=>calibrate(true)}>重置</button>
    <p role="status">{rt.error||message}</p>
    {Object.entries(rt.params).filter(([k])=>/^Param(Angle|Eye|Mouth|Brow)/.test(k)).map(([id,v])=>
      <div key={id}>{id} <b>{v.toFixed(2)}</b><meter min={id.includes('Angle')?-30:-1} max={id.includes('Angle')?30:1} value={v}/></div>)}
  </section>;
}
