use std::{
    sync::{Arc, mpsc},
    time::Duration,
};

use eframe::egui::{self, Color32, CornerRadius, Margin, RichText, Stroke};
use serde::Deserialize;
use serde_json::Value;

use crate::{
    inference::Segmentation,
    live_preview::{LivePreview, MeshDensity, OverlayOptions, PartGroup},
    param_mixer::ExpressionPreset,
    runtime_tools::Tools,
    theme,
};

#[derive(serde::Serialize, Deserialize)]
struct State {
    #[serde(default)]
    native: bool,
    source_url: String,
    model_url: String,
    version: String,
    preview_only: bool,
    document: Value,
}

#[derive(Deserialize)]
struct Build {
    model_url: String,
    version: String,
    moc3_bytes: u64,
    runtime_ready: bool,
    blocker: Option<String>,
}

#[derive(Clone, Deserialize)]
struct ModelEntry {
    name: String,
    model3_url: String,
    #[serde(default)]
    model3_json: String,
    #[serde(default)]
    mod_time: String,
}

#[derive(Deserialize)]
struct ModelsList {
    models: Option<Vec<ModelEntry>>,
}

enum Response {
    State(State),
    Built(Build),
    Models(Vec<ModelEntry>),
}

pub struct Editor {
    pub source: String,
    state: Option<State>,
    models: Vec<ModelEntry>,
    models_loaded: bool,
    undo: Vec<Value>,
    redo: Vec<Value>,
    dirty: bool,
    mesh: usize,
    mesh_search: String,
    part_filter: String,
    shape: usize,
    vertex: usize,
    parameter: usize,
    key_value: f64,
    drag: Option<(usize, egui::Pos2)>,
    deformer: usize,
    zoom: f32,
    pan:egui::Vec2,
    angle_x: f32,
    angle_y: f32,
    show_mesh: bool,
    show_deformer: bool,
    show_skeleton: bool,
    show_physics: bool,
    show_depth: bool,
    edit_native_mesh: bool,
    show_onion_skin: bool,
    status: String,
    status_is_error: bool,
    pending: Option<mpsc::Receiver<Result<Response, String>>>,
    check_report: Option<String>,
}

impl Default for Editor {
    fn default() -> Self {
        Self {
            source: String::new(),
            state: None,
            models: Vec::new(),
            models_loaded: false,
            undo: Vec::new(),
            redo: Vec::new(),
            dirty: false,
            mesh: 0,
            mesh_search: String::new(),
            part_filter: String::new(),
            shape: 0,
            vertex: 0,
            parameter: 0,
            key_value: 0.0,
            drag: None,
            deformer: 0,
            zoom: 1.0,
            pan:egui::Vec2::ZERO,
            angle_x: 0.0,
            angle_y: 0.0,
            show_mesh: false,
            show_deformer: false,
            show_skeleton: false,
            show_physics: false,
            show_depth: false,
            edit_native_mesh: false,
            show_onion_skin: false,
            status: "从左侧选择模型或输入 /output/.../model3.json 读取绑定".into(),
            status_is_error: false,
            pending: None,
            check_report: None,
        }
    }
}

impl Editor {
    pub fn document_snapshot(&self) -> Option<Value> {
        self.state.as_ref().and_then(|state| serde_json::to_value(state).ok())
    }

    pub fn restore_document(&mut self, snapshot: Value) -> Result<(), String> {
        let state: State = serde_json::from_value(snapshot).map_err(|error| error.to_string())?;
        if state.native { LivePreview::validate_native_document(&state.document)?; }
        if !state.document["meshes"].is_array()
            || !state.document["parameters"].is_array()
            || !state.document["deformers"].is_array()
        {
            return Err("项目绑定文档结构无效".into());
        }
        self.source = state.source_url.clone();
        self.state = Some(state);
        self.dirty = false;
        self.undo.clear();
        self.redo.clear();
        self.set_ok("项目绑定及关键形状已恢复");
        Ok(())
    }

    pub fn poll(&mut self, _ctx: &egui::Context) {
        let Some(pending) = &self.pending else {
            return;
        };
        match pending.try_recv() {
            Ok(result) => {
                self.pending = None;
                match result {
                    Ok(Response::Models(models)) => {
                        let total = models.len();
                        let editable: Vec<ModelEntry> = models
                            .into_iter()
                            .filter(|m| !m.model3_url.starts_with("/output/rig-editor/"))
                            .collect();
                        let count = editable.len();
                        self.models = editable;
                        if (self.source.trim().is_empty()
                            || self.source.starts_with("/output/rig-editor/"))
                            && let Some(first) = self.models.first()
                        {
                            self.source = first.model3_url.clone();
                        }
                        if count == 0 && total > 0 {
                            self.set_err(format!(
                                "检测到 {total} 个编译快照，但未找到可编辑原始模型（非 /output/rig-editor/）"
                            ));
                        } else if count < total {
                            self.set_ok(format!(
                                "已发现 {count} 个可编辑模型（自动隐藏 {} 个编译快照）",
                                total - count
                            ));
                        } else {
                            self.set_ok(format!("已发现 {count} 个服务模型"));
                        }
                    }
                    Ok(Response::State(state)) => {
                        let meshes = state.document["meshes"].as_array().map_or(0, Vec::len);
                        let deformers = state.document["deformers"].as_array().map_or(0, Vec::len);
                        let params = state.document["parameters"].as_array().map_or(0, Vec::len);
                        self.set_ok(format!(
                            "已读取版本 {} · {meshes} 网格 / {deformers} 变形器 / {params} 参数",
                            state.version
                        ));
                        self.source = state.source_url.clone();
                        self.mesh = 0;
                        self.drag = None;
                        self.shape = 0;
                        self.vertex = 0;
                        self.deformer = 0;
                        self.undo.clear();
                        self.redo.clear();
                        self.dirty = false;
                        self.state = Some(state);
                    }
                    Ok(Response::Built(result)) => {
                        let msg = format!(
                            "重编译完成 {} · {} B · {}",
                            result.version,
                            result.moc3_bytes,
                            if result.runtime_ready {
                                "官方运行时已验证".to_owned()
                            } else {
                                result
                                    .blocker
                                    .unwrap_or_else(|| "官方运行时待验证".into())
                            }
                        );
                        self.status_is_error = !result.runtime_ready;
                        self.status = format!("{msg}\n{}", result.model_url);
                    }
                    Err(error) => self.set_err(error),
                }
            }
            Err(mpsc::TryRecvError::Disconnected) => {
                self.pending = None;
                self.set_err("绑定请求提前退出");
            }
            Err(mpsc::TryRecvError::Empty) => {}
        }
    }

    pub fn undo(&mut self) {
        if let Some(state) = &mut self.state
            && let Some(doc) = self.undo.pop()
        {
            self.redo.push(std::mem::replace(&mut state.document, doc));
            self.shape = 0;
            self.vertex = 0;
            self.dirty = true;
        }
    }

    pub fn redo(&mut self) {
        if let Some(state) = &mut self.state
            && let Some(doc) = self.redo.pop()
        {
            self.undo.push(std::mem::replace(&mut state.document, doc));
            self.shape = 0;
            self.vertex = 0;
            self.dirty = true;
        }
    }

    pub(crate) fn has_pending_work(&self)->bool{self.pending.is_some()}
    pub fn has_loaded_state(&self) -> bool {
        self.state.is_some()
    }

    pub fn undo_count(&self) -> usize {
        self.undo.len()
    }

    pub fn redo_count(&self) -> usize {
        self.redo.len()
    }

    pub fn is_dirty(&self) -> bool {
        self.dirty
    }

    pub fn mark_native_saved(&mut self) {
        if self.state.as_ref().is_some_and(|s| s.native) { self.dirty = false; }
    }

    pub fn reset_zoom(&mut self) {
        self.pan=egui::Vec2::ZERO;
        self.zoom = 1.0;
    }

    pub fn reset_live_pose(&mut self, live_preview: &mut LivePreview) {
        live_preview.auto_showcase = false;
        self.angle_x = 0.0;
        self.angle_y = 0.0;
        live_preview.params = Default::default();
        live_preview.set_expression(ExpressionPreset::Neutral);
        live_preview.physics.reset();
    }

    fn set_ok(&mut self, msg: impl Into<String>) {
        self.status = msg.into();
        self.status_is_error = false;
    }

    fn set_err(&mut self, msg: impl Into<String>) {
        self.status = msg.into();
        self.status_is_error = true;
    }

