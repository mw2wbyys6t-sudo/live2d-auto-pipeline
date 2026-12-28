import pytest

from live2d_builder.exporter.moc3_pipeline import _apply_head


@pytest.mark.parametrize("direction", [-1, 1])
def test_cubism_yaw_and_pitch_directions(direction):
    opts = {"head": (50, 50, 5, 4, 1000),
            "head_angles": {"angle_x": 30, "angle_y": 30}}
    pivot = [(50, 50)]
    assert _apply_head(pivot, {"angle_x": direction}, opts)[0] == pytest.approx(
        (50 + direction * 2.5, 50))
    assert _apply_head(pivot, {"angle_y": direction}, opts)[0] == pytest.approx(
        (50, 50 - direction * 2))
    opts["face_rect"] = (20, 20, 80, 80)
    points = [(20, 50), (50, 50), (80, 50)]
    assert _apply_head(points, {}, opts) == points
    left, centre, right = _apply_head(points, {"angle_x": direction}, opts)
    assert direction * (centre[0] - (left[0] + right[0]) / 2) > 0
    assert left[0] < centre[0] < right[0]
