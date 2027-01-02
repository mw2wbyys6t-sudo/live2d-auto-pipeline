"""Unified Character Semantic Graph (Section 5).

Provides a single canonical data schema shared across segmentation, amodal
completion, adaptive meshing, skeletal/deformer rigging, 2.5D rendering,
XPBD physics, animation, and desktop pet runtimes.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image


SCHEMA_VERSION = 1


def classify_semantic_part(name: str) -> Dict[str, object]:
    """Map any bilingual / 52-slot / segment_engine layer name into canonical
    part metadata (category, side, depth_z, rigidity, parent, physics)."""
    low = name.lower()
    side = "center"
    # "lower" is a segment name, not a side. Respect explicit suffixes
    # even for compounds such as eyelash_lower_R and hair_L_outer.
    tokens = re.split(r"[_ .-]+", low)
    marker = next((v for v in reversed(tokens) if v in ("l","left","r","right")), "")
    if marker:
        side = "left" if marker in ("left","l") else "right"
    elif "左" in low:
        side = "left"
    elif "右" in low:
        side = "right"

    if any(k in low for k in ("tail", "尾")):
        return {
            "category": "tail",
            "side": side,
            "depth_z": -0.95,
            "rigidity": "flexible_chain",
            "parent_id": "torso",
            "clip_mask": None,
            "physics": {"segments": 5, "stiffness": 0.32, "damping": 0.14, "gravity": 0.65},
        }
    if any(k in low for k in ("hair_back", "back_hair", "后发")):
        return {
            "category": "hair_back",
            "side": side,
            "depth_z": -0.82,
            "rigidity": "flexible_chain",
            "parent_id": "head",
            "clip_mask": None,
            "physics": {"segments": 5, "stiffness": 0.35, "damping": 0.15, "gravity": 1.0},
        }
    if any(k in low for k in ("hair_side", "side_hair", "侧发", "鬓")):
        return {
            "category": "hair_side",
            "side": side,
            "depth_z": 0.68,
            "rigidity": "flexible_chain",
            "parent_id": "head",
            "clip_mask": None,
            "physics": {"segments": 4, "stiffness": 0.45, "damping": 0.16, "gravity": 0.95},
        }
    if any(k in low for k in ("hair", "bang", "ahoge", "前发", "刘海", "呆毛")):
        return {
            "category": "hair_front",
            "side": side,
            "depth_z": 0.85,
            "rigidity": "flexible_chain",
            "parent_id": "head",
            "clip_mask": None,
            "physics": {"segments": 4, "stiffness": 0.58, "damping": 0.18, "gravity": 0.8},
        }
    if "ear" in tokens or "ears" in tokens or "耳" in low:
        return {
            "category": "ear",
            "side": side,
            "depth_z": -0.28,
            "rigidity": "semi_rigid",
            "parent_id": "head",
            "clip_mask": None,
            "physics": {"segments": 2, "stiffness": 0.72, "damping": 0.22, "gravity": 0.2},
        }
    if any(k in low for k in ("irides", "iris", "pupil", "highlight", "虹膜", "瞳", "高光")):
        clip = "eyewhite_left" if side == "left" else ("eyewhite_right" if side == "right" else "eyewhite")
        return {
            "category": "iris",
            "side": side,
            "depth_z": 0.56,
            "rigidity": "rigid",
            "parent_id": "head",
            "clip_mask": clip,
            "physics": None,
        }
    if any(k in low for k in ("eyewhite", "sclera", "眼白")):
        return {
            "category": "eye_white",
            "side": side,
            "depth_z": 0.50,
            "rigidity": "semi_rigid",
            "parent_id": "head",
            "clip_mask": None,
            "physics": None,
        }
    if any(k in low for k in ("eyelid", "eyelash", "lash", "tear", "眼睑", "睫毛", "泪")):
        return {
            "category": "eyelid",
            "side": side,
            "depth_z": 0.60,
            "rigidity": "semi_rigid",
            "parent_id": "head",
            "clip_mask": None,
            "physics": None,
        }
    if any(k in low for k in ("brow", "眉")):
        return {
            "category": "brow",
            "side": side,
            "depth_z": 0.64,
            "rigidity": "semi_rigid",
            "parent_id": "head",
            "clip_mask": None,
            "physics": None,
        }
    if any(k in low for k in ("nose", "鼻")):
        return {
            "category": "nose",
            "side": "center",
            "depth_z": 0.92,
            "rigidity": "rigid",
            "parent_id": "head",
            "clip_mask": None,
            "physics": None,
        }
    if any(k in low for k in ("mouth_cavity", "tongue", "teeth", "口腔", "舌", "牙")):
        return {
            "category": "mouth_cavity",
            "side": "center",
            "depth_z": 0.54,
            "rigidity": "semi_rigid",
            "parent_id": "head",
            "clip_mask": "mouth",
            "physics": None,
        }
    if any(k in low for k in ("mouth", "lip", "嘴", "唇")):
        return {
            "category": "mouth",
            "side": "center",
            "depth_z": 0.62,
            "rigidity": "semi_rigid",
            "parent_id": "head",
            "clip_mask": None,
            "physics": None,
        }
    if any(k in low for k in ("neck", "脖", "颈")):
        return {
            "category": "neck",
            "side": "center",
            "depth_z": -0.18,
            "rigidity": "semi_rigid",
            "parent_id": "torso",
            "clip_mask": None,
            "physics": None,
        }
    if any(k in low for k in ("face", "head", "cheek", "脸", "腮")):
        return {
            "category": "head_base",
            "side": "center",
            "depth_z": 0.15,
            "rigidity": "semi_rigid",
            "parent_id": "head",
            "clip_mask": None,
            "physics": None,
        }
    if any(k in low for k in ("collar", "领", "tie", "bowtie", "scarf")):
        return {
            "category": "collar",
            "side": side,
            "depth_z": 0.25,
            "rigidity": "semi_rigid",
            "parent_id": "torso",
            "clip_mask": None,
            "physics": {"segments": 2, "stiffness": 0.7, "damping": 0.22, "gravity": 0.5},
        }
    if any(k in low for k in ("skirt", "hem", "cape", "ribbon", "裙", "飘带")):
        return {
            "category": "cloth_flexible",
            "side": side,
            "depth_z": 0.12,
            "rigidity": "flexible_chain",
            "parent_id": "torso",
            "clip_mask": None,
            "physics": {"segments": 4, "stiffness": 0.42, "damping": 0.18, "gravity": 1.0},
        }
    if low == "scarf_drape":
        return {"category":"neckwear", "side":side, "depth_z":.24,
                "rigidity":"flexible_chain", "parent_id":"torso", "clip_mask":None,
                "physics":{"segments":2,"stiffness":.35,"damping":.18,"gravity":1.}}
    if low.startswith(("folded_hand_","tucked_sleeve_")):
        return {"category":"hand" if "hand" in low else "sleeve", "side":side, "depth_z":.22,
                "rigidity":"semi_rigid", "parent_id":"torso", "clip_mask":None, "physics":None}
    if any(k in low for k in ("hand", "wrist", "手")):
        return {
            "category": "hand",
            "side": side,
            "depth_z": 0.22,
            "rigidity": "rigid",
            "parent_id": f"arm_lower_{side}",
            "clip_mask": None,
            "physics": None,
        }
    if any(k in low for k in ("arm_lower", "forearm", "cuff", "前臂", "袖口")):
        return {
            "category": "arm_lower",
            "side": side,
            "depth_z": 0.18,
            "rigidity": "semi_rigid",
            "parent_id": f"arm_upper_{side}",
            "clip_mask": None,
            "physics": None,
        }
    if any(k in low for k in ("arm", "sleeve", "臂", "袖")):
        return {
            "category": "arm_upper",
            "side": side,
            "depth_z": 0.10,
            "rigidity": "semi_rigid",
            "parent_id": "torso",
            "clip_mask": None,
            "physics": None,
        }
    if any(k in low for k in ("thigh", "calf", "sock", "boot", "leg", "shoe", "腿", "袜", "鞋", "靴")):
        return {
            "category": "legs",
            "side": side,
            "depth_z": -0.05,
            "rigidity": "semi_rigid",
            "parent_id": "root",
            "clip_mask": None,
            "physics": None,
        }
    if any(k in low for k in ("accessor", "ornament", "pin", "饰")):
        return {
            "category": "accessory",
            "side": side,
            "depth_z": 0.72,
            "rigidity": "flexible_chain",
            "parent_id": "head",
            "clip_mask": None,
            "physics": {"segments": 3, "stiffness": 0.55, "damping": 0.18, "gravity": 0.85},
        }
    return {
        "category": "torso",
        "side": side,
        "depth_z": 0.0,
        "rigidity": "semi_rigid",
        "parent_id": "root",
        "clip_mask": None,
        "physics": None,
    }


def _bbox_and_pixels(alpha: np.ndarray) -> Tuple[Optional[List[int]], int]:
    ys, xs = np.nonzero(alpha > 8)
    if ys.size == 0:
        return None, 0
    return [int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1], int(ys.size)


def _anatomical_pivot(category: str, side: str, bbox: List[int], landmarks: Dict[str, List[float]]) -> List[float]:
    x0, y0, x1, y1 = (float(v) for v in bbox)
    cx = 0.5 * (x0 + x1)
    cy = 0.5 * (y0 + y1)
    if category in ("hair_front", "hair_side", "hair_back"):
        return [round(cx, 2), round(y0 + (y1 - y0) * 0.08, 2)]
    if category == "cloth_flexible":
        return [round(cx, 2), round(y0 + (y1 - y0) * 0.05, 2)]
    if category in ("head_base", "neck"):
        return landmarks.get("neck_pivot", [round(cx, 2), round(y1, 2)])
    if category in ("arm_upper", "arm_lower"):
        # Root at upper inner corner toward torso
        px = x1 - (x1 - x0) * 0.25 if side == "right" else x0 + (x1 - x0) * 0.25
        return [round(px, 2), round(y0 + (y1 - y0) * 0.12, 2)]
    return [round(cx, 2), round(cy, 2)]


def build_character_graph(
    canvas: Tuple[int, int],
    output_dir: Path,
    layer_entries: Sequence[Dict],
    src_alpha: Optional[np.ndarray] = None,
    trimmed_by_layer: Optional[Dict[str, int]] = None,
) -> Dict:
    """Build the unified character semantic graph from disk-backed RGBA layers."""
    w, h = int(canvas[0]), int(canvas[1])
    trimmed_by_layer = trimmed_by_layer or {}
    part_records: List[Dict] = []
    bboxes: Dict[str, List[int]] = {}

    # Bring forward only matching evidence. A layer may have been repainted
    # since the last automatic run. Never infer filled pixels from source alpha.
    evidence = {}
    evidence_path = output_dir / "layer_provenance.json"
    if evidence_path.is_file() and evidence_path.stat().st_size < (48 << 20):
        try:
            book = json.loads(evidence_path.read_bytes())
            if isinstance(book,dict) and isinstance(book.get("layers"),dict):
                evidence = book["layers"]
        except (OSError,ValueError):
            pass

    # Track immediate visible overlaps, not a quadratic matrix of full-size masks.
    surface = np.zeros((h,w),dtype=np.uint32)
    overlaps = []
    for z_idx, entry in enumerate(layer_entries):
        name = entry["name"]
        path = output_dir / entry["file"]
        with Image.open(path) as im:
            pixels = np.asarray(im.convert("RGBA"))
            alpha = pixels[:,:,3]
        bbox, px_count = _bbox_and_pixels(alpha)
        if bbox is None:
            continue
        if entry.get("visible",True) and entry.get("opacity",255)>0 and alpha.shape==surface.shape:
            area = np.s_[bbox[1]:bbox[3],bbox[0]:bbox[2]]
            occupied = alpha[area]>8
            top = surface[area]
            counts_below = np.bincount(top[occupied])
            for idx in np.flatnonzero(counts_below):
                if idx:
                    overlaps.append({"behind":layer_entries[idx-1]["name"],"ahead":name,
                                     "pixels":int(counts_below[idx])})
            top[occupied]=z_idx+1
        bboxes[name.lower()] = bbox
        meta = classify_semantic_part(name)
        orig_px = int(((alpha > 8) & src_alpha).sum()) if src_alpha is not None else px_count
        counts = {"pixel_count": px_count, "support_overlap_px": orig_px if src_alpha is not None else None,
                  "trimmed_spill_px": int(trimmed_by_layer.get(name, 0)), "verified": False,
                  "original_px": None, "amodal_px": None, "derived_px": None}
        previous = evidence.get(name)
        if (isinstance(previous, dict) and previous.get("rgba_checksum") == hashlib.sha256(pixels.tobytes()).hexdigest()
                and isinstance(previous.get("pixel_evidence"),dict)):
            p = previous["pixel_evidence"]
            values = [p.get(key) for key in ("source_pixels","fill_pixels","derived_pixels")]
            if all(type(n) is int and n>=0 for n in values) and sum(values)==previous.get("pixel_count"):
                counts.update(verified=True,original_px=values[0],amodal_px=values[1],derived_px=values[2],
                              source_count_alpha=previous.get("pixel_count"),method=p.get("completion_method"))
        part_records.append(
            {
                "semantic_id": name,
                "file": entry["file"],
                "z_index": z_idx,
                "visible": bool(entry.get("visible", True)),
                "opacity": int(entry.get("opacity", 255)),
                "bbox": bbox,
                "bbox_norm": [
                    round(bbox[0] / max(1, w), 5),
                    round(bbox[1] / max(1, h), 5),
                    round(bbox[2] / max(1, w), 5),
                    round(bbox[3] / max(1, h), 5),
                ],
                "category": meta["category"],
                "side": meta["side"],
                "depth_z": meta["depth_z"],
                "rigidity": meta["rigidity"],
                "parent_id": meta["parent_id"],
                "clip_mask": meta["clip_mask"],
                "physics_chain": meta["physics"],
                "provenance": counts,
            }
        )

    # Derive canonical anatomical landmarks from real detected part bboxes
    face = bboxes.get("face")
    if face is None:
        # fallback to head_base category
        for rec in part_records:
            if rec["category"] == "head_base":
                face = rec["bbox"]
                break
    if face is None:
        face = [int(w * 0.38), int(h * 0.08), int(w * 0.62), int(h * 0.24)]

    fx0, fy0, fx1, fy1 = (float(v) for v in face)
    fw, fh = max(1.0, fx1 - fx0), max(1.0, fy1 - fy0)
    fcx, fcy = 0.5 * (fx0 + fx1), 0.5 * (fy0 + fy1)

    def _center(key: str, default: List[float]) -> List[float]:
        b = bboxes.get(key)
        if b is None:
            return default
        return [round(0.5 * (b[0] + b[2]), 2), round(0.5 * (b[1] + b[3]), 2)]

    eye_l = _center("irides_left", _center("eyewhite_left", [round(fcx + fw * 0.24, 2), round(fy0 + fh * 0.48, 2)]))
    eye_r = _center("irides_right", _center("eyewhite_right", [round(fcx - fw * 0.24, 2), round(fy0 + fh * 0.48, 2)]))
    nose = _center("nose", [round(fcx, 2), round(fy0 + fh * 0.63, 2)])
    mouth = _center("mouth", _center("lip_upper", [round(fcx, 2), round(fy0 + fh * 0.78, 2)]))
    neck_box = bboxes.get("neck")
    neck_pivot = (
        [round(0.5 * (neck_box[0] + neck_box[2]), 2), round(float(neck_box[3]), 2)]
        if neck_box is not None
        else [round(fcx, 2), round(fy1 + fh * 0.14, 2)]
    )

    # Detect character proportion type (chibi vs standard vs bust) from actual body span
    all_y0 = min(r["bbox"][1] for r in part_records) if part_records else 0
    all_y1 = max(r["bbox"][3] for r in part_records) if part_records else h
    body_h = max(1.0, float(all_y1 - all_y0))
    head_ratio = fh / body_h
    if head_ratio >= 0.24:
        proportion = "chibi"
    elif "legs" not in {r["category"] for r in part_records}:
        proportion = "bust"
    else:
        proportion = "standard"

    torso_box = bboxes.get("clothes_top")
    waist_y = round(float(torso_box[3]), 2) if torso_box is not None else round(all_y0 + body_h * 0.52, 2)

    landmarks = {
        "face_bbox": [round(fx0, 2), round(fy0, 2), round(fx1, 2), round(fy1, 2)],
        "face_center": [round(fcx, 2), round(fcy, 2)],
        "eye_l_center": eye_l,
        "eye_r_center": eye_r,
        "nose_center": nose,
        "mouth_center": mouth,
        "neck_pivot": neck_pivot,
        "waist_y": [round(fcx, 2), waist_y],
    }

    for rec in part_records:
        piv = _anatomical_pivot(rec["category"], rec["side"], rec["bbox"], landmarks)
        rec["pivot"] = piv
        rec["pivot_norm"] = [round(piv[0] / max(1, w), 5), round(piv[1] / max(1, h), 5)]

    return {
        "landmark_sources": {
            "face": "layer" if any(p["category"]=="head_base" for p in part_records) else "estimate",
            "neck": "layer" if neck_box else "estimate",
            "mouth": "layer" if "mouth" in bboxes or "lip_upper" in bboxes else "estimate",
            "nose": "layer" if "nose" in bboxes else "estimate",
        },
        "schema_version": SCHEMA_VERSION,
        "canvas": [w, h],
        "proportion_type": proportion,
        "head_to_body_ratio": round(head_ratio, 4),
        "landmarks": landmarks,
        "overlaps": overlaps,
        "part_count": len(part_records),
        "parts": part_records,
    }


def write_character_graph(path: Path, graph: Dict) -> None:
    path.write_text(json.dumps(graph, ensure_ascii=False, indent=2), encoding="utf-8")
