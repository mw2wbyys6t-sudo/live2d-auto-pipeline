#!/usr/bin/env python3
"""可视化测试流水线：自生成素材 → 分层 → 逐层核对 → 骨架绑定 → 网页播放器。

四段可分别重跑，互不覆盖（输出目录下按后端分目录）::

    python tools/visual_test_pipeline.py --out output/visual_test_20261215
    python tools/visual_test_pipeline.py --out output/visual_test_20261215 --serve 8777

分层后端只用仓库自有的 ``self_split`` / ``isnet``（缺权重时自动降级为
``semantic_hsv_fallback``，如实标注）/ ``kmeans``。**不使用 SAM**：旧后端名在
``SemanticSegmenter`` 里已经会抛 ``ValueError``。

产出（``--out`` 下）：
* ``original.png`` / ``transparent.png`` / ``truth/*.png`` —— 素材与逐部件真值
* ``layers_<backend>/`` —— 图层 PNG、``layer_manifest.json``、``preview.png``
* ``report.json`` —— 每个后端的归属率/重叠/边缘泄漏/逐部件 precision/recall
* ``player/`` —— 独立测试页（``index.html`` + ``player.js`` + ``rig.json`` + 子层 PNG）
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
for path in (ROOT, ROOT / "tools"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from core.segment_engine import layer_quality  # noqa: E402
from core.segment_engine.layer_manifest import build_manifest, resolve_part, write_manifest  # noqa: E402
from core.segment_engine.semantic import SemanticSegmenter  # noqa: E402
from live2d_builder.mesh.generator import MeshGenerator  # noqa: E402

import visual_rig  # noqa: E402
import visual_test_assets  # noqa: E402

PLAYER_DIR = ROOT / "tools" / "visual_player"


# --------------------------------------------------------------------- 素材


def ensure_assets(out: Path, force: bool = True, image_path: Optional[Path] = None,
                  max_side: int = 1600) -> Tuple[Image.Image, Image.Image, Dict[str, np.ndarray]]:
    """生成（或复用）测试素材，返回 (原图, 透明图, 真值掩码)。

    默认**每次都重画**：素材是确定性代码生成的，重画没有额外成本，却能避免
    "改了 tools/visual_test_assets.py 但流水线还在用旧图"这种自欺。

    ``image_path`` 给了就用外部立绘（例如图像生成技能产出的图）：此时**没有**
    逐部件真值掩码，``truth`` 返回空字典，核对会退化成"只看归属/重叠/泄漏/缺陷"。
    较长边超过 ``max_side`` 时先等比缩小——网页播放器用 Canvas2D 逐三角形贴图，
    1440×2560 的原图会让每帧要画的三角形数翻几倍。
    """
    out.mkdir(parents=True, exist_ok=True)
    if image_path is not None:
        from core.utils.image_utils import cutout_by_silhouette

        src = Image.open(image_path).convert("RGBA")
        if max(src.size) > max_side:
            k = max_side / max(src.size)
            src = src.resize((max(1, round(src.width * k)), max(1, round(src.height * k))),
                             Image.LANCZOS)
            print(f"素材: 外部图缩放到 {src.width}×{src.height}（长边 ≤ {max_side}）")
        src.save(out / "original.png")
        cutout_by_silhouette(src).save(out / "transparent.png")
        meta = {
            "source": str(image_path),
            "canvas": list(src.size),
            "note": "外部生成立绘：无逐部件真值掩码，核对只含归属/重叠/泄漏/质量门缺陷",
        }
        (out / "assets_meta.json").write_text(
            json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        return (Image.open(out / "original.png").convert("RGB"),
                Image.open(out / "transparent.png").convert("RGBA"), {})

    need = force or not (out / "transparent.png").is_file() or not (out / "original.png").is_file()
    if need:
        sheet = visual_test_assets.build()
        sheet.image.save(out / "original.png")
        visual_test_assets.transparent(sheet.image).save(out / "transparent.png")
        (out / "truth").mkdir(exist_ok=True)
        for name, mask in sheet.masks.items():
            mask.save(out / "truth" / f"{name}.png")
        meta = {
            "canvas": list(sheet.image.size),
            "palette": {k: list(v) for k, v in visual_test_assets.PALETTE.items()},
            "truth_bbox": {k: list(v) for k, v in sheet.rects.items()},
        }
        (out / "truth" / "meta.json").write_text(
            json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    truth = {
        p.stem: np.array(Image.open(p).convert("L")) > 0
        for p in sorted((out / "truth").glob("*.png"))
    }
    return (
        Image.open(out / "original.png").convert("RGBA"),
        Image.open(out / "transparent.png").convert("RGBA"),
        truth,
    )


# --------------------------------------------------------------------- 分层


def _run_semantic(model_type: str, image: Image.Image, out: Path) -> Dict[str, object]:
    seg = SemanticSegmenter(model_type=model_type)
    return seg.layer(image, output_dir=str(out))


def _run_kmeans(image: Image.Image, out: Path, k: int = 12) -> Dict[str, object]:
    from core.segment_engine.kmeans import KMeansLayerer
    return KMeansLayerer(k_clusters=k).layer(image, output_dir=str(out))


def _write_manifest(result: Dict[str, object], out: Path, canvas: Tuple[int, int],
                    foreground: np.ndarray) -> Optional[str]:
    layers = result.get("layers") or []
    if not layers:
        return None
    manifest = build_manifest(
        layers, source=str(result.get("method") or "self_split"),
        canvas=canvas, foreground=foreground,
    )
    return write_manifest(str(out), manifest)


# --------------------------------------------------------------------- 核对


#: 规范部件名 -> 设计真值名（合成器会按关节把四肢拆开、把眼睛拆成眼白/虹膜）。
TRUTH_ALIAS = {
    "arm": "arms", "arm_upper": "arms", "arm_lower": "arms", "hand": "hands",
    "leg": "legs", "thigh": "legs", "calf": "legs", "leg_upper": "legs",
    "leg_lower": "legs", "sock": "legwear", "legwear": "legwear",
    "boot": "footwear", "shoe": "footwear", "footwear": "footwear",
    "eye": "eyes", "eyewhite": "eyes", "eye_white": "eyes", "eye_iris": "eyes",
    "iris": "eyes", "irides": "eyes", "eye_pupil": "eyes", "pupil": "eyes",
    "eyelid": "eyes", "tear": "eyes", "eyebrow": "eyebrows", "brow": "eyebrows",
    "hair_bangs": "hair_front", "bangs": "hair_front",
    "skirt": "clothes_bottom", "skirt_inner": "clothes_bottom",
    "skirt_hem": "clothes_bottom", "waistband": "clothes_bottom",
    "collar": "clothes_top", "cuff": "clothes_top", "cheek": "face",
    "face_base": "face",
}


def _truth_of(truth: Dict[str, np.ndarray], base: str, side: Optional[str]) -> Optional[np.ndarray]:
    """真值按（规范部件名, 侧别）取，眼睛/腿这类真值本身就带侧别。"""
    base = TRUTH_ALIAS.get(base, base)
    if side:
        key = f"{base}_{side.lower()}"
        if key in truth:
            return truth[key]
    if base in truth:
        return truth[base]
    return None


def check_layers(
    layers_dir: Path,
    foreground: np.ndarray,
    truth: Dict[str, np.ndarray],
) -> Dict[str, object]:
    """逐层核对：可见像素归属率、重叠、边缘泄漏、逐部件 precision/recall。"""
    scored = layer_quality.score(layers_dir, foreground=foreground)
    masks = layer_quality.load_masks(layers_dir)
    index = layer_quality.canonical_index(masks)
    if not index:
        # K-means 的层名是 layer_000 这类序号名，没有规范部件名可聚合：按原始层
        # 逐层报，并在注记里说明"无部件语义"，而不是报成 0 个部件。
        index = {(name, None): mask for name, mask in masks.items()}
    fg_px = int(foreground.sum())
    union = np.zeros_like(foreground)
    total = 0
    total_visible = 0
    overlay_names = _overlay_part_names()
    per_part: Dict[str, Dict[str, object]] = {}
    for (base, side), mask in sorted(index.items(), key=lambda kv: str(kv[0])):
        mask = np.asarray(mask, dtype=bool)
        union |= mask
        total += int(mask.sum())
        if base not in overlay_names:
            total_visible += int(mask.sum())
        ref = _truth_of(truth, base, side)
        entry: Dict[str, object] = {
            "pixels": int(mask.sum()),
            "share_of_fg": round(float(mask.sum()) / max(1, fg_px), 4),
            "bbox": _bbox(mask),
        }
        if ref is not None:
            inter = int((mask & ref).sum())
            entry.update({
                "truth_pixels": int(ref.sum()),
                "precision": round(inter / max(1, int(mask.sum())), 3),
                "recall": round(inter / max(1, int(ref.sum())), 3),
            })
        else:
            entry["truth"] = "absent"
        # 边缘泄漏：图层像素落在角色剪影之外（描线外溢/合成器补画都会造成）
        entry["leak_pixels"] = int((mask & ~foreground).sum())
        per_part[f"{base}{('_' + side) if side else ''}"] = entry
    attributed = int((union & foreground).sum())
    return {
        "backend_defects": scored.get("defects", {}),
        "defect_count": scored.get("defect_count"),
        "explained_fraction": scored.get("explained_fraction"),
        "unexplained_regions": scored.get("unexplained_regions"),
        "layer_count": len(masks),
        "part_count": len(index),
        "foreground_pixels": fg_px,
        "attributed_rate": round(attributed / max(1, fg_px), 4),
        "overlap_pixels": int(total - attributed),
        "overlap_rate": round((total - attributed) / max(1, fg_px), 4),
        # 闭眼图/腮红/眼泪/口内这类合成层与源层 100% 重叠是**设计如此**（静止
        # 不画，靠不透明度键形淡入）。扣掉它们才是"真实越界重叠"。
        "overlap_pixels_real": int(max(0, total_visible - attributed)),
        "overlay_parts": sorted(overlay_names),
        "leak_pixels_total": int(sum(v["leak_pixels"] for v in per_part.values())),
        "missing_parts": scored.get("missing_parts"),
        "parts": per_part,
    }


def _overlay_part_names() -> set:
    """合成器"设计上就该重叠"的层名集合（静止不可见 + 合成层及其源层）。"""
    try:
        from core.segment_engine.composer import LayerComposer
        names = set(LayerComposer.REST_INVISIBLE_PARTS)
        for overlay, sources in LayerComposer.synthesized_overlay_sources().items():
            names.add(overlay)
            names |= set(sources)
        return names
    except Exception:  # pragma: no cover - 合成器接口变化时不影响核对
        return set()


def _bbox(mask: np.ndarray) -> Optional[List[int]]:
    ys, xs = np.nonzero(mask)
    if ys.size == 0:
        return None
    return [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())]


# --------------------------------------------------------------------- 主流程


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="output/visual_test_20261215")
    ap.add_argument("--serve", type=int, default=None, help="启动本地 HTTP 服务的端口")
    ap.add_argument("--skip-layers", action="store_true", help="复用已有分层结果，只重建 rig/播放器")
    ap.add_argument("--image", default=None, help="用外部立绘替换自生成素材（无逐部件真值）")
    ap.add_argument("--max-side", type=int, default=1600, help="外部立绘的长边上限")
    args = ap.parse_args()

    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    original, transparent, truth = ensure_assets(
        out, image_path=Path(args.image) if args.image else None, max_side=args.max_side)
    canvas = original.size
    fg = np.array(transparent)[:, :, 3] > 0
    print(f"素材: {canvas[0]}×{canvas[1]}，角色可见像素 {int(fg.sum())}，部件真值 {len(truth)} 个")

    report: Dict[str, object] = {
        "canvas": list(canvas),
        "foreground_pixels": int(fg.sum()),
        "assets": {
            "original": str(out / "original.png"),
            "transparent": str(out / "transparent.png"),
            "truth_dir": str(out / "truth"),
        },
        "backends": {},
    }

    jobs = [
        ("self_split", "transparent", lambda d: _run_semantic("self_split", transparent, d)),
        ("self_split_bg", "original", lambda d: _run_semantic("self_split", original, d)),
        ("isnet", "original", lambda d: _run_semantic("isnet", original, d)),
        # K-means 只按颜色聚类，喂不透明图会把背景也聚成一类；按标准用法喂 alpha 图。
        ("kmeans", "transparent", lambda d: _run_kmeans(transparent, d)),
    ]
    results: Dict[str, Dict[str, object]] = {}
    for name, src, run in jobs:
        layers_dir = out / f"layers_{name}"
        if args.skip_layers and (layers_dir / "layer_manifest.json").is_file():
            print(f"[{name}] 复用已有分层：{layers_dir}")
            results[name] = {"method": "reused", "output_dir": str(layers_dir)}
            continue
        if layers_dir.exists():
            shutil.rmtree(layers_dir)
        result = run(layers_dir)
        manifest_path = _write_manifest(result, layers_dir, canvas, fg)
        result["manifest_path"] = manifest_path
        results[name] = result
        print(f"[{name}] method={result.get('method')} layers={result.get('layer_count')} "
              f"dir={layers_dir}")
        if name == "isnet":
            print(f"         ISNet 权重状态: {result.get('degradation') or 'onnx_local（有权重）'}")

    for name, _src, _run in jobs:
        layers_dir = out / f"layers_{name}"
        if not layer_quality.load_masks(layers_dir):
            report["backends"][name] = {"error": "no layers"}
            continue
        metrics = check_layers(layers_dir, fg, truth)
        metrics["method"] = results.get(name, {}).get("method")
        metrics["manifest"] = str(layers_dir / "layer_manifest.json") \
            if (layers_dir / "layer_manifest.json").is_file() else None
        report["backends"][name] = metrics
        print(f"[{name}] 部件 {metrics['part_count']}、归属率 {metrics['attributed_rate']}、"
              f"重叠 {metrics['overlap_pixels']}px、泄漏 {metrics['leak_pixels_total']}px、"
              f"缺陷 {metrics['defect_count']}")

    # ---- 骨架绑定：用 self_split（alpha 前景）当播放器的层来源
    play_src = out / "layers_self_split"
    layers, canvas_from_manifest = visual_rig.load_layers(play_src)
    canvas = canvas_from_manifest

    player = out / "player"
    player.mkdir(parents=True, exist_ok=True)
    for name in ("index.html", "player.js", "player.css"):
        src = PLAYER_DIR / name
        if src.is_file():
            shutil.copy2(src, player / name)
    rig = visual_rig.build_rig(layers, canvas, player, backbone_prefix="self_split")
    split_check = visual_rig.split_identity_error(layers, canvas, rig, player)
    # 播放器要能直接拿到原图与透明图做对照
    shutil.copy2(out / "original.png", player / "original.png")
    shutil.copy2(out / "transparent.png", player / "transparent.png")
    report["rig"] = {
        "layers": len(rig["layers"]),
        "bones": [b["name"] for b in rig["bones"]],
        "motion_presets": list(rig["motion_presets"]),
        "split_identity": split_check,
        "dir": str(player),
    }
    print(f"[rig] 骨骼 {len(rig['bones'])} 根、形变层 {len(rig['layers'])} 个、"
          f"拆层一致性={split_check['identical']}（xor {split_check['xor_pixels']}px）")

    report["player"] = {
        "dir": str(player),
        "index": str(player / "index.html"),
        "rig": str(player / "rig.json"),
    }
    (out / "report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"报告: {out / 'report.json'}")

    if args.serve:
        serve(player, args.serve)
    return 0


def serve(directory: Path, port: int) -> None:
    """起一个只读本地 HTTP 服务（前台阻塞，Ctrl+C 退出）。"""
    import functools
    import http.server
    import socketserver

    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(directory))
    with socketserver.TCPServer(("127.0.0.1", port), handler) as httpd:
        print(f"播放器: http://127.0.0.1:{port}/  (root={directory}, Ctrl+C 退出)")
        httpd.serve_forever()


if __name__ == "__main__":
    raise SystemExit(main())
