use std::{
    collections::{BTreeMap, BTreeSet},
    io::Read,
    path::{Path, PathBuf},
    sync::mpsc,
    time::Duration,
};

use eframe::egui::{self, CornerRadius, Margin, RichText, Stroke};
use serde::{Deserialize, Serialize};
use serde_json::Value;

use crate::{Stage, api, inference::Segmentation, recent, theme};

pub const PRODUCTION_STAGES: [&str; 5] = ["analysis", "layers", "rig", "validation", "delivery"];

pub fn stage_label(stage: &str) -> &str {
    match stage {
        "analysis" => "输入检查",
        "layers" => "精细分层与补画",
        "rig" => "网格与绑定",
        "validation" => "质量检查",
        "delivery" => "交付打包",
        _ => stage,
    }
}

pub fn status_label(status: &str) -> &str {
    match status {
        "queued" => "排队中",
        "running" => "执行中",
        "paused" => "已暂停",
        "cancelled" => "已取消",
        "interrupted" => "已中断",
        "failed" => "失败",
        "budget_exceeded" => "达到预算",
        "review_required" => "待验收",
        "blocked" => "存在阻塞",
        _ => status,
    }
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
#[serde(default)]
pub struct Options {
    pub tier: String,
    pub priority: i32,
    pub max_retries: i32,
    pub time_budget_seconds: f64,
    pub compute_rate_per_hour: f64,
    pub compute_budget: f64,
}

impl Default for Options {
    fn default() -> Self {
        Self {
            tier: "standard".into(),
            priority: 0,
            max_retries: 0,
            time_budget_seconds: 0.0,
            compute_rate_per_hour: 0.0,
            compute_budget: 0.0,
        }
    }
}

impl Options {
    pub fn validate(&self) -> Result<(), String> {
        if !matches!(self.tier.as_str(), "fast" | "standard" | "professional") {
            return Err("未知质量等级".into());
        }
        if !(-100..=100).contains(&self.priority) || !(0..=3).contains(&self.max_retries) {
            return Err("优先级须为 -100..100，重试次数须为 0..3".into());
        }
        for value in [
            self.time_budget_seconds,
            self.compute_rate_per_hour,
            self.compute_budget,
        ] {
            if !value.is_finite() || value < 0.0 {
                return Err("预算与单价必须为有限非负数".into());
            }
        }
        Ok(())
    }
}

#[derive(Clone, Debug, Deserialize, Default)]
#[serde(default)]
pub struct Artifact {
    pub path: String,
    pub size: i64,
    pub sha256: String,
}

#[derive(Clone, Debug, Deserialize, Default)]
#[serde(default)]
pub struct Checkpoint {
    pub stage: String,
    pub data: Value,
    pub artifacts: Vec<Artifact>,
    pub metrics: Value,
}

#[derive(Clone, Debug, Deserialize, Default)]
#[serde(default)]
pub struct Attempt {
    pub stage: String,
    pub output: String,
    pub status: String,
    pub wall_seconds: Option<f64>,
    pub error: Option<String>,
}

#[derive(Clone, Debug, Deserialize, Default)]
#[serde(default)]
pub struct Job {
    pub id: String,
    pub name: String,
    pub status: String,
    pub stage: String,
    pub progress: i32,
    pub options: Options,
    pub created_at: String,
    pub updated_at: String,
    pub error: String,
    pub measured_seconds: f64,
    pub estimated_compute_cost: f64,
    pub qualified: bool,
    pub attempt_count: usize,
    pub checkpoints: Option<BTreeMap<String, Checkpoint>>,
    pub attempts: Option<Vec<Attempt>>,
}

fn layer_summary(data: &Value) -> Option<String> {
    let count = data.get("layer_count")?.as_u64()?;
    let mut fields = vec![format!("{count} 层")];
    match data["method"].as_str() {
        Some("anime_body_52") => fields.push("AI 部件细分".to_owned()),
        Some("manual_edit") => fields.push("手工回流".to_owned()),
        _ => {}
    }
    if let Some(lined) = data["lining_applied"].as_bool() {
        fields.push(if lined { "已加衬底" } else { "未加衬底" }.to_owned());
    }
    if let Some(ok) = data["psd_readback"].as_bool() {
        fields.push(if ok { "PSD 已回读" } else { "PSD 回读未通过" }.to_owned());
    }
    if let Some(counts) = data["completion_method_counts"].as_object() {
        for (method, value) in counts {
            let Some(n) = value.as_u64().filter(|n| *n > 0) else { continue };
            let label = match method.as_str() {
                "lama_onnx" => "LaMa",
                "sd15_inpaint" => "SD 1.5",
                "harmonic" => "调和补画",
                "telea" => "Telea",
                "cloth_extension" => "衣料延展",
                _ => method.as_str(),
            };
            fields.push(format!("{label} × {n}"));
        }
    }
    Some(fields.join("  ·  "))
}

impl Job {
    pub fn checkpoint(&self, stage: &str) -> Option<&Checkpoint> {
        self.checkpoints.as_ref()?.get(stage)
    }

    fn artifact_paths(&self) -> BTreeSet<String> {
        self.checkpoints
            .iter()
            .flat_map(|map| map.values())
            .flat_map(|checkpoint| checkpoint.artifacts.iter())
            .map(|artifact| artifact.path.clone())
            .collect()
    }

    fn report_path(&self) -> Option<String> {
        self.checkpoint("validation")?
            .data
            .get("report")?
            .as_str()
            .map(str::to_owned)
    }
}

#[derive(Clone, Debug, Deserialize, Default)]
#[serde(default)]
pub struct Summary {
    pub measured_seconds: f64,
    pub estimated_compute_cost: f64,
    pub unmeasured_attempts: usize,
    pub qualified: usize,
    pub cost_per_qualified: Option<f64>,
}

#[derive(Clone, Debug, Deserialize, Default)]
#[serde(default)]
pub struct JobList {
    pub jobs: Vec<Job>,
    pub total: usize,
    pub skipped: usize,
    pub concurrency: usize,
    pub offset: Option<usize>,
    pub summary: Option<Summary>,
}

#[derive(Clone, Debug, Deserialize, Default)]
#[serde(default)]
pub struct Rejected {
    pub index: usize,
    pub error: String,
}

#[derive(Clone, Debug, Deserialize, Default)]
#[serde(default)]
pub struct CreateResult {
    pub jobs: Vec<Job>,
    pub rejected: Vec<Rejected>,
}

#[derive(Clone, Debug, Deserialize, Default)]
#[serde(default)]
pub struct WorkCopy {
    pub id: String,
    pub layers_dir: String,
    pub image_url: Option<String>,
    pub image_path: Option<String>,
    pub name: Option<String>,
}

#[derive(Clone, Debug, Deserialize, Default)]
#[serde(default)]
struct UploadData {
    path: String,
}

#[derive(Clone, Debug, Deserialize, Default)]
#[serde(default)]
struct ManualData {
    layers_dir: String,
}

#[derive(Clone, Debug, Default)]
pub struct WorkContext {
    pub job_id: String,
    pub work_id: String,
    pub layers_dir: String,
}

pub enum Request {
    OpenWorkbench { job_id: String, work: WorkCopy },
    SwitchStage(Stage),
}

enum Event {
    List(JobList),
    Detail { job: Box<Job>, report: Option<Value> },
    Created(CreateResult),
    Job(Box<Job>),
    Work { job_id: String, work: Box<WorkCopy> },
    Adopted { job: Box<Job> },
    Downloaded { path: PathBuf, label: String },
}

enum Command {
    RefreshList,
    RefreshJob(String),
    Create,
    Control(String, String, i32),
    OpenWorkbench(String),
    AdoptLayers(String),
    Download(String, String),
}

pub struct Panel {
    pub list: Option<JobList>,
    pub selected: Option<String>,
    pub job: Option<Job>,
    pub report: Option<Value>,
    pub options: Options,
    pub sources: String,
    pub filter: String,
    pub offset: usize,
    pub notice: String,
    pub error: String,
    pending: Option<mpsc::Receiver<Result<Event, String>>>,
    pending_open: Option<Request>,
    last_refresh: f64,
    action_evidence: Option<String>,
    auto_loaded: bool,
}

impl Default for Panel {
    fn default() -> Self {
        Self {
            list: None,
            selected: None,
            job: None,
            report: None,
            options: Options::default(),
            sources: String::new(),
            filter: "all".into(),
            offset: 0,
            notice: "本地批量生产：上传本地立绘 → 排队分层/绑定/质量检查/交付。".into(),
            error: String::new(),
            pending: None,
            pending_open: None,
            last_refresh: 0.0,
            action_evidence: None,
            auto_loaded: false,
        }
    }
}

impl Panel {
    pub fn append_source_path(&mut self, path: &std::path::Path) {
        let entry = path.to_string_lossy().into_owned();
        if entry.trim().is_empty() {
            return;
        }
        let exists = self
            .sources
            .lines()
            .any(|line| line.trim() == entry.trim());
        if !exists {
            if !self.sources.is_empty() && !self.sources.ends_with('\n') {
                self.sources.push('\n');
            }
            self.sources.push_str(&entry);
            self.notice = format!("已加入批量队列源：{entry}");
        } else {
            self.notice = format!("该图片已在输入列表中：{entry}");
        }
    }

    #[allow(clippy::too_many_arguments)]
    pub fn draw_embedded(
        &mut self,
        ctx: &egui::Context,
        port: u16,
        busy: bool,
        show_left: bool,
        expert_mode: bool,
        current_image: Option<&std::path::Path>,
        trigger_action: &mut Option<crate::PathAction>,
    ) -> Option<Request> {
        self.poll(ctx);
        let now = ctx.input(|input| input.time);
        if !self.auto_loaded && self.pending.is_none() {
            self.auto_loaded = true;
            self.last_refresh = now;
            self.start(ctx, move || refresh_list(port, 0));
        } else if self.pending.is_none() && now - self.last_refresh >= 3.0 {
            self.last_refresh = now;
            if let Some(id) = self.selected.clone() {
                self.start(ctx, move || refresh_detail(port, &id));
            } else {
                let offset = self.offset;
                self.start(ctx, move || refresh_list(port, offset));
            }
        }

        let mut command: Option<Command> = None;
        let mut request: Option<Request> = self.pending_open.take();
        let pending = self.pending.is_some();
        let panel_frame = theme::floating_island_frame()
            .outer_margin(Margin::symmetric(8, 6));

        if show_left {
            crate::panel_layout::left(ctx,"production-left",panel_frame,|ui| {
                    egui::ScrollArea::vertical().show(ui, |ui| {
                        ui.horizontal(|ui| {
                            ui.label(RichText::new("批量生产工作台").size(14.0).strong());
                            if let Some(list) = &self.list {
                                theme::badge(
                                    ui,
                                    &format!("并发 {}", list.concurrency.max(1)),
                                    theme::accent_lavender(),
                                    theme::accent_lavender_bg(),
                                );
                            }
                        });
                        ui.label(
                            RichText::new("本地分层 · 遮挡补画 · 自动绑定 · 产物回读")
                                .size(11.0)
                                .color(theme::text_muted()),
                        );
                        ui.add_space(8.0);

                        theme::card_frame().show(ui, |ui| {
                            ui.label(RichText::new("输入与生产配置").size(12.5).strong());
                            ui.add_space(4.0);
                            ui.horizontal_wrapped(|ui| {
                                ui.spacing_mut().item_spacing.x = 5.0;
                                let has_current = current_image.is_some();
                                if ui
                                    .add_enabled(
                                        has_current,
                                        theme::outline_btn("+ 加入当前立绘", has_current).small(),
                                    )
                                    .on_disabled_hover_text("请先在「1 创作与分层」中打开立绘图片")
                                    .on_hover_text("一键将当前画布立绘加入下方批量队列")
                                    .clicked()
                                    && let Some(img_path) = current_image
                                {
                                    self.append_source_path(img_path);
                                }
                                if ui
                                    .add(egui::Button::new("+ 浏览添加…").small())
                                    .on_hover_text("选择本地 PNG/JPEG/WebP/SVG 加入队列（也支持直接拖入窗口）")
                                    .clicked()
                                {
                                    *trigger_action = Some(crate::PathAction::BatchAddImage);
                                }
                                if !self.sources.trim().is_empty()
                                    && ui.small_button("清空").clicked()
                                {
                                    self.sources.clear();
                                }
                            });
                            ui.add_space(4.0);
                            ui.add(
                                egui::TextEdit::multiline(&mut self.sources)
                                    .desired_rows(3)
                                    .hint_text("每行一个本地 PNG/JPEG/WebP/SVG 路径，或直接将图片拖入窗口…")
                                    .desired_width(f32::INFINITY),
                            );
                            ui.add_space(5.0);
                            ui.label(
                                RichText::new("质量档位").size(11.0).color(theme::text_secondary()),
                            );
                            ui.horizontal_wrapped(|ui| {
                                ui.spacing_mut().item_spacing.x = 4.0;
                                for (id, label, tip) in [
                                    ("fast", "快速预览", "速度优先 · 适合大批量初筛"),
                                    ("standard", "标准交付", "平衡质量与耗时 · 默认推荐"),
                                    ("professional", "专业精修", "AI 部件细分与自动补画，适合需要继续编辑的角色"),
                                ] {
                                    if theme::segmented_tab(ui, self.options.tier == id, label)
                                        .on_hover_text(tip)
                                        .clicked()
                                    {
                                        self.options.tier = id.into();
                                    }
                                }
                            });
                            ui.add_space(4.0);
                            if self.options.tier == "professional" {
                                ui.label(
                                    RichText::new("逐张处理，工作画布长边最多 1536 像素。识别出独立上衣和腰带时，会尝试增加防露缝衬底。")
                                        .size(11.5)
                                        .color(theme::text_secondary()),
                                );
                            }
                            egui::CollapsingHeader::new(
                                RichText::new("高级调度与预算上限")
                                    .size(11.0)
                                    .color(theme::text_secondary()),
                            )
                            .id_salt("production-adv-budget")
                            .default_open(expert_mode)
                            .show(ui, |ui| {
                                ui.horizontal(|ui| {
                                    ui.add(
                                        egui::DragValue::new(&mut self.options.priority)
                                            .range(-100..=100)
                                            .prefix("优先级 "),
                                    );
                                    ui.add(
                                        egui::DragValue::new(&mut self.options.max_retries)
                                            .range(0..=3)
                                            .prefix("重试 "),
                                    );
                                });
                                ui.add(
                                    egui::DragValue::new(&mut self.options.time_budget_seconds)
                                        .range(0.0..=86400.0)
                                        .prefix("时间预算(秒) "),
                                );
                                ui.add(
                                    egui::DragValue::new(&mut self.options.compute_rate_per_hour)
                                        .range(0.0..=1_000_000.0)
                                        .prefix("算力单价/小时 "),
                                );
                                ui.add(
                                    egui::DragValue::new(&mut self.options.compute_budget)
                                        .range(0.0..=1_000_000.0)
                                        .prefix("算力预算 "),
                                );
                            });
                            ui.add_space(4.0);
                            let count = parse_sources(&self.sources).len();
                            let raw = self.sources.lines().filter(|l|!l.trim().is_empty()).count();
                            ui.horizontal_wrapped(|ui| {
                                ui.label(format!("有效路径 {count} / 100"));
                                if raw > count {
                                    ui.small(format!("忽略重复或空项 {}",raw-count));
                                }
                                if ui.add_enabled(!busy && !pending && count>0,egui::Button::new("检查素材").small()).clicked() {
                                    match check_sources(&parse_sources(&self.sources)) {
                                        Ok(()) => { self.error.clear(); self.notice=format!("已检查 {count} 个文件的格式、尺寸及大小"); }
                                        Err(e) => self.error=e,
                                    }
                                }
                            });
                            let can_submit = !pending && !busy && (1..=100).contains(&count);
                            if ui
                                .add_enabled(
                                    can_submit,
                                    theme::primary_btn("提交生产任务", can_submit)
                                        .min_size(egui::vec2(ui.available_width(), 30.0)),
                                )
                                .on_disabled_hover_text("一次可提交 1–100 张不同的立绘")
                                .clicked()
                            {
                                command = Some(Command::Create);
                            }
                        });

                    if let Some(list) = &self.list
                        && let Some(summary) = &list.summary
                    {
                        ui.add_space(8.0);
                        theme::card_frame().show(ui, |ui| {
                            ui.label(RichText::new("累计生产统计").size(12.5).strong());
                            ui.label(
                                RichText::new(format!(
                                    "任务 {} · 合格 {} · 未测 {}",
                                    list.total, summary.qualified, summary.unmeasured_attempts
                                ))
                                .size(11.0)
                                .color(theme::text_secondary()),
                            );
                            ui.label(
                                RichText::new(format!(
                                    "耗时 {:.0}s · 估算成本 {:.2} · 单个合格成本 {}",
                                    summary.measured_seconds,
                                    summary.estimated_compute_cost,
                                    summary
                                        .cost_per_qualified
                                        .map(|value| format!("{value:.2}"))
                                        .unwrap_or_else(|| "—".into())
                                ))
                                .size(11.0)
                                .color(theme::text_muted()),
                            );
                        });
                    }

                    ui.add_space(10.0);
                    ui.horizontal(|ui| {
                        ui.label(RichText::new("生产队列").size(13.0).strong());
                        if let Some(list) = &self.list {
                            ui.label(
                                RichText::new(format!("{} 条", list.total))
                                    .size(11.0)
                                    .color(theme::text_muted()),
                            );
                        }
                        ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                            if ui
                                .add_enabled(!pending, egui::Button::new("刷新").small())
                                .clicked()
                            {
                                command = Some(Command::RefreshList);
                            }
                        });
                    });
                    egui::ComboBox::from_id_salt("production-filter")
                        .selected_text(if self.filter == "all" {
                            "全部状态"
                        } else {
                            status_label(&self.filter)
                        })
                        .show_ui(ui, |ui| {
                            ui.selectable_value(&mut self.filter, "all".into(), "全部状态");
                            for status in [
                                "queued",
                                "running",
                                "paused",
                                "review_required",
                                "blocked",
                                "failed",
                                "interrupted",
                                "cancelled",
                                "budget_exceeded",
                            ] {
                                ui.selectable_value(
                                    &mut self.filter,
                                    status.into(),
                                    status_label(status),
                                );
                            }
                        });
                    ui.add_space(4.0);
                    if let Some(list) = &self.list {
                        let visible: Vec<&Job> = list
                            .jobs
                            .iter()
                            .filter(|job| self.filter == "all" || job.status == self.filter)
                            .collect();
                        if visible.is_empty() {
                            ui.label(
                                RichText::new("当前筛选下没有任务。")
                                    .size(11.5)
                                    .color(theme::text_muted()),
                            );
                        }
                        egui::ScrollArea::vertical()
                            .id_salt("production-queue")
                            .max_height(280.0)
                            .show(ui, |ui| {
                                for job in visible {
                                    let active = self.selected.as_deref() == Some(job.id.as_str());
                                    let label = format!(
                                        "{} · {} · {}%",
                                        job.name,
                                        status_label(&job.status),
                                        job.progress
                                    );
                                    let resp = ui.add(
                                        egui::Button::new(RichText::new(label).size(11.5))
                                            .selected(active)
                                            .min_size(egui::vec2(ui.available_width(), 24.0)),
                                    );
                                    if resp.clicked() {
                                        command = Some(Command::RefreshJob(job.id.clone()));
                                    }
                                }
                            });
                        if list.total > 100 {
                            ui.horizontal(|ui| {
                                if ui
                                    .add_enabled(
                                        self.offset >= 100 && !pending,
                                        egui::Button::new("上一页").small(),
                                    )
                                    .clicked()
                                {
                                    self.offset -= 100;
                                    command = Some(Command::RefreshList);
                                }
                                ui.label(
                                    RichText::new(format!(
                                        "{} / {}",
                                        self.offset / 100 + 1,
                                        list.total.div_ceil(100)
                                    ))
                                    .size(11.0)
                                    .color(theme::text_muted()),
                                );
                                if ui
                                    .add_enabled(
                                        self.offset + 100 < list.total && !pending,
                                        egui::Button::new("下一页").small(),
                                    )
                                    .clicked()
                                {
                                    self.offset += 100;
                                    command = Some(Command::RefreshList);
                                }
                            });
                        }
                    } else if pending {
                        ui.horizontal(|ui| {
                            ui.spinner();
                            ui.label(RichText::new("正在读取生产队列…").size(11.5));
                        });
                    } else if self.error.is_empty() {
                        ui.label(
                            RichText::new("队列尚未加载，点击「刷新」同步本机核心引擎任务。")
                                .size(11.0)
                                .color(theme::text_muted()),
                        );
                    }

                    if !self.notice.is_empty() {
                        ui.add_space(6.0);
                        ui.label(
                            RichText::new(&self.notice)
                                .size(11.0)
                                .color(theme::text_muted()),
                        );
                    }
                    if !self.error.is_empty() {
                        ui.add_space(6.0);
                        ui.label(
                            RichText::new(&self.error)
                                .size(11.0)
                                .color(theme::status_err()),
                        );
                    }
                    });
                });
        }

        egui::CentralPanel::default()
            .frame(egui::Frame::new().fill(theme::bg_canvas()).inner_margin(Margin::same(12)))
            .show(ctx, |ui| {
                if let Some(job) = self.job.clone() {
                    egui::ScrollArea::vertical().show(ui, |ui| {
                        ui.horizontal_wrapped(|ui| {
                            ui.label(RichText::new(&job.name).size(16.0).strong());
                            theme::badge(
                                ui,
                                status_label(&job.status),
                                if job.qualified {
                                    theme::status_ok()
                                } else {
                                    theme::accent_lavender()
                                },
                                if job.qualified {
                                    theme::status_ok_bg()
                                } else {
                                    theme::accent_lavender_bg()
                                },
                            );
                            ui.label(
                                RichText::new(&job.id)
                                    .monospace()
                                    .size(11.0)
                                    .color(theme::text_muted()),
                            );
                        });
                        ui.label(
                            RichText::new(format!(
                                "当前阶段：{} · 进度 {}% · 已测耗时 {:.1}s",
                                stage_label(&job.stage),
                                job.progress,
                                job.measured_seconds
                            ))
                            .size(11.5)
                            .color(theme::text_secondary()),
                        );
                        ui.add(egui::ProgressBar::new(job.progress.clamp(0, 100) as f32 / 100.0).show_percentage());
                        if let Some(cp) = job.checkpoint("layers")
                            && let Some(summary) = layer_summary(&cp.data)
                        {
                            ui.add_space(4.0);
                            ui.label(RichText::new(summary).size(12.0).color(theme::accent_cyan()));
                            if cp.data["review_required"].as_bool() == Some(true) {
                                ui.label(RichText::new("补画待复核，请在工作台检查遮挡边缘和纹理。")
                                    .size(11.5).color(theme::status_warn()));
                            }
                        }
                        if !job.error.is_empty() {
                            ui.label(RichText::new(&job.error).size(11.5).color(theme::status_err()));
                        }

                        ui.add_space(6.0);
                        ui.horizontal_wrapped(|ui| {
                            let active = matches!(job.status.as_str(), "queued" | "running");
                            let paused = matches!(
                                job.status.as_str(),
                                "paused" | "interrupted" | "failed" | "budget_exceeded" | "cancelled"
                            );
                            if ui
                                .add_enabled(
                                    !pending && matches!(job.status.as_str(), "queued" | "running"),
                                    egui::Button::new("暂停"),
                                )
                                .clicked()
                            {
                                command = Some(Command::Control(
                                    job.id.clone(),
                                    "pause".into(),
                                    0,
                                ));
                            }
                            if ui
                                .add_enabled(!pending && paused, egui::Button::new("继续/重试"))
                                .clicked()
                            {
                                command = Some(Command::Control(
                                    job.id.clone(),
                                    "resume".into(),
                                    0,
                                ));
                            }
                            if ui
                                .add_enabled(
                                    !pending
                                        && matches!(
                                            job.status.as_str(),
                                            "queued" | "running" | "paused" | "interrupted"
                                        ),
                                    egui::Button::new("取消"),
                                )
                                .clicked()
                            {
                                command = Some(Command::Control(
                                    job.id.clone(),
                                    "cancel".into(),
                                    0,
                                ));
                            }
                            if ui
                                .add_enabled(
                                    !pending,
                                    egui::Button::new(format!(
                                        "提高优先级 → {}",
                                        (job.options.priority + 10).min(100)
                                    )),
                                )
                                .clicked()
                            {
                                command = Some(Command::Control(
                                    job.id.clone(),
                                    "priority".into(),
                                    (job.options.priority + 10).min(100),
                                ));
                            }
                            ui.separator();
                            let can_adopt = !pending && job.checkpoint("layers").is_some();
                            if ui
                                .add_enabled(
                                    can_adopt,
                                    theme::outline_btn("在图层阶段打开副本", can_adopt),
                                )
                                .on_hover_text("把生产检查点复制到工作台进行手工精修")
                                .clicked()
                            {
                                command = Some(Command::OpenWorkbench(job.id.clone()));
                            }
                            if ui
                                .add_enabled(
                                    !pending
                                        && !active
                                        && matches!(
                                            job.status.as_str(),
                                            "paused"
                                                | "review_required"
                                                | "blocked"
                                                | "failed"
                                                | "interrupted"
                                                | "cancelled"
                                                | "budget_exceeded"
                                        )
                                        && job.checkpoint("layers").is_some(),
                                    egui::Button::new("采用工作台精修并重跑"),
                                )
                                .on_hover_text("保存最新手工图层版本，从图层导出开始重新绑定与检查")
                                .clicked()
                            {
                                command = Some(Command::AdoptLayers(job.id.clone()));
                            }
                        });

                        ui.add_space(8.0);
                        theme::card_frame().show(ui, |ui| {
                            ui.label(RichText::new("阶段检查点").size(12.5).strong());
                            for (index, stage) in PRODUCTION_STAGES.iter().enumerate() {
                                let done = job.checkpoint(stage).is_some();
                                ui.horizontal(|ui| {
                                    ui.label(
                                        RichText::new(if done { "✓" } else { "○" })
                                            .color(if done {
                                                theme::status_ok()
                                            } else {
                                                theme::text_muted()
                                            }),
                                    );
                                    ui.label(
                                        RichText::new(format!("{}. {}", index + 1, stage_label(stage)))
                                            .size(11.5),
                                    );
                                    ui.with_layout(
                                        egui::Layout::right_to_left(egui::Align::Center),
                                        |ui| {
                                            if ui
                                                .add_enabled(
                                                    !pending
                                                        && !matches!(
                                                            job.status.as_str(),
                                                            "queued" | "running"
                                                        ),
                                                    egui::Button::new("从此重建").small(),
                                                )
                                                .on_hover_text("保留旧文件，从该阶段重新生产并清空下游检查点")
                                                .clicked()
                                            {
                                                command = Some(Command::Control(
                                                    job.id.clone(),
                                                    "rebuild".into(),
                                                    index as i32,
                                                ));
                                            }
                                        },
                                    );
                                });
                            }
                        });

                        if let Some(report) = &self.report {
                            ui.add_space(8.0);
                            draw_report(
                                ui,
                                report,
                                &job,
                                &mut self.action_evidence,
                                &mut command,
                            );
                        }

                        ui.add_space(8.0);
                        theme::card_frame().show(ui, |ui| {
                            ui.label(RichText::new("产物下载（已提交产物）").size(12.5).strong());
                            let artifacts: Vec<&Artifact> = job
                                .checkpoints
                                .iter()
                                .flat_map(|map| map.values())
                                .flat_map(|checkpoint| checkpoint.artifacts.iter())
                                .collect();
                            if artifacts.is_empty() {
                                ui.label(
                                    RichText::new("尚无已提交产物。")
                                        .size(11.5)
                                        .color(theme::text_muted()),
                                );
                            }
                            for artifact in artifacts {
                                ui.horizontal(|ui| {
                                    ui.label(
                                        RichText::new(format!(
                                            "{} · {} KB",
                                            artifact.path,
                                            artifact.size.max(0) / 1024
                                        ))
                                        .size(11.0)
                                        .color(theme::text_secondary()),
                                    );
                                    if ui
                                        .add_enabled(!pending, egui::Button::new("下载").small())
                                        .clicked()
                                    {
                                        command = Some(Command::Download(
                                            job.id.clone(),
                                            artifact.path.clone(),
                                        ));
                                    }
                                });
                            }
                        });

                        if let Some(attempts) =
                            job.attempts.as_ref().filter(|items| !items.is_empty())
                        {
                            ui.add_space(8.0);
                            egui::CollapsingHeader::new(format!("执行记录（{}）", attempts.len()))
                                .default_open(false)
                                .show(ui, |ui| {
                                    for attempt in attempts {
                                        ui.label(
                                            RichText::new(format!(
                                                "{} · {} · {}s {}",
                                                stage_label(&attempt.stage),
                                                attempt.status,
                                                attempt
                                                    .wall_seconds
                                                    .map(|value| format!("{value:.1}"))
                                                    .unwrap_or_else(|| "—".into()),
                                                attempt.error.clone().unwrap_or_default()
                                            ))
                                            .size(11.0)
                                            .color(theme::text_muted()),
                                        );
                                    }
                                });
                        }
                    });
                } else {
                    let avail_h = ui.available_height();
                    ui.add_space((avail_h * 0.14).max(20.0));
                    let card_max_w = (ui.available_width() - 32.0).clamp(360.0, 680.0);
                    ui.vertical_centered(|ui| {
                        ui.allocate_ui_with_layout(
                            egui::vec2(card_max_w, 0.0),
                            egui::Layout::top_down(egui::Align::Center),
                            |ui| {
                                theme::elevated_card_frame(theme::bg_card()).show(ui, |ui| {
                                    ui.set_width((card_max_w - 28.0).max(320.0));
                                    ui.vertical_centered(|ui| {
                                        theme::badge(
                                            ui,
                                            "LOCAL BATCH PIPELINE",
                                            theme::accent_lavender(),
                                            theme::accent_lavender_bg(),
                                        );
                                        ui.add_space(6.0);
                                        ui.label(RichText::new("批量生产工作台").size(19.0).strong());
                                        ui.add_space(4.0);
                                        ui.label(
                                            RichText::new(
                                                "在左侧填写本地立绘路径并提交任务，由本机 Go/Python 核心侧车按预算与质量门禁排队执行。",
                                            )
                                            .size(12.0)
                                            .color(theme::text_secondary()),
                                        );
                                        ui.add_space(14.0);
                                        let steps = [
                                            ("1", "输入检查", "尺寸/透明/格式"),
                                            ("2", "分层补画", "52槽位+隐藏件"),
                                            ("3", "网格绑定", "Warp/权重/骨架"),
                                            ("4", "质量门禁", "翻转/穿帮检查"),
                                            ("5", "交付打包", "PSD+IR+清单"),
                                        ];
                                        ui.columns(5, |cols| {
                                            for (col, (num, title, desc)) in cols.iter_mut().zip(steps) {
                                                egui::Frame::new()
                                                    .fill(theme::bg_elevated())
                                                    .stroke(Stroke::new(1.0_f32, theme::border_subtle()))
                                                    .corner_radius(CornerRadius::same(8))
                                                    .inner_margin(Margin::symmetric(6, 10))
                                                    .show(col, |ui| {
                                                        ui.set_min_width(ui.available_width());
                                                        ui.vertical_centered(|ui| {
                                                            theme::badge(
                                                                ui,
                                                                num,
                                                                theme::accent_coral(),
                                                                theme::badge_coral_bg(),
                                                            );
                                                            ui.add_space(4.0);
                                                            ui.label(
                                                                RichText::new(title)
                                                                    .size(11.5)
                                                                    .strong()
                                                                    .color(theme::text_primary()),
                                                            );
                                                            ui.label(
                                                                RichText::new(desc)
                                                                    .size(9.5)
                                                                    .color(theme::text_muted()),
                                                            );
                                                        });
                                                    });
                                            }
                                        });
                                        ui.add_space(12.0);
                                        ui.label(
                                            RichText::new(if self.error.is_empty() {
                                                "提交任务后，此处将实时显示阶段进度、产物列表与执行耗时。"
                                            } else {
                                                "当前核心计算侧车离线。单张角色仍可在「1 创作」「2 绑定」「3 动画」「5 桌宠」纯离线模式完整运行。"
                                            })
                                            .size(11.0)
                                            .color(theme::text_muted()),
                                        );
                                        ui.add_space(8.0);
                                        if ui.button("查看当前分层画布").clicked() {
                                            request = Some(Request::SwitchStage(Stage::Create));
                                        }
                                    });
                                });
                            },
                        );
                    });
                }
            });

        if let Some(command) = command {
            match &command {
                Command::RefreshList => {
                    let offset = self.offset;
                    self.start(ctx, move || refresh_list(port, offset));
                }
                Command::RefreshJob(id) => {
                    let id = id.clone();
                    self.selected = Some(id.clone());
                    self.job = None;
                    self.report = None;
                    self.start(ctx, move || refresh_detail(port, &id));
                }
                Command::Create => {
                    let paths = parse_sources(&self.sources);
                    let options = self.options.clone();
                    if let Err(error) = options.validate() {
                        self.error = error;
                    } else if paths.is_empty() {
                        self.error = "请填写至少一个本地图片路径".into();
                    } else {
                        self.error.clear();
                        self.start(ctx, move || {
                            create_jobs(port, &paths, &options).map(Event::Created)
                        });
                    }
                }
                Command::Control(id, action, value) => {
                    let (id, action, value) = (id.clone(), action.clone(), *value);
                    self.start(ctx, move || {
                        control_job(port, &id, &action, value).map(|job| Event::Job(Box::new(job)))
                    });
                }
                Command::OpenWorkbench(id) => {
                    let id = id.clone();
                    self.start(ctx, move || {
                        let work = workbench(port, &id)?;
                        Ok(Event::Work {
                            job_id: id,
                            work: Box::new(work),
                        })
                    });
                }
                Command::AdoptLayers(id) => {
                    let id = id.clone();
                    self.start(ctx, move || {
                        let work = workbench(port, &id)?;
                        let job = adopt_layers(port, &id, &work.id, &work.layers_dir)?;
                        Ok(Event::Adopted { job: Box::new(job) })
                    });
                }
                Command::Download(id, path) => {
                    let (id, path) = (id.clone(), path.clone());
                    self.start(ctx, move || {
                        let saved = download_artifact(port, &id, &path)?;
                        Ok(Event::Downloaded {
                            path: saved,
                            label: path,
                        })
                    });
                }
            }
        }
        request
    }

    fn start<F>(&mut self, ctx: &egui::Context, work: F)
    where
        F: FnOnce() -> Result<Event, String> + Send + 'static,
    {
        let (tx, rx) = mpsc::channel();
        self.pending = Some(rx);
        let ctx = ctx.clone();
        std::thread::spawn(move || {
            let _ = tx.send(work());
            ctx.request_repaint();
        });
    }

    fn poll(&mut self, _ctx: &egui::Context) {
        let Some(rx) = &self.pending else { return };
        match rx.try_recv() {
            Ok(Ok(event)) => {
                self.pending = None;
                self.handle_event(event);
            }
            Ok(Err(error)) => {
                self.pending = None;
                let lower = error.to_ascii_lowercase();
                if lower.contains("connection refused")
                    || lower.contains("10061")
                    || lower.contains("os error 111")
                {
                    self.error = "本机核心计算引擎未启动（:8080 离线）。请先启动核心侧车，或切换至「1 创作与分层」「2 绑定与网格」「5 桌宠中心」离线使用。".into();
                } else {
                    self.error = error;
                }
            }
            Err(mpsc::TryRecvError::Disconnected) => {
                self.pending = None;
                self.error = "生产请求线程提前退出".into();
            }
            Err(mpsc::TryRecvError::Empty) => {}
        }
    }

    fn handle_event(&mut self, event: Event) {
        match event {
            Event::List(list) => {
                self.list = Some(list);
                self.error.clear();
            }
            Event::Detail { job, report } => {
                self.selected = Some(job.id.clone());
                self.job = Some(*job);
                self.report = report;
                self.error.clear();
            }
            Event::Created(result) => {
                let accepted = result.jobs.len();
                let rejected = result.rejected.len();
                let mut message = format!("已提交 {accepted} 个生产任务。");
                if let Some(first) = result.jobs.first() {
                    self.selected = Some(first.id.clone());
                    self.job = Some(first.clone());
                }
                if rejected > 0 {
                    message.push_str(&format!(" {rejected} 项未成功："));
                    for item in &result.rejected {
                        message.push_str(&format!("第 {} 个 {}；", item.index + 1, item.error));
                    }
                }
                self.notice = message;
                self.last_refresh = 0.0;
            }
            Event::Job(job) => {
                self.job = Some(*job);
                self.last_refresh = 0.0;
            }
            Event::Work { job_id, work } => {
                self.notice = format!(
                    "已准备工作台副本 {}（图层目录 {}）。",
                    work.id, work.layers_dir
                );
                self.pending_open = Some(Request::OpenWorkbench {
                    job_id,
                    work: *work,
                });
            }
            Event::Adopted { job } => {
                self.job = Some(*job);
                self.notice = "已采用手工图层版本，任务将从图层阶段重新排队。".into();
                self.action_evidence = None;
                self.last_refresh = 0.0;
            }
            Event::Downloaded { path, label } => {
                self.notice = format!("已下载 {label} → {}", path.display());
                self.error.clear();
            }
        }
    }
}

