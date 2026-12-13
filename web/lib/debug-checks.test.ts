import assert from 'node:assert/strict';
import test from 'node:test';
import { buildDebugChecks, mouseDebugParams, type DebugSnapshot } from './debug-checks';

const snapshot: DebugSnapshot = {
  modelUrl: '/model.json', active: true, loaded: false, hasMesh: false,
  params: {}, bounds: new Map(), layers: [], physicsLoaded: false, motionCount: 0,
};

test('模型 URL 不等于加载完成，未测宿主保持未知', () => {
  const checks = buildDebugChecks(snapshot);
  assert.equal(checks.find((c) => c.id === 'model')?.status, 'unknown');
  assert.equal(checks.find((c) => c.id === 'external-host')?.status, 'unknown');
});

test('真实参数非法值和越界值定位到参数，正常值不报错', () => {
  const checks = buildDebugChecks({ ...snapshot, loaded: true, params: { Angle: 8, Bad: NaN, Good: 1 }, bounds: new Map([['Angle', { min: -2, max: 2 }]]) });
  assert.deepEqual(checks.filter((c) => c.target?.kind === 'parameter').map((c) => c.target?.id), ['Angle', 'Bad']);
});

test('无效图层定位真实层 ID，隐藏层不被当作错误', () => {
  const checks = buildDebugChecks({ ...snapshot, layers: [
    { id: 'broken', name: '头发', width: 0, height: 2, opacity: 1, isGroup: false },
    { id: 'hidden', name: '隐藏', width: 2, height: 2, opacity: 1, isGroup: false },
  ] });
  assert.deepEqual(checks.filter((c) => c.target?.kind === 'layer').map((c) => c.target?.id), ['broken']);
});

test('鼠标输入按已有参数边界裁剪，跳过未声明参数', () => {
  assert.deepEqual(mouseDebugParams(4, -4, new Map([['ParamAngleX', { min: -5, max: 5 }], ['ParamEyeBallY', { min: -1, max: 1 }]]), ['ParamAngleX', 'ParamEyeBallY']), { ParamAngleX: 5, ParamEyeBallY: 1 });
});
