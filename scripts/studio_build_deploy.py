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
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

if __name__ == "__main__":
    # Leave memory for the isolated runtime verifier on low-memory Windows
    # hosts. Respect explicit performance tuning from the calling environment.
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

import numpy as np
from PIL import Image

from live2d_builder.pipeline import Live2DBuilder
from scripts.studio_segment_52 import (
    IGNORED_PNGS, _ensure_transparent_foreground, _is_hidden_part, normalize_portrait, run_segment_52,
)


def _emit(event: str, **payload: Any) -> None:
    """Emit a single JSONL progress line when running in streaming CLI mode."""
    rec = {"event": event, **payload}
    print(json.dumps(rec, ensure_ascii=False), flush=True)


def run_preflight(image_path: Path) -> Dict[str, Any]:
    """Evaluate a portrait image's real Live2D modeling suitability before layering."""
    if not image_path.is_file():
        raise FileNotFoundError(f"Input image not found: {image_path}")

    with normalize_portrait(image_path) as im_raw:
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


def _ordered_layer_paths(layers_dir: Path) -> Tuple[Dict[str, Path], List[str], Dict[str, bool], Dict[str, float]]:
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
            if not name or name in file_map:
                raise ValueError(f"图层名称为空或重复，请先重命名：{name}")
            if fpath.resolve().parent != layers_dir.resolve() or not fpath.is_file():
                raise ValueError(f"图层文件不在当前目录或已丢失：{fname}")
            if fpath.name.lower() not in IGNORED_PNGS:
                ordered_names.append(name)
                file_map[name] = fpath
                visibility[name] = bool(entry.get("visible", True))
                opacities[name] = max(0.0, min(1.0, float(entry.get("opacity", 255)) / 255.0))

    for png in ([] if layers_json.is_file() else sorted(layers_dir.glob("*.png"))):
        if png.name.lower() in IGNORED_PNGS:
            continue
        name = png.stem
        if name not in file_map:
            ordered_names.append(name)
            file_map[name] = png
            visibility[name] = True
            opacities[name] = 1.0

    return file_map, ordered_names, visibility, opacities


