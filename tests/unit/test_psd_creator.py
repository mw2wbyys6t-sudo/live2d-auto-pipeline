import json
import pytest

from PIL import Image
from psd_tools import PSDImage

from core.psd.creator import PSDCreator
from core.psd.validator import validate_psd_roundtrip


@pytest.mark.parametrize("draw_order", [["back", "front"], ["front", "back"]])
def test_manifest_group_composite_matches_draw_order_for_distinct_groups(tmp_path, draw_order):
    layers = tmp_path / "layers"
    layers.mkdir()
    Image.new("RGBA", (2, 2), (255, 0, 0, 255)).save(layers / "back.png")
    Image.new("RGBA", (2, 2), (0, 0, 255, 128)).save(layers / "front.png")
    manifest = {
        "canvas": {"width": 2, "height": 2},
        "groups": [
            {"id": "back_group", "psd_name": "back_group", "order": 1},
            {"id": "front_group", "psd_name": "front_group", "order": 2},
        ],
        "draw_order": draw_order,
        "layers": [
            {"id": "back", "file": "back.png", "group": "back_group", "visible": True},
            {"id": "front", "file": "front.png", "group": "front_group", "visible": True},
        ],
    }
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    output = tmp_path / "ordered.psd"

    result = PSDCreator().create_psd(str(layers), str(output), manifest_path=str(manifest_path))

    assert result["success"] is True
    actual = PSDImage.open(output).composite().convert("RGBA").getpixel((0, 0))
    if draw_order == ["back", "front"]:
        assert actual[2] > actual[0]
    else:
        assert actual == (255, 0, 0, 255)


def _manifest_layers(tmp_path):
    layers = tmp_path / "layers"
    layers.mkdir()
    back = Image.new("RGBA", (8, 8), (255, 0, 0, 0))
    back.putpixel((2, 3), (255, 0, 0, 255))
    front = Image.new("RGBA", (8, 8), (0, 0, 0, 0))
    front.putpixel((5, 4), (0, 0, 255, 128))
    back.save(layers / "back.png")
    front.save(layers / "front.png")
    manifest = {
        "canvas": {"width": 8, "height": 8},
        "groups": [
            {"id": "body", "name_zh": "身体", "psd_name": "body", "visible": True, "order": 1},
            {"id": "face", "name_zh": "面部", "psd_name": "face", "visible": False, "order": 2},
        ],
        "draw_order": ["back", "front"],
        "layers": [
            {"id": "back", "file": "back.png", "group": "body", "bbox": [2, 3, 2, 3], "visible": True},
            {"id": "front", "file": "front.png", "group": "face", "bbox": [5, 4, 5, 4], "visible": True},
        ],
    }
    path = tmp_path / "layer_manifest.json"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    return layers, path, manifest


def test_manifest_groups_are_saved_and_verified_from_real_psd(tmp_path):
    layers, manifest_path, manifest = _manifest_layers(tmp_path)
    output = tmp_path / "grouped.psd"

    result = PSDCreator().create_psd(str(layers), str(output), manifest_path=str(manifest_path))

    assert result["success"] is True
    assert result["fallback"] is False
    psd = PSDImage.open(output)
    assert psd.size == (8, 8)
    groups = {group.name: group for group in psd}
    assert set(groups) == {"body", "face"}
    assert groups["body"].visible is True
    assert groups["face"].visible is False
    assert [layer.name for layer in groups["body"]] == ["back"]
    assert [layer.name for layer in groups["face"]] == ["front"]
    checked = validate_psd_roundtrip(str(output), manifest,
                                     layer_files=[layers / "back.png", layers / "front.png"])
    assert checked["valid"] is True
    assert checked["errors"] == []


