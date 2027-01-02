#!/usr/bin/env python3
"""Local CPU video tracking and retargeting for Studio's editable motion3 timeline."""
from __future__ import annotations

import argparse
from contextlib import ExitStack
import json
import math
import os
from pathlib import Path
import tempfile
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
LIMITS = {"Angle": 30, "BodyAngle": 10, "ArmA": 160, "ArmB": 135, "LegA": 90, "LegB": 120}


def _asset(path: Path | None, *names: str) -> Path | None:
    if path is not None:
        if not path.is_file():
            raise FileNotFoundError(f"未找到指定的跟踪模型 {path}")
        return path
    roots = [ROOT / "models", ROOT.parent / "models"]
    if os.getenv("LIVE2D_MODELS_DIR"):
        roots.insert(0, Path(os.environ["LIVE2D_MODELS_DIR"]))
    return next((r / n for r in roots for n in names if (r / n).is_file()), None)


def _wrap(angle: float) -> float:
    return (angle + 180) % 360 - 180


def _degrees(y: float, x: float) -> float:
    return math.degrees(math.atan2(y, x))


def _body(points, aspect: float, reference: dict[str, float]) -> dict[str, float]:
    """Use image-plane bone directions. L/R denote the performer's anatomical sides."""
    def visible(*ids):
        return all(points[i].visibility >= .5 and points[i].presence >= .5 for i in ids)

    def pt(i):
        p = points[i]
        return complex(p.x * aspect, p.y)

    def depth(a, b):
        return _degrees((points[b].z - points[a].z) * aspect, max(.025, abs(pt(a).real - pt(b).real)))

    def tilt(a, b):
        delta = pt(a) - pt(b)
        return _degrees(delta.imag * (1 if delta.real > 0 else -1), max(.01, abs(delta.real)))

    if not visible(11, 12):
        return {}
    shoulders = (pt(11) + pt(12)) / 2
    body_x = depth(11, 12) * .24
    body_z = tilt(11, 12)
    out = {}
    if visible(23, 24):
        hips = (pt(23) + pt(24)) / 2
        torso = hips - shoulders
        if abs(torso) > .035:
            # One translation unit is one torso length, independent of video resolution.
            origin_x = reference.setdefault("x", hips.real)
            origin_y = reference.setdefault("y", hips.imag)
            scale = reference.setdefault("scale", abs(torso))
            out["ParamMoveX"] = (hips.real - origin_x) / scale
            out["ParamMoveY"] = (hips.imag - origin_y) / scale
            out["ParamBodyAngleY"] = (abs(torso) / scale - 1) * 28
            body_x = depth(11, 12) * .22 + depth(23, 24) * .09
            body_z = .32 * body_z + .68 * _degrees(torso.real, torso.imag)
    out["ParamBodyAngleX"] = body_x
    out["ParamBodyAngleZ"] = body_z
    if visible(0, 2, 5, 7, 8):
        ears = max(.025, abs(pt(7) - pt(8)))
        out.update(
            ParamAngleX=.55 * depth(2, 5) - .5 * body_x,
            ParamAngleY=62 * ((pt(7) + pt(8)) / 2 - pt(0)).imag / ears + 5,
            ParamAngleZ=tilt(2, 5) - max(-10, min(10, body_z)),
        )

    for side, index, sign in (("L", 0, 1), ("R", 1, -1)):
        for limb, base in (("Arm", 11), ("Leg", 23)):
            a = base + index
            b, c = a + 2, a + 4
            if not visible(a, b) or abs(pt(b) - pt(a)) < .012:
                continue
            upper = pt(b) - pt(a)
            angle = _degrees(-upper.real, upper.imag)
            # Studio mirrors right-hand controls to preserve existing authored animations.
            out[f"Param{limb}{side}A"] = sign * angle
            if visible(c) and abs(pt(c) - pt(b)) >= .012:
                lower = pt(c) - pt(b)
                out[f"Param{limb}{side}B"] = sign * _wrap(_degrees(-lower.real, lower.imag) - angle)
    return out


