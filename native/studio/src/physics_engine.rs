//! Independent Pygmalion Physics Engine (Fixed-Timestep Substepped XPBD).
//!
//! Implements Extended Position Based Dynamics (Macklin, Müller & Chentanez, 2016)
//! for multi-segment hair strands, cloth/skirt hems, kemonomimi ears, and tails
//! with distance constraints, bending/rest-pose compliance, angular cone limits,
//! head/torso ellipsoid collision avoidance, and guaranteed stability across
//! variable frame rates, dt spikes, and long runs.

use serde::{Deserialize, Serialize};

/// User-editable global physics settings (persisted & shown in Physics Inspector).
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct PhysicsConfig {
    pub enabled: bool,
    pub gravity: f32,
    pub wind_strength: f32,
    pub wind_freq: f32,
    pub global_scale: f32,
    pub head_collision: bool,
    pub substeps: usize,
}

impl Default for PhysicsConfig {
    fn default() -> Self {
        Self {
            enabled: true,
            gravity: 1.6,
            wind_strength: 0.14,
            wind_freq: 1.15,
            global_scale: 1.0,
            head_collision: true,
            substeps: 4,
        }
    }
}

/// Ellipsoidal 2D collision barrier (e.g. skull/cheeks or torso) in normalized canvas space.
#[derive(Clone, Copy, Debug)]
pub struct EllipseCollider {
    pub center: [f32; 2],
    pub radius: [f32; 2],
}

impl EllipseCollider {
    pub fn resolve(&self, pos: &mut [f32; 2]) -> bool {
        let rx = self.radius[0].max(1e-4);
        let ry = self.radius[1].max(1e-4);
        let nx = (pos[0] - self.center[0]) / rx;
        let ny = (pos[1] - self.center[1]) / ry;
        let d2 = nx * nx + ny * ny;
        if d2 < 1.0 && d2 > 1e-8 {
            let d = d2.sqrt();
            let push = 1.0 / d;
            pos[0] = self.center[0] + nx * push * rx;
            pos[1] = self.center[1] + ny * push * ry;
            true
        } else {
            false
        }
    }
}

#[derive(Clone, Debug)]
pub struct Particle {
    pub pos: [f32; 2],
    pub prev_pos: [f32; 2],
    pub vel: [f32; 2],
    pub rest_offset: [f32; 2],
    pub inv_mass: f32,
}

/// One multi-segment XPBD strand (hair lock, skirt pleat, ear, tail, ribbon).
#[derive(Clone, Debug)]
pub struct XpbdChain {
    pub id: String,
    pub label: String,
    pub root: [f32; 2],
    pub nodes: Vec<Particle>,
    pub rest_lengths: Vec<f32>,
    /// XPBD stretch compliance (0.0 = inextensible)
    pub stretch_compliance: f32,
    /// Rest-pose elastic recovery compliance (lower = stiffer)
    pub bend_stiffness: f32,
    /// Velocity damping per second
    pub damping: f32,
    /// Inertia coupling from head/body motion
    pub inertia_gain: f32,
    /// Gravity multiplier
    pub gravity_scale: f32,
    /// Max swing deflection in normalized canvas units
    pub max_deflection: f32,
    /// Whether this chain collides against the head ellipse
    pub collide_head: bool,
    /// Wind phase offset so strands don't move identically
    pub wind_phase: f32,
}