fn draw_report(
    ui: &mut egui::Ui,
    report: &Value,
    job: &Job,
    action_evidence: &mut Option<String>,
    command: &mut Option<Command>,
) {
    let (check_count, issue_count, action_count) = summarize_report(report);
    theme::card_frame().show(ui, |ui| {
        ui.label(
            RichText::new(format!(
                "质量报告与动作证据（检查 {check_count} · 问题 {issue_count} · 动作 {action_count}）"
            ))
            .size(12.5)
            .strong(),
        );
        let checks = report.get("checks").and_then(Value::as_array);
        if let Some(checks) = checks
            && !checks.is_empty()
        {
            ui.add_space(3.0);
            ui.label(RichText::new("产物检查").size(11.5).color(theme::text_muted()));
            for check in checks {
                let id = check.get("id").and_then(Value::as_str).unwrap_or("check");
                let status = check.get("status").and_then(Value::as_str).unwrap_or("");
                let passed = status == "passed";
                ui.horizontal(|ui| {
                    ui.label(RichText::new(id).size(11.0).color(theme::text_secondary()));
                    ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                        ui.label(
                            RichText::new(if passed { "通过" } else { "未通过" })
                                .size(11.0)
                                .color(if passed {
                                    theme::status_ok()
                                } else {
                                    theme::status_err()
                                }),
                        );
                    });
                });
            }
        }
        let issues = report.get("issues").and_then(Value::as_array);
        if let Some(issues) = issues
            && !issues.is_empty()
        {
            ui.add_space(4.0);
            ui.label(
                RichText::new(format!("需要处理的区域 · {}", issues.len()))
                    .size(11.5)
                    .color(theme::status_warn()),
            );
            for issue in issues {
                let title = format!(
                    "{} · {}",
                    issue.get("severity").and_then(Value::as_str).unwrap_or("复核"),
                    issue
                        .get("part")
                        .or_else(|| issue.get("id"))
                        .and_then(Value::as_str)
                        .unwrap_or("issue")
                );
                ui.collapsing(title, |ui| {
                    let detail = issue.get("detail").cloned().unwrap_or(Value::Null);
                    ui.add(
                        egui::Label::new(
                            RichText::new(
                                serde_json::to_string_pretty(&detail)
                                    .unwrap_or_else(|_| detail.to_string()),
                            )
                            .monospace()
                            .size(10.5)
                            .color(theme::text_muted()),
                        )
                        .wrap(),
                    );
                });
            }
        }
        let actions = report.get("actions").and_then(Value::as_array);
        if let Some(actions) = actions
            && !actions.is_empty()
        {
            ui.add_space(4.0);
            ui.label(
                RichText::new(format!("动态验收动作集 · {} 项", actions.len()))
                    .size(11.5)
                    .color(theme::text_muted()),
            );
            let available = job.artifact_paths();
            let report_dir = job
                .report_path()
                .and_then(|path| path.rsplit_once('/').map(|(dir, _)| format!("{dir}/")))
                .unwrap_or_default();
            for action in actions {
                let id = action.get("id").and_then(Value::as_str).unwrap_or("action");
                let status = action.get("status").and_then(Value::as_str).unwrap_or("");
                let selected = action_evidence.as_deref() == Some(id);
                if ui
                    .selectable_label(selected, format!("{id} · {status}"))
                    .clicked()
                {
                    *action_evidence = Some(id.to_owned());
                }
                if selected {
                    if let Some(missing) = action
                        .get("missing_parameters")
                        .and_then(Value::as_array)
                        .filter(|items| !items.is_empty())
                    {
                        ui.label(
                            RichText::new(format!("模型缺少参数：{:?}", missing))
                                .size(10.5)
                                .color(theme::status_warn()),
                        );
                    }
                    if let Some(remaining) = action.get("remaining").and_then(Value::as_array) {
                        for item in remaining {
                            if let Some(text) = item.as_str() {
                                ui.label(
                                    RichText::new(text).size(10.5).color(theme::text_muted()),
                                );
                            }
                        }
                    }
                    if let Some(evidence) = action.get("evidence").and_then(Value::as_array) {
                        for path in evidence.iter().filter_map(Value::as_str) {
                            let full = format!("{report_dir}{path}");
                            let allowed = !path.starts_with('/')
                                && !path.contains('\\')
                                && path
                                    .split('/')
                                    .all(|part| !part.is_empty() && part != "." && part != "..")
                                && available.contains(&full);
                            if allowed
                                && ui
                                    .add_enabled(
                                        true,
                                        egui::Button::new(format!("下载证据 · {path}")).small(),
                                    )
                                    .clicked()
                            {
                                *command = Some(Command::Download(job.id.clone(), full.clone()));
                            }
                        }
                    }
                }
            }
        }
    });
}

