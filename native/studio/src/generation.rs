use std::{
    sync::{
        Arc,
        atomic::{AtomicBool, Ordering},
        mpsc,
    },
    time::{Duration, Instant, SystemTime, UNIX_EPOCH},
};

use eframe::egui;
use serde::{Deserialize, Serialize};

mod archive;
mod brief;
mod moss;
mod intent;
mod inspection;
mod jobs;
mod panel;
mod reference;
use archive::{Memory, Record};
use intent::{Mode, Plan};
use jobs::{Batch, Events, Progress};
use panel::Workbench;
use reference::{Context, Reference, Viewer, copy_product};

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Target {
    Canvas,
    Segment,
    Build,
    SaveProject,
}
impl Target {
    fn label(self) -> &'static str {
        match self {
            Self::Canvas => "放到画布",
            Self::Segment => "智能分层",
            Self::Build => "一键建模",
            Self::SaveProject => "保存至项目",
        }
    }
}
impl Source {
    fn name(self) -> &'static str {
        match self {
            Source::Builtin => "内置",
            Source::Moss => "MOSS",
            Source::Local => "本机",
            Source::Custom => "自定义 API",
            Source::Service => "原服务",
        }
    }
}

#[derive(Serialize)]
struct Request {
    prompt: String,
    negative_prompt: String,
    character_id: String,
    provider: String,
    model: String,
    lora: String,
    width: u32,
    height: u32,
    seed: i64,
    candidates: u32,
}

#[derive(Deserialize)]
struct ResultBody {
    image_url: String,
    #[serde(default)]
    fallback: bool,
    #[serde(default)]
    incomplete: bool,
    #[serde(default)]
    size_downgraded: bool,
    #[serde(default)]
    incomplete_reason: String,
    #[serde(default)]
    fallback_reason: String,
}

#[derive(Deserialize)]
struct Task {
    id: String,
    status: String,
    progress: u8,
    message: String,
    error_safe: String,
}

#[derive(Deserialize)]
struct TaskList {
    tasks: Option<Vec<Task>>,
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum Source {
    Builtin,
    Moss,
    Local,
    Custom,
    Service,
}

struct Candidate {
    product: Product,
    preview: egui::TextureHandle,
    prompt: String,
    quality: String,
    review: Option<inspection::Review>,
    origin: Option<Reference>,
}

impl Candidate {
    fn load(ctx: &egui::Context, product: Product, prompt: String) -> Result<Self, String> {
        let image = crate::inference::open_image(product.image.path())
            .map_err(|_| "素材无法解码，请重新生成".to_owned())?
            .to_rgba8();
        let quality = panel::quality(&image);
        let image = image::DynamicImage::ImageRgba8(image)
            .thumbnail(560, 620)
            .into_rgba8();
        let color = egui::ColorImage::from_rgba_unmultiplied(
            [image.width() as usize, image.height() as usize],
            image.as_raw(),
        );
        let preview = ctx.load_texture("素材预览", color, egui::TextureOptions::LINEAR);
        Ok(Self {
            product,
            preview,
            prompt,
            quality,
            review: None,
            origin: None,
        })
    }
}

struct Compose {
    purpose: brief::Purpose,
    brief: brief::Brief,
    moss: moss::Account,
    source: Source,
    api: String,
    token: String,
    api_model: String,
    local: String,
    checkpoint: String,
    send_prompt: bool,
    character: String,
    style: usize,
    preset: usize,
    size: usize,
    pending_prompt: String,
    history: Vec<Candidate>,
    selected: usize,
}

impl Default for Compose {
    fn default() -> Self {
        Self {
            source: Source::Builtin,
            purpose: Default::default(),
            brief: Default::default(),
            moss: Default::default(),
            api: String::new(),
            token: String::new(),
            api_model: String::new(),
            local: "http://127.0.0.1:7860".into(),
            checkpoint: String::new(),
            send_prompt: false,
            character: String::new(),
            style: 0,
            preset: 0,
            size: 0,
            pending_prompt: String::new(),
            history: Vec::new(),
            selected: 0,
        }
    }
}

const LOOKS: [(&str, &str); 5] = [
    ("自由描述", ""),
    (
        "林间旅人",
        "adult woman forest ranger, dark blue hair, green long coat, leather boots, brown belt",
    ),
    (
        "星空向导",
        "adult female astronomer, silver bob haircut, midnight blue cape, gold stars, boots",
    ),
    (
        "飞行员",
        "adult male aviator, red bomber jacket, trousers, round goggles, pilot boots",
    ),
    (
        "机械师",
        "adult mechanic, amber eyes, black ponytail, teal work overalls, utility belt",
    ),
];
const STYLES: [(&str, &str); 4] = [
    ("原画", ""),
    ("清线", "clean line art, soft cel shading"),
    ("水彩", "soft watercolor illustration"),
    ("短比例", "chibi proportions, simple shapes"),
];

impl Compose {
    fn prompt(&self, description: &str) -> String {
        self.describe(description)
    }

