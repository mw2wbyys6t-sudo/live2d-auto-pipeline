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
        let exe_dir = std::env::current_exe()
            .ok()
            .and_then(|exe| exe.parent().map(Path::to_owned));
        let root = std::env::var_os("PYGMALION_ROOT")
            .map(PathBuf::from)
            .or_else(|| {
                exe_dir
                    .as_ref()
                    .map(|dir| dir.join("app"))
                    .filter(|path| path.join("drivers/live2d_runtime").is_dir())
            })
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
        let python = std::env::var("PYGMALION_PYTHON").unwrap_or_else(|_| {
            let mut candidates: Vec<PathBuf> = Vec::new();
            if let Some(dir) = &exe_dir {
                if cfg!(windows) {
                    candidates.push(dir.join("python/python.exe"));
                } else {
                    candidates.push(dir.join("python/bin/python3"));
                }
            }
            if cfg!(windows) {
                candidates.push(root.join(".venv-verify/Scripts/python.exe"));
                candidates.push(root.join(".venv/Scripts/python.exe"));
            } else {
                candidates.push(root.join(".venv-verify/bin/python"));
                candidates.push(root.join(".venv/bin/python"));
            }
            candidates
                .into_iter()
                .find(|p| p.is_file())
                .map(|p| p.to_string_lossy().into_owned())
                .unwrap_or_else(|| if cfg!(windows) { "python" } else { "python3" }.into())
        });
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
    pub(crate) fn clear_character(&mut self){
        self.model.clear();self.motion.clear();self.parameters.clear();self.audio.clear();
        self.text.clear();self.link_timeline=false;self.mouth=0.;self.log.clear();self.status.clear();
    }
    pub fn python_executable(&self) -> &str {
        &self.python
    }

    pub fn repo_root(&self) -> PathBuf {
        PathBuf::from(self.root.trim())
    }

    pub fn set_angle_xy(&mut self, angle_x: f32, angle_y: f32) {
        self.parameters = format!("ParamAngleX={angle_x:.1}\nParamAngleY={angle_y:.1}");
    }

    pub fn python_bin(&self) -> &str {
        &self.python
    }

    #[allow(dead_code)]
    pub fn is_pet_running(&self) -> bool {
        self.children
            .iter()
            .any(|p| p.kind == Run::Pet && p.stop_requested.is_none())
    }

    #[allow(dead_code)]
    pub fn launch_pet_with_options(
        &mut self,
        model: &str,
        topmost: bool,
        click_through: bool,
        max_instances: usize,
    ) -> Result<(), String> {
        if !model.trim().is_empty() {
            self.model = model.trim().to_owned();
        }
        let running = self
            .children
            .iter()
            .filter(|p| p.kind == Run::Pet && p.stop_requested.is_none())
            .count();
        let cap = max_instances.clamp(1, 8);
        if running >= cap {
            self.stop_pet();
        }
        match self.spawn_with_pet_opts(Run::Pet, topmost, click_through) {
            Ok(process) => {
                self.children.push(process);
                self.status = format!(
                    "已启动原生桌宠宿主进程（当前并发 {} / 上限 {cap}）",
                    running.min(cap.saturating_sub(1)) + 1
                );
                Ok(())
            }
            Err(error) => {
                let msg = error.to_string();
                self.status = format!("原生桌宠宿主启动失败：{msg}");
                Err(msg)
            }
        }
    }

    #[allow(dead_code)]
    pub fn stop_pet(&mut self) {
        for process in &mut self.children {
            if process.kind == Run::Pet && process.stop_requested.is_none() {
                if let Some(control) = &process.control {
                    match std::fs::File::create(control.path().join("stop")) {
                        Ok(_) => process.stop_requested = Some(Instant::now()),
                        Err(error) => self.status = format!("发送停止指令失败：{error}"),
                    }
                } else {
                    process.stop_requested = Some(Instant::now());
                }
            }
        }
    }

    fn spawn(&self, kind: Run) -> Result<Process, Box<dyn std::error::Error>> {
        self.spawn_with_pet_opts(kind, true, false)
    }

    fn spawn_with_pet_opts(
        &self,
        kind: Run,
        topmost: bool,
        click_through: bool,
    ) -> Result<Process, Box<dyn std::error::Error>> {
        let root = Path::new(self.root.trim()).canonicalize()?;
        let mut command = Command::new(self.python.trim());
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            command.creation_flags(0x08000000);
        }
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
                            .arg("--behavior")
                            .arg(if topmost { "--topmost" } else { "--no-topmost" });
                        if click_through {
                            command.arg("--click-through");
                        }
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
        let sep = if label.chars().next().is_some_and(|c| c.is_ascii()) {
            " "
        } else {
            ""
        };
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
                    egui::Button::new(format!("停止{sep}{label}")),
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
                    self.status = format!("已停止{sep}{label}");
                }
            }
        } else if ui.button(format!("启动{sep}{label}")).clicked() {
            match self.spawn(kind) {
                Ok(process) => {
                    self.children.push(process);
                    self.status = format!("已启动{sep}{label}驱动");
                }
                Err(error) => self.status = format!("{label}启动失败：{error}"),
            }
        }
    }

    pub fn setup(&mut self, ui: &mut egui::Ui) {
        ui.collapsing("驱动环境", |ui| {
            ui.label("项目根目录");
            ui.add(egui::TextEdit::singleline(&mut self.root).desired_width(f32::INFINITY));
            ui.label("Python 可执行文件");
            ui.add(egui::TextEdit::singleline(&mut self.python).desired_width(f32::INFINITY));
        });
    }

    #[cfg(windows)]
    pub fn pet_running(&self) -> bool {
        self.children.iter().any(|process| {
            process.kind == Run::Pet && process.ready && process.stop_requested.is_none()
        })
    }

    #[allow(dead_code)]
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
        ui.add_space(2.0);
        ui.label("Live2D 模型文件路径");
        ui.add(egui::TextEdit::singleline(&mut self.model).desired_width(f32::INFINITY));
        ui.label("预览参数（每行 ID=值）");
        ui.add(
            egui::TextEdit::multiline(&mut self.parameters)
                .desired_width(f32::INFINITY)
                .desired_rows(3),
        );
        ui.label("模型动作（组名:索引，可选）");
        ui.add(egui::TextEdit::singleline(&mut self.motion).desired_width(f32::INFINITY));
        ui.checkbox(&mut self.link_timeline, "让编辑器时间轴驱动 Cubism");
        ui.horizontal_wrapped(|ui| {
            self.controls(ui, "Cubism 预览", Run::Preview);
            self.controls(ui, "桌宠", Run::Pet);
        });
        self.feedback(ui);
    }

    pub fn voice_controls(&mut self, ui: &mut egui::Ui, consent: &crate::compliance::ConsentState) {
        self.setup(ui);
        ui.add_space(4.0);
        if consent.mic_local_consent {
            self.controls(ui, "本地麦克风", Run::Mic);
        } else {
            ui.add_enabled(false, egui::Button::new("启动本地麦克风"))
                .on_disabled_hover_text("请先在「设置/合规」授权仅本地麦克风分析");
            ui.label(
                egui::RichText::new("需在「设置/合规」开启本地麦克风授权。")
                    .size(10.5)
                    .color(crate::theme::status_warn()),
            );
        }
        ui.add_space(4.0);
        for (label, value) in [("麦克风音量", self.volume), ("口型开度", self.mouth)] {
            ui.horizontal(|ui| {
                ui.label(
                    egui::RichText::new(label)
                        .size(11.5)
                        .color(crate::theme::text_muted()),
                );
                ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                    ui.monospace(
                        egui::RichText::new(format!("{:.0}%", value * 100.0))
                            .size(11.0)
                            .color(crate::theme::text_secondary()),
                    );
                });
            });
            ui.add(
                egui::ProgressBar::new(value)
                    .desired_height(8.0)
                    .corner_radius(egui::CornerRadius::same(4))
                    .fill(crate::theme::accent_lavender()),
            );
            ui.add_space(2.0);
        }
        ui.add_space(4.0);
        ui.label("音频文件路径");
        ui.add(egui::TextEdit::singleline(&mut self.audio).desired_width(f32::INFINITY));
        ui.horizontal_wrapped(|ui| {
            self.controls(ui, "音频播放", Run::Audio);
            self.controls(ui, "Whisper 转写", Run::Asr);
        });
        ui.add_space(4.0);
        ui.label("Edge TTS 文本（LGPL-3.0 · 需联网发送给外部语音服务）");
        ui.add(
            egui::TextEdit::multiline(&mut self.text)
                .desired_width(f32::INFINITY)
                .desired_rows(3),
        );
        if consent.allow_network_tts {
            self.controls(ui, "语音朗读", Run::Tts);
        } else {
            ui.add_enabled(false, egui::Button::new("启动语音朗读（需联网授权）"))
                .on_disabled_hover_text("请在「设置/合规」开启 Edge-TTS 联网授权");
        }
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
