"""Pixel + vector hybrid boundary, topology, curve, and mesh geometry layer.

Design contract (iron rule):
- Vector geometry (Clipper2 C++ kernel when available, OpenCV/NumPy fallback otherwise)
  is used ONLY for boundary cleanup, simplification, offset, containment/overlap
  topology, boundary-constrained point sampling, and cubic Bezier curve fitting.
- RGBA pixels are ALWAYS cut from the source image: RGB channels are copied verbatim
  from ``image_rgba[..., :3]`` and alpha is ``min(source_alpha, membership_alpha)``
  (matching :meth:`LayerComposer._extract_layer`). Vector geometry never paints
  fill colors over source pixels.

Dependencies: only NumPy, OpenCV (cv2), SciPy (Delaunay fallback), Pillow/stdlib, and
the optional ``core.cpp_core`` accelerator. Never imports GPL research tracers.
"""
from __future__ import annotations

import math
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple
from xml.etree import ElementTree as ET

import cv2
import numpy as np

from core.logger import get_logger

log = get_logger("segment.hybrid_vector")

METHOD_PIXEL = "pixel"
METHOD_OPENCV = "opencv"
METHOD_CLIPPER = "clipper"
BOUNDARY_METHODS = (METHOD_PIXEL, METHOD_OPENCV, METHOD_CLIPPER)

_METHOD_ALIASES = {
    "pixel": METHOD_PIXEL,
    "pixel_only": METHOD_PIXEL,
    "opencv": METHOD_OPENCV,
    "opencv_approx": METHOD_OPENCV,
    "opencv_approx_polydp": METHOD_OPENCV,
    "clipper": METHOD_CLIPPER,
    "clipper_hybrid": METHOD_CLIPPER,
    "hybrid_clipper_cpp": METHOD_CLIPPER,
}

RELATION_DISJOINT = 0
RELATION_CONTAINS = 1
RELATION_INSIDE = 2
RELATION_OVERLAP = 3
RELATION_ADJACENT = 4
RELATION_SELF = 5


def normalize_boundary_method(method: str) -> str:
    key = str(method).strip().lower()
    if key not in _METHOD_ALIASES:
        raise ValueError(f"Unknown boundary refine method: {method!r}; expected one of {BOUNDARY_METHODS}")
    return _METHOD_ALIASES[key]


def _cpp():
    try:
        from core import cpp_core
        return cpp_core
    except Exception:
        return None


def _signed_area(ring: np.ndarray) -> float:
    r = np.asarray(ring, dtype=np.float64)
    if r.ndim != 2 or r.shape[0] < 3:
        return 0.0
    x, y = r[:, 0], r[:, 1]
    return 0.5 * float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))


def _orient_ring(ring: np.ndarray, positive: bool) -> np.ndarray:
    r = np.asarray(ring, dtype=np.float64).reshape(-1, 2)
    area = _signed_area(r)
    if (positive and area < 0) or (not positive and area > 0):
        r = r[::-1].copy()
    return r


def _as_float01(mask: np.ndarray) -> np.ndarray:
    m = np.asarray(mask)
    if m.dtype == np.bool_:
        return m.astype(np.float32)
    mf = m.astype(np.float32)
    if mf.size and float(np.nanmax(mf)) > 1.0:
        mf = mf / 255.0
    return np.clip(mf, 0.0, 1.0)


def _rasterize_rings(rings: Sequence[np.ndarray], shape: Tuple[int, int], rule: str = "nonzero") -> np.ndarray:
    """Rasterize closed rings (outer + hole) via ROI-local winding/parity accumulation."""
    h, w = int(shape[0]), int(shape[1])
    if h <= 0 or w <= 0:
        return np.zeros((max(0, h), max(0, w)), dtype=bool)
    wind = np.zeros((h, w), dtype=np.int32)
    parity = np.zeros((h, w), dtype=np.uint8)
    use_nonzero = rule == "nonzero"
    for ring in rings:
        r = np.asarray(ring, dtype=np.float64).reshape(-1, 2)
        if r.shape[0] < 3:
            continue
        x0 = max(0, int(math.floor(float(r[:, 0].min()))) - 1)
        y0 = max(0, int(math.floor(float(r[:, 1].min()))) - 1)
        x1 = min(w, int(math.ceil(float(r[:, 0].max()))) + 2)
        y1 = min(h, int(math.ceil(float(r[:, 1].max()))) + 2)
        if x1 <= x0 or y1 <= y0:
            continue
        local = np.zeros((y1 - y0, x1 - x0), dtype=np.uint8)
        shifted = np.round(r - np.array([x0, y0], dtype=np.float64)).astype(np.int32).reshape(-1, 1, 2)
        cv2.fillPoly(local, [shifted], 1)
        if use_nonzero:
            sign = 1 if _signed_area(r) >= 0.0 else -1
            wind[y0:y1, x0:x1] += sign * local.astype(np.int32)
        else:
            parity[y0:y1, x0:x1] ^= local
    return (wind != 0) if use_nonzero else (parity != 0)


