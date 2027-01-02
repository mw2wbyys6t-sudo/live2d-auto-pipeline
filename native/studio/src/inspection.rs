//! Inspect compiler outputs without overwriting the editable preview rig.
use crate::atelier;
use eframe::egui::{self, *};
use serde::Deserialize;
use std::{
    path::{Path, PathBuf},
    sync::mpsc,
};

type Axes = Vec<(String, Vec<f32>)>;
#[derive(Deserialize)]
struct Document {
    canvas: Canvas,
    meshes: Vec<Part>,
    deformers: Vec<Deformer>,
}
#[derive(Deserialize)]
struct Canvas {
    width: f32,
    height: f32,
}
#[derive(Deserialize)]
struct Part {
    id: String,
    texture: usize,
    vertices: Vec<f32>,
    indices: Vec<u32>,
    uvs: Vec<f32>,
    opacity: f32,
    #[serde(default)]
    deformer: String,
    #[serde(default)]
    skinning: Option<Influence>,
    #[serde(default)]
    keyforms: Option<Forms>,
    #[serde(rename = "drawOrder")]
    order: f32,
}
#[derive(Deserialize)]
struct Forms {
    axes: Axes,
    vertices: Vec<Vec<f32>>,
    #[serde(default)]
    opacities: Vec<f32>,
}
#[derive(Deserialize)]
struct Influence {
    bone_names: Vec<String>,
    weights: Vec<Vec<f32>>,
}
#[derive(Deserialize)]
struct Deformer {
    id: String,
    axes: Axes,
    #[serde(default)]
    parent: String,
    #[serde(default)]
    rows: usize,
    #[serde(default)]
    cols: usize,
    #[serde(default)]
    grids: Vec<Vec<f32>>,
    #[serde(default)]
    keyforms: Vec<Rotation>,
}
#[derive(Deserialize)]
struct Rotation {
    origin: [f32; 2],
    angle: f32,
}
#[derive(Deserialize)]
struct Runtime {
    #[serde(rename = "FileReferences")]
    files: Textures,
}
#[derive(Deserialize)]
struct Textures {
    #[serde(rename = "Textures")]
    names: Vec<String>,
}
struct Capture {
    name: String,
    doc: Document,
    pages: Vec<ColorImage>,
}

fn form_count(axes: &Axes) -> Option<usize> {
    axes.iter().try_fold(1usize, |n, (_, keys)| {
        if keys.is_empty() || keys.iter().any(|k| !k.is_finite()) {
            None
        } else {
            n.checked_mul(keys.len())
        }
    })
}

impl Document {
    fn validate(&self, pages: usize) -> Result<(), String> {
        if !(1.0..=16384.).contains(&self.canvas.width)
            || !(1.0..=16384.).contains(&self.canvas.height)
            || self.meshes.is_empty()
            || self.meshes.len() > 512
            || self.deformers.len() > 512
        {
            return Err("绑定文件的画布或部件数量不受支持".into());
        }
        let coords = |ps: &[f32]| ps.iter().all(|v| v.is_finite() && v.abs() <= 1.0e6);
        for part in &self.meshes {
            let n = part.vertices.len();
            if n < 6
                || n > 400_000
                || n % 2 != 0
                || part.uvs.len() != n
                || part.texture >= pages
                || part.indices.is_empty()
                || part.indices.len() % 3 != 0
                || part.indices.iter().any(|&i| i as usize >= n / 2)
                || !coords(&part.vertices)
                || !coords(&part.uvs)
                || part.keyforms.as_ref().is_some_and(|k| {
                    form_count(&k.axes) != Some(k.vertices.len())
                        || k.vertices.iter().any(|v| v.len() != n || !coords(v))
                })
            {
                return Err(format!("{} 的拓扑、关键形或贴图索引无效", part.id));
            }
        }
        for d in &self.deformers {
            let c = form_count(&d.axes);
            if d.cols > 256
                || d.rows > 256
                || d.axes.len() > 16
                || c.is_none()
                || if d.grids.is_empty() {
                    c != Some(d.keyforms.len())
                        || d.keyforms
                            .iter()
                            .any(|k| !coords(&k.origin) || !k.angle.is_finite())
                } else {
                    c != Some(d.grids.len())
                        || d.grids
                            .iter()
                            .any(|g| g.len() != (d.cols + 1) * (d.rows + 1) * 2 || !coords(g))
                }
            {
                return Err(format!("{} 的变形器网格或参数轴不完整", d.id));
            }
        }
        Ok(())
    }
    fn chain(&self, index: usize) -> Vec<usize> {
        let mut names = Vec::new();
        let mut next = &self.meshes[index].deformer;
        while let Some(i) = self
            .deformers
            .iter()
            .position(|d| !next.is_empty() && d.id == *next)
        {
            if names.contains(&i) {
                break;
            }
            names.push(i);
            next = &self.deformers[i].parent;
        }
        names
    }
}

