use std::{sync::mpsc, time::Duration};

use eframe::egui;
use serde::Deserialize;
use serde_json::Value;

#[derive(Deserialize)]
struct State {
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

enum Response {
    State(State),
    Built(Build),
}

#[derive(Default)]
pub struct Editor {
    open: bool,
    source: String,
    state: Option<State>,
    undo: Vec<Value>,
    redo: Vec<Value>,
    dirty: bool,
    mesh: usize,
    shape: usize,
    vertex: usize,
    parameter: usize,
    key_value: f64,
    drag: Option<(usize, egui::Pos2)>,
    deformer: usize,
    status: String,
    pending: Option<mpsc::Receiver<Result<Response, String>>>,
}

impl Editor {
    pub fn open_button(&mut self, ui: &mut egui::Ui) {
        if ui.button("绑定编辑器").clicked() {
            self.open = true;
        }
    }

    pub fn update(&mut self, ctx: &egui::Context, port: u16) {
        if let Some(pending) = &self.pending {
            match pending.try_recv() {
                Ok(result) => {
                    self.pending = None;
                    match result {
                        Ok(Response::State(state)) => {
                            self.status = format!("已读取版本 {}", state.version);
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
                            self.status = format!(
                                "版本 {} · {} 字节 · {}\n{}",
                                result.version,
                                result.moc3_bytes,
                                if result.runtime_ready {
                                    "运行时已验证".to_owned()
                                } else {
                                    result.blocker.unwrap_or_else(|| "运行时待验证".into())
                                },
                                result.model_url
                            )
                        }
                        Err(error) => self.status = error,
                    }
                }
                Err(mpsc::TryRecvError::Disconnected) => {
                    self.pending = None;
                    self.status = "绑定请求提前退出".into();
                }
                Err(mpsc::TryRecvError::Empty) => {}
            }
        }
        let mut open = self.open;
        egui::Window::new("绑定编辑器")
            .default_width(630.0)
            .open(&mut open)
            .vscroll(true)
            .show(ctx, |ui| {
                ui.label("模型服务路径，例如 /output/模型目录/角色.model3.json");
                ui.text_edit_singleline(&mut self.source);
                let idle = self.pending.is_none();
                ui.horizontal_wrapped(|ui| {
                    if ui
                        .add_enabled(
                            idle && !self.dirty && self.source.starts_with("/output/"),
                            egui::Button::new("读取绑定"),
                        )
                        .clicked()
                    {
                        self.start(ctx, port, self.source.trim().into(), None, false);
                    }
                    if let Some(state) = &self.state {
                        if ui
                            .add_enabled(idle && self.dirty, egui::Button::new("保存手工版本"))
                            .clicked()
                        {
                            self.start(
                                ctx,
                                port,
                                state.source_url.clone(),
                                Some(state.document.clone()),
                                false,
                            );
                        } else if ui
                            .add_enabled(
                                idle && !self.dirty && state.preview_only,
                                egui::Button::new("重编译已保存版本"),
                            )
                            .clicked()
                        {
                            self.start(ctx, port, state.source_url.clone(), None, true);
                        }
                    }
                    if ui
                        .add_enabled(idle && self.dirty, egui::Button::new("放弃修改并重读"))
                        .clicked()
                        && let Some(state) = &self.state
                    {
                        self.start(ctx, port, state.source_url.clone(), None, false);
                    }
                });
                ui.label(&self.status);
                if !idle {
                    ui.spinner();
                }
                if let Some(state) = &self.state {
                    ui.monospace(&state.model_url);
                }
                if idle {
                    self.edit(ui);
                }
            });
        self.open = open;
    }

