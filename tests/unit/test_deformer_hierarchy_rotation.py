"""rotation 变形器的「建不出来」必须可查，不能静默消失。

背景（2026-10-21 实证）：默认 rotation 表里曾声明 ``EyeTrack_L/R``，targets 写
``eyeball_l`` / ``eye_left``，而分层阶段实际产出的层名是 ``eyewhite_left`` /
``irides_left`` / ``eyelid_left``。两套名字对不上，真实流水线里这两条**一个都
不会创建**，于是每次构建都打一条「rotation 变形器未创建 2」——看起来像缺件。

2026-11-18 对照上游逆向资料确认：眼球跟随由 ParamEyeBallX/Y 的双轴网格键形
（``moc3_pipeline.eye_track_keyforms``）负责，不应再叠一层 rotation 变形器。
两条"不落地"的定义因此删除；下面保留的是**判定机制**的用例（目标没命中时
必须给出名字、原因与期望层名）。
"""
import math

import pytest

from live2d_builder.bones.deformers import (
    BoneHierarchy,
    DeformerHierarchy,
    resolve_elbow_joints,
)

#: 取自 Work/base 的真实分层产出（rigged_1792572342/layers/，去掉序号前缀）。
REAL_LAYER_NAMES = [
    "hair_back", "face", "eyelid_left", "eyelid_right",
    "eyewhite_left", "eyewhite_right", "irides_left", "irides_right",
    "hair_front", "eyebrow_L", "eyebrow_R", "nose", "mouth_cavity", "mouth",
    "neck", "clothes_top", "waistband", "collar", "cuff_L", "cuff_R",
    "arm_L", "arm_R",
    "arm_upper_L", "arm_lower_L", "arm_upper_R", "arm_lower_R",
    "hand_L", "hand_R", "clothes_bottom",
    "skirt_hem_L", "skirt_hem_R", "leg_L", "leg_R", "sock_L",
    "sock_R", "shoes_L",
]


def _meshes(names):
    return {n: {"vertices": [[0, 0], [10, 0], [10, 10], [0, 10]]} for n in names}


def _build(names, joints=None):
    return DeformerHierarchy().build(
        {}, _meshes(names), layer_names=names, joints=joints)


def _skipped_reason(out, name):
    return next(
        item["reason_code"] for item in out["rotation_skipped"]
        if item["name"] == name)


def _warp_skip_reason(out, name):
    return next(
        item["reason_code"] for item in out.get("warp_skipped", [])
        if item["name"] == name)


def _passed_elbow(side="R"):
    return {
        "status": "passed",
        "joint_id": f"arm_{side}",
        "pivot": [400.5, 319.8],
        "upper_layer": f"arm_upper_{side}",
        "lower_layer": f"arm_lower_{side}",
    }


def test_real_layer_names_produce_head_arm_and_leg_rotations():
    """真实层名下的 rotation：头 + 双臂 + 双腿（髋/膝各一节）。

    ``HeadRotationZ`` / ``ArmRotation_*`` 没有直接成员网格，靠 ``under`` 链转
    各自子树；``LegRotation_*`` / ``LegLowerRotation_*`` 直接带成员（腿部图层
    本来就不属于任何 warp）。它们都不依赖层名匹配的「空成员」技巧，所以真实层名
    下必须建出来。眼球跟随不是 rotation 变形器（由 ParamEyeBallX/Y 键形负责）。
    """
    joints = {f"arm_{side}": _passed_elbow(side) for side in ("L", "R")}
    out = _build(REAL_LAYER_NAMES, joints=joints)
    types = {d["name"]: d["type"] for d in out["deformers"]}
    assert types, "warp 变形器应当照常建出来"
    assert set(types.values()) == {"warp", "rotation"}, types
    assert [n for n, t in types.items() if t == "rotation"] == [
        "HeadRotationZ", "ArmRotation_L", "ArmRotation_R",
        "LegRotation_L", "LegLowerRotation_L", "LegRotation_R", "LegLowerRotation_R"]
    assert "ForearmRotation_L" not in types
    assert "ForearmRotation_R" not in types
    assert out["rotation_skipped"] == []
    for side in ("L", "R"):
        elbow = types[f"ElbowBend_{side}"]
        assert elbow == "warp"


