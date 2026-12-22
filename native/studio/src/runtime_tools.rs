use std::{
    io::{BufRead, BufReader, Read},
    path::{Path, PathBuf},
    process::{Child, Command, Stdio},
    sync::mpsc,
    time::{Duration, Instant},
};

use eframe::egui;

#[derive(Clone, Copy, PartialEq)]
enum Run {
    Preview,
    Pet,
    Mic,
    Audio,
    Tts,
    Asr,
}

pub struct Tools {
    root: String,
    python: String,
    pub model: String,
    parameters: String,
    motion: String,
    pub link_timeline: bool,
    audio: String,
    text: String,
    children: Vec<Process>,
    status: String,
    log: String,
    volume: f32,
    mouth: f32,
}

struct Process {
    kind: Run,
    child: Child,
    messages: mpsc::Receiver<String>,
    disconnected: bool,
    control: Option<tempfile::TempDir>,
    ready: bool,
    stop_requested: Option<Instant>,
    published: Option<(Instant, Vec<u8>)>,
}

impl Default for Tools {
    fn default() -> Self {
        let root = std::env::var_os("PYGMALION_ROOT")
            .map(PathBuf::from)
            .or_else(|| {
                std::env::current_dir()
                    .ok()
                    .filter(|path| path.join("drivers/live2d_runtime").is_dir())
            })
            .or_else(|| {
                std::env::current_exe().ok().and_then(|exe| {
                    exe.ancestors()
                        .find(|path| path.join("drivers/live2d_runtime").is_dir())
                        .map(Path::to_owned)
                })
            })
            .unwrap_or_default();
        let python = std::env::var("PYGMALION_PYTHON")
            .unwrap_or_else(|_| if cfg!(windows) { "python" } else { "python3" }.into());
        Self {
            root: root.to_string_lossy().into_owned(),
            python,
            model: String::new(),
            parameters: String::new(),
            motion: String::new(),
            link_timeline: true,
            audio: String::new(),
            text: String::new(),
            children: Vec::new(),
            status: String::new(),
            log: String::new(),
            volume: 0.0,
            mouth: 0.0,
        }
    }
}

impl Drop for Process {
    fn drop(&mut self) {
        if let Some(control) = &self.control
            && matches!(self.child.try_wait(), Ok(None))
            && std::fs::File::create(control.path().join("stop")).is_ok()
        {
            let until = Instant::now() + Duration::from_millis(250);
            while Instant::now() < until {
                if !matches!(self.child.try_wait(), Ok(None)) {
                    return;
                }
                std::thread::sleep(Duration::from_millis(10));
            }
        }
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}

impl Tools {
    fn spawn(&self, kind: Run) -> Result<Process, Box<dyn std::error::Error>> {
        let root = Path::new(self.root.trim()).canonicalize()?;
        let mut command = Command::new(self.python.trim());
        command
            .current_dir(root)
            .arg("-u")
            .arg("-m")
            .stdin(Stdio::null())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped());
        match kind {
            Run::Preview | Run::Pet => {
                let model = Path::new(self.model.trim()).canonicalize()?;
                if !model.is_file() {
                    return Err("请选择 model3.json 文件".into());
                }
                match kind {
                    Run::Preview => {
                        command.arg("drivers.live2d_runtime").arg(model);
                        if !self.motion.trim().is_empty() {
                            command.arg("--motion").arg(self.motion.trim());
                        }
                        for item in self
                            .parameters
                            .lines()
                            .map(str::trim)
                            .filter(|line| !line.is_empty())
                        {
                            let (name, value) = item.split_once('=').ok_or("参数格式为 ID=数值")?;
                            if name.trim().is_empty() || !value.trim().parse::<f64>()?.is_finite() {
                                return Err("参数名称或数值无效".into());
                            }
                            command.arg("--parameter").arg(format!(
                                "{}={}",
                                name.trim(),
                                value.trim()
                            ));
                        }
                    }
                    Run::Pet => {
                        command
                            .arg("drivers.desktop_pet.native_window")
                            .arg(model)
                            .arg("--behavior");
                    }
                    _ => unreachable!(),
                }
            }
            Run::Mic | Run::Audio | Run::Tts | Run::Asr => {
                let mode = match kind {
                    Run::Mic => "mic",
                    Run::Audio => "play",
                    Run::Tts => "tts",
                    _ => "asr",
                };
                command.arg("drivers.audio.studio").arg(mode);
                match kind {
                    Run::Tts => {
                        command.arg("--").arg(&self.text);
                    }
                    Run::Audio | Run::Asr => {
                        command.arg(Path::new(self.audio.trim()).canonicalize()?);
                    }
                    _ => {}
                }
            }
        }
        command.env("PYTHONIOENCODING", "utf-8");
        if std::env::var_os("LIVE2D_DATA_DIR").is_none()
            && let Some(directory) = crate::recent::settings_dir()
        {
            command.env("LIVE2D_DATA_DIR", directory);
        }
        let control = if matches!(kind, Run::Preview | Run::Pet) {
            let control = tempfile::tempdir()?;
            command.arg("--studio-control").arg(control.path());
            Some(control)
        } else {
            None
        };
        let mut child = command.spawn()?;
        let (send, messages) = mpsc::sync_channel(64);
        forward(child.stdout.take().expect("stdout is piped"), send.clone());
        forward(child.stderr.take().expect("stderr is piped"), send);
        Ok(Process {
            kind,
            child,
            messages,
            disconnected: false,
            control,
            ready: false,
            stop_requested: None,
            published: None,
        })
    }

