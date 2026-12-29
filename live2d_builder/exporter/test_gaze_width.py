import pytest

from live2d_builder.exporter.moc3_pipeline import _eye_track_width


@pytest.mark.parametrize("iris,eye,expected", [
    (16, 30, 22.5),
    (10, 80, 15.5),
    (29, 30, 29),
    (16, 0, 16),
])
def test_gaze_width_limits_and_fallback(iris, eye, expected):
    assert _eye_track_width(iris, eye) == pytest.approx(expected)


@pytest.mark.parametrize("bone", ["Eyeball_L", "Eyeball_R"])
def test_gaze_positive_y_looks_up(bone):
    from live2d_builder.exporter.moc3_pipeline import ParameterSpec, eye_track_keyforms

    params = {key: ParameterSpec(parameter_id=key, minimum=-1, maximum=1, default=0)
              for key in ("ParamEyeBallX", "ParamEyeBallY")}
    mesh = {"weights": {"bone_names": [bone], "weights": [[1], [1]]}}
    vertices = [(0, 0), (10, 8)]
    axes, shapes = eye_track_keyforms(mesh, vertices, params)
    xs, ys = (values for _, values in axes)

    def point(x, y):
        return shapes[xs.index(x) + len(xs) * ys.index(y)].vertices[0]

    assert point(0, 0) == (0, 0)
    assert point(0, 1)[1] < 0 < point(0, -1)[1]
    assert point(-1, 0)[0] < 0 < point(1, 0)[0]
    assert point(1, 1) == (point(1, 0)[0], point(0, 1)[1])


def test_closed_eye_fades_only_with_matching_lid_and_preserves_gaze():
    from dataclasses import replace
    from live2d_builder.exporter.moc3_model import KeyformShape, MeshSpec, ParameterSpec
    from live2d_builder.exporter.moc3_pipeline import _fade_closed_eyes

    pid = "ParamEyeLOpen"
    params = {pid: ParameterSpec(parameter_id=pid, minimum=0, maximum=1, default=1)}
    white = MeshSpec("eyewhite_left", [(0, 0)], [], [], deformer_id="EyeBlink_L")
    lid = replace(white, mesh_id="eyelid_left", deformer_id="HeadRig")
    axes = (("ParamEyeBallX", (-1, 1)), ("ParamEyeBallY", (-1, 1)))
    shapes = [KeyformShape(i, [(i, 0)], opacity=.8) for i in range(4)]
    iris = replace(white, mesh_id="irides_left", keyform_axes=axes, keyform_shapes=shapes)
    assert _fade_closed_eyes([white, iris], params) == [white, iris]
    a, b, c = _fade_closed_eyes([white, iris, lid], params)
    assert c == lid
    assert [s.opacity for s in a.keyform_shapes] == [0, 1, 1]
    assert b.keyform_axes == axes + ((pid, (0, .12, 1)),)
    assert [s.opacity for s in b.keyform_shapes] == [0] * 4 + [.8] * 8
    assert [s.vertices for s in b.keyform_shapes] == [s.vertices for s in shapes] * 3


def test_clipped_gaze_shares_aperture_pivot_during_blink():
    from dataclasses import replace
    from live2d_builder.exporter.moc3_model import KeyformShape, MeshSpec, ParameterSpec
    from live2d_builder.exporter.moc3_pipeline import _fade_closed_eyes

    pid = "ParamEyeROpen"
    params = {pid: ParameterSpec(pid, 0, 1, 1)}
    white = MeshSpec("eyewhite_right", [(0, 10), (8, 20)], [], [], deformer_id="EyeBlink_R")
    lid = replace(white, mesh_id="eyelid_right", deformer_id="HeadRig")
    axes = (("ParamEyeBallX", (-1, 1)), ("ParamEyeBallY", (-1, 1)))
    shapes = [KeyformShape(i, [(i, 14), (i, 16.2)]) for i in range(4)]
    iris = replace(white, mesh_id="irides_right", masks=(white.mesh_id,),
                   keyform_axes=axes, keyform_shapes=shapes)
    glint = replace(iris, mesh_id="eye_highlight_R", vertices=[(1, 14)])
    other = replace(iris, mesh_id="eye_pupil_R", masks=("hair_front",))
    _, _, a, b, c = _fade_closed_eyes([white, lid, iris, glint, other], params)
    assert a.keyform_shapes == b.keyform_shapes
    for i, shape in enumerate(shapes):
        mid = a.keyform_shapes[i+4].vertices
        assert mid[0][0] == i and mid[0][1] < 14
        assert mid[1] == (i, 16.2)
        assert a.keyform_shapes[i+8].vertices == shape.vertices
        assert c.keyform_shapes[i+4].vertices == shape.vertices


@pytest.mark.parametrize("yaw", [-1, 1])
def test_eye_foreshortening_follows_screen_position_not_parameter_name(yaw):
    from live2d_builder.exporter.moc3_pipeline import _eye_deform, _eye_yaw_side

    left, right = (0, 0, 10, 8), (18, 0, 28, 8)
    for eye, peer in ((left, right), (right, left)):
        options = {"eye_side": _eye_yaw_side(eye, peer)}
        points = [(eye[0], 4), (eye[2], 4)]
        a, b = _eye_deform(points, eye, eye, {"yaw": yaw}, options)
        if eye == (right if yaw > 0 else left):
            assert eye[0] < a[0] < b[0] < eye[2]
        else:
            assert [a, b] == points
    assert _eye_yaw_side(left, (8, 0, 20, 8)) == 0
