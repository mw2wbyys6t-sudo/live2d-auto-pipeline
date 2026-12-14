import numpy as np
import pytest
from PIL import Image

from core.segment_engine.amodal import AmodalCompleter
from core.segment_engine.composer import LayerComposer


@pytest.mark.parametrize("method", ["telea", "diffusion", "simple_fill"])
def test_completion_preserves_visible_rgba(method, monkeypatch, tmp_path):
    import core.segment_engine.amodal as module

    arr = np.zeros((32, 32, 4), dtype=np.uint8)
    arr[4:28, 4:16] = (40, 100, 180, 96)
    arr[4:28, 16:24] = (240, 20, 30, 255)
    visible = np.zeros((32, 32), dtype=bool)
    visible[4:28, 4:16] = True
    occluded = np.zeros_like(visible)
    occluded[4:28, 16:24] = True
    completer = AmodalCompleter(device="cpu")
    if method == "simple_fill":
        monkeypatch.setattr(module, "HAS_CV2", False)
    else:
        monkeypatch.setattr(completer, "LARGE_HOLE_PIXELS", 1 if method == "diffusion" else 10000)
    result = np.asarray(completer.complete(Image.fromarray(arr), visible, occluded))
    path = tmp_path / f"{method}.png"
    Image.fromarray(result).save(path)
    with Image.open(path) as image:
        reread = np.asarray(image.convert("RGBA"))
    assert completer.last_method == method
    np.testing.assert_array_equal(reread[visible], arr[visible])
    assert (reread[occluded, 3] == 255).all()
    assert not reread[~(visible | occluded), 3].any()
    assert reread[occluded, 0].max() < 100


def test_composer_preserves_soft_mask_when_completing(monkeypatch, tmp_path):
    import core.segment_engine.composer as module

    arr = np.zeros((32, 32, 4), dtype=np.uint8)
    arr[4:28, 4:16] = (40, 100, 180, 96)
    arr[4:28, 16:24] = (240, 20, 30, 255)
    arr[4:16, 4:16, 3] = 255
    visible = np.zeros((32, 32), dtype=np.float32)
    visible[4:28, 4:16] = 0.75
    front = np.zeros((32, 32), dtype=bool)
    front[4:28, 16:24] = True
    for name in ("split_limb_parts", "split_eye_parts", "split_hair_parts", "refine_parts"):
        if hasattr(module, name):
            monkeypatch.setattr(module, name, lambda masks, *args, **kwargs: (masks, []))
    monkeypatch.setattr(module, "split_garment_details", lambda masks, *args: (masks, []))
    composer = LayerComposer(device="cpu")
    monkeypatch.setattr(composer, "_stabilize_masks", lambda masks, shape: {k: v > 0 for k, v in masks.items()})
    monkeypatch.setattr(composer, "generate_occlusion_map", lambda masks: {"hair_back": {"occluded_by": ["clothes_top"]}})
    output = composer.compose({"hair_back": visible, "clothes_top": front}, Image.fromarray(arr), str(tmp_path))
    assert output["hair_back"]["completed"]
    expected = composer._extract_layer(arr, visible)
    with Image.open(output["hair_back"]["path"]) as image:
        result = np.asarray(image.convert("RGBA"))
    np.testing.assert_array_equal(result[visible > 0], expected[visible > 0])
