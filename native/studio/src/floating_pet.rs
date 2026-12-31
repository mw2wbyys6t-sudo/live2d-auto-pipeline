//! Native transparent, borderless, always-on-top floating desktop pet window.
//!
//! Renders the user's rigged 2.5D character directly on the OS desktop via
//! `egui::ViewportBuilder` (`decorations(false)`, `transparent(true)`,
//! `always_on_top`, `mouse_passthrough`) at 60 FPS with free, smooth movement:
//!   - Autonomous smooth patrol along taskbar / screen bottom
//!   - Free mouse drag anywhere on screen + gravity fall & soft landing
//!   - Parabolic jump on double-click / trigger
//!   - Screen-edge peek / hide without stealing focus
//!   - Head-stroke interaction & floating speech bubble
//!   - Horizontal acceleration feeds directly into XPBD hair/skirt physics
//!
//! All production paths are panic-free (checked by check_native_redlines.py).

use std::time::Instant;

use eframe::egui::{self, Color32, CornerRadius, Pos2, Rect, RichText, Stroke, Vec2, ViewportBuilder, ViewportCommand, ViewportId};

use crate::{live_preview::LivePreview, param_mixer::ExpressionPreset, theme};

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub enum PetLocomotion {
    #[default]
    Idle,
    Walk,
    Drag,
    Fall,
    Sit,
    Jump,
    PeekEdge,
    Stroke,
}

impl PetLocomotion {
    pub fn label_zh(self) -> &'static str {
        match self {
            Self::Idle => "待机",
            Self::Walk => "自由漫步",
            Self::Drag => "被提起",
            Self::Fall => "下落缓冲",
            Self::Sit => "边缘坐姿",
            Self::Jump => "跳跃",
            Self::PeekEdge => "侧边探头",
            Self::Stroke => "摸头开心",
        }
    }
}

pub struct FloatingPetHost {
    pub open: bool,
    pub topmost: bool,
    pub click_through: bool,
    pub auto_roam: bool,
    pub character_name: String,
    pub speech_bubble: String,
    pub bubble_until: Option<Instant>,
    pub state: PetLocomotion,
    /// Current OS outer window position (logical px).
    pub pos: Pos2,
    pub vel: Vec2,
    pub size: Vec2,
    /// Desktop work area bounds (updated dynamically from monitor_size when available).
    pub screen_size: Vec2,
    pub facing: f32, // -1.0 left, +1.0 right
    state_timer: f32,
    walk_phase: f32,
    stroke_acc: f32,
    last_tick: Option<Instant>,
    dragging_offset: Option<Vec2>,
    pub request_focus_studio: bool,
}

impl Default for FloatingPetHost {
    fn default() -> Self {
        Self {
            open: false,
            topmost: true,
            click_through: false,
            auto_roam: true,
            character_name: "Nona".into(),
            speech_bubble: String::new(),
            bubble_until: None,
            state: PetLocomotion::Walk,
            pos: Pos2::new(720.0, 520.0),
            vel: Vec2::new(56.0, 0.0),
            size: Vec2::new(320.0, 420.0),
            screen_size: Vec2::new(1440.0, 860.0),
            facing: 1.0,
            state_timer: 0.0,
            walk_phase: 0.0,
            stroke_acc: 0.0,
            last_tick: None,
            dragging_offset: None,
            request_focus_studio: false,
        }
    }
}

impl FloatingPetHost {
    pub fn launch(&mut self, name: &str, topmost: bool, click_through: bool) {
        if !name.trim().is_empty() {
            self.character_name = name.trim().to_string();
        }
        self.topmost = topmost;
        self.click_through = click_through;
        self.open = true;
        self.state = if self.auto_roam {
            PetLocomotion::Walk
        } else {
            PetLocomotion::Idle
        };
        self.state_timer = 0.0;
        self.last_tick = Some(Instant::now());
        self.say("我出来到桌面啦！拖我到任意位置，或者让我自己溜达~", 4.5);
    }

    pub fn close(&mut self) {
        self.open = false;
        self.dragging_offset = None;
    }

