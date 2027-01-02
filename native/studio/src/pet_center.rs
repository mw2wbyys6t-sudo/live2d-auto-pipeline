use std::{
    path::{Path, PathBuf},
    process::Command,
    sync::{Arc, mpsc},
    time::{Instant, SystemTime, UNIX_EPOCH},
};

use eframe::egui::{self, CornerRadius, Margin, RichText, Stroke};
use serde::{Deserialize, Serialize};

use crate::{
    compliance::{ConsentState, EventLog, LogLevel},
    i18n::Lang,
    inference::Segmentation,
    live_preview::LivePreview,
    param_mixer::{ExpressionPreset, LipSyncInput},
    runtime_tools::Tools,
    theme,
    voice_presets::{
        BUILTIN_VOICE_PRESETS, VOICE_CATEGORIES, find_builtin_preset, matches_voice_filter,
    },
    workspace_store::{self, AppSettings, WorkspaceLayout},
};

mod session;
mod playback;
mod speech;
#[allow(unused_imports)]
pub(crate) use session::stop_all as stop_all_hosts;
pub const PET_STATES: [&str; 10] = [
    "idle", "walk", "sit", "pick", "drag", "fall", "stroke", "jump", "hide", "alarm",
];

pub(crate) fn state_name(state:&str)->&str {
    match state {
        "idle"=>"待机","walk"=>"走动","sit"=>"坐下","pick"=>"拎起","drag"=>"拖动",
        "fall"=>"下落","stroke"=>"抚摸","jump"=>"跳跃","hide"=>"隐藏","alarm"=>"提醒",
        _=>state,
    }
}

pub const VISEMES: [&str; 5] = ["A", "I", "U", "E", "O"];

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(default)]
pub struct PetInstance {
    pub id: String,
    pub display_name: String,
    pub model_path: String,
    pub active: bool,
    pub state: String,
    pub topmost: bool,
    pub click_through: bool,
}

impl Default for PetInstance {
    fn default() -> Self {
        Self {
            id: "pet_default".into(),
            display_name: "默认桌宠".into(),
            model_path: String::new(),
            active: false,
            state: "idle".into(),
            topmost: true,
            click_through: false,
        }
    }
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Serialize, Deserialize)]
pub enum TtsEngine {
    #[default]
    LocalNeural,
    VoiceClone,
    LocalPiper,
    LocalVoicevox,
    EdgeTtsOnline,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
#[serde(default)]
struct PersistedRoster {
    speech: speech::Settings,
    instances: Vec<PetInstance>,
    selected_id: String,
    profiles: std::collections::HashMap<String,session::Profile>,
    tts_engine: TtsEngine,
    volume: f32,
    muted: bool,
    show_subtitle: bool,
    voice_name: String,
    speech_speed: f32,
    clone_tau: f32,
}

#[derive(Clone, Debug, Deserialize)]
pub struct AudioLipSyncFrame {
    #[allow(dead_code)]
    pub t: f32,
    pub mouth_open: f32,
    pub viseme: usize,
    pub a: f32,
    pub i: f32,
    pub u: f32,
    pub e: f32,
    pub o: f32,
}

#[derive(Clone, Debug, Deserialize)]
pub struct AudioLipSyncTimeline {
    pub fps: f32,
    pub duration_sec: f32,
    pub frames: Vec<AudioLipSyncFrame>,
}

#[derive(Clone, Debug, Default, Deserialize)]
#[serde(default)]
pub struct ClonedVoiceProfile {
    pub voice_id: String,
    pub display_name: String,
    pub base_voice: String,
    pub tau: f32,
    pub source_kind: String,
    pub reference_filename: String,
}

#[derive(Clone, Debug, Default)]
pub struct LastSynthSummary {
    pub wav_path: String,
    pub duration_sec: f32,
    pub rms_dbfs: f32,
    pub median_f0_hz: f32,
    pub src_cosine: Option<f32>,
    pub cloned_cosine: Option<f32>,
    pub mode_label: String,
    pub playback_note: String,
}

#[derive(Debug)]
enum VoiceJobResult {
    Listed {
        cloned: Vec<ClonedVoiceProfile>,
        error: Option<String>,
    },
    Cloned {
        profile: Option<ClonedVoiceProfile>,
        elapsed_ms: f32,
        error: Option<String>,
    },
    Deleted {
        voice_id: String,
        deleted: bool,
        error: Option<String>,
    },
    Synthesized {
        text: String,
        summary: Option<LastSynthSummary>,
        lip_sync: Option<AudioLipSyncTimeline>,
        error: Option<String>,
    },
}

#[derive(Clone, Debug, Default)]
pub struct LipSyncPlayer {
    pub active: bool,
    pub visemes: Vec<usize>,
    pub audio_frames: Vec<AudioLipSyncFrame>,
    pub audio_fps: f32,
    pub current_vowels: Option<[f32; 5]>,
    pub text: String,
    pub elapsed: f32,
    pub duration: f32,
    pub current_viseme: Option<usize>,
    pub mouth_open: f32,
}

impl LipSyncPlayer {
    pub fn start(&mut self, text: &str) {
        let mut seq = Vec::new();
        for ch in text.chars() {
            if ch.is_whitespace() || ch.is_ascii_punctuation() {
                continue;
            }
            let idx = match ch.to_ascii_lowercase() {
                'a' | '啊' | '哈' | '发' | '大' | '那' | '他' => 0,
                'i' | 'y' | '一' | '你' | '里' | '起' | '喜' => 1,
                'u' | 'w' | '五' | '不' | '出' | '住' | '入' => 2,
                'e' | '的' | '了' | '这' | '热' | '可' | '得' => 3,
                'o' | '我' | '哦' | '多' | '好' | '说' | '做' => 4,
                other => (other as usize) % VISEMES.len(),
            };
            seq.push(idx);
        }
        if seq.is_empty() {
            seq.push(0);
        }
        self.audio_frames.clear();
        self.audio_fps = 30.0;
        self.current_vowels = None;
        self.duration = (seq.len() as f32 * 0.14).clamp(0.6, 12.0);
        self.visemes = seq;
        self.text = text.trim().to_owned();
        self.elapsed = 0.0;
        self.active = true;
        self.step(0.0);
    }

    pub fn start_audio_timeline(&mut self, text: &str, timeline: AudioLipSyncTimeline) {
        if timeline.frames.is_empty() {
            self.stop();
            self.audio_frames.clear();
            return;
        }
        let fps = timeline.fps.clamp(10.0, 60.0);
        let dur = if timeline.duration_sec > 0.05 {
            timeline.duration_sec
        } else {
            timeline.frames.len() as f32 / fps
        };
        self.visemes.clear();
        self.audio_frames = timeline.frames;
        self.audio_fps = fps;
        self.duration = dur;
        self.text = text.trim().to_owned();
        self.elapsed = 0.0;
        self.active = true;
        self.step(0.0);
    }

    pub fn is_audio_driven(&self) -> bool {
        !self.audio_frames.is_empty()
    }

    pub fn step(&mut self, dt: f32) {
        if !self.active {
            self.mouth_open = 0.0;
            self.current_viseme = None;
            self.current_vowels = None;
            return;
        }
        self.elapsed += dt.max(0.0);
        if self.elapsed >= self.duration {
            self.active = false;
            self.mouth_open = 0.0;
            self.current_viseme = None;
            self.current_vowels = None;
            return;
        }
        if !self.audio_frames.is_empty() {
            let idx = ((self.elapsed * self.audio_fps).floor() as usize)
                .min(self.audio_frames.len().saturating_sub(1));
            if let Some(frame) = self.audio_frames.get(idx) {
                self.mouth_open = frame.mouth_open.clamp(0.0, 1.0);
                self.current_viseme = if self.mouth_open > 0.05 {
                    Some(frame.viseme.min(VISEMES.len() - 1))
                } else {
                    None
                };
                self.current_vowels = Some([
                    frame.a.clamp(0.0, 1.0),
                    frame.i.clamp(0.0, 1.0),
                    frame.u.clamp(0.0, 1.0),
                    frame.e.clamp(0.0, 1.0),
                    frame.o.clamp(0.0, 1.0),
                ]);
            }
            return;
        }
        if self.visemes.is_empty() {
            self.mouth_open = 0.0;
            self.current_viseme = None;
            self.current_vowels = None;
            return;
        }
        let progress = (self.elapsed / self.duration.max(0.01)).clamp(0.0, 0.9999);
        let idx = ((progress * self.visemes.len() as f32) as usize).min(self.visemes.len() - 1);
        let local_phase = (progress * self.visemes.len() as f32).fract();
        let envelope = (local_phase * std::f32::consts::PI).sin().max(0.0);
        self.current_viseme = Some(self.visemes[idx]);
        self.mouth_open = (0.18 + 0.82 * envelope).clamp(0.0, 1.0);
        self.current_vowels = None;
    }

    pub fn stop(&mut self) {
        self.active = false;
        self.mouth_open = 0.0;
        self.current_viseme = None;
        self.current_vowels = None;
    }

