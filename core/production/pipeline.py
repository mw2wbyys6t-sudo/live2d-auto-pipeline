"""One immutable production stage per process.

The Go scheduler owns queue state, cancellation, retries and measured wall time.
This module owns artifact generation and readback. A success envelope is emitted
only after all output files have been closed and hashed. No network provider is
selected implicitly and no development asset is discovered automatically.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import posixpath
import subprocess
import sys
import time
import zipfile
from pathlib import Path, PureWindowsPath

STAGES = ("analysis", "layers", "rig", "validation", "delivery")
TIERS = ("fast", "standard", "professional")
ACTION_NAMES = (
    "rest_reconstruction", "blink_left", "blink_right", "blink_both", "gaze_axes",
    "gaze_nine_positions", "pointer_continuous", "pointer_fast", "pointer_slow",
    "stable_fixation", "gaze_return", "head_yaw", "head_down", "head_up", "head_roll",
    "head_nine_positions", "head_combined_axes", "mouth_open", "mouth_shapes",
    "expression_blend", "breathing", "body_lean", "shoulders", "limbs", "hair_physics",
    "clothes_physics", "gaze_with_blink", "gaze_with_speech", "head_with_expression",
    "body_with_physics", "human_retarget", "desktop_pet", "save_reload", "export_reimport",
)


def sha256(path: Path) -> str:
    result = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(block)
    return result.hexdigest()


def _write(path: Path, value) -> None:
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    temp.replace(path)


def _owned(root: Path, value: str, *, exists=True) -> Path:
    path = (root / value).resolve()
    if not path.is_relative_to(root) or path == root:
        raise ValueError("Production paths must remain inside the job directory")
    if exists and not path.is_file():
        raise ValueError("A required production artifact is missing")
    return path


def _previous(root, previous, stage, key):
    return _owned(root, previous[stage][key])


def _read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _relative(root, path):
    return Path(path).resolve().relative_to(root).as_posix()


def _source_highlight_rows(image):
    """Flag thin bright rows in the input for comparison with apparent rig seams."""
    import numpy as np

    luma = np.asarray(image.convert("L"))
    alpha = np.asarray(image.getchannel("A"))
    gap = 3
    threshold = max(32, math.ceil(image.width * .18))
    candidates = []
    for start in range(gap, image.height - gap, 128):
        stop = min(start + 128, image.height - gap)
        upper = slice(start - gap, stop - gap)
        lower = slice(start + gap, stop + gap)
        contrast = luma[start:stop].astype(np.int16) - np.maximum(luma[upper], luma[lower])
        bright = ((contrast >= 50) & (alpha[start:stop] >= 240)
                  & (alpha[upper] >= 240) & (alpha[lower] >= 240))
        counts = bright.sum(axis=1)
        for row in np.flatnonzero(counts >= threshold):
            x = np.flatnonzero(bright[row])
            candidates.append({"y": start + int(row), "pixels": int(x.size),
                               "x_min": int(x[0]), "x_max": int(x[-1])})
    return {"scope": "source_only_review", "offset_px": gap,
            "min_contrast": 50, "min_pixels": threshold, "count": len(candidates),
            "rows": sorted(candidates, key=lambda item: -item["pixels"])[:32]}


def _analysis(root, output, source, previous, tier, *, manual_input=None):
    from PIL import Image, ImageOps
    with Image.open(source) as original:
        if original.width * original.height > 16_777_216 or min(original.size) < 64:
            raise ValueError("Image dimensions must be at least 64 pixels and at most 16 megapixels")
        image = ImageOps.exif_transpose(original).convert("RGBA")
    if image.getchannel("A").getextrema()[1] <= 10:
        raise ValueError("Source image has no visible foreground pixels")
    from core.segment_engine.svg_source import embedded, save_transport
    art = embedded(image)
    work_canvas = {}
    if tier == "professional":
        from core.production.studio_layers import prepare_canvas
        image, work_canvas = prepare_canvas(image, root, manual_input)
    image.save(output / "source.png")
    if art is not None and art.size != image.size:
        art = None
    save_transport(image, output / "source.png", art)
    return {"source": _relative(root, output / "source.png"), "width": image.width,
            "height": image.height, "source_sha256": sha256(source),
            **work_canvas,
            "analysis_scope": "dimensions_orientation_alpha",
            "highlight_review": _source_highlight_rows(image),
            "unobserved": ["identity", "hidden_anatomy", "material", "back_view"]}


def _layers(root, output, source, previous, tier):
    if tier == "professional":
        from core.production.studio_layers import professional_layers
        return professional_layers(root, output, _previous(root, previous, "analysis", "source"))
    from PIL import Image
    from psd_tools import PSDImage
    from core.segment_engine.semantic import SemanticSegmenter
    from core.workflow import WorkflowEngine
    from core.psd.creator import PSDCreator
    source_file = _previous(root, previous, "analysis", "source")
    with Image.open(source_file) as prepared:
        image = prepared.convert("RGBA")
    detail = "standard" if tier == "fast" else "high"
    result = SemanticSegmenter(device="cpu", model_type="isnet").layer(
        image, str(output), portrait_detail=detail, studio_source=source_file)
    if result.get("success") is not True or not result.get("layers"):
        failure = result.get("error") or {"code": "no_segmented_layers",
                    "message": "Segmentation produced no visible layers"}
        _write(output / "layer_failure.json", {"stage": "layers", "error": failure,
                "method": result.get("method"), "degradation": result.get("degradation")})
        raise ValueError(f"Layering failed ({failure.get('code', 'empty_layers')}): {failure.get('message', 'No visible layers')}")
    engine = WorkflowEngine.__new__(WorkflowEngine)
    engine.psd_creator = PSDCreator()
    with Image.open(result["preview_path"]) as reference:
        engine._export_layers(str(output), result, reference.convert("RGBA"))
    manifest = _read(output / "layer_manifest.json")
    psd_path = output / "character.psd"
    psd = PSDImage.open(psd_path)
    actual = [item for item in psd.descendants() if not item.is_group()]
    if tuple(psd.size) != image.size or len(actual) != len(manifest["layers"]):
        raise ValueError("PSD readback does not match the layer manifest")
    _write(output / "joints.json", engine._joints_from_layer_result(result))
    return {"manifest": _relative(root, output / "layer_manifest.json"),
            "graph": _relative(root, output / "semantic_graph.json"),
            "joints": _relative(root, output / "joints.json"),
            "psd": _relative(root, psd_path), "layer_count": len(manifest["layers"]),
            "method": result.get("method"), "psd_readback": True,
            "rig_ready": manifest.get("rig_ready") is True,
            "reported_quality_ready": manifest.get("quality_ready") is True,
            "warnings": manifest.get("warnings") or []}


def _manual_layers(root, output, manual_input, previous, *, professional=False):
    """Import saved pixels without rerunning segmentation or changing history."""
    import numpy as np
    from PIL import Image
    from psd_tools import PSDImage
    from core.psd.creator import PSDCreator
    from core.segment_engine.layer_manifest import build_manifest, write_manifest
    from core.segment_engine.layer_quality import foreground_of

    snapshot = (root / manual_input).resolve(strict=True)
    if not snapshot.is_relative_to(root) or snapshot == root or not snapshot.is_dir():
        raise ValueError("Manual snapshot must remain inside its production job")
    guide = _read(snapshot / "layer_guide.json")
    edits_path = snapshot / "layer_edits.json"
    edits = _read(edits_path).get("layers", []) if edits_path.exists() else []
    states = {item["name"]: item for item in edits}
    previous_manifest = {}
    for filename in ("previous-layer-manifest.json", "layer_manifest.json"):
        if (snapshot / filename).exists():
            previous_manifest = _read(snapshot / filename)
            break
    inherited = {item["id"]: item for item in previous_manifest.get("layers", [])}
    with Image.open(_previous(root, previous, "analysis", "source")) as original:
        original = original.convert("RGBA")
    parts = guide.get("layers")
    if not isinstance(parts, list) or not 1 <= len(parts) <= 128:
        raise ValueError("Manual snapshot requires 1 to 128 layers")
    parts = sorted(parts, key=lambda item: item.get("draw_index", 0))
    if professional and len(edits) == len(parts) and set(states) == {p["name"] for p in parts}:
        # Go's ListLayers uses the saved edit list as final drawing order.
        order = {edit["name"]: index for index, edit in enumerate(edits)}
        parts.sort(key=lambda item: order[item["name"]])
    saved_states = []
    names, records, clean_guide = set(), [], []
    for index, part in enumerate(parts):
        name = part.get("name", "")
        if (not name or name in (".", "..") or name.casefold() in names
                or re.search(r'[<>:"/\\|?*\x00-\x1f]', name) or name.endswith((".", " "))):
            raise ValueError("Invalid or duplicate manual layer name")
        names.add(name.casefold())
        path = _owned(snapshot, name + ".png")
        if path.is_symlink():
            raise ValueError("Manual layer must be a regular file")
        with Image.open(path) as loaded:
            if loaded.size != original.size:
                raise ValueError("Manual PNG dimensions must match the source canvas")
            image = loaded.convert("RGBA")
        target = output / (name + ".png")
        image.save(target)
        alpha = np.asarray(image.getchannel("A"))
        bbox = image.getchannel("A").getbbox()
        state = states.get(name, {})
        prior = inherited.get(name, {}) if professional else {}
        opacity = state.get("opacity", prior.get("rest_opacity", 1.))
        if not isinstance(opacity, (int, float)) or not math.isfinite(opacity) or not 0 <= opacity <= 1:
            raise ValueError("Manual opacity must be finite and in 0..1")
        if professional:
            visible = state.get("visible", prior.get("visible", True))
            if type(visible) is not bool or isinstance(opacity, bool):
                raise ValueError("Manual layer visibility or opacity is invalid")
            saved_states.append({"name": name, "visible": visible, "opacity": opacity})
        record = {"name": name, "path": str(target), "z": index,
                  "pixel_count": int(np.count_nonzero(alpha)),
                  "bbox": [bbox[0], bbox[1], bbox[2]-1, bbox[3]-1] if bbox else [0, 0, 0, 0],
                  "status": "derived", "provenance": "manual_edit",
                  "rest_opacity": opacity if state.get("visible", True) else 0.,
                  "segmentation_evidence": {"scope": "unverified", "method": "manual_edit",
                                            "inherited_provenance": inherited.get(name, {}).get("provenance"),
                                            "note": "Saved user pixels require semantic and motion review"}}
        records.append(record)
        clean_guide.append({"name": name, "path": target.name, "draw_index": index,
                            "size": list(image.size), "pixel_count": record["pixel_count"]})
    manifest = build_manifest(records, source="manual_edit", canvas=original.size,
                              foreground=foreground_of(original),
                              warnings=["手工精修版本，部件语义、接缝和动作需要重新验收"])
    by_name = {record["name"]: record for record in records}
    for entry in manifest.layers:
        entry.z = by_name[entry.id]["z"]
        entry.depth = None
    manifest.order_source = "manual"
    manifest.quality_ready = False
    if professional:
        from core.production.studio_layers import write_workbench_manifest
        manifest_path = write_workbench_manifest(output, manifest.to_dict(), saved_states)
    else:
        manifest_path = write_manifest(str(output), manifest)
    _write(output / "layer_guide.json", {"layers": clean_guide, "manual": True, "note": guide.get("note", "")})
    _write(output / "joints.json", {})
    result = PSDCreator().create_psd(str(output), str(output / "character.psd"), manifest_path=manifest_path)
    if not result.get("success") or result.get("fallback"):
        raise ValueError("Manual PSD export failed: " + str(result.get("error", "unknown")))
    psd = PSDImage.open(output / "character.psd")
    actual = [item for item in psd.descendants() if not item.is_group()]
    if tuple(psd.size) != original.size or len(actual) != len(records):
        raise ValueError("Manual PSD readback mismatch")
    return {"manifest": _relative(root, output / "layer_manifest.json"),
            "graph": _relative(root, output / "semantic_graph.json"),
            "joints": _relative(root, output / "joints.json"),
            "psd": _relative(root, output / "character.psd"), "layer_count": len(records),
            "method": "manual_edit", "psd_readback": True, "rig_ready": manifest.rig_ready,
            **({"review_required": True, "lining_applied": "clothes_top_lining" in names,
                "completion_method_counts": {}}
               if professional else {}),
            "reported_quality_ready": False, "warnings": manifest.warnings}


def _rig(root, output, source, previous, tier):
    from PIL import Image
    from live2d_builder.pipeline import Live2DBuilder
    from core.character.semantic_graph import build_graph, link_rig, write_graph
    manifest_path = _previous(root, previous, "layers", "manifest")
    manifest = _read(manifest_path)
    layers = {}
    for item in manifest["layers"]:
        path = (manifest_path.parent / item["file"]).resolve()
        if not path.is_relative_to(manifest_path.parent):
            raise ValueError("A layer path escapes its directory")
        with Image.open(path) as image:
            layers[item["id"]] = image.convert("RGBA")
    # A stable internal name avoids invalid IDs and does not expose source paths.
    name = "Character"
    builder = Live2DBuilder(str(output), name)
    builder.build(layers, layer_opacity={item["id"]: item.get("rest_opacity", 1.0) if item.get("visible", True) else 0.
                                        for item in manifest["layers"]},
                  joints=_read(_previous(root, previous, "layers", "joints")),
                  layer_order=manifest["draw_order"] if manifest.get("order_source") in ("manual", "studio_52") else None)
    meta = _read(output / "build_meta.json")
    bindings = next(output.glob("*.bindings.json"))
    graph = link_rig(build_graph(manifest), _read(bindings))
    write_graph(output / "semantic_graph.json", graph)
    model = next(output.glob("*.model3.json"))
    return {"model3": _relative(root, model), "bindings": _relative(root, bindings),
            "metadata": _relative(root, output / "build_meta.json"),
            "graph": _relative(root, output / "semantic_graph.json"),
            "mesh_count": meta.get("mesh_count", 0), "runtime_ready": meta.get("runtime_ready") is True,
            "capabilities": graph["capabilities"]}


def gaze_directions(bindings):
    """Check exported XY grids in canvas coordinates, X varying fastest."""
    from statistics import fmean

    results = {}
    for mesh in bindings.get("meshes", []):
        forms = mesh.get("keyforms") or {}
        axes = forms.get("axes", [])
        if [axis[0] for axis in axes[:2]] != ["ParamEyeBallX", "ParamEyeBallY"]:
            continue
        xs, ys = (axis[1] for axis in axes[:2])
        plane = len(xs) * len(ys)
        frames = forms.get("vertices", [])
        size = len(mesh["vertices"])
        if (not size or size % 2 or len(frames) != math.prod(len(keys) for _, keys in axes)
                or any(len(frame) != size for frame in frames)
                or any(len(keys) < 2 or keys != sorted(set(keys)) for _, keys in axes)
                or not all(math.isfinite(v) for frame in frames for v in frame)):
            results[mesh["id"]] = {"passed": False, "error": "invalid_grid"}
            continue
        centers = [(fmean(frame[::2]), fmean(frame[1::2])) for frame in frames]
        width = len(xs)
        right = min(centers[i][0] - centers[i-1][0]
                    for i in range(len(frames)) if i % width)
        up = min(centers[i-width][1] - centers[i][1]
                 for i in range(width, len(frames)) if i % plane >= width)
        results[mesh["id"]] = {"passed": right > 0 and up > 0,
                               "min_right": right, "min_up": up}
    return results


def quality_report(manifest, meta, *, psd_readback=False, bindings=None):
    """Fail closed on known defects and preserve all unexecuted acceptance work."""
    checks, issues = [], []

    def check(name, passed, detail=None):
        checks.append({"id": name, "status": "passed" if passed else "failed", "detail": detail})
        if not passed:
            issues.append({"id": name, "severity": "blocker", "scope": "artifact", "detail": detail})

    if bindings is not None:
        gaze = gaze_directions(bindings)
        if gaze:
            check("gaze_directions", all(item["passed"] for item in gaze.values()), gaze)
    check("psd_readback", psd_readback)
    missing = manifest.get("missing_required") or []
    check("required_parts", not missing and manifest.get("rig_ready") is True,
          {"missing": missing, "source": manifest.get("source"), "rig_ready": manifest.get("rig_ready")})
    check("model_validation", meta.get("validation_valid") is True, meta.get("validation_errors") or [])
    check("mesh_coverage", meta.get("mesh_uncovered_pixels") == {} and meta.get("mesh_skipped_layers") == [],
          {"uncovered": meta.get("mesh_uncovered_pixels"), "skipped": meta.get("mesh_skipped_layers")})
    check("mesh_bindings", meta.get("unbound_mesh_layers") == [], meta.get("unbound_mesh_layers"))
    # A clean aggregate alone cannot establish that every source layer was measured.
    layers = manifest.get("layers") or []
    expected = {item["id"] for item in layers}
    quality = meta.get("mesh_quality") or {}
    check("mesh_inventory", bool(expected) and len(expected) == len(layers)
          and set(quality) == expected and meta.get("mesh_count") == len(expected),
          {"missing": sorted(expected - set(quality)), "extra": sorted(set(quality) - expected)})
    for name, fields in (
        ("mesh_topology", ("degenerate", "duplicate_triangles", "nonmanifold_edges", "uncovered_pixels")),
        ("mesh_weights", ("invalid_weights",)),
        ("mesh_uv", ("uv_out_of_range",)),
    ):
        failures = {}
        for part, metrics in quality.items():
            defects = {key: metrics.get(key) for key in fields if metrics.get(key) != 0}
            if defects:
                failures[part] = defects
        check(name, bool(quality) and not failures, failures)
    moc3 = meta.get("moc3") or {}
    check("core_consistency", moc3.get("official_core_consistent") is True)
    check("motion_playback", moc3.get("motion_verified") is True)
    check("physics_playback", moc3.get("physics_verified") is True)
    for item in manifest.get("layers") or []:
        flags = item.get("completion_semantic_flags") or []
        score = item.get("completion_content_score")
        if item.get("split_limited") or item.get("status") in ("manual_required", "missing"):
            issues.append({"id": "part_evidence", "severity": "review", "part": item["id"],
                           "detail": item.get("split_warnings") or [item.get("status")]})
        if item.get("completed_pixels", 0) and (flags or not isinstance(score, (float, int)) or score < .65):
            issues.append({"id": "completion_semantics", "severity": "review", "part": item["id"],
                           "detail": {"flags": flags, "content_score": score,
                                      "inferred_pixels": item.get("completed_pixels")}})
        evidence = item.get("segmentation_evidence") or {}
        if evidence.get("scope") in ("unsupported", "unverified"):
            issues.append({"id": "semantic_evidence", "severity": "review", "part": item["id"], "detail": evidence})
    if manifest.get("quality_ready") is not True:
        issues.append({"id": "layer_quality", "severity": "review", "detail": manifest.get("warnings") or []})
    return {"schema_version": "1.0", "state": "blocked" if any(i["severity"] == "blocker" for i in issues)
            else "review_required", "qualified": False, "checks": checks, "issues": issues,
            "actions": [{"id": name, "status": "not_run", "evidence": []} for name in ACTION_NAMES],
            "hosts": {"internal": "not_run", "cubism_core": "passed" if moc3.get("official_core_consistent") else "failed",
                      "cubism_editor": "not_run", "vtube_studio": "not_run"},
            "note": "Artifact checks do not establish visual quality. Review unresolved regions and the action matrix."}


def _validation(root, output, source, previous, tier):
    manifest = _read(_previous(root, previous, "layers", "manifest"))
    meta = _read(_previous(root, previous, "rig", "metadata"))
    bindings = (_read(_previous(root, previous, "rig", "bindings"))
                if previous["rig"].get("bindings") else None)
    report = quality_report(manifest, meta, bindings=bindings,
                            psd_readback=previous["layers"].get("psd_readback") is True)
    if tier != "fast" and (meta.get("moc3") or {}).get("official_core_consistent") is True:
        try:
            # Native GL can terminate a process that already ran image/rig stages.
            # Only accept a complete report from a clean interpreter.
            model = _previous(root, previous, "rig", "model3")
            destination = output / "actions"
            command = [sys.executable, "-B", "-m", "core.production.action_matrix",
                       str(model), str(destination), "--seconds",
                       "2.4" if tier == "professional" else "1.6"]
            if tier == "professional":
                command.append("--scan-parameters")
            child = subprocess.run(command, cwd=Path(__file__).resolve().parents[2],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                                   timeout=1200, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if child.returncode:
                raise RuntimeError(f"Native action verification exited with code {child.returncode}")
            actions = _read(destination / "action-report.json")
            if actions.get("state") not in ("failed", "review_required"):
                raise ValueError("Incomplete action report")
            scan = actions.get("parameter_scan")
            if tier == "professional" and not scan:
                raise ValueError("Missing professional parameter scan")
            if scan and (scan["unconfirmed_claims"] or scan["unstable_defaults"]):
                report["issues"].append({"id": "parameter_response", "severity": "blocker",
                                         "scope": "dynamic", "detail": scan})
            if tier == "professional":
                blink = scan.get("blink_gaze")
                if not blink or blink["missing"] or blink["review"]:
                    report["issues"].append({
                        "id": "blink_gaze_response", "severity": "review", "scope": "dynamic",
                        "detail": blink or {"reason": "not_measured"},
                    })
                poses = scan["pose_controls"]
                if poses["missing"] or poses["weak_controls"] or poses["unstable"]:
                    report["issues"].append({
                        "id": "facial_pose_response", "severity": "review", "scope": "dynamic",
                        "detail": {key: poses[key] for key in ("missing", "weak_controls", "unstable")},
                    })
            report["actions"] = actions["actions"]
            for action in report["actions"]:
                action["evidence"] = ["actions/" + name for name in action["evidence"]]
                if action["status"] == "failed":
                    report["issues"].append({"id": "action_playback", "severity": "blocker",
                        "scope": "dynamic", "part": action["id"], "detail": action.get("automatic_checks")})
            report["dynamic_execution"] = {key: value for key, value in actions.items() if key != "actions"}
            if actions["state"] == "failed":
                report["state"] = "blocked"
        except Exception as exc:
            report["state"] = "blocked"
            report["dynamic_execution"] = {"state": "failed", "error": str(exc)}
            report["issues"].append({"id": "dynamic_execution", "severity": "blocker",
                "scope": "dynamic", "detail": str(exc)})
    _write(output / "quality-report.json", report)
    return {"report": _relative(root, output / "quality-report.json"), "state": report["state"],
            "qualified": False, "issues": report["issues"], "checks": report["checks"]}


def _portable_json(value, roots, destination):
    """Relocate explicit local path values and omit workstation-only paths."""
    if isinstance(value, dict):
        return {key: _portable_json(child, roots, destination) for key, child in value.items()}
    if isinstance(value, list):
        return [_portable_json(child, roots, destination) for child in value]
    if isinstance(value, str) and (Path(value).is_absolute() or PureWindowsPath(value).is_absolute()):
        path = Path(value).resolve()
        for directory, prefix in roots:
            if path.is_relative_to(directory):
                archive_path = prefix + "/" + path.relative_to(directory).as_posix()
                return posixpath.relpath(archive_path, posixpath.dirname(destination) or ".")
        return "[local path omitted]"
    if isinstance(value, str):
        # Error messages and warning prose can embed a workstation path. They
        # are exported with the report, so sanitize these as well as path-only
        # fields while leaving relative SDK references and web URLs intact.
        for directory, _ in roots:
            for spelling in {str(directory), str(directory).replace("\\", "/"), str(directory).replace("/", "\\")}:
                value = value.replace(spelling, "[local directory]")
        value = re.sub(r'''(?i)(?<!\w)(?:[a-z]:[\\/]|\\\\)[^\r\n\t"'<>|]*''',
                       "[local path omitted]", value)
        value = re.sub(r'''(?<![:\w])/(?:Users|home|tmp|private|workspace|mnt)/[^\r\n\t"'<>|]*''',
                       "[local path omitted]", value)
    return value


def _delivery(root, output, source, previous, tier):
    manifest_path = _previous(root, previous, "layers", "manifest")
    model_path = _previous(root, previous, "rig", "model3")
    report = _previous(root, previous, "validation", "report")
    state = "blocked" if _read(report).get("state") == "blocked" else "review_required"
    target = output / "Character-candidate.zip"
    roots = ((manifest_path.parent, "layers"), (model_path.parent, "model"))
    actions = report.parent / "actions"
    if actions.is_symlink():
        raise ValueError("Action evidence must not be a symbolic link")
    if actions.is_dir():
        roots += ((actions, "actions"),)
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=3) as archive:
        for directory, prefix in roots:
            for path in sorted(directory.rglob("*")):
                if path.is_symlink():
                    raise ValueError("A production artifact must not be a symbolic link")
                if not path.is_file() or path.name in ("stage-result.json", "build_meta.json"):
                    continue
                destination = f"{prefix}/{path.relative_to(directory).as_posix()}"
                if path.suffix.lower() == ".json":
                    value = _portable_json(_read(path), roots, destination)
                    archive.writestr(destination, json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False))
                else:
                    archive.write(path, destination)
        archive.writestr("quality-report.json", json.dumps(_portable_json(_read(report), roots, "quality-report.json"),
                                                        ensure_ascii=False, indent=2, allow_nan=False))
        archive.writestr("README.txt", "Candidate model package. Review quality-report.json before delivery.\n"
                         "Cubism Editor and VTube Studio are separate acceptance targets.\n")
    with zipfile.ZipFile(target) as archive:
        damaged = archive.testzip()
        if damaged:
            raise ValueError("Delivery ZIP readback failed")
    return {"archive": _relative(root, target), "archive_sha256": sha256(target), "qualified": False,
            "state": state, "report": previous["validation"]["report"]}


_RUNNERS = dict(zip(STAGES, (_analysis, _layers, _rig, _validation, _delivery)))


def run_stage(params):
    stage = params.get("stage")
    tier = params.get("tier", "standard")
    if stage not in STAGES or tier not in TIERS:
        raise ValueError("Unknown production stage or quality tier")
    root = Path(params["job_root"]).resolve(strict=True)
    source = _owned(root, params["source"])
    output = _owned(root, params["output"], exists=False)
    if output.exists():
        raise ValueError("Production stage outputs are immutable. Use a new attempt directory.")
    output.mkdir(parents=True)
    started = time.perf_counter()
    cpu = time.process_time()
    if stage == "layers":
        if tier == "professional" and not params.get("manual_input"):
            # Match studio_segment_52's entry point before importing the segmentation package.
            from core.optional_runtime import activate
            activate("diffusion")
        from core.segment_engine.inference_guard import inference_slot
        with inference_slot(wait_seconds=90):
            if params.get("manual_input"):
                result = _manual_layers(root, output, params["manual_input"], params.get("previous") or {},
                                        professional=tier == "professional")
            else:
                result = _RUNNERS[stage](root, output, source, params.get("previous") or {}, tier)
    elif stage == "analysis" and tier == "professional" and params.get("manual_input"):
        result = _analysis(root, output, source, params.get("previous") or {}, tier,
                           manual_input=params["manual_input"])
    else:
        result = _RUNNERS[stage](root, output, source, params.get("previous") or {}, tier)
    artifacts = [{"path": _relative(root, path), "size": path.stat().st_size, "sha256": sha256(path)}
                 for path in sorted(output.rglob("*")) if path.is_file()]
    metrics = {"wall_seconds": round(time.perf_counter() - started, 6),
               "cpu_seconds": round(time.process_time() - cpu, 6), "api_cost": 0,
               "cost_basis": "local_only", "peak_memory_bytes": None}
    try:
        import psutil
        metrics["peak_memory_bytes"] = getattr(psutil.Process().memory_info(), "peak_wset", None)
    except (ImportError, OSError):
        pass
    envelope = {"schema_version": "1.0", "stage": stage, "data": result,
                "artifacts": artifacts, "metrics": metrics}
    _write(output / "stage-result.json", envelope)
    return envelope


if __name__ == "__main__":
    payload = _read(Path(sys.argv[1]))
    print(json.dumps(run_stage(payload), ensure_ascii=False, allow_nan=False))
