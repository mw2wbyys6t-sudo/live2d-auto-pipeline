#![cfg_attr(all(windows, not(debug_assertions)), windows_subsystem = "windows")]

mod api;
mod atelier;
mod character_store;
mod checks;
mod command_palette;
mod companion_chat;
mod compatibility;
mod compliance;
mod desktop_probe;
mod diagnostics;
mod face_capture;
mod floating_pet;
mod gaze;
mod generation;
mod i18n;
mod inference;
mod inspection;
mod motion_review;
mod layer_ir;
mod legacy_projects;
mod library_hub;
mod live_preview;
mod motion;
mod paint;
mod param_mixer;
mod pet_center;
mod physics_engine;
mod physics3;
mod pipeline_bridge;
mod production;
mod project;
mod psd;
mod recent;
mod retouch;
mod remote_layers;
mod rig;
mod rig_tools;
mod runtime;
mod runtime_tools;
mod settings_center;
mod splash;
mod theme;
#[cfg(windows)]
mod tray;
mod updates;
mod ui_home;
mod ui_workspace;
mod voice_presets;
mod window_state;
mod workspace_store;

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
    if let [command, input, output] = args.as_slice()
        && command == "--simulate-physics"
    {
        return report_path(physics3::simulate_file(Path::new(input), Path::new(output)));
    }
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
        return report_path(result);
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
        return report_path(result);
    }
    if let [command, image, manifest, runtime, output] = args.as_slice()
        && command == "--segment"
    {
        let result = inference::segment(Path::new(image), Path::new(manifest), Path::new(runtime))
            .and_then(|doc| doc.export(Path::new(output)))
            .map_err(|error| error.to_string());
        return report_path(result);
    }
    if let [command, manifest, output] = args.as_slice()
        && command == "--psd"
    {
        let result = Segmentation::reopen(Path::new(manifest))
            .and_then(|doc| Ok(psd::export(&doc, Path::new(output))?))
            .map_err(|error| error.to_string());
        return report_path(result);
    }
    if let [command, file, output] = args.as_slice()
        && command == "--import-psd"
    {
        let result = Segmentation::import_psd(Path::new(file))
            .and_then(|doc| doc.export(Path::new(output)))
            .map_err(|error| error.to_string());
        return report_path(result);
    }
    if let [command, manifest, output] = args.as_slice()
        && command == "--audit-25d"
    {
        return report_path(run_audit_25d(Path::new(manifest), Path::new(output)));
    }

    let mut preview_splash = false;
    let mut preview_splash_error = false;
    let mut no_splash = false;
    let mut filtered = Vec::new();
    for a in &args {
        if a == "--preview-splash" {
            preview_splash = true;
        } else if a == "--preview-splash-error" {
            preview_splash = true;
            preview_splash_error = true;
        } else if a == "--no-splash" {
            no_splash = true;
        } else {
            filtered.push(a.clone());
        }
    }

    let opening_psd = match filtered.as_slice() {
        [cmd, file] if cmd == "--open-psd" => Some(PathBuf::from(file)),
        _ => None,
    };
    let (image, manifest, runtime) = match filtered.as_slice() {
        [] => (None, None, inference::default_runtime()),
        _ if opening_psd.is_some() => (None, None, inference::default_runtime()),
        [command, image, manifest, runtime] if command == "--open" => (
            Some(PathBuf::from(image)),
            Some(PathBuf::from(manifest)),
            PathBuf::from(runtime),
        ),
        _ => {
            eprintln!(
                "Usage: pygmalion-studio [--preview-splash | --preview-splash-error | --no-splash] [--open IMAGE MODEL_JSON ONNX_RUNTIME | --open-psd FILE | --segment IMAGE MODEL_JSON ONNX_RUNTIME OUTPUT_FOLDER | --psd LAYERS_JSON OUTPUT_FOLDER | --import-psd FILE OUTPUT_FOLDER | --audit-25d LAYERS_JSON OUTPUT_FOLDER]"
            );
            return ExitCode::FAILURE;
        }
    };

    let show_splash = preview_splash || (!no_splash && opening_psd.is_none() && image.is_none());

    let saved_win = window_state::load_window_state();
    let mut viewport = egui::ViewportBuilder::default()
        .with_inner_size([saved_win.width, saved_win.height])
        .with_min_inner_size([840.0, 560.0])
        .with_maximized(saved_win.maximized);
    if let (Some(x), Some(y)) = (saved_win.x, saved_win.y) {
        viewport = viewport.with_position([x, y]);
    }
    if let Ok(icon)=image::load_from_memory(include_bytes!("../../../assets/icon/logo_128.png")){
        viewport=viewport.with_icon(egui::IconData{width:icon.width(),height:icon.height(),rgba:icon.into_rgba8().into_raw()});
    }
    let options = eframe::NativeOptions {
        viewport,
        ..Default::default()
    };
    match eframe::run_native(
        "Pygmalion Studio",
        options,
        Box::new(move |cc| {
            theme::install_system_font(&cc.egui_ctx);
            theme::install_theme(&cc.egui_ctx);
            let mut studio = Studio::new(&cc.egui_ctx, image, manifest, runtime);
            studio.splash = splash::SplashScreen::new(
                show_splash,
                preview_splash,
                preview_splash_error,
            );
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

fn report_path(result: Result<PathBuf, String>) -> ExitCode {
    match result {
        Ok(path) => {
            println!("{}", path.display());
            ExitCode::SUCCESS
        }
        Err(error) => {
            eprintln!("{error}");
            ExitCode::FAILURE
        }
    }
}

fn run_audit_25d(manifest: &Path, out_dir: &Path) -> Result<PathBuf, String> {
    std::fs::create_dir_all(out_dir).map_err(|e| format!("create out dir failed: {e}"))?;
    let doc = Segmentation::reopen(manifest).map_err(|e| format!("reopen layers failed: {e}"))?;
    let mut lp = live_preview::LivePreview::default();
    lp.load_segmentation_headless(&doc);
    lp.auto_showcase = false;
    lp.auto_breath_blink = false;
    lp.physics.config.wind_strength = 0.0;

    let bg = [18_u8, 17, 36, 255];
    let (out_w, out_h) = (512_u32, 512_u32);

    // 1. Neutral rest frame & zero-distortion verification
    lp.params = param_mixer::RigParams::default();
    lp.set_expression(param_mixer::ExpressionPreset::Neutral);
    lp.physics.reset();
    lp.step_simulation(1.0 / 60.0, true);
    let (rest_img, rest_stats) = lp.render_software_frame(out_w, out_h, bg);
    rest_img
        .save(out_dir.join("rest.png"))
        .map_err(|e| format!("save rest.png: {e}"))?;

    // 2. 9-direction head turn grid (-30, 0, +30) x (-30, 0, +30) with XPBD inertia response
    let mut nine_dir_reports = Vec::new();
    let mut total_inverted_all_poses = rest_stats.inverted_triangles;
    let mut max_frame_ms = rest_stats.frame_ms;

    for &(iy_lbl, ay) in &[("up", 28.0_f32), ("mid", 0.0_f32), ("dn", -28.0_f32)] {
        for &(ix_lbl, ax) in &[("l", -28.0_f32), ("c", 0.0_f32), ("r", 28.0_f32)] {
            lp.params = param_mixer::RigParams::default();
            lp.physics.reset();
            lp.step_simulation(1.0 / 60.0, true);
            for step in 1..=18 {
                let frac = step as f32 / 18.0;
                lp.params.angle_x = ax * frac;
                lp.params.angle_y = ay * frac;
                lp.params.angle_z = -ax * 0.20 * frac;
                lp.params.body_angle_x = ax * 0.16 * frac;
                lp.params.eyeball_x = (ax / 30.0) * 0.45 * frac;
                lp.params.eyeball_l_x = lp.params.eyeball_x;
                lp.params.eyeball_r_x = lp.params.eyeball_x;
                lp.params.eyeball_y = (ay / 30.0) * 0.35 * frac;
                lp.step_simulation(1.0 / 60.0, true);
            }
            let (frame, stats) = lp.render_software_frame(out_w, out_h, bg);
            let fname = format!("turn_{iy_lbl}_{ix_lbl}.png");
            frame
                .save(out_dir.join(&fname))
                .map_err(|e| format!("save {fname}: {e}"))?;
            total_inverted_all_poses += stats.inverted_triangles;
            max_frame_ms = max_frame_ms.max(stats.frame_ms);
            nine_dir_reports.push(serde_json::json!({
                "file": fname,
                "angle_x": ax,
                "angle_y": ay,
                "verts": stats.vertex_count,
                "tris": stats.triangle_count,
                "inverted_tris": stats.inverted_triangles,
                "frame_ms": (stats.frame_ms * 100.0).round() / 100.0,
                "hair_sway": (lp.physics.front_sway_scalar() * 1000.0).round() / 1000.0,
            }));
        }
    }

    // 3. Expression, gaze & eye-clipping poses
    let special_poses: [(&str, fn(&mut live_preview::LivePreview)); 8] = [
        ("gaze_left", |lp| {
            lp.params.eyeball_x = -1.0;
            lp.params.eyeball_l_x = -1.0;
            lp.params.eyeball_r_x = -1.0;
            lp.params.angle_x = -10.0;
        }),
        ("gaze_right", |lp| {
            lp.params.eyeball_x = 1.0;
            lp.params.eyeball_l_x = 1.0;
            lp.params.eyeball_r_x = 1.0;
            lp.params.angle_x = 10.0;
        }),
        ("blink_closed", |lp| {
            lp.params.eye_l_open = 0.0;
            lp.params.eye_r_open = 0.0;
        }),
        ("wink_left", |lp| {
            lp.set_expression(param_mixer::ExpressionPreset::WinkLeft);
        }),
        ("expr_happy", |lp| {
            lp.set_expression(param_mixer::ExpressionPreset::Happy);
        }),
        ("expr_surprised", |lp| {
            lp.set_expression(param_mixer::ExpressionPreset::Surprised);
        }),
        ("expr_angry", |lp| {
            lp.set_expression(param_mixer::ExpressionPreset::Angry);
        }),
        ("mouth_vowel_o", |lp| {
            lp.set_lip_sync(param_mixer::LipSyncInput {
                active: true,
                mouth_open: 0.9,
                vowel: Some('O'),
                vowels: None,
            });
        }),
    ];
    let mut special_reports = Vec::new();
    for (name, setup) in special_poses {
        lp.params = param_mixer::RigParams::default();
        lp.set_expression(param_mixer::ExpressionPreset::Neutral);
        lp.set_lip_sync(param_mixer::LipSyncInput::default());
        lp.physics.reset();
        setup(&mut lp);
        lp.step_simulation(1.0 / 60.0, true);
        let (frame, stats) = lp.render_software_frame(out_w, out_h, bg);
        let fname = format!("{name}.png");
        frame
            .save(out_dir.join(&fname))
            .map_err(|e| format!("save {fname}: {e}"))?;
        total_inverted_all_poses += stats.inverted_triangles;
        special_reports.push(serde_json::json!({
            "file": fname,
            "inverted_tris": stats.inverted_triangles,
            "frame_ms": (stats.frame_ms * 100.0).round() / 100.0,
        }));
    }

    // 4. 24-frame smooth animated figure-8 turn + blink + speech + XPBD hair/cloth showcase
    lp.params = param_mixer::RigParams::default();
    lp.set_expression(param_mixer::ExpressionPreset::Neutral);
    lp.set_lip_sync(param_mixer::LipSyncInput::default());
    lp.physics.config.wind_strength = 0.16;
    lp.physics.reset();
    lp.auto_showcase = true;
    lp.auto_breath_blink = true;
    for f in 0..24 {
        for _ in 0..4 {
            lp.step_simulation(1.0 / 60.0, false);
        }
        let (frame, stats) = lp.render_software_frame(384, 384, bg);
        frame
            .save(out_dir.join(format!("seq_{f:02}.png")))
            .map_err(|e| format!("save seq_{f:02}.png: {e}"))?;
        total_inverted_all_poses += stats.inverted_triangles;
    }

    // 5. 3,600-frame XPBD physics long-run stability + dt-spike stress test
    lp.physics.reset();
    let mut nan_nodes = 0_usize;
    let mut max_sway = 0.0_f32;
    for frame in 0..3600 {
        let t = frame as f32 / 60.0;
        let dt = if frame % 600 == 0 { 5.0 } else { 1.0 / 60.0 };
        lp.physics.step(
            dt,
            (t * 2.0).sin() * 28.0,
            (t * 1.3).cos() * 20.0,
            (t * 1.6).sin() * 12.0,
            (t * 0.8).sin() * 7.0,
            (t * 0.6).cos() * 4.0,
        );
        max_sway = max_sway.max(lp.physics.front_sway_scalar().abs());
    }
    for chain in &lp.physics.chains {
        for node in &chain.nodes {
            if !node.pos[0].is_finite() || !node.pos[1].is_finite() {
                nan_nodes += 1;
            }
        }
    }

    let report_path = out_dir.join("audit_25d_report.json");
    let report = serde_json::json!({
        "manifest": manifest.display().to_string(),
        "layer_count": rest_stats.layer_count,
        "vertex_count": rest_stats.vertex_count,
        "triangle_count": rest_stats.triangle_count,
        "rest_inverted_tris": rest_stats.inverted_triangles,
        "total_inverted_tris_across_all_42_frames": total_inverted_all_poses,
        "max_frame_ms_sw_512": (max_frame_ms * 100.0).round() / 100.0,
        "xpbd_chains": lp.physics.chains.len(),
        "xpbd_3600_nan_nodes": nan_nodes,
        "xpbd_3600_max_front_sway": (max_sway * 1000.0).round() / 1000.0,
        "nine_dir": nine_dir_reports,
        "special": special_reports,
    });
    workspace_store::write_json_atomic(&report_path, &report)
        .map_err(|e| format!("write audit report: {e}"))?;
    Ok(report_path)
}

pub(crate) enum JobResult {
    Segmented(Result<Segmentation, String>),
    Reopened(Result<Segmentation, String>, recent::Entry),
    Exported(Result<PathBuf, String>),
    ProjectSaved(Result<PathBuf, String>),
    ProjectOpened(
        Result<(project::Project, Option<RgbaImage>), String>,
        recent::Entry,
    ),
    ProductionOpened(
        Result<
            (
                Option<tempfile::NamedTempFile>,
                Segmentation,
                production::WorkContext,
            ),
            String,
        >,
    ),
    ProductionAdopted(Result<(String, production::Job), String>),
    #[allow(dead_code)]
    RemoteSegmented(Result<(Segmentation, Option<serde_json::Value>), String>),
    ModelImported(Result<legacy_projects::ImportedModel, String>),
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, serde::Deserialize, serde::Serialize)]
pub(crate) enum PathAction {
    Image,
    Manifest,
    Runtime,
    Reopen,
    ImportPng,
    ImportPsd,
    ImportComplexPsd,
    ImportModelPack,
    OpenProject,
    SaveProject,
    Export,
    ExportPsd,
    ExportModelPack,
    MotionFile,
    MotionVideo,
    FaceVideo,
    BatchAddImage,
}

impl PathAction {
    pub(crate) fn title(self) -> &'static str {
        match self {
            Self::Image => "打开立绘",
            Self::Manifest => "选择分层模型",
            Self::Runtime => "选择运行时库",
            Self::Reopen => "打开已保存图层",
            Self::ImportPng => "导入 PNG 图层目录",
            Self::ImportPsd => "导入 PSD",
            Self::ImportComplexPsd => "导入分组 PSD（本机兼容服务）",
            Self::ImportModelPack => "导入外部模型包（.model3.json / .iki / .zip）",
            Self::OpenProject => "打开本地项目",
            Self::SaveProject => "将本地项目另存为快照",
            Self::Export => "选择 PNG 导出目录",
            Self::ExportPsd => "选择 PSD 导出目录",
            Self::ExportModelPack => "选择模型包交付导出目录",
            Self::MotionFile => "选择动作文件（.motion3.json）",
            Self::MotionVideo => "选择动作重定向参考视频（.mp4 / .mov / .webm）",
            Self::FaceVideo => "选择本地面捕视频文件（.mp4 / .webm / .mov）",
            Self::BatchAddImage => "添加立绘至批量生产队列（PNG / JPEG / WebP）",
        }
    }

    #[allow(dead_code)]
    pub(crate) fn short_tag(self) -> &'static str {
        match self {
            Self::OpenProject | Self::SaveProject => "项目",
            Self::Image | Self::BatchAddImage => "立绘",
            Self::ImportPsd | Self::ImportComplexPsd | Self::ExportPsd => "PSD",
            Self::Reopen | Self::ImportPng | Self::Export => "图层",
            Self::ImportModelPack | Self::ExportModelPack => "模型包",
            Self::Manifest => "模型",
            Self::Runtime => "ORT",
            Self::MotionFile => "动作",
            Self::MotionVideo | Self::FaceVideo => "视频",
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Default)]
pub(crate) enum LayerFilter {
    #[default]
    All,
    VisibleOnly,
    HiddenPartsOnly,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Default)]
