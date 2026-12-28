"""Visibility regression tests. No model file or reference character required."""
import cv2
import numpy as np
import pytest

from core.segment_engine import visible_refinement as vr
from core.segment_engine.compact_features import resolve_head


def _silhouette():
    image = np.zeros((210, 164, 4), dtype=np.uint8)
    cv2.ellipse(image, (82, 57), (54, 43), 0, 0, 360, (53, 166, 137, 255), -1)
    for x in (64, 101):
        cv2.circle(image, (x, 67), 8, (253, 193, 15, 255), -1)
    image[97:130, 23:141] = [32, 52, 134, 255]
    image[105:152, 58:107] = [32, 52, 134, 255]
    image[143:152, 58:107] = [61, 75, 96, 255]
    for x in (23, 116):
        image[123:159, x:x+25] = [56, 139, 181, 255]
        image[148:155, x:x+25] = 0
        image[146:159, x+5:x+20] = [47, 170, 129, 255]
        image[156:169, x:x+25] = [47, 170, 129, 255]
    for x in (58, 87):
        image[152:193, x:x+20] = [77, 115, 161, 255]
        image[183:193, x:x+20] = [42, 61, 81, 255]
    return image, image[..., 3] > 10


def test_anatomy_uses_actual_gaps_and_rejects_closed_silhouette():
    image, fg = _silhouette()
    original = fg.copy()
    parts, info = vr.refine({"legs": fg}, image, fg, None)
    assert "bilateral_branches" in info
    assert "compact_head" in info
    assert np.array_equal(original, fg)
    assert np.array_equal(np.sum(list(parts.values()), axis=0), fg.astype(int))
    assert {"arms", "legs", "hands", "footwear", "clothes_bottom", "clothes_top", "face"} <= parts.keys()
    assert parts["irides_left"][67, 64] and parts["irides_right"][67, 101]
    assert not parts["legs"][:152].any()
    assert "mouth" not in parts
    closed = fg.copy()
    closed[152:193, 78:87] = True
    assert vr._bilateral_branches(closed) is None


def test_single_aperture_does_not_grow_human_features():
    image, fg = _silhouette()
    image[54:80, 50:115] = [53, 166, 137, 255]
    cv2.circle(image, (82, 67), 12, (255, 210, 0, 255), -1)
    assert resolve_head(image, fg, 82, 97) is None
    cv2.circle(image, (82, 67), 5, (255,255,255,255), -1)
    parts, info = vr.refine({"hair_front": fg, "mouth": fg}, image, fg, None)
    assert info["compact_head"]["needs_review"]
    assert "irides_center" in parts
    assert parts["irides_center"][67, 82] and not parts["face"][67, 82]
    assert not set(parts) & {"mouth", "nose", "eyes_left", "hair_front", "hair_back"}
    from core.segment_engine.layer_manifest import resolve_part
    assert resolve_part("irides_center") == ("eye_iris", "eye_iris", None)


def test_propagation_does_not_cross_a_gap_or_grow_fine_ink():
    fg = np.ones((15, 12), dtype=bool)
    fg[:, 7] = False
    image = np.zeros((*fg.shape, 4), np.uint8)
    skin, iris = np.zeros_like(fg), np.zeros_like(fg)
    skin[:, 0] = True
    iris[:, -2] = True
    recovered, info = vr.refine({"face": skin, "irides_right": iris}, image, fg, None)
    assert info["propagated"] > 0 and info["unowned_after"] > 0
    assert info["propagated_by_layer"] == {"face": info["propagated"]}
    assert np.array_equal(iris, recovered["irides_right"])
    assert not recovered["face"][:, 7:].any()
    assert skin.sum() == 15


def test_overlaps_resolved_prior_to_amodal_completion():
    fg = np.ones((32, 32), bool)
    nose = np.zeros_like(fg)
    nose[10, 10] = True
    parts = {"face": fg, "nose": nose}
    out, info = vr.refine(parts, np.zeros((*fg.shape, 4), np.uint8), fg, None)
    assert info["visibility_conflicts_resolved"] == 1
    assert out["nose"][10,10] and not out["face"][10,10]
    assert parts["face"].all()


