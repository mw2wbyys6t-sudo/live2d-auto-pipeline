"""Zero-dependency ctypes C-ABI bridge for Pygmalion Studio C++17 Core Engine.

Follows the same safety contract as ``core/native_kernel.py``:
- Optional accelerator: if the shared library is missing, ABI mismatches, or
  ``PYGMALION_CPP_CORE=0`` is set, every wrapper returns ``None`` so callers
  fall back seamlessly to the Python/NumPy implementation.
- Strict contiguous dtype marshaling with zero unsafe memory assumptions.
"""
from __future__ import annotations

import ctypes
import os
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple, Union

import numpy as np

from core.logger import get_logger

log = get_logger("cpp_core")

_ABI_VERSION = 2
_lib: Optional[ctypes.CDLL] = None
_lib_path: Optional[Path] = None
_load_attempted = False


class _PgFoldFailure(ctypes.Structure):
    _fields_ = [
        ("form_a", ctypes.c_int32),
        ("form_b", ctypes.c_int32),
        ("tri_index", ctypes.c_int32),
    ]


class _PgAuditSummary(ctypes.Structure):
    _fields_ = [
        ("degenerate_rest_count", ctypes.c_int32),
        ("keyform_fold_count", ctypes.c_int32),
        ("edge_fold_count", ctypes.c_int32),
        ("max_stretch_ratio", ctypes.c_double),
        ("min_angle_deg", ctypes.c_double),
        ("recorded_failures", ctypes.c_int32),
    ]


def _candidate_paths() -> List[Path]:
    env = os.environ.get("PYGMALION_CPP_CORE_LIB")
    if env:
        return [Path(env)]
    base = Path(__file__).resolve().parent
    root = base.parent.parent
    return [
        base / "build" / "libpygmalion_core.so",
        base / "build" / "libpygmalion_core.dylib",
        base / "build" / "Release" / "pygmalion_core.dll",
        base / "build" / "pygmalion_core.dll",
        root / "bin" / "libpygmalion_core.so",
        root / "bin" / "pygmalion_core.dll",
        # 安装包布局：<install>/app/core/cpp_core/bridge.py，DLL 放在安装根目录
        # （与 pygmalion-studio.exe / onnxruntime.dll 同目录，便于代码签名与随包查找）。
        base.parents[2] / "pygmalion_core.dll",
    ]


