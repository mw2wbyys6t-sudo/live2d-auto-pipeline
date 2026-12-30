import cv2
import numpy as np
import pytest

from core.segment_engine.anime_body import _boot_transition, _crossing_sleeve, _terminal_hands


def _legs(upper=(94, 87, 99), lower=(63, 82, 92), widen=True):
    mask = np.zeros((400, 220), bool)
    mask[30:380, 45:65] = True
    mask[30:380, 145:165] = True
    if widen:
        mask[280:380, 41:69] = True
        mask[280:380, 141:169] = True
    rgb = np.zeros((*mask.shape, 3), np.uint8)
    rgb[mask] = upper
    rgb[280:][mask[280:]] = lower
    return mask, rgb


def test_low_contrast_boots_require_material_and_shaft_evidence():
    legs, rgb = _legs()
    boots = _boot_transition(legs, rgb)
    assert boots.sum() > 4000
    assert not (boots & ~legs).any()
    assert not boots[:274].any()
    assert boots[286:][legs[286:]].all()
    np.testing.assert_array_equal(
        _boot_transition(legs[:, ::-1], rgb[:, ::-1])[:, ::-1], boots)


@pytest.mark.parametrize("upper,lower,widen", [
    ((94, 87, 99), (78, 71, 83), True),
    ((94, 87, 99), (63, 82, 92), False),
    ((94, 87, 99), (94, 87, 99), True),
])
def test_boot_detector_retains_shading_and_uniform_tights(upper, lower, widen):
    legs, rgb = _legs(upper, lower, widen)
    assert not _boot_transition(legs, rgb).any()


def test_terminal_hands_exclude_white_sleeve_and_upper_arm_skin():
    arms = np.zeros((300, 220), bool)
    arms[60:270, 25:55] = True
    arms[60:270, 165:195] = True
    face = np.zeros_like(arms)
    face[5:40, 90:130] = True
    rgb = np.full((*arms.shape, 3), 235, np.uint8)
    rgb[face] = (246, 206, 176)
    rgb[arms & (np.arange(300)[:, None] >= 230)] = (246, 206, 176)
    rgb[75:100, 25:55] = (246, 206, 176)
    hints = arms.copy()
    hands = _terminal_hands(arms, hints, face, arms & False, rgb, 110)
    assert hands[230:270, 25:55].all()
    assert hands[230:270, 165:195].all()
    assert not hands[:230].any()
    assert not (hands & ~arms).any()


def test_raised_finger_and_palm_do_not_require_a_coarse_hand_hint():
    arms = np.zeros((300, 220), bool)
    arms[10:60, 34:45] = True
    arms[60:270, 25:65] = True
    face = arms & False
    face[5:40, 90:130] = True
    shirt = arms & False
    shirt[100:250, 80:140] = True
    rgb = np.full((*arms.shape, 3), 235, np.uint8)
    rgb[face] = (246, 206, 176)
    rgb[10:90][arms[10:90]] = (246, 206, 176)
    hands = _terminal_hands(arms, arms & False, face, shirt, rgb, 110)
    assert hands[10:60, 34:45].all()
    assert hands[60:90, 25:65].all()
    assert not hands[150:].any()


def _crossed():
    arm = np.zeros((320, 260), bool)
    arm[50:250, 30:60] = True
    arm[90:250, 190:220] = True
    arm[225:250, 55:200] = True
    hand = arm & False
    hand[10:50, 30:60] = True
    shirt = arm & False
    shirt[60:270, 60:190] = True
    shirt &= ~arm
    # White sleeve island incorrectly labelled as torso by the neural parser.
    island = arm & False
    island[230:240, 105:145] = True
    arm &= ~island
    shirt |= island
    rgb = np.full((*arm.shape, 3), 30, np.uint8)
    rgb[arm | island] = 230
    return {"arms": arm, "hands": hand, "clothes_top": shirt}, rgb


@pytest.mark.parametrize("mirror", [False, True])
def test_crossing_sleeve_preserves_partition_and_follows_elbow(mirror):
    parts, rgb = _crossed()
    if mirror:
        parts = {k: v[:, ::-1].copy() for k, v in parts.items()}
        rgb = rgb[:, ::-1]
    before = np.logical_or.reduce(list(parts.values()))
    assert _crossing_sleeve(parts, rgb, 130)
    assert "arms" not in parts
    np.testing.assert_array_equal(np.logical_or.reduce(list(parts.values())), before)
    assert not (parts["arm_L"] & parts["arm_R"]).any()
    far = parts["arm_R" if mirror else "arm_L"][:, ::-1 if mirror else 1]
    assert far[235, 80:190].all()
    for name in ("arm_L", "arm_R"):
        _, _, stats, _ = cv2.connectedComponentsWithStats(parts[name].astype("uint8"))
        assert stats[1:, 4].max() >= .9 * parts[name].sum()


def test_adjacent_arms_do_not_trigger_crossing_repair():
    parts, rgb = _crossed()
    parts["arms"][200:, 65:185] = False
    assert not _crossing_sleeve(parts, rgb, 130)
    assert "arms" in parts


def test_orphan_colour_breaks_near_distance_tie_without_losing_pixels():
    from core.segment_engine.orphan_pixels import _assign

    left = np.zeros((80, 80), bool)
    left[15:55, 10:26] = True
    right = left & False
    right[15:55, 40:56] = True
    orphan = left & False
    orphan[20:40, 26:40] = True
    rgb = np.zeros((80, 80, 3), np.float32)
    rgb[left | orphan] = 80
    rgb[right] = 120
    alpha = np.full((80, 80), 255, np.uint8)
    additions, evidence = _assign(
        orphan, [left, right], ["leg", "boot"], rgb, alpha, cv2)
    assert additions[0][30, 33]
    assert not (additions[0] & additions[1]).any()
    np.testing.assert_array_equal(additions[0] | additions[1], orphan)
    assert evidence["by_rule"]["merged"]["assigned_pixels"] == orphan.sum()