    pub fn say(&mut self, text: &str, seconds: f32) {
        self.speech_bubble = text.to_string();
        self.bubble_until = Some(
            Instant::now()
                + std::time::Duration::from_millis((seconds.clamp(1.0, 12.0) * 1000.0) as u64),
        );
    }

    pub fn trigger_jump(&mut self) {
        self.state = PetLocomotion::Jump;
        self.vel.y = -460.0;
        self.vel.x = self.facing * 110.0;
        self.state_timer = 0.0;
    }

    pub fn trigger_peek_edge(&mut self) {
        self.state = PetLocomotion::PeekEdge;
        self.vel = Vec2::ZERO;
        self.state_timer = 0.0;
        self.pos.x = (self.screen_size.x - self.size.x * 0.55).max(0.0);
        self.say("悄悄探个头看你在忙什么~", 3.2);
    }

    /// Deterministic fixed-capped physics & autonomous locomotion step (unit-testable).
    pub fn step_locomotion(&mut self, dt_raw: f32) -> (f32, f32, f32) {
        let dt = dt_raw.clamp(0.001, 0.05);
        self.state_timer += dt;

        let floor_y = (self.screen_size.y - self.size.y - 44.0).max(0.0);
        let max_x = (self.screen_size.x - self.size.x).max(0.0);

        let mut head_yaw_bias = 0.0f32;
        let mut body_lean = 0.0f32;
        let mut bob_y = 0.0f32;

        match self.state {
            PetLocomotion::Idle => {
                self.vel *= (1.0 - 8.0 * dt).max(0.0);
                self.pos.y += (floor_y - self.pos.y) * (10.0 * dt).min(1.0);
                if self.auto_roam && self.state_timer >= 3.6 {
                    self.state = PetLocomotion::Walk;
                    self.state_timer = 0.0;
                    if self.pos.x <= 40.0 {
                        self.facing = 1.0;
                    } else if self.pos.x >= max_x - 40.0 {
                        self.facing = -1.0;
                    }
                }
            }
            PetLocomotion::Walk => {
                let target_vx = self.facing * 78.0;
                self.vel.x += (target_vx - self.vel.x) * (6.0 * dt).min(1.0);
                self.pos.x += self.vel.x * dt;
                self.pos.y += (floor_y - self.pos.y) * (10.0 * dt).min(1.0);
                self.walk_phase += dt * 5.2;
                bob_y = self.walk_phase.sin().abs() * -5.5;
                head_yaw_bias = self.facing * 14.0;
                body_lean = self.facing * 4.5;

                if self.pos.x <= 16.0 {
                    self.pos.x = 16.0;
                    self.facing = 1.0;
                } else if self.pos.x >= max_x - 16.0 {
                    self.pos.x = (max_x - 16.0).max(16.0);
                    self.facing = -1.0;
                }

                if !self.auto_roam {
                    self.state = PetLocomotion::Idle;
                    self.state_timer = 0.0;
                } else if self.state_timer >= 6.5 {
                    self.state = PetLocomotion::Idle;
                    self.state_timer = 0.0;
                }
            }
            PetLocomotion::Drag => {
                head_yaw_bias = (self.vel.x * 0.08).clamp(-22.0, 22.0);
                body_lean = (self.vel.x * 0.04).clamp(-12.0, 12.0);
            }
            PetLocomotion::Fall | PetLocomotion::Jump => {
                self.vel.y += 1180.0 * dt;
                self.pos.x = (self.pos.x + self.vel.x * dt).clamp(0.0, max_x);
                self.pos.y += self.vel.y * dt;
                self.vel.x *= (1.0 - 1.8 * dt).max(0.0);
                head_yaw_bias = (self.vel.x * 0.09).clamp(-20.0, 20.0);
                body_lean = (self.vel.x * 0.03).clamp(-8.0, 8.0);
                if self.pos.y >= floor_y {
                    self.pos.y = floor_y;
                    self.vel = Vec2::ZERO;
                    self.state = if self.auto_roam {
                        PetLocomotion::Walk
                    } else {
                        PetLocomotion::Idle
                    };
                    self.state_timer = 0.0;
                }
            }
            PetLocomotion::Sit => {
                self.vel = Vec2::ZERO;
                head_yaw_bias = (self.state_timer * 0.7).sin() * 10.0;
            }
            PetLocomotion::PeekEdge => {
                let target_x = (self.screen_size.x - self.size.x * 0.52).max(0.0);
                self.pos.x += (target_x - self.pos.x) * (8.0 * dt).min(1.0);
                head_yaw_bias = -18.0;
                body_lean = -8.0;
                if self.state_timer >= 6.0 && self.auto_roam {
                    self.facing = -1.0;
                    self.state = PetLocomotion::Walk;
                    self.state_timer = 0.0;
                }
            }
            PetLocomotion::Stroke => {
                self.vel *= (1.0 - 10.0 * dt).max(0.0);
                bob_y = (self.state_timer * 9.0).sin() * 2.5;
                if self.state_timer >= 2.2 {
                    self.state = if self.auto_roam {
                        PetLocomotion::Walk
                    } else {
                        PetLocomotion::Idle
                    };
                    self.state_timer = 0.0;
                }
            }
        }

        if !self.pos.x.is_finite() {
            self.pos.x = 320.0;
        }
        if !self.pos.y.is_finite() {
            self.pos.y = floor_y;
        }
        (head_yaw_bias, body_lean, bob_y)
    }