def _face_roi(frame, pose):
    """Crop small faces using pose landmarks, keeping the full image for face-only videos."""
    import cv2
    if not pose or min(pose[i].visibility for i in (0, 7, 8)) < .45:
        return frame
    h, w = frame.shape[:2]
    nose, le, re, left, right = (complex(pose[i].x * w, pose[i].y * h) for i in (0, 7, 8, 2, 5))
    center = .4 * nose + .3 * (le + re)
    side = max(14, abs(le - re), 2.25 * abs(left - right), 1.8 * abs(le - nose), 1.8 * abs(re - nose))
    r = round(side * 1.6)
    x, y = round(center.real), round(center.imag)
    if r >= min(w, h) / 2 or not (0 <= x < w and 0 <= y < h):
        return frame
    # Keep a square crop at the edges so facial rotation is not distorted.
    x = min(max(x, r), w - r)
    y = min(max(y, r), h - r)
    return cv2.resize(frame[y-r:y+r, x-r:x+r], (384, 384), interpolation=cv2.INTER_LINEAR)


def _face(result, body: dict[str, float]) -> dict[str, float]:
    if not result.face_blendshapes:
        return {}
    scores = {b.category_name: b.score for b in result.face_blendshapes[0]}

    def mean(key):
        return .5 * (scores.get(key + "Left", 0) + scores.get(key + "Right", 0))

    out = {
        "ParamMouthOpenY": scores.get("jawOpen", 0) * 1.35,
        "ParamMouthForm": mean("mouthSmile") - mean("mouthFrown"),
        "ParamEyeBallX": .5 * (scores.get("eyeLookOutLeft", 0) - scores.get("eyeLookInLeft", 0)
                               + scores.get("eyeLookInRight", 0) - scores.get("eyeLookOutRight", 0)),
        "ParamEyeBallY": mean("eyeLookUp") - mean("eyeLookDown"),
        "ParamCheekPuff": scores.get("cheekPuff", 0),
    }
    for k, side in (("L", "Left"), ("R", "Right")):
        out[f"ParamEye{k}Open"] = 1 - scores.get("eyeBlink" + side, 0) * 1.12
        out[f"ParamEye{k}Smile"] = scores.get("eyeSquint" + side, 0)
        out[f"ParamBrow{k}Y"] = (.5 * (scores.get("browInnerUp", 0) + scores.get("browOuterUp" + side, 0))
                                  - scores.get("browDown" + side, 0))
    if result.facial_transformation_matrixes:
        rot = np.asarray(result.facial_transformation_matrixes[0])
        out["ParamAngleX"] = _degrees(rot[0, 2], rot[2, 2]) - .5 * body.get("ParamBodyAngleX", 0)
        out["ParamAngleY"] = _degrees(rot[1, 2], math.hypot(rot[0, 2], rot[2, 2]))
        out["ParamAngleZ"] = -_degrees(rot[1, 0], rot[0, 0]) - body.get("ParamBodyAngleZ", 0)
    return out


def _calibrate_distant_eyes(samples, spans):
    """Estimate a common open-eye level only for sustained small faces.

    Use source-pixel eye spacing, before the ROI is enlarged. Never infer
    blinks from body motion, or lift a definite closure on either side.
    """
    names = ("ParamEyeLOpen", "ParamEyeROpen")
    pairs = [(row, width) for row, width in zip(samples, spans)
             if 2 <= width < 26 and all(k in row and math.isfinite(row[k]) for k in names)]
    if len(pairs) < max(12, len(samples) * .6):
        return None
    levels = np.array([[row[k] for k in names] for row, _ in pairs])
    # Require bilateral evidence for opening, with a joint gain to preserve winks.
    open_levels = np.percentile(levels, 85, axis=0)
    if (min(open_levels) < .45 or max(open_levels) >= .90
            or np.ptp(np.percentile(levels, [15, 85])) < .12
            or abs(open_levels[0] - open_levels[1]) > .18 or np.median(levels) < .30):
        return None
    gain = min(1.8, .96 / float(np.mean(open_levels)))
    for row, width in pairs:
        weight = min(1., (26 - width) / 12)
        for key in names:
            value = row[key]
            if .12 < value < 1.:
                ramp = min(1., (value - .12) / .20)
                row[key] += (min(1., value * gain) - value) * weight * ramp
    return dict(samples=len(pairs), median_eye_distance_px=round(float(np.median(
        [width for _, width in pairs])), 2), maximum_gain=round(gain, 4))


