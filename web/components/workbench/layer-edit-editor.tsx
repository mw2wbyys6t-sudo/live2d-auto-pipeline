import { extendColor } from '../../lib/studio-tools';
import { useEffect, useRef, useState } from 'react';
import type { LayerInfo } from '../../types';
import { brushMask, splitLayer, mergeLayers, patchLayer, historyPush, hydrateSourceLayer, maskHistoryPush, undo, redo, type EditHistory } from '../../lib/layer-edit';
import { usePromptedSelection, type SelectionTool } from './use-prompted-selection';

export default function LayerEditEditor({ layers, dir, width, height, originalUrl, workId }: { layers: LayerInfo[]; dir: string; width: number; height: number; originalUrl?: string; workId?: string }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const mask = useRef<Uint8Array>(new Uint8Array(width * height));
  const dragging = useRef(false);
  const strokeMask = useRef(new Uint8Array(width * height));
  const maskPast = useRef<Uint8Array[]>([]);
  const maskFuture = useRef<Uint8Array[]>([]);
  const [state, setState] = useState<EditHistory>({ past: [], present: [], future: [] });
  const [selected, setSelected] = useState(0);
  const [tool, setTool] = useState<SelectionTool>('add');
  const [radius, setRadius] = useState(12);
  const [color, setColor] = useState('#ffcccc');
  const [name, setName] = useState('');
  const [note, setNote] = useState('');
  const [message, setMessage] = useState('正在加载像素…');
  const [busy, setBusy] = useState(false);
  const [dirty, setDirty] = useState(false);
  const [loadingPixels,setLoadingPixels] = useState(false);
  const [revision, setRevision] = useState(0);
  const [patchMethod,setPatchMethod] = useState('auto');
  const [patchPrompt,setPatchPrompt] = useState('');
  const [patchSeed,setPatchSeed] = useState(19);
  const [proposal,setProposal] = useState<{pixels:Uint8ClampedArray;label:string}|null>(null);
  const [showOriginal,setShowOriginal] = useState(false);
  const [sourcePixels,setSourcePixels] = useState<Uint8ClampedArray|null>(null);
  const [showSource,setShowSource] = useState(false);
  const [zoom,setZoom] = useState(1);
  const viewport = useRef<HTMLDivElement>(null);
  const [viewportWidth,setViewportWidth] = useState(600);
  const sam = usePromptedSelection(width,height,setMessage);
  const viewScale = Math.max(.02,Math.min(1,viewportWidth/width)*zoom);
  const imagePng = (pixels: Uint8ClampedArray) => {
    const off=document.createElement('canvas');off.width=width;off.height=height;
    off.getContext('2d')!.putImageData(new ImageData(new Uint8ClampedArray(pixels),width,height),0,0);
    return off.toDataURL('image/png');
  };
  const decodeLayer = async (url:string) => {
    const image=new Image();image.crossOrigin='anonymous';image.src=url;
    await image.decode();
    if(image.width!==width||image.height!==height)throw new Error('图层尺寸与画布不匹配');
    const off=document.createElement('canvas');off.width=width;off.height=height;
    const ctx=off.getContext('2d',{willReadFrequently:true})!;ctx.drawImage(image,0,0);
    const pixels=ctx.getImageData(0,0,width,height).data;
    off.width=0;off.height=0;image.src='';
    return pixels;
  };
  useEffect(()=>{
    const element=viewport.current;if(!element)return;
    const observer=new ResizeObserver(()=>setViewportWidth(element.clientWidth));
    observer.observe(element);setViewportWidth(element.clientWidth);
    return ()=>observer.disconnect();
  },[]);
  useEffect(()=>{
    let cancelled=false;setSourcePixels(null);
    if(originalUrl){
      const image=new Image();image.crossOrigin='anonymous';
      image.onload=()=>{
        if(cancelled)return;
        const off=document.createElement('canvas');off.width=width;off.height=height;
        const ctx=off.getContext('2d')!;ctx.drawImage(image,0,0,width,height);
        try {setSourcePixels(ctx.getImageData(0,0,width,height).data);}catch {setMessage('原图像素不可读取，请使用当前图层进行精细选择');}
      };
      image.onerror=()=>{if(!cancelled)setMessage('原图读取失败，当前图层仍可编辑');};image.src=originalUrl;
    }
    return ()=>{cancelled=true;};
  },[originalUrl,width,height]);
  useEffect(()=>{sam.reset();},[selected,dir,width,height]); // eslint-disable-line react-hooks/exhaustive-deps
  const useCandidate=(operation:'replace'|'add'|'subtract')=>{
    if(!sam.preview)return;
    maskPast.current=maskHistoryPush(maskPast.current,mask.current.slice());maskFuture.current=[];
    sam.preview.forEach((value,index)=>{
      if(operation==='replace')mask.current[index]=value;
      else if(value)mask.current[index]=operation==='add'?1:0;
    });
    sam.reset();setRevision(n=>n+1);setMessage('已使用 AI 蒙版，可继续用笔刷修边、拆层或补画。');
  };
  const propose = async () => {
    const layer=state.present[selected];
    if(!layer?.pixels.length || !mask.current.some(Boolean)){setMessage('请等待图层加载并绘制补画范围');return;}
    setBusy(true); setMessage('正在本机生成选区候选…');
    try {
      const off=document.createElement('canvas');off.width=width;off.height=height;
      const ctx=off.getContext('2d')!;
      ctx.putImageData(new ImageData(new Uint8ClampedArray(layer.pixels),width,height),0,0);
      const src=off.toDataURL('image/png');
      const m=ctx.createImageData(width,height);
      const selection=mask.current.slice();
      selection.forEach((v,i)=>{m.data.fill(v?255:0,i*4,i*4+3); m.data[i*4+3]=255;});
      ctx.putImageData(m,0,0);
      const base=(window as Window & {__LIVE2D_API_URL__?:string}).__LIVE2D_API_URL__ || '';
      const response=await fetch(base+'/api/layers/patch',{
        method:'POST', headers:{'Content-Type':'application/json'},
        body:JSON.stringify({layer:src,mask:off.toDataURL('image/png'),part:layer.name,method:patchMethod,
          context:patchMethod==='sd15'&&sourcePixels?imagePng(sourcePixels):undefined,
          prompt:patchPrompt,seed:patchSeed})
      });
      const result=await response.json();
      if(!response.ok || !result.data?.png)throw Error(result.message||'生成失败');
      const image=new Image(); image.src=result.data.png;
      await image.decode();
      if(image.width!==width || image.height!==height)throw Error('局部重绘返回了不同的画布尺寸');
      ctx.clearRect(0,0,width,height);ctx.drawImage(image,0,0);
      const pixels=new Uint8ClampedArray(layer.pixels);
      const incoming=ctx.getImageData(0,0,width,height).data;
      selection.forEach((v,i)=>{if(v)pixels.set(incoming.subarray(i*4,i*4+4),i*4);});
      const data=result.data;
      const label=layer.name+' · '+data.method+(data.correction?.basis?' + 肤色校正':'')+' · '+data.pixels+' px'+
        (typeof data.score==='number'?' · 内容 '+data.score.toFixed(2):'')+
        (typeof data.seed==='number'?' · 种子 '+data.seed:'');
      setProposal({pixels,label});setShowOriginal(false);
      setMessage('候选已生成 · '+label+'，请对比后应用。');
    } catch(e) {setMessage(e instanceof Error ? e.message : '本地补画失败');}
    finally {setBusy(false);}
  };
  const applyProposal=()=>{
    if(!proposal)return;
    commit(state.present.map((layer,index)=>index===selected?{...layer,pixels:proposal.pixels}:layer));
    setMessage('已应用 '+proposal.label+'，可以撤销或另存手工版本。');
    setProposal(null);mask.current.fill(0);maskPast.current=[];maskFuture.current=[];setRevision(n=>n+1);
  };

  useEffect(() => {
    mask.current = new Uint8Array(width * height);
    maskPast.current=[];maskFuture.current=[];setProposal(null);
    setState({past:[],present:layers.map(layer=>({name:layer.name,visible:layer.visible,opacity:layer.opacity,
      pixels:new Uint8ClampedArray(0),source:{name:layer.name,url:layer.imageUrl||'',sha256:layer.sourceSHA256}})),future:[]});
    setSelected(0);setDirty(false);
    // Pixel edits are isolated from unsaved ordering/opacity controls until a version is saved.
  }, [dir, width, height]); // eslint-disable-line react-hooks/exhaustive-deps
  const selectedSource=state.present[selected]?.source;
  const selectedPixelsLength=state.present[selected]?.pixels.length||0;
  useEffect(()=>{
    if(selected>=state.present.length){
      setSelected(Math.max(0,state.present.length-1));
      mask.current.fill(0);maskPast.current=[];maskFuture.current=[];
      setProposal(null);sam.reset();setRevision(n=>n+1);
    }
  },[selected,state.present.length]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(()=>{
    let cancelled=false;
    if(!selectedSource||selectedPixelsLength){setLoadingPixels(false);return;}
    setLoadingPixels(true);setMessage('正在读取当前图层像素…');
    void decodeLayer(selectedSource.url).then(pixels=>{
      if(cancelled)return;
      setState(old=>hydrateSourceLayer(old,selected,selectedSource,pixels));
      setLoadingPixels(false);setMessage('当前图层已加载。蒙版笔刷可加减选，修补笔刷直接绘制颜色。');
    }).catch(error=>{if(!cancelled){setLoadingPixels(false);setMessage(error instanceof Error?error.message:'图层读取失败');}});
    return()=>{cancelled=true;};
  },[selected,selectedSource,selectedPixelsLength,dir,width,height]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    const ctx = canvas.current?.getContext('2d'); if (!ctx) return;
    ctx.clearRect(0, 0, width, height);
    const layer = state.present[selected]; if (!layer?.pixels.length) return;
    const display=proposal && !showOriginal ? proposal.pixels : showSource && sourcePixels ? sourcePixels : layer.pixels;
    ctx.putImageData(new ImageData(new Uint8ClampedArray(display), width, height), 0, 0);
    if(proposal)return;
    const overlay=ctx.createImageData(width,height);
    (sam.preview||mask.current).forEach((value,i)=>{if(value){overlay.data.set([125,105,255,110],i*4);}});
    const off=document.createElement('canvas');off.width=width;off.height=height;
    off.getContext('2d')!.putImageData(overlay,0,0);ctx.drawImage(off,0,0);
    sam.draw(ctx,viewScale);
  }, [state, selected, width, height, revision, proposal, showOriginal,showSource,sourcePixels,sam.preview,sam.points,sam.box,viewScale]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    const warn = (event: BeforeUnloadEvent) => { if (dirty) event.preventDefault(); };
    window.addEventListener('beforeunload', warn); return () => window.removeEventListener('beforeunload', warn);
  }, [dirty]);
  const commit = (present: EditHistory['present']) => {
    sam.reset();
    setState(old=>historyPush(old,present.map(layer=>layer.source && old.present.some(previous=>previous.source===layer.source&&previous.pixels!==layer.pixels) ? {...layer,source:undefined}:layer)));
    setDirty(true);
  };
  const uniqueName = (value: string) => !!value.trim() && !state.present.some((layer, i) => layer.name === value.trim() && i !== selected);
  const paint = (event: React.PointerEvent<HTMLCanvasElement>) => {
    if(tool.startsWith('sam-')){sam.move(event);return;}
    if (!dragging.current || !state.present[selected]?.pixels.length || busy || sam.running || proposal) return;
    if (sam.preview) sam.reset();
    const rect = event.currentTarget.getBoundingClientRect();
    brushMask(mask.current, width, height, (event.clientX - rect.left) / rect.width * width, (event.clientY - rect.top) / rect.height * height, radius, tool !== 'subtract');
    setRevision((n) => n + 1);
  };
  const finish = () => {
    sam.up();
    if (!dragging.current) return;
    dragging.current = false;
    if (tool !== 'patch') { maskPast.current=maskHistoryPush(maskPast.current,strokeMask.current); maskFuture.current = []; setRevision((n) => n + 1); }
    if (tool === 'patch') {
      const rgba = [parseInt(color.slice(1,3),16), parseInt(color.slice(3,5),16), parseInt(color.slice(5,7),16),255];
      commit(state.present.map((layer,i) => i === selected ? patchLayer(layer,mask.current,rgba) : layer));
      mask.current.fill(0); setRevision((n) => n + 1);
    }
  };
  const save = async () => {
    setBusy(true); setMessage('正在保存新的手工版本…');
    try {
      const output=[];
      for(const layer of state.present){
        if(layer.source?.sha256){
          output.push({name:layer.name,source_name:layer.source.name,source_sha256:layer.source.sha256,visible:layer.visible,opacity:layer.opacity});
        }else{
          const pixels=layer.pixels.length?layer.pixels:layer.source?await decodeLayer(layer.source.url):null;
          if(!pixels)throw new Error('图层像素缺失，请重新打开编辑器');
          output.push({name:layer.name,png:imagePng(pixels),visible:layer.visible,opacity:layer.opacity});
        }
        await new Promise<void>(resolve=>requestAnimationFrame(()=>resolve()));
      }
      const base = (window as unknown as {__LIVE2D_API_URL__?:string}).__LIVE2D_API_URL__ || '';
      const response = await fetch(`${base}/api/layers/manual`, {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({work_id:workId,layers_dir:dir,canvas_width:width,canvas_height:height,note,layers:output})});
      const text = await response.text();
      let result: { data?: { layers_dir?: string; index?: unknown }; message?: string; error?: string; detail?: string } = {};
      try { result = text ? JSON.parse(text) : {}; } catch { /* non-JSON error body */ }
      if (!response.ok || !result.data?.layers_dir) throw new Error(result.message || result.error || result.detail || `保存失败（HTTP ${response.status}）`);
      window.dispatchEvent(new CustomEvent('manual-layers-saved', {detail:{workId,sourceDir:dir,layersDir:result.data.layers_dir,index:result.data.index}}));
      setDirty(false); setMessage(`已保存 ${output.length} 层到 ${result.data.layers_dir}`);
    } catch (error) { setMessage(error instanceof Error ? error.message : '保存失败'); }
    finally { setBusy(false); }
  };
  return <section className="card space-y-2 p-3" aria-label="手工图层编辑">
    <h3 className="text-sm">手工图层编辑 {dirty ? '· 未保存' : ''}</h3>
    <fieldset disabled={busy || sam.running || !!proposal} className="flex flex-wrap gap-2 text-xs disabled:opacity-50">
      <select aria-label="编辑图层" value={selected} onChange={(e) => {setSelected(Number(e.target.value));maskPast.current=[];maskFuture.current=[];mask.current.fill(0);setRevision((n)=>n+1);}}>{state.present.map((layer,i)=><option key={i} value={i}>{layer.name}</option>)}</select>
      <input aria-label="新图层名称" value={name} onChange={(e)=>setName(e.target.value)} placeholder="新名称" className="w-32" />
      <button disabled={!state.present[selected] || !uniqueName(name)} title={!uniqueName(name) ? '请先输入唯一的新图层名称' : undefined} onClick={()=>commit(state.present.map((layer,i)=>i===selected?{...layer,name:name.trim()}:layer))}>重命名</button>
      <button disabled={!state.past.length} onClick={()=>{sam.reset();setState(undo);setDirty(true);}}>撤销</button>
      <button disabled={!state.future.length} onClick={()=>{sam.reset();setState(redo);setDirty(true);}}>重做</button>
      <select aria-label="笔刷工具" value={tool} onChange={(e)=>{setTool(e.target.value as SelectionTool);if(e.target.value==='patch')setShowSource(false);setRevision((n)=>n+1);}}><option value="add">蒙版加选</option><option value="subtract">蒙版减选</option><option value="patch">颜色修补</option><option value="sam-positive">AI 正选点</option><option value="sam-negative">AI 排除点</option><option value="sam-box">AI 框选</option></select>
      <button disabled={busy||!selectedPixelsLength} title="只填充蒙版内的全透明区域，保留原像素" onClick={()=>{
        const {pixels,count}=extendColor(state.present[selected].pixels,mask.current,width);
        if(!count){setMessage('请用蒙版选取与图层边缘相连的透明区域');return;}
        commit(state.present.map((l,i)=>i===selected?{...l,pixels}:l));
        mask.current.fill(0);maskPast.current=[];maskFuture.current=[];
        setMessage('已延色补齐 '+count+' 个透明像素，可撤销');
      }}>蒙版边缘补全</button>
      <label>半径 <input aria-label="笔刷半径" type="number" min={1} max={200} value={radius} onChange={(e)=>setRadius(Math.max(1,Math.min(200,Number(e.target.value)||1)))} className="w-14" /></label>
      <input aria-label="修补颜色" type="color" value={color} onChange={(e)=>setColor(e.target.value)} />
      <button disabled={!maskPast.current.length} onClick={()=>{maskFuture.current.unshift(mask.current.slice());mask.current=maskPast.current.pop()!;setRevision((n)=>n+1);}}>撤销蒙版</button>
      <button disabled={!maskFuture.current.length} onClick={()=>{maskPast.current=maskHistoryPush(maskPast.current,mask.current.slice());mask.current=maskFuture.current.shift()!;sam.reset();setRevision((n)=>n+1);}}>重做蒙版</button>
      <button onClick={()=>{maskPast.current=maskHistoryPush(maskPast.current,mask.current.slice());maskFuture.current=[];mask.current.fill(0);sam.reset();setRevision((n)=>n+1);}}>清空选区</button>
      <button disabled={!selectedPixelsLength || !uniqueName(name)} title={!uniqueName(name) ? '请先输入唯一的新图层名称，并在画布绘制蒙版选区' : undefined} onClick={()=>{
        if (!mask.current.some(Boolean)) {setMessage('请先绘制选区');return;}
        if (state.present.some((layer)=>layer.name===name.trim())) {setMessage('新图层名称必须唯一');return;}
        const next=[...state.present];next.splice(selected,1,...splitLayer(next[selected],mask.current,name.trim()));commit(next);mask.current.fill(0);
      }}>选区拆为新层</button>
      <button disabled={selected<1 || !selectedPixelsLength} onClick={()=>void (async()=>{
        setBusy(true);
        try{
          const next=[...state.present];const below=next[selected-1];
          if(!below.pixels.length&&below.source)next[selected-1]={...below,pixels:await decodeLayer(below.source.url)};
          next.splice(selected-1,2,mergeLayers(next.slice(selected-1,selected+1),next[selected-1].name));commit(next);setSelected(selected-1);mask.current.fill(0);
        }catch(error){setMessage(error instanceof Error?error.message:'合并失败');}finally{setBusy(false);}
      })()}>向下合并</button>
      <button disabled={!sourcePixels||!uniqueName(name)||state.present.some(layer=>layer.name===name.trim())} onClick={()=>{
        if(!sourcePixels||!mask.current.some(Boolean)){setMessage('请先在原图选出区域并输入唯一新层名称');return;}
        const pixels=new Uint8ClampedArray(sourcePixels.length);
        mask.current.forEach((value,i)=>{if(value)pixels.set(sourcePixels.subarray(i*4,i*4+4),i*4);});
        commit([...state.present,{name:name.trim(),pixels,visible:true,opacity:1}]);setSelected(state.present.length);
        mask.current.fill(0);setMessage('已从原图提取新层，原有图层保留。请检查叠放和遮挡关系后保存。');
      }}>选区提取原图</button>
    </fieldset>
    <fieldset disabled={busy||!!proposal||sam.running} className="flex flex-wrap items-center gap-2 text-xs disabled:opacity-50">
      <label><input type="checkbox" checked={showSource} disabled={!sourcePixels} onChange={e=>{setShowSource(e.target.checked);sam.reset();}} /> 显示原始立绘</label>
      <label>缩放 <input aria-label="选区画布缩放" type="range" min={.5} max={4} step={.1} value={zoom} onChange={e=>setZoom(Number(e.target.value))} /> {Math.round(zoom*100)}%</label>
      <label><input type="checkbox" checked={sam.local} onChange={e=>sam.setLocal(e.target.checked)} /> 局部精修</label>
      <button onClick={sam.undoPoint} disabled={!sam.points.length}>撤销提示点</button>
      <button onClick={sam.removeBox} disabled={!sam.box}>清除选框</button>
      <button onClick={sam.reset}>清除 AI 提示</button>
      <button className="btn-primary" disabled={!state.present[selected]||(!sam.box&&!sam.points.some(p=>p.label===1))} onClick={()=>{
        const pixels=showSource&&sourcePixels?sourcePixels:state.present[selected]?.pixels;
        if(pixels?.length)void sam.generate(imagePng(pixels));
      }}>AI 精细选区</button>
    </fieldset>
    {sam.running&&<button onClick={()=>{sam.reset();setMessage('已取消精细选区请求，原像素保持不变');}}>取消精细选区</button>}
    {!!sam.candidates.length&&<div className="flex flex-wrap items-center gap-2 text-xs" aria-label="AI 蒙版候选">
      {sam.candidates.map((item,index)=><button key={item.id} aria-pressed={sam.candidate===index} className={sam.candidate===index?'btn-primary':''} onClick={()=>sam.setCandidate(index)}>候选 {item.id+1} · 预测 IoU {item.predicted_iou.toFixed(3)} · {item.pixels.toLocaleString()} px</button>)}
      <button onClick={()=>useCandidate('replace')}>替换选区</button><button onClick={()=>useCandidate('add')}>加入选区</button><button onClick={()=>useCandidate('subtract')}>从选区减去</button>
      <p className="w-full text-muted">蒙版只定位可见区域。评分为模型自身预测，细小部件建议框选后开启局部精修并人工检查。</p>
    </div>}
    <div className="flex flex-wrap gap-2 text-xs">
      <select value={patchMethod} aria-label="选区补画算法" disabled={busy} onChange={e=>setPatchMethod(e.target.value)}>
        <option value="auto">自动选择</option><option value="lama">LaMa 补画</option><option value="sd15">SD 1.5 生成式补画</option><option value="classical">传统补画</option>
      </select>
      <button disabled={busy||sam.running||loadingPixels||!selectedPixelsLength} className="btn-primary" onClick={()=>void propose()}>
        {proposal?'生成另一候选':'选区局部补画'}
      </button>
      {proposal && <>
        <button disabled={busy} onClick={()=>setShowOriginal(v=>!v)}>{showOriginal?'看补画':'看原层'}</button>
        <button disabled={busy} className="btn-mint" onClick={applyProposal}>应用候选</button>
        <button disabled={busy} onClick={()=>{setProposal(null);setMessage('已保留原层及选区');}}>放弃候选</button>
      </>}
    </div>
    {patchMethod==='sd15'&&<fieldset disabled={busy||!!proposal} className="space-y-2 rounded-lg border border-iris-400/30 bg-iris-500/5 p-3 text-xs">
      <label className="block">补画描述<input className="mt-1 w-full" aria-label="生成式补画描述" value={patchPrompt} maxLength={600} onChange={e=>setPatchPrompt(e.target.value)} placeholder="留空按图层名生成描述，也可使用英文说明颜色、发丝或衣料" /></label>
      <label>随机种子 <input aria-label="补画随机种子" type="number" min={0} max={2147483647} value={patchSeed} onChange={e=>setPatchSeed(Math.max(0,Math.min(2147483647,Math.trunc(Number(e.target.value)||0))))} /></label>
      <button onClick={()=>setPatchSeed(Math.floor(Math.random()*2147483648))}>更换种子</button>
      <p className="text-muted">全程本机运行，离线完整版含补画模型。CPU 首次运行可能需要数分钟。{sourcePixels?'已使用完整立绘上下文。':'当前仅有图层上下文。'}生成内容需要复核，选区外像素保持不变。<a className="ml-1 underline" href="/health">管理模型</a></p>
    </fieldset>}
    <div ref={viewport} className="max-h-[55vh] overflow-auto rounded border border-line">
      <canvas ref={canvas} width={width} height={height} style={{width:width*viewScale,height:height*viewScale,maxWidth:'none'}} className="touch-none bg-[repeating-conic-gradient(#232135_0%_25%,#2d2942_0%_50%)] bg-[length:20px_20px]" onPointerDown={(event)=>{if(busy||sam.running||proposal||!selectedPixelsLength)return;if(tool.startsWith('sam-')){sam.down(event,tool);return;}event.currentTarget.setPointerCapture(event.pointerId);strokeMask.current=mask.current.slice();dragging.current=true;paint(event);}} onPointerMove={paint} onPointerUp={finish} onPointerCancel={finish} />
    </div>
    <div className="flex gap-2"><input aria-label="手工版本说明" value={note} onChange={(e)=>setNote(e.target.value)} placeholder="修改说明" className="min-w-0 flex-1" /><button className="btn-primary" disabled={busy || sam.running || !!proposal || !state.present.length} onClick={()=>void save()}>保存手工版本</button></div>
    <p role="status" className="text-xs break-all">{message}</p>
  </section>;
}
