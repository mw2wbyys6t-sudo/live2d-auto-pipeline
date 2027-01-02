//! Panel geometry is user state. Never feed the intrinsic size of a card, a
//! rebuilt tree, or an image back into the size of the next frame.
use eframe::egui::*;
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
#[serde(default)]
pub struct Preferences {
    extents: BTreeMap<String, f32>,
    visible: BTreeMap<String, (bool, bool)>,
}
#[derive(Clone, Default)]
struct Session {
    stage: String,
    state: Preferences,
    dirty: bool,
    drag: Option<(Id, f32)>,
    last: (bool, bool),
}
fn key() -> Id {
    Id::new("studio.geometry.v1")
}
fn session(ctx: &Context) -> Session {
    ctx.data(|d| d.get_temp(key()).unwrap_or_default())
}
fn put(ctx: &Context, s: Session) {
    ctx.data_mut(|d| d.insert_temp(key(), s));
}

pub fn begin(st: &mut crate::Studio, ctx: &Context) {
    let mut cur = session(ctx);
    let stage = if st.home {
        "home".into()
    } else {
        format!("{:?}", st.stage.normalized())
    };
    if cur.stage == stage {
        return;
    }
    if cur.stage.is_empty() {
        cur.state = st.settings.panels.clone();
        cur.state
            .extents
            .retain(|k, v| k.len() < 60 && v.is_finite() && *v >= 72. && *v <= 600.);
        cur.last = (st.settings.show_left_panel, st.settings.show_right_panel);
    }
    cur.drag = None;
    if stage != "home" {
        let visibility = cur.state.visible.get(&stage).copied().unwrap_or_else(|| {
            if cur.state.visible.is_empty() {
                cur.last
            } else {
                (true, true)
            }
        });
        cur.last = visibility;
        (st.settings.show_left_panel, st.settings.show_right_panel) = visibility;
        st.atelier.focus = None;
    }
    cur.stage = stage;
    put(ctx, cur);
}

pub fn finish(st: &mut crate::Studio, ctx: &Context) {
    let mut cur = session(ctx);
    let visible = (st.settings.show_left_panel, st.settings.show_right_panel);
    if !st.home && cur.stage == format!("{:?}", st.stage.normalized()) && visible != cur.last {
        cur.last = visible;
        cur.state.visible.insert(cur.stage.clone(), visible);
        cur.dirty = true;
    }
    if !ctx.input(|i| i.pointer.primary_down() && i.focused && i.pointer.latest_pos().is_some()) {
        cur.drag = None;
    }
    if cur.dirty && cur.drag.is_none() {
        st.settings.panels = cur.state.clone();
        cur.dirty = false;
        st.persist_settings();
    }
    put(ctx, cur);
}

pub fn reset(st: &mut crate::Studio, ctx: &Context) {
    let mut cur = session(ctx);
    cur.state
        .extents
        .retain(|k, _| !k.starts_with(&format!("{}/", cur.stage)));
    cur.state.visible.remove(&cur.stage);
    cur.last = (true, true);
    cur.drag = None;
    cur.dirty = true;
    st.settings.show_left_panel = true;
    st.settings.show_right_panel = true;
    st.settings.show_log_drawer = false;
    st.show_timeline_drawer = false;
    st.atelier.focus = None;
    put(ctx, cur);
    ctx.request_repaint();
}

