import assert from 'node:assert/strict';
import test from 'node:test';
import { GazeController } from './gaze-controller';

test('eyes respond before the head and body and remain within bounds', () => {
  const gaze = new GazeController();
  gaze.setTarget({ x: 1, y: 1 });
  let output = gaze.step(1 / 60)!;
  assert.ok(output.ParamEyeBallX > output.ParamAngleX / 22);
  assert.ok(output.ParamAngleX / 22 > output.ParamBodyAngleX / 3.2);
  for (let i = 0; i < 600; i++) {
    output = gaze.step(1 / 60)!;
    assert.ok(Math.abs(output.ParamEyeBallX) <= 1);
    assert.ok(Math.abs(output.ParamEyeBallY) <= 1);
    assert.ok(Object.values(output).every(Number.isFinite));
  }
  assert.ok(output.ParamAngleX > 21);
  assert.ok(output.ParamBodyAngleX > 3);
});
test('a small target movement does not turn the head or body', () => {
  const gaze = new GazeController();
  gaze.setTarget({ x: 0.15, y: -0.15 });
  let output = gaze.step(1 / 60)!;
  for (let i = 0; i < 120; i++) output = gaze.step(1 / 60)!;
  assert.equal(output.ParamAngleX, 0);
  assert.equal(output.ParamBodyAngleX, 0);
  assert.ok(output.ParamEyeBallX > 0.14);
  assert.ok(output.ParamEyeBallY < -0.14);
});
test('stationary targets remain fixated and clear returns smoothly to neutral', () => {
  const gaze = new GazeController();
  gaze.setTarget({ x: -0.7, y: 0.6 });
  let previous = gaze.step(1 / 60)!;
  for (let i = 0; i < 900; i++) previous = gaze.step(1 / 60)!;
  assert.ok(previous.ParamEyeBallX < -0.3);
  gaze.clear();
  let last = previous;
  for (let i = 0; i < 600 && gaze.active; i++) {
    const output = gaze.step(1 / 60)!;
    assert.ok(Math.abs(output.ParamEyeBallX - last.ParamEyeBallX) <= 6.5 / 60 + 0.01);
    last = output;
  }
  assert.equal(gaze.active, false);
  assert.ok(Math.abs(last.ParamAngleX) < 0.001);
});
test('rapid target changes, long frames and invalid input remain stable', () => {
  const gaze = new GazeController();
  for (let i = 0; i < 2000; i++) {
    gaze.setTarget({ x: i % 2 ? 9 : -9, y: Math.sin(i) });
    const result = gaze.step(i % 31 === 0 ? 3 : 1 / 60)!;
    assert.ok(Object.values(result).every(Number.isFinite));
    assert.ok(Math.abs(result.ParamEyeBallX) <= 1);
  }
  gaze.setTarget({ x: NaN, y: Infinity });
  assert.ok(Object.values(gaze.step(1 / 60)!).every(Number.isFinite));
});

test('clear releases all axes at zero and leaves no velocity for the next target', () => {
  for (const fps of [30, 60, 120]) {
    const gaze = new GazeController();
    gaze.setTarget({ x: 1, y: -1 });
    for (let i = 0; i < fps * 2; i++) gaze.step(1 / fps);
    gaze.clear();
    let last = gaze.step(1 / fps)!;
    for (let i = 0; gaze.active && i < fps * 6; i++) last = gaze.step(1 / fps)!;
    assert.ok(Object.values(last).every(value => value === 0));
    assert.equal(gaze.step(1 / fps), null);
    const fresh = new GazeController();
    for (const controller of [gaze, fresh]) controller.setTarget({ x: -.6, y: .8 });
    assert.deepEqual(gaze.step(1 / fps), fresh.step(1 / fps));
  }
});
