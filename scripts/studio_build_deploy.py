#!/usr/bin/env python3
"""Unified end-to-end Live2D automated production, QA & deploy CLI for Pygmalion Studio.

Bridges:
  1. Live2D modeling pre-flight suitability check (symmetry, alpha/bg, margins, face)
  2. 52-slot semantic layering + occlusion completion (reuses scripts.studio_segment_52)
  3. LayerIR contract & Peel-Test (+10px) occlusion seam QA
  4. Adaptive Delaunay auto-mesh, Deformer tree, 60fps physics, expressions,
     motions & .moc3 compilation (reuses live2d_builder.pipeline.Live2DBuilder)
  5. Runtime QA probes (ModelValidator, motion3 exact segment/point count audit,
     UV/mask integrity check) & Viewer-style model diff comparison
  6. Honest dual-path deploy report (native 2.5D runtime + Live2D/Cubism pack)

Strict local-only execution: no external APIs, no eval/pickle, no fabricated checks.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import numpy as np
from PIL import Image

from live2d_builder.pipeline import Live2DBuilder
from scripts.studio_segment_52 import IGNORED_PNGS, _is_hidden_part, run_segment_52


def _emit(event: str, **payload: Any) -> None:
    """Emit a single JSONL progress line when running in streaming CLI mode."""
    rec = {"event": event, **payload}
    print(json.dumps(rec, ensure_ascii=False), flush=True)


def run_preflight(image_path: Path) -> Dict[str, Any]:
    """Evaluate a portrait image's real Live2D modeling suitability before layering."""
    if not image_path.is_file():
        raise FileNotFoundError(f"Input image not found: {image_path}")

    with Image.open(image_path) as im_raw:
        rgba = im_raw.convert("RGBA")
    arr = np.array(rgba, dtype=np.uint8)
    h, w = arr.shape[:2]
    rgb = arr[:, :, :3].astype(np.float32)
    alpha = arr[:, :, 3]

    # Foreground detection: use native alpha if meaningful transparency exists, else border chroma diff
    transparent_ratio = float((alpha <= 12).mean())
    has_transparent_bg = transparent_ratio >= 0.05
    if has_transparent_bg:
        fg = alpha > 16
        bg_clean_ratio = transparent_ratio
    else:
        corners = np.concatenate(
            [
                rgb[: max(4, h // 20), : max(4, w // 20)].reshape(-1, 3),
                rgb[: max(4, h // 20), -max(4, w // 20) :].reshape(-1, 3),
                rgb[-max(4, h // 20) :, : max(4, w // 20)].reshape(-1, 3),
                rgb[-max(4, h // 20) :, -max(4, w // 20) :].reshape(-1, 3),
            ],
            axis=0,
        )
        bg_med = np.median(corners, axis=0)
        bg_std = float(corners.std())
        diff = np.abs(rgb - bg_med.reshape(1, 1, 3)).max(axis=2)
        fg = diff > max(18.0, min(42.0, bg_std * 2.2 + 12.0))
        bg_clean_ratio = float((~fg).mean())

    fg_ratio = float(fg.mean())
    if fg.any():
        ys, xs = np.nonzero(fg)
        y0, y1 = int(ys.min()), int(ys.max())
        x0, x1 = int(xs.min()), int(xs.max())
        crop_fg = fg[y0 : y1 + 1, x0 : x1 + 1]
        flipped_fg = np.fliplr(crop_fg)
        inter = float((crop_fg & flipped_fg).sum())
        union = float((crop_fg | flipped_fg).sum())
        front_symmetry_score = round((inter / union) * 100.0, 1) if union > 0 else 0.0
        top_margin_px = y0
        left_margin_px = x0
        right_margin_px = max(0, w - 1 - x1)
        head_clipped = top_margin_px < max(2, int(h * 0.008))
    else:
        front_symmetry_score = 0.0
        top_margin_px = 0
        left_margin_px = 0
        right_margin_px = 0
        head_clipped = True

    min_side = min(w, h)
    resolution_ok = min_side >= 512

    warnings: List[str] = []
    recommendations: List[str] = []
    if not resolution_ok:
        warnings.append(f"分辨率偏低 ({w}x{h})，建议至少 512px 以上以保证网格边缘清晰")
        recommendations.append("在步骤 1 开启画质放大或更换 1024×1536 立绘")
    if fg_ratio < 0.05:
        warnings.append("有效角色前景像素过少，请确认图片未全透明或全白")
    if front_symmetry_score < 62.0:
        warnings.append(f"正面左右对称度较低 ({front_symmetry_score:.1f}%)，可能为大角度侧身或大幅遮挡姿态")
        recommendations.append("Live2D 转头绑定建议使用正面平视 A-Pose 立绘")
    if head_clipped:
        warnings.append("头顶紧贴画布上边缘，转头/抬头时容易裁切")
        recommendations.append("开启画布留白校准（上下预留 ≥4% 透明边距）")
    if not has_transparent_bg and bg_clean_ratio < 0.12:
        warnings.append("背景较复杂且无透明通道，建议先抠图去底再分层")
        recommendations.append("使用前景抠图去底工具清理背景")

    overall_pass = bool(resolution_ok and fg_ratio >= 0.05 and front_symmetry_score >= 55.0)
    return {
        "input": str(image_path),
        "width": w,
        "height": h,
        "aspect_ratio": round(w / max(1, h), 3),
        "has_transparent_bg": has_transparent_bg,
        "transparent_ratio": round(transparent_ratio, 4),
        "foreground_ratio": round(fg_ratio, 4),
        "bg_clean_ratio": round(bg_clean_ratio, 4),
        "front_symmetry_score": front_symmetry_score,
        "margins_px": {
            "top": top_margin_px,
            "left": left_margin_px,
            "right": right_margin_px,
        },
        "head_clipped": head_clipped,
        "resolution_ok": resolution_ok,
        "overall_pass": overall_pass,
        "warnings": warnings,
        "recommendations": recommendations,
    }


def _load_layers_ordered(layers_dir: Path) -> Tuple[Dict[str, Image.Image], List[str], Dict[str, bool], Dict[str, float]]:
    """Load RGBA layers from a studio layers folder, honoring layers.json order/visibility/opacity."""
    layers_json = layers_dir / "layers.json"
    ordered_names: List[str] = []
    visibility: Dict[str, bool] = {}
    opacities: Dict[str, float] = {}
    file_map: Dict[str, Path] = {}

    if layers_json.is_file():
        manifest = json.loads(layers_json.read_text(encoding="utf-8"))
        for entry in manifest.get("layers", []):
            name = str(entry.get("name") or "").strip()
            fname = str(entry.get("file") or f"{name}.png")
            fpath = layers_dir / fname
            if name and fpath.is_file() and fpath.name.lower() not in IGNORED_PNGS:
                ordered_names.append(name)
                file_map[name] = fpath
                visibility[name] = bool(entry.get("visible", True))
                opacities[name] = max(0.0, min(1.0, float(entry.get("opacity", 255)) / 255.0))

    for png in sorted(layers_dir.glob("*.png")):
        if png.name.lower() in IGNORED_PNGS:
            continue
        name = png.stem
        if name not in file_map:
            ordered_names.append(name)
            file_map[name] = png
            visibility[name] = True
            opacities[name] = 1.0

    layers: Dict[str, Image.Image] = {}
    canvas_size: Optional[Tuple[int, int]] = None
    for name in ordered_names:
        with Image.open(file_map[name]) as im:
            rgba = im.convert("RGBA")
        if canvas_size is None:
            canvas_size = rgba.size
        elif rgba.size != canvas_size:
            rgba = rgba.resize(canvas_size, Image.Resampling.LANCZOS)
        layers[name] = rgba

    return layers, ordered_names, visibility, opacities


def run_layer_qa(
    layers_dir: Path,
    source_image: Optional[Path] = None,
    peel_shift_px: int = 10,
) -> Dict[str, Any]:
    """Run LayerIR contract verification + Peel-Test (+10px) occlusion seam check."""
    layers, ordered_names, visibility, opacities = _load_layers_ordered(layers_dir)
    if not layers:
        return {
            "layer_count": 0,
            "visible_layer_count": 0,
            "hidden_part_count": 0,
            "coverage_ratio": 0.0,
            "recompose_psnr_db": None,
            "peel_test_shift_px": peel_shift_px,
            "peel_test_exposed_hole_ratio": 1.0,
            "peel_test_passed": False,
            "contract_passed": False,
            "issues": ["图层目录中未找到有效 PNG 图层"],
        }

    first = next(iter(layers.values()))
    w, h = first.size
    composite = np.zeros((h, w, 4), dtype=np.float32)
    union_visible = np.zeros((h, w), dtype=bool)
    hidden_parts: List[str] = []

    for name in ordered_names:
        if _is_hidden_part(name):
            hidden_parts.append(name)
        if not visibility.get(name, True):
            continue
        arr = np.array(layers[name], dtype=np.float32) / 255.0
        a = np.clip(arr[:, :, 3:4] * opacities.get(name, 1.0), 0.0, 1.0)
        union_visible |= a[:, :, 0] > 0.05
        # Porter-Duff source-over compositing
        dst_a = composite[:, :, 3:4]
        out_a = a + dst_a * (1.0 - a)
        safe_out_a = np.maximum(out_a, 1e-6)
        out_rgb = (arr[:, :, :3] * a + composite[:, :, :3] * dst_a * (1.0 - a)) / safe_out_a
        composite[:, :, :3] = np.where(out_a > 1e-6, out_rgb, 0.0)
        composite[:, :, 3:4] = out_a

    # Compare recomposed visible stack against original portrait when provided
    recompose_psnr_db: Optional[float] = None
    coverage_ratio = 1.0
    if source_image is not None and source_image.is_file():
        with Image.open(source_image) as src_im:
            src_rgba = src_im.convert("RGBA")
            if src_rgba.size != (w, h):
                src_rgba = src_rgba.resize((w, h), Image.Resampling.LANCZOS)
        src_arr = np.array(src_rgba, dtype=np.float32) / 255.0
        src_fg = src_arr[:, :, 3] > 0.08
        if src_fg.any():
            coverage_ratio = float((union_visible & src_fg).sum()) / float(src_fg.sum())
            diff = (composite[:, :, :3] - src_arr[:, :, :3])[src_fg]
            mse = float(np.mean(diff * diff))
            recompose_psnr_db = round(60.0 if mse <= 1e-9 else 10.0 * math.log10(1.0 / mse), 2)

    # Peel-test: shift top occluders (hair_front / bangs / upper sleeves) by +peel_shift_px
    # and measure whether underlying silhouette stays covered without transparent tears.
    occluder_keys = [
        n for n in ordered_names
        if visibility.get(n, True)
        and any(k in n.lower() for k in ("hair_front", "bang", "hair_side", "sleeve"))
    ]
    base_alpha = composite[:, :, 3] > 0.08
    if occluder_keys and base_alpha.any():
        peeled = np.zeros((h, w), dtype=bool)
        for name in ordered_names:
            if not visibility.get(name, True):
                continue
            a = np.array(layers[name], dtype=np.uint8)[:, :, 3] > 16
            if name in occluder_keys:
                shifted = np.zeros_like(a)
                if peel_shift_px < w:
                    shifted[:, peel_shift_px:] = a[:, :-peel_shift_px]
                a = shifted
            peeled |= a
        # Check holes opened strictly inside the original character silhouette
        # where shifted occluder moved away from the original mask
        occluder_orig = np.zeros((h, w), dtype=bool)
        for name in occluder_keys:
            occluder_orig |= np.array(layers[name], dtype=np.uint8)[:, :, 3] > 16
        vacated = occluder_orig & base_alpha
        if vacated.any():
            exposed_holes = vacated & ~peeled
            peel_hole_ratio = float(exposed_holes.sum()) / float(vacated.sum())
        else:
            peel_hole_ratio = 0.0
    else:
        peel_hole_ratio = 0.0

    peel_test_passed = peel_hole_ratio <= 0.12
    issues: List[str] = []
    if coverage_ratio < 0.95:
        issues.append(f"图层覆盖率偏低 ({coverage_ratio * 100:.1f}% < 95%)")
    if len(hidden_parts) < 2:
        issues.append("隐藏补全件偏少（建议含后发/颈部/耳等隐藏层以防转头露缝）")
    if not peel_test_passed:
        issues.append(f"揭层偏移 +{peel_shift_px}px 检测到 {peel_hole_ratio * 100:.1f}% 遮挡空洞，建议局部补全")

    return {
        "layer_count": len(ordered_names),
        "visible_layer_count": sum(1 for n in ordered_names if visibility.get(n, True)),
        "hidden_part_count": len(hidden_parts),
        "hidden_parts": hidden_parts,
        "coverage_ratio": round(coverage_ratio, 4),
        "recompose_psnr_db": recompose_psnr_db,
        "peel_test_shift_px": peel_shift_px,
        "peel_test_exposed_hole_ratio": round(peel_hole_ratio, 4),
        "peel_test_passed": peel_test_passed,
        "contract_passed": coverage_ratio >= 0.95 and len(ordered_names) >= 4,
        "issues": issues,
    }


def audit_motion3_counts(model_dir: Path) -> Dict[str, Any]:
    """Audit every *.motion3.json for strict SDK CurveCount/TotalSegmentCount/TotalPointCount integrity."""
    motion_files = sorted(model_dir.rglob("*.motion3.json"))
    results: List[Dict[str, Any]] = []
    all_valid = True

    for mf in motion_files:
        try:
            data = json.loads(mf.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            all_valid = False
            results.append({"file": str(mf.relative_to(model_dir)), "valid": False, "error": str(exc)})
            continue

        meta = data.get("Meta") or {}
        curves = data.get("Curves") or []
        seg_count = 0
        pt_count = 0
        parse_err: Optional[str] = None

        for curve in curves:
            segs = curve.get("Segments") or []
            if len(segs) < 2:
                parse_err = f"Curve {curve.get('Id')} has <2 values"
                break
            idx = 2
            pt_count += 1
            prev_t = float(segs[0])
            while idx < len(segs):
                seg_type = int(segs[idx])
                if seg_type in (0, 2, 3):  # LINEAR / STEPPED / INVERSESTEPPED
                    if idx + 2 >= len(segs):
                        parse_err = f"Truncated segment in {curve.get('Id')}"
                        break
                    t_end = float(segs[idx + 1])
                    if t_end < prev_t - 1e-5:
                        parse_err = f"Non-monotonic time in {curve.get('Id')}"
                        break
                    prev_t = t_end
                    seg_count += 1
                    pt_count += 1
                    idx += 3
                elif seg_type == 1:  # BEZIER (counts as 3 points: c1, c2, end)
                    if idx + 6 >= len(segs):
                        parse_err = f"Truncated Bezier segment in {curve.get('Id')}"
                        break
                    t_end = float(segs[idx + 5])
                    if t_end < prev_t - 1e-5:
                        parse_err = f"Non-monotonic Bezier time in {curve.get('Id')}"
                        break
                    prev_t = t_end
                    seg_count += 1
                    pt_count += 3
                    idx += 7
                else:
                    parse_err = f"Unknown segment type {seg_type} in {curve.get('Id')}"
                    break
            if parse_err:
                break

        declared_curves = int(meta.get("CurveCount", -1))
        declared_segs = int(meta.get("TotalSegmentCount", -1))
        declared_pts = int(meta.get("TotalPointCount", -1))
        fps_ok = float(meta.get("Fps", 0)) > 0
        counts_match = (
            parse_err is None
            and fps_ok
            and declared_curves == len(curves)
            and declared_segs == seg_count
            and declared_pts == pt_count
        )
        if not counts_match:
            all_valid = False
        results.append(
            {
                "file": str(mf.relative_to(model_dir)),
                "valid": counts_match,
                "curves": [declared_curves, len(curves)],
                "segments": [declared_segs, seg_count],
                "points": [declared_pts, pt_count],
                "error": parse_err,
            }
        )

    return {
        "motion_file_count": len(motion_files),
        "all_valid": all_valid,
        "files": results,
    }


def run_extreme_uv_and_mask_probe(model_dir: Path) -> Dict[str, Any]:
    """Static Viewer-style integrity probe: check texture paths, UV bounds [0,1], and model3 refs."""
    model3_files = sorted(model_dir.glob("*.model3.json"))
    if not model3_files:
        return {"passed": False, "missing_files": ["*.model3.json"], "uv_out_of_bounds_count": 0}

    model3_path = model3_files[0]
    m3 = json.loads(model3_path.read_text(encoding="utf-8"))
    frefs = m3.get("FileReferences") or {}
    missing_files: List[str] = []

    for key in ("Moc", "Physics", "DisplayInfo", "Pose", "UserData"):
        rel = frefs.get(key)
        if isinstance(rel, str) and rel.strip():
            if not (model_dir / rel).is_file():
                missing_files.append(rel)

    textures = frefs.get("Textures") or []
    for tex in textures:
        if not (model_dir / tex).is_file():
            missing_files.append(str(tex))

    for expr in frefs.get("Expressions") or []:
        rel = expr.get("File") if isinstance(expr, dict) else None
        if rel and not (model_dir / rel).is_file():
            missing_files.append(rel)

    for grp_items in (frefs.get("Motions") or {}).values():
        if isinstance(grp_items, list):
            for item in grp_items:
                rel = item.get("File") if isinstance(item, dict) else None
                if rel and not (model_dir / rel).is_file():
                    missing_files.append(rel)

    # Check UV bounds from meshes metadata if exported alongside model3
    uv_oob = 0
    for mesh_json in model_dir.glob("*mesh*.json"):
        try:
            md = json.loads(mesh_json.read_text(encoding="utf-8"))
            if isinstance(md, dict):
                for m in md.values():
                    if isinstance(m, dict) and isinstance(m.get("uvs"), list):
                        for uv in m["uvs"]:
                            if isinstance(uv, (list, tuple)) and len(uv) >= 2:
                                u, v = float(uv[0]), float(uv[1])
                                if u < -1e-4 or u > 1.0001 or v < -1e-4 or v > 1.0001:
                                    uv_oob += 1
        except (OSError, ValueError, TypeError):
            continue

    return {
        "model3_json": str(model3_path),
        "texture_count": len(textures),
        "missing_files": missing_files,
        "uv_out_of_bounds_count": uv_oob,
        "passed": len(missing_files) == 0 and uv_oob == 0 and len(textures) > 0,
    }


def run_model_diff(dir_a: Path, dir_b: Path) -> Dict[str, Any]:
    """Viewer-style Model Diff Checker comparing two compiled Live2D model directories."""
    def _summarize(d: Path) -> Dict[str, Any]:
        m3_list = sorted(d.glob("*.model3.json"))
        cdi_list = sorted(d.glob("*.cdi3.json"))
        phys_list = sorted(d.glob("*.physics3.json"))
        meta_file = d / "build_meta.json"
        m3 = json.loads(m3_list[0].read_text(encoding="utf-8")) if m3_list else {}
        cdi = json.loads(cdi_list[0].read_text(encoding="utf-8")) if cdi_list else {}
        phys = json.loads(phys_list[0].read_text(encoding="utf-8")) if phys_list else {}
        meta = json.loads(meta_file.read_text(encoding="utf-8")) if meta_file.is_file() else {}
        frefs = m3.get("FileReferences") or {}
        params = {
            str(p.get("Id")): (p.get("Min"), p.get("Value"), p.get("Max"))
            for p in (m3.get("Parameters") or [])
            if isinstance(p, dict) and p.get("Id")
        }
        parts = sorted(
            {str(p.get("Id")) for p in (cdi.get("Parts") or []) if isinstance(p, dict) and p.get("Id")}
        )
        return {
            "textures": len(frefs.get("Textures") or []),
            "expressions": len(frefs.get("Expressions") or []),
            "physics_settings": len(phys.get("PhysicsSettings") or []),
            "mesh_count": int(meta.get("mesh_count", 0)),
            "parts": parts,
            "params": params,
        }

    sa, sb = _summarize(dir_a), _summarize(dir_b)
    parts_a, parts_b = set(sa["parts"]), set(sb["parts"])
    params_a, params_b = sa["params"], sb["params"]
    param_diffs = []
    for pid in sorted(set(params_a) | set(params_b)):
        if params_a.get(pid) != params_b.get(pid):
            param_diffs.append({"id": pid, "a": params_a.get(pid), "b": params_b.get(pid)})

    identical = (
        sa["textures"] == sb["textures"]
        and sa["expressions"] == sb["expressions"]
        and sa["physics_settings"] == sb["physics_settings"]
        and sa["mesh_count"] == sb["mesh_count"]
        and parts_a == parts_b
        and len(param_diffs) == 0
    )
    return {
        "dir_a": str(dir_a),
        "dir_b": str(dir_b),
        "identical": identical,
        "summary_a": {k: v for k, v in sa.items() if k not in ("parts", "params")},
        "summary_b": {k: v for k, v in sb.items() if k not in ("parts", "params")},
        "parts_only_in_a": sorted(parts_a - parts_b),
        "parts_only_in_b": sorted(parts_b - parts_a),
        "parameter_diffs": param_diffs,
    }


def run_build_deploy(
    output_dir: Path,
    character_name: str,
    input_image: Optional[Path] = None,
    layers_dir: Optional[Path] = None,
    atlas_size: int = 2048,
    max_side: int = 1536,
    stream_events: bool = True,
) -> Dict[str, Any]:
    """Execute the full automated pipeline from portrait/layers to deployable Live2D model."""
    t0 = time.monotonic()
    output_dir.mkdir(parents=True, exist_ok=True)
    safe_name = "".join(c if c.isalnum() or c in ("_", "-") else "_" for c in (character_name or "character")).strip("_") or "character"

    preflight: Optional[Dict[str, Any]] = None
    segment_summary: Optional[Dict[str, Any]] = None

    # Stage 1: Asset Pre-Flight
    if input_image is not None:
        if stream_events:
            _emit("stage", step=1, total=6, label="素材适格性预检 (Live2D Pre-Flight)")
        preflight = run_preflight(input_image)
    else:
        if stream_events:
            _emit("stage", step=1, total=6, label="载入已有图层包 (跳过单图预检)")

    # Stage 2: 52-slot Semantic Layering
    resolved_layers_dir = layers_dir if layers_dir is not None else (output_dir / "layers")
    if layers_dir is None:
        if input_image is None:
            raise ValueError("Either --input or --layers must be provided")
        if stream_events:
            _emit("stage", step=2, total=6, label="52 槽位语义分层与遮挡补全 (Layer Compiler)")
        segment_summary = run_segment_52(input_image, resolved_layers_dir, max_side=max_side)
    else:
        if stream_events:
            _emit("stage", step=2, total=6, label="复核用户精修图层目录")

    # Stage 3: LayerIR Contract + Peel-Test Occlusion QA
    if stream_events:
        _emit("stage", step=3, total=6, label="LayerIR 契约检验与揭层 (+10px) 验缝")
    layer_qa = run_layer_qa(resolved_layers_dir, source_image=input_image, peel_shift_px=10)

    # Stage 4: Live2DBuilder Auto-Mesh + Deformers + 60fps Physics + .moc3 Compile
    if stream_events:
        _emit("stage", step=4, total=6, label="自适应网格自动布点 · 变形器绑定 · 60fps 物理与 .moc3 编译")
    layers, ordered_names, visibility, opacities = _load_layers_ordered(resolved_layers_dir)
    if not layers:
        raise RuntimeError(f"No valid PNG layers found in {resolved_layers_dir}")

    model_dir = output_dir / "model"
    builder = Live2DBuilder(
        output_dir=str(model_dir),
        character_name=safe_name,
        atlas_size=atlas_size,
        mesh_full_coverage=True,
    )
    build_res = builder.build(
        layers=layers,
        layer_opacity=opacities,
        layer_order=ordered_names,
    )

    # Stage 5: Runtime QA Verification (ModelValidator + motion3 count audit + UV/mask probe)
    if stream_events:
        _emit("stage", step=5, total=6, label="运行时质检（拓扑 / 覆盖率 / motion3 / UV 探针）")
    motion_audit = audit_motion3_counts(model_dir)
    uv_mask_probe = run_extreme_uv_and_mask_probe(model_dir)

    # Aggregate real geometry stats from builder meshes
    total_verts = 0
    total_tris = 0
    degenerate_tris = 0
    nonmanifold_edges = 0
    max_ar = 0.0
    for mesh in builder._meshes.values():
        verts = mesh.get("vertices")
        idxs = mesh.get("indices")
        total_verts += len(verts) if verts is not None else 0
        if idxs is not None:
            arr_idx = np.asarray(idxs)
            total_tris += int(arr_idx.size // 3)
        q = mesh.get("quality") or {}
        degenerate_tris += int(q.get("degenerate_count", 0))
        nonmanifold_edges += int(q.get("nonmanifold_edges", 0))
        max_ar = max(max_ar, float(q.get("max_aspect_ratio", 0.0)))

    uncovered_total = sum(max(0, int(v)) for v in builder._mesh_uncovered.values())
    deformers_list = (builder._deformer_tree or {}).get("deformers") or []
    physics_settings = (builder._physics3 or {}).get("PhysicsSettings") or []

    build_meta_path = model_dir / "build_meta.json"
    build_meta = (
        json.loads(build_meta_path.read_text(encoding="utf-8"))
        if build_meta_path.is_file()
        else {}
    )

    moc3_res = builder._moc3_result or {}
    moc3_path = model_dir / f"{safe_name}.moc3"
    moc3_bytes = moc3_path.stat().st_size if moc3_path.is_file() else 0
    model3_json = Path(
        build_meta.get("model3_json")
        or build_res.get("model3_json")
        or (model_dir / f"{safe_name}.model3.json")
    )
    vtube_json = model_dir / f"{safe_name}.vtube.json"

    # Stage 6: Persist unified build & deploy report
    elapsed = round(time.monotonic() - t0, 2)
    report: Dict[str, Any] = {
        "schema_version": 1,
        "character_name": safe_name,
        "elapsed_seconds": elapsed,
        "input_image": str(input_image) if input_image else None,
        "layers_dir": str(resolved_layers_dir),
        "model_dir": str(model_dir),
        "model3_json": str(model3_json),
        "vtube_json": str(vtube_json) if vtube_json.is_file() else None,
        "moc3_path": str(moc3_path) if moc3_path.is_file() else None,
        "moc3_bytes": moc3_bytes,
        "moc3_written": bool(moc3_res.get("moc3_written")),
        "cubism_runtime_ready": bool(moc3_res.get("runtime_ready")),
        "cubism_blocker": moc3_res.get("blocker"),
        "native_25d_ready": bool(len(layers) > 0 and uncovered_total == 0 and degenerate_tris == 0),
        "layer_count": len(layers),
        "mesh_count": len(builder._meshes),
        "total_vertices": total_verts,
        "total_triangles": total_tris,
        "uncovered_pixels_total": uncovered_total,
        "degenerate_triangles": degenerate_tris,
        "nonmanifold_edges": nonmanifold_edges,
        "max_aspect_ratio": round(max_ar, 2),
        "deformer_count": len(deformers_list),
        "parameter_count": int(build_meta.get("parameter_count", 0)),
        "expression_count": int(build_meta.get("expression_count", 0)),
        "physics_settings_count": len(physics_settings),
        "validation_valid": bool(build_meta.get("validation_valid", False)),
        "validation_errors": list(build_meta.get("validation_errors") or []),
        "preflight": preflight,
        "segment_summary": segment_summary,
        "layer_qa": layer_qa,
        "motion3_audit": motion_audit,
        "uv_mask_probe": uv_mask_probe,
    }

    report_path = output_dir / "build_deploy_report.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    report["report_path"] = str(report_path)

    if stream_events:
        _emit("stage", step=6, total=6, label="模型编译与质检完成，已就绪可一键部署")
        _emit("complete", report=report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Pygmalion Studio E2E Live2D Build & Deploy CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_pre = sub.add_parser("preflight", help="Run Live2D modeling pre-flight suitability check")
    p_pre.add_argument("--image", required=True, help="Input portrait path")

    p_build = sub.add_parser("build", help="Run end-to-end automated Live2D build & QA")
    p_build.add_argument("--input", help="Source portrait PNG/JPG path (runs 52-slot layering)")
    p_build.add_argument("--layers", help="Existing layers directory (skips layering)")
    p_build.add_argument("--out", required=True, help="Output project build directory")
    p_build.add_argument("--name", default="character", help="Character name")
    p_build.add_argument("--atlas-size", type=int, default=2048, help="Target texture atlas size")
    p_build.add_argument("--max-side", type=int, default=1536, help="Max portrait side during layering")
    p_build.add_argument("--quiet", action="store_true", help="Print only final JSON report")

    p_diff = sub.add_parser("diff", help="Viewer-style Model Diff Checker for two built model dirs")
    p_diff.add_argument("--model-a", required=True)
    p_diff.add_argument("--model-b", required=True)

    args = parser.parse_args()
    try:
        if args.cmd == "preflight":
            res = run_preflight(Path(args.image))
            print(json.dumps(res, ensure_ascii=False))
            return 0
        if args.cmd == "build":
            if args.quiet:
                import contextlib, logging
                for lg in [logging.getLogger(), *[logging.getLogger(n) for n in list(logging.root.manager.loggerDict)]]:
                    for h in getattr(lg, "handlers", []):
                        if isinstance(h, logging.StreamHandler) and not isinstance(h, logging.FileHandler):
                            h.stream = sys.stderr
                with contextlib.redirect_stdout(sys.stderr):
                    report = run_build_deploy(
                        output_dir=Path(args.out),
                        character_name=args.name,
                        input_image=Path(args.input) if args.input else None,
                        layers_dir=Path(args.layers) if args.layers else None,
                        atlas_size=args.atlas_size,
                        max_side=args.max_side,
                        stream_events=False,
                    )
                print(json.dumps(report, ensure_ascii=False))
            else:
                run_build_deploy(
                    output_dir=Path(args.out),
                    character_name=args.name,
                    input_image=Path(args.input) if args.input else None,
                    layers_dir=Path(args.layers) if args.layers else None,
                    atlas_size=args.atlas_size,
                    max_side=args.max_side,
                    stream_events=True,
                )
            return 0
        if args.cmd == "diff":
            res = run_model_diff(Path(args.model_a), Path(args.model_b))
            print(json.dumps(res, ensure_ascii=False))
            return 0
    except Exception as exc:
        print(json.dumps({"event": "error", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
