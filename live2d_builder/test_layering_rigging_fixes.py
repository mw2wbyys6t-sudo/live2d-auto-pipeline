from __future__ import annotations

import json
import numpy as np
from pathlib import Path
from PIL import Image

from core.qa.layer_reconstruction import verify_reconstruction
from core.segment_engine.amodal import AmodalCompleter
from core.segment_engine.semantic import SemanticSegmenter
from live2d_builder.bones.deformers import BoneHierarchy, DeformerHierarchy
from live2d_builder.exporter.bindings_recompile import (
    bindings_to_rig_spec,
    recompile_bindings_to_moc3,
)
from live2d_builder.exporter.moc3_pipeline import (
    head_assembly_bottom,
    neck_band_weight,
)
from live2d_builder.motion.motion3 import _ACTION_SPECS


def test_amodal_honest_laplace_harmonic_and_boundary_metric():
    completer = AmodalCompleter(device="cpu")
    img_arr = np.full((120, 120, 4), 255, dtype=np.uint8)
    img_arr[:, :, :3] = (200, 150, 120)
    vis = np.zeros((120, 120), dtype=bool)
    vis[10:110, 10:110] = True
    occ = np.zeros((120, 120), dtype=bool)
    # Large occluded block (> 4096 px) triggers Laplace harmonic fill.
    occ[20:90, 20:90] = True
    vis[occ] = False
    img_arr[occ, :3] = (0, 0, 255)  # front layer color must NOT bleed in

    out = completer.complete(Image.fromarray(img_arr, "RGBA"), vis, occ)
    out_arr = np.asarray(out)

    assert completer.last_method == "laplace_harmonic"
    info = completer.last_completion_info
    assert isinstance(info, dict)
    assert info["method"] == "laplace_harmonic"
    assert info["is_learned"] is False
    assert info["filled_pixels"] == int(occ.sum())
    assert info["visible_pixels"] == int(vis.sum())
    assert info["boundary_rgb_mae"] is not None
    assert info["boundary_rgb_mae"] < 2.0
    # Visible pixels remain bit-exact.
    assert np.array_equal(out_arr[vis, :3], img_arr[vis, :3])
    # Filled center stays close to uniform visible skin color, not blue front layer.
    center = out_arr[55, 55, :3]
    assert abs(int(center[0]) - 200) < 5
    assert abs(int(center[2]) - 120) < 5


def test_verify_reconstruction_reports_foreground_exact_match():
    src = np.zeros((4, 4, 4), dtype=np.uint8)
    src[1:3, 1:3] = (10, 20, 30, 255)
    back = np.zeros_like(src)
    back[1:2, 1:3] = (10, 20, 30, 255)
    front = np.zeros_like(src)
    front[2:3, 1:3] = (10, 20, 30, 255)

    res = verify_reconstruction({"hair_back": back, "face": front}, src)
    assert res["exact_match"] is True
    assert res["fg_mae"] == 0.0
    assert res["fg_max_error"] == 0


def test_semantic_auto_prioritizes_custom_model_slot(monkeypatch):
    monkeypatch.setenv("LIVE2D_CUSTOM_MODELS", "explicit-user-models")
    monkeypatch.setattr(SemanticSegmenter, "_custom_segmentation_available", staticmethod(lambda: True))
    seg = SemanticSegmenter(model_type="auto")
    assert seg.model_type == "custom"


def test_semantic_auto_ignores_unconfigured_development_models(monkeypatch):
    monkeypatch.delenv("LIVE2D_CUSTOM_MODELS", raising=False)
    monkeypatch.setattr(SemanticSegmenter, "_custom_segmentation_available", staticmethod(lambda: True))
    assert SemanticSegmenter(model_type="auto").model_type == "isnet"


def test_head_assembly_bottom_excludes_long_hair():
    w, h = 400, 800
    meshes = {
        "face": {
            "width": w,
            "height": h,
            "vertices": [(150, 100), (250, 200)],  # model y = [-300, -200]
            "weights": {"bone_names": ["Face"], "weights": [[1.0], [1.0]]},
        },
        "hair_back": {
            "width": w,
            "height": h,
            "vertices": [(100, 80), (300, 650)],  # model y = [-320, +250]
            "weights": {"bone_names": ["Hair_Back"], "weights": [[1.0], [1.0]]},
        },
    }
    bp = {"Head": (200, 150)}
    core_bottom = head_assembly_bottom(meshes, BoneHierarchy.STANDARD_BONES, bp, exclude_hair=True)
    full_bottom = head_assembly_bottom(meshes, BoneHierarchy.STANDARD_BONES, bp, exclude_hair=False)
    assert core_bottom == -200.0
    assert full_bottom == 250.0


def test_neck_band_weight_raised_cosine_endpoints():
    assert neck_band_weight(0.0, 0.0, 100.0) == 1.0
    assert neck_band_weight(100.0, 0.0, 100.0) == 0.0
    assert abs(neck_band_weight(50.0, 0.0, 100.0) - 0.5) < 1e-6


