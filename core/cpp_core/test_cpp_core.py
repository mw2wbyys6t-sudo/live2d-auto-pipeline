"""Parity, fallback, and performance tests for Pygmalion C++17 Core Engine."""
from __future__ import annotations

import os
import time
import numpy as np
import pytest

from core import cpp_core
from live2d_builder.mesh import dynamic_quality
from live2d_builder.mesh.generator import MeshGenerator


def _make_grid_mesh(w: int = 20, h: int = 20, scale: float = 20.0):
    xs, ys = np.meshgrid(np.arange(w, dtype=np.float64) * scale, np.arange(h, dtype=np.float64) * scale)
    verts = np.stack([xs.ravel(), ys.ravel()], axis=1)
    rng = np.random.default_rng(7)
    # Perturb interior vertices while keeping border fixed
    for y in range(1, h - 1):
        for x in range(1, w - 1):
            verts[y * w + x] += rng.uniform(-0.22 * scale, 0.22 * scale, size=2)
    tris = []
    for y in range(h - 1):
        for x in range(w - 1):
            a = y * w + x
            tris.append([a, a + 1, a + w + 1])
            tris.append([a, a + w + 1, a + w])
    return verts, np.asarray(tris, dtype=np.int32)


def test_cpp_core_library_loaded():
    assert cpp_core.available(), "Expected compiled libpygmalion_core.so to load cleanly"
    assert cpp_core.library_path() is not None


def test_relax_interior_exact_parity_with_python_reference():
    verts, tris = _make_grid_mesh(16, 16, 16.0)
    mask = np.ones((300, 300), dtype=np.uint8)
    mesh = {"vertices": verts.copy(), "indices": tris.tolist(), "width": 300, "height": 300}

    old = os.environ.get("PYGMALION_CPP_CORE")
    try:
        os.environ["PYGMALION_CPP_CORE"] = "0"
        gen = MeshGenerator()
        py_res = gen._relax_interior(mesh, mask)

        os.environ["PYGMALION_CPP_CORE"] = "1"
        cpp_res = gen._relax_interior(mesh, mask)
    finally:
        if old is None:
            os.environ.pop("PYGMALION_CPP_CORE", None)
        else:
            os.environ["PYGMALION_CPP_CORE"] = old

    max_diff = float(np.max(np.abs(py_res["vertices"] - cpp_res["vertices"])))
    assert max_diff < 1e-10, f"C++ vs Python relax_interior diverged by {max_diff}"


def test_audit_mesh_batch_exact_parity_with_dynamic_quality():
    verts, tris = _make_grid_mesh(14, 14, 18.0)
    rng = np.random.default_rng(123)
    axes = [("ParamAngleX", [-30.0, 0.0, 30.0]), ("ParamAngleY", [-30.0, 0.0, 30.0])]
    shapes = [verts + rng.normal(0.0, 1.2, size=verts.shape) for _ in range(9)]
    # Deliberately invert 2 triangles in form 3 and create an edge inversion between form 0 and 1
    shapes[3][tris[10, 1]], shapes[3][tris[10, 2]] = shapes[3][tris[10, 2]].copy(), shapes[3][tris[10, 1]].copy()
    # Rotate triangle 20 by 180 degrees around its centroid in form 1 (positive at endpoints, collapses mid-edge!)
    tri_pts = verts[tris[20]]
    c = tri_pts.mean(axis=0)
    shapes[1][tris[20]] = 2.0 * c - tri_pts

    old = os.environ.get("PYGMALION_CPP_CORE")
    try:
        os.environ["PYGMALION_CPP_CORE"] = "0"
        py_bad = dynamic_quality._folds(verts, shapes, tris.astype(np.intp), axes)
        os.environ["PYGMALION_CPP_CORE"] = "1"
        cpp_bad = dynamic_quality._folds(verts, shapes, tris.astype(np.intp), axes)
    finally:
        if old is None:
            os.environ.pop("PYGMALION_CPP_CORE", None)
        else:
            os.environ["PYGMALION_CPP_CORE"] = old

    assert set(py_bad.keys()) == set(cpp_bad.keys())
    for k in py_bad:
        assert np.array_equal(np.sort(py_bad[k]), np.sort(cpp_bad[k]))


