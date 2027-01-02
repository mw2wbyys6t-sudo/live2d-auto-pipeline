#!/usr/bin/env python3
"""Local 52-slot segmentation bridge for Pygmalion Studio (P1).

Runs the repository's local SelfSplitSegmenter + LayerComposer pipeline on a
single portrait image and emits:
  - <output>/<layer>.png (full-canvas RGBA layers with amodal completion)
  - <output>/layers.json (compatible with native/studio Segmentation::reopen)
  - <output>/summary.json (quantified report: layer count, hidden parts, timing)

Runs offline. Professional mode uses an optional hash-pinned local checkpoint.
"""

from __future__ import annotations

import argparse
from collections import Counter
import inspect
import json
import shutil
import sys
import tempfile
import time
from pathlib import Path
from typing import Dict, List, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from PIL import Image
import numpy as np

# Select the installed runtime without constructing a model before admission.
if __name__ == "__main__":
    from core.optional_runtime import activate
    activate("diffusion")

from core.segment_engine.character_graph import build_character_graph, write_character_graph
from core.segment_engine.anime_body import MODES, refine
from core.segment_engine.inference_guard import inference_slot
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
COMPLETION_STRATEGIES = ("auto", "lama", "classical", "sd15", "sd15_materials")
DEFAULT_HIDDEN_LAYERS = set(LayerComposer.REST_INVISIBLE_PARTS) | {
    "eyelid_left",
    "eyelid_right",
    "mouth_cavity",
}

SEGMENT_MODES = (*MODES, "professional_lined", "universal")
BOUNDARY_REFINE_CLI_CHOICES = (
    "pixel", "pixel_only", "opencv", "opencv_approx", "clipper", "clipper_hybrid",
)


def _normalize_boundary_refine(value: str) -> str:
    from core.segment_engine.hybrid_vector import normalize_boundary_method
    return normalize_boundary_method(value)


def _export_layered_psd(output_dir: Path, image_stem: str, canvas, psd_path=None) -> Dict:
    """Export published layer PNGs to a real layered PSD via core.psd.creator."""
    manifest = json.loads((output_dir / "layers.json").read_text(encoding="utf-8"))
    entries = manifest["layers"]
    target = Path(psd_path) if psd_path is not None else (output_dir / f"{image_stem}.psd")
    if target.suffix.lower() != ".psd":
        raise ValueError(f"PSD output path must end with .psd: {target}")
    if target.resolve() == (output_dir / entries[0]["file"]).resolve():
        raise ValueError("PSD output path conflicts with layer PNG")
    layer_names = [e["name"] for e in entries]
    states = [
        {
            "name": e["name"],
            "visible": bool(e.get("visible", True)),
            "opacity": float(e.get("opacity", 255)) / 255.0,
        }
        for e in entries
    ]
    size = (int(canvas[0]), int(canvas[1])) if canvas else None
    from core.psd.creator import PSDCreator
    result = PSDCreator().create_psd(
        str(output_dir),
        output_path=str(target),
        canvas_size=size,
        ordered_names=layer_names,
        layer_states=states,
    )
    return result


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


def _completion_metadata(meta: Dict) -> Dict:
    result = {key: value for key, value in meta.items() if key.startswith("completion_")}
    result.setdefault("completion_method", None)
    result.setdefault("completion_info", None)
    if "completion_evidence" not in result:
        evidence = {
            key: meta[f"completion_{key}"]
            for key in ("content_score", "boundary_score", "hole_pixels", "support_score",
                        "texture_score", "semantic_flags")
            if meta.get(f"completion_{key}") is not None
        }
        if evidence and result["completion_method"] is not None:
            evidence["method"] = result["completion_method"]
        result["completion_evidence"] = evidence or None
    result["completed"] = bool(meta.get("completed", False))
    result["completed_pixels"] = int(meta.get("completed_pixels", 0))
    for key in ("synthesized", "status", "provenance", "split_limited", "split_warnings"):
        if key in meta:
            result[key] = meta[key]
    info = result["completion_info"] if isinstance(result["completion_info"], dict) else {}
    evidence = result["completion_evidence"] if isinstance(result["completion_evidence"], dict) else {}
    result["review_required"] = bool(
        meta.get("review_required") or info.get("review_required") or evidence.get("review_required")
        or result["completed"] or meta.get("synthesized") or meta.get("completion_rejected")
        or meta.get("split_limited") or evidence.get("semantic_flags")
        or meta.get("status") == "manual_required"
    )
    return result


