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


def test_pitch_bends_only_front_hair_vertically_with_fixed_roots():
    rect = (0, 0, 100, 100)
    for key in ("ParamHairSwing", "ParamHairSwingFrontL", "ParamHairSwingFrontR",
                "ParamHairSwingBack", "ParamHairSwingSideR"):
        params = {key: ParameterSpec(key)}
        before = _profile_grids("hair_sway", (key,), rect, 3, 4, rect, params, {})
        params["ParamHairPitch"] = ParameterSpec("ParamHairPitch", minimum=-1, maximum=1)
        axes, grids = _profile_grids("hair_sway", (key,), rect, 3, 4, rect, params, {})
        if key in ("ParamHairSwingBack", "ParamHairSwingSideR"):
            assert (axes, grids) == before
            continue
        assert axes[1][0] == "ParamHairPitch"
        assert [g.points for g in grids[3:6]] == [g.points for g in before[1]]
        assert all(g.points[:3] == grids[4].points[:3] for g in grids)
        assert grids[1].points[-1] == (100, 104)
        assert grids[7].points[-1] == (100, 96)


def test_pitch_chain_has_one_writer_and_no_lateral_input():
    from live2d_builder.physics.config import PhysicsBuilder

    for layers in (["hair_front"], ["hair_front_left", "hair_front_right"], ["hair_back"]):
        groups = PhysicsBuilder().build_hair_physics(layers)["groups"]
        pitch = [g for g in groups if g["id"] == "HairPitch"]
        assert len(pitch) == int(layers != ["hair_back"])
        for group in groups:
            sources = [i["id"] for i in group["inputs"]]
            if group in pitch:
                assert sources == ["ParamAngleY"]
                assert [o["id"] for o in group["outputs"]] == ["ParamHairPitch"]
            else:
                assert "ParamAngleY" not in sources
