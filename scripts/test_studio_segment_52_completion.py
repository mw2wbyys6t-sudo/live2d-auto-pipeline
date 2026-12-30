"""Completion options and evidence propagation through the local Studio bridge."""
import json
from pathlib import Path

import numpy as np
from PIL import Image
import pytest

from scripts import studio_segment_52 as bridge


@pytest.fixture
def pipeline(monkeypatch, tmp_path):
    source = tmp_path / "portrait.png"
    Image.new("RGBA", (16, 16), (110, 140, 180, 255)).save(source)
    state = {"metadata": {"face": {}}, "calls": [], "error": None}

    class Segmenter:
        last_report = {"face_source": "fixture"}

        def segment(self, image):
            return {"face": np.ones((image.height, image.width), dtype=bool)}

    class Composer:
        def __init__(self, device):
            assert device == "cpu"

        def compose(self, **kwargs):
            state["calls"].append(kwargs)
            if state["error"]:
                raise state["error"]
            out = Path(kwargs["output_dir"])
            for name in state["metadata"]:
                Image.new("RGBA", (16, 16), (110, 140, 180, 255)).save(out / f"{name}.png")
            return state["metadata"]

        def reorder_layers(self, composed):
            return list(composed)

    monkeypatch.setattr(bridge, "SelfSplitSegmenter", Segmenter)
    monkeypatch.setattr(bridge, "LayerComposer", Composer)
    monkeypatch.setattr(bridge, "_ensure_transparent_foreground", lambda image: (image.convert("RGBA"), 0))
    monkeypatch.setattr(bridge, "refine", lambda rgba, masks, mode: (masks, {"engine": "fixture"}))
    monkeypatch.setattr(bridge, "sanitize_eye_midline", lambda masks: (masks, 0))
    monkeypatch.setattr(bridge, "sanitize_mouth_bounds", lambda masks: (masks, 0))
    monkeypatch.setattr(bridge, "extract_standard_sublayers", lambda masks, rgba: (masks, {}))
    monkeypatch.setattr(bridge, "build_standard_hierarchy_and_cdi3", lambda entries: (
        {"standard_profile": "fixture", "group_count": 1},
        {"ParameterGroups": [], "Parameters": []},
    ))
    monkeypatch.setattr(bridge, "write_standard_metadata",
                        lambda out, hierarchy, cdi: (out / "hierarchy.json", out / "cdi3.json"))
    monkeypatch.setattr(bridge, "write_commercial_runtime_pack", lambda *args, **kwargs: {})
    monkeypatch.setattr(bridge, "build_character_graph", lambda **kwargs: {"proportion_type": "fixture"})
    monkeypatch.setattr(bridge, "write_character_graph",
                        lambda path, value: path.write_text(json.dumps(value), encoding="utf8"))
    return source, tmp_path / "output", state


@pytest.mark.parametrize("completion", bridge.COMPLETION_STRATEGIES)
def test_pipeline_forwards_completion_to_composer(pipeline, completion):
    source, output, state = pipeline
    result = bridge.run_segment_52(source, output, mode="fast", completion=completion)
    assert state["calls"][0]["completion_strategy"] == completion
    assert state["calls"][0]["portrait_info"] == {"detail": "basic"}
    assert result["completion_strategy_requested"] == completion
    assert result["completion_method_counts"] == {}
    assert result["generated_part_count"] == 0
    assert result["review_required"] is False


def test_old_positional_signature_keeps_auto_default(pipeline):
    source, output, state = pipeline
    result = bridge.run_segment_52(source, output, 1536, "auto")
    assert state["calls"][0]["completion_strategy"] == "auto"
    assert state["calls"][0]["portrait_info"] is None
    assert result["completion_strategy_requested"] == "auto"


def test_incomplete_generation_never_replaces_previous_images(pipeline, monkeypatch):
    source, output, _ = pipeline
    output.mkdir()
    for name in ("face.png", "layers.json", "summary.json", "notes.txt"):
        (output / name).write_bytes(b"existing")

    def incomplete(image, folder, *args):
        (folder / "face.png").write_bytes(b"partial")
        (folder / "layers.json").write_bytes(b"partial")
        raise RuntimeError("candidate rejected")

    monkeypatch.setattr(bridge, "_build_layers", incomplete)
    with pytest.raises(RuntimeError, match="candidate rejected"):
        bridge.run_segment_52(source, output, completion="sd15_materials")
    assert {p.name: p.read_bytes() for p in output.iterdir()} == {
        name: b"existing" for name in ("face.png", "layers.json", "summary.json", "notes.txt")}


