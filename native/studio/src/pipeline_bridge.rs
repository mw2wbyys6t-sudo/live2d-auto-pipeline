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
    #[serde(default)]
    pub coverage_reference: String,
    pub recompose_psnr_db: Option<f32>,
    pub peel_test_shift_px: u32,
    pub peel_test_exposed_hole_ratio: f32,
    #[serde(default)]
    pub peel_test_left_exposed_hole_ratio: f32,
    #[serde(default)]
    pub peel_test_max_exposed_hole_ratio: f32,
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
    #[serde(default)] pub motion_review:Option<crate::motion_review::Report>,
    #[serde(default)] pub foreground:Option<crate::inference::ForegroundReview>,
    #[serde(default)] pub binding_audit:Option<BindingAudit>,
    #[serde(default)] pub dynamic_mesh_audit:Option<DynamicAudit>,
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
    #[serde(default)]
    pub mesh_issues: Vec<MeshIssue>,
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
pub struct MeshIssue {
    pub layer: String,
    pub faults: Vec<String>,
}

#[derive(Clone,Debug,Default,Serialize,Deserialize)]
#[serde(default)]
pub struct BindingAudit{
    pub available:bool,pub full_body:bool,pub missing_or_inactive:Vec<String>,
    pub weighted_vertex_count:usize,pub vertex_count:usize,
    pub chains:std::collections::BTreeMap<String,Vec<String>>,
    pub parameters_by_part:std::collections::BTreeMap<String,Vec<String>>,
    pub physics_by_part:std::collections::BTreeMap<String,Vec<String>>,
    pub completion_by_part:std::collections::BTreeMap<String,usize>,
    pub faults:Vec<serde_json::Value>,
}
#[derive(Clone,Debug,Default,Serialize,Deserialize)]
#[serde(default)]
pub struct DynamicAudit{
    pub checked_meshes:usize,pub checked_forms:usize,pub flipped_before:usize,pub flipped_after:usize,
    pub repaired_forms:usize,pub unchecked_meshes:usize,pub issues:Vec<serde_json::Value>,pub passed:bool,
}
impl BuildDeployReport {
    fn whole_character(&self) -> bool {
        !self.foreground.as_ref().is_some_and(|f| f.review_required)
            && self.binding_audit.as_ref().is_some_and(|a| a.available && a.full_body)
    }

    pub fn blockers(&self) -> Vec<&'static str> {
        let mut faults = Vec::new();
        if self.motion_review.as_ref().is_some_and(|m| !m.passed()){faults.push("实机动作复核");}
        if self.layer_qa.as_ref().is_some_and(|q|!q.contract_passed||!q.peel_test_passed){faults.push("分层覆盖或接缝");}
        if self.dynamic_mesh_audit.as_ref().is_some_and(|a|a.flipped_after>0){faults.push("动态网格翻面");}
        if self.binding_audit.as_ref().is_some_and(|a|a.available&&!a.faults.is_empty()){faults.push("部件驱动链");}
        if self.mesh_count == 0 || self.mesh_count != self.layer_count || !self.native_25d_ready
            || !self.mesh_issues.is_empty() || self.uncovered_pixels_total > 0
            || self.degenerate_triangles > 0 || self.nonmanifold_edges > 0 {
            faults.push("网格或绑定");
        }
        if !self.validation_valid { faults.push("模型校验"); }
        if !self.moc3_written || self.moc3_bytes == 0 || !self.cubism_runtime_ready {
            faults.push("Cubism 运行时");
        }
        if !self.motion3_audit.as_ref().is_some_and(|m|m.all_valid) { faults.push("动作曲线"); }
        if !self.uv_mask_probe.as_ref().is_some_and(|m|m.passed) { faults.push("贴图或引用"); }
        faults
    }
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
    pub active_revision:Option<PathBuf>,
    pub control:&'static str,
    pub full_body:bool,
    pub check_motion:bool,
    pub retryable:bool,
    pub started:Option<std::time::Instant>,
    pub last_error: Option<String>,
    pending_build: Option<(mpsc::Receiver<BuildProgress>, bool, u64)>,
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
            active_revision:None,control:"run",full_body:false,check_motion:false,retryable:false,started:None,
            last_error: None,
            pending_build: None,
            pending_diff: None,
        }
    }
}

