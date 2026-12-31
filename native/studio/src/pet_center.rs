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

pub const PET_STATES: [&str; 10] = [
    "idle", "walk", "sit", "pick", "drag", "fall", "stroke", "jump", "hide", "alarm",
];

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
    instances: Vec<PetInstance>,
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
            self.start(text);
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
        let ws_root = WorkspaceLayout::default_root();
        let roster_path = ws_root.as_ref().map(|r| r.join("pets").join("roster.json"));
        let voices_dir = ws_root.as_ref().map(|r| r.join("voices"));
        let voice_cache_dir = ws_root.as_ref().map(|r| r.join("cache").join("voice_out"));
        let mut panel = Self {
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
            subtitle_preview: "你好呀，欢迎来到皮格马利翁工作台！现在内置了五十种常见音色，也支持零样本声音克隆。".into(),
            status: "就绪 · 已内置 50 种离线常见音色（萝莉/少女/御姐/正太/大叔/播音/英文）与 OpenVoice V2 声音克隆".into(),
            lip_sync: LipSyncPlayer::default(),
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
        if let Some(path) = roster_path
            && let Ok(loaded) = Self::load_roster_from(&path)
        {
            if !loaded.instances.is_empty() {
                panel.instances = loaded.instances;
                panel.next_id_seq = panel.instances.len() + 1;
            }
            panel.tts_engine = loaded.tts_engine;
            panel.volume = if loaded.volume > 0.0 {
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
    for a in args {
        cmd.arg(a);
    }
    let out = cmd
        .output()
        .map_err(|e| format!("无法启动本地 Python 语音引擎 ({python}): {e}"))?;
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
            instances: self.instances.clone(),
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

    fn spawn_synthesize(&mut self, tools: &Tools, text: String) {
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
        let voice = self.voice_name.trim().to_owned();
        let speed = self.speech_speed;
        let tau = self.clone_tau;
        let try_play = !self.muted;
        let use_clone = self.tts_engine == TtsEngine::VoiceClone || voice.starts_with("clone:");

        let (tx, rx) = mpsc::channel();
        self.voice_job_rx = Some(rx);
        self.voice_job_busy = true;
        self.voice_job_label = if use_clone {
            format!("正在本地零样本克隆合成（{voice}）…")
        } else {
            format!("正在本地神经语音合成（{voice}）…")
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
            if use_clone {
                args.push("--tau".into());
                args.push(format!("{tau:.2}"));
            }
            if try_play {
                args.push("--play".into());
            }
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
                        mode_label: if val["mode"].as_str() == Some("voice_clone") {
                            "OpenVoice V2 克隆".into()
                        } else {
                            "Kokoro 本地神经语音".into()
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
                if let Some(err) = error {
                    self.lip_sync.start(&text);
                    self.status = format!("本地神经语音合成失败（已降级文本口型）：{err}");
                    log.push(LogLevel::Warn, "VOICE", format!("语音合成失败：{err}"));
                } else if let Some(sum) = summary {
                    if let Some(tl) = lip_sync {
                        self.lip_sync.start_audio_timeline(&text, tl);
                    } else {
                        self.lip_sync.start(&text);
                    }
                    let sim_str = match (sum.src_cosine, sum.cloned_cosine) {
                        (Some(s), Some(c)) => format!(" · 声纹相似度 {s:.2}→{c:.2}"),
                        _ => String::new(),
                    };
                    self.status = format!(
                        "{} 完成：{:.2}s · {:.1}dBFS · F0 {:.0}Hz{sim_str}",
                        sum.mode_label, sum.duration_sec, sum.rms_dbfs, sum.median_f0_hz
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

    fn can_activate(&self, max_concurrent: usize) -> bool {
        let active_count = self.instances.iter().filter(|p| p.active).count();
        active_count < max_concurrent
    }

    fn next_unique_id(&mut self) -> String {
        loop {
            let candidate = format!("pet_{}", self.next_id_seq);
            self.next_id_seq += 1;
            if !self.instances.iter().any(|p| p.id == candidate) {
                return candidate;
            }
        }
    }

    fn tick_physics(&mut self, dt: f32) {
        self.stage_elapsed += dt.max(0.0);
        self.lip_sync.step(dt);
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
        let display = if name.trim().is_empty() {
            "自建角色".to_string()
        } else {
            name.trim().to_string()
        };
        if let Some(idx) = self
            .instances
            .iter()
            .position(|p| p.display_name == display || p.id == "pet_default")
        {
            self.instances[idx].display_name = display;
            self.instances[idx].model_path = model3_path.to_string();
            self.instances[idx].active = true;
            self.selected = idx;
        } else {
            let id = self.next_unique_id();
            self.instances.push(PetInstance {
                id,
                display_name: display,
                model_path: model3_path.to_string(),
                active: true,
                state: "walk".into(),
                topmost: true,
                click_through: false,
            });
            self.selected = self.instances.len().saturating_sub(1);
        }
        if let Some(path) = &self.roster_path {
            let _ = self.save_roster_to(path);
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
        live_preview.set_lip_sync(self.lip_sync.to_lip_sync_input());
        if self.lip_sync.active
            || self.voice_job_busy
            || live_preview.has_layers()
            || floating_pet.open
            || self
                .instances
                .get(self.selected)
                .is_some_and(|p| p.active || matches!(p.state.as_str(), "walk" | "fall" | "jump" | "alarm"))
        {
            ctx.request_repaint_after(std::time::Duration::from_millis(16));
        }

        let panel_frame = theme::floating_island_frame()
            .outer_margin(Margin::symmetric(8, 6));

        let active_count = self.instances.iter().filter(|p| p.active).count();

        if show_left {
            egui::SidePanel::left("pet-left")
                .default_width(276.0)
                .frame(panel_frame)
                .show(ctx, |ui| {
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
                        let mut remove_idx = None;
                        let count = self.instances.len();
                        for (i, pet) in self.instances.iter().enumerate() {
                            ui.horizontal(|ui| {
                                if ui.selectable_label(self.selected == i, &pet.display_name).clicked()
                                {
                                    self.selected = i;
                                }
                                ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                                    if count > 1 && ui.small_button("×").on_hover_text("移除实例").clicked() {
                                        remove_idx = Some(i);
                                    }
                                    theme::badge(
                                        ui,
                                        &pet.state,
                                        if pet.active { theme::status_ok() } else { theme::text_muted() },
                                        theme::bg_elevated(),
                                    );
                                });
                            });
                        }
                        if let Some(idx) = remove_idx {
                            self.instances.remove(idx);
                            self.selected = self.selected.min(self.instances.len().saturating_sub(1));
                            roster_dirty = true;
                            log.push(LogLevel::Info, "PET", "Removed pet instance slot");
                        }
                    });

                    // Viewer-Grade Runtime QA & Compiled Live2D Deploy Verification Card
                    ui.add_space(8.0);
                    theme::card_frame().show(ui, |ui| {
                        ui.horizontal(|ui| {
                            ui.label(
                                RichText::new(lang.pick("运行时验收与交付状态", "Runtime QA & Deploy"))
                                    .size(12.5)
                                    .strong(),
                            );
                            if let Some(rep) = &pipeline.last_build {
                                theme::badge(
                                    ui,
                                    if rep.validation_valid { "QA 通过" } else { "待复核" },
                                    if rep.validation_valid {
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
                            ui.label(
                                RichText::new(format!(
                                    "✓ {} · {} 层 / {} 顶 / {} 面 · 漏覆盖 {} px",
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
                                    "moc3 {:.1} KB · 表情 {} · 物理 {} · motion3 {} · UV/遮罩探针 {}",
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
                                    "官方 Cubism Core：已验证通过"
                                } else {
                                    "原生 2.5D 透明浮窗：已就绪（官方 Core 待本机验证）"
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
                                        lang.pick("运行模型 Diff 比对", "Run Model Diff"),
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
                                            "Diff 结果：0 回归差异（网格 {} · 贴图 {}）",
                                            diff.summary_b.mesh_count, diff.summary_b.textures
                                        )
                                    } else {
                                        format!(
                                            "Diff 检出变化：部件 -{} / +{}",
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
                                    "尚未编译模型包；可先在「2 绑定与变形」一键编译，或直接点击右侧「直出系统桌面」运行当前 2.5D 角色。",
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
                                "名单自动持久化至 workspace/pets/roster.json；支持原生透明浮窗与 Windows 宿主双轨运行。",
                                "Roster persists to workspace/pets/roster.json; native floating pet + Windows host.",
                            ))
                            .size(10.5)
                            .color(theme::text_muted()),
                        );
                    });
                        });
                });
        }

        if show_right {
            egui::SidePanel::right("pet-right")
                .default_width(322.0)
                .min_width(284.0)
                .frame(panel_frame)
                .show(ctx, |ui| {
                    ui.horizontal(|ui| {
                        ui.spacing_mut().item_spacing.x = 5.0;
                        if theme::segmented_tab(
                            ui,
                            self.right_tab == PetRightTab::Voice,
                            lang.pick("语音 · 50 音色 & 克隆", "Voice · 50 Presets & Clone"),
                        )
                        .clicked()
                        {
                            self.right_tab = PetRightTab::Voice;
                        }
                        if theme::segmented_tab(
                            ui,
                            self.right_tab == PetRightTab::Chat,
                            lang.pick("AI 伴侣对话", "AI Companion Chat"),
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
                                    if let Some(preset) = sig.emotion_preset {
                                        live_preview.set_expression(preset);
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
                                        RichText::new(lang.pick("语音合成与口型驱动", "Voice Synthesis & Lip-Sync"))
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
                                    if ui.selectable_value(&mut self.tts_engine, TtsEngine::LocalNeural, lang.pick("本地神经语音", "Kokoro TTS")).changed()
                                        || ui.selectable_value(&mut self.tts_engine, TtsEngine::VoiceClone, lang.pick("零样本克隆", "Voice Clone")).changed()
                                        || ui.selectable_value(&mut self.tts_engine, TtsEngine::LocalPiper, "Piper").changed()
                                        || ui.selectable_value(&mut self.tts_engine, TtsEngine::LocalVoicevox, "VOICEVOX").changed()
                                        || ui.selectable_value(&mut self.tts_engine, TtsEngine::EdgeTtsOnline, "Edge-TTS").changed()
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
                                } else if self.tts_engine == TtsEngine::VoiceClone {
                                    ui.label(
                                        RichText::new(lang.pick(
                                            "OpenVoice V2 ONNX (MIT) + Kokoro (Apache-2.0) · 纯本地零上传。",
                                            "OpenVoice V2 ONNX (MIT) + Kokoro (Apache-2.0) · 100% local.",
                                        ))
                                        .size(10.5)
                                        .color(theme::accent_cyan()),
                                    );
                                } else {
                                    ui.label(
                                        RichText::new(lang.pick(
                                            "Kokoro-82M v1.1 FP32 (Apache-2.0) · 已内置 50 种常见离线音色。",
                                            "Kokoro-82M v1.1 FP32 (Apache-2.0) · 50 built-in offline voices.",
                                        ))
                                        .size(10.5)
                                        .color(theme::status_ok()),
                                    );
                                }

                                ui.add_space(4.0);
                                // Sculptural Animated 3D Audio Waveform Orb + Active Voice Summary
                                let active_label = self.current_voice_display_label();
                                let preset_opt = find_builtin_preset(&self.voice_name);
                                ui.horizontal(|ui| {
                                    let orb_d = 66.0_f32;
                                    let (o_rect, _) = ui.allocate_exact_size(
                                        egui::vec2(orb_d, orb_d),
                                        egui::Sense::hover(),
                                    );
                                    let op = ui.painter_at(o_rect);
                                    let c = o_rect.center();
                                    let energy = if self.lip_sync.active {
                                        self.lip_sync.mouth_open.clamp(0.08, 1.0)
                                    } else {
                                        0.16 + 0.06 * (self.stage_elapsed * 2.2).sin().abs()
                                    };
                                    let base_r = 18.0_f32 + energy * 4.0;
                                    // Ambient outer halo
                                    op.circle_filled(c, base_r + 11.0, theme::accent_cyan_bg());
                                    op.circle_filled(c, base_r + 3.0, theme::viewport_bg());
                                    // Radial harmonic waveform ring (36 radial spokes)
                                    let spokes = 36_usize;
                                    let mut ring_pts = Vec::with_capacity(spokes + 1);
                                    for i in 0..=spokes {
                                        let idx = i % spokes;
                                        let ang = (idx as f32 / spokes as f32) * std::f32::consts::TAU;
                                        let wave = (ang * 5.0 + self.stage_elapsed * 5.5).sin() * 0.55
                                            + (ang * 3.0 - self.stage_elapsed * 3.2).cos() * 0.45;
                                        let rr = base_r + (2.0 + energy * 8.5) * (0.45 + 0.55 * wave.abs());
                                        ring_pts.push(egui::pos2(c.x + ang.cos() * rr, c.y + ang.sin() * rr));
                                    }
                                    op.add(egui::Shape::line(
                                        ring_pts,
                                        Stroke::new(1.8_f32, theme::accent_cyan()),
                                    ));
                                    // Inner Champagne-Gold resonance ring
                                    op.circle_stroke(
                                        c,
                                        (base_r * 0.72).max(10.0),
                                        Stroke::new(1.3_f32, theme::accent_gold()),
                                    );
                                    let viseme_txt = self
                                        .lip_sync
                                        .current_viseme
                                        .and_then(|vi| VISEMES.get(vi).copied())
                                        .unwrap_or(if self.voice_job_busy { "…" } else { "♪" });
                                    op.text(
                                        c,
                                        egui::Align2::CENTER_CENTER,
                                        viseme_txt,
                                        egui::FontId::monospace(14.0),
                                        theme::text_primary(),
                                    );
                                    ui.add_space(4.0);
                                    ui.vertical(|ui| {
                                        ui.horizontal(|ui| {
                                            theme::badge(
                                                ui,
                                                "当前音色",
                                                theme::accent_cyan(),
                                                theme::accent_cyan_bg(),
                                            );
                                            if self.lip_sync.active {
                                                theme::badge(
                                                    ui,
                                                    "口型同步中",
                                                    theme::accent_gold(),
                                                    theme::accent_gold_bg(),
                                                );
                                            }
                                        });
                                        ui.label(RichText::new(active_label).size(11.5).strong());
                                        if let Some(preset) = preset_opt {
                                            ui.label(
                                                RichText::new(format!(
                                                    "{} · ~{}Hz",
                                                    preset.tag, preset.approx_f0_hz
                                                ))
                                                .size(10.0)
                                                .color(theme::text_muted()),
                                            );
                                        }
                                    });
                                });
                                if let Some(preset) = preset_opt {
                                    ui.label(
                                        RichText::new(preset.desc)
                                            .size(10.0)
                                            .color(theme::text_muted()),
                                    );
                                }

                                ui.add_space(2.0);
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
                                            "搜索 50 音色：萝莉 / 御姐 / 正太 / AI…",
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
                                                        RichText::new(lang.pick("无匹配音色，请更换关键词", "No matching voices"))
                                                            .size(10.5)
                                                            .color(theme::text_muted()),
                                                    );
                                                }
                                            });
                                    });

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
                                        .hint_text(lang.pick("输入台词（Ctrl+Enter 立即合成，支持中/英）…", "Enter speech text (Ctrl+Enter to synthesize)...")),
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
                                                theme::primary_btn(lang.pick("合成语音并驱动口型", "Synthesize & Lip-Sync"), can_synth),
                                            )
                                            .on_disabled_hover_text(lang.pick(
                                                "等待后台合成完成，或检查文本/联网授权",
                                                "Wait for active job, or check text / consent",
                                            ))
                                            .clicked()
                                    {
                                        let text = self.subtitle_preview.clone();
                                        match self.tts_engine {
                                            TtsEngine::LocalNeural
                                            | TtsEngine::VoiceClone
                                            | TtsEngine::LocalPiper => {
                                                self.spawn_synthesize(tools, text);
                                            }
                                            TtsEngine::EdgeTtsOnline => {
                                                self.lip_sync.start(&text);
                                                self.status = lang
                                                    .pick("已触发口型同步（Edge-TTS 已获授权）", "Lip-sync active (Edge-TTS consented)")
                                                    .into();
                                                log.push(LogLevel::Info, "TTS", "Started Edge-TTS lip-sync");
                                            }
                                            TtsEngine::LocalVoicevox => {
                                                self.lip_sync.start(&text);
                                                self.status = lang
                                                    .pick("VOICEVOX 未检出外部服务，已启用字幕与音素口型同步", "VOICEVOX external service not found; subtitle lip-sync active")
                                                    .into();
                                                log.push(LogLevel::Info, "TTS", "Started VOICEVOX fallback lip-sync");
                                            }
                                        }
                                    }
                                    if self.lip_sync.active && ui.button(lang.pick("停止", "Stop")).clicked() {
                                        self.lip_sync.stop();
                                    }
                                });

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
                                        "零样本声音克隆（OpenVoice V2 · MIT）",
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
                                        RichText::new(lang.pick("参考音频路径（建议 3–15 秒清晰人声 .wav）", "Reference WAV path (3-15s clean speech)"))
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
                                                .hint_text("ASCII ID (my_char)")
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
                                                "自动匹配基频 (auto)"
                                            } else {
                                                &self.clone_base_voice
                                            }
                                        ))
                                        .show_ui(ui, |ui| {
                                            ui.selectable_value(
                                                &mut self.clone_base_voice,
                                                "auto".into(),
                                                "自动匹配基频 (auto)",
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
                                                            .hint_text("blend_id")
                                                            .desired_width(half),
                                                    );
                                                    ui.add(
                                                        egui::TextEdit::singleline(&mut self.blend_display_name)
                                                            .hint_text(lang.pick("融合名称", "Name"))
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
                                    if ui
                                        .button(lang.pick("导入外部模型包 (.model3/.iki/.zip)", "Import Model Pack"))
                                        .clicked()
                                    {
                                        *trigger_action = Some(crate::PathAction::ImportModelPack);
                                    }
                                    ui.add_space(4.0);
                                    tools.setup(ui);
                                    if ui
                                        .add(
                                            egui::TextEdit::singleline(&mut tools.model)
                                                .hint_text(".model3.json / .iki")
                                                .desired_width(f32::INFINITY),
                                        )
                                        .changed()
                                        && let Some(pet) = self.instances.get_mut(self.selected)
                                    {
                                        pet.model_path = tools.model.clone();
                                        roster_dirty = true;
                                    }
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

                let can_activate = self.can_activate(settings.max_concurrent_pets);
                let host_running = tools.is_pet_running();
                if let Some(pet) = self.instances.get_mut(self.selected) {
                    theme::elevated_card_frame(theme::bg_card()).show(ui, |ui| {
                        ui.horizontal(|ui| {
                            ui.label(RichText::new(&pet.display_name).size(18.0).strong());
                            theme::badge(
                                ui,
                                &pet.state,
                                theme::accent_coral(),
                                theme::status_err_bg(),
                            );
                            if host_running || floating_pet.open {
                                theme::status_pill(
                                    ui,
                                    Some(true),
                                    if floating_pet.open {
                                        lang.pick("桌面透明浮窗运行中", "Floating On Desktop")
                                    } else {
                                        lang.pick("原生宿主运行中", "Host Running")
                                    },
                                );
                            }
                            ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                                let float_lbl = if floating_pet.open {
                                    lang.pick("收回桌面浮窗", "Close Desktop Pet")
                                } else {
                                    lang.pick("↗ 直出系统桌面", "↗ Pop Out to Desktop")
                                };
                                let can_float = floating_pet.open || live_preview.has_layers();
                                if ui
                                    .add_enabled(can_float, theme::primary_btn(float_lbl, can_float))
                                    .on_hover_text(lang.pick(
                                        "无边框像素级透明置顶浮窗，直接出现在用户桌面上 60 FPS 自由漫步、拖拽抛落、摸头互动",
                                        "Borderless transparent floating OS window directly on desktop with 60 FPS free roaming & drag physics",
                                    ))
                                    .clicked()
                                {
                                    if floating_pet.open {
                                        floating_pet.close();
                                        pet.active = false;
                                        roster_dirty = true;
                                        self.status = "已收回系统桌面透明浮窗".into();
                                    } else if !can_activate && !pet.active {
                                        self.status = lang
                                            .pick("已达并发宠物上限，请在左侧调整配额", "Max concurrent pet limit reached")
                                            .into();
                                    } else {
                                        floating_pet.launch(&pet.display_name, pet.topmost, pet.click_through);
                                        pet.active = true;
                                        pet.state = "walk".into();
                                        roster_dirty = true;
                                        self.status = format!(
                                            "已将「{}」直出到系统桌面（60 FPS 自由移动 / 拖拽抛落 / 鼠标穿透）",
                                            pet.display_name
                                        );
                                        log.push(
                                            LogLevel::Info,
                                            "PET",
                                            format!("Floating desktop pet launched: {}", pet.display_name),
                                        );
                                    }
                                }
                                let label = if pet.active {
                                    lang.pick("停止实例", "Stop")
                                } else {
                                    lang.pick("启用实例", "Activate")
                                };
                                if ui.add(theme::outline_btn(label, true)).clicked() {
                                    if !pet.active && !can_activate {
                                        self.status = lang
                                            .pick("已达并发宠物上限，请在左侧调整配额", "Max concurrent pet limit reached")
                                            .into();
                                        log.push(LogLevel::Warn, "PET", "Activation blocked by quota");
                                    } else {
                                        pet.active = !pet.active;
                                        roster_dirty = true;
                                        if pet.active {
                                            let model = if pet.model_path.trim().is_empty() {
                                                tools.model.clone()
                                            } else {
                                                pet.model_path.clone()
                                            };
                                            if !model.trim().is_empty() && cfg!(windows) {
                                                if let Err(err) = tools.launch_pet_with_options(
                                                    &model,
                                                    pet.topmost,
                                                    pet.click_through,
                                                    settings.max_concurrent_pets,
                                                ) {
                                                    if live_preview.has_layers() {
                                                        floating_pet.launch(&pet.display_name, pet.topmost, pet.click_through);
                                                        self.status = format!("已切换为原生 2.5D 透明浮窗直出桌面（外部宿主提示：{err}）");
                                                    } else {
                                                        self.status = format!("原生宿主启动失败，已回退内置舞台：{err}");
                                                    }
                                                }
                                            } else if live_preview.has_layers() {
                                                floating_pet.launch(&pet.display_name, pet.topmost, pet.click_through);
                                                self.status = lang
                                                    .pick(
                                                        "实例已启用：原生透明浮窗已直出系统桌面（支持自由漫步、拖拽抛落与鼠标穿透）",
                                                        "Instance active: native transparent floating pet launched on desktop",
                                                    )
                                                    .into();
                                            } else {
                                                self.status = lang
                                                    .pick(
                                                        "实例已启用（内置 2.5D 10 态预览舞台运行中；请先分层或一键生成以直出桌面）",
                                                        "Instance active (built-in 2.5D stage; run layering/auto-build to pop out on desktop)",
                                                    )
                                                    .into();
                                            }
                                        } else {
                                            tools.stop_pet();
                                            floating_pet.close();
                                            self.status = format!("已停止实例 {}", pet.display_name);
                                        }
                                        log.push(
                                            LogLevel::Info,
                                            "PET",
                                            format!("{} active={}", pet.id, pet.active),
                                        );
                                    }
                                }
                            });
                        });
                        ui.add_space(6.0);
                        ui.horizontal_wrapped(|ui| {
                            if ui.checkbox(&mut pet.topmost, lang.pick("窗口置顶", "Always on top")).changed() {
                                floating_pet.topmost = pet.topmost;
                                roster_dirty = true;
                            }
                            if ui.checkbox(&mut pet.click_through, lang.pick("鼠标穿透", "Click-through")).changed() {
                                floating_pet.click_through = pet.click_through;
                                roster_dirty = true;
                            }
                            if ui.checkbox(&mut floating_pet.auto_roam, lang.pick("桌面自由漫步", "Auto Roam")).changed() {
                                self.status = if floating_pet.auto_roam {
                                    "已开启桌面自由巡航漫步".into()
                                } else {
                                    "已暂停自主漫步（仍可自由拖拽）".into()
                                };
                            }
                            if floating_pet.open {
                                if ui.small_button(lang.pick("跳一下", "Jump")).clicked() {
                                    floating_pet.trigger_jump();
                                }
                                if ui.small_button(lang.pick("边缘探头", "Peek")).clicked() {
                                    floating_pet.trigger_peek_edge();
                                }
                            }
                            let model_for_pkg = if pet.model_path.trim().is_empty() {
                                tools.model.clone()
                            } else {
                                pet.model_path.clone()
                            };
                            let has_pkg_model = !model_for_pkg.trim().is_empty();
                            if !has_pkg_model
                                && ui
                                    .add(theme::outline_btn(lang.pick("选模型包…", "Pick Model…"), true).small())
                                    .on_hover_text("指定 .model3.json 后即可打包独立桌宠包")
                                    .clicked()
                            {
                                *trigger_action = Some(crate::PathAction::ImportModelPack);
                            }
                            if ui
                                .add_enabled(
                                    has_pkg_model,
                                    theme::outline_btn(
                                        lang.pick("打包独立桌宠包 (pet.json)", "Build Pet Package"),
                                        has_pkg_model,
                                    )
                                    .small(),
                                )
                                .on_disabled_hover_text("请点击左侧「选模型包…」指定 model3.json 路径")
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
                        ui.add_space(6.0);
                        ui.label(
                            RichText::new(lang.pick("状态机切换（支持拖拽→松手下落→落地待机；移动鼠标可实时眼神跟随）", "State Machine (drag → fall → idle; move mouse for real-time gaze)"))
                                .size(12.0)
                                .strong(),
                        );
                        ui.add_space(4.0);
                        ui.horizontal_wrapped(|ui| {
                            for st in PET_STATES {
                                if ui.selectable_label(pet.state == st, st).clicked() {
                                    pet.state = st.into();
                                    roster_dirty = true;
                                    self.status = format!("{} → {}", pet.display_name, st);
                                }
                            }
                        });
                    });

                    // Interactive Live 2.5D Pet Stage
                    ui.add_space(10.0);
                    let pet_state = pet.state.clone();
                    let pet_active = pet.active;
                    let pet_topmost = pet.topmost;
                    let pet_ct = pet.click_through;
                    theme::elevated_card_frame(theme::bg_card()).show(ui, |ui| {
                        ui.horizontal(|ui| {
                            ui.label(
                                RichText::new(lang.pick("实时 2.5D 桌宠交互舞台", "Live 2.5D Pet Stage"))
                                    .size(13.0)
                                    .strong(),
                            );
                            ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                                let flags = format!(
                                    "{} · {} · {}",
                                    if pet_topmost { "置顶" } else { "普通层" },
                                    if pet_ct { "穿透" } else { "可拖拽" },
                                    if live_preview.has_layers() { "2.5D 角色" } else { "占位化身" }
                                );
                                ui.monospace(RichText::new(flags).size(10.5).color(theme::text_muted()));
                            });
                        });
                        ui.add_space(6.0);
                        let stage_h = (ui.available_height() - 12.0).clamp(240.0, 420.0);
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

                        if response.dragged()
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
                        } else if response.clicked()
                            && let Some(p) = self.instances.get_mut(self.selected)
                        {
                            p.state = "stroke".into();
                            self.status = format!("抚摸了 {} → stroke（触发开心微表情）", p.display_name);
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
                            live_preview.set_expression(expr);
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

                            let char_h = (rect.height() - 56.0).max(160.0);
                            let char_w = (char_h * 0.78).min(rect.width() * 0.72);
                            let cx = rect.left() + rect.width() * self.pet_pos.x;
                            let cy = (rect.top() + rect.height() * self.pet_pos.y - char_h * 0.18)
                                .clamp(rect.top() + 36.0 + char_h * 0.45, perch_y - char_h * 0.35);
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
                            let cx = rect.left() + rect.width() * self.pet_pos.x;
                            let cy = rect.top() + rect.height() * self.pet_pos.y;
                            let accent = if pet_active { theme::accent_cyan() } else { theme::accent_lavender() };
                            painter.circle_filled(egui::pos2(cx, cy), 34.0, theme::accent_lavender_bg());
                            painter.circle_stroke(egui::pos2(cx, cy), 34.0, Stroke::new(2.0_f32, accent));
                            painter.circle_filled(egui::pos2(cx - 11.0, cy - 6.0), 3.5, theme::text_primary());
                            painter.circle_filled(egui::pos2(cx + 11.0, cy - 6.0), 3.5, theme::text_primary());
                            let mouth_h = 2.0 + self.lip_sync.mouth_open * 12.0;
                            let mouth_rect = egui::Rect::from_center_size(
                                egui::pos2(cx, cy + 12.0),
                                egui::vec2(14.0, mouth_h),
                            );
                            painter.rect_filled(mouth_rect, CornerRadius::same(4), theme::accent_coral());
                            painter.text(
                                egui::pos2(cx, cy + 48.0),
                                egui::Align2::CENTER_CENTER,
                                format!("[{pet_state}]  MouthOpen {:.0}% · 导入立绘/PSD后自动切换为2.5D真角色", self.lip_sync.mouth_open * 100.0),
                                egui::FontId::monospace(10.5),
                                theme::text_secondary(),
                            );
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
                                (galley.size().x + pad.x).clamp(92.0, rect.width() - 24.0),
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
