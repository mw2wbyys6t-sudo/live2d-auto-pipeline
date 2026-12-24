use std::{path::PathBuf, sync::Arc};

use eframe::egui::{self, Color32, CornerRadius, Margin, RichText, Stroke};

// Brand tokens matched exactly to mascot.png backdrop ([19, 18, 40]) for seamless framing.
pub const BG_CANVAS: Color32 = Color32::from_rgb(19, 18, 40);
pub const BG_SURFACE: Color32 = Color32::from_rgb(26, 24, 49);
pub const BG_CARD: Color32 = Color32::from_rgb(31, 28, 57);
pub const BG_ELEVATED: Color32 = Color32::from_rgb(40, 36, 71);
pub const BG_HOVER: Color32 = Color32::from_rgb(55, 48, 94);
pub const BG_ACTIVE: Color32 = Color32::from_rgb(76, 61, 128);

pub const BORDER_SUBTLE: Color32 = Color32::from_rgb(52, 46, 86);
pub const BORDER_STRONG: Color32 = Color32::from_rgb(78, 67, 124);

pub const ACCENT_CORAL: Color32 = Color32::from_rgb(244, 136, 173);
pub const ACCENT_CORAL_DARK: Color32 = Color32::from_rgb(30, 22, 46);
pub const ACCENT_LAVENDER: Color32 = Color32::from_rgb(159, 138, 245);
pub const ACCENT_LAVENDER_BG: Color32 = Color32::from_rgb(56, 46, 98);
pub const ACCENT_CYAN: Color32 = Color32::from_rgb(56, 211, 224);

pub const TEXT_PRIMARY: Color32 = Color32::from_rgb(240, 237, 250);
pub const TEXT_SECONDARY: Color32 = Color32::from_rgb(190, 182, 214);
pub const TEXT_MUTED: Color32 = Color32::from_rgb(138, 130, 168);

pub const STATUS_OK: Color32 = Color32::from_rgb(84, 214, 168);
pub const STATUS_WARN: Color32 = Color32::from_rgb(245, 194, 107);
pub const STATUS_ERR: Color32 = Color32::from_rgb(246, 132, 156);
pub const STATUS_ERR_BG: Color32 = Color32::from_rgb(68, 28, 44);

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
}

pub fn install_theme(ctx: &egui::Context) {
    install_theme_mode(ctx, ThemeMode::Dark);
}