def _completion_summary(entries: List[Dict], requested: str) -> Dict:
    methods = Counter(
        entry["completion_method"] for entry in entries
        if isinstance(entry.get("completion_method"), str) and entry["completion_method"]
    )
    generated = sum(
        bool(entry.get("completed")) and (
            entry.get("completion_method") == "sd15_inpaint"
            or (entry.get("completion_info") or {}).get("is_generative") is True
        )
        for entry in entries
    )
    return {
        "completion_strategy_requested": requested,
        "completion_method_counts": dict(sorted(methods.items())),
        "generated_part_count": generated,
        "review_required": any(entry.get("review_required", False) for entry in entries),
    }


def run_segment_52(image_path: Path, output_dir: Path, max_side: int = 1536,
                   mode: str = "auto", completion: str = "auto") -> Dict:
    if completion not in COMPLETION_STRATEGIES:
        raise ValueError(f"Unknown completion strategy: {completion}")
def normalize_portrait(path: Path, *, evidence=None, artwork=None) -> Image.Image:
    """Decode once in display orientation and keep alpha separate during ICC conversion."""
    import io
    from PIL import ImageOps
    report = evidence if evidence is not None else {}
    if artwork is not None or Path(path).suffix.lower() == ".svg":
        from core.segment_engine.svg_source import Artwork
        from core.segment_engine.svg_source import visible_artwork
        artwork = artwork or Artwork.read(path)
        report.update(format="SVG", mode="RGBA", source_size=list(artwork.size),
                      orientation=1, profile="sRGB")
        return visible_artwork(artwork)
    with Image.open(path) as original:
        w, h = original.size
        if max(w, h) > 8192 or w*h > 8192**2:
            raise ValueError("图片长边超过 8192 像素，请先缩小原画。")
        report.update(format=original.format, mode=original.mode, source_size=[w, h],
                      orientation=int(original.getexif().get(274, 1) or 1))
        image = ImageOps.exif_transpose(original)
        icc = image.info.get("icc_profile")
        if icc and len(icc) <= 4*1024*1024:
            try:
                from PIL import ImageCms
                src = ImageCms.ImageCmsProfile(io.BytesIO(icc))
                alpha = image.convert("RGBA").getchannel("A")
                rgb = ImageCms.profileToProfile(image if image.mode in ("CMYK", "LAB", "L")
                                                else image.convert("RGB"), src,
                                                ImageCms.createProfile("sRGB"), outputMode="RGB")
                rgb.putalpha(alpha)
                report["profile"] = "sRGB"
                return rgb
            except (ImportError, OSError, ValueError, TypeError, RuntimeError):
                report["profile"] = "unreadable"
            except Exception as exc:
                if type(exc).__name__ != "PyCMSError":
                    raise
                report["profile"] = "unreadable"
        elif icc:
            report["profile"] = "oversized"
        else:
            report["profile"] = "assumed_sRGB"
        return image.convert("RGBA")