def test_success_references_final_directory_and_keeps_unrelated_files(pipeline):
    source, output, _ = pipeline
    output.mkdir()
    (output / "notes.txt").write_text("private", encoding="utf8")
    (output / "face.png").write_bytes(b"old")
    result = bridge.run_segment_52(source, output)
    assert Path(result["layers_json"]) == output / "layers.json"
    assert Path(result["character_graph_json"]).is_file()
    assert ".studio-" not in (output / "summary.json").read_text(encoding="utf8")
    assert (output / "notes.txt").read_text(encoding="utf8") == "private"
    assert not list(output.glob(".studio-*"))
    with Image.open(output / "face.png") as pic:
        assert pic.size == (16, 16)


def test_publish_failure_rolls_back_written_layers_and_both_manifests(pipeline, monkeypatch):
    source, output, _ = pipeline
    output.mkdir()
    originals = {"face.png": b"prior pixels", "layers.json": b"prior layers",
                 "summary.json": b"prior result"}
    for name, content in originals.items():
        (output / name).write_bytes(content)
    replace = Path.replace

    def locked(path, target):
        if path.parent.name.startswith(".studio-attempt-") and path.name == "summary.json":
            raise PermissionError("simulated locked output")
        return replace(path, target)

    monkeypatch.setattr(Path, "replace", locked)
    with pytest.raises(PermissionError):
        bridge.run_segment_52(source, output)
    assert {p.name: p.read_bytes() for p in output.iterdir()} == originals


def test_existing_input_in_output_directory_cannot_be_overwritten(pipeline):
    source, output, _ = pipeline
    output.mkdir()
    portrait = output / "face.png"
    portrait.write_bytes(source.read_bytes())
    with pytest.raises(ValueError, match="冲突"):
        bridge.run_segment_52(portrait, output)
    assert portrait.read_bytes() == source.read_bytes()
    assert not (output / "layers.json").exists()


def test_evidence_persisted_without_calling_geometry_diffusion(pipeline):
    source, output, state = pipeline
    info = {"method": "sd15_inpaint", "review_required": True,
            "generation": {"seed": 19, "outside_selection_unchanged": True}}
    evidence = {"method": "sd15_inpaint", "hole_pixels": 12, "content_score": 0.72,
                "semantic_flags": ["unverified_hidden_part"]}
    state["metadata"] = {
        "face": {"completed": True, "completed_pixels": 12,
                 "completion_method": "sd15_inpaint", "completion_info": info,
                 "completion_evidence": evidence, "completion_confidence": 0.0},
        "hair_front": {"completed": True, "completed_pixels": 4,
                       "completion_method": "lama_onnx", "completion_info": {"is_learned": True},
                       "completion_content_score": 0.8, "completion_hole_pixels": 4,
                       "completion_semantic_flags": []},
        "eyelid_left": {"synthesized": True},
        "neck": {"completion_rejected": "insufficient support", "status": "manual_required"},
        "clothes_top": {},
    }
    original = source.read_bytes()
    result = bridge.run_segment_52(source, output, completion="sd15")
    manifest = json.loads((output / "layers.json").read_text(encoding="utf8"))
    summary = json.loads((output / "summary.json").read_text(encoding="utf8"))
    assert summary == result
    for field in ("completion_strategy_requested", "completion_method_counts",
                  "generated_part_count", "review_required"):
        assert manifest[field] == result[field]
    assert result["completion_method_counts"] == {"lama_onnx": 1, "sd15_inpaint": 1}
    assert result["generated_part_count"] == 1
    assert result["review_required"] is True
    layers = {entry["name"]: entry for entry in manifest["layers"]}
    assert layers["face"]["completion_method"] == "sd15_inpaint"
    assert layers["face"]["completion_info"] == info
    assert layers["face"]["completion_evidence"] == evidence
    assert layers["face"]["completion_confidence"] == 0.0
    assert layers["face"]["completed_pixels"] == 12
    assert layers["hair_front"]["completion_evidence"] == {
        "method": "lama_onnx", "content_score": 0.8, "hole_pixels": 4, "semantic_flags": [],
    }
    assert layers["eyelid_left"]["synthesized"] is True
    assert layers["eyelid_left"]["completion_method"] is None
    assert layers["eyelid_left"]["visible"] is False
    assert layers["clothes_top"]["completion_info"] is None
    assert layers["clothes_top"]["completion_evidence"] is None
    assert layers["clothes_top"]["review_required"] is False
    assert layers["neck"]["completion_rejected"] == "insufficient support"
    assert layers["neck"]["review_required"] is True
    assert source.read_bytes() == original