def _configure_signatures(lib: ctypes.CDLL) -> None:
    d_ptr = ctypes.POINTER(ctypes.c_double)
    i32_ptr = ctypes.POINTER(ctypes.c_int32)
    u8_ptr = ctypes.POINTER(ctypes.c_uint8)
    f32_ptr = ctypes.POINTER(ctypes.c_float)

    lib.pg_abi_version.restype = ctypes.c_uint32

    lib.pg_relax_interior.argtypes = [
        d_ptr, ctypes.c_int32,
        i32_ptr, ctypes.c_int32,
        u8_ptr, u8_ptr, ctypes.c_int32, ctypes.c_int32,
        ctypes.c_int32, ctypes.c_double, ctypes.c_double,
    ]
    lib.pg_relax_interior.restype = ctypes.c_int32

    lib.pg_audit_mesh_batch.argtypes = [
        d_ptr, ctypes.c_int32,
        d_ptr, ctypes.c_int32,
        i32_ptr, ctypes.c_int32,
        i32_ptr, ctypes.c_int32,
        ctypes.c_double,
        ctypes.POINTER(_PgFoldFailure), ctypes.c_int32,
        ctypes.POINTER(_PgAuditSummary),
    ]
    lib.pg_audit_mesh_batch.restype = ctypes.c_int32

    lib.pg_resample_contour_adaptive.argtypes = [
        d_ptr, ctypes.c_int32,
        ctypes.c_double, ctypes.c_double, ctypes.c_double,
        d_ptr, ctypes.c_int32,
    ]
    lib.pg_resample_contour_adaptive.restype = ctypes.c_int32

    lib.pg_poisson_disk_sample.argtypes = [
        u8_ptr, f32_ptr, ctypes.c_int32, ctypes.c_int32,
        ctypes.c_double, ctypes.c_double, ctypes.c_uint32,
        d_ptr, ctypes.c_int32,
    ]
    lib.pg_poisson_disk_sample.restype = ctypes.c_int32

    lib.pg_delaunay_triangulate.argtypes = [
        d_ptr, ctypes.c_int32, i32_ptr, ctypes.c_int32,
    ]
    lib.pg_delaunay_triangulate.restype = ctypes.c_int32

    lib.pg_mls_rigid_deform.argtypes = [
        d_ptr, ctypes.c_int32,
        d_ptr, d_ptr, ctypes.c_int32,
        ctypes.c_double, d_ptr,
    ]
    lib.pg_mls_rigid_deform.restype = ctypes.c_int32

    lib.pg_eval_ffd_grid.argtypes = [
        d_ptr, ctypes.c_int32,
        d_ptr, ctypes.c_int32, ctypes.c_int32,
        d_ptr,
    ]
    lib.pg_eval_ffd_grid.restype = ctypes.c_int32

    lib.pg_fuse_params.argtypes = [
        ctypes.c_int32,
        d_ptr, d_ptr, d_ptr,
        d_ptr, u8_ptr, ctypes.c_double,
        d_ptr, u8_ptr, ctypes.c_double,
        d_ptr, u8_ptr, u8_ptr, ctypes.c_int32,
        d_ptr, u8_ptr,
        d_ptr,
    ]
    lib.pg_fuse_params.restype = ctypes.c_int32

    lib.pg_polygon_simplify.argtypes = [
        d_ptr, ctypes.c_int32, ctypes.c_double, d_ptr, ctypes.c_int32,
    ]
    lib.pg_polygon_simplify.restype = ctypes.c_int32

    lib.pg_polygons_boolean.argtypes = [
        d_ptr, i32_ptr, ctypes.c_int32,
        d_ptr, i32_ptr, ctypes.c_int32,
        ctypes.c_int32, ctypes.c_int32, ctypes.c_int32,
        d_ptr, ctypes.c_int32, i32_ptr, ctypes.c_int32,
        i32_ptr,
    ]
    lib.pg_polygons_boolean.restype = ctypes.c_int32

    lib.pg_polygons_offset.argtypes = [
        d_ptr, i32_ptr, ctypes.c_int32,
        ctypes.c_double, ctypes.c_int32, ctypes.c_double, ctypes.c_int32,
        d_ptr, ctypes.c_int32, i32_ptr, ctypes.c_int32, i32_ptr,
    ]
    lib.pg_polygons_offset.restype = ctypes.c_int32

    lib.pg_polygon_topology.argtypes = [
        d_ptr, i32_ptr, ctypes.c_int32,
        i32_ptr, ctypes.c_int32,
        ctypes.c_double, ctypes.c_double,
        d_ptr, d_ptr, d_ptr, i32_ptr,
    ]
    lib.pg_polygon_topology.restype = ctypes.c_int32

    lib.pg_fit_bezier.argtypes = [
        d_ptr, ctypes.c_int32, ctypes.c_int32, ctypes.c_double,
        ctypes.c_int32, d_ptr, ctypes.c_int32,
    ]
    lib.pg_fit_bezier.restype = ctypes.c_int32

    lib.pg_points_in_rings.argtypes = [
        d_ptr, ctypes.c_int32, d_ptr, i32_ptr, ctypes.c_int32,
        ctypes.c_int32, u8_ptr,
    ]
    lib.pg_points_in_rings.restype = ctypes.c_int32

    lib.pg_filter_mesh_triangles.argtypes = [
        d_ptr, ctypes.c_int32, i32_ptr, ctypes.c_int32,
        d_ptr, i32_ptr, ctypes.c_int32, ctypes.c_int32, u8_ptr,
    ]
    lib.pg_filter_mesh_triangles.restype = ctypes.c_int32


