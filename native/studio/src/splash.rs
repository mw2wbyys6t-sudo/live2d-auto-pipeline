use eframe::egui::{self, Color32, CornerRadius, FontId, Margin, Pos2, Rect, RichText, Stroke, Vec2};

use crate::{i18n::Lang, theme};

const MIN_SHOW_SECS: f32 = 2.25;
const LEAVE_SECS: f32 = 0.46;
const SKIP_AFTER_SECS: f32 = 0.65;
const ART_BYTES: &[u8] = include_bytes!("../assets/splash.jpg");

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum SplashPhase {
    Starting,
    Ready,
    Leaving,
    Error(String),
    Done,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum SplashAction {
    None,
    RetryCore,
    Dismiss,
}

pub struct SplashScreen {
    phase: SplashPhase,
    elapsed: f32,
    leave_elapsed: f32,
    progress: f32,
    texture: Option<egui::TextureHandle>,
    load_attempted: bool,
    pub preview_hold: bool,
    pub preview_error: bool,
    error_injected: bool,
    milestones: [bool; 4], // [UI/Theme, Assets, Engine/Voices, Core]
}

impl Default for SplashScreen {
    fn default() -> Self {
        Self::new(true, false, false)
    }
}

impl SplashScreen {
    pub fn new(enabled: bool, preview_hold: bool, preview_error: bool) -> Self {
        Self {
            phase: if enabled {
                SplashPhase::Starting
            } else {
                SplashPhase::Done
            },
            elapsed: 0.0,
            leave_elapsed: 0.0,
            progress: 0.06,
            texture: None,
            load_attempted: false,
            preview_hold,
            preview_error,
            error_injected: false,
            milestones: [true, false, false, false],
        }
    }

    pub fn is_done(&self) -> bool {
        matches!(self.phase, SplashPhase::Done)
    }

    pub fn is_blocking(&self) -> bool {
        matches!(
            self.phase,
            SplashPhase::Starting | SplashPhase::Ready | SplashPhase::Error(_)
        )
    }

    pub fn is_leaving(&self) -> bool {
        matches!(self.phase, SplashPhase::Leaving)
    }

    pub fn set_error(&mut self, msg: String) {
        if !matches!(self.phase, SplashPhase::Done | SplashPhase::Leaving) {
            self.phase = SplashPhase::Error(msg);
        }
    }

    pub fn clear_error_and_retry(&mut self) {
        self.phase = SplashPhase::Starting;
        self.elapsed = 0.0;
        self.leave_elapsed = 0.0;
        self.progress = 0.25;
        self.error_injected = false;
        self.milestones[3] = false;
    }

    pub fn dismiss(&mut self) {
        if matches!(
            self.phase,
            SplashPhase::Starting | SplashPhase::Ready | SplashPhase::Error(_)
        ) {
            self.phase = SplashPhase::Leaving;
            self.leave_elapsed = 0.0;
        }
    }

    pub fn ensure_texture(&mut self, ctx: &egui::Context) {
        if self.load_attempted {
            return;
        }
        self.load_attempted = true;
        if let Ok(decoded) = image::load_from_memory(ART_BYTES) {
            let rgba = decoded.into_rgba8();
            let size = [rgba.width() as usize, rgba.height() as usize];
            let tex = ctx.load_texture(
                "studio-splash-art",
                egui::ColorImage::from_rgba_unmultiplied(size, rgba.as_raw()),
                egui::TextureOptions::LINEAR,
            );
            self.texture = Some(tex);
        }
    }

    pub fn tick(
        &mut self,
        dt: f32,
        mascot_ready: bool,
        backend_pending: bool,
    ) {
        if self.is_done() {
            return;
        }
        let step = dt.clamp(0.0, 0.08);
        self.elapsed += step;

        self.milestones[0] = true;
        self.milestones[1] = mascot_ready || self.elapsed >= 0.45;
        self.milestones[2] = self.elapsed >= 0.85;
        self.milestones[3] = !backend_pending && self.elapsed >= 1.15;

        if self.preview_error && !self.error_injected && self.elapsed >= 0.6 {
            self.error_injected = true;
            self.phase = SplashPhase::Error(
                "本机计算侧车未在 30 秒内返回 READY 标记（预览示例：端口被占用或二进制缺失）。".into(),
            );
        }

        let target = if matches!(self.phase, SplashPhase::Error(_)) {
            self.progress.max(0.58)
        } else {
            let done_count = self.milestones.iter().filter(|&&m| m).count() as f32;
            let time_curve = (self.elapsed / MIN_SHOW_SECS).clamp(0.0, 1.0);
            let raw = (done_count / 4.0) * 0.65 + time_curve * 0.35;
            if !backend_pending && self.milestones[1] {
                raw.min(1.0)
            } else {
                raw.min(0.86)
            }
        };
        let speed = if matches!(self.phase, SplashPhase::Ready | SplashPhase::Leaving) {
            8.0
        } else {
            4.2
        };
        self.progress += (target - self.progress) * (step * speed).clamp(0.0, 1.0);
        if target >= 0.999 && self.progress > 0.985 {
            self.progress = 1.0;
        }

        match self.phase {
            SplashPhase::Starting => {
                if self.milestones[1] && !backend_pending && !self.preview_error {
                    self.phase = SplashPhase::Ready;
                }
            }
            SplashPhase::Ready => {
                if !self.preview_hold && self.elapsed >= MIN_SHOW_SECS && self.progress >= 0.98 {
                    self.phase = SplashPhase::Leaving;
                    self.leave_elapsed = 0.0;
                }
            }
            SplashPhase::Leaving => {
                self.leave_elapsed += step;
                if self.leave_elapsed >= LEAVE_SECS {
                    self.phase = SplashPhase::Done;
                }
            }
            SplashPhase::Error(_) | SplashPhase::Done => {}
        }
    }

    /// Draw the splash screen. Returns `SplashAction::RetryCore` or `SplashAction::Dismiss`
    /// when the user clicks an error-state recovery action.
    pub fn show(
        &mut self,
        ctx: &egui::Context,
        lang: Lang,
        mascot_ready: bool,
        backend_pending: bool,
        backend_managed: bool,
    ) -> SplashAction {
        if self.is_done() {
            return SplashAction::None;
        }
        self.ensure_texture(ctx);
        let dt = ctx.input(|i| i.stable_dt);
        self.tick(dt, mascot_ready, backend_pending);
        if self.is_done() {
            return SplashAction::None;
        }

        ctx.request_repaint();

        // Allow skipping early with click or keyboard once the hero has settled.
        if !self.preview_hold
            && matches!(self.phase, SplashPhase::Starting | SplashPhase::Ready)
            && self.elapsed >= SKIP_AFTER_SECS
        {
            let skip_key = ctx.input(|i| {
                i.key_pressed(egui::Key::Escape)
                    || i.key_pressed(egui::Key::Enter)
                    || i.key_pressed(egui::Key::Space)
            });
            let skip_click = ctx.input(|i| i.pointer.any_pressed());
            if skip_key || skip_click {
                self.dismiss();
            }
        }

        let fade = match self.phase {
            SplashPhase::Leaving => {
                let t = (self.leave_elapsed / LEAVE_SECS).clamp(0.0, 1.0);
                // Cubic ease-out fade
                let inv = 1.0 - t;
                inv * inv * inv
            }
            _ => 1.0,
        };
        let mut action = SplashAction::None;
        let is_error = matches!(self.phase, SplashPhase::Error(_));
        let err_text = match &self.phase {
            SplashPhase::Error(msg) => Some(msg.clone()),
            _ => None,
        };

        if self.is_leaving() {
            let screen = ctx.content_rect();
            egui::Area::new(egui::Id::new("studio-splash-fade"))
                .order(egui::Order::Foreground)
                .interactable(false)
                .fixed_pos(screen.min)
                .show(ctx, |ui| {
                    let zoom = 1.0 + (1.0 - fade) * 0.025;
                    self.paint_scene(
                        ui,
                        screen,
                        lang,
                        fade,
                        zoom,
                        backend_managed,
                        backend_pending,
                        is_error,
                        err_text.as_deref(),
                        &mut action,
                    );
                });
        } else {
            let bg = if theme::is_dark() {
                Color32::from_rgb(20, 18, 39)
            } else {
                theme::bg_canvas()
            };
            egui::CentralPanel::default()
                .frame(egui::Frame::new().fill(bg))
                .show(ctx, |ui| {
                    let screen = ui.max_rect();
                    let breathe = 1.0 + 0.016 * (self.elapsed * 0.52).sin();
                    self.paint_scene(
                        ui,
                        screen,
                        lang,
                        fade,
                        breathe,
                        backend_managed,
                        backend_pending,
                        is_error,
                        err_text.as_deref(),
                        &mut action,
                    );
                });
        }

        action
    }

    #[allow(clippy::too_many_arguments)]
    fn paint_scene(
        &self,
        ui: &mut egui::Ui,
        screen: Rect,
        lang: Lang,
        alpha: f32,
        zoom: f32,
        backend_managed: bool,
        backend_pending: bool,
        is_error: bool,
        err_text: Option<&str>,
        action: &mut SplashAction,
    ) {
        let dark = theme::is_dark();
        let painter = ui.painter();
        let mul = |c: Color32, a: f32| -> Color32 {
            let na = ((c.a() as f32) * a.clamp(0.0, 1.0)).round() as u8;
            Color32::from_rgba_unmultiplied(c.r(), c.g(), c.b(), na)
        };

        // 1. Base backdrop
        let base_bg = if dark {
            Color32::from_rgb(20, 18, 39)
        } else {
            theme::bg_canvas()
        };
        painter.rect_filled(screen, 0.0, mul(base_bg, alpha));

        // 2. Key artwork (full-bleed cinema in Dark Mode; framed showcase card in Light Mode)
        let focal = if dark {
            egui::pos2(screen.left() + screen.width() * 0.72, screen.top() + screen.height() * 0.45)
        } else {
            egui::pos2(screen.left() + screen.width() * 0.71, screen.center().y)
        };

        if let Some(tex) = &self.texture {
            if dark {
                let ts = tex.size_vec2();
                let cover = (screen.width() / ts.x).max(screen.height() / ts.y) * zoom;
                let draw_sz = ts * cover;
                let art_rect = Rect::from_center_size(
                    egui::pos2(screen.left() + screen.width() * 0.54, screen.center().y),
                    draw_sz,
                );
                let tint = Color32::from_rgba_unmultiplied(255, 255, 255, (255.0 * alpha).round() as u8);
                painter.image(
                    tex.id(),
                    art_rect,
                    Rect::from_min_max(Pos2::ZERO, egui::pos2(1.0, 1.0)),
                    tint,
                );

                // Smooth left-side deep-indigo vignette so title & progress stay razor-sharp
                let scrim_w = (screen.width() * 0.58).clamp(420.0, 780.0);
                let steps = 40;
                for i in 0..steps {
                    let t0 = i as f32 / steps as f32;
                    let t1 = (i + 1) as f32 / steps as f32;
                    let strength = if t0 < 0.44 {
                        0.86
                    } else {
                        let u = (t0 - 0.44) / 0.56;
                        // Smooth cubic falloff prevents any visible vertical band
                        let inv = 1.0 - u;
                        0.86 * inv * inv * (1.0 + u)
                    };
                    let strip = Rect::from_min_max(
                        egui::pos2(screen.left() + scrim_w * t0, screen.top()),
                        egui::pos2(screen.left() + scrim_w * t1 + 1.0, screen.bottom()),
                    );
                    painter.rect_filled(
                        strip,
                        0.0,
                        mul(Color32::from_rgba_unmultiplied(16, 14, 34, 255), strength * alpha),
                    );
                }

                // Subtle bottom edge vignette
                let bot_h = 84.0;
                for i in 0..8 {
                    let t0 = i as f32 / 8.0;
                    let t1 = (i + 1) as f32 / 8.0;
                    let strip = Rect::from_min_max(
                        egui::pos2(screen.left(), screen.bottom() - bot_h * (1.0 - t0)),
                        egui::pos2(screen.right(), screen.bottom() - bot_h * (1.0 - t1) + 1.0),
                    );
                    painter.rect_filled(
                        strip,
                        0.0,
                        mul(Color32::from_rgba_unmultiplied(14, 12, 30, 255), t0 * 0.55 * alpha),
                    );
                }
            } else {
                // Light mode: crisp rounded showcase card with layered glow shadow
                let avail_w = (screen.width() * 0.54).clamp(320.0, 740.0);
                let avail_h = (screen.height() - 96.0).clamp(260.0, 560.0);
                let ts = tex.size_vec2();
                let scale = (avail_w / ts.x).min(avail_h / ts.y);
                let card_sz = ts * scale;
                let card_center = egui::pos2(screen.right() - card_sz.x * 0.5 - 48.0, screen.center().y);
                let card_rect = Rect::from_center_size(card_center, card_sz);
                // Soft pastel outer glow
                for (expand, a) in [(18.0, 0.08), (10.0, 0.14), (4.0, 0.22)] {
                    painter.rect_filled(
                        card_rect.expand(expand),
                        CornerRadius::same(22),
                        mul(theme::accent_lavender(), a * alpha),
                    );
                }
                painter.rect(
                    card_rect.expand(2.0),
                    CornerRadius::same(18),
                    mul(Color32::from_rgb(20, 18, 39), alpha),
                    Stroke::new(1.5_f32, mul(theme::border_strong(), alpha)),
                    egui::StrokeKind::Outside,
                );
                let uv_pad = (1.0 - 1.0 / zoom.max(1.0)) * 0.5;
                let tint = Color32::from_rgba_unmultiplied(255, 255, 255, (255.0 * alpha).round() as u8);
                painter.image(
                    tex.id(),
                    card_rect.shrink(3.0),
                    Rect::from_min_max(
                        egui::pos2(uv_pad, uv_pad),
                        egui::pos2(1.0 - uv_pad, 1.0 - uv_pad),
                    ),
                    tint,
                );
            }
        }

        // 3. Subtle ambient breathing aurora rings & rotating orbital arcs (Live2D motif)
        let halo_base = if is_error {
            theme::status_err()
        } else {
            theme::accent_lavender()
        };
        let pulse = 0.5 + 0.5 * (self.elapsed * 1.4).sin();
        painter.circle_filled(
            focal,
            195.0 + pulse * 14.0,
            mul(halo_base, (if dark { 0.055 } else { 0.04 }) * alpha),
        );
        if dark {
            let orbit_r1 = (screen.height() * 0.34).clamp(150.0, 290.0);
            let orbit_r2 = orbit_r1 + 42.0;
            let a1 = self.elapsed * 0.22;
            let a2 = -self.elapsed * 0.14;
            let arc_col1 = if is_error {
                theme::status_err()
            } else {
                theme::accent_cyan()
            };
            let arc_col2 = if is_error {
                theme::status_warn()
            } else {
                theme::accent_coral()
            };
            draw_orbit_arc(painter, focal, orbit_r1, a1, 1.15, Stroke::new(1.2_f32, mul(arc_col1, 0.28 * alpha)));
            draw_orbit_arc(painter, focal, orbit_r1, a1 + std::f32::consts::PI, 0.85, Stroke::new(1.0_f32, mul(theme::accent_lavender(), 0.24 * alpha)));
            draw_orbit_arc(painter, focal, orbit_r2, a2, 0.9, Stroke::new(1.0_f32, mul(arc_col2, 0.22 * alpha)));
            draw_orbit_arc(painter, focal, orbit_r2, a2 + 2.4, 0.65, Stroke::new(0.8_f32, mul(arc_col1, 0.18 * alpha)));
        }

        // 4. Deterministic drifting luminous motes (zero external RNG)
        for i in 0..22 {
            let fi = i as f32;
            let seed_x = (fi * 0.618_034 + 0.13).fract();
            let seed_y = (fi * 0.381_966 + 0.27).fract();
            let drift = (self.elapsed * (0.018 + (fi * 0.07).fract() * 0.025) + seed_y).fract();
            let mx = screen.left() + (seed_x * 0.94 + 0.03) * screen.width()
                + (self.elapsed * 0.7 + fi * 1.9).sin() * 14.0;
            let my = screen.bottom() - drift * screen.height();
            let twinkle = (0.5 + 0.5 * (self.elapsed * (1.8 + (fi * 0.29).fract() * 1.6) + fi * 2.1).sin()).powf(1.8);
            let r = 1.2 + (fi * 0.41).fract() * 2.0;
            let mote_col = match i % 4 {
                0 => if is_error { theme::status_err() } else { theme::accent_coral() },
                1 => theme::accent_cyan(),
                2 => theme::accent_lavender(),
                _ => Color32::WHITE,
            };
            let mote_a = if dark { 0.72 } else { 0.42 } * twinkle * alpha;
            painter.circle_filled(egui::pos2(mx, my), r * 2.1, mul(mote_col, mote_a * 0.22));
            painter.circle_filled(egui::pos2(mx, my), r, mul(mote_col, mote_a));
        }

        // 5. Left-side crisp Hero Brand Typography + Live Progress Telemetry
        let left_pad = if screen.width() >= 1040.0 { 64.0 } else { 32.0 };
        let hero_w = if dark {
            (screen.width() * 0.42).clamp(320.0, 440.0)
        } else {
            (screen.width() * 0.38).clamp(300.0, 410.0)
        };
        let hero_h = if is_error { 380.0 } else { 300.0 };
        let hero_rect = Rect::from_min_size(
            egui::pos2(screen.left() + left_pad, (screen.center().y - hero_h * 0.52).max(screen.top() + 36.0)),
            Vec2::new(hero_w, hero_h),
        );

        let title_size = if screen.width() >= 1040.0 { 44.0 } else { 34.0 };
        let stage_label = self.stage_text(lang, backend_managed, backend_pending);
        let pct = (self.progress * 100.0).round().clamp(0.0, 100.0) as u32;

        // Animated brand title + progress bar drawn inside hero_rect
        ui.scope_builder(egui::UiBuilder::new().max_rect(hero_rect), |ui| {
            // Eyebrow badges
            ui.horizontal(|ui| {
                ui.spacing_mut().item_spacing.x = 6.0;
                pill(ui, "NATIVE WORKBENCH", mul(theme::accent_coral(), alpha), mul(theme::badge_coral_bg(), alpha));
                pill(ui, "LIVE2D · 2.5D", mul(theme::accent_lavender(), alpha), mul(theme::accent_lavender_bg(), alpha));
                pill(
                    ui,
                    concat!("v", env!("CARGO_PKG_VERSION")),
                    mul(theme::text_muted(), alpha),
                    mul(theme::bg_elevated(), alpha * 0.9),
                );
            });
            ui.add_space(16.0);

            // Split wordmark ("Pygmalion " + accented "Studio")
            ui.horizontal(|ui| {
                ui.spacing_mut().item_spacing.x = 0.0;
                ui.label(
                    RichText::new("Pygmalion ")
                        .size(title_size)
                        .strong()
                        .color(mul(theme::text_primary(), alpha)),
                );
                ui.label(
                    RichText::new("Studio")
                        .size(title_size)
                        .strong()
                        .color(mul(
                            if is_error {
                                theme::status_err()
                            } else {
                                theme::accent_coral()
                            },
                            alpha,
                        )),
                );
            });

            // Thin glowing gradient accent line under title
            let (line_rect, _) = ui.allocate_exact_size(egui::vec2(168.0, 4.0), egui::Sense::hover());
            draw_gradient_bar(ui.painter(), line_rect, 1.0, alpha, is_error, self.elapsed);

            ui.add_space(14.0);
            ui.label(
                RichText::new(lang.pick(
                    "从单张立绘到可交互 Live2D 角色与智能桌宠",
                    "From portrait art to interactive Live2D & desktop pets",
                ))
                .size(13.5)
                .color(mul(theme::text_secondary(), alpha)),
            );
            ui.add_space(26.0);

            // Sleek multi-stop animated progress bar
            let bar_w = (hero_w - 8.0).clamp(240.0, 390.0);
            let (bar_rect, _) = ui.allocate_exact_size(egui::vec2(bar_w, 7.0), egui::Sense::hover());
            let track_fill = if dark {
                Color32::from_rgba_unmultiplied(44, 39, 78, (220.0 * alpha).round() as u8)
            } else {
                mul(theme::bg_elevated(), alpha)
            };
            ui.painter().rect(
                bar_rect,
                CornerRadius::same(4),
                track_fill,
                Stroke::new(1.0_f32, mul(theme::border_subtle(), alpha * 0.85)),
                egui::StrokeKind::Inside,
            );
            draw_gradient_bar(ui.painter(), bar_rect.shrink(1.0), self.progress, alpha, is_error, self.elapsed);

            // Glowing tip spark on progress head
            if self.progress > 0.04 {
                let tip_x = (bar_rect.left() + bar_rect.width() * self.progress.clamp(0.0, 1.0))
                    .clamp(bar_rect.left() + 3.0, bar_rect.right() - 2.0);
                let tip = egui::pos2(tip_x, bar_rect.center().y);
                let tip_col = if is_error { theme::status_err() } else { theme::accent_coral() };
                ui.painter().circle_filled(tip, 8.0, mul(tip_col, 0.25 * alpha));
                ui.painter().circle_filled(tip, 3.2, mul(Color32::WHITE, 0.92 * alpha));
            }

            ui.add_space(10.0);
            // Status text + monospace percentage
            ui.allocate_ui(egui::vec2(bar_w, 20.0), |ui| {
                ui.horizontal(|ui| {
                    ui.label(
                        RichText::new(stage_label)
                            .size(11.5)
                            .color(mul(
                                if is_error {
                                    theme::status_err()
                                } else {
                                    theme::text_secondary()
                                },
                                alpha,
                            )),
                    );
                    ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                        ui.monospace(
                            RichText::new(format!("{pct}%"))
                                .size(11.5)
                                .strong()
                                .color(mul(
                                    if is_error {
                                        theme::status_err()
                                    } else {
                                        theme::accent_cyan()
                                    },
                                    alpha,
                                )),
                        );
                    });
                });
            });

            ui.add_space(12.0);
            // 4 live boot milestone indicators
            let labels = [
                (lang.pick("界面引擎", "UI"), self.milestones[0], false, false),
                (lang.pick("角色素材", "Art"), self.milestones[1], false, false),
                (lang.pick("2.5D 核心", "2.5D"), self.milestones[2], false, false),
                (
                    if is_error || backend_managed || backend_pending {
                        lang.pick("本地侧车", "Core")
                    } else {
                        lang.pick("离线模式", "Offline")
                    },
                    self.milestones[3] && !is_error,
                    !backend_managed && !backend_pending && !is_error,
                    is_error,
                ),
            ];
            ui.horizontal(|ui| {
                ui.spacing_mut().item_spacing.x = 12.0;
                for (name, done, offline_ok, err_dot) in labels {
                    let dot_col = if err_dot {
                        theme::status_err()
                    } else if offline_ok && done {
                        theme::status_warn()
                    } else if done {
                        theme::status_ok()
                    } else {
                        theme::accent_lavender()
                    };
                    let (dr, _) = ui.allocate_exact_size(egui::vec2(7.0, 7.0), egui::Sense::hover());
                    ui.painter().circle_filled(dr.center(), 3.2, mul(dot_col, alpha));
                    ui.label(
                        RichText::new(name)
                            .size(11.0)
                            .color(mul(
                                if err_dot {
                                    theme::status_err()
                                } else if done {
                                    theme::text_secondary()
                                } else {
                                    theme::text_muted()
                                },
                                alpha,
                            )),
                    );
                }
            });

            // Error recovery panel when backend launch fails
            if let Some(msg) = err_text {
                ui.add_space(18.0);
                egui::Frame::new()
                    .fill(mul(theme::status_err_bg(), alpha * 0.94))
                    .stroke(Stroke::new(1.0_f32, mul(theme::status_err(), alpha * 0.8)))
                    .corner_radius(CornerRadius::same(10))
                    .inner_margin(Margin::same(12))
                    .show(ui, |ui| {
                        ui.set_max_width(bar_w - 24.0);
                        ui.label(
                            RichText::new(lang.pick("本机核心启动失败", "Local Core Startup Failed"))
                                .size(12.5)
                                .strong()
                                .color(mul(theme::status_err(), alpha)),
                        );
                        ui.add_space(3.0);
                        ui.label(
                            RichText::new(msg)
                                .size(11.0)
                                .color(mul(theme::text_primary(), alpha)),
                        );
                        ui.add_space(10.0);
                        ui.horizontal(|ui| {
                            ui.spacing_mut().item_spacing.x = 8.0;
                            if ui.add(theme::primary_btn(lang.pick("重试启动核心", "Retry Core"), true)).clicked() {
                                *action = SplashAction::RetryCore;
                            }
                            if ui.add(theme::outline_btn(lang.pick("离线进入工作台", "Continue Offline"), true)).clicked() {
                                *action = SplashAction::Dismiss;
                            }
                        });
                    });
            }
        });

        // 6. Subtle footer line
        if !is_error {
            let hint_alpha = ((self.elapsed - 0.55) / 0.5).clamp(0.0, 1.0) * alpha;
            if hint_alpha > 0.02 {
                let foot_text = lang.pick(
                    "纯原生桌面 · 本地离线处理 · 零上传   |   点击任意处或按 Esc 跳过",
                    "Pure Native · Local-Only · Zero Upload   |   Click or press Esc to skip",
                );
                ui.painter().text(
                    egui::pos2(screen.left() + left_pad, screen.bottom() - 24.0),
                    egui::Align2::LEFT_BOTTOM,
                    foot_text,
                    FontId::proportional(11.0),
                    mul(theme::text_muted(), hint_alpha * 0.85),
                );
            }
        }
    }

    fn stage_text(&self, lang: Lang, backend_managed: bool, backend_pending: bool) -> &'static str {
        if matches!(self.phase, SplashPhase::Error(_)) {
            return lang.pick("启动遇到问题，可重试或离线进入", "Startup failed — retry or continue offline");
        }
        if matches!(self.phase, SplashPhase::Ready | SplashPhase::Leaving) && self.progress >= 0.99 {
            return lang.pick("已就绪 · 正在进入工作台…", "Ready — entering workbench…");
        }
        if !self.milestones[1] {
            return lang.pick("正在预加载品牌画幅与角色资产…", "Loading brand art and character assets…");
        }
        if !self.milestones[2] {
            return lang.pick("正在初始化 2.5D 实时变形与物理核心…", "Initializing 2.5D deformer & physics core…");
        }
        if backend_pending {
            return lang.pick("正在启动本机计算侧车…", "Starting local compute sidecar…");
        }
        if backend_managed {
            lang.pick("本机核心已连接 · 正在完成启动…", "Local core connected — finalizing…")
        } else {
            lang.pick("纯离线模式已就绪 · 正在准备首页…", "Offline mode ready — preparing home…")
        }
    }
}

