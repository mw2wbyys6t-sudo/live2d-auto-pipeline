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
