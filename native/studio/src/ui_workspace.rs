use eframe::egui::{self, Color32, CornerRadius, Margin, RichText, Stroke};

use crate::{
    PathAction, SettingsTab, Stage, Studio, compliance, desktop_probe::EnvProbe, paint, theme,
};

pub fn draw_top_bar(studio: &mut Studio, ctx: &egui::Context, busy: bool) {
    let lang = studio.settings.lang;
    let header_frame = egui::Frame::new()
        .fill(Color32::from_rgb(23, 21, 44))
        .stroke(Stroke::new(1.0_f32, theme::BORDER_SUBTLE))
        .inner_margin(Margin::symmetric(12, 7));

    egui::TopBottomPanel::top("actions")
        .frame(header_frame)
        .show(ctx, |ui| {
            ui.horizontal_wrapped(|ui| {
                // Left: Brand + Project Menu + Undo/Redo
                ui.horizontal(|ui| {
                    ui.spacing_mut().item_spacing.x = 6.0;
                    let (dot_rect, _) =
                        ui.allocate_exact_size(egui::vec2(10.0, 10.0), egui::Sense::hover());
                    ui.painter()
                        .circle_filled(dot_rect.center(), 4.5, theme::ACCENT_CORAL);
                    if ui
                        .add(
                            egui::Button::new(
                                RichText::new("Pygmalion Studio")
                                    .size(14.5)
                                    .strong()
                                    .color(theme::TEXT_PRIMARY),
                            )
                            .frame(false),
                        )
                        .on_hover_text(lang.pick("返回首页", "Back to Home"))
                        .clicked()
                    {
                        studio.home = true;
                    }
                });

                ui.menu_button(lang.pick("项目", "Project"), |ui| {
                    if ui.button(lang.pick("首页", "Home")).clicked() {
                        studio.home = true;
                        ui.close();
                    }
                    if ui
                        .add_enabled(!busy, egui::Button::new(lang.pick("打开项目库", "Project Library")))
                        .clicked()
                    {
                        studio.project_library.open = true;
                        ui.close();
                    }
                    ui.separator();
                    for &(zh, en, action) in &[
                        ("打开本地项目", "Open Project", PathAction::OpenProject),
                        ("打开立绘", "Open Illustration", PathAction::Image),
                        ("导入 PSD", "Import PSD", PathAction::ImportPsd),
                        ("导入分组 PSD（兼容服务）", "Import Grouped PSD", PathAction::ImportComplexPsd),
                        ("导入 PNG 图层目录", "Import PNG Folder", PathAction::ImportPng),
                        ("打开已保存图层", "Reopen Layers", PathAction::Reopen),
                        ("导入外部模型包（.model3/.iki）", "Import External Model Pack", PathAction::ImportModelPack),
                        ("选择分层模型（model.json）", "Select ONNX Model", PathAction::Manifest),
                        ("选择 ONNX Runtime", "Select ONNX Runtime", PathAction::Runtime),
                        ("另存项目快照", "Save Snapshot", PathAction::SaveProject),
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
                    let can_undo = !busy && !studio.undo.is_empty();
                    let can_redo = !busy && !studio.redo.is_empty();
                    if ui
                        .add_enabled(can_undo, egui::Button::new(lang.pick("撤销", "Undo")).small())
                        .on_hover_text("Ctrl+Z")
                        .clicked()
                    {
                        studio.restore_stack(true);
                    }
                    if ui
                        .add_enabled(can_redo, egui::Button::new(lang.pick("重做", "Redo")).small())
                        .on_hover_text("Ctrl+Y")
                        .clicked()
                    {
                        studio.restore_stack(false);
                    }
                }

                ui.separator();

                // Center: 5-Mode Unified Segmented Switcher
                let has_work = studio.image.is_some() || studio.segmentation.is_some();
                let has_rig =
                    studio.rig.has_loaded_state() || !studio.tools.model.trim().is_empty();
                let current = studio.stage.normalized();
                for (i, (stage, zh, en)) in Stage::ALL.iter().enumerate() {
                    let label = lang.pick(zh, en);
                    let active = !studio.home && current == *stage;
                    let done = match stage {
                        Stage::Create => has_work,
                        Stage::Rig => has_rig,
                        _ => false,
                    };
                    let text = if done {
                        format!("✓ {} {label}", i + 1)
                    } else {
                        format!("{} {label}", i + 1)
                    };
                    let fill = if active {
                        theme::ACCENT_LAVENDER_BG
                    } else {
                        Color32::TRANSPARENT
                    };
                    let stroke = if active {
                        Stroke::new(1.0_f32, theme::ACCENT_LAVENDER)
                    } else {
                        Stroke::new(1.0_f32, Color32::TRANSPARENT)
                    };
                    let fg = if active {
                        theme::TEXT_PRIMARY
                    } else if done {
                        theme::STATUS_OK
                    } else {
                        theme::TEXT_SECONDARY
                    };
                    if ui
                        .add(
                            egui::Button::new(RichText::new(text).size(12.0).color(fg))
                                .fill(fill)
                                .stroke(stroke)
                                .corner_radius(CornerRadius::same(7)),
                        )
                        .on_hover_text(format!("Ctrl+{} → {label}", i + 1))
                        .clicked()
                    {
                        studio.home = false;
                        studio.stage = *stage;
                    }
                }

                // Right: Export CTA + Quick Pet + Theme/Lang + Unified Settings
                ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                    if ui
                        .selectable_label(studio.compliance_open, lang.pick("设置", "Settings"))
                        .on_hover_text(lang.pick(
                            "许可与红线、服务诊断、语音驱动与旧版兼容 API",
                            "Compliance, Diagnostics, Voice & Legacy APIs",
                        ))
                        .clicked()
                    {
                        studio.compliance_open = !studio.compliance_open;
                    }
                    if ui
                        .small_button(match studio.settings.theme {
                            theme::ThemeMode::Dark => lang.pick("深色", "Dark"),
                            theme::ThemeMode::Light => lang.pick("浅色", "Light"),
                        })
                        .clicked()
                    {
                        studio.settings.theme.toggle();
                        theme::install_theme_mode(ctx, studio.settings.theme);
                        studio.persist_settings();
                    }
                    if ui.small_button(lang.code()).clicked() {
                        studio.settings.lang.toggle();
                        studio.persist_settings();
                    }
                    #[cfg(windows)]
                    if let Some(tray) = &mut studio.tray {
                        ui.menu_button(lang.pick("托盘", "Tray"), |ui| tray.options(ui));
                    }
                    if ui
                        .add(theme::accent_outline_button(lang.pick("启动桌宠", "Launch Pet")))
                        .clicked()
                    {
                        studio.home = false;
                        studio.stage = Stage::Pet;
                    }
                    if ui
                        .add_enabled(
                            !busy,
                            theme::primary_button(lang.pick("导出", "Export")),
                        )
                        .on_hover_text(lang.pick(
                            "导出 PSD / LayerIR + 绑定清单 / 模型包",
                            "Export PSD / LayerIR + Rig Manifest / Model Pack",
                        ))
                        .clicked()
                    {
                        studio.export_open = true;
                    }
                });
            });
        });
}

