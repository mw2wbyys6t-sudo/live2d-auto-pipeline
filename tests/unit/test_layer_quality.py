"""质量门（layer_quality）的命名归一与结构层去碎点。

为什么要单独锁这个：合成器会把 ``eyes_left`` 拆成 ``eyewhite_left`` +
``irides_left``、把 ``legs`` 拆成 ``leg_L``/``leg_R``。质量门如果拿原始层名
直接比对，就会把**已经分好的**部件报成缺失——实测在 demo 输入上白报 2 条
缺陷，正好把 defect_count 顶到 ``MAX_DEFECTS``，产品于是把自己的正确输出
判成失败。这里是那条修复的回归测试。
"""

import io
import contextlib
import json

import numpy as np
import pytest
from PIL import Image

from core.segment_engine import layer_quality as LQ
from core.segment_engine.semantic import SemanticLayerer

H = W = 200


def rect(x0, y0, x1, y1):
    m = np.zeros((H, W), dtype=bool)
    m[y0:y1, x0:x1] = True
    return m


def clean_parts():
    return {
        "hair_back": rect(20, 10, 180, 120),
        "hair_front": rect(60, 10, 140, 55),
        "face": rect(70, 30, 130, 100),
        "eyebrows": rect(75, 40, 125, 48),
        "eyes_left": rect(78, 50, 96, 62),
        "eyes_right": rect(104, 50, 122, 62),
        "nose": rect(95, 66, 105, 78),
        "mouth": rect(85, 82, 115, 94),
        "neck": rect(88, 100, 112, 118),
        "clothes_top": rect(60, 118, 140, 160),
        "clothes_bottom": rect(65, 150, 135, 185),
        "arms": rect(40, 120, 60, 165),
        "hands": rect(38, 165, 52, 180),
        "legs": rect(80, 185, 120, 199),
        "accessories": rect(95, 120, 105, 150),
    }


def _overlapping_arm_masks():
    upper = rect(20, 20, 60, 60)
    lower = rect(30, 30, 70, 70)
    return {"arm_upper_R": upper, "arm_lower_R": lower}


def _arm_rgba(mask, color=(200, 100, 50, 255)):
    pixels = np.zeros((H, W, 4), dtype=np.uint8)
    pixels[mask] = color
    return pixels


def _elbow_joint(status="passed", bbox=(30, 30, 59, 59)):
    return {
        "joint_id": "arm_R",
        "source": "arm_R",
        "upper_layer": "arm_upper_R",
        "lower_layer": "arm_lower_R",
        "status": status,
        "overlap_bbox": None if bbox is None else list(bbox),
    }


