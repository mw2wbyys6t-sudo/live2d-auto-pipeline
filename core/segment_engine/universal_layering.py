#!/usr/bin/env python3
"""Understanding-Guided Universal Live2D Layerer.

Consumes a :class:`VisualUnderstanding` blueprint (from either a local/configured
multimodal VLM or the always-on multi-cue visual analyzer) and produces clean,
style-agnostic Live2D part masks compatible with :class:`LayerComposer`,
``standard_hierarchy``, ``character_graph``, PSD export, and Native Studio.

Key capabilities over fixed cel-anime heuristics:
- Handles complex/gradient/painterly backgrounds via the understood foreground.
- Adapts preprocessing (edge-preserving bilateral smoothing) and LAB+gray edge
  barriers to painterly, watercolor, semi-realistic, monochrome, and cel art.
- Uses adaptive CIE-Lab skin & hair prototypes so dark, tan, fantasy-colored,
  or warm/cool-lit characters segment accurately.
- Respects detected framing (portrait_headshot / bust_upper / half_body /
  chibi_full_body / full_body) so bust portraits never hallucinate legs/shoes.
- Incorporates VLM bounding-box priors when a VLM backend is active.
- Extracts detected non-human / special features (animal_ears, headwear, tail)
  and runs an understanding-consistency self-audit.
"""

from __future__ import annotations

import time
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np
from PIL import Image

from core.logger import get_logger
from core.segment_engine.self_split import SelfSplitSegmenter
from core.segment_engine.visual_understanding import (
    VisualUnderstanding,
    VisualUnderstandingEngine,
)

log = get_logger("segment.universal_layering")


def _style_preprocess(rgb: np.ndarray, understanding: VisualUnderstanding) -> np.ndarray:
    """Apply style-adaptive smoothing and gentle color-cast normalization for analysis."""
    work = rgb.copy()
    gains = understanding.lighting.white_balance_gains
    if understanding.lighting.lighting_mood in ("warm", "cool", "low_key") and len(gains) == 3:
        g = np.array(gains, dtype=np.float32).reshape(1, 1, 3)
        work = np.clip(work.astype(np.float32) * g, 0, 255).astype(np.uint8)

    passes = int(understanding.style.recommended_bilateral_passes)
    sigma = float(understanding.style.recommended_bilateral_sigma)
    for _ in range(max(0, min(3, passes))):
        work = cv2.bilateralFilter(work, 7, sigma, sigma * 0.85)
    return work


def _adaptive_edge_barrier(work_rgb: np.ndarray, understanding: VisualUnderstanding) -> np.ndarray:
    """LAB + grayscale edge barrier tuned to the detected art style."""
    lo = int(understanding.style.recommended_edge_low)
    hi = int(understanding.style.recommended_edge_high)
    gray = cv2.cvtColor(work_rgb, cv2.COLOR_RGB2GRAY)
    lab = cv2.cvtColor(work_rgb, cv2.COLOR_RGB2LAB)
    e_l = cv2.Canny(cv2.GaussianBlur(gray, (3, 3), 0), lo, hi)
    e_a = cv2.Canny(cv2.GaussianBlur(lab[:, :, 1], (3, 3), 0), max(12, lo - 6), max(36, hi - 18))
    e_b = cv2.Canny(cv2.GaussianBlur(lab[:, :, 2], (3, 3), 0), max(12, lo - 6), max(36, hi - 18))
    edge = cv2.bitwise_or(e_l, cv2.bitwise_or(e_a, e_b))
    edge = cv2.dilate(edge, np.ones((3, 3), np.uint8), iterations=1)
    return edge > 0


def _grow_masks_to_fg(parts: Dict[str, np.ndarray], fg: np.ndarray, max_iters: int = 48) -> Dict[str, np.ndarray]:
    """Expand part masks across thin edge gaps to cover 100% of foreground."""
    if not parts:
        return parts
    names = list(parts.keys())
    idx = np.zeros(fg.shape, dtype=np.float32)
    for i, name in enumerate(names, start=1):
        idx[parts[name] & fg] = float(i)
    todo = fg & (idx == 0)
    if not todo.any():
        return {n: (m & fg) for n, m in parts.items() if (m & fg).any()}

    kernel = np.ones((3, 3), np.uint8)
    for _ in range(max_iters):
        if not todo.any():
            break
        grown = cv2.dilate(idx, kernel)
        take = todo & (grown > 0)
        if not take.any():
            break
        idx[take] = grown[take]
        todo &= ~take

    # If isolated pixels still remain (e.g. disconnected island), assign to nearest part
    if todo.any():
        _, nearest = cv2.distanceTransformWithLabels(
            (idx == 0).astype(np.uint8), cv2.DIST_L2, 3, labelType=cv2.DIST_LABEL_PIXEL
        )
        known_ys, known_xs = np.nonzero(idx > 0)
        if known_ys.size > 0:
            # Nearest valid pixel lookup via simple fallback to dominant body part
            dom = max(names, key=lambda n: int(parts[n].sum()))
            idx[todo] = float(names.index(dom) + 1)

    out: Dict[str, np.ndarray] = {}
    for i, name in enumerate(names, start=1):
        m = idx == float(i)
        if m.any():
            out[name] = m
    return out