def test_boot_cuffs_follow_their_own_lower_leg():
    names = ["boot_cuff_R", "boot_cuff_L", "calf_L", "calf_R"]
    mesh = {"vertices": [(0., 0.), (20., 0.), (10., 20.)], "indices": [(0, 1, 2)]}
    tree = DeformerHierarchy().build(BoneHierarchy().build(names), dict.fromkeys(names, mesh))
    for side, other in (("L", "R"), ("R", "L")):
        entry = next(d for d in tree["deformers"] if d["name"] == "LegLowerRotation_" + side)
        assert "boot_cuff_" + side in entry["targets"]
        assert "boot_cuff_" + other not in entry["targets"]


def test_skirt_hem_sway_binds_sided_layers():
    bones = BoneHierarchy().build(["skirt_hem_L", "skirt_hem_R", "clothes_bottom"])
    dummy_mesh = {"vertices": [(100.0, 400.0), (120.0, 400.0), (110.0, 420.0)], "indices": [(0, 1, 2)]}
    tree = DeformerHierarchy().build(bones, {"skirt_hem_L": dummy_mesh, "skirt_hem_R": dummy_mesh})
    entry = next(d for d in tree["deformers"] if d["name"] == "SkirtHemSway")
    assert "skirt_hem_L" in entry["targets"]
    assert "skirt_hem_R" in entry["targets"]


def test_dance_motion_spec_is_looping():
    dance = _ACTION_SPECS["dance"]
    assert dance["loop"] is True
    for param, pts in dance["tracks"].items():
        assert pts[0][0] == 0.0 and pts[-1][0] == 1.0, param
        assert pts[0][1] == pts[-1][1], f"{param} loop start/end mismatch"


def test_bindings_recompile_roundtrip_minimal_moc3(tmp_path: Path):
    doc = {
        "version": 1,
        "canvas": {"width": 200.0, "height": 200.0, "pixelsPerUnit": 200.0},
        "parameters": [{"id": "ParamAngleX", "min": -30.0, "max": 30.0, "default": 0.0}],
        "meshes": [
            {
                "id": "face",
                "part": "face",
                "vertices": [50.0, 50.0, 150.0, 50.0, 100.0, 150.0],
                "uvs": [0.0, 0.0, 1.0, 0.0, 0.5, 1.0],
                "indices": [0, 1, 2],
                "drawOrder": 100.0,
                "opacity": 1.0,
                "texture": 0,
                "deformer": "",
            }
        ],
        "deformers": [],
    }
    b_path = tmp_path / "character.bindings.json"
    m3_path = tmp_path / "character.model3.json"
    out_moc = tmp_path / "character.moc3"
    b_path.write_text(json.dumps(doc), encoding="utf-8")
    m3_path.write_text(
        json.dumps(
            {
                "Version": 3,
                "FileReferences": {"Bindings": "character.bindings.json"},
                "RigEditor": {"previewOnly": True, "moc3RequiresRecompile": True},
            }
        ),
        encoding="utf-8",
    )

    res = recompile_bindings_to_moc3(b_path, out_moc, model3_path=m3_path, verify_core=False)
    assert res["success"] is True
    assert res["moc3_bytes"] >= 64
    assert out_moc.read_bytes()[:4] == b"MOC3"
    assert res["runtime_ready"] is False
    updated = json.loads(m3_path.read_text(encoding="utf-8"))
    assert updated["FileReferences"]["Moc"] == "character.moc3"
    assert updated["RigEditor"]["recompiled"] is True
    assert updated["RigEditor"]["moc3RequiresRecompile"] is False
    spec = bindings_to_rig_spec(doc)
    assert len(spec.meshes) == 1


def test_eye_pupil_and_highlight_not_dropped_as_tiny():
    from core.segment_engine.composer import LayerComposer

    composer = LayerComposer(device="cpu")
    for part in ("eye_pupil_L", "eye_pupil_R", "eye_highlight_L", "eye_highlight_R", "eyelash_L", "eyelash_R"):
        assert part in composer.FACE_FEATURE_PARTS
    # Verify a tiny pupil mask (15 px on 1000x1000 canvas, well below 500 px floor) survives filtering.
    mask = np.zeros((1000, 1000), dtype=bool)
    mask[100:103, 100:105] = True
    kept = composer._stabilize_masks({"eye_pupil_L": mask}, (1000, 1000))
    assert "eye_pupil_L" in kept


def test_tear_and_pupil_layers_bind_to_eye_bones():
    assert BoneHierarchy.LAYER_BONE_MAP["tear_left"] == "Eye_L"
    assert BoneHierarchy.LAYER_BONE_MAP["tear_right"] == "Eye_R"
    assert BoneHierarchy.LAYER_BONE_MAP["eye_pupil_l"] == "Eyeball_L"
    assert BoneHierarchy.LAYER_BONE_MAP["eye_pupil_r"] == "Eyeball_R"
    bones = BoneHierarchy().build(["eye_pupil_L", "eye_pupil_R", "eyewhite_left", "eyewhite_right"])
    dummy = {"vertices": [(100.0, 100.0), (110.0, 100.0), (105.0, 110.0)], "indices": [(0, 1, 2)]}
    tree = DeformerHierarchy().build(bones, {"eye_pupil_L": dummy, "eye_pupil_R": dummy})
    blink_l = next(d for d in tree["deformers"] if d["name"] == "EyeBlink_L")
    blink_r = next(d for d in tree["deformers"] if d["name"] == "EyeBlink_R")
    assert "eye_pupil_L" in blink_l["targets"]
    assert "eye_pupil_R" in blink_r["targets"]


