#!/usr/bin/env python3
"""Multimodal-style Visual Understanding Engine for Universal Live2D Layering.

Performs structured "Understand First -> Plan -> Segment" visual perception
before any pixel-level part splitting runs:

1. **Optional Local / Configured Multimodal VLM Reasoner** (Ollama local vision
   models such as ``qwen2.5vl`` / ``qwen3-vl`` / ``llava`` on loopback, or an
   explicitly configured OpenAI-compatible vision endpoint). Produces semantic
   style, framing, part bounding boxes, occlusion ordering, and special-feature
   descriptions.
2. **Always-On Zero-Weight Multi-Cue Visual Analyzer** (deterministic CPU):
   - Art-style & medium classification (cel anime, painterly/impasto, watercolor,
     semi-realistic, monochrome/sketch) with adaptive edge & smoothing recipes.
   - Lighting / ambient color-cast normalization (handles sunset, cool moonlight,
     sepia watercolor, or tinted studio lighting).
   - Universal foreground extraction: source alpha -> clean border flood ->
     multi-cue LAB border-GMM + saliency + GrabCut for complex/gradient/painted
     backgrounds.
   - Framing & proportion understanding (``portrait_headshot``, ``bust_upper``,
     ``half_body``, ``chibi_full_body``, ``full_body``) via silhouette head-neck
     pinch and face-to-body ratios so bust portraits never hallucinate legs.
   - Adaptive skin & hair chromatic discovery in CIE-Lab (works on pale, tan,
     dark, fantasy-colored, or painterly skin).
   - Special/non-human feature detection (animal ears, headwear, tails, wings).

Honest provenance: every output records ``backend``, ``vlm_model``,
``vlm_grounded``, and ``fallback_reason`` so callers and audit logs always know
whether live VLM weights or the local multi-cue analyzer produced the blueprint.
"""

from __future__ import annotations

import base64
import io
import json
import math
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np
from PIL import Image

from core.logger import get_logger
from core.segment_engine import face_detect
from core.utils.image_utils import cutout_by_silhouette

log = get_logger("segment.visual_understanding")

SCHEMA_VERSION = "1.0"
DEFAULT_OLLAMA_URL = "http://127.0.0.1:11434"
VISION_MODEL_HINTS = (
    "qwen3-vl",
    "qwen2.5vl",
    "qwen2.5-vl",
    "qwen2-vl",
    "llava",
    "minicpm-v",
    "internvl",
    "llama3.2-vision",
    "gemma3",
    "moondream",
)

VLM_UNDERSTANDING_PROMPT = """Analyze this 2D character illustration for Live2D layer decomposition.
Return ONLY a valid JSON object (no markdown prose) with this exact schema:
{
  "art_style": "cel_anime|painterly|watercolor|semi_realistic|sketch_monochrome|chibi|mixed_illustration",
  "framing": "portrait_headshot|bust_upper|half_body|chibi_full_body|full_body",
  "lighting_mood": "neutral|warm|cool|high_key|low_key",
  "skin_type": "standard_light|warm_tan|deep_dark|fantasy_colored|monochrome",
  "background_type": "transparent|flat_solid|gradient_or_soft|complex_scene",
  "parts": [
    {
      "name": "face|hair_front|hair_back|eyes_left|eyes_right|eyebrows|mouth|neck|clothes_top|clothes_bottom|arms|hands|legs|footwear|animal_ears|headwear|tail|wings|accessories",
      "bbox_norm": [x0, y0, x1, y1],
      "occlusion_rank": 1,
      "material": "skin|hair|fabric|eye|metal|fur|feather|other",
      "description": "short note"
    }
  ],
  "special_features": [
    {
      "kind": "animal_ears|headwear|tail|wings|cape|prop",
      "bbox_norm": [x0, y0, x1, y1],
      "description": "short note"
    }
  ]
}
All bbox_norm values must be normalized floats in [0.0, 1.0] with x0 < x1 and y0 < y1.
"""


# ------------------------------------------------------------------ dataclasses


@dataclass
class StyleProfile:
    art_style: str = "cel_anime"
    confidence: float = 0.7
    lineart_density: float = 0.0
    texture_energy: float = 0.0
    flatness_score: float = 0.0
    saturation_mean: float = 0.0
    recommended_bilateral_sigma: float = 20.0
    recommended_bilateral_passes: int = 0
    recommended_edge_low: int = 32
    recommended_edge_high: int = 96
    recommended_use_superpixels: bool = False


@dataclass
class LightingProfile:
    lighting_mood: str = "neutral"
    color_cast_rgb: List[float] = field(default_factory=lambda: [128.0, 128.0, 128.0])
    white_balance_gains: List[float] = field(default_factory=lambda: [1.0, 1.0, 1.0])
    mean_luminance: float = 128.0
    contrast_range: float = 128.0


@dataclass
class ForegroundUnderstanding:
    method: str = "border_flood"
    background_type: str = "flat_solid"
    border_spread: float = 0.0
    foreground_ratio: float = 0.0
    dominant_component_ratio: float = 1.0
    boundary_support: float = 0.0
    clipped_edges: List[str] = field(default_factory=list)
    confidence: float = 0.8


@dataclass
class FramingProfile:
    framing: str = "full_body"
    face_height_ratio: float = 0.14
    body_to_face_ratio: float = 6.5
    has_lower_body: bool = True
    has_legs: bool = True
    has_footwear: bool = True
    mid_x: float = 0.0
    head_top_y: int = 0
    eye_y: int = 0
    chin_y: int = 0
    neck_y: int = 0
    shoulder_y: int = 0
    waist_y: int = 0
    hip_y: int = 0
    body_bbox: List[int] = field(default_factory=lambda: [0, 0, 0, 0])


@dataclass
class MaterialPalette:
    skin_type: str = "standard_light"
    skin_rgb: List[float] = field(default_factory=lambda: [235.0, 200.0, 180.0])
    skin_lab: List[float] = field(default_factory=lambda: [210.0, 140.0, 140.0])
    hair_rgb: List[float] = field(default_factory=lambda: [60.0, 50.0, 65.0])
    hair_lab: List[float] = field(default_factory=lambda: [60.0, 132.0, 122.0])
    garment_clusters_lab: List[List[float]] = field(default_factory=list)


@dataclass
class PartBlueprint:
    name: str
    category: str
    bbox: List[int]
    confidence: float
    occlusion_rank: int
    material: str
    source: str
    description: str = ""