def _load() -> Optional[ctypes.CDLL]:
    global _lib, _lib_path, _load_attempted
    if os.environ.get("PYGMALION_CPP_CORE", "1") == "0":
        return None
    if _load_attempted:
        return _lib
    _load_attempted = True
    for path in _candidate_paths():
        if not path.is_file():
            continue
        try:
            lib = ctypes.CDLL(str(path))
            _configure_signatures(lib)
            if lib.pg_abi_version() != _ABI_VERSION:
                log.warning(f"C++17 核心 ABI 不匹配 ({path})，回退 Python")
                continue
            _lib = lib
            _lib_path = path
            log.info(f"C++17 核心加速库已加载: {path}")
            return _lib
        except (OSError, AttributeError) as exc:
            log.warning(f"C++17 核心加载失败或缺少导出符号 ({path}): {exc}")
    return None


def available() -> bool:
    return _load() is not None


def library_path() -> Optional[Path]:
    _load()
    return _lib_path


def relax_interior(
    verts: np.ndarray,
    tris: np.ndarray,
    inside_mask: np.ndarray,
    fixed_mask: Optional[np.ndarray] = None,
    max_iters: int = 100,
    weight: float = 0.5,
    area_eps: float = 1e-8,
) -> Optional[Tuple[np.ndarray, int]]:
    lib = _load()
    if lib is None:
        return None
    v = np.ascontiguousarray(verts, dtype=np.float64).copy()
    t = np.ascontiguousarray(tris, dtype=np.int32)
    m = np.ascontiguousarray(inside_mask, dtype=np.uint8)
    if v.ndim != 2 or v.shape[1] != 2 or t.ndim != 2 or t.shape[1] != 3 or m.ndim != 2:
        return None
    f_ptr = ctypes.POINTER(ctypes.c_uint8)()
    if fixed_mask is not None:
        fm = np.ascontiguousarray(fixed_mask, dtype=np.uint8)
        if fm.shape != (v.shape[0],):
            return None
        f_ptr = fm.ctypes.data_as(ctypes.POINTER(ctypes.c_uint8))
    iters = lib.pg_relax_interior(
        v.ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
        int(v.shape[0]),
        t.ctypes.data_as(ctypes.POINTER(ctypes.c_int32)),
        int(t.shape[0]),
        f_ptr,
        m.ctypes.data_as(ctypes.POINTER(ctypes.c_uint8)),
        int(m.shape[1]),
        int(m.shape[0]),
        int(max_iters),
        float(weight),
        float(area_eps),
    )
    if iters < 0:
        return None
    return v, int(iters)


def audit_mesh_batch(
    base_verts: np.ndarray,
    forms: List[np.ndarray],
    tris: np.ndarray,
    edges: List[Tuple[int, int]],
    area_floor_ratio: float = 1e-5,
    max_failures: int = 65536,
) -> Optional[Tuple[Dict[str, float | int], List[Tuple[int, int, int]]]]:
    lib = _load()
    if lib is None:
        return None
    b = np.ascontiguousarray(base_verts, dtype=np.float64)
    t = np.ascontiguousarray(tris, dtype=np.int32)
    if b.ndim != 2 or b.shape[1] != 2 or t.ndim != 2 or t.shape[1] != 3:
        return None
    if forms:
        f_arr = np.ascontiguousarray(np.stack(forms, axis=0), dtype=np.float64)
        f_ptr = f_arr.ctypes.data_as(ctypes.POINTER(ctypes.c_double))
        n_forms = int(f_arr.shape[0])
    else:
        f_arr = None
        f_ptr = ctypes.POINTER(ctypes.c_double)()
        n_forms = 0
    if edges:
        e_arr = np.ascontiguousarray(np.asarray(edges, dtype=np.int32).reshape(-1, 2))
        e_ptr = e_arr.ctypes.data_as(ctypes.POINTER(ctypes.c_int32))
        n_edges = int(e_arr.shape[0])
    else:
        e_arr = None
        e_ptr = ctypes.POINTER(ctypes.c_int32)()
        n_edges = 0

    cap = max(1, int(max_failures))
    fail_buf = (_PgFoldFailure * cap)()
    summary = _PgAuditSummary()
    rc = lib.pg_audit_mesh_batch(
        b.ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
        int(b.shape[0]),
        f_ptr, n_forms,
        t.ctypes.data_as(ctypes.POINTER(ctypes.c_int32)),
        int(t.shape[0]),
        e_ptr, n_edges,
        float(area_floor_ratio),
        fail_buf, cap,
        ctypes.byref(summary),
    )
    if rc != 0:
        return None
    failures = [
        (int(fail_buf[i].form_a), int(fail_buf[i].form_b), int(fail_buf[i].tri_index))
        for i in range(int(summary.recorded_failures))
    ]
    info: Dict[str, float | int] = {
        "degenerate_rest_count": int(summary.degenerate_rest_count),
        "keyform_fold_count": int(summary.keyform_fold_count),
        "edge_fold_count": int(summary.edge_fold_count),
        "max_stretch_ratio": float(summary.max_stretch_ratio),
        "min_angle_deg": float(summary.min_angle_deg),
        "recorded_failures": int(summary.recorded_failures),
    }
    return info, failures


