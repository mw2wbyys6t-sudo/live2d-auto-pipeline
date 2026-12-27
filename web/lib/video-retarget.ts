import type { BindingsDocument } from './live2d-bindings';
import type { Clip } from './animation-editor';
import { bake } from './studio-tools';
import { expressionValues, faceCrop, type VideoEvidence } from './video-face';

type Point={x:number;y:number;z?:number;visibility?:number};
const wrap=(angle:number)=>((angle%360+540)%360)-180;
const angle=(a:Point,b:Point)=>Math.atan2(a.x-b.x,b.y-a.y)*180/Math.PI;
const length=(a:Point,b:Point)=>Math.hypot(a.x-b.x,a.y-b.y);
const clamp=(n:number,max:number)=>Math.min(max,Math.max(-max,n));

type Limb={base:number; bend:number; start:Point; joint:Point; end:Point; sole:Point[]};
export type RetargetRig={
  limbs:Record<string,Limb>; origin:Point; height:number; travel:number;
  active:Set<string>; reach:number;
};
const mid=(a:Point,b:Point)=>({x:(a.x+b.x)*.5,y:(a.y+b.y)*.5});
const unit=(v:number)=>Math.min(1,Math.max(0,v));
const rotate=(p:Point,o:Point,deg:number)=>{
  const t=deg*Math.PI/180,c=Math.cos(t),s=Math.sin(t);
  return {x:o.x+(p.x-o.x)*c-(p.y-o.y)*s,y:o.y+(p.x-o.x)*s+(p.y-o.y)*c};
};

// Extract neutral angles from the very same pivots and silhouettes that
// the preview loads. Old projects without an articulated chain stay usable.
export function retargetRig(doc:BindingsDocument):RetargetRig{
  const active=new Set<string>();
  const pivots=new Map<string,Point>();
  for(const d of doc.deformers){
    for(const [id] of d.axes)active.add(id);
    if(d.type==='rotation'){
      const k=d.keyforms[Math.floor(d.keyforms.length/2)];
      if(k)pivots.set(d.id,{x:k.origin[0],y:k.origin[1]});
    }
  }
  for(const m of doc.meshes)for(const [id] of m.keyforms?.axes??[])active.add(id);
  const h=doc.canvas.height,w=doc.canvas.width;
  const origin=pivots.get('BodyRotationZ')??{x:w/2,y:h/2};
  const rig:RetargetRig={limbs:{},origin,height:h,travel:h*.25,active,reach:w*.5};
  for(const side of ['L','R'])for(const part of ['Arm','Leg']){
    const leg=part==='Leg';
    const start=pivots.get(part+'Rotation_'+side);
    const joint=pivots.get((leg?'LegLowerRotation_':'ForearmRotation_')+side);
    if(!start||!joint)continue;
    const mesh=(leg?['boot','foot','sock','calf']:['hand','cuff','arm_lower'])
      .map(id=>doc.meshes.find(m=>m.id===id+'_'+side)).find(m=>m?.vertices.length);
    if(!mesh)continue;
    const points:Point[]=[];
    for(let i=0;i<mesh.vertices.length;i+=2)points.push({x:mesh.vertices[i],y:mesh.vertices[i+1]});
    points.sort((a,b)=>length(b,joint)-length(a,joint));
    const tip=points.slice(0,Math.max(2,Math.ceil(points.length*.24)));
    const end=tip.reduce((p,v)=>({x:p.x+v.x/tip.length,y:p.y+v.y/tip.length}),{x:0,y:0});
    const base=angle(start,joint);
    rig.limbs[part+side]={base,bend:wrap(angle(joint,end)-base),start,joint,end,sole:leg?points:[]};
    if(!leg)rig.reach=Math.max(rig.reach,Math.abs(start.x-w/2)+length(start,joint)+length(joint,points[0]));
  }
  return rig;
}

