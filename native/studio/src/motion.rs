use std::{fs, io::Write, path::Path, process::Command, sync::{Arc, mpsc}};

use eframe::egui::{self, CornerRadius, Margin, RichText, Stroke};
use serde_json::Value;
use tempfile::NamedTempFile;

use crate::{inference::Segmentation, live_preview::LivePreview, runtime_tools::Tools, theme};

mod smoothing;

const MAX_MOTION_BYTES: u64 = 8 * 1024 * 1024;

pub struct Editor {
    path: String,
    track_search: String,
    new_track_id: String,
    video_path: String,
    pub(crate) fit_video_pose: bool,
    retarget_rx: Option<mpsc::Receiver<Result<(Value, String), String>>>,
    document: Option<Value>,
    smoothing: Option<smoothing::Snapshot>,
    curve: usize,
    status: String,
    status_is_error: bool,
    playhead: f64,
    playing: bool,
    speed: f64,
    strength: f32,
}

impl Default for Editor {
    fn default() -> Self {
        Self {
            path: String::new(),
            track_search: String::new(),
            new_track_id: "ParamAngleY".into(),
            video_path: String::new(),
            fit_video_pose: false,
            retarget_rx: None,
            document: None,
            smoothing: None,
            curve: 0,
            status: "读取 .motion3.json，或点击「新建示范动作」/ 离线视频动作重定向".into(),
            status_is_error: false,
            playhead: 0.0,
            playing: false,
            speed: 1.0,
            strength: 0.8,
        }
    }
}

impl Editor {
    pub fn load_document(&mut self, doc: Value, notice: impl Into<String>) {
        self.retarget_rx = None;
        self.smoothing = None;
        self.fit_video_pose = false;
        self.document = Some(doc);
        self.curve = 0;
        self.playhead = 0.0;
        self.playing = false;
        self.set_ok(notice);
    }

    pub fn has_document(&self) -> bool {
        self.document.is_some()
    }

    /// A project snapshot owns its motion document so reopening a project does
    /// not depend on the original .motion3.json path.
    pub fn document_snapshot(&self) -> Option<Value> {
        let mut doc = self.document.clone()?;
        update_counts(&mut doc);
        Some(doc)
    }

    pub fn playhead(&self) -> f64 {
        self.playhead
    }

    pub fn restore_playhead(&mut self, playhead: f64) {
        let duration = self
            .document
            .as_ref()
            .and_then(|doc| doc["Meta"]["Duration"].as_f64())
            .unwrap_or(0.0);
        self.playhead = playhead.clamp(0.0, duration.max(0.0));
        self.playing = false;
    }

    pub fn is_playing(&self) -> bool {
        self.playing && self.document.is_some()
    }

    pub fn toggle_play(&mut self) {
        let Some(doc) = &self.document else {
            self.load_demo_motion();
            self.playing = true;
            return;
        };
        let duration = doc["Meta"]["Duration"].as_f64().unwrap_or(0.0);
        if duration > 0.0 && self.playhead >= duration {
            self.playhead = 0.0;
        }
        self.playing = !self.playing;
    }

    pub fn insert_keyframe_at_playhead(&mut self) {
        let Some(doc) = &mut self.document else {
            return;
        };
        let Some(duration) = doc["Meta"]["Duration"].as_f64().filter(|&v| v > 0.0) else {
            return;
        };
        let Some(curves) = doc["Curves"].as_array_mut() else {
            return;
        };
        if curves.is_empty() {
            return;
        }
        let idx = self.curve.min(curves.len() - 1);
        let Some(segments) = curves[idx]["Segments"].as_array_mut() else {
            return;
        };
        let Ok(points) = endpoints(segments, duration) else {
            return;
        };
        let current_val = sample(segments, &points, self.playhead).unwrap_or(0.0);
        match insert_keyframe(segments, duration, self.playhead, current_val) {
            Ok(()) => self.set_ok(format!("已在 {:.3}s 插入关键帧（I）", self.playhead)),
            Err(msg) => self.set_err(msg),
        }
    }

    pub fn load_from_path(&mut self, path: &Path) {
        self.path = path.to_string_lossy().into_owned();
        match load(path) {
            Ok(document) => {
                let count = document["Curves"].as_array().map_or(0, Vec::len);
                self.load_document(document, format!("动作已载入 · {count} 条轨道"));
            }
            Err(error) => {
                self.playing = false;
                self.set_err(error.to_string());
            }
        }
    }

    pub fn set_video_path(&mut self, path: &Path) {
        self.retarget_rx = None;
        self.video_path = path.to_string_lossy().into_owned();
        self.set_ok(format!("已选择参考视频：{}", path.display()));
    }

    pub fn parameter_frame(&self) -> Vec<(&str, f64)> {
        let Some(doc) = &self.document else {
            return Vec::new();
        };
        let Some(duration) = doc["Meta"]["Duration"].as_f64().filter(|&v| v > 0.0) else {
            return Vec::new();
        };
        doc["Curves"]
            .as_array()
            .into_iter()
            .flatten()
            .filter_map(|curve| {
                if curve["Target"].as_str() != Some("Parameter") {
                    return None;
                }
                let values = curve["Segments"].as_array()?;
                let points = endpoints(values, duration).ok()?;
                let result = sample(values, &points, self.playhead)?;
                result
                    .is_finite()
                    .then_some((curve["Id"].as_str()?, result))
            })
            .collect()
    }

    pub fn load_demo_motion(&mut self) {
        self.path.clear();
        self.load_document(sample_motion_document(), "已载入示范动作（4.0s · 4 条轨道，可直接播放、拖动曲线与增删关键帧）");
    }

    fn apply_performance_clip(&mut self, kind: &str) -> Result<(), String> {
        let document = performance_document(kind, self.strength)?;
        validate(&document).map_err(|error| error.to_string())?;
        let curves = document["Curves"].as_array().map_or(0, Vec::len);
        let duration = document["Meta"]["Duration"].as_f64().unwrap_or(0.0);
        self.path.clear();
        self.load_document(document, format!(
            "已生成性能片段 · {kind} · {duration:.1}s · {curves} 条轨道（幅度 {:.0}%，可另存）",
            self.strength * 100.0
        ));
        Ok(())
    }

    fn set_ok(&mut self, message: impl Into<String>) {
        self.status = message.into();
        self.status_is_error = false;
    }

    fn set_err(&mut self, message: impl Into<String>) {
        self.status = message.into();
        self.status_is_error = true;
    }

