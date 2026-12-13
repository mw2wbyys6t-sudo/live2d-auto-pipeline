import assert from 'node:assert/strict';
import test from 'node:test';
import { exportProgress, layersFromIndex, makeInitialSteps, settleGenerationSteps, toLayerInfo } from './workbench';
import type { GenerationResult } from '../types';

test('export progress isolates jobs and ignores delayed or invalid events', () => {
  assert.equal(exportProgress({ type: 'progress', task_id: 'other', progress: 90 }, 'current', 20), 20);
  assert.equal(exportProgress({ type: 'progress', progress: 90 }, 'current', 20), 20);
  assert.equal(exportProgress({ type: 'progress', task_id: 'current', progress: 10 }, 'current', 20), 20);
  assert.equal(exportProgress({ type: 'progress', task_id: 'current', progress: 100 }, 'current', 20), 99);
  assert.equal(exportProgress({ type: 'progress', task_id: 'current', progress: NaN }, 'current', 20), 20);
  assert.equal(exportProgress({ type: 'progress', task_id: 'current', progress: 60 }, 'current', 20), 60);
});

test('partial generation keeps unproven stages unfinished', () => {
  const steps = makeInitialSteps().map(step => ({ ...step, status: 'done' as const, progress: 100 }));
  const result = { imagePath: 'image.png', layersDir: 'layers', incomplete: true } as GenerationResult;
  const settled = settleGenerationSteps(steps, result);
  const status = (id: string) => settled.find(step => step.id === id)?.status;
  assert.equal(status('generating'), 'done');
  assert.equal(status('segmenting'), 'done');
  assert.equal(status('layering'), 'pending');
  assert.equal(status('rigging'), 'pending');
  assert.equal(status('done'), 'pending');
  assert.equal(status('qa'), 'done');
});

test('placeholder image never certifies AI generation', () => {
  const settled = settleGenerationSteps(makeInitialSteps(), { imagePath: 'placeholder.png', fallback: true } as GenerationResult);
  assert.equal(settled.find(step => step.id === 'generating')?.status, 'pending');
  assert.equal(settled.find(step => step.id === 'done')?.status, 'pending');
  assert.equal(settled.find(step => step.id === 'qa')?.status, 'pending');
});

test('finished generation uses available outputs without inventing intermediate checks', () => {
  const result = { imagePath: 'image.png', layersDir: 'layers', psdPath: 'image.psd', model3Json: 'model.model3.json' } as GenerationResult;
  const settled = settleGenerationSteps(makeInitialSteps(), result);
  for (const id of ['generating', 'segmenting', 'layering', 'rigging', 'done']) {
    assert.equal(settled.find(step => step.id === id)?.status, 'done');
  }
  assert.equal(settled.find(step => step.id === 'qa')?.status, 'pending');
});

test('restores edited layer visibility, opacity and content bounds', () => {
  const layers = layersFromIndex({
    layers_dir: 'layers', layer_count: 2,
    layers: [
      { name: 'body', draw_index: 0, url: '/body.png', visible: false, opacity: 0, bbox: [10, 20, 110, 220] },
      { name: 'face', draw_index: 1, url: '/face.png', visible: true, opacity: 0.5 },
    ],
  }, 512, 768);
  assert.equal(layers[0].visible, false);
  assert.equal(layers[0].opacity, 0);
  assert.deepEqual(layers[0].bounds, { x: 10, y: 20, width: 101, height: 201 });
  assert.equal(layers[1].opacity, 0.5);
  assert.equal(layers[1].width, 512);
  assert.deepEqual(layers.map(layer => layer.name), ['body', 'face']);
});

test('old layer records retain full canvas defaults', () => {
  const [layer] = toLayerInfo([{ name: 'hair', url: '/hair.png' }], 256, 512);
  assert.equal(layer.visible, true);
  assert.equal(layer.opacity, 1);
  assert.deepEqual(layer.bounds, { x: 0, y: 0, width: 256, height: 512 });
});