def test_motion_mesh_primitives_adaptive_poisson_delaunay():
    theta = np.linspace(0, 2 * np.pi, 32, endpoint=False)
    poly = np.stack([120 + 80 * np.cos(theta), 120 + 50 * np.sin(theta)], axis=1)
    resampled = cpp_core.resample_contour_adaptive(poly, min_step=5.0, max_step=18.0, curvature_gain=2.5)
    assert resampled is not None and len(resampled) >= 32

    mask = np.zeros((240, 240), dtype=np.uint8)
    mask[40:200, 40:200] = 1
    interior = cpp_core.poisson_disk_sample(mask, radius=20.0, seed=42)
    assert interior is not None and len(interior) >= 25

    all_pts = np.vstack([resampled, interior])
    tris = cpp_core.delaunay_triangulate(all_pts)
    assert tris is not None and len(tris) >= len(all_pts) - 2
    # Check strictly positive (CCW) signed area for every triangle
    a = all_pts[tris[:, 0]]
    b = all_pts[tris[:, 1]]
    c = all_pts[tris[:, 2]]
    areas = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])
    assert np.all(areas > 0.0)


def test_mls_rigid_ffd_and_param_fusion():
    # Rigid 45-degree rotation around origin + shift (5, -3)
    ang = np.deg2rad(45.0)
    R = np.array([[np.cos(ang), -np.sin(ang)], [np.sin(ang), np.cos(ang)]])
    shift = np.array([5.0, -3.0])
    p = np.array([[0.0, 0.0], [100.0, 0.0], [100.0, 100.0], [0.0, 100.0]])
    q = p @ R.T + shift
    v = np.array([[25.0, 40.0], [60.0, 15.0], [80.0, 75.0]])
    out = cpp_core.mls_rigid_deform(v, p, q, alpha=1.0)
    assert out is not None
    expected = v @ R.T + shift
    assert float(np.max(np.abs(out - expected))) < 1e-4

    # FFD 2x2 grid identity
    gx, gy = np.meshgrid(np.linspace(0, 200, 3), np.linspace(0, 300, 3))
    grid = np.stack([gx.ravel(), gy.ravel()], axis=1)
    uv = np.array([[0.0, 0.0], [0.5, 0.5], [0.25, 0.75], [1.0, 1.0]])
    ev = cpp_core.eval_ffd_grid(uv, grid, rows=2, cols=2)
    assert ev is not None
    assert np.allclose(ev, np.stack([uv[:, 0] * 200, uv[:, 1] * 300], axis=1))

    # Multi-channel fusion: speech owns mouth while face keeps head/eyes
    fused = cpp_core.fuse_params(
        min_vals=np.array([-30.0, 0.0, 0.0]),
        max_vals=np.array([30.0, 1.0, 1.0]),
        base_vals=np.array([0.0, 1.0, 0.0]),
        face_vals=np.array([22.0, 0.2, 0.9]),
        face_mask=np.array([1, 1, 1], dtype=np.uint8),
        speech_vals=np.array([0.0, 0.0, 0.45]),
        speech_mask=np.array([0, 0, 1], dtype=np.uint8),
        is_mouth_mask=np.array([0, 0, 1], dtype=np.uint8),
        speech_active=True,
        physics_vals=np.array([1.5, 0.0, 0.0]),
        physics_mask=np.array([1, 0, 0], dtype=np.uint8),
    )
    assert fused is not None
    assert np.allclose(fused, [23.5, 0.2, 0.45])


def test_cpp_core_disable_flag_falls_back_cleanly(monkeypatch):
    monkeypatch.setenv("PYGMALION_CPP_CORE", "0")
    assert cpp_core.available() is False
    assert cpp_core.delaunay_triangulate(np.array([[0.0, 0.0], [1.0, 0.0], [0.0, 1.0]])) is None


def _signed_area_sum(rings) -> float:
    total = 0.0
    for r in rings:
        x, y = r[:, 0], r[:, 1]
        total += 0.5 * float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))
    return abs(total)


