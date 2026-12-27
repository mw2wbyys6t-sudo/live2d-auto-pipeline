import assert from 'node:assert/strict';
import test from 'node:test';
import { deflateSync } from 'node:zlib';
import { readNativeRgba } from './native-frame';

const stream = (data: Uint8Array): ReadableStream<Uint8Array<ArrayBuffer>> => new Blob([Uint8Array.from(data)]).stream();
const compressed = (data: Uint8Array) => stream(deflateSync(data));

test('native RGBA decoder preserves every premultiplied channel', async () => {
  const input = new Uint8Array(128 * 128 * 4);
  for (let i = 0; i < input.length; i++) input[i] = (i * 37) % 256;
  assert.deepEqual(await readNativeRgba(compressed(input), 128, 128), input);
});

test('native RGBA decoder rejects oversized, incomplete and corrupt streams', async () => {
  await assert.rejects(readNativeRgba(compressed(new Uint8Array(128 * 128 * 4 + 1)), 128, 128), /超过/);
  await assert.rejects(readNativeRgba(compressed(new Uint8Array(128 * 128 * 4 - 1)), 128, 128), /不完整/);
  await assert.rejects(readNativeRgba(stream(new Uint8Array([1, 2, 3])), 128, 128));
  const truncated = Uint8Array.from(deflateSync(new Uint8Array(128 * 128 * 4)));
  await assert.rejects(readNativeRgba(stream(truncated.subarray(0, truncated.length - 4)), 128, 128));
});

test('native RGBA decoder enforces declared dimensions before reading', async () => {
  for (const [width, height] of [[0, 128], [128, 1025], [128.5, 128], [NaN, 128], [1024, Infinity]]) {
    await assert.rejects(readNativeRgba(compressed(new Uint8Array()), width, height), /尺寸/);
  }
  await assert.rejects(readNativeRgba(null, 128, 128), /尺寸/);
});
