use eframe::egui::{self, Color32, Pos2, Rect, Sense, Stroke, Vec2};
use image::{Pixel, Rgba, RgbaImage};
use std::path::Path;

#[derive(Clone, Copy, PartialEq)]
enum Tool {
    Brush,
    Eraser,
    Lasso,
    Move,
    Crop,
}

#[derive(Clone)]
struct Frame {
    pixels: RgbaImage,
    selection: Vec<Pos2>,
}

pub struct Editor {
    frame: Frame,
    undo: Vec<Frame>,
    redo: Vec<Frame>,
    tool: Tool,
    color: Color32,
    width: f32,
    start: Option<Pos2>,
    previous: Pos2,
    before: Option<Frame>,
    texture: Option<egui::TextureHandle>,
    dirty: bool,
}

impl Editor {
    pub fn new(path: &Path) -> Result<Self, Box<dyn std::error::Error>> {
        let pixels = crate::inference::open_image(path)?.into_rgba8();
        Ok(Self {
            frame: Frame {
                pixels,
                selection: Vec::new(),
            },
            undo: Vec::new(),
            redo: Vec::new(),
            tool: Tool::Brush,
            color: Color32::from_rgb(244, 136, 173),
            width: 12.0,
            start: None,
            previous: Pos2::ZERO,
            before: None,
            texture: None,
            dirty: true,
        })
    }

    pub fn png(&self) -> &RgbaImage {
        &self.frame.pixels
    }

    fn push_undo(&mut self, frame: Frame) {
        self.redo.clear();
        self.undo.push(frame);
        while self.undo.len() > 1
            && (self.undo.len() > 30
                || self
                    .undo
                    .iter()
                    .map(|frame| frame.pixels.as_raw().len())
                    .sum::<usize>()
                    > 128 * 1024 * 1024)
        {
            self.undo.remove(0);
        }
    }

    fn mark(&mut self, a: Pos2, b: Pos2) {
        let radius = self.width * 0.5;
        let delta = b - a;
        let (width, height) = self.frame.pixels.dimensions();
        let x0 = (a.x.min(b.x) - radius).floor().max(0.0) as u32;
        let y0 = (a.y.min(b.y) - radius).floor().max(0.0) as u32;
        let x1 = ((a.x.max(b.x) + radius).ceil() as u32).min(width);
        let y1 = ((a.y.max(b.y) + radius).ceil() as u32).min(height);
        for y in y0..y1 {
            for x in x0..x1 {
                let point = egui::pos2(x as f32 + 0.5, y as f32 + 0.5);
                let t = if delta.length_sq() == 0.0 {
                    0.0
                } else {
                    ((point - a).dot(delta) / delta.length_sq()).clamp(0.0, 1.0)
                };
                if point.distance_sq(a + delta * t) <= radius * radius
                    && contains(&self.frame.selection, point)
                {
                    let pixel = self.frame.pixels.get_pixel_mut(x, y);
                    if self.tool == Tool::Eraser {
                        *pixel = Rgba([0, 0, 0, 0]);
                    } else {
                        pixel.blend(&Rgba(self.color.to_srgba_unmultiplied()));
                    }
                }
            }
        }
        self.dirty = true;
    }

    fn begin(&mut self, point: Pos2) {
        self.before = Some(self.frame.clone());
        self.start = Some(point);
        self.previous = point;
        match self.tool {
            Tool::Brush | Tool::Eraser => self.mark(point, point),
            Tool::Lasso | Tool::Crop => self.frame.selection = vec![point],
            Tool::Move => {}
        }
    }

    fn step(&mut self, point: Pos2) {
        let Some(start) = self.start else { return };
        match self.tool {
            Tool::Brush | Tool::Eraser => self.mark(self.previous, point),
            Tool::Lasso => self.frame.selection.push(point),
            Tool::Crop => {
                self.frame.selection = vec![
                    start,
                    egui::pos2(point.x, start.y),
                    point,
                    egui::pos2(start.x, point.y),
                ]
            }
            Tool::Move => {
                self.reposition(
                    (point.x - start.x).round() as i64,
                    (point.y - start.y).round() as i64,
                );
            }
        }
        self.previous = point;
    }

