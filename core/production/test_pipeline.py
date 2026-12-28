import json
from pathlib import Path

import pytest
from PIL import Image

from core.production.pipeline import ACTION_NAMES, quality_report, run_stage, sha256


def healthy():
    return {"rig_ready": True, "quality_ready": True, "layers": [{"id": "face"}]}, {
        "mesh_count": 1, "mesh_quality": {"face": {"degenerate": 0, "duplicate_triangles": 0,
            "nonmanifold_edges": 0, "uncovered_pixels": 0, "invalid_weights": 0, "uv_out_of_range": 0}},
        "validation_valid": True, "mesh_uncovered_pixels": {}, "mesh_skipped_layers": [],
        "unbound_mesh_layers": [], "moc3": {"official_core_consistent": True,
        "motion_verified": True, "physics_verified": True}}


def test_artifact_success_does_not_invent_visual_or_host_acceptance():
    manifest, meta = healthy()
    report = quality_report(manifest, meta, psd_readback=True)
    assert report["state"] == "review_required"
    assert not report["qualified"]
    assert len(ACTION_NAMES) == len(report["actions"]) == 34
    assert all(action["status"] == "not_run" for action in report["actions"])
    assert report["hosts"]["cubism_editor"] == "not_run"
    assert report["hosts"]["vtube_studio"] == "not_run"
    assert all(check["status"] == "passed" for check in report["checks"])


def test_completion_flags_require_review_even_if_legacy_gate_is_green():
    manifest, meta = healthy()
    manifest["layers"] = [{"id": "hair_back", "completed_pixels": 1200,
                           "completion_content_score": .9,
                           "completion_semantic_flags": ["texture_flattened"]}]
    report = quality_report(manifest, meta, psd_readback=True)
    assert any(issue["id"] == "completion_semantics" for issue in report["issues"])
    assert not report["qualified"]


def test_missing_measurements_and_mesh_holes_block_delivery():
    manifest, meta = healthy()
    meta["mesh_uncovered_pixels"] = {"hand": 44}
    meta["moc3"].pop("motion_verified")
    report = quality_report(manifest, meta)
    assert report["state"] == "blocked"
    assert {i["id"] for i in report["issues"]} >= {"mesh_coverage", "motion_playback", "psd_readback"}


def test_analysis_preserves_source_and_commits_real_artifact_hashes(tmp_path):
    source = tmp_path / "input.png"
    Image.new("RGBA", (80, 120), (255, 100, 22, 200)).save(source)
    before = sha256(source)
    params = {"job_root": str(tmp_path), "source": "input.png", "output": "attempts/001-analysis",
              "stage": "analysis", "tier": "standard"}
    result = run_stage(params)
    assert sha256(source) == before
    assert result["data"]["width"] == 80
    assert result["metrics"]["api_cost"] == 0
    assert result["metrics"]["cost_basis"] == "local_only"
    for artifact in result["artifacts"]:
        assert sha256(tmp_path / artifact["path"]) == artifact["sha256"]
    assert json.loads((tmp_path / params["output"] / "stage-result.json").read_text("utf-8"))["stage"] == "analysis"
    with pytest.raises(ValueError, match="immutable"):
        run_stage(params)


@pytest.mark.parametrize("field,value", [("output", "../escape"), ("source", "../escape.png"),
                                         ("stage", "fake"), ("tier", "guaranteed")])
def test_invalid_stage_paths_and_modes_fail(tmp_path, field, value):
    Image.new("RGB", (64, 64)).save(tmp_path / "input.png")
    params = {"job_root": str(tmp_path), "source": "input.png", "output": "attempt",
              "stage": "analysis", "tier": "standard"}
    params[field] = value
    with pytest.raises(ValueError):
        run_stage(params)


def test_analysis_rejects_an_empty_transparent_canvas(tmp_path):
    Image.new("RGBA", (64, 96), (255, 0, 0, 0)).save(tmp_path / "input.png")
    with pytest.raises(ValueError, match="no visible foreground"):
        run_stage({"job_root": str(tmp_path), "source": "input.png", "output": "analysis",
                   "stage": "analysis"})


def test_empty_layer_result_fails_before_psd_and_preserves_diagnostic(tmp_path, monkeypatch):
    from core.segment_engine.semantic import SemanticSegmenter
    Image.new("RGBA", (64, 96), (255, 100, 22, 255)).save(tmp_path / "input.png")
    monkeypatch.setattr(SemanticSegmenter, "layer", lambda *args, **kwargs: {
        "success": False, "layers": [], "method": "portrait_schp_hybrid",
        "error": {"code": "no_exported_layers", "message": "No visible layers survived composition"}})
    with pytest.raises(ValueError, match="Layering failed.*no_exported_layers"):
        run_stage({"job_root": str(tmp_path), "source": "input.png", "output": "layers",
                   "stage": "layers", "previous": {"analysis": {"source": "input.png"}}})
    diagnostic = json.loads((tmp_path / "layers/layer_failure.json").read_text("utf-8"))
    assert diagnostic["stage"] == "layers"
    assert diagnostic["error"]["code"] == "no_exported_layers"
    assert not (tmp_path / "layers/character.psd").exists()