@dataclass
class VisualUnderstanding:
    schema_version: str = SCHEMA_VERSION
    backend: str = "local_multicue_v1"
    vlm_model: str = ""
    vlm_grounded: bool = False
    fallback_reason: str = ""
    canvas: List[int] = field(default_factory=lambda: [0, 0])
    style: StyleProfile = field(default_factory=StyleProfile)
    lighting: LightingProfile = field(default_factory=LightingProfile)
    foreground: ForegroundUnderstanding = field(default_factory=ForegroundUnderstanding)
    framing: FramingProfile = field(default_factory=FramingProfile)
    palette: MaterialPalette = field(default_factory=MaterialPalette)
    anchors: Dict[str, Any] = field(default_factory=dict)
    parts: List[PartBlueprint] = field(default_factory=list)
    special_features: List[Dict[str, Any]] = field(default_factory=list)
    layering_plan: Dict[str, Any] = field(default_factory=dict)
    warnings: List[str] = field(default_factory=list)
    elapsed_sec: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    def write_json(self, path: Path) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(self.to_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return path


# ------------------------------------------------------------------ utilities


def _perimeter_spread(rgb: np.ndarray) -> float:
    border = np.concatenate(
        [rgb[0, :, :], rgb[-1, :, :], rgb[1:-1, 0, :], rgb[1:-1, -1, :]],
        axis=0,
    ).astype(np.float32)
    med = np.median(border, axis=0)
    return float(np.percentile(np.abs(border - med).max(axis=1), 90))


def _clipped_edges(fg: np.ndarray) -> List[str]:
    edges: List[str] = []
    for name, line in (
        ("top", fg[0, :]),
        ("bottom", fg[-1, :]),
        ("left", fg[:, 0]),
        ("right", fg[:, -1]),
    ):
        padded = np.r_[0, line.astype(np.uint8), 0]
        spans = np.flatnonzero(np.diff(padded)).reshape(-1, 2)
        if len(spans) and int(np.max(spans[:, 1] - spans[:, 0])) >= max(5, int(0.05 * len(line))):
            edges.append(name)
    return edges


def _rgb_to_lab_pixel(rgb_val: Sequence[float]) -> List[float]:
    arr = np.uint8([[[int(np.clip(rgb_val[0], 0, 255)),
                      int(np.clip(rgb_val[1], 0, 255)),
                      int(np.clip(rgb_val[2], 0, 255))]]])
    lab = cv2.cvtColor(arr, cv2.COLOR_RGB2LAB)[0, 0]
    return [float(lab[0]), float(lab[1]), float(lab[2])]


def _is_loopback_url(url: str) -> bool:
    try:
        parsed = urllib.parse.urlparse(url)
        host = (parsed.hostname or "").lower()
        return host in ("127.0.0.1", "localhost", "::1")
    except Exception:
        return False


def _extract_json_block(text: str) -> Optional[Dict[str, Any]]:
    raw = text.strip()
    if not raw:
        return None
    # Strip markdown code fences if present
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", raw, flags=re.DOTALL)
    if fenced:
        raw = fenced.group(1)
    else:
        start = raw.find("{")
        end = raw.rfind("}")
        if start != -1 and end > start:
            raw = raw[start : end + 1]
    try:
        obj = json.loads(raw)
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def _image_to_base64_jpeg(image: Image.Image, max_side: int = 768) -> str:
    rgb = image.convert("RGB")
    w, h = rgb.size
    if max(w, h) > max_side:
        scale = max_side / float(max(w, h))
        rgb = rgb.resize((max(1, int(w * scale)), max(1, int(h * scale))), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    rgb.save(buf, format="JPEG", quality=88)
    return base64.b64encode(buf.getvalue()).decode("ascii")


# --------------------------------------------------------- stage 1: foreground


def understand_foreground(
    image: Image.Image,
) -> Tuple[np.ndarray, Image.Image, ForegroundUnderstanding]:
    """Extract character foreground across transparent, flat, and complex scenes.

    Returns ``(fg_mask, rgba_cutout, ForegroundUnderstanding)``.
    """
    rgba = image.convert("RGBA")
    arr = np.asarray(rgba, dtype=np.uint8)
    h, w = arr.shape[:2]
    rgb = arr[:, :, :3]
    alpha = arr[:, :, 3]

    # 1. Existing genuine alpha channel
    has_trans = float((alpha < 245).mean()) > 0.02 and float((alpha > 15).mean()) > 0.02
    if has_trans:
        fg = alpha > 12
        info = _measure_fg_quality(rgb, fg, method="source_alpha", bg_type="transparent", spread=0.0)
        return fg, rgba, info

    spread = _perimeter_spread(rgb)

    # 2. Clean / near-flat background -> fast border flood + silhouette cutout
    if spread <= 24.0:
        cut = cutout_by_silhouette(rgba).convert("RGBA")
        fg = np.asarray(cut, dtype=np.uint8)[:, :, 3] > 12
        if 0.02 <= float(fg.mean()) <= 0.96:
            info = _measure_fg_quality(
                rgb, fg, method="border_flood", bg_type="flat_solid", spread=spread
            )
            return fg, cut, info

    # 3. Complex / gradient / textured / painterly background -> Multi-cue GrabCut
    fg_gc, gc_ok = _grabcut_multicue_foreground(rgb, spread)
    if gc_ok:
        cut_arr = arr.copy()
        # Soft anti-aliased edge inside the mask
        soft = cv2.GaussianBlur(fg_gc.astype(np.uint8) * 255, (3, 3), 0.65)
        cut_arr[:, :, 3] = np.where(fg_gc, np.maximum(soft, 220), np.where(soft > 48, soft, 0))
        cut_arr[~cv2.dilate(fg_gc.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool), 3] = 0
        bg_type = "gradient_or_soft" if spread <= 65.0 else "complex_scene"
        info = _measure_fg_quality(
            rgb, fg_gc, method="grabcut_multicue", bg_type=bg_type, spread=spread
        )
        return fg_gc, Image.fromarray(cut_arr, "RGBA"), info

    # 4. Safe fallback to silhouette cutout
    cut = cutout_by_silhouette(rgba).convert("RGBA")
    fg = np.asarray(cut, dtype=np.uint8)[:, :, 3] > 12
    if float(fg.mean()) < 0.02:
        fg = np.ones((h, w), dtype=bool)
        cut = rgba
    bg_type = "gradient_or_soft" if spread <= 65.0 else "complex_scene"
    info = _measure_fg_quality(
        rgb, fg, method="border_flood_fallback", bg_type=bg_type, spread=spread
    )
    info.confidence = min(info.confidence, 0.55)
    return fg, cut, info


def _grabcut_multicue_foreground(rgb: np.ndarray, spread: float) -> Tuple[np.ndarray, bool]:
    """Border-GMM + LAB saliency + center prior seeded OpenCV GrabCut."""
    h, w = rgb.shape[:2]
    max_side = 360
    scale = min(1.0, max_side / float(max(h, w)))
    sw = max(48, int(round(w * scale)))
    sh = max(48, int(round(h * scale)))
    small = cv2.resize(rgb, (sw, sh), interpolation=cv2.INTER_AREA)
    lab = cv2.cvtColor(small, cv2.COLOR_RGB2LAB).astype(np.float32)

    # Collect border ring (top, bottom, left, right strips)
    bw = max(2, int(round(min(sh, sw) * 0.03)))
    # Fit border prototypes on top/left/right only: bust and half-body portraits
    # routinely touch the bottom edge with clothing, whose colour must never be
    # learned as a background prototype.
    border_pixels = np.concatenate(
        [
            lab[:bw, :, :].reshape(-1, 3),
            lab[:, :bw, :].reshape(-1, 3),
            lab[:, -bw:, :].reshape(-1, 3),
        ],
        axis=0,
    )
    # Fit K=4 border prototypes using cv2.kmeans (deterministic seed via PP_CENTERS)
    k = min(4, max(1, len(border_pixels) // 16))
    criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 20, 1.0)
    cv2.setRNGSeed(20270101)
    _, _, centers = cv2.kmeans(
        border_pixels.astype(np.float32),
        k,
        None,
        criteria,
        3,
        cv2.KMEANS_PP_CENTERS,
    )
    # Minimum LAB distance to any border cluster
    flat_lab = lab.reshape(-1, 1, 3)
    dists = np.linalg.norm(flat_lab - centers.reshape(1, k, 3), axis=2).min(axis=1)
    dist_map = dists.reshape(sh, sw)

    # Gentle elliptical center prior (characters are rarely only in the outer 4% corners)
    yy, xx = np.mgrid[0:sh, 0:sw]
    nx = (xx / max(1.0, sw - 1.0)) - 0.5
    ny = (yy / max(1.0, sh - 1.0)) - 0.52
    center_prior = np.exp(-((nx * nx) / 0.24 + (ny * ny) / 0.34)).astype(np.float32)

    # Normalize distance map
    p95 = float(np.percentile(dist_map, 95)) + 1e-5
    sal = np.clip(dist_map / p95, 0.0, 1.5) * (0.45 + 0.55 * center_prior)

    gc_mask = np.full((sh, sw), cv2.GC_PR_BGD, dtype=np.uint8)
    # Outer border frame low-distance pixels -> definite background
    frame = np.zeros((sh, sw), dtype=bool)
    frame[:bw, :] = True
    frame[:, :bw] = True
    frame[:, -bw:] = True
    # Only mark bottom border as definite bg if it's close to border colors (bust portraits touch bottom!)
    low_d = dist_map <= max(14.0, float(np.percentile(dist_map, 28)))
    gc_mask[frame & low_d] = cv2.GC_BGD

    # High saliency -> probable foreground; peak saliency inside center -> definite foreground
    pr_fg_thresh = float(np.percentile(sal, 52))
    fg_thresh = float(np.percentile(sal, 82))
    gc_mask[sal >= pr_fg_thresh] = cv2.GC_PR_FGD
    gc_mask[(sal >= fg_thresh) & (center_prior > 0.35)] = cv2.GC_FGD

    # Ensure both FG and BG seeds exist
    if not np.any(gc_mask == cv2.GC_BGD):
        gc_mask[0:bw, 0:bw] = cv2.GC_BGD
        gc_mask[0:bw, -bw:] = cv2.GC_BGD
    if not np.any(gc_mask == cv2.GC_FGD):
        cy0, cy1 = int(sh * 0.30), int(sh * 0.70)
        cx0, cx1 = int(sw * 0.32), int(sw * 0.68)
        gc_mask[cy0:cy1, cx0:cx1] = cv2.GC_FGD

    bgd_model = np.zeros((1, 65), np.float64)
    fgd_model = np.zeros((1, 65), np.float64)
    bgr = cv2.cvtColor(small, cv2.COLOR_RGB2BGR)
    try:
        cv2.setRNGSeed(20270101)
        cv2.grabCut(bgr, gc_mask, None, bgd_model, fgd_model, 4, cv2.GC_INIT_WITH_MASK)
    except Exception as exc:
        log.warning("GrabCut failed (%s); falling back to border flood", exc)
        return np.zeros((h, w), dtype=bool), False

    fg_small = (gc_mask == cv2.GC_FGD) | (gc_mask == cv2.GC_PR_FGD)
    # Keep dominant component + large nearby fragments
    num, labels, stats, _ = cv2.connectedComponentsWithStats(fg_small.astype(np.uint8), 8)
    if num <= 1:
        return np.zeros((h, w), dtype=bool), False
    areas = stats[1:, cv2.CC_STAT_AREA]
    dom_idx = 1 + int(np.argmax(areas))
    dom_area = int(areas[dom_idx - 1])
    keep = np.zeros(num, dtype=bool)
    keep[dom_idx] = True
    for lbl in range(1, num):
        if lbl != dom_idx and int(stats[lbl, cv2.CC_STAT_AREA]) >= dom_area * 0.12:
            keep[lbl] = True
    fg_small = keep[labels]

    # Fill small enclosed interior holes
    fg_small = cv2.morphologyEx(
        fg_small.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8)
    ) > 0

    fg_ratio = float(fg_small.mean())
    if not (0.04 <= fg_ratio <= 0.94):
        return np.zeros((h, w), dtype=bool), False

    # Upsample cleanly
    fg_full = cv2.resize(
        fg_small.astype(np.uint8) * 255, (w, h), interpolation=cv2.INTER_LINEAR
    ) >= 128
    return fg_full, True


def _measure_fg_quality(
    rgb: np.ndarray,
    fg: np.ndarray,
    *,
    method: str,
    bg_type: str,
    spread: float,
) -> ForegroundUnderstanding:
    count = int(fg.sum())
    total = max(1, fg.size)
    ratio = count / float(total)
    if count == 0:
        return ForegroundUnderstanding(
            method=method,
            background_type=bg_type,
            border_spread=round(spread, 2),
            foreground_ratio=0.0,
            dominant_component_ratio=0.0,
            boundary_support=0.0,
            clipped_edges=[],
            confidence=0.0,
        )
    binary = fg.astype(np.uint8)
    num, _, stats, _ = cv2.connectedComponentsWithStats(binary, 8)
    dom_ratio = float(stats[1:, cv2.CC_STAT_AREA].max() / max(1, count)) if num > 1 else 1.0
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    grad = cv2.morphologyEx(gray, cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8))
    rim = cv2.morphologyEx(binary, cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8)) > 0
    support = float((grad[rim] >= 24).mean()) if rim.any() else 0.0
    clipped = _clipped_edges(fg)
    conf = 0.92 if method == "source_alpha" else min(0.92, 0.45 + 0.30 * dom_ratio + 0.25 * support)
    return ForegroundUnderstanding(
        method=method,
        background_type=bg_type,
        border_spread=round(spread, 2),
        foreground_ratio=round(ratio, 4),
        dominant_component_ratio=round(dom_ratio, 4),
        boundary_support=round(support, 4),
        clipped_edges=clipped,
        confidence=round(conf, 3),
    )


