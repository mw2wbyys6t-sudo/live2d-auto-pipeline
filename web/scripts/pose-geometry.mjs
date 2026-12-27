// Evaluate the same exported bindings and interpolation used by the workbench.
import { readFileSync, readdirSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { applyDeformerChain, blendFlat, blendScalar, keyformTerms } from '../lib/live2d-bindings.ts'
const folder = process.argv[2]
const read = suffix => JSON.parse(readFileSync(join(folder, readdirSync(folder).find(f=>f.endsWith(suffix))), 'utf8'))
const doc=read('.bindings.json')
const defs=new Map(doc.deformers.map(d=>[d.id,d]))
const find=id=>defs.get(id)
const defaults=Object.fromEntries(doc.parameters.map(p=>[p.id,p.default]))
const poses=[['rest',{}]]
for (const p of doc.parameters) for(const v of [p.min,p.max]) if(v!==p.default) poses.push([p.id+'='+v,{[p.id]:v}])
for(const a of [-1,1]) for(const b of [-1,1]) poses.push(['corner'+a+','+b,{ParamAngleX:a*30,ParamAngleY:b*30,ParamAngleZ:20*b,ParamBodyAngleZ:-10*a,ParamEyeLOpen:0,ParamMouthOpenY:1}])
if (process.argv[3]) {
 const motion=JSON.parse(readFileSync(process.argv[3],'utf8'))
 const curves=motion.Curves.filter(c=>c.Target==='Parameter').map(c=>{
  const s=c.Segments, points=[[s[0],s[1]]]
  for(let i=2;i<s.length;i+=3){ if(s[i]!==0) throw Error('Expected linear video export');points.push([s[i+1],s[i+2]]) }
  return [c.Id,points]
 })
 for(let t=0;t<=motion.Meta.Duration+1e-5;t+=1/15){
  poses.push(['dance@'+t.toFixed(3),Object.fromEntries(curves.map(([id,points])=>{
   let i=points.findIndex(([time])=>time>=t)
   if(i<=0) return [id,points[i===0?0:points.length-1][1]]
   let [x,y]=points[i-1], [u,v]=points[i]
   return [id,y+(v-y)*(t-x)/(u-x)]
  }))])
 }
}
const frames={}, traces=[]
const wanted=/^(rest|corner|dance@|ParamAngle[XYZ]=|ParamEye[LR]Open=0|ParamMouthOpenY=1|ParamBodyAngleX=15|ParamArmLB=135|ParamHairFront=)/
if(process.env.EXTENDED==='1'){
 for(let i=0;i<160;i++){
  const pose={}
  for(const [j,p] of doc.parameters.entries()){
    const t=(.5+.5*Math.sin(17.31*i+Math.cos(i*.2+j)*3.67+j*1.65))
    pose[p.id]=p.min+(p.max-p.min)*t
  }
  poses.push(['mix'+i,pose])
 }
}
const area=(a,b,c,v)=> (v[2*b]-v[2*a])*(v[2*c+1]-v[2*a+1])-(v[2*b+1]-v[2*a+1])*(v[2*c]-v[2*a])
const state={},rest={},issues={},response={}
for(const [name,params] of poses){
 const value=id=>params[id]??defaults[id]??0
 const grids=new Map(),rot=new Map()
 for(const d of defs.values()){
  const ts=keyformTerms(d.axes,value)
  if(d.type==='rotation'){
   const k={angle:0,scale:0,origin:[0,0]}
   for(const t of ts){const f=d.keyforms[t.index];for(const a of ['angle','scale']) k[a]+=t.weight*f[a];for(let i=0;i<2;i++) k.origin[i]+=t.weight*f.origin[i]}
   rot.set(d.id,ts.length?k:d.keyforms[0])
  }else{
   const grid=new Float32Array(d.grids[0])
   if(ts.length)blendFlat(ts,d.grids,grid)
   grids.set(d.id,grid)
  }
 }
 for(const m of doc.meshes){
  const v=new Float32Array(m.vertices), idx=m.indices, out={x:0,y:0}
  let op=m.opacity
  if(m.keyforms){
   const ts=keyformTerms(m.keyforms.axes,value)
   if(ts.length){blendFlat(ts,m.keyforms.vertices,v);if(m.keyforms.opacities) op=blendScalar(ts,m.keyforms.opacities)}
  }
  for(let i=0;i<v.length;i+=2){
   applyDeformerChain(v[i],v[i+1],find(m.deformer),find,d=>grids.get(d.id),out,d=>rot.get(d.id))
   v[i]=out.x;v[i+1]=out.y
  }
  if(process.argv[4]&&wanted.test(name))(frames[name]??={})[m.id]=[op,Array.from(v,x=>Math.round(x*1000)/1000)]
  if(!v.every(Number.isFinite)) throw Error(m.id+' nonfinite')
  if(name==='rest'){rest[m.id]=v;state[m.id]=op}
  let shift=0,flip=0,flat=0,stretch=0
  const ref=rest[m.id]
  for(let i=0;i<v.length;i+=2) shift=Math.max(shift,Math.hypot(v[i]-ref[i],v[i+1]-ref[i+1]))
  if(shift>.01 || Math.abs(op-state[m.id])>.001) (response[name]??={})[m.id]=[+shift.toFixed(3),+(op-state[m.id]).toFixed(3)]
  if(op<=0 && name!=='rest')continue
  for(let j=0;j<idx.length;j+=3){
   const a=idx[j],b=idx[j+1],c=idx[j+2],r=area(a,b,c,ref),d=area(a,b,c,v)
   if(!Number.isFinite(d))throw Error(m.id+' invalid index')
   if(Math.abs(r)<1e-6)flat++
   else if(r*d<=0){
    flip++
    if(traces.length<80)traces.push({name,layer:m.id,triangle:j/3,indices:[a,b,c],r,d,
      base:[a,b,c].map(i=>[ref[2*i],ref[2*i+1]]),current:[a,b,c].map(i=>[v[2*i],v[2*i+1]])})
   }
   else if(Math.abs(d/r)>4)stretch++
  }
  if(flat+flip+stretch) (issues[name]??={})[m.id]={flat,flip,stretch}
 }
}
if(process.argv[4])writeFileSync(process.argv[4],JSON.stringify(frames))
console.log(JSON.stringify({poses:poses.length,meshCount:doc.meshes.length,issues,traces,response}))
