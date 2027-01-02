"""Measure detached regions in actual Cubism motion frames (local QA tool).

Use a trusted model directory produced by the studio. Exit 0 indicates no large
detached regions, crop, empty frames or missing movement in the measured clips.
Exit 2 requests visual review. Other failures raise an error before a report
is published. Small or intentionally floating elements still require review.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image


def components(alpha: np.ndarray, threshold: int = 128) -> dict:
    binary = (alpha >= threshold).astype(np.uint8)
    areas = cv2.connectedComponentsWithStats(binary, connectivity=8)[2][1:]
    if not len(areas):
        return dict(body=0, outside=0, largest=0, box=None, edge=False)
    order = areas[:, cv2.CC_STAT_AREA].argsort()[::-1]
    main = int(areas[order[0], cv2.CC_STAT_AREA])
    island = areas[order[1]].tolist() if len(order) > 1 else None
    return dict(body=main, outside=int(areas[:, cv2.CC_STAT_AREA].sum()) - main,
                largest=island[4] if island else 0, box=island[:4] if island else None,
                edge=bool(binary[[0, -1]].any() or binary[:, [0, -1]].any()))


def evaluate(rows: list[dict], limit: int) -> dict:
    if not rows or limit <= 0:
        raise ValueError("Expected measured frames and a positive pixel limit")
    index = max(range(len(rows)), key=lambda i: rows[i]["outside"])
    groups = {r["clip"] for r in rows}
    review = dict(
        empty=sum(r["body"] == 0 for r in rows),
        edge=sum(r["edge"] for r in rows),
        large_island=sum(r["largest"] >= limit for r in rows),
        static_clips=[g for g in sorted(groups) if not any(
            r["moved"] for r in rows if r["clip"] == g)],
    )
    return dict(frames=len(rows), frames_with_islands=sum(r["outside"] > 0 for r in rows),
                maximum_outside=rows[index]["outside"], worst_frame=index,
                sum_outside=sum(r["outside"] for r in rows), review=review,
                review_required=any(review.values()))


def clips(path: Path, names: list[str]):
    motions = json.loads(path.read_bytes())["FileReferences"]["Motions"]
    for name in names:
        f = (path.parent / motions[name][0]["File"]).resolve()
        if not f.is_relative_to(path.parent) or not f.name.endswith(".motion3.json"):
            raise ValueError("Expected local motion3 clip")
        raw = f.read_bytes()
        doc = json.loads(raw)
        duration = doc["Meta"]["Duration"]
        if not 1 / 60 <= duration <= 120:
            raise ValueError("Expected a clip of 1/60 to 120 seconds")
        yield name, round(duration * 60), hashlib.sha256(raw).hexdigest()


def fit_stage(model, gl, width, height):
    # Use the same centering as the desktop host and keep space for raised arms.
    from drivers.desktop_pet.pet_session import fit_view
    model.update(0.0)
    for probe in (.48, .22, .10):
        model.set_scale(probe)
        model._model.SetOffset(0., 0.)
        gl.glClearColor(0., 0., 0., 0.)
        gl.glClear(gl.GL_COLOR_BUFFER_BIT)
        model.draw()
        data = gl.glReadPixels(0, 0, width, height, gl.GL_RGBA, gl.GL_UNSIGNED_BYTE)
        alpha = np.frombuffer(data, np.uint8).reshape(height, width, 4)[::-1, :, 3]
        y, x = np.nonzero(alpha >= 16)
        if len(x) and min(x.min(), y.min()) > 0 and x.max() + 1 < width and y.max() + 1 < height:
            box = (int(x.min()), int(y.min()), int(x.max()) + 1, int(y.max()) + 1)
            framing = fit_view(box, width, height, probe)
            room = min(.86, .82 / framing[0])
            return [float(v * room) for v in framing]
    raise ValueError("Unable to frame model from resting silhouette")


def fit_motion(model, gl, timeline, framing, width, height):
    """Enclose the sampled pose envelope with one fixed camera for every clip.

    Sample in a wider view so raised hands outside the original camera are
    measurable. Never shrink motion or skip a frame of the subsequent review.
    """
    scale, x, y = framing
    probe = .66
    model.set_scale(scale * probe)
    model._model.SetOffset(x * probe, y * probe)
    left, top, right, bottom = width, height, 0, 0
    samples = 0
    for group, count, _ in timeline:
        model.stop_all_motions()
        model.start_motion(group, 0)
        for n in range(count):
            model.update(1 / 60)
            if (n % 6) and n + 1 != count:
                continue
            gl.glClearColor(0., 0., 0., 0.)
            gl.glClear(gl.GL_COLOR_BUFFER_BIT)
            model.draw()
            data = gl.glReadPixels(0, 0, width, height, gl.GL_RGBA, gl.GL_UNSIGNED_BYTE)
            a = np.frombuffer(data, np.uint8).reshape(height, width, 4)[::-1, :, 3]
            box = cv2.boundingRect((a >= 16).astype(np.uint8))
            l, t, w, h = box
            if not w or not h or not l or not t or l + w >= width or t + h >= height:
                return framing, {"reason": "unmeasurable", "samples": samples, "diagnostic":box}
            left, top = min(left, l), min(top, t)
            right, bottom = max(right, l + w), max(bottom, t + h)
            samples += 1
    info = {"samples": samples, "probe": probe, "box": [left, top, right, bottom],
            "rest": list(framing)}
    # Preserve the original magnification whenever a translation suffices.
    # A change larger than 20% needs a manual review at the original scale.
    ratio = min(1., .94 * probe * width / (right - left),
                .95 * probe * height / (bottom - top))
    if ratio < .8:
        return framing, dict(info, reason="outside_fit_range")
    def shift(lo, hi, span, margin):
        a = (span * (.5 - margin) - (span / 2 - lo) * ratio / probe)
        b = (span * (.5 - margin) - (hi - span / 2) * ratio / probe)
        return max(-a, min(0., b)) * 2 / height
    dx = shift(left, right, width, .03)
    dy = shift(top, bottom, height, .025)
    return (scale * ratio, x * ratio + dx, y * ratio - dy), info


def locate_parts(model, alpha, limit):
    """Query the current posed mesh, never map screen coordinates to the rest pose."""
    hit = getattr(model, "HitPart", None)
    if not callable(hit):
        return []
    _, labels, areas, _ = cv2.connectedComponentsWithStats((alpha >= 128).astype(np.uint8))
    ordered = np.argsort(-areas[1:, cv2.CC_STAT_AREA]) + 1
    found = []
    for idx in ordered[1:4]:
        left, top, width, height, count = map(int, areas[idx])
        if count < limit:
            break
        region = labels[top:top+height, left:left+width] == idx
        distance = cv2.distanceTransform(np.pad(region.astype(np.uint8), 1), cv2.DIST_L2, 3)
        y, x = np.unravel_index(distance.argmax(), distance.shape)
        try:
            names = hit(float(left + x - 1), float(top + y - 1), False)
        except (TypeError, RuntimeError):
            continue
        for name in names or ():
            if isinstance(name, str) and name.startswith("Part_") and name[5:] not in found:
                found.append(name[5:])
    return found[:6]


def _save_png(rgba, target):
    height, width = rgba.shape[:2]
    Image.frombytes("RGBa", (width, height), rgba.tobytes()).convert("RGBA").save(target)


def measure(model, gl, timeline, options):
    width, height = 556, 720
    gl.glViewport(0, 0, width, height)
    if int(gl.glGetIntegerv(gl.GL_ALPHA_BITS)) < 8:
        raise RuntimeError("Need an 8-bit alpha framebuffer")
    envelope = None
    if options.fit:
        initial = fit_stage(model, gl, width, height)
        (scale, x, y), envelope = fit_motion(model, gl, timeline, initial, width, height)
        # Reset the native motion and pendulum clocks before the full 60 Hz run.
        model.load_model(str(options.model))
        model.set_auto_blink(False)
        model.set_auto_breath(False)
        model.update(0.)
        options.scale, options.offset = scale, [x, y]
        model.set_scale(scale)
        model._model.SetOffset(x, y)
    rows = []
    samples = []
    worst = None
    maximum = -1
    for clip, (group, count, _) in enumerate(timeline):
        model.stop_all_motions()
        model.start_motion(group, 0)
        first = None
        rest = None
        best = None
        for n in range(count):
            model.update(1 / 60)
            gl.glClearColor(0., 0., 0., 0.)
            gl.glClear(gl.GL_COLOR_BUFFER_BIT)
            model.draw()
            data = gl.glReadPixels(0, 0, width, height, gl.GL_RGBA, gl.GL_UNSIGNED_BYTE)
            if first is None:
                first = data
            rgba = np.frombuffer(data, np.uint8).reshape(height, width, 4)[::-1]
            row = components(rgba[:, :, 3])
            row.update(clip=clip, group=group, frame=n, moved=data != first)
            rows.append(row)
            if row["outside"] > maximum:
                maximum = row["outside"]
                worst = rgba.copy()
            # Retain a real, posed frame even in clips with no defects.
            silhouette = rgba[::6, ::6, 3] >= 128
            if rest is None:
                rest = silhouette
            score = (not row["body"], row["largest"] >= options.limit, row["edge"],
                     row["outside"], int(np.count_nonzero(rest != silhouette)))
            if options.fit and (best is None or score > best[0]):
                names = locate_parts(model._model, rgba[:, :, 3], options.limit) if score[1] else []
                best = (score, len(rows) - 1, names, rgba.copy())
            if options.progress and (n % 24 == 0 or n + 1 == count):
                print("FRAME", len(rows), sum(item[1] for item in timeline), group, flush=True)
        if best is not None:
            samples.append(best)
    report = evaluate(rows, options.limit)
    report.update(envelope=envelope, model=options.model.name, clips=timeline, viewport=[width, height],
                  offset=options.offset, scale=options.scale, fps=60, alpha=128,
                  min_island=options.limit, rows=rows)
    options.out.mkdir(parents=True, exist_ok=False)
    # The raw GL color is premultiplied. Keep alpha but unpremultiply for PNG.
    _save_png(worst, options.out / "worst.png")
    report["samples"] = []
    for sample, (_, index, parts, rgba) in enumerate(samples):
        _save_png(rgba, options.out / f"pose-{sample}.png")
        report["samples"].append(dict(rows[index], index=index, parts=parts))
    (options.out / "motion-check.json").write_text(json.dumps(report, ensure_ascii=False), "utf8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path, help="Studio .model3.json")
    parser.add_argument("out", type=Path, help="New report folder")
    parser.add_argument("--clips", nargs="+", default=["dance", "dance", "wave"])
    parser.add_argument("--scale", default=0.82, type=float)
    parser.add_argument("--offset", nargs=2, type=float, default=[0., -.02])
    parser.add_argument("--fit", action="store_true", help="Frame as a desktop pet and collect incident poses")
    parser.add_argument("--progress", action="store_true", help="Print completed native frame counts")
    parser.add_argument("--limit", default=64, type=int)
    args = parser.parse_args()
    args.model = args.model.resolve(strict=True)
    if args.out.exists() or args.limit <= 0 or not all(map(math.isfinite, args.offset)):
        parser.error("Use a new directory, finite offsets and a positive island limit")
    timeline = list(clips(args.model, args.clips))
    # The packaged interpreter is next to app/. Development uses this checkout.
    runtime = Path(__file__).resolve().parents[1]
    if not (runtime / "drivers/live2d_runtime/native.py").is_file():
        runtime = Path(sys.executable).resolve().parent.parent / "app"
    sys.path.insert(0, str(runtime))
    import pygame
    import live2d.v3 as sdk
    from OpenGL import GL
    from drivers.live2d_runtime.native import CubismModelSession
    from drivers.live2d_runtime.probe_display import create_surface

    cv2.setNumThreads(1)
    pygame.display.init()
    try:
        pygame.display.gl_set_attribute(pygame.GL_ALPHA_SIZE, 8)
        create_surface(pygame, (556, 720))
        sdk.init()
        try:
            sdk.glInit()
            try:
                session = CubismModelSession(556, 720)
                try:
                    session.load_model(str(args.model))
                    session.set_auto_blink(False)
                    session.set_auto_breath(False)
                    session.set_scale(args.scale)
                    session._model.SetOffset(*args.offset)
                    report = measure(session, GL, timeline, args)
                finally:
                    session.close()
            finally:
                sdk.glRelease()
        finally:
            sdk.dispose()
    finally:
        pygame.display.quit()
    print(json.dumps({k: v for k, v in report.items() if k != "rows"}))
    return 2 if report["review_required"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
