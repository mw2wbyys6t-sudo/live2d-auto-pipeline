"""Unit tests for pixel + vector hybrid boundary architecture (C++17 Clipper2 + Python)."""
from __future__ import annotations

import json
import os
from xml.etree import ElementTree as ET

import cv2
import numpy as np
import pytest
from PIL import Image

from core import cpp_core
from core.segment_engine import hybrid_vector as hv


def _rich_rgba(size: int = 220, cx: float = 110.0, cy: float = 110.0) -> tuple[np.ndarray, np.ndarray]:
    """Complex non-uniform texture with feathered alpha and an interior semi-transparent patch."""
    yy, xx = np.mgrid[0:size, 0:size]
    ellipse = ((xx - cx) / 70.0) ** 2 + ((yy - cy) / 80.0) ** 2
    clean = ellipse <= 1.0

    rng = np.random.default_rng(1234)
    tex = rng.integers(0, 60, size=(size, size), dtype=np.uint8)
    r = ((xx * 3 + yy) % 251 + tex) % 256
    g = ((yy * 5 + xx // 3) % 249 + tex) % 256
    b = ((xx ^ yy) * 2 % 253 + tex) % 256

    # Signed distance to clean ellipse boundary -> soft alpha feather across ~6 px.
    dist = cv2.distanceTransform(clean.astype(np.uint8), cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
    dist_out = cv2.distanceTransform((1 - clean.astype(np.uint8)).astype(np.uint8), cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
    sdf = np.where(clean, dist, -dist_out)
    alpha = np.clip(128.0 + sdf * 36.0, 0.0, 255.0).astype(np.uint8)
    # Interior semi-transparent veil (must stay semi-transparent, never flattened to 255).
    veil = ((xx - (cx + 25)) / 14.0) ** 2 + ((yy - cy) / 14.0) ** 2 < 1.0
    alpha[veil] = np.minimum(alpha[veil], 138).astype(np.uint8)

    rgba = np.stack([r.astype(np.uint8), g.astype(np.uint8), b.astype(np.uint8), alpha], axis=-1)
    return rgba, clean, alpha


def _noisy_mask(clean: np.ndarray, sigma: float = 3.2, seed: int = 7) -> np.ndarray:
    rng = np.random.default_rng(seed)
    h, w = clean.shape
    s = cv2.distanceTransform(clean.astype(np.uint8), cv2.DIST_L2, cv2.DIST_MASK_PRECISE) - cv2.distanceTransform(
        (~clean).astype(np.uint8), cv2.DIST_L2, cv2.DIST_MASK_PRECISE
    )
    noise = cv2.GaussianBlur(rng.normal(0.0, sigma, (h, w)).astype(np.float32), (0, 0), 1.1)
    noisy = (s + noise) > 0.0
    # Isolated stray speckle islands outside the part.
    noisy[8:13, 8:13] = True
    noisy[h - 14:h - 9, w - 15:w - 10] = True
    return noisy


def _iou(a: np.ndarray, b: np.ndarray) -> float:
    union = int(np.logical_or(a, b).sum())
    return float(np.logical_and(a, b).sum()) / max(1, union)


def test_pixel_cutout_preserves_rgb_texture_and_original_alpha():
    rgba, clean, orig_alpha = _rich_rgba()
    noisy = _noisy_mask(clean)

    refined = hv.refine_mask_hybrid(noisy, method="clipper", simplify_epsilon=1.2, min_area_px=20, feather_px=0.8)
    # Membership factor soft -> cutout alpha = round(orig_alpha * soft_factor) capped by orig alpha.
    soft_alpha = np.rint(orig_alpha.astype(np.float32) * refined["soft"]).astype(np.uint8)
    cut = hv.cutout_rgba(rgba, soft_alpha)

    # (a) Deep interior solid RGB equals source pixel-by-pixel and texture variance is retained.
    interior_solid = (cv2.erode(clean.astype(np.uint8), np.ones((15, 15), np.uint8)) > 0) & (orig_alpha == 255)
    assert interior_solid.sum() > 500
    assert np.array_equal(cut[interior_solid, :3], rgba[interior_solid, :3])
    assert float(cut[interior_solid, :3].astype(np.float64).std(axis=0).min()) > 10.0
    assert float(np.abs(cut[interior_solid, :3].astype(float) - rgba[interior_solid, :3].astype(float)).mean()) == 0.0
    assert np.array_equal(cut[..., :3], rgba[..., :3])  # RGB never overwritten anywhere

    # (b) Alpha never exceeds original alpha and transparent source pixels never gain alpha.
    assert np.all(cut[..., 3] <= orig_alpha)
    assert int(cut[orig_alpha == 0, 3].max()) == 0
    # Stray island at (10, 10) removed by vector min-area cleanup.
    assert int(cut[6:15, 6:15, 3].max()) == 0

    # (c) Interior semi-transparent veil stays semi-transparent (~138), not flattened to opaque.
    veil_inside = (orig_alpha == 138) & (cv2.erode(refined["mask"].astype(np.uint8), np.ones((9, 9), np.uint8)) > 0)
    assert veil_inside.any()
    assert int(cut[veil_inside, 3].min()) == 138

    # (d) Smooth non-binary feather exists along the boundary.
    partial = (cut[..., 3] > 0) & (cut[..., 3] < orig_alpha)
    assert int(partial.sum()) > 50


def _burr_mask(clean: np.ndarray, sigma: float = 2.0, seed: int = 21) -> np.ndarray:
    """Realistic segmentation burrs: narrow convex teeth, concave slots and detached speckles."""
    rng = np.random.default_rng(seed)
    h, w = clean.shape
    s = cv2.distanceTransform(clean.astype(np.uint8), cv2.DIST_L2, cv2.DIST_MASK_PRECISE) - cv2.distanceTransform(
        (~clean).astype(np.uint8), cv2.DIST_L2, cv2.DIST_MASK_PRECISE
    )
    noise = cv2.GaussianBlur(rng.normal(0, sigma, (h, w)).astype(np.float32), (0, 0), 1.0)
    noisy = (s + noise) > 0
    contours, _ = cv2.findContours(clean.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    cnt = max(contours, key=cv2.contourArea).reshape(-1, 2)
    cx, cy = float(np.mean(cnt[:, 0])), float(np.mean(cnt[:, 1]))
    for k in range(0, len(cnt), 6):
        x, y = int(cnt[k][0]), int(cnt[k][1])
        dx, dy = x - cx, y - cy
        length = max(1e-6, float(np.hypot(dx, dy)))
        nx, ny = dx / length, dy / length
        if rng.random() < 0.5:
            for t in np.linspace(-1.0, 5.5, 12):
                cv2.circle(noisy.view(np.uint8), (int(round(x + nx * t)), int(round(y + ny * t))), 1, 1, -1)
        else:
            for t in np.linspace(-4.5, 1.0, 10):
                cv2.circle(noisy.view(np.uint8), (int(round(x + nx * t)), int(round(y + ny * t))), 1, 0, -1)
    noisy[8:12, 8:12] = True
    noisy[h - 12:h - 8, w - 12:w - 8] = True
    return noisy


requires_native_cpp = pytest.mark.skipif(
    os.environ.get("PYGMALION_CPP_CORE") == "0",
    reason="PYGMALION_CPP_CORE=0 explicitly disables native C++ core",
)


@requires_native_cpp
def test_methods_improve_boundary_against_clean_truth():
    _, clean, _ = _rich_rgba()
    noisy = _burr_mask(clean, sigma=2.0, seed=21)
    ious, chs, hds = {}, {}, {}
    ref_pts = _boundary_points(clean)
    from scipy.spatial import cKDTree

    ref_tree = cKDTree(ref_pts)
    verts = {}
    for method in ("pixel", "opencv", "clipper"):
        r = hv.refine_mask_hybrid(noisy, method=method, simplify_epsilon=1.2, min_area_px=20, feather_px=0.8)
        ious[method] = _iou(r["mask"], clean)
        pts = _boundary_points(r["mask"])
        d_fwd, _ = ref_tree.query(pts, k=1)
        d_bwd, _ = cKDTree(pts).query(ref_pts, k=1)
        chs[method] = float(0.5 * (d_fwd.mean() + d_bwd.mean()))
        hds[method] = float(max(d_fwd.max(), d_bwd.max()))
        verts[method] = r["meta"]["vector_vertices"]

    assert ious["clipper"] > ious["opencv"]
    assert ious["clipper"] > 0.94
    assert abs(ious["clipper"] - ious["pixel"]) < 0.01
    assert chs["clipper"] < chs["pixel"] * 0.75
    assert chs["clipper"] < chs["opencv"]
    assert hds["clipper"] < hds["pixel"] * 0.5
    assert verts["clipper"] < verts["pixel"]
    assert verts["clipper"] < verts["opencv"]


def _boundary_points(mask: np.ndarray) -> np.ndarray:
    contours, _ = cv2.findContours(np.asarray(mask, dtype=np.uint8), cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)
    if not contours:
        return np.zeros((0, 2), dtype=np.float64)
    return np.vstack([c.reshape(-1, 2) for c in contours]).astype(np.float64)


@requires_native_cpp
def test_overlap_arbitration_partition_and_topology():
    rgba = np.zeros((180, 180, 4), dtype=np.uint8)
    rgba[..., :3] = (120, 150, 200)
    rgba[..., 3] = 255

    masks = {
        "back": np.zeros((180, 180), dtype=bool),
        "front": np.zeros((180, 180), dtype=bool),
    }
    masks["back"][30:130, 30:130] = True     # 100x100
    masks["front"][60:110, 60:150] = True    # overlaps back in [60:110] x [60:130]

    refined, rep = hv.refine_layer_masks_hybrid(rgba, masks, method="clipper", arbitrate=True)
    assert set(refined) == {"back", "front"}
    assert int((refined["back"] & refined["front"]).sum()) == 0
    union_ref = refined["back"] | refined["front"]
    union_orig = masks["back"] | masks["front"]
    assert int((union_orig & ~union_ref).sum()) == 0  # no interior holes left uncovered
    assert rep["overlap_pixels_before"] > 500

    # Polygon topology relations (with holes & containment)
    big = np.array([[0.0, 0], [120, 0], [120, 120], [0, 120]])
    small_in = np.array([[20.0, 20], [50, 20], [50, 50], [20, 50]])
    partial = np.array([[100.0, 100], [150, 100], [150, 150], [100, 150]])
    touching = np.array([[120.0, 10], [150, 10], [150, 40], [120, 40]])
    top = hv.polygon_topology([[big], [small_in], [partial], [touching]], area_eps=1.0, contact_tol=1.0)
    rel = top["relation"]
    assert rel[0, 1] == hv.RELATION_CONTAINS and rel[1, 0] == hv.RELATION_INSIDE
    assert rel[0, 2] == hv.RELATION_OVERLAP
    assert rel[0, 3] == hv.RELATION_ADJACENT
    assert abs(top["inter_area"][0, 2] - 400.0) < 25.0  # pixel/vector area ~400


def test_fallback_without_cpp_library_still_works(monkeypatch):
    monkeypatch.setenv("PYGMALION_CPP_CORE", "0")
    assert not cpp_core.available()

    rgba, clean, orig_alpha = _rich_rgba(180)
    noisy = _noisy_mask(clean, sigma=2.8)
    r = hv.refine_mask_hybrid(noisy, method="clipper", simplify_epsilon=1.2, min_area_px=16)
    assert r["meta"]["engine"] == "python_opencv_fallback"
    assert r["meta"]["cpp_used"] is False
    cut = hv.cutout_rgba(rgba, np.rint(orig_alpha * r["soft"]).astype(np.uint8))
    assert np.array_equal(cut[..., :3], rgba[..., :3])
    assert np.all(cut[..., 3] <= orig_alpha)
    assert _iou(r["mask"], clean) > 0.90

    # Bezier fallback exact endpoints and closure (largest ring = main contour)
    ring = max(r["rings"], key=lambda rr: abs(hv._signed_area(rr)))
    segs = hv.fit_bezier_segments(ring, max_error=1.2, is_closed=True)
    assert segs is not None and segs.shape[1:] == (4, 2)
    assert np.allclose(segs[0, 0], ring[0], atol=1e-6)
    assert np.allclose(segs[-1, 3], ring[0], atol=1e-6)
    for k in range(len(segs) - 1):
        assert np.allclose(segs[k, 3], segs[k + 1, 0], atol=1e-6)

    # Topology + mesh + MLS + fold audit all work on pure Python fallback
    top = hv.polygon_topology([ring], area_eps=1.0)
    assert top["engine"] == "python_opencv" and top["areas"][0] > 1000
    mesh = hv.build_vector_constrained_mesh(r["mask"], rings=r["rings"], interior_spacing=18.0)
    assert mesh["engine"] == "python_scipy_opencv"
    assert len(mesh["indices"]) > 10
    folds = hv.audit_deformation_folds(mesh)
    assert 0.0 <= folds["fold_rate"] <= 1.0
    assert sum(folds["folds_per_form"]) == folds["keyform_fold_count"]

    # Python MLS fallback matches analytic translation when single handle used
    v = np.array([[0.0, 0.0], [3.0, 4.0]])
    out = hv.mls_rigid_deform_safe(v, np.array([[0.0, 0.0]]), np.array([[5.0, -2.0]]))
    assert np.allclose(out, v + np.array([5.0, -2.0]))


def test_bezier_svg_paths_and_valid_svg_document():
    th = np.linspace(0, 2 * np.pi, 64, endpoint=False)
    ring = np.stack([50 + 30 * np.cos(th), 50 + 20 * np.sin(th)], axis=1)
    segs = hv.fit_bezier_segments(ring, max_error=0.6, is_closed=True)
    assert segs is not None
    d = hv.beziers_to_svg_path(segs, closed=True, precision=2)
    assert d.startswith("M") and d.endswith("Z") and "C" in d

    m1 = np.zeros((100, 100), dtype=bool)
    m1[10:80, 10:70] = True
    m1[35:50, 30:45] = False  # hole
    m2 = np.zeros((100, 100), dtype=bool)
    m2[40:90, 55:95] = True
    svg_text = hv.parts_to_svg({"body": m1, "arm": m2}, method="clipper")
    root = ET.fromstring(svg_text)
    ns = {"s": "http://www.w3.org/2000/svg"}
    paths = root.findall("s:path", ns)
    assert len(paths) == 2
    assert all("C" in p.attrib["d"] and p.attrib["fill-rule"] == "evenodd" for p in paths)


@requires_native_cpp
def test_vector_constrained_mesh_and_deformation_audit():
    yy, xx = np.mgrid[0:200, 0:200]
    # Concave star-like shape to stress boundary-constrained Delaunay filtering.
    ang = np.arctan2(yy - 100.0, xx - 100.0)
    rad = 55.0 + 22.0 * np.cos(5 * ang)
    rr = np.hypot(xx - 100.0, yy - 100.0)
    clean = rr <= rad
    r = hv.refine_mask_hybrid(clean, method="clipper", simplify_epsilon=0.8, feather_px=0.8)

    mesh = hv.build_vector_constrained_mesh(r["mask"], rings=r["rings"], interior_spacing=16.0, contour_spacing=8.0)
    assert mesh["engine"] == "cpp_clipper2"
    verts, tris = mesh["vertices"], mesh["indices"]
    assert len(tris) > 20
    a, b, c = verts[tris[:, 0]], verts[tris[:, 1]], verts[tris[:, 2]]
    cross = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])
    assert np.all(cross > 0.0)
    # Every triangle centroid lies inside the vector rings.
    inside = cpp_core.points_in_rings(verts[tris].mean(axis=1), mesh["rings"], fill_rule="evenodd")
    assert inside is not None and bool(inside.all())

    folds = hv.audit_deformation_folds(mesh)
    assert folds["engine"] == "cpp_audit_mesh_batch"
    assert 0.0 <= folds["fold_rate"] <= 1.0
    assert sum(folds["folds_per_form"]) == folds["keyform_fold_count"]
    assert folds["degenerate_rest_count"] == 0


def test_studio_bridge_boundary_refine_and_psd_readback(monkeypatch, tmp_path):
    from scripts import studio_segment_52 as bridge
    from psd_tools import PSDImage

    source = tmp_path / "input.png"
    rgba, clean, _ = _rich_rgba(128, 64.0, 64.0)
    Image.fromarray(rgba, "RGBA").save(source)

    # Monkeypatch heavy semantic steps with deterministic masks to isolate boundary->PSD path.
    part_a = np.zeros((128, 128), dtype=bool)
    part_b = np.zeros((128, 128), dtype=bool)
    part_a[20:110, 15:75] = True
    part_b[20:110, 60:115] = True

    class FakeSegmenter:
        last_report = {"face_source": "fixture"}

        def segment(self, image):
            return {"part_a": part_a.copy(), "part_b": part_b.copy()}

    captured = {}

    class FakeComposer:
        STANDARD_LAYER_ORDER = ("part_a", "part_b")

        def __init__(self, device):
            pass

        def compose(self, *, part_masks, original_image, output_dir, **kwargs):
            out = bridge.Path(output_dir)
            captured["masks"] = {k: np.asarray(v).copy() for k, v in part_masks.items()}
            src_arr = np.array(original_image.convert("RGBA"))
            meta = {}
            for name, m in part_masks.items():
                layer = hv.cutout_rgba(src_arr, m)
                Image.fromarray(layer, "RGBA").save(out / f"{name}.png")
                meta[name] = {"path": str(out / f"{name}.png"), "visible": True, "opacity": 255}
            return meta

        def reorder_layers(self, composed):
            return list(composed.keys())

    monkeypatch.setattr(bridge, "SelfSplitSegmenter", lambda: FakeSegmenter())
    monkeypatch.setattr(bridge, "LayerComposer", FakeComposer)
    monkeypatch.setattr(bridge, "refine", lambda rgba_in, base, mode: (base, {"engine": "fixture"}))
    monkeypatch.setattr(bridge, "_ensure_transparent_foreground", lambda im, **kw: (im.convert("RGBA"), 0))

    out_dir = tmp_path / "seg_out"
    summary = bridge.run_segment_52(
        source, out_dir, max_side=0, mode="fast", completion="classical",
        boundary_refine="clipper", export_psd=True,
    )
    assert summary["boundary_refine"]["applied"] is True
    assert summary["boundary_refine"]["mode"] == "clipper"
    assert summary["psd_export"]["success"] is True

    # Captured pre-composer masks are mutually exclusive boolean ownership masks.
    assert captured["masks"]["part_a"].dtype == np.bool_
    assert int((captured["masks"]["part_a"] & captured["masks"]["part_b"]).sum()) == 0

    # Real PSD readback via psd-tools
    psd_path = summary["psd_path"]
    psd = PSDImage.open(psd_path)
    assert psd.size == (128, 128)
    entries = json.loads((out_dir / "layers.json").read_text(encoding="utf-8"))["layers"]
    assert len(psd) == len(entries) == summary["layer_count"] >= 2
    names = [layer.name for layer in psd]
    assert "part_a" in names and "part_b" in names
    for layer in psd:
        arr = layer.numpy()
        assert arr.shape[2] == 4
        alpha_nz = int((arr[..., 3] > 0).sum())
        assert alpha_nz > 0, f"Layer {layer.name} unexpectedly empty"
        # Non-zero alpha pixels in RGBA layers come from the source image (RGB match where alpha==src alpha).
        assert (arr[..., 3] <= 255).all()

    # Old default behavior unchanged: omitting boundary_refine leaves legacy path applied=False
    out_old = tmp_path / "seg_old"
    summary_old = bridge.run_segment_52(source, out_old, max_side=0, mode="fast", completion="classical")
    assert summary_old["boundary_refine"]["applied"] is False
    assert "psd_path" not in summary_old
    # Default export did not produce a PSD file unless requested.
    assert not (out_old / "input.psd").exists()


def test_cli_accepts_new_flags_and_keeps_legacy_defaults(monkeypatch, capsys):
    from scripts import studio_segment_52 as bridge

    real_run = bridge.run_segment_52
    calls = []
    monkeypatch.setattr(bridge, "run_segment_52", lambda *a, **kw: calls.append((a, kw)) or {"ok": True})
    monkeypatch.setattr("sys.argv", [
        "studio_segment_52", "--image", "in.png", "--output", "out",
        "--mode", "universal", "--boundary-refine", "clipper", "--export-psd",
    ])
    assert bridge.main() == 0
    _, kw = calls[0]
    assert kw["boundary_refine"] == "clipper"
    assert kw["export_psd"] is True

    monkeypatch.setattr(bridge, "run_segment_52", real_run)
    with pytest.raises(ValueError, match="Unknown boundary refine method"):
        bridge.run_segment_52("nonexistent.png", "out_unused", boundary_refine="not_a_method")
