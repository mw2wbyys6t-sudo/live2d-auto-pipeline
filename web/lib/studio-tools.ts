import type { BindingsMesh } from './live2d-bindings';
import type { Clip } from './animation-editor';

// Insert barycentres only inside incident triangles. Shared edges remain unchanged.
export function refine(mesh: BindingsMesh, vertex: number) {
  const m = structuredClone(mesh);
  const arrays = [m.vertices, m.uvs, ...(m.keyforms?.vertices ?? [])];
  m.indices = [];
  for (let i=0;i<mesh.indices.length;i+=3) {
    const tri=mesh.indices.slice(i,i+3);
    if (!tri.includes(vertex)) { m.indices.push(...tri); continue; }
    const [a,b,c]=tri;
    const n=m.vertices.length/2;
    if (n>=32767) throw Error('顶点数超过安全上限');
    for (const data of new Set(arrays)) {
      if (data.length!==2*n) throw Error('关键形或 UV 长度不一致');
      for (const d of [0,1]) data.push((data[2*a+d]+data[2*b+d]+data[2*c+d])/3);
    }
    if(m.skinning){
      const rows=m.skinning.weights;
      if(rows.length!==n)throw Error('权重数量与顶点数不一致');
      rows.push(rows[a].map((weight,j)=>(weight+rows[b][j]+rows[c][j])/3));
    }
    m.indices.push(a,b,n,b,c,n,c,a,n);
  }
  if(m.indices.length===mesh.indices.length) throw Error('孤立点没有相邻三角形');
  return m;
}

export function invalidTriangles(mesh: BindingsMesh, pose=mesh.vertices) {
  const bad=new Set<number>();
  for(let i=0;i<mesh.indices.length;i+=3){
    const [a,b,c]=mesh.indices.slice(i,i+3).map(j=>2*j);
    const area=(v:number[])=>(v[b]-v[a])*(v[c+1]-v[a+1])-(v[c]-v[a])*(v[b+1]-v[a+1]);
    const rest=area(mesh.vertices), current=area(pose);
    if(!Number.isFinite(rest*current)||rest*current<=0||Math.abs(current)<1e-7) bad.add(i/3);
  }
  return bad;
}

// Multi-source flood from visible neighbours, restricted to explicitly selected holes.

// Re-knit the one-ring of an interior vertex. Boundary vertices are kept so
// that deleting a control point cannot silently cut away a piece of the image.
export function removeInterior(mesh: BindingsMesh, vertex: number) {
  const result=structuredClone(mesh), edges=new Map<number,number[]>();
  const kept:number[]=[];
  let winding=0;
  const area=(a:number,b:number,c:number,v=mesh.vertices)=>
    (v[2*b]-v[2*a])*(v[2*c+1]-v[2*a+1])-(v[2*b+1]-v[2*a+1])*(v[2*c]-v[2*a]);
  for(let i=0;i<mesh.indices.length;i+=3){
    const tri=mesh.indices.slice(i,i+3);
    if(!tri.includes(vertex)){kept.push(...tri);continue;}
    const [a,b]=tri.filter(v=>v!==vertex);
    if(a===undefined||b===undefined||a===b)throw Error('当前点附近存在退化面');
    if(!winding)winding=Math.sign(area(tri[0],tri[1],tri[2]));
    edges.set(a,[...(edges.get(a)||[]),b]);
    edges.set(b,[...(edges.get(b)||[]),a]);
  }
  if(edges.size<3 || Array.from(edges.values()).some(v=>v.length!==2))
    throw Error('仅可删除内部顶点，请保留轮廓和接缝。');
  const ring=[Array.from(edges.keys())[0]];
  while(ring.length<edges.size){
    const next=edges.get(ring[ring.length-1])?.find(v=>!ring.includes(v));
    if(next===undefined)throw Error('顶点连接了多块网格，无法安全删除');
    ring.push(next);
  }
  if(!edges.get(ring[0])?.includes(ring[ring.length-1]))throw Error('轮廓未闭合');
  if(Math.sign(area(vertex,ring[0],ring[1]))!==winding)ring.reverse();
  while(ring.length>=3){
    let ok=false;
    for(let j=0;j<ring.length;j++){
      const a=ring[(j+ring.length-1)%ring.length],b=ring[j],c=ring[(j+1)%ring.length];
      if(winding*area(a,b,c)<1e-6)continue;
      const contains=ring.some(v=>v!==a&&v!==b&&v!==c&&winding*area(a,b,v)>=0&&winding*area(b,c,v)>=0&&winding*area(c,a,v)>=0);
      if(contains)continue;
      if(mesh.keyforms?.vertices.some(shape=>winding*area(a,b,c,shape)<1e-6))continue;
      kept.push(a,b,c);
      ring.splice(j,1);ok=true;break;
    }
    if(!ok)throw Error('删除将导致关键形状翻转，请先调整邻接顶点。');
  }
  result.indices=kept.map(v=>v>vertex?v-1:v);
  for(const array of new Set([result.vertices,result.uvs,...(result.keyforms?.vertices||[])]))
    array.splice(2*vertex,2);
  result.skinning?.weights.splice(vertex,1);
  return result;
}