class TestElbowJointOverlap:
    def test_passed_bbox_and_identical_rgba_exempt_only_this_pair(self, tmp_path):
        masks = _overlapping_arm_masks()
        joints = {"arm_R": _elbow_joint()}
        upper_pixels = _arm_rgba(masks["arm_upper_R"])
        lower_pixels = _arm_rgba(masks["arm_lower_R"])
        Image.fromarray(upper_pixels, "RGBA").save(tmp_path / "arm_upper_R.png")
        Image.fromarray(lower_pixels, "RGBA").save(tmp_path / "arm_lower_R.png")
        (tmp_path / "layer_manifest.json").write_text(
            json.dumps({"schema_version": "1.2", "joints": joints}),
            encoding="utf-8",
        )

        ordinary = LQ.check_overlap(masks)
        assert len(ordinary) == 1 and "arm_upper_R" in ordinary[0]
        assert LQ.check_overlap(masks, joints) == []
        assert LQ.joint_overlap_evidence(tmp_path, joints) == []

        # score() 必须从 manifest 读取 joints，并把目录交给 RGBA 证据检查。
        scored = LQ.score(tmp_path, require=())
        assert "error" not in scored
        assert "pairwise_overlap" not in scored["defects"]
        assert "joint_overlap_evidence" not in scored["defects"]

    @pytest.mark.parametrize("mode", ["no_joints", "rejected"])
    def test_missing_or_rejected_joint_does_not_exempt_high_iou(self, mode):
        masks = _overlapping_arm_masks()
        if mode == "no_joints":
            joints = None
        else:
            joints = {"arm_R": _elbow_joint(status="rejected", bbox=None)}

        found = LQ.check_overlap(masks, joints)

        assert len(found) == 1
        assert "arm_upper_R" in found[0] and "arm_lower_R" in found[0]

    def test_out_of_bbox_intersection_reports_overlap_and_evidence(self, tmp_path):
        masks = _overlapping_arm_masks()
        # 实际交集为 [30,30,59,59]；这个 bbox 漏掉了左上部分。
        joints = {"arm_R": _elbow_joint(bbox=(40, 40, 59, 59))}
        Image.fromarray(_arm_rgba(masks["arm_upper_R"]), "RGBA").save(
            tmp_path / "arm_upper_R.png")
        Image.fromarray(_arm_rgba(masks["arm_lower_R"]), "RGBA").save(
            tmp_path / "arm_lower_R.png")

        evidence = LQ.joint_overlap_evidence(tmp_path, joints)
        scored = LQ.score_masks(
            masks, require=(), joints=joints, layers_dir=tmp_path)

        assert len(LQ.check_overlap(masks, joints)) == 1
        assert any(("不一致" in message or "超出" in message)
                   for message in evidence)
        assert "pairwise_overlap" in scored["defects"]
        assert "joint_overlap_evidence" in scored["defects"]

    @pytest.mark.parametrize("channel", ["rgb", "alpha"])
    def test_rgba_conflict_is_an_evidence_defect(self, tmp_path, channel):
        masks = _overlapping_arm_masks()
        joints = {"arm_R": _elbow_joint()}
        upper_pixels = _arm_rgba(masks["arm_upper_R"])
        lower_pixels = _arm_rgba(masks["arm_lower_R"])
        if channel == "rgb":
            lower_pixels[30, 30, :3] = (1, 2, 3)
        else:
            # 仍然 > 0，保证它属于实际 alpha 交集，而不是变成空掩码。
            lower_pixels[30, 30, 3] = 20
        Image.fromarray(upper_pixels, "RGBA").save(tmp_path / "arm_upper_R.png")
        Image.fromarray(lower_pixels, "RGBA").save(tmp_path / "arm_lower_R.png")

        evidence = LQ.joint_overlap_evidence(tmp_path, joints)
        scored = LQ.score_masks(
            masks, require=(), joints=joints, layers_dir=tmp_path)

        assert any("RGBA 不一致" in message for message in evidence)
        assert "joint_overlap_evidence" in scored["defects"]
        # 单独证明 evidence 缺陷使计数 +1，而不是仅由 verdict 间接体现。
        without_evidence = LQ.score_masks(
            masks, require=(), joints=joints, layers_dir=None)
        assert "joint_overlap_evidence" not in without_evidence["defects"]
        assert scored["defect_count"] == without_evidence["defect_count"] + 1
        assert scored["defect_count"] == sum(
            len(items) for items in scored["defects"].values())

    def test_zero_delta_empty_intersection_does_not_require_bbox_or_pixels(
        self, tmp_path
    ):
        upper = rect(20, 20, 40, 60)
        lower = rect(40, 20, 80, 60)  # x=40 不属于 upper，交集为空
        masks = {"arm_upper_R": upper, "arm_lower_R": lower}
        joints = {"arm_R": _elbow_joint(bbox=None)}
        Image.fromarray(_arm_rgba(upper), "RGBA").save(
            tmp_path / "arm_upper_R.png")
        Image.fromarray(_arm_rgba(lower), "RGBA").save(
            tmp_path / "arm_lower_R.png")

        assert LQ.check_overlap(masks, joints) == []
        assert LQ.joint_overlap_evidence(tmp_path, joints) == []
        scored = LQ.score_masks(
            masks, require=(), joints=joints, layers_dir=tmp_path)
        assert "joint_overlap_evidence" not in scored["defects"]
        assert "pairwise_overlap" not in scored["defects"]

    def test_another_layer_pair_is_not_whitelisted(self):
        masks = _overlapping_arm_masks()
        masks["sleeve_R"] = masks.pop("arm_lower_R")
        joints = {"arm_R": _elbow_joint()}

        assert len(LQ.check_overlap(masks, joints)) == 1

    @pytest.mark.parametrize("mutation", [
        "joint_id", "upper_layer", "lower_layer",
    ])
    def test_mismatched_joint_identity_or_layers_is_not_evidence(
        self, tmp_path, mutation
    ):
        masks = _overlapping_arm_masks()
        record = _elbow_joint()
        if mutation == "joint_id":
            record["joint_id"] = "arm_L"
        else:
            record[mutation] = record[mutation].replace("_R", "_L")
        joints = {"arm_R": record}
        Image.fromarray(_arm_rgba(masks["arm_upper_R"]), "RGBA").save(
            tmp_path / "arm_upper_R.png")
        Image.fromarray(_arm_rgba(masks["arm_lower_R"]), "RGBA").save(
            tmp_path / "arm_lower_R.png")

        assert len(LQ.check_overlap(masks, joints)) == 1
        errors = LQ.joint_overlap_evidence(tmp_path, joints)
        assert any("不一致" in message for message in errors)

    def test_oversized_bbox_is_rejected_and_small_rounding_error_is_accepted(
        self, tmp_path
    ):
        masks = _overlapping_arm_masks()
        Image.fromarray(_arm_rgba(masks["arm_upper_R"]), "RGBA").save(
            tmp_path / "arm_upper_R.png")
        Image.fromarray(_arm_rgba(masks["arm_lower_R"]), "RGBA").save(
            tmp_path / "arm_lower_R.png")

        # 实际交集 [30,30,59,59]；仅允许 2px 的稳定化/取整误差。
        rounded = {"arm_R": _elbow_joint(bbox=(28, 32, 61, 57))}
        assert LQ.check_overlap(masks, rounded) == []
        assert LQ.joint_overlap_evidence(tmp_path, rounded) == []

        # 即使画布内且包含实际交集，也不能用全画布大框豁免普通重叠。
        oversized = {"arm_R": _elbow_joint(bbox=(0, 0, 100, 100))}
        assert len(LQ.check_overlap(masks, oversized)) == 1
        assert LQ.joint_overlap_evidence(tmp_path, oversized)

        # 超大到越出画布：同样不得成为整图豁免。
        outside = {"arm_R": _elbow_joint(bbox=(0, 0, 250, 199))}
        assert len(LQ.check_overlap(masks, outside)) == 1
        assert LQ.joint_overlap_evidence(tmp_path, outside)

    def test_numeric_prefixed_layer_names_are_accepted(self, tmp_path):
        masks = {
            "000_arm_upper_R": rect(20, 20, 60, 60),
            "001_arm_lower_R": rect(30, 30, 70, 70),
        }
        record = _elbow_joint()
        joints = {"arm_R": record}
        Image.fromarray(_arm_rgba(masks["000_arm_upper_R"]), "RGBA").save(
            tmp_path / "000_arm_upper_R.png")
        Image.fromarray(_arm_rgba(masks["001_arm_lower_R"]), "RGBA").save(
            tmp_path / "001_arm_lower_R.png")

        assert LQ.check_overlap(masks, joints) == []
        assert LQ.joint_overlap_evidence(tmp_path, joints) == []

    def test_missing_rgba_file_has_explicit_evidence_error(self, tmp_path):
        errors = LQ.joint_overlap_evidence(
            tmp_path, {"arm_R": _elbow_joint()})

        assert any("无法读取" in message and "arm_R" in message
                   for message in errors)

    def test_passed_with_intersection_but_missing_bbox_is_evidence_error(
        self, tmp_path
    ):
        masks = _overlapping_arm_masks()
        Image.fromarray(_arm_rgba(masks["arm_upper_R"]), "RGBA").save(
            tmp_path / "arm_upper_R.png")
        Image.fromarray(_arm_rgba(masks["arm_lower_R"]), "RGBA").save(
            tmp_path / "arm_lower_R.png")

        errors = LQ.joint_overlap_evidence(
            tmp_path, {"arm_R": _elbow_joint(bbox=None)})

        assert any("缺少 overlap_bbox" in message for message in errors)

    def test_mismatched_png_sizes_are_explicit_evidence_error(self, tmp_path):
        masks = _overlapping_arm_masks()
        Image.fromarray(_arm_rgba(masks["arm_upper_R"]), "RGBA").save(
            tmp_path / "arm_upper_R.png")
        Image.fromarray(np.zeros((H - 1, W, 4), dtype=np.uint8), "RGBA").save(
            tmp_path / "arm_lower_R.png")

        errors = LQ.joint_overlap_evidence(
            tmp_path, {"arm_R": _elbow_joint()})

        assert any("尺寸不一致" in message for message in errors)

    def test_corrupt_manifest_is_safe_and_does_not_approve_overlap(self, tmp_path):
        masks = _overlapping_arm_masks()
        Image.fromarray(_arm_rgba(masks["arm_upper_R"]), "RGBA").save(
            tmp_path / "arm_upper_R.png")
        Image.fromarray(_arm_rgba(masks["arm_lower_R"]), "RGBA").save(
            tmp_path / "arm_lower_R.png")
        (tmp_path / "layer_manifest.json").write_text("{not json", encoding="utf-8")

        assert LQ.load_joints(tmp_path) == {}
        scored = LQ.score(tmp_path, require=())
        assert "error" not in scored
        assert "pairwise_overlap" in scored["defects"]


