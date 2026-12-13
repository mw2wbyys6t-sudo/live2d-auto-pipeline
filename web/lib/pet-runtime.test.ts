import { strict as assert } from 'node:assert';
import { test } from 'node:test';
import { defaultPetSettings, followPet, safeAssetPath, stepPet } from './pet-runtime';

test('old settings retain gaze tracking without enabling movement or docking', () => {
  const settings = { ...defaultPetSettings, ...{ tracking: true, gravity: false } };
  assert.equal(settings.followMouse, false);
  assert.equal(settings.windowDock, false);
});
test('following approaches cursor with bounded speed and monitor clamping', () => {
  const bounds = { left: -1000, top: -500, right: 0, bottom: 100 };
  const next = followPet({ x: -500, y: -200, vx: 99, vy: 99 }, .04, bounds, { x: 500, y: 900, width: 360, height: 480 });
  assert.ok(next.x > -500 && next.x <= -488);
  assert.ok(next.y > -200 && next.y <= -188);
  assert.equal(next.vx, 0);
  assert.equal(next.vy, 0);
  assert.equal(followPet({ x: 0, y: 100, vx: 0, vy: 0 }, .04, bounds, { x: 999, y: 999, width: 360, height: 480 }).x, 0);
});
test('jump rises and returns to its original floor without gravity enabled', () => {
  let state = { x: 50, y: 300, vx: 0, vy: -480 };
  const bounds = { left: 0, top: 0, right: 100, bottom: 300 };
  state = stepPet(state, .04, bounds);
  assert.ok(state.y < 300);
  for (let i = 0; i < 150; i++) state = stepPet(state, .04, bounds);
  assert.equal(state.y, 300);
  assert.equal(state.vy, 0);
});
test('descending feet land on window tops, while ascent and nonoverlap pass through', () => {
  const bounds = { left: -1000, top: -1000, right: 1000, bottom: 1000 };
  const surfaces = [{ left: -100, right: 100, top: 200 }];
  const falling = stepPet({ x: 0, y: 90, vx: 0, vy: 300 }, .05, bounds, { width: 80, height: 100, surfaces });
  assert.equal(falling.y, 100);
  assert.equal(falling.vy, 0);
  const rising = stepPet({ x: 0, y: 110, vx: 0, vy: -300 }, .05, bounds, { width: 80, height: 100, surfaces });
  assert.ok(rising.y < 100);
  const outside = stepPet({ x: 200, y: 90, vx: 0, vy: 300 }, .05, bounds, { width: 80, height: 100, surfaces });
  assert.ok(outside.y > 100);
});
test('package references stay within model directory', () => {
  assert.equal(safeAssetPath('textures/a.png'), 'textures/a.png');
  for (const path of ['../secret', 'https://evil/a', '/absolute', 'a/../../x', 'a\\b']) assert.throws(() => safeAssetPath(path));
});
test('gravity lands and bounces within monitor bounds including negative origin', () => {
  const state = stepPet({ x: -20, y: 95, vx: 400, vy: 80 }, .05, { left: -100, top: 0, right: 0, bottom: 100 });
  assert.ok(state.x <= 0 && state.x >= -100);
  assert.equal(state.y, 100);
  assert.ok(state.vy < 0);
});
