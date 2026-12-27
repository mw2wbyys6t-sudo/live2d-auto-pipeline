import {useState} from 'react';
import {rigEditorRequest} from '../../lib/rig-editor';
import {invalidTriangles} from '../../lib/studio-tools';
import {usePreviewRuntime} from '../../lib/preview-runtime';

export function ImageCheck({url}:{url?:string}){
 const [report,set]=useState('');
 async function inspect(){
   if(!url)return;
   try{
     const img=new Image();img.crossOrigin='anonymous';img.src=url;await img.decode();
     const canvas=document.createElement('canvas');
     const w=canvas.width=img.naturalWidth,h=canvas.height=img.naturalHeight;
     const ctx=canvas.getContext('2d',{willReadFrequently:true})!;
     let count=0,edge=0,soft=0;
     for(let y=0;y<h;y+=128){
       const rows=Math.min(128,h-y);
       ctx.drawImage(img,0,y,w,rows,0,0,w,rows);
       const pixels=ctx.getImageData(0,0,w,rows).data;
       for(let i=0;i<w*rows;i++){
         const a=pixels[4*i+3];if(!a)continue;
         count++;
         if(a<255)soft++;
         const row=y+Math.floor(i/w);
         if(!row||row===h-1||i%w===0||i%w===w-1)edge++;
       }
     }
     set(w+' × '+h+' · 半透明像素 '+soft+' · '+(!count?'全透明空图':count===w*h?'无全透明背景，请核对抠图':edge?'边缘触边 '+edge+' 像素，请核对裁切':'主体未触边'));
   }catch{set('无法解码图片或读取透明通道');}
 }
 return <><button disabled={!url} className="btn-soft" onClick={inspect}>检测尺寸与透明边缘</button><p role="status">{url?report:'生成或导入立绘后可检测'}</p></>;
}
export function RigCheck(){
 const rt=usePreviewRuntime();
 const [report,set]=useState('');
 async function scan(){
   try{
     const document=(await rigEditorRequest(rt.modelUrl.split('?')[0])).document;
     const issues:string[]=[];
     let poses=0;
     for(const m of document.meshes){
       const keys=m.keyforms?.vertices??[];
       [m.vertices,...keys].forEach((v,i)=>{
         poses++;
         const bad=invalidTriangles(m,v).size;
         if(bad||!m.indices.length)issues.push(m.id+' / '+(i?'键 '+(i-1):'基础')+' · '+(bad?bad+' 异常面':'空网格'));
       });
     }
     set(document.meshes.length+' 个网格，'+poses+' 个形状，异常 '+issues.length+' 项。'+issues.slice(0,10).join('、'));
   }catch(e){set(String(e));}
 }
 return <>
   <div className="grid grid-cols-3 gap-1">
    {['↖','↑','↗','←','中心','→','↙','↓','↘'].map((label,i)=>
     <button key={i} className="btn-soft" disabled={!rt.modelUrl||rt.trackingOn}
      onClick={()=>rt.playerRef.current?.setParameters({ParamAngleX:30*(i%3-1),ParamAngleY:30*(1-Math.floor(i/3))},2)}>{label}</button>)}
   </div>
   <button className="btn-soft mt-2" disabled={!rt.modelUrl} onClick={scan}>扫描已保存网格和关键形</button>
   <p role="status">{report}</p>
 </>;
}
