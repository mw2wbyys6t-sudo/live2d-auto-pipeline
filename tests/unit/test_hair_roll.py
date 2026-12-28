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


def test_exported_pitch_response_in_web_solver():
    """Feed the actual generated physics document to the TypeScript player solver."""
    import json
    from pathlib import Path
    import shutil
    import subprocess

    import pytest
    from live2d_builder.physics.config import PhysicsBuilder

    node = shutil.which("node")
    if not node or int(subprocess.check_output([node, "-p", "process.versions.node.split('.')[0]"])) < 23:
        pytest.skip("TypeScript playback test requires Node 23+")
    builder = PhysicsBuilder()
    builder.build_hair_physics(["hair_front", "hair_back", "hair_back_right"])
    script = """
        import {readFileSync} from 'node:fs';
        import {parsePhysics3, PhysicsEngine} from './web/lib/live2d-physics.ts';
        const physics = new PhysicsEngine(parsePhysics3(JSON.parse(readFileSync(0, 'utf8'))));
        const values = {};
        const io = {
            read: key => values[key] ?? 0,
            range: key => ({min: key.startsWith('ParamHairPitch') ? -1 : -30,
                            max: key.startsWith('ParamHairPitch') ? 1 : 30, default: 0}),
            write: (key, value) => {values[key] = value},
        };
        const frames = Number(process.argv[1]);
        const samples = [];
        for (let frame = -120; frame <= 240; frame++) {
            const phase = Math.PI * frame / frames;
            const input = process.argv[2] === 'nod' ? 22.5 * Math.sin(phase) ** 2 : 30 * Math.sin(2 * phase);
            values.ParamAngleY = frame > 0 && frame < frames ? input : 0;
            physics.step(1 / 60, io);
            if (frame >= 0) samples.push([
                values.ParamHairPitch, values.ParamHairPitchBack, values.ParamHairPitchSide,
                values.ParamHairSwing, values.ParamHairSwingBack, values.ParamHairSwingSideR,
            ]);
        }
        console.log(JSON.stringify(samples));
    """
    for motion, frames, expected_peak in [
        ("cycle", 60, 30), ("cycle", 105, 10),
        ("nod", 48, 37), ("nod", 72, 19), ("nod", 96, 21),
    ]:
        samples = json.loads(subprocess.check_output(
            [node, "--experimental-strip-types", "--input-type=module", "-e", script, str(frames), motion],
            cwd=Path(__file__).resolve().parents[2], text=True, input=json.dumps(builder.to_physics3_json())))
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
