#!/usr/bin/env python3
"""Local video-file face capture worker for Pygmalion Studio.

Run bundled MediaPipe Tasks (478-point face blendshapes + optional pose) locally and emit JSON
Lines for the desktop bridge, using the same protocol as native/face_tracker
(started / frame / stopped / error). With `--box-estimator` it uses the local OpenCV
YuNet box estimator (skin-tone fallback when YuNet is absent). A development install
without face_landmarker.task raises a clear error unless `--box-estimator` is set.

Important product rules:
  - strictly local: no network access, no upload, no logging/writing of frames;
  - no synthetic frames: a frame is emitted only when a face was detected;
  - when no face is detected the worker stays silent (the UI reports waiting);
  - `--loop` replays the video, otherwise the worker emits `stopped` at EOF.
"""
from __future__ import annotations

import argparse
from contextlib import ExitStack
import json
import math
import os
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np

ALLOWED_EXTENSIONS = {".mp4", ".mov", ".webm", ".mkv", ".avi"}
REPO_ROOT = Path(__file__).resolve().parent.parent


@dataclass
class FaceObservation:
    x: float
    y: float
    w: float
    h: float
    roll_deg: float = 0.0


def _emit(payload: Dict[str, Any]) -> None:
    print(json.dumps(payload, ensure_ascii=False), flush=True)


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, float(value)))


def _find_yunet_model() -> Optional[Path]:
    candidates = [
        REPO_ROOT.parent / "models" / "face_detection_yunet_2023mar.onnx",
        REPO_ROOT / "models" / "face" / "face_detection_yunet_2023mar.onnx",
        REPO_ROOT / "models" / "face_detection_yunet_2023mar.onnx",
        Path.cwd() / "models" / "face" / "face_detection_yunet_2023mar.onnx",
        Path.cwd() / "models" / "face_detection_yunet_2023mar.onnx",
    ]
    if os.getenv("LIVE2D_MODELS_DIR"):
        candidates.insert(0, Path(os.environ["LIVE2D_MODELS_DIR"]) / "face_detection_yunet_2023mar.onnx")
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


class FaceDetector:
    """YuNet ONNX detector with a skin-tone fallback."""

    def __init__(self) -> None:
        self._yunet = None
        self._yunet_model = _find_yunet_model()
        self.backend = "skin_tone_fallback"

    def _ensure_yunet(self, width: int, height: int) -> bool:
        if self._yunet is not None:
            try:
                self._yunet.setInputSize((width, height))
                return True
            except Exception:
                self._yunet = None
        if not self._yunet_model:
            return False
        try:
            creator = getattr(cv2, "FaceDetectorYN_create", None) or getattr(cv2.FaceDetectorYN, "create", None)
            if creator is None:
                return False
            self._yunet = creator(str(self._yunet_model), "", (width, height), 0.6, 0.3, 500)
            self.backend = "yunet_onnx"
            return True
        except Exception:
            self._yunet = None
            return False

    def confidence_at(self, rgb, centre):
        """Return an independent matched YuNet detection score, not a blendshape value."""
        h, w = rgb.shape[:2]
        if not self._ensure_yunet(w, h):
            return None
        try:
            _, faces = self._yunet.detect(cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR))
            if faces is not None:
                cx, cy = centre[0] * w, centre[1] * h
                scores = [float(row[-1]) for row in faces
                          if row[0] <= cx <= row[0] + row[2] and row[1] <= cy <= row[1] + row[3]
                          and math.isfinite(row[-1]) and 0 <= row[-1] <= 1]
                if len(scores) == 1:
                    return scores[0]
        except cv2.error:
            pass
        return None

    def detect(self, frame_bgr: np.ndarray) -> Optional[FaceObservation]:
        h, w = frame_bgr.shape[:2]
        if self._ensure_yunet(w, h):
            try:
                _, faces = self._yunet.detect(frame_bgr)
            except Exception:
                faces = None
            if faces is not None and len(faces) > 0:
                best = max(faces, key=lambda row: float(row[2]) * float(row[3]))
                x, y, bw, bh = float(best[0]), float(best[1]), float(best[2]), float(best[3])
                roll = 0.0
                if len(best) >= 6:
                    # YuNet 5-point landmarks: right eye, left eye, nose, right/left mouth.
                    reye = (float(best[4]), float(best[5]))
                    leye = (float(best[6]), float(best[7]))
                    roll = math.degrees(math.atan2(leye[1] - reye[1], leye[0] - reye[0]))
                if bw >= 12 and bh >= 12:
                    return FaceObservation(x, y, bw, bh, _clamp(roll, -30.0, 30.0))
        return self._detect_skin(frame_bgr)

    @staticmethod
    def _detect_skin(frame_bgr: np.ndarray) -> Optional[FaceObservation]:
        h, w = frame_bgr.shape[:2]
        if h < 24 or w < 24:
            return None
        ycrcb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2YCrCb)
        mask = cv2.inRange(ycrcb, (0, 133, 77), (255, 173, 127))
        kernel = np.ones((5, 5), np.uint8)
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)
        num, _labels, stats, _centroids = cv2.connectedComponentsWithStats(mask, connectivity=8)
        best: Optional[Tuple[int, int, int, int, int]] = None
        for idx in range(1, num):
            x, y, bw, bh, area = (int(v) for v in stats[idx][:5])
            if area < max(64, int(0.01 * w * h)):
                continue
            aspect = bw / max(1.0, float(bh))
            if not (0.5 <= aspect <= 1.9):
                continue
            if bw >= int(0.92 * w) and bh >= int(0.92 * h):
                continue
            if best is None or area > best[4]:
                best = (x, y, bw, bh, area)
        if best is None:
            return None
        x, y, bw, bh, _area = best
        return FaceObservation(float(x), float(y), float(bw), float(bh), 0.0)