def test_leg_rotations_are_chained_hip_then_knee():
    """髋转带动整条腿，膝转只动小腿及以下 —— 走路/屈膝才能在一条链上成立。

    腿部图层此前不属于任何变形器，所以这里可以直接带成员（不像手臂要躲开
    肩部抬落 warp）。枢轴取 ``Leg_*`` / ``Calf_*``，绑定阶段据此命中
    ``ParamLegLA/LB`` 与 ``ParamLegRA/RB``。
    """
    out = _build(REAL_LAYER_NAMES)
    by_name = {d["name"]: d for d in out["deformers"]}
    for side in ("L", "R"):
        hip = by_name[f"LegRotation_{side}"]
        knee = by_name[f"LegLowerRotation_{side}"]
        assert hip["pivot_bone"] == f"Leg_{side}"
        assert knee["pivot_bone"] == f"Calf_{side}"
        assert knee["under"] == f"LegRotation_{side}"
        # 成员不重叠：大腿归髋、小腿及以下归膝
        assert set(hip["targets"]).isdisjoint(knee["targets"])


def test_leg_rotations_are_skipped_when_leg_layers_are_missing():
    """半身像（没有腿）不该产出四条空转的腿部 rotation。"""
    out = _build(["hair_back", "face", "clothes_top", "arm_L", "arm_R"])
    names = [d["name"] for d in out["deformers"]]
    assert not [n for n in names if n.startswith("Leg")]
    skipped = {d["name"] for d in out["rotation_skipped"]}
    assert {"LegRotation_L", "LegLowerRotation_L",
            "LegRotation_R", "LegLowerRotation_R"} <= skipped


def test_arm_rotation_is_the_parent_of_the_shoulder_lift_and_elbow_warp():
    """肩转是空成员父级；平滑肘 warp 挂在肩抬落 warp 下面。"""
    joints = {f"arm_{side}": _passed_elbow(side) for side in ("L", "R")}
    out = _build(REAL_LAYER_NAMES, joints=joints)
    by_name = {d["name"]: d for d in out["deformers"]}
    for side in ("L", "R"):
        rot = by_name[f"ArmRotation_{side}"]
        assert rot["type"] == "rotation"
        assert rot["pivot_bone"] == f"ArmBack_{side}"
        assert rot["targets"] == [], "肩转靠 under 链带动整棵肩臂子树"
        lift = by_name[f"ShoulderLift_{side}"]
        assert lift["under"] == f"ArmRotation_{side}"
        elbow = by_name[f"ElbowBend_{side}"]
        assert elbow["profile"] == "elbow_bend"
        expected_param = "ParamArmLB" if side == "L" else "ParamArmRB"
        assert elbow["parameters"] == [expected_param]
        assert elbow["under"] == f"ShoulderLift_{side}"
        assert elbow["grid_rows"] == 4 and elbow["grid_cols"] == 2
        assert elbow["elbow_pivot"] == [400.5, 319.8]
        assert elbow["elbow_pivot_source"] == "joint"


def test_arm_rotation_is_not_built_without_the_arm_layers():
    """没有手臂图层就不该建空转的 rotation：否则多一个「拨了没画面」的滑块。"""
    out = _build(["hair_back", "face", "clothes_top"])
    names = [d["name"] for d in out["deformers"]]
    assert "ArmRotation_L" not in names and "ArmRotation_R" not in names
    skipped = {d["name"]: d["reason"] for d in out["rotation_skipped"]}
    assert {"ArmRotation_L", "ArmRotation_R"} <= set(skipped)
    assert "ShoulderLift_L" in skipped["ArmRotation_L"]