    fn change_endpoint(&mut self) {
        self.send_prompt = false;
        self.token.clear();
    }

    fn payload(&self, request: &Request, id: &str) -> Result<Vec<u8>, String> {
        let mut value = serde_json::to_value(request).map_err(|_| "描述无法解析")?;
        value["prompt"] = self.prompt(&request.prompt).into();
        if self.source == Source::Service {
            value["client_task_id"] = id.into();
            return serde_json::to_vec(&value).map_err(|_| "任务无法创建".to_owned());
        }
        // Only selected fields enter the private stdin pipe. Never forward
        // character IDs, unrelated credentials, or hidden service settings.
        let mut body = serde_json::json!({
            "prompt":value["prompt"],"negative_prompt":request.negative_prompt,
            "width":request.width,"height":request.height,"seed":request.seed,
        });
        match self.source {
            Source::Builtin => body["engine"] = "builtin".into(),
            Source::Moss => {
                if !self.send_prompt {
                    return Err("请核对本次描述和积分估算。".into());
                }
                body["engine"] = "moss".into();
                body["model"] = moss::MODEL.into();
                body["token"] = self.moss.token()?.into();
                body["send_prompt"] = true.into();
                body["approved_credits"] = moss::quote(request.width, request.height)?.into();
                body["prompt_enhance"] = false.into();
            }
            Source::Local => {
                body["engine"] = "local".into();
                body["endpoint"] = self.local.trim().into();
                body["model"] = self.checkpoint.trim().into();
            }
            Source::Custom => {
                if !self.send_prompt
                    || self.api.trim().is_empty()
                    || self.api_model.trim().is_empty()
                {
                    return Err("请填写服务地址和模型名，并确认发送描述。".into());
                }
                body["engine"] = "api".into();
                body["endpoint"] = self.api.trim().into();
                body["model"] = self.api_model.trim().into();
                body["token"] = self.token.trim().into();
                body["send_prompt"] = true.into();
            }
            Source::Service => unreachable!(),
        }
        serde_json::to_vec(&body).map_err(|_| "素材任务创建失败".into())
    }
}

/// Keep credentials out of arguments, project files, and logged errors.
fn read_progress(file: &std::fs::File, offset: &mut u64, events: &Events, index: usize) {
    use std::io::{Read, Seek, SeekFrom};
    // Bounded JSONL includes at most two RGB thumbnails. Consume all complete
    // lines so a preview can never be hidden behind a subsequent progress tick.
    const LIMIT: u64 = 192 * 1024;
    let Ok(meta) = file.metadata() else {
        return;
    };
    if meta.len() <= *offset || meta.len() > LIMIT {
        return;
    }
    let mut stream = file;
    if stream.seek(SeekFrom::Start(*offset)).is_err() {
        return;
    }
    let mut bytes = Vec::new();
    if stream
        .take(LIMIT - *offset)
        .read_to_end(&mut bytes)
        .is_err()
    {
        return;
    }
    for row in bytes.split_inclusive(|c| *c == b'\n') {
        if !row.ends_with(b"\n") {
            break;
        }
        *offset += row.len() as u64;
        if let Ok(event) = serde_json::from_slice::<Progress>(row) {
            let _ = events.send((index, event));
        }
    }
}

fn run_worker(
    python: &str,
    root: &std::path::Path,
    payload: Vec<u8>,
    cancel: Arc<AtomicBool>,
    timeout: Duration,
    events: &Events,
    index: usize,
) -> Result<Product, String> {
    use std::io::Write;
    use std::process::{Command, Stdio};
    let script = root.join("core/image_gen/studio_art.py");
    if !script.is_file() {
        return Err("缺少本地生图组件，请检查安装包。".into());
    }
    let image = tempfile::Builder::new()
        .suffix(".png")
        .tempfile()
        .map_err(|_| "无法创建素材文件")?;
    let progress = tempfile::Builder::new()
        .suffix(".jsonl")
        .tempfile()
        .map_err(|_| "无法记录进度")?;
    let mut length = 0;
    let paid = serde_json::from_slice::<serde_json::Value>(&payload)
        .is_ok_and(|data| data["engine"] == "moss");
    let mut command = Command::new(python);
    if !paid {
        command.env_remove("MOSS_API_KEY");
    }
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        command.creation_flags(0x08000000);
    }
    let mut child = command
        .args(["-B", "-X", "utf8"])
        .arg(&script)
        .arg(image.path())
        .arg(progress.path())
        .current_dir(root)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::null())
        .spawn()
        .map_err(|_| "无法启动本地生图组件，请检查安装目录")?;
    let sent = child
        .stdin
        .take()
        .is_some_and(|mut input| input.write_all(&payload).is_ok());
    drop(payload);
    let deadline = Instant::now() + timeout;
    loop {
        let cancelled = cancel.load(Ordering::Relaxed);
        if cancelled && sent && paid {
            // The remote POST is synchronous and cannot be canceled. Reap the
            // worker after it saves the receipt and image, without a second POST.
            std::thread::spawn(move || {
                let _progress = progress;
                let _image = image;
                let _ = child.wait();
            });
            return Err("已停止等待，处理完成后可从历史取回。请勿重复提交。".into());
        }
        if cancelled || !sent || Instant::now() > deadline {
            let _ = child.kill();
            let _ = child.wait();
            return Err(if cancelled {
                "已停止等待本次结果。"
            } else if paid && sent {
                "等待超时，先核对 MOSS 用量。未自动重试。"
            } else if sent {
                "生成超时，请降低画面尺寸后重试。"
            } else {
                "无法发送素材任务。"
            }
            .into());
        }
        read_progress(progress.as_file(), &mut length, events, index);
        if child.try_wait().map_err(|_| "无法读取生成状态")?.is_some() {
            break;
        }
        std::thread::sleep(Duration::from_millis(120));
    }
    let output = child.wait_with_output().map_err(|_| "读取素材失败")?;
    let report: serde_json::Value = serde_json::from_slice(&output.stdout)
        .map_err(|_| "生成组件没有返回结果，请检查可用内存和安装完整性。")?;
    if !output.status.success() || report["ok"] != true {
        return Err(report["error"]
            .as_str()
            .unwrap_or("生成失败，请调整描述。")
            .into());
    }
    let decoded = crate::inference::open_image(image.path()).map_err(|_| "生成结果无法读取。")?;
    let mut notices = format!("素材已生成  ·  {} × {}", decoded.width(), decoded.height());
    if let Some(seed) = report["seed"].as_u64() {
        notices.push_str(&format!("  ·  编号 {seed}"));
    }
    if let Some(credits) = report["estimated_credits"].as_u64() {
        notices.push_str(&format!("  ·  MOSS 已入库，预估 {credits} 积分，实际以平台账单为准"));
    }
    if report["figure_guide"] == true {
        notices.push_str(" · 全身构图引导");
    }
    if report["prompt_shortened"] == true {
        notices.push_str("。描述超出内置模型的文本长度，末尾部分被截断，请将关键特征前移。");
    }
    if report["prompt_partial"] == true {
        notices.push_str("。部分中文描述可能未被识别，可用英文补充。");
    }
    Ok(Product {
        image,
        notices,
        next: Target::Canvas,
    })
}

