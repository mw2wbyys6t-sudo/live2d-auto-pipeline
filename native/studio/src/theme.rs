use std::{
    path::PathBuf,
    sync::{
        Arc,
        atomic::{AtomicU8, Ordering},
    },
};

use eframe::egui::{self, Color32, CornerRadius, Margin, RichText, Stroke};

// Active theme mode mirrored into an atomic so helper token functions stay zero-overhead
// and work uniformly in both Dark (Deep Indigo) and Light (Pearl Lavender) palettes.
static ACTIVE_THEME: AtomicU8 = AtomicU8::new(0); // 0 = Dark, 1 = Light

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, serde::Deserialize, serde::Serialize)]
pub enum ThemeMode {
    #[default]
    Dark,
    Light,
}

impl ThemeMode {
    pub fn toggle(&mut self) {
        *self = match self {
            Self::Dark => Self::Light,
            Self::Light => Self::Dark,
        };
    }

    pub fn is_dark(self) -> bool {
        matches!(self, Self::Dark)
    }
}

pub fn is_dark() -> bool {
    ACTIVE_THEME.load(Ordering::Relaxed) == 0
}

#[derive(Clone, Copy, Debug)]
pub struct Palette {
    pub bg_canvas: Color32,
    pub bg_surface: Color32,
    pub bg_card: Color32,
    pub bg_elevated: Color32,
    pub bg_hover: Color32,
    pub bg_active: Color32,
    pub bg_disabled: Color32,
    pub top_bar_bg: Color32,
    pub status_bar_bg: Color32,
    pub viewport_bg: Color32,
    pub border_subtle: Color32,
    pub border_strong: Color32,
    pub accent_coral: Color32,
    pub accent_coral_ink: Color32,
    pub accent_lavender: Color32,
    pub accent_lavender_bg: Color32,
    pub accent_cyan: Color32,
    pub badge_coral_bg: Color32,
    pub badge_cyan_bg: Color32,
    pub text_primary: Color32,
    pub text_secondary: Color32,
    pub text_muted: Color32,
    pub text_disabled: Color32,
    pub status_ok: Color32,
    pub status_ok_bg: Color32,
    pub status_warn: Color32,
    pub status_warn_bg: Color32,
    pub status_err: Color32,
    pub status_err_bg: Color32,
    pub checker_a: Color32,
    pub checker_b: Color32,
    pub grid_line: Color32,
    pub grid_axis: Color32,
}

const DARK: Palette = Palette {
    // Deep Indigo matched exactly to mascot.png backdrop ([19, 18, 40]).
    bg_canvas: Color32::from_rgb(19, 18, 40),
    bg_surface: Color32::from_rgb(25, 23, 48),
    bg_card: Color32::from_rgb(31, 28, 58),
    bg_elevated: Color32::from_rgb(40, 36, 72),
    bg_hover: Color32::from_rgb(54, 48, 94),
    bg_active: Color32::from_rgb(74, 61, 128),
    bg_disabled: Color32::from_rgb(37, 34, 61),
    top_bar_bg: Color32::from_rgb(22, 20, 43),
    status_bar_bg: Color32::from_rgb(18, 16, 36),
    viewport_bg: Color32::from_rgb(16, 15, 32),
    border_subtle: Color32::from_rgb(52, 46, 86),
    border_strong: Color32::from_rgb(83, 71, 133),
    accent_coral: Color32::from_rgb(244, 136, 173),
    accent_coral_ink: Color32::from_rgb(33, 22, 50),
    accent_lavender: Color32::from_rgb(165, 143, 248),
    accent_lavender_bg: Color32::from_rgb(52, 42, 96),
    accent_cyan: Color32::from_rgb(58, 213, 228),
    badge_coral_bg: Color32::from_rgb(59, 30, 52),
    badge_cyan_bg: Color32::from_rgb(18, 49, 59),
    text_primary: Color32::from_rgb(241, 238, 250),
    text_secondary: Color32::from_rgb(193, 185, 219),
    text_muted: Color32::from_rgb(142, 134, 176),
    text_disabled: Color32::from_rgb(100, 94, 128),
    status_ok: Color32::from_rgb(84, 214, 168),
    status_ok_bg: Color32::from_rgb(21, 54, 43),
    status_warn: Color32::from_rgb(245, 194, 107),
    status_warn_bg: Color32::from_rgb(61, 46, 24),
    status_err: Color32::from_rgb(246, 132, 156),
    status_err_bg: Color32::from_rgb(68, 28, 44),
    checker_a: Color32::from_rgb(28, 26, 46),
    checker_b: Color32::from_rgb(38, 35, 61),
    grid_line: Color32::from_rgb(33, 29, 58),
    grid_axis: Color32::from_rgb(66, 58, 102),
};