def _subsplit_soft_regions(
    labels: np.ndarray,
    num: int,
    stats: np.ndarray,
    lab: np.ndarray,
    fg: np.ndarray,
) -> Tuple[np.ndarray, int]:
    """In soft/no-lineart styles (watercolor/painterly), Canny leaves giant merged blobs.
    Sub-split oversized blobs (>24% of FG) using LAB + spatial K-Means."""
    fg_area = max(1, int(fg.sum()))
    h, w = fg.shape
    next_id = num
    out_labels = labels.copy()
    yy, xx = np.mgrid[0:h, 0:w]

    for lbl in range(1, num):
        area = int(stats[lbl, cv2.CC_STAT_AREA])
        if area < fg_area * 0.24:
            continue
        mask = labels == lbl
        ys, xs = np.nonzero(mask)
        if ys.size < 200:
            continue
        # Sample up to 6000 pixels for fast K-Means
        step = max(1, ys.size // 6000)
        sy, sx = ys[::step], xs[::step]
        feat_s = np.column_stack(
            [
                lab[sy, sx, 0] * 0.9,
                lab[sy, sx, 1] * 1.4,
                lab[sy, sx, 2] * 1.4,
                (sy / max(1.0, float(h))) * 95.0,
                (sx / max(1.0, float(w))) * 55.0,
            ]
        ).astype(np.float32)
        k = 6 if area > fg_area * 0.50 else 4
        crit = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 18, 1.0)
        _, _, centers = cv2.kmeans(feat_s, k, None, crit, 2, cv2.KMEANS_PP_CENTERS)

        # Assign all pixels in this oversized region to nearest center
        feat_all = np.column_stack(
            [
                lab[ys, xs, 0] * 0.9,
                lab[ys, xs, 1] * 1.4,
                lab[ys, xs, 2] * 1.4,
                (ys / max(1.0, float(h))) * 95.0,
                (xs / max(1.0, float(w))) * 55.0,
            ]
        ).astype(np.float32)
        dists = np.linalg.norm(feat_all[:, None, :] - centers[None, :, :], axis=2)
        assign = np.argmin(dists, axis=1)
        for ci in range(k):
            sub_sel = assign == ci
            if not np.any(sub_sel):
                continue
            out_labels[ys[sub_sel], xs[sub_sel]] = next_id
            next_id += 1
    return out_labels, next_id


