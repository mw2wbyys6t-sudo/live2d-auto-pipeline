"""Regression cases for incorrect ownership at occlusion contacts."""

import numpy as np

from core.segment_engine.composer import LayerComposer
from core.segment_engine.part_split import (
    overlap_sleeve_texture,
    recover_diagonal_sleeves,
    recover_reaching_sleeves,
)
from core.segment_engine.standard_hierarchy import (
    _recover_eye_inlets,
    _recover_free_limbs,
    _separate_collar,
    classify_hierarchy_node,
)


def test_contact_parts_go_to_the_correct_side_and_folder():
    for name, part in {
        "arm_lower_R": "Part_ArmR", "forearm_L": "Part_ArmL",
        "boot_cuff_R": "Part_LegR", "eye_lower_R": "Part_EyeR",
        "ear_right": "Part_Ears", "tear_left": "Part_Effects",
        "neckwear": "Part_Collar", "headwear": "Part_Accessories",
    }.items():
        assert classify_hierarchy_node(name)["parent_part"] == part


def test_side_reach_keeps_the_wrist_separate_from_a_dangling_ribbon():
    parts = {n: np.zeros((320, 380), bool) for n in ("clothes_top", "face", "arm_L", "hand_L")}
    parts["clothes_top"][105:160, 110:210] = True
    parts["face"][30:100, 125:185] = True
    parts["arm_L"][106:170, 211:264] = True
    parts["hand_L"][115:136, 264:308] = True
    parts["hand_L"][136:156, 270:290] = True
    parts["hand_L"][180:232, 231:240] = True
    rgba = np.full((320, 380, 4), 255, np.uint8)
    rgba[parts["hand_L"], :3] = (112, 17, 43)
    assert "arm_L" in recover_reaching_sleeves(parts, rgba)
    rgba[115:156, 264:308, :3] = 245
    result = recover_reaching_sleeves(parts, rgba)
    assert "arm_L" not in result
    assert result["hand_L"][125, 280] and not result["hand_L"][210, 234]
    assert result["accessories"][210, 234]
    assert (result["arm_upper_L"] & result["arm_lower_L"]).any()
    np.testing.assert_array_equal(np.logical_or.reduce(list(parts.values())),
                                  np.logical_or.reduce(list(result.values())))


def _oblique_sleeve():
    keys = ("face", "clothes_top", "arm_R", "hand_R", "tail")
    parts = {key: np.zeros((360, 300), bool) for key in keys}
    parts["face"][12:78, 158:222] = True
    parts["clothes_top"][88:150, 175:229] = True
    parts["hand_R"][244:276, 62:84] = True
    # A hanging strip below the hand and several bright trim fragments.
    parts["arm_R"][283:353, 104:122] = True
    for y in (106, 156, 203):
        parts["hand_R"][y:y+18, 19:39] = True
    parts["tail"][240:285, 52:99] = True
    rgba = np.full((360, 300, 4), 255, np.uint8)
    for y in range(109, 244):
        x = round(159 - (y-109)*.62)
        parts["arm_R" if y < 171 else "tail"][y, x-18:x+18] = True
        rgba[y, x-18:x+18, :3] = (52, 120, 84)
    rgba[parts["hand_R"], :3] = (15, 27, 94)
    rgba[parts["face"], :3] = (185, 133, 79)
    rgba[244:276, 62:84, :3] = (185, 133, 79)
    rgba[262:274, 84:90, :3] = (148, 108, 62)
    parts["tail"] &= ~parts["hand_R"]
    return parts, rgba


def test_oblique_sleeve_follows_ink_and_recovers_connected_shaded_finger():
    parts, rgba = _oblique_sleeve()
    before = {k: v.copy() for k, v in parts.items()}
    result, sides = recover_diagonal_sleeves(parts, rgba)
    assert sides == {"R"}
    assert result["arm_R"][214, 95] and not result["tail"][214, 95]
    assert result["hand_R"][267, 88] and not result["hand_R"][111, 25]
    assert result["accessories"][305, 110] and not result["arm_R"][305, 110]
    for key in parts:
        np.testing.assert_array_equal(parts[key], before[key])
    np.testing.assert_array_equal(np.logical_or.reduce(list(parts.values())),
                                  np.logical_or.reduce(list(result.values())))


def test_oblique_sleeve_skips_unsupported_edges_unmatched_skin_and_clean_hand():
    for reason in ("flat", "unmatched", "clean"):
        parts, rgba = _oblique_sleeve()
        if reason == "flat":
            rgba[100:244, :, :3] = 238
        elif reason == "unmatched":
            rgba[parts["face"], :3] = (12, 244, 205)
        else:
            parts["hand_R"][:, :50] = False
        result, sides = recover_diagonal_sleeves(parts, rgba)
        assert not sides
        for key in parts:
            np.testing.assert_array_equal(parts[key], result[key])


