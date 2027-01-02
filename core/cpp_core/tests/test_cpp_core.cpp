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

int main() {
    CHECK(pg_abi_version() == PG_CORE_ABI_VERSION);
    test_relax_interior();
    test_audit_mesh_batch_detects_keyform_and_edge_folds();
    test_adaptive_contour_and_poisson_and_delaunay();
    test_mls_rigid_preserves_exact_rotation_and_translation();
    test_ffd_and_param_fusion();
    std::printf("ALL C++17 CORE TESTS PASSED (ABI v%u, Release CHECK active)\n", pg_abi_version());
    return 0;
}