def test_prompt_budget_skip_and_unavailable_are_explicit(monkeypatch):
    fg = np.ones((50, 40), dtype=bool)
    rgba = np.zeros((*fg.shape, 4), np.uint8)
    seen = fg.copy()
    seen[:, 20:] = False
    def absent(*_):
        raise FileNotFoundError("SAM unavailable")
    monkeypatch.setattr(vr, "_LocalPrompts", absent)
    raster = np.zeros_like(fg, dtype=np.uint8), np.ones_like(fg, dtype=float)
    _, info = vr.refine({"clothes_top": seen}, rgba, fg, raster, allow_prompts=False)
    assert "prompted" not in info
    _, info = vr.refine({"clothes_top": seen}, rgba, fg, raster)
    assert info["prompted"]["state"] == "unavailable"
    with pytest.raises(ValueError, match="aligned"):
        vr.refine({"clothes_top": seen[:-1]}, rgba, fg, raster)


def test_reject_mismatched_arm_seed_even_with_high_model_score(monkeypatch):
    fg = np.ones((65, 92), dtype=bool)
    image = np.zeros((*fg.shape, 4), np.uint8)
    arm = np.zeros_like(fg)
    arm[25:41, 17:27] = True
    other = np.flip(arm, 1)
    class Proposals:
        calls = 1
        def __init__(self, *_):
            pass
        def candidates(self, seed):
            yield other, .99, (71, 31)
    monkeypatch.setattr(vr, "_LocalPrompts", Proposals)
    raster = np.zeros_like(fg), np.zeros_like(fg, dtype=float)
    parts, report = vr.refine({"arms": arm}, image, fg, raster)
    assert not (parts["arms"] & other).any()
    assert not report["prompted"]["accepted"]


def test_preserve_distal_hand_when_trace_follows_hair():
    from core.segment_engine.full_body import _restore_distal_hands

    arm = np.zeros((80, 80), bool)
    arm[12:52, 15:21] = True
    hand = np.zeros_like(arm)
    hand[52:60, 15:22] = True
    hair = np.zeros_like(arm)
    hair[5:46, 5:10] = True
    parts = {"arms": arm, "hands": hand, "hair_back": hair}
    refined = {"arms": hair.copy(), "clothes_top": arm | hand}
    fg = arm | hand | hair
    _restore_distal_hands(parts, refined, fg, 40)
    assert np.array_equal(refined["hands"], hand)
    assert np.array_equal(refined["arms"], arm)
    assert np.array_equal(refined["hair_back"], hair)
    assert np.array_equal(sum(refined.values()), fg)


@pytest.mark.parametrize("start", [4, 25, 54])
def test_disconnected_or_proximal_skin_is_not_restored_as_hand(start):
    from core.segment_engine.full_body import _restore_distal_hands

    arm = np.zeros((80, 80), bool)
    arm[12:52, 15:21] = True
    patch = np.zeros_like(arm)
    patch[start:start + 8, 15:21] = True
    refined = {"arms": arm.copy()}
    _restore_distal_hands({"arms": arm, "hands": patch}, refined, arm | patch, 40)
    assert "hands" not in refined


@pytest.mark.parametrize("contrast,expected", [(4, 99), (120, 0)])
def test_paired_hair_requires_matching_source_pixels(contrast, expected):
    rgba = np.full((60, 80, 4), 100, np.uint8)
    rgba[:, :40, :3] += contrast
    parts = {k: np.zeros(rgba.shape[:2], bool)
             for k in ("hair_front", "hair_back", "clothes_top", "clothes_bottom")}
    parts["hair_front"][3:12, 25:45] = True
    parts["hair_back"][12:45, 45:48] = True
    parts["clothes_top"][12:35, 22:25] = True
    parts["clothes_bottom"][35:45, 22:25] = True
    before = np.sum(list(parts.values()), axis=0)
    report = {}
    vr._recover_paired_hair(parts, rgba, report)
    assert report.get("paired_hair_pixels", 0) == expected
    assert parts["hair_back"][:, :35].sum() == expected
    np.testing.assert_array_equal(before, np.sum(list(parts.values()), axis=0))


def test_arm_gap_requires_matching_arm_on_both_sides():
    rgba = np.full((200, 20, 4), 220, np.uint8)
    arm = np.zeros(rgba.shape[:2], bool)
    arm[60:100, 5:15] = True
    arm[80:83] = False
    rgba[80:83, 10:15, :3] = 10
    parts = {"arms": arm, "clothes_top": ~arm}
    report = {}
    vr._repair_arm_gaps(parts, rgba, report)
    assert report["arm_gap_pixels"] == 15
    assert arm[80:83, 5:10].all()
    assert not arm[80:83, 10:15].any()
    np.testing.assert_array_equal(parts["clothes_top"], ~arm)