pub(crate) enum LayerViewMode {
    #[default]
    Composite,
    Source,
    SelectedOnly,
    PeelShift,
    Explode25D,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, serde::Deserialize, serde::Serialize)]
pub(crate) enum Stage {
    Create,
    Layers,
    Rig,
    Motion,
    FaceCapture,
    Pet,
    Production,
    Preview,
    Debug,
}

impl Stage {
    pub(crate) fn normalized(self) -> Self {
        match self {
            Self::Layers | Self::Debug => Self::Create,
            other => other,
        }
    }
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub(crate) enum SettingsTab {
    #[default]
    Engine,
    Downloads,
    Diagnostics,
    Compliance,
    Help,
    Voice,
    LegacyApi,
}

pub(crate) struct Studio {
    pub(crate) atelier: atelier::Atelier,
    pub(crate) characters: character_store::CharacterStore,
    pub(crate) recovery:project::Recovery,
    pub(crate) confirm_layers: bool,
    pub(crate) split_drag: Option<egui::Pos2>,
    pub(crate) split_mode: bool,
    pub(crate) split_request: Option<[f32;4]>,
    pub(crate) local_library: bool,
    pub(crate) show_generator: bool,
    pub(crate) home: bool,
    pub(crate) paint: Option<paint::Editor>,
    pub(crate) project_library: legacy_projects::Library,
    pub(crate) library_hub: library_hub::LibraryHub,
    pub(crate) companion_chat: companion_chat::CompanionChat,
    pub(crate) settings_center: settings_center::SettingsCenter,
    pub(crate) splash: splash::SplashScreen,
    pub(crate) command_palette: command_palette::CommandPalette,
    last_window_state: Option<window_state::SavedWindowState>,
    pub(crate) generation: generation::Panel,
    pub(crate) inspection: inspection::Inspector,
    painted_source: Option<tempfile::NamedTempFile>,
    pub(crate) stage: Stage,
    pub(crate) zoom: f32,
    pub(crate) checkerboard: bool,
    pub(crate) layer_search: String,
    pub(crate) layer_filter: LayerFilter,
    pub(crate) layer_view_mode: LayerViewMode,
    pub(crate) peel_px: f32,
    pub(crate) solo_snapshot: Option<(usize, Vec<bool>)>,
    pub(crate) has_unsaved_edits: bool,
    pub(crate) recent: Vec<recent::Entry>,
    pub(crate) mascot: Option<egui::TextureHandle>,
    startup: Option<mpsc::Receiver<Result<RgbaImage, String>>>,
    pub(crate) motion: motion::Editor,
    pub(crate) rig: rig::Editor,
    pub(crate) tools: runtime_tools::Tools,
    #[cfg(windows)]
    pub(crate) tray: Option<tray::Tray>,
    pub(crate) compatibility: compatibility::Workbench,
    pub(crate) diagnostics: diagnostics::Diagnostics,
    pub(crate) face_capture: face_capture::FaceCapturePanel,
    pub(crate) live_preview: live_preview::LivePreview,
    pub(crate) pet_center: pet_center::PetCenterPanel,
    pub(crate) pipeline: pipeline_bridge::PipelineBridge,
    pub(crate) floating_pet: floating_pet::FloatingPetHost,
    pub(crate) production: production::Panel,
    pub(crate) production_work: Option<production::WorkContext>,
    production_source: Option<tempfile::NamedTempFile>,
    pub(crate) remote_method: String,
    pub(crate) layer_evidence: Option<serde_json::Value>,
    pub(crate) image_check: Option<String>,
    pub(crate) retouch: Option<retouch::Panel>,
    pub(crate) settings: workspace_store::AppSettings,
    pub(crate) compliance_open: bool,
    pub(crate) settings_tab: SettingsTab,
    pub(crate) export_open: bool,
    pub(crate) show_timeline_drawer: bool,
    pub(crate) link_face_to_pet: bool,
    pub(crate) event_log: compliance::EventLog,
    pub(crate) env_probe: desktop_probe::EnvProbe,
    pub(crate) backend: runtime::Runtime,
    pub(crate) image: Option<PathBuf>,
    pub(crate) manifest: Option<PathBuf>,
    pub(crate) runtime: PathBuf,
    pub(crate) segmentation: Option<Arc<Segmentation>>,
    pub(crate) original_preview: Option<egui::TextureHandle>,
    layer_preview: Option<egui::TextureHandle>,
    layer_thumbs: std::collections::HashMap<usize, egui::TextureHandle>,
    pub(crate) selected_layer: Option<usize>,
    composite_preview: Option<egui::TextureHandle>,
    pub(crate) show_source: bool,
    pub(crate) undo: Vec<Vec<inference::Layer>>,
    pub(crate) redo: Vec<Vec<inference::Layer>>,
    job: Option<mpsc::Receiver<JobResult>>,
    path_dialog: Option<(PathAction, String)>,
    pub(crate) status: String,
    pub(crate) error: Option<String>,
}

impl Studio {
    fn new(
        ctx: &egui::Context,
        image: Option<PathBuf>,
        manifest: Option<PathBuf>,
        runtime: PathBuf,
    ) -> Self {
        let settings = workspace_store::load_settings();
        theme::install_theme_mode(ctx, settings.theme);
        let mut event_log = compliance::EventLog::default();
        event_log.push(
            compliance::LogLevel::Info,
            "BOOT",
            "Pygmalion Studio initialized (pure native desktop; zero local web UI; zero upload)",
        );
        let mut studio = Self {
            home: image.is_none(),
            confirm_layers:false, split_mode:false,split_drag:None,split_request:None,local_library:false,show_generator:true,
            paint: None,
            project_library: legacy_projects::Library::default(),
            library_hub: library_hub::LibraryHub::default(),
            companion_chat: companion_chat::CompanionChat::default(),
            settings_center: settings_center::SettingsCenter::default(),
            splash: splash::SplashScreen::default(),
            command_palette: command_palette::CommandPalette::default(),
            last_window_state: None,
            generation: generation::Panel::default(),
            inspection: inspection::Inspector::default(),
            atelier:Default::default(),
            characters: character_store::CharacterStore::open_default(),
            recovery:Default::default(),
            painted_source: None,
            stage: Stage::Create,
            zoom: 1.0,
            checkerboard: true,
            layer_search: String::new(),
            layer_filter: LayerFilter::All,
            layer_view_mode: LayerViewMode::Composite,
            peel_px: 10.0,
            solo_snapshot: None,
            has_unsaved_edits: false,
            recent: recent::load(),
            mascot: None,
            startup: None,
            motion: motion::Editor::default(),
            rig: rig::Editor::default(),
            tools: runtime_tools::Tools::default(),
            #[cfg(windows)]
            tray: None,
            compatibility: compatibility::Workbench::default(),
            diagnostics: diagnostics::Diagnostics::default(),
            face_capture: face_capture::FaceCapturePanel::default(),
            live_preview: live_preview::LivePreview::default(),
            pet_center: pet_center::PetCenterPanel::default(),
            pipeline: pipeline_bridge::PipelineBridge::default(),
            floating_pet: floating_pet::FloatingPetHost::default(),
            production: production::Panel::default(),
            production_work: None,
            production_source: None,
            remote_method: "semantic_auto".into(),
            layer_evidence: None,
            image_check: None,
            retouch: None,
            settings,
            compliance_open: false,
            settings_tab: SettingsTab::Engine,
            export_open: false,
            show_timeline_drawer: false,
            link_face_to_pet: true,
            event_log,
            env_probe: desktop_probe::EnvProbe::default(),
            backend: runtime::Runtime::start(),
            image: None,
            manifest,
            runtime,
            segmentation: None,
            original_preview: None,
            layer_preview: None,
            layer_thumbs: std::collections::HashMap::new(),
            selected_layer: None,
            composite_preview: None,
            show_source: true,
            undo: Vec::new(),
            redo: Vec::new(),
            job: None,
            path_dialog: None,
            status: "就绪 · 拖入立绘/PSD 或按 Ctrl+K 呼出快捷命令面板".into(),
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
            let result = image::load_from_memory(include_bytes!("../../../assets/icon/logo_512.png"))
                .map(|image| image.into_rgba8())
                .map_err(|error| error.to_string());
            let _ = send.send(result);
            ctx.request_repaint();
        });
    }

    fn reset_work(&mut self) {
        self.atelier.reset();
        self.confirm_layers=false;
        self.show_generator=false;
        self.split_mode=false;
        self.split_drag=None;
        self.split_request=None;
        if self.pipeline.last_build.as_ref().is_some_and(|r|r.model3_json == self.tools.model) {
            self.tools.model.clear();
        }
        self.pipeline.reset_input();
        self.live_preview.clear_source();
        self.segmentation = None;
        self.layer_evidence = None;
        self.image_check = None;
        self.retouch = None;
        self.production_work = None;
        self.production_source = None;
        self.layer_search.clear();
        self.layer_filter = LayerFilter::All;
        self.layer_view_mode = LayerViewMode::Composite;
        self.solo_snapshot = None;
        self.has_unsaved_edits = false;
        self.layer_preview = None;
        self.layer_thumbs.clear();
        self.selected_layer = None;
        self.composite_preview = None;
        self.show_source = true;
        self.undo.clear();
        self.redo.clear();
        self.live_preview.invalidate();
        self.error = None;
        self.status = "等待分层".into();
    }

