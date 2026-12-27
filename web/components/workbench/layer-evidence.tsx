import { useEffect, useRef, useState } from 'react';
import type { LayerInfo } from '../../types';

const kinds = {
  source: { label: '原始分割', tint: [158, 132, 255] },
  fill: { label: '遮挡补画', tint: [255, 91, 150] },
  derived: { label: '构造像素', tint: [49, 219, 186] },
};
type Kind = keyof typeof kinds;
type Evidence = {
  id: string; file: string; status: string; provenance?: string;
  completion_method?: string; completion_content_score?: number;
  completion_info?: { correction?: { basis?: string }; candidates?: Record<string, { content_score?: number }> };
  segmentation_evidence?: { supported_pixels: number; visible_pixels: number; support_fraction: number };
  split_warnings?: string[]; completion_semantic_flags?: string[];
  masks?: Partial<Record<Kind, string>>;
};

function outputBase(image?: string) {
  if (!image || typeof window === 'undefined') return '';
  const service = (window as Window & {__LIVE2D_API_URL__?:string}).__LIVE2D_API_URL__ || window.location.href;
  try {
    const url = new URL(image, service);
    if (url.origin !== new URL(service).origin || !url.pathname.startsWith('/output/')) return '';
    return new URL('.', url).href;
  } catch { return ''; }
}

export function useEvidence(layer?: LayerInfo | null) {
  const base = outputBase(layer?.imageUrl);
  const [state,set] = useState<{base: string; entries: Evidence[]; reasons: string[]}>({base:'',entries:[],reasons:[]});
  useEffect(() => {
    if (!base) return;
    const ctrl = new AbortController();
    void fetch(base+'layer_manifest.json',{signal:ctrl.signal,cache:'no-store'})
      .then(res => res.ok ? res.json() : null)
      .then(data => {
        if (!ctrl.signal.aborted && Array.isArray(data?.layers)) set({base,entries:data.layers,reasons:data.geometry_quality?.reasons || []});
      }).catch(()=>{ /* A manually saved legacy project may have no manifest. */ });
    return ()=>ctrl.abort();
  }, [base]);
  const entry = base && base===state.base ? state.entries.find(e=>e.id===layer?.name || e.file===layer?.name+'.png') : undefined;
  return {base,entry,reasons: entry ? state.reasons.filter(r=>r.includes(entry.id)) : []};
}
type Context = ReturnType<typeof useEvidence>;
export function maskUrl(info:Context, kind:Kind) {
  const file = info.entry?.masks?.[kind];
  return file && /^masks\/[\p{L}\p{N}_.-]+\.png$/u.test(file) ? info.base+file : '';
}

export function EvidenceBar({info,active,onChange,count}:{
  info:Context; active:Kind|null; onChange:(k:Kind|null)=>void; count:number|null;
}) {
  const row = info.entry;
  if (!row?.masks) return null;
  const support=row.segmentation_evidence;
  const warnings = [...info.reasons,...(row.split_warnings||[]),...(row.completion_semantic_flags||[])];
  const method = row.completion_method;
  return <div className="flex shrink-0 flex-wrap items-center gap-2 rounded-xl border border-violet-400/20 bg-[#1c1b32] px-3 py-2 text-[11px] text-slate-200" aria-label="分层依据">
    <strong className="max-w-44 truncate" title={row.id}>{row.id}</strong>
    {(Object.keys(kinds) as Kind[]).map(k=>
      <button key={k} type="button" aria-pressed={active===k} disabled={!maskUrl(info,k)}
        className="rounded-md border border-white/10 px-2 py-1 hover:bg-white/10 aria-pressed:bg-violet-400/20 disabled:opacity-40"
        onClick={()=>onChange(active===k?null:k)}>
        <span className="mr-1 inline-block size-2 rounded-full" style={{backgroundColor:'rgb('+kinds[k].tint.join(',')+')'}}/>{kinds[k].label}
      </button>)}
    {active && <a className="text-violet-200 underline underline-offset-2" download={row.id+'.'+active+'.png'} href={maskUrl(info,active)}>
      {count===null?'读取蒙版…':count<0?'读取失败':count.toLocaleString()+' px · 下载'}
    </a>}
    {support && <span title="该层原始像素中，上级语义匹配的比例。细部轮廓仍需核对。">大类支持 {Math.round(support.support_fraction*100)}%</span>}
    {method && <span title={Object.entries(row.completion_info?.candidates||{}).map(([k,v])=>k+' '+v.content_score).join(' / ')}>
      {method==='lama_onnx'?'LaMa':method}{row.completion_info?.correction?.basis?' + 肤色校正':''}
      {typeof row.completion_content_score==='number'?' · 内容 '+row.completion_content_score.toFixed(2):''}
    </span>}
    {(warnings.length>0 || row.status==='manual_required') && <details className="text-amber-300">
      <summary className="cursor-pointer">需复核 · {warnings.length || 1} 项</summary>
      {warnings.length ? warnings.map((reason,i)=><p key={i} className="max-w-md break-words py-1">{reason}</p>) : '请检查本层的像素边界和部件归属。'}
    </details>}
  </div>;
}

export function EvidenceOverlay({info,kind,x,y,onCount}:{
  info:Context; kind:Kind; x:number; y:number; onCount:(n:number|null)=>void;
}) {
  const canvas=useRef<HTMLCanvasElement>(null);
  const url=maskUrl(info,kind);
  useEffect(()=>{
    const dest=canvas.current;
    if (!dest || !url) return;
    let live=true;
    const image=new Image();
    image.crossOrigin='anonymous';
    dest.width=1; dest.height=1;
    onCount(null);
    image.onerror=()=>{if(live)onCount(-1);};
    image.onload=()=>{
      if(!live)return;
      try {
        const w=dest.width=image.naturalWidth, h=dest.height=image.naturalHeight;
        const ctx=dest.getContext('2d',{willReadFrequently:true});
        if(!ctx)throw Error('Canvas');
        ctx.drawImage(image,0,0);
        const pixels=ctx.getImageData(0,0,w,h);
        const d=pixels.data, [r,g,b]=kinds[kind].tint;
        let total=0;
        for(let i=0;i<d.length;i+=4){
          const selected=d[i]>127;
          d[i+3]=selected?184:0;
          if(selected){d[i]=r;d[i+1]=g;d[i+2]=b;total++;}
        }
        ctx.putImageData(pixels,0,0); onCount(total);
      } catch { dest.width=1;onCount(-1); }
    };
    image.src=url;
    return ()=>{live=false;image.onload=null;image.onerror=null;};
  },[url,kind,onCount]);
  return <canvas aria-label={kinds[kind].label+'蒙版'} ref={canvas} className="pointer-events-none absolute inset-0 z-10 h-full w-full object-contain"
    style={{transform:'translate('+x+'px,'+y+'px)'}}/>;
}
