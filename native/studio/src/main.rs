#![cfg_attr(all(windows, not(debug_assertions)), windows_subsystem = "windows")]

mod compatibility;
mod generation;
mod inference;
mod legacy_projects;
mod motion;
mod paint;
mod project;
mod psd;
mod recent;
mod rig;
mod runtime_tools;
#[cfg(windows)]
mod tray;

use std::{
    path::{Path, PathBuf},
    process::ExitCode,
    sync::{Arc, mpsc},
};

use eframe::egui;
use image::RgbaImage;
use inference::Segmentation;

fn main() -> ExitCode {
    let args: Vec<_> = std::env::args_os().skip(1).collect();
    if let [command, port, file, output] = args.as_slice()
        && command == "--import-legacy-psd"
    {
        let result = port
            .to_string_lossy()
            .parse::<u16>()
            .map_err(|error| error.to_string())
            .and_then(|port| {
                legacy_projects::import_psd(port, Path::new(file))
                    .and_then(|doc| doc.export(Path::new(output)))
                    .map_err(|error| error.to_string())
            });
        return match result {
            Ok(folder) => {
                println!("{}", folder.display());
                ExitCode::SUCCESS
            }
            Err(error) => {
                eprintln!("{error}");
                ExitCode::FAILURE
            }
        };
    }
    if let [command, port, id, output] = args.as_slice()
        && command == "--import-legacy-project"
    {
        let result = port
            .to_string_lossy()
            .parse::<u16>()
            .map_err(|error| error.to_string())
            .and_then(|port| {
                legacy_projects::snapshot(port, &id.to_string_lossy(), Path::new(output))
                    .map_err(|error| error.to_string())
            });
        return match result {
            Ok(path) => {
                println!("{}", path.display());
                ExitCode::SUCCESS
            }
            Err(error) => {
                eprintln!("{error}");
                ExitCode::FAILURE
            }
        };
    }
    if let [command, image, manifest, runtime, output] = args.as_slice() {
        if command == "--segment" {
            return match inference::segment(
                Path::new(image),
                Path::new(manifest),
                Path::new(runtime),
            )
            .and_then(|result| result.export(Path::new(output)))
            {
                Ok(folder) => {
                    println!("{}", folder.display());
                    ExitCode::SUCCESS
                }
                Err(error) => {
                    eprintln!("{error}");
                    ExitCode::FAILURE
                }
            };
        }
    }
    if let [command, manifest, output] = args.as_slice()
        && command == "--psd"
    {
        return match Segmentation::reopen(Path::new(manifest))
            .and_then(|doc| Ok(psd::export(&doc, Path::new(output))?))
        {
            Ok(file) => {
                println!("{}", file.display());
                ExitCode::SUCCESS
            }
            Err(error) => {
                eprintln!("{error}");
                ExitCode::FAILURE
            }
        };
    }
    if let [command, file, output] = args.as_slice()
        && command == "--import-psd"
    {
        return match Segmentation::import_psd(Path::new(file))
            .and_then(|doc| doc.export(Path::new(output)))
        {
            Ok(folder) => {
                println!("{}", folder.display());
                ExitCode::SUCCESS
            }
            Err(error) => {
                eprintln!("{error}");
                ExitCode::FAILURE
            }
        };
    }
    let opening_psd = match args.as_slice() {
        [cmd, file] if cmd == "--open-psd" => Some(PathBuf::from(file)),
        _ => None,
    };
    let (image, manifest, runtime) = match args.as_slice() {
        [] => (None, None, inference::default_runtime()),
        _ if opening_psd.is_some() => (None, None, inference::default_runtime()),
        [command, image, manifest, runtime] if command == "--open" => (
            Some(PathBuf::from(image)),
            Some(PathBuf::from(manifest)),
            PathBuf::from(runtime),
        ),
        _ => {
            eprintln!(
                "Usage: pygmalion-native-studio [--open IMAGE MODEL_JSON ONNX_RUNTIME | --segment IMAGE MODEL_JSON ONNX_RUNTIME OUTPUT_FOLDER]"
            );
            return ExitCode::FAILURE;
        }
    };
    let viewport = egui::ViewportBuilder::default()
        .with_inner_size([1140.0, 760.0])
        .with_min_inner_size([840.0, 560.0]);
    let options = eframe::NativeOptions {
        viewport,
        ..Default::default()
    };
    match eframe::run_native(
        "Pygmalion Studio",
        options,
        Box::new(move |cc| {
            install_system_font(&cc.egui_ctx);
            install_theme(&cc.egui_ctx);
            let mut studio = Studio::new(&cc.egui_ctx, image, manifest, runtime);
            if let Some(path) = opening_psd {
                studio.home = false;
                studio.apply_path(&cc.egui_ctx, PathAction::ImportPsd, path);
            }
            #[cfg(windows)]
            match tray::Tray::create(&cc.egui_ctx) {
                Ok(icon) => studio.tray = Some(icon),
                Err(error) => studio.error = Some(format!("系统托盘启动失败：{error}")),
            }
            studio.load_startup_art(&cc.egui_ctx);
            Ok(Box::new(studio))
        }),
    ) {
        Ok(()) => ExitCode::SUCCESS,
        Err(error) => {
            eprintln!("{error}");
            ExitCode::FAILURE
        }
    }
}

fn install_theme(ctx: &egui::Context) {
    use egui::Color32;
    let mut visuals = egui::Visuals::dark();
    visuals.panel_fill = Color32::from_rgb(25, 24, 43);
    visuals.window_fill = Color32::from_rgb(33, 31, 54);
    visuals.extreme_bg_color = Color32::from_rgb(17, 16, 31);
    visuals.faint_bg_color = Color32::from_rgb(37, 34, 61);
    visuals.selection.bg_fill = Color32::from_rgb(81, 62, 132);
    visuals.widgets.inactive.weak_bg_fill = Color32::from_rgb(44, 40, 71);
    visuals.widgets.hovered.weak_bg_fill = Color32::from_rgb(66, 53, 107);
    visuals.widgets.active.weak_bg_fill = Color32::from_rgb(93, 70, 149);
    ctx.set_visuals(visuals);
    ctx.style_mut(|style| {
        style.spacing.item_spacing = egui::vec2(8.0, 7.0);
        style.spacing.button_padding = egui::vec2(10.0, 5.0);
    });
}