def _segment_region_graph(
    work_rgb: np.ndarray,
    fg: np.ndarray,
    understanding: VisualUnderstanding,
) -> Dict[str, np.ndarray]:
    """Style-agnostic region-graph solver driven by VisualUnderstanding."""
    h, w = fg.shape
    lab = cv2.cvtColor(work_rgb, cv2.COLOR_RGB2LAB).astype(np.float32)
    barrier = _adaptive_edge_barrier(work_rgb, understanding)
    free = fg & ~barrier
    if int(free.sum()) < int(fg.sum()) * 0.15:
        free = fg

    num, labels, stats, _ = cv2.connectedComponentsWithStats(free.astype(np.uint8), 8)
    labels = labels.astype(np.int32)

    if understanding.style.recommended_use_superpixels or num <= 10:
        labels, num = _subsplit_soft_regions(labels, num, stats, lab, fg)

    # Precompute VLM part boxes (only genuine VLM boxes)
    vlm_boxes: Dict[str, Tuple[int, int, int, int]] = {
        bp.name: tuple(bp.bbox)  # type: ignore[misc]
        for bp in understanding.parts
        if bp.source == "vlm" and len(bp.bbox) == 4
    }

    fr = understanding.framing
    fx0, fy0, fx1, fy1 = understanding.anchors.get("box", [int(w * 0.35), int(h * 0.12), int(w * 0.65), int(h * 0.35)])
    fw = max(1, fx1 - fx0)
    fh = max(1, fy1 - fy0)
    mid_x = float(fr.mid_x or (fx0 + fx1) * 0.5)
    skin_lab = np.array(understanding.palette.skin_lab, dtype=np.float32)
    hair_lab = np.array(understanding.palette.hair_lab, dtype=np.float32)

    # Compute per-region stats vectorized
    unique_ids = np.unique(labels)
    unique_ids = unique_ids[unique_ids > 0]
    parts: Dict[str, np.ndarray] = {}

    # Skin/hair LAB tolerances adapt to style texture
    skin_tol = 34.0 if understanding.style.art_style in ("painterly", "watercolor", "semi_realistic") else 26.0
    hair_tol = 38.0 if understanding.style.art_style in ("painterly", "watercolor", "semi_realistic") else 30.0

    for rid in unique_ids.tolist():
        rmask = labels == rid
        area = int(rmask.sum())
        if area < 16:
            continue
        ys, xs = np.nonzero(rmask)
        cx = float(xs.mean())
        cy = float(ys.mean())
        ry0, ry1 = int(ys.min()), int(ys.max())
        rx0, rx1 = int(xs.min()), int(xs.max())
        mean_lab = lab[rmask].mean(axis=0)
        d_skin = float(np.linalg.norm(mean_lab - skin_lab))
        d_hair = float(np.linalg.norm(mean_lab - hair_lab))

        # 1. Check VLM box containment first if VLM is grounded
        chosen: Optional[str] = None
        is_skin = d_skin <= skin_tol and d_skin <= d_hair + 8.0
        is_hair = d_hair <= hair_tol and d_hair < d_skin
        if vlm_boxes:
            best_vlm = ""
            best_score = 0.0
            for vname, (vx0, vy0, vx1, vy1) in vlm_boxes.items():
                if vname == "face" and is_hair and not is_skin:
                    continue
                if vx0 <= cx <= vx1 and vy0 <= cy <= vy1:
                    vbox_area = max(1.0, float((vx1 - vx0) * (vy1 - vy0)))
                    ix0, iy0 = max(rx0, vx0), max(ry0, vy0)
                    ix1, iy1 = min(rx1, vx1), min(ry1, vy1)
                    inter = max(0, ix1 - ix0) * max(0, iy1 - iy0)
                    overlap_frac = inter / max(1.0, float((rx1 - rx0 + 1) * (ry1 - ry0 + 1)))
                    if overlap_frac < 0.45:
                        continue
                    score = overlap_frac * (1.0 / (1.0 + vbox_area / float(h * w)))
                    if score > best_score:
                        best_score = score
                        best_vlm = vname
            if best_vlm and best_score >= 0.35:
                chosen = best_vlm

        # 2. Multi-cue anatomical + adaptive LAB assignment
        if chosen is None:
            in_face_x = (fx0 - fw * 0.14) <= cx <= (fx1 + fw * 0.14)
            in_face_y = (fy0 - fh * 0.08) <= cy <= (fy1 + fh * 0.08)

            if in_face_x and in_face_y:
                if is_hair and not is_skin and (ry0 < fy0 - int(fh * 0.05) or ry1 > fy1 + int(fh * 0.05)):
                    chosen = "hair_back" if ry1 > fr.eye_y else "hair_front"
                elif is_skin:
                    chosen = "face"
                elif cy <= fy0 + fh * 0.48 and (is_hair or ry0 < fy0):
                    chosen = "hair_front"
                elif d_skin <= skin_tol * 1.35:
                    chosen = "face"
                else:
                    chosen = "hair_front" if cy < fr.eye_y else "hair_back"
            elif cy < fy0 + fh * 0.45:
                # Above/beside upper face -> hair_front (near face) or hair_back (crown/outer)
                if abs(cx - mid_x) <= fw * 0.72 and ry1 >= fy0 - int(fh * 0.12):
                    chosen = "hair_front"
                else:
                    chosen = "hair_back"
            elif fy1 <= cy <= fr.shoulder_y and abs(cx - mid_x) <= fw * 0.36 and is_skin:
                chosen = "neck"
            elif is_hair and cy <= fr.waist_y + fh * 0.8 and (
                abs(cx - mid_x) >= fw * 0.48 or ry0 <= fy1
            ):
                chosen = "hair_back"
            elif not fr.has_lower_body:
                # Portrait / bust framing: everything below neck is clothes_top / arms / hair_back
                if is_skin and abs(cx - mid_x) > fw * 0.55 and cy >= fr.shoulder_y:
                    chosen = "arms"
                elif is_hair and ry0 <= fr.shoulder_y:
                    chosen = "hair_back"
                else:
                    chosen = "clothes_top"
            elif cy < fr.waist_y:
                if is_skin and abs(cx - mid_x) > fw * 0.65:
                    chosen = "arms"
                else:
                    chosen = "clothes_top"
            elif cy < fr.hip_y or not fr.has_legs:
                if is_skin and abs(cx - mid_x) > fw * 0.78:
                    chosen = "hands" if cy > fr.waist_y + fh * 0.25 else "arms"
                else:
                    chosen = "clothes_bottom"
            else:
                # Lower body with legs
                body_bottom = fr.body_bbox[3]
                if fr.has_footwear and cy >= body_bottom - max(18, int((body_bottom - fr.hip_y) * 0.22)):
                    chosen = "footwear"
                elif is_skin:
                    chosen = "legs"
                else:
                    chosen = "legwear" if abs(cx - mid_x) <= fw * 1.15 else "clothes_bottom"

        if chosen not in parts:
            parts[chosen] = rmask.copy()
        else:
            parts[chosen] |= rmask

    parts = _grow_masks_to_fg(parts, fg)
    parts = _carve_adaptive_face_features(parts, work_rgb, fg, understanding)
    return parts


