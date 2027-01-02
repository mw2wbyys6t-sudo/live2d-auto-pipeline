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
            if group["id"].startswith("HairPitch"):
                assert sources == ["ParamAngleY"]
                assert [o["id"] for o in group["outputs"]] == ["Param" + group["id"]]
            else:
                assert "ParamAngleY" not in sources


def test_exported_pitch_response_in_native_solver(tmp_path):
    """Feed generated physics3 to the production native evaluator."""
    import json
    import math
    import os
    from pathlib import Path
    import subprocess

    import pytest
    from live2d_builder.physics.config import PhysicsBuilder

    root = Path(__file__).resolve().parents[2]
    configured = os.environ.get("PYGMALION_STUDIO_BINARY")
    binary = Path(configured) if configured else (
        root / "native/studio/target/debug" /
        ("pygmalion-studio.exe" if os.name == "nt" else "pygmalion-studio"))
    if not binary.is_file():
        pytest.skip("Native integration requires a built pygmalion-studio binary")
    builder = PhysicsBuilder()
    builder.build_hair_physics(["hair_front", "hair_back", "hair_back_right"])
    document = builder.to_physics3_json()
    output_ids = [
        "ParamHairPitch", "ParamHairPitchBack", "ParamHairPitchSide",
        "ParamHairSwing", "ParamHairSwingBack", "ParamHairSwingSideR",
    ]
    ids = {entry["Source"]["Id"] for chain in document["PhysicsSettings"]
           for entry in chain["Input"]} | set(output_ids)
    ids |= {entry["Destination"]["Id"] for chain in document["PhysicsSettings"]
            for entry in chain["Output"]}
    ranges = {key: {"min": -1 if key.startswith("ParamHairPitch") else -30,
                    "max": 1 if key.startswith("ParamHairPitch") else 30,
                    "default": 0} for key in ids}
    for motion, frames, expected_peak in [
        ("cycle", 60, 30), ("cycle", 105, 10),
        ("nod", 48, 37), ("nod", 72, 19), ("nod", 96, 21),
    ]:
        inputs = []
        for frame in range(-120, 241):
            phase = math.pi * frame / frames
            value = (22.5 * math.sin(phase) ** 2 if motion == "nod"
                     else 30 * math.sin(2 * phase))
            inputs.append({"ParamAngleY": value if 0 < frame < frames else 0})
        request = tmp_path / f"{motion}-{frames}.json"
        output = tmp_path / f"{motion}-{frames}-result.json"
        request.write_text(json.dumps({
            "physics": document, "ranges": ranges, "frames": inputs, "dt": 1 / 60,
        }), encoding="utf-8")
        subprocess.run([str(binary), "--simulate-physics", str(request), str(output)],
                       check=True, cwd=root, capture_output=True, text=True, timeout=30)
        data = json.loads(output.read_text(encoding="utf-8"))[120:]
        samples = [[row.get(key, 0) for key in output_ids] for row in data]
        pitch = [abs(row[0]) for row in samples]
        assert all(row[3:] == [0, 0, 0] for row in samples)
        for channel in (1, 2):
            motion_range = [abs(row[channel]) for row in samples]
            assert .01 < max(motion_range) < 1
            assert motion_range[-1] < .001
        assert any(abs(row[1] - row[2]) > .001 for row in samples)
        if motion == "nod":
            assert .03 < max(pitch) < .22
        else:
            assert .08 < max(pitch) < .5
        assert abs(pitch.index(max(pitch)) - expected_peak) <= 6
        last = max(i for i, v in enumerate(pitch) if v > max(pitch) * .05)
        assert 35 <= last - frames <= 70
        assert pitch[-1] < .001


def test_long_hair_pitch_preserves_attachment_roll_and_horizontal_swing():
    rect = (0, 0, 100, 500)
    for part in ("Back", "SideL", "SideR"):
        swing = "ParamHairSwing" + part
        pitch = "ParamHairPitch" + ("Back" if part == "Back" else "Side")
        params = {key: ParameterSpec(key) for key in (swing, "ParamAngleZ")}

        def sample():
            return _profile_grids("hair_sway", (swing,), rect, 3, 9, rect, params,
                                  {"gravity_follow": True})

        _, original = sample()
        params[pitch] = ParameterSpec(pitch, minimum=-1, maximum=1)
        axes, grids = sample()
        assert [key for key, _ in axes] == [swing, pitch, "ParamAngleZ"]
        assert len(grids) == 27
        for i, grid in enumerate(grids):
            neutral = original[(i // 9) * 3 + i % 3].points
            assert grid.points[:9] == neutral[:9]
            for (x, y), (x0, y0) in zip(grid.points, neutral):
                assert x == x0 and abs(y - y0) <= 12.00001
            assert grid.points[-1][1] == neutral[-1][1] + (1 - (i // 3) % 3) * 12


def test_back_and_side_pitch_writers_follow_layer_presence():
    from live2d_builder.physics.config import PhysicsBuilder

    for layers, expected in [
        (["hair_front"], ["HairPitch"]),
        (["hair_back"], ["HairPitchBack"]),
        (["hair_back_right", "hair_back_left"], ["HairPitchSide"]),
        (["hair_back", "hair_back_right"], ["HairPitchBack", "HairPitchSide"]),
    ]:
        groups = PhysicsBuilder().build_hair_physics(layers)["groups"]
        assert [g["id"] for g in groups if g["id"].startswith("HairPitch")] == expected