    /// Render the independent transparent OS floating window when `self.open` is true.
    pub fn show(&mut self, ctx: &egui::Context, live_preview: &mut LivePreview) {
        if !self.open {
            return;
        }
        if let Some(monitor) = ctx.input(|i| i.viewport().monitor_size)
            && monitor.x >= 640.0
            && monitor.y >= 480.0
        {
            self.screen_size = monitor;
        }

        let now = Instant::now();
        let dt = self
            .last_tick
            .map(|prev| now.duration_since(prev).as_secs_f32())
            .unwrap_or(1.0 / 60.0);
        self.last_tick = Some(now);

        let (yaw_bias, body_lean, bob_y) = self.step_locomotion(dt);

        if self.bubble_until.is_some_and(|until| now >= until) {
            self.speech_bubble.clear();
            self.bubble_until = None;
        }

        let mut builder = ViewportBuilder::default()
            .with_title(format!("{} — Pygmalion 桌宠", self.character_name))
            .with_decorations(false)
            .with_transparent(true)
            .with_resizable(false)
            .with_taskbar(false)
            .with_inner_size(self.size)
            .with_position(self.pos)
            .with_mouse_passthrough(self.click_through);
        if self.topmost {
            builder = builder.with_always_on_top();
        }

        let id = ViewportId::from_hash_of("pygmalion-floating-desktop-pet");
        ctx.show_viewport_immediate(id, builder, |pet_ctx, _class| {
            // Smoothly update OS window position each frame when moving freely
            if !matches!(self.state, PetLocomotion::Drag) {
                pet_ctx.send_viewport_cmd(ViewportCommand::OuterPosition(Pos2::new(
                    self.pos.x,
                    (self.pos.y + bob_y).max(0.0),
                )));
            }
            pet_ctx.send_viewport_cmd(ViewportCommand::MousePassthrough(self.click_through));

            // Feed locomotion sway into LivePreview parameters cleanly
            live_preview.params.angle_x = yaw_bias;
            live_preview.params.angle_z = body_lean;
            live_preview.params.body_angle_x = body_lean * 0.9;
            if self.state == PetLocomotion::Stroke {
                live_preview.set_expression(ExpressionPreset::Happy);
            }
            live_preview.tick(pet_ctx, true);

            let frame = egui::Frame::new().fill(Color32::TRANSPARENT);
            egui::CentralPanel::default().frame(frame).show(pet_ctx, |ui| {
                let full_rect = ui.max_rect();
                let resp = ui.allocate_rect(full_rect, egui::Sense::click_and_drag());

                // Free drag anywhere across desktop
                if resp.drag_started() {
                    self.state = PetLocomotion::Drag;
                    self.state_timer = 0.0;
                    self.dragging_offset = pet_ctx.input(|i| i.pointer.interact_pos()).map(|p| p.to_vec2());
                }
                if resp.dragged() {
                    let delta = resp.drag_delta();
                    self.pos += delta;
                    self.vel = delta / dt.max(0.008);
                    pet_ctx.send_viewport_cmd(ViewportCommand::OuterPosition(self.pos));
                }
                if resp.drag_stopped() {
                    self.dragging_offset = None;
                    self.state = PetLocomotion::Fall;
                    self.state_timer = 0.0;
                }
                if resp.double_clicked() {
                    self.trigger_jump();
                    self.say("跳起来啦！", 2.0);
                }

                // Head-stroke detection in upper 38% of character window
                if let Some(hover_pos) = resp.hover_pos() {
                    let rel_y = (hover_pos.y - full_rect.top()) / full_rect.height().max(1.0);
                    if rel_y < 0.38 {
                        let motion = pet_ctx.input(|i| i.pointer.delta().length());
                        if motion > 2.5 {
                            self.stroke_acc += motion;
                            if self.stroke_acc > 120.0 {
                                self.stroke_acc = 0.0;
                                self.state = PetLocomotion::Stroke;
                                self.state_timer = 0.0;
                                self.say("嘿嘿，摸头好舒服~", 2.6);
                            }
                        }
                    }
                    // Cursor gaze inside floating pet window
                    let nx = ((hover_pos.x - full_rect.center().x) / (full_rect.width() * 0.5)).clamp(-1.0, 1.0);
                    let ny = ((hover_pos.y - full_rect.center().y) / (full_rect.height() * 0.5)).clamp(-1.0, 1.0);
                    live_preview.params.eyeball_x = nx;
                    live_preview.params.eyeball_l_x = nx;
                    live_preview.params.eyeball_r_x = nx;
                    live_preview.params.eyeball_y = -ny;
                }

                // Draw live 2.5D character directly with transparent background
                let char_rect = Rect::from_min_max(
                    Pos2::new(full_rect.left() + 12.0, full_rect.top() + 44.0),
                    Pos2::new(full_rect.right() - 12.0, full_rect.bottom() - 36.0),
                );
                let painter = ui.painter_at(char_rect);
                if live_preview.has_layers() {
                    live_preview.paint(&painter, char_rect, 1.0, false, false);
                } else {
                    painter.text(
                        char_rect.center(),
                        egui::Align2::CENTER_CENTER,
                        "请先在工作台载入或分层角色",
                        egui::FontId::proportional(13.0),
                        Color32::WHITE,
                    );
                }

                // Floating dark-glass speech bubble
                if !self.speech_bubble.is_empty() {
                    let bubble_rect = Rect::from_min_size(
                        Pos2::new(full_rect.left() + 10.0, full_rect.top() + 4.0),
                        Vec2::new(full_rect.width() - 20.0, 36.0),
                    );
                    ui.painter().rect(
                        bubble_rect,
                        CornerRadius::same(12),
                        Color32::from_rgba_unmultiplied(20, 23, 34, 232),
                        Stroke::new(1.0_f32, theme::accent_lavender()),
                        egui::StrokeKind::Inside,
                    );
                    ui.painter().text(
                        bubble_rect.center(),
                        egui::Align2::CENTER_CENTER,
                        &self.speech_bubble,
                        egui::FontId::proportional(11.5),
                        Color32::from_rgb(238, 242, 255),
                    );
                }

                // Compact hover quick-control pill along bottom edge
                if resp.hovered() || self.state == PetLocomotion::Idle {
                    let bar_rect = Rect::from_min_size(
                        Pos2::new(full_rect.left() + 14.0, full_rect.bottom() - 30.0),
                        Vec2::new(full_rect.width() - 28.0, 26.0),
                    );
                    ui.painter().rect(
                        bar_rect,
                        CornerRadius::same(13),
                        Color32::from_rgba_unmultiplied(18, 20, 28, 224),
                        Stroke::new(1.0_f32, Color32::from_rgb(56, 62, 82)),
                        egui::StrokeKind::Inside,
                    );
                    ui.scope_builder(egui::UiBuilder::new().max_rect(bar_rect.shrink2(Vec2::new(8.0, 2.0))), |ui| {
                        ui.horizontal_centered(|ui| {
                            ui.spacing_mut().item_spacing.x = 5.0;
                            ui.label(
                                RichText::new(self.state.label_zh())
                                    .size(10.5)
                                    .color(theme::status_ok()),
                            );
                            if ui.small_button(if self.auto_roam { "停步" } else { "漫步" }).clicked() {
                                self.auto_roam = !self.auto_roam;
                                self.state = if self.auto_roam { PetLocomotion::Walk } else { PetLocomotion::Idle };
                            }
                            if ui.small_button("跳").clicked() {
                                self.trigger_jump();
                            }
                            if ui.small_button("探头").clicked() {
                                self.trigger_peek_edge();
                            }
                            if ui.small_button("穿透").clicked() {
                                self.click_through = !self.click_through;
                            }
                            if ui.small_button("回台").clicked() {
                                self.request_focus_studio = true;
                            }
                            if ui.small_button("×").clicked() {
                                self.open = false;
                            }
                        });
                    });
                }

                // Right-click context menu
                resp.context_menu(|ui| {
                    if ui.button(if self.auto_roam { "暂停自主漫步" } else { "开启自由漫步" }).clicked() {
                        self.auto_roam = !self.auto_roam;
                        ui.close();
                    }
                    if ui.button("跳一下").clicked() {
                        self.trigger_jump();
                        ui.close();
                    }
                    if ui.button("坐姿待机").clicked() {
                        self.state = PetLocomotion::Sit;
                        self.state_timer = 0.0;
                        ui.close();
                    }
                    if ui.button("屏幕右侧探头").clicked() {
                        self.trigger_peek_edge();
                        ui.close();
                    }
                    if ui.button(if self.click_through { "取消鼠标穿透" } else { "开启鼠标穿透" }).clicked() {
                        self.click_through = !self.click_through;
                        ui.close();
                    }
                    ui.separator();
                    if ui.button("返回 Pygmalion 工作台").clicked() {
                        self.request_focus_studio = true;
                        ui.close();
                    }
                    if ui.button("关闭桌面浮窗").clicked() {
                        self.open = false;
                        ui.close();
                    }
                });
            });

            if pet_ctx.input(|i| i.viewport().close_requested()) {
                self.open = false;
            }
            pet_ctx.request_repaint_after(std::time::Duration::from_millis(16));
        });
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn autonomous_walk_moves_smoothly_and_bounces_at_edges() {
        let mut host = FloatingPetHost::default();
        host.screen_size = Vec2::new(1000.0, 700.0);
        host.pos = Pos2::new(300.0, 236.0);
        host.facing = 1.0;
        host.state = PetLocomotion::Walk;
        host.auto_roam = true;

        let start_x = host.pos.x;
        for _ in 0..30 {
            host.step_locomotion(1.0 / 60.0);
        }
        assert!(host.pos.x > start_x);
        // Push to right edge and ensure reversal
        host.pos.x = 670.0;
        host.vel.x = 120.0;
        host.step_locomotion(0.05);
        assert_eq!(host.facing, -1.0);
    }

    #[test]
    fn fall_applies_gravity_and_lands_on_floor_without_nan() {
        let mut host = FloatingPetHost::default();
        host.screen_size = Vec2::new(1280.0, 720.0);
        host.pos = Pos2::new(400.0, 40.0);
        host.state = PetLocomotion::Fall;
        host.auto_roam = false;
        let floor_y = host.screen_size.y - host.size.y - 44.0;

        for _ in 0..120 {
            host.step_locomotion(1.0 / 60.0);
        }
        assert!((host.pos.y - floor_y).abs() < 1.0);
        assert_eq!(host.state, PetLocomotion::Idle);
        assert!(host.pos.x.is_finite() && host.pos.y.is_finite());
    }
}
