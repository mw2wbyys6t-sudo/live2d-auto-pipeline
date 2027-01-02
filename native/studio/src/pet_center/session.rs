//! File-based control for the independent Windows per-pixel Cubism host.
//! A pet can outlive the creator process; reattachment uses a fresh, per-slot
//! heartbeat. No PID-based killing and no unbounded stdout pipes.
use super::*;
use serde_json::{Value, json};
use std::{
    collections::HashMap,
    fs,
    process::{Child, Stdio},
    time::Duration,
};

#[derive(Serialize, Deserialize, Clone, Debug)]
#[serde(default)]
pub(super) struct Profile {
    pub height: u32,
    pub fps: u32,
    pub avoid_fullscreen: bool,
    pub scale: f32,
    pub start_on_login: bool,
}

impl Default for Profile {
    fn default() -> Self {
        Self {
            height: 500,
            fps: 30,
            avoid_fullscreen: true,
            scale: 1.0,
            start_on_login: false,
        }
    }
}

#[derive(Default, Deserialize)]
#[serde(default)]
struct Probe {
    state: String,
    role: String,
    pixels: usize,
    residual: usize,
}

#[derive(Deserialize)]
struct Choice {
    id: String,
    name: String,
    range: [f32; 3],
}

#[derive(Default, Deserialize)]
struct MouthCatalog {
    rig: String,
    items: Vec<Choice>,
}

#[derive(Default, Deserialize)]
#[serde(default)]
pub(super) struct Report {
    rig: String,
    mouth_map: HashMap<String,String>,
    mouth_manual: HashMap<String,String>,
    mouth_probe: Probe,
    mouth: f32,
    frame_ms: Option<f32>,
    mean_frame_ms: Option<f32>,
    #[cfg(test)]
    sent_us: u64,
    pub phase: String,
    pub model: String,
    pub pid: u32,
    pub frames: u64,
    pub parameters: usize,
    pub width: usize,
    pub height: usize,
    pub fps: u32,
    pub visible: bool,
    pub topmost: bool,
    pub click_through: bool,
    pub blocked: bool,
    pub tray: bool,
    pub scale: f32,
    pub motions: Vec<String>,
    pub expressions: Vec<String>,
    pub error: String,
    pub note: String,
    pub preview: u64,
    pub ack: String,
}

impl Report {
    pub fn ready(&self) -> bool {
        self.pid != 0 && self.frames > 0 && matches!(self.phase.as_str(), "ready" | "hidden")
    }
    pub fn busy(&self) -> bool {
        self.ready() || matches!(self.phase.as_str(), "loading" | "starting" | "stopping")
    }
}

fn root(id: &str) -> Result<PathBuf, String> {
    let id = workspace_store::validate_id(id)?;
    let ws = WorkspaceLayout::default_root().ok_or("未找到桌宠工作区")?;
    let dir = ws.join("pets").join("runtime").join(id);
    if dir.is_symlink() {
        return Err("桌宠配置目录不可为链接".into());
    }
    Ok(dir)
}

fn read_report(dir: &Path) -> Option<Report> {
    let file = dir.join("status.json");
    let meta = file.metadata().ok()?;
    if meta.len() > 256_000 || meta.modified().ok()?.elapsed().ok()? > Duration::from_secs(6) {
        return None;
    }
    workspace_store::read_json(&file).ok()
}

pub(super) fn active_on_disk(id: &str) -> bool {
    root(id)
        .ok()
        .and_then(|path| read_report(&path))
        .is_some_and(|r| r.busy())
}

fn send(id: &str, mut body: Value) -> Result<String, String> {
    let token = uuid::Uuid::new_v4().to_string();
    body["seq"] = json!(token);
    workspace_store::write_json_atomic(&root(id)?.join("action.json"), &body)
        .map_err(|e| format!("桌宠控制写入失败，请检查磁盘和权限 · {e}"))?;
    Ok(token)
}

#[allow(dead_code)]
pub(crate) fn stop_all() {
    let Some(ws) = WorkspaceLayout::default_root() else {
        return;
    };
    let Ok(items) = fs::read_dir(ws.join("pets/runtime")) else {
        return;
    };
    for item in items.flatten() {
        if let Ok(dir) = root(&item.file_name().to_string_lossy())
            && read_report(&dir).is_some_and(|r| r.busy())
        {
            let _ = fs::write(dir.join("stop"), []);
        }
    }
}

