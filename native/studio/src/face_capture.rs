use std::{
    collections::BTreeMap,
    sync::{
        Arc,
        atomic::{AtomicBool, Ordering},
        mpsc,
    },
    time::{Duration, Instant},
};

use eframe::egui::{self, Color32, CornerRadius, Margin, RichText, Stroke};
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
    let get = |key: &str| values.get(key).copied();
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

#[derive(Clone, Debug, Default, Deserialize)]
#[serde(default)]
struct TrackingStatus {
    running: bool,
    last_error: String,
}

/// 构造发给 Go `/api/tracking/start` 的输入参数；视频模式缺少路径时直接报错。
pub fn tracking_start_payload(
    source: CaptureSource,
    camera_index: i32,
    video_path: &str,
    video_loop: bool,
) -> Result<serde_json::Value, String> {
    match source {
        CaptureSource::Camera => {
            if !(0..=32).contains(&camera_index) {
                return Err(format!("摄像头设备号超出范围：{camera_index}（允许 0–32）"));
            }
            Ok(serde_json::json!({
                "source": "camera",
                "camera_id": camera_index,
            }))
        }
        CaptureSource::VideoFile => {
            let path = video_path.trim();
            if path.is_empty() {
                return Err("请选择本地视频文件（mp4 / mov / webm / mkv / avi）".into());
            }
            let extension = std::path::Path::new(path)
                .extension()
                .and_then(|value| value.to_str())
                .map(|value| value.to_ascii_lowercase());
            if !matches!(
                extension.as_deref(),
                Some("mp4" | "mov" | "webm" | "mkv" | "avi")
            ) {
                return Err("视频文件仅支持 mp4 / mov / webm / mkv / avi".into());
            }
            Ok(serde_json::json!({
                "source": "video",
                "video_path": path,
                "video_loop": video_loop,
            }))
        }
    }
}

/// 只有真实面捕帧到达时才允许录制，禁止把任何模拟数据写入动作文件。
pub fn recording_gate(tracking_active: bool, has_live_frame: bool) -> bool {
    tracking_active && has_live_frame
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
    pub source: CaptureSource,
    pub camera_index: i32,
    pub video_path: String,
    pub video_loop: bool,
    pub mirror: bool,
    pub deadzone: f32,
    pub min_cutoff: f32,
    pub beta: f32,
    pub neutral_calibrated: bool,
    neutral_angle: [f32; 3],
    pub cpu_fallback: bool,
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
    recording: bool,
    record_started: Option<Instant>,
    recorded_frames: Vec<(f64, [f32; 6])>,
    pub status: String,
}