fn pill(ui: &mut egui::Ui, label: &str, fg: Color32, bg: Color32) {
    egui::Frame::new()
        .fill(bg)
        .corner_radius(CornerRadius::same(5))
        .inner_margin(Margin::symmetric(7, 2))
        .show(ui, |ui| {
            ui.label(RichText::new(label).size(10.5).strong().color(fg));
        });
}

fn draw_orbit_arc(
    painter: &egui::Painter,
    center: Pos2,
    radius: f32,
    start_angle: f32,
    span: f32,
    stroke: Stroke,
) {
    let segs = 28;
    let mut pts = Vec::with_capacity(segs + 1);
    for i in 0..=segs {
        let t = i as f32 / segs as f32;
        let a = start_angle + t * span;
        pts.push(egui::pos2(center.x + a.cos() * radius, center.y + a.sin() * radius));
    }
    painter.add(egui::Shape::line(pts, stroke));
}

fn draw_gradient_bar(
    painter: &egui::Painter,
    rect: Rect,
    fraction: f32,
    alpha: f32,
    is_error: bool,
    elapsed: f32,
) {
    let f = fraction.clamp(0.0, 1.0);
    if f <= 0.005 {
        return;
    }
    let fill_w = (rect.width() * f).max(4.0);
    let slices = 24;
    let c0 = if is_error {
        Color32::from_rgb(244, 63, 94)
    } else {
        theme::accent_cyan()
    };
    let c1 = if is_error {
        Color32::from_rgb(245, 130, 148)
    } else {
        theme::accent_lavender()
    };
    let c2 = if is_error {
        Color32::from_rgb(251, 168, 120)
    } else {
        theme::accent_coral()
    };

    for i in 0..slices {
        let t0 = i as f32 / slices as f32;
        let t1 = (i + 1) as f32 / slices as f32;
        let x0 = rect.left() + fill_w * t0;
        let x1 = rect.left() + fill_w * t1 + 0.6;
        let u = t0;
        let base = if u < 0.5 {
            lerp_color(c0, c1, u * 2.0)
        } else {
            lerp_color(c1, c2, (u - 0.5) * 2.0)
        };
        // Gentle specular sheen wave gliding across the bar
        let sheen_pos = ((elapsed * 0.75) % 1.4) - 0.2;
        let dist = (u - sheen_pos).abs();
        let sheen = (1.0 - dist / 0.16).clamp(0.0, 1.0) * 0.45;
        let lit = lerp_color(base, Color32::WHITE, sheen);
        let na = ((lit.a() as f32) * alpha.clamp(0.0, 1.0)).round() as u8;
        let seg_col = Color32::from_rgba_unmultiplied(lit.r(), lit.g(), lit.b(), na);
        let seg = Rect::from_min_max(egui::pos2(x0, rect.top()), egui::pos2(x1, rect.bottom()));
        let r = if i == 0 || i == slices - 1 {
            CornerRadius::same(3)
        } else {
            CornerRadius::ZERO
        };
        painter.rect_filled(seg, r, seg_col);
    }
}