def test_amodal_excludes_dark_ink_outline_from_fill():
    completer = AmodalCompleter(device="cpu")
    img_arr = np.full((60, 60, 4), 255, dtype=np.uint8)
    # Interior is clean white shirt (245, 245, 250) with a 2px dark ink border around the hole.
    img_arr[:, :, :3] = (245, 245, 250)
    vis = np.zeros((60, 60), dtype=bool)
    vis[5:55, 5:55] = True
    occ = np.zeros((60, 60), dtype=bool)
    occ[20:40, 20:40] = True
    # 2px dark outline ring right on the known side of the hole boundary
    img_arr[18:42, 18:20, :3] = (20, 15, 10)
    img_arr[18:42, 40:42, :3] = (20, 15, 10)
    img_arr[18:20, 18:42, :3] = (20, 15, 10)
    img_arr[40:42, 18:42, :3] = (20, 15, 10)
    vis[occ] = False

    out = np.asarray(completer.complete(Image.fromarray(img_arr, "RGBA"), vis, occ))
    center = out[30, 30, :3]
    # Must fill with interior white shirt color, NOT dark ink border!
    assert int(center.mean()) > 220, f"dark ink bled into occluded center: {center}"


def test_build_rig_spec_sorts_alphabetical_input_by_standard_order():
    from live2d_builder.exporter.moc3_pipeline import build_rig_spec

    def make_mesh(w=100, h=100):
        return {
            "width": w,
            "height": h,
            "vertices": [(10.0, 10.0), (50.0, 10.0), (30.0, 50.0)],
            "indices": [(0, 1, 2)],
        }

    def make_uv():
        return {"page": 0, "u0": 0.0, "v0": 0.0, "u1": 1.0, "v1": 1.0}

    # Intentionally alphabetical input (arm_R before clothes_top before face before hair_back)
    meshes = {
        "arm_R": make_mesh(),
        "arm_lower_R": make_mesh(),
        "clothes_top": make_mesh(),
        "face": make_mesh(),
        "hair_back": make_mesh(),
        "neck": make_mesh(),
    }
    uvs = {k: make_uv() for k in meshes}
    spec = build_rig_spec({"meshes": meshes, "parameters": [], "deformer_tree": {"deformers": []}}, uvs)
    order = {m.mesh_id: m.draw_order for m in spec.meshes}
    assert order["hair_back"] < order["neck"] < order["face"] < order["arm_R"] < order["clothes_top"] < order["arm_lower_R"]

    explicit = ["hair_back", "face", "neck", "clothes_top", "arm_R", "arm_lower_R"]
    manual_spec = build_rig_spec({"meshes": meshes, "parameters": [], "deformer_tree": {"deformers": []}, "layer_order": explicit}, uvs)
    assert [mesh.mesh_id for mesh in manual_spec.meshes] == explicit


def test_amodal_erodes_pale_fringe_on_dark_hair():
    completer = AmodalCompleter(device="cpu")
    img_arr = np.full((80, 80, 4), 255, dtype=np.uint8)
    # Deep blue hair interior (60, 110, 180) surrounded by a white 1px fringe right on the hole edge
    img_arr[:, :, :3] = (60, 110, 180)
    vis = np.zeros((80, 80), dtype=bool)
    vis[5:75, 5:75] = True
    occ = np.zeros((80, 80), dtype=bool)
    occ[25:55, 25:55] = True
    # Bright white anti-aliased fringe along the known edge touching the hole
    img_arr[24:56, 24:25, :3] = (250, 250, 252)
    img_arr[24:56, 55:56, :3] = (250, 250, 252)
    img_arr[24:25, 24:56, :3] = (250, 250, 252)
    img_arr[55:56, 24:56, :3] = (250, 250, 252)
    vis[occ] = False

    out = np.asarray(completer.complete(Image.fromarray(img_arr, "RGBA"), vis, occ))
    center = out[40, 40, :3]
    assert int(center[2]) > int(center[0]) + 50, f"white halo bled into blue hair: {center}"
    assert int(center.mean()) < 160, f"fill too pale: {center}"


