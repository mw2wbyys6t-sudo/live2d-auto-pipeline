import { applyRotation, sampleWarpGrid, type BindingsDocument, type BindingsDeformer, type BindingsMesh } from './live2d-bindings';
import { invalidTriangles } from './studio-tools';

function localTransform(d:BindingsDeformer,index:number) {
  const out={x:0,y:0};
  if(d.type==='rotation'){
    const frame=d.keyforms[index];
    return (x:number,y:number)=>{
      applyRotation(x,y,d.baseAngle||0,frame,out);
      return [out.x,out.y];
    };
  }
  const grid=new Float32Array(d.grids[index]), [x0,y0,x1,y1]=d.rest;
  return (x:number,y:number)=>{
    sampleWarpGrid(grid,d.rows,d.cols,(x-x0)/(x1-x0),(y-y0)/(y1-y0),out);
    return [out.x,out.y];
  };
}

// Invert the local piecewise affine field at a moved point, so the corrected
// key is compiled through the original parent chain exactly once.
function inverse(at:(x:number,y:number)=>number[],x:number,y:number,tx:number,ty:number){
  for(let i=0;i<7;i++){
    const [px,py]=at(x,y);
    if(Math.hypot(tx-px,ty-py)<.002)return [x,y];
    const [ux,uy]=at(x+.01,y), [vx,vy]=at(x,y+.01);
    const a=ux-px,b=vx-px,c=uy-py,d=vy-py,det=a*d-b*c;
    if(Math.abs(det)<1e-10)break;
    x+=.01*(d*(tx-px)-b*(ty-py))/det;
    y+=.01*(a*(ty-py)-c*(tx-px))/det;
  }
  throw Error('局部形变无法求逆，请减小调整量');
}

function neighbourhood(mesh:BindingsMesh,index:number,steps:number){
  const visited=new Map([[index,0]]);
  for(let depth=1;depth<=steps;depth++){
    for(let i=0;i<mesh.indices.length;i+=3){
      const tri=mesh.indices.slice(i,i+3);
      if(tri.some(v=>visited.get(v)===depth-1))for(const v of tri)
        if(!visited.has(v))visited.set(v,depth);
    }
  }
  return visited;
}

export function paintWeights(doc:BindingsDocument,id:string,index:number,value:number,steps=0){
  const next=structuredClone(doc);
  const mesh=next.meshes.find(m=>m.id===id), skin=mesh?.skinning;
  if(!mesh || !skin?.weights[index] || skin.bone_names.length!==2 ||
     !Number.isInteger(steps)||steps<0||steps>6 || !Number.isFinite(value) || value<0||value>1)
    throw Error('需要有效的双骨骼权重和网格顶点');
  const def=next.deformers.find(d=>d.id===mesh.deformer);
  const keys=mesh.keyforms;
  const local=def?.axes.length && (!keys || JSON.stringify(keys.axes)===JSON.stringify(def.axes));
  if(!local && !keys)throw Error('此网格没有可调整的驱动关键形状');
  if(local && def && !keys){
    const count=def.type==='rotation'?def.keyforms.length:def.grids.length;
    mesh.keyforms={axes:structuredClone(def.axes),vertices:Array.from({length:count},()=>[...mesh.vertices])};
  }
  const shapes=mesh.keyforms!.vertices;
  const group=neighbourhood(mesh,index,steps);
  const delta=value-skin.weights[index][0];
  const changes=[...group].map(([v,distance])=>{
    const prev=skin.weights[v][0];
    const w=Math.max(0,Math.min(1,prev+delta*(1-distance/(steps+1))));
    skin.weights[v]=[w,1-w];
    return {v,prev,w};
  });
  for(const [key,points] of shapes.entries()){
    const transform=local && def?localTransform(def,key):null;
    for(const {v,prev,w} of changes){
      const x=mesh.vertices[2*v],y=mesh.vertices[2*v+1];
      if(Math.abs(w-prev)<1e-7)continue;
      if(transform){
        const [px,py]=transform(points[2*v],points[2*v+1]);
        const [bx,by]=transform(x,y);
        const [u,r]=inverse(transform,points[2*v],points[2*v+1],px+(w-prev)*(bx-x),py+(w-prev)*(by-y));
        points[2*v]=u;points[2*v+1]=r;
      }else{
        if(prev<=1e-7 || w<=1e-7)throw Error('已有独立关键形状的影响值需大于零');
        points[2*v]=x+(points[2*v]-x)*w/prev;
        points[2*v+1]=y+(points[2*v+1]-y)*w/prev;
      }
    }
    if(invalidTriangles(mesh,points).size)throw Error('权重调整将导致关键形状翻转，请减小改动或扩大笔刷范围');
    if(transform){
      const mapped:number[]=[];
      for(let j=0;j<points.length;j+=2)mapped.push(...transform(points[j],points[j+1]));
      if(invalidTriangles(mesh,mapped).size)throw Error('变形后的三角面将翻转，本次修改已取消');
    }
  }
  skin.method='manual_keyforms';
  return next;
}