fn read_json<T: serde::de::DeserializeOwned>(path: &Path) -> Result<T, String> {
    let file = std::fs::File::open(path).map_err(|_| {
        format!(
            "缺少同目录文件 {}",
            path.file_name().unwrap_or_default().to_string_lossy()
        )
    })?;
    if file.metadata().map_err(|e| e.to_string())?.len() > 32 * 1024 * 1024 {
        return Err("成品检查仅载入 32 MiB 以内的清单".into());
    }
    serde_json::from_reader(std::io::BufReader::new(file))
        .map_err(|e| format!("检查文件格式不兼容 · {e}"))
}

fn load(path: &Path) -> Result<Capture, String> {
    let file = path
        .file_name()
        .and_then(|s| s.to_str())
        .unwrap_or_default();
    let Some(name) = file
        .strip_suffix(".model3.json")
        .or_else(|| file.strip_suffix(".bindings.json"))
    else {
        return Err("请选择本软件生成的 .model3.json 或 .bindings.json 文件".into());
    };
    let root = path
        .parent()
        .ok_or("找不到模型目录")?
        .canonicalize()
        .map_err(|e| e.to_string())?;
    let local = |filename: &str| -> Result<PathBuf, String> {
        if Path::new(filename).file_name() != Some(filename.as_ref()) {
            return Err("只读取同目录的模型和贴图".into());
        }
        let child = root
            .join(filename)
            .canonicalize()
            .map_err(|_| format!("缺少 {filename}，请使用本软件生成的完整模型目录"))?;
        if child.parent() != Some(&root) || !child.is_file() {
            return Err("模型文件需要放在同一目录".into());
        }
        Ok(child)
    };
    let model: Runtime = read_json(&local(&format!("{name}.model3.json"))?)?;
    let mut doc: Document = read_json(&local(&format!("{name}.bindings.json"))?)?;
    doc.validate(model.files.names.len())?;
    doc.meshes.sort_by(|a, b| a.order.total_cmp(&b.order));
    let mut pages = Vec::new();
    let mut pixels = 0;
    for f in model.files.names {
        let path = local(&f)?;
        let (w, h) = image::image_dimensions(&path).map_err(|e| e.to_string())?;
        pixels += u64::from(w) * u64::from(h);
        if pixels > 32 * 1024 * 1024 || w == 0 || h == 0 {
            return Err("贴图总面积超过检查窗口内存预算".into());
        }
        let im = crate::inference::open_image(&path)
            .map_err(|e| e.to_string())?
            .into_rgba8();
        pages.push(ColorImage::from_rgba_unmultiplied(
            [im.width() as usize, im.height() as usize],
            im.as_raw(),
        ));
    }
    Ok(Capture {
        name: name.into(),
        doc,
        pages,
    })
}

