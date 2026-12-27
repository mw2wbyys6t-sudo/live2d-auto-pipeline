#[derive(Clone, Copy, Debug, Default, PartialEq)]
struct Axis {
    value: f32,
    velocity: f32,
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct GazeValues {
    pub eye_x: f32,
    pub eye_l_x: f32,
    pub eye_r_x: f32,
    pub eye_y: f32,
    pub head_x: f32,
    pub head_y: f32,
    pub body_x: f32,
    pub body_y: f32,
}

fn clamp(value: f32, min: f32, max: f32) -> f32 {
    value.max(min).min(max)
}

fn advance(state: &mut Axis, target: f32, dt: f32, tau: f32, speed: f32) {
    let omega = 2.0 / tau.max(1e-4);
    let delta = state.value - target;
    let temp = (state.velocity + omega * delta) * dt;
    let decay = (-omega * dt).exp();
    let desired = target + (delta + temp) * decay;
    state.velocity = (state.velocity - omega * temp) * decay;
    let step = clamp(desired - state.value, -speed * dt, speed * dt);
    state.value += step;
    if (desired - state.value).abs() > 1e-6 {
        state.velocity = step / dt.max(1e-5);
    }
    if (state.value - target).abs() < 1e-5 && state.velocity.abs() < 1e-4 {
        state.value = target;
        state.velocity = 0.0;
    }
}

/// 临界阻尼、限速的眼睛/头部/身体视线响应（与最新 Web 工作台同口径）。
pub struct GazeController {
    eye_x: Axis,
    eye_y: Axis,
    head_x: Axis,
    head_y: Axis,
    body_x: Axis,
    body_y: Axis,
    target: (f32, f32),
    distance: Option<f32>,
    enabled: bool,
    returning: bool,
    clock: f32,
    previous: (f32, f32),
    speed: f32,
}

impl Default for GazeController {
    fn default() -> Self {
        Self {
            eye_x: Axis::default(),
            eye_y: Axis::default(),
            head_x: Axis::default(),
            head_y: Axis::default(),
            body_x: Axis::default(),
            body_y: Axis::default(),
            target: (0.0, 0.0),
            distance: None,
            enabled: false,
            returning: false,
            clock: 0.0,
            previous: (0.0, 0.0),
            speed: 0.0,
        }
    }
}

impl GazeController {
    pub fn set_target(&mut self, x: f32, y: f32, distance: Option<f32>) {
        if !x.is_finite() || !y.is_finite() {
            return;
        }
        self.target = (clamp(x, -1.0, 1.0), clamp(y, -1.0, 1.0));
        self.distance = distance.filter(|value| value.is_finite() && *value > 0.0);
        self.enabled = true;
        self.returning = false;
    }

    pub fn clear(&mut self) {
        self.enabled = false;
        self.returning = true;
        self.target = (0.0, 0.0);
        self.distance = None;
    }

    pub fn active(&self) -> bool {
        self.enabled || self.returning
    }

    #[allow(dead_code)]
    pub fn reset(&mut self) {
        *self = Self::default();
    }

