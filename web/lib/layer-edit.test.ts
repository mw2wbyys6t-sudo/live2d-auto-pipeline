import test from 'node:test';
import assert from 'node:assert/strict';
import { brushMask, splitLayer, mergeLayers, patchLayer, historyPush, undo, redo } from './layer-edit';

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
