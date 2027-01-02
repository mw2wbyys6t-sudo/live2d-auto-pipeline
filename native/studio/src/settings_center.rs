use std::{sync::mpsc, time::Duration};

use eframe::egui::{self, RichText};
use serde_json::Value;

use crate::{api, i18n::Lang, theme};

#[derive(Clone, Debug, Default)]
pub struct OptionalModelEntry {
    pub id: String,
    pub label: String,
    pub license: String,
    pub installed: bool,
    pub status: String,
    pub progress: f32,
}

#[derive(Clone, Debug, Default)]
pub struct CapabilityEntry {
    pub group: String,
    pub label: String,
    pub installed: bool,
    pub job_status: String,
    pub tail: String,
}

#[derive(Clone, Debug, Default)]
pub struct DiagCheckRow {
    pub name: String,
    pub ok: bool,
    pub detail: String,
}

enum CenterReply {
    SettingsLoaded(Result<Value, String>),
    SettingsSaved(Result<String, String>),
    TestResult(Result<String, String>),
    MossTestResult(Result<String, String>),
    ResourcesLoaded(Result<(Vec<OptionalModelEntry>, Vec<CapabilityEntry>, String), String>),
    DiagLoaded(Result<(Vec<DiagCheckRow>, String, String, String), String>),
    ActionDone(Result<String, String>),
}

pub struct SettingsCenter {
    // Upstream image-gen settings
    pub ark_key: String,
    pub sensenova_key: String,
    pub openai_key: String,
    pub moss_key: String,
    pub moss_key_saved: bool,
    pub show_keys: bool,
    pub ark_model: String,
    pub openai_base_url: String,
    pub openai_model: String,
    pub moss_base_url: String,
    pub moss_model: String,
    pub moss_confirm_paid: bool,
    pub comfyui_url: String,
    pub sd_webui_url: String,
    pub candidates: u32,
    pub normalize_output: bool,
    pub settings_status: String,
    pub test_output: String,
    pub moss_test_output: String,
    // Models / capabilities / cache
    pub optional_models: Vec<OptionalModelEntry>,
    pub capabilities: Vec<CapabilityEntry>,
    pub license_accepted: bool,
    pub cache_summary: String,
    pub resources_status: String,
    // Structured diagnostics
    pub diag_checks: Vec<DiagCheckRow>,
    pub log_dir: String,
    pub output_dir: String,
    pub diag_raw_json: String,
    pub diag_status: String,
    // Feedback draft (Help Center)
    pub feedback_subject: String,
    pub feedback_body: String,
    pub feedback_status: String,
    loaded_settings: bool,
    loaded_resources: bool,
    loaded_diag: bool,
    loaded_engines: Option<Value>,
    loaded_providers: Option<Value>,
    loaded_generation: Option<Value>,
    pending: Option<mpsc::Receiver<CenterReply>>,
}

impl Default for SettingsCenter {
    fn default() -> Self {
        Self {
            ark_key: String::new(),
            sensenova_key: String::new(),
            openai_key: String::new(),
            moss_key: String::new(),
            moss_key_saved: false,
            show_keys: false,
            ark_model: "doubao-seedream-4-0".into(),
            openai_base_url: String::new(),
            openai_model: "gpt-image-1".into(),
            moss_base_url: String::new(),
            moss_model: String::new(),
            moss_confirm_paid: false,
            comfyui_url: "http://127.0.0.1:8188".into(),
            sd_webui_url: "http://127.0.0.1:7860".into(),
            candidates: 1,
            normalize_output: true,
            settings_status: String::new(),
            test_output: String::new(),
            moss_test_output: String::new(),
            optional_models: Vec::new(),
            capabilities: Vec::new(),
            license_accepted: false,
            cache_summary: String::new(),
            resources_status: String::new(),
            diag_checks: Vec::new(),
            log_dir: String::new(),
            output_dir: String::new(),
            diag_raw_json: String::new(),
            diag_status: String::new(),
            feedback_subject: format!("[Pygmalion Studio v{}] 问题反馈", env!("CARGO_PKG_VERSION")),
            feedback_body: "操作系统：\n复现步骤：\n期望行为：\n实际表现：".into(),
            feedback_status: String::new(),
            loaded_settings: false,
            loaded_resources: false,
            loaded_diag: false,
            loaded_engines: None,
            loaded_providers: None,
            loaded_generation: None,
            pending: None,
        }
    }
}

impl SettingsCenter {
    pub fn poll(&mut self, ctx: &egui::Context, port: u16) {
        let Some(rx) = &self.pending else {
            return;
        };
        match rx.try_recv() {
            Ok(reply) => {
                self.pending = None;
                match reply {
                    CenterReply::SettingsLoaded(Ok(val)) => {
                        self.apply_settings_value(&val);
                        self.settings_status = "已从本机保险库与设置文件读取配置".into();
                    }
                    CenterReply::SettingsLoaded(Err(e)) => {
                        self.settings_status = friendly_offline(&e);
                    }
                    CenterReply::SettingsSaved(Ok(msg)) => {
                        self.settings_status = msg;
                        self.ark_key.clear();
                        self.sensenova_key.clear();
                        self.openai_key.clear();
                        self.moss_key.clear();
                        self.refresh_settings(ctx, port);
                    }
                    CenterReply::SettingsSaved(Err(e)) => {
                        self.settings_status = format!("保存失败：{}", friendly_offline(&e));
                    }
                    CenterReply::TestResult(Ok(msg)) => self.test_output = msg,
                    CenterReply::TestResult(Err(e)) => {
                        self.test_output = format!("测试失败：{}", friendly_offline(&e));
                    }
                    CenterReply::MossTestResult(Ok(msg)) => self.moss_test_output = msg,
                    CenterReply::MossTestResult(Err(e)) => {
                        self.moss_test_output = format!("测试未完成：{}", friendly_offline(&e));
                    }
                    CenterReply::ResourcesLoaded(Ok((models, caps, cache))) => {
                        self.optional_models = models;
                        self.capabilities = caps;
                        self.cache_summary = cache;
                        self.resources_status = format!(
                            "已探测 {} 项可选模型 · {} 项可选运行时能力",
                            self.optional_models.len(),
                            self.capabilities.len()
                        );
                    }
                    CenterReply::ResourcesLoaded(Err(e)) => {
                        self.resources_status = friendly_offline(&e);
                    }
                    CenterReply::DiagLoaded(Ok((rows, log_dir, out_dir, raw))) => {
                        self.diag_checks = rows;
                        self.log_dir = log_dir;
                        self.output_dir = out_dir;
                        self.diag_raw_json = raw;
                        let passed = self.diag_checks.iter().filter(|r| r.ok).count();
                        self.diag_status = format!("体检完成：{passed}/{} 项通过", self.diag_checks.len());
                    }
                    CenterReply::DiagLoaded(Err(e)) => {
                        self.diag_status = friendly_offline(&e);
                    }
                    CenterReply::ActionDone(Ok(msg)) => {
                        self.resources_status = msg;
                        self.refresh_resources(ctx, port);
                    }
                    CenterReply::ActionDone(Err(e)) => {
                        self.resources_status = format!("执行失败：{}", friendly_offline(&e));
                    }
                }
            }
            Err(mpsc::TryRecvError::Disconnected) => self.pending = None,
            Err(mpsc::TryRecvError::Empty) => {}
        }
    }

