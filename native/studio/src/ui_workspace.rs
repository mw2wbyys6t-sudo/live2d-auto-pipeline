use eframe::egui::{self, Color32, CornerRadius, Margin, RichText, Stroke};

use crate::{
    PathAction, SettingsTab, Stage, Studio, compliance, desktop_probe::EnvProbe, paint, theme,
};

pub fn draw_top_bar(studio: &mut Studio, ctx: &egui::Context, busy: bool) {
    let lang = studio.settings.lang;
    let header_frame = egui::Frame::new()
        .fill(theme::bg_canvas())
        .inner_margin(Margin::symmetric(10, 6));

    let mut trigger_full_auto = false;
    egui::TopBottomPanel::top("actions")
        .frame(header_frame)
        .show(ctx, |ui| {
            let win_w = ctx.content_rect().width();
            let compact = win_w < 1220.0;
            ui.horizontal(|ui| {
                ui.spacing_mut().item_spacing.x = 8.0;

                // Left Floating Glass Pill: Prism Logo + Brand + Project Menu + Undo/Redo
                theme::floating_pill_frame().show(ui, |ui| {
                    ui.horizontal(|ui| {
                        ui.spacing_mut().item_spacing.x = 6.0;
                        theme::draw_prism_logo(ui, 16.0);
                        if ui
                            .add(
                                egui::Button::new(
                                    RichText::new("Pygmalion Studio")
                                        .size(13.5)
                                        .strong()
                                        .color(theme::text_primary()),
                                )
                                .frame(false),
                            )
                            .on_hover_text(lang.pick("返回创作首页", "Back to Studio Home"))
                            .clicked()
                        {
                            studio.home = true;
                        }

                        ui.menu_button(lang.pick("项目", "Project"), |ui| {
                            if ui.button(lang.pick("首页", "Home")).clicked() {
                                studio.home = true;
                                ui.close();
                            }
                            if ui
                                .add_enabled(
                                    !busy,
                                    egui::Button::new(lang.pick(
                                        "作品 / 角色 / 回收站中心",
                                        "Works, Characters & Trash",
                                    )),
                                )
                                .clicked()
                            {
                                let port = studio.compatibility.port();
                                studio.library_hub.open_tab(
                                    crate::library_hub::LibraryTab::Works,
                                    ctx,
                                    port,
                                );
                                ui.close();
                            }
                            if ui
                                .add_enabled(
                                    !busy,
                                    egui::Button::new(lang.pick(
                                        "旧版远程项目快照（兼容）",
                                        "Legacy Remote Snapshots",
                                    )),
                                )
                                .clicked()
                            {
                                studio.project_library.open = true;
                                ui.close();
                            }
                            ui.separator();
                            for &(zh, en, action) in &[
                                ("打开本地项目", "Open Project", PathAction::OpenProject),
                                ("打开立绘 (Ctrl+O)", "Open Illustration (Ctrl+O)", PathAction::Image),
                                ("导入 PSD", "Import PSD", PathAction::ImportPsd),
                                (
                                    "导入分组 PSD（兼容服务）",
                                    "Import Grouped PSD",
                                    PathAction::ImportComplexPsd,
                                ),
                                ("导入 PNG 图层目录", "Import PNG Folder", PathAction::ImportPng),
                                ("打开已保存图层", "Reopen Layers", PathAction::Reopen),
                                (
                                    "导入外部模型包（.model3/.iki）",
                                    "Import External Model Pack",
                                    PathAction::ImportModelPack,
                                ),
                                (
                                    "选择分层模型（model.json）",
                                    "Select ONNX Model",
                                    PathAction::Manifest,
                                ),
                                (
                                    "选择 ONNX Runtime",
                                    "Select ONNX Runtime",
                                    PathAction::Runtime,
                                ),
                                (
                                    "另存项目快照 (Ctrl+S)",
                                    "Save Snapshot (Ctrl+S)",
                                    PathAction::SaveProject,
                                ),
                            ] {
                                let enabled = !busy
                                    && (!matches!(action, PathAction::SaveProject)
                                        || studio.image.is_some()
                                        || studio.segmentation.is_some());
                                if ui
                                    .add_enabled(enabled, egui::Button::new(lang.pick(zh, en)))
                                    .clicked()
                                {
                                    ui.close();
                                    studio.home = false;
                                    studio.choose_path(ctx, action);
                                }
                            }
                        });

                        if !studio.home {
                            let (can_u, u_cnt) = studio.can_undo_active();
                            let (can_r, r_cnt) = studio.can_redo_active();
                            let can_undo = !busy && can_u;
                            let can_redo = !busy && can_r;
                            let undo_tip = if u_cnt > 0 {
                                format!("Ctrl+Z · 撤销当前模式操作（可撤 {u_cnt} 步）")
                            } else {
                                "Ctrl+Z · 当前无可撤销操作".into()
                            };
                            let redo_tip = if r_cnt > 0 {
                                format!("Ctrl+Y · 重做当前模式操作（可重做 {r_cnt} 步）")
                            } else {
                                "Ctrl+Y · 当前无可重做操作".into()
                            };
                            if ui
                                .add_enabled(
                                    can_undo,
                                    egui::Button::new(lang.pick("↩", "↩")).small(),
                                )
                                .on_hover_text(undo_tip.clone())
                                .on_disabled_hover_text(undo_tip)
                                .clicked()
                            {
                                studio.perform_undo();
                            }
                            if ui
                                .add_enabled(
                                    can_redo,
                                    egui::Button::new(lang.pick("↪", "↪")).small(),
                                )
                                .on_hover_text(redo_tip.clone())
                                .on_disabled_hover_text(redo_tip)
                                .clicked()
                            {
                                studio.perform_redo();
                            }
                        }
                    });
                });

                // Center Sculptural Stage Capsule Pill (balanced cleanly across 720p and 1080p)
                let spare = (win_w - 1228.0).max(0.0);
                if spare > 4.0 {
                    ui.add_space(spare * 0.47);
                }
                let has_work = studio.image.is_some() || studio.segmentation.is_some();
                let has_rig = studio.pipeline.last_build.is_some()
                    || studio.rig.has_loaded_state()
                    || !studio.tools.model.trim().is_empty();
                let has_pet = studio.floating_pet.open;
                let current = studio.stage.normalized();
                theme::floating_pill_frame().show(ui, |ui| {
                    ui.horizontal(|ui| {
                        ui.spacing_mut().item_spacing.x = 4.0;
                        for (i, (stage, zh, en)) in Stage::ALL.iter().enumerate() {
                            let short_zh = match stage {
                                Stage::Create => "创作分层",
                                Stage::Rig => "网格绑定",
                                Stage::Motion => "动画演播",
                                Stage::FaceCapture => "面捕",
                                Stage::Pet => "桌宠语音",
                                Stage::Production => "批量",
                                _ => zh,
                            };
                            let label = if compact {
                                lang.pick(short_zh, en)
                            } else {
                                lang.pick(zh, en)
                            };
                            let active = !studio.home && current == *stage;
                            let done = match stage {
                                Stage::Create => has_work,
                                Stage::Rig => has_rig,
                                Stage::Pet => has_pet,
                                _ => false,
                            };
                            let text = if done && !active {
                                format!("✓ {label}")
                            } else {
                                format!("{} {label}", i + 1)
                            };
                            let fill = if active {
                                theme::accent_coral()
                            } else {
                                Color32::TRANSPARENT
                            };
                            let fg = if active {
                                theme::palette().accent_coral_ink
                            } else if done {
                                theme::status_ok()
                            } else {
                                theme::text_secondary()
                            };
                            let resp = ui
                                .add(
                                    egui::Button::new(
                                        RichText::new(text).size(11.5).strong().color(fg),
                                    )
                                    .fill(fill)
                                    .stroke(Stroke::NONE)
                                    .corner_radius(CornerRadius::same(12)),
                                )
                                .on_hover_text(format!("Ctrl+{} → {}", i + 1, lang.pick(zh, en)));
                            if resp.clicked() {
                                studio.home = false;
                                studio.stage = *stage;
                            }
                        }
                    });
                });

                if spare > 4.0 {
                    ui.add_space(spare * 0.47);
                }

                // Right Floating Action Capsule: Gold One-Click Auto + To Desktop + Mint Export + Modes + Settings
                theme::floating_pill_frame().show(ui, |ui| {
                    ui.horizontal(|ui| {
                        ui.spacing_mut().item_spacing.x = 5.0;
                        let can_auto =
                            !busy && (studio.image.is_some() || studio.segmentation.is_some());
                        if ui
                            .add_enabled(
                                can_auto,
                                theme::gold_btn(
                                    lang.pick("⚡ 一键全自动", "⚡ Auto"),
                                    can_auto,
                                )
                                .small(),
                            )
                            .on_hover_text(lang.pick(
                                "全自动串联：预检 → 52槽分层补全 → 网格绑定物理 → 可部署 Live2D 模型",
                                "One-click full auto pipeline to deployable Live2D model",
                            ))
                            .clicked()
                        {
                            trigger_full_auto = true;
                        }

                        #[cfg(windows)]
                        if let Some(tray) = &mut studio.tray {
                            ui.menu_button(lang.pick("托盘", "Tray"), |ui| tray.options(ui));
                        }

                        if !compact {
                            let pet_open = studio.floating_pet.open;
                            let pet_lbl = if pet_open {
                                lang.pick("● 桌面运行中", "● Live OS")
                            } else {
                                lang.pick("直出桌面", "To OS")
                            };
                            let pet_btn = if pet_open {
                                egui::Button::new(
                                    RichText::new(pet_lbl)
                                        .size(11.5)
                                        .strong()
                                        .color(theme::status_ok()),
                                )
                                .fill(theme::status_ok_bg())
                                .stroke(Stroke::new(1.0_f32, theme::status_ok()))
                                .corner_radius(CornerRadius::same(9))
                            } else {
                                theme::outline_btn(pet_lbl, true).small()
                            };
                            if ui
                                .add(pet_btn)
                                .on_hover_text(lang.pick(
                                    "将当前角色以透明无边框窗口直接部署到系统桌面（60 FPS 自由漫步/拖拽）",
                                    "Spawn character directly on OS desktop as transparent floating pet",
                                ))
                                .clicked()
                            {
                                if studio.segmentation.is_some()
                                    || studio.live_preview.has_layers()
                                {
                                    studio.toggle_floating_desktop_pet(ctx);
                                } else {
                                    studio.home = false;
                                    studio.stage = Stage::Pet;
                                }
                            }
                        }

                        if ui
                            .add_enabled(
                                !busy,
                                theme::primary_btn(lang.pick("导出", "Export"), !busy).small(),
                            )
                            .on_hover_text(lang.pick(
                                "Ctrl+E · 编译 Live2D 模型 / RLE PSD / LayerIR / PNG",
                                "Ctrl+E · Compile Live2D Model / RLE PSD / LayerIR / PNG",
                            ))
                            .clicked()
                        {
                            studio.export_open = !studio.export_open;
                        }

                        if studio.pipeline.is_building() {
                            theme::badge(
                                ui,
                                &format!(
                                    "⚡ {}/{}",
                                    studio.pipeline.current_step, studio.pipeline.total_steps
                                ),
                                theme::accent_gold(),
                                theme::accent_gold_bg(),
                            );
                        }

                        if !compact {
                            let exp_lbl = if studio.settings.expert_mode {
                                lang.pick("专家", "Pro")
                            } else {
                                lang.pick("简洁", "Simple")
                            };
                            if theme::segmented_tab(ui, studio.settings.expert_mode, exp_lbl)
                                .on_hover_text(lang.pick(
                                    "切换「简洁 / 专家」：展开 Cubism/PS/Spine 全部高级参数",
                                    "Toggle Simple / Expert mode for full Cubism/PS/Spine controls",
                                ))
                                .clicked()
                            {
                                studio.settings.expert_mode = !studio.settings.expert_mode;
                                studio.persist_settings();
                            }
                            if ui
                                .add(
                                    egui::Button::new(
                                        RichText::new(match studio.settings.theme {
                                            theme::ThemeMode::Dark => lang.pick("亮", "Light"),
                                            theme::ThemeMode::Light => lang.pick("暗", "Dark"),
                                        })
                                        .size(11.0),
                                    )
                                    .small(),
                                )
                                .on_hover_text(lang.pick("切换亮/暗画室主题", "Toggle Atelier theme"))
                                .clicked()
                            {
                                studio.settings.theme.toggle();
                                theme::install_theme_mode(ctx, studio.settings.theme);
                                studio.persist_settings();
                            }
                        }

                        if ui
                            .add(egui::Button::new(RichText::new("⌘").size(11.5)).small())
                            .on_hover_text(lang.pick("快捷命令面板 (Ctrl+K)", "Command Palette (Ctrl+K)"))
                            .clicked()
                        {
                            studio.command_palette.toggle();
                        }

                        if theme::segmented_tab(
                            ui,
                            studio.compliance_open,
                            lang.pick("⚙", "⚙"),
                        )
                        .on_hover_text(lang.pick(
                            "Ctrl+, · 引擎、模型下载、诊断、合规与语言设置",
                            "Ctrl+, · Engines, Downloads, Diagnostics, Compliance & Language",
                        ))
                        .clicked()
                        {
                            studio.compliance_open = !studio.compliance_open;
                        }
                    });
                });

                if ctx.input(|i| i.key_pressed(egui::Key::Escape)) && !studio.command_palette.open {
                    studio.export_open = false;
                    studio.compliance_open = false;
                }
            });
        });

    if trigger_full_auto {
        if studio.segmentation.is_some() {
            studio.start_compile_current_layers(ctx, true);
        } else {
            studio.start_full_auto_pipeline(ctx, true);
        }
    }
}

