use std::{
    sync::mpsc,
    time::{Duration, Instant, SystemTime, UNIX_EPOCH},
};

use eframe::egui;
use serde::{Deserialize, Serialize};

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

pub struct Panel {
    request: Request,
    pending: Option<mpsc::Receiver<Result<Product, String>>>,
    product: Option<Product>,
    status: String,
    pub tasks_open: bool,
    tasks: Vec<Task>,
    task_error: Option<String>,
    task_poll: Option<mpsc::Receiver<Result<Vec<Task>, String>>>,
    last_poll: Option<Instant>,
    active_id: String,
}

pub struct Product {
    pub image: tempfile::NamedTempFile,
    pub notices: String,
}

impl Default for Panel {
    fn default() -> Self {
        Self {
            request: Request {
                prompt: String::new(),
                negative_prompt: String::new(),
                character_id: String::new(),
                provider: String::new(),
                model: String::new(),
                lora: String::new(),
                width: 1024,
                height: 1024,
                seed: 0,
                candidates: 1,
            },
            pending: None,
            product: None,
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
        if self.pending.is_some() || self.tasks_open {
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
        egui::Window::new("生图任务中心")
            .open(&mut open)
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
                    self.product = None;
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

    pub fn show(&mut self, ui: &mut egui::Ui, port: u16, busy: bool) -> Option<Product> {
        if let Some(task) = &self.pending {
            match task.try_recv() {
                Ok(Ok(product)) => {
                    self.status = product.notices.clone();
                    self.product = Some(product);
                    self.pending = None;
                }
                Ok(Err(error)) => {
                    self.status = error;
                    self.pending = None;
                }
                Err(mpsc::TryRecvError::Disconnected) => {
                    self.status = "生成任务断开".into();
                    self.pending = None;
                }
                Err(mpsc::TryRecvError::Empty) => {}
            }
        }
        ui.horizontal(|ui| {
            ui.label(
                egui::RichText::new("立绘生成")
                    .size(14.0)
                    .strong(),
            );
            ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                if ui.small_button("任务中心").clicked() {
                    self.tasks_open = true;
                    self.last_poll = None;
                }
            });
        });
        ui.add_space(4.0);
        ui.label(
            egui::RichText::new("正向提示词")
                .size(11.5)
                .color(crate::theme::TEXT_MUTED),
        );
        ui.add(
            egui::TextEdit::multiline(&mut self.request.prompt)
                .hint_text("描述角色外观、发型、服装与背景，例如：蓝发猫耳少女，站姿，白底")
                .desired_width(f32::INFINITY)
                .desired_rows(3),
        );
        ui.add_space(4.0);
        ui.label(
            egui::RichText::new("负向提示词（可选）")
                .size(11.5)
                .color(crate::theme::TEXT_MUTED),
        );
        ui.add(
            egui::TextEdit::multiline(&mut self.request.negative_prompt)
                .hint_text("不想出现的元素，例如：watermark, blurry, extra limbs")
                .desired_width(f32::INFINITY)
                .desired_rows(2),
        );
        ui.add_space(4.0);
        ui.horizontal(|ui| {
            ui.label(
                egui::RichText::new("画幅预设")
                    .size(11.5)
                    .color(crate::theme::TEXT_MUTED),
            );
            ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                ui.monospace(
                    egui::RichText::new(format!("{}×{}", self.request.width, self.request.height))
                        .size(11.0)
                        .color(crate::theme::TEXT_SECONDARY),
                );
            });
        });
        ui.columns(3, |cols| {
            for (col, (label, w, h)) in cols.iter_mut().zip([
                ("2:3 标准", 832, 1248),
                ("2:3 高清", 1024, 1536),
                ("1:1 方图", 1024, 1024),
            ]) {
                let selected = self.request.width == w && self.request.height == h;
                let btn = egui::Button::new(
                    egui::RichText::new(label).size(11.5).color(if selected {
                        egui::Color32::WHITE
                    } else {
                        crate::theme::TEXT_SECONDARY
                    }),
                )
                .fill(if selected {
                    crate::theme::ACCENT_LAVENDER_BG
                } else {
                    crate::theme::BG_ELEVATED
                })
                .stroke(egui::Stroke::new(
                    1.0_f32,
                    if selected {
                        crate::theme::ACCENT_LAVENDER
                    } else {
                        crate::theme::BORDER_SUBTLE
                    },
                ))
                .corner_radius(egui::CornerRadius::same(6))
                .min_size(egui::vec2(col.available_width(), 26.0));
                if col
                    .add(btn)
                    .on_hover_text(format!("{w} × {h} 像素"))
                    .clicked()
                {
                    self.request.width = w;
                    self.request.height = h;
                }
            }
        });
        ui.add_space(4.0);
        ui.collapsing("高级参数（引擎 / 模型 / LoRA / 种子）", |ui| {
            for (text, value) in [
                ("角色 ID", &mut self.request.character_id),
                ("引擎 ID（空为自动）", &mut self.request.provider),
                ("模型", &mut self.request.model),
                ("LoRA", &mut self.request.lora),
            ] {
                ui.label(
                    egui::RichText::new(text)
                        .size(11.5)
                        .color(crate::theme::TEXT_MUTED),
                );
                ui.add(egui::TextEdit::singleline(value).desired_width(f32::INFINITY));
            }
            ui.horizontal(|ui| {
                ui.add(
                    egui::DragValue::new(&mut self.request.width)
                        .range(64..=4096)
                        .prefix("宽 "),
                );
                ui.add(
                    egui::DragValue::new(&mut self.request.height)
                        .range(64..=4096)
                        .prefix("高 "),
                );
            });
            ui.horizontal(|ui| {
                ui.add(egui::DragValue::new(&mut self.request.seed).prefix("种子 "));
                ui.add(
                    egui::DragValue::new(&mut self.request.candidates)
                        .range(1..=8)
                        .prefix("候选 "),
                );
            });
        });
        ui.add_space(4.0);
        let can_gen = self.pending.is_none() && !self.request.prompt.trim().is_empty();
        let gen_btn = if can_gen {
            crate::theme::primary_button("生成立绘").min_size(egui::vec2(ui.available_width(), 32.0))
        } else {
            egui::Button::new("生成立绘").min_size(egui::vec2(ui.available_width(), 32.0))
        };
        if ui
            .add_enabled(can_gen, gen_btn)
            .on_disabled_hover_text(if self.pending.is_some() {
                "正在执行生成任务…"
            } else {
                "请先输入正向提示词"
            })
            .clicked()
        {
            let nanos = SystemTime::now()
                .duration_since(UNIX_EPOCH)
                .unwrap_or_default()
                .as_nanos();
            let id = format!("native_{}_{nanos}", std::process::id());
            let payload = serde_json::to_value(&self.request).and_then(|mut value| {
                value["client_task_id"] = id.clone().into();
                serde_json::to_string(&value)
            });
            match payload {
                Ok(payload) => {
                    let (send, receive) = mpsc::channel();
                    let ctx = ui.ctx().clone();
                    self.pending = Some(receive);
                    self.active_id = id;
                    self.last_poll = None;
                    self.product = None;
                    self.status = "已提交到现有生成服务".into();
                    std::thread::spawn(move || {
                        let _ =
                            send.send(generate(port, payload).map_err(|error| error.to_string()));
                        ctx.request_repaint();
                    });
                }
                Err(error) => self.status = error.to_string(),
            }
        }
        if self.pending.is_some() {
            ui.horizontal(|ui| {
                ui.spinner();
                ui.label(egui::RichText::new("正在生成…").size(11.5).color(crate::theme::TEXT_SECONDARY));
            });
        }
        if let Some(task) = self.tasks.iter().find(|task| task.id == self.active_id) {
            ui.add(
                egui::ProgressBar::new(f32::from(task.progress.min(100)) / 100.0).show_percentage(),
            );
            ui.label(egui::RichText::new(&task.message).size(11.5).color(crate::theme::TEXT_SECONDARY));
        }
        if !self.status.is_empty() {
            ui.label(egui::RichText::new(&self.status).size(11.5).color(crate::theme::TEXT_MUTED));
        }
        if self.product.is_some()
            && ui
                .add_enabled(
                    !busy,
                    crate::theme::accent_outline_button("将结果打开到画布")
                        .min_size(egui::vec2(ui.available_width(), 30.0)),
                )
                .clicked()
        {
            self.product.take()
        } else {
            None
        }
    }
}

fn generate(port: u16, payload: String) -> Result<Product, Box<dyn std::error::Error>> {
    let agent: ureq::Agent = ureq::Agent::config_builder()
        .proxy(None)
        .max_redirects(0)
        .http_status_as_error(false)
        .timeout_global(Some(Duration::from_secs(900)))
        .build()
        .into();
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
    ureq::Agent::config_builder()
        .proxy(None)
        .max_redirects(0)
        .http_status_as_error(false)
        .timeout_global(Some(Duration::from_secs(15)))
        .build()
        .into()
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
    Ok(Product { image, notices })
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::{
        io::{BufRead, BufReader, Cursor, Write},
        net::TcpListener,
    };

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
