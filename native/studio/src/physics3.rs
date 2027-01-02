//! Native runtime for the standard physics3 document.
//!
//! Imported physics remains distinct from the editor's XPBD simulation. This
//! evaluator uses fixed-step constrained particles and parameter-normalized
//! inputs. It is shared by the native inspector and the acceptance CLI.
use std::collections::BTreeMap;
use serde::{Deserialize, Serialize};
use serde_json::Value;

#[derive(Clone, Copy, Debug, Deserialize, Serialize)]
pub struct ParameterRange {
    pub min: f64,
    pub max: f64,
    pub default: f64,
}

#[derive(Clone, Copy)]
enum Axis { X, Y, Angle }
fn number(doc: &Value, key: &str, fallback: f64) -> f64 {
    doc[key].as_f64().filter(|n| n.is_finite()).unwrap_or(fallback)
}
fn axis(doc: &Value, fallback: Axis) -> Axis {
    match doc["Type"].as_str() {
        Some("X") => Axis::X, Some("Y") => Axis::Y, Some("Angle") => Axis::Angle, _ => fallback
    }
}
fn signed_angle(a: [f64; 2], b: [f64; 2]) -> f64 {
    let v = a[1].atan2(a[0]) - b[1].atan2(b[0]);
    v.sin().atan2(v.cos())
}
fn norm(raw: &Value, fallback: f64) -> ParameterRange {
    let min = number(raw, "Minimum", -fallback);
    let max = number(raw, "Maximum", fallback);
    ParameterRange { min, max, default: number(raw, "Default", (min + max) * 0.5) }
}
fn normalized(value: f64, range: &ParameterRange, target: &ParameterRange, reflect: bool) -> f64 {
    let lo = range.min.min(range.max);
    let hi = range.min.max(range.max);
    if !value.is_finite() || !(lo..=hi).contains(&value) { return 0.0; }
    let mid = (lo + hi) * 0.5;
    let delta = value - mid;
    let span = if delta > 0.0 { hi - mid } else { lo - mid };
    let end = if delta > 0.0 { target.max.max(target.min) } else { target.min.min(target.max) };
    let result = if span.abs() > 1e-12 { delta * (end - target.default) / span + target.default } else { target.default };
    if reflect { result } else { -result }
}
struct Input { id: String, axis: Axis, weight: f64, reflect: bool }
struct Output { id: String, axis: Axis, vertex: usize, scale: f64, weight: f64, reflect: bool }
struct Particle {
    p: [f64; 2], v: [f64; 2], gravity: [f64; 2],
    mobility: f64, delay: f64, acceleration: f64, radius: f64,
}
struct Chain {
    inputs: Vec<Input>, outputs: Vec<Output>, particles: Vec<Particle>,
    position: ParameterRange, angle: ParameterRange,
}
pub struct Physics3 {
    pub fps: f64,
    wind: [f64; 2],
    gravity: [f64; 2],
    chains: Vec<Chain>,
    accumulator: f64,
    previous: BTreeMap<String, f64>,
    held: BTreeMap<String, f64>,
}
impl Physics3 {
    pub fn from_value(doc: &Value) -> Result<Self, String> {
        if doc["Version"].as_u64() != Some(3) {
            return Err("物理文档应为 physics3 Version 3".into());
        }
        let settings = doc["PhysicsSettings"].as_array().ok_or("物理文档缺少 PhysicsSettings")?;
        if settings.len() > 4096 { return Err("物理链超过 4096 条".into()); }
        let mut chains = Vec::with_capacity(settings.len());
        for setting in settings {
            let vertices = setting["Vertices"].as_array().ok_or("物理链缺少质点")?;
            if !(2..=256).contains(&vertices.len()) { return Err("每条物理链需要 2–256 个质点".into()); }
            let mut particles: Vec<Particle> = Vec::with_capacity(vertices.len());
            for (i, vertex) in vertices.iter().enumerate() {
                let radius = number(vertex, "Radius", 0.0).clamp(0.0, 1e6);
                // Initialize to the constrained hanging rest state, independent
                // of authoring coordinates stored in the file.
                let y = if i > 0 { particles[i - 1].p[1] + radius } else { 0.0 };
                particles.push(Particle {
                    p: [0.0, y], v: [0.0; 2], gravity: [0.0, 1.0],
                    mobility: number(vertex, "Mobility", 1.0).clamp(0.0, 1.0),
                    delay: number(vertex, "Delay", 1.0).clamp(0.0, 20.0),
                    acceleration: number(vertex, "Acceleration", 1.0).clamp(0.0, 100.0),
                    radius,
                });
            }
            let mut inputs = Vec::new();
            for v in setting["Input"].as_array().ok_or("物理链缺少 Input")? {
                inputs.push(Input {
                    id: v["Source"]["Id"].as_str().ok_or("物理输入缺少参数 ID")?.to_owned(),
                    axis: axis(v, Axis::X), weight: number(v, "Weight", 100.0).clamp(0.0, 100.0) / 100.0,
                    reflect: v["Reflect"].as_bool().unwrap_or(false),
                });
            }
            let mut outputs = Vec::new();
            for v in setting["Output"].as_array().ok_or("物理链缺少 Output")? {
                outputs.push(Output {
                    id: v["Destination"]["Id"].as_str().ok_or("物理输出缺少参数 ID")?.to_owned(),
                    axis: axis(v, Axis::Angle),
                    vertex: (number(v, "VertexIndex", 1.0) as usize).clamp(1, particles.len() - 1),
                    scale: number(v, "Scale", 1.0).clamp(-1e6, 1e6),
                    weight: number(v, "Weight", 100.0).clamp(0.0, 100.0) / 100.0,
                    reflect: v["Reflect"].as_bool().unwrap_or(false),
                });
            }
            chains.push(Chain {
                inputs, outputs, particles,
                position: norm(&setting["Normalization"]["Position"], 10.0),
                angle: norm(&setting["Normalization"]["Angle"], 10.0),
            });
        }
        let forces = &doc["Meta"]["EffectiveForces"];
        Ok(Self {
            fps: number(&doc["Meta"], "Fps", 60.0).clamp(1.0, 240.0),
            wind: [number(&forces["Wind"], "X", 0.0), -number(&forces["Wind"], "Y", 0.0)],
            gravity: [number(&forces["Gravity"], "X", 0.0), -number(&forces["Gravity"], "Y", -1.0)],
            chains, accumulator: 0.0, previous: BTreeMap::new(), held: BTreeMap::new(),
        })
    }