def run_segment_52(image_path: Path, output_dir: Path, max_side: int = 1536,
                   mode: str = "auto", completion: str = "auto", *, guide_dir=None,
                   records=None, detail="high", depth_map=None,
                   vlm_backend="auto", vlm_model=None, vlm_url=None,
                   boundary_refine=None, export_psd: bool = False, psd_path=None) -> Dict:
    if mode == "legacy":
        mode = "auto"
    if mode not in SEGMENT_MODES:
        raise ValueError(f"Unknown segmentation mode: {mode}")
    if completion not in COMPLETION_STRATEGIES:
        raise ValueError(f"Unknown completion strategy: {completion}")
    br_canon = _normalize_boundary_refine(boundary_refine) if boundary_refine is not None else None
    image_path = Path(image_path)
    output_dir = Path(output_dir)
    # 准入与内存门禁先于解码和产物写入；失败时原子回滚，不污染已有图层。
    with inference_slot():
        output_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=output_dir, prefix=".studio-attempt-") as tmp:
            stage = Path(tmp)
            extra: Dict = {}
            if guide_dir is not None:
                extra["guide_dir"] = guide_dir
            if detail != "high":
                extra["detail"] = detail
            if depth_map is not None:
                extra["depth_map"] = depth_map
            if mode == "universal":
                extra.update(vlm_backend=vlm_backend, vlm_model=vlm_model, vlm_url=vlm_url)
            if br_canon is not None:
                extra["boundary_refine"] = br_canon
            summary = _build_layers(image_path, stage, max_side, mode, completion, **extra)
            for fields in (summary, summary.get("commercial_pack", {})):
                for key, value in list(fields.items()):
                    if isinstance(value, str) and value.startswith(str(stage)):
                        fields[key] = str(output_dir / Path(value).relative_to(stage))
            (stage / "summary.json").write_text(
                json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
            _publish_layers(stage, output_dir, image_path.resolve())
        if export_psd:
            psd_res = _export_layered_psd(output_dir, image_path.stem, summary.get("canvas"), psd_path)
            summary["psd_export"] = psd_res
            summary["psd_path"] = psd_res.get("psd_path") if psd_res.get("success") else None
            (output_dir / "summary.json").write_text(
                json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
        if records is not None:
            entries = json.loads((output_dir / "layers.json").read_text(encoding="utf-8"))["layers"]
            prov_path = output_dir / "layer_provenance.json"
            ledger = (json.loads(prov_path.read_text(encoding="utf-8"))["layers"]
                      if prov_path.is_file() else {})
            for index, entry in enumerate(entries):
                key = entry["name"]
                saved = ledger.get(key, {})
                with Image.open(output_dir / entry["file"]) as raster:
                    rgba = raster.convert("RGBA")
                    bbox = list(rgba.getchannel("A").getbbox() or (0, 0, 0, 0))
                    pixels = int((np.asarray(rgba)[..., 3] > 0).sum())
                px_ev = saved.get("pixel_evidence", {})
                fill_px = int(px_ev.get("fill_pixels", entry.get("completed_pixels", 0) if isinstance(entry, dict) else 0))
                records.append({
                    **entry, "path": str(output_dir / entry["file"]),
                    "index": index, "part_name": key, "part_name_en": key, "label": index,
                    "size": (rgba.size[0], rgba.size[1]),
                    "pixel_count": int(saved.get("pixel_count", pixels)), "bbox": saved.get("bbox", bbox),
                    "color": (110, 140, 180),
                    "rest_opacity": float(entry["opacity"] / 255) if entry["visible"] else 0.,
                    "amodal_completed": bool(fill_px),
                    "status": entry.get("status") or "derived",
                    "provenance": entry.get("provenance") or "color_heuristic",
                    "source_mask": key,
                })
    return summary


def _publish_layers(stage: Path, output: Path, image_path: Path) -> None:
    """Preserve prior files on failed publication and install the success markers last."""
    order = {"layers.json": 1, "summary.json": 2}
    files = sorted((f.relative_to(stage) for f in stage.rglob("*") if f.is_file()),
                   key=lambda rel: (order.get(rel.as_posix(), 0), rel.as_posix()))
    if not {"layers.json", "summary.json"} <= {p.as_posix() for p in files}:
        raise ValueError("分层输出不完整，未发布")
    root = output.resolve()
    for rel in files:
        destination = output / rel
        if (not destination.resolve().is_relative_to(root) or destination.is_symlink()
                or (destination.exists() and not destination.is_file())
                or destination.resolve() == image_path):
            raise ValueError(f"输出与原始文件或目录冲突，已保留现有内容 {rel}")
    # Rollback data is a sibling of the attempt, so it is retained if a
    # locked destination prevents restoring an earlier file on Windows.
    backup = Path(tempfile.mkdtemp(dir=output, prefix=".studio-rollback-"))
    installed, replaced, created_dirs = [], [], []
    try:
        for rel in files:
            dest = output / rel
            parent = dest.parent
            missing_parents = []
            while parent != output and not parent.exists():
                missing_parents.append(parent)
                parent = parent.parent
            dest.parent.mkdir(exist_ok=True, parents=True)
            created_dirs.extend(reversed(missing_parents))
            if dest.exists():
                saved = backup / rel
                saved.parent.mkdir(exist_ok=True, parents=True)
                dest.replace(saved)
                replaced.append(rel)
            (stage / rel).replace(dest)
            installed.append(rel)
    except BaseException:
        try:
            for rel in reversed(installed):
                (output / rel).replace(stage / rel)
            for rel in reversed(replaced):
                (backup / rel).replace(output / rel)
            for directory in sorted(set(created_dirs), key=lambda p: len(p.parts), reverse=True):
                try:
                    directory.rmdir()
                except OSError:
                    pass
        except OSError as exc:
            raise RuntimeError(f"无法恢复全部原文件，请保留备份目录 {backup}") from exc
        shutil.rmtree(backup)
        raise
    shutil.rmtree(backup)


def _add_lining(stage: Path, entries: list, width: int, height: int, heights: dict):
    """Finish the garment pass before creating any downstream hierarchy/graph."""
    from scripts.studio_cloth_lining import build
    source = stage / "layers.json"
    source.write_text(json.dumps({"canvas": [width, height], "layers": entries},
                                 ensure_ascii=False), encoding="utf-8")
    with tempfile.TemporaryDirectory(dir=stage.parent, prefix=".lining-work-") as work:
        try:
            path = build(source, Path(work)/"result")
        except ValueError as error:
            raise ValueError(f"动作防露缝未执行：{error}。可改选「精细 · AI 部件」。") from error
        updated = json.loads(path.read_text(encoding="utf-8"))
        for entry in updated["layers"]:
            raster = path.parent / entry["file"]
            with Image.open(raster) as image:
                bbox = image.convert("RGBA").getchannel("A").getbbox()
                if bbox:
                    heights[entry["name"]] = float(bbox[3]-bbox[1])
            raster.replace(stage / entry["file"])
        entries[:] = updated["layers"]
        info = updated["completion_lining"]
    provenance = stage / "layer_provenance.json"
    if provenance.exists():
        data = json.loads(provenance.read_text(encoding="utf-8"))
        data["completion_lining"] = info
        data["pre_lining_geometry"] = True
        provenance.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return info


def _build_layers(image_path: Path, output_dir: Path, max_side: int,
                  mode: str, completion: str, *, guide_dir=None,
                  detail: str = "high", depth_map=None,
                  vlm_backend: str = "auto", vlm_model=None, vlm_url=None,
                  boundary_refine: str = "pixel") -> Dict:
    t0 = time.monotonic()
    image_path = Path(image_path).resolve(strict=True)
    if not image_path.is_file():
        raise FileNotFoundError(f"Input image not found: {image_path}")
    output_dir.mkdir(parents=True, exist_ok=True)
    foreground = {}
    input_info = {}
    from core.segment_engine import vector_scan
    from core.segment_engine.svg_source import Artwork
    artwork = Artwork.read(image_path) if image_path.suffix.lower() == ".svg" else None
    if artwork is None and image_path.suffix.lower() == ".png":
        from core.segment_engine.svg_source import embedded
        with Image.open(image_path) as candidate:
            if candidate.info.get("PygmalionSVG"):
                artwork = embedded(candidate)
    normalized = normalize_portrait(image_path, evidence=input_info, artwork=artwork)
    if not normalized.getchannel("A").getbbox():
        raise ValueError("原画完全透明，请选择一张可见的人物图片。")
    foreground["input"] = input_info
    if input_info["profile"] in {"unreadable", "oversized"}:
        foreground["review_required"] = True
        foreground["reason"] = (foreground.get("reason", "") + "色彩配置无法转换，请核对原画颜色。")
    orig_w, orig_h = normalized.size
    if mode == "fast":
        max_side = min(max_side, 768) if max_side > 0 else 768
    work_source = normalized
    if max(orig_w, orig_h) > max_side > 0:
        scale = max_side / float(max(orig_w, orig_h))
        new_size = (max(1, int(round(orig_w * scale))), max(1, int(round(orig_h * scale))))
        work_source = normalized.resize(new_size, Image.Resampling.LANCZOS)
    del normalized

    understanding_dict = None
    understanding_path = None
    if mode == "universal":
        from core.segment_engine.universal_layering import UniversalLayerSegmenter
        u_seg = UniversalLayerSegmenter(
            vlm_backend=vlm_backend, vlm_model=vlm_model, vlm_url=vlm_url,
        )
        raw_masks, understanding, cut_img, universal_report = u_seg.segment_with_understanding(work_source)
        img, bg_pockets_removed = cut_img.convert("RGBA"), 0
        if understanding.foreground.background_type == "flat_solid":
            img, bg_pockets_removed = _remove_enclosed_bg_pockets(img)
        foreground = {
            "method": understanding.foreground.method,
            "background_type": understanding.foreground.background_type,
            "border_spread": understanding.foreground.border_spread,
            "clipped_edges": understanding.foreground.clipped_edges,
            "confidence": understanding.foreground.confidence,
            "review_required": understanding.foreground.confidence < 0.60,
            "reason": "; ".join(understanding.warnings) if understanding.warnings else "",
            "input": input_info,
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
            "special_features": [str(x.get("kind", "")) for x in understanding.special_features],
            "audit": (universal_report or {}).get("audit", {}),
        }
        segmenter_report = ((universal_report or {}).get("self_split_report") or {
            "face_source": understanding.anchors.get("source", "unknown"),
            "anchors": understanding.anchors,
        })
        segmenter = None
        base = dict(raw_masks)
        parsing = dict(segmenter_report) if isinstance(segmenter_report, dict) else {}
        parsing["engine"] = "universal_vlm_52"
        parsing["requested_mode"] = "universal"
        parsing["universal"] = understanding_dict
    else:
        fg_kwargs = {}
        try:
            params = inspect.signature(_ensure_transparent_foreground).parameters.values()
            if any(p.name == "evidence" or p.kind is inspect.Parameter.VAR_KEYWORD for p in params):
                fg_kwargs["evidence"] = foreground
        except (TypeError, ValueError):
            pass
        img, bg_pockets_removed = _ensure_transparent_foreground(work_source, **fg_kwargs)
        foreground["input"] = input_info
        segmenter = SelfSplitSegmenter()
        base = segmenter.segment(img)
        rgba_arr_tmp = np.asarray(img.convert("RGBA"))
        raw_masks, parsing = refine(rgba_arr_tmp, base, "professional" if mode == "professional_lined" else mode)
        segmenter_report = getattr(segmenter, "last_report", None) or {}

    width, height = img.size
    rgba_arr = np.asarray(img.convert("RGBA"))
    lined = mode == "professional_lined"
    from core.segment_engine.figure_fusion import fuse
    from core.segment_engine.scene_foreground import recover_truncated_clothing
    raw_masks, fusion = fuse(img, raw_masks, segmenter_report)
    raw_masks = _ensure_hair_front_split(raw_masks)
    if raw_masks and "clipped_edges" in foreground:
        raw_masks = recover_truncated_clothing(raw_masks, rgba_arr, foreground)
    if raw_masks or base:
        raw_masks, scan, hidden = vector_scan.combine(rgba_arr, raw_masks, base,
                                                     art=artwork, custom=guide_dir)
    else:
        scan, hidden = {"skipped": "no_proposal"}, []
    fusion["vector"] = foreground["vector"] = scan
    if scan.get("svg", {}).get("limited"):
        foreground["review_required"] = True
        foreground["reason"] = (foreground.get("reason", "") + "SVG 绘制层次过多，已使用合成画面扫描，请核对部件。")
    raw_masks, eye_midline_clipped = sanitize_eye_midline(raw_masks)
    raw_masks, mouth_clipped = sanitize_mouth_bounds(raw_masks)
    part_masks, sublayer_stats = extract_standard_sublayers(raw_masks, rgba_arr)
    # Separate visible brow pixels before the composer derives sclera, lashes
    # and the closed-eye shapes. A partial or ambiguous pair stays untouched.
    brow_report = None
    joint_report = None
    if mode in ("professional", "professional_lined"):
        from core.segment_engine.brow_recovery import recover_brow_masks
        from core.segment_engine.cartoon_joints import recover_cartoon_joints
        from core.segment_engine.crossed_joints import recover_crossed_joints
        part_masks, brow_report = recover_brow_masks(part_masks, rgba_arr)
        if brow_report:
            parsing = {**parsing, "brow_recovery": brow_report}
            if "face_shadow" in part_masks:
                sublayer_stats["face_shadow_px"] = int(part_masks["face_shadow"].sum())
        part_masks, joint_report = recover_cartoon_joints(part_masks, rgba_arr)
        if not joint_report:
            part_masks, joint_report = recover_crossed_joints(part_masks, rgba_arr)
        if joint_report:
            parsing = {**parsing, "joint_recovery": joint_report}
    # Keep shadow overlays separate from composer mask partitioning so underlying
    # face/neck base skin stays completely intact for zero-hole rotation.
    shadow_masks = {}
    for s_key in ("face_shadow", "neck_shadow"):
        if s_key in part_masks:
            shadow_masks[s_key] = np.asarray(part_masks.pop(s_key), dtype=bool)

    # Optional pixel + vector hybrid boundary refinement on part ownership masks BEFORE
    # LayerComposer cuts RGBA from the source image and runs amodal completion. Vector
    # geometry never writes colors; default "pixel" leaves legacy masks untouched.
    br_canon = _normalize_boundary_refine(boundary_refine)
    boundary_info: Dict = {"mode": br_canon, "applied": False}
    if br_canon != "pixel" and part_masks:
        from core.segment_engine.hybrid_vector import parts_to_svg, refine_layer_masks_hybrid
        std_order = list(getattr(LayerComposer, "STANDARD_LAYER_ORDER", ()))
        draw_order = [n for n in std_order if n in part_masks] + [
            n for n in part_masks if n not in std_order
        ]
        part_masks, refine_rep = refine_layer_masks_hybrid(
            rgba_arr, part_masks, method=br_canon, simplify_epsilon=0.9,
            arbitrate=True, layer_order=draw_order, protect_small_area=1200,
            return_soft=False,
        )
        boundary_info = {"mode": br_canon, "applied": True, **refine_rep}
        try:
            review_dir = output_dir / "review"
            review_dir.mkdir(exist_ok=True)
            (review_dir / "contours_hybrid.svg").write_text(
                parts_to_svg(part_masks, method=br_canon, simplify_epsilon=0.9, max_error=1.2),
                encoding="utf-8",
            )
            boundary_info["svg_outline"] = "review/contours_hybrid.svg"
        except Exception as exc:
            boundary_info["svg_outline_error"] = str(exc)
        parsing = {**parsing, "boundary_refine": boundary_info}

    composer = LayerComposer(device="cpu")
    composed = composer.compose(
        part_masks=part_masks,
        original_image=img,
        output_dir=str(output_dir),
        depth_map=depth_map,
        portrait_info=({"detail": "basic"} if mode == "fast"
                       else {"detail": detail} if detail != "high" else None),
        orphan_assign=True,
        completion_strategy=completion,
        **({"recovered_brows": brow_report} if brow_report else {}),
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
        if (brow_report and name in brow_report["parts"]) or (
            joint_report and name in joint_report["parts"]
        ):
            meta = {**meta, "review_required": True}
        default_vis = name.lower() not in DEFAULT_HIDDEN_LAYERS
        visible = bool(meta.get("visible", default_vis)) if default_vis else False
        opacity = int(meta.get("opacity", 255))
        opacity = max(0, min(255, opacity))
        fit_mouth = (name == "mouth_cavity" and not visible and meta.get("synthesized") is True
                     and meta.get("provenance") == "synthesized" and "mouth" in png_map)
        layers_entries.append(
            {
                "name": name,
                "file": file_path.name,
                "visible": visible,
                "opacity": opacity,
                **_completion_metadata(meta),
                **({"mouth_fit": "jaw_v1"} if fit_mouth else {}),
            }
        )
        if _is_hidden_part(name):
            hidden_parts.append(name)

    spill_trimmed_px, trimmed_by_layer = _trim_visible_spill(img, output_dir, layers_entries)
    if lined:
        lining = _add_lining(output_dir, layers_entries, width, height, layer_heights)
        parsing = {**parsing, "requested_mode": mode, "base_mode": "professional",
                   "completion_lining": lining}
    from core.segment_engine.motion_support import repair as complete_for_motion
    vector_fills = vector_scan.restore_underpaint(output_dir, layers_entries, hidden)
    scan["restored_px"] = {k: sum(int(right-left) for _, left, right in runs)
                           for k, runs in vector_fills.items()}
    del hidden
    support, fills = complete_for_motion(output_dir, layers_entries, rgba_arr)
    ownership["motion_support"] = support
    if (output_dir / "layer_provenance.json").is_file():
        finalize_layer_provenance(output_dir, layers_entries, rgba_arr, ownership, trimmed_by_layer,
                                  motion_fills=fills, vector_fills=vector_fills)
    hierarchy, cdi3 = build_standard_hierarchy_and_cdi3(layers_entries)
    hierarchy_path, cdi3_path = write_standard_metadata(output_dir, hierarchy, cdi3)
    runtime_pack = write_commercial_runtime_pack(
        output_dir,
        layers_entries,
        layer_heights=layer_heights,
        character_name=image_path.stem or "character",
    )

    completion_summary = _completion_summary(layers_entries, completion)
    if lined:
        completion_summary.update(completion_lining=lining, review_required=True)
    # The inspection reference is the pre-split foreground. It must not be
    # reconstructed by overlaying editable layers (including hidden layers).
    review_dir = output_dir / "review"
    review_dir.mkdir(exist_ok=True)
    if review_dir.resolve().parent != output_dir.resolve():
        raise ValueError("检查参考目录不属于当前工程")
    reference = review_dir / "portrait.png"
    if reference.is_symlink() or reference.resolve().parent != review_dir.resolve():
        raise ValueError("检查参考图片路径无效")
    img.save(reference)
    scan["outlines"] = vector_scan.outline_svg(output_dir, layers_entries)
    foreground["qa_reference"] = ("source_alpha" if foreground.get("method") == "source_alpha"
                                  else "estimated_input_silhouette")
    manifest = {
        "model": parsing.get("engine", "self_split_52"),
        "parsing": parsing,
        "understanding": understanding_dict,
        "foreground": foreground,
        "ownership": ownership,
        "fusion": fusion,
        "standard_profile": hierarchy["standard_profile"],
        "canvas": [width, height],
        "layers": layers_entries,
        **completion_summary,
    }
    manifest_path = output_dir / "layers.json"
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
    # Persist compact facts, never absolute user paths or model credentials.
    # They describe the split at creation time, not any subsequent manual edits.
    foreground["split_parts"] = {
        p["semantic_id"]: {k: p["provenance"][k] for k in (
            "pixel_count", "original_px", "amodal_px", "derived_px", "verified",
            "trimmed_spill_px", "method") if k in p.get("provenance", {})}
        for p in graph.get("parts", []) if p.get("semantic_id")
    }
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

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
        "engine": parsing.get("engine", "self_split_52"),
        "parsing": parsing,
        "boundary_refine": boundary_info,
        **completion_summary,
    }
    return summary


def layer_result(source, output, *, detail="high", depth_map=None):
    """Adapter for PSD jobs and the loopback service. Preserve canvas dimensions."""
    records = []
    facts = run_segment_52(Path(source), Path(output), max_side=0, records=records,
                          detail=detail, depth_map=depth_map)
    parsing = facts["fusion"]
    method = ("portrait_schp_hybrid" if (parsing.get("torso_parser") not in (None,"rules","unknown")
                                      and parsing.get("method") != "edge_components")
              else "self_split_fg_gated" if facts["foreground"]["method"] == "local_onnx"
              else "self_split_color")
    return {"success": bool(records), "layers": records, "method": method,
            "layer_count": len(records), "output_dir": str(output),
            "preview_path": str(Path(output)/"review"/"portrait.png"),
            "postprocess": {"parsing": parsing, "foreground": facts["foreground"]}}


def main() -> int:
    parser = argparse.ArgumentParser(description="Local 52-slot portrait segmentation bridge")
    parser.add_argument("--image", required=True, help="Input portrait PNG/JPG/WebP/SVG path")
    parser.add_argument("--guide-dir", type=Path, help="Optional registered decoder owner map")
    parser.add_argument("--output", required=True, help="Output directory for layers + layers.json")
    parser.add_argument("--max-side", type=int, default=1536, help="Max canvas side in pixels")
    parser.add_argument("--mode", choices=(*SEGMENT_MODES, "legacy"), default="auto",
                        help="auto/fast/standard/professional/professional_lined or universal (visual-understanding guided)")
    parser.add_argument("--completion", choices=COMPLETION_STRATEGIES, default="auto",
                        help="Occluded-region completion strategy")
    parser.add_argument("--vlm-backend", choices=("auto", "local", "ollama", "openai_compat"), default="auto")
    parser.add_argument("--vlm-model", default=None)
    parser.add_argument("--vlm-url", default=None)
    parser.add_argument("--boundary-refine", choices=BOUNDARY_REFINE_CLI_CHOICES, default=None,
                        help="Boundary refinement before pixel cutout: pixel (legacy default), "
                             "opencv (approxPolyDP), clipper (Clipper2 hybrid with OpenCV fallback)")
    parser.add_argument("--export-psd", action="store_true",
                        help="Also export a layered PSD (psd-tools) from the published layer PNGs")
    args = parser.parse_args()
    try:
        summary = run_segment_52(Path(args.image), Path(args.output), max_side=args.max_side,
                                 mode=args.mode, completion=args.completion,
                                 **({"guide_dir": args.guide_dir} if args.guide_dir else {}),
                                 **({"vlm_backend": args.vlm_backend, "vlm_model": args.vlm_model,
                                     "vlm_url": args.vlm_url} if args.mode == "universal" else {}),
                                 **({"boundary_refine": args.boundary_refine}
                                    if args.boundary_refine is not None else {}),
                                 **({"export_psd": True} if args.export_psd else {}))
        print(json.dumps(summary, ensure_ascii=False))
        return 0
    except Exception as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