const LIGHT: Palette = Palette {
    // Crisp Pearl Lavender studio palette with WCAG AA ink contrast.
    bg_canvas: Color32::from_rgb(238, 235, 245),
    bg_surface: Color32::from_rgb(246, 244, 251),
    bg_card: Color32::from_rgb(255, 255, 255),
    bg_elevated: Color32::from_rgb(236, 232, 246),
    bg_hover: Color32::from_rgb(226, 220, 242),
    bg_active: Color32::from_rgb(212, 202, 236),
    bg_disabled: Color32::from_rgb(228, 225, 236),
    top_bar_bg: Color32::from_rgb(251, 249, 254),
    status_bar_bg: Color32::from_rgb(233, 229, 242),
    viewport_bg: Color32::from_rgb(227, 223, 240),
    border_subtle: Color32::from_rgb(213, 206, 230),
    border_strong: Color32::from_rgb(178, 167, 210),
    accent_coral: Color32::from_rgb(214, 66, 120),
    accent_coral_ink: Color32::from_rgb(255, 255, 255),
    accent_lavender: Color32::from_rgb(94, 66, 201),
    accent_lavender_bg: Color32::from_rgb(234, 228, 252),
    accent_cyan: Color32::from_rgb(14, 124, 148),
    badge_coral_bg: Color32::from_rgb(252, 229, 238),
    badge_cyan_bg: Color32::from_rgb(220, 242, 247),
    text_primary: Color32::from_rgb(30, 26, 54),
    text_secondary: Color32::from_rgb(76, 69, 108),
    text_muted: Color32::from_rgb(110, 103, 142),
    text_disabled: Color32::from_rgb(155, 148, 180),
    status_ok: Color32::from_rgb(19, 130, 92),
    status_ok_bg: Color32::from_rgb(220, 245, 234),
    status_warn: Color32::from_rgb(168, 104, 11),
    status_warn_bg: Color32::from_rgb(251, 240, 217),
    status_err: Color32::from_rgb(194, 45, 78),
    status_err_bg: Color32::from_rgb(253, 228, 234),
    checker_a: Color32::from_rgb(236, 233, 244),
    checker_b: Color32::from_rgb(222, 217, 235),
    grid_line: Color32::from_rgb(218, 212, 234),
    grid_axis: Color32::from_rgb(170, 160, 202),
};

#[inline]
pub fn palette() -> Palette {
    if is_dark() { DARK } else { LIGHT }
}

#[inline]
pub fn bg_canvas() -> Color32 { palette().bg_canvas }
#[inline]
pub fn bg_surface() -> Color32 { palette().bg_surface }
#[inline]
pub fn bg_card() -> Color32 { palette().bg_card }
#[inline]
pub fn bg_elevated() -> Color32 { palette().bg_elevated }
#[inline]
pub fn top_bar_bg() -> Color32 { palette().top_bar_bg }
#[inline]
pub fn status_bar_bg() -> Color32 { palette().status_bar_bg }
#[inline]
pub fn viewport_bg() -> Color32 { palette().viewport_bg }
#[inline]
pub fn border_subtle() -> Color32 { palette().border_subtle }
#[inline]
pub fn border_strong() -> Color32 { palette().border_strong }
#[inline]
pub fn accent_coral() -> Color32 { palette().accent_coral }
#[inline]
pub fn accent_lavender() -> Color32 { palette().accent_lavender }
#[inline]
pub fn accent_lavender_bg() -> Color32 { palette().accent_lavender_bg }
#[inline]
pub fn accent_cyan() -> Color32 { palette().accent_cyan }
#[inline]
pub fn badge_coral_bg() -> Color32 { palette().badge_coral_bg }
#[inline]
pub fn badge_cyan_bg() -> Color32 { palette().badge_cyan_bg }
#[inline]
pub fn text_primary() -> Color32 { palette().text_primary }
#[inline]
pub fn text_secondary() -> Color32 { palette().text_secondary }
#[inline]
pub fn text_muted() -> Color32 { palette().text_muted }
#[inline]
pub fn status_ok() -> Color32 { palette().status_ok }
#[inline]
pub fn status_ok_bg() -> Color32 { palette().status_ok_bg }
#[inline]
pub fn status_warn() -> Color32 { palette().status_warn }
#[inline]
pub fn status_warn_bg() -> Color32 { palette().status_warn_bg }
#[inline]
pub fn status_err() -> Color32 { palette().status_err }
#[inline]
pub fn status_err_bg() -> Color32 { palette().status_err_bg }
#[inline]
pub fn grid_line() -> Color32 { palette().grid_line }
#[inline]
pub fn grid_axis() -> Color32 { palette().grid_axis }

