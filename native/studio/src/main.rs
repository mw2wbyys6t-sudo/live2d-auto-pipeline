#![cfg_attr(all(windows, not(debug_assertions)), windows_subsystem = "windows")]

mod api;
mod checks;
mod command_palette;
mod companion_chat;
mod compatibility;
mod compliance;
mod desktop_probe;
mod diagnostics;
mod face_capture;
mod gaze;
mod generation;
mod i18n;
mod inference;
mod layer_ir;
mod legacy_projects;
mod library_hub;
mod live_preview;
mod motion;
mod paint;
mod param_mixer;
mod performance_export;
mod model_pack;
mod pet_center;
mod physics_engine;
mod physics3;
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
    if let [command] = args.as_slice() && command == "--check-runtime" {
        return match runtime::check_bundled() {
            Ok(report) => { println!("{}", report); ExitCode::SUCCESS }
            Err(error) => { eprintln!("{error}"); ExitCode::FAILURE }
        };
    }
    if let [command, input, output] = args.as_slice() && command == "--render-project" {
        return report_path(performance_export::export_project(Path::new(input),Path::new(output)));
    }
    if let [command, input, output] = args.as_slice() && command == "--pack-project" {
        return report_path((|| {
            let path = model_pack::resolve_project(Path::new(input))?;
            let p = project::open(&path).map_err(|e| e.to_string())?;
            let layers = p.layers.ok_or("项目没有图层")?;
            model_pack::export(Path::new(output),p.source.as_deref(),Arc::new(layers),p.settings)
        })());
    }
    if let [command, layers, motion, output] = args.as_slice()
        && command == "--render-motion"
    {
        return report_path(performance_export::export(
            Path::new(layers), Path::new(motion), Path::new(output),
        ));
    }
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
    let opening_project = match filtered.as_slice() {
        [cmd, file] if cmd == "--open-project" => Some(PathBuf::from(file)),
        _ => None,
    };
    let (image, manifest, runtime) = match filtered.as_slice() {
        [] => (None, None, inference::default_runtime()),
        _ if opening_psd.is_some() => (None, None, inference::default_runtime()),
        _ if opening_project.is_some() => (None, None, inference::default_runtime()),
        [command, image, manifest, runtime] if command == "--open" => (
            Some(PathBuf::from(image)),
            Some(PathBuf::from(manifest)),
            PathBuf::from(runtime),
        ),
        _ => {
            eprintln!(
                "Usage: pygmalion-studio [--preview-splash | --preview-splash-error | --no-splash] [--open IMAGE MODEL_JSON ONNX_RUNTIME | --open-project PROJECT_OR_NATIVE_MODEL | --open-psd FILE | --segment IMAGE MODEL_JSON ONNX_RUNTIME OUTPUT_FOLDER | --psd LAYERS_JSON OUTPUT_FOLDER | --import-psd FILE OUTPUT_FOLDER | --audit-25d LAYERS_JSON OUTPUT_FOLDER | --render-motion LAYERS_JSON MOTION_JSON OUTPUT_FOLDER | --render-project PROJECT_OR_NATIVE_MODEL OUTPUT_FOLDER | --pack-project PROJECT_OR_NATIVE_MODEL OUTPUT_FOLDER]"
            );
            return ExitCode::FAILURE;
        }
    };

    let show_splash = preview_splash || (!no_splash && opening_psd.is_none() && opening_project.is_none() && image.is_none());

    let saved_win = window_state::load_window_state();
    let mut viewport = egui::ViewportBuilder::default()
        .with_inner_size([saved_win.width, saved_win.height])
        .with_min_inner_size([840.0, 560.0])
        .with_maximized(saved_win.maximized);
    if let (Some(x), Some(y)) = (saved_win.x, saved_win.y) {
        viewport = viewport.with_position([x, y]);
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
            if let Some(path) = opening_project {
                studio.home = false;
                match model_pack::resolve_project(&path) {
                    Ok(path) => studio.apply_path(&cc.egui_ctx,PathAction::OpenProject,path),
                    Err(error) => studio.error = Some(error),
                }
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
    Segmented(Result<(Segmentation, Option<serde_json::Value>), String>),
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
            Self::ImportModelPack => "导入模型包（.model3.json / .iki / .zip / .zip.001）",
            Self::OpenProject => "打开本地项目",
            Self::SaveProject => "将本地项目另存为快照",
            Self::Export => "选择 PNG 导出目录",
            Self::ExportPsd => "选择 PSD 导出目录",
            Self::ExportModelPack => "选择模型包交付导出目录",
            Self::MotionFile => "选择动作文件（.motion3.json）",
            Self::MotionVideo => "选择动作重定向参考视频（.mp4 / .mov / .webm）",
            Self::FaceVideo => "选择本地面捕视频文件（.mp4 / .webm / .mov / .mkv / .avi）",
            Self::BatchAddImage => "添加立绘至批量生产队列（PNG / JPEG / WebP）",
        }
    }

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

