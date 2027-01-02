//! Preview a small repair without replacing the drawing, project or rig.
use crate::{
    LayerFilter, LayerViewMode, Studio,
    inference::{
        Segmentation,
        local::{Change, Request},
    },
    layer_ir::part_title,
    load_texture, theme,
};
use eframe::egui::{self, Color32, Id, Modal, TextureHandle};
use image::{RgbaImage, imageops};
use std::sync::{Arc, Weak, mpsc};

pub(crate) struct Panel {
    source: Weak<Segmentation>,
    index: usize,
    revision: u64,
    title: String,
    crop: [u32; 4],
    base: TextureHandle,
    preview: Option<TextureHandle>,
    amount: u8,
    extend: bool,
    seed: Option<[u32; 2]>,
    worker: Option<mpsc::Receiver<Result<Change, &'static str>>>,
    result: Option<Change>,
    note: String,
}

fn texture(ctx: &egui::Context, pixels: &RgbaImage, [x, y, w, h]: [u32; 4]) -> TextureHandle {
    let crop = imageops::crop_imm(pixels, x, y, w, h).to_image();
    let render = if w.max(h) > 1500 {
        imageops::thumbnail(
            &crop,
            (1500 * w / w.max(h)).max(1),
            (1500 * h / w.max(h)).max(1),
        )
    } else {
        crop
    };
    load_texture(ctx, "local-crop", &render)
}

impl Studio {
    pub(crate) fn open_local_part(&mut self, ctx: &egui::Context) {
        if self.role_busy() {
            return;
        }
        let (Some(doc), Some(index)) = (&self.segmentation, self.selected_layer) else {
            return;
        };
        let Some(part) = doc.layers.get(index) else {
            return;
        };
        if part.locked {
            self.status = "请先解锁当前部件".into();
            return;
        }
        let (w, h) = doc.image.dimensions();
        if u64::from(w) * u64::from(h) > 12 * 1024 * 1024 {
            self.error = Some("当前画布过大，请先导出备份并缩小画布".into());
            return;
        }
        let art = doc.layer_image(index);
        let (mut l, mut t, mut r, mut b) = (w, h, 0, 0);
        for (x, y, p) in art.enumerate_pixels() {
            if p[3] > 0 {
                l = l.min(x);
                t = t.min(y);
                r = r.max(x);
                b = b.max(y);
            }
        }
        if l > r || t > b {
            self.status = "空部件没有可用的像素".into();
            return;
        }
        let x = l.saturating_sub(40);
        let y = t.saturating_sub(40);
        let crop = [x, y, (r + 41).min(w) - x, (b + 41).min(h) - y];
        self.split_mode = false;
        self.split_drag = None;
        self.local_part = Some(Panel {
            source: Arc::downgrade(doc),
            index,
            revision: self.pipeline.layer_revision,
            title: part_title(&part.name),
            crop,
            base: texture(ctx, &art, crop),
            preview: None,
            amount: 32,
            extend: false,
            seed: None,
            worker: None,
            result: None,
            note: String::new(),
        });
    }

