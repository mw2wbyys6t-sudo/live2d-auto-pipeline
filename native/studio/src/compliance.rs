use std::time::{SystemTime, UNIX_EPOCH};

use eframe::egui::{self, Margin, RichText, Stroke};

use crate::{i18n::Lang, theme};

/// Explicit privacy & red-line gates. None of these default to true silently.
#[derive(Clone, Debug, Default, serde::Deserialize, serde::Serialize)]
#[serde(default)]
pub struct ConsentState {
    pub camera_local_consent: bool,
    pub mic_local_consent: bool,
    pub allow_experimental_moc3: bool,
    pub allow_network_tts: bool,
    pub voice_cloning_ownership_consent: bool,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum LogLevel {
    Info,
    Warn,
    Error,
}

#[derive(Clone, Debug)]
pub struct LogEntry {
    pub secs_since_midnight: u64,
    pub level: LogLevel,
    pub category: &'static str,
    pub message: String,
}

#[derive(Default)]
pub struct EventLog {
    entries: Vec<LogEntry>,
}

impl EventLog {
    const MAX_ENTRIES: usize = 200;

    pub fn push(&mut self, level: LogLevel, category: &'static str, message: impl Into<String>) {
        // Never silently record empty noise; cap ring buffer length.
        let message = sanitize_log_line(message.into());
        if message.is_empty() {
            return;
        }
        let secs = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .map_or(0, |d| d.as_secs() % 86_400);
        if self.entries.len() >= Self::MAX_ENTRIES {
            self.entries.remove(0);
        }
        self.entries.push(LogEntry {
            secs_since_midnight: secs,
            level,
            category,
            message,
        });
    }

    pub fn entries(&self) -> &[LogEntry] {
        &self.entries
    }