fn install_system_font(ctx: &egui::Context) {
    let mut candidates = vec![
        PathBuf::from("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"),
        PathBuf::from("/System/Library/Fonts/PingFang.ttc"),
    ];
    if let Some(windows) = std::env::var_os("WINDIR") {
        candidates.insert(0, PathBuf::from(windows).join("Fonts/msyh.ttc"));
    }
    if let Some(bytes) = candidates.iter().find_map(|path| std::fs::read(path).ok()) {
        let mut fonts = egui::FontDefinitions::default();
        fonts.font_data.insert(
            "system-chinese".into(),
            Arc::new(egui::FontData::from_owned(bytes)),
        );
        for family in [egui::FontFamily::Proportional, egui::FontFamily::Monospace] {
            fonts
                .families
                .entry(family)
                .or_default()
                .push("system-chinese".into());
        }
        ctx.set_fonts(fonts);
    }
}

enum JobResult {
    Segmented(Result<Segmentation, String>),
    Reopened(Result<Segmentation, String>, recent::Entry),
    Exported(Result<PathBuf, String>),
    ProjectSaved(Result<PathBuf, String>),
    ProjectOpened(
        Result<(project::Project, Option<RgbaImage>), String>,
        recent::Entry,
    ),
}

#[derive(Clone, Copy, PartialEq, serde::Deserialize, serde::Serialize)]
enum PathAction {
    Image,
    Manifest,
    Runtime,
    Reopen,
    ImportPng,
    ImportPsd,
    ImportComplexPsd,
    OpenProject,
    SaveProject,
    Export,
    ExportPsd,
}

impl PathAction {
    fn title(self) -> &'static str {
        match self {
            Self::Image => "打开立绘",
            Self::Manifest => "选择分层模型",
            Self::Runtime => "选择运行时库",
            Self::Reopen => "打开已保存图层",
            Self::ImportPng => "导入 PNG 图层目录",
            Self::ImportPsd => "导入 PSD",
            Self::ImportComplexPsd => "导入分组 PSD（本机兼容服务）",
            Self::OpenProject => "打开本地项目",
            Self::SaveProject => "将本地项目另存为快照",
            Self::Export => "选择 PNG 导出目录",
            Self::ExportPsd => "选择 PSD 导出目录",
        }
    }
}

#[derive(Clone, Copy, PartialEq, serde::Deserialize, serde::Serialize)]
enum Stage {
    Create,
    Layers,
    Rig,
    Motion,
    Debug,
}

impl Stage {
    const ALL: [(Self, &'static str); 5] = [
        (Self::Create, "创作"),
        (Self::Layers, "分层"),
        (Self::Rig, "建模"),
        (Self::Motion, "动画"),
        (Self::Debug, "调试"),
    ];
}

struct Studio {
    home: bool,
    paint: Option<paint::Editor>,
    project_library: legacy_projects::Library,
    generation: generation::Panel,
    painted_source: Option<tempfile::NamedTempFile>,
    stage: Stage,
    zoom: f32,
    checkerboard: bool,
    layer_search: String,
    recent: Vec<recent::Entry>,
    mascot: Option<egui::TextureHandle>,
    startup: Option<mpsc::Receiver<Result<RgbaImage, String>>>,
    motion: motion::Editor,
    rig: rig::Editor,
    tools: runtime_tools::Tools,
    #[cfg(windows)]
    tray: Option<tray::Tray>,
    compatibility: compatibility::Workbench,
    image: Option<PathBuf>,
    manifest: Option<PathBuf>,
    runtime: PathBuf,
    segmentation: Option<Arc<Segmentation>>,
    original_preview: Option<egui::TextureHandle>,
    layer_preview: Option<egui::TextureHandle>,
    selected_layer: Option<usize>,
    composite_preview: Option<egui::TextureHandle>,
    show_source: bool,
    undo: Vec<Vec<inference::Layer>>,
    redo: Vec<Vec<inference::Layer>>,
    job: Option<mpsc::Receiver<JobResult>>,
    path_dialog: Option<(PathAction, String)>,
    status: String,
    error: Option<String>,
}

impl Studio {
    fn new(
        ctx: &egui::Context,
        image: Option<PathBuf>,
        manifest: Option<PathBuf>,
        runtime: PathBuf,
    ) -> Self {
        let mut studio = Self {
            home: image.is_none(),
            paint: None,
            project_library: legacy_projects::Library::default(),
            generation: generation::Panel::default(),
            painted_source: None,
            stage: Stage::Create,
            zoom: 1.0,
            checkerboard: true,
            layer_search: String::new(),
            recent: recent::load(),
            mascot: None,
            startup: None,
            motion: motion::Editor::default(),
            rig: rig::Editor::default(),
            tools: runtime_tools::Tools::default(),
            #[cfg(windows)]
            tray: None,
            compatibility: compatibility::Workbench::default(),
            image: None,
            manifest,
            runtime,
            segmentation: None,
            original_preview: None,
            layer_preview: None,
            selected_layer: None,
            composite_preview: None,
            show_source: true,
            undo: Vec::new(),
            redo: Vec::new(),
            job: None,
            path_dialog: None,
            status: "请选择立绘和分层模型".into(),
            error: None,
        };
        if let Some(path) = image {
            studio.load_image(ctx, path);
        }
        studio
    }

    fn load_startup_art(&mut self, ctx: &egui::Context) {
        let (send, receive) = mpsc::channel();
        self.startup = Some(receive);
        let ctx = ctx.clone();
        std::thread::spawn(move || {
            let result = image::load_from_memory(include_bytes!("../assets/mascot.png"))
                .map(|image| image.into_rgba8())
                .map_err(|error| error.to_string());
            let _ = send.send(result);
            ctx.request_repaint();
        });
    }