    #[allow(clippy::too_many_arguments)]
    pub fn draw_embedded(
        &mut self,
        ctx: &egui::Context,
        tools: &mut Tools,
        show_left: bool,
        show_right: bool,
        expert_mode: bool,
        trigger_action: &mut Option<crate::PathAction>,
        segmentation: Option<&Arc<Segmentation>>,
        live_preview: &mut LivePreview,
    ) {
        if let Some(rx) = &self.retarget_rx {
            match rx.try_recv() {
                Ok(Ok((doc, msg))) => {
                    // A new retarget must never inherit a previous clip's save path.
                    self.path.clear();
                    self.load_document(doc, msg);
                    self.fit_video_pose = true;
                }
                Ok(Err(err)) => {
                    self.retarget_rx = None;
                    self.set_err(err);
                }
                Err(mpsc::TryRecvError::Disconnected) => {
                    self.retarget_rx = None;
                    self.set_err("视频跟踪任务已中断，原动作仍保留");
                }
                Err(mpsc::TryRecvError::Empty) => {}
            }
        }
        if let Some(seg) = segmentation {
            live_preview.sync_segmentation(ctx, seg);
        }
        let panel_frame = egui::Frame::new()
            .fill(theme::bg_surface())
            .stroke(Stroke::new(1.0_f32, theme::border_subtle()))
            .inner_margin(Margin::same(10));

        // Left Panel: Motion File + Collapsible Video Retarget + Built-in Presets + Track Selector
        if show_left {
            egui::SidePanel::left("motion-left")
                .default_width(244.0)
                .frame(panel_frame)
                .show(ctx, |ui| {
                    theme::card_frame().show(ui, |ui| {
                        ui.horizontal(|ui| {
                            ui.label(RichText::new("动作文件").size(12.5).strong());
                            ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                                if ui
                                    .small_button("浏览…")
                                    .on_hover_text("浏览本地 .motion3.json 动作文件（也支持直接拖入窗口）")
                                    .clicked()
                                {
                                    *trigger_action = Some(crate::PathAction::MotionFile);
                                }
                            });
                        });
                        ui.add_space(3.0);
                        ui.add(
                            egui::TextEdit::singleline(&mut self.path)
                                .hint_text("输入或浏览 .motion3.json 路径…")
                                .desired_width(f32::INFINITY),
                        );
                        ui.add_space(3.0);
                        ui.horizontal(|ui| {
                            let has_path = !self.path.trim().is_empty();
                            if ui
                                .add_enabled(has_path, theme::primary_btn("读取动作", has_path))
                                .on_disabled_hover_text("请先输入路径、点击「浏览…」，或直接新建示范动作")
                                .clicked()
                            {
                                let p = std::path::PathBuf::from(self.path.trim());
                                self.load_from_path(&p);
                            }
                            if ui
                                .add_enabled(
                                    self.document.is_some() && has_path,
                                    egui::Button::new("另存"),
                                )
                                .on_disabled_hover_text("需加载动作并填写保存路径")
                                .clicked()
                            {
                                let res = self
                                    .document
                                    .as_ref()
                                    .ok_or_else(|| "当前没有可保存的动作".into())
                                    .and_then(|doc| save(Path::new(self.path.trim()), doc));
                                match res {
                                    Ok(()) => self.set_ok("动作已保存"),
                                    Err(error) => self.set_err(error.to_string()),
                                }
                            }
                        });
                        ui.add_space(3.0);
                        if ui
                            .add(
                                theme::outline_btn("新建示范动作", true)
                                    .min_size(egui::vec2(ui.available_width(), 26.0)),
                            )
                            .clicked()
                        {
                            self.load_demo_motion();
                        }
                    });

                    ui.add_space(5.0);
                    theme::card_frame().show(ui, |ui| {
                        ui.checkbox(&mut self.fit_video_pose, "按立绘原姿势校正视频动作")
                            .on_hover_text("根据肩、肘、腕及腿部接点校正视频角度。仅校正同时具有两段轨道的肢体。手绘相对动作可关闭此项，原关键帧保持不变。");
                        self.smoothing_controls(ui);
                        egui::CollapsingHeader::new(
                            RichText::new("离线视频动作重定向 (.mp4/.mov)").size(11.5).strong(),
                        )
                        .id_salt("motion-video-retarget")
                        .default_open(expert_mode || !self.video_path.trim().is_empty())
                        .show(ui, |ui| {
                            ui.horizontal(|ui| {
                                ui.add(
                                    egui::TextEdit::singleline(&mut self.video_path)
                                        .hint_text("本地视频路径…")
                                        .desired_width((ui.available_width() - 52.0).max(90.0)),
                                );
                                if ui.small_button("浏览…").clicked() {
                                    *trigger_action = Some(crate::PathAction::MotionVideo);
                                }
                            });
                            let retarget_busy = self.retarget_rx.is_some();
                            let can_retarget = !retarget_busy && !self.video_path.trim().is_empty();
                            if ui
                                .add_enabled(
                                    can_retarget,
                                    theme::outline_btn(
                                        if retarget_busy {
                                            "正在提取姿态…"
                                        } else {
                                            "从视频生成动作"
                                        },
                                        can_retarget,
                                    )
                                    .min_size(egui::vec2(ui.available_width(), 25.0)),
                                )
                                .on_disabled_hover_text("请先选择一段本地参考视频")
                                .clicked()
                            {
                                let video = self.video_path.trim().to_owned();
                                let py = tools.python_bin().trim().to_owned();
                                let root = tools.repo_root().to_string_lossy().trim().to_owned();
                                let (tx, rx) = mpsc::channel();
                                self.retarget_rx = Some(rx);
                                let ctx_clone = ctx.clone();
                                std::thread::spawn(move || {
                                    let res = run_offline_video_retarget(&py, &root, &video);
                                    let _ = tx.send(res);
                                    ctx_clone.request_repaint();
                                });
                            }
                        });
                    });

                    ui.add_space(6.0);
                    theme::card_frame().show(ui, |ui| {
                        ui.label(RichText::new("性能片段（内置）").size(12.5).strong());
                        ui.add(
                            egui::Slider::new(&mut self.strength, 0.1..=1.0)
                                .text("幅度")
                                .custom_formatter(|value, _| format!("{:.0}%", value * 100.0)),
                        );
                        ui.horizontal(|ui| {
                            let half = (ui.available_width() - 6.0) * 0.5;
                            if ui
                                .add(egui::Button::new("转头微笑").min_size(egui::vec2(half, 24.0)))
                                .clicked()
                                && let Err(error) = self.apply_performance_clip("smile")
                            {
                                self.set_err(error);
                            }
                            if ui
                                .add(egui::Button::new("舞步").min_size(egui::vec2(half, 24.0)))
                                .clicked()
                                && let Err(error) = self.apply_performance_clip("dance")
                            {
                                self.set_err(error);
                            }
                        });
                    });

                    ui.add_space(6.0);
                    if let Some(doc) = &self.document {
                        let curves = doc["Curves"].as_array().cloned().unwrap_or_default();
                        ui.horizontal(|ui| {
                            ui.label(RichText::new("参数轨道").size(13.0).strong());
                            theme::badge(
                                ui,
                                &format!("{}", curves.len()),
                                theme::accent_lavender(),
                                theme::accent_lavender_bg(),
                            );
                        });
                        ui.horizontal(|ui| {
                            ui.add(
                                egui::TextEdit::singleline(&mut self.new_track_id)
                                    .hint_text("新轨道参数 ID…")
                                    .desired_width(ui.available_width() - 56.0),
                            );
                            if ui.small_button("加轨").clicked() {
                                let tid = self.new_track_id.trim().to_owned();
                                if !tid.is_empty()
                                    && let Some(d) = self.document.as_mut()
                                {
                                    let dur = d["Meta"]["Duration"].as_f64().unwrap_or(4.0);
                                    let added_len = if let Some(arr) = d["Curves"].as_array_mut()
                                        && !arr.iter().any(|c| c["Id"].as_str() == Some(tid.as_str()))
                                    {
                                        arr.push(serde_json::json!({
                                            "Target": "Parameter",
                                            "Id": tid,
                                            "Segments": [0.0, 0.0, 0, dur, 0.0]
                                        }));
                                        Some(arr.len())
                                    } else {
                                        None
                                    };
                                    if let Some(len) = added_len {
                                        d["Meta"]["CurveCount"] = serde_json::json!(len);
                                        self.curve = len.saturating_sub(1);
                                    }
                                }
                            }
                        });
                        ui.add(
                            egui::TextEdit::singleline(&mut self.track_search)
                                .hint_text("搜索轨道 ID…")
                                .desired_width(f32::INFINITY),
                        );
                        let query = self.track_search.trim().to_lowercase();
                        egui::ScrollArea::vertical()
                            .id_salt("motion-tracks")
                            .show(ui, |ui| {
                                for (i, c) in curves.iter().enumerate() {
                                    let name = c["Id"].as_str().unwrap_or("<未命名>");
                                    if !query.is_empty() && !name.to_lowercase().contains(&query) {
                                        continue;
                                    }
                                    let kf_cnt = c["Segments"]
                                        .as_array()
                                        .and_then(|segs| endpoints(segs, f64::MAX).ok())
                                        .map_or(0, |pts| pts.len());
                                    ui.horizontal(|ui| {
                                        if ui.selectable_label(self.curve == i, name).clicked() {
                                            self.curve = i;
                                        }
                                        ui.with_layout(
                                            egui::Layout::right_to_left(egui::Align::Center),
                                            |ui| {
                                                ui.label(
                                                    RichText::new(format!("{kf_cnt} 帧"))
                                                        .size(10.5)
                                                        .color(theme::text_muted()),
                                                );
                                            },
                                        );
                                    });
                                }
                            });
                    }
                });
        }

        // Right Panel: Live 2.5D Animated Preview + Clickable Parameter Readout + Collapsible Cubism Preview
        if show_right {
            egui::SidePanel::right("motion-right")
                .default_width(256.0)
                .frame(panel_frame)
                .show(ctx, |ui| {
                    egui::ScrollArea::vertical().show(ui, |ui| {
                        if live_preview.has_layers() {
                            live_preview.fit_video_pose = self.fit_video_pose;
                            live_preview.set_timeline_frame(self.parameter_frame());
                            live_preview.tick(ctx, self.document.is_some());
                            theme::card_frame().show(ui, |ui| {
                                ui.horizontal(|ui| {
                                    ui.label(RichText::new("实时 2.5D 角色动画").size(12.5).strong());
                                    ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                                        ui.monospace(
                                            RichText::new(format!(
                                                "X {:+.0}° Y {:+.0}°",
                                                live_preview.resolved.angle_x,
                                                live_preview.resolved.angle_y
                                            ))
                                            .size(10.0)
                                            .color(theme::accent_cyan()),
                                        );
                                    });
                                });
                                ui.add_space(4.0);
                                let (prev_rect, _) = ui.allocate_exact_size(
                                    egui::vec2(ui.available_width(), 208.0),
                                    egui::Sense::hover(),
                                );
                                let painter = ui.painter_at(prev_rect);
                                painter.rect_filled(prev_rect, 8.0, theme::viewport_bg());
                                live_preview.paint(&painter, prev_rect, 1.0, false, false);
                            });
                            ui.add_space(8.0);
                        }
                        theme::card_frame().show(ui, |ui| {
                            ui.horizontal(|ui| {
                                ui.label(RichText::new("当前帧参数快照").size(12.5).strong());
                                ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                                    ui.label(
                                        RichText::new("点击切换轨道")
                                            .size(10.0)
                                            .color(theme::text_muted()),
                                    );
                                });
                            });
                            ui.add_space(4.0);
                            let frame: Vec<(String, f64)> = self
                                .parameter_frame()
                                .into_iter()
                                .map(|(k, v)| (k.to_owned(), v))
                                .collect();
                            let active_track_id = self
                                .document
                                .as_ref()
                                .and_then(|d| d["Curves"].as_array())
                                .and_then(|arr| arr.get(self.curve))
                                .and_then(|c| c["Id"].as_str())
                                .unwrap_or("")
                                .to_owned();
                            let mut jump_track: Option<String> = None;
                            if frame.is_empty() {
                                ui.label(
                                    RichText::new("加载动作后实时显示当前时间点的所有参数值。")
                                        .size(11.5)
                                        .color(theme::text_muted()),
                                );
                            } else {
                                for (id, val) in &frame {
                                    let is_active = id == &active_track_id;
                                    ui.horizontal(|ui| {
                                        if ui
                                            .selectable_label(
                                                is_active,
                                                RichText::new(id)
                                                    .size(11.0)
                                                    .color(if is_active {
                                                        theme::text_primary()
                                                    } else {
                                                        theme::text_secondary()
                                                    }),
                                            )
                                            .on_hover_text("点击立即编辑此参数的曲线轨道")
                                            .clicked()
                                        {
                                            jump_track = Some(id.clone());
                                        }
                                        ui.with_layout(
                                            egui::Layout::right_to_left(egui::Align::Center),
                                            |ui| {
                                                ui.monospace(
                                                    RichText::new(format!("{val:+7.2}"))
                                                        .size(11.0)
                                                        .color(theme::accent_coral()),
                                                );
                                            },
                                        );
                                    });
                                }
                            }
                            if let Some(target_id) = jump_track
                                && let Some(arr) = self
                                    .document
                                    .as_ref()
                                    .and_then(|d| d["Curves"].as_array())
                                && let Some(idx) = arr
                                    .iter()
                                    .position(|c| c["Id"].as_str() == Some(target_id.as_str()))
                            {
                                self.curve = idx;
                            }
                        });
                        ui.add_space(8.0);
                        theme::card_frame().show(ui, |ui| {
                            egui::CollapsingHeader::new(
                                RichText::new("联动 Cubism 预览（外部模型）").size(12.0).strong(),
                            )
                            .id_salt("motion-cubism-preview")
                            .default_open(expert_mode || !tools.model.trim().is_empty())
                            .show(ui, |ui| {
                                ui.add_space(4.0);
                                tools.model_controls(ui);
                            });
                        });
                    });
                });
        }

        // Center Panel: Transport Bar + Curve Graph + Keyframes Table
        egui::CentralPanel::default()
            .frame(egui::Frame::new().fill(theme::bg_canvas()).inner_margin(Margin::same(12)))
            .show(ctx, |ui| {
                let mut pending_notice: Option<(bool, String)> = None;
                let status_color = if self.status_is_error {
                    theme::status_err()
                } else {
                    theme::text_secondary()
                };
                ui.label(RichText::new(&self.status).size(11.5).color(status_color));
                ui.add_space(4.0);

                let Some(doc) = &mut self.document else {
                    ui.add_space((ui.available_height() * 0.22).max(20.0));
                    ui.vertical_centered(|ui| {
                        theme::elevated_card_frame(theme::bg_card()).show(ui, |ui| {
                            ui.set_max_width(460.0);
                            ui.vertical_centered(|ui| {
                                ui.label(RichText::new("动画曲线工作室").size(18.0).strong());
                                ui.add_space(6.0);
                                ui.label(
                                    RichText::new(
                                        "可浏览或直接拖入 .motion3.json，或一键载入内置动作片段实时驱动 2.5D 角色（Space 播放/暂停 · I 插入关键帧）。",
                                    )
                                    .size(12.0)
                                    .color(theme::text_muted()),
                                );
                                ui.add_space(12.0);
                                if ui
                                    .add(
                                        theme::primary_btn("新建示范动作并播放", true)
                                            .min_size(egui::vec2(260.0, 34.0)),
                                    )
                                    .clicked()
                                {
                                    self.load_demo_motion();
                                    self.playing = true;
                                }
                                ui.add_space(8.0);
                                ui.horizontal(|ui| {
                                    if ui.add(theme::outline_btn("转头微笑", true)).clicked()
                                        && let Err(error) = self.apply_performance_clip("smile")
                                    {
                                        self.set_err(error);
                                    }
                                    if ui.add(theme::outline_btn("舞步片段", true)).clicked()
                                        && let Err(error) = self.apply_performance_clip("dance")
                                    {
                                        self.set_err(error);
                                    }
                                    if ui.button("浏览 .motion3.json…").clicked() {
                                        *trigger_action = Some(crate::PathAction::MotionFile);
                                    }
                                });
                            });
                        });
                    });
                    return;
                };

                let Some(duration) = doc["Meta"]["Duration"].as_f64().filter(|&v| v > 0.0) else {
                    self.playing = false;
                    self.set_err("动作 Meta.Duration 无效");
                    return;
                };
                let mut looping = doc["Meta"]["Loop"].as_bool().unwrap_or(true);
                let mut pending_loop: Option<bool> = None;
                let Some(curves) = doc["Curves"].as_array_mut() else {
                    self.playing = false;
                    self.set_err("动作 Curves 字段无效");
                    return;
                };
                if curves.is_empty() {
                    self.playing = false;
                    self.set_err("动作不包含任何轨道");
                    return;
                }
                if self.curve >= curves.len() {
                    self.curve = 0;
                }
                let track_id = curves[self.curve]["Id"]
                    .as_str()
                    .unwrap_or("<未命名>")
                    .to_owned();
                let Some(segments) = curves[self.curve]["Segments"].as_array_mut() else {
                    self.playing = false;
                    self.set_err("当前轨道缺少 Segments 数组");
                    return;
                };
                let points = match endpoints(segments, duration) {
                    Ok(pts) => pts,
                    Err(err) => {
                        self.playing = false;
                        self.set_err(err);
                        return;
                    }
                };

                self.playhead = self.playhead.clamp(0.0, duration);
                // Transport Bar (single crisp row)
                theme::card_frame().show(ui, |ui| {
                    ui.horizontal(|ui| {
                        ui.spacing_mut().item_spacing.x = 5.0;
                        let play_btn = if self.playing {
                            theme::outline_btn("暂停", true)
                        } else {
                            theme::primary_btn("播放", true)
                        };
                        if ui.add(play_btn).clicked() {
                            if self.playhead >= duration {
                                self.playhead = 0.0;
                            }
                            self.playing = !self.playing;
                        }
                        if ui.add(egui::Button::new("归零").small()).on_hover_text("回到开头").clicked() {
                            self.playhead = 0.0;
                            self.playing = false;
                        }
                        if ui.checkbox(&mut looping, "循环").changed() {
                            pending_loop = Some(looping);
                        }
                        ui.separator();
                        for (lbl, spd) in [("0.5×", 0.5), ("1×", 1.0), ("2×", 2.0)] {
                            ui.selectable_value(&mut self.speed, spd, lbl);
                        }
                    });
                    ui.add_space(2.0);
                    ui.horizontal(|ui| {
                        ui.monospace(
                            RichText::new(format!("{:.3}s / {:.3}s", self.playhead, duration))
                                .size(11.0)
                                .color(theme::text_secondary()),
                        );
                        ui.add_space(6.0);
                        ui.scope(|ui| {
                            ui.spacing_mut().slider_width = (ui.available_width() - 8.0).max(120.0);
                            ui.add(
                                egui::Slider::new(&mut self.playhead, 0.0..=duration)
                                    .show_value(false)
                                    .trailing_fill(true),
                            );
                        });
                    });
                });

                if self.playing {
                    self.playhead +=
                        f64::from(ctx.input(|input| input.stable_dt).min(0.1)) * self.speed;
                    if self.playhead >= duration {
                        self.playhead = if looping {
                            self.playhead % duration
                        } else {
                            duration
                        };
                        self.playing = looping;
                    }
                    ctx.request_repaint();
                }

                ui.add_space(8.0);
                // Curve Graph View
                theme::card_frame().show(ui, |ui| {
                    let current_val = sample(segments, &points, self.playhead).unwrap_or(0.0);
                    ui.horizontal(|ui| {
                        ui.label(RichText::new(&track_id).strong());
                        ui.add_space(4.0);
                        theme::badge(
                            ui,
                            &format!("{} 关键帧", points.len()),
                            theme::accent_lavender(),
                            theme::accent_lavender_bg(),
                        );
                        ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                            ui.monospace(
                                RichText::new(format!("当前值 {current_val:+.3}"))
                                    .color(theme::accent_coral()),
                            );
                        });
                    });
                    ui.add_space(4.0);
                    ui.horizontal(|ui| {
                        ui.label(
                            RichText::new("拖动节点编辑 · 红线为播放头")
                                .size(10.5)
                                .color(theme::text_muted()),
                        );
                        ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                            if ui.add(theme::outline_btn("插入关键帧", true)).clicked()
                            {
                                match insert_keyframe(segments, duration, self.playhead, current_val)
                                {
                                    Ok(()) => {
                                        pending_notice = Some((
                                            false,
                                            format!("已在 {:.3}s 插入关键帧", self.playhead),
                                        ))
                                    }
                                    Err(msg) => pending_notice = Some((true, msg.into())),
                                }
                            }
                        });
                    });
                    ui.add_space(6.0);
                    let points_now = endpoints(segments, duration).unwrap_or_else(|_| points.clone());
                    curve_graph(ui, segments, &points_now, duration, &mut self.playhead);
                });

                ui.add_space(8.0);
                // Keyframe Table (compact columns so actions never clip at 1280x720)
                let points = match endpoints(segments, duration) {
                    Ok(pts) => pts,
                    Err(err) => {
                        self.set_err(err);
                        return;
                    }
                };
                let mut delete_frame: Option<usize> = None;
                let mut interpolation = None;
                theme::card_frame().show(ui, |ui| {
                    ui.set_min_width(ui.available_width());
                    ui.horizontal(|ui| {
                        ui.label(RichText::new("关键帧列表").size(12.5).strong());
                        theme::badge(
                            ui,
                            &format!("{} 行", points.len()),
                            theme::text_secondary(),
                            theme::bg_elevated(),
                        );
                    });
                    ui.add_space(4.0);
                    egui::ScrollArea::vertical()
                        .id_salt("motion-kf-scroll")
                        .show(ui, |ui| {
                            egui::Grid::new("motion-keyframes")
                                .striped(true)
                                .num_columns(4)
                                .spacing([12.0, 4.0])
                                .show(ui, |ui| {
                                    ui.label(RichText::new("#").size(11.0).color(theme::text_muted()));
                                    ui.label(RichText::new("时间 (秒)").size(11.0).color(theme::text_muted()));
                                    ui.label(RichText::new("参数值").size(11.0).color(theme::text_muted()));
                                    ui.label(RichText::new("操作").size(11.0).color(theme::text_muted()));
                                    ui.end_row();
                                    for (frame, &index) in points.iter().enumerate() {
                                        let min = frame
                                            .checked_sub(1)
                                            .and_then(|prev| {
                                                segments.get(points[prev]).and_then(Value::as_f64)
                                            })
                                            .map_or(0.0, |v| v + 0.000_001);
                                        let max = points
                                            .get(frame + 1)
                                            .and_then(|&next| {
                                                segments.get(next).and_then(Value::as_f64)
                                            })
                                            .map_or(duration, |v| v - 0.000_001);
                                        let (Some(mut time), Some(mut value)) = (
                                            segments.get(index).and_then(Value::as_f64),
                                            segments.get(index + 1).and_then(Value::as_f64),
                                        ) else {
                                            ui.label("无效端点");
                                            ui.end_row();
                                            continue;
                                        };
                                        let valid_range = min <= time && time <= max;
                                        let range = if valid_range {
                                            min..=max
                                        } else {
                                            time..=time
                                        };
                                        ui.monospace(RichText::new(format!("#{}", frame + 1)).size(11.0));
                                        if ui
                                            .add_enabled(
                                                valid_range,
                                                egui::DragValue::new(&mut time)
                                                    .range(range)
                                                    .speed(0.001)
                                                    .suffix("s"),
                                            )
                                            .changed()
                                        {
                                            move_key(segments, &points, frame, time, value);
                                        }
                                        if ui
                                            .add(egui::DragValue::new(&mut value).speed(0.05))
                                            .changed()
                                        {
                                            move_key(segments, &points, frame, time, value);
                                        }
                                        let can_delete = points.len() > 2
                                            && frame > 0
                                            && frame + 1 < points.len();
                                        ui.horizontal(|ui| {
                                            ui.spacing_mut().item_spacing.x = 4.0;
                                            if ui.small_button("定位").clicked() {
                                                self.playhead = time;
                                            }
                                            if ui
                                                .add_enabled(
                                                    can_delete,
                                                    egui::Button::new("删").small(),
                                                )
                                                .on_disabled_hover_text(
                                                    "保留首尾端点",
                                                )
                                                .clicked()
                                            {
                                                delete_frame = Some(frame);
                                            }
                                            if let Some(&next) = points.get(frame + 1) {
                                                let current = segments[index + 2].as_f64().unwrap() as usize;
                                                let modes = ["线性", "贝塞尔", "阶跃", "反阶跃"];
                                                ui.menu_button(modes[current], |ui| {
                                                    for (mode, label) in modes.iter().enumerate() {
                                                        if ui.selectable_label(current == mode, *label).clicked() {
                                                            if current != mode {
                                                                interpolation = Some((index, next, mode as u8));
                                                            }
                                                            ui.close();
                                                        }
                                                    }
                                                });
                                            }
                                        });
                                        ui.end_row();
                                    }
                                });
                        });
                });

                if let Some(frame) = delete_frame {
                    match remove_keyframe(segments, duration, frame) {
                        Ok(()) => {
                            pending_notice =
                                Some((false, format!("已删除第 {} 个关键帧", frame + 1)))
                        }
                        Err(msg) => pending_notice = Some((true, msg.into())),
                    }
                } else if let Some((a, b, mode)) = interpolation {
                    change_interpolation(segments, a, b, mode);
                }
                if let Some(l) = pending_loop {
                    doc["Meta"]["Loop"] = l.into();
                }
                if let Some((is_err, msg)) = pending_notice {
                    if is_err {
                        self.set_err(msg);
                    } else {
                        self.set_ok(msg);
                    }
                }
            });
    }

    pub fn draw_timeline_drawer(
        &mut self,
        ctx: &egui::Context,
        lang: crate::i18n::Lang,
        open: &mut bool,
    ) {
        if !*open {
            return;
        }
        let frame = egui::Frame::new()
            .fill(theme::bg_surface())
            .stroke(Stroke::new(1.0_f32, theme::border_subtle()))
            .inner_margin(Margin::symmetric(12, 8));
        egui::TopBottomPanel::bottom("motion-timeline-drawer")
            .resizable(true)
            .default_height(186.0)
            .height_range(130.0..=320.0)
            .frame(frame)
            .show(ctx, |ui| {
                let mut load_demo = false;
                ui.horizontal_wrapped(|ui| {
                    ui.label(
                        RichText::new(lang.pick("动画时间轴与曲线", "Animation & Curve Graph"))
                            .size(12.5)
                            .strong(),
                    );
                    if let Some(doc) = &self.document
                        && let Some(duration) = doc["Meta"]["Duration"].as_f64().filter(|&v| v > 0.0)
                    {
                        let play_btn = if self.playing {
                            theme::accent_outline_button(lang.pick("暂停", "Pause"))
                        } else {
                            theme::primary_button(lang.pick("播放", "Play"))
                        };
                        if ui.add(play_btn).clicked() {
                            if self.playhead >= duration {
                                self.playhead = 0.0;
                            }
                            self.playing = !self.playing;
                        }
                        if ui.small_button(lang.pick("回零", "0s")).clicked() {
                            self.playhead = 0.0;
                            self.playing = false;
                        }
                        for (lbl, spd) in [("0.5×", 0.5), ("1×", 1.0), ("2×", 2.0)] {
                            ui.selectable_value(&mut self.speed, spd, lbl);
                        }
                        if let Some(curves) = doc["Curves"].as_array()
                            && !curves.is_empty()
                        {
                            self.curve = self.curve.min(curves.len() - 1);
                            let current_id = curves[self.curve]["Id"]
                                .as_str()
                                .unwrap_or("<未命名>");
                            egui::ComboBox::from_id_salt("drawer-track-pick")
                                .selected_text(current_id)
                                .show_ui(ui, |ui| {
                                    for (i, c) in curves.iter().enumerate() {
                                        let id = c["Id"].as_str().unwrap_or("<未命名>");
                                        ui.selectable_value(&mut self.curve, i, id);
                                    }
                                });
                        }
                        ui.monospace(format!("{:.2}s / {:.2}s", self.playhead, duration));
                    } else if ui
                        .add(theme::primary_button(lang.pick(
                            "载入示范动作",
                            "Load Demo Motion",
                        )))
                        .clicked()
                    {
                        load_demo = true;
                    }

                    ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                        if ui.small_button(lang.pick("收起", "Close")).clicked() {
                            *open = false;
                        }
                    });
                });
                if load_demo {
                    self.load_demo_motion();
                }
                ui.add_space(4.0);
                if let Some(doc) = &mut self.document
                    && let Some(duration) = doc["Meta"]["Duration"].as_f64().filter(|&v| v > 0.0)
                    && let Some(meta_loop) = Some(doc["Meta"]["Loop"].as_bool().unwrap_or(true))
                    && let Some(curves) = doc["Curves"].as_array_mut()
                    && let Some(curve) = curves.get_mut(self.curve)
                    && let Some(segments) = curve["Segments"].as_array_mut()
                    && let Ok(points) = endpoints(segments, duration)
                {
                    let looping = meta_loop;
                    if self.playing {
                        self.playhead +=
                            f64::from(ctx.input(|input| input.stable_dt).min(0.1)) * self.speed;
                        if self.playhead >= duration {
                            self.playhead = if looping {
                                self.playhead % duration
                            } else {
                                duration
                            };
                            self.playing = looping;
                        }
                        ctx.request_repaint();
                    }
                    curve_graph(ui, segments, &points, duration, &mut self.playhead);
                } else {
                    ui.label(
                        RichText::new(lang.pick(
                            "点击「载入示范动作」或在「3 动画与曲线」打开 .motion3.json，即可在任意模式下联动预览曲线。",
                            "Click 'Load Demo Motion' or open a .motion3.json in Motion mode to scrub curves across any mode.",
                        ))
                        .size(11.5)
                        .color(theme::text_muted()),
                    );
                }
            });
    }
}