pub struct Panel {
    inspection: inspection::Checker,
    art: Workbench,
    request: Request,
    pending: Option<mpsc::Receiver<Result<Product, String>>>,
    cancellation: Option<Arc<AtomicBool>>,
    started: Option<Instant>,
    compose: Compose,
    status: String,
    pub tasks_open: bool,
    tasks: Vec<Task>,
    task_error: Option<String>,
    task_poll: Option<mpsc::Receiver<Result<Vec<Task>, String>>>,
    last_poll: Option<Instant>,
    active_id: String,
}

pub struct Product {
    pub next: Target,
    pub image: tempfile::NamedTempFile,
    pub notices: String,
}

impl Default for Panel {
    fn default() -> Self {
        Self {
            art: Workbench::default(),
            inspection: Default::default(),
            request: Request {
                prompt: String::new(),
                negative_prompt: String::new(),
                character_id: String::new(),
                provider: String::new(),
                model: String::new(),
                lora: String::new(),
                width: 1024,
                height: 1024,
                seed: -1,
                candidates: 1,
            },
            pending: None,
            cancellation: None,
            started: None,
            compose: Compose::default(),
            status: String::new(),
            tasks_open: false,
            tasks: Vec::new(),
            task_error: None,
            task_poll: None,
            last_poll: None,
            active_id: String::new(),
        }
    }
}