class TestCanonicalNaming:
    def test_split_eye_names_satisfy_required_parts(self):
        parts = clean_parts()
        parts.pop("eyes_left")
        parts.pop("eyes_right")
        parts["eyewhite_left"] = rect(78, 50, 96, 62)
        parts["eyewhite_right"] = rect(104, 50, 122, 62)

        assert LQ.check_required(parts) == []
        assert "eyes_left" not in LQ.missing_standard(parts)
        assert "eyes_right" not in LQ.missing_standard(parts)

    def test_split_leg_name_satisfies_unsided_requirement(self):
        parts = clean_parts()
        parts.pop("legs")
        parts["leg_L"] = rect(80, 185, 100, 199)
        parts["leg_R"] = rect(100, 185, 120, 199)

        assert "legs" not in LQ.missing_standard(parts)

    def test_missing_side_is_still_reported(self):
        """只给了左眼时，右眼该继续报缺失——归一不能变成「只要有眼睛就算」。"""
        parts = clean_parts()
        parts.pop("eyes_right")

        assert any("eyes_right" in msg for msg in LQ.check_required(parts))

    def test_eye_is_not_satisfied_by_iris_alone_when_white_missing(self):
        parts = clean_parts()
        parts.pop("eyes_left")
        parts["irides_left"] = rect(84, 52, 92, 60)

        # 虹膜归一为 eye_iris，不等同于眼白；左眼仍算缺失
        assert any("eyes_left" in msg for msg in LQ.check_required(parts))

    def test_unknown_names_are_not_merged_together(self):
        index = LQ.canonical_index({
            "whatever_a": rect(0, 0, 5, 5),
            "whatever_b": rect(10, 10, 15, 15),
        })

        assert index == {}

    def test_split_layers_union_keeps_pixels(self):
        left = rect(78, 50, 96, 62)
        right = rect(104, 50, 122, 62)
        index = LQ.canonical_index({
            "eyewhite_left": left,
            "irides_left": left,
            "eyewhite_right": right,
        })

        merged = LQ.part_mask(index, "eyes_left")
        assert merged is not None
        assert int(merged.sum()) == int(left.sum())


