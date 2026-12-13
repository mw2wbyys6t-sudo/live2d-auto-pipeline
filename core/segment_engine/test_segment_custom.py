"""_segment_custom 契约回归：过滤未知部件后为空必须显式报错。

用 monkeypatch 替掉清单解析与推理入口，合成输入，不加载任何模型权重。
"""

import numpy as np
import pytest

from core.custom_model import runner
from core.segment_engine.sam2_gd import ModelUnavailable
from core.segment_engine.semantic import SemanticSegmenter


class _FakeManifest:
    name = "fake-custom"


def _patched_segmenter(monkeypatch, masks):
    segmenter = SemanticSegmenter(model_type="custom:fake")
    monkeypatch.setattr(segmenter, "_resolve_custom_manifest",
                        lambda: _FakeManifest())
    monkeypatch.setattr(runner, "run", lambda manifest, image: dict(masks))
    return segmenter


def _mask():
    mask = np.zeros((8, 8), dtype=bool)
    mask[2:5, 2:5] = True
    return mask


def test_custom_all_unknown_parts_raises(monkeypatch):
    """过滤后为空不得静默返回 {}，否则 workflow 会降级 K-means。"""
    segmenter = _patched_segmenter(
        monkeypatch, {"helmet": _mask(), "cape": _mask()})
    with pytest.raises(ModelUnavailable, match="未包含任何已登记部件"):
        segmenter._segment_custom(None)


def test_custom_mixed_parts_keeps_known_only(monkeypatch):
    """已知+未知混合：丢弃未知、保留已知，正常返回不报错。"""
    segmenter = _patched_segmenter(
        monkeypatch, {"face": _mask(), "helmet": _mask()})
    masks = segmenter._segment_custom(None)
    assert set(masks) == {"face"}
    assert masks["face"].dtype == bool
    assert masks["face"].sum() == 9
    assert segmenter._last_was_fallback is False


def _geometry_manifest(tmp_path, *, duplicate=False):
    from PIL import Image
    from core.segment_engine.layer_manifest import REQUIRED_FOR_RIG, build_manifest

    layers = []
    for i, slot in enumerate(REQUIRED_FOR_RIG):
        name = slot.replace(":", "_")
        mask = np.zeros((160, 160, 4), dtype=np.uint8)
        x, y = (i % 4) * 35, (i // 4) * 35
        mask[y:y + 20, x:x + 20] = 255
        if duplicate and name in {"hand_L", "hand_R"}:
            mask[:] = 0
            mask[100:120, 100:120] = 255
        path = tmp_path / f"{name}.png"
        Image.fromarray(mask).save(path)
        layers.append(dict(name=name, path=str(path), provenance="model",
                           confidence=0.9, pixel_count=400))
    return build_manifest(layers, "semantic", (160, 160))


def test_geometry_blocks_quality_without_changing_rig(tmp_path):
    manifest = _geometry_manifest(tmp_path, duplicate=True)
    assert manifest.rig_ready
    assert not manifest.quality_ready
    report = manifest.to_dict()["geometry_quality"]
    assert report["version"] == "1.0"
    assert report["status"] == "failed"
    assert report["checks"]["duplicate_layers"]["reasons"]


def test_geometry_clean_real_pngs_pass(tmp_path):
    manifest = _geometry_manifest(tmp_path)
    assert manifest.rig_ready
    assert manifest.quality_ready
    assert manifest.to_dict()["geometry_quality"]["status"] == "passed"


def test_geometry_missing_pixels_is_unknown():
    from core.segment_engine.layer_manifest import REQUIRED_FOR_RIG, build_manifest

    layers = [dict(name=slot.replace(":", "_"), provenance="model", confidence=.9)
              for slot in REQUIRED_FOR_RIG]
    manifest = build_manifest(layers, "semantic", (160, 160))
    assert manifest.rig_ready
    assert not manifest.quality_ready
    assert manifest.to_dict()["geometry_quality"]["status"] == "unknown"


def test_geometry_legal_overlays_and_amodal_are_not_duplicates(tmp_path):
    from PIL import Image
    from core.segment_engine.layer_quality import assess_geometry

    layers = []
    for name in ("face_base", "eye_white_L", "eye_iris_L", "eyelid_L",
                 "cheek", "hair_back", "clothes_top", "collar"):
        path = tmp_path / f"{name}.png"
        pixels = np.zeros((64, 32, 4), dtype=np.uint8)
        y = 32 if name in {"clothes_top", "collar"} else 0
        pixels[y:y + 32] = 255
        Image.fromarray(pixels).save(path)
        layers.append(dict(name=name, path=str(path)))
    report = assess_geometry(layers, (32, 64))
    assert report["status"] == "passed"
    assert report["checks"]["silhouette"]["status"] == "unknown"


def test_geometry_source_silhouette_blocks_unexplained_area(tmp_path):
    from core.segment_engine.layer_quality import assess_geometry

    _geometry_manifest(tmp_path)
    layers = [dict(name=p.stem, path=str(p)) for p in tmp_path.glob("*.png")]
    report = assess_geometry(layers, (160, 160),
                             foreground=np.ones((160, 160), dtype=bool))
    assert report["status"] == "failed"
    assert report["checks"]["silhouette"]["status"] == "failed"


def test_geometry_passed_joint_checks_actual_rgba(tmp_path):
    from PIL import Image
    from core.segment_engine.layer_quality import assess_geometry

    layers = []
    for name in ("arm_upper_L", "arm_lower_L"):
        pixels = np.zeros((32, 32, 4), dtype=np.uint8)
        pixels[8:24, 8:24] = 255
        path = tmp_path / f"{name}.png"
        Image.fromarray(pixels).save(path)
        layers.append(dict(name=name, path=str(path)))
    joints = {"arm_L": dict(joint_id="arm_L", status="passed",
                            upper_layer="arm_upper_L", lower_layer="arm_lower_L",
                            overlap_bbox=[8, 8, 23, 23])}
    assert assess_geometry(layers, (32, 32), joints)["status"] == "passed"
    pixels[10, 10, 0] = 0
    Image.fromarray(pixels).save(path)
    report = assess_geometry(layers, (32, 32), joints)
    assert report["status"] == "failed"
    assert "RGBA" in report["checks"]["joint_overlap_evidence"]["reasons"][0]


def test_custom_all_known_parts_regression(monkeypatch):
    segmenter = _patched_segmenter(
        monkeypatch, {"face": _mask(), "hair_back": _mask()})
    masks = segmenter._segment_custom(None)
    assert set(masks) == {"face", "hair_back"}


def test_custom_empty_output_still_raises(monkeypatch):
    """推理本身零产出（过滤前为空）的既有报错保持不变。"""
    segmenter = _patched_segmenter(monkeypatch, {})
    with pytest.raises(ModelUnavailable, match="没有产出任何部件掩码"):
        segmenter._segment_custom(None)
