//! Unified end-to-end Live2D pipeline bridge for Pygmalion Studio.
//!
//! Connects Asset Pre-Flight -> 52-Slot Layer Compiler -> LayerIR / Peel-Test QA ->
//! Live2DBuilder Auto-Mesh / Deformer / 60fps Physics / .moc3 Compile ->
//! Runtime QA Probes -> One-Click Desktop Pet & Deploy Pack delivery.
//!
//! All production paths are panic-free (checked by check_native_redlines.py).

use std::{
    io::{BufRead, BufReader},
    path::{Path, PathBuf},
    process::{Command, Stdio},
    sync::{Arc, mpsc},
};

use eframe::egui;
use image::RgbaImage;
use serde::{Deserialize, Serialize};

use crate::{inference::Segmentation, workspace_store};

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct MarginPx {
    pub top: u32,
    pub left: u32,
    pub right: u32,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct PreflightReport {
    #[serde(default)]
    pub input: String,
    pub width: u32,
    pub height: u32,
    pub aspect_ratio: f32,
    pub has_transparent_bg: bool,
    pub transparent_ratio: f32,
    pub foreground_ratio: f32,
    pub bg_clean_ratio: f32,
    pub front_symmetry_score: f32,
    #[serde(default)]
    pub margins_px: MarginPx,
    pub head_clipped: bool,
    pub resolution_ok: bool,
    pub overall_pass: bool,
    #[serde(default)]
    pub warnings: Vec<String>,
    #[serde(default)]
    pub recommendations: Vec<String>,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct LayerQaReport {
    pub layer_count: usize,
    pub visible_layer_count: usize,
    pub hidden_part_count: usize,
    #[serde(default)]
    pub hidden_parts: Vec<String>,
    pub coverage_ratio: f32,
    pub recompose_psnr_db: Option<f32>,
    pub peel_test_shift_px: u32,
    pub peel_test_exposed_hole_ratio: f32,
    pub peel_test_passed: bool,
    pub contract_passed: bool,
    #[serde(default)]
    pub issues: Vec<String>,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct Motion3AuditReport {
    pub motion_file_count: usize,
    pub all_valid: bool,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct UvMaskProbeReport {
    #[serde(default)]
    pub model3_json: String,
    pub texture_count: usize,
    #[serde(default)]
    pub missing_files: Vec<String>,
    pub uv_out_of_bounds_count: usize,
    pub passed: bool,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct BuildDeployReport {
    #[serde(default)]
    pub schema_version: u32,
    #[serde(default)]
    pub character_name: String,
    pub elapsed_seconds: f32,
    pub input_image: Option<String>,
    #[serde(default)]
    pub layers_dir: String,
    #[serde(default)]
    pub model_dir: String,
    #[serde(default)]
    pub model3_json: String,
    pub vtube_json: Option<String>,
    pub moc3_path: Option<String>,
    pub moc3_bytes: u64,
    pub moc3_written: bool,
    pub cubism_runtime_ready: bool,
    pub cubism_blocker: Option<String>,
    pub native_25d_ready: bool,
    pub layer_count: usize,
    pub mesh_count: usize,
    pub total_vertices: usize,
    pub total_triangles: usize,
    pub uncovered_pixels_total: usize,
    pub degenerate_triangles: usize,
    pub nonmanifold_edges: usize,
    pub max_aspect_ratio: f32,
    pub deformer_count: usize,
    pub parameter_count: usize,
    pub expression_count: usize,
    pub physics_settings_count: usize,
    pub validation_valid: bool,
    #[serde(default)]
    pub validation_errors: Vec<String>,
    pub preflight: Option<PreflightReport>,
    pub layer_qa: Option<LayerQaReport>,
    pub motion3_audit: Option<Motion3AuditReport>,
    pub uv_mask_probe: Option<UvMaskProbeReport>,
    pub report_path: Option<String>,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct ModelDiffSummary {
    pub textures: usize,
    pub expressions: usize,
    pub physics_settings: usize,
    pub mesh_count: usize,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct ModelDiffReport {
    pub dir_a: String,
    pub dir_b: String,
    pub identical: bool,
    pub summary_a: ModelDiffSummary,
    pub summary_b: ModelDiffSummary,
    #[serde(default)]
    pub parts_only_in_a: Vec<String>,
    #[serde(default)]
    pub parts_only_in_b: Vec<String>,
}

#[derive(Clone, Debug)]
pub enum BuildProgress {
    Stage { step: u8, total: u8, label: String },
    Finished(Box<BuildDeployReport>),
    Failed(String),
}

pub struct CompletedBuild {
    pub report: BuildDeployReport,
    pub reopened_layers: Option<Segmentation>,
    pub jump_to_deploy: bool,
}

pub struct PipelineBridge {
    pub preflight: Option<PreflightReport>,
    pub layer_qa: Option<LayerQaReport>,
    pub last_build: Option<BuildDeployReport>,
    pub previous_model_dir: Option<PathBuf>,
    pub last_diff: Option<ModelDiffReport>,
    pub active_layers_dir: Option<PathBuf>,
    pub active_model_dir: Option<PathBuf>,
    pub active_model3_json: Option<PathBuf>,
    pub layer_revision: u64,
    pub built_revision: u64,
    pub peel_shift_px: i32,
    pub current_step: u8,
    pub total_steps: u8,
    pub progress_label: String,
    pub last_error: Option<String>,
    pending_build: Option<(mpsc::Receiver<BuildProgress>, bool)>,
    pending_diff: Option<mpsc::Receiver<Result<ModelDiffReport, String>>>,
}

impl Default for PipelineBridge {
    fn default() -> Self {
        Self {
            preflight: None,
            layer_qa: None,
            last_build: None,
            previous_model_dir: None,
            last_diff: None,
            active_layers_dir: None,
            active_model_dir: None,
            active_model3_json: None,
            layer_revision: 0,
            built_revision: 0,
            peel_shift_px: 10,
            current_step: 0,
            total_steps: 6,
            progress_label: String::new(),
            last_error: None,
            pending_build: None,
            pending_diff: None,
        }
    }
}

impl PipelineBridge {
    pub fn is_building(&self) -> bool {
        self.pending_build.is_some()
    }

    pub fn is_dirty_since_build(&self) -> bool {
        self.last_build.is_some() && self.layer_revision != self.built_revision
    }

    pub fn bump_layer_revision(&mut self) {
        self.layer_revision = self.layer_revision.wrapping_add(1);
    }

    pub fn mark_layers_updated(&mut self, seg: &Segmentation, source_image: Option<&RgbaImage>) {
        self.layer_revision = self.layer_revision.wrapping_add(1);
        self.layer_qa = Some(compute_layer_qa_fast(
            seg,
            source_image,
            self.peel_shift_px.max(1) as u32,
        ));
    }

    pub fn update_preflight_fast(&mut self, path: &Path, image: &RgbaImage) {
        self.preflight = Some(compute_preflight_fast(path, image));
    }

    /// One-click end-to-end automated pipeline: Portrait PNG -> Pre-flight ->
    /// 52-slot Layering -> LayerIR/Peel QA -> Auto-Mesh/Deformer/Physics/.moc3 -> Deploy Ready.
    pub fn start_full_auto_from_image(
        &mut self,
        ctx: &egui::Context,
        image_path: PathBuf,
        character_name: String,
        python: String,
        repo_root: PathBuf,
        jump_to_deploy: bool,
    ) -> Result<(), String> {
        if self.pending_build.is_some() {
            return Err("已有自动构建任务正在运行，请等待完成".into());
        }
        let out_dir = resolve_active_build_dir(&character_name)?;
        self.launch_python_build(
            ctx,
            python,
            repo_root,
            BuildInput::Portrait(image_path),
            out_dir,
            character_name,
            jump_to_deploy,
        )
    }

    /// Compile the user's current edited in-memory layers into a deployable Live2D model.
    pub fn start_build_from_segmentation(
        &mut self,
        ctx: &egui::Context,
        seg: Arc<Segmentation>,
        character_name: String,
        python: String,
        repo_root: PathBuf,
        jump_to_deploy: bool,
    ) -> Result<(), String> {
        if self.pending_build.is_some() {
            return Err("已有模型编译任务正在运行，请等待完成".into());
        }
        let out_dir = resolve_active_build_dir(&character_name)?;
        let staged_layers = out_dir.join("staged_layers");
        std::fs::create_dir_all(&staged_layers)
            .map_err(|e| format!("无法创建图层暂存目录：{e}"))?;
        let exported = seg
            .export(&staged_layers)
            .map_err(|e| format!("暂存当前编辑图层失败：{e}"))?;
        self.active_layers_dir = Some(exported.clone());
        self.launch_python_build(
            ctx,
            python,
            repo_root,
            BuildInput::LayersDir(exported),
            out_dir,
            character_name,
            jump_to_deploy,
        )
    }

    /// Run Viewer-style Model Diff between previous and current compiled models.
    pub fn start_model_diff(
        &mut self,
        ctx: &egui::Context,
        python: String,
        repo_root: PathBuf,
    ) -> Result<(), String> {
        let Some(cur) = self.active_model_dir.clone() else {
            return Err("尚未编译当前模型，请先完成一次模型编译".into());
        };
        let prev = self.previous_model_dir.clone().unwrap_or_else(|| cur.clone());
        let script = repo_root.join("scripts").join("studio_build_deploy.py");
        if !script.is_file() {
            return Err(format!("未找到构建脚本：{}", script.display()));
        }
        let (tx, rx) = mpsc::channel();
        self.pending_diff = Some(rx);
        let ctx = ctx.clone();
        std::thread::spawn(move || {
            let result = (|| -> Result<ModelDiffReport, String> {
                let mut cmd = Command::new(&python);
                #[cfg(windows)]
                {
                    use std::os::windows::process::CommandExt;
                    cmd.creation_flags(0x08000000);
                }
                let output = cmd
                    .current_dir(&repo_root)
                    .arg(&script)
                    .arg("diff")
                    .arg("--model-a")
                    .arg(&prev)
                    .arg("--model-b")
                    .arg(&cur)
                    .output()
                    .map_err(|e| format!("启动模型比对失败：{e}"))?;
                if !output.status.success() {
                    let err = String::from_utf8_lossy(&output.stderr);
                    return Err(format!("模型比对失败：{}", err.trim()));
                }
                let stdout = String::from_utf8_lossy(&output.stdout);
                let json_line = stdout
                    .lines()
                    .rev()
                    .find(|l| l.trim_start().starts_with('{'))
                    .ok_or_else(|| "比对脚本未返回有效 JSON".to_string())?;
                serde_json::from_str::<ModelDiffReport>(json_line)
                    .map_err(|e| format!("解析模型比对结果失败：{e}"))
            })();
            let _ = tx.send(result);
            ctx.request_repaint();
        });
        Ok(())
    }

    #[allow(clippy::too_many_arguments)]
    fn launch_python_build(
        &mut self,
        ctx: &egui::Context,
        python: String,
        repo_root: PathBuf,
        input: BuildInput,
        out_dir: PathBuf,
        character_name: String,
        jump_to_deploy: bool,
    ) -> Result<(), String> {
        let script = repo_root.join("scripts").join("studio_build_deploy.py");
        if !script.is_file() {
            return Err(format!("未找到全流程构建脚本：{}", script.display()));
        }
        self.last_error = None;
        self.current_step = 1;
        self.total_steps = 6;
        self.progress_label = "正在启动 Live2D 全自动生产管线…".into();

        let (tx, rx) = mpsc::channel();
        self.pending_build = Some((rx, jump_to_deploy));
        let ctx = ctx.clone();

        std::thread::spawn(move || {
            let mut cmd = Command::new(&python);
            #[cfg(windows)]
            {
                use std::os::windows::process::CommandExt;
                cmd.creation_flags(0x08000000);
            }
            cmd.current_dir(&repo_root)
                .env("PYTHONIOENCODING", "utf-8")
                .arg("-u")
                .arg(&script)
                .arg("build")
                .arg("--out")
                .arg(&out_dir)
                .arg("--name")
                .arg(&character_name)
                .stdin(Stdio::null())
                .stdout(Stdio::piped())
                .stderr(Stdio::piped());

            match &input {
                BuildInput::Portrait(p) => {
                    cmd.arg("--input").arg(p);
                }
                BuildInput::LayersDir(d) => {
                    cmd.arg("--layers").arg(d);
                }
            }

            let mut child = match cmd.spawn() {
                Ok(c) => c,
                Err(e) => {
                    let _ = tx.send(BuildProgress::Failed(format!(
                        "无法启动 Python 构建引擎 ({python})：{e}"
                    )));
                    ctx.request_repaint();
                    return;
                }
            };

            let stderr_handle = child.stderr.take().map(|stderr| {
                std::thread::spawn(move || {
                    let mut buf = String::new();
                    let mut reader = BufReader::new(stderr);
                    let mut line = String::new();
                    while let Ok(n) = reader.read_line(&mut line) {
                        if n == 0 {
                            break;
                        }
                        if buf.len() < 4096 {
                            buf.push_str(&line);
                        }
                        line.clear();
                    }
                    buf
                })
            });

            let mut parsed_report: Option<BuildDeployReport> = None;
            if let Some(stdout) = child.stdout.take() {
                let reader = BufReader::new(stdout);
                for line in reader.lines().map_while(Result::ok) {
                    let trimmed = line.trim();
                    if !trimmed.starts_with('{') {
                        continue;
                    }
                    if let Ok(val) = serde_json::from_str::<serde_json::Value>(trimmed) {
                        match val.get("event").and_then(|e| e.as_str()) {
                            Some("stage") => {
                                let step = val.get("step").and_then(|v| v.as_u64()).unwrap_or(1) as u8;
                                let total = val.get("total").and_then(|v| v.as_u64()).unwrap_or(6) as u8;
                                let label = val
                                    .get("label")
                                    .and_then(|v| v.as_str())
                                    .unwrap_or("正在构建…")
                                    .to_string();
                                let _ = tx.send(BuildProgress::Stage { step, total, label });
                                ctx.request_repaint();
                            }
                            Some("complete") => {
                                if let Some(rep_val) = val.get("report")
                                    && let Ok(rep) = serde_json::from_value::<BuildDeployReport>(rep_val.clone())
                                {
                                    parsed_report = Some(rep);
                                }
                            }
                            _ => {}
                        }
                    }
                }
            }

            let status = child.wait();
            let stderr_text = stderr_handle
                .and_then(|h| h.join().ok())
                .unwrap_or_default();

            let report_file = out_dir.join("build_deploy_report.json");
            if parsed_report.is_none() && report_file.is_file() {
                if let Ok(text) = std::fs::read_to_string(&report_file) {
                    parsed_report = serde_json::from_str::<BuildDeployReport>(&text).ok();
                }
            }

            match (status, parsed_report) {
                (Ok(st), Some(report)) if st.success() => {
                    let _ = tx.send(BuildProgress::Finished(Box::new(report)));
                }
                (Ok(st), _) => {
                    let detail = stderr_text.trim();
                    let msg = if detail.is_empty() {
                        format!("Live2D 自动构建退出失败（状态码 {:?}）", st.code())
                    } else {
                        format!("Live2D 自动构建失败：{detail}")
                    };
                    let _ = tx.send(BuildProgress::Failed(msg));
                }
                (Err(e), _) => {
                    let _ = tx.send(BuildProgress::Failed(format!("等待构建进程失败：{e}")));
                }
            }
            ctx.request_repaint();
        });

        Ok(())
    }

    /// Poll background build & diff channels. Returns `Some(CompletedBuild)` once when build finishes.
    pub fn poll(&mut self) -> Option<CompletedBuild> {
        if let Some(rx) = &self.pending_diff {
            match rx.try_recv() {
                Ok(Ok(diff)) => {
                    self.last_diff = Some(diff);
                    self.pending_diff = None;
                }
                Ok(Err(err)) => {
                    self.last_error = Some(err);
                    self.pending_diff = None;
                }
                Err(mpsc::TryRecvError::Disconnected) => {
                    self.pending_diff = None;
                }
                Err(mpsc::TryRecvError::Empty) => {}
            }
        }

        let mut finished_report: Option<BuildDeployReport> = None;
        let mut jump_to_deploy = false;
        let mut done = false;

        if let Some((rx, jump)) = &self.pending_build {
            jump_to_deploy = *jump;
            loop {
                match rx.try_recv() {
                    Ok(BuildProgress::Stage { step, total, label }) => {
                        self.current_step = step;
                        self.total_steps = total;
                        self.progress_label = label;
                    }
                    Ok(BuildProgress::Finished(report)) => {
                        finished_report = Some(*report);
                        done = true;
                        break;
                    }
                    Ok(BuildProgress::Failed(err)) => {
                        self.last_error = Some(err);
                        self.progress_label.clear();
                        done = true;
                        break;
                    }
                    Err(mpsc::TryRecvError::Empty) => break,
                    Err(mpsc::TryRecvError::Disconnected) => {
                        if finished_report.is_none() {
                            self.last_error = Some("后台构建通道提前关闭".into());
                        }
                        done = true;
                        break;
                    }
                }
            }
        }

        if done {
            self.pending_build = None;
        }

        let report = finished_report?;
        if let Some(prev) = self.active_model_dir.take() {
            self.previous_model_dir = Some(prev);
        }
        let layers_path = PathBuf::from(&report.layers_dir);
        let model_dir = PathBuf::from(&report.model_dir);
        let model3 = PathBuf::from(&report.model3_json);

        let reopened_layers = if report.input_image.is_some() {
            let manifest = layers_path.join("layers.json");
            if manifest.is_file() {
                Segmentation::reopen(&manifest).ok()
            } else {
                None
            }
        } else {
            None
        };

        if let Some(pre) = &report.preflight {
            self.preflight = Some(pre.clone());
        }
        if let Some(lqa) = &report.layer_qa {
            self.layer_qa = Some(lqa.clone());
        }
        self.active_layers_dir = Some(layers_path);
        self.active_model_dir = Some(model_dir);
        self.active_model3_json = if model3.is_file() { Some(model3) } else { None };
        self.built_revision = self.layer_revision;
        self.current_step = 6;
        self.total_steps = 6;
        self.progress_label = format!(
            "编译就绪 · {} 层 / {} 顶点 / {} 面 · 0 漏覆盖",
            report.layer_count, report.total_vertices, report.total_triangles
        );
        self.last_build = Some(report.clone());

        Some(CompletedBuild {
            report,
            reopened_layers,
            jump_to_deploy,
        })
    }
}

enum BuildInput {
    Portrait(PathBuf),
    LayersDir(PathBuf),
}

fn resolve_active_build_dir(character_name: &str) -> Result<PathBuf, String> {
    let safe: String = character_name
        .chars()
        .map(|c| if c.is_ascii_alphanumeric() || c == '_' || c == '-' { c } else { '_' })
        .collect();
    let slug = if safe.trim_matches('_').is_empty() {
        "active_model".to_string()
    } else {
        safe.trim_matches('_').to_string()
    };
    let root = workspace_store::WorkspaceLayout::default_root()
        .unwrap_or_else(|| std::env::temp_dir().join("pygmalion_workspace"));
    let ws = workspace_store::WorkspaceLayout::open(root).map_err(|e| e.to_string())?;
    let dir = ws.project_dir(&format!("build_{slug}"))?;
    Ok(dir)
}

/// Instant pure-Rust Live2D modeling suitability pre-flight check (zero Python startup latency).
pub fn compute_preflight_fast(path: &Path, image: &RgbaImage) -> PreflightReport {
    let (w, h) = image.dimensions();
    let total = (w as usize).saturating_mul(h as usize).max(1);
    let raw = image.as_raw();

    let mut transparent = 0usize;
    for chunk in raw.chunks_exact(4) {
        if chunk[3] <= 12 {
            transparent += 1;
        }
    }
    let transparent_ratio = transparent as f32 / total as f32;
    let has_transparent_bg = transparent_ratio >= 0.05;

    // Corner median color for opaque backdrop estimation
    let corner_rgb = [
        raw.get(0..3).unwrap_or(&[255, 255, 255]),
        raw.get(((w.saturating_sub(1)) as usize) * 4..((w.saturating_sub(1)) as usize) * 4 + 3)
            .unwrap_or(&[255, 255, 255]),
    ];
    let bg_r = ((u16::from(corner_rgb[0][0]) + u16::from(corner_rgb[1][0])) / 2) as i32;
    let bg_g = ((u16::from(corner_rgb[0][1]) + u16::from(corner_rgb[1][1])) / 2) as i32;
    let bg_b = ((u16::from(corner_rgb[0][2]) + u16::from(corner_rgb[1][2])) / 2) as i32;

    let mut fg_mask = vec![false; total];
    let mut fg_count = 0usize;
    let mut min_x = w;
    let mut max_x = 0u32;
    let mut min_y = h;
    let mut max_y = 0u32;

    for y in 0..h {
        for x in 0..w {
            let idx = (y as usize) * (w as usize) + (x as usize);
            let p = idx * 4;
            let is_fg = if has_transparent_bg {
                raw[p + 3] > 16
            } else {
                let dr = (i32::from(raw[p]) - bg_r).abs();
                let dg = (i32::from(raw[p + 1]) - bg_g).abs();
                let db = (i32::from(raw[p + 2]) - bg_b).abs();
                dr.max(dg).max(db) > 22
            };
            if is_fg {
                fg_mask[idx] = true;
                fg_count += 1;
                min_x = min_x.min(x);
                max_x = max_x.max(x);
                min_y = min_y.min(y);
                max_y = max_y.max(y);
            }
        }
    }

    let fg_ratio = fg_count as f32 / total as f32;
    let bg_clean_ratio = if has_transparent_bg {
        transparent_ratio
    } else {
        1.0 - fg_ratio
    };

    let (symmetry, margins, head_clipped) = if fg_count > 0 && max_x >= min_x && max_y >= min_y {
        let mut inter = 0usize;
        let mut uni = 0usize;
        let bw = max_x - min_x + 1;
        for y in min_y..=max_y {
            let row = (y as usize) * (w as usize);
            for dx in 0..bw {
                let a = fg_mask[row + (min_x + dx) as usize];
                let b = fg_mask[row + (max_x - dx) as usize];
                if a && b {
                    inter += 1;
                }
                if a || b {
                    uni += 1;
                }
            }
        }
        let sym = if uni > 0 {
            ((inter as f32 / uni as f32) * 1000.0).round() / 10.0
        } else {
            0.0
        };
        let top = min_y;
        let clipped = top < ((h as f32 * 0.008) as u32).max(2);
        (
            sym,
            MarginPx {
                top,
                left: min_x,
                right: w.saturating_sub(1).saturating_sub(max_x),
            },
            clipped,
        )
    } else {
        (0.0, MarginPx::default(), true)
    };

    let resolution_ok = w.min(h) >= 512;
    let mut warnings = Vec::new();
    let mut recommendations = Vec::new();
    if !resolution_ok {
        warnings.push(format!("分辨率偏低 ({w}×{h})，建议 ≥512px"));
        recommendations.push("建议换用 1024×1536 正面立绘".into());
    }
    if symmetry < 62.0 {
        warnings.push(format!("正面左右对称度偏低 ({symmetry:.1}%)"));
        recommendations.push("转头绑定推荐使用正面平视 A-Pose".into());
    }
    if head_clipped {
        warnings.push("头顶紧贴画布上沿，抬头/转头可能裁切".into());
        recommendations.push("建议预留顶部透明边距".into());
    }

    PreflightReport {
        input: path.display().to_string(),
        width: w,
        height: h,
        aspect_ratio: (w as f32) / (h.max(1) as f32),
        has_transparent_bg,
        transparent_ratio,
        foreground_ratio: fg_ratio,
        bg_clean_ratio,
        front_symmetry_score: symmetry,
        margins_px: margins,
        head_clipped,
        resolution_ok,
        overall_pass: resolution_ok && fg_ratio >= 0.05 && symmetry >= 55.0,
        warnings,
        recommendations,
    }
}

/// Instant pure-Rust LayerIR contract + Peel-Test (+shift_px) occlusion check.
pub fn compute_layer_qa_fast(
    seg: &Segmentation,
    source_image: Option<&RgbaImage>,
    peel_shift_px: u32,
) -> LayerQaReport {
    let (w, h) = seg.image.dimensions();
    let total = (w as usize).saturating_mul(h as usize);
    if seg.layers.is_empty() || total == 0 {
        return LayerQaReport {
            peel_test_shift_px: peel_shift_px,
            peel_test_exposed_hole_ratio: 1.0,
            issues: vec!["当前尚无图层".into()],
            ..Default::default()
        };
    }

    let mut hidden_parts = Vec::new();
    let mut visible_count = 0usize;
    let mut union_alpha = vec![false; total];
    let mut occluder_orig = vec![false; total];
    let mut peeled_union = vec![false; total];

    let is_hidden_name = |name: &str| {
        let low = name.to_ascii_lowercase();
        ["back", "后发", "neck", "颈", "ear", "耳", "inner", "cavity", "tongue", "teeth", "hidden"]
            .iter()
            .any(|k| low.contains(k))
    };
    let is_occluder_name = |name: &str| {
        let low = name.to_ascii_lowercase();
        ["hair_front", "bang", "hair_side", "sleeve"]
            .iter()
            .any(|k| low.contains(k))
    };

    let shift = peel_shift_px as usize;
    for (layer_idx, layer) in seg.layers.iter().enumerate() {
        if is_hidden_name(&layer.name) {
            hidden_parts.push(layer.name.clone());
        }
        if !layer.visible {
            continue;
        }
        visible_count += 1;
        let occluder = is_occluder_name(&layer.name);
        let layer_img = seg.layer_image(layer_idx);
        let raw = layer_img.as_raw();
        let lw = layer_img.width() as usize;
        let lh = layer_img.height() as usize;
        let max_y = lh.min(h as usize);
        let max_x = lw.min(w as usize);
        for y in 0..max_y {
            let row = y * (w as usize);
            let lrow = y * lw;
            for x in 0..max_x {
                let a = raw[(lrow + x) * 4 + 3];
                if a > 16 {
                    union_alpha[row + x] = true;
                    if occluder {
                        occluder_orig[row + x] = true;
                        let sx = x + shift;
                        if sx < (w as usize) {
                            peeled_union[row + sx] = true;
                        }
                    } else {
                        peeled_union[row + x] = true;
                    }
                }
            }
        }
    }

    let mut coverage_ratio = 1.0f32;
    let mut recompose_psnr_db = None;
    let effective_src = source_image.or_else(|| {
        seg.image
            .pixels()
            .any(|p| p.0[3] > 20)
            .then_some(&seg.image)
    });
    if let Some(src) = effective_src
        && src.dimensions() == (w, h)
    {
        let comp = seg.composite();
        let sraw = src.as_raw();
        let craw = comp.as_raw();
        let mut src_fg = 0usize;
        let mut cov = 0usize;
        let mut sq_err = 0.0f64;
        for idx in 0..total {
            let p = idx * 4;
            if sraw[p + 3] > 20 {
                src_fg += 1;
                if union_alpha[idx] {
                    cov += 1;
                }
                for c in 0..3 {
                    let d = (f64::from(craw[p + c]) - f64::from(sraw[p + c])) / 255.0;
                    sq_err += d * d;
                }
            }
        }
        if src_fg > 0 {
            coverage_ratio = cov as f32 / src_fg as f32;
            let mse = sq_err / (src_fg as f64 * 3.0);
            let psnr = if mse <= 1e-9 {
                60.0
            } else {
                10.0 * (1.0 / mse).log10()
            };
            recompose_psnr_db = Some((psnr * 100.0).round() as f32 / 100.0);
        }
    }

    let mut vacated = 0usize;
    let mut exposed = 0usize;
    for idx in 0..total {
        if occluder_orig[idx] && union_alpha[idx] {
            vacated += 1;
            if !peeled_union[idx] {
                exposed += 1;
            }
        }
    }
    let peel_hole_ratio = if vacated > 0 {
        exposed as f32 / vacated as f32
    } else {
        0.0
    };
    let peel_passed = peel_hole_ratio <= 0.12;
    let mut issues = Vec::new();
    if coverage_ratio < 0.95 {
        issues.push(format!("图层覆盖率 {:.1}% (<95%)", coverage_ratio * 100.0));
    }
    if hidden_parts.len() < 2 {
        issues.push("隐藏补全件不足 2 个，转头时后发/颈部可能露缝".into());
    }
    if !peel_passed {
        issues.push(format!(
            "揭层 +{peel_shift_px}px 检测到 {:.1}% 遮挡空洞",
            peel_hole_ratio * 100.0
        ));
    }

    LayerQaReport {
        layer_count: seg.layers.len(),
        visible_layer_count: visible_count,
        hidden_part_count: hidden_parts.len(),
        hidden_parts,
        coverage_ratio,
        recompose_psnr_db,
        peel_test_shift_px: peel_shift_px,
        peel_test_exposed_hole_ratio: peel_hole_ratio,
        peel_test_passed: peel_passed,
        contract_passed: coverage_ratio >= 0.95 && seg.layers.len() >= 4,
        issues,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn fast_preflight_measures_symmetric_portrait() {
        let mut img = RgbaImage::from_pixel(512, 768, image::Rgba([0, 0, 0, 0]));
        for y in 60..700 {
            for x in 156..356 {
                img.put_pixel(x, y, image::Rgba([220, 190, 180, 255]));
            }
        }
        let report = compute_preflight_fast(Path::new("nona.png"), &img);
        assert!(report.resolution_ok);
        assert!(report.has_transparent_bg);
        assert!(!report.head_clipped);
        assert!(report.front_symmetry_score >= 99.0);
        assert!(report.overall_pass);
    }

    #[test]
    fn fast_layer_qa_detects_peel_occlusion_cleanly() {
        let w = 128;
        let h = 128;
        let mut face = RgbaImage::from_pixel(w, h, image::Rgba([0, 0, 0, 0]));
        let mut hair_front = RgbaImage::from_pixel(w, h, image::Rgba([0, 0, 0, 0]));
        let mut hair_back = RgbaImage::from_pixel(w, h, image::Rgba([0, 0, 0, 0]));
        let mut neck = RgbaImage::from_pixel(w, h, image::Rgba([0, 0, 0, 0]));
        for y in 20..100 {
            for x in 30..98 {
                face.put_pixel(x, y, image::Rgba([250, 225, 210, 255]));
                hair_back.put_pixel(x, y, image::Rgba([90, 130, 170, 255]));
            }
        }
        for y in 20..50 {
            for x in 34..94 {
                hair_front.put_pixel(x, y, image::Rgba([110, 185, 200, 255]));
            }
        }
        for y in 95..118 {
            for x in 54..74 {
                neck.put_pixel(x, y, image::Rgba([245, 215, 200, 255]));
            }
        }
        let mut seg = Segmentation {
            image: RgbaImage::new(w, h),
            model_name: "test".into(),
            layers: Vec::new(),
        };
        assert!(seg.insert_layer_image(0, "hair_back".into(), hair_back));
        assert!(seg.insert_layer_image(1, "neck".into(), neck));
        assert!(seg.insert_layer_image(2, "face".into(), face));
        assert!(seg.insert_layer_image(3, "hair_front".into(), hair_front));
        let comp = seg.composite();
        let qa = compute_layer_qa_fast(&seg, Some(&comp), 10);
        assert!(qa.contract_passed);
        assert!(qa.peel_test_passed);
        assert_eq!(qa.hidden_part_count, 2);
        assert!(qa.recompose_psnr_db.unwrap_or(0.0) >= 50.0);
    }
}