// Distinguish a projected short thigh from a knee pointed backwards. Near
// the camera axis the observed direction is undefined, but the length is useful.
export function bodyPose(points:Point[],aspect:number,anchors:Map<number,Point>,rig?:RetargetRig){
  if(!Number.isFinite(aspect)||aspect<=0)return null;
  const p=points.map(v=>({...v,x:v.x*aspect}));
  const ok=(...ids:number[])=>ids.every(i=>p[i]&&Number.isFinite(p[i].x)&&Number.isFinite(p[i].y)
    &&(p[i].visibility??1)>.52);
  if(!ok(11,12,23,24))return null;
  const values:Record<string,number>={};
  const hips=mid(p[23],p[24]),shoulders=mid(p[11],p[12]);
  const torso=length(hips,shoulders);
  if(torso<.012)return null;
  const reference=anchors.get(-1)??{...hips,z:torso};
  anchors.set(-1,reference);
  const scale=Math.max(.02,reference.z??torso);
  const shoulderTilt=wrap(angle(p[12],p[11])+90);
  const lean=angle(shoulders,hips);
  values.ParamBodyAngleZ=clamp(.32*clamp(shoulderTilt,24)+.68*clamp(lean,24),14);
  const depth=(a:number,b:number)=>Math.atan2((p[a].z??0)-(p[b].z??0),
    Math.max(.015,Math.abs(points[a].x-points[b].x)))*180/Math.PI;
  values.ParamBodyAngleX=clamp(.22*depth(11,12)+.09*depth(23,24),15);
  if(ok(2,5)){
    values.ParamAngleZ=clamp(wrap(angle(p[5],p[2])+90)-values.ParamBodyAngleZ,25);
    values.ParamAngleX=clamp(.55*depth(2,5)-values.ParamBodyAngleX*.5,29);
  }
  if(ok(0,7,8)){
    const ears=Math.max(.015,length(p[7],p[8]));
    values.ParamAngleY=clamp(62*((p[7].y+p[8].y)/2-p[0].y)/ears+5,22);
  }
  const crouch=unit((hips.y-reference.y)/scale);
  values.ParamMoveX=clamp((hips.x-reference.x)*1.15/scale,.83);
  values.ParamMoveY=clamp((hips.y-reference.y)/scale,.95);
  values.ParamBodyAngleY=-clamp(7*crouch+Math.max(0,1-torso/scale)*12,12);
  for(const [side,d] of [['L',0],['R',1]] as const){
    const shoulder=11+d;
    values['ParamShoulder'+side]=clamp((shoulders.y-p[shoulder].y)*3/scale,.42);
    for(const [part,start,limit] of [['Arm',11,156],['Leg',23,73]] as const){
      const a=start+d,b=a+2,c=a+4;
      if(!ok(a,b,c)){anchors.delete(c);continue;}
      const leg=part==='Leg';
      const limb=rig?.limbs[part+side];
      const upper=length(p[a],p[b]),lower=length(p[b],p[c]);
      if(lower<scale*.048||(!leg&&upper<scale*.045))continue;
      const observed=angle(p[a],p[b]);
      const lowerAngle=angle(p[b],p[c]);
      const ratio=upper/(scale*(leg ? .84 : .52));
      const depth=unit((.94-ratio)/(leg ? .76 : .48));
      values['Param'+part+side+'Depth']=depth;
      let rotation=observed;
      let bend=wrap(lowerAngle-observed);
      if(leg){
        const pin=anchors.get(c),last=anchors.get(c+100);
        const speed=last?length(last,p[c])/scale:Infinity;
        anchors.set(c+100,p[c]);
        const support=ok(27,28)&&p[c].y>=Math.max(p[27].y,p[28].y)-.13*scale;
        if(pin&&support&&speed<.075&&length(pin,p[c])<scale*.075&&ratio>.72){
          const cos=(length(p[a],pin)**2-upper**2-lower**2)/(2*upper*lower);
          const knee=Math.sign(bend||1)*Math.acos(clamp(cos,1));
          rotation=angle(p[a],pin)-Math.atan2(lower*Math.sin(knee),upper+lower*Math.cos(knee))*180/Math.PI;
          bend=knee*180/Math.PI;
        }else if(support&&speed<.038&&!pin)anchors.set(c,p[c]);
        else if(!support||speed>=.075||!pin||length(pin,p[c])>=scale*.075)anchors.delete(c);
        if(ratio<.55){
          const t=unit((.55-ratio)/.34);
          const frontal=clamp((p[a].x-p[b].x)/scale*83,34);
          rotation=clamp(rotation,62)*(1-t)+frontal*t;
          bend=wrap(lowerAngle-rotation);
        }
      }
      const key='Param'+part+side;
      const turn=clamp(wrap(rotation-values.ParamBodyAngleZ-(limb?.base??0)),limit);
      values[key+'A']=turn;
      values[key+'B']=clamp(wrap(bend-(limb?.bend??0)),leg?110:134);
    }
  }
  for(const id of Object.keys(values)){
    if(!Number.isFinite(values[id])||(rig&&rig.active.size&&!rig.active.has(id)))delete values[id];
  }
  return values;
}