fn curve_document(duration: f64, looped: bool, curves: Vec<Value>) -> Value {
    serde_json::json!({
        "Version": 3,
        "Meta": {
            "Duration": duration,
            "Fps": 30.0,
            "Loop": looped,
            "AreBeziersRestricted": true
        },
        "Curves": curves
    })
}

fn linear_curve(id: &str, samples: &[(f64, f64)], neutral: f64, strength: f64) -> Value {
    let mut segments = Vec::with_capacity(samples.len() * 3);
    for (index, (time, value)) in samples.iter().enumerate() {
        segments.push(Value::from(*time));
        segments.push(Value::from(neutral + (value - neutral) * strength));
        if index + 1 < samples.len() {
            segments.push(Value::from(0));
        }
    }
    serde_json::json!({
        "Target": "Parameter",
        "Id": id,
        "Segments": segments
    })
}

fn values_over(values: &[f64], duration: f64, neutral: f64, strength: f64) -> Value {
    let last = (values.len().saturating_sub(1)).max(1) as f64;
    let samples: Vec<(f64, f64)> = values
        .iter()
        .enumerate()
        .map(|(index, value)| (duration * index as f64 / last, *value))
        .collect();
    linear_curve("", &samples, neutral, strength)
}

fn add_scaled(
    curves: &mut Vec<Value>,
    id: &str,
    values: &[f64],
    duration: f64,
    neutral: f64,
    strength: f64,
) {
    let mut curve = values_over(values, duration, neutral, strength);
    curve["Id"] = Value::String(id.to_owned());
    curves.push(curve);
}

