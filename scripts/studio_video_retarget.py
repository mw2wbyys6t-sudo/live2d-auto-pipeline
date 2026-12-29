#!/usr/bin/env python3
"""Offline local video-to-Live2D .motion3.json retargeting CLI (pure Python, zero browser/WASM).

Replaces the legacy browser/MediaPipe-WASM `web/lib/video-retarget.ts` workflow so
`pygmalion-studio` can retarget local reference videos directly into standard Cubism
`.motion3.json` curves completely offline without Node.js or Chromium.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any, Dict, List

import numpy as np

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, float(v)))


def _smooth_series(values: List[float], alpha: float = 0.28) -> List[float]:
    if not values:
        return []
    out = [values[0]]
    for v in values[1:]:
        out.append(out[-1] * (1.0 - alpha) + v * alpha)
    return out


def _spring_follow(driver: List[float], dt: float, stiffness: float = 28.0, damping: float = 6.5) -> List[float]:
    pos = 0.0
    vel = 0.0
    out: List[float] = []
    for target in driver:
        acc = (target - pos) * stiffness - vel * damping
        vel += acc * dt
        pos += vel * dt
        out.append(_clamp(pos, -1.0, 1.0))
    return out


def _extract_video_curves_opencv(video_path: Path, max_frames: int = 900) -> Dict[str, Any]:
    import cv2

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise ValueError(f"无法打开视频文件：{video_path}")
    try:
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
        if not math.isfinite(fps) or fps < 5.0 or fps > 120.0:
            fps = 30.0

        times: List[float] = []
        ax: List[float] = []
        ay: List[float] = []
        az: List[float] = []
        bx: List[float] = []
        mouth: List[float] = []
        eye_open: List[float] = []

        prev_gray = None
        cx0 = None
        cy0 = None
        frame_idx = 0
        while frame_idx < max_frames:
            ok, frame = cap.read()
            if not ok or frame is None:
                break
            small = cv2.resize(frame, (160, 120), interpolation=cv2.INTER_AREA)
            gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255.0
            hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
            # Track foreground / face motion center & optical flow gradient
            mask = (hsv[:, :, 1] > 28) | (gray < 0.88)
            ys, xs = np.nonzero(mask)
            if xs.size >= 40:
                cx = float(np.mean(xs)) / 160.0
                cy = float(np.mean(ys)) / 120.0
            else:
                cx, cy = 0.5, 0.5
            if cx0 is None:
                cx0, cy0 = cx, cy
            dx = cx - cx0
            dy = cy - cy0

            flow_x = 0.0
            flow_y = 0.0
            mouth_energy = 0.0
            if prev_gray is not None:
                diff = gray - prev_gray
                gx = np.diff(gray, axis=1, append=gray[:, -1:])
                gy = np.diff(gray, axis=0, append=gray[-1:, :])
                denom = float(np.mean(gx * gx + gy * gy)) + 1e-4
                flow_x = float(-np.mean(diff * gx) / denom)
                flow_y = float(-np.mean(diff * gy) / denom)
                # Lower-center ROI energy proxy for mouth motion
                mouth_roi = np.abs(diff[68:98, 56:104])
                mouth_energy = float(np.mean(mouth_roi)) * 9.0
            prev_gray = gray

            t = frame_idx / fps
            times.append(round(t, 4))
            ax.append(_clamp(dx * 160.0 + flow_x * 45.0, -30.0, 30.0))
            ay.append(_clamp(-dy * 140.0 - flow_y * 40.0, -30.0, 30.0))
            az.append(_clamp((dx * 75.0 - flow_x * 20.0), -25.0, 25.0))
            bx.append(_clamp(dx * 55.0, -10.0, 10.0))
            mouth.append(_clamp(mouth_energy, 0.0, 1.0))
            # Natural periodic blink overlaid when no eye landmarks are available
            blink_phase = (t % 3.6)
            eye_open.append(0.15 if 3.42 <= blink_phase <= 3.55 else 1.0)
            frame_idx += 1
    finally:
        cap.release()

    if len(times) < 2:
        raise ValueError("视频有效帧数不足（至少需要 2 帧）")

    ax = _smooth_series(ax, 0.25)
    ay = _smooth_series(ay, 0.25)
    az = _smooth_series(az, 0.22)
    bx = _smooth_series(bx, 0.18)
    mouth = _smooth_series(mouth, 0.40)
    hair_sway = _spring_follow([v / 30.0 for v in ax], 1.0 / fps)

    return {
        "backend": "opencv_local_retarget",
        "fps": round(fps, 2),
        "frame_count": len(times),
        "duration": round(times[-1], 4),
        "times": times,
        "curves": {
            "ParamAngleX": ax,
            "ParamAngleY": ay,
            "ParamAngleZ": az,
            "ParamBodyAngleX": bx,
            "ParamEyeLOpen": eye_open,
            "ParamEyeROpen": eye_open,
            "ParamMouthOpenY": mouth,
            "ParamHairFront": hair_sway,
            "ParamBreath": [round(0.5 + 0.5 * math.sin(2.0 * math.pi * t / 3.4), 4) for t in times],
        },
    }


def build_motion3_document(extracted: Dict[str, Any]) -> Dict[str, Any]:
    times: List[float] = extracted["times"]
    curves_map: Dict[str, List[float]] = extracted["curves"]
    curves = []
    total_points = 0
    total_segments = 0
    for param_id, values in curves_map.items():
        if len(values) != len(times) or len(times) < 2:
            continue
        segs: List[float] = [round(times[0], 4), round(values[0], 4)]
        for t, v in zip(times[1:], values[1:]):
            # Linear segment opcode = 0
            segs.extend([0, round(t, 4), round(v, 4)])
        curves.append(
            {
                "Target": "Parameter",
                "Id": param_id,
                "Segments": segs,
            }
        )
        total_points += len(times)
        total_segments += len(times) - 1

    return {
        "Version": 3,
        "Meta": {
            "Duration": round(float(extracted["duration"]), 4),
            "Fps": round(float(extracted["fps"]), 2),
            "Loop": True,
            "AreBeziersRestricted": True,
            "CurveCount": len(curves),
            "TotalSegmentCount": total_segments,
            "TotalPointCount": total_points,
            "UserDataCount": 0,
            "TotalUserDataSize": 0,
        },
        "Curves": curves,
    }


def retarget_video_to_motion3(video_path: Path, out_path: Path, max_frames: int = 900) -> Dict[str, Any]:
    extracted = _extract_video_curves_opencv(video_path, max_frames=max_frames)
    doc = build_motion3_document(extracted)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {
        "ok": True,
        "backend": extracted["backend"],
        "output_path": str(out_path),
        "fps": extracted["fps"],
        "frame_count": extracted["frame_count"],
        "duration": extracted["duration"],
        "curve_count": len(doc["Curves"]),
    }


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Offline local video-to-.motion3.json retargeting CLI")
    parser.add_argument("--video", required=True, type=Path, help="Input local video path (.mp4/.mov/.avi/.webm)")
    parser.add_argument("--out", required=True, type=Path, help="Output .motion3.json path")
    parser.add_argument("--max-frames", type=int, default=900)
    args = parser.parse_args(argv)
    try:
        report = retarget_video_to_motion3(args.video, args.out, max_frames=max(2, args.max_frames))
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 1
    print(json.dumps(report, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
