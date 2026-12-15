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
