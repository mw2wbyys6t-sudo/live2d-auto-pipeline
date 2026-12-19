"""遮挡补全内容证据回归：方法先验与内容评分分开，且清单可回读。"""

import numpy as np
from PIL import Image

from core.segment_engine.amodal import AmodalCompleter
from core.segment_engine.composer import LayerComposer
from core.segment_engine.layer_manifest import build_manifest


def _occluded_input():
    h = w = 120
    rgb = np.zeros((h, w, 3), dtype=np.uint8)
    rgb[...] = (200, 120, 60)
    vis = np.ones((h, w), dtype=bool)
    vis[45:75, 45:75] = False
    occ = np.zeros((h, w), dtype=bool)
    occ[45:75, 45:75] = True
    image = np.dstack([rgb, np.full((h, w), 255, dtype=np.uint8)])
    return Image.fromarray(image, "RGBA"), vis, occ


def test_completion_records_content_evidence():
    image, vis, occ = _occluded_input()
    completer = AmodalCompleter(device="cpu")
    completed = completer.complete(image, vis, occ)

    evidence = completer.last_evidence
    assert evidence is not None
    assert evidence["hole_pixels"] == occ.sum()
    assert evidence["method"] == completer.last_method
    assert 0.0 <= evidence["content_score"] <= 1.0
    # 平涂色块上的补画应该和四周一致，内容评分不能低。
    assert evidence["content_score"] >= 0.8, evidence

    out = np.array(completed)
    assert np.array_equal(out[vis][:, :3], np.array(image)[vis][:, :3])
    assert (out[occ][:, 3] == 255).all()


def test_out_of_palette_fill_scores_low():
    """补进来的颜色明显超出可见区调色板时，内容评分必须掉下去。"""
    h = w = 60
    rgb = np.zeros((h, w, 3), dtype=np.uint8)
    rgb[...] = (200, 40, 40)
    vis = np.ones((h, w), dtype=bool)
    occ = np.zeros((h, w), dtype=bool)
    vis[20:40, 20:40] = False
    occ[20:40, 20:40] = True
    rgb[occ] = (20, 40, 220)  # 整块换成可见区没有的蓝色

    evidence = AmodalCompleter.content_evidence(rgb, vis, occ)
    assert evidence["palette_score"] < 0.5
    assert evidence["boundary_score"] < 0.5
    assert evidence["content_score"] < 0.5


def test_no_occlusion_has_no_content_score():
    image, vis, _occ = _occluded_input()
    completer = AmodalCompleter(device="cpu")
    completer.complete(image, vis, np.zeros_like(vis))
    assert completer.last_method == "none"
    assert completer.last_evidence["content_score"] is None
    assert completer.last_evidence["hole_pixels"] == 0


def test_composer_records_content_score(tmp_path):
    """合成器必须把内容证据写到层条目上（方法先验保持原语义）。"""
    h = w = 120
    rgb = np.zeros((h, w, 3), dtype=np.uint8)
    rgb[...] = (200, 120, 60)
    arr = np.dstack([rgb, np.full((h, w), 255, dtype=np.uint8)])
    image = Image.fromarray(arr, "RGBA")

    hair = np.zeros((h, w), dtype=bool)
    hair[20:100, 20:100] = True
    face = np.zeros((h, w), dtype=bool)
    face[40:80, 40:80] = True

    composed = LayerComposer(device="cpu").compose(
        {"hair_back": hair, "face": face}, image, str(tmp_path))
    hair_info = composed["hair_back"]
    assert hair_info["completed"] is True
    assert hair_info["completion_method"]
    assert hair_info["completion_confidence"] is not None
    assert hair_info["completion_content_score"] is not None
    assert hair_info["completion_hole_pixels"] > 0


