"""Regression tests for folded sleeve ownership, with no external assets."""
from __future__ import annotations

import json

import cv2
import numpy as np
import pytest

from core.segment_engine.folded_arm import partition_folded_arm
from core.segment_engine.part_split import split_limb_segments


def _fixture():
    # The upper arm starts near the torso. A contrasting, raised sleeve
    # touches the hand outside the shoulder and bends at the bottom.
    y, x = np.ogrid[:300, :260]
    hand = (x >= 57) & (x < 97) & (y >= 12) & (y < 95)
    shoulder = (x >= 97) & (x < 127) & (y >= 50) & (y < 95)
    lower = (x >= 57) & (x < 127) & (y >= 95) & (y <= 237)
    arm = shoulder | lower
    edge = 97 + (y - 95) // 12
    rgba = np.zeros((*arm.shape, 4), np.uint8)
    rgba[arm] = [31, 54, 90, 255]
    rgba[lower & (x < edge)] = [230, 224, 196, 255]
    rgba[hand] = [188, 216, 204, 255]
    return arm, hand, rgba


def test_cuff_belongs_only_to_child_and_shoulder_stays_on_parent():
    arm, hand, rgba = _fixture()
    originals = arm.copy(), hand.copy(), rgba.copy()
    upper, lower, proof = partition_folded_arm(arm, hand, rgba)
    assert lower[95, 57:97].all() and not upper[95, 57:97].any()
    assert upper[51:94, 97:127].all() and not lower[:95].any()
    assert upper[142, 119] and not lower[142, 119]
    assert lower[142, 71] and not upper[142, 71]
    assert np.array_equal(upper | lower, arm)
    assert (upper & lower).any()
    for mask in (upper, lower):
        assert cv2.connectedComponents(mask.astype(np.uint8))[0] == 2
    assert all(np.array_equal(a, b) for a, b in zip((arm, hand, rgba), originals))
    assert proof["wrist_contact_width"] == 40
    assert proof["material_edge_support"] >= .57
    assert proof["shared_opaque_pixels"] == int((upper & lower).sum())
    assert json.loads(json.dumps(proof)) == proof


@pytest.mark.parametrize("scale", [.65, 1., 1.5])
def test_mirrored_and_scaled_sleeves_retain_ownership(scale):
    arm, hand, rgba = _fixture()
    def resize(img):
        return cv2.resize(img.astype(np.uint8), None, fx=scale, fy=scale,
                          interpolation=cv2.INTER_NEAREST)
    arm, hand, rgba = resize(arm).astype(bool), resize(hand).astype(bool), resize(rgba)
    upper, lower, proof = partition_folded_arm(arm, hand, rgba)
    au, al, mirrored = partition_folded_arm(arm[:, ::-1], hand[:, ::-1], rgba[:, ::-1])
    assert np.array_equal(au[:, ::-1], upper)
    assert np.array_equal(al[:, ::-1], lower)
    assert mirrored["elbow"][0] == arm.shape[1] - 1 - proof["elbow"][0]
    assert mirrored["elbow"][1] == proof["elbow"][1]


@pytest.mark.parametrize("reason", ["hanging", "gap", "uniform", "no_shoulder", "no_rgb", "tiny_contact"])
def test_unsupported_or_ambiguous_arm_remains_on_existing_path(reason):
    arm, hand, rgba = _fixture()
    if reason == "hanging":
        hand = np.flipud(hand).copy()
    elif reason == "gap":
        hand[-206:] = False
    elif reason == "uniform":
        rgba[arm] = [155, 155, 155, 255]
    elif reason == "no_shoulder":
        arm[:95] = False
    elif reason == "no_rgb":
        rgba = None
    elif reason == "tiny_contact":
        hand[94, 60:] = False
    assert partition_folded_arm(arm, hand, rgba) is None
    ordinary, _ = split_limb_segments({"arm_R": arm}, image_rgb=rgba)
    with_hand, _ = split_limb_segments({"arm_R": arm, "hand_R": hand}, image_rgb=rgba)
    for key, value in ordinary.items():
        assert np.array_equal(value, with_hand[key])