impl XpbdChain {
    #[allow(clippy::too_many_arguments)]
    pub fn new(
        id: impl Into<String>,
        label: impl Into<String>,
        root: [f32; 2],
        tip_offset: [f32; 2],
        segments: usize,
        bend_stiffness: f32,
        damping: f32,
        inertia_gain: f32,
        gravity_scale: f32,
        collide_head: bool,
        wind_phase: f32,
    ) -> Self {
        let segs = segments.clamp(2, 8);
        let mut nodes = Vec::with_capacity(segs + 1);
        let mut rest_lengths = Vec::with_capacity(segs);
        for i in 0..=segs {
            let t = i as f32 / segs as f32;
            let off = [tip_offset[0] * t, tip_offset[1] * t];
            let pos = [root[0] + off[0], root[1] + off[1]];
            nodes.push(Particle {
                pos,
                prev_pos: pos,
                vel: [0.0, 0.0],
                rest_offset: off,
                inv_mass: if i == 0 { 0.0 } else { 1.0 / (1.0 - 0.35 * t).max(0.4) },
            });
        }
        for i in 0..segs {
            let dx = nodes[i + 1].pos[0] - nodes[i].pos[0];
            let dy = nodes[i + 1].pos[1] - nodes[i].pos[1];
            rest_lengths.push((dx * dx + dy * dy).sqrt().max(1e-4));
        }
        let total_len = (tip_offset[0].powi(2) + tip_offset[1].powi(2)).sqrt().max(0.02);
        Self {
            id: id.into(),
            label: label.into(),
            root,
            nodes,
            rest_lengths,
            stretch_compliance: 0.0002,
            bend_stiffness: bend_stiffness.clamp(0.05, 0.95),
            damping: damping.clamp(0.5, 16.0),
            inertia_gain,
            gravity_scale,
            max_deflection: (total_len * 0.55).clamp(0.02, 0.22),
            collide_head,
            wind_phase,
        }
    }

    pub fn reset_to_rest(&mut self) {
        for node in &mut self.nodes {
            let p = [self.root[0] + node.rest_offset[0], self.root[1] + node.rest_offset[1]];
            node.pos = p;
            node.prev_pos = p;
            node.vel = [0.0, 0.0];
        }
    }

    /// Sample smooth normalized displacement `(dx, dy)` along the chain `t in [0..1]`.
    pub fn sample_displacement(&self, t: f32) -> (f32, f32) {
        if self.nodes.len() < 2 {
            return (0.0, 0.0);
        }
        let u = t.clamp(0.0, 1.0) * (self.nodes.len() - 1) as f32;
        let i0 = (u.floor() as usize).min(self.nodes.len() - 2);
        let i1 = i0 + 1;
        let frac = (u - i0 as f32).clamp(0.0, 1.0);
        // Smoothstep interpolation for C1 continuity along strand
        let s = frac * frac * (3.0 - 2.0 * frac);

        let disp = |idx: usize| -> (f32, f32) {
            let n = &self.nodes[idx];
            let rest_x = self.root[0] + n.rest_offset[0];
            let rest_y = self.root[1] + n.rest_offset[1];
            (n.pos[0] - rest_x, n.pos[1] - rest_y)
        };
        let (dx0, dy0) = disp(i0);
        let (dx1, dy1) = disp(i1);
        (dx0 + (dx1 - dx0) * s, dy0 + (dy1 - dy0) * s)
    }

