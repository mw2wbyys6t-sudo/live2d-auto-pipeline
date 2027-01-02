"""Offline regressions for raised-hand and crossing sleeve ownership."""
import json

import numpy as np
import pytest

from core.segment_engine.crossed_joints import recover_crossed_joints, folded_foreground
from core.segment_engine.part_split import split_limb_segments

pytest.importorskip("cv2")


def _portrait():
    y, x = np.ogrid[:340, :350]
    hand = (x >= 57) & (x < 109) & (y >= 12) & (y < 95)
    shoulder = (x >= 109) & (x < 127) & (y >= 50) & (y < 95)
    front = (x >= 57) & (x < 127) & (y >= 95) & (y <= 237)
    raised = shoulder | front
    far = ((x >= 245) & (x < 297) & (y >= 51) & (y <= 256)
           | (x >= 127) & (x < 245) & (y >= 210) & (y <= 256))
    shirt = (x >= 127) & (x < 245) & (y >= 50) & (y < 300) & ~far
    face = (x >= 160) & (x < 205) & (y >= 7) & (y < 49)
    rgba = np.zeros((*hand.shape, 4), np.uint8)
    rgba[face] = (240, 190, 160, 255)
    rgba[shirt | raised] = (31, 54, 90, 255)
    rgba[hand | (front & (x < 97+(y-95)//12)) | far] = (230, 224, 196, 255)
    rgba[hand & (x >= 97) & (y >= 60)] = (31, 54, 90, 255)
    rgba[front & (x >= 99) & (y >= 205)] = (121, 133, 145, 255)
    rgba[front & (x == 115) & (y >= 205)] = (35, 36, 41, 255)
    rgba[far & (x == 145) & (y >= 210)] = (87, 95, 102, 255)
    parts = {"arm_R": raised, "hands": hand, "arm_L": far, "clothes_top": shirt, "face": face}
    return parts, rgba


def test_original_pixel_transfer_and_real_elbow_scan():
    masks, rgba = _portrait()
    original = {k: m.copy() for k, m in masks.items()}
    output, proof = recover_crossed_joints(masks, rgba)
    assert proof["review_required"] and proof["unverified_hand"] == "hand_L"
    assert proof["crossed_cuff"] == "cuff_L"
    assert proof["cuff_pixels"] == output["cuff_L"].sum()
    assert proof["returned_to_upper_arm"] == int((masks["hands"] & output["arm_R"]).sum())
    assert "hand_L" not in output and "hands" not in output
    assert output["cuff_L"][229, 136] and output["arm_L"][229, 156]
    assert output["hand_R"][87, 83] and output["arm_R"][87, 103]
    assert np.array_equal(np.sum(list(original.values()), axis=0),
                          np.sum(list(output.values()), axis=0))
    assert all(np.array_equal(original[k], masks[k]) for k in masks)
    assert json.loads(json.dumps(proof)) == proof
    assert recover_crossed_joints(output, rgba)[0] is output
    joints = {}
    segments, _ = split_limb_segments(output, joint_records=joints, image_rgb=rgba)
    upper, lower = segments["arm_upper_R"], segments["arm_lower_R"]
    np.testing.assert_array_equal(upper | lower, output["arm_R"])
    assert joints["arm_R"]["method"] == "folded_elbow_cap_rotation_scan"
    assert {-135, 0, 135} <= set(joints["arm_R"]["angles_tested"])
    assert joints["arm_R"]["crack_px"] == 0


def test_horizontal_reflection_preserves_wrist_and_arm_identity():
    masks, rgba = _portrait()
    first, _ = recover_crossed_joints(masks, rgba)
    names = {"arm_R": "arm_L", "arm_L": "arm_R", "hand_R": "hand_L", "cuff_L": "cuff_R"}
    reflected = {names.get(k, k): v[:, ::-1] for k, v in masks.items()}
    second, proof = recover_crossed_joints(reflected, rgba[:, ::-1])
    assert proof["raised_hand"] == "hand_L" and proof["crossed_cuff"] == "cuff_R"
    for key, mask in first.items():
        np.testing.assert_array_equal(mask[:, ::-1], second[names.get(key, key)])


@pytest.mark.parametrize("failure", [
    "no_hand", "two_hands", "no_distal_seam", "no_elbow_line", "no_wrist_spill",
    "existing_cuff", "far_arm_missing", "floating_sleeve", "soft_arm", "wrong_canvas",
])
def test_unverified_crossings_are_not_rewritten(failure):
    masks, rgba = _portrait()
    if failure == "no_hand":
        del masks["hands"]
    elif failure == "two_hands":
        masks["hands"][123:186, 303:331] = True
    elif failure == "no_distal_seam":
        rgba[210:257, 145, :3] = (230, 224, 196)
    elif failure == "no_elbow_line":
        rgba[205:238, 115, :3] = (121, 133, 145)
    elif failure == "no_wrist_spill":
        rgba[masks["hands"], :3] = (230, 224, 196)
    elif failure == "existing_cuff":
        masks["cuff_R"] = masks["hands"]
    elif failure == "far_arm_missing":
        del masks["arm_L"]
    elif failure == "floating_sleeve":
        masks["arm_L"][:, :238] = False
    elif failure == "soft_arm":
        masks["arm_L"] = masks["arm_L"].astype(np.float32)
    elif failure == "wrong_canvas":
        rgba = rgba[:, :-1]
    unchanged, report = recover_crossed_joints(masks, rgba)
    assert unchanged is masks and report is None


def test_protected_shirt_overlap_and_unrelated_old_inputs():
    masks, rgba = _portrait()
    raw_lower = masks["arm_R"].copy()
    raw_lower[:136] = False
    assert folded_foreground(masks, "R", raw_lower) is raw_lower
    output, _ = recover_crossed_joints(masks, rgba)
    lower = raw_lower & output["arm_R"]
    keep = folded_foreground(output, "R", lower)
    assert keep.any() and not (keep & ~lower).any()
    assert keep[170, 124] and not keep[170, 90]
    output["hand_L"] = output["hand_R"].copy()
    assert folded_foreground(output, "R", lower) is lower
