#!/usr/bin/env python3
"""Controlled benchmark: pixel-only vs OpenCV approxPolyDP vs Clipper2 hybrid vs research tracers.

Isolation & licensing contract:
- Research-only tracers (PyPI package ``potracer`` -> import name ``potrace``, GPLv2+;
  ``vtracer``, MIT OR Apache-2.0) are imported LAZILY and ONLY inside helper functions
  invoked when ``--include-research-backends`` is explicitly passed (default False).
  They are never imported by production modules, never added to requirements, and this
  script is not part of the application bundle whitelist (APP_FILES).
- Iron rule: vector geometry only refines boundaries / topology / point constraints.
  RGBA pixels are always cut from the source image via ``hv.cutout_rgba`` with the
  shared soft membership factor ``hv.soft_alpha_factor`` across all backends, so RGB
  texture is never repainted by vector fills and anti-aliasing parameters are identical.

Ground-truth & metric conventions (no fabricated truth):
- Synthetic cases: reference masks are clean noise-free geometric masks (or clean
  visible-ownership partitions for overlapping parts) built BEFORE adding boundary
  burrs, slots, speckles, and occlusion overlap. Source RGBA is synthesized with a
  known clean feathered alpha (plus a semi-transparent interior veil), giving true
  ``clean_alpha`` for ground-truth alpha MAE.
- Real character image: masks come from ``UniversalLayerSegmenter(vlm_backend="local")``.
  There is no manual ground truth, so IoU/Chamfer-vs-truth are reported as null (NOT
  fabricated). Instead we report explicitly named descriptive metrics: consistency
  IoU against the input segmenter proposal (``consistency_iou_vs_input``), area retention,
  perimeter ratio (smoothness proxy), pairwise overlap pixels before/after ownership
  arbitration, original silhouette union coverage, source-alpha MAE, RGB MAE on solid
  interior pixels, and extreme-deformation fold counts/rates on Delaunay meshes.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import os
import platform
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np
from PIL import Image, ImageDraw

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from core.segment_engine import hybrid_vector as hv  # noqa: E402

DEFAULT_INPUT_REL = Path("docs") / "assets" / "demos" / "nona_input.png"
FEATHER_PX = 0.8
SIMPLIFY_EPS = 1.2
# Smallest clean feature in synthetic cases is a radius-9 ornament (~254 px^2) or a
# strand (~200 px^2); synthetic speckles are <=30 px^2. 32 px^2 separates noise islands
# from true anatomy by ~8x and is applied consistently to Potrace turdsize too.
MIN_AREA_PX = 32.0

BACKEND_ORDER = (
    "pixel_baseline",
    "opencv_approx_polydp",
    "hybrid_clipper_cpp",
    "research_potrace",
    "research_vtracer",
)

_TOKEN_RE = None  # compiled lazily to keep import light


# ---------------------------------------------------------------------------
# SVG path & Potrace curve geometry -> EvenOdd polygon rings
# ---------------------------------------------------------------------------


def _token_re():
    global _TOKEN_RE
    if _TOKEN_RE is None:
        import re
        _TOKEN_RE = re.compile(r"[MmLlHhVvCcSsQqTtAaZz]|[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?")
    return _TOKEN_RE


def _sample_cubic(p0: np.ndarray, c1: np.ndarray, c2: np.ndarray, p3: np.ndarray, n: int = 12) -> List[Tuple[float, float]]:
    out = []
    for t in np.linspace(0.0, 1.0, n + 1)[1:]:
        pt = (1 - t) ** 3 * p0 + 3 * (1 - t) ** 2 * t * c1 + 3 * (1 - t) * t * t * c2 + t ** 3 * p3
        out.append((float(pt[0]), float(pt[1])))
    return out


def _sample_quadratic(p0: np.ndarray, c1: np.ndarray, p2: np.ndarray, n: int = 10) -> List[Tuple[float, float]]:
    out = []
    for t in np.linspace(0.0, 1.0, n + 1)[1:]:
        pt = (1 - t) ** 2 * p0 + 2 * (1 - t) * t * c1 + t * t * p2
        out.append((float(pt[0]), float(pt[1])))
    return out


def _sample_arc(x1: float, y1: float, rx: float, ry: float, phi_deg: float,
                large_arc: int, sweep: int, x2: float, y2: float) -> List[Tuple[float, float]]:
    """SVG endpoint-to-center elliptical arc conversion (F.6.5)."""
    rx, ry = abs(rx), abs(ry)
    if rx < 1e-9 or ry < 1e-9 or (abs(x2 - x1) < 1e-12 and abs(y2 - y1) < 1e-12):
        return [(x2, y2)]
    phi = math.radians(phi_deg % 360.0)
    cp, sp = math.cos(phi), math.sin(phi)
    dx, dy = 0.5 * (x1 - x2), 0.5 * (y1 - y2)
    xp = cp * dx + sp * dy
    yp = -sp * dx + cp * dy
    lam = (xp * xp) / (rx * rx) + (yp * yp) / (ry * ry)
    if lam > 1.0:
        s = math.sqrt(lam)
        rx *= s
        ry *= s
    num = rx * rx * ry * ry - rx * rx * yp * yp - ry * ry * xp * xp
    den = rx * rx * yp * yp + ry * ry * xp * xp
    coef = math.sqrt(max(0.0, num / max(den, 1e-18)))
    if large_arc == sweep:
        coef = -coef
    cxp = coef * (rx * yp / ry)
    cyp = -coef * (ry * xp / rx)
    cx = cp * cxp - sp * cyp + 0.5 * (x1 + x2)
    cy = sp * cxp + cp * cyp + 0.5 * (y1 + y2)

    def ang(ux: float, uy: float, vx: float, vy: float) -> float:
        dot = ux * vx + uy * vy
        ln = math.hypot(ux, uy) * math.hypot(vx, vy)
        a = math.acos(max(-1.0, min(1.0, dot / max(ln, 1e-18))))
        if ux * vy - uy * vx < 0:
            a = -a
        return a

    theta1 = ang(1.0, 0.0, (xp - cxp) / rx, (yp - cyp) / ry)
    dtheta = ang((xp - cxp) / rx, (yp - cyp) / ry, (-xp - cxp) / rx, (-yp - cyp) / ry)
    if not sweep and dtheta > 0:
        dtheta -= 2 * math.pi
    elif sweep and dtheta < 0:
        dtheta += 2 * math.pi
    steps = max(4, int(math.ceil(abs(dtheta) / (math.pi / 24.0))))
    pts = []
    for t in np.linspace(0.0, 1.0, steps + 1)[1:]:
        th = theta1 + t * dtheta
        x = cx + rx * math.cos(th) * cp - ry * math.sin(th) * sp
        y = cy + rx * math.cos(th) * sp + ry * math.sin(th) * cp
        pts.append((x, y))
    return pts


def parse_svg_d(d: str) -> List[np.ndarray]:
    """Parse an SVG path ``d`` string into closed subpath rings (float64 Nx2)."""
    toks = _token_re().findall(d)
    i = 0
    n_tok = len(toks)
    rings: List[np.ndarray] = []
    cur: List[Tuple[float, float]] = []
    cmd: Optional[str] = None
    x = y = sx = sy = 0.0
    prev_ctrl: Optional[np.ndarray] = None
    prev_cmd_upper = ""

    def num() -> float:
        nonlocal i
        v = float(toks[i])
        i += 1
        return v

    while i < n_tok:
        if toks[i].isalpha():
            cmd = toks[i]
            i += 1
            if cmd in ("Z", "z"):
                if len(cur) >= 3:
                    rings.append(np.asarray(cur, dtype=np.float64))
                cur = []
                x, y = sx, sy
                prev_ctrl = None
                prev_cmd_upper = "Z"
                cmd = None
                continue
        if cmd is None:
            break
        c = cmd
        rel = c.islower()
        u = c.upper()
        p0 = np.array([x, y], dtype=np.float64)

        if u == "M":
            nx, ny = num(), num()
            if rel:
                nx, ny = nx + x, ny + y
            if len(cur) >= 3:
                rings.append(np.asarray(cur, dtype=np.float64))
            cur = [(nx, ny)]
            x, y = nx, ny
            sx, sy = x, y
            cmd = "l" if rel else "L"
            prev_ctrl = None
            prev_cmd_upper = "M"
        elif u == "L":
            nx, ny = num(), num()
            if rel:
                nx, ny = nx + x, ny + y
            cur.append((nx, ny))
            x, y = nx, ny
            prev_ctrl = None
            prev_cmd_upper = "L"
        elif u == "H":
            nx = num() + (x if rel else 0.0)
            cur.append((nx, y))
            x = nx
            prev_ctrl = None
            prev_cmd_upper = "H"
        elif u == "V":
            ny = num() + (y if rel else 0.0)
            cur.append((x, ny))
            y = ny
            prev_ctrl = None
            prev_cmd_upper = "V"
        elif u == "C":
            c1x, c1y, c2x, c2y, ex, ey = num(), num(), num(), num(), num(), num()
            if rel:
                c1x, c1y = c1x + x, c1y + y
                c2x, c2y = c2x + x, c2y + y
                ex, ey = ex + x, ey + y
            c1 = np.array([c1x, c1y])
            c2 = np.array([c2x, c2y])
            p3 = np.array([ex, ey])
            cur.extend(_sample_cubic(p0, c1, c2, p3, n=12))
            x, y = ex, ey
            prev_ctrl = c2
            prev_cmd_upper = "C"
        elif u == "S":
            c2x, c2y, ex, ey = num(), num(), num(), num()
            if rel:
                c2x, c2y = c2x + x, c2y + y
                ex, ey = ex + x, ey + y
            if prev_cmd_upper in ("C", "S") and prev_ctrl is not None:
                c1 = 2.0 * p0 - prev_ctrl
            else:
                c1 = p0.copy()
            c2 = np.array([c2x, c2y])
            p3 = np.array([ex, ey])
            cur.extend(_sample_cubic(p0, c1, c2, p3, n=12))
            x, y = ex, ey
            prev_ctrl = c2
            prev_cmd_upper = "S"
        elif u == "Q":
            qx, qy, ex, ey = num(), num(), num(), num()
            if rel:
                qx, qy = qx + x, qy + y
                ex, ey = ex + x, ey + y
            qc = np.array([qx, qy])
            p3 = np.array([ex, ey])
            cur.extend(_sample_quadratic(p0, qc, p3, n=10))
            x, y = ex, ey
            prev_ctrl = qc
            prev_cmd_upper = "Q"
        elif u == "T":
            ex, ey = num(), num()
            if rel:
                ex, ey = ex + x, ey + y
            if prev_cmd_upper in ("Q", "T") and prev_ctrl is not None:
                qc = 2.0 * p0 - prev_ctrl
            else:
                qc = p0.copy()
            p3 = np.array([ex, ey])
            cur.extend(_sample_quadratic(p0, qc, p3, n=10))
            x, y = ex, ey
            prev_ctrl = qc
            prev_cmd_upper = "T"
        elif u == "A":
            rx, ry, rot, laf, swf, ex, ey = num(), num(), num(), num(), num(), num(), num()
            if rel:
                ex, ey = ex + x, ey + y
            cur.extend(_sample_arc(x, y, rx, ry, rot, int(laf), int(swf), ex, ey))
            x, y = ex, ey
            prev_ctrl = None
            prev_cmd_upper = "A"
        else:
            break

    if len(cur) >= 3:
        rings.append(np.asarray(cur, dtype=np.float64))
    return rings


def _potrace_refine(mask_bool: np.ndarray, turdsize: int = 8, alphamax: float = 1.0,
                    opticurve: bool = True, opttolerance: float = 0.2) -> Tuple[np.ndarray, List[np.ndarray], Dict[str, Any]]:
    """Research-only Potrace boundary tracing (lazy import, GPLv2+ potracer package)."""
    try:
        import potrace  # research-only; module name is ``potrace`` for PyPI package ``potracer``
    except ImportError:
        import potracer as potrace  # fallback import alias if an alternative build exposes it

    # potrace.Bitmap.__init__ calls self.invert(), so foreground m must be passed as ~m.
    bitmap = potrace.Bitmap(np.logical_not(np.asarray(mask_bool, dtype=bool)))
    traced = bitmap.trace(turdsize=int(turdsize), alphamax=float(alphamax), opticurve=bool(opticurve), opttolerance=float(opttolerance))
    rings: List[np.ndarray] = []
    shift = -0.5  # Potrace works in pixel-corner coordinates; convert to pixel centers.
    for curve in traced:
        pts: List[Tuple[float, float]] = [(curve.start_point.x + shift, curve.start_point.y + shift)]
        for seg in curve.segments:
            if getattr(seg, "is_corner", False):
                pts.append((seg.c.x + shift, seg.c.y + shift))
                pts.append((seg.end_point.x + shift, seg.end_point.y + shift))
            else:
                p0 = np.asarray(pts[-1]) - shift
                c1 = np.array([seg.c1.x, seg.c1.y], dtype=np.float64)
                c2 = np.array([seg.c2.x, seg.c2.y], dtype=np.float64)
                p3 = np.array([seg.end_point.x, seg.end_point.y], dtype=np.float64)
                for px, py in _sample_cubic(p0, c1, c2, p3, n=12):
                    pts.append((px + shift, py + shift))
        if len(pts) >= 3:
            rings.append(np.asarray(pts, dtype=np.float64))
    clean_rings = [r for r in rings if abs(hv._signed_area(r)) >= 1.0]
    hard = hv._rasterize_rings(clean_rings, mask_bool.shape, rule="evenodd") if clean_rings else np.zeros_like(mask_bool, dtype=bool)
    meta = {"n_curves": len(clean_rings), "trace_param_turdsize": turdsize, "alphamax": alphamax, "opttolerance": opttolerance}
    return hard, clean_rings, meta


def _vtracer_refine(mask_bool: np.ndarray, mode: str = "spline", filter_speckle: int = 4) -> Tuple[np.ndarray, List[np.ndarray], Dict[str, Any]]:
    """Research-only VTracer boundary tracing (lazy import, MIT OR Apache-2.0)."""
    import vtracer

    m = np.asarray(mask_bool, dtype=bool)
    h, w = m.shape
    rgba = np.empty((h, w, 4), dtype=np.uint8)
    rgba[m] = (0, 0, 0, 255)           # black ink on white opaque background for bw mode
    rgba[~m] = (255, 255, 255, 255)
    cfg = vtracer.Config(
        clustering="bw", hierarchical="stacked", mode=mode, filter_speckle=int(filter_speckle),
        color_precision=6, layer_difference=16, corner_threshold=60, length_threshold=4.0,
        max_iterations=10, splice_threshold=45, path_precision=2,
    )
    svg_text = vtracer.convert_pixels(rgba.tobytes(), int(w), int(h), cfg)
    root = ET.fromstring(svg_text)
    rings: List[np.ndarray] = []
    n_paths = 0
    for el in root.iter():
        if not el.tag.endswith("path"):
            continue
        fill = str(el.attrib.get("fill", "#000000")).upper()
        if fill not in ("#000000", "BLACK"):
            continue
        n_paths += 1
        for r in parse_svg_d(el.attrib.get("d", "")):
            if r.shape[0] >= 3 and abs(hv._signed_area(r)) >= 1.0:
                rings.append(r)
    hard = hv._rasterize_rings(rings, (h, w), rule="evenodd") if rings else np.zeros((h, w), dtype=bool)
    meta = {"n_paths": n_paths, "n_rings": len(rings), "mode": mode, "filter_speckle": filter_speckle}
    return hard, rings, meta


# ---------------------------------------------------------------------------
# Shared arbitration, compositing, and metrics
# ---------------------------------------------------------------------------


def _shared_arbitrate(
    refined: Dict[str, np.ndarray],
    input_masks: Dict[str, np.ndarray],
    orig_alpha: np.ndarray,
    order: Sequence[str],
) -> Tuple[Dict[str, np.ndarray], int, int]:
    """Identical ownership partition applied to every backend's refined hard masks.

    ``order`` is back-to-front draw order: front layers win contested overlap pixels
    (matching LayerComposer._drop_growth_into_front); unclaimed pixels from the
    original foreground union (with source alpha > 0) go to the nearest owner.
    """
    names = list(refined.keys())
    h, w = orig_alpha.shape
    order_rank = {n: i for i, n in enumerate(order)}
    ordered_names = sorted(names, key=lambda n: (order_rank.get(n, len(names)), n))

    best_owner = np.full((h, w), -1, dtype=np.int32)
    cover_count = np.zeros((h, w), dtype=np.uint8)
    union_input = np.zeros((h, w), dtype=bool)
    idx_of = {n: i for i, n in enumerate(names)}
    for n in ordered_names:
        b = np.asarray(refined[n], dtype=bool)
        cover_count += b.astype(np.uint8)
        union_input |= np.asarray(input_masks[n], dtype=bool)
        best_owner[b] = idx_of[n]

    overlap_px = int((cover_count > 1).sum())
    unclaimed_filled = 0
    covered = best_owner >= 0
    unclaimed = union_input & (orig_alpha > 0) & ~covered
    if unclaimed.any() and covered.any():
        _, nearest = cv2.distanceTransformWithLabels(
            (best_owner < 0).astype(np.uint8), cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL
        )
        label_lookup = np.zeros(int(nearest.max()) + 1, dtype=np.int32)
        fixed = best_owner >= 0
        label_lookup[nearest[fixed]] = best_owner[fixed]
        best_owner[unclaimed] = label_lookup[nearest[unclaimed]]
        unclaimed_filled = int(unclaimed.sum())
    elif unclaimed.any():
        # Degenerate case: every refined mask vanished -> fall back to input ownership arbitration.
        best_owner[unclaimed] = 0
        unclaimed_filled = int(unclaimed.sum())

    out = {n: (best_owner == i) for i, n in enumerate(names)}
    return out, overlap_px, unclaimed_filled


def _pairwise_overlap_pixels(masks: Dict[str, np.ndarray]) -> int:
    vals = list(masks.values())
    if len(vals) < 2:
        return 0
    stack = np.stack([np.asarray(m, dtype=bool) for m in vals], axis=0)
    return int((stack.sum(axis=0) > 1).sum())


def _composite_over(layers: Sequence[np.ndarray], order: Sequence[int]) -> np.ndarray:
    """Standard Porter-Duff source-over compositing in back-to-front ``order``."""
    h, w = layers[0].shape[:2]
    acc_rgb = np.zeros((h, w, 3), dtype=np.float32)
    acc_a = np.zeros((h, w, 1), dtype=np.float32)
    for idx in order:
        lay = layers[idx].astype(np.float32)
        a = lay[..., 3:4] / 255.0
        rgb = lay[..., :3]
        out_a = a + acc_a * (1.0 - a)
        premul = rgb * a + acc_rgb * acc_a * (1.0 - a)
        acc_rgb = np.where(out_a > 1e-6, premul / np.maximum(out_a, 1e-6), 0.0)
        acc_a = out_a
    out = np.zeros((h, w, 4), dtype=np.uint8)
    out[..., :3] = np.clip(np.rint(acc_rgb), 0, 255).astype(np.uint8)
    out[..., 3] = np.clip(np.rint(acc_a[..., 0] * 255.0), 0, 255).astype(np.uint8)
    return out


def _contour_points(mask: np.ndarray) -> np.ndarray:
    cs, _ = cv2.findContours(np.asarray(mask, dtype=np.uint8), cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)
    if not cs:
        return np.zeros((0, 2), dtype=np.float64)
    return np.vstack([c.reshape(-1, 2) for c in cs]).astype(np.float64)


def _boundary_distance_metrics(pred: np.ndarray, truth: np.ndarray) -> Dict[str, Optional[float]]:
    from scipy.spatial import cKDTree
    pp = _contour_points(pred)
    tp = _contour_points(truth)
    if pp.shape[0] == 0 or tp.shape[0] == 0:
        return {"chamfer_px": None, "hausdorff_px": None}
    t_tree = cKDTree(tp)
    p_tree = cKDTree(pp)
    d_fwd, _ = t_tree.query(pp, k=1)   # pred boundary -> truth boundary
    d_bwd, _ = p_tree.query(tp, k=1)   # truth boundary -> pred boundary
    ch = 0.5 * (float(np.mean(d_fwd)) + float(np.mean(d_bwd)))
    hd = float(max(np.max(d_fwd), np.max(d_bwd)))
    return {"chamfer_px": ch, "hausdorff_px": hd}


def _iou(a: np.ndarray, b: np.ndarray) -> float:
    a = np.asarray(a, dtype=bool)
    b = np.asarray(b, dtype=bool)
    inter = int(np.logical_and(a, b).sum())
    uni = int(np.logical_or(a, b).sum())
    return float(inter) / float(uni) if uni > 0 else 1.0


def _perimeter_px(mask: np.ndarray) -> float:
    cs, _ = cv2.findContours(np.asarray(mask, dtype=np.uint8), cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)
    return float(sum(cv2.arcLength(c, True) for c in cs))


def _mesh_fold_stats(hard_mask: np.ndarray, rings: Optional[List[np.ndarray]] = None,
                     interior_spacing: float = 20.0, contour_spacing: float = 10.0) -> Tuple[Dict[str, Any], float]:
    t0 = time.perf_counter()
    use_rings = None
    if rings:
        use_rings = [np.asarray(r, dtype=np.float64) for r in rings if len(r) >= 3 and abs(hv._signed_area(r)) >= 4.0]
        if not use_rings:
            use_rings = None
    mesh = hv.build_vector_constrained_mesh(
        hard_mask, rings=use_rings, interior_spacing=interior_spacing, contour_spacing=contour_spacing,
    )
    audit = hv.audit_deformation_folds(mesh)
    dt_ms = (time.perf_counter() - t0) * 1000.0
    return {
        "mesh_engine": mesh.get("engine"),
        "fold_engine": audit.get("engine"),
        "mesh_vertices": audit["n_vertices"],
        "mesh_triangles": audit["n_triangles"],
        "keyform_fold_count": audit["keyform_fold_count"],
        "fold_rate": audit["fold_rate"],
        "folds_per_form": audit["folds_per_form"],
        "degenerate_rest_count": audit["degenerate_rest_count"],
    }, dt_ms


# ---------------------------------------------------------------------------
# Synthetic case generators (clean geometry built first; noise added after)
# ---------------------------------------------------------------------------


def _texture_rgba(clean_mask: np.ndarray, seed: int, extra_veil: bool = True) -> Tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    h, w = clean_mask.shape
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    tex_noise = rng.uniform(-32, 32, size=(h, w))
    r = 125.0 + 70.0 * np.sin(xx * 0.055 + yy * 0.023) + 34.0 * np.sin((xx + yy) * 0.42) + tex_noise
    g = 100.0 + 60.0 * np.cos(yy * 0.071 - xx * 0.019) + 28.0 * np.cos((xx - 2 * yy) * 0.31) + tex_noise
    b = 150.0 + 65.0 * np.sin(np.hypot(xx - 0.4 * w, yy - 0.3 * h) * 0.08) + tex_noise
    # Local warm accent patch to ensure non-stationary color distribution
    accent = ((xx - 0.62 * w) / (0.16 * w)) ** 2 + ((yy - 0.44 * h) / (0.14 * h)) ** 2 < 1.0
    r[accent] = np.clip(r[accent] + 55, 0, 255)
    b[accent] = np.clip(b[accent] - 40, 0, 255)

    u = clean_mask.astype(np.uint8)
    sdf = cv2.distanceTransform(u, cv2.DIST_L2, cv2.DIST_MASK_PRECISE) - cv2.distanceTransform(
        (1 - u).astype(np.uint8), cv2.DIST_L2, cv2.DIST_MASK_PRECISE
    )
    alpha_f = np.where(sdf >= 4.0, 255.0, np.clip(128.0 + sdf * 32.0, 0.0, 255.0))
    if extra_veil:
        veil = ((xx - 0.38 * w) / (0.07 * w)) ** 2 + ((yy - 0.56 * h) / (0.07 * h)) ** 2 < 1.0
        veil &= cv2.erode(u, np.ones((7, 7), np.uint8)) > 0
        alpha_f[veil] = 146.0  # semi-transparent interior veil (never flattened to 255)
    alpha_clean = np.rint(alpha_f).astype(np.uint8)
    rgba = np.stack([
        np.clip(np.rint(r), 0, 255).astype(np.uint8),
        np.clip(np.rint(g), 0, 255).astype(np.uint8),
        np.clip(np.rint(b), 0, 255).astype(np.uint8),
        alpha_clean,
    ], axis=-1)
    return rgba, alpha_clean


def _add_burrs_and_speckles(mask: np.ndarray, seed: int, n_burrs: int = 36, speckles: int = 14) -> np.ndarray:
    rng = np.random.default_rng(seed)
    h, w = mask.shape
    u = mask.astype(np.uint8)
    sdf = cv2.distanceTransform(u, cv2.DIST_L2, cv2.DIST_MASK_PRECISE) - cv2.distanceTransform(
        (1 - u).astype(np.uint8), cv2.DIST_L2, cv2.DIST_MASK_PRECISE
    )
    field_noise = cv2.GaussianBlur(rng.normal(0, 1.8, (h, w)).astype(np.float32), (0, 0), 1.0)
    noisy = (sdf + field_noise) > 0.0

    contours, _ = cv2.findContours(u, cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)
    all_pts = np.vstack([c.reshape(-1, 2) for c in contours])
    # Estimate local outward normal via SDF gradient so burrs work on holes too.
    gy, gx = np.gradient(sdf)
    for _ in range(n_burrs):
        px, py = all_pts[int(rng.integers(0, len(all_pts)))]
        x, y = int(px), int(py)
        if not (2 <= x < w - 2 and 2 <= y < h - 2):
            continue
        gx_v, gy_v = float(gx[y, x]), float(gy[y, x])
        norm = math.hypot(gx_v, gy_v)
        if norm < 1e-6:
            continue
        # sdf is positive inside, so its gradient points inward; negate for outward normal.
        out_x, out_y = -gx_v / norm, -gy_v / norm
        if rng.random() < 0.5:
            # Outward convex tooth (3px wide, ~6px tall).
            for t in np.linspace(-1.0, 5.5, 12):
                cxp = int(round(x + out_x * t))
                cyp = int(round(y + out_y * t))
                cv2.circle(noisy.view(np.uint8), (cxp, cyp), 1, 1, -1)
        else:
            # Inward narrow notch (3px wide, ~5px deep).
            for d in np.linspace(-1.0, 4.5, 10):
                cxp = int(round(x - out_x * d))
                cyp = int(round(y - out_y * d))
                cv2.circle(noisy.view(np.uint8), (cxp, cyp), 1, 0, -1)
    for _ in range(speckles):
        cxp = int(rng.integers(6, w - 6))
        cyp = int(rng.integers(6, h - 6))
        rad = int(rng.integers(2, 4))
        # Keep detached speckles mostly in the background band near the part
        cv2.circle(noisy.view(np.uint8), (cxp, cyp), rad, 1, -1)
    return noisy


def _thin_truth_mask(clean_mask: np.ndarray) -> np.ndarray:
    dt = cv2.distanceTransform(clean_mask.astype(np.uint8), cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
    return clean_mask & (dt < 3.0)


def make_synthetic_cases() -> List[Dict[str, Any]]:
    cases: List[Dict[str, Any]] = []

    # Case 1: organic blob with two interior holes + burrs + slots + semi-transparent veil (seed 2027)
    h = w = 256
    yy, xx = np.mgrid[0:h, 0:w]
    ang = np.arctan2(yy - 128.0, xx - 128.0)
    rad = 86.0 + 9.0 * np.sin(3.0 * ang) + 5.0 * np.cos(5.0 * ang)
    outer = np.hypot(xx - 128.0, yy - 128.0) <= rad
    hole1 = ((xx - 102.0) / 15.0) ** 2 + ((yy - 112.0) / 19.0) ** 2 <= 1.0
    hole2 = ((xx - 156.0) / 12.0) ** 2 + ((yy - 148.0) / 13.0) ** 2 <= 1.0
    clean = outer & ~hole1 & ~hole2
    rgba, alpha_clean = _texture_rgba(clean, seed=2027)
    noisy = _add_burrs_and_speckles(clean, seed=2027, n_burrs=44, speckles=18)
    cases.append({
        "name": "synth_holes_burrs_s2027",
        "kind": "synthetic_single",
        "seed": 2027,
        "source_rgba": rgba,
        "alpha_clean": alpha_clean,
        "input_masks": {"part": noisy},
        "clean_parts": {"part": clean},
        "order": ["part"],
        "thin_truth": _thin_truth_mask(clean),
        "description": "双内孔有机轮廓 + 44 处窄毛刺/凹口 + 18 个碎岛噪点 + 边界场扰动 + 内部 146 alpha 半透明薄纱",
    })

    # Case 2: thin curved hair strands / slender limbs tapering from ~6px to 2px (seed 2028)
    h = w = 256
    clean = np.zeros((h, w), dtype=np.uint8)
    cv2.circle(clean.view(np.uint8), (128, 82), 52, 1, -1)  # head core
    strands_spec = [
        ((104, 105), -0.35, 118.0, 3),
        ((128, 118), 0.05, 124.0, 3),
        ((152, 105), 0.38, 116.0, 3),
        ((88, 92), -0.62, 96.0, 2),
    ]
    for (x0, y0), lean, length, width_px in strands_spec:
        pts = []
        for t in np.linspace(0.0, 1.0, 90):
            px = x0 + lean * length * t + 9.0 * math.sin(math.pi * t) * (1 if lean >= 0 else -1)
            py = y0 + length * t * (0.86 if abs(lean) > 0.4 else 1.0)
            pts.append((int(round(px)), int(round(py))))
        for i in range(len(pts) - 1):
            t = i / max(1, len(pts) - 1)
            th = max(2, int(round(width_px * (1.0 - 0.45 * t))))
            cv2.line(clean.view(np.uint8), pts[i], pts[i + 1], 1, thickness=th)
    cv2.circle(clean.view(np.uint8), (196, 62), 9, 1, -1)  # detached hair ornament
    clean_b = clean > 0
    rgba, alpha_clean = _texture_rgba(clean_b, seed=2028)
    noisy = _add_burrs_and_speckles(clean_b, seed=2028, n_burrs=30, speckles=20)
    cases.append({
        "name": "synth_thin_strands_s2028",
        "kind": "synthetic_single",
        "seed": 2028,
        "source_rgba": rgba,
        "alpha_clean": alpha_clean,
        "input_masks": {"part": noisy},
        "clean_parts": {"part": clean_b},
        "order": ["part"],
        "thin_truth": _thin_truth_mask(clean_b),
        "description": "4 条弯曲渐细发梢/细长肢体（宽 2~3px）+ 头部主体 + 独立发饰圆点 + 毛刺/碎岛 + 半透明羽化",
    })

    # Case 3: overlapping parts (back hair, torso, front arm) + burrs + occlusion overlap (seed 2029)
    h = w = 256
    c_back = (((xx - 128.0) / 68.0) ** 2 + ((yy - 122.0) / 94.0) ** 2) <= 1.0
    c_torso = (((xx - 128.0) / 44.0) ** 2 + ((yy - 158.0) / 66.0) ** 2) <= 1.0
    c_arm = np.zeros((h, w), dtype=np.uint8)
    cv2.line(c_arm.view(np.uint8), (78, 128), (176, 168), 1, thickness=28)
    cv2.circle(c_arm.view(np.uint8), (176, 168), 14, 1, -1)
    c_arm_b = c_arm > 0

    clean_parts = {
        "hair_back": c_back & ~c_torso & ~c_arm_b,
        "torso": c_torso & ~c_arm_b,
        "arm_front": c_arm_b,
    }
    union_clean = c_back | c_torso | c_arm_b
    rgba, alpha_clean = _texture_rgba(union_clean, seed=2029, extra_veil=True)
    input_masks = {
        "hair_back": _add_burrs_and_speckles(c_back, seed=20291, n_burrs=30, speckles=10),
        "torso": _add_burrs_and_speckles(c_torso, seed=20292, n_burrs=24, speckles=8),
        "arm_front": _add_burrs_and_speckles(c_arm_b, seed=20293, n_burrs=20, speckles=8),
    }
    # Restrict speckle-only pixels far outside union to avoid non-physical far-field overlaps? Keep natural segmenter overlap.
    thin_union = _thin_truth_mask(union_clean)
    cases.append({
        "name": "synth_occlusion_overlap_s2029",
        "kind": "synthetic_multi",
        "seed": 2029,
        "source_rgba": rgba,
        "alpha_clean": alpha_clean,
        "input_masks": input_masks,
        "clean_parts": clean_parts,
        "order": ["hair_back", "torso", "arm_front"],
        "thin_truth": thin_union,
        "description": "后层头发/中层躯干/前层手臂三部件遮挡重叠（输入归属 mask 含重叠区）+ 毛刺/碎岛 + 复杂条纹纹理",
    })

    # Case 4: deep concave 7-lobe star/ribbon with锯齿 teeth and pinholes (seed 2030)
    h = w = 256
    ang = np.arctan2(yy - 128.0, xx - 128.0)
    rad = 62.0 + 32.0 * np.cos(7.0 * ang)
    star = np.hypot(xx - 128.0, yy - 128.0) <= rad
    hole_c = (xx - 128.0) ** 2 + (yy - 128.0) ** 2 <= 12.0 ** 2
    clean = star & ~hole_c
    rgba, alpha_clean = _texture_rgba(clean, seed=2030)
    noisy = _add_burrs_and_speckles(clean, seed=2030, n_burrs=48, speckles=22)
    cases.append({
        "name": "synth_star_concave_s2030",
        "kind": "synthetic_single",
        "seed": 2030,
        "source_rgba": rgba,
        "alpha_clean": alpha_clean,
        "input_masks": {"part": noisy},
        "clean_parts": {"part": clean},
        "order": ["part"],
        "thin_truth": _thin_truth_mask(clean),
        "description": "7 瓣深凹星形（凹口深度 ~32px）+ 中心孔洞 + 48 处锯齿毛刺/缺口 + 碎岛 + 强纹理",
    })
    return cases


def build_real_case(input_path: Path, max_parts: int = 8) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    from core.segment_engine.universal_layering import UniversalLayerSegmenter

    t0 = time.perf_counter()
    with Image.open(input_path) as im:
        pil_img = im.convert("RGBA")
        src_wh = pil_img.size
    seg = UniversalLayerSegmenter(vlm_backend="local")
    raw_masks, understanding, cut_img, report = seg.segment_with_understanding(pil_img)
    seg_ms = (time.perf_counter() - t0) * 1000.0

    src_rgba = np.asarray(cut_img.convert("RGBA")).copy()
    area_sorted = sorted(
        ((n, int(np.asarray(m).astype(bool).sum())) for n, m in raw_masks.items() if int(np.asarray(m).astype(bool).sum()) >= 300),
        key=lambda kv: kv[1], reverse=True,
    )
    chosen = area_sorted[:max(1, int(max_parts))]
    std_order = list(getattr(__import__("core.segment_engine.composer", fromlist=["LayerComposer"]).LayerComposer, "STANDARD_LAYER_ORDER", ()))
    chosen_names = [n for n, _ in chosen]
    order_rank = {n: i for i, n in enumerate(std_order)}
    draw_order = sorted(chosen_names, key=lambda n: (order_rank.get(n, len(std_order)), n))

    input_masks = {n: np.asarray(raw_masks[n], dtype=bool) for n in draw_order}
    info = {
        "input_path": str(input_path),
        "canvas_wh": list(src_wh),
        "segmenter": "UniversalLayerSegmenter(vlm_backend='local') -> local_multicue_v1",
        "segmenter_elapsed_ms": round(seg_ms, 2),
        "understanding_backend": getattr(understanding, "backend", None),
        "framing": getattr(understanding.framing, "framing", None),
        "foreground_method": getattr(understanding.foreground, "method", None),
        "total_candidate_parts": len(raw_masks),
        "selected_parts_back_to_front": draw_order,
        "selected_part_areas_px": {n: int(input_masks[n].sum()) for n in draw_order},
        "note": "真实立绘无人工干净真值：不伪造 IoU/真值 Chamfer；仅报告与输入 mask 一致性、面积保持、周长变化、重叠仲裁、源 alpha/RGB 保真与形变翻转指标。",
    }
    case = {
        "name": "real_nona_local_multicue",
        "kind": "real_multi",
        "seed": None,
        "source_rgba": src_rgba,
        "alpha_clean": None,
        "input_masks": input_masks,
        "clean_parts": None,
        "order": draw_order,
        "thin_truth": None,
        "description": "真实角色 nona_input.png 本地多线索理解分层部件（面积前 N 且 >=300px）",
    }
    return case, info


# ---------------------------------------------------------------------------
# Backend runners (all return refined hard masks per part + optional rings + meta)
# ---------------------------------------------------------------------------


def _run_backend_on_part(
    backend: str,
    mask: np.ndarray,
    research_available: Dict[str, Tuple[bool, Optional[str]]],
) -> Tuple[np.ndarray, List[np.ndarray], Dict[str, Any]]:
    if backend == "pixel_baseline":
        item = hv.refine_mask_hybrid(mask, method="pixel", simplify_epsilon=SIMPLIFY_EPS, min_area_px=MIN_AREA_PX, feather_px=FEATHER_PX)
        return item["mask"], item["rings"], {"engine": item["meta"]["engine"]}
    if backend == "opencv_approx_polydp":
        item = hv.refine_mask_hybrid(mask, method="opencv", simplify_epsilon=SIMPLIFY_EPS, min_area_px=MIN_AREA_PX, feather_px=FEATHER_PX)
        return item["mask"], item["rings"], {"engine": item["meta"]["engine"]}
    if backend == "hybrid_clipper_cpp":
        item = hv.refine_mask_hybrid(mask, method="clipper", simplify_epsilon=SIMPLIFY_EPS, min_area_px=MIN_AREA_PX, feather_px=FEATHER_PX)
        meta = dict(item["meta"])
        return item["mask"], item["rings"], meta
    if backend == "research_potrace":
        ok, reason = research_available.get("research_potrace", (False, "not requested"))
        if not ok:
            raise RuntimeError(f"skipped: {reason}")
        hard, rings, meta = _potrace_refine(mask, turdsize=int(MIN_AREA_PX), alphamax=1.0, opticurve=True, opttolerance=0.2)
        meta["engine"] = "potracer_0_0_4_python"
        return hard, rings, meta
    if backend == "research_vtracer":
        ok, reason = research_available.get("research_vtracer", (False, "not requested"))
        if not ok:
            raise RuntimeError(f"skipped: {reason}")
        hard, rings, meta = _vtracer_refine(mask, mode="spline", filter_speckle=int(MIN_AREA_PX))
        meta["engine"] = "vtracer_1_1_0"
        return hard, rings, meta
    raise ValueError(f"Unknown backend {backend}")


def _probe_research_backends(include: bool) -> Dict[str, Tuple[bool, Optional[str]]]:
    if not include:
        return {
            "research_potrace": (False, "disabled: --include-research-backends not passed (default False)"),
            "research_vtracer": (False, "disabled: --include-research-backends not passed (default False)"),
        }
    potrace_state: Tuple[bool, Optional[str]] = (False, None)
    try:
        import potrace  # noqa: F401  (lazy, research-only)

        potrace_state = (True, None)
    except ImportError as exc:
        potrace_state = (False, f"ImportError: {exc}")
    vtracer_state: Tuple[bool, Optional[str]] = (False, None)
    try:
        import vtracer  # noqa: F401  (lazy, research-only)

        vtracer_state = (True, None)
    except ImportError as exc:
        vtracer_state = (False, f"ImportError: {exc}")
    return {"research_potrace": potrace_state, "research_vtracer": vtracer_state}


def evaluate_case_backend(
    case: Dict[str, Any],
    backend: str,
    research_available: Dict[str, Tuple[bool, Optional[str]]],
    preview_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    names = list(case["input_masks"].keys())
    order = list(case["order"])
    src_rgba = case["source_rgba"]
    orig_alpha = src_rgba[..., 3]
    input_masks = case["input_masks"]
    clean_parts = case["clean_parts"]
    is_multi = len(names) > 1

    # Skip cleanly for unavailable research backends (no exception trace spam, explicit reason).
    if backend.startswith("research_"):
        ok, reason = research_available.get(backend, (False, "unknown"))
        if not ok:
            return {"backend": backend, "status": "skipped", "reason": reason}

    try:
        t0 = time.perf_counter()
        refined_hard: Dict[str, np.ndarray] = {}
        rings_map: Dict[str, List[np.ndarray]] = {}
        engines: Dict[str, str] = {}
        extra_meta: Dict[str, Any] = {}
        for n in names:
            hard, rings, meta = _run_backend_on_part(backend, input_masks[n], research_available)
            refined_hard[n] = np.asarray(hard, dtype=bool)
            rings_map[n] = rings
            engines[n] = str(meta.get("engine", backend))
            if backend == "hybrid_clipper_cpp":
                extra_meta[n] = {
                    "engine": meta.get("engine"),
                    "cpp_used": meta.get("cpp_used"),
                    "close_offset_px": meta.get("close_offset_px"),
                    "offset_applied_px": meta.get("offset_applied_px"),
                    "offset_skipped_thin": bool(meta.get("offset_skipped_thin", False)),
                }
        boundary_ms = (time.perf_counter() - t0) * 1000.0

        t1 = time.perf_counter()
        overlap_after_refine_before_arb = _pairwise_overlap_pixels(refined_hard)
        if is_multi:
            final_masks, _, unclaimed_filled = _shared_arbitrate(refined_hard, input_masks, orig_alpha, order)
        else:
            final_masks = refined_hard
            unclaimed_filled = 0

        orig_alpha_f = orig_alpha.astype(np.float32)
        cut_layers: List[np.ndarray] = []
        per_part_metrics: Dict[str, Any] = {}
        per_part_iou_clean: List[float] = []
        per_part_iou_consistency: List[float] = []
        per_part_area_ratio_input: List[float] = []
        per_part_perim_ratio: List[float] = []
        per_part_thin_recall: List[float] = []
        tot_mesh_tris = 0
        tot_keyform_folds = 0
        fold_engines = set()
        mesh_engines = set()
        sum_degenerate_rest = 0
        mesh_deform_ms = 0.0

        for n in names:
            hard_m = final_masks[n]
            soft = hv.soft_alpha_factor(hard_m, feather_px=FEATHER_PX)
            soft_alpha_u8 = np.clip(np.rint(orig_alpha_f * soft), 0.0, 255.0).astype(np.uint8)
            cut = hv.cutout_rgba(src_rgba, soft_alpha_u8)
            cut_layers.append(cut)

            in_m = input_masks[n]
            in_area = max(1, int(in_m.sum()))
            out_area = int(hard_m.sum())
            per_part_iou_consistency.append(_iou(hard_m, in_m))
            per_part_area_ratio_input.append(out_area / float(in_area))
            in_perim = max(1.0, _perimeter_px(in_m))
            per_part_perim_ratio.append(_perimeter_px(hard_m) / in_perim)

            # Mesh built on final (post-arbitration) ownership mask, common spacing for all backends.
            fstats, fms = _mesh_fold_stats(hard_m, rings=None, interior_spacing=20.0, contour_spacing=10.0)
            mesh_deform_ms += fms
            tot_mesh_tris += int(fstats["mesh_triangles"])
            tot_keyform_folds += int(fstats["keyform_fold_count"])
            fold_engines.add(str(fstats["fold_engine"]))
            mesh_engines.add(str(fstats["mesh_engine"]))
            sum_degenerate_rest += int(fstats["degenerate_rest_count"])

            pm: Dict[str, Any] = {
                "area_input_px": in_area,
                "area_output_px": out_area,
                "area_ratio_vs_input": round(out_area / float(in_area), 5),
                "consistency_iou_vs_input": round(per_part_iou_consistency[-1], 5),
                "perimeter_ratio_vs_input": round(per_part_perim_ratio[-1], 5),
                "vector_vertices_input_rings": int(sum(len(r) for r in rings_map[n])) if rings_map[n] else None,
            }
            if clean_parts is not None:
                ct = clean_parts[n]
                ct_iou = _iou(hard_m, ct)
                per_part_iou_clean.append(ct_iou)
                dist = _boundary_distance_metrics(hard_m, ct)
                pm["iou_vs_clean_truth"] = round(ct_iou, 6)
                pm["chamfer_vs_clean_truth_px"] = round(dist["chamfer_px"], 4) if dist["chamfer_px"] is not None else None
                pm["hausdorff_vs_clean_truth_px"] = round(dist["hausdorff_px"], 4) if dist["hausdorff_px"] is not None else None
                # Pixels deep inside truth (eroded >= 3px) measure geometric recall away from AA fringe.
                eroded_ct = cv2.erode(ct.astype(np.uint8), np.ones((7, 7), np.uint8)) > 0
                pm["interior_truth_recall"] = round(float((hard_m & eroded_ct).sum()) / max(1, int(eroded_ct.sum())), 5)
                thin = case.get("thin_truth")
                if thin is not None and int((thin & ct).sum()) > 0:
                    tr = float((hard_m & thin & ct).sum()) / max(1, int((thin & ct).sum()))
                    pm["thin_region_recall"] = round(tr, 5)
                    per_part_thin_recall.append(tr)
            per_part_metrics[n] = pm

        # Composite for physically meaningful multi-part alpha/RGB verification.
        comp_idx = [names.index(n) for n in order if n in names]
        comp_rgba = _composite_over(cut_layers, comp_idx) if is_multi else cut_layers[0]

        # Interior solid region for RGB fidelity: pixels far inside clean truth (or input union for real)
        # and with full source alpha (alpha == 255), eroded by 4px so boundary AA never enters.
        first_name = names[0]
        ref_interior_src = (clean_parts[first_name] if clean_parts is not None else input_masks[first_name]).copy()
        for n in names[1:]:
            ref_interior_src |= clean_parts[n] if clean_parts is not None else input_masks[n]
        interior_solid = (cv2.erode(ref_interior_src.astype(np.uint8), np.ones((9, 9), np.uint8)) > 0) & (orig_alpha == 255)
        if not interior_solid.any():
            interior_solid = (orig_alpha == 255)
        interior_opaque = interior_solid & (comp_rgba[..., 3] == 255)
        solid_interior_alpha_cov = float(interior_opaque.sum()) / max(1, int(interior_solid.sum()))
        rgb_mae_interior = (
            float(np.abs(comp_rgba[interior_opaque, :3].astype(np.float64) - src_rgba[interior_opaque, :3].astype(np.float64)).mean())
            if interior_opaque.any() else None
        )
        # Composite-vs-source RGB MAE over the whole canvas (includes normal Porter-Duff
        # alpha-over compositing of overlapping layers and silhouette shifts). This is
        # distinct from per-layer RGB fidelity, checked directly below on cutout layers.
        rgb_mae_full = float(np.abs(comp_rgba[..., :3].astype(np.float64) - src_rgba[..., :3].astype(np.float64)).mean())
        layer_rgb_mismatch_px = 0
        for cl in cut_layers:
            vis = cl[..., 3] > 0
            if vis.any():
                layer_rgb_mismatch_px += int(np.any(cl[vis, :3] != src_rgba[vis, :3], axis=1).sum())

        alpha_mae_vs_source = float(np.abs(comp_rgba[..., 3].astype(np.float64) - src_rgba[..., 3].astype(np.float64)).mean())
        alpha_mae_vs_clean = None
        if case.get("alpha_clean") is not None:
            alpha_mae_vs_clean = float(np.abs(comp_rgba[..., 3].astype(np.float64) - case["alpha_clean"].astype(np.float64)).mean())

        # Semi-transparent veil preservation: source alpha in (60, 200) and deep inside input/clean truth.
        veil_zone = (orig_alpha >= 60) & (orig_alpha <= 200) & (cv2.erode(ref_interior_src.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0)
        veil_mean_alpha = float(comp_rgba[veil_zone, 3].mean()) if veil_zone.any() else None
        veil_src_mean_alpha = float(orig_alpha[veil_zone].mean()) if veil_zone.any() else None

        # Global silhouette metrics (union of parts vs union of input masks).
        union_in = np.zeros(orig_alpha.shape, dtype=bool)
        union_out = np.zeros(orig_alpha.shape, dtype=bool)
        for n in names:
            union_in |= input_masks[n]
            union_out |= final_masks[n]
        silhouette_coverage = float((union_in & union_out).sum()) / max(1, int(union_in.sum()))
        overlap_after = _pairwise_overlap_pixels(final_masks)

        thin_overall_recall = None
        if case.get("thin_truth") is not None:
            tt = case["thin_truth"]
            thin_overall_recall = round(float((union_out & tt).sum()) / max(1, int(tt.sum())), 5)

        macro_iou_truth = float(np.mean(per_part_iou_clean)) if per_part_iou_clean else None
        # Mean Chamfer/Hausdorff across parts when single-part: exact value; multi-part: mean across parts.
        mean_ch = None
        mean_hd = None
        if clean_parts is not None:
            chs = [per_part_metrics[n]["chamfer_vs_clean_truth_px"] for n in names if per_part_metrics[n]["chamfer_vs_clean_truth_px"] is not None]
            hds = [per_part_metrics[n]["hausdorff_vs_clean_truth_px"] for n in names if per_part_metrics[n]["hausdorff_vs_clean_truth_px"] is not None]
            mean_ch = float(np.mean(chs)) if chs else None
            mean_hd = float(np.mean(hds)) if hds else None

        total_cutout_ms = (time.perf_counter() - t1) * 1000.0
        if preview_dir is not None:
            try:
                union_m = np.zeros(orig_alpha.shape, dtype=bool)
                for n in names:
                    union_m |= final_masks[n]
                save_overlay_png(case, backend, union_m, preview_dir / f"{case['name']}_{backend}.png")
            except Exception as exc:
                # Preview failure must not hide benchmark metrics; recorded in result.
                preview_note = f"{type(exc).__name__}: {exc}"
            else:
                preview_note = None
        else:
            preview_note = None
        return {
            "preview_error": preview_note,
            "backend": backend,
            "status": "ok",
            "engines": sorted(set(engines.values())),
            "metrics": {
                "iou_vs_clean_truth_macro": round(macro_iou_truth, 6) if macro_iou_truth is not None else None,
                "chamfer_vs_clean_truth_px_mean": round(mean_ch, 4) if mean_ch is not None else None,
                "hausdorff_vs_clean_truth_px_mean": round(mean_hd, 4) if mean_hd is not None else None,
                "consistency_iou_vs_input_mean": round(float(np.mean(per_part_iou_consistency)), 5),
                "area_ratio_vs_input_mean": round(float(np.mean(per_part_area_ratio_input)), 5),
                "perimeter_ratio_vs_input_mean": round(float(np.mean(per_part_perim_ratio)), 5),
                "thin_truth_recall": thin_overall_recall,
                "input_overlap_pixels": _pairwise_overlap_pixels(input_masks) if is_multi else 0,
                "overlap_pixels_after_refine_before_arb": overlap_after_refine_before_arb if is_multi else 0,
                "overlap_pixels_final": overlap_after,
                "unclaimed_pixels_filled": unclaimed_filled,
                "silhouette_union_coverage_vs_input": round(silhouette_coverage, 5),
                "rgb_mae_interior_solid": round(rgb_mae_interior, 6) if rgb_mae_interior is not None else None,
                "solid_interior_alpha_coverage": round(solid_interior_alpha_cov, 5),
                "rgb_mae_all_pixels": round(rgb_mae_full, 6),
                "layer_rgb_mismatch_px_on_alpha_gt0": layer_rgb_mismatch_px,
                "alpha_mae_vs_clean_alpha": round(alpha_mae_vs_clean, 4) if alpha_mae_vs_clean is not None else None,
                "alpha_mae_vs_source_alpha": round(alpha_mae_vs_source, 4),
                "veil_alpha_mean_out_vs_src": (
                    [round(veil_mean_alpha, 2), round(veil_src_mean_alpha, 2)]
                    if veil_mean_alpha is not None and veil_src_mean_alpha is not None else None
                ),
                "mesh_triangles_total": tot_mesh_tris,
                "keyform_fold_count": tot_keyform_folds,
                "fold_rate": round(tot_keyform_folds / float(max(1, tot_mesh_tris * 3)), 6),
                "degenerate_rest_count": sum_degenerate_rest,
                "fold_engine": sorted(fold_engines),
                "mesh_engine": sorted(mesh_engines),
                "boundary_ms": round(boundary_ms, 2),
                "arbitration_and_cutout_ms": round(total_cutout_ms, 2),
                "mesh_and_deform_ms": round(mesh_deform_ms, 2),
            },
            "hybrid_details": extra_meta if backend == "hybrid_clipper_cpp" else None,
            "per_part": per_part_metrics,
        }
    except RuntimeError as exc:
        msg = str(exc)
        if msg.startswith("skipped:"):
            return {"backend": backend, "status": "skipped", "reason": msg[len("skipped:"):].strip()}
        return {"backend": backend, "status": "error", "reason": f"{type(exc).__name__}: {msg}"}
    except Exception as exc:  # report honestly, do not crash other backends/cases
        return {"backend": backend, "status": "error", "reason": f"{type(exc).__name__}: {exc}"}


# ---------------------------------------------------------------------------
# Visual preview artifacts (written under --output, never inside the repo)
# ---------------------------------------------------------------------------


def save_overlay_png(
    case: Dict[str, Any], backend: str, final_union_or_mask: np.ndarray, out_path: Path,
) -> None:
    src = case["source_rgba"]
    h, w = src.shape[:2]
    canvas = src.copy().astype(np.float32)
    # Dim background for contrast
    bg = (src[..., 3] == 0)
    canvas[bg, :3] *= 0.35
    im = Image.fromarray(np.clip(canvas, 0, 255).astype(np.uint8), "RGBA").convert("RGB")
    draw = ImageDraw.Draw(im)

    # Draw reference clean contours in green (or input contours in blue on real cases)
    ref_masks = case["clean_parts"] if case["clean_parts"] is not None else case["input_masks"]
    for n, m in ref_masks.items():
        cs, _ = cv2.findContours(np.asarray(m, dtype=np.uint8), cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
        for c in cs:
            pts = [tuple(int(v) for v in p[0]) for p in c]
            if len(pts) >= 2:
                draw.line(pts + [pts[0]], fill=(0, 255, 0), width=1)

    cs_p, _ = cv2.findContours(np.asarray(final_union_or_mask, dtype=np.uint8), cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    for c in cs_p:
        pts = [tuple(int(v) for v in p[0]) for p in c]
        if len(pts) >= 2:
            draw.line(pts + [pts[0]], fill=(255, 40, 40), width=1)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    im.save(out_path)


# ---------------------------------------------------------------------------
# Summary table formatting & main
# ---------------------------------------------------------------------------


def _fmt(v: Any, digits: int = 4) -> str:
    if v is None:
        return "—"
    if isinstance(v, float):
        return f"{v:.{digits}f}"
    return str(v)


def build_markdown_report(results: Dict[str, Any]) -> str:
    lines: List[str] = []
    lines.append("# Pixel + Vector Hybrid Boundary Benchmark Results")
    lines.append("")
    env = results["environment"]
    lines.append(f"- Run timestamp (local): `{results['run_timestamp_local']}`")
    lines.append(f"- Total wall time: `{results['total_elapsed_s']:.2f} s`")
    lines.append(f"- Python: `{env['python']}`; NumPy `{env['numpy']}`, OpenCV `{env['opencv']}`, SciPy `{env['scipy']}`")
    lines.append(f"- Platform: `{env['platform']}`; CPU count: `{env['cpu_count']}`")
    lines.append(f"- `--include-research-backends`: `{results['include_research_backends']}`")
    lines.append(f"- Research backends availability: `{json.dumps(results['research_backends'], ensure_ascii=False)}`")
    lines.append(f"- Research modules loaded in `sys.modules` at end: `{results['research_modules_loaded_at_end']}`")
    lines.append(f"- Shared feather: `feather_px={FEATHER_PX}`, `simplify_epsilon={SIMPLIFY_EPS}`, `min_area_px={MIN_AREA_PX}`")
    lines.append("")

    for case_res in results["cases"]:
        lines.append(f"## Case `{case_res['name']}` ({case_res['kind']}, seed={case_res.get('seed')})")
        lines.append("")
        lines.append(case_res.get("description", ""))
        if case_res["kind"].startswith("synthetic"):
            lines.append("参考真值 = 未加噪干净几何 mask（多部件用例为无重叠可见归属划分）；Chamfer/Hausdorff 基于全部内外轮廓像素点（`cv2.RETR_LIST`, `CHAIN_APPROX_NONE`）双向 cKDTree 距离。")
        else:
            lines.append("真实角色图无人工干净真值：`IoU(GT)` / `Chamfer` / `Hausdorff` 记为 `—`（不伪造真值）；`IoU(in)` 为与输入分割 mask 的一致性，非真值精度。")
        lines.append("")
        lines.append("| Backend | Status | IoU(GT) | IoU(in) | Chamfer(GT) px | Hausdorff(GT) px | Area/Input | Perim/Input | Thin recall | AlphaMAE(clean) | AlphaMAE(src) | RGB MAE(in) | Keyform folds | Fold rate | n_tris | Boundary ms |")
        lines.append("|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
        by_b = {r["backend"]: r for r in case_res["results"]}
        for b in BACKEND_ORDER:
            r = by_b.get(b)
            if r is None:
                continue
            if r["status"] != "ok":
                lines.append(f"| `{b}` | {r['status']} | — | — | — | — | — | — | — | — | — | — | — | — | — | — |")
                continue
            m = r["metrics"]
            lines.append(
                f"| `{b}` | ok | {_fmt(m['iou_vs_clean_truth_macro'], 4)} | {_fmt(m['consistency_iou_vs_input_mean'], 4)} | "
                f"{_fmt(m['chamfer_vs_clean_truth_px_mean'], 3)} | {_fmt(m['hausdorff_vs_clean_truth_px_mean'], 3)} | "
                f"{_fmt(m['area_ratio_vs_input_mean'], 4)} | {_fmt(m['perimeter_ratio_vs_input_mean'], 4)} | "
                f"{_fmt(m['thin_truth_recall'], 4)} | {_fmt(m['alpha_mae_vs_clean_alpha'], 2)} | {_fmt(m['alpha_mae_vs_source_alpha'], 2)} | "
                f"{_fmt(m['rgb_mae_interior_solid'], 4)} | {m['keyform_fold_count']} | {_fmt(m['fold_rate'], 4)} | "
                f"{m['mesh_triangles_total']} | {_fmt(m['boundary_ms'], 1)} |"
            )
        lines.append("")
        skipped_or_err = [r for r in case_res["results"] if r["status"] != "ok"]
        for r in skipped_or_err:
            lines.append(f"- `{r['backend']}` **{r['status']}**: {r.get('reason', '')}")
        lines.append("")
        # Engine provenance for hybrid
        hyb = by_b.get("hybrid_clipper_cpp")
        if hyb and hyb.get("status") == "ok":
            lines.append(f"- `hybrid_clipper_cpp` 实际引擎：`{hyb['metrics']['mesh_engine']}` / 边界引擎 `{hyb['engines']}`；翻转审计引擎 `{hyb['metrics']['fold_engine']}`。")
        lines.append("")

    if results.get("real_segmentation_info"):
        lines.append("## Real image segmentation info")
        lines.append("")
        lines.append("```json")
        lines.append(json.dumps(results["real_segmentation_info"], ensure_ascii=False, indent=2))
        lines.append("```")
        lines.append("")
    return "\n".join(lines)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Pixel + vector hybrid boundary controlled benchmark")
    parser.add_argument("--output", required=True, type=Path, help="Directory for benchmark results (outside the repo)")
    parser.add_argument("--input", type=Path, default=REPO_ROOT / DEFAULT_INPUT_REL, help="Real character PNG input path")
    parser.add_argument("--include-research-backends", action="store_true", default=False,
                        help="Opt-in research-only Potrace/VTracer comparison (lazy import; never in production)")
    parser.add_argument("--max-real-parts", type=int, default=8, help="Max real parts (largest area) to benchmark")
    parser.add_argument("--skip-real", action="store_true", default=False, help="Run only synthetic cases (debug)")
    args = parser.parse_args(argv)

    t_start = time.perf_counter()
    out_dir: Path = args.output
    out_dir.mkdir(parents=True, exist_ok=True)
    previews_dir = out_dir / "previews"

    research_available = _probe_research_backends(bool(args.include_research_backends))
    research_info = {
        k: {"available": v[0], "reason": v[1]} for k, v in research_available.items()
    }

    import scipy

    cases: List[Tuple[Dict[str, Any], Dict[str, Any]]] = []
    real_info: Optional[Dict[str, Any]] = None
    if not args.skip_real and args.input.is_file():
        real_case, real_info = build_real_case(args.input, max_parts=args.max_real_parts)
        cases.append((real_case, {}))
    synth_cases = make_synthetic_cases()
    for c in synth_cases:
        cases.append((c, {}))

    case_results: List[Dict[str, Any]] = []
    # Order: real first (already built), then synthetic in fixed order.
    for case, _ in cases:
        c_res_list: List[Dict[str, Any]] = []
        for backend in BACKEND_ORDER:
            r = evaluate_case_backend(case, backend, research_available, preview_dir=previews_dir)
            c_res_list.append(r)
        case_results.append({
            "name": case["name"],
            "kind": case["kind"],
            "seed": case.get("seed"),
            "description": case.get("description", ""),
            "results": c_res_list,
        })

    research_loaded = sorted(m for m in ("potrace", "potracer", "vtracer") if m in sys.modules)
    total_s = time.perf_counter() - t_start
    results = {
        "run_timestamp_local": time.strftime("%Y-%m-%d %H:%M:%S %z", time.localtime()),
        "total_elapsed_s": round(total_s, 3),
        "include_research_backends": bool(args.include_research_backends),
        "research_backends": research_info,
        "research_modules_loaded_at_end": research_loaded,
        "environment": {
            "python": sys.version.split()[0],
            "platform": platform.platform(),
            "cpu_count": os.cpu_count(),
            "numpy": np.__version__,
            "opencv": cv2.__version__,
            "scipy": scipy.__version__,
            "cpp_core_available": bool(__import__("core.cpp_core", fromlist=["available"]).available()),
            "feather_px": FEATHER_PX,
            "simplify_epsilon": SIMPLIFY_EPS,
            "min_area_px": MIN_AREA_PX,
        },
        "real_segmentation_info": real_info,
        "cases": case_results,
    }

    (out_dir / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "summary_tables.md").write_text(build_markdown_report(results), encoding="utf-8")

    csv_fields = [
        "case", "backend", "status", "iou_vs_clean_truth_macro", "consistency_iou_vs_input_mean",
        "chamfer_vs_clean_truth_px_mean", "hausdorff_vs_clean_truth_px_mean", "area_ratio_vs_input_mean",
        "perimeter_ratio_vs_input_mean", "thin_truth_recall", "overlap_pixels_final",
        "silhouette_union_coverage_vs_input", "alpha_mae_vs_clean_alpha", "alpha_mae_vs_source_alpha",
        "rgb_mae_interior_solid", "keyform_fold_count", "fold_rate", "mesh_triangles_total",
        "boundary_ms", "arbitration_and_cutout_ms", "reason",
    ]
    with (out_dir / "metrics.csv").open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=csv_fields)
        writer.writeheader()
        for c in case_results:
            for r in c["results"]:
                m = r.get("metrics", {}) or {}
                row = {"case": c["name"], "backend": r["backend"], "status": r["status"], "reason": r.get("reason", "")}
                for k in csv_fields:
                    if k in m:
                        row[k] = m[k]
                writer.writerow(row)

    print(json.dumps({
        "output": str(out_dir.resolve()),
        "total_elapsed_s": round(total_s, 3),
        "include_research_backends": bool(args.include_research_backends),
        "research_modules_loaded_at_end": research_loaded,
        "counts": {
            "cases": len(case_results),
            "ok": sum(1 for c in case_results for r in c["results"] if r["status"] == "ok"),
            "skipped": sum(1 for c in case_results for r in c["results"] if r["status"] == "skipped"),
            "error": sum(1 for c in case_results for r in c["results"] if r["status"] == "error"),
        },
    }, ensure_ascii=False, indent=2))
    # Non-zero exit only if a requested backend errored unexpectedly (skipped is explicit/expected).
    errors = sum(1 for c in case_results for r in c["results"] if r["status"] == "error")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
