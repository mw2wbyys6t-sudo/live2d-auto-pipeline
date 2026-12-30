use std::{
    sync::{Arc, mpsc},
    time::Duration,
};

use eframe::egui::{self, Color32, CornerRadius, Margin, RichText, Stroke};
use serde::Deserialize;
use serde_json::Value;

use crate::{
    inference::Segmentation,
    live_preview::{LivePreview, OverlayOptions, PartGroup},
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
    shape: usize,
    vertex: usize,
    parameter: usize,
    key_value: f64,
    drag: Option<(usize, egui::Pos2)>,
    deformer: usize,
    zoom: f32,
    angle_x: f32,
    angle_y: f32,
    show_mesh: bool,
    show_deformer: bool,
    show_skeleton: bool,
    show_physics: bool,
    show_depth: bool,
    edit_native_mesh: bool,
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
            shape: 0,
            vertex: 0,
            parameter: 0,
            key_value: 0.0,
            drag: None,
            deformer: 0,
            zoom: 1.0,
            angle_x: 0.0,
            angle_y: 0.0,
            show_mesh: false,
            show_deformer: false,
            show_skeleton: false,
            show_physics: false,
            show_depth: false,
            edit_native_mesh: false,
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
                ui.label(RichText::new("9 方向 & 9 自由度控制").size(12.5).strong());
                ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                    if ui.small_button("归零").clicked() {
                        live_preview.auto_showcase = false;
                        self.angle_x = 0.0;
                        self.angle_y = 0.0;
                        live_preview.params = Default::default();
                        live_preview.set_expression(ExpressionPreset::Neutral);
                    }
                    if ui
                        .selectable_label(live_preview.auto_showcase, "演示")
                        .on_hover_text("自动循环 9 方向转头 + 呼吸 + 眨眼 + XPBD 发丝物理")
                        .clicked()
                    {
                        live_preview.auto_showcase = !live_preview.auto_showcase;
                    }
                });
            });
            ui.add_space(4.0);
            let pad_size = egui::vec2(ui.available_width().min(196.0), 112.0);
            let (rect, response) = ui.allocate_exact_size(pad_size, egui::Sense::click_and_drag());
            let painter = ui.painter_at(rect);
            painter.rect(
                rect,
                CornerRadius::same(8),
                theme::viewport_bg(),
                Stroke::new(1.0_f32, theme::border_subtle()),
                egui::StrokeKind::Inside,
            );

            // Grid crosshairs + 3x3 keyform dots (-30, 0, +30)
            let inner = rect.shrink(14.0);
            for frac in [0.0_f32, 0.5, 1.0] {
                let x = egui::lerp(inner.left()..=inner.right(), frac);
                let y = egui::lerp(inner.top()..=inner.bottom(), frac);
                painter.line_segment(
                    [egui::pos2(x, inner.top()), egui::pos2(x, inner.bottom())],
                    Stroke::new(1.0_f32, theme::border_subtle()),
                );
                painter.line_segment(
                    [egui::pos2(inner.left(), y), egui::pos2(inner.right(), y)],
                    Stroke::new(1.0_f32, theme::border_subtle()),
                );
            }
            for gx in [-30.0_f32, 0.0, 30.0] {
                for gy in [-30.0_f32, 0.0, 30.0] {
                    let px = egui::lerp(inner.left()..=inner.right(), (gx + 30.0) / 60.0);
                    let py = egui::lerp(inner.bottom()..=inner.top(), (gy + 30.0) / 60.0);
                    let active = (self.angle_x - gx).abs() < 4.0 && (self.angle_y - gy).abs() < 4.0;
                    painter.circle_filled(
                        egui::pos2(px, py),
                        if active { 5.0 } else { 3.0 },
                        if active {
                            theme::accent_cyan()
                        } else {
                            theme::text_muted()
                        },
                    );
                }
            }

            if (response.clicked() || response.dragged())
                && let Some(pos) = response.interact_pointer_pos()
            {
                let nx = ((pos.x - inner.left()) / inner.width().max(1.0)).clamp(0.0, 1.0);
                let ny = ((inner.bottom() - pos.y) / inner.height().max(1.0)).clamp(0.0, 1.0);
                live_preview.auto_showcase = false;
                self.angle_x = (nx * 60.0 - 30.0).round();
                self.angle_y = (ny * 60.0 - 30.0).round();
                live_preview.params.angle_x = self.angle_x;
                live_preview.params.angle_y = self.angle_y;
                tools.set_angle_xy(self.angle_x, self.angle_y);
            }

            let cur_x = egui::lerp(inner.left()..=inner.right(), (self.angle_x + 30.0) / 60.0);
            let cur_y = egui::lerp(inner.bottom()..=inner.top(), (self.angle_y + 30.0) / 60.0);
            painter.circle_stroke(
                egui::pos2(cur_x, cur_y),
                7.5,
                Stroke::new(1.8_f32, theme::accent_lavender()),
            );
            painter.circle_filled(egui::pos2(cur_x, cur_y), 3.5, theme::accent_cyan());

            ui.add_space(4.0);
            ui.monospace(
                RichText::new(format!(
                    "X {:+.0}° · Y {:+.0}° · Z {:+.0}°",
                    live_preview.resolved.angle_x,
                    live_preview.resolved.angle_y,
                    live_preview.resolved.angle_z
                ))
                .size(10.5)
                .color(theme::text_secondary()),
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
            egui::CollapsingHeader::new("高级 9-DOF & 肢体 & 3×3 变形器")
                .default_open(false)
                .show(ui, |ui| {
                    if ui.add(egui::Slider::new(&mut live_preview.params.head_pos_x, -1.0..=1.0).text("头位移 X")).changed()
                        || ui.add(egui::Slider::new(&mut live_preview.params.head_pos_y, -1.0..=1.0).text("头位移 Y")).changed()
                        || ui.add(egui::Slider::new(&mut live_preview.params.head_pos_z, -1.0..=1.0).text("前后深 Z")).changed()
                        || ui.add(egui::Slider::new(&mut live_preview.params.perspective_boost, -1.0..=1.0).text("立体透视")).changed()
                        || ui.add(egui::Slider::new(&mut live_preview.params.cheek_puff, 0.0..=1.0).text("脸颊鼓起")).changed()
                        || ui.add(egui::Slider::new(&mut live_preview.params.mouth_form, -1.0..=1.0).text("嘴角微笑")).changed()
                        || ui.add(egui::Slider::new(&mut live_preview.params.arm_l_angle, -45.0..=45.0).text("左臂 FK")).changed()
                        || ui.add(egui::Slider::new(&mut live_preview.params.arm_r_angle, -45.0..=45.0).text("右臂 FK")).changed()
                    {
                        live_preview.auto_showcase = false;
                    }
                    if ui.small_button("重置 3×3 Warp 变形器关键帧").clicked() {
                        live_preview.warp_lattice = Default::default();
                    }
                });
            egui::CollapsingHeader::new("XPBD 物理引擎设置")
                .default_open(false)
                .show(ui, |ui| {
                    ui.horizontal(|ui| {
                        ui.checkbox(&mut live_preview.physics.config.enabled, "启用物理");
                        ui.checkbox(&mut live_preview.physics.config.head_collision, "头部防穿透");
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
                    if ui.small_button("重置所有物理链").clicked() {
                        live_preview.physics.reset();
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
        let panel_frame = egui::Frame::new()
            .fill(theme::bg_surface())
            .stroke(Stroke::new(1.0_f32, theme::border_subtle()))
            .inner_margin(Margin::same(10));

        // Left Panel: Active Local 2.5D Rig Status FIRST (when active), External Cubism Source collapsible
        if show_left {
            egui::SidePanel::left("rig-left")
                .default_width(276.0)
                .frame(panel_frame)
                .show(ctx, |ui| {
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
                                                "已就绪",
                                                theme::status_ok(),
                                                theme::card_tint(200),
                                            );
                                            ui.label(
                                                RichText::new("纯本地 2.5D 实时绑定")
                                                    .size(12.5)
                                                    .strong()
                                                    .color(theme::text_primary()),
                                            );
                                        });
                                        ui.add_space(4.0);
                                        ui.label(
                                            RichText::new(format!(
                                                "实时三角网格 {} 顶点 / {} 面 · 翻转 {} · 拖拽视口可 9 方向转头",
                                                st.vertex_count, st.triangle_count, st.inverted_triangles
                                            ))
                                            .size(11.0)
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
                                        ui.horizontal(|ui| {
                                            let half = (ui.available_width() - 6.0) * 0.5;
                                            if ui
                                                .add(
                                                    theme::primary_btn("动画与曲线 →", true)
                                                        .min_size(egui::vec2(half, 28.0)),
                                                )
                                                .on_hover_text("带着当前 2.5D 角色直接进入动画编辑")
                                                .clicked()
                                            {
                                                *jump_stage = Some(crate::Stage::Motion);
                                            }
                                            if ui
                                                .add(
                                                    theme::outline_btn("桌宠舞台 →", true)
                                                        .min_size(egui::vec2(half, 28.0)),
                                                )
                                                .on_hover_text("直接送入桌宠中心体验眼神跟随与 50 种语音")
                                                .clicked()
                                            {
                                                *jump_stage = Some(crate::Stage::Pet);
                                            }
                                        });
                                    });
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
                                            RichText::new("推荐先在「1 创作与分层」导入立绘/PSD 启用纯本地 2.5D 实时绑定，或展开下方读取外部 .model3.json。")
                                                .size(11.0)
                                                .color(theme::text_muted()),
                                        );
                                        ui.add_space(6.0);
                                        if ui
                                            .add(
                                                theme::primary_btn("前往创作与分层 →", true)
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
                                    RichText::new("外部 Cubism 模型源（可选）")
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
                                            RichText::new("默认走半自动 PSD + rig_manifest.json 导出至 Cubism 5.3；实验性 .moc3 已在「设置/合规」中默认隔离。")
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
            egui::SidePanel::right("rig-right")
                .default_width(276.0)
                .frame(panel_frame)
                .show(ctx, |ui| {
                    egui::ScrollArea::vertical().show(ui, |ui| {
                        ui.horizontal(|ui| {
                            ui.label(RichText::new("绑定检查器").size(13.5).strong());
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
                                        "2.5D 实时",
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
                                        "本地 2.5D 实时审计：{} 顶点 · {} 三角 · 翻转 {} · {:.1}ms/帧",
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
                                RichText::new("原生 Cubism 预览（外部模型）")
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

        // Center Panel: Large Interactive Wireframe Mesh Canvas
        egui::CentralPanel::default()
            .frame(egui::Frame::new().fill(theme::bg_canvas()).inner_margin(Margin::same(10)))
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
                            "本机核心计算服务未启动（已自动启用纯本地 2.5D 实时绑定与 9 方向引擎）".to_owned()
                        } else {
                            self.status.clone()
                        };
                        ui.add(
                            egui::Label::new(RichText::new(label_text).size(11.0).color(color))
                                .truncate(),
                        );
                    });
                }
                ui.horizontal_wrapped(|ui| {
                    if self.state.as_ref().is_some_and(|s| s.native) {
                        ui.selectable_value(&mut self.edit_native_mesh, false, "动作预览");
                        ui.selectable_value(&mut self.edit_native_mesh, true, "编辑网格");
                    }
                    ui.add(
                        egui::Slider::new(&mut self.zoom, 0.5..=4.0)
                            .logarithmic(true)
                            .custom_formatter(|z, _| format!("{:.0}%", z * 100.0)),
                    );
                    if ui.button("适应").on_hover_text("Ctrl+0").clicked() {
                        self.zoom = 1.0;
                    }
                    ui.separator();
                    if ui
                        .selectable_label(self.show_mesh, "网格线框")
                        .on_hover_text("显示自适应三角网格线框与翻转三角红色告警")
                        .clicked()
                    {
                        self.show_mesh = !self.show_mesh;
                    }
                    if ui
                        .selectable_label(self.show_deformer, "变形器")
                        .on_hover_text("显示可拖拽 3×3 Warp 变形器控制网（9 方向独立精修）")
                        .clicked()
                    {
                        self.show_deformer = !self.show_deformer;
                    }
                    if ui
                        .selectable_label(self.show_skeleton, "骨骼权重")
                        .on_hover_text("显示解剖骨骼层级、关节支点与顶点权重热力图")
                        .clicked()
                    {
                        self.show_skeleton = !self.show_skeleton;
                    }
                    if ui
                        .selectable_label(self.show_physics, "物理链")
                        .on_hover_text("显示 XPBD 发丝/裙摆物理链与头部防穿透碰撞体")
                        .clicked()
                    {
                        self.show_physics = !self.show_physics;
                    }
                    if ui
                        .selectable_label(self.show_depth, "深度图")
                        .on_hover_text("伪彩色显示 2.5D Z 深度分层")
                        .clicked()
                    {
                        self.show_depth = !self.show_depth;
                    }
                    if ui
                        .selectable_label(*show_timeline, "时间轴")
                        .on_hover_text("展开/收起底部动画时间轴抽屉进行绑定联动调试")
                        .clicked()
                    {
                        *show_timeline = !*show_timeline;
                    }
                });
                ui.separator();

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
                    if response.hovered() {
                        let scroll_y = ctx.input(|i| i.smooth_scroll_delta.y);
                        if scroll_y.abs() > 0.1 {
                            self.zoom = (self.zoom * (1.0 + scroll_y * 0.002)).clamp(0.5, 4.0);
                        }
                    }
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
                    painter.rect_filled(rect, 8.0, theme::viewport_bg());
                    let overlay_opts = OverlayOptions {
                        show_mesh: self.show_mesh,
                        show_deformer: self.show_deformer,
                        show_skeleton_weights: self.show_skeleton,
                        show_physics: self.show_physics,
                        show_depth: self.show_depth,
                    };
                    live_preview.paint_with_overlays(
                        &painter,
                        rect,
                        self.zoom,
                        overlay_opts,
                        Some(&response),
                    );
                    if response.dragged() && !live_preview.is_dragging_deformer() {
                        let delta = response.drag_delta();
                        live_preview.auto_showcase = false;
                        live_preview.params.angle_x = (live_preview.params.angle_x + delta.x * 0.25).clamp(-30.0, 30.0);
                        live_preview.params.angle_y = (live_preview.params.angle_y - delta.y * 0.25).clamp(-30.0, 30.0);
                        self.angle_x = live_preview.params.angle_x;
                        self.angle_y = live_preview.params.angle_y;
                    }
                    let st = live_preview.last_stats;
                    let hud = format!(
                        "2.5D 实时引擎 · Angle({:+.0}°, {:+.0}°, {:+.0}°) · {}V/{}T/Inv {} · XPBD {:+.2} · {:.1}ms · 拖拽/滚轮",
                        live_preview.resolved.angle_x,
                        live_preview.resolved.angle_y,
                        live_preview.resolved.angle_z,
                        st.vertex_count,
                        st.triangle_count,
                        st.inverted_triangles,
                        live_preview.physics.front_sway_scalar(),
                        st.frame_ms,
                    );
                    painter.text(
                        egui::pos2(rect.left() + 12.0, rect.bottom() - 14.0),
                        egui::Align2::LEFT_BOTTOM,
                        hud,
                        egui::FontId::monospace(11.0),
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
                                        "从左侧下拉选择一个已导出模型（自动读取 Go 服务 /api/generations/models），即可在此拖拽网格顶点、创建单轴关键形状、调整变形器父链并重编译 .moc3。",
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
                            .on_hover_text("在选中顶点相邻三角形内插入重心点，并同步 UV/关键形/权重")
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
                    .selected_text(if old.is_empty() { "根（Root）" } else { old })
                    .show_ui(ui, |ui| {
                        ui.selectable_value(&mut chosen, String::new(), "根（Root）");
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
