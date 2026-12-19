import { useEffect, useRef, useState } from 'react';
import type { LayerInfo } from '../../types';
import { brushMask, splitLayer, mergeLayers, patchLayer, historyPush, undo, redo, type EditHistory } from '../../lib/layer-edit';

export default function LayerEditEditor({ layers, dir, width, height }: { layers: LayerInfo[]; dir: string; width: number; height: number }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const mask = useRef<Uint8Array>(new Uint8Array(width * height));
  const dragging = useRef(false);
  const strokeMask = useRef(new Uint8Array(width * height));
  const maskPast = useRef<Uint8Array[]>([]);
  const maskFuture = useRef<Uint8Array[]>([]);
  const [state, setState] = useState<EditHistory>({ past: [], present: [], future: [] });
  const [selected, setSelected] = useState(0);
  const [tool, setTool] = useState<'add' | 'subtract' | 'patch'>('add');
  const [radius, setRadius] = useState(12);
  const [color, setColor] = useState('#ffcccc');
  const [name, setName] = useState('');
  const [note, setNote] = useState('');
  const [message, setMessage] = useState('正在加载像素…');
  const [busy, setBusy] = useState(false);
  const [dirty, setDirty] = useState(false);
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    let cancelled = false;
    mask.current = new Uint8Array(width * height);
    const load = async () => {
      const loaded = await Promise.all(layers.map(async (layer) => {
        const imageUrl = layer.imageUrl;
        if (!imageUrl) throw new Error(`图层 ${layer.name} 没有 PNG 地址`);
        const image = new Image(); image.crossOrigin = 'anonymous';
        await new Promise<void>((resolve, reject) => { image.onload = () => resolve(); image.onerror = () => reject(new Error(`无法读取 ${layer.name}`)); image.src = imageUrl; });
        const off = document.createElement('canvas'); off.width = width; off.height = height;
        const ctx = off.getContext('2d')!; ctx.drawImage(image, 0, 0, width, height);
        return { name: layer.name, visible: layer.visible, opacity: layer.opacity, pixels: ctx.getImageData(0, 0, width, height).data };
      }));
      if (!cancelled) { setState({ past: [], present: loaded, future: [] }); setSelected(0); setDirty(false); setMessage('蒙版笔刷可加减选，修补笔刷直接绘制颜色。'); }
    };
    void load().catch((e) => { if (!cancelled) setMessage(e.message); });
    return () => { cancelled = true; };
    // Pixel edits are isolated from unsaved ordering/opacity controls until a version is saved.
  }, [dir, width, height]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    const ctx = canvas.current?.getContext('2d'); if (!ctx) return;
    ctx.clearRect(0, 0, width, height);
    const layer = state.present[selected]; if (!layer) return;
    ctx.putImageData(new ImageData(new Uint8ClampedArray(layer.pixels), width, height), 0, 0);
    ctx.fillStyle = 'rgba(80,120,255,0.45)';
    mask.current.forEach((value, i) => { if (value) ctx.fillRect(i % width, Math.floor(i / width), 1, 1); });
  }, [state, selected, width, height, revision]);
  useEffect(() => {
    const warn = (event: BeforeUnloadEvent) => { if (dirty) event.preventDefault(); };
    window.addEventListener('beforeunload', warn); return () => window.removeEventListener('beforeunload', warn);
  }, [dirty]);
  const commit = (present: EditHistory['present']) => { setState((old) => historyPush(old, present)); setDirty(true); };
  const uniqueName = (value: string) => !!value.trim() && !state.present.some((layer, i) => layer.name === value.trim() && i !== selected);
  const paint = (event: React.PointerEvent<HTMLCanvasElement>) => {
    if (!dragging.current || !state.present[selected]) return;
    const rect = event.currentTarget.getBoundingClientRect();
    brushMask(mask.current, width, height, (event.clientX - rect.left) / rect.width * width, (event.clientY - rect.top) / rect.height * height, radius, tool !== 'subtract');
    setRevision((n) => n + 1);
  };
  const finish = () => {
    if (!dragging.current) return;
    dragging.current = false;
    if (tool !== 'patch') { maskPast.current.push(strokeMask.current); maskPast.current = maskPast.current.slice(-20); maskFuture.current = []; setRevision((n) => n + 1); }
    if (tool === 'patch') {
      const rgba = [parseInt(color.slice(1,3),16), parseInt(color.slice(3,5),16), parseInt(color.slice(5,7),16),255];
      commit(state.present.map((layer,i) => i === selected ? patchLayer(layer,mask.current,rgba) : layer));
      mask.current.fill(0); setRevision((n) => n + 1);
    }
  };
  const save = async () => {
    setBusy(true); setMessage('正在保存新的手工版本…');
    try {
      const output = state.present.map((layer) => {
        const off = document.createElement('canvas'); off.width = width; off.height = height;
        off.getContext('2d')!.putImageData(new ImageData(new Uint8ClampedArray(layer.pixels),width,height),0,0);
        return { name:layer.name,png:off.toDataURL('image/png'),visible:layer.visible,opacity:layer.opacity };
      });
      const base = (window as unknown as {__LIVE2D_API_URL__?:string}).__LIVE2D_API_URL__ || '';
      const response = await fetch(`${base}/api/layers/manual`, {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({layers_dir:dir,canvas_width:width,canvas_height:height,note,layers:output})});
      const text = await response.text();
      let result: { data?: { layers_dir?: string; index?: unknown }; message?: string; error?: string; detail?: string } = {};
      try { result = text ? JSON.parse(text) : {}; } catch { /* non-JSON error body */ }
      if (!response.ok || !result.data?.layers_dir) throw new Error(result.message || result.error || result.detail || `保存失败（HTTP ${response.status}）`);
      window.dispatchEvent(new CustomEvent('manual-layers-saved', {detail:{sourceDir:dir,layersDir:result.data.layers_dir,index:result.data.index}}));
      setDirty(false); setMessage(`已保存 ${output.length} 层到 ${result.data.layers_dir}`);
    } catch (error) { setMessage(error instanceof Error ? error.message : '保存失败'); }
    finally { setBusy(false); }
  };
  return <section className="card space-y-2 p-3" aria-label="手工图层编辑">
    <h3 className="text-sm">手工图层编辑 {dirty ? '· 未保存' : ''}</h3>
    <div className="flex flex-wrap gap-2 text-xs">
      <select aria-label="编辑图层" value={selected} onChange={(e) => {setSelected(Number(e.target.value));mask.current.fill(0);setRevision((n)=>n+1);}}>{state.present.map((layer,i)=><option key={i} value={i}>{layer.name}</option>)}</select>
      <input aria-label="新图层名称" value={name} onChange={(e)=>setName(e.target.value)} placeholder="新名称" className="w-32" />
      <button disabled={!state.present[selected] || !uniqueName(name)} title={!uniqueName(name) ? '请先输入唯一的新图层名称' : undefined} onClick={()=>commit(state.present.map((layer,i)=>i===selected?{...layer,name:name.trim()}:layer))}>重命名</button>
      <button disabled={!state.past.length} onClick={()=>{setState(undo);setDirty(true);}}>撤销</button>
      <button disabled={!state.future.length} onClick={()=>{setState(redo);setDirty(true);}}>重做</button>
      <select aria-label="笔刷工具" value={tool} onChange={(e)=>{setTool(e.target.value as typeof tool);mask.current.fill(0);setRevision((n)=>n+1);}}><option value="add">蒙版加选</option><option value="subtract">蒙版减选</option><option value="patch">颜色修补</option></select>
      <label>半径 <input aria-label="笔刷半径" type="number" min={1} max={200} value={radius} onChange={(e)=>setRadius(Math.max(1,Math.min(200,Number(e.target.value)||1)))} className="w-14" /></label>
      <input aria-label="修补颜色" type="color" value={color} onChange={(e)=>setColor(e.target.value)} />
      <button disabled={!maskPast.current.length} onClick={()=>{maskFuture.current.unshift(mask.current.slice());mask.current=maskPast.current.pop()!;setRevision((n)=>n+1);}}>撤销蒙版</button>
      <button disabled={!maskFuture.current.length} onClick={()=>{maskPast.current.push(mask.current.slice());mask.current=maskFuture.current.shift()!;setRevision((n)=>n+1);}}>重做蒙版</button>
      <button onClick={()=>{maskPast.current.push(mask.current.slice());maskFuture.current=[];mask.current.fill(0);setRevision((n)=>n+1);}}>清空选区</button>
      <button disabled={!state.present[selected] || !uniqueName(name)} title={!uniqueName(name) ? '请先输入唯一的新图层名称，并在画布绘制蒙版选区' : undefined} onClick={()=>{
        if (!mask.current.some(Boolean)) {setMessage('请先绘制选区');return;}
        if (state.present.some((layer)=>layer.name===name.trim())) {setMessage('新图层名称必须唯一');return;}
        const next=[...state.present];next.splice(selected,1,...splitLayer(next[selected],mask.current,name.trim()));commit(next);mask.current.fill(0);
      }}>选区拆为新层</button>
      <button disabled={selected<1 || !state.present[selected]} onClick={()=>{const next=[...state.present];next.splice(selected-1,2,mergeLayers(next.slice(selected-1,selected+1),next[selected-1].name));commit(next);setSelected(selected-1);mask.current.fill(0);}}>向下合并</button>
    </div>
    <canvas ref={canvas} width={width} height={height} className="max-h-[55vh] max-w-full touch-none bg-[repeating-conic-gradient(#fff_0%_25%,#eee_0%_50%)] bg-[length:20px_20px]" onPointerDown={(event)=>{event.currentTarget.setPointerCapture(event.pointerId);strokeMask.current=mask.current.slice();dragging.current=true;paint(event);}} onPointerMove={paint} onPointerUp={finish} onPointerCancel={finish} />
    <div className="flex gap-2"><input aria-label="手工版本说明" value={note} onChange={(e)=>setNote(e.target.value)} placeholder="修改说明" className="min-w-0 flex-1" /><button className="btn-primary" disabled={busy || !state.present.length} onClick={()=>void save()}>保存手工版本</button></div>
    <p role="status" className="text-xs break-all">{message}</p>
  </section>;
}
