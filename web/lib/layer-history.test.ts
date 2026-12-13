import assert from 'node:assert/strict';
import test from 'node:test';
import type { LayerInfo } from '../types';
import {
  canRedo,
  canUndo,
  emptyLayerHistory,
  layersSignature,
  recordEdit,
  redoEdit,
  undoEdit,
} from './layer-history';

const layer = (id: string, visible = true, opacity = 100): LayerInfo =>
  ({ id, name: id, visible, opacity } as LayerInfo);

test('记录一次编辑后可以撤销回原始图层', () => {
  const before = [layer('hair'), layer('body')];
  const after = [layer('hair', false), layer('body')];
  const history = recordEdit(emptyLayerHistory(), before);

  assert.equal(canUndo(history), true);
  assert.equal(canRedo(history), false);

  const step = undoEdit(history, after);
  assert.ok(step);
  assert.deepEqual(step!.layers, before);
  assert.equal(canUndo(step!.history), false);
  assert.equal(canRedo(step!.history), true);
});

test('撤销后可以重做回改动后的图层', () => {
  const before = [layer('hair'), layer('body')];
  const after = [layer('body'), layer('hair')];
  const first = undoEdit(recordEdit(emptyLayerHistory(), before), after);
  assert.ok(first);

  const second = redoEdit(first!.history, first!.layers);
  assert.ok(second);
  assert.deepEqual(second!.layers, after);
  assert.equal(canRedo(second!.history), false);
});

test('新的编辑会清空重做栈', () => {
  const before = [layer('a')];
  const undone = undoEdit(recordEdit(emptyLayerHistory(), before), [layer('a', false)]);
  assert.ok(undone);
  assert.equal(canRedo(undone!.history), true);

  const recorded = recordEdit(undone!.history, undone!.layers);
  assert.equal(canRedo(recorded), false);
});

test('没有历史时撤销与重做都返回 null，不产生空动作', () => {
  const history = emptyLayerHistory();
  assert.equal(undoEdit(history, [layer('a')]), null);
  assert.equal(redoEdit(history, [layer('a')]), null);
});

test('历史深度受上限约束，只丢最旧的一步', () => {
  let history = emptyLayerHistory();
  for (let i = 0; i < 5; i += 1) history = recordEdit(history, [layer(`step-${i}`)], 3);
  assert.equal(history.past.length, 3);
  assert.equal(history.past[0][0].id, 'step-2');
  assert.equal(history.past[2][0].id, 'step-4');
});

test('内容签名能识别顺序、显隐和透明度变化', () => {
  const base = [layer('a'), layer('b')];
  assert.equal(layersSignature(base), layersSignature([layer('a'), layer('b')]));
  assert.notEqual(layersSignature(base), layersSignature([layer('b'), layer('a')]));
  assert.notEqual(layersSignature(base), layersSignature([layer('a', false), layer('b')]));
  assert.notEqual(layersSignature(base), layersSignature([layer('a', true, 50), layer('b')]));
});