def resample_contour_adaptive(
    poly: np.ndarray,
    min_step: float = 4.0,
    max_step: float = 16.0,
    curvature_gain: float = 2.0,
    max_out: int = 8192,
) -> Optional[np.ndarray]:
    lib = _load()
    if lib is None:
        return None
    p = np.ascontiguousarray(poly, dtype=np.float64)
    if p.ndim != 2 or p.shape[1] != 2 or p.shape[0] < 3:
        return None
    out = np.empty((max_out, 2), dtype=np.float64)
    n = lib.pg_resample_contour_adaptive(
        p.ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
        int(p.shape[0]),
        float(min_step), float(max_step), float(curvature_gain),
        out.ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
        int(max_out),
    )
    if n < 0:
        return None
    return out[:n].copy()


def poisson_disk_sample(
    mask: np.ndarray,
    radius: float = 18.0,
    dist_field: Optional[np.ndarray] = None,
    min_edge_margin: float = 0.0,
    seed: int = 2027,
    max_out: int = 16384,
) -> Optional[np.ndarray]:
    lib = _load()
    if lib is None:
        return None
    m = np.ascontiguousarray(mask, dtype=np.uint8)
    if m.ndim != 2:
        return None
    d_ptr = ctypes.POINTER(ctypes.c_float)()
    if dist_field is not None:
        df = np.ascontiguousarray(dist_field, dtype=np.float32)
        if df.shape != m.shape:
            return None
        d_ptr = df.ctypes.data_as(ctypes.POINTER(ctypes.c_float))
    out = np.empty((max_out, 2), dtype=np.float64)
    n = lib.pg_poisson_disk_sample(
        m.ctypes.data_as(ctypes.POINTER(ctypes.c_uint8)),
        d_ptr, int(m.shape[1]), int(m.shape[0]),
        float(radius), float(min_edge_margin), int(seed),
        out.ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
        int(max_out),
    )
    if n < 0:
        return None
    return out[:n].copy()


def delaunay_triangulate(pts: np.ndarray) -> Optional[np.ndarray]:
    lib = _load()
    if lib is None:
        return None
    p = np.ascontiguousarray(pts, dtype=np.float64)
    if p.ndim != 2 or p.shape[1] != 2 or p.shape[0] < 3:
        return None
    max_tris = max(8, 3 * int(p.shape[0]) + 16)
    out = np.empty((max_tris, 3), dtype=np.int32)
    n = lib.pg_delaunay_triangulate(
        p.ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
        int(p.shape[0]),
        out.ctypes.data_as(ctypes.POINTER(ctypes.c_int32)),
        int(max_tris),
    )
    if n < 0:
        return None
    return out[:n].copy()


def mls_rigid_deform(
    verts: np.ndarray,
    handles_p: np.ndarray,
    handles_q: np.ndarray,
    alpha: float = 1.0,
) -> Optional[np.ndarray]:
    lib = _load()
    if lib is None:
        return None
    v = np.ascontiguousarray(verts, dtype=np.float64)
    hp = np.ascontiguousarray(handles_p, dtype=np.float64)
    hq = np.ascontiguousarray(handles_q, dtype=np.float64)
    if v.ndim != 2 or hp.shape != hq.shape or hp.ndim != 2 or hp.shape[1] != 2:
        return None
    out = np.empty_like(v)
    rc = lib.pg_mls_rigid_deform(
        v.ctypes.data_as(ctypes.POINTER(ctypes.c_double)), int(v.shape[0]),
        hp.ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
        hq.ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
        int(hp.shape[0]), float(alpha),
        out.ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
    )
    return out if rc == 0 else None