    pub(crate) fn draw_local_part(&mut self, ctx: &egui::Context) {
        let Some(mut panel) = self.local_part.take() else {
            return;
        };
        if self.characters.close_warning.is_some() {
            self.local_part = Some(panel);
            return;
        }
        let Some(doc) = self.segmentation.as_ref() else {
            return;
        };
        if !Weak::ptr_eq(&panel.source, &Arc::downgrade(doc))
            || self.pipeline.layer_revision != panel.revision
            || self.selected_layer != Some(panel.index)
            || self.job.is_some()
            || self.pipeline.is_building()
        {
            self.status = "当前部件已变化，未应用预览".into();
            return;
        }
        let mut apply = false;
        let mut cancel = false;
        let modal = Modal::new(Id::new("local-visible-part")).show(ctx, |ui| {
            ui.set_width((ctx.content_rect().width() - 72.).clamp(210., 620.));
            ui.heading(format!(
                "局部调整 · {}",
                panel.title.chars().take(24).collect::<String>()
            ));
            panel.poll(ctx);
            let running = panel.worker.is_some();
            ui.add_enabled_ui(!running, |ui| {
                ui.horizontal_wrapped(|ui| {
                    let old = panel.extend;
                    ui.selectable_value(&mut panel.extend, false, "沿颜色拆分");
                    ui.selectable_value(&mut panel.extend, true, "补全遮挡");
                    if panel.extend != old {
                        panel.amount = if panel.extend { 10 } else { 32 };
                        panel.seed = None;
                        panel.clear();
                    }
                    let slider = if panel.extend {
                        egui::Slider::new(&mut panel.amount, 1..=36).text("延伸像素")
                    } else {
                        egui::Slider::new(&mut panel.amount, 3..=120).text("颜色范围")
                    };
                    if ui.add(slider).changed() {
                        panel.clear();
                    }
                });
            });
            ui.small(if panel.extend {
                "只沿现有颜色向上层完全遮住的区域延伸。绿色为新增像素。"
            } else {
                "点击需要独立移动的色块。绿色为将要拆出的区域，按住画面可看原图。"
            });
            let [x, y, w, h] = panel.crop;
            let scale = (ui.available_width() / w as f32)
                .min((ctx.content_rect().height() - 286.).clamp(74., 438.) / h as f32);
            let (rect, response) = ui.allocate_exact_size(
                egui::vec2(ui.available_width(), h as f32 * scale),
                egui::Sense::click(),
            );
            let frame = egui::Rect::from_center_size(
                rect.center(),
                egui::vec2(w as f32 * scale, h as f32 * scale),
            );
            ui.painter()
                .rect_filled(rect, 7., Color32::from_rgb(35, 34, 51));
            let tex = if response.is_pointer_button_down_on() {
                &panel.base
            } else {
                panel.preview.as_ref().unwrap_or(&panel.base)
            };
            ui.painter().image(
                tex.id(),
                frame,
                egui::Rect::from_min_max(egui::Pos2::ZERO, egui::pos2(1., 1.)),
                Color32::WHITE,
            );
            let mut request = false;
            if !running
                && !panel.extend
                && response.clicked()
                && let Some(pos) = response.interact_pointer_pos()
                && frame.contains(pos)
            {
                let p = (pos - frame.min) / scale;
                panel.seed = Some([x + (p.x as u32).min(w - 1), y + (p.y as u32).min(h - 1)]);
                request = true;
            }
            if let Some([sx, sy]) = panel.seed {
                let at =
                    frame.min + egui::vec2((sx - x) as f32 + 0.5, (sy - y) as f32 + 0.5) * scale;
                ui.painter()
                    .circle_stroke(at, 5., egui::Stroke::new(1.6_f32, Color32::WHITE));
            }
            if running {
                ui.horizontal(|ui| {
                    ui.spinner();
                    ui.label("正在对照合成画面…");
                });
            } else if !panel.note.is_empty() {
                ui.label(&panel.note);
            }
            ui.horizontal_wrapped(|ui| {
                if ui.button("取消").clicked() {
                    cancel = true;
                }
                if ui
                    .add_enabled(
                        !running && (panel.extend || panel.seed.is_some()),
                        egui::Button::new("更新预览"),
                    )
                    .clicked()
                {
                    request = true;
                }
                if ui
                    .add_enabled(
                        !running && panel.result.is_some(),
                        theme::primary_button("应用调整"),
                    )
                    .clicked()
                {
                    apply = true;
                }
            });
            if request {
                panel.launch(ctx, doc.clone());
            }
        });
        if cancel || modal.should_close() {
            return;
        }
        if apply && let Some(change) = panel.result.take() {
            let index = panel.index;
            let chosen = index + change.layers.len() - 1;
            self.edit_stack(move |layers| {
                layers.splice(index..=index, change.layers);
            });
            self.layer_filter = LayerFilter::All;
            self.layer_search.clear();
            self.layer_evidence = None;
            self.solo_snapshot = None;
            self.set_layer_view_mode(LayerViewMode::Composite);
            self.select_layer(ctx, Some(chosen));
            if let Some(doc) = self.segmentation.as_deref() {
                self.pipeline.layer_qa =
                    Some(crate::pipeline_bridge::compute_layer_qa_fast(doc, None, 10));
            }
            self.status = format!("已调整 {} 个像素，静止画面保持一致。可撤销", change.changed);
        } else {
            self.local_part = Some(panel);
        }
    }
}

impl Panel {
    fn clear(&mut self) {
        self.result = None;
        self.preview = None;
        self.note.clear();
    }
    fn launch(&mut self, ctx: &egui::Context, doc: Arc<Segmentation>) {
        let request = if self.extend {
            Request::Extend {
                radius: self.amount,
            }
        } else if let Some(seed) = self.seed {
            Request::Separate {
                seed,
                tolerance: self.amount,
            }
        } else {
            return;
        };
        self.clear();
        let (send, recv) = mpsc::channel();
        self.worker = Some(recv);
        let ctx = ctx.clone();
        let index = self.index;
        std::thread::spawn(move || {
            let _ = send.send(doc.local_candidate(index, request));
            ctx.request_repaint();
        });
    }
    fn poll(&mut self, ctx: &egui::Context) {
        let Some(receiver) = &self.worker else { return };
        let out = match receiver.try_recv() {
            Ok(r) => r,
            Err(mpsc::TryRecvError::Empty) => {
                ctx.request_repaint_after(std::time::Duration::from_millis(120));
                return;
            }
            Err(mpsc::TryRecvError::Disconnected) => Err("预览中断，原部件已保留"),
        };
        self.worker = None;
        match out {
            Ok(mut change) => {
                self.preview = Some(texture(ctx, &change.preview, self.crop));
                change.preview = RgbaImage::default();
                self.note = format!("选中 {} 个像素，已核对静止合成画面", change.changed);
                self.result = Some(change);
            }
            Err(msg) => self.note = msg.to_owned(),
        }
    }
}
