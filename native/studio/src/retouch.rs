use std::{
    path::Path,
    sync::mpsc,
    time::Duration,
};

use eframe::egui::{self, Color32, RichText, Sense, Stroke, Vec2};
use image::{Rgba, RgbaImage};
use serde::Deserialize;
use serde_json::Value;

use crate::{api, inference, theme};

#[derive(Clone, Copy, PartialEq)]
enum Tool {
    Positive,
    Negative,
    Box,
    Brush,
    Erase,
}

impl Tool {
    fn label(self) -> &'static str {
        match self {
            Self::Positive => "AI 正选点",
            Self::Negative => "AI 排除点",
            Self::Box => "AI 框选",
            Self::Brush => "蒙版刷选",
            Self::Erase => "蒙版擦除",
        }
    }
}

#[derive(Clone, Copy)]
pub struct PromptPoint {
    pub x: f32,
    pub y: f32,
    pub label: i32,
}

#[derive(Clone)]
pub struct Candidate {
    pub id: i32,
    pub mask: Vec<u8>,
    pub predicted_iou: f64,
    pub pixels: usize,
}

struct Proposal {
    image: RgbaImage,
    label: String,
    review: Vec<u32>,
}

pub enum Action {
    Replace {
        image: RgbaImage,
        note: String,
    },
    Add {
        name: String,
        image: RgbaImage,
        note: String,
    },
}

enum Event {
    Candidates(Vec<Candidate>, String),
    Proposal(Vec<Proposal>, String),
}

#[derive(Debug, Deserialize)]
struct SegmentReply {
    #[serde(default)]
    candidates: Vec<RawCandidate>,
    #[serde(default)]
    performance: Value,
}

#[derive(Debug, Deserialize)]
struct RawCandidate {
    id: i32,
    mask: String,
    predicted_iou: f64,
    pixels: usize,
}

#[derive(Debug, Deserialize)]
struct PatchReply {
    png: String,
    #[serde(default)]
    compact: bool,
    #[serde(default)]
    rect: Option<[u32; 4]>,
    #[serde(default)]
    risk_png: Option<String>,
    #[serde(default)]
    colour_matched: bool,
    #[serde(default)]
    alternatives: Vec<PatchReply>,
    #[serde(default)]
    method: String,
    #[serde(default)]
    pixels: usize,
    #[serde(default)]
    score: Option<f64>,
    #[serde(default)]
    seed: Option<i64>,
    #[serde(default)]
    correction: Option<Value>,
}

pub struct Panel {
    pub open: bool,
    layer_id: String,
    layer_name: String,
    width: u32,
    height: u32,
    base: RgbaImage,
    source: Option<RgbaImage>,
    show_source: bool,
    tool: Tool,
    points: Vec<PromptPoint>,
    box_rect: Option<[f32; 4]>,
    box_anchor: Option<[f32; 2]>,
    brush_last: Option<[f32; 2]>,
    brush_radius: f32,
    mask: Vec<u8>,
    mask_history: Vec<Vec<u8>>,
    mask_future: Vec<Vec<u8>>,
    candidates: Vec<Candidate>,
    candidate_index: usize,
    local_crop: bool,
    patch_method: String,
    patch_prompt: String,
    patch_seed: u32,
    patch_count: u32,
    proposals: Vec<Proposal>,
    proposal_index: usize,
    show_review: bool,
    show_proposal: bool,
    message: String,
    pending: Option<mpsc::Receiver<Result<Event, String>>>,
    preview: Option<egui::TextureHandle>,
    preview_revision: u64,
    revision: u64,
    zoom: f32,
    extract_name: String,
}

impl Panel {
    pub fn open(
        layer_index: usize,
        layer_id: String,
        layer_name: String,
        base: RgbaImage,
        source: Option<RgbaImage>,
    ) -> Self {
        let (width, height) = base.dimensions();
        let pixels = (width as usize).saturating_mul(height as usize);
        Self {
            open: true,
            layer_id,
            layer_name,
            width,
            height,
            base,
            source,
            show_source: false,
            tool: Tool::Positive,
            points: Vec::new(),
            box_rect: None,
            box_anchor: None,
            brush_last: None,
            brush_radius: 24.0,
            mask: vec![0; pixels],
            mask_history: Vec::new(),
            mask_future: Vec::new(),
            candidates: Vec::new(),
            candidate_index: 0,
            local_crop: false,
            patch_method: "auto".into(),
            patch_prompt: String::new(),
            patch_seed: 19,
            patch_count: 2,
            proposals: Vec::new(),
            proposal_index: 0,
            show_review: false,
            show_proposal: true,
            message: "点选正/负提示点或拖出选框，运行 AI 精细选区；也可用蒙版刷选后生成局部补画候选。"
                .into(),
            pending: None,
            preview: None,
            preview_revision: u64::MAX,
            revision: 0,
            zoom: 1.0,
            extract_name: format!("AI选区_{}", layer_index + 1),
        }
    }

    pub fn resolve_target(&self, doc: &inference::Segmentation) -> Option<usize> {
        let mut matches = doc.layers.iter().enumerate()
            .filter(|(_, layer)| !self.layer_id.is_empty() && layer.id == self.layer_id);
        let (index, _) = matches.next()?;
        (matches.next().is_none() && doc.layer_image(index) == self.base).then_some(index)
    }

    fn busy(&self) -> bool {
        self.pending.is_some()
    }

    fn poll(&mut self) {
        let Some(rx) = &self.pending else { return };
        match rx.try_recv() {
            Ok(Ok(Event::Candidates(candidates, message))) => {
                self.pending = None;
                if let Some(first) = candidates.first() {
                    self.push_mask_history();
                    self.mask = first.mask.clone();
                    self.revision += 1;
                }
                self.candidate_index = 0;
                self.candidates = candidates;
                self.message = message;
            }
            Ok(Ok(Event::Proposal(proposals, message))) => {
                self.pending = None;
                self.proposals = proposals;
                self.proposal_index = 0;
                self.show_review = false;
                self.show_proposal = true;
                self.revision += 1;
                self.message = message;
            }
            Ok(Err(error)) => {
                self.pending = None;
                self.message = error;
            }
            Err(mpsc::TryRecvError::Disconnected) => {
                self.pending = None;
                self.message = "图像请求线程提前退出".into();
            }
            Err(mpsc::TryRecvError::Empty) => {}
        }
    }

