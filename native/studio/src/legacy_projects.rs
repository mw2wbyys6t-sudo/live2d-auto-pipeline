use std::{
    io::{Read, Write},
    path::{Path, PathBuf},
    sync::mpsc,
    time::Duration,
};

use eframe::egui;
use serde::Deserialize;

use crate::{Stage, inference::Segmentation};

type Result<T> = std::result::Result<T, Box<dyn std::error::Error>>;

#[derive(Clone, Deserialize)]
struct Item {
    project_id: String,
    name: String,
    stage: String,
    #[serde(default)]
    original_artwork: String,
    links: Links,
}

#[derive(Clone, Deserialize)]
struct Links {
    #[serde(default)]
    layers_dirs: Option<Vec<String>>,
    #[serde(default)]
    models: Option<Vec<Model>>,
}

#[derive(Clone, Deserialize)]
struct Model {
    model3_json: String,
}

#[derive(Deserialize)]
struct Envelope<T> {
    success: bool,
    data: Option<T>,
    error: Option<String>,
}

#[derive(Deserialize)]
struct Catalog {
    projects: Option<Vec<Item>>,
}

#[derive(Deserialize)]
struct LayerIndex {
    canvas_width: Option<u32>,
    canvas_height: Option<u32>,
    layers: Vec<Layer>,
}

#[derive(Deserialize)]
struct Layer {
    name: String,
    url: String,
    draw_index: i32,
    visible: Option<bool>,
    opacity: Option<f64>,
}

pub struct Imported {
    pub name: String,
    pub source: Option<tempfile::NamedTempFile>,
    pub layers: Option<Segmentation>,
    pub model: Option<PathBuf>,
    pub stage: Stage,
}

enum Update {
    List(Vec<Item>),
    Open(Box<Imported>),
}

pub struct Library {
    pub open: bool,
    auto_loaded: bool,
    items: Vec<Item>,
    query: String,
    name: String,
    status: String,
    pending: Option<mpsc::Receiver<std::result::Result<Update, String>>>,
}

impl Default for Library {
    fn default() -> Self {
        Self {
            open: false,
            auto_loaded: false,
            items: Vec::new(),
            query: String::new(),
            name: String::new(),
            status: "准备读取本机项目库…".into(),
            pending: None,
        }
    }
}