    pub fn to_lip_sync_input(&self) -> LipSyncInput {
        let vowel = self
            .current_viseme
            .and_then(|idx| VISEMES.get(idx))
            .and_then(|s| s.chars().next());
        LipSyncInput {
            active: self.active,
            mouth_open: self.mouth_open,
            vowel,
            vowels: self.current_vowels,
        }
    }
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub enum PetRightTab {
    #[default]
    Voice,
    Chat,
}

pub struct PetCenterPanel {
    sessions: session::Sessions,
    compact_tools:bool,
    pub right_tab: PetRightTab,
    pub instances: Vec<PetInstance>,
    pub selected: usize,
    pub new_name: String,
    pub tts_engine: TtsEngine,
    pub volume: f32,
    pub muted: bool,
    pub show_subtitle: bool,
    pub voice_name: String,
    pub voice_category: String,
    pub voice_search: String,
    pub speech_speed: f32,
    pub clone_tau: f32,
    pub subtitle_preview: String,
    pub status: String,
    pub lip_sync: LipSyncPlayer,
    pub link_capture: bool,
    transport: speech::Transport,
    // Voice cloning workbench state
    pub cloned_voices: Vec<ClonedVoiceProfile>,
    pub clone_ref_audio: String,
    pub clone_voice_id: String,
    pub clone_display_name: String,
    pub clone_base_voice: String,
    pub blend_voice_id: String,
    pub blend_display_name: String,
    pub blend_source_a: String,
    pub blend_source_b: String,
    pub blend_alpha: f32,
    pub last_synth: Option<LastSynthSummary>,
    voice_job_busy: bool,
    synth_pending: bool,
    voice_job_label: String,
    voice_job_rx: Option<mpsc::Receiver<VoiceJobResult>>,
    voices_bootstrapped: bool,
    pet_pos: egui::Vec2,
    fall_velocity: f32,
    stage_elapsed: f32,
    next_id_seq: usize,
    last_tick: Instant,
    roster_path: Option<PathBuf>,
    voices_dir: Option<PathBuf>,
    voice_cache_dir: Option<PathBuf>,
}

impl Default for PetCenterPanel {
    fn default() -> Self {
        Self::at_role(None)
    }
}
impl PetCenterPanel {
    pub(crate) fn role_work_pending(&self)->bool { self.voice_job_busy || self.synth_pending }
    pub(crate) fn save_role(&self)->std::io::Result<()>{
        if let Some(p)=&self.roster_path{self.save_roster_to(p)?;}
        Ok(())
    }
    pub(crate) fn at_role(role:Option<&Path>) -> Self{
        let ws_root = WorkspaceLayout::default_root();
        let roster_path = role.map(|p|p.join("pet.json")).or_else(||ws_root.as_ref().map(|r| r.join("pets").join("roster.json")));
        let voices_dir = ws_root.as_ref().map(|r| r.join("voices"));
        let voice_cache_dir = ws_root.as_ref().map(|r| r.join("cache").join("voice_out"));
        let mut panel = Self {
            sessions: session::Sessions::default(),
            compact_tools:false,
            right_tab: PetRightTab::Voice,
            instances: vec![PetInstance::default()],
            selected: 0,
            new_name: String::new(),
            tts_engine: TtsEngine::LocalNeural,
            volume: 0.85,
            muted: false,
            show_subtitle: true,
            voice_name: "loli_soft".into(),
            voice_category: "all".into(),
            voice_search: String::new(),
            speech_speed: 1.0,
            clone_tau: 0.3,
            subtitle_preview: String::new(),
            status: "选择已编译的模型，或先试用工作台的分层浮窗。".into(),
            lip_sync: LipSyncPlayer::default(),
            link_capture: false,
            transport: Default::default(),
            cloned_voices: Vec::new(),
            clone_ref_audio: String::new(),
            clone_voice_id: "my_voice_01".into(),
            clone_display_name: "我的克隆音色".into(),
            clone_base_voice: "auto".into(),
            blend_voice_id: "blend_voice_01".into(),
            blend_display_name: "融合音色".into(),
            blend_source_a: String::new(),
            blend_source_b: String::new(),
            blend_alpha: 0.5,
            last_synth: None,
            voice_job_busy: false,
            synth_pending: false,
            voice_job_label: String::new(),
            voice_job_rx: None,
            voices_bootstrapped: false,
            pet_pos: egui::vec2(0.5, 0.72),
            fall_velocity: 0.0,
            stage_elapsed: 0.0,
            next_id_seq: 2,
            last_tick: Instant::now(),
            roster_path: roster_path.clone(),
            voices_dir,
            voice_cache_dir,
        };
        if role.is_some(){
            let id=panel.next_unique_id();
            panel.instances[0].id=id;
            panel.voice_cache_dir=role.map(|p|p.join("voice_out"));
        }
        if let Some(path) = roster_path
            && let Ok(loaded) = Self::load_roster_from(&path)
        {
            if !loaded.instances.is_empty() {
                panel.instances = loaded.instances;
                panel.sessions.profiles = loaded.profiles;
                for p in &mut panel.instances {p.active=false;}
                panel.selected=panel.instances.iter().position(|p|p.id==loaded.selected_id).unwrap_or(0);
                panel.next_id_seq = panel.instances.len() + 1;
            }
            panel.transport.settings = loaded.speech.valid();
            panel.tts_engine = loaded.tts_engine;
            panel.volume = if loaded.volume >= 0.0 {
                loaded.volume.clamp(0.0, 1.0)
            } else {
                0.85
            };
            panel.muted = loaded.muted;
            panel.show_subtitle = loaded.show_subtitle;
            if !loaded.voice_name.trim().is_empty() && loaded.voice_name.trim() != "default" {
                panel.voice_name = loaded.voice_name;
            }
            if loaded.speech_speed >= 0.5 && loaded.speech_speed <= 2.0 {
                panel.speech_speed = loaded.speech_speed;
            }
            if loaded.clone_tau > 0.0 && loaded.clone_tau <= 1.0 {
                panel.clone_tau = loaded.clone_tau;
            }
        }
        panel
    }
}

fn run_studio_voice_cli(
    python: &str,
    repo_root: &Path,
    voices_dir: &Path,
    args: &[String],
) -> Result<serde_json::Value, String> {
    let script = repo_root.join("scripts").join("studio_voice.py");
    if !script.is_file() {
        return Err(format!("未找到语音桥接脚本：{}", script.display()));
    }
    let mut cmd = Command::new(python);
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        cmd.creation_flags(0x0800_0000);
    }
    cmd.current_dir(repo_root)
        .env("PYTHONIOENCODING", "utf-8")
        .arg("-u")
        .arg(&script)
        .arg("--voices-dir")
        .arg(voices_dir);
    // Keep speech text off the process command line.
    let out = if args.first().is_some_and(|a| a=="synthesize") && args.get(1).is_some_and(|a| a=="--text") {
        use std::io::Write;
        use std::process::Stdio;
        let text=args.get(2).filter(|s|s.len()<=65536).ok_or("台词过长，请分段合成")?;
        let mut child=cmd.arg("synthesize").arg("--text-stdin").args(&args[3..])
            .stdin(Stdio::piped()).stdout(Stdio::piped()).stderr(Stdio::piped()).spawn()
            .map_err(|e|format!("无法启动本地语音服务 · {e}"))?;
        if let Some(mut pipe)=child.stdin.take() && pipe.write_all(text.as_bytes()).is_err(){
            let _=child.kill(); let _=child.wait();
            return Err("无法发送台词，请检查本地引擎".into());
        }
        child.wait_with_output()
    } else {
        cmd.args(args).output()
    }.map_err(|e| format!("本地语音服务不可用 · {e}"))?;
    let stdout = String::from_utf8_lossy(&out.stdout);
    let stderr = String::from_utf8_lossy(&out.stderr);
    let parsed = stdout
        .lines()
        .rev()
        .find_map(|line| serde_json::from_str::<serde_json::Value>(line.trim()).ok());
    match parsed {
        Some(val) => {
            if val["ok"].as_bool() == Some(true) {
                Ok(val)
            } else {
                let err = val["error"]
                    .as_str()
                    .map(str::to_owned)
                    .unwrap_or_else(|| format!("语音引擎返回失败 ({})", out.status));
                Err(err)
            }
        }
        None => {
            let tail = stderr.trim();
            if tail.is_empty() {
                Err(format!("语音引擎未返回有效 JSON ({})", out.status))
            } else {
                Err(format!("语音引擎执行异常：{tail}"))
            }
        }
    }
}

impl PetCenterPanel {
    fn load_roster_from(path: &Path) -> std::io::Result<PersistedRoster> {
        workspace_store::read_json(path)
    }

    fn save_roster_to(&self, path: &Path) -> std::io::Result<()> {
        let payload = PersistedRoster {
            speech: self.transport.settings,
            instances: self.instances.clone(),
            selected_id: self.instances.get(self.selected).map(|p|p.id.clone()).unwrap_or_default(),
            profiles: self.sessions.profiles.clone(),
            tts_engine: self.tts_engine,
            volume: self.volume,
            muted: self.muted,
            show_subtitle: self.show_subtitle,
            voice_name: self.voice_name.clone(),
            speech_speed: self.speech_speed,
            clone_tau: self.clone_tau,
        };
        workspace_store::write_json_atomic(path, &payload)
    }

    fn persist(&self, log: &mut EventLog) {
        let Some(path) = &self.roster_path else {
            return;
        };
        if let Err(err) = self.save_roster_to(path) {
            log.push(LogLevel::Warn, "PET", format!("保存桌宠名单失败：{err}"));
        }
    }

    fn resolved_voices_dir(&self) -> PathBuf {
        self.voices_dir
            .clone()
            .unwrap_or_else(|| std::env::temp_dir().join("pygmalion_voices"))
    }

    fn resolved_cache_dir(&self) -> PathBuf {
        self.voice_cache_dir
            .clone()
            .unwrap_or_else(|| std::env::temp_dir().join("pygmalion_voice_out"))
    }

    fn spawn_refresh_voices(&mut self, tools: &Tools) {
        if self.voice_job_busy {
            return;
        }
        let python = tools.python_executable().to_owned();
        let root = tools.repo_root();
        let voices_dir = self.resolved_voices_dir();
        let (tx, rx) = mpsc::channel();
        self.voice_job_rx = Some(rx);
        self.voice_job_busy = true;
        self.voice_job_label = "正在读取本地音色库…".into();
        std::thread::spawn(move || {
            let args = vec!["list-voices".into()];
            let res = match run_studio_voice_cli(&python, &root, &voices_dir, &args) {
                Ok(val) => {
                    let cloned = serde_json::from_value::<Vec<ClonedVoiceProfile>>(
                        val["cloned"].clone(),
                    )
                    .unwrap_or_default();
                    VoiceJobResult::Listed {
                        cloned,
                        error: None,
                    }
                }
                Err(err) => VoiceJobResult::Listed {
                    cloned: Vec::new(),
                    error: Some(err),
                },
            };
            let _ = tx.send(res);
        });
    }

    fn spawn_clone_voice(&mut self, tools: &Tools, consent_confirmed: bool) {
        if self.voice_job_busy || !consent_confirmed {
            return;
        }
        let python = tools.python_executable().to_owned();
        let root = tools.repo_root();
        let voices_dir = self.resolved_voices_dir();
        let vid = self.clone_voice_id.trim().to_owned();
        let name = if self.clone_display_name.trim().is_empty() {
            vid.clone()
        } else {
            self.clone_display_name.trim().to_owned()
        };
        let ref_audio = self.clone_ref_audio.trim().to_owned();
        let base = self.clone_base_voice.trim().to_owned();
        let tau = self.clone_tau;
        let (tx, rx) = mpsc::channel();
        self.voice_job_rx = Some(rx);
        self.voice_job_busy = true;
        self.voice_job_label = format!("正在提取参考音频声纹（{vid}）…");
        std::thread::spawn(move || {
            let args = vec![
                "clone".into(),
                "--voice-id".into(),
                vid,
                "--name".into(),
                name,
                "--ref-audio".into(),
                ref_audio,
                "--base-voice".into(),
                if base.is_empty() { "auto".into() } else { base },
                "--tau".into(),
                format!("{tau:.2}"),
                "--consent-confirmed".into(),
            ];
            let res = match run_studio_voice_cli(&python, &root, &voices_dir, &args) {
                Ok(val) => VoiceJobResult::Cloned {
                    profile: serde_json::from_value::<ClonedVoiceProfile>(val["profile"].clone())
                        .ok(),
                    elapsed_ms: val["elapsed_ms"].as_f64().unwrap_or(0.0) as f32,
                    error: None,
                },
                Err(err) => VoiceJobResult::Cloned {
                    profile: None,
                    elapsed_ms: 0.0,
                    error: Some(err),
                },
            };
            let _ = tx.send(res);
        });
    }

    fn spawn_blend_voices(&mut self, tools: &Tools, consent_confirmed: bool) {
        if self.voice_job_busy || !consent_confirmed {
            return;
        }
        let python = tools.python_executable().to_owned();
        let root = tools.repo_root();
        let voices_dir = self.resolved_voices_dir();
        let vid = self.blend_voice_id.trim().to_owned();
        let name = if self.blend_display_name.trim().is_empty() {
            vid.clone()
        } else {
            self.blend_display_name.trim().to_owned()
        };
        let src_a = self.blend_source_a.clone();
        let src_b = self.blend_source_b.clone();
        let alpha = self.blend_alpha;
        let tau = self.clone_tau;
        let (tx, rx) = mpsc::channel();
        self.voice_job_rx = Some(rx);
        self.voice_job_busy = true;
        self.voice_job_label = format!("正在融合音色 {src_a} + {src_b}…");
        std::thread::spawn(move || {
            let args = vec![
                "blend".into(),
                "--voice-id".into(),
                vid,
                "--name".into(),
                name,
                "--source-a".into(),
                src_a,
                "--source-b".into(),
                src_b,
                "--alpha".into(),
                format!("{alpha:.2}"),
                "--tau".into(),
                format!("{tau:.2}"),
                "--consent-confirmed".into(),
            ];
            let res = match run_studio_voice_cli(&python, &root, &voices_dir, &args) {
                Ok(val) => VoiceJobResult::Cloned {
                    profile: serde_json::from_value::<ClonedVoiceProfile>(val["profile"].clone())
                        .ok(),
                    elapsed_ms: 0.0,
                    error: None,
                },
                Err(err) => VoiceJobResult::Cloned {
                    profile: None,
                    elapsed_ms: 0.0,
                    error: Some(err),
                },
            };
            let _ = tx.send(res);
        });
    }

    fn spawn_delete_voice(&mut self, tools: &Tools, voice_id: String) {
        if self.voice_job_busy {
            return;
        }
        let python = tools.python_executable().to_owned();
        let root = tools.repo_root();
        let voices_dir = self.resolved_voices_dir();
        let (tx, rx) = mpsc::channel();
        self.voice_job_rx = Some(rx);
        self.voice_job_busy = true;
        self.voice_job_label = format!("正在移除音色 {voice_id}…");
        std::thread::spawn(move || {
            let args = vec!["delete".into(), "--voice-id".into(), voice_id.clone()];
            let res = match run_studio_voice_cli(&python, &root, &voices_dir, &args) {
                Ok(val) => VoiceJobResult::Deleted {
                    voice_id,
                    deleted: val["deleted"].as_bool().unwrap_or(false),
                    error: None,
                },
                Err(err) => VoiceJobResult::Deleted {
                    voice_id,
                    deleted: false,
                    error: Some(err),
                },
            };
            let _ = tx.send(res);
        });
    }

    pub fn advance_voice(&mut self,ctx:&egui::Context,live:&mut LivePreview,log:&mut EventLog){
        let mut dirty=false;
        self.poll_voice_job(log,&mut dirty);
        if dirty{self.persist(log);}
        let now=Instant::now();
        let dt=now.duration_since(self.last_tick).as_secs_f32().min(0.1);
        self.last_tick=now;
        self.voice_tick(ctx,live,dt);
    }