    fn push_mask_history(&mut self) {
        self.proposals.clear();
        if self.mask_history.len() >= 30 {
            self.mask_history.remove(0);
        }
        self.mask_history.push(self.mask.clone());
        self.mask_future.clear();
    }

    fn paint_mask(&mut self, from: [f32; 2], to: [f32; 2], erase: bool) {
        let width = self.width as i32;
        let height = self.height as i32;
        let radius = self.brush_radius.max(1.0);
        let distance = ((to[0] - from[0]).powi(2) + (to[1] - from[1]).powi(2)).sqrt();
        let steps = (distance / (radius * 0.45).max(1.0)).ceil().max(1.0) as i32;
        for step in 0..=steps {
            let t = step as f32 / steps as f32;
            let cx = from[0] + (to[0] - from[0]) * t;
            let cy = from[1] + (to[1] - from[1]) * t;
            let r = radius.round() as i32;
            let x0 = (cx.floor() as i32 - r).max(0);
            let y0 = (cy.floor() as i32 - r).max(0);
            let x1 = (cx.floor() as i32 + r).min(width - 1);
            let y1 = (cy.floor() as i32 + r).min(height - 1);
            for y in y0..=y1 {
                for x in x0..=x1 {
                    let dx = x as f32 + 0.5 - cx;
                    let dy = y as f32 + 0.5 - cy;
                    if dx * dx + dy * dy <= radius * radius {
                        let index = y as usize * width as usize + x as usize;
                        if let Some(value) = self.mask.get_mut(index) {
                            *value = u8::from(!erase);
                        }
                    }
                }
            }
        }
        self.revision += 1;
    }

    fn ensure_preview(&mut self, ctx: &egui::Context) {
        if self.preview_revision == self.revision && self.preview.is_some() {
            return;
        }
        let proposal = self.proposals.get(self.proposal_index).filter(|_| self.show_proposal);
        let mut display = if let Some(proposal) = proposal {
            let mut result = proposal.image.clone();
            if self.show_review {
                for index in &proposal.review {
                    let pixel = result.get_pixel_mut(*index % self.width, *index / self.width);
                    pixel.0[0] = 152 + pixel.0[0] / 3;
                    pixel.0[1] /= 3;
                    pixel.0[2] /= 3;
                }
            }
            result
        } else if self.show_source {
            self.source.clone().unwrap_or_else(|| self.base.clone())
        } else {
            self.base.clone()
        };
        if proposal.is_none() {
            for (pixel, &selected) in display.pixels_mut().zip(self.mask.iter()) {
                if selected != 0 {
                    pixel.0[0] = ((u16::from(pixel.0[0]) * 150 + 158 * 105) / 255) as u8;
                    pixel.0[1] = ((u16::from(pixel.0[1]) * 150 + 120 * 105) / 255) as u8;
                    pixel.0[2] = ((u16::from(pixel.0[2]) * 150 + 255 * 105) / 255) as u8;
                    pixel.0[3] = pixel.0[3].max(150);
                }
            }
        }
        let color = egui::ColorImage::from_rgba_unmultiplied(
            [display.width() as usize, display.height() as usize],
            display.as_raw(),
        );
        self.preview = Some(ctx.load_texture(
            "retouch-preview",
            color,
            egui::TextureOptions::LINEAR,
        ));
        self.preview_revision = self.revision;
    }

    fn image_coords(&self, pos: egui::Pos2, rect: egui::Rect) -> Option<[f32; 2]> {
        if rect.width() <= 0.0 || rect.height() <= 0.0 {
            return None;
        }
        let x = ((pos.x - rect.left()) / rect.width() * self.width as f32)
            .clamp(0.0, (self.width as f32 - 0.01).max(0.0));
        let y = ((pos.y - rect.top()) / rect.height() * self.height as f32)
            .clamp(0.0, (self.height as f32 - 0.01).max(0.0));
        Some([x, y])
    }