class TestDespeckle:
    def test_stray_dots_are_dropped_and_blocks_kept(self):
        mask = np.zeros((60, 60), dtype=bool)
        mask[10:40, 10:40] = True          # 真正的一块
        mask[2, 2] = mask[2, 3] = mask[50, 55] = True   # 抗锯齿碎点

        out = SemanticLayerer._despeckle(mask, min_area=16)

        assert out[10:40, 10:40].all()
        assert not out[2, 2] and not out[2, 3] and not out[50, 55]

    def test_small_but_solid_part_survives_when_budget_allows(self):
        """鼻子只有几个像素，阈值定得比它小的时候必须原样保留。"""
        mask = np.zeros((30, 30), dtype=bool)
        mask[10:13, 10:13] = True          # 9 px

        out = SemanticLayerer._despeckle(mask, min_area=4)

        assert int(out.sum()) == 9

    def test_empty_mask_is_returned_unchanged(self):
        mask = np.zeros((10, 10), dtype=bool)

        assert not SemanticLayerer._despeckle(mask, min_area=4).any()


class TestSynthesizedOverlayIsNotAnOverExtension:
    """合成层（闭眼图 / 口内）与它**取自**的层 100% 重叠是设计，不是越界扩张。

    闭眼图就是眼睛那块面积填成的皮肤，口内就是嘴线那块面积填的暖色 ——
    它们与源层必然完全重合。质量门按"谁盖住谁"判缺陷，认不出这条关系就会把
    自己的正确输出判成不合格（实测 5 条，正好占满 ``MAX_DEFECTS`` 门槛）。
    """

    def test_closed_eye_image_covering_the_eye_is_a_note_not_a_defect(self):
        parts = clean_parts()
        parts.pop("eyes_left")
        # 真实分层里眼白与虹膜是**两块不相交**的区域（实测眼白 166 px、
        # 虹膜 236 px，交集 0），闭眼图是两者并集那 402 px。
        # 放在脸外的空白处，免得与夹具里别的部件相交。
        parts["eyewhite_left"] = rect(10, 150, 28, 162)
        parts["irides_left"] = rect(29, 150, 47, 162)
        parts["eyelid_left"] = rect(10, 150, 47, 162)

        bad, notes = LQ.check_duplicates(parts)

        assert bad == [], f"合成层被误报成越界扩张: {bad}"
        assert any("eyelid_left" in note for note in notes)

    def test_mouth_cavity_covering_the_mouth_is_a_note_not_a_defect(self):
        parts = clean_parts()
        parts["mouth_cavity"] = rect(85, 82, 115, 94)   # 与嘴线层完全重合

        bad, notes = LQ.check_duplicates(parts)

        assert bad == [], f"口内层被误报成越界扩张: {bad}"
        assert any("mouth_cavity" in note for note in notes)

    def test_a_real_over_extension_is_still_reported(self):
        """豁免只认「合成层 ↔ 它取自的层」这一对；真的越界扩张照报不误。"""
        parts = clean_parts()
        parts["eyelid_left"] = rect(78, 50, 96, 62)
        # 闭眼图盖住了**嘴线** —— 不是它的源层，是真越界
        parts["eyelid_left"] = rect(78, 50, 115, 94)

        bad, _notes = LQ.check_duplicates(parts)

        assert bad, "闭眼图盖住嘴线这种真越界必须报出来"


