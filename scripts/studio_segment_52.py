#!/usr/bin/env python3
"""Local 52-slot segmentation bridge for Pygmalion Studio (P1).

Runs the repository's local SelfSplitSegmenter + LayerComposer pipeline on a
single portrait image and emits:
  - <output>/<layer>.png (full-canvas RGBA layers with amodal completion)
  - <output>/layers.json (compatible with native/studio Segmentation::reopen)
  - <output>/summary.json (quantified report: layer count, hidden parts, timing)

Strict local-only execution: no external APIs, no eval/pickle, no third-party
weights bundled.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Dict, List, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from PIL import Image
import numpy as np

from core.segment_engine.character_graph import build_character_graph, write_character_graph
from core.segment_engine.composer import LayerComposer, finalize_layer_provenance
from core.segment_engine.self_split import SelfSplitSegmenter
from core.segment_engine.standard_hierarchy import (
    build_standard_hierarchy_and_cdi3,
    extract_standard_sublayers,
    sanitize_eye_midline,
    sanitize_mouth_bounds,
    write_commercial_runtime_pack,
    write_standard_metadata,
)
from core.utils.image_utils import cutout_by_silhouette

HIDDEN_KEYWORDS = (
    "back",
    "后发",
    "hair_back",
    "mouth_cavity",
    "口腔",
    "tongue",
    "teeth",
    "ear",
    "耳",
    "neck",
    "颈",
    "under",
    "inner",
    "hidden",
    "隐藏",
)

IGNORED_PNGS = {"preview.png", "composite_preview.png", "original.png", "transparent.png"}
DEFAULT_HIDDEN_LAYERS = set(LayerComposer.REST_INVISIBLE_PARTS) | {
    "eyelid_left",
    "eyelid_right",
    "mouth_cavity",
}


def _is_hidden_part(name: str) -> bool:
    low = name.lower()
    # "tear_left" and "headwear" are not hidden ears.
    return any(k in low for k in HIDDEN_KEYWORDS if k != "ear") or "ear" in low.split("_")


def _layer_sort_key(name: str, composed: Dict) -> tuple[int, int, str]:
    meta = composed.get(name, {}) if isinstance(composed, dict) else {}
    z_order = meta.get("z_order")
    if isinstance(z_order, (int, float)):
        return (0, int(z_order), name.lower())
    order = LayerComposer.STANDARD_LAYER_ORDER
    low = name.lower()
    for idx, key in enumerate(order):
        if low == key or low.startswith(f"{key}_"):
            return (1, idx, low)
    return (2, len(order), low)


def _remove_enclosed_bg_pockets(rgba: Image.Image) -> Tuple[Image.Image, int]:
    """Remove pure backdrop pockets trapped between hair strands, arms, and clothes."""
    import cv2

    arr = np.array(rgba.convert("RGBA"))
    h, w = arr.shape[:2]
    rgb = arr[:, :, :3].astype(np.int32)
    alpha = arr[:, :, 3]

    bg_mask = alpha <= 8
    if int(bg_mask.sum()) >= 64:
        bg_rgb = np.median(rgb[bg_mask], axis=0)
    else:
        border = np.concatenate([rgb[0, :], rgb[-1, :], rgb[:, 0], rgb[:, -1]], axis=0)
        bg_rgb = np.median(border, axis=0)

    fg = alpha > 8
    if not fg.any():
        return rgba, 0

    ys, xs = np.nonzero(fg)
    fy0, fy1 = int(ys.min()), int(ys.max())
    fx0, fx1 = int(xs.min()), int(xs.max())
    fg_h = max(1, fy1 - fy0 + 1)
    fg_w = max(1, fx1 - fx0 + 1)
    fg_cx = 0.5 * (fx0 + fx1)

    diff = np.abs(rgb - bg_rgb.reshape(1, 1, 3)).max(axis=2)
    is_bg_like = fg & (diff <= 14)

    num, labels, stats, centroids = cv2.connectedComponentsWithStats(
        is_bg_like.astype(np.uint8), connectivity=4
    )
    # A light sleeve inside a dark overcoat can be the same white as
    # the background. Preserve the lining where its neighbour is the same
    # material across a thin seam. A skin-coloured arm beside a contrasting
    # shirt does not supply this evidence.
    center = np.s_[fy0+round(.43*fg_h):fy0+round(.60*fg_h),
                   max(0,round(fg_cx-.12*fg_w)):round(fg_cx+.12*fg_w)]
    pale_torso = is_bg_like[center].size and is_bg_like[center].mean() > .32
    if pale_torso:
        interior = cv2.distanceTransform(fg.astype(np.uint8), cv2.DIST_L2, 3)
        cloth_ids = set(np.unique(labels[center])) - {0}
        cloth = np.isin(labels, list(cloth_ids))
        near_cloth = cv2.dilate(cloth.astype(np.uint8), np.ones((11,11), np.uint8)) > 0
    removed = 0
    for lbl in range(1, num):
        area = int(stats[lbl, cv2.CC_STAT_AREA])
        if area < 30 or area > int(h * w * 0.08):
            continue
        cx, cy = float(centroids[lbl][0]), float(centroids[lbl][1])
        # Protect sclera / eye highlights in central head band
        if abs(cx - fg_cx) < fg_w * 0.24 and fy0 + fg_h * 0.05 < cy < fy0 + fg_h * 0.34:
            continue
        # Protect center chest / white shirt core
        if abs(cx - fg_cx) < fg_w * 0.16 and fy0 + fg_h * 0.24 < cy < fy0 + fg_h * 0.62:
            continue

        comp_mask = labels == lbl
        if (pale_torso and fy0+.29*fg_h < cy < fy0+.64*fg_h
                and abs(cx-fg_cx) < .42*fg_w and np.median(interior[comp_mask]) > .020*fg_h
                and (comp_mask & near_cloth).sum() >= max(2, .012*area)):
            continue
        comp_rgb = rgb[comp_mask].astype(np.float32)
        mean_diff = float(np.abs(comp_rgb.mean(axis=0) - bg_rgb).max())
        std_rgb = float(comp_rgb.std())
        # Isolated slivers between a wrist and the torso can preserve the
        # matte tint. Spatial noise must be measured per channel, otherwise
        # an even, slightly warm background can be mistaken for a white sleeve.
        aspect = max(stats[lbl,2:4])/max(1,min(stats[lbl,2:4]))
        pocket = (aspect >= 1.7 and mean_diff <= 5 and
                  np.sqrt(np.mean(np.var(comp_rgb,axis=0))) <= 3.8)
        regular = mean_diff <= 6.5 and std_rgb <= 3.6
        if regular or pocket:
            dil = cv2.dilate(comp_mask.astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool)
            ring = dil & ~comp_mask & fg
            if ring.any():
                ring_diff = float(np.percentile(diff[ring], 60))
                if (regular and ring_diff >= 35.0) or (pocket and ring_diff >= 80.0):
                    alpha[comp_mask] = 0
                    removed += area

    arr[:, :, 3] = alpha
    semi = (alpha > 8) & (alpha < 245)
    if semi.any():
        a = (alpha[semi].astype(np.float32) / 255.0).reshape(-1, 1)
        fg_est = (rgb[semi].astype(np.float32) - (1.0 - a) * bg_rgb.reshape(1, 3)) / np.maximum(a, 0.22)
        arr[semi, :3] = np.clip(np.round(fg_est), 0, 255).astype(np.uint8)
    return Image.fromarray(arr, "RGBA"), removed


def _ensure_transparent_foreground(img: Image.Image, *, evidence=None) -> Tuple[Image.Image, int]:
    from core.segment_engine.scene_foreground import scene_foreground

    rgba = img.convert("RGBA")
    alpha = np.asarray(rgba, dtype=np.uint8)[:, :, 3]
    removed = 0
    if float((alpha > 250).mean()) > 0.98:
        from core.segment_engine.motion_contacts import clean_dark_backdrop

        cut = cutout_by_silhouette(rgba).convert("RGBA")
        cut, removed = _remove_enclosed_bg_pockets(cut)
        from core.segment_engine.scene_foreground import recover_matte_edges
        cut, edge_stats = recover_matte_edges(rgba, cut)
        cut, halo = clean_dark_backdrop(rgba, cut)
        cut, info = scene_foreground(rgba, cut)
        if info["method"] != "local_onnx" and edge_stats:
            info["matte"] = edge_stats
        removed = 0 if info["method"] == "local_onnx" else removed + halo
    else:
        cut, info = scene_foreground(rgba, rgba, transparent=True)
    if evidence is not None:
        evidence.update(info)
    return cut, removed


def _trim_visible_spill(img: Image.Image, output_dir: Path, entries: List[Dict]) -> Tuple[int, Dict[str, int]]:
    """Remove amodal completion that would show outside the source silhouette."""
    src_alpha = np.asarray(img.convert("RGBA"))[:, :, 3] > 8
    covered = np.zeros_like(src_alpha)
    trimmed = 0
    per_layer: Dict[str, int] = {}
    for entry in reversed(entries):
        if not entry.get("visible", True):
            continue
        path = output_dir / entry["file"]
        with Image.open(path) as im:
            arr = np.array(im.convert("RGBA"))
        alpha = arr[:, :, 3]
        spill = (alpha > 0) & ~src_alpha & ~covered
        count = int(spill.sum())
        if count:
            alpha[spill] = 0
            arr[:, :, 3] = alpha
            Image.fromarray(arr, "RGBA").save(path)
            trimmed += count
            per_layer[entry["name"]] = count
        covered |= alpha > 128
    return trimmed, per_layer


def _ensure_hair_front_split(part_masks: Dict[str, np.ndarray]) -> Dict[str, np.ndarray]:
    """Ensure hair_front exists when bangs sit in hair_back (e.g. chibi proportions)."""
    has_front = any("hair_front" in k.lower() for k in part_masks)
    face = part_masks.get("face")
    hair_back = part_masks.get("hair_back")
    if has_front or face is None or hair_back is None:
        return part_masks
    ys_f, xs_f = np.nonzero(face)
    if ys_f.size < 100:
        return part_masks
    fy0, fy1 = int(ys_f.min()), int(ys_f.max())
    fx0, fx1 = int(xs_f.min()), int(xs_f.max())
    fw, fh = max(1, fx1 - fx0), max(1, fy1 - fy0)
    h, w = hair_back.shape
    yy, xx = np.indices((h, w))
    bang_zone = (
        (yy <= fy0 + int(fh * 0.52))
        & (xx >= fx0 - int(fw * 0.28))
        & (xx <= fx1 + int(fw * 0.28))
    )
    front_mask = hair_back & bang_zone
    if int(front_mask.sum()) < 150:
        return part_masks
    out = dict(part_masks)
    out["hair_front"] = front_mask
    remaining = hair_back & ~front_mask
    if int(remaining.sum()) >= 150:
        out["hair_back"] = remaining
    return out


def run_segment_52(
    image_path: Path,
    output_dir: Path,
    max_side: int = 1536,
    *,
    mode: str = "universal",
    vlm_backend: str = "auto",
    vlm_model: str | None = None,
    vlm_url: str | None = None,
) -> Dict:
    t0 = time.monotonic()
    image_path = image_path.resolve(strict=True)
    if not image_path.is_file():
        raise FileNotFoundError(f"Input image not found: {image_path}")

    output_dir.mkdir(parents=True, exist_ok=True)
    source_img = Image.open(image_path)
    orig_w, orig_h = source_img.size
    work_source = source_img
    if max(orig_w, orig_h) > max_side > 0:
        scale = max_side / float(max(orig_w, orig_h))
        new_size = (max(1, int(round(orig_w * scale))), max(1, int(round(orig_h * scale))))
        work_source = source_img.resize(new_size, Image.Resampling.LANCZOS)

    foreground: Dict = {}
    understanding_dict: Dict | None = None
    understanding_path: Path | None = None
    universal_report: Dict | None = None
    bg_pockets_removed = 0

    if mode == "universal":
        from core.segment_engine.universal_layering import UniversalLayerSegmenter

        u_seg = UniversalLayerSegmenter(
            vlm_backend=vlm_backend,
            vlm_model=vlm_model,
            vlm_url=vlm_url,
        )
        raw_masks, understanding, cut_img, universal_report = u_seg.segment_with_understanding(work_source)
        # Preserve pocket cleanup on flat-background cutouts for crisp alpha
        if understanding.foreground.background_type == "flat_solid":
            cut_img, bg_pockets_removed = _remove_enclosed_bg_pockets(cut_img)
        img = cut_img
        width, height = img.size
        foreground = {
            "method": understanding.foreground.method,
            "background_type": understanding.foreground.background_type,
            "border_spread": understanding.foreground.border_spread,
            "clipped_edges": understanding.foreground.clipped_edges,
            "confidence": understanding.foreground.confidence,
            "review_required": understanding.foreground.confidence < 0.60,
            "reason": "; ".join(understanding.warnings) if understanding.warnings else "",
        }
        understanding_path = understanding.write_json(output_dir / "understanding.json")
        understanding_dict = {
            "backend": understanding.backend,
            "vlm_model": understanding.vlm_model,
            "vlm_grounded": understanding.vlm_grounded,
            "fallback_reason": understanding.fallback_reason,
            "art_style": understanding.style.art_style,
            "style_confidence": understanding.style.confidence,
            "framing": understanding.framing.framing,
            "lighting_mood": understanding.lighting.lighting_mood,
            "skin_type": understanding.palette.skin_type,
            "foreground_method": understanding.foreground.method,
            "background_type": understanding.foreground.background_type,
            "strategy": understanding.layering_plan.get("strategy", ""),
            "special_features": [str(s.get("kind", "")) for s in understanding.special_features],
            "audit": (universal_report or {}).get("audit", {}),
        }
        segmenter_report = (universal_report or {}).get("self_split_report") or {
            "face_source": understanding.anchors.get("source", "unknown"),
            "anchors": understanding.anchors,
        }
        from core.segment_engine.figure_fusion import fuse
        raw_masks, fusion = fuse(img, raw_masks, segmenter_report)
    else:
        img, bg_pockets_removed = _ensure_transparent_foreground(work_source, evidence=foreground)
        width, height = img.size
        segmenter = SelfSplitSegmenter()
        raw_masks = segmenter.segment(img)
        segmenter_report = segmenter.last_report or {}
        from core.segment_engine.figure_fusion import fuse
        raw_masks, fusion = fuse(img, raw_masks, segmenter_report)

    raw_masks = _ensure_hair_front_split(raw_masks)
    from core.segment_engine.scene_foreground import recover_truncated_clothing

    raw_masks = recover_truncated_clothing(raw_masks, np.asarray(img), foreground)
    raw_masks, eye_midline_clipped = sanitize_eye_midline(raw_masks)
    raw_masks, mouth_clipped = sanitize_mouth_bounds(raw_masks)
    rgba_arr = np.asarray(img.convert("RGBA"))
    part_masks, sublayer_stats = extract_standard_sublayers(raw_masks, rgba_arr)
    # Keep shadow overlays separate from composer mask partitioning so underlying
    # face/neck base skin stays completely intact for zero-hole rotation.
    shadow_masks = {}
    for s_key in ("face_shadow", "neck_shadow"):
        if s_key in part_masks:
            shadow_masks[s_key] = np.asarray(part_masks.pop(s_key), dtype=bool)

    composer = LayerComposer(device="cpu")
    composed = composer.compose(
        part_masks=part_masks,
        original_image=img,
        output_dir=str(output_dir),
        orphan_assign=True,
    )

    # Export real pixel-grounded shadow overlay layers (face_shadow / neck_shadow)
    for s_key, s_mask in shadow_masks.items():
        if int(s_mask.sum()) >= 40:
            s_rgba = np.zeros_like(rgba_arr)
            s_rgba[s_mask, :3] = rgba_arr[s_mask, :3]
            s_rgba[s_mask, 3] = np.minimum(rgba_arr[s_mask, 3], 150)
            out_png = output_dir / f"{s_key}.png"
            Image.fromarray(s_rgba, "RGBA").save(out_png)
            if isinstance(composed, dict):
                composed[s_key] = {"path": str(out_png), "visible": True, "opacity": 255}

    # Only fresh automatic layers enter ownership repair. User-edited bundles
    # bypass this entire function on rebuild; geometry is computed afterwards.
    from core.segment_engine.arm_ownership import repair as repair_arms
    from core.segment_engine.sleeve_ownership import repair as repair_sleeves

    ownership = {
        "arms": repair_arms(output_dir, rgba_arr, composed),
        "sleeves": repair_sleeves(output_dir, rgba_arr, composed),
    }

    # A second run in an existing folder must not resurrect stale PNGs,
    # particularly an old front fringe, or treat the input art as a layer.
    png_map = {name: output_dir / f"{name}.png" for name in composed
               if (output_dir / f"{name}.png").is_file()}

    if not png_map:
        raise RuntimeError("52-slot segmentation produced no layer PNGs")

    ordered_from_composer = composer.reorder_layers(composed) if isinstance(composed, dict) else []
    ordered_names: List[str] = []
    seen = set()
    for item in ordered_from_composer:
        name = item if isinstance(item, str) else item.get("name", "")
        if name in png_map and name not in seen:
            ordered_names.append(name)
            seen.add(name)
    for name in sorted(png_map.keys()):
        if name not in seen:
            ordered_names.append(name)
            seen.add(name)
    # Ensure shadows always sit directly after their base layer in final draw order
    for s_key, base_key in (("face_shadow", "face"), ("neck_shadow", "neck")):
        if s_key in ordered_names and base_key in ordered_names:
            ordered_names.remove(s_key)
            bi = ordered_names.index(base_key)
            ordered_names.insert(bi + 1, s_key)

    sorted_names = ordered_names
    layers_entries: List[Dict] = []
    hidden_parts: List[str] = []
    layer_heights: Dict[str, float] = {}
    for name in sorted_names:
        file_path = png_map[name]
        with Image.open(file_path) as layer_im:
            if layer_im.size != (width, height):
                fixed = layer_im.convert("RGBA").resize((width, height), Image.Resampling.LANCZOS)
                fixed.save(file_path)
                bbox = fixed.getbbox()
            else:
                bbox = layer_im.convert("RGBA").getbbox()
        if bbox is not None:
            layer_heights[name] = float(max(1, bbox[3] - bbox[1]))
        meta = composed.get(name, {}) if isinstance(composed, dict) else {}
        default_vis = name.lower() not in DEFAULT_HIDDEN_LAYERS
        visible = bool(meta.get("visible", default_vis)) if default_vis else False
        opacity = int(meta.get("opacity", 255))
        opacity = max(0, min(255, opacity))
        layers_entries.append(
            {
                "name": name,
                "file": file_path.name,
                "visible": visible,
                "opacity": opacity,
            }
        )
        if _is_hidden_part(name):
            hidden_parts.append(name)

    spill_trimmed_px, trimmed_by_layer = _trim_visible_spill(img, output_dir, layers_entries)
    finalize_layer_provenance(output_dir, layers_entries, rgba_arr, ownership, trimmed_by_layer)
    hierarchy, cdi3 = build_standard_hierarchy_and_cdi3(layers_entries)
    hierarchy_path, cdi3_path = write_standard_metadata(output_dir, hierarchy, cdi3)
    runtime_pack = write_commercial_runtime_pack(
        output_dir,
        layers_entries,
        layer_heights=layer_heights,
        character_name=image_path.stem or "character",
    )

    manifest = {
        "model": "universal_vlm_52" if mode == "universal" else "self_split_52",
        "foreground": foreground,
        "understanding": understanding_dict,
        "ownership": ownership,
        "fusion": fusion,
        "standard_profile": hierarchy["standard_profile"],
        "canvas": [width, height],
        "layers": layers_entries,
    }
    manifest_path = output_dir / "layers.json"
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    src_alpha = rgba_arr[:, :, 3] > 8
    graph = build_character_graph(
        canvas=(width, height),
        output_dir=output_dir,
        layer_entries=layers_entries,
        src_alpha=src_alpha,
        trimmed_by_layer=trimmed_by_layer,
    )
    graph_path = output_dir / "character_graph.json"
    write_character_graph(graph_path, graph)

    elapsed = round(time.monotonic() - t0, 3)
    face_source = str((segmenter_report or {}).get("face_source", "unknown"))
    summary = {
        "fusion": fusion,
        "input": str(image_path),
        "original_size": [orig_w, orig_h],
        "canvas": [width, height],
        "face_source": face_source,
        "foreground": foreground,
        "understanding": understanding_dict,
        "understanding_json": str(understanding_path) if understanding_path else None,
        "ownership": ownership,
        "eye_recovery": (segmenter_report or {}).get("anchors", {}).get("eye_recovery"),
        "layer_count": len(layers_entries),
        "group_count": hierarchy["group_count"],
        "parameter_group_count": len(cdi3["ParameterGroups"]),
        "parameter_count": len(cdi3["Parameters"]),
        "hidden_part_count": len(hidden_parts),
        "hidden_parts": hidden_parts,
        "bg_pockets_removed_px": bg_pockets_removed,
        "spill_trimmed_px": spill_trimmed_px,
        "eye_midline_clipped_px": eye_midline_clipped,
        "mouth_clipped_px": mouth_clipped,
        "sublayer_stats": sublayer_stats,
        "proportion_type": graph["proportion_type"],
        "layers_json": str(manifest_path),
        "hierarchy_json": str(hierarchy_path),
        "cdi3_json": str(cdi3_path),
        "character_graph_json": str(graph_path),
        "commercial_pack": runtime_pack,
        "elapsed_sec": elapsed,
        "engine": "universal_vlm_52" if mode == "universal" else "self_split_52",
    }
    (output_dir / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="Local 52-slot portrait segmentation bridge")
    parser.add_argument("--image", required=True, help="Input portrait PNG/JPG path")
    parser.add_argument("--output", required=True, help="Output directory for layers + layers.json")
    parser.add_argument("--max-side", type=int, default=1536, help="Max canvas side in pixels")
    parser.add_argument(
        "--mode",
        choices=("universal", "legacy"),
        default="universal",
        help="Segmentation mode: universal (understand-first) or legacy (direct self_split)",
    )
    parser.add_argument(
        "--vlm-backend",
        choices=("auto", "local", "ollama", "openai_compat"),
        default="auto",
        help="Visual understanding backend (auto probes local loopback Ollama VLM, else local multi-cue)",
    )
    parser.add_argument("--vlm-model", default=None, help="Optional VLM model name (e.g. qwen2.5vl:7b)")
    parser.add_argument("--vlm-url", default=None, help="Optional VLM endpoint URL")
    args = parser.parse_args()
    try:
        summary = run_segment_52(
            Path(args.image),
            Path(args.output),
            max_side=args.max_side,
            mode=args.mode,
            vlm_backend=args.vlm_backend,
            vlm_model=args.vlm_model,
            vlm_url=args.vlm_url,
        )
        print(json.dumps(summary, ensure_ascii=False))
        return 0
    except Exception as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