    fn reposition(&mut self, dx: i64, dy: i64) {
        let Some(before) = &self.before else { return };
        let mut updated = before.pixels.clone();
        let (w, h) = before.pixels.dimensions();
        let is_selected = |x, y| {
            contains(
                &before.selection,
                egui::pos2(x as f32 + 0.5, y as f32 + 0.5),
            )
        };
        for (x, y, pixel) in updated.enumerate_pixels_mut() {
            if is_selected(x, y) {
                *pixel = Rgba([0, 0, 0, 0]);
            }
        }
        for (x, y, pixel) in before.pixels.enumerate_pixels() {
            let (nx, ny) = (i64::from(x) + dx, i64::from(y) + dy);
            if nx >= 0 && ny >= 0 && nx < i64::from(w) && ny < i64::from(h) && is_selected(x, y) {
                updated.get_pixel_mut(nx as u32, ny as u32).blend(pixel);
            }
        }
        self.frame.pixels = updated;
        self.frame.selection = before
            .selection
            .iter()
            .map(|p| *p + egui::vec2(dx as f32, dy as f32))
            .collect();
        self.dirty = true;
    }

    fn finish(&mut self, cancel: bool) {
        self.start = None;
        if let Some(before) = self.before.take() {
            if cancel {
                self.frame = before;
                self.dirty = true;
            } else {
                if self.frame.selection.len() < 3 {
                    self.frame.selection.clear();
                }
                self.push_undo(before);
            }
        }
    }

    fn crop(&mut self) {
        let bounds = Rect::from_points(&self.frame.selection);
        let x = bounds.left().floor().max(0.0) as u32;
        let y = bounds.top().floor().max(0.0) as u32;
        let right = (bounds.right().ceil() as u32).min(self.frame.pixels.width());
        let bottom = (bounds.bottom().ceil() as u32).min(self.frame.pixels.height());
        if x < right && y < bottom {
            let pixels = image::imageops::crop_imm(&self.frame.pixels, x, y, right - x, bottom - y)
                .to_image();
            let old = std::mem::replace(
                &mut self.frame,
                Frame {
                    pixels,
                    selection: Vec::new(),
                },
            );
            self.push_undo(old);
            self.dirty = true;
        }
    }