def test_png_fallback_cannot_report_psd_success(tmp_path, monkeypatch):
    layers = tmp_path / "layers"
    layers.mkdir()
    Image.new("RGBA", (4, 4), "red").save(layers / "layer_00.png")
    creator = PSDCreator()
    monkeypatch.setattr(creator, "_has_psd_tools", False)

    result = creator.create_psd(str(layers), str(tmp_path / "missing.psd"))

    assert result["success"] is False
    assert result["fallback"] is True
    assert not (tmp_path / "missing.psd").exists()


def test_manifest_rejects_unsupported_layer_features(tmp_path):
    layers, manifest_path, manifest = _manifest_layers(tmp_path)
    manifest["layers"][0]["blend_mode"] = "multiply"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    result = PSDCreator().create_psd(str(layers), str(tmp_path / "unsupported.psd"),
                                     manifest_path=str(manifest_path))

    assert result["success"] is False
    assert "unsupported" in result["error"].lower()
    assert not (tmp_path / "unsupported.psd").exists()


def test_manifest_preserves_unicode_semantic_names_with_ascii_psd_identifiers(tmp_path):
    layers, manifest_path, manifest = _manifest_layers(tmp_path)
    output = tmp_path / "unicode.psd"
    result = PSDCreator().create_psd(str(layers), str(output),
                                     manifest_path=str(manifest_path))

    assert result["success"] is True
    psd = PSDImage.open(output)
    assert psd[0].name == "body"
    assert manifest["groups"][0]["name_zh"] == "身体"
    checked = validate_psd_roundtrip(str(output), manifest,
                                     layer_files=[layers / "back.png", layers / "front.png"])
    assert checked["valid"] is True


def test_manifest_requires_ascii_psd_identifier_for_unicode_semantic_group(tmp_path):
    layers, manifest_path, manifest = _manifest_layers(tmp_path)
    manifest["groups"][0].pop("psd_name")
    manifest["groups"][0]["id"] = "身体"
    manifest["layers"][0]["group"] = "身体"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")

    result = PSDCreator().create_psd(str(layers), str(tmp_path / "invalid.psd"),
                                     manifest_path=str(manifest_path))

    assert result["success"] is False
    assert "psd_name" in result["error"]


def test_manifest_preserves_interleaved_semantic_groups_as_contiguous_runs(tmp_path):
    layers, manifest_path, manifest = _manifest_layers(tmp_path)
    Image.new("RGBA", (8, 8), (0, 255, 0, 255)).save(layers / "middle.png")
    manifest["groups"].append(
        {"id": "hair", "psd_name": "hair", "visible": True, "order": 3})
    manifest["layers"].append(
        {"id": "middle", "file": "middle.png", "group": "hair", "visible": True})
    manifest["layers"].append(
        {"id": "front_hair", "file": "front.png", "group": "body", "visible": True})
    manifest["draw_order"] = ["back", "front", "middle", "front_hair"]
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    result = PSDCreator().create_psd(
        str(layers), str(tmp_path / "interleaved.psd"), manifest_path=str(manifest_path))

    assert result["success"] is True
    psd = PSDImage.open(tmp_path / "interleaved.psd")
    assert [group.name for group in psd] == ["body", "face", "hair", "body"]
    assert [[layer.name for layer in group] for group in psd] == [
        ["back"], ["front"], ["middle"], ["front_hair"]]


def test_manifest_rejects_duplicate_draw_order_ids(tmp_path):
    layers, manifest_path, manifest = _manifest_layers(tmp_path)
    manifest["draw_order"] = ["back", "back"]
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    result = PSDCreator().create_psd(
        str(layers), str(tmp_path / "duplicate.psd"), manifest_path=str(manifest_path))

    assert result["success"] is False
    assert "unique and complete" in result["error"]
    assert not (tmp_path / "duplicate.psd").exists()


def test_unicode_semantic_group_name_can_use_ascii_id_as_psd_name(tmp_path):
    layers, manifest_path, manifest = _manifest_layers(tmp_path)
    manifest["groups"][0].pop("psd_name")
    manifest["groups"][0]["id"] = "body_group"
    manifest["groups"][0]["psd_name"] = "body_group"
    manifest["layers"][0]["group"] = "body_group"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")

    output = tmp_path / "ascii-named.psd"
    result = PSDCreator().create_psd(str(layers), str(output), manifest_path=str(manifest_path))

    assert result["success"] is True
    assert PSDImage.open(output)[0].name == "body_group"