impl Panel {
    pub fn task_center(&mut self, ctx: &egui::Context, port: u16) {
        self.poll_results(ctx);
        self.flush_draft(ctx);
        if let Some(poll) = &self.task_poll {
            match poll.try_recv() {
                Ok(Ok(tasks)) => {
                    self.tasks = tasks;
                    self.task_error = None;
                    self.task_poll = None;
                }
                Ok(Err(error)) => {
                    self.task_error = Some(error);
                    self.task_poll = None;
                }
                Err(mpsc::TryRecvError::Disconnected) => self.task_poll = None,
                Err(mpsc::TryRecvError::Empty) => {}
            }
        }
        if (self.pending.is_some() && !self.active_id.is_empty()) || self.tasks_open {
            let interval = Duration::from_secs(2);
            if self.task_poll.is_none()
                && self.last_poll.is_none_or(|last| last.elapsed() >= interval)
            {
                let (send, receive) = mpsc::channel();
                let ctx = ctx.clone();
                self.last_poll = Some(Instant::now());
                self.task_poll = Some(receive);
                std::thread::spawn(move || {
                    let result = list_tasks(port).map_err(|error| error.to_string());
                    let _ = send.send(result);
                    ctx.request_repaint();
                });
            }
            ctx.request_repaint_after(interval);
        }
        let mut open = self.tasks_open;
        let mut recovered = false;
        if open {
            crate::theme::draw_modal_scrim(ctx);
        }
        egui::Window::new("生图任务中心")
            .open(&mut open)
            .collapsible(false)
            .frame(crate::theme::modal_window_frame())
            .default_width(500.0)
            .vscroll(true)
            .show(ctx, |ui| {
                if ui.button("刷新").clicked() {
                    self.last_poll = None;
                    ctx.request_repaint();
                }
                if let Some(error) = &self.task_error {
                    ui.colored_label(ui.visuals().error_fg_color, error);
                }
                let mut recover = None;
                for task in &self.tasks {
                    ui.separator();
                    ui.monospace(&task.id);
                    ui.add(
                        egui::ProgressBar::new(f32::from(task.progress.min(100)) / 100.0)
                            .text(task_status(&task.status))
                            .show_percentage(),
                    );
                    ui.label(&task.message);
                    if !task.error_safe.is_empty() {
                        ui.label(&task.error_safe);
                    }
                    if task.status == "succeeded"
                        && ui
                            .add_enabled(self.pending.is_none(), egui::Button::new("取回结果"))
                            .clicked()
                    {
                        recover = Some(task.id.clone());
                    }
                }
                if let Some(id) = recover {
                    let (send, receive) = mpsc::channel();
                    let ctx = ctx.clone();
                    self.pending = Some(receive);
                    self.active_id = id.clone();
                    self.compose.pending_prompt.clear();
                    self.status = "正在取回已完成的任务".into();
                    recovered = true;
                    std::thread::spawn(move || {
                        let _ =
                            send.send(recover_task(port, &id).map_err(|error| error.to_string()));
                        ctx.request_repaint();
                    });
                }
            });
        self.tasks_open = open && !recovered;
    }

