"""契约回归测试：custom_model 单通道预处理与 masks 通道索引校验。

全部用合成数组/PIL 图，不加载任何 ONNX 权重。
覆盖三处修复中的 1、2（第 3 处见
``core/segment_engine/test_segment_custom.py``）。
"""

import numpy as np
import pytest
from PIL import Image

from core.custom_model.manifest import (InputSpec, OutputSpec, make_manifest_dict,
                                        parse_manifest, validate_manifest)
from core.custom_model.runner import (postprocess_segmentation, preprocess)


# ------------------------------------------------------------------ 缺陷 1


def test_preprocess_single_channel_keeps_channel_contract():
    """C=1 清单的张量必须是 [1,1,H,W]，且用第一组 mean/std 归一化。"""
    spec = InputSpec(
        name="image",
        shape=(1, 1, 8, 6),
        scale=1.0 / 255.0,
        mean=(0.2, 0.6, 0.9),
        std=(0.4, 1.0, 2.0),
    )
    image = Image.new("RGB", (6, 8), (128, 128, 128))
    tensor = preprocess(image, spec)
    assert tensor.shape == (1, 1, 8, 6)
    expected = (128.0 / 255.0 - 0.2) / 0.4
    assert np.allclose(tensor, expected)


def test_preprocess_three_channel_regression():
    """正常 C=3 路径的广播行为不受修复影响。"""
    spec = InputSpec(name="image", shape=(1, 3, 8, 6), scale=1.0 / 255.0,
                     mean=(0.1, 0.2, 0.3), std=(0.4, 0.5, 0.6))
    image = Image.new("RGB", (6, 8), (255, 128, 0))
    tensor = preprocess(image, spec)
    assert tensor.shape == (1, 3, 8, 6)
    assert np.isclose(tensor[0, 0].mean(), (1.0 - 0.1) / 0.4)
    assert np.isclose(tensor[0, 1].mean(), (128.0 / 255.0 - 0.2) / 0.5)
    assert np.isclose(tensor[0, 2].mean(), (0.0 - 0.3) / 0.6)


def test_preprocess_bgr_order_regression():
    spec = InputSpec(name="image", shape=(1, 3, 4, 4), color_order="BGR",
                     scale=1.0, mean=(0.0, 0.0, 0.0), std=(1.0, 1.0, 1.0))
    image = Image.new("RGB", (4, 4), (255, 0, 0))
    tensor = preprocess(image, spec)
    assert tensor.shape == (1, 3, 4, 4)
    assert np.allclose(tensor[0, 0], 0.0)   # B 通道
    assert np.allclose(tensor[0, 2], 255.0)  # R 通道


# ------------------------------------------------------------------ 缺陷 2


def _manifest_dict(**output_overrides):
    output = {
        "schema_version": "1.0",
        "name": "m",
        "task": "segmentation",
        "format": "onnx",
        "file": "model.onnx",
        "input": {"shape": [1, 3, 512, 512]},
        "output": {"kind": "masks", "labels": {"0": "face", "1": "hair_back"}},
    }
    output["output"].update(output_overrides)
    return output


def test_validate_manifest_masks_rejects_bad_channel_keys():
    for bad, reason in [
        ({"abc": "face"}, "非数字键"),
        ({"-1": "face"}, "负数键"),
        ({}, "空 labels"),
        ({"0": "  "}, "空部件名"),
    ]:
        errors = validate_manifest(_manifest_dict(labels=bad))
        assert errors, f"非法 masks labels {bad!r}（{reason}）应当报错"
    with pytest.raises(ValueError):
        make_manifest_dict("m", "segmentation", output_kind="masks",
                           labels={"abc": "face"})


def test_validate_manifest_masks_accepts_valid_labels():
    assert validate_manifest(_manifest_dict()) == []


def test_validate_manifest_label_map_regression():
    """label_map 的既有校验不受 masks 新增校验影响。"""
    good = _manifest_dict()
    good["output"]["kind"] = "label_map"
    good["output"]["labels"] = {"0": "face", "1": "hair_back"}
    assert validate_manifest(good) == []
    bad = _manifest_dict()
    bad["output"]["kind"] = "label_map"
    bad["output"]["labels"] = {"x": "face"}
    assert validate_manifest(bad)


def test_postprocess_masks_out_of_range_raises():
    spec = OutputSpec(name="output", kind="masks",
                      labels={"0": "face", "5": "ghost"})
    array = np.zeros((1, 2, 8, 8), dtype=np.float32)
    array[0, 0, 2:4, 2:4] = 1.0
    with pytest.raises(ValueError, match="超出模型输出"):
        postprocess_segmentation(array, spec, (8, 8))


