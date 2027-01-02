use super::*;
use image::{ImageFormat, RgbaImage};
use std::path::{Path, PathBuf};
use tempfile::NamedTempFile;

pub(super) type File = Arc<NamedTempFile>;

pub(super) fn photo(image: &RgbaImage) -> Result<NamedTempFile, String> {
    if image.width().max(image.height()) > 8192
        || image.width() as u64 * image.height() as u64 > 4096 * 4096
    {
        return Err("图片超过 1600 万像素，请先缩小。".into());
    }
    let mut tmp = tempfile::Builder::new()
        .suffix(".png")
        .tempfile()
        .map_err(|_| "无法建立图片副本")?;
    image
        .write_to(&mut tmp, ImageFormat::Png)
        .map_err(|_| "图片副本写入失败")?;
    Ok(tmp)
}

pub(super) fn read(path: &Path) -> Result<RgbaImage, String> {
    if std::fs::metadata(path)
        .map_err(|_| "原图已移走，请重新添加")?
        .len()
        > 64 << 20
    {
        return Err("图片不能超过 64 MB".into());
    }
    let rgba = crate::inference::open_image(path)
        .map_err(|_| "无法读取图片，请使用 PNG、JPEG 或 WebP")?
        .into_rgba8();
    if rgba.width() as u64 * rgba.height() as u64 > 4096 * 4096 {
        return Err("请先将图片缩小到 1600 万像素内".into());
    }
    Ok(rgba)
}

pub(super) fn texture(ctx: &egui::Context, img: &RgbaImage, width: u32) -> egui::TextureHandle {
    let cap = width.min(ctx.input(|v| v.max_texture_side) as u32);
    let pixels;
    let img = if img.width().max(img.height()) > cap {
        let factor = cap as f32 / img.width().max(img.height()) as f32;
        pixels = image::imageops::thumbnail(
            img,
            ((img.width() as f32 * factor).round() as u32).max(1),
            ((img.height() as f32 * factor).round() as u32).max(1),
        );
        &pixels
    } else {
        img
    };
    ctx.load_texture(
        "素材",
        egui::ColorImage::from_rgba_unmultiplied(
            [img.width() as usize, img.height() as usize],
            img.as_raw(),
        ),
        egui::TextureOptions::LINEAR,
    )
}

#[derive(Clone)]
pub(super) struct Reference {
    pub name: String,
    pub image: File,
    pub layer: Option<File>,
    pub preview: egui::TextureHandle,
    pub rect: Option<[f32; 4]>,
}
impl Reference {
    pub fn new(
        ctx: &egui::Context,
        name: String,
        image: &RgbaImage,
        layer: Option<&RgbaImage>,
    ) -> Result<Self, String> {
        let reference = Arc::new(photo(image)?);
        let mask = if let Some(layer) = layer {
            if layer.dimensions() != image.dimensions() {
                return Err("部件与原图尺寸不符".into());
            }
            let gray = image::GrayImage::from_fn(layer.width(), layer.height(), |x, y| {
                image::Luma([layer[(x, y)][3]])
            });
            if !gray.as_raw().iter().any(|&a| a > 0) {
                return Err("所选图层是空的".into());
            }
            let mut tmp = tempfile::Builder::new()
                .suffix(".png")
                .tempfile()
                .map_err(|_| "无法建立图层遮罩")?;
            gray.write_to(&mut tmp, ImageFormat::Png)
                .map_err(|_| "无法记录图层范围")?;
            Some(Arc::new(tmp))
        } else {
            None
        };
        Ok(Self {
            name,
            image: reference,
            layer: mask,
            preview: texture(ctx, layer.unwrap_or(image), 320),
            rect: None,
        })
    }
    pub fn open(ctx: &egui::Context, path: &Path, name: &str) -> Result<Self, String> {
        Self::new(ctx, name.into(), &read(path)?, None)
    }
    pub fn restricted(&self) -> bool {
        self.layer.is_some() || self.rect.is_some()
    }
}

