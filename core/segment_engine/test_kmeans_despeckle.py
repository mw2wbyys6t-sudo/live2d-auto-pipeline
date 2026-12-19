"""K-means 碎点归还回归：只改图层归属，合成图逐位不变。

K-means 是逐像素颜色聚类，抗锯齿/描线边缘会切出大量 1~3px 的孤立同色块。
这些碎点各自成层时是 Live2D 里的游离小点，网格阶段还要给每个像素补一个
三顶点微片。``_reassign_specks`` 把碎点归还给最近的其它簇像素——
像素颜色随像素走，所以合成结果不变，只是换了图层归属。
"""

import numpy as np
from PIL import Image

from core.segment_engine.kmeans import KMeansLayerer


def _component_areas(label_map: np.ndarray, label: int) -> list:
    import cv2

    member = (label_map == label).astype(np.uint8)
    count, _, stats, _ = cv2.connectedComponentsWithStats(member, 8)
    return [int(area) for area in stats[1:count, cv2.CC_STAT_AREA]]


def test_reassign_specks_only_moves_ownership():
    h, w = 240, 240
    label_map = np.full((h, w), -1, dtype=np.int32)
    label_map[20:220, 20:120] = 0
    label_map[20:220, 120:220] = 1
    rng = np.random.default_rng(3)
    ys = rng.integers(30, 200, 30)
    xs = rng.integers(30, 110, 30)
    label_map[ys, xs] = 2                        # 30 个孤立单像素
    label_map[60:62, 60:62] = 2                  # 一个 4px 的碎块

    layerer = KMeansLayerer(k_clusters=3)
    out, report = layerer._reassign_specks(label_map)

    assert report["status"] == "applied"
    assert report["speck_pixels"] > 0
    # 归属不丢：原来有层的像素现在仍然有层，没有层的像素不会被凭空塞层。
    assert np.array_equal(out >= 0, label_map >= 0)
    assert set(np.unique(out[out >= 0])) <= {0, 1}
    # 阈值以下不再有连通块残留在碎点标签里。
    threshold = report["threshold"]
    for label in np.unique(out[out >= 0]):
        areas = _component_areas(out, int(label))
        assert min(areas) >= threshold, (label, sorted(areas)[:5])


def test_layer_composite_is_bit_identical(tmp_path):
    """碎点归还后，按图层叠回来的图必须与源图逐位一致。"""
    h, w = 200, 200
    arr = np.zeros((h, w, 4), dtype=np.uint8)
    arr[..., 3] = 255
    arr[:100, :, :3] = (200, 40, 40)      # 左半红
    arr[100:, :, :3] = (40, 60, 200)      # 右半蓝
    rng = np.random.default_rng(11)
    ys = rng.integers(0, h, 120)
    xs = rng.integers(0, w, 120)
    arr[ys, xs, :3] = (250, 240, 60)      # 120 个黄色噪点
    image = Image.fromarray(arr, "RGBA")

    result = KMeansLayerer(k_clusters=4).layer(image, output_dir=str(tmp_path))
    composite = np.zeros((h, w, 4), dtype=np.uint8)
    for layer in result["layers"]:
        pixels = np.asarray(Image.open(layer["path"]).convert("RGBA"))
        owned = pixels[..., 3] > 0
        composite[owned] = pixels[owned]
    assert np.array_equal(composite, arr)
    assert result["speck_reassign"]["status"] in {"applied", "no_specks"}
