export interface GazeTarget { x: number; y: number; distance?: number }
interface Axis { value: number; velocity: number }
const axis = (): Axis => ({ value: 0, velocity: 0 });
const clamp = (x: number, min = -1, max = 1) => Math.max(min, Math.min(max, x));

/** Critically damped, speed-limited eye/head/body response in normalized space. */
function advance(state: Axis, target: number, dt: number, tau: number, speed: number) {
  const omega = 2 / tau;
  const delta = state.value - target;
  const temp = (state.velocity + omega * delta) * dt;
  const decay = Math.exp(-omega * dt);
  const desired = target + (delta + temp) * decay;
  state.velocity = (state.velocity - omega * temp) * decay;
  const step = clamp(desired - state.value, -speed * dt, speed * dt);
  state.value += step;
  if (Math.abs(desired - state.value) > 1e-6) state.velocity = step / Math.max(dt, 1e-5);
  if (Math.abs(state.value - target) < 1e-5 && Math.abs(state.velocity) < 1e-4) {
    state.value = target; state.velocity = 0;
  }
}

export class GazeController {
  private eyeX = axis(); private eyeY = axis();
  private headX = axis(); private headY = axis();
  private bodyX = axis(); private bodyY = axis();
  private target: GazeTarget = { x: 0, y: 0 };
  private enabled = false;
  private returning = false;
  private clock = 0;
  private previous = { x: 0, y: 0 };
  private speed = 0;

  setTarget(target: GazeTarget) {
    if (!Number.isFinite(target.x) || !Number.isFinite(target.y)) return;
    this.target = { ...target, x: clamp(target.x), y: clamp(target.y) };
    this.enabled = true;
    this.returning = false;
  }
  clear() {
    // Pet tracking polls while disabled. Never reacquire an idle mixer source.
    if (!this.enabled) return;
    this.enabled = false;
    this.returning = true;
    this.target = { x: 0, y: 0 };
  }
  get active() { return this.enabled || this.returning; }
  reset() {
    this.eyeX = axis(); this.eyeY = axis(); this.headX = axis(); this.headY = axis();
    this.bodyX = axis(); this.bodyY = axis(); this.enabled = false; this.returning = false;
    this.clock = 0; this.speed = 0; this.previous = { x: 0, y: 0 };
  }
  step(seconds: number): Record<string, number> | null {
    if (!this.active) return null;
    const dt = clamp(seconds, 0, 0.05);
    if (!dt) return null;
    this.clock += dt;
    const { x, y } = this.target;
    this.speed += (Math.hypot(x - this.previous.x, y - this.previous.y) / dt - this.speed) * (1 - Math.exp(-dt * 15));
    this.previous = { x, y };
    const engagement = (value: number, threshold: number) =>
      Math.sign(value) * Math.pow(Math.max(0, (Math.abs(value) - threshold) / (1 - threshold)), 1.2);
    const hx = engagement(x, 0.28) * 22, hy = engagement(y, 0.33) * 16;
    advance(this.headX, hx, dt, 0.24, 100);
    advance(this.headY, hy, dt, 0.27, 85);
    advance(this.bodyX, engagement(x, 0.62) * 3.2, dt, 0.55, 15);
    advance(this.bodyY, engagement(y, 0.65) * 2, dt, 0.6, 12);
    // Eye movement compensates for head rotation, retaining a stable target.
    const eyeX = clamp(x - this.headX.value / 50);
    const eyeY = clamp(y - this.headY.value / 45);
    const dead = (current: number, target: number) => Math.abs(current - target) < 0.003 ? current : target;
    advance(this.eyeX, this.returning ? eyeX : dead(this.eyeX.value, eyeX), dt, 0.065, 6.5);
    advance(this.eyeY, this.returning ? eyeY : dead(this.eyeY.value, eyeY), dt, 0.075, 5.5);
    const micro = this.enabled && this.speed < 0.15 ? 0.004 : 0;
    const ex = clamp(this.eyeX.value + micro * Math.sin(this.clock * 6.7));
    const ey = clamp(this.eyeY.value + micro * Math.sin(this.clock * 5.3 + 0.7));
    const convergence = this.target.distance && this.target.distance > 0
      ? clamp(0.035 / this.target.distance, 0, 0.06) : 0;
    const result: Record<string, number> = {
      ParamEyeBallX: ex, ParamEyeBallY: ey,
      ParamEyeBallLX: clamp(ex + convergence), ParamEyeBallRX: clamp(ex - convergence),
      ParamEyeBallLY: ey, ParamEyeBallRY: ey,
      ParamAngleX: this.headX.value, ParamAngleY: this.headY.value,
      ParamBodyAngleX: this.bodyX.value, ParamBodyAngleY: this.bodyY.value,
    };
    if (this.returning && Math.max(...Object.values(result).map(Math.abs)) < 0.0001) {
      // Emit exact neutral once before releasing the mixer input.
      this.reset();
      for (const key of Object.keys(result)) result[key] = 0;
    }
    return result;
  }
}