    pub fn show(&mut self, ctx: &egui::Context, port: u16) -> Option<Action> {
        self.poll();
        self.ensure_preview(ctx);
        let mut open = self.open;
        let mut action: Option<Action> = None;
        let busy = self.busy();
        if open {
            theme::draw_modal_scrim(ctx);
        }
        egui::Window::new(format!("AI 精细选区与局部补画 · {}", self.layer_name))
            .open(&mut open)
            .collapsible(false)
            .frame(theme::modal_window_frame())
            .default_width(900.0)
            .default_height(720.0)
            .vscroll(true)
            .show(ctx, |ui| {
                ui.horizontal_wrapped(|ui| {
                    for tool in [
                        Tool::Positive,
                        Tool::Negative,
                        Tool::Box,
                        Tool::Brush,
                        Tool::Erase,
                    ] {
                        ui.selectable_value(&mut self.tool, tool, tool.label());
                    }
                    ui.separator();
                    ui.checkbox(&mut self.local_crop, "局部精修（框内裁剪）");
                    if ui.checkbox(&mut self.show_source, "显示原始立绘").changed() {
                        self.revision += 1;
                    }
                    if !self.proposals.is_empty()
                        && ui.checkbox(&mut self.show_proposal, "查看补画候选").changed()
                    {
                        self.revision += 1;
                    }
                    ui.add(
                        egui::Slider::new(&mut self.zoom, 0.5..=3.0)
                            .text("缩放")
                            .fixed_decimals(1),
                    );
                    ui.separator();
                    if ui
                        .add_enabled(!busy && !self.points.is_empty(), egui::Button::new("撤销提示点"))
                        .clicked()
                        && self.points.pop().is_some()
                    {
                        self.candidates.clear();
                    }
                    if ui
                        .add_enabled(!busy && self.box_rect.is_some(), egui::Button::new("清除选框"))
                        .clicked()
                    {
                        self.box_rect = None;
                        self.candidates.clear();
                    }
                    if ui
                        .add_enabled(!busy, egui::Button::new("清除 AI 提示"))
                        .clicked()
                    {
                        self.points.clear();
                        self.box_rect = None;
                        self.candidates.clear();
                        self.message = "已清除提示点与选框".into();
                    }
                });

                ui.horizontal_wrapped(|ui| {
                    ui.label("蒙版刷半径");
                    ui.add(egui::Slider::new(&mut self.brush_radius, 2.0..=160.0).show_value(true));
                    if ui
                        .add_enabled(!busy && !self.mask_history.is_empty(), egui::Button::new("撤销蒙版"))
                        .clicked()
                        && let Some(previous) = self.mask_history.pop()
                    {
                        self.mask_future.push(std::mem::replace(&mut self.mask, previous));
                        self.proposals.clear();
                        self.revision += 1;
                    }
                    if ui
                        .add_enabled(!busy && !self.mask_future.is_empty(), egui::Button::new("重做蒙版"))
                        .clicked()
                        && let Some(next) = self.mask_future.pop()
                    {
                        self.mask_history.push(std::mem::replace(&mut self.mask, next));
                        self.proposals.clear();
                        self.revision += 1;
                    }
                    if ui
                        .add_enabled(!busy && self.mask.iter().any(|v| *v != 0), egui::Button::new("清空蒙版"))
                        .clicked()
                    {
                        self.push_mask_history();
                        self.mask.fill(0);
                        self.candidates.clear();
                        self.revision += 1;
                    }
                    ui.label(
                        RichText::new(format!(
                            "选区 {} px",
                            self.mask.iter().filter(|v| **v != 0).count()
                        ))
                        .size(11.0)
                        .color(theme::text_muted()),
                    );
                });

                ui.horizontal_wrapped(|ui| {
                    let positive = self.points.iter().any(|point| point.label == 1);
                    if ui
                        .add_enabled(
                            !busy && (positive || self.box_rect.is_some()),
                            theme::primary_button("AI 精细选区"),
                        )
                        .on_disabled_hover_text("需要至少一个正选点或一个选框")
                        .clicked()
                    {
                        let image = if self.show_source {
                            self.source.clone().unwrap_or_else(|| self.base.clone())
                        } else {
                            self.base.clone()
                        };
                        match api::png_data_url(&image).and_then(|png| {
                            build_segment_body(
                                png,
                                &self.points,
                                self.box_rect,
                                self.local_crop,
                                self.width,
                                self.height,
                            )
                        }) {
                            Ok(body) => {
                                let (tx, rx) = mpsc::channel();
                                self.pending = Some(rx);
                                let ctx = ctx.clone();
                                std::thread::spawn(move || {
                                    let result = run_segment(port, &body, image.dimensions()).map(|candidates| {
                                        let count = candidates.len();
                                        let msg = format!(
                                            "已得到 {count} 个可见区域候选；预测 IoU 仅表示模型置信度，请核对边界。"
                                        );
                                        Event::Candidates(candidates, msg)
                                    });
                                    let _ = tx.send(result);
                                    ctx.request_repaint();
                                });
                            }
                            Err(error) => self.message = error,
                        }
                    }
                    if busy {
                        ui.spinner();
                        ui.label(RichText::new("本机正在计算（首次加载模型可能需数秒）…").size(11.0));
                    }
                    if ui
                        .add_enabled(
                            !busy && self.mask.iter().any(|v| *v != 0),
                            egui::Button::new("从原图提取新层"),
                        )
                        .on_disabled_hover_text("先通过 AI 选区或蒙版刷选得到非空选区")
                        .clicked()
                    {
                        let source = self
                            .source
                            .clone()
                            .unwrap_or_else(|| self.base.clone());
                        let image = extract_from_source(&source, &self.mask, self.width, self.height);
                        let note = format!(
                            "从{}提取选区为新图层",
                            if self.source.is_some() { "原始立绘" } else { "当前图层" }
                        );
                        action = Some(Action::Add {
                            name: self.extract_name.trim().to_owned(),
                            image,
                            note,
                        });
                    }
                    if self.source.is_some()
                        && ui
                            .add_enabled(
                                !busy && self.mask.iter().any(|v| *v != 0),
                                egui::Button::new("用原图填充选区"),
                            )
                            .on_disabled_hover_text("把原始立绘中选区内的像素填回当前图层")
                            .clicked()
                    {
                        let image = if let Some(source) = &self.source {
                            fill_from_source(&self.base, source, &self.mask)
                        } else {
                            self.base.clone()
                        };
                        action = Some(Action::Replace {
                            image,
                            note: "用原图填充选区".into(),
                        });
                    }
                });

                ui.separator();
                ui.horizontal_wrapped(|ui| {
                    ui.label("补画算法");
                    egui::ComboBox::from_id_salt("retouch-patch-method")
                        .selected_text(patch_method_label(&self.patch_method))
                        .show_ui(ui, |ui| {
                            for (id, label) in [
                                ("auto", "自动"),
                                ("lama", "LaMa"),
                                ("classical", "传统"),
                                ("sd15", "SD 1.5"),
                            ] {
                                ui.selectable_value(&mut self.patch_method, id.into(), label);
                            }
                        });
                    ui.add(
                        egui::TextEdit::singleline(&mut self.patch_prompt)
                            .hint_text("补画描述（可选，最多 600 字符）")
                            .desired_width(240.0)
                            .char_limit(600),
                    );
                    ui.add(
                        egui::DragValue::new(&mut self.patch_seed)
                            .range(0..=2_147_483_647u32)
                            .prefix("种子 "),
                    );
                    if ui.button("更换种子").clicked() {
                        self.patch_seed = (self.patch_seed.wrapping_mul(1664525).wrapping_add(1013904223))
                            & 0x7fff_ffff;
                    }
                    let diffusion = self.patch_method == "sd15";
                    if diffusion {
                        ui.add(egui::DragValue::new(&mut self.patch_count)
                            .range(1..=3u32).prefix("候选 ").suffix(" 张"))
                            .on_hover_text("逐张生成并比较接缝、颜色和纹理。生成多张会增加耗时。");
                    }
                    let has_mask = self.mask.iter().any(|v| *v != 0);
                    if ui
                        .add_enabled(!busy && has_mask, theme::accent_outline_button("生成补画候选"))
                        .on_disabled_hover_text("需要非空选区")
                        .clicked()
                    {
                        let base = self.proposals.get(self.proposal_index)
                            .filter(|_| self.show_proposal)
                            .map(|p| p.image.clone()).unwrap_or_else(|| self.base.clone());
                        let context = if diffusion { self.source.clone() } else { None };
                        let count = if diffusion { self.patch_count } else { 1 };
                        let method = self.patch_method.clone();
                        let prompt = self.patch_prompt.clone();
                        let part = self.layer_name.clone();
                        let seed = self.patch_seed;
                        let mask = self.mask.clone();
                        let (width, height) = base.dimensions();
                        let (tx, rx) = mpsc::channel();
                        self.pending = Some(rx);
                        self.message = format!("正在本机生成 {count} 张候选，完成后可逐张比较。");
                        let ctx = ctx.clone();
                        std::thread::spawn(move || {
                            let result = (|| {
                                let mut body = build_patch_body(
                                    api::png_data_url(&base)?,
                                    encode_mask_png(&mask, width, height)?,
                                    &part, &method,
                                    context.as_ref().map(api::png_data_url).transpose()?,
                                    &prompt, seed,
                                )?;
                                body["candidate_count"] = count.into();
                                body["compact"] = true.into();
                                let (proposals, label) = run_patch(port, &body, base, &mask, width, height)?;
                                Ok(Event::Proposal(proposals, label))
                            })();
                            let _ = tx.send(result);
                            ctx.request_repaint();
                        });
                    }
                });

                if !self.proposals.is_empty() {
                    ui.horizontal_wrapped(|ui| {
                        if self.proposals.len() > 1 {
                            for i in 0..self.proposals.len() {
                                let name = if i == 0 { "首选".into() } else { format!("备选 {i}") };
                                if ui.add_enabled(!busy, egui::Button::new(name)
                                    .selected(self.proposal_index == i && self.show_proposal)).clicked()
                                {
                                    self.proposal_index = i;
                                    self.show_proposal = true;
                                    self.revision += 1;
                                }
                            }
                        }
                        let proposal = &self.proposals[self.proposal_index];
                        ui.label(RichText::new(&proposal.label).size(11.0).color(theme::accent_cyan()));
                        if !proposal.review.is_empty() && ui.checkbox(&mut self.show_review,
                                format!("标红待核对区 · {} px", proposal.review.len()))
                            .on_hover_text("接缝色差较大、远离可见像素或不同种子差异较大的位置。标记不会写入图层。")
                            .changed()
                        {
                            self.show_proposal = true;
                            self.revision += 1;
                        }
                        if ui.add_enabled(!busy && self.show_proposal,
                            theme::primary_btn("应用补画候选", !busy && self.show_proposal)).clicked()
                        {
                            action = Some(Action::Replace {
                                image: proposal.image.clone(),
                                note: proposal.label.clone(),
                            });
                        }
                        if ui.add_enabled(!busy, egui::Button::new("放弃候选")).clicked() {
                            self.proposals.clear();
                            self.show_proposal = false;
                            self.revision += 1;
                            self.message = "已保留原图层及选区".into();
                        }
                    });
                }
                if !self.message.is_empty() {
                    ui.label(
                        RichText::new(&self.message)
                            .size(11.0)
                            .color(theme::text_muted()),
                    );
                }
                if !self.candidates.is_empty() {
                    let mut selected_mask = None;
                    ui.horizontal_wrapped(|ui| {
                        ui.label(RichText::new("AI 蒙版候选").size(11.0).color(theme::text_muted()));
                        for (index, candidate) in self.candidates.iter().enumerate() {
                            let selected = self.candidate_index == index;
                            if !busy && ui
                                .selectable_label(
                                    selected,
                                    format!(
                                        "候选 {} · IoU {:.3} · {} px",
                                        candidate.id + 1,
                                        candidate.predicted_iou,
                                        candidate.pixels
                                    ),
                                )
                                .clicked()
                            {
                                selected_mask = Some((index, candidate.mask.clone()));
                            }
                        }
                    });
                    if let Some((index, mask)) = selected_mask {
                        self.push_mask_history();
                        self.candidate_index = index;
                        self.mask = mask;
                        self.revision += 1;
                    }
                }

                ui.add_space(4.0);
                let preview = self.preview.clone();
                let scale = {
                    let width_scale = (ui.available_width() - 16.0).max(120.0) / self.width as f32;
                    width_scale.min(1.0).max(0.05) * self.zoom
                };
                let size = Vec2::new(self.width as f32 * scale, self.height as f32 * scale);
                let mut brush_segment: Option<([f32; 2], [f32; 2])> = None;
                let mut brush_ended = false;
                let mut canvas_box_changed = false;
                let mut canvas_box_finished = false;
                egui::ScrollArea::both()
                    .id_salt("retouch-canvas-scroll")
                    .max_height(470.0)
                    .show(ui, |ui| {
                        let (outer, response) = ui.allocate_exact_size(
                            size.max(egui::vec2(160.0, 120.0)),
                            Sense::click_and_drag(),
                        );
                        let rect = egui::Rect::from_min_size(outer.min, size);
                        let painter = ui.painter_at(rect);
                        painter.rect_filled(
                            rect,
                            4.0,
                            theme::viewport_bg(),
                        );
                        if let Some(texture) = &preview {
                            painter.image(
                                texture.id(),
                                rect,
                                egui::Rect::from_min_max(
                                    egui::Pos2::ZERO,
                                    egui::pos2(1.0, 1.0),
                                ),
                                Color32::WHITE,
                            );
                        }
                        let to_screen = |point: [f32; 2]| {
                            egui::pos2(
                                rect.left() + point[0] / self.width as f32 * rect.width(),
                                rect.top() + point[1] / self.height as f32 * rect.height(),
                            )
                        };
                        for point in &self.points {
                            let screen = to_screen([point.x, point.y]);
                            let color = if point.label == 1 {
                                theme::status_ok()
                            } else {
                                theme::status_err()
                            };
                            painter.circle_filled(screen, 5.0, color);
                            painter.circle_stroke(
                                screen,
                                6.0,
                                Stroke::new(1.0_f32, Color32::BLACK),
                            );
                        }
                        if let Some(rect_values) = self.box_rect {
                            let a = to_screen([rect_values[0], rect_values[1]]);
                            let b = to_screen([rect_values[2], rect_values[3]]);
                            painter.rect_stroke(
                                egui::Rect::from_two_pos(a, b),
                                0.0,
                                Stroke::new(1.5_f32, theme::accent_lavender()),
                                egui::StrokeKind::Inside,
                            );
                        }
                        if !busy && let Some(pointer) = response.interact_pointer_pos()
                            && let Some(image_point) = self.image_coords(pointer, rect)
                        {
                            if response.clicked() {
                                match self.tool {
                                    Tool::Positive | Tool::Negative => {
                                        if self.points.len() >= 64 {
                                            self.message = "一次最多使用 64 个提示点，请清理部分提示".into();
                                        } else {
                                            self.points.push(PromptPoint {
                                                x: image_point[0],
                                                y: image_point[1],
                                                label: if self.tool == Tool::Positive { 1 } else { 0 },
                                            });
                                            self.candidates.clear();
                                        }
                                    }
                                    Tool::Brush | Tool::Erase => {
                                        self.push_mask_history();
                                        let erase = self.tool == Tool::Erase;
                                        self.paint_mask(image_point, image_point, erase);
                                    }
                                    Tool::Box => {}
                                }
                            }
                            if response.drag_started() {
                                match self.tool {
                                    Tool::Box => {
                                        self.box_anchor = Some(image_point);
                                        self.box_rect =
                                            Some([image_point[0], image_point[1], image_point[0], image_point[1]]);
                                        self.candidates.clear();
                                    }
                                    Tool::Brush | Tool::Erase => {
                                        self.push_mask_history();
                                        self.brush_last = Some(image_point);
                                        let erase = self.tool == Tool::Erase;
                                        self.paint_mask(image_point, image_point, erase);
                                    }
                                    _ => {}
                                }
                            }
                            if response.dragged() {
                                match self.tool {
                                    Tool::Box => {
                                        if let Some(anchor) = self.box_anchor {
                                            self.box_rect = Some([
                                                image_point[0].min(anchor[0]),
                                                image_point[1].min(anchor[1]),
                                                image_point[0].max(anchor[0]),
                                                image_point[1].max(anchor[1]),
                                            ]);
                                            canvas_box_changed = true;
                                        }
                                    }
                                    Tool::Brush | Tool::Erase => {
                                        let from = self.brush_last.unwrap_or(image_point);
                                        brush_segment = Some((from, image_point));
                                        self.brush_last = Some(image_point);
                                    }
                                    _ => {}
                                }
                            }
                        }
                        if response.drag_stopped() {
                            match self.tool {
                                Tool::Box => {
                                    if let Some(rect_values) = self.box_rect {
                                        if rect_values[2] - rect_values[0] < 2.0
                                            || rect_values[3] - rect_values[1] < 2.0
                                        {
                                            self.box_rect = None;
                                            self.message = "选框至少需要 2 × 2 像素".into();
                                        }
                                    }
                                    self.box_anchor = None;
                                    canvas_box_finished = true;
                                }
                                Tool::Brush | Tool::Erase => {
                                    self.brush_last = None;
                                    brush_ended = true;
                                }
                                _ => {}
                            }
                        }
                    });
                if canvas_box_changed || canvas_box_finished {
                    self.revision += 1;
                }
                if let Some((from, to)) = brush_segment {
                    let erase = self.tool == Tool::Erase;
                    self.paint_mask(from, to, erase);
                }
                if brush_ended {
                    self.revision += 1;
                }
                if let Some(proposal) = self.proposals.get(self.proposal_index) {
                    ui.label(
                        RichText::new(&proposal.label)
                            .size(10.5)
                            .color(theme::text_muted()),
                    );
                }
            });
        self.open = open;
        if action.is_some() {
            self.open = false;
        }
        action
    }
}

