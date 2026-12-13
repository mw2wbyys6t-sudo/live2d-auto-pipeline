import hashlib
from PIL import Image
from psd_tools import PSDImage

from core.psd.creator import PSDCreator


def test_edited_psd_roundtrip(tmp_path):
    layers = tmp_path / "layers"
    layers.mkdir()
    pixels = [(12, 34, 56, 0), (80, 90, 100, 128), (11, 22, 33, 255), (44, 55, 66, 200)]
    for name in ("back", "front"):
        image = Image.new("RGBA", (2, 2))
        image.putdata(pixels)
        image.save(layers / f"{name}.png")
    original = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in layers.glob("*.png")}
    output = tmp_path / "edited.psd"
    result = PSDCreator().create_psd(
        str(layers), str(output), canvas_size=(2, 2),
        layer_states=[{"name": "front", "visible": False, "opacity": 0.25},
                      {"name": "back", "visible": True, "opacity": 1.0}],
    )
    assert result["success"], result
    psd = PSDImage.open(output)
    assert psd.size == (2, 2)
    assert [layer.name for layer in psd] == ["front", "back"]
    assert [layer.visible for layer in psd] == [False, True]
    assert [layer.opacity for layer in psd] == [64, 255]
    for layer in psd:
        assert layer.topil().convert("RGBA").tobytes() == bytes(value for pixel in pixels for value in pixel)
    assert psd.composite().convert("RGBA").getpixel((0, 0))[3] == 0
    assert original == {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in layers.glob("*.png")}


def test_edited_psd_rejects_canvas_resampling(tmp_path):
    Image.new("RGBA", (2, 2), (5, 6, 7, 128)).save(tmp_path / "back.png")
    result = PSDCreator().create_psd(
        str(tmp_path), str(tmp_path / "edited.psd"), canvas_size=(3, 3),
        layer_states=[{"name": "back", "visible": True, "opacity": 1.0}],
    )
    assert not result["success"]
    assert "canvas" in result["error"]
