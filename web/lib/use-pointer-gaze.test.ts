import assert from 'node:assert/strict';
import test from 'node:test';
import { pointerGazeHandlers } from './use-pointer-gaze';
import { Live2DPlayer } from './live2d-player';

test('only the primary pointer drives gaze and mouse button release retains hover', () => {
  const events: unknown[] = [];
  const handlers = pointerGazeHandlers({ current: {
    setGazePoint: (x, y) => events.push([x, y]),
    clearGazeTarget: () => events.push('clear'),
  } });
  const mouse = { clientX: 30, clientY: 40, pointerType: 'mouse', isPrimary: true } as const;
  const second = { ...mouse, pointerType: 'touch', isPrimary: false } as const;
  handlers.onPointerMove(mouse);
  handlers.onPointerMove(second);
  handlers.onPointerUp(mouse);
  handlers.onPointerLeave(second);
  handlers.onPointerCancel(second);
  assert.deepEqual(events, [[30, 40]]);
  handlers.onPointerLeave(mouse);
  handlers.onPointerCancel(mouse);
  handlers.onPointerUp({ ...mouse, pointerType: 'touch' });
  assert.deepEqual(events, [[30, 40], 'clear', 'clear', 'clear']);
});

test('player restores its base yaw after leaving the preview and repeated clears', () => {
  const original = Object.getOwnPropertyDescriptor(globalThis, 'window');
  Object.defineProperty(globalThis, 'window', { configurable: true, value: { devicePixelRatio: 1 } });
  try {
    const canvas = {
      getBoundingClientRect: () => ({ left: 20, top: 30, width: 400, height: 600 }),
    } as HTMLCanvasElement;
    const player = new Live2DPlayer(canvas);
    const handlers = pointerGazeHandlers({ current: player });
    const mouse = { clientX: 418, clientY: 60, isPrimary: true, pointerType: 'mouse' } as const;
    player.setParameter('ParamAngleX', -12);
    handlers.onPointerMove(mouse);
    for (let i = 0; i < 120; i++) player['update'](1);
    assert.ok(player.getParameter('ParamAngleX') > 0);
    handlers.onPointerLeave(mouse);
    for (let i = 0; i < 480; i++) {
      if (i % 3 === 0) player.clearGazeTarget();
      player['update'](1);
    }
    assert.ok(Math.abs(player.getParameter('ParamAngleX') + 12) < 1e-6);
  } finally {
    if (original) Object.defineProperty(globalThis, 'window', original);
    else Reflect.deleteProperty(globalThis, 'window');
  }
});