impl PipelineBridge {
    pub fn request(&mut self, command:&'static str){
        if !self.is_building()||self.control=="cancel"||!matches!(command,"run"|"pause"|"cancel"){return;}
        if let Some(dir)=&self.active_revision {
            match workspace_store::write_json_atomic(&dir.join("control.json"),&command){
                Ok(())=>self.control=command,
                Err(e)=>self.last_error=Some(format!("未能发送任务指令，任务将保持原状态。{e}"))
            }
        }
    }
    pub fn recovery_layers(&self)->Option<PathBuf>{
        let root=self.active_revision.as_ref()?;
        let info:serde_json::Value=workspace_store::read_json(&root.join("checkpoint.json")).ok()?;
        let path=PathBuf::from(info.get("layers")?.as_str()?).join("layers.json").canonicalize().ok()?;
        if path.starts_with(root.canonicalize().ok()?)&&path.is_file(){Some(path)}else{None}
    }
    pub fn body_ok(&self)->bool{
        !self.full_body || self.last_build.as_ref().is_some_and(BuildDeployReport::whole_character)
    }
    pub fn delivery_ready(&self) -> bool {
        self.body_ok() && self.active_model3_json.is_some() && !self.is_dirty_since_build()
            && !self.is_building() && self.last_build.is_some()
    }

    pub fn draw_readiness(&self, ui: &mut egui::Ui) {
        let Some(r) = &self.last_build else { return; };
        let message = if self.is_building() { "编译中 · 下方为上一版".to_owned() }
            else if self.is_dirty_since_build() { "图层已更新 · 请重新编译".to_owned() }
            else if self.delivery_ready() { "编译检查通过".to_owned() }
            else { self.progress_label.clone() };
        ui.colored_label(if self.delivery_ready() {crate::theme::status_ok()} else {crate::theme::status_warn()},message);
        if let Some(check)=&r.motion_review{
            ui.colored_label(if check.passed(){crate::theme::status_ok()}else{crate::theme::status_warn()},check.label());
        }else{ui.weak("本次未做实机动作复核");}
        if let Some(q) = &r.layer_qa && (!q.peel_test_passed || !q.contract_passed) {
            ui.colored_label(crate::theme::status_warn(),"建议回到分层检查遮挡接缝与隐藏部件");
        }
        if let Some(q)=&r.layer_qa&&!q.peel_test_passed{
            ui.small(format!("左右移动 {} px 后，最大露底 {:.1}%。回到分层，选中头发或服装后使用「查看接缝」并局部补画。",q.peel_test_shift_px,q.peel_test_max_exposed_hole_ratio*100.));
        }
        if let Some(fg)=r.foreground.as_ref().filter(|f|f.review_required) {
            ui.colored_label(crate::theme::status_warn(), "请检查人物边界");
            ui.small(&fg.reason);
            ui.small("可继续编辑半身稿。全身模型请使用四肢完整、人物周围有留白的原图。");
        }
        if let Some(a)=&r.binding_audit{
            ui.small(format!("已加权 {}/{} 顶点   ·   {} 条驱动链",a.weighted_vertex_count,a.vertex_count,a.chains.len()));
            if !a.full_body && !r.foreground.as_ref().is_some_and(|f|f.review_required && a.missing_or_inactive.is_empty()) {
                ui.colored_label(crate::theme::status_warn(),if self.full_body{"全身验收未通过"}else{"部分身体部件未驱动"}).on_hover_text(a.missing_or_inactive.join("、"));
            }
            ui.collapsing("部件驱动关系",|ui|{
                egui::ScrollArea::vertical().id_salt("chain_list").max_height(160.).show(ui,|ui|{
                    for (part,chain) in &a.chains {
                        ui.small(format!("{}   →   {}",part,if chain.is_empty(){"独立关键形".to_owned()}else{chain.join(" → ")}))
                            .on_hover_ui(|ui|{
                                if let Some(p)=a.parameters_by_part.get(part){ui.label(format!("导出参数  {}",p.join(" · ")));}
                                if let Some(p)=a.physics_by_part.get(part){ui.label(format!("物理输出  {}",p.join(" · ")));}
                                if let Some(px)=a.completion_by_part.get(part){ui.label(format!("已核对的补画区域  {px} 像素"));}
                            });
                    }
                });
            });
        }
        if let Some(a)=&r.dynamic_mesh_audit{
            ui.small(format!("抽检 {} 个关键形 · 修正 {} 个 · 剩余翻面 {} · 未测 {} 层",a.checked_forms,a.repaired_forms,a.flipped_after,a.unchecked_meshes));
        }
        if let Some(reason)=&r.cubism_blocker { ui.colored_label(crate::theme::status_warn(),reason); }
        for error in r.validation_errors.iter().take(2) { ui.small(error); }
    }