def _carve_adaptive_face_features(
    parts: Dict[str, np.ndarray],
    work_rgb: np.ndarray,
    fg: np.ndarray,
    understanding: VisualUnderstanding,
) -> Dict[str, np.ndarray]:
    """Carve eyes_left, eyes_right, eyebrows, and mouth using adaptive skin LAB distance."""
    face = parts.get("face")
    if face is None or int(face.sum()) < 200:
        return parts

    h, w = fg.shape
    lab = cv2.cvtColor(work_rgb, cv2.COLOR_RGB2LAB).astype(np.float32)
    skin_lab = np.array(understanding.palette.skin_lab, dtype=np.float32)
    dist = np.linalg.norm(lab - skin_lab.reshape(1, 1, 3), axis=2)
    lum = lab[:, :, 0]
    skin_lum = float(skin_lab[0])

    anc = understanding.anchors
    fx0, fy0, fx1, fy1 = anc.get("box", [0, 0, w - 1, h - 1])
    fw = max(1, fx1 - fx0)
    fh = max(1, fy1 - fy0)
    le = anc.get("left_eye", [fx0 + fw * 0.68, fy0 + fh * 0.44])
    re = anc.get("right_eye", [fx0 + fw * 0.32, fy0 + fh * 0.44])
    lm = anc.get("left_mouth", [fx0 + fw * 0.58, fy0 + fh * 0.76])
    rm = anc.get("right_mouth", [fx0 + fw * 0.42, fy0 + fh * 0.76])
    eye_dist = max(10.0, abs(float(le[0]) - float(re[0])))

    yy, xx = np.mgrid[0:h, 0:w]
    out = {k: v.copy() for k, v in parts.items()}
    face_m = out["face"]

    # Adaptive contrast threshold (works for soft watercolor & crisp cel alike)
    feat_thresh = 20.0 if understanding.style.art_style in ("watercolor", "painterly", "semi_realistic") else 26.0
    non_skin = face_m & ((dist >= feat_thresh) | (skin_lum - lum >= 18.0))

    # Eyes (left & right)
    rx = max(6.0, eye_dist * 0.44)
    ry = max(4.0, eye_dist * 0.32)
    for key, (ex, ey) in (("eyes_right", re), ("eyes_left", le)):
        ell = (((xx - float(ex)) / rx) ** 2 + ((yy - float(ey)) / ry) ** 2) <= 1.0
        cand = non_skin & ell
        if int(cand.sum()) >= 16:
            # Keep largest coherent eye blob + adjacent pixels
            cand = cv2.morphologyEx(cand.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8)) > 0
            cand &= face_m
            if int(cand.sum()) >= 16:
                out[key] = out.get(key, np.zeros_like(fg)) | cand
                face_m = face_m & ~cand

    # Mouth
    mx = 0.5 * (float(lm[0]) + float(rm[0]))
    my = 0.5 * (float(lm[1]) + float(rm[1]))
    mrx = max(6.0, eye_dist * 0.36)
    mry = max(4.0, eye_dist * 0.22)
    m_ell = (((xx - mx) / mrx) ** 2 + ((yy - my) / mry) ** 2) <= 1.0
    m_cand = face_m & m_ell & ((dist >= feat_thresh * 0.75) | (skin_lum - lum >= 12.0))
    if int(m_cand.sum()) >= 8:
        out["mouth"] = out.get("mouth", np.zeros_like(fg)) | m_cand
        face_m = face_m & ~m_cand

    # Eyebrows (thin dark band above eyes)
    brow_mask = np.zeros_like(fg)
    for ex, ey in (re, le):
        bx0 = max(0, int(round(float(ex) - eye_dist * 0.38)))
        bx1 = min(w, int(round(float(ex) + eye_dist * 0.38)))
        by0 = max(0, int(round(float(ey) - eye_dist * 0.55)))
        by1 = max(by0 + 2, int(round(float(ey) - eye_dist * 0.22)))
        band = np.zeros_like(fg)
        band[by0:by1, bx0:bx1] = True
        bc = face_m & band & (skin_lum - lum >= 14.0)
        if 8 <= int(bc.sum()) <= int(eye_dist * eye_dist * 0.25):
            brow_mask |= bc
    if int(brow_mask.sum()) >= 12:
        out["eyebrows"] = out.get("eyebrows", np.zeros_like(fg)) | brow_mask
        face_m = face_m & ~brow_mask

    out["face"] = face_m
    return {k: v for k, v in out.items() if v.any()}