def _bounds(name: str) -> tuple[float, float]:
    key = name.removeprefix("Param")
    if key.startswith(("Angle", "BodyAngle")):
        value = LIMITS[key[:-1]]
    elif key.startswith(("Arm", "Leg")):
        value = LIMITS[key[:3] + key[-1]]
    else:
        return (0, 1) if key.endswith(("Open", "Smile", "OpenY", "Puff")) else (-1, 1)
    return -value, value


def _stabilize(times, samples, name):
    """Bridge short gaps, fade prolonged occlusion to rest, filter offline with no causal lag."""
    t = np.asarray(times)
    values = np.asarray([s.get(name, np.nan) for s in samples], dtype=float)
    valid = np.isfinite(values)
    if valid.sum() < 2:
        return None
    lo, hi = _bounds(name)
    rest = 1.0 if name.endswith("Open") else 0.0
    seen = values[valid]
    if name.startswith(("ParamArm", "ParamLeg")):
        # Never interpolate a 358° excursion when a raised hand crosses vertical.
        # Keep ±180° near the same stop until the limb exits the overhead zone.
        for i in range(1, len(seen)):
            if abs(seen[i] - seen[i-1]) > 270 and abs(seen[i]) > 145:
                seen[i] = math.copysign(abs(seen[i]), seen[i-1])
    observed = t[valid]
    signal = np.interp(t, observed, np.clip(seen, lo, hi))
    if not valid.all():
        following = np.searchsorted(observed, t)
        distance = np.minimum(abs(t - observed[np.maximum(0, following - 1)]),
                              abs(t - observed[np.minimum(len(observed) - 1, following)]))
        fade = np.clip((distance - .15) / .25, 0, 1)
        signal += (rest - signal) * fade
    # Symmetric three-frame filter, with weaker smoothing for blinks and visemes.
    if len(t) >= 3:
        left, center, right = signal[:-2], signal[1:-1], signal[2:]
        dt = (t[1:-1] - t[:-2]) / (t[2:] - t[:-2])
        target = left + (right - left) * dt
        micro = name.endswith(("Open", "OpenY"))
        strength = np.clip(.08 / (t[2:] - t[:-2]), .16, .55) * (.32 if micro else 1)
        if hi > 1:
            isolated = (abs(left - right) < hi * .22) & (abs(center - target) > hi * .65)
            strength = np.where(isolated, .9, strength)
        signal[1:-1] = center + (target - center) * strength
    return signal.tolist()