pub(super) struct Viewer {
    textures: Vec<(egui::TextureHandle, String)>,
    zoom: f32,
    full: bool,
    editing: bool,
    start: Option<egui::Pos2>,
    rect: Option<[f32; 4]>,
}

impl Viewer {
    pub fn new(
        ctx: &egui::Context,
        files: Vec<(&Path, String)>,
        editing: bool,
        rect: Option<[f32; 4]>,
    ) -> Result<Self, String> {
        let mut textures = Vec::new();
        let max = if files.len() > 1 { 2048 } else { 4096 };
        for (path, label) in files {
            let image = read(path)?;
            textures.push((
                texture(ctx, &image, max),
                format!("{label}   {} × {}", image.width(), image.height()),
            ));
        }
        Ok(Self {
            textures,
            zoom: 1.,
            full: false,
            editing,
            start: None,
            rect,
        })
    }
    pub fn show(&mut self, ctx: &egui::Context) -> (bool, bool) {
        let mut apply = false;
        let r = egui::Modal::new(egui::Id::new("large_material")).show(ctx, |ui| {
            let size = ctx.content_rect().size() - egui::vec2(36., 36.);
            let height = if self.full { size.y } else { size.y.min(800.) };
            let width = if self.full {size.x} else if self.textures.len() > 1 {size.x.min(1120.)} else {
                (height * self.textures.first().map_or(1.,|(t,_)|t.aspect_ratio()) + 66.).clamp(624.,1050.).min(size.x)
            };
            ui.set_width(width);
            ui.set_max_height(height);
            ui.horizontal_wrapped(|ui| {
                ui.strong(if self.editing {
                    "框选重绘范围"
                } else if self.textures.len() == 2 {
                    "对照"
                } else {
                    "查看原图"
                });
                ui.add(
                    egui::Slider::new(&mut self.zoom, 0.5..=8.)
                        .logarithmic(true)
                        .suffix("×"),
                );
                if ui.button("适配").clicked() {
                    self.zoom = 1.;
                }
                ui.toggle_value(&mut self.full, "全屏");
                if self.editing {
                    if ui.button("清除").clicked() {
                        self.rect = None;
                    }
                    if ui
                        .button(if self.rect.is_some() {
                            "使用选区"
                        } else {
                            "取消圈选"
                        })
                        .clicked()
                    {
                        apply = true;
                        ui.close();
                    }
                }
                if ui.button("关闭").clicked() {
                    ui.close();
                }
            });
            if self.editing {
                ui.weak("拖动框选重绘区域。缩放后可用滚动条检查细节，框外像素会保留。");
            }
            let area = egui::vec2(
                ui.available_width() - 18.,
                (height - if width<640. {154.} else {126.}).max(100.),
            );
            let width = area.x / self.textures.len() as f32 - 12.;
            ui.allocate_ui_with_layout(egui::vec2(width,area.y+26.),egui::Layout::top_down(egui::Align::Min),|ui|{
            egui::ScrollArea::both()
                .auto_shrink([false,false])
                .max_height(area.y + 26.)
                .scroll_source(egui::scroll_area::ScrollSource {
                    drag: !self.editing,
                    ..egui::scroll_area::ScrollSource::ALL
                })
                .show(ui, |ui| {
                    ui.horizontal_top(|ui| {
                        for (tex, name) in &self.textures {
                            let size = tex.size_vec2();
                            let fit = (width / size.x).min(area.y / size.y).max(0.01);
                            ui.vertical_centered(|ui| {
                                ui.set_width((size.x * fit * self.zoom).max(width).max(80.));
                                ui.style_mut().wrap_mode=Some(egui::TextWrapMode::Truncate);
                                ui.label(egui::RichText::new(name).small());
                                let response = ui.add(
                                    egui::Image::new(tex)
                                        .fit_to_exact_size(size * fit * self.zoom)
                                        .sense(if self.editing {
                                            egui::Sense::drag()
                                        } else {
                                            egui::Sense::hover()
                                        }),
                                );
                                if self.editing {
                                    let image = response.rect;
                                    if response.drag_started() {
                                        self.start = ctx.input(|i| i.pointer.press_origin());
                                    }
                                    if (response.dragged() || response.drag_stopped())
                                        && let (Some(p), Some(q)) =
                                            (self.start, response.interact_pointer_pos())
                                    {
                                        let bounds =
                                            egui::Rect::from_two_pos(p, q).intersect(image);
                                        if bounds.width().min(bounds.height()) >= 3. {
                                            let a = (bounds.min - image.min) / image.size();
                                            let b = (bounds.max - image.min) / image.size();
                                            self.rect = Some([a.x, a.y, b.x, b.y]);
                                        }
                                    }
                                    if let Some([x0, y0, x1, y1]) = self.rect {
                                        let bounds = egui::Rect::from_min_max(
                                            image.min + image.size() * egui::vec2(x0, y0),
                                            image.min + image.size() * egui::vec2(x1, y1),
                                        );
                                        ui.painter().rect_filled(
                                            bounds,
                                            3.,
                                            crate::theme::accent_coral().gamma_multiply(0.25),
                                        );
                                        ui.painter().rect_stroke(
                                            bounds,
                                            3.,
                                            egui::Stroke::new(
                                                2.0_f32,
                                                crate::theme::accent_coral(),
                                            ),
                                            egui::StrokeKind::Inside,
                                        );
                                    }
                                }
                            });
                        }
                    });
                });
            });
        });
        (r.should_close(), apply)
    }
}

