"""Unit tests for commercial 60fps physics3, atomic Exp3, 60fps Animation, and vtube.json exporters."""
from __future__ import annotations

import json
from pathlib import Path

from core.segment_engine.standard_hierarchy import (
    build_standard_hierarchy_and_cdi3,
    write_commercial_runtime_pack,
)
from live2d_builder.blendshapes.expressions import (
    ATOMIC_EXPRESSION_SWITCHES,
    ExpressionBuilder,
)
from live2d_builder.exporter.vtube_json import (
    build_vtube_json,
    build_vts_expression_hotkeys,
)
from live2d_builder.motion.motion3 import (
    Motion3Builder,
    dumps_motion,
    validate_motion3_document,
)
from live2d_builder.physics.config import PhysicsBuilder, validate_physics_dag
from live2d_builder.validator.model_validator import ModelValidator


def test_commercial_physics3_60fps_tapered_dag_and_micro_physics(tmp_path: Path):
    layers = [
        "hair_front",
        "hair_side_L",
        "hair_side_R",
        "hair_back",
        "face",
        "eyewhite_left",
        "eyewhite_right",
        "clothes_top",
        "skirt",
        "skirt_hem_L",
        "cat_ears",
        "tail",
    ]
    heights = {
        "hair_front": 140.0,
        "hair_side_L": 240.0,
        "hair_side_R": 240.0,
        "hair_back": 520.0,
        "skirt": 320.0,
    }
    doc = PhysicsBuilder(fps=60).build_commercial_profile(
        layers, layer_heights=heights, controller_driven=True
    )

    assert doc["Version"] == 3
    assert doc["Meta"]["Fps"] == 60
    ok, errs = validate_physics_dag(doc)
    assert ok, errs

    by_id = {s["Id"]: s for s in doc["PhysicsSettings"]}
    # Controller -> Driven stage
    assert {"CtrlHeadX", "CtrlHeadY", "CtrlHeadZ"} <= set(by_id)
    assert by_id["CtrlHeadX"]["Input"][0]["Source"]["Id"] == "AngleX"
    assert by_id["CtrlHeadX"]["Output"][0]["Destination"]["Id"] == "ParamAngleX"
    # Facial micro-physics
    assert {"EyePhysicsL", "EyePhysicsR", "CheekBounce", "ChestBounce"} <= set(by_id)
    # Side hair & tapered Radius/Delay on HairBack
    assert {"HairFront", "HairSideL", "HairSideR", "HairBack", "Skirt", "SkirtHem", "AnimalEars", "Tail"} <= set(by_id)
    hb_verts = by_id["HairBack"]["Vertices"]
    assert hb_verts[0]["Radius"] == 0
    # Radii and delays strictly taper down from root segment to tip segment
    radii = [v["Radius"] for v in hb_verts[1:]]
    delays = [v["Delay"] for v in hb_verts[1:]]
    assert radii[0] > radii[-1]
    assert delays[0] > delays[-1]

    # File-level ModelValidator check
    out_file = tmp_path / "model.physics3.json"
    out_file.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    v_ok, v_errs = ModelValidator().validate_physics3(str(out_file))
    assert v_ok, v_errs


def test_validate_physics_dag_catches_cycles_and_duplicate_outputs():
    cyclic = {
        "Version": 3,
        "Meta": {"PhysicsSettingCount": 2, "TotalInputCount": 2, "TotalOutputCount": 2, "VertexCount": 4},
        "PhysicsSettings": [
            {
                "Id": "A",
                "Input": [{"Source": {"Target": "Parameter", "Id": "P1"}}],
                "Output": [{"Destination": {"Target": "Parameter", "Id": "P2"}, "VertexIndex": 1}],
                "Vertices": [{"Radius": 0}, {"Radius": 5}],
            },
            {
                "Id": "B",
                "Input": [{"Source": {"Target": "Parameter", "Id": "P2"}}],
                "Output": [{"Destination": {"Target": "Parameter", "Id": "P1"}, "VertexIndex": 1}],
                "Vertices": [{"Radius": 0}, {"Radius": 5}],
            },
        ],
    }
    ok, errs = validate_physics_dag(cyclic)
    assert not ok
    assert any("cycle" in e.lower() for e in errs)

    dup = {
        "Version": 3,
        "Meta": {"PhysicsSettingCount": 2, "TotalInputCount": 2, "TotalOutputCount": 2, "VertexCount": 4},
        "PhysicsSettings": [
            {
                "Id": "A",
                "Input": [{"Source": {"Target": "Parameter", "Id": "P0"}}],
                "Output": [{"Destination": {"Target": "Parameter", "Id": "P1"}, "VertexIndex": 1}],
                "Vertices": [{"Radius": 0}, {"Radius": 5}],
            },
            {
                "Id": "B",
                "Input": [{"Source": {"Target": "Parameter", "Id": "P0"}}],
                "Output": [{"Destination": {"Target": "Parameter", "Id": "P1"}, "VertexIndex": 1}],
                "Vertices": [{"Radius": 0}, {"Radius": 5}],
            },
        ],
    }
    ok2, errs2 = validate_physics_dag(dup)
    assert not ok2
    assert any("duplicate" in e.lower() for e in errs2)