#[derive(Clone, Copy, Debug, PartialEq, Eq, serde::Deserialize, serde::Serialize)]
pub(crate) enum Stage {
    Create,
    Layers,
    Rig,
    Motion,
    FaceCapture,
    Pet,
    Production,
    Debug,
}

impl Stage {
    pub(crate) const ALL: [(Self, &'static str, &'static str); 6] = [
        (Self::Create, "创作与分层", "Create & Layers"),
        (Self::Rig, "绑定与网格", "Rig"),
        (Self::Motion, "动画与曲线", "Motion"),
        (Self::FaceCapture, "实时面捕", "Face Track"),
        (Self::Pet, "桌宠中心", "Pet Center"),
        (Self::Production, "批量生产", "Production"),
    ];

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

pub(crate) enum LayerEdit {
    Layers(Vec<inference::Layer>),
    Replace(Arc<Segmentation>, Option<serde_json::Value>),
}

pub(crate) struct Studio {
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
    painted_source: Option<tempfile::NamedTempFile>,
    pub(crate) stage: Stage,
    pub(crate) zoom: f32,
    pub(crate) checkerboard: bool,
    pub(crate) layer_search: String,
    pub(crate) layer_filter: LayerFilter,
    pub(crate) solo_snapshot: Option<(usize, Vec<bool>)>,
    pub(crate) has_unsaved_edits: bool,
    pub(crate) project_file: Option<PathBuf>,
    last_project_save: std::time::Instant,
    recovery_job: Option<mpsc::Receiver<Result<PathBuf, String>>>,
    pub(crate) recovery_file: Option<PathBuf>,
    last_recovery_check: std::time::Instant,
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
    pub(crate) segmentation_mode: &'static str,
    pub(crate) completion_mode: &'static str,
    pub(crate) runtime: PathBuf,
    pub(crate) segmentation: Option<Arc<Segmentation>>,
    pub(crate) original_preview: Option<egui::TextureHandle>,
    layer_preview: Option<egui::TextureHandle>,
    pub(crate) selected_layer: Option<usize>,
    composite_preview: Option<egui::TextureHandle>,
    pub(crate) show_source: bool,
    pub(crate) undo: Vec<LayerEdit>,
    pub(crate) redo: Vec<LayerEdit>,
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
            paint: None,
            project_library: legacy_projects::Library::default(),
            library_hub: library_hub::LibraryHub::default(),
            companion_chat: companion_chat::CompanionChat::default(),
            settings_center: settings_center::SettingsCenter::default(),
            splash: splash::SplashScreen::default(),
            command_palette: command_palette::CommandPalette::default(),
            last_window_state: None,
            generation: generation::Panel::default(),
            painted_source: None,
            stage: Stage::Create,
            zoom: 1.0,
            checkerboard: true,
            layer_search: String::new(),
            layer_filter: LayerFilter::All,
            solo_snapshot: None,
            has_unsaved_edits: false,
            project_file: None,
            last_project_save: std::time::Instant::now(),
            recovery_job: None,
            recovery_file: recent::settings_dir()
                .and_then(|root| project::latest_recovery(&root.join("recovery"))),
            last_recovery_check: std::time::Instant::now(),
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
            segmentation_mode: "auto",
            completion_mode: "auto",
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
            let result = image::load_from_memory(include_bytes!("../assets/mascot.png"))
                .map(|image| image.into_rgba8())
                .map_err(|error| error.to_string());
            let _ = send.send(result);
            ctx.request_repaint();
        });
    }

    fn reset_work(&mut self) {
        self.segmentation = None;
        self.layer_evidence = None;
        self.image_check = None;
        self.retouch = None;
        self.production_work = None;
        self.production_source = None;
        self.layer_search.clear();
        self.layer_filter = LayerFilter::All;
        self.solo_snapshot = None;
        self.has_unsaved_edits = false;
        self.project_file = None;
        self.layer_preview = None;
        self.selected_layer = None;
        self.composite_preview = None;
        self.show_source = true;
        self.undo.clear();
        self.redo.clear();
        self.live_preview.invalidate();
        self.live_preview = live_preview::LivePreview::default();
        self.motion = motion::Editor::default();
        self.rig = rig::Editor::default();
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

    pub(crate) fn start_paint(&mut self) {
        if let Some(path) = &self.image {
            match paint::Editor::new(path) {
                Ok(editor) => self.paint = Some(editor),
                Err(error) => self.error = Some(format!("无法进入手绘编辑：{error}")),
            }
        }
    }

    pub(crate) fn apply_paint(&mut self, ctx: &egui::Context) -> Result<(), Box<dyn std::error::Error>> {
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

    pub(crate) fn open_generated(&mut self, ctx: &egui::Context, product: generation::Product) {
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

    pub(crate) fn start_segmentation(&mut self, ctx: &egui::Context) {
        if self.job.is_some() {
            return;
        }
        let Some(image) = self.image.clone() else {
            return;
        };
        let manifest = self.manifest.clone();
        let runtime = self.runtime.clone();
        let use_onnx = manifest.is_some() && desktop_probe::EnvProbe::runtime_found(&runtime);
        let python = self.tools.python_executable().to_owned();
        let repo_root = self.tools.repo_root();
        let mode = self.segmentation_mode;
        let completion = self.completion_mode;
        self.error = None;
        self.status = if use_onnx {
            "正在本机运行 ONNX 分层…".into()
        } else {
            "正在本机运行 52 槽位自研分层…".into()
        };
        let (sender, receiver) = mpsc::channel();
        self.job = Some(receiver);
        let ctx = ctx.clone();
        std::thread::spawn(move || {
            let result = if let (true, Some(manifest)) = (use_onnx, manifest) {
                inference::segment(&image, &manifest, &runtime)
                    .map(|doc| (doc, None))
                    .map_err(|e| e.to_string())
            } else {
                inference::Segmentation::segment_52_python(&image, &python, &repo_root, mode, completion)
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
                    .add_filter("Live2D / Iki / ZIP 分卷首卷", &["json", "iki", "zip", "001", "moc3"])
                    .pick_file(),
                PathAction::Reopen => picker.add_filter("layers.json", &["json"]).pick_file(),
                PathAction::MotionFile => picker
                    .add_filter("Live2D Motion (.motion3.json)", &["json"])
                    .pick_file(),
                PathAction::MotionVideo | PathAction::FaceVideo => picker
                    .add_filter("Video (.mp4 / .mov / .webm / .mkv / .avi)", &["mp4", "mov", "webm", "mkv", "avi"])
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
                self.status = format!("已选择模型：{}", path.display());
                self.manifest = Some(path);
            }
            PathAction::Runtime => {
                self.status = format!("已选择运行时库：{}", path.display());
                self.runtime = path;
            }
            PathAction::ImportModelPack => {
                if !path.is_file() {
                    self.error = Some(format!("请选择有效的模型文件：{}", path.display()));
                    return;
                }
                if legacy_projects::is_model_zip(&path) {
                    self.start_model_zip_import(ctx, path);
                    return;
                }
                let name = path.file_name().unwrap_or_default().to_string_lossy().to_ascii_lowercase();
                if name == "native_model.json" {
                    self.apply_path(ctx, PathAction::OpenProject, path);
                    return;
                }
                if ![".model3.json", ".model.json", ".iki", ".moc3"].iter().any(|suffix| name.ends_with(suffix))
                    && name != "model.json"
                {
                    self.error = Some("无法识别模型格式，请选 .model3.json、.iki、.moc3、.zip 或 .zip.001 分卷".into());
                    return;
                }
                let display = path.to_string_lossy().into_owned();
                self.tools.model = display.clone();
                if display.starts_with("/output/") {
                    self.rig.source = display.clone();
                }
                self.home = false;
                self.stage = Stage::Rig;
                let msg = format!("已设置外部模型路径，运行时加载后可确认兼容性：{}", path.display());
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
                let path = match model_pack::resolve_project(&path) {
                    Ok(path) => path,
                    Err(error) => { self.error = Some(error); return; }
                };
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
                let settings = project::Settings {
                    stage: self.stage,
                    selected_layer: self.selected_layer,
                    show_source: self.show_source,
                    zoom: self.zoom,
                    checkerboard: self.checkerboard,
                    model_manifest: self.manifest.clone(),
                    segmentation_mode: self.segmentation_mode.into(),
                    completion_mode: self.completion_mode.into(),
                    fit_video_pose: self.motion.fit_video_pose,
                    rig_params: Some(self.live_preview.params.clone()),
                    expression: self.live_preview.mixer.expression,
                    physics_config: self.live_preview.physics.config.clone(),
                    warp_keyforms: self.live_preview.warp_lattice.keyform_deltas,
                    rig_document: self.rig.document_snapshot(),
                    native_mesh_document: self.live_preview.has_layers().then(|| self.live_preview.native_mesh_document()),
                    motion_document: self.motion.document_snapshot(),
                    motion_playhead: self.motion.playhead(),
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

    pub(crate) fn save_current_project(&mut self, ctx: &egui::Context) {
        if self.job.is_some() {
            return;
        }
        let Some(file) = self.project_file.clone() else {
            self.choose_path(ctx, PathAction::SaveProject);
            return;
        };
        let settings = self.project_settings();
        let source = self.image.clone();
        let layers = self.segmentation.clone();
        let (sender, receiver) = mpsc::channel();
        self.job = Some(receiver);
        self.status = "正在写入项目修订…".into();
        self.error = None;
        let ctx = ctx.clone();
        std::thread::spawn(move || {
            let result = project::save_revision(&file, source.as_deref(), layers, settings)
                .map_err(|error| error.to_string());
            let _ = sender.send(JobResult::ProjectSaved(result));
            ctx.request_repaint();
        });
    }

    fn project_settings(&self) -> project::Settings {
        project::Settings {
            stage: self.stage,
            selected_layer: self.selected_layer,
            show_source: self.show_source,
            zoom: self.zoom,
            checkerboard: self.checkerboard,
            model_manifest: self.manifest.clone(),
            segmentation_mode: self.segmentation_mode.into(),
            completion_mode: self.completion_mode.into(),
            fit_video_pose: self.motion.fit_video_pose,
            rig_params: Some(self.live_preview.params.clone()),
            expression: self.live_preview.mixer.expression,
            physics_config: self.live_preview.physics.config.clone(),
            warp_keyforms: self.live_preview.warp_lattice.keyform_deltas,
            rig_document: self.rig.document_snapshot(),
            native_mesh_document: self.live_preview.has_layers().then(|| self.live_preview.native_mesh_document()),
            motion_document: self.motion.document_snapshot(),
            motion_playhead: self.motion.playhead(),
        }
    }

    fn poll_recovery(&mut self, ctx: &egui::Context) {
        if let Some(job) = &self.recovery_job {
            match job.try_recv() {
                Ok(result) => {
                    self.recovery_job = None;
                    match result {
                        Ok(path) => {
                            self.recovery_file = Some(path);
                            self.event_log.push(compliance::LogLevel::Info, "RECOVERY", "已写入独立自动恢复副本");
                        }
                        Err(error) => self.event_log.push(
                            compliance::LogLevel::Error, "RECOVERY", format!("自动恢复保存失败：{error}"),
                        ),
                    }
                }
                Err(mpsc::TryRecvError::Disconnected) => {
                    self.recovery_job = None;
                    self.event_log.push(compliance::LogLevel::Error, "RECOVERY", "自动恢复线程提前退出");
                }
                Err(mpsc::TryRecvError::Empty) => {}
            }
        }
        if self.last_recovery_check.elapsed().as_secs() < 120
            || self.recovery_job.is_some() || self.job.is_some() || self.home
            || (self.image.is_none() && self.segmentation.is_none())
        {
            return;
        }
        self.last_recovery_check = std::time::Instant::now();
        // Autosave is a separate copy. It cannot overwrite the user's explicit
        // save or an earlier working revision during a failed write.
        let Some(root) = recent::settings_dir().map(|root| root.join("recovery")) else { return; };
        let source = self.image.clone();
        let layers = self.segmentation.clone();
        let settings = self.project_settings();
        let (send, receive) = mpsc::channel();
        self.recovery_job = Some(receive);
        let ctx = ctx.clone();
        std::thread::spawn(move || {
            let result = project::save_recovery(&root, source.as_deref(), layers, settings)
                .map_err(|error| error.to_string());
            let _ = send.send(result);
            ctx.request_repaint();
        });
    }

    fn export_model_pack_to_dir(&mut self, parent: PathBuf) {
        let Some(seg) = self.segmentation.clone() else {
            self.error = Some("请先打开或生成图层后再导出模型包".into());
            return;
        };
        let result = model_pack::export(&parent,self.image.as_deref(),seg,self.project_settings());
        match result {
            Ok(dir) => {
                let msg = format!(
                    "已导出本地模型包，包含可重开项目、网格、动作、物理及 PSD → {}",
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
            JobResult::Segmented(Ok((result, evidence))) => {
                if let Some(previous) = self.segmentation.take() {
                    if self.undo.len() >= 32 {
                        self.undo.remove(0);
                    }
                    self.undo.push(LayerEdit::Replace(previous, self.layer_evidence.take()));
                }
                self.redo.clear();
                self.status = format!("分层完成 · {} · {} 个部件", result.model_name, result.layers.len());
                if let Some(reason) = evidence.as_ref().and_then(|v| v["fallback_reason"].as_str()) {
                    self.status.push_str(&format!(" · 已回退标准分层，{reason}"));
                }
                self.layer_evidence = evidence;
                self.segmentation = Some(Arc::new(result));
                self.has_unsaved_edits = true;
                self.solo_snapshot = None;
                self.retouch = None;
                self.selected_layer = None;
                self.invalidate_preview();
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
                self.segmentation_mode = match project.settings.segmentation_mode.as_str() {
                    "fast" => "fast", "standard" => "standard",
                    "professional" => "professional", "professional_lined" => "professional_lined",
                    _ => "auto",
                };
                self.completion_mode = match project.settings.completion_mode.as_str() {
                    "sd15_materials" => "sd15_materials",
                    "sd15" => "sd15", "lama" => "lama", "classical" => "classical", _ => "auto",
                };
                self.manifest = project
                    .settings
                    .model_manifest
                    .filter(|path| path.is_file());
                if let Some(params) = project.settings.rig_params {
                    self.live_preview.params = params;
                }
                self.live_preview.mixer.expression = project.settings.expression;
                self.live_preview.fit_video_pose = project.settings.fit_video_pose;
                self.live_preview.physics.config = project.settings.physics_config;
                self.live_preview.warp_lattice.keyform_deltas = project.settings.warp_keyforms;
                self.live_preview.auto_showcase = false;
                self.live_preview.clear_native_meshes();
                if let Some(seg) = &self.segmentation {
                    self.live_preview.sync_segmentation(ctx, seg);
                }
                if let Some(document) = project.settings.native_mesh_document
                    && let Err(error) = self.live_preview.install_native_mesh_document(document)
                {
                    self.error = Some(error);
                }
                if let Some(document) = project.settings.rig_document
                    && let Err(error) = self.rig.restore_document(document)
                {
                    self.error = Some(error);
                }
                if let Some(document) = project.settings.motion_document {
                    self.motion.load_document(document, "项目动作已恢复");
                    self.motion.restore_playhead(project.settings.motion_playhead);
                }
                self.motion.fit_video_pose = project.settings.fit_video_pose;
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
                self.project_file = Some(entry.path.clone());
                self.last_project_save = std::time::Instant::now();
                self.status = "项目快照已恢复".into();
                self.remember(entry);
            }
            JobResult::ProjectSaved(Ok(path)) => {
                self.has_unsaved_edits = false;
                self.rig.mark_native_saved();
                self.project_file = Some(path.clone());
                self.last_project_save = std::time::Instant::now();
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
                self.segmentation = Some(Arc::new(result));
                self.show_source = false;
                self.stage = Stage::Layers;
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
                self.segmentation = Some(Arc::new(result));
                self.layer_evidence = evidence;
                self.show_source = false;
                self.stage = Stage::Layers;
                self.home = false;
                let count = self.segmentation.as_ref().map_or(0, |doc| doc.layers.len());
                self.status = format!(
                    "AI 分层完成（{}）· {count} 个图层",
                    remote_layers::method_label(&self.remote_method)
                );
            }
            JobResult::ModelImported(Ok(model)) => {
                self.tools.model = model.model3_json.clone();
                self.rig.source = model.model3_url.clone();
                self.home = false;
                self.stage = Stage::Rig;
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
            layer.id.clone(),
            layer_name,
            layer_image,
        );
        self.retouch = Some(panel);
    }

    fn apply_retouch(&mut self, ctx: &egui::Context, action: retouch::Action) {
        let Some(index) = self.retouch.as_ref().and_then(|panel| {
            self.segmentation.as_ref().and_then(|doc| panel.resolve_target(doc))
        }) else {
            self.error = Some("目标图层已修改或删除，未写入候选。请重新打开补画窗口。".into());
            return;
        };
        let before = self.segmentation.as_ref().map(|doc| doc.layers.clone());
        let Some(document) = self.segmentation.as_mut().map(Arc::make_mut) else {
            self.error = Some("图层正在被后台任务读取，请稍候再编辑".into());
            return;
        };
        let (applied, selected, note) = match action {
            retouch::Action::Replace { image, note } => {
                (document.replace_layer_image(index, image), index, note)
            }
            retouch::Action::Add { name, image, note } => {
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
                let insert_index = index + 1;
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
                self.undo.push(LayerEdit::Layers(before));
                self.redo.clear();
            }
            self.has_unsaved_edits = true;
            self.invalidate_preview();
            self.select_layer(ctx, Some(selected));
            self.status = format!("已应用：{note}（可撤销）");
        } else {
            self.error = Some("图层尺寸与画布不匹配或图层数量超过上限".into());
        }
    }

    pub(crate) fn start_remote_segmentation(&mut self, ctx: &egui::Context, method: &str) {
        let Some(image) = self.image.clone() else {
            self.error = Some("请先打开一张立绘".into());
            return;
        };
        let port = self.compatibility.port();
        let method = method.to_owned();
        self.remote_method = method.clone();
        self.status = format!(
            "正在通过本机 AI 分层（{}），首次加载模型可能需要较长时间…",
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
                let n = self.rig.undo_count();
                (n > 0, n)
            }
            _ => (false, 0),
        }
    }

    pub(crate) fn can_redo_active(&self) -> (bool, usize) {
        match self.stage.normalized() {
            Stage::Create => (!self.redo.is_empty(), self.redo.len()),
            Stage::Rig => {
                let n = self.rig.redo_count();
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
                if self.rig.undo_count() > 0 {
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
                if self.rig.redo_count() > 0 {
                    self.rig.redo();
                    self.status = format!("已重做绑定编辑（剩余可重做 {} 步）", self.rig.redo_count());
                }
            }
            _ => {}
        }
    }

    pub(crate) fn toggle_focus_mode(&mut self) {
        if self.settings.show_left_panel || self.settings.show_right_panel {
            self.settings.show_left_panel = false;
            self.settings.show_right_panel = false;
            self.status = "已进入画布专注模式（按 Ctrl+\\ 或点击底部「专注」恢复左右栏）".into();
        } else {
            self.settings.show_left_panel = true;
            self.settings.show_right_panel = true;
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
                "支持立绘 PNG/JPG/WebP · 分层 PSD · 动作 .motion3.json · 项目快照 · ZIP 及其分卷",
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
            } else if legacy_projects::is_model_zip(&path) {
                // One import resolves all sibling volumes. Never start a second
                // background job over the same receiver on a multi-file drop.
                self.apply_path(ctx, PathAction::ImportModelPack, path);
                break;
            } else if lower.ends_with(".model3.json") || ext == "iki" {
                self.apply_path(ctx, PathAction::ImportModelPack, path);
            } else if lower.ends_with("project.json") || lower.ends_with("native_model.json") {
                self.home = false;
                self.apply_path(ctx, PathAction::OpenProject, path);
            } else if lower.ends_with("layers.json") {
                self.home = false;
                self.apply_path(ctx, PathAction::Reopen, path);
            } else if matches!(ext.as_str(), "mp4" | "mov" | "webm" | "mkv" | "avi") {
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
                    (egui::Key::Num6, Stage::Production),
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

        if let Some(stage) = stage_key {
            self.home = false;
            self.stage = stage;
        }
        if open_img && !busy {
            self.home = false;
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
            self.save_current_project(ctx);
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

    pub(crate) fn edit_stack(&mut self, edit: impl FnOnce(&mut Vec<inference::Layer>)) {
        if self.job.is_some() {
            return;
        }
        let Some(document) = self.segmentation.as_mut().and_then(Arc::get_mut) else {
            self.status = "图层正在被后台任务读取，请稍候再编辑".into();
            return;
        };
        if self.undo.len() == 32 {
            self.undo.remove(0);
        }
        self.undo.push(LayerEdit::Layers(document.layers.clone()));
        self.redo.clear();
        edit(&mut document.layers);
        self.has_unsaved_edits = true;
        self.invalidate_preview();
    }

    pub(crate) fn restore_stack(&mut self, undo: bool) {
        if self.job.is_some() {
            return;
        }
        let Some(document) = self.segmentation.as_mut() else {
            return;
        };
        let (source, destination) = if undo {
            (&mut self.undo, &mut self.redo)
        } else {
            (&mut self.redo, &mut self.undo)
        };
        if let Some(edit) = source.pop() {
            let reverse = match edit {
                LayerEdit::Layers(layers) => LayerEdit::Layers(std::mem::replace(
                    &mut Arc::make_mut(document).layers, layers,
                )),
                LayerEdit::Replace(snapshot, evidence) => LayerEdit::Replace(
                    std::mem::replace(document, snapshot),
                    std::mem::replace(&mut self.layer_evidence, evidence),
                ),
            };
            destination.push(reverse);
            self.solo_snapshot = None;
            self.retouch = None;
            self.has_unsaved_edits = true;
            self.selected_layer = self
                .selected_layer
                .filter(|&i| i < document.layers.len())
                .or_else(|| (!document.layers.is_empty()).then_some(document.layers.len() - 1));
            self.invalidate_preview();
        }
    }

    fn invalidate_preview(&mut self) {
        self.composite_preview = None;
        self.layer_preview = None;
        self.live_preview.invalidate();
        self.show_source = false;
    }

    pub(crate) fn select_layer(&mut self, ctx: &egui::Context, index: Option<usize>) {
        let _ = ctx;
        self.selected_layer = index;
        self.layer_preview = None;
        self.show_source = false;
    }

    pub(crate) fn preview(&mut self, ctx: &egui::Context) -> Option<&egui::TextureHandle> {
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
                    "已导出 LayerIR + rig_manifest（{} 层 · 52槽匹配 {} · 隐藏件待确认 {}）→ {}",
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
        self.poll_recovery(ctx);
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
            self.live_preview.set_expression(chat_emotion);
        }
        self.rig.poll(ctx);
        self.diagnostics.poll();
        let motion_active = self.motion.is_playing()
            || self.stage.normalized() == Stage::Motion
            || (self.show_timeline_drawer && self.motion.has_document());
        self.live_preview.fit_video_pose = self.motion.fit_video_pose;
        let motion_frame = self.motion.parameter_frame();
        if motion_active {
            self.live_preview.set_timeline_frame(motion_frame.clone());
        } else {
            self.live_preview.set_timeline_frame(Vec::new());
        }
        self.tools.publish_motion(motion_frame);
        if self.stage.normalized() != Stage::FaceCapture {
            self.face_capture.update_background(
                self.settings.consent.camera_local_consent,
                self.stage.normalized() == Stage::Pet && self.link_face_to_pet,
                &mut self.live_preview,
            );
        }
        self.generation.task_center(ctx, port);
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

        let busy = self.job.is_some();
        if busy {
            ctx.request_repaint_after(std::time::Duration::from_millis(250));
        }

        self.handle_shortcuts(ctx, busy);
        ui_workspace::draw_top_bar(self, ctx, busy);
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
        if self.home {
            ui_home::draw(self, ctx, busy);
        } else {
            match self.stage.normalized() {
                Stage::Create | Stage::Layers | Stage::Debug => {
                    ui_workspace::draw_create_layers_stage(self, ctx, busy);
                }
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
                ),
                Stage::Motion => self.motion.draw_embedded(
                    ctx,
                    &mut self.tools,
                    self.settings.show_left_panel,
                    self.settings.show_right_panel,
                    self.settings.expert_mode,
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

        let retouch_outcome = self.retouch.as_mut().map(|panel| {
            let action = panel.show(ctx, port);
            (panel.open, action)
        });
        if let Some((open, action)) = retouch_outcome {
            if let Some(action) = action {
                self.apply_retouch(ctx, action);
            }
            if !open {
                self.retouch = None;
            }
        }

        if let Some(lib_action) = self.library_hub.draw_modal(ctx, port, self.settings.lang) {
            match lib_action {
                library_hub::LibraryAction::OpenModelInRig(model_url) => {
                    self.home = false;
                    self.stage = Stage::Rig;
                    self.tools.model = model_url;
                    self.library_hub.open = false;
                }
                library_hub::LibraryAction::SelectCharacterForGen { id, name } => {
                    self.companion_chat.character_id = id;
                    self.companion_chat.character_name = name.clone();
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
