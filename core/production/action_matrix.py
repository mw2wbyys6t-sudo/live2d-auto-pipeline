"""Continuous Cubism Core action evidence with separate visual review status.

Parameter playback cannot establish mouse-event handling, desktop behaviour or
human-motion fidelity. Those scopes remain pending unless their actual inputs
are supplied. Reports never qualify a model automatically.
"""
from __future__ import annotations

import base64
import hashlib
import json
import math
from pathlib import Path
import tempfile
import time
import zipfile
import zlib


def _hash(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _write(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def _curve(*values):
    return [(i / max(1, len(values)-1), value) for i, value in enumerate(values)]


def action_definitions():
    gaze = {"ParamEyeBallX": _curve(0, -1, 1, 0, 0, 0),
            "ParamEyeBallY": _curve(0, 0, 0, -1, 1, 0)}
    grid = [(x, y) for y in (-1, 0, 1) for x in (-1, 0, 1)]
    grid = [(0, 0)] + grid + [(0, 0)]
    nine = {"ParamEyeBallX": _curve(*(x for x, _ in grid)),
            "ParamEyeBallY": _curve(*(y for _, y in grid))}
    head = {"ParamAngleX": _curve(0, -30, 30, -30, 30, 0),
            "ParamAngleY": _curve(0, -30, -30, 30, 30, 0),
            "ParamAngleZ": _curve(0, 20, -20, 20, -20, 0)}
    blink = {"ParamEyeLOpen": _curve(1, 1, 0, 1, 1),
             "ParamEyeROpen": _curve(1, 1, 0, 1, 1)}
    speech = {"ParamMouthOpenY": _curve(0, .8, .1, 1, .15, .6, 0),
              "ParamMouthForm": _curve(0, 1, -.7, .4, -1, 1, 0)}
    expression = {"ParamMouthForm": _curve(0, 1, -1, 0),
                  "ParamBrowLY": _curve(0, .8, -.8, 0), "ParamBrowRY": _curve(0, .8, -.8, 0),
                  "ParamBrowLAngle": _curve(0, .8, -.8, 0),
                  "ParamBrowRAngle": _curve(0, .8, -.8, 0), "ParamCheek": _curve(0, .8, 0)}
    body = {"ParamBodyAngleX": _curve(0, -12, 12, 0),
            "ParamBodyAngleY": _curve(0, -10, 10, 0),
            "ParamBodyAngleZ": _curve(0, -15, 15, 0)}
    limbs = {"ParamArmLA": _curve(0, -90, 45, 0), "ParamArmRA": _curve(0, 45, -90, 0),
             "ParamArmLB": _curve(0, -100, -30, 0), "ParamArmRB": _curve(0, -30, -100, 0),
             "ParamLegLA": _curve(0, -35, 35, 0), "ParamLegRA": _curve(0, 35, -35, 0),
             "ParamLegLB": _curve(0, 65, 10, 0), "ParamLegRB": _curve(0, 10, 65, 0)}
    definitions = {
        "rest_reconstruction": {},
        "blink_left": {"ParamEyeLOpen": blink["ParamEyeLOpen"]},
        "blink_right": {"ParamEyeROpen": blink["ParamEyeROpen"]},
        "blink_both": blink,
        "gaze_axes": gaze, "gaze_nine_positions": nine,
        "pointer_continuous": {"ParamEyeBallX": _curve(0, .7, 1, .7, 0, -.7, -1, -.7, 0),
                               "ParamEyeBallY": _curve(1, .7, 0, -.7, -1, -.7, 0, .7, 1)},
        "pointer_fast": {"ParamEyeBallX": _curve(0, -.95, .95, -.95, .95, -.95, .95, 0),
                         "ParamEyeBallY": _curve(0, .7, -.7, .7, -.7, .7, -.7, 0)},
        "pointer_slow": {"ParamEyeBallX": _curve(-.95, .95), "ParamEyeBallY": _curve(.7, -.7)},
        "stable_fixation": {"ParamEyeBallX": _curve(.7, .7), "ParamEyeBallY": _curve(.4, .4)},
        "gaze_return": {"ParamEyeBallX": _curve(0, 1, 1, 0, 0),
                        "ParamEyeBallY": _curve(0, -.8, -.8, 0, 0)},
        "head_yaw": {"ParamAngleX": _curve(0, -30, 30, 0)},
        "head_down": {"ParamAngleY": _curve(0, -30, 0)},
        "head_up": {"ParamAngleY": _curve(0, 30, 0)},
        "head_roll": {"ParamAngleZ": _curve(0, -30, 30, 0)},
        "head_nine_positions": {"ParamAngleX": _curve(*(x*30 for x, _ in grid)),
                                "ParamAngleY": _curve(*(y*30 for _, y in grid))},
        "head_combined_axes": head, "mouth_open": {"ParamMouthOpenY": _curve(0, 1, 0)},
        "mouth_shapes": speech, "expression_blend": expression,
        "breathing": {"ParamBreath": _curve(.5, 1, 0, 1, .5)}, "body_lean": body,
        "shoulders": {"ParamShoulderL": _curve(0, -1, 1, 0), "ParamShoulderR": _curve(0, 1, -1, 0)},
        "limbs": limbs, "hair_physics": {"ParamAngleX": _curve(0, 30, 30, 0, 0)},
        "clothes_physics": {"ParamBodyAngleZ": _curve(0, 15, 15, 0, 0)},
        "gaze_with_blink": gaze | blink, "gaze_with_speech": gaze | speech,
        "head_with_expression": head | expression, "body_with_physics": body | limbs | head | {
            "ParamBreath": _curve(.5, 1, 0, 1, .5)},
    }
    return definitions


def sample(points, time):
    if time <= points[0][0]:
        return points[0][1]
    for (t0, v0), (t1, v1) in zip(points, points[1:]):
        if time <= t1:
            progress = (time-t0) / max(1e-12, t1-t0)
            progress = progress*progress*(3-2*progress)
            return v0+(v1-v0)*progress
    return points[-1][1]


def _rgba(frame, width, height):
    import numpy as np
    data = zlib.decompress(base64.b64decode(frame["data"]))
    if len(data) != width*height*4:
        raise ValueError("Core frame byte count differs from its declared dimensions")
    return np.frombuffer(data, dtype=np.uint8).reshape(height, width, 4).copy()


def _rgb(rgba):
    import numpy as np
    return np.clip(rgba[..., :3].astype(float) +
                   np.array([30, 27, 46])*(1-rgba[..., 3:4]/255), 0, 255).astype("uint8")


def parameter_samples(low, default, high):
    """Keep five distinct samples where possible, including asymmetric defaults."""
    if not all(math.isfinite(v) for v in (low, default, high)) or not low <= default <= high:
        raise ValueError("Invalid SDK parameter limits")
    if default in (low, high):
        return [low, .75 * low + .25 * high, (low + high) / 2, .25 * low + .75 * high, high]
    return [low, (low + default) / 2, default, (default + high) / 2, high]


def measure_parameters(worker, metadata, document, rest, *, strips=None):
    """Check declared bindings against frozen-clock Core pixel responses."""
    import numpy as np
    from PIL import Image

    height, width = rest.shape[:2]
    defaults = {spec["id"]: spec["default"] for spec in metadata["parameters"]}
    declared = (document.get("Capabilities") or {}).get("DrivableParameters")
    claims = set(declared) if isinstance(declared, list) else None
    results = []
    for index, definition in enumerate(metadata["parameters"]):
        spec = dict(definition)
        name = spec["id"]
        values = parameter_samples(spec["min"], spec["default"], spec["max"])
        spec["claimed"] = name in claims if claims is not None else None
        spec["samples"] = []
        if strips:
            strip = Image.new("RGB", (width * len(values), height))
        for column, value in enumerate(values):
            frame = worker.frame({**defaults, name: value}, "rgba_premultiplied_deflate")
            pixels = _rgba(frame, width, height)
            changed = np.any(pixels != rest, axis=2)
            spec["samples"].append({"value": value, "changed_pixels": int(changed.sum()),
                                    "bounds_xyxy": Image.fromarray(changed).getbbox(),
                                    "render_ms": frame["render_ms"]})
            if strips:
                strip.paste(Image.fromarray(_rgb(pixels)), (column * width, 0))
        if strips:
            spec["strip"] = f"parameter-{index:04d}.png"
            strip.save(strips / spec["strip"])
        if any(s["changed_pixels"] for s in spec["samples"] if s["value"] == spec["default"]):
            spec["response"] = "unstable_default"
        elif spec["min"] == spec["max"]:
            spec["response"] = "fixed"
        elif any(s["changed_pixels"] for s in spec["samples"]):
            spec["response"] = "visible"
        else:
            spec["response"] = "no_visible_change"
        results.append(spec)
    visible = {spec["id"] for spec in results if spec["response"] == "visible"}
    summary = {"measured": len(results), "visible": len(visible),
               "missing_from_core": sorted(claims - defaults.keys()) if claims is not None else None,
               "unconfirmed_claims": sorted(claims - visible) if claims is not None else None,
               "unclaimed_inactive": sorted(defaults.keys() - claims - visible) if claims is not None else None,
               "unstable_defaults": [s["id"] for s in results if s["response"] == "unstable_default"]}
    return results, summary


def measure_blink_gaze(worker, metadata):
    """Compare gaze extrema at fixed yaw and lid opening, in render pixels."""
    import numpy as np

    specs = {p["id"]: p for p in metadata["parameters"]}
    lids = ("ParamEyeLOpen", "ParamEyeROpen")
    gaze = ("ParamEyeBallX", "ParamEyeBallY")
    yaw = "ParamAngleX"
    required = (yaw,) + lids + gaze
    missing = [key for key in required if key not in specs]
    report = {"missing": missing, "samples": [], "review": []}
    if missing:
        return report
    for key in required:
        spec = specs[key]
        if spec["min"] >= (spec["default"] if key in lids else spec["max"]):
            report["review"].append({"reason": "no_range", "parameter": key})
    if report["review"]:
        return report

    defaults = {key: p["default"] for key, p in specs.items()}
    for turn in ("default", "min", "max"):
        for opening in (1., .5, 0.):
            pose = {**defaults, yaw: specs[yaw][turn]}
            for key in lids:
                spec = specs[key]
                pose[key] = spec["min"] + opening * (spec["default"] - spec["min"])
            low = high = None
            empty = False
            for x, y in (("default", "default"), ("min", "min"), ("max", "max"),
                         ("min", "max"), ("max", "min")):
                values = {**pose, gaze[0]: specs[gaze[0]][x], gaze[1]: specs[gaze[1]][y]}
                frame = worker.frame(values, "rgba_premultiplied_deflate")
                pixels = _rgba(frame, metadata["width"], metadata["height"])
                empty |= not np.any(pixels[..., 3] > 16)
                if low is None:
                    low, high = pixels.copy(), pixels.copy()
                else:
                    np.minimum(low, pixels, out=low)
                    np.maximum(high, pixels, out=high)
            changed = int(np.count_nonzero((high - low).max(axis=2) >= 8))
            sample = {"yaw": turn, "opening": opening, "changed_pixels": changed}
            report["samples"].append(sample)
            if empty:
                report["review"].append({**sample, "reason": "empty_frame"})
            elif opening == 0 and changed:
                report["review"].append({**sample, "reason": "closed_gaze_response"})
            elif opening and not changed:
                report["review"].append({**sample, "reason": "no_gaze_response"})
    return report


def measure_pose_controls(worker, metadata):
    """Measure each facial control relative to its own head pose."""
    import numpy as np

    definitions = {p["id"]: p for p in metadata["parameters"]}
    defaults = {name: p["default"] for name, p in definitions.items()}
    controls = ("ParamEyeLOpen", "ParamEyeROpen", "ParamEyeBallX", "ParamEyeBallY",
                "ParamMouthOpenY", "ParamMouthForm")
    axes = ("ParamAngleX", "ParamAngleY")
    missing = [name for name in axes + controls if name not in definitions]
    report = {"missing": missing, "poses": [], "weak_controls": [], "unstable": []}
    if any(name in missing for name in axes):
        return report

    def render(values):
        frame = worker.frame(values, "rgba_premultiplied_deflate")
        return _rgba(frame, metadata["width"], metadata["height"])

    def difference(a, b):
        return int(np.count_nonzero(np.max(np.abs(a.astype(np.int16) - b), axis=2) >= 8))

    for x in ("default", "min", "max"):
        for y in ("default", "min", "max"):
            pose = {**defaults, axes[0]: definitions[axes[0]][x], axes[1]: definitions[axes[1]][y]}
            base = render(pose)
            area = int(np.count_nonzero(base[..., 3] > 16))
            if not area:
                raise ValueError("Empty head pose")
            response = {}
            for name in controls:
                if name in missing:
                    continue
                spec = definitions[name]
                changes = [difference(base, render({**pose, name: spec[key]}))
                           for key in ("min", "max") if spec[key] != spec["default"]]
                response[name] = round(max(changes, default=0) / area, 7)
            if difference(base, render(pose)):
                report["unstable"].append([x, y])
            report["poses"].append({"x": x, "y": y, "area": area, "response": response})
    neutral = report["poses"][0]["response"]
    for name, peak in neutral.items():
        minimum = min(p["response"][name] for p in report["poses"])
        if not peak or minimum < peak * .25:
            report["weak_controls"].append(name)
    return report


def _reset(worker, defaults, scale=1.0):
    worker.session.load_model(str(worker.manifest))
    worker.session.set_scale(scale)
    worker.session.stop_all_motions()
    worker.session.set_auto_blink(False)
    worker.session.set_auto_breath(False)
    for name, value in defaults.items():
        worker.session.set_parameter(name, value)
    for _ in range(2):
        worker.session.update(0)


def _check_repeat_pose(index, current, defaults, rgba, changed, seen, record, failures):
    """Compare deterministic frames before compositing or video compression."""
    key = tuple(sorted((pid, value) for pid, value in current.items()
                       if value != defaults[pid]))
    if not key:
        record["pose_reference"] = "rest"
        if changed:
            failures.append({"reason": "default_pose_mismatch", "frame": index,
                             "changed_pixels": changed})
        return
    digest = hashlib.sha256(rgba.tobytes()).digest()
    if key not in seen:
        seen[key] = (index, digest)
        return
    first, expected = seen[key]
    record["pose_reference"] = first
    if digest != expected:
        failures.append({"reason": "repeated_pose_mismatch", "frame": index,
                         "reference_frame": first})


def _edge_contacts(mask):
    return [side for side, edge in (("left", mask[:, 0]), ("right", mask[:, -1]),
            ("top", mask[0]), ("bottom", mask[-1])) if edge.any()]


def _fit_action(worker, defaults, timeline, width, height):
    """Use actual deformed alpha bounds. Fix one scale for the whole action."""
    import numpy as np
    probe = .5
    worker.session.set_scale(probe)
    extent = 0.
    for index in sorted({round(i*(len(timeline)-1)/12) for i in range(13)}):
        observed = _rgba(worker.frame(defaults | timeline[index], "rgba_premultiplied_deflate"), width, height)
        yy, xx = np.nonzero(observed[..., 3] > 16)
        if len(xx):
            extent = max(extent, 1 - 2*xx.min()/width, 2*(xx.max()+1)/width-1,
                         1 - 2*yy.min()/height, 2*(yy.max()+1)/height-1)
    return round(min(.96, probe*.88/max(.1, float(extent))), 4)


def _physics_targets(manifest, document):
    name = document["FileReferences"].get("Physics")
    if not name:
        return []
    path = (manifest.parent / name.replace("\\", "/")).resolve()
    if not path.is_relative_to(manifest.parent.resolve()) or path.stat().st_size > 8 << 20:
        raise ValueError("Invalid physics file")
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    names = {entry["Id"]: entry.get("Name", "")
             for entry in data.get("Meta", {}).get("PhysicsDictionary", [])}
    targets = []
    for group in data.get("PhysicsSettings", []):
        identifier = group.get("Id", "")
        label = " ".join((identifier, names.get(identifier, ""), group.get("Name", "")))
        for output in group.get("Output", []):
            dest = output.get("Destination", {})
            if dest.get("Target") == "Parameter" and output.get("Weight", 100) != 0:
                targets.append((label, dest["Id"]))
    return targets


def _physics_response(name, targets, frames):
    import re
    required = {"hair_physics": r"hair|bang|ponytail|braid|头发|刘海|前发|侧发|后发|发束|髪|髮",
                "clothes_physics": r"cloth|skirt|hem|ribbon|dress|coat|sleeve|tie|cape|裙|袖|衣|领带|披风|スカート"}.get(name, ".")
    response = {}
    for group, key in targets:
        if not re.search(required, group + " " + key, flags=re.I):
            continue
        if any(key in f["input_parameters"] or key not in f["evaluated_parameters"] for f in frames):
            continue
        values = [f["evaluated_parameters"][key] for f in frames]
        response[key] = round(max(values)-min(values), 7)
    return response


def _video_writer(target, fps, width, height):
    import cv2
    for extension, codec in (("webm", "VP80"), ("mp4", "mp4v")):
        path = target / ("playback-silent." + extension)
        writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*codec), fps, (width, height))
        if writer.isOpened():
            return writer, path
        writer.release()
    raise RuntimeError("Cannot create silent action video")


