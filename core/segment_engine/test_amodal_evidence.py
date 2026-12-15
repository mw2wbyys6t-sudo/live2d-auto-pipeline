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


def test_injected_learned_adapter_is_used():
    image, vis, occ = _occluded_input()

    def adapter(rgb, mask):
        out = rgb.copy()
        out.paste((30, 200, 90), mask=mask)
        return out

    completer = AmodalCompleter(device="cpu")
    completer.set_learned_backend(adapter)
    completed = completer.complete(image, vis, occ)

    assert completer.last_method == "pix2gestalt"
    pixel = np.array(completed)[occ][0]
    assert tuple(int(v) for v in pixel[:3]) == (30, 200, 90)
    backend = completer.last_evidence["learned_backend"]
    assert backend["used"] is True and backend["reason"] is None


def test_learned_adapter_failure_degrades_with_reason():
    image, vis, occ = _occluded_input()

    def boom(rgb, mask):
        raise RuntimeError("cuda out of memory")

    completer = AmodalCompleter(device="cpu")
    completer.set_learned_backend(boom)
    completed = completer.complete(image, vis, occ)

    assert completer.last_method in {"diffusion", "telea"}
    assert np.array(completed)[occ][:, 3].min() == 255
    backend = completer.last_evidence["learned_backend"]
    assert backend["used"] is False
    assert "cuda out of memory" in backend["reason"]


def test_learned_backend_switch_off(monkeypatch):
    image, vis, occ = _occluded_input()
    monkeypatch.setenv(AmodalCompleter.LEARNED_ADAPTER_ENV, "nowhere.module:factory")

    completer = AmodalCompleter(device="cpu", learned_backend="off")
    completer.complete(image, vis, occ)
    assert completer.last_method in {"diffusion", "telea"}
    assert completer.last_evidence["learned_backend"]["configured"] is False
    assert completer.last_evidence["learned_backend"]["reason"] == "disabled_by_config"


def test_learned_backend_reports_missing_checkpoint(monkeypatch, tmp_path):
    image, vis, occ = _occluded_input()
    monkeypatch.setenv(AmodalCompleter.LEARNED_ADAPTER_ENV, "nowhere.module:factory")
    missing = tmp_path / "pix2gestalt.ckpt"
    monkeypatch.setenv(AmodalCompleter.LEARNED_CKPT_ENV, str(missing))

    completer = AmodalCompleter(device="cpu")
    completer.complete(image, vis, occ)
    reason = completer.last_evidence["learned_backend"]["reason"]
    assert reason.startswith("checkpoint_missing:"), reason
    assert completer.last_method in {"diffusion", "telea"}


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


def test_content_score_threshold_is_calibrated():
    """评分阈值必须把"没补/乱补"判低分，同时放过真值补画。

    标定数据见 ``CONTENT_SCORE_WARN_THRESHOLD``：0.45 时未补与噪声 110/110
    全部拦下，真值补画只在强边界处偶有误报。
    """
    from core.segment_engine.layer_manifest import CONTENT_SCORE_WARN_THRESHOLD

    cases, vis, occ = _content_score_cases()
    scores = {name: AmodalCompleter.content_evidence(rgb, vis, occ)["content_score"]
              for name, rgb in cases.items()}

    assert scores["perfect"] >= 0.8, scores
    assert scores["no_fill"] < CONTENT_SCORE_WARN_THRESHOLD, scores
    assert scores["noise"] < CONTENT_SCORE_WARN_THRESHOLD, scores
    assert scores["telea"] >= CONTENT_SCORE_WARN_THRESHOLD, scores