fn checked_manifest(model: &str) -> Result<PathBuf, String> {
    let path = Path::new(model.trim());
    if !model.trim().ends_with(".model3.json") || !path.is_file() {
        return Err("请选择已解包的 .model3.json，源文件未更改".into());
    }
    let bytes = path.metadata().map_err(|e| e.to_string())?.len();
    if !(16..=8_388_608).contains(&bytes) {
        return Err("模型清单为空或过大，请重新导出".into());
    }
    let raw = fs::read(path).map_err(|e| e.to_string())?;
    let doc: Value = serde_json::from_slice(raw.strip_prefix(&[0xef, 0xbb, 0xbf]).unwrap_or(&raw))
        .map_err(|_| "模型清单损坏，请重新导入或导出")?;
    let refs = &doc["FileReferences"];
    if doc["Version"] != 3
        || !refs["Moc"].is_string()
        || !refs["Textures"].as_array().is_some_and(|a| !a.is_empty())
    {
        return Err("需要版本 3 模型清单、MOC3 和贴图引用，请检查导出目录".into());
    }
    std::path::absolute(path).map_err(|e| e.to_string())
}

#[derive(Default)]
pub(super) struct Host {
    pub report: Report,
    catalog: MouthCatalog,
    search: String,
    slot: usize,
    child: Option<Child>,
    last_scan: Option<Instant>,
    started: Option<Instant>,
    last_mouth: Option<Instant>,
    last_watch: Option<Instant>,
    pub watching: bool,
    pub texture: Option<egui::TextureHandle>,
    frame: u64,
    pending: Option<(String, Instant)>,
}

impl Host {
    fn mapping(&mut self, ui: &mut egui::Ui, id: &str, action: &mut Option<Value>) {
        let r = &self.report;
        if r.rig.is_empty() {
            ui.small("当前桌宠未报告口型能力，重新启动该角色后可检测");
            return;
        }
        let roles = [("open", "张口"), ("form", "嘴角"), ("width", "宽窄"),
                     ("a","A"), ("i","I"), ("u","U"), ("e","E"), ("o","O")];
        let probe = &r.mouth_probe;
        let role = roles.iter().find(|(k,_)| *k == probe.role).map_or("嘴部",|x| x.1);
        let info = match probe.state.as_str() {
            "visible" => format!("{role} · {} 像素变化，复位残差 {}",probe.pixels,probe.residual),
            "missing" => format!("缺少{role}参数，可手动指定"),
            "no_change" => format!("{role}没有明显画面变化，检查关键形态或放大重测"),
            "unstable" => "画面未稳定，暂停动作后重测".into(),
            _ => "未能完成画面对比".into(),
        };
        if !r.mouth_map.contains_key("open") {
            ui.colored_label(egui::Color32::from_rgb(225,138,88),"找不到张口参数，请检查口型映射");
        }
        ui.push_id(("mouth",id), |ui| {
            ui.collapsing(format!("口型映射  ·  {info}"), |ui| {
                if self.catalog.rig != r.rig {
                    self.search.clear();
                    self.catalog = root(id).ok().and_then(|dir|{
                        let path = dir.join("mouth-catalog.json");
                        if path.metadata().ok()?.len() > 2_000_000 {return None;}
                        workspace_store::read_json::<MouthCatalog>(&path).ok()
                    }).filter(|c| c.rig == r.rig).unwrap_or_default();
                }
                ui.horizontal_wrapped(|ui|{
                    for (i,(_,title)) in roles.iter().enumerate() {
                        if ui.selectable_value(&mut self.slot,i,*title).clicked() {
                            self.search.clear();
                        }
                    }
                });
                let (key, title) = roles[self.slot];
                let selected = r.mouth_map.get(key).map(String::as_str).unwrap_or("");
                let hint = if r.mouth_manual.contains_key(key) {"手动"} else {"自动"};
                ui.small(format!("当前张口 {:.0}%   ·   {title}  {hint}   {}",100.*r.mouth,
                    if selected.is_empty() {"无映射"} else {selected}));
                if let Some(ms)=r.mean_frame_ms && self.last_mouth.is_some() {
                    ui.small(format!("参数发出到绘制约 {ms:.0} ms   ·   当前帧 {:.0} ms",r.frame_ms.unwrap_or(ms)))
                        .on_hover_text("测量起点为本机工作台发出参数，终点为桌宠提交画面。未包含扬声器或屏幕的物理延迟。");
                }
                ui.add_enabled_ui(self.pending.is_none(), |ui| {
                    ui.horizontal_wrapped(|ui|{
                        if ui.add_enabled(!selected.is_empty(),egui::Button::new("单独测试")).clicked() {
                            self.watching=true;
                            *action=Some(json!({"mouth_test":key}));
                        }
                        if ui.button("恢复自动识别").clicked() {
                            *action=Some(json!({"mouth_map":{},"rig":r.rig}));
                        }
                    });
                    if self.catalog.items.is_empty() {
                        ui.small("无法读取模型的参数列表");
                        return;
                    }
                    let mut chosen=None;
                    egui::ComboBox::from_id_salt("route").width(ui.available_width().min(300.))
                        .selected_text("选择模型参数…").show_ui(ui,|ui|{
                            ui.add(egui::TextEdit::singleline(&mut self.search).hint_text("按名称或 ID 查找"));
                            let query=self.search.trim().to_lowercase();
                            if ui.selectable_label(selected.is_empty(),"停用这个通道").clicked(){
                                chosen=Some(String::new());
                            }
                            for c in &self.catalog.items {
                                let name=format!("{}  {}",c.name,c.id);
                                if !query.is_empty() && !name.to_lowercase().contains(&query) {continue;}
                                let [lo,hi,rest]=c.range;
                                if ui.selectable_label(c.id==selected,format!("{name}    {lo:.2} ～ {hi:.2}"))
                                    .on_hover_text(format!("静止值 {rest:.2}")).clicked() {
                                    chosen=Some(c.id.clone());
                                }
                            }
                        });
                    if let Some(value)=chosen {
                        let mut map=r.mouth_manual.clone();
                        map.insert(key.into(),value);
                        *action=Some(json!({"mouth_map":map,"rig":r.rig}));
                    }
                });
                ui.small("测试会固定其他动作比较画面，请同时确认变化位置在嘴部。映射仅保存在此角色的本机设置中。");
            });
        });
    }