    fn reset_work(&mut self) {
        self.segmentation = None;
        self.layer_search.clear();
        self.layer_preview = None;
        self.selected_layer = None;
        self.composite_preview = None;
        self.show_source = true;
        self.undo.clear();
        self.redo.clear();
        self.error = None;
        self.status = "等待分层".into();
    }

    fn load_image(&mut self, ctx: &egui::Context, path: PathBuf) {
        match inference::open_image(&path) {
            Ok(image) => {
                self.reset_work();
                let preview = image.thumbnail(800, 800).into_rgba8();
                self.original_preview = Some(load_texture(ctx, "source", &preview));
                self.stage = Stage::Create;
                self.home = false;
                self.remember(recent::Entry {
                    path: path.clone(),
                    action: PathAction::Image,
                });
                self.paint = None;
                self.painted_source = None;
                self.image = Some(path);
            }
            Err(error) => self.error = Some(format!("无法打开立绘：{error}")),
        }
    }

    fn start_paint(&mut self) {
        if let Some(path) = &self.image {
            match paint::Editor::new(path) {
                Ok(editor) => self.paint = Some(editor),
                Err(error) => self.error = Some(format!("无法进入手绘编辑：{error}")),
            }
        }
    }

    fn apply_paint(&mut self, ctx: &egui::Context) -> Result<(), Box<dyn std::error::Error>> {
        let Some(editor) = &self.paint else {
            return Ok(());
        };
        let mut file = tempfile::Builder::new().suffix(".png").tempfile()?;
        editor.png().write_to(&mut file, image::ImageFormat::Png)?;
        let preview = image::imageops::thumbnail(editor.png(), 800, 800);
        self.reset_work();
        self.original_preview = Some(load_texture(ctx, "edited-source", &preview));
        self.image = Some(file.path().to_owned());
        self.painted_source = Some(file);
        self.paint = None;
        self.status = "已应用手绘修改，可以另存项目或重新分层".into();
        Ok(())
    }

    fn open_legacy_project(&mut self, ctx: &egui::Context, project: legacy_projects::Imported) {
        let source = match project
            .source
            .as_ref()
            .map(|file| inference::open_image(file.path()))
            .transpose()
        {
            Ok(source) => source,
            Err(error) => {
                self.error = Some(format!("无法恢复旧项目立绘：{error}"));
                return;
            }
        };
        self.reset_work();
        self.image = project.source.as_ref().map(|file| file.path().to_owned());
        self.painted_source = project.source;
        self.paint = None;
        self.original_preview = source.map(|image| {
            load_texture(
                ctx,
                "legacy-source",
                &image.thumbnail(800, 800).into_rgba8(),
            )
        });
        self.segmentation = project.layers.map(Arc::new);
        self.show_source = self.segmentation.is_none();
        self.stage = project.stage;
        self.tools.model = project
            .model
            .map(|path| path.to_string_lossy().into_owned())
            .unwrap_or_default();
        self.home = false;
        self.status = format!("已打开旧项目 {} · 可另存为本地快照", project.name);
    }

    fn open_generated(&mut self, ctx: &egui::Context, product: generation::Product) {
        match inference::open_image(product.image.path()) {
            Ok(image) => {
                self.reset_work();
                self.paint = None;
                self.original_preview = Some(load_texture(
                    ctx,
                    "generated-artwork",
                    &image.thumbnail(800, 800).into_rgba8(),
                ));
                self.image = Some(product.image.path().to_owned());
                self.painted_source = Some(product.image);
                self.status = product.notices;
            }
            Err(error) => self.error = Some(format!("无法打开生成立绘：{error}")),
        }
    }

    fn remember(&mut self, entry: recent::Entry) {
        if let Err(error) = recent::remember(&mut self.recent, entry) {
            self.error = Some(format!("无法保存最近打开记录：{error}"));
        }
    }

    fn start_segmentation(&mut self, ctx: &egui::Context) {
        let (Some(image), Some(manifest)) = (self.image.clone(), self.manifest.clone()) else {
            return;
        };
        let runtime = self.runtime.clone();
        self.reset_work();
        self.status = "正在本机运行 ONNX 分层…".into();
        let (sender, receiver) = mpsc::channel();
        self.job = Some(receiver);
        let ctx = ctx.clone();
        std::thread::spawn(move || {
            let result = inference::segment(&image, &manifest, &runtime).map_err(|e| e.to_string());
            let _ = sender.send(JobResult::Segmented(result));
            ctx.request_repaint();
        });
    }

    fn choose_path(&mut self, ctx: &egui::Context, action: PathAction) {
        #[cfg(any(windows, target_os = "macos"))]
        {
            let picker = rfd::FileDialog::new().set_title(action.title());
            let path = match action {
                PathAction::Image => picker
                    .add_filter("PNG / JPEG / WebP", &["png", "jpg", "jpeg", "webp"])
                    .pick_file(),
                PathAction::Manifest => picker.add_filter("model.json", &["json"]).pick_file(),
                PathAction::Runtime => picker.pick_file(),
                PathAction::OpenProject => picker.add_filter("project.json", &["json"]).pick_file(),
                PathAction::ImportPsd | PathAction::ImportComplexPsd => {
                    picker.add_filter("PSD", &["psd"]).pick_file()
                }
                PathAction::Reopen => picker.add_filter("layers.json", &["json"]).pick_file(),
                PathAction::Export
                | PathAction::ExportPsd
                | PathAction::ImportPng
                | PathAction::SaveProject => picker.pick_folder(),
            };
            if let Some(path) = path {
                self.apply_path(ctx, action, path);
            }
        }
        #[cfg(not(any(windows, target_os = "macos")))]
        {
            let _ = ctx;
            let initial = match action {
                PathAction::Image => self.image.as_deref(),
                PathAction::Manifest => self.manifest.as_deref(),
                PathAction::Runtime => Some(self.runtime.as_path()),
                PathAction::Reopen
                | PathAction::ImportPng
                | PathAction::ImportPsd
                | PathAction::ImportComplexPsd
                | PathAction::OpenProject => None,
                PathAction::Export | PathAction::ExportPsd | PathAction::SaveProject => {
                    self.image.as_ref().and_then(|path| path.parent())
                }
            };
            self.path_dialog = Some((
                action,
                initial
                    .map(|p| p.to_string_lossy().into_owned())
                    .unwrap_or_default(),
            ));
        }
    }

