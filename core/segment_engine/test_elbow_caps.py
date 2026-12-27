import cv2
import numpy as np
import pytest

from core.segment_engine.part_split import split_limb_segments


@pytest.mark.parametrize("side,width", [("L", 29), ("R", 28)])
def test_round_elbow_retains_silhouette_and_rotating_core(side, width):
    arm = np.zeros((220, 100), bool)
    arm[15:205, 30:30 + width] = True
    records = {}
    name = f"arm_{side}"
    parts, _ = split_limb_segments({name: arm}, records)
    joint = records[name]
    assert joint["status"] == "passed"
    upper, lower = parts[joint["upper_layer"]], parts[joint["lower_layer"]]
    np.testing.assert_array_equal(upper | lower, arm)
    cx, cy = joint["pivot"]
    y, x = np.ogrid[:220, :100]
    distance = np.hypot(x - cx, y - cy)
    assert not ((upper & lower) & (distance > width / 2)).any()
    core = distance <= width * .38
    assert upper[core].all()
    for angle in (-120, -90, -45, 45, 90, 120):
        rotation = cv2.getRotationMatrix2D((cx, cy), angle, 1)
        bent = cv2.warpAffine(lower.astype(np.uint8), rotation, (100, 220),
                              flags=cv2.INTER_NEAREST)
        assert bent[core].all()


def test_crease_search_only_moves_to_supported_uniform_material():
    from core.segment_engine.part_split import _clear_elbow_shifts
    arm = np.zeros((240, 100), bool)
    arm[15:215, 30:59] = True
    rgb = np.full((*arm.shape, 3), 210, np.uint8)
    assert not list(_clear_elbow_shifts(rgb, arm, 115, 200))
    rgb[104:108, 44:46] = 55
    shift = next(_clear_elbow_shifts(rgb, arm, 115, 200))
    assert 0 < shift <= .05
    rgb[95:135, 44:46] = 55
    assert not list(_clear_elbow_shifts(rgb, arm, 115, 200))