pub fn scrim_color(alpha: u8) -> Color32 {
    let c = palette().bg_canvas;
    Color32::from_rgba_unmultiplied(c.r(), c.g(), c.b(), alpha)
}

pub fn card_tint(alpha: u8) -> Color32 {
    let c = palette().bg_card;
    Color32::from_rgba_unmultiplied(c.r(), c.g(), c.b(), alpha)
}

pub fn install_theme(ctx: &egui::Context) {
    install_theme_mode(ctx, ThemeMode::Dark);
}

pub fn install_theme_mode(ctx: &egui::Context, mode: ThemeMode) {
    ACTIVE_THEME.store(
        match mode {
            ThemeMode::Dark => 0,
            ThemeMode::Light => 1,
        },
        Ordering::Relaxed,
    );
    let p = palette();
    let mut visuals = match mode {
        ThemeMode::Dark => {
            let mut v = egui::Visuals::dark();
            v.dark_mode = true;
            v
        }
        ThemeMode::Light => {
            let mut v = egui::Visuals::light();
            v.dark_mode = false;
            v
        }
    };

    visuals.override_text_color = Some(p.text_primary);
    visuals.panel_fill = p.bg_surface;
    visuals.window_fill = p.bg_card;
    visuals.extreme_bg_color = p.bg_canvas;
    visuals.faint_bg_color = p.bg_elevated;
    visuals.hyperlink_color = p.accent_lavender;
    visuals.error_fg_color = p.status_err;
    visuals.warn_fg_color = p.status_warn;
    visuals.selection.bg_fill = p.accent_lavender_bg;
    visuals.selection.stroke = Stroke::new(1.0_f32, p.accent_lavender);
    visuals.window_stroke = Stroke::new(1.0_f32, p.border_strong);
    visuals.window_shadow = egui::Shadow {
        offset: [0, 8],
        blur: 24,
        spread: 0,
        color: if mode.is_dark() {
            Color32::from_black_alpha(140)
        } else {
            Color32::from_rgba_unmultiplied(30, 26, 54, 48)
        },
    };
    visuals.popup_shadow = egui::Shadow {
        offset: [0, 4],
        blur: 14,
        spread: 0,
        color: if mode.is_dark() {
            Color32::from_black_alpha(120)
        } else {
            Color32::from_rgba_unmultiplied(30, 26, 54, 36)
        },
    };

    // Crisp studio chrome: radius 4 on base widgets prevents egui's 14x14 checkboxes
    // from collapsing into circles while keeping inputs/buttons clean and modern.
    visuals.window_corner_radius = CornerRadius::same(12);
    visuals.menu_corner_radius = CornerRadius::same(8);

    visuals.widgets.noninteractive.bg_fill = p.bg_card;
    visuals.widgets.noninteractive.weak_bg_fill = p.bg_surface;
    visuals.widgets.noninteractive.bg_stroke = Stroke::new(1.0_f32, p.border_subtle);
    visuals.widgets.noninteractive.fg_stroke = Stroke::new(1.0_f32, p.text_secondary);
    visuals.widgets.noninteractive.corner_radius = CornerRadius::same(4);

    visuals.widgets.inactive.bg_fill = p.bg_elevated;
    visuals.widgets.inactive.weak_bg_fill = p.bg_elevated;
    visuals.widgets.inactive.bg_stroke = Stroke::new(1.0_f32, p.border_subtle);
    visuals.widgets.inactive.fg_stroke = Stroke::new(1.0_f32, p.text_primary);
    visuals.widgets.inactive.corner_radius = CornerRadius::same(4);

    visuals.widgets.hovered.bg_fill = p.bg_hover;
    visuals.widgets.hovered.weak_bg_fill = p.bg_hover;
    visuals.widgets.hovered.bg_stroke = Stroke::new(1.0_f32, p.border_strong);
    visuals.widgets.hovered.fg_stroke = Stroke::new(1.0_f32, p.text_primary);
    visuals.widgets.hovered.corner_radius = CornerRadius::same(4);

    visuals.widgets.active.bg_fill = p.bg_active;
    visuals.widgets.active.weak_bg_fill = p.bg_active;
    visuals.widgets.active.bg_stroke = Stroke::new(1.0_f32, p.accent_lavender);
    visuals.widgets.active.fg_stroke = Stroke::new(1.0_f32, p.text_primary);
    visuals.widgets.active.corner_radius = CornerRadius::same(4);

    visuals.widgets.open.bg_fill = p.bg_active;
    visuals.widgets.open.weak_bg_fill = p.bg_active;
    visuals.widgets.open.bg_stroke = Stroke::new(1.0_f32, p.accent_lavender);
    visuals.widgets.open.fg_stroke = Stroke::new(1.0_f32, p.text_primary);
    visuals.widgets.open.corner_radius = CornerRadius::same(4);

    ctx.set_visuals(visuals);
    ctx.style_mut(|style| {
        style.spacing.item_spacing = egui::vec2(7.0, 5.0);
        style.spacing.button_padding = egui::vec2(10.0, 5.0);
        style.spacing.window_margin = Margin::same(12);
        style.spacing.menu_margin = Margin::same(6);
    });
}

