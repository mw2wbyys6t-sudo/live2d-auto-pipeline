"""Automatic completion contracts. Injected generators do not prove model quality."""
import numpy as np
import pytest
from PIL import Image

from core.segment_engine.amodal import AmodalCompleter
from core.segment_engine.composer import LayerComposer
from core.segment_engine import sd15_inpaint


def source_parts():
    rgba = np.zeros((64, 64, 4), np.uint8)
    visible = np.zeros((64, 64), bool)
    visible[6:58, 6:30] = True
    hidden = np.zeros_like(visible)
    hidden[6:58, 30:42] = True
    rgba[visible] = [50, 100, 180, 191]
    rgba[hidden] = [250, 5, 9, 255]
    rgba[4:60, 43:60] = [220, 250, 10, 255]
    return rgba, visible, hidden


def install_generator(monkeypatch, *, fails=False, corrupts=False):
    calls = []
    def generate(layer, mask, **kwargs):
        calls.append((layer.copy(), mask.copy(), kwargs))
        if fails:
            raise RuntimeError("local diffusion model unavailable")
        output = layer.copy()
        output[mask] = [49, 99, 177, 255]
        if corrupts:
            output[0, 0] = [1, 2, 3, 255]
        return output, {"method": "sd15_inpaint", "seed": kwargs["seed"],
                        "safety_checked": True, "review_required": True, "device": "cpu"}
    monkeypatch.setattr(sd15_inpaint, "generate", generate)
    return calls


def test_automatic_generation_uses_only_this_parts_visible_context(monkeypatch):
    rgba, vis, occ = source_parts()
    original = rgba.copy()
    calls = install_generator(monkeypatch)
    completer = AmodalCompleter(device="cpu")
    output = np.asarray(completer.complete(Image.fromarray(rgba), vis, occ,
                                          part="hair_back", strategy="sd15"))
    layer, mask, options = calls[0]
    assert len(calls) == 1 and options == {"part": "hair_back", "seed": 19}
    np.testing.assert_array_equal(mask, occ)
    np.testing.assert_array_equal(layer[vis], rgba[vis])
    assert not layer[~vis].any()
    np.testing.assert_array_equal(output[vis], original[vis])
    np.testing.assert_array_equal(rgba, original)
    assert np.all(output[occ] == [49, 99, 177, 255])
    assert not output[~(vis | occ), 3].any()
    info = completer.last_completion_info
    assert info["method"] == "sd15_inpaint" and info["is_learned"]
    assert info["review_required"] and not info["method_prior_calibrated"]
    assert info["generation"]["safety_checked"] and info["fallback_reason"] == ""
    assert not info["correction"]
    assert completer.last_evidence["method"] == "sd15_inpaint"


@pytest.mark.parametrize("corrupts", [False, True])
def test_explicit_generation_failure_is_not_classical_success(monkeypatch, corrupts):
    rgba, vis, occ = source_parts()
    install_generator(monkeypatch, fails=not corrupts, corrupts=corrupts)
    completer = AmodalCompleter(device="cpu")
    with pytest.raises(RuntimeError):
        completer.complete(Image.fromarray(rgba), vis, occ, strategy="sd15")
    assert completer.last_evidence is None and completer.last_completion_info is None


@pytest.mark.parametrize("strategy", ["classical", "auto"])
def test_existing_defaults_never_invoke_diffusion(monkeypatch, strategy):
    rgba, vis, occ = source_parts()
    calls = install_generator(monkeypatch, fails=True)
    from core.segment_engine import neural
    monkeypatch.setattr(neural, "generate", lambda *args: None)
    completer = AmodalCompleter(device="cpu")
    completer.complete(Image.fromarray(rgba), vis, occ, strategy=strategy)
    assert not calls and completer.last_method != "sd15_inpaint"


def test_unknown_strategy_rejected_before_noop_or_output(tmp_path):
    rgba, vis, occ = source_parts()
    with pytest.raises(ValueError, match="Unknown completion"):
        AmodalCompleter(device="cpu").complete(Image.fromarray(rgba), vis, occ & False, strategy="typo")
    with pytest.raises(ValueError, match="Unknown completion"):
        LayerComposer(device="cpu").compose({}, Image.fromarray(rgba), str(tmp_path/"unused"),
                                            completion_strategy="typo")
    assert not (tmp_path/"unused").exists()


def test_composer_propagates_selected_generator_failure(monkeypatch, tmp_path):
    from core.segment_engine import composer as module
    rgba, vis, occ = source_parts()
    install_generator(monkeypatch, fails=True)
    for name in ("split_limb_parts", "split_eye_parts", "split_hair_parts", "refine_parts"):
        if hasattr(module, name):
            monkeypatch.setattr(module, name, lambda masks, *args, **kwargs: (masks, []))
    monkeypatch.setattr(module, "split_garment_details", lambda masks, *args: (masks, []))
    composer = LayerComposer(device="cpu")
    monkeypatch.setattr(composer, "_stabilize_masks", lambda masks, shape: masks)
    monkeypatch.setattr(composer, "generate_occlusion_map",
                        lambda masks: {"hair_back": {"occluded_by": ["clothes_top"]}})
    with pytest.raises(RuntimeError, match="hair_back 自动补画失败"):
        composer.compose({"hair_back": vis, "clothes_top": occ}, Image.fromarray(rgba),
                         str(tmp_path), completion_strategy="sd15")
    assert not (tmp_path/"layers.json").exists()
