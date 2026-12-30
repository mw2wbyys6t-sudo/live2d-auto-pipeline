"""Tests for the local video-file face capture worker."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "face_video_tracker.py"


def _write_video(path: Path, face: bool, frames: int = 12, width: int = 320, height: int = 240) -> None:
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 30.0, (width, height))
    assert writer.isOpened(), "unable to create test video"
    for index in range(frames):
        frame = np.full((height, width, 3), (90, 60, 40), dtype=np.uint8)
        if face:
            cx = int(width * 0.38 + index * (width * 0.24 / max(1, frames - 1)))
            cy = height // 2
            cv2.circle(frame, (cx, cy), 48, (180, 200, 235), -1)
            cv2.circle(frame, (cx - 16, cy - 10), 5, (30, 30, 30), -1)
            cv2.circle(frame, (cx + 16, cy - 10), 5, (30, 30, 30), -1)
            cv2.ellipse(frame, (cx, cy + 18), (14, 7), 0, 0, 360, (40, 30, 60), -1)
        writer.write(frame)
    writer.release()


def _run(video: Path) -> tuple[int, list[dict]]:
    proc = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--video", str(video),
            "--width", "320",
            "--height", "240",
            "--fps", "30",
            "--box-estimator",
        ],
        capture_output=True,
        text=True,
        timeout=20,
    )
    lines = [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]
    return proc.returncode, lines


def test_video_worker_emits_real_detected_frames(tmp_path: Path) -> None:
    video = tmp_path / "face.avi"
    _write_video(video, face=True)
    code, events = _run(video)
    assert code == 0, events
    kinds = [event["type"] for event in events]
    assert kinds[0] == "started"
    assert events[0]["source"] == "video"
    assert kinds[-1] == "stopped"
    frames = [event for event in events if event["type"] == "frame"]
    assert len(frames) >= 2, events
    for frame in frames:
        assert frame["source"] == "video"
        assert "ParamAngleX" in frame["live2d_params"]
        assert "ParamMouthOpenY" in frame["live2d_params"]
    xs = [frame["live2d_params"]["ParamAngleX"] for frame in frames]
    assert max(xs) - min(xs) > 0.1, xs


def test_video_worker_never_emits_synthetic_frames_without_face(tmp_path: Path) -> None:
    video = tmp_path / "blank.avi"
    _write_video(video, face=False, frames=4)
    code, events = _run(video)
    assert code == 1
    assert not any(event["type"] == "frame" for event in events), events
    assert events[-1]["type"] == "error"
    assert "未检测到人脸" in events[-1]["message"]


def test_video_worker_rejects_missing_file(tmp_path: Path) -> None:
    code, events = _run(tmp_path / "nope.mp4")
    assert code == 1
    assert events[-1]["type"] == "error"