// Apply the finished angles to the actual boot vertices. Grounding after
// interpolation avoids reintroducing heel drift between video samples.
export function groundContacts(clip:Clip,rig:RetargetRig,flight:number[]=[]){
  const tracks=new Map(clip.tracks.map(t=>[t.id,t.frames]));
  const vertical=tracks.get('ParamMoveY');
  if(!vertical||!rig.limbs.LegL||!rig.limbs.LegR||!rig.travel)return;
  if(!['ParamLegLA','ParamLegLB','ParamLegRA','ParamLegRB'].every(id=>tracks.has(id)))return;
  const floor=Math.max(...['LegL','LegR'].map(side=>rig.limbs[side].sole.reduce(
    (y,p)=>Math.max(y,p.y),0)));
  for(const [i,frame] of vertical.entries()){
    const value=(id:string)=>tracks.get(id)?.[i]?.value??0;
    let lowest=-Infinity;
    for(const id of ['LegL','LegR']){
      const {start,joint,sole}=rig.limbs[id];
      const depth=value('Param'+id+'Depth')*.76;
      for(const vertex of sole){
        const v=rotate(vertex,joint,value('Param'+id+'B'));
        const u=rotate({x:v.x+(start.x-joint.x)*depth,y:v.y+(start.y-joint.y)*depth},
                        start,value('Param'+id+'A'));
        lowest=Math.max(lowest,rotate(u,rig.origin,value('ParamBodyAngleZ')).y);
      }
    }
    const clock=frame.time*15;
    const a=flight[Math.floor(clock)]??0,b=flight[Math.ceil(clock)]??a;
    const jump=a+(b-a)*(clock-Math.floor(clock));
    if(Number.isFinite(lowest))frame.value=clamp((floor-lowest)/rig.travel-jump,1);
  }
}

// Damped response to measured motion. Export ordinary editable curves only
// for channels that this particular model actually binds.
function followThrough(clip:Clip,rig:RetargetRig,ids:string[]){
  const tracks=new Map(clip.tracks.map(t=>[t.id,t.frames]));
  const time=tracks.get('ParamBodyAngleZ');
  if(!time)return;
  const value=(id:string,i:number)=>tracks.get(id)?.[Math.max(0,i)]?.value??0;
  for(const id of ids){
    if(!rig.active.has(id)||!/^Param(Hair.*Swing|HairSwing|Skirt.*Swing)/.test(id))continue;
    const skirt=id.includes('Skirt'),slow=/Back|Hem/.test(id);
    let x=0,v=0;
    const frames=time.map((f,i)=>{
      const dt=i===0?0:Math.min(.05,f.time-time[i-1].time);
      const delta=(id:string)=>value(id,i)-value(id,i-1);
      const turn=delta('ParamBodyAngleZ')+(skirt?0:delta('ParamAngleZ')+.3*delta('ParamAngleX'));
      const impulse=clamp(-turn*(skirt?1.8:3.4)-delta('ParamMoveX')*(skirt?75:140),skirt?9:26);
      const speed=slow?11:16;
      v+=dt*((impulse-x)*speed*speed-1.1*speed*v);
      x=clamp(x+dt*v,skirt?10:30);
      return {time:f.time,value:x,type:0};
    });
    if(frames.some(f=>Math.abs(f.value)>.04))clip.tracks.push({id,frames});
  }
}