pub fn performance_document(kind: &str, strength: f32) -> Result<Value, String> {
    let strength = f64::from(strength.clamp(0.05, 1.0));
    let mut curves = Vec::new();
    if kind == "smile" {
        let duration = 3.0;
        add_scaled(&mut curves, "ParamAngleX", &[0.0, 4.0, 22.0, 25.0, 12.0, -7.0, -21.0, -18.0, -3.0, 0.0], duration, 0.0, strength);
        add_scaled(&mut curves, "ParamAngleY", &[0.0, 3.0, 6.0, 1.0, -4.0, 0.0], duration, 0.0, strength);
        add_scaled(&mut curves, "ParamAngleZ", &[0.0, 0.0, -5.0, 0.0, 4.0, 0.0], duration, 0.0, strength);
        add_scaled(&mut curves, "ParamEyeBallX", &[0.0, 0.7, 0.6, 0.3, -0.6, -0.55, -0.2, 0.0], duration, 0.0, strength);
        add_scaled(&mut curves, "ParamBrowLY", &[0.0, 0.15, 0.5, 0.22, 0.0], duration, 0.0, strength);
        add_scaled(&mut curves, "ParamBrowRY", &[0.0, 0.05, 0.2, 0.1, 0.0], duration, 0.0, strength);
        add_scaled(&mut curves, "ParamMouthForm", &[0.0, 0.1, 0.45, 0.85, 0.7, 0.15, 0.0], duration, 0.0, strength);
        let blink: Vec<f64> = (0..91)
            .map(|i| {
                let base = (i as f64 - 29.0).abs() / if i < 29 { 3.0 } else { 5.0 };
                let tail = 1.0 - 0.16 * (-((i as f64 - 58.0).powi(2)) / 85.0).exp();
                base.min(1.0).min(tail)
            })
            .collect();
        add_scaled(&mut curves, "ParamEyeLOpen", &blink, duration, 1.0, strength);
        add_scaled(&mut curves, "ParamEyeROpen", &blink, duration, 1.0, strength);
        Ok(curve_document(duration, false, curves))
    } else if kind == "dance" {
        let duration = 4.0;
        let points = 121usize;
        let wave = |amplitude: f64, delay: f64, cycles: f64| -> Vec<f64> {
            let last = (points - 1) as f64;
            (0..points)
                .map(|i| {
                    amplitude
                        * ((i as f64 / last).mul_add(cycles, -delay) * std::f64::consts::TAU).sin()
                })
                .collect()
        };
        add_scaled(&mut curves, "ParamBodyAngleZ", &wave(8.0, 0.0, 2.0), duration, 0.0, strength);
        add_scaled(&mut curves, "ParamBodyAngleX", &wave(9.0, 0.08, 2.0), duration, 0.0, strength);
        add_scaled(&mut curves, "ParamAngleZ", &wave(-10.0, 0.13, 2.0), duration, 0.0, strength);
        add_scaled(&mut curves, "ParamAngleX", &wave(15.0, 0.04, 2.0), duration, 0.0, strength);
        for side in ["L", "R"] {
            let phase = if side == "L" { 0.0 } else { 0.5 };
            add_scaled(&mut curves, &format!("ParamArm{side}A"), &wave(42.0, phase + 0.1, 2.0), duration, 0.0, strength);
            add_scaled(&mut curves, &format!("ParamArm{side}B"), &wave(24.0, phase + 0.17, 4.0), duration, 0.0, strength);
            add_scaled(&mut curves, &format!("ParamLeg{side}A"), &wave(13.0, phase, 2.0), duration, 0.0, strength);
            add_scaled(&mut curves, &format!("ParamLeg{side}B"), &wave(9.0, phase + 0.12, 2.0), duration, 0.0, strength);
        }
        Ok(curve_document(duration, true, curves))
    } else {
        Err("未知性能片段".into())
    }
}

