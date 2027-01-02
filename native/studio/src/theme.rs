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
    #[allow(dead_code)]
    pub top_bar_bg: Color32,
    pub status_bar_bg: Color32,
    pub viewport_bg: Color32,
    pub stage_glow: Color32,
    pub glass_fill: Color32,
    pub border_subtle: Color32,
    pub border_strong: Color32,
    pub accent_coral: Color32,
    pub accent_coral_ink: Color32,
    pub accent_lavender: Color32,
    pub accent_lavender_bg: Color32,
    pub accent_cyan: Color32,
    pub accent_gold: Color32,
    pub accent_gold_bg: Color32,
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
    // Brightened Spatial Floating Atelier: luminous fog-slate studio cyclorama
    // (lifted ~1.5 stops above deep obsidian for effortless visibility of dark hair & outlines)
    // with mint-celadon precision accents & warm champagne-gold AI/deformer highlights.
    bg_canvas: Color32::from_rgb(22, 24, 33),
    bg_surface: Color32::from_rgb(30, 33, 45),
    bg_card: Color32::from_rgb(38, 41, 55),
    bg_elevated: Color32::from_rgb(54, 62, 78),
    bg_hover: Color32::from_rgb(65, 74, 93),
    bg_active: Color32::from_rgb(61, 57, 96),
    bg_disabled: Color32::from_rgb(41, 46, 58),
    top_bar_bg: Color32::from_rgb(26, 28, 39),
    status_bar_bg: Color32::from_rgb(23, 25, 36),
    viewport_bg: Color32::from_rgb(31, 37, 48),
    stage_glow: Color32::from_rgb(52, 62, 80),
    glass_fill: Color32::from_rgba_premultiplied(36, 42, 54, 236),
    border_subtle: Color32::from_rgb(64, 74, 94),
    border_strong: Color32::from_rgb(94, 108, 134),
    // Luminous Mint-Celadon primary studio CTA (with crisp dark slate ink)
    accent_coral: Color32::from_rgb(193, 175, 255),
    accent_coral_ink: Color32::from_rgb(16, 24, 30),
    // Refined Mint-Teal active accent (replaces harsh gamer purple)
    accent_lavender: Color32::from_rgb(188, 171, 255),
    accent_lavender_bg: Color32::from_rgb(61, 52, 96),
    accent_cyan: Color32::from_rgb(103, 232, 249),
    // Warm Champagne-Gold for AI magic, Warp Deformer & One-Click Auto
    accent_gold: Color32::from_rgb(245, 185, 113),
    accent_gold_bg: Color32::from_rgb(72, 56, 36),
    badge_coral_bg: Color32::from_rgb(59, 52, 87),
    badge_cyan_bg: Color32::from_rgb(28, 62, 76),
    text_primary: Color32::from_rgb(242, 246, 252),
    text_secondary: Color32::from_rgb(196, 206, 224),
    text_muted: Color32::from_rgb(146, 158, 180),
    text_disabled: Color32::from_rgb(104, 114, 134),
    status_ok: Color32::from_rgb(74, 222, 168),
    status_ok_bg: Color32::from_rgb(28, 66, 56),
    status_warn: Color32::from_rgb(245, 185, 113),
    status_warn_bg: Color32::from_rgb(70, 54, 30),
    status_err: Color32::from_rgb(251, 113, 133),
    status_err_bg: Color32::from_rgb(78, 34, 44),
    checker_a: Color32::from_rgb(30, 33, 45),
    checker_b: Color32::from_rgb(47, 54, 68),
    grid_line: Color32::from_rgb(46, 53, 68),
    grid_axis: Color32::from_rgb(80, 94, 118),
};