fn patch_method_label(method: &str) -> &'static str {
    match method {
        "lama" => "LaMa",
        "classical" => "传统",
        "sd15" => "SD 1.5",
        _ => "自动",
    }
}

pub fn build_segment_body(
    image_png: String,
    points: &[PromptPoint],
    box_rect: Option<[f32; 4]>,
    local: bool,
    width: u32,
    height: u32,
) -> Result<Value, String> {
    let max_x = width as f32;
    let max_y = height as f32;
    if points.len() > 64 {
        return Err("一次最多使用 64 个提示点".into());
    }
    let mut clean_points = Vec::with_capacity(points.len());
    for point in points {
        if !point.x.is_finite()
            || !point.y.is_finite()
            || point.x < 0.0
            || point.y < 0.0
            || point.x >= max_x
            || point.y >= max_y
            || !matches!(point.label, 0 | 1)
        {
            return Err("提示点坐标或标签无效".into());
        }
        clean_points.push(serde_json::json!({"x": point.x, "y": point.y, "label": point.label}));
    }
    let positive = points.iter().any(|point| point.label == 1);
    let normalized_box = match box_rect {
        Some(rect) => {
            let [x0, y0, x1, y1] = rect;
            if !rect.iter().all(|value| value.is_finite())
                || x0 < 0.0
                || y0 < 0.0
                || x0 >= x1
                || y0 >= y1
                || x1 > max_x
                || y1 > max_y
            {
                return Err("选框超出原图或为空".into());
            }
            Some(rect)
        }
        None => None,
    };
    if !positive && normalized_box.is_none() {
        return Err("至少添加一个正选点或选框".into());
    }
    let mut body = serde_json::json!({"image": image_png, "points": clean_points});
    if let Some(rect) = normalized_box {
        body["box"] = serde_json::json!(rect);
    }
    if local {
        let rect = normalized_box.ok_or("局部精修需要先框出目标区域")?;
        let side = (rect[2] - rect[0]).max(rect[3] - rect[1]);
        let pad = (side * 0.35).max(16.0);
        let crop = [
            (rect[0] - pad).floor().max(0.0),
            (rect[1] - pad).floor().max(0.0),
            (rect[2] + pad).ceil().min(max_x),
            (rect[3] + pad).ceil().min(max_y),
        ];
        if points.iter().any(|point| {
            point.x < crop[0] || point.x >= crop[2] || point.y < crop[1] || point.y >= crop[3]
        }) {
            return Err("局部精修时所有提示点必须位于选框附近".into());
        }
        body["crop"] = serde_json::json!(crop);
    }
    Ok(body)
}