pub fn draw_error_banner(studio: &mut Studio, ctx: &egui::Context) {
    let Some(error) = studio.error.clone() else {
        return;
    };
    let banner_frame = egui::Frame::new()
        .fill(theme::status_err_bg())
        .stroke(Stroke::new(1.0_f32, theme::status_err()))
        .inner_margin(Margin::symmetric(12, 6));
    egui::TopBottomPanel::top("error-banner")
        .frame(banner_frame)
        .show(ctx, |ui| {
            ui.horizontal(|ui| {
                ui.label(RichText::new("⚠").color(theme::status_err()));
                ui.label(RichText::new(error).color(theme::text_primary()).size(12.5));
                ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                    if ui.small_button("关闭").clicked() {
                        studio.error = None;
                    }
                });
            });
        });
}

pub fn draw_status_bar(studio: &mut Studio, ctx: &egui::Context, busy: bool) {
    let lang = studio.settings.lang;
    let frame = egui::Frame::new()
        .fill(theme::status_bar_bg())
        .stroke(Stroke::new(1.0_f32, theme::border_subtle()))
        .inner_margin(Margin::symmetric(12, 4));

    egui::TopBottomPanel::bottom("status")
        .frame(frame)
        .show(ctx, |ui| {
            ui.horizontal(|ui| {
                if busy {
                    ui.spinner();
                }
                let text_color = if studio.error.is_some() {
                    theme::status_err()
                } else {
                    theme::text_secondary()
                };
                ui.add(
                    egui::Label::new(RichText::new(&studio.status).size(11.5).color(text_color))
                        .truncate(),
                );

                ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                    ui.spacing_mut().item_spacing.x = 5.0;
                    let port = studio.compatibility.port();
                    let api_label = if studio.backend.managed() {
                        studio.backend.status().to_owned()
                    } else {
                        match studio.env_probe.api_online {
                            Some(true) => format!("Go :{port} 在线"),
                            Some(false) => format!("Go :{port} 离线"),
                            None => format!("Go :{port}"),
                        }
                    };
                    if theme::clickable_status_pill(ui, studio.env_probe.api_online, &api_label)
                        .on_hover_text(lang.pick(
                            "点击打开「设置 → 系统体检」查看本地计算侧车状态",
                            "Click to open Settings → Diagnostics",
                        ))
                        .clicked()
                    {
                        studio.compliance_open = true;
                        studio.settings_tab = SettingsTab::Diagnostics;
                    }

                    let ort_ok = EnvProbe::runtime_found(&studio.runtime);
                    theme::status_pill(
                        ui,
                        Some(ort_ok),
                        if ort_ok { "ORT 就绪" } else { "ORT 缺失" },
                    );

                    let log_lbl = if studio.settings.show_log_drawer {
                        lang.pick("日志 ▼", "Log ▼")
                    } else {
                        lang.pick("日志 ▲", "Log ▲")
                    };
                    if ui
                        .selectable_label(studio.settings.show_log_drawer, log_lbl)
                        .clicked()
                    {
                        studio.settings.show_log_drawer = !studio.settings.show_log_drawer;
                        studio.persist_settings();
                    }

                    if !studio.home && studio.stage.normalized() != Stage::Motion {
                        let tl_lbl = if studio.show_timeline_drawer {
                            lang.pick("时间轴 ▼", "Timeline ▼")
                        } else {
                            lang.pick("时间轴 ▲", "Timeline ▲")
                        };
                        if ui
                            .selectable_label(studio.show_timeline_drawer, tl_lbl)
                            .clicked()
                        {
                            studio.show_timeline_drawer = !studio.show_timeline_drawer;
                        }
                    }

                    if !studio.home {
                        let focus_active =
                            !studio.settings.show_left_panel && !studio.settings.show_right_panel;
                        if ui
                            .selectable_label(focus_active, lang.pick("专注", "Focus"))
                            .on_hover_text("Ctrl+\\ · 一键隐藏/恢复左右侧栏，最大化画布视口")
                            .clicked()
                        {
                            studio.toggle_focus_mode();
                        }
                        if ui
                            .selectable_label(
                                studio.settings.show_right_panel,
                                lang.pick("右栏", "Right"),
                            )
                            .on_hover_text("Ctrl+] · 折叠/展开右侧检查器")
                            .clicked()
                        {
                            studio.settings.show_right_panel = !studio.settings.show_right_panel;
                            studio.persist_settings();
                        }
                        if ui
                            .selectable_label(
                                studio.settings.show_left_panel,
                                lang.pick("左栏", "Left"),
                            )
                            .on_hover_text("Ctrl+[ · 折叠/展开左侧面板")
                            .clicked()
                        {
                            studio.settings.show_left_panel = !studio.settings.show_left_panel;
                            studio.persist_settings();
                        }
                    }

                    if !studio.home && (studio.has_unsaved_edits || studio.rig.is_dirty()) {
                        let unsaved_btn = egui::Button::new(
                            RichText::new(lang.pick("● 未保存", "● Unsaved"))
                                .size(10.5)
                                .strong()
                                .color(theme::status_warn()),
                        )
                        .fill(theme::status_warn_bg())
                        .corner_radius(CornerRadius::same(10))
                        .small();
                        if ui
                            .add_enabled(!busy, unsaved_btn)
                            .on_hover_text("点击立即另存本地项目快照 (Ctrl+S)")
                            .clicked()
                        {
                            studio.choose_path(ctx, PathAction::SaveProject);
                        }
                    }

                    if let Some(doc) = &studio.segmentation {
                        let (w, h) = doc.image.dimensions();
                        theme::status_pill(
                            ui,
                            Some(true),
                            &format!("{w}×{h} · {} 层", doc.layers.len()),
                        );
                    } else if let Some(tex) = &studio.original_preview {
                        let sz = tex.size();
                        theme::status_pill(ui, None, &format!("预览 {}×{}", sz[0], sz[1]));
                    }
                });
            });
        });
}