    pub fn show(&mut self, ui: &mut egui::Ui) -> Outcome {
        let mut outcome = Outcome::Editing;
        crate::theme::card_frame().show(ui, |ui| {
            ui.add_enabled_ui(self.start.is_none(), |ui| {
                ui.horizontal_wrapped(|ui| {
                    for (tool, name) in [
                        (Tool::Brush, "画笔"),
                        (Tool::Eraser, "橡皮"),
                        (Tool::Lasso, "套索"),
                        (Tool::Move, "移动"),
                        (Tool::Crop, "裁剪"),
                    ] {
                        ui.selectable_value(&mut self.tool, tool, name);
                    }
                    ui.separator();
                    ui.color_edit_button_srgba(&mut self.color);
                    ui.add(egui::Slider::new(&mut self.width, 1.0..=100.0).text("笔宽"));
                    ui.separator();
                    if ui
                        .add_enabled(
                            !self.undo.is_empty(),
                            egui::Button::new(format!("撤销 ({})", self.undo.len())),
                        )
                        .clicked()
                        && let Some(frame) = self.undo.pop()
                    {
                        self.redo.push(std::mem::replace(&mut self.frame, frame));
                        self.dirty = true;
                    }
                    if ui
                        .add_enabled(
                            !self.redo.is_empty(),
                            egui::Button::new(format!("重做 ({})", self.redo.len())),
                        )
                        .clicked()
                        && let Some(frame) = self.redo.pop()
                    {
                        self.undo.push(std::mem::replace(&mut self.frame, frame));
                        self.dirty = true;
                    }
                    if ui
                        .add_enabled(
                            !self.frame.selection.is_empty(),
                            egui::Button::new("取消选区"),
                        )
                        .clicked()
                    {
                        self.push_undo(self.frame.clone());
                        self.frame.selection.clear();
                    }
                    if ui
                        .add_enabled(
                            self.frame.selection.len() >= 3,
                            egui::Button::new("裁剪到选区"),
                        )
                        .clicked()
                    {
                        self.crop();
                    }
                    ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                        if ui.add(crate::theme::primary_button("应用修改")).clicked() {
                            outcome = Outcome::Apply;
                        }
                        if ui.button("取消").clicked() {
                            outcome = Outcome::Cancel;
                        }
                    });
                });
                let hint = match self.tool {
                    Tool::Brush => "在画布拖拽绘制 · Esc 取消当前笔触",
                    Tool::Eraser => "在画布拖拽擦除为透明 · Esc 取消当前笔触",
                    Tool::Lasso => "点击或拖拽绘制套索选区，完成后可裁剪或限制笔刷范围",
                    Tool::Move => "拖拽移动整图或选区内像素",
                    Tool::Crop => "拖拽框选矩形区域进行裁剪",
                };
                ui.label(
                    egui::RichText::new(hint)
                        .size(11.0)
                        .color(crate::theme::text_muted()),
                );
            });
        });
        ui.add_space(6.0);
        let size = egui::vec2(
            self.frame.pixels.width() as f32,
            self.frame.pixels.height() as f32,
        );
        let space = ui.available_size();
        let scale = (space.x / size.x).min(space.y / size.y).max(0.001);
        let (area, _) = ui.allocate_exact_size(space, Sense::hover());
        let rect = Rect::from_center_size(area.center(), size * scale);
        let response = ui.interact(rect, ui.id().with("paint-canvas"), Sense::click_and_drag());
        if let Some(pointer) = response.interact_pointer_pos() {
            let point = Pos2::ZERO + ((pointer - rect.min) / scale).clamp(Vec2::ZERO, size);
            if response.clicked() || response.drag_started() {
                self.begin(point);
            }
            if response.dragged() {
                self.step(point);
            }
            if response.clicked() {
                self.finish(false);
            }
        }
        if response.drag_stopped() {
            self.finish(false);
        }
        if self.start.is_some() && ui.input(|input| input.key_pressed(egui::Key::Escape)) {
            self.finish(true);
        }
        if self.dirty {
            let preview = image::imageops::thumbnail(
                &self.frame.pixels,
                size.x.min(1600.0) as u32,
                size.y.min(1600.0) as u32,
            );
            self.texture = Some(crate::load_texture(ui.ctx(), "paint-preview", &preview));
            self.dirty = false;
        }
        if let Some(texture) = &self.texture {
            let painter = ui.painter().with_clip_rect(rect);
            crate::theme::draw_checkerboard(&painter, rect, 12.0);
            painter.image(
                texture.id(),
                rect,
                Rect::from_min_max(Pos2::ZERO, egui::pos2(1.0, 1.0)),
                Color32::WHITE,
            );
        }
        let mut outline: Vec<_> = self
            .frame
            .selection
            .iter()
            .map(|p| rect.min + p.to_vec2() * scale)
            .collect();
        if outline.len() >= 2 {
            outline.push(outline[0]);
            ui.painter().with_clip_rect(rect).add(egui::Shape::line(
                outline,
                Stroke::new(1.5_f32, crate::theme::accent_coral()),
            ));
        }
        outcome
    }
}

pub enum Outcome {
    Editing,
    Apply,
    Cancel,
}

fn contains(selection: &[Pos2], point: Pos2) -> bool {
    if selection.len() < 3 {
        return true;
    }
    let mut inside = false;
    for (a, b) in selection.iter().zip(selection.iter().cycle().skip(1)) {
        if (a.y > point.y) != (b.y > point.y)
            && point.x < (b.x - a.x) * (point.y - a.y) / (b.y - a.y) + a.x
        {
            inside = !inside;
        }
    }
    inside
}