def test_numeric_index_prefix_does_not_lose_warp_deformers():
    """``000_hair_back`` 这类 PSD 导入名必须与 ``hair_back`` 等价。

    ``_normalise`` 早就会去掉序号前缀（骨骼查找一直在用），但 ``build`` 里的
    ``available_norm`` 忘了走同一套归一化：同样的图只是多带了个序号，warp 变形器
    就全部落空 —— 实测（2026-11-01，singer 34 张分层）11 个 → 0 个，
    可驱动参数 27 → 6，而构建与官方内核验收**都照样报通过**。
    """
    plain = _build(REAL_LAYER_NAMES)
    prefixed = _build([f"{i:03d}_{n}" for i, n in enumerate(REAL_LAYER_NAMES)])
    assert [d["name"] for d in prefixed["deformers"]] == [
        d["name"] for d in plain["deformers"]]


def test_skipped_rotation_deformers_are_reported_with_a_reason(monkeypatch):
    """目标没命中的 rotation 变形器必须给出名字、原因与它期望的层名。"""
    spec = {"name": "ProbeRotation", "parent": "Eye_L", "pivot": (-35, -40),
            "type": "rotation", "targets": ["no_such_layer"]}
    monkeypatch.setattr(
        DeformerHierarchy, "DEFAULT_ROTATION_DEFORMERS",
        DeformerHierarchy.DEFAULT_ROTATION_DEFORMERS + [spec])

    joints = {f"arm_{side}": _passed_elbow(side) for side in ("L", "R")}
    out = _build(REAL_LAYER_NAMES, joints=joints)

    skipped = out["rotation_skipped"]
    assert [d["name"] for d in skipped] == ["ProbeRotation"]
    entry = skipped[0]
    assert entry["reason"] == "目标层名未命中"
    assert entry["targets"] == ["no_such_layer"], "必须能看出它原本想挂哪些层"
    assert entry["available_sample"], "必须附上真实层名样本，便于对照"


def test_rotation_deformer_is_still_created_when_targets_really_exist(monkeypatch):
    """功能本身没被删掉：层名真的命中时，rotation 变形器照旧创建。

    这一条防止后人为了「消掉告警」把判定逻辑一起删掉，从而连带废掉 rotation 能力。
    """
    spec = {"name": "ProbeRotation", "parent": "Eye_L", "pivot": (-35, -40),
            "type": "rotation", "targets": ["probe_layer"]}
    monkeypatch.setattr(
        DeformerHierarchy, "DEFAULT_ROTATION_DEFORMERS",
        DeformerHierarchy.DEFAULT_ROTATION_DEFORMERS + [spec])

    # 用一个没被任何默认变形器占用的层名：claimed 是先到先得，借用手臂/腿部
    # 现成层名会被上一条 rotation 抢走，从而误判成「rotation 不再创建」。
    joints = {f"arm_{side}": _passed_elbow(side) for side in ("L", "R")}
    out = _build(REAL_LAYER_NAMES + ["probe_layer"], joints=joints)

    rotation = [d for d in out["deformers"] if d["type"] == "rotation"]
    assert [d["name"] for d in rotation] == [
        "HeadRotationZ", "ArmRotation_L", "ArmRotation_R",
        "LegRotation_L", "LegLowerRotation_L", "LegRotation_R", "LegLowerRotation_R",
        "ProbeRotation"]
    assert out["rotation_skipped"] == []
    probe = next(d for d in rotation if d["name"] == "ProbeRotation")
    assert probe["targets"] == ["probe_layer"]


def test_no_rotation_skips_are_reported_for_the_shipped_defaults():
    """两侧都有合格肘证据时，默认表全部能落地。"""
    joints = {f"arm_{side}": _passed_elbow(side) for side in ("L", "R")}
    out = _build(REAL_LAYER_NAMES, joints=joints)
    assert out["rotation_skipped"] == []