    pub fn draw_engine_settings(&mut self, ui: &mut egui::Ui, ctx: &egui::Context, port: u16) {
        if !self.loaded_settings && self.pending.is_none() {
            self.loaded_settings = true;
            self.refresh_settings(ctx, port);
        }
        let idle = self.pending.is_none();
        theme::card_frame().show(ui, |ui| {
            ui.horizontal(|ui| {
                ui.label(RichText::new("生图引擎与密钥保险库（本地加密落盘）").size(13.0).strong());
                ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                    if ui.add_enabled(idle, egui::Button::new("重新读取").small()).clicked() {
                        self.refresh_settings(ctx, port);
                    }
                    ui.checkbox(&mut self.show_keys, "明文显示密钥");
                });
            });
            if !self.settings_status.is_empty() {
                ui.label(RichText::new(&self.settings_status).size(11.0).color(theme::text_secondary()));
            }
            ui.add_space(4.0);
            egui::Grid::new("engine-settings-grid")
                .num_columns(2)
                .spacing([8.0, 5.0])
                .show(ui, |ui| {
                    ui.label("Ark / Seedream API Key");
                    ui.add(
                        egui::TextEdit::singleline(&mut self.ark_key)
                            .password(!self.show_keys)
                            .hint_text("留空表示保持保险库现有密钥")
                            .desired_width(320.0),
                    );
                    ui.end_row();
                    ui.label("Ark / Seedream 模型名");
                    ui.add(egui::TextEdit::singleline(&mut self.ark_model).desired_width(320.0));
                    ui.end_row();
                    ui.label("SenseNova API Key");
                    ui.add(
                        egui::TextEdit::singleline(&mut self.sensenova_key)
                            .password(!self.show_keys)
                            .hint_text("留空保持不变")
                            .desired_width(320.0),
                    );
                    ui.end_row();
                    ui.label("OpenAI 兼容 Key");
                    ui.add(
                        egui::TextEdit::singleline(&mut self.openai_key)
                            .password(!self.show_keys)
                            .hint_text("留空保持不变")
                            .desired_width(320.0),
                    );
                    ui.end_row();
                    ui.label("OpenAI 兼容 Base URL");
                    ui.add(egui::TextEdit::singleline(&mut self.openai_base_url).desired_width(320.0));
                    ui.end_row();
                    ui.label("OpenAI 兼容模型");
                    ui.add(egui::TextEdit::singleline(&mut self.openai_model).desired_width(320.0));
                    ui.end_row();
                    ui.label("MOSS API Key（内置默认生图）");
                    ui.horizontal(|ui| {
                        ui.add(
                            egui::TextEdit::singleline(&mut self.moss_key)
                                .password(!self.show_keys)
                                .hint_text("已保存则留空保持不变；输入新 Key 后点保存")
                                .desired_width(250.0),
                        );
                        ui.label(
                            RichText::new(if self.moss_key_saved { "已配置" } else { "未配置" })
                                .size(11.0)
                                .color(if self.moss_key_saved { theme::status_ok() } else { theme::text_secondary() }),
                        );
                    });
                    ui.end_row();
                    ui.label("MOSS 接口地址（可选，留空用官方默认）");
                    ui.add(
                        egui::TextEdit::singleline(&mut self.moss_base_url)
                            .hint_text("https://api.moss.cn 或完整 .../v1/images/generations")
                            .desired_width(320.0),
                    );
                    ui.end_row();
                    ui.label("MOSS 模型（可选，默认 moss-image-sft-1.0）");
                    ui.add(
                        egui::TextEdit::singleline(&mut self.moss_model)
                            .hint_text("moss-image-sft-1.0")
                            .desired_width(320.0),
                    );
                    ui.end_row();
                    ui.label("本机 ComfyUI 地址");
                    ui.add(egui::TextEdit::singleline(&mut self.comfyui_url).desired_width(320.0));
                    ui.end_row();
                    ui.label("本机 SD WebUI 地址");
                    ui.add(egui::TextEdit::singleline(&mut self.sd_webui_url).desired_width(320.0));
                    ui.end_row();
                    ui.label("默认候选图数量");
                    ui.add(egui::Slider::new(&mut self.candidates, 1..=4));
                    ui.end_row();
                });
            ui.label(
                RichText::new(
                    "MOSS 接口地址填 https://api.moss.cn 或完整 .../v1/images/generations 均可（公网仅支持 HTTPS，本机回环可用 http://127.0.0.1:18080 这样的地址）；密钥只加密存入本机保险库，界面只显示已配置/未配置。",
                )
                .size(10.5)
                .color(theme::text_muted()),
            );
            ui.checkbox(&mut self.normalize_output, "自动规范化输出画布与透明边距");
            ui.add_space(6.0);
            ui.horizontal_wrapped(|ui| {
                if ui.add_enabled(idle, theme::primary_btn("保存全部设置", idle)).clicked() {
                    self.save_settings(ctx, port);
                }
                for (prov, label) in [
                    ("comfyui", "测试 ComfyUI"),
                    ("sd_webui", "测试 SD WebUI"),
                    ("openai", "测试 OpenAI 端点"),
                    ("ark", "测试 Seedream"),
                ] {
                    if ui.add_enabled(idle, egui::Button::new(label).small()).clicked() {
                        self.test_provider(ctx, port, prov);
                    }
                }
            });
            ui.add_space(6.0);
            ui.separator();
            ui.horizontal_wrapped(|ui| {
                if ui.add_enabled(idle, egui::Button::new("保存 MOSS 配置与 Key").small()).clicked() {
                    self.save_settings(ctx, port);
                }
                let moss_btn_label = if self.moss_confirm_paid { "测试 MOSS（付费出图）" } else { "测试 MOSS（免费检查）" };
                if ui.add_enabled(idle, egui::Button::new(moss_btn_label).small()).clicked() {
                    self.test_moss_provider(ctx, port, self.moss_confirm_paid);
                }
                ui.checkbox(&mut self.moss_confirm_paid, "付费真实生图测试（约消耗 4 积分）");
                ui.label(
                    RichText::new("勾选后会真实扣费；默认只做本地检查不扣积分")
                        .size(10.5)
                        .color(if self.moss_confirm_paid { theme::status_warn() } else { theme::text_secondary() }),
                );
            });
            if !self.moss_test_output.is_empty() {
                ui.add_space(4.0);
                ui.label(RichText::new(&self.moss_test_output).size(11.0).color(theme::accent_cyan()));
            }
            if !self.test_output.is_empty() {
                ui.add_space(4.0);
                ui.label(RichText::new(&self.test_output).size(11.0).color(theme::accent_cyan()));
            }
        });
    }

    pub fn draw_downloads_and_capabilities(
        &mut self,
        ui: &mut egui::Ui,
        ctx: &egui::Context,
        port: u16,
    ) {
        if !self.loaded_resources && self.pending.is_none() {
            self.loaded_resources = true;
            self.refresh_resources(ctx, port);
        }
        let idle = self.pending.is_none();
        theme::card_frame().show(ui, |ui| {
            ui.horizontal(|ui| {
                ui.label(RichText::new("可选模型、运行时组件与缓存管理").size(13.0).strong());
                ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                    if ui.add_enabled(idle, egui::Button::new("刷新状态").small()).clicked() {
                        self.refresh_resources(ctx, port);
                    }
                    if ui.add_enabled(idle, egui::Button::new("清理缓存").small()).clicked() {
                        self.post_action(ctx, port, "/api/cache/clear", serde_json::json!({}), "本机缓存已清理");
                    }
                });
            });
            if !self.resources_status.is_empty() {
                ui.label(RichText::new(&self.resources_status).size(11.0).color(theme::text_secondary()));
            }
            if !self.cache_summary.is_empty() {
                ui.label(RichText::new(&self.cache_summary).size(10.5).color(theme::text_muted()));
            }
        });
        ui.add_space(6.0);

        // Optional runtime capabilities
        theme::card_frame().show(ui, |ui| {
            ui.label(RichText::new("按需 Python 运行时能力（装入用户可写目录，不污染安装目录）").size(12.5).strong());
            ui.add_space(4.0);
            if self.capabilities.is_empty() {
                ui.label(RichText::new("暂无能力探测记录（启动本机核心后点击「刷新状态」）。").size(11.0).color(theme::text_muted()));
            }
            for cap in self.capabilities.clone() {
                ui.horizontal(|ui| {
                    theme::status_pill(
                        ui,
                        Some(cap.installed),
                        if cap.installed { "已安装" } else { "未安装" },
                    );
                    ui.label(RichText::new(format!("{} ({})", cap.label, cap.group)).size(11.5));
                    ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                        if !cap.installed
                            && ui.add_enabled(idle, egui::Button::new("安装组件").small()).clicked()
                        {
                            self.post_action(
                                ctx,
                                port,
                                "/api/capabilities/download",
                                serde_json::json!({ "group": cap.group }),
                                format!("已启动 {} 组件后台安装", cap.group),
                            );
                        }
                    });
                });
                if !cap.job_status.is_empty() {
                    ui.label(RichText::new(format!("  状态: {} {}", cap.job_status, cap.tail)).size(10.0).color(theme::text_muted()));
                }
            }
        });
        ui.add_space(6.0);

        // Optional heavy models
        theme::card_frame().show(ui, |ui| {
            ui.label(RichText::new("可选重型本地权重下载（须先勾选同意对应上游许可）").size(12.5).strong());
            ui.checkbox(&mut self.license_accepted, "我已阅读并同意所下载模型的上游开源/使用许可条款");
            ui.add_space(4.0);
            if self.optional_models.is_empty() {
                ui.label(RichText::new("暂无可选模型清单（或本机核心未启动）。").size(11.0).color(theme::text_muted()));
            }
            for m in self.optional_models.clone() {
                ui.horizontal(|ui| {
                    theme::status_pill(
                        ui,
                        Some(m.installed),
                        if m.installed { "就绪" } else { "未下载" },
                    );
                    ui.label(RichText::new(format!("{} [{}]", m.label, m.license)).size(11.5));
                    ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                        if m.status == "downloading" {
                            if ui.add_enabled(idle, egui::Button::new("取消下载").small()).clicked() {
                                self.post_action(
                                    ctx,
                                    port,
                                    "/api/models/optional/cancel",
                                    serde_json::json!({ "name": m.id }),
                                    format!("已取消 {} 下载", m.id),
                                );
                            }
                            ui.label(format!("{:.0}%", m.progress * 100.0));
                        } else if !m.installed
                            && ui
                                .add_enabled(idle && self.license_accepted, egui::Button::new("下载").small())
                                .clicked()
                        {
                            self.post_action(
                                ctx,
                                port,
                                "/api/models/optional/download",
                                serde_json::json!({ "name": m.id, "accepted_license": m.license }),
                                format!("已启动 {} 下载任务", m.id),
                            );
                        }
                    });
                });
            }
        });
    }

    pub fn draw_structured_diagnostics(
        &mut self,
        ui: &mut egui::Ui,
        ctx: &egui::Context,
        port: u16,
    ) {
        if !self.loaded_diag && self.pending.is_none() {
            self.loaded_diag = true;
            self.refresh_diagnostics(ctx, port);
        }
        let idle = self.pending.is_none();
        theme::card_frame().show(ui, |ui| {
            ui.horizontal(|ui| {
                ui.label(RichText::new("结构化环境体检与日志位置").size(13.0).strong());
                ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                    if ui
                        .add_enabled(!self.diag_raw_json.is_empty(), egui::Button::new("复制诊断报告").small())
                        .clicked()
                    {
                        ctx.copy_text(self.diag_raw_json.clone());
                        self.diag_status = "已复制完整诊断 JSON 到剪贴板".into();
                    }
                    if ui.add_enabled(idle, egui::Button::new("重新体检").small()).clicked() {
                        self.refresh_diagnostics(ctx, port);
                    }
                });
            });
            if !self.diag_status.is_empty() {
                ui.label(RichText::new(&self.diag_status).size(11.0).color(theme::text_secondary()));
            }
            if !self.log_dir.is_empty() || !self.output_dir.is_empty() {
                ui.monospace(RichText::new(format!("日志目录: {}", self.log_dir)).size(10.5));
                ui.monospace(RichText::new(format!("输出目录: {}", self.output_dir)).size(10.5));
            }
            ui.add_space(4.0);
            for row in &self.diag_checks {
                ui.horizontal(|ui| {
                    let (tag, fg, bg) = if row.ok {
                        ("PASS", theme::status_ok(), theme::status_ok_bg())
                    } else {
                        ("WARN", theme::status_warn(), theme::status_warn_bg())
                    };
                    theme::badge(ui, tag, fg, bg);
                    ui.label(RichText::new(&row.name).strong().size(11.5));
                    ui.label(RichText::new(&row.detail).size(11.0).color(theme::text_muted()));
                });
            }
        });
    }

    pub fn draw_help_center(&mut self, ui: &mut egui::Ui, ctx: &egui::Context, lang: Lang) {
        theme::card_frame().show(ui, |ui| {
            ui.label(
                RichText::new(lang.pick(
                    "Pygmalion Studio 纯原生桌面工作台 · 快速上手",
                    "Pygmalion Studio Pure Native Desktop Workbench · Quickstart",
                ))
                .size(13.5)
                .strong(),
            );
            ui.add_space(4.0);
            for step in [
                "1. 创作与分层（Ctrl+1）：导入单张立绘或 PSD → 运行 52 槽位分层 / SAM 局部补画 → 导出 RLE PSD / LayerIR / 完整模型包。",
                "2. 绑定与网格（Ctrl+2）：实时 2.5D 9 方向转头与 XPBD 物理预览，支持网格/变形器/骨骼权重编辑与半自动 Cubism 清单。",
                "3. 动画与曲线（Ctrl+3）：编辑 .motion3.json 关键帧曲线，支持离线视频姿态动作重定向与实时 2.5D 联播。",
                "4. 实时面捕（Ctrl+4）：100% 本机画面处理（零上传门禁），支持 One-Euro 平滑、一键录制 .motion3.json 并联动桌宠。",
                "5. 桌宠中心（Ctrl+5）：多实例桌宠舞台、50 种内置离线神经音色（Kokoro v1.1）、OpenVoice V2 零样本克隆与 AI 角色流式对话。",
                "6. 批量生产（Ctrl+6）：队列化多角色自动分层/绑定/质量检查与成本预算控制。",
            ] {
                ui.label(RichText::new(step).size(11.5).color(theme::text_secondary()));
            }
        });
        ui.add_space(6.0);
        theme::card_frame().show(ui, |ui| {
            ui.label(RichText::new("常用快捷键").size(12.5).strong());
            egui::Grid::new("help-shortcuts-grid")
                .num_columns(2)
                .spacing([16.0, 3.0])
                .show(ui, |ui| {
                    for (key, desc) in [
                        ("Ctrl + K", "呼出全局快捷命令面板（支持中英/拼音搜索）"),
                        ("Ctrl + 1 ~ 6", "快速切换六大工作模式"),
                        ("Ctrl + O / Ctrl + S", "打开立绘图片 / 另存当前项目快照"),
                        ("Ctrl + E / Ctrl + ,", "打开导出交付窗口 / 打开设置中心"),
                        ("Ctrl + Z / Ctrl + Y", "上下文撤销 / 重做（创作图层或绑定顶点）"),
                        ("Ctrl + [ / ] / \\", "折叠左侧栏 / 折叠右侧栏 / 画布专注模式"),
                        ("Ctrl + 0", "画布 / 绑定视口缩放适应窗口（100%）"),
                        ("Space / I", "动画模式下播放暂停 / 在播放头插入关键帧"),
                        ("右键图层 / 拖放文件", "图层独显/排序/复制删除 · 拖入 PNG/PSD/动作/ZIP"),
                    ] {
                        ui.monospace(RichText::new(key).color(theme::accent_cyan()));
                        ui.label(RichText::new(desc).size(11.5));
                        ui.end_row();
                    }
                });
        });
        ui.add_space(6.0);
        theme::card_frame().show(ui, |ui| {
            ui.label(RichText::new("常见问题与排查清单").size(12.5).strong());
            for (q, a) in [
                (
                    "Q: 为什么不再打开浏览器或内置 WebView？",
                    "A: 当前正式版已彻底移除 Web 前端与旧 Tauri WebView，全部 UI 与实时渲染均由 Rust 原生工作台承载，Go 仅作 127.0.0.1 令牌鉴权本地计算侧车。",
                ),
                (
                    "Q: 离线声音克隆或 50 种音色提示未下载模型？",
                    "A: 运行 python scripts/download_models.py --model tts 下载 Apache-2.0 Kokoro v1.1 与 MIT OpenVoice V2 ONNX 权重即可全离线运行。",
                ),
                (
                    "Q: 如何导出到 Live2D Cubism 5.3？",
                    "A: 在顶栏「导出」导出无损 RLE PSD 与 rig_manifest.json 清单，导入 Cubism 5.3 后使用自动网格/变形器并精修关键形。",
                ),
            ] {
                ui.label(RichText::new(q).size(11.5).strong());
                ui.label(RichText::new(a).size(11.0).color(theme::text_muted()));
                ui.add_space(2.0);
            }
        });
        ui.add_space(6.0);
        theme::card_frame().show(ui, |ui| {
            ui.label(RichText::new("问题反馈草稿（纯本地复制，不自动外发）").size(12.5).strong());
            ui.add(egui::TextEdit::singleline(&mut self.feedback_subject).desired_width(f32::INFINITY));
            ui.add_space(3.0);
            ui.add(
                egui::TextEdit::multiline(&mut self.feedback_body)
                    .desired_rows(3)
                    .desired_width(f32::INFINITY),
            );
            ui.horizontal(|ui| {
                if ui.button("复制反馈内容到剪贴板").clicked() {
                    let full = format!(
                        "{}\n\n{}\n\n--- 诊断摘要 ---\n{}",
                        self.feedback_subject, self.feedback_body, self.diag_status
                    );
                    ctx.copy_text(full);
                    self.feedback_status = "反馈内容已复制，可粘贴至工单或邮件发送".into();
                }
                if !self.feedback_status.is_empty() {
                    ui.label(RichText::new(&self.feedback_status).size(11.0).color(theme::status_ok()));
                }
            });
        });
    }

    fn apply_settings_value(&mut self, val: &Value) {
        if let Some(e) = val.get("engines") {
            self.loaded_engines = Some(e.clone());
            if let Some(s) = e.get("comfyui_base_url").and_then(|v| v.as_str()) {
                self.comfyui_url = s.to_owned();
            }
            if let Some(s) = e.get("sd_webui_base_url").and_then(|v| v.as_str()) {
                self.sd_webui_url = s.to_owned();
            }
        } else {
            if let Some(s) = val.get("comfyui_url").and_then(|v| v.as_str()) {
                self.comfyui_url = s.to_owned();
            }
            if let Some(s) = val.get("sd_webui_base_url").and_then(|v| v.as_str()) {
                self.sd_webui_url = s.to_owned();
            }
        }
        if let Some(p) = val.get("providers") {
            self.loaded_providers = Some(p.clone());
            if let Some(s) = p.pointer("/openai/base_url").and_then(|v| v.as_str()) {
                self.openai_base_url = s.to_owned();
            }
            if let Some(s) = p.pointer("/openai/model").and_then(|v| v.as_str()) {
                self.openai_model = s.to_owned();
            }
            if let Some(s) = p.pointer("/moss/base_url").and_then(|v| v.as_str()) {
                self.moss_base_url = s.to_owned();
            }
            if let Some(s) = p.pointer("/moss/model").and_then(|v| v.as_str()) {
                self.moss_model = s.to_owned();
            }
        } else {
            if let Some(s) = val.get("openai_base_url").and_then(|v| v.as_str()) {
                self.openai_base_url = s.to_owned();
            }
            if let Some(s) = val.get("openai_model").and_then(|v| v.as_str()) {
                self.openai_model = s.to_owned();
            }
        }
        if let Some(g) = val.get("generation") {
            self.loaded_generation = Some(g.clone());
            if let Some(n) = g.get("candidates").and_then(|v| v.as_u64()) {
                self.candidates = (n as u32).clamp(1, 4);
            }
            if let Some(b) = g.get("normalize").and_then(|v| v.as_bool()) {
                self.normalize_output = b;
            }
        } else if let Some(n) = val.get("candidates").and_then(|v| v.as_u64()) {
            self.candidates = (n as u32).clamp(1, 4);
        }
        if let Some(b) = val.pointer("/keys/moss").and_then(|v| v.as_bool()) {
            self.moss_key_saved = b;
        }
    }

    fn put_payload(&self) -> Value {
        let mut secrets = serde_json::Map::new();
        for (name, raw) in [
            ("ark", self.ark_key.as_str()),
            ("sensenova", self.sensenova_key.as_str()),
            ("openai", self.openai_key.as_str()),
            ("moss", self.moss_key.as_str()),
        ] {
            let trimmed = raw.trim();
            if !trimmed.is_empty() {
                secrets.insert(name.to_owned(), Value::String(trimmed.to_owned()));
            }
        }

        // 保留 GET 回来的完整 engines/providers 结构，只覆盖本页编辑字段，
        // 避免 Go 侧整体替换 Providers 指针时冲掉 OpenAI/Seedream/SenseNova 设置。
        let mut engines = self
            .loaded_engines
            .as_ref()
            .and_then(|v| v.as_object().cloned())
            .unwrap_or_default();
        engines.insert(
            "comfyui_base_url".into(),
            Value::String(non_empty_or(self.comfyui_url.trim(), "http://127.0.0.1:8188")),
        );
        engines.insert(
            "sd_webui_base_url".into(),
            Value::String(non_empty_or(self.sd_webui_url.trim(), "http://127.0.0.1:7860")),
        );

        let mut providers = self
            .loaded_providers
            .as_ref()
            .and_then(|v| v.as_object().cloned())
            .unwrap_or_default();
        let mut openai = providers
            .get("openai")
            .and_then(|v| v.as_object().cloned())
            .unwrap_or_default();
        openai.insert(
            "base_url".into(),
            Value::String(non_empty_or(self.openai_base_url.trim(), "https://api.openai.com/v1")),
        );
        openai.insert(
            "model".into(),
            Value::String(non_empty_or(self.openai_model.trim(), "gpt-image-1")),
        );
        providers.insert("openai".into(), Value::Object(openai));
        if !providers.get("seedream").is_some_and(|v| v.is_object()) {
            providers.insert(
                "seedream".into(),
                serde_json::json!({"version": "seedream-4.0", "size": "1024x1024"}),
            );
        }
        if !providers.get("sensenova").is_some_and(|v| v.is_object()) {
            providers.insert(
                "sensenova".into(),
                serde_json::json!({"base_url": "https://api.sensenova.cn/v1"}),
            );
        }
        providers.insert(
            "moss".into(),
            serde_json::json!({
                "base_url": self.moss_base_url.trim(),
                "model": self.moss_model.trim(),
            }),
        );

        let mut root = serde_json::Map::new();
        root.insert("secrets".into(), Value::Object(secrets));
        root.insert("engines".into(), Value::Object(engines));
        root.insert("providers".into(), Value::Object(providers));
        if let Some(mut gen_map) = self.loaded_generation.as_ref().and_then(|v| v.as_object().cloned()) {
            gen_map.insert("candidates".into(), serde_json::json!(self.candidates));
            gen_map.insert("normalize".into(), Value::Bool(self.normalize_output));
            root.insert("generation".into(), Value::Object(gen_map));
        }
        Value::Object(root)
    }

    fn refresh_settings(&mut self, ctx: &egui::Context, port: u16) {
        if self.pending.is_some() {
            return;
        }
        let (tx, rx) = mpsc::channel();
        self.pending = Some(rx);
        let ctx = ctx.clone();
        std::thread::spawn(move || {
            let res = fetch_json(port, "/api/settings");
            let _ = tx.send(CenterReply::SettingsLoaded(res));
            ctx.request_repaint();
        });
    }

    fn save_settings(&mut self, ctx: &egui::Context, port: u16) {
        if self.pending.is_some() {
            return;
        }
        let payload = self.put_payload();
        let (tx, rx) = mpsc::channel();
        self.pending = Some(rx);
        let ctx = ctx.clone();
        std::thread::spawn(move || {
            let url = format!("http://127.0.0.1:{port}/api/settings");
            let body_str = serde_json::to_string(&payload).unwrap_or_else(|_| "{}".into());
            let res = api::agent(Duration::from_secs(65))
                .put(&url)
                .header("Content-Type", "application/json")
                .send(body_str)
                .map_err(|e| e.to_string())
                .and_then(api::decode_envelope::<Value>)
                .map(|data| {
                    let warnings: Vec<&str> = data
                        .get("warnings")
                        .and_then(|v| v.as_array())
                        .map(|arr| arr.iter().filter_map(|w| w.as_str()).collect())
                        .unwrap_or_default();
                    if warnings.is_empty() {
                        "设置与 MOSS 密钥已安全保存（Key 已加密写入本机保险库）".to_owned()
                    } else {
                        format!("非敏感设置已保存，但部分 Key 未保存：{}", warnings.join("；"))
                    }
                });
            let _ = tx.send(CenterReply::SettingsSaved(res));
            ctx.request_repaint();
        });
    }

    fn test_provider(&mut self, ctx: &egui::Context, port: u16, provider: &'static str) {
        self.spawn_provider_test(ctx, port, provider, false, false);
    }

    fn test_moss_provider(&mut self, ctx: &egui::Context, port: u16, confirm_paid: bool) {
        self.spawn_provider_test(ctx, port, "moss", confirm_paid, true);
    }

    fn spawn_provider_test(
        &mut self,
        ctx: &egui::Context,
        port: u16,
        provider: &'static str,
        confirm_paid: bool,
        is_moss: bool,
    ) {
        if self.pending.is_some() {
            return;
        }
        let (tx, rx) = mpsc::channel();
        self.pending = Some(rx);
        let ctx = ctx.clone();
        let timeout = if confirm_paid { Duration::from_secs(130) } else { Duration::from_secs(65) };
        std::thread::spawn(move || {
            let url = format!("http://127.0.0.1:{port}/api/settings/test");
            let body_str = serde_json::to_string(&test_request_body(provider, confirm_paid)).unwrap_or_else(|_| "{}".into());
            let res = api::agent(timeout)
                .post(&url)
                .header("Content-Type", "application/json")
                .send(body_str)
                .map_err(|e| e.to_string())
                .and_then(|r| api::decode_envelope::<Value>(r).map(|data| format_probe_data(provider, &data)));
            let reply = if is_moss {
                CenterReply::MossTestResult(res)
            } else {
                CenterReply::TestResult(res)
            };
            let _ = tx.send(reply);
            ctx.request_repaint();
        });
    }

    fn refresh_resources(&mut self, ctx: &egui::Context, port: u16) {
        if self.pending.is_some() {
            return;
        }
        let (tx, rx) = mpsc::channel();
        self.pending = Some(rx);
        let ctx = ctx.clone();
        std::thread::spawn(move || {
            let res = (|| -> Result<(Vec<OptionalModelEntry>, Vec<CapabilityEntry>, String), String> {
                let mut models = Vec::new();
                if let Ok(mval) = fetch_json(port, "/api/models/optional")
                    && let Some(arr) = mval
                        .get("components")
                        .and_then(|v| v.as_array())
                        .or_else(|| mval.get("models").and_then(|v| v.as_array()))
                        .or_else(|| mval.as_array())
                {
                    for item in arr {
                        let status = item
                            .get("status")
                            .or_else(|| item.get("state"))
                            .and_then(|v| v.as_str())
                            .unwrap_or("idle")
                            .to_owned();
                        let raw_progress = item
                            .get("progress")
                            .and_then(|v| v.as_f64())
                            .unwrap_or(0.0) as f32;
                        let progress = if raw_progress > 1.0 {
                            raw_progress / 100.0
                        } else {
                            raw_progress
                        };
                        models.push(OptionalModelEntry {
                            id: item
                                .get("id")
                                .or_else(|| item.get("name"))
                                .and_then(|v| v.as_str())
                                .unwrap_or("")
                                .to_owned(),
                            label: item
                                .get("label")
                                .or_else(|| item.get("note"))
                                .or_else(|| item.get("name"))
                                .and_then(|v| v.as_str())
                                .unwrap_or("model")
                                .to_owned(),
                            license: item
                                .get("license")
                                .and_then(|v| v.as_str())
                                .unwrap_or("See NOTICE")
                                .to_owned(),
                            installed: item
                                .get("installed")
                                .and_then(|v| v.as_bool())
                                .unwrap_or(status == "ready"),
                            status: status.clone(),
                            progress,
                        });
                    }
                }
                let cap_val = fetch_json(port, "/api/capabilities")?;
                let mut caps = Vec::new();
                if let Some(arr) = cap_val.get("capabilities").and_then(|v| v.as_array()) {
                    for item in arr {
                        caps.push(CapabilityEntry {
                            group: item.get("group").and_then(|v| v.as_str()).unwrap_or("").to_owned(),
                            label: item.get("label").and_then(|v| v.as_str()).unwrap_or("").to_owned(),
                            installed: item.get("installed").and_then(|v| v.as_bool()).unwrap_or(false),
                            job_status: item.get("job_status").and_then(|v| v.as_str()).unwrap_or("").to_owned(),
                            tail: item.get("tail").and_then(|v| v.as_str()).unwrap_or("").to_owned(),
                        });
                    }
                }
                let cache_str = fetch_json(port, "/api/cache/stats")
                    .map(|c| {
                        let entries = c.get("entries").or_else(|| c.get("size")).and_then(|v| v.as_u64()).unwrap_or(0);
                        format!("缓存条目：{entries}")
                    })
                    .unwrap_or_default();
                Ok((models, caps, cache_str))
            })();
            let _ = tx.send(CenterReply::ResourcesLoaded(res));
            ctx.request_repaint();
        });
    }

    fn refresh_diagnostics(&mut self, ctx: &egui::Context, port: u16) {
        if self.pending.is_some() {
            return;
        }
        let (tx, rx) = mpsc::channel();
        self.pending = Some(rx);
        let ctx = ctx.clone();
        std::thread::spawn(move || {
            let res = fetch_json(port, "/api/diagnostics").map(|val| {
                let raw = serde_json::to_string_pretty(&val).unwrap_or_default();
                let log_dir = val
                    .get("log_dir")
                    .or_else(|| val.get("logs_dir"))
                    .and_then(|v| v.as_str())
                    .unwrap_or("")
                    .to_owned();
                let out_dir = val
                    .get("output_dir")
                    .and_then(|v| v.as_str())
                    .unwrap_or("")
                    .to_owned();
                let rows = parse_diag_rows(&val);
                (rows, log_dir, out_dir, raw)
            });
            let _ = tx.send(CenterReply::DiagLoaded(res));
            ctx.request_repaint();
        });
    }

    fn post_action(
        &mut self,
        ctx: &egui::Context,
        port: u16,
        path: &'static str,
        payload: Value,
        ok_msg: impl Into<String>,
    ) {
        if self.pending.is_some() {
            return;
        }
        let (tx, rx) = mpsc::channel();
        self.pending = Some(rx);
        let ctx = ctx.clone();
        let ok_msg = ok_msg.into();
        std::thread::spawn(move || {
            let url = format!("http://127.0.0.1:{port}{path}");
            let body_str = serde_json::to_string(&payload).unwrap_or_else(|_| "{}".into());
            let res = api::agent(Duration::from_secs(30))
                .post(&url)
                .header("Content-Type", "application/json")
                .send(body_str)
                .map_err(|e| e.to_string())
                .and_then(|mut r| {
                    let s = r.status().as_u16();
                    let body = r.body_mut().read_to_string().unwrap_or_default();
                    if s >= 400 {
                        Err(format!("HTTP {s}: {body}"))
                    } else {
                        Ok(ok_msg)
                    }
                });
            let _ = tx.send(CenterReply::ActionDone(res));
            ctx.request_repaint();
        });
    }
}

