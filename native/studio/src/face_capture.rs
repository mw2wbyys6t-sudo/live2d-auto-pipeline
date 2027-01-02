use std::{
    collections::BTreeMap,
    sync::{
        Arc,
        atomic::{AtomicBool, Ordering},
        mpsc,
    },
    time::{Duration, Instant},
};

use eframe::egui::{self, Margin, RichText, Stroke};
use serde::Deserialize;

use crate::{
    api,
    compliance::{ConsentState, EventLog, LogLevel},
    i18n::Lang,
    inference::Segmentation,
    live_preview::{Live2DParams, LivePreview},
    theme,
};

#[derive(Clone, Debug, Default, Deserialize)]
#[serde(default)]
pub struct TrackingFrame {
    pub live2d_params: BTreeMap<String, f32>,
    pub fps: f32,
    pub timestamp: u64,
    pub detection_confidence: Option<f32>,
    pub input_source: String,
}

/// 把原生面捕帧的 Live2D 参数映射到 2.5D 预览参数，并应用镜像、死区与范围限制。
pub fn apply_tracking_params(
    params: &mut Live2DParams,
    values: &BTreeMap<String, f32>,
    deadzone: f32,
    mirror: bool,
) -> bool {
    if values.is_empty() {
        return false;
    }
    let get = |key: &str| values.get(key).copied().filter(|v|v.is_finite());
    let axis = |key: &str, sign: f32| -> Option<f32> {
        get(key).map(|value| {
            let value = value * sign;
            if value.abs() < deadzone * 30.0 {
                0.0
            } else {
                value.clamp(-30.0, 30.0)
            }
        })
    };
    let mirror_sign = if mirror { -1.0 } else { 1.0 };
    if let Some(value) = axis("ParamAngleX", mirror_sign) {
        params.angle_x = value;
    }
    if let Some(value) = axis("ParamAngleY", 1.0) {
        params.angle_y = value;
    }
    if let Some(value) = axis("ParamAngleZ", mirror_sign) {
        params.angle_z = value;
    }
    if let Some(value) = get("ParamBodyAngleX") {
        params.body_angle_x = value.clamp(-10.0, 10.0);
    }
    if let Some(value) = get("ParamBodyAngleZ") {
        params.body_angle_z = value.clamp(-10.0, 10.0);
    }
    if let Some(value) = get("ParamEyeLOpen") {
        params.eye_l_open = value.clamp(0.0, 1.0);
    }
    if let Some(value) = get("ParamEyeROpen") {
        params.eye_r_open = value.clamp(0.0, 1.0);
    }
    if let Some(value) = get("ParamEyeBallX") {
        params.eyeball_x = (value * mirror_sign).clamp(-1.0, 1.0);
    }
    if let Some(value) = get("ParamEyeBallY") {
        params.eyeball_y = value.clamp(-1.0, 1.0);
    }
    if let Some(value) = get("ParamMouthOpenY") {
        params.mouth_open = value.clamp(0.0, 1.0);
    }
    if let Some(value) = get("ParamBreath") {
        params.breath = value.clamp(0.0, 1.0);
    }
    true
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub enum CaptureSource {
    #[default]
    Camera,
    VideoFile,
}

/// Real One-Euro low-pass filter for jitter-free head/eye/mouth tracking (reserved for P4 live tracker runtime).
#[allow(dead_code)]
#[derive(Clone, Debug)]
pub struct OneEuroFilter {
    min_cutoff: f32,
    beta: f32,
    d_cutoff: f32,
    prev_x: Option<f32>,
    prev_dx: f32,
}

impl Default for OneEuroFilter {
    fn default() -> Self {
        Self {
            min_cutoff: 1.2,
            beta: 0.04,
            d_cutoff: 1.0,
            prev_x: None,
            prev_dx: 0.0,
        }
    }
}

#[allow(dead_code)]
impl OneEuroFilter {
    fn alpha(dt: f32, cutoff: f32) -> f32 {
        let tau = 1.0 / (2.0 * std::f32::consts::PI * cutoff.max(0.01));
        1.0 / (1.0 + tau / dt.max(1e-4))
    }

    pub fn update(&mut self, x: f32, dt: f32) -> f32 {
        let Some(prev_x) = self.prev_x else {
            self.prev_x = Some(x);
            self.prev_dx = 0.0;
            return x;
        };
        let dx = (x - prev_x) / dt.max(1e-4);
        let a_d = Self::alpha(dt, self.d_cutoff);
        let edx = self.prev_dx + a_d * (dx - self.prev_dx);
        let cutoff = self.min_cutoff + self.beta * edx.abs();
        let a = Self::alpha(dt, cutoff);
        let out = prev_x + a * (x - prev_x);
        self.prev_x = Some(out);
        self.prev_dx = edx;
        out
    }

    pub fn reset(&mut self) {
        self.prev_x = None;
        self.prev_dx = 0.0;
    }

    pub fn current(&self) -> f32 {
        self.prev_x.unwrap_or(0.0)
    }
}

pub struct FaceCapturePanel {
    view:crate::motion::PerformanceView,
    trace:std::collections::VecDeque<[f32;3]>,
    pub source: CaptureSource,
    pub camera_index: i32,
    pub video_path: String,
    live_video: Option<String>,
    pub send_video_to_motion: bool,
    pub mirror: bool,
    pub deadzone: f32,
    pub min_cutoff: f32,
    pub beta: f32,
    pub neutral_calibrated: bool,
    neutral_angle: [f32; 3],
    pub tracking_active: bool,
    filter_x: OneEuroFilter,
    filter_y: OneEuroFilter,
    filter_z: OneEuroFilter,
    frame_stop: Option<Arc<AtomicBool>>,
    frame_rx: Option<mpsc::Receiver<Result<Option<TrackingFrame>, String>>>,
    live_frame: Option<TrackingFrame>,
    last_frame_at: Option<Instant>,
    frame_error: Option<String>,
    bound_port: u16,
    pub(crate) recording: bool,
    record_started: Option<Instant>,
    recorded_frames: Vec<(f64, [f32; 10])>,
    pub status: String,
}

impl Default for FaceCapturePanel {
    fn default() -> Self {
        Self {
            view:crate::motion::PerformanceView::new(true),
            trace:std::collections::VecDeque::with_capacity(90),
            source: CaptureSource::Camera,
            camera_index: 0,
            live_video: None,
            video_path: String::new(),
            send_video_to_motion: false,
            mirror: true,
            deadzone: 0.02,
            min_cutoff: 1.2,
            beta: 0.04,
            neutral_calibrated: false,
            neutral_angle: [0.0; 3],
            tracking_active: false,
            filter_x: OneEuroFilter {
                min_cutoff: 1.2,
                beta: 0.04,
                d_cutoff: 1.0,
                prev_x: None,
                prev_dx: 0.0,
            },
            filter_y: OneEuroFilter {
                min_cutoff: 1.2,
                beta: 0.04,
                d_cutoff: 1.0,
                prev_x: None,
                prev_dx: 0.0,
            },
            filter_z: OneEuroFilter {
                min_cutoff: 1.2,
                beta: 0.04,
                d_cutoff: 1.0,
                prev_x: None,
                prev_dx: 0.0,
            },
            frame_stop: None,
            frame_rx: None,
            live_frame: None,
            last_frame_at: None,
            frame_error: None,
            bound_port: 0,
            recording: false,
            record_started: None,
            recorded_frames: Vec::new(),
            status: "待机 · 请先授权摄像头。画面只在本机处理，仅记录追踪有效的帧".into(),
        }
    }
}

impl FaceCapturePanel {
    pub fn bake_recorded_motion3(&self) -> Option<serde_json::Value> {
        if self.recorded_frames.len() < 2 {
            return None;
        }
        let param_ids = [
            "ParamAngleX",
            "ParamAngleY",
            "ParamAngleZ",
            "ParamEyeBallX",
            "ParamEyeBallY",
            "ParamMouthOpenY",
            "ParamEyeLOpen",
            "ParamEyeROpen",
            "ParamBodyAngleX",
            "ParamBodyAngleZ",
        ];
        let origin = self.recorded_frames[0].0;
        let duration = self
            .recorded_frames
            .last()
            .map_or(0.0, |(t, _)| *t-origin);
        let mut curves = Vec::new();
        let mut total_segments = 0_usize;
        let mut total_points = 0_usize;
        for (idx, pid) in param_ids.iter().enumerate() {
            let mut segs: Vec<serde_json::Value> = Vec::new();
            for (fi, (t, vals)) in self.recorded_frames.iter().enumerate() {
                let tv = ((*t-origin) * 1000.0).round() / 1000.0;
                let vv = (vals[idx] as f64 * 1000.0).round() / 1000.0;
                if fi > 0 {
                    segs.push(serde_json::json!(0));
                    total_segments += 1;
                }
                segs.push(serde_json::json!(tv));
                segs.push(serde_json::json!(vv));
                total_points += 1;
            }
            curves.push(serde_json::json!({
                "Target": "Parameter",
                "Id": pid,
                "Segments": segs,
            }));
        }
        Some(serde_json::json!({
            "Version": 3,
            "Meta": {
                "Duration": (duration * 1000.0).round() / 1000.0,
                "Fps": 30.0,
                "Loop": true,
                "AreBeziersRestricted": true,
                "CurveCount": curves.len(),
                "TotalSegmentCount": total_segments,
                "TotalPointCount": total_points,
                "UserDataCount": 0,
                "TotalUserDataSize": 0
            },
            "Curves": curves,
        }))
    }
    pub(crate) fn start_tracking(&mut self, ctx: &egui::Context, port: u16) {
        self.stop_tracking();
        self.live_frame = None;
        self.last_frame_at = None;
        self.frame_error = None;
        self.bound_port = port;
        let stop = Arc::new(AtomicBool::new(false));
        let (sender, receiver) = mpsc::channel();
        self.frame_stop = Some(stop.clone());
        self.frame_rx = Some(receiver);
        let ctx = ctx.clone();
        let video = self.source == CaptureSource::VideoFile;
        self.live_video = video.then(||self.video_path.trim().to_string());
        let request = match &self.live_video {
            Some(path) => serde_json::json!({"source":"video","video_path":path,"video_loop":true}),
            None => serde_json::json!({"source":"camera","camera_id":self.camera_index}),
        };
        std::thread::spawn(move || {
            // Older engines accepted empty POST bodies as camera requests.
            // Never send a video request to an engine without video support.
            if video {
                let status = api::get_json::<serde_json::Value>(port,"/api/tracking/status",Duration::from_secs(3));
                if !status.is_ok_and(|v| v["video_available"] == true) {
                    let _=sender.send(Err("当前引擎无法读取本地视频，请检查安装文件".into()));
                    ctx.request_repaint();
                    return;
                }
            }
            if stop.load(Ordering::SeqCst) { return; }
            let started: Result<serde_json::Value, String> = api::post_json(
                port,
                "/api/tracking/start",
                &request,
                Duration::from_secs(10),
            );
            if let Err(error) = started {
                let _ = sender.send(Err(format!("启动原生面捕失败：{error}")));
                ctx.request_repaint();
                return;
            }
            let mut last_error: Option<String> = None;
            let mut check = Instant::now();
            while !stop.load(Ordering::SeqCst) {
                match api::get_json::<Option<TrackingFrame>>(
                    port,
                    "/api/tracking/frame",
                    Duration::from_secs(2),
                ) {
                    Ok(Some(frame)) => {
                        if video && frame.input_source != "video" {
                            let _ = sender.send(Err("引擎返回了其他输入源，视频追踪已停止".into()));
                            break;
                        }
                        last_error = None;
                        let _ = sender.send(Ok(Some(frame)));
                    }
                    Ok(None) => {
                        if last_error.take().is_some() {
                            let _ = sender.send(Ok(None));
                        }
                    }
                    Err(error) => {
                        let message = format!("面捕帧读取失败：{error}");
                        if last_error.as_deref() != Some(message.as_str()) {
                            last_error = Some(message.clone());
                            let _ = sender.send(Err(message));
                        }
                    }
                }
                if check.elapsed().as_millis() >= 900 {
                    check = Instant::now();
                    if let Ok(v) = api::get_json::<serde_json::Value>(port,"/api/tracking/status",Duration::from_secs(2))
                        && v["running"] == false {
                        let msg=v["last_error"].as_str().filter(|s| !s.is_empty()).unwrap_or("追踪已结束");
                        let _=sender.send(Err(msg.to_owned()));
                        ctx.request_repaint();
                        return;
                    }
                }
                ctx.request_repaint();
                std::thread::sleep(Duration::from_millis(24));
            }
        });
    }

    pub(crate) fn stop_tracking(&mut self) {
        self.trace.clear();
        self.live_video = None;
        if let Some(stop) = self.frame_stop.take() {
            stop.store(true, Ordering::SeqCst);
        }
        self.frame_rx = None;
        self.live_frame = None;
        self.last_frame_at = None;
        if self.bound_port != 0 {
            let _ = api::post_json::<serde_json::Value, _>(
                self.bound_port,
                "/api/tracking/stop",
                &serde_json::json!({}),
                Duration::from_secs(5),
            );
            self.bound_port = 0;
        }
    }

    fn poll_frames(&mut self) {
        let Some(rx) = &self.frame_rx else { return };
        let mut disconnected = false;
        loop {
            match rx.try_recv() {
                Ok(Ok(Some(mut frame))) => {
                    frame.live2d_params.retain(|k,v|v.is_finite()&&matches!(k.as_str(),
                        "ParamAngleX"|"ParamAngleY"|"ParamAngleZ"|"ParamBodyAngleX"|"ParamBodyAngleZ"|
                        "ParamEyeLOpen"|"ParamEyeROpen"|"ParamEyeBallX"|"ParamEyeBallY"|"ParamMouthOpenY"|"ParamBreath"|
                        "ParamMouthForm"|"ParamBrowLY"|"ParamBrowRY"|"ParamEyeLSmile"|"ParamEyeRSmile"|"ParamCheekPuff"));
                    if frame.live2d_params.is_empty(){continue;}
                    if !frame.fps.is_finite()||frame.fps<0.{frame.fps=0.;}

                    if (frame.timestamp != 0 || frame.input_source == "video") && self.live_frame.as_ref().is_some_and(|old| old.timestamp == frame.timestamp) {
                        continue;
                    }
                    self.live_frame = Some(frame);
                    self.last_frame_at = Some(Instant::now());
                    self.frame_error = None;
                }
                Ok(Ok(None)) => {}
                Ok(Err(error)) => {
                    self.frame_error = Some(error);
                }
                Err(mpsc::TryRecvError::Empty) => break,
                Err(mpsc::TryRecvError::Disconnected) => {
                    disconnected = true;
                    break;
                }
            }
        }
        if disconnected {
            self.frame_rx = None;
            self.frame_stop = None;
            self.bound_port = 0;
            if self.tracking_active {
                self.tracking_active = false;
                self.status = self
                    .frame_error
                    .clone()
                    .unwrap_or_else(|| "面捕已停止".into());
            }
        }
    }

    pub fn set_video_path(&mut self, path: &std::path::Path) {
        self.video_path = path.to_string_lossy().into_owned();
        self.source = CaptureSource::VideoFile;
        self.status = format!("已选择本地视频文件：{}", path.display());
    }

    pub fn update_capture(&mut self, ctx:&egui::Context, live_preview:&mut LivePreview,
                          authorized:bool, panel_visible:bool) -> bool {
        let previous = self.last_frame_at;
        self.poll_frames();
        let fresh = previous != self.last_frame_at;
        let authorized = match self.source {
            CaptureSource::Camera => authorized && self.live_video.is_none(),
            CaptureSource::VideoFile => self.live_video.as_deref().is_some_and(
                |path| !path.is_empty() && path == self.video_path.trim()),
        };
        let has_signal = authorized && self.has_recent_signal();
        if !authorized && (self.tracking_active || self.frame_stop.is_some()) {
            self.stop_tracking();
            self.tracking_active = false;
            self.status = "追踪已停止，已录帧可导入动画".into();
            live_preview.set_face_capture_frame(None);
        }
        if self.tracking_active {
            self.filter_x.min_cutoff = self.min_cutoff;
            self.filter_x.beta = self.beta;
            self.filter_y.min_cutoff = self.min_cutoff;
            self.filter_y.beta = self.beta;
            self.filter_z.min_cutoff = self.min_cutoff;
            self.filter_z.beta = self.beta;
            // A repaint is not a new tracking sample. Run the filters once per new frame.
            let interval=previous.map(|t|t.elapsed().as_secs_f32()).unwrap_or(1./30.);
            if fresh && interval>1. {
                self.filter_x.reset();self.filter_y.reset();self.filter_z.reset();self.trace.clear();
            }
            let dt=interval.clamp(1./120.,0.1);

            let live = self
                .live_frame
                .clone()
                .filter(|frame| {
                    self.last_frame_at
                        .is_some_and(|at| at.elapsed() < Duration::from_secs(1))
                        && !frame.live2d_params.is_empty()
                });
            let sample = if let Some(frame) = live {
                let mut mapped = Live2DParams::default();
                apply_tracking_params(&mut mapped, &frame.live2d_params, 0.0, self.mirror);
                let filtered=|filter:&mut OneEuroFilter,x:f32|if fresh{filter.update(x,dt)}else{filter.current()};
                let fx = filtered(&mut self.filter_x,mapped.angle_x) - self.neutral_angle[0];
                let fy = filtered(&mut self.filter_y,mapped.angle_y) - self.neutral_angle[1];
                let fz = filtered(&mut self.filter_z,mapped.angle_z) - self.neutral_angle[2];
                let ax = if fx.abs() < self.deadzone * 30.0 { 0.0 } else { fx.clamp(-30.0, 30.0) };
                let ay = if fy.abs() < self.deadzone * 30.0 { 0.0 } else { fy.clamp(-30.0, 30.0) };
                let az = if fz.abs() < self.deadzone * 30.0 { 0.0 } else { fz.clamp(-30.0, 30.0) };
                let mut pose = vec![
                    ("ParamAngleX".into(), ax),
                    ("ParamAngleY".into(), ay),
                    ("ParamAngleZ".into(), az),
                    ("ParamBodyAngleX".into(), mapped.body_angle_x),
                    ("ParamBodyAngleZ".into(), mapped.body_angle_z),
                    ("ParamEyeLOpen".into(), mapped.eye_l_open),
                    ("ParamEyeROpen".into(), mapped.eye_r_open),
                    ("ParamEyeBallX".into(), mapped.eyeball_x),
                    ("ParamEyeBallY".into(), mapped.eyeball_y),
                    ("ParamMouthOpenY".into(), mapped.mouth_open),
                    ("ParamBreath".into(), mapped.breath),
                ];
                for k in ["ParamMouthForm","ParamEyeLSmile","ParamEyeRSmile","ParamBrowLY","ParamBrowRY","ParamCheekPuff"] {
                    if let Some(v)=frame.live2d_params.get(k) {
                        let lo=if k=="ParamMouthForm" || k.starts_with("ParamBrow") {-1.} else {0.};
                        pose.push((k.into(), v.clamp(lo,1.)));
                    }
                }
                pose.retain(|(key,_)|frame.live2d_params.contains_key(key));
                live_preview.set_face_capture_frame(Some(pose));
                live_preview.mixer.face_confidence=frame.detection_confidence.filter(|v|(0.0..=1.0).contains(v));
                if fresh{
                    if self.trace.len()>=90{self.trace.pop_front();}
                    self.trace.push_back([mapped.eye_l_open,mapped.eye_r_open,mapped.mouth_open]);
                }
                if panel_visible { live_preview.tick(ctx, true); }
                self.status = format!(
                    "面捕 · {} 个参数 · 每秒 {:.1} 帧 · 已平滑 · 本机处理",
                    frame.live2d_params.len(),
                    frame.fps
                );
                Some([ax, ay, az, mapped.eyeball_x, mapped.eyeball_y, mapped.mouth_open,
                      mapped.eye_l_open, mapped.eye_r_open, mapped.body_angle_x, mapped.body_angle_z])
            } else {
                live_preview.set_face_capture_frame(None);
                if panel_visible&&live_preview.has_layers(){neutral_preview(ctx,live_preview);}
                self.status = if self.recording { "追踪信号中断 · 等待有效帧，暂停采样" } else { "等待有效面捕帧" }.into();
                None
            };
            if self.recording && fresh
                && let (Some(started),Some(sample)) = (self.record_started,sample)
            {
                let elapsed = started.elapsed().as_secs_f64();
                let should_push = self
                    .recorded_frames
                    .last()
                    .is_none_or(|(prev_t, _)| elapsed - *prev_t >= 1.0 / 30.0);
                if should_push && self.recorded_frames.len() < 1800 {
                    self.recorded_frames.push((elapsed, sample));
                }
            }
        } else {
            live_preview.set_face_capture_frame(None);
            if panel_visible && live_preview.has_layers() {
                neutral_preview(ctx,live_preview);
            }
        }
        has_signal
    }

    pub fn has_recent_signal(&self) -> bool {
        self.tracking_active && self.last_frame_at.is_some_and(|t| t.elapsed()<Duration::from_secs(1))
            && self.live_frame.as_ref().is_some_and(|f| !f.live2d_params.is_empty())
    }

    #[allow(clippy::too_many_arguments)]
    pub fn draw_embedded(
        &mut self,
        ctx: &egui::Context,
        port: u16,
        lang: Lang,
        consent: &mut ConsentState,
        settings_dirty: &mut bool,
        log: &mut EventLog,
        show_left: bool,
        show_right: bool,
        expert_mode: bool,
        link_face_to_pet: &mut bool,
        active_model: &str,
        pet:&mut crate::pet_center::PetCenterPanel, tools:&crate::runtime_tools::Tools,
        jump_stage: &mut Option<crate::Stage>,
        trigger_action: &mut Option<crate::PathAction>,
        segmentation: Option<&Arc<Segmentation>>,
        live_preview: &mut LivePreview,
    ) -> Option<serde_json::Value> {
        let mut baked_motion: Option<serde_json::Value> = None;
        if let Some(seg) = segmentation {
            live_preview.sync_segmentation(ctx, seg);
        }
        // Motion curves remain in the editor. An old frame must not masquerade as tracking input.
        live_preview.set_timeline_frame(Vec::new());
        let has_signal = self.update_capture(ctx, live_preview, consent.camera_local_consent, true);
        let panel_frame = theme::side_panel_frame();
        let (left_def, left_range) = theme::side_panel_bounds(ctx, 244.0, 196.0, 330.0, show_right);

        if !live_preview.has_layers(){self.view.focus=false;}
        if show_left && !self.view.focus {
            egui::SidePanel::left("face-left")
                .default_width(left_def)
                .width_range(left_range)
                .frame(panel_frame)
                .show(ctx, |ui| {
                    egui::ScrollArea::vertical().id_salt("face_inputs").show(ui,|ui|{
                    theme::card_frame().show(ui, |ui| {
                        ui.label(
                            RichText::new(lang.pick("输入源", "Input Source"))
                                .size(13.0)
                                .strong(),
                        );
                        ui.add_space(4.0);
                        ui.horizontal(|ui| {
                            ui.spacing_mut().item_spacing.x = 5.0;
                            if theme::segmented_tab(
                                ui,
                                self.source == CaptureSource::Camera,
                                lang.pick("摄像头实时", "Camera"),
                            )
                            .clicked()
                            {
                                self.source = CaptureSource::Camera;
                            }
                            if theme::segmented_tab(
                                ui,
                                self.source == CaptureSource::VideoFile,
                                lang.pick("视频文件", "Video File"),
                            )
                            .clicked()
                            {
                                self.source = CaptureSource::VideoFile;
                            }
                        });
                        ui.add_space(4.0);
                        match self.source {
                            CaptureSource::Camera => {
                                ui.add_enabled(!self.tracking_active,
                                    egui::DragValue::new(&mut self.camera_index)
                                        .range(0..=8)
                                        .prefix(lang.pick("摄像头编号 ", "Camera index ")),
                                );
                            }
                            CaptureSource::VideoFile => {
                                ui.horizontal(|ui| {
                                    ui.add(
                                        egui::TextEdit::singleline(&mut self.video_path)
                                            .hint_text(lang.pick("选择本地 mp4/webm…", "Local mp4/webm path..."))
                                            .desired_width((ui.available_width() - 56.0).max(100.0)),
                                    );
                                    if ui.small_button(lang.pick("浏览…", "Browse…")).clicked() {
                                        *trigger_action = Some(crate::PathAction::FaceVideo);
                                    }
                                });
                                ui.small("循环读取本地视频，仅提取动作。也可转到动画区编辑全身动作。");
                                if ui.add_enabled(!self.tracking_active && !self.recording,
                                    egui::Button::new("转到动画提取动作")).clicked() {
                                    if std::path::Path::new(self.video_path.trim()).is_file() {
                                        self.send_video_to_motion = true;
                                    } else {
                                        self.status = "请先选择可读取的视频".into();
                                    }
                                }
                            }
                        }
                        ui.checkbox(
                            &mut self.mirror,
                            lang.pick("水平镜像映射", "Mirror horizontally"),
                        );
                        ui.small("推理设备由本地追踪服务选择");
                    });

                    ui.add_space(8.0);
                    theme::card_frame().show(ui, |ui| {
                        ui.label(
                            RichText::new(lang.pick("平滑预设与校准", "Smoothing Presets & Calibration"))
                                .size(13.0)
                                .strong(),
                        );
                        ui.add_space(4.0);
                        let is_smooth = (self.min_cutoff - 0.8).abs() < 0.05 && (self.beta - 0.02).abs() < 0.01;
                        let is_balanced = (self.min_cutoff - 1.2).abs() < 0.05 && (self.beta - 0.04).abs() < 0.01;
                        let is_snappy = (self.min_cutoff - 2.4).abs() < 0.05 && (self.beta - 0.08).abs() < 0.01;
                        ui.horizontal_wrapped(|ui| {
                            ui.spacing_mut().item_spacing.x = 4.0;
                            if theme::segmented_tab(ui, is_smooth, lang.pick("流畅直播", "Smooth"))
                                .on_hover_text("强防抖 · 适合直播或录屏")
                                .clicked()
                            {
                                self.min_cutoff = 0.8;
                                self.beta = 0.02;
                                self.deadzone = 0.03;
                            }
                            if theme::segmented_tab(ui, is_balanced, lang.pick("均衡默认", "Balanced"))
                                .on_hover_text("均衡 · 兼顾响应和稳定性")
                                .clicked()
                            {
                                self.min_cutoff = 1.2;
                                self.beta = 0.04;
                                self.deadzone = 0.02;
                            }
                            if theme::segmented_tab(ui, is_snappy, lang.pick("高响应", "Snappy"))
                                .on_hover_text("快速响应 · 适合测试细微表情")
                                .clicked()
                            {
                                self.min_cutoff = 2.4;
                                self.beta = 0.08;
                                self.deadzone = 0.01;
                            }
                        });
                        ui.add_space(4.0);
                        egui::CollapsingHeader::new(
                            RichText::new(lang.pick("高级防抖设置", "Advanced One-Euro Parameters"))
                                .size(11.0)
                                .color(theme::text_secondary()),
                        )
                        .id_salt("face-one-euro-adv")
                        .default_open(expert_mode)
                        .show(ui, |ui| {
                            ui.add(
                                egui::Slider::new(&mut self.min_cutoff, 0.2..=5.0)
                                    .text(lang.pick("截止频率", "MinCutoff")),
                            );
                            ui.add(
                                egui::Slider::new(&mut self.beta, 0.0..=0.5)
                                    .text("响应系数"),
                            );
                            ui.add(
                                egui::Slider::new(&mut self.deadzone, 0.0..=0.15)
                                    .text(lang.pick("死区", "Deadzone")),
                            );
                        });
                        ui.add_space(4.0);
                        ui.horizontal(|ui| {
                            if ui
                                .add_enabled(has_signal,
                                    theme::accent_outline_button(lang.pick("校准自然表情", "Calibrate Neutral"))
                                        .min_size(egui::vec2((ui.available_width() - 6.0) * 0.62, 28.0)),
                                )
                                .clicked()
                            {
                                self.neutral_angle = [
                                    self.filter_x.current(),
                                    self.filter_y.current(),
                                    self.filter_z.current(),
                                ];
                                self.neutral_calibrated = true;
                                self.status = lang
                                    .pick(
                                        "已记录中性校准基线（实时参数将扣除当前偏置）",
                                        "Neutral baseline captured (subtracted from live parameters)",
                                    )
                                    .into();
                                log.push(LogLevel::Info, "FACE", "Neutral calibration baseline updated");
                            }
                            if ui
                                .add_enabled(
                                    self.neutral_calibrated,
                                    egui::Button::new(lang.pick("重置", "Reset"))
                                        .min_size(egui::vec2((ui.available_width() - 2.0).max(40.0), 28.0)),
                                )
                                .clicked()
                            {
                                self.neutral_angle = [0.0; 3];
                                self.neutral_calibrated = false;
                                self.status = lang.pick("已重置中性校准偏置", "Neutral calibration reset").into();
                                log.push(LogLevel::Info, "FACE", "Neutral calibration reset");
                            }
                        });
                    });
                    });
                });
        }

        if show_right && !self.view.focus {
            let (right_def, right_range) = theme::side_panel_bounds(ctx, 252.0, 204.0, 340.0, show_left);
            egui::SidePanel::right("face-right")
                .default_width(right_def)
                .width_range(right_range)
                .frame(panel_frame)
                .show(ctx, |ui| {
                    egui::ScrollArea::vertical().id_salt("face_actions").show(ui,|ui|{
                    theme::card_frame().show(ui, |ui| {
                        ui.label(
                            RichText::new(if self.source==CaptureSource::Camera {lang.pick("摄像头权限", "Camera consent")} else {lang.pick("视频面捕","Track from video")})
                                .size(13.0)
                                .strong(),
                        );
                        ui.add_space(4.0);
                        let video=self.source==CaptureSource::VideoFile;
                        let can_start=self.tracking_active || if video {
                            std::path::Path::new(self.video_path.trim()).is_file()
                        } else {consent.camera_local_consent};
                        if video {
                            ui.small("不启动摄像头，不上传视频。");
                        } else {
                        theme::status_pill(
                            ui,
                            Some(consent.camera_local_consent),
                            if consent.camera_local_consent {
                                lang.pick("已授权仅本地处理", "Local-only consent granted")
                            } else {
                                lang.pick("未授权（已拦截启动）", "Consent required (blocked)")
                            },
                        );
                        ui.add_space(4.0);
                        if ui
                            .checkbox(
                                &mut consent.camera_local_consent,
                                lang.pick("仅本地处理，不上传不落日志", "Local-only, no upload or logs"),
                            )
                            .changed()
                        {
                            *settings_dirty = true;
                            log.push(
                                LogLevel::Info,
                                "PRIVACY",
                                format!("camera_local_consent={}", consent.camera_local_consent),
                            );
                        }
                        }
                        ui.add_space(6.0);
                        let btn_label = if self.tracking_active {
                            lang.pick("停止面捕追踪", "Stop Tracking")
                        } else {
                            lang.pick("启动面捕追踪", "Start Tracking")
                        };
                        if ui
                            .add_enabled(
                                can_start,
                                theme::primary_btn(btn_label, can_start)
                                    .min_size(egui::vec2(ui.available_width(), 30.0)),
                            )
                            .on_disabled_hover_text(lang.pick("请先选择本地视频，或授权使用摄像头", "Select a local video or grant camera consent"))
                            .clicked()
                        {
                            if self.tracking_active {
                                self.tracking_active = false;
                                self.stop_tracking();
                                self.status = lang.pick("已停止面捕追踪", "Face tracking stopped").into();
                                log.push(LogLevel::Info, "FACE", "Face tracker stopped");
                            } else {
                                self.tracking_active = true;
                                self.filter_x.reset();
                                self.filter_y.reset();
                                self.filter_z.reset();
                                self.start_tracking(ctx, port);
                                self.status = if video {"正在本机识别视频，等待首帧…".into()}else{ lang
                                    .pick(
                                        "正在启动摄像头面捕。画面只在本机处理，失去追踪时暂停录制",
                                        "Starting native tracking; sampling pauses without a signal · zero upload",
                                    )
                                    .into()};
                                log.push(LogLevel::Info, "FACE", "Native face tracker session requested");
                            }
                        }
                        if let Some(error) = &self.frame_error {
                            ui.label(
                                RichText::new(error)
                                    .size(10.5)
                                    .color(theme::status_warn()),
                            );
                        }
                    });
                    ui.add_space(8.0);
                    theme::card_frame().show(ui, |ui| {
                        ui.label(
                            RichText::new(lang.pick("桌宠与模型联动", "Pet & Model Linkage"))
                                .size(13.0)
                                .strong(),
                        );
                        ui.add_space(4.0);
                        ui.checkbox(
                            link_face_to_pet,
                            lang.pick("允许面捕参数实时联动桌宠", "Stream face params to Pet Center"),
                        );
                        if !active_model.trim().is_empty() {
                            ui.label(
                                RichText::new(format!("{}：{active_model}", lang.pick("外部模型", "External Model")))
                                    .size(10.5)
                                    .color(theme::text_secondary()),
                            );
                        } else if live_preview.has_layers() {
                            theme::status_pill(
                                ui,
                                Some(true),
                                lang.pick("已连接当前角色", "Local 2.5D character linked"),
                            );
                        } else {
                            ui.label(
                                RichText::new(lang.pick("请先在「分层」导入立绘或 PSD", "No character loaded yet"))
                                    .size(10.5)
                                    .color(theme::text_muted()),
                            );
                        }
                        ui.add_space(4.0);
                        if ui
                            .add(
                                theme::accent_outline_button(lang.pick("前往桌宠中心 →", "Open Pet Center →"))
                                    .min_size(egui::vec2(ui.available_width(), 26.0)),
                            )
                            .clicked()
                        {
                            *jump_stage = Some(crate::Stage::Pet);
                        }
                        ui.add_space(4.0);
                        if self.recording {
                            ui.add(egui::ProgressBar::new(self.recorded_frames.len() as f32 / 1800.)
                                .text(format!("{} / 1800 帧 · 10 轨",self.recorded_frames.len())));
                            if self.recorded_frames.len() >= 1800 {
                                ui.colored_label(theme::status_warn(),"录制已满，请停止并导入动画");
                            }
                        }
                        let rec_label = if self.recording {
                            format!("停止并导入动画（{} 帧）", self.recorded_frames.len())
                        } else {
                            lang.pick("开始录制动作", "Record .motion3.json").into()
                        };
                        if ui
                            .add_enabled(
                                self.recording || has_signal,
                                egui::Button::new(rec_label)
                                    .min_size(egui::vec2(ui.available_width(), 28.0)),
                            )
                            .on_disabled_hover_text(lang.pick("请先授权并启动面捕追踪", "Start face tracking first"))
                            .clicked()
                        {
                            if self.recording {
                                self.recording = false;
                                if let Some(doc) = self.bake_recorded_motion3() {
                                    let frames = self.recorded_frames.len();
                                    self.status = format!("已将 {frames} 帧面部表情保存到动画曲线");
                                    log.push(LogLevel::Info, "FACE", format!("Baked {frames} frames to motion3"));
                                    baked_motion = Some(doc);
                                } else {
                                    self.status = "录制帧数不足（请保持追踪至少 0.2 秒）".into();
                                }
                            } else {
                                self.recorded_frames.clear();
                                self.record_started = Some(Instant::now());
                                self.recording = true;
                                self.status = "正在录制表情，每秒 30 帧…".into();
                            }
                        }
                    });
                    ui.add_space(6.);
                    theme::card_frame().show(ui,|ui|{
                        ui.strong("表情");
                        ui.horizontal_wrapped(|ui|{
                            for expression in crate::param_mixer::ExpressionPreset::ALL{
                                if ui.selectable_label(live_preview.mixer.expression==expression,expression.label()).clicked(){
                                    live_preview.set_expression(expression);
                                }
                            }
                        });
                    });
                    ui.add_space(6.);
                    theme::card_frame().show(ui,|ui|pet.face_voice(ui,tools));
                    });
                });
        }

        // Center split-pane: Source Feed (left) | Mapped Parameters (right)
        egui::CentralPanel::default()
            .frame(egui::Frame::new().fill(theme::bg_canvas()).inner_margin(Margin::same(12)))
            .show(ctx, |ui| {
                ui.label(RichText::new(&self.status).size(11.5).color(theme::text_secondary()));
                if !self.tracking_active && !self.view.focus {
                    ui.add_space(6.0);
                    theme::card_frame().show(ui, |ui| {
                        ui.horizontal_wrapped(|ui| {
                            ui.spacing_mut().item_spacing.x = 8.0;
                            let video=self.source==CaptureSource::VideoFile;
                            let step1_ok = if video {std::path::Path::new(self.video_path.trim()).is_file()} else {consent.camera_local_consent};
                            theme::badge(
                                ui,
                                if video { "① 选择本地视频" } else if step1_ok { "✓ ① 本地隐私授权" } else { "① 勾选右侧本地隐私授权" },
                                if step1_ok { theme::status_ok() } else { theme::accent_coral() },
                                if step1_ok { theme::status_ok_bg() } else { theme::badge_coral_bg() },
                            );
                            ui.label(RichText::new("→").color(theme::text_muted()));
                            theme::badge(
                                ui,
                                "② 启动面捕追踪",
                                if step1_ok { theme::accent_lavender() } else { theme::text_muted() },
                                theme::accent_lavender_bg(),
                            );
                            ui.label(RichText::new("→").color(theme::text_muted()));
                            theme::badge(
                                ui,
                                "③ 联动桌宠或录制动作",
                                theme::text_secondary(),
                                theme::bg_elevated(),
                            );
                        });
                    });
                }
                ui.add_space(8.0);
                if live_preview.has_layers(){
                    let available=ui.available_height();
                    let height=if self.view.focus{available-100.}else{(available*0.57).clamp(145.,570.)};
                    self.view.draw(ctx,ui,live_preview,height);
                    if self.view.focus{return;}
                }else{
                    ui.horizontal_wrapped(|ui|{
                        ui.weak("尚未载入角色。可先测试面捕信号或录制动作。");
                        if ui.button("前往创想工作区").clicked(){*jump_stage=Some(crate::Stage::Create);}
                    });
                }
                egui::ScrollArea::vertical().id_salt("face_diagnostics").show(ui,|ui|{
                    let resolved=&live_preview.resolved;
                    let signal=|ui:&mut egui::Ui|{
                        theme::card_frame().show(ui,|ui|{
                            ui.horizontal_wrapped(|ui|{
                                ui.strong("面部映射");
                                ui.colored_label(if has_signal{theme::status_ok()}else{theme::text_muted()},
                                    if has_signal{"本地信号"}else{"无实时信号"});
                            });
                            let (rect,_)=ui.allocate_exact_size(egui::vec2(ui.available_width(),152.),egui::Sense::hover());
                            let painter=ui.painter_at(rect);
                            painter.rect_filled(rect,8.,theme::viewport_bg());
                            draw_avatar(&painter,rect,resolved,has_signal);
                            if has_signal && let Some(f)=&self.live_frame{
                                ui.weak(format!("{:.1} FPS · {} ms 前",f.fps,self.last_frame_at.map_or(0,|t|t.elapsed().as_millis())));
                            }else if self.source==CaptureSource::VideoFile{ui.weak("选好本地视频后即可启动面捕。");}
                            else if !consent.camera_local_consent{ui.weak("尚未授权摄像头。");}
                            else{ui.weak("当前未收到追踪帧。");}
                            ui.weak("仅显示参数示意，不展示原始影像。");
                        });
                    };
                    let controls=|ui:&mut egui::Ui|{
                        theme::card_frame().show(ui,|ui|{
                            ui.strong("当前角色参数");
                            for (name,value,range) in [
                                ("左右转头",resolved.angle_x,30.),("抬头低头",resolved.angle_y,30.),
                                ("倾斜",resolved.angle_z,30.),("左眼开合",resolved.eye_l_open,0.),
                                ("右眼开合",resolved.eye_r_open,0.),("嘴巴开合",resolved.mouth_open,0.),
                                ("视线左右",resolved.eyeball_x,1.),("视线上下",resolved.eyeball_y,1.),
                                ("呼吸",resolved.breath,0.)
                            ]{
                                let rate=if range>0.{0.5+value/(range*2.)}else{value};
                                ui.horizontal(|ui|{
                                    ui.label(egui::RichText::new(name).small());
                                    let width=(ui.available_width()-69.).max(25.);
                                    ui.add(egui::ProgressBar::new(rate.clamp(0.,1.)).desired_width(width)
                                        .desired_height(5.).fill(theme::accent_lavender()));
                                    ui.monospace(format!("{value:+.2}"));
                                });
                            }
                            if let Some(vowels)=pet.lip_sync.current_vowels.filter(|_|pet.lip_sync.active){
                                ui.horizontal_wrapped(|ui|for (v,weight) in ["A","I","U","E","O"].iter().zip(vowels){
                                    ui.label(format!("{v} {:.0}%",weight.clamp(0.,1.)*100.));
                                });
                            }else{ui.weak("语音播放后显示可用口型权重。");}
                        });
                    };
                    if ui.available_width()<455. {signal(ui);controls(ui);}
                    else{ui.columns(2, |cols| {signal(&mut cols[0]);controls(&mut cols[1]);});}
                    if has_signal && self.trace.len()>1{
                        theme::card_frame().show(ui,|ui|{
                            ui.horizontal_wrapped(|ui|{
                                ui.strong(format!("最近 {} 帧",self.trace.len()));
                                for (name,col) in [("左眼",theme::accent_cyan()),("右眼",theme::accent_lavender()),("口型",theme::accent_coral())]{ui.colored_label(col,name);}
                            });
                            let (rect,_)=ui.allocate_exact_size(egui::vec2(ui.available_width(),72.),egui::Sense::hover());
                            let painter=ui.painter_at(rect);
                            painter.rect_filled(rect,6.,theme::viewport_bg());
                            for (k,color) in [theme::accent_cyan(),theme::accent_lavender(),theme::accent_coral()].into_iter().enumerate(){
                                let points=self.trace.iter().enumerate().map(|(i,values)|
                                    egui::pos2(rect.left()+rect.width()*i as f32/(self.trace.len()-1) as f32,
                                        rect.bottom()-3.-(rect.height()-6.)*values[k].clamp(0.,1.))
                                ).collect();
                                painter.add(egui::Shape::line(points,Stroke::new(1.4_f32,color)));
                            }
                        });
                    }
                    if *link_face_to_pet{
                        if let Some(instance)=pet.instances.get(pet.selected){
                            let status=if instance.active{crate::pet_center::state_name(&instance.state)}else{"未启动"};
                            ui.label(format!("关联桌宠 · {} · {status}",instance.display_name));
                        }else{ui.weak("尚未选择桌宠。");}
                    }
                });
            });
        baked_motion
    }
}

// Keep the user's manual pose intact when returning to Rig. With no camera sample we
// still show expression and audio controls, but no stale timeline or showcase pose.
fn neutral_preview(ctx:&egui::Context,live:&mut LivePreview){
    let manual=std::mem::take(&mut live.params);
    live.tick(ctx,true);
    live.params=manual;
}

// Display only mapped values. An idle outline never emits tracking frames.
fn draw_avatar(p:&egui::Painter,r:egui::Rect,v:&crate::param_mixer::RigParams,live:bool){
    let size=(r.width()*0.34).min(r.height()*0.4).min(82.);
    let center=r.center();
    let (sn,cs)=if live{v.angle_z.to_radians().sin_cos()}else{(0.,1.)};
    let at=|x:f32,y:f32|center+egui::vec2(x*cs-y*sn,x*sn+y*cs)*size;
    let col=if live{theme::accent_cyan()}else{theme::text_muted()};
    let line=Stroke::new(1.8_f32,col);
    let (x,y)=if live{(v.angle_x/120.,-v.angle_y/145.)}else{(0.,0.)};
    let outline=(0..=48).map(|i|{
        let a=i as f32*std::f32::consts::TAU/48.;
        at(a.cos()*(0.84-0.13*a.sin()),a.sin()*1.08)
    }).collect::<Vec<_>>();
    p.add(egui::Shape::line(outline,line));
    for (side,eye,brow) in [(-1.,v.eye_l_open,v.brow_l_y),(1.,v.eye_r_open,v.brow_r_y)]{
        let u=x+side*0.32;
        let h=if live{eye.clamp(0.,1.)*0.112}else{0.10};
        let b=if live{-0.38-brow*0.07}else{-0.38};
        p.line_segment([at(u-0.15,y+b),at(u+0.15,y+b)],line);
        let pts=(0..=24).map(|i|{let a=i as f32*std::f32::consts::TAU/24.;at(u+a.cos()*0.15,y-0.12+a.sin()*h)}).collect::<Vec<_>>();
        p.add(egui::Shape::line(pts,line));
        if h>0.035{
            let gaze=if live{(v.eyeball_x*0.06,v.eyeball_y*0.04)}else{(0.,0.)};
            p.circle_filled(at(u+gaze.0,y-0.12-gaze.1),size*h*0.58,col);
        }
    }
    let (h,m)=if live{(v.mouth_open*0.16,v.mouth_form*0.1)}else{(0.,0.)};
    let lip=(0..=32).map(|i|{let a=i as f32*std::f32::consts::TAU/32.;at(x+0.24*a.cos(),y+0.48+h*a.sin()-m*a.cos().powi(2))}).collect::<Vec<_>>();
    p.add(egui::Shape::line(lip,line));
}

impl Drop for FaceCapturePanel {
    fn drop(&mut self) {
        self.stop_tracking();
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn capture_rebases_time_and_retains_asymmetric_blink() {
        let mut panel=FaceCapturePanel::default();
        let mut sample=[0.;10];
        sample[7]=1.;
        panel.recorded_frames=vec![(1.5,sample),(1.55,[1.;10])];
        let doc=panel.bake_recorded_motion3().unwrap();
        assert_eq!(doc["Meta"]["CurveCount"],10);
        assert_eq!(doc["Meta"]["Duration"],0.05);
        assert_eq!(doc["Curves"][6]["Segments"][0],0.);
        assert_eq!(doc["Curves"][6]["Segments"][1],0.);
        assert_eq!(doc["Curves"][7]["Segments"][1],1.);
    }

    #[test]
    fn polling_same_capture_timestamp_does_not_refresh_signal() {
        let mut panel=FaceCapturePanel::default();
        let (tx,rx)=mpsc::channel();
        panel.frame_rx=Some(rx);
        let frame=TrackingFrame{timestamp:11,live2d_params:BTreeMap::from([("ParamAngleX".into(),3.)]),..Default::default()};
        tx.send(Ok(Some(frame.clone()))).unwrap();
        panel.poll_frames();
        panel.last_frame_at=None;
        tx.send(Ok(Some(frame))).unwrap();
        panel.poll_frames();
        assert!(panel.last_frame_at.is_none());
    }

    #[test]
    fn invalid_capture_fields_cannot_create_a_tracking_signal(){
        let mut panel=FaceCapturePanel::default();
        panel.tracking_active=true;
        let (tx,rx)=mpsc::channel();
        panel.frame_rx=Some(rx);
        tx.send(Ok(Some(TrackingFrame{timestamp:1,live2d_params:BTreeMap::from([
            ("ParamEyeLOpen".into(),f32::NAN),("Unknown".into(),0.5)
        ]),..Default::default()}))).unwrap();
        panel.poll_frames();
        assert!(!panel.has_recent_signal());
        let mut params=Live2DParams::default();
        apply_tracking_params(&mut params,&BTreeMap::from([("ParamAngleY".into(),f32::INFINITY)]),0.02,false);
        assert!(params.angle_y.is_finite());
    }

    #[test]
    fn video_uses_its_own_consent_boundary_and_deduplicates_zero_pts(){
        let mut panel=FaceCapturePanel::default();
        panel.set_video_path(std::path::Path::new("local.mp4"));
        panel.live_video=Some(panel.video_path.clone());
        panel.tracking_active=true;
        let (tx,rx)=mpsc::channel();
        panel.frame_rx=Some(rx);
        let ctx=egui::Context::default();
        let mut preview=LivePreview::default();
        for _ in 0..2 {
            tx.send(Ok(Some(TrackingFrame{
                timestamp:0,input_source:"video".into(),detection_confidence:Some(0.82),
                live2d_params:BTreeMap::from([("ParamMouthOpenY".into(),0.74),("ParamMouthForm".into(),-0.4)]),
                ..Default::default()
            }))).unwrap();
            assert!(panel.update_capture(&ctx,&mut preview,false,false));
        }
        assert_eq!(panel.trace.len(),1);
        assert_eq!(preview.mixer.face_confidence,Some(0.82));
        let result=preview.mixer.resolve(&preview.params,None,0.,false);
        assert!((result.mouth_form+0.4).abs()<0.01);
        panel.source=CaptureSource::Camera;
        assert!(!panel.update_capture(&ctx,&mut preview,false,false));
        assert!(!panel.tracking_active && !preview.mixer.has_face());
    }

    #[test]
    fn repaint_does_not_refilter_or_duplicate_a_capture_sample(){
        let mut panel=FaceCapturePanel::default();
        panel.tracking_active=true;
        let (tx,rx)=mpsc::channel();
        panel.frame_rx=Some(rx);
        let ctx=egui::Context::default();let mut preview=LivePreview::default();
        for (timestamp,angle) in [(1,5.),(2,18.)]{
            tx.send(Ok(Some(TrackingFrame{timestamp,live2d_params:BTreeMap::from([
                ("ParamAngleX".into(),angle),("ParamEyeLOpen".into(),0.2)
            ]),..Default::default()}))).unwrap();
            assert!(panel.update_capture(&ctx,&mut preview,true,false));
        }
        let angle=panel.filter_x.current();
        assert!(panel.update_capture(&ctx,&mut preview,true,false));
        assert_eq!(panel.trace.len(),2);assert_eq!(panel.filter_x.current(),angle);
        assert!(!panel.update_capture(&ctx,&mut preview,false,false));assert!(panel.trace.is_empty());
    }

    #[test]
    fn tracking_frame_maps_live2d_params_with_mirror_and_deadzone() {
        let mut values = BTreeMap::new();
        values.insert("ParamAngleX".to_string(), 20.0);
        values.insert("ParamAngleY".to_string(), -0.2);
        values.insert("ParamAngleZ".to_string(), 5.0);
        values.insert("ParamBodyAngleX".to_string(), 4.0);
        values.insert("ParamEyeLOpen".to_string(), 0.25);
        values.insert("ParamMouthOpenY".to_string(), 0.7);
        values.insert("ParamEyeBallX".to_string(), 0.5);
        values.insert("ParamBreath".to_string(), 0.6);
        let mut params = Live2DParams::default();
        assert!(apply_tracking_params(&mut params, &values, 0.02, true));
        assert_eq!(params.angle_x, -20.0);
        assert_eq!(params.angle_y, 0.0);
        assert_eq!(params.angle_z, -5.0);
        assert_eq!(params.body_angle_x, 4.0);
        assert_eq!(params.eye_l_open, 0.25);
        assert_eq!(params.mouth_open, 0.7);
        assert_eq!(params.eyeball_x, -0.5);
        assert_eq!(params.breath, 0.6);
        assert!(!apply_tracking_params(&mut params, &BTreeMap::new(), 0.02, true));
    }

    #[test]
    fn one_euro_filter_smooths_step_and_resets() {
        let mut f = OneEuroFilter::default();
        assert_eq!(f.update(0.0, 1.0 / 60.0), 0.0);
        let y1 = f.update(1.0, 1.0 / 60.0);
        assert!(y1 > 0.0 && y1 < 1.0);
        let y2 = f.update(1.0, 1.0 / 60.0);
        assert!(y2 > y1 && y2 <= 1.0);
        f.reset();
        assert_eq!(f.update(0.5, 1.0 / 60.0), 0.5);
    }
}