def test_expression_fade_layers_follow_the_single_head_field():
    """腮红 / 眼泪不再各拟合一份头部三轴，而是落进**唯一**那条 HeadRig。

    契约的来处（2026-11-01 实测）：这两类层的网格键形带被**不透明度**
    （ParamCheek / ParamTears）占满，头部三轴进不去，当时没有 warp 就把它们留在原地
    —— ``ParamAngleX/Y/Z = ±30`` 下 ``cheek`` / ``tear_left`` / ``tear_right`` 位移
    **0px**，同姿势脸移 13.15px，腮红与泪痕滑出脸外。所以「必须随头转」这条**没变**，
    变的是由谁负责：Task 3 把 ``CheekFollow`` / ``TearFollow`` 两条各自拟合三轴的
    4×4 网格删掉（它们是头内部 27.1272px 漂移的六个独立场之二），层名改由
    ``HeadRig.targets`` 显式接住。断言因此从「这两个条目存在且 profile=head」
    改成「这三层真的挂在 HeadRig 上」，语义不变、持有者唯一化。
    """
    names = REAL_LAYER_NAMES + ["cheek", "tear_left", "tear_right"]
    out = _build(names)
    warp = {d["name"]: d for d in out["deformers"] if d["type"] == "warp"}
    assert "CheekFollow" not in warp and "TearFollow" not in warp
    # Z 归 HeadRotationZ（rotation），HeadRig 只剩 X/Y —— profile 也必须两轴。
    assert warp["HeadRig"]["profile"] == "head_xy"
    assert warp["HeadRig"]["parameters"] == ["ParamAngleX", "ParamAngleY"]
    rotation = {d["name"]: d for d in out["deformers"] if d["type"] == "rotation"}
    assert rotation["HeadRotationZ"]["under"] == "BodySway"
    assert {"cheek", "tear_left", "tear_right"} <= set(warp["HeadRig"]["targets"])


def test_absent_expression_layers_do_not_create_their_deformers():
    """层不存在就别建空壳变形器：否则会白占一个名额并出现在统计里。"""
    names = [d["name"] for d in _build(REAL_LAYER_NAMES)["deformers"]]
    assert "CheekFollow" not in names and "TearFollow" not in names


def test_the_fade_follow_deformers_are_gone_even_with_the_layers_present():
    """正常场景里这两个名字也**恒不出现** —— 它们是被设计删掉的，不是被过滤掉的。

    上一条走的是「层不存在 → 不建」的降级路径；只看那条会把「条目还在表里、
    只是这次没命中」误读成已删干净。删条目这件事本身要在层齐全时也可观察。
    """
    from live2d_builder.bones.deformers import DeformerHierarchy
    authored = [e["name"] for e in DeformerHierarchy.DEFAULT_WARP_DEFORMERS]
    assert "CheekFollow" not in authored and "TearFollow" not in authored
    names = REAL_LAYER_NAMES + ["cheek", "tear_left", "tear_right"]
    assert all(d["name"] not in ("CheekFollow", "TearFollow")
               for d in _build(names)["deformers"])


def test_old_manifest_with_upper_and_lower_uses_boundary_elbow_warp():
    """旧产物没有 joints：有上下臂网格就能估计肘点并创建平滑 warp。"""
    names = ["arm_upper_L", "arm_lower_L", "cuff_L", "hand_L",
             "arm_upper_R", "arm_lower_R", "cuff_R", "hand_R"]
    out = _build(names)
    by_name = {d["name"]: d for d in out["deformers"]}
    for side in ("L", "R"):
        assert f"ForearmRotation_{side}" not in by_name
        shoulder_targets = set(by_name[f"ShoulderLift_{side}"]["targets"])
        assert shoulder_targets == {f"arm_upper_{side}"}
        elbow = by_name[f"ElbowBend_{side}"]
        assert set(elbow["targets"]) == {
            f"arm_lower_{side}", f"cuff_{side}", f"hand_{side}"}
        assert elbow["elbow_pivot_source"] == "layer_bounds"
        assert "elbow_pivot" in elbow


def test_missing_lower_layer_falls_back_to_shoulder_lift():
    names = ["arm_upper_R", "cuff_R", "hand_R"]
    out = _build(names)
    by_name = {d["name"]: d for d in out["deformers"]}
    assert "ElbowBend_R" not in by_name
    assert "ForearmRotation_R" not in by_name
    assert set(by_name["ShoulderLift_R"]["targets"]) == set(names)
    assert _warp_skip_reason(out, "ElbowBend_R") == "missing_elbow_layers"


