#!/usr/bin/env python3
"""Unit tests for VisualUnderstandingEngine and UniversalLayerSegmenter."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from core.segment_engine.universal_layering import UniversalLayerSegmenter
from core.segment_engine.visual_understanding import (
    VisualUnderstandingEngine,
    parse_vlm_blueprint,
)


def _make_synthetic_character(
    *,
    width: int = 320,
    height: int = 480,
    skin_rgb: tuple[int, int, int] = (236, 200, 178),
    hair_rgb: tuple[int, int, int] = (52, 46, 74),
    top_rgb: tuple[int, int, int] = (70, 120, 190),
    bottom_rgb: tuple[int, int, int] = (45, 55, 85),
    bg_mode: str = "flat",
    bust_only: bool = False,
    with_ears: bool = False,
    painterly_noise: bool = False,
) -> Image.Image:
    rng = np.random.default_rng(42)
    arr = np.zeros((height, width, 3), dtype=np.uint8)
    if bg_mode == "flat":
        arr[:, :] = (248, 248, 250)
    else:
        # Complex gradient + textured backdrop
        yy = np.linspace(0, 1, height).reshape(-1, 1)
        xx = np.linspace(0, 1, width).reshape(1, -1)
        arr[:, :, 0] = np.clip(40 + 140 * yy + 45 * np.sin(xx * 6.0), 0, 255).astype(np.uint8)
        arr[:, :, 1] = np.clip(65 + 100 * xx + 35 * np.cos(yy * 5.0), 0, 255).astype(np.uint8)
        arr[:, :, 2] = np.clip(110 + 90 * (1.0 - yy), 0, 255).astype(np.uint8)

    img = Image.fromarray(arr, "RGB")
    draw = ImageDraw.Draw(img)
    cx = width // 2

    if bust_only:
        # Large head + shoulders touching bottom edge
        if with_ears:
            draw.polygon([(cx - 58, 70), (cx - 42, 16), (cx - 18, 62)], fill=hair_rgb)
            draw.polygon([(cx + 58, 70), (cx + 42, 16), (cx + 18, 62)], fill=hair_rgb)
        draw.ellipse([cx - 72, 48, cx + 72, 240], fill=hair_rgb)
        draw.ellipse([cx - 52, 85, cx + 52, 215], fill=skin_rgb)
        draw.rectangle([cx - 20, 208, cx + 20, 265], fill=skin_rgb)
        draw.polygon([(cx - 110, height), (cx - 88, 265), (cx + 88, 265), (cx + 110, height)], fill=top_rgb)
        # Bangs
        draw.pieslice([cx - 56, 70, cx + 56, 150], 180, 360, fill=hair_rgb)
        # Eyes & mouth
        draw.ellipse([cx - 32, 134, cx - 12, 154], fill=(30, 32, 45))
        draw.ellipse([cx + 12, 134, cx + 32, 154], fill=(30, 32, 45))
        draw.line([(cx - 12, 182), (cx + 12, 182)], fill=(140, 60, 70), width=3)
    else:
        # Full-body character
        if with_ears:
            draw.polygon([(cx - 42, 54), (cx - 32, 14), (cx - 14, 48)], fill=hair_rgb)
            draw.polygon([(cx + 42, 54), (cx + 32, 14), (cx + 14, 48)], fill=hair_rgb)
        # Hair back
        draw.ellipse([cx - 50, 36, cx + 50, 170], fill=hair_rgb)
        # Face
        draw.ellipse([cx - 34, 56, cx + 34, 136], fill=skin_rgb)
        # Bangs
        draw.pieslice([cx - 36, 48, cx + 36, 98], 180, 360, fill=hair_rgb)
        # Eyes & mouth
        draw.ellipse([cx - 20, 88, cx - 8, 100], fill=(25, 28, 38))
        draw.ellipse([cx + 8, 88, cx + 20, 100], fill=(25, 28, 38))
        draw.line([(cx - 8, 118), (cx + 8, 118)], fill=(150, 65, 70), width=2)
        # Neck
        draw.rectangle([cx - 10, 132, cx + 10, 158], fill=skin_rgb)
        # Torso & sleeves
        draw.rectangle([cx - 36, 156, cx + 36, 260], fill=top_rgb)
        draw.rectangle([cx - 60, 162, cx - 36, 250], fill=skin_rgb)
        draw.rectangle([cx + 36, 162, cx + 60, 250], fill=skin_rgb)
        # Skirt / lower body
        draw.polygon([(cx - 42, 260), (cx + 42, 260), (cx + 58, 340), (cx - 58, 340)], fill=bottom_rgb)
        # Legs & shoes
        draw.rectangle([cx - 28, 340, cx - 8, 430], fill=skin_rgb)
        draw.rectangle([cx + 8, 340, cx + 28, 430], fill=skin_rgb)
        draw.rectangle([cx - 30, 428, cx - 6, 452], fill=(40, 35, 42))
        draw.rectangle([cx + 6, 428, cx + 30, 452], fill=(40, 35, 42))

    if painterly_noise:
        arr2 = np.asarray(img, dtype=np.int16)
        noise = rng.integers(-14, 15, size=arr2.shape)
        img = Image.fromarray(np.clip(arr2 + noise, 0, 255).astype(np.uint8), "RGB")
    return img


def test_parse_vlm_blueprint_supports_unit_and_qwen_1000_coords():
    raw = {
        "art_style": "watercolor",
        "framing": "bust_upper",
        "parts": [
            {"name": "face", "bbox_norm": [0.3, 0.2, 0.7, 0.6], "occlusion_rank": 5, "material": "skin"},
            {"name": "hair_front", "bbox_norm": [250, 100, 750, 450], "occlusion_rank": 9, "material": "hair"},
        ],
        "special_features": [
            {"kind": "animal_ears", "bbox_norm": [0.25, 0.02, 0.75, 0.20], "description": "cat ears"}
        ],
    }
    boxes, bps, specials = parse_vlm_blueprint(raw, 400, 600)
    assert boxes["face"] == (120, 120, 280, 360)
    assert boxes["hair_front"] == (100, 60, 300, 270)
    assert len(bps) == 2
    assert len(specials) == 1 and specials[0]["kind"] == "animal_ears"


def test_bust_portrait_never_hallucinates_legs_or_footwear():
    img = _make_synthetic_character(bust_only=True, bg_mode="flat")
    seg = UniversalLayerSegmenter(vlm_backend="local")
    parts, understanding, _, report = seg.segment_with_understanding(img)
    assert understanding.framing.framing in ("bust_upper", "portrait_headshot")
    assert not understanding.framing.has_legs
    assert "legs" not in parts
    assert "footwear" not in parts
    assert "face" in parts
    assert report["audit"]["attribution_rate"] >= 0.99


def test_dark_skin_and_complex_background_and_animal_ears():
    img = _make_synthetic_character(
        skin_rgb=(92, 62, 48),
        hair_rgb=(215, 220, 232),
        bg_mode="complex",
        with_ears=True,
        painterly_noise=True,
    )
    seg = UniversalLayerSegmenter(vlm_backend="local")
    parts, understanding, _, report = seg.segment_with_understanding(img)
    assert understanding.foreground.method == "grabcut_multicue"
    assert understanding.palette.skin_type in ("deep_dark", "warm_tan")
    assert report["audit"]["attribution_rate"] >= 0.99
    assert "face" in parts
    assert len(parts) >= 5


def test_vlm_injected_blueprint_guides_segmentation(tmp_path: Path):
    img = _make_synthetic_character(bg_mode="flat", with_ears=True)
    vlm_payload = {
        "art_style": "painterly",
        "framing": "full_body",
        "parts": [
            {"name": "face", "bbox_norm": [0.38, 0.11, 0.62, 0.29], "occlusion_rank": 5, "material": "skin"},
            {"name": "clothes_top", "bbox_norm": [0.30, 0.32, 0.70, 0.55], "occlusion_rank": 4, "material": "fabric"},
            {"name": "clothes_bottom", "bbox_norm": [0.28, 0.54, 0.72, 0.72], "occlusion_rank": 4, "material": "fabric"},
        ],
        "special_features": [
            {"kind": "animal_ears", "bbox_norm": [0.34, 0.02, 0.66, 0.12], "description": "cat ears"}
        ],
    }
    seg = UniversalLayerSegmenter(vlm_backend="local")
    parts, understanding, _, report = seg.segment_with_understanding(img, precomputed_vlm_json=vlm_payload)
    assert understanding.vlm_grounded is True
    assert understanding.backend == "vlm_injected"
    assert understanding.style.art_style == "painterly"
    assert "animal_ears" in parts
    out_json = understanding.write_json(tmp_path / "understanding.json")
    loaded = json.loads(out_json.read_text(encoding="utf-8"))
    assert loaded["schema_version"] == "1.0"
    assert loaded["vlm_grounded"] is True
    assert report["audit"]["attribution_rate"] >= 0.99


def test_understanding_engine_writes_valid_schema_on_real_demo():
    demo = Path("docs/assets/demos/nona_input.png")
    if not demo.is_file():
        return
    eng = VisualUnderstandingEngine(vlm_backend="local")
    u, fg, cut = eng.understand(Image.open(demo))
    assert u.canvas[0] > 0 and u.canvas[1] > 0
    assert fg.any()
    assert cut.mode == "RGBA"
    assert u.framing.framing in ("full_body", "chibi_full_body", "half_body")
    assert len(u.parts) >= 6