    pub fn face_voice(&mut self,ui:&mut egui::Ui,tools:&Tools){
        ui.strong("让角色说话");
        let label=match self.tts_engine {
            TtsEngine::EdgeTtsOnline=>"Edge-TTS · 请在桌宠语音页手动授权".into(),
            TtsEngine::LocalPiper=>"Piper · 中文小雅".into(),
            TtsEngine::LocalVoicevox=>format!("VOICEVOX · {}",self.transport.settings.voicevox_speaker),
            _=>self.current_voice_display_label(),
        };
        ui.label(format!("当前音色 · {label}"));
        ui.add(egui::TextEdit::multiline(&mut self.subtitle_preview).desired_width(f32::INFINITY).desired_rows(2).hint_text("输入一句话试试…"));
        ui.horizontal_wrapped(|ui|{
            let ok=self.tts_engine!=TtsEngine::EdgeTtsOnline&&!self.voice_job_busy&&!self.subtitle_preview.trim().is_empty();
            if ui.add_enabled(ok,theme::primary_btn("本地合成并同步口型",ok)).clicked(){self.spawn_synthesize(tools,self.subtitle_preview.clone());}
            if self.lip_sync.active&&ui.button("停止").clicked(){self.stop_voice();}
            ui.checkbox(&mut self.muted,"静音");
        });
        self.transport_ui(ui,tools);
        if self.voice_job_busy{ui.spinner();ui.label(&self.voice_job_label);}
        else if !self.status.is_empty(){ui.small(&self.status);}
    }

    fn stop_voice(&mut self){
        self.synth_pending=false;
        self.transport.stop(&mut self.lip_sync);
    }

    fn voice_changed_character(&mut self) {
        self.synth_pending=false;
        self.transport.clear_character(&mut self.lip_sync);
    }

    fn spawn_synthesize(&mut self, tools: &Tools, text: String) {
        // Online text transfer is only allowed in the explicit manual action.
        if self.tts_engine==TtsEngine::EdgeTtsOnline {
            self.status="在线音色只接受语音页手动试听，请改用本地音色或手动合成。".into();
            return;
        }
        self.spawn_audio(tools,text,None);
    }

    fn spawn_audio(&mut self, tools:&Tools, text:String, wav:Option<PathBuf>) {
        if self.voice_job_busy {
            return;
        }
        let python = tools.python_executable().to_owned();
        let root = tools.repo_root();
        let voices_dir = self.resolved_voices_dir();
        let cache_dir = self.resolved_cache_dir();
        let stamp = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .map_or(0, |d| d.as_millis());
        let out_wav = cache_dir.join(format!("speech_{stamp}.wav"));
        let out_ls = cache_dir.join(format!("speech_{stamp}_lipsync.json"));
        self.stop_voice();
        self.synth_pending=true;
        let engine=self.tts_engine;
        let options=self.transport.settings.valid();
        let voice = match engine {
            TtsEngine::EdgeTtsOnline => ["zh-CN-XiaoxiaoNeural","zh-CN-YunxiNeural","en-US-JennyNeural"][options.edge_voice].to_string(),
            _=>self.voice_name.trim().to_owned(),
        };
        let speed = self.speech_speed;
        let tau = self.clone_tau;
        let try_play = !self.muted && !cfg!(windows);
        let use_clone = self.tts_engine == TtsEngine::VoiceClone || voice.starts_with("clone:");

        let (tx, rx) = mpsc::channel();
        self.voice_job_rx = Some(rx);
        self.voice_job_busy = true;
        self.voice_job_label = if wav.is_some() {
            "分析本地 WAV 和口型…".into()
        } else if use_clone {
            format!("正在本地音色克隆合成（{voice}）…")
        } else {
            format!("正在本地合成语音（{voice}）…")
        };

        std::thread::spawn(move || {
            let _ = std::fs::create_dir_all(&cache_dir);
            let mut args = vec![
                "synthesize".into(),
                "--text".into(),
                text.clone(),
                "--voice".into(),
                if voice.is_empty() {
                    "zh_female_gentle".into()
                } else {
                    voice
                },
                "--speed".into(),
                format!("{speed:.2}"),
                "--output".into(),
                out_wav.to_string_lossy().into_owned(),
                "--lip-sync-out".into(),
                out_ls.to_string_lossy().into_owned(),
            ];
            if wav.is_none() {
                match engine {
                    TtsEngine::LocalPiper=>args.extend(["--engine".into(),"piper".into()]),
                    TtsEngine::EdgeTtsOnline=>args.extend(["--engine".into(),"edge".into(),"--allow-network".into()]),
                    TtsEngine::LocalVoicevox=>args.extend(["--engine".into(),"voicevox".into(),"--speaker".into(),options.voicevox_speaker.to_string()]),
                    _=>{}
                }
            }
            if use_clone {
                args.push("--tau".into());
                args.push(format!("{tau:.2}"));
            }
            if let Some(input)=wav {
                args=vec!["analyze-wav".into(),"--input".into(),input.to_string_lossy().into_owned(),
                    "--output".into(),out_wav.to_string_lossy().into_owned(),
                    "--lip-sync-out".into(),out_ls.to_string_lossy().into_owned()];
            } else if try_play {
                args.push("--play".into());
            }
            args.extend(["--fps".into(),"60".into()]);
            let res = match run_studio_voice_cli(&python, &root, &voices_dir, &args) {
                Ok(val) => {
                    let metrics = &val["metrics"];
                    let clone_obj = &val["clone"];
                    let pb = &val["playback"];
                    let playback_note = if pb["played"].as_bool() == Some(true) {
                        format!("已播放 ({})", pb["backend"].as_str().unwrap_or("audio"))
                    } else if let Some(w) = pb["warning"].as_str()
                        && !w.is_empty()
                    {
                        w.to_owned()
                    } else {
                        "已输出 WAV 文件".into()
                    };
                    let summary = LastSynthSummary {
                        wav_path: val["output_wav"]
                            .as_str()
                            .unwrap_or_default()
                            .to_owned(),
                        duration_sec: metrics["duration_sec"].as_f64().unwrap_or(0.0) as f32,
                        rms_dbfs: metrics["rms_dbfs"].as_f64().unwrap_or(-60.0) as f32,
                        median_f0_hz: metrics["median_f0_hz"].as_f64().unwrap_or(0.0) as f32,
                        src_cosine: clone_obj["source_to_target_cosine"]
                            .as_f64()
                            .map(|v| v as f32),
                        cloned_cosine: clone_obj["cloned_to_target_cosine"]
                            .as_f64()
                            .map(|v| v as f32),
                        mode_label: if val["mode"].as_str() == Some("local_wav") {
                            "本地 WAV".into()
                        } else if val["mode"] == "edge" {
                            "Edge-TTS".into()
                        } else if val["mode"] == "voicevox" {
                            "VOICEVOX".into()
                        } else if val["mode"] == "piper" {
                            "Piper".into()
                        } else if val["mode"].as_str() == Some("system_tts") {
                            "系统离线语音".into()
                        } else if val["mode"].as_str() == Some("voice_clone") {
                            "音色克隆".into()
                        } else {
                            "本地神经语音".into()
                        },
                        playback_note,
                    };
                    let lip_sync = workspace_store::read_json::<AudioLipSyncTimeline>(&out_ls).ok();
                    VoiceJobResult::Synthesized {
                        text,
                        summary: Some(summary),
                        lip_sync,
                        error: None,
                    }
                }
                Err(err) => VoiceJobResult::Synthesized {
                    text,
                    summary: None,
                    lip_sync: None,
                    error: Some(err),
                },
            };
            let _ = tx.send(res);
        });
    }

    fn poll_voice_job(&mut self, log: &mut EventLog, roster_dirty: &mut bool) {
        let Some(rx) = &self.voice_job_rx else {
            return;
        };
        let msg = match rx.try_recv() {
            Ok(m) => m,
            Err(mpsc::TryRecvError::Empty) => return,
            Err(mpsc::TryRecvError::Disconnected) => {
                self.synth_pending = false;
                self.voice_job_busy = false;
                self.voice_job_rx = None;
                self.voice_job_label.clear();
                return;
            }
        };
        self.voice_job_busy = false;
        self.voice_job_rx = None;
        self.voice_job_label.clear();

        match msg {
            VoiceJobResult::Listed { cloned, error } => {
                if let Some(err) = error {
                    log.push(LogLevel::Warn, "VOICE", format!("刷新本地音色库失败：{err}"));
                } else {
                    self.cloned_voices = cloned;
                    self.sync_blend_defaults();
                }
            }
            VoiceJobResult::Cloned {
                profile,
                elapsed_ms,
                error,
            } => {
                if let Some(err) = error {
                    self.status = format!("音色克隆失败：{err}");
                    log.push(LogLevel::Error, "VOICE", format!("音色克隆失败：{err}"));
                } else if let Some(prof) = profile {
                    let vid = prof.voice_id.clone();
                    let label = prof.display_name.clone();
                    self.cloned_voices.retain(|p| p.voice_id != vid);
                    self.cloned_voices.push(prof);
                    self.sync_blend_defaults();
                    self.voice_name = format!("clone:{vid}");
                    self.tts_engine = TtsEngine::VoiceClone;
                    *roster_dirty = true;
                    self.status = format!(
                        "已完成本地零样本声音克隆：{label} (clone:{vid}, {elapsed_ms:.0}ms) · 可直接合成语音"
                    );
                    log.push(
                        LogLevel::Info,
                        "VOICE",
                        format!("Cloned local voice profile clone:{vid}"),
                    );
                }
            }
            VoiceJobResult::Deleted {
                voice_id,
                deleted,
                error,
            } => {
                if let Some(err) = error {
                    self.status = format!("删除音色失败：{err}");
                    log.push(LogLevel::Warn, "VOICE", format!("删除音色失败：{err}"));
                } else if deleted {
                    self.cloned_voices.retain(|p| p.voice_id != voice_id);
                    if self.voice_name == format!("clone:{voice_id}") || self.voice_name == voice_id
                    {
                        self.voice_name = "zh_female_gentle".into();
                        self.tts_engine = TtsEngine::LocalNeural;
                        *roster_dirty = true;
                    }
                    self.sync_blend_defaults();
                    self.status = format!("已移除克隆音色：{voice_id}");
                    log.push(LogLevel::Info, "VOICE", format!("Deleted voice {voice_id}"));
                }
            }
            VoiceJobResult::Synthesized {
                text,
                summary,
                lip_sync,
                error,
            } => {
                if !std::mem::take(&mut self.synth_pending) {
                    self.status="本次播放已取消".into();
                    return;
                }
                if let Some(err) = error {
                    self.stop_voice();
                    self.status = format!("语音失败，未驱动口型 · {err}");
                    log.push(LogLevel::Warn, "VOICE", format!("语音合成失败：{err}"));
                } else if let Some(mut sum) = summary {
                    self.stop_voice();
                    sum.playback_note = if let Some(tl) = lip_sync {
                        let volume = if self.muted { 0. } else { self.volume };
                        match self.transport.start(
                            &mut self.lip_sync,
                            &text,
                            Path::new(&sum.wav_path),
                            tl,
                            volume,
                        ) {
                            Ok(()) if self.muted => "静音播放，嘴部闭合".into(),
                            Ok(()) => {
                                if cfg!(windows) {
                                    "设备时钟同步".into()
                                } else {
                                    "音频时钟口型同步".into()
                                }
                            }
                            Err(e) => format!("播放失败 · {e}"),
                        }
                    } else {
                        "缺少有效口型数据，已保留 WAV，未播放".into()
                    };
                    let sim_str = match (sum.src_cosine, sum.cloned_cosine) {
                        (Some(s), Some(c)) => format!(" · 声纹相似度 {s:.2}→{c:.2}"),
                        _ => String::new(),
                    };
                    self.status = format!(
                        "{} 完成 · {:.2}s · {}{sim_str}",
                        sum.mode_label, sum.duration_sec, sum.playback_note
                    );
                    log.push(
                        LogLevel::Info,
                        "VOICE",
                        format!("Synthesized WAV ({:.2}s): {}", sum.duration_sec, sum.wav_path),
                    );
                    self.last_synth = Some(sum);
                }
            }
        }
    }

    fn sync_blend_defaults(&mut self) {
        if self.cloned_voices.len() >= 2 {
            if !self
                .cloned_voices
                .iter()
                .any(|p| p.voice_id == self.blend_source_a)
            {
                self.blend_source_a = self.cloned_voices[0].voice_id.clone();
            }
            if !self
                .cloned_voices
                .iter()
                .any(|p| p.voice_id == self.blend_source_b)
                || self.blend_source_b == self.blend_source_a
            {
                self.blend_source_b = self
                    .cloned_voices
                    .iter()
                    .find(|p| p.voice_id != self.blend_source_a)
                    .map(|p| p.voice_id.clone())
                    .unwrap_or_default();
            }
        }
    }