def test_rejected_hard_seam_still_allows_smooth_warp_with_valid_pivot():
    """硬缝 rejected 只保留诊断意义，不阻止独立的平滑 warp。"""
    names = ["arm_upper_R", "arm_lower_R", "cuff_R", "hand_R"]
    joints = {
        "arm_R": {
            "status": "rejected",
            "joint_id": "arm_R",
            "pivot": [1, 2],
            "upper_layer": "arm_upper_R",
            "lower_layer": "arm_lower_R",
        }}
    out = _build(names, joints=joints)
    by_name = {d["name"]: d for d in out["deformers"]}
    assert "ForearmRotation_R" not in by_name
    assert by_name["ShoulderLift_R"]["targets"] == ["arm_upper_R"]
    elbow = by_name["ElbowBend_R"]
    assert elbow["elbow_pivot"] == [1.0, 2.0]
    state = resolve_elbow_joints(
        {"arm_R": joints["arm_R"]}, available_layers=names)["R"]
    assert state["enabled"] is False
    assert state["reason_code"] == "seam_rejected"
    assert state["warp_enabled"] is True


@pytest.mark.parametrize("pivot", [
    None,
    [1.0],
    [1.0, 2.0, 3.0],
    [math.nan, 2.0],
    [1.0, math.inf],
    ["1.0", 2.0],
    {"x": 1.0, "y": 2.0},
])
def test_passed_joint_with_an_invalid_pivot_uses_layer_bounds(pivot):
    names = ["arm_upper_R", "arm_lower_R", "cuff_R", "hand_R"]
    record = _passed_elbow("R")
    record["pivot"] = pivot
    out = _build(names, joints={"arm_R": record})
    by_name = {d["name"]: d for d in out["deformers"]}
    assert "ForearmRotation_R" not in by_name
    assert "arm_lower_R" not in by_name["ShoulderLift_R"]["targets"]
    elbow = by_name["ElbowBend_R"]
    assert elbow["elbow_pivot_source"] == "layer_bounds"
    state = resolve_elbow_joints(
        {"arm_R": record}, available_layers=names)["R"]
    assert state["enabled"] is False
    assert state["reason_code"] == "invalid_elbow_pivot"
    assert state["warp_enabled"] is True


def test_invalid_pivot_and_unusable_bounds_fall_back():
    names = ["arm_upper_R", "arm_lower_R", "cuff_R", "hand_R"]
    meshes = _meshes(names)
    meshes["arm_upper_R"]["vertices"] = [[10, 10], [10, 20], [10, 30]]
    hierarchy = DeformerHierarchy()
    out = hierarchy.build({}, meshes, layer_names=names, joints={
        "arm_R": {**_passed_elbow("R"), "pivot": None}})
    by_name = {d["name"]: d for d in out["deformers"]}
    assert "ElbowBend_R" not in by_name
    assert set(by_name["ShoulderLift_R"]["targets"]) == set(names)
    assert _warp_skip_reason(out, "ElbowBend_R") == "elbow_pivot_unavailable"


@pytest.mark.parametrize("record", [
    {},
    {"upper_layer": None, "lower_layer": 123},
    {"joint_id": 123, "source": None, "side": ["R"]},
])
def test_missing_or_non_string_joint_fields_fall_back_safely(record):
    """缺字段可估计 pivot；非法身份/类型按无效记录回退，绝不抛 AttributeError。"""
    names = ["arm_upper_R", "arm_lower_R", "cuff_R", "hand_R"]
    out = _build(names, joints={"arm_R": record})
    by_name = {d["name"]: d for d in out["deformers"]}
    state = resolve_elbow_joints(
        {"arm_R": record}, available_layers=names)["R"]

    if not record:
        # 空记录不是 passed，但缺层字段允许由标准上下臂 bbox 估计。
        assert state["warp_enabled"] is True
        if "ElbowBend_R" in by_name:
            assert by_name["ElbowBend_R"]["elbow_pivot_source"] == "layer_bounds"
        else:
            # 退化 bbox 无法估计时必须安全回退，而不是抛异常。
            assert _warp_skip_reason(out, "ElbowBend_R") == "elbow_pivot_unavailable"
    else:
        assert state["warp_enabled"] is False
        assert state["warp_reason_code"] == "invalid_elbow_joint_record"
        assert "ElbowBend_R" not in by_name
        assert _warp_skip_reason(out, "ElbowBend_R") == "invalid_elbow_joint_record"
        assert set(by_name["ShoulderLift_R"]["targets"]) == set(names)