@pytest.mark.parametrize("completion", [None, "", "unsupported"])
def test_unknown_strategy_rejected_before_opening_input(tmp_path, completion):
    output = tmp_path / "output"
    with pytest.raises(ValueError, match="Unknown completion strategy"):
        bridge.run_segment_52(tmp_path / "missing.png", output, completion=completion)
    assert not output.exists()


@pytest.mark.parametrize("completion", bridge.COMPLETION_STRATEGIES)
def test_cli_forwards_requested_strategy(monkeypatch, capsys, completion):
    calls = []

    def run(image, output, **kwargs):
        calls.append((image, output, kwargs))
        return {"forwarded": completion}

    monkeypatch.setattr(bridge, "run_segment_52", run)
    monkeypatch.setattr("sys.argv", ["studio_segment_52", "--image", "portrait.png",
                        "--output", "out", "--max-side", "960", "--mode", "professional",
                        "--completion", completion])
    assert bridge.main() == 0
    assert calls == [(Path("portrait.png"), Path("out"),
                      {"max_side": 960, "mode": "professional", "completion": completion})]
    assert json.loads(capsys.readouterr().out) == {"forwarded": completion}


def test_cli_omitted_completion_keeps_auto(monkeypatch, capsys):
    calls = []
    monkeypatch.setattr(bridge, "run_segment_52", lambda *args, **kwargs: calls.append(kwargs) or {})
    monkeypatch.setattr("sys.argv", ["studio_segment_52", "--image", "portrait.png", "--output", "out"])
    assert bridge.main() == 0
    assert calls[0]["completion"] == "auto"
    assert json.loads(capsys.readouterr().out) == {}


def test_cli_rejects_unknown_strategy(monkeypatch, capsys):
    monkeypatch.setattr(bridge, "run_segment_52", lambda *args, **kwargs: pytest.fail("must not run"))
    monkeypatch.setattr("sys.argv", ["studio_segment_52", "--image", "portrait.png",
                        "--output", "out", "--completion", "unsupported"])
    with pytest.raises(SystemExit) as error:
        bridge.main()
    assert error.value.code == 2
    assert "invalid choice" in capsys.readouterr().err


@pytest.mark.parametrize("completion", ["lama", "sd15"])
def test_explicit_model_failure_propagates_without_manifest(pipeline, completion):
    source, output, state = pipeline
    state["error"] = RuntimeError("required model unavailable")
    with pytest.raises(RuntimeError, match="required model unavailable"):
        bridge.run_segment_52(source, output, completion=completion)
    assert not (output / "layers.json").exists()
    assert not (output / "summary.json").exists()


@pytest.mark.parametrize("completion", ["lama", "sd15"])
def test_cli_model_failure_returns_nonzero_json_error(pipeline, monkeypatch, capsys, completion):
    source, output, state = pipeline
    state["error"] = RuntimeError("required model unavailable")
    monkeypatch.setattr("sys.argv", ["studio_segment_52", "--image", str(source),
                        "--output", str(output), "--completion", completion])
    assert bridge.main() == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert json.loads(captured.err) == {"error": "required model unavailable"}
    assert not (output / "summary.json").exists()


def test_unaccepted_generated_method_is_not_counted():
    entry = bridge._completion_metadata({
        "completed": False, "completion_method": "sd15_inpaint",
        "completion_info": {"review_required": True}, "completion_rejected": "rejected",
    })
    summary = bridge._completion_summary([entry], "sd15")
    assert summary["generated_part_count"] == 0
    assert summary["review_required"] is True


def test_actual_classical_composer_evidence_is_json_serializable(tmp_path):
    image = Image.new("RGBA", (120, 120), (200, 120, 60, 255))
    hair = np.zeros((120, 120), dtype=bool)
    hair[20:100, 20:100] = True
    face = np.zeros_like(hair)
    face[40:80, 40:80] = True
    composed = bridge.LayerComposer(device="cpu").compose(
        {"hair_back": hair, "face": face}, image, str(tmp_path),
        completion_strategy="classical",
    )
    entry = bridge._completion_metadata(composed["hair_back"])
    assert entry["completed"] is True
    assert entry["completion_method"] not in (None, "sd15_inpaint", "lama_onnx")
    assert entry["completion_info"]["filled_pixels"] > 0
    assert entry["completion_evidence"]["hole_pixels"] > 0
    restored = json.loads(json.dumps(entry))
    assert restored["completion_info"] == entry["completion_info"]
    assert restored["completion_evidence"] == entry["completion_evidence"]
    summary = bridge._completion_summary([entry], "classical")
    assert summary["completion_method_counts"] == {entry["completion_method"]: 1}
    assert summary["generated_part_count"] == 0
    assert summary["review_required"] is True
