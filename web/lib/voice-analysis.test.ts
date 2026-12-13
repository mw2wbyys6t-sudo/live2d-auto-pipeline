import { strict as assert } from 'node:assert';
import { test } from 'node:test';
import { audioLevel, summarizeFrames } from './voice-analysis';

test('audio level calculates normalized RMS', () => {
  assert.equal(audioLevel(new Float32Array([0, 0])), 0);
  assert.equal(audioLevel(new Float32Array([1, -1])), 1);
});

test('frame comparison reports measured mouth error and delay', () => {
  assert.deepEqual(summarizeFrames([{ level: 0.5, mouth: 0.4, delay: 12 }, { level: 1, mouth: 0.8, delay: 18 }]), { count: 2, meanError: 0.15, meanDelay: 15 });
  assert.equal(summarizeFrames([]), null);
});