pub fn build_patch_body(
    layer_png: String,
    mask_png: String,
    part: &str,
    method: &str,
    context: Option<String>,
    prompt: &str,
    seed: u32,
) -> Result<Value, String> {
    if !matches!(method, "auto" | "lama" | "classical" | "sd15") {
        return Err("请选择自动、LaMa、SD 1.5 或传统补画".into());
    }
    if prompt.chars().count() > 600 {
        return Err("补画描述最多 600 字符".into());
    }
    if seed > 2_147_483_647 {
        return Err("随机种子须为 0..2147483647".into());
    }
    let mut body = serde_json::json!({
        "layer": layer_png,
        "mask": mask_png,
        "part": part,
        "method": method,
        "prompt": prompt,
        "seed": seed,
    });
    if let Some(context) = context {
        body["context"] = Value::String(context);
    }
    Ok(body)
}

pub fn encode_mask_png(mask: &[u8], width: u32, height: u32) -> Result<String, String> {
    let expected = (width as usize).saturating_mul(height as usize);
    if mask.len() != expected || expected == 0 {
        return Err("蒙版尺寸与画布不匹配".into());
    }
    let mut image = RgbaImage::new(width, height);
    for (pixel, selected) in image.pixels_mut().zip(mask.iter()) {
        *pixel = if *selected != 0 {
            Rgba([255, 255, 255, 255])
        } else {
            Rgba([0, 0, 0, 255])
        };
    }
    api::png_data_url(&image)
}