def test_oblique_elbow_overlap_requires_opaque_original_sleeve_texels():
    source = np.zeros((70, 60), bool)
    source[5:65, 19:42] = True
    source[35:38, 29:32] = False
    alpha = source.astype(np.uint8)*255
    alpha[:, 19:21] = 126
    rows = np.arange(70)[:, None]
    parts = {"arm_upper_R": source & (rows < 35), "arm_lower_R": source & (rows >= 35)}
    overlap_sleeve_texture(parts, "R", source, alpha)
    shared = parts["arm_upper_R"] & parts["arm_lower_R"]
    assert shared.any()
    assert not shared[alpha != 255].any()
    np.testing.assert_array_equal(parts["arm_upper_R"] | parts["arm_lower_R"], source)


def test_rear_hair_must_touch_opaque_front_to_grow():
    face = np.zeros((96, 110), dtype=bool)
    face[20:80, 35:80] = True
    alpha = face.astype(np.uint8) * 255
    alpha[20:40, 35:40] = 220
    hair = np.zeros_like(face)
    hair[20:80, 20:35] = True
    fill = np.zeros_like(face)
    overlap = LayerComposer._rear_hair_overlap(hair, fill, {"face": face}, alpha)
    assert overlap[50, 39] and not overlap[50, 77]
    assert not overlap[alpha != 255].any() and not fill.any()
    detached = np.roll(hair, -10, axis=1)
    assert not LayerComposer._rear_hair_overlap(detached, fill, {"face": face}, alpha).any()


def test_eye_inlet_can_be_recovered_without_painting_over_bangs():
    back = np.zeros((30, 30), dtype=bool)
    eye = np.zeros_like(back)
    front = np.zeros_like(back)
    eye[4:18, 4:18] = True
    back[10:12, 10:23] = True
    front[10, 11] = True
    eye &= ~back
    parts = {"eyes_left": eye, "hair_back": back, "hair_front": front}
    assert _recover_eye_inlets(parts) > 0
    assert parts["eyes_left"][11, 11] and not parts["eyes_left"][10, 11]
    assert not parts["eyes_left"][11, 19] and not eye[11, 11]
    np.testing.assert_array_equal(parts["eyes_left"] | parts["hair_back"], eye | back)


def test_collar_split_requires_both_chroma_and_supported_jaw_shadow():
    face = np.zeros((100, 100), dtype=bool)
    face[10:70, 20:80] = True
    mouth = np.zeros_like(face)
    mouth[45:47, 46:54] = True
    face &= ~mouth
    collar = np.zeros_like(face)
    collar[70:80, 28:72] = True
    rgb = np.full((100, 100, 3), 230, dtype=np.float32)
    parts = {"face": face, "neck": collar, "mouth": mouth}
    rgb[collar] = [238, 110, 42]
    assert _separate_collar(parts, rgb, rgb.mean(axis=2)) == 0
    rgb[58:70] = 154
    assert _separate_collar(parts, rgb, rgb.mean(axis=2)) > 0
    np.testing.assert_array_equal(parts["collar"], collar)
    np.testing.assert_array_equal(parts["neck"] | parts["face"], face)
    assert not (parts["neck"] & parts["face"]).any()
    assert parts["neck"][64, 50] and not parts["neck"][48, 50]
    rgb[collar] = [216, 185, 163]
    original = {"face": face, "neck": collar, "mouth": mouth}
    assert _separate_collar(original, rgb, rgb.mean(axis=2)) == 0


def test_leg_recovery_conserves_pixels_and_requires_bilateral_shoes():
    face = np.zeros((300, 180), dtype=bool)
    face[3:66, 67:113] = True
    top = np.zeros_like(face)
    top[66:136, 65:115] = True
    skirt = np.zeros_like(face)
    skirt[136:180, 52:128] = True
    shoes = np.zeros_like(face)
    for x in (64, 98):
        skirt[180:274, x:x+18] = True
        shoes[274:293, x:x+18] = True
    parts = {"face": face, "clothes_top": top, "clothes_bottom": skirt, "footwear": shoes}
    one_shoe = dict(parts)
    one_shoe["footwear"] = shoes.copy()
    one_shoe["footwear"][:, 90:] = False
    assert _recover_free_limbs(one_shoe)["leg_recovered_px"] == 0
    assert _recover_free_limbs(parts)["leg_recovered_px"] == 94 * 2 * 18
    np.testing.assert_array_equal(parts["legs"] | parts["clothes_bottom"], skirt)
    assert not (parts["legs"] & parts["clothes_bottom"]).any()
