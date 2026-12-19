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
    monkeypatch.setattr(SemanticSegmenter, "_custom_segmentation_available", staticmethod(lambda: True))
    seg = SemanticSegmenter(model_type="auto")
    assert seg.model_type == "custom"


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
        "clothes_top": make_mesh(),
        "face": make_mesh(),
        "hair_back": make_mesh(),
        "neck": make_mesh(),
    }
    uvs = {k: make_uv() for k in meshes}
    spec = build_rig_spec({"meshes": meshes, "parameters": [], "deformer_tree": {"deformers": []}}, uvs)
    order = {m.mesh_id: m.draw_order for m in spec.meshes}
    assert order["hair_back"] < order["face"] < order["neck"] < order["clothes_top"] < order["arm_R"]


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