pub fn install_system_font(ctx: &egui::Context) {
    let mut candidates = vec![
        PathBuf::from("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"),
        PathBuf::from("/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc"),
        PathBuf::from("/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc"),
        PathBuf::from("/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc"),
        PathBuf::from("/usr/share/fonts/truetype/wqy/wqy-microhei.ttc"),
        PathBuf::from("/System/Library/Fonts/PingFang.ttc"),
    ];
    if let Some(windows) = std::env::var_os("WINDIR") {
        candidates.insert(0, PathBuf::from(windows).join("Fonts/msyh.ttc"));
    }
    if let Some(bytes) = candidates.iter().find_map(|path| std::fs::read(path).ok()) {
        let mut fonts = egui::FontDefinitions::default();
        fonts.font_data.insert(
            "system-chinese".into(),
            Arc::new(egui::FontData::from_owned(bytes)),
        );
        for family in [egui::FontFamily::Proportional, egui::FontFamily::Monospace] {
            fonts
                .families
                .entry(family)
                .or_default()
                .push("system-chinese".into());
        }
        ctx.set_fonts(fonts);
    }
}

pub fn card_frame() -> egui::Frame {
    let p = palette();
    egui::Frame::new()
        .fill(p.bg_card)
        .stroke(Stroke::new(1.0_f32, p.border_subtle))
        .corner_radius(CornerRadius::same(10))
        .inner_margin(Margin::same(10))
}

pub fn elevated_card_frame(bg: Color32) -> egui::Frame {
    let p = palette();
    egui::Frame::new()
        .fill(bg)
        .stroke(Stroke::new(1.0_f32, p.border_subtle))
        .corner_radius(CornerRadius::same(12))
        .inner_margin(Margin::same(14))
}

pub fn modal_window_frame() -> egui::Frame {
    let p = palette();
    egui::Frame::new()
        .fill(p.bg_surface)
        .stroke(Stroke::new(1.0_f32, p.border_strong))
        .corner_radius(CornerRadius::same(12))
        .inner_margin(Margin::same(12))
        .shadow(egui::Shadow {
            offset: [0, 10],
            blur: 28,
            spread: 0,
            color: if is_dark() {
                Color32::from_black_alpha(170)
            } else {
                Color32::from_rgba_unmultiplied(30, 26, 54, 62)
            },
        })
}

pub fn draw_modal_scrim(ctx: &egui::Context) {
    let screen = ctx.content_rect();
    let scrim = if is_dark() {
        Color32::from_rgba_unmultiplied(10, 9, 24, 168)
    } else {
        Color32::from_rgba_unmultiplied(30, 26, 54, 108)
    };
    egui::Area::new(egui::Id::new("modal-backdrop-scrim"))
        .order(egui::Order::Middle)
        .interactable(false)
        .fixed_pos(screen.min)
        .show(ctx, |ui| {
            ui.painter().rect_filled(screen, 0.0, scrim);
        });
}

pub fn primary_button(label: &str) -> egui::Button<'_> {
    primary_btn(label, true)
}

pub fn primary_btn(label: &str, enabled: bool) -> egui::Button<'_> {
    let p = palette();
    if enabled {
        egui::Button::new(RichText::new(label).strong().color(p.accent_coral_ink))
            .fill(p.accent_coral)
            .stroke(Stroke::NONE)
            .corner_radius(CornerRadius::same(6))
    } else {
        egui::Button::new(RichText::new(label).color(p.text_disabled))
            .fill(p.bg_disabled)
            .stroke(Stroke::new(1.0_f32, p.border_subtle))
            .corner_radius(CornerRadius::same(6))
    }
}