def eval_ffd_grid(
    uv: np.ndarray,
    grid_pts: np.ndarray,
    rows: int,
    cols: int,
) -> Optional[np.ndarray]:
    lib = _load()
    if lib is None:
        return None
    u = np.ascontiguousarray(uv, dtype=np.float64)
    g = np.ascontiguousarray(grid_pts, dtype=np.float64).reshape(-1, 2)
    if u.ndim != 2 or u.shape[1] != 2 or g.shape[0] != (rows + 1) * (cols + 1):
        return None
    out = np.empty_like(u)
    rc = lib.pg_eval_ffd_grid(
        u.ctypes.data_as(ctypes.POINTER(ctypes.c_double)), int(u.shape[0]),
        g.ctypes.data_as(ctypes.POINTER(ctypes.c_double)), int(rows), int(cols),
        out.ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
    )
    return out if rc == 0 else None


def fuse_params(
    min_vals: np.ndarray,
    max_vals: np.ndarray,
    base_vals: np.ndarray,
    *,
    timeline_vals: Optional[np.ndarray] = None,
    timeline_mask: Optional[np.ndarray] = None,
    timeline_weight: float = 1.0,
    face_vals: Optional[np.ndarray] = None,
    face_mask: Optional[np.ndarray] = None,
    face_weight: float = 1.0,
    speech_vals: Optional[np.ndarray] = None,
    speech_mask: Optional[np.ndarray] = None,
    is_mouth_mask: Optional[np.ndarray] = None,
    speech_active: bool = False,
    physics_vals: Optional[np.ndarray] = None,
    physics_mask: Optional[np.ndarray] = None,
) -> Optional[np.ndarray]:
    lib = _load()
    if lib is None:
        return None
    mn = np.ascontiguousarray(min_vals, dtype=np.float64)
    mx = np.ascontiguousarray(max_vals, dtype=np.float64)
    bs = np.ascontiguousarray(base_vals, dtype=np.float64)
    n = int(bs.shape[0])
    if mn.shape != (n,) or mx.shape != (n,):
        return None
    out = np.empty(n, dtype=np.float64)
    keep = []

    def dptr(arr):
        if arr is None:
            return ctypes.POINTER(ctypes.c_double)()
        a = np.ascontiguousarray(arr, dtype=np.float64)
        keep.append(a)
        return a.ctypes.data_as(ctypes.POINTER(ctypes.c_double))

    def uptr(arr):
        if arr is None:
            return ctypes.POINTER(ctypes.c_uint8)()
        a = np.ascontiguousarray(arr, dtype=np.uint8)
        keep.append(a)
        return a.ctypes.data_as(ctypes.POINTER(ctypes.c_uint8))

    rc = lib.pg_fuse_params(
        n,
        mn.ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
        mx.ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
        bs.ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
        dptr(timeline_vals), uptr(timeline_mask), float(timeline_weight),
        dptr(face_vals), uptr(face_mask), float(face_weight),
        dptr(speech_vals), uptr(speech_mask), uptr(is_mouth_mask), int(bool(speech_active)),
        dptr(physics_vals), uptr(physics_mask),
        out.ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
    )
    return out if rc == 0 else None


_BOOL_OP_CODES = {"union": 0, "intersect": 1, "intersection": 1, "difference": 2, "subtract": 2, "xor": 3}
_FILL_RULE_CODES = {"nonzero": 0, "evenodd": 1, "positive": 2, "negative": 3}
_JOIN_TYPE_CODES = {"round": 0, "miter": 1, "square": 2, "bevel": 3}


def _enum_code(value: Union[str, int], table: Dict[str, int], lo: int, hi: int) -> Optional[int]:
    if isinstance(value, str):
        code = table.get(value.strip().lower())
        return code if code is not None else None
    if isinstance(value, (int, np.integer)) and not isinstance(value, bool):
        iv = int(value)
        return iv if lo <= iv <= hi else None
    return None