def test_joint_with_wrong_side_layers_does_not_enable_the_elbow_warp():
    names = ["arm_upper_R", "arm_lower_R", "cuff_R", "hand_R"]
    record = _passed_elbow("R")
    record.update(upper_layer="arm_upper_L", lower_layer="arm_lower_L")
    out = _build(names, joints={"arm_R": record})
    by_name = {d["name"]: d for d in out["deformers"]}
    assert "ElbowBend_R" not in by_name
    assert "ForearmRotation_R" not in by_name
    assert set(by_name["ShoulderLift_R"]["targets"]) == set(names)
    assert _warp_skip_reason(out, "ElbowBend_R") == "joint_cross_side"
    state = resolve_elbow_joints(
        {"arm_R": record}, available_layers=names)["R"]
    assert state["enabled"] is False
    assert state["reason_code"] == "missing_elbow_joint_evidence"


@pytest.mark.parametrize("alias_key,different_pivot", [
    ("arm_right", True),
    ("arm_R_duplicate", False),
    ("arm_L", True),
])
def test_duplicate_or_conflicting_records_disable_bone_and_elbow_warp(
        alias_key, different_pivot):
    """同侧多条证据不能靠 dict 顺序选赢家，骨骼与平滑肘链必须一起禁用。"""
    from live2d_builder.pipeline import Live2DBuilder

    names = ["arm_upper_R", "arm_lower_R", "cuff_R", "hand_R"]
    first = _passed_elbow("R")
    alias = dict(first)
    if different_pivot:
        alias["pivot"] = [900.0, 900.0]
    records = {"arm_R": first, alias_key: alias}

    variants = [records, dict(reversed(list(records.items())))]
    for joints in variants:
        assert Live2DBuilder._elbow_joint_positions(
            joints, available_layers=names) == {}
        out = _build(names, joints=joints)
        by_name = {d["name"]: d for d in out["deformers"]}
        assert "ElbowBend_R" not in by_name
        assert "ForearmRotation_R" not in by_name
        assert set(by_name["ShoulderLift_R"]["targets"]) == set(names)
        assert _warp_skip_reason(out, "ElbowBend_R") == "joint_conflict"
        state = resolve_elbow_joints(joints, available_layers=names)["R"]
        assert state["enabled"] is False
        assert state["reason_code"] == "joint_conflict"


def test_passed_joint_with_missing_lower_layer_keeps_cuff_and_hand_on_shoulder():
    names = ["arm_upper_R", "cuff_R", "hand_R"]
    out = _build(names, joints={"arm_R": _passed_elbow("R")})
    by_name = {d["name"]: d for d in out["deformers"]}
    assert "ElbowBend_R" not in by_name
    assert "ForearmRotation_R" not in by_name
    assert set(by_name["ShoulderLift_R"]["targets"]) == set(names)
    assert _warp_skip_reason(out, "ElbowBend_R") == "missing_elbow_layers"
    state = resolve_elbow_joints(
        {"arm_R": _passed_elbow("R")}, available_layers=names)["R"]
    assert state["enabled"] is False
    assert state["reason_code"] == "missing_elbow_layers"


