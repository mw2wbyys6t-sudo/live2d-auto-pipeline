use std::{io::Read, sync::mpsc, time::Duration};

use eframe::egui::{self, Margin, RichText};

use crate::{compatibility, desktop_probe::EnvProbe, runtime_tools::Tools, theme};

pub struct Diagnostics {
    selected_label: String,
    output: String,
    auto_probed: bool,
    pending: Option<(String, mpsc::Receiver<Result<String, String>>)>,
}

impl Default for Diagnostics {
    fn default() -> Self {
        Self {
            selected_label: "服务健康".into(),
            output: String::new(),
            auto_probed: false,
            pending: None,
        }
    }
}

impl Diagnostics {
    pub fn poll(&mut self) {
        let Some((label, rx)) = &self.pending else {
            return;
        };
        match rx.try_recv() {
            Ok(Ok(body)) => {
                self.selected_label = label.clone();
                self.output = body;
                self.pending = None;
            }
            Ok(Err(err)) => {
                self.selected_label = label.clone();
                let lower = err.to_ascii_lowercase();
                if lower.contains("connection refused") || lower.contains("10061") || lower.contains("os error 111") {
                    self.output = "本机核心计算引擎未启动（:8080 离线）。纯原生本地分层、2.5D 绑定、50 音色与克隆仍可离线使用；启动核心侧车后可查看实时探针 JSON。".into();
                } else {
                    self.output = format!("请求失败：{err}");
                }
                self.pending = None;
            }
            Err(mpsc::TryRecvError::Disconnected) => {
                self.output = "诊断请求提前结束".into();
                self.pending = None;
            }
            Err(mpsc::TryRecvError::Empty) => {}
        }
    }

    fn fetch(&mut self, ctx: &egui::Context, port: u16, label: &'static str, path: &'static str) {
        if self.pending.is_some() {
            return;
        }
        let (tx, rx) = mpsc::channel();
        self.pending = Some((label.into(), rx));
        let ctx = ctx.clone();
        std::thread::spawn(move || {
            let res = get_json(port, path).map_err(|e| e.to_string());
            let _ = tx.send(res);
            ctx.request_repaint();
        });
    }