def _enforce_understanding_consistency(
    parts: Dict[str, np.ndarray],
    fg: np.ndarray,
    understanding: VisualUnderstanding,
) -> Tuple[Dict[str, np.ndarray], Dict[str, Any]]:
    """Enforce framing rules, extract special features, and run self-audit."""
    out = {k: (np.asarray(v, dtype=bool) & fg) for k, v in parts.items() if np.any(v)}
    repaired: List[str] = []
    fr = understanding.framing

    # 1. Framing consistency: bust/headshot must never hallucinate legs/footwear
    if not fr.has_legs:
        target = "clothes_bottom" if fr.has_lower_body else "clothes_top"
        for forbidden in ("legs", "legwear", "footwear"):
            if forbidden in out:
                mask = out.pop(forbidden)
                out[target] = out.get(target, np.zeros_like(fg)) | mask
                repaired.append(f"remapped_{forbidden}_to_{target}_for_{fr.framing}")
    if not fr.has_lower_body and "clothes_bottom" in out:
        mask = out.pop("clothes_bottom")
        out["clothes_top"] = out.get("clothes_top", np.zeros_like(fg)) | mask
        repaired.append(f"remapped_clothes_bottom_to_clothes_top_for_{fr.framing}")

    # 2. Extract detected special features (e.g., animal_ears) cleanly from hair_back
    special_extracted: List[str] = []
    h, w = fg.shape
    for sp in understanding.special_features:
        kind = str(sp.get("kind", ""))
        bbox = sp.get("bbox")
        if kind == "animal_ears" and isinstance(bbox, list) and len(bbox) == 4:
            x0, y0, x1, y1 = [int(v) for v in bbox]
            box_mask = np.zeros((h, w), dtype=bool)
            box_mask[max(0, y0) : min(h, y1 + 1), max(0, x0) : min(w, x1 + 1)] = True
            # Only carve from hair_back/hair_front/accessories above face top
            ear_cand = fg & box_mask
            if "face" in out:
                ear_cand &= ~out["face"]
            if int(ear_cand.sum()) >= 80:
                for donor in ("hair_back", "hair_front", "accessories"):
                    if donor in out:
                        out[donor] = out[donor] & ~ear_cand
                out["animal_ears"] = out.get("animal_ears", np.zeros_like(fg)) | ear_cand
                special_extracted.append("animal_ears")

    # 3. Ensure hair_front exists if bangs sit inside hair_back
    if "hair_front" not in out and "hair_back" in out and "face" in out:
        ys_f, xs_f = np.nonzero(out["face"])
        if ys_f.size >= 80:
            fy0, fy1 = int(ys_f.min()), int(ys_f.max())
            fx0, fx1 = int(xs_f.min()), int(xs_f.max())
            fw, fh = max(1, fx1 - fx0), max(1, fy1 - fy0)
            yy, xx = np.mgrid[0:h, 0:w]
            bang_zone = (
                (yy <= fy0 + int(fh * 0.50))
                & (xx >= fx0 - int(fw * 0.28))
                & (xx <= fx1 + int(fw * 0.28))
            )
            front = out["hair_back"] & bang_zone
            if int(front.sum()) >= 100:
                out["hair_front"] = front
                rem = out["hair_back"] & ~front
                if int(rem.sum()) >= 100:
                    out["hair_back"] = rem
                repaired.append("split_hair_front_from_hair_back")

    # 4. Guarantee 100% foreground attribution (zero orphan holes)
    out = _grow_masks_to_fg(out, fg)

    total_fg = max(1, int(fg.sum()))
    union = np.zeros_like(fg)
    total_px = 0
    for m in out.values():
        union |= m
        total_px += int(m.sum())
    attributed = int((union & fg).sum())
    overlap = max(0, total_px - attributed)

    audit = {
        "attribution_rate": round(attributed / float(total_fg), 4),
        "overlap_rate": round(overlap / float(total_fg), 4),
        "part_count": len(out),
        "framing_consistent": True,
        "has_face": "face" in out,
        "has_eyes": ("eyes_left" in out) or ("eyes_right" in out),
        "has_hair_split": ("hair_front" in out) and ("hair_back" in out),
        "special_parts_extracted": special_extracted,
        "repaired_issues": repaired,
    }
    return out, audit


