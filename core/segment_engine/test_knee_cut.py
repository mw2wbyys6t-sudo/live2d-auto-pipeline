import numpy as np
import pytest

from core.segment_engine.part_split import split_leg_segments


@pytest.mark.parametrize("evidence", ["both", "shape", "tone", "flash", "no_image"])
def test_knee_cut_requires_narrowing_and_persistent_paint_transition(evidence):
    mask = np.zeros((240, 80), bool)
    mask[20:220, 24:56] = True
    if evidence != "tone":
        mask[102:116, 24:28] = False
        mask[102:116, 52:56] = False
    image = np.full((240, 80, 3), 220, np.uint8)
    if evidence != "shape":
        image[100:114] = 175
    if evidence == "flash":
        image[115:145] = 175
    parts, _ = split_leg_segments({"leg_L": mask}, None if evidence == "no_image" else image)
    upper, lower = parts["thigh_L"], parts["calf_L"]
    assert np.array_equal(upper | lower, mask)
    assert not (upper & lower).any()
    assert np.where(lower)[0].min() == (115 if evidence == "both" else 120)