fn lerp_color(a: Color32, b: Color32, t: f32) -> Color32 {
    let k = t.clamp(0.0, 1.0);
    let mix = |x: u8, y: u8| -> u8 { ((x as f32) + ((y as f32) - (x as f32)) * k).round() as u8 };
    Color32::from_rgb(mix(a.r(), b.r()), mix(a.g(), b.g()), mix(a.b(), b.b()))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn embedded_splash_art_decodes_cleanly() {
        let img = image::load_from_memory(ART_BYTES).unwrap();
        assert!(img.width() >= 1024 && img.height() >= 576);
    }

    #[test]
    fn splash_transitions_through_ready_leaving_and_done() {
        let mut s = SplashScreen::new(true, false, false);
        assert!(s.is_blocking());
        for _ in 0..40 {
            s.tick(0.05, true, false);
        }
        assert!(matches!(s.phase, SplashPhase::Ready | SplashPhase::Leaving | SplashPhase::Done));
        for _ in 0..30 {
            s.tick(0.05, true, false);
        }
        assert!(s.is_done());
        assert!(!s.is_blocking());
    }

    #[test]
    fn splash_error_recovers_on_retry_or_dismiss() {
        let mut s = SplashScreen::new(true, false, false);
        s.set_error("port busy".into());
        assert!(matches!(s.phase, SplashPhase::Error(_)));
        s.clear_error_and_retry();
        assert!(matches!(s.phase, SplashPhase::Starting));
        s.set_error("boom".into());
        s.dismiss();
        assert!(s.is_leaving());
        for _ in 0..15 {
            s.tick(0.05, true, false);
        }
        assert!(s.is_done());
    }
}