    pub fn step(&mut self, seconds: f32) -> Option<GazeValues> {
        if !self.active() {
            return None;
        }
        let dt = clamp(seconds, 0.0, 0.05);
        if dt <= 0.0 {
            return None;
        }
        self.clock += dt;
        let (x, y) = self.target;
        let distance = ((x - self.previous.0).powi(2) + (y - self.previous.1).powi(2)).sqrt();
        self.speed += (distance / dt - self.speed) * (1.0 - (-dt * 15.0).exp());
        self.previous = (x, y);
        let engagement = |value: f32, threshold: f32| {
            let magnitude = ((value.abs() - threshold) / (1.0 - threshold)).max(0.0);
            value.signum() * magnitude.powf(1.2)
        };
        let hx = engagement(x, 0.28) * 22.0;
        let hy = engagement(y, 0.33) * 16.0;
        advance(&mut self.head_x, hx, dt, 0.24, 100.0);
        advance(&mut self.head_y, hy, dt, 0.27, 85.0);
        advance(&mut self.body_x, engagement(x, 0.62) * 3.2, dt, 0.55, 15.0);
        advance(&mut self.body_y, engagement(y, 0.65) * 2.0, dt, 0.6, 12.0);
        let eye_x = clamp(x - self.head_x.value / 50.0, -1.0, 1.0);
        let eye_y = clamp(y - self.head_y.value / 45.0, -1.0, 1.0);
        let dead = |current: f32, target: f32| {
            if (current - target).abs() < 0.003 {
                current
            } else {
                target
            }
        };
        let target_eye_x = if self.returning {
            eye_x
        } else {
            dead(self.eye_x.value, eye_x)
        };
        let target_eye_y = if self.returning {
            eye_y
        } else {
            dead(self.eye_y.value, eye_y)
        };
        advance(&mut self.eye_x, target_eye_x, dt, 0.065, 6.5);
        advance(&mut self.eye_y, target_eye_y, dt, 0.075, 5.5);
        let micro = if self.enabled && self.speed < 0.15 {
            0.004
        } else {
            0.0
        };
        let ex = clamp(
            self.eye_x.value + micro * (self.clock * 6.7).sin(),
            -1.0,
            1.0,
        );
        let ey = clamp(
            self.eye_y.value + micro * (self.clock * 5.3 + 0.7).sin(),
            -1.0,
            1.0,
        );
        let convergence = self
            .distance
            .map(|distance| clamp(0.035 / distance, 0.0, 0.06))
            .unwrap_or(0.0);
        let values = GazeValues {
            eye_x: ex,
            eye_l_x: clamp(ex - convergence, -1.0, 1.0),
            eye_r_x: clamp(ex + convergence, -1.0, 1.0),
            eye_y: ey,
            head_x: self.head_x.value,
            head_y: self.head_y.value,
            body_x: self.body_x.value,
            body_y: self.body_y.value,
        };
        if self.returning
            && [
                values.eye_x,
                values.eye_y,
                values.head_x,
                values.head_y,
                values.body_x,
                values.body_y,
            ]
            .iter()
            .all(|value| value.abs() < 0.0001)
        {
            self.returning = false;
        }
        Some(values)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn gaze_eases_towards_target_and_respects_speed_and_range() {
        let mut gaze = GazeController::default();
        assert!(gaze.step(1.0 / 60.0).is_none());
        gaze.set_target(4.0, -3.0, Some(0.5));
        let first = gaze.step(1.0 / 60.0).unwrap();
        assert!(first.eye_x > 0.0 && first.eye_x <= 1.0);
        assert!(first.eye_y < 0.0 && first.eye_y >= -1.0);
        let mut previous = first;
        for _ in 0..240 {
            let next = gaze.step(1.0 / 60.0).unwrap();
            assert!(next.eye_x >= -0.02);
            assert!(next.eye_y <= 0.02);
            assert!(next.head_x >= previous.head_x - 1e-3);
            assert!(next.head_x.abs() <= 22.5);
            previous = next;
        }
        assert!(previous.eye_x > 0.5);
        assert!(previous.eye_y < -0.5);
        assert!(previous.head_x > 15.0);
    }

    #[test]
    fn clearing_gaze_returns_to_rest_and_disables() {
        let mut gaze = GazeController::default();
        gaze.set_target(0.9, 0.8, None);
        for _ in 0..120 {
            gaze.step(1.0 / 60.0);
        }
        gaze.clear();
        for _ in 0..1200 {
            gaze.step(1.0 / 60.0);
        }
        assert!(!gaze.active());
        assert!(gaze.step(1.0 / 60.0).is_none());
        assert!(gaze.eye_x.value.abs() < 0.01);
        assert!(gaze.head_x.value.abs() < 0.05);
    }

    #[test]
    fn invalid_target_is_ignored() {
        let mut gaze = GazeController::default();
        gaze.set_target(f32::NAN, 0.5, None);
        assert!(!gaze.active());
        gaze.set_target(0.5, 0.5, None);
        assert!(gaze.active());
    }
}