#[derive(Default)]
pub(crate) struct Inspector {
    pending: Option<mpsc::Receiver<Result<Capture, String>>>,
    view: Option<View>,
    error: Option<String>,
}
impl Inspector {
    pub(crate) fn open(&mut self, ctx: &Context, path: PathBuf) {
        let (tx, rx) = mpsc::channel();
        self.pending = Some(rx);
        self.view = None;
        self.error = None;
        let ctx = ctx.clone();
        std::thread::spawn(move || {
            let _ = tx.send(load(&path));
            ctx.request_repaint();
        });
    }
    pub(crate) fn pick(&mut self, ctx: &Context) {
        #[cfg(any(windows, target_os = "macos"))]
        if let Some(p) = rfd::FileDialog::new()
            .set_title("检查成品网格 · 选择 .model3.json 或 .bindings.json")
            .add_filter("模型和绑定", &["json"])
            .pick_file()
        {
            self.open(ctx, p);
        }
        #[cfg(not(any(windows, target_os = "macos")))]
        {
            let _ = ctx;
            self.error = Some("请从本次制作的检查报告中打开成品网格".into());
        }
    }
    pub(crate) fn active(&self) -> bool {
        self.pending.is_some() || self.view.is_some() || self.error.is_some()
    }
    pub(crate) fn show(&mut self, ctx: &Context) {
        if let Some(rx) = &self.pending {
            let result = match rx.try_recv() {
                Ok(v) => Some(v),
                Err(mpsc::TryRecvError::Empty) => None,
                Err(_) => Some(Err("读取进程已停止，可关闭后重试".into())),
            };
            if let Some(r) = result {
                self.pending = None;
                match r {
                    Ok(data) => self.view = Some(View::new(ctx, data)),
                    Err(e) => self.error = Some(e),
                }
            }
        }
        if !self.active() {
            return;
        }
        let mut close = false;
        let dialog = Modal::new(Id::new("built_artmesh")).show(ctx, |ui| {
            if let Some(v) = &mut self.view {
                let size = (ctx.content_rect().size() - vec2(54., 64.)).min(vec2(1380., 940.));
                // Prevent a larger previous layout from keeping this centered modal
                // taller than the viewport after a window or monitor scale change.
                ui.set_width(size.x.max(310.));
                ui.set_max_height(size.y.max(260.));
                ui.horizontal(|ui| {
                    ui.strong("成品网格与绑定");
                    ui.label(&v.name);
                    ui.weak(format!(
                        "{} 个网格 · {} 个变形器",
                        v.doc.meshes.len(),
                        v.doc.deformers.len()
                    ));
                    ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                        close = ui.button("关闭").clicked();
                    });
                });
                ui.separator();
                let height = (size.y - 52.).max(260.);
                ui.allocate_ui_with_layout(vec2(size.x, height), Layout::top_down(Align::Min), |body| {
                    v.draw(body, height);
                });
            } else {
                ui.set_max_width(420.);
                if let Some(msg) = &self.error {
                    ui.label(msg);
                } else {
                    ui.label("正在读取成品绑定和贴图…");
                }
                close = ui.button("关闭").clicked();
            }
        });
        if dialog.should_close() || close {
            *self = Self::default();
        }
    }
}

struct View {
    name: String,
    doc: Document,
    pages: Vec<TextureHandle>,
    part: usize,
    link: Option<usize>,
    q: String,
    weight: usize,
    weights: bool,
    solo: bool,
    all: bool,
    wire: bool,
    grid: bool,
    zoom: f32,
    pan: Vec2,
    selected: usize,
    started: Option<f64>,
}