pub fn extract_from_source(source: &RgbaImage, mask: &[u8], width: u32, height: u32) -> RgbaImage {
    if source.dimensions() != (width, height) || mask.len() != source.as_raw().len() / 4 {
        return RgbaImage::new(width, height);
    }
    let mut output = RgbaImage::from_pixel(width, height, Rgba([0, 0, 0, 0]));
    for (index, pixel) in output.pixels_mut().enumerate() {
        if mask.get(index).copied().unwrap_or(0) != 0
            && let Some(source_pixel) = source.get_pixel_checked(
                (index as u32) % width,
                (index as u32) / width,
            )
        {
            *pixel = *source_pixel;
        }
    }
    output
}

pub fn fill_from_source(base: &RgbaImage, source: &RgbaImage, mask: &[u8]) -> RgbaImage {
    if base.dimensions() != source.dimensions() {
        return base.clone();
    }
    let width = base.width() as usize;
    let mut output = base.clone();
    for (index, pixel) in output.pixels_mut().enumerate() {
        if mask.get(index).copied().unwrap_or(0) != 0 {
            let x = (index % width) as u32;
            let y = (index / width) as u32;
            if let Some(source_pixel) = source.get_pixel_checked(x, y) {
                *pixel = *source_pixel;
            }
        }
    }
    output
}

fn apply_patch_pixels(base: &RgbaImage, mask: &[u8], patch: &RgbaImage) -> Result<RgbaImage, String> {
    if base.dimensions() != patch.dimensions() {
        return Err("补画返回了不同的画布尺寸".into());
    }
    let mut output = base.clone();
    for (index, pixel) in output.pixels_mut().enumerate() {
        if mask.get(index).copied().unwrap_or(0) != 0 {
            let x = (index as u32) % base.width();
            let y = (index as u32) / base.width();
            if let Some(incoming) = patch.get_pixel_checked(x, y) {
                *pixel = *incoming;
            }
        }
    }
    Ok(output)
}

fn run_segment(port: u16, body: &Value, expected: (u32, u32)) -> Result<Vec<Candidate>, String> {
    let response = api::agent(Duration::from_secs(240))
        .post(format!("http://127.0.0.1:{port}/api/layers/segment"))
        .header("Content-Type", "application/json")
        .send(body.to_string())
        .map_err(|error| error.to_string())?;
    let reply: SegmentReply = api::decode_envelope(response)?;
    let _ = reply.performance;
    if reply.candidates.is_empty() {
        return Err("AI 精细选区没有返回候选蒙版".into());
    }
    let mut decoded = Vec::with_capacity(reply.candidates.len());
    for raw in reply.candidates {
        let image = api::decode_png_data_url(&raw.mask)?;
        let mask: Vec<u8> = image
            .pixels()
            .map(|pixel| u8::from(pixel.0[0] >= 128))
            .collect();
        if image.dimensions() != expected {
            return Err("候选蒙版尺寸无效".into());
        }
        decoded.push(Candidate {
            id: raw.id,
            mask,
            predicted_iou: raw.predicted_iou,
            pixels: raw.pixels,
        });
    }
    Ok(decoded)
}

fn run_patch(
    port: u16,
    body: &Value,
    base: RgbaImage,
    mask: &[u8],
    width: u32,
    height: u32,
) -> Result<(Vec<Proposal>, String), String> {
    let response = api::agent(Duration::from_secs(14 * 60))
        .post(format!("http://127.0.0.1:{port}/api/layers/patch"))
        .header("Content-Type", "application/json")
        .send(body.to_string())
        .map_err(|error| error.to_string())?;
    let mut reply: PatchReply = api::decode_envelope(response)?;
    let alternatives = std::mem::take(&mut reply.alternatives);
    if alternatives.len() > 2 || base.dimensions() != (width, height) {
        return Err("补画候选数量或画布尺寸不正确".into());
    }
    let proposals = std::iter::once(reply).chain(alternatives)
        .map(|item| decode_proposal(item, &base, mask)).collect::<Result<Vec<_>, _>>()?;
    let message = format!("已生成 {} 张候选。内容分仅衡量局部衔接，请核对后应用。选区外像素保持不变。", proposals.len());
    Ok((proposals, message))
}

