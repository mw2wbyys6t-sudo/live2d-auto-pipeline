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
