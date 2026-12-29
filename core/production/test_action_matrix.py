import math

import pytest

from core.production.action_matrix import action_definitions, sample
from core.production.pipeline import ACTION_NAMES


def test_all_renderable_actions_have_finite_continuous_inputs():
    definitions = action_definitions()
    assert set(definitions) == set(ACTION_NAMES) - {"desktop_pet", "human_retarget", "save_reload", "export_reimport"}
    for curves in definitions.values():
        for points in curves.values():
            assert points[0][0] == 0 and points[-1][0] == 1
            assert all(math.isfinite(sample(points, i/100)) for i in range(101))
            assert sample(points, -1) == points[0][1]
            assert sample(points, 2) == points[-1][1]


def test_sampling_retains_endpoints_without_overshoot():
    points = [(0, -1), (.5, 1), (1, 0)]
    assert sample(points, .5) == 1
    assert sample(points, .25) == 0
    assert all(-1 <= sample(points, i/100) <= 1 for i in range(101))


def test_pointer_motion_profiles_are_distinct():
    definitions = action_definitions()
    def speed(name):
        curve = definitions[name]["ParamEyeBallX"]
        return max(abs(sample(curve, i/100) - sample(curve, (i-1)/100)) for i in range(1, 101))
    assert speed("pointer_fast") > speed("pointer_continuous") > speed("pointer_slow")


def test_motion_checks_measure_actual_uncommanded_outputs_and_edges():
    import numpy as np
    from core.production.action_matrix import _edge_contacts, _physics_response
    alpha = np.zeros((20, 10), dtype=bool)
    alpha[0, -1] = True
    assert set(_edge_contacts(alpha)) == {"right", "top"}
    targets = [("Hair", "x"), ("Skirt", "y"), ("Hair", "z")]
    frames = [{"input_parameters": {"z": v}, "evaluated_parameters": {"x": 0, "y": v, "z": v}} for v in [0, 1]]
    assert _physics_response("hair_physics", targets, frames) == {"x": 0}
    assert _physics_response("clothes_physics", targets, frames) == {"y": 1}


def test_malformed_human_motion_cannot_be_reported_as_execution(tmp_path):
    import json
    from core.production.action_matrix import _motion_frames
    path = tmp_path/"motion.json"
    path.write_text(json.dumps({"Meta": {"Duration": 0}}))
    with pytest.raises(ValueError, match="duration"):
        _motion_frames(path, {}, 15)


@pytest.mark.parametrize("seconds,fps,count", [(4.133333333333334, 15, 63), (60, 60, 3601), (1.01, 30, 32)])
def test_retarget_reads_through_the_terminal_pose(tmp_path, seconds, fps, count):
    import json
    from core.production.action_matrix import _motion_frames
    path = tmp_path/"capture.motion3.json"
    curve = {"Target": "Parameter", "Id": "x", "Segments": [0, -1, 0, seconds, 1]}
    path.write_text(json.dumps({"Meta": {"Duration": seconds}, "Curves": [curve]}))
    frames = _motion_frames(path, {"x"}, fps)
    assert len(frames) == count
    assert (frames[0]["x"], frames[-1]["x"]) == (-1, 1)
    assert frames[1]["x"] == pytest.approx(-1+2/(seconds*fps))


@pytest.mark.parametrize("segments", [[0,0,0,1,float("nan")], [0,0,0,0,1], [0,0,0,3,1]])
def test_invalid_keyframes_fail_before_clamping(tmp_path, segments):
    import json
    from core.production.action_matrix import _motion_frames
    path = tmp_path/"invalid.json"
    curve = {"Target": "Parameter", "Id": "x", "Segments": segments}
    path.write_text(json.dumps({"Meta": {"Duration": 2}, "Curves": [curve]}))
    with pytest.raises(ValueError, match="finite"):
        _motion_frames(path, {"x"}, 15)


def test_parameter_samples_cover_endpoint_defaults():
    from core.production.action_matrix import parameter_samples

    for default in (0, 1):
        assert parameter_samples(0, default, 1) == [0, .25, .5, .75, 1]
    assert parameter_samples(-1, 0, 2) == [-1, -.5, 0, 1, 2]
    with pytest.raises(ValueError):
        parameter_samples(0, float("nan"), 1)


def test_parameter_scan_distinguishes_optional_and_promised_channels(monkeypatch):
    import numpy as np
    from core.production import action_matrix

    class Preview:
        def frame(self, values, pixel_format):
            return {"pixels": np.full((1, 1, 4), values["eye"]), "render_ms": 1}

    monkeypatch.setattr(action_matrix, "_rgba", lambda frame, w, h: frame["pixels"])
    metadata = {"parameters": [{"id": name, "min": 0, "max": 1, "default": 1}
                               for name in ("eye", "hair", "tail")]}
    document = {"Capabilities": {"DrivableParameters": ["eye", "hair", "missing"]}}
    rest = np.ones((1, 1, 4))
    _, summary = action_matrix.measure_parameters(Preview(), metadata, document, rest)
    assert summary["visible"] == 1
    assert summary["missing_from_core"] == ["missing"]
    assert summary["unconfirmed_claims"] == ["hair", "missing"]
    assert summary["unclaimed_inactive"] == ["tail"]
    _, unknown = action_matrix.measure_parameters(Preview(), metadata, {}, rest)
    assert unknown["unconfirmed_claims"] is None