const LIGHT: Palette = Palette {
    // Daylight Atelier: clean architectural warm-alabaster & porcelain glass
    bg_canvas: Color32::from_rgb(236, 240, 246),
    bg_surface: Color32::from_rgb(246, 248, 252),
    bg_card: Color32::from_rgb(255, 255, 255),
    bg_elevated: Color32::from_rgb(238, 242, 248),
    bg_hover: Color32::from_rgb(226, 232, 242),
    bg_active: Color32::from_rgb(226, 221, 247),
    bg_disabled: Color32::from_rgb(230, 234, 240),
    top_bar_bg: Color32::from_rgb(248, 250, 253),
    status_bar_bg: Color32::from_rgb(234, 238, 245),
    viewport_bg: Color32::from_rgb(228, 233, 241),
    stage_glow: Color32::from_rgb(246, 249, 254),
    glass_fill: Color32::from_rgba_premultiplied(244, 247, 252, 242),
    border_subtle: Color32::from_rgb(206, 214, 226),
    border_strong: Color32::from_rgb(164, 177, 198),
    accent_coral: Color32::from_rgb(99, 74, 186),
    accent_coral_ink: Color32::from_rgb(255, 255, 255),
    accent_lavender: Color32::from_rgb(91, 67, 173),
    accent_lavender_bg: Color32::from_rgb(232, 226, 253),
    accent_cyan: Color32::from_rgb(14, 124, 148),
    accent_gold: Color32::from_rgb(184, 118, 24),
    accent_gold_bg: Color32::from_rgb(252, 241, 220),
    badge_coral_bg: Color32::from_rgb(235, 230, 255),
    badge_cyan_bg: Color32::from_rgb(220, 242, 247),
    text_primary: Color32::from_rgb(24, 31, 44),
    text_secondary: Color32::from_rgb(66, 77, 98),
    text_muted: Color32::from_rgb(104, 116, 138),
    text_disabled: Color32::from_rgb(152, 162, 180),
    status_ok: Color32::from_rgb(19, 130, 92),
    status_ok_bg: Color32::from_rgb(220, 245, 234),
    status_warn: Color32::from_rgb(176, 108, 14),
    status_warn_bg: Color32::from_rgb(252, 241, 218),
    status_err: Color32::from_rgb(196, 46, 78),
    status_err_bg: Color32::from_rgb(253, 228, 234),
    checker_a: Color32::from_rgb(236, 240, 246),
    checker_b: Color32::from_rgb(222, 228, 238),
    grid_line: Color32::from_rgb(212, 219, 230),
    grid_axis: Color32::from_rgb(162, 174, 194),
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
#[allow(dead_code)]
pub fn top_bar_bg() -> Color32 { palette().top_bar_bg }
#[inline]
pub fn status_bar_bg() -> Color32 { palette().status_bar_bg }
#[inline]
pub fn viewport_bg() -> Color32 { palette().viewport_bg }
#[inline]
pub fn stage_glow() -> Color32 { palette().stage_glow }
#[inline]
pub fn glass_fill() -> Color32 { palette().glass_fill }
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
pub fn accent_cyan_bg() -> Color32 { palette().badge_cyan_bg }
#[inline]
pub fn on_accent() -> Color32 {
    if is_dark() {
        Color32::from_rgb(15, 22, 26)
    } else {
        Color32::WHITE
    }
}
#[inline]
pub fn accent_gold() -> Color32 { palette().accent_gold }
#[inline]
pub fn accent_gold_bg() -> Color32 { palette().accent_gold_bg }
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

#[allow(dead_code)]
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
    // Select the same style slot as the studio palette before setting visuals.
    // A late OS theme event must not switch only the widgets back to defaults.
    ctx.set_theme(match mode {
        ThemeMode::Dark => egui::Theme::Dark,
        ThemeMode::Light => egui::Theme::Light,
    });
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

#[test]
fn studio_theme_survives_late_system_theme() {
    let ctx = egui::Context::default();
    for (mode, system) in [
        (ThemeMode::Dark, egui::Theme::Light),
        (ThemeMode::Light, egui::Theme::Dark),
        (ThemeMode::Dark, egui::Theme::Light),
    ] {
        install_theme_mode(&ctx, mode);
        let expected = palette().text_primary;
        let input = egui::RawInput { system_theme: Some(system), ..Default::default() };
        let _ = ctx.run(input, |cx| {
            let style = cx.style();
            assert_eq!(style.visuals.dark_mode, mode.is_dark());
            assert_eq!(style.visuals.override_text_color, Some(expected));
        });
    }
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
        .corner_radius(CornerRadius::same(12))
        .inner_margin(Margin::same(10))
}

#[allow(dead_code)]
pub fn floating_island_frame() -> egui::Frame {
    let p = palette();
    egui::Frame::new()
        .fill(p.glass_fill)
        .stroke(Stroke::new(1.0_f32, p.border_subtle))
        .corner_radius(CornerRadius::same(12))
        .inner_margin(Margin::same(10))
        .outer_margin(Margin::ZERO)
}

/// Stable frame for all resizable `egui::SidePanel`s.
/// Uses `outer_margin: Margin::ZERO` so egui never feeds outer margin back into
/// persisted panel width (which previously caused sidebars to drift and fill the viewport).
pub fn side_panel_frame() -> egui::Frame {
    let p = palette();
    egui::Frame::new()
        .fill(p.bg_surface)
        .stroke(Stroke::new(1.0_f32, p.border_subtle))
        .inner_margin(Margin::same(10))
        .outer_margin(Margin::ZERO)
}

/// Compute viewport-safe `(default_width, width_range)` for a side panel so that
/// the central character canvas always retains at least 40% (minimum 340 px) of width.
pub fn side_panel_bounds(
    ctx: &egui::Context,
    default_w: f32,
    min_w: f32,
    max_w: f32,
    two_sides: bool,
) -> (f32, std::ops::RangeInclusive<f32>) {
    let vw = ctx.content_rect().width().max(840.0);
    let rail_w = 84.0_f32;
    let min_canvas = (vw * 0.40).max(340.0);
    let budget = (vw - rail_w - min_canvas).max(180.0);
    let per_side_cap = if two_sides {
        (budget * 0.54).max(170.0)
    } else {
        budget.max(190.0)
    };
    let safe_max = max_w.min(per_side_cap).max(168.0);
    let safe_min = min_w.min(safe_max).max(150.0);
    let safe_def = default_w.clamp(safe_min, safe_max);
    (safe_def, safe_min..=safe_max)
}

/// All resizable side-panel IDs governed by the layout reset & clamp guard.
pub const MANAGED_SIDE_PANELS: &[&str] = &[
    "layers",
    "properties",
    "rig-left",
    "rig-right",
    "motion-left",
    "motion-right",
    "face-left",
    "face-right",
    "pet-left",
    "pet-right",
    "production-left",
    "diag-left",
    "diag-right",
];

/// Reset persisted egui side-panel widths back to clean defaults.
pub fn reset_panel_layout(ctx: &egui::Context) {
    ctx.memory_mut(|mem| {
        for name in MANAGED_SIDE_PANELS {
            mem.data.remove_by_type::<egui::containers::panel::PanelState>();
            let _ = name;
        }
    });
}

pub fn floating_pill_frame() -> egui::Frame {
    let p = palette();
    egui::Frame::new()
        .fill(p.glass_fill)
        .stroke(Stroke::new(1.0_f32, p.border_subtle))
        .corner_radius(CornerRadius::same(16))
        .inner_margin(Margin::symmetric(10, 5))
        .shadow(egui::Shadow {
            offset: [0, 4],
            blur: 14,
            spread: 0,
            color: if is_dark() {
                Color32::from_black_alpha(80)
            } else {
                Color32::from_rgba_unmultiplied(24, 31, 44, 22)
            },
        })
}

pub fn elevated_card_frame(bg: Color32) -> egui::Frame {
    let p = palette();
    egui::Frame::new()
        .fill(bg)
        .stroke(Stroke::new(1.0_f32, p.border_subtle))
        .corner_radius(CornerRadius::same(12))
        .inner_margin(Margin::same(12))
}

pub fn modal_window_frame() -> egui::Frame {
    let p = palette();
    egui::Frame::new()
        .fill(p.bg_surface)
        .stroke(Stroke::new(1.0_f32, p.border_strong))
        .corner_radius(CornerRadius::same(14))
        .inner_margin(Margin::same(12))
        .shadow(egui::Shadow {
            offset: [0, 10],
            blur: 28,
            spread: 0,
            color: if is_dark() {
                Color32::from_black_alpha(150)
            } else {
                Color32::from_rgba_unmultiplied(24, 31, 44, 52)
            },
        })
}

pub fn draw_modal_scrim(ctx: &egui::Context) {
    let screen = ctx.content_rect();
    let scrim = if is_dark() {
        Color32::from_rgba_unmultiplied(12, 16, 22, 152)
    } else {
        Color32::from_rgba_unmultiplied(24, 31, 44, 96)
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
            .corner_radius(CornerRadius::same(9))
    } else {
        egui::Button::new(RichText::new(label).color(p.text_disabled))
            .fill(p.bg_disabled)
            .stroke(Stroke::new(1.0_f32, p.border_subtle))
            .corner_radius(CornerRadius::same(9))
    }
}

pub fn gold_btn(label: &str, enabled: bool) -> egui::Button<'_> {
    let p = palette();
    if enabled {
        let ink = if is_dark() {
            Color32::from_rgb(24, 18, 12)
        } else {
            Color32::WHITE
        };
        egui::Button::new(RichText::new(label).strong().color(ink))
            .fill(p.accent_gold)
            .stroke(Stroke::NONE)
            .corner_radius(CornerRadius::same(9))
    } else {
        egui::Button::new(RichText::new(label).color(p.text_disabled))
            .fill(p.bg_disabled)
            .stroke(Stroke::new(1.0_f32, p.border_subtle))
            .corner_radius(CornerRadius::same(9))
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
            .corner_radius(CornerRadius::same(9))
    } else {
        egui::Button::new(RichText::new(label).color(p.text_disabled))
            .fill(p.bg_disabled)
            .stroke(Stroke::new(1.0_f32, p.border_subtle))
            .corner_radius(CornerRadius::same(9))
    }
}