fn sample_motion_document() -> Value {
    serde_json::json!({
        "Version": 3,
        "Meta": {
            "Duration": 4.0,
            "Fps": 30.0,
            "Loop": true,
            "AreBeziersRestricted": true
        },
        "Curves": [
            {
                "Target": "Parameter",
                "Id": "ParamAngleZ",
                "Segments": [0.0, 0.0, 0, 1.0, 22.0, 0, 2.0, 0.0, 0, 3.0, -22.0, 0, 4.0, 0.0]
            },
            {
                "Target": "Parameter",
                "Id": "ParamAngleX",
                "Segments": [0.0, 0.0, 0, 1.2, 30.0, 0, 2.6, -30.0, 0, 4.0, 0.0]
            },
            {
                "Target": "Parameter",
                "Id": "ParamBreath",
                "Segments": [0.0, 0.0, 0, 1.0, 1.0, 0, 2.0, 0.0, 0, 3.0, 1.0, 0, 4.0, 0.0]
            },
            {
                "Target": "Parameter",
                "Id": "ParamEyeLOpen",
                "Segments": [0.0, 1.0, 0, 1.8, 1.0, 0, 1.92, 0.0, 0, 2.08, 1.0, 0, 4.0, 1.0]
            }
        ]
    })
}

fn curve_graph(
    ui: &mut egui::Ui,
    values: &mut [Value],
    points: &[usize],
    duration: f64,
    time: &mut f64,
) {
    let height = 210.0;
    let (rect, response) = ui.allocate_exact_size(
        egui::vec2(ui.available_width(), height),
        egui::Sense::click_and_drag(),
    );
    let painter = ui.painter_at(rect);
    painter.rect_filled(rect, CornerRadius::same(8), theme::viewport_bg());
    painter.rect_stroke(
        rect,
        CornerRadius::same(8),
        Stroke::new(1.0_f32, theme::border_subtle()),
        egui::StrokeKind::Inside,
    );

    let pad_x = 12.0;
    let pad_y = 18.0;
    let inner = rect.shrink2(egui::vec2(pad_x, pad_y));
    let seconds = |x: f32| f64::from(((x - inner.left()) / inner.width().max(1.0)).clamp(0.0, 1.0)) * duration;
    if (response.clicked() || response.dragged())
        && let Some(pointer) = response.interact_pointer_pos()
    {
        *time = seconds(pointer.x);
    }
    let mut min_v = f64::INFINITY;
    let mut max_v = f64::NEG_INFINITY;
    let steps = 160;
    let mut samples = Vec::with_capacity(steps + 1);
    for i in 0..=steps {
        let t = duration * (i as f64 / steps as f64);
        let v = sample(values, points, t).unwrap_or(0.0);
        min_v = min_v.min(v);
        max_v = max_v.max(v);
        samples.push((t, v));
    }
    for &idx in points {
        if let Some(value) = values[idx + 1].as_f64() {
            min_v = min_v.min(value);
            max_v = max_v.max(value);
        }
    }
    if !min_v.is_finite() || !max_v.is_finite() {
        min_v = -1.0;
        max_v = 1.0;
    } else if max_v - min_v < 1e-3 {
        min_v -= 1.0;
        max_v += 1.0;
    } else {
        let margin = (max_v - min_v) * 0.12;
        min_v -= margin;
        max_v += margin;
    }

    let x_of = |sec: f64| inner.left() + (sec / duration) as f32 * inner.width();
    let y_of = |val: f64| {
        let u = ((val - min_v) / (max_v - min_v)) as f32;
        inner.bottom() - u * inner.height()
    };

    // Subtle horizontal grid lines
    let grid_stroke = Stroke::new(1.0_f32, theme::grid_line());
    for frac in [0.0, 0.25, 0.5, 0.75, 1.0] {
        let y = inner.top() + inner.height() * frac;
        painter.line_segment(
            [egui::pos2(inner.left(), y), egui::pos2(inner.right(), y)],
            grid_stroke,
        );
    }
    // Zero line if inside range
    if min_v < 0.0 && max_v > 0.0 {
        let zy = y_of(0.0);
        painter.line_segment(
            [egui::pos2(inner.left(), zy), egui::pos2(inner.right(), zy)],
            Stroke::new(1.0_f32, theme::grid_axis()),
        );
    }
    // Range ticks
    painter.text(
        egui::pos2(rect.left() + 6.0, rect.top() + 3.0),
        egui::Align2::LEFT_TOP,
        format!("{max_v:.1}"),
        egui::FontId::proportional(10.0),
        theme::text_muted(),
    );
    painter.text(
        egui::pos2(rect.left() + 6.0, rect.bottom() - 3.0),
        egui::Align2::LEFT_BOTTOM,
        format!("{min_v:.1}"),
        egui::FontId::proportional(10.0),
        theme::text_muted(),
    );

    // Waveform polyline
    let line_pts: Vec<_> = samples
        .into_iter()
        .map(|(t, v)| egui::pos2(x_of(t), y_of(v)))
        .collect();
    painter.add(egui::Shape::line(
        line_pts,
        Stroke::new(2.0_f32, theme::accent_lavender()),
    ));

    // Keyframe markers
    for (frame, &index) in points.iter().enumerate() {
        if let (Some(sec), Some(val)) = (
            values.get(index).and_then(Value::as_f64),
            values.get(index + 1).and_then(Value::as_f64),
        ) {
            let p = egui::pos2(x_of(sec), y_of(val));
            let handle = ui.interact(
                egui::Rect::from_center_size(p, egui::vec2(11.0, 11.0)),
                response.id.with(index), egui::Sense::click_and_drag(),
            );
            if handle.clicked() {
                *time = sec;
            }
            if handle.dragged() {
                let delta = handle.drag_delta();
                let min = if frame == 0 { 0.0 } else { values[points[frame - 1]].as_f64().unwrap() + 1e-6 };
                let max = points.get(frame + 1).map_or(duration, |&next| values[next].as_f64().unwrap() - 1e-6);
                let moved = if min < max { seconds(p.x + delta.x).clamp(min, max) } else { sec };
                let value = val - f64::from(delta.y / inner.height().max(1.0)) * (max_v - min_v);
                move_key(values, points, frame, moved, value);
                *time = moved;
            }
            painter.circle_filled(p, 5.0, theme::bg_card());
            painter.circle_stroke(p, 5.0, Stroke::new(1.8_f32, theme::accent_lavender()));
        }
    }

    // Playhead
    let px = x_of(*time);
    painter.line_segment(
        [egui::pos2(px, rect.top()), egui::pos2(px, rect.bottom())],
        Stroke::new(2.0_f32, theme::accent_coral()),
    );
    if let Some(cv) = sample(values, points, *time) {
        painter.circle_filled(egui::pos2(px, y_of(cv)), 4.5, theme::accent_coral());
    }
}

