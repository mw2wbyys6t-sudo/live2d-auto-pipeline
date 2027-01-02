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
            stage: imported.stage,
            selected_layer: None,
            show_source: imported.source.is_some(),
            zoom: 1.0,
            checkerboard: true,
            model_manifest: None,
            ..crate::project::Settings::default()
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
    // Prefer the lossless path for raster layers, including hidden parts.
    // The compatibility service renders complex Photoshop effects into PNG.
    if let Ok(doc) = Segmentation::import_psd(path) {
        return Ok(doc);
    }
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
    // The bridge already emits reversed(psd_tools leaves), bottom to top.
    for (index, layer) in result.layers.into_iter().enumerate() {
        let file = format!("{index:03}.png");
        download(
            &client,
            port,
            &layer.url,
            &mut std::fs::File::create(staging.path().join(&file))?,
            &mut budget,
        )?;
        entries.push(serde_json::json!({
            "name": layer.name, "group_path": layer.group_path, "file": file
        }));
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

const MAX_MODEL_ZIP: u64 = 128 * 1024 * 1024;

fn plain_zip(path: &Path) -> bool {
    path.extension()
        .is_some_and(|extension| extension.eq_ignore_ascii_case("zip"))
}

fn volume_number(suffix: &str) -> Option<u16> {
    if suffix.len() != 3 || !suffix.bytes().all(|b| b.is_ascii_digit()) {
        return None;
    }
    suffix.parse().ok().filter(|&n| n != 0)
}

fn split_zip_name(path: &Path) -> Option<(&str, u16)> {
    let (name, suffix) = path.file_name()?.to_str()?.rsplit_once('.')?;
    if !plain_zip(Path::new(name)) {
        return None;
    }
    Some((name, volume_number(suffix)?))
}

pub(crate) fn is_model_zip(path: &Path) -> bool {
    plain_zip(path) || split_zip_name(path).is_some()
}

fn register_volume(
    parts: &mut std::collections::BTreeMap<u16, PathBuf>,
    name: &str,
    path: PathBuf,
) -> std::result::Result<(), String> {
    let Some((stem, suffix)) = path
        .file_name()
        .and_then(|s| s.to_str())
        .and_then(|s| s.rsplit_once('.'))
    else {
        return Ok(());
    };
    if !stem.eq_ignore_ascii_case(name)
        || suffix.is_empty()
        || !suffix.bytes().all(|b| b.is_ascii_digit())
    {
        return Ok(());
    }
    let n = volume_number(suffix)
        .ok_or_else(|| format!("分卷编号须为 .001 到 .999，发现 {stem}.{suffix}"))?;
    if parts.insert(n, path).is_some() {
        return Err(format!("模型 ZIP 存在重复分卷 .{n:03}"));
    }
    Ok(())
}

/// A consecutive prefix can still be missing its last volume. A byte-split ZIP
/// must end with the ZIP end record and its optional comment. The existing
/// importer remains responsible for validating and extracting individual entries.
fn check_split_zip_end(file: &mut std::fs::File) -> Result<()> {
    use std::io::{Seek, SeekFrom};
    const END_LEN: usize = 22;
    let tail_len = file
        .stream_position()?
        .min(END_LEN as u64 + u16::MAX as u64);
    file.seek(SeekFrom::End(-(tail_len as i64)))?;
    let mut tail = vec![0; tail_len as usize];
    file.read_exact(&mut tail)?;
    let (_, end) = tail
        .windows(END_LEN)
        .enumerate()
        .rev()
        .find(|(pos, bytes)| {
            bytes.starts_with(b"PK\x05\x06")
                && pos + END_LEN + usize::from(u16::from_le_bytes([bytes[20], bytes[21]]))
                    == tail.len()
        })
        .ok_or("未找到完整 ZIP 结尾，请检查末卷是否缺失或损坏")?;
    if end[4..8] != [0; 4] {
        return Err("仅支持按字节拆分的 .zip.001 系列，请先将跨磁盘 ZIP 合并为普通 ZIP".into());
    }
    file.rewind()?;
    Ok(())
}

fn regular_volume(meta: &std::fs::Metadata) -> bool {
    #[cfg(windows)]
    {
        use std::os::windows::fs::MetadataExt;
        const FILE_ATTRIBUTE_REPARSE_POINT: u32 = 0x400;
        if meta.file_attributes() & FILE_ATTRIBUTE_REPARSE_POINT != 0 {
            return false;
        }
    }
    meta.is_file() && meta.len() > 0
}

fn assemble_split_zip(path: &Path) -> Result<std::fs::File> {
    let (name, selected) = split_zip_name(path).ok_or("请选择 .zip 或 .zip.001 系列模型包")?;
    let dir = path
        .parent()
        .filter(|p| !p.as_os_str().is_empty())
        .unwrap_or_else(|| Path::new("."));
    let mut parts = std::collections::BTreeMap::new();
    for entry in std::fs::read_dir(dir)? {
        register_volume(&mut parts, name, entry?.path())?;
    }
    if !parts.contains_key(&selected) || std::fs::symlink_metadata(path).is_err() {
        return Err(format!("所选分卷 .{selected:03} 不存在或不是文件").into());
    }
    let mut remaining = MAX_MODEL_ZIP;
    let mut plan = Vec::with_capacity(parts.len());
    for (expected, (number, part)) in (1u16..).zip(parts) {
        if number != expected {
            return Err(
                format!("模型 ZIP 缺少分卷 .{expected:03}，请将所有分卷放在同一目录").into(),
            );
        }
        let meta = std::fs::symlink_metadata(&part)?;
        if !regular_volume(&meta) {
            return Err(format!("分卷 .{number:03} 须为非空普通文件，不能是链接或目录").into());
        }
        remaining = remaining
            .checked_sub(meta.len())
            .ok_or("模型 ZIP 全部分卷合计不得超过 128 MiB")?;
        plan.push((part, meta.len()));
    }

    // Keep the temporary joined archive anonymous. It is never written beside
    // the user's originals, and dropping the upload closes it on every path.
    let mut joined = tempfile::tempfile()?;
    let mut options = std::fs::OpenOptions::new();
    options.read(true);
    #[cfg(windows)]
    {
        use std::os::windows::fs::OpenOptionsExt;
        // Do not follow a link substituted between enumeration and opening.
        const FILE_FLAG_OPEN_REPARSE_POINT: u32 = 0x0020_0000;
        options.custom_flags(FILE_FLAG_OPEN_REPARSE_POINT);
    }
    for (part, len) in plan {
        let mut source = options.open(&part)?;
        let opened = source.metadata()?;
        if !regular_volume(&opened)
            || opened.len() != len
            || std::io::copy(&mut (&mut source).take(len), &mut joined)? != len
            || source.read(&mut [0])? != 0
        {
            return Err(format!("读取时分卷已变化，请重试：{}", part.display()).into());
        }
    }
    check_split_zip_end(&mut joined)?;
    Ok(joined)
}

/// Send a normal ZIP or joined byte-split ZIP through the same local validation path.
pub(crate) fn import_model_zip(
    port: u16,
    path: &Path,
) -> std::result::Result<ImportedModel, String> {
    use ureq::unversioned::multipart::{Form, Part};
    let form = if plain_zip(path) {
        let meta = std::fs::metadata(path)
            .map_err(|error| format!("无法读取模型包 {}：{error}", path.display()))?;
        if !meta.is_file() || meta.len() == 0 || meta.len() > MAX_MODEL_ZIP {
            return Err("请选择不超过 128 MiB 的非空 Live2D 模型 ZIP".into());
        }
        Form::new()
            .file("file", path)
            .map_err(|error| error.to_string())?
    } else {
        let file =
            assemble_split_zip(path).map_err(|error| format!("无法合并模型分卷：{error}"))?;
        let part = Part::owned_reader(file)
            .file_name("model.zip")
            .mime_str("application/zip")
            .map_err(|error| error.to_string())?;
        Form::new().part("file", part)
    };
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

#[cfg(test)]
mod model_zip_tests {
    use super::*;
    use std::fs;

    // Stored ZIP containing an empty a.txt, followed by a four-byte comment.
    fn tiny_zip() -> Vec<u8> {
        let mut bytes = vec![0; 112];
        bytes[0..5].copy_from_slice(b"PK\x03\x04\x14");
        bytes[12] = 0x21;
        bytes[26] = 5;
        bytes[30..35].copy_from_slice(b"a.txt");
        bytes[35..43].copy_from_slice(b"PK\x01\x02\x14\x00\x14\x00");
        bytes[49] = 0x21;
        bytes[63] = 5;
        bytes[75] = 0x80;
        bytes[76] = 1;
        bytes[81..86].copy_from_slice(b"a.txt");
        bytes[86..90].copy_from_slice(b"PK\x05\x06");
        bytes[94] = 1;
        bytes[96] = 1;
        bytes[98] = 51;
        bytes[102] = 35;
        bytes[106] = 4;
        bytes[108..].copy_from_slice(b"test");
        bytes
    }

    #[test]
    fn routes_plain_zip_and_only_three_digit_zip_volumes() {
        for name in ["模型.ZIP", "a.b.zip.001", "a.ZiP.003", "a.zip.999"] {
            assert!(is_model_zip(Path::new(name)), "{name}");
        }
        for name in [
            "a.zip.0",
            "a.zip.000",
            "a.zip.01",
            "a.zip.1000",
            "a.001",
            "a.zip.+01",
            "a.zip.001.bak",
            "a.rar.001",
            "a.zip.一二三",
            "a.zip.1.001",
        ] {
            assert!(!is_model_zip(Path::new(name)), "{name}");
        }
    }

    #[test]
    fn selecting_any_volume_preserves_bytes_and_does_not_touch_neighbor_files() {
        let dir = tempfile::tempdir().unwrap();
        let bytes = tiny_zip();
        // Deliberately split inside both ZIP signatures and create volumes out of order.
        let chunks = [&bytes[..1], &bytes[1..88], &bytes[88..]];
        let volume = |i: usize| dir.path().join(format!("角色.v2.ZIP.{i:03}"));
        for i in [3, 1, 2] {
            fs::write(volume(i), chunks[i - 1]).unwrap();
        }
        for other in [
            "角色.v2.ZIP",
            "角色.v2.ZIP.004.bak",
            "角色.ZIP.004",
            "角色.v2.ZIP.note",
        ] {
            fs::write(dir.path().join(other), b"unrelated").unwrap();
        }
        for i in 1..=3 {
            let mut result = Vec::new();
            assemble_split_zip(&volume(i))
                .unwrap()
                .read_to_end(&mut result)
                .unwrap();
            assert_eq!(result, bytes);
            assert_eq!(fs::read(volume(i)).unwrap(), chunks[i - 1]);
        }
        assert_eq!(
            fs::read(dir.path().join("角色.v2.ZIP")).unwrap(),
            b"unrelated"
        );
        assert_eq!(fs::read_dir(dir.path()).unwrap().count(), 7);
    }

    #[test]
    fn rejects_missing_first_middle_selected_and_truncated_last_volume() {
        let dir = tempfile::tempdir().unwrap();
        let volume = |i: usize| dir.path().join(format!("avatar.zip.{i:03}"));
        let bytes = tiny_zip();
        fs::write(volume(3), &bytes[80..]).unwrap();
        let failure = |i| assemble_split_zip(&volume(i)).unwrap_err().to_string();
        assert!(failure(3).contains(".001"));
        fs::write(volume(1), &bytes[..30]).unwrap();
        assert!(failure(1).contains(".002"));
        assert!(failure(2).contains("所选"));
        fs::write(volume(2), &bytes[30..80]).unwrap();
        fs::write(volume(3), &bytes[80..111]).unwrap();
        assert!(failure(2).contains("末卷"));
        fs::write(volume(3), &bytes[80..]).unwrap();
        assert!(assemble_split_zip(&volume(1)).is_ok());
    }

    #[test]
    fn rejects_duplicate_and_overflow_indices_even_on_case_insensitive_hosts() {
        let mut parts = std::collections::BTreeMap::new();
        register_volume(&mut parts, "a.zip", "a.zip.001".into()).unwrap();
        assert!(
            register_volume(&mut parts, "a.zip", "A.ZIP.001".into())
                .unwrap_err()
                .contains("重复")
        );
        for name in [
            "a.zip.000",
            "a.zip.01",
            "a.zip.0001",
            "a.zip.99999999999999999999",
        ] {
            assert!(register_volume(&mut parts, "a.zip", name.into()).is_err());
        }
    }

    #[test]
    fn rejects_empty_non_file_and_oversize_volumes_before_upload() {
        let dir = tempfile::tempdir().unwrap();
        let first = dir.path().join("a.zip.001");
        let second = dir.path().join("a.zip.002");
        fs::write(&first, [1]).unwrap();
        fs::write(&second, []).unwrap();
        assert!(
            assemble_split_zip(&first)
                .unwrap_err()
                .to_string()
                .contains("非空")
        );
        fs::File::create(&second)
            .unwrap()
            .set_len(MAX_MODEL_ZIP)
            .unwrap();
        assert!(
            assemble_split_zip(&second)
                .unwrap_err()
                .to_string()
                .contains("128 MiB")
        );
        fs::remove_file(&second).unwrap();
        fs::create_dir(&second).unwrap();
        assert!(
            assemble_split_zip(&first)
                .unwrap_err()
                .to_string()
                .contains("目录")
        );
        let plain = dir.path().join("plain.zip");
        fs::File::create(&plain)
            .unwrap()
            .set_len(MAX_MODEL_ZIP + 1)
            .unwrap();
        assert!(import_model_zip(0, &plain).unwrap_err().contains("128 MiB"));
    }

    #[test]
    fn rejects_multi_disk_zip_format_and_broken_end_record() {
        let dir = tempfile::tempdir().unwrap();
        let path = dir.path().join("a.zip.001");
        let mut bytes = tiny_zip();
        bytes[90] = 1;
        fs::write(&path, bytes).unwrap();
        assert!(
            assemble_split_zip(&path)
                .unwrap_err()
                .to_string()
                .contains("跨磁盘")
        );
        fs::write(&path, b"PK\x03\x04incomplete archive").unwrap();
        assert!(
            assemble_split_zip(&path)
                .unwrap_err()
                .to_string()
                .contains("末卷")
        );
    }

    #[test]
    fn recognizes_the_longest_zip_comment_without_scanning_the_whole_archive() {
        let dir = tempfile::tempdir().unwrap();
        let mut bytes = tiny_zip();
        bytes[106..108].copy_from_slice(&u16::MAX.to_le_bytes());
        bytes.resize(108 + usize::from(u16::MAX), b'x');
        let first = dir.path().join("comment.zip.001");
        fs::write(&first, &bytes[..100]).unwrap();
        fs::write(dir.path().join("comment.zip.002"), &bytes[100..]).unwrap();
        let mut actual = Vec::new();
        assemble_split_zip(&first)
            .unwrap()
            .read_to_end(&mut actual)
            .unwrap();
        assert_eq!(actual, bytes);
    }

    #[test]
    #[ignore = "requires an isolated loopback backend and a private model ZIP fixture"]
    fn local_model_zip_import() {
        let path = PathBuf::from(std::env::var_os("STUDIO_ZIP_FIXTURE").unwrap());
        let port = std::env::var("STUDIO_ZIP_PORT").unwrap().parse().unwrap();
        let output = PathBuf::from(std::env::var_os("STUDIO_ZIP_OUTPUT").unwrap());
        let token = std::env::var("STUDIO_ZIP_TOKEN").unwrap();
        assert!(is_model_zip(&path));
        crate::api::configure(Some(crate::api::Session {
            port,
            token: Some(token),
        }));
        let result = import_model_zip(port, &path);
        crate::api::configure(None);
        let model = result.unwrap();
        let manifest = Path::new(&model.model3_json).canonicalize().unwrap();
        assert!(manifest.starts_with(output.canonicalize().unwrap()) && manifest.is_file());
        assert!(model.model3_url.starts_with("/output/"));
        assert_eq!(model.core_consistency, Some(true));
        assert!(!model.name.is_empty());
    }
}
