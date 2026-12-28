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
