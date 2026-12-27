from types import SimpleNamespace

import pytest

from drivers.face_tracker.mediapipe_tracker import ARKIT_BLENDSHAPES, _learned_blendshapes
from drivers.face_tracker.blendshape_mapper import BlendShapeMapper


def categories():
    return [SimpleNamespace(category_name=name, score=.25)
            for name in ARKIT_BLENDSHAPES if name != "tongueOut"]


def test_crop_returns_landmark_coordinates_and_depth_in_source_space():
    from drivers.face_tracker.mediapipe_tracker import _TasksFace, _restore_crop
    face = _TasksFace([SimpleNamespace(x=.25, y=.5, z=-.12)])
    point = _restore_crop(face, (100, 40, 200), (600, 400)).landmark[0]
    assert (point.x, point.y, point.z) == pytest.approx((.25, .35, -.04))


def test_tasks_scores_preserve_all_supported_coefficients_and_report_no_tongue():
    value = _learned_blendshapes(categories() + [SimpleNamespace(category_name="_neutral", score=.9)])
    assert len(value) == 52
    assert value["tongueOut"] == 0
    assert all(value[name] == .25 for name in ARKIT_BLENDSHAPES if name != "tongueOut")


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), -.01, 1.01, True, "0.5"])
def test_invalid_learned_scores_require_explicit_geometry_fallback(bad):
    values = categories()
    values[0].score = bad
    assert _learned_blendshapes(values) is None


def test_partial_or_duplicate_scores_cannot_pass_as_complete_prediction():
    values = categories()
    assert _learned_blendshapes(values[:-1]) is None
    assert _learned_blendshapes(values + values[:1]) is None


def test_signed_mapping_has_neutral_zero_and_full_expression_range():
    mapper = BlendShapeMapper()
    rest = mapper.map_to_live2d_params({})
    assert [rest[key] for key in ("ParamMouthForm", "ParamBrowLY", "ParamBrowRY")] == [0, 0, 0]
    sad = mapper.map_to_live2d_params({"mouthFrownLeft": 1, "mouthFrownRight": 1, "browDownLeft": 1})
    assert sad["ParamMouthForm"] == sad["ParamBrowLY"] == -1


def test_tasks_adapter_enables_real_scores_and_keeps_monotonic_clip_time(monkeypatch):
    import sys
    import numpy as np
    from drivers.face_tracker import mediapipe_tracker as module
    seen = {}

    class Options:
        def __init__(self, **kwargs):
            seen.update(kwargs)

    class Landmarker:
        @staticmethod
        def create_from_options(options):
            return Landmarker()

        def detect_for_video(self, image, timestamp):
            seen.setdefault("timestamps", []).append(timestamp)
            return SimpleNamespace(face_landmarks=[], face_blendshapes=[])

    vision = SimpleNamespace(FaceLandmarkerOptions=Options, FaceLandmarker=Landmarker,
                             RunningMode=SimpleNamespace(VIDEO="VIDEO"))
    python = SimpleNamespace(BaseOptions=lambda **kw: kw, vision=vision)
    monkeypatch.setitem(sys.modules, "mediapipe.tasks", SimpleNamespace(python=python))
    monkeypatch.setitem(sys.modules, "mediapipe.tasks.python", python)
    monkeypatch.setattr(module, "_find_face_landmarker_model", lambda: "local.task")
    monkeypatch.setattr(module, "np", np)
    mp = SimpleNamespace(Image=lambda **kw: kw, ImageFormat=SimpleNamespace(SRGB="RGB"))
    mesh = module._TasksFaceMesh(mp, .5, .5)
    image = np.zeros((8, 8, 3), dtype=np.uint8)
    mesh.process(image, 0)
    mesh.process(image, 0)
    mesh.process(image, 30)
    assert seen["output_face_blendshapes"] is True
    assert seen["timestamps"] == [1, 2, 30]
    with pytest.raises(ValueError):
        mesh.process(image, -1)