    fn apply_path(&mut self, ctx: &egui::Context, action: PathAction, path: PathBuf) {
        match action {
            PathAction::Image => self.load_image(ctx, path),
            PathAction::Manifest => {
                self.reset_work();
                self.manifest = Some(path);
            }
            PathAction::Runtime => {
                self.reset_work();
                self.runtime = path;
            }
            PathAction::Reopen
            | PathAction::ImportPng
            | PathAction::ImportPsd
            | PathAction::ImportComplexPsd => {
                let port = self.compatibility.port();
                self.status = "正在读取已保存图层…".into();
                self.error = None;
                let (tx, rx) = mpsc::channel();
                self.job = Some(rx);
                let ctx = ctx.clone();
                std::thread::spawn(move || {
                    let result = match action {
                        PathAction::ImportPng => Segmentation::import_png_folder(&path),
                        PathAction::ImportPsd => Segmentation::import_psd(&path),
                        PathAction::ImportComplexPsd => legacy_projects::import_psd(port, &path),
                        _ => Segmentation::reopen(&path),
                    }
                    .map_err(|error| error.to_string());
                    let _ = tx.send(JobResult::Reopened(result, recent::Entry { path, action }));
                    ctx.request_repaint();
                });
            }
            PathAction::OpenProject => {
                self.status = "正在恢复项目…".into();
                self.error = None;
                let (sender, receiver) = mpsc::channel();
                self.job = Some(receiver);
                let ctx = ctx.clone();
                std::thread::spawn(move || {
                    let result = project::open(&path)
                        .and_then(|project| {
                            let preview = project
                                .source
                                .as_deref()
                                .map(inference::open_image)
                                .transpose()?
                                .map(|image| image.thumbnail(800, 800).into_rgba8());
                            Ok((project, preview))
                        })
                        .map_err(|error| error.to_string());
                    let _ = sender.send(JobResult::ProjectOpened(
                        result,
                        recent::Entry { path, action },
                    ));
                    ctx.request_repaint();
                });
            }
            PathAction::SaveProject => {
                self.status = "正在保存项目快照…".into();
                self.error = None;
                let (sender, receiver) = mpsc::channel();
                self.job = Some(receiver);
                let source = self.image.clone();
                let layers = self.segmentation.clone();
                let settings = project::Settings {
                    stage: self.stage,
                    selected_layer: self.selected_layer,
                    show_source: self.show_source,
                    zoom: self.zoom,
                    checkerboard: self.checkerboard,
                    model_manifest: self.manifest.clone(),
                };
                let ctx = ctx.clone();
                std::thread::spawn(move || {
                    let result = project::save(&path, source.as_deref(), layers, settings)
                        .map_err(|error| error.to_string());
                    let _ = sender.send(JobResult::ProjectSaved(result));
                    ctx.request_repaint();
                });
            }
            PathAction::Export => self.start_export(ctx, path, false),
            PathAction::ExportPsd => self.start_export(ctx, path, true),
        }
    }

    fn show_path_dialog(&mut self, ctx: &egui::Context) {
        let Some((action, path)) = self.path_dialog.as_mut() else {
            return;
        };
        let action = *action;
        let response = egui::Modal::new(egui::Id::new("path-dialog")).show(ctx, |ui| {
            ui.heading(action.title());
            ui.label(match action {
                PathAction::Export
                | PathAction::ExportPsd
                | PathAction::ImportPng
                | PathAction::SaveProject => "输入已有目录的路径",
                _ => "输入文件路径",
            });
            let field = ui.add(egui::TextEdit::singleline(path).desired_width(500.0));
            if !field.has_focus() && !field.lost_focus() {
                field.request_focus();
            }
            let enter = field.lost_focus() && ui.input(|input| input.key_pressed(egui::Key::Enter));
            ui.horizontal(|ui| {
                let accept = ui
                    .add_enabled(!path.is_empty(), egui::Button::new("确定"))
                    .clicked();
                let cancel = ui.button("取消").clicked();
                ((accept || enter) && !path.is_empty(), cancel)
            })
            .inner
        });
        if response.inner.0 {
            let path = PathBuf::from(path.as_str());
            self.path_dialog = None;
            self.apply_path(ctx, action, path);
        } else if response.inner.1 || response.should_close() {
            self.path_dialog = None;
        }
    }

    fn start_export(&mut self, ctx: &egui::Context, folder: PathBuf, as_psd: bool) {
        let Some(result) = self.segmentation.clone() else {
            return;
        };
        self.error = None;
        self.status = "正在保存分层文件…".into();
        let (sender, receiver) = mpsc::channel();
        self.job = Some(receiver);
        let ctx = ctx.clone();
        std::thread::spawn(move || {
            let result = if as_psd {
                psd::export(&result, &folder).map_err(|e| e.to_string())
            } else {
                result.export(&folder).map_err(|e| e.to_string())
            };
            let _ = sender.send(JobResult::Exported(result));
            ctx.request_repaint();
        });
    }