fn decode_proposal(reply: PatchReply, base: &RgbaImage, mask: &[u8]) -> Result<Proposal, String> {
    let patch = api::decode_png_data_url(&reply.png)?;
    let (width, height) = base.dimensions();
    let [x, y, w, h] = reply.rect.unwrap_or([0, 0, width, height]);
    if mask.len() != base.as_raw().len() / 4 || w == 0 || h == 0 || w > width || h > height
        || x > width - w || y > height - h || !reply.alternatives.is_empty()
    {
        return Err("补画选区尺寸无效".into());
    }
    let risk = reply.risk_png.as_deref().map(api::decode_png_data_url).transpose()?;
    if risk.as_ref().is_some_and(|r| r.dimensions() != (w, h)) {
        return Err("待核对区域尺寸无效".into());
    }
    let mut image = if reply.compact {
        if patch.dimensions() != (w, h) {
            return Err("局部补画尺寸无效".into());
        }
        base.clone()
    } else {
        apply_patch_pixels(base, mask, &patch)?
    };
    let mut review = Vec::new();
    for (index, selected) in mask.iter().enumerate() {
        if *selected == 0 { continue; }
        let px = index as u32 % width;
        let py = index as u32 / width;
        if !(x..x+w).contains(&px) || !(y..y+h).contains(&py) {
            return Err("候选未覆盖全部选区".into());
        }
        if reply.compact {
            image.put_pixel(px, py, *patch.get_pixel(px-x, py-y));
        }
        if risk.as_ref().is_some_and(|r| r.get_pixel(px-x, py-y).0[0] >= 128) {
            review.push(index as u32);
        }
    }
    let method = if reply.method.is_empty() {
        "auto".to_owned()
    } else {
        reply.method.clone()
    };
    let mut label = format!("{method} · {} px", reply.pixels);
    if let Some(score) = reply.score {
        label.push_str(&format!(" · 内容 {score:.2}"));
    }
    if let Some(seed) = reply.seed {
        label.push_str(&format!(" · 种子 {seed}"));
    }
    if let Some(correction) = &reply.correction
        && correction.get("basis").and_then(Value::as_str).is_some()
    {
        label.push_str(" · 肤色校正");
    }
    if reply.colour_matched {
        label.push_str(" · 边缘校色");
    }
    if reply.score.is_none_or(|score| score < 0.65) {
        label.push_str(" · 需重点核对");
    }
    Ok(Proposal { image, label, review })
}

