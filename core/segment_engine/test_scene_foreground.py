"""Local scene selection, cropped input evidence and garment ownership."""
import numpy as np
from PIL import Image
import pytest

from core.segment_engine import scene_foreground as sf


def _scene():
    y, x = np.mgrid[:140, :120]
    image = np.full((140, 120, 4), (30, 55, 62, 255), np.uint8)
    image[:, 70:, :3] = (150, 172, 157)
    true = (y >= 26) & (x < 39)
    image[true, :3] = (221, 196, 180)
    base = image.copy()
    base[..., 3] = 255*((true & (y < 60)) | ((x > 35) & (y > 44) & (y < 95)))
    return Image.fromarray(image), Image.fromarray(base), true


def test_opaque_scene_chooses_supported_mask_and_flags_real_clipping(monkeypatch):
    image, base, true = _scene()
    monkeypatch.setattr(sf, "_local_mask", lambda _: (true, "local.onnx"))
    result, info = sf.scene_foreground(image, base)
    assert info["method"] == "local_onnx"
    assert info["clipped_edges"] == ["bottom", "left"]
    assert info["review_required"] is True and "完整立绘" in info["reason"]
    alpha = np.asarray(result.getchannel("A"))
    np.testing.assert_array_equal(alpha > 0, true)
    np.testing.assert_array_equal(np.asarray(result)[..., :3], np.asarray(image)[..., :3])


@pytest.mark.parametrize("failure", ["missing", "unavailable", "empty", "wrong_subject"])
def test_bad_scene_models_keep_base_and_request_review(monkeypatch, failure):
    image, base, true = _scene()

    def fake(_):
        if failure == "missing":
            return None, ""
        if failure == "unavailable":
            raise RuntimeError("bad model")
        out = np.zeros_like(true)
        if failure == "wrong_subject":
            out[110:, 82:] = True
        return out, "candidate.onnx"

    monkeypatch.setattr(sf, "_local_mask", fake)
    result, info = sf.scene_foreground(image, base)
    assert info["method"] == "silhouette"
    assert info["review_required"] is True and info["reason"]
    assert info["decision"] == (failure if failure in {"missing", "unavailable"} else "uncertain")
    np.testing.assert_array_equal(result, base)


def test_alpha_and_flat_background_skip_model(monkeypatch):
    image, base, _ = _scene()
    monkeypatch.setattr(sf, "_local_mask", lambda _: pytest.fail("unexpected model inference"))
    result, info = sf.scene_foreground(base, base, transparent=True)
    assert result is base and info["method"] == "source_alpha"
    flat = Image.new("RGBA", image.size, (55, 55, 55, 255))
    result, info = sf.scene_foreground(flat, base)
    assert result is base and info["method"] == "silhouette"


def test_no_clipping_from_scattered_edge_specks():
    fg = np.zeros((360, 310), bool)
    fg[100:240, 50:245] = True
    fg[::3, 0] = True
    fg[-1, ::5] = True
    assert not sf._clipped_edges(fg)


def _truncated_coat():
    fg = np.zeros((250, 200), bool)
    fg[55:, 15:130] = True
    rgba = np.zeros((*fg.shape, 4), np.uint8)
    rgba[fg] = (50, 87, 81, 255)
    tail = np.zeros_like(fg)
    tail[195:, 103:130] = True
    shoe = np.zeros_like(fg)
    shoe[218:, 65:70] = True
    parts = {"tail": tail, "footwear": shoe, "clothes_bottom": fg & ~tail & ~shoe}
    return parts, rgba, {"clipped_edges": ["bottom"], "decision": "local_model"}


def test_single_coat_at_frame_bottom_does_not_generate_a_tail_or_feet():
    parts, rgba, info = _truncated_coat()
    original = parts["clothes_bottom"].copy()
    result = sf.recover_truncated_clothing(parts, rgba, info)
    np.testing.assert_array_equal(result["clothes_bottom"], rgba[..., 3] > 0)
    assert set(result) == {"clothes_bottom"}
    np.testing.assert_array_equal(parts["clothes_bottom"], original)
    assert info["garment_recovered_px"] == {"tail": 1485, "footwear": 160}


def test_real_tail_with_distinct_colour_or_split_outline_is_preserved():
    parts, rgba, info = _truncated_coat()
    rgba[parts["tail"], :3] = (210, 130, 50)
    result = sf.recover_truncated_clothing(parts, rgba, info)
    np.testing.assert_array_equal(result["tail"], parts["tail"])
    parts, rgba, info = _truncated_coat()
    rgba[200:, 98:103, 3] = 0
    parts["clothes_bottom"][200:, 98:103] = False
    assert sf.recover_truncated_clothing(parts, rgba, info) is parts
    parts, rgba, info = _truncated_coat()
    info["clipped_edges"] = []
    assert sf.recover_truncated_clothing(parts, rgba, info) is parts


def test_recover_touching_boot_with_support_excluding_detached_prop(monkeypatch):
    y,x = np.mgrid[:240,:180]
    actor = (y > 18) & (x >= 63) & (x < 113)
    prop = (x<32) & (y>196)
    rgba = np.full((240,180,4),(180,179,181,255),np.uint8)
    rgba[actor] = [54,65,81,255]
    rgba[prop] = [82,28,17,255]
    old = rgba.copy()
    old[...,3] = 255*(actor & (y<201))
    monkeypatch.setattr(sf, "_local_mask", lambda _: (actor|prop, "local.onnx"))
    result, evidence=sf.scene_foreground(Image.fromarray(rgba),Image.fromarray(old))
    np.testing.assert_array_equal(np.array(result)[...,3]>0, actor)
    assert evidence["boundary_recovery"]["restored"] == int((actor & (y>=201)).sum())
    assert evidence["clipped_edges"] == ["bottom"]
    assert evidence["boundary_recovery"]["detached"] == int(prop.sum())
    assert evidence["review_required"]


def test_isolated_bottom_blob_alone_is_not_a_torso_or_boot():
    y,x = np.mgrid[:210,:160]
    actor=(y>12)&(y<166)&(x>55)&(x<112)
    prop=(y>180)&(x<25)
    assert sf._margin_recovery(actor,actor|prop,{}) is None


def test_multiple_figures_requires_upper_and_lower_evidence():
    y,x=np.mgrid[:260,:240]
    pair=(abs(x-60)<36)|(abs(x-178)<35)
    legs=np.logical_or.reduce([abs(x-t)<15 for t in (36,84,153,204)])
    actors=((y<50)&pair)|((y>=50)&(y<150))|((y>=150)&legs)
    assert sf._multiple_figures(actors)
    assert not sf._multiple_figures(actors | (y<50))
    assert not sf._multiple_figures(actors & ((y<150)|(x<120)))