def estimate_eye_mouth(gray: np.ndarray, obs: FaceObservation) -> Tuple[float, float]:
    """Heuristic eye-open / mouth-open estimates from a face bounding box.

    The video path intentionally has no synthetic animation; these two values
    are derived from dark-pixel ratios in the upper and lower face regions.
    """
    h, w = gray.shape[:2]
    x0 = max(0, int(obs.x))
    y0 = max(0, int(obs.y))
    x1 = min(w, int(obs.x + obs.w))
    y1 = min(h, int(obs.y + obs.h))
    fw = x1 - x0
    fh = y1 - y0
    if fw < 8 or fh < 8:
        return 1.0, 0.0
    upper = gray[y0 + int(fh * 0.18) : y0 + int(fh * 0.48), x0 + int(fw * 0.12) : x0 + int(fw * 0.88)]
    lower = gray[y0 + int(fh * 0.58) : y0 + int(fh * 0.92), x0 + int(fw * 0.24) : x0 + int(fw * 0.76)]
    eye_open = 1.0
    if upper.size:
        dark = float(np.mean(upper < 78))
        eye_open = _clamp(1.0 - max(0.0, dark - 0.015) * 8.5, 0.05, 1.0)
    mouth_open = 0.0
    if lower.size:
        dark = float(np.mean(lower < 78))
        mouth_open = _clamp(max(0.0, dark - 0.01) * 7.5, 0.0, 1.0)
    return eye_open, mouth_open


def face_to_params(obs: FaceObservation, frame_w: int, frame_h: int, eye_open: float, mouth_open: float) -> Dict[str, float]:
    cx = (obs.x + obs.w * 0.5) / max(1.0, float(frame_w))
    cy = (obs.y + obs.h * 0.5) / max(1.0, float(frame_h))
    nx = _clamp((cx - 0.5) * 2.0, -1.0, 1.0)
    ny = _clamp((cy - 0.5) * 2.0, -1.0, 1.0)
    angle_x = _clamp(nx * 30.0, -30.0, 30.0)
    angle_y = _clamp(-ny * 30.0, -30.0, 30.0)
    body_x = _clamp(angle_x / 3.0, -10.0, 10.0)
    return {
        "ParamAngleX": round(angle_x, 3),
        "ParamAngleY": round(angle_y, 3),
        "ParamAngleZ": round(_clamp(obs.roll_deg, -30.0, 30.0), 3),
        "ParamBodyAngleX": round(body_x, 3),
        "ParamBodyAngleZ": 0.0,
        "ParamEyeLOpen": round(_clamp(eye_open, 0.0, 1.0), 3),
        "ParamEyeROpen": round(_clamp(eye_open, 0.0, 1.0), 3),
        "ParamEyeBallX": round(_clamp(nx, -1.0, 1.0), 3),
        "ParamEyeBallY": round(_clamp(-ny, -1.0, 1.0), 3),
        "ParamMouthOpenY": round(_clamp(mouth_open, 0.0, 1.0), 3),
    }