export function heatColor(value:number) {
  const t=Math.max(0,Math.min(1,value));
  return 'hsl('+Math.round(233-217*t)+' 88% 63%)';
}

export function extendColor(src:Uint8ClampedArray,mask:Uint8Array,width:number) {
  if(width<1||mask.length%width||src.length!==mask.length*4) throw Error('尺寸不匹配');
  const pixels=src.slice(), queue=new Uint32Array(mask.length);
  let tail=0;
  function visit(i:number,seed:boolean) {
    const x=i%width;
    for(const j of [x?i-1:-1,x+1<width?i+1:-1,i-width,i+width]){
      if(j<0||j>=mask.length) continue;
      const from=seed?j:i,to=seed?i:j;
      if(mask[to] && pixels[to*4+3]===0 && pixels[from*4+3]>0){
        pixels.copyWithin(to*4,from*4,from*4+4);
        queue[tail++]=to;
        if(seed) break;
      }
    }
  }
  for(let i=0;i<mask.length;i++) if(mask[i]&&!src[i*4+3]) {
    const x=i%width;
    if((x&&src[i*4-1])||(x+1<width&&src[i*4+7])||src[(i-width)*4+3]||src[(i+width)*4+3]) visit(i,true);
  }
  for(let i=0;i<tail;i++) visit(queue[i],false);
  return {pixels,count:tail};
}

export function performanceClip(kind:string,available:string[],strength:number):Clip {
  const dance=kind==='舞步', duration=dance?4:3;
  const tracks:Clip['tracks']=[];
  function add(id:string,values:number[],neutral=0) {
    if(!available.includes(id)) return;
    tracks.push({id,frames:values.map((v,i)=>({type:0,time:i*duration/(values.length-1),value:neutral+(v-neutral)*strength}))});
  }
  if(dance){
    const wave=(id:string,amp:number,delay:number,cycles=2)=>add(id,Array.from({length:121},(_,i)=>amp*Math.sin((i/120*cycles-delay)*2*Math.PI)));
    wave('ParamBodyAngleZ',8,0); wave('ParamBodyAngleX',9,.08);
    wave('ParamAngleZ',-10,.13); wave('ParamAngleX',15,.04);
    for(const side of ['L','R']){
      const phase=side==='L'?0:.5;
      wave('ParamArm'+side+'A',42,phase+.1);
      wave('ParamArm'+side+'B',24,phase+.17,4);
      wave('ParamLeg'+side+'A',13,phase);
      wave('ParamLeg'+side+'B',9,phase+.12);
    }
  } else {
    add('ParamAngleX',[0,4,22,25,12,-7,-21,-18,-3,0]);
    add('ParamAngleY',[0,3,6,1,-4,0]);
    add('ParamAngleZ',[0,0,-5,0,4,0]);
    add('ParamEyeBallX',[0,.7,.6,.3,-.6,-.55,-.2,0]);
    add('ParamBrowLY',[0,.15,.5,.22,0]);
    add('ParamBrowRY',[0,.05,.2,.1,0]);
    add('ParamMouthForm',[0,.1,.45,.85,.7,.15,0]);
    for(const side of ['L','R']) add('ParamEye'+side+'Open',Array.from({length:91},(_,i)=>Math.min(1,Math.abs(i-29)/(i<29?3:5),1-.16*Math.exp(-((i-58)**2)/85))),1);
  }
  if(!tracks.length) throw Error('当前模型没有匹配的参数');
  return {duration,loop:dance,tracks};
}

export function bake(samples:{time:number;values:Record<string,number>}[]):Clip {
  if(samples.length<2) throw Error('至少需要两帧有效面捕数据');
  const duration=samples[samples.length-1].time;
  const tracks=Object.keys(samples[0].values).filter(id=>samples.every(s=>Number.isFinite(s.values[id]))).map(id=>({
    id,frames:samples.map(s=>({time:s.time,value:s.values[id],type:0}))
  }));
  if(!tracks.length||duration<=0) throw Error('无连续参数');
  return {duration,loop:false,tracks};
}