/// 打开面板前载入可选原图与当前图层。
pub fn prepare(
    image_path: Option<&Path>,
    layer_index: usize,
    layer_id: String,
    layer_name: String,
    layer_image: RgbaImage,
) -> Panel {
    let (w, h) = layer_image.dimensions();
    let source = image_path
        .and_then(|path| inference::open_image(path).ok())
        .and_then(|image| {
            let (sw, sh) = (image.width(), image.height());
            if (sw, sh) == (w, h) {
                Some(image.into_rgba8())
            } else if (i64::from(sw) * i64::from(h) - i64::from(sh) * i64::from(w)).abs()
                <= i64::from(sw.max(sh).max(w).max(h))
            {
                Some(image.resize_exact(w, h, image::imageops::FilterType::Lanczos3).into_rgba8())
            } else {
                None
            }
        });
    Panel::open(layer_index, layer_id, layer_name, layer_image, source)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::{Read, Write};
    use std::net::TcpListener;

    #[test]
    fn segment_request_requires_positive_prompt_and_validates_local_crop() {
        let image = "data:image/png;base64,AAAA";
        assert!(build_segment_body(image.into(), &[], None, false, 100, 100).is_err());
        let negative = [PromptPoint { x: 10.0, y: 10.0, label: 0 }];
        assert!(build_segment_body(image.into(), &negative, None, false, 100, 100).is_err());
        let positive = [PromptPoint { x: 50.0, y: 50.0, label: 1 }];
        let body = build_segment_body(
            image.into(),
            &positive,
            Some([40.0, 40.0, 60.0, 60.0]),
            true,
            100,
            100,
        )
        .unwrap();
        assert_eq!(body["box"], serde_json::json!([40.0, 40.0, 60.0, 60.0]));
        assert_eq!(body["crop"], serde_json::json!([24.0, 24.0, 76.0, 76.0]));
        let outside = [PromptPoint { x: 1.0, y: 1.0, label: 1 }];
        assert!(
            build_segment_body(
                image.into(),
                &outside,
                Some([40.0, 40.0, 60.0, 60.0]),
                true,
                100,
                100
            )
            .is_err()
        );
        assert!(build_segment_body(image.into(), &positive, None, true, 100, 100).is_err());
    }

    #[test]
    fn patch_request_validates_method_prompt_and_seed() {
        let layer = "data:image/png;base64,AAAA";
        let mask = "data:image/png;base64,AAAA";
        assert!(build_patch_body(layer.into(), mask.into(), "face", "auto", None, "修复", 19).is_ok());
        assert!(build_patch_body(layer.into(), mask.into(), "face", "magic", None, "", 19).is_err());
        assert!(build_patch_body(layer.into(), mask.into(), "face", "auto", None, &"a".repeat(601), 19).is_err());
        assert!(build_patch_body(layer.into(), mask.into(), "face", "auto", None, "", 2_147_483_648).is_err());
    }

    #[test]
    fn mask_png_roundtrip_and_patch_application_only_touch_selection() {
        let mask = vec![1, 0, 1, 0, 0, 1];
        let encoded = encode_mask_png(&mask, 3, 2).unwrap();
        let decoded = api::decode_png_data_url(&encoded).unwrap();
        assert_eq!(decoded.dimensions(), (3, 2));
        assert_eq!(decoded.get_pixel(0, 0).0[0], 255);
        assert_eq!(decoded.get_pixel(1, 0).0[0], 0);

        let base = RgbaImage::from_pixel(3, 2, Rgba([10, 10, 10, 255]));
        let patch = RgbaImage::from_pixel(3, 2, Rgba([200, 100, 50, 255]));
        let merged = apply_patch_pixels(&base, &mask, &patch).unwrap();
        assert_eq!(merged.get_pixel(0, 0), &Rgba([200, 100, 50, 255]));
        assert_eq!(merged.get_pixel(1, 0), &Rgba([10, 10, 10, 255]));
        assert_eq!(merged.get_pixel(2, 1), &Rgba([200, 100, 50, 255]));

        let source = RgbaImage::from_pixel(3, 2, Rgba([9, 8, 7, 255]));
        let extracted = extract_from_source(&source, &mask, 3, 2);
        assert_eq!(extracted.get_pixel(0, 0), &Rgba([9, 8, 7, 255]));
        assert_eq!(extracted.get_pixel(1, 0), &Rgba([0, 0, 0, 0]));
        let filled = fill_from_source(&base, &source, &mask);
        assert_eq!(filled.get_pixel(0, 0), &Rgba([9, 8, 7, 255]));
        assert_eq!(filled.get_pixel(1, 0), &Rgba([10, 10, 10, 255]));
    }

    #[test]
    fn repair_follows_layer_identity_and_rejects_stale_pixels() {
        let base = RgbaImage::from_pixel(2, 2, Rgba([20, 40, 60, 255]));
        let mut document = inference::Segmentation {
            image: base.clone(),
            model_name: "test".into(),
            layers: Vec::new(),
            evidence: Default::default(),
        };
        assert!(document.insert_layer_image(0, "hair".into(), base.clone()));
        let panel = Panel::open(0, document.layers[0].id.clone(), "hair".into(), base.clone(), None);
        assert!(document.insert_layer_image(0, "other".into(), base));
        assert_eq!(panel.resolve_target(&document), Some(1));
        assert!(document.replace_layer_image(1, RgbaImage::new(2, 2)));
        assert_eq!(panel.resolve_target(&document), None);
        document.layers.remove(1);
        assert_eq!(panel.resolve_target(&document), None);
    }

    #[test]
    fn validates_compact_patches_and_only_overlays_selected_review_pixels() {
        let base = RgbaImage::from_pixel(4, 3, Rgba([40, 60, 80, 0]));
        let patch = api::png_data_url(&RgbaImage::from_pixel(2, 1, Rgba([255, 0, 0, 255]))).unwrap();
        let reply = |x| serde_json::from_value(serde_json::json!({
            "png": patch, "compact": true, "risk_png": patch, "rect": [x, 1, 2, 1]
        })).unwrap();
        let mut mask = [0; 12];
        mask[5] = 1;
        let proposal = decode_proposal(reply(1), &base, &mask).unwrap();
        assert_eq!(proposal.review, vec![5]);
        assert_eq!(proposal.image.get_pixel(1, 1), &Rgba([255, 0, 0, 255]));
        assert_eq!(proposal.image.get_pixel(2, 1), base.get_pixel(2, 1));
        assert!(decode_proposal(reply(2), &base, &mask).is_err());
        assert!(decode_proposal(reply(3), &base, &mask).is_err());
    }

    #[test]
    fn runs_segment_and_patch_against_mock_http() {
        let listener = TcpListener::bind(("127.0.0.1", 0)).unwrap();
        let port = listener.local_addr().unwrap().port();
        let mask_png = api::png_data_url(&RgbaImage::from_pixel(2, 2, Rgba([255, 255, 255, 255]))).unwrap();
        let patch_png = api::png_data_url(&RgbaImage::from_pixel(2, 2, Rgba([200, 50, 20, 255]))).unwrap();
        let server = std::thread::spawn(move || {
            for index in 0..2 {
                let (mut stream, _) = listener.accept().unwrap();
                // Headers and the JSON payload can arrive in different reads.
                // Closing with unread bytes can reset the socket on Windows.
                use std::io::{BufRead, BufReader};
                stream.set_read_timeout(Some(std::time::Duration::from_secs(5))).unwrap();
                let mut reader = BufReader::new(&stream);
                let mut size = None;
                loop {
                    let mut header = String::new();
                    assert!(reader.read_line(&mut header).unwrap() > 0);
                    if header == "\r\n" { break; }
                    if let Some((key, value)) = header.split_once(':')
                        && key.eq_ignore_ascii_case("content-length")
                    {
                        size = Some(value.trim().parse::<usize>().unwrap());
                    }
                }
                let mut payload = vec![0u8; size.unwrap()];
                reader.read_exact(&mut payload).unwrap();
                assert!(serde_json::from_slice::<serde_json::Value>(&payload).unwrap().is_object());
                let body = if index == 0 {
                    serde_json::json!({"data":{"candidates":[{"id":0,"mask":mask_png,"predicted_iou":0.9,"pixels":4}],"performance":{"wall_seconds":0.1}}})
                } else {
                    serde_json::json!({"data":{"png":patch_png,"method":"classical","pixels":4,"score":0.8,"seed":19}})
                };
                let text = body.to_string();
                let response = format!(
                    "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{}",
                    text.len(),
                    text
                );
                let _ = stream.write_all(response.as_bytes());
            }
        });
        let body = build_segment_body(
            "data:image/png;base64,AAAA".into(),
            &[PromptPoint { x: 1.0, y: 1.0, label: 1 }],
            None,
            false,
            2,
            2,
        )
        .unwrap();
        let candidates = run_segment(port, &body, (2, 2)).unwrap();
        assert_eq!(candidates.len(), 1);
        assert_eq!(candidates[0].pixels, 4);
        assert_eq!(candidates[0].mask, vec![1, 1, 1, 1]);

        let mask = vec![1, 0, 1, 0];
        let base = RgbaImage::from_pixel(2, 2, Rgba([10, 20, 30, 255]));
        let patch_body = build_patch_body(
            "data:image/png;base64,AAAA".into(),
            "data:image/png;base64,BBBB".into(),
            "face",
            "auto",
            None,
            "",
            19,
        )
        .unwrap();
        let (proposal, message) = run_patch(port, &patch_body, base, &mask, 2, 2).unwrap();
        let proposal = &proposal[0];
        assert!(message.contains("1 张候选"));
        assert!(proposal.label.contains("classical"));
        assert_eq!(proposal.image.get_pixel(0, 0), &Rgba([200, 50, 20, 255]));
        assert_eq!(proposal.image.get_pixel(1, 0), &Rgba([10, 20, 30, 255]));
        server.join().unwrap();
    }
}
