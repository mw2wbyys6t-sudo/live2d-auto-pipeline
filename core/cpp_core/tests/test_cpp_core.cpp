#include "pygmalion_core.h"

#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <vector>

#define CHECK(cond)                                                              \
    do {                                                                         \
        if (!(cond)) {                                                           \
            std::fprintf(stderr, "CHECK FAILED at %s:%d: %s\n", __FILE__,        \
                         __LINE__, #cond);                                       \
            std::exit(1);                                                        \
        }                                                                        \
    } while (0)

static bool near_eq(double a, double b, double tol = 1e-6) {
    return std::fabs(a - b) <= tol;
}

static void test_relax_interior() {
    std::vector<double> verts = {
        0, 0,   50, 0,   100, 0,
        0, 50,  72, 68,  100, 50,
        0, 100, 50, 100, 100, 100,
    };
    std::vector<int32_t> tris = {
        0, 1, 4,  0, 4, 3,
        1, 2, 5,  1, 5, 4,
        3, 4, 7,  3, 7, 6,
        4, 5, 8,  4, 8, 7,
    };
    std::vector<uint8_t> mask(120 * 120, 1);
    int32_t iters = pg_relax_interior(
        verts.data(), 9, tris.data(), 8, nullptr,
        mask.data(), 120, 120, 100, 0.5, 1e-8
    );
    CHECK(iters > 0);
    CHECK(near_eq(verts[0], 0.0) && near_eq(verts[1], 0.0));
    CHECK(near_eq(verts[8], 50.0, 1e-4) && near_eq(verts[9], 50.0, 1e-4));
}

static void test_audit_mesh_batch_detects_keyform_and_edge_folds() {
    double base[6] = {0, 0, 10, 0, 0, 10};
    int32_t tris[3] = {0, 1, 2};
    double forms[18] = {
        0, 0,  10, 0,   0, 10,
        0, 0,   0, 10, 10, 0,
        0, 0, -10, 0,   0, -10,
    };
    int32_t edges[2] = {0, 2};
    PgFoldFailure fails[8]{};
    PgAuditSummary sum{};
    int32_t rc = pg_audit_mesh_batch(base, 3, forms, 3, tris, 1, edges, 1, 1e-5, fails, 8, &sum);
    CHECK(rc == 0);
    CHECK(sum.degenerate_rest_count == 0);
    CHECK(sum.keyform_fold_count == 1);
    CHECK(sum.edge_fold_count == 1);
    CHECK(near_eq(sum.min_angle_deg, 45.0, 1e-3));
}

static void test_adaptive_contour_and_poisson_and_delaunay() {
    double poly[8] = {10, 10, 90, 10, 90, 90, 10, 90};
    double out_poly[256];
    int32_t n_poly = pg_resample_contour_adaptive(poly, 4, 4.0, 20.0, 2.0, out_poly, 128);
    CHECK(n_poly >= 16);

    std::vector<uint8_t> mask(100 * 100, 0);
    for (int y = 10; y < 90; ++y)
        for (int x = 10; x < 90; ++x)
            mask[y * 100 + x] = 1;
    double samples[512];
    int32_t n_s = pg_poisson_disk_sample(mask.data(), nullptr, 100, 100, 16.0, 0.0, 1337u, samples, 256);
    CHECK(n_s >= 10);
    for (int i = 0; i < n_s; ++i) {
        for (int j = i + 1; j < n_s; ++j) {
            double d = std::hypot(samples[2 * i] - samples[2 * j], samples[2 * i + 1] - samples[2 * j + 1]);
            CHECK(d >= 16.0 - 1e-6);
        }
    }

    int32_t tris[1536];
    int32_t n_t = pg_delaunay_triangulate(samples, n_s, tris, 512);
    CHECK(n_t >= n_s - 2);
}

static void test_mls_rigid_preserves_exact_rotation_and_translation() {
    double p[8] = {0, 0, 10, 0, 10, 10, 0, 10};
    double q[8] = {10, -5, 10, 5, 0, 5, 0, -5};
    double v_in[6] = {3, 4, 5, 5, 2, 8};
    double v_out[6] = {0};
    int32_t rc = pg_mls_rigid_deform(v_in, 3, p, q, 4, 1.0, v_out);
    CHECK(rc == 0);
    CHECK(near_eq(v_out[0], 6.0, 1e-4) && near_eq(v_out[1], -2.0, 1e-4));
    CHECK(near_eq(v_out[2], 5.0, 1e-4) && near_eq(v_out[3], 0.0, 1e-4));
    CHECK(near_eq(v_out[4], 2.0, 1e-4) && near_eq(v_out[5], -3.0, 1e-4));
}

static void test_ffd_and_param_fusion() {
    double grid[8] = {10, 20, 30, 20, 10, 60, 30, 60};
    double uv[4] = {0.5, 0.25, 1.0, 1.0};
    double out[4] = {0};
    CHECK(pg_eval_ffd_grid(uv, 2, grid, 1, 1, out) == 0);
    CHECK(near_eq(out[0], 20.0) && near_eq(out[1], 30.0));
    CHECK(near_eq(out[2], 30.0) && near_eq(out[3], 60.0));

    double mins[2] = {-30.0, 0.0};
    double maxs[2] = {30.0, 1.0};
    double base[2] = {0.0, 0.0};
    double face[2] = {18.0, 0.85};
    uint8_t fmask[2] = {1, 1};
    double speech[2] = {0.0, 0.32};
    uint8_t smask[2] = {0, 1};
    uint8_t mmask[2] = {0, 1};
    double fused[2] = {0};
    CHECK(pg_fuse_params(2, mins, maxs, base, nullptr, nullptr, 0.0,
                         face, fmask, 1.0, speech, smask, mmask, 1,
                         nullptr, nullptr, fused) == 0);
    CHECK(near_eq(fused[0], 18.0));
    CHECK(near_eq(fused[1], 0.32));
    CHECK(pg_fuse_params(2, mins, maxs, base, nullptr, nullptr, 0.0,
                         face, fmask, 1.0, speech, smask, mmask, 0,
                         nullptr, nullptr, fused) == 0);
    CHECK(near_eq(fused[1], 0.85));
}

static double ring_area(const double* xy, const int32_t* lengths, int32_t n_rings) {
    double total = 0.0;
    int32_t off = 0;
    for (int32_t r = 0; r < n_rings; ++r) {
        int32_t n = lengths[r];
        double a = 0.0;
        for (int32_t i = 0; i < n; ++i) {
            int32_t j = (i + 1) % n;
            a += xy[2 * (off + i)] * xy[2 * (off + j) + 1]
               - xy[2 * (off + j)] * xy[2 * (off + i) + 1];
        }
        total += 0.5 * a;  // signed: outer vs hole winding cancels area
        off += n;
    }
    return std::fabs(total);
}

static std::vector<double> make_rect(double x0, double y0, double x1, double y1) {
    return {x0, y0, x1, y0, x1, y1, x0, y1};
}

static void test_polygon_simplify_closed_hausdorff_and_invalid() {
    std::vector<double> ring;
    for (int i = 0; i < 40; ++i) {
        double x = i * 2.5;
        double jitter = ((i % 3) - 1) * 0.6;
        ring.push_back(x); ring.push_back(jitter);
    }
    for (int i = 0; i < 40; ++i) { ring.push_back(100.0 + ((i % 3) - 1) * 0.5); ring.push_back(i * 2.5); }
    for (int i = 0; i < 40; ++i) { ring.push_back(100.0 - i * 2.5); ring.push_back(100.0 + ((i % 3) - 1) * 0.5); }
    for (int i = 0; i < 40; ++i) { ring.push_back(((i % 3) - 1) * 0.5); ring.push_back(100.0 - i * 2.5); }

    std::vector<double> out(512);
    int32_t n = pg_polygon_simplify(ring.data(), 160, 2.0, out.data(), 256);
    CHECK(n >= 4 && n < 40);
    // Square corners must be preserved within tolerance.
    double corners[4][2] = {{0, 0}, {100, 0}, {100, 100}, {0, 100}};
    for (auto& c : corners) {
        double best = 1e9;
        for (int32_t i = 0; i < n; ++i) {
            best = std::min(best, std::hypot(out[2 * i] - c[0], out[2 * i + 1] - c[1]));
        }
        CHECK(best < 2.5);
    }
    // Input vertex to simplified polyline max distance bounded by epsilon.
    double max_dev = 0.0;
    for (int i = 0; i < 160; ++i) {
        double px = ring[2 * i], py = ring[2 * i + 1];
        double best = 1e9;
        for (int32_t k = 0; k < n; ++k) {
            int32_t k2 = (k + 1) % n;
            double ax = out[2 * k], ay = out[2 * k + 1];
            double bx = out[2 * k2], by = out[2 * k2 + 1];
            double dx = bx - ax, dy = by - ay;
            double l2 = dx * dx + dy * dy;
            double t = l2 > 0 ? std::max(0.0, std::min(1.0, ((px - ax) * dx + (py - ay) * dy) / l2)) : 0.0;
            best = std::min(best, std::hypot(px - (ax + t * dx), py - (ay + t * dy)));
        }
        max_dev = std::max(max_dev, best);
    }
    CHECK(max_dev <= 2.5);

    CHECK(pg_polygon_simplify(ring.data(), 2, 2.0, out.data(), 256) < 0);
    CHECK(pg_polygon_simplify(ring.data(), 160, -1.0, out.data(), 256) < 0);
    CHECK(pg_polygon_simplify(ring.data(), 160, 2.0, out.data(), 3) == -4);
    std::vector<double> bad = ring;
    bad[0] = std::nan("");
    CHECK(pg_polygon_simplify(bad.data(), 160, 2.0, out.data(), 256) < 0);
}

static void test_polygons_boolean_union_intersect_diff_xor() {
    std::vector<double> a = make_rect(0, 0, 40, 40);
    std::vector<double> b = make_rect(20, 20, 60, 60);
    int32_t la[1] = {4}, lb[1] = {4};

    struct Case { int32_t op; double expected_area; } cases[] = {
        {0, 2800.0}, {1, 400.0}, {2, 1200.0}, {3, 2400.0},
    };
    for (const auto& c : cases) {
        int32_t total_verts = 0;
        int32_t n_rings = pg_polygons_boolean(
            a.data(), la, 1, b.data(), lb, 1, c.op, 0, 3,
            nullptr, 0, nullptr, 0, &total_verts);
        CHECK(n_rings >= 1);
        std::vector<double> out_xy(static_cast<size_t>(total_verts) * 2 + 64);
        std::vector<int32_t> out_len(64);
        int32_t got_rings = pg_polygons_boolean(
            a.data(), la, 1, b.data(), lb, 1, c.op, 0, 3,
            out_xy.data(), static_cast<int32_t>(out_xy.size() / 2),
            out_len.data(), 64, &total_verts);
        CHECK(got_rings == n_rings);
        CHECK(near_eq(ring_area(out_xy.data(), out_len.data(), got_rings), c.expected_area, 1e-3));
    }

    // Capacity too small returns -4 and reports required total_verts.
    double tiny_xy[8];
    int32_t tiny_len[1];
    int32_t need = 0;
    CHECK(pg_polygons_boolean(a.data(), la, 1, b.data(), lb, 1, 0, 0, 3,
                              tiny_xy, 4, tiny_len, 1, &need) == -4);
    CHECK(need > 4);

    // Hole preservation via EvenOdd self-union (outer 100x100 + inner 40x40).
    std::vector<double> outer_hole = make_rect(0, 0, 100, 100);
    std::vector<double> inner = make_rect(30, 30, 70, 70);
    outer_hole.insert(outer_hole.end(), inner.begin(), inner.end());
    int32_t hole_lens[2] = {4, 4};
    std::vector<double> out_xy(256);
    int32_t out_len[32];
    int32_t tot = 0;
    int32_t nr = pg_polygons_boolean(outer_hole.data(), hole_lens, 2, nullptr, nullptr, 0,
                                     0, 1, 3, out_xy.data(), 128, out_len, 32, &tot);
    CHECK(nr == 2);
    CHECK(near_eq(ring_area(out_xy.data(), out_len, nr), 10000.0 - 1600.0, 1e-3));

    CHECK(pg_polygons_boolean(a.data(), la, 1, b.data(), lb, 1, 9, 0, 3, out_xy.data(), 128, out_len, 32, &tot) < 0);
    CHECK(pg_polygons_boolean(a.data(), la, 1, b.data(), lb, 1, 0, 7, 0, out_xy.data(), 128, out_len, 32, &tot) < 0);
    CHECK(pg_polygons_boolean(a.data(), la, 1, b.data(), lb, 1, 0, 0, 99, out_xy.data(), 128, out_len, 32, &tot) < 0);
}

static void test_polygons_offset_expand_shrink_vanish() {
    std::vector<double> sq20 = make_rect(0, 0, 20, 20);
    int32_t lens[1] = {4};
    std::vector<double> out_xy(4096);
    int32_t out_len[256];
    int32_t tot = 0;

    int32_t nr = pg_polygons_offset(sq20.data(), lens, 1, 5.0, 0, 2.0, 0,
                                    out_xy.data(), 2048, out_len, 256, &tot);
    CHECK(nr == 1);
    double a_expand = ring_area(out_xy.data(), out_len, nr);
    CHECK(a_expand > 700.0 && a_expand < 900.0);  // ~400 + 400 + pi*25 = 878.54

    std::vector<double> sq40 = make_rect(0, 0, 40, 40);
    nr = pg_polygons_offset(sq40.data(), lens, 1, -5.0, 1, 2.0, 0,
                            out_xy.data(), 2048, out_len, 256, &tot);
    CHECK(nr == 1);
    CHECK(near_eq(ring_area(out_xy.data(), out_len, nr), 900.0, 12.0));

    nr = pg_polygons_offset(sq20.data(), lens, 1, -50.0, 0, 2.0, 0,
                            out_xy.data(), 2048, out_len, 256, &tot);
    CHECK(nr == 0);
    CHECK(tot == 0);

    CHECK(pg_polygons_offset(sq20.data(), lens, 1, 5.0, 9, 2.0, 0,
                             out_xy.data(), 2048, out_len, 256, &tot) < 0);
}

static void test_polygon_topology_containment_overlap_adjacency() {
    std::vector<double> xy;
    std::vector<int32_t> ring_len;
    auto add_part = [&](double x0, double y0, double x1, double y1) {
        auto r = make_rect(x0, y0, x1, y1);
        xy.insert(xy.end(), r.begin(), r.end());
        ring_len.push_back(4);
    };
    add_part(0, 0, 100, 100);      // part 0 outer
    add_part(20, 20, 50, 50);      // part 1 inside part 0
    add_part(80, 80, 130, 130);    // part 2 partial overlap with part 0 (20x20)
    add_part(100, 20, 120, 40);    // part 3 touching part 0 along x=100
    add_part(500, 500, 520, 520);  // part 4 disjoint far away
    int32_t offsets[6] = {0, 1, 2, 3, 4, 5};

    double areas[5] = {0};
    double inter[25] = {0};
    double ratio[25] = {0};
    int32_t rel[25] = {0};
    int32_t rc = pg_polygon_topology(xy.data(), ring_len.data(), 5, offsets, 5,
                                     1.0, 1.0, areas, inter, ratio, rel);
    CHECK(rc == 0);
    CHECK(near_eq(areas[0], 10000.0, 1e-3));
    CHECK(rel[0 * 5 + 0] == 5);
    CHECK(rel[0 * 5 + 1] == 1 && rel[1 * 5 + 0] == 2);
    CHECK(near_eq(inter[0 * 5 + 1], 900.0, 1e-3));
    CHECK(near_eq(ratio[1 * 5 + 0], 1.0, 1e-6));
    CHECK(near_eq(ratio[0 * 5 + 1], 0.09, 1e-6));
    CHECK(rel[0 * 5 + 2] == 3 && rel[2 * 5 + 0] == 3);
    CHECK(near_eq(inter[0 * 5 + 2], 400.0, 1e-3));
    CHECK(rel[0 * 5 + 3] == 4);
    CHECK(near_eq(inter[0 * 5 + 3], 0.0, 1e-6));
    CHECK(rel[0 * 5 + 4] == 0);
    CHECK(rel[1 * 5 + 3] == 0);
}

static double dist_point_to_polyline(double px, double py, const std::vector<double>& curve) {
    double best = 1e18;
    size_t m = curve.size() / 2;
    for (size_t i = 0; i + 1 < m; ++i) {
        double ax = curve[2 * i], ay = curve[2 * i + 1];
        double bx = curve[2 * (i + 1)], by = curve[2 * (i + 1) + 1];
        double dx = bx - ax, dy = by - ay;
        double l2 = dx * dx + dy * dy;
        double t = l2 > 0 ? std::max(0.0, std::min(1.0, ((px - ax) * dx + (py - ay) * dy) / l2)) : 0.0;
        best = std::min(best, std::hypot(px - (ax + t * dx), py - (ay + t * dy)));
    }
    return best;
}

static void test_fit_bezier_closed_smooth_and_open() {
    const int32_t n = 120;
    std::vector<double> pts(2 * n);
    for (int32_t i = 0; i < n; ++i) {
        double th = 2.0 * 3.14159265358979323846 * i / n;
        pts[2 * i] = 150.0 + 100.0 * std::cos(th);
        pts[2 * i + 1] = 150.0 + 60.0 * std::sin(th);
    }
    std::vector<double> out(512 * 8);
    int32_t segs = pg_fit_bezier(pts.data(), n, 1, 0.5, 4, out.data(), 512);
    CHECK(segs >= 4 && segs < 80);
    // Exact closure and C0 continuity.
    CHECK(near_eq(out[0], pts[0]) && near_eq(out[1], pts[1]));
    CHECK(near_eq(out[8 * (segs - 1) + 6], pts[0]) && near_eq(out[8 * (segs - 1) + 7], pts[1]));
    for (int32_t s = 0; s + 1 < segs; ++s) {
        CHECK(near_eq(out[8 * s + 6], out[8 * (s + 1)]) && near_eq(out[8 * s + 7], out[8 * (s + 1) + 1]));
    }
    // C1 tangent continuity at internal joins and at closed seam.
    for (int32_t s = 0; s < segs; ++s) {
        int32_t prev = (s - 1 + segs) % segs;
        double t0x = out[8 * s + 2] - out[8 * s];
        double t0y = out[8 * s + 3] - out[8 * s + 1];
        double t1x = out[8 * prev + 6] - out[8 * prev + 4];
        double t1y = out[8 * prev + 7] - out[8 * prev + 5];
        double l0 = std::hypot(t0x, t0y), l1 = std::hypot(t1x, t1y);
        if (l0 > 1e-9 && l1 > 1e-9) {
            double cos_a = (t0x * t1x + t0y * t1y) / (l0 * l1);
            CHECK(cos_a > 0.98);
        }
    }
    // True geometric error of input points to fitted cubic segments.
    std::vector<double> dense;
    for (int32_t s = 0; s < segs; ++s) {
        const double* b = out.data() + 8 * s;
        for (int k = 0; k <= 200; ++k) {
            double t = k / 200.0, mt = 1.0 - t;
            double w0 = mt * mt * mt, w1 = 3 * mt * mt * t, w2 = 3 * mt * t * t, w3 = t * t * t;
            dense.push_back(w0 * b[0] + w1 * b[2] + w2 * b[4] + w3 * b[6]);
            dense.push_back(w0 * b[1] + w1 * b[3] + w2 * b[5] + w3 * b[7]);
        }
    }
    double worst = 0.0;
    for (int32_t i = 0; i < n; ++i) {
        worst = std::max(worst, dist_point_to_polyline(pts[2 * i], pts[2 * i + 1], dense));
    }
    CHECK(worst <= 0.55);

    // Open polyline endpoints match exactly.
    double open_pts[10] = {0, 0, 10, 10, 20, 5, 30, -10, 40, 0};
    double open_out[80];
    int32_t os = pg_fit_bezier(open_pts, 5, 0, 0.2, 4, open_out, 10);
    CHECK(os >= 1);
    CHECK(near_eq(open_out[0], 0.0) && near_eq(open_out[1], 0.0));
    CHECK(near_eq(open_out[8 * (os - 1) + 6], 40.0) && near_eq(open_out[8 * (os - 1) + 7], 0.0));

    CHECK(pg_fit_bezier(pts.data(), n, 1, 0.5, 4, out.data(), 1) == -4);
    CHECK(pg_fit_bezier(pts.data(), n, 1, 0.0, 4, out.data(), 512) < 0);
    CHECK(pg_fit_bezier(pts.data(), 1, 1, 0.5, 4, out.data(), 512) < 0);
}

static void test_points_in_rings_and_filter_mesh_triangles() {
    std::vector<double> poly = make_rect(0, 0, 100, 100);
    // Opposite winding inner hole (CW vs CCW outer) for NonZero rule.
    std::vector<double> hole = {40, 40, 40, 60, 60, 60, 60, 40};
    poly.insert(poly.end(), hole.begin(), hole.end());
    int32_t lens[2] = {4, 4};

    double q[10] = {10, 10, 50, 50, 200, 200, 0, 50, 50, 10};
    uint8_t inside_eo[5] = {0}, inside_nz[5] = {0};
    CHECK(pg_points_in_rings(q, 5, poly.data(), lens, 2, 1, inside_eo) == 0);
    CHECK(pg_points_in_rings(q, 5, poly.data(), lens, 2, 0, inside_nz) == 0);
    for (int i = 0; i < 5; ++i) CHECK(inside_eo[i] == inside_nz[i]);
    CHECK(inside_eo[0] == 1 && inside_eo[1] == 0 && inside_eo[2] == 0 && inside_eo[3] == 1 && inside_eo[4] == 1);

    // Same test with hole same winding -> EvenOdd excludes hole, NonZero includes hole.
    auto hole_ccw = make_rect(40, 40, 60, 60);
    std::vector<double> poly2 = make_rect(0, 0, 100, 100);
    poly2.insert(poly2.end(), hole_ccw.begin(), hole_ccw.end());
    CHECK(pg_points_in_rings(q, 5, poly2.data(), lens, 2, 1, inside_eo) == 0);
    CHECK(pg_points_in_rings(q, 5, poly2.data(), lens, 2, 0, inside_nz) == 0);
    CHECK(inside_eo[1] == 0 && inside_nz[1] == 1);

    int32_t tris[9] = {0, 1, 2,  3, 4, 5,  6, 7, 8};
    double vbuf[18] = {
        40, 40, 60, 40, 50, 55,
        5, 5, 15, 5, 5, 15,
        10, 10, 50, 50, 10, 40,
    };
    uint8_t keep[3] = {0};
    int32_t n0 = pg_filter_mesh_triangles(vbuf, 9, tris, 3, poly.data(), lens, 2, 0, keep);
    CHECK(n0 == 2 && keep[0] == 0 && keep[1] == 1 && keep[2] == 1);
    int32_t n1 = pg_filter_mesh_triangles(vbuf, 9, tris, 3, poly.data(), lens, 2, 1, keep);
    CHECK(n1 == 1 && keep[0] == 0 && keep[1] == 1 && keep[2] == 0);

    CHECK(pg_points_in_rings(q, 5, poly.data(), lens, 2, 9, inside_eo) < 0);
    int32_t bad_tris[3] = {0, 1, 99};
    CHECK(pg_filter_mesh_triangles(vbuf, 9, bad_tris, 1, poly.data(), lens, 2, 0, keep) < 0);
}

int main() {
    CHECK(pg_abi_version() == PG_CORE_ABI_VERSION);
    test_relax_interior();
    test_audit_mesh_batch_detects_keyform_and_edge_folds();
    test_adaptive_contour_and_poisson_and_delaunay();
    test_mls_rigid_preserves_exact_rotation_and_translation();
    test_ffd_and_param_fusion();
    test_polygon_simplify_closed_hausdorff_and_invalid();
    test_polygons_boolean_union_intersect_diff_xor();
    test_polygons_offset_expand_shrink_vanish();
    test_polygon_topology_containment_overlap_adjacency();
    test_fit_bezier_closed_smooth_and_open();
    test_points_in_rings_and_filter_mesh_triangles();
    std::printf("ALL C++17 CORE TESTS PASSED (ABI v%u, Release CHECK active)\n", pg_abi_version());
    return 0;
}
