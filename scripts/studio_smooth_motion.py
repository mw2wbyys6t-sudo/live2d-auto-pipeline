"""Resample a Studio linear video motion with monotone cubic interpolation.

This changes the path between existing keys, never the original observations.
Standalone standard-library tool, usable with the desktop runtime's Python.
"""
from __future__ import annotations

import argparse
from bisect import bisect_right
import json
import math
import os
from pathlib import Path
import tempfile

MAX_BYTES = 32 * 1024 * 1024
MAX_KEYS = 300_000


def _number(v):
    return type(v) in (int, float) and math.isfinite(v)


def _sample(values, grid, duration):
    if (not isinstance(values, list) or len(values) < 2 or (len(values) - 2) % 3
            or not all(_number(v) for v in values) or any(k != 0 for k in values[2::3])):
        raise ValueError("Only finite linear parameter curves are supported")
    t, y = values[::3], values[1::3]
    gaps = [b - a for a, b in zip(t, t[1:])]
    if t[0] < 0 or t[-1] > duration + 1e-6 or any(g <= 0 for g in gaps):
        raise ValueError("Key times must be increasing within the clip")
    if not gaps:
        return values[:]
    slopes = [(b - a) / h for a, b, h in zip(y, y[1:], gaps)]
    # Weighted harmonic mean accounts for irregular key spacing after reduction.
    # Zero slope at reversals and holds prevents overshoot at blink extrema.
    tangent = [slopes[0]]
    for i in range(1, len(t) - 1):
        u, v = slopes[i - 1], slopes[i]
        if u * v <= 0:
            tangent.append(0.)
        else:
            w1 = 2 * gaps[i] + gaps[i - 1]
            w2 = gaps[i] + 2 * gaps[i - 1]
            tangent.append((w1 + w2) / (w1 / u + w2 / v))
    tangent.append(slopes[-1])
    out = [t[0], y[0]]
    for i, dt in enumerate(gaps):
        a, b = y[i:i+2]
        start = bisect_right(grid, t[i] + 1e-7)
        end = bisect_right(grid, t[i+1] - 1e-7)
        for s in grid[start:end]:
            f = (s - t[i]) / dt
            v = a + (b - a) * f*f*(3 - 2*f)
            v += dt*f*(1-f)*((1-f)*tangent[i] - f*tangent[i+1])
            if not math.isfinite(v):
                raise ValueError("Non-finite interpolated value")
            out.extend((0, s, min(max(a,b), max(min(a,b), v))))
        out.extend((0, t[i+1], b))
    return out


def resample(doc: dict, fps: int = 50) -> dict:
    if doc.get("Version") != 3 or type(fps) is not int or not 1 <= fps <= 120:
        raise ValueError("Expected a motion3 document and integer fps in 1..120")
    meta, curves = doc["Meta"], doc["Curves"]
    duration = meta["Duration"]
    if (not _number(duration) or not 0 < duration <= 600
            or not isinstance(curves, list) or not 0 < len(curves) <= 512):
        raise ValueError("Invalid duration or curve count")
    if not _number(meta["Fps"]) or not 0 < meta["Fps"] < fps:
        raise ValueError("Choose a rate higher than the capture rate")
    if math.ceil(duration * fps) * len(curves) > MAX_KEYS:
        raise ValueError("Too many keys, shorten the clip or reduce fps")
    grid = [round(i / fps, 9) for i in range(1, math.ceil(duration * fps))]
    result, seen, total = [], set(), 0
    for c in curves:
        name = c["Id"]
        if c["Target"] != "Parameter" or not isinstance(name, str) or not name or name in seen:
            raise ValueError("Expected unique video parameter tracks")
        seen.add(name)
        values = _sample(c["Segments"], grid, duration)
        total += len(values[::3])
        if total > MAX_KEYS:
            raise ValueError("Too many keys")
        result.append(dict(c, Segments=values))
    return dict(doc, Curves=result, Meta=dict(meta, Fps=fps, CurveCount=len(result),
                TotalSegmentCount=total-len(result), TotalPointCount=total))


def save_motion(source: Path, fps: int) -> Path:
    if not source.name.lower().endswith(".motion3.json") or source.stat().st_size > MAX_BYTES:
        raise ValueError("Expected a .motion3.json file up to 32 MiB")
    out = source.with_name(source.name[:-len(".motion3.json")] + f"-smooth-{fps}.motion3.json")
    doc = resample(json.loads(source.read_text(encoding="utf-8-sig")), fps)
    payload = json.dumps(doc, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()
    if len(payload) > MAX_BYTES:
        raise ValueError("Motion is too large for the native editor")
    with tempfile.NamedTemporaryFile(dir=out.parent, delete=False) as tmp:
        path = Path(tmp.name)
    try:
        path.write_bytes(payload)
        os.link(path, out)
    finally:
        path.unlink(missing_ok=True)
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("motion", type=Path)
    parser.add_argument("--fps", type=int, default=50)
    args = parser.parse_args()
    try:
        print(save_motion(args.motion, args.fps))
    except (ValueError, TypeError, KeyError, AttributeError, OSError, ArithmeticError) as exc:
        parser.error(str(exc))
