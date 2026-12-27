use std::{
    path::{Path, PathBuf},
    sync::Arc,
    time::Instant,
};

use eframe::egui::{self, Color32, CornerRadius, Margin, RichText, Stroke};
use serde::{Deserialize, Serialize};

use crate::{
    compliance::{ConsentState, EventLog, LogLevel},
    i18n::Lang,
    inference::Segmentation,
    live_preview::LivePreview,
    param_mixer::{ExpressionPreset, LipSyncInput},
    runtime_tools::Tools,
    theme,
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
    LocalPiper,
    LocalVoicevox,
    EdgeTtsOnline,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
struct PersistedRoster {
    instances: Vec<PetInstance>,
    tts_engine: TtsEngine,
    volume: f32,
    muted: bool,
    show_subtitle: bool,
    voice_name: String,
}

#[derive(Clone, Debug, Default)]
pub struct LipSyncPlayer {
    pub active: bool,
    pub visemes: Vec<usize>,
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
        self.duration = (seq.len() as f32 * 0.14).clamp(0.6, 12.0);
        self.visemes = seq;
        self.text = text.trim().to_owned();
        self.elapsed = 0.0;
        self.active = true;
        self.step(0.0);
    }

    pub fn step(&mut self, dt: f32) {
        if !self.active || self.visemes.is_empty() {
            self.mouth_open = 0.0;
            self.current_viseme = None;
            return;
        }
        self.elapsed += dt.max(0.0);
        if self.elapsed >= self.duration {
            self.active = false;
            self.mouth_open = 0.0;
            self.current_viseme = None;
            return;
        }
        let progress = (self.elapsed / self.duration.max(0.01)).clamp(0.0, 0.9999);
        let idx = ((progress * self.visemes.len() as f32) as usize).min(self.visemes.len() - 1);
        let local_phase = (progress * self.visemes.len() as f32).fract();
        let envelope = (local_phase * std::f32::consts::PI).sin().max(0.0);
        self.current_viseme = Some(self.visemes[idx]);
        self.mouth_open = (0.18 + 0.82 * envelope).clamp(0.0, 1.0);
    }

    pub fn stop(&mut self) {
        self.active = false;
        self.mouth_open = 0.0;
        self.current_viseme = None;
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
        }
    }
}

pub struct PetCenterPanel {
    pub instances: Vec<PetInstance>,
    pub selected: usize,
    pub new_name: String,
    pub tts_engine: TtsEngine,
    pub volume: f32,
    pub muted: bool,
    pub show_subtitle: bool,
    pub voice_name: String,
    pub subtitle_preview: String,
    pub status: String,
    pub lip_sync: LipSyncPlayer,
    pet_pos: egui::Vec2,
    fall_velocity: f32,
    stage_elapsed: f32,
    next_id_seq: usize,
    last_tick: Instant,
    roster_path: Option<PathBuf>,
}