    fn draw_9dir_pad(&mut self, ui: &mut egui::Ui, tools: &mut Tools, live_preview: &mut LivePreview) {
        if live_preview.auto_showcase {
            self.angle_x = live_preview.params.angle_x;
            self.angle_y = live_preview.params.angle_y;
        }
        theme::card_frame().show(ui, |ui| {
            ui.horizontal(|ui| {
                ui.label(RichText::new("转头与姿势").size(12.5).strong());
                ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                    if ui.small_button("归零").clicked() {
                        self.reset_live_pose(live_preview);
                        tools.set_angle_xy(0.0, 0.0);
                    }
                    if ui
                        .selectable_label(live_preview.auto_showcase, "自动演示")
                        .on_hover_text("循环预览九个方向的转头、呼吸、眨眼和发丝摆动")
                        .clicked()
                    {
                        live_preview.auto_showcase = !live_preview.auto_showcase;
                    }
                });
            });
            ui.add_space(6.0);

            // Side-by-side: Interactive 3D Glass Pose Trackball Sphere + Cubism 3x3 Keyform Matrix
            ui.horizontal(|ui| {
                // 1) Interactive 3D Glass Pose Trackball Sphere (108x108)
                let sphere_d = 108.0_f32;
                let (s_rect, s_resp) =
                    ui.allocate_exact_size(egui::vec2(sphere_d, sphere_d), egui::Sense::click_and_drag());
                let painter = ui.painter_at(s_rect);
                let center = s_rect.center();
                let r = sphere_d * 0.46;

                // Smoked-glass sphere backdrop + ambient rim glow
                painter.circle_filled(center, r + 2.5, theme::accent_cyan_bg());
                painter.circle_filled(center, r, theme::viewport_bg());
                painter.circle_filled(
                    egui::pos2(center.x - r * 0.24, center.y - r * 0.26),
                    r * 0.46,
                    theme::stage_glow().linear_multiply(0.55),
                );
                painter.circle_stroke(center, r, Stroke::new(1.4_f32, theme::border_strong()));

                // 3D-projected latitude & longitude arcs reacting to current Angle X/Y
                let nx = (live_preview.resolved.angle_x / 30.0).clamp(-1.0, 1.0);
                let ny = (live_preview.resolved.angle_y / 30.0).clamp(-1.0, 1.0);
                let arc_stroke = Stroke::new(1.0_f32, theme::border_subtle());
                let eq_stroke = Stroke::new(1.2_f32, Color32::from_rgba_unmultiplied(94, 234, 212, 130));
                let segs = 24_usize;
                for i in 0..segs {
                    let t0 = (i as f32 / segs as f32) * std::f32::consts::PI - std::f32::consts::FRAC_PI_2;
                    let t1 = ((i + 1) as f32 / segs as f32) * std::f32::consts::PI - std::f32::consts::FRAC_PI_2;
                    // Meridian through current yaw
                    let p0 = egui::pos2(
                        center.x + r * t0.cos() * nx * 0.85,
                        center.y + r * t0.sin(),
                    );
                    let p1 = egui::pos2(
                        center.x + r * t1.cos() * nx * 0.85,
                        center.y + r * t1.sin(),
                    );
                    painter.line_segment([p0, p1], eq_stroke);
                    // Parallel through current pitch
                    let q0 = egui::pos2(
                        center.x + r * t0.sin(),
                        center.y - r * t0.cos() * ny * 0.85,
                    );
                    let q1 = egui::pos2(
                        center.x + r * t1.sin(),
                        center.y - r * t1.cos() * ny * 0.85,
                    );
                    painter.line_segment([q0, q1], eq_stroke);
                }
                // Static center crosshair
                painter.line_segment(
                    [egui::pos2(center.x - r, center.y), egui::pos2(center.x + r, center.y)],
                    arc_stroke,
                );
                painter.line_segment(
                    [egui::pos2(center.x, center.y - r), egui::pos2(center.x, center.y + r)],
                    arc_stroke,
                );

                // Drag or click sphere to steer Angle X/Y smoothly; double-click resets
                if s_resp.double_clicked() {
                    live_preview.auto_showcase = false;
                    self.angle_x = 0.0;
                    self.angle_y = 0.0;
                    live_preview.params.angle_x = 0.0;
                    live_preview.params.angle_y = 0.0;
                    tools.set_angle_xy(0.0, 0.0);
                } else if (s_resp.clicked() || s_resp.dragged())
                    && let Some(pos) = s_resp.interact_pointer_pos()
                {
                    let dx = ((pos.x - center.x) / r).clamp(-1.0, 1.0);
                    let dy = ((center.y - pos.y) / r).clamp(-1.0, 1.0);
                    live_preview.auto_showcase = false;
                    self.angle_x = (dx * 30.0).clamp(-30.0, 30.0);
                    self.angle_y = (dy * 30.0).clamp(-30.0, 30.0);
                    live_preview.params.angle_x = self.angle_x;
                    live_preview.params.angle_y = self.angle_y;
                    tools.set_angle_xy(self.angle_x, self.angle_y);
                }

                // Glowing gimbal target dot on sphere surface
                let len_sq = nx * nx + ny * ny;
                let (sx, sy) = if len_sq > 1.0 {
                    let s = len_sq.sqrt();
                    (nx / s, ny / s)
                } else {
                    (nx, ny)
                };
                let handle_pos = egui::pos2(center.x + sx * r * 0.84, center.y - sy * r * 0.84);
                painter.line_segment(
                    [center, handle_pos],
                    Stroke::new(1.5_f32, Color32::from_rgba_unmultiplied(245, 185, 113, 180)),
                );
                painter.circle_stroke(handle_pos, 7.5, Stroke::new(1.8_f32, theme::accent_gold()));
                painter.circle_filled(handle_pos, 3.8, theme::accent_cyan());

                ui.add_space(6.0);

                // 2) Tactile 3x3 Visual Keyform Matrix
                ui.vertical(|ui| {
                    ui.label(
                        RichText::new("3×3 关键形态")
                            .size(10.5)
                            .strong()
                            .color(theme::text_secondary()),
                    );
                    ui.add_space(3.0);
                    let arrows = [
                        ("↖", -30.0_f32, 30.0_f32, 0_usize),
                        ("↑", 0.0, 30.0, 1),
                        ("↗", 30.0, 30.0, 2),
                        ("←", -30.0, 0.0, 3),
                        ("●", 0.0, 0.0, 4),
                        ("→", 30.0, 0.0, 5),
                        ("↙", -30.0, -30.0, 6),
                        ("↓", 0.0, -30.0, 7),
                        ("↘", 30.0, -30.0, 8),
                    ];
                    ui.spacing_mut().item_spacing = egui::vec2(3.0, 3.0);
                    for row in 0..3 {
                        ui.horizontal(|ui| {
                            for col in 0..3 {
                                let (sym, gx, gy, kf_idx) = arrows[row * 3 + col];
                                let active = (self.angle_x - gx).abs() < 4.5
                                    && (self.angle_y - gy).abs() < 4.5;
                                let edited = live_preview.active_binding().lattice.has_edits(kf_idx);
                                let fill = if active {
                                    theme::accent_cyan()
                                } else if edited {
                                    theme::accent_gold_bg()
                                } else {
                                    theme::bg_elevated()
                                };
                                let fg = if active {
                                    theme::on_accent()
                                } else if edited {
                                    theme::accent_gold()
                                } else {
                                    theme::text_primary()
                                };
                                let btn = egui::Button::new(RichText::new(sym).size(12.0).color(fg))
                                    .fill(fill)
                                    .stroke(Stroke::new(
                                        1.0_f32,
                                        if edited {
                                            theme::accent_gold()
                                        } else {
                                            theme::border_subtle()
                                        },
                                    ))
                                    .corner_radius(CornerRadius::same(6))
                                    .min_size(egui::vec2(28.0, 26.0));
                                let tip = if edited {
                                    format!("跳至关键形态 ({gx:+.0}°, {gy:+.0}°) · 已有 3×3 变形笼精修")
                                } else {
                                    format!("跳至关键形态 ({gx:+.0}°, {gy:+.0}°)")
                                };
                                if ui.add(btn).on_hover_text(tip).clicked() {
                                    live_preview.auto_showcase = false;
                                    self.angle_x = gx;
                                    self.angle_y = gy;
                                    live_preview.params.angle_x = gx;
                                    live_preview.params.angle_y = gy;
                                    tools.set_angle_xy(gx, gy);
                                }
                            }
                        });
                    }
                });
            });

            // Warp Keyform Symmetry & Synthesize Corners Toolbar
            ui.add_space(6.0);
            ui.horizontal_wrapped(|ui| {
                ui.spacing_mut().item_spacing.x = 4.0;
                if ui
                    .small_button("左→右镜像")
                    .on_hover_text("对称反射：把左侧 (-X) 3×3 变形笼精修水平镜像到右侧 (+X)")
                    .clicked()
                {
                    live_preview.edit_binding().lattice.mirror_left_to_right();
                    self.show_deformer = true;
                }
                if ui
                    .small_button("右→左镜像")
                    .on_hover_text("对称反射：把右侧 (+X) 3×3 变形笼精修水平镜像到左侧 (-X)")
                    .clicked()
                {
                    live_preview.edit_binding().lattice.mirror_right_to_left();
                    self.show_deformer = true;
                }
                if ui
                    .add(theme::gold_btn("★ 四角合成", true).small())
                    .on_hover_text("根据上、下、左、右四个方向，自动补齐四个斜向的变形")
                    .clicked()
                {
                    live_preview.edit_binding().lattice.synthesize_corners();
                    self.show_deformer = true;
                }
            });

            ui.add_space(4.0);
            ui.horizontal_wrapped(|ui| {
                ui.spacing_mut().item_spacing.x = 4.0;
                ui.label(
                    RichText::new("±0.5 质检:")
                        .size(10.0)
                        .color(theme::text_muted()),
                );
                for (lbl, ax, ay) in [
                    ("左半", -15.0_f32, 0.0_f32),
                    ("右半", 15.0, 0.0),
                    ("抬头", 0.0, 15.0),
                    ("右上", 15.0, 15.0),
                ] {
                    if ui
                        .small_button(lbl)
                        .on_hover_text("检查 ±0.5 中间态是否存在折叠、翻面或露缝")
                        .clicked()
                    {
                        live_preview.auto_showcase = false;
                        self.angle_x = ax;
                        self.angle_y = ay;
                        live_preview.params.angle_x = ax;
                        live_preview.params.angle_y = ay;
                        tools.set_angle_xy(ax, ay);
                    }
                }
            });
            ui.add_space(3.0);
            ui.monospace(
                RichText::new(format!(
                    "X {:+.0}° · Y {:+.0}° · Z {:+.0}°",
                    live_preview.resolved.angle_x,
                    live_preview.resolved.angle_y,
                    live_preview.resolved.angle_z
                ))
                .size(10.5)
                .color(theme::accent_cyan()),
            );
            if ui
                .add(
                    egui::Slider::new(&mut live_preview.params.angle_z, -30.0..=30.0)
                        .text("Angle Z"),
                )
                .changed()
            {
                live_preview.auto_showcase = false;
            }
            if ui
                .add(
                    egui::Slider::new(&mut live_preview.params.mouth_open, 0.0..=1.0)
                        .text("MouthOpen"),
                )
                .changed()
            {
                live_preview.auto_showcase = false;
            }

            // Adaptive Mesh Density (Cubism Auto-Mesh Presets)
            ui.add_space(4.0);
            ui.horizontal(|ui| {
                ui.label(RichText::new("网格密度").size(11.0).color(theme::text_secondary()));
                ui.spacing_mut().item_spacing.x = 3.0;
                for d in MeshDensity::ALL {
                    let active = live_preview.scope_density() == d;
                    if ui
                        .selectable_label(active, d.label())
                        .on_hover_text("调整当前范围的布点疏密")
                        .clicked()
                    {
                        live_preview.set_mesh_density(d);
                    }
                }
            });

            ui.add_space(4.0);
            ui.label(RichText::new("表情预设（多源混合）").size(11.5).strong());
            ui.horizontal_wrapped(|ui| {
                for preset in ExpressionPreset::ALL {
                    let active = live_preview.mixer.expression == preset;
                    if ui.selectable_label(active, preset.label()).clicked() {
                        live_preview.set_expression(preset);
                    }
                }
            });

            // Spine 2-Bone IK + 9-DOF + 3x3 Warp Controls
            egui::CollapsingHeader::new("四肢动作与网格变形")
                .default_open(false)
                .show(ui, |ui| {
                    ui.horizontal_wrapped(|ui| {
                        if ui
                            .selectable_label(self.show_skeleton, "显示双臂控制点")
                            .on_hover_text("拖动画布上的金色圆环，让上臂和前臂跟随手部移动")
                            .clicked()
                        {
                            self.show_skeleton = !self.show_skeleton;
                        }
                        if ui.small_button("四肢复位").clicked() {
                            live_preview.params.arm_l_angle = 0.0;
                            live_preview.params.forearm_l_angle = 0.0;
                            live_preview.params.arm_r_angle = 0.0;
                            live_preview.params.forearm_r_angle = 0.0;
                            live_preview.params.leg_l_angle = 0.0;
                            live_preview.params.leg_r_angle = 0.0;
                            live_preview.params.calf_l_angle = 0.0;
                            live_preview.params.calf_r_angle = 0.0;
                        }
                    });
                    let mut changed = false;
                    let p = &mut live_preview.params;
                    for (value, range, label) in [
                        (&mut p.arm_l_angle, -65.0..=65.0, "左上臂"),
                        (&mut p.forearm_l_angle, -60.0..=60.0, "左前臂"),
                        (&mut p.arm_r_angle, -65.0..=65.0, "右上臂"),
                        (&mut p.forearm_r_angle, -60.0..=60.0, "右前臂"),
                        (&mut p.leg_l_angle, -40.0..=40.0, "左大腿"),
                        (&mut p.calf_l_angle, -55.0..=55.0, "左膝"),
                        (&mut p.leg_r_angle, -40.0..=40.0, "右大腿"),
                        (&mut p.calf_r_angle, -55.0..=55.0, "右膝"),
                        (&mut p.head_pos_x, -1.0..=1.0, "头部左右"),
                        (&mut p.head_pos_y, -1.0..=1.0, "头部上下"),
                        (&mut p.head_pos_z, -1.0..=1.0, "头部前后"),
                        (&mut p.perspective_boost, -1.0..=1.0, "立体透视"),
                        (&mut p.cheek_puff, 0.0..=1.0, "脸颊鼓起"),
                        (&mut p.mouth_form, -1.0..=1.0, "嘴角微笑"),
                    ] {
                        changed |= ui.add(egui::Slider::new(value, range).text(label)).changed();
                    }
                    if changed {
                        live_preview.auto_showcase = false;
                    }
                    if ui.small_button("重置 3×3 变形网格关键帧").clicked() {
                        live_preview.edit_binding().lattice = Default::default();
                    }
                });
            egui::CollapsingHeader::new("物理效果与阵风测试")
                .default_open(false)
                .show(ui, |ui| {
                    ui.horizontal(|ui| {
                        ui.checkbox(&mut live_preview.physics.config.enabled, "启用物理");
                        ui.checkbox(&mut live_preview.physics.config.head_collision, "头部防穿透");
                    });
                    ui.horizontal(|ui| {
                        if ui.small_button("≈ ← 左阵风").clicked() {
                            live_preview.trigger_physics_gust(-1.6);
                            self.show_physics = true;
                        }
                        if ui.small_button("右阵风 → ≈").clicked() {
                            live_preview.trigger_physics_gust(1.6);
                            self.show_physics = true;
                        }
                        if ui.small_button("重置物理").clicked() {
                            live_preview.physics.reset();
                        }
                    });
                    ui.add(
                        egui::Slider::new(&mut live_preview.physics.config.global_scale, 0.0..=2.0)
                            .text("物理强度"),
                    );
                    ui.add(
                        egui::Slider::new(&mut live_preview.physics.config.gravity, 0.0..=3.5)
                            .text("重力"),
                    );
                    ui.add(
                        egui::Slider::new(&mut live_preview.physics.config.wind_strength, 0.0..=1.0)
                            .text("微风"),
                    );
                    ui.monospace(
                        RichText::new(format!(
                            "链数 {} · 前发 {:+.2} · 后发 {:+.2}",
                            live_preview.last_stats.active_physics_chains,
                            live_preview.physics.front_sway_scalar(),
                            live_preview.physics.back_sway_scalar(),
                        ))
                        .size(10.0)
                        .color(theme::text_muted()),
                    );
                    for chain in &mut live_preview.physics.chains {
                        ui.add(
                            egui::Slider::new(&mut chain.bend_stiffness, 0.05..=0.95)
                                .text(&chain.label),
                        );
                    }
                    let channels = live_preview.mixer.active_channels(live_preview.gaze_active());
                    if !channels.is_empty() {
                        ui.label(
                            RichText::new(format!("活跃通道：{}", channels.join(" + ")))
                                .size(10.0)
                                .color(theme::accent_cyan()),
                        );
                    }
                });
        });
    }

    #[allow(clippy::too_many_arguments)]
    pub fn draw_embedded(
        &mut self,
        ctx: &egui::Context,
        port: u16,
        tools: &mut Tools,
        allow_experimental_moc3: bool,
        show_timeline: &mut bool,
        show_left: bool,
        show_right: bool,
        expert_mode: bool,
        jump_stage: &mut Option<crate::Stage>,
        segmentation: Option<&Arc<Segmentation>>,
        live_preview: &mut LivePreview,
        pipeline: &mut crate::pipeline_bridge::PipelineBridge,
        compile_now: &mut bool,
        compile_and_deploy: &mut bool,
    ) {
        if let Some(seg) = segmentation {
            live_preview.sync_segmentation(ctx, seg);
        }
        if let Some(state) = &self.state && state.native {
            let ids = live_preview.native_layer_ids();
            let meshes = state.document["meshes"].as_array().unwrap();
            if meshes.len() != ids.len() || meshes.iter().any(|m| !ids.contains(&m["id"].as_str().unwrap_or(""))) {
                self.state = None;
                self.undo.clear();
                self.redo.clear();
                self.dirty = false;
            }
        }
        if live_preview.has_layers() && self.state.is_none() {
            self.state = Some(State {
                native:true, source_url:String::new(), model_url:String::new(),
                version:"本地项目".into(), preview_only:false,
                document:live_preview.native_mesh_document(),
            });
            self.status = "本地图层已自动布点绑定，网格修改会保存到项目".into();
        }
        self.apply_native_document(live_preview);
        if !self.models_loaded && self.pending.is_none() {
            self.models_loaded = true;
            self.start_models(ctx, port);
        }
        let idle = self.pending.is_none();
        let panel_frame = theme::floating_island_frame()
            .outer_margin(Margin::symmetric(8, 6));

        // Left Panel: Live 2.5D Rig + One-Click Live2D Compile/QA + Deformer Hierarchy Tree
        if show_left {
            crate::panel_layout::left(ctx,"rig-left",panel_frame,|ui| {
                    egui::ScrollArea::vertical()
                        .id_salt("rig-left-scroll")
                        .show(ui, |ui| {
                            if self.state.as_ref().is_none_or(|s| s.native) {
                                if live_preview.has_layers() {
                                    let st = live_preview.last_stats;
                                    theme::elevated_card_frame(theme::status_ok_bg()).show(ui, |ui| {
                                        ui.horizontal(|ui| {
                                            theme::badge(
                                                ui,
                                                "已载入",
                                                theme::status_ok(),
                                                theme::card_tint(200),
                                            );
                                            ui.label(
                                                RichText::new("自动绑定")
                                                    .size(12.5)
                                                    .strong()
                                                    .color(theme::text_primary()),
                                            );
                                        });
                                        ui.add_space(4.0);
                                        ui.label(
                                            RichText::new(format!(
                                                "实时网格 {} 顶点 / {} 面 · 翻转 {} · 拖拽视口 9 方向试动",
                                                st.vertex_count, st.triangle_count, st.inverted_triangles
                                            ))
                                            .size(10.8)
                                            .color(theme::text_secondary()),
                                        );
                                        if let Some(seg) = segmentation {
                                            let keys = self.mouth_keys();
                                            let label = if keys > 0 {
                                                format!("查看口型 · {keys} 个关键形态")
                                            } else { "按嘴线与下巴校正口型".to_owned() };
                                            if ui.add_sized([ui.available_width(),25.0], egui::Button::new(label))
                                                .on_hover_text("仅拟合未手绘的隐藏口腔。保留已有口型、原图和动作曲线。")
                                                .clicked()
                                            {
                                                if let Err(err) = self.inspect_or_fit_mouth(live_preview,seg) {
                                                    self.set_err(err);
                                                }
                                            }
                                        }
                                        ui.add_space(6.0);
                                        if pipeline.is_building() {
                                            let frac = f32::from(pipeline.current_step)
                                                / f32::from(pipeline.total_steps.max(1));
                                            ui.add(
                                                egui::ProgressBar::new(frac)
                                                    .text(format!(
                                                        "{}/{} {}",
                                                        pipeline.current_step,
                                                        pipeline.total_steps,
                                                        pipeline.progress_label
                                                    ))
                                                    .animate(true),
                                            );
                                        } else {
                                            if ui
                                                .add(
                                                    theme::primary_btn(
                                                        "生成角色模型",
                                                        true,
                                                    )
                                                    .min_size(egui::vec2(ui.available_width(), 30.0)),
                                                )
                                                .on_hover_text(
                                                    "自动生成网格、变形器、物理、表情和动作，并检查 .moc3 与 .model3.json",
                                                )
                                                .clicked()
                                            {
                                                *compile_now = true;
                                            }
                                            ui.add_space(4.0);
                                            ui.horizontal(|ui| {
                                                let half = (ui.available_width() - 6.0) * 0.5;
                                                if ui
                                                    .add(
                                                        theme::outline_btn("编译并部署 →", true)
                                                            .min_size(egui::vec2(half, 26.0)),
                                                    )
                                                    .on_hover_text("编译完成自动注册到桌宠中心并直达部署台")
                                                    .clicked()
                                                {
                                                    *compile_and_deploy = true;
                                                }
                                                if ui
                                                    .add(
                                                        theme::outline_btn("动画曲线 →", true)
                                                            .min_size(egui::vec2(half, 26.0)),
                                                    )
                                                    .on_hover_text("使用当前角色编辑动画曲线")
                                                    .clicked()
                                                {
                                                    *jump_stage = Some(crate::Stage::Motion);
                                                }
                                            });
                                        }
                                    });

                                    // Compiled Live2D QA Gate card
                                    if let Some(rep) = &pipeline.last_build {
                                        ui.add_space(6.0);
                                        pipeline.draw_readiness(ui);
                                        for issue in rep.mesh_issues.iter().take(6) {
                                            ui.colored_label(theme::status_warn(), format!("{} · {}", issue.layer, issue.faults.join(" / ")));
                                        }
                                        if (!rep.mesh_issues.is_empty() || pipeline.is_dirty_since_build())
                                            && ui.small_button("回到图层检查").clicked() {
                                            *jump_stage=Some(crate::Stage::Create);
                                        }
                                        let gate_bg = if pipeline.delivery_ready() {
                                            theme::status_ok_bg()
                                        } else {
                                            theme::status_warn_bg()
                                        };
                                        theme::elevated_card_frame(gate_bg).show(ui, |ui| {
                                            ui.horizontal(|ui| {
                                                theme::badge(
                                                    ui,
                                                    if pipeline.delivery_ready() { "QA PASS" } else { "需复核" },
                                                    if pipeline.delivery_ready() {
                                                        theme::status_ok()
                                                    } else {
                                                        theme::status_warn()
                                                    },
                                                    theme::bg_card(),
                                                );
                                                ui.label(
                                                    RichText::new(format!(
                                                        "{} ({:.1}s)",
                                                        rep.character_name, rep.elapsed_seconds
                                                    ))
                                                    .size(11.5)
                                                    .strong(),
                                                );
                                            });
                                            ui.add_space(3.0);
                                            ui.label(
                                                RichText::new(format!(
                                                    "网格 {} 部件 · {} 顶 / {} 面 · 漏覆盖 {} px · 退化 {}",
                                                    rep.mesh_count,
                                                    rep.total_vertices,
                                                    rep.total_triangles,
                                                    rep.uncovered_pixels_total,
                                                    rep.degenerate_triangles
                                                ))
                                                .size(10.5)
                                                .color(theme::text_secondary()),
                                            );
                                            ui.label(
                                                RichText::new(format!(
                                                    "变形器 {} · 参数 {} · 表情 {} · 物理 {} · moc3 {:.1} KB",
                                                    rep.deformer_count,
                                                    rep.parameter_count,
                                                    rep.expression_count,
                                                    rep.physics_settings_count,
                                                    rep.moc3_bytes as f64 / 1024.0
                                                ))
                                                .size(10.5)
                                                .color(theme::text_secondary()),
                                            );
                                            let core_note = if rep.cubism_runtime_ready {
                                                "模型运行库验证通过"
                                            } else {
                                                "内置预览已就绪，模型运行库待验证"
                                            };
                                            ui.label(
                                                RichText::new(core_note)
                                                    .size(10.0)
                                                    .color(if rep.cubism_runtime_ready {
                                                        theme::status_ok()
                                                    } else {
                                                        theme::text_muted()
                                                    }),
                                            );
                                            if pipeline.is_dirty_since_build() {
                                                ui.label(
                                                    RichText::new("⚠ 图层有新改动，建议重新编译同步")
                                                        .size(10.0)
                                                        .color(theme::status_warn()),
                                                );
                                            }
                                        });
                                    }

                                    // Real Deformer & Part Hierarchy Tree (eliminates empty left sidebar)
                                    if let Some(seg) = segmentation {
                                        ui.add_space(6.0);
                                        theme::card_frame().show(ui, |ui| {
                                            ui.horizontal(|ui| {
                                                ui.label(
                                                    RichText::new("部件与图层")
                                                        .size(12.0)
                                                        .strong()
                                                        .color(theme::text_primary()),
                                                );
                                                ui.with_layout(
                                                    egui::Layout::right_to_left(egui::Align::Center),
                                                    |ui| {
                                                        ui.label(
                                                            RichText::new(format!("{} 层", seg.layers.len()))
                                                                .size(10.5)
                                                                .color(theme::text_muted()),
                                                        );
                                                    },
                                                );
                                            });
                                            ui.add_space(4.0);
                                            ui.add(egui::TextEdit::singleline(&mut self.part_filter)
                                                .hint_text("搜索部件或驱动组").desired_width(f32::INFINITY));
                                            let query=self.part_filter.trim().to_lowercase();
                                            let mut groups=std::collections::BTreeMap::new();
                                            let mut count=0;let mut picked=None;
                                            for (name,group,vertices,faces,visible) in live_preview.preview_parts() {
                                                let label=group.title();
                                                if !name.to_lowercase().contains(&query) && !label.contains(&query) && !crate::layer_ir::part_title(name).contains(&query) {continue;}
                                                groups.entry(label).or_insert_with(Vec::new).push((name,vertices,faces,visible));
                                                count+=1;
                                            }
                                            ui.small(format!("预览网格 · {count} 个匹配 · 顶点 / 三角形"));
                                            for (title,parts) in groups {
                                                egui::CollapsingHeader::new(format!("{title} · {}",parts.len()))
                                                    .id_salt(("preview-group",&title,query.is_empty()))
                                                    .default_open(!query.is_empty() || title=="脸部" || parts.iter().any(|p|Some(p.0)==live_preview.scope.as_deref()))
                                                    .show(ui,|ui|{
                                                        for (name,vertices,faces,visible) in parts {
                                                            ui.horizontal_wrapped(|ui|{
                                                                ui.colored_label(if visible {theme::accent_cyan()}else{theme::text_muted()},
                                                                    if visible {"●"}else{"○"});
                                                                if ui.selectable_label(live_preview.scope.as_deref()==Some(name),crate::layer_ir::part_title(name)).on_hover_text(name).clicked(){picked=Some(name.to_owned());}
                                                                ui.monospace(format!("{vertices} / {faces}"));
                                                            });
                                                        }
                                                    });
                                            }
                                            if let Some(name)=picked{live_preview.select_scope(Some(name));self.show_deformer=true;}
                                        });
                                    }
                                } else {
                                    theme::card_frame().show(ui, |ui| {
                                        ui.label(
                                            RichText::new("尚未加载本地图层或外部绑定")
                                                .size(12.5)
                                                .strong()
                                                .color(theme::text_primary()),
                                        );
                                        ui.add_space(4.0);
                                        ui.label(
                                            RichText::new("在「分层」导入立绘或 PSD 后即可绑定。也可从下方打开已有的 .model3.json")
                                                .size(11.0)
                                                .color(theme::text_muted()),
                                        );
                                        ui.add_space(6.0);
                                        if ui
                                            .add(
                                                theme::primary_btn("前往分层 →", true)
                                                    .min_size(egui::vec2(ui.available_width(), 28.0)),
                                            )
                                            .clicked()
                                        {
                                            *jump_stage = Some(crate::Stage::Create);
                                        }
                                    });
                                }
                                ui.add_space(8.0);
                            }

                            let ext_open = expert_mode
                                || self.state.is_some()
                                || !live_preview.has_layers();
                            theme::card_frame().show(ui, |ui| {
                                egui::CollapsingHeader::new(
                                    RichText::new("外部角色文件")
                                        .size(12.5)
                                        .strong(),
                                )
                                .id_salt("rig-external-source")
                                .default_open(ext_open)
                                .show(ui, |ui| {
                                    ui.horizontal(|ui| {
                                        ui.label(
                                            RichText::new("读取本机计算服务中的 .model3.json")
                                                .size(10.5)
                                                .color(theme::text_muted()),
                                        );
                                        ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                                            if ui
                                                .add_enabled(idle, egui::Button::new("刷新").small())
                                                .clicked()
                                            {
                                                self.start_models(ctx, port);
                                            }
                                        });
                                    });
                                    if !self.models.is_empty() {
                                        let mut picked: Option<ModelEntry> = None;
                                        egui::ComboBox::from_id_salt("rig-model-browser")
                                            .width(ui.available_width())
                                            .selected_text(
                                                self.models
                                                    .iter()
                                                    .find(|m| m.model3_url == self.source)
                                                    .map_or("选择已导出模型…", |m| m.name.as_str()),
                                            )
                                            .show_ui(ui, |ui| {
                                                for m in &self.models {
                                                    let date_prefix: String = m.mod_time.chars().take(10).collect();
                                                    let label = if date_prefix.len() == 10 && m.mod_time.chars().count() >= 10 {
                                                        format!("{} ({date_prefix})", m.name)
                                                    } else {
                                                        m.name.clone()
                                                    };
                                                    if ui
                                                        .selectable_label(self.source == m.model3_url, label)
                                                        .clicked()
                                                    {
                                                        picked = Some(m.clone());
                                                    }
                                                }
                                            });
                                        if let Some(m) = picked {
                                            self.source = m.model3_url.clone();
                                            if !m.model3_json.is_empty() {
                                                tools.model = m.model3_json;
                                            }
                                            if !self.dirty && idle {
                                                self.start(ctx, port, m.model3_url, None, false);
                                            }
                                        }
                                    }
                                    ui.add(
                                        egui::TextEdit::singleline(&mut self.source)
                                            .hint_text("/output/.../model3.json")
                                            .desired_width(f32::INFINITY),
                                    );
                                    ui.add_space(4.0);
                                    ui.horizontal_wrapped(|ui| {
                                        let can_load = idle && !self.dirty && self.source.starts_with("/output/");
                                        if ui
                                            .add_enabled(can_load, theme::primary_btn("读取绑定", can_load))
                                            .on_disabled_hover_text(if self.dirty {
                                                "请先保存或放弃当前修改"
                                            } else {
                                                "请输入以 /output/ 开头的模型路径"
                                            })
                                            .clicked()
                                        {
                                            self.start(ctx, port, self.source.trim().into(), None, false);
                                        }
                                        let mut pending_start: Option<(String, Option<Value>, bool)> = None;
                                        if let Some(state) = &self.state && !state.native {
                                            if self.dirty {
                                                if ui
                                                    .add_enabled(idle, theme::outline_btn("保存版本", idle))
                                                    .clicked()
                                                {
                                                    pending_start = Some((
                                                        state.source_url.clone(),
                                                        Some(state.document.clone()),
                                                        false,
                                                    ));
                                                }
                                                if ui
                                                    .add_enabled(idle, egui::Button::new("放弃"))
                                                    .clicked()
                                                {
                                                    pending_start = Some((state.source_url.clone(), None, false));
                                                }
                                            } else if allow_experimental_moc3
                                                && ui
                                                    .add_enabled(idle && state.preview_only, egui::Button::new("实验性重编译 .moc3"))
                                                    .on_disabled_hover_text("保存手工修改版本后可重编译 .moc3")
                                                    .clicked()
                                            {
                                                pending_start = Some((state.source_url.clone(), None, true));
                                            }
                                        }
                                        if let Some((url, doc, recompile)) = pending_start {
                                            self.start(ctx, port, url, doc, recompile);
                                        }
                                    });
                                    if !allow_experimental_moc3 {
                                        ui.add_space(3.0);
                                        ui.label(
                                            RichText::new("默认导出 PSD 和绑定清单 rig_manifest.json。实验性 .moc3 编译选项位于「设置」的合规页面")
                                                .size(10.5)
                                                .color(theme::text_muted()),
                                        );
                                    }
                                });
                            });

                            if let Some(state) = &self.state {
                                ui.add_space(8.0);
                                let meshes = state.document["meshes"].as_array().map(Vec::as_slice).unwrap_or_default();
                                ui.horizontal(|ui| {
                                    ui.label(RichText::new("网格列表").size(13.0).strong());
                                    theme::badge(
                                        ui,
                                        &format!("{}", meshes.len()),
                                        theme::accent_lavender(),
                                        theme::accent_lavender_bg(),
                                    );
                                    if self.dirty {
                                        theme::badge(
                                            ui,
                                            "未保存",
                                            theme::status_warn(),
                                            theme::status_warn_bg(),
                                        );
                                    }
                                });
                                ui.add(
                                    egui::TextEdit::singleline(&mut self.mesh_search)
                                        .hint_text("搜索图层、绑定或网格 ID…")
                                        .desired_width(f32::INFINITY),
                                );
                                let query = self.mesh_search.trim().to_lowercase();
                                egui::ScrollArea::vertical()
                                    .id_salt("rig-mesh-list")
                                    .max_height(280.0)
                                    .show(ui, |ui| {
                                        for (i, mesh) in meshes.iter().enumerate() {
                                            let mesh_id = id(mesh);
                                            let name = mesh["name"].as_str().filter(|n| !n.is_empty()).unwrap_or(&mesh_id);
                                            let role = mesh["binding"].as_str().unwrap_or("");
                                            if !query.is_empty() && ![name, &mesh_id, role, role_label(role)]
                                                .iter().any(|v| v.to_lowercase().contains(&query)) {
                                                continue;
                                            }
                                            let v_cnt = mesh["vertices"].as_array().map_or(0, |v| v.len() / 2);
                                            let k_cnt = mesh["keyforms"]["vertices"]
                                                .as_array()
                                                .map_or(0, Vec::len);
                                            let selected = self.mesh == i;
                                            ui.horizontal(|ui| {
                                                if ui
                                                    .selectable_label(selected, name)
                                                    .on_hover_text(format!("{}\n{}", role_label(role), mesh_id))
                                                    .clicked()
                                                {
                                                    self.mesh = i;
                                                    self.shape = 0;
                                                    self.vertex = 0;
                                                    self.drag = None;
                                                }
                                                ui.with_layout(
                                                    egui::Layout::right_to_left(egui::Align::Center),
                                                    |ui| {
                                                        let meta = if k_cnt > 0 {
                                                            format!("{v_cnt}点·{k_cnt}形")
                                                        } else {
                                                            format!("{v_cnt}点")
                                                        };
                                                        ui.label(
                                                            RichText::new(meta)
                                                                .size(10.5)
                                                                .color(theme::text_muted()),
                                                        );
                                                    },
                                                );
                                            });
                                        }
                                    });
                            }
                        });
                });
        }

        // Right Panel: 9-Dir Pad + Vertex / Keyform / Deformer Inspector + Collapsible Cubism Preview
        if show_right {
            crate::panel_layout::right(ctx,"rig-right",panel_frame,|ui| {
                    egui::ScrollArea::vertical().show(ui, |ui| {
                        ui.horizontal(|ui| {
                            ui.label(RichText::new("绑定助手").size(13.5).strong());
                            ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                                if self.dirty {
                                    theme::badge(
                                        ui,
                                        "未保存修改",
                                        theme::status_warn(),
                                        theme::status_warn_bg(),
                                    );
                                } else if live_preview.has_layers() && self.state.is_none() {
                                    theme::badge(
                                        ui,
                                        "实时",
                                        theme::status_ok(),
                                        theme::status_ok_bg(),
                                    );
                                }
                            });
                        });
                        ui.add_space(4.0);
                        if self.state.is_some() {
                            if idle {
                                if let Some(change) = self.edit_inspector(ui) {
                                    self.apply_change(change);
                                }
                            } else {
                                ui.horizontal(|ui| {
                                    ui.spinner();
                                    ui.label("正在与本机绑定服务通信…");
                                });
                            }
                            ui.add_space(8.0);
                        }
                        if live_preview.has_layers() && self.state.is_none(){
                            theme::card_frame().show(ui,|ui|{
                                ui.strong("想调整哪里？");
                                let current=live_preview.scope.clone();
                                let mut target=current.clone();
                                egui::ComboBox::from_id_salt("binding_target").width(ui.available_width())
                                    .selected_text(current.as_deref().unwrap_or("全身"))
                                    .show_ui(ui,|ui|{
                                        ui.selectable_value(&mut target,None,"全身");
                                        for (name,_,_,_,_) in live_preview.preview_parts(){
                                            ui.selectable_value(&mut target,Some(name.to_string()),name);
                                        }
                                    });
                                if target!=current{live_preview.select_scope(target);self.show_deformer=true;}
                                ui.small("先自动绑定整个人物，也可以单独调整部件。");
                                if ui.add_enabled(!pipeline.is_building(),theme::primary_button("确认并自动绑定全身")).clicked(){*compile_now=true;}
                                ui.horizontal_wrapped(|ui|{
                                    if ui.checkbox(&mut self.show_deformer,"拖动调整").clicked(){live_preview.vertex_tool=false;}
                                    if ui.add_enabled(live_preview.scope.is_some(),egui::Button::new("拉动网点").selected(live_preview.vertex_tool)).on_hover_text("先选部件，再拖动实心网点。位移按九点变形器平滑分配到当前关键形").clicked(){
                                        live_preview.vertex_tool=!live_preview.vertex_tool;
                                        if live_preview.vertex_tool{self.show_mesh=true;self.show_deformer=false;live_preview.auto_showcase=false;}
                                    }
                                    if ui.button("还原调整").clicked(){
                                        *live_preview.edit_binding()=Default::default();
                                        if live_preview.scope.is_none(){live_preview.mesh_density=Default::default();}
                                        live_preview.invalidate();
                                    }
                                });
                                let mut a=live_preview.active_binding().clone();
                                let mut change=ui.add(egui::Slider::new(&mut a.turn,-45.0..=45.0).text("旋转")).changed();
                                change|=ui.add(egui::Slider::new(&mut a.bend,-0.35..=0.35).text("弯曲")).changed();
                                change|=ui.add(egui::Slider::new(&mut a.pin,0.0..=1.0).text("固定上端")).changed();
                                if change{*live_preview.edit_binding()=a;}
                                ui.small("手动调整会保存在本地项目中，预览和桌宠同步显示。");
                            });
                            ui.add_space(6.);
                        }
                        self.draw_9dir_pad(ui, tools, live_preview);
                        ui.add_space(8.0);
                        theme::card_frame().show(ui, |ui| {
                            ui.horizontal(|ui| {
                                ui.label(RichText::new("网格质量检测").size(12.5).strong());
                                ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                                    if ui
                                        .add_enabled(
                                            idle && self.state.is_some(),
                                            egui::Button::new("扫描").small(),
                                        )
                                        .on_hover_text("检查外部模型空网格、缺失顶点与翻转/退化三角形")
                                        .clicked()
                                        && let Some(state) = &self.state
                                    {
                                        self.check_report =
                                            Some(crate::checks::inspect_rig(&state.document).summary());
                                    }
                                });
                            });
                            if let Some(report) = &self.check_report {
                                let color = if report.contains("异常") || report.contains("缺少") {
                                    theme::status_warn()
                                } else {
                                    theme::text_muted()
                                };
                                ui.label(RichText::new(report).size(10.5).color(color));
                            } else if live_preview.has_layers() && self.state.is_none() {
                                let st = live_preview.last_stats;
                                ui.label(
                                    RichText::new(format!(
                                        "网格检查  {} 顶点 · {} 三角形 · 翻转 {} · {:.1} 毫秒/帧",
                                        st.vertex_count,
                                        st.triangle_count,
                                        st.inverted_triangles,
                                        st.frame_ms
                                    ))
                                    .size(10.5)
                                    .color(if st.inverted_triangles == 0 {
                                        theme::status_ok()
                                    } else {
                                        theme::status_warn()
                                    }),
                                );
                            } else {
                                ui.label(
                                    RichText::new("读取外部绑定后可扫描网格与关键形状")
                                        .size(10.5)
                                        .color(theme::text_muted()),
                                );
                            }
                        });
                        ui.add_space(8.0);
                        theme::card_frame().show(ui, |ui| {
                            egui::CollapsingHeader::new(
                                RichText::new("预览外部角色")
                                    .size(12.0)
                                    .strong(),
                            )
                            .id_salt("rig-cubism-preview")
                            .default_open(expert_mode || !tools.model.trim().is_empty())
                            .show(ui, |ui| {
                                if let Some(state) = &self.state {
                                    ui.add_space(2.0);
                                    ui.label(
                                        RichText::new(format!(
                                            "版本：{} · {}",
                                            state.version, state.model_url
                                        ))
                                        .size(10.5)
                                        .color(theme::text_muted()),
                                    );
                                }
                                ui.add_space(4.0);
                                tools.model_controls(ui);
                            });
                        });
                    });
                });
        }

        // Center Panel: Spatial Atelier 2.5D Cyclorama Stage & Interactive Mesh/Deformer/IK Viewport
        egui::CentralPanel::default()
            .frame(egui::Frame::new().fill(theme::bg_canvas()).inner_margin(Margin::symmetric(8, 6)))
            .show(ctx, |ui| {
                if !idle || !self.status.is_empty() {
                    ui.horizontal(|ui| {
                        if !idle {
                            ui.spinner();
                        }
                        let color = if self.status_is_error {
                            theme::status_warn()
                        } else {
                            theme::text_secondary()
                        };
                        let label_text = if self.status_is_error
                            && self.status.to_ascii_lowercase().contains("connection refused")
                        {
                            "本机核心计算服务未启动（已自动启用纯本地 实时绑定与 9 方向引擎）".to_owned()
                        } else {
                            self.status.clone()
                        };
                        ui.add(
                            egui::Label::new(RichText::new(label_text).size(11.0).color(color))
                                .truncate(),
                        );
                    });
                }

                // Floating Glass Pill Toolbar (Cubism + Spine Overlay & Viewport Switcher)
                theme::floating_pill_frame().show(ui, |ui| {
                    ui.horizontal_wrapped(|ui| {
                        ui.spacing_mut().item_spacing.x = 5.0;
                        ui.add(
                            egui::Slider::new(&mut self.zoom, 0.18..=12.0)
                                .logarithmic(true)
                                .custom_formatter(|z, _| format!("{:.0}%", z * 100.0)),
                        );
                        if ui.small_button("适应").on_hover_text("滚轮缩放，中键平移，左键转头，Ctrl+0 复位").clicked() {
                            self.reset_zoom();
                        }
                        ui.separator();
                        if self.state.as_ref().is_some_and(|s| s.native) {
                            ui.selectable_value(&mut self.edit_native_mesh, false, "动作预览");
                            ui.selectable_value(&mut self.edit_native_mesh, true, "编辑网格");
                            ui.separator();
                        }
                        if ui
                            .selectable_label(self.show_mesh, "网格线")
                            .on_hover_text("显示三角网格，翻转的三角形标为红色")
                            .clicked()
                        {
                            self.show_mesh = !self.show_mesh;
                            if self.show_mesh&&!crate::atelier::reduce_motion(ctx){live_preview.mesh_started=Some(ctx.input(|i|i.time));}
                        }
                        if ui
                            .selectable_label(self.show_deformer, "变形笼")
                            .on_hover_text("拖动 3×3 控制点，分别微调九个方向的变形")
                            .clicked()
                        {
                            self.show_deformer = !self.show_deformer;
                        }
                        if ui
                            .selectable_label(self.show_skeleton, "骨骼")
                            .on_hover_text("显示骨骼与双臂控制点，拖动圆环调整手臂姿势")
                            .clicked()
                        {
                            self.show_skeleton = !self.show_skeleton;
                        }
                        if ui
                            .selectable_label(self.show_physics, "物理链")
                            .on_hover_text("显示发丝、裙摆的物理链和头部碰撞范围")
                            .clicked()
                        {
                            self.show_physics = !self.show_physics;
                        }
                        if ui
                            .selectable_label(self.show_depth, "深度图")
                            .on_hover_text("用颜色区分图层的前后深度")
                            .clicked()
                        {
                            self.show_depth = !self.show_depth;
                        }
                        if ui
                            .selectable_label(self.show_onion_skin, "洋葱皮")
                            .on_hover_text("叠加半透明的正脸轮廓，方便比较转头前后的变化")
                            .clicked()
                        {
                            self.show_onion_skin = !self.show_onion_skin;
                        }
                        if ui
                            .small_button("≈ 阵风")
                            .on_hover_text("模拟一阵侧风，观察头发和衣服的摆动")
                            .clicked()
                        {
                            live_preview.trigger_physics_gust(1.5);
                            self.show_physics = true;
                        }
                        ui.separator();
                        if ui
                            .selectable_label(*show_timeline, "时间轴")
                            .on_hover_text("展开/收起底部动画时间轴抽屉进行绑定联动调试")
                            .clicked()
                        {
                            *show_timeline = !*show_timeline;
                        }
                    });
                });
                ui.add_space(6.0);

                let mut canvas_change = None;
                if let Some(state) = &self.state
                    && (!state.native || self.edit_native_mesh)
                    && let Some(meshes) = state.document["meshes"]
                        .as_array()
                        .filter(|items| !items.is_empty())
                {
                    let mesh_idx = self.mesh.min(meshes.len() - 1);
                    let mesh = &meshes[mesh_idx];
                    let vertices = if self.shape == 0 {
                        &mesh["vertices"]
                    } else {
                        mesh["keyforms"]["vertices"]
                            .get(self.shape - 1)
                            .unwrap_or(&mesh["vertices"])
                    };
                    if let Some(verts) = vertices.as_array().filter(|items| items.len() >= 2) {
                        let canvas = &state.document["canvas"];
                        canvas_change = mesh_canvas(
                            ui,
                            canvas,
                            mesh,
                            verts,
                            self.zoom,
                            &mut self.vertex,
                            &mut self.drag,
                            live_preview.native_mesh_texture(mesh["id"].as_str().unwrap_or("")),
                        );
                    }
                } else if live_preview.has_layers() {
                    live_preview.tick(ctx, false);
                    let avail = ui.available_size();
                    let (rect, response) = ui.allocate_exact_size(avail, egui::Sense::click_and_drag());
                    crate::atelier::navigate(ctx,&response,&mut self.pan,&mut self.zoom,false);
                    let dragging_deformer = live_preview.is_dragging_deformer();
                    if response.hovered()
                        && !response.dragged()
                        && !dragging_deformer
                        && let Some(pointer) = response.hover_pos()
                    {
                        let x = ((pointer.x - rect.left()) / rect.width().max(1.0)) * 2.0 - 1.0;
                        let y = 1.0 - ((pointer.y - rect.top()) / rect.height().max(1.0)) * 2.0;
                        live_preview.set_gaze_target(x, y);
                    } else if !response.hovered() || response.dragged() {
                        live_preview.clear_gaze_target();
                    }
                    let painter = ui.painter_at(rect);
                    theme::draw_atelier_stage_bg(&painter, rect, true);
                    let overlay_opts = OverlayOptions {
                        show_mesh: self.show_mesh,
                        show_deformer: self.show_deformer,
                        show_skeleton_weights: self.show_skeleton,
                        show_physics: self.show_physics,
                        show_depth: self.show_depth,
                        show_onion_skin: self.show_onion_skin,
                    };
                    live_preview.paint_with_overlays(
                        &painter,
                        rect.translate(self.pan),
                        self.zoom,
                        overlay_opts,
                        Some(&response),
                    );
                    if let Some((part,total))=live_preview.folded.iter().max_by_key(|(_,n)|*n).cloned(){
                        let badge=egui::Rect::from_min_size(rect.left_top()+egui::vec2(8.,8.),egui::vec2(244.,28.));
                        if ui.put(badge,egui::Button::new(format!("定位翻面   {part} · {total} 面"))).clicked(){
                            live_preview.auto_showcase=false;
                            live_preview.select_scope(Some(part));self.show_mesh=true;self.show_deformer=true;
                        }
                    }
                    if response.dragged_by(egui::PointerButton::Primary) && !live_preview.is_dragging_deformer() {
                        let delta = response.drag_delta();
                        live_preview.auto_showcase = false;
                        live_preview.params.angle_x = (live_preview.params.angle_x + delta.x * 0.25).clamp(-30.0, 30.0);
                        live_preview.params.angle_y = (live_preview.params.angle_y - delta.y * 0.25).clamp(-30.0, 30.0);
                        self.angle_x = live_preview.params.angle_x;
                        self.angle_y = live_preview.params.angle_y;
                    }
                    let st = live_preview.last_stats;
                    let hud = format!(
                        "({:+.0}°,{:+.0}°,{:+.0}°) · {}点/{}面 · 翻转 {} · 发丝 {:+.2} · {:.1}ms",
                        live_preview.resolved.angle_x,
                        live_preview.resolved.angle_y,
                        live_preview.resolved.angle_z,
                        st.vertex_count,
                        st.triangle_count,
                        st.inverted_triangles,
                        live_preview.physics.front_sway_scalar(),
                        st.frame_ms,
                    );
                    let hud_rect = egui::Rect::from_min_size(
                        egui::pos2(rect.left() + 10.0, rect.bottom() - 28.0),
                        egui::vec2((rect.width() - 20.0).min(470.0), 22.0),
                    );
                    painter.rect(
                        hud_rect,
                        CornerRadius::same(11),
                        theme::glass_fill(),
                        Stroke::new(1.0_f32, theme::border_subtle()),
                        egui::StrokeKind::Inside,
                    );
                    painter.text(
                        egui::pos2(hud_rect.left() + 10.0, hud_rect.center().y),
                        egui::Align2::LEFT_CENTER,
                        hud,
                        egui::FontId::monospace(10.5),
                        if st.inverted_triangles > 0 {
                            theme::status_err()
                        } else {
                            theme::accent_cyan()
                        },
                    );
                } else {
                    ui.add_space((ui.available_height() * 0.30).max(20.0));
                    ui.vertical_centered(|ui| {
                        theme::elevated_card_frame(theme::bg_card()).show(ui, |ui| {
                            ui.set_max_width(420.0);
                            ui.vertical_centered(|ui| {
                                ui.label(RichText::new("网格绑定工作室").size(18.0).strong());
                                ui.add_space(6.0);
                                ui.label(
                                    RichText::new(
                                        "从左侧选择已导出的模型，即可移动网格顶点、编辑关键形状、调整变形器层级或重新编译 .moc3",
                                    )
                                    .size(12.0)
                                    .color(theme::text_muted()),
                                );
                                if let Some(first) = self.models.first().cloned() {
                                    ui.add_space(12.0);
                                    if ui
                                        .add_enabled(
                                            idle,
                                            theme::primary_button(&format!(
                                                "立即打开 {}",
                                                first.name
                                            )),
                                        )
                                        .clicked()
                                    {
                                        self.source = first.model3_url.clone();
                                        if !first.model3_json.is_empty() {
                                            tools.model = first.model3_json;
                                        }
                                        self.start(ctx, port, first.model3_url, None, false);
                                    }
                                }
                            });
                        });
                    });
                }
                if let Some(change) = canvas_change {
                    self.apply_change(change);
                }
            });
        self.apply_native_document(live_preview);
    }

    fn mouth_keys(&self) -> usize {
        self.state.as_ref().filter(|s| s.native)
            .and_then(|s| s.document["meshes"].as_array())
            .and_then(|list| list.iter().find(|m| m["name"]=="mouth_cavity"))
            .and_then(|m| m["keyforms"]["vertices"].as_array()).map_or(0,Vec::len)
    }

    fn inspect_or_fit_mouth(&mut self, preview:&LivePreview, seg:&Segmentation) -> Result<(),String> {
        let list = self.state.as_ref().filter(|s| s.native)
            .and_then(|s| s.document["meshes"].as_array()).ok_or("请先载入本地绑定")?;
        let existing = self.mouth_keys();
        if existing > 0 {
            self.mesh = list.iter().position(|m| m["name"]=="mouth_cavity").ok_or("未找到口腔网格")?;
            self.shape = 1;
            self.set_ok(format!("选中已有口型，共 {existing} 个关键形态"));
        } else {
            let (id,forms) = preview.fitted_mouth(seg)?;
            let idx = list.iter().position(|m| m["id"]==id).ok_or("口腔网格和原图层不匹配")?;
            if !list[idx]["keyforms"].is_null() { return Err("保留已有的口型关键形态".into()); }
            self.mesh = idx;
            self.apply_change(Change::KeyShape(forms,4));
            self.set_ok("已按嘴线和下巴范围生成 8 个口型关键形态，可撤销并随工程保存");
        }
        self.mesh_search.clear();
        self.vertex=0;
        self.edit_native_mesh=true;
        Ok(())
    }

    fn apply_native_document(&mut self, preview: &mut LivePreview) {
        let Some(state) = &self.state else { return; };
        if !state.native { return; }
        if preview.native_document_is(&state.document) { return; }
        if let Err(error) = preview.install_native_mesh_document(state.document.clone()) {
            // A rejected drag cannot replace a previously usable mesh.
            self.undo();
            self.set_err(error);
        }
    }

    fn edit_inspector(&mut self, ui: &mut egui::Ui) -> Option<Change> {
        let state = self.state.as_ref()?;
        let mut change = None;
        let mut pending_err: Option<String> = None;

        if let Some(meshes) = state.document["meshes"]
            .as_array()
            .filter(|items| !items.is_empty())
        {
            self.mesh = self.mesh.min(meshes.len() - 1);
            let mesh = &meshes[self.mesh];
            let shapes = mesh["keyforms"]["vertices"].as_array().map_or(0, Vec::len);

            theme::card_frame().show(ui, |ui| {
                ui.label(RichText::new("当前网格与顶点").size(12.5).strong());
                ui.add_space(4.0);
                if state.native {
                    ui.label(RichText::new(mesh["name"].as_str().unwrap_or("未命名图层")).strong())
                        .on_hover_text(id(mesh));
                    let current = mesh.get("binding").and_then(|value|
                        serde_json::from_value::<PartGroup>(value.clone()).ok());
                    let mut selected = current;
                    egui::ComboBox::from_id_salt("native-layer-binding")
                        .selected_text(role_label(mesh["binding"].as_str().unwrap_or("")))
                        .width(ui.available_width())
                        .show_ui(ui, |ui| {
                            ui.selectable_value(&mut selected, None, "自动识别绑定");
                            for &(group, label) in NATIVE_ROLES {
                                ui.selectable_value(&mut selected, Some(group), label);
                            }
                        }).response.on_hover_text("选择控制当前网格的部件，左右以角色自身为准。可撤销并随工程保存。");
                    if selected != current { change = Some(Change::Binding(selected)); }
                } else {
                    ui.monospace(id(mesh));
                }
                if select(
                    ui,
                    "形状",
                    &mut self.shape,
                    std::iter::once("基础网格".to_owned())
                        .chain((1..=shapes).map(|i| format!("关键形状 {i}"))),
                ) {
                    self.vertex = 0;
                }
                let vertices = if self.shape == 0 {
                    &mesh["vertices"]
                } else {
                    mesh["keyforms"]["vertices"]
                        .get(self.shape - 1)
                        .unwrap_or(&mesh["vertices"])
                };
                if let Some(vertices) = vertices.as_array().filter(|items| items.len() >= 2) {
                    let vertex_count = vertices.len() / 2;
                    self.vertex = self.vertex.min(vertex_count - 1);
                    let mut x = vertices[self.vertex * 2].as_f64().unwrap_or(0.0);
                    let mut y = vertices[self.vertex * 2 + 1].as_f64().unwrap_or(0.0);
                    ui.add(
                        egui::DragValue::new(&mut self.vertex)
                            .range(0..=vertices.len() / 2 - 1)
                            .prefix("顶点序号 "),
                    );
                    let vertex = self.vertex;
                    x = vertices[vertex * 2].as_f64().unwrap_or(x);
                    y = vertices[vertex * 2 + 1].as_f64().unwrap_or(y);
                    ui.horizontal(|ui| {
                        let a = ui.add(egui::DragValue::new(&mut x).speed(0.5).prefix("X "));
                        let b = ui.add(egui::DragValue::new(&mut y).speed(0.5).prefix("Y "));
                        if (a.changed() || b.changed()) && x.is_finite() && y.is_finite() {
                            change = Some(Change::Vertex(vertex, x, y));
                        }
                    });
                    ui.horizontal(|ui| {
                        if ui
                            .add_enabled(
                                vertex_count < 32767,
                                egui::Button::new("细分选中顶点").small(),
                            )
                            .on_hover_text("在相邻三角形中心添加顶点，同步更新贴图坐标、关键形状与权重")
                            .clicked()
                        {
                            match crate::rig_tools::refine(mesh, vertex) {
                                Ok(updated) => {
                                    let mut document = state.document.clone();
                                    document["meshes"][self.mesh] = updated;
                                    change = Some(Change::Document(document, Some(vertex_count)));
                                }
                                Err(error) => pending_err = Some(error),
                            }
                        }
                        if ui
                            .add_enabled(
                                vertex_count > 3,
                                egui::Button::new("删除内部顶点").small(),
                            )
                            .on_hover_text("仅删除被单环三角形包围的内部顶点；轮廓/接缝顶点会被拒绝")
                            .clicked()
                        {
                            match crate::rig_tools::remove_interior(mesh, vertex) {
                                Ok(updated) => {
                                    let mut document = state.document.clone();
                                    document["meshes"][self.mesh] = updated;
                                    change = Some(Change::Document(document, None));
                                }
                                Err(error) => pending_err = Some(error),
                            }
                        }
                    });
                }
            });
            ui.add_space(6.0);
        }

        if let Some(parameters) = state.document["parameters"]
            .as_array()
            .filter(|items| !items.is_empty())
            && let Some(mesh) = state.document["meshes"]
                .as_array()
                .and_then(|items| items.get(self.mesh))
        {
            theme::card_frame().show(ui, |ui| {
                ui.label(RichText::new("单轴关键形状").size(12.5).strong());
                ui.add_space(4.0);
                if select(ui, "参数", &mut self.parameter, parameters.iter().map(id)) {
                    self.key_value = parameters[self.parameter]["default"]
                        .as_f64()
                        .unwrap_or(0.0);
                }
                let parameter = &parameters[self.parameter];
                let min = parameter["min"].as_f64().unwrap_or(0.0);
                let max = parameter["max"].as_f64().unwrap_or(min);
                if min <= max {
                    ui.add(
                        egui::DragValue::new(&mut self.key_value)
                            .range(min..=max)
                            .speed(0.5)
                            .prefix("键值 "),
                    );
                    if ui
                        .add(
                            theme::accent_outline_button("添加/更新关键形状")
                                .min_size(egui::vec2(ui.available_width(), 28.0)),
                        )
                        .clicked()
                    {
                        match key_shape(mesh, parameter, self.shape, self.key_value) {
                            Ok((shape, index)) => change = Some(Change::KeyShape(shape, index)),
                            Err(error) => pending_err = Some(error.to_string()),
                        }
                    }
                }
            });
            ui.add_space(6.0);
        }

        if let Some(deformers) = state.document["deformers"]
            .as_array()
            .filter(|items| !items.is_empty())
        {
            theme::card_frame().show(ui, |ui| {
                ui.label(RichText::new("变形器层级").size(12.5).strong());
                ui.add_space(4.0);
                select(ui, "变形器", &mut self.deformer, deformers.iter().map(id));
                let current = id(&deformers[self.deformer]);
                let old = deformers[self.deformer]["parent"].as_str().unwrap_or("");
                let mut chosen = old.to_owned();
                egui::ComboBox::from_label("父级")
                    .selected_text(if old.is_empty() { "根节点" } else { old })
                    .show_ui(ui, |ui| {
                        ui.selectable_value(&mut chosen, String::new(), "根节点");
                        for parent in deformers.iter().map(id).filter(|parent| parent != &current) {
                            if valid_parent(deformers, &current, &parent) {
                                ui.selectable_value(&mut chosen, parent.clone(), parent);
                            }
                        }
                    });
                if chosen != old {
                    change = Some(Change::Parent(chosen));
                }
            });
        }
        if let Some(error) = pending_err {
            self.set_err(error);
        }
        change
    }

    fn apply_change(&mut self, change: Change) {
        let Some(state) = &mut self.state else {
            return;
        };
        if self.undo.len() >= 16 {
            self.undo.remove(0);
        }
        self.undo.push(state.document.clone());
        self.redo.clear();
        match change {
            Change::Binding(binding) => {
                if let Some(mesh) = state.document["meshes"][self.mesh].as_object_mut() {
                    if let Some(role) = binding {
                        mesh.insert("binding".into(), serde_json::json!(role));
                    } else {
                        mesh.remove("binding");
                    }
                }
            }
            Change::KeyShape(keyforms, selected) => {
                state.document["meshes"][self.mesh]["keyforms"] = keyforms;
                self.shape = selected + 1;
            }
            Change::Parent(parent) => {
                state.document["deformers"][self.deformer]["parent"] = parent.into();
            }
            Change::Vertex(index, x, y) => {
                let mesh = &mut state.document["meshes"][self.mesh];
                let vertices = if self.shape == 0 {
                    &mut mesh["vertices"]
                } else {
                    &mut mesh["keyforms"]["vertices"][self.shape - 1]
                };
                if index * 2 + 1 < vertices.as_array().map_or(0, Vec::len) {
                    vertices[index * 2] = x.into();
                    vertices[index * 2 + 1] = y.into();
                }
            }
            Change::Document(document, vertex) => {
                state.document = document;
                self.shape = 0;
                self.vertex = vertex.unwrap_or(0);
                self.set_ok("已更新网格拓扑（可撤销/重做；保存版本后生效）");
            }
        }
        self.dirty = true;
    }

    fn start(
        &mut self,
        ctx: &egui::Context,
        port: u16,
        source: String,
        document: Option<Value>,
        build: bool,
    ) {
        let (send, receive) = mpsc::channel();
        self.pending = Some(receive);
        let ctx = ctx.clone();
        std::thread::spawn(move || {
            let _ = send
                .send(request(port, &source, document, build).map_err(|error| error.to_string()));
            ctx.request_repaint();
        });
    }

    fn start_models(&mut self, ctx: &egui::Context, port: u16) {
        let (send, receive) = mpsc::channel();
        self.pending = Some(receive);
        let ctx = ctx.clone();
        std::thread::spawn(move || {
            let _ = send.send(fetch_models(port).map_err(|error| error.to_string()));
            ctx.request_repaint();
        });
    }
}

