/** Local face crop and expression mapping for full-body video. */
type Landmark = { x: number; y: number; visibility?: number };
type Score = { categoryName: string; score: number };
const unit = (value: number) => Math.max(0, Math.min(1, value));
const signed = (value: number) => Math.max(-1, Math.min(1, value));

export function faceCrop(points: Landmark[], width: number, height: number) {
  const ok = (p?: Landmark) => p && (p.visibility ?? 1) >= 0.55 && Number.isFinite(p.x) && Number.isFinite(p.y);
  if (!Number.isFinite(width) || !Number.isFinite(height) || Math.min(width, height) < 32 ||
      ![0, 2, 5, 7, 8].every(i => ok(points[i]))) return null;
  const distance = (a: number, b: number) => Math.hypot((points[a].x - points[b].x) * width,
    (points[a].y - points[b].y) * height);
  // Ears alone foreshorten near profile. Keep both eyes, nose and chin in view.
  const faceWidth = Math.max(distance(7, 8), 2.25 * distance(2, 5), 1.8 * distance(0, 7), 1.8 * distance(0, 8));
  if (faceWidth < 14) return null;
  const side = Math.min(width, height, Math.round(faceWidth * 3.2));
  const cx = width * (points[0].x * .4 + (points[7].x + points[8].x) * .3);
  const cy = height * (points[0].y * .4 + (points[7].y + points[8].y) * .3);
  if (cx < 0 || cy < 0 || cx >= width || cy >= height) return null;
  return {x: Math.round(Math.max(0, Math.min(width - side, cx - side/2))),
    y: Math.round(Math.max(0, Math.min(height - side, cy - side/2))), side, faceWidth};
}

export function expressionValues(categories: Score[]) {
  const scores = new Map<string, number>();
  for (const { categoryName, score } of categories) {
    if (scores.has(categoryName) || !Number.isFinite(score) || score < 0 || score > 1) return null;
    scores.set(categoryName, score);
  }
  const score = (name: string) => scores.get(name) ?? NaN;
  const mean = (name: string) => (score(name + 'Left') + score(name + 'Right')) / 2;
  const brow = (side: string) => signed(.5 * (score('browInnerUp') + score('browOuterUp' + side)) - score('browDown' + side));
  const values = {
    ParamEyeLOpen: unit(1 - score('eyeBlinkLeft')), ParamEyeROpen: unit(1 - score('eyeBlinkRight')),
    ParamEyeBallX: signed((score('eyeLookOutLeft') - score('eyeLookInLeft') +
      score('eyeLookInRight') - score('eyeLookOutRight')) / 2),
    ParamEyeBallY: signed(mean('eyeLookUp') - mean('eyeLookDown')),
    ParamMouthOpenY: unit(score('jawOpen')),
    ParamMouthForm: signed(mean('mouthSmile') - mean('mouthFrown')),
    ParamBrowLY: brow('Left'), ParamBrowRY: brow('Right'), ParamCheek: unit(score('cheekPuff')),
  };
  return Object.values(values).every(Number.isFinite) ? values : null;
}

export interface VideoEvidence {
  sampled: number;
  poseFrames: number;
  faceFrames: number;
  smallFaceFrames: number;
  faceChannels: number;
  faceError?: string;
}