pub fn draw_create_layers_stage(studio: &mut Studio, ctx: &egui::Context, busy: bool) {
    let lang = studio.settings.lang;
    let port = studio.compatibility.port();
    let expert_mode = studio.settings.expert_mode;
    let mut remote_start: Option<String> = None;
    let mut run_image_check = false;
    let mut open_retouch = false;
    let mut open_paint_layer: Option<usize> = None;
    let panel_frame = theme::floating_island_frame();

    enum LayerCtxAction {
        ToggleVis(usize),
        ToggleClip(usize),
        ToggleLock(usize),
        Solo(usize),
        MoveUp(usize),
        MoveDown(usize),
        Duplicate(usize),
        MergeDown(usize),
        Delete(usize, String),
        PaintLayer(usize),
        Retouch(usize),
    }
    let mut ctx_action: Option<LayerCtxAction> = None;

    // Left Floating Glass Island: Asset & Model + Real Thumbnail Layer Stack
    if studio.settings.show_left_panel {
        egui::SidePanel::left("layers")
            .default_width(284.0)
            .frame(panel_frame)
            .show(ctx, |ui| {
                theme::card_frame().show(ui, |ui| {
                    let img_label = studio
                        .image
                        .as_ref()
                        .and_then(|p| p.file_name())
                        .map(|n| n.to_string_lossy().into_owned())
                        .unwrap_or_else(|| "未选择立绘".into());
                    let mf_label = studio
                        .manifest
                        .as_ref()
                        .and_then(|p| p.file_name())
                        .map(|n| n.to_string_lossy().into_owned())
                        .unwrap_or_else(|| "内置52槽位".into());
                    ui.horizontal(|ui| {
                        ui.label(RichText::new("素材").size(12.5).strong());
                        ui.label(
                            RichText::new(img_label)
                                .size(11.0)
                                .color(theme::text_secondary()),
                        )
                        .on_hover_text(
                            studio
                                .image
                                .as_ref()
                                .map_or("点击打开立绘 (Ctrl+O)".into(), |p| p.display().to_string()),
                        );
                    });
                    ui.horizontal(|ui| {
                        ui.spacing_mut().item_spacing.x = 4.0;
                        if ui
                            .add_enabled(!busy, egui::Button::new("换立绘").small())
                            .on_hover_text("Ctrl+O")
                            .clicked()
                        {
                            studio.choose_path(ctx, PathAction::Image);
                        }
                        if ui
                            .add_enabled(!busy, egui::Button::new("选模型").small())
                            .on_hover_text(format!("当前：{mf_label}"))
                            .clicked()
                        {
                            studio.choose_path(ctx, PathAction::Manifest);
                        }
                        if ui
                            .add_enabled(!busy, egui::Button::new("选 ORT").small())
                            .clicked()
                        {
                            studio.choose_path(ctx, PathAction::Runtime);
                        }
                        if ui
                            .add_enabled(
                                !busy && (studio.image.is_some() || studio.segmentation.is_some()),
                                egui::Button::new("体检").small(),
                            )
                            .on_hover_text(lang.pick(
                                "检测尺寸与透明边缘",
                                "Inspect Size & Alpha",
                            ))
                            .clicked()
                        {
                            run_image_check = true;
                        }
                    });
                    if let Some(report) = &studio.image_check {
                        ui.label(
                            RichText::new(report)
                                .size(10.0)
                                .color(theme::text_muted()),
                        );
                    }
                    ui.add_space(2.0);
                    egui::CollapsingHeader::new(
                        RichText::new(lang.pick(
                            "AI 分层引擎选项（本地 Go/Python）",
                            "AI Layering Options",
                        ))
                        .size(11.0)
                        .color(theme::text_secondary()),
                    )
                    .id_salt("ai-layering-collapse")
                    .default_open(expert_mode)
                    .show(ui, |ui| {
                        egui::ComboBox::from_id_salt("ai-layering-method")
                            .width(ui.available_width())
                            .selected_text(crate::remote_layers::method_label(&studio.remote_method))
                            .show_ui(ui, |ui| {
                                for (id, label, _) in crate::remote_layers::METHODS {
                                    ui.selectable_value(&mut studio.remote_method, id.to_owned(), label);
                                }
                            });
                        ui.label(
                            RichText::new(crate::remote_layers::method_description(&studio.remote_method))
                                .size(10.5)
                                .color(theme::text_muted()),
                        );
                        let can_remote = !busy && studio.image.is_some();
                        if ui
                            .add_enabled(
                                can_remote,
                                theme::outline_btn(
                                    lang.pick("运行 AI 分层", "Run AI Layering"),
                                    can_remote,
                                )
                                .min_size(egui::vec2(ui.available_width(), 26.0)),
                            )
                            .on_disabled_hover_text(lang.pick(
                                "请先打开一张立绘",
                                "Open an illustration first",
                            ))
                            .clicked()
                        {
                            remote_start = Some(studio.remote_method.clone());
                        }
                    });
                });

                ui.add_space(6.0);
                let total = studio
                    .segmentation
                    .as_ref()
                    .map_or(0, |doc| doc.layers.len());
                ui.horizontal(|ui| {
                    ui.label(RichText::new("图层").size(13.5).strong());
                    theme::badge(
                        ui,
                        &format!("{total}"),
                        theme::accent_lavender(),
                        theme::accent_lavender_bg(),
                    );
                    if total > 0 {
                        ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                            if ui
                                .add_enabled(!busy, egui::Button::new("全隐").small())
                                .clicked()
                            {
                                studio.solo_snapshot = None;
                                studio.edit_stack(|layers| {
                                    for l in layers.iter_mut() {
                                        l.visible = false;
                                    }
                                });
                            }
                            if ui
                                .add_enabled(!busy, egui::Button::new("全显").small())
                                .clicked()
                            {
                                studio.solo_snapshot = None;
                                studio.edit_stack(|layers| {
                                    for l in layers.iter_mut() {
                                        l.visible = true;
                                    }
                                });
                            }
                        });
                    }
                });
                ui.add(
                    egui::TextEdit::singleline(&mut studio.layer_search)
                        .hint_text("搜索图层…（右键更多操作）")
                        .desired_width(f32::INFINITY),
                );
                if total > 0 {
                    ui.add_space(3.0);
                    ui.horizontal(|ui| {
                        ui.spacing_mut().item_spacing.x = 4.0;
                        for (flt, zh, en) in [
                            (crate::LayerFilter::All, "全部", "All"),
                            (crate::LayerFilter::VisibleOnly, "仅可见", "Visible"),
                            (crate::LayerFilter::HiddenPartsOnly, "隐藏件", "Hidden"),
                        ] {
                            if ui
                                .selectable_label(
                                    studio.layer_filter == flt,
                                    RichText::new(lang.pick(zh, en)).size(10.5),
                                )
                                .clicked()
                            {
                                studio.layer_filter = flt;
                            }
                        }
                    });
                    if let Some((solo_idx, _)) = studio.solo_snapshot {
                        ui.add_space(3.0);
                        if ui
                            .add(
                                egui::Button::new(
                                    RichText::new(lang.pick(
                                        "★ 独显模式中 · 点此恢复全部显隐",
                                        "★ Solo active · Click to restore",
                                    ))
                                    .size(10.5)
                                    .color(theme::accent_cyan()),
                                )
                                .fill(theme::accent_lavender_bg())
                                .min_size(egui::vec2(ui.available_width(), 22.0)),
                            )
                            .clicked()
                        {
                            ctx_action = Some(LayerCtxAction::Solo(solo_idx));
                        }
                    }
                }
                ui.add_space(4.0);

                if let Some(result) = studio.segmentation.clone() {
                    let count = result.layers.len();
                    ui.horizontal(|ui| {
                        if ui
                            .selectable_label(
                                !studio.show_source && studio.selected_layer.is_none(),
                                "合成视图",
                            )
                            .clicked()
                        {
                            studio.select_layer(ctx, None);
                        }
                        if studio.image.is_some()
                            && ui.selectable_label(studio.show_source, "原图对比").clicked()
                        {
                            studio.show_source = true;
                            studio.selected_layer = None;
                        }
                    });
                    ui.separator();
                    let query = studio.layer_search.trim().to_lowercase();
                    let filter = studio.layer_filter;
                    let solo_active_idx = studio.solo_snapshot.as_ref().map(|(i, _)| *i);
                    let mut select_idx: Option<usize> = None;

                    let groups: [(&str, &str, fn(&str) -> bool); 4] = [
                        ("头部与头发", "Head & Hair", |g| {
                            matches!(g, "hair_front" | "hair_back")
                        }),
                        ("面部与五官", "Face & Eyes", |g| {
                            matches!(
                                g,
                                "face" | "eyes" | "eyelashes" | "eyebrows" | "mouth" | "nose" | "ears"
                            )
                        }),
                        ("身体与服装", "Body & Outfit", |g| {
                            matches!(g, "body" | "clothes" | "arms_back" | "legs")
                        }),
                        ("其他与自定义", "Other / Custom", |g| {
                            !matches!(
                                g,
                                "hair_front"
                                    | "hair_back"
                                    | "face"
                                    | "eyes"
                                    | "eyelashes"
                                    | "eyebrows"
                                    | "mouth"
                                    | "nose"
                                    | "ears"
                                    | "body"
                                    | "clothes"
                                    | "arms_back"
                                    | "legs"
                            )
                        }),
                    ];

                    egui::ScrollArea::vertical().show(ui, |ui| {
                        let mut any_shown = false;
                        for (zh, en, matches_group) in groups {
                            let items: Vec<(
                                usize,
                                &crate::inference::Layer,
                                Option<&'static crate::layer_ir::SlotSpec>,
                            )> = result
                                .layers
                                .iter()
                                .enumerate()
                                .rev()
                                .filter(|(_, layer)| {
                                    if !query.is_empty()
                                        && !layer.name.to_lowercase().contains(&query)
                                    {
                                        return false;
                                    }
                                    let slot = crate::layer_ir::match_slot(&layer.name);
                                    match filter {
                                        crate::LayerFilter::All => {}
                                        crate::LayerFilter::VisibleOnly if !layer.visible => {
                                            return false;
                                        }
                                        crate::LayerFilter::HiddenPartsOnly
                                            if !slot.is_some_and(|s| s.is_hidden_part) =>
                                        {
                                            return false;
                                        }
                                        _ => {}
                                    }
                                    let grp = slot.map_or("custom", |s| s.group);
                                    matches_group(grp)
                                })
                                .map(|(i, l)| (i, l, crate::layer_ir::match_slot(&l.name)))
                                .collect();
                            if items.is_empty() {
                                continue;
                            }
                            any_shown = true;
                            let header = format!("{} ({})", lang.pick(zh, en), items.len());
                            egui::CollapsingHeader::new(RichText::new(header).size(11.5).strong())
                                .default_open(true)
                                .show(ui, |ui| {
                                    ui.spacing_mut().item_spacing.y = 2.0;
                                    for (index, layer, slot) in items {
                                        let selected = studio.selected_layer == Some(index);
                                        let is_solo = solo_active_idx == Some(index);
                                        let can_merge = index > 0
                                            && layer.visible
                                            && result.layers[index - 1].visible;
                                        let row_bg = if selected {
                                            theme::accent_lavender_bg()
                                        } else {
                                            Color32::TRANSPARENT
                                        };
                                        let row_stroke = if selected {
                                            Stroke::new(1.0_f32, theme::accent_coral())
                                        } else {
                                            Stroke::NONE
                                        };
                                        let thumb_id = studio.layer_thumb_id(ctx, index);
                                        egui::Frame::new()
                                            .fill(row_bg)
                                            .stroke(row_stroke)
                                            .corner_radius(CornerRadius::same(7))
                                            .inner_margin(Margin::symmetric(5, 3))
                                            .show(ui, |ui| {
                                                ui.horizontal(|ui| {
                                                    ui.spacing_mut().item_spacing.x = 5.0;
                                                    let eye_label = if layer.visible { "●" } else { "○" };
                                                    let eye_color = if layer.visible {
                                                        theme::status_ok()
                                                    } else {
                                                        theme::text_muted()
                                                    };
                                                    if ui
                                                        .add_enabled(
                                                            !busy,
                                                            egui::Button::new(
                                                                RichText::new(eye_label)
                                                                    .size(11.0)
                                                                    .color(eye_color),
                                                            )
                                                            .frame(false)
                                                            .min_size(egui::vec2(16.0, 22.0)),
                                                        )
                                                        .on_hover_text("切换显示/隐藏")
                                                        .clicked()
                                                    {
                                                        ctx_action = Some(LayerCtxAction::ToggleVis(index));
                                                    }
                                                    if layer.clipping_mask {
                                                        ui.label(
                                                            RichText::new("└")
                                                                .size(11.0)
                                                                .strong()
                                                                .color(theme::accent_gold()),
                                                        )
                                                        .on_hover_text("剪贴蒙版（已剪贴至下方图层）");
                                                    }
                                                    // Real cropped artwork miniature thumbnail (26x26)
                                                    let (trect, tresp) = ui.allocate_exact_size(
                                                        egui::vec2(26.0, 26.0),
                                                        egui::Sense::click(),
                                                    );
                                                    let tp = ui.painter_at(trect);
                                                    theme::draw_checkerboard(&tp, trect, 6.0);
                                                    if let Some(tid) = thumb_id {
                                                        tp.image(
                                                            tid,
                                                            trect,
                                                            egui::Rect::from_min_max(
                                                                egui::Pos2::ZERO,
                                                                egui::pos2(1.0, 1.0),
                                                            ),
                                                            Color32::WHITE,
                                                        );
                                                    }
                                                    tp.rect_stroke(
                                                        trect,
                                                        CornerRadius::same(5),
                                                        Stroke::new(
                                                            1.0_f32,
                                                            if selected {
                                                                theme::accent_coral()
                                                            } else {
                                                                theme::border_subtle()
                                                            },
                                                        ),
                                                        egui::StrokeKind::Inside,
                                                    );
                                                    if tresp.clicked() {
                                                        select_idx = Some(index);
                                                    }
                                                    let name_color = if layer.visible {
                                                        theme::text_primary()
                                                    } else {
                                                        theme::text_muted()
                                                    };
                                                    let display_name = if layer.locked {
                                                        format!("[锁] {}", layer.name)
                                                    } else {
                                                        layer.name.clone()
                                                    };
                                                    let row_resp = ui.add(
                                                        egui::Button::new(
                                                            RichText::new(display_name)
                                                                .size(11.5)
                                                                .color(name_color),
                                                        )
                                                        .frame(false),
                                                    );
                                                    if row_resp.clicked() {
                                                        select_idx = Some(index);
                                                    }
                                                    let lname = layer.name.clone();
                                                    let vis = layer.visible;
                                                    let clipped = layer.clipping_mask;
                                                    let locked = layer.locked;
                                                    row_resp.context_menu(|ui| {
                                                        ui.label(
                                                            RichText::new(&lname)
                                                                .size(11.5)
                                                                .strong()
                                                                .color(theme::accent_coral()),
                                                        );
                                                        ui.separator();
                                                        let solo_txt = if is_solo {
                                                            "恢复全部图层显隐"
                                                        } else {
                                                            "★ 独显此层 (Solo)"
                                                        };
                                                        if ui.add_enabled(!busy, egui::Button::new(solo_txt)).clicked() {
                                                            ctx_action = Some(LayerCtxAction::Solo(index));
                                                            ui.close();
                                                        }
                                                        if ui
                                                            .add_enabled(
                                                                !busy,
                                                                egui::Button::new(if vis { "隐藏此层" } else { "显示此层" }),
                                                            )
                                                            .clicked()
                                                        {
                                                            ctx_action = Some(LayerCtxAction::ToggleVis(index));
                                                            ui.close();
                                                        }
                                                        if ui
                                                            .add_enabled(
                                                                !busy,
                                                                egui::Button::new(if clipped {
                                                                    "取消剪贴蒙版 (Unclip)"
                                                                } else {
                                                                    "└ 创建剪贴蒙版 (Clip to Below)"
                                                                }),
                                                            )
                                                            .clicked()
                                                        {
                                                            ctx_action = Some(LayerCtxAction::ToggleClip(index));
                                                            ui.close();
                                                        }
                                                        if ui
                                                            .add_enabled(
                                                                !busy,
                                                                egui::Button::new(if locked {
                                                                    "解锁图层"
                                                                } else {
                                                                    "[锁] 锁定图层"
                                                                }),
                                                            )
                                                            .clicked()
                                                        {
                                                            ctx_action = Some(LayerCtxAction::ToggleLock(index));
                                                            ui.close();
                                                        }
                                                        ui.separator();
                                                        if ui
                                                            .add_enabled(!busy && !locked, egui::Button::new("PS 单层画笔精修"))
                                                            .clicked()
                                                        {
                                                            ctx_action = Some(LayerCtxAction::PaintLayer(index));
                                                            ui.close();
                                                        }
                                                        if ui
                                                            .add_enabled(!busy, egui::Button::new("★ AI 选区 / 局部补画"))
                                                            .clicked()
                                                        {
                                                            ctx_action = Some(LayerCtxAction::Retouch(index));
                                                            ui.close();
                                                        }
                                                        ui.separator();
                                                        if ui
                                                            .add_enabled(!busy && index + 1 < count, egui::Button::new("↑ 上移一层"))
                                                            .clicked()
                                                        {
                                                            ctx_action = Some(LayerCtxAction::MoveUp(index));
                                                            ui.close();
                                                        }
                                                        if ui
                                                            .add_enabled(!busy && index > 0, egui::Button::new("↓ 下移一层"))
                                                            .clicked()
                                                        {
                                                            ctx_action = Some(LayerCtxAction::MoveDown(index));
                                                            ui.close();
                                                        }
                                                        if ui
                                                            .add_enabled(!busy && count < 128, egui::Button::new("复制图层"))
                                                            .clicked()
                                                        {
                                                            ctx_action = Some(LayerCtxAction::Duplicate(index));
                                                            ui.close();
                                                        }
                                                        if ui
                                                            .add_enabled(!busy && can_merge, egui::Button::new("向下合并可见层"))
                                                            .clicked()
                                                        {
                                                            ctx_action = Some(LayerCtxAction::MergeDown(index));
                                                            ui.close();
                                                        }
                                                        ui.separator();
                                                        if ui
                                                            .add_enabled(
                                                                !busy && count > 1 && !locked,
                                                                egui::Button::new(
                                                                    RichText::new("删除图层").color(theme::status_err()),
                                                                ),
                                                            )
                                                            .clicked()
                                                        {
                                                            ctx_action = Some(LayerCtxAction::Delete(index, lname.clone()));
                                                            ui.close();
                                                        }
                                                    });
                                                    ui.with_layout(
                                                        egui::Layout::right_to_left(egui::Align::Center),
                                                        |ui| {
                                                            if layer.opacity < 255 {
                                                                let pct = (f32::from(layer.opacity)
                                                                    / 255.0
                                                                    * 100.0)
                                                                    .round()
                                                                    as u8;
                                                                ui.label(
                                                                    RichText::new(format!("{pct}%"))
                                                                        .size(10.0)
                                                                        .color(theme::text_muted()),
                                                                );
                                                            }
                                                            let btag = layer.blend_mode.short_tag();
                                                            if !btag.is_empty() {
                                                                theme::badge(
                                                                    ui,
                                                                    btag,
                                                                    theme::accent_cyan(),
                                                                    theme::badge_cyan_bg(),
                                                                );
                                                            }
                                                            if is_solo {
                                                                theme::badge(
                                                                    ui,
                                                                    "独显",
                                                                    theme::accent_cyan(),
                                                                    theme::bg_elevated(),
                                                                );
                                                            }
                                                            if slot.is_some_and(|s| s.is_hidden_part) {
                                                                theme::badge(
                                                                    ui,
                                                                    lang.pick("补全", "Hid"),
                                                                    theme::accent_gold(),
                                                                    theme::accent_gold_bg(),
                                                                );
                                                            }
                                                        },
                                                    );
                                                });
                                            });
                                    }
                                });
                        }
                        if !any_shown {
                            ui.add_space(10.0);
                            ui.label(
                                RichText::new("当前筛选条件下无匹配图层")
                                    .size(11.5)
                                    .color(theme::text_muted()),
                            );
                        }
                    });
                    drop(result);
                    if let Some(idx) = select_idx {
                        studio.show_source = false;
                        studio.select_layer(ctx, Some(idx));
                    }
                } else {
                    ui.add_space(12.0);
                    ui.label(
                        RichText::new("尚未加载图层。点击画布上方「自动分层」或直接将 PNG / PSD 拖入窗口。")
                            .size(12.0)
                            .color(theme::text_muted()),
                    );
                }
            });
    }

    if let Some(action) = ctx_action {
        match action {
            LayerCtxAction::ToggleVis(idx) => {
                studio.solo_snapshot = None;
                studio.edit_stack(|layers| {
                    if let Some(l) = layers.get_mut(idx) {
                        l.visible = !l.visible;
                    }
                });
            }
            LayerCtxAction::ToggleClip(idx) => {
                studio.edit_stack(|layers| {
                    if let Some(l) = layers.get_mut(idx) {
                        l.clipping_mask = !l.clipping_mask;
                    }
                });
                studio.status = "已更新图层剪贴蒙版（Clip to Below）".into();
            }
            LayerCtxAction::ToggleLock(idx) => {
                studio.edit_stack(|layers| {
                    if let Some(l) = layers.get_mut(idx) {
                        l.locked = !l.locked;
                    }
                });
            }
            LayerCtxAction::Solo(idx) => {
                studio.toggle_solo_layer(idx);
            }
            LayerCtxAction::MoveUp(idx) => {
                let len = studio.segmentation.as_ref().map_or(0, |d| d.layers.len());
                if idx + 1 < len {
                    studio.edit_stack(|layers| layers.swap(idx, idx + 1));
                    studio.selected_layer = Some(idx + 1);
                }
            }
            LayerCtxAction::MoveDown(idx) => {
                if idx > 0 {
                    studio.edit_stack(|layers| layers.swap(idx, idx - 1));
                    studio.selected_layer = Some(idx - 1);
                }
            }
            LayerCtxAction::Duplicate(idx) => {
                studio.edit_stack(|layers| {
                    if let Some(mut dup) = layers.get(idx).cloned() {
                        dup.name = format!("{}_副本", dup.name);
                        layers.insert(idx + 1, dup);
                    }
                });
                studio.selected_layer = Some(idx + 1);
                studio.status = "已复制图层 · 可按 Ctrl+Z 撤销".into();
            }
            LayerCtxAction::MergeDown(idx) => {
                if let Some(merged) = studio
                    .segmentation
                    .as_ref()
                    .and_then(|doc| doc.merge_visible_pair(idx))
                {
                    studio.edit_stack(|layers| {
                        layers[idx - 1] = merged;
                        layers.remove(idx);
                    });
                    studio.selected_layer = Some(idx - 1);
                    studio.status = "已向下合并可见层 · 可按 Ctrl+Z 撤销".into();
                }
            }
            LayerCtxAction::Delete(idx, name) => {
                let count = studio.segmentation.as_ref().map_or(0, |d| d.layers.len());
                if count > 1 {
                    studio.solo_snapshot = None;
                    studio.edit_stack(|layers| {
                        if idx < layers.len() {
                            layers.remove(idx);
                        }
                    });
                    studio.selected_layer = Some(idx.min(count.saturating_sub(2)));
                    studio.status = format!("已删除图层「{name}」· 可按 Ctrl+Z 撤销");
                }
            }
            LayerCtxAction::PaintLayer(idx) => {
                studio.select_layer(ctx, Some(idx));
                open_paint_layer = Some(idx);
            }
            LayerCtxAction::Retouch(idx) => {
                studio.select_layer(ctx, Some(idx));
                open_retouch = true;
            }
        }
    }

    // Right Panel: Contextual Layer Inspector / Canvas Summary + Workflow Handoff
    let mut save_production = false;
    if studio.settings.show_right_panel {
        egui::SidePanel::right("properties")
            .default_width(248.0)
            .frame(panel_frame)
            .show(ctx, |ui| {
                egui::ScrollArea::vertical().show(ui, |ui| {
                    if let Some(context) = &studio.production_work {
                        ui.add_space(4.0);
                        theme::card_frame().show(ui, |ui| {
                            ui.horizontal(|ui| {
                                theme::badge(
                                    ui,
                                    "生产副本",
                                    theme::accent_coral(),
                                    theme::badge_coral_bg(),
                                );
                            });
                            ui.label(
                                RichText::new(format!("任务 {}", context.job_id))
                                    .size(10.5)
                                    .color(theme::text_muted()),
                            );
                            if ui
                                .add_enabled(
                                    !busy && studio.segmentation.is_some(),
                                    theme::primary_button(lang.pick(
                                        "保存精修并回流生产任务",
                                        "Save & Adopt to Production",
                                    ))
                                    .min_size(egui::vec2(ui.available_width(), 28.0)),
                                )
                                .on_hover_text("把当前图层保存为新手工版本，并让生产任务从图层阶段重新排队")
                                .clicked()
                            {
                                save_production = true;
                            }
                        });
                        ui.add_space(8.0);
                    }

                    if let (Some(index), Some(doc)) = (studio.selected_layer, &studio.segmentation)
                        && index < doc.layers.len()
                    {
                        let layer = &doc.layers[index];
                        let count = doc.layers.len();
                        let (mut visible, mut opacity) = (layer.visible, layer.opacity);
                        let mut blend_mode = layer.blend_mode;
                        let mut clipping_mask = layer.clipping_mask;
                        let mut locked = layer.locked;
                        let mut hue_shift = layer.hue_shift;
                        let mut sat_scale = layer.sat_scale;
                        let mut val_scale = layer.val_scale;
                        let mut draw_order = layer.draw_order_offset;
                        let mut mul_rgb = layer.multiply_color;
                        let mut scr_rgb = layer.screen_color;
                        let has_grade = layer.has_color_grade();
                        let name = layer.name.clone();
                        let can_merge = index > 0 && visible && doc.layers[index - 1].visible;
                        let is_solo = studio.solo_snapshot.as_ref().is_some_and(|(i, _)| *i == index);

                        ui.horizontal(|ui| {
                            ui.label(RichText::new("智能精修 · 图层属性").size(13.0).strong());
                            ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                                if ui
                                    .add_enabled(
                                        !busy,
                                        egui::Button::new(if is_solo { "退出独显" } else { "★ 独显" }).small(),
                                    )
                                    .clicked()
                                {
                                    studio.toggle_solo_layer(index);
                                }
                            });
                        });
                        ui.add_space(4.0);

                        theme::card_frame().show(ui, |ui| {
                            ui.add_enabled_ui(!busy, |ui| {
                                ui.label(RichText::new("名称").size(11.0).color(theme::text_muted()));
                                let id = ui.id().with(("layer-name", index));
                                let mut updated = ui
                                    .data(|data| data.get_temp::<String>(id))
                                    .unwrap_or_else(|| name.clone());
                                let edit = ui.add(
                                    egui::TextEdit::singleline(&mut updated)
                                        .id(id)
                                        .char_limit(100)
                                        .desired_width(f32::INFINITY),
                                );
                                if edit.has_focus() {
                                    ui.data_mut(|data| data.insert_temp(id, updated.clone()));
                                } else {
                                    ui.data_mut(|data| data.remove::<String>(id));
                                }
                                if edit.lost_focus() && !updated.trim().is_empty() && name != updated.trim()
                                {
                                    studio.edit_stack(|layers| {
                                        if let Some(l) = layers.get_mut(index) {
                                            l.name = updated.trim().to_owned();
                                        }
                                    });
                                }
                                ui.add_space(4.0);
                                ui.horizontal_wrapped(|ui| {
                                    if ui.checkbox(&mut visible, "显示").changed() {
                                        studio.solo_snapshot = None;
                                        studio.edit_stack(|layers| {
                                            if let Some(l) = layers.get_mut(index) {
                                                l.visible = visible;
                                            }
                                        });
                                    }
                                    if ui
                                        .checkbox(&mut clipping_mask, "└ 剪贴蒙版")
                                        .on_hover_text("PS / Live2D 剪贴至下方基础图层（如瞳孔剪贴眼白、腮红剪贴脸部）")
                                        .changed()
                                    {
                                        studio.edit_stack(|layers| {
                                            if let Some(l) = layers.get_mut(index) {
                                                l.clipping_mask = clipping_mask;
                                            }
                                        });
                                    }
                                    if ui
                                        .checkbox(&mut locked, "[锁] 锁定")
                                        .on_hover_text("锁定图层防止误擦除或误删")
                                        .changed()
                                    {
                                        studio.edit_stack(|layers| {
                                            if let Some(l) = layers.get_mut(index) {
                                                l.locked = locked;
                                            }
                                        });
                                    }
                                });
                                ui.add_space(3.0);
                                // PS Blend Mode Selector
                                ui.horizontal(|ui| {
                                    ui.label(
                                        RichText::new("混合模式")
                                            .size(11.0)
                                            .color(theme::text_muted()),
                                    );
                                    let prev_blend = blend_mode;
                                    egui::ComboBox::from_id_salt(("layer-blend", index))
                                        .width(ui.available_width())
                                        .selected_text(blend_mode.label())
                                        .show_ui(ui, |ui| {
                                            for bm in crate::inference::BlendMode::ALL {
                                                ui.selectable_value(&mut blend_mode, bm, bm.label());
                                            }
                                        });
                                    if blend_mode != prev_blend {
                                        studio.edit_stack(|layers| {
                                            if let Some(l) = layers.get_mut(index) {
                                                l.blend_mode = blend_mode;
                                            }
                                        });
                                    }
                                });
                                let pct = (f32::from(opacity) / 255.0 * 100.0).round() as u8;
                                ui.label(
                                    RichText::new(format!("不透明度：{pct}% · 绘制顺序偏移 {draw_order:+}"))
                                        .size(11.0)
                                        .color(theme::text_muted()),
                                );
                                if ui
                                    .add(egui::Slider::new(&mut opacity, 0..=255).show_value(false))
                                    .changed()
                                {
                                    studio.edit_stack(|layers| {
                                        if let Some(l) = layers.get_mut(index) {
                                            l.opacity = opacity;
                                        }
                                    });
                                }
                                if ui
                                    .add(
                                        egui::Slider::new(&mut draw_order, -50..=50)
                                            .text("DrawOrder"),
                                    )
                                    .on_hover_text("Live2D Cubism 动态绘制顺序偏移（不改原始栈索引）")
                                    .changed()
                                {
                                    studio.edit_stack(|layers| {
                                        if let Some(l) = layers.get_mut(index) {
                                            l.draw_order_offset = draw_order;
                                        }
                                    });
                                }
                                ui.add_space(4.0);
                                ui.horizontal(|ui| {
                                    let up = ui
                                        .add_enabled(index + 1 < count, egui::Button::new("↑ 上移").small())
                                        .clicked();
                                    let down = ui
                                        .add_enabled(index > 0, egui::Button::new("↓ 下移").small())
                                        .clicked();
                                    let dup_clicked = ui
                                        .add_enabled(count < 128, egui::Button::new("复制").small())
                                        .clicked();
                                    let del_clicked = ui
                                        .add_enabled(
                                            count > 1 && !locked,
                                            egui::Button::new(
                                                RichText::new("删除").color(theme::status_err()),
                                            )
                                            .small(),
                                        )
                                        .clicked();
                                    if up || down {
                                        let target = if up { index + 1 } else { index - 1 };
                                        studio.edit_stack(|layers| layers.swap(index, target));
                                        studio.selected_layer = Some(target);
                                    } else if dup_clicked {
                                        studio.edit_stack(|layers| {
                                            if let Some(mut dup) = layers.get(index).cloned() {
                                                dup.name = format!("{}_副本", dup.name);
                                                layers.insert(index + 1, dup);
                                            }
                                        });
                                        studio.selected_layer = Some(index + 1);
                                        studio.status = "已复制图层 · 可按 Ctrl+Z 撤销".into();
                                    } else if del_clicked {
                                        studio.solo_snapshot = None;
                                        studio.edit_stack(|layers| {
                                            if index < layers.len() {
                                                layers.remove(index);
                                            }
                                        });
                                        studio.selected_layer =
                                            Some(index.min(count.saturating_sub(2)));
                                        studio.status = format!("已删除图层「{name}」· 可按 Ctrl+Z 撤销");
                                    }
                                });
                                if ui
                                    .add_enabled(
                                        can_merge && studio.selected_layer == Some(index) && !locked,
                                        egui::Button::new("向下合并可见层")
                                            .small()
                                            .min_size(egui::vec2(ui.available_width(), 24.0)),
                                    )
                                    .on_disabled_hover_text("需保证当前层与下一层均可见且未锁定")
                                    .clicked()
                                    && let Some(merged) = studio
                                        .segmentation
                                        .as_ref()
                                        .and_then(|doc| doc.merge_visible_pair(index))
                                {
                                    studio.edit_stack(|layers| {
                                        layers[index - 1] = merged;
                                        layers.remove(index);
                                    });
                                    studio.selected_layer = Some(index - 1);
                                    studio.status = "已向下合并可见层 · 可按 Ctrl+Z 撤销".into();
                                }
                                ui.add_space(4.0);
                                ui.horizontal(|ui| {
                                    let half = (ui.available_width() - 6.0) * 0.5;
                                    if ui
                                        .add_enabled(
                                            !busy && !locked,
                                            theme::outline_btn("PS 单层精修", !busy && !locked)
                                                .min_size(egui::vec2(half, 26.0)),
                                        )
                                        .on_hover_text("打开画笔/橡皮/吸管/魔棒/Alpha锁直接精修此部件")
                                        .clicked()
                                    {
                                        open_paint_layer = Some(index);
                                    }
                                    if ui
                                        .add_enabled(
                                            !busy,
                                            theme::outline_btn("★ AI 选区补画", !busy)
                                                .min_size(egui::vec2(half, 26.0)),
                                        )
                                        .on_hover_text("点选/框选 AI 精细选区或局部补画")
                                        .clicked()
                                    {
                                        open_retouch = true;
                                    }
                                });
                            });
                        });

                        // Non-Destructive PS HSV DIY Recolor + Cubism 5.3 Multiply/Screen Tint Card
                        ui.add_space(6.0);
                        theme::card_frame().show(ui, |ui| {
                            ui.horizontal(|ui| {
                                ui.label(
                                    RichText::new("DIY 换色 · HSV 与乘算/屏幕色")
                                        .size(12.0)
                                        .strong(),
                                );
                                if has_grade {
                                    ui.with_layout(
                                        egui::Layout::right_to_left(egui::Align::Center),
                                        |ui| {
                                            if ui.small_button("重置").clicked() {
                                                studio.edit_stack(|layers| {
                                                    if let Some(l) = layers.get_mut(index) {
                                                        l.reset_color_grade();
                                                    }
                                                });
                                            }
                                        },
                                    );
                                }
                            });
                            ui.add_space(3.0);
                            // Quick DIY color preset swatches (like v5_atelier mockup)
                            ui.horizontal(|ui| {
                                ui.spacing_mut().item_spacing.x = 5.0;
                                for (lbl, h, s, v, dot) in [
                                    ("原色", 0.0_f32, 1.0_f32, 1.0_f32, Color32::from_rgb(180, 192, 210)),
                                    ("樱粉", 145.0, 1.15, 1.06, Color32::from_rgb(244, 152, 186)),
                                    ("冰蓝", 32.0, 1.10, 1.04, Color32::from_rgb(103, 212, 249)),
                                    ("曜金", -115.0, 1.18, 1.08, Color32::from_rgb(245, 185, 113)),
                                    ("薰紫", 95.0, 1.12, 1.02, Color32::from_rgb(176, 146, 248)),
                                ] {
                                    let btn = egui::Button::new(
                                        RichText::new(lbl).size(10.0).color(theme::text_primary()),
                                    )
                                    .stroke(Stroke::new(1.2_f32, dot))
                                    .corner_radius(CornerRadius::same(10))
                                    .small();
                                    if ui.add(btn).clicked() {
                                        studio.edit_stack(|layers| {
                                            if let Some(l) = layers.get_mut(index) {
                                                l.hue_shift = h;
                                                l.sat_scale = s;
                                                l.val_scale = v;
                                            }
                                        });
                                    }
                                }
                            });
                            ui.add_space(3.0);
                            let mut grade_changed = false;
                            grade_changed |= ui
                                .add(egui::Slider::new(&mut hue_shift, -180.0..=180.0).text("色相 H"))
                                .changed();
                            grade_changed |= ui
                                .add(
                                    egui::Slider::new(&mut sat_scale, 0.0..=2.0)
                                        .text("饱和 S")
                                        .custom_formatter(|v, _| format!("{:.0}%", v * 100.0)),
                                )
                                .changed();
                            grade_changed |= ui
                                .add(
                                    egui::Slider::new(&mut val_scale, 0.25..=1.8)
                                        .text("明度 V")
                                        .custom_formatter(|v, _| format!("{:.0}%", v * 100.0)),
                                )
                                .changed();
                            egui::CollapsingHeader::new(
                                RichText::new("Cubism 5.3 乘算色 / 屏幕色")
                                    .size(11.0)
                                    .color(theme::text_secondary()),
                            )
                            .id_salt(("cubism-mul-scr", index))
                            .default_open(expert_mode)
                            .show(ui, |ui| {
                                ui.horizontal(|ui| {
                                    ui.label(RichText::new("乘算色 Multiply").size(10.5));
                                    if ui.color_edit_button_rgb(&mut mul_rgb).changed() {
                                        grade_changed = true;
                                    }
                                    ui.label(RichText::new("屏幕色 Screen").size(10.5));
                                    if ui.color_edit_button_rgb(&mut scr_rgb).changed() {
                                        grade_changed = true;
                                    }
                                });
                            });
                            if grade_changed {
                                studio.edit_stack(|layers| {
                                    if let Some(l) = layers.get_mut(index) {
                                        l.hue_shift = hue_shift;
                                        l.sat_scale = sat_scale;
                                        l.val_scale = val_scale;
                                        l.multiply_color = mul_rgb;
                                        l.screen_color = scr_rgb;
                                    }
                                });
                            }
                        });
                    } else {
                        ui.label(RichText::new("画布概览").size(13.5).strong());
                        ui.add_space(4.0);
                        theme::card_frame().show(ui, |ui| {
                            if let Some(doc) = &studio.segmentation {
                                let (w, h) = doc.image.dimensions();
                                let vis_cnt = doc.layers.iter().filter(|l| l.visible).count();
                                let hidden_parts = doc
                                    .layers
                                    .iter()
                                    .filter(|l| {
                                        crate::layer_ir::match_slot(&l.name)
                                            .is_some_and(|s| s.is_hidden_part)
                                    })
                                    .count();
                                ui.horizontal_wrapped(|ui| {
                                    theme::status_pill(ui, Some(true), &format!("{w}×{h}"));
                                    theme::badge(
                                        ui,
                                        &format!("可见 {vis_cnt}/{}", doc.layers.len()),
                                        theme::accent_lavender(),
                                        theme::accent_lavender_bg(),
                                    );
                                    if hidden_parts > 0 {
                                        theme::badge(
                                            ui,
                                            &format!("隐藏件 {hidden_parts}"),
                                            theme::status_warn(),
                                            theme::status_warn_bg(),
                                        );
                                    }
                                });
                                ui.add_space(4.0);
                                ui.label(
                                    RichText::new("点击左侧图层可精修属性，右键图层可快速独显、排序、合并或局部补画。")
                                        .size(11.0)
                                        .color(theme::text_muted()),
                                );
                            } else if studio.image.is_some() {
                                ui.label(
                                    RichText::new("立绘已就绪，点击下方或画布顶栏「自动分层」开始拆解 52 槽位图层。")
                                        .size(11.5)
                                        .color(theme::text_secondary()),
                                );
                                ui.add_space(6.0);
                                if ui
                                    .add_enabled(
                                        !busy,
                                        theme::primary_btn("立即自动分层", !busy)
                                            .min_size(egui::vec2(ui.available_width(), 28.0)),
                                    )
                                    .clicked()
                                {
                                    studio.start_segmentation(ctx);
                                }
                            } else {
                                ui.label(
                                    RichText::new("拖入一张立绘 PNG/JPG 或分层 PSD 到画布即可开始，或按 Ctrl+K 呼出命令面板。")
                                        .size(11.5)
                                        .color(theme::text_muted()),
                                );
                            }
                        });
                    }

                    if let (Some(index), Some(manifest)) = (studio.selected_layer, &studio.layer_evidence)
                        && let Some(layer) = studio
                            .segmentation
                            .as_ref()
                            .and_then(|doc| doc.layers.get(index))
                    {
                        ui.add_space(8.0);
                        theme::card_frame().show(ui, |ui| {
                            ui.label(RichText::new("图层依据（layer_manifest）").size(12.0).strong());
                            for line in crate::remote_layers::evidence_summary(manifest, &layer.name) {
                                let color = if line.starts_with("需复核") {
                                    theme::status_warn()
                                } else {
                                    theme::text_muted()
                                };
                                ui.label(RichText::new(line).size(10.5).color(color));
                            }
                        });
                    }

                    if let Some(pf) = &studio.pipeline.preflight {
                        ui.add_space(8.0);
                        theme::card_frame().show(ui, |ui| {
                            ui.horizontal(|ui| {
                                ui.label(
                                    RichText::new(lang.pick(
                                        "Live2D 适格性预检 (Pre-Flight)",
                                        "Live2D Pre-Flight Gate",
                                    ))
                                    .size(12.0)
                                    .strong(),
                                );
                                ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                                    theme::badge(
                                        ui,
                                        if pf.overall_pass { "PASS" } else { "WARN" },
                                        if pf.overall_pass {
                                            theme::status_ok()
                                        } else {
                                            theme::status_warn()
                                        },
                                        if pf.overall_pass {
                                            theme::status_ok_bg()
                                        } else {
                                            theme::status_warn_bg()
                                        },
                                    );
                                });
                            });
                            ui.add_space(3.0);
                            ui.horizontal_wrapped(|ui| {
                                theme::status_pill(
                                    ui,
                                    Some(pf.resolution_ok),
                                    &format!("{}×{}", pf.width, pf.height),
                                );
                                theme::status_pill(
                                    ui,
                                    Some(pf.front_symmetry_score >= 65.0),
                                    &format!("正脸对称 {:.0}%", pf.front_symmetry_score),
                                );
                                theme::status_pill(
                                    ui,
                                    Some(pf.has_transparent_bg),
                                    if pf.has_transparent_bg {
                                        "透明底"
                                    } else {
                                        "待抠图"
                                    },
                                );
                                theme::status_pill(
                                    ui,
                                    Some(!pf.head_clipped),
                                    &format!("顶边距 {}px", pf.margins_px.top),
                                );
                            });
                            for w in pf.warnings.iter().take(2) {
                                ui.label(RichText::new(format!("• {w}")).size(10.0).color(theme::status_warn()));
                            }
                        });
                    }

                    if studio.segmentation.is_some() {
                        ui.add_space(8.0);
                        let qa_opt = studio.pipeline.layer_qa.clone();
                        let mut refresh_peel = false;
                        let mut compile_layers_now = false;
                        theme::card_frame().show(ui, |ui| {
                            ui.horizontal(|ui| {
                                ui.label(
                                    RichText::new(lang.pick(
                                        "LayerIR 契约与揭层验缝",
                                        "LayerIR & Peel-Test QA",
                                    ))
                                    .size(12.0)
                                    .strong(),
                                );
                                ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                                    if let Some(qa) = &qa_opt {
                                        let ok = qa.contract_passed && qa.peel_test_passed;
                                        theme::badge(
                                            ui,
                                            if ok { "PASS" } else { "CHECK" },
                                            if ok { theme::status_ok() } else { theme::status_warn() },
                                            if ok { theme::status_ok_bg() } else { theme::status_warn_bg() },
                                        );
                                    }
                                });
                            });
                            if let Some(qa) = &qa_opt {
                                ui.add_space(3.0);
                                ui.horizontal_wrapped(|ui| {
                                    theme::status_pill(
                                        ui,
                                        Some(qa.coverage_ratio >= 0.95),
                                        &format!("覆盖 {:.1}%", qa.coverage_ratio * 100.0),
                                    );
                                    if let Some(psnr) = qa.recompose_psnr_db {
                                        theme::status_pill(
                                            ui,
                                            Some(psnr >= 26.0),
                                            &format!("还原 {:.1} dB", psnr),
                                        );
                                    }
                                    theme::status_pill(
                                        ui,
                                        Some(qa.peel_test_passed),
                                        &format!(
                                            "揭层+{}px 露洞 {:.1}%",
                                            qa.peel_test_shift_px,
                                            qa.peel_test_exposed_hole_ratio * 100.0
                                        ),
                                    );
                                    theme::status_pill(
                                        ui,
                                        Some(qa.hidden_part_count >= 2),
                                        &format!("隐藏补全 {} 层", qa.hidden_part_count),
                                    );
                                });
                                for issue in qa.issues.iter().take(2) {
                                    ui.label(
                                        RichText::new(format!("• {issue}"))
                                            .size(10.0)
                                            .color(theme::status_warn()),
                                    );
                                }
                            }
                            ui.add_space(4.0);
                            ui.horizontal(|ui| {
                                if ui
                                    .add_enabled(
                                        !busy,
                                        egui::Button::new("复检揭层 (+10px)").small(),
                                    )
                                    .on_hover_text("偏移前发/袖口 +10px 检查底层补全是否露缝")
                                    .clicked()
                                {
                                    refresh_peel = true;
                                }
                                if ui
                                    .add_enabled(
                                        !busy,
                                        theme::outline_btn("编译模型", !busy).small(),
                                    )
                                    .on_hover_text("将当前图层直接编译为可部署 Live2D 模型 (.model3/.moc3/.physics3/.vtube)")
                                    .clicked()
                                {
                                    compile_layers_now = true;
                                }
                            });
                        });
                        if refresh_peel && let Some(seg) = studio.segmentation.clone() {
                            studio.pipeline.mark_layers_updated(&seg, None);
                            studio.status = "已完成 LayerIR 契约与揭层 (+10px) 验缝复检".into();
                        }
                        if compile_layers_now {
                            studio.start_compile_current_layers(ctx, false);
                        }
                    }

                    ui.add_space(8.0);
                    theme::card_frame().show(ui, |ui| {
                        egui::CollapsingHeader::new(
                            RichText::new(lang.pick("AI 立绘生成（可选）", "AI Character Generation"))
                                .size(12.0)
                                .strong(),
                        )
                        .id_salt("ai-char-gen-collapse")
                        .default_open(expert_mode)
                        .show(ui, |ui| {
                            if let Some(product) = studio.generation.show(ui, port, busy) {
                                studio.open_generated(ctx, product);
                            }
                        });
                    });

                    ui.add_space(8.0);
                    theme::card_frame().show(ui, |ui| {
                        ui.label(
                            RichText::new(lang.pick("下一步与全自动交付", "Next Step & Auto Delivery"))
                                .size(12.5)
                                .strong(),
                        );
                        ui.add_space(4.0);
                        let has_layers = studio.segmentation.is_some();
                        let can_auto = !busy && (studio.image.is_some() || has_layers);
                        if ui
                            .add_enabled(
                                can_auto,
                                theme::primary_btn(
                                    lang.pick(
                                        "⚡ 一键全自动生产可部署 Live2D",
                                        "⚡ One-Click Full Auto Live2D",
                                    ),
                                    can_auto,
                                )
                                .min_size(egui::vec2(ui.available_width(), 32.0)),
                            )
                            .on_hover_text("全自动串联：立绘预检 → 52槽分层补全 → 自适应网格/变形器/物理 → 编译 .model3/.moc3/.vtube 并跳转部署中心")
                            .clicked()
                        {
                            if has_layers {
                                studio.start_compile_current_layers(ctx, true);
                            } else {
                                studio.start_full_auto_pipeline(ctx, true);
                            }
                        }
                        ui.add_space(4.0);
                        if ui
                            .add(
                                theme::outline_btn(
                                    lang.pick("下一步：网格与绑定精修 →", "Next: Rig & Mesh →"),
                                    true,
                                )
                                .min_size(egui::vec2(ui.available_width(), 28.0)),
                            )
                            .on_hover_text("Ctrl+2 · 进入 2.5D 实时 9 方向绑定、网格与物理预览")
                            .clicked()
                        {
                            studio.stage = Stage::Rig;
                        }
                        ui.add_space(4.0);
                        if ui
                            .add_enabled(
                                !busy,
                                egui::Button::new(lang.pick(
                                    "导出 PSD / 模型包 (Ctrl+E)",
                                    "Export PSD / Pack (Ctrl+E)",
                                ))
                                .min_size(egui::vec2(ui.available_width(), 26.0)),
                            )
                            .on_hover_text(if has_layers {
                                "打开统一导出交付窗口（可部署 Live2D 模型 / RLE PSD / LayerIR / PNG）"
                            } else {
                                "分层完成后可导出完整 Live2D 模型包与 RLE PSD"
                            })
                            .clicked()
                        {
                            studio.export_open = true;
                        }
                    });
                });
            });
    }

    // Center Studio Cyclorama Stage + Top Action Pill + Bottom Floating View/Peel Pill
    egui::CentralPanel::default()
        .frame(egui::Frame::new().fill(theme::bg_canvas()).inner_margin(Margin::symmetric(6, 6)))
        .show(ctx, |ui| {
            theme::floating_pill_frame().show(ui, |ui| {
                ui.horizontal_wrapped(|ui| {
                    ui.spacing_mut().item_spacing.x = 6.0;
                    ui.checkbox(&mut studio.checkerboard, lang.pick("棋盘底", "Grid"));
                    ui.separator();
                    if ui.small_button("－").clicked() {
                        studio.zoom = (studio.zoom / 1.25).clamp(0.25, 4.0);
                    }
                    ui.scope(|ui| {
                        ui.spacing_mut().slider_width = 68.0;
                        ui.add(
                            egui::Slider::new(&mut studio.zoom, 0.25..=4.0)
                                .logarithmic(true)
                                .custom_formatter(|zoom, _| format!("{:.0}%", zoom * 100.0)),
                        );
                    });
                    if ui.small_button("＋").clicked() {
                        studio.zoom = (studio.zoom * 1.25).clamp(0.25, 4.0);
                    }
                    if ui
                        .small_button(lang.pick("适应", "Fit"))
                        .on_hover_text("Ctrl+0 · 支持 Ctrl + 滚轮缩放")
                        .clicked()
                    {
                        studio.zoom = 1.0;
                    }
                    ui.separator();
                    let in_paint = studio.paint.is_some();
                    let can_paint = !busy && (studio.image.is_some() || studio.segmentation.is_some());
                    if ui
                        .add_enabled(
                            can_paint,
                            egui::Button::new(if in_paint {
                                lang.pick("退出手绘", "Exit Paint")
                            } else if studio.selected_layer.is_some() {
                                lang.pick("精修当前层", "Paint Layer")
                            } else {
                                lang.pick("PS 手绘精修", "Paint Edit")
                            })
                            .small(),
                        )
                        .on_disabled_hover_text(lang.pick("请先打开一张立绘或图层", "Open an illustration first"))
                        .clicked()
                    {
                        if in_paint {
                            studio.paint = None;
                        } else {
                            studio.start_paint();
                        }
                    }
                    let can_segment = !busy && studio.image.is_some();
                    let seg_label = if studio.manifest.is_some()
                        && EnvProbe::runtime_found(&studio.runtime)
                    {
                        lang.pick("自动分层 (ONNX)", "Auto-Segment (ONNX)")
                    } else {
                        lang.pick("自动分层 (52槽位)", "Auto-Segment (52-slot)")
                    };
                    if ui
                        .add_enabled(can_segment, theme::outline_btn(seg_label, can_segment).small())
                        .on_disabled_hover_text(lang.pick(
                            "请先打开一张立绘（PNG/JPG）",
                            "Open a portrait image (PNG/JPG) first",
                        ))
                        .clicked()
                    {
                        studio.start_segmentation(ctx);
                    }
                    if ui
                        .add_enabled(
                            !busy,
                            egui::Button::new(lang.pick("导入模型", "Import")).small(),
                        )
                        .on_hover_text(lang.pick("导入外部模型包", "Import external model pack"))
                        .clicked()
                    {
                        studio.choose_path(ctx, PathAction::ImportModelPack);
                    }
                });
            });
            if studio.pipeline.is_building() {
                ui.add_space(4.0);
                let frac = (f32::from(studio.pipeline.current_step)
                    / f32::from(studio.pipeline.total_steps.max(1)))
                .clamp(0.05, 1.0);
                egui::Frame::new()
                    .fill(theme::accent_lavender_bg())
                    .stroke(Stroke::new(1.0_f32, theme::accent_coral()))
                    .corner_radius(CornerRadius::same(10))
                    .inner_margin(Margin::symmetric(10, 5))
                    .show(ui, |ui| {
                        ui.horizontal(|ui| {
                            ui.spinner();
                            ui.label(
                                RichText::new(format!(
                                    "[{}/{}] {}",
                                    studio.pipeline.current_step,
                                    studio.pipeline.total_steps,
                                    studio.pipeline.progress_label
                                ))
                                .size(11.5)
                                .strong()
                                .color(theme::text_primary()),
                            );
                        });
                        ui.add(egui::ProgressBar::new(frac).desired_height(4.0));
                    });
            }
            ui.add_space(6.0);
            if let Some(editor) = &mut studio.paint {
                match editor.show(ui) {
                    paint::Outcome::Apply if !busy => {
                        if let Err(error) = studio.apply_paint(ctx) {
                            studio.error = Some(error.to_string());
                        }
                    }
                    paint::Outcome::Cancel => studio.paint = None,
                    paint::Outcome::Editing | paint::Outcome::Apply => {}
                }
                return;
            }

            let has_seg = studio.segmentation.is_some();
            let bottom_bar_h = if has_seg { 46.0 } else { 0.0 };
            let mut next_zoom = studio.zoom;
            let checkerboard = studio.checkerboard;
            let stage_size = egui::vec2(
                ui.available_width().max(120.0),
                (ui.available_height() - bottom_bar_h).max(160.0),
            );
            if studio.preview(ctx).is_none() {
                draw_empty_canvas(studio, ctx, ui, busy);
                return;
            }
            let Some(texture) = studio.preview(ctx) else {
                return;
            };
            let tex_id = texture.id();
            let original = texture.size_vec2();
            let fitted = ((stage_size.x - 24.0) / original.x)
                .min((stage_size.y - 24.0) / original.y);
            let size = original * fitted.max(0.01) * next_zoom;
            let area = stage_size.max(size);

            egui::ScrollArea::both()
                .max_height(stage_size.y)
                .auto_shrink([false; 2])
                .show(ui, |ui| {
                    let (rect, resp) = ui.allocate_exact_size(area, egui::Sense::hover());
                    if resp.hovered() {
                        let (ctrl, scroll_y) = ctx.input(|i| {
                            (i.modifiers.ctrl || i.modifiers.command, i.smooth_scroll_delta.y)
                        });
                        if ctrl && scroll_y.abs() > 0.1 {
                            next_zoom = (next_zoom * (1.0 + scroll_y * 0.0025)).clamp(0.25, 4.0);
                        }
                    }
                    let stage_painter = ui.painter_at(rect);
                    theme::draw_atelier_stage_bg(&stage_painter, rect, true);
                    let image_rect = egui::Rect::from_center_size(rect.center(), size);
                    let painter = ui
                        .painter()
                        .with_clip_rect(ui.clip_rect().intersect(image_rect));
                    if checkerboard {
                        theme::draw_checkerboard(&painter, image_rect, 12.0);
                    }
                    painter.image(
                        tex_id,
                        image_rect,
                        egui::Rect::from_min_max(egui::Pos2::ZERO, egui::pos2(1.0, 1.0)),
                        Color32::WHITE,
                    );
                    if matches!(
                        studio.layer_view_mode,
                        crate::LayerViewMode::PeelShift | crate::LayerViewMode::Explode25D
                    ) {
                        stage_painter.rect_stroke(
                            image_rect,
                            CornerRadius::same(4),
                            Stroke::new(1.2_f32, theme::accent_coral()),
                            egui::StrokeKind::Outside,
                        );
                        let tag = if studio.layer_view_mode == crate::LayerViewMode::Explode25D {
                            format!("2.5D 深度拆解 · 偏移 {:.0}px", studio.peel_px)
                        } else {
                            format!("揭层验缝 · 选中层偏移 +{:.0}px 检查遮挡补全", studio.peel_px)
                        };
                        stage_painter.text(
                            egui::pos2(rect.left() + 14.0, rect.top() + 14.0),
                            egui::Align2::LEFT_TOP,
                            tag,
                            egui::FontId::proportional(11.5),
                            theme::accent_coral(),
                        );
                    }
                });
            studio.zoom = next_zoom;

            // Floating Bottom-Center View & 2.5D Peel Pill (Spatial Atelier Signature Bar)
            if has_seg {
                ui.add_space(5.0);
                ui.horizontal(|ui| {
                    let cur_mode = studio.layer_view_mode;
                    theme::floating_pill_frame().show(ui, |ui| {
                        ui.horizontal(|ui| {
                            ui.spacing_mut().item_spacing.x = 4.0;
                            for (mode, zh, en) in [
                                (crate::LayerViewMode::Source, "原图", "Source"),
                                (crate::LayerViewMode::Composite, "合成", "Composite"),
                                (crate::LayerViewMode::SelectedOnly, "单层", "Layer"),
                                (crate::LayerViewMode::PeelShift, "揭层验缝", "Peel"),
                                (crate::LayerViewMode::Explode25D, "2.5D 拆解", "2.5D"),
                            ] {
                                let enabled = match mode {
                                    crate::LayerViewMode::Source => studio.image.is_some(),
                                    crate::LayerViewMode::SelectedOnly => {
                                        studio.selected_layer.is_some()
                                    }
                                    _ => true,
                                };
                                let active = cur_mode == mode;
                                let fill = if active {
                                    theme::accent_coral()
                                } else {
                                    Color32::TRANSPARENT
                                };
                                let fg = if active {
                                    theme::palette().accent_coral_ink
                                } else if enabled {
                                    theme::text_secondary()
                                } else {
                                    theme::palette().text_disabled
                                };
                                if ui
                                    .add_enabled(
                                        enabled,
                                        egui::Button::new(
                                            RichText::new(lang.pick(zh, en))
                                                .size(11.0)
                                                .strong()
                                                .color(fg),
                                        )
                                        .fill(fill)
                                        .stroke(Stroke::NONE)
                                        .corner_radius(CornerRadius::same(10)),
                                    )
                                    .clicked()
                                {
                                    studio.set_layer_view_mode(mode);
                                }
                            }
                            if matches!(
                                studio.layer_view_mode,
                                crate::LayerViewMode::PeelShift | crate::LayerViewMode::Explode25D
                            ) {
                                ui.separator();
                                ui.scope(|ui| {
                                    ui.spacing_mut().slider_width = 86.0;
                                    if ui
                                        .add(
                                            egui::Slider::new(&mut studio.peel_px, 0.0..=42.0)
                                                .custom_formatter(|v, _| format!("+{v:.0}px")),
                                        )
                                        .changed()
                                    {
                                        studio.invalidate_composite_only();
                                    }
                                });
                            }
                        });
                    });
                });
            }
        });
    if save_production {
        studio.start_production_adopt(ctx, port);
    }
    if let Some(idx) = open_paint_layer {
        studio.start_paint_layer(idx);
    }
    if open_retouch {
        studio.open_retouch();
    }
    if run_image_check {
        studio.run_image_check();
    }
    if let Some(method) = remote_start {
        studio.start_remote_segmentation(ctx, &method);
    }
}