impl Library {
    pub fn update(&mut self, ctx: &egui::Context, port: u16) -> Option<Imported> {
        let mut imported = None;
        if let Some(pending) = &self.pending {
            match pending.try_recv() {
                Ok(Ok(Update::List(items))) => {
                    self.status = format!("共 {} 个项目", items.len());
                    self.items = items;
                    self.pending = None;
                }
                Ok(Ok(Update::Open(project))) => {
                    self.status = format!("已导入 {}", project.name);
                    imported = Some(*project);
                    self.pending = None;
                    self.open = false;
                }
                Ok(Err(error)) => {
                    self.status = error;
                    self.pending = None;
                }
                Err(mpsc::TryRecvError::Disconnected) => {
                    self.status = "项目任务提前退出".into();
                    self.pending = None;
                }
                Err(mpsc::TryRecvError::Empty) => {}
            }
        }
        if !self.open {
            self.auto_loaded = false;
            return imported;
        }
        if !self.auto_loaded && self.pending.is_none() {
            self.auto_loaded = true;
            self.status = "正在连接本机服务读取项目…".into();
            self.start(ctx, move || list(port).map(Update::List));
        }
        let mut open = self.open;
        crate::theme::draw_modal_scrim(ctx);
        egui::Window::new("项目库")
            .open(&mut open)
            .collapsible(false)
            .frame(crate::theme::modal_window_frame())
            .anchor(egui::Align2::CENTER_CENTER, [0.0, 10.0])
            .default_width(560.0)
            .default_height(430.0)
            .vscroll(true)
            .show(ctx, |ui| {
                ui.horizontal(|ui| {
                    crate::theme::status_pill(ui, None, &format!("Go :{port}"));
                    if self.pending.is_some() {
                        ui.spinner();
                    }
                    ui.label(
                        egui::RichText::new(&self.status)
                            .size(11.5)
                            .color(crate::theme::text_muted()),
                    );
                    ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                        if ui
                            .add_enabled(self.pending.is_none(), egui::Button::new("刷新"))
                            .clicked()
                        {
                            self.start(ctx, move || list(port).map(Update::List));
                        }
                    });
                });
                ui.add_space(6.0);
                ui.horizontal(|ui| {
                    ui.add(
                        egui::TextEdit::singleline(&mut self.name)
                            .hint_text("输入新项目名称…")
                            .desired_width(ui.available_width() - 96.0),
                    );
                    if ui
                        .add_enabled(
                            self.pending.is_none() && !self.name.trim().is_empty(),
                            crate::theme::primary_button("新建项目"),
                        )
                        .clicked()
                    {
                        let name = self.name.trim().to_owned();
                        self.name.clear();
                        self.start(ctx, move || create(port, &name).map(Update::List));
                    }
                });
                ui.add(
                    egui::TextEdit::singleline(&mut self.query)
                        .hint_text("搜索项目名或 ID…")
                        .desired_width(f32::INFINITY),
                );
                ui.separator();
                let text = self.query.trim().to_lowercase();
                let mut selected = None;
                let filtered: Vec<_> = self
                    .items
                    .iter()
                    .filter(|item| {
                        text.is_empty()
                            || item.name.to_lowercase().contains(&text)
                            || item.project_id.to_lowercase().contains(&text)
                    })
                    .cloned()
                    .collect();
                if filtered.is_empty() && self.pending.is_none() {
                    ui.label(
                        egui::RichText::new(if self.items.is_empty() {
                            "暂无项目，可输入名称新建项目，或确认本机 Go 服务已启动。"
                        } else {
                            "没有匹配的项目。"
                        })
                        .size(12.0)
                        .color(crate::theme::text_muted()),
                    );
                }
                for item in filtered {
                    let layer_cnt = item.links.layers_dirs.as_ref().map_or(0, Vec::len);
                    let model_cnt = item.links.models.as_ref().map_or(0, Vec::len);
                    let has_art = !item.original_artwork.trim().is_empty();
                    crate::theme::card_frame().show(ui, |ui| {
                        ui.horizontal(|ui| {
                            ui.vertical(|ui| {
                                ui.label(egui::RichText::new(&item.name).strong());
                                ui.horizontal(|ui| {
                                    crate::theme::badge(
                                        ui,
                                        &item.stage,
                                        crate::theme::accent_lavender(),
                                        crate::theme::accent_lavender_bg(),
                                    );
                                    if has_art {
                                        crate::theme::badge(
                                            ui,
                                            "立绘",
                                            crate::theme::status_ok(),
                                            crate::theme::status_ok_bg(),
                                        );
                                    }
                                    if layer_cnt > 0 {
                                        crate::theme::badge(
                                            ui,
                                            &format!("图层×{layer_cnt}"),
                                            crate::theme::text_secondary(),
                                            crate::theme::bg_elevated(),
                                        );
                                    }
                                    if model_cnt > 0 {
                                        crate::theme::badge(
                                            ui,
                                            &format!("模型×{model_cnt}"),
                                            crate::theme::accent_coral(),
                                            crate::theme::badge_coral_bg(),
                                        );
                                    }
                                });
                            });
                            ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                                if ui
                                    .add_enabled(
                                        self.pending.is_none(),
                                        crate::theme::accent_outline_button("打开"),
                                    )
                                    .on_hover_text(&item.project_id)
                                    .clicked()
                                {
                                    selected = Some(item);
                                }
                            });
                        });
                    });
                }
                if let Some(item) = selected {
                    self.start(ctx, move || {
                        import(port, item).map(|project| Update::Open(Box::new(project)))
                    });
                }
            });
        self.open = open;
        imported
    }

    fn start(
        &mut self,
        ctx: &egui::Context,
        load: impl FnOnce() -> Result<Update> + Send + 'static,
    ) {
        let (send, receive) = mpsc::channel();
        self.pending = Some(receive);
        let ctx = ctx.clone();
        std::thread::spawn(move || {
            let _ = send.send(load().map_err(|error| error.to_string()));
            ctx.request_repaint();
        });
    }
}