    pub fn clear(&mut self) {
        self.entries.clear();
    }
}

/// Strip control characters / newlines and truncate so logs remain single-line and free of raw dumps.
pub fn sanitize_log_line(raw: String) -> String {
    let cleaned: String = raw
        .chars()
        .map(|ch| if ch == '\n' || ch == '\r' || ch == '\t' { ' ' } else { ch })
        .filter(|ch| !ch.is_control())
        .collect();
    let trimmed = cleaned.trim();
    if trimmed.chars().count() > 240 {
        let mut s: String = trimmed.chars().take(237).collect();
        s.push_str("...");
        s
    } else {
        trimmed.to_owned()
    }
}

#[allow(dead_code)]
pub fn draw_compliance_modal(
    ctx: &egui::Context,
    open: &mut bool,
    lang: Lang,
    consent: &mut ConsentState,
    changed: &mut bool,
) {
    if !*open {
        return;
    }
    theme::draw_modal_scrim(ctx);
    let mut visible = *open;
    egui::Window::new(lang.pick("许可、隐私与红线设置", "Licenses, Privacy & Red Lines"))
        .open(&mut visible)
        .collapsible(false)
        .frame(theme::modal_window_frame())
        .anchor(egui::Align2::CENTER_CENTER, [0.0, 0.0])
        .default_width(600.0)
        .default_height(500.0)
        .vscroll(true)
        .show(ctx, |ui| {
            draw_compliance_content(ui, lang, consent, changed);
        });
    *open = visible;
}

pub fn draw_compliance_content(
    ui: &mut egui::Ui,
    lang: Lang,
    consent: &mut ConsentState,
    changed: &mut bool,
) {
            theme::card_frame().show(ui, |ui| {
                ui.label(
                    RichText::new(lang.pick("软件许可与组件边界", "Licensing & Component Boundaries"))
                        .size(13.5)
                        .strong(),
                );
                ui.add_space(4.0);
                for (name, badge_text, fg, bg, desc) in [
                    (
                        "Pygmalion Studio (native/studio)",
                        "AGPL-3.0-only",
                        theme::accent_lavender(),
                        theme::accent_lavender_bg(),
                        lang.pick(
                            "本仓库当前主许可为 AGPL-3.0-only；对外提供网络服务须履行 §13 源码义务。",
                            "Primary repo license is AGPL-3.0-only; networked service triggers §13 obligations.",
                        ),
                    ),
                    (
                        "Live2D Cubism Core (live2d-py)",
                        lang.pick("随安装包提供 · 专有", "Bundled · Proprietary"),
                        theme::status_warn(),
                        theme::status_warn_bg(),
                        lang.pick(
                            "Windows 安装包的 Python 运行时通过 live2d-py 提供 Cubism Core，用于加载已有模型。组件及许可说明见安装目录的 NOTICE。制作新模型时，可导出 PSD 和 rig_manifest.json，再在 Cubism Editor 中完成绑定和编译。",
                            "The Windows installer includes Cubism Core via live2d-py for loading existing models. See NOTICE in the installation folder for component and license details. To author a new model, export the PSD and rig_manifest.json, then finish rigging and compilation in Cubism Editor.",
                        ),
                    ),
                    (
                        "Experimental .moc3 Recompile",
                        lang.pick("默认隔离", "Isolated"),
                        theme::status_err(),
                        theme::status_err_bg(),
                        lang.pick(
                            "默认隐藏/拦截一键 .moc3 重编译。仅在明确勾选下方开关后启用；严禁将其标称为官方一键导出或分发逆向产物。",
                            "Experimental .moc3 recompile is gated off by default. Never treat it as official one-click export.",
                        ),
                    ),
                    (
                        "Local Neural TTS & Voice Cloning (Kokoro-82M / OpenVoice V2 / sherpa-onnx)",
                        lang.pick("可选 · 需另装", "Optional · Separate install"),
                        theme::status_warn(),
                        theme::status_warn_bg(),
                        lang.pick(
                            "使用本地神经语音或声音克隆前，需要另外安装相应运行依赖和模型。默认安装包未提供 Kokoro 或 OpenVoice 权重。参考音频与声纹保存在本机。",
                            "Offline neural speech and voice cloning require additional dependencies and models. The default installer omits Kokoro and OpenVoice weights. Reference audio and voice embeddings stay local.",
                        ),
                    ),
                    (
                        "Edge-TTS / Network Providers",
                        "LGPL-3.0 · Online",
                        theme::status_warn(),
                        theme::status_warn_bg(),
                        lang.pick(
                            "默认优先本地离线神经语音；Edge-TTS 依赖公网且为 LGPL-3.0，须显式授权。",
                            "Local offline neural TTS is preferred; Edge-TTS requires internet and is LGPL-3.0 (opt-in).",
                        ),
                    ),
                    (
                        "Pure Native Runtime (Zero Local Web / Zero WebView)",
                        "Compliant · Native",
                        theme::status_ok(),
                        theme::status_ok_bg(),
                        lang.pick(
                            "本工作台已彻底移除 Web 前端与旧 Tauri WebView 壳：所有交互界面由 Rust/egui 原生渲染，Go 后端仅作 127.0.0.1 令牌鉴权本地计算侧车，正式使用不提供本地 Web 页面、不自动打开浏览器。",
                            "Web frontend and legacy Tauri WebView are completely removed: UI is 100% Rust/egui native, and Go runs strictly as an authenticated 127.0.0.1 headless compute sidecar.",
                        ),
                    ),
                    (
                        "ONNX Runtime / eframe / wgpu / ureq / gin / psd",
                        "MIT / Apache-2.0",
                        theme::status_ok(),
                        theme::status_ok_bg(),
                        lang.pick(
                            "仅本地动态加载用户提供的 ORT 共享库，不在源码库内打包权重或第三方商业素材。",
                            "Loads user-provided ONNX Runtime dynamically; no weights or proprietary assets bundled.",
                        ),
                    ),
                ] {
                    ui.horizontal_wrapped(|ui| {
                        ui.label(RichText::new(name).strong().size(12.0));
                        theme::badge(ui, badge_text, fg, bg);
                    });
                    ui.label(RichText::new(desc).size(11.5).color(theme::text_muted()));
                    ui.add_space(6.0);
                }
            });

            ui.add_space(8.0);
            theme::card_frame().show(ui, |ui| {
                ui.label(
                    RichText::new(lang.pick("本地隐私与显式授权开关", "Local Privacy & Explicit Opt-Ins"))
                        .size(13.5)
                        .strong(),
                );
                ui.add_space(4.0);
                ui.label(
                    RichText::new(lang.pick(
                        "承诺：摄像头画面、视频帧、语音输入默认仅在本机 127.0.0.1 / 内存处理，不上传云端，不写入日志。",
                        "Camera, video frames, and microphone audio are processed locally only; never uploaded or logged.",
                    ))
                    .size(11.5)
                    .color(theme::status_ok()),
                );
                ui.add_space(6.0);

                if ui
                    .checkbox(
                        &mut consent.camera_local_consent,
                        lang.pick(
                            "我同意仅在本地开启摄像头/视频面捕追踪（不上传画面）",
                            "I consent to local-only camera/video face tracking (no upload)",
                        ),
                    )
                    .changed()
                {
                    *changed = true;
                }
                if ui
                    .checkbox(
                        &mut consent.mic_local_consent,
                        lang.pick(
                            "我同意仅在本地开启麦克风音量与口型分析（不录音上传）",
                            "I consent to local-only microphone level & lip-sync analysis",
                        ),
                    )
                    .changed()
                {
                    *changed = true;
                }
                if ui
                    .checkbox(
                        &mut consent.voice_cloning_ownership_consent,
                        lang.pick(
                            "我确认声音克隆所用参考音频为本人声音或已获合法授权（仅本机提取声纹，不上传）",
                            "I confirm lawful ownership/authorization for voice-cloning reference audio (local only)",
                        ),
                    )
                    .changed()
                {
                    *changed = true;
                }
                if ui
                    .checkbox(
                        &mut consent.allow_experimental_moc3,
                        lang.pick(
                            "允许显示实验性 .moc3 重编译按钮（已知非官方导出，仅本地调试）",
                            "Enable experimental .moc3 recompile action (local debug only)",
                        ),
                    )
                    .changed()
                {
                    *changed = true;
                }
                if ui
                    .checkbox(
                        &mut consent.allow_network_tts,
                        lang.pick(
                            "允许调用联网 Edge-TTS（LGPL-3.0，将发送文本至外部语音服务）",
                            "Allow online Edge-TTS provider (LGPL-3.0, sends text externally)",
                        ),
                    )
                    .changed()
                {
                    *changed = true;
                }
            });
}

pub fn draw_log_drawer(ctx: &egui::Context, log: &mut EventLog, lang: Lang, open: &mut bool) {
    if !*open {
        return;
    }
    let frame = egui::Frame::new()
        .fill(theme::bg_surface())
        .stroke(Stroke::new(1.0_f32, theme::border_subtle()))
        .inner_margin(Margin::symmetric(12, 6));
    egui::TopBottomPanel::bottom("log-drawer")
        .resizable(true)
        .default_height(140.0)
        .height_range(84.0..=320.0)
        .frame(frame)
        .show(ctx, |ui| {
            ui.horizontal(|ui| {
                ui.label(
                    RichText::new(lang.pick("运行日志（无画面/无 PII）", "Event Log (No Frames / No PII)"))
                        .size(12.0)
                        .strong(),
                );
                theme::badge(
                    ui,
                    &format!("{}", log.entries().len()),
                    theme::accent_lavender(),
                    theme::accent_lavender_bg(),
                );
                ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                    if ui.small_button(lang.pick("收起", "Close")).clicked() {
                        *open = false;
                    }
                    if ui.small_button(lang.pick("清空", "Clear")).clicked() {
                        log.clear();
                    }
                });
            });
            ui.separator();
            egui::ScrollArea::vertical()
                .id_salt("studio-event-log")
                .stick_to_bottom(true)
                .show(ui, |ui| {
                    if log.entries().is_empty() {
                        ui.label(
                            RichText::new(lang.pick("暂无日志事件。", "No log events yet."))
                                .size(11.5)
                                .color(theme::text_muted()),
                        );
                        return;
                    }
                    for entry in log.entries() {
                        let h = entry.secs_since_midnight / 3600;
                        let m = (entry.secs_since_midnight % 3600) / 60;
                        let s = entry.secs_since_midnight % 60;
                        let (lvl_txt, lvl_col) = match entry.level {
                            LogLevel::Info => ("INFO", theme::status_ok()),
                            LogLevel::Warn => ("WARN", theme::status_warn()),
                            LogLevel::Error => ("ERR ", theme::status_err()),
                        };
                        ui.horizontal(|ui| {
                            ui.monospace(
                                RichText::new(format!("{h:02}:{m:02}:{s:02}"))
                                    .size(11.0)
                                    .color(theme::text_muted()),
                            );
                            ui.monospace(RichText::new(lvl_txt).size(11.0).color(lvl_col));
                            ui.monospace(
                                RichText::new(format!("[{}]", entry.category))
                                    .size(11.0)
                                    .color(theme::accent_lavender()),
                            );
                            ui.label(RichText::new(&entry.message).size(11.5));
                        });
                    }
                });
        });
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn consent_defaults_fail_closed() {
        let c = ConsentState::default();
        assert!(!c.camera_local_consent);
        assert!(!c.mic_local_consent);
        assert!(!c.allow_experimental_moc3);
        assert!(!c.allow_network_tts);
        assert!(!c.voice_cloning_ownership_consent);
        // Legacy settings JSON without the new voice cloning field must still fail closed.
        let legacy: ConsentState = serde_json::from_str(
            r#"{"camera_local_consent":true,"mic_local_consent":false,"allow_experimental_moc3":false,"allow_network_tts":false}"#,
        )
        .unwrap();
        assert!(legacy.camera_local_consent);
        assert!(!legacy.voice_cloning_ownership_consent);
    }

    #[test]
    fn log_sanitizes_control_chars_and_truncates() {
        let raw = format!("line1\nline2\t{}", "x".repeat(300));
        let clean = sanitize_log_line(raw);
        assert!(!clean.contains('\n'));
        assert!(!clean.contains('\t'));
        assert!(clean.ends_with("..."));
        assert_eq!(clean.chars().count(), 240);
    }
}