def test_pose_control_is_checked_relative_to_each_head_pose(monkeypatch):
    import numpy as np
    from core.production import action_matrix

    class Worker:
        def frame(self, values, pixel_format):
            pixels = np.full((2, 2, 4), 255, dtype=np.uint8)
            pixels[..., 0] = 100 + 50 * values["ParamAngleX"]
            if values["ParamAngleX"] != 1:
                pixels[..., 1] = 100 + 50 * values["ParamEyeBallX"]
            return pixels

    monkeypatch.setattr(action_matrix, "_rgba", lambda frame, w, h: frame)
    metadata = {"width": 2, "height": 2, "parameters": [
        {"id": name, "min": -1, "default": 0, "max": 1}
        for name in ("ParamAngleX", "ParamAngleY", "ParamEyeBallX")]}
    report = action_matrix.measure_pose_controls(Worker(), metadata)
    assert len(report["poses"]) == 9
    assert report["weak_controls"] == ["ParamEyeBallX"]
    assert "ParamEyeLOpen" in report["missing"]
    assert not report["unstable"]


def test_physics_step_requires_delayed_peak():
    from drivers.live2d_runtime.moc3_physics_probe import _has_lag

    assert not _has_lag(2, [3, 3, 3])
    assert not _has_lag(2, [1, 1.001, 1.002])
    assert _has_lag(2, [1.9, 1.4, 1.5])


def test_combined_physics_stimulates_head_and_breath_without_writing_outputs():
    curves = action_definitions()["body_with_physics"]
    assert {"ParamBreath", "ParamAngleX", "ParamAngleZ", "ParamBodyAngleX"} <= curves.keys()
    assert not {"ParamShoulderL", "ParamShoulderR", "ParamAccessorySwing"} & curves.keys()


def test_physics_dictionary_names_and_disabled_links(tmp_path):
    import json
    from core.production.action_matrix import _physics_targets, _physics_response
    from drivers.live2d_runtime.moc3_physics_probe import _pairs

    manifest = tmp_path / "model.model3.json"
    document = {"FileReferences": {"Physics": "model.physics3.json"}}
    manifest.write_text(json.dumps(document), encoding="utf-8-sig")
    group = {"Id": "g", "Input": [], "Output": []}
    for name, weight in (("active", 100), ("disabled", 0)):
        group["Input"].append({"Source": {"Id": name, "Target": "Parameter"}, "Weight": weight})
        group["Output"].append({"Destination": {"Id": name + "Out", "Target": "Parameter"},
                                "Weight": weight})
    data = {"Meta": {"PhysicsDictionary": [{"Id": "g", "Name": "前发"}]}, "PhysicsSettings": [group]}
    (tmp_path / "model.physics3.json").write_text(json.dumps(data), encoding="utf-8-sig")
    pairs = _pairs(manifest)
    assert [(p["input"], p["output"]) for p in pairs] == [("active", "activeOut")]
    targets = _physics_targets(manifest, document)
    frames = [{"input_parameters": {}, "evaluated_parameters": {"activeOut": i}} for i in (0, 1)]
    assert _physics_response("hair_physics", targets, frames) == {"activeOut": 1}


def test_repeat_pose_detects_drift_even_when_changed_pixel_count_is_constant():
    import numpy as np
    from core.production.action_matrix import _check_repeat_pose

    defaults = {"x": 0, "eye": 1}
    seen, failures = {}, []
    pixels = np.array([[[100, 0, 0, 255], [0, 0, 0, 255]]], dtype=np.uint8)
    first, held, drift = {}, {}, {}
    _check_repeat_pose(0, {"x": .7, "eye": 1}, defaults, pixels, 1, seen, first, failures)
    _check_repeat_pose(1, {"eye": 1, "x": .7}, defaults, pixels.copy(), 1, seen, held, failures)
    assert not first and held["pose_reference"] == 0 and not failures
    _check_repeat_pose(2, {"x": .7, "eye": 1}, defaults, pixels[:, ::-1], 1, seen, drift, failures)
    assert failures == [{"reason": "repeated_pose_mismatch", "frame": 2, "reference_frame": 0}]


def test_default_pose_checks_every_return_against_rest():
    from core.production.action_matrix import _check_repeat_pose

    defaults = {"x": 0, "eye": 1}
    seen, failures = {}, []
    for index, changed in enumerate([0, 4, 0]):
        record = {}
        _check_repeat_pose(index, defaults, defaults, None, changed, seen, record, failures)
        assert record["pose_reference"] == "rest"
    assert not seen
    assert failures == [{"reason": "default_pose_mismatch", "frame": 1, "changed_pixels": 4}]


def test_blink_gaze_differentiates_closed_response_and_missing_tracking(monkeypatch):
    import numpy as np
    from core.production import action_matrix

    metadata = {"width": 2, "height": 1, "parameters": [
        {"id": name, "min": -1, "default": 0, "max": 1}
        for name in ("ParamAngleX", "ParamEyeBallX", "ParamEyeBallY")
    ] + [{"id": name, "min": 0, "default": 1, "max": 1.5}
         for name in ("ParamEyeLOpen", "ParamEyeROpen")]}
    monkeypatch.setattr(action_matrix, "_rgba", lambda frame, w, h: frame)

    class Worker:
        def frame(self, values, pixel_format):
            pixels = np.full((1, 2, 4), 255, dtype=np.uint8)
            yaw, opening = values["ParamAngleX"], values["ParamEyeLOpen"]
            assert opening == values["ParamEyeROpen"] and opening in (0, .5, 1)
            if yaw == -1 or opening and not (yaw == 1 and opening == .5):
                pixels[0, 0, 0] = 100 + values["ParamEyeBallY"] * 10
            return pixels

    report = action_matrix.measure_blink_gaze(Worker(), metadata)
    assert len(report["samples"]) == 9
    assert [(r["yaw"], r["opening"], r["reason"]) for r in report["review"]] == [
        ("min", 0., "closed_gaze_response"), ("max", .5, "no_gaze_response")]
    metadata["parameters"].pop()
    assert action_matrix.measure_blink_gaze(None, metadata)["missing"] == ["ParamEyeROpen"]
