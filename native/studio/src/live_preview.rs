use std::sync::Arc;

use eframe::egui::{self, Color32, Mesh, Pos2, Rect, Shape, Stroke, TextureHandle, TextureOptions, Vec2};

use crate::inference::Segmentation;

/// Standard Live2D Cubism-aligned parameter vector for real-time 2.5D preview.
#[derive(Clone, Debug)]
pub struct Live2DParams {
    pub angle_x: f32,
    pub angle_y: f32,
    pub angle_z: f32,
    pub body_angle_x: f32,
    pub body_angle_z: f32,
    pub eye_l_open: f32,
    pub eye_r_open: f32,
    pub eyeball_x: f32,
    pub eyeball_y: f32,
    pub mouth_open: f32,
    pub breath: f32,
}

impl Default for Live2DParams {
    fn default() -> Self {
        Self {
            angle_x: 0.0,
            angle_y: 0.0,
            angle_z: 0.0,
            body_angle_x: 0.0,
            body_angle_z: 0.0,
            eye_l_open: 1.0,
            eye_r_open: 1.0,
            eyeball_x: 0.0,
            eyeball_y: 0.0,
            mouth_open: 0.0,
            breath: 0.0,
        }
    }
}

/// Damped pendulum physics for hair sway driven by head/body motion.
#[derive(Clone, Debug, Default)]
pub struct HairPhysics {
    pub front_pos: f32,
    pub front_vel: f32,
    pub back_pos: f32,
    pub back_vel: f32,
    prev_angle_x: f32,
    prev_angle_z: f32,
}