    fn receive_result(&mut self, ctx: &egui::Context) {
        let Some(job) = &self.job else { return };
        let message = match job.try_recv() {
            Ok(message) => message,
            Err(mpsc::TryRecvError::Empty) => return,
            Err(mpsc::TryRecvError::Disconnected) => {
                self.error = Some("后台任务提前退出".into());
                self.job = None;
                return;
            }
        };
        self.job = None;
        match message {
            JobResult::Segmented(Ok(result)) => {
                self.status = format!("{} · {} 个部件", result.model_name, result.layers.len());
                self.segmentation = Some(Arc::new(result));
                self.show_source = false;
            }
            JobResult::Reopened(Ok(result), entry) => {
                self.reset_work();
                self.paint = None;
                self.painted_source = None;
                self.image = None;
                let preview = image::imageops::thumbnail(&result.composite(), 800, 800);
                self.original_preview = Some(load_texture(ctx, "composite", &preview));
                self.status = format!("已打开 {} 个图层", result.layers.len());
                self.stage = Stage::Layers;
                self.home = false;
                self.remember(entry);
                self.segmentation = Some(Arc::new(result));
                self.show_source = false;
            }
            JobResult::ProjectOpened(Ok((project, source_preview)), entry) => {
                self.reset_work();
                self.paint = None;
                self.painted_source = None;
                self.image = project.source;
                self.original_preview = source_preview
                    .as_ref()
                    .map(|preview| load_texture(ctx, "project-source", preview));
                self.segmentation = project.layers.map(Arc::new);
                self.stage = project.settings.stage;
                self.zoom = project.settings.zoom.clamp(0.25, 4.0);
                self.checkerboard = project.settings.checkerboard;
                self.manifest = project
                    .settings
                    .model_manifest
                    .filter(|path| path.is_file());
                self.show_source = self.image.is_some() && project.settings.show_source;
                if !self.show_source {
                    let layer = project.settings.selected_layer.filter(|&i| {
                        self.segmentation
                            .as_ref()
                            .is_some_and(|doc| i < doc.layers.len())
                    });
                    self.select_layer(ctx, layer);
                }
                self.home = false;
                self.status = "项目快照已恢复".into();
                self.remember(entry);
            }
            JobResult::ProjectSaved(Ok(path)) => {
                self.status = format!("已保存项目快照 {}", path.display());
                self.remember(recent::Entry {
                    path,
                    action: PathAction::OpenProject,
                });
            }
            JobResult::Exported(Ok(folder)) => {
                self.status = format!("已导出到 {}", folder.display());
            }
            JobResult::Segmented(Err(error))
            | JobResult::Reopened(Err(error), _)
            | JobResult::ProjectOpened(Err(error), _)
            | JobResult::ProjectSaved(Err(error))
            | JobResult::Exported(Err(error)) => {
                self.error = Some(error);
            }
        }
    }

    fn edit_stack(&mut self, edit: impl FnOnce(&mut Vec<inference::Layer>)) {
        let Some(document) = self.segmentation.as_mut().and_then(Arc::get_mut) else {
            return;
        };
        if self.undo.len() == 32 {
            self.undo.remove(0);
        }
        self.undo.push(document.layers.clone());
        self.redo.clear();
        edit(&mut document.layers);
        self.invalidate_preview();
    }

    fn restore_stack(&mut self, undo: bool) {
        let Some(document) = self.segmentation.as_mut().and_then(Arc::get_mut) else {
            return;
        };
        let (source, destination) = if undo {
            (&mut self.undo, &mut self.redo)
        } else {
            (&mut self.redo, &mut self.undo)
        };
        if let Some(layers) = source.pop() {
            destination.push(std::mem::replace(&mut document.layers, layers));
            self.selected_layer = None;
            self.invalidate_preview();
        }
    }

    fn invalidate_preview(&mut self) {
        self.composite_preview = None;
        self.layer_preview = None;
        self.show_source = false;
    }

    fn select_layer(&mut self, ctx: &egui::Context, index: Option<usize>) {
        let _ = ctx;
        self.selected_layer = index;
        self.layer_preview = None;
        self.show_source = false;
    }

