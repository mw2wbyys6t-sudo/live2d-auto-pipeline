#include "pygmalion_core.h"

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <limits>
#include <unordered_map>
#include <utility>
#include <vector>

namespace {

inline double tri_area2(
    double ax, double ay,
    double bx, double by,
    double cx, double cy
) {
    return (bx - ax) * (cy - ay) - (by - ay) * (cx - ax);
}

inline double sign_nonzero(double v) {
    if (v > 0.0) return 1.0;
    if (v < 0.0) return -1.0;
    return 0.0;
}

inline uint64_t edge_key(int32_t a, int32_t b) {
    uint32_t lo = static_cast<uint32_t>(a < b ? a : b);
    uint32_t hi = static_cast<uint32_t>(a < b ? b : a);
    return (static_cast<uint64_t>(lo) << 32) | static_cast<uint64_t>(hi);
}

inline double dist2(double ax, double ay, double bx, double by) {
    double dx = ax - bx;
    double dy = ay - by;
    return dx * dx + dy * dy;
}

struct XorShift32 {
    uint32_t state;
    explicit XorShift32(uint32_t s) : state(s ? s : 0x9E3779B9u) {}
    uint32_t next() {
        uint32_t x = state;
        x ^= x << 13;
        x ^= x >> 17;
        x ^= x << 5;
        state = x;
        return x;
    }
    double uniform01() {
        return static_cast<double>(next()) / 4294967296.0;
    }
};

struct Tri {
    int32_t a, b, c;
    double ccx, ccy, ccr2;
    bool valid;
};

bool compute_circumcircle(
    const std::vector<double>& px,
    const std::vector<double>& py,
    Tri& t
) {
    double ax = px[t.a], ay = py[t.a];
    double bx = px[t.b], by = py[t.b];
    double cx = px[t.c], cy = py[t.c];
    double d = 2.0 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by));
    if (std::fabs(d) < 1e-14) {
        t.valid = false;
        return false;
    }
    double a2 = ax * ax + ay * ay;
    double b2 = bx * bx + by * by;
    double c2 = cx * cx + cy * cy;
    t.ccx = (a2 * (by - cy) + b2 * (cy - ay) + c2 * (ay - by)) / d;
    t.ccy = (a2 * (cx - bx) + b2 * (ax - cx) + c2 * (bx - ax)) / d;
    t.ccr2 = dist2(t.ccx, t.ccy, ax, ay);
    t.valid = true;
    return true;
}

}  // namespace