#[allow(dead_code)]
pub fn draw_prism_logo(ui: &mut egui::Ui, size: f32) {
    let (rect, _) = ui.allocate_exact_size(egui::vec2(size, size), egui::Sense::hover());
    let c = rect.center();
    let r = size * 0.48;
    let top = egui::pos2(c.x, c.y - r);
    let left = egui::pos2(c.x - r * 0.92, c.y + r * 0.58);
    let right = egui::pos2(c.x + r * 0.92, c.y + r * 0.58);
    let mid = egui::pos2(c.x, c.y + r * 0.12);
    let p = palette();
    let painter = ui.painter();
    painter.add(egui::Shape::convex_polygon(
        vec![top, mid, left],
        p.accent_coral,
        Stroke::NONE,
    ));
    painter.add(egui::Shape::convex_polygon(
        vec![top, right, mid],
        p.accent_gold,
        Stroke::NONE,
    ));
    painter.add(egui::Shape::convex_polygon(
        vec![left, mid, right],
        p.accent_cyan,
        Stroke::NONE,
    ));
    painter.line_segment([top, left], Stroke::new(0.8_f32, Color32::from_white_alpha(120)));
    painter.line_segment([top, right], Stroke::new(0.8_f32, Color32::from_white_alpha(120)));
}

/// Draw the brightened Spatial Floating Atelier studio cyclorama spotlight + micro-dot drafting grid.
pub fn draw_atelier_stage_bg(painter: &egui::Painter, rect: egui::Rect, show_dots: bool) {
    let p = palette();
    painter.rect_filled(rect, CornerRadius::same(12), p.viewport_bg);
    // Soft radial studio spotlight behind the character (layered concentric translucent discs)
    let center = egui::pos2(rect.center().x, rect.top() + rect.height() * 0.44);
    let max_r = rect.width().max(rect.height()) * 0.58;
    let glow = p.stage_glow;
    for &(frac, alpha) in &[
        (1.00_f32, 22_u8),
        (0.76, 36),
        (0.54, 48),
        (0.35, 56),
        (0.20, 44),
    ] {
        painter.circle_filled(
            center,
            max_r * frac,
            Color32::from_rgba_unmultiplied(glow.r(), glow.g(), glow.b(), alpha),
        );
    }
    // Subtle studio floor horizon curve
    let floor_y = rect.top() + rect.height() * 0.80;
    painter.line_segment(
        [
            egui::pos2(rect.left() + 18.0, floor_y),
            egui::pos2(rect.right() - 18.0, floor_y),
        ],
        Stroke::new(
            1.0_f32,
            Color32::from_rgba_unmultiplied(p.border_subtle.r(), p.border_subtle.g(), p.border_subtle.b(), 85),
        ),
    );
    if show_dots {
        let step = 32.0_f32;
        let dot_color = Color32::from_rgba_unmultiplied(
            p.border_strong.r(),
            p.border_strong.g(),
            p.border_strong.b(),
            if is_dark() { 68 } else { 85 },
        );
        let mut y = rect.top() + 18.0;
        while y < rect.bottom() - 14.0 {
            let mut x = rect.left() + 18.0;
            while x < rect.right() - 14.0 {
                painter.circle_filled(egui::pos2(x, y), 1.0, dot_color);
                x += step;
            }
            y += step;
        }
    }
    painter.rect_stroke(
        rect,
        CornerRadius::same(12),
        Stroke::new(1.0_f32, p.border_subtle),
        egui::StrokeKind::Inside,
    );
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
            .corner_radius(CornerRadius::same(10)),
    );
    if selected {
        let bar = egui::Rect::from_center_size(
            egui::pos2(resp.rect.center().x, resp.rect.bottom() - 1.5),
            egui::vec2((resp.rect.width() - 16.0).max(12.0), 2.0),
        );
        ui.painter().rect_filled(bar, 1.0, p.accent_coral);
    }
    resp
}