fn draw_empty_canvas(studio: &mut Studio, ctx: &egui::Context, ui: &mut egui::Ui, busy: bool) {
    let available = ui.available_size();
    let card_w = (available.x - 48.0).clamp(320.0, 480.0);
    let left_pad = ((available.x - card_w) * 0.5).max(0.0);
    let top_pad = ((available.y - 190.0) * 0.42).max(20.0);
    ui.add_space(top_pad);
    ui.horizontal(|ui| {
        ui.add_space(left_pad);
        ui.allocate_ui_with_layout(
            egui::vec2(card_w, 190.0),
            egui::Layout::top_down(egui::Align::Center),
            |ui| {
                egui::Frame::new()
                    .fill(theme::bg_card())
                    .stroke(Stroke::new(1.0_f32, theme::border_subtle()))
                    .corner_radius(CornerRadius::same(14))
                    .inner_margin(Margin::symmetric(28, 24))
                    .show(ui, |ui| {
                        ui.set_width((card_w - 56.0).max(200.0));
                        ui.vertical_centered(|ui| {
                            let (title, hint) = match studio.stage {
                                Stage::Create => (
                                    "从一张立绘开始创作",
                                    "直接拖入 PNG / JPEG / WebP / PSD 到画布，或点击下方按钮（按 Ctrl+K 呼出快捷命令）。",
                                ),
                                Stage::Layers => (
                                    "准备运行分层或导入图层",
                                    "打开立绘并选择 ONNX 分层模型（model.json），也可直接导入 PSD / PNG 目录。",
                                ),
                                Stage::Rig => (
                                    "尚未打开预览图",
                                    "在右侧打开绑定编辑器读取服务模型，或启动原生 Cubism 预览。",
                                ),
                                Stage::Motion => (
                                    "准备编辑动作曲线",
                                    "在右侧打开「动作文件编辑」，加载 .motion3.json 并实时联动预览。",
                                ),
                                Stage::FaceCapture => (
                                    "面捕与参数映射",
                                    "请先授权仅本地处理隐私开关，再启动摄像头或视频文件追踪。",
                                ),
                                Stage::Pet => (
                                    "桌宠中心",
                                    "管理本地多桌宠实例配额、状态机与本地优先语音口型。",
                                ),
                                Stage::Production => (
                                    "批量生产工作台",
                                    "在顶部切换到「批量生产」阶段提交队列任务与查看产物。",
                                ),
                                Stage::Debug => (
                                    "运行诊断与语音调试",
                                    "在右侧启动麦克风/音频/TTS/ASR 驱动，或查看兼容接口状态。",
                                ),
                            };
                            ui.label(RichText::new(title).size(18.0).strong());
                            ui.add_space(6.0);
                            ui.label(RichText::new(hint).size(12.5).color(theme::text_muted()));
                            ui.add_space(16.0);
                            ui.columns(3, |cols| {
                                if cols[0]
                                    .add_enabled(
                                        !busy,
                                        theme::primary_button("打开立绘")
                                            .min_size(egui::vec2(cols[0].available_width(), 32.0)),
                                    )
                                    .clicked()
                                {
                                    studio.choose_path(ctx, PathAction::Image);
                                }
                                if cols[1]
                                    .add_enabled(
                                        !busy,
                                        egui::Button::new("导入 PSD")
                                            .min_size(egui::vec2(cols[1].available_width(), 32.0)),
                                    )
                                    .clicked()
                                {
                                    studio.choose_path(ctx, PathAction::ImportPsd);
                                }
                                if cols[2]
                                    .add_enabled(
                                        !busy,
                                        egui::Button::new("选择模型")
                                            .min_size(egui::vec2(cols[2].available_width(), 32.0)),
                                    )
                                    .clicked()
                                {
                                    studio.choose_path(ctx, PathAction::Manifest);
                                }
                            });
                        });
                    });
            },
        );
    });
}

