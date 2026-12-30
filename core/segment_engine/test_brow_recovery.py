"""Offline regressions for visible eyebrow recovery and the actual eye compositor."""
import json

import numpy as np
import pytest
from PIL import Image

from core.segment_engine.brow_recovery import recover_brow_masks

pytest.importorskip("cv2")


def _portrait():
    y, x = np.ogrid[:180, :240]
    face = ((x - 120) / 100)**2 + ((y - 95) / 82)**2 <= 1
    rgba = np.zeros((*face.shape, 4), np.uint8)
    rgba[face] = (250, 222, 210, 255)
    masks = {}
    strokes = []
    for cx, eye in ((80, "eyes_left"), (160, "eyes_right")):
        sclera = ((x - cx) / 19)**2 + ((y - 112) / 12)**2 <= 1
        rgba[sclera] = (255, 255, 255, 255)
        rgba[(x - cx)**2 + (y - 112)**2 <= 9**2] = (54, 92, 194, 255)
        stroke = (abs(x - cx) <= 15) & (y >= 74) & (y < 78)
        rgba[stroke] = (153, 162, 166, 255)
        # One brow lies on skin, the other is an isolated island mislabelled
        # as an eye, along with a skin-coloured edge.
        island = (abs(x - cx) <= 15) & (y >= 74) & (y < 79)
        masks[eye] = sclera | island if cx == 80 else sclera
        face &= ~masks[eye]
        strokes.append(stroke)
    masks["face"] = face
    masks["face_shadow"] = strokes[1].copy()
    return masks, rgba, strokes


@pytest.mark.parametrize("width,expected", [(12, False), (13, True)])
def test_raster_length_cutoff_uses_nearest_pixel(width, expected):
    # A gap of 87 puts the continuous threshold at 13.05 px. A 13 px stroke
    # must survive resampling, but a genuinely shorter one must not.
    y, x = np.ogrid[:180, :240]
    rgba = np.full((180, 240, 4), (250, 222, 210, 255), np.uint8)
    masks = {}
    for cx, eye in ((75, "eyes_left"), (162, "eyes_right")):
        masks[eye] = ((x - cx) / 19)**2 + ((y - 112) / 12)**2 <= 1
        rgba[74:78, cx - 6:cx - 6 + width] = (110, 80, 60, 255)
    masks["face"] = ~(masks["eyes_left"] | masks["eyes_right"])
    new, report = recover_brow_masks(masks, rgba)
    assert bool(report) is expected
    if expected:
        assert report["eye_gap"] == 87
        assert all(new[name].sum() == 4 * width for name in ("eyebrow_L", "eyebrow_R"))
    else:
        assert new is masks


def test_ownership_orientation_shadow_and_no_input_mutation():
    masks, rgba, (right, left) = _portrait()
    masks["eyebrows"] = np.zeros_like(right)
    masks["eyebrows"][77, 80] = True
    masks["eyebrows"][85, 150] = True
    masks["face"][85, 150] = False
    snapshots = {k: v.copy() for k, v in masks.items()}
    new, report = recover_brow_masks(masks, rgba)
    assert report["review_required"] and report["prior_pixels"] == 2
    assert report["shadow_pixels_removed"] == left.sum()
    assert report["returned_to_face"]["eyes_left"] == 31
    assert report["parts"]["eyebrow_R"]["from_eye_masks"] == right.sum()
    assert not report["parts"]["eyebrow_L"]["from_eye_masks"]
    assert new["face"][85, 150] and new["face"][78, 80]
    assert "eyebrows" not in new
    np.testing.assert_array_equal(new["eyebrow_R"], right)
    np.testing.assert_array_equal(new["eyebrow_L"], left)
    for name in ("face", "eyes_left", "eyes_right", "face_shadow"):
        assert not (new[name] & (right | left)).any()
    np.testing.assert_array_equal(np.logical_or.reduce(list(new.values())),
                                  np.logical_or.reduce(list(snapshots.values())))
    for k, saved in snapshots.items():
        np.testing.assert_array_equal(masks[k], saved)
    assert recover_brow_masks(new, rgba)[0] is new
    json.dumps(report)


@pytest.mark.parametrize("reason", [
    "one_visible", "occluded", "low_alpha", "existing_pair", "existing_single",
    "connected_lash", "competing_stroke", "soft_masks", "missing_eye", "bad_size",
])
def test_abstains_without_rewriting_source(reason):
    masks, rgba, (right, left) = _portrait()
    if reason == "one_visible":
        rgba[left, :3] = (250, 222, 210)
    elif reason == "occluded":
        masks["hair_front"] = left
    elif reason == "low_alpha":
        rgba[right, 3] = 180
    elif reason == "existing_pair":
        masks["eyebrows"] = right | left
    elif reason == "existing_single":
        masks["eyebrow_L"] = left
    elif reason == "connected_lash":
        masks["eyes_left"][78:104, 80] = True
    elif reason == "competing_stroke":
        rgba[86:89, 145:176, :3] = 90
    elif reason == "soft_masks":
        masks["eyes_left"] = masks["eyes_left"].astype(np.float32)
    elif reason == "missing_eye":
        del masks["eyes_left"]
    elif reason == "bad_size":
        masks["face"] = masks["face"][:-1]
    kept, report = recover_brow_masks(masks, rgba)
    assert kept is masks and report is None