def _extract_rings_from_binary(
    binary: np.ndarray,
    *,
    min_area_px: float = 8.0,
    approx_epsilon: float = 0.0,
) -> List[np.ndarray]:
    """Extract outer/hole closed rings with consistent winding (outer +, hole -)."""
    m = np.asarray(binary, dtype=np.uint8)
    if m.ndim != 2 or not m.any():
        return []
    contours, hierarchy = cv2.findContours(m, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    if not contours:
        return []
    hier = hierarchy[0] if hierarchy is not None and len(hierarchy) else None
    rings: List[np.ndarray] = []
    for idx, c in enumerate(contours):
        if c.shape[0] < 3:
            continue
        area = abs(float(cv2.contourArea(c)))
        if area < float(min_area_px):
            continue
        pts = c.reshape(-1, 2).astype(np.float64)
        is_outer = True if hier is None else int(hier[idx][3]) == -1
        if approx_epsilon > 0.0:
            approx = cv2.approxPolyDP(c, float(approx_epsilon), True).reshape(-1, 2)
            if approx.shape[0] < 3 or abs(float(cv2.contourArea(approx))) < max(1.0, min_area_px * 0.25):
                continue
            pts = approx.astype(np.float64)
        pts = _orient_ring(pts, positive=is_outer)
        if abs(_signed_area(pts)) >= 1.0:
            rings.append(pts)
    return rings


def _dedup_ring(ring: np.ndarray) -> np.ndarray:
    r = np.asarray(ring, dtype=np.float64).reshape(-1, 2)
    if r.shape[0] == 0:
        return r
    keep = [0]
    for i in range(1, r.shape[0]):
        if float(np.sum((r[i] - r[keep[-1]]) ** 2)) > 1e-12:
            keep.append(i)
    out = r[keep]
    if out.shape[0] > 1 and float(np.sum((out[0] - out[-1]) ** 2)) <= 1e-12:
        out = out[:-1]
    return out


def _rdp_open(pts: np.ndarray, eps_sq: float) -> np.ndarray:
    n = pts.shape[0]
    if n <= 2:
        return pts.copy()
    keep = np.zeros(n, dtype=bool)
    keep[0] = keep[-1] = True
    stack = [(0, n - 1)]
    while stack:
        a, b = stack.pop()
        if b <= a + 1:
            continue
        pa, pb = pts[a], pts[b]
        seg = pb - pa
        l2 = float(np.dot(seg, seg))
        sub = pts[a + 1:b]
        if l2 < 1e-18:
            d2 = np.sum((sub - pa) ** 2, axis=1)
        else:
            t = np.clip(((sub - pa) @ seg) / l2, 0.0, 1.0)
            proj = pa + t[:, None] * seg
            d2 = np.sum((sub - proj) ** 2, axis=1)
        if d2.size == 0:
            continue
        k = int(np.argmax(d2))
        if float(d2[k]) > eps_sq:
            idx = a + 1 + k
            keep[idx] = True
            stack.append((a, idx))
            stack.append((idx, b))
    return pts[keep]


def _py_simplify_closed(ring: np.ndarray, epsilon: float) -> np.ndarray:
    r = _dedup_ring(ring)
    if r.shape[0] < 3:
        return r
    if epsilon <= 0.0 or r.shape[0] <= 4:
        return r
    d2 = np.sum((r - r[0]) ** 2, axis=1)
    k = int(np.argmax(d2))
    if k == 0:
        return r
    c1 = np.vstack([r[:k + 1]])
    c2 = np.vstack([r[k:], r[0:1]])
    r1 = _rdp_open(c1, epsilon * epsilon)
    r2 = _rdp_open(c2, epsilon * epsilon)
    out = np.vstack([r1[:-1], r2[:-1]])
    if out.shape[0] < 3:
        return r
    return _dedup_ring(out)


def _simplify_ring(ring: np.ndarray, epsilon: float) -> Tuple[np.ndarray, bool]:
    cpp = _cpp()
    if cpp is not None and epsilon >= 0.0:
        res = cpp.polygon_simplify(ring, float(epsilon))
        if res is not None and len(res) >= 3:
            return np.asarray(res, dtype=np.float64), True
    return _py_simplify_closed(ring, epsilon), False


def _union_rings(rings: Sequence[np.ndarray], shape: Tuple[int, int], min_area_px: float) -> Tuple[List[np.ndarray], bool]:
    if not rings:
        return [], True
    cpp = _cpp()
    if cpp is not None:
        res = cpp.polygons_union(rings, fill_rule="nonzero", precision=3)
        if res is not None:
            cleaned = [_orient_ring(r, _signed_area(r) >= 0.0) for r in res if len(r) >= 3 and abs(_signed_area(r)) >= min_area_px]
            return cleaned, True
    # Fallback: rasterize (which resolves self-intersections) then re-trace.
    raster = _rasterize_rings(rings, shape, rule="nonzero")
    return _extract_rings_from_binary(raster, min_area_px=min_area_px), False


def _py_offset_rings(rings: Sequence[np.ndarray], delta: float, shape: Tuple[int, int], min_area_px: float) -> List[np.ndarray]:
    if abs(delta) < 0.75:
        return [r.copy() for r in rings]
    raster = _rasterize_rings(rings, shape, rule="nonzero").astype(np.uint8)
    rad = max(1, int(round(abs(delta))))
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * rad + 1, 2 * rad + 1))
    if delta > 0:
        out = cv2.dilate(raster, k, iterations=1)
    else:
        out = cv2.erode(raster, k, iterations=1)
    return _extract_rings_from_binary(out, min_area_px=max(1.0, min_area_px * 0.5))


def _offset_rings(
    rings: Sequence[np.ndarray], delta: float, shape: Tuple[int, int], min_area_px: float
) -> Tuple[List[np.ndarray], bool]:
    if abs(delta) < 1e-6 or not rings:
        return [r.copy() for r in rings], True
    cpp = _cpp()
    if cpp is not None:
        res = cpp.polygons_offset(rings, float(delta), join_type="round", miter_limit=2.0, fill_rule="nonzero")
        if res is not None:
            cleaned = [np.asarray(r, dtype=np.float64) for r in res if len(r) >= 3 and abs(_signed_area(r)) >= 0.5]
            if cleaned:
                return cleaned, True
            if delta < 0:
                return [], True
    return _py_offset_rings(rings, delta, shape, min_area_px), False