#[derive(Default)]
pub(super) struct Context {
    pub image: Option<PathBuf>,
    pub doc: Option<std::sync::Weak<crate::inference::Segmentation>>,
    pub layer: Option<usize>,
    pub drop_rect: Option<egui::Rect>,
    pub last_pointer: Option<egui::Pos2>,
}
impl Context {
    pub fn snapshot(&self, ctx: &egui::Context, layer: bool) -> Result<Reference, String> {
        if let Some(doc) = self.doc.as_ref().and_then(|v| v.upgrade()) {
            if layer {
                let index = self
                    .layer
                    .filter(|&v| v < doc.layers.len())
                    .ok_or("请在图层列表中选择部件")?;
                return Reference::new(
                    ctx,
                    format!("部件 · {}", doc.layers[index].name),
                    &doc.composite(),
                    Some(&doc.layer_image(index)),
                );
            }
            return Reference::new(ctx, "画布合成图".into(), &doc.composite(), None);
        }
        if layer {
            return Err("请先分层并选择部件".into());
        }
        Reference::open(
            ctx,
            self.image.as_deref().ok_or("请先添加参考图或导入素材")?,
            "当前画布",
        )
    }
}

impl Panel {
    pub fn set_context(
        &mut self,
        image: Option<&Path>,
        doc: Option<Arc<crate::inference::Segmentation>>,
        layer: Option<usize>,
    ) {
        self.art.context.image = image.map(Path::to_owned);
        self.art.context.doc = doc.as_ref().map(Arc::downgrade);
        self.art.context.layer = layer;
    }
    pub fn handle_drop(&mut self, ctx: &egui::Context) -> bool {
        let c = &mut self.art.context;
        if let Some(pos) = ctx.input(|i| i.pointer.latest_pos()) {
            c.last_pointer = Some(pos);
        }
        if !matches!((c.drop_rect,c.last_pointer),(Some(rect),Some(pos)) if rect.contains(pos)) {
            return false;
        }
        let hover = ctx.input(|i| !i.raw.hovered_files.is_empty());
        if hover {
            if let Some(rect) = c.drop_rect {
                let painter = ctx.layer_painter(egui::LayerId::new(
                    egui::Order::Foreground,
                    egui::Id::new("art_drop"),
                ));
                painter.rect_filled(rect, 12., crate::theme::bg_card().gamma_multiply(0.95));
                painter.text(
                    rect.center(),
                    egui::Align2::CENTER_CENTER,
                    "松开添加为参考图",
                    egui::FontId::proportional(16.),
                    crate::theme::accent_cyan(),
                );
            }
            return true;
        }
        let files: Vec<_> = ctx.input(|i| {
            i.raw
                .dropped_files
                .iter()
                .filter_map(|f| f.path.clone())
                .collect()
        });
        if files.is_empty() {
            return false;
        }
        if !files.iter().all(|f| {
            f.extension().is_some_and(|ext| {
                matches!(
                    ext.to_string_lossy().to_lowercase().as_str(),
                    "jpg" | "jpeg" | "webp" | "png"
                )
            })
        }) {
            return false;
        }
        for path in files {
            self.add_path(ctx, &path)
        }
        true
    }
    pub(super) fn add_path(&mut self, ctx: &egui::Context, path: &Path) {
        let label = path.file_name().unwrap_or_default().to_string_lossy();
        self.add_reference(Reference::open(ctx, path, &label));
    }
    pub(super) fn add_reference(&mut self, r: Result<Reference, String>) {
        match r {
            Ok(reference) => {
                self.art.mode = if reference.restricted() {
                    Mode::Patch
                } else {
                    Mode::Auto
                };
                self.art.send_image = false;
                self.art.relink = false;
                self.art.edit_title = None;
                self.art.refs.insert(0, reference);
                self.art.refs.truncate(4);
                self.status = "已引用图片。点击缩略图预览，选择「圈选」可局部重绘。".into();
            }
            Err(e) => self.status = e,
        }
    }
    fn paste_image(&mut self, ctx: &egui::Context) {
        let image = arboard::Clipboard::new()
            .ok()
            .and_then(|mut c| c.get_image().ok())
            .and_then(|i| {
                RgbaImage::from_raw(
                    i.width.try_into().ok()?,
                    i.height.try_into().ok()?,
                    i.bytes.into_owned(),
                )
            });
        self.add_reference(
            image
                .ok_or_else(|| "剪贴板里没有可读取的位图".to_string())
                .and_then(|img| Reference::new(ctx, "剪贴板".into(), &img, None)),
        );
    }
    pub(super) fn references(&mut self, ui: &mut egui::Ui) {
        let ctx = ui.ctx().clone();
        ui.horizontal_wrapped(|ui| {
            #[cfg(any(windows, target_os = "macos"))]
            if ui
                .button("＋图")
                .on_hover_text("也可把图片拖进此面板")
                .clicked()
                && let Some(paths) = rfd::FileDialog::new()
                    .add_filter("参考图", &["png", "jpg", "jpeg", "webp"])
                    .pick_files()
            {
                for path in paths.into_iter().take(4) {
                    self.add_path(&ctx, &path);
                }
            }
            if ui
                .button("粘贴图")
                .on_hover_text("Ctrl + I，从剪贴板插入图片")
                .clicked()
                || (ui.ctx().wants_keyboard_input()
                    && ui.input_mut(|i| i.consume_key(egui::Modifiers::COMMAND, egui::Key::I)))
            {
                self.paste_image(&ctx);
            }
            let c = &self.art.context;
            if ui
                .add_enabled(
                    c.image.is_some() || c.doc.is_some(),
                    egui::Button::new("画布"),
                )
                .on_hover_text("引用当前画布合成图")
                .clicked()
            {
                self.add_reference(c.snapshot(&ctx, false));
            }
            let c = &self.art.context;
            if ui
                .add_enabled(
                    c.layer.is_some() && c.doc.is_some(),
                    egui::Button::new("图层"),
                )
                .on_hover_text("以选中部件的透明通道作为重绘遮罩")
                .clicked()
            {
                self.add_reference(c.snapshot(&ctx, true));
            }
        });
        if self.art.refs.is_empty() {
            return;
        }
        let mut select = None;
        ui.horizontal_wrapped(|ui| {
            for (i, r) in self.art.refs.iter().enumerate() {
                if ui
                    .add(
                        egui::Button::image(
                            egui::Image::new(&r.preview).max_size(egui::vec2(40., 48.)),
                        )
                        .selected(i == 0),
                    )
                    .on_hover_text(&r.name)
                    .clicked()
                {
                    select = Some(i);
                }
            }
        });
        if let Some(i) = select {
            if i == 0 {
                self.show_reference(&ctx, false)
            } else {
                self.art.refs.swap(0, i);
                self.art.edit_title = None;
                self.art.send_image = false;
                self.art.mode = Mode::Auto;
            }
        }
        ui.label(
            egui::RichText::new(format!("仅使用选中图  ·  {}", self.art.refs[0].name)).small(),
        );
        ui.horizontal_wrapped(|ui| {
            if ui
                .button(if self.art.refs[0].rect.is_some() {
                    "修改选区"
                } else {
                    "圈选"
                })
                .clicked()
            {
                self.show_reference(&ctx, true);
            }
            if ui.button("大图").clicked() {
                self.show_reference(&ctx, false);
            }
            if ui.button("移除").clicked() {
                self.art.refs.remove(0);
                self.art.edit_title = None;
                self.art.send_image = false;
                self.art.mode = Mode::Auto;
            }
            if !self.art.refs.is_empty()
                && ui
                    .add_enabled(!self.working(), egui::Button::new("存方案"))
                    .on_hover_text("将选中的参考图、选区、描述与参数另存为可恢复的本机方案")
                    .clicked()
            {
                self.art.edit_title = Some(self.request.prompt.trim().chars().take(24).collect());
            }
        });
        if let Some(mut title) = self.art.edit_title.take() {
            let mut stay = true;
            let confirm=egui::Modal::new(egui::Id::new("save_art_scheme")).show(&ctx, |ui| {
            ui.set_width((ctx.content_rect().width()-64.).clamp(226.,400.));
            ui.heading("保存重绘方案");
            ui.weak("将选中参考图、选区、描述与参数保存到本机，不记录原文件名和密钥。");
            ui.add(
                egui::TextEdit::singleline(&mut title)
                    .desired_width(f32::INFINITY)
                    .char_limit(64)
                    .hint_text("方案名称，如外套改色"),
            );
            if self.request.seed < 0
                && matches!(self.compose.source, Source::Builtin | Source::Local)
            {
                ui.weak("编号 -1 会重新随机，复现上次结果请先复用任务。");
            }
            ui.horizontal_wrapped(|ui| {
                if ui
                    .add_enabled(
                        !self.working() && !title.trim().is_empty(),
                        egui::Button::new("保存到本机"),
                    )
                    .clicked()
                {
                    match self.save_current_edit(&title) {
                        Ok(()) => {
                            self.status =
                                "方案已保存在「历史与素材库」，可重新打开并继续编辑。".into();
                            self.art.query.clear();
                            stay = false;
                        }
                        Err(error) => self.status = error,
                    }
                }
                if ui.button("取消").clicked() {
                    stay = false;
                }
            });
            });
            if stay && !confirm.should_close() {
                self.art.edit_title = Some(title);
            }
        }
    }
    pub(super) fn show_reference(&mut self, ctx: &egui::Context, edit: bool) {
        if let Some(r) = self.art.refs.first() {
            match Viewer::new(ctx, vec![(r.image.path(), r.name.clone())], edit, r.rect) {
                Ok(v) => self.art.viewer = Some(v),
                Err(e) => self.status = e,
            }
        }
    }
    pub(super) fn preview_window(&mut self, ctx: &egui::Context) {
        let Some(viewer) = &mut self.art.viewer else {
            return;
        };
        let (closed, accepted) = viewer.show(ctx);
        if accepted && let Some(reference) = self.art.refs.first_mut() {
            reference.rect = viewer.rect;
            self.art.mode = if reference.restricted() {
                Mode::Patch
            } else {
                Mode::Guide
            };
            self.art.send_image = false;
        }
        if closed || accepted {
            self.art.viewer = None;
        }
    }
}

pub(super) fn copy_product(image: &Path, notices: String, next: Target) -> Result<Product, String> {
    let mut file = tempfile::Builder::new()
        .suffix(".png")
        .tempfile()
        .map_err(|_| "无法创建素材副本")?;
    let mut src = std::fs::File::open(image).map_err(|_| "图片已被移动")?;
    std::io::copy(&mut src, &mut file).map_err(|_| "图片复制失败，请检查磁盘空间")?;
    Ok(Product {
        image: file,
        notices,
        next,
    })
}
