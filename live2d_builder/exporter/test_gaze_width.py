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