pub fn badge(ui: &mut egui::Ui, text: &str, fg: Color32, bg: Color32) {
    egui::Frame::new()
        .fill(bg)
        .corner_radius(CornerRadius::same(6))
        .inner_margin(Margin::symmetric(6, 2))
        .show(ui, |ui| {
            ui.add(
                egui::Label::new(RichText::new(text).size(10.5).strong().color(fg))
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

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn side_panels_do_not_drift_over_120_frames_or_resizes() {
        let ctx = egui::Context::default();
        let sizes = [(1280.0_f32, 720.0_f32), (960.0, 640.0), (1920.0, 1080.0)];
        for (vw, vh) in sizes {
            reset_panel_layout(&ctx);
            let mut left_widths = Vec::new();
            let mut right_widths = Vec::new();
            let mut canvas_widths = Vec::new();

            for _ in 0..40 {
                let raw = egui::RawInput {
                    screen_rect: Some(egui::Rect::from_min_size(egui::Pos2::ZERO, egui::vec2(vw, vh))),
                    ..Default::default()
                };
                let _ = ctx.run(raw, |ctx| {
                    egui::SidePanel::left("spaces")
                        .resizable(false)
                        .exact_width(83.0)
                        .show(ctx, |ui| {
                            ui.label("nav");
                        });
                    let frame = side_panel_frame();
                    let (ld, lr) = side_panel_bounds(ctx, 260.0, 196.0, 340.0, true);
                    let l_resp = egui::SidePanel::left("rig-left")
                        .default_width(ld)
                        .width_range(lr)
                        .frame(frame)
                        .show(ctx, |ui| {
                            ui.label("left panel content that must not push panel wider");
                        });
                    let (rd, rr) = side_panel_bounds(ctx, 276.0, 200.0, 350.0, true);
                    let r_resp = egui::SidePanel::right("rig-right")
                        .default_width(rd)
                        .width_range(rr)
                        .frame(frame)
                        .show(ctx, |ui| {
                            ui.label("right panel content");
                        });
                    let c_resp = egui::CentralPanel::default().show(ctx, |ui| {
                        ui.label("character canvas");
                    });
                    left_widths.push(l_resp.response.rect.width());
                    right_widths.push(r_resp.response.rect.width());
                    canvas_widths.push(c_resp.response.rect.width());
                });
            }

            // Skip first 2 layout settle frames; widths must stay rock-steady with zero runaway drift
            let l0 = left_widths[2];
            let l_last = left_widths[left_widths.len() - 1];
            let r0 = right_widths[2];
            let r_last = right_widths[right_widths.len() - 1];
            assert!(
                (l_last - l0).abs() <= 0.5,
                "left sidebar drifted on {vw}x{vh}: {l0} -> {l_last}"
            );
            assert!(
                (r_last - r0).abs() <= 0.5,
                "right sidebar drifted on {vw}x{vh}: {r0} -> {r_last}"
            );
            let min_canvas = canvas_widths.iter().copied().fold(f32::INFINITY, f32::min);
            assert!(
                min_canvas >= (vw * 0.36).max(320.0),
                "central canvas crushed on {vw}x{vh}: {min_canvas}"
            );
        }
    }
}

