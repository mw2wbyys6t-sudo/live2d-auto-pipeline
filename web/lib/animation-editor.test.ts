import assert from 'node:assert/strict';
import test from 'node:test';
import { mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { editFrame, encodeClip, readClip, type Clip } from './animation-editor';
import { MotionPlayback, parseMotion } from './live2d-motion';

const clip: Clip = { duration: 3, loop: false, tracks: [
  { id: 'ParamAngleX', frames: [0, 0, 2, 1].map((type, time) => ({ type, time, value: time * 10 })) },
  { id: 'ParamEyeLOpen', frames: [{ time: 1, value: 1, type: 0 }] },
] };

test('编辑、冲突、删除和草稿重开', () => {
  const t = clip.tracks[1];
  const added = editFrame(t, -1, { time: 2, value: 0, type: 2 });
  assert.throws(() => editFrame(added, 0, added.frames[1]));
  const moved = editFrame(added, 1, { time: 0, value: 0.4, type: 0 });
  assert.equal(moved.frames[0].value, 0.4);
  assert.deepEqual(editFrame(moved, 0), t);
  assert.deepEqual(readClip(JSON.stringify(encodeClip(clip, true))).tracks[1].frames.map(f => f.time), [1]);
  assert.throws(() => encodeClip({ ...clip, duration: 2 }));
});

test('真实文件导出、回读及播放器采样', () => {
  const path = join(mkdtempSync(join(tmpdir(), 'animation-editor-')), 'animation.motion3.json');
  writeFileSync(path, JSON.stringify(encodeClip(clip), null, 2));
  console.log(path);
  const text = readFileSync(path, 'utf8');
  const data = JSON.parse(text);
  assert.deepEqual(encodeClip(readClip(text)), data);
  assert.equal(data.Meta.TotalSegmentCount, 5);
  assert.equal(data.Meta.TotalPointCount, 9);
  const player = new MotionPlayback(parseMotion(data), 'edited', 0);
  for (const [time, value] of [[0.5, 5], [1.5, 10], [2, 20], [2.25, 21.5625], [3, 30]]) {
    player.advance(time - player.elapsed);
    assert.ok(Math.abs(player.sample().get('ParamAngleX')! - value) < 1e-5);
    assert.equal(player.sample().get('ParamEyeLOpen'), 1);
  }
  assert.ok(player.finished);
});

test('保留受限手柄、其他目标和事件，拒绝损坏的曲线', () => {
  const data = { Version: 3, Meta: { Duration: 1, AreBeziersRestricted: true },
    Curves: [{ Target: 'Model', Id: 'EyeBlink', Segments: [0, 1, 0, 1, 1] },
      { Target: 'Parameter', Id: 'P', Segments: [0, 0, 1, 0.1, 0, 0.2, 1, 1, 1] }],
    UserData: [{ Time: 0.5, Value: '动' }] };
  const output = encodeClip(readClip(JSON.stringify(data)));
  assert.deepEqual(output.Curves, data.Curves);
  assert.equal(output.Meta.TotalUserDataSize, 3);
  assert.equal(output.Meta.AreBeziersRestricted, true);
  data.Curves[1].Segments.pop();
  assert.throws(() => readClip(JSON.stringify(data)));
});
