import { test } from 'node:test';
import assert from 'node:assert/strict';
import { faceCrop, expressionValues } from './video-face';

test('crop follows facial geometry, stays square and remains inside a landscape image', () => {
  const pose = Array.from({length: 9}, () => ({ x:.94, y:.10, visibility:1 }));
  pose[7].x=.89; pose[8].x=.99;
  const roi=faceCrop(pose, 800, 400);
  assert.ok(roi);
  assert.equal(roi.y,0);
  assert.equal(roi.x + roi.side,800);
  pose[0].visibility=.1;
  assert.equal(faceCrop(pose, 800, 400),null);
  assert.equal(faceCrop([], 800, 400),null);
});

test('expression mapping remains signed and rejects partial or invalid measurements', () => {
  const names=['jawOpen','cheekPuff','browInnerUp',...['eyeBlink','eyeLookOut','eyeLookIn',
    'eyeLookUp','eyeLookDown','mouthSmile','mouthFrown','browOuterUp','browDown']
    .flatMap(key=>[key+'Left',key+'Right'])];
  const scores=names.map(categoryName=>({categoryName,score:['browDownLeft','eyeBlinkLeft',
    'mouthFrownLeft','mouthFrownRight'].includes(categoryName)?1:0}));
  const p=expressionValues(scores);
  assert.ok(p);
  assert.equal(p.ParamBrowLY,-1);
  assert.equal(p.ParamMouthForm,-1);
  assert.equal(p.ParamEyeLOpen,0);
  assert.equal(p.ParamEyeROpen,1);
  assert.equal(expressionValues(scores.slice(1)),null);
  assert.equal(expressionValues([...scores,scores[0]]),null);
  assert.equal(expressionValues([{categoryName:'jawOpen',score:Infinity},...scores.slice(1)]),null);
});