    fn current_voice_display_label(&self) -> String {
        if let Some(p) = find_builtin_preset(&self.voice_name) {
            return format!("{} · {} ({}Hz)", p.name, p.tag, p.approx_f0_hz);
        }
        let bare = self
            .voice_name
            .strip_prefix("clone:")
            .unwrap_or(&self.voice_name);
        if let Some(prof) = self.cloned_voices.iter().find(|p| p.voice_id == bare) {
            return format!("★ 克隆 · {} ({})", prof.display_name, prof.voice_id);
        }
        if self.voice_name.trim().is_empty() {
            "软萌萝莉".into()
        } else {
            self.voice_name.clone()
        }
    }

    #[cfg(test)]
    fn can_activate(&self, max_concurrent: usize) -> bool {
        let active_count = self.instances.iter().filter(|p| p.active).count();
        active_count < max_concurrent
    }

    fn next_unique_id(&mut self) -> String {
        loop {
            let candidate = format!("pet_{}_{}", self.next_id_seq, uuid::Uuid::new_v4().simple());
            self.next_id_seq += 1;
            if !self.instances.iter().any(|p| p.id == candidate) {
                return candidate;
            }
        }
    }

    fn tick_physics(&mut self, dt: f32) {
        self.stage_elapsed += dt.max(0.0);

        let Some(pet) = self.instances.get_mut(self.selected) else {
            return;
        };
        match pet.state.as_str() {
            "walk" => {
                self.pet_pos.x = 0.5 + (self.stage_elapsed * 0.85).sin() * 0.28;
                self.pet_pos.y = 0.72 - (self.stage_elapsed * 4.8).sin().abs() * 0.03;
            }
            "fall" => {
                self.fall_velocity += 2.6 * dt;
                self.pet_pos.y += self.fall_velocity * dt;
                if self.pet_pos.y >= 0.72 {
                    self.pet_pos.y = 0.72;
                    self.fall_velocity = 0.0;
                    pet.state = "idle".into();
                }
            }
            "jump" => {
                let phase = (self.stage_elapsed * 4.2).sin().abs();
                self.pet_pos.y = 0.72 - phase * 0.22;
            }
            "hide" => {
                self.pet_pos.x = 0.90;
                self.pet_pos.y = 0.72;
            }
            "sit" => {
                self.pet_pos.y = 0.78;
            }
            "drag" => {}
            _ => {
                self.pet_pos.y = 0.72;
            }
        }
    }

    fn release_drag_to_fall(&mut self) {
        if let Some(pet) = self.instances.get_mut(self.selected)
            && pet.state == "drag"
        {
            pet.state = "fall".into();
            self.fall_velocity = 0.0;
        }
    }

    /// Automatically register or update a compiled Live2D model in the Pet Center roster
    /// so the user never has to hunt for model3.json paths manually after compiling.
    pub fn register_compiled_model(&mut self, name: &str, model3_path: &str) {
        if self.instances.get(self.selected).is_none_or(|p|p.model_path!=model3_path) {
            self.voice_changed_character();
        }
        let display = if name.trim().is_empty() {
            "自建角色".to_string()
        } else {
            name.trim().to_string()
        };
        if let Some(idx) = self
            .instances
            .iter()
            .position(|p| p.model_path==model3_path)
            .or_else(|| self.instances.iter().position(|p| p.display_name == display && !p.active
                && !self.sessions.hosts.get(&p.id).is_some_and(|h|h.report.busy())
                && !self.sessions.profiles.get(&p.id).is_some_and(|profile|profile.start_on_login)
                && !session::active_on_disk(&p.id)))
            .or_else(|| self.instances.iter().position(|p|p.model_path.is_empty() && !p.active && !self.sessions.hosts.contains_key(&p.id)))
        {
            self.instances[idx].display_name = display;
            self.instances[idx].model_path = model3_path.to_string();
            self.instances[idx].active = self.sessions.hosts.get(&self.instances[idx].id).is_some_and(|h|h.report.ready());
            self.selected = idx;
        } else {
            let id = self.next_unique_id();
            self.instances.push(PetInstance {
                id,
                display_name: display,
                model_path: model3_path.to_string(),
                active: false,
                state: "idle".into(),
                topmost: true,
                click_through: false,
            });
            self.selected = self.instances.len().saturating_sub(1);
        }
        if let Some(path) = &self.roster_path {
            if let Err(e) = self.save_roster_to(path) {
                self.status = format!("角色已载入，但桌宠列表保存失败：{e}");
            }
        }
    }

    pub fn register_imported_model(&mut self, path:&str){
        let file=Path::new(path).file_name().and_then(|f|f.to_str()).unwrap_or("");
        let Some(stem)=file.strip_suffix(".model3.json") else {return};
        let mut display=stem.to_owned();
        let mut index=1;
        while self.instances.iter().any(|p|p.display_name==display && p.model_path!=path){
            index+=1;
            display=format!("{stem} ({index})");
        }
        self.register_compiled_model(&display,path);
    }

    pub fn chat_emotion(&mut self,emotion:&str) {
        self.sessions.chat_hold=crate::companion_chat::map_emotion_preset(emotion).map(|p|(p,Instant::now()));
        if let Some(p)=self.instances.get(self.selected)
            && let Some(h)=self.sessions.hosts.get_mut(&p.id)
            && h.report.ready() {
            if let Err(e)=h.command(&p.id,serde_json::json!({"emotion":emotion})){self.status=e;}
        }
    }

