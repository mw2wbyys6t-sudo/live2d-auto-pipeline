"""Machine-checkable regression examples for segmentation and rig diagnostics."""

import json

import pytest
from PIL import Image, ImageDraw

from scripts.studio_build_deploy import audit_binding_coverage, run_layer_qa


def test_peel_checks_left_shift_and_ignores_unlisted_or_invisible_layers(tmp_path):
    entries = []
    for name, right, opacity in [
        ("hair_front", 19, 255), ("face", 14, 255),
        ("tear_left", 19, 0), ("ear_right", 14, 255),
    ]:
        layer = Image.new("RGBA", (30, 20))
        ImageDraw.Draw(layer).rectangle((0, 0, right, 19), fill="orange")
        layer.save(tmp_path / f"{name}.png")
        entries.append({"name": name, "opacity": opacity})
    Image.new("RGBA", (30, 20), "green").save(tmp_path / "stale.png")
    (tmp_path / "layers.json").write_text(json.dumps({"layers": entries}), encoding="utf8")
    qa = run_layer_qa(tmp_path, peel_shift_px=5)
    assert qa["layer_count"] == 4 and qa["visible_layer_count"] == 3
    assert qa["hidden_parts"] == ["ear_right"]
    assert qa["peel_test_exposed_hole_ratio"] == 0.0
    assert qa["peel_test_left_exposed_hole_ratio"] == .25
    assert qa["peel_test_max_exposed_hole_ratio"] == .25
    assert not qa["peel_test_passed"]
    with pytest.raises(ValueError):
        run_layer_qa(tmp_path, peel_shift_px=0)


def test_blank_layers_cannot_pass_contract(tmp_path):
    for name in ("hair_front", "face", "clothes_top", "neck"):
        Image.new("RGBA", (10, 10)).save(tmp_path / f"{name}.png")
    qa = run_layer_qa(tmp_path)
    assert qa["visible_layer_count"] == 0
    assert not qa["contract_passed"]


def test_binding_coverage_rejects_cycles_bad_weights_and_static_deformers(tmp_path):
    path = tmp_path / "sample.bindings.json"
    assert not audit_binding_coverage(path)["available"]
    mesh = {
        "id": "face", "vertices": [0, 0, 0, 10, 10, 10], "deformer": "HeadRig",
        "skinning": {"bone_names": ["root"], "weights": [[1], [1], [1]]},
    }
    head = {"id": "HeadRig", "axes": [["AngleX", [-1, 1]]], "grids": [[1], [2]]}
    data = {"deformers": [head], "parameters": [{"id": "AngleX"}], "meshes": [mesh]}

    def check():
        path.write_text(json.dumps(data), encoding="utf8")
        return audit_binding_coverage(path)

    qa = check()
    assert not qa["full_body"] and not qa["faults"] and qa["weighted_vertex_count"] == 3
    assert "face" not in qa["missing_or_inactive"] and "boot_R" in qa["missing_or_inactive"]
    head["parent"] = "HeadRig"
    head["grids"] = [[1], [1]]
    mesh["skinning"]["weights"][0] = [.3]
    qa = check()
    assert {entry["reason"] for entry in qa["faults"]} == {
        "broken_chain", "inactive_deformer", "vertex_weights",
    }
    assert qa["weighted_vertex_count"] == 0 and "face" in qa["missing_or_inactive"]


def test_stored_input_is_the_reference_and_not_the_hidden_stack(tmp_path):
    layers = []
    for name, color in (("hair_front", "blue"), ("hidden", "green")):
        Image.new("RGBA", (24, 20), color).save(tmp_path / f"{name}.png")
        layers.append({"name": name, "visible": name != "hidden"})
    meta = {"layers": layers, "foreground": {"qa_reference": "source_alpha"}}
    (tmp_path / "layers.json").write_text(json.dumps(meta), encoding="utf8")
    with pytest.raises(ValueError, match="拆分参考图"):
        run_layer_qa(tmp_path)
    review = tmp_path / "review"
    review.mkdir()
    source = review / "portrait.png"
    Image.new("RGBA", (24, 19), "red").save(source)
    with pytest.raises(ValueError, match="尺寸"):
        run_layer_qa(tmp_path)
    Image.new("RGBA", (24, 20), "red").save(source)
    qa = run_layer_qa(tmp_path)
    assert qa["coverage_reference"] == "source_alpha"
    assert qa["recompose_psnr_db"] == run_layer_qa(tmp_path, source)["recompose_psnr_db"]
    assert 0 < qa["recompose_psnr_db"] < 3
    meta["foreground"]["qa_reference"] = "estimated_input_silhouette"
    (tmp_path / "layers.json").write_text(json.dumps(meta), encoding="utf8")
    assert run_layer_qa(tmp_path)["coverage_reference"] == "estimated_input_silhouette"

