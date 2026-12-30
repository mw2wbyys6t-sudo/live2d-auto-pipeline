"""Production adapter tests. Stub only the network output; PSD and garment processing are real."""
import json

from PIL import Image, ImageDraw
from psd_tools import PSDImage
import pytest

from core.production.pipeline import run_stage


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def request(root, **changes):
    return {"stage": "layers", "tier": "professional", "output": "attempt",
            "source": "input.png", "job_root": str(root),
            "previous": {"analysis": {"source": "input.png"}}, **changes}


def plate(root, size=(90, 108)):
    Image.new("RGBA", size, (180, 150, 120, 255)).save(root / "input.png")


def native_result(source, dest, *, with_belt=True, **kwargs):
    assert source.name == "input.png"
    assert kwargs == {"mode": "professional", "max_side": 1536, "completion": "auto"}
    names = [("clothes_top", (16, 12, 71, 73)), ("clothes_bottom", (10, 75, 77, 95)),
             ("mouth_cavity", (31, 4, 40, 8))]
    if with_belt:
        names.insert(1, ("waistband", (13, 62, 73, 76)))
    dest.mkdir()
    layers = []
    for name, rect in names:
        image = Image.new("RGBA", (90, 108))
        ImageDraw.Draw(image).rectangle(rect, fill=(48, 87, 162, 255))
        image.save(dest / (name + ".png"))
        item = {"file": name + ".png", "name": name, "visible": name != "mouth_cavity", "opacity": 255}
        if name == "mouth_cavity":
            item.update(mouth_fit="jaw_v1", synthesized=True, provenance="synthesized", status="derived")
        if name == "waistband":
            item.update(status="manual_required", provenance="unknown")
        if name == "clothes_top":
            item.update(completed=True, completed_pixels=8, completion_method="lama_onnx",
                        completion_evidence={"method": "lama_onnx", "semantic_flags": ["low_support"]},
                        completion_semantic_flags=["low_support"], review_required=True,
                        status="completed", provenance="amodal_completion")
        layers.append(item)
    doc = {"canvas": [90, 108], "model": "anime_body_52", "layers": layers,
           "parsing": {"engine": "anime_body_52", "requested_mode": "professional"},
           "completion_strategy_requested": "auto", "completion_method_counts": {"lama_onnx": 1},
           "generated_part_count": 0, "review_required": True}
    (dest / "layers.json").write_text(json.dumps(doc), encoding="utf8")
    (dest / "layer_provenance.json").write_text(json.dumps({
        "layers": {"clothes_bottom": {"pixel_evidence": {"copied_pixels": 9, "altered_pixels": 0}}}
    }), encoding="utf8")
    return {"layer_count": len(layers), "engine": doc["model"]}


def test_professional_lining_states_and_evidence(tmp_path, monkeypatch):
    plate(tmp_path)
    monkeypatch.setattr("scripts.studio_segment_52.run_segment_52", native_result)
    result = run_stage(request(tmp_path))
    data = result["data"]
    out = tmp_path / "attempt"
    assert data["method"] == "anime_body_52" and data["psd_readback"]
    assert data["layer_count"] == 5 and data["lining_applied"]
    assert data["completion_method_counts"] == {"lama_onnx": 1, "cloth_extension": 1}
    assert data["review_required"] and not data["reported_quality_ready"] and not data["rig_ready"]
    manifest = read(tmp_path / data["manifest"])
    assert manifest["order_source"] == "studio_52" and manifest["completion_lining"]["rest_composite_verified"]
    order = ["clothes_top_lining", "clothes_top", "waistband", "clothes_bottom", "mouth_cavity"]
    assert manifest["draw_order"] == order
    assert [x["name"] for x in read(out / "layer_guide.json")["layers"]] == order
    assert [x["name"] for x in read(out / "layers.json")["layers"]] == order
    assert read(out / "layer_edits.json")["layers"][-1] == {
        "name": "mouth_cavity", "visible": False, "opacity": 1.0}
    assert read(out / "layer_provenance.json")["pre_lining_geometry"]
    top = manifest["layers"][1]
    assert top["completion_evidence"]["method"] == "lama_onnx" and top["completed_pixels"] == 8
    assert manifest["layers"][2]["status"] == "manual_required"
    assert manifest["layers"][3]["provenance"] == "anime_body_52_hybrid_partition"
    assert manifest["layers"][3]["confidence"] is None
    assert manifest["layers"][-1]["mouth_fit"] == "jaw_v1"
    psd = PSDImage.open(out / "character.psd")
    leaves = [x for x in psd.descendants() if not x.is_group()]
    assert [x.name for x in leaves] == order
    assert not leaves[-1].visible and leaves[-1].opacity == 255
    assert all((tmp_path / item["path"]).is_file() for item in result["artifacts"])


def test_professional_retains_unlined_parts_without_belt(tmp_path, monkeypatch):
    plate(tmp_path)
    monkeypatch.setattr("scripts.studio_segment_52.run_segment_52",
                        lambda *a, **kw: native_result(*a, with_belt=False, **kw))
    data = run_stage(request(tmp_path))["data"]
    assert not data["lining_applied"] and data["layer_count"] == 3
    assert any("腰带" in w for w in data["warnings"])
    assert (tmp_path / data["psd"]).is_file()