    fn substep(
        &mut self,
        h: f32,
        accel: [f32; 2],
        gravity_y: f32,
        wind_x: f32,
        collider: Option<EllipseCollider>,
    ) {
        if self.nodes.len() < 2 {
            return;
        }
        // Pin root node to current root anchor
        self.nodes[0].pos = self.root;
        self.nodes[0].prev_pos = self.root;
        self.nodes[0].vel = [0.0, 0.0];

        let h2 = h * h;
        let damp = (-self.damping * h).exp();
        let n = self.nodes.len();

        // 1. Predict free particles
        for i in 1..n {
            let t = i as f32 / (n - 1) as f32;
            let node = &mut self.nodes[i];
            node.prev_pos = node.pos;
            let rest_x = self.root[0] + node.rest_offset[0];
            let rest_y = self.root[1] + node.rest_offset[1];
            // Elastic restoring acceleration toward rotated rest shape
            let k_rest = 18.0 + self.bend_stiffness * 75.0;
            let fx = (rest_x - node.pos[0]) * k_rest + accel[0] * self.inertia_gain * t + wind_x * t;
            let fy = (rest_y - node.pos[1]) * k_rest
                + accel[1] * self.inertia_gain * t
                + gravity_y * self.gravity_scale * 0.04 * t;

            node.vel[0] = (node.vel[0] + fx * h) * damp;
            node.vel[1] = (node.vel[1] + fy * h) * damp;
            // Hard velocity bound guarantees zero explosion
            let max_v = 2.5_f32;
            node.vel[0] = node.vel[0].clamp(-max_v, max_v);
            node.vel[1] = node.vel[1].clamp(-max_v, max_v);
            node.pos[0] += node.vel[0] * h;
            node.pos[1] += node.vel[1] * h;
        }

        // 2. XPBD Distance Constraints (Gauss-Seidel pass)
        let alpha_tilde = self.stretch_compliance / h2.max(1e-8);
        for _iter in 0..2 {
            for i in 0..(n - 1) {
                let rest = self.rest_lengths[i];
                let p0 = self.nodes[i].pos;
                let p1 = self.nodes[i + 1].pos;
                let w0 = self.nodes[i].inv_mass;
                let w1 = self.nodes[i + 1].inv_mass;
                let w_sum = w0 + w1 + alpha_tilde;
                if w_sum <= 1e-8 {
                    continue;
                }
                let dx = p1[0] - p0[0];
                let dy = p1[1] - p0[1];
                let dist = (dx * dx + dy * dy).sqrt();
                if dist < 1e-6 {
                    continue;
                }
                let c = dist - rest;
                let lambda = -c / w_sum;
                let nx = dx / dist;
                let ny = dy / dist;
                if w0 > 0.0 {
                    self.nodes[i].pos[0] -= w0 * lambda * nx;
                    self.nodes[i].pos[1] -= w0 * lambda * ny;
                }
                if w1 > 0.0 {
                    self.nodes[i + 1].pos[0] += w1 * lambda * nx;
                    self.nodes[i + 1].pos[1] += w1 * lambda * ny;
                }
            }
        }

        // 3. Bending smoothing + Max deflection bound + Head collision avoidance
        for i in 1..n {
            let rest_x = self.root[0] + self.nodes[i].rest_offset[0];
            let rest_y = self.root[1] + self.nodes[i].rest_offset[1];
            let mut dx = self.nodes[i].pos[0] - rest_x;
            let mut dy = self.nodes[i].pos[1] - rest_y;
            let d = (dx * dx + dy * dy).sqrt();
            let max_d = self.max_deflection * (i as f32 / (n - 1) as f32).max(0.25);
            if d > max_d && d > 1e-6 {
                let scale = max_d / d;
                dx *= scale;
                dy *= scale;
                self.nodes[i].pos = [rest_x + dx, rest_y + dy];
            }
            if self.collide_head
                && let Some(col) = collider
            {
                col.resolve(&mut self.nodes[i].pos);
            }
        }

        // 4. Derive post-projection velocities & guard NaN/Inf
        for i in 1..n {
            let node = &mut self.nodes[i];
            let vx = (node.pos[0] - node.prev_pos[0]) / h.max(1e-5);
            let vy = (node.pos[1] - node.prev_pos[1]) / h.max(1e-5);
            if vx.is_finite() && vy.is_finite() && node.pos[0].is_finite() && node.pos[1].is_finite() {
                node.vel = [vx.clamp(-2.5, 2.5), vy.clamp(-2.5, 2.5)];
            } else {
                let rest = [self.root[0] + node.rest_offset[0], self.root[1] + node.rest_offset[1]];
                node.pos = rest;
                node.prev_pos = rest;
                node.vel = [0.0, 0.0];
            }
        }
    }
}

