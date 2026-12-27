import assert from 'node:assert/strict';
import test from 'node:test';
import { hitGeometry, type HitGeometry } from './mesh-hit-test';

const mesh = (): HitGeometry => ({
  positions: [0, 0, 100, 0, 0, 100],
  uvs: [0, 0, 1, 0, 0, 1], indices: [0, 1, 2],
  width: 4, height: 4, alpha: new Uint8Array(16).fill(255), opacity: 1,
});
test('hit follows deformed triangles and rejects the unused half of a rectangle', () => {
  const value = mesh();
  assert.ok(hitGeometry(value, 25, 25));
  assert.ok(!hitGeometry(value, 75, 75));
  value.positions = [200, 0, 300, 0, 200, 100];
  assert.ok(!hitGeometry(value, 25, 25));
  assert.ok(hitGeometry(value, 225, 25));
});
test('transparent pixels and hidden meshes allow click through', () => {
  const value = mesh();
  value.alpha![5] = 0;
  assert.ok(!hitGeometry(value, 30, 30));
  assert.ok(hitGeometry(value, 5, 5));
  value.opacity = 0;
  assert.ok(!hitGeometry(value, 5, 5));
});
test('degenerate triangles, invalid points and unreadable texture are safe', () => {
  const value = mesh();
  assert.ok(!hitGeometry(value, NaN, 5));
  value.alpha = null;
  assert.ok(hitGeometry(value, 25, 25));
  value.positions = [0, 0, 1, 1, 2, 2];
  assert.ok(!hitGeometry(value, 1, 1));
});