    pub fn step(&mut self, dt: f64, values: &mut BTreeMap<String, f64>, ranges: &BTreeMap<String, ParameterRange>) {
        if !dt.is_finite() || dt <= 0.0 { return; }
        self.accumulator += dt.min(0.25);
        let fixed = 1.0 / self.fps;
        let mut steps = 0;
        while self.accumulator + 1e-12 >= fixed && steps < 8 {
            self.advance(fixed, values, ranges);
            self.accumulator = (self.accumulator - fixed).max(0.0);
            steps += 1;
        }
        if steps == 8 { self.accumulator = 0.0; }
        if steps == 0 {
            for (id, value) in &self.held { values.insert(id.clone(), *value); }
        }
    }

    fn advance(&mut self, dt: f64, values: &mut BTreeMap<String, f64>, ranges: &BTreeMap<String, ParameterRange>) {
        let mut current = BTreeMap::new();
        for chain in &self.chains {
            for input in &chain.inputs {
                current.entry(input.id.clone()).or_insert_with(|| *values.get(&input.id).unwrap_or(&0.0));
            }
        }
        for chain in &mut self.chains {
            let (mut tx, mut ty, mut angle) = (0.0, 0.0, 0.0);
            for input in &chain.inputs {
                let Some(range) = ranges.get(&input.id) else { continue; };
                let raw = self.previous.get(&input.id).or_else(|| current.get(&input.id)).copied().unwrap_or(0.0);
                let target = match input.axis { Axis::Angle => &chain.angle, _ => &chain.position };
                let value = normalized(raw, range, target, input.reflect) * input.weight;
                match input.axis { Axis::X => tx += value, Axis::Y => ty += value, Axis::Angle => angle += value }
            }
            let rad = -angle.to_radians();
            chain.particles[0].p = [tx * rad.cos() - ty * rad.sin(), tx * rad.sin() + ty * rad.cos()];
            let g_angle = angle.to_radians() + signed_angle([0.0, 1.0], self.gravity);
            let gravity = [g_angle.sin(), g_angle.cos()];
            let limit = 0.001 * chain.position.max.abs();
            for i in 1..chain.particles.len() {
                let parent = chain.particles[i - 1].p;
                let v = &mut chain.particles[i];
                let old = v.p;
                let seg = [old[0] - parent[0], old[1] - parent[1]];
                let tilt = signed_angle(v.gravity, gravity) / 5.0;
                let rotated = [tilt.cos() * seg[0] - tilt.sin() * seg[1], tilt.sin() * seg[0] + tilt.cos() * seg[1]];
                let delay = v.delay * dt * 30.0;
                let mut next = [0.0; 2];
                for d in 0..2 {
                    next[d] = parent[d] + rotated[d] + v.v[d] * delay
                        + (gravity[d] * v.acceleration + self.wind[d]) * delay * delay;
                }
                let delta = [next[0] - parent[0], next[1] - parent[1]];
                let length = delta[0].hypot(delta[1]);
                if length > 1e-9 {
                    for d in 0..2 { next[d] = parent[d] + delta[d] * v.radius / length; }
                }
                if next[0].abs() < limit { next[0] = 0.0; }
                if delay != 0.0 {
                    for d in 0..2 { v.v[d] = (next[d] - old[d]) / delay * v.mobility; }
                }
                v.p = next;
                v.gravity = gravity;
            }
            for output in &chain.outputs {
                let Some(range) = ranges.get(&output.id) else { continue; };
                if !range.min.is_finite() || !range.max.is_finite() || range.min > range.max { continue; }
                let i = output.vertex;
                let p = &chain.particles;
                let delta = [p[i].p[0] - p[i - 1].p[0], p[i].p[1] - p[i - 1].p[1]];
                let before = if i >= 2 { [p[i - 1].p[0] - p[i - 2].p[0], p[i - 1].p[1] - p[i - 2].p[1]] } else { gravity };
                let raw = match output.axis { Axis::X => delta[0], Axis::Y => delta[1], Axis::Angle => signed_angle(delta, before) };
                let raw = raw * output.scale * if output.reflect { -1.0 } else { 1.0 };
                let clamped = raw.clamp(range.min, range.max);
                let base = *values.get(&output.id).unwrap_or(&range.default);
                let value = base * (1.0 - output.weight) + clamped * output.weight;
                let value = if value.is_finite() { value } else { range.default };
                values.insert(output.id.clone(), value);
                self.held.insert(output.id.clone(), value);
            }
        }
        self.previous = current;
    }
}

