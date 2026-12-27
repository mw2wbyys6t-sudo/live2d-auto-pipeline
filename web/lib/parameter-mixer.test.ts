import assert from 'node:assert/strict';
import test from 'node:test';
import { ParameterMixer } from './parameter-mixer';
import type { ParameterDef } from '../types';

const definitions: ParameterDef[] = [
  { id: 'eye', min: -1, max: 1, default: 0, name: 'Eye', group: 'Eyes' },
  { id: 'mouth', min: 0, max: 1, default: 0, name: 'Mouth', group: 'Mouth' },
  { id: 'head', min: -30, max: 30, default: 0, name: 'Head', group: 'Head' },
];
const base = new Map([['eye', 0], ['mouth', 0], ['head', 0]]);
function create() { const mixer = new ParameterMixer(); mixer.configure(definitions); return mixer; }

test('independent inputs survive simultaneous updates', () => {
  const mixer = create();
  mixer.publish('mouse', { eye: 0.8 }, 0, { priority: 40, fadeIn: 0 });
  mixer.publish('voice', { mouth: 0.7 }, 0, { priority: 70, fadeIn: 0 });
  mixer.publish('camera', { head: -15 }, 0, { priority: 60, fadeIn: 0 });
  assert.deepEqual(Object.fromEntries(mixer.sample(base, 0.1)), { eye: 0.8, head: -15, mouth: 0.7 });
});
test('higher priority wins regardless of publishing order', () => {
  for (const reverse of [false, true]) {
    const mixer = create();
    const inputs = [['mouse', 5, 30], ['camera', 22, 60]] as const;
    for (const [name, head, priority] of reverse ? [...inputs].reverse() : inputs)
      mixer.publish(name, { head }, 0, { priority, fadeIn: 0 });
    assert.equal(mixer.sample(base, 0.1).get('head'), 22);
  }
});
test('equal priority inputs use a weighted mean and expose the conflict', () => {
  const mixer = create();
  mixer.publish('a', { eye: -1 }, 0, { fadeIn: 0 });
  mixer.publish('b', { eye: 1 }, 0, { fadeIn: 0 });
  assert.equal(mixer.sample(base, 0).get('eye'), 0);
  assert.equal(mixer.diagnostics.conflicts[0].parameter, 'eye');
});
test('additive and multiplicative effects never accumulate between frames', () => {
  const mixer = create(), source = new Map([['eye', 0.2]]);
  mixer.publish('offset', { eye: 0.1 }, 0, { blend: 'add', ttl: Infinity, fadeIn: 0 });
  mixer.publish('scale', { eye: 2 }, 0, { blend: 'multiply', ttl: Infinity, fadeIn: 0, priority: 60 });
  for (let i = 0; i < 1000; i++) assert.ok(Math.abs(mixer.sample(source, i / 60).get('eye')! - 0.6) < 1e-10);
  assert.equal(source.get('eye'), 0.2);
});
test('stale sources fade out and are removed', () => {
  const mixer = create();
  mixer.publish('camera', { head: 20 }, 0, { ttl: 0.2, fadeIn: 0, fadeOut: 0.2 });
  assert.equal(mixer.sample(base, 0.1).get('head'), 20);
  assert.ok(Math.abs(mixer.sample(base, 0.3).get('head')! - 10) < 1e-9);
  assert.equal(mixer.sample(base, 0.41).size, 0);
});
test('manual masks, unknown IDs and non-finite values are handled', () => {
  const mixer = create();
  mixer.publish('test', { eye: 2, head: Infinity, mouth: 0.7, absent: 1 }, 0,
    { mask: ['eye', 'head'], fadeIn: 0 });
  assert.deepEqual([...mixer.sample(base, 0.1)], [['eye', 1]]);
  assert.equal(mixer.diagnostics.rejectedValues, 1);
  assert.equal(mixer.sample(base, 0.1, new Set(['eye'])).size, 0);
});
test('streaming updates do not restart fade in', () => {
  const mixer = create();
  for (let i = 0; i < 60; i++) mixer.publish('camera', { eye: 1 }, i / 60, { fadeIn: 0.1 });
  assert.equal(mixer.sample(base, 1).get('eye'), 1);
  mixer.release('camera', 1);
  assert.equal(mixer.sample(base, 2).size, 0);
});
test('invalid source configuration is rejected', () => {
  const mixer = create();
  assert.throws(() => mixer.publish('../escape', { eye: 0 }, 0));
  assert.throws(() => mixer.publish('bad', { eye: 0 }, 0, { weight: NaN }));
  assert.throws(() => mixer.publish('bad', { eye: 0 }, 0, { fadeOut: NaN }));
});