    pub fn set_character(&mut self, id: String, name: String) {
        self.request.character_id = id;
        self.compose.character = name;
    }

    pub fn set_prompt(&mut self, prompt: String) {
        self.request.prompt = prompt;
    }

    #[allow(dead_code)]
    pub fn is_generating(&self) -> bool {
        self.pending.is_some()
    }

    pub fn show(
        &mut self,
        ui: &mut egui::Ui,
        port: u16,
        busy: bool,
        tools: &crate::runtime_tools::Tools,
    ) -> Option<Product> {
        self.render_panel(ui, port, busy, tools)
    }
    fn header(&mut self, ui: &mut egui::Ui) {
        let compose = &mut self.compose;
        ui.horizontal_wrapped(|ui| {
            ui.strong("创作助手");
            if ui.small_button("历史与素材库").clicked() {
                self.art.archive = true;
            }
            if compose.source == Source::Service && ui.small_button("服务任务").clicked() {
                self.tasks_open = true;
                self.last_poll = None;
            }
        });
        if !compose.character.is_empty() {
            ui.horizontal_wrapped(|ui| {
                ui.label(format!("关联角色  {}", compose.character));
                if ui.small_button("取消关联").clicked() {
                    self.request.character_id.clear();
                    compose.character.clear();
                }
            })
            .response
            .on_hover_text(
                "服务任务可使用角色编号。本机和自定义接口只使用下方描述，不会上传角色档案。",
            );
        }
        ui.add_space(6.0);
    }
    fn setup(&mut self, ui: &mut egui::Ui) {
        let compose = &mut self.compose;
        let prev = compose.source;
        ui.horizontal_wrapped(|ui| {
            ui.weak("生成来源");
            egui::ComboBox::from_id_salt("art-source")
                .width(134.).selected_text(compose.source.name()).show_ui(ui, |ui| {
                    for mode in [Source::Builtin, Source::Moss, Source::Local, Source::Custom, Source::Service] {
                        ui.selectable_value(&mut compose.source, mode, mode.name());
                    }
                });
        });
        if prev != compose.source {
            compose.moss.confirmed = None;
            if compose.source == Source::Moss {
                self.art.steps = 32;
                self.art.guidance = 3.;
                self.request.candidates = 1;
            }
            compose.send_prompt = false;
            self.art.send_image = false;
            compose.size = 0;
        }
        match compose.source {
            Source::Moss => compose.moss.control(ui),
            Source::Builtin => {
                ui.weak("离线补画模型 · CPU 需要数分钟，可取消")
                    .on_hover_text(
                        "可绘制整图。英文描述更准确，建议使用独立显卡和适配的加速组件。",
                    );
            }
            Source::Local => {
                ui.weak("SD WebUI · 文生图与图生图");
                ui.add(
                    egui::TextEdit::singleline(&mut compose.local)
                        .desired_width(f32::INFINITY)
                        .hint_text("本机服务地址"),
                );
                ui.add(
                    egui::TextEdit::singleline(&mut compose.checkpoint)
                        .desired_width(f32::INFINITY)
                        .hint_text("模型名，留空使用当前模型"),
                );
            }
            Source::Custom => {
                ui.weak("自定义 API · 参考图需支持 /images/edits");
                if ui
                    .add(
                        egui::TextEdit::singleline(&mut compose.api)
                            .desired_width(f32::INFINITY)
                            .hint_text("https://域名/v1"),
                    )
                    .changed()
                {
                    compose.change_endpoint();
                    self.art.send_image = false;
                }
                ui.add(
                    egui::TextEdit::singleline(&mut compose.api_model)
                        .desired_width(f32::INFINITY)
                        .hint_text("模型名"),
                );
                ui.add(
                    egui::TextEdit::singleline(&mut compose.token)
                        .password(true)
                        .desired_width(f32::INFINITY)
                        .hint_text("密钥，仅本次运行使用"),
                );
            }
            Source::Service => {
                ui.weak("使用已配置的生成服务，可能调用外部接口。");
                for (name, field) in [
                    ("角色编号", &mut self.request.character_id),
                    ("生成方式，空为自动", &mut self.request.provider),
                    ("模型", &mut self.request.model),
                    ("附加风格", &mut self.request.lora),
                ] {
                    ui.add(
                        egui::TextEdit::singleline(field)
                            .desired_width(f32::INFINITY)
                            .hint_text(name),
                    );
                }
            }
        }
        ui.add_space(5.);
        ui.horizontal_wrapped(|ui| {
            egui::ComboBox::from_id_salt("appearance")
                .width(106.)
                .selected_text(LOOKS[compose.preset].0)
                .show_ui(ui, |ui| {
                    for (idx, (name, _)) in LOOKS.iter().enumerate() {
                        ui.selectable_value(&mut compose.preset, idx, *name);
                    }
                });
            egui::ComboBox::from_id_salt("style")
                .width(78.)
                .selected_text(STYLES[compose.style].0)
                .show_ui(ui, |ui| {
                    for (idx, (name, _)) in STYLES.iter().enumerate() {
                        ui.selectable_value(&mut compose.style, idx, *name);
                    }
                });
        });
        let sizes = match compose.source {
            Source::Moss => [(768, 1280), (1024, 1024), (1024, 1536)],
            Source::Builtin => [(320, 480), (512, 768), (512, 512)],
            Source::Custom => [(1024, 1536), (1536, 1024), (1024, 1024)],
            _ => [(832, 1248), (1024, 1536), (1024, 1024)],
        };
        ui.horizontal_wrapped(|ui| {
            let title = |w, h| {
                format!(
                    "{}  {w} × {h}",
                    if w * 5 == h * 3 {
                        "3:5"
                    } else if w == h {
                        "1:1"
                    } else if h > w {
                        "2:3"
                    } else {
                        "3:2"
                    }
                )
            };
            let selected = sizes
                .get(compose.size)
                .map_or_else(|| "自定尺寸".to_string(), |&(w, h)| title(w, h));
            egui::ComboBox::from_id_salt("material_size")
                .width(147.)
                .selected_text(selected)
                .show_ui(ui, |ui| {
                    for (i, &(w, h)) in sizes.iter().enumerate() {
                        ui.selectable_value(&mut compose.size, i, title(w, h));
                    }
                    ui.selectable_value(&mut compose.size, 3, "自定尺寸");
                });
            if ui
                .small_button("横竖互换")
                .on_hover_text("交换宽度和高度")
                .clicked()
            {
                compose.size = 3;
                std::mem::swap(&mut self.request.width, &mut self.request.height);
            }
        });
        if let Some(&(w, h)) = sizes.get(compose.size) {
            self.request.width = w;
            self.request.height = h;
        } else {
            ui.horizontal(|ui| {
                ui.add(
                    egui::DragValue::new(&mut self.request.width)
                        .range(128..=4096)
                        .speed(8.)
                        .prefix("宽 "),
                );
                ui.add(
                    egui::DragValue::new(&mut self.request.height)
                        .range(128..=4096)
                        .speed(8.)
                        .prefix("高 "),
                );
            });
        }
    }
}