def test_elbow_warp_reserves_only_that_sides_forearm_targets():
    names = ["arm_upper_L", "arm_lower_L", "cuff_L", "hand_L",
             "arm_upper_R", "arm_lower_R", "cuff_R", "hand_R"]
    out = _build(names, joints={"arm_R": _passed_elbow("R")})
    by_name = {d["name"]: d for d in out["deformers"]}

    assert set(by_name["ShoulderLift_R"]["targets"]) == {"arm_upper_R"}
    elbow = by_name["ElbowBend_R"]
    assert {"arm_lower_R", "cuff_R", "hand_R"} <= set(elbow["targets"])
    assert elbow["parent"] == "ForearmBack_R"
    assert elbow["under"] == "ShoulderLift_R"
    assert elbow["parameters"] == ["ParamArmRB"]

    # 左侧没有 joint，但有上下臂网格，因此旧 manifest 路径也应独立启用。
    left = by_name["ElbowBend_L"]
    assert left["elbow_pivot_source"] == "layer_bounds"
    assert set(by_name["ShoulderLift_L"]["targets"]) == {"arm_upper_L"}
    assert "ForearmRotation_L" not in by_name


@pytest.mark.parametrize("upper_name", [
    "arm_upper_R", "upper_arm_R", "arm_R",
    "upper_arm_back_right", "sleeve_R",
])
def test_shoulder_lift_recognises_all_upper_arm_aliases(upper_name):
    out = _build([upper_name])
    shoulder = next(
        d for d in out["deformers"] if d["name"] == "ShoulderLift_R")
    assert shoulder["targets"] == [upper_name]


@pytest.mark.parametrize("side", ["L", "R"])
@pytest.mark.parametrize("spelling", ["short", "long"])
@pytest.mark.parametrize("role,base", [
    ("upper", "arm_upper"),
    ("upper", "upper_arm"),
    ("upper", "arm_upper_back"),
    ("upper", "upper_arm_back"),
    ("lower", "arm_lower"),
    ("lower", "lower_arm"),
    ("lower", "forearm"),
    ("lower", "arm_lower_back"),
    ("lower", "lower_arm_back"),
    ("lower", "forearm_back"),
])
@pytest.mark.parametrize("warp_enabled", [True, False])
def test_all_arm_aliases_have_an_owner_in_elbow_and_fallback(
        side, spelling, role, base, warp_enabled):
    """All authored upper/lower aliases are claimed in both branch states."""
    from live2d_builder.exporter.moc3_pipeline import resolve_membership

    suffix = side if spelling == "short" else ("left" if side == "L" else "right")
    canonical_upper = f"arm_upper_{suffix}"
    canonical_lower = f"arm_lower_{suffix}"
    aliased = f"{base}_{suffix}"
    upper = aliased if role == "upper" else canonical_upper
    lower = aliased if role == "lower" else canonical_lower
    names = [upper, lower]

    joints = None
    if not warp_enabled:
        first = _passed_elbow(side)
        first.update(upper_layer=upper, lower_layer=lower)
        alias = dict(first)
        alias["pivot"] = [900.0, 900.0]
        alias_key = f"arm_{'left' if side == 'L' else 'right'}"
        joints = {f"arm_{side}": first, alias_key: alias}

    out = _build(names, joints=joints)
    by_name = {d["name"]: d for d in out["deformers"]}
    shoulder_name = f"ShoulderLift_{side}"
    elbow_name = f"ElbowBend_{side}"
    shoulder_targets = set(by_name[shoulder_name]["targets"])

    if warp_enabled:
        elbow_targets = set(by_name[elbow_name]["targets"])
        assert upper in shoulder_targets
        assert lower in elbow_targets
        assert lower not in shoulder_targets
        expected = {upper: shoulder_name, lower: elbow_name}
    else:
        assert elbow_name not in by_name
        assert {upper, lower} <= shoulder_targets
        expected = {upper: shoulder_name, lower: shoulder_name}

    assert resolve_membership(out["deformers"], names) == expected
    assert f"ForearmRotation_{side}" not in by_name