class TestRestInvisibleLayersAreExempt:
    """腮红/眼泪静止时**不画**（rest_opacity=0），不能算越界扩张。

    它们与眼睛/脸天然大面积重叠，但静止姿态下根本不存在；运行时的可见性由参数
    键形控制。质量门若按"谁盖住谁"判缺陷，会把设计报成故障。
    """

    def test_cheek_overlapping_face_is_not_a_defect(self):
        parts = clean_parts()
        parts["cheek"] = rect(72, 60, 92, 78)      # 落在 face 里

        bad, _notes = LQ.check_duplicates(parts)

        assert bad == [], f"腮红被误报: {bad}"

    def test_tear_overlapping_the_eye_is_not_a_defect(self):
        parts = clean_parts()
        parts["tear_left"] = rect(78, 52, 96, 62)  # 与 eyes_left 几乎重合

        bad, _notes = LQ.check_duplicates(parts)
        overlap = LQ.check_overlap(parts)

        assert bad == [], f"眼泪被误报: {bad}"
        assert overlap == [], f"眼泪被误报为两两重叠: {overlap}"

    def test_other_layers_still_checked(self):
        """豁免只针对这几个层；普通层的重叠照旧要报。"""
        parts = clean_parts()
        parts["cheek"] = rect(72, 60, 92, 78)
        # arms 不是 amodal 层，吞掉 clothes_bottom 就是真缺陷
        parts["arms"] = rect(60, 140, 140, 190)

        bad, _notes = LQ.check_duplicates(parts)

        assert bad, "普通层的越界扩张被豁免掉了"


class TestSelftest:
    def test_module_selftest_reports_no_false_alarms(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = LQ.selftest()

        assert code == 0, buf.getvalue()
        assert "干净集 0 缺陷" in buf.getvalue()


@pytest.mark.parametrize("part", ["eyes_left", "eyes_right"])
def test_required_eye_parts_are_side_aware(part):
    parts = clean_parts()
    parts.pop(part)

    assert LQ.check_required(parts), f"缺 {part} 时必须报缺陷"