def _motion_frames(path, known, fps):
    from bisect import bisect_right
    from drivers.live2d_runtime.moc3_motion_probe import parse_segments, endpoints
    value = json.loads(Path(path).read_text(encoding="utf-8"))
    duration = float(value.get("Meta", {}).get("Duration", 0))
    if not math.isfinite(duration) or not 0 < duration <= 600:
        raise ValueError("Human retarget duration must be within 600 seconds")
    curves = {}
    for curve in value.get("Curves", []):
        if curve.get("Target") != "Parameter" or curve.get("Id") not in known:
            continue
        segments = curve.get("Segments")
        if not isinstance(segments, list) or len(segments) < 2:
            raise ValueError("Human retarget curve has no starting point")
        parsed = parse_segments(segments)
        if any(kind != 0 for kind, _ in parsed[1]):
            raise ValueError("Human retarget evidence currently requires linear motion segments")
        points = endpoints(parsed)
        if (curve["Id"] in curves or any(not math.isfinite(t) or not math.isfinite(v) for t, v in points)
                or any(a[0] >= b[0] for a, b in zip(points, points[1:]))
                or points[0][0] < 0 or points[-1][0] > duration + 1e-5):
            raise ValueError("Human retarget curves require unique IDs and finite, increasing in-range times")
        curves[curve["Id"]] = ([p[0] for p in points], [p[1] for p in points])
    if not curves:
        raise ValueError("No matching retarget parameter curves")
    def value_at(times, values, t):
        j = bisect_right(times, t)
        if j == 0 or j == len(times):
            return values[j-1 if j else 0]
        progress = (t-times[j-1])/(times[j]-times[j-1])
        return values[j-1]*(1-progress) + values[j]*progress

    # Do not truncate a 60 s capture to 15 s at 60 FPS. A duration computed
    # from the last frame can be a few ULPs above an exact tick.
    intervals = max(1, math.ceil(duration*fps-1e-8))
    return [{name: value_at(times, values, duration if i == intervals else i/fps)
             for name, (times, values) in curves.items()} for i in range(intervals+1)]