def test_synthesize_closed_mouth_cavity_and_skin_eyelid(tmp_path: Path):
    from core.segment_engine.composer import LayerComposer

    composer = LayerComposer(device="cpu")
    h, w = 120, 120
    face = np.zeros((h, w, 4), dtype=np.uint8)
    face[20:100, 20:100] = (250, 220, 205, 255)
    # Simulate pale-blue smeared iris residue inside eye region of face (alpha=255)
    face[35:55, 35:65] = (175, 205, 235, 255)

    eye = np.zeros((h, w, 4), dtype=np.uint8)
    eye[35:55, 35:65] = (255, 255, 255, 255)
    eye[35:40, 35:65] = (35, 25, 30, 255)  # upper lash line

    mouth = np.zeros((h, w, 4), dtype=np.uint8)
    mouth[75:77, 45:75] = (50, 30, 30, 255)  # 2px closed smile line

    def _save(name: str, arr: np.ndarray) -> dict:
        p = tmp_path / f"{name}.png"
        Image.fromarray(arr, "RGBA").save(p)
        return {"path": str(p)}

    layers = {
        "face": _save("face", face),
        "eyewhite_left": _save("eyewhite_left", eye),
        "mouth": _save("mouth", mouth),
    }
    lid = composer._synthesize_eyelid("eyelid_left", ["eyewhite_left"], layers, h, w)
    assert lid is not None
    # Eyelid center-top skin pixels must match peach cheek skin, NOT pale blue iris smear!
    sample = lid[42, 50, :3]
    assert int(sample[0]) > int(sample[2]) + 25, f"eyelid copied blue smear: {sample}"

    cav = composer._synthesize_mouth_cavity(layers, ["mouth"], h, w)
    assert cav is not None
    assert composer._last_cavity_rest_opacity == 0.0
    vis = cav[..., 3] > 200
    assert int(vis.sum()) > 100
    # Must contain bright ivory teeth AND warm reddish/pink interior pixels
    rgb = cav[vis, :3]
    assert (rgb[:, 0] > 235).any() and (rgb[:, 1] > 230).any(), "missing ivory upper teeth"
    assert ((rgb[:, 0] > rgb[:, 2] + 30) & (rgb[:, 1] < 140)).any(), "missing warm mouth interior/tongue"


def test_with_body_follow_preserves_zero_opacity():
    from live2d_builder.exporter.moc3_model import KeyformShape, ParameterSpec
    from live2d_builder.exporter.moc3_pipeline import with_body_follow

    verts = [[10.0, 10.0], [20.0, 10.0], [15.0, 20.0]]
    shapes = (
        KeyformShape(0.0, verts, opacity=0.0),
        KeyformShape(1.0, verts, opacity=1.0),
    )
    params = {"ParamBodyAngleZ": ParameterSpec("ParamBodyAngleZ", -20.0, 20.0, 0.0)}
    axes, merged = with_body_follow(
        (("ParamMouthOpenY", (0.0, 1.0)),),
        shapes,
        verts,
        params,
        {"Body": (100.0, 100.0)},
        200.0,
        200.0,
    )
    assert axes == (("ParamMouthOpenY", (0.0, 1.0)), ("ParamBodyAngleZ", (-20.0, 0.0, 20.0)))
    # At every ParamBodyAngleZ slot, open=0.0 (even indices) MUST stay opacity=0.0!
    assert [round(s.opacity, 3) for s in merged] == [0.0, 1.0, 0.0, 1.0, 0.0, 1.0]


def test_anatomical_pivots_and_sock_does_not_overwrite_knee():
    from live2d_builder.pipeline import Live2DBuilder

    def rect_img(x0, y0, x1, y1):
        arr = np.zeros((400, 300, 4), dtype=np.uint8)
        arr[y0:y1, x0:x1] = (200, 180, 170, 255)
        return Image.fromarray(arr, "RGBA")

    layers = {
        "clothes_top": rect_img(100, 80, 200, 200),
        "arm_upper_L": rect_img(200, 100, 240, 180),
        "arm_lower_L": rect_img(210, 180, 250, 260),
        "thigh_L": rect_img(155, 220, 195, 290),
        "calf_L": rect_img(158, 290, 192, 350),
        "sock_L": rect_img(158, 345, 192, 395),
    }
    pivots = Live2DBuilder._anatomical_joint_positions(layers)
    # Shoulder near top-inner edge of arm_upper_L (not centroid y=140!)
    assert 100.0 <= pivots["ArmBack_L"][1] <= 118.0
    assert pivots["ArmBack_L"][0] < 220.0
    # Elbow right at upper/lower seam y≈180
    assert abs(pivots["ForearmBack_L"][1] - 180.0) <= 2.0
    # Hip near top of thigh_L y≈226 (not centroid y=255!)
    assert 220.0 <= pivots["Leg_L"][1] <= 232.0
    # Knee right at thigh/calf seam y≈290 (not ankle y=370!)
    assert abs(pivots["Calf_L"][1] - 290.0) <= 2.0

    # BoneHierarchy.get_bone_positions must NOT let sock_L overwrite calf_L centroid
    bh = BoneHierarchy()
    bp = bh.get_bone_positions({"calf_L": (175.0, 320.0), "sock_L": (175.0, 370.0)})
    assert abs(bp["Calf_L"][1] - 320.0) < 1e-3


