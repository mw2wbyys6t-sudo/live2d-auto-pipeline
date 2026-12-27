import test from 'node:test';
import assert from 'node:assert/strict';
import {refine,invalidTriangles,bake,extendColor,performanceClip} from './studio-tools';
import {encodeClip,readClip} from './animation-editor';

test('UVs and every key follow local subdivision without mutating the source',()=>{
 const base={id:'eye',part:'eye',vertices:[0,0,6,0,0,6],uvs:[0,0,1,0,0,1],indices:[0,1,2],drawOrder:0,opacity:1,texture:0,deformer:''};
 const m=refine({...base,keyforms:{axes:[['X',[1]]],vertices:[[3,0,9,0,3,6]]}},1);
 assert.deepEqual(m.vertices.slice(-2),[2,2]);
 assert.deepEqual(m.uvs.slice(-2),[1/3,1/3]);
 assert.deepEqual(m.keyforms?.vertices[0].slice(-2),[5,2]);
 assert.equal(m.indices.length,9);
 assert.equal(invalidTriangles(m).size,0);
 assert.equal(invalidTriangles(base,[0,0,0,6,6,0]).size,1);
 assert.equal(base.vertices.length,6);
});
test('only connected masked transparent pixels are filled',()=>{
 const src=new Uint8ClampedArray(24);src.set([46,35,84,255]);
 const result=extendColor(src,new Uint8Array([1,1,1,0,0,1]),6);
 assert.equal(result.count,2);assert.equal(result.pixels[8],46);assert.equal(src[8],0);
});
for(const kind of ['舞步','转头微笑'])test(kind+' motion3 roundtrip',()=>{
 const clip=performanceClip(kind,['ParamAngleX','ParamArmLA','ParamEyeLOpen'],.8);
 const back=readClip(JSON.stringify(encodeClip(clip)));
 assert.deepEqual(JSON.parse(JSON.stringify(back.tracks)),JSON.parse(JSON.stringify(clip.tracks)));
 assert.equal(back.loop,clip.loop);
});
test('capture drops missing channels and rejects empty streams',()=>{
 assert.throws(()=>bake([]));
 const clip=bake([{time:0,values:{a:0,b:.2}},{time:.1,values:{a:.8}}]);
 assert.equal(clip.tracks.length,1);
 assert.equal(readClip(JSON.stringify(encodeClip(clip))).duration,.1);
});