impl Default for FaceCapturePanel {
    fn default() -> Self {
        Self {
            source: CaptureSource::Camera,
            camera_index: 0,
            video_path: String::new(),
            video_loop: true,
            mirror: true,
            deadzone: 0.02,
            min_cutoff: 1.2,
            beta: 0.04,
            neutral_calibrated: false,
            neutral_angle: [0.0; 3],
            cpu_fallback: true,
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
            status:
                "待机 · 勾选本地隐私授权后可启动原生面捕（仅使用真实摄像头或本地视频帧，零上传）"
                    .into(),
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
        ];
        let duration = self
            .recorded_frames
            .last()
            .map_or(0.0, |(t, _)| *t)
            .max(0.1);
        let mut curves = Vec::new();
        let mut total_segments = 0_usize;
        let mut total_points = 0_usize;
        for (idx, pid) in param_ids.iter().enumerate() {
            let mut segs: Vec<serde_json::Value> = Vec::new();
            for (fi, (t, vals)) in self.recorded_frames.iter().enumerate() {
                let tv = (*t * 1000.0).round() / 1000.0;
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
    fn start_tracking(&mut self, ctx: &egui::Context, port: u16, payload: serde_json::Value) {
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
        std::thread::spawn(move || {
            let started: Result<serde_json::Value, String> = api::post_json(
                port,
                "/api/tracking/start",
                &payload,
                Duration::from_secs(10),
            );
            if let Err(error) = started {
                let _ = sender.send(Err(format!("启动原生面捕失败：{error}")));
                ctx.request_repaint();
                return;
            }
            let mut last_error: Option<String> = None;
            let mut last_frame_seen = Instant::now();
            let mut last_status_check = Instant::now() - Duration::from_secs(2);
            while !stop.load(Ordering::SeqCst) {
                match api::get_json::<Option<TrackingFrame>>(
                    port,
                    "/api/tracking/frame",
                    Duration::from_secs(2),
                ) {
                    Ok(Some(frame)) => {
                        last_error = None;
                        last_frame_seen = Instant::now();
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
                // 超过 2 秒没有真实帧时查询后端运行状态，避免视频结束/设备断开后
                // 界面仍误以为正在追踪。
                if last_frame_seen.elapsed() > Duration::from_secs(2)
                    && last_status_check.elapsed() > Duration::from_millis(500)
                {
                    last_status_check = Instant::now();
                    if let Ok(status) = api::get_json::<TrackingStatus>(
                        port,
                        "/api/tracking/status",
                        Duration::from_secs(2),
                    ) && !status.running
                    {
                        let message = if status.last_error.trim().is_empty() {
                            "面捕已停止（视频播放结束或设备断开）".to_owned()
                        } else {
                            format!("面捕已停止：{}", status.last_error.trim())
                        };
                        let _ = sender.send(Err(message));
                        break;
                    }
                }
                ctx.request_repaint();
                std::thread::sleep(Duration::from_millis(33));
            }
        });
    }

    fn stop_tracking(&mut self) {
        if let Some(stop) = self.frame_stop.take() {
            stop.store(true, Ordering::SeqCst);
        }
        self.frame_rx = None;
        self.live_frame = None;
        self.last_frame_at = None;
        self.recording = false;
        self.record_started = None;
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
                Ok(Ok(Some(frame))) => {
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

    /// 当前是否存在 1 秒内到达的真实面捕帧（用于预览与录制门禁）。
    pub fn has_live_frame(&self) -> bool {
        self.last_frame_at
            .is_some_and(|at| at.elapsed() < Duration::from_secs(1))
            && self
                .live_frame
                .as_ref()
                .is_some_and(|frame| !frame.live2d_params.is_empty())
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
        jump_stage: &mut Option<crate::Stage>,
        trigger_action: &mut Option<crate::PathAction>,
        segmentation: Option<&Arc<Segmentation>>,
        live_preview: &mut LivePreview,
    ) -> Option<serde_json::Value> {
        let mut baked_motion: Option<serde_json::Value> = None;
        if let Some(seg) = segmentation {
            live_preview.sync_segmentation(ctx, seg);
        }
        self.poll_frames();
        if !consent.camera_local_consent && (self.tracking_active || self.frame_stop.is_some()) {
            self.stop_tracking();
            self.tracking_active = false;
            self.recording = false;
            self.record_started = None;
            self.recorded_frames.clear();
            live_preview.set_face_capture_frame(None);
        }
        if self.tracking_active {
            self.filter_x.min_cutoff = self.min_cutoff;
            self.filter_x.beta = self.beta;
            self.filter_y.min_cutoff = self.min_cutoff;
            self.filter_y.beta = self.beta;
            self.filter_z.min_cutoff = self.min_cutoff;
            self.filter_z.beta = self.beta;
            let dt = ctx.input(|i| i.stable_dt).clamp(1.0 / 120.0, 0.05);

            let live = self.live_frame.clone().filter(|frame| {
                self.last_frame_at
                    .is_some_and(|at| at.elapsed() < Duration::from_secs(1))
                    && !frame.live2d_params.is_empty()
            });
            let has_live = live.is_some();
            if self.recording && !recording_gate(self.tracking_active, has_live) {
                self.recording = false;
                self.record_started = None;
                self.recorded_frames.clear();
                self.status = "真实面捕帧中断，录制已停止（未写入任何模拟数据）".into();
                log.push(
                    LogLevel::Warn,
                    "FACE",
                    "Recording stopped: real tracking frame unavailable",
                );
            }
            if let Some(frame) = live {
                let mut mapped = Live2DParams::default();
                apply_tracking_params(&mut mapped, &frame.live2d_params, 0.0, self.mirror);
                let fx = self.filter_x.update(mapped.angle_x, dt) - self.neutral_angle[0];
                let fy = self.filter_y.update(mapped.angle_y, dt) - self.neutral_angle[1];
                let fz = self.filter_z.update(mapped.angle_z, dt) - self.neutral_angle[2];
                let ax = if fx.abs() < self.deadzone * 30.0 {
                    0.0
                } else {
                    fx.clamp(-30.0, 30.0)
                };
                let ay = if fy.abs() < self.deadzone * 30.0 {
                    0.0
                } else {
                    fy.clamp(-30.0, 30.0)
                };
                let az = if fz.abs() < self.deadzone * 30.0 {
                    0.0
                } else {
                    fz.clamp(-30.0, 30.0)
                };
                let sample_6 = [
                    ax,
                    ay,
                    az,
                    mapped.eyeball_x,
                    mapped.eyeball_y,
                    mapped.mouth_open,
                ];
                live_preview.set_face_capture_frame(Some(vec![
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
                ]));
                live_preview.tick(ctx, true);
                self.status = format!(
                    "原生面捕帧 · {} 个参数 · {:.1} FPS · One-Euro 已平滑 · 零上传",
                    frame.live2d_params.len(),
                    frame.fps
                );
                if self.recording
                    && recording_gate(self.tracking_active, true)
                    && let Some(started) = self.record_started
                {
                    let elapsed = started.elapsed().as_secs_f64();
                    let should_push = self
                        .recorded_frames
                        .last()
                        .is_none_or(|(prev_t, _)| elapsed - *prev_t >= 1.0 / 30.0);
                    if should_push && self.recorded_frames.len() < 1800 {
                        self.recorded_frames.push((elapsed, sample_6));
                    }
                }
            } else {
                // 无真实帧时不再生成任何模拟参数；预览回到中性，录制保持关闭。
                live_preview.set_face_capture_frame(None);
                if live_preview.has_layers() {
                    live_preview.tick(ctx, false);
                }
                let source_hint = match self.source {
                    CaptureSource::Camera => "摄像头",
                    CaptureSource::VideoFile => "本地视频",
                };
                self.status = format!("等待真实面捕帧（{source_hint}，不生成模拟数据）· 零上传");
            }
        } else {
            live_preview.set_face_capture_frame(None);
            if live_preview.has_layers() {
                live_preview.tick(ctx, false);
            }
        }
        let panel_frame = egui::Frame::new()
            .fill(theme::bg_surface())
            .stroke(Stroke::new(1.0_f32, theme::border_subtle()))
            .inner_margin(Margin::same(10));

        if show_left {
            egui::SidePanel::left("face-left")
                .default_width(272.0)
                .frame(panel_frame)
                .show(ctx, |ui| {
                    theme::card_frame().show(ui, |ui| {
                        ui.label(
                            RichText::new(lang.pick("输入源", "Input Source"))
                                .size(13.0)
                                .strong(),
                        );
                        ui.add_space(4.0);
                        ui.add_enabled_ui(!self.tracking_active, |ui| {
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
                                    ui.add(
                                        egui::DragValue::new(&mut self.camera_index)
                                            .range(0..=32)
                                            .prefix(lang.pick("设备号 ", "Device ")),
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
                                    ui.checkbox(
                                        &mut self.video_loop,
                                        lang.pick("循环播放视频", "Loop video"),
                                    );
                                }
                            }
                        });
                        if self.tracking_active {
                            ui.label(
                                RichText::new(lang.pick(
                                    "追踪中：停止面捕后才能切换输入源或设备号",
                                    "Tracking active: stop tracking before changing source or device",
                                ))
                                .size(10.0)
                                .color(theme::text_muted()),
                            );
                        }
                        ui.checkbox(
                            &mut self.mirror,
                            lang.pick("水平镜像映射", "Mirror horizontally"),
                        );
                        ui.checkbox(
                            &mut self.cpu_fallback,
                            lang.pick("无 GPU 时自动回退 CPU", "CPU fallback if no GPU"),
                        );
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
                                .on_hover_text("强滤抖 · 适合直播/录屏 (MinCutoff 0.8 · Beta 0.02 · 死区 0.03)")
                                .clicked()
                            {
                                self.min_cutoff = 0.8;
                                self.beta = 0.02;
                                self.deadzone = 0.03;
                            }
                            if theme::segmented_tab(ui, is_balanced, lang.pick("均衡默认", "Balanced"))
                                .on_hover_text("响应与稳定均衡 (MinCutoff 1.2 · Beta 0.04 · 死区 0.02)")
                                .clicked()
                            {
                                self.min_cutoff = 1.2;
                                self.beta = 0.04;
                                self.deadzone = 0.02;
                            }
                            if theme::segmented_tab(ui, is_snappy, lang.pick("高响应", "Snappy"))
                                .on_hover_text("低延迟 · 适合快速表情测试 (MinCutoff 2.4 · Beta 0.08 · 死区 0.01)")
                                .clicked()
                            {
                                self.min_cutoff = 2.4;
                                self.beta = 0.08;
                                self.deadzone = 0.01;
                            }
                        });
                        ui.add_space(4.0);
                        egui::CollapsingHeader::new(
                            RichText::new(lang.pick("高级 One-Euro 滤波参数", "Advanced One-Euro Parameters"))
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
                                    .text("Beta"),
                            );
                            ui.add(
                                egui::Slider::new(&mut self.deadzone, 0.0..=0.15)
                                    .text(lang.pick("死区", "Deadzone")),
                            );
                        });
                        ui.add_space(4.0);
                        ui.horizontal(|ui| {
                            if ui
                                .add(
                                    theme::accent_outline_button(lang.pick("记录中性姿势", "Calibrate Neutral"))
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
        }

        if show_right {
            egui::SidePanel::right("face-right")
                .default_width(268.0)
                .frame(panel_frame)
                .show(ctx, |ui| {
                    theme::card_frame().show(ui, |ui| {
                        ui.label(
                            RichText::new(lang.pick("隐私与启动门禁", "Privacy & Consent Gate"))
                                .size(13.0)
                                .strong(),
                        );
                        ui.add_space(4.0);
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
                        ui.add_space(6.0);
                        let btn_label = if self.tracking_active {
                            lang.pick("停止面捕追踪", "Stop Tracking")
                        } else {
                            lang.pick("启动面捕追踪", "Start Tracking")
                        };
                        if ui
                            .add_enabled(
                                consent.camera_local_consent,
                                theme::primary_btn(btn_label, consent.camera_local_consent)
                                    .min_size(egui::vec2(ui.available_width(), 30.0)),
                            )
                            .on_disabled_hover_text(lang.pick("请先勾选本地隐私授权", "Grant local consent first"))
                            .clicked()
                        {
                            if self.tracking_active {
                                self.tracking_active = false;
                                self.recording = false;
                                self.record_started = None;
                                self.recorded_frames.clear();
                                self.stop_tracking();
                                self.status = lang.pick("已停止面捕追踪", "Face tracking stopped").into();
                                log.push(LogLevel::Info, "FACE", "Face tracker stopped");
                            } else {
                                match tracking_start_payload(
                                    self.source,
                                    self.camera_index,
                                    &self.video_path,
                                    self.video_loop,
                                ) {
                                    Ok(payload) => {
                                        self.tracking_active = true;
                                        self.filter_x.reset();
                                        self.filter_y.reset();
                                        self.filter_z.reset();
                                        self.start_tracking(ctx, port, payload);
                                        self.status = match self.source {
                                            CaptureSource::Camera => lang
                                                .pick(
                                                    "正在启动原生面捕（摄像头）；等待真实面捕帧 · 零上传",
                                                    "Starting native tracking (camera); waiting for real frames · zero upload",
                                                )
                                                .into(),
                                            CaptureSource::VideoFile => lang
                                                .pick(
                                                    "正在启动本地视频面捕；等待真实视频帧 · 零上传",
                                                    "Starting local video face capture; waiting for real frames · zero upload",
                                                )
                                                .into(),
                                        };
                                        log.push(
                                            LogLevel::Info,
                                            "FACE",
                                            "Native face tracker session requested",
                                        );
                                    }
                                    Err(error) => {
                                        self.frame_error = Some(error.clone());
                                        self.status = error.clone();
                                        log.push(LogLevel::Warn, "FACE", error);
                                    }
                                }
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
                                lang.pick("本地 2.5D 角色已联动", "Local 2.5D character linked"),
                            );
                        } else {
                            ui.label(
                                RichText::new(lang.pick("未加载角色（请先在「创作与分层」导入立绘/PSD）", "No character loaded yet"))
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
                        let rec_label = if self.recording {
                            format!("停止并导入动画（{} 帧）", self.recorded_frames.len())
                        } else {
                            lang.pick("开始录制为 .motion3.json", "Record .motion3.json").into()
                        };
                        let can_record =
                            recording_gate(self.tracking_active, self.has_live_frame());
                        if ui
                            .add_enabled(
                                can_record,
                                egui::Button::new(rec_label)
                                    .min_size(egui::vec2(ui.available_width(), 28.0)),
                            )
                            .on_disabled_hover_text(lang.pick(
                                "需要真实面捕帧才能录制（不会写入模拟数据）",
                                "Real tracking frames are required to record (no synthetic data)",
                            ))
                            .clicked()
                        {
                            if self.recording {
                                self.recording = false;
                                if let Some(doc) = self.bake_recorded_motion3() {
                                    let frames = self.recorded_frames.len();
                                    self.status = format!("已烘焙 {frames} 帧面捕曲线至动画模式");
                                    log.push(LogLevel::Info, "FACE", format!("Baked {frames} frames to motion3"));
                                    baked_motion = Some(doc);
                                } else {
                                    self.status = "录制帧数不足（请保持追踪至少 0.2 秒）".into();
                                }
                            } else {
                                self.recorded_frames.clear();
                                self.record_started = Some(Instant::now());
                                self.recording = true;
                                self.status = "正在 30fps 录制面捕关键帧…".into();
                            }
                        }
                    });
                });
        }

        // Center split-pane: Source Feed (left) | Mapped Parameters (right)
        egui::CentralPanel::default()
            .frame(egui::Frame::new().fill(theme::bg_canvas()).inner_margin(Margin::same(12)))
            .show(ctx, |ui| {
                ui.label(RichText::new(&self.status).size(11.5).color(theme::text_secondary()));
                if !self.tracking_active {
                    ui.add_space(6.0);
                    theme::card_frame().show(ui, |ui| {
                        ui.horizontal_wrapped(|ui| {
                            ui.spacing_mut().item_spacing.x = 8.0;
                            let step1_ok = consent.camera_local_consent;
                            theme::badge(
                                ui,
                                if step1_ok { "✓ ① 本地隐私授权" } else { "① 勾选右侧本地隐私授权" },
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
                                "③ 联动桌宠或录制 .motion3.json",
                                theme::text_secondary(),
                                theme::bg_elevated(),
                            );
                        });
                    });
                }
                ui.add_space(8.0);
                ui.columns(2, |cols| {
                    theme::elevated_card_frame(theme::bg_card()).show(&mut cols[0], |ui| {
                        ui.set_min_height(360.0);
                        ui.horizontal(|ui| {
                            ui.label(
                                RichText::new(lang.pick("源画面（本地）", "Source Feed (Local)"))
                                    .size(13.0)
                                    .strong(),
                            );
                            ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                                egui::Frame::new()
                                    .fill(Color32::from_rgba_unmultiplied(52, 211, 153, 28))
                                    .stroke(Stroke::new(1.0_f32, theme::status_ok()))
                                    .corner_radius(CornerRadius::same(10))
                                    .inner_margin(Margin::symmetric(8, 2))
                                    .show(ui, |ui| {
                                        ui.label(
                                            RichText::new("LOCAL ONLY · ZERO UPLOAD")
                                                .size(10.0)
                                                .strong()
                                                .color(theme::status_ok()),
                                        );
                                    });
                            });
                        });
                        ui.add_space(6.0);
                        let (rect, _) = ui.allocate_exact_size(
                            egui::vec2(ui.available_width(), 274.0),
                            egui::Sense::hover(),
                        );
                        ui.painter().rect(
                            rect,
                            CornerRadius::same(8),
                            theme::viewport_bg(),
                            Stroke::new(1.0_f32, theme::border_subtle()),
                            egui::StrokeKind::Inside,
                        );
                        let msg = if !consent.camera_local_consent {
                            lang.pick("等待隐私授权\n（不会采集任何画面）", "Awaiting privacy consent\n(no frames captured)").to_owned()
                        } else if self
                            .last_frame_at
                            .is_some_and(|at| at.elapsed() < Duration::from_secs(1))
                        {
                            format!(
                                "原生面捕帧 {} · 本地处理 · 零上传",
                                self.live_frame
                                    .as_ref()
                                    .map(|frame| format!("{:.1} FPS", frame.fps))
                                    .unwrap_or_else(|| "采集中".into())
                            )
                        } else if self.source == CaptureSource::Camera {
                            lang.pick(
                                "等待真实面捕帧（不生成模拟数据）\n本地处理 · 零上传",
                                "Waiting for real tracking frames (no synthetic data)\nLocal-only · Zero upload",
                            )
                            .to_owned()
                        } else if self.video_path.trim().is_empty() {
                            lang.pick(
                                "请选择本地视频文件后再启动面捕",
                                "Choose a local video file before starting face capture",
                            )
                            .to_owned()
                        } else {
                            lang.pick(
                                "本地视频面捕 · 等待真实视频帧（不生成模拟数据）",
                                "Local video face capture · waiting for real video frames (no synthetic data)",
                            )
                            .to_owned()
                        };
                        ui.painter().text(
                            rect.center(),
                            egui::Align2::CENTER_CENTER,
                            msg,
                            egui::FontId::proportional(13.0),
                            theme::text_muted(),
                        );
                        ui.add_space(6.0);
                        ui.horizontal(|ui| {
                            ui.monospace(
                                RichText::new(if self.cpu_fallback {
                                    "目标 30/60 FPS · <50ms · CPU 回退就绪"
                                } else {
                                    "目标 30/60 FPS · <50ms"
                                })
                                .size(10.5)
                                .color(theme::text_muted()),
                            );
                        });
                    });

                    theme::elevated_card_frame(theme::bg_card()).show(&mut cols[1], |ui| {
                        ui.set_min_height(360.0);
                        ui.label(
                            RichText::new(lang.pick("实时模型预览与参数映射", "Live Preview & Parameters"))
                                .size(13.0)
                                .strong(),
                        );
                        ui.add_space(4.0);
                        if live_preview.has_layers() {
                            let (prev_rect, _) = ui.allocate_exact_size(
                                egui::vec2(ui.available_width(), 170.0),
                                egui::Sense::hover(),
                            );
                            let painter = ui.painter_at(prev_rect);
                            painter.rect_filled(prev_rect, 8.0, theme::viewport_bg());
                            live_preview.paint(&painter, prev_rect, 1.0, false, false);
                            ui.add_space(6.0);
                        }
                        let p = &live_preview.resolved;
                        for (param, val_lbl, norm) in [
                            ("ParamAngleX (Yaw)", format!("{:+.1}°", p.angle_x), (p.angle_x + 30.0) / 60.0),
                            ("ParamAngleY (Pitch)", format!("{:+.1}°", p.angle_y), (p.angle_y + 30.0) / 60.0),
                            ("ParamAngleZ (Roll)", format!("{:+.1}°", p.angle_z), (p.angle_z + 30.0) / 60.0),
                            ("ParamEyeL/ROpen", format!("{:.2}", p.eye_l_open), p.eye_l_open),
                            ("ParamMouthOpenY", format!("{:.2}", p.mouth_open), p.mouth_open),
                            ("ParamEyeBallX", format!("{:+.2}", p.eyeball_x), (p.eyeball_x + 1.0) * 0.5),
                            ("ParamBreath", format!("{:.2}", p.breath), p.breath),
                        ] {
                            ui.horizontal(|ui| {
                                ui.label(RichText::new(param).size(11.0).color(theme::text_secondary()));
                                ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                                    ui.monospace(RichText::new(val_lbl).size(10.5).color(theme::accent_cyan()));
                                });
                            });
                            ui.add(
                                egui::ProgressBar::new(norm.clamp(0.0, 1.0))
                                    .desired_height(5.0)
                                    .corner_radius(CornerRadius::same(3))
                                    .fill(theme::accent_lavender()),
                            );
                            ui.add_space(2.0);
                        }
                        ui.add_space(4.0);
                        ui.horizontal(|ui| {
                            ui.label(
                                RichText::new(lang.pick("口型音素：", "Visemes:"))
                                    .size(11.0)
                                    .color(theme::text_muted()),
                            );
                            for v in ["A", "I", "U", "E", "O"] {
                                egui::Frame::new()
                                    .fill(theme::bg_surface())
                                    .stroke(Stroke::new(1.0_f32, theme::border_subtle()))
                                    .corner_radius(CornerRadius::same(5))
                                    .inner_margin(Margin::symmetric(7, 2))
                                    .show(ui, |ui| {
                                        ui.monospace(
                                            RichText::new(v)
                                                .size(11.0)
                                                .strong()
                                                .color(theme::accent_cyan()),
                                        );
                                    });
                            }
                        });
                    });
                });

                if *link_face_to_pet {
                    ui.add_space(10.0);
                    theme::card_frame().show(ui, |ui| {
                        ui.horizontal_wrapped(|ui| {
                            ui.label(
                                RichText::new(lang.pick("桌宠状态机联动：", "Linked Pet State:"))
                                    .size(12.0)
                                    .strong()
                                    .color(theme::accent_cyan()),
                            );
                            for (idx, st) in [
                                "idle", "sit", "pick", "drag", "fall", "stroke", "jump", "hide",
                                "alarm", "speak",
                            ]
                            .iter()
                            .enumerate()
                            {
                                let active = idx == 0;
                                egui::Frame::new()
                                    .fill(if active {
                                        Color32::from_rgba_unmultiplied(124, 92, 252, 40)
                                    } else {
                                        theme::bg_surface()
                                    })
                                    .stroke(Stroke::new(
                                        1.0_f32,
                                        if active {
                                            theme::accent_lavender()
                                        } else {
                                            theme::border_subtle()
                                        },
                                    ))
                                    .corner_radius(CornerRadius::same(10))
                                    .inner_margin(Margin::symmetric(8, 2))
                                    .show(ui, |ui| {
                                        ui.monospace(RichText::new(*st).size(10.5).color(
                                            if active {
                                                theme::text_primary()
                                            } else {
                                                theme::text_muted()
                                            },
                                        ));
                                    });
                            }
                        });
                    });
                }
            });
        baked_motion
    }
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
        assert!(!apply_tracking_params(
            &mut params,
            &BTreeMap::new(),
            0.02,
            true
        ));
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

    #[test]
    fn tracking_start_payload_passes_camera_and_video_options() {
        let camera = tracking_start_payload(CaptureSource::Camera, 2, "", false).unwrap();
        assert_eq!(camera["source"], "camera");
        assert_eq!(camera["camera_id"], 2);
        assert!(tracking_start_payload(CaptureSource::Camera, 33, "", false).is_err());

        let video =
            tracking_start_payload(CaptureSource::VideoFile, 0, "C:/clips/demo.mp4", true).unwrap();
        assert_eq!(video["source"], "video");
        assert_eq!(video["video_path"], "C:/clips/demo.mp4");
        assert_eq!(video["video_loop"], true);
        assert!(tracking_start_payload(CaptureSource::VideoFile, 0, "   ", true).is_err());
        assert!(tracking_start_payload(CaptureSource::VideoFile, 0, "demo.mov", false).is_ok());
        assert!(tracking_start_payload(CaptureSource::VideoFile, 0, "demo.txt", true).is_err());
    }

    #[test]
    fn recording_requires_real_frame_and_never_uses_synthetic_fallback() {
        assert!(!recording_gate(false, false));
        assert!(!recording_gate(true, false));
        assert!(!recording_gate(false, true));
        assert!(recording_gate(true, true));

        let mut panel = FaceCapturePanel::default();
        assert!(!panel.has_live_frame());
        panel.live_frame = Some(TrackingFrame::default());
        panel.last_frame_at = Some(Instant::now());
        assert!(!panel.has_live_frame(), "空参数帧不能视为真实帧");
        let mut params = BTreeMap::new();
        params.insert("ParamAngleX".to_string(), 10.0);
        panel.live_frame = Some(TrackingFrame {
            live2d_params: params,
            fps: 30.0,
            timestamp: 1,
        });
        panel.last_frame_at = Some(Instant::now());
        assert!(panel.has_live_frame());
        panel.last_frame_at = Some(Instant::now() - Duration::from_secs(2));
        assert!(!panel.has_live_frame(), "超过 1 秒的旧帧不能继续驱动录制");
    }
}