    pub fn draw_diagnostics_inline(
        &mut self,
        ui: &mut egui::Ui,
        ctx: &egui::Context,
        port: u16,
        runtime_path: &std::path::Path,
        env_probe: &mut EnvProbe,
    ) {
        if !self.auto_probed && self.pending.is_none() {
            self.auto_probed = true;
            self.fetch(ctx, port, "服务健康", "/api/health");
        }
        theme::card_frame().show(ui, |ui| {
            ui.horizontal_wrapped(|ui| {
                let ort_ok = EnvProbe::runtime_found(runtime_path);
                theme::status_pill(
                    ui,
                    Some(ort_ok),
                    if ort_ok { "ONNX Runtime 已就绪" } else { "ONNX Runtime 未配置" },
                );
                let api_lbl = match env_probe.api_online {
                    Some(true) => format!("Go 兼容服务 :{port} 在线"),
                    Some(false) => format!("Go 兼容服务 :{port} 离线"),
                    None => format!("正在检测 :{port}…"),
                };
                theme::status_pill(ui, env_probe.api_online, &api_lbl);
                if ui.small_button("重新探测").clicked() {
                    env_probe.request_refresh(ctx, port);
                }
            });
            ui.add_space(6.0);
            let idle = self.pending.is_none();
            ui.horizontal_wrapped(|ui| {
                for (label, path) in [
                    ("服务健康", "/api/health"),
                    ("后端能力", "/api/info"),
                    ("GPU 显存", "/api/gpu"),
                    ("系统状态", "/api/status"),
                    ("运行诊断", "/api/diagnostics"),
                    ("缓存统计", "/api/cache/stats"),
                ] {
                    if ui.add_enabled(idle, egui::Button::new(label)).clicked() {
                        self.fetch(ctx, port, label, path);
                    }
                }
            });
        });
        ui.add_space(6.0);
        theme::card_frame().show(ui, |ui| {
            ui.horizontal(|ui| {
                ui.label(
                    RichText::new(format!("诊断响应 · {}", self.selected_label))
                        .size(12.5)
                        .strong(),
                );
                if self.pending.is_some() {
                    ui.spinner();
                }
                ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                    if ui.small_button("清空").clicked() {
                        self.output.clear();
                    }
                });
            });
            ui.add_space(4.0);
            ui.add(
                egui::TextEdit::multiline(&mut self.output)
                    .font(egui::TextStyle::Monospace)
                    .interactive(false)
                    .desired_width(f32::INFINITY)
                    .desired_rows(12),
            );
        });
    }

    #[allow(dead_code)]
    pub fn draw_embedded(
        &mut self,
        ctx: &egui::Context,
        port: u16,
        runtime_path: &std::path::Path,
        env_probe: &mut EnvProbe,
        tools: &mut Tools,
        compat: &mut compatibility::Workbench,
        consent: &crate::compliance::ConsentState,
    ) {
        if !self.auto_probed && self.pending.is_none() {
            self.auto_probed = true;
            self.fetch(ctx, port, "服务健康", "/api/health");
        }
        let panel_frame = theme::side_panel_frame();
        let (left_def, left_range) = theme::side_panel_bounds(ctx, 260.0, 200.0, 340.0, true);
        let (right_def, right_range) = theme::side_panel_bounds(ctx, 260.0, 200.0, 340.0, true);

        // Left: Live Service & Environment Probes
        egui::SidePanel::left("diag-left")
            .default_width(left_def)
            .width_range(left_range)
            .frame(panel_frame)
            .show(ctx, |ui| {
                theme::card_frame().show(ui, |ui| {
                    ui.label(RichText::new("本地环境状态").size(13.5).strong());
                    ui.add_space(6.0);
                    let ort_ok = EnvProbe::runtime_found(runtime_path);
                    theme::status_pill(
                        ui,
                        Some(ort_ok),
                        if ort_ok {
                            "ONNX Runtime 已就绪"
                        } else {
                            "ONNX Runtime 未配置"
                        },
                    );
                    ui.add_space(3.0);
                    let api_lbl = match env_probe.api_online {
                        Some(true) => format!("Go 兼容服务 :{port} 在线"),
                        Some(false) => format!("Go 兼容服务 :{port} 离线"),
                        None => format!("正在检测 :{port}…"),
                    };
                    theme::status_pill(ui, env_probe.api_online, &api_lbl);
                    ui.add_space(6.0);
                    if ui
                        .add(
                            egui::Button::new("重新探测端口")
                                .min_size(egui::vec2(ui.available_width(), 26.0)),
                        )
                        .clicked()
                    {
                        env_probe.request_refresh(ctx, port);
                    }
                });
                ui.add_space(8.0);
                theme::card_frame().show(ui, |ui| {
                    ui.label(RichText::new("实时服务诊断").size(13.0).strong());
                    ui.add_space(4.0);
                    let idle = self.pending.is_none();
                    for (label, path) in [
                        ("服务健康", "/api/health"),
                        ("后端能力信息", "/api/info"),
                        ("GPU 与显存", "/api/gpu"),
                        ("系统状态", "/api/status"),
                        ("运行诊断", "/api/diagnostics"),
                        ("缓存统计", "/api/cache/stats"),
                    ] {
                        if ui
                            .add_enabled(
                                idle,
                                egui::Button::new(label)
                                    .min_size(egui::vec2(ui.available_width(), 28.0)),
                            )
                            .clicked()
                        {
                            self.fetch(ctx, port, label, path);
                        }
                    }
                });
            });

        // Right: Face Tracking & Compatibility API shortcuts
        egui::SidePanel::right("diag-right")
            .default_width(right_def)
            .width_range(right_range)
            .frame(panel_frame)
            .show(ctx, |ui| {
                theme::card_frame().show(ui, |ui| {
                    ui.label(RichText::new("面捕、对话与语音接口").size(13.0).strong());
                    ui.add_space(4.0);
                    ui.with_layout(egui::Layout::top_down_justified(egui::Align::Min), |ui| {
                        compat.operations(ui, "面捕与语音", |_| true);
                    });
                });
                ui.add_space(8.0);
                theme::card_frame().show(ui, |ui| {
                    ui.label(RichText::new("设置与可选组件").size(13.0).strong());
                    ui.add_space(4.0);
                    ui.with_layout(egui::Layout::top_down_justified(egui::Align::Min), |ui| {
                        compat.operations(ui, "设置与诊断", |path| {
                            matches!(
                                path,
                                "/settings" | "/capabilities" | "/models/optional" | "/cache/clear"
                            )
                        });
                    });
                });
            });

        // Center: Voice/Audio Debug + Formatted Diagnostic JSON Output
        egui::CentralPanel::default()
            .frame(egui::Frame::new().fill(theme::bg_canvas()).inner_margin(Margin::same(12)))
            .show(ctx, |ui| {
                egui::ScrollArea::vertical().show(ui, |ui| {
                    theme::card_frame().show(ui, |ui| {
                        ui.label(RichText::new("语音与麦克风驱动").size(14.0).strong());
                        ui.add_space(6.0);
                        tools.voice_controls(ui, consent);
                    });
                    ui.add_space(10.0);
                    theme::card_frame().show(ui, |ui| {
                        ui.horizontal(|ui| {
                            ui.label(
                                RichText::new(format!("诊断响应 · {}", self.selected_label))
                                    .size(13.5)
                                    .strong(),
                            );
                            if self.pending.is_some() {
                                ui.spinner();
                            }
                            ui.with_layout(
                                egui::Layout::right_to_left(egui::Align::Center),
                                |ui| {
                                    if ui.small_button("清空").clicked() {
                                        self.output.clear();
                                    }
                                },
                            );
                        });
                        ui.add_space(4.0);
                        ui.add(
                            egui::TextEdit::multiline(&mut self.output)
                                .font(egui::TextStyle::Monospace)
                                .interactive(false)
                                .desired_width(f32::INFINITY)
                                .desired_rows(14),
                        );
                    });
                });
            });
    }
}

fn get_json(port: u16, path: &str) -> Result<String, Box<dyn std::error::Error>> {
    let agent: ureq::Agent = crate::api::agent(Duration::from_secs(10));
    let mut resp = agent.get(format!("http://127.0.0.1:{port}{path}")).call()?;
    let status = resp.status();
    let mut bytes = Vec::new();
    resp.body_mut()
        .as_reader()
        .take(256 * 1024)
        .read_to_end(&mut bytes)?;
    let pretty = serde_json::from_slice::<serde_json::Value>(&bytes)
        .and_then(|v| serde_json::to_string_pretty(&v))
        .unwrap_or_else(|_| String::from_utf8_lossy(&bytes).into_owned());
    Ok(format!("HTTP {status}\n{pretty}"))
}