def test_translucent_outlines_have_one_owner_and_never_gain_alpha():
    arm, hand, rgba = _fixture()
    rgba[95:225, 57:62, 3] = 144
    rgba[218:222, 92:96, 3] = 120
    upper, lower, _ = partition_folded_arm(arm, hand, rgba)
    assert np.array_equal(upper | lower, arm)
    assert not np.any((upper & lower) & (rgba[..., 3] < 255))
    original = rgba.copy()
    original[~arm] = 0
    stack = np.zeros_like(rgba)
    for owner in (upper, lower):
        stack[owner] = rgba[owner]
    assert np.array_equal(stack, original)


@pytest.mark.parametrize("side", ["L", "R"])
def test_public_split_passes_correct_hand_and_retains_original_elbow_foreground(side):
    arm, hand, rgba = _fixture()
    if side == "L":
        arm, hand, rgba = arm[:, ::-1], hand[:, ::-1], rgba[:, ::-1]
    key = f"arm_{side}"
    initial, _ = split_limb_segments({key: arm}, image_rgb=rgba)
    records = {}
    final, warnings = split_limb_segments({key: arm, f"hand_{side}": hand}, records, rgba)
    upper, lower = final[f"arm_upper_{side}"], final[f"arm_lower_{side}"]
    assert records[key]["folded_material"]["method"] == "folded_cuff_material_edge"
    assert records[key]["pivot"] == records[key]["folded_material"]["elbow"]
    assert any("折臂" in note for note in warnings)
    assert np.all(lower[initial[f"arm_lower_{side}"]])
    assert np.array_equal(upper | lower, arm)
    contact = arm[1:] & hand[:-1]
    assert lower[1:][contact].all() and not upper[1:][contact].any()
    assert np.array_equal(final[f"hand_{side}"], hand)



def test_folded_scan_measures_the_elbow_and_rejects_a_damaged_cap():
    from core.segment_engine.folded_arm import evaluate_folded_elbow

    arm, hand, rgba = _fixture()
    upper, lower, proof = partition_folded_arm(arm, hand, rgba)
    record = evaluate_folded_elbow("arm_R", upper, lower, arm, proof)
    assert record["method"] == "folded_elbow_cap_rotation_scan"
    assert record["status"] == "passed"
    assert record["max_observed_safe_angle"] == 135
    assert record["review_required"] is True
    assert set(record["per_angle"]) == {-135, -90, -60, -30, -20, -10, 0, 10, 20, 30, 60, 90, 135}
    x, y = proof["elbow"]
    r = proof["overlap_radius_px"]
    broken = lower.copy()
    broken[y-r:y+r+1, x-r:x+r+1] = False
    scan = evaluate_folded_elbow("arm_R", upper, broken, arm, proof)
    assert scan["status"] == "rejected"
    assert scan["reason_code"] == "seam_angle_failed"
    assert not scan["per_angle"][0]["interface_contact"]
    assert scan["gap_max_px"] > 3.


def test_lost_opaque_elbow_or_bad_depth_data_never_forces_a_fold():
    arm, hand, rgba = _fixture()
    _, _, proof = partition_folded_arm(arm, hand, rgba)
    x, y = proof["elbow"]
    r = proof["overlap_radius_px"]
    assert partition_folded_arm(arm, hand, rgba, foreground=~arm) is None
    assert partition_folded_arm(arm, hand, rgba, foreground=arm) is None
    rgba[y-r:y+r+1, x-r:x+r+1, 3] = 110
    assert partition_folded_arm(arm, hand, rgba) is None


def test_folded_cut_requires_sustained_evidence_not_only_a_wrist_stripe():
    arm, hand, rgba = _fixture()
    rgba[115:235, 57:127, :3] = [35, 42, 50]
    assert partition_folded_arm(arm, hand, rgba) is None