enum Change {
    Binding(Option<PartGroup>),
    KeyShape(Value, usize),
    Vertex(usize, f64, f64),
    Parent(String),
    Document(Value, Option<usize>),
}

const NATIVE_ROLES: &[(PartGroup, &str)] = {
    use PartGroup::*;
    &[
        (HeadBase,"头部"), (HairFront,"前发"), (HairBack,"后发"),
        (HairSideL,"左侧发"), (HairSideR,"右侧发"), (EarL,"左耳"), (EarR,"右耳"),
        (BrowL,"左眉"), (BrowR,"右眉"), (EyeWhiteL,"左眼白"), (EyeWhiteR,"右眼白"),
        (IrisL,"左虹膜"), (IrisR,"右虹膜"), (EyelidL,"左眼睑"), (EyelidR,"右眼睑"),
        (TearL,"左泪滴"), (TearR,"右泪滴"), (Nose,"鼻部"), (Cheek,"脸颊"),
        (Mouth,"嘴唇"), (MouthCavity,"口腔"), (Neck,"颈部"), (Collar,"衣领"),
        (Torso,"躯干"), (ArmUpperL,"左上臂"), (ArmUpperR,"右上臂"),
        (ArmLowerL,"左前臂"), (ArmLowerR,"右前臂"), (HandL,"左手"), (HandR,"右手"),
        (Legs,"双腿"), (LegUpperL,"左大腿"), (LegUpperR,"右大腿"),
        (LegLowerL,"左小腿"), (LegLowerR,"右小腿"), (FootL,"左脚"), (FootR,"右脚"),
        (SkirtCloth,"裙摆"), (Tail,"尾巴"), (Accessory,"配饰"),
    ]
};