extern "C" {

uint32_t pg_abi_version(void) {
    return PG_CORE_ABI_VERSION;
}

int32_t pg_relax_interior(
    double* verts_inout,
    int32_t n_verts,
    const int32_t* tris,
    int32_t n_tris,
    const uint8_t* fixed_mask,
    const uint8_t* inside_mask,
    int32_t mask_w,
    int32_t mask_h,
    int32_t max_iters,
    double weight,
    double area_eps
) {
    if (!verts_inout || !tris || !inside_mask || n_verts < 4 || n_tris <= 0 ||
        mask_w <= 0 || mask_h <= 0 || max_iters <= 0) {
        return -1;
    }

    // Build adjacency list and detect boundary edges (count == 1).
    std::vector<std::vector<int32_t>> adj(static_cast<size_t>(n_verts));
    std::unordered_map<uint64_t, int32_t> edge_counts;
    edge_counts.reserve(static_cast<size_t>(n_tris) * 3);

    for (int32_t t = 0; t < n_tris; ++t) {
        int32_t a = tris[3 * t + 0];
        int32_t b = tris[3 * t + 1];
        int32_t c = tris[3 * t + 2];
        if (a < 0 || a >= n_verts || b < 0 || b >= n_verts || c < 0 || c >= n_verts) {
            return -2;
        }
        adj[a].push_back(b); adj[a].push_back(c);
        adj[b].push_back(a); adj[b].push_back(c);
        adj[c].push_back(a); adj[c].push_back(b);
        edge_counts[edge_key(a, b)] += 1;
        edge_counts[edge_key(b, c)] += 1;
        edge_counts[edge_key(c, a)] += 1;
    }

    std::vector<uint8_t> pinned(static_cast<size_t>(n_verts), 0);
    if (fixed_mask) {
        for (int32_t i = 0; i < n_verts; ++i) {
            if (fixed_mask[i]) pinned[i] = 1;
        }
    }
    for (const auto& kv : edge_counts) {
        if (kv.second == 1) {
            int32_t u = static_cast<int32_t>(kv.first >> 32);
            int32_t v = static_cast<int32_t>(kv.first & 0xFFFFFFFFu);
            pinned[u] = 1;
            pinned[v] = 1;
        }
    }

    std::vector<int32_t> interior;
    interior.reserve(static_cast<size_t>(n_verts));
    for (int32_t i = 0; i < n_verts; ++i) {
        auto& nbrs = adj[i];
        std::sort(nbrs.begin(), nbrs.end());
        nbrs.erase(std::unique(nbrs.begin(), nbrs.end()), nbrs.end());
        if (!pinned[i] && !nbrs.empty()) {
            interior.push_back(i);
        }
    }
    if (interior.empty()) {
        return 0;
    }

    // Store initial signed area signs.
    std::vector<double> sign0(static_cast<size_t>(n_tris), 0.0);
    for (int32_t t = 0; t < n_tris; ++t) {
        int32_t a = tris[3 * t + 0];
        int32_t b = tris[3 * t + 1];
        int32_t c = tris[3 * t + 2];
        double area = tri_area2(
            verts_inout[2 * a], verts_inout[2 * a + 1],
            verts_inout[2 * b], verts_inout[2 * b + 1],
            verts_inout[2 * c], verts_inout[2 * c + 1]
        );
        sign0[t] = sign_nonzero(area);
    }

    std::vector<double> cand(static_cast<size_t>(n_verts) * 2);
    int32_t accepted_iters = 0;

    for (int32_t iter = 0; iter < max_iters; ++iter) {
        std::copy(verts_inout, verts_inout + static_cast<size_t>(n_verts) * 2, cand.begin());
        bool moved = false;
        for (int32_t idx : interior) {
            const auto& nbrs = adj[idx];
            double sx = 0.0, sy = 0.0;
            for (int32_t nb : nbrs) {
                sx += verts_inout[2 * nb + 0];
                sy += verts_inout[2 * nb + 1];
            }
            double inv = 1.0 / static_cast<double>(nbrs.size());
            double vx = verts_inout[2 * idx + 0];
            double vy = verts_inout[2 * idx + 1];
            double nx = vx + weight * (sx * inv - vx);
            double ny = vy + weight * (sy * inv - vy);
            int32_t xi = static_cast<int32_t>(std::nearbyint(nx));
            int32_t yi = static_cast<int32_t>(std::nearbyint(ny));
            if (xi >= 0 && xi < mask_w && yi >= 0 && yi < mask_h &&
                inside_mask[static_cast<size_t>(yi) * mask_w + xi] > 0) {
                cand[2 * idx + 0] = nx;
                cand[2 * idx + 1] = ny;
                moved = true;
            }
        }
        if (!moved) {
            break;
        }
        bool invalid = false;
        for (int32_t t = 0; t < n_tris; ++t) {
            int32_t a = tris[3 * t + 0];
            int32_t b = tris[3 * t + 1];
            int32_t c = tris[3 * t + 2];
            double area1 = tri_area2(
                cand[2 * a], cand[2 * a + 1],
                cand[2 * b], cand[2 * b + 1],
                cand[2 * c], cand[2 * c + 1]
            );
            if (sign_nonzero(area1) != sign0[t] || std::fabs(area1) <= area_eps) {
                invalid = true;
                break;
            }
        }
        if (invalid) {
            break;
        }
        std::copy(cand.begin(), cand.end(), verts_inout);
        accepted_iters += 1;
    }

    return accepted_iters;
}

int32_t pg_audit_mesh_batch(
    const double* base_verts,
    int32_t n_verts,
    const double* forms,
    int32_t n_forms,
    const int32_t* tris,
    int32_t n_tris,
    const int32_t* edges,
    int32_t n_edges,
    double area_floor_ratio,
    PgFoldFailure* out_fail,
    int32_t max_failures,
    PgAuditSummary* out_summary
) {
    if (!base_verts || !tris || !out_summary || n_verts <= 0 || n_tris <= 0 || n_forms < 0 || n_edges < 0) {
        return -1;
    }

    PgAuditSummary summary{};
    summary.max_stretch_ratio = 1.0;
    summary.min_angle_deg = 180.0;

    std::vector<double> signs(static_cast<size_t>(n_tris));
    std::vector<double> floors(static_cast<size_t>(n_tris));
    std::vector<double> rest_abs_area(static_cast<size_t>(n_tris));

    for (int32_t t = 0; t < n_tris; ++t) {
        int32_t a = tris[3 * t + 0];
        int32_t b = tris[3 * t + 1];
        int32_t c = tris[3 * t + 2];
        if (a < 0 || a >= n_verts || b < 0 || b >= n_verts || c < 0 || c >= n_verts) {
            return -2;
        }
        double ax = base_verts[2 * a], ay = base_verts[2 * a + 1];
        double bx = base_verts[2 * b], by = base_verts[2 * b + 1];
        double cx = base_verts[2 * c], cy = base_verts[2 * c + 1];
        double area = tri_area2(ax, ay, bx, by, cx, cy);
        double aa = std::fabs(area);
        rest_abs_area[t] = aa;
        if (aa < 1e-8) {
            summary.degenerate_rest_count += 1;
        }
        signs[t] = sign_nonzero(area);
        floors[t] = aa * area_floor_ratio;

        // Compute rest minimum interior angle (degrees).
        double l_ab2 = dist2(ax, ay, bx, by);
        double l_bc2 = dist2(bx, by, cx, cy);
        double l_ca2 = dist2(cx, cy, ax, ay);
        double l_ab = std::sqrt(std::max(1e-18, l_ab2));
        double l_bc = std::sqrt(std::max(1e-18, l_bc2));
        double l_ca = std::sqrt(std::max(1e-18, l_ca2));
        auto angle_deg = [](double o2, double u2, double v2, double u, double v) {
            double cos_v = (u2 + v2 - o2) / std::max(1e-18, 2.0 * u * v);
            cos_v = std::max(-1.0, std::min(1.0, cos_v));
            return std::acos(cos_v) * (180.0 / 3.14159265358979323846);
        };
        double min_a = std::min({
            angle_deg(l_bc2, l_ab2, l_ca2, l_ab, l_ca),
            angle_deg(l_ca2, l_ab2, l_bc2, l_ab, l_bc),
            angle_deg(l_ab2, l_bc2, l_ca2, l_bc, l_ca),
        });
        if (min_a < summary.min_angle_deg) {
            summary.min_angle_deg = min_a;
        }
    }

    auto record_failure = [&](int32_t fa, int32_t fb, int32_t t_idx) {
        if (out_fail && summary.recorded_failures < max_failures) {
            out_fail[summary.recorded_failures] = PgFoldFailure{fa, fb, t_idx};
            summary.recorded_failures += 1;
        }
    };

    if (n_forms == 0 || !forms) {
        *out_summary = summary;
        return 0;
    }

    const size_t form_stride = static_cast<size_t>(n_verts) * 2;
    std::vector<double> areas(static_cast<size_t>(n_forms) * static_cast<size_t>(n_tris));

    for (int32_t f = 0; f < n_forms; ++f) {
        const double* pts = forms + static_cast<size_t>(f) * form_stride;
        double* row = areas.data() + static_cast<size_t>(f) * static_cast<size_t>(n_tris);
        for (int32_t t = 0; t < n_tris; ++t) {
            int32_t a = tris[3 * t + 0];
            int32_t b = tris[3 * t + 1];
            int32_t c = tris[3 * t + 2];
            double signed_a = signs[t] * tri_area2(
                pts[2 * a], pts[2 * a + 1],
                pts[2 * b], pts[2 * b + 1],
                pts[2 * c], pts[2 * c + 1]
            );
            row[t] = signed_a;
            if (signed_a <= floors[t]) {
                summary.keyform_fold_count += 1;
                record_failure(f, f, t);
            } else if (rest_abs_area[t] > 1e-8) {
                double ratio = std::max(signed_a / rest_abs_area[t], rest_abs_area[t] / signed_a);
                if (ratio > summary.max_stretch_ratio) {
                    summary.max_stretch_ratio = ratio;
                }
            }
        }
    }

    if (edges && n_edges > 0) {
        for (int32_t e = 0; e < n_edges; ++e) {
            int32_t fi = edges[2 * e + 0];
            int32_t fj = edges[2 * e + 1];
            if (fi < 0 || fi >= n_forms || fj < 0 || fj >= n_forms) {
                return -3;
            }
            const double* pi = forms + static_cast<size_t>(fi) * form_stride;
            const double* pj = forms + static_cast<size_t>(fj) * form_stride;
            const double* ai = areas.data() + static_cast<size_t>(fi) * static_cast<size_t>(n_tris);
            const double* aj = areas.data() + static_cast<size_t>(fj) * static_cast<size_t>(n_tris);

            for (int32_t t = 0; t < n_tris; ++t) {
                if (ai[t] <= floors[t] || aj[t] <= floors[t]) {
                    continue;
                }
                int32_t a = tris[3 * t + 0];
                int32_t b = tris[3 * t + 1];
                int32_t c = tris[3 * t + 2];
                double dax = pj[2 * a] - pi[2 * a], day = pj[2 * a + 1] - pi[2 * a + 1];
                double dbx = pj[2 * b] - pi[2 * b], dby = pj[2 * b + 1] - pi[2 * b + 1];
                double dcx = pj[2 * c] - pi[2 * c], dcy = pj[2 * c + 1] - pi[2 * c + 1];
                double c_coeff = signs[t] * tri_area2(dax, day, dbx, dby, dcx, dcy);
                double b_coeff = aj[t] - ai[t] - c_coeff;
                if (b_coeff < 0.0 && (-b_coeff) < 2.0 * c_coeff) {
                    if (4.0 * c_coeff * (ai[t] - floors[t]) <= b_coeff * b_coeff) {
                        summary.edge_fold_count += 1;
                        record_failure(fi, fj, t);
                    }
                }
            }
        }
    }

    *out_summary = summary;
    return 0;
}

int32_t pg_resample_contour_adaptive(
    const double* poly_in,
    int32_t n_in,
    double min_step,
    double max_step,
    double curvature_gain,
    double* out_pts,
    int32_t max_out
) {
    if (!poly_in || !out_pts || n_in < 3 || max_out < 3 || min_step <= 0.0 || max_step < min_step) {
        return -1;
    }

    // Compute per-vertex turning angle (discrete curvature) and cumulative arc length.
    std::vector<double> turn(static_cast<size_t>(n_in), 0.0);
    std::vector<double> seg_len(static_cast<size_t>(n_in), 0.0);
    for (int32_t i = 0; i < n_in; ++i) {
        int32_t prev = (i - 1 + n_in) % n_in;
        int32_t next = (i + 1) % n_in;
        double vx0 = poly_in[2 * i] - poly_in[2 * prev];
        double vy0 = poly_in[2 * i + 1] - poly_in[2 * prev + 1];
        double vx1 = poly_in[2 * next] - poly_in[2 * i];
        double vy1 = poly_in[2 * next + 1] - poly_in[2 * i + 1];
        double l0 = std::hypot(vx0, vy0);
        double l1 = std::hypot(vx1, vy1);
        seg_len[i] = l1;
        if (l0 > 1e-9 && l1 > 1e-9) {
            double dot = (vx0 * vx1 + vy0 * vy1) / (l0 * l1);
            dot = std::max(-1.0, std::min(1.0, dot));
            turn[i] = std::acos(dot);
        }
    }

    int32_t out_n = 0;
    auto push_pt = [&](double x, double y) -> bool {
        if (out_n >= max_out) return false;
        if (out_n > 0) {
            double dx = x - out_pts[2 * (out_n - 1)];
            double dy = y - out_pts[2 * (out_n - 1) + 1];
            if (dx * dx + dy * dy < (0.25 * min_step) * (0.25 * min_step)) {
                return true;
            }
        }
        out_pts[2 * out_n + 0] = x;
        out_pts[2 * out_n + 1] = y;
        out_n += 1;
        return true;
    };

    for (int32_t i = 0; i < n_in; ++i) {
        int32_t j = (i + 1) % n_in;
        double len = seg_len[i];
        if (len < 1e-9) continue;
        double kappa = 0.5 * (turn[i] + turn[j]);
        double local_step = max_step / (1.0 + curvature_gain * kappa);
        local_step = std::max(min_step, std::min(max_step, local_step));
        int32_t n_sub = std::max(1, static_cast<int32_t>(std::ceil(len / local_step)));
        double x0 = poly_in[2 * i], y0 = poly_in[2 * i + 1];
        double x1 = poly_in[2 * j], y1 = poly_in[2 * j + 1];
        for (int32_t s = 0; s < n_sub; ++s) {
            double t = static_cast<double>(s) / static_cast<double>(n_sub);
            if (!push_pt(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t)) {
                return out_n;
            }
        }
    }
    return out_n;
}

int32_t pg_poisson_disk_sample(
    const uint8_t* mask,
    const float* dist_field,
    int32_t w,
    int32_t h,
    double radius,
    double min_edge_margin,
    uint32_t seed,
    double* out_pts,
    int32_t max_out
) {
    if (!mask || !out_pts || w <= 0 || h <= 0 || radius <= 0.5 || max_out <= 0) {
        return -1;
    }
    const double cell = radius / std::sqrt(2.0);
    const int32_t gw = std::max(1, static_cast<int32_t>(std::ceil(w / cell)));
    const int32_t gh = std::max(1, static_cast<int32_t>(std::ceil(h / cell)));
    std::vector<int32_t> grid(static_cast<size_t>(gw) * static_cast<size_t>(gh), -1);

    auto valid_point = [&](double x, double y) -> bool {
        int32_t xi = static_cast<int32_t>(std::floor(x));
        int32_t yi = static_cast<int32_t>(std::floor(y));
        if (xi < 0 || xi >= w || yi < 0 || yi >= h) return false;
        size_t idx = static_cast<size_t>(yi) * static_cast<size_t>(w) + static_cast<size_t>(xi);
        if (mask[idx] == 0) return false;
        if (dist_field && static_cast<double>(dist_field[idx]) < min_edge_margin) return false;
        return true;
    };

    const double r2 = radius * radius;
    auto fits = [&](double x, double y) -> bool {
        int32_t cx = std::min(gw - 1, std::max(0, static_cast<int32_t>(x / cell)));
        int32_t cy = std::min(gh - 1, std::max(0, static_cast<int32_t>(y / cell)));
        for (int32_t ny = std::max(0, cy - 2); ny <= std::min(gh - 1, cy + 2); ++ny) {
            for (int32_t nx = std::max(0, cx - 2); nx <= std::min(gw - 1, cx + 2); ++nx) {
                int32_t pid = grid[static_cast<size_t>(ny) * gw + nx];
                if (pid >= 0) {
                    if (dist2(x, y, out_pts[2 * pid], out_pts[2 * pid + 1]) < r2) {
                        return false;
                    }
                }
            }
        }
        return true;
    };

    int32_t count = 0;
    std::vector<int32_t> active;
    auto add_point = [&](double x, double y) -> bool {
        if (count >= max_out) return false;
        int32_t cx = std::min(gw - 1, std::max(0, static_cast<int32_t>(x / cell)));
        int32_t cy = std::min(gh - 1, std::max(0, static_cast<int32_t>(y / cell)));
        grid[static_cast<size_t>(cy) * gw + cx] = count;
        out_pts[2 * count + 0] = x;
        out_pts[2 * count + 1] = y;
        active.push_back(count);
        count += 1;
        return true;
    };

    XorShift32 rng(seed);
    // Seed scan across coarse stride so disconnected components are all populated.
    int32_t stride = std::max(1, static_cast<int32_t>(std::floor(radius)));
    for (int32_t sy = stride / 2; sy < h && count < max_out; sy += stride) {
        for (int32_t sx = stride / 2; sx < w && count < max_out; sx += stride) {
            double x = sx + 0.5;
            double y = sy + 0.5;
            if (!valid_point(x, y) || !fits(x, y)) continue;
            add_point(x, y);

            while (!active.empty() && count < max_out) {
                size_t pick = static_cast<size_t>(rng.next() % active.size());
                int32_t base_id = active[pick];
                double bx = out_pts[2 * base_id];
                double by = out_pts[2 * base_id + 1];
                bool found = false;
                for (int32_t k = 0; k < 24; ++k) {
                    double ang = rng.uniform01() * 6.2831853071795864769;
                    double rad = radius * (1.0 + rng.uniform01());
                    double nx = bx + std::cos(ang) * rad;
                    double ny = by + std::sin(ang) * rad;
                    if (valid_point(nx, ny) && fits(nx, ny)) {
                        add_point(nx, ny);
                        found = true;
                        break;
                    }
                }
                if (!found) {
                    active[pick] = active.back();
                    active.pop_back();
                }
            }
        }
    }
    return count;
}

int32_t pg_delaunay_triangulate(
    const double* pts,
    int32_t n_pts,
    int32_t* out_tris,
    int32_t max_tris
) {
    if (!pts || !out_tris || n_pts < 3 || max_tris <= 0) {
        return -1;
    }

    std::vector<double> px(static_cast<size_t>(n_pts) + 3);
    std::vector<double> py(static_cast<size_t>(n_pts) + 3);
    double min_x = std::numeric_limits<double>::max();
    double max_x = std::numeric_limits<double>::lowest();
    double min_y = min_x, max_y = max_x;
    for (int32_t i = 0; i < n_pts; ++i) {
        px[i] = pts[2 * i + 0];
        py[i] = pts[2 * i + 1];
        min_x = std::min(min_x, px[i]);
        max_x = std::max(max_x, px[i]);
        min_y = std::min(min_y, py[i]);
        max_y = std::max(max_y, py[i]);
    }
    double dx = std::max(1.0, max_x - min_x);
    double dy = std::max(1.0, max_y - min_y);
    double dmax = std::max(dx, dy);
    double mid_x = 0.5 * (min_x + max_x);
    double mid_y = 0.5 * (min_y + max_y);

    // Super-triangle vertices at indices n_pts, n_pts+1, n_pts+2.
    int32_t s0 = n_pts, s1 = n_pts + 1, s2 = n_pts + 2;
    px[s0] = mid_x - 20.0 * dmax; py[s0] = mid_y - 2.0 * dmax;
    px[s1] = mid_x + 20.0 * dmax; py[s1] = mid_y - 2.0 * dmax;
    px[s2] = mid_x;               py[s2] = mid_y + 20.0 * dmax;

    std::vector<Tri> tris;
    tris.reserve(static_cast<size_t>(n_pts) * 2 + 8);
    Tri st{s0, s1, s2, 0.0, 0.0, 0.0, true};
    compute_circumcircle(px, py, st);
    tris.push_back(st);

    std::vector<std::pair<int32_t, int32_t>> poly_edges;
    for (int32_t i = 0; i < n_pts; ++i) {
        double x = px[i], y = py[i];
        poly_edges.clear();

        for (auto& t : tris) {
            if (!t.valid) continue;
            if (dist2(x, y, t.ccx, t.ccy) <= t.ccr2 + 1e-10) {
                t.valid = false;
                poly_edges.emplace_back(t.a, t.b);
                poly_edges.emplace_back(t.b, t.c);
                poly_edges.emplace_back(t.c, t.a);
            }
        }

        // Remove bad triangles in-place.
        tris.erase(
            std::remove_if(tris.begin(), tris.end(), [](const Tri& t) { return !t.valid; }),
            tris.end()
        );

        // Keep only boundary edges (edges appearing once, undirected).
        std::unordered_map<uint64_t, int32_t> counts;
        counts.reserve(poly_edges.size() * 2);
        for (const auto& e : poly_edges) {
            counts[edge_key(e.first, e.second)] += 1;
        }
        for (const auto& e : poly_edges) {
            if (counts[edge_key(e.first, e.second)] == 1) {
                Tri nt{e.first, e.second, i, 0.0, 0.0, 0.0, true};
                if (tri_area2(px[nt.a], py[nt.a], px[nt.b], py[nt.b], px[nt.c], py[nt.c]) < 0.0) {
                    std::swap(nt.b, nt.c);
                }
                if (compute_circumcircle(px, py, nt)) {
                    tris.push_back(nt);
                }
            }
        }
    }

    int32_t out_n = 0;
    for (const auto& t : tris) {
        if (!t.valid || t.a >= n_pts || t.b >= n_pts || t.c >= n_pts) {
            continue;
        }
        double area = tri_area2(px[t.a], py[t.a], px[t.b], py[t.b], px[t.c], py[t.c]);
        if (std::fabs(area) <= 1e-9) continue;
        if (out_n >= max_tris) break;
        if (area < 0.0) {
            out_tris[3 * out_n + 0] = t.a;
            out_tris[3 * out_n + 1] = t.c;
            out_tris[3 * out_n + 2] = t.b;
        } else {
            out_tris[3 * out_n + 0] = t.a;
            out_tris[3 * out_n + 1] = t.b;
            out_tris[3 * out_n + 2] = t.c;
        }
        out_n += 1;
    }
    return out_n;
}

}  // extern "C"