fn parse_sources(text: &str) -> Vec<PathBuf> {
    let mut seen = std::collections::HashSet::new();
    text.lines()
        .map(|line|line.trim().trim_matches('"').trim())
        .filter(|line| !line.is_empty())
        .filter(|line|seen.insert(if cfg!(windows){line.to_ascii_lowercase()}else{line.to_string()}))
        .map(PathBuf::from)
        .collect()
}

fn refresh_list(port: u16, offset: usize) -> Result<Event, String> {
    Ok(Event::List(list_jobs(port, offset, 100)?))
}

fn refresh_detail(port: u16, id: &str) -> Result<Event, String> {
    let job = get_job(port, id)?;
    let report = match job.report_path() {
        Some(path) => fetch_report(port, id, &path).ok(),
        None => None,
    };
    Ok(Event::Detail {
        job: Box::new(job),
        report,
    })
}

pub fn list_jobs(port: u16, offset: usize, limit: usize) -> Result<JobList, String> {
    api::get_json(
        port,
        &format!("/api/production/jobs?limit={limit}&offset={offset}"),
        Duration::from_secs(20),
    )
}

pub fn get_job(port: u16, id: &str) -> Result<Job, String> {
    if !valid_id(id) {
        return Err("生产任务 ID 无效".into());
    }
    api::get_json(
        port,
        &format!("/api/production/jobs/{id}"),
        Duration::from_secs(20),
    )
}

