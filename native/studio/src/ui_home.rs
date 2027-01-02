use eframe::egui::{self, Color32, CornerRadius, Margin, RichText, Stroke};

use crate::{PathAction, Stage, Studio, desktop_probe::EnvProbe, theme};

pub fn draw(studio: &mut Studio, ctx: &egui::Context, busy: bool) {
    let mascot = studio.mascot.clone();
    let frame = egui::Frame::new().fill(theme::bg_canvas());

    egui::CentralPanel::default().frame(frame).show(ctx, |ui| {
        let canvas = ui.max_rect();

        // Right-anchored mascot: seamless full-bleed blend in Dark Mode, crisp rounded showcase card in Light Mode.
        if let Some(mascot) = &mascot {
            let size = mascot.size_vec2();
            if theme::is_dark() {
                let scale = (canvas.height() / size.y).min(canvas.width() / size.x);
                let draw_size = size * scale;
                let right_x = canvas.right() - draw_size.x * 0.96;
                let top_y = canvas.center().y - draw_size.y * 0.5;
                let artwork = egui::Rect::from_min_size(egui::pos2(right_x, top_y), draw_size);
                ui.painter().image(
                    mascot.id(),
                    artwork,
                    egui::Rect::from_min_max(egui::Pos2::ZERO, egui::pos2(1.0, 1.0)),
                    Color32::WHITE,
                );
                let scrim_w = (canvas.width() * 0.52).clamp(380.0, 560.0);
                let scrim_rect = egui::Rect::from_min_size(
                    canvas.min,
                    egui::vec2(scrim_w, canvas.height()),
                );
                let steps = 16;
                for i in 0..steps {
                    let t0 = i as f32 / steps as f32;
                    let t1 = (i + 1) as f32 / steps as f32;
                    let alpha = if t0 < 0.72 {
                        238
                    } else {
                        let u = (t0 - 0.72) / 0.28;
                        ((1.0 - u) * 238.0).clamp(0.0, 238.0) as u8
                    };
                    let strip = egui::Rect::from_min_max(
                        egui::pos2(scrim_rect.left() + scrim_rect.width() * t0, scrim_rect.top()),
                        egui::pos2(scrim_rect.left() + scrim_rect.width() * t1, scrim_rect.bottom()),
                    );
                    ui.painter().rect_filled(strip, 0.0, theme::scrim_color(alpha));
                }
            } else {
                let avail_w = (canvas.width() - 520.0).max(240.0);
                let pad_y = 28.0;
                let card_h = (canvas.height() - pad_y * 2.0).max(260.0);
                let scale = (card_h / size.y).min((avail_w - 36.0) / size.x);
                let draw_size = size * scale;
                let card_rect = egui::Rect::from_min_size(
                    egui::pos2(canvas.right() - draw_size.x - 36.0, canvas.center().y - draw_size.y * 0.5),
                    draw_size,
                );
                ui.painter().rect(
                    card_rect.expand(4.0),
                    CornerRadius::same(18),
                    Color32::from_rgb(19, 18, 40),
                    Stroke::new(1.5_f32, theme::border_strong()),
                    egui::StrokeKind::Outside,
                );
                ui.painter().rect_filled(card_rect, CornerRadius::same(14), Color32::from_rgb(19, 18, 40));
                ui.painter().image(
                    mascot.id(),
                    card_rect.shrink(6.0),
                    egui::Rect::from_min_max(egui::Pos2::ZERO, egui::pos2(1.0, 1.0)),
                    Color32::WHITE,
                );
            }
        }

        let left_margin = if canvas.width() >= 1040.0 { 52.0 } else { 28.0 };
        let panel_w = (canvas.width() - left_margin * 2.0).clamp(340.0, 448.0);
        let top_pad = ((canvas.height() - 560.0) * 0.42).max(20.0);

        let hero_rect = egui::Rect::from_min_size(
            egui::pos2(canvas.left() + left_margin, canvas.top() + top_pad),
            egui::vec2(panel_w, (canvas.height() - top_pad - 20.0).max(240.0)),
        );

        ui.scope_builder(egui::UiBuilder::new().max_rect(hero_rect), |ui| {
            egui::ScrollArea::vertical()
                .auto_shrink([false, true])
                .show(ui, |ui| {
                    ui.horizontal(|ui| {
                        theme::badge(
                            ui,
                            "NATIVE WORKBENCH",
                            theme::accent_coral(),
                            theme::badge_coral_bg(),
                        );
                        theme::badge(
                            ui,
                            "LIVE2D",
                            theme::accent_lavender(),
                            theme::accent_lavender_bg(),
                        );
                    });
                    ui.add_space(10.0);
                    ui.label(
                        RichText::new("Pygmalion Studio")
                            .size(34.0)
                            .strong()
                            .color(theme::text_primary()),
                    );
                    ui.add_space(4.0);
                    ui.label(
                        RichText::new("立绘编辑、本地 ONNX 分层、绑定、动画与无损 RLE PSD 交付")
                            .size(13.0)
                            .color(theme::text_secondary()),
                    );
                    ui.add_space(12.0);

                    // Interactive 6-stage quick-jump workflow strip
                    ui.horizontal_wrapped(|ui| {
                        ui.spacing_mut().item_spacing.x = 4.0;
                        for (i, (stage, zh, en)) in Stage::ALL.iter().enumerate() {
                            if i > 0 {
                                ui.label(RichText::new("›").size(11.0).color(theme::text_muted()));
                            }
                            let label = format!("{} {}", i + 1, studio.settings.lang.pick(zh, en));
                            if ui
                                .add(
                                    egui::Button::new(
                                        RichText::new(label)
                                            .size(11.5)
                                            .color(theme::text_secondary()),
                                    )
                                    .frame(false),
                                )
                                .on_hover_text(format!("Ctrl+{} · 直接进入该工作区", i + 1))
                                .clicked()
                            {
                                studio.home = false;
                                studio.stage = *stage;
                            }
                        }
                    });
                    ui.add_space(16.0);

                    // Primary actions
                    let btn_w = (panel_w - 10.0) * 0.5;
                    ui.horizontal(|ui| {
                        ui.spacing_mut().item_spacing.x = 10.0;
                        if ui
                            .add_enabled(
                                !busy,
                                theme::primary_btn("打开立绘", !busy).min_size(egui::vec2(btn_w, 42.0)),
                            )
                            .on_hover_text("Ctrl+O · 支持 PNG / JPEG / WebP，也可直接拖入窗口")
                            .clicked()
                        {
                            studio.home = false;
                            studio.choose_path(ctx, PathAction::Image);
                        }
                        if ui
                            .add_enabled(
                                !busy,
                                theme::outline_btn("作品与角色库", !busy)
                                    .min_size(egui::vec2(btn_w, 42.0)),
                            )
                            .on_hover_text("统一浏览作品、角色资产与回收站")
                            .clicked()
                        {
                            let port = studio.compatibility.port();
                            studio.library_hub.open_tab(
                                crate::library_hub::LibraryTab::Works,
                                ctx,
                                port,
                            );
                        }
                    });
                    ui.add_space(12.0);

                    if let Some(recovery) = studio.recovery_file.clone() {
                        if ui.add_enabled(!busy, theme::outline_btn("恢复最近自动保存的工程", !busy))
                            .on_hover_text("恢复副本每两分钟保存，原有手动保存保持完整")
                            .clicked()
                        {
                            studio.apply_path(ctx, PathAction::OpenProject, recovery);
                        }
                        ui.add_space(8.0);
                    }

                    // Secondary import & resume card
                    theme::elevated_card_frame(theme::card_tint(234))
                        .show(ui, |ui| {
                            ui.horizontal(|ui| {
                                ui.label(
                                    RichText::new("导入与恢复")
                                        .size(12.5)
                                        .strong()
                                        .color(theme::text_secondary()),
                                );
                                ui.with_layout(
                                    egui::Layout::right_to_left(egui::Align::Center),
                                    |ui| {
                                        if ui
                                            .small_button("⌘ 命令面板 (Ctrl+K)")
                                            .on_hover_text("快速搜索并执行所有模式、文件与视图操作")
                                            .clicked()
                                        {
                                            studio.command_palette.open();
                                        }
                                    },
                                );
                            });
                            ui.add_space(6.0);
                            let inner_w = (ui.available_width() - 8.0) * 0.5;
                            let items = [
                                ("打开本地项目", PathAction::OpenProject),
                                ("打开已保存图层", PathAction::Reopen),
                                ("导入 PSD", PathAction::ImportPsd),
                                ("导入 PNG 目录", PathAction::ImportPng),
                            ];
                            for row in items.chunks(2) {
                                ui.horizontal(|ui| {
                                    ui.spacing_mut().item_spacing.x = 8.0;
                                    for &(label, action) in row {
                                        if ui
                                            .add_enabled(
                                                !busy,
                                                egui::Button::new(label)
                                                    .min_size(egui::vec2(inner_w, 34.0)),
                                            )
                                            .clicked()
                                        {
                                            studio.home = false;
                                            studio.choose_path(ctx, action);
                                        }
                                    }
                                });
                            }
                            ui.add_space(4.0);
                            ui.label(
                                RichText::new(
                                    "提示：可将立绘 PNG、PSD、.motion3.json 或模型 ZIP 直接拖放至窗口任意位置导入",
                                )
                                .size(10.5)
                                .color(theme::text_muted()),
                            );
                        });

                    ui.add_space(12.0);

                    // Recent projects or onboarding guide
                    theme::elevated_card_frame(theme::card_tint(228))
                        .show(ui, |ui| {
                            ui.horizontal(|ui| {
                                ui.label(
                                    RichText::new("最近打开")
                                        .size(12.5)
                                        .strong()
                                        .color(theme::text_secondary()),
                                );
                                if !studio.recent.is_empty() {
                                    ui.with_layout(
                                        egui::Layout::right_to_left(egui::Align::Center),
                                        |ui| {
                                            ui.label(
                                                RichText::new(format!("{} 项", studio.recent.len()))
                                                    .size(11.0)
                                                    .color(theme::text_muted()),
                                            );
                                        },
                                    );
                                }
                            });
                            ui.add_space(4.0);
                            if studio.recent.is_empty() {
                                ui.label(
                                    RichText::new(
                                        "暂无最近记录。你可以直接打开一张立绘开始创作，或导入已有的分层 PSD / PNG 目录。",
                                    )
                                    .size(12.0)
                                    .color(theme::text_muted()),
                                );
                            } else {
                                egui::ScrollArea::vertical()
                                    .max_height(136.0)
                                    .show(ui, |ui| {
                                        for entry in studio.recent.clone() {
                                            let exists = entry.path.exists();
                                            let title = entry
                                                .path
                                                .file_name()
                                                .unwrap_or_default()
                                                .to_string_lossy()
                                                .into_owned();
                                            let hover_path = entry.path.display().to_string();
                                            let tag = entry.action.short_tag();
                                            let row_bg = if exists {
                                                theme::bg_elevated()
                                            } else {
                                                theme::status_warn_bg()
                                            };
                                            egui::Frame::new()
                                                .fill(row_bg)
                                                .corner_radius(CornerRadius::same(6))
                                                .inner_margin(Margin::symmetric(8, 5))
                                                .show(ui, |ui| {
                                                    ui.horizontal(|ui| {
                                                        theme::badge(
                                                            ui,
                                                            tag,
                                                            theme::accent_lavender(),
                                                            theme::accent_lavender_bg(),
                                                        );
                                                        let text_color = if exists {
                                                            theme::text_primary()
                                                        } else {
                                                            theme::status_warn()
                                                        };
                                                        let resp = ui
                                                            .add_enabled(
                                                                !busy && exists,
                                                                egui::Button::new(
                                                                    RichText::new(title)
                                                                        .color(text_color),
                                                                )
                                                                .frame(false),
                                                            )
                                                            .on_hover_text(if exists {
                                                                hover_path
                                                            } else {
                                                                format!("文件不存在：{hover_path}")
                                                            });
                                                        if resp.clicked() {
                                                            studio.apply_path(
                                                                ctx,
                                                                entry.action,
                                                                entry.path,
                                                            );
                                                        }
                                                    });
                                                });
                                        }
                                    });
                            }
                        });

                    ui.add_space(12.0);

                    // Honest local environment readiness card
                    let ort_ok = EnvProbe::runtime_found(&studio.runtime);
                    let port = studio.compatibility.port();
                    let api_ok = studio.env_probe.api_online;
                    egui::Frame::new()
                        .fill(theme::card_tint(224))
                        .stroke(Stroke::new(1.0_f32, theme::border_subtle()))
                        .corner_radius(CornerRadius::same(10))
                        .inner_margin(Margin::symmetric(12, 8))
                        .show(ui, |ui| {
                            ui.horizontal_wrapped(|ui| {
                                theme::status_pill(
                                    ui,
                                    Some(ort_ok),
                                    if ort_ok {
                                        "ONNX Runtime 已就绪"
                                    } else {
                                        "ONNX Runtime 未配置"
                                    },
                                );
                                let api_label = match api_ok {
                                    Some(true) => format!("兼容服务 :{port} 在线"),
                                    Some(false) => format!("兼容服务 :{port} 离线"),
                                    None => format!("正在检测 :{port}…"),
                                };
                                theme::status_pill(ui, api_ok, &api_label);
                                if ui
                                    .add(egui::Button::new(
                                        RichText::new("刷新").size(11.0).color(theme::text_muted()),
                                    ))
                                    .clicked()
                                {
                                    studio.env_probe.request_refresh(ctx, port);
                                }
                            });
                        });
                });
        });
    });
}
