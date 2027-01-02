import json

import numpy as np
import pytest
from PIL import Image

from live2d_builder.exporter.moc3_model import KeyformShape, MeshSpec, ParameterSpec
from live2d_builder.studio_bindings import Adjustment, load_studio_bindings


def load(path, body, parts=None):
    image = Image.new("RGBA", (100, 200), "white")
    (path / "studio-bindings.json").write_text(
        json.dumps({"body": body, "parts": parts or {}}), encoding="utf8")
    return load_studio_bindings(path, {"face": image, "clothes_top": image})


def triangle(name="face", **kw):
    return MeshSpec(name, [[-20., -20.], [20., -20.], [20., 20.]], [[0, 1, 2]],
                    [[0, 0], [1, 0], [1, 1]], **kw)


def test_default_and_deleted_edits_take_original_path(tmp_path):
    assert load_studio_bindings(tmp_path, {}) is None
    zero = {"turn": 0, "pin": 0, "bend": 0, "density": None,
            "lattice": {"keyform_deltas": np.zeros((9, 9, 2)).tolist()}}
    assert load(tmp_path, zero, {"face": {"density": "Standard"}, "deleted": {"turn": 4}}) is None
    plan = load(tmp_path, {"density": "Low"}, {"face": {"density": "Standard"}})
    assert plan.scales == {"clothes_top": .72}


@pytest.mark.parametrize("bad", [{"turn": 92}, {"bend": float("nan")}, {"density": "medium"},
                                {"pin": 1.1}, {"lattice": {"keyform_deltas": [0]}}])
def test_invalid_artist_data_fails_before_compile(tmp_path, bad):
    with pytest.raises(ValueError):
        load(tmp_path, bad)


def test_body_rotation_uses_pixels_and_part_pinning_anchors_top():
    points = np.array([[50., 0.], [100., 100.], [50., 200.]])
    bounds = (0, 0, 100, 200)
    rotation = Adjustment.read({"turn": 90.})
    np.testing.assert_allclose(rotation.offsets(points, bounds)[4],
                               [[100, 100], [-50, 50], [-100, -100]], atol=1e-6)
    pin = Adjustment.read({"pin": 1., "bend": .2})
    assert pin.offsets(points, bounds)[4, 0, 0] == 0.
    assert pin.offsets(points, bounds)[4, 2, 0] == 20.


def test_nine_poses_compose_with_expression_axes_and_keep_uvs(tmp_path):
    grid = np.zeros((9, 9, 2))
    grid[5, :, 0] = .03
    grid[1, :, 1] = .02
    plan = load(tmp_path, {}, {"face": {"lattice": {"keyform_deltas": grid.tolist()}}})
    vertices = triangle().vertices
    face = triangle(keyform_parameter_id="Blink", keyform_shapes=[
        KeyformShape(0., vertices, opacity=0.), KeyformShape(1., vertices, opacity=1.)])
    sleeve = triangle("clothes_top")
    params = {pid: ParameterSpec(pid) for pid in ("ParamAngleX", "ParamAngleY")}
    result, untouched = plan.bake([face, sleeve], 100, 200, params)
    assert untouched is sleeve and result.uvs == face.uvs and result.vertices == vertices
    assert [axis[0] for axis in result.keyform_axes] == ["Blink", "ParamAngleX", "ParamAngleY"]
    assert len(result.keyform_shapes) == 18
    assert [k.opacity for k in result.keyform_shapes] == [0., 1.] * 9
    assert result.keyform_shapes[10].vertices[0] == [-17., -20.]
    assert result.keyform_shapes[3].vertices[0] == [-20., -16.]
    assert result.keyform_shapes[8].vertices == vertices


def test_generated_neck_mesh_inherits_parent_edits(tmp_path):
    plan = load(tmp_path, {}, {"clothes_top": {"bend": .1}})
    mesh = triangle("clothes_top_neck")
    result, = plan.bake([mesh], 100, 200, {})
    assert result.vertices[0][0] == pytest.approx(-18.4)
    assert not result.keyform_shapes and mesh.vertices[0][0] == -20.


@pytest.mark.parametrize("angle", [-15., 1.5, 12., 90.])
def test_root_turn_keeps_joints_and_matches_edited_rest_pose(tmp_path, angle):
    from live2d_builder.exporter.moc3_model import RotationDeformerSpec, RotationKeyform

    grid = np.zeros((9, 9, 2))
    grid[5, :, 0] = .02
    plan = load(tmp_path, {"turn": angle}, {
        "face": {"turn": 3., "lattice": {"keyform_deltas": grid.tolist()}}})
    plan.bounds = (4., 1., 90., 185.)
    params = {key: ParameterSpec(key) for key in ("ParamAngleX", "ParamAngleY")}
    meshes = [triangle(deformer_id="Hand"), triangle("clothes_top")]
    chain = [RotationDeformerSpec("Shoulder", [RotationKeyform(0., origin=(2., 3.))]),
             RotationDeformerSpec("Hand", [RotationKeyform(0., origin=(5., 6.))],
                                  parent_deformer_id="Shoulder")]
    expected = plan.bake(meshes, 100, 200, params)
    attached, controls = plan.wrap_turn(meshes, chain, 100, 200)
    new = plan.bake(attached, 100, 200, params, wrapped=True)
    assert new[0].deformer_id == "Hand" and new[1].deformer_id == "StudioBodyTurn"
    assert controls[1] is chain[1] and controls[0].keyforms == chain[0].keyforms
    assert not chain[0].parent_deformer_id
    assert controls[0].parent_deformer_id == controls[2].deformer_id
    key, = controls[2].keyforms
    assert key.angle == angle and key.origin == (-3., -7.)
    assert plan.applied == ["face", "clothes_top"] and plan.animated == ["face"]
    assert new[1].vertices == meshes[1].vertices
    c, s = np.cos(np.deg2rad(angle)), np.sin(np.deg2rad(angle))
    def placed(points):
        return (np.asarray(points) - key.origin) @ [[c, s], [-s, c]] + key.origin
    for a, b in zip(expected, new):
        assert a.uvs == b.uvs and a.triangles == b.triangles
        np.testing.assert_allclose(placed(b.vertices), a.vertices, atol=1e-8)
        assert len(a.keyform_shapes) == len(b.keyform_shapes)
        for old, form in zip(a.keyform_shapes, b.keyform_shapes):
            np.testing.assert_allclose(placed(form.vertices), old.vertices, atol=1e-8)


def test_pinned_turn_remains_nonrigid(tmp_path):
    plan = load(tmp_path, {"turn": 6., "pin": .4})
    meshes = [triangle()]
    assert not plan.rigid_turn
    assert plan.wrap_turn(meshes, [], 100, 200) == (meshes, [])
    assert plan.bake(meshes, 100, 200, {}, wrapped=True) == plan.bake(meshes, 100, 200, {})