def test_manifest_crop_origin_is_preserved_without_resampling(tmp_path):
    layers = tmp_path / "layers"
    layers.mkdir()
    cropped = Image.new("RGBA", (2, 1), (0, 0, 0, 0))
    cropped.putpixel((1, 0), (20, 40, 60, 255))
    cropped.save(layers / "arm.png")
    manifest = {
        "canvas": {"width": 8, "height": 8},
        "groups": [{"id": "body", "name_zh": "身体", "psd_name": "body", "order": 1}],
        "draw_order": ["arm_R"],
        "layers": [{
            "id": "arm_R", "file": "arm.png", "group": "body",
            "bbox": [6, 2, 6, 2], "origin": [5, 2], "visible": True,
        }],
    }
    manifest_path = tmp_path / "layer_manifest.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    result = PSDCreator().create_psd(
        str(layers), str(tmp_path / "cropped.psd"), manifest_path=str(manifest_path))

    assert result["success"] is True
    psd = PSDImage.open(tmp_path / "cropped.psd")
    layer = next(layer for group in psd if group.is_group() for layer in group)
    rgba = layer.topil().convert("RGBA")
    assert rgba.size == (8, 8)
    assert rgba.getpixel((6, 2)) == (20, 40, 60, 255)
    assert rgba.getpixel((1, 0))[3] == 0


def test_manifest_draw_order_uses_contiguous_group_runs_and_keeps_empty_groups(tmp_path):
    layers = tmp_path / "layers"
    layers.mkdir()
    for name, color in (("a", "red"), ("b", "blue"), ("c", "green")):
        Image.new("RGBA", (8, 8), color).save(layers / f"{name}.png")
    manifest = {
        "canvas": {"width": 8, "height": 8},
        "groups": [
            {"id": "alpha", "psd_name": "semantic", "order": 1},
            {"id": "beta", "psd_name": "other", "order": 2},
            {"id": "empty", "psd_name": "empty", "order": 3},
        ],
        "draw_order": ["a", "b", "c"],
        "layers": [
            {"id": "a", "file": "a.png", "group": "alpha", "visible": True},
            {"id": "b", "file": "b.png", "group": "beta", "visible": True},
            {"id": "c", "file": "c.png", "group": "alpha", "visible": True},
        ],
    }
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    output = tmp_path / "runs.psd"

    result = PSDCreator().create_psd(str(layers), str(output), manifest_path=str(manifest_path))

    assert result["success"] is True
    psd = PSDImage.open(output)
    assert [group.name for group in psd] == ["semantic", "other", "semantic", "empty"]
    assert [[layer.name for layer in group] for group in psd] == [["a"], ["b"], ["c"], []]
    checked = validate_psd_roundtrip(str(output), manifest,
                                     layer_files=[layers / "a.png", layers / "b.png", layers / "c.png"])
    assert checked == {"valid": True, "errors": []}


def test_manifest_draw_order_matches_psd_composite_occlusion(tmp_path):
    layers = tmp_path / "layers"
    layers.mkdir()
    Image.new("RGBA", (4, 4), (255, 0, 0, 255)).save(layers / "back.png")
    Image.new("RGBA", (4, 4), (0, 0, 255, 128)).save(layers / "front.png")
    manifest = {
        "canvas": {"width": 4, "height": 4},
        "groups": [
            {"id": "back_group", "psd_name": "back_group", "order": 1},
            {"id": "front_group", "psd_name": "front_group", "order": 2},
        ],
        "draw_order": ["back", "front"],
        "layers": [
            {"id": "back", "file": "back.png", "group": "back_group", "visible": True},
            {"id": "front", "file": "front.png", "group": "front_group", "visible": True},
        ],
    }
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    output = tmp_path / "occlusion.psd"

    result = PSDCreator().create_psd(str(layers), str(output), manifest_path=str(manifest_path))

    assert result["success"] is True
    composite = PSDImage.open(output).composite().convert("RGBA")
    red, green, blue, alpha = composite.getpixel((1, 1))
    assert blue > red
    assert green == 0
    assert alpha == 255