def _pack_rings(rings: Sequence[np.ndarray]) -> Optional[Tuple[np.ndarray, np.ndarray]]:
    arrays: List[np.ndarray] = []
    lengths: List[int] = []
    for r in rings:
        a = np.ascontiguousarray(r, dtype=np.float64)
        if a.ndim != 2 or a.shape[1] != 2 or a.shape[0] < 3:
            return None
        if not np.all(np.isfinite(a)):
            return None
        arrays.append(a.reshape(-1, 2))
        lengths.append(int(a.shape[0]))
    if arrays:
        xy = np.ascontiguousarray(np.vstack(arrays), dtype=np.float64)
    else:
        xy = np.empty((0, 2), dtype=np.float64)
    return xy, np.asarray(lengths, dtype=np.int32)


def _unpack_rings(xy: np.ndarray, lengths: np.ndarray) -> List[np.ndarray]:
    out: List[np.ndarray] = []
    off = 0
    for n in lengths:
        n_i = int(n)
        out.append(xy[off:off + n_i].copy())
        off += n_i
    return out


def polygon_simplify(poly: np.ndarray, epsilon: float = 1.0) -> Optional[np.ndarray]:
    """Simplify a closed 2D ring via Clipper2 TrimCollinear + closed RDP. Returns (M, 2) or None."""
    lib = _load()
    if lib is None:
        return None
    if epsilon < 0.0 or not np.isfinite(epsilon):
        return None
    p = np.ascontiguousarray(poly, dtype=np.float64)
    if p.ndim != 2 or p.shape[1] != 2 or p.shape[0] < 3:
        return None
    max_out = int(p.shape[0])
    out = np.empty((max_out, 2), dtype=np.float64)
    n = lib.pg_polygon_simplify(
        p.ctypes.data_as(ctypes.POINTER(ctypes.c_double)), int(p.shape[0]), float(epsilon),
        out.ctypes.data_as(ctypes.POINTER(ctypes.c_double)), max_out,
    )
    if n < 0:
        return None
    return out[:n].copy()


def polygons_boolean(
    paths_a: Sequence[np.ndarray],
    paths_b: Sequence[np.ndarray] = (),
    op: Union[str, int] = "union",
    fill_rule: Union[str, int] = "nonzero",
    precision: int = 3,
) -> Optional[List[np.ndarray]]:
    """Clipper2 boolean on ring sets. Returns list of (Mi, 2) rings ([] for empty result) or None on failure."""
    lib = _load()
    if lib is None:
        return None
    op_code = _enum_code(op, _BOOL_OP_CODES, 0, 3)
    fr_code = _enum_code(fill_rule, _FILL_RULE_CODES, 0, 3)
    if op_code is None or fr_code is None or not (0 <= int(precision) <= 8):
        return None
    pa = _pack_rings(paths_a)
    pb = _pack_rings(paths_b)
    if pa is None or pb is None:
        return None
    xy_a, len_a = pa
    xy_b, len_b = pb
    total_verts = ctypes.c_int32(0)
    d_ptr_t = ctypes.POINTER(ctypes.c_double)
    i32_ptr_t = ctypes.POINTER(ctypes.c_int32)

    def _run(out_xy, max_v, out_len, max_r) -> int:
        return lib.pg_polygons_boolean(
            xy_a.ctypes.data_as(d_ptr_t), len_a.ctypes.data_as(i32_ptr_t), int(len_a.shape[0]),
            xy_b.ctypes.data_as(d_ptr_t), len_b.ctypes.data_as(i32_ptr_t), int(len_b.shape[0]),
            op_code, fr_code, int(precision),
            out_xy, max_v, out_len, max_r, ctypes.byref(total_verts),
        )

    n_rings = _run(d_ptr_t(), 0, i32_ptr_t(), 0)
    if n_rings < 0:
        return None
    if n_rings == 0:
        return []
    need_v = max(1, int(total_verts.value))
    buf_xy = np.empty((need_v, 2), dtype=np.float64)
    buf_len = np.empty(n_rings, dtype=np.int32)
    got = _run(buf_xy.ctypes.data_as(d_ptr_t), need_v, buf_len.ctypes.data_as(i32_ptr_t), n_rings)
    if got < 0:
        return None
    return _unpack_rings(buf_xy, buf_len[:got])