fn role_label(value: &str) -> &'static str {
    let group = serde_json::from_value::<PartGroup>(Value::String(value.to_owned())).ok();
    NATIVE_ROLES.iter().find(|(id, _)| Some(*id) == group)
        .map_or("自动识别绑定", |(_, label)| *label)
}

fn id(item: &Value) -> String {
    item["id"].as_str().unwrap_or("").to_owned()
}

fn select(
    ui: &mut egui::Ui,
    label: &str,
    index: &mut usize,
    values: impl Iterator<Item = String>,
) -> bool {
    let values: Vec<_> = values.collect();
    if values.is_empty() {
        return false;
    }
    *index = (*index).min(values.len() - 1);
    let before = *index;
    egui::ComboBox::from_label(label)
        .selected_text(&values[before])
        .show_ui(ui, |ui| {
            for (i, value) in values.iter().enumerate() {
                ui.selectable_value(index, i, value);
            }
        });
    *index != before
}

fn mesh_canvas(
    ui: &mut egui::Ui,
    canvas: &Value,
    mesh: &Value,
    vertices: &[Value],
    zoom: f32,
    selected: &mut usize,
    drag: &mut Option<(usize, egui::Pos2)>,
    texture: Option<(egui::TextureId,Vec<[f32;2]>)>,
) -> Option<Change> {
    let size = egui::vec2(
        canvas["width"].as_f64()? as f32,
        canvas["height"].as_f64()? as f32,
    );
    if !size.is_finite() || size.x <= 0.0 || size.y <= 0.0 {
        return None;
    }
    let avail = ui.available_size();
    let fit = (avail.x / size.x).min(avail.y / size.y).max(0.05);
    let scale = fit * zoom;
    let draw_size = size * scale;
    let area = avail.max(draw_size);
    let mut result = None;

    egui::ScrollArea::both()
        .auto_shrink([false; 2])
        .show(ui, |ui| {
            let (outer, _) = ui.allocate_exact_size(area, egui::Sense::hover());
            let rect = egui::Rect::from_center_size(outer.center(), draw_size);
            let response =
                ui.interact(rect, ui.id().with("rig-mesh-canvas"), egui::Sense::click_and_drag());
            let painter = ui.painter_at(rect);

            // Subtle dark viewport & alignment cross grid
            painter.rect_filled(rect, CornerRadius::same(6), theme::viewport_bg());
            painter.rect_stroke(
                rect,
                CornerRadius::same(6),
                Stroke::new(1.0_f32, theme::border_subtle()),
                egui::StrokeKind::Inside,
            );
            let mid_x = rect.center().x;
            let mid_y = rect.center().y;
            let grid_stroke = Stroke::new(1.0_f32, theme::grid_line());
            painter.line_segment([egui::pos2(mid_x, rect.top()), egui::pos2(mid_x, rect.bottom())], grid_stroke);
            painter.line_segment([egui::pos2(rect.left(), mid_y), egui::pos2(rect.right(), mid_y)], grid_stroke);

            let mut points: Vec<_> = vertices
                .chunks_exact(2)
                .map(|pair| {
                    rect.min
                        + egui::vec2(
                            pair[0].as_f64().unwrap_or_default() as f32,
                            pair[1].as_f64().unwrap_or_default() as f32,
                        ) * scale
                })
                .collect();
            if (response.clicked() || response.drag_started())
                && let Some(pointer) = response.interact_pointer_pos()
            {
                let origin = ui
                    .input(|input| input.pointer.press_origin())
                    .unwrap_or(pointer);
                if let Some((index, _)) = points
                    .iter()
                    .enumerate()
                    .filter(|(_, point)| point.distance(origin) <= 14.0)
                    .min_by(|a, b| a.1.distance_sq(origin).total_cmp(&b.1.distance_sq(origin)))
                {
                    *selected = index;
                    if response.drag_started() {
                        *drag = Some((index, pointer));
                    }
                }
            }
            if response.dragged()
                && let Some((_, point)) = drag
                && let Some(pointer) = response.interact_pointer_pos()
            {
                *point = pointer.clamp(rect.min, rect.max);
            }
            if let Some(&(index, point)) = drag.as_ref()
                && let Some(vertex) = points.get_mut(index)
            {
                *vertex = point;
            }
            if let Some(indices) = mesh["indices"].as_array() {
                if let Some((id,uvs)) = &texture && uvs.len() == points.len() {
                    let mut surface = egui::Mesh::with_texture(*id);
                    for (pos,uv) in points.iter().zip(uvs) {
                        surface.vertices.push(egui::epaint::Vertex {
                            pos:*pos, uv:egui::pos2(uv[0],uv[1]), color:Color32::WHITE,
                        });
                    }
                    surface.indices = indices.iter().filter_map(|v| v.as_u64().map(|n| n as u32)).collect();
                    painter.add(egui::Shape::mesh(surface));
                }
                let wire_stroke = Stroke::new(1.0_f32, Color32::from_rgb(109, 96, 168));
                for triangle in indices.chunks_exact(3) {
                    let vertex =
                        |index: usize| points.get(triangle[index].as_u64()? as usize).copied();
                    if let (Some(a), Some(b), Some(c)) = (vertex(0), vertex(1), vertex(2)) {
                        painter.add(egui::Shape::line(vec![a, b, c, a], wire_stroke));
                    }
                }
            }
            for (index, point) in points.into_iter().enumerate() {
                let is_sel = index == *selected;
                if is_sel {
                    painter.circle_stroke(
                        point,
                        7.0,
                        Stroke::new(1.5_f32, Color32::from_rgba_unmultiplied(244, 136, 173, 180)),
                    );
                }
                painter.circle_filled(
                    point,
                    if is_sel { 4.2 } else { 2.4 },
                    if is_sel {
                        theme::accent_coral()
                    } else {
                        theme::text_primary()
                    },
                );
            }
            if response.drag_stopped()
                && let Some((index, point)) = drag.take()
            {
                let model = (point - rect.min) / scale;
                result = Some(Change::Vertex(index, model.x.into(), model.y.into()));
            }
        });
    result
}