fn bezier_at(t: f64, [a, b, c, d]: [f64; 4]) -> f64 {
    let u = 1.0 - t;
    u * u * u * a + 3.0 * u * u * t * b + 3.0 * u * t * t * c + t * t * t * d
}

fn bezier_time(time: f64, x: [f64; 4]) -> f64 {
    let (mut low, mut high) = (0.0, 1.0);
    for _ in 0..36 {
        let t = (low + high) / 2.0;
        if bezier_at(t, x) < time {
            low = t;
        } else {
            high = t;
        }
    }
    (low + high) / 2.0
}

/// Move the selected key, keeping its neighboring controls attached and ordered.
fn move_key(values: &mut [Value], points: &[usize], frame: usize, time: f64, value: f64) {
    let i = points[frame];
    let old_time = values[i].as_f64().unwrap();
    let delta = value - values[i + 1].as_f64().unwrap();
    if frame > 0 && i - points[frame - 1] == 7 {
        let start = values[i - 7].as_f64().unwrap();
        for control in [i - 4, i - 2] {
            let ratio = (values[control].as_f64().unwrap() - start) / (old_time - start);
            values[control] = (start + ratio * (time - start)).into();
        }
        values[i - 1] = (values[i - 1].as_f64().unwrap() + delta).into();
    }
    if points.get(frame + 1) == Some(&(i + 7)) {
        let end = values[i + 7].as_f64().unwrap();
        for control in [i + 3, i + 5] {
            let ratio = (end - values[control].as_f64().unwrap()) / (end - old_time);
            values[control] = (end - ratio * (end - time)).into();
        }
        values[i + 4] = (values[i + 4].as_f64().unwrap() + delta).into();
    }
    values[i] = time.into();
    values[i + 1] = value.into();
}