    fn launch(
        &mut self,
        pet: &PetInstance,
        profile: &Profile,
        tools: &Tools,
        budget: u8,
        reduce_motion: bool,
    ) -> Result<(), String> {
        if !cfg!(windows) {
            return Err("独立桌宠需要 Windows，当前可使用分层浮窗".into());
        }
        let dir = root(&pet.id)?;
        if self.report.busy() || read_report(&dir).is_some_and(|r| r.busy()) {
            return Err("已在运行或启动中，请先停止这个角色".into());
        }
        let model = checked_manifest(&pet.model_path)?;
        let app =
            std::path::absolute(tools.repo_root()).map_err(|_| "未找到应用目录，请检查运行环境")?;
        if !app.join("drivers/desktop_pet/pet_session.py").is_file() {
            return Err("桌宠运行组件不完整，请检查安装目录并修复安装".into());
        }
        fs::create_dir_all(&dir).map_err(|e| format!("无法创建桌宠工作目录 · {e}"))?;
        let opts = json!({"height":profile.height, "fps":profile.fps, "avoid_fullscreen":profile.avoid_fullscreen,
                "scale":profile.scale,"budget":budget, "reduce_motion":reduce_motion,
                "topmost":pet.topmost, "click_through":pet.click_through});
        workspace_store::write_json_atomic(&dir.join("options.json"), &opts)
            .map_err(|e| e.to_string())?;
        for name in [
            "stop",
            "status.json",
            "action.json",
            "watch",
            "mouth.json",
            "preview.bgra",
        ] {
            let file = dir.join(name);
            if file.is_file() {
                fs::remove_file(&file).map_err(|e| format!("无法更新桌宠会话 · {e}"))?;
            }
        }
        let output = fs::File::create(dir.join("runtime.log")).map_err(|e| e.to_string())?;
        let mut cmd = Command::new(tools.python_executable());
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            cmd.creation_flags(0x08000000);
        }
        let proc = cmd
            .current_dir(&app)
            .args(["-B", "-u", "-X", "utf8"])
            .arg(app.join("drivers/desktop_pet/launch.py"))
            .arg(&model)
            .args(["--independent", "--behavior", "--studio-control"])
            .arg(&dir)
            .arg(if pet.topmost {
                "--topmost"
            } else {
                "--no-topmost"
            })
            .env("OMP_NUM_THREADS", "1")
            .env("OPENBLAS_NUM_THREADS", "1")
            .env("LIVE2D_DATA_DIR", &dir)
            .stdin(Stdio::null())
            .stdout(Stdio::from(output.try_clone().map_err(|e| e.to_string())?))
            .stderr(Stdio::from(output))
            .spawn()
            .map_err(|e| format!("无法启动随包 Python，请检查运行环境 · {e}"))?;
        *self = Self {
            started: Some(Instant::now()),
            child: Some(proc),
            report: Report {
                phase: "starting".into(),
                ..Default::default()
            },
            ..Default::default()
        };
        Ok(())
    }
    fn poll(&mut self, id: &str, selected: bool, ctx: &egui::Context) {
        let interval = if selected && self.watching {
            if self.last_mouth.is_some() {21} else {120}
        } else if self.report.busy() {
            440
        } else {
            1200
        };
        if self
            .last_scan
            .is_some_and(|t| t.elapsed() < Duration::from_millis(interval))
        {
            return;
        }
        self.last_scan = Some(Instant::now());
        let Ok(dir) = root(id) else { return };
        if self
            .started
            .is_some_and(|t| t.elapsed() > Duration::from_secs(100))
        {
            if let Some(child) = &mut self.child {
                let _ = child.kill();
                let _ = child.wait();
            }
            self.child = None;
            self.started = None;
            self.report = Report {
                phase: "error".into(),
                error: "准备模型超时，请检查贴图、显卡及运行日志。".into(),
                ..Default::default()
            };
            return;
        }
        let exit = self
            .child
            .as_mut()
            .and_then(|p| p.try_wait().ok().flatten());
        if exit.is_some() {
            self.child = None;
            self.started = None;
        }
        if let Some(report) = read_report(&dir) {
            if report.ready() {
                self.started = None;
            }
            if self.report.phase != "stopping" || !report.busy() {
                self.report = report;
            }
        } else if self.started.is_none() && self.child.is_none() && self.report.busy() {
            self.report = Report {
                phase: "error".into(),
                error: "未收到桌宠心跳，请检查运行日志并重新启动".into(),
                ..Default::default()
            };
        }
        if let Some(exit) = exit
            && (!exit.success() || self.report.busy())
        {
            self.report.phase = "error".into();
            if self.report.error.is_empty() {
                self.report.error =
                    format!("宿主退出 {exit}，请检查模型、显卡和 runtime.log 后重试");
            }
        }
        if let Some((seq, t)) = &self.pending
            && (self.report.ack == *seq || t.elapsed() > Duration::from_secs(2))
        {
            self.pending = None;
        }
        if !selected || !self.report.ready() || !self.watching || self.report.phase == "hidden" {
            self.texture = None;
            self.frame = 0;
            return;
        }
        if self
            .last_watch
            .is_none_or(|t| t.elapsed() > Duration::from_millis(650))
        {
            // Windows may leave LastWriteTime unchanged when truncating
            // a file that is already empty. Write the observed frame count.
            if fs::write(dir.join("watch"), self.report.frames.to_le_bytes()).is_ok() {
                self.last_watch = Some(Instant::now());
            }
        }
        let r = &self.report;
        if r.preview <= self.frame
            || !(1..=1000).contains(&r.width)
            || !(1..=1000).contains(&r.height)
        {
            return;
        }
        let path = dir.join("preview.bgra");
        let size = r.width * r.height * 4;
        if path.metadata().is_ok_and(|m| m.len() == size as u64)
            && let Ok(mut pixels) = fs::read(path)
            && pixels.len() == size
        {
            for color in pixels.chunks_exact_mut(4) {
                color.swap(0, 2);
            }
            let frame = egui::ColorImage::from_rgba_premultiplied([r.width, r.height], &pixels);
            if let Some(tex) = &mut self.texture {
                tex.set(frame, egui::TextureOptions::LINEAR);
            } else {
                self.texture = Some(ctx.load_texture(
                    format!("pet-{id}"),
                    frame,
                    egui::TextureOptions::LINEAR,
                ));
            }
            self.frame = r.preview;
        }
    }
    pub fn command(&mut self, id: &str, body: Value) -> Result<(), String> {
        if !self.report.ready() {
            return Err("请先等待原生窗口完成首帧渲染".into());
        }
        let token = send(id, body)?;
        self.pending = Some((token, Instant::now()));
        Ok(())
    }
    fn stop(&mut self, id: &str) -> Result<(), String> {
        fs::write(root(id)?.join("stop"), []).map_err(|e| format!("停止失败 · {e}"))?;
        self.report.phase = "stopping".into();
        self.watching = false;
        Ok(())
    }
    fn mouth(&mut self, id: &str, pose:Option<&crate::param_mixer::RigParams>, face:bool) {
        if !self.report.ready() || pose.is_some() && self.last_mouth
            .is_some_and(|t| t.elapsed() < Duration::from_millis(14)) {
            return;
        }
        if let Ok(dir)=root(id) {
            let sent=std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH)
                .unwrap_or_default().as_micros().min(u64::MAX as u128) as u64;
            let mut packet=json!({"version":2,"active":pose.is_some(),"open":0.0,"sent_us":sent});
            if let Some(p)=pose {
                packet["open"]=p.mouth_open.clamp(0.,1.).into();
                packet["form"]=p.mouth_form.clamp(-1.,1.).into();
                packet["vowels"]=json!([p.vowel_a,p.vowel_i,p.vowel_u,p.vowel_e,p.vowel_o]);
                if face {
                    packet["face"]=json!({"ParamAngleX":p.angle_x,"ParamAngleY":p.angle_y,
                        "ParamAngleZ":p.angle_z,"ParamEyeLOpen":p.eye_l_open,"ParamEyeROpen":p.eye_r_open,
                        "ParamEyeBallX":p.eyeball_x,"ParamEyeBallY":p.eyeball_y,
                        "ParamBodyAngleX":p.body_angle_x, "ParamBodyAngleZ":p.body_angle_z,
                        "ParamBrowLY":p.brow_l_y, "ParamBrowRY":p.brow_r_y,
                        "ParamEyeLSmile":p.eye_l_smile,"ParamEyeRSmile":p.eye_r_smile,
                        "ParamCheekPuff":p.cheek_puff});
                }
            }
            if workspace_store::write_json_atomic(&dir.join("mouth.json"), &packet).is_ok() {
                self.last_mouth=pose.map(|_|Instant::now());
            }
        }
    }

}