def _load_layers_ordered(layers_dir: Path) -> Tuple[Dict[str, Image.Image], List[str], Dict[str, bool], Dict[str, float]]:
    file_map, ordered_names, visibility, opacities = _ordered_layer_paths(layers_dir)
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
    """Run LayerIR verification and a bidirectional occlusion seam check."""
    files, ordered_names, visibility, opacities = _ordered_layer_paths(layers_dir)
    if not files:
        return {
            "layer_count": 0,
            "visible_layer_count": 0,
            "hidden_part_count": 0,
            "coverage_ratio": 0.0,
            "recompose_psnr_db": None,
            "peel_test_shift_px": peel_shift_px,
            "peel_test_exposed_hole_ratio": 1.0,
            "peel_test_left_exposed_hole_ratio": 1.0,
            "peel_test_max_exposed_hole_ratio": 1.0,
            "peel_test_passed": False,
            "contract_passed": False,
            "issues": ["图层目录中未找到有效 PNG 图层"],
        }

    if peel_shift_px <= 0:
        raise ValueError("位移必须大于零")
    with Image.open(files[ordered_names[0]]) as first:
        w, h = first.size
    # Keep a single premultiplied canvas. The original pass held all decoded
    # layers plus several full float32 canvases and decoded every mask twice.
    composite = np.zeros((h, w, 4), dtype=np.float32)
    union_visible = np.zeros((h, w), dtype=bool)
    front = np.zeros_like(union_visible)
    support = np.zeros_like(union_visible)
    hidden_parts: List[str] = []
    visible_count = 0
    for name in ordered_names:
        if _is_hidden_part(name):
            hidden_parts.append(name)
        if not visibility[name] or opacities[name] <= 0:
            continue
        with Image.open(files[name]) as layer:
            rgba = layer.convert("RGBA")
            if rgba.size != (w, h):
                rgba = rgba.resize((w, h), Image.Resampling.LANCZOS)
        # Bound the transient float buffers by the actual part, not the canvas.
        box = rgba.getbbox()
        if box is None:
            continue
        visible_count += 1
        x0, y0, x1, y1 = box
        region = np.s_[y0:y1, x0:x1]
        part = np.asarray(rgba.crop(box), dtype=np.float32)
        a = part[:, :, 3:4] * (opacities[name] / 255.0)
        solid = a[:, :, 0] > 16 / 255
        union_visible[region] |= solid
        target = front if any(k in name.lower() for k in ("hair_front", "bang", "hair_side", "sleeve")) else support
        target[region] |= solid
        dst = composite[region]
        dst *= (1.0 - a)
        dst[:, :, :3] += part[:, :, :3] * (a / 255.0)
        dst[:, :, 3:4] += a
        del part, a, rgba
    composite[:, :, :3] /= np.maximum(composite[:, :, 3:4], 1e-6)

    # Compare recomposed visible stack against original portrait when provided
    recompose_psnr_db: Optional[float] = None
    coverage_ratio = 1.0
    reference_kind = "unavailable"
    raw_canvas_coverage = None
    stored_reference = False
    if source_image is None and (layers_dir / "layers.json").is_file():
        info = json.loads((layers_dir / "layers.json").read_text(encoding="utf8")).get("foreground")
        kind = info.get("qa_reference") if isinstance(info, dict) else None
        if kind in ("source_alpha", "estimated_input_silhouette"):
            review = layers_dir / "review" / "portrait.png"
            if not review.is_file() or review.resolve() != layers_dir.resolve() / "review" / "portrait.png":
                raise ValueError("工程的拆分参考图缺失或路径无效，请重新导出图层包")
            source_image, stored_reference, reference_kind = review, True, kind
    if source_image is not None and source_image.is_file():
        with normalize_portrait(source_image) as src_im:
            src_rgba = src_im.convert("RGBA")
            if not stored_reference:
                reference_kind = "source_alpha"
            elif src_rgba.size != (w, h):
                raise ValueError("拆分参考图的尺寸与当前画布不一致")
            elif reference_kind == "estimated_input_silhouette":
                raw_canvas_coverage = round(float(union_visible.mean()), 4)
            # An opaque JPG has no ground-truth person mask. Compare the
            # automatic stack to its input cutout, never to its own output.
            # Retain the raw canvas coverage and flag this estimated reference.
            manifest_path = layers_dir / "layers.json"
            if (not stored_reference and manifest_path.is_file()
                    and json.loads(manifest_path.read_text(encoding="utf8")).get("model") == "self_split_52"
                    and (np.asarray(src_rgba.getchannel("A")) > 250).mean() > .98):
                raw_canvas_coverage = round(float(union_visible.mean()), 4)
                src_rgba, _ = _ensure_transparent_foreground(src_rgba)
                reference_kind = "estimated_input_silhouette"
            if src_rgba.size != (w, h):
                src_rgba = src_rgba.resize((w, h), Image.Resampling.LANCZOS)
        src_arr = np.array(src_rgba, dtype=np.float32) / 255.0
        src_fg = src_arr[:, :, 3] > 0.08
        coverage_ratio = 0.0
        if src_fg.any():
            coverage_ratio = float((union_visible & src_fg).sum()) / float(src_fg.sum())
            diff = (composite[:, :, :3] - src_arr[:, :, :3])[src_fg]
            mse = float(np.mean(diff * diff))
            recompose_psnr_db = round(60.0 if mse <= 1e-9 else 10.0 * math.log10(1.0 / mse), 2)

    # Shift the union of moving occluders in each direction. Fixed support
    # can be reused without loading the original images again.
    def exposure(shift: int) -> float:
        if not front.any():
            return 0.0
        exposed = front & ~support
        if 0 < shift < w:
            exposed[:, shift:] &= ~front[:, :-shift]
        elif -w < shift < 0:
            exposed[:, :shift] &= ~front[:, -shift:]
        return float(exposed.sum()) / float(front.sum())

    peel_hole_ratio = exposure(peel_shift_px)
    left_ratio = exposure(-peel_shift_px)
    peel_test_passed = max(peel_hole_ratio, left_ratio) <= 0.12
    issues: List[str] = []
    if coverage_ratio < 0.95:
        issues.append(f"图层覆盖率偏低 ({coverage_ratio * 100:.1f}% < 95%)")
    if reference_kind == "estimated_input_silhouette":
        issues.append("原图带背景，覆盖率以自动抠出的轮廓为准，请检查人物边缘")
    if len(hidden_parts) < 2:
        issues.append("隐藏补全件偏少（建议含后发/颈部/耳等隐藏层以防转头露缝）")
    if not peel_test_passed:
        issues.append(f"揭层偏移 ±{peel_shift_px}px 检测到最多 {max(peel_hole_ratio, left_ratio) * 100:.1f}% 遮挡空洞，建议局部补全")

    return {
        "layer_count": len(ordered_names),
        "visible_layer_count": visible_count,
        "hidden_part_count": len(hidden_parts),
        "hidden_parts": hidden_parts,
        "coverage_ratio": round(coverage_ratio, 4),
        "coverage_reference": reference_kind,
        "raw_canvas_coverage": raw_canvas_coverage,
        "recompose_psnr_db": recompose_psnr_db,
        "peel_test_shift_px": peel_shift_px,
        "peel_test_exposed_hole_ratio": round(peel_hole_ratio, 4),
        "peel_test_left_exposed_hole_ratio": round(left_ratio, 4),
        "peel_test_max_exposed_hole_ratio": round(max(peel_hole_ratio, left_ratio), 4),
        "peel_test_passed": peel_test_passed,
        "contract_passed": coverage_ratio >= 0.95 and len(ordered_names) >= 4 and bool(union_visible.any()),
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


def audit_binding_coverage(path: Path) -> Dict[str, Any]:
    """Read back the exported geometry instead of inferring rig coverage from counts.

    A valid bust is still a valid model. Record articulated full-body coverage
    separately, requiring both connected chains and actual weighted vertices.
    """
    if not path.is_file():
        return {"available": False, "full_body": False, "faults": ["missing_bindings"]}
    data = json.loads(path.read_text(encoding="utf-8"))
    params = {p["id"] for p in data.get("parameters", [])}
    deformers = {d["id"]: d for d in data.get("deformers", [])}
    required = {"face": "HeadRig", "clothes_top": "BodySway"}
    for side in ("L", "R"):
        for layer, target in (
            ("arm_upper", "ArmRotation"), ("arm_lower", "ForearmRotation"),
            ("hand", "ForearmRotation"), ("thigh", "LegRotation"),
            ("calf", "LegLowerRotation"), ("boot", "LegLowerRotation"),
        ):
            required[f"{layer}_{side}"] = f"{target}_{side}"
    faults, chains = [], {}
    weighted_vertices = total_vertices = 0
    for mesh in data.get("meshes", []):
        name = mesh["id"]
        count = len(mesh.get("vertices", [])) // 2
        total_vertices += count
        skin = mesh.get("skinning") or {}
        weights = skin.get("weights", [])
        bones = len(skin.get("bone_names", []))
        valid = (count >= 3 and bones > 0 and len(weights) == count and all(
            len(row) == bones and all(math.isfinite(x) and 0 <= x <= 1 for x in row)
            and abs(sum(row) - 1) <= 1e-3 for row in weights))
        if not valid:
            faults.append({"layer": name, "reason": "vertex_weights"})
        else:
            weighted_vertices += count
        chain = []
        parent = mesh.get("deformer")
        while parent:
            if parent in chain or parent not in deformers:
                faults.append({"layer": name, "reason": "broken_chain"})
                valid = False
                break
            chain.append(parent)
            d = deformers[parent]
            axes = d.get("axes", [])
            frames = d.get("grids") or d.get("keyforms") or []
            if (not axes or any(pid not in params or len(set(keys)) < 2 for pid, keys in axes)
                    or len(frames) != math.prod(len(keys) for _, keys in axes)
                    or not any(frame != frames[0] for frame in frames[1:])):
                faults.append({"layer": name, "reason": "inactive_deformer", "deformer": parent})
                valid = False
            parent = d.get("parent")
        if not chain and not mesh.get("keyforms"):
            faults.append({"layer": name, "reason": "no_driver"})
            valid = False
        if valid:
            chains[name] = chain
    missing = [n for n, deformer in required.items()
               if deformer not in chains.get(n, [])]
    return {
        "available": True, "full_body": not missing and not faults,
        "required_limb_and_body_meshes": required,
        "missing_or_inactive": missing, "faults": faults, "chains": chains,
        "vertex_count": total_vertices, "weighted_vertex_count": weighted_vertices,
        "compiled_deformer_count": len(deformers),
    }


def _apply_foreground_review(layers: Path, audit: Dict[str, Any]) -> Dict[str, Any] | None:
    """Preserve the source framing decision on both single-image and edited builds."""
    path = layers / "layers.json"
    if not path.is_file():
        return None
    review = json.loads(path.read_text(encoding="utf-8")).get("foreground")
    if not isinstance(review, dict):
        return None
    if review.get("review_required") is True:
        # Keep the independent rig result available to half-body creators.
        audit["all_required_chains_present"] = bool(audit.get("full_body"))
        audit["full_body"] = False
        audit["source_review_required"] = True
    return review


def _checkpoint(directory: Path, step: int, label: str, layers: Path | None = None) -> None:
    """A checkpoint is written only between stages, never during PNG or atlas writes."""
    state = {"next_stage": step, "label": label, "updated": time.time(),
             "layers": str(layers.resolve()) if step >= 3 and layers else None}
    temporary = directory / "checkpoint.tmp"
    temporary.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    temporary.replace(directory / "checkpoint.json")
    received_pause = False
    started = time.monotonic()
    while True:
        try:
            control = json.loads((directory / "control.json").read_text(encoding="utf-8"))
        except FileNotFoundError:
            control = "run"
        if control == "cancel" or time.monotonic()-started > 3600:
            _emit("cancelled", step=step)
            raise InterruptedError("已停止制作，素材和完成的图层仍保留")
        if control != "pause":
            break
        if not received_pause:
            _emit("stage", step=step, total=6, label="已暂停 · " + label)
            received_pause = True
        time.sleep(0.15)
    _emit("stage", step=step, total=6, label=label)


def run_build_deploy(
    output_dir: Path,
    character_name: str,
    input_image: Optional[Path] = None,
    layers_dir: Optional[Path] = None,
    atlas_size: int = 2048,
    max_side: int = 1536,
    stream_events: bool = True,
    peel_shift_px: int = 10,
    check_motion: bool = False,
) -> Dict[str, Any]:
    """Execute the full automated pipeline from portrait/layers to deployable Live2D model."""
    if not 1 <= peel_shift_px <= 64:
        raise ValueError("揭层偏移范围为 1–64 px")
    t0 = time.monotonic()
    output_dir.mkdir(parents=True, exist_ok=True)
    safe_name = "".join(c if c.isalnum() or c in ("_", "-") else "_" for c in (character_name or "character")).strip("_") or "character"

    preflight: Optional[Dict[str, Any]] = None
    segment_summary: Optional[Dict[str, Any]] = None

    # Stage 1: Asset Pre-Flight
    if input_image is not None:
        if stream_events:
            _checkpoint(output_dir, 1, "检查素材尺寸和人物位置")
        preflight = run_preflight(input_image)
    else:
        if stream_events:
            _checkpoint(output_dir, 1, "载入已有图层包 (跳过单图预检)")

    # Stage 2: 52-slot Semantic Layering
    resolved_layers_dir = layers_dir if layers_dir is not None else (output_dir / "layers")
    if layers_dir is None:
        if input_image is None:
            raise ValueError("Either --input or --layers must be provided")
        if stream_events:
            _checkpoint(output_dir, 2, "识别部件并补全遮挡区域")
        segment_summary = run_segment_52(input_image, resolved_layers_dir, max_side=max_side)
    else:
        if stream_events:
            _checkpoint(output_dir, 2, "复核用户精修图层目录")

    # Stage 3: LayerIR Contract + Peel-Test Occlusion QA
    if stream_events:
        _checkpoint(output_dir, 3, f"图层验缝 · 偏移 {peel_shift_px} px", resolved_layers_dir)
    layer_qa = run_layer_qa(resolved_layers_dir, source_image=input_image, peel_shift_px=peel_shift_px)

    # Stage 4: Live2DBuilder Auto-Mesh + Deformers + 60fps Physics + .moc3 Compile
    if stream_events:
        _checkpoint(output_dir, 4, "按部件布点并绑定全身动作", resolved_layers_dir)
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
    # A fresh portrait must never inherit old edits from a reused output directory.
    edits = None
    if layers_dir is not None:
        from live2d_builder.studio_bindings import load_studio_bindings
        edits = load_studio_bindings(resolved_layers_dir, layers)
    build_res = builder.build(
        layers=layers,
        layer_opacity={n: opacities[n] if visibility[n] else 0.0 for n in ordered_names},
        layer_order=ordered_names,
        **({"studio_bindings": edits} if edits else {}),
    )

    # Stage 5: Runtime QA Verification (ModelValidator + motion3 count audit + UV/mask probe)
    if stream_events:
        _checkpoint(output_dir, 5, "检查部件覆盖、动作与贴图", resolved_layers_dir)
    motion_audit = audit_motion3_counts(model_dir)
    uv_mask_probe = run_extreme_uv_and_mask_probe(model_dir)
    binding_audit = audit_binding_coverage(model_dir / f"{safe_name}.bindings.json")
    foreground = _apply_foreground_review(resolved_layers_dir, binding_audit)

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
        degenerate_tris += int(q.get("degenerate", q.get("degenerate_count", 0)))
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

    unchecked = [n for n in ordered_names if builder._mesh_uncovered.get(n, -1) < 0]
    issues = []
    for n in ordered_names:
        quality = builder._meshes.get(n, {}).get("quality", {})
        faults = [k for k in ("degenerate", "nonmanifold_edges", "duplicate_triangles",
                              "invalid_weights", "uv_out_of_range") if quality.get(k, 0)]
        if n not in builder._meshes:
            faults.append("missing_mesh")
        if n in unchecked:
            faults.append("unchecked")
        if builder._mesh_uncovered.get(n, 0) > 0:
            faults.append("uncovered")
        if n in build_meta.get("unbound_mesh_layers", []):
            faults.append("unbound")
        if faults:
            issues.append({"layer": n, "faults": faults})

    live_check = None
    if check_motion:
        if not (moc3_res.get("runtime_ready") and motion_audit.get("all_valid") and uv_mask_probe.get("passed")):
            live_check = {"state": "unavailable", "reason": "model"}
        else:
            from drivers.live2d_runtime.motion_review import run_check

            def on_frame(done: int, total: int, group: str) -> None:
                if not stream_events:
                    return
                control_path = output_dir / "control.json"
                if control_path.is_file() and json.loads(control_path.read_bytes()) == "cancel":
                    _emit("cancelled", step=5)
                    raise InterruptedError("已停止动作复核，制作结果仍保留")
                clip = "舞步" if group == "dance" else "挥手"
                _emit("stage", step=5, total=6, label=f"实机复核 · {clip}  {done} / {total} 帧")

            if stream_events:
                _checkpoint(output_dir, 5, "正在启动 Cubism 动作复核", resolved_layers_dir)
            live_check = run_check(output_dir, model3_json, on_frame)
            if live_check.get("state") == "passed" and (live_check.get("envelope") or {}).get("box"):
                # Reuse the measured camera for this particular animated rig only.
                from drivers.desktop_pet.pet_session import save_motion_view
                live_check["saved_view"] = save_motion_view(model3_json, live_check)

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
        "mesh_issues": issues,
        "binding_audit": binding_audit,
        "foreground": foreground,
        **({"studio_bindings": {
            "density_scales": edits.scales,
            "root_turn_degrees": edits.rigid_turn,
            "adjusted_meshes": edits.applied,
            "keyframed_meshes": edits.animated,
        }} if edits else {}),
        "native_25d_ready": bool(layers and not issues and len(layers) == len(builder._meshes)),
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
        "motion_review": live_check,
        "layer_qa": layer_qa,
        "motion3_audit": motion_audit,
        "uv_mask_probe": uv_mask_probe,
    }

    report_path = output_dir / "build_deploy_report.json"
    report["report_path"] = str(report_path)
    report["dynamic_mesh_audit"] = build_meta.get("dynamic_mesh_audit")
    try:
        from core.segment_engine.graph_review import write_review
        paths, names, visible, alpha = _ordered_layer_paths(resolved_layers_dir)
        snapshot = [dict(name=n, file=paths[n].name, visible=visible[n], opacity=round(255*alpha[n]))
                    for n in names]
        report["character_graph"] = write_review(resolved_layers_dir,snapshot,output_dir,safe_name,report)
    except (OSError,ValueError,TypeError,IndexError,KeyError,ImportError) as exc:
        # Optional diagnostics must never discard a completed model.
        report["character_graph"] = {"state":"unavailable","reason":type(exc).__name__}
    temporary_report = report_path.with_suffix(".tmp")
    temporary_report.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary_report.replace(report_path)

    if stream_events:
        _checkpoint(output_dir, 6, "质检报告已生成，正在核对交付文件", resolved_layers_dir)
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
    p_build.add_argument("--peel-shift", type=int, default=10)
    p_build.add_argument("--check-motion", action="store_true", help="Run native dance and wave checks on the compiled model")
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
                        max_side=args.max_side, peel_shift_px=args.peel_shift, check_motion=args.check_motion,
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
                    max_side=args.max_side, peel_shift_px=args.peel_shift, check_motion=args.check_motion,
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
