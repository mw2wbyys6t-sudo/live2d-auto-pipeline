use std::{collections::VecDeque, path::Path};

use eframe::egui::{self, Color32, Pos2, Rect, Sense, Stroke, Vec2};
use image::{Pixel, Rgba, RgbaImage};

#[derive(Clone, Copy, PartialEq, Eq)]
enum Tool {
    Brush,
    Eraser,
    Eyedropper,
    MagicWand,
    Lasso,
    Move,
    Crop,
}

#[derive(Clone)]
struct Frame {
    pixels: RgbaImage,
    selection: Vec<Pos2>,
    wand_mask: Option<Vec<u8>>,
}

pub struct Editor {
    frame: Frame,
    undo: Vec<Frame>,
    redo: Vec<Frame>,
    tool: Tool,
    color: Color32,
    width: f32,
    hardness: f32,
    alpha_lock: bool,
    wand_tolerance: u8,
    target_layer: Option<(usize, String)>,
    start: Option<Pos2>,
    previous: Pos2,
    before: Option<Frame>,
    texture: Option<egui::TextureHandle>,
    dirty: bool,
}

impl Editor {
    pub fn new(path: &Path) -> Result<Self, Box<dyn std::error::Error>> {
        let pixels = crate::inference::open_image(path)?.into_rgba8();
        Ok(Self::from_rgba(pixels, None))
    }

    pub fn from_rgba(pixels: RgbaImage, target_layer: Option<(usize, String)>) -> Self {
        Self {
            frame: Frame {
                pixels,
                selection: Vec::new(),
                wand_mask: None,
            },
            undo: Vec::new(),
            redo: Vec::new(),
            tool: Tool::Brush,
            color: Color32::from_rgb(94, 234, 212),
            width: 14.0,
            hardness: 0.72,
            alpha_lock: target_layer.is_some(),
            wand_tolerance: 26,
            target_layer,
            start: None,
            previous: Pos2::ZERO,
            before: None,
            texture: None,
            dirty: true,
        }
    }