def test_actual_composer_preserves_neutral_brows_and_separate_blink(tmp_path):
    from core.segment_engine.composer import LayerComposer

    masks, rgba, (right, left) = _portrait()
    parts, report = recover_brow_masks(masks, rgba)
    parts.pop("face_shadow")
    composer = LayerComposer(device="cpu")
    layers = composer.compose(parts, Image.fromarray(rgba), str(tmp_path),
                              completion_strategy="classical", orphan_assign=True,
                              recovered_brows=report)
    pair = right | left
    assert report["face_base"]["pixels"] == int(pair.sum())
    assert {"eyelid_left", "eyelid_right", "eyebrow_L", "eyebrow_R",
            "eyewhite_left", "eyewhite_right", "irides_left", "irides_right"} <= layers.keys()
    for name, layer in layers.items():
        with Image.open(layer["path"]) as img:
            pixels = np.asarray(img.convert("RGBA"))
        if name.startswith("eyebrow_"):
            keep = parts[name]
            np.testing.assert_array_equal(pixels[..., 3] > 0, keep)
            np.testing.assert_array_equal(pixels[keep], rgba[keep])
        elif name.startswith(("eye", "irides", "pupil")):
            assert not pixels[pair, 3].any()
            if name.startswith("eyelid_"):
                assert layer["rest_opacity"] == 0
                assert report["hidden_lids"][name]["covered_eye_pixels"] > 0
        elif name == "face":
            assert (pixels[pair] == (250, 222, 210, 255)).all()


def test_near_opaque_eye_takes_its_own_tone_and_preserves_shared_eye_cache(tmp_path):
    from core.segment_engine.composer import LayerComposer

    skin = [191, 121, 88]
    face = np.full((48, 64, 4), (*skin, 255), dtype=np.uint8)
    eye = np.zeros_like(face)
    eye[12:28, 15:45] = (55, 41, 39, 253)
    face[12:29, 15:45] = (235, 214, 204, 255)
    face[11, 15:45] = (12, 15, 18, 255)
    skin_mask = np.ones(face.shape[:2], bool)
    skin_mask[11:28, 15:45] = False
    layers = {}
    for name, arr in (("face", face), ("irides_left", eye)):
        path = tmp_path / (name + ".png")
        Image.fromarray(arr).save(path)
        layers[name] = {"path": str(path)}
    artist = LayerComposer(device="cpu")
    artist._eye_cache = {}
    args = ("eyelid_left", ["irides_left"], layers, *face.shape[:2])
    assert artist._synthesize_eyelid(*args) is None
    report = {"skin_rgb": skin}
    lid = artist._synthesize_eyelid(*args, brow_context=(skin_mask, report))
    assert artist._synthesize_eyelid(*args) is None
    assert (lid[12:28, 15:45, 3] == 255).all()
    assert (lid[12:15, 15:45, :3] == skin).all()
    assert (lid[28, 15:45] == (*skin, 255)).all()
    assert not lid[11, :, 3].any()
    assert not lid[29:, :, 3].any()
    stats = report["hidden_lids"]["eyelid_left"]
    assert stats["near_opaque_pixels"] == 480
    assert stats["corrected_skin_margin"] == 30


@pytest.mark.parametrize("mode,enabled", [
    ("fast", False), ("auto", False), ("professional", True), ("professional_lined", True),
])
def test_bridge_enables_only_professional_pair(mode, enabled, tmp_path, monkeypatch):
    from scripts import studio_segment_52 as bridge

    parts, rgba, _ = _portrait()
    source = tmp_path / "portrait.png"
    Image.fromarray(rgba).save(source)
    monkeypatch.setattr(bridge, "_ensure_transparent_foreground", lambda img: (img, 0))
    monkeypatch.setattr(bridge.SelfSplitSegmenter, "segment", lambda self, img: {})
    monkeypatch.setattr(bridge, "refine", lambda *args: ({}, {}))
    monkeypatch.setattr(bridge, "extract_standard_sublayers", lambda *args: (dict(parts), {}))

    class AtCompose(Exception):
        pass

    def inspect_call(self, **kwargs):
        assert ("recovered_brows" in kwargs) == enabled
        assert ("eyebrow_R" in kwargs["part_masks"]) == enabled
        assert ("eyebrow_L" in kwargs["part_masks"]) == enabled
        raise AtCompose()

    monkeypatch.setattr(bridge.LayerComposer, "compose", inspect_call)
    with pytest.raises(AtCompose):
        bridge._build_layers(source, tmp_path, 1024, mode, "classical")