def test_expanded_limb_ranges_rigid_90_elbow_and_new_motions():
    import math
    from live2d_builder.blendshapes.parameters import STANDARD_PARAMETERS
    from live2d_builder.exporter.moc3_pipeline import ELBOW_BEND_MAX_DEGREES, _elbow_bend_deform

    pmap = {p["id"]: p for p in STANDARD_PARAMETERS}
    assert pmap["ParamArmLA"]["min"] <= -150.0 and pmap["ParamArmLA"]["max"] >= 150.0
    assert pmap["ParamArmRB"]["min"] <= -90.0 and pmap["ParamArmRB"]["max"] >= 90.0
    assert pmap["ParamLegLA"]["min"] <= -90.0 and pmap["ParamLegLB"]["max"] >= 120.0
    assert ELBOW_BEND_MAX_DEGREES >= 120.0

    # At exact 90° bend (bend = 90 / ELBOW_BEND_MAX_DEGREES), wrist rotates ~90° rigidly around elbow
    elbow = (0.0, 0.0)
    wrist = (0.0, 100.0)
    bend = 90.0 / ELBOW_BEND_MAX_DEGREES
    out = _elbow_bend_deform(
        [elbow, wrist], (0.0, -50.0, 50.0, 100.0), (0.0, 0.0, 50.0, 100.0),
        {"bend": bend}, {"elbow_pivot_model": elbow},
    )
    assert abs(out[0][0]) < 1e-5 and abs(out[0][1]) < 1e-5
    assert abs(out[1][0] - (-100.0)) < 1e-3 and abs(out[1][1]) < 1e-3
    assert math.isclose(math.hypot(*out[1]), 100.0, abs_tol=1e-3)

    for name in ("cheer", "flex_90", "dance"):
        spec = _ACTION_SPECS[name]
        assert spec["loop"] is True
        for pid, pts in spec["tracks"].items():
            assert pts[0][0] == 0.0 and pts[-1][0] == 1.0
            assert pts[0][1] == pts[-1][1], f"{name}.{pid}"


def test_body_rotation_z_prevents_mesh_body_angle_z_baking():
    from live2d_builder.bones.deformers import DeformerHierarchy
    from live2d_builder.exporter.moc3_pipeline import TRUNK_MAX_CHAIN_DEPTH, build_rig_spec

    builder = DeformerHierarchy()
    default_defs = {d["name"]: d for d in builder.DEFAULT_ROTATION_DEFORMERS}
    assert "BodyRotationZ" in default_defs
    assert default_defs["LegRotation_L"]["under"] == "BodyRotationZ"
    assert default_defs["LegRotation_R"]["under"] == "BodyRotationZ"
    assert default_defs["ArmRotation_L"]["under"] == "BodySway"
    assert default_defs["ArmRotation_R"]["under"] == "BodySway"
    assert "ForearmRotation_L" in default_defs
    assert "ForearmRotation_R" in default_defs
    assert TRUNK_MAX_CHAIN_DEPTH >= 5

    # ShoulderLift_* must use pure profile="lift" (no torso lean vector inside rotated arm space)
    warps = {d["name"]: d for d in builder.DEFAULT_WARP_DEFORMERS}
    assert warps["ShoulderLift_L"]["profile"] == "lift"
    assert warps["ShoulderLift_R"]["profile"] == "lift"
    assert warps["ShoulderLift_L"]["parameters"] == ["ParamShoulderL"]
    assert warps["ShoulderLift_R"]["parameters"] == ["ParamShoulderR"]

    # Build a minimal full rig and ensure limb meshes do NOT bake ParamBodyAngleZ into vertices
    def rect_mesh(name, x0, y0, x1, y1, bone):
        return {
            "name": name,
            "width": 400,
            "height": 400,
            "vertices": [(x0, y0), (x1, y0), (x1, y1), (x0, y1)],
            "indices": [(0, 1, 2), (0, 2, 3)],
            "uvs": [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)],
            "bbox": (x0, y0, x1 - x0, y1 - y0),
            "weights": {"bone_names": [bone], "weights": [[1.0] for _ in range(4)]},
        }

    meshes = {
        "clothes_top": rect_mesh("clothes_top", 100, 100, 200, 220, "Body"),
        "arm_upper_L": rect_mesh("arm_upper_L", 190, 120, 230, 190, "ArmBack_L"),
        "arm_lower_L": rect_mesh("arm_lower_L", 195, 172, 235, 240, "ForearmBack_L"),
        "thigh_L": rect_mesh("thigh_L", 150, 220, 190, 300, "Leg_L"),
        "calf_L": rect_mesh("calf_L", 152, 282, 188, 360, "Calf_L"),
    }
    bone_positions = {
        "Body": (150.0, 200.0),
        "ArmBack_L": (200.0, 130.0),
        "ForearmBack_L": (212.0, 180.0),
        "Leg_L": (170.0, 230.0),
        "Calf_L": (170.0, 290.0),
    }
    built_defs = builder.build(
        {"bones": [{"name": k, "position": v} for k, v in bone_positions.items()]},
        meshes,
        layer_names=list(meshes.keys()),
        joints={},
    )
    atlas_uvs = {k: {"page": 0, "u0": 0.0, "v0": 0.0, "u1": 1.0, "v1": 1.0} for k in meshes}
    cubism_params = [
        {"Id": "ParamBodyAngleZ", "Min": -20.0, "Max": 20.0, "Value": 0.0},
        {"Id": "ParamBodyAngleX", "Min": -10.0, "Max": 10.0, "Value": 0.0},
        {"Id": "ParamBodyAngleY", "Min": -10.0, "Max": 10.0, "Value": 0.0},
        {"Id": "ParamBodySway", "Min": -1.0, "Max": 1.0, "Value": 0.0},
        {"Id": "ParamBreath", "Min": 0.0, "Max": 1.0, "Value": 0.0},
        {"Id": "ParamArmLA", "Min": -160.0, "Max": 160.0, "Value": 0.0},
        {"Id": "ParamArmLB", "Min": -135.0, "Max": 135.0, "Value": 0.0},
        {"Id": "ParamShoulderL", "Min": -1.0, "Max": 1.0, "Value": 0.0},
        {"Id": "ParamLegLA", "Min": -90.0, "Max": 90.0, "Value": 0.0},
        {"Id": "ParamLegLB", "Min": -120.0, "Max": 120.0, "Value": 0.0},
    ]
    rig = build_rig_spec({
        "meshes": meshes,
        "bone_positions": bone_positions,
        "deformer_tree": built_defs,
        "parameters": {"cubism_params": cubism_params},
        "canvas_size": (400, 400),
    }, atlas_uvs)

    defs_by_id = {d.deformer_id: d for d in rig.deformers}
    assert defs_by_id["BodyRotationZ"].parameter_id == "ParamBodyAngleZ"
    assert defs_by_id["ForearmRotation_L"].parameter_id == "ParamArmLB"
    assert defs_by_id["ForearmRotation_L"].parent_deformer_id == "ShoulderLift_L"
    assert defs_by_id["LegRotation_L"].parent_deformer_id == "BodyRotationZ"
    assert defs_by_id["LegLowerRotation_L"].parent_deformer_id == "LegRotation_L"
    for mid in ("arm_upper_L", "arm_lower_L", "thigh_L", "calf_L"):
        mesh = next(m for m in rig.meshes if m.mesh_id == mid)
        assert not mesh.keyform_axes and not mesh.keyform_parameter_id, f"{mid} still bakes mesh keyforms!"


