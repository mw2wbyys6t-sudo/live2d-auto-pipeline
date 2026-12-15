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