    fn edit(&mut self, ui: &mut egui::Ui) {
        let Some(state) = &mut self.state else { return };
        ui.horizontal(|ui| {
            if ui
                .add_enabled(!self.undo.is_empty(), egui::Button::new("撤销"))
                .clicked()
                && let Some(doc) = self.undo.pop()
            {
                self.redo.push(std::mem::replace(&mut state.document, doc));
                self.dirty = true;
            }
            if ui
                .add_enabled(!self.redo.is_empty(), egui::Button::new("重做"))
                .clicked()
                && let Some(doc) = self.redo.pop()
            {
                self.undo.push(std::mem::replace(&mut state.document, doc));
                self.dirty = true;
            }
        });
        let mut change = None;
        if let Some(meshes) = state.document["meshes"]
            .as_array()
            .filter(|items| !items.is_empty())
        {
            if select(ui, "网格", &mut self.mesh, meshes.iter().map(id)) {
                self.shape = 0;
                self.vertex = 0;
                self.drag = None;
            }
            let mesh = &meshes[self.mesh];
            let shapes = mesh["keyforms"]["vertices"].as_array().map_or(0, Vec::len);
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
                &mesh["keyforms"]["vertices"][self.shape - 1]
            };
            if let Some(vertices) = vertices.as_array().filter(|items| items.len() >= 2) {
                self.vertex = self.vertex.min(vertices.len() / 2 - 1);
                let mut x = vertices[self.vertex * 2].as_f64().unwrap_or(0.0);
                let mut y = vertices[self.vertex * 2 + 1].as_f64().unwrap_or(0.0);
                ui.horizontal(|ui| {
                    ui.add(
                        egui::DragValue::new(&mut self.vertex)
                            .range(0..=vertices.len() / 2 - 1)
                            .prefix("顶点 "),
                    );
                });
                let vertex = self.vertex;
                x = vertices[vertex * 2].as_f64().unwrap_or(x);
                y = vertices[vertex * 2 + 1].as_f64().unwrap_or(y);
                ui.horizontal(|ui| {
                    let a = ui.add(egui::DragValue::new(&mut x).speed(0.1).prefix("X "));
                    let b = ui.add(egui::DragValue::new(&mut y).speed(0.1).prefix("Y "));
                    if (a.changed() || b.changed()) && x.is_finite() && y.is_finite() {
                        change = Some(Change::Vertex(vertex, x, y));
                    }
                });
                let canvas = &state.document["canvas"];
                if let Some(edit) =
                    mesh_canvas(ui, canvas, mesh, vertices, &mut self.vertex, &mut self.drag)
                {
                    change = Some(edit);
                }
            }
        }
        if let Some(parameters) = state.document["parameters"]
            .as_array()
            .filter(|items| !items.is_empty())
            && let Some(mesh) = state.document["meshes"]
                .as_array()
                .and_then(|items| items.get(self.mesh))
        {
            if select(
                ui,
                "关键形状参数",
                &mut self.parameter,
                parameters.iter().map(id),
            ) {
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
                        .prefix("键值 "),
                );
                if ui.button("以当前形状添加或更新关键形状").clicked() {
                    match key_shape(mesh, parameter, self.shape, self.key_value) {
                        Ok((shape, index)) => change = Some(Change::KeyShape(shape, index)),
                        Err(error) => self.status = error.to_owned(),
                    }
                }
            }
        }
        if let Some(deformers) = state.document["deformers"]
            .as_array()
            .filter(|items| !items.is_empty())
        {
            select(ui, "变形器", &mut self.deformer, deformers.iter().map(id));
            let current = id(&deformers[self.deformer]);
            let old = deformers[self.deformer]["parent"].as_str().unwrap_or("");
            let mut chosen = old.to_owned();
            egui::ComboBox::from_label("父级")
                .selected_text(if old.is_empty() { "根" } else { old })
                .show_ui(ui, |ui| {
                    ui.selectable_value(&mut chosen, String::new(), "根");
                    for parent in deformers.iter().map(id).filter(|parent| parent != &current) {
                        if valid_parent(deformers, &current, &parent) {
                            ui.selectable_value(&mut chosen, parent.clone(), parent);
                        }
                    }
                });
            if chosen != old {
                change = Some(Change::Parent(chosen));
            }
        }
        if let Some(change) = change {
            if self.undo.len() >= 8 {
                self.undo.remove(0);
            }
            self.undo.push(state.document.clone());
            self.redo.clear();
            match change {
                Change::KeyShape(keyforms, selected) => {
                    state.document["meshes"][self.mesh]["keyforms"] = keyforms;
                    self.shape = selected + 1;
                }
                Change::Parent(parent) => {
                    state.document["deformers"][self.deformer]["parent"] = parent.into()
                }
                Change::Vertex(index, x, y) => {
                    let mesh = &mut state.document["meshes"][self.mesh];
                    let vertices = if self.shape == 0 {
                        &mut mesh["vertices"]
                    } else {
                        &mut mesh["keyforms"]["vertices"][self.shape - 1]
                    };
                    vertices[index * 2] = x.into();
                    vertices[index * 2 + 1] = y.into();
                }
            }
            self.dirty = true;
        }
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
}

enum Change {
    KeyShape(Value, usize),
    Vertex(usize, f64, f64),
    Parent(String),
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
    selected: &mut usize,
    drag: &mut Option<(usize, egui::Pos2)>,
) -> Option<Change> {
    let size = egui::vec2(
        canvas["width"].as_f64()? as f32,
        canvas["height"].as_f64()? as f32,
    );
    if !size.is_finite() || size.x <= 0.0 || size.y <= 0.0 {
        return None;
    }
    let scale = (ui.available_width() / size.x).min(280.0 / size.y);
    let (rect, response) = ui.allocate_exact_size(size * scale, egui::Sense::click_and_drag());
    let painter = ui.painter_at(rect);
    painter.rect_filled(rect, 4.0, ui.visuals().extreme_bg_color);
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
            .filter(|(_, point)| point.distance(origin) <= 12.0)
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
        for triangle in indices.chunks_exact(3) {
            let vertex = |index: usize| points.get(triangle[index].as_u64()? as usize).copied();
            if let (Some(a), Some(b), Some(c)) = (vertex(0), vertex(1), vertex(2)) {
                painter.add(egui::Shape::line(
                    vec![a, b, c, a],
                    egui::Stroke::new(1.0_f32, ui.visuals().weak_text_color()),
                ));
            }
        }
    }
    for (index, point) in points.into_iter().enumerate() {
        let selected = index == *selected;
        painter.circle_filled(
            point,
            if selected { 4.0 } else { 2.0 },
            if selected {
                egui::Color32::from_rgb(244, 136, 173)
            } else {
                ui.visuals().text_color()
            },
        );
    }
    if response.drag_stopped()
        && let Some((index, point)) = drag.take()
    {
        let model = (point - rect.min) / scale;
        return Some(Change::Vertex(index, model.x.into(), model.y.into()));
    }
    None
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
        let axes = keyforms["axes"].as_array().ok_or("关键形状轴无效")?;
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
    let selected = entries.iter().position(|entry| entry.0 == key).unwrap();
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
        let Some(node) = deformers
            .iter()
            .find(|node| node["id"].as_str() == Some(next))
        else {
            return false;
        };
        next = node["parent"].as_str().unwrap_or("");
    }
    false
}

fn request(
    port: u16,
    source: &str,
    document: Option<Value>,
    build: bool,
) -> Result<Response, Box<dyn std::error::Error>> {
    use crate::legacy_projects::decode;
    let agent: ureq::Agent = ureq::Agent::config_builder()
        .proxy(None)
        .max_redirects(0)
        .http_status_as_error(false)
        .timeout_global(Some(Duration::from_secs(180)))
        .build()
        .into();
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