fn agent() -> ureq::Agent {
    crate::api::agent(Duration::from_secs(20))
}

pub(crate) fn decode<T: serde::de::DeserializeOwned>(
    mut response: ureq::http::Response<ureq::Body>,
) -> Result<T> {
    let mut bytes = Vec::new();
    response
        .body_mut()
        .as_reader()
        .take(4 * 1024 * 1024 + 1)
        .read_to_end(&mut bytes)?;
    if bytes.len() > 4 * 1024 * 1024 {
        return Err("项目索引过大".into());
    }
    let data: Envelope<T> = serde_json::from_slice(&bytes)?;
    if data.success {
        data.data.ok_or_else(|| "服务没有返回项目数据".into())
    } else {
        Err(data.error.unwrap_or_else(|| "项目请求失败".into()).into())
    }
}

pub fn snapshot(port: u16, id: &str, folder: &Path) -> Result<PathBuf> {
    if id.is_empty() || matches!(id, "." | "..") {
        return Err("项目 ID 无效".into());
    }
    let mut url = url::Url::parse(&format!("http://127.0.0.1:{port}/api/projects/"))?;
    url.path_segments_mut()
        .map_err(|_| "项目地址无效")?
        .pop_if_empty()
        .push(id);
    let item: Item = decode(agent().get(url.as_str()).call()?)?;
    let imported = import(port, item)?;
    crate::project::save(
        folder,
        imported.source.as_ref().map(|file| file.path()),
        imported.layers.map(std::sync::Arc::new),
        crate::project::Settings {
            identity: None,
            stage: imported.stage,
            selected_layer: None,
            show_source: imported.source.is_some(),
            zoom: 1.0,
            checkerboard: true,
            model_manifest: None,runtime_model:imported.model,motion:None,bindings:Default::default(),
        },
    )
}

fn list(port: u16) -> Result<Vec<Item>> {
    let catalog: Catalog = decode(
        agent()
            .get(format!("http://127.0.0.1:{port}/api/projects"))
            .call()?,
    )?;
    Ok(catalog.projects.unwrap_or_default())
}

fn create(port: u16, name: &str) -> Result<Vec<Item>> {
    let _: Item = decode(
        agent()
            .post(format!("http://127.0.0.1:{port}/api/projects"))
            .header("Content-Type", "application/json")
            .send(serde_json::json!({"name":name,"stage":"creation"}).to_string())?,
    )?;
    list(port)
}

pub(crate) fn download(
    client: &ureq::Agent,
    port: u16,
    reference: &str,
    file: &mut impl Write,
    budget: &mut u64,
) -> Result<()> {
    let base = url::Url::parse(&format!("http://127.0.0.1:{port}"))?;
    let url = base.join(reference)?;
    if !reference.starts_with("/output/")
        || url.origin() != base.origin()
        || !url.path().starts_with("/output/")
    {
        return Err("素材地址必须是本机旧服务的产物路径".into());
    }
    let mut response = client.get(url.as_str()).call()?;
    let bytes = std::io::copy(&mut response.body_mut().as_reader().take(*budget + 1), file)?;
    *budget = budget.checked_sub(bytes).ok_or("项目素材超过下载预算")?;
    Ok(())
}

