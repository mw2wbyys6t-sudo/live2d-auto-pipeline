"""自有拆分（self_split）回归：边缘/连通域/几何/颜色组合、归属率与后端退役。"""

import numpy as np
import pytest
from PIL import Image

from core.segment_engine.layer_manifest import (
    SOURCE_SEMANTIC_FG_GATED,
    SOURCE_SEMANTIC_HSV_FALLBACK,
    source_for_method,
)
from core.segment_engine.self_split import METHOD_SELF_SPLIT, SelfSplitSegmenter
from core.segment_engine.semantic import SemanticSegmenter


def _character() -> Image.Image:
    """合成一张有描线的立绘：发/脸/上衣/裙/腿/鞋 + 分隔线。"""
    w, h = 160, 240
    arr = np.zeros((h, w, 4), dtype=np.uint8)
    arr[20:60, 40:120] = (90, 130, 170, 255)     # 头发（蓝灰）
    arr[60:100, 40:120] = (240, 200, 170, 255)   # 脸（肤色）
    arr[100:150, 40:120] = (250, 250, 250, 255)  # 上衣（白）
    arr[150:190, 40:120] = (40, 50, 110, 255)    # 裙（藏蓝）
    arr[190:222, 40:120] = (240, 200, 170, 255)  # 腿（肤色）
    arr[222:234, 40:120] = (60, 45, 40, 255)     # 鞋（深棕）
    for y in (60, 100, 150, 190, 222):
        arr[y:y + 2, 40:120] = (10, 10, 10, 255)  # 描线，拆分靠它断开
    return Image.fromarray(arr, "RGBA")


def test_self_split_finds_parts_and_covers_foreground():
    seg = SelfSplitSegmenter()
    parts, report = seg.segment_detailed(_character())

    assert report["method"] == METHOD_SELF_SPLIT
    assert report["foreground_source"] == "alpha"
    # 可见像素归属率：前景里每个像素都要有部件认领（描线也不能丢）。
    assert report["attribution_rate"] >= 0.98, report
    assert {"hair_front", "face", "clothes_top", "clothes_bottom", "legs"} <= set(parts)
    assert report["parts"]["face"]["pixels"] > 1000
    assert report["peak_rss_mb"] > 0
    assert report["elapsed_s"] >= 0
    # 每个部件都记录判定依据的来源统计（连通域数量），不是黑盒。
    assert report["parts"]["face"]["components"] >= 1


def test_self_split_without_alpha_estimates_foreground():
    rgb_only = _character().convert("RGB")
    parts, report = SelfSplitSegmenter().segment_detailed(rgb_only)
    assert report["foreground_source"] in {"border_color", "alpha"}
    assert parts  # 至少切出部件，不返回空


def test_retired_sam_backends_raise_instead_of_silently_degrading():
    for name in ("sam2_gd", "sam", "l2d_sam", "l2d_sam_iter2"):
        with pytest.raises(ValueError, match="已移除"):
            SemanticSegmenter(model_type=name)


def test_self_split_methods_map_to_honest_sources():
    assert source_for_method("self_split_fg_gated") == SOURCE_SEMANTIC_FG_GATED
    assert source_for_method("self_split_color") == SOURCE_SEMANTIC_HSV_FALLBACK
    # 旧产物里的 SAM 方法名不再被粉饰成语义分层：未登记即按颜色兜底处理。
    assert source_for_method("sam2_groundingdino") == SOURCE_SEMANTIC_HSV_FALLBACK


def test_self_split_layer_reports_evidence(tmp_path):
    seg = SemanticSegmenter(model_type="self_split")
    result = seg.layer(_character(), output_dir=str(tmp_path))
    assert result["success"] is True
    assert result["method"] == "self_split_color"  # 合成图无 ISNet 权重
    assert result["self_split"]["part_count"] >= 4
    assert result["layers"]


def _with_background_islands() -> Image.Image:
    """角色 + 背景格子 + 远离角色的白色标注文字（模拟 demo 图的构图）。"""
    w, h = 320, 420
    arr = np.zeros((h, w, 4), dtype=np.uint8)
    arr[...] = (46, 60, 81, 255)                     # 深蓝背景
    arr[::21, :] = (58, 72, 96, 255)                 # 背景格子
    arr[:, ::23] = (58, 72, 96, 255)
    arr[40:380, 120:210] = (240, 200, 170, 255)      # 身体（肤色块）
    arr[40:110, 130:200] = (90, 130, 170, 255)       # 头发
    arr[110:200, 130:200] = (250, 250, 250, 255)     # 上衣
    arr[200:330, 130:200] = (40, 50, 110, 255)       # 裙
    for y in (10, 210, 400):                          # 左右两列的"文字"
        arr[y:y + 9, 8:90] = (255, 255, 255, 255)
        arr[y:y + 9, 230:312] = (255, 255, 255, 255)
    return Image.fromarray(arr, "RGBA").convert("RGB")


def test_background_text_islands_do_not_enter_foreground():
    """没有学习式前景时，背景文字/格子不能被算进前景（也不能拉低归属率）。"""
    image = _with_background_islands()
    parts, report = SelfSplitSegmenter().segment_detailed(image, fg=None)

    assert report["foreground_source"] == "border_color"
    note = report["foreground_note"]
    assert note["island_filter"] == "applied", note
    assert note["dropped_islands"] > 0
    assert note["kept_pixels"] < note["candidate_pixels"]
    # 标注文字在 (20, 12) 一带；被过滤后不该被任何部件认领。
    assert not any(mask[11:20, 8:90].any() for mask in parts.values())
    # 前景像素是角色本身，归属率不再被文字拖低。
    assert report["attribution_rate"] >= 0.9, report