#[derive(Default)]
pub(super) struct Sessions {
    pub hosts: HashMap<String, Host>,
    pub profiles: HashMap<String, Profile>,
    pub remove: Option<String>,
    pub floating_id: Option<String>,
    pub chat_hold: Option<(ExpressionPreset, Instant)>,
}

impl Sessions {
    pub fn poll(
        &mut self,
        pets: &mut [PetInstance],
        selected: usize,
        ctx: &egui::Context,
        floating: bool,
    ) {
        if !floating {
            self.floating_id = None;
        }
        for (idx, pet) in pets.iter_mut().enumerate() {
            let h = self.hosts.entry(pet.id.clone()).or_default();
            if idx != selected {
                h.watching = false;
            }
            h.poll(&pet.id, idx == selected, ctx);
            pet.active = h.report.ready() || self.floating_id.as_deref() == Some(pet.id.as_str());
            if h.report.busy() {
                ctx.request_repaint_after(Duration::from_millis(if h.watching {
                    125
                } else {
                    460
                }));
            }
        }
    }

    pub fn mouth(&mut self, pet:Option<&PetInstance>, pose:&crate::param_mixer::RigParams,
                 speaking:bool, face:bool) {
        let selected=pet.filter(|_| speaking || face).map(|p|p.id.as_str());
        for (id,host) in &mut self.hosts {
            if selected == Some(id.as_str()) {
                host.mouth(id,Some(pose),face);
            } else if host.last_mouth.is_some() {
                host.mouth(id,None,false);
            }
        }
    }
    pub fn show(
        &mut self,
        ui: &mut egui::Ui,
        pet: &mut PetInstance,
        tools: &Tools,
        settings: &AppSettings,
        floating: &mut crate::floating_pet::FloatingPetHost,
        has_layers: bool,
        trigger: &mut Option<crate::PathAction>,
        status: &mut String,
        dirty: &mut bool,
    ) {
        let id = &pet.id;
        let count =
            self.hosts.values().filter(|h| h.report.busy()).count() + usize::from(floating.open);
        let available = count < settings.max_concurrent_pets;
        let h = self.hosts.entry(id.clone()).or_default();
        let profile = self.profiles.entry(id.clone()).or_default();
        let has_model = !pet.model_path.trim().is_empty();
        if !h.report.busy() && (status.starts_with("停止请求") || status.starts_with("正在启动。"))
        {
            *status = "桌宠已停止，可重新部署。".into();
        } else if h.report.ready()
            && (status.starts_with("正在启动。")
                || (h.pending.is_none() && status.starts_with("控制已发送")))
        {
            *status = "已收到原生桌宠回报。右键角色或托盘可随时调整、退出。".into();
        }
        let mut action = None;
        let mut start = false;
        let mut stop = false;
        let mut update = false;
        let label = match h.report.phase.as_str() {
            "loading" | "starting" => "正在校验模型和准备首帧",
            "hidden" if h.report.blocked => "全屏避让中",
            "hidden" => "已隐藏",
            "ready" => "独立运行中",
            "error" => "启动失败",
            "stopping" => "正在停止",
            _ if has_model => "待启动",
            _ => "未选择模型",
        };
        ui.horizontal_wrapped(|ui| {
            ui.strong(&pet.display_name);
            theme::status_pill(ui, if h.report.ready() { Some(true) } else { None }, label);
            if h.report.busy() {
                if ui
                    .add_enabled(
                        h.report.phase != "stopping",
                        egui::Button::new("停止此桌宠"),
                    )
                    .clicked()
                {
                    stop = true;
                }
                if h.report.ready()
                    && ui
                        .button(if h.report.visible { "隐藏" } else { "显示" })
                        .clicked()
                {
                    action = Some(json!({"visible":!h.report.visible}));
                }
            } else {
                let ok = cfg!(windows) && has_model && available;
                if ui
                    .add_enabled(ok, theme::primary_btn("部署并启动", ok))
                    .on_hover_text(
                        "启动独立 Cubism 桌宠。退出工作台后，仍能通过角色右键和托盘控制。",
                    )
                    .on_disabled_hover_text(if !available {
                        "已达并发上限，请先停止其他实例"
                    } else if !cfg!(windows) {
                        "独立窗口目前支持 Windows"
                    } else {
                        "导入模型包，或在绑定页生成模型。未编译的图层可用分层浮窗。"
                    })
                    .clicked()
                {
                    start = true;
                }
                if ui.button("导入模型…").clicked() {
                    *trigger = Some(crate::PathAction::ImportModelPack);
                }
            }
        });
        if has_model {
            let name = Path::new(&pet.model_path)
                .file_name()
                .unwrap_or_default()
                .to_string_lossy();
            ui.small(format!("模型 · {name}"))
                .on_hover_text(&pet.model_path);
        }
        if !h.report.error.is_empty() {
            ui.colored_label(
                theme::status_warn(),
                format!("{}。原始文件未更改，可重新导入或重试。", h.report.error),
            );
            if let Ok(path) = root(id) {
                ui.small(format!("诊断日志 · {}", path.join("runtime.log").display()));
            }
        }
        if h.report.ready() {
            ui.horizontal_wrapped(|ui| {
                ui.small(format!(
                    "PID {} · {} 帧 · {} 参数 · {} 动作组 · {} 表情",
                    h.report.pid,
                    h.report.frames,
                    h.report.parameters,
                    h.report.motions.len(),
                    h.report.expressions.len()
                ));
                if ui.selectable_label(h.watching, "查看实机画面").clicked() {
                    h.watching = !h.watching;
                }
                if ui
                    .small_button("召回")
                    .on_hover_text("移回当前屏幕工作区并恢复交互")
                    .clicked()
                {
                    action =
                        Some(json!({"reset_position":true,"visible":true,"click_through":false}));
                    pet.click_through = false;
                    *dirty = true;
                }
                if !h.report.motions.is_empty() {
                    ui.menu_button("动作", |ui| {
                        for group in &h.report.motions {
                            if ui.button(group).clicked() {
                                action = Some(json!({"motion":group}));
                                ui.close();
                            }
                        }
                    });
                }
                if !h.report.expressions.is_empty() {
                    ui.menu_button("表情", |ui| {
                        egui::ScrollArea::vertical()
                            .max_height(230.)
                            .show(ui, |ui| {
                                for name in &h.report.expressions {
                                    if ui.button(name).clicked() {
                                        action = Some(json!({"expression":name}));
                                        ui.close();
                                    }
                                }
                            });
                    });
                }
            });
            h.mapping(ui,id,&mut action);
            if !h.report.note.is_empty() {
                ui.small(&h.report.note);
            }
            if h.pending.is_none() {
                update = false;
                if pet.topmost != h.report.topmost || pet.click_through != h.report.click_through {
                    pet.topmost = h.report.topmost;
                    pet.click_through = h.report.click_through;
                    *dirty = true;
                }
                if (profile.scale - h.report.scale).abs() > 0.001
                    && (0.45..=1.6).contains(&h.report.scale)
                {
                    profile.scale = h.report.scale;
                    *dirty = true;
                }
            }
        }
        ui.horizontal_wrapped(|ui| {
            update |= ui.checkbox(&mut pet.topmost, "置顶").changed();
            update |= ui
                .checkbox(&mut pet.click_through, "鼠标穿透")
                .on_hover_text("双击托盘图标显示，右键托盘图标可恢复交互")
                .changed();
            update |= ui
                .checkbox(&mut profile.avoid_fullscreen, "全屏避让")
                .changed();
            if update && self.floating_id.as_deref() == Some(id) {
                floating.topmost = pet.topmost;
                floating.click_through = pet.click_through;
            }
            let enabled = floating.open || has_layers && available;
            if ui
                .add_enabled(
                    enabled,
                    egui::Button::new(if floating.open {
                        "收回分层浮窗"
                    } else {
                        "当前图层浮窗"
                    }),
                )
                .on_hover_text("使用工作台当前分层预览，关闭工作台时一同关闭")
                .on_disabled_hover_text("需要先完成分层，并留有实例名额")
                .clicked()
            {
                if floating.open {
                    floating.close();
                    self.floating_id = None;
                } else {
                    floating.launch(&pet.display_name, pet.topmost, pet.click_through);
                    self.floating_id = Some(id.clone());
                }
            }
        });
        ui.collapsing("显示与性能", |ui| {
            ui.horizontal_wrapped(|ui| {
                update |= ui
                    .add(egui::Slider::new(&mut profile.scale, 0.45..=1.6).text("缩放"))
                    .changed();
                update |= ui
                    .add(egui::Slider::new(&mut profile.fps, 12..=60).text("活跃帧率"))
                    .changed();
                if ui
                    .add(egui::Slider::new(&mut profile.height, 200..=1000).text("窗口高度"))
                    .on_hover_text("重新启动此桌宠后生效")
                    .changed()
                {
                    *dirty = true;
                    update = true;
                }
                if h.report.ready() {
                    ui.small(format!(
                        "当前限帧 {} fps · 托盘{}",
                        h.report.fps,
                        if h.report.tray {
                            "已启用"
                        } else {
                            "不可用"
                        }
                    ));
                }
            });
            if floating.open {
                ui.horizontal_wrapped(|ui| {
                    ui.checkbox(&mut floating.auto_roam, "分层浮窗漫步");
                    if ui.small_button("跳一下").clicked() {
                        floating.trigger_jump();
                    }
                    if ui.small_button("边缘探头").clicked() {
                        floating.trigger_peek_edge();
                    }
                });
            }
            if cfg!(windows) {
                let mut login = profile.start_on_login;
                if ui
                    .add_enabled(
                        h.report.ready() || login,
                        egui::Checkbox::new(&mut login, "登录 Windows 后启动此桌宠"),
                    )
                    .on_disabled_hover_text("先成功部署一次，再选择是否随登录启动")
                    .on_hover_text(
                        "为当前用户添加专用启动快捷方式，取消勾选立即移除。不会复制模型。",
                    )
                    .changed()
                {
                    match configure_login(pet, tools, login, None) {
                        Ok(()) => {
                            profile.start_on_login = login;
                            *dirty = true;
                            *status = if login {
                                "已添加本角色的登录启动快捷方式"
                            } else {
                                "已移除登录启动快捷方式"
                            }
                            .into();
                        }
                        Err(msg) => *status = msg,
                    }
                }
            }
        });
        let reduced = crate::atelier::reduce_motion(ui.ctx());
        if update {
            *dirty = true;
            if h.report.ready() {
                action = Some(
                    json!({"topmost":pet.topmost,"click_through":pet.click_through,
                    "scale":profile.scale,"avoid_fullscreen":profile.avoid_fullscreen,
                    "height":profile.height,"fps":profile.fps,"reduce_motion":reduced,"budget":settings.pet_cpu_budget_pct}),
                );
            }
        }
        let result = if start {
            h.launch(pet, profile, tools, settings.pet_cpu_budget_pct, reduced)
                .map(|_| "正在启动。通过原生首帧验证后，可关闭工作台，右键角色或托盘退出。")
        } else if stop {
            h.stop(id).map(|_| "停止请求已发送，其他角色不受影响。")
        } else if let Some(cmd) = action {
            h.command(id, cmd).map(|_| "控制已发送，等待桌宠回报。")
        } else {
            return;
        };
        *status = result.map(String::from).unwrap_or_else(|e| e);
        ui.ctx().request_repaint();
    }
}