def polygons_union(
    paths: Sequence[np.ndarray],
    fill_rule: Union[str, int] = "nonzero",
    precision: int = 3,
) -> Optional[List[np.ndarray]]:
    """Self-union cleanup of overlapping/self-intersecting rings (Clipper2 Union)."""
    return polygons_boolean(paths, (), "union", fill_rule, precision)


def polygons_offset(
    paths: Sequence[np.ndarray],
    delta: float,
    join_type: Union[str, int] = "round",
    miter_limit: float = 2.0,
    fill_rule: Union[str, int] = "nonzero",
) -> Optional[List[np.ndarray]]:
    """Offset (positive = expand, negative = shrink) closed rings via Clipper2 InflatePaths."""
    lib = _load()
    if lib is None:
        return None
    jt_code = _enum_code(join_type, _JOIN_TYPE_CODES, 0, 3)
    fr_code = _enum_code(fill_rule, _FILL_RULE_CODES, 0, 3)
    if jt_code is None or fr_code is None:
        return None
    if not np.isfinite(delta) or not np.isfinite(miter_limit) or miter_limit <= 0.0:
        return None
    packed = _pack_rings(paths)
    if packed is None:
        return None
    xy, lengths = packed
    d_ptr_t = ctypes.POINTER(ctypes.c_double)
    i32_ptr_t = ctypes.POINTER(ctypes.c_int32)
    total_verts = ctypes.c_int32(0)

    def _run(out_xy, max_v, out_len, max_r) -> int:
        return lib.pg_polygons_offset(
            xy.ctypes.data_as(d_ptr_t), lengths.ctypes.data_as(i32_ptr_t), int(lengths.shape[0]),
            float(delta), jt_code, float(miter_limit), fr_code,
            out_xy, max_v, out_len, max_r, ctypes.byref(total_verts),
        )

    n_rings = _run(d_ptr_t(), 0, i32_ptr_t(), 0)
    if n_rings <= 0:
        return [] if n_rings == 0 else None
    need_v = max(1, int(total_verts.value))
    buf_xy = np.empty((need_v, 2), dtype=np.float64)
    buf_len = np.empty(n_rings, dtype=np.int32)
    got = _run(buf_xy.ctypes.data_as(d_ptr_t), need_v, buf_len.ctypes.data_as(i32_ptr_t), n_rings)
    if got < 0:
        return None
    return _unpack_rings(buf_xy, buf_len[:got])


def polygon_topology(
    parts_rings: Sequence[Union[np.ndarray, Sequence[np.ndarray]]],
    area_eps: float = 1.0,
    contact_tol: float = 1.5,
) -> Optional[Dict[str, np.ndarray]]:
    """Containment/overlap/adjacency topology for N multi-ring parts."""
    lib = _load()
    if lib is None:
        return None
    n_parts = len(parts_rings)
    if n_parts <= 0 or area_eps < 0 or contact_tol < 0:
        return None
    all_rings: List[np.ndarray] = []
    offsets = [0]
    for item in parts_rings:
        if isinstance(item, np.ndarray):
            rings: Sequence[np.ndarray] = [item]
        else:
            rings = list(item)
        for r in rings:
            a = np.asarray(r)
            if a.ndim != 2 or a.shape[1] != 2 or a.shape[0] < 3:
                return None
        all_rings.extend(rings)
        offsets.append(len(all_rings))
    packed = _pack_rings(all_rings)
    if packed is None:
        return None
    xy, lengths = packed
    off_arr = np.asarray(offsets, dtype=np.int32)
    areas = np.empty(n_parts, dtype=np.float64)
    inter = np.empty((n_parts, n_parts), dtype=np.float64)
    ratio = np.empty((n_parts, n_parts), dtype=np.float64)
    rel = np.empty((n_parts, n_parts), dtype=np.int32)
    rc = lib.pg_polygon_topology(
        xy.ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
        lengths.ctypes.data_as(ctypes.POINTER(ctypes.c_int32)), int(lengths.shape[0]),
        off_arr.ctypes.data_as(ctypes.POINTER(ctypes.c_int32)), int(n_parts),
        float(area_eps), float(contact_tol),
        areas.ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
        inter.ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
        ratio.ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
        rel.ctypes.data_as(ctypes.POINTER(ctypes.c_int32)),
    )
    if rc != 0:
        return None
    return {"areas": areas, "inter_area": inter, "overlap_ratio": ratio, "relation": rel}