fn change_interpolation(values: &mut Vec<Value>, a: usize, b: usize, mode: u8) {
    let mut segment = vec![Value::from(mode)];
    if mode == 1 {
        let t0 = values[a].as_f64().unwrap();
        let third = (values[b].as_f64().unwrap() - t0) / 3.0;
        segment.extend([(t0 + third).into(), values[a + 1].clone(),
                        (t0 + third * 2.0).into(), values[b + 1].clone()]);
    }
    values.splice((a + 2)..b, segment);
}

fn insert_keyframe(
    segments: &mut Vec<Value>,
    duration: f64,
    time: f64,
    value: f64,
) -> Result<(), &'static str> {
    let points = endpoints(segments, duration)?;
    let clamped = time.clamp(0.0, duration);
    let next = points.partition_point(|&idx| {
        segments
            .get(idx)
            .and_then(Value::as_f64)
            .unwrap_or(f64::INFINITY)
            <= clamped
    });
    if next == 0 || next >= points.len() {
        return Err("请在首尾端点之间插入关键帧");
    }
    let prev_idx = points[next - 1];
    let next_idx = points[next];
    let t0 = segments
        .get(prev_idx)
        .and_then(Value::as_f64)
        .ok_or("端点时间无效")?;
    let t1 = segments
        .get(next_idx)
        .and_then(Value::as_f64)
        .ok_or("端点时间无效")?;
    if (clamped - t0).abs() < 1e-4 || (t1 - clamped).abs() < 1e-4 {
        return Err("当前位置已有关键帧");
    }
    let seg_type = segments
        .get(prev_idx + 2)
        .and_then(Value::as_f64)
        .ok_or("插值段类型无效")?;
    if seg_type == 1.0 {
        // de Casteljau subdivision preserves the shape even for nonuniform time handles.
        let at = |offset: usize| segments[prev_idx + offset].as_f64().unwrap();
        let t = bezier_time(clamped, [t0, at(3), at(5), t1]);
        let lerp = |a: f64, b: f64| a + (b - a) * t;
        let split = |a: f64, b: f64, c: f64, d: f64| {
            let (ab, bc, cd) = (lerp(a, b), lerp(b, c), lerp(c, d));
            let (abc, bcd) = (lerp(ab, bc), lerp(bc, cd));
            [ab, abc, lerp(abc, bcd), bcd, cd]
        };
        let x = split(t0, at(3), at(5), t1);
        let y = split(at(1), at(4), at(6), at(8));
        segments.splice((prev_idx + 2)..next_idx, [
            1.0, x[0], y[0], x[1], y[1], clamped, value,
            1.0, x[3], y[3], x[4], y[4],
        ].map(Value::from));
        return Ok(());
    }
    let insert_at = next_idx - 1;
    segments.splice(
        insert_at..insert_at,
        [
            Value::from(seg_type),
            Value::from(clamped),
            Value::from(value),
        ],
    );
    Ok(())
}

fn remove_keyframe(
    segments: &mut Vec<Value>,
    duration: f64,
    frame: usize,
) -> Result<(), &'static str> {
    let points = endpoints(segments, duration)?;
    if points.len() <= 2 || frame == 0 || frame + 1 >= points.len() {
        return Err("仅支持删除非首尾的关键帧");
    }
    let prev_idx = points[frame - 1];
    let cur_idx = points[frame];
    let next_idx = points[frame + 1];
    if cur_idx - prev_idx == 7 || next_idx - cur_idx == 7 {
        let at = |i: usize| segments[i].as_f64().unwrap();
        let third = (at(next_idx) - at(prev_idx)) / 3.0;
        let y1 = if cur_idx - prev_idx == 7 { at(prev_idx + 4) } else { at(prev_idx + 1) };
        let y2 = if next_idx - cur_idx == 7 { at(next_idx - 1) } else { at(next_idx + 1) };
        let merged = [1.0, at(prev_idx) + third, y1, at(next_idx) - third, y2];
        segments.splice((prev_idx + 2)..next_idx, merged.map(Value::from));
        return Ok(());
    }
    segments.drain((cur_idx - 1)..(cur_idx + 2));
    Ok(())
}

fn sample(values: &[Value], points: &[usize], time: f64) -> Option<f64> {
    let at = |i: usize| values.get(i).and_then(Value::as_f64);
    let first = at(1)?;
    let next = points.partition_point(|&index| at(index).unwrap_or(f64::INFINITY) <= time);
    if next == 0 {
        return Some(first);
    }
    let a = points[next - 1];
    let Some(&b) = points.get(next) else {
        return at(a + 1);
    };
    let (x0, x1, y0, y1) = (at(a)?, at(b)?, at(a + 1)?, at(b + 1)?);
    let span = x1 - x0;
    if span <= 0.0 {
        return Some(y0);
    }
    let kind = at(a + 2)? as u8;
    match kind {
        2 => Some(y0),
        3 => Some(y1),
        1 => {
            let (cx1, cy1, cx2, cy2) = (at(a + 3)?, at(a + 4)?, at(a + 5)?, at(a + 6)?);
            Some(bezier_at(bezier_time(time, [x0, cx1, cx2, x1]), [y0, cy1, cy2, y1]))
        }
        _ => Some(y0 + (y1 - y0) * (time - x0) / span),
    }
}

fn endpoints(values: &[Value], duration: f64) -> Result<Vec<usize>, &'static str> {
    if values.len() < 2 || values.iter().any(|value| value.as_f64().is_none()) {
        return Err("动作曲线缺少有效端点");
    }
    let mut points = vec![0];
    let mut offset = 2;
    while offset < values.len() {
        let size = match values[offset].as_f64() {
            Some(1.0) => 7,
            Some(0.0 | 2.0 | 3.0) => 3,
            _ => return Err("动作包含未知插值段"),
        };
        offset += size;
        if offset > values.len() {
            return Err("动作插值段不完整");
        }
        points.push(offset - 2);
    }
    let mut prev_time: Option<f64> = None;
    for &index in &points {
        let time = values
            .get(index)
            .and_then(Value::as_f64)
            .ok_or("关键帧时间无效")?;
        if !time.is_finite() || time < 0.0 || time > duration {
            return Err("关键帧时间超出动作范围或未严格递增");
        }
        if let Some(prev) = prev_time
            && prev >= time
        {
            return Err("关键帧时间超出动作范围或未严格递增");
        }
        prev_time = Some(time);
    }
    Ok(points)
}

fn load(path: &Path) -> Result<Value, Box<dyn std::error::Error>> {
    if fs::metadata(path)?.len() > MAX_MOTION_BYTES {
        return Err("动作文件超过 8 MiB".into());
    }
    let data = fs::read_to_string(path)?;
    let doc: Value = serde_json::from_str(data.trim_start_matches('\u{feff}'))?;
    validate(&doc)?;
    Ok(doc)
}

pub(crate) fn validate(doc: &Value) -> Result<(), Box<dyn std::error::Error>> {
    let duration = doc["Meta"]["Duration"]
        .as_f64()
        .filter(|&v| v.is_finite() && v > 0.0)
        .ok_or("动作时长无效")?;
    let curves = doc["Curves"]
        .as_array()
        .filter(|items| !items.is_empty())
        .ok_or("动作没有轨道")?;
    for curve in curves {
        curve["Id"].as_str().ok_or("轨道缺少 ID")?;
        endpoints(
            curve["Segments"].as_array().ok_or("轨道缺少数据")?,
            duration,
        )?;
    }
    Ok(())
}