    #[allow(clippy::too_many_arguments)]
    pub fn draw_embedded(
        &mut self,
        ctx: &egui::Context,
        port: u16,
        lang: Lang,
        settings: &mut AppSettings,
        settings_dirty: &mut bool,
        consent: &mut ConsentState,
        tools: &mut Tools,
        log: &mut EventLog,
        show_left: bool,
        show_right: bool,
        link_face_to_pet: bool,
        jump_stage: &mut Option<crate::Stage>,
        trigger_action: &mut Option<crate::PathAction>,
        segmentation: Option<&Arc<Segmentation>>,
        live_preview: &mut LivePreview,
        companion_chat: &mut crate::companion_chat::CompanionChat,
        pipeline: &mut crate::pipeline_bridge::PipelineBridge,
        floating_pet: &mut crate::floating_pet::FloatingPetHost,
    ) {
        let mut roster_dirty = false;
        if !self.voices_bootstrapped {
            self.voices_bootstrapped = true;
            self.spawn_refresh_voices(tools);
        }
        self.poll_voice_job(log, &mut roster_dirty);

        if let Some(seg) = segmentation {
            live_preview.sync_segmentation(ctx, seg);
        }
        let now = Instant::now();
        let dt = now.duration_since(self.last_tick).as_secs_f32().min(0.1);
        self.last_tick = now;
        self.tick_physics(dt);
        self.sessions.poll(&mut self.instances,self.selected,ctx,floating_pet.open);
        self.voice_tick(ctx,live_preview,dt);
        if self.lip_sync.active
            || self.voice_job_busy
            || live_preview.has_layers()
            || floating_pet.open
            || self
                .instances
                .get(self.selected)
                .is_some_and(|p| matches!(p.state.as_str(), "walk" | "fall" | "jump" | "alarm"))
        {
            ctx.request_repaint_after(std::time::Duration::from_millis(16));
        }

        let panel_frame = theme::side_panel_frame();

        let active_count = self.instances.iter().filter(|p| p.active).count();

        let narrow=ctx.available_rect().width()<1000.0;
        if show_left && !(narrow && show_right && self.compact_tools) {
            crate::panel_layout::left(ctx,"pet-left",panel_frame,|ui| {
                    egui::ScrollArea::vertical()
                        .id_salt("pet-left-scroll")
                        .show(ui, |ui| {
                    theme::card_frame().show(ui, |ui| {
                        ui.horizontal(|ui| {
                            ui.label(
                                RichText::new(lang.pick("桌宠实例", "Pet Instances"))
                                    .size(13.0)
                                    .strong(),
                            );
                            theme::badge(
                                ui,
                                &format!("{active_count}/{}", settings.max_concurrent_pets),
                                theme::accent_lavender(),
                                theme::accent_lavender_bg(),
                            );
                        });
                        ui.add_space(4.0);
                        ui.horizontal(|ui| {
                            ui.add(
                                egui::TextEdit::singleline(&mut self.new_name)
                                    .hint_text(lang.pick("新宠物名称…", "New pet name..."))
                                    .desired_width(ui.available_width() - 62.0),
                            );
                            if ui.button(lang.pick("添加", "Add")).clicked() {
                                let id = self.next_unique_id();
                                let name = if self.new_name.trim().is_empty() {
                                    format!("Pet #{}", self.instances.len() + 1)
                                } else {
                                    self.new_name.trim().to_owned()
                                };
                                self.voice_changed_character();
                                self.instances.push(PetInstance {
                                    id,
                                    display_name: name,
                                    model_path: tools.model.clone(),
                                    active: false,
                                    state: "idle".into(),
                                    topmost: true,
                                    click_through: false,
                                });
                                self.selected = self.instances.len().saturating_sub(1);
                                self.new_name.clear();
                                roster_dirty = true;
                                log.push(LogLevel::Info, "PET", "Added pet instance slot");
                            }
                        });
                        ui.add_space(4.0);
                        let mut remove_idx=None;
                        let mut changed_slot=false;
                        for (i,pet) in self.instances.iter().enumerate(){
                            let busy=self.sessions.hosts.get(&pet.id).is_some_and(|h|h.report.busy()) || pet.active
                                || self.sessions.profiles.get(&pet.id).is_some_and(|p|p.start_on_login);
                            ui.horizontal(|ui|{
                                if ui.selectable_label(self.selected==i,&pet.display_name)
                                    .on_hover_text(&pet.model_path).clicked() && self.selected!=i {
                                    self.selected=i;
                                    self.sessions.remove=None;
                                    self.sessions.chat_hold=None;
                                    self.subtitle_preview.clear();
                                    changed_slot=true;
                                    roster_dirty=true;
                                }
                                ui.with_layout(egui::Layout::right_to_left(egui::Align::Center),|ui|{
                                    if ui.add_enabled(!busy,egui::Button::new("×").small())
                                        .on_hover_text("移出名单，保留原始模型文件")
                                        .on_disabled_hover_text("请先取消登录启动并停止此实例").clicked(){
                                        self.sessions.remove=Some(pet.id.clone());
                                    }
                                    theme::status_pill(ui,Some(pet.active),
                                        if pet.active{"运行中"}else if busy{"准备中"}else{"已停止"});
                                });
                            });
                            if self.sessions.remove.as_ref()==Some(&pet.id) {
                                ui.small("仅移出桌宠名单，保留模型文件。");
                                ui.horizontal(|ui|{
                                    if ui.small_button("取消").clicked(){self.sessions.remove=None;}
                                    if ui.add_enabled(!busy,egui::Button::new("确认移除").small()).clicked(){remove_idx=Some(i);}
                                });
                            }
                        }
                        if changed_slot {self.voice_changed_character();}
                        if let Some(idx)=remove_idx {
                            if self.selected==idx {self.voice_changed_character();}
                            let pet=self.instances.remove(idx);
                            self.sessions.hosts.remove(&pet.id);
                            self.sessions.profiles.remove(&pet.id);
                            self.sessions.remove=None;
                            if self.selected>idx {self.selected-=1;}
                            if self.instances.is_empty() {let id=self.next_unique_id();self.instances.push(PetInstance{ id, ..Default::default() });}
                            self.selected=self.selected.min(self.instances.len()-1);
                            roster_dirty=true;
                            log.push(LogLevel::Info,"PET","Removed pet slot; retained original model files");
                        }
                    });

                    // Viewer-Grade Runtime QA & Compiled Live2D Deploy Verification Card
                    ui.add_space(8.0);
                    theme::card_frame().show(ui, |ui| {
                        ui.horizontal(|ui| {
                            ui.label(
                                RichText::new(lang.pick("模型检查与导出", "Runtime QA & Deploy"))
                                    .size(12.5)
                                    .strong(),
                            );
                            if pipeline.last_build.is_some() {
                                theme::badge(
                                    ui,
                                    if pipeline.delivery_ready() { "检查通过" } else { "待复核" },
                                    if pipeline.delivery_ready() {
                                        theme::status_ok()
                                    } else {
                                        theme::status_warn()
                                    },
                                    theme::bg_elevated(),
                                );
                            }
                        });
                        ui.add_space(4.0);
                        if let Some(rep) = &pipeline.last_build {
                            pipeline.draw_readiness(ui);
                            ui.label(
                                RichText::new(format!(
                                    "{} · {} 层 / {} 顶 / {} 面 · 漏覆盖 {} px",
                                    rep.character_name,
                                    rep.layer_count,
                                    rep.total_vertices,
                                    rep.total_triangles,
                                    rep.uncovered_pixels_total
                                ))
                                .size(10.5)
                                .color(theme::text_secondary()),
                            );
                            let m3_ok = rep.motion3_audit.as_ref().is_some_and(|m| m.all_valid);
                            let uv_ok = rep.uv_mask_probe.as_ref().is_some_and(|u| u.passed);
                            ui.label(
                                RichText::new(format!(
                                    "moc3 {:.1} KB · 表情 {} · 物理 {} · 动作 {} · 贴图和遮罩检查 {}",
                                    rep.moc3_bytes as f64 / 1024.0,
                                    rep.expression_count,
                                    rep.physics_settings_count,
                                    if m3_ok { "✓" } else { "!" },
                                    if uv_ok { "✓" } else { "!" }
                                ))
                                .size(10.5)
                                .color(theme::text_secondary()),
                            );
                            ui.label(
                                RichText::new(if rep.cubism_runtime_ready {
                                    "模型运行库验证通过"
                                } else {
                                    "桌面浮窗已就绪，模型运行库待验证"
                                })
                                .size(10.0)
                                .color(if rep.cubism_runtime_ready {
                                    theme::status_ok()
                                } else {
                                    theme::text_muted()
                                }),
                            );
                            ui.add_space(4.0);
                            if ui
                                .add(
                                    theme::outline_btn(
                                        lang.pick("对比模型版本", "Run Model Diff"),
                                        true,
                                    )
                                    .min_size(egui::vec2(ui.available_width(), 24.0)),
                                )
                                .clicked()
                            {
                                let py = tools.python_executable().to_string();
                                let root = tools.repo_root();
                                if let Err(err) = pipeline.start_model_diff(ctx, py, root) {
                                    self.status = err;
                                }
                            }
                            if let Some(diff) = &pipeline.last_diff {
                                ui.label(
                                    RichText::new(if diff.identical {
                                        format!(
                                            "已检查的项目一致（网格 {} · 贴图 {}）",
                                            diff.summary_b.mesh_count, diff.summary_b.textures
                                        )
                                    } else {
                                        format!(
                                            "移除 {} 个部件，新增 {} 个",
                                            diff.parts_only_in_a.len(),
                                            diff.parts_only_in_b.len()
                                        )
                                    })
                                    .size(10.0)
                                    .color(if diff.identical {
                                        theme::status_ok()
                                    } else {
                                        theme::status_warn()
                                    }),
                                );
                            }
                        } else {
                            ui.label(
                                RichText::new(lang.pick(
                                    "暂无模型包。可在「绑定」生成模型包，或点击右侧「放到桌面」使用当前角色",
                                    "No compiled pack yet; build in Rig or launch 2.5D floating pet directly.",
                                ))
                                .size(10.5)
                                .color(theme::text_muted()),
                            );
                        }
                    });

                    ui.add_space(8.0);
                    theme::card_frame().show(ui, |ui| {
                        ui.label(
                            RichText::new(lang.pick("多实例资源配额", "Resource Quotas"))
                                .size(13.0)
                                .strong(),
                        );
                        ui.add_space(4.0);
                        if ui
                            .add(
                                egui::Slider::new(&mut settings.max_concurrent_pets, 1..=6)
                                    .text(lang.pick("并发上限", "Max pets")),
                            )
                            .changed()
                        {
                            *settings_dirty = true;
                        }
                        if ui
                            .add(
                                egui::Slider::new(&mut settings.pet_cpu_budget_pct, 2..=30)
                                    .suffix("%")
                                    .text(lang.pick("空闲 CPU 目标", "CPU cap")),
                            )
                            .changed()
                        {
                            *settings_dirty = true;
                        }
                        ui.label(
                            RichText::new(lang.pick(
                                "桌宠名单自动保存在本机，支持透明浮窗与独立窗口",
                                "Roster persists to workspace/pets/roster.json; native floating pet + Windows host.",
                            ))
                            .size(10.5)
                            .color(theme::text_muted()),
                        );
                    });
                        });
                });
        }

        if let Some(pet)=self.instances.get(self.selected) {
            companion_chat.select_pet(&pet.id,&pet.display_name);
        }
        if show_right && !(narrow && show_left && !self.compact_tools) {
            crate::panel_layout::right(ctx,"pet-right",panel_frame,|ui| {
                    ui.horizontal(|ui| {
                        ui.spacing_mut().item_spacing.x = 5.0;
                        if theme::segmented_tab(
                            ui,
                            self.right_tab == PetRightTab::Voice,
                            lang.pick("角色语音", "Character Voice"),
                        )
                        .clicked()
                        {
                            self.right_tab = PetRightTab::Voice;
                        }
                        if theme::segmented_tab(
                            ui,
                            self.right_tab == PetRightTab::Chat,
                            lang.pick("角色对话", "Character Chat"),
                        )
                        .clicked()
                        {
                            self.right_tab = PetRightTab::Chat;
                        }
                    });
                    ui.add_space(4.0);
                    egui::ScrollArea::vertical()
                        .id_salt("pet-right-voice-scroll")
                        .show(ui, |ui| {
                            if self.right_tab == PetRightTab::Chat {
                                theme::card_frame().show(ui, |ui| {
                                    let sig = companion_chat.draw_inline(ui, ctx, port, lang);
                                    if let Some(gesture)=companion_chat.take_gesture(){
                                        let emotion=companion_chat.emotion.as_str();
                                        self.sessions.chat_hold=crate::companion_chat::map_emotion_preset(emotion)
                                            .map(|p|(p,Instant::now()));
                                        if let Some(p)=self.instances.get(self.selected)
                                            && let Some(h)=self.sessions.hosts.get_mut(&p.id)
                                            && h.report.ready() {
                                            let motion=h.report.motions.iter().find(|m|m.eq_ignore_ascii_case(&gesture)).cloned();
                                            self.status=if motion.is_some(){"正在调用此角色的动作".into()}
                                                else{"当前角色没有对应动作，将尝试表情互动".into()};
                                            if let Err(e)=h.command(&p.id,serde_json::json!({"emotion":emotion,"motion":motion})){
                                                self.status=e;
                                            }
                                        }
                                    }
                                    if let Some(preset) = sig.emotion_preset {
                                        live_preview.set_expression(preset);
                                        self.chat_emotion(&companion_chat.emotion);
                                    }
                                    if let Some(reply_text) = sig.speak_text {
                                        self.subtitle_preview = reply_text.clone();
                                        self.right_tab = PetRightTab::Voice;
                                        self.spawn_synthesize(tools, reply_text);
                                    }
                                });
                                return;
                            }
                            // ── Card 1: Local Neural TTS + Real Audio Lip-Sync ──
                            theme::card_frame().show(ui, |ui| {
                                ui.horizontal(|ui| {
                                    ui.label(
                                        RichText::new(lang.pick("语音与口型", "Voice Synthesis & Lip-Sync"))
                                            .size(13.0)
                                            .strong(),
                                    );
                                    ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                                        if ui
                                            .add_enabled(!self.voice_job_busy, egui::Button::new(lang.pick("刷新音色", "Refresh")).small())
                                            .clicked()
                                        {
                                            self.spawn_refresh_voices(tools);
                                        }
                                    });
                                });
                                ui.add_space(3.0);
                                ui.horizontal_wrapped(|ui| {
                                    if ui.selectable_value(&mut self.tts_engine, TtsEngine::LocalNeural, lang.pick("本地语音", "Local speech")).changed()
                                        | ui.selectable_value(&mut self.tts_engine, TtsEngine::VoiceClone, lang.pick("音色克隆", "Voice Clone")).changed()
                                        | ui.selectable_value(&mut self.tts_engine, TtsEngine::LocalPiper, "Piper").changed()
                                        | ui.selectable_value(&mut self.tts_engine, TtsEngine::LocalVoicevox, "VOICEVOX").changed()
                                        | ui.selectable_value(&mut self.tts_engine, TtsEngine::EdgeTtsOnline, "Edge-TTS").changed()
                                    {
                                        roster_dirty = true;
                                    }
                                });
                                if self.tts_engine == TtsEngine::EdgeTtsOnline {
                                    ui.label(
                                        RichText::new(lang.pick(
                                            "提示：Edge-TTS 为 LGPL-3.0 且需联网发送文本。",
                                            "Notice: Edge-TTS is LGPL-3.0 and sends text online.",
                                        ))
                                        .size(10.5)
                                        .color(theme::status_warn()),
                                    );
                                    if ui
                                        .checkbox(
                                            &mut consent.allow_network_tts,
                                            lang.pick("允许联网 Edge-TTS", "Allow online Edge-TTS"),
                                        )
                                        .changed()
                                    {
                                        *settings_dirty = true;
                                    }
                                    ui.horizontal_wrapped(|ui|{
                                        for (k,name) in ["晓晓","云希","Jenny"].iter().enumerate(){
                                            if ui.selectable_value(&mut self.transport.settings.edge_voice,k,*name).changed(){roster_dirty=true;}
                                        }
                                    });
                                    ui.small("仅手动合成时发送台词，自动对话不会使用在线语音。");
                                } else if self.tts_engine==TtsEngine::LocalVoicevox {
                                    ui.label("使用本机 VOICEVOX Engine，端口 50021");
                                    if ui.add(egui::DragValue::new(&mut self.transport.settings.voicevox_speaker).prefix("说话人编号 ")).changed(){roster_dirty=true;}
                                } else if self.tts_engine==TtsEngine::LocalPiper {
                                    ui.label("使用已安装的 Piper 中文小雅模型。缺少模型时，请选本地语音。");
                                } else if self.tts_engine == TtsEngine::VoiceClone {
                                    ui.label(
                                        RichText::new(lang.pick(
                                            "需另装音色克隆和语音模型，仅在本机处理。",
                                            "OpenVoice V2 ONNX (MIT) + Kokoro (Apache-2.0) · 100% local.",
                                        ))
                                        .size(10.5)
                                        .color(theme::accent_cyan()),
                                    );
                                } else {
                                    ui.label(
                                        RichText::new(lang.pick(
                                            "未安装扩展音色模型时，使用系统离线语音。音色预设仅在模型可用时生效。",
                                            "Uses system speech if the optional voice model is unavailable.",
                                        ))
                                        .size(10.5)
                                        .color(theme::status_ok()),
                                    );
                                }

                                ui.add_space(4.0);
                                if matches!(self.tts_engine,TtsEngine::LocalNeural | TtsEngine::VoiceClone) {
                                ui.small(format!("当前预设 · {}",self.current_voice_display_label()));
                                // Category filter pills (all 50 + 7 categories + cloned)
                                ui.horizontal_wrapped(|ui| {
                                    ui.spacing_mut().item_spacing = egui::vec2(4.0, 2.0);
                                    for (cid, clabel) in VOICE_CATEGORIES {
                                        if ui
                                            .selectable_label(self.voice_category == cid, RichText::new(clabel).size(11.0))
                                            .clicked()
                                        {
                                            self.voice_category = cid.into();
                                        }
                                    }
                                    if !self.cloned_voices.is_empty()
                                        && ui
                                            .selectable_label(
                                                self.voice_category == "cloned",
                                                RichText::new(format!("★ 已克隆 {}", self.cloned_voices.len())).size(11.0),
                                            )
                                            .clicked()
                                    {
                                        self.voice_category = "cloned".into();
                                    }
                                });

                                ui.add_space(2.0);
                                ui.add(
                                    egui::TextEdit::singleline(&mut self.voice_search)
                                        .hint_text(lang.pick(
                                            "按名称搜索音色预设…",
                                            "Search 50 voices: loli / yujie / AI...",
                                        ))
                                        .desired_width(f32::INFINITY),
                                );

                                ui.add_space(2.0);
                                egui::Frame::new()
                                    .fill(theme::viewport_bg())
                                    .stroke(Stroke::new(1.0_f32, theme::border_subtle()))
                                    .corner_radius(CornerRadius::same(6))
                                    .inner_margin(Margin::symmetric(6, 3))
                                    .show(ui, |ui| {
                                        egui::ScrollArea::vertical()
                                            .id_salt("pet-50-voice-catalog")
                                            .max_height(98.0)
                                            .show(ui, |ui| {
                                                let mut shown_count = 0usize;
                                                if (self.voice_category == "all"
                                                    || self.voice_category == "cloned")
                                                    && !self.cloned_voices.is_empty()
                                                {
                                                    let q = self.voice_search.trim().to_lowercase();
                                                    for prof in self.cloned_voices.clone() {
                                                        if !q.is_empty()
                                                            && !prof.display_name.to_lowercase().contains(&q)
                                                            && !prof.voice_id.to_lowercase().contains(&q)
                                                        {
                                                            continue;
                                                        }
                                                        shown_count += 1;
                                                        let key = format!("clone:{}", prof.voice_id);
                                                        let selected = self.voice_name == key;
                                                        ui.horizontal(|ui| {
                                                            if ui
                                                                .selectable_label(
                                                                    selected,
                                                                    format!("★ {}", prof.display_name),
                                                                )
                                                                .clicked()
                                                            {
                                                                self.voice_name = key;
                                                                self.tts_engine = TtsEngine::VoiceClone;
                                                                roster_dirty = true;
                                                            }
                                                            ui.with_layout(
                                                                egui::Layout::right_to_left(egui::Align::Center),
                                                                |ui| {
                                                                    theme::badge(
                                                                        ui,
                                                                        "克隆",
                                                                        theme::accent_cyan(),
                                                                        theme::bg_elevated(),
                                                                    );
                                                                },
                                                            );
                                                        });
                                                    }
                                                }
                                                if self.voice_category != "cloned" {
                                                    for p in BUILTIN_VOICE_PRESETS {
                                                        if !matches_voice_filter(
                                                            &p,
                                                            &self.voice_category,
                                                            &self.voice_search,
                                                        ) {
                                                            continue;
                                                        }
                                                        shown_count += 1;
                                                        let selected = self.voice_name == p.id;
                                                        ui.horizontal(|ui| {
                                                            let resp = ui
                                                                .selectable_label(selected, p.name)
                                                                .on_hover_text(format!(
                                                                    "[{}] {} ({}Hz)\n{}",
                                                                    p.category_label, p.tag, p.approx_f0_hz, p.desc
                                                                ));
                                                            if resp.clicked() {
                                                                self.voice_name = p.id.into();
                                                                if self.tts_engine == TtsEngine::VoiceClone {
                                                                    self.tts_engine = TtsEngine::LocalNeural;
                                                                }
                                                                roster_dirty = true;
                                                            }
                                                            ui.with_layout(
                                                                egui::Layout::right_to_left(egui::Align::Center),
                                                                |ui| {
                                                                    ui.monospace(
                                                                        RichText::new(format!("{}Hz", p.approx_f0_hz))
                                                                            .size(9.5)
                                                                            .color(theme::text_muted()),
                                                                    );
                                                                    theme::badge(
                                                                        ui,
                                                                        p.tag,
                                                                        if selected {
                                                                            theme::accent_cyan()
                                                                        } else {
                                                                            theme::text_secondary()
                                                                        },
                                                                        theme::bg_elevated(),
                                                                    );
                                                                },
                                                            );
                                                        });
                                                    }
                                                }
                                                if shown_count == 0 {
                                                    ui.label(
                                                        RichText::new(lang.pick("无匹配音色", "No matching voices"))
                                                            .size(10.5)
                                                            .color(theme::text_muted()),
                                                    );
                                                }
                                            });
                                    });

                                }
                                ui.add_space(4.0);
                                if ui
                                    .add(
                                        egui::Slider::new(&mut self.speech_speed, 0.6..=1.6)
                                            .fixed_decimals(2)
                                            .text(lang.pick("语速", "Speed")),
                                    )
                                    .changed()
                                {
                                    roster_dirty = true;
                                }
                                if self.tts_engine == TtsEngine::VoiceClone
                                    && ui
                                        .add(
                                            egui::Slider::new(&mut self.clone_tau, 0.1..=0.8)
                                                .fixed_decimals(2)
                                                .text(lang.pick("克隆强度 τ", "Clone τ")),
                                        )
                                        .changed()
                                {
                                    roster_dirty = true;
                                }

                                ui.horizontal(|ui| {
                                    if ui.checkbox(&mut self.muted, lang.pick("静音", "Mute")).changed() {
                                        roster_dirty = true;
                                    }
                                    if ui.checkbox(&mut self.show_subtitle, lang.pick("字幕", "Subtitles")).changed() {
                                        roster_dirty = true;
                                    }
                                });
                                if ui
                                    .add_enabled(
                                        !self.muted,
                                        egui::Slider::new(&mut self.volume, 0.0..=1.0)
                                            .text(lang.pick("音量", "Volume")),
                                    )
                                    .changed()
                                {
                                    roster_dirty = true;
                                }

                                ui.horizontal_wrapped(|ui| {
                                    ui.spacing_mut().item_spacing = egui::vec2(4.0, 2.0);
                                    for (chip, phrase) in [
                                        ("打招呼", "主人你好呀，今天也要一起加油哦！"),
                                        ("撒娇", "哼，才不是特意在等你回来呢，快摸摸我的头吧！"),
                                        ("休息提醒", "已经工作很久啦，起来伸个懒腰喝杯温水吧！"),
                                        ("展示口型", "啊咿呜诶哦，正在测试实时共振峰口型驱动。"),
                                    ] {
                                        if ui
                                            .small_button(chip)
                                            .on_hover_text(phrase)
                                            .clicked()
                                        {
                                            self.subtitle_preview = phrase.into();
                                        }
                                    }
                                });
                                ui.add_space(2.0);
                                let text_resp = ui.add(
                                    egui::TextEdit::multiline(&mut self.subtitle_preview)
                                        .desired_width(f32::INFINITY)
                                        .desired_rows(2)
                                        .hint_text(lang.pick("输入台词，按 Ctrl+Enter 合成语音（支持中文和英文）…", "Enter speech text (Ctrl+Enter to synthesize)...")),
                                );
                                ui.add_space(4.0);
                                let blocked_online =
                                    self.tts_engine == TtsEngine::EdgeTtsOnline && !consent.allow_network_tts;
                                let can_synth = !self.voice_job_busy
                                    && !blocked_online
                                    && !self.subtitle_preview.trim().is_empty();
                                let ctrl_enter_synth = can_synth
                                    && text_resp.has_focus()
                                    && ctx.input(|i| {
                                        (i.modifiers.ctrl || i.modifiers.command)
                                            && i.key_pressed(egui::Key::Enter)
                                    });
                                ui.horizontal(|ui| {
                                    if ctrl_enter_synth
                                        || ui
                                            .add_enabled(
                                                can_synth,
                                                theme::primary_btn(if self.tts_engine==TtsEngine::EdgeTtsOnline {lang.pick("发送台词并合成", "Send & Synthesize")}else{lang.pick("合成语音并驱动口型", "Synthesize & Lip-Sync")}, can_synth),
                                            )
                                            .on_disabled_hover_text(lang.pick(
                                                "等待后台合成完成，或检查文本/联网授权",
                                                "Wait for active job, or check text / consent",
                                            ))
                                            .clicked()
                                    {
                                        let text = self.subtitle_preview.clone();
                                        if self.tts_engine!=TtsEngine::EdgeTtsOnline || consent.allow_network_tts {
                                            self.spawn_audio(tools,text,None);
                                        }
                                    }
                                    if self.lip_sync.active && ui.button(lang.pick("停止", "Stop")).clicked() {
                                        self.stop_voice();
                                    }
                                });

                                self.transport_ui(ui,tools);
                                if self.voice_job_busy {
                                    ui.add_space(4.0);
                                    ui.horizontal(|ui| {
                                        ui.spinner();
                                        ui.label(
                                            RichText::new(&self.voice_job_label)
                                                .size(11.0)
                                                .color(theme::accent_cyan()),
                                        );
                                    });
                                }

                                if let Some(sum) = &self.last_synth {
                                    ui.add_space(4.0);
                                    let sim_badge = match (sum.src_cosine, sum.cloned_cosine) {
                                        (Some(s), Some(c)) => format!(" · 相似度 {s:.2}→{c:.2}"),
                                        _ => String::new(),
                                    };
                                    ui.label(
                                        RichText::new(format!(
                                            "{} · {:.2}s · {:.1}dBFS · F0 {:.0}Hz{sim_badge}",
                                            sum.mode_label, sum.duration_sec, sum.rms_dbfs, sum.median_f0_hz
                                        ))
                                        .size(10.5)
                                        .color(theme::status_ok()),
                                    );
                                    ui.monospace(
                                        RichText::new(&sum.wav_path)
                                            .size(9.5)
                                            .color(theme::text_muted()),
                                    );
                                    if !sum.playback_note.is_empty() {
                                        ui.label(
                                            RichText::new(&sum.playback_note)
                                                .size(10.0)
                                                .color(theme::text_muted()),
                                        );
                                    }
                                }

                                ui.add_space(4.0);
                                ui.horizontal_wrapped(|ui| {
                                    for (idx, v) in VISEMES.iter().enumerate() {
                                        let hot = self.lip_sync.current_viseme == Some(idx);
                                        theme::badge(
                                            ui,
                                            v,
                                            if hot { theme::accent_cyan() } else { theme::accent_lavender() },
                                            if hot { theme::accent_lavender_bg() } else { theme::bg_elevated() },
                                        );
                                    }
                                    if self.lip_sync.is_audio_driven() && self.lip_sync.active {
                                        theme::badge(
                                            ui,
                                            "音频共振峰",
                                            theme::status_ok(),
                                            theme::status_ok_bg(),
                                        );
                                    }
                                });
                                ui.add_space(4.0);
                                ui.add(
                                    egui::ProgressBar::new(self.lip_sync.mouth_open)
                                        .desired_height(6.0)
                                        .corner_radius(CornerRadius::same(3))
                                        .fill(theme::accent_cyan()),
                                );
                            });

                            // ── Card 2: Collapsible Zero-Shot Voice Cloning Workbench (OpenVoice V2 · MIT) ──
                            ui.add_space(8.0);
                            theme::card_frame().show(ui, |ui| {
                                egui::CollapsingHeader::new(
                                    RichText::new(lang.pick(
                                        "音色克隆（可选模型）",
                                        "Zero-Shot Voice Cloning (OpenVoice V2)",
                                    ))
                                    .size(12.0)
                                    .strong(),
                                )
                                .id_salt("pet-voice-clone-card")
                                .default_open(
                                    settings.expert_mode
                                        || self.tts_engine == TtsEngine::VoiceClone
                                        || !self.cloned_voices.is_empty(),
                                )
                                .show(ui, |ui| {
                                    ui.add_space(4.0);
                                    if ui
                                        .checkbox(
                                            &mut consent.voice_cloning_ownership_consent,
                                            lang.pick(
                                                "我确认参考音频为本人声音或已获合法授权（仅本地提取声纹）",
                                                "I confirm lawful ownership/authorization of reference audio",
                                            ),
                                        )
                                        .changed()
                                    {
                                        *settings_dirty = true;
                                    }
                                    ui.add_space(4.0);
                                    ui.label(
                                        RichText::new(lang.pick("选择 3 至 15 秒的清晰人声录音（.wav）", "Reference WAV path (3-15s clean speech)"))
                                            .size(10.5)
                                            .color(theme::text_muted()),
                                    );
                                    ui.horizontal(|ui| {
                                        let field_w = if cfg!(any(windows, target_os = "macos")) {
                                            (ui.available_width() - 56.0).max(120.0)
                                        } else {
                                            ui.available_width()
                                        };
                                        ui.add(
                                            egui::TextEdit::singleline(&mut self.clone_ref_audio)
                                                .hint_text("/path/to/reference.wav")
                                                .desired_width(field_w),
                                        );
                                        #[cfg(any(windows, target_os = "macos"))]
                                        if ui.button(lang.pick("浏览", "Browse")).clicked()
                                            && let Some(picked) = rfd::FileDialog::new()
                                                .add_filter("WAV Audio", &["wav"])
                                                .pick_file()
                                        {
                                            self.clone_ref_audio = picked.to_string_lossy().into_owned();
                                        }
                                    });
                                    ui.add_space(4.0);
                                    ui.horizontal(|ui| {
                                        let half = ((ui.available_width() - 6.0) * 0.5).max(80.0);
                                        ui.add(
                                            egui::TextEdit::singleline(&mut self.clone_voice_id)
                                                .hint_text("音色 ID（英文）")
                                                .desired_width(half),
                                        );
                                        ui.add(
                                            egui::TextEdit::singleline(&mut self.clone_display_name)
                                                .hint_text(lang.pick("显示名称", "Display name"))
                                                .desired_width(half),
                                        );
                                    });
                                    ui.add_space(4.0);
                                    egui::ComboBox::from_id_salt("clone-base-speaker")
                                        .width(ui.available_width())
                                        .selected_text(format!(
                                            "{}: {}",
                                            lang.pick("基底音色", "Base"),
                                            if self.clone_base_voice == "auto" {
                                                "自动匹配音高"
                                            } else {
                                                &self.clone_base_voice
                                            }
                                        ))
                                        .show_ui(ui, |ui| {
                                            ui.selectable_value(
                                                &mut self.clone_base_voice,
                                                "auto".into(),
                                                "自动匹配音高",
                                            );
                                            for p in BUILTIN_VOICE_PRESETS {
                                                ui.selectable_value(
                                                    &mut self.clone_base_voice,
                                                    p.id.into(),
                                                    format!("{} · {} ({}Hz)", p.name, p.category_label, p.approx_f0_hz),
                                                );
                                            }
                                        });
                                    ui.add_space(4.0);
                                    let can_clone = !self.voice_job_busy
                                        && consent.voice_cloning_ownership_consent
                                        && !self.clone_ref_audio.trim().is_empty()
                                        && !self.clone_voice_id.trim().is_empty();
                                    if ui
                                        .add_enabled(
                                            can_clone,
                                            theme::primary_btn(lang.pick("提取声纹并创建克隆音色", "Extract & Clone Voice"), can_clone),
                                        )
                                        .on_disabled_hover_text(lang.pick(
                                            "需先勾选合法授权声明，并填写参考 .wav 路径与音色 ID",
                                            "Check ownership consent and provide WAV path + voice ID",
                                        ))
                                        .clicked()
                                    {
                                        self.spawn_clone_voice(tools, consent.voice_cloning_ownership_consent);
                                    }

                                    if !self.cloned_voices.is_empty() {
                                        ui.add_space(6.0);
                                        ui.separator();
                                        ui.label(
                                            RichText::new(format!(
                                                "{} ({})",
                                                lang.pick("已保存的克隆音色", "Saved Cloned Voices"),
                                                self.cloned_voices.len()
                                            ))
                                            .size(11.0)
                                            .strong(),
                                        );
                                        let mut delete_target: Option<String> = None;
                                        for prof in self.cloned_voices.clone() {
                                            ui.horizontal(|ui| {
                                                let key = format!("clone:{}", prof.voice_id);
                                                let active = self.voice_name == key;
                                                if ui
                                                    .selectable_label(
                                                        active,
                                                        format!("★ {} ({})", prof.display_name, prof.voice_id),
                                                    )
                                                    .clicked()
                                                {
                                                    self.voice_name = key;
                                                    self.tts_engine = TtsEngine::VoiceClone;
                                                    roster_dirty = true;
                                                }
                                                ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                                                    if ui
                                                        .add_enabled(!self.voice_job_busy, egui::Button::new("×").small())
                                                        .on_hover_text(lang.pick("删除此克隆音色", "Delete voice"))
                                                        .clicked()
                                                    {
                                                        delete_target = Some(prof.voice_id.clone());
                                                    }
                                                });
                                            });
                                        }
                                        if let Some(vid) = delete_target {
                                            self.spawn_delete_voice(tools, vid);
                                        }

                                        if self.cloned_voices.len() >= 2 {
                                            ui.add_space(4.0);
                                            ui.collapsing(lang.pick("音色融合（混合两个克隆音色）", "Blend Two Cloned Voices"), |ui| {
                                                ui.horizontal(|ui| {
                                                    let half = ((ui.available_width() - 6.0) * 0.5).max(80.0);
                                                    ui.add(
                                                        egui::TextEdit::singleline(&mut self.blend_voice_id)
                                                            .hint_text("混合音色 ID")
                                                            .desired_width(half),
                                                    );
                                                    ui.add(
                                                        egui::TextEdit::singleline(&mut self.blend_display_name)
                                                            .hint_text(lang.pick("音色名称", "Name"))
                                                            .desired_width(half),
                                                    );
                                                });
                                                egui::ComboBox::from_id_salt("blend-src-a")
                                                    .width(ui.available_width())
                                                    .selected_text(format!("A: {}", self.blend_source_a))
                                                    .show_ui(ui, |ui| {
                                                        for prof in &self.cloned_voices {
                                                            ui.selectable_value(
                                                                &mut self.blend_source_a,
                                                                prof.voice_id.clone(),
                                                                format!("{} ({})", prof.display_name, prof.voice_id),
                                                            );
                                                        }
                                                    });
                                                egui::ComboBox::from_id_salt("blend-src-b")
                                                    .width(ui.available_width())
                                                    .selected_text(format!("B: {}", self.blend_source_b))
                                                    .show_ui(ui, |ui| {
                                                        for prof in &self.cloned_voices {
                                                            ui.selectable_value(
                                                                &mut self.blend_source_b,
                                                                prof.voice_id.clone(),
                                                                format!("{} ({})", prof.display_name, prof.voice_id),
                                                            );
                                                        }
                                                    });
                                                ui.add(
                                                    egui::Slider::new(&mut self.blend_alpha, 0.1..=0.9)
                                                        .fixed_decimals(2)
                                                        .text(lang.pick("A 占比", "Weight A")),
                                                );
                                                let can_blend = !self.voice_job_busy
                                                    && consent.voice_cloning_ownership_consent
                                                    && !self.blend_voice_id.trim().is_empty()
                                                    && !self.blend_source_a.is_empty()
                                                    && !self.blend_source_b.is_empty()
                                                    && self.blend_source_a != self.blend_source_b;
                                                if ui
                                                    .add_enabled(
                                                        can_blend,
                                                        egui::Button::new(lang.pick("生成融合音色", "Create Blended Voice")),
                                                    )
                                                    .clicked()
                                                {
                                                    self.spawn_blend_voices(
                                                        tools,
                                                        consent.voice_cloning_ownership_consent,
                                                    );
                                                }
                                            });
                                        }
                                    }
                                });
                            });

                            // ── Card 3: Collapsible Model Pack & Face Link ──
                            ui.add_space(8.0);
                            theme::card_frame().show(ui, |ui| {
                                egui::CollapsingHeader::new(
                                    RichText::new(lang.pick(
                                        "模型包与面捕联动",
                                        "Model Pack & Face Link",
                                    ))
                                    .size(12.0)
                                    .strong(),
                                )
                                .id_salt("pet-model-link-card")
                                .default_open(settings.expert_mode || !tools.model.trim().is_empty())
                                .show(ui, |ui| {
                                    ui.horizontal(|ui| {
                                        theme::status_pill(
                                            ui,
                                            Some(link_face_to_pet),
                                            if link_face_to_pet {
                                                lang.pick("面捕已联动", "Face Linked")
                                            } else {
                                                lang.pick("未联动", "Unlinked")
                                            },
                                        );
                                        if ui
                                            .small_button(lang.pick("去面捕联动 →", "Face Track →"))
                                            .clicked()
                                        {
                                            *jump_stage = Some(crate::Stage::FaceCapture);
                                        }
                                    });
                                    ui.add_space(4.0);
                                    tools.setup(ui);
                                    ui.small("模型选择和启动控制位于中间。面捕联动控制工作台分层浮窗。");
                                });
                            });
                        });
                });
        }

        // Center: Interactive 2.5D Pet Stage + Host Controls
        egui::CentralPanel::default()
            .frame(egui::Frame::new().fill(theme::bg_canvas()).inner_margin(Margin::same(12)))
            .show(ctx, |ui| {
                ui.label(RichText::new(&self.status).size(11.5).color(theme::text_secondary()));
                ui.add_space(8.0);

                if narrow && show_left && show_right{
                    ui.horizontal_wrapped(|ui|{
                        ui.selectable_value(&mut self.compact_tools,false,"角色名单");
                        ui.selectable_value(&mut self.compact_tools,true,"语音与对话");
                    });
                }
                if let Some(pet) = self.instances.get_mut(self.selected) {
                    theme::elevated_card_frame(theme::bg_card()).show(ui, |ui| {
                        self.sessions.show(ui,pet,tools,settings,floating_pet,
                                live_preview.has_layers(),trigger_action,&mut self.status,&mut roster_dirty);
                        ui.horizontal_wrapped(|ui|{
                            let model_for_pkg=pet.model_path.clone();
                            let has_pkg_model=!model_for_pkg.trim().is_empty();
                            if ui
                                .add_enabled(
                                    has_pkg_model,
                                    theme::outline_btn(
                                        lang.pick("导出模型与桌宠配置", "Export Pet Assets"),
                                        has_pkg_model,
                                    )
                                    .small(),
                                )
                                .on_hover_text("导出 pet.json 与引用资源。运行需要安装本工作台。")
                                .on_disabled_hover_text("请先导入 .model3.json 或构建模型")
                                .clicked()
                            {
                                if let Some(out_root) =
                                    crate::workspace_store::WorkspaceLayout::default_root()
                                {
                                    let cfg = serde_json::json!({
                                        "display_name": pet.display_name,
                                        "topmost": pet.topmost,
                                        "click_through": pet.click_through,
                                        "voice_name": self.voice_name,
                                    });
                                    match crate::window_state::build_pet_package(
                                        std::path::Path::new(model_for_pkg.trim()),
                                        cfg,
                                        &out_root,
                                    ) {
                                        Ok((dest, files)) => {
                                            self.status = format!(
                                                "独立桌宠包已生成（{files} 个文件）：{}",
                                                dest.display()
                                            );
                                            log.push(LogLevel::Info, "PET", format!("Built pet package ({files} files)"));
                                        }
                                        Err(err) => {
                                            self.status = format!("打包独立桌宠失败：{err}");
                                        }
                                    }
                                }
                            }
                        });
                        if live_preview.has_layers(){
                            ui.collapsing("分层浮窗动作调试",|ui|{
                                ui.horizontal_wrapped(|ui|{
                                    for st in PET_STATES {
                                        if ui.selectable_label(pet.state==st,state_name(st)).clicked(){
                                            pet.state=st.into();
                                            roster_dirty=true;
                                            self.status=format!("{} · {}",pet.display_name,state_name(st));
                                        }
                                    }
                                });
                            });
                        }
                    });

                    // Interactive Live 2.5D Pet Stage
                    ui.add_space(10.0);
                    let pet_state = pet.state.clone();
                    let host=self.sessions.hosts.get(&pet.id);
                    let watching=host.is_some_and(|h|h.watching && h.report.ready());
                    let texture=host.filter(|_|watching).and_then(|h|h.texture.clone());
                    let chat_hold=self.sessions.chat_hold.filter(|(_,t)|t.elapsed().as_secs_f32()<4.0);
                    let pet_topmost = pet.topmost;
                    let pet_ct = pet.click_through;
                    theme::elevated_card_frame(theme::bg_card()).show(ui, |ui| {
                        ui.horizontal(|ui| {
                            ui.label(
                                RichText::new(if watching{"原生实机画面"}else{lang.pick("工作台分层预览", "Current Layers")})
                                    .size(13.0)
                                    .strong(),
                            );
                            ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                                let flags = format!(
                                    "{} · {} · {}",
                                    if pet_topmost { "置顶" } else { "普通层" },
                                    if pet_ct { "穿透" } else { "可拖拽" },
                                    if watching {"实机"}else if live_preview.has_layers() { "当前项目" } else { "未载入" }
                                );
                                ui.monospace(RichText::new(flags).size(10.5).color(theme::text_muted()));
                            });
                        });
                        ui.add_space(6.0);
                        let stage_h = (ui.available_height() - 12.0).max(110.0);
                        let (rect, response) = ui.allocate_exact_size(
                            egui::vec2(ui.available_width(), stage_h),
                            egui::Sense::click_and_drag(),
                        );
                        let painter = ui.painter_at(rect);
                        theme::draw_atelier_stage_bg(&painter, rect, true);
                        // Window-top perch bar ("可坐前台窗口上沿")
                        let perch_y = rect.bottom() - 28.0;
                        painter.line_segment(
                            [egui::pos2(rect.left() + 16.0, perch_y), egui::pos2(rect.right() - 16.0, perch_y)],
                            Stroke::new(2.0_f32, theme::accent_gold().linear_multiply(0.75)),
                        );

                        if watching {
                            if let Some(tex)=texture{
                                let size=tex.size_vec2();
                                let k=(rect.width()/size.x).min(rect.height()/size.y);
                                painter.image(tex.id(),egui::Rect::from_center_size(rect.center(),size*k),
                                    egui::Rect::from_min_max(egui::Pos2::ZERO,egui::pos2(1.,1.)),egui::Color32::WHITE);
                            }else{
                                painter.text(rect.center(),egui::Align2::CENTER_CENTER,"等待桌宠可见帧…",egui::FontId::proportional(13.),theme::text_secondary());
                            }
                            return;
                        }
                        if live_preview.has_layers() && response.dragged()
                            && let Some(pos) = response.interact_pointer_pos()
                        {
                            let drag_dx = response.drag_delta().x;
                            self.pet_pos.x = ((pos.x - rect.left()) / rect.width().max(1.0)).clamp(0.15, 0.85);
                            self.pet_pos.y = ((pos.y - rect.top()) / rect.height().max(1.0)).clamp(0.22, 0.80);
                            if live_preview.has_layers() {
                                live_preview.auto_showcase = false;
                                live_preview.params.angle_z = (drag_dx * 1.4).clamp(-22.0, 22.0);
                                live_preview.params.body_angle_z = (drag_dx * 0.6).clamp(-10.0, 10.0);
                            }
                            if let Some(p) = self.instances.get_mut(self.selected) {
                                p.state = "drag".into();
                            }
                        } else if response.drag_stopped() {
                            self.release_drag_to_fall();
                        } else if live_preview.has_layers() && response.clicked()
                            && let Some(p) = self.instances.get_mut(self.selected)
                        {
                            p.state = "stroke".into();
                            self.status = format!("抚摸了 {}，角色露出开心的表情", p.display_name);
                        }

                        if live_preview.has_layers() {
                            let expr = match pet_state.as_str() {
                                "stroke" => ExpressionPreset::Happy,
                                "alarm" => ExpressionPreset::Surprised,
                                "hide" => ExpressionPreset::Shy,
                                "pick" | "drag" => ExpressionPreset::Surprised,
                                "jump" => ExpressionPreset::Smile,
                                _ => ExpressionPreset::Neutral,
                            };
                            live_preview.set_expression(chat_hold.map(|v|v.0).unwrap_or(expr));
                            if pet_state != "drag" {
                                live_preview.auto_showcase = false;
                                let sway = match pet_state.as_str() {
                                    "walk" => (self.stage_elapsed * 4.8).sin() * 6.0,
                                    "alarm" => (self.stage_elapsed * 14.0).sin() * 10.0,
                                    "stroke" => (self.stage_elapsed * 3.5).sin() * 7.0,
                                    _ => 0.0,
                                };
                                live_preview.params.angle_z = live_preview.params.angle_z * 0.85 + sway * 0.15;
                                live_preview.params.body_angle_z = live_preview.params.body_angle_z * 0.85 + sway * 0.08;
                            }
                            if response.hovered()
                                && let Some(pointer) = response.hover_pos()
                            {
                                let gx = ((pointer.x - rect.left()) / rect.width().max(1.0)) * 2.0 - 1.0;
                                let gy = 1.0 - ((pointer.y - rect.top()) / rect.height().max(1.0)) * 2.0;
                                live_preview.set_gaze_target(gx, gy);
                            } else {
                                live_preview.clear_gaze_target();
                            }
                            live_preview.tick(ctx, false);

                            let char_h = (rect.height() - 56.0).max(30.0);
                            let char_w = (char_h * 0.78).min(rect.width() * 0.72);
                            let cx = rect.left() + rect.width() * self.pet_pos.x;
                            let cy = (rect.top() + rect.height() * self.pet_pos.y - char_h * 0.18)
                                .clamp(rect.top() + 16.0 + char_h * 0.50, rect.bottom() - 16.0 - char_h * 0.50);
                            let char_rect = egui::Rect::from_center_size(
                                egui::pos2(cx, cy),
                                egui::vec2(char_w, char_h),
                            );
                            live_preview.paint(&painter, char_rect, 1.0, false, false);
                            painter.text(
                                egui::pos2(rect.left() + 12.0, rect.bottom() - 8.0),
                                egui::Align2::LEFT_BOTTOM,
                                format!(
                                    "[{pet_state}] Gaze({:+.2},{:+.2}) Mouth {:.0}% HairPhys {:+.2}",
                                    live_preview.resolved.eyeball_x,
                                    live_preview.resolved.eyeball_y,
                                    live_preview.resolved.mouth_open * 100.0,
                                    live_preview.physics.front_sway_scalar(),
                                ),
                                egui::FontId::monospace(10.5),
                                theme::accent_cyan(),
                            );
                        } else {
                            painter.text(rect.center(), egui::Align2::CENTER_CENTER,
                                "请导入分层工程，或部署模型后查看实机画面",
                                egui::FontId::proportional(12.),theme::text_secondary());
                        }

                        if self.show_subtitle && (self.lip_sync.active || !self.subtitle_preview.trim().is_empty()) {
                            let shown = if self.lip_sync.active {
                                self.lip_sync.text.as_str()
                            } else {
                                self.subtitle_preview.trim()
                            };
                            let max_text_w = (rect.width() - 56.0).max(120.0).min(460.0);
                            let galley = painter.layout(
                                shown.to_owned(),
                                egui::FontId::proportional(11.5),
                                theme::text_primary(),
                                max_text_w,
                            );
                            let pad = egui::vec2(26.0, 12.0);
                            let bubble_size = egui::vec2(
                                (galley.size().x + pad.x).clamp(92.0, (rect.width() - 24.0).max(92.0)),
                                (galley.size().y + pad.y).max(28.0),
                            );
                            let bubble = egui::Rect::from_center_size(
                                egui::pos2(rect.center().x, rect.top() + 12.0 + bubble_size.y * 0.5),
                                bubble_size,
                            );
                            painter.rect(
                                bubble,
                                CornerRadius::same(12),
                                theme::card_tint(238),
                                Stroke::new(1.0_f32, theme::accent_lavender()),
                                egui::StrokeKind::Inside,
                            );
                            let text_pos = bubble.center() - galley.size() * 0.5;
                            painter.galley(text_pos, galley, theme::text_primary());
                        }
                    });
                }
            });

        if roster_dirty {
            self.persist(log);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn compiled_models_do_not_replace_other_pets() {
        let mut panel = PetCenterPanel { instances: vec![PetInstance::default()], roster_path: None, ..Default::default() };
        panel.register_compiled_model("A","first");
        panel.register_compiled_model("B","second");
        panel.register_compiled_model("A","third");
        assert_eq!(panel.instances.len(),2);
        assert_eq!(panel.instances[0].model_path,"third");
        assert_eq!(panel.instances[1].model_path,"second");
        let id=panel.instances[0].id.clone();
        panel.sessions.profiles.entry(id).or_default().start_on_login=true;
        panel.register_compiled_model("A","new");
        assert_eq!(panel.instances[0].model_path,"third");
        assert_eq!(panel.instances[panel.selected].model_path,"new");
        panel.register_compiled_model("A","third");
        assert_eq!(panel.selected,0);
    }

    #[test]
    fn character_change_cancels_inflight_synthesis_and_drops_old_phonemes() {
        let mut panel = PetCenterPanel { roster_path:None, ..Default::default() };
        panel.register_imported_model("first.model3.json");
        panel.synth_pending=true;
        panel.lip_sync.start("啊咿呜");
        panel.register_imported_model("second.model3.json");
        assert!(!panel.lip_sync.active && !panel.synth_pending);
        assert!(panel.lip_sync.visemes.is_empty());
    }

    #[test]
    fn missing_audio_analysis_does_not_create_phantom_lips() {
        let mut player = LipSyncPlayer::default();
        player.start_audio_timeline("无音频", AudioLipSyncTimeline{
            duration_sec:1.,fps:30.,frames:vec![],
        });
        assert!(!player.active);
        assert_eq!(player.mouth_open,0.);
    }

    #[test]
    fn pet_roster_persists_atomically_and_reloads() {
        let tmp = tempfile::tempdir().unwrap();
        let path = tmp.path().join("pets/roster.json");
        let mut panel = PetCenterPanel {
            instances: vec![
                PetInstance {
                    id: "pet_1".into(),
                    display_name: "小蓝".into(),
                    model_path: "/models/blue.model3.json".into(),
                    active: true,
                    state: "sit".into(),
                    topmost: true,
                    click_through: true,
                },
            ],
            tts_engine: TtsEngine::VoiceClone,
            volume: 0.65,
            muted: false,
            show_subtitle: true,
            voice_name: "clone:my_voice_01".into(),
            speech_speed: 1.15,
            clone_tau: 0.35,
            roster_path: Some(path.clone()),
            ..Default::default()
        };
        panel.save_roster_to(&path).unwrap();
        let loaded = PetCenterPanel::load_roster_from(&path).unwrap();
        assert_eq!(loaded.instances.len(), 1);
        assert_eq!(loaded.instances[0].display_name, "小蓝");
        assert_eq!(loaded.instances[0].state, "sit");
        assert!(loaded.instances[0].click_through);
        assert_eq!(loaded.tts_engine, TtsEngine::VoiceClone);
        assert_eq!(loaded.voice_name, "clone:my_voice_01");
        assert!((loaded.speech_speed - 1.15).abs() < 1e-4);
        assert!((loaded.clone_tau - 0.35).abs() < 1e-4);
        panel.instances.push(PetInstance::default());
        assert!(!panel.can_activate(1));
    }

    #[test]
    fn persisted_roster_loads_legacy_json_without_voice_clone_fields() {
        let legacy_json = r#"{
            "instances": [],
            "tts_engine": "LocalPiper",
            "volume": 0.7,
            "muted": false,
            "show_subtitle": true,
            "voice_name": "default"
        }"#;
        let loaded: PersistedRoster = serde_json::from_str(legacy_json).unwrap();
        assert_eq!(loaded.tts_engine, TtsEngine::LocalPiper);
        assert_eq!(loaded.voice_name, "default");
    }

    #[test]
    fn lip_sync_maps_text_to_visemes_and_mouth_envelope() {
        let mut player = LipSyncPlayer::default();
        player.start("aiueo 你好");
        assert!(player.active);
        assert!(!player.is_audio_driven());
        assert!(player.visemes.len() >= 5);
        assert_eq!(&player.visemes[..5], &[0, 1, 2, 3, 4]);
        player.step(0.07);
        assert!(player.mouth_open > 0.1);
        assert!(player.current_viseme.is_some());
        player.step(20.0);
        assert!(!player.active);
        assert_eq!(player.mouth_open, 0.0);
    }

    #[test]
    fn audio_lip_sync_timeline_drives_continuous_aeiou_and_stops() {
        let tl = AudioLipSyncTimeline {
            fps: 30.0,
            duration_sec: 0.10,
            frames: vec![
                AudioLipSyncFrame {
                    t: 0.0,
                    mouth_open: 0.82,
                    viseme: 0,
                    a: 0.64,
                    i: 0.10,
                    u: 0.04,
                    e: 0.02,
                    o: 0.02,
                },
                AudioLipSyncFrame {
                    t: 0.033,
                    mouth_open: 0.55,
                    viseme: 4,
                    a: 0.05,
                    i: 0.02,
                    u: 0.08,
                    e: 0.05,
                    o: 0.35,
                },
                AudioLipSyncFrame {
                    t: 0.066,
                    mouth_open: 0.02,
                    viseme: 0,
                    a: 0.0,
                    i: 0.0,
                    u: 0.0,
                    e: 0.0,
                    o: 0.0,
                },
            ],
        };
        let mut player = LipSyncPlayer::default();
        player.start_audio_timeline("测试语音", tl);
        assert!(player.active && player.is_audio_driven());
        let inp0 = player.to_lip_sync_input();
        assert!((inp0.mouth_open - 0.82).abs() < 1e-4);
        assert_eq!(inp0.vowel, Some('A'));
        assert!(inp0.vowels.is_some());
        assert!((inp0.vowels.unwrap()[0] - 0.64).abs() < 1e-4);

        player.step(0.04);
        let inp1 = player.to_lip_sync_input();
        assert_eq!(inp1.vowel, Some('O'));
        assert!((inp1.vowels.unwrap()[4] - 0.35).abs() < 1e-4);

        player.step(0.20);
        assert!(!player.active);
        assert_eq!(player.mouth_open, 0.0);
        assert!(player.current_vowels.is_none());
    }

    #[test]
    fn drag_release_transitions_to_fall_and_lands_idle() {
        let mut panel = PetCenterPanel::default();
        panel.instances[0].state = "drag".into();
        panel.pet_pos = egui::vec2(0.5, 0.25);
        panel.release_drag_to_fall();
        assert_eq!(panel.instances[0].state, "fall");
        for _ in 0..40 {
            panel.tick_physics(0.05);
        }
        assert_eq!(panel.instances[0].state, "idle");
        assert!((panel.pet_pos.y - 0.72).abs() < 1e-4);
    }
}