fn non_empty_or(value: &str, fallback: &str) -> String {
    if value.is_empty() { fallback.to_owned() } else { value.to_owned() }
}

fn test_request_body(provider: &str, confirm_paid: bool) -> Value {
    if provider == "moss" {
        serde_json::json!({"provider": provider, "confirm_paid": confirm_paid})
    } else {
        serde_json::json!({"provider": provider})
    }
}

fn format_probe_data(provider: &str, data: &Value) -> String {
    let ok = data.get("ok").and_then(|v| v.as_bool()).unwrap_or(true);
    let msg = data
        .get("message")
        .and_then(|v| v.as_str())
        .or_else(|| data.get("error").and_then(|v| v.as_str()))
        .unwrap_or("");
    let mut out = if msg.is_empty() {
        if ok { format!("[{provider}] 连通性测试通过") } else { format!("[{provider}] 测试未通过") }
    } else if ok {
        format!("[{provider}] {msg}")
    } else {
        format!("[{provider}] 未通过：{msg}")
    };
    if ok && data.get("image_url").and_then(|v| v.as_str()).is_some_and(|s| !s.is_empty()) {
        out.push_str("（已生成测试图）");
    }
    out
}

fn friendly_offline(err: &str) -> String {
    if err.to_ascii_lowercase().contains("connection refused") {
        "本机核心 API 服务未启动（纯离线模式仍可使用本地分层、2.5D 绑定、50 音色与克隆）".into()
    } else {
        err.to_owned()
    }
}