fn generate(port: u16, payload: String) -> Result<Product, Box<dyn std::error::Error>> {
    let agent: ureq::Agent = crate::api::agent(Duration::from_secs(900));
    let response = agent
        .post(format!("http://127.0.0.1:{port}/api/generate/character"))
        .header("Content-Type", "application/json")
        .send(payload)?;
    let result: ResultBody = crate::legacy_projects::decode(response)?;
    load_product(&agent, port, result)
}

fn task_status(status: &str) -> &str {
    match status {
        "queued" => "排队中",
        "running" => "执行中",
        "succeeded" => "已完成",
        "failed" => "失败",
        "interrupted" => "已中断",
        _ => status,
    }
}

fn task_agent() -> ureq::Agent {
    crate::api::agent(Duration::from_secs(15))
}

fn list_tasks(port: u16) -> Result<Vec<Task>, Box<dyn std::error::Error>> {
    let data: TaskList = crate::legacy_projects::decode(
        task_agent()
            .get(format!("http://127.0.0.1:{port}/api/generate/tasks"))
            .call()?,
    )?;
    Ok(data.tasks.unwrap_or_default())
}

fn recover_task(port: u16, id: &str) -> Result<Product, Box<dyn std::error::Error>> {
    #[derive(Deserialize)]
    struct Stored {
        status: String,
        result: Option<ResultBody>,
    }
    if id.is_empty()
        || id.len() > 80
        || !id
            .bytes()
            .all(|ch| ch.is_ascii_alphanumeric() || ch == b'_' || ch == b'-')
    {
        return Err("任务 ID 无效".into());
    }
    let agent = task_agent();
    let data: Stored = crate::legacy_projects::decode(
        agent
            .get(format!("http://127.0.0.1:{port}/api/generate/tasks/{id}"))
            .call()?,
    )?;
    if data.status != "succeeded" {
        return Err("任务尚未成功完成".into());
    }
    load_product(&agent, port, data.result.ok_or("任务缺少结果")?)
}