    pub fn poll(&mut self, ctx: &egui::Context) {
        if self.children.is_empty() {
            return;
        }
        self.children.retain_mut(|process| {
            for _ in 0..64 {
                let message = match process.messages.try_recv() {
                    Ok(message) => message,
                    Err(mpsc::TryRecvError::Empty) => break,
                    Err(mpsc::TryRecvError::Disconnected) => {
                        process.disconnected = true;
                        break;
                    }
                };
                if message == "PYGMALION_PREVIEW_READY" || message.starts_with("LIVE2D_PET=") {
                    process.ready = true;
                }
                let event = serde_json::from_str::<serde_json::Value>(&message).ok();
                if process.kind == Run::Mic
                    && let Some(event) = &event
                    && let Some(volume) = event["volume"].as_f64()
                {
                    self.volume = volume.clamp(0.0, 1.0) as f32;
                    self.mouth = event["mouth_open"].as_f64().unwrap_or(0.0).clamp(0.0, 1.0) as f32;
                    continue;
                }
                if self.log.len() + message.len() > 48 * 1024 {
                    self.log.clear();
                }
                self.log.push_str(&message);
                self.log.push('\n');
            }
            if process
                .stop_requested
                .is_some_and(|at| at.elapsed() > Duration::from_secs(3))
            {
                self.status = "驱动未及时退出，已结束进程".into();
                return false;
            }
            match process.child.try_wait() {
                Ok(Some(status)) => {
                    self.status = format!("驱动已退出（{status}）");
                    !process.disconnected
                }
                Ok(None) => true,
                Err(error) => {
                    self.status = error.to_string();
                    false
                }
            }
        });
        if !self.children.iter().any(|process| process.kind == Run::Mic) {
            self.volume = 0.0;
            self.mouth = 0.0;
        }
        ctx.request_repaint_after(Duration::from_millis(100));
    }

    pub fn publish_motion(&mut self, frame: Vec<(&str, f64)>) {
        let Some(preview) = self
            .children
            .iter_mut()
            .find(|process| process.kind == Run::Preview)
        else {
            return;
        };
        if preview
            .published
            .as_ref()
            .is_some_and(|(at, _)| at.elapsed() < Duration::from_millis(32))
        {
            return;
        }
        let Some(control) = &preview.control else {
            return;
        };
        let values: std::collections::BTreeMap<_, _> = if self.link_timeline {
            frame.into_iter().collect()
        } else {
            Default::default()
        };
        let result = (|| -> std::io::Result<()> {
            let bytes = serde_json::to_vec(&values)?;
            if preview
                .published
                .as_ref()
                .is_some_and(|(_, last)| *last == bytes)
            {
                return Ok(());
            }
            let mut pending = tempfile::NamedTempFile::new_in(control.path())?;
            std::io::Write::write_all(&mut pending, &bytes)?;
            pending.persist(control.path().join("parameters.json"))?;
            preview.published = Some((Instant::now(), bytes));
            Ok(())
        })();
        if let Err(error) = result {
            self.status = format!("时间轴联动写入失败：{error}");
        }
    }

