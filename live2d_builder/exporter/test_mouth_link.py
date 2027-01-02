import pytest

from live2d_builder.exporter.moc3_model import ParameterSpec
from live2d_builder.exporter.moc3_pipeline import (
    _mouth_deform, _mouth_cavity_deform, _opacity_keyforms, _profile_grids,
)


def test_synthetic_cavity_stays_hidden_until_reference_grid_contracts():
    pid = "ParamMouthOpenY"
    params = {pid: ParameterSpec(pid, 0, 1, 0)}
    axes, keys = _opacity_keyforms("mouth_cavity", params, [], {"mouth_cavity": 0})
    assert axes == ((pid, (0, .08, .16, 1)),)
    assert [k.opacity for k in keys] == [0, 0, 1, 1]
    assert _opacity_keyforms("mouth_cavity", params, [], {"mouth_cavity": 1}) is None


def test_cavity_grid_axis_keys_and_hidden_reference():
    op = "ParamMouthOpenY"
    params = {op: ParameterSpec(op, 0, 1, 0)}
    for pid in ("ParamMouthForm", "ParamMouthSize"):
        params[pid] = ParameterSpec(pid, -1, 1, 0)
    box = (0, 0, 20, 12)
    axes, grids = _profile_grids("mouth_cavity", [op], box, 3, 2, box,
                                 params, {"rest_opacity": 0, "lip_rect": (2, 0, 18, 3)})
    assert [list(keys) for _, keys in axes] == [[0, .08, 1], [-1, 0, 1], [-1, 0, 1]]
    assert len(grids) == 27
    assert all(grid.points == grids[0].points for grid in grids[::3])
    axes, grids = _profile_grids("mouth_cavity", [op], box, 3, 2, box, params, {})
    assert len(axes) == 1 and len(grids) == 2


@pytest.mark.parametrize("form,size", [(-1, 1), (1, -1), (0, 0)])
def test_cavity_follows_lip_corners(form, size):
    lips, box = (2, 0, 18, 4), (0, 0, 20, 12)
    values = dict(open=1, form=form, size=size)
    line = _mouth_deform([(2, 0), (18, 0)], lips, lips, values, {})
    cavity = _mouth_cavity_deform([(0, 0), (20, 0)], box, box, values,
                                  dict(lip_rect=lips, rest_opacity=0))
    assert cavity == line
    assert abs(line[0][1]) <= 1.92


def test_thin_lip_cavity_joins_ink_and_rounds_lower_corners():
    lip = (2, 0, 17, 5)
    box = (0, 3, 19, 18)
    opts = dict(lip_rect=lip, rest_opacity=0, thin_lip=True)
    points = [(9.5, 3), (0, 18), (9.5, 18), (19, 18)]
    assert _mouth_cavity_deform(points, box, box, {"open": 0}, opts) == points
    heights = []
    for value in (.08, .4, 1):
        top, left, bottom, right = _mouth_cavity_deform(
            points, box, box, {"open": value}, opts)
        assert top[1] == 2.5
        assert top[1] < left[1] == right[1] < bottom[1] < 18
        heights.append(bottom[1])
    assert heights[0] < heights[1] < heights[2]


@pytest.mark.parametrize("form", [-1, 0, 1])
@pytest.mark.parametrize("size", [-1, 0, 1])
def test_thin_lip_opening_keeps_round_floor_and_tapers_near_corners(form, size):
    box = (0, 3, 20, 18)
    options = dict(lip_rect=(2, 0, 18, 5), rest_opacity=0, thin_lip=True)
    points = [(x, y) for y in (3, 18) for x in range(0, 21, 5)]
    previous = [0.] * 5
    for value in (.08, .3, .6, 1.):
        grid = _mouth_cavity_deform(
            points, box, box, dict(open=value, form=form, size=size), options)
        heights = [b[1] - a[1] for a, b in zip(grid[:5], grid[5:])]
        assert all(h > p for h, p in zip(heights, previous))
        assert heights == pytest.approx(heights[::-1])
        assert heights[1] > .9 * heights[2]
        previous = heights
    assert .5 < heights[0] / heights[2] < .7

def test_closed_line_yields_to_synthetic_cavity_only():
    op = "ParamMouthOpenY"
    params = {op: ParameterSpec(op, 0, 1, 0)}
    line = [(0, 0), (10, 0), (5, 3)]
    hidden = {"mouth_cavity": 0}
    _, keys = _opacity_keyforms("mouth", params, line, hidden)
    _, cavity = _opacity_keyforms("mouth_cavity", params, line, hidden)
    assert [a.opacity + b.opacity for a, b in zip(keys, cavity)] == [1.0] * 4
    assert _opacity_keyforms("mouth", params, line, {}) is None
    assert _opacity_keyforms("mouth", params, line, {"mouth_cavity": 1}) is None
    assert _opacity_keyforms("mouth", params, [*line, (0, 14)], hidden) is None