    fn preview(&mut self, ctx: &egui::Context) -> Option<&egui::TextureHandle> {
        if self.show_source || self.segmentation.is_none() {
            return self.original_preview.as_ref();
        }
        let document = self.segmentation.as_ref()?;
        let (cache, image) = if let Some(index) = self.selected_layer {
            (&mut self.layer_preview, Some(index))
        } else {
            (&mut self.composite_preview, None)
        };
        Some(cache.get_or_insert_with(|| {
            let image =
                image.map_or_else(|| document.composite(), |index| document.layer_image(index));
            let preview = image::DynamicImage::ImageRgba8(image)
                .thumbnail(800, 800)
                .into_rgba8();
            load_texture(ctx, "layer-preview", &preview)
        }))
    }
}

fn load_texture(ctx: &egui::Context, name: &str, image: &RgbaImage) -> egui::TextureHandle {
    let size = [image.width() as usize, image.height() as usize];
    ctx.load_texture(
        name,
        egui::ColorImage::from_rgba_unmultiplied(size, image.as_raw()),
        egui::TextureOptions::LINEAR,
    )
}

impl eframe::App for Studio {
    fn update(&mut self, ctx: &egui::Context, _frame: &mut eframe::Frame) {
        if let Some(startup) = &self.startup {
            match startup.try_recv() {
                Ok(result) => {
                    self.startup = None;
                    match result {
                        Ok(image) => self.mascot = Some(load_texture(ctx, "studio-mascot", &image)),
                        Err(error) => self.error = Some(format!("看板娘素材加载失败：{error}")),
                    }
                }
                Err(mpsc::TryRecvError::Disconnected) => {
                    self.startup = None;
                    self.error = Some("启动素材加载提前结束".into());
                }
                Err(mpsc::TryRecvError::Empty) if self.home => {
                    egui::CentralPanel::default().show(ctx, |ui| {
                        ui.vertical_centered(|ui| {
                            ui.add_space((ui.available_height() * 0.4).max(16.0));
                            ui.label(egui::RichText::new("Pygmalion Studio").size(36.0).strong());
                            ui.spinner();
                            ui.label("正在加载首页素材");
                        });
                    });
                    return;
                }
                Err(mpsc::TryRecvError::Empty) => {}
            }
        }
        self.receive_result(ctx);
        if self.job.is_none()
            && let Some(project) = self.project_library.update(ctx, self.compatibility.port())
        {
            self.open_legacy_project(ctx, project);
        }
        self.compatibility.update(ctx);
        self.motion.update(ctx);
        self.rig.update(ctx, self.compatibility.port());
        self.tools.publish_motion(self.motion.parameter_frame());
        self.generation.task_center(ctx, self.compatibility.port());
        self.tools.poll(ctx);
        #[cfg(windows)]
        if let Some(tray) = &mut self.tray {
            tray.update(ctx, &mut self.tools);
        }
        let busy = self.job.is_some();
        if busy {
            ctx.request_repaint_after(std::time::Duration::from_millis(250));
        }
        egui::TopBottomPanel::top("actions").show(ctx, |ui| {
            ui.add_space(8.0);
            ui.horizontal_wrapped(|ui| {
                ui.heading("Pygmalion Studio");
                ui.separator();
                if ui.selectable_label(self.home, "首页").clicked() {
                    self.home = true;
                }
                if ui.selectable_label(!self.home, "工作台").clicked() {
                    self.home = false;
                }
                for (name, actions) in [
                    (
                        "文件",
                        &[
                            ("打开本地项目", PathAction::OpenProject),
                            ("打开立绘", PathAction::Image),
                            ("打开已保存图层", PathAction::Reopen),
                            ("导入 PNG 图层目录", PathAction::ImportPng),
                            ("导入 PSD", PathAction::ImportPsd),
                            ("导入分组 PSD", PathAction::ImportComplexPsd),
                            ("另存项目快照", PathAction::SaveProject),
                        ][..],
                    ),
                    (
                        "分层",
                        &[
                            ("选择分层模型", PathAction::Manifest),
                            ("选择运行时库", PathAction::Runtime),
                        ][..],
                    ),
                    (
                        "导出",
                        &[
                            ("PNG 图层包", PathAction::Export),
                            ("分层 PSD", PathAction::ExportPsd),
                        ][..],
                    ),
                ] {
                    ui.menu_button(name, |ui| {
                        for &(label, action) in actions {
                            let needs_layers =
                                matches!(action, PathAction::Export | PathAction::ExportPsd);
                            if ui
                                .add_enabled(
                                    !busy
                                        && (!needs_layers || self.segmentation.is_some())
                                        && (!matches!(action, PathAction::SaveProject)
                                            || self.image.is_some()
                                            || self.segmentation.is_some()),
                                    egui::Button::new(label),
                                )
                                .clicked()
                            {
                                ui.close();
                                self.home = false;
                                self.choose_path(ctx, action);
                            }
                        }
                        match name {
                            "文件" => {
                                if ui.add_enabled(!busy, egui::Button::new("项目库")).clicked() {
                                    self.project_library.open = true;
                                    ui.close();
                                }
                                self.compatibility.operations(ui, "项目与作品", |_| true);
                            }
                            "分层" => self.compatibility.operations(ui, "素材与分层", |_| true),
                            "导出" => {
                                self.compatibility.operations(ui, "建模与交付", |path| {
                                    path.starts_with("/export")
                                })
                            }
                            _ => {}
                        }
                    });
                }
                ui.menu_button("创作", |ui| {
                    self.compatibility.operations(ui, "角色与创作", |_| true);
                });
                ui.menu_button("建模", |ui| {
                    self.compatibility
                        .operations(ui, "建模与交付", |path| !path.starts_with("/export"));
                });
                self.motion.menu(ui);
                self.tools.pet_menu(ui);
                #[cfg(windows)]
                if let Some(tray) = &mut self.tray {
                    ui.menu_button("托盘", |ui| tray.options(ui));
                }
                for (menu, group) in [
                    ("调试与对话", "面捕与对话"),
                    ("任务", "任务中心"),
                    ("设置", "设置与诊断"),
                ] {
                    ui.menu_button(menu, |ui| {
                        self.compatibility.operations(ui, group, |_| true)
                    });
                }
                let can_run = !busy && self.image.is_some() && self.manifest.is_some();
                if ui
                    .add_enabled(can_run, egui::Button::new("开始分层"))
                    .clicked()
                {
                    self.home = false;
                    self.stage = Stage::Layers;
                    self.start_segmentation(ctx);
                }
            });
            if !self.home {
                ui.horizontal(|ui| {
                    for (stage, label) in Stage::ALL {
                        ui.selectable_value(&mut self.stage, stage, label);
                    }
                });
            }
            ui.add_space(8.0);
        });
        egui::TopBottomPanel::bottom("status").show(ctx, |ui| {
            ui.horizontal_wrapped(|ui| {
                if busy {
                    ui.spinner();
                }
                if let Some(error) = &self.error {
                    ui.colored_label(ui.visuals().error_fg_color, error);
                } else {
                    ui.label(&self.status);
                }
            });
        });
        if self.home {
            let mascot = self.mascot.clone();
            egui::CentralPanel::default().show(ctx, |ui| {
                if let Some(mascot) = &mascot {
                    let canvas = ui.max_rect();
                    let size = mascot.size_vec2();
                    let scale = (canvas.width() / size.x).min(canvas.height() / size.y);
                    let artwork = egui::Rect::from_center_size(canvas.center(), size * scale);
                    ui.painter().image(
                        mascot.id(),
                        artwork,
                        egui::Rect::from_min_max(egui::Pos2::ZERO, egui::pos2(1.0, 1.0)),
                        egui::Color32::WHITE,
                    );
                }
                ui.add_space(56.0);
                ui.columns(2, |columns| {
                    let ui = &mut columns[0];
                    ui.vertical_centered(|ui| {
                        ui.label(egui::RichText::new("Pygmalion Studio").size(36.0).strong());
                        ui.add_space(24.0);
                        if ui
                            .add_enabled(
                                !busy,
                                egui::Button::new("打开项目库").min_size(egui::vec2(240.0, 38.0)),
                            )
                            .clicked()
                        {
                            self.project_library.open = true;
                        }
                        for (label, action) in [
                            ("打开本地项目", PathAction::OpenProject),
                            ("打开立绘", PathAction::Image),
                            ("打开已保存图层", PathAction::Reopen),
                            ("导入 PSD", PathAction::ImportPsd),
                            ("导入 PNG 图层目录", PathAction::ImportPng),
                        ] {
                            let button = if matches!(action, PathAction::Image) {
                                egui::Button::new(
                                    egui::RichText::new(label)
                                        .strong()
                                        .color(egui::Color32::from_rgb(30, 23, 45)),
                                )
                                .fill(egui::Color32::from_rgb(244, 136, 173))
                            } else {
                                egui::Button::new(label)
                            }
                            .min_size(egui::vec2(240.0, 38.0));
                            if ui.add_enabled(!busy, button).clicked() {
                                self.home = false;
                                self.choose_path(ctx, action);
                            }
                        }
                        if !self.recent.is_empty() {
                            ui.add_space(16.0);
                            ui.heading("最近打开");
                            egui::ScrollArea::vertical()
                                .max_height(170.0)
                                .show(ui, |ui| {
                                    for entry in self.recent.clone() {
                                        let title = entry
                                            .path
                                            .file_name()
                                            .unwrap_or_default()
                                            .to_string_lossy();
                                        if ui
                                            .add_enabled(
                                                !busy,
                                                egui::Button::new(title)
                                                    .min_size(egui::vec2(240.0, 26.0)),
                                            )
                                            .on_hover_text(entry.path.display().to_string())
                                            .clicked()
                                        {
                                            self.apply_path(ctx, entry.action, entry.path);
                                        }
                                    }
                                });
                        }
                    });
                });
            });
            self.show_path_dialog(ctx);
            return;
        }
        if self.stage != Stage::Layers {
            egui::SidePanel::right("stage-actions")
                .default_width(248.0)
                .show(ctx, |ui| {
                    egui::ScrollArea::vertical().show(ui, |ui| match self.stage {
                        Stage::Create => {
                            ui.heading("角色与创作");
                            if ui
                                .add_enabled(
                                    !busy && self.paint.is_none() && self.image.is_some(),
                                    egui::Button::new("手绘编辑"),
                                )
                                .clicked()
                            {
                                self.start_paint();
                            }
                            if ui
                                .add_enabled(!busy, egui::Button::new("打开立绘"))
                                .clicked()
                            {
                                self.choose_path(ctx, PathAction::Image);
                            }
                            if let Some(product) =
                                self.generation.show(ui, self.compatibility.port(), busy)
                            {
                                self.open_generated(ctx, product);
                            }
                            ui.separator();
                            self.compatibility.operations(ui, "角色与创作", |path| {
                                path != "/generate/character"
                            });
                        }
                        Stage::Rig => {
                            ui.heading("建模与交付");
                            self.rig.open_button(ui);
                            self.tools.model_controls(ui);
                            ui.separator();
                            self.compatibility.operations(ui, "建模与交付", |_| true);
                        }
                        Stage::Motion => {
                            ui.heading("动画");
                            self.motion.open_button(ui);
                            self.tools.model_controls(ui);
                        }
                        Stage::Debug => {
                            ui.heading("运行调试");
                            self.tools.voice_controls(ui);
                            ui.separator();
                            self.compatibility.operations(ui, "面捕与对话", |_| true);
                            self.compatibility.operations(ui, "设置与诊断", |path| {
                                matches!(path, "/health" | "/status" | "/diagnostics" | "/gpu")
                            });
                        }
                        Stage::Layers => {}
                    });
                });
            egui::CentralPanel::default().show(ctx, |ui| {
                if self.stage == Stage::Create
                    && let Some(editor) = &mut self.paint
                {
                    match editor.show(ui) {
                        paint::Outcome::Apply if !busy => {
                            if let Err(error) = self.apply_paint(ctx) {
                                self.error = Some(error.to_string());
                            }
                        }
                        paint::Outcome::Cancel => self.paint = None,
                        paint::Outcome::Editing | paint::Outcome::Apply => {}
                    }
                    return;
                }
                ui.centered_and_justified(|ui| {
                    if let Some(texture) = self.preview(ctx) {
                        ui.add(egui::Image::from_texture(texture).shrink_to_fit());
                    } else {
                        ui.label("从首页打开立绘或导入图层");
                    }
                });
            });
            self.show_path_dialog(ctx);
            return;
        }
        egui::SidePanel::left("layers")
            .default_width(275.0)
            .show(ctx, |ui| {
                ui.heading("素材与模型");
                if let Some(path) = &self.image {
                    ui.label(path.file_name().unwrap_or_default().to_string_lossy())
                        .on_hover_text(path.display().to_string());
                }
                if let Some(path) = &self.manifest {
                    ui.label(path.display().to_string());
                }
                ui.collapsing("ONNX Runtime", |ui| {
                    ui.label(self.runtime.display().to_string());
                    if ui
                        .add_enabled(!busy, egui::Button::new("选择运行时库"))
                        .clicked()
                    {
                        self.choose_path(ctx, PathAction::Runtime);
                    }
                });
                ui.separator();
                ui.heading("图层");
                ui.add(egui::TextEdit::singleline(&mut self.layer_search).hint_text("搜索图层"));
                if let Some(result) = self.segmentation.clone() {
                    egui::ScrollArea::vertical().show(ui, |ui| {
                        ui.horizontal(|ui| {
                            if ui
                                .selectable_label(
                                    !self.show_source && self.selected_layer.is_none(),
                                    "合成",
                                )
                                .clicked()
                            {
                                self.select_layer(ctx, None);
                            }
                            if self.image.is_some()
                                && ui.selectable_label(self.show_source, "原图").clicked()
                            {
                                self.show_source = true;
                                self.selected_layer = None;
                            }
                        });
                        let query = self.layer_search.trim().to_lowercase();
                        for (index, layer) in result.layers.iter().enumerate().rev() {
                            if !layer.name.to_lowercase().contains(&query) {
                                continue;
                            }
                            if ui
                                .selectable_label(self.selected_layer == Some(index), &layer.name)
                                .clicked()
                            {
                                self.select_layer(ctx, Some(index));
                            }
                        }
                    });
                }
            });
        egui::SidePanel::right("properties")
            .default_width(200.0)
            .show(ctx, |ui| {
                ui.heading("图层属性");
                ui.horizontal(|ui| {
                    if ui
                        .add_enabled(!busy && !self.undo.is_empty(), egui::Button::new("撤销"))
                        .clicked()
                    {
                        self.restore_stack(true);
                    }
                    if ui
                        .add_enabled(!busy && !self.redo.is_empty(), egui::Button::new("重做"))
                        .clicked()
                    {
                        self.restore_stack(false);
                    }
                });
                let Some(index) = self.selected_layer else {
                    return;
                };
                let Some(doc) = &self.segmentation else {
                    return;
                };
                let layer = &doc.layers[index];
                let count = doc.layers.len();
                let (mut visible, mut opacity) = (layer.visible, layer.opacity);
                let name = layer.name.clone();
                let can_merge = index > 0 && visible && doc.layers[index - 1].visible;
                ui.add_enabled_ui(!busy, |ui| {
                    let id = ui.id().with(("layer-name", index));
                    let mut updated = ui
                        .data(|data| data.get_temp::<String>(id))
                        .unwrap_or_else(|| name.clone());
                    let edit = ui
                        .add(
                            egui::TextEdit::singleline(&mut updated)
                                .id(id)
                                .char_limit(100),
                        )
                        .on_hover_text("图层名称");
                    if edit.has_focus() {
                        ui.data_mut(|data| data.insert_temp(id, updated.clone()));
                    } else {
                        ui.data_mut(|data| data.remove::<String>(id));
                    }
                    if edit.lost_focus() && !updated.trim().is_empty() && name != updated.trim() {
                        self.edit_stack(|layers| layers[index].name = updated.trim().to_owned());
                    }
                    if ui.checkbox(&mut visible, "在合成中显示").changed() {
                        self.edit_stack(|layers| layers[index].visible = visible);
                    }
                    if ui
                        .add(egui::Slider::new(&mut opacity, 0..=255).text("不透明度"))
                        .changed()
                    {
                        self.edit_stack(|layers| layers[index].opacity = opacity);
                    }
                    ui.horizontal(|ui| {
                        let up = ui
                            .add_enabled(index + 1 < count, egui::Button::new("上移"))
                            .clicked();
                        let down = ui
                            .add_enabled(index > 0, egui::Button::new("下移"))
                            .clicked();
                        if up || down {
                            let target = if up { index + 1 } else { index - 1 };
                            self.edit_stack(|layers| layers.swap(index, target));
                            self.selected_layer = Some(target);
                        }
                    });
                    if ui
                        .add_enabled(
                            can_merge && self.selected_layer == Some(index),
                            egui::Button::new("向下合并"),
                        )
                        .clicked()
                        && let Some(merged) = self
                            .segmentation
                            .as_ref()
                            .and_then(|doc| doc.merge_visible_pair(index))
                    {
                        self.edit_stack(|layers| {
                            layers[index - 1] = merged;
                            layers.remove(index);
                        });
                        self.selected_layer = Some(index - 1);
                    }
                });
            });
        egui::CentralPanel::default().show(ctx, |ui| {
            ui.horizontal(|ui| {
                ui.checkbox(&mut self.checkerboard, "棋盘背景");
                if ui.button("适应画布").clicked() {
                    self.zoom = 1.0;
                }
                ui.add(
                    egui::Slider::new(&mut self.zoom, 0.25..=4.0)
                        .logarithmic(true)
                        .custom_formatter(|zoom, _| format!("{:.0}%", zoom * 100.0)),
                );
            });
            ui.separator();
            let zoom = self.zoom;
            let checkerboard = self.checkerboard;
            let available = ui.available_size();
            let Some(texture) = self.preview(ctx) else {
                ui.centered_and_justified(|ui| ui.label("打开 PNG、JPEG 或 WebP 立绘"));
                return;
            };
            let original = texture.size_vec2();
            let fitted = (available.x / original.x).min(available.y / original.y);
            let size = original * fitted.max(0.01) * zoom;
            let area = available.max(size);
            egui::ScrollArea::both()
                .auto_shrink([false; 2])
                .show(ui, |ui| {
                    let (rect, _) = ui.allocate_exact_size(area, egui::Sense::hover());
                    let image_rect = egui::Rect::from_center_size(rect.center(), size);
                    let painter = ui
                        .painter()
                        .with_clip_rect(ui.clip_rect().intersect(image_rect));
                    if checkerboard {
                        let visible = painter.clip_rect();
                        let step = 12.0;
                        let start = ((visible.min - image_rect.min) / step).floor();
                        let end = ((visible.max - image_rect.min) / step).ceil();
                        for y in start.y as i32..end.y as i32 {
                            for x in start.x as i32..end.x as i32 {
                                let cell = image_rect.min + egui::vec2(x as f32, y as f32) * step;
                                let shade = if (x + y) % 2 == 0 { 27 } else { 39 };
                                painter.rect_filled(
                                    egui::Rect::from_min_size(cell, egui::Vec2::splat(step)),
                                    0.0,
                                    egui::Color32::from_rgb(shade, shade, shade + 12),
                                );
                            }
                        }
                    }
                    painter.image(
                        texture.id(),
                        image_rect,
                        egui::Rect::from_min_max(egui::Pos2::ZERO, egui::pos2(1.0, 1.0)),
                        egui::Color32::WHITE,
                    );
                });
        });
        self.show_path_dialog(ctx);
    }
}