def _extract(video: Path, max_frames: int, pose_model: Path | None, face_model: Path | None) -> dict[str, Any]:
    import cv2
    import mediapipe as mp

    if not video.is_file():
        raise FileNotFoundError(f"找不到本地视频 {video}")
    pose_model = _asset(pose_model, "pose_landmarker.task", "pose.task")
    face_model = _asset(face_model, "face_landmarker.task", "face.task")
    if not pose_model and not face_model:
        raise FileNotFoundError("缺少本地 MediaPipe 跟踪模型，请安装 pose_landmarker.task 和 face_landmarker.task")
    if max_frames < 2:
        raise ValueError("至少需要采样两帧")
    vision = mp.tasks.vision
    def options(path):
        return dict(base_options=mp.tasks.BaseOptions(model_asset_buffer=path.read_bytes(),
                                                     delegate=mp.tasks.BaseOptions.Delegate.CPU),
                    running_mode=vision.RunningMode.VIDEO)
    def image(frame):
        return mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(frame))

    samples, times, eye_spans = [], [], []
    pose_frames = face_frames = 0
    reference = {}
    with ExitStack() as stack:
        cap = cv2.VideoCapture(str(video))
        stack.callback(cap.release)
        if not cap.isOpened():
            raise ValueError(f"无法解码视频 {video}")
        fps = float(cap.get(cv2.CAP_PROP_FPS))
        if not (0 < fps <= 1000):
            raise ValueError("无法读取有效视频帧率，请先转换为固定帧率视频")
        count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        # The budget caps inference, never truncate at the first N source frames.
        selected = set(np.linspace(0, count - 1, max_frames).round().astype(int)) if count > max_frames else None
        pose = stack.enter_context(vision.PoseLandmarker.create_from_options(
            vision.PoseLandmarkerOptions(**options(pose_model), num_poses=1))) if pose_model else None
        face = stack.enter_context(vision.FaceLandmarker.create_from_options(
            vision.FaceLandmarkerOptions(**options(face_model), num_faces=1, min_face_detection_confidence=.45,
                                         output_face_blendshapes=True, output_facial_transformation_matrixes=True)
        )) if face_model else None
        decoded = 0
        last_ms = -1
        while cap.grab():
            index = decoded
            decoded += 1
            if selected is not None and index not in selected:
                continue
            if len(samples) >= max_frames:
                raise ValueError("视频实际帧数与容器信息不符，请转码后重试")
            ok, frame = cap.retrieve()
            if not ok or frame is None:
                raise ValueError(f"视频第 {index + 1} 帧解码失败")
            t = index / fps
            ms = max(last_ms + 1, round(t * 1000))
            last_ms = ms
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            results = pose.detect_for_video(image(rgb), ms).pose_landmarks if pose else []
            points = results[0] if results else None
            row = _body(points, rgb.shape[1] / rgb.shape[0], reference) if points else {}
            pose_frames += bool(row)
            span = 0.
            if points and min(min(points[i].presence, points[i].visibility) for i in (2, 5)) >= .5:
                span = math.hypot((points[2].x - points[5].x) * rgb.shape[1],
                                  (points[2].y - points[5].y) * rgb.shape[0])
            eye_spans.append(span)
            if face:
                expressions = _face(face.detect_for_video(image(_face_roi(rgb, points)), ms), row)
                row.update(expressions)
                face_frames += bool(expressions)
            times.append(t)
            samples.append(row)
    if count > 0 and decoded < count - 1:
        raise ValueError(f"视频解码提前结束，仅读取 {decoded}/{count} 帧")
    if len(samples) < 2:
        raise ValueError("有效视频不足两帧")
    eye_calibration = _calibrate_distant_eyes(samples, eye_spans)
    curves = {}
    for name in sorted(set().union(*samples)):
        signal = _stabilize(times, samples, name)
        if signal is not None:
            curves[name] = signal
    if not curves:
        raise ValueError("未能连续检出人物，请提供单人、无遮挡、光线充足的正面视频")
    warnings = []
    if eye_calibration:
        warnings.append("远景双眼开度已按原始像素间距校正，细微表情需复核")
    if pose_frames < 2:
        warnings.append("未检出可用人体姿态" if pose else "缺少姿态模型，仅提取面部")
    elif not all(f"ParamLeg{s}B" in curves for s in "LR"):
        warnings.append("下肢关键点不足，无法完整跟踪双腿")
    if face_frames < 2:
        warnings.append("微表情不可用" if face else "缺少面部模型，仅提取姿态")
    if selected:
        warnings.append(f"全片均匀采样 {len(samples)}/{decoded} 帧")
    return dict(backend="mediapipe_tasks_cpu", fps=fps, frame_count=len(times), source_frames=decoded,
                pose_frames=pose_frames, face_frames=face_frames, duration=decoded / fps,
                warnings=warnings, eye_calibration=eye_calibration, times=times, curves=curves, observations={
                    name: sum(name in s for s in samples) for name in curves
                })

