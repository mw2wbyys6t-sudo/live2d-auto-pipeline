export function audioLevel(samples: Float32Array): number {
  if (!samples.length) return 0;
  let sum = 0;
  for (const sample of samples) sum += sample * sample;
  return Math.min(1, Math.sqrt(sum / samples.length));
}

export function summarizeFrames(frames: { level: number; mouth: number; delay: number }[]) {
  if (!frames.length) return null;
  const meanError = frames.reduce((sum, frame) => sum + Math.abs(frame.level - frame.mouth), 0) / frames.length;
  const meanDelay = frames.reduce((sum, frame) => sum + frame.delay, 0) / frames.length;
  return { count: frames.length, meanError: Number(meanError.toFixed(4)), meanDelay: Number(meanDelay.toFixed(2)) };
}