pub fn install_theme_mode(ctx: &egui::Context, mode: ThemeMode) {
    let mut visuals = match mode {
        ThemeMode::Dark => {
            let mut v = egui::Visuals::dark();
            v.dark_mode = true;
            v.override_text_color = Some(TEXT_PRIMARY);
            v.panel_fill = BG_SURFACE;
            v.window_fill = BG_CARD;
            v.extreme_bg_color = BG_CANVAS;
            v.faint_bg_color = Color32::from_rgb(35, 32, 64);
            v.hyperlink_color = ACCENT_LAVENDER;
            v.error_fg_color = STATUS_ERR;
            v.warn_fg_color = STATUS_WARN;
            v.selection.bg_fill = Color32::from_rgb(88, 69, 150);
            v.selection.stroke = Stroke::new(1.0_f32, ACCENT_LAVENDER);
            v.window_stroke = Stroke::new(1.0_f32, BORDER_SUBTLE);
            v.widgets.noninteractive.bg_fill = BG_CARD;
            v.widgets.noninteractive.bg_stroke = Stroke::new(1.0_f32, BORDER_SUBTLE);
            v.widgets.noninteractive.fg_stroke = Stroke::new(1.0_f32, TEXT_SECONDARY);
            v.widgets.inactive.bg_fill = BG_ELEVATED;
            v.widgets.inactive.weak_bg_fill = BG_ELEVATED;
            v.widgets.inactive.bg_stroke = Stroke::new(1.0_f32, BORDER_SUBTLE);
            v.widgets.inactive.fg_stroke = Stroke::new(1.0_f32, TEXT_PRIMARY);
            v.widgets.hovered.bg_fill = BG_HOVER;
            v.widgets.hovered.weak_bg_fill = BG_HOVER;
            v.widgets.hovered.bg_stroke = Stroke::new(1.0_f32, BORDER_STRONG);
            v.widgets.hovered.fg_stroke = Stroke::new(1.0_f32, TEXT_PRIMARY);
            v.widgets.active.bg_fill = BG_ACTIVE;
            v.widgets.active.weak_bg_fill = BG_ACTIVE;
            v.widgets.active.bg_stroke = Stroke::new(1.0_f32, ACCENT_LAVENDER);
            v.widgets.active.fg_stroke = Stroke::new(1.0_f32, TEXT_PRIMARY);
            v
        }
        ThemeMode::Light => {
            let mut v = egui::Visuals::light();
            v.dark_mode = false;
            v.panel_fill = Color32::from_rgb(245, 243, 250);
            v.window_fill = Color32::from_rgb(252, 251, 255);
            v.extreme_bg_color = Color32::from_rgb(233, 229, 244);
            v.faint_bg_color = Color32::from_rgb(239, 236, 247);
            v.hyperlink_color = Color32::from_rgb(98, 72, 194);
            v.selection.bg_fill = Color32::from_rgb(214, 204, 248);
            v.selection.stroke = Stroke::new(1.0_f32, Color32::from_rgb(112, 86, 210));
            v.window_stroke = Stroke::new(1.0_f32, Color32::from_rgb(206, 200, 224));
            v.widgets.inactive.corner_radius = CornerRadius::same(7);
            v
        }
    };

    visuals.window_corner_radius = CornerRadius::same(10);
    visuals.menu_corner_radius = CornerRadius::same(8);
    visuals.widgets.noninteractive.corner_radius = CornerRadius::same(6);
    visuals.widgets.inactive.corner_radius = CornerRadius::same(7);
    visuals.widgets.hovered.corner_radius = CornerRadius::same(7);
    visuals.widgets.active.corner_radius = CornerRadius::same(7);

    ctx.set_visuals(visuals);
    ctx.style_mut(|style| {
        style.spacing.item_spacing = egui::vec2(8.0, 6.0);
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
    egui::Frame::new()
        .fill(BG_CARD)
        .stroke(Stroke::new(1.0_f32, BORDER_SUBTLE))
        .corner_radius(CornerRadius::same(10))
        .inner_margin(Margin::same(12))
}

pub fn elevated_card_frame(bg: Color32) -> egui::Frame {
    egui::Frame::new()
        .fill(bg)
        .stroke(Stroke::new(1.0_f32, BORDER_SUBTLE))
        .corner_radius(CornerRadius::same(12))
        .inner_margin(Margin::same(16))
}

pub fn primary_button(label: &str) -> egui::Button<'_> {
    egui::Button::new(RichText::new(label).strong().color(ACCENT_CORAL_DARK))
        .fill(ACCENT_CORAL)
        .stroke(Stroke::NONE)
        .corner_radius(CornerRadius::same(8))
}

pub fn accent_outline_button(label: &str) -> egui::Button<'_> {
    egui::Button::new(RichText::new(label).strong().color(TEXT_PRIMARY))
        .fill(ACCENT_LAVENDER_BG)
        .stroke(Stroke::new(1.0_f32, ACCENT_LAVENDER))
        .corner_radius(CornerRadius::same(8))
}

pub fn badge(ui: &mut egui::Ui, text: &str, fg: Color32, bg: Color32) {
    egui::Frame::new()
        .fill(bg)
        .corner_radius(CornerRadius::same(5))
        .inner_margin(Margin::symmetric(6, 2))
        .show(ui, |ui| {
            ui.label(RichText::new(text).size(11.0).strong().color(fg));
        });
}

pub fn status_pill(ui: &mut egui::Ui, ok: Option<bool>, text: &str) -> egui::Response {
    let dot_color = match ok {
        Some(true) => STATUS_OK,
        Some(false) => STATUS_WARN,
        None => TEXT_MUTED,
    };
    egui::Frame::new()
        .fill(Color32::from_rgb(30, 27, 54))
        .stroke(Stroke::new(1.0_f32, BORDER_SUBTLE))
        .corner_radius(CornerRadius::same(10))
        .inner_margin(Margin::symmetric(8, 2))
        .show(ui, |ui| {
            ui.horizontal(|ui| {
                ui.spacing_mut().item_spacing.x = 5.0;
                let (dot_rect, _) =
                    ui.allocate_exact_size(egui::vec2(6.0, 6.0), egui::Sense::hover());
                ui.painter().circle_filled(dot_rect.center(), 3.0, dot_color);
                ui.label(RichText::new(text).size(11.0).color(TEXT_SECONDARY));
            });
        })
        .response
}

pub fn draw_checkerboard(painter: &egui::Painter, image_rect: egui::Rect, step: f32) {
    let visible = painter.clip_rect();
    let start = ((visible.min - image_rect.min) / step).floor();
    let end = ((visible.max - image_rect.min) / step).ceil();
    for y in start.y as i32..end.y as i32 {
        for x in start.x as i32..end.x as i32 {
            let cell = image_rect.min + egui::vec2(x as f32, y as f32) * step;
            let shade = if (x + y).rem_euclid(2) == 0 {
                (29, 27, 46)
            } else {
                (40, 37, 62)
            };
            painter.rect_filled(
                egui::Rect::from_min_size(cell, egui::Vec2::splat(step)),
                0.0,
                Color32::from_rgb(shade.0, shade.1, shade.2),
            );
        }
    }
}