def test_manual_snapshot_preserves_pixels_order_opacity_and_psd(tmp_path):
    from psd_tools import PSDImage
    source = tmp_path / "input.png"
    Image.new("RGBA", (80, 120), (90, 30, 10, 255)).save(source)
    manual = tmp_path / "manual"
    manual.mkdir()
    original = Image.new("RGBA", (80, 120), (100, 40, 20, 180))
    for name in ("face", "neck"):
        original.save(manual / (name + ".png"))
    (manual / "layer_guide.json").write_text(json.dumps({"layers": [
        {"name": "face", "draw_index": 0}, {"name": "neck", "draw_index": 1}]}), "utf-8")
    (manual / "layer_edits.json").write_text(json.dumps({"layers": [
        {"name": "face", "opacity": .6, "visible": True},
        {"name": "neck", "opacity": 1., "visible": False}]}), "utf-8")
    result = run_stage({"stage": "layers", "job_root": str(tmp_path), "source": "input.png",
                        "output": "attempts/manual", "manual_input": "manual",
                        "previous": {"analysis": {"source": "input.png"}}})
    manifest = json.loads((tmp_path / result["data"]["manifest"]).read_text("utf-8"))
    assert result["data"]["method"] == "manual_edit"
    assert manifest["order_source"] == "manual"
    assert manifest["source"] == "manual_edit"
    assert manifest["draw_order"] == ["face", "neck"]
    assert not manifest["quality_ready"]
    psd = PSDImage.open(tmp_path / result["data"]["psd"])
    layers = {item.name: item for item in psd.descendants() if not item.is_group()}
    assert layers["face"].opacity == 153
    assert not layers["neck"].visible
    assert Image.open(tmp_path / "attempts/manual/face.png").tobytes() == original.tobytes()
    assert all(item["segmentation_evidence"]["scope"] == "unverified" for item in manifest["layers"])


def test_delivery_contains_portable_json_without_workstation_paths(tmp_path):
    import zipfile
    layers, model, validation = [tmp_path / name for name in ("layers", "model", "validation")]
    for directory in (layers, model, validation):
        directory.mkdir()
    Image.new("RGBA", (64, 64)).save(tmp_path / "input.png")
    (layers / "layer_manifest.json").write_text(json.dumps({"layers": []}), "utf-8")
    (layers / "layer_guide.json").write_text(json.dumps({"path": str(layers / "face.png"),
        "source_dir": str(tmp_path / "private-user-project"), "foreign_path": r"C:\Users\Alice\private.png",
        "relative": "masks/face.png", "warning": 'Could not load "C:\\Users\\Alice\\private\\model.onnx" during validation',
        "linux_warning": 'Could not load "/home/developer/private/model.onnx" during validation',
        "source_warning": 'Check "' + str(layers / "face.png") + '" for details',
        "url": "https://example.org/assets/model.model3.json"}), "utf-8")
    (model / "Character.model3.json").write_text(json.dumps({"FileReferences": {"Moc": "Character.moc3"}}), "utf-8")
    (model / "Character.moc3").write_bytes(b"test")
    (validation / "quality-report.json").write_text(json.dumps({"qualified": False, "state": "blocked"}), "utf-8")
    evidence = validation / "actions/blink_left"
    evidence.mkdir(parents=True)
    Image.new("RGB", (8, 8)).save(evidence / "contact.jpg")
    (evidence / "parameters-and-checks.json").write_text(json.dumps({
        "local": str(evidence / "contact.jpg"), "finite": True}), "utf-8")
    result = run_stage({"stage": "delivery", "source": "input.png", "job_root": str(tmp_path),
        "output": "delivery", "previous": {"layers": {"manifest": "layers/layer_manifest.json"},
        "rig": {"model3": "model/Character.model3.json"}, "validation": {"report": "validation/quality-report.json"}}})
    assert result["data"]["state"] == "blocked"
    with zipfile.ZipFile(tmp_path / result["data"]["archive"]) as archive:
        guide = json.loads(archive.read("layers/layer_guide.json"))
        assert guide["path"] == "face.png"
        assert guide["relative"] == "masks/face.png"
        assert guide["source_dir"] == guide["foreign_path"] == "[local path omitted]"
        assert guide["warning"] == guide["linux_warning"] == 'Could not load "[local path omitted]" during validation'
        assert "[local directory]" in guide["source_warning"]
        assert guide["url"] == "https://example.org/assets/model.model3.json"
        assert json.loads(archive.read("model/Character.model3.json"))["FileReferences"]["Moc"] == "Character.moc3"
        assert archive.read("actions/blink_left/contact.jpg") == (evidence / "contact.jpg").read_bytes()
        assert json.loads(archive.read("actions/blink_left/parameters-and-checks.json"))["local"] == "contact.jpg"


