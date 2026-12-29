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


def test_light_blue_clothing_is_not_absorbed_into_hair():
    """浅色偏蓝面料（白衬衫/白袜）B-R 虽大，但不能被当成发色。"""
    arr = np.array(_character())
    arr[102:148, 40:120] = (229, 224, 246, 255)  # 白衬衫，B-R=17
    parts, _report = SelfSplitSegmenter().segment_detailed(Image.fromarray(arr, "RGBA"))
    shirt = np.zeros((240, 160), dtype=bool)
    shirt[104:148, 40:120] = True
    clothing = parts["clothes_top"] | parts.get("arms", np.zeros_like(shirt))
    assert (clothing & shirt).sum() >= shirt.sum() * 0.8
    assert not (parts.get("hair_back", np.zeros_like(shirt)) & shirt).any()


def test_nose_zone_rejects_bangs_and_side_ribbons():
    """鼻子只能来自中轴鼻区；刘海高光、颈侧发带不能拼成 nose 碎片。"""
    from core.segment_engine.self_split import _Comp, _Geometry

    rgb, face, anchors = _anchored_face()
    geometry = _Geometry(anchors, face, rgb)
    bangs = _Comp(1, 80, (70, 58, 90, 63), np.array([230, 220, 250]))
    ribbon = _Comp(2, 60, (60, 100, 68, 118), np.array([200, 60, 90]))
    nose = _Comp(3, 20, (96, 86, 104, 94), np.array([180, 120, 110]))
    assert not geometry.in_nose_zone(bangs)
    assert not geometry.in_nose_zone(ribbon)
    assert geometry.in_nose_zone(nose)


def test_self_split_layer_reports_evidence(tmp_path, monkeypatch):
    # Exercise the no-weight fallback even on a machine with local ISNet.
    monkeypatch.setattr(SemanticSegmenter, "_segment_isnet", lambda self, image: [])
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
    """脸框占满角色高度、且没有更可信的候选时，必须报 geometry.degraded。

    4K 非等比放大 + 无 YuNet 时实测脸高占角色 31%，颈 352416px、腿 436px；
    上层据此提示改用 ISNet 前景或传 alpha。这里把头部 ROI 兜底也关掉，确保
    退化时**如实上报**这条路径本身没被兜底掩盖（兜底路径另有专门用例）。
    """
    from core.segment_engine import face_detect
    from core.segment_engine import self_split as ss

    huge = face_detect.FaceAnchors(
        box=(40, 10, 120, 200), right_eye=(70.0, 60.0), left_eye=(90.0, 60.0),
        nose=(80.0, 80.0), right_mouth=(72.0, 95.0), left_mouth=(88.0, 95.0),
        source="test",
    )
    monkeypatch.setattr(ss, "_detect_anchors_scaled", lambda *a, **k: huge)
    monkeypatch.setattr(ss, "_head_band_anchors", lambda *a, **k: (None, {"band": "disabled"}))
    _, report = ss.SelfSplitSegmenter().segment_detailed(_character())

    geom = report["geometry"]
    assert geom["face_height_ratio"] > 0.28, geom
    assert geom["degraded"] is True, geom
    assert report["face_source"] == "test"          # 不被兜底框冒充
    assert report["anchors"]["chosen"] == "test"
    assert report["anchors"]["fallback"] == "none"


def test_untrusted_face_box_is_replaced_by_head_band(monkeypatch):
    """框内几乎没有肤色时（落在头发/躯干上）改用头部 ROI 候选，并留下证据。

    这是 4K 非等比拉伸的实测形态：YuNet 框内肤色 0.16、肤色启发式 0.25，都
    跌破了 ``FACE_SKIN_MIN_COVERAGE``；换成头部 ROI 候选后脸高占角色比例从
    0.31 回到 0.13，颈/腿的尺寸随之恢复正常。
    """
    from core.segment_engine import face_detect
    from core.segment_engine import self_split as ss

    hair_box = face_detect.FaceAnchors(          # 落在头发表面，框内基本没肤色
        box=(40, 20, 120, 59), right_eye=(60.0, 35.0), left_eye=(100.0, 35.0),
        nose=(80.0, 45.0), right_mouth=(72.0, 52.0), left_mouth=(88.0, 52.0),
        source="test",
    )
    monkeypatch.setattr(ss, "_detect_anchors_scaled", lambda *a, **k: hair_box)
    _, report = ss.SelfSplitSegmenter().segment_detailed(_character())

    assert report["face_source"] == "head_band", report["anchors"]
    note = report["anchors"]
    assert note["chosen"] == "head_band"
    assert note["detected_skin_coverage"] < ss.FACE_SKIN_MIN_COVERAGE, note
    assert note["band_skin_coverage"] >= ss.FACE_SKIN_MIN_COVERAGE, note
    # 换框后脸仍然落在角色的脸部色块（肤色块 x 40..119、y 60..99）上
    x0, y0, x1, y1 = report["face_box"]
    assert 40 <= x0 and x1 <= 119, report["face_box"]
    assert 55 <= y0 and y1 <= 105, report["face_box"]
    assert report["geometry"]["degraded"] is False, report["geometry"]