fn load_product(
    agent: &ureq::Agent,
    port: u16,
    result: ResultBody,
) -> Result<Product, Box<dyn std::error::Error>> {
    if result.fallback {
        return Err(format!("服务返回占位图：{}", result.fallback_reason).into());
    }
    let mut download = tempfile::NamedTempFile::new()?;
    crate::legacy_projects::download(
        agent,
        port,
        &result.image_url,
        &mut download,
        &mut (64 * 1024 * 1024),
    )?;
    let decoded = crate::inference::open_image(download.path())?;
    let mut image = tempfile::Builder::new().suffix(".png").tempfile()?;
    decoded.write_to(&mut image, image::ImageFormat::Png)?;
    let mut notices = "生成结果已就绪".to_owned();
    if result.incomplete {
        notices.push_str(&format!("。后续处理未完成：{}", result.incomplete_reason));
    }
    if result.size_downgraded {
        notices.push_str("。上游降低了实际生成尺寸");
    }
    Ok(Product {
        image,
        notices,
        next: Target::Canvas,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::{
        io::{BufRead, BufReader, Cursor, Write},
        net::TcpListener,
    };

    #[test]
    fn art_credentials_stay_scoped_and_consent_is_explicit() {
        let mut panel = Panel::default();
        panel.set_character("private-id".into(), "测试名称".into());
        let compose = &mut panel.compose;
        compose.api = "https://example.org/v1".into();
        compose.api_model = "brush".into();
        compose.token = "session-secret".into();
        compose.preset = 1;
        for source in [Source::Service, Source::Builtin, Source::Local] {
            compose.source = source;
            let body: String =
                String::from_utf8(compose.payload(&panel.request, "id").unwrap()).unwrap();
            assert!(!body.contains("session-secret"));
            assert!(!body.contains("example.org"));
            assert!(body.contains("forest ranger"));
            assert_eq!(body.contains("private-id"), source == Source::Service);
        }
        compose.source = Source::Custom;
        assert!(compose.payload(&panel.request, "id").is_err());
        compose.send_prompt = true;
        let data: serde_json::Value =
            serde_json::from_slice(&compose.payload(&panel.request, "id").unwrap()).unwrap();
        assert_eq!(data["token"], "session-secret");
        assert!(data["character_id"].is_null());
        compose.change_endpoint();
        assert!(!compose.send_prompt && compose.token.is_empty());
    }

    #[test]
    fn pending_result_stays_off_canvas_until_accepted() {
        let mut panel = Panel::default();
        let ctx = egui::Context::default();
        for i in 0..5 {
            let mut f = tempfile::Builder::new().suffix(".png").tempfile().unwrap();
            image::RgbaImage::new(8, 8)
                .write_to(&mut f, image::ImageFormat::Png)
                .unwrap();
            let (tx, rx) = mpsc::channel();
            panel.pending = Some(rx);
            assert!(panel.is_generating());
            tx.send(Ok(Product {
                image: f,
                notices: i.to_string(),
                next: Target::Canvas,
            }))
            .ok();
            panel.poll_results(&ctx);
            assert!(!panel.is_generating());
        }
        assert_eq!(panel.compose.history.len(), 4);
        assert_eq!(panel.compose.history[0].product.notices, "4");
        assert_eq!(panel.compose.history[3].product.notices, "1");
    }

    #[test]
    fn loads_persisted_progress_and_recovers_image_without_resubmitting() {
        let png = image::RgbaImage::from_pixel(2, 2, image::Rgba([9, 20, 30, 255]));
        let mut encoded = Cursor::new(Vec::new());
        png.write_to(&mut encoded, image::ImageFormat::Png).unwrap();
        let listener = TcpListener::bind(("127.0.0.1", 0)).unwrap();
        let port = listener.local_addr().unwrap().port();
        let server = std::thread::spawn(move || {
            let bodies = [
                ("/api/generate/tasks", br#"{"success":true,"data":{"tasks":[{"id":"fixture","status":"running","progress":40,"message":"working","error_safe":""}]}}"#.to_vec()),
                ("/api/generate/tasks/fixture", br#"{"success":true,"data":{"status":"succeeded","result":{"image_url":"/output/fixture.png"}}}"#.to_vec()),
                ("/output/fixture.png", encoded.into_inner()),
            ];
            for (path, body) in bodies {
                let (mut stream, _) = listener.accept().unwrap();
                stream
                    .set_read_timeout(Some(Duration::from_secs(5)))
                    .unwrap();
                let mut reader = BufReader::new(&stream);
                let mut line = String::new();
                reader.read_line(&mut line).unwrap();
                assert_eq!(line, format!("GET {path} HTTP/1.1\r\n"));
                loop {
                    line.clear();
                    if reader.read_line(&mut line).unwrap() == 0 || line == "\r\n" {
                        break;
                    }
                }
                write!(
                    stream,
                    "HTTP/1.1 200 OK\r\nContent-Length: {}\r\nConnection: close\r\n\r\n",
                    body.len()
                )
                .unwrap();
                stream.write_all(&body).unwrap();
            }
        });
        assert_eq!(list_tasks(port).unwrap()[0].progress, 40);
        let result = recover_task(port, "fixture").unwrap();
        assert_eq!(
            crate::inference::open_image(result.image.path())
                .unwrap()
                .into_rgba8(),
            png
        );
        server.join().unwrap();
    }
}
