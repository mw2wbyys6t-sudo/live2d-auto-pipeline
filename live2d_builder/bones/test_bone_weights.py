"""蒙皮权重回归：非有限顶点不得产出全 0 权重，且结果与原实现一致。"""

import math

import numpy as np

from live2d_builder.mesh.generator import MeshGenerator


def _reference_weights(mesh, bone_positions, assigned_bone, parent_bone=None):
    """向量化之前的逐顶点实现，作为对拍基准。"""
    vertices = mesh.get("vertices")
    if vertices is None or len(vertices) == 0:
        return {"bone_names": [], "weights": []}
    names = [assigned_bone]
    if parent_bone and parent_bone != assigned_bone:
        names.append(parent_bone)
    pivots = []
    for name in names:
        pos = bone_positions.get(name)
        pivots.append((float(pos[0]), float(pos[1])) if pos else None)
    if all(p is None for p in pivots):
        return {"bone_names": [assigned_bone],
                "weights": [[1.0]] * len(vertices)}

    rows = []
    for x, y in vertices:
        x, y = float(x), float(y)
        at_pivot, dists = [], []
        for pivot in pivots:
            if pivot is None:
                at_pivot.append(False)
                dists.append(float("inf"))
                continue
            d = math.hypot(x - pivot[0], y - pivot[1])
            at_pivot.append(d <= 1e-9)
            dists.append(0.0 if d <= 1e-9 else d)
        row = [0.0] * len(names)
        if any(at_pivot):
            hit = [i for i, flag in enumerate(at_pivot) if flag]
            share = 1.0 / len(hit)
            for i in hit:
                row[i] = share
        else:
            inv = [0.0 if math.isinf(d) else 1.0 / d for d in dists]
            total = sum(inv)
            if total > 0.0 and math.isfinite(total):
                row = [v / total for v in inv]
        rows.append(row)
    return {"bone_names": names, "weights": rows}


def test_non_finite_vertices_fall_back_to_assigned_bone():
    """NaN/Inf 坐标以前得到 [0,0]（和为 0），现在退回 assigned=1。"""
    mesh = {"vertices": np.array([
        [float("nan"), 10.0],
        [5.0, 5.0],
        [float("inf"), 20.0],
        [20.0, 20.0],
    ])}
    result = MeshGenerator.compute_bone_weights(
        mesh, {"a": (0.0, 0.0), "b": (20.0, 20.0)}, "a", "b")
    weights = np.asarray(result["weights"])
    assert np.isfinite(weights).all()
    assert np.allclose(weights.sum(axis=1), 1.0)
    assert np.array_equal(weights[0], [1.0, 0.0])
    assert np.array_equal(weights[2], [1.0, 0.0])


def test_vectorized_weights_match_reference():
    rng = np.random.default_rng(11)
    mesh = {"vertices": rng.uniform(0, 500, size=(400, 2))}
    cases = [
        ({"a": (10.0, 20.0), "b": (400.0, 480.0)}, "a", "b"),
        ({"a": (10.0, 20.0)}, "a", "b"),
        ({"a": (10.0, 20.0), "b": (10.0, 20.0)}, "a", "b"),
        ({}, "a", "b"),
        ({"a": (10.0, 20.0), "b": (400.0, 480.0)}, "a", None),
    ]
    for bone_positions, assigned, parent in cases:
        got = MeshGenerator.compute_bone_weights(
            mesh, bone_positions, assigned, parent)
        ref = _reference_weights(mesh, bone_positions, assigned, parent)
        assert got["bone_names"] == ref["bone_names"]
        assert np.allclose(got["weights"], ref["weights"], rtol=0, atol=1e-12)


def test_weights_sum_to_one_on_random_meshes():
    rng = np.random.default_rng(5)
    mesh = {"vertices": rng.uniform(-100, 900, size=(200, 2))}
    result = MeshGenerator.compute_bone_weights(
        mesh, {"root": (0.0, 0.0), "head": (300.0, 120.0)}, "head", "root")
    weights = np.asarray(result["weights"])
    assert weights.shape == (200, 2)
    assert np.allclose(weights.sum(axis=1), 1.0)
    assert (weights >= 0.0).all()


def test_empty_mesh_keeps_empty_contract():
    assert MeshGenerator.compute_bone_weights(
        {"vertices": np.zeros((0, 2))}, {"a": (0.0, 0.0)}, "a", "b"
    ) == {"bone_names": [], "weights": []}