def _keys(times, values, tolerance: float) -> list[int]:
    """Time-aware piecewise-linear reduction with bounded per-channel error."""
    keep = {0, len(times) - 1}
    work = [(0, len(times) - 1)]
    t = np.asarray(times)
    v = np.asarray(values)
    while work:
        left, right = work.pop()
        if right - left <= 1:
            continue
        interior = slice(left + 1, right)
        progress = (t[interior] - t[left]) / (t[right] - t[left])
        error = abs(v[interior] - (v[left] + (v[right] - v[left]) * progress))
        idx = int(np.argmax(error))
        if error[idx] > tolerance:
            pivot = left + 1 + idx
            keep.add(pivot)
            work.extend([(left, pivot), (pivot, right)])
    return sorted(keep)


def build_motion3_document(extracted: dict[str, Any]) -> dict[str, Any]:
    times = list(extracted["times"])
    duration = extracted["duration"]
    if len(times) < 2 or any(a >= b for a, b in zip(times, times[1:])) or times[-1] > duration:
        raise ValueError("视频时间戳或时长无效")
    curves = []
    total_points = 0
    for name, signal in extracted["curves"].items():
        if len(signal) != len(times):
            raise ValueError(f"{name} 帧数与视频不符")
        # Hold the last observation for its frame duration.
        t = times + ([duration] if duration > times[-1] else [])
        v = list(signal) + ([signal[-1]] if duration > times[-1] else [])
        kept = _keys(t, v, _bounds(name)[1] * .006)
        segments = [round(t[0], 6), round(v[0], 5)]
        for k in kept[1:]:
            segments.extend([0, round(t[k], 6), round(v[k], 5)])
        curves.append({"Target": "Parameter", "Id": name, "Segments": segments})
        total_points += len(kept)
    return {
        "Version": 3,
        "Meta": {
            "Duration": round(duration, 6), "Fps": round(extracted["fps"], 6),
            "Loop": False, "AreBeziersRestricted": True,
            "CurveCount": len(curves), "TotalSegmentCount": total_points - len(curves),
            "TotalPointCount": total_points, "UserDataCount": 0, "TotalUserDataSize": 0,
        },
        "Curves": curves,
    }


def retarget_video_to_motion3(video_path: Path, out_path: Path, max_frames: int = 3600, *,
                              pose_model: Path | None = None, face_model: Path | None = None) -> dict[str, Any]:
    if out_path.resolve() == video_path.resolve():
        raise ValueError("输出路径不得覆盖原视频")
    data = _extract(video_path, max_frames, pose_model, face_model)
    doc = build_motion3_document(data)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(doc, ensure_ascii=False, allow_nan=False)
    with tempfile.NamedTemporaryFile(dir=out_path.parent, delete=False) as f:
        tmp = Path(f.name)
    try:
        tmp.write_text(payload + "\n", encoding="utf-8")
        os.replace(tmp, out_path)
    finally:
        tmp.unlink(missing_ok=True)
    report = {k: v for k, v in data.items() if k not in {"times", "curves"}}
    return dict(report, ok=True, output_path=str(out_path), curve_count=len(doc["Curves"]),
                keyframes=doc["Meta"]["TotalPointCount"])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--video", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--pose-model", type=Path)
    parser.add_argument("--face-model", type=Path)
    parser.add_argument("--max-frames", type=int, default=3600, help="Maximum samples across the entire video")
    args = parser.parse_args(argv)
    try:
        report = retarget_video_to_motion3(args.video, args.out, args.max_frames,
                                           pose_model=args.pose_model, face_model=args.face_model)
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}))
        return 1
    print(json.dumps(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
