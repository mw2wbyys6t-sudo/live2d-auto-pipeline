import assert from 'node:assert/strict';
import test from 'node:test';
import { MotionPlayback, parseCurve, parseMotion, sampleCurve } from './live2d-motion';

const close = (actual: number, expected: number, eps = 1e-6) =>
  assert.ok(Math.abs(actual - expected) <= eps, `期望 ${expected}，实际 ${actual}`);

test('线性段按时间比例插值', () => {
  const curve = parseCurve('ParamA', [0, 0, 0, 1, 1]);
  close(sampleCurve(curve, 0), 0);
  close(sampleCurve(curve, 0.5), 0.5);
  close(sampleCurve(curve, 1), 1);
});

test('阶跃段保持段首值，逆阶跃段一进段就跳到段末值', () => {
  const stepped = parseCurve('ParamA', [0, 0, 2, 1, 1]);
  close(sampleCurve(stepped, 0.5), 0);

  const inverse = parseCurve('ParamA', [0, 0, 3, 1, 1]);
  close(sampleCurve(inverse, 0.5), 1);
});

test('手柄在 1/3、2/3 时受限与非受限贝塞尔等价', () => {
  // x(u) 恒等于 u，两套求值器取到同一个参数。
  const curve = parseCurve('ParamA', [0, 0, 1, 1 / 3, 0, 2 / 3, 1, 1, 1]);
  for (const t of [0.1, 0.25, 0.5, 0.75, 0.9]) {
    const restricted = sampleCurve(curve, t, true);
    const unrestricted = sampleCurve(curve, t, false);
    close(restricted, unrestricted, 1e-5);
    close(restricted, 3 * t * t - 2 * t * t * t, 1e-6);
  }
});

test('手柄被拖离 1/3、2/3 时受限贝塞尔忽略控制点时间', () => {
  const curve = parseCurve('ParamA', [0, 0, 1, 0.1, 0, 0.9, 1, 1, 1]);
  const t = 0.25;
  const restricted = sampleCurve(curve, t, true);
  const unrestricted = sampleCurve(curve, t, false);

  // 受限：u 直接取时间比例。
  close(restricted, 3 * t * t - 2 * t * t * t, 1e-9);
  // 非受限：先解 x(u)=t，u 比时间比例大，值也就更大。
  assert.ok(
    unrestricted > restricted + 1e-3,
    `非受限应当更大：restricted=${restricted} unrestricted=${unrestricted}`,
  );
});

test('Meta 缺 FadeInTime/FadeOutTime 时取官方缺省 1.0 秒，显式 0 才不淡入', () => {
  const missing = parseMotion({
    Meta: { Duration: 2, Loop: true },
    Curves: [{ Target: 'Parameter', Id: 'ParamA', Segments: [0, 0, 0, 2, 1] }],
  });
  assert.equal(missing.fadeIn, 1);
  assert.equal(missing.fadeOut, 1);

  const explicitZero = parseMotion({
    Meta: { Duration: 2, Loop: true, FadeInTime: 0, FadeOutTime: 0 },
    Curves: [],
  });
  assert.equal(explicitZero.fadeIn, 0);
  assert.equal(explicitZero.fadeOut, 0);

  const overridden = parseMotion(
    { Meta: { Duration: 2 }, Curves: [] },
    { fadeIn: 0.5, fadeOut: 0.25 },
  );
  assert.equal(overridden.fadeIn, 0.5);
  assert.equal(overridden.fadeOut, 0.25);
});

test('AreBeziersRestricted 被读入并决定采样方式', () => {
  const json = {
    Meta: { Duration: 1, Loop: false, AreBeziersRestricted: true },
    Curves: [
      { Target: 'Parameter', Id: 'ParamA', Segments: [0, 0, 1, 0.1, 0, 0.9, 1, 1, 1] },
    ],
  };
  const file = parseMotion(json);
  assert.equal(file.beziersRestricted, true);

  const playback = new MotionPlayback(file, 'idle', 0);
  playback.advance(0.25);
  close(playback.sample().get('ParamA') as number, 3 * 0.25 ** 2 - 2 * 0.25 ** 3, 1e-9);

  const unrestricted = parseMotion({
    ...json,
    Meta: { ...json.Meta, AreBeziersRestricted: false },
  });
  assert.equal(unrestricted.beziersRestricted, false);
});

test('只保留 Parameter 目标', () => {
  const file = parseMotion({
    Meta: { Duration: 1 },
    Curves: [
      { Target: 'Parameter', Id: 'ParamA', Segments: [0, 0, 0, 1, 1] },
      { Target: 'PartOpacity', Id: 'PartA', Segments: [0, 1, 0, 1, 0] },
      { Target: 'Model', Id: 'Opacity', Segments: [0, 1, 0, 1, 0] },
    ],
  });
  assert.deepEqual([...file.curves.keys()], ['ParamA']);
});

test('时间超出曲线两端时取端点值，不外推', () => {
  const curve = parseCurve('ParamA', [0, 0, 0, 1, 1]);
  close(sampleCurve(curve, -1), 0);
  close(sampleCurve(curve, 2), 1);
});