def test_forearm_rotation_gates_on_overlap_and_falls_back_when_zero():
    from live2d_builder.bones.deformers import DeformerHierarchy

    def rect_mesh(name, x0, y0, x1, y1):
        return {
            "name": name,
            "vertices": [(x0, y0), (x1, y0), (x1, y1), (x0, y1)],
            "triangles": [(0, 1, 2), (0, 2, 3)],
            "uvs": [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)],
            "bbox": (x0, y0, x1 - x0, y1 - y0),
        }

    # 0px overlap and no hard-seam approval -> must keep lower arm inside ShoulderLift_L
    gap_meshes = {
        "arm_upper_L": rect_mesh("arm_upper_L", 100, 100, 140, 180),
        "arm_lower_L": rect_mesh("arm_lower_L", 100, 181, 140, 260),
        "hand_L": rect_mesh("hand_L", 100, 261, 140, 290),
    }
    res_gap = DeformerHierarchy().build({}, gap_meshes, layer_names=list(gap_meshes.keys()), joints={})
    assert "ForearmRotation_L" not in res_gap["by_name"]
    assert "arm_lower_L" in res_gap["by_name"]["ShoulderLift_L"]["targets"]
    assert "hand_L" in res_gap["by_name"]["ShoulderLift_L"]["targets"]

    # >= 6px overlap (joint ball cap) -> ForearmRotation_L claims lower arm & hand
    ov_meshes = {
        "arm_upper_L": rect_mesh("arm_upper_L", 100, 100, 140, 198),
        "arm_lower_L": rect_mesh("arm_lower_L", 100, 178, 140, 260),
        "hand_L": rect_mesh("hand_L", 100, 255, 140, 290),
    }
    res_ov = DeformerHierarchy().build({}, ov_meshes, layer_names=list(ov_meshes.keys()), joints={})
    assert "ForearmRotation_L" in res_ov["by_name"]
    assert "arm_lower_L" in res_ov["by_name"]["ForearmRotation_L"]["targets"]
    assert "hand_L" in res_ov["by_name"]["ForearmRotation_L"]["targets"]
    assert "arm_lower_L" not in res_ov["by_name"]["ShoulderLift_L"]["targets"]


