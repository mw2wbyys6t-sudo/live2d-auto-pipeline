"""Regressions for the default generated physics. The Core probe checks real motion."""
from live2d_builder.physics.config import PhysicsBuilder, prune_physics_to_parameters


def _settings(h):
    builder = PhysicsBuilder()
    names = ["hair_front", "hair_back", "hair_side_L", "hair_side_R", "skirt", "skirt_hem_L"]
    heights = {name: h for name in names}
    builder.build_hair_physics(names[:4], heights)
    builder.build_body_physics()
    builder.build_skirt_physics(names[4:], heights)
    builder.build_accessory_physics(["ribbon"])
    builder.build_ear_tail_physics(True, True)
    return {g["Id"]: g for g in builder.to_physics3_json()["PhysicsSettings"]}


def test_tall_art_keeps_taper_and_velocity_limits_on_both_sides():
    short, long = _settings(42), _settings(1200)
    for name in ("HairSideL", "HairSideR", "HairBack", "Skirt", "SkirtHem", "HairFront"):
        a, b = (table[name]["Vertices"] for table in (short, long))
        assert a[0]["Radius"] == b[0]["Radius"] == 0
        assert len(a) == len(b) >= 3
        for i, (s, t) in enumerate(zip(a[1:], b[1:])):
            assert 0 < s["Radius"] < t["Radius"]
            assert 0 < s["Mobility"] <= t["Mobility"] <= round(.90 - .045 * i, 3)
            assert s["Delay"] == t["Delay"]
            assert t["Position"]["Y"] == round(sum(x["Radius"] for x in b[:i+2]), 3)
        assert a[1]["Mobility"] < b[1]["Mobility"]
        assert b[1]["Mobility"] > b[-1]["Mobility"]
    assert long["HairSideL"]["Vertices"] == long["HairSideR"]["Vertices"]


def test_pivot_motion_exercises_swing_without_rewriting_unrelated_axes():
    profile = _settings(200)
    def axis(group, param):
        return next(i["Type"] for i in profile[group]["Input"] if i["Source"]["Id"] == param)
    for group in ("BodyBounce", "AnimalEars", "Accessory"):
        assert axis(group, "ParamAngleY") == "X"
    assert axis("BodyBounce", "ParamBodyAngleY") == axis("Tail", "ParamBodyAngleY") == "X"
    for group in ("Skirt", "SkirtHem"):
        assert axis(group, "ParamBodyAngleZ") == "X"
    assert axis("HairBack", "ParamAngleZ") == "Angle"
    assert axis("Tail", "ParamBodyAngleZ") == "Angle"
    segment = profile["BodyBounce"]["Vertices"][1]
    assert segment["Position"]["Y"] == segment["Radius"] == 6.
    assert segment["Delay"] == .86 and segment["Mobility"] == .79


def test_default_projection_does_not_add_body_chains_to_incompatible_models():
    builder = PhysicsBuilder()
    builder.build_body_physics()
    builder.build_skirt_physics(["skirt"])
    doc = builder.to_physics3_json()
    selected = prune_physics_to_parameters(doc, [{"Id": "ParamBodyAngleZ"}, {"Id": "ParamSkirtSwing"}])
    assert len(selected["PhysicsSettings"]) == 1
    group = selected["PhysicsSettings"][0]
    assert group["Id"] == "Skirt"
    assert [(x["Source"]["Id"], x["Type"]) for x in group["Input"]] == [("ParamBodyAngleZ", "X")]
    assert [x["Destination"]["Id"] for x in group["Output"]] == ["ParamSkirtSwing"]