def run_matrix(manifest, output, *, fps=15, seconds=2.4, width=400, height=600,
               human_motion=None, human_source=None, videos=True, worker_factory=None, scan_parameters=False):
    from PIL import Image, ImageDraw
    import numpy as np
    from core.production.pipeline import ACTION_NAMES
    from drivers.live2d_runtime.native import validate_package
    from drivers.live2d_runtime.preview_worker import NativePreview
    if type(fps) is not int or not 15 <= fps <= 60 or not 1 <= seconds <= 12:
        raise ValueError("Acceptance playback requires 15 to 60 FPS and 1 to 12 seconds")
    model, document = validate_package(str(manifest))
    destination = Path(output).resolve()
    if destination.exists() and any(destination.iterdir()):
        raise ValueError("Action evidence output must be empty")
    destination.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    definitions = action_definitions()
    worker = (worker_factory or NativePreview)(str(model), width, height)
    actions = []
    package = {"manifest_sha256": _hash(model), "moc3_sha256": _hash(model.parent/document["FileReferences"]["Moc"])}
    try:
        metadata = worker.open()
        defaults = {entry["id"]: entry["default"] for entry in metadata["parameters"]}
        ranges = {entry["id"]: (entry["min"], entry["max"]) for entry in metadata["parameters"]}
        physics_targets = _physics_targets(model, document)
        baseline = _rgba(worker.frame(defaults, "rgba_premultiplied_deflate"), width, height)
        Image.fromarray(_rgb(baseline)).save(destination/"rest.png")
        if not np.any(baseline[..., 3] > 16):
            raise ValueError("Core rendered an empty rest frame")
        if scan_parameters:
            measurements, summary = measure_parameters(worker, metadata, document, baseline)
            summary["mask_buffer_count"] = metadata.get("mask_buffer_count")
            summary["pose_controls"] = measure_pose_controls(worker, metadata)
            summary["blink_gaze"] = measure_blink_gaze(worker, metadata)
            _write(destination / "parameter-scan.json", {"parameters": measurements, "summary": summary})
        for name in ACTION_NAMES:
            action = {"id": name, "status": "not_run", "execution_status": "not_run",
                      "visual_status": "pending_review", "evidence": [], "qualified": False}
            actions.append(action)
            if name == "desktop_pet":
                action["remaining"] = ["Actual desktop window, input events, DPI, click-through and lifecycle testing"]
                continue
            if name == "human_retarget" and not (human_motion and human_source):
                action["remaining"] = ["Explicit authorized human video and corresponding retarget motion"]
                continue
            target = destination/name
            target.mkdir()
            _reset(worker, defaults)
            if name in ("save_reload", "export_reimport"):
                if name == "export_reimport":
                    from drivers.live2d_runtime.import_package import import_package
                    # Reimport through the actual guarded product importer.
                    with tempfile.TemporaryDirectory(prefix="pygmalion-reimport-") as temporary:
                        temp = Path(temporary)
                        archive = temp/"model.zip"
                        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as stream:
                            for path in model.parent.rglob("*"):
                                if path.is_file() and not path.is_symlink() and path.suffix.lower() in (".json", ".moc3", ".png"):
                                    stream.write(path, path.relative_to(model.parent).as_posix())
                        (temp/"imported").mkdir()
                        imported = import_package(archive, temp/"imported")
                        imported_path = temp/"imported/package"/next(item["manifest"] for item in imported["models"]
                                                                 if item["manifest"] == model.name)
                        original_path = worker.manifest
                        worker.manifest = imported_path
                        _reset(worker, defaults)
                        result = _rgba(worker.frame(defaults, "rgba_premultiplied_deflate"), width, height)
                        worker.manifest = original_path
                        _reset(worker, defaults)
                else:
                    result = _rgba(worker.frame(defaults, "rgba_premultiplied_deflate"), width, height)
                changed = int(np.any(result != baseline, axis=2).sum())
                Image.fromarray(_rgb(result)).save(target/"reloaded.png")
                action.update(status="review_required" if changed == 0 else "failed", execution_status="completed",
                              automatic_checks={"rest_pixels_equal": changed == 0, "changed_pixels": changed},
                              evidence=[name+"/reloaded.png"])
                continue
            curves = definitions.get(name, {})
            missing = sorted(set(curves)-set(defaults))
            if name == "human_retarget":
                timeline = _motion_frames(human_motion, defaults, fps)
                action["input_provenance"] = {"motion_sha256": _hash(human_motion), "source_video_sha256": _hash(human_source)}
            else:
                count = round(seconds*fps)+1
                timeline = [{key: sample(points, index/(count-1)) for key, points in curves.items() if key in defaults}
                            for index in range(count)]
            if curves and not any(timeline):
                action["remaining"] = ["Model has none of the required action parameters"]
                action["missing_parameters"] = missing
                continue
            physics = name in {"hair_physics", "clothes_physics", "body_with_physics"}
            scale = 1.
            reference = baseline
            if name in {"limbs", "body_with_physics", "human_retarget", "body_lean", "shoulders", "clothes_physics", "breathing"}:
                scale = _fit_action(worker, defaults, timeline, width, height)
                _reset(worker, defaults, scale)
                reference = _rgba(worker.frame(defaults, "rgba_premultiplied_deflate"), width, height)
            action["viewport_scale"] = scale
            frames = []
            snapshots = []
            writer = None
            failed = []
            changed_max = 0
            contact_count = 0
            previous = None
            seen_poses = {}
            deterministic = not physics and name != "human_retarget"
            selected = set(round(i*(len(timeline)-1)/8) for i in range(9))
            try:
                if videos:
                    import cv2
                    writer, video_path = _video_writer(target, fps, width, height)
                for index, values in enumerate(timeline):
                    current = defaults | {key: max(ranges[key][0], min(ranges[key][1], float(value))) for key, value in values.items() if key in ranges}
                    if not all(math.isfinite(value) for value in current.values()):
                        raise ValueError("Action contains nonfinite parameters")
                    frame = worker.frame(current, "rgba_premultiplied_deflate", 1/fps if physics else 0)
                    rgba = _rgba(frame, width, height)
                    alpha = rgba[..., 3] > 16
                    opaque = int(alpha.sum())
                    changed = int(np.any(rgba != reference, axis=2).sum())
                    contacts = _edge_contacts(alpha)
                    contact_count += int(bool(contacts))
                    changed_max = max(changed_max, changed)
                    if opaque == 0:
                        failed.append({"frame": index, "reason": "empty_render"})
                    delta = float(np.abs(rgba.astype(float)-previous.astype(float)).mean()) if previous is not None else 0
                    record = {"frame": index, "time": round(index/fps, 6), "input_parameters": values,
                              "opaque_pixels": opaque, "changed_pixels_from_rest": changed, "edge_contacts": contacts,
                              "mean_absolute_frame_delta": delta, "render_ms": frame["render_ms"]}
                    if physics:
                        record["evaluated_parameters"] = {key: worker.session.get_parameter_value(i) for i, key in enumerate(defaults)}
                    if deterministic:
                        _check_repeat_pose(index, current, defaults, rgba, changed,
                                           seen_poses, record, failed)
                    frames.append(record)
                    rgb = _rgb(rgba)
                    if writer is not None:
                        writer.write(cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR))
                    if index in selected:
                        image = Image.fromarray(rgb)
                        image.save(target/f"frame-{index:04d}.png")
                        image.thumbnail((200, 300))
                        snapshots.append((index, image))
                    previous = rgba
            finally:
                if writer is not None:
                    writer.release()
            if videos:
                movie = cv2.VideoCapture(str(video_path))
                try:
                    decoded = 0
                    while movie.grab():
                        decoded += 1
                    if decoded != len(frames):
                        failed.append({"reason": "video_frame_count", "decoded": decoded, "expected": len(frames)})
                finally:
                    movie.release()
            if (curves or name == "human_retarget") and changed_max == 0:
                failed.append({"reason": "no_visible_response"})
            if physics:
                response = _physics_response(name, physics_targets, frames)
                action["physics_output_ranges"] = response
                action["static_physics_outputs"] = sorted(
                    key for key, span in response.items() if span < 1e-5)
                if not response:
                    action["remaining"] = ["No matching secondary motion output is bound for this action"]
                elif max(response.values()) < 1e-5:
                    failed.append({"reason": "physics_outputs_static"})
            if contact_count:
                action.setdefault("remaining", []).append(f"Check viewport edges in {contact_count} frames")
            sheet = Image.new("RGB", (600, 3*324), (30, 27, 46))
            draw = ImageDraw.Draw(sheet)
            for number, (index, image) in enumerate(snapshots):
                x, y = number % 3*200, number//3*324
                sheet.paste(image, (x, y+24))
                draw.text((x+4, y+4), f"{index/fps:.3f} s", fill="white")
            sheet.save(target/"contact.jpg", quality=92)
            _write(target/"parameters-and-checks.json", frames)
            action.update(status="failed" if failed else "review_required", execution_status="completed",
                          scope="cubism_core_parameter_playback", frames=len(frames), missing_parameters=missing,
                          automatic_checks={"nonempty_frames": not any(item.get("reason") == "empty_render" for item in failed),
                                            "visible_response_pixels": changed_max, "edge_contact_frames": contact_count, "failures": failed},
                          evidence=[name+"/contact.jpg", name+"/parameters-and-checks.json"] +
                                   ([name+"/"+video_path.name] if videos else []))
            if deterministic:
                action["automatic_checks"].update(
                    rest_comparisons=sum(f.get("pose_reference") == "rest" for f in frames),
                    repeat_comparisons=sum(isinstance(f.get("pose_reference"), int) for f in frames))
            if name.startswith("pointer_") or name in ("stable_fixation", "gaze_return"):
                action.setdefault("remaining", []).append("Actual pointer event delivery and GazeController response")
            if physics:
                action.setdefault("remaining", []).append("Visual secondary-motion, intersections, lag and settling review")
            _write(destination/"action-report.json", {"actions": actions, "qualified": False, "state": "running"})
        report = {"schema_version": 1, "backend": "cubism_native", "state": "failed" if any(a["status"] == "failed" for a in actions) else "review_required",
                  "qualified": False, "actions": actions, "inputs": package, "fps": fps,
                  "width": width, "height": height, "seconds_per_standard_action": seconds,
                  "wall_seconds": round(time.perf_counter()-started, 3),
                  "note": "Automatic playback evidence requires visual review. Pointer, desktop and human fidelity are separate scopes."}
        if scan_parameters:
            report["parameter_scan"] = summary
            if summary["unconfirmed_claims"] or summary["unstable_defaults"]:
                report["state"] = "failed"
        _write(destination/"action-report.json", report)
        return report
    finally:
        worker.close()


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest")
    parser.add_argument("output")
    parser.add_argument("--human-motion")
    parser.add_argument("--human-source")
    parser.add_argument("--no-videos", action="store_true")
    parser.add_argument("--seconds", type=float, default=2.4)
    parser.add_argument("--scan-parameters", action="store_true")
    args = parser.parse_args()
    report = run_matrix(args.manifest, args.output, human_motion=args.human_motion,
                        human_source=args.human_source, videos=not args.no_videos,
                        seconds=args.seconds, scan_parameters=args.scan_parameters)
    print(json.dumps({key: value for key, value in report.items() if key != "actions"}, indent=2))