fn valid_id(id: &str) -> bool {
    !id.is_empty()
        && id.len() <= 80
        && id
            .bytes()
            .all(|ch| ch.is_ascii_alphanumeric() || ch == b'_' || ch == b'-')
}

fn fetch_report(port: u16, id: &str, relative: &str) -> Result<Value, String> {
    if !valid_artifact_path(relative) {
        return Err("质量报告路径无效".into());
    }
    let response = api::agent(Duration::from_secs(30))
        .get(artifact_url(port, id, relative))
        .call()
        .map_err(|error| error.to_string())?;
    if !response.status().is_success() {
        return Err(format!("质量报告读取失败：HTTP {}", response.status()));
    }
    let mut body = Vec::new();
    response
        .into_body()
        .as_reader()
        .take(16 * 1024 * 1024 + 1)
        .read_to_end(&mut body)
        .map_err(|error| error.to_string())?;
    if body.len() > 16 * 1024 * 1024 {
        return Err("质量报告超过 16 MiB 上限".into());
    }
    serde_json::from_slice(&body).map_err(|error| format!("质量报告 JSON 无效：{error}"))
}

fn check_sources(paths:&[PathBuf])->Result<(),String>{
    if !(1..=100).contains(&paths.len()){return Err("一次可提交 1–100 张图片".into());}
    let mut failures=Vec::new();
    for path in paths {
        if let Err(error)=check_source(path){failures.push(format!("{} · {error}",path.display()));}
    }
    if failures.is_empty(){Ok(())}else{Err(format!("{} 个文件未通过检查，未提交。{}",failures.len(),failures.into_iter().take(3).collect::<Vec<_>>().join(" / ")))}
}