    fn controls(&mut self, ui: &mut egui::Ui, label: &str, kind: Run) {
        if let Some(index) = self.children.iter().position(|child| child.kind == kind) {
            let process = &mut self.children[index];
            if matches!(kind, Run::Preview | Run::Pet) {
                let state = if process.stop_requested.is_some() {
                    "正在停止"
                } else if process.ready {
                    "已就绪"
                } else {
                    "等待首帧"
                };
                ui.label(format!("{label} · {state} · PID {}", process.child.id()));
            }
            if ui
                .add_enabled(
                    process.stop_requested.is_none(),
                    egui::Button::new(format!("停止{label}")),
                )
                .clicked()
            {
                if let Some(control) = &process.control {
                    match std::fs::File::create(control.path().join("stop")) {
                        Ok(_) => process.stop_requested = Some(Instant::now()),
                        Err(error) => self.status = format!("发送停止指令失败：{error}"),
                    }
                } else {
                    self.children.remove(index);
                    self.status = format!("已停止{label}");
                }
            }
        } else if ui.button(format!("启动{label}")).clicked() {
            match self.spawn(kind) {
                Ok(process) => {
                    self.children.push(process);
                    self.status = format!("已启动{label}驱动");
                }
                Err(error) => self.status = format!("{label}启动失败：{error}"),
            }
        }
    }

    pub fn setup(&mut self, ui: &mut egui::Ui) {
        ui.collapsing("驱动环境", |ui| {
            ui.label("项目根目录");
            ui.text_edit_singleline(&mut self.root);
            ui.label("Python 可执行文件");
            ui.text_edit_singleline(&mut self.python);
        });
    }

    #[cfg(windows)]
    pub fn pet_running(&self) -> bool {
        self.children.iter().any(|process| {
            process.kind == Run::Pet && process.ready && process.stop_requested.is_none()
        })
    }

    #[cfg(windows)]
    pub fn stop_pet(&mut self) {
        if let Some(process) = self
            .children
            .iter_mut()
            .find(|process| process.kind == Run::Pet)
            && let Some(control) = &process.control
            && process.stop_requested.is_none()
        {
            match std::fs::File::create(control.path().join("stop")) {
                Ok(_) => process.stop_requested = Some(Instant::now()),
                Err(error) => self.status = format!("发送停止指令失败：{error}"),
            }
        }
    }

    pub fn pet_menu(&mut self, ui: &mut egui::Ui) {
        ui.menu_button("桌宠", |ui| {
            ui.label("模型文件路径（.model3.json）");
            ui.text_edit_singleline(&mut self.model);
            self.controls(ui, "桌宠", Run::Pet);
            self.feedback(ui);
        });
    }

    pub fn model_controls(&mut self, ui: &mut egui::Ui) {
        self.setup(ui);
        ui.label("Live2D 模型文件路径");
        ui.text_edit_singleline(&mut self.model);
        ui.label("预览参数（每行 ID=值）");
        ui.text_edit_multiline(&mut self.parameters);
        ui.label("模型动作（组名:索引，可选）");
        ui.text_edit_singleline(&mut self.motion);
        ui.checkbox(&mut self.link_timeline, "让编辑器时间轴驱动 Cubism");
        self.controls(ui, "Cubism 预览", Run::Preview);
        self.controls(ui, "桌宠", Run::Pet);
        self.feedback(ui);
    }

    pub fn voice_controls(&mut self, ui: &mut egui::Ui) {
        self.setup(ui);
        self.controls(ui, "本地麦克风", Run::Mic);
        ui.add(egui::ProgressBar::new(self.volume).text("麦克风音量"));
        ui.add(egui::ProgressBar::new(self.mouth).text("口型开度"));
        ui.label("音频文件路径");
        ui.text_edit_singleline(&mut self.audio);
        self.controls(ui, "音频播放", Run::Audio);
        self.controls(ui, "Whisper 转写", Run::Asr);
        ui.label("Edge TTS 文本（发送给语音服务）");
        ui.text_edit_multiline(&mut self.text);
        self.controls(ui, "语音朗读", Run::Tts);
        self.feedback(ui);
    }

    fn feedback(&mut self, ui: &mut egui::Ui) {
        ui.label(&self.status);
        if !self.log.is_empty() {
            ui.collapsing("驱动输出", |ui| {
                ui.add(
                    egui::TextEdit::multiline(&mut self.log)
                        .interactive(false)
                        .desired_rows(6),
                );
            });
        }
    }
}

fn forward(pipe: impl Read + Send + 'static, send: mpsc::SyncSender<String>) {
    std::thread::spawn(move || {
        let mut reader = BufReader::new(pipe);
        loop {
            let mut line = Vec::new();
            match reader.by_ref().take(8192).read_until(b'\n', &mut line) {
                Ok(0) | Err(_) => break,
                Ok(_) => {
                    let line = String::from_utf8_lossy(&line).trim_end().to_owned();
                    if matches!(
                        send.try_send(line),
                        Err(mpsc::TrySendError::Disconnected(_))
                    ) {
                        break;
                    }
                }
            }
        }
    });
}