pub fn draw_error_banner(studio: &mut Studio, ctx: &egui::Context) {
    let Some(error) = studio.error.clone() else {
        return;
    };
    let banner_frame = egui::Frame::new()
        .fill(theme::STATUS_ERR_BG)
        .stroke(Stroke::new(1.0_f32, theme::STATUS_ERR))
        .inner_margin(Margin::symmetric(12, 6));
    egui::TopBottomPanel::top("error-banner")
        .frame(banner_frame)
        .show(ctx, |ui| {
            ui.horizontal(|ui| {
                ui.label(RichText::new("⚠").color(theme::STATUS_ERR));
                ui.label(RichText::new(error).color(theme::TEXT_PRIMARY).size(12.5));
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
        .fill(Color32::from_rgb(20, 18, 38))
        .stroke(Stroke::new(1.0_f32, theme::BORDER_SUBTLE))
        .inner_margin(Margin::symmetric(12, 4));

    egui::TopBottomPanel::bottom("status")
        .frame(frame)
        .show(ctx, |ui| {
            ui.horizontal_wrapped(|ui| {
                if busy {
                    ui.spinner();
                }
                let text_color = if studio.error.is_some() {
                    theme::STATUS_ERR
                } else {
                    theme::TEXT_SECONDARY
                };
                ui.label(RichText::new(&studio.status).size(11.5).color(text_color));

                ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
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
                    theme::status_pill(ui, studio.env_probe.api_online, &api_label);

                    let ort_ok = EnvProbe::runtime_found(&studio.runtime);
                    theme::status_pill(
                        ui,
                        Some(ort_ok),
                        if ort_ok { "ORT 就绪" } else { "ORT 缺失" },
                    );

                    if ui
                        .selectable_label(
                            studio.settings.show_log_drawer,
                            lang.pick("日志 ▲", "Log ▲"),
                        )
                        .clicked()
                    {
                        studio.settings.show_log_drawer = !studio.settings.show_log_drawer;
                        studio.persist_settings();
                    }

                    if !studio.home
                        && studio.stage.normalized() != Stage::Motion
                        && ui
                            .selectable_label(
                                studio.show_timeline_drawer,
                                lang.pick("时间轴 ▲", "Timeline ▲"),
                            )
                            .clicked()
                    {
                        studio.show_timeline_drawer = !studio.show_timeline_drawer;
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
    let mut remote_start: Option<String> = None;
    let mut run_image_check = false;
    let panel_frame = egui::Frame::new()
        .fill(theme::BG_SURFACE)
        .stroke(Stroke::new(1.0_f32, theme::BORDER_SUBTLE))
        .inner_margin(Margin::same(10));

    // Left Panel: Asset & Model + Layer Stack with inline eye toggles
    egui::SidePanel::left("layers")
        .default_width(276.0)
        .frame(panel_frame)
        .show(ctx, |ui| {
            theme::card_frame().show(ui, |ui| {
                ui.label(RichText::new("素材与模型").size(13.0).strong());
                ui.add_space(4.0);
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
                    .unwrap_or_else(|| "未选择 model.json".into());
                ui.horizontal(|ui| {
                    ui.label(RichText::new("立绘：").size(11.5).color(theme::TEXT_MUTED));
                    ui.label(RichText::new(img_label).size(11.5))
                        .on_hover_text(
                            studio
                                .image
                                .as_ref()
                                .map_or("点击打开立绘".into(), |p| p.display().to_string()),
                        );
                });
                ui.horizontal(|ui| {
                    ui.label(RichText::new("模型：").size(11.5).color(theme::TEXT_MUTED));
                    ui.label(RichText::new(mf_label).size(11.5))
                        .on_hover_text(
                            studio
                                .manifest
                                .as_ref()
                                .map_or("点击选择 model.json".into(), |p| p.display().to_string()),
                        );
                });
                ui.add_space(4.0);
                ui.horizontal(|ui| {
                    if ui
                        .add_enabled(!busy, egui::Button::new("换立绘").small())
                        .clicked()
                    {
                        studio.choose_path(ctx, PathAction::Image);
                    }
                    if ui
                        .add_enabled(!busy, egui::Button::new("选模型").small())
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
                });
                ui.separator();
                ui.label(
                    RichText::new(lang.pick(
                        "AI 分层方式（本机 Go/Python 引擎）",
                        "AI Layering Method (local Go/Python)",
                    ))
                    .size(11.5)
                    .color(theme::TEXT_MUTED),
                );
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
                        .color(theme::TEXT_MUTED),
                );
                if ui
                    .add_enabled(
                        !busy && studio.image.is_some(),
                        theme::accent_outline_button(lang.pick(
                            "运行 AI 分层",
                            "Run AI Layering",
                        ))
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
                if ui
                    .add_enabled(
                        !busy && (studio.image.is_some() || studio.segmentation.is_some()),
                        egui::Button::new(lang.pick(
                            "检测尺寸与透明边缘",
                            "Inspect Size & Alpha",
                        ))
                        .min_size(egui::vec2(ui.available_width(), 24.0)),
                    )
                    .clicked()
                {
                    run_image_check = true;
                }
                if let Some(report) = &studio.image_check {
                    ui.label(
                        RichText::new(report)
                            .size(10.5)
                            .color(theme::TEXT_MUTED),
                    );
                }
            });

            ui.add_space(8.0);
            let total = studio
                .segmentation
                .as_ref()
                .map_or(0, |doc| doc.layers.len());
            ui.horizontal(|ui| {
                ui.label(RichText::new("图层").size(13.5).strong());
                theme::badge(
                    ui,
                    &format!("{total}"),
                    theme::ACCENT_LAVENDER,
                    theme::ACCENT_LAVENDER_BG,
                );
                if total > 0 {
                    ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                        if ui
                            .add_enabled(!busy, egui::Button::new("全隐").small())
                            .clicked()
                        {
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
                    .hint_text("搜索图层名称…")
                    .desired_width(f32::INFINITY),
            );
            ui.add_space(4.0);

            if let Some(result) = studio.segmentation.clone() {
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
                let mut toggle_idx: Option<usize> = None;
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
                                let grp = crate::layer_ir::match_slot(&layer.name)
                                    .map_or("custom", |s| s.group);
                                matches_group(grp)
                            })
                            .map(|(i, l)| (i, l, crate::layer_ir::match_slot(&l.name)))
                            .collect();
                        if items.is_empty() {
                            continue;
                        }
                        let header = format!("{} ({})", lang.pick(zh, en), items.len());
                        egui::CollapsingHeader::new(RichText::new(header).size(12.0).strong())
                            .default_open(true)
                            .show(ui, |ui| {
                                for (index, layer, slot) in items {
                                    let selected = studio.selected_layer == Some(index);
                                    let row_bg = if selected {
                                        theme::ACCENT_LAVENDER_BG
                                    } else {
                                        Color32::TRANSPARENT
                                    };
                                    egui::Frame::new()
                                        .fill(row_bg)
                                        .corner_radius(CornerRadius::same(6))
                                        .inner_margin(Margin::symmetric(6, 3))
                                        .show(ui, |ui| {
                                            ui.horizontal(|ui| {
                                                let eye_label = if layer.visible { "显" } else { "隐" };
                                                let eye_color = if layer.visible {
                                                    theme::STATUS_OK
                                                } else {
                                                    theme::TEXT_MUTED
                                                };
                                                if ui
                                                    .add_enabled(
                                                        !busy,
                                                        egui::Button::new(
                                                            RichText::new(eye_label)
                                                                .size(10.5)
                                                                .color(eye_color),
                                                        )
                                                        .small()
                                                        .min_size(egui::vec2(24.0, 20.0)),
                                                    )
                                                    .on_hover_text("切换此层显隐")
                                                    .clicked()
                                                {
                                                    toggle_idx = Some(index);
                                                }
                                                let name_color = if layer.visible {
                                                    theme::TEXT_PRIMARY
                                                } else {
                                                    theme::TEXT_MUTED
                                                };
                                                if ui
                                                    .selectable_label(
                                                        selected,
                                                        RichText::new(&layer.name).color(name_color),
                                                    )
                                                    .clicked()
                                                {
                                                    select_idx = Some(index);
                                                }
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
                                                                    .color(theme::TEXT_MUTED),
                                                            );
                                                        }
                                                        if slot.is_some_and(|s| s.is_hidden_part) {
                                                            theme::badge(
                                                                ui,
                                                                lang.pick("隐藏件", "Hid"),
                                                                theme::STATUS_WARN,
                                                                Color32::from_rgb(56, 42, 24),
                                                            );
                                                        }
                                                    },
                                                );
                                            });
                                        });
                                }
                            });
                    }
                });
                drop(result);
                if let Some(idx) = toggle_idx {
                    studio.edit_stack(|layers| {
                        if let Some(l) = layers.get_mut(idx) {
                            l.visible = !l.visible;
                        }
                    });
                } else if let Some(idx) = select_idx {
                    studio.show_source = false;
                    studio.select_layer(ctx, Some(idx));
                }
            } else {
                ui.add_space(12.0);
                ui.label(
                    RichText::new("尚未加载图层。点击画布上方「自动分层」或导入 PSD / PNG 目录。")
                        .size(12.0)
                        .color(theme::TEXT_MUTED),
                );
            }
        });

    // Right Panel: History + Layer Inspector + Export Quick Actions
    let mut save_production = false;
    let mut open_retouch = false;
    egui::SidePanel::right("properties")
        .default_width(236.0)
        .frame(panel_frame)
        .show(ctx, |ui| {
            if let Some(context) = &studio.production_work {
                ui.add_space(4.0);
                theme::card_frame().show(ui, |ui| {
                    ui.horizontal(|ui| {
                        theme::badge(
                            ui,
                            "生产副本",
                            theme::ACCENT_CORAL,
                            Color32::from_rgb(58, 30, 52),
                        );
                    });
                    ui.label(
                        RichText::new(format!("任务 {}", context.job_id))
                            .size(10.5)
                            .color(theme::TEXT_MUTED),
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
            ui.label(RichText::new("图层属性").size(13.5).strong());
            ui.horizontal(|ui| {
                if ui
                    .add_enabled(
                        !busy && !studio.undo.is_empty(),
                        egui::Button::new(format!("撤销 ({})", studio.undo.len())),
                    )
                    .on_hover_text("Ctrl+Z")
                    .clicked()
                {
                    studio.restore_stack(true);
                }
                if ui
                    .add_enabled(
                        !busy && !studio.redo.is_empty(),
                        egui::Button::new(format!("重做 ({})", studio.redo.len())),
                    )
                    .on_hover_text("Ctrl+Shift+Z / Ctrl+Y")
                    .clicked()
                {
                    studio.restore_stack(false);
                }
            });
            ui.add_space(6.0);

            if let (Some(index), Some(doc)) = (studio.selected_layer, &studio.segmentation)
                && index < doc.layers.len()
            {
                let layer = &doc.layers[index];
                let count = doc.layers.len();
                let (mut visible, mut opacity) = (layer.visible, layer.opacity);
                let name = layer.name.clone();
                let can_merge = index > 0 && visible && doc.layers[index - 1].visible;

                theme::card_frame().show(ui, |ui| {
                    ui.add_enabled_ui(!busy, |ui| {
                        ui.label(RichText::new("名称").size(11.5).color(theme::TEXT_MUTED));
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
                        if ui.checkbox(&mut visible, "在合成中显示").changed() {
                            studio.edit_stack(|layers| {
                                if let Some(l) = layers.get_mut(index) {
                                    l.visible = visible;
                                }
                            });
                        }
                        let pct = (f32::from(opacity) / 255.0 * 100.0).round() as u8;
                        ui.label(
                            RichText::new(format!("不透明度：{pct}% ({opacity}/255)"))
                                .size(11.5)
                                .color(theme::TEXT_MUTED),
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
                        ui.add_space(4.0);
                        ui.horizontal(|ui| {
                            let up = ui
                                .add_enabled(index + 1 < count, egui::Button::new("↑ 上移"))
                                .clicked();
                            let down = ui
                                .add_enabled(index > 0, egui::Button::new("↓ 下移"))
                                .clicked();
                            if up || down {
                                let target = if up { index + 1 } else { index - 1 };
                                studio.edit_stack(|layers| layers.swap(index, target));
                                studio.selected_layer = Some(target);
                            }
                        });
                        if ui
                            .add_enabled(
                                can_merge && studio.selected_layer == Some(index),
                                egui::Button::new("向下合并可见层")
                                    .min_size(egui::vec2(ui.available_width(), 26.0)),
                            )
                            .on_disabled_hover_text("需保证当前层与下一层均可见")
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
                        }
                        ui.horizontal(|ui| {
                            let half_w = (ui.available_width() - 8.0) * 0.5;
                            if ui
                                .add_enabled(
                                    count < 128,
                                    egui::Button::new("复制图层").min_size(egui::vec2(half_w, 26.0)),
                                )
                                .clicked()
                            {
                                studio.edit_stack(|layers| {
                                    if let Some(mut dup) = layers.get(index).cloned() {
                                        dup.name = format!("{}_副本", dup.name);
                                        layers.insert(index + 1, dup);
                                    }
                                });
                                studio.selected_layer = Some(index + 1);
                            }
                            if ui
                                .add_enabled(
                                    count > 1,
                                    egui::Button::new(
                                        RichText::new("删除图层").color(theme::STATUS_ERR),
                                    )
                                    .min_size(egui::vec2(half_w, 26.0)),
                                )
                                .on_disabled_hover_text("至少保留一个图层")
                                .clicked()
                            {
                                studio.edit_stack(|layers| {
                                    if index < layers.len() {
                                        layers.remove(index);
                                    }
                                });
                                studio.selected_layer = Some(index.min(count.saturating_sub(2)));
                            }
                        });
                        if ui
                            .add_enabled(
                                !busy,
                                theme::accent_outline_button(lang.pick(
                                    "AI 选区 / 局部补画",
                                    "AI Select / Inpaint",
                                ))
                                .min_size(egui::vec2(ui.available_width(), 28.0)),
                            )
                            .on_hover_text("点选/框选 AI 精细选区，或刷选蒙版生成局部补画候选")
                            .clicked()
                        {
                            open_retouch = true;
                        }
                    });
                });
            } else {
                theme::card_frame().show(ui, |ui| {
                    ui.label(
                        RichText::new("在左侧选择一个图层，可改名、调透明度、排序或向下合并。")
                            .size(11.5)
                            .color(theme::TEXT_MUTED),
                    );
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
                            theme::STATUS_WARN
                        } else {
                            theme::TEXT_MUTED
                        };
                        ui.label(RichText::new(line).size(10.5).color(color));
                    }
                });
            }

            ui.add_space(8.0);
            theme::card_frame().show(ui, |ui| {
                ui.collapsing(
                    RichText::new(lang.pick("AI 立绘生成（可选）", "AI Character Generation"))
                        .size(12.5)
                        .strong(),
                    |ui| {
                        if let Some(product) = studio.generation.show(ui, port, busy) {
                            studio.open_generated(ctx, product);
                        }
                    },
                );
            });

            ui.add_space(8.0);
            theme::card_frame().show(ui, |ui| {
                ui.label(
                    RichText::new(lang.pick("导出与交付", "Export & Delivery"))
                        .size(12.5)
                        .strong(),
                );
                ui.add_space(4.0);
                let has_layers = studio.segmentation.is_some();
                if ui
                    .add_enabled(
                        !busy && has_layers,
                        theme::primary_button(lang.pick("导出分层 PSD（RLE）", "Export RLE PSD"))
                            .min_size(egui::vec2(ui.available_width(), 30.0)),
                    )
                    .clicked()
                {
                    studio.choose_path(ctx, PathAction::ExportPsd);
                }
                if ui
                    .add_enabled(
                        !busy && has_layers,
                        theme::accent_outline_button(lang.pick(
                            "导出 LayerIR + 绑定清单",
                            "Export LayerIR + Manifest",
                        ))
                        .min_size(egui::vec2(ui.available_width(), 28.0)),
                    )
                    .on_hover_text("写出并通过校验 layer_ir.json + rig_manifest.json（半自动 Cubism 5.3 清单）")
                    .clicked()
                {
                    studio.export_layer_ir_and_manifest();
                }
                if ui
                    .add_enabled(
                        !busy && has_layers,
                        egui::Button::new(lang.pick("导出完整模型包", "Export Model Pack"))
                            .min_size(egui::vec2(ui.available_width(), 28.0)),
                    )
                    .clicked()
                {
                    studio.choose_path(ctx, PathAction::ExportModelPack);
                }
                ui.add_space(4.0);
                if ui
                    .add(
                        theme::accent_outline_button(lang.pick("下一步：绑定与网格 →", "Next: Rigging →"))
                            .min_size(egui::vec2(ui.available_width(), 30.0)),
                    )
                    .clicked()
                {
                    studio.stage = Stage::Rig;
                }
            });
        });

    // Center Viewport with Floating Canvas Toolbar (Manual Paint + Auto-Segment + Zoom)
    egui::CentralPanel::default()
        .frame(egui::Frame::new().fill(theme::BG_CANVAS).inner_margin(Margin::same(10)))
        .show(ctx, |ui| {
            egui::Frame::new()
                .fill(theme::BG_CARD)
                .stroke(Stroke::new(1.0_f32, theme::BORDER_SUBTLE))
                .corner_radius(CornerRadius::same(8))
                .inner_margin(Margin::symmetric(10, 5))
                .show(ui, |ui| {
                    ui.horizontal_wrapped(|ui| {
                        ui.checkbox(&mut studio.checkerboard, lang.pick("棋盘", "Grid"));
                        ui.separator();
                        if ui.small_button("－").clicked() {
                            studio.zoom = (studio.zoom / 1.25).clamp(0.25, 4.0);
                        }
                        ui.add(
                            egui::Slider::new(&mut studio.zoom, 0.25..=4.0)
                                .logarithmic(true)
                                .custom_formatter(|zoom, _| format!("{:.0}%", zoom * 100.0)),
                        );
                        if ui.small_button("＋").clicked() {
                            studio.zoom = (studio.zoom * 1.25).clamp(0.25, 4.0);
                        }
                        if ui
                            .small_button(lang.pick("适应", "Fit"))
                            .on_hover_text("Ctrl+0")
                            .clicked()
                        {
                            studio.zoom = 1.0;
                        }
                        ui.separator();
                        let in_paint = studio.paint.is_some();
                        if ui
                            .add_enabled(
                                !busy && studio.image.is_some(),
                                egui::Button::new(if in_paint {
                                    lang.pick("退出手绘", "Exit Paint")
                                } else {
                                    lang.pick("手绘精修", "Paint Edit")
                                }),
                            )
                            .on_disabled_hover_text(lang.pick("请先打开一张立绘", "Open an illustration first"))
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
                            .add_enabled(can_segment, theme::primary_button(seg_label))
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
                                egui::Button::new(lang.pick("导入外部模型", "Import Model")),
                            )
                            .clicked()
                        {
                            studio.choose_path(ctx, PathAction::ImportModelPack);
                        }
                    });
                });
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
            let zoom = studio.zoom;
            let checkerboard = studio.checkerboard;
            let available = ui.available_size();
            let Some(texture) = studio.preview(ctx) else {
                draw_empty_canvas(studio, ctx, ui, busy);
                return;
            };
            let original = texture.size_vec2();
            let fitted = (available.x / original.x).min(available.y / original.y);
            let size = original * fitted.max(0.01) * zoom;
            let area = available.max(size);
            egui::ScrollArea::both()
                .auto_shrink([false; 2])
                .show(ui, |ui| {
                    let (rect, _) = ui.allocate_exact_size(area, egui::Sense::hover());
                    let image_rect = egui::Rect::from_center_size(rect.center(), size);
                    let painter = ui
                        .painter()
                        .with_clip_rect(ui.clip_rect().intersect(image_rect));
                    if checkerboard {
                        theme::draw_checkerboard(&painter, image_rect, 12.0);
                    }
                    painter.image(
                        texture.id(),
                        image_rect,
                        egui::Rect::from_min_max(egui::Pos2::ZERO, egui::pos2(1.0, 1.0)),
                        Color32::WHITE,
                    );
                });
        });
    if save_production {
        studio.start_production_adopt(ctx, port);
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
                    .fill(theme::BG_CARD)
                    .stroke(Stroke::new(1.0_f32, theme::BORDER_SUBTLE))
                    .corner_radius(CornerRadius::same(14))
                    .inner_margin(Margin::symmetric(28, 24))
                    .show(ui, |ui| {
                        ui.set_width((card_w - 56.0).max(200.0));
                        ui.vertical_centered(|ui| {
                            let (title, hint) = match studio.stage {
                                Stage::Create => (
                                    "从一张立绘开始创作",
                                    "支持 PNG / JPEG / WebP，或在右侧面板调用生图任务中心。",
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
                            ui.label(RichText::new(hint).size(12.5).color(theme::TEXT_MUTED));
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
    let lang = studio.settings.lang;
    let mut visible = studio.compliance_open;
    egui::Window::new(lang.pick("设置 · 合规 · 诊断 · 兼容接口", "Settings · Compliance · Diagnostics"))
        .open(&mut visible)
        .collapsible(false)
        .anchor(egui::Align2::CENTER_CENTER, [0.0, 0.0])
        .default_width(660.0)
        .default_height(520.0)
        .vscroll(true)
        .show(ctx, |ui| {
            ui.horizontal_wrapped(|ui| {
                for (tab, zh, en) in [
                    (SettingsTab::Compliance, "许可与隐私红线", "Compliance & Privacy"),
                    (SettingsTab::Diagnostics, "服务诊断", "Diagnostics"),
                    (SettingsTab::Voice, "语音与音频驱动", "Voice & Audio"),
                    (SettingsTab::LegacyApi, "旧版兼容 API（66 项）", "Legacy APIs (66)"),
                ] {
                    ui.selectable_value(&mut studio.settings_tab, tab, lang.pick(zh, en));
                }
            });
            ui.separator();
            ui.add_space(4.0);

            match studio.settings_tab {
                SettingsTab::Compliance => {
                    compliance::draw_compliance_content(
                        ui,
                        lang,
                        &mut studio.settings.consent,
                        settings_dirty,
                    );
                }
                SettingsTab::Diagnostics => {
                    studio.diagnostics.draw_diagnostics_inline(
                        ui,
                        ctx,
                        port,
                        &studio.runtime,
                        &mut studio.env_probe,
                    );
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
                                "以下为旧版 Go :8080 全量兼容调试入口，日常创作无需打开：",
                                "Legacy Go :8080 compatibility debug endpoints:",
                            ))
                            .size(11.5)
                            .color(theme::TEXT_MUTED),
                        );
                        ui.add_space(6.0);
                        for group in [
                            "项目与作品",
                            "角色与创作",
                            "素材与分层",
                            "建模与交付",
                            "面捕与对话",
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
    let lang = studio.settings.lang;
    let has_layers = studio.segmentation.is_some();
    let mut visible = studio.export_open;
    let mut close_now = false;
    egui::Window::new(lang.pick("导出与模型包交付", "Export & Model Pack Delivery"))
        .open(&mut visible)
        .collapsible(false)
        .anchor(egui::Align2::CENTER_CENTER, [0.0, 0.0])
        .default_width(480.0)
        .show(ctx, |ui| {
            theme::card_frame().show(ui, |ui| {
                ui.label(
                    RichText::new(lang.pick(
                        "导出标准资产以导入 Cubism 5.3、VTube Studio 或其他软件：",
                        "Export standard assets for Cubism 5.3, VTube Studio, or external tools:",
                    ))
                    .size(12.0)
                    .color(theme::TEXT_SECONDARY),
                );
                ui.add_space(8.0);
                if ui
                    .add_enabled(
                        !busy && has_layers,
                        theme::primary_button(lang.pick(
                            "一键导出完整模型包（RLE PSD + LayerIR + 清单 + PNG）",
                            "Export Full Model Pack (RLE PSD + LayerIR + Manifest + PNG)",
                        ))
                        .min_size(egui::vec2(ui.available_width(), 34.0)),
                    )
                    .clicked()
                {
                    studio.choose_path(ctx, PathAction::ExportModelPack);
                    close_now = true;
                }
                ui.add_space(4.0);
                if ui
                    .add_enabled(
                        !busy && has_layers,
                        theme::accent_outline_button(lang.pick(
                            "导出分层 PSD（无损 PackBits RLE）",
                            "Export Layered PSD (Lossless RLE)",
                        ))
                        .min_size(egui::vec2(ui.available_width(), 30.0)),
                    )
                    .clicked()
                {
                    studio.choose_path(ctx, PathAction::ExportPsd);
                    close_now = true;
                }
                if ui
                    .add_enabled(
                        !busy && has_layers,
                        egui::Button::new(lang.pick(
                            "导出 LayerIR v1 + 半自动 Cubism 绑定清单",
                            "Export LayerIR v1 + Semi-Auto Cubism Manifest",
                        ))
                        .min_size(egui::vec2(ui.available_width(), 28.0)),
                    )
                    .clicked()
                {
                    studio.export_layer_ir_and_manifest();
                    close_now = true;
                }
                if ui
                    .add_enabled(
                        !busy && has_layers,
                        egui::Button::new(lang.pick("导出 PNG 图层包", "Export PNG Layer Pack"))
                            .min_size(egui::vec2(ui.available_width(), 28.0)),
                    )
                    .clicked()
                {
                    studio.choose_path(ctx, PathAction::Export);
                    close_now = true;
                }
                if ui
                    .add_enabled(
                        !busy && (studio.image.is_some() || has_layers),
                        egui::Button::new(lang.pick("另存本地项目快照（project.json）", "Save Project Snapshot"))
                            .min_size(egui::vec2(ui.available_width(), 28.0)),
                    )
                    .clicked()
                {
                    studio.choose_path(ctx, PathAction::SaveProject);
                    close_now = true;
                }
            });
        });
    studio.export_open = visible && !close_now;
}
