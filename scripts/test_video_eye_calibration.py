"""Small face correction is gated by the original, unscaled video."""
from copy import deepcopy

import pytest

from scripts.studio_video_retarget import _calibrate_distant_eyes


def _row(left=.50, right=.52):
    return {"ParamEyeLOpen": left, "ParamEyeROpen": right,
            "ParamEyeLSmile": .33, "ParamArmLA": 142., "ParamAngleX": -21.}


def test_distant_subject_preserves_closures_and_other_parameters():
    rows = [_row(.65, .62), _row(.4, .45), _row(.42, .5)] * 6
    rows = deepcopy([dict(r) for r in rows]) + [_row(.07, .62), _row(0., 0.), {}, _row()]
    before = deepcopy(rows)
    report = _calibrate_distant_eyes(rows, [9.] * 21 + [80.])
    assert report["samples"] == 20
    assert .80 < rows[0]["ParamEyeLOpen"] <= 1.
    assert rows[18]["ParamEyeLOpen"] == .07 and rows[18]["ParamEyeROpen"] > .8
    assert rows[19:] == before[19:]
    for old, new in zip(before, rows):
        for key in old.keys() - {"ParamEyeLOpen", "ParamEyeROpen"}:
            assert old[key] == new[key]


@pytest.mark.parametrize("count,width,low,high", [
    (11, 8, .4, .65), (30, 60, .4, .65), (30, 0, .4, .65), (30, 9, .1, .3),
    (30, 9, .5, .5), (30, 9, .4, .96),
])
def test_no_lift_on_unsupported_inputs(count, width, low, high):
    rows = [_row(v, v) for v in ([low, high] * count)[:count]]
    before = deepcopy(rows)
    assert _calibrate_distant_eyes(rows, [width] * count) is None
    assert rows == before


def test_partial_coverage_and_sustained_asymmetry_are_not_winks_to_correct():
    rows = [_row(.65, .4) for _ in range(16)] + [{} for _ in range(18)]
    assert _calibrate_distant_eyes(rows, [12.] * len(rows)) is None
    assert _calibrate_distant_eyes(rows[:16], [12.] * 16) is None