    fn load_image(&mut self, ctx: &egui::Context, path: PathBuf) {
        match inference::open_image(&path) {
            Ok(image) => {
                self.reset_work();
                let rgba = image.to_rgba8();
                self.pipeline.update_preflight_fast(&path, &rgba);
                self.atelier.source_box=atelier::alpha_box(&rgba);
                let edge=self.settings.atelier.pace.edge();
                let preview = image.thumbnail(edge,edge).into_rgba8();
                self.original_preview = Some(load_texture(ctx, "source", &preview));
                self.stage = Stage::Create;
                self.home = false;
                self.status = format!("已载入立绘 · {}×{}", image.width(), image.height());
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

    pub(crate) fn active_character_name(&self) -> String {
        if let Some(name) = self.characters.active_name()
            && !name.trim().is_empty()
        {
            return name.trim().to_string();
        }
        if let Some(seg) = &self.segmentation
            && !seg.model_name.trim().is_empty()
            && seg.model_name != "self_split_52"
            && seg.model_name != "universal_vlm_52"
        {
            return seg.model_name.clone();
        }
        if let Some(path) = &self.image
            && let Some(stem) = path.file_stem().and_then(|s| s.to_str())
            && !stem.trim().is_empty()
        {
            return stem.trim().to_string();
        }
        if !self.companion_chat.character_name.trim().is_empty() {
            return self.companion_chat.character_name.clone();
        }
        "未命名角色".into()
    }

    /// Persist the active character snapshot into its isolated folder before switching or creating.
    pub(crate) fn persist_active_character(&mut self) {
        let Some(active_id) = self.characters.active_id.clone() else {
            return;
        };
        if self.image.is_none() && self.segmentation.is_none() {
            return;
        }
        let settings = self.snapshot_settings();
        let has_model = !self.tools.model.trim().is_empty();
        if let Err(err) = self.characters.save_snapshot_for(
            &active_id,
            self.image.as_deref(),
            self.segmentation.clone(),
            settings,
            has_model,
        ) {
            self.event_log.push(
                compliance::LogLevel::Warn,
                "CHARACTER",
                format!("自动保存当前角色失败：{err}"),
            );
        }
    }

    /// Create a brand-new isolated character and cleanly reset workspace state so zero data leaks.
    pub(crate) fn create_new_character(
        &mut self,
        ctx: &egui::Context,
        name: &str,
        description: &str,
        source: character_store::CreationSource,
        duplicate_from: Option<String>,
    ) {
        self.persist_active_character();
        let created = match source {
            character_store::CreationSource::Duplicate => {
                if let Some(src_id) = duplicate_from.as_deref() {
                    self.characters.duplicate_character(src_id, Some(name))
                } else {
                    self.characters.create_character(name, description, source)
                }
            }
            _ => self.characters.create_character(name, description, source),
        };
        let record = match created {
            Ok(rec) => rec,
            Err(err) => {
                self.error = Some(err);
                return;
            }
        };

        // Strictly isolate workspace state from previous character
        self.reset_work();
        self.image = None;
        self.original_preview = None;
        self.painted_source = None;
        self.paint = None;
        self.tools.model.clear();
        self.confirm_layers = false;
        self.has_unsaved_edits = false;
        self.home = false;
        self.local_library = false;
        self.characters.new_dialog_open = false;
        self.generation.set_character(record.id.clone(), record.name.clone());
        self.companion_chat.character_id = record.id.clone();
        self.companion_chat.character_name = record.name.clone();
        self.stage = Stage::Create;
        self.settings.show_left_panel = true;
        self.settings.show_right_panel = true;
        self.status = format!("已新建独立角色：{}", record.name);
        self.event_log.push(
            compliance::LogLevel::Info,
            "CHARACTER",
            format!("Created isolated character {} ({})", record.name, record.id),
        );

        match source {
            character_store::CreationSource::Prompt => {
                self.show_generator = true;
                if !record.description.is_empty() {
                    self.generation.set_prompt(record.description.clone());
                }
            }
            character_store::CreationSource::LocalImage => {
                self.show_generator = false;
                self.choose_path(ctx, PathAction::Image);
            }
            character_store::CreationSource::AssetLibrary => {
                self.show_generator = true;
                self.local_library = true;
            }
            character_store::CreationSource::Duplicate => {
                self.show_generator = false;
                if let Ok(proj) = self.characters.project_path(&record.id)
                    && proj.is_file()
                {
                    self.apply_path(ctx, PathAction::OpenProject, proj);
                }
            }
            character_store::CreationSource::Blank => {
                self.show_generator = false;
            }
            character_store::CreationSource::ImportModel => {
                self.show_generator = false;
                self.choose_path(ctx, PathAction::ImportModelPack);
            }
        }
    }

    /// Switch cleanly to another isolated character, saving the current character first.
    pub(crate) fn switch_to_character(&mut self, ctx: &egui::Context, id: &str) {
        if self.characters.active_id.as_deref() == Some(id) {
            self.home = false;
            self.local_library = false;
            return;
        }
        self.persist_active_character();
        let Some(rec) = self.characters.characters.iter().find(|c| c.id == id).cloned() else {
            self.error = Some("找不到要切换的角色".into());
            return;
        };
        self.characters.active_id = Some(rec.id.clone());
        self.characters.generation = self.characters.generation.wrapping_add(1);
        self.reset_work();
        self.image = None;
        self.original_preview = None;
        self.painted_source = None;
        self.paint = None;
        self.tools.model.clear();
        self.home = false;
        self.local_library = false;
        self.generation.set_character(rec.id.clone(), rec.name.clone());
        self.companion_chat.character_id = rec.id.clone();
        self.companion_chat.character_name = rec.name.clone();
        if let Ok(proj) = self.characters.project_path(&rec.id)
            && proj.is_file()
        {
            self.apply_path(ctx, PathAction::OpenProject, proj);
            self.status = format!("已切换到角色：{}", rec.name);
        } else {
            self.stage = Stage::Create;
            self.show_generator = true;
            self.status = format!("已切换到空白角色：{} · 请添加图片或创作角色", rec.name);
        }
    }

    /// One-click end-to-end automated Live2D production:
    /// Source Portrait -> Pre-Flight -> 52-Slot Layering -> LayerIR/Peel QA ->
    /// Auto-Mesh/Deformer/60fps Physics/.moc3 Compile -> Deploy Ready.
    pub(crate) fn start_full_auto_pipeline(&mut self, ctx: &egui::Context, jump_to_deploy: bool) {
        if self.segmentation.is_some() {
            self.start_compile_current_layers(ctx, jump_to_deploy);
            return;
        }
        let name = self.active_character_name();
        let python = self.tools.python_executable().to_string();
        let repo_root = self.tools.repo_root();
        let result = if let Some(img_path) = self.image.clone() {
            self.pipeline.full_body=self.settings.atelier.full_body;
        self.pipeline.check_motion=!self.settings.atelier.skip_motion_check;
            self.pipeline.start_full_auto_from_image(
                ctx,
                img_path,
                name.clone(),
                python,
                repo_root,
                jump_to_deploy,
            )
        } else {
            Err("请先导入立绘图片或生成角色素材".into())
        };
        match result {
            Ok(()) => {
                self.error = None;
                self.atelier.minimized=false;self.atelier.summary=false;
                self.status = format!("正在制作模型：{name}…");
                self.event_log.push(
                    compliance::LogLevel::Info,
                    "PIPELINE",
                    format!("启动全自动 Live2D 生产管线 ({name})"),
                );
            }
            Err(err) => {
                self.error = Some(err);
            }
        }
    }

    /// Compile currently edited layers directly into deployable Live2D model3/moc3/physics3/vtube pack.
    pub(crate) fn start_compile_current_layers(&mut self, ctx: &egui::Context, jump_to_deploy: bool) {
        let Some(seg) = self.segmentation.clone() else {
            if self.image.is_some() {
                self.start_full_auto_pipeline(ctx, jump_to_deploy);
            } else {
                self.error = Some("请先载入或分层角色图层后再编译模型".into());
            }
            return;
        };
        let name = self.active_character_name();
        let python = self.tools.python_executable().to_string();
        let repo_root = self.tools.repo_root();
        self.pipeline.full_body=self.settings.atelier.full_body;
        self.pipeline.check_motion=!self.settings.atelier.skip_motion_check;
        match self.pipeline.start_build_from_segmentation(
            ctx,
            seg,
            &self.live_preview.bindings,
            name.clone(),
            python,
            repo_root,
            jump_to_deploy,
        ) {
            Ok(()) => {
                self.error = None;
                self.atelier.minimized=false;self.atelier.summary=false;
                self.status = format!("正在将当前精修图层编译为可部署 Live2D 模型：{name}…");
                self.event_log.push(
                    compliance::LogLevel::Info,
                    "BUILD",
                    format!("开始编译当前图层包 → Live2D 模型 ({name})"),
                );
            }
            Err(err) => self.error = Some(err),
        }
    }

    /// Launch or close the native borderless transparent floating desktop pet window directly on the OS desktop.
    pub(crate) fn toggle_floating_desktop_pet(&mut self, ctx: &egui::Context) {
        if self.floating_pet.open {
            self.floating_pet.close();
            self.status = "已关闭系统桌面透明浮窗桌宠".into();
            return;
        }
        if let Some(seg) = &self.segmentation {
            self.live_preview.sync_segmentation(ctx, seg);
        }
        if !self.live_preview.has_layers() {
            self.error = Some("请先完成角色分层或一键全自动生成，再直出系统桌面桌宠".into());
            return;
        }
        let name = self.active_character_name();
        self.floating_pet.launch(&name, true, false);
        self.status = format!("已直出系统桌面透明浮窗桌宠：{name}（60 FPS 自由漫步 / 拖拽抛落 / 鼠标穿透）");
        self.event_log.push(
            compliance::LogLevel::Info,
            "DESKTOP_PET",
            format!("Launched native transparent floating desktop pet for {name}"),
        );
    }

    pub(crate) fn start_paint(&mut self) {
        if let Some(idx) = self.selected_layer
            && self.segmentation.is_some()
        {
            self.start_paint_layer(idx);
            return;
        }
        if let Some(path) = &self.image {
            match paint::Editor::new(path) {
                Ok(editor) => self.paint = Some(editor),
                Err(error) => self.error = Some(format!("无法进入手绘编辑：{error}")),
            }
        }
    }

    pub(crate) fn start_paint_layer(&mut self, index: usize) {
        let Some(doc) = &self.segmentation else {
            return;
        };
        let Some(layer) = doc.layers.get(index) else {
            return;
        };
        if layer.locked {
            self.status = format!("图层「{}」已锁定，请先解锁再手绘精修", layer.name);
            return;
        }
        let img = doc.layer_image(index);
        self.paint = Some(paint::Editor::from_rgba(
            img,
            Some((index, layer.name.clone())),
        ));
    }

    pub(crate) fn apply_paint(&mut self, ctx: &egui::Context) -> Result<(), Box<dyn std::error::Error>> {
        let Some(editor) = &self.paint else {
            return Ok(());
        };
        if let Some(layer_idx) = editor.target_layer_index() {
            let painted = editor.png().clone();
            if let Some(doc) = self.segmentation.as_mut().map(Arc::make_mut)
                && layer_idx < doc.layers.len()
            {
                self.undo.push(doc.layers.clone());
                self.redo.clear();
                doc.replace_layer_image(layer_idx, painted);
                // Reset baked color grade so we don't double-apply on top of painted pixels
                if let Some(l) = doc.layers.get_mut(layer_idx) {
                    l.reset_color_grade();
                }
                self.has_unsaved_edits = true;
                self.pipeline.bump_layer_revision();
                self.invalidate_preview();
                self.status = "已将精修写回当前图层 · 可按 Ctrl+Z 撤销".into();
            }
            self.paint = None;
            return Ok(());
        }
        let mut file = tempfile::Builder::new().suffix(".png").tempfile()?;
        editor.png().write_to(&mut file, image::ImageFormat::Png)?;
        let preview = image::imageops::thumbnail(editor.png(), 800, 800);
        let preflight = pipeline_bridge::compute_preflight_fast(file.path(), editor.png());
        self.reset_work();
        self.pipeline.preflight = Some(preflight);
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
        if let Some(layers) = &project.layers {
            self.pipeline.mark_layers_updated(layers, None);
        }
        self.segmentation = project.layers.map(Arc::new);
        self.show_source = self.segmentation.is_none();
        self.stage = project.stage;
        self.tools.model = project
            .model
            .map(|path| path.to_string_lossy().into_owned())
            .unwrap_or_default();
        self.home = false;
        if self.tools.model.ends_with(".model3.json"){self.pet_center.register_imported_model(&self.tools.model);}
        self.status = format!("已打开旧项目 {} · 可另存为本地快照", project.name);
    }

    pub(crate) fn open_generated(&mut self, ctx: &egui::Context, product: generation::Product) {
        match inference::open_image(product.image.path()) {
            Ok(image) => {
                self.reset_work();
                let rgba = image.to_rgba8();
                self.pipeline.update_preflight_fast(product.image.path(), &rgba);
                self.atelier.source_box=atelier::alpha_box(&rgba);
                self.paint = None;
                self.original_preview = Some(load_texture(
                    ctx,
                    "generated-artwork",
                    &image.thumbnail(800, 800).into_rgba8(),
                ));
                self.image = Some(product.image.path().to_owned());
                self.painted_source = Some(product.image);
                self.status = product.notices;
                self.stage=Stage::Create;
                self.home=false;
                self.has_unsaved_edits=true;
                match product.next {
                    generation::Target::Canvas=>self.confirm_layers=true,
                    generation::Target::Segment=>self.start_segmentation(ctx),
                    generation::Target::Build=>self.start_full_auto_pipeline(ctx,false),
                    generation::Target::SaveProject=>self.choose_path(ctx,PathAction::SaveProject),
                }
            }
            Err(error) => self.error = Some(format!("无法打开生成立绘：{error}")),
        }
    }

    fn remember(&mut self, entry: recent::Entry) {
        if let Err(error) = recent::remember(&mut self.recent, entry) {
            self.error = Some(format!("无法保存最近打开记录：{error}"));
        }
    }

    pub(crate) fn start_segmentation(&mut self, ctx: &egui::Context) {
        self.confirm_layers=false;self.show_generator=false;
        let Some(image) = self.image.clone() else {
            return;
        };
        let manifest = self.manifest.clone();
        let runtime = self.runtime.clone();
        let use_onnx = manifest.is_some() && desktop_probe::EnvProbe::runtime_found(&runtime);
        let python = self.tools.python_executable().to_owned();
        let repo_root = self.tools.repo_root();
        self.status = if use_onnx {
            "正在识别各个部件…".into()
        } else {
            "正在识别各个部件…".into()
        };
        let (sender, receiver) = mpsc::channel();
        self.job = Some(receiver);
        let ctx = ctx.clone();
        std::thread::spawn(move || {
            let result = if let (true, Some(manifest)) = (use_onnx, manifest) {
                inference::segment(&image, &manifest, &runtime).map_err(|e| e.to_string())
            } else {
                inference::Segmentation::segment_52_python(&image, &python, &repo_root)
                    .map_err(|e| e.to_string())
            };
            let _ = sender.send(JobResult::Segmented(result));
            ctx.request_repaint();
        });
    }

    pub(crate) fn choose_path(&mut self, ctx: &egui::Context, action: PathAction) {
        #[cfg(any(windows, target_os = "macos"))]
        {
            let picker = rfd::FileDialog::new().set_title(action.title());
            let path = match action {
                PathAction::Image | PathAction::BatchAddImage => picker
                    .add_filter("PNG / JPEG / WebP", &["png", "jpg", "jpeg", "webp"])
                    .pick_file(),
                PathAction::Manifest => picker.add_filter("model.json", &["json"]).pick_file(),
                PathAction::Runtime => picker.pick_file(),
                PathAction::OpenProject => picker.add_filter("project.json", &["json"]).pick_file(),
                PathAction::ImportPsd | PathAction::ImportComplexPsd => {
                    picker.add_filter("PSD", &["psd"]).pick_file()
                }
                PathAction::ImportModelPack => picker
                    .add_filter("Live2D / Iki Model Pack", &["json", "iki", "zip", "moc3"])
                    .pick_file(),
                PathAction::Reopen => picker.add_filter("layers.json", &["json"]).pick_file(),
                PathAction::MotionFile => picker
                    .add_filter("Live2D Motion (.motion3.json)", &["json"])
                    .pick_file(),
                PathAction::MotionVideo | PathAction::FaceVideo => picker
                    .add_filter("Video (.mp4 / .mov / .webm)", &["mp4", "mov", "webm", "mkv"])
                    .pick_file(),
                PathAction::Export
                | PathAction::ExportPsd
                | PathAction::ExportModelPack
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
                PathAction::Image | PathAction::BatchAddImage => self.image.as_deref(),
                PathAction::Manifest => self.manifest.as_deref(),
                PathAction::Runtime => Some(self.runtime.as_path()),
                PathAction::Reopen
                | PathAction::ImportPng
                | PathAction::ImportPsd
                | PathAction::ImportComplexPsd
                | PathAction::ImportModelPack
                | PathAction::OpenProject
                | PathAction::MotionFile
                | PathAction::MotionVideo
                | PathAction::FaceVideo => None,
                PathAction::Export
                | PathAction::ExportPsd
                | PathAction::ExportModelPack
                | PathAction::SaveProject => self.image.as_ref().and_then(|path| path.parent()),
            };
            self.path_dialog = Some((
                action,
                initial
                    .map(|p| p.to_string_lossy().into_owned())
                    .unwrap_or_default(),
            ));
        }
    }

    pub(crate) fn apply_path(&mut self, ctx: &egui::Context, action: PathAction, path: PathBuf) {
        match action {
            PathAction::Image => self.load_image(ctx, path),
            PathAction::Manifest => {
                self.reset_work();
                self.status = format!("已选择模型：{}", path.display());
                self.manifest = Some(path);
            }
            PathAction::Runtime => {
                self.reset_work();
                self.status = format!("已选择运行时库：{}", path.display());
                self.runtime = path;
            }
            PathAction::ImportModelPack => {
                if !path.exists() {
                    self.error = Some(format!("外部模型包路径不存在：{}", path.display()));
                    return;
                }
                let is_zip = path
                    .extension()
                    .and_then(|value| value.to_str())
                    .is_some_and(|extension| extension.eq_ignore_ascii_case("zip"));
                if is_zip {
                    self.start_model_zip_import(ctx, path);
                    return;
                }
                let display = path.to_string_lossy().into_owned();
                self.tools.model = display.clone();
                if display.starts_with("/output/") {
                    self.rig.source = display.clone();
                }
                self.home = false;
                self.pet_center.register_imported_model(&self.tools.model);
                if self.stage!=Stage::Pet{ self.stage = Stage::Rig; }
                let msg = format!("已导入外部模型包并同步至绑定/动画/桌宠：{}", path.display());
                self.status = msg.clone();
                self.error = None;
                self.event_log
                    .push(compliance::LogLevel::Info, "MODEL_PACK", msg);
                self.remember(recent::Entry { path, action });
            }
            PathAction::Reopen
            | PathAction::ImportPng
            | PathAction::ImportPsd
            | PathAction::ImportComplexPsd => {
                let port = self.compatibility.port();
                self.status = "正在读取图层…".into();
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
                self.status = "正在恢复项目快照…".into();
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
                let settings=self.snapshot_settings();
                self.recovery.manual=Some(self.edit_revision());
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
            PathAction::ExportModelPack => self.export_model_pack_to_dir(path),
            PathAction::MotionFile => {
                self.home = false;
                self.stage = Stage::Motion;
                self.motion.load_from_path(&path);
                self.status = format!("已载入动作文件：{}", path.display());
            }
            PathAction::MotionVideo => {
                self.home = false;
                self.stage = Stage::Motion;
                self.motion.set_video_path(&path);
                self.status = format!("已设置动作重定向参考视频：{}", path.display());
            }
            PathAction::FaceVideo => {
                self.home = false;
                self.stage = Stage::FaceCapture;
                self.face_capture.set_video_path(&path);
                self.status = format!("已设置面捕本地视频源：{}", path.display());
            }
            PathAction::BatchAddImage => {
                self.home = false;
                self.stage = Stage::Production;
                self.production.append_source_path(&path);
                self.status = format!("已添加立绘到批量队列：{}", path.display());
            }
        }
    }

    fn export_model_pack_to_dir(&mut self, parent: PathBuf) {
        let Some(seg) = self.segmentation.as_deref() else {
            self.error = Some("请先打开或生成图层后再导出模型包".into());
            return;
        };
        let ir = layer_ir::build_layer_ir(seg);
        if let Err(errors) = layer_ir::validate_layer_ir(&ir) {
            self.error = Some(format!("LayerIR 校验未通过：{}", errors.join("；")));
            return;
        }
        let manifest = layer_ir::build_rig_manifest(&ir);
        let result = (|| -> Result<PathBuf, String> {
            let bundle_dir = parent.join("pygmalion_model_pack");
            std::fs::create_dir_all(&bundle_dir).map_err(|e| e.to_string())?;
            psd::export(seg, &bundle_dir).map_err(|e| e.to_string())?;
            workspace_store::write_json_atomic(&bundle_dir.join("layer_ir.json"), &ir)
                .map_err(|e| e.to_string())?;
            workspace_store::write_json_atomic(&bundle_dir.join("rig_manifest.json"), &manifest)
                .map_err(|e| e.to_string())?;
            let layers = seg.export(&bundle_dir).map_err(|e| e.to_string())?;
            self.live_preview.bindings.save_for(&layers, seg)?;
            Ok(bundle_dir)
        })();
        match result {
            Ok(dir) => {
                let msg = format!(
                    "已导出模型包（RLE PSD + LayerIR + rig_manifest + PNG 图层包）→ {}",
                    dir.display()
                );
                self.status = msg.clone();
                self.error = None;
                self.event_log
                    .push(compliance::LogLevel::Info, "EXPORT_PACK", msg);
            }
            Err(err) => {
                self.event_log
                    .push(compliance::LogLevel::Error, "EXPORT_PACK", err.clone());
                self.error = Some(format!("导出模型包失败：{err}"));
            }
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
                | PathAction::ExportModelPack
                | PathAction::ImportPng
                | PathAction::SaveProject => "输入已有目录的绝对路径",
                _ => "输入文件的绝对路径",
            });
            let field = ui.add(egui::TextEdit::singleline(path).desired_width(500.0));
            if !field.has_focus() && !field.lost_focus() {
                field.request_focus();
            }
            let enter = field.lost_focus() && ui.input(|input| input.key_pressed(egui::Key::Enter));
            ui.horizontal(|ui| {
                let can_accept = !path.trim().is_empty();
                let accept = ui
                    .add_enabled(can_accept, theme::primary_btn("确定", can_accept))
                    .clicked();
                let cancel = ui.button("取消").clicked();
                ((accept || enter) && !path.trim().is_empty(), cancel)
            })
            .inner
        });
        if response.inner.0 {
            let path = PathBuf::from(path.trim());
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
        self.status = if as_psd {
            "正在导出 RLE 压缩 PSD…".into()
        } else {
            "正在导出 PNG 图层包…".into()
        };
        let (sender, receiver) = mpsc::channel();
        self.job = Some(receiver);
        let ctx = ctx.clone();
        let bindings = self.live_preview.bindings.clone();
        std::thread::spawn(move || {
            let result = if as_psd {
                psd::export(&result, &folder).map_err(|e| e.to_string())
            } else {
                result.export(&folder).map_err(|e| e.to_string()).and_then(|dir| {
                    bindings.save_for(&dir, &result)?;
                    Ok(dir)
                })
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
                let preflight = self.pipeline.preflight.take();
                self.reset_work();
                self.pipeline.preflight = preflight;
                if !self.settings.atelier.quiet&&!atelier::reduce_motion(ctx){ self.atelier.play_layers=Some(ctx.input(|i|i.time)); }
                self.status = format!("分层完成 · {} · {} 个部件", result.model_name, result.layers.len());
                self.pipeline.mark_layers_updated(&result, None);
                self.segmentation = Some(Arc::new(result));
                self.has_unsaved_edits=true;
                self.show_source = false;
            }
            JobResult::Reopened(Ok(result), entry) => {
                let bindings = if entry.action == PathAction::Reopen {
                    match live_preview::Bindings::load_for(entry.path.parent().unwrap_or(Path::new("."))) {
                        Ok(b) => b,
                        Err(e) => { self.error = Some(e); return; }
                    }
                } else { Default::default() };
                self.reset_work();
                self.live_preview.restore_bindings(bindings);
                self.paint = None;
                self.painted_source = None;
                self.image = None;
                let preview = image::imageops::thumbnail(&result.composite(), 800, 800);
                self.original_preview = Some(load_texture(ctx, "composite", &preview));
                self.status = format!("已打开 {} 个图层", result.layers.len());
                self.stage = Stage::Layers;self.show_generator=false;
                self.home = false;
                self.remember(entry);
                self.pipeline.mark_layers_updated(&result, None);
                self.segmentation = Some(Arc::new(result));
                self.show_source = false;
            }
            JobResult::ProjectOpened(Ok((project, source_preview)), entry) => {
                self.reset_work();
                self.paint = None;
                self.painted_source = None;
                self.image = project.source;
                self.atelier.source_box=source_preview.as_ref().and_then(atelier::alpha_box);
                self.original_preview = source_preview
                    .as_ref()
                    .map(|preview| load_texture(ctx, "project-source", preview));
                if let Some(layers) = &project.layers {
                    self.pipeline.mark_layers_updated(layers, None);
                }
                self.segmentation = project.layers.map(Arc::new);
                self.live_preview.restore_bindings(project.settings.bindings);
                self.motion.restore_snapshot(project.settings.motion);
                self.recovery.motion_rev=self.motion.revision();
                // Only re-link models previously compiled inside the local workspace.
                if let Some(runtime)=project.settings.runtime_model
                    && runtime.to_string_lossy().ends_with(".model3.json")&&runtime.is_file()
                    && let Some(root)=workspace_store::WorkspaceLayout::default_root()
                    && let (Ok(canon),Ok(base))=(runtime.canonicalize(),root.join("projects").canonicalize())
                    && canon.starts_with(base){
                    self.tools.model=runtime.to_string_lossy().into_owned();
                    self.pet_center.register_imported_model(&self.tools.model);
                }
                self.stage = if project.settings.stage==Stage::Production{Stage::Create}else{project.settings.stage};
                self.zoom = project.settings.zoom.clamp(0.18,12.);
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
                if self.recovery.manual==Some(self.edit_revision()){
                    self.live_preview.binding_dirty=false;
                    self.has_unsaved_edits = false;
                }
                self.status = format!("已保存项目快照 {}", path.display());
                self.remember(recent::Entry {
                    path,
                    action: PathAction::OpenProject,
                });
            }
            JobResult::Exported(Ok(folder)) => {
                self.status = format!("已导出到 {}", folder.display());
            }
            JobResult::ProductionOpened(Ok((source, result, context))) => {
                self.reset_work();
                self.paint = None;
                self.painted_source = None;
                self.image = source.as_ref().map(|file| file.path().to_path_buf());
                self.production_source = source;
                let preview = image::imageops::thumbnail(&result.composite(), 800, 800);
                self.original_preview = Some(load_texture(ctx, "composite", &preview));
                self.pipeline.mark_layers_updated(&result, None);
                self.segmentation = Some(Arc::new(result));
                self.show_source = false;
                self.stage = Stage::Layers;self.show_generator=false;
                self.home = false;
                self.production_work = Some(context.clone());
                self.status = format!(
                    "已打开生产工作台副本 · 任务 {} · {} 个图层",
                    context.job_id,
                    self.segmentation.as_ref().map_or(0, |doc| doc.layers.len())
                );
            }
            JobResult::RemoteSegmented(Ok((result, evidence))) => {
                self.reset_work();
                self.paint = None;
                self.painted_source = None;
                self.production_work = None;
                let preview = image::imageops::thumbnail(&result.composite(), 800, 800);
                self.original_preview = Some(load_texture(ctx, "composite", &preview));
                self.pipeline.mark_layers_updated(&result, None);
                self.segmentation = Some(Arc::new(result));
                self.layer_evidence = evidence;
                self.show_source = false;
                self.stage = Stage::Layers;self.show_generator=false;
                self.home = false;
                let count = self.segmentation.as_ref().map_or(0, |doc| doc.layers.len());
                self.status = format!(
                    "部件拆分完成（{}）· {count} 个部件",
                    remote_layers::method_label(&self.remote_method)
                );
            }
            JobResult::ModelImported(Ok(model)) => {
                self.tools.model = model.model3_json.clone();
                self.rig.source = model.model3_url.clone();
                self.home = false;
                self.pet_center.register_imported_model(&self.tools.model);
                if self.stage!=Stage::Pet{ self.stage = Stage::Rig; }
                let consistency = match model.core_consistency {
                    Some(true) => "Core 一致性检查通过",
                    Some(false) => "Core 一致性检查未通过，请复核",
                    None => "未返回 Core 一致性结果",
                };
                let msg = format!(
                    "已通过本机服务导入模型 ZIP：{}（{consistency}）；运行与视觉质量仍需验收",
                    model.name
                );
                self.status = msg.clone();
                self.event_log
                    .push(compliance::LogLevel::Info, "MODEL_PACK", msg);
                self.error = None;
            }
            JobResult::ProductionAdopted(Ok((new_dir, job))) => {
                if let Some(context) = &mut self.production_work {
                    context.layers_dir = new_dir;
                }
                self.production.job = Some(job.clone());
                self.production.selected = Some(job.id.clone());
                self.production.notice =
                    "已保存精修层级并回流生产任务，任务将从图层阶段重新排队。".into();
                self.status = format!("已回流生产任务 {}", job.id);
            }
            JobResult::Segmented(Err(error))
            | JobResult::Reopened(Err(error), _)
            | JobResult::ProjectOpened(Err(error), _)
            | JobResult::ProjectSaved(Err(error))
            | JobResult::Exported(Err(error))
            | JobResult::ProductionOpened(Err(error))
            | JobResult::ProductionAdopted(Err(error))
            | JobResult::RemoteSegmented(Err(error))
            | JobResult::ModelImported(Err(error)) => {
                self.error = Some(error);
            }
        }
    }

    fn start_model_zip_import(&mut self, ctx: &egui::Context, path: PathBuf) {
        let port = self.compatibility.port();
        self.status = format!("正在通过本机服务校验并导入模型 ZIP：{}", path.display());
        self.error = None;
        let (sender, receiver) = mpsc::channel();
        self.job = Some(receiver);
        let ctx = ctx.clone();
        std::thread::spawn(move || {
            let result = legacy_projects::import_model_zip(port, &path);
            let _ = sender.send(JobResult::ModelImported(result));
            ctx.request_repaint();
        });
    }

    pub(crate) fn run_image_check(&mut self) {
        let image = if let Some(seg) = &self.segmentation {
            let has_base_pixels = seg.image.pixels().any(|p| p.0[3] > 0);
            Some(if has_base_pixels {
                seg.image.clone()
            } else {
                seg.composite()
            })
        } else {
            self.image
                .as_deref()
                .and_then(|path| inference::open_image(path).ok())
                .map(|image| image.into_rgba8())
        };
        match image {
            Some(image) => {
                let report = checks::inspect_image(&image);
                self.image_check = Some(report.summary());
                self.status = format!("立绘检查：{}", report.verdict);
            }
            None => {
                self.error = Some("请先打开一张立绘".into());
            }
        }
    }

    pub(crate) fn open_retouch(&mut self) {
        let Some(index) = self.selected_layer else {
            self.error = Some("请先在左侧选择一个图层再打开 AI 选区/局部补画".into());
            return;
        };
        let Some(layer) = self
            .segmentation
            .as_ref()
            .and_then(|doc| doc.layers.get(index))
        else {
            self.error = Some("当前没有可编辑的图层".into());
            return;
        };
        if layer.locked {
            self.status = "请先解锁图层再补画".into();
            return;
        }
        let layer_name = layer.name.clone();
        let layer_image = self
            .segmentation
            .as_ref()
            .map(|doc| doc.layer_image(index));
        let Some(layer_image) = layer_image else {
            self.error = Some("无法读取选中图层像素".into());
            return;
        };
        let panel = retouch::prepare(
            self.image.as_deref(),
            index,
            layer_name,
            layer_image,
        );
        self.retouch = Some(panel);
    }

    fn apply_retouch(&mut self, ctx: &egui::Context, action: retouch::Action) {
        let before = self.segmentation.as_ref().map(|doc| doc.layers.clone());
        let Some(document) = self.segmentation.as_mut().map(Arc::make_mut) else {
            self.error = Some("图层正在被后台任务读取，请稍候再编辑".into());
            return;
        };
        let (applied, selected, note) = match action {
            retouch::Action::Replace { index, image, note } => {
                (document.replace_layer_image(index, image), index, note)
            }
            retouch::Action::Add { index, name, image, note } => {
                let mut base = if name.trim().is_empty() {
                    "AI选区".to_owned()
                } else {
                    name.trim().to_owned()
                };
                let mut candidate = base.clone();
                let mut suffix = 2;
                while document.layers.iter().any(|layer| layer.name == candidate) {
                    candidate = format!("{base}_{suffix}");
                    suffix += 1;
                }
                base = candidate;
                let insert_index = index.min(document.layers.len());
                (
                    document.insert_layer_image(insert_index, base, image),
                    insert_index,
                    note,
                )
            }
        };
        if applied {
            if let Some(before) = before {
                if self.undo.len() == 32 {
                    self.undo.remove(0);
                }
                self.undo.push(before);
                self.redo.clear();
            }
            self.layer_preview = None;
            self.composite_preview = None;
            self.live_preview.invalidate();
            if let Some(doc) = self.segmentation.as_deref() {
                self.pipeline.mark_layers_updated(doc, None);
            }
            self.select_layer(ctx, Some(selected));
            self.layer_thumbs.clear();self.has_unsaved_edits=true;self.layer_evidence=None;
            self.status = format!("已应用：{note}（可撤销）");
        } else {
            self.error = Some("图层尺寸与画布不匹配或图层数量超过上限".into());
        }
    }

    #[allow(dead_code)]
    pub(crate) fn start_remote_segmentation(&mut self, ctx: &egui::Context, method: &str) {
        let Some(image) = self.image.clone() else {
            self.error = Some("请先打开一张立绘".into());
            return;
        };
        let port = self.compatibility.port();
        let method = method.to_owned();
        self.remote_method = method.clone();
        self.status = format!(
            "正在识别画面并拆分部件（{}），首次加载模型可能需要较长时间…",
            remote_layers::method_label(&method)
        );
        self.error = None;
        let (sender, receiver) = mpsc::channel();
        self.job = Some(receiver);
        let ctx = ctx.clone();
        std::thread::spawn(move || {
            let result = remote_layers::segment_via_go(port, &image, &method);
            let _ = sender.send(JobResult::RemoteSegmented(result));
            ctx.request_repaint();
        });
    }

    fn start_production_open(
        &mut self,
        ctx: &egui::Context,
        port: u16,
        job_id: String,
        work: production::WorkCopy,
    ) {
        self.status = "正在打开生产检查点副本…".into();
        self.error = None;
        let (sender, receiver) = mpsc::channel();
        self.job = Some(receiver);
        let ctx = ctx.clone();
        std::thread::spawn(move || {
            let result = legacy_projects::import_workbench(
                port,
                &work.layers_dir,
                work.image_url.as_deref(),
            )
            .map(|(source, segmentation)| {
                (
                    source,
                    segmentation,
                    production::WorkContext {
                        job_id,
                        work_id: work.id,
                        layers_dir: work.layers_dir,
                    },
                )
            })
            .map_err(|error| error.to_string());
            let _ = sender.send(JobResult::ProductionOpened(result));
            ctx.request_repaint();
        });
    }

    pub(crate) fn start_production_adopt(&mut self, ctx: &egui::Context, port: u16) {
        let Some(context) = self.production_work.clone() else {
            self.error = Some("当前没有来自生产任务的工作台副本".into());
            return;
        };
        let Some(segmentation) = self.segmentation.clone() else {
            self.error = Some("请先打开或生成图层".into());
            return;
        };
        self.status = "正在保存手工图层并回流生产任务…".into();
        self.error = None;
        let (sender, receiver) = mpsc::channel();
        self.job = Some(receiver);
        let ctx = ctx.clone();
        std::thread::spawn(move || {
            let result = (|| -> Result<(String, production::Job), String> {
                let new_dir = production::save_manual_layers(port, &context, &segmentation)?;
                let job = production::adopt_layers(
                    port,
                    &context.job_id,
                    &context.work_id,
                    &new_dir,
                )?;
                Ok((new_dir, job))
            })();
            let _ = sender.send(JobResult::ProductionAdopted(result));
            ctx.request_repaint();
        });
    }

    pub(crate) fn can_undo_active(&self) -> (bool, usize) {
        match self.stage.normalized() {
            Stage::Create => (!self.undo.is_empty(), self.undo.len()),
            Stage::Rig => {
                let n = if self.rig.has_loaded_state(){self.rig.undo_count()}else{self.live_preview.undo_bindings.len()};
                (n > 0, n)
            }
            _ => (false, 0),
        }
    }

    pub(crate) fn can_redo_active(&self) -> (bool, usize) {
        match self.stage.normalized() {
            Stage::Create => (!self.redo.is_empty(), self.redo.len()),
            Stage::Rig => {
                let n = if self.rig.has_loaded_state(){self.rig.redo_count()}else{self.live_preview.redo_bindings.len()};
                (n > 0, n)
            }
            _ => (false, 0),
        }
    }

    pub(crate) fn perform_undo(&mut self) {
        match self.stage.normalized() {
            Stage::Create => {
                if !self.undo.is_empty() {
                    self.restore_stack(true);
                    self.status = format!("已撤销图层操作（剩余可撤 {} 步）", self.undo.len());
                }
            }
            Stage::Rig => {
                if !self.rig.has_loaded_state(){
                    self.live_preview.restore_binding_step(true);
                }else if self.rig.undo_count() > 0 {
                    self.rig.undo();
                    self.status = format!("已撤销绑定编辑（剩余可撤 {} 步）", self.rig.undo_count());
                }
            }
            _ => {}
        }
    }

    pub(crate) fn perform_redo(&mut self) {
        match self.stage.normalized() {
            Stage::Create => {
                if !self.redo.is_empty() {
                    self.restore_stack(false);
                    self.status = format!("已重做图层操作（剩余可重做 {} 步）", self.redo.len());
                }
            }
            Stage::Rig => {
                if !self.rig.has_loaded_state(){
                    self.live_preview.restore_binding_step(false);
                }else if self.rig.redo_count() > 0 {
                    self.rig.redo();
                    self.status = format!("已重做绑定编辑（剩余可重做 {} 步）", self.rig.redo_count());
                }
            }
            _ => {}
        }
    }

    pub(crate) fn toggle_focus_mode(&mut self) {
        if self.settings.show_left_panel || self.settings.show_right_panel {
            self.atelier.focus=Some((self.settings.show_left_panel,self.settings.show_right_panel));
            self.settings.show_left_panel = false;
            self.settings.show_right_panel = false;
            self.status = "已进入画布专注模式（按 Ctrl+\\ 或点击底部「专注」恢复左右栏）".into();
        } else {
            (self.settings.show_left_panel,self.settings.show_right_panel)=self.atelier.focus.take().unwrap_or((true,true));
            self.status = "已恢复左右工具面板".into();
        }
        self.persist_settings();
    }

    pub(crate) fn toggle_solo_layer(&mut self, index: usize) {
        if let Some((solo_idx, saved_vis)) = self.solo_snapshot.take() {
            if solo_idx == index {
                self.edit_stack(|layers| {
                    for (layer, vis) in layers.iter_mut().zip(saved_vis.into_iter()) {
                        layer.visible = vis;
                    }
                });
                self.status = "已退出图层独显模式，恢复原始显隐状态".into();
                return;
            }
            // Switch solo directly to another layer while keeping original saved_vis
            let name = self
                .segmentation
                .as_ref()
                .and_then(|doc| doc.layers.get(index))
                .map(|l| l.name.clone())
                .unwrap_or_default();
            self.solo_snapshot = Some((index, saved_vis));
            self.edit_stack(|layers| {
                for (i, l) in layers.iter_mut().enumerate() {
                    l.visible = i == index;
                }
            });
            self.status = format!("正在独显图层「{name}」（再次右键或点击顶部横幅恢复）");
            return;
        }
        let Some(doc) = &self.segmentation else {
            return;
        };
        if index >= doc.layers.len() {
            return;
        }
        let saved_vis: Vec<bool> = doc.layers.iter().map(|l| l.visible).collect();
        let name = doc.layers[index].name.clone();
        self.solo_snapshot = Some((index, saved_vis));
        self.edit_stack(|layers| {
            for (i, l) in layers.iter_mut().enumerate() {
                l.visible = i == index;
            }
        });
        self.status = format!("正在独显图层「{name}」（右键或点击顶部横幅恢复全显）");
    }

    pub(crate) fn execute_palette_action(
        &mut self,
        ctx: &egui::Context,
        action: command_palette::PaletteAction,
        busy: bool,
    ) {
        use command_palette::PaletteAction;
        match action {
            PaletteAction::GoHome => self.home = true,
            PaletteAction::SwitchStage(stage) => {
                self.home = false;
                self.stage = stage;
            }
            PaletteAction::OpenLibraryHub => {
                let port = self.compatibility.port();
                self.library_hub
                    .open_tab(library_hub::LibraryTab::Works, ctx, port);
            }
            PaletteAction::OpenExportModal => {
                self.export_open = true;
            }
            PaletteAction::OpenSettings(tab) => {
                self.compliance_open = true;
                self.settings_tab = tab;
            }
            PaletteAction::ChoosePath(path_act) => {
                if !busy {
                    self.home = false;
                    self.choose_path(ctx, path_act);
                }
            }
            PaletteAction::StartAutoSegment => {
                if !busy && self.image.is_some() {
                    self.home = false;
                    self.stage = Stage::Create;
                    self.start_segmentation(ctx);
                } else {
                    self.status = "请先打开一张立绘图片后再运行自动分层".into();
                }
            }
            PaletteAction::Undo => {
                if !busy {
                    self.perform_undo();
                }
            }
            PaletteAction::Redo => {
                if !busy {
                    self.perform_redo();
                }
            }
            PaletteAction::FitZoom => {
                self.zoom = 1.0;
                self.rig.reset_zoom();
                self.status = "视口缩放已重置为 100%".into();
            }
            PaletteAction::ToggleLeftPanel => {
                self.settings.show_left_panel = !self.settings.show_left_panel;
                self.persist_settings();
            }
            PaletteAction::ToggleRightPanel => {
                self.settings.show_right_panel = !self.settings.show_right_panel;
                self.persist_settings();
            }
            PaletteAction::ToggleFocusMode => {
                self.toggle_focus_mode();
            }
            PaletteAction::ToggleTimelineDrawer => {
                self.show_timeline_drawer = !self.show_timeline_drawer;
            }
            PaletteAction::ToggleLogDrawer => {
                self.settings.show_log_drawer = !self.settings.show_log_drawer;
                self.persist_settings();
            }
            PaletteAction::ToggleExpertMode => {
                self.settings.expert_mode = !self.settings.expert_mode;
                self.status = if self.settings.expert_mode {
                    "已切换为「专家模式」：高级滤波、AI 引擎与预算参数默认展开".into()
                } else {
                    "已切换为「基础模式」：高级参数默认折叠以保持界面清爽".into()
                };
                self.persist_settings();
            }
            PaletteAction::ToggleTheme => {
                self.settings.theme.toggle();
                theme::install_theme_mode(ctx, self.settings.theme);
                self.persist_settings();
            }
            PaletteAction::ToggleLanguage => {
                self.settings.lang.toggle();
                self.persist_settings();
            }
            PaletteAction::MotionLoadDemo => {
                self.home = false;
                self.stage = Stage::Motion;
                self.motion.load_demo_motion();
                self.motion.toggle_play();
            }
            PaletteAction::MotionTogglePlay => {
                self.home = false;
                self.stage = Stage::Motion;
                self.motion.toggle_play();
            }
            PaletteAction::RigResetPose => {
                self.rig.reset_live_pose(&mut self.live_preview);
                self.status = "2.5D 角色姿态与物理链已回正".into();
            }
            PaletteAction::RigToggleAutoShowcase => {
                self.home = false;
                self.stage = Stage::Rig;
                self.live_preview.auto_showcase = !self.live_preview.auto_showcase;
                self.status = if self.live_preview.auto_showcase {
                    "已开启 9 方向自动巡演".into()
                } else {
                    "已暂停 9 方向自动巡演".into()
                };
            }
        }
    }

    fn handle_file_drops(&mut self, ctx: &egui::Context, busy: bool) {
        if !self.home && self.stage.normalized()==Stage::Create && self.show_generator
            && self.settings.show_right_panel && self.generation.handle_drop(ctx){return;}
        let (hovered_count, dropped_paths): (usize, Vec<PathBuf>) = ctx.input(|i| {
            let hovered = i.raw.hovered_files.len();
            let dropped = i
                .raw
                .dropped_files
                .iter()
                .filter_map(|f| f.path.clone())
                .collect();
            (hovered, dropped)
        });

        if hovered_count > 0 {
            let screen = ctx.content_rect();
            let painter = ctx.layer_painter(egui::LayerId::new(
                egui::Order::Foreground,
                egui::Id::new("drop-overlay"),
            ));
            painter.rect_filled(screen, 0.0, egui::Color32::from_rgba_unmultiplied(15, 14, 34, 180));
            let box_rect = egui::Rect::from_center_size(screen.center(), egui::vec2(440.0, 140.0));
            painter.rect(
                box_rect,
                egui::CornerRadius::same(16),
                theme::bg_elevated(),
                egui::Stroke::new(2.0_f32, theme::accent_coral()),
                egui::StrokeKind::Inside,
            );
            painter.text(
                box_rect.center() - egui::vec2(0.0, 14.0),
                egui::Align2::CENTER_CENTER,
                format!("松开即可导入 {hovered_count} 个本地文件"),
                egui::FontId::proportional(18.0),
                theme::text_primary(),
            );
            painter.text(
                box_rect.center() + egui::vec2(0.0, 18.0),
                egui::Align2::CENTER_CENTER,
                "支持立绘 PNG/JPG/WebP · 分层 PSD · 动作 .motion3.json · 项目快照 · 模型包 ZIP",
                egui::FontId::proportional(11.5),
                theme::text_secondary(),
            );
        }

        if busy || dropped_paths.is_empty() {
            return;
        }
        for path in dropped_paths {
            let lower = path.to_string_lossy().to_ascii_lowercase();
            let ext = path
                .extension()
                .and_then(|e| e.to_str())
                .map(|s| s.to_ascii_lowercase())
                .unwrap_or_default();
            if ext == "psd" {
                self.home = false;
                self.apply_path(ctx, PathAction::ImportPsd, path);
            } else if matches!(ext.as_str(), "png" | "jpg" | "jpeg" | "webp") {
                if !self.home && self.stage.normalized() == Stage::Production {
                    self.apply_path(ctx, PathAction::BatchAddImage, path);
                } else {
                    self.home = false;
                    self.apply_path(ctx, PathAction::Image, path);
                }
            } else if lower.ends_with(".motion3.json") {
                self.apply_path(ctx, PathAction::MotionFile, path);
            } else if lower.ends_with(".model3.json") || ext == "zip" || ext == "iki" {
                self.apply_path(ctx, PathAction::ImportModelPack, path);
            } else if lower.ends_with("project.json") {
                self.home = false;
                self.apply_path(ctx, PathAction::OpenProject, path);
            } else if lower.ends_with("layers.json") {
                self.home = false;
                self.apply_path(ctx, PathAction::Reopen, path);
            } else if matches!(ext.as_str(), "mp4" | "mov" | "webm" | "mkv") {
                if !self.home && self.stage.normalized() == Stage::FaceCapture {
                    self.apply_path(ctx, PathAction::FaceVideo, path);
                } else {
                    self.apply_path(ctx, PathAction::MotionVideo, path);
                }
            } else {
                self.error = Some(format!(
                    "不支持拖放导入此文件格式：{}（支持 PNG/JPG/WebP/PSD/.motion3.json/.model3.json/ZIP/MP4）",
                    path.display()
                ));
            }
        }
    }

    fn handle_shortcuts(&mut self, ctx: &egui::Context, busy: bool) {
        if self.path_dialog.is_some() {
            return;
        }
        // Ctrl+K works everywhere (even when editing text or on Home)
        let toggle_palette = ctx.input(|i| {
            let cmd = i.modifiers.command || i.modifiers.ctrl;
            cmd && i.key_pressed(egui::Key::K)
        });
        if toggle_palette {
            self.command_palette.toggle();
            return;
        }
        if self.command_palette.open {
            return;
        }

        // Only yield bare keys (Space / I) and text-local Undo/Redo when a TextEdit actually has focus.
        // Clicking buttons, checkboxes, sliders, or menus sets egui wants_keyboard_input()=true
        // even though no text input is active, which previously swallowed global shortcuts!
        let editing_text = ctx
            .memory(|m| m.focused())
            .is_some_and(|id| egui::text_edit::TextEditState::load(ctx, id).is_some());

        let (
            stage_key,
            open_img,
            open_export,
            open_settings,
            undo,
            redo,
            save,
            fit,
            toggle_left,
            toggle_right,
            toggle_focus,
            space,
            insert_kf,
        ) = ctx.input(|input| {
            let cmd = input.modifiers.command || input.modifiers.ctrl;
            let shift = input.modifiers.shift;
            let stage_key = if cmd {
                [
                    (egui::Key::Num1, Stage::Create),
                    (egui::Key::Num2, Stage::Rig),
                    (egui::Key::Num3, Stage::Motion),
                    (egui::Key::Num4, Stage::FaceCapture),
                    (egui::Key::Num5, Stage::Pet),
                    (egui::Key::Num6, Stage::Preview),
                ]
                .into_iter()
                .find_map(|(key, stage)| input.key_pressed(key).then_some(stage))
            } else {
                None
            };
            (
                stage_key,
                cmd && input.key_pressed(egui::Key::O),
                cmd && input.key_pressed(egui::Key::E),
                cmd && input.key_pressed(egui::Key::Comma),
                !editing_text && cmd && !shift && input.key_pressed(egui::Key::Z),
                !editing_text
                    && cmd
                    && ((shift && input.key_pressed(egui::Key::Z)) || input.key_pressed(egui::Key::Y)),
                cmd && input.key_pressed(egui::Key::S),
                cmd && input.key_pressed(egui::Key::Num0),
                cmd && input.key_pressed(egui::Key::OpenBracket),
                cmd && input.key_pressed(egui::Key::CloseBracket),
                cmd && input.key_pressed(egui::Key::Backslash),
                !editing_text && !cmd && input.key_pressed(egui::Key::Space),
                !editing_text && !cmd && input.key_pressed(egui::Key::I),
            )
        });

        if let Some(stage) = stage_key.filter(|s| !self.home || matches!(s,Stage::Create|Stage::Pet|Stage::Preview)) {
            self.home = false;
            self.stage = stage;
        }
        if open_img && !busy && !self.home {
            self.stage = Stage::Create;
            self.choose_path(ctx, PathAction::Image);
        }
        if open_settings {
            self.compliance_open = !self.compliance_open;
        }
        if self.home {
            return;
        }
        if open_export && !busy {
            self.export_open = !self.export_open;
        }
        if toggle_left {
            self.settings.show_left_panel = !self.settings.show_left_panel;
            self.persist_settings();
        }
        if toggle_right {
            self.settings.show_right_panel = !self.settings.show_right_panel;
            self.persist_settings();
        }
        if toggle_focus {
            self.toggle_focus_mode();
        }
        if !busy {
            if undo {
                self.perform_undo();
            } else if redo {
                self.perform_redo();
            }
        }
        if !busy && save && (self.image.is_some() || self.segmentation.is_some()) {
            self.choose_path(ctx, PathAction::SaveProject);
        }
        if fit {
            self.zoom = 1.0;
            self.rig.reset_zoom();
        }
        if self.stage.normalized() == Stage::Motion {
            if space {
                self.motion.toggle_play();
            } else if insert_kf {
                self.motion.insert_keyframe_at_playhead();
            }
        }
    }

    pub(crate) fn split_selected(&mut self,area:Option<[f32;4]>){
        let (Some(doc),Some(index))=(&self.segmentation,self.selected_layer) else{return;};
        if self.job.is_some()||self.pipeline.is_building()||self.paint.is_some()||self.retouch.is_some(){
            self.status="请先完成当前操作再拆分".into();return;
        }
        let pixels=doc.image.width() as usize*doc.image.height() as usize;
        // Cap each operation by its own memory budget, never truncate the existing stack.
        let room=(128*1024*1024 / pixels.max(1) /4).min(12);
        let parts=match doc.split_parts(index,area,room){
            Ok(parts)=>parts,Err(e)=>{self.status=e.into();return;}
        };
        let added=parts.len()-1;
        self.edit_stack(move |layers|{layers.splice(index..=index,parts);});
        self.selected_layer=Some(index+1);
        self.layer_filter=LayerFilter::All;
        self.layer_search.clear();
        self.solo_snapshot=None;
        self.layer_evidence=None;
        self.split_mode=false;
        self.set_layer_view_mode(LayerViewMode::Composite);
        self.status=format!("新增 {added} 个图层，已保留原图，可继续拆分或撤销");
    }

    pub(crate) fn edit_stack(&mut self, edit: impl FnOnce(&mut Vec<inference::Layer>)) {
        if self.job.is_some() || self.retouch.is_some() || self.paint.is_some() {
            return;
        }
        let Some(document) = self.segmentation.as_mut().map(Arc::make_mut) else {
            self.status = "图层正在被后台任务读取，请稍候再编辑".into();
            return;
        };
        if self.undo.len() == 32 {
            self.undo.remove(0);
        }
        self.undo.push(document.layers.clone());
        self.redo.clear();
        edit(&mut document.layers);
        if let Some(previous) = self.undo.last() {
            self.live_preview.follow_rename(previous, &document.layers);
            if previous.len()!=document.layers.len()||previous.iter().zip(&document.layers).any(|(a,b)|a.name!=b.name){self.atelier.selected.clear();}
        }
        self.has_unsaved_edits = true;
        self.pipeline.bump_layer_revision();
        self.invalidate_preview();
    }

    pub(crate) fn restore_stack(&mut self, undo: bool) {
        if self.job.is_some() || self.retouch.is_some() || self.paint.is_some() {
            return;
        }
        let Some(document) = self.segmentation.as_mut().map(Arc::make_mut) else {
            return;
        };
        let (source, destination) = if undo {
            (&mut self.undo, &mut self.redo)
        } else {
            (&mut self.redo, &mut self.undo)
        };
        if let Some(layers) = source.pop() {
            self.live_preview.follow_rename(&document.layers, &layers);self.atelier.selected.clear();
            destination.push(std::mem::replace(&mut document.layers, layers));
            self.selected_layer = self
                .selected_layer
                .filter(|&i| i < document.layers.len())
                .or_else(|| (!document.layers.is_empty()).then_some(document.layers.len() - 1));
            self.pipeline.bump_layer_revision();
            self.has_unsaved_edits=true;
            self.invalidate_preview();
        }
    }

    pub(crate) fn invalidate_preview(&mut self) {
        self.composite_preview = None;
        self.layer_preview = None;
        self.layer_thumbs.clear();
        self.live_preview.invalidate();
        self.show_source = false;
    }

    pub(crate) fn set_layer_view_mode(&mut self, mode: LayerViewMode) {
        if self.layer_view_mode != mode {
            self.layer_view_mode = mode;
            self.show_source = matches!(mode, LayerViewMode::Source);
            self.atelier.pan=egui::Vec2::ZERO;self.zoom=1.;self.atelier.play_layers=None;
            self.composite_preview = None;
            self.layer_preview = None;
        }
    }

    pub(crate) fn invalidate_composite_only(&mut self) {
        self.composite_preview = None;
        self.layer_preview = None;
    }

    pub(crate) fn layer_thumb_id(&mut self, ctx: &egui::Context, index: usize) -> Option<egui::TextureId> {
        let doc = self.segmentation.as_ref()?;
        if index >= doc.layers.len() {
            return None;
        }
        let handle = self.layer_thumbs.entry(index).or_insert_with(|| {
            let thumb = doc.layer_thumbnail(index, 36);
            load_texture(ctx, &format!("layer-thumb-{index}"), &thumb)
        });
        Some(handle.id())
    }

    pub(crate) fn select_layer(&mut self, ctx: &egui::Context, index: Option<usize>) {
        let _ = ctx;
        self.selected_layer = index;
        self.split_mode=false;self.split_drag=None;self.split_request=None;
        self.layer_preview = None;
        if matches!(self.layer_view_mode, LayerViewMode::PeelShift | LayerViewMode::SelectedOnly) {
            self.composite_preview = None;
        }
        if index.is_none() && self.layer_view_mode == LayerViewMode::SelectedOnly {
            self.layer_view_mode = LayerViewMode::Composite;
        }
        self.show_source = matches!(self.layer_view_mode, LayerViewMode::Source);
    }

    pub(crate) fn preview(&mut self, ctx: &egui::Context) -> Option<&egui::TextureHandle> {
        if self.show_source
            || self.layer_view_mode == LayerViewMode::Source
            || self.segmentation.is_none()
        {
            return self.original_preview.as_ref();
        }
        let document = self.segmentation.as_ref()?;
        let edge=self.settings.atelier.pace.edge();
        let mode = self.layer_view_mode;
        let sel = self.selected_layer;
        let peel = self.peel_px;
        if mode == LayerViewMode::SelectedOnly
            && let Some(index) = sel
            && index < document.layers.len()
        {
            return Some(self.layer_preview.get_or_insert_with(|| {
                let image = document.layer_image(index);
                self.atelier.solo_box=atelier::alpha_box(&image);
                let preview = image::DynamicImage::ImageRgba8(image)
                    .thumbnail(edge,edge)
                    .into_rgba8();
                load_texture(ctx, "layer-preview", &preview)
            }));
        }
        Some(self.composite_preview.get_or_insert_with(|| {
            let image = match mode {
                LayerViewMode::PeelShift => {
                    let target = sel.or_else(|| {
                        document
                            .layers
                            .iter()
                            .position(|l| l.name.to_ascii_lowercase().contains("hair_front"))
                            .or_else(|| document.layers.len().checked_sub(1))
                    });
                    document.composite_with_peel(target, peel, false)
                }
                LayerViewMode::Explode25D => document.composite_with_peel(sel, peel, true),
                _ => document.composite(),
            };
            self.atelier.composite_box=atelier::alpha_box(&image);
            let preview = image::DynamicImage::ImageRgba8(image)
                .thumbnail(edge,edge)
                .into_rgba8();
            load_texture(ctx, "layer-composite", &preview)
        }))
    }

    pub(crate) fn persist_settings(&mut self) {
        if let Err(err) = workspace_store::save_settings(&self.settings) {
            self.event_log.push(
                compliance::LogLevel::Error,
                "SETTINGS",
                format!("保存配置失败：{err}"),
            );
            self.error = Some(format!("配置保存失败：{err}"));
        }
    }

    pub(crate) fn export_layer_ir_and_manifest(&mut self) {
        let Some(seg) = self.segmentation.as_deref() else {
            self.error = Some("请先打开或生成图层后再导出 LayerIR".into());
            return;
        };
        let ir = layer_ir::build_layer_ir(seg);
        if let Err(errors) = layer_ir::validate_layer_ir(&ir) {
            let msg = format!("LayerIR 校验未通过：{}", errors.join("；"));
            self.event_log
                .push(compliance::LogLevel::Error, "LAYER_IR", msg.clone());
            self.error = Some(msg);
            return;
        }
        let manifest = layer_ir::build_rig_manifest(&ir);
        let Some(root) = workspace_store::WorkspaceLayout::default_root() else {
            self.error = Some("无法确定本地工作区目录".into());
            return;
        };
        let result = (|| -> Result<PathBuf, String> {
            let ws = workspace_store::WorkspaceLayout::open(root).map_err(|e| e.to_string())?;
            let dir = ws.project_dir("active")?;
            workspace_store::write_json_atomic(&dir.join("layer_ir.json"), &ir)
                .map_err(|e| e.to_string())?;
            workspace_store::write_json_atomic(&dir.join("rig_manifest.json"), &manifest)
                .map_err(|e| e.to_string())?;
            Ok(dir)
        })();
        match result {
            Ok(dir) => {
                let hidden = ir.layers.iter().filter(|l| l.is_hidden_part).count();
                let mapped = ir.layers.iter().filter(|l| l.slot_id.is_some()).count();
                let msg = format!(
                    "已导出图层和绑定清单（{} 层 · 已匹配 {} · 隐藏件待确认 {}）→ {}",
                    ir.layers.len(),
                    mapped,
                    hidden,
                    dir.display()
                );
                self.status = msg.clone();
                self.event_log
                    .push(compliance::LogLevel::Info, "LAYER_IR", msg);
            }
            Err(err) => {
                self.event_log
                    .push(compliance::LogLevel::Error, "LAYER_IR", err.clone());
                self.error = Some(format!("导出 LayerIR 失败：{err}"));
            }
        }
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
    fn clear_color(&self, _visuals: &egui::Visuals) -> [f32; 4] {
        // Required so the secondary borderless floating desktop pet viewport clears
        // its GL framebuffer to alpha=0.0 on Windows DWM / macOS / Wayland compositors,
        // while the main opaque window fills 100% of its surface with egui panels.
        egui::Rgba::TRANSPARENT.to_array()
    }

    fn on_exit(&mut self, _gl: Option<&eframe::glow::Context>) { self.pipeline.request("cancel"); updates::install_pending(); }

    fn update(&mut self, ctx: &egui::Context, _frame: &mut eframe::Frame) {
        updates::tick(ctx);
        atelier::shortcuts(self,ctx);
        // Fill the main window canvas backdrop cleanly behind floating island gutters
        // while keeping clear_color() transparent for the secondary OS desktop pet viewport.
        ctx.layer_painter(egui::LayerId::background()).rect_filled(
            ctx.content_rect(),
            0.0,
            theme::bg_canvas(),
        );
        if let Some(startup) = &self.startup {
            match startup.try_recv() {
                Ok(result) => {
                    self.startup = None;
                    match result {
                        Ok(image) => self.mascot = Some(load_texture(ctx, "project-logo", &image)),
                        Err(error) => self.error = Some(format!("项目图标加载失败：{error}")),
                    }
                }
                Err(mpsc::TryRecvError::Disconnected) => {
                    self.startup = None;
                    self.error = Some("启动素材加载提前结束".into());
                }
                Err(mpsc::TryRecvError::Empty) => {}
            }
        }

        if let Some(error) = self.backend.poll() {
            self.compatibility.set_port(8080);
            if self.splash.is_blocking() {
                self.splash.set_error(error.clone());
            }
            self.error = Some(error);
        }
        if self.backend.managed() {
            let managed_port = self.backend.port();
            if self.compatibility.port() != managed_port {
                self.compatibility.set_port(managed_port);
            }
        }

        if self.splash.is_blocking() {
            let action = self.splash.show(
                ctx,
                self.settings.lang,
                self.mascot.is_some() || self.startup.is_none(),
                self.backend.is_pending(),
                self.backend.managed(),
            );
            match action {
                splash::SplashAction::RetryCore => {
                    self.error = None;
                    self.backend = runtime::Runtime::start();
                    self.splash.clear_error_and_retry();
                }
                splash::SplashAction::Dismiss => {
                    self.splash.dismiss();
                }
                splash::SplashAction::None => {}
            }
            return;
        }

        self.receive_result(ctx);
        self.draft_tick(ctx);
        if std::mem::take(&mut self.live_preview.binding_changed) {
            self.pipeline.bump_layer_revision();
            self.has_unsaved_edits = true;
        }
        if let Some(completed) = self.pipeline.poll() {
            if let Some(seg) = completed.reopened_layers {
                let preview = image::imageops::thumbnail(&seg.composite(), 800, 800);
                if self.original_preview.is_none(){self.original_preview = Some(load_texture(ctx, "pipeline-composite", &preview));}
                self.composite_preview=None;self.layer_preview=None;self.layer_thumbs.clear();
                self.has_unsaved_edits=true;
                if !self.settings.atelier.quiet&&!atelier::reduce_motion(ctx){self.atelier.play_layers=Some(ctx.input(|i|i.time));}
                let arc = Arc::new(seg);
                self.live_preview.sync_segmentation(ctx, &arc);
                self.segmentation = Some(arc);
                self.show_source = false;
            }
            let r = &completed.report;
            let ready = self.pipeline.delivery_ready();
            if !self.home&&self.stage.normalized()==Stage::Create&&!completed.jump_to_deploy{
                self.show_generator=false;
                self.atelier.summary=true;
            }
            let review_needed=r.motion_review.as_ref().is_some_and(|m|!m.passed());
            if review_needed {self.atelier.summary=true;}
            if ready {
                self.tools.model = r.model3_json.clone();
                self.pet_center
                    .register_compiled_model(&r.character_name, &r.model3_json);
            }
            let msg = format!("{} · {} · {:.1}s", r.character_name, self.pipeline.progress_label, r.elapsed_seconds);
            self.status = msg.clone();
            self.error = (!ready&&!review_needed).then(||format!("{msg}。请在绑定面板检查报告，未自动部署。"));
            self.event_log.push(if ready {compliance::LogLevel::Info} else {compliance::LogLevel::Error}, "PIPELINE", msg);
            if completed.jump_to_deploy && ready {
                self.home = false;
                self.stage = Stage::Pet;
            }
        }
        if let Some(err) = self.pipeline.last_error.take() {
            self.event_log
                .push(compliance::LogLevel::Error, "PIPELINE", err.clone());
            self.error = Some(err);
        }
        let port = self.compatibility.port();
        self.env_probe.poll(ctx, port);
        if self.job.is_none()
            && let Some(project) = self.project_library.update(ctx, port)
        {
            self.open_legacy_project(ctx, project);
        }
        self.compatibility.update(ctx, &self.settings.consent);
        self.library_hub.poll(ctx, port);
        self.settings_center.poll(ctx, port);
        if let Some(chat_emotion) = self.companion_chat.poll(ctx, port) {
            self.pet_center.chat_emotion(&self.companion_chat.emotion);
            self.live_preview.set_expression(chat_emotion);
        }
        self.rig.poll(ctx);
        self.diagnostics.poll();
        self.motion.advance(f64::from(ctx.input(|i|i.stable_dt)));
        if self.motion.is_playing(){atelier::repaint(ctx);}
        self.pet_center.link_capture = self.link_face_to_pet && self.face_capture.tracking_active;
        if self.home || self.stage.normalized()!=Stage::Pet{
            self.pet_center.advance_voice(ctx,&mut self.live_preview,&mut self.event_log);
        }
        let motion_active = self.motion.is_playing()
            || self.stage.normalized() == Stage::Motion
            || (self.show_timeline_drawer && self.motion.has_document());
        let motion_frame = self.motion.parameter_frame();
        if motion_active {
            self.live_preview.set_timeline_frame(motion_frame.clone());
        } else {
            self.live_preview.set_timeline_frame(Vec::new());
        }
        self.tools.publish_motion(motion_frame);
        if !self.face_capture.tracking_active
            || (self.stage.normalized() != Stage::FaceCapture
                && !(self.stage.normalized() == Stage::Pet && self.link_face_to_pet))
        {
            self.live_preview.set_face_capture_frame(None);
        }
        self.generation.task_center(ctx, port);
        self.inspection.show(ctx);
        motion_review::show(self,ctx);
        self.tools.poll(ctx);
        #[cfg(windows)]
        if let Some(tray) = &mut self.tray {
            tray.update(ctx, &mut self.tools);
        }

        // Persist main window geometry cleanly when resized/moved
        let vp = ctx.input(|i| i.viewport().clone());
        if let Some(inner) = vp.inner_rect
            && !vp.minimized.unwrap_or(false)
            && !vp.fullscreen.unwrap_or(false)
        {
            let cur = window_state::SavedWindowState {
                width: inner.width().round(),
                height: inner.height().round(),
                x: vp.outer_rect.map(|r| r.min.x.round()),
                y: vp.outer_rect.map(|r| r.min.y.round()),
                maximized: vp.maximized.unwrap_or(false),
            };
            if cur.is_valid() && self.last_window_state.as_ref() != Some(&cur) {
                window_state::save_window_state(&cur);
                self.last_window_state = Some(cur);
            }
        }

        let busy = self.job.is_some() || self.pipeline.is_building();
        if vp.minimized.unwrap_or(false)&&!self.floating_pet.open&&!self.face_capture.tracking_active&&!ctx.input(|i|i.viewport().close_requested()){
            ctx.request_repaint_after(std::time::Duration::from_millis(if busy{220}else{800}));return;
        }
        if busy {
            ctx.request_repaint_after(std::time::Duration::from_millis(250));
        }

        self.handle_shortcuts(ctx, busy || self.atelier.review.is_some() || self.inspection.active() || self.retouch.is_some() || self.paint.is_some());
        ui_workspace::draw_top_bar(self, ctx, busy);
        if self.home || self.stage.normalized() != Stage::FaceCapture {
            if self.face_capture.tracking_active {
                self.face_capture.update_capture(ctx, &mut self.live_preview,
                    self.settings.consent.camera_local_consent, false);
            }
            if !self.face_capture.tracking_active || !self.link_face_to_pet || (!self.floating_pet.open && self.stage.normalized()!=Stage::Pet) {
                self.live_preview.set_face_capture_frame(None);
            }
        }
        atelier::activity(self,ctx);
        ui_workspace::draw_error_banner(self, ctx);
        ui_workspace::draw_status_bar(self, ctx, busy);
        compliance::draw_log_drawer(
            ctx,
            &mut self.event_log,
            self.settings.lang,
            &mut self.settings.show_log_drawer,
        );
        if !self.home
            && self.show_timeline_drawer
            && self.stage.normalized() != Stage::Motion
        {
            self.motion
                .draw_timeline_drawer(ctx, self.settings.lang, &mut self.show_timeline_drawer);
        }

        let mut settings_dirty = false;
        let mut jump_stage: Option<Stage> = None;
        let mut trigger_action: Option<PathAction> = None;
        let mut compile_now = false;
        let mut compile_and_deploy = false;
        if self.home {
            ui_home::draw(self, ctx, busy);
        } else {
            match self.stage.normalized() {
                Stage::Create | Stage::Layers | Stage::Debug => {
                    ui_workspace::draw_create_layers_stage(self, ctx, busy);
                }
                Stage::Preview => ui_home::preview(self,ctx),
                Stage::Rig => self.rig.draw_embedded(
                    ctx,
                    port,
                    &mut self.tools,
                    self.settings.consent.allow_experimental_moc3,
                    &mut self.show_timeline_drawer,
                    self.settings.show_left_panel,
                    self.settings.show_right_panel,
                    self.settings.expert_mode,
                    &mut jump_stage,
                    self.segmentation.as_ref(),
                    &mut self.live_preview,
                    &mut self.pipeline,
                    &mut compile_now,
                    &mut compile_and_deploy,
                ),
                Stage::Motion => self.motion.draw_embedded(
                    ctx,
                    &mut self.tools,
                    self.settings.show_left_panel,
                    self.settings.show_right_panel,
                    self.settings.expert_mode,
                    self.face_capture.tracking_active,
                    &mut jump_stage,
                    &mut trigger_action,
                    self.segmentation.as_ref(),
                    &mut self.live_preview,
                ),
                Stage::FaceCapture => {
                    if let Some(baked) = self.face_capture.draw_embedded(
                        ctx,
                        port,
                        self.settings.lang,
                        &mut self.settings.consent,
                        &mut settings_dirty,
                        &mut self.event_log,
                        self.settings.show_left_panel,
                        self.settings.show_right_panel,
                        self.settings.expert_mode,
                        &mut self.link_face_to_pet,
                        &self.tools.model,
                        &mut self.pet_center,&self.tools,
                        &mut jump_stage,
                        &mut trigger_action,
                        self.segmentation.as_ref(),
                        &mut self.live_preview,
                    ) {
                        self.motion.load_document(
                            baked,
                            "已从面捕录制烘焙 .motion3.json 曲线（可直接播放、微调与另存）",
                        );
                        jump_stage = Some(Stage::Motion);
                    } else if std::mem::take(&mut self.face_capture.send_video_to_motion) {
                        self.motion.set_video_path(std::path::Path::new(self.face_capture.video_path.trim()));
                        jump_stage = Some(Stage::Motion);
                    }
                }
                Stage::Pet => {
                    let lang = self.settings.lang;
                    let show_left = self.settings.show_left_panel;
                    let show_right = self.settings.show_right_panel;
                    let mut consent_copy = self.settings.consent.clone();
                    self.pet_center.draw_embedded(
                        ctx,
                        port,
                        lang,
                        &mut self.settings,
                        &mut settings_dirty,
                        &mut consent_copy,
                        &mut self.tools,
                        &mut self.event_log,
                        show_left,
                        show_right,
                        self.link_face_to_pet,
                        &mut jump_stage,
                        &mut trigger_action,
                        self.segmentation.as_ref(),
                        &mut self.live_preview,
                        &mut self.companion_chat,
                        &mut self.pipeline,
                        &mut self.floating_pet,
                    );
                    self.settings.consent = consent_copy;
                }
                Stage::Production => {
                    if let Some(request) = self.production.draw_embedded(
                        ctx,
                        port,
                        busy,
                        self.settings.show_left_panel,
                        self.settings.expert_mode,
                        self.image.as_deref(),
                        &mut trigger_action,
                    ) {
                        match request {
                            production::Request::OpenWorkbench { job_id, work } => {
                                self.start_production_open(ctx, port, job_id, work);
                            }
                            production::Request::SwitchStage(stage) => {
                                self.home = false;
                                self.stage = stage;
                            }
                        }
                    }
                }
            }
        }

        if compile_now {
            self.start_compile_current_layers(ctx, false);
        } else if compile_and_deploy {
            self.start_compile_current_layers(ctx, true);
        }

        if !busy && ctx.input(|i| i.modifiers.command && i.key_pressed(egui::Key::N)) {
            self.characters
                .open_new_dialog(character_store::CreationSource::Prompt);
        }
        ui_home::library(self, ctx, busy);
        ui_home::new_character_dialog(self, ctx, busy);
        if let Some(lib_action) = self.library_hub.draw_modal(ctx, port, self.settings.lang) {
            match lib_action {
                library_hub::LibraryAction::OpenModelInRig(model_url) => {
                    self.home = false;
                    self.stage = Stage::Rig;
                    self.tools.model = model_url;
                    self.library_hub.open = false;
                }
                library_hub::LibraryAction::SelectCharacterForGen { id, name } => {
                    self.generation.set_character(id.clone(),name.clone());
                    self.companion_chat.character_id = id;
                    self.companion_chat.character_name = name.clone();
                    self.show_generator=true;self.settings.show_right_panel=true;self.home=false;self.stage=Stage::Create;
                    self.status = format!("已关联当前角色：{name}");
                    self.library_hub.open = false;
                }
                library_hub::LibraryAction::OpenImagePath(path_str) => {
                    self.home = false;
                    self.stage = Stage::Create;
                    self.apply_path(ctx, PathAction::Image, PathBuf::from(path_str));
                    self.library_hub.open = false;
                }
            }
        }

        if let Some(next) = jump_stage {
            self.stage = next;
        }
        if let Some(act) = trigger_action {
            self.choose_path(ctx, act);
        }

        ui_workspace::draw_settings_modal(self, ctx, port, &mut settings_dirty);
        ui_workspace::draw_export_modal(self, ctx, busy);
        if let Some(pal_act) = self.command_palette.show(ctx, self.settings.lang) {
            self.execute_palette_action(ctx, pal_act, busy);
        }
        if settings_dirty {
            self.persist_settings();
        }

        self.show_path_dialog(ctx);
        self.handle_file_drops(ctx, busy);

        self.floating_pet.show(ctx, &mut self.live_preview);
        if self.floating_pet.request_focus_studio {
            self.floating_pet.request_focus_studio = false;
            ctx.send_viewport_cmd(egui::ViewportCommand::Focus);
        }

        if self.splash.is_leaving() {
            let _ = self.splash.show(
                ctx,
                self.settings.lang,
                self.mascot.is_some() || self.startup.is_none(),
                self.backend.is_pending(),
                self.backend.managed(),
            );
        }
    }
}