# --------------------------------------------------------- stage 2: style & lighting


def analyze_lighting(rgb: np.ndarray, fg: np.ndarray) -> Tuple[LightingProfile, np.ndarray]:
    """Estimate ambient color cast and return white-balanced RGB for analysis."""
    pixels = rgb[fg] if fg.any() else rgb.reshape(-1, 3)
    mean_rgb = pixels.mean(axis=0).astype(np.float64)
    lum = 0.299 * pixels[:, 0] + 0.587 * pixels[:, 1] + 0.114 * pixels[:, 2]
    mean_lum = float(lum.mean())
    p05, p95 = float(np.percentile(lum, 5)), float(np.percentile(lum, 95))
    contrast = max(1.0, p95 - p05)

    # Gentle gray-world color-cast correction (clamped to [0.80, 1.25] to avoid over-shifting)
    avg_gray = float(mean_rgb.mean())
    raw_gains = avg_gray / np.maximum(mean_rgb, 12.0)
    # Blend 55% toward neutral so stylized palettes aren't washed out
    gains = np.clip(0.45 + 0.55 * raw_gains, 0.80, 1.25)
    wb = np.clip(rgb.astype(np.float32) * gains.reshape(1, 1, 3), 0, 255).astype(np.uint8)

    r_bias = mean_rgb[0] - mean_rgb[2]
    if mean_lum >= 185.0:
        mood = "high_key"
    elif mean_lum <= 78.0:
        mood = "low_key"
    elif r_bias >= 18.0:
        mood = "warm"
    elif r_bias <= -16.0:
        mood = "cool"
    else:
        mood = "neutral"

    profile = LightingProfile(
        lighting_mood=mood,
        color_cast_rgb=[round(float(v), 1) for v in mean_rgb],
        white_balance_gains=[round(float(v), 3) for v in gains],
        mean_luminance=round(mean_lum, 1),
        contrast_range=round(contrast, 1),
    )
    return profile, wb