fn key_shape(
    mesh: &Value,
    parameter: &Value,
    shape: usize,
    key: f64,
) -> Result<(Value, usize), &'static str> {
    let parameter_id = parameter["id"].as_str().ok_or("参数缺少 ID")?;
    let lower = parameter["min"].as_f64().ok_or("缺少参数下限")?;
    let upper = parameter["max"].as_f64().ok_or("缺少参数上限")?;
    if !key.is_finite() || key < lower || key > upper {
        return Err("关键形状键值超出范围");
    }
    let base = &mesh["vertices"];
    let opacity = mesh["opacity"].as_f64().unwrap_or(1.0);
    let keyforms = &mesh["keyforms"];
    let mut entries = Vec::new();
    if keyforms.is_null() {
        let origin = parameter["default"].as_f64().ok_or("缺少默认参数值")?;
        entries.push((origin, base.clone(), opacity));
    } else {
        let axes = keyforms["axes"].as_array().ok_or("关键形状缺少轴")?;
        if axes.len() != 1 || axes[0][0].as_str() != Some(parameter_id) {
            return Err("添加关键形状时请选择已有单轴参数");
        }
        let keys = axes[0][1].as_array().ok_or("关键形状键值无效")?;
        let frames = keyforms["vertices"].as_array().ok_or("关键形状顶点无效")?;
        if keys.len() != frames.len() {
            return Err("关键形状数据未对齐");
        }
        for (index, (key, frame)) in keys.iter().zip(frames).enumerate() {
            entries.push((
                key.as_f64().ok_or("键值无效")?,
                frame.clone(),
                keyforms["opacities"]
                    .get(index)
                    .and_then(Value::as_f64)
                    .unwrap_or(opacity),
            ));
        }
    }
    let (vertices, opacity) = if shape == 0 {
        (base.clone(), opacity)
    } else {
        let entry = entries.get(shape - 1).ok_or("形状不存在")?;
        (entry.1.clone(), entry.2)
    };
    entries.retain(|entry| entry.0 != key);
    entries.push((key, vertices, opacity));
    entries.sort_by(|a, b| a.0.total_cmp(&b.0));
    let selected = entries
        .iter()
        .position(|entry| entry.0 == key)
        .ok_or("关键形状写入失败")?;
    Ok((
        serde_json::json!({
            "axes":[[parameter_id,entries.iter().map(|entry| entry.0).collect::<Vec<_>>()]],
            "vertices":entries.iter().map(|entry| &entry.1).collect::<Vec<_>>(),
            "opacities":entries.iter().map(|entry| entry.2).collect::<Vec<_>>(),
        }),
        selected,
    ))
}