fn neutral(axes: &Axes) -> usize {
    let mut idx = 0;
    for (_, keys) in axes.iter().rev() {
        idx = idx * keys.len()
            + keys
                .iter()
                .enumerate()
                .min_by(|a, b| a.1.abs().total_cmp(&b.1.abs()))
                .map_or(0, |(i, _)| i);
    }
    idx
}
impl View {
    fn new(ctx: &Context, data: Capture) -> Self {
        let pages = data
            .pages
            .into_iter()
            .enumerate()
            .map(|(i, p)| ctx.load_texture(format!("final-{i}"), p, TextureOptions::LINEAR))
            .collect();
        let part = data
            .doc
            .meshes
            .iter()
            .position(|m| m.id == "face")
            .unwrap_or(0);
        let mut view = Self {
            name: data.name,
            doc: data.doc,
            pages,
            part,
            link: None,
            q: String::new(),
            weight: 0,
            weights: false,
            solo: false,
            all: false,
            wire: true,
            grid: true,
            zoom: 1.,
            pan: Vec2::ZERO,
            selected: 0,
            started: None,
        };
        view.select(ctx, part);
        view
    }
    fn select(&mut self, ctx: &Context, part: usize) {
        self.part = part;
        self.weight = 0;
        self.link = self.doc.chain(part).first().copied();
        self.selected = self
            .link
            .map_or(0, |idx| neutral(&self.doc.deformers[idx].axes));
        self.started = (!atelier::reduce_motion(ctx)).then(|| ctx.input(|i| i.time));
    }
    fn draw(&mut self, ui: &mut Ui, height: f32) {
        let width = ui.available_width();
        let panel = (width * 0.26).clamp(210., 308.);
        ui.horizontal_top(|ui| {
            ui.allocate_ui_with_layout(vec2(panel, height), Layout::top_down(Align::Min), |ui| {
                ui.add(
                    TextEdit::singleline(&mut self.q)
                        .desired_width(panel - 12.)
                        .hint_text("查找部件 / ID"),
                );
                let q = self.q.trim().to_lowercase();
                let mut pick = None;
                ScrollArea::vertical()
                    .id_salt("parts")
                    .max_height((height * 0.39).max(86.))
                    .auto_shrink([false, false])
                    .show(ui, |ui| {
                        for (idx, m) in self.doc.meshes.iter().enumerate() {
                            let label = crate::layer_ir::part_title(&m.id);
                            if !q.is_empty()
                                && !m.id.to_lowercase().contains(&q)
                                && !label.contains(&q)
                            {
                                continue;
                            }
                            let row = ui.add_sized(
                                [panel - 22., 23.],
                                Button::selectable(
                                    idx == self.part,
                                    format!("{}    ·    {} 点", label, m.vertices.len() / 2),
                                )
                                .truncate(),
                            );
                            if row.on_hover_text(&m.id).clicked() {
                                pick = Some(idx);
                            }
                        }
                    });
                if let Some(idx) = pick {
                    self.select(ui.ctx(), idx);
                }
                ui.separator();
                let m = &self.doc.meshes[self.part];
                ScrollArea::vertical()
                    .id_salt("details")
                    .max_height((height * 0.61 - 44.).max(90.))
                    .show(ui, |ui| {
                        ui.strong(&m.id);
                        ui.weak(format!(
                            "{} 顶点　{} 三角形",
                            m.vertices.len() / 2,
                            m.indices.len() / 3
                        ));
                        ui.label("变形器层级　·　部件 → 全身");
                        if let Some(k) = &m.keyforms
                            && ui
                                .selectable_label(self.link.is_none(), "部件自身关键形")
                                .clicked()
                        {
                            self.link = None;
                            self.selected = neutral(&k.axes);
                        }
                        for idx in self.doc.chain(self.part) {
                            let d = &self.doc.deformers[idx];
                            if ui.selectable_label(self.link == Some(idx), &d.id).clicked() {
                                self.link = Some(idx);
                                self.selected = neutral(&d.axes);
                            }
                        }
                        let axes = if let Some(i) = self.link {
                            Some(&self.doc.deformers[i].axes)
                        } else {
                            m.keyforms.as_ref().map(|k| &k.axes)
                        };
                        if let Some(axes) = axes {
                            ui.separator();
                            ui.horizontal(|ui| {
                                ui.strong("关键形");
                                if ui.small_button("归零").clicked() {
                                    self.selected = neutral(axes);
                                }
                            });
                            let mut stride = 1;
                            for (pid, keys) in axes {
                                let choice = (self.selected / stride) % keys.len();
                                ui.small(pid);
                                ui.horizontal_wrapped(|ui| {
                                    for (idx, v) in keys.iter().enumerate() {
                                        if ui
                                            .selectable_label(idx == choice, v.to_string())
                                            .clicked()
                                        {
                                            self.selected =
                                                self.selected - choice * stride + idx * stride;
                                        }
                                    }
                                });
                                stride *= keys.len();
                            }
                        }
                        if let Some(s) = &m.skinning {
                            ui.separator();
                            ui.checkbox(&mut self.weights, "查看顶点权重");
                            if self.weights {
                                for (i, b) in s.bone_names.iter().enumerate() {
                                    ui.selectable_value(&mut self.weight, i, b);
                                }
                            }
                        }
                    });
            });
            ui.separator();
            ui.vertical(|ui| {
                ui.set_width((width - panel - 22.).max(200.));
                ui.horizontal_wrapped(|ui| {
                    ui.toggle_value(&mut self.wire, "网格");
                    ui.toggle_value(&mut self.grid, "变形器");
                    ui.toggle_value(&mut self.solo, "单部件");
                    ui.toggle_value(&mut self.all, "全部布点");
                    if ui.button("适应").clicked() {
                        self.zoom = 1.;
                        self.pan = Vec2::ZERO;
                    }
                });
                self.paint(ui, (height - 92.).max(170.));
                ui.small(if self.weights {
                    "权重由蓝到红表示 0 到 1，悬停顶点查看精确权重"
                } else {
                    "导出绑定快照　·　滚轮缩放，拖拽平移，悬停顶点查看权重"
                });
                ui.weak("显示编译器保存的关键形与静止网格。完整动作请在桌宠中验证。");
            });
        });
    }