/// Top-level Pygmalion XPBD Physics Engine managing all character flexible chains.
#[derive(Clone, Debug)]
pub struct PygmalionPhysicsEngine {
    pub config: PhysicsConfig,
    pub chains: Vec<XpbdChain>,
    pub head_collider: EllipseCollider,
    clock: f32,
    prev_head_state: [f32; 4], // angle_x, angle_y, angle_z, body_x
    prev_head_vel: [f32; 4],
    initialized: bool,
}

impl Default for PygmalionPhysicsEngine {
    fn default() -> Self {
        let mut engine = Self {
            config: PhysicsConfig::default(),
            chains: Vec::new(),
            head_collider: EllipseCollider {
                center: [0.5, 0.17],
                radius: [0.065, 0.06],
            },
            clock: 0.0,
            prev_head_state: [0.0; 4],
            prev_head_vel: [0.0; 4],
            initialized: false,
        };
        engine.configure_for_anchors([0.5, 0.17], [0.16, 0.13], 0.56);
        engine
    }
}

impl PygmalionPhysicsEngine {
    /// Build anatomical XPBD chains scaled to actual character face & body metrics.
    pub fn configure_for_anchors(
        &mut self,
        face_center: [f32; 2],
        face_size: [f32; 2],
        waist_y: f32,
    ) {
        let cx = face_center[0];
        let cy = face_center[1];
        let fw = face_size[0].clamp(0.06, 0.45);
        let fh = face_size[1].clamp(0.06, 0.45);

        // Head collision oval covers inner eyes/cheeks so side hair glides around face
        self.head_collider = EllipseCollider {
            center: [cx, cy + fh * 0.04],
            radius: [fw * 0.42, fh * 0.44],
        };

        self.chains = vec![
            XpbdChain::new(
                "hair_front",
                "前发 / 刘海",
                [cx, cy - fh * 0.62],
                [0.0, fh * 0.55],
                4,
                0.62,
                5.5,
                0.35,
                0.65,
                false,
                0.0,
            ),
            XpbdChain::new(
                "hair_side_l",
                "左侧发",
                [cx + fw * 0.58, cy - fh * 0.35],
                [fw * 0.16, fh * 1.45],
                5,
                0.44,
                4.2,
                0.55,
                0.95,
                true,
                0.8,
            ),
            XpbdChain::new(
                "hair_side_r",
                "右侧发",
                [cx - fw * 0.58, cy - fh * 0.35],
                [-fw * 0.16, fh * 1.45],
                5,
                0.44,
                4.2,
                0.55,
                0.95,
                true,
                1.6,
            ),
            XpbdChain::new(
                "hair_back_l",
                "左后发",
                [cx + fw * 0.45, cy - fh * 0.20],
                [fw * 0.32, fh * 2.15],
                5,
                0.30,
                3.4,
                0.70,
                1.05,
                false,
                2.2,
            ),
            XpbdChain::new(
                "hair_back_r",
                "右后发",
                [cx - fw * 0.45, cy - fh * 0.20],
                [-fw * 0.32, fh * 2.15],
                5,
                0.30,
                3.4,
                0.70,
                1.05,
                false,
                3.1,
            ),
            XpbdChain::new(
                "ear_l",
                "左耳 / 兽耳",
                [cx + fw * 0.44, cy - fh * 0.68],
                [fw * 0.14, -fh * 0.32],
                2,
                0.78,
                6.8,
                0.28,
                0.15,
                false,
                0.5,
            ),
            XpbdChain::new(
                "ear_r",
                "右耳 / 兽耳",
                [cx - fw * 0.44, cy - fh * 0.68],
                [-fw * 0.14, -fh * 0.32],
                2,
                0.78,
                6.8,
                0.28,
                0.15,
                false,
                1.1,
            ),
            XpbdChain::new(
                "cloth_skirt",
                "裙摆 / 衣摆",
                [cx, waist_y.clamp(0.35, 0.72)],
                [0.0, (fh * 1.55).min(0.26)],
                4,
                0.42,
                4.0,
                0.62,
                1.0,
                false,
                2.6,
            ),
            XpbdChain::new(
                "tail",
                "尾巴 / 飘带",
                [cx + fw * 0.45, (waist_y + 0.08).clamp(0.45, 0.80)],
                [fw * 0.85, fh * 0.45],
                5,
                0.34,
                3.2,
                0.72,
                0.55,
                false,
                3.9,
            ),
        ];
        self.initialized = false;
    }