def test_manifest_exposes_content_score_and_low_warning(tmp_path):
    from PIL import Image as PILImage

    path = tmp_path / "hair_back.png"
    pixels = np.zeros((64, 64, 4), dtype=np.uint8)
    pixels[16:48, 16:48] = 255
    PILImage.fromarray(pixels).save(path)
    layers = [dict(
        name="hair_back", path=str(path), provenance="amodal_completion",
        confidence=0.9, pixel_count=1024, completed=True, status="completed",
        completed_pixels=64, completion_method="telea",
        completion_confidence=0.6, completion_content_score=0.2,
        completion_boundary_score=0.1, completion_hole_pixels=64,
    )]
    manifest = build_manifest(layers, "semantic", (64, 64))
    entry = manifest.to_dict()["layers"][0]
    assert entry["completion_content_score"] == 0.2
    assert entry["completion_hole_pixels"] == 64
    assert any("内容评分偏低" in w for w in manifest.warnings)


def _content_score_cases():
    """四种补画 archetype + 已知真值：完美、Telea、未补、随机噪声。"""
    from core.segment_engine import amodal as amodal_module

    h = w = 120
    gt = np.zeros((h, w, 3), dtype=np.uint8)
    gt[...] = (210, 130, 90)
    gt[:, w // 2:] = (40, 70, 160)          # 洞两侧本来是两种颜色
    occ = np.zeros((h, w), dtype=bool)
    occ[45:75, 45:75] = True
    vis = ~occ
    occluder = gt.copy()
    occluder[occ] = (20, 40, 220)           # 前排层颜色，没补画就会留在洞里
    telea = occluder.copy()
    if amodal_module.HAS_CV2:
        import cv2
        sub = telea[37:83, 37:83]
        telea[37:83, 37:83] = AmodalCompleter()._inpaint_cv2(
            sub, occ[37:83, 37:83].astype(np.uint8) * 255)
    rng = np.random.default_rng(4)
    noise = occluder.copy()
    noise[occ] = rng.integers(0, 256, size=(int(occ.sum()), 3), dtype=np.uint8)
    return {"perfect": gt, "telea": telea, "no_fill": occluder, "noise": noise}, vis, occ


def _textured_input():
    """可见区有纹理、洞被抹成纯平色：局部连续但语义错误（去掉纹理）。"""
    h = w = 120
    rng = np.random.default_rng(11)
    base = np.array([210, 130, 90], dtype=np.int16)
    rgb = np.clip(base + rng.integers(-18, 19, size=(h, w, 3)), 0, 255).astype(np.uint8)
    vis = np.ones((h, w), dtype=bool)
    occ = np.zeros((h, w), dtype=bool)
    vis[45:75, 45:75] = False
    occ[45:75, 45:75] = True
    rgb[occ] = base.astype(np.uint8)  # 平板填充：颜色对，纹理没了
    return rgb, vis, occ


def test_flattened_fill_is_flagged_even_when_color_matches():
    """最近邻/扩散把纹理区抹平时，边界与调色板都对，但纹理保持分会揭穿它。"""
    rgb, vis, occ = _textured_input()
    evidence = AmodalCompleter.content_evidence(rgb, vis, occ)

    assert evidence["palette_score"] > 0.9, evidence
    assert evidence["texture_score"] < 0.5, evidence
    assert "texture_flattened" in evidence["semantic_flags"], evidence


def test_extrapolated_fill_is_flagged_when_hole_surrounded_by_other_layer():
    """洞的四周不是本层像素：补画是在别的部件颜色上外推，标记为语义风险。"""
    h = w = 120
    rgb = np.full((h, w, 3), (40, 40, 40), dtype=np.uint8)
    vis = np.zeros((h, w), dtype=bool)
    vis[0:8, :] = True              # 本层只在顶部一条可见
    occ = np.zeros((h, w), dtype=bool)
    occ[50:70, 50:70] = True
    rgb[occ] = (40, 40, 40)         # 与可见区同色：边界/调色板都不会扣分

    evidence = AmodalCompleter.content_evidence(rgb, vis, occ)
    assert evidence["support_score"] is not None
    assert evidence["support_score"] < 0.5, evidence
    assert "extrapolated_support" in evidence["semantic_flags"], evidence
    # 这正是旧指标的盲区：局部指标都给高分，只有语义标记能拦住它。
    assert evidence["boundary_score"] is None or evidence["boundary_score"] > 0.5


def _linework_input(flat_fill: bool):
    """洞外是线稿/文字级高频细节，洞内补画是否保留细节。

    ``flat_fill=True`` 模拟"平滑补画"：洞内抹成可见区均值，低频统计（调色板、
    边界、支撑）全都正常，只有高频细节没了——这正是梯度维度要抓的漏检。
    """
    h = w = 120
    rgb = np.full((h, w, 3), (30, 30, 40), dtype=np.uint8)
    rgb[::6] = (235, 235, 240)          # 横向描线，间隔 6px
    vis = np.ones((h, w), dtype=bool)
    occ = np.zeros((h, w), dtype=bool)
    vis[45:75, 45:75] = False
    occ[45:75, 45:75] = True
    if flat_fill:
        rgb = rgb.copy()
        rgb[occ] = rgb[vis].mean(axis=0).astype(np.uint8)
    return rgb, vis, occ


def test_detail_flattened_fill_is_flagged_by_gradient_axis():
    """线稿环境里被抹平的补画：细节保留度低，且总分被它封顶。"""
    truth, vis, occ = _linework_input(flat_fill=False)
    flat, _, _ = _linework_input(flat_fill=True)

    good = AmodalCompleter.content_evidence(truth, vis, occ)
    bad = AmodalCompleter.content_evidence(flat, vis, occ)

    assert good["gradient_score"] >= 0.8, good
    assert bad["gradient_score"] < 0.3, bad
    # 细节保留是必要条件：总分不得超过它（加权平均会把 0.06 的细节分投成 0.78）。
    assert bad["content_score"] <= bad["gradient_score"] + 1e-6, bad
    assert "detail_flattened" in bad["semantic_flags"], bad
    # 原始量可回读，便于审计为什么掉分。
    assert bad["detail_hf_ring"] > bad["detail_hf_fill"], bad
    assert bad["shadow_trend_ring"] is not None


def test_gradient_axis_stays_neutral_on_flat_regions():
    """平涂区域没有细节要求，梯度维度不能因此误伤可用补画。"""
    _, vis, occ = _linework_input(flat_fill=True)
    flat_rgb = np.full((120, 120, 3), (200, 120, 60), dtype=np.uint8)
    evidence = AmodalCompleter.content_evidence(flat_rgb, vis, occ)

    assert evidence["gradient_score"] == 1.0, evidence
    assert evidence["content_score"] >= 0.8, evidence
    assert "detail_flattened" not in evidence["semantic_flags"], evidence


def test_content_score_threshold_is_calibrated():
    """评分阈值必须把"没补/乱补"判低分，同时放过真值补画。

    标定数据见 ``CONTENT_SCORE_WARN_THRESHOLD`` 与
    ``tools/calibrate_content_score.py`` 的可复现协议：未补/噪声全部拦下，
    真值补画只在强边界处偶有误报。
    """
    from core.segment_engine.layer_manifest import CONTENT_SCORE_WARN_THRESHOLD

    cases, vis, occ = _content_score_cases()
    scores = {name: AmodalCompleter.content_evidence(rgb, vis, occ)["content_score"]
              for name, rgb in cases.items()}

    assert scores["perfect"] >= 0.8, scores
    assert scores["no_fill"] < CONTENT_SCORE_WARN_THRESHOLD, scores
    assert scores["noise"] < CONTENT_SCORE_WARN_THRESHOLD, scores
    assert scores["telea"] >= CONTENT_SCORE_WARN_THRESHOLD, scores