    fn paint(&mut self, ui: &mut Ui, height: f32) {
        let (r, resp) =
            ui.allocate_exact_size(vec2(ui.available_width(), height), Sense::click_and_drag());
        atelier::navigate(ui.ctx(), &resp, &mut self.pan, &mut self.zoom, true);
        let p = ui.painter_at(r);
        p.rect_filled(r, 8., Color32::from_rgb(19, 19, 35));
        let art = &self.doc.meshes[self.part];
        let mut bounds = Rect::NOTHING;
        let all = if self.solo {
            std::slice::from_ref(art)
        } else {
            &self.doc.meshes
        };
        for m in all {
            for pt in m.vertices.chunks_exact(2) {
                bounds.extend_with(pos2(pt[0], pt[1]));
            }
        }
        let scale =
            (r.shrink(18.).size() / bounds.size().max(Vec2::splat(1.))).min_elem() * self.zoom;
        let map = |x, y| r.center() + self.pan + (pos2(x, y) - bounds.center()) * scale;
        let shown = if let Some(t) = self.started
            && !atelier::reduce_motion(ui.ctx())
        {
            let v = ui.input(|i| ((i.time - t) / 0.72).clamp(0., 1.) as f32);
            if v < 1. {
                ui.ctx().request_repaint();
            } else {
                self.started = None;
            }
            v
        } else {
            1.
        };
        let mut lines = Vec::new();
        let mut points = Vec::new();
        let mut hover = None;
        let pointer = resp.hover_pos();
        for (index, m) in self.doc.meshes.iter().enumerate() {
            let active = index == self.part;
            if !active && self.solo {
                continue;
            }
            let local = if active && self.link.is_none() {
                m.keyforms.as_ref()
            } else {
                None
            };
            let vertices = local
                .and_then(|k| k.vertices.get(self.selected))
                .unwrap_or(&m.vertices);
            let alpha = local
                .and_then(|k| k.opacities.get(self.selected))
                .copied()
                .unwrap_or(m.opacity);
            let opacity = if self.solo {
                255
            } else {
                (alpha.clamp(0., 1.) * 255.) as u8
            };
            let mut surface = Mesh::with_texture(self.pages[m.texture].id());
            for (i, (xy, uv)) in vertices
                .chunks_exact(2)
                .zip(m.uvs.chunks_exact(2))
                .enumerate()
            {
                let pos = map(xy[0], xy[1]);
                let color = Color32::from_white_alpha(opacity);
                surface.vertices.push(egui::epaint::Vertex {
                    pos,
                    uv: pos2(uv[0], uv[1]),
                    color,
                });
                if active && pointer.is_some_and(|v| v.distance_sq(pos) < 64.) && hover.is_none() {
                    hover = Some((i, xy));
                }
                if (self.all || active)
                    && (self.wire || self.weights)
                    && (i as f32) < ((shown * 1.9).min(1.) * vertices.len() as f32 * 0.5)
                {
                    let weight = m
                        .skinning
                        .as_ref()
                        .and_then(|w| w.weights.get(i))
                        .and_then(|v| v.get(self.weight));
                    let color = if self.weights && active {
                        weight.map_or(Color32::GRAY, |w| {
                            let t = w.clamp(0., 1.);
                            Color32::from_rgb(
                                (62. + 193. * t) as u8,
                                (166. - 80. * t) as u8,
                                (255. - 158. * t) as u8,
                            )
                        })
                    } else {
                        Color32::from_rgb(206, 187, 255)
                    };
                    points.push(Shape::circle_filled(
                        pos,
                        if active {
                            if self.weights { 3. } else { 1.9 }
                        } else {
                            0.9
                        },
                        color,
                    ));
                }
            }
            if self.wire && (active || self.all) {
                let wire = Stroke::new(
                    if active { 1.0_f32 } else { 0.55_f32 },
                    if active {
                        Color32::from_rgb(108, 246, 222)
                    } else {
                        Color32::from_rgba_unmultiplied(159, 155, 253, 115)
                    },
                );
                for tri in m.indices.chunks_exact(3).take(
                    (((shown - 0.22) / 0.78).clamp(0., 1.) * m.indices.len() as f32 / 3.).ceil()
                        as usize,
                ) {
                    let pt = |i: usize| surface.vertices[tri[i] as usize].pos;
                    lines.push(Shape::closed_line(vec![pt(0), pt(1), pt(2)], wire));
                }
            }
            if opacity != 0 {
                surface.indices.clone_from(&m.indices);
                p.add(Shape::mesh(surface));
            }
        }
        p.extend(lines);
        p.extend(points);
        if self.grid
            && let Some(idx) = self.link
        {
            let d = &self.doc.deformers[idx];
            let col = Color32::from_rgb(255, 164, 112);
            let stroke = Stroke::new(1.25_f32, col);
            if let Some(grid) = d.grids.get(self.selected) {
                let cols = d.cols + 1;
                let at = |i: usize| map(grid[i * 2], grid[i * 2 + 1]);
                for i in 0..grid.len() / 2 {
                    if i % cols > 0 {
                        p.line_segment([at(i - 1), at(i)], stroke);
                    }
                    if i >= cols {
                        p.line_segment([at(i - cols), at(i)], stroke);
                    }
                    p.circle_filled(at(i), 2.4, col);
                }
            } else if let Some(turn) = d.keyforms.get(self.selected) {
                let origin = map(turn.origin[0], turn.origin[1]);
                p.circle_stroke(origin, 16., stroke);
                p.circle_filled(origin, 4., col);
                p.arrow(origin, Vec2::angled(turn.angle.to_radians()) * 45., stroke);
                p.text(
                    origin + vec2(2., 22.),
                    Align2::CENTER_TOP,
                    format!("{:.1}°", turn.angle),
                    FontId::proportional(13.),
                    col,
                );
            }
        }
        if let Some((i, xy)) = hover {
            p.circle_stroke(map(xy[0], xy[1]), 5.5, Stroke::new(1.5_f32, Color32::WHITE));
            resp.on_hover_ui_at_pointer(|ui| {
                ui.strong(format!("顶点 {}　({:.2}, {:.2})", i, xy[0], xy[1]));
                if let Some(s) = &art.skinning
                    && let Some(weights) = s.weights.get(i)
                {
                    for (joint, value) in s.bone_names.iter().zip(weights) {
                        ui.label(format!("{joint}　{:.2}%", value * 100.));
                    }
                } else {
                    ui.label("无独立权重记录");
                }
            });
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn first_parameter_is_fastest() {
        let axes = vec![
            ("x".into(), vec![-30., 0., 30.]),
            ("y".into(), vec![-10., -8., 0.]),
        ];
        assert_eq!(neutral(&axes), 7);
        assert_eq!(form_count(&axes), Some(9));
        assert_eq!(form_count(&vec![("empty".into(), vec![])]), None);
    }
    #[test]
    fn rejects_invalid_topology_before_paint() {
        let mut doc:Document=serde_json::from_str(r#"{"canvas":{"width":160,"height":240},"meshes":[{"id":"face","vertices":[2,4,8,4,6,9],"uvs":[0,0,1,0,0,1],"indices":[0,1,2],"opacity":1,"drawOrder":1,"texture":0}],"deformers":[]}"#).unwrap();
        assert!(doc.validate(1).is_ok());
        doc.meshes[0].indices[2] = 3;
        assert!(doc.validate(1).is_err());
    }
    #[test]
    #[ignore = "needs a compiler product with atlas and bindings"]
    fn check_real_model() {
        let path = std::env::var_os("STUDIO_REAL_PET_MODEL").expect("set STUDIO_REAL_PET_MODEL");
        let capture = load(Path::new(&path)).unwrap();
        let ctx = Context::default();
        let mut view = View::new(&ctx, capture);
        for idx in 0..view.doc.meshes.len() {
            view.select(&ctx, idx);
            assert!(!view.doc.chain(idx).is_empty());
            view.weights = idx % 2 == 0;
            view.solo = idx % 3 == 0;
            let _ = ctx.run(RawInput::default(), |c| {
                CentralPanel::default().show(c, |ui| view.draw(ui, 650.));
            });
        }
    }
}