def test_bone_hierarchy_maps_v4_layers_and_keeps_all_pivots_on_character():
    """face_shadow/hair_side_R/neck_shadow 归属正确，无尾巴时裁剪 Tail，且所有未实测骨骼不飞出到 (0,60)。"""
    from live2d_builder.bones.deformers import BoneHierarchy, DeformerHierarchy
    from live2d_builder.exporter.moc3_pipeline import resolve_membership

    layers = [
        "hair_back", "face", "face_shadow", "hair_front", "hair_side_L", "hair_side_R",
        "neck_shadow", "clothes_top", "clothes_bottom", "skirt_hem",
    ]
    centroids = {
        "hair_back": (416.0, 280.0),
        "face": (416.0, 220.0),
        "face_shadow": (416.0, 175.0),
        "hair_front": (416.0, 160.0),
        "hair_side_L": (490.0, 260.0),
        "hair_side_R": (340.0, 260.0),
        "neck_shadow": (416.0, 295.0),
        "clothes_top": (416.0, 440.0),
        "clothes_bottom": (416.0, 620.0),
        "skirt_hem": (416.0, 740.0),
    }
    bh = BoneHierarchy()
    tree = bh.build(layers, centroids=centroids)
    assigns = tree["layer_assignments"]
    assert assigns["face_shadow"] == "Face"
    assert assigns["hair_side_L"] == "Hair_Side_L"
    assert assigns["hair_side_R"] == "Hair_Side_R"
    assert assigns["neck_shadow"] == "Neck"

    flat_names = {b["name"] for b in tree["flat"]}
    assert "Tail" not in flat_names, "无尾巴层时不应挂入悬空 Tail 骨骼"

    # 所有活动骨骼坐标必须在角色横向/纵向合理范围内（绝不能停留在 (0, 60) 或 (0, 200)）
    for b in tree["flat"]:
        assert 200.0 <= b["x"] <= 640.0, f"骨骼 {b['name']} x={b['x']} 偏离角色"
        assert 80.0 <= b["y"] <= 900.0, f"骨骼 {b['name']} y={b['y']} 偏离角色"

    # 变形器应完整认领 face_shadow / neck_shadow / hair_side_L / hair_side_R
    fake_meshes = {
        name: {"vertices": np.array([[centroids[name][0] - 10, centroids[name][1] - 10],
                                     [centroids[name][0] + 10, centroids[name][1] - 10],
                                     [centroids[name][0], centroids[name][1] + 10]]),
               "indices": [(0, 1, 2)], "width": 832, "height": 1248}
        for name in layers
    }
    dh = DeformerHierarchy()
    dtree = dh.build(tree, fake_meshes, layer_names=layers)
    bound = resolve_membership(dtree["deformers"], fake_meshes.keys())
    for required in ("face_shadow", "neck_shadow", "hair_side_L", "hair_side_R"):
        assert required in bound, f"{required} 未绑定到任何变形器"

    # neck_hinge 权重从颈底（跟躯干）向颈顶（跟头）单调平滑递增
    neck_mesh = {
        "vertices": np.array([[410.0, 270.0], [422.0, 270.0], [410.0, 310.0], [422.0, 310.0]]),
        "indices": [(0, 1, 3), (0, 3, 2)],
    }
    pos = {"Neck": (416.0, 290.0), "Body": (416.0, 520.0)}
    raw = MeshGenerator.compute_bone_weights(neck_mesh, pos, "Neck", "Body")
    constrained = MeshGenerator.constrain_weights(neck_mesh, raw, "neck", pos)
    assert constrained["method"] == "neck_hinge"
    w_arr = np.asarray(constrained["weights"])
    assert np.allclose(w_arr.sum(axis=1), 1.0)
    assert w_arr[0, 0] > w_arr[2, 0] + 0.5


def test_unmeasured_leg_pivots_follow_same_side_feet_without_crossing():
    """仅存在裤装 + foot_L/foot_R（无 thigh/calf 层）时，未实测 Leg/Calf 沿同侧插值，不得左右交叉。"""
    from live2d_builder.bones.deformers import BoneHierarchy

    layers = ["face", "clothes_top", "clothes_bottom", "foot_L", "foot_R"]
    # _L = 角色左侧（画面右侧 x=460），_R = 角色右侧（画面左侧 x=360）
    centroids = {
        "face": (410.0, 200.0),
        "clothes_top": (410.0, 420.0),
        "clothes_bottom": (410.0, 620.0),
        "foot_L": (460.0, 1100.0),
        "foot_R": (360.0, 1100.0),
    }
    bh = BoneHierarchy()
    tree = bh.build(layers, centroids=centroids)
    by_name = {b["name"]: (b["x"], b["y"]) for b in tree["flat"]}
    for key in ("Waist", "Leg_L", "Leg_R", "Calf_L", "Calf_R", "Foot_L", "Foot_R"):
        assert key in by_name, f"缺少骨骼 {key}"

    assert by_name["Leg_L"][0] > by_name["Leg_R"][0], f"Leg 左右交叉: {by_name['Leg_L']} vs {by_name['Leg_R']}"
    assert by_name["Calf_L"][0] > by_name["Calf_R"][0], f"Calf 左右交叉: {by_name['Calf_L']} vs {by_name['Calf_R']}"
    assert by_name["Waist"][1] < by_name["Leg_L"][1] < by_name["Calf_L"][1] < by_name["Foot_L"][1]
    assert by_name["Waist"][1] < by_name["Leg_R"][1] < by_name["Calf_R"][1] < by_name["Foot_R"][1]