class VideoLandmarks:
    """Stream the installed face and optional body tasks on the CPU."""

    def __init__(self, stack, fallback=False):
        self.face = self.pose = self.box = None
        self.reference = {}
        self.quality = FaceDetector()
        self.confidence = None
        if __package__:
            from . import studio_video_retarget as motion
        else:
            # Windows embedded Python uses an isolated ._pth search path.
            sys.path.insert(0, str(Path(__file__).resolve().parent))
            import studio_video_retarget as motion
        self.motion = motion
        model = motion._asset(None, "face_landmarker.task", "face.task")
        if not model and not fallback:
            raise FileNotFoundError("缺少 face_landmarker.task，无法检测面部关键点")
        if fallback:
            self.box = FaceDetector()
            self.backend = self.box.backend
            return
        import mediapipe as mp
        self.mp = mp
        vision = mp.tasks.vision
        def options(path):
            return dict(base_options=mp.tasks.BaseOptions(model_asset_buffer=path.read_bytes(),
                        delegate=mp.tasks.BaseOptions.Delegate.CPU), running_mode=vision.RunningMode.VIDEO)
        pose = motion._asset(None, "pose_landmarker.task", "pose.task")
        if pose:
            self.pose = stack.enter_context(vision.PoseLandmarker.create_from_options(
                vision.PoseLandmarkerOptions(**options(pose), num_poses=1)))
        self.face = stack.enter_context(vision.FaceLandmarker.create_from_options(
            vision.FaceLandmarkerOptions(**options(model), num_faces=1, min_face_detection_confidence=.45,
                                         output_face_blendshapes=True, output_facial_transformation_matrixes=True)))
        self.backend = "mediapipe_tasks_cpu"

    def sample(self, frame, ms):
        h, w = frame.shape[:2]
        if self.box:
            self.confidence = None
            obs = self.box.detect(frame)
            if not obs:
                return None
            eye, jaw = estimate_eye_mouth(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), obs)
            return face_to_params(obs, w, h, eye, jaw), {
                "eyeBlinkLeft": 1-eye, "eyeBlinkRight": 1-eye, "jawOpen": jaw}
        mp = self.mp
        motion = self.motion
        def image(rgb):
            return mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb))
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        poses = self.pose.detect_for_video(image(rgb), ms).pose_landmarks if self.pose else None
        points = poses[0] if poses else None
        roi = motion._face_roi(rgb, points)
        face = self.face.detect_for_video(image(roi), ms)
        if not face.face_blendshapes:
            return None
        nose = face.face_landmarks[0][1]
        self.confidence = self.quality.confidence_at(roi, (nose.x, nose.y))
        body = motion._body(points, w / h, self.reference) if points else {}
        params = motion._face(face, body)
        params.update({k: v for k, v in body.items() if k.startswith("ParamBodyAngle")})
        scores = {s.category_name: round(s.score, 5) for s in face.face_blendshapes[0]
                  if math.isfinite(s.score)}
        bounded = {k: _clamp(v, *motion._bounds(k)) for k, v in params.items() if math.isfinite(v)}
        return (bounded, scores) if bounded and scores else None


class ParamSmoother:
    def __init__(self, smoothing: float) -> None:
        self.alpha = _clamp(0.15 + smoothing * 0.55, 0.1, 0.9)
        self.prev: Dict[str, float] = {}

    def apply(self, params: Dict[str, float]) -> Dict[str, float]:
        out: Dict[str, float] = {}
        for key, value in params.items():
            old = self.prev.get(key)
            smoothed = value if old is None else old + self.alpha * (value - old)
            self.prev[key] = smoothed
            out[key] = round(smoothed, 3)
        return out


def _open_capture(path: Path) -> Tuple[cv2.VideoCapture, float, int, int]:
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise ValueError(f"无法打开视频文件：{path}")
    fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
    if not math.isfinite(fps) or fps < 2.0 or fps > 120.0:
        fps = 30.0
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
    return cap, fps, width, height