export async function extractMotion(file:File,ids:string[],report:(s:string)=>void,signal:AbortSignal,rig?:RetargetRig,
  onEvidence?:(data:VideoEvidence)=>void):Promise<Clip>{
  const {FilesetResolver,PoseLandmarker,FaceLandmarker}=await import('@mediapipe/tasks-vision');
  const video=document.createElement('video');
  video.muted=true;video.preload='auto';
  const url=URL.createObjectURL(file);
  let tracker:import('@mediapipe/tasks-vision').PoseLandmarker|undefined;
  let face:import('@mediapipe/tasks-vision').FaceLandmarker|undefined;
  const crop=document.createElement('canvas');
  crop.width=crop.height=384;
  const context=crop.getContext('2d',{willReadFrequently:true});
  const evidence:VideoEvidence={sampled:0,poseFrames:0,faceFrames:0,smallFaceFrames:0,faceChannels:0};
  const faceIds=new Set<string>();
  const anchors=new Map<number,Point>();
  const frames:{time:number;values:Record<string,number>}[]=[];
  const flight:number[]=[];
  const wait=(event:string)=>new Promise<void>((resolve,reject)=>{
    const timeout=setTimeout(()=>done(false),15000);
    const done=(ok:boolean)=>{
      clearTimeout(timeout);video.onloadeddata=null;video.onseeked=null;video.onerror=null;
      ok?resolve():reject(Error('视频解码失败或超时'));
    };
    if(event==='load')video.onloadeddata=()=>done(true);else video.onseeked=()=>done(true);
    video.onerror=()=>done(false);
  });
  try{
    const loading=wait('load');video.src=url;await loading;
    if(!Number.isFinite(video.duration)||video.duration>60)throw Error('请选择 60 秒以内的全身视频');
    signal.throwIfAborted();
    const vision=await FilesetResolver.forVisionTasks('/vision');
    tracker=await PoseLandmarker.createFromOptions(vision,{baseOptions:{modelAssetPath:'/vision/pose.task'},runningMode:'VIDEO',numPoses:1});
    if(context && ids.some(id=>/^Param(Eye|Mouth|Brow|Cheek)/.test(id))){
      try {
        const response=await fetch('/api/tracking/face.task',{signal});
        if(!response.ok)throw Error('本机缺少已校验的面部模型');
        const modelAssetBuffer=new Uint8Array(await response.arrayBuffer());
        face=await FaceLandmarker.createFromOptions(vision,{baseOptions:{modelAssetBuffer},
          runningMode:'VIDEO',numFaces:1,outputFaceBlendshapes:true,minFaceDetectionConfidence:.45,
          minTrackingConfidence:.45});
      } catch(e) {
        signal.throwIfAborted();
        evidence.faceError='面部模型未加载，仅提取姿态';
        report(evidence.faceError);
      }
    }
    const last:Record<string,number>={};
    const previous:Record<string,number>={};
    for(let i=0;i<video.duration*15;i++){
      signal.throwIfAborted();
      if(i){const ready=wait('seek');video.currentTime=i/15;await ready;}
      const p=tracker.detectForVideo(video,Math.round(i*1000/15)).landmarks[0];
      evidence.sampled++;
      const pose=p&&bodyPose(p,video.videoWidth/video.videoHeight,anchors,rig);
      if(!pose){
        for(const k of [...anchors.keys()])if(k>=0)anchors.delete(k);
        continue;
      }
      const ref=anchors.get(-1);
      evidence.poseFrames++;
      if(face&&context){
        const roi=faceCrop(p,video.videoWidth,video.videoHeight);
        if(roi){
          context.drawImage(video,roi.x,roi.y,roi.side,roi.side,0,0,crop.width,crop.height);
          const scores=face.detectForVideo(crop,Math.round(i*1000/15)).faceBlendshapes[0]?.categories;
          const expression=scores&&expressionValues(scores);
          if(expression){
            evidence.faceFrames++;
            if(roi.faceWidth<48)evidence.smallFaceFrames++;
            for(const [key,value] of Object.entries(expression)){
              if(ids.includes(key)&&(!rig?.active.size||rig.active.has(key))){
                pose[key]=value;
                faceIds.add(key);
              }
            }
          }
        }
      }
      if(ref&&ref.z&&p[27]?.visibility>.55&&p[28]?.visibility>.55){
        const y=Math.max(p[27].y,p[28].y);
        const floor=anchors.get(-2)??{x:0,y};
        anchors.set(-2,floor);
        const rise=Math.min(floor.y-y,ref.y-(p[23].y+p[24].y)*.5);
        flight[i]=unit((rise/ref.z-.055)*1.12);
      }
      const values:Record<string,number>={};
      for(const id of ids){
        if(!(id in pose)) continue;
        const v=pose[id],prev=last[id]??v;
        const joint=/(Arm|Leg)[LR][AB]$/.test(id);
        const cap=id.includes('Shoulder') ? .32 : id.includes('Depth') ? .43 :
          id.includes('Move') ? .16 : joint ? 45 : 10;
        const raw=joint&&Math.abs(v-prev)>260&&Math.abs(prev)>95?Math.sign(prev)*Math.abs(v):v;
        const delta=clamp(raw-prev,cap);
        const smoothing=faceIds.has(id)?(/Open/.test(id)?.92:.62):.30+.54*Math.min(1,Math.abs(delta)/cap);
        const step=clamp(delta*smoothing+.13*(prev-(previous[id]??prev)),cap);
        previous[id]=prev;
        const next=prev+step;
        values[id]=last[id]=Math.max(Math.min(prev,raw),Math.min(Math.max(prev,raw),next));
      }
      frames.push({time:i/15,values});
      if(i%5===0)report('本机视频分析 '+Math.round(i/15/video.duration*100)+'% · 表情 '+evidence.faceFrames+' 帧');
    }
    if(frames.length<Math.max(3,video.duration*8))throw Error('有效姿态不足，请保持单人全身入镜');
    // Keep a short occlusion from deleting an entire limb channel. Never
    // synthesize a long segment with no visibility evidence.
    const usable=frames.map(f=>({time:f.time,values:{...f.values}}));
    for(const id of ids){
      const seen=frames.flatMap((f,i)=>Number.isFinite(f.values[id])?[i]:[]);
      if(seen.length<frames.length*.8){
        if(faceIds.has(id))for(const frame of usable)delete frame.values[id];
        continue;
      }
      let cursor=0;
      for(let i=0;i<usable.length;i++){
        if(Number.isFinite(usable[i].values[id]))continue;
        while(cursor<seen.length && seen[cursor]<i)cursor++;
        const left=frames[seen[Math.max(0,cursor-1)]];
        const right=frames[seen[Math.min(seen.length-1,cursor)]];
        if(Math.max(Math.abs(usable[i].time-left.time),Math.abs(usable[i].time-right.time))>.4)continue;
        const t=left===right?0:(usable[i].time-left.time)/(right.time-left.time);
        usable[i].values[id]=left.values[id]*(1-t)+right.values[id]*t;
      }
    }
    if(usable.some((f,i)=>i>0 && f.time-usable[i-1].time>.55))throw Error('人物跟踪中断超过半秒，请分段导入');
    // Symmetric smoothing does not delay beats. Densify to 30 Hz using
    // monotone Hermite interpolation, never overshoot the sampled extremes.
    const tracks=bake(usable).tracks;
    const dense=tracks.map(({id,frames})=>{
      const smooth=frames.map((f,i)=>({...f,value:i===0||i===frames.length-1?f.value:
        .18*frames[i-1].value+.64*f.value+.18*frames[i+1].value}));
      const slopes=smooth.slice(1).map((f,i)=>(f.value-smooth[i].value)/(f.time-smooth[i].time));
      const tangent=(i:number)=>{
        const a=slopes[i-1]??slopes[i], b=slopes[i]??a;
        return a*b>0?2*a*b/(a+b):0;
      };
      return {id,frames:smooth.flatMap((f,i)=>{
        const next=smooth[i+1];
        if(!next)return [f];
        const dt=next.time-f.time, n=Math.round(30*dt);
        return Array.from({length:n},(_,j)=>{
          const t=j/n,u=1-t;
          return {...f,time:f.time+dt*t,value:f.value+(next.value-f.value)*t*t*(3-2*t)
            +dt*t*u*(u*tangent(i)-t*tangent(i+1))};
        });
      })};
    });
    const clip:Clip={duration:usable[usable.length-1].time,loop:false,tracks:dense};
    if(!clip.tracks.some(t=>/Arm|Leg/.test(t.id)))throw Error('没有连续可用的四肢轨道，请检查遮挡与模型绑定');
    if(rig){
      groundContacts(clip,rig,flight);
      followThrough(clip,rig,ids);
    }
    if(clip.tracks[0]?.frames[0]?.time>0){
      for(const t of clip.tracks)t.frames.unshift({...t.frames[0],time:0});
    }
    evidence.faceChannels=clip.tracks.filter(t=>faceIds.has(t.id)).length;
    onEvidence?.(evidence);
    return clip;
  }finally{
    face?.close();tracker?.close();video.removeAttribute('src');video.load();URL.revokeObjectURL(url);
  }
}