def _anchored_face():
    """一整块脸 + 眼/眉/嘴的色块，脸上没有描线把它们断开。"""
    from core.segment_engine import face_detect

    h, w = 240, 200
    rgb = np.full((h, w, 3), (250, 215, 195), dtype=np.uint8)
    box = (60, 40, 140, 120)
    anchors = face_detect.FaceAnchors(
        box=box, right_eye=(80.0, 75.0), left_eye=(120.0, 75.0), nose=(100.0, 90.0),
        right_mouth=(92.0, 100.0), left_mouth=(108.0, 100.0), source="test",
    )
    rgb[68:82, 72:88] = (40, 40, 60)        # 左眼
    rgb[68:82, 112:128] = (40, 40, 60)      # 右眼
    rgb[58:62, 70:90] = (80, 70, 70)        # 左眉
    rgb[58:62, 110:130] = (80, 70, 70)      # 右眉
    rgb[98:101, 92:108] = (150, 90, 90)     # 嘴
    face = np.zeros((h, w), dtype=bool)
    face[box[1]:box[3], box[0]:box[2]] = True
    return rgb, face, anchors


def test_face_features_are_carved_from_one_face_component():
    """脸没有被描线断开时，仍要按锚点把眼/眉/嘴切出来，且不与脸重叠。"""
    from core.segment_engine.self_split import _Geometry, _carve_face_features

    rgb, face, anchors = _anchored_face()
    geometry = _Geometry(anchors, face)
    out = _carve_face_features({"face": face.copy()}, rgb, geometry, face)

    for name in ("eyes_left", "eyes_right", "eyebrows", "mouth"):
        assert name in out, out.keys()
        assert int(out[name].sum()) >= 8, (name, int(out[name].sum()))
    assert int(out["face"].sum()) < int(face.sum())
    # 切出去的像素从脸上扣掉：部件之间不能重叠（导出层会重复叠色）。
    total = int(sum(m.sum() for m in out.values()))
    union = int(np.any(list(out.values()), axis=0).sum())
    assert total == union


def test_face_features_are_not_invented_without_evidence():
    """脸上没有任何五官色差时不许凭空生成眼/嘴（宁可缺层也不切皮肤）。"""
    from core.segment_engine.self_split import _Geometry, _carve_face_features

    rgb, face, anchors = _anchored_face()
    rgb[...] = (250, 215, 195)              # 整张脸纯肤色
    geometry = _Geometry(anchors, face)
    out = _carve_face_features({"face": face.copy()}, rgb, geometry, face)

    for name in ("eyes_left", "eyes_right", "eyebrows", "mouth"):
        assert name not in out, name
    assert np.array_equal(out["face"], face)


def test_large_canvas_split_stays_bounded():
    """大画布（1500×2200）要在可接受时间内完成，且不逐连通域存整幅掩码。"""
    import time

    base = _character()
    big = base.resize((1500, 2200), Image.NEAREST)
    t = time.time()
    parts, report = SelfSplitSegmenter().segment_detailed(big)
    elapsed = time.time() - t

    assert parts, report
    assert report["attribution_rate"] >= 0.9, report
    assert elapsed < 60, elapsed
    # 报告的峰值 RSS 是进程级数字，这里只要求它被如实记录。
    assert report["peak_rss_mb"] > 0


def test_geometry_degraded_flag_when_face_fills_body(monkeypatch):
    """脸框占满角色高度时必须报 geometry.degraded，而不是悄悄输出错层。

    4K 非等比放大 + 无 YuNet 时实测脸高占角色 31%，颈 352416px、腿 436px；
    上层据此提示改用 ISNet 前景或传 alpha。
    """
    from core.segment_engine import face_detect
    from core.segment_engine import self_split as ss

    huge = face_detect.FaceAnchors(
        box=(40, 10, 120, 200), right_eye=(70.0, 60.0), left_eye=(90.0, 60.0),
        nose=(80.0, 80.0), right_mouth=(72.0, 95.0), left_mouth=(88.0, 95.0),
        source="test",
    )
    monkeypatch.setattr(ss, "_detect_anchors_scaled", lambda *a, **k: huge)
    _, report = ss.SelfSplitSegmenter().segment_detailed(_character())

    geom = report["geometry"]
    assert geom["face_height_ratio"] > 0.28, geom
    assert geom["degraded"] is True, geom


def test_normal_character_geometry_is_not_flagged_degraded():
    _, report = SelfSplitSegmenter().segment_detailed(_character())
    geom = report["geometry"]
    assert geom["degraded"] is False, geom
    assert 0.0 < geom["face_height_ratio"] < 0.60, geom


def test_anchor_detection_is_scale_normalized(monkeypatch):
    """大画布先在归一化尺度上定位，关键点/脸框再按比例还原到原画布。"""
    from core.segment_engine import face_detect
    from core.segment_engine import self_split as ss

    anchors = face_detect.FaceAnchors(
        box=(10, 20, 30, 50), right_eye=(15.0, 25.0), left_eye=(25.0, 25.0),
        nose=(20.0, 32.0), right_mouth=(17.0, 40.0), left_mouth=(23.0, 40.0),
        source="test",
    )
    monkeypatch.setattr(ss.face_detect, "detect_face", lambda rgb, fg=None, **kw: anchors)

    big = np.zeros((800, 1200, 3), dtype=np.uint8)
    fg = np.ones((800, 1200), dtype=bool)
    out = ss._detect_anchors_scaled(big, fg, max_side=400)  # scale = 1200/400 = 3

    assert out is not None
    assert out.box == (30, 60, 90, 150), out.box
    assert out.right_eye == pytest.approx((45.0, 75.0), abs=0.5)
    assert out.left_mouth == pytest.approx((69.0, 120.0), abs=0.5)
    assert out.source.endswith("_scaled")