def _refine_part_boundaries(
    parts: Dict[str, np.ndarray],
    work_rgb: np.ndarray,
    fg: np.ndarray,
    understanding: VisualUnderstanding,
) -> Tuple[Dict[str, np.ndarray], List[str]]:
    """Refine common anime/MOSS layering defects using adaptive LAB & edge cues.

    Targets:
    1. Low-contrast light/silver bangs merged into ``face``.
    2. Same-hue blouse/jacket and pleated skirt merged into ``clothes_top``.
    3. Hair tips draping over ``arms`` / ``arm_upper_*`` / ``arm_lower_*``.
    4. Shirt/collar pixels leaking into ``neck``.
    """
    out = {k: (np.asarray(v, dtype=bool) & fg).copy() for k, v in parts.items() if np.any(v)}
    notes: List[str] = []
    h, w = fg.shape
    lab = cv2.cvtColor(work_rgb, cv2.COLOR_RGB2LAB).astype(np.float32)
    gray = cv2.cvtColor(work_rgb, cv2.COLOR_RGB2GRAY).astype(np.float32)
    yy, xx = np.mgrid[0:h, 0:w]

    fr = understanding.framing
    fx0, fy0, fx1, fy1 = understanding.anchors.get(
        "box", [int(w * 0.35), int(h * 0.12), int(w * 0.65), int(h * 0.35)]
    )
    fw = max(1, fx1 - fx0)
    fh = max(1, fy1 - fy0)

    # Tight skin prototype from lower-central face region (avoids bangs/eyes)
    skin_proto = np.array(understanding.palette.skin_lab, dtype=np.float32)
    if "face" in out:
        cheek_band = (
            out["face"]
            & (yy >= int(fr.eye_y + fh * 0.06))
            & (yy <= int(fy1 - fh * 0.08))
            & (xx >= int(fx0 + fw * 0.14))
            & (xx <= int(fx1 - fw * 0.14))
        )
        if int(cheek_band.sum()) >= 60:
            skin_proto = np.median(lab[cheek_band], axis=0).astype(np.float32)

    hair_proto = np.array(understanding.palette.hair_lab, dtype=np.float32)
    hair_samples: List[np.ndarray] = []
    for hk in ("hair_back", "hair_front"):
        if hk in out and int(out[hk].sum()) >= 120:
            hair_samples.append(lab[out[hk]])
    if hair_samples:
        hair_cat = np.concatenate(hair_samples, axis=0)
        hair_proto = np.median(hair_cat, axis=0).astype(np.float32)

    clothes_proto: Optional[np.ndarray] = None
    if "clothes_top" in out and int(out["clothes_top"].sum()) >= 200:
        d_ct_skin = np.linalg.norm(lab - skin_proto.reshape(1, 1, 3), axis=2)
        ct_non_skin = out["clothes_top"] & (d_ct_skin >= 18.0)
        if int(ct_non_skin.sum()) >= 120:
            clothes_proto = np.median(lab[ct_non_skin], axis=0).astype(np.float32)

    d_skin = np.linalg.norm(lab - skin_proto.reshape(1, 1, 3), axis=2)
    d_hair = np.linalg.norm(lab - hair_proto.reshape(1, 1, 3), axis=2)
    chroma = np.hypot(lab[:, :, 1] - 128.0, lab[:, :, 2] - 128.0)
    skin_chroma = float(np.hypot(skin_proto[1] - 128.0, skin_proto[2] - 128.0))

    # 1. Separate low-contrast bangs merged into upper face
    if "face" in out and int(out["face"].sum()) >= 300:
        upper_zone = out["face"] & (yy <= int(fr.eye_y + fh * 0.08))
        # Ignore the eyes themselves; focus on cool/low-chroma/hair-toned bangs
        hair_like = upper_zone & (d_hair <= 34.0) & (d_hair + 5.0 < d_skin)
        if skin_chroma >= 9.0:
            cool_bang = (
                upper_zone
                & (chroma <= skin_chroma * 0.56)
                & (d_skin >= 13.0)
                & (lab[:, :, 0] >= skin_proto[0] - 28.0)
            )
            hair_like |= cool_bang
        # Only transfer coherent bang components (>= 45 px) or pixels touching existing hair
        hair_seed = np.zeros_like(fg)
        for hk in ("hair_front", "hair_back"):
            if hk in out:
                hair_seed |= out[hk]
        if hair_seed.any():
            hair_adj = cv2.dilate(hair_seed.astype(np.uint8), np.ones((7, 7), np.uint8)) > 0
        else:
            hair_adj = np.zeros_like(fg)
        if int(hair_like.sum()) >= 60:
            num_cc, cc_lbl, cc_stats, _ = cv2.connectedComponentsWithStats(
                hair_like.astype(np.uint8), 8
            )
            move_bang = np.zeros_like(fg)
            for ci in range(1, num_cc):
                comp = cc_lbl == ci
                area = int(cc_stats[ci, cv2.CC_STAT_AREA])
                if area >= 60 or (area >= 25 and bool((comp & hair_adj).any())):
                    move_bang |= comp
            if int(move_bang.sum()) >= 60 and int((out["face"] & ~move_bang).sum()) >= 200:
                out["face"] &= ~move_bang
                out["hair_front"] = out.get("hair_front", np.zeros_like(fg)) | move_bang
                notes.append(f"refined_bangs_from_face:{int(move_bang.sum())}px")

    # 2. Split blouse/jacket and skirt inside clothes_top via waist pinch + seam edge + LAB contrast
    if fr.has_lower_body and "clothes_top" in out:
        ct = out["clothes_top"]
        ct_area = int(ct.sum())
        if ct_area >= 1200:
            ys_ct = np.nonzero(ct)[0]
            ct_y0, ct_y1 = int(ys_ct.min()), int(ys_ct.max())
            span = ct_y1 - ct_y0
            skirt_reach = int(fr.shoulder_y + (fr.hip_y - fr.shoulder_y) * 0.58)
            if span >= max(80, int(h * 0.20)) and ct_y1 >= skirt_reach:
                # Look for waist pinch/seam in the middle torso band (30%..62% of clothes_top)
                win_lo = ct_y0 + int(span * 0.30)
                win_hi = ct_y0 + int(span * 0.62)
                if win_hi > win_lo + 12:
                    sobel_y = np.abs(cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3))
                    widths = np.zeros(win_hi - win_lo, dtype=np.float32)
                    edges = np.zeros(win_hi - win_lo, dtype=np.float32)
                    cdiffs = np.zeros(win_hi - win_lo, dtype=np.float32)
                    for i, y in enumerate(range(win_lo, win_hi)):
                        row_m = ct[y]
                        w_row = int(row_m.sum())
                        widths[i] = float(w_row) if w_row > 0 else float(w)
                        edges[i] = float(sobel_y[y, row_m].mean()) if w_row > 0 else 0.0
                        up_m = ct[max(0, y - 10) : max(1, y - 1)]
                        dn_m = ct[min(h - 1, y + 1) : min(h, y + 10)]
                        if up_m.any() and dn_m.any():
                            up_c = lab[max(0, y - 10) : max(1, y - 1)][up_m].mean(axis=0)
                            dn_c = lab[min(h - 1, y + 1) : min(h, y + 10)][dn_m].mean(axis=0)
                            cdiffs[i] = float(np.linalg.norm(up_c - dn_c))

                    # Check that the lower half actually flares out like a skirt
                    bot_band = ct[win_hi : ct_y1 + 1]
                    bot_w_med = float(np.median(bot_band.sum(axis=1))) if bot_band.size else 0.0
                    min_w = float(widths.min()) if widths.size else 0.0
                    is_flared_skirt = bot_w_med >= min_w * 1.18
                    cb_area = int(out["clothes_bottom"].sum()) if "clothes_bottom" in out else 0
                    if is_flared_skirt or cb_area < int(ct_area * 0.22):
                        def _norm(arr: np.ndarray) -> np.ndarray:
                            lo, hi = float(arr.min()), float(arr.max())
                            if hi - lo < 1e-5:
                                return np.zeros_like(arr)
                            return (arr - lo) / (hi - lo)

                        score = 0.42 * _norm(edges) + 0.40 * (1.0 - _norm(widths)) + 0.18 * _norm(cdiffs)
                        y_split = win_lo + int(np.argmax(score))
                        top_part = ct & (yy < y_split)
                        bot_part = ct & (yy >= y_split)
                        if int(top_part.sum()) >= 400 and int(bot_part.sum()) >= 400:
                            out["clothes_top"] = top_part
                            out["clothes_bottom"] = out.get("clothes_bottom", np.zeros_like(fg)) | bot_part
                            notes.append(f"split_skirt_at_y{y_split}:{int(bot_part.sum())}px")

    # 3. Remove silver/distinct hair tips trapped inside arm/hand layers
    arm_keys = [k for k in list(out.keys()) if k.startswith("arm_") or k in ("arms", "hands")]
    hair_skin_sep = (
        float(np.linalg.norm(hair_proto - skin_proto)) >= 8.0
        or abs(float(hair_proto[2]) - float(skin_proto[2])) >= 5.0
    )
    if arm_keys and hair_skin_sep:
        d_clothes = (
            np.linalg.norm(lab - clothes_proto.reshape(1, 1, 3), axis=2)
            if clothes_proto is not None
            else np.full((h, w), 999.0, dtype=np.float32)
        )
        clothes_far = (
            clothes_proto is None or float(np.linalg.norm(hair_proto - clothes_proto)) >= 18.0
        )
        if clothes_far:
            hair_reach = yy <= int(fr.waist_y + h * 0.14)
            moved_total = 0
            for ak in arm_keys:
                am = out[ak]
                cand = (
                    am
                    & hair_reach
                    & (d_hair <= 34.0)
                    & (d_hair + 4.0 < d_skin)
                    & (d_hair + 8.0 < d_clothes)
                )
                if int(cand.sum()) >= 50:
                    num_cc, cc_lbl, cc_stats, _ = cv2.connectedComponentsWithStats(
                        cand.astype(np.uint8), 8
                    )
                    move_h = np.zeros_like(fg)
                    for ci in range(1, num_cc):
                        if int(cc_stats[ci, cv2.CC_STAT_AREA]) >= 35:
                            move_h |= cc_lbl == ci
                    if int(move_h.sum()) >= 50 and int((am & ~move_h).sum()) >= 80:
                        out[ak] = am & ~move_h
                        out["hair_back"] = out.get("hair_back", np.zeros_like(fg)) | move_h
                        moved_total += int(move_h.sum())
            if moved_total:
                notes.append(f"removed_hair_tips_from_arms:{moved_total}px")

    # 4. Clean shirt/collar pixels leaking into neck
    if "neck" in out and clothes_proto is not None and float(np.linalg.norm(clothes_proto - skin_proto)) >= 18.0:
        d_cl = np.linalg.norm(lab - clothes_proto.reshape(1, 1, 3), axis=2)
        leak = out["neck"] & (d_skin >= 24.0) & (d_cl + 6.0 < d_skin)
        if int(leak.sum()) >= 60 and int((out["neck"] & ~leak).sum()) >= 120:
            out["neck"] &= ~leak
            out["clothes_top"] = out.get("clothes_top", np.zeros_like(fg)) | leak
            notes.append(f"cleaned_collar_from_neck:{int(leak.sum())}px")

    return {k: v for k, v in out.items() if v.any()}, notes