@pytest.mark.parametrize("side", ["L", "R"])
@pytest.mark.parametrize("joint_status", ["missing", "unknown", "rejected", "conflict"])
def test_long_side_names_have_an_owner_in_fallback_and_elbow(side, joint_status):
    suffix = "left" if side == "L" else "right"
    upper = f"arm_upper_{suffix}"
    lower = f"arm_lower_{suffix}"
    forearm = f"forearm_{suffix}"
    cuff = f"cuff_{suffix}"
    hand = f"hand_{suffix}"
    names = [upper, lower, forearm, cuff, hand]
    joints = None
    if joint_status != "missing":
        record = _passed_elbow(side)
        record.update(upper_layer=upper, lower_layer=lower)
        if joint_status in {"unknown", "rejected"}:
            record["status"] = joint_status
        joints = {f"arm_{side}": record}
        if joint_status == "conflict":
            joints[f"arm_{'R' if side == 'L' else 'L'}"] = dict(record)

    out = _build(names, joints=joints)
    by_name = {d["name"]: d for d in out["deformers"]}
    shoulder = by_name[f"ShoulderLift_{side}"]
    enabled = joint_status != "conflict"
    if enabled:
        elbow = by_name[f"ElbowBend_{side}"]
        assert shoulder["targets"] == [upper]
        assert set(elbow["targets"]) == {lower, forearm, cuff, hand}
        owners = {name: "elbow" for name in elbow["targets"]}
    else:
        assert f"ElbowBend_{side}" not in by_name
        assert set(shoulder["targets"]) == set(names)
        owners = {}
    owners.update({name: "shoulder" for name in shoulder["targets"]})

    for name in names:
        expected = "shoulder" if name == upper or not enabled else "elbow"
        assert owners.get(name) == expected, (name, owners)


def test_numeric_prefixed_targets_return_original_names_and_reach_membership():
    from live2d_builder.exporter.moc3_pipeline import resolve_membership

    names = ["000_arm_upper_R", "001_arm_lower_R", "002_cuff_R", "003_hand_R"]
    record = _passed_elbow("R")
    out = _build(names, joints={"arm_R": record})
    by_name = {d["name"]: d for d in out["deformers"]}

    assert by_name["ShoulderLift_R"]["targets"] == ["000_arm_upper_R"]
    assert by_name["ElbowBend_R"]["targets"] == [
        "001_arm_lower_R", "002_cuff_R", "003_hand_R"]
    owned = resolve_membership(out["deformers"], names)
    assert owned == {
        "000_arm_upper_R": "ShoulderLift_R",
        "001_arm_lower_R": "ElbowBend_R",
        "002_cuff_R": "ElbowBend_R",
        "003_hand_R": "ElbowBend_R",
    }


def test_shoulder_lift_targets_shrink_to_what_really_exists():
    """分层里没有袖口 / 手时不该凭空多出目标（命中过滤照常生效）。"""
    out = _build(["arm_L", "arm_R"])
    warp = {d["name"]: d for d in out["deformers"] if d["type"] == "warp"}
    assert warp["ShoulderLift_L"]["targets"] == ["arm_L"]
    assert warp["ShoulderLift_R"]["targets"] == ["arm_R"]


def test_neck_leans_with_the_torso():
    """领口画在脖子上：脖子进入分级颈场后，仍须通过 NeckBand→BodySway 继承躯干倾摆。"""
    out = _build(REAL_LAYER_NAMES)
    warp = {d["name"]: d for d in out["deformers"] if d["type"] == "warp"}
    assert "neck" in warp["NeckBand"]["targets"]
    assert warp["NeckBand"]["under"] == "BodySway"


def test_shoulder_lift_also_carries_the_body_lean():
    """抬肩那条变形器要同时接住躯干的四个倾摆轴，手臂才会跟着身子一起摆。"""
    out = _build(REAL_LAYER_NAMES)
    warp = {d["name"]: d for d in out["deformers"] if d["type"] == "warp"}
    assert warp["ShoulderLift_L"]["profile"] == "lift_lean"
    assert warp["ShoulderLift_L"]["parameters"] == [
        "ParamShoulderL", "ParamBodyAngleX", "ParamBodyAngleY",
        "ParamBodySway", "ParamBreath"]