@pytest.mark.parametrize("bad", ["missing", "fallback", "opacity", "mismatched_file"])
def test_professional_fails_closed(tmp_path, monkeypatch, bad):
    plate(tmp_path)

    def broken(source, dest, **kw):
        if bad == "missing":
            raise FileNotFoundError("missing checkpoint")
        result = native_result(source, dest, with_belt=False, **kw)
        doc = read(dest / "layers.json")
        if bad == "fallback":
            doc["parsing"].update(engine="self_split_52", fallback_reason="missing")
        elif bad == "opacity":
            doc["layers"][0]["opacity"] = 257
        else:
            doc["layers"][0]["file"] = "../input.png"
        (dest / "layers.json").write_text(json.dumps(doc), encoding="utf8")
        return result

    monkeypatch.setattr("scripts.studio_segment_52.run_segment_52", broken)
    with pytest.raises(RuntimeError, match="专业精修分层失败"):
        run_stage(request(tmp_path))
    out = tmp_path / "attempt"
    assert read(out / "layer_failure.json")["error"]["code"] == "professional_layers_failed"
    assert not (out / "stage-result.json").exists() and not (out / "character.psd").exists()


def test_professional_analysis_legacy_canvas_and_mismatch(tmp_path):
    plate(tmp_path, (1600, 640))
    original = (tmp_path / "input.png").read_bytes()
    assert run_stage(request(tmp_path, stage="analysis"))["data"]["work_canvas"] == [1536, 614]
    for tier in ("fast", "standard"):
        data = run_stage(request(tmp_path, stage="analysis", tier=tier, output=tier))["data"]
        assert (data["width"], data["height"]) == (1600, 640)
    manual = tmp_path / "manual"
    manual.mkdir()
    (manual / "layer_guide.json").write_text('{"layers":[{"name":"face"}]}', encoding="utf8")
    for i, size in enumerate([(1600, 640), (1536, 614), (1440, 614)]):
        Image.new("RGBA", size, (80, 120, 30, 255)).save(manual / "face.png")
        args = request(tmp_path, stage="analysis", output=f"analysis-{i}", manual_input="manual")
        if i == 2:
            with pytest.raises(ValueError, match="手工副本"):
                run_stage(args)
        else:
            data = run_stage(args)["data"]
            assert data["manual_canvas"] and tuple(data["work_canvas"]) == size
    assert (tmp_path / "input.png").read_bytes() == original


def test_professional_manual_reopen_keeps_opacity_visibility_and_edit_order(tmp_path, monkeypatch):
    plate(tmp_path)
    manual = tmp_path / "manual"
    manual.mkdir()
    states = [{"name": "face", "visible": False, "opacity": .65},
              {"name": "neck", "visible": True, "opacity": .5}]
    for state in states:
        Image.new("RGBA", (90, 108), (120, 100, 220, 255)).save(manual / (state["name"] + ".png"))
    (manual / "layer_guide.json").write_text(json.dumps({
        "layers": [{"name": "face", "draw_index": 1}, {"name": "neck", "draw_index": 0}]}), encoding="utf8")
    (manual / "layer_edits.json").write_text(json.dumps({"layers": states}), encoding="utf8")
    for previous, dest in (("manual", "first"), ("first", "second")):
        row = run_stage(request(tmp_path, manual_input=previous, output=dest))["data"]
        assert row["method"] == "manual_edit" and row["review_required"]
        assert not row["lining_applied"]
        assert read(tmp_path / dest / "layer_edits.json")["layers"] == states
        assert read(tmp_path / row["manifest"])["draw_order"] == ["face", "neck"]
        psd = PSDImage.open(tmp_path / row["psd"])
        actual = [(x.name, x.visible, x.opacity) for x in psd.descendants() if not x.is_group()]
        assert actual == [("face", False, 166), ("neck", True, 128)]

    # Capture the exact contract sent to the rig builder. The PSD retains the
    # user's edit opacity, but a hidden part must not appear in the rest pose.
    class Captured(Exception):
        pass

    def accept(self, layers, *, layer_opacity, layer_order, joints):
        assert list(layers) == layer_order == ["face", "neck"]
        assert layer_opacity == {"face": 0., "neck": .5}
        raise Captured

    monkeypatch.setattr("live2d_builder.pipeline.Live2DBuilder.build", accept)
    with pytest.raises(Captured):
        run_stage(request(tmp_path, stage="rig", output="rig", previous={"layers": row}))


def test_manual_checkpoint_reports_retained_lining_without_counting_a_new_fill(tmp_path):
    plate(tmp_path)
    manual = tmp_path / "manual"
    manual.mkdir()
    names = ["clothes_top_lining", "clothes_top"]
    for name in names:
        Image.new("RGBA", (90, 108), (40, 70, 80, 255)).save(manual / (name + ".png"))
    (manual / "layer_guide.json").write_text(json.dumps({
        "layers": [{"name": name, "draw_index": n} for n, name in enumerate(names)]}), encoding="utf8")
    row = run_stage(request(tmp_path, manual_input="manual", output="edited"))["data"]
    assert row["lining_applied"] is True
    assert row["completion_method_counts"] == {}