    pub fn reset(&mut self) {
        for chain in &mut self.chains {
            chain.reset_to_rest();
        }
        self.prev_head_vel = [0.0; 4];
        self.initialized = false;
    }

    /// Step XPBD physics with fixed substeps, dt spike protection, and inertial coupling.
    pub fn step(
        &mut self,
        dt: f32,
        angle_x: f32,
        angle_y: f32,
        angle_z: f32,
        body_x: f32,
        body_z: f32,
    ) {
        if !self.config.enabled {
            return;
        }
        // Guard sleep/resume spikes or zero/negative dt
        if !dt.is_finite() || dt <= 0.0 {
            return;
        }
        let dt_clamped = dt.clamp(1.0 / 240.0, 0.05);
        self.clock += dt_clamped;

        let cur = [angle_x, angle_y, angle_z, body_x + body_z * 0.7];
        if !self.initialized {
            self.prev_head_state = cur;
            self.prev_head_vel = [0.0; 4];
            self.initialized = true;
            return;
        }

        // Compute angular velocity & acceleration (clamped against sudden teleports)
        let mut vel = [0.0_f32; 4];
        let mut acc = [0.0_f32; 4];
        for i in 0..4 {
            vel[i] = ((cur[i] - self.prev_head_state[i]) / dt_clamped).clamp(-220.0, 220.0);
            acc[i] = ((vel[i] - self.prev_head_vel[i]) / dt_clamped).clamp(-900.0, 900.0);
        }
        self.prev_head_state = cur;
        self.prev_head_vel = vel;

        let scale = self.config.global_scale.clamp(0.0, 2.0);
        // Lateral inertia: head turns right -> hair lags left, then swings right with gravity tilt
        let head_accel_x = (-(vel[0] * 0.0085 + acc[0] * 0.00055)
            - (vel[2] * 0.011 + acc[2] * 0.00065)
            - (vel[3] * 0.012)
            + angle_z.to_radians().sin() * self.config.gravity * 0.42
            + angle_x / 30.0 * 0.16)
            * scale;
        let head_accel_y = (-(vel[1] * 0.006 + acc[1] * 0.00035)
            + (vel[0].abs() * 0.0012))
            * scale;

        let body_accel_x = (-(vel[3] * 0.016 + acc[3] * 0.0007)
            + body_z.to_radians().sin() * self.config.gravity * 0.35
            + body_x / 10.0 * 0.14)
            * scale;

        let substeps = self.config.substeps.clamp(1, 8);
        let h = dt_clamped / substeps as f32;
        let collider = self.config.head_collision.then_some(self.head_collider);

        for _ in 0..substeps {
            for chain in &mut self.chains {
                let wind = (self.clock * self.config.wind_freq * 2.0 * std::f32::consts::PI
                    + chain.wind_phase)
                    .sin()
                    * self.config.wind_strength
                    * 0.15
                    * scale;
                let a = if chain.id == "cloth_skirt" || chain.id == "tail" {
                    [body_accel_x, head_accel_y * 0.35]
                } else {
                    [head_accel_x, head_accel_y]
                };
                chain.substep(h, a, self.config.gravity * scale, wind, collider);
            }
        }
    }

    pub fn sample(&self, chain_id: &str, t: f32) -> (f32, f32) {
        if !self.config.enabled {
            return (0.0, 0.0);
        }
        self.chains
            .iter()
            .find(|c| c.id == chain_id)
            .map(|c| c.sample_displacement(t))
            .unwrap_or((0.0, 0.0))
    }