    pub fn target_layer_index(&self) -> Option<usize> {
        self.target_layer.as_ref().map(|(idx, _)| *idx)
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

    fn pixel_selected(&self, x: u32, y: u32) -> bool {
        let w = self.frame.pixels.width() as usize;
        if let Some(mask) = &self.frame.wand_mask {
            let idx = (y as usize) * w + (x as usize);
            if mask.get(idx).copied().unwrap_or(0) == 0 {
                return false;
            }
        }
        contains(
            &self.frame.selection,
            egui::pos2(x as f32 + 0.5, y as f32 + 0.5),
        )
    }

    fn pick_color(&mut self, point: Pos2) {
        let (w, h) = self.frame.pixels.dimensions();
        if w == 0 || h == 0 {
            return;
        }
        let x = (point.x.floor() as u32).min(w - 1);
        let y = (point.y.floor() as u32).min(h - 1);
        let px = self.frame.pixels.get_pixel(x, y).0;
        if px[3] > 0 {
            self.color = Color32::from_rgba_unmultiplied(px[0], px[1], px[2], 255);
        }
    }

    fn run_magic_wand(&mut self, point: Pos2) {
        let (w, h) = self.frame.pixels.dimensions();
        if w == 0 || h == 0 {
            return;
        }
        let sx = (point.x.floor() as u32).min(w - 1);
        let sy = (point.y.floor() as u32).min(h - 1);
        let seed = self.frame.pixels.get_pixel(sx, sy).0;
        let tol = i32::from(self.wand_tolerance);
        let mut mask = vec![0u8; (w as usize) * (h as usize)];
        let mut queue = VecDeque::new();
        queue.push_back((sx, sy));
        mask[(sy as usize) * (w as usize) + (sx as usize)] = 1;
        while let Some((x, y)) = queue.pop_front() {
            for (nx, ny) in [
                (x.wrapping_sub(1), y),
                (x + 1, y),
                (x, y.wrapping_sub(1)),
                (x, y + 1),
            ] {
                if nx >= w || ny >= h {
                    continue;
                }
                let idx = (ny as usize) * (w as usize) + (nx as usize);
                if mask[idx] != 0 {
                    continue;
                }
                let p = self.frame.pixels.get_pixel(nx, ny).0;
                let diff = (i32::from(p[0]) - i32::from(seed[0]))
                    .abs()
                    .max((i32::from(p[1]) - i32::from(seed[1])).abs())
                    .max((i32::from(p[2]) - i32::from(seed[2])).abs())
                    .max((i32::from(p[3]) - i32::from(seed[3])).abs());
                if diff <= tol {
                    mask[idx] = 1;
                    queue.push_back((nx, ny));
                }
            }
        }
        self.frame.wand_mask = Some(mask);
        self.dirty = true;
    }

    fn erase_selected(&mut self) {
        if self.frame.wand_mask.is_none() && self.frame.selection.len() < 3 {
            return;
        }
        self.push_undo(self.frame.clone());
        let (w, h) = self.frame.pixels.dimensions();
        for y in 0..h {
            for x in 0..w {
                if self.pixel_selected(x, y) {
                    *self.frame.pixels.get_pixel_mut(x, y) = Rgba([0, 0, 0, 0]);
                }
            }
        }
        self.dirty = true;
    }

    fn mark(&mut self, a: Pos2, b: Pos2) {
        let radius = (self.width * 0.5).max(0.5);
        let delta = b - a;
        let (width, height) = self.frame.pixels.dimensions();
        let x0 = (a.x.min(b.x) - radius).floor().max(0.0) as u32;
        let y0 = (a.y.min(b.y) - radius).floor().max(0.0) as u32;
        let x1 = ((a.x.max(b.x) + radius).ceil() as u32).min(width);
        let y1 = ((a.y.max(b.y) + radius).ceil() as u32).min(height);
        let hard = self.hardness.clamp(0.05, 1.0);
        let brush_rgba = self.color.to_srgba_unmultiplied();
        for y in y0..y1 {
            for x in x0..x1 {
                let point = egui::pos2(x as f32 + 0.5, y as f32 + 0.5);
                let t = if delta.length_sq() == 0.0 {
                    0.0
                } else {
                    ((point - a).dot(delta) / delta.length_sq()).clamp(0.0, 1.0)
                };
                let dist = point.distance(a + delta * t);
                if dist > radius || !self.pixel_selected(x, y) {
                    continue;
                }
                let norm = dist / radius;
                let falloff = if norm <= hard {
                    1.0
                } else {
                    let s = ((1.0 - norm) / (1.0 - hard).max(0.001)).clamp(0.0, 1.0);
                    s * s * (3.0 - 2.0 * s)
                };
                let pixel = self.frame.pixels.get_pixel_mut(x, y);
                if self.tool == Tool::Eraser {
                    let keep = (1.0 - falloff).clamp(0.0, 1.0);
                    pixel.0[3] = (f32::from(pixel.0[3]) * keep).round() as u8;
                    if pixel.0[3] == 0 {
                        *pixel = Rgba([0, 0, 0, 0]);
                    }
                } else {
                    if self.alpha_lock && pixel.0[3] == 0 {
                        continue;
                    }
                    let orig_a = pixel.0[3];
                    let stroke_a = (f32::from(brush_rgba[3]) * falloff).round() as u8;
                    pixel.blend(&Rgba([brush_rgba[0], brush_rgba[1], brush_rgba[2], stroke_a]));
                    if self.alpha_lock {
                        pixel.0[3] = orig_a;
                    }
                }
            }
        }
        self.dirty = true;
    }

    fn begin(&mut self, point: Pos2) {
        if self.tool == Tool::Eyedropper {
            self.pick_color(point);
            return;
        }
        self.before = Some(self.frame.clone());
        self.start = Some(point);
        self.previous = point;
        match self.tool {
            Tool::Brush | Tool::Eraser => self.mark(point, point),
            Tool::MagicWand => self.run_magic_wand(point),
            Tool::Lasso | Tool::Crop => {
                self.frame.wand_mask = None;
                self.frame.selection = vec![point];
            }
            Tool::Move | Tool::Eyedropper => {}
        }
    }

    fn step(&mut self, point: Pos2) {
        if self.tool == Tool::Eyedropper {
            self.pick_color(point);
            return;
        }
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
            Tool::MagicWand | Tool::Eyedropper => {}
        }
        self.previous = point;
    }