fn valid_parent(deformers: &[Value], current: &str, parent: &str) -> bool {
    let mut next = parent;
    for _ in 0..=deformers.len() {
        if next.is_empty() {
            return true;
        }
        if next == current {
            return false;
        }
        let Some(found) = deformers
            .iter()
            .find(|item| item["id"].as_str() == Some(next))
        else {
            return false;
        };
        next = found["parent"].as_str().unwrap_or("");
    }
    false
}

fn fetch_models(port: u16) -> Result<Response, Box<dyn std::error::Error>> {
    use crate::legacy_projects::decode;
    let agent: ureq::Agent = crate::api::agent(Duration::from_secs(10));
    let list: ModelsList = decode(
        agent
            .get(format!("http://127.0.0.1:{port}/api/generations/models"))
            .call()?,
    )?;
    Ok(Response::Models(list.models.unwrap_or_default()))
}

fn request(
    port: u16,
    source: &str,
    document: Option<Value>,
    build: bool,
) -> Result<Response, Box<dyn std::error::Error>> {
    use crate::legacy_projects::decode;
    let agent: ureq::Agent = crate::api::agent(Duration::from_secs(180));
    let url = format!("http://127.0.0.1:{port}/api/rig-editor");
    if build {
        let body = serde_json::json!({"source_url":source});
        Ok(Response::Built(decode(
            agent
                .post(format!("{url}/recompile"))
                .header("Content-Type", "application/json")
                .send(body.to_string())?,
        )?))
    } else if let Some(document) = document {
        let body = serde_json::json!({"source_url":source, "document":document});
        Ok(Response::State(decode(
            agent
                .post(url)
                .header("Content-Type", "application/json")
                .send(body.to_string())?,
        )?))
    } else {
        Ok(Response::State(decode(
            agent.get(url).query("model_url", source).call()?,
        )?))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn mouth_layers() -> Segmentation {
        let dir = tempfile::tempdir().unwrap();
        for (name,x0,y0,x1,y1) in [
            ("face",10,10,110,110), ("mouth",56,93,64,95), ("mouth_cavity",52,95,69,108)
        ] {
            let mut img = image::RgbaImage::new(120,120);
            for y in y0..y1 {
                for x in x0..x1 { img.put_pixel(x,y,image::Rgba([128,26,56,255])); }
            }
            img.save(dir.path().join(format!("{name}.png"))).unwrap();
        }
        let mut seg = Segmentation::import_png_folder(dir.path()).unwrap();
        let cavity = seg.layers.iter_mut().find(|l| l.name=="mouth_cavity").unwrap();
        cavity.visible = false;
        cavity.evidence.insert("synthesized".into(),true.into());
        cavity.evidence.insert("provenance".into(),"synthesized".into());
        seg
    }
    #[test]
    fn mouth_fit_old_document_is_opt_in_reversible_and_preserves_uvs() {
        let seg = mouth_layers();
        let mut preview = LivePreview::default();
        preview.load_segmentation_headless(&seg);
        let doc = preview.native_mesh_document();
        let mut editor = Editor::default();
        editor.state = Some(State {native:true,source_url:String::new(),model_url:String::new(),
            version:"test".into(),preview_only:false,document:doc.clone()});
        assert_eq!(editor.mouth_keys(),0);
        editor.inspect_or_fit_mouth(&preview,&seg).unwrap();
        editor.apply_native_document(&mut preview);
        assert_eq!(editor.mouth_keys(),8);
        assert!(editor.is_dirty());
        let after = editor.state.as_ref().unwrap().document.clone();
        let i = editor.mesh;
        let mesh = &after["meshes"][i];
        assert_eq!(mesh["keyforms"]["axes"][0][0],"ParamMouthOpenY");
        assert_ne!(mesh["keyforms"]["vertices"][0],mesh["keyforms"]["vertices"][7]);
        for key in ["vertices","uvs","indices"] {
            assert_eq!(mesh[key],doc["meshes"][i][key]);
        }
        assert!(preview.fitted_mouth(&seg).is_err());
        editor.inspect_or_fit_mouth(&preview,&seg).unwrap();
        assert_eq!(editor.undo_count(),1);
        editor.undo();
        editor.apply_native_document(&mut preview);
        assert_eq!(editor.shape,0);
        assert_eq!(editor.state.as_ref().unwrap().document,doc);
        editor.redo();
        editor.apply_native_document(&mut preview);
        assert!(preview.native_document_is(&after));
    }
    #[test]
    fn mouth_fit_requires_original_synthesized_pixels_and_saved_geometry_wins() {
        let mut seg = mouth_layers();
        let idx = seg.layers.iter().position(|l| l.name=="mouth_cavity").unwrap();
        seg.layers[idx].evidence.insert("mouth_fit".into(),"jaw_v1".into());
        let mut preview = LivePreview::default();
        preview.load_segmentation_headless(&seg);
        let mut doc = preview.native_mesh_document();
        let i = doc["meshes"].as_array().unwrap().iter().position(|m|m["name"]=="mouth_cavity").unwrap();
        assert_eq!(doc["meshes"][i]["keyforms"]["vertices"].as_array().unwrap().len(),8);
        doc["meshes"][i]["keyforms"] = Value::Null;
        let mut saved = LivePreview::default();
        saved.install_native_mesh_document(doc).unwrap();
        saved.load_segmentation_headless(&seg);
        assert!(saved.native_mesh_document()["meshes"][i]["keyforms"].is_null());
        for (key,value) in [("completion_evidence_scope","edited_pixels"),("provenance","artist")] {
            let mut variant = seg.clone();
            variant.layers[idx].evidence.insert(key.into(),value.into());
            let mut custom = LivePreview::default();
            custom.load_segmentation_headless(&variant);
            assert!(custom.native_mesh_document()["meshes"][i]["keyforms"].is_null());
            assert!(custom.fitted_mouth(&variant).is_err());
        }
    }
    #[test]
    fn native_role_edit_is_reversible_and_keeps_geometry() {
        let mut editor = Editor::default();
        editor.state = Some(State {native:true,source_url:String::new(),model_url:String::new(),
            version:"test".into(),preview_only:false,
            document:serde_json::json!({"meshes":[{"id":"arm","binding":"ArmUpperR","vertices":[1,2]}]})});
        let mesh = |e:&Editor| e.state.as_ref().unwrap().document["meshes"][0].clone();
        let initial = mesh(&editor);
        editor.apply_change(Change::Binding(Some(PartGroup::ArmLowerR)));
        assert_eq!(mesh(&editor)["binding"], "ArmLowerR");
        assert_eq!(mesh(&editor)["vertices"], initial["vertices"]);
        editor.undo();
        assert_eq!(mesh(&editor),initial);
        editor.redo();
        assert_eq!(mesh(&editor)["binding"],"ArmLowerR");
        editor.apply_change(Change::Binding(None));
        assert!(mesh(&editor).get("binding").is_none());
        assert!(editor.is_dirty());
        for &(group, label) in NATIVE_ROLES {
            assert_eq!(role_label(&format!("{group:?}")),label);
        }
    }
    #[test]
    fn adds_sorted_key_shape_to_single_axis() {
        let parameter = serde_json::json!({"id":"Angle","min":-30,"max":30,"default":0});
        let mut mesh = serde_json::json!({"vertices":[1,2,3,4],"opacity":0.8});
        let (forms, selected) = key_shape(&mesh, &parameter, 0, 20.0).unwrap();
        assert_eq!(selected, 1);
        assert_eq!(forms["axes"][0][1], serde_json::json!([0.0, 20.0]));
        mesh["keyforms"] = forms;
        let (forms, selected) = key_shape(&mesh, &parameter, 2, -10.0).unwrap();
        assert_eq!(selected, 0);
        assert_eq!(forms["axes"][0][1], serde_json::json!([-10.0, 0.0, 20.0]));
        assert_eq!(forms["vertices"][0], serde_json::json!([1, 2, 3, 4]));
        assert_eq!(forms["opacities"][0], serde_json::json!(0.8));
    }

    #[test]
    fn rejects_cycles_and_unknown_parents() {
        let graph = serde_json::json!([{"id":"root","parent":""},{"id":"child","parent":"root"}]);
        let graph = graph.as_array().unwrap();
        assert!(!valid_parent(graph, "root", "child"));
        assert!(!valid_parent(graph, "root", "missing"));
        assert!(valid_parent(graph, "child", "root"));
    }
}