fn check_source(path:&Path)->Result<(),String>{
    let meta = std::fs::metadata(path).map_err(|error| format!("无法读取 {}：{error}", path.display()))?;
    if !meta.is_file() || meta.len() > 64 * 1024 * 1024 {
        return Err("必须是最多 64 MiB 的普通图片文件".into());
    }
    let extension = path
        .extension()
        .and_then(|value| value.to_str())
        .map(str::to_ascii_lowercase)
        .unwrap_or_default();
    if !matches!(extension.as_str(), "png" | "jpg" | "jpeg" | "webp" | "svg") {
        return Err("只接受 PNG、JPEG、WebP 或 SVG 图片".into());
    }
    let (w,h)=if crate::inference::vector::is_svg(path) {
        let source=crate::inference::vector::prepare(path).map_err(|e|e.to_string())?;
        image::ImageReader::with_format(std::io::Cursor::new(&source.png),image::ImageFormat::Png)
            .into_dimensions().map_err(|e|e.to_string())?
    } else {image::image_dimensions(path).map_err(|_|"无法读取图片尺寸".to_owned())?};
    if w.min(h)<64 || u64::from(w)*u64::from(h)>16_777_216 {
        return Err(format!("尺寸 {w}×{h}，短边需至少 64 px，总像素不超过 16777216"));
    }
    Ok(())
}