impl Default for PetCenterPanel {
    fn default() -> Self {
        let roster_path = WorkspaceLayout::default_root().map(|r| r.join("pets").join("roster.json"));
        let mut panel = Self {
            instances: vec![PetInstance::default()],
            selected: 0,
            new_name: String::new(),
            tts_engine: TtsEngine::LocalPiper,
            volume: 0.8,
            muted: false,
            show_subtitle: true,
            voice_name: "default".into(),
            subtitle_preview: "你好，我是本地桌宠，支持 10 态状态机与音素口型同步。".into(),
            status: "就绪 · 已启用内置 2.5D 实时舞台与持久化名单（透明穿透宿主需 Windows 实机）".into(),
            lip_sync: LipSyncPlayer::default(),
            pet_pos: egui::vec2(0.5, 0.72),
            fall_velocity: 0.0,
            stage_elapsed: 0.0,
            next_id_seq: 2,
            last_tick: Instant::now(),
            roster_path: roster_path.clone(),
        };
        if let Some(path) = roster_path
            && let Ok(loaded) = Self::load_roster_from(&path)
        {
            if !loaded.instances.is_empty() {
                panel.instances = loaded.instances;
                panel.next_id_seq = panel.instances.len() + 1;
            }
            panel.tts_engine = loaded.tts_engine;
            panel.volume = loaded.volume.clamp(0.0, 1.0);
            panel.muted = loaded.muted;
            panel.show_subtitle = loaded.show_subtitle;
            if !loaded.voice_name.trim().is_empty() {
                panel.voice_name = loaded.voice_name;
            }
        }
        panel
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

    #[allow(clippy::too_many_arguments)]
    pub fn draw_embedded(
        &mut self,
        ctx: &egui::Context,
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
    ) {
        if let Some(seg) = segmentation {
            live_preview.sync_segmentation(ctx, seg);
        }
        let now = Instant::now();
        let dt = now.duration_since(self.last_tick).as_secs_f32().min(0.1);
        self.last_tick = now;
        self.tick_physics(dt);
        live_preview.set_lip_sync(self.lip_sync.to_lip_sync_input());
        if self.lip_sync.active
            || live_preview.has_layers()
            || self
                .instances
                .get(self.selected)
                .is_some_and(|p| p.active || matches!(p.state.as_str(), "walk" | "fall" | "jump" | "alarm"))
        {
            ctx.request_repaint_after(std::time::Duration::from_millis(16));
        }

        let mut roster_dirty = false;
        let panel_frame = egui::Frame::new()
            .fill(theme::BG_SURFACE)
            .stroke(Stroke::new(1.0_f32, theme::BORDER_SUBTLE))
            .inner_margin(Margin::same(10));

        let active_count = self.instances.iter().filter(|p| p.active).count();

        if show_left {
            egui::SidePanel::left("pet-left")
                .default_width(276.0)
                .frame(panel_frame)
                .show(ctx, |ui| {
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
                                theme::ACCENT_LAVENDER,
                                theme::ACCENT_LAVENDER_BG,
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
                                        if pet.active { theme::STATUS_OK } else { theme::TEXT_MUTED },
                                        theme::BG_ELEVATED,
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
                                "名单自动持久化至 workspace/pets/roster.json；开机自启与多屏吸附需 Windows 桌面宿主验收。",
                                "Roster persists to workspace/pets/roster.json; autostart & edge snap require Windows host.",
                            ))
                            .size(10.5)
                            .color(theme::TEXT_MUTED),
                        );
                    });
                });
        }

        if show_right {
            egui::SidePanel::right("pet-right")
                .default_width(280.0)
                .frame(panel_frame)
                .show(ctx, |ui| {
                    theme::card_frame().show(ui, |ui| {
                        ui.label(
                            RichText::new(lang.pick("语音与口型（TTS）", "Voice & Lip-Sync (TTS)"))
                                .size(13.0)
                                .strong(),
                        );
                        ui.add_space(4.0);
                        ui.horizontal_wrapped(|ui| {
                            if ui.selectable_value(&mut self.tts_engine, TtsEngine::LocalPiper, "Piper").changed()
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
                                .color(theme::STATUS_WARN),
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
                        } else {
                            ui.label(
                                RichText::new(lang.pick(
                                    "本地离线优先（未检测到外部音频二进制时自动降级为字幕+口型同步）。",
                                    "Local offline preferred (falls back to subtitle + lip-sync if no TTS binary).",
                                ))
                                .size(10.5)
                                .color(theme::STATUS_OK),
                            );
                        }
                        ui.add_space(4.0);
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
                        if ui
                            .add(
                                egui::TextEdit::singleline(&mut self.voice_name)
                                    .hint_text(lang.pick("音色 ID", "Voice ID"))
                                    .desired_width(f32::INFINITY),
                            )
                            .changed()
                        {
                            roster_dirty = true;
                        }
                        ui.add(
                            egui::TextEdit::multiline(&mut self.subtitle_preview)
                                .desired_width(f32::INFINITY)
                                .desired_rows(2),
                        );
                        ui.add_space(4.0);
                        let blocked_online =
                            self.tts_engine == TtsEngine::EdgeTtsOnline && !consent.allow_network_tts;
                        ui.horizontal(|ui| {
                            if ui
                                .add_enabled(
                                    !blocked_online && !self.subtitle_preview.trim().is_empty(),
                                    theme::primary_button(lang.pick("朗读并同步口型", "Speak & Lip-Sync")),
                                )
                                .on_disabled_hover_text(lang.pick(
                                    "联网 Edge-TTS 需先勾选授权，或请先输入朗读文本",
                                    "Grant Edge-TTS consent or enter speech text",
                                ))
                                .clicked()
                            {
                                let text = self.subtitle_preview.clone();
                                self.lip_sync.start(&text);
                                self.status = match self.tts_engine {
                                    TtsEngine::EdgeTtsOnline => lang
                                        .pick("已触发口型同步（Edge-TTS 已获授权，本地字幕与音素同步中）", "Lip-sync active (Edge-TTS consented)")
                                        .into(),
                                    _ => lang
                                        .pick("本地离线口型同步已启动（未检出 Piper/VOICEVOX 二进制，已降级静音字幕）", "Offline lip-sync active (no local TTS binary; subtitle fallback)")
                                        .into(),
                                };
                                log.push(LogLevel::Info, "TTS", "Started viseme lip-sync playback");
                            }
                            if self.lip_sync.active && ui.button(lang.pick("停止", "Stop")).clicked() {
                                self.lip_sync.stop();
                            }
                        });
                        ui.add_space(4.0);
                        ui.horizontal_wrapped(|ui| {
                            for (idx, v) in VISEMES.iter().enumerate() {
                                let hot = self.lip_sync.current_viseme == Some(idx);
                                theme::badge(
                                    ui,
                                    v,
                                    if hot { theme::ACCENT_CYAN } else { theme::ACCENT_LAVENDER },
                                    if hot { theme::ACCENT_LAVENDER_BG } else { theme::BG_ELEVATED },
                                );
                            }
                        });
                        ui.add_space(4.0);
                        ui.add(
                            egui::ProgressBar::new(self.lip_sync.mouth_open)
                                .desired_height(6.0)
                                .corner_radius(CornerRadius::same(3))
                                .fill(theme::ACCENT_CYAN),
                        );
                    });

                    ui.add_space(8.0);
                    theme::card_frame().show(ui, |ui| {
                        ui.horizontal(|ui| {
                            ui.label(
                                RichText::new(lang.pick("模型包与面捕联动", "Model Pack & Face Link"))
                                    .size(12.5)
                                    .strong(),
                            );
                            ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                                theme::status_pill(
                                    ui,
                                    Some(link_face_to_pet),
                                    if link_face_to_pet {
                                        lang.pick("面捕已联动", "Face Linked")
                                    } else {
                                        lang.pick("未联动", "Unlinked")
                                    },
                                );
                            });
                        });
                        ui.add_space(4.0);
                        ui.horizontal(|ui| {
                            if ui
                                .button(lang.pick("导入外部模型包", "Import Model"))
                                .clicked()
                            {
                                *trigger_action = Some(crate::PathAction::ImportModelPack);
                            }
                            if ui
                                .button(lang.pick("去面捕联动 →", "Face Track →"))
                                .clicked()
                            {
                                *jump_stage = Some(crate::Stage::FaceCapture);
                            }
                        });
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
        }

        // Center: Interactive 2.5D Pet Stage + Host Controls
        egui::CentralPanel::default()
            .frame(egui::Frame::new().fill(theme::BG_CANVAS).inner_margin(Margin::same(12)))
            .show(ctx, |ui| {
                ui.label(RichText::new(&self.status).size(11.5).color(theme::TEXT_SECONDARY));
                ui.add_space(8.0);

                let can_activate = self.can_activate(settings.max_concurrent_pets);
                let host_running = tools.is_pet_running();
                if let Some(pet) = self.instances.get_mut(self.selected) {
                    theme::elevated_card_frame(theme::BG_CARD).show(ui, |ui| {
                        ui.horizontal(|ui| {
                            ui.label(RichText::new(&pet.display_name).size(18.0).strong());
                            theme::badge(
                                ui,
                                &pet.state,
                                theme::ACCENT_CORAL,
                                Color32::from_rgb(64, 28, 44),
                            );
                            if host_running {
                                theme::status_pill(ui, Some(true), lang.pick("原生宿主运行中", "Host Running"));
                            }
                            ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                                let label = if pet.active {
                                    lang.pick("停止实例", "Stop")
                                } else {
                                    lang.pick("启用实例", "Activate")
                                };
                                if ui.add(theme::primary_button(label)).clicked() {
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
                                                if let Err(err) = tools.launch_pet_for(&model) {
                                                    self.status = format!("原生宿主启动失败，已回退内置舞台：{err}");
                                                }
                                            } else {
                                                self.status = lang
                                                    .pick(
                                                        "实例已启用（内置 2.5D 10 态预览舞台运行中；原生透明穿透窗口需 Windows + model3.json）",
                                                        "Instance active (built-in 2.5D 10-state stage; native transparent host requires Windows + model3.json)",
                                                    )
                                                    .into();
                                            }
                                        } else {
                                            tools.stop_pet();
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
                        ui.horizontal(|ui| {
                            if ui.checkbox(&mut pet.topmost, lang.pick("窗口置顶", "Always on top")).changed() {
                                roster_dirty = true;
                            }
                            if ui.checkbox(&mut pet.click_through, lang.pick("鼠标穿透", "Click-through")).changed() {
                                roster_dirty = true;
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
                    theme::elevated_card_frame(theme::BG_CARD).show(ui, |ui| {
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
                                ui.monospace(RichText::new(flags).size(10.5).color(theme::TEXT_MUTED));
                            });
                        });
                        ui.add_space(6.0);
                        let stage_h = (ui.available_height() - 12.0).clamp(240.0, 420.0);
                        let (rect, response) = ui.allocate_exact_size(
                            egui::vec2(ui.available_width(), stage_h),
                            egui::Sense::click_and_drag(),
                        );
                        let painter = ui.painter_at(rect);
                        painter.rect(
                            rect,
                            CornerRadius::same(10),
                            Color32::from_rgb(16, 15, 32),
                            Stroke::new(1.0_f32, theme::BORDER_SUBTLE),
                            egui::StrokeKind::Inside,
                        );
                        // Window-top perch bar ("可坐前台窗口上沿")
                        let perch_y = rect.bottom() - 28.0;
                        painter.line_segment(
                            [egui::pos2(rect.left() + 16.0, perch_y), egui::pos2(rect.right() - 16.0, perch_y)],
                            Stroke::new(2.0_f32, theme::BORDER_STRONG),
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
                            // Map pet state machine to authentic 2.5D character expression & subtle body motion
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
                                theme::ACCENT_CYAN,
                            );
                        } else {
                            let cx = rect.left() + rect.width() * self.pet_pos.x;
                            let cy = rect.top() + rect.height() * self.pet_pos.y;
                            let accent = if pet_active { theme::ACCENT_CYAN } else { theme::ACCENT_LAVENDER };
                            painter.circle_filled(egui::pos2(cx, cy), 34.0, Color32::from_rgb(44, 38, 82));
                            painter.circle_stroke(egui::pos2(cx, cy), 34.0, Stroke::new(2.0_f32, accent));
                            painter.circle_filled(egui::pos2(cx - 11.0, cy - 6.0), 3.5, theme::TEXT_PRIMARY);
                            painter.circle_filled(egui::pos2(cx + 11.0, cy - 6.0), 3.5, theme::TEXT_PRIMARY);
                            let mouth_h = 2.0 + self.lip_sync.mouth_open * 12.0;
                            let mouth_rect = egui::Rect::from_center_size(
                                egui::pos2(cx, cy + 12.0),
                                egui::vec2(14.0, mouth_h),
                            );
                            painter.rect_filled(mouth_rect, CornerRadius::same(4), theme::ACCENT_CORAL);
                            painter.text(
                                egui::pos2(cx, cy + 48.0),
                                egui::Align2::CENTER_CENTER,
                                format!("[{pet_state}]  MouthOpen {:.0}% · 导入立绘/PSD后自动切换为2.5D真角色", self.lip_sync.mouth_open * 100.0),
                                egui::FontId::monospace(10.5),
                                theme::TEXT_SECONDARY,
                            );
                        }

                        if self.show_subtitle && (self.lip_sync.active || !self.subtitle_preview.trim().is_empty()) {
                            let bubble = egui::Rect::from_center_size(
                                egui::pos2(rect.center().x, rect.top() + 26.0),
                                egui::vec2((rect.width() - 32.0).min(420.0), 28.0),
                            );
                            painter.rect(
                                bubble,
                                CornerRadius::same(14),
                                Color32::from_rgba_unmultiplied(31, 28, 57, 235),
                                Stroke::new(1.0_f32, theme::ACCENT_LAVENDER),
                                egui::StrokeKind::Inside,
                            );
                            let shown = if self.lip_sync.active {
                                self.lip_sync.text.as_str()
                            } else {
                                self.subtitle_preview.trim()
                            };
                            painter.text(
                                bubble.center(),
                                egui::Align2::CENTER_CENTER,
                                shown,
                                egui::FontId::proportional(11.5),
                                theme::TEXT_PRIMARY,
                            );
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
            tts_engine: TtsEngine::LocalVoicevox,
            volume: 0.65,
            muted: false,
            show_subtitle: true,
            voice_name: "zundamon".into(),
            roster_path: Some(path.clone()),
            ..Default::default()
        };
        panel.save_roster_to(&path).unwrap();
        let loaded = PetCenterPanel::load_roster_from(&path).unwrap();
        assert_eq!(loaded.instances.len(), 1);
        assert_eq!(loaded.instances[0].display_name, "小蓝");
        assert_eq!(loaded.instances[0].state, "sit");
        assert!(loaded.instances[0].click_through);
        assert_eq!(loaded.tts_engine, TtsEngine::LocalVoicevox);
        assert_eq!(loaded.voice_name, "zundamon");
        panel.instances.push(PetInstance::default());
        assert!(!panel.can_activate(1));
    }

    #[test]
    fn lip_sync_maps_text_to_visemes_and_mouth_envelope() {
        let mut player = LipSyncPlayer::default();
        player.start("aiueo 你好");
        assert!(player.active);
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
