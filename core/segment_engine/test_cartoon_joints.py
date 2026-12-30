"""Pixel ownership tests for a flat character with two short sleeves."""
import json

import numpy as np
import pytest

pytest.importorskip("cv2")

from core.segment_engine.cartoon_joints import recover_cartoon_joints
from core.segment_engine.part_split import split_limb_parts


def _figure(skin):
    y, x = np.ogrid[:180, :184]
    face = (abs(x - 92) <= 42) & (y >= 19) & (y < 81)
    shirt = (abs(x - 92) <= 40) & (y >= 81) & (y < 140)
    neck = (abs(x - 91) <= 14) & (y >= 76) & (y < 89)
    rgba = np.zeros((*face.shape, 4), dtype=np.uint8)
    rgba[face] = (*skin, 255)
    rgba[shirt] = (39, 86, 173, 255)
    rgba[neck] = (*np.rint(np.array(skin) * .78).astype(int), 255)
    parts = {"clothes_top": shirt, "face": face}
    for key, cx, cy in (("eyes_left", 74, 51), ("eyes_right", 110, 51), ("mouth", 92, 66)):
        mark = (abs(x - cx) <= 4) & (abs(y - cy) <= 3)
        face[mark] = False
        parts[key] = mark
        rgba[mark] = (35, 32, 31, 255)
    arms = np.zeros_like(face)
    expected = {"neck": neck}
    for side, cx in (("R", 29), ("L", 154)):
        # The palm flares beyond the shaft and has an independent rounded tip.
        palm = ((x - cx) / 12) ** 2 + ((y - 141) / 15) ** 2 <= 1
        shaft = (abs(x - cx) <= 6) & (y >= 78) & (y <= 141)
        arm = shaft | palm
        arms |= arm
        rgba[arm] = (*skin, 255)
        rgba[shaft & (y < 114)] = (52, 109, 82, 255)
        rows = np.flatnonzero(arm.sum(axis=1) > 13)
        expected["hand_" + side] = arm & (y >= rows.min() - 1)
        rgba[arm & (y == 156), 3] = 97
    parts["arms"] = arms
    return parts, rgba, expected


@pytest.mark.parametrize("colour", [(232, 193, 163), (131, 85, 69), (92, 171, 201)])
def test_visible_parts_conserve_every_pixel(colour):
    parts, rgba, expected = _figure(colour)
    original = {k: v.copy() for k, v in parts.items()}
    source = rgba.copy()
    recovered, report = recover_cartoon_joints(parts, rgba)
    assert report and report["review_required"]
    json.dumps(report, allow_nan=False)
    assert np.array_equal(source, rgba)
    assert set(recovered) - set(parts) == set(expected)
    for name, mask in original.items():
        assert np.array_equal(parts[name], mask)
    for name, target in expected.items():
        assert np.array_equal(target, recovered[name])
        row = report["parts"][name]
        assert row["pixels"] == target.sum() == sum(row["from_masks"].values())
    assert set(report["parts"]["neck"]["from_masks"]) == {"face", "clothes_top"}
    assert np.array_equal(np.stack(list(parts.values())).sum(0), np.stack(list(recovered.values())).sum(0))
    split, _ = split_limb_parts(recovered, rgba.shape[1::-1])
    for side in ("L", "R"):
        assert abs(np.nonzero(split["hand_" + side])[1].mean() -
                   np.nonzero(split["arm_" + side])[1].mean()) < 2
    untouched, again = recover_cartoon_joints(recovered, rgba)
    assert untouched is recovered and again is None


@pytest.mark.parametrize("case", [
    "existing_hand", "existing_neck", "single_arm", "flat_shaft", "closed_glove",
    "no_shadow", "wrong_hue", "face_only", "disputed", "transparent", "cropped",
    "soft_mask", "eye_missing", "tilted_head", "untextured_skin", "rgb_only",
])
def test_ambiguous_input_is_unchanged(case):
    parts, rgba, expected = _figure((215, 147, 92))
    hand = expected["hand_R"]
    if case == "existing_hand":
        parts["hands"] = hand.copy()
    elif case == "existing_neck":
        parts["neck"] = expected["neck"].copy()
    elif case == "single_arm":
        parts["arms"][:, :80] = False
    elif case == "flat_shaft":
        parts["arms"][hand] = False
        parts["arms"][130:156, 23:36] = True
    elif case == "closed_glove":
        rgba[hand, :3] = (74, 80, 96)
    elif case == "no_shadow":
        rgba[expected["neck"], :3] = (215, 147, 92)
    elif case == "wrong_hue":
        rgba[expected["neck"], :3] = (180, 31, 113)
    elif case == "face_only":
        parts["face"] |= expected["neck"]
        parts["clothes_top"] &= ~expected["neck"]
    elif case == "disputed":
        parts["bracelet"] = hand.copy()
    elif case == "transparent":
        rgba[142, 29, 3] = 0
    elif case == "cropped":
        parts = {k: v[:157] for k, v in parts.items()}
        rgba = rgba[:157]
    elif case == "soft_mask":
        parts["arms"] = parts["arms"].astype(np.float32)
    elif case == "eye_missing":
        parts.pop("eyes_right")
    elif case == "tilted_head":
        parts["eyes_right"] = np.roll(parts["eyes_right"], 10, axis=0)
    elif case == "untextured_skin":
        rgba[parts["face"], :3] = 128
    elif case == "rgb_only":
        rgba = rgba[:, :, :3]
    source = rgba.copy()
    before = {k: v.copy() for k, v in parts.items()}
    result, report = recover_cartoon_joints(parts, rgba)
    assert result is parts and report is None
    assert np.array_equal(source, rgba)
    assert all(np.array_equal(v, result[k]) for k, v in before.items())