impl HairPhysics {
    pub fn step(&mut self, dt: f32, angle_x: f32, angle_z: f32, body_x: f32) {
        let dt = dt.clamp(1.0 / 240.0, 0.05);
        let dx = (angle_x - self.prev_angle_x) / dt;
        let dz = (angle_z - self.prev_angle_z) / dt;
        self.prev_angle_x = angle_x;
        self.prev_angle_z = angle_z;

        let target_front = (angle_x * 0.014 + angle_z * 0.018 + body_x * 0.015).clamp(-1.0, 1.0);
        let impulse = (-dx * 0.0018 - dz * 0.0015).clamp(-5.0, 5.0);

        let k_front = 48.0_f32;
        let damp_front = 6.5_f32;
        let acc_f = k_front * (target_front - self.front_pos) - damp_front * self.front_vel + impulse;
        self.front_vel = (self.front_vel + acc_f * dt).clamp(-6.0, 6.0);
        self.front_pos = (self.front_pos + self.front_vel * dt).clamp(-1.0, 1.0);

        let target_back = (angle_x * 0.018 + angle_z * 0.022 + body_x * 0.022).clamp(-1.0, 1.0);
        let k_back = 28.0_f32;
        let damp_back = 4.4_f32;
        let acc_b = k_back * (target_back - self.back_pos) - damp_back * self.back_vel + impulse * 1.15;
        self.back_vel = (self.back_vel + acc_b * dt).clamp(-6.0, 6.0);
        self.back_pos = (self.back_pos + self.back_vel * dt).clamp(-1.1, 1.1);
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum PartGroup {
    HairBack,
    HeadBase,
    EyeWhite,
    Iris,
    Eyelid,
    Brow,
    Nose,
    Mouth,
    MouthCavity,
    HairFront,
    Torso,
    Arm,
    Legs,
}

pub fn classify_part(name: &str) -> PartGroup {
    let n = name.to_ascii_lowercase();
    if n.contains("hair_back") || n.contains("back_hair") {
        PartGroup::HairBack
    } else if n.contains("hair") || n.contains("ahoge") || n.contains("bang") {
        PartGroup::HairFront
    } else if n.contains("irides") || n.contains("iris") || n.contains("pupil") {
        PartGroup::Iris
    } else if n.contains("eyewhite") || n.contains("sclera") {
        PartGroup::EyeWhite
    } else if n.contains("eyelid") || n.contains("eyelash") || n.contains("tear") {
        PartGroup::Eyelid
    } else if n.contains("brow") {
        PartGroup::Brow
    } else if n.contains("nose") {
        PartGroup::Nose
    } else if n.contains("mouth_cavity") {
        PartGroup::MouthCavity
    } else if n.contains("mouth") {
        PartGroup::Mouth
    } else if n.contains("face") || n.contains("head") || n.contains("cheek") || n.contains("ear") {
        PartGroup::HeadBase
    } else if n.contains("arm") || n.contains("hand") || n.contains("sleeve") {
        PartGroup::Arm
    } else if n.contains("thigh")
        || n.contains("calf")
        || n.contains("sock")
        || n.contains("boot")
        || n.contains("leg")
        || n.contains("shoe")
    {
        PartGroup::Legs
    } else {
        PartGroup::Torso
    }
}

/// Face-space geometric anchors in normalized canvas coordinates [0..1].
#[derive(Clone, Copy, Debug)]
pub struct FaceMetrics {
    pub center_x: f32,
    pub center_y: f32,
    pub width: f32,
    pub height: f32,
    pub neck_pivot: (f32, f32),
    pub eye_center_y: f32,
    pub mouth_center: (f32, f32),
}

impl Default for FaceMetrics {
    fn default() -> Self {
        Self {
            center_x: 0.5,
            center_y: 0.17,
            width: 0.16,
            height: 0.13,
            neck_pivot: (0.5, 0.245),
            eye_center_y: 0.165,
            mouth_center: (0.5, 0.205),
        }
    }
}

struct CachedLayer {
    group: PartGroup,
    visible: bool,
    opacity: u8,
    texture: TextureHandle,
    /// Normalized [0..1] bbox in canvas coordinates
    nx0: f32,
    ny0: f32,
    nx1: f32,
    ny1: f32,
}

/// Pure-Rust 2.5D mesh deformation renderer for segmented layers.
pub struct LivePreview {
    cache_key: (usize, usize),
    canvas_w: f32,
    canvas_h: f32,
    metrics: FaceMetrics,
    layers: Vec<CachedLayer>,
    pub params: Live2DParams,
    pub physics: HairPhysics,
    pub auto_showcase: bool,
    pub auto_breath_blink: bool,
    pub time: f32,
    last_frame_secs: Option<f64>,
    gaze: crate::gaze::GazeController,
}

impl Default for LivePreview {
    fn default() -> Self {
        Self {
            cache_key: (0, 0),
            canvas_w: 1.0,
            canvas_h: 1.0,
            metrics: FaceMetrics::default(),
            layers: Vec::new(),
            params: Live2DParams::default(),
            physics: HairPhysics::default(),
            auto_showcase: true,
            auto_breath_blink: true,
            time: 0.0,
            last_frame_secs: None,
            gaze: crate::gaze::GazeController::default(),
        }
    }
}

impl LivePreview {
    pub fn has_layers(&self) -> bool {
        !self.layers.is_empty()
    }

    pub fn set_gaze_target(&mut self, x: f32, y: f32) {
        self.gaze.set_target(x, y, None);
    }

    pub fn clear_gaze_target(&mut self) {
        self.gaze.clear();
    }

    pub fn sync_segmentation(&mut self, ctx: &egui::Context, seg: &Arc<Segmentation>) {
        let key = (Arc::as_ptr(seg) as usize, seg.layers.len());
        if self.cache_key == key && !self.layers.is_empty() {
            for (cached, src) in self.layers.iter_mut().zip(&seg.layers) {
                cached.visible = src.visible;
                cached.opacity = src.opacity;
            }
            return;
        }
        self.layers.clear();
        self.cache_key = key;
        self.gaze.reset();
        let cw = seg.image.width().max(1);
        let ch = seg.image.height().max(1);
        self.canvas_w = cw as f32;
        self.canvas_h = ch as f32;

        let mut face_bbox: Option<(f32, f32, f32, f32)> = None;
        let mut eye_y_sum = 0.0_f32;
        let mut eye_y_cnt = 0_u32;
        let mut mouth_pt: Option<(f32, f32)> = None;

        for (idx, layer) in seg.layers.iter().enumerate() {
            let rgba = seg.layer_image(idx);
            let Some((x0, y0, x1, y1)) = non_empty_bbox(&rgba) else {
                continue;
            };
            let pad = 2_u32;
            let px0 = x0.saturating_sub(pad);
            let py0 = y0.saturating_sub(pad);
            let px1 = (x1 + pad).min(cw - 1);
            let py1 = (y1 + pad).min(ch - 1);
            let sub_w = (px1 - px0 + 1) as usize;
            let sub_h = (py1 - py0 + 1) as usize;
            let mut pixels = Vec::with_capacity(sub_w * sub_h * 4);
            for y in py0..=py1 {
                for x in px0..=px1 {
                    pixels.extend_from_slice(&rgba.get_pixel(x, y).0);
                }
            }
            let color_image = egui::ColorImage::from_rgba_unmultiplied([sub_w, sub_h], &pixels);
            let texture = ctx.load_texture(
                format!("live2d-layer-{idx}-{}", layer.name),
                color_image,
                TextureOptions::LINEAR,
            );
            let nx0 = px0 as f32 / cw as f32;
            let ny0 = py0 as f32 / ch as f32;
            let nx1 = (px1 + 1) as f32 / cw as f32;
            let ny1 = (py1 + 1) as f32 / ch as f32;
            let group = classify_part(&layer.name);
            if group == PartGroup::HeadBase && layer.name.eq_ignore_ascii_case("face") {
                face_bbox = Some((nx0, ny0, nx1, ny1));
            }
            if matches!(group, PartGroup::EyeWhite | PartGroup::Iris) {
                eye_y_sum += (ny0 + ny1) * 0.5;
                eye_y_cnt += 1;
            }
            if group == PartGroup::Mouth {
                mouth_pt = Some(((nx0 + nx1) * 0.5, (ny0 + ny1) * 0.5));
            }
            self.layers.push(CachedLayer {
                group,
                visible: layer.visible,
                opacity: layer.opacity,
                texture,
                nx0,
                ny0,
                nx1,
                ny1,
            });
        }

        if let Some((fx0, fy0, fx1, fy1)) = face_bbox {
            let fw = (fx1 - fx0).max(0.06);
            let fh = (fy1 - fy0).max(0.06);
            let fcx = (fx0 + fx1) * 0.5;
            let fcy = (fy0 + fy1) * 0.5;
            self.metrics = FaceMetrics {
                center_x: fcx,
                center_y: fcy,
                width: fw,
                height: fh,
                neck_pivot: (fcx, fy1 + fh * 0.08),
                eye_center_y: if eye_y_cnt > 0 {
                    eye_y_sum / eye_y_cnt as f32
                } else {
                    fy0 + fh * 0.48
                },
                mouth_center: mouth_pt.unwrap_or((fcx, fy0 + fh * 0.78)),
            };
        }
    }

    /// Advance animation clock, optional 9-axis showcase, breath/blink, and hair physics.
    pub fn tick(&mut self, ctx: &egui::Context, external_driven: bool) {
        let now = ctx.input(|i| i.time);
        let dt = self
            .last_frame_secs
            .map_or(1.0 / 60.0, |prev| ((now - prev) as f32).clamp(1.0 / 240.0, 0.05));
        self.last_frame_secs = Some(now);
        self.time += dt;

        if self.auto_showcase && !external_driven {
            // Smooth 9-direction figure-8 orbit covering all 9 keyform quadrants
            let t = self.time;
            self.params.angle_x = (t * 0.90).sin() * 28.0;
            self.params.angle_y = (t * 0.58).sin() * 22.0;
            self.params.angle_z = (t * 0.45).cos() * 8.0;
            self.params.body_angle_x = (t * 0.90 - 0.30).sin() * 5.0;
            self.params.body_angle_z = (t * 0.45 - 0.25).cos() * 2.5;
            self.params.eyeball_x = (t * 0.90).sin() * 0.65;
            self.params.eyeball_y = (t * 0.58).sin() * 0.45;
            self.params.mouth_open = ((t * 1.35).sin() * 0.5 + 0.5).powf(3.0) * 0.45;
        }
        if !external_driven
            && let Some(gaze) = self.gaze.step(dt)
        {
            self.auto_showcase = false;
            self.params.angle_x = gaze.head_x;
            self.params.angle_y = gaze.head_y;
            self.params.body_angle_x = gaze.body_x;
            self.params.eyeball_x = gaze.eye_x;
            self.params.eyeball_y = gaze.eye_y;
        }

        if self.auto_breath_blink {
            self.params.breath = (self.time * 1.65).sin() * 0.5 + 0.5;
            if !external_driven {
                let cycle = self.time % 3.8;
                let blink = if cycle > 3.58 {
                    let u = (cycle - 3.58) / 0.22;
                    1.0 - (u * std::f32::consts::PI).sin().clamp(0.0, 1.0)
                } else {
                    1.0
                };
                self.params.eye_l_open = blink;
                self.params.eye_r_open = blink;
            }
        }

        self.physics.step(
            dt,
            self.params.angle_x,
            self.params.angle_z,
            self.params.body_angle_x,
        );
        ctx.request_repaint();
    }

    pub fn paint(
        &self,
        painter: &egui::Painter,
        rect: Rect,
        zoom: f32,
        show_mesh: bool,
        show_deformer: bool,
    ) {
        if self.layers.is_empty() {
            return;
        }
        let scale = (rect.width() / self.canvas_w).min(rect.height() / self.canvas_h) * zoom * 0.94;
        let draw_w = self.canvas_w * scale;
        let draw_h = self.canvas_h * scale;
        let origin = Pos2::new(
            rect.center().x - draw_w * 0.5,
            rect.center().y - draw_h * 0.5,
        );

        for layer in &self.layers {
            let show_cavity = layer.group == PartGroup::MouthCavity && self.params.mouth_open > 0.08;
            if !layer.visible && !show_cavity {
                continue;
            }
            let alpha = if show_cavity {
                ((self.params.mouth_open * 255.0).clamp(0.0, 255.0)) as u8
            } else {
                layer.opacity
            };
            if alpha == 0 {
                continue;
            }
            let (nx_grid, ny_grid) = match layer.group {
                PartGroup::HeadBase | PartGroup::HairFront | PartGroup::HairBack => (12_usize, 14_usize),
                _ => (8_usize, 10_usize),
            };
            let tint = Color32::from_rgba_unmultiplied(255, 255, 255, alpha);
            let mut mesh = Mesh::with_texture(layer.texture.id());
            let mut screen_pts = Vec::with_capacity((nx_grid + 1) * (ny_grid + 1));

            for iy in 0..=ny_grid {
                let v = iy as f32 / ny_grid as f32;
                let cy = layer.ny0 + (layer.ny1 - layer.ny0) * v;
                for ix in 0..=nx_grid {
                    let u = ix as f32 / nx_grid as f32;
                    let cx = layer.nx0 + (layer.nx1 - layer.nx0) * u;
                    let (dx, dy) = deform_vertex(
                        cx,
                        cy,
                        u,
                        v,
                        layer.group,
                        &self.metrics,
                        &self.params,
                        &self.physics,
                    );
                    let pos = Pos2::new(origin.x + dx * draw_w, origin.y + dy * draw_h);
                    screen_pts.push(pos);
                    mesh.vertices.push(egui::epaint::Vertex {
                        pos,
                        uv: Pos2::new(u, v),
                        color: tint,
                    });
                }
            }

            let stride = (nx_grid + 1) as u32;
            for iy in 0..ny_grid as u32 {
                for ix in 0..nx_grid as u32 {
                    let a = iy * stride + ix;
                    let b = a + 1;
                    let c = a + stride;
                    let d = c + 1;
                    mesh.add_triangle(a, b, d);
                    mesh.add_triangle(a, d, c);
                }
            }
            painter.add(Shape::mesh(mesh));

            if show_mesh && matches!(layer.group, PartGroup::HeadBase | PartGroup::HairFront) {
                let wire = Stroke::new(0.6_f32, Color32::from_rgba_unmultiplied(125, 211, 252, 70));
                let cols = nx_grid + 1;
                for iy in 0..=ny_grid {
                    for ix in 0..nx_grid {
                        let a = screen_pts[iy * cols + ix];
                        let b = screen_pts[iy * cols + ix + 1];
                        painter.line_segment([a, b], wire);
                    }
                }
                for iy in 0..ny_grid {
                    for ix in 0..=nx_grid {
                        let a = screen_pts[iy * cols + ix];
                        let b = screen_pts[(iy + 1) * cols + ix];
                        painter.line_segment([a, b], wire);
                    }
                }
            }
        }

        if show_deformer {
            let (px, py) = self.metrics.neck_pivot;
            let pivot_screen = Pos2::new(origin.x + px * draw_w, origin.y + py * draw_h);
            let box_w = self.metrics.width * draw_w * 1.9;
            let box_h = self.metrics.height * draw_h * 1.9;
            let shift_x = (self.params.angle_x / 30.0) * self.metrics.width * draw_w * 0.14;
            let shift_y = -(self.params.angle_y / 30.0) * self.metrics.height * draw_h * 0.10;
            let center = Pos2::new(
                origin.x + self.metrics.center_x * draw_w + shift_x,
                origin.y + self.metrics.center_y * draw_h + shift_y,
            );
            let def_rect = Rect::from_center_size(center, Vec2::new(box_w, box_h));
            let stroke = Stroke::new(1.2_f32, Color32::from_rgba_unmultiplied(192, 132, 252, 180));
            painter.rect_stroke(def_rect, 4.0, stroke, egui::StrokeKind::Middle);
            for corner in [
                def_rect.left_top(),
                def_rect.right_top(),
                def_rect.left_bottom(),
                def_rect.right_bottom(),
            ] {
                painter.circle_filled(corner, 3.5, Color32::from_rgb(56, 189, 248));
            }
            painter.circle_stroke(pivot_screen, 5.0, Stroke::new(1.5_f32, Color32::from_rgb(52, 211, 153)));
        }
    }
}

/// Face-metric 3D spherical projection + Live2D Cubism-style 9-direction head turn.
#[allow(clippy::too_many_arguments)]
pub fn deform_vertex(
    x: f32,
    y: f32,
    _u: f32,
    v: f32,
    group: PartGroup,
    m: &FaceMetrics,
    p: &Live2DParams,
    phys: &HairPhysics,
) -> (f32, f32) {
    let ax = (p.angle_x / 30.0).clamp(-1.0, 1.0);
    let ay = (p.angle_y / 30.0).clamp(-1.0, 1.0);
    let az_rad = p.angle_z.to_radians() * 0.45;
    let bx = (p.body_angle_x / 10.0).clamp(-1.0, 1.0);
    let bz_rad = p.body_angle_z.to_radians() * 0.35;
    let breath = p.breath.clamp(0.0, 1.0);

    let mut ox = x;
    let mut oy = y;

    // 1. Body-level motion (torso/head/arms follow subtle body tilt + breath)
    let hip_y = 0.58_f32;
    if group != PartGroup::Legs {
        let upper_w = ((hip_y - y) / hip_y).clamp(0.0, 1.15);
        ox += bx * 0.008 * upper_w;
        oy -= breath * 0.0045 * upper_w;
        if group == PartGroup::Torso {
            let cx = x - 0.5;
            ox += cx * breath * 0.014 * upper_w;
        }
        let rx = ox - 0.5;
        let ry = oy - hip_y;
        let (s, c) = (bz_rad * upper_w.min(1.0)).sin_cos();
        ox = 0.5 + rx * c - ry * s;
        oy = hip_y + rx * s + ry * c;
    }

    // 2. Head group: face-metric spherical 9-direction turn
    let is_head = matches!(
        group,
        PartGroup::HairBack
            | PartGroup::HeadBase
            | PartGroup::EyeWhite
            | PartGroup::Iris
            | PartGroup::Eyelid
            | PartGroup::Brow
            | PartGroup::Nose
            | PartGroup::Mouth
            | PartGroup::MouthCavity
            | PartGroup::HairFront
    );
    if is_head {
        let fw = m.width;
        let fh = m.height;
        // Normalized coordinates relative to face center (-1..+1 across face)
        let u_face = ((ox - m.center_x) / (fw * 0.5)).clamp(-2.5, 2.5);
        let v_face = ((oy - m.center_y) / (fh * 0.5)).clamp(-2.5, 2.5);

        // Far-side indicator: >0 when vertex is on the side we are turning TOWARD
        let far_side = (u_face * ax).clamp(-1.5, 1.5);

        match group {
            PartGroup::HeadBase => {
                // Skull/face contour: subtle translation + asymmetric far-cheek compression
                ox += ax * fw * 0.045;
                // Compress far cheek inward, keep near cheek fuller (3D sphere silhouette)
                if far_side > 0.0 {
                    ox -= ax.signum() * far_side * ax.abs() * fw * 0.055;
                }
                // Chin subtly follows turn more than forehead
                let chin_w = v_face.clamp(0.0, 1.0);
                ox += ax * chin_w * fw * 0.025;
                // Pitch: looking up lifts chin/cheeks slightly, looking down tucks chin
                oy -= ay * fh * 0.055;
                oy -= ay * (1.0 - u_face.abs().min(1.0)) * fh * 0.025;
            }
            PartGroup::EyeWhite | PartGroup::Iris | PartGroup::Eyelid | PartGroup::Brow => {
                // Features sit on front hemisphere: shift with turn + asymmetric far-eye narrowing
                let shift_x = ax * fw * 0.125;
                // Far eye compresses horizontally toward face center (key 3D Live2D cue)
                let compress = if far_side > 0.0 {
                    -ax.signum() * far_side * ax.abs() * fw * 0.065
                } else {
                    0.0
                };
                ox += shift_x + compress;

                // Vertical pitch + subtle 3D arc (far eye drops slightly when looking up/down)
                oy -= ay * fh * 0.115;
                oy += ax * u_face * ay * fh * 0.02;

                // Blink vertical squash around eye center
                if matches!(group, PartGroup::EyeWhite | PartGroup::Iris) {
                    let open = ((p.eye_l_open + p.eye_r_open) * 0.5).clamp(0.05, 1.0);
                    oy = m.eye_center_y + (oy - m.eye_center_y) * open;
                }
                // Iris gaze tracking
                if group == PartGroup::Iris {
                    ox += p.eyeball_x.clamp(-1.0, 1.0) * fw * 0.035;
                    oy -= p.eyeball_y.clamp(-1.0, 1.0) * fh * 0.028;
                }
            }
            PartGroup::Nose => {
                // Nose protrudes furthest on the face sphere
                ox += ax * fw * 0.165;
                oy -= ay * fh * 0.13;
            }
            PartGroup::Mouth | PartGroup::MouthCavity => {
                ox += ax * fw * 0.125;
                if far_side > 0.0 {
                    ox -= ax.signum() * far_side * ax.abs() * fw * 0.04;
                }
                oy -= ay * fh * 0.105;
                let mouth = p.mouth_open.clamp(0.0, 1.0);
                oy = m.mouth_center.1 + (oy - m.mouth_center.1) * (1.0 + mouth * 0.85) + mouth * fh * 0.025;
            }
            PartGroup::HairFront => {
                // Crown anchored to skull; bangs wrap around front sphere without detaching
                let bang_zone = (1.0 - (v_face + 0.3).abs() * 0.5).clamp(0.35, 1.0);
                ox += ax * fw * (0.06 + 0.07 * bang_zone);
                if far_side > 0.0 {
                    ox -= ax.signum() * far_side * ax.abs() * fw * 0.05;
                }
                oy -= ay * fh * (0.06 + 0.05 * bang_zone);
                // Hair sway ONLY on lower tips so hairline/ears stay rock-solid
                let tip_w = ((v - 0.45) / 0.55).clamp(0.0, 1.0).powi(2);
                ox += phys.front_pos * fw * 0.09 * tip_w;
                oy += phys.front_pos.abs() * fh * 0.015 * tip_w;
            }
            PartGroup::HairBack => {
                // Back hair moves opposite to AngleX/Y for depth parallax, anchored near crown
                let lower_w = ((v - 0.15) / 0.85).clamp(0.0, 1.0);
                ox -= ax * fw * (0.04 + 0.07 * lower_w);
                oy += ay * fh * (0.03 + 0.05 * lower_w);
                // Pendulum sway on lower back hair
                let tip_w = ((v - 0.30) / 0.70).clamp(0.0, 1.0).powi(2);
                ox += phys.back_pos * fw * 0.14 * tip_w;
                oy += phys.back_pos.abs() * fh * 0.02 * tip_w;
            }
            _ => {}
        }

        // Head Angle Z rotation cleanly around neck pivot
        let (px, py) = m.neck_pivot;
        let rx = ox - px;
        let ry = oy - py;
        let (s, c) = az_rad.sin_cos();
        ox = px + rx * c - ry * s;
        oy = py + rx * s + ry * c;
    }

    (ox, oy)
}

fn non_empty_bbox(img: &image::RgbaImage) -> Option<(u32, u32, u32, u32)> {
    let (w, h) = img.dimensions();
    let mut min_x = w;
    let mut min_y = h;
    let mut max_x = 0_u32;
    let mut max_y = 0_u32;
    let mut found = false;
    for y in 0..h {
        for x in 0..w {
            if img.get_pixel(x, y).0[3] > 4 {
                found = true;
                if x < min_x {
                    min_x = x;
                }
                if y < min_y {
                    min_y = y;
                }
                if x > max_x {
                    max_x = x;
                }
                if y > max_y {
                    max_y = y;
                }
            }
        }
    }
    found.then_some((min_x, min_y, max_x, max_y))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn neutral_pose_is_identity() {
        let p = Live2DParams::default();
        let phys = HairPhysics::default();
        let m = FaceMetrics::default();
        let (dx, dy) = deform_vertex(0.48, 0.18, 0.5, 0.5, PartGroup::HeadBase, &m, &p, &phys);
        assert!((dx - 0.48).abs() < 1e-5, "dx={dx}");
        assert!((dy - 0.18).abs() < 1e-5, "dy={dy}");
    }

    #[test]
    fn angle_x_parallax_and_asymmetric_foreshortening() {
        let mut p = Live2DParams::default();
        p.angle_x = 30.0;
        let phys = HairPhysics::default();
        let m = FaceMetrics::default();
        let (nose_x, _) = deform_vertex(m.center_x, m.center_y, 0.5, 0.5, PartGroup::Nose, &m, &p, &phys);
        let (face_x, _) = deform_vertex(m.center_x, m.center_y, 0.5, 0.5, PartGroup::HeadBase, &m, &p, &phys);
        let (back_x, _) = deform_vertex(m.center_x, m.center_y, 0.5, 0.6, PartGroup::HairBack, &m, &p, &phys);
        assert!(nose_x > face_x, "nose should lead face on right turn");
        assert!(back_x < face_x, "back hair should parallax opposite to face");

        // Far-eye (right side, u_face > 0) should compress closer to center than near-eye (left side)
        let left_eye_x = m.center_x - m.width * 0.25;
        let right_eye_x = m.center_x + m.width * 0.25;
        let (lx_out, _) = deform_vertex(left_eye_x, m.eye_center_y, 0.5, 0.5, PartGroup::EyeWhite, &m, &p, &phys);
        let (rx_out, _) = deform_vertex(right_eye_x, m.eye_center_y, 0.5, 0.5, PartGroup::EyeWhite, &m, &p, &phys);
        let orig_span = right_eye_x - left_eye_x;
        let new_span = rx_out - lx_out;
        assert!(new_span < orig_span, "far-side eye should foreshorten inward");
    }

    #[test]
    fn hair_physics_converges_after_impulse() {
        let mut phys = HairPhysics::default();
        phys.step(1.0 / 60.0, 30.0, 10.0, 5.0);
        for _ in 0..300 {
            phys.step(1.0 / 60.0, 0.0, 0.0, 0.0);
        }
        assert!(phys.front_pos.is_finite() && phys.front_pos.abs() < 0.02);
        assert!(phys.back_pos.is_finite() && phys.back_pos.abs() < 0.02);
    }
}