pub fn draw_settings_modal(
    studio: &mut Studio,
    ctx: &egui::Context,
    port: u16,
    settings_dirty: &mut bool,
) {
    if !studio.compliance_open {
        return;
    }
    theme::draw_modal_scrim(ctx);
    let lang = studio.settings.lang;
    let mut visible = studio.compliance_open;
    egui::Window::new(lang.pick(
        "设置 · 引擎 · 下载 · 诊断 · 合规 · 帮助",
        "Settings · Engines · Downloads · Diagnostics · Compliance · Help",
    ))
    .open(&mut visible)
    .collapsible(false)
    .frame(theme::modal_window_frame())
    .anchor(egui::Align2::CENTER_CENTER, [0.0, 0.0])
    .default_width(780.0)
    .default_height(560.0)
    .vscroll(true)
    .show(ctx, |ui| {
        ui.horizontal_wrapped(|ui| {
            ui.spacing_mut().item_spacing.x = 5.0;
            for (tab, zh, en) in [
                (SettingsTab::Engine, "引擎与密钥", "Engines & Keys"),
                (SettingsTab::Downloads, "模型与组件", "Models & Runtimes"),
                (SettingsTab::Diagnostics, "系统体检", "Diagnostics"),
                (SettingsTab::Compliance, "合规与隐私", "Compliance"),
                (SettingsTab::Help, "帮助与快捷键", "Help & Shortcuts"),
                (SettingsTab::Voice, "音频驱动", "Audio Driver"),
                (SettingsTab::LegacyApi, "本机 API 调试", "Local API Debug"),
            ] {
                if theme::segmented_tab(ui, studio.settings_tab == tab, lang.pick(zh, en)).clicked()
                {
                    studio.settings_tab = tab;
                }
            }
        });
        ui.separator();
        ui.add_space(4.0);

        match studio.settings_tab {
            SettingsTab::Engine => {
                studio.settings_center.draw_engine_settings(ui, ctx, port);
                #[cfg(windows)]
                if let Some(tray) = &mut studio.tray {
                    ui.add_space(6.0);
                    theme::card_frame().show(ui, |ui| {
                        ui.label(RichText::new("桌面托盘行为").size(12.5).strong());
                        tray.options(ui);
                    });
                }
            }
            SettingsTab::Downloads => {
                studio
                    .settings_center
                    .draw_downloads_and_capabilities(ui, ctx, port);
            }
            SettingsTab::Diagnostics => {
                studio
                    .settings_center
                    .draw_structured_diagnostics(ui, ctx, port);
                ui.add_space(6.0);
                studio.diagnostics.draw_diagnostics_inline(
                    ui,
                    ctx,
                    port,
                    &studio.runtime,
                    &mut studio.env_probe,
                );
            }
            SettingsTab::Compliance => {
                compliance::draw_compliance_content(
                    ui,
                    lang,
                    &mut studio.settings.consent,
                    settings_dirty,
                );
            }
            SettingsTab::Help => {
                studio.settings_center.draw_help_center(ui, ctx, lang);
            }
            SettingsTab::Voice => {
                theme::card_frame().show(ui, |ui| {
                    studio
                        .tools
                        .voice_controls(ui, &studio.settings.consent);
                });
            }
            SettingsTab::LegacyApi => {
                theme::card_frame().show(ui, |ui| {
                    ui.label(
                        RichText::new(lang.pick(
                            "本机 127.0.0.1 无头计算侧车全量接口调试（纯 JSON，无本地 Web 页面）：",
                            "Local 127.0.0.1 headless API sidecar inspector (pure JSON, zero local Web UI):",
                        ))
                        .size(11.5)
                        .color(theme::text_muted()),
                    );
                    ui.add_space(6.0);
                    for group in [
                        "项目与作品",
                        "角色与创作",
                        "素材与分层",
                        "建模与交付",
                        "面捕与语音",
                        "任务中心",
                        "设置与诊断",
                    ] {
                        ui.collapsing(group, |ui| {
                            ui.horizontal_wrapped(|ui| {
                                studio.compatibility.operations(ui, group, |_| true);
                            });
                        });
                    }
                });
            }
        }
    });
    studio.compliance_open = visible;
}