def analyze_art_style(rgb: np.ndarray, fg: np.ndarray) -> StyleProfile:
    """Classify art style (cel anime, painterly, watercolor, semi-realistic, sketch)
    and emit style-adaptive edge & smoothing parameters."""
    if not fg.any():
        return StyleProfile()

    h, w = rgb.shape[:2]
    scale = min(1.0, 512.0 / float(max(h, w)))
    sw = max(48, int(round(w * scale)))
    sh = max(48, int(round(h * scale)))
    small = cv2.resize(rgb, (sw, sh), interpolation=cv2.INTER_AREA)
    fg_s = cv2.resize(fg.astype(np.uint8), (sw, sh), interpolation=cv2.INTER_NEAREST) > 0
    if not fg_s.any():
        return StyleProfile()

    gray = cv2.cvtColor(small, cv2.COLOR_RGB2GRAY)
    hsv = cv2.cvtColor(small, cv2.COLOR_RGB2HSV)
    sat_mean = float(hsv[:, :, 1][fg_s].mean())

    # Edge-preserving bilateral residual measures internal brush texture vs flat cel fills
    bilat = cv2.bilateralFilter(small, 7, 45, 45)
    residual = np.abs(small.astype(np.float32) - bilat.astype(np.float32)).mean(axis=2)
    # Normalize residual by local brightness so dark oil paintings aren't misread as flat cel
    lum_s = (0.299 * small[:, :, 0] + 0.587 * small[:, :, 1] + 0.114 * small[:, :, 2]).astype(np.float32)
    norm_res = residual / np.maximum(lum_s / 140.0, 0.35)
    fg_res = norm_res[fg_s]
    texture_energy = float(np.percentile(fg_res, 75))
    flatness = float((fg_res < 3.4).mean())

    # Dark crisp lineart ridge density (exclude broad dark shadows by requiring bright surround)
    closed = cv2.morphologyEx(gray, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    dark_ridge = ((closed.astype(np.int16) - gray.astype(np.int16)) > 26) & (closed > 95)
    lineart_density = float((dark_ridge & fg_s).mean())

    # Edge sharpness: ratio of strong Canny edges to weak Canny edges
    e_strong = cv2.Canny(gray, 80, 180) > 0
    e_weak = cv2.Canny(gray, 20, 60) > 0
    edge_sharpness = float((e_strong & fg_s).sum()) / max(1.0, float((e_weak & fg_s).sum()))

    # High-key soft wash indicator for watercolor
    val_mean = float(hsv[:, :, 2][fg_s].mean())

    if sat_mean < 24.0:
        style = "sketch_monochrome"
        conf = 0.85
        bilat_sigma, bilat_passes = 28.0, 1
        edge_lo, edge_hi = 24, 72
        use_sp = False
    elif val_mean >= 180.0 and sat_mean <= 72.0 and (flatness < 0.62 or edge_sharpness < 0.48):
        style = "watercolor"
        conf = 0.84
        bilat_sigma, bilat_passes = 52.0, 2
        edge_lo, edge_hi = 18, 54
        use_sp = True
    elif flatness < 0.56 and texture_energy >= 6.8 and (lineart_density < 0.045 or val_mean < 120.0):
        style = "painterly"
        conf = 0.84
        bilat_sigma, bilat_passes = 58.0, 2
        edge_lo, edge_hi = 22, 68
        use_sp = True
    elif flatness >= 0.54 and (lineart_density >= 0.030 or edge_sharpness >= 0.42):
        style = "cel_anime"
        conf = min(0.95, 0.65 + 0.35 * flatness)
        bilat_sigma, bilat_passes = 18.0, 0
        edge_lo, edge_hi = 32, 96
        use_sp = False
    elif flatness < 0.50 and lineart_density < 0.040:
        style = "semi_realistic"
        conf = 0.78
        bilat_sigma, bilat_passes = 48.0, 2
        edge_lo, edge_hi = 20, 62
        use_sp = True
    else:
        style = "mixed_illustration"
        conf = 0.72
        bilat_sigma, bilat_passes = 36.0, 1
        edge_lo, edge_hi = 26, 78
        use_sp = flatness < 0.52

    return StyleProfile(
        art_style=style,
        confidence=round(conf, 3),
        lineart_density=round(lineart_density, 4),
        texture_energy=round(texture_energy, 2),
        flatness_score=round(flatness, 4),
        saturation_mean=round(sat_mean, 1),
        recommended_bilateral_sigma=bilat_sigma,
        recommended_bilateral_passes=bilat_passes,
        recommended_edge_low=edge_lo,
        recommended_edge_high=edge_hi,
        recommended_use_superpixels=use_sp,
    )


# ----------------------------------------- stage 3: structure, framing & skin


def _find_head_neck_pinch(fg: np.ndarray) -> Tuple[int, int, int, float]:
    """Find (y_top, neck_pinch_y, y_bottom, upper_mid_x) purely from silhouette shape."""
    rows = np.nonzero(fg.any(axis=1))[0]
    cols = np.nonzero(fg.any(axis=0))[0]
    if rows.size == 0 or cols.size == 0:
        h, w = fg.shape
        return 0, int(h * 0.28), h - 1, w / 2.0
    y_top, y_bottom = int(rows.min()), int(rows.max())
    body_h = max(1, y_bottom - y_top + 1)

    widths = fg[y_top : y_bottom + 1, :].sum(axis=1).astype(np.float32)
    # Smooth row widths
    k = max(3, int(round(body_h * 0.02)) | 1)
    widths_s = cv2.GaussianBlur(widths.reshape(-1, 1), (1, k), 0).ravel()

    # Search for local minimum (neck pinch) between 12% and 48% of silhouette height
    lo = int(body_h * 0.12)
    hi = min(body_h - 1, int(body_h * 0.48))
    if hi > lo + 4:
        # Must occur below the widest upper-head row
        head_peak_rel = int(np.argmax(widths_s[: max(lo + 1, int(body_h * 0.30))]))
        search_lo = max(lo, head_peak_rel + max(4, int(body_h * 0.04)))
        if hi > search_lo + 2:
            pinch_rel = search_lo + int(np.argmin(widths_s[search_lo:hi]))
        else:
            pinch_rel = int(body_h * 0.24)
    else:
        pinch_rel = int(body_h * 0.24)
    neck_pinch_y = y_top + pinch_rel

    # Upper silhouette center X
    upper = fg[y_top : max(y_top + 2, neck_pinch_y), :]
    ux = np.nonzero(upper)[1]
    mid_x = float(np.median(ux)) if ux.size else float((cols.min() + cols.max()) / 2.0)
    return y_top, neck_pinch_y, y_bottom, mid_x


def _adaptive_face_and_palette(
    rgb: np.ndarray,
    wb_rgb: np.ndarray,
    fg: np.ndarray,
    vlm_parts: Optional[Dict[str, Tuple[int, int, int, int]]] = None,
) -> Tuple[face_detect.FaceAnchors, MaterialPalette, float]:
    """Locate face & adaptive skin/hair LAB prototypes across any skin tone or style."""
    h, w = rgb.shape[:2]
    y_top, neck_pinch_y, y_bottom, upper_mid_x = _find_head_neck_pinch(fg)
    body_h = max(1, y_bottom - y_top + 1)
    fg_cols = np.nonzero(fg.any(axis=0))[0]
    body_w = int(fg_cols.max() - fg_cols.min() + 1) if fg_cols.size else w

    anchors: Optional[face_detect.FaceAnchors] = None
    anchor_conf = 0.6

    # 1. If VLM supplied a valid face box inside foreground, use it first
    if vlm_parts and "face" in vlm_parts:
        bx0, by0, bx1, by1 = vlm_parts["face"]
        if (bx1 - bx0) >= 12 and (by1 - by0) >= 12:
            sub_fg = fg[max(0, by0) : min(h, by1), max(0, bx0) : min(w, bx1)]
            if sub_fg.size > 0 and float(sub_fg.mean()) >= 0.35:
                anchors = face_detect.estimate_anchors_from_box((bx0, by0, bx1, by1))
                anchors = face_detect.FaceAnchors(
                    box=anchors.box,
                    right_eye=anchors.right_eye,
                    left_eye=anchors.left_eye,
                    nose=anchors.nose,
                    right_mouth=anchors.right_mouth,
                    left_mouth=anchors.left_mouth,
                    source="vlm_grounded",
                )
                anchor_conf = 0.90

    # 2. Try standard face_detect on white-balanced image (reject tiny/off-center hair hits)
    if anchors is None:
        det = face_detect.detect_face(wb_rgb, fg)
        if det is not None:
            bx0, by0, bx1, by1 = det.box
            fw_d = max(1, bx1 - bx0 + 1)
            fh_d = max(1, by1 - by0 + 1)
            fcx = 0.5 * (bx0 + bx1)
            centered = abs(fcx - upper_mid_x) <= max(body_w * 0.24, fw_d * 1.1)
            sane_size = (0.065 * body_h <= fh_d <= 0.62 * body_h) and (fw_d >= body_w * 0.12)
            if by0 <= y_top + int(body_h * 0.42) and centered and sane_size:
                anchors = det
                anchor_conf = 0.84 if "yunet" in str(det.source) else 0.74

    # 3. Silhouette head-bulge fallback (works for dark/fantasy skin, oil impasto, sketch)
    if anchors is None:
        head_h = max(24, min(int(body_h * 0.26), neck_pinch_y - y_top))
        face_y0 = y_top + int(head_h * 0.22)
        face_y1 = min(y_bottom, y_top + int(head_h * 0.92))
        if face_y1 <= face_y0 + 12:
            face_y0 = y_top + int(body_h * 0.06)
            face_y1 = y_top + int(body_h * 0.20)
        face_h = max(16, face_y1 - face_y0)
        face_w = int(face_h * 0.84)
        fx0 = max(0, int(round(upper_mid_x - face_w * 0.5)))
        fx1 = min(w - 1, int(round(upper_mid_x + face_w * 0.5)))
        anchors = face_detect.estimate_anchors_from_box((fx0, face_y0, fx1, face_y1))
        anchors = face_detect.FaceAnchors(
            box=anchors.box,
            right_eye=anchors.right_eye,
            left_eye=anchors.left_eye,
            nose=anchors.nose,
            right_mouth=anchors.right_mouth,
            left_mouth=anchors.left_mouth,
            source="silhouette_head_pinch",
        )
        anchor_conf = 0.68

    # Refine eye coordinates if VLM gave explicit eyes_left / eyes_right
    if vlm_parts:
        le = vlm_parts.get("eyes_left")
        re_ = vlm_parts.get("eyes_right")
        if le is not None and re_ is not None:
            anchors = face_detect.FaceAnchors(
                box=anchors.box,
                right_eye=((re_[0] + re_[2]) * 0.5, (re_[1] + re_[3]) * 0.5),
                left_eye=((le[0] + le[2]) * 0.5, (le[1] + le[3]) * 0.5),
                nose=anchors.nose,
                right_mouth=anchors.right_mouth,
                left_mouth=anchors.left_mouth,
                source=anchors.source,
            )

    # Learn adaptive skin & hair LAB prototypes directly from the character
    fx0, fy0, fx1, fy1 = anchors.box
    fw = max(1, fx1 - fx0)
    fh = max(1, fy1 - fy0)
    # Central cheek/lower-face patch avoids forehead bangs and dark eyes
    cx0 = max(0, fx0 + int(fw * 0.22))
    cx1 = min(w, fx1 - int(fw * 0.22))
    cy0 = max(0, fy0 + int(fh * 0.52))
    cy1 = min(h, fy1 - int(fh * 0.12))
    cheek_fg = fg[cy0:cy1, cx0:cx1]
    cheek_rgb = rgb[cy0:cy1, cx0:cx1]
    if cheek_rgb.size and (cheek_fg.size > 0):
        # Interior lower-cheek window already excludes forehead bangs and chin
        # edges. Do not hard-gate on fg: grabcut can miss dark skin on dark scenes,
        # which would leave only stray bright hair/highlight pixels in the mask.
        # Trim eye/ink/mouth dark pixels and specular highlights instead.
        pts = cheek_rgb.reshape(-1, 3)
        lums = 0.299 * pts[:, 0] + 0.587 * pts[:, 1] + 0.114 * pts[:, 2]
        lo_l, hi_l = np.percentile(lums, 24), np.percentile(lums, 90)
        mid_pts = pts[(lums >= lo_l) & (lums <= hi_l)]
        skin_rgb = np.median(mid_pts if len(mid_pts) >= 8 else pts, axis=0)
    else:
        skin_rgb = np.array([232.0, 198.0, 180.0])

    skin_lab = _rgb_to_lab_pixel(skin_rgb)
    # Classify skin type honestly
    r, g, b = float(skin_rgb[0]), float(skin_rgb[1]), float(skin_rgb[2])
    lum_s = 0.299 * r + 0.587 * g + 0.114 * b
    if abs(r - g) < 12 and abs(g - b) < 12 and abs(r - b) < 12:
        skin_type = "monochrome"
    elif (b > r + 28 and b > r * 1.22) or (g > r + 26 and g > r * 1.20):
        skin_type = "fantasy_colored"
    elif lum_s < 118.0:
        skin_type = "deep_dark"
    elif lum_s < 178.0:
        skin_type = "warm_tan"
    else:
        skin_type = "standard_light"

    # Sample hair crown above face box
    hy0 = max(y_top, fy0 - int(fh * 0.85))
    hy1 = max(hy0 + 4, fy0 + int(fh * 0.12))
    hx0 = max(0, fx0 - int(fw * 0.35))
    hx1 = min(w, fx1 + int(fw * 0.35))
    hair_fg = fg[hy0:hy1, hx0:hx1]
    hair_rgb_crop = rgb[hy0:hy1, hx0:hx1]
    if hair_fg.any():
        h_pts = hair_rgb_crop[hair_fg]
        # Exclude pixels very close to skin_rgb
        d_skin = np.linalg.norm(h_pts.astype(np.float32) - skin_rgb.reshape(1, 3), axis=1)
        non_skin = h_pts[d_skin > 22.0]
        hair_rgb = np.median(non_skin if len(non_skin) >= 16 else h_pts, axis=0)
    else:
        hair_rgb = np.array([58.0, 50.0, 64.0])
    hair_lab = _rgb_to_lab_pixel(hair_rgb)

    # Sample dominant garment color clusters below chin
    garment_clusters: List[List[float]] = []
    if fy1 + 10 < y_bottom:
        body_slice = fg[fy1 + 10 : y_bottom + 1, :]
        body_rgb = rgb[fy1 + 10 : y_bottom + 1, :]
        if body_slice.any():
            b_pts = body_rgb[body_slice]
            step = max(1, len(b_pts) // 2500)
            samp = b_pts[::step]
            samp_lab = cv2.cvtColor(samp.reshape(-1, 1, 3), cv2.COLOR_RGB2LAB).reshape(-1, 3).astype(np.float32)
            k_g = min(4, max(1, len(samp_lab) // 64))
            crit = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 15, 1.0)
            cv2.setRNGSeed(20270101)
            _, _, g_centers = cv2.kmeans(samp_lab, k_g, None, crit, 2, cv2.KMEANS_PP_CENTERS)
            garment_clusters = [[round(float(v), 1) for v in row] for row in g_centers]

    palette = MaterialPalette(
        skin_type=skin_type,
        skin_rgb=[round(float(v), 1) for v in skin_rgb],
        skin_lab=[round(float(v), 1) for v in skin_lab],
        hair_rgb=[round(float(v), 1) for v in hair_rgb],
        hair_lab=[round(float(v), 1) for v in hair_lab],
        garment_clusters_lab=garment_clusters,
    )
    return anchors, palette, anchor_conf


def analyze_framing(
    fg: np.ndarray,
    anchors: face_detect.FaceAnchors,
    fg_info: ForegroundUnderstanding,
    vlm_framing: Optional[str] = None,
) -> FramingProfile:
    """Determine framing (headshot / bust / half-body / chibi / full-body)
    and compute framing-aware anatomical bands."""
    rows = np.nonzero(fg.any(axis=1))[0]
    cols = np.nonzero(fg.any(axis=0))[0]
    h, w = fg.shape
    if rows.size == 0 or cols.size == 0:
        return FramingProfile()

    y_top, y_bottom = int(rows.min()), int(rows.max())
    x_left, x_right = int(cols.min()), int(cols.max())
    body_h = max(1, y_bottom - y_top + 1)

    fx0, fy0, fx1, fy1 = anchors.box
    face_h = max(1, fy1 - fy0 + 1)
    face_ratio = face_h / float(body_h)
    body_to_face = body_h / float(face_h)
    chin_to_bottom = max(0, y_bottom - fy1)
    chin_ratio = chin_to_bottom / float(face_h)
    bottom_clipped = ("bottom" in fg_info.clipped_edges) or (y_bottom >= int(h * 0.96))

    # Also detect soft-fade bust endings (watercolor/vignette bust where bottom is a single wide torso, not two standing feet)
    bot_band = fg[max(y_top, y_bottom - max(6, int(body_h * 0.08))) : y_bottom + 1, :]
    mid_band = fg[max(y_top, y_top + int(body_h * 0.55)) : max(y_top + 2, y_top + int(body_h * 0.72)), :]
    bot_w = float(bot_band.sum(axis=1).mean()) if bot_band.size else 0.0
    mid_w = float(mid_band.sum(axis=1).mean()) if mid_band.size else 1.0
    # A standing character (including chibi) has a center gap between feet or narrow ankles
    cx_int = int(round(0.5 * (anchors.left_eye[0] + anchors.right_eye[0])))
    gap_half = max(3, int(round((x_right - x_left) * 0.04)))
    center_bot = bot_band[:, max(0, cx_int - gap_half) : min(w, cx_int + gap_half + 1)]
    has_two_feet_gap = center_bot.size > 0 and float(center_bot.mean()) < 0.35
    wide_torso_bottom = (bot_w >= mid_w * 0.82) and (not has_two_feet_gap)

    if vlm_framing in (
        "portrait_headshot",
        "bust_upper",
        "half_body",
        "chibi_full_body",
        "full_body",
    ):
        framing = vlm_framing
    elif chin_ratio < 0.90:
        framing = "portrait_headshot"
    elif (bottom_clipped or wide_torso_bottom) and chin_ratio < 2.65:
        framing = "bust_upper"
    elif bottom_clipped and chin_ratio < 4.15:
        framing = "half_body"
    elif not bottom_clipped and (face_ratio >= 0.22 or body_to_face <= 4.35):
        framing = "chibi_full_body"
    else:
        framing = "full_body"

    has_lower = framing in ("half_body", "chibi_full_body", "full_body")
    has_legs = framing in ("chibi_full_body", "full_body")
    has_footwear = framing in ("chibi_full_body", "full_body")

    mid_x = 0.5 * (anchors.left_eye[0] + anchors.right_eye[0])
    eye_y = int(round(0.5 * (anchors.left_eye[1] + anchors.right_eye[1])))
    chin_y = int(fy1)
    neck_y = min(y_bottom, chin_y + max(4, int(round(face_h * 0.28))))
    shoulder_y = min(y_bottom, chin_y + max(8, int(round(face_h * 0.55))))

    if framing in ("portrait_headshot", "bust_upper"):
        waist_y = y_bottom
        hip_y = y_bottom
    elif framing == "half_body":
        waist_y = min(y_bottom, chin_y + int(round(chin_to_bottom * 0.62)))
        hip_y = y_bottom
    elif framing == "chibi_full_body":
        waist_y = min(y_bottom, chin_y + int(round(chin_to_bottom * 0.42)))
        hip_y = min(y_bottom, chin_y + int(round(chin_to_bottom * 0.68)))
    else:
        waist_y = min(y_bottom, chin_y + int(round(face_h * 1.95)))
        hip_y = min(y_bottom, chin_y + int(round(face_h * 2.85)))

    return FramingProfile(
        framing=framing,
        face_height_ratio=round(face_ratio, 4),
        body_to_face_ratio=round(body_to_face, 2),
        has_lower_body=has_lower,
        has_legs=has_legs,
        has_footwear=has_footwear,
        mid_x=round(mid_x, 1),
        head_top_y=y_top,
        eye_y=eye_y,
        chin_y=chin_y,
        neck_y=neck_y,
        shoulder_y=shoulder_y,
        waist_y=waist_y,
        hip_y=hip_y,
        body_bbox=[x_left, y_top, x_right, y_bottom],
    )


def detect_special_features(
    fg: np.ndarray,
    anchors: face_detect.FaceAnchors,
    framing: FramingProfile,
    vlm_special: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """Detect non-human or protruding features (animal ears, headwear, tails, wings)."""
    features: List[Dict[str, Any]] = []
    if vlm_special:
        features.extend(vlm_special)

    h, w = fg.shape
    fx0, fy0, fx1, fy1 = anchors.box
    fw = max(1, fx1 - fx0)
    fh = max(1, fy1 - fy0)
    mid_x = framing.mid_x

    # 1. Crown protrusions (animal ears / horns / tall headwear)
    crown_y1 = max(framing.head_top_y + 4, fy0 - int(fh * 0.28))
    if crown_y1 > framing.head_top_y + max(10, int(fh * 0.16)):
        crown = fg[framing.head_top_y : crown_y1, :]
        left_band = crown[:, max(0, int(mid_x - fw * 1.15)) : max(1, int(mid_x - fw * 0.12))]
        right_band = crown[:, min(w - 1, int(mid_x + fw * 0.12)) : min(w, int(mid_x + fw * 1.15))]
        center_band = crown[:, max(0, int(mid_x - fw * 0.12)) : min(w, int(mid_x + fw * 0.12))]
        if left_band.any() and right_band.any():
            ly_top = int(np.nonzero(left_band)[0].min())
            ry_top = int(np.nonzero(right_band)[0].min())
            cy_top = int(np.nonzero(center_band)[0].min()) if center_band.any() else crown.shape[0]
            if (cy_top - max(ly_top, ry_top)) >= max(6, int(fh * 0.08)):
                if not any(f.get("kind") == "animal_ears" for f in features):
                    features.append(
                        {
                            "kind": "animal_ears",
                            "bbox": [
                                max(0, int(mid_x - fw * 1.10)),
                                framing.head_top_y,
                                min(w - 1, int(mid_x + fw * 1.10)),
                                framing.head_top_y + cy_top + max(4, int(fh * 0.10)),
                            ],
                            "confidence": 0.78,
                            "source": "silhouette_crown_peaks",
                            "description": "Bilateral crown protrusions above scalp (animal ears / horns)",
                        }
                    )

    # 2. Lateral lower-body protrusion (tail) — strictly below hip/skirt level to avoid hands!
    if framing.has_legs:
        ty0 = max(framing.waist_y + int(fh * 0.45), framing.hip_y - int(fh * 0.20))
        ty1 = min(h, framing.body_bbox[3] - max(8, int(fh * 0.25)))
        if ty1 > ty0 + 20:
            lower_band = fg[ty0:ty1, :]
            far_left = lower_band[:, : max(1, int(mid_x - fw * 1.95))]
            far_right = lower_band[:, min(w - 1, int(mid_x + fw * 1.95)) :]
            for side_name, band, x_off in (
                ("left", far_left, 0),
                ("right", far_right, min(w - 1, int(mid_x + fw * 1.95))),
            ):
                px = int(band.sum())
                if px >= max(160, int(fg.sum() * 0.008)):
                    ys, xs = np.nonzero(band)
                    if not any(f.get("kind") == "tail" for f in features):
                        features.append(
                            {
                                "kind": "tail",
                                "bbox": [
                                    x_off + int(xs.min()),
                                    ty0 + int(ys.min()),
                                    x_off + int(xs.max()),
                                    ty0 + int(ys.max()),
                                ],
                                "confidence": 0.76,
                                "source": f"silhouette_lateral_{side_name}",
                                "description": f"Lateral lower-body protrusion on {side_name} (tail / cape)",
                            }
                        )

    return features


# ------------------------------------------------ stage 4: optional VLM reasoner


def probe_local_ollama_vision(base_url: str = DEFAULT_OLLAMA_URL, timeout: float = 1.2) -> Optional[str]:
    """Return the first installed Ollama vision model name on loopback, or None."""
    if not _is_loopback_url(base_url):
        return None
    try:
        req = urllib.request.Request(f"{base_url.rstrip('/')}/api/tags", method="GET")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.status != 200:
                return None
            data = json.loads(resp.read().decode("utf-8"))
        models = [str(m.get("name", "")) for m in data.get("models", []) if isinstance(m, dict)]
        for hint in VISION_MODEL_HINTS:
            for name in models:
                if hint in name.lower():
                    return name
        return None
    except Exception:
        return None


def _query_ollama_vlm(
    image: Image.Image,
    model: str,
    base_url: str = DEFAULT_OLLAMA_URL,
    timeout: float = 45.0,
) -> Optional[Dict[str, Any]]:
    if not _is_loopback_url(base_url):
        raise ValueError(f"Ollama URL must be loopback, got: {base_url}")
    b64 = _image_to_base64_jpeg(image)
    payload = {
        "model": model,
        "stream": False,
        "format": "json",
        "messages": [
            {
                "role": "user",
                "content": VLM_UNDERSTANDING_PROMPT,
                "images": [b64],
            }
        ],
        "options": {"temperature": 0.1},
    }
    req = urllib.request.Request(
        f"{base_url.rstrip('/')}/api/chat",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = json.loads(resp.read().decode("utf-8"))
    content = str(raw.get("message", {}).get("content", ""))
    return _extract_json_block(content)


def _query_openai_compat_vlm(
    image: Image.Image,
    model: str,
    endpoint_url: str,
    api_key: Optional[str] = None,
    timeout: float = 45.0,
) -> Optional[Dict[str, Any]]:
    b64 = _image_to_base64_jpeg(image)
    payload = {
        "model": model,
        "temperature": 0.1,
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": VLM_UNDERSTANDING_PROMPT},
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:image/jpeg;base64,{b64}"},
                    },
                ],
            }
        ],
    }
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    url = endpoint_url.rstrip("/")
    if not url.endswith("/chat/completions"):
        url = f"{url}/v1/chat/completions"
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = json.loads(resp.read().decode("utf-8"))
    choices = raw.get("choices", [])
    content = str(choices[0].get("message", {}).get("content", "")) if choices else ""
    return _extract_json_block(content)


def parse_vlm_blueprint(
    raw_json: Dict[str, Any],
    width: int,
    height: int,
) -> Tuple[Dict[str, Tuple[int, int, int, int]], List[PartBlueprint], List[Dict[str, Any]]]:
    """Validate and convert VLM normalized boxes [0..1] into pixel coordinates."""
    part_boxes: Dict[str, Tuple[int, int, int, int]] = {}
    blueprints: List[PartBlueprint] = []
    specials: List[Dict[str, Any]] = []

    def _norm_to_px(box: Any) -> Optional[Tuple[int, int, int, int]]:
        if not isinstance(box, (list, tuple)) or len(box) != 4:
            return None
        try:
            vals = [float(v) for v in box]
        except Exception:
            return None
        if not all(math.isfinite(v) for v in vals):
            return None
        # Auto-handle [0..1000] normalized grids (used by Qwen-VL) as well as [0..1]
        if max(vals) > 1.5 and max(vals) <= 1000.0:
            vals = [v / 1000.0 for v in vals]
        x0 = max(0, min(width - 1, int(round(vals[0] * width))))
        y0 = max(0, min(height - 1, int(round(vals[1] * height))))
        x1 = max(0, min(width - 1, int(round(vals[2] * width))))
        y1 = max(0, min(height - 1, int(round(vals[3] * height))))
        if x1 <= x0 + 2 or y1 <= y0 + 2:
            return None
        return (x0, y0, x1, y1)

    for idx, item in enumerate(raw_json.get("parts", []) or []):
        if not isinstance(item, dict):
            continue
        name = str(item.get("name", "")).strip().lower()
        px_box = _norm_to_px(item.get("bbox_norm"))
        if not name or px_box is None:
            continue
        part_boxes[name] = px_box
        blueprints.append(
            PartBlueprint(
                name=name,
                category=_part_category(name),
                bbox=list(px_box),
                confidence=0.86,
                occlusion_rank=int(item.get("occlusion_rank", idx + 1) or (idx + 1)),
                material=str(item.get("material", "other")),
                source="vlm",
                description=str(item.get("description", "")),
            )
        )

    for item in raw_json.get("special_features", []) or []:
        if not isinstance(item, dict):
            continue
        kind = str(item.get("kind", "")).strip().lower()
        px_box = _norm_to_px(item.get("bbox_norm"))
        if not kind or px_box is None:
            continue
        specials.append(
            {
                "kind": kind,
                "bbox": list(px_box),
                "confidence": 0.85,
                "source": "vlm",
                "description": str(item.get("description", "")),
            }
        )

    return part_boxes, blueprints, specials


def _part_category(name: str) -> str:
    low = name.lower()
    if any(k in low for k in ("hair", "bang", "ponytail")):
        return "hair"
    if any(k in low for k in ("eye", "brow", "mouth", "nose", "face", "ear", "neck")):
        return "head_face"
    if any(k in low for k in ("cloth", "shirt", "skirt", "jacket", "dress", "collar")):
        return "clothing"
    if any(k in low for k in ("arm", "hand", "leg", "foot", "shoe")):
        return "limbs"
    return "accessories_special"


# ------------------------------------------------------------ main orchestrator


class VisualUnderstandingEngine:
    """Understand an arbitrary 2D character image before running universal layering."""

    def __init__(
        self,
        vlm_backend: str = "auto",
        vlm_model: Optional[str] = None,
        vlm_url: Optional[str] = None,
        vlm_api_key_env: str = "PYGMALION_VLM_API_KEY",
    ) -> None:
        self.vlm_backend = vlm_backend
        self.vlm_model = vlm_model or ""
        self.vlm_url = vlm_url or os.environ.get("OLLAMA_BASE_URL", DEFAULT_OLLAMA_URL)
        self.vlm_api_key_env = vlm_api_key_env

    def understand(
        self,
        image: Image.Image,
        *,
        precomputed_vlm_json: Optional[Dict[str, Any]] = None,
    ) -> Tuple[VisualUnderstanding, np.ndarray, Image.Image]:
        """Run full visual understanding and return ``(understanding, fg_mask, rgba_cutout)``."""
        t0 = time.monotonic()
        w, h = image.size
        warnings: List[str] = []

        # 1. Universal Foreground Understanding
        fg_mask, rgba_cutout, fg_info = understand_foreground(image)
        rgb = np.asarray(image.convert("RGB"), dtype=np.uint8)

        # 2. Lighting & Color-Cast Normalization
        lighting, wb_rgb = analyze_lighting(rgb, fg_mask)

        # 3. Art Style & Medium Classification
        style = analyze_art_style(rgb, fg_mask)

        # 4. Optional Multimodal VLM Vision Reasoner
        vlm_json = precomputed_vlm_json
        backend_used = "local_multicue_v1"
        vlm_model_used = ""
        fallback_reason = ""

        if vlm_json is not None:
            backend_used = "vlm_injected"
            vlm_model_used = self.vlm_model or "external_vlm"
        elif self.vlm_backend in ("auto", "ollama"):
            chosen_model = self.vlm_model or probe_local_ollama_vision(self.vlm_url)
            if chosen_model:
                try:
                    vlm_json = _query_ollama_vlm(image, chosen_model, base_url=self.vlm_url)
                    if vlm_json is not None:
                        backend_used = "ollama_vlm"
                        vlm_model_used = chosen_model
                    else:
                        fallback_reason = "ollama_returned_non_json"
                except Exception as exc:
                    fallback_reason = f"ollama_error:{type(exc).__name__}"
                    warnings.append(f"Ollama VLM unavailable ({exc}); using local multi-cue analyzer.")
            else:
                fallback_reason = "no_local_ollama_vision_model"
        elif self.vlm_backend == "openai_compat":
            if self.vlm_url and self.vlm_model:
                try:
                    api_key = os.environ.get(self.vlm_api_key_env)
                    vlm_json = _query_openai_compat_vlm(
                        image, self.vlm_model, self.vlm_url, api_key=api_key
                    )
                    if vlm_json is not None:
                        backend_used = "openai_compat_vlm"
                        vlm_model_used = self.vlm_model
                    else:
                        fallback_reason = "openai_compat_non_json"
                except Exception as exc:
                    fallback_reason = f"openai_compat_error:{type(exc).__name__}"
                    warnings.append(f"VLM endpoint unavailable ({exc}); using local multi-cue analyzer.")
            else:
                fallback_reason = "vlm_url_or_model_not_configured"
        else:
            fallback_reason = "local_mode_selected"

        vlm_part_boxes: Dict[str, Tuple[int, int, int, int]] = {}
        vlm_blueprints: List[PartBlueprint] = []
        vlm_specials: List[Dict[str, Any]] = []
        vlm_framing: Optional[str] = None
        if isinstance(vlm_json, dict):
            vlm_part_boxes, vlm_blueprints, vlm_specials = parse_vlm_blueprint(vlm_json, w, h)
            if isinstance(vlm_json.get("art_style"), str) and vlm_json["art_style"]:
                style.art_style = str(vlm_json["art_style"])
                style.confidence = max(style.confidence, 0.88)
            if isinstance(vlm_json.get("framing"), str):
                vlm_framing = str(vlm_json["framing"])

        # 5. Adaptive Face, Landmarks & Material Palette
        anchors, palette, anchor_conf = _adaptive_face_and_palette(
            rgb, wb_rgb, fg_mask, vlm_parts=vlm_part_boxes or None
        )

        # 6. Framing & Anatomical Band Understanding
        framing = analyze_framing(fg_mask, anchors, fg_info, vlm_framing=vlm_framing)
        if framing.framing == "chibi_full_body" and style.art_style == "cel_anime":
            style.art_style = "chibi"

        # 7. Special / Non-Human Feature Detection
        specials = detect_special_features(fg_mask, anchors, framing, vlm_special=vlm_specials or None)

        # 8. Build Unified Part Blueprints (fusing VLM + local anatomical priors)
        blueprints = self._synthesize_part_blueprints(
            w, h, anchors, framing, palette, specials, vlm_blueprints
        )

        # 9. Emit Layering Execution Plan
        strategy = (
            "vlm_hybrid_graph"
            if vlm_json is not None
            else (
                "watercolor_soft_graph"
                if style.art_style == "watercolor"
                else (
                    "painterly_region_graph"
                    if style.art_style in ("painterly", "semi_realistic")
                    else "cel_edge_guided"
                )
            )
        )
        layering_plan = {
            "strategy": strategy,
            "bilateral_passes": style.recommended_bilateral_passes,
            "bilateral_sigma": style.recommended_bilateral_sigma,
            "edge_thresholds": [style.recommended_edge_low, style.recommended_edge_high],
            "use_superpixels": style.recommended_use_superpixels,
            "enable_lower_body": framing.has_lower_body,
            "enable_legs": framing.has_legs,
            "enable_footwear": framing.has_footwear,
            "adaptive_skin_model": palette.skin_type != "standard_light"
            or lighting.lighting_mood in ("warm", "cool", "low_key"),
            "complex_background_handled": fg_info.method == "grabcut_multicue",
            "special_parts_planned": [str(s.get("kind", "")) for s in specials],
        }

        if fg_info.confidence < 0.60:
            warnings.append("Foreground confidence is moderate; complex background edges may need review.")
        if anchor_conf < 0.65:
            warnings.append("Face anchors estimated from silhouette head-neck pinch; verify eye/mouth alignment.")

        understanding = VisualUnderstanding(
            schema_version=SCHEMA_VERSION,
            backend=backend_used,
            vlm_model=vlm_model_used,
            vlm_grounded=vlm_json is not None,
            fallback_reason=fallback_reason,
            canvas=[w, h],
            style=style,
            lighting=lighting,
            foreground=fg_info,
            framing=framing,
            palette=palette,
            anchors={
                "box": [int(v) for v in anchors.box],
                "left_eye": [round(float(anchors.left_eye[0]), 1), round(float(anchors.left_eye[1]), 1)],
                "right_eye": [round(float(anchors.right_eye[0]), 1), round(float(anchors.right_eye[1]), 1)],
                "nose": [round(float(anchors.nose[0]), 1), round(float(anchors.nose[1]), 1)],
                "left_mouth": [round(float(anchors.left_mouth[0]), 1), round(float(anchors.left_mouth[1]), 1)],
                "right_mouth": [round(float(anchors.right_mouth[0]), 1), round(float(anchors.right_mouth[1]), 1)],
                "source": str(anchors.source),
                "confidence": round(anchor_conf, 3),
            },
            parts=blueprints,
            special_features=specials,
            layering_plan=layering_plan,
            warnings=warnings,
            elapsed_sec=round(time.monotonic() - t0, 3),
        )
        return understanding, fg_mask, rgba_cutout

    def _synthesize_part_blueprints(
        self,
        w: int,
        h: int,
        anchors: face_detect.FaceAnchors,
        framing: FramingProfile,
        palette: MaterialPalette,
        specials: List[Dict[str, Any]],
        vlm_blueprints: List[PartBlueprint],
    ) -> List[PartBlueprint]:
        by_name: Dict[str, PartBlueprint] = {bp.name: bp for bp in vlm_blueprints}
        fx0, fy0, fx1, fy1 = anchors.box
        fw, fh = max(1, fx1 - fx0), max(1, fy1 - fy0)
        bx0, by0, bx1, by1 = framing.body_bbox

        defaults: List[PartBlueprint] = [
            PartBlueprint("hair_back", "hair", [max(bx0, fx0 - fw), by0, min(bx1, fx1 + fw), min(by1, framing.waist_y + fh)], 0.78, 1, "hair", "local_prior", "Back hair volume behind head/neck"),
            PartBlueprint("neck", "head_face", [max(0, int(framing.mid_x - fw * 0.25)), fy1 - 2, min(w - 1, int(framing.mid_x + fw * 0.25)), framing.shoulder_y], 0.80, 3, "skin", "local_prior", "Neck cylinder connecting head to torso"),
            PartBlueprint("face", "head_face", [fx0, fy0, fx1, fy1], 0.85, 5, "skin", "local_prior", f"Face contour ({palette.skin_type})"),
            PartBlueprint("eyes_left", "head_face", [int(anchors.left_eye[0] - fw * 0.18), int(anchors.left_eye[1] - fh * 0.12), int(anchors.left_eye[0] + fw * 0.18), int(anchors.left_eye[1] + fh * 0.12)], 0.80, 7, "eye", "local_prior", "Left eye region"),
            PartBlueprint("eyes_right", "head_face", [int(anchors.right_eye[0] - fw * 0.18), int(anchors.right_eye[1] - fh * 0.12), int(anchors.right_eye[0] + fw * 0.18), int(anchors.right_eye[1] + fh * 0.12)], 0.80, 7, "eye", "local_prior", "Right eye region"),
            PartBlueprint("mouth", "head_face", [int(min(anchors.left_mouth[0], anchors.right_mouth[0]) - fw * 0.08), int(anchors.left_mouth[1] - fh * 0.07), int(max(anchors.left_mouth[0], anchors.right_mouth[0]) + fw * 0.08), int(anchors.left_mouth[1] + fh * 0.09)], 0.76, 7, "skin", "local_prior", "Mouth region"),
            PartBlueprint("hair_front", "hair", [max(bx0, fx0 - int(fw * 0.35)), by0, min(bx1, fx1 + int(fw * 0.35)), min(by1, fy0 + int(fh * 0.65))], 0.80, 9, "hair", "local_prior", "Front bangs & side locks"),
        ]
        if framing.framing != "portrait_headshot":
            defaults.append(
                PartBlueprint("clothes_top", "clothing", [bx0, framing.neck_y, bx1, framing.waist_y], 0.78, 4, "fabric", "local_prior", "Upper garment / torso")
            )
        if framing.has_lower_body:
            defaults.append(
                PartBlueprint("clothes_bottom", "clothing", [bx0, framing.waist_y, bx1, framing.hip_y], 0.74, 4, "fabric", "local_prior", "Lower garment / skirt / trousers")
            )
        if framing.has_legs:
            defaults.append(
                PartBlueprint("legs", "limbs", [bx0, framing.hip_y, bx1, by1], 0.72, 2, "skin", "local_prior", "Lower limbs")
            )

        for bp in defaults:
            if bp.name not in by_name:
                by_name[bp.name] = bp

        for sp in specials:
            kind = str(sp.get("kind", ""))
            bbox = sp.get("bbox")
            if kind and isinstance(bbox, list) and len(bbox) == 4 and kind not in by_name:
                by_name[kind] = PartBlueprint(
                    name=kind,
                    category="accessories_special",
                    bbox=[int(v) for v in bbox],
                    confidence=float(sp.get("confidence", 0.72)),
                    occlusion_rank=10 if kind in ("animal_ears", "headwear") else 0,
                    material="fur" if kind in ("animal_ears", "tail") else "other",
                    source=str(sp.get("source", "local_prior")),
                    description=str(sp.get("description", "")),
                )

        return sorted(by_name.values(), key=lambda bp: (bp.occlusion_rank, bp.name))