fn import(port: u16, item: Item) -> Result<Imported> {
    let client = agent();
    let mut budget = 128 * 1024 * 1024;
    let mut source = None;
    if item.original_artwork.starts_with("/output/") || Path::new(&item.original_artwork).is_file()
    {
        let mut temp = tempfile::Builder::new().suffix(".png").tempfile()?;
        if item.original_artwork.starts_with("/output/") {
            download(
                &client,
                port,
                &item.original_artwork,
                &mut temp,
                &mut budget,
            )?;
            let image = crate::inference::open_image(temp.path())?;
            temp.as_file_mut().set_len(0)?;
            std::io::Seek::rewind(temp.as_file_mut())?;
            image.write_to(&mut temp, image::ImageFormat::Png)?;
        } else {
            crate::inference::open_image(Path::new(&item.original_artwork))?
                .write_to(&mut temp, image::ImageFormat::Png)?;
        }
        source = Some(temp);
    }
    let dir = item.links.layers_dirs.as_ref().and_then(|dirs| dirs.last());
    let layers = dir
        .map(|dir| import_layers(&client, port, dir, &mut budget))
        .transpose()?;
    if !item.original_artwork.is_empty() && source.is_none() && layers.is_none() {
        return Err("项目的原始立绘已不可用".into());
    }
    let stage = match item.stage.as_str() {
        "layers" => Stage::Layers,
        "modeling" => Stage::Rig,
        "animation" => Stage::Motion,
        "debug" => Stage::Debug,
        _ => Stage::Create,
    };
    let model = item
        .links
        .models
        .and_then(|models| models.into_iter().last())
        .map(|model| PathBuf::from(model.model3_json))
        .filter(|path| path.is_file());
    Ok(Imported {
        name: item.name,
        source,
        layers,
        model,
        stage,
    })
}

pub fn import_psd(port: u16, path: &Path) -> Result<Segmentation> {
    #[derive(Deserialize)]
    struct Import {
        canvas: [u32; 2],
        layers: Vec<PsdLayer>,
    }
    #[derive(Deserialize)]
    struct PsdLayer {
        name: String,
        url: String,
        #[serde(default)]
        group_path: String,
    }
    let client: ureq::Agent = crate::api::agent(Duration::from_secs(180));
    let form = ureq::unversioned::multipart::Form::new()
        .text("preset", "full")
        .file("file", path)?;
    let result: Import = decode(
        client
            .post(format!("http://127.0.0.1:{port}/api/import/psd"))
            .send(form)?,
    )?;
    let [width, height] = result.canvas;
    if result.layers.is_empty()
        || result.layers.len() > 128
        || u64::from(width) * u64::from(height)
            > (128 * 1024 * 1024) / 4 / (result.layers.len() as u64 + 1)
    {
        return Err("PSD 图层为空或超出原生工作台内存预算".into());
    }
    let staging = tempfile::tempdir()?;
    let mut budget = 128 * 1024 * 1024;
    let mut entries = Vec::with_capacity(result.layers.len());
    for (index, layer) in result.layers.into_iter().enumerate() {
        let file = format!("{index:03}.png");
        download(
            &client,
            port,
            &layer.url,
            &mut std::fs::File::create(staging.path().join(&file))?,
            &mut budget,
        )?;
        let name = if layer.group_path.is_empty() {
            layer.name
        } else {
            format!("{}/{}", layer.group_path, layer.name)
        };
        entries.push(serde_json::json!({"name":name, "file":file}));
    }
    let manifest = staging.path().join("layers.json");
    serde_json::to_writer(
        std::fs::File::create(&manifest)?,
        &serde_json::json!({
            "model": "PSD 兼容导入", "canvas": [width,height], "layers": entries,
        }),
    )?;
    Segmentation::reopen(&manifest)
}

#[derive(Clone, Debug)]
pub(crate) struct ImportedModel {
    pub name: String,
    pub model3_url: String,
    pub model3_json: String,
    pub core_consistency: Option<bool>,
}

pub(crate) fn parse_import_model(data: &serde_json::Value) -> std::result::Result<ImportedModel, String> {
    let model = data
        .get("models")
        .and_then(serde_json::Value::as_array)
        .and_then(|models| models.first())
        .ok_or("模型包中未找到可用模型")?;
    let model3_url = model
        .get("model3_url")
        .and_then(serde_json::Value::as_str)
        .filter(|value| value.starts_with("/output/"))
        .ok_or("模型包未返回有效的 model3_url")?;
    let model3_json = model
        .get("model3_json")
        .and_then(serde_json::Value::as_str)
        .unwrap_or(model3_url);
    let name = model
        .get("name")
        .and_then(serde_json::Value::as_str)
        .unwrap_or("导入模型");
    let core_consistency = model
        .get("core_consistency")
        .and_then(serde_json::Value::as_bool);
    Ok(ImportedModel {
        name: name.to_owned(),
        model3_url: model3_url.to_owned(),
        model3_json: model3_json.to_owned(),
        core_consistency,
    })
}