def test_manifest_draw_order_is_back_to_front_for_same_group(tmp_path):
    layers = tmp_path / "layers"
    layers.mkdir()
    Image.new("RGBA", (2, 2), (255, 0, 0, 255)).save(layers / "back.png")
    Image.new("RGBA", (2, 2), (0, 0, 255, 128)).save(layers / "front.png")
    manifest = {
        "canvas": {"width": 2, "height": 2},
        "groups": [{"id": "body", "psd_name": "body", "order": 1}],
        "draw_order": ["back", "front"],
        "layers": [
            {"id": "back", "file": "back.png", "group": "body", "visible": True},
            {"id": "front", "file": "front.png", "group": "body", "visible": True},
        ],
    }
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    output = tmp_path / "same-group.psd"

    result = PSDCreator().create_psd(str(layers), str(output), manifest_path=str(manifest_path))

    assert result["success"] is True
    actual = PSDImage.open(output).composite().convert("RGBA").getpixel((0, 0))
    assert actual[2] > actual[0]


def test_interleaved_group_runs_composite_in_manifest_draw_order(tmp_path):
    layers = tmp_path / "layers"
    layers.mkdir()
    colors = {
        "a": (255, 0, 0, 255),
        "b": (0, 255, 0, 128),
        "c": (0, 0, 255, 128),
    }
    for name, color in colors.items():
        Image.new("RGBA", (2, 2), color).save(layers / f"{name}.png")
    manifest = {
        "canvas": {"width": 2, "height": 2},
        "groups": [
            {"id": "first", "psd_name": "first", "order": 1},
            {"id": "second", "psd_name": "second", "order": 2},
        ],
        "draw_order": ["a", "b", "c"],
        "layers": [
            {"id": "a", "file": "a.png", "group": "first", "visible": True},
            {"id": "b", "file": "b.png", "group": "second", "visible": True},
            {"id": "c", "file": "c.png", "group": "first", "visible": True},
        ],
    }
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    output = tmp_path / "interleaved-composite.psd"
    expected = Image.new("RGBA", (2, 2), (0, 0, 0, 0))
    for name in manifest["draw_order"]:
        expected = Image.alpha_composite(expected, Image.open(layers / f"{name}.png").convert("RGBA"))

    result = PSDCreator().create_psd(str(layers), str(output), manifest_path=str(manifest_path))

    assert result["success"] is True
    actual = PSDImage.open(output).composite().convert("RGBA")
    assert actual.tobytes() == expected.tobytes()


def test_manifest_draw_order_matches_composite_for_same_group_reversed(tmp_path):
    layers = tmp_path / "layers"
    layers.mkdir()
    Image.new("RGBA", (2, 2), (255, 0, 0, 255)).save(layers / "back.png")
    Image.new("RGBA", (2, 2), (0, 0, 255, 128)).save(layers / "front.png")
    manifest = {
        "canvas": {"width": 2, "height": 2},
        "groups": [{"id": "body", "psd_name": "body", "order": 1}],
        "draw_order": ["front", "back"],
        "layers": [
            {"id": "back", "file": "back.png", "group": "body", "visible": True},
            {"id": "front", "file": "front.png", "group": "body", "visible": True},
        ],
    }
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    output = tmp_path / "same-group-reversed.psd"

    result = PSDCreator().create_psd(str(layers), str(output), manifest_path=str(manifest_path))

    assert result["success"] is True
    actual = PSDImage.open(output).composite().convert("RGBA").getpixel((0, 0))
    assert actual == (255, 0, 0, 255)
