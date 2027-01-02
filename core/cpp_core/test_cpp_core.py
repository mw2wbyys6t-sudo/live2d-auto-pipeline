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
