import { useEffect, useRef, useState } from 'react';
import { applyDeformerChain, blendFlat, blendScalar, keyformTerms } from '../lib/live2d-bindings';
import type { BindingsDocument } from '../lib/live2d-bindings';

export default function RigEditorPreview({ document: doc, modelURL, params }: { document: BindingsDocument; modelURL: string; params: Record<string,number> }) {
 const ref=useRef<HTMLCanvasElement>(null);
 const [textures,setTextures]=useState<HTMLImageElement[]>([]);
 const [error,setError]=useState('');
 useEffect(()=>{
  let cancelled=false;
  setError('');
  setTextures([]);
  if(!modelURL)return;
  void (async()=>{
   const base=new URL(modelURL,window.location.href);
   const response=await fetch(base);
   if(!response.ok)throw Error('模型纹理清单读取失败');
   const model=await response.json();
   const files=(model.FileReferences?.Textures as string[]|undefined)||[];
   if(!files.length)throw Error('模型清单缺少图集纹理');
   const loaded: HTMLImageElement[]=await Promise.all(files.map(file=>new Promise<HTMLImageElement>((resolve,reject)=>{const image=new Image();image.crossOrigin='anonymous';image.onload=()=>resolve(image);image.onerror=()=>reject(Error('图集读取失败'));image.src=new URL(file,base).href;})));
   if(!cancelled)setTextures(loaded);
  })().catch(e=>{if(!cancelled)setError(e instanceof Error?e.message:'纹理加载失败');});
  return ()=>{cancelled=true;};
 },[modelURL]);
 useEffect(()=>{
  if(!textures.length)return;
  try{
   const canvas=ref.current;if(!canvas)return;const ctx=canvas.getContext('2d');if(!ctx)throw Error('Canvas 2D 不可用');
   canvas.width=600;canvas.height=600;ctx.clearRect(0,0,600,600);
   const fit=Math.min(600/doc.canvas.width,600/doc.canvas.height);ctx.translate((600-doc.canvas.width*fit)/2,(600-doc.canvas.height*fit)/2);ctx.scale(fit,fit);
   const value=(id:string)=>params[id]??doc.parameters.find(p=>p.id===id)?.default??0;
   const find=(id:string)=>doc.deformers.find(d=>d.id===id);
   const grids=new Map<string,Float32Array>();
   for(const d of doc.deformers){if(d.type==='rotation')continue;const out=new Float32Array(d.grids[0].length);const terms=keyformTerms(d.axes,value);if(terms.length)blendFlat(terms,d.grids,out);else out.set(d.grids[0]);grids.set(d.id,out);}
   const bleed=0.45;
   for(const m of [...doc.meshes].sort((a,b)=>a.drawOrder-b.drawOrder)){
    const image=textures[m.texture];if(!image)throw Error(`缺少图集 ${m.texture}`);
    const verts=new Float32Array(m.vertices);const terms=m.keyforms?keyformTerms(m.keyforms.axes,value):[];if(m.keyforms && terms.length)blendFlat(terms,m.keyforms.vertices,verts);
    const out={x:0,y:0};for(let i=0;i<verts.length;i+=2){applyDeformerChain(verts[i],verts[i+1],find(m.deformer),find,d=>grids.get(d.id)!,out,d=>{const ts=keyformTerms(d.axes,value);if(!ts.length)return d.keyforms[0];const state={angle:0,scale:0,origin:[0,0] as [number,number]};for(const t of ts){const k=d.keyforms[t.index]??d.keyforms[0];state.angle+=k.angle*t.weight;state.scale+=k.scale*t.weight;state.origin[0]+=k.origin[0]*t.weight;state.origin[1]+=k.origin[1]*t.weight;}return state;});verts[i]=out.x;verts[i+1]=out.y;}
    const baseOpacity=typeof m.opacity==='number'?m.opacity:1;
    const rawAlpha=m.keyforms?.opacities && terms.length?blendScalar(terms,m.keyforms.opacities,baseOpacity):baseOpacity;
    ctx.globalAlpha=Math.min(1,Math.max(0,rawAlpha));
    for(let i=0;i<m.indices.length;i+=3){const ids=m.indices.slice(i,i+3);const [a,b,c]=ids;const sx=ids.map(j=>m.uvs[j*2]*image.width),sy=ids.map(j=>m.uvs[j*2+1]*image.height);const dx=[verts[a*2],verts[b*2],verts[c*2]],dy=[verts[a*2+1],verts[b*2+1],verts[c*2+1]];
     const det=sx[0]*(sy[1]-sy[2])+sx[1]*(sy[2]-sy[0])+sx[2]*(sy[0]-sy[1]);if(Math.abs(det)<1e-8)continue;
     const solve=(v:number[])=>[(v[0]*(sy[1]-sy[2])+v[1]*(sy[2]-sy[0])+v[2]*(sy[0]-sy[1]))/det,(v[0]*(sx[2]-sx[1])+v[1]*(sx[0]-sx[2])+v[2]*(sx[1]-sx[0]))/det,(v[0]*(sx[1]*sy[2]-sx[2]*sy[1])+v[1]*(sx[2]*sy[0]-sx[0]*sy[2])+v[2]*(sx[0]*sy[1]-sx[1]*sy[0]))/det];const x=solve(dx),y=solve(dy);
     const cx=(dx[0]+dx[1]+dx[2])/3,cy=(dy[0]+dy[1]+dy[2])/3;
     const ex=dx.map((px,idx)=>{const vx=px-cx,vy=dy[idx]-cy,len=Math.hypot(vx,vy);return len>1e-6?px+vx/len*bleed:px;});
     const ey=dy.map((py,idx)=>{const vx=dx[idx]-cx,vy=py-cy,len=Math.hypot(vx,vy);return len>1e-6?py+vy/len*bleed:py;});
     ctx.save();ctx.beginPath();ctx.moveTo(ex[0],ey[0]);ctx.lineTo(ex[1],ey[1]);ctx.lineTo(ex[2],ey[2]);ctx.closePath();ctx.clip();ctx.transform(x[0],y[0],x[1],y[1],x[2],y[2]);ctx.drawImage(image,0,0);ctx.restore();
    }
   }
   setError('');
  }catch(e){setError(e instanceof Error?e.message:'预览失败');}
 },[doc,params,textures]);
 return <div><canvas ref={ref} aria-label="手工绑定纹理预览" className="w-full rounded border bg-white" />{error&&<p role="alert">{error}</p>}</div>;
}