fn fetch_json(port: u16, path: &str) -> Result<Value, String> {
    let url = format!("http://127.0.0.1:{port}{path}");
    let mut resp = api::agent(Duration::from_secs(65))
        .get(&url)
        .call()
        .map_err(|e| e.to_string())?;
    let status = resp.status().as_u16();
    let body = resp
        .body_mut()
        .read_to_string()
        .map_err(|e| e.to_string())?;
    if status >= 400 {
        return Err(format!("HTTP {status}: {body}"));
    }
    let val: Value = serde_json::from_str(&body).map_err(|e| e.to_string())?;
    Ok(val.get("data").cloned().unwrap_or(val))
}

fn parse_diag_rows(val: &Value) -> Vec<DiagCheckRow> {
    let mut rows = Vec::new();
    if let Some(arr) = val.get("checks").and_then(|v| v.as_array()) {
        for item in arr {
            rows.push(DiagCheckRow {
                name: item
                    .get("name")
                    .or_else(|| item.get("id"))
                    .and_then(|v| v.as_str())
                    .unwrap_or("check")
                    .to_owned(),
                ok: item
                    .get("ok")
                    .or_else(|| item.get("passed"))
                    .and_then(|v| v.as_bool())
                    .unwrap_or(false),
                detail: item
                    .get("detail")
                    .or_else(|| item.get("message"))
                    .and_then(|v| v.as_str())
                    .unwrap_or("")
                    .to_owned(),
            });
        }
    } else if let Some(obj) = val.as_object() {
        for (k, v) in obj {
            if let Some(b) = v.as_bool() {
                rows.push(DiagCheckRow {
                    name: k.clone(),
                    ok: b,
                    detail: if b { "正常" } else { "未就绪" }.into(),
                });
            }
        }
    }
    rows
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parse_diag_rows_extracts_array_and_bool_map() {
        let v = serde_json::json!({
            "checks": [
                {"name": "python", "ok": true, "detail": "3.12"},
                {"name": "gpu", "ok": false, "detail": "cpu only"}
            ]
        });
        let rows = parse_diag_rows(&v);
        assert_eq!(rows.len(), 2);
        assert!(rows[0].ok);
        assert!(!rows[1].ok);
    }

    #[test]
    fn apply_settings_value_reads_moss_and_keys_status() {
        let mut s = SettingsCenter::default();
        let val = serde_json::json!({
            "providers": {
                "openai": {"base_url": "https://oai.example.com/v1", "model": "oai-m"},
                "moss": {"base_url": "https://gateway.example.com/custom", "model": "moss-custom"}
            },
            "engines": {"comfyui_base_url": "http://127.0.0.1:9001", "sd_webui_base_url": "http://127.0.0.1:7860"},
            "generation": {"width": 1024, "height": 1536, "candidates": 3, "moss_seed": 9, "normalize": false},
            "keys": {"moss": true}
        });
        s.apply_settings_value(&val);
        assert_eq!(s.moss_base_url, "https://gateway.example.com/custom");
        assert_eq!(s.moss_model, "moss-custom");
        assert!(s.moss_key_saved);
        assert_eq!(s.openai_model, "oai-m");
        assert_eq!(s.comfyui_url, "http://127.0.0.1:9001");
        assert_eq!(s.candidates, 3);
        assert!(!s.normalize_output);
        assert!(!s.moss_confirm_paid);
    }

    #[test]
    fn put_payload_keeps_other_providers_and_writes_moss_secret() {
        let mut s = SettingsCenter::default();
        s.apply_settings_value(&serde_json::json!({
            "providers": {
                "openai": {"base_url": "https://oai.example.com/v1", "model": "oai-m"},
                "seedream": {"version": "seedream-4.0", "size": "1024x1024"},
                "sensenova": {"base_url": "https://sn.example.com/v1"},
                "moss": {"base_url": "", "model": ""}
            },
            "engines": {"comfyui_base_url": "http://127.0.0.1:8188", "sd_webui_base_url": "http://127.0.0.1:7860"},
            "generation": {"width": 1024, "height": 1536, "candidates": 1, "moss_seed": 11, "normalize": true},
            "keys": {"moss": false}
        }));
        s.moss_key = "  unit-test-moss-key-rust-1  ".to_owned();
        s.moss_base_url = " https://api.moss.cn ".to_owned();
        s.moss_model = String::new();
        s.candidates = 2;
        s.normalize_output = false;

        let payload = s.put_payload();
        assert_eq!(payload["secrets"]["moss"], serde_json::json!("unit-test-moss-key-rust-1"));
        assert!(payload["secrets"].get("ark").is_none());
        assert_eq!(payload["providers"]["openai"]["model"], serde_json::json!("oai-m"));
        assert_eq!(payload["providers"]["openai"]["base_url"], serde_json::json!("https://oai.example.com/v1"));
        assert_eq!(payload["providers"]["sensenova"]["base_url"], serde_json::json!("https://sn.example.com/v1"));
        assert_eq!(payload["providers"]["moss"]["base_url"], serde_json::json!("https://api.moss.cn"));
        assert_eq!(payload["providers"]["moss"]["model"], serde_json::json!(""));
        assert_eq!(payload["generation"]["width"], serde_json::json!(1024));
        assert_eq!(payload["generation"]["moss_seed"], serde_json::json!(11));
        assert_eq!(payload["generation"]["candidates"], serde_json::json!(2));
        assert!(!payload["providers"].to_string().contains("unit-test-moss-key-rust-1"));
    }

    #[test]
    fn moss_test_body_defaults_to_free_and_format_shows_message() {
        assert_eq!(
            test_request_body("moss", false),
            serde_json::json!({"provider": "moss", "confirm_paid": false})
        );
        assert_eq!(
            test_request_body("moss", true),
            serde_json::json!({"provider": "moss", "confirm_paid": true})
        );
        let ok_text = format_probe_data(
            "moss",
            &serde_json::json!({"ok": true, "paid": false, "charged_credits": 0, "message": "MOSS 配置检查通过（密钥与接口地址格式有效），未发起真实生图，未消耗积分。"}),
        );
        assert!(ok_text.contains("未消耗积分") && !ok_text.contains("charged_credits"));
        let miss_text = format_probe_data(
            "moss",
            &serde_json::json!({"ok": false, "paid": false, "charged_credits": 0, "message": "未配置 MOSS Key"}),
        );
        assert!(miss_text.contains("未通过") && miss_text.contains("未配置 MOSS Key"));
    }
}