def test_postprocess_masks_negative_index_raises():
    spec = OutputSpec(name="output", kind="masks", labels={"-1": "face"})
    array = np.zeros((1, 2, 8, 8), dtype=np.float32)
    with pytest.raises(ValueError, match="超出模型输出"):
        postprocess_segmentation(array, spec, (8, 8))


def test_postprocess_masks_valid_path_regression():
    """正常多通道 masks 路径（含 resize 回原尺寸）不受越界报错影响。"""
    spec = OutputSpec(name="output", kind="masks",
                      labels={"0": "face", "1": "hair_back"})
    array = np.zeros((1, 2, 4, 4), dtype=np.float32)
    array[0, 0, 0:2, 0:2] = 1.0
    array[0, 1, 3:4, 3:4] = 1.0
    masks = postprocess_segmentation(array, spec, (8, 8))
    assert set(masks) == {"face", "hair_back"}
    for mask in masks.values():
        assert mask.dtype == bool
        assert mask.shape == (8, 8)
    assert masks["face"][0:4, 0:4].all()
    assert not masks["face"][4:, 4:].any()


def test_postprocess_label_map_regression():
    spec = OutputSpec(name="output", kind="label_map",
                      labels={"1": "face", "2": "hair_back"})
    array = np.zeros((1, 1, 4, 4), dtype=np.int64)
    array[0, 0, 0:2, 0:2] = 1
    masks = postprocess_segmentation(array, spec, (4, 4))
    assert set(masks) == {"face"}
    assert masks["face"].dtype == bool
    assert masks["face"].sum() == 4


# ------------------------------------------- 缺陷 4：C=1 mean/std 静默回退
# 2026-12-13 用户定夺本轮一并修：清单写了 mean/std 就必须生效，写错报错。


def _norm_manifest(c, **input_overrides):
    data = {
        "schema_version": "1.0",
        "name": "m",
        "task": "segmentation",
        "format": "onnx",
        "file": "model.onnx",
        "input": {"shape": [1, c, 64, 64]},
        "output": {"kind": "label_map", "labels": {"1": "face"}},
    }
    data["input"].update(input_overrides)
    return data


def test_validate_manifest_rejects_mismatched_norm_lengths():
    cases = [
        (1, {"mean": [0.1, 0.2]}),           # C=1 只允许 1 或 3 个
        (1, {"mean": "x"}),                  # 非列表
        (1, {"std": [0.5, 0.5, 0.5, 0.5]}),  # 4 个
        (3, {"mean": [0.5]}),                # C=3 只允许 3 个
        (3, {"std": [1, 2]}),
        (3, {"mean": [1, 2, "a"]}),          # 非数值项
    ]
    for c, overrides in cases:
        errors = validate_manifest(_norm_manifest(c, **overrides))
        assert errors, f"C={c} {overrides} 应当报错而不是静默回退默认值"


def test_validate_manifest_accepts_valid_norm_vectors():
    assert validate_manifest(_norm_manifest(1, mean=[0.4], std=[0.2])) == []
    assert validate_manifest(
        _norm_manifest(1, mean=[0.1, 0.2, 0.3], std=[1, 1, 1])) == []
    assert validate_manifest(
        _norm_manifest(3, mean=[0.1, 0.2, 0.3], std=[4, 5, 6])) == []


def test_validate_manifest_rejects_zero_std():
    errors = validate_manifest(_norm_manifest(3, std=[1, 0, 1]))
    assert any("std" in e for e in errors)


def test_parse_manifest_expands_single_channel_norm():
    manifest = parse_manifest(_norm_manifest(1, mean=[0.4], std=[0.2]))
    assert manifest.input.mean == (0.4, 0.4, 0.4)
    assert manifest.input.std == (0.2, 0.2, 0.2)


def test_parse_manifest_keeps_three_channel_norm_for_c1():
    manifest = parse_manifest(
        _norm_manifest(1, mean=[0.1, 0.2, 0.3], std=[1, 2, 3]))
    assert manifest.input.mean == (0.1, 0.2, 0.3)
    assert manifest.input.std == (1.0, 2.0, 3.0)


def test_parse_manifest_norm_defaults_when_absent():
    """旧输入兼容：不写 mean/std 仍按 0/1 默认。"""
    manifest = parse_manifest(_norm_manifest(1))
    assert manifest.input.mean == (0.0, 0.0, 0.0)
    assert manifest.input.std == (1.0, 1.0, 1.0)


def test_parse_manifest_raises_instead_of_silently_falling_back():
    with pytest.raises(ValueError, match="input.mean"):
        parse_manifest(_norm_manifest(3, mean=[0.5]))