fn update_counts(doc: &mut Value) {
    let Some(curves) = doc["Curves"].as_array() else { return };
    let mut segments = 0usize;
    let mut points = 0usize;
    for curve in curves {
        let Some(values) = curve["Segments"].as_array() else { return };
        let Ok(indices) = endpoints(values, f64::MAX) else { return };
        segments += indices.len() - 1;
        points += indices.len() + 2 * indices.windows(2).filter(|pair| pair[1] - pair[0] == 7).count();
    }
    let count = curves.len();
    doc["Meta"]["CurveCount"] = count.into();
    doc["Meta"]["TotalSegmentCount"] = segments.into();
    doc["Meta"]["TotalPointCount"] = points.into();
}

fn save(path: &Path, doc: &Value) -> Result<(), Box<dyn std::error::Error>> {
    validate(doc)?;
    let mut doc = doc.clone();
    update_counts(&mut doc);
    let parent = path
        .parent()
        .filter(|parent| !parent.as_os_str().is_empty())
        .unwrap_or(Path::new("."));
    let mut file = NamedTempFile::new_in(parent)?;
    serde_json::to_writer(&mut file, &doc)?;
    file.write_all(b"\n")?;
    file.persist(path).map_err(|error| error.error)?;
    Ok(())
}

fn run_offline_video_retarget(
    python: &str,
    root: &str,
    video_path: &str,
) -> Result<(Value, String), String> {
    let py = if python.trim().is_empty() { "python3" } else { python.trim() };
    let script = Path::new(root.trim()).join("scripts").join("studio_video_retarget.py");
    if !script.is_file() {
        return Err(format!("找不到离线视频重定向脚本：{}", script.display()));
    }
    let tmp = tempfile::tempdir().map_err(|e| format!("创建临时输出目录失败：{e}"))?;
    let out_path = tmp.path().join("video.motion3.json");
    let mut cmd = Command::new(py);
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        cmd.creation_flags(0x08000000);
    }
    let output = cmd
        .arg(&script)
        .arg("--video")
        .arg(video_path)
        .arg("--out")
        .arg(&out_path)
        .output()
        .map_err(|e| format!("启动离线视频重定向失败：{e}"))?;
    let stdout = String::from_utf8_lossy(&output.stdout).trim().to_owned();
    let report = stdout.lines().rev().find_map(|line| serde_json::from_str::<Value>(line).ok())
        .unwrap_or(Value::Null);
    if !output.status.success() {
        if let Some(error) = report["error"].as_str() {
            return Err(format!("视频重定向失败 · {error}"));
        }
        let stderr = String::from_utf8_lossy(&output.stderr).trim().to_owned();
        return Err(format!("视频重定向失败：{stdout} {stderr}"));
    }
    let doc = load(&out_path).map_err(|e| format!("回读重定向动作失败：{e}"))?;
    let curves = doc["Curves"].as_array().map_or(0, Vec::len);
    let dur = doc["Meta"]["Duration"].as_f64().unwrap_or(0.0);
    let mut status = format!("离线跟踪完成 · {curves} 条轨道 · {dur:.2}s");
    if let Some(frames) = report["frame_count"].as_u64() {
        status += &format!(" · 人体 {}/{frames} 帧 · 面部 {}/{frames} 帧",
            report["pose_frames"], report["face_frames"]);
    }
    for warning in report["warnings"].as_array().into_iter().flatten().filter_map(Value::as_str) {
        status += &format!(" · {warning}");
    }
    Ok((doc, status))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn samples_each_motion_segment_type() {
        let values = serde_json::json!([
            0, 0, 0, 1, 10, 2, 2, 20, 3, 3, 30, 1, 3.25, 30, 3.75, 40, 4, 40
        ]);
        let values = values.as_array().unwrap();
        let points = endpoints(values, 4.0).unwrap();
        for (time, expected) in [
            (0.5, 5.0),
            (1.5, 10.0),
            (2.5, 30.0),
            (3.5, 35.0),
            (4.0, 40.0),
        ] {
            assert!((sample(values, &points, time).unwrap() - expected).abs() < 1e-5);
        }
    }

    #[test]
    fn inserts_and_removes_linear_keyframes_without_changing_shape() {
        let mut values = serde_json::json!([0.0, 0.0, 0, 2.0, 20.0])
            .as_array()
            .unwrap()
            .clone();
        insert_keyframe(&mut values, 2.0, 0.5, 5.0).expect("insert");
        let pts = endpoints(&values, 2.0).expect("valid after insert");
        assert_eq!(pts.len(), 3);
        assert!((sample(&values, &pts, 0.5).unwrap() - 5.0).abs() < 1e-5);
        assert!((sample(&values, &pts, 1.25).unwrap() - 12.5).abs() < 1e-5);
        assert!(insert_keyframe(&mut values, 2.0, 0.5, 9.0).is_err());
        remove_keyframe(&mut values, 2.0, 1).expect("remove");
        let pts2 = endpoints(&values, 2.0).expect("valid after remove");
        assert_eq!(pts2.len(), 2);
        assert!((sample(&values, &pts2, 1.0).unwrap() - 10.0).abs() < 1e-5);
        assert!(remove_keyframe(&mut values, 2.0, 0).is_err());
    }

    #[test]
    fn bezier_keyframe_editing_preserves_valid_curve_contract() {
        let mut values = serde_json::json!([
            0.0, 0.0, 1, 0.25, 0.0, 0.75, 10.0, 1.0, 10.0
        ]).as_array().unwrap().clone();
        let before = sample(&values, &endpoints(&values, 1.0).unwrap(), 0.25).unwrap();
        insert_keyframe(&mut values, 1.0, 0.5, 5.0).expect("split bezier");
        let points = endpoints(&values, 1.0).expect("split remains valid");
        assert_eq!(points.len(), 3);
        assert!((sample(&values, &points, 0.25).unwrap() - before).abs() < 0.02);
        remove_keyframe(&mut values, 1.0, 1).expect("merge bezier");
        assert_eq!(endpoints(&values, 1.0).unwrap().len(), 2);
        assert!(validate(&serde_json::json!({
            "Meta": {"Duration": 1.0},
            "Curves": [{"Id": "ParamAngleX", "Segments": values}]
        })).is_ok());
    }

    #[test]
    fn rejects_malformed_documents_without_panicking() {
        assert!(validate(&serde_json::json!({})).is_err());
        assert!(validate(&serde_json::json!({"Meta":{"Duration":0},"Curves":[]})).is_err());
        assert!(
            validate(&serde_json::json!({
                "Meta":{"Duration":1.0},
                "Curves":[{"Id":"ParamAngleX","Segments":[0.0,0.0,0,0.5]}]
            }))
            .is_err()
        );
        assert!(sample(&[], &[], 0.0).is_none());
    }

    #[test]
    fn video_calibration_does_not_leak_between_clips() {
        let mut editor = Editor::default();
        editor.fit_video_pose = true;
        editor.path = "previous.motion3.json".into();
        editor.load_demo_motion();
        assert!(!editor.fit_video_pose && editor.path.is_empty());
        editor.fit_video_pose = true;
        editor.apply_performance_clip("dance").unwrap();
        assert!(!editor.fit_video_pose);
        editor.fit_video_pose = true;
        editor.load_document(sample_motion_document(), "clip");
        assert!(!editor.fit_video_pose);
    }

    #[test]
    fn built_in_demo_motion_passes_validation() {
        let doc = sample_motion_document();
        assert!(validate(&doc).is_ok());
    }

    #[test]
    fn performance_clips_validate_and_respect_strength() {
        let smile = performance_document("smile", 0.8).unwrap();
        assert!(validate(&smile).is_ok());
        assert_eq!(smile["Curves"].as_array().unwrap().len(), 9);
        assert_eq!(smile["Meta"]["Duration"], 3.0);
        assert_eq!(smile["Meta"]["Loop"], false);

        let full = performance_document("smile", 1.0).unwrap();
        let half = performance_document("smile", 0.5).unwrap();
        let angle_full = full["Curves"][0]["Segments"][4].as_f64().unwrap();
        let angle_half = half["Curves"][0]["Segments"][4].as_f64().unwrap();
        assert!((angle_half - angle_full * 0.5).abs() < 1e-6);

        let dance = performance_document("dance", 1.0).unwrap();
        assert!(validate(&dance).is_ok());
        assert_eq!(dance["Meta"]["Loop"], true);
        assert_eq!(dance["Curves"].as_array().unwrap().len(), 12);
        assert!(performance_document("unknown", 1.0).is_err());
    }
}
