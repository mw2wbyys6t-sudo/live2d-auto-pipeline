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
from typing import Dict, List

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from PIL import Image
import numpy as np

from core.segment_engine.composer import LayerComposer
from core.segment_engine.self_split import SelfSplitSegmenter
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
    return any(k in low for k in HIDDEN_KEYWORDS)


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


def _ensure_transparent_foreground(img: Image.Image) -> Image.Image:
    rgba = img.convert("RGBA")
    alpha = np.asarray(rgba, dtype=np.uint8)[:, :, 3]
    if float((alpha > 250).mean()) > 0.98:
        return cutout_by_silhouette(rgba).convert("RGBA")
    return rgba


def _trim_visible_spill(img: Image.Image, output_dir: Path, entries: List[Dict]) -> int:
    """Remove amodal completion that would show outside the source silhouette.

    entries are ordered bottom→top. Pixels occluded by visible layers above are
    kept (hidden fill for head turns); exposed pixels outside the silhouette go.
    """
    import numpy as np

    src_alpha = np.asarray(img.convert("RGBA"))[:, :, 3] > 8
    covered = np.zeros_like(src_alpha)
    trimmed = 0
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
        covered |= alpha > 128
    return trimmed


def run_segment_52(image_path: Path, output_dir: Path, max_side: int = 1536) -> Dict:
    t0 = time.monotonic()
    image_path = image_path.resolve(strict=True)
    if not image_path.is_file():
        raise FileNotFoundError(f"Input image not found: {image_path}")

    output_dir.mkdir(parents=True, exist_ok=True)
    img = _ensure_transparent_foreground(Image.open(image_path))
    orig_w, orig_h = img.size
    if max(orig_w, orig_h) > max_side > 0:
        scale = max_side / float(max(orig_w, orig_h))
        new_size = (max(1, int(round(orig_w * scale))), max(1, int(round(orig_h * scale))))
        img = img.resize(new_size, Image.Resampling.LANCZOS)
    width, height = img.size

    segmenter = SelfSplitSegmenter()
    part_masks = segmenter.segment(img)

    composer = LayerComposer(device="cpu")
    composed = composer.compose(
        part_masks=part_masks,
        original_image=img,
        output_dir=str(output_dir),
        orphan_assign=True,
    )

    # Collect actual PNGs written to output_dir (truth = disk files)
    png_map: Dict[str, Path] = {}
    for p in sorted(output_dir.iterdir()):
        if p.is_file() and p.suffix.lower() == ".png" and p.name.lower() not in IGNORED_PNGS:
            png_map[p.stem] = p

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
    sorted_names = ordered_names
    layers_entries: List[Dict] = []
    hidden_parts: List[str] = []
    for name in sorted_names:
        file_path = png_map[name]
        # Ensure every layer PNG matches exact canvas dimensions
        with Image.open(file_path) as layer_im:
            if layer_im.size != (width, height):
                fixed = layer_im.convert("RGBA").resize((width, height), Image.Resampling.LANCZOS)
                fixed.save(file_path)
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

    spill_trimmed_px = _trim_visible_spill(img, output_dir, layers_entries)

    manifest = {
        "model": "self_split_52",
        "canvas": [width, height],
        "layers": layers_entries,
    }
    manifest_path = output_dir / "layers.json"
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    elapsed = round(time.monotonic() - t0, 3)
    summary = {
        "input": str(image_path),
        "original_size": [orig_w, orig_h],
        "canvas": [width, height],
        "layer_count": len(layers_entries),
        "hidden_part_count": len(hidden_parts),
        "hidden_parts": hidden_parts,
        "spill_trimmed_px": spill_trimmed_px,
        "layers_json": str(manifest_path),
        "elapsed_sec": elapsed,
        "engine": "self_split_52",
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
    args = parser.parse_args()
    try:
        summary = run_segment_52(Path(args.image), Path(args.output), max_side=args.max_side)
        print(json.dumps(summary, ensure_ascii=False))
        return 0
    except Exception as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
