import { refine, invalidTriangles, heatColor, removeInterior } from '../lib/studio-tools';
import { paintWeights } from '../lib/rig-weights';
import { useEffect, useRef, useState } from 'react';
import { usePreviewRuntime } from '../lib/preview-runtime';
import { editVertex, historyPush, historyRedo, historyUndo, removeDeformer, rigEditorRecompile, rigEditorRequest, saveKeyShape, setParent } from '../lib/rig-editor';
import type { RigHistory, RigEditorState, RigRecompileResult } from '../lib/rig-editor';
import type { BindingsDocument } from '../lib/live2d-bindings';
import RigEditorPreview from './rig-editor-preview';

function meshViewBox(points:number[]){
 let left=Infinity,right=-Infinity,top=Infinity,bottom=-Infinity;
 for(let i=0;i<points.length;i+=2){
   left=Math.min(left,points[i]);right=Math.max(right,points[i]);
   top=Math.min(top,points[i+1]);bottom=Math.max(bottom,points[i+1]);
 }
 const side=Math.max(4,right-left,bottom-top)*1.14;
 return {rect:[(left+right-side)/2,(top+bottom-side)/2,side,side].join(' '),size:side};
}

export default function RigEditorPanel() {
 const rt=usePreviewRuntime();
 const sourceRef=useRef('');
 const [saved,setSaved]=useState<RigEditorState|null>(null);
 const [history,setHistory]=useState<RigHistory|null>(null);
 const [meshID,setMeshID]=useState('');
 const [vertex,setVertex]=useState(0);
 const [falloff,setFalloff]=useState(2);
 const [heat,setHeat]=useState(true);
 const [heatBone,setHeatBone]=useState(0);
 const [deformerID,setDeformerID]=useState('');
 const [parameter,setParameter]=useState('');
 const [key,setKey]=useState(0);
 const [keyIndex,setKeyIndex]=useState(-1);
 const [control,setControl]=useState(0);
 const [warpKeyIndex,setWarpKeyIndex]=useState(0);
 const [busy,setBusy]=useState(false);
 const [error,setError]=useState('');
 const [dirty,setDirty]=useState(false);
 const [recompiled,setRecompiled]=useState<RigRecompileResult|null>(null);
 const dragStartRef=useRef<BindingsDocument|null>(null);
 const doc=history?.present;
 const mesh=doc?.meshes.find(m=>m.id===meshID);
 const deformer=doc?.deformers.find(d=>d.id===deformerID);
 const selectedVertices=keyIndex>=0?mesh?.keyforms?.vertices[keyIndex]:mesh?.vertices;
 const bad=mesh?invalidTriangles(mesh,selectedVertices):new Set<number>();
 const tint=(i:number)=>mesh?.skinning?.weights[i]?.[heatBone]??mesh?.skinning?.weights[i]?.[0]??0;
 const box=mesh && selectedVertices ? meshViewBox(selectedVertices) : null;
 useEffect(()=>{if(mesh&&vertex>=mesh.vertices.length/2)setVertex(0);},[mesh,vertex]);
 useEffect(()=>{
  const url=rt.modelUrl?.split('?')[0]||'';
  if(url && !url.startsWith('/output/rig-editor/')){
   if(sourceRef.current && sourceRef.current!==url){
    setSaved(null);setHistory(null);setDirty(false);setRecompiled(null);setError('');setMeshID('');setDeformerID('');setKeyIndex(-1);setVertex(0);setControl(0);setWarpKeyIndex(0);
   }
   sourceRef.current=url;
  }
 },[rt.modelUrl]);
 const attempt=(fn:()=>void)=>{try{setError('');fn();}catch(e){setError(e instanceof Error?e.message:'编辑失败');}};
 const commit=(next:BindingsDocument)=>{setHistory(h=>h?historyPush(h,next):h);setDirty(true);};
 const replacePresent=(next:BindingsDocument)=>{setHistory(h=>h?{...h,present:next}:h);setDirty(true);};
 const mutate=(fn:(next:BindingsDocument)=>void)=>{if(!doc)return;attempt(()=>{const next=structuredClone(doc);fn(next);commit(next);});};
 const load=async()=>{setBusy(true);setError('');setRecompiled(null);try{let source=sourceRef.current;const selected=rt.modelUrl?.split('?')[0]||'';if(selected.startsWith('/output/rig-editor/')){const response=await fetch(selected);if(!response.ok)throw Error('手工版本清单读取失败');const manifest=await response.json();source=manifest.RigEditor?.source||source;}const state=await rigEditorRequest(source);sourceRef.current=state.source_url;setSaved(state);setHistory({past:[],present:state.document,future:[]});setMeshID(state.document.meshes[0]?.id||'');setDeformerID(state.document.deformers[0]?.id||'');setParameter(state.document.parameters[0]?.id||'');setKeyIndex(-1);setVertex(0);setControl(0);setWarpKeyIndex(0);setDirty(false);}catch(e){setError(e instanceof Error?e.message:'加载失败');}finally{setBusy(false);}};
 const save=async()=>{if(!doc || !saved)return;setBusy(true);setError('');setRecompiled(null);try{const state=await rigEditorRequest(saved.source_url,doc);setSaved(state);setDirty(false);rt.setManualModelUrl(state.model_url);}catch(e){setError(e instanceof Error?e.message:'保存失败');}finally{setBusy(false);}};
 const recompile=async()=>{if(!saved?.source_url)return;setBusy(true);setError('');try{let src=saved.source_url;if(dirty && doc){const st=await rigEditorRequest(src,doc);setSaved(st);setDirty(false);rt.setManualModelUrl(st.model_url);src=st.source_url;}const result=await rigEditorRecompile(src);setRecompiled(result);rt.setManualModelUrl(`${result.model_url}?v=${Date.now()}`);}catch(e){setError(e instanceof Error?e.message:'.moc3 重编译失败');}finally{setBusy(false);}};
 const number=(label:string,value:number,onChange:(value:number)=>void)=><label className="block">{label}<input aria-label={label} className="field" type="number" step="0.1" value={value} onChange={e=>{if(e.target.value!=='' && Number.isFinite(e.target.valueAsNumber))attempt(()=>onChange(e.target.valueAsNumber));}} /></label>;
 const changeVertex=(axis:0|1,value:number)=>{if(!doc || !mesh || !selectedVertices)return;if(keyIndex<0){commit(editVertex(doc,meshID,vertex,axis===0?value:selectedVertices[vertex*2],axis===1?value:selectedVertices[vertex*2+1]));}else mutate(next=>{next.meshes.find(m=>m.id===meshID)!.keyforms!.vertices[keyIndex][vertex*2+axis]=value;});};
 const activeWarpGrid=deformer && deformer.type==='warp'?(deformer.grids[warpKeyIndex]??deformer.grids[0]):undefined;
 const finishDrag=()=>{if(dragStartRef.current && doc){const before=dragStartRef.current;dragStartRef.current=null;setHistory(h=>h?historyPush({...h,present:before},h.present):h);}};
 return <section className="space-y-2 text-xs" aria-label="手工建模编辑器">
  <h3 className="section-label">手工网格与变形器</h3>
  <p>编辑保存在独立模型版本。保存后应用到当前预览，自动绑定不覆盖此版本，可一键重新编译为 .moc3。</p>
  <button className="btn-ghost" disabled={busy || !rt.modelUrl} onClick={()=>void load()}>读取手工版本 / 开始编辑</button>
  {error&&<p role="alert" className="text-red-600">{error}</p>}
  {doc && mesh && <>
   <div className="flex flex-wrap gap-2"><button disabled={!history?.past.length} onClick={()=>{setHistory(h=>h?historyUndo(h):h);setDirty(true);}}>撤销</button><button disabled={!history?.future.length} onClick={()=>{setHistory(h=>h?historyRedo(h):h);setDirty(true);}}>重做</button><button disabled={busy} onClick={()=>void save()}>保存并应用{dirty?' *':''}</button><button className="btn-ghost" disabled={busy || !saved?.source_url} onClick={()=>void recompile()}>重编译 .moc3</button></div>
   <p>{saved?.version?`独立版本 ${saved.version}`:'尚未保存独立版本'}</p>
   {recompiled&&<p className={recompiled.runtime_ready?'text-emerald-600':'text-amber-600'}>{`已生成 ${recompiled.moc3_bytes.toLocaleString()} 字节 .moc3（${recompiled.mesh_count} 网格 / ${recompiled.deformer_count} 变形器）`}{recompiled.runtime_ready?'，已通过 Cubism Core 一致性校验':`；运行时待验：${recompiled.blocker||'未运行官方内核验收'}`}</p>}
   <RigEditorPreview document={doc} modelURL={saved?.model_url||sourceRef.current} params={rt.params} />
   <label className="block">网格<select aria-label="网格" className="field" value={meshID} onChange={e=>{setMeshID(e.target.value);setVertex(0);setKeyIndex(-1);setHeatBone(0);}}>{doc.meshes.map(m=><option key={m.id}>{m.id}</option>)}</select></label>
   <label className="block">编辑形状<select className="field" value={keyIndex} onChange={e=>setKeyIndex(Number(e.target.value))}><option value={-1}>基础形状</option>{mesh.keyforms?.vertices.map((_,i)=><option key={i} value={i}>已有关键形状 {i}</option>)}</select></label>
   <label className="block">顶点<select aria-label="顶点" className="field" value={vertex} onChange={e=>setVertex(Number(e.target.value))}>{Array.from({length:mesh.vertices.length/2},(_,i)=><option key={i} value={i}>{i}</option>)}</select></label>
   {number('顶点 X',selectedVertices?.[vertex*2]??0,v=>changeVertex(0,v))}{number('顶点 Y',selectedVertices?.[vertex*2+1]??0,v=>changeVertex(1,v))}
   <div className="flex flex-wrap gap-2">
    <button className="btn-soft" onClick={()=>attempt(()=>{
      const next=structuredClone(doc);
      next.meshes[next.meshes.findIndex(m=>m.id===meshID)]=refine(mesh,vertex);
      commit(next);
    })}>选点周围加密</button>
    <button className="btn-ghost" onClick={()=>attempt(()=>{
      const next=structuredClone(doc);
      next.meshes[next.meshes.findIndex(m=>m.id===meshID)]=removeInterior(mesh,vertex);
      commit(next);setVertex(Math.max(0,vertex-1));
    })}>删除内部顶点</button>
    <span>{mesh.vertices.length/2} 点 · {mesh.indices.length/3} 面</span>
    <button disabled={!bad.size} onClick={()=>setVertex(mesh.indices[3*Array.from(bad)[0]])}>当前形状异常面 {bad.size}</button>
   </div>
   {mesh.skinning && <section className="space-y-2 rounded-xl border border-violet-400/25 bg-[#1b1930] p-3 text-xs text-slate-100">
    <div className="flex items-center justify-between">
      <b>骨骼权重</b><button className="rounded-md bg-violet-400/20 px-2 py-1" aria-pressed={heat} onClick={()=>setHeat(v=>!v)}>{heat?'关闭热力图':'显示热力图'}</button>
    </div>
    <div className="flex flex-wrap gap-2">{mesh.skinning.bone_names.map((name,j)=>
      <button key={name} className="rounded-md border border-white/15 px-1.5 py-1 aria-pressed:bg-violet-400/25" aria-pressed={heatBone===j}
        onClick={()=>{setHeat(true);setHeatBone(j);}}>
        {name} · {((mesh.skinning?.weights[vertex]?.[j]??0)*100).toFixed(1)}%
      </button>)}</div>
    {heat&&<div className="flex items-center gap-2 text-[10px]">0<span className="h-2 flex-1 rounded-full" style={{background:'linear-gradient(90deg,#4957f6,#3adacc,#96ee41,#ffe245,#f76440)'}}/>100%</div>}
    {mesh.skinning.bone_names.length===2 ?
      <form className="space-y-2" key={mesh.id+'-'+vertex+'-'+String(mesh.skinning.weights[vertex]?.[0])}
        onSubmit={e=>{e.preventDefault();const form=new FormData(e.currentTarget);
          attempt(()=>{commit(paintWeights(doc,mesh.id,vertex,Number(form.get('weight'))/100,falloff));setHeat(true);setHeatBone(0);});}}>
        <label className="flex items-center gap-2">主骨骼 %
          <input className="field w-16" aria-label="主骨骼权重" name="weight" type="number" min="0" max="100" step="0.01"
            required defaultValue={Number(((mesh.skinning.weights[vertex]?.[0]??0)*100).toFixed(2))}/>
        </label>
        <label>邻接范围 · {falloff} 圈
          <input className="w-full" type="range" min={0} max={6} value={falloff} onChange={e=>setFalloff(Number(e.target.value))}/>
        </label>
        <button className="btn-primary w-full" type="submit">应用权重到关键形状</button>
        <p className="text-[10px] leading-4 text-slate-400">主骨骼变化会分配给父骨骼。保存并重编译后，Cubism 使用修正后的关键形状。</p>
      </form> : <p className="text-[10px] text-slate-400">此层由单一骨骼控制，可编辑所属变形器。</p>}
   </section>}
   <svg className="aspect-square w-full rounded-lg border border-violet-400/25 bg-[#121228]" viewBox={box?.rect} aria-label="网格顶点编辑" style={{touchAction:'none'}} onPointerUp={finishDrag} onPointerCancel={finishDrag} onPointerMove={e=>{if(!(e.buttons&1) || !selectedVertices || !dragStartRef.current)return;const point=e.currentTarget.createSVGPoint();point.x=e.clientX;point.y=e.clientY;const matrix=e.currentTarget.getScreenCTM();if(!matrix)return;const p=point.matrixTransform(matrix.inverse());if(keyIndex<0)replacePresent(editVertex(doc,meshID,vertex,p.x,p.y));else attempt(()=>{const next=structuredClone(doc);const v=next.meshes.find(m=>m.id===meshID)!.keyforms!.vertices[keyIndex];v[vertex*2]=p.x;v[vertex*2+1]=p.y;replacePresent(next);});}}>
    {Array.from({length:mesh.indices.length/3},(_,i)=>{const ids=mesh.indices.slice(i*3,i*3+3);return <polygon key={i} points={ids.map(j=>`${selectedVertices?.[j*2]},${selectedVertices?.[j*2+1]}`).join(' ')} fill={bad.has(i)?"#ff5077":heat&&mesh.skinning?heatColor(ids.reduce((sum,k)=>sum+tint(k),0)/3):"none"} fillOpacity={bad.has(i)?1:.56} stroke="#9985ed" strokeWidth={(box?.size??1024)/640}/>;})}
    {Array.from({length:mesh.vertices.length/2},(_,i)=><circle key={i} cx={selectedVertices?.[i*2]} cy={selectedVertices?.[i*2+1]} r={(box?.size??1024)/(vertex===i?72:153)} stroke={vertex===i?'#fc6f99':'#26223e'} strokeWidth={(box?.size??1024)/650} fill={vertex===i?'white':heat&&mesh.skinning?heatColor(tint(i)):'#b2a2ff'} onPointerDown={e=>{dragStartRef.current=doc;setVertex(i);e.currentTarget.ownerSVGElement?.setPointerCapture(e.pointerId);}}/>)}
   </svg>
   <label className="block">关键形状参数<select className="field" value={parameter} onChange={e=>setParameter(e.target.value)}>{doc.parameters.map(p=><option key={p.id}>{p.id}</option>)}</select></label>
   {number('键值',key,setKey)}<button onClick={()=>attempt(()=>{if(selectedVertices)commit(saveKeyShape(doc,meshID,parameter,key,selectedVertices));})}>将当前形状存为参数键</button>
   <label className="block">所属变形器<select className="field" value={mesh.deformer} onChange={e=>mutate(next=>{next.meshes.find(m=>m.id===meshID)!.deformer=e.target.value;})}><option value="">根级</option>{doc.deformers.map(d=><option key={d.id}>{d.id}</option>)}</select></label>
   <div className="flex gap-2">{(['rotation','warp'] as const).map(type=><button key={type} onClick={()=>mutate(next=>{const id=`manual_${type}_${Date.now()}`;const w=doc.canvas.width,h=doc.canvas.height;next.deformers.push(type==='rotation'?{id,type,parent:'',axes:[],keyforms:[{angle:0,origin:[w/2,h/2],scale:1}]}:{id,type,parent:'',rows:1,cols:1,rest:[0,0,w,h],axes:[],grids:[[0,0,w,0,0,h,w,h]]});next.meshes.find(m=>m.id===meshID)!.deformer=id;setDeformerID(id);setControl(0);setWarpKeyIndex(0);setKeyIndex(-1);})}>添加 {type}</button>)}</div>
   <select aria-label="变形器" className="field" value={deformerID} onChange={e=>{setDeformerID(e.target.value);setControl(0);setWarpKeyIndex(0);}}><option value="">选择变形器</option>{doc.deformers.map(d=><option key={d.id}>{d.id}</option>)}</select>
   {deformer&&<>
    <label className="block">父级<select className="field" value={deformer.parent} onChange={e=>attempt(()=>commit(setParent(doc,deformerID,e.target.value)))}><option value="">根级</option>{doc.deformers.filter(d=>d.id!==deformerID).map(d=><option key={d.id}>{d.id}</option>)}</select></label>
    <button onClick={()=>{commit(removeDeformer(doc,deformerID));setDeformerID('');}}>删除变形器并提升子级</button>
    {deformer.type==='rotation'?<>
     <label className="block">变形器关键形状<select className="field" value={control} onChange={e=>setControl(Number(e.target.value))}>{deformer.keyforms.map((_,i)=><option key={i} value={i}>{i}</option>)}</select></label>
     {(['中心 X','中心 Y','角度','缩放'] as const).map((label,i)=>number(label,i<2?deformer.keyforms[control]?.origin[i]??0:i===2?deformer.keyforms[control]?.angle??0:deformer.keyforms[control]?.scale??1,value=>mutate(next=>{const d=next.deformers.find(d=>d.id===deformerID)!;if(d.type!=='rotation')return;const k=d.keyforms[control];if(!k)return;if(i<2)k.origin[i]=value;else if(i===2)k.angle=value;else{if(value<=0)throw Error('缩放必须大于零');k.scale=value;}})))}
    </>:<>
     <label className="block">网格关键形状<select className="field" value={warpKeyIndex} onChange={e=>setWarpKeyIndex(Number(e.target.value))}>{deformer.grids.map((_,i)=><option key={i} value={i}>{i}</option>)}</select></label>
     <label className="block">控制点<select className="field" value={control} onChange={e=>setControl(Number(e.target.value))}>{Array.from({length:(activeWarpGrid?.length??0)/2},(_,i)=><option key={i} value={i}>{i}</option>)}</select></label>
     {[0,1].map(axis=>number(`控制点 ${axis?'Y':'X'}`,activeWarpGrid?.[control*2+axis]??0,value=>mutate(next=>{const d=next.deformers.find(d=>d.id===deformerID)!;if(d.type==='rotation')return;const grid=d.grids[warpKeyIndex]??d.grids[0];if(!grid)return;grid[control*2+axis]=value;})))}
     {[0,1].map(axis=>number(`变形器中心 ${axis?'Y':'X'}`,(deformer.rest[axis]+deformer.rest[axis+2])/2,value=>mutate(next=>{const d=next.deformers.find(d=>d.id===deformerID)!;if(d.type==='rotation')return;const delta=value-(d.rest[axis]+d.rest[axis+2])/2;d.rest[axis]+=delta;d.rest[axis+2]+=delta;d.grids.forEach(g=>{for(let i=axis;i<g.length;i+=2)g[i]+=delta;});})))}
    </>}
   </>}
  </>}
 </section>;
}