pub fn draw_export_modal(studio: &mut Studio, ctx: &egui::Context, busy: bool) {
    if !studio.export_open {
        return;
    }
    theme::draw_modal_scrim(ctx);
    let lang = studio.settings.lang;
    let has_layers = studio.segmentation.is_some();
    let can_compile = !busy && (studio.image.is_some() || has_layers);
    let can_export = !busy && has_layers;
    let can_save = !busy && (studio.image.is_some() || has_layers);
    let mut visible = studio.export_open;
    let mut close_now = false;
    let mut start_compile = false;
    let mut launch_pet = false;
    egui::Window::new(lang.pick("导出与可部署 Live2D 交付", "Export & Deployable Live2D Delivery"))
        .open(&mut visible)
        .collapsible(false)
        .frame(theme::modal_window_frame())
        .anchor(egui::Align2::CENTER_CENTER, [0.0, 0.0])
        .default_width(540.0)
        .show(ctx, |ui| {
            theme::card_frame().show(ui, |ui| {
                ui.label(
                    RichText::new(lang.pick(
                        "① 全自动可部署 Live2D 模型包（.model3.json + .moc3 + .physics3 + .vtube + 动作/表情）：",
                        "1. Full-Auto Deployable Live2D Bundle (.model3 + .moc3 + .physics3 + .vtube):",
                    ))
                    .size(12.0)
                    .strong()
                    .color(theme::text_primary()),
                );
                ui.add_space(6.0);
                if ui
                    .add_enabled(
                        can_compile,
                        theme::primary_btn(
                            lang.pick(
                                "⚡ 一键编译可部署 Live2D 模型并部署",
                                "⚡ Compile Deployable Live2D Model Now",
                            ),
                            can_compile,
                        )
                        .min_size(egui::vec2(ui.available_width(), 34.0)),
                    )
                    .clicked()
                {
                    start_compile = true;
                    close_now = true;
                }
                if let Some(report) = &studio.pipeline.last_build {
                    ui.add_space(6.0);
                    egui::Frame::new()
                        .fill(theme::bg_elevated())
                        .stroke(Stroke::new(1.0_f32, theme::border_subtle()))
                        .corner_radius(CornerRadius::same(6))
                        .inner_margin(Margin::same(8))
                        .show(ui, |ui| {
                            ui.horizontal_wrapped(|ui| {
                                theme::status_pill(
                                    ui,
                                    Some(report.native_25d_ready),
                                    "内置 2.5D 运行时就绪",
                                );
                                theme::status_pill(
                                    ui,
                                    Some(report.moc3_written),
                                    &format!(".moc3 {} KB", report.moc3_bytes / 1024),
                                );
                                theme::status_pill(
                                    ui,
                                    Some(report.cubism_runtime_ready),
                                    if report.cubism_runtime_ready {
                                        "Cubism Core 已验"
                                    } else {
                                        "Cubism 宿主待验"
                                    },
                                );
                            });
                            ui.label(
                                RichText::new(format!(
                                    "{} · {} 层 / {} 顶点 / {} 三角 / {} 参数 / {} 物理链",
                                    report.character_name,
                                    report.layer_count,
                                    report.total_vertices,
                                    report.total_triangles,
                                    report.parameter_count,
                                    report.physics_settings_count
                                ))
                                .size(11.0)
                                .color(theme::text_secondary()),
                            );
                            ui.label(
                                RichText::new(format!("model3: {}", report.model3_json))
                                    .size(10.0)
                                    .color(theme::text_muted()),
                            );
                            ui.add_space(4.0);
                            if ui
                                .add(theme::outline_btn("↗ 直出系统桌面透明桌宠", true).small())
                                .clicked()
                            {
                                launch_pet = true;
                                close_now = true;
                            }
                        });
                }
                ui.separator();
                ui.label(
                    RichText::new(lang.pick(
                        "② Cubism 5.3 / 外部编辑资产（PSD + LayerIR + 绑定清单 + PNG）：",
                        "2. Cubism 5.3 / External Editor Assets (PSD + LayerIR + Rig Manifest + PNG):",
                    ))
                    .size(11.5)
                    .color(theme::text_secondary()),
                );
                ui.add_space(4.0);
                if ui
                    .add_enabled(
                        can_export,
                        theme::outline_btn(
                            lang.pick(
                                "导出外部编辑模型包（RLE PSD + LayerIR + 清单 + PNG）",
                                "Export Editor Pack (RLE PSD + LayerIR + Manifest + PNG)",
                            ),
                            can_export,
                        )
                        .min_size(egui::vec2(ui.available_width(), 30.0)),
                    )
                    .clicked()
                {
                    studio.choose_path(ctx, PathAction::ExportModelPack);
                    close_now = true;
                }
                ui.add_space(4.0);
                ui.horizontal(|ui| {
                    let half = (ui.available_width() - 6.0) * 0.5;
                    if ui
                        .add_enabled(
                            can_export,
                            egui::Button::new(lang.pick("分层 PSD (RLE)", "Layered PSD (RLE)"))
                                .min_size(egui::vec2(half, 28.0)),
                        )
                        .clicked()
                    {
                        studio.choose_path(ctx, PathAction::ExportPsd);
                        close_now = true;
                    }
                    if ui
                        .add_enabled(
                            can_export,
                            egui::Button::new(lang.pick("PNG 图层包", "PNG Layer Pack"))
                                .min_size(egui::vec2(half, 28.0)),
                        )
                        .clicked()
                    {
                        studio.choose_path(ctx, PathAction::Export);
                        close_now = true;
                    }
                });
                ui.horizontal(|ui| {
                    let half = (ui.available_width() - 6.0) * 0.5;
                    if ui
                        .add_enabled(
                            can_export,
                            egui::Button::new(lang.pick("LayerIR + 清单", "LayerIR + Manifest"))
                                .min_size(egui::vec2(half, 28.0)),
                        )
                        .clicked()
                    {
                        studio.export_layer_ir_and_manifest();
                        close_now = true;
                    }
                    if ui
                        .add_enabled(
                            can_save,
                            egui::Button::new(lang.pick("项目快照 (project.json)", "Project Snapshot"))
                                .min_size(egui::vec2(half, 28.0)),
                        )
                        .clicked()
                    {
                        studio.choose_path(ctx, PathAction::SaveProject);
                        close_now = true;
                    }
                });
                ui.separator();
                ui.label(
                    RichText::new(lang.pick(
                        "本机计算侧车高级交付（自动绑定 Live2D ZIP / 后端分组 PSD）：",
                        "Local compute sidecar delivery (Auto-Rig Live2D ZIP / Backend Grouped PSD):",
                    ))
                    .size(11.0)
                    .color(theme::text_muted()),
                );
                ui.horizontal_wrapped(|ui| {
                    studio.compatibility.operations(ui, "建模与交付", |path| {
                        matches!(path, "/export/live2d" | "/export/psd")
                    });
                });
            });
        });
    studio.export_open = visible && !close_now;
    if start_compile {
        if has_layers {
            studio.start_compile_current_layers(ctx, true);
        } else {
            studio.start_full_auto_pipeline(ctx, true);
        }
    }
    if launch_pet {
        studio.toggle_floating_desktop_pet(ctx);
    }
}