def test_trusted_face_box_is_left_untouched(monkeypatch):
    """框内肤色足够时不许替换检测结果（避免把健康的 YuNet 框换成兜底框）。"""
    from core.segment_engine import face_detect
    from core.segment_engine import self_split as ss

    good = face_detect.FaceAnchors(
        box=(45, 62, 115, 98), right_eye=(65.0, 75.0), left_eye=(95.0, 75.0),
        nose=(80.0, 85.0), right_mouth=(72.0, 93.0), left_mouth=(88.0, 93.0),
        source="test",
    )
    monkeypatch.setattr(ss, "_detect_anchors_scaled", lambda *a, **k: good)
    _, report = ss.SelfSplitSegmenter().segment_detailed(_character())

    assert report["face_source"] == "test"
    assert report["face_box"] == [45, 62, 115, 98]
    assert report["anchors"]["chosen"] == "test"


# ------------------------------------------------------------------ 眉毛真值


def _synthetic_face(bangs: bool, cover_brows: bool = False):
    """合成一张透明背景的脸：眼白/瞳孔/眉毛/嘴的真值掩码全部已知。

    为什么不用 isnet 掩码当真值：demo 立绘上 isnet 的"眉"只有 36px、落在两眉
    之间的中央发丝上（人的眉毛在两侧），拿它衡量眉毛提取只会奖励错误答案。
    合成图里眉毛是真的细横线，precision / recall / 质心误差才有意义。
    """
    w, h = 240, 320
    arr = np.zeros((h, w, 4), np.uint8)                 # 透明背景（立绘输出常态）
    arr[40:280, 60:180] = (248, 214, 194, 255)          # 脸
    truth = {
        "eyes_left": np.zeros((h, w), bool),
        "eyes_right": np.zeros((h, w), bool),
        "eyebrows": np.zeros((h, w), bool),
        "mouth": np.zeros((h, w), bool),
    }
    for x0 in (78, 128):                                # 眼白 + 瞳孔
        arr[120:140, x0:x0 + 34] = (250, 250, 250, 255)
        arr[122:138, x0 + 10:x0 + 24] = (40, 45, 70, 255)
    truth["eyes_left"][118:142, 76:114] = True
    truth["eyes_right"][118:142, 126:164] = True
    for x0 in (80, 130):                                # 眉毛：细横线，发色系
        arr[104:107, x0:x0 + 30] = (64, 74, 104, 255)
        truth["eyebrows"][103:108, x0 - 1:x0 + 31] = True
    arr[186:189, 108:132] = (168, 104, 104, 255)        # 嘴
    truth["mouth"][185:190, 107:133] = True
    if bangs or cover_brows:
        arr[40:100, 56:184] = (78, 90, 120, 255)        # 刘海压在额头上
    if cover_brows:
        arr[100:118, 56:184] = (78, 90, 120, 255)       # 刘海继续压到眉毛上
        truth["eyebrows"][...] = False                  # 眉毛已完全被遮住
    return Image.fromarray(arr, "RGBA"), truth


def _brow_scores(mask, truth):
    if mask is None or not mask.any():
        return 0, 0.0, None
    inter = int((mask & truth).sum())
    ys, xs = np.nonzero(mask)
    ys2, xs2 = np.nonzero(truth)
    err = float(np.hypot(xs.mean() - xs2.mean(), ys.mean() - ys2.mean()))
    return int(mask.sum()), inter / max(1, int(mask.sum())), err


def test_eyebrows_match_truth_mask_without_bangs():
    """无刘海：眉毛要贴着真值，不能把眼白/皮肤当成眉毛。"""
    image, truth = _synthetic_face(bangs=False)
    parts = SelfSplitSegmenter().segment(image)

    assert "eyebrows" in parts, sorted(parts)
    px, precision, err = _brow_scores(parts["eyebrows"], truth["eyebrows"])
    assert px <= int(truth["eyebrows"].sum() * 1.2), px
    assert precision >= 0.9, (px, precision)
    assert err is not None and err <= 1.5, err
    # 眉毛不能与眼睛重叠（导出层会重复叠色）
    assert not (parts["eyebrows"] & (parts["eyes_left"] | parts["eyes_right"])).any()