def test_abi_v2_polygon_boolean_offset_simplify_and_invalid():
    from core.cpp_core import bridge

    assert bridge._ABI_VERSION == 2
    assert cpp_core.available() is True

    a = np.array([[0.0, 0.0], [40.0, 0.0], [40.0, 40.0], [0.0, 40.0]])
    b = np.array([[20.0, 20.0], [60.0, 20.0], [60.0, 60.0], [20.0, 60.0]])
    for op, expected in (("union", 2800.0), ("intersect", 400.0), ("difference", 1200.0), ("xor", 2400.0)):
        res = cpp_core.polygons_boolean([a], [b], op=op)
        assert res is not None and len(res) >= 1
        assert abs(_signed_area_sum(res) - expected) < 1e-3

    # Self-intersecting / self-union with EvenOdd hole
    outer = np.array([[0.0, 0.0], [100.0, 0.0], [100.0, 100.0], [0.0, 100.0]])
    hole = np.array([[30.0, 30.0], [70.0, 30.0], [70.0, 70.0], [30.0, 70.0]])
    unioned = cpp_core.polygons_union([outer, hole], fill_rule="evenodd")
    assert unioned is not None and abs(_signed_area_sum(unioned) - 8400.0) < 1e-3

    expanded = cpp_core.polygons_offset([a], 5.0, join_type="round")
    assert expanded is not None and _signed_area_sum(expanded) > _signed_area_sum([a])
    shrunk = cpp_core.polygons_offset([a], -5.0, join_type="miter")
    assert shrunk is not None and abs(_signed_area_sum(shrunk) - 900.0) < 10.0
    gone = cpp_core.polygons_offset([a], -100.0)
    assert gone == []

    # Simplify noisy square -> few vertices, corners preserved
    rng = np.random.default_rng(11)
    pts = []
    for p0, p1 in [((0, 0), (100, 0)), ((100, 0), (100, 100)), ((100, 100), (0, 100)), ((0, 100), (0, 0))]:
        for t in np.linspace(0, 1, 25, endpoint=False):
            x = p0[0] + (p1[0] - p0[0]) * t + rng.uniform(-0.4, 0.4)
            y = p0[1] + (p1[1] - p0[1]) * t + rng.uniform(-0.4, 0.4)
            pts.append((x, y))
    noisy = np.array(pts, dtype=np.float64)
    simp = cpp_core.polygon_simplify(noisy, epsilon=1.5)
    assert simp is not None and 4 <= len(simp) < 20
    for c in ([0, 0], [100, 0], [100, 100], [0, 100]):
        assert np.min(np.linalg.norm(simp - np.asarray(c), axis=1)) < 2.0

    # Invalid inputs return None (never crash / never raise across ABI)
    assert cpp_core.polygons_boolean([np.zeros((2, 2))], [], op="union") is None
    assert cpp_core.polygons_boolean([a], [], op="bad_op") is None
    assert cpp_core.polygons_boolean([a], [], fill_rule="bad_rule") is None
    assert cpp_core.polygons_boolean([np.array([[0.0, np.nan], [1, 0], [0, 1]])], []) is None
    assert cpp_core.polygon_simplify(a, epsilon=-1.0) is None
    assert cpp_core.polygons_offset([a], float("inf")) is None