def test_separating_strands_keeps_shirt_fragments_covered():
    rgba = np.full((120, 100, 4), 160, np.uint8)
    parts = {key: np.zeros(rgba.shape[:2], bool)
             for key in ("hair_front", "hair_back", "clothes_top", "neck")}
    parts["hair_front"][5:21, 30:70] = True
    parts["hair_back"][21:71, 70:75] = True
    parts["clothes_top"][21:71, 25:30] = True
    parts["clothes_top"][45:95, 31:69] = True
    parts["clothes_top"][25:28, 30:32] = True
    parts["clothes_top"][23:25, 80:82] = True
    parts["neck"][35:45, 45:55] = True
    fg = np.logical_or.reduce(list(parts.values()))
    result, report = vr.refine(parts, rgba, fg, None, allow_prompts=False)
    assert report["reassigned_shirt_fragments"] == 6
    assert result["clothes_top"][23:25, 80:82].all()
    np.testing.assert_array_equal(np.sum(list(result.values()), axis=0), fg)


def test_thin_sleeve_extension_does_not_leave_a_floating_shirt_island():
    rgba = np.full((120, 100, 4), 160, np.uint8)
    parts = {key: np.zeros(rgba.shape[:2], bool)
             for key in ("hair_front", "hair_back", "clothes_top", "neck", "arms")}
    parts["hair_front"][5:21, 30:70] = True
    parts["hair_back"][21:85, 75:80] = True
    shirt = parts["clothes_top"]
    shirt[21:85, 20:25] = True
    shirt[45:65, 26:74] = True
    shirt[65:82, 29] = True
    shirt[78, 25:30] = True
    parts["arms"][65:86, 30:34] = True
    parts["neck"][35:45, 45:55] = True
    fg = np.logical_or.reduce(list(parts.values()))
    result, _ = vr.refine(parts, rgba, fg, None, allow_prompts=False)
    assert not result["clothes_top"][78, 25:30].any()
    np.testing.assert_array_equal(np.sum(list(result.values()), axis=0), fg)


def test_recover_detached_highlight_only_inside_mirrored_lock():
    rgba = np.full((100, 100, 4), 100, np.uint8)
    parts = {k: np.zeros((100, 100), bool)
             for k in ("hair_front", "hair_back", "clothes_top", "clothes_bottom")}
    parts["hair_front"][2:12, 30:70] = True
    parts["hair_back"][12:80, 70:80] = True
    skirt = parts["clothes_bottom"]
    skirt[12:80, 20:30] = True
    skirt[65:90, 30:65] = True
    rgba[50, 24, :3] = 240
    rgba[70, 29, :3] = 240
    skirt[50, 15] = True
    skirt[55, 19] = True
    before = np.sum(list(parts.values()), axis=0)
    report = {}
    vr._recover_paired_hair(parts, rgba, report)
    assert report["hair_outline_pixels"] == 2
    assert parts["hair_back"][50, 24] and parts["hair_back"][55, 19]
    assert skirt[70, 29] and skirt[50, 15]
    assert np.array_equal(before, np.sum(list(parts.values()), axis=0))


@pytest.mark.parametrize("shape", ["jaw", "stripe", "half"])
def test_chin_arc_stays_with_face_only_for_two_sided_curve(shape):
    face = np.zeros((60, 60), bool)
    neck = np.zeros_like(face)
    face[5:30, 10:50] = True
    neck[30:50, 15:45] = True
    rgba = np.full((60, 60, 4), 210, np.uint8)
    for x in range(21, 39):
        if shape == "half" and x >= 30:
            break
        y = 30 if shape == "stripe" else 30 + min(x - 21, 38 - x) // 2
        rgba[y, x, :3] = 30
    before = face | neck
    report = {}
    vr._recover_chin_arc({"face": face, "neck": neck}, rgba, report)
    assert bool(face[34, 30]) == (shape == "jaw")
    assert ("chin_arc_pixels" in report) == (shape == "jaw")
    assert np.array_equal(before, face | neck) and not (face & neck).any()