    /// Compact scalar sway readout for legacy HUD / diagnostics (`[-1..+1]`).
    pub fn front_sway_scalar(&self) -> f32 {
        let (dx, _) = self.sample("hair_front", 1.0);
        (dx * 25.0).clamp(-1.0, 1.0)
    }

    pub fn back_sway_scalar(&self) -> f32 {
        let (dx_l, _) = self.sample("hair_back_l", 1.0);
        let (dx_r, _) = self.sample("hair_back_r", 1.0);
        ((dx_l + dx_r) * 12.0).clamp(-1.0, 1.0)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn xpbd_chains_converge_to_rest_without_drift() {
        let mut eng = PygmalionPhysicsEngine::default();
        eng.config.wind_strength = 0.0;
        // Inject sharp head turn impulse
        eng.step(1.0 / 60.0, 0.0, 0.0, 0.0, 0.0, 0.0);
        eng.step(1.0 / 60.0, 30.0, 10.0, 15.0, 5.0, 3.0);
        let (_, _) = eng.sample("hair_back_l", 1.0);
        for _ in 0..420 {
            eng.step(1.0 / 60.0, 0.0, 0.0, 0.0, 0.0, 0.0);
        }
        for chain in &eng.chains {
            let (dx, _) = chain.sample_displacement(1.0);
            assert!(dx.is_finite() && dx.abs() < 0.015, "chain {} did not settle: dx={dx}", chain.id);
        }
    }

    #[test]
    fn xpbd_survives_3600_frames_and_dt_spikes_without_nan() {
        let mut eng = PygmalionPhysicsEngine::default();
        for frame in 0..3600 {
            let t = frame as f32 / 60.0;
            // Inject occasional sleep/resume dt spikes and violent teleports
            let dt = if frame % 500 == 0 { 5.0 } else { 1.0 / 60.0 };
            let ax = if frame % 250 == 0 { 30.0 } else { (t * 2.1).sin() * 28.0 };
            let ay = (t * 1.3).cos() * 20.0;
            let az = (t * 1.7).sin() * 14.0;
            eng.step(dt, ax, ay, az, (t * 0.9).sin() * 8.0, (t * 0.7).cos() * 5.0);
        }
        for chain in &eng.chains {
            for node in &chain.nodes {
                assert!(node.pos[0].is_finite() && node.pos[1].is_finite());
                assert!(node.vel[0].is_finite() && node.vel[1].is_finite());
            }
        }
    }

    #[test]
    fn xpbd_head_collision_pushes_particles_outside_face_oval() {
        let col = EllipseCollider {
            center: [0.5, 0.2],
            radius: [0.08, 0.07],
        };
        let mut pt = [0.52, 0.21];
        assert!(col.resolve(&mut pt));
        let nx = (pt[0] - col.center[0]) / col.radius[0];
        let ny = (pt[1] - col.center[1]) / col.radius[1];
        assert!(nx * nx + ny * ny >= 0.999, "particle remained inside ellipse");
    }

    #[test]
    fn xpbd_impulse_produces_multi_segment_wave() {
        let mut eng = PygmalionPhysicsEngine::default();
        eng.config.wind_strength = 0.0;
        eng.step(1.0 / 60.0, 0.0, 0.0, 0.0, 0.0, 0.0);
        for step in 1..=10 {
            eng.step(1.0 / 60.0, step as f32 * 3.0, 0.0, 0.0, 0.0, 0.0);
        }
        let (mid_x, _) = eng.sample("hair_back_l", 0.5);
        let (tip_x, _) = eng.sample("hair_back_l", 1.0);
        assert!(tip_x.abs() > mid_x.abs() * 1.1, "tip should deflect further than mid-strand: mid={mid_x}, tip={tip_x}");
    }
}
