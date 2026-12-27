import test from 'node:test';
import assert from 'node:assert/strict';
import { brushMask, splitLayer, mergeLayers, patchLayer, historyPush, hydrateSourceLayer, maskHistoryPush, undo, redo, type EditHistory } from './layer-edit';

test('selection addition/subtraction and split preserve pixels', () => {
  const mask = new Uint8Array(4);
  brushMask(mask, 2, 2, 0, 0, 0.6, true);
  assert.deepEqual([...mask], [1, 0, 0, 0]);
  brushMask(mask, 2, 2, 0, 0, 0.6, false);
  assert.equal(mask[0], 0);
  mask[0] = 1;
  const layer = { name: 'face', pixels: new Uint8ClampedArray([255,0,0,255, 0,255,0,255, 0,0,0,0, 0,0,0,0]), visible: true, opacity: 1 };
  const [source, part] = splitLayer(layer, mask, 'eye');
  assert.equal(source.pixels[3], 0);
  assert.equal(part.pixels[3], 255);
  const merged = mergeLayers([source, part], 'merged');
  assert.deepEqual(merged.pixels, layer.pixels);
});

test('patch and undo redo retain independent snapshots', () => {
  const layer = { name: 'face', pixels: new Uint8ClampedArray(16), visible: true, opacity: 1 };
  const patched = patchLayer(layer, new Uint8Array([1,0,0,0]), [12,34,56,255]);
  assert.equal(layer.pixels[3], 0);
  assert.deepEqual([...patched.pixels.slice(0,4)], [12,34,56,255]);
  const state = { past: [] as typeof layer[][], present: [layer], future: [] as typeof layer[][] };
  const next = historyPush(state, [patched]);
  assert.equal(undo(next).present[0].pixels[3], 0);
  assert.equal(redo(undo(next)).present[0].pixels[3], 255);
});

test('undo storage accounts for shared buffers and bounds changed allocations', () => {
  const make = (value: number) => ({ name: 'face', pixels: new Uint8ClampedArray(16).fill(value), visible: true, opacity: 1 });
  const one = make(1), two = make(2), three = make(3), four = make(4);
  let state: EditHistory = { past: [], present: [one], future: [] };
  state = historyPush(state, [two], 32);
  state = historyPush(state, [three], 32);
  state = historyPush(state, [four], 32);
  assert.equal(state.past.length, 2);
  assert.equal(state.past[0][0].pixels[0], 2);
  for (let i=0;i<40;i++) state = historyPush(state, [{...four, name: 'name-'+i}], 32);
  assert.equal(state.past.length, 20);
  assert.ok(state.past.every(snapshot=>snapshot[0].pixels===four.pixels));
  assert.equal(historyPush(state, [make(5)], 0).past.length, 0);
});

test('lazy source hydration releases other unedited pixels and retains modified layers',()=>{
  const first={name:'face',url:'/face.png',sha256:'hash'};
  const second={name:'hair',url:'/hair.png',sha256:'hash2'};
  const state:EditHistory={past:[],future:[],present:[
    {name:'face',source:first,pixels:new Uint8ClampedArray(16),visible:true,opacity:1},
    {name:'hair',source:second,pixels:new Uint8ClampedArray(0),visible:true,opacity:1},
    {name:'edited',pixels:new Uint8ClampedArray(16).fill(8),visible:true,opacity:1},
  ]};
  const pixels=new Uint8ClampedArray(16).fill(7);
  const loaded=hydrateSourceLayer(state,1,second,pixels);
  assert.equal(loaded.present[0].pixels.length,0);
  assert.equal(loaded.present[1].pixels,pixels);
  assert.equal(loaded.present[2],state.present[2]);
  assert.equal(hydrateSourceLayer(state,1,first,pixels),state);
  assert.equal(hydrateSourceLayer(loaded,1,second,new Uint8ClampedArray(16)),loaded);
  const patched=patchLayer(loaded.present[1],new Uint8Array([1,0,0,0]),[1,2,3,255]);
  assert.equal(patched.source,undefined);
  assert.ok(splitLayer(loaded.present[1],new Uint8Array([1,0,0,0]),'strand').every(layer=>!layer.source));
  assert.throws(()=>patchLayer(state.present[1],new Uint8Array(4),[1,2,3,255]),/加载/);
});

test('mask history uses a byte budget as well as a step count',()=>{
  let history:Uint8Array[]=[];
  for(let i=0;i<40;i++)history=maskHistoryPush(history,new Uint8Array(16).fill(i),32);
  assert.equal(history.length,2);
  assert.equal(history[0][0],38);
  assert.equal(history[1][0],39);
  assert.equal(maskHistoryPush(history,new Uint8Array(64),32).length,0);
});