#[derive(Deserialize)]
pub struct SimulationRequest {
    pub physics: Value,
    pub ranges: BTreeMap<String, ParameterRange>,
    pub frames: Vec<BTreeMap<String, f64>>,
    pub dt: f64,
}
pub fn simulate_file(input: &std::path::Path, output: &std::path::Path) -> Result<std::path::PathBuf, String> {
    if input.metadata().map_err(|e| e.to_string())?.len() > 128 * 1024 * 1024 {
        return Err("物理输入超过 128 MiB".into());
    }
    let request: SimulationRequest = serde_json::from_reader(std::fs::File::open(input).map_err(|e| e.to_string())?)
        .map_err(|e| e.to_string())?;
    if request.frames.len() > 100_000 || !request.dt.is_finite() || !(0.0001..=1.0).contains(&request.dt) {
        return Err("物理模拟帧数或时间步长无效".into());
    }
    let mut engine = Physics3::from_value(&request.physics)?;
    let mut samples = Vec::with_capacity(request.frames.len());
    let mut values = BTreeMap::new();
    for frame in request.frames {
        values.extend(frame);
        engine.step(request.dt, &mut values, &request.ranges);
        samples.push(values.clone());
    }
    let file = std::fs::File::create(output).map_err(|e| e.to_string())?;
    serde_json::to_writer(&file, &samples).map_err(|e| e.to_string())?;
    file.sync_all().map_err(|e| e.to_string())?;
    Ok(output.to_owned())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn rejects_wrong_version_and_excessive_vertices() {
        assert!(Physics3::from_value(&serde_json::json!({"Version": 2})).is_err());
        assert!(Physics3::from_value(&serde_json::json!({"Version": 3, "PhysicsSettings": [{"Vertices": []}]})).is_err());
    }
    #[test]
    fn asymmetric_inputs_stay_finite_and_respect_reflection() {
        let range = ParameterRange { min: -10.0, max: 30.0, default: 0.0 };
        let target = ParameterRange { min: -2.0, max: 2.0, default: 0.0 };
        assert_eq!(normalized(10.0, &range, &target, true), 0.0);
        assert_eq!(normalized(30.0, &range, &target, false), -2.0);
        assert_eq!(normalized(-11.0, &range, &target, true), 0.0);
    }
}