def test_eyebrows_are_rejected_when_bangs_cover_them():
    """刘海盖到眉毛上时宁可不输出眉毛层，也不把发丝碎片当眉毛导出。"""
    image, truth = _synthetic_face(bangs=False, cover_brows=True)
    parts = SelfSplitSegmenter().segment(image)

    assert truth["eyebrows"].sum() == 0
    assert "eyebrows" not in parts, int(parts["eyebrows"].sum())
    # 眼睛仍要正常切出来（说明拒绝的是眉毛，不是整张脸的补切）
    assert {"eyes_left", "eyes_right"} <= set(parts)


def test_eyebrows_survive_bangs_above_them():
    """刘海在眉毛上方（眉毛仍可见）：要切出眉毛，且不能把刘海算进眉毛。"""
    image, truth = _synthetic_face(bangs=True)
    parts = SelfSplitSegmenter().segment(image)

    assert "eyebrows" in parts, sorted(parts)
    px, precision, err = _brow_scores(parts["eyebrows"], truth["eyebrows"])
    assert precision >= 0.5, (px, precision)
    assert err is not None and err <= 3.0, err
    assert px < int(truth["eyebrows"].sum() * 2), px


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


def test_face_layer_fills_carved_feature_holes(tmp_path):
    """脸层不许有洞：五官被从 face 掩码里扣掉后，合成器要补回来。

    不补的话，播放器里关掉眼睛层会直接透出背景（实测自生成素材：眼睛区域
    face alpha 只有 0.28、眼∩脸 = 0px）。文档里"脸层 alpha 不挖洞"的约定
    必须由合成器兑现。
    """
    from core.segment_engine.composer import LayerComposer

    image = _character()
    face = np.zeros((240, 160), dtype=bool)
    face[60:100, 40:120] = True
    eyes = np.zeros((240, 160), dtype=bool)
    eyes[70:80, 60:80] = True
    masks = {"face": face & ~eyes, "eyes_left": eyes}
    LayerComposer().compose(masks, image, str(tmp_path))

    alpha = np.array(Image.open(tmp_path / "face.png").convert("RGBA"))[:, :, 3]
    assert alpha[70:80, 60:80].min() == 255, "脸层在眼睛位置仍有洞"
    assert alpha[60:100, 40:120].mean() > 0.99


def _geometry_for(width: int = 160, height: int = 240):
    """构造 ``_Geometry``：脸框 (40,54)-(120,104)，前景 y 20~233。"""
    from core.segment_engine import self_split as ss

    fg = np.zeros((height, width), dtype=bool)
    fg[20:234, 40:120] = True
    anchors = ss.face_detect.estimate_anchors_from_box((40, 54, 120, 104))
    return ss, ss._Geometry(anchors, fg), fg


def test_slim_skin_block_is_arms_not_hands():
    """细长肤色块是手臂，紧凑小块才是手。

    判据原来只看"面积小 + 偏离中线"，于是一条 38×80 的上臂（3040px）只要小于
    角色高度平方的 1% 就被判成手——实测自生成素材：整条手臂被并进 hands，
    ``arms`` 层只剩 725px，绑定后手臂根本驱不动。
    """
    ss, geo, fg = _geometry_for()
    slim = ss._Comp(label=1, area=36 * 12, bbox=(130, 120, 141, 155),
                    mean_rgb=np.array([240.0, 200.0, 170.0]))
    ss._assign_part(slim, geo, fg)
    assert slim.part == "arms", (slim.part, slim.reason)

    compact = ss._Comp(label=2, area=18 * 18, bbox=(130, 135, 147, 152),
                       mean_rgb=np.array([240.0, 200.0, 170.0]))
    ss._assign_part(compact, geo, fg)
    assert compact.part == "hands", (compact.part, compact.reason)


def test_colored_mouth_in_mouth_band_is_mouth():
    """彩色的嘴（非墨线）也要判成 mouth；但只放宽到"暖色小块"，别吃下巴阴影。"""
    ss, geo, fg = _geometry_for()
    warm = ss._Comp(label=3, area=12 * 6, bbox=(70, 88, 81, 93),
                    mean_rgb=np.array([168.0, 84.0, 88.0]))
    ss._assign_part(warm, geo, fg)
    assert warm.part == "mouth", (warm.part, warm.reason)

    grey = ss._Comp(label=4, area=12 * 6, bbox=(70, 88, 81, 93),
                    mean_rgb=np.array([150.0, 150.0, 150.0]))
    ss._assign_part(grey, geo, fg)
    assert grey.part != "mouth", (grey.part, grey.reason)