#[derive(Clone, Copy, PartialEq)]
enum Edge {
    Left,
    Right,
    Bottom,
}
fn bounds(edge: Edge, name: &str, screen: Vec2, remaining: Vec2) -> (f32, f32, f32) {
    let w = (screen.x - 83.).max(0.);
    let compact = w < 1000.;
    let (lo, base, hi): (f32, f32, f32) = match (edge, name) {
        (Edge::Bottom, "log-drawer") => (72., 140., screen.y.mul_add(0.26, 0.).min(320.)),
        (Edge::Bottom, _) => (102., 186., (screen.y * 0.36).min(360.)),
        (Edge::Left, "production-left") => (
            200.,
            if compact { 246. } else { 318. },
            (w * 0.42).min(440.),
        ),
        (Edge::Left, _) => (
            166.,
            if compact {
                (w * 0.23).clamp(170., 222.)
            } else {
                248.
            },
            (w * 0.294).min(420.),
        ),
        (Edge::Right, "properties") => (
            210.,
            if compact {
                (w * 0.30).clamp(218., 285.)
            } else {
                316.
            },
            (w * 0.355).min(480.),
        ),
        (Edge::Right, _) => (
            205.,
            if compact {
                (w * 0.29).clamp(211., 281.)
            } else {
                295.
            },
            (w * 0.345).min(460.),
        ),
    };
    let allowed = if edge == Edge::Bottom {
        remaining.y - 204.
    } else {
        remaining.x - (w * 0.40).clamp(278., 540.)
    };
    let max = hi.min(allowed).max(0.);
    (lo.min(max), base.min(max), max)
}