def test_atomic_exp3_pack_mutex_overwrite_and_validator(tmp_path: Path):
    eb = ExpressionBuilder()
    manifest = eb.export_commercial_pack(str(tmp_path))
    assert manifest["count"] == len(ATOMIC_EXPRESSION_SWITCHES) == 16
    assert "mood" in manifest["mutex_groups"]
    assert "eye_override" in manifest["mutex_groups"]

    # Check mood switches clear conflicting effects and use Overwrite on absolute toggles
    angry = json.loads((tmp_path / "Exp3" / "angry.exp3.json").read_text(encoding="utf-8"))
    by_pid = {p["Id"]: p for p in angry["Parameters"]}
    assert by_pid["ParamEyeLOpen"]["Blend"] == "Overwrite"
    assert by_pid["ParamCheek"]["Value"] == 0.0 and by_pid["ParamCheek"]["Blend"] == "Overwrite"
    assert by_pid["ParamTears"]["Value"] == 0.0 and by_pid["ParamTears"]["Blend"] == "Overwrite"
    assert angry["FadeInTime"] == 0.25

    ok, errs = ModelValidator().validate_expressions(str(tmp_path / "Exp3"))
    assert ok, errs

    hotkeys = build_vts_expression_hotkeys(manifest)
    assert len(hotkeys) == 16
    assert all(h["Action"] == "ToggleExpression" for h in hotkeys)


def test_commercial_60fps_animation_pack_and_vtube_wiring(tmp_path: Path):
    entries = [
        {"name": "hair_back"},
        {"name": "face"},
        {"name": "eyewhite_left"},
        {"name": "eyewhite_right"},
        {"name": "hair_side_L"},
        {"name": "hair_side_R"},
        {"name": "hair_front"},
        {"name": "clothes_top"},
        {"name": "skirt"},
    ]
    _hier, cdi3 = build_standard_hierarchy_and_cdi3(entries)
    pack = write_commercial_runtime_pack(tmp_path, entries, character_name="hero")

    assert pack["physics_fps"] == 60
    assert pack["animation_fps"] == 60.0
    assert pack["exp3_count"] == 16
    assert pack["vtube_hotkey_count"] == 16

    # Validate IDLE & TrackingLost motion3 files
    for fname, expect_dur in (("IDLE.motion3.json", 6.0), ("TrackingLost.motion3.json", 10.0)):
        fpath = tmp_path / "Animation" / fname
        raw = fpath.read_text(encoding="utf-8")
        doc = json.loads(raw)
        ok, errs = validate_motion3_document(doc, raw_text=raw)
        assert ok, f"{fname}: {errs}"
        assert doc["Meta"]["Fps"] == 60.0
        assert doc["Meta"]["Loop"] is True
        assert abs(doc["Meta"]["Duration"] - expect_dur) < 1e-4

    # Verify IDLE drives Controller AngleX/Y/Z and NEVER double-writes physics outputs
    idle_doc = json.loads((tmp_path / "Animation" / "IDLE.motion3.json").read_text(encoding="utf-8"))
    idle_ids = {c["Id"] for c in idle_doc["Curves"]}
    assert {"AngleX", "AngleY", "AngleZ", "ParamBreath", "ParamEyeLOpen", "ParamEyeROpen"} <= idle_ids
    assert "ParamAngleX" not in idle_ids  # owned by CtrlHeadX physics!

    # Verify every physics output parameter is declared in standard.cdi3.json
    cdi_ids = {p["Id"] for p in cdi3["Parameters"]}
    phys_doc = json.loads((tmp_path / "standard.physics3.json").read_text(encoding="utf-8"))
    for s in phys_doc["PhysicsSettings"]:
        for o in s["Output"]:
            assert o["Destination"]["Id"] in cdi_ids, o["Destination"]["Id"]

    # Verify vtube.json wires IDLE, TrackingLost, 60fps physics, and hotkeys
    vtube = json.loads((tmp_path / "hero.vtube.json").read_text(encoding="utf-8"))
    assert vtube["FileReferences"]["IdleAnimation"] == "IDLE.motion3.json"
    assert vtube["FileReferences"]["IdleAnimationWhenTrackingLost"] == "TrackingLost.motion3.json"
    assert vtube["PhysicsSettings"]["Live2DPhysicsFPS"] == 3
    assert len(vtube["Hotkeys"]) == 16

    # Verify smoothstep blink has smooth transition values strictly between 0 and 1
    blink_segs = Motion3Builder(fps=60.0, duration=6.0).build_blink_curve([0.0, 1.0], rest=1.0)
    vals = [blink_segs[1]] + [blink_segs[i + 2] for i in range(2, len(blink_segs), 3)]
    assert min(vals) == 0.0 and max(vals) == 1.0
    mid_vals = [v for v in vals if 0.05 < v < 0.95]
    assert len(mid_vals) >= 8