pub fn upload_source(port: u16, path: &Path) -> Result<String, String> {
    check_source(path)?;
    // Keep the local service's PNG-only upload contract. Static author
    // paths travel in a bounded, independently validated PNG text chunk.
    let transport;
    let path=if crate::inference::vector::is_svg(path) {
        let source=crate::inference::vector::prepare(path).map_err(|e|e.to_string())?;
        transport=tempfile::Builder::new().suffix(".png").tempfile().map_err(|e|e.to_string())?;
        std::fs::write(transport.path(),&source.png).map_err(|e|e.to_string())?;
        transport.path()
    }else{path};
    let form = ureq::unversioned::multipart::Form::new()
        .file("file", path)
        .map_err(|error| error.to_string())?;
    let response = api::agent(Duration::from_secs(120))
        .post(format!("http://127.0.0.1:{port}/api/upload"))
        .send(form)
        .map_err(|error| error.to_string())?;
    let data: UploadData = api::decode_envelope(response)?;
    if data.path.is_empty() {
        return Err("上传成功但服务未返回图片路径".into());
    }
    Ok(data.path)
}

pub fn create_jobs(port: u16, paths: &[PathBuf], options: &Options) -> Result<CreateResult, String> {
    options.validate()?;
    if paths.is_empty() || paths.len() > 100 {
        return Err("一次可提交 1 到 100 张图片".into());
    }
    check_sources(paths)?;
    let mut sources = Vec::with_capacity(paths.len());
    for path in paths {
        sources.push(upload_source(port, path)?);
    }
    let body = serde_json::json!({"sources": sources, "options": options});
    api::post_json(
        port,
        "/api/production/jobs",
        &body,
        Duration::from_secs(60),
    )
}