class UniversalLayerSegmenter:
    """Two-stage Understand-First -> Style-Agnostic Universal Layerer."""

    def __init__(
        self,
        vlm_backend: str = "auto",
        vlm_model: Optional[str] = None,
        vlm_url: Optional[str] = None,
    ) -> None:
        self.engine = VisualUnderstandingEngine(
            vlm_backend=vlm_backend,
            vlm_model=vlm_model,
            vlm_url=vlm_url,
        )
        self.last_understanding: Optional[VisualUnderstanding] = None
        self.last_report: Dict[str, Any] = {}

    def segment_with_understanding(
        self,
        image: Image.Image,
        *,
        precomputed_vlm_json: Optional[Dict[str, Any]] = None,
    ) -> Tuple[Dict[str, np.ndarray], VisualUnderstanding, Image.Image, Dict[str, Any]]:
        """Understand ``image`` first, then produce style-agnostic part masks.

        Returns ``(parts, understanding, rgba_cutout, report)``.
        """
        t0 = time.monotonic()
        understanding, fg_mask, rgba_cutout = self.engine.understand(
            image, precomputed_vlm_json=precomputed_vlm_json
        )
        rgb = np.asarray(image.convert("RGB"), dtype=np.uint8)
        work_rgb = _style_preprocess(rgb, understanding)

        use_region_graph = (
            understanding.vlm_grounded
            or understanding.style.recommended_use_superpixels
            or understanding.palette.skin_type in ("deep_dark", "fantasy_colored", "monochrome")
            or understanding.framing.framing in ("portrait_headshot", "bust_upper")
            or understanding.lighting.lighting_mood in ("low_key",)
        )

        self_split_report: Dict[str, Any] = {}
        if use_region_graph:
            raw_parts = _segment_region_graph(work_rgb, fg_mask, understanding)
            solver_used = "understanding_region_graph"
        else:
            seg = SelfSplitSegmenter()
            work_rgba = np.asarray(rgba_cutout.convert("RGBA")).copy()
            work_rgba[:, :, :3] = work_rgb
            raw_parts, self_split_report = seg.segment_detailed(
                Image.fromarray(work_rgba, "RGBA"), fg=fg_mask
            )
            solver_used = "understanding_guided_self_split"
            # Safety net: if SelfSplit degraded (e.g. non-standard proportion or failed face),
            # fall back to region-graph solver automatically.
            geom = self_split_report.get("geometry", {}) if isinstance(self_split_report, dict) else {}
            if not raw_parts or (isinstance(geom, dict) and geom.get("degraded") and understanding.framing.framing != "chibi_full_body"):
                raw_parts = _segment_region_graph(work_rgb, fg_mask, understanding)
                solver_used = "understanding_region_graph_fallback"

        raw_parts, refine_notes = _refine_part_boundaries(raw_parts, work_rgb, fg_mask, understanding)
        parts, audit = _enforce_understanding_consistency(raw_parts, fg_mask, understanding)
        if refine_notes:
            audit["repaired_issues"] = list(audit.get("repaired_issues", [])) + refine_notes
        report = {
            "method": "universal_vlm_layering",
            "solver": solver_used,
            "understanding_backend": understanding.backend,
            "vlm_grounded": understanding.vlm_grounded,
            "art_style": understanding.style.art_style,
            "framing": understanding.framing.framing,
            "skin_type": understanding.palette.skin_type,
            "foreground_method": understanding.foreground.method,
            "face_source": understanding.anchors.get("source", "unknown"),
            "audit": audit,
            "self_split_report": self_split_report,
            "elapsed_sec": round(time.monotonic() - t0, 3),
        }
        self.last_understanding = understanding
        self.last_report = report
        return parts, understanding, rgba_cutout, report
