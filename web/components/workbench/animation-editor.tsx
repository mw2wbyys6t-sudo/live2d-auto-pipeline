import { performanceClip, bake } from '../../lib/studio-tools';
import { useRef, useEffect, useMemo, useState } from 'react';
import { editFrame, encodeClip, readClip, type Clip, type Frame } from '../../lib/animation-editor';
import { parseMotion, sampleCurve } from '../../lib/live2d-motion';
import { apiClient } from '../../lib/api-client';
import { useWorkbench } from '../../lib/workbench-context';
import { usePreviewRuntime } from '../../lib/preview-runtime';

function Numeric({ label, value, change }: { label: string; value: number; change: (v: number) => void }) {
  return <label>{label} <input key={value} type="number" step="any" defaultValue={value}
    className="w-20 rounded border bg-transparent px-1 tabular-nums"
    onKeyDown={e => { if (e.key === 'Enter') e.currentTarget.blur(); }}
    onBlur={e => {
      const next = e.currentTarget.valueAsNumber;
      e.currentTarget.value = String(value);
      if (Number.isFinite(next) && next !== value) change(next);
    }} /></label>;
}

export default function AnimationEditor({ storageKey, className }: { storageKey: string; className: string }) {
  const { trackingOn,toggleTracking,playerRef, modelUrl, active, params, reloadNonce } = usePreviewRuntime();
  const [clip, setClip] = useState<Clip>({ duration: 3, loop: false, tracks: [] });
  const [selected, select] = useState('');
  const [parameter, setParameter] = useState('');
  const [time, seek] = useState(0);
  const [start, play] = useState<number | null>(null);
  const [message, report] = useState('');
  const { tracks, duration, loop } = clip;
  const playing = start !== null;
  const track = tracks.find(t => t.id === selected);
  const index = track?.frames.findIndex(f => f.time === time) ?? -1;
  const frame = track?.frames[index];
  const motion = useMemo(() => tracks.length ? parseMotion(encodeClip(clip)) : null, [clip, tracks]);
  const player = active && modelUrl ? playerRef.current : null;
  const values = player?.getAllParameters() ?? params;
  const ids = Object.keys(values).filter(id => !tracks.some(t => t.id === id));
  const id = ids.includes(parameter) ? parameter : ids[0];

  const [extracting,setExtracting]=useState(false);
  const pending=useRef<AbortController|null>(null);
  useEffect(()=>()=>pending.current?.abort(),[modelUrl]);
  async function importVideo(file:File){
    const controller=new AbortController();
    pending.current=controller;
    setExtracting(true);play(null);report('加载本地姿态模型…');
    try{
      const {extractMotion}=await import('../../lib/video-retarget');
      let faceReport='';
      const clip=await extractMotion(file,Object.keys(values),report,controller.signal,player?.getRetargetRig(),e=>{
        faceReport=e.faceError || ('表情识别 '+e.faceFrames+'/'+e.sampled+' 帧 · 写入 '+e.faceChannels+' 条表情轨道'+
          (e.smallFaceFrames?' · 远景小脸，请复核眼口':''));
      });
      if(!controller.signal.aborted){
        if(tracks.length&&!window.confirm('替换当前时间轴？请确认已保存原动作。')){report('已保留原动作');return;}
        change(clip,0,clip.tracks[0].id);
        report('共 '+clip.tracks.length+' 条轨道 · '+clip.duration.toFixed(2)+' 秒 · '+faceReport+' · 未保存');
      }
    }catch(e){report(controller.signal.aborted?'已取消提取':String(e));}
    finally{setExtracting(false);}
  }
  const capture=useRef<{time:number;values:Record<string,number>}[]>([]);
  const [recording,record]=useState(false);
  const [strength,intensity]=useState(.8);
  const curves=useMemo(()=>motion?Array.from(motion.curves,([id,curve])=>{
    const y=Array.from({length:121},(_,i)=>sampleCurve(curve,duration*i/120,motion.beziersRestricted));
    const min=Math.min(...y),span=Math.max(...y)-min;
    return {id,points:y.map((v,i)=>i*5+','+(span?29-25*(v-min)/span:16)).join(' ')};
  }):[],[motion,duration]);
  useEffect(()=>{
    if(!recording) return;
    const startTime=performance.now();
    const receive=(e:Event)=>{
      const time=(performance.now()-startTime)/1000;
      const list=capture.current;
      if(list.length && time-list[list.length-1].time<1/60)return;
      list.push({time:list.length?time:0,values:{...(e as CustomEvent).detail}});
      if(list.length>=3600){window.removeEventListener('studio:face-frame',receive);record(false);attempt(()=>replace(bake(list)));return;}
      if(list.length%10===0)report('面捕录制 '+time.toFixed(1)+' 秒');
    };
    window.addEventListener('studio:face-frame',receive);
    return ()=>window.removeEventListener('studio:face-frame',receive);
  },[recording]);
  function replace(next:Clip){
    if(tracks.length&&!window.confirm('替换时间轴内容？请先保存需要保留的动作。'))return;
    change(next,0,next.tracks[0].id);
  }
  function attempt(action: () => void) {
    try { action(); } catch (error) { report(String(error)); }
  }
  function change(next: Clip, position = time, selection = selected) {
    attempt(() => {
      if (next.tracks.length) encodeClip(next);
      else if (next.duration <= 0) throw Error('请输入正数时长');
      play(null);
      setClip(next);
      seek(Math.min(next.duration, position));
      select(selection);
      report('未保存');
    });
  }
  function open(text: string | null) {
    attempt(() => {
      if (!text) throw Error('本机没有已保存的动作');
      const next = readClip(text);
      change(next, 0, next.tracks[0].id);
    });
  }
  function update(next?: Frame) {
    if (!track) return;
    attempt(() => {
      const edited = editFrame(track, index, next);
      const list = tracks.map(t => t === track ? edited : t).filter(t => t.frames.length);
      change({ ...clip, tracks: list }, next?.time, edited.frames.length ? selected : list[0]?.id ?? '');
    });
  }
  const { current } = useWorkbench();
  const [packing, setPacking] = useState(false);
  async function pack() {
    if (!current?.modelDir || modelUrl !== current.model3Url) return;
    setPacking(true);
    try {
      const { blob, filename } = await apiClient.exportModelZip(current.characterId, { modelDir: current.modelDir, motion: JSON.stringify(encodeClip(clip)) });
      const link = document.createElement('a');
      link.href = URL.createObjectURL(blob);
      link.download = filename;
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 10000);
      report('已生成含 Studio 动作组的模型包');
    } catch (error) { report(String(error)); }
    finally { setPacking(false); }
  }
  function download() {
    const data = JSON.stringify(encodeClip(clip), null, 2);
    const link = document.createElement('a');
    link.href = URL.createObjectURL(new Blob([data], { type: 'application/json' }));
    link.download = 'animation.motion3.json';
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  }

  useEffect(() => {
    if (start === null || !active) return;
    const origin = performance.now();
    let request: number;
    function tick(now: number) {
      const elapsed = (start ?? 0) + Math.max(0, now - origin) / 1000;
      seek(loop ? elapsed % duration : Math.min(duration, elapsed));
      if (!loop && elapsed >= duration) play(null);
      else request = requestAnimationFrame(tick);
    }
    request = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(request);
  }, [start, active, duration, loop]);

  useEffect(() => {
    if (!player || !motion || recording) return;
    const sample: Record<string, number> = {};
    for (const [key, curve] of motion.curves) {
      sample[key] = sampleCurve(curve, time, motion.beziersRestricted);
    }
    const apply = () => player.setParameters(sample, 0.2);
    apply();
    if (!playing) {
      const timer = window.setInterval(apply, 100);
      return () => window.clearInterval(timer);
    }
  }, [motion, time, player, reloadNonce, playing,recording]);

  return <section aria-label="动画时间轴" className={`max-h-[35vh] shrink-0 space-y-2 overflow-auto border-t bg-ink-900/50 px-3 py-2 text-xs [&_button:disabled]:opacity-40 [&_button:hover]:text-iris-600 ${className}`}>
    <div className="flex flex-wrap items-center gap-3">
      <strong>时间轴</strong>
      {extracting?<button onClick={()=>pending.current?.abort()}>取消提取</button>:
       <label className="btn-soft cursor-pointer" title="离线提取，60 秒内单人全身视频">
         视频转动作<input aria-label="视频转动作" className="sr-only" type="file" accept="video/*" disabled={!player||recording||extracting}
           onChange={e=>{const file=e.target.files?.[0];e.target.value='';if(file)void importVideo(file);}}/>
       </label>}
      {['转头微笑','舞步'].map(kind=><button key={kind} disabled={!player||recording} onClick={()=>attempt(()=>replace(performanceClip(kind,Object.keys(values),strength)))}>{kind}</button>)}
      <label>幅度 {Math.round(strength*100)}% <input type="range" min=".1" max="1" step=".05" value={strength} onChange={e=>intensity(+e.target.value)}/></label>
      <button disabled={recording} onClick={()=>void toggleTracking()}>{trackingOn?'停用面捕':'启用面捕'}</button>
      <button disabled={extracting||(!recording&&(!trackingOn||!player))} onClick={()=>{
        if(recording){record(false);attempt(()=>replace(bake(capture.current)));return;}
        play(null);capture.current=[];record(true);report('等待原生面捕帧');
      }}>{recording?'停止并写入':'录制面捕'}</button>
      <button disabled={!motion || !player} onClick={() => play(playing ? null : time >= duration ? 0 : time)}>{playing ? '暂停' : '播放'}</button>
      <button onClick={() => { play(null); seek(0); }}>回起点</button>
      <Numeric label="时长 (秒)" value={duration} change={v => change({ ...clip, duration: v })} />
      <label><input type="checkbox" checked={loop} onChange={() => change({ ...clip, loop: !loop })} /> 循环</label>
      <button disabled={!motion} onClick={() => attempt(() => {
        localStorage.setItem(storageKey, JSON.stringify(encodeClip(clip, true)));
        report('已保存到本机');
      })}>保存</button>
      <button onClick={() => attempt(() => open(localStorage.getItem(storageKey)))}>重开</button>
      <label className="cursor-pointer">导入<input className="sr-only" type="file" accept=".json" onChange={e => {
        const file = e.target.files?.[0];
        e.target.value = '';
        if (file) void file.text().then(open).catch(error => report(String(error)));
      }} /></label>
      <button disabled={!motion} onClick={() => attempt(download)}>导出 motion3.json</button>
      <button disabled={!motion || packing || !current?.modelDir || modelUrl !== current.model3Url} title="仅可将动作写入当前作品已构建的模型包" onClick={() => void pack()}>{packing ? '打包中…' : '随模型导出'}</button>
      <span role="status">{message}</span>
    </div>
    <div className="max-h-32 overflow-auto">
      {curves.map(c=><div className="studio-row" key={c.id}>
        <button aria-pressed={selected===c.id} onClick={()=>select(c.id)}>{c.id}</button>
        <svg viewBox="0 0 600 32" preserveAspectRatio="none" onClick={e=>{
          const rect=e.currentTarget.getBoundingClientRect();play(null);select(c.id);
          seek(duration*Math.max(0,Math.min(1,(e.clientX-rect.left)/rect.width)));
        }}>
          <polyline points={c.points} fill="none" stroke="#ac9aff" strokeWidth="1.5"/>
          <path d={'M'+time*600/duration+' 0v32'} stroke="#ff91b1" strokeWidth="2"/>
        </svg>
      </div>)}
    </div>
    <div className="flex items-center gap-3">
      <span className="w-32 shrink-0 tabular-nums">{time.toFixed(3)} / {duration} 秒</span>
      <input aria-label="播放位置" className="mx-2 flex-1 accent-pink-500" type="range" min="0" max={duration} step="any" value={time}
        onChange={e => { play(null); seek(e.target.valueAsNumber); }} />
    </div>
    <div className="flex flex-wrap items-center gap-3">
      <select aria-label="模型参数" className="max-w-36 rounded border border-black/15 bg-white px-1.5 py-0.5 text-haze-200" value={id ?? ''} onChange={e => setParameter(e.target.value)}>
        {ids.map(k => <option key={k}>{k}</option>)}
      </select>
      <button disabled={!id || playing} onClick={() => change({ ...clip, tracks: [...tracks, { id, frames: [{ time, value: values[id], type: 0 }] }] }, time, id)}>+ 轨道</button>
      {!player && <span>载入模型后可预览</span>}
      {track && !playing && <>
        <button onClick={() => {
          const list = tracks.filter(t => t !== track);
          change({ ...clip, tracks: list }, time, list[0]?.id ?? '');
        }}>删除轨道</button>
        <Numeric label="定位秒" value={time} change={v => seek(Math.min(duration, Math.max(0, v)))} />
        {frame ? <>
          <Numeric label="帧时间" value={frame.time} change={v => update({ ...frame, time: v })} />
          <Numeric label="值" value={frame.value} change={v => update({ ...frame, value: v })} />
          {index > 0 && <label>入段 <select className="rounded border border-black/15 bg-white px-1 py-0.5 text-haze-200" value={frame.type} onChange={e => update({ ...frame, type: Number(e.target.value) })}>
            {['线性', '贝塞尔', '阶跃', '逆阶跃'].map((name, i) => <option key={name} value={i}>{name}</option>)}
          </select></label>}
          <button onClick={() => update()}>删除关键帧</button>
        </> : <button onClick={() => {
          const curve = motion?.curves.get(selected);
          update({ time, type: 0, value: curve ? sampleCurve(curve, time, motion!.beziersRestricted) : (values[selected] ?? 0) });
        }}>+ 关键帧</button>}
      </>}
    </div>
    {tracks.map(t => <div key={t.id} className="flex items-center gap-3">
      <button className={`w-32 shrink-0 truncate text-left ${selected === t.id ? 'font-bold text-iris-600' : ''}`} onClick={() => select(t.id)} title={t.id}>{t.id}</button>
      <div className="relative mx-2 h-5 flex-1 rounded bg-black/[0.05]">
        <span className="absolute inset-y-0 w-px bg-pink-500" style={{ left: `${100 * time / duration}%` }} />
        {t.frames.map(f => <button key={f.time} title={`${t.id} ${f.time}s → ${f.value}`} onClick={() => { play(null); select(t.id); seek(f.time); }}
          style={{ left: `${100 * f.time / duration}%` }} className={`absolute top-1/2 h-2.5 w-2.5 -translate-x-1/2 -translate-y-1/2 rotate-45 ${f === frame ? 'bg-pink-500' : 'bg-iris-500'}`} />)}
      </div>
    </div>)}
  </section>;
}