pub fn accent_outline_button(label: &str) -> egui::Button<'_> {
    outline_btn(label, true)
}

pub fn outline_btn(label: &str, enabled: bool) -> egui::Button<'_> {
    let p = palette();
    if enabled {
        egui::Button::new(RichText::new(label).strong().color(p.text_primary))
            .fill(p.accent_lavender_bg)
            .stroke(Stroke::new(1.0_f32, p.accent_lavender))
            .corner_radius(CornerRadius::same(6))
    } else {
        egui::Button::new(RichText::new(label).color(p.text_disabled))
            .fill(p.bg_disabled)
            .stroke(Stroke::new(1.0_f32, p.border_subtle))
            .corner_radius(CornerRadius::same(6))
    }
}

pub fn segmented_tab(ui: &mut egui::Ui, selected: bool, label: &str) -> egui::Response {
    let p = palette();
    let fill = if selected {
        p.accent_lavender_bg
    } else {
        Color32::TRANSPARENT
    };
    let stroke = if selected {
        Stroke::new(1.0_f32, p.accent_lavender)
    } else {
        Stroke::new(1.0_f32, Color32::TRANSPARENT)
    };
    let fg = if selected {
        p.text_primary
    } else {
        p.text_secondary
    };
    let resp = ui.add(
        egui::Button::new(RichText::new(label).size(12.0).color(fg))
            .fill(fill)
            .stroke(stroke)
            .corner_radius(CornerRadius::same(6)),
    );
    if selected {
        let bar = egui::Rect::from_center_size(
            egui::pos2(resp.rect.center().x, resp.rect.bottom() - 1.5),
            egui::vec2((resp.rect.width() - 14.0).max(12.0), 2.0),
        );
        ui.painter().rect_filled(bar, 1.0, p.accent_coral);
    }
    resp
}

pub fn badge(ui: &mut egui::Ui, text: &str, fg: Color32, bg: Color32) {
    egui::Frame::new()
        .fill(bg)
        .corner_radius(CornerRadius::same(5))
        .inner_margin(Margin::symmetric(6, 2))
        .show(ui, |ui| {
            ui.add(
                egui::Label::new(RichText::new(text).size(11.0).strong().color(fg))
                    .wrap_mode(egui::TextWrapMode::Extend),
            );
        });
}

pub fn status_pill(ui: &mut egui::Ui, ok: Option<bool>, text: &str) -> egui::Response {
    let p = palette();
    let dot_color = match ok {
        Some(true) => p.status_ok,
        Some(false) => p.status_warn,
        None => p.text_muted,
    };
    egui::Frame::new()
        .fill(p.bg_card)
        .stroke(Stroke::new(1.0_f32, p.border_subtle))
        .corner_radius(CornerRadius::same(10))
        .inner_margin(Margin::symmetric(8, 2))
        .show(ui, |ui| {
            ui.horizontal(|ui| {
                ui.spacing_mut().item_spacing.x = 5.0;
                let (dot_rect, _) =
                    ui.allocate_exact_size(egui::vec2(6.0, 6.0), egui::Sense::hover());
                ui.painter().circle_filled(dot_rect.center(), 3.0, dot_color);
                ui.label(RichText::new(text).size(11.0).color(p.text_secondary));
            });
        })
        .response
}

pub fn clickable_status_pill(ui: &mut egui::Ui, ok: Option<bool>, text: &str) -> egui::Response {
    let resp = status_pill(ui, ok, text).interact(egui::Sense::click());
    if resp.hovered() {
        ui.painter().rect_stroke(
            resp.rect,
            CornerRadius::same(10),
            Stroke::new(1.0_f32, border_strong()),
            egui::StrokeKind::Inside,
        );
    }
    resp
}

pub fn draw_checkerboard(painter: &egui::Painter, image_rect: egui::Rect, step: f32) {
    let p = palette();
    let visible = painter.clip_rect();
    let start = ((visible.min - image_rect.min) / step).floor();
    let end = ((visible.max - image_rect.min) / step).ceil();
    for y in start.y as i32..end.y as i32 {
        for x in start.x as i32..end.x as i32 {
            let cell = image_rect.min + egui::vec2(x as f32, y as f32) * step;
            let color = if (x + y).rem_euclid(2) == 0 {
                p.checker_a
            } else {
                p.checker_b
            };
            painter.rect_filled(
                egui::Rect::from_min_size(cell, egui::Vec2::splat(step)),
                0.0,
                color,
            );
        }
    }
}
