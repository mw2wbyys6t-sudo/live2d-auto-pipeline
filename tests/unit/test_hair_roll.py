from live2d_builder.exporter.moc3_model import ParameterSpec
from live2d_builder.exporter.moc3_pipeline import _profile_grids


def test_long_hair_roll_keeps_roots_and_neutral_swing():
    rect = (0, 0, 100, 300)
    params = {key: ParameterSpec(key) for key in ("ParamHairSwingBack", "ParamAngleZ")}

    def sample(enabled):
        return _profile_grids("hair_sway", ("ParamHairSwingBack",), rect, 3, 4,
                              rect, params, {"gravity_follow": enabled})

    _, original = sample(False)
    axes, grids = sample(True)
    assert len(axes) == 2 and len(grids) == 9
    assert [g.points for g in grids[3:6]] == [g.points for g in original]
    assert all(g.points[:3] == original[1].points[:3] for g in grids)
    assert grids[1].points[-1][0] < 100 < grids[7].points[-1][0]
    assert grids[1].points[-1][1] == grids[7].points[-1][1] < 300
    del params["ParamAngleZ"]
    assert sample(True) == sample(False)
