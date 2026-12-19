"""Offline layer-motion probe contracts and artifact readback."""
import importlib
import json
from pathlib import Path
import subprocess
import sys

import numpy as np
from PIL import Image
import pytest


def probe_module():
    try:
        return importlib.import_module("tools.layer_motion_probe")
    except ModuleNotFoundError as exc:
        if exc.name == "tools.layer_motion_probe":
            pytest.fail("layer_motion_probe CLI has not been implemented")
        raise


@pytest.fixture
def scene(tmp_path):
    layers = tmp_path / "layers"
    layers.mkdir()
    shape = (64, 80, 4)
    face = np.zeros(shape, dtype=np.uint8)
    face[15:50, 24:56] = (180, 120, 90, 255)
    hair = np.zeros(shape, dtype=np.uint8)
    hair[5:43, 10:24] = (30, 60, 140, 255)
    invisible = np.zeros(shape, dtype=np.uint8)
    invisible[52:58, 30:40] = (255, 0, 0, 255)
    arrays = {"face": face, "hair_front": hair, "tear_left": invisible}
    for name, array in arrays.items():
        Image.fromarray(array).save(layers / f"{name}.png")
    (layers / "layer_provenance.json").write_text(json.dumps({"layers": {
        name: {"origin": [0, 0], "bbox": [0, 0, 80, 64], "synthesized": False}
        for name in arrays
    }}))
    source = face.copy()
    source[hair[..., 3] > 0] = hair[hair[..., 3] > 0]
    source[60, 60] = (255, 255, 255, 255)  # An explicitly unclaimed source pixel.
    source[..., :3][source[..., 3] == 0] = 231
    source_path = tmp_path / "source.png"
    Image.fromarray(source).save(source_path)
    support = tmp_path / "support.png"
    Image.fromarray(face).save(support)
    return source_path, layers, support


def test_missing_reference_is_unverified_and_artifacts_read_back(scene, tmp_path):
    probe = probe_module()
    source, layers, _ = scene
    output = tmp_path / "out"
    report = probe.run_probe(source, layers, output)
    assert report["expected_support_pass"] is None
    assert all(p["uncovered_expected_px"] is None for p in report["poses"])
    assert report["is_cubism_core"] is False
    assert report["dynamic_outline_ground_truth"] is False
    assert report["reconstruction"]["unclaimed_source_px"] == 1
    assert report["reconstruction"]["evaluated_source_px"] == 1653
    assert report["reconstruction"]["max_error"] == 255
    assert report["reconstruction"]["mae"] == pytest.approx(255 / 1653)
    assert report["excluded_rest_layers"] == ["tear_left"]
    with Image.open(output / "rest.png") as rest:
        assert rest.size == (80, 64)
        assert rest.convert("RGBA").getpixel((32, 54))[3] == 0
    with Image.open(output / "motion.gif") as animation:
        assert animation.n_frames > 1
        for frame in range(animation.n_frames):
            animation.seek(frame)
            animation.load()
    assert json.loads((output / "motion.json").read_text()) == report


def test_overlapping_layers_use_source_over(scene, tmp_path):
    probe = probe_module()
    source, layers, _ = scene
    face = np.array(Image.open(layers / "face.png"))
    hair = np.array(Image.open(layers / "hair_front.png"))
    hair[20:30, 24:34] = (30, 60, 140, 255)
    Image.fromarray(hair).save(layers / "hair_front.png")
    report = probe.run_probe(source, layers, tmp_path / "out")
    with Image.open(tmp_path / "out" / "rest.png") as rest:
        assert rest.getpixel((28, 24)) == (30, 60, 140, 255)
    assert report["is_cubism_core"] is False


def test_real_deformer_changes_vertices_and_raster_pixels(scene, tmp_path, monkeypatch):
    probe = probe_module()
    from live2d_builder.exporter import moc3_pipeline
    roles, deform = moc3_pipeline.DEFORMER_PROFILES["hair_sway"]
    calls = []

    def traced(points, rect, mesh_rect, values, options):
        calls.append(values["swing"])
        return deform(points, rect, mesh_rect, values, options)

    monkeypatch.setitem(moc3_pipeline.DEFORMER_PROFILES, "hair_sway", (roles, traced))
    source, layers, _ = scene
    report = probe.run_probe(source, layers, tmp_path / "out")
    assert -1.0 in calls and 1.0 in calls and 0.0 in calls
    assert {p["parameter_value"] for p in report["poses"]} >= {-30, 0, 30}
    mesh = report["meshes"]["hair_front"]
    assert mesh["parameter_binding"]["id"] == "ParamHairSwing"
    assert mesh["parameter_binding"]["normalization"] == "value / 30.0"
    assert len(mesh["indices"]) > 6
    rest = np.asarray(mesh["vertices"])
    assert np.max(np.abs(rest - report["poses"][-1]["vertices"]["hair_front"])) > 0
    assert report["poses"][0]["changed_pixels_from_rest"] > 0
    assert report["poses"][-1]["changed_pixels_from_rest"] > 0
    assert next(p for p in report["poses"] if p["parameter_value"] == 0)["changed_pixels_from_rest"] == 0


def test_expected_support_ignores_blank_canvas_and_missing_pixel_is_counted(scene, tmp_path):
    probe = probe_module()
    source, layers, support = scene
    report = probe.run_probe(source, layers, tmp_path / "ok", support)
    assert report["expected_support_pass"] is True
    assert all(p["uncovered_expected_px"] == 0 for p in report["poses"])
    reference = np.asarray(Image.open(support)).copy()
    reference[61, 61] = (255, 255, 255, 255)
    Image.fromarray(reference).save(support)
    report = probe.run_probe(source, layers, tmp_path / "gap", support)
    assert report["expected_support_pass"] is False
    assert all(p["uncovered_expected_px"] == 1 for p in report["poses"])


@pytest.mark.parametrize("name", ["hair_front", "hair_bangs", "hair_front_left", "hair_front_right", "hair_bangs_left", "hair_bangs_right", "hair_front_L", "hair_bangs_R"])
def test_front_hair_variants_are_bound(scene, tmp_path, name):
    probe = probe_module()
    source, layers, _ = scene
    if name != "hair_front":
        (layers / "hair_front.png").rename(layers / f"{name}.png")
    provenance = json.loads((layers / "layer_provenance.json").read_text())
    provenance["layers"][name] = provenance["layers"].pop("hair_front")
    (layers / "layer_provenance.json").write_text(json.dumps(provenance))
    assert name in probe.run_probe(source, layers, tmp_path / "out")["meshes"]


def test_cli_and_size_validation(scene, tmp_path):
    probe = probe_module()
    source, layers, support = scene
    command = [sys.executable, str(Path(probe.__file__)), "--source", str(source),
               "--layers", str(layers), "--output", str(tmp_path / "cli"),
               "--expected-support", str(support)]
    result = subprocess.run(command, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert (tmp_path / "cli" / "motion.json").is_file()
    Image.new("RGBA", (3, 3)).save(support)
    with pytest.raises(ValueError, match="canvas"):
        probe.run_probe(source, layers, tmp_path / "bad", support)