pub fn control_job(port: u16, id: &str, action: &str, value: i32) -> Result<Job, String> {
    if !valid_id(id) {
        return Err("生产任务 ID 无效".into());
    }
    if !matches!(
        action,
        "pause" | "cancel" | "resume" | "retry" | "priority" | "rebuild"
    ) {
        return Err("未知生产任务操作".into());
    }
    let body = serde_json::json!({"action": action, "value": value});
    api::post_json(
        port,
        &format!("/api/production/jobs/{id}/control"),
        &body,
        Duration::from_secs(30),
    )
}

pub fn workbench(port: u16, id: &str) -> Result<WorkCopy, String> {
    if !valid_id(id) {
        return Err("生产任务 ID 无效".into());
    }
    let body = serde_json::json!({});
    api::post_json(
        port,
        &format!("/api/production/jobs/{id}/workbench"),
        &body,
        Duration::from_secs(120),
    )
}

pub fn adopt_layers(
    port: u16,
    job_id: &str,
    work_id: &str,
    layers_dir: &str,
) -> Result<Job, String> {
    if !valid_id(job_id) || !valid_id(work_id) || layers_dir.is_empty() {
        return Err("回流参数无效".into());
    }
    let body = serde_json::json!({"work_id": work_id, "layers_dir": layers_dir});
    api::post_json(
        port,
        &format!("/api/production/jobs/{job_id}/adopt-layers"),
        &body,
        Duration::from_secs(120),
    )
}

pub fn save_manual_layers(
    port: u16,
    work: &WorkContext,
    segmentation: &Segmentation,
) -> Result<String, String> {
    if !valid_id(&work.work_id) || work.layers_dir.is_empty() {
        return Err("工作台上下文无效".into());
    }
    let (width, height) = segmentation.image.dimensions();
    if width == 0 || height == 0 || u64::from(width) * u64::from(height) > 16_777_216 {
        return Err("画布尺寸超出限制".into());
    }
    let mut layers = Vec::with_capacity(segmentation.layers.len());
    for (index, layer) in segmentation.layers.iter().enumerate() {
        let png = api::png_data_url(&segmentation.layer_image(index))?;
        layers.push(serde_json::json!({
            "name": layer.name,
            "png": png,
            "visible": layer.visible,
            "opacity": f64::from(layer.opacity) / 255.0,
        }));
    }
    let body = serde_json::json!({
        "work_id": work.work_id,
        "layers_dir": work.layers_dir,
        "canvas_width": width,
        "canvas_height": height,
        "note": "native studio manual edit",
        "layers": layers,
    });
    let data: ManualData = api::post_json(
        port,
        "/api/layers/manual",
        &body,
        Duration::from_secs(180),
    )?;
    if data.layers_dir.is_empty() {
        return Err("手工图层保存成功但未返回新目录".into());
    }
    Ok(data.layers_dir)
}

pub fn artifact_url(port: u16, job_id: &str, relative: &str) -> String {
    let encoded = relative
        .split('/')
        .map(|segment| {
            let mut result = String::new();
            for byte in segment.bytes() {
                if byte.is_ascii_alphanumeric() || matches!(byte, b'-' | b'_' | b'.' | b'~') {
                    result.push(byte as char);
                } else {
                    result.push_str(&format!("%{byte:02X}"));
                }
            }
            result
        })
        .collect::<Vec<_>>()
        .join("/");
    format!("http://127.0.0.1:{port}/api/production/jobs/{job_id}/artifacts/{encoded}")
}

fn valid_artifact_path(relative: &str) -> bool {
    !relative.is_empty()
        && !relative.starts_with('/')
        && !relative.contains('\\')
        && !relative.contains('\0')
        && relative
            .split('/')
            .all(|part| !part.is_empty() && part != "." && part != "..")
}