def test_abi_v2_topology_bezier_points_and_mesh_filter():
    a = np.array([[0.0, 0.0], [100.0, 0.0], [100.0, 100.0], [0.0, 100.0]])
    b = np.array([[20.0, 20.0], [50.0, 20.0], [50.0, 50.0], [20.0, 50.0]])
    c = np.array([[80.0, 80.0], [130.0, 80.0], [130.0, 130.0], [80.0, 130.0]])
    top = cpp_core.polygon_topology([a, b, c], area_eps=1.0, contact_tol=1.0)
    assert top is not None
    assert top["relation"][0, 1] == 1 and top["relation"][1, 0] == 2
    assert top["relation"][0, 2] == 3
    assert abs(top["inter_area"][0, 2] - 400.0) < 1e-3
    assert abs(top["overlap_ratio"][1, 0] - 1.0) < 1e-6

    # Schneider Bezier closed loop: exact seam, bounded geometric error
    th = np.linspace(0, 2 * np.pi, 90, endpoint=False)
    poly = np.stack([100.0 + 60.0 * np.cos(th), 100.0 + 40.0 * np.sin(th)], axis=1)
    segs = cpp_core.fit_bezier(poly, max_error=0.5, is_closed=True)
    assert segs is not None and segs.shape[1:] == (4, 2) and segs.shape[0] >= 4
    assert np.allclose(segs[0, 0], poly[0], atol=1e-9)
    assert np.allclose(segs[-1, 3], poly[0], atol=1e-9)
    for k in range(len(segs) - 1):
        assert np.array_equal(segs[k, 3], segs[k + 1, 0])
    # Dense curve samples stay near original ellipse (within ~1px)
    ts = np.linspace(0, 1, 40, endpoint=False)[:, None, None]
    sample = ((1 - ts) ** 3 * segs[None, :, 0] + 3 * (1 - ts) ** 2 * ts * segs[None, :, 1]
              + 3 * (1 - ts) * ts ** 2 * segs[None, :, 2] + ts ** 3 * segs[None, :, 3]).reshape(-1, 2)
    # Minimum distance from each original point to dense samples
    dists = np.sqrt(((poly[:, None, :] - sample[None, :, :]) ** 2).sum(-1)).min(axis=1)
    assert float(dists.max()) < 1.5
    assert cpp_core.fit_bezier(poly, max_error=0.0) is None

    # Points in rings with hole
    rings = [a, b]  # EvenOdd excludes inner square
    q = np.array([[10.0, 10.0], [30.0, 30.0], [200.0, 200.0]])
    inside = cpp_core.points_in_rings(q, rings, fill_rule="evenodd")
    assert inside is not None and inside.tolist() == [True, False, False]

    # Mesh triangle filtering
    verts = np.array([[25.0, 25.0], [45.0, 25.0], [35.0, 40.0],   # all inside hole b (centroid (35,30))
                      [5.0, 5.0], [15.0, 5.0], [5.0, 15.0],       # fully outside hole
                      [10.0, 10.0], [30.0, 30.0], [10.0, 40.0]])  # centroid outside, vertex (30,30) inside hole
    tris = np.array([[0, 1, 2], [3, 4, 5], [6, 7, 8]], dtype=np.int32)
    keep0 = cpp_core.filter_mesh_triangles(verts, tris, rings, mode=0)
    assert keep0 is not None and keep0.tolist() == [[3, 4, 5], [6, 7, 8]]
    keep1 = cpp_core.filter_mesh_triangles(verts, tris, rings, mode=1)
    assert keep1 is not None and keep1.tolist() == [[3, 4, 5]]
    assert cpp_core.filter_mesh_triangles(verts, np.array([[0, 1, 99]]), rings) is None


def test_abi_v2_fallback_returns_none_when_disabled_or_lib_missing(monkeypatch):
    from core.cpp_core import bridge

    poly = np.array([[0.0, 0.0], [10.0, 0.0], [10.0, 10.0], [0.0, 10.0]])
    tris = np.array([[0, 1, 2]], dtype=np.int32)

    def call_all():
        return [
            cpp_core.polygon_simplify(poly, 1.0),
            cpp_core.polygons_boolean([poly], [poly], "union"),
            cpp_core.polygons_offset([poly], 1.0),
            cpp_core.polygon_topology([poly]),
            cpp_core.fit_bezier(poly, 1.0),
            cpp_core.points_in_rings(np.array([[1.0, 1.0]]), [poly]),
            cpp_core.filter_mesh_triangles(poly, tris, [poly]),
        ]

    monkeypatch.setenv("PYGMALION_CPP_CORE", "0")
    assert all(v is None for v in call_all())

    monkeypatch.delenv("PYGMALION_CPP_CORE", raising=False)
    monkeypatch.setattr(bridge, "_lib", None)
    monkeypatch.setattr(bridge, "_load_attempted", True)
    assert all(v is None for v in call_all())