def _signed_distance_field(mask: np.ndarray) -> np.ndarray:
    m = np.asarray(mask, dtype=np.uint8)
    d_in = cv2.distanceTransform(m, cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
    d_out = cv2.distanceTransform((1 - m).astype(np.uint8), cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
    return np.where(m > 0, d_in - 0.5, -(d_out - 0.5)).astype(np.float32)


def soft_alpha_factor(clean_mask: np.ndarray, feather_px: float = 0.8) -> np.ndarray:
    """Symmetric anti-aliased membership factor in [0, 1] around a binary mask.

    ``soft >= 0.5`` recovers ``clean_mask`` exactly; deep interior stays 1.0 and far
    background stays 0.0 so multiplying with source alpha never flattens original
    semi-transparency inside the part.
    """
    m = np.asarray(clean_mask, dtype=bool)
    if feather_px <= 0.0:
        return m.astype(np.float32)
    sdf = _signed_distance_field(m)
    half = max(0.25, float(feather_px))
    return np.clip(0.5 + sdf / (2.0 * half), 0.0, 1.0).astype(np.float32)


def cutout_rgba(image_rgba: np.ndarray, mask_or_alpha: np.ndarray) -> np.ndarray:
    """Cut a layer strictly from source pixels; vector data only gates alpha.

    RGB = source RGB verbatim; alpha = min(source alpha, membership alpha).
    """
    src = np.asarray(image_rgba)
    if src.ndim != 3 or src.shape[2] != 4:
        raise ValueError("image_rgba must have shape (H, W, 4)")
    w = np.asarray(mask_or_alpha)
    if w.shape != src.shape[:2]:
        raise ValueError("mask shape must match image_rgba canvas")
    out = np.zeros_like(src, dtype=np.uint8)
    out[..., :3] = src[..., :3]
    if w.dtype == np.bool_:
        out[..., 3] = np.where(w, src[..., 3], 0)
        return out
    wf = w.astype(np.float64)
    scale = 255.0 if (wf.size and float(np.nanmax(wf)) <= 1.0 + 1e-9) else 1.0
    alpha = np.clip(np.rint(wf * scale), 0, 255).astype(np.uint8)
    out[..., 3] = np.minimum(src[..., 3], alpha)
    return out


def refine_mask_hybrid(
    mask: np.ndarray,
    *,
    method: str = "clipper",
    simplify_epsilon: float = 1.0,
    offset_px: Optional[float] = None,
    min_area_px: float = 8.0,
    feather_px: float = 0.8,
    protect_offset: bool = False,
    close_px: Optional[float] = None,
) -> Dict[str, Any]:
    """Refine a single part mask with one of three boundary strategies.

    Returns ``{"mask": bool hard mask, "soft": float32 [0,1] membership factor,
    "rings": simplified vector rings, "meta": {...}}``. RGBA cutting is separate via
    :func:`cutout_rgba` so pixels always come from the source image.
    """
    canonical = normalize_boundary_method(method)
    raw = np.asarray(mask)
    if raw.ndim != 2:
        raise ValueError("mask must be a 2D array")
    shape = raw.shape
    bin_in = _as_float01(raw) >= 0.5
    area_before = int(bin_in.sum())
    meta: Dict[str, Any] = {
        "method": canonical,
        "area_before_px": area_before,
        "cpp_used": False,
        "offset_applied_px": 0.0,
    }
    if area_before == 0:
        empty = np.zeros(shape, dtype=bool)
        return {"mask": empty, "soft": empty.astype(np.float32), "rings": [], "meta": {**meta, "area_after_px": 0}}

    if canonical == METHOD_PIXEL:
        # Pure pixel baseline: light 3x3 morphology only, no vector simplification/offset.
        k = np.ones((3, 3), dtype=np.uint8)
        clean = cv2.morphologyEx(bin_in.astype(np.uint8), cv2.MORPH_OPEN, k).astype(bool)
        clean = cv2.morphologyEx(clean.astype(np.uint8), cv2.MORPH_CLOSE, k).astype(bool)
        if not clean.any():
            clean = bin_in.copy()
        rings = _extract_rings_from_binary(clean, min_area_px=1.0, approx_epsilon=0.5)
        meta["engine"] = "pixel_morphology"
    elif canonical == METHOD_OPENCV:
        approx_eps = max(0.05, float(simplify_epsilon))
        rings = _extract_rings_from_binary(bin_in, min_area_px=min_area_px, approx_epsilon=approx_eps)
        clean = _rasterize_rings(rings, shape, rule="nonzero") if rings else np.zeros(shape, dtype=bool)
        if not clean.any():
            clean = bin_in.copy()
            rings = _extract_rings_from_binary(clean, min_area_px=min_area_px, approx_epsilon=approx_eps)
        meta["engine"] = "opencv_approx_polydp"
    else:
        rings0 = _extract_rings_from_binary(bin_in, min_area_px=min_area_px)
        if not rings0:
            rings0 = _extract_rings_from_binary(bin_in, min_area_px=1.0)
        rings_u, cpp_u = _union_rings(rings0, shape, max(1.0, min_area_px * 0.5))
        if not rings_u:
            rings_u = rings0
        cpp_any = bool(cpp_u)

        # Round-offset closing (+r then -r) is extensive: it fills narrow concave
        # notches/pinholes without erasing slender hair strands. Small-radius Round
        # opening (-r then +r) trims micro-spurs while preserving strands wider than
        # 2*r; a 70% area-retention guard skips opening on filamentary parts.
        eff_open = 0.7 if offset_px is None else max(0.0, float(offset_px))
        eff_close = (
            max(0.0, float(close_px))
            if close_px is not None
            else float(np.clip(0.014 * math.sqrt(max(area_before, 1)), 1.4, 2.0))
        )
        meta["close_offset_px"] = 0.0
        if protect_offset:
            eff_open = 0.0
            eff_close = 0.0

        rings_o = rings_u
        if eff_close > 0.0:
            r_dil, cpp_cd = _offset_rings(rings_u, eff_close, shape, min_area_px)
            r_clo, cpp_ce = _offset_rings(r_dil, -eff_close, shape, min_area_px) if r_dil else ([], True)
            if r_clo:
                rings_o = r_clo
                cpp_any = cpp_any and cpp_cd and cpp_ce
                meta["close_offset_px"] = float(eff_close)

        area_ref = int(_rasterize_rings(rings_o, shape, rule="nonzero").sum()) if rings_o else area_before
        if eff_open > 0.0 and rings_o:
            r_shrink, cpp_e = _offset_rings(rings_o, -eff_open, shape, min_area_px)
            if r_shrink:
                r_grow, cpp_d = _offset_rings(r_shrink, eff_open, shape, min_area_px)
                cand = _rasterize_rings(r_grow, shape, rule="nonzero") if r_grow else None
                cand_area = int(cand.sum()) if cand is not None else 0
                if cand is not None and cand_area >= max(8, int(0.70 * max(1, area_ref))):
                    rings_o = r_grow
                    cpp_any = cpp_any and cpp_e and cpp_d
                    meta["offset_applied_px"] = float(eff_open)
                else:
                    meta["offset_skipped_thin"] = True
                    cpp_any = False
            else:
                meta["offset_skipped_thin"] = True
                cpp_any = False

        rings_final: List[np.ndarray] = []
        cpp_s_all = True
        eps = max(0.0, float(simplify_epsilon))
        for r in rings_o:
            s, cpp_s = _simplify_ring(r, eps)
            cpp_s_all = cpp_s_all and cpp_s
            if s.shape[0] >= 3 and abs(_signed_area(s)) >= 1.0:
                rings_final.append(_orient_ring(s, _signed_area(s) >= 0.0))
        clean = _rasterize_rings(rings_final, shape, rule="nonzero") if rings_final else np.zeros(shape, dtype=bool)
        if not clean.any():
            clean = _rasterize_rings(rings_u, shape, rule="nonzero")
            rings_final = rings_u if clean.any() else _extract_rings_from_binary(clean, min_area_px=1.0)
        if not clean.any():
            clean = bin_in.copy()
            rings_final = _extract_rings_from_binary(clean, min_area_px=1.0)
            cpp_any = False
        rings = rings_final
        meta["engine"] = "cpp_clipper2" if (cpp_any and cpp_s_all) else "python_opencv_fallback"
        meta["cpp_used"] = bool(cpp_any and cpp_s_all)

    rings = sorted(rings, key=lambda r: abs(_signed_area(r)), reverse=True)
    meta["area_after_px"] = int(clean.sum())
    meta["vector_vertices"] = int(sum(r.shape[0] for r in rings))
    soft = soft_alpha_factor(clean, feather_px=float(feather_px))
    return {"mask": clean, "soft": soft, "rings": rings, "meta": meta}


def polygon_topology(
    parts_rings: Sequence[Any],
    *,
    area_eps: float = 1.0,
    contact_tol: float = 1.5,
) -> Dict[str, Any]:
    """Containment/overlap/adjacency topology across N multi-ring parts.

    Each item may be a single (Mi, 2) ring or a sequence of rings. Uses C++ Clipper2
    ``pg_polygon_topology`` when available and falls back to OpenCV raster geometry.
    """
    norm_rings: List[List[np.ndarray]] = []
    for item in parts_rings:
        if isinstance(item, np.ndarray):
            rings = [np.asarray(item, dtype=np.float64)]
        else:
            rings = [np.asarray(r, dtype=np.float64) for r in item]
        norm_rings.append([r for r in rings if r.ndim == 2 and r.shape[0] >= 3])

    n = len(norm_rings)
    cpp = _cpp()
    if cpp is not None and n > 0:
        res = cpp.polygon_topology(norm_rings, area_eps=float(area_eps), contact_tol=float(contact_tol))
        if res is not None:
            out = dict(res)
            out["engine"] = "cpp_clipper2"
            return out

    # Python/OpenCV fallback on shifted non-negative canvas.
    all_r = [r for rings in norm_rings for r in rings]
    if not all_r:
        z = np.zeros((n, n), dtype=np.float32)
        return {
            "areas": np.zeros(n), "inter_area": z, "overlap_ratio": z,
            "relation": np.zeros((n, n), dtype=np.int32), "engine": "python_opencv",
        }
    min_x = min(float(r[:, 0].min()) for r in all_r) - 4.0
    min_y = min(float(r[:, 1].min()) for r in all_r) - 4.0
    max_x = max(float(r[:, 0].max()) for r in all_r) + 4.0
    max_y = max(float(r[:, 1].max()) for r in all_r) + 4.0
    shift = np.array([min_x, min_y], dtype=np.float64)
    h = int(math.ceil(max_y - min_y))
    w = int(math.ceil(max_x - min_x))
    shifted_parts = [[r - shift for r in rings] for rings in norm_rings]
    masks = [_rasterize_rings(rings, (h, w), rule="nonzero") for rings in shifted_parts]
    areas = np.array([float(m.sum()) for m in masks], dtype=np.float64)
    inter = np.zeros((n, n), dtype=np.float64)
    ratio = np.zeros((n, n), dtype=np.float64)
    rel = np.zeros((n, n), dtype=np.int32)
    k_dil = cv2.getStructuringElement(
        cv2.MORPH_ELLIPSE, (2 * max(1, int(math.ceil(contact_tol))) + 1, 2 * max(1, int(math.ceil(contact_tol))) + 1)
    )
    for i in range(n):
        rel[i, i] = RELATION_SELF
        ratio[i, i] = 1.0
        inter[i, i] = areas[i]
        dil_i = cv2.dilate(masks[i].astype(np.uint8), k_dil) > 0 if contact_tol > 0 else masks[i]
        for j in range(i + 1, n):
            ia = float(np.logical_and(masks[i], masks[j]).sum())
            inter[i, j] = inter[j, i] = ia
            ratio[i, j] = ia / areas[i] if areas[i] > 0 else 0.0
            ratio[j, i] = ia / areas[j] if areas[j] > 0 else 0.0

            touching = bool(contact_tol > 0 and np.logical_and(dil_i, masks[j]).any())
            code_ij = code_ji = RELATION_DISJOINT
            if areas[i] <= area_eps or areas[j] <= area_eps:
                if ia > area_eps:
                    code_ij = code_ji = RELATION_OVERLAP
                elif touching:
                    code_ij = code_ji = RELATION_ADJACENT
            else:
                d_ij = float(np.logical_and(masks[i], ~masks[j]).sum())
                d_ji = float(np.logical_and(masks[j], ~masks[i]).sum())
                if d_ij <= area_eps and d_ji <= area_eps:
                    code_ij = code_ji = RELATION_OVERLAP
                elif d_ij <= area_eps:
                    code_ij, code_ji = RELATION_INSIDE, RELATION_CONTAINS
                elif d_ji <= area_eps:
                    code_ij, code_ji = RELATION_CONTAINS, RELATION_INSIDE
                elif ia > area_eps:
                    code_ij = code_ji = RELATION_OVERLAP
                elif touching:
                    code_ij = code_ji = RELATION_ADJACENT
            rel[i, j], rel[j, i] = code_ij, code_ji
    return {"areas": areas, "inter_area": inter, "overlap_ratio": ratio, "relation": rel, "engine": "python_opencv"}


def refine_layer_masks_hybrid(
    image_rgba: np.ndarray,
    masks: Dict[str, np.ndarray],
    *,
    method: str = "clipper",
    simplify_epsilon: float = 1.0,
    offset_px: Optional[float] = None,
    min_area_px: float = 8.0,
    feather_px: float = 0.8,
    arbitrate: bool = True,
    layer_order: Optional[Sequence[str]] = None,
    protect_small_area: int = 1200,
    return_soft: bool = False,
) -> Tuple[Dict[str, np.ndarray], Dict[str, Any]]:
    """Refine multiple part masks with topology-aware overlap arbitration.

    ``return_soft=False`` returns mutually exclusive boolean ownership masks suitable
    for ``LayerComposer.compose(part_masks=...)`` (which then cuts RGBA from the source
    image and runs amodal completion unchanged). ``return_soft=True`` returns uint8
    soft membership alpha arrays per part (ownership-partitioned at shared seams and
    anti-aliased on outer boundaries).
    """
    t0 = time.perf_counter()
    canonical = normalize_boundary_method(method)
    src = np.asarray(image_rgba)
    if src.ndim != 3 or src.shape[2] != 4:
        raise ValueError("image_rgba must have shape (H, W, 4)")
    if not masks:
        return {}, {"method": canonical, "parts": 0, "per_part": {}}

    names = list(masks.keys())
    h, w = src.shape[:2]
    orig_alpha = src[..., 3]
    order_rank = {n: i for i, n in enumerate(layer_order or names)}
    ordered_names = sorted(names, key=lambda n: (order_rank.get(n, len(names)), n))

    orig_bin: Dict[str, np.ndarray] = {n: (_as_float01(masks[n]) >= 0.5) for n in names}
    hard: Dict[str, np.ndarray] = {}
    soft_f: Dict[str, np.ndarray] = {}
    rings_by_name: Dict[str, List[np.ndarray]] = {}
    per_part: Dict[str, Dict[str, Any]] = {}
    for name in names:
        item = refine_mask_hybrid(
            masks[name], method=canonical, simplify_epsilon=simplify_epsilon,
            offset_px=offset_px, min_area_px=min_area_px, feather_px=feather_px,
            protect_offset=(int(orig_bin[name].sum()) < int(protect_small_area)),
        )
        m_b = item["mask"]
        per_part[name] = item["meta"]
        if m_b.shape != (h, w):
            m_b = m_b[:h, :w]
        if not m_b.any() and orig_bin[name].any():
            m_b = orig_bin[name].copy()
            per_part[name]["fallback_to_input_nonempty"] = True
        hard[name] = m_b
        soft_f[name] = item["soft"]
        rings_by_name[name] = item["rings"]

    before_overlap = 0
    contested_resolved = 0
    unclaimed_filled = 0
    if arbitrate and len(names) > 1:
        # Ownership convention matches LayerComposer._drop_growth_into_front and
        # _restore_edges: ``layer_order`` is back-to-front, so later entries (front
        # layers) win contested overlap pixels; SDF depth of a rear part must never
        # steal interior pixels belonging to a front occluder.
        best_owner = np.full((h, w), -1, dtype=np.int32)
        cover_count = np.zeros((h, w), dtype=np.uint8)
        union_before = np.zeros((h, w), dtype=bool)
        idx_of = {n: i for i, n in enumerate(names)}
        for n in ordered_names:
            b = hard[n]
            union_before |= (_as_float01(masks[n]) >= 0.5)
            cover_count += b.astype(np.uint8)
            best_owner[b] = idx_of[n]
        before_overlap = int((cover_count > 1).sum())
        contested_resolved = before_overlap

        covered = best_owner >= 0
        unclaimed = union_before & (orig_alpha > 0) & ~covered
        if unclaimed.any() and covered.any():
            _, nearest = cv2.distanceTransformWithLabels(
                (best_owner < 0).astype(np.uint8), cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL
            )
            label_lookup = np.zeros(int(nearest.max()) + 1, dtype=np.int32)
            fixed = best_owner >= 0
            # Map nearest pixel labels to owner indices: distanceTransformWithLabels labels each zero pixel uniquely.
            zero_labels = nearest[fixed]
            label_lookup[zero_labels] = best_owner[fixed]
            best_owner[unclaimed] = label_lookup[nearest[unclaimed]]
            unclaimed_filled = int(unclaimed.sum())

        for idx, name in enumerate(names):
            hard[name] = best_owner == idx

    topo = polygon_topology([rings_by_name[n] for n in names], area_eps=1.0, contact_tol=1.5) if len(names) > 1 else {
        "engine": "none", "relation": np.zeros((1, 1), dtype=np.int32), "areas": np.zeros(1),
        "inter_area": np.zeros((1, 1)), "overlap_ratio": np.zeros((1, 1)),
    }

    out: Dict[str, np.ndarray] = {}
    if not return_soft:
        for n in names:
            out[n] = np.asarray(hard[n], dtype=bool)
    else:
        # Ownership-partitioned soft alpha: soft outer silhouette, clean non-double-counted seams.
        if arbitrate and len(names) > 1:
            for idx, name in enumerate(names):
                gate = hard[name]
                alpha = np.rint(soft_f[name] * 255.0).astype(np.uint8)
                out[name] = np.where(gate, alpha, np.uint8(0)).astype(np.uint8)
        else:
            for name in names:
                out[name] = np.rint(soft_f[name] * 255.0).astype(np.uint8)

    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    engines = {per_part[n].get("engine") for n in names}
    report = {
        "method": canonical,
        "engine": next(iter(engines)) if len(engines) == 1 else "mixed",
        "parts": len(names),
        "overlap_pixels_before": before_overlap,
        "contested_pixels_resolved": contested_resolved,
        "overlap_rule": "back_to_front_order_front_wins_nearest_fill_unclaimed",
        "unclaimed_filled_px": unclaimed_filled,
        "topology_engine": topo["engine"],
        "topology_overlapping_pairs": int(np.sum(np.triu(topo["relation"] == RELATION_OVERLAP, 1))),
        "topology_containment_pairs": int(np.sum(np.triu(
            (topo["relation"] == RELATION_CONTAINS) | (topo["relation"] == RELATION_INSIDE), 1
        ))),
        "per_part": per_part,
        "elapsed_ms": round(elapsed_ms, 3),
    }
    return out, report


# --------------------------- Cubic Bezier and SVG ---------------------------

def _bez_eval_np(b: np.ndarray, t: np.ndarray) -> np.ndarray:
    t = t[:, None]
    mt = 1.0 - t
    return (
        (mt ** 3) * b[0][None, :] + 3 * (mt ** 2) * t * b[1][None, :]
        + 3 * mt * (t ** 2) * b[2][None, :] + (t ** 3) * b[3][None, :]
    )


def _py_fit_bezier(poly: np.ndarray, max_error: float, is_closed: bool, max_iterations: int) -> np.ndarray:
    """Pure NumPy Schneider least-squares Bezier fit fallback (closed or open)."""
    r = _dedup_ring(poly)
    if is_closed:
        if r.shape[0] > 1 and float(np.sum((r[0] - r[-1]) ** 2)) < 1e-12:
            r = r[:-1]
        if r.shape[0] < 3:
            return np.empty((0, 4, 2), dtype=np.float64)
        loop = np.vstack([r, r[0:1]])
        t0 = loop[1] - loop[-2]
        nt = float(np.linalg.norm(t0))
        if nt < 1e-12:
            t0 = loop[1] - loop[0]
            nt = max(float(np.linalg.norm(t0)), 1e-12)
        t0 = t0 / nt
        start_idx, end_idx = 0, loop.shape[0] - 1
        ta_init = tb_init = t0
    else:
        loop = r
        if loop.shape[0] < 2:
            return np.empty((0, 4, 2), dtype=np.float64)
        t0 = loop[1] - loop[0]
        ta_init = t0 / max(float(np.linalg.norm(t0)), 1e-12)
        t1 = loop[-1] - loop[-2]
        tb_init = t1 / max(float(np.linalg.norm(t1)), 1e-12)
        start_idx, end_idx = 0, loop.shape[0] - 1

    error_sq = max_error * max_error
    iters = max(0, min(int(max_iterations), 8))
    out: List[Tuple[int, np.ndarray]] = []
    stack = [(start_idx, end_idx, ta_init, tb_init, 0)]

    while stack:
        first, last, ta, tb, depth = stack.pop()
        seg = loop[first:last + 1]
        n = seg.shape[0]
        if n < 2:
            continue
        if n == 2 or depth >= 40:
            d = (seg[-1] - seg[0]) / 3.0
            out.append((first, np.array([seg[0], seg[0] + d, seg[-1] - d, seg[-1]], dtype=np.float64)))
            continue

        def chord_u(s: np.ndarray) -> np.ndarray:
            uu = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(s, axis=0), axis=1))])
            return uu / uu[-1] if uu[-1] > 1e-12 else np.linspace(0.0, 1.0, s.shape[0])

        def gen(uu: np.ndarray) -> np.ndarray:
            mt = 1.0 - uu
            b0, b1, b2, b3 = mt ** 3, 3 * mt * mt * uu, 3 * mt * uu * uu, uu ** 3
            a1 = b1[:, None] * ta[None, :]
            a2 = -b2[:, None] * tb[None, :]
            rhs = seg - (b0[:, None] + b1[:, None]) * seg[0][None, :] - (b2[:, None] + b3[:, None]) * seg[-1][None, :]
            c00, c01, c11 = float(np.sum(a1 * a1)), float(np.sum(a1 * a2)), float(np.sum(a2 * a2))
            x0, x1 = float(np.sum(a1 * rhs)), float(np.sum(a2 * rhs))
            det = c00 * c11 - c01 * c01
            L = float(np.linalg.norm(seg[-1] - seg[0]))
            a_1 = (x0 * c11 - x1 * c01) / det if abs(det) > 1e-12 else L / 3.0
            a_2 = (c00 * x1 - c01 * x0) / det if abs(det) > 1e-12 else L / 3.0
            if not np.isfinite(a_1) or a_1 < L * 0.01:
                a_1 = L / 3.0
            if not np.isfinite(a_2) or a_2 < L * 0.01:
                a_2 = L / 3.0
            a_1 = min(max(a_1, L * 0.01), max(L * 3.0, 1e-3))
            a_2 = min(max(a_2, L * 0.01), max(L * 3.0, 1e-3))
            return np.array([seg[0], seg[0] + a_1 * ta, seg[-1] - a_2 * tb, seg[-1]], dtype=np.float64)

        uu = chord_u(seg)
        b = gen(uu)
        err, sp = float("inf"), (n - 1) // 2
        for it in range(iters + 1):
            dense = _bez_eval_np(b, np.linspace(0.0, 1.0, 40))
            if n > 2:
                d2_u = np.sum((_bez_eval_np(b, uu[1:-1]) - seg[1:-1]) ** 2, axis=1)
                d2_s = np.min(np.sum((seg[1:-1, None, :] - dense[None, :, :]) ** 2, axis=2), axis=1)
                d2_int = np.minimum(d2_u, d2_s)
            else:
                d2_int = np.zeros(0, dtype=np.float64)
            err = float(d2_int.max(initial=0.0))
            sp = (int(np.argmax(d2_int)) + 1) if d2_int.size else (n // 2)
            if err <= error_sq or it >= iters:
                break
            mt = 1.0 - uu
            qa = (3 * mt * mt)[:, None] * (b[1] - b[0]) + (6 * mt * uu)[:, None] * (b[2] - b[1]) + (3 * uu * uu)[:, None] * (b[3] - b[2])
            qb = (6 * mt)[:, None] * (b[2] - 2 * b[1] + b[0]) + (6 * uu)[:, None] * (b[3] - 2 * b[2] + b[1])
            diff = _bez_eval_np(b, uu) - seg
            num = np.sum(diff * qa, axis=1)
            den = np.sum(qa * qa, axis=1) + np.sum(diff * qb, axis=1)
            un = np.where(np.abs(den) > 1e-12, uu - num / np.where(np.abs(den) > 1e-12, den, 1.0), uu)
            uu = np.maximum.accumulate(np.clip(un, 0.0, 1.0))
            uu[0], uu[-1] = 0.0, 1.0
            b = gen(uu)

        sp_abs = first + sp
        if err <= error_sq or sp_abs <= first or sp_abs >= last:
            out.append((first, b))
        else:
            vc = seg[sp + 1] - seg[sp - 1]
            vc = vc / max(float(np.linalg.norm(vc)), 1e-12)
            stack.append((sp_abs, last, vc, tb, depth + 1))
            stack.append((first, sp_abs, ta, vc, depth + 1))

    out.sort(key=lambda item: item[0])
    return np.array([b for _, b in out], dtype=np.float64)


def fit_bezier_segments(
    poly: np.ndarray,
    *,
    max_error: float = 1.0,
    is_closed: bool = True,
    max_iterations: int = 4,
) -> Optional[np.ndarray]:
    """Fit cubic Bezier segments ``(S, 4, 2)`` (P0, C1, C2, P3) with C++ or NumPy."""
    p = np.asarray(poly, dtype=np.float64)
    if p.ndim != 2 or p.shape[1] != 2 or not np.all(np.isfinite(p)):
        return None
    if max_error <= 0.0 or not np.isfinite(max_error):
        return None
    if (is_closed and p.shape[0] < 3) or (not is_closed and p.shape[0] < 2):
        return None
    cpp = _cpp()
    if cpp is not None:
        res = cpp.fit_bezier(p, float(max_error), bool(is_closed), int(max_iterations))
        if res is not None and len(res) >= 1:
            return np.asarray(res, dtype=np.float64)
    res = _py_fit_bezier(p, float(max_error), bool(is_closed), int(max_iterations))
    return res if res.shape[0] >= 1 else None


def _fmt_num(v: float, precision: int) -> str:
    s = f"{float(v):.{precision}f}"
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def beziers_to_svg_path(segments: np.ndarray, *, closed: bool = True, precision: int = 2) -> str:
    """Format (S, 4, 2) cubic Bezier segments as a compact SVG ``d`` string."""
    segs = np.asarray(segments, dtype=np.float64)
    if segs.ndim == 2 and segs.shape[1] == 8:
        segs = segs.reshape(-1, 4, 2)
    if segs.ndim != 3 or segs.shape[1] != 4 or segs.shape[2] != 2 or segs.shape[0] == 0:
        return ""
    p0 = segs[0, 0]
    parts = [f"M{_fmt_num(p0[0], precision)},{_fmt_num(p0[1], precision)}"]
    for seg in segs:
        c1, c2, p3 = seg[1], seg[2], seg[3]
        parts.append(
            f"C{_fmt_num(c1[0], precision)},{_fmt_num(c1[1], precision)} "
            f"{_fmt_num(c2[0], precision)},{_fmt_num(c2[1], precision)} "
            f"{_fmt_num(p3[0], precision)},{_fmt_num(p3[1], precision)}"
        )
    if closed:
        parts.append("Z")
    return "".join(parts)


def rings_to_svg_d(
    rings: Sequence[np.ndarray],
    *,
    max_error: float = 0.8,
    precision: int = 2,
    use_bezier: bool = True,
) -> str:
    """Convert outer/hole rings into one multi-subpath SVG ``d`` string (evenodd-safe)."""
    pieces: List[str] = []
    for ring in rings:
        r = np.asarray(ring, dtype=np.float64).reshape(-1, 2)
        if r.shape[0] < 3:
            continue
        if use_bezier:
            segs = fit_bezier_segments(r, max_error=max_error, is_closed=True)
            if segs is not None:
                d = beziers_to_svg_path(segs, closed=True, precision=precision)
                if d:
                    pieces.append(d)
                    continue
        coords = "L".join(f"{_fmt_num(x, precision)},{_fmt_num(y, precision)}" for x, y in r)
        pieces.append(f"M{coords}Z")
    return "".join(pieces)


def mask_to_svg_d(
    mask: np.ndarray,
    *,
    method: str = "clipper",
    simplify_epsilon: float = 1.0,
    max_error: float = 0.8,
    precision: int = 2,
    use_bezier: bool = True,
) -> str:
    res = refine_mask_hybrid(mask, method=method, simplify_epsilon=simplify_epsilon, feather_px=0.0)
    return rings_to_svg_d(res["rings"], max_error=max_error, precision=precision, use_bezier=use_bezier)


def parts_to_svg(
    masks: Dict[str, np.ndarray],
    *,
    method: str = "clipper",
    simplify_epsilon: float = 1.0,
    max_error: float = 0.8,
    precision: int = 2,
) -> str:
    """Standalone inspection SVG document with Bezier-smoothed evenodd part paths."""
    w = h = 1
    if masks:
        first = next(iter(masks.values()))
        h, w = int(np.asarray(first).shape[0]), int(np.asarray(first).shape[1])
    ns = "http://www.w3.org/2000/svg"
    root = ET.Element(f"{{{ns}}}svg", {"viewBox": f"0 0 {w} {h}", "width": str(w), "height": str(h)})
    for idx, (name, m) in enumerate(masks.items()):
        d = mask_to_svg_d(m, method=method, simplify_epsilon=simplify_epsilon, max_error=max_error, precision=precision)
        if not d:
            continue
        ET.SubElement(root, f"{{{ns}}}path", {
            "id": f"part-{idx}", "data-name": str(name), "d": d,
            "fill": "#4a90d9", "fill-opacity": "0.65", "fill-rule": "evenodd",
            "stroke": "#1f3a5f", "stroke-width": "0.5",
        })
    ET.register_namespace("", ns)
    return ET.tostring(root, encoding="unicode")


# --------------------- Vector-constrained mesh & deformation ---------------------


def _points_in_rings_np(pts: np.ndarray, rings: Sequence[np.ndarray], shape: Tuple[int, int]) -> np.ndarray:
    """Membership lookup via non-zero winding raster on a shifted local canvas (fast O(1)/pt)."""
    p = np.asarray(pts, dtype=np.float64).reshape(-1, 2)
    if p.shape[0] == 0 or not rings:
        return np.zeros(p.shape[0], dtype=bool)
    min_x = float(min(r[:, 0].min() for r in rings))
    min_y = float(min(r[:, 1].min() for r in rings))
    max_x = float(max(r[:, 0].max() for r in rings))
    max_y = float(max(r[:, 1].max() for r in rings))
    x0 = min(min_x - 2.0, float(p[:, 0].min()) - 2.0)
    y0 = min(min_y - 2.0, float(p[:, 1].min()) - 2.0)
    x1 = max(max_x + 3.0, float(p[:, 0].max()) + 3.0)
    y1 = max(max_y + 3.0, float(p[:, 1].max()) + 3.0)
    cw = max(1, int(math.ceil(x1 - x0)))
    ch = max(1, int(math.ceil(y1 - y0)))
    # Shift ring coordinates (and query points) into the local canvas.
    shifted = [r - np.array([x0, y0]) for r in rings]
    canvas_mask = _rasterize_rings(shifted, (ch, cw), rule="nonzero")
    q = p - np.array([x0, y0])
    qx = np.clip(np.rint(q[:, 0]).astype(np.int32), 0, cw - 1)
    qy = np.clip(np.rint(q[:, 1]).astype(np.int32), 0, ch - 1)
    return canvas_mask[qy, qx]


def _poisson_fallback(mask: np.ndarray, radius: float, min_edge_margin: float, seed: int, max_out: int = 4096) -> np.ndarray:
    """Deterministic NumPy Bridson-style Poisson-disk sampler fallback."""
    rng = np.random.default_rng(seed)
    m = (np.asarray(mask, dtype=np.uint8) > 0).astype(np.uint8)
    dist = cv2.distanceTransform(m, cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
    h, w = m.shape
    cell = max(1.0, radius / math.sqrt(2.0))
    gw = max(1, int(math.ceil(w / cell)))
    gh = max(1, int(math.ceil(h / cell)))
    grid = np.full((gh, gw), -1, dtype=np.int32)
    pts: List[Tuple[float, float]] = []
    active: List[int] = []
    r2 = radius * radius

    def ok(x: float, y: float) -> bool:
        xi, yi = int(math.floor(x)), int(math.floor(y))
        if xi < 0 or xi >= w or yi < 0 or yi >= h or m[yi, xi] == 0:
            return False
        if min_edge_margin > 0 and dist[yi, xi] < min_edge_margin:
            return False
        cx, cy = min(gw - 1, max(0, int(x / cell))), min(gh - 1, max(0, int(y / cell)))
        for ny in range(max(0, cy - 2), min(gh - 1, cy + 2) + 1):
            for nx in range(max(0, cx - 2), min(gw - 1, cx + 2) + 1):
                pid = grid[ny, nx]
                if pid >= 0:
                    dx, dy = pts[pid][0] - x, pts[pid][1] - y
                    if dx * dx + dy * dy < r2:
                        return False
        return True

    def add(x: float, y: float) -> None:
        pid = len(pts)
        pts.append((float(x), float(y)))
        cx, cy = min(gw - 1, max(0, int(x / cell))), min(gh - 1, max(0, int(y / cell)))
        grid[cy, cx] = pid
        active.append(pid)

    stride = max(1, int(radius))
    for sy in range(stride // 2, h, stride):
        for sx in range(stride // 2, w, stride):
            if len(pts) >= max_out:
                break
            if not ok(sx + 0.5, sy + 0.5):
                continue
            add(sx + 0.5, sy + 0.5)
            while active and len(pts) < max_out:
                ai = int(rng.integers(0, len(active)))
                bx, by = pts[active[ai]]
                found = False
                for _ in range(20):
                    ang = rng.uniform(0.0, 2.0 * math.pi)
                    rad = radius * (1.0 + rng.uniform(0.0, 1.0))
                    nx, ny = bx + math.cos(ang) * rad, by + math.sin(ang) * rad
                    if ok(nx, ny):
                        add(nx, ny)
                        found = True
                        break
                if not found:
                    active.pop(ai)
    return np.array(pts, dtype=np.float64).reshape(-1, 2)


def _py_mls_rigid_deform(verts: np.ndarray, hp: np.ndarray, hq: np.ndarray, alpha: float = 1.0) -> np.ndarray:
    """NumPy rigid MLS matching C++ ``pg_mls_rigid_deform`` for fallback/parity."""
    v = np.asarray(verts, dtype=np.float64)
    p = np.asarray(hp, dtype=np.float64)
    q = np.asarray(hq, dtype=np.float64)
    out = np.empty_like(v)
    if p.shape[0] == 1:
        return v + (q[0] - p[0])[None, :]
    for i in range(v.shape[0]):
        d = p - v[i][None, :]
        d2 = np.sum(d * d, axis=1)
        exact = np.where(d2 < 1e-10)[0]
        if exact.size:
            out[i] = q[exact[0]]
            continue
        w = np.power(d2, -alpha) if alpha != 1.0 else 1.0 / d2
        wsum = float(np.sum(w))
        ps = np.sum(p * w[:, None], axis=0) / wsum
        qs = np.sum(q * w[:, None], axis=0) / wsum
        vp = v[i] - ps
        vp_len = float(np.linalg.norm(vp))
        if vp_len < 1e-12:
            out[i] = qs
            continue
        ph = p - ps[None, :]
        a00 = ph[:, 0] * vp[0] + ph[:, 1] * vp[1]
        a01 = ph[:, 0] * vp[1] - ph[:, 1] * vp[0]
        fx = float(np.sum(w * ((q[:, 0] - qs[0]) * a00 - (q[:, 1] - qs[1]) * a01)))
        fy = float(np.sum(w * ((q[:, 0] - qs[0]) * a01 + (q[:, 1] - qs[1]) * a00)))
        flen = math.hypot(fx, fy)
        if flen < 1e-12:
            out[i] = qs + vp
        else:
            out[i] = qs + np.array([fx, fy]) * (vp_len / flen)
    return out


def mls_rigid_deform_safe(verts: np.ndarray, handles_p: np.ndarray, handles_q: np.ndarray, alpha: float = 1.0) -> np.ndarray:
    cpp = _cpp()
    if cpp is not None:
        res = cpp.mls_rigid_deform(verts, handles_p, handles_q, alpha=alpha)
        if res is not None:
            return np.asarray(res, dtype=np.float64)
    return _py_mls_rigid_deform(verts, handles_p, handles_q, alpha=alpha)


def build_vector_constrained_mesh(
    clean_mask: np.ndarray,
    *,
    rings: Optional[Sequence[np.ndarray]] = None,
    interior_spacing: float = 20.0,
    contour_spacing: float = 10.0,
    simplify_epsilon: float = 0.8,
    min_edge_margin: float = 1.5,
    seed: int = 2027,
    filter_mode: int = 0,
) -> Dict[str, Any]:
    """Build a Delaunay mesh constrained to vector boundary rings.

    Boundary vertices are sampled along vector rings (adaptive C++ resampler when
    available, uniform arc-length otherwise), interior points via Poisson disk
    sampling inside the vector region, Delaunay triangulated, and filtered by vector
    polygon containment (``filter_mode``: 0 centroid inside, 1 all vertices inside).
    """
    m = np.asarray(clean_mask, dtype=bool)
    if m.ndim != 2:
        raise ValueError("clean_mask must be 2D")
    h, w = m.shape
    use_rings: List[np.ndarray] = []
    if rings is not None and len(rings) > 0:
        use_rings = [np.asarray(r, dtype=np.float64).reshape(-1, 2) for r in rings if len(r) >= 3]
    if not use_rings:
        use_rings = _extract_rings_from_binary(m, min_area_px=6.0)
        simp_rings = []
        for r in use_rings:
            s, _ = _simplify_ring(r, simplify_epsilon)
            if s.shape[0] >= 3:
                simp_rings.append(s)
        if simp_rings:
            use_rings = simp_rings

    boundary_chunks: List[np.ndarray] = []
    for r in use_rings:
        closed_r = np.vstack([r, r[0:1]])
        seg_len = np.linalg.norm(np.diff(closed_r, axis=0), axis=1)
        perim = float(np.sum(seg_len))
        if perim < 1e-6:
            continue
        n_pts = max(3, int(round(perim / max(2.0, float(contour_spacing)))))
        s_targets = np.linspace(0.0, perim, n_pts, endpoint=False)
        cum = np.concatenate([[0.0], np.cumsum(seg_len)])
        bx = np.interp(s_targets, cum, closed_r[:, 0])
        by = np.interp(s_targets, cum, closed_r[:, 1])
        boundary_chunks.append(np.stack([bx, by], axis=1))
    boundary = np.vstack(boundary_chunks) if boundary_chunks else np.empty((0, 2), dtype=np.float64)

    inner_mask = m.astype(np.uint8)
    if min_edge_margin > 0.5:
        dist = cv2.distanceTransform(inner_mask, cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
        inner_mask = (dist >= float(min_edge_margin)).astype(np.uint8)
        if not inner_mask.any():
            inner_mask = m.astype(np.uint8)

    cpp = _cpp()
    interior: Optional[np.ndarray] = None
    cpp_pts = False
    if cpp is not None:
        interior = cpp.poisson_disk_sample(
            inner_mask, radius=float(interior_spacing), min_edge_margin=0.0,
            seed=int(seed), max_out=16384,
        )
        cpp_pts = interior is not None
    if interior is None:
        interior = _poisson_fallback(
            inner_mask, radius=float(interior_spacing), min_edge_margin=0.0, seed=int(seed)
        )
    if interior.size and boundary.size:
        # Keep interior points away from boundary points to avoid sliver triangles.
        from scipy.spatial import cKDTree
        tree = cKDTree(boundary)
        d, _ = tree.query(interior, k=1)
        interior = interior[d >= max(2.0, 0.45 * float(contour_spacing))]
    pts = np.vstack([boundary, interior]) if boundary.size or interior.size else np.empty((0, 2), dtype=np.float64)
    if pts.shape[0] < 3:
        ys, xs = np.nonzero(m)
        if xs.size >= 3:
            pts = np.column_stack([xs.astype(np.float64), ys.astype(np.float64)])[::max(1, xs.size // 16)]
        else:
            return {"vertices": np.empty((0, 2)), "indices": np.empty((0, 3), dtype=np.int32),
                    "rings": use_rings, "engine": "empty"}

    tris: Optional[np.ndarray] = None
    cpp_tris = False
    if cpp is not None:
        tris = cpp.delaunay_triangulate(pts)
        cpp_tris = tris is not None
    if tris is None:
        from scipy.spatial import Delaunay
        tris = Delaunay(pts).simplices.astype(np.int32)
    tris = np.asarray(tris, dtype=np.int32).reshape(-1, 3)

    # Enforce CCW orientation.
    a, b, c = pts[tris[:, 0]], pts[tris[:, 1]], pts[tris[:, 2]]
    cross = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])
    neg = cross < 0
    if np.any(neg):
        tris[neg] = tris[neg][:, [0, 2, 1]]

    # Vector containment filtering.
    cpp_f = False
    kept: Optional[np.ndarray] = None
    if cpp is not None and use_rings:
        kept = cpp.filter_mesh_triangles(pts, tris, use_rings, mode=int(filter_mode))
        cpp_f = kept is not None
    if kept is None:
        if use_rings:
            cent = pts[tris].mean(axis=1)
            ok = _points_in_rings_np(cent, use_rings, (h, w))
            if int(filter_mode) == 1:
                for k in range(3):
                    ok &= _points_in_rings_np(pts[tris[:, k]], use_rings, (h, w))
        else:
            ok = np.ones(tris.shape[0], dtype=bool)
        kept = tris[ok]

    engine = "cpp_clipper2" if (cpp_pts and cpp_tris and cpp_f) else "python_scipy_opencv"
    return {
        "vertices": np.asarray(pts, dtype=np.float64),
        "indices": np.asarray(kept, dtype=np.int32).reshape(-1, 3),
        "rings": use_rings,
        "engine": engine,
    }


def audit_deformation_folds(
    mesh: Dict[str, Any],
    *,
    deformation_scale: float = 0.35,
    seed: int = 2027,
    area_floor_ratio: float = 1e-4,
) -> Dict[str, Any]:
    """Evaluate 3 extreme keyforms for triangle inversion using C++/NumPy mesh audit.

    Returns ``keyform_fold_count`` (summed over all forms and triangles),
    ``fold_rate`` (folded triangle fraction per form-triangle pair), per-form counts,
    and ``degenerate_rest_count``. Also reuses ``cpp_core.audit_mesh_batch`` when
    available for independent verification.
    """
    verts = np.asarray(mesh["vertices"], dtype=np.float64)
    tris = np.asarray(mesh["indices"], dtype=np.int32).reshape(-1, 3)
    n_tris = int(tris.shape[0])
    if verts.shape[0] < 3 or n_tris == 0:
        return {
            "n_vertices": int(verts.shape[0]), "n_triangles": n_tris,
            "keyform_fold_count": 0, "fold_rate": 0.0, "folds_per_form": [0, 0, 0],
            "degenerate_rest_count": 0, "engine": "none",
        }

    x0, y0 = verts.min(axis=0)
    x1, y1 = verts.max(axis=0)
    w = max(1.0, float(x1 - x0))
    h = max(1.0, float(y1 - y0))
    r = max(w, h)
    cx, cy = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
    amp = float(deformation_scale)

    # Form 1: large directional bend via rigid MLS handle pull on upper half handles.
    hp1 = np.array([
        [cx - 0.35 * w, cy - 0.35 * h], [cx + 0.35 * w, cy - 0.35 * h],
        [cx - 0.25 * w, cy], [cx + 0.25 * w, cy],
    ], dtype=np.float64)
    hq1 = hp1 + np.array([
        [0.85 * amp * r, -1.8 * amp * r], [1.35 * amp * r, -1.2 * amp * r],
        [0.6 * amp * r, -1.1 * amp * r], [0.9 * amp * r, -0.7 * amp * r],
    ])
    form1 = mls_rigid_deform_safe(verts, hp1, hq1, alpha=1.0)

    # Form 2: asymmetric twist (top handles +65 deg, bottom handles -25 deg around center).
    hp2 = np.array([
        [cx - 0.3 * w, cy - 0.4 * h], [cx + 0.3 * w, cy - 0.4 * h],
        [cx - 0.3 * w, cy + 0.4 * h], [cx + 0.3 * w, cy + 0.4 * h],
    ], dtype=np.float64)
    ang_top = math.radians(65.0)
    ang_bot = math.radians(-25.0)
    rt = np.array([[math.cos(ang_top), -math.sin(ang_top)], [math.sin(ang_top), math.cos(ang_top)]])
    rb = np.array([[math.cos(ang_bot), -math.sin(ang_bot)], [math.sin(ang_bot), math.cos(ang_bot)]])
    hq2 = np.vstack([
        (hp2[:2] - [cx, cy]) @ rt.T + [cx, cy],
        (hp2[2:] - [cx, cy]) @ rb.T + [cx, cy],
    ]) + np.array([[0, -amp * 0.5 * h]] * 2 + [[0, amp * 0.3 * h]] * 2)
    form2 = mls_rigid_deform_safe(verts, hp2, hq2, alpha=1.0)

    # Form 3: strong lateral S-wave shear + partial lateral compression.
    form3 = verts.copy()
    yn = (verts[:, 1] - cy) / max(h, 1.0)
    form3[:, 0] += (2.4 * amp) * w * np.sin(2.0 * math.pi * yn) + 0.25 * amp * r
    form3[:, 1] += (0.6 * amp) * h * np.sin(math.pi * (verts[:, 0] - x0) / max(w, 1.0))
    form3[:, 0] = cx + (form3[:, 0] - cx) * (1.0 - 0.25 * abs(np.cos(math.pi * yn)))

    forms = np.stack([form1, form2, form3], axis=0)
    a0, b0, c0 = verts[tris[:, 0]], verts[tris[:, 1]], verts[tris[:, 2]]
    base_area2 = (b0[:, 0] - a0[:, 0]) * (c0[:, 1] - a0[:, 1]) - (b0[:, 1] - a0[:, 1]) * (c0[:, 0] - a0[:, 0])
    signs = np.sign(base_area2)
    floors = np.abs(base_area2) * float(area_floor_ratio)
    degenerate = int(np.sum(np.abs(base_area2) < 1e-8))

    folds_per_form: List[int] = []
    for f in range(forms.shape[0]):
        vf = forms[f]
        fa, fb, fc = vf[tris[:, 0]], vf[tris[:, 1]], vf[tris[:, 2]]
        area2 = (fb[:, 0] - fa[:, 0]) * (fc[:, 1] - fa[:, 1]) - (fb[:, 1] - fa[:, 1]) * (fc[:, 0] - fa[:, 0])
        signed = signs * area2
        folds_per_form.append(int(np.sum(signed <= floors)))

    total_folds = int(sum(folds_per_form))
    engine = "python_numpy"
    cpp = _cpp()
    if cpp is not None:
        audited = cpp.audit_mesh_batch(verts, list(forms), tris, [], area_floor_ratio=area_floor_ratio)
        if audited is not None:
            summary, _ = audited
            total_folds = int(summary["keyform_fold_count"])
            engine = "cpp_audit_mesh_batch"

    return {
        "n_vertices": int(verts.shape[0]),
        "n_triangles": n_tris,
        "keyform_fold_count": total_folds,
        "fold_rate": float(total_folds) / max(1, n_tris * forms.shape[0]),
        "folds_per_form": folds_per_form,
        "degenerate_rest_count": degenerate,
        "engine": engine,
        "seed": int(seed),
    }