def fit_bezier(
    poly: np.ndarray,
    max_error: float = 1.0,
    is_closed: bool = True,
    max_iterations: int = 4,
) -> Optional[np.ndarray]:
    """Schneider cubic Bezier fit returning (n_segments, 4, 2) control points [P0, C1, C2, P3]."""
    lib = _load()
    if lib is None:
        return None
    p = np.ascontiguousarray(poly, dtype=np.float64)
    if p.ndim != 2 or p.shape[1] != 2:
        return None
    if max_error <= 0.0 or not np.isfinite(max_error):
        return None
    max_segments = max(64, 4 * int(p.shape[0]))
    out = np.empty((max_segments, 8), dtype=np.float64)
    n = lib.pg_fit_bezier(
        p.ctypes.data_as(ctypes.POINTER(ctypes.c_double)), int(p.shape[0]),
        int(bool(is_closed)), float(max_error), int(max_iterations),
        out.ctypes.data_as(ctypes.POINTER(ctypes.c_double)), max_segments,
    )
    if n < 0:
        return None
    return out[:n].reshape(-1, 4, 2).copy()


def points_in_rings(
    pts: np.ndarray,
    rings: Sequence[np.ndarray],
    fill_rule: Union[str, int] = "nonzero",
) -> Optional[np.ndarray]:
    """Boolean containment mask (n_pts,) for query points against multi-ring polygon."""
    lib = _load()
    if lib is None:
        return None
    fr_code = _enum_code(fill_rule, _FILL_RULE_CODES, 0, 1)
    if fr_code is None:
        return None
    q = np.ascontiguousarray(pts, dtype=np.float64)
    if q.ndim != 2 or q.shape[1] != 2 or q.shape[0] <= 0:
        return None
    packed = _pack_rings(rings)
    if packed is None:
        return None
    xy, lengths = packed
    out = np.zeros(q.shape[0], dtype=np.uint8)
    rc = lib.pg_points_in_rings(
        q.ctypes.data_as(ctypes.POINTER(ctypes.c_double)), int(q.shape[0]),
        xy.ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
        lengths.ctypes.data_as(ctypes.POINTER(ctypes.c_int32)), int(lengths.shape[0]),
        fr_code, out.ctypes.data_as(ctypes.POINTER(ctypes.c_uint8)),
    )
    return out.astype(bool) if rc == 0 else None


def filter_mesh_triangles(
    verts: np.ndarray,
    tris: np.ndarray,
    rings: Sequence[np.ndarray],
    mode: int = 0,
) -> Optional[np.ndarray]:
    """Return subset of tris (K, 3) int32 inside vector rings (mode 0 centroid, mode 1 all vertices)."""
    lib = _load()
    if lib is None:
        return None
    if mode not in (0, 1):
        return None
    v = np.ascontiguousarray(verts, dtype=np.float64)
    t = np.ascontiguousarray(tris, dtype=np.int32)
    if v.ndim != 2 or v.shape[1] != 2 or t.ndim != 2 or t.shape[1] != 3 or t.shape[0] == 0:
        return None
    packed = _pack_rings(rings)
    if packed is None:
        return None
    xy, lengths = packed
    keep = np.zeros(t.shape[0], dtype=np.uint8)
    kept = lib.pg_filter_mesh_triangles(
        v.ctypes.data_as(ctypes.POINTER(ctypes.c_double)), int(v.shape[0]),
        t.ctypes.data_as(ctypes.POINTER(ctypes.c_int32)), int(t.shape[0]),
        xy.ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
        lengths.ctypes.data_as(ctypes.POINTER(ctypes.c_int32)), int(lengths.shape[0]),
        int(mode), keep.ctypes.data_as(ctypes.POINTER(ctypes.c_uint8)),
    )
    if kept < 0:
        return None
    return t[keep.astype(bool)].copy()
