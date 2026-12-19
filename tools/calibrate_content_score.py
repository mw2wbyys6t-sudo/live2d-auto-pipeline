#!/usr/bin/env python3
"""遮挡补全内容评分的可复现标定脚本。

背景
----
``core.segment_engine.amodal.AmodalCompleter.content_evidence`` 给每块补画打分
（边界连续性 / 调色板一致性 / 邻域支撑 / 纹理保持），
``layer_manifest.CONTENT_SCORE_WARN_THRESHOLD`` 用它决定是否在清单里写警告。
阈值不能凭感觉定，本脚本给出可重复的样本与统计口径：

样本
----
1. **真实图层**：对 ``docs/assets/demo_input.png`` 跑 KMeans 分层（k=12），
   取每层的最大连通块，在块内用距离变换找最深处挖方形洞（28px / 64px）。
2. **合成图**：平涂 / 双色 / 渐变 三种，洞 24px / 48px。

每种洞用 6 种方式生成洞内内容，构成对照：

* ``perfect``   原图真值（应判「可用」）
* ``telea``     OpenCV Telea（生产小洞路径）
* ``diffusion`` 调和扩散（生产大洞路径）
* ``simple_fill`` 最近邻填充（生产兜底路径，也是「局部连续但语义错误」的典型）
* ``no_fill``   没补（洞里留着前排层的颜色）
* ``noise``     随机噪声

判定
----
洞内与真值的平均绝对误差 MAE ≤ 24 记「可用」，> 48 记「错误」，其余为模糊
（不参与误报/漏报统计）。对每个候选阈值统计：

* 误报 FP = 可用样本被判低分（内容分 < 阈值）
* 漏报 FN = 错误样本未被判低分

用法::

    /tmp/venv-l2d/bin/python tools/calibrate_content_score.py
    /tmp/venv-l2d/bin/python tools/calibrate_content_score.py --json out.json
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path
from typing import Dict, List, Tuple

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core.segment_engine.amodal import AmodalCompleter  # noqa: E402
from core.segment_engine.kmeans import KMeansLayerer  # noqa: E402

try:
    import cv2  # type: ignore
except ImportError:  # pragma: no cover
    raise SystemExit("需要 OpenCV（cv2）才能跑标定")

USABLE_MAE = 24.0
WRONG_MAE = 48.0
METHODS = ("perfect", "telea", "diffusion", "simple_fill", "no_fill", "noise")


def _hole_center(mask: np.ndarray) -> Tuple[int, int, float]:
    """返回最大连通块内离边界最远的像素及其距离（挖洞最安全的位置）。"""
    num, labels, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), 8)
    if num <= 1:
        return -1, -1, 0.0
    largest = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    comp = labels == largest
    dist = cv2.distanceTransform(comp.astype(np.uint8), cv2.DIST_L2, 5)
    y, x = np.unravel_index(int(np.argmax(dist)), dist.shape)
    return int(x), int(y), float(dist[y, x])


def _fill(rgb: np.ndarray, vis: np.ndarray, occ: np.ndarray, method: str,
          completer: AmodalCompleter, rng: np.random.Generator,
          occluder: np.ndarray | None = None) -> np.ndarray:
    """按指定方式生成洞内内容。

    ``occluder`` 是「没补画时洞里会留下什么」：真实图层用原图在洞内的像素
    （那就是前排层的颜色），合成图用固定对比色。
    """
    out = rgb.copy()
    if method == "perfect":
        return out
    if method == "no_fill":
        if occluder is not None:
            out[occ] = occluder[occ]
        else:
            out[occ] = np.array([20, 40, 220], dtype=np.uint8)
        return out
    if method == "noise":
        out[occ] = rng.integers(0, 256, size=(int(occ.sum()), 3), dtype=np.uint8)
        return out

    known = vis & ~occ
    ys, xs = np.nonzero(occ)
    pad = 8
    y0, y1 = max(0, int(ys.min()) - pad), min(rgb.shape[0], int(ys.max()) + pad + 1)
    x0, x1 = max(0, int(xs.min()) - pad), min(rgb.shape[1], int(xs.max()) + pad + 1)
    sub = np.ascontiguousarray(rgb[y0:y1, x0:x1])
    sub_known = np.ascontiguousarray(known[y0:y1, x0:x1])
    sub_occ = np.ascontiguousarray(occ[y0:y1, x0:x1])
    if method == "telea":
        sub_out = completer._inpaint_cv2(sub, (~sub_known).astype(np.uint8) * 255)
    elif method == "diffusion":
        sub_out = completer._diffusion_fill(sub, ~sub_known)
    else:
        sub_out = completer._simple_fill(sub, sub_occ, known=sub_known)
    out[y0:y1, x0:x1] = sub_out
    return out



def _front_layer_patch(rgb: np.ndarray, mask: np.ndarray, occ: np.ndarray) -> np.ndarray:
    """用「另一块不重叠区域的真实内容」模拟前排层。

    直接拿洞外一圈的均值当遮挡色会让 ``no_fill`` 在平涂区偶然等于真值（实测
    20/26 被判「可用」），标定就失去意义。这里把洞平移到本层掩码之外、取那块
    真实像素，属于"别的东西压在后面层上"的真实情形。
    """
    ys, xs = np.nonzero(occ)
    y0, y1, x0, x1 = int(ys.min()), int(ys.max()) + 1, int(xs.min()), int(xs.max()) + 1
    bh, bw = y1 - y0, x1 - x0
    h, w = occ.shape
    out = rgb.copy()
    for dy, dx in ((bh + 2, 0), (-bh - 2, 0), (0, bw + 2), (0, -bw - 2),
                   (bh + 2, bw + 2), (-bh - 2, -bw - 2)):
        ny0, nx0 = y0 + dy, x0 + dx
        if ny0 < 0 or nx0 < 0 or ny0 + bh > h or nx0 + bw > w:
            continue
        if mask[ny0:ny0 + bh, nx0:nx0 + bw].any():
            continue
        out[occ] = rgb[ny0:ny0 + bh, nx0:nx0 + bw][occ[y0:y1, x0:x1]]
        return out
    ring = cv2.dilate(occ.astype(np.uint8), np.ones((7, 7), np.uint8)).astype(bool) & ~occ & ~mask
    color = rgb[ring].mean(axis=0) if ring.any() else np.array([20, 40, 220])
    out[occ] = color.astype(np.uint8)
    return out


def _sample(rgb: np.ndarray, mask: np.ndarray, hole: int,
            completer: AmodalCompleter, rng: np.random.Generator,
            occluder: np.ndarray | None = None) -> List[Dict]:
    """在一个掩码上挖一个洞，跑全部补画方式并打分。

    洞会被夹到「连通块内切圆」以内：细长图层（发丝、缎带）本来就放不下
    64px 的洞，硬挖会切到边界外，得到没有意义的样本。
    """
    cx, cy, radius = _hole_center(mask)
    if cx < 0 or radius < 6:
        return []
    hole = int(min(hole, max(12, 2 * radius - 2)))
    half = hole // 2
    occ = np.zeros(mask.shape, dtype=bool)
    occ[max(0, cy - half):cy + half, max(0, cx - half):cx + half] = True
    vis = mask & ~occ
    if vis.sum() < 50:
        return []
    gt = rgb[occ]
    if occluder is None and mask is not None:
        occluder = _front_layer_patch(rgb, mask, occ)
    rows: List[Dict] = []
    for method in METHODS:
        filled = _fill(rgb, vis, occ, method, completer, rng, occluder)
        mae = float(np.abs(filled[occ].astype(np.float32) - gt.astype(np.float32)).mean())
        evidence = AmodalCompleter.content_evidence(filled, vis, occ)
        label = "usable" if mae <= USABLE_MAE else ("wrong" if mae > WRONG_MAE else "ambiguous")
        rows.append({
            "method": method,
            "hole": hole,
            "mae": round(mae, 2),
            "label": label,
            "content_score": evidence["content_score"],
            "boundary_score": evidence["boundary_score"],
            "palette_score": evidence["palette_score"],
            "support_score": evidence["support_score"],
            "texture_score": evidence["texture_score"],
            "edge_score": evidence["edge_score"],
            "gradient_score": evidence["gradient_score"],
            "detail_hf_ring": evidence["detail_hf_ring"],
            "detail_hf_fill": evidence["detail_hf_fill"],
            "shadow_trend_ring": evidence["shadow_trend_ring"],
            "shadow_trend_fill": evidence["shadow_trend_fill"],
            "flags": evidence["semantic_flags"],
        })
    return rows


def _real_samples(completer: AmodalCompleter, rng: np.random.Generator) -> List[Dict]:
    source = ROOT / "docs" / "assets" / "demo_input.png"
    if not source.is_file():
        return []
    image = Image.open(source).convert("RGBA")
    rgb = np.array(image.convert("RGB"))
    with tempfile.TemporaryDirectory() as tmp:
        result = KMeansLayerer(k_clusters=12).layer(image, output_dir=tmp)
        rows: List[Dict] = []
        for info in result.get("layers", []):
            layer = np.array(Image.open(info["path"]).convert("RGBA"))
            mask = layer[:, :, 3] > 0
            if mask.sum() < 800:
                continue
            for hole in (28, 64):
                rows.extend(_sample(rgb, mask, hole, completer, rng))
        return rows


def _synthetic_samples(completer: AmodalCompleter, rng: np.random.Generator) -> List[Dict]:
    size = 160
    patterns = {}
    flat = np.zeros((size, size, 3), dtype=np.uint8)
    flat[...] = (200, 120, 60)
    patterns["flat"] = flat
    two = flat.copy()
    two[:, size // 2:] = (40, 80, 160)
    patterns["two_tone"] = two
    ramp = np.linspace(40, 220, size, dtype=np.float32)
    gradient = np.repeat(
        np.stack([ramp, ramp * 0.8, ramp * 0.6], axis=-1)[None, :, :], size, axis=0
    ).astype(np.uint8)
    patterns["gradient"] = gradient
    rows: List[Dict] = []
    for name, rgb in patterns.items():
        mask = np.ones((size, size), dtype=bool)
        # 合成图的"前排层"用固定对比色：用邻域均值会在平涂图上等于真值，
        # 让"没补"被误判成可用样本。
        occluder = np.zeros_like(rgb)
        occluder[...] = (20, 40, 220)
        for hole in (24, 48):
            for row in _sample(rgb, mask, hole, completer, rng, occluder=occluder):
                row["pattern"] = name
                rows.append(row)
    return rows


def _sweep(rows: List[Dict], thresholds: List[float]) -> List[Dict]:
    usable = [r for r in rows if r["label"] == "usable" and r["content_score"] is not None]
    wrong = [r for r in rows if r["label"] == "wrong" and r["content_score"] is not None]
    out = []
    for th in thresholds:
        fp = [r for r in usable if r["content_score"] < th]
        fn = [r for r in wrong if r["content_score"] >= th]
        out.append({
            "threshold": th,
            "usable_total": len(usable),
            "wrong_total": len(wrong),
            "fp": len(fp),
            "fp_rate": round(len(fp) / max(1, len(usable)), 4),
            "fn": len(fn),
            "fn_rate": round(len(fn) / max(1, len(wrong)), 4),
            "fn_methods": sorted({r["method"] for r in fn}),
        })
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="遮挡补全内容评分标定")
    parser.add_argument("--json", help="把明细写到该 JSON 文件")
    parser.add_argument("--thresholds", default="0.25,0.30,0.35,0.40,0.45,0.50,0.55,0.60")
    args = parser.parse_args()

    rng = np.random.default_rng(20261215)
    completer = AmodalCompleter(device="cpu")
    rows = _real_samples(completer, rng) + _synthetic_samples(completer, rng)
    thresholds = [float(v) for v in args.thresholds.split(",") if v.strip()]
    sweep = _sweep(rows, thresholds)

    print(f"样本总数 {len(rows)}（真实层 + 合成图，每洞 6 种补画方式）")
    print(f"{'阈值':>6} {'可用':>5} {'误报':>5} {'FP率':>7} {'错误':>5} {'漏报':>5} {'FN率':>7}  漏报方式")
    for row in sweep:
        print(f"{row['threshold']:>6.2f} {row['usable_total']:>5} {row['fp']:>5} "
              f"{row['fp_rate']:>7.1%} {row['wrong_total']:>5} {row['fn']:>5} "
              f"{row['fn_rate']:>7.1%}  {','.join(row['fn_methods'])}")

    by_method: Dict[str, Dict[str, int]] = {}
    for row in rows:
        key = row["method"]
        stat = by_method.setdefault(key, {"usable": 0, "wrong": 0, "ambiguous": 0})
        stat[row["label"]] += 1
    print("\n按补画方式的实际质量分布（MAE 口径）:")
    for key, stat in sorted(by_method.items()):
        print(f"  {key:<12} 可用 {stat['usable']:>3}  模糊 {stat['ambiguous']:>3}  错误 {stat['wrong']:>3}")

    # 梯度/细节维度的可分离性：正确样本应接近 1，平滑补画掉线稿/文字时接近 0。
    print("\n梯度/细节维度 gradient_score 分布（label: n / min / p10 / 中位）:")
    for label in ("usable", "wrong"):
        vals = sorted(r["gradient_score"] for r in rows
                      if r["label"] == label and r["gradient_score"] is not None)
        if vals:
            p10 = vals[max(0, int(len(vals) * 0.1) - 1)]
            print(f"  {label:<7} n={len(vals):>3}  min={vals[0]:.2f}  p10={p10:.2f}  中位={vals[len(vals) // 2]:.2f}")
    flagged = [r for r in rows if "detail_flattened" in r["flags"]]
    print(f"  被 detail_flattened 标记 {len(flagged)} 条，其中错误 "
          f"{sum(1 for r in flagged if r['label'] == 'wrong')} 条、可用 "
          f"{sum(1 for r in flagged if r['label'] == 'usable')} 条")

    if args.json:
        Path(args.json).write_text(json.dumps(
            {"samples": len(rows), "sweep": sweep, "rows": rows},
            ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\n明细已写入 {args.json}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