@pytest.mark.parametrize("key", ["mesh_uncovered_pixels", "mesh_skipped_layers",
                                 "unbound_mesh_layers", "mesh_quality", "mesh_count"])
def test_absent_mesh_evidence_blocks_review(key):
    manifest, meta = healthy()
    del meta[key]
    assert quality_report(manifest, meta, psd_readback=True)["state"] == "blocked"


def test_mesh_defects_identify_affected_layer():
    manifest, meta = healthy()
    meta["mesh_quality"]["face"].update(degenerate=2, invalid_weights=1)
    report = quality_report(manifest, meta, psd_readback=True)
    assert report["state"] == "blocked"
    assert {issue["id"] for issue in report["issues"]} == {"mesh_topology", "mesh_weights"}
    assert all("face" in issue["detail"] for issue in report["issues"])


def test_native_crash_blocks_delivery_without_killing_scheduler(tmp_path, monkeypatch):
    import subprocess

    manifest, meta = healthy()
    for name, content in [("manifest.json", manifest), ("metadata.json", meta),
                          ("model.model3.json", {})]:
        (tmp_path / name).write_text(json.dumps(content), encoding="utf-8")
    monkeypatch.setattr(subprocess, "run", lambda cmd, **kwargs: subprocess.CompletedProcess(cmd, -11))
    result = run_stage({"stage": "validation", "tier": "professional",
                        "source": "manifest.json", "job_root": str(tmp_path), "output": "validation",
                        "previous": {"layers": {"manifest": "manifest.json", "psd_readback": True},
                                     "rig": {"metadata": "metadata.json", "model3": "model.model3.json"}}})
    assert result["data"]["state"] == "blocked"
    assert result["data"]["issues"][0]["id"] == "dynamic_execution"
    assert "-11" in result["data"]["issues"][0]["detail"]


def test_source_highlights_ignore_transparency_and_detect_chunk_boundary():
    from core.production.pipeline import _source_highlight_rows
    image = Image.new("RGBA", (200, 240), (45, 60, 80, 255))
    image.paste((255, 255, 255, 255), (20, 131, 140, 132))
    image.paste((255, 255, 255, 0), (20, 45, 140, 46))
    image.paste((255, 255, 255, 255), (20, 70, 40, 71))
    result = _source_highlight_rows(image)
    assert result["rows"] == [{"y": 131, "pixels": 120, "x_min": 20, "x_max": 139}]


@pytest.mark.parametrize("defect", ["none", "reverse_y", "frozen_x", "corner", "missing", "nan"])
def test_exported_gaze_grid_direction(defect):
    keys = [-1, 0, 1]
    frames = [[x, -y, x + 1, -y] for y in keys for x in keys]
    if defect == "reverse_y":
        frames = frames[6:] + frames[3:6] + frames[:3]
    elif defect == "frozen_x":
        frames[1] = frames[0]
    elif defect == "corner":
        frames[-1] = frames[-4]
    elif defect == "missing":
        frames.pop()
    elif defect == "nan":
        frames[3][1] = float("nan")
    forms = {"axes": [["ParamEyeBallX", keys], ["ParamEyeBallY", keys]], "vertices": frames}
    bindings = {"meshes": [{"id": "iris", "vertices": frames[4], "keyforms": forms}]}
    report = quality_report(*healthy(), psd_readback=True, bindings=bindings)
    check = next(item for item in report["checks"] if item["id"] == "gaze_directions")
    assert check["detail"]["iris"]["passed"] == (defect == "none")
    assert any(item["id"] == "gaze_directions" and item["severity"] == "blocker"
               for item in report["issues"]) == (defect != "none")


def test_gaze_checks_each_blink_plane_separately():
    from core.production.pipeline import gaze_directions

    axes = [[name, [0, 1]] for name in ("ParamEyeBallX", "ParamEyeBallY", "ParamEyeLOpen")]
    frames = [[x, -y] for _ in range(2) for y in range(2) for x in range(2)]
    mesh = {"id": "iris", "vertices": [0, 0], "keyforms": {"axes": axes, "vertices": frames}}
    assert gaze_directions({"meshes": [mesh]})["iris"]["passed"]
    frames[-1] = frames[-3]
    assert not gaze_directions({"meshes": [mesh]})["iris"]["passed"]