pub fn download_artifact(port: u16, job_id: &str, relative: &str) -> Result<PathBuf, String> {
    if !valid_id(job_id) || !valid_artifact_path(relative) {
        return Err("产物路径无效".into());
    }
    let filename = relative.rsplit('/').next().unwrap_or("artifact");
    let dir = recent::settings_dir()
        .ok_or("无法确定本地下载目录")?
        .join("downloads")
        .join(job_id);
    std::fs::create_dir_all(&dir).map_err(|error| error.to_string())?;
    let destination = dir.join(filename);
    let mut response = api::agent(Duration::from_secs(600))
        .get(artifact_url(port, job_id, relative))
        .call()
        .map_err(|error| error.to_string())?;
    if !response.status().is_success() {
        return Err(format!("下载失败：HTTP {}", response.status()));
    }
    let mut file = tempfile::NamedTempFile::new_in(&dir).map_err(|error| error.to_string())?;
    std::io::copy(&mut response.body_mut().as_reader(), &mut file)
        .map_err(|error| error.to_string())?;
    file.as_file()
        .sync_all()
        .map_err(|error| error.to_string())?;
    file.persist(&destination)
        .map_err(|error| error.error.to_string())?;
    Ok(destination)
}

/// 供测试与界面展示：读取质量报告中的检查/问题/动作摘要。
pub fn summarize_report(report: &Value) -> (usize, usize, usize) {
    let checks = report
        .get("checks")
        .and_then(Value::as_array)
        .map_or(0, Vec::len);
    let issues = report
        .get("issues")
        .and_then(Value::as_array)
        .map_or(0, Vec::len);
    let actions = report
        .get("actions")
        .and_then(Value::as_array)
        .map_or(0, Vec::len);
    (checks, issues, actions)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::Write;
    use std::net::TcpListener;

    #[test]
    fn batch_checks_all_inputs_before_upload() {
        let paths=parse_sources("\"a.png\"\na.png\n b.png ");
        assert_eq!(paths,vec![PathBuf::from("a.png"),PathBuf::from("b.png")]);
        let dir=tempfile::tempdir().unwrap();
        let good=dir.path().join("good.png");
        image::RgbaImage::new(64,64).save(&good).unwrap();
        let bad=dir.path().join("small.png");
        image::RgbaImage::new(63,64).save(&bad).unwrap();
        let err=create_jobs(1,&[good,bad],&Options::default()).err().unwrap();
        assert!(err.contains("small.png") && err.contains("未提交"));
    }

    #[test]
    fn options_reject_invalid_ranges() {
        let mut options = Options::default();
        assert!(options.validate().is_ok());
        options.tier = "ultra".into();
        assert!(options.validate().is_err());
        options.tier = "fast".into();
        options.priority = 101;
        assert!(options.validate().is_err());
        options.priority = 0;
        options.time_budget_seconds = -1.0;
        assert!(options.validate().is_err());
    }

    #[test]
    fn layer_summary_uses_checkpoint_evidence_only() {
        assert!(layer_summary(&serde_json::json!({})).is_none());
        assert_eq!(layer_summary(&serde_json::json!({"layer_count": 7})).unwrap(), "7 层");
        let detail = layer_summary(&serde_json::json!({
            "layer_count": 47, "method": "anime_body_52", "psd_readback": true,
            "lining_applied": true, "completion_method_counts": {"lama_onnx": 5, "sd15_inpaint": 0}
        })).unwrap();
        for part in ["47 层", "AI 部件细分", "PSD 已回读", "已加衬底", "LaMa × 5"] {
            assert!(detail.contains(part));
        }
        assert!(!detail.contains("SD 1.5"));
        let manual = layer_summary(&serde_json::json!({
            "method": "manual_edit", "layer_count": 38, "psd_readback": false
        })).unwrap();
        assert!(manual.contains("手工回流") && manual.contains("回读未通过"));
        assert!(!manual.contains("衬底"));
    }

    #[test]
    fn artifact_paths_reject_traversal_and_build_urls() {
        assert!(valid_artifact_path("layers/a.png"));
        assert!(!valid_artifact_path("../job.json"));
        assert!(!valid_artifact_path("/etc/passwd"));
        assert!(!valid_artifact_path("a\\b"));
        assert!(!valid_artifact_path("a//b"));
        assert_eq!(
            artifact_url(8080, "prod_1", "layers/a b.png"),
            "http://127.0.0.1:8080/api/production/jobs/prod_1/artifacts/layers/a%20b.png"
        );
    }

    #[test]
    fn parses_job_list_and_detail_contracts() {
        let list_json = serde_json::json!({
            "success": true,
            "data": {
                "jobs": [{"id":"prod_1","name":"a.png","status":"queued","stage":"analysis","progress":0,"options":{"tier":"standard"},"qualified":false}],
                "total": 1, "skipped": 0, "concurrency": 1,
                "summary": {"measured_seconds": 1.5, "qualified": 1}
            }
        });
        let list: JobList = api::decode_envelope(
            ureq::http::Response::builder()
                .status(200)
                .body(ureq::Body::builder().data(list_json.to_string()))
                .unwrap(),
        )
        .unwrap();
        assert_eq!(list.total, 1);
        assert_eq!(list.jobs[0].id, "prod_1");
        assert_eq!(list.jobs[0].options.tier, "standard");

        let job_json = serde_json::json!({
            "success": true,
            "data": {
                "id":"prod_1","name":"a.png","status":"paused","stage":"layers","progress":20,
                "checkpoints": {"analysis": {"stage":"analysis","data":{"source":"input/source"},"artifacts":[],"metrics":{}},
                                "validation": {"stage":"validation","data":{"report":"validation/quality-report.json"},"artifacts":[{"path":"validation/quality-report.json","size":12,"sha256":"x"}],"metrics":{}}},
                "attempts": [{"stage":"analysis","output":"ok","status":"succeeded","wall_seconds":1.0}]
            }
        });
        let job: Job = api::decode_envelope(
            ureq::http::Response::builder()
                .status(200)
                .body(ureq::Body::builder().data(job_json.to_string()))
                .unwrap(),
        )
        .unwrap();
        assert_eq!(job.status, "paused");
        assert_eq!(
            job.report_path().as_deref(),
            Some("validation/quality-report.json")
        );
        assert!(job.artifact_paths().contains("validation/quality-report.json"));
        assert_eq!(job.attempts.as_ref().map(Vec::len), Some(1));
    }

    #[test]
    fn fetches_list_and_detail_from_mock_server() {
        let listener = TcpListener::bind(("127.0.0.1", 0)).unwrap();
        let port = listener.local_addr().unwrap().port();
        let server = std::thread::spawn(move || {
            for index in 0..2 {
                let (mut stream, _) = listener.accept().unwrap();
                let mut buffer = [0u8; 4096];
                let _ = stream.read(&mut buffer);
                let body = if index == 0 {
                    r#"{"success":true,"data":{"jobs":[],"total":0,"skipped":0,"concurrency":1}}"#
                } else {
                    r#"{"success":true,"data":{"id":"prod_1","name":"a.png","status":"queued","stage":"analysis","progress":0}}"#
                };
                let response = format!(
                    "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{body}",
                    body.len()
                );
                let _ = stream.write_all(response.as_bytes());
            }
        });
        let list = list_jobs(port, 0, 100).unwrap();
        assert_eq!(list.total, 0);
        let job = get_job(port, "prod_1").unwrap();
        assert_eq!(job.id, "prod_1");
        server.join().unwrap();
    }

    #[test]
    fn report_summary_counts_sections() {
        let report = serde_json::json!({
            "checks": [{"id":"a","status":"passed"}],
            "issues": [{"id":"i1"},{"id":"i2"}],
            "actions": [{"id":"act"}]
        });
        assert_eq!(summarize_report(&report), (1, 2, 1));
    }
}