fn panel(ctx: &Context, name: &str, edge: Edge, frame: Frame, draw: impl FnOnce(&mut Ui)) {
    let mut cur = session(ctx);
    let remaining = ctx.available_rect();
    let (lo, base, hi) = bounds(edge, name, ctx.content_rect().size(), remaining.size());
    if hi < 42. {
        return;
    }
    let slot = format!("{}/{}", cur.stage, name);
    let preferred = cur
        .state
        .extents
        .get(&slot)
        .copied()
        .filter(|n| n.is_finite())
        .unwrap_or(base);
    let extent = preferred.clamp(lo, hi);
    let id = Id::new(name);
    let handle = id.with("user_separator");
    let body = |ui: &mut Ui| {
        let rect = ui.available_rect_before_wrap();
        // A detached child clips unbounded text without contributing a new
        // minimum width to SidePanel. The parent always reports exactly rect.
        ui.allocate_rect(rect, Sense::hover());
        let mut content = ui.new_child(UiBuilder::new().id_salt("contents").max_rect(rect));
        content.shrink_clip_rect(rect);
        let mut frame = frame;
        if rect.width() < 270. {
            frame.inner_margin = Margin::same(6);
            frame.outer_margin = Margin::symmetric(4, 5);
        }
        frame.show(&mut content, |ui| {
            let size = ui.available_size();
            ui.set_min_size(size);
            ui.spacing_mut().slider_width = ui.spacing().slider_width.min((size.x - 72.).max(68.));
            ui.spacing_mut().combo_width = ui.spacing().combo_width.min((size.x - 42.).max(60.));
            if size.x < 260. {
                ui.spacing_mut().item_spacing.x = 4.;
            }
            ScrollArea::both()
                .id_salt("overflow")
                .auto_shrink([false, false])
                .show(ui, |ui| {
                    ui.set_max_width(size.x);
                    ui.set_max_height(size.y);
                    draw(ui);
                });
        });
        let (a, b, cursor) = match edge {
            Edge::Left => (
                rect.right_top(),
                rect.right_bottom(),
                CursorIcon::ResizeHorizontal,
            ),
            Edge::Right => (
                rect.left_top(),
                rect.left_bottom(),
                CursorIcon::ResizeHorizontal,
            ),
            Edge::Bottom => (
                rect.left_top(),
                rect.right_top(),
                CursorIcon::ResizeVertical,
            ),
        };
        let zone = Rect::from_two_pos(a, b).expand(6.).intersect(rect);
        let response = ui
            .interact(zone, handle, Sense::click_and_drag())
            .on_hover_cursor(cursor);
        if response.hovered() || response.dragged() {
            ui.painter().line_segment(
                [a, b],
                Stroke::new(2.0_f32, crate::theme::accent_lavender()),
            );
        }
        if response.double_clicked() {
            cur.state.extents.remove(&slot);
            cur.drag = None;
            cur.dirty = true;
            ctx.request_repaint();
        } else {
            if response.drag_started() {
                cur.drag = Some((handle, extent));
            }
            if response.dragged()
                && let Some((source, start)) = cur.drag
                && source == handle
                && ctx.input(|i| i.focused)
            {
                let delta = response.total_drag_delta().unwrap_or_default();
                let diff = match edge {
                    Edge::Left => delta.x,
                    Edge::Right => -delta.x,
                    Edge::Bottom => -delta.y,
                };
                if diff.is_finite() {
                    cur.state.extents.insert(slot, (start + diff).clamp(lo, hi));
                    cur.dirty = true;
                    ctx.request_repaint();
                }
            }
            if response.drag_stopped() {
                cur.drag = None;
            }
        }
    };
    match edge {
        Edge::Left => {
            SidePanel::left(id)
                .resizable(false)
                .exact_width(extent)
                .frame(Frame::NONE)
                .show(ctx, body);
        }
        Edge::Right => {
            SidePanel::right(id)
                .resizable(false)
                .exact_width(extent)
                .frame(Frame::NONE)
                .show(ctx, body);
        }
        Edge::Bottom => {
            TopBottomPanel::bottom(id)
                .resizable(false)
                .exact_height(extent)
                .frame(Frame::NONE)
                .show(ctx, body);
        }
    }
    put(ctx, cur);
}
pub fn left(ctx: &Context, name: &str, frame: Frame, draw: impl FnOnce(&mut Ui)) {
    panel(ctx, name, Edge::Left, frame, draw)
}
pub fn right(ctx: &Context, name: &str, frame: Frame, draw: impl FnOnce(&mut Ui)) {
    panel(ctx, name, Edge::Right, frame, draw)
}
pub fn bottom(ctx: &Context, name: &str, frame: Frame, draw: impl FnOnce(&mut Ui)) {
    panel(ctx, name, Edge::Bottom, frame, draw)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn reserves_canvas_for_two_tools_and_drawers() {
        for w in [840., 900., 1050., 1150., 1200., 1280., 1440., 1920., 4096.] {
            for h in [560., 640., 800., 1080.] {
                let screen = vec2(w, h);
                let mut rem = screen - vec2(83., 130.);
                for (edge, name) in [
                    (Edge::Bottom, "log-drawer"),
                    (Edge::Bottom, "motion-timeline-drawer"),
                    (Edge::Left, "layers"),
                    (Edge::Right, "properties"),
                ] {
                    let (lo, def, max) = bounds(edge, name, screen, rem);
                    assert!(lo <= def && def <= max);
                    if edge == Edge::Bottom {
                        rem.y -= max
                    } else {
                        rem.x -= max
                    }
                }
                assert!(rem.x >= 278. && rem.y >= 203.);
            }
        }
    }
    #[test]
    fn content_never_drives_side_width() {
        let ctx = Context::default();
        for scale in [1., 1.25, 1.5, 2.] {
            let mut observed = None;
            for i in 0..100 {
                let mut input = RawInput {
                    screen_rect: Some(Rect::from_min_size(Pos2::ZERO, vec2(900., 600.))),
                    ..Default::default()
                };
                input
                    .viewports
                    .get_mut(&ViewportId::ROOT)
                    .unwrap()
                    .native_pixels_per_point = Some(scale);
                let _ = ctx.run(input, |c| {
                    assert_eq!(c.pixels_per_point(), scale);
                    left(c, "rig-left", Frame::default().outer_margin(8.), |ui| {
                        ui.add_sized(
                            [ui.available_width() + i as f32 * 5., 20.],
                            Button::new("A".repeat(i + 1)),
                        );
                    });
                    let width = containers::panel::PanelState::load(c, Id::new("rig-left"))
                        .unwrap()
                        .size()
                        .x;
                    let old = *observed.get_or_insert(width);
                    assert!((width - old).abs() < 1.01, "{old} -> {width}");
                });
            }
        }
    }
}
