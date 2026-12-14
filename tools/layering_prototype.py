#!/usr/bin/env python3
"""Five-step offline layering prototype. Explicit masks are manual/test inputs.

PNG and offline motion evidence do not establish model accuracy or host acceptance.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.custom_model import runner
from core.custom_model.manifest import TASK_SEGMENTATION, find_task, resolve_roots
from core.segment_engine.composer import LayerComposer


def _validate_maps(maps, shape, *, boolean):
    if not maps:
        raise ValueError("No part maps provided")
    for name, array in maps.items():
        if not name or name in (".", "..") or Path(name).name != name or "\\" in name:
            raise ValueError(f"Unsafe part name {name!r}")
        if array.shape != shape:
            raise ValueError(f"{name} mask/score shape {array.shape} != canvas {shape}")
        if array.dtype.kind == "f" and not np.isfinite(array).all():
            raise ValueError(f"{name} contains nonfinite values")
        if boolean and array.dtype != np.bool_:
            raise ValueError(f"{name} masks must be bool, got {array.dtype}")
        if not boolean and array.dtype.kind not in "fiu":
            raise ValueError(f"{name} scores must be numeric")


def run_prototype(source, output, masks=None, expected_support=None):
    source = Path(source).resolve()
    output = Path(output).resolve()
    if output.exists() and any(output.iterdir()):
        raise FileExistsError(f"Output must be empty to preserve existing artifacts: {output}")
    with Image.open(source) as opened:
        image = opened.convert("RGBA")
    shape = (image.height, image.width)
    model_name = None
    scores = None
    if masks is not None:
        with np.load(masks, allow_pickle=False) as archive:
            part_masks = {name: archive[name].copy() for name in archive.files}
        segmentation_source = "explicit_manual_or_test_masks"
        segmentation_limit = "Explicit bool masks, no AI inference performed or claimed."
    else:
        manifest = find_task(resolve_roots(str(ROOT)), TASK_SEGMENTATION)
        if manifest is None:
            raise FileNotFoundError("No custom segmentation model manifest/weights found")
        if not Path(manifest.model_path).is_file():
            raise FileNotFoundError(f"Missing segmentation weights: {manifest.model_path}")
        part_masks, scores = runner.run_segmentation_with_evidence(manifest, image)
        model_name = manifest.name
        segmentation_source = "custom_model_runner"
        segmentation_limit = "Model inference is not semantic accuracy or host validation. Raw scores are not necessarily probabilities."
    _validate_maps(part_masks, shape, boolean=True)
    if scores is not None:
        _validate_maps(scores, shape, boolean=False)
    if expected_support is not None:
        with Image.open(expected_support) as reference:
            if reference.size != image.size:
                raise ValueError("Expected static support must match source canvas")
    output.mkdir(parents=True, exist_ok=True)
    score_path = None
    if scores is not None:
        score_path = str(output / "scores.npz")
        np.savez(score_path, **scores)
    layers_dir = output / "layers"
    composer = LayerComposer()
    layers = composer.compose(part_masks, image, str(layers_dir),
                              orphan_assign=False, underlay=False)
    layers = composer.reorder_layers(layers)
    provenance_path = layers_dir / "layer_provenance.json"
    provenance = json.loads(provenance_path.read_text(encoding="utf-8"))
    # The offline probe performs both mesh construction/binding and rasterization.
    from tools.layer_motion_probe import run_probe
    motion = run_probe(source, layers_dir, output / "motion", expected_support)
    parts = {}
    for name, info in layers.items():
        parts[name] = dict(info)
        parts[name]["input_part"] = name in part_masks
        parts[name]["source_limitation"] = (
            "Input mask membership does not prove semantic pixel ownership."
            if name in part_masks else "Derived or synthesized by LayerComposer, not independently inferred.")
    missing = sorted(set(part_masks) - set(layers))
    steps = [
        {"step": 1, "name": "segmentation", "status": "C" if masks is not None else "B",
         "source": segmentation_source, "limitation": segmentation_limit,
         "model_name": model_name, "input_parts": list(part_masks), "scores": score_path},
        {"step": 2, "name": "split_parts", "status": "C" if missing or any(
            info.get("split_limited") for info in layers.values()) else "B",
         "source": "LayerComposer.compose", "model_name": None,
         "limitation": "Existing geometric splits and synthesized expression parts require semantic review.",
         "actual_parts": list(layers), "input_parts_absent_in_output": missing},
        {"step": 3, "name": "completion", "status": "C" if any(
            info.get("completion_rejected") for info in layers.values()) else "B",
         "source": "LayerComposer.compose / reorder_layers", "model_name": None,
         "limitation": "Heuristic completion is inferred imagery, not recovered hidden ground truth. Underlay and orphan assignment disabled.",
         "parts": {name: {key: info.get(key) for key in (
             "completed", "completed_pixels", "completion_method", "completion_confidence",
             "completion_rejected", "split_limited", "split_warnings")}
                   for name, info in layers.items()}},
        {"step": 4, "name": "mesh_binding", "status": "C",
         "source": "tools.layer_motion_probe.run_probe", "model_name": None,
         "limitation": "Offline regular triangle meshes and hair_sway binding only, no Cubism Core or host validation.",
         "evidence": str(output / "motion" / "motion.json"), "mesh_parts": list(motion["meshes"])},
        {"step": 5, "name": "motion_probe", "status": "C",
         "source": "tools.layer_motion_probe.run_probe", "model_name": None,
         "limitation": "Offline triangle rasterization. Reference support covers static face/clothing only, no dynamic silhouette ground truth or host validation.",
         "evidence": str(output / "motion" / "motion.json"),
         "expected_support_pass": motion["expected_support_pass"],
         "reconstruction": motion["reconstruction"]},
    ]
    report = {"schema_version": 1, "source": str(source),
              "canvas_size": list(image.size), "model_name": model_name,
              "segmentation_source": segmentation_source,
              "input_masks": None if masks is None else str(Path(masks).resolve()),
              "scores": score_path, "scores_meaning": "Raw model scores, no probability calibration claimed",
              "status": "C", "status_legend": {"A": "Implemented and verified in stated scope",
                  "B": "Implemented, full verification pending", "C": "Partial or known limitations",
                  "D": "Not implemented"},
              "is_host_validation": False, "underlay": False, "orphan_assign": False,
              "psd_written": False, "pixel_evidence": str(provenance_path),
              "pixel_summary": provenance["pixel_evidence"],
              "parts": parts, "layer_order": list(layers), "steps": steps}
    (output / "prototype.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--masks", type=Path,
                        help="Explicit manual/test bool part masks in NPZ, bypasses AI inference")
    parser.add_argument("--expected-support", type=Path,
                        help="Static face/clothing alpha reference only")
    args = parser.parse_args(argv)
    run_prototype(args.source, args.output, args.masks, args.expected_support)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