/// Called only after an explicit opt-in/opt-out. The optional directory is
/// supplied by the integration test to avoid changing real startup settings.
fn configure_login(
    pet: &PetInstance,
    tools: &Tools,
    enable: bool,
    isolated: Option<&Path>,
) -> Result<(), String> {
    let dir = root(&pet.id)?;
    let app = std::path::absolute(tools.repo_root()).map_err(|e| e.to_string())?;
    let py = Path::new(tools.python_executable()).with_file_name("pythonw.exe");
    let script = app.join("drivers/desktop_pet/launch.py");
    if enable
        && (!py.is_absolute()
            || !py.is_file()
            || !script.is_file()
            || !dir.join("options.json").is_file())
    {
        return Err("请用完整安装版部署后再设置登录启动。".into());
    }
    let model = if enable {
        checked_manifest(&pet.model_path)?
    } else {
        PathBuf::new()
    };
    let ps = PathBuf::from(std::env::var_os("SystemRoot").ok_or("未找到系统组件")?)
        .join("System32/WindowsPowerShell/v1.0/powershell.exe");
    let mut command = Command::new(ps);
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        command.creation_flags(0x08000000);
    }
    let status = command
        .args([
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            r#"
$ErrorActionPreference='Stop'
$shell=New-Object -ComObject WScript.Shell
$dir=$env:STUDIO_LINK_DIR
if(!$dir){$dir=[Environment]::GetFolderPath('Startup')}
if(!$dir -or !(Test-Path -LiteralPath $dir -PathType Container)){exit 2}
$file=Join-Path $dir ('Pygmalion-Pet-'+$env:STUDIO_LINK_ID+'.lnk')
$s=$shell.CreateShortcut($file)
$tag='Pygmalion Studio / Desktop Pet / '+$env:STUDIO_LINK_ID
if((Test-Path -LiteralPath $file) -and $s.Description -ne $tag){exit 3}
if($env:STUDIO_LINK_MODE -eq 'off'){
    if(Test-Path -LiteralPath $file){Remove-Item -LiteralPath $file}
    exit 0
}
$s.TargetPath=$env:STUDIO_LINK_PY
$s.Arguments=$env:STUDIO_LINK_ARGS
$s.WorkingDirectory=$env:STUDIO_LINK_ROOT
$s.Description=$tag
$s.Save()
$check=$shell.CreateShortcut($file)
if($check.TargetPath -ne $s.TargetPath -or $check.Arguments -ne $s.Arguments){exit 4}
"#,
        ])
        .env(
            "STUDIO_LINK_ARGS",
            format!(
                r#"-B -X utf8 "{}" "{}" --independent --behavior --studio-control "{}" --login"#,
                script.display(),
                model.display(),
                dir.display()
            ),
        )
        .env("STUDIO_LINK_ROOT", &app)
        .env("STUDIO_LINK_PY", py)
        .env("STUDIO_LINK_ID", &pet.id)
        .env("STUDIO_LINK_MODE", if enable { "on" } else { "off" })
        .env("STUDIO_LINK_DIR", isolated.unwrap_or_else(|| Path::new("")))
        .status()
        .map_err(|_| "系统快捷方式服务不可用")?;
    if status.success() {
        Ok(())
    } else {
        Err("启动快捷方式未更新，请检查同名文件与写入权限".into())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn new_manifest_is_not_a_running_instance() {
        let mut panel = PetCenterPanel {
            instances: vec![PetInstance::default()],
            roster_path: None,
            ..Default::default()
        };
        panel.register_imported_model("a/pet.model3.json");
        panel.register_imported_model("b/pet.model3.json");
        assert_eq!(panel.instances.len(), 2);
        assert!(panel.instances.iter().all(|p| !p.active));
        panel.register_imported_model("a/pet.model3.json");
        assert_eq!(panel.selected, 0);
        assert_eq!(panel.instances[1].model_path, "b/pet.model3.json");
        assert!(checked_manifest("bad.zip").is_err());
        assert!(root("../escape").is_err());
    }

    #[cfg(windows)]
    include!("session_probe.rs");

    #[cfg(windows)]
    #[test]
    #[ignore = "Uses a real Windows Cubism window with explicitly supplied model and staging area"]
    fn independent_native_session() {
        let path = std::env::var("STUDIO_REAL_PET_MODEL").unwrap();
        let dir = std::env::var("STUDIO_REAL_PET_TEST_ROOT").unwrap();
        assert_eq!(std::env::var("LOCALAPPDATA").unwrap(), dir);
        let pet = PetInstance {
            id: format!("probe_{}", uuid::Uuid::new_v4().simple()),
            model_path: path,
            topmost: false,
            ..Default::default()
        };
        let id = &pet.id;
        let target = root(id).unwrap();
        assert!(target.starts_with(&dir));
        struct Stop(PathBuf);
        impl Drop for Stop {
            fn drop(&mut self) {
                let _ = fs::write(self.0.join("stop"), []);
            }
        }
        let _stop = Stop(target.clone());
        let tools = Tools::default();
        let mut session = Host::default();
        let mut settings = Profile::default();
        settings.avoid_fullscreen = false;
        session.launch(&pet, &settings, &tools, 8, false).unwrap();
        let ctx = egui::Context::default();
        fn wait_for(h: &mut Host, id: &str, ctx: &egui::Context, f: impl Fn(&Host) -> bool) {
            let until = Instant::now() + Duration::from_secs(45);
            loop {
                h.poll(id, true, ctx);
                assert!(h.report.error.is_empty(), "{}", h.report.error);
                if f(h) {
                    break;
                }
                assert!(Instant::now() < until, "{}", h.report.phase);
                std::thread::sleep(Duration::from_millis(110));
            }
        }
        wait_for(&mut session, id, &ctx, |h| h.report.ready());
        let pid = session.report.pid;
        let frames = session.report.frames;
        println!("host {pid} ready at frame {frames} in {}", target.display());
        assert!(session.report.tray);
        assert!(session.report.parameters > 0);
        let scratch = tempfile::tempdir_in(&target).unwrap();
        configure_login(&pet, &tools, true, Some(scratch.path())).unwrap();
        assert_eq!(std::fs::read_dir(scratch.path()).unwrap().count(), 1);
        configure_login(&pet, &tools, false, Some(scratch.path())).unwrap();
        assert_eq!(std::fs::read_dir(scratch.path()).unwrap().count(), 0);
        // Detach completely. Simulate relaunch by attaching a fresh controller.
        drop(session);
        let mut host = Host::default();
        wait_for(&mut host, id, &ctx, |h| {
            h.report.ready() && h.report.frames > frames
        });
        assert_eq!(host.report.pid, pid);
        assert!(host.launch(&pet, &settings, &tools, 8, false).is_err());
        host.watching = true;
        host.command(id, json!({"emotion":"happy","motion":"wave","scale":0.85}))
            .unwrap();
        wait_for(&mut host, id, &ctx, |h| {
            h.pending.is_none() && h.texture.is_some()
        });
        assert_eq!(host.report.scale, 0.85);
        if let Some(path) = std::env::var_os("STUDIO_VOICE_PROBE") {
            exercise_voice(&mut host, id, &ctx, &target, &PathBuf::from(path));
        }
        let options: Value = workspace_store::read_json(&target.join("options.json")).unwrap();
        assert_eq!(options["scale"], json!(0.85));
        assert!(options.get("emotion").is_none());
        assert!(options.get("motion").is_none());
        host.command(id, json!({"visible":false})).unwrap();
        wait_for(&mut host, id, &ctx, |h| h.report.phase == "hidden");
        let hidden = host.report.frames;
        std::thread::sleep(Duration::from_secs(2));
        host.poll(id, true, &ctx);
        assert_eq!(host.report.frames, hidden);
        host.command(id, json!({"visible":true})).unwrap();
        wait_for(&mut host, id, &ctx, |h| h.report.frames > hidden);
        host.stop(id).unwrap();
        wait_for(&mut host, id, &ctx, |h| h.report.phase == "stopped");
        println!(
            "same PID after reattach, tray, live texture, command ACK, hidden at {hidden}, restored, stopped"
        );
    }
}