def test_synthesize_limb_joint_caps_bridges_skirt_hem_and_preserves_opaque(tmp_path):
    from core.segment_engine.composer import LayerComposer

    h, w = 260, 220

    def save_layer(name, y0, y1, x0, x1, rgba):
        arr = np.zeros((h, w, 4), dtype=np.uint8)
        arr[y0:y1, x0:x1] = rgba
        p = tmp_path / f"{name}.png"
        Image.fromarray(arr, "RGBA").save(p)
        return arr, {"path": str(p), "bbox": (x0, y0, x1 - 1, y1 - 1), "size": (x1 - x0, y1 - y0)}

    skin = (245, 218, 204, 255)
    shirt = (240, 244, 250, 255)
    skirt = (60, 75, 110, 255)
    sock = (250, 250, 252, 255)

    layers = {}
    _, layers["clothes_top"] = save_layer("clothes_top", 20, 90, 60, 160, shirt)
    orig_au, layers["arm_upper_L"] = save_layer("arm_upper_L", 60, 120, 150, 178, skin)
    _, layers["arm_lower_L"] = save_layer("arm_lower_L", 121, 170, 152, 176, skin)
    _, layers["cuff_L"] = save_layer("cuff_L", 171, 182, 152, 176, skin)
    _, layers["skirt_inner"] = save_layer("skirt_inner", 90, 130, 70, 150, skirt)
    # Deliberate 5px hem band owned exclusively by skirt_hem_L
    _, layers["skirt_hem_L"] = save_layer("skirt_hem_L", 130, 138, 108, 148, skirt)
    orig_th, layers["thigh_L"] = save_layer("thigh_L", 138, 190, 112, 144, skin)
    orig_ca, layers["calf_L"] = save_layer("calf_L", 191, 228, 114, 142, skin)
    _, layers["sock_L"] = save_layer("sock_L", 224, 255, 114, 142, sock)

    updated = LayerComposer().synthesize_limb_joint_caps(layers, h, w, tmp_path)
    assert set(["arm_upper_L", "arm_lower_L", "thigh_L", "calf_L"]).issubset(set(updated))

    def load_arr(name):
        return np.asarray(Image.open(tmp_path / f"{name}.png").convert("RGBA"))

    au, al = load_arr("arm_upper_L"), load_arr("arm_lower_L")
    th, ca = load_arr("thigh_L"), load_arr("calf_L")
    # Existing opaque pixels MUST remain bit-exact
    np.testing.assert_array_equal(au[orig_au[..., 3] > 0], orig_au[orig_au[..., 3] > 0])
    np.testing.assert_array_equal(th[orig_th[..., 3] > 0], orig_th[orig_th[..., 3] > 0])
    np.testing.assert_array_equal(ca[orig_ca[..., 3] > 0], orig_ca[orig_ca[..., 3] > 0])
    # Elbow & knee caps MUST produce positive overlap
    assert int(((au[..., 3] > 16) & (al[..., 3] > 16)).sum()) > 100
    assert int(((th[..., 3] > 16) & (ca[..., 3] > 16)).sum()) > 200
    # Thigh MUST bridge continuously across skirt_hem_L with zero empty rows
    th_rows = (th[..., 3] > 16).any(axis=1)
    ys = np.nonzero(th_rows)[0]
    assert th_rows[ys.min():ys.max() + 1].all()


def test_standard_layer_order_and_overlapping_ball_pivots():
    from core.segment_engine.composer import LayerComposer
    from live2d_builder.pipeline import Live2DBuilder

    order = LayerComposer.STANDARD_LAYER_ORDER
    assert order.index("arm_upper_L") < order.index("clothes_top") < order.index("arm_lower_L")
    assert order.index("arm_upper_R") < order.index("clothes_top") < order.index("arm_lower_R")
    assert order.index("thigh_L") < order.index("skirt_inner")
    assert order.index("thigh_R") < order.index("clothes_bottom")

    def rect_img(x0, y0, x1, y1):
        arr = np.zeros((420, 300, 4), dtype=np.uint8)
        arr[y0:y1, x0:x1] = (230, 200, 190, 255)
        return Image.fromarray(arr, "RGBA")

    # Simulate overlapping elbow/knee ball caps extending ~20px past lower segment top
    layers = {
        "clothes_top": rect_img(100, 80, 200, 200),
        "arm_upper_L": rect_img(200, 100, 240, 200),
        "arm_lower_L": rect_img(205, 180, 245, 260),
        "thigh_L": rect_img(155, 220, 195, 310),
        "calf_L": rect_img(158, 290, 192, 360),
    }
    pivots = Live2DBuilder._anatomical_joint_positions(layers)
    # Pivot must anchor on lower segment top (ball center), NOT shifted down by cap overlap
    assert abs(pivots["ForearmBack_L"][1] - 180.0) <= 2.0
    assert abs(pivots["Calf_L"][1] - 290.0) <= 2.0