    fn reposition(&mut self, dx: i64, dy: i64) {
        let Some(before) = &self.before else { return };
        let mut updated = before.pixels.clone();
        let (w, h) = before.pixels.dimensions();
        let is_selected = |x, y| {
            if let Some(mask) = &before.wand_mask {
                let idx = (y as usize) * (w as usize) + (x as usize);
                if mask.get(idx).copied().unwrap_or(0) == 0 {
                    return false;
                }
            }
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

    pub fn select_subject(pixels:RgbaImage)->Self {
        let mut editor=Self::from_rgba(pixels,None);
        editor.tool=Tool::Lasso;
        editor
    }

    /// Convert a closed lasso into scan-line intervals. Unlike testing every
    /// pixel against every edge, this stays practical on large portraits.
    fn keep_selected(&mut self) {
        if self.frame.wand_mask.is_none() && self.frame.selection.len()<3{return}
        self.push_undo(self.frame.clone());
        let points=&self.frame.selection;
        let mut ends=Vec::new();
        let w=self.frame.pixels.width() as usize;
        for (j,row) in self.frame.pixels.rows_mut().enumerate(){
            let y=j as f32+0.5;
            ends.clear();
            if points.len()>=3{
                for (a,b) in points.iter().zip(points.iter().cycle().skip(1)){
                    if (a.y>y)!=(b.y>y){ends.push(a.x+(b.x-a.x)*(y-a.y)/(b.y-a.y));}
                }
                ends.sort_by(f32::total_cmp);
            }
            let mut count=0;
            for (x,px) in row.enumerate(){
                while count<ends.len() && ends[count]<=x as f32+0.5{ count+=1; }
                if (points.len()>=3&&count%2==0) || self.frame.wand_mask.as_ref()
                    .is_some_and(|mask|mask.get(j*w+x).copied().unwrap_or(0)==0){
                    *px=Rgba([0;4]);
                }
            }
        }
        self.frame.selection.clear();
        self.frame.wand_mask=None;
        self.dirty=true;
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
                    wand_mask: None,
                },
            );
            self.push_undo(old);
            self.dirty = true;
        }
    }

    pub fn show(&mut self, ui: &mut egui::Ui) -> Outcome {
        let mut outcome = Outcome::Editing;
        crate::theme::floating_pill_frame().show(ui, |ui| {
            ui.add_enabled_ui(self.start.is_none(), |ui| {
                ui.horizontal_wrapped(|ui| {
                    if let Some((_, name)) = &self.target_layer {
                        crate::theme::badge(
                            ui,
                            &format!("单层精修: {name}"),
                            crate::theme::accent_gold(),
                            crate::theme::accent_gold_bg(),
                        );
                    }
                    for (tool, name) in [
                        (Tool::Brush, "画笔"),
                        (Tool::Eraser, "橡皮"),
                        (Tool::Eyedropper, "吸管"),
                        (Tool::MagicWand, "魔棒"),
                        (Tool::Lasso, "套索"),
                        (Tool::Move, "移动"),
                        (Tool::Crop, "裁剪"),
                    ] {
                        ui.selectable_value(&mut self.tool, tool, name);
                    }
                    ui.separator();
                    ui.color_edit_button_srgba(&mut self.color);
                    ui.scope(|ui| {
                        ui.spacing_mut().slider_width = 76.0;
                        ui.add(egui::Slider::new(&mut self.width, 1.0..=100.0).text("笔宽"));
                        ui.add(
                            egui::Slider::new(&mut self.hardness, 0.05..=1.0)
                                .text("硬度")
                                .custom_formatter(|v, _| format!("{:.0}%", v * 100.0)),
                        );
                    });
                    ui.checkbox(&mut self.alpha_lock, "Alpha锁")
                        .on_hover_text("Photoshop 透明像素锁定：绘制不溢出当前部件边缘");
                    if self.tool == Tool::MagicWand {
                        ui.scope(|ui| {
                            ui.spacing_mut().slider_width = 64.0;
                            ui.add(
                                egui::Slider::new(&mut self.wand_tolerance, 0..=96).text("容差"),
                            );
                        });
                    }
                    ui.separator();
                    if ui
                        .add_enabled(
                            !self.undo.is_empty(),
                            egui::Button::new(format!("撤销 ({})", self.undo.len())).small(),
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
                            egui::Button::new(format!("重做 ({})", self.redo.len())).small(),
                        )
                        .clicked()
                        && let Some(frame) = self.redo.pop()
                    {
                        self.undo.push(std::mem::replace(&mut self.frame, frame));
                        self.dirty = true;
                    }
                    let has_sel = !self.frame.selection.is_empty() || self.frame.wand_mask.is_some();
                    if has_sel && ui.small_button("只保留选区").on_hover_text("保留圈内人物，圈外改为透明，可撤销").clicked(){
                        self.keep_selected();
                    }
                    if ui
                        .add_enabled(has_sel, egui::Button::new("清除选区像素").small())
                        .clicked()
                    {
                        self.erase_selected();
                    }
                    if ui
                        .add_enabled(has_sel, egui::Button::new("取消选区").small())
                        .clicked()
                    {
                        self.push_undo(self.frame.clone());
                        self.frame.selection.clear();
                        self.frame.wand_mask = None;
                        self.dirty = true;
                    }
                    if self.target_layer.is_none()
                        && ui
                            .add_enabled(
                                self.frame.selection.len() >= 3,
                                egui::Button::new("裁剪到选区").small(),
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
                    Tool::Brush => "软边画笔绘制（支持透明像素 Alpha 锁）· Esc 取消当前笔触",
                    Tool::Eraser => "羽化橡皮平滑擦除边缘白边 · Esc 取消当前笔触",
                    Tool::Eyedropper => "点击画面任意位置吸取角色原色",
                    Tool::MagicWand => "点击杂色/背景一键连续选区，可调容差并点「清除选区像素」去底",
                    Tool::Lasso => "沿人物轮廓拖动，再点「只保留选区」。应用后可继续拆分。",
                    Tool::Move => "拖拽微调图层或选区内像素位置",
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
            let mut composed = self.frame.pixels.clone();
            if let Some(mask) = &self.frame.wand_mask {
                let (w, h) = composed.dimensions();
                for y in 0..h {
                    for x in 0..w {
                        if mask[(y as usize) * (w as usize) + (x as usize)] != 0 {
                            let px = composed.get_pixel_mut(x, y);
                            px.blend(&Rgba([94, 234, 212, 85]));
                        }
                    }
                }
            }
            let preview = image::imageops::thumbnail(
                &composed,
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

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn isolate_subject_matches_polygon_and_preserves_antialias_and_undo() {
        let img=RgbaImage::from_pixel(12,10,Rgba([6,7,44,128]));
        let mut ed=Editor::select_subject(img.clone());
        let shape=vec![egui::pos2(1.,2.),egui::pos2(9.,1.),egui::pos2(4.,5.),egui::pos2(8.,9.),egui::pos2(1.,8.)];
        ed.frame.selection=shape.clone();
        ed.keep_selected();
        for (x,y,p) in ed.png().enumerate_pixels(){
            assert_eq!(p[3],if contains(&shape,egui::pos2(x as f32+0.5,y as f32+0.5)){128}else{0});
        }
        assert_eq!(ed.undo.pop().unwrap().pixels,img);
    }
    #[test]
    fn alpha_lock_eyedropper_and_magic_wand_work() {
        let mut img = RgbaImage::from_pixel(8, 8, Rgba([0, 0, 0, 0]));
        for y in 2..6 {
            for x in 2..6 {
                img.put_pixel(x, y, Rgba([220, 40, 80, 255]));
            }
        }
        let mut ed = Editor::from_rgba(img, Some((0, "face".into())));
        assert!(ed.alpha_lock);
        ed.color = Color32::from_rgb(20, 220, 180);
        ed.width = 6.0;
        ed.mark(egui::pos2(1.0, 1.0), egui::pos2(3.0, 3.0));
        // Transparent pixel outside shape must remain untouched under alpha lock
        assert_eq!(ed.png().get_pixel(0, 0).0[3], 0);
        // Opaque pixel inside shape gets painted
        assert!(ed.png().get_pixel(3, 3).0[1] > 150);

        // Eyedropper samples painted pixel color
        ed.pick_color(egui::pos2(3.0, 3.0));
        assert!(ed.color.g() > 150);

        // Magic wand selects contiguous transparent background cleanly
        ed.run_magic_wand(egui::pos2(0.0, 0.0));
        let mask = ed.frame.wand_mask.as_ref().expect("wand mask");
        assert_eq!(mask[0], 1);
        assert_eq!(mask[3 * 8 + 3], 0);
    }
}
