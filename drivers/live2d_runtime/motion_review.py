"""Isolate the native GL probe and summarize it for the studio build report."""
from __future__ import annotations

import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from PIL import Image


_REQUIRED = ("dance", "dance", "wave")


def _plan(model):
    """Select existing motion groups, never manufacture a missing performance."""
    refs = json.loads(model.read_bytes())["FileReferences"]
    motions = refs.get("Motions", {})
    if not isinstance(motions, dict):
        raise ValueError("Invalid motion collection")
    plan = []
    for name in _REQUIRED:
        clips = motions.get(name, [])
        if not isinstance(clips,list):
            raise ValueError("Invalid motion group")
        if clips:
            plan.append(name)
    return tuple(plan)


def _summary(folder: Path, model: Path, returncode: int, expected=_REQUIRED) -> dict:
    data = json.loads((folder / "motion-check.json").read_bytes())
    count = data["frames"]
    clips = data["clips"]
    rows = data["rows"]
    if (data["model"] != model.name or data["fps"] != 60 or data["viewport"] != [556, 720]
            or data["alpha"] != 128 or data["min_island"] != 64
            or not expected or tuple(clip[0] for clip in clips) != expected
            or len(rows) != count or not 0 < count <= 21600
            or len(data["samples"]) != len(clips)
            or not 0 < data["scale"] <= 4
            or not all(math.isfinite(v) for v in data["offset"])):
        raise ValueError("Incomplete motion report")
    first = 0
    static = 0
    for idx, (_, length, _) in enumerate(clips):
        segment = rows[first:first + length]
        if (not segment or len(segment) != length or
                any(r["clip"] != idx or r["frame"] != n or r["group"] != clips[idx][0]
                    for n, r in enumerate(segment))):
            raise ValueError("Incomplete clip")
        sample = data["samples"][idx]
        i = sample["index"]
        if not first <= i < first + length or any(rows[i][k] != sample[k] for k in rows[i]):
            raise ValueError("Incorrect pose")
        with Image.open(folder / f"pose-{idx}.png") as pose:
            if pose.size != (556, 720) or pose.mode != "RGBA":
                raise ValueError("Unexpected pose format")
            pose.verify()
        static += int(not any(r["moved"] for r in segment))
        first += length
    large = sum(r["largest"] >= 64 for r in rows)
    edge = sum(r["edge"] for r in rows)
    empty = sum(r["body"] == 0 for r in rows)
    needs_review = bool(large or edge or empty or static)
    if (first != count or needs_review != data["review_required"]
            or returncode != (2 if needs_review else 0)):
        raise ValueError("Inconsistent verification status")
    missing = sorted(set(_REQUIRED) - set(expected))
    return {
        "state": "review" if needs_review or missing else "passed",
        "missing_clips": missing,
        "reason": "missing_clips" if missing else "",
        "folder": folder.parent.name,
        "frames": count, "large": large, "edge": edge, "empty": empty,
        "static_clips": static, "samples": data["samples"],
        "maximum_outside": data["maximum_outside"], "scale": data["scale"],
        "offset": data["offset"], "envelope": data.get("envelope"),
        "frames_with_islands": data["frames_with_islands"],
    }


def run_check(output: Path, model: Path, notify=None, timeout=180.) -> dict:
    """Keep generated layers/model available on a missing driver or failed probe."""
    worker = Path(__file__).resolve().parents[2] / "scripts/audit_native_motion.py"
    if not worker.is_file() or not model.is_file():
        return {"state": "unavailable", "reason": "missing"}
    try:
        plan = _plan(model)
    except (ValueError, OSError, KeyError, TypeError, AttributeError):
        return {"state":"unavailable", "reason":"model"}
    if not plan:
        return {"state":"unavailable", "reason":"missing_clips", "missing_clips":["dance","wave"]}
    directory = Path(tempfile.mkdtemp(prefix="motion-check-", dir=output)).resolve()
    frames = directory / "frames"
    log = directory / "runtime.log"
    result = {"state": "unavailable", "folder": directory.name}
    command = [sys.executable, "-B", "-u", str(worker), str(model.resolve()), str(frames),
               "--fit", "--progress", "--clips", *plan]
    start = time.monotonic()
    try:
        with log.open("wb") as stream, log.open("rb") as reader:
            with subprocess.Popen(command, stdout=stream, stderr=subprocess.STDOUT,
                                  stdin=subprocess.DEVNULL,
                                  creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                                  env={**os.environ, "LIVE2D_PROBE_VISIBLE": "0",
                                       "PYTHONIOENCODING": "utf-8"}) as child:
                pending = b""
                try:
                    while child.poll() is None:
                        if time.monotonic() - start > timeout:
                            return dict(result, reason="timeout")
                        lines = (pending + reader.read(65536)).split(b"\n")
                        pending = lines.pop()[-1024:]
                        for line in lines:
                            values = line.split()
                            if (notify and len(values) == 4 and values[0] == b"FRAME"
                                    and values[1].isdigit() and values[2].isdigit()
                                    and values[3] in (b"wave", b"dance")):
                                notify(int(values[1]), int(values[2]), values[3].decode())
                        time.sleep(.15)
                finally:
                    if child.poll() is None:
                        child.kill()
        if child.returncode not in (0, 2) or not (frames / "motion-check.json").is_file():
            return dict(result, reason="runtime")
        result = _summary(frames, model, child.returncode, plan)
    except InterruptedError:
        raise
    except (OSError, ValueError, RuntimeError, KeyError, TypeError, IndexError, SyntaxError) as exc:
        return dict(result, reason="incomplete", detail=type(exc).__name__)
    result["elapsed_seconds"] = round(time.monotonic() - start, 3)
    return result