def run_video(args: argparse.Namespace) -> int:
    video_path = Path(args.video)
    if not video_path.is_file():
        _emit({"type": "error", "message": f"视频文件不存在：{video_path}"})
        return 1
    if video_path.suffix.lower() not in ALLOWED_EXTENSIONS:
        _emit({"type": "error", "message": "视频文件仅支持 mp4 / mov / webm / mkv / avi"})
        return 1

    try:
        cap, source_fps, source_w, source_h = _open_capture(video_path)
    except Exception as exc:
        _emit({"type": "error", "message": str(exc)})
        return 1

    requested_fps = max(1, min(60, int(args.fps)))
    emit_fps = min(source_fps, float(requested_fps))
    emit_fps = max(1.0, emit_fps)

    stack = ExitStack()
    try:
        detector = VideoLandmarks(stack, args.box_estimator)
    except Exception as exc:
        stack.close()
        cap.release()
        _emit({"type": "error", "message": f"本地面捕模型加载失败：{exc}"})
        return 1
    smoother = ParamSmoother(float(args.smoothing))
    started = False
    frames_emitted = 0
    inspected = 0
    start_monotonic = time.monotonic()
    decoded = cycle_frames = 0
    next_sample = 0.

    try:
        while True:
            ok, frame = cap.read()
            if not ok or frame is None:
                if args.loop and cycle_frames:
                    cycle_frames = 0
                    cap.release()
                    try:
                        cap, _fps, _w, _h = _open_capture(video_path)
                        continue
                    except Exception as exc:
                        _emit({"type": "error", "message": f"视频循环重开失败：{exc}"})
                        return 1
                break

            # Decimate by source time. A 60 fps clip requested at 15 fps
            # must not play four times slower, even across a loop boundary.
            pts = decoded / source_fps
            decoded += 1
            if pts + 1e-8 < next_sample:
                continue
            next_sample += 1.0 / emit_fps
            wait = start_monotonic + pts - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            frame_h, frame_w = frame.shape[:2]
            if not started:
                started = True
                _emit({
                    "type": "started",
                    "source": "video",
                    "camera_id": 0,
                    "width": frame_w or source_w,
                    "height": frame_h or source_h,
                    "backend": detector.backend,
                })

            # Downscale large frames for local CPU inference.
            if frame_w > 640:
                scale = 640.0 / frame_w
                small = cv2.resize(frame, (640, max(1, int(frame_h * scale))), interpolation=cv2.INTER_AREA)
            else:
                small = frame
            inspected += 1
            sample = detector.sample(small, int(round(pts * 1000)))
            if sample:
                values, blendshapes = sample
                params = smoother.apply(values)
                _emit({
                    "type": "frame",
                    "source": "video",
                    "live2d_params": params,
                    "blendshapes": blendshapes,
                    "detection_confidence": detector.confidence,
                    "fps": round(emit_fps, 1),
                    "timestamp_ms": int(round(pts * 1000)),
                })
                frames_emitted += 1
                cycle_frames += 1



        if not started:
            _emit({"type": "error", "message": "视频有效帧数为 0"})
            return 1
        if frames_emitted == 0:
            _emit({
                "type": "error",
                "message": f"视频中未检测到人脸（已检查 {inspected} 帧，未生成任何模拟帧）",
            })
            return 1
        _emit({"type": "stopped", "source": "video", "frames": frames_emitted})
        return 0
    except Exception as exc:
        _emit({"type": "error", "message": f"视频面捕处理失败：{exc}"})
        return 1
    finally:
        cap.release()
        stack.close()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Local video-file face capture worker")
    parser.add_argument("--video", required=True, type=Path, help="Local video path")
    parser.add_argument("--width", type=int, default=640, help="Requested capture width hint")
    parser.add_argument("--height", type=int, default=480, help="Requested capture height hint")
    parser.add_argument("--fps", type=int, default=30, help="Target frame rate (1-60)")
    parser.add_argument("--smoothing", type=float, default=0.5, help="EMA smoothing 0..1")
    parser.add_argument("--loop", action="store_true", help="Loop video until stopped")
    parser.add_argument("--box-estimator", action="store_true", help="Use the legacy face-box estimator")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    return run_video(args)


if __name__ == "__main__":
    raise SystemExit(main())