def test_natural_motion_idle_easing_and_grounded_proportions():
    from live2d_builder.motion.motion3 import Motion3Builder, idle_amplitude

    # Idle must keep arms relaxed, legs planted, and mouth closed after range expansion
    assert idle_amplitude("ParamArmLA") <= 0.03
    assert idle_amplitude("ParamArmRA") <= 0.03
    assert idle_amplitude("ParamArmLB") <= 0.02
    assert idle_amplitude("ParamArmRB") <= 0.02
    assert idle_amplitude("ParamLegLA") <= 0.01
    assert idle_amplitude("ParamLegRA") <= 0.01
    assert idle_amplitude("ParamLegLB") <= 0.01
    assert idle_amplitude("ParamLegRB") <= 0.01
    assert idle_amplitude("ParamMouthOpenY") == 0.0

    # Smoothstep easing must be strictly bounded and slower near endpoints than midpoint
    frames = [(0.0, 0.0), (1.0, 1.0)]
    v05 = Motion3Builder._frame_value(frames, 0.05)
    v50 = Motion3Builder._frame_value(frames, 0.50)
    v95 = Motion3Builder._frame_value(frames, 0.95)
    assert 0.0 < v05 < 0.02
    assert abs(v50 - 0.5) < 1e-6
    assert 0.98 < v95 < 1.0

    # Front-view walk/cheer/dance must not revert to scissor splits or flying body leans
    walk = _ACTION_SPECS["walk"]["tracks"]
    for leg in ("ParamLegLA", "ParamLegRA", "ParamLegLB", "ParamLegRB"):
        assert all(0.45 <= v <= 0.55 for _t, v in walk[leg]), leg
    cheer = _ACTION_SPECS["cheer"]["tracks"]
    for leg in ("ParamLegLA", "ParamLegRA", "ParamLegLB", "ParamLegRB"):
        assert all(0.47 <= v <= 0.53 for _t, v in cheer[leg]), leg
    dance = _ACTION_SPECS["dance"]["tracks"]
    assert all(0.30 <= v <= 0.70 for _t, v in dance["ParamBodyAngleZ"])
    for leg in ("ParamLegLA", "ParamLegRA"):
        assert all(0.42 <= v <= 0.58 for _t, v in dance[leg]), leg


def test_elbow_split_uses_clothes_top_shoulder_and_seam_band_pivot_x():
    from core.segment_engine.part_split import split_limb_segments
    from live2d_builder.pipeline import Live2DBuilder

    h, w = 800, 500
    yy, xx = np.mgrid[0:h, 0:w]
    # Short-sleeved shirt covering y=322..524
    shirt = (yy >= 322) & (yy <= 524) & (xx >= 200) & (xx <= 400)
    # Diagonal exposed right arm from sleeve hem y=445 down to wrist y=667
    t = (yy - 445.0) / (667.0 - 445.0)
    arm_cx = 310.0 - 70.0 * t
    arm_r = (yy >= 445) & (yy <= 667) & (np.abs(xx - arm_cx) <= 18.0)

    # Without clothes_top: legacy 50% midpoint (~556)
    res_plain, _ = split_limb_segments({"arm_R": arm_r})
    plain_cut = int(np.nonzero(res_plain["arm_lower_R"].any(axis=1))[0].min())
    assert 550 <= plain_cut <= 562

    # With clothes_top: true anatomical elbow near y≈505 (~50px higher than mid-forearm!)
    res_shirt, _ = split_limb_segments({"clothes_top": shirt, "arm_R": arm_r})
    shirt_cut = int(np.nonzero(res_shirt["arm_lower_R"].any(axis=1))[0].min())
    assert 490 <= shirt_cut <= 520, f"unexpected elbow cut y={shirt_cut}"
    assert shirt_cut < plain_cut - 35

    # Seam-band pivot X must sit inside actual lower_arm pixels at elbow row, not diagonal bbox mid
    def mask_to_img(m):
        arr = np.zeros((h, w, 4), dtype=np.uint8)
        arr[m] = (240, 210, 195, 255)
        return Image.fromarray(arr, "RGBA")

    u_m = res_shirt["arm_upper_R"].copy()
    l_m = res_shirt["arm_lower_R"].copy()
    u_m |= arm_r & (yy < shirt_cut + 18)  # simulate elbow ball overlap
    pivots = Live2DBuilder._anatomical_joint_positions({
        "clothes_top": mask_to_img(shirt),
        "arm_upper_R": mask_to_img(u_m),
        "arm_lower_R": mask_to_img(l_m),
    })
    ex, ey = pivots["ForearmBack_R"]
    expected_cx = 310.0 - 70.0 * ((ey - 445.0) / (667.0 - 445.0))
    assert abs(ey - shirt_cut) <= 2.0
    assert abs(ex - expected_cx) <= 5.0, f"pivot x={ex} drifted from elbow center {expected_cx}"


def test_blink_preserves_neutral_pose_and_only_narrows_far_eye():
    from live2d_builder.exporter.moc3_pipeline import _eye_deform

    points = [(0, 0), (10, 10)]
    box = (0, 0, 10, 10)
    assert _eye_deform(points, box, box, {}, {}) == points
    assert _eye_deform(points, box, box, {"yaw": -1}, {"eye_side": 1}) == points
    far = _eye_deform(points, box, box, {"yaw": 1}, {"eye_side": 1})
    assert 0 < far[0][0] < 5 < far[1][0] < 10
    assert far[0][0] + far[1][0] == 10