def test_numbered_lining_preserves_primary_torso_pivot_and_hat_keeps_its_name():
    from live2d_builder.bones.deformers import BoneHierarchy, DeformerHierarchy
    from live2d_builder.exporter.moc3_pipeline import resolve_membership

    bones = BoneHierarchy()
    centers = {"clothes_top": (120, 265), "031_ClothesTopLining": (145, 174),
               "025_HeadWear": (118, 58), "face": (122, 115)}
    for ordered in (centers, dict(reversed(list(centers.items())))):
        names = list(ordered)
        tree = bones.build(names, centroids=ordered)
        assert bones.get_bone_positions(ordered)["Torso"] == centers["clothes_top"]
        assert tree["layer_assignments"]["031_ClothesTopLining"] == "Torso"
        assert tree["layer_assignments"]["025_HeadWear"] == "Hair_Top"
        defs = DeformerHierarchy().build(tree, {}, layer_names=names)
        assert resolve_membership(defs["deformers"], names) == {
            "031_ClothesTopLining": "BodySway", "clothes_top": "BodySway",
            "025_HeadWear": "HeadRig", "face": "HeadRig",
        }


def test_lining_and_headwear_inherit_moving_warps_in_compiled_model():
    from live2d_builder.bones.deformers import BoneHierarchy, DeformerHierarchy
    from live2d_builder.exporter.bindings_export import build_bindings_document
    from live2d_builder.exporter.moc3_model import compile_static_rig
    from live2d_builder.exporter.moc3_pipeline import build_rig_spec, resolve_membership

    boxes = {"clothes_top": (100, 132, 295, 270), "clothes_top_lining": (116, 133, 279, 289),
             "face": (134, 65, 240, 140), "headwear": (93, 39, 284, 80),
             "ribbon": (188, 133, 219, 155), "hair_front": (120, 52, 270, 95)}
    centers = {n: ((x + u) / 2, (y + v) / 2) for n, (x, y, u, v) in boxes.items()}
    bones = BoneHierarchy()
    tree = bones.build(list(boxes), centroids=centers)
    meshes = {
        name: {
            "width": 400, "height": 400, "bbox": (x, y, u - x, v - y),
            "vertices": [(x, y), (u, y), (u, v), (x, v)],
            "indices": [(0, 1, 2), (0, 2, 3)],
            "weights": {"bone_names": [tree["layer_assignments"][name]],
                        "weights": [[1.] for _ in range(4)]},
        } for name, (x, y, u, v) in boxes.items()
    }
    defs = DeformerHierarchy().build(tree, meshes, layer_names=list(meshes))
    expected = {"face": "HeadRig", "headwear": "HeadRig", "hair_front": "HairFrontSwing",
                "clothes_top": "BodySway", "clothes_top_lining": "BodySway",
                "ribbon": "AccessorySwing"}
    assert resolve_membership(defs["deformers"], meshes) == expected
    params = [{"Id": "Param" + name, "Min": -30., "Max": 30., "Value": 0.}
              for name in ("AngleX", "AngleY", "AngleZ", "HairSwing", "AccessorySwing",
                           "BodyAngleZ", "BodyAngleX", "BodyAngleY", "BodySway")]
    params.append({"Id": "ParamBreath", "Min": 0., "Max": 1., "Value": 0.})
    rig = build_rig_spec({
        "meshes": meshes, "deformer_tree": defs, "bone_positions": bones.get_bone_positions(centers),
        "layer_order": list(meshes), "parameters": {"cubism_params": params},
        "canvas_size": (400, 400),
    }, {n: {"page": 0, "u0": 0., "v0": 0., "u1": 1., "v1": 1.} for n in meshes})
    by_id = {d.deformer_id: d for d in rig.deformers}
    assert by_id["HeadRig"].parent_deformer_id == "HeadRotationZ"
    assert by_id["HeadRotationZ"].parent_deformer_id == "BodySway"
    assert by_id["BodySway"].parent_deformer_id == "BodyRotationZ"
    assert by_id["HeadRig"].is_keyformed and by_id["BodySway"].is_keyformed
    for mesh in rig.meshes:
        if mesh.mesh_id in {"clothes_top_lining", "headwear"}:
            assert not mesh.keyform_axes and not mesh.keyform_parameter_id
    doc = compile_static_rig(rig)
    ids = doc.get("deformer.ids")
    owners = doc.get("art_mesh.parent_deformer_indices")
    assert all(i >= 0 for i in owners)
    assert dict(zip(doc.get("art_mesh.ids"), (ids[i] for i in owners))) == expected
    assert {m["id"]: m["deformer"] for m in build_bindings_document(rig)["meshes"]} == expected