    pub fn is_building(&self) -> bool {
        self.pending_build.is_some()
    }

    pub fn is_dirty_since_build(&self) -> bool {
        self.last_build.is_some() && self.layer_revision != self.built_revision
    }

    pub fn bump_layer_revision(&mut self) {
        self.layer_revision = self.layer_revision.wrapping_add(1);
        self.layer_qa = None;
    }

    pub fn reset_input(&mut self) {
        self.retryable=false;
        if !self.is_building(){ self.active_revision=None; }
        self.bump_layer_revision();
        self.last_build = None;
        self.preflight = None;
        self.active_layers_dir = None;
        self.active_model3_json = None;
        self.active_model_dir = None;
        self.previous_model_dir = None;
        self.last_diff = None;
        self.pending_diff = None;
        self.progress_label.clear();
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
        bindings: &crate::live_preview::Bindings,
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
        bindings.save_for(&exported, &seg)?;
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
        self.active_revision=Some(out_dir.clone());
        self.started=Some(std::time::Instant::now());
        self.retryable=false;
        self.control="run";
        self.current_step = 0;
        self.total_steps = 6;
        self.progress_label = "正在启动 Live2D 全自动生产管线…".into();

        let (tx, rx) = mpsc::channel();
        self.pending_build = Some((rx, jump_to_deploy, self.layer_revision));
        let check_motion = self.check_motion;
        let shift = self.peel_shift_px.clamp(1,64);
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
                .arg("--peel-shift").arg(shift.to_string())
                .arg("--out")
                .arg(&out_dir)
                .arg("--name")
                .arg(&character_name)
                .stdin(Stdio::null())
                .stdout(Stdio::piped())
                .stderr(Stdio::piped());

            if check_motion {cmd.arg("--check-motion");}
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

        if let Some((rx, jump, revision)) = &self.pending_build {
            jump_to_deploy = *jump;
            loop {
                match rx.try_recv() {
                    Ok(BuildProgress::Stage { step, total, label }) => {
                        self.current_step = step;
                        self.total_steps = total;
                        self.progress_label = label;
                    }
                    Ok(BuildProgress::Finished(report)) => {
                        if self.layer_revision == *revision {
                            finished_report = Some(*report);
                        } else {
                            self.last_error = Some("编译期间素材已改变，保留当前编辑，请重新编译".into());
                            self.progress_label.clear();
                        }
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
            self.retryable=finished_report.is_none()||self.control=="cancel";
            if self.control=="cancel"{
                self.last_error=None;
                self.progress_label="已停止制作，原工程未替换，可重试或恢复已完成图层".into();
                return None;
            }
        }

        let mut report = finished_report?;
        if self.check_motion && report.motion_review.is_none() {
            report.motion_review=Some(crate::motion_review::Report::missing());
        }

        let layers_path = PathBuf::from(&report.layers_dir);
        let model_dir = PathBuf::from(&report.model_dir);
        let model3 = PathBuf::from(&report.model3_json);

        let reopened_layers = if report.input_image.is_some() {
            let manifest = layers_path.join("layers.json");
            match Segmentation::reopen(&manifest) {
                Ok(seg) => Some(seg),
                Err(e) => {
                    self.last_error = Some(format!("编译后无法回读分层，已保留原工程：{e}"));
                    self.progress_label.clear();
                    return None;
                }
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
        self.previous_model_dir = self.active_model_dir.take();
        self.last_diff = None;
        self.pending_diff = None;
        self.active_layers_dir = Some(layers_path);
        self.active_model_dir = Some(model_dir);

        self.built_revision = self.layer_revision;
        self.current_step = 6;
        self.total_steps = 6;
        let mut failures = report.blockers();
        if self.full_body && !report.whole_character() {
            failures.push(if report.foreground.as_ref().is_some_and(|f| f.review_required) {
                "人物边缘需复核"
            } else { "全身绑定不完整" });
        }
        if !model3.is_file() || !report.moc3_path.as_ref().is_some_and(|p|Path::new(p).is_file()) {
            failures.push("模型文件缺失");
        }
        let ready = failures.is_empty();
        self.active_model3_json = ready.then_some(model3);
        let status = if ready { "编译通过".to_string() } else { format!("待修复 · {}", failures.join("、")) };
        self.progress_label = format!("{status} · {} 层 / {} 顶点 / 漏覆盖 {} px",
            report.layer_count, report.total_vertices, report.uncovered_pixels_total);
        self.last_build = Some(report.clone());

        Some(CompletedBuild {
            report,
            reopened_layers,
            jump_to_deploy: jump_to_deploy && ready,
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
    let short: String = slug.chars().take(48).collect();
    let parent = ws.project_dir(&format!("build_{short}"))?;
    std::fs::create_dir_all(&parent).map_err(|e|e.to_string())?;
    let version = tempfile::Builder::new().prefix("revision-").tempdir_in(parent)
        .map_err(|e|e.to_string())?;
    Ok(version.keep())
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
    if transparent_ratio<0.02&&w>2&&h>2{
        let mut rim:Vec<[u8;3]>=Vec::with_capacity(2*(w+h) as usize);
        let mut add=|x,y|{let p=image.get_pixel(x,y);rim.push([p[0],p[1],p[2]]);};
        for x in 0..w {add(x,0);add(x,h-1);}
        for y in 1..h-1{add(0,y);add(w-1,y);}
        let mut med=[0;3];
        for i in 0..3{rim.sort_unstable_by_key(|p|p[i]);med[i]=rim[rim.len()/2][i];}
        let complex=rim.iter().filter(|p|(0..3).any(|k|p[k].abs_diff(med[k])>48)).count()*10>rim.len();
        if complex{warnings.push("画面边缘有复杂背景或人物被裁切，建议先裁出完整角色或换透明底立绘，再检查分层。".into());}
    }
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
            peel_test_left_exposed_hole_ratio: 1.0,
            peel_test_max_exposed_hole_ratio: 1.0,
            issues: vec!["当前尚无图层".into()],
            ..Default::default()
        };
    }

    let mut hidden_parts = Vec::new();
    let mut visible_count = 0usize;
    let mut union_alpha = vec![false; total];
    let mut occluder_orig = vec![false; total];
    let mut support = vec![false; total];

    let is_hidden_name = |name: &str| {
        let low = name.to_ascii_lowercase();
        ["back", "后发", "neck", "颈", "耳", "inner", "口腔", "cavity", "tongue", "teeth", "under", "hidden", "隐藏"]
            .iter()
            .any(|k| low.contains(k))
            || low.split('_').any(|token| token == "ear")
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
        if !layer.visible || layer.opacity == 0 {
            continue;
        }
        visible_count += 1;
        let occluder = is_occluder_name(&layer.name);
        let ([left,top],layer_img) = seg.layer_region(layer_idx);
        let raw = layer_img.as_raw();
        let lw = layer_img.width() as usize;
        let lh = layer_img.height() as usize;
        let max_y = lh.min(h.saturating_sub(top) as usize);
        let max_x = lw.min(w.saturating_sub(left) as usize);
        for y in 0..max_y {
            let row = (y + top as usize) * w as usize + left as usize;
            let lrow = y * lw;
            for x in 0..max_x {
                let a = raw[(lrow + x) * 4 + 3];
                if u32::from(a)*u32::from(layer.opacity) > 16*255 {
                    union_alpha[row + x] = true;
                    if occluder {
                        occluder_orig[row + x] = true;
                    } else {
                        support[row + x] = true;
                    }
                }
            }
        }
    }

    let mut coverage_ratio = 1.0f32;
    let mut recompose_psnr_db = None;
    // A stack that happens to contain pixels is not an independent reference.
    let kind=seg.foreground.as_ref().and_then(|fg|fg.reference());
    let effective_src=kind.map(|_|&seg.image).or(source_image);
    let mut coverage_reference="unavailable".to_owned();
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
            coverage_reference=kind.unwrap_or("source_alpha").to_owned();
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
    let mut exposed_right = 0usize;
    let mut exposed_left = 0usize;
    for idx in 0..total {
        if occluder_orig[idx] {
            vacated += 1;
            if !support[idx] {
                // Inverse sample the moving mask within the current scanline.
                let x = idx % w as usize;
                if x < shift || !occluder_orig[idx - shift] {
                    exposed_right += 1;
                }
                if shift >= w as usize - x || !occluder_orig[idx + shift] {
                    exposed_left += 1;
                }
            }
        }
    }
    let peel_hole_ratio = exposed_right as f32 / vacated.max(1) as f32;
    let left_ratio = exposed_left as f32 / vacated.max(1) as f32;
    let worst_ratio = peel_hole_ratio.max(left_ratio);
    let peel_passed = worst_ratio <= 0.12;
    let mut issues = Vec::new();
    if coverage_ratio < 0.95 {
        issues.push(format!("图层覆盖率 {:.1}% (<95%)", coverage_ratio * 100.0));
    }
    if hidden_parts.len() < 2 {
        issues.push("隐藏补全件不足 2 个，转头时后发/颈部可能露缝".into());
    }
    if !peel_passed {
        issues.push(format!(
            "左右移 {peel_shift_px}px 最大缺口 {:.1}%",
            worst_ratio * 100.0
        ));
    }

    LayerQaReport {
        layer_count: seg.layers.len(),
        visible_layer_count: visible_count,
        hidden_part_count: hidden_parts.len(),
        hidden_parts,
        coverage_ratio,
        coverage_reference,
        recompose_psnr_db,
        peel_test_shift_px: peel_shift_px,
        peel_test_exposed_hole_ratio: peel_hole_ratio,
        peel_test_left_exposed_hole_ratio: left_ratio,
        peel_test_max_exposed_hole_ratio: worst_ratio,
        peel_test_passed: peel_passed,
        contract_passed: coverage_ratio >= 0.95 && seg.layers.len() >= 4 && union_alpha.iter().any(|a|*a),
        issues,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    #[ignore = "reads the generated report named by STUDIO_BUILD_REPORT"]
    fn generated_report_and_layers_are_deployable() {
        let file = std::env::var("STUDIO_BUILD_REPORT").unwrap();
        let report: BuildDeployReport = serde_json::from_slice(&std::fs::read(file).unwrap()).unwrap();
        let mut bridge=PipelineBridge::default();
        let (tx,rx)=mpsc::channel();
        bridge.pending_build=Some((rx,true,0));
        let expected=report.layer_count;
        tx.send(BuildProgress::Finished(Box::new(report))).unwrap();
        let complete=bridge.poll().unwrap();
        assert!(complete.jump_to_deploy, "{}",bridge.progress_label);
        assert!(bridge.delivery_ready());
        assert_eq!(complete.reopened_layers.unwrap().layers.len(),expected);
        bridge.bump_layer_revision();
        assert!(!bridge.delivery_ready());
    }

    #[test]
    fn source_boundary_and_rig_are_independent_checks() {
        let mut report=BuildDeployReport::default();
        report.binding_audit=Some(BindingAudit {available:true,full_body:true,..Default::default()});
        assert!(report.whole_character());
        report.foreground=Some(serde_json::from_str(r#"{"method":"isnet","review_required":true,"clipped_edges":["bottom"]}"#).unwrap());
        assert!(!report.whole_character());
        let mut bridge=PipelineBridge::default();
        bridge.last_build=Some(report);
        assert!(bridge.body_ok());
        bridge.full_body=true;
        assert!(!bridge.body_ok());
    }

    #[test]
    fn edited_layers_reject_inflight_result() {
        let mut bridge=PipelineBridge::default();
        let (tx,rx)=mpsc::channel();
        bridge.pending_build=Some((rx,true,bridge.layer_revision));
        bridge.bump_layer_revision();
        tx.send(BuildProgress::Finished(Box::default())).unwrap();
        assert!(bridge.poll().is_none());
        assert!(bridge.last_error.is_some());
        assert!(bridge.last_build.is_none());
    }

    #[test]
    fn gate_checks_geometry_even_after_validation() {
        let mut report=BuildDeployReport {
            layer_count:2,mesh_count:2,validation_valid:true,native_25d_ready:true,
            cubism_runtime_ready:true,moc3_written:true,moc3_bytes:50,
            motion3_audit:Some(Motion3AuditReport{all_valid:true,..Default::default()}),
            uv_mask_probe:Some(UvMaskProbeReport{passed:true,..Default::default()}),
            ..Default::default()
        };
        assert!(report.blockers().is_empty());
        report.layer_qa=Some(LayerQaReport{contract_passed:true,peel_test_passed:false,..Default::default()});
        assert!(report.blockers().contains(&"分层覆盖或接缝"));
        report.layer_qa=None;
        report.uncovered_pixels_total=2;
        assert!(!report.blockers().is_empty());
    }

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
    fn left_only_opening_is_reported_without_counting_tears_as_ears() {
        let mut seg = Segmentation {
            image: RgbaImage::new(16, 8),
            foreground: None,
            model_name: "asymmetric".into(),
            layers: Vec::new(),
                    evidence: Default::default(),
        };
        let mut rear = RgbaImage::new(16, 8);
        let mut front = rear.clone();
        for y in 0..8 {
            for x in 0..16 {
                front.put_pixel(x, y, image::Rgba([50, 90, 110, 255]));
                if x < 12 {
                    rear.put_pixel(x, y, image::Rgba([200, 180, 140, 255]));
                }
            }
        }
        assert!(seg.insert_layer_image(0, "tear_left".into(), rear));
        assert!(seg.insert_layer_image(1, "hair_front".into(), front));
        let qa = compute_layer_qa_fast(&seg, None, 4);
        assert_eq!(qa.hidden_part_count, 0);
        assert_eq!(qa.peel_test_exposed_hole_ratio, 0.0);
        assert_eq!(qa.peel_test_left_exposed_hole_ratio, 0.25);
        assert_eq!(qa.peel_test_max_exposed_hole_ratio, 0.25);
        assert!(!qa.peel_test_passed);
    }

    #[test]
    fn requested_check_cannot_be_silently_skipped_or_auto_deployed() {
        let mut bridge=PipelineBridge::default();
        bridge.check_motion=true;
        let (tx,rx)=mpsc::channel();
        bridge.pending_build=Some((rx,true,0));
        tx.send(BuildProgress::Finished(Box::default())).unwrap();
        let complete=bridge.poll().unwrap();
        assert!(complete.report.blockers().contains(&"实机动作复核"));
        assert!(!complete.jump_to_deploy);
        assert!(!bridge.delivery_ready());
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
            foreground: None,
            model_name: "test".into(),
            layers: Vec::new(),
                    evidence: Default::default(),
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