/// 通过 Go `/api/import/model` 校验并导入模型 ZIP（与最新 Web 工作台一致）。
pub(crate) fn import_model_zip(port: u16, path: &Path) -> std::result::Result<ImportedModel, String> {
    let meta = std::fs::metadata(path)
        .map_err(|error| format!("无法读取模型包 {}：{error}", path.display()))?;
    if !meta.is_file() || meta.len() > 128 * 1024 * 1024 {
        return Err("请选择不超过 128 MiB 的 Live2D 模型 ZIP".into());
    }
    let is_zip = path
        .extension()
        .and_then(|value| value.to_str())
        .is_some_and(|extension| extension.eq_ignore_ascii_case("zip"));
    if !is_zip {
        return Err("仅支持 .zip 模型包导入".into());
    }
    let form = ureq::unversioned::multipart::Form::new()
        .file("file", path)
        .map_err(|error| error.to_string())?;
    let response = crate::api::agent(Duration::from_secs(300))
        .post(format!("http://127.0.0.1:{port}/api/import/model"))
        .send(form)
        .map_err(|error| error.to_string())?;
    let data: serde_json::Value = crate::api::decode_envelope(response)?;
    parse_import_model(&data)
}

/// 导入生产工作台副本：按 layers_dir 下载图层，并可选下载源图。
pub(crate) fn import_workbench(
    port: u16,
    layers_dir: &str,
    image_url: Option<&str>,
) -> Result<(Option<tempfile::NamedTempFile>, Segmentation)> {
    let client = crate::api::agent(Duration::from_secs(180));
    let mut budget = 128 * 1024 * 1024;
    let mut source = None;
    if let Some(reference) = image_url.filter(|value| value.starts_with("/output/")) {
        let mut temp = tempfile::Builder::new().suffix(".png").tempfile()?;
        download(&client, port, reference, &mut temp, &mut budget)?;
        let image = crate::inference::open_image(temp.path())?;
        temp.as_file_mut().set_len(0)?;
        std::io::Seek::rewind(temp.as_file_mut())?;
        image.write_to(&mut temp, image::ImageFormat::Png)?;
        source = Some(temp);
    }
    let layers = import_layers(&client, port, layers_dir, &mut budget)?;
    Ok((source, layers))
}

pub(crate) fn import_layers(
    client: &ureq::Agent,
    port: u16,
    dir: &str,
    budget: &mut u64,
) -> Result<Segmentation> {
    let mut index: LayerIndex = decode(
        client
            .get(format!("http://127.0.0.1:{port}/api/layers"))
            .query("dir", dir)
            .call()?,
    )?;
    if index.layers.is_empty() || index.layers.len() > 128 {
        return Err("旧项目图层数须为 1 到 128".into());
    }
    index.layers.sort_by_key(|layer| layer.draw_index);
    let staging = tempfile::tempdir()?;
    let mut entries = Vec::new();
    let mut size = index.canvas_width.zip(index.canvas_height);
    for (i, layer) in index.layers.iter().enumerate() {
        let name = format!("{i:03}.png");
        let path = staging.path().join(&name);
        download(
            client,
            port,
            &layer.url,
            &mut std::fs::File::create(&path)?,
            budget,
        )?;
        if size.is_none() {
            size = Some(
                crate::inference::open_image(&path)?
                    .into_rgba8()
                    .dimensions(),
            );
        }
        entries.push(serde_json::json!({
            "name": layer.name, "file": name, "visible": layer.visible.unwrap_or(true),
            "opacity": (layer.opacity.unwrap_or(1.0).clamp(0.0, 1.0) * 255.0).round() as u8,
        }));
    }
    let (width, height) = size.ok_or("缺少旧项目画布尺寸")?;
    let manifest = staging.path().join("layers.json");
    serde_json::to_writer(
        std::fs::File::create(&manifest)?,
        &serde_json::json!({
            "model":"旧版项目", "canvas":[width,height], "layers": entries,
        }),
    )?;
    Segmentation::reopen(&manifest)
}
