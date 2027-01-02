// Pixel + vector hybrid geometry primitives (ABI v2).
// Wraps Clipper2 (BSL-1.0, Angus Johnson) polygon boolean / offset / point-in-polygon
// with C++17 Schneider cubic Bezier fitting and vector-constrained mesh filtering.
#include "pygmalion_core.h"

#include "clipper2/clipper.h"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <limits>
#include <vector>

using Clipper2Lib::ClipType;
using Clipper2Lib::EndType;
using Clipper2Lib::FillRule;
using Clipper2Lib::JoinType;
using Clipper2Lib::PathD;
using Clipper2Lib::PathsD;
using Clipper2Lib::PointD;

namespace {

constexpr double kMaxCoord = 1.0e9;  // safe under 10^precision (precision <= 8) scaling

bool valid_coord(double v) {
    return std::isfinite(v) && std::fabs(v) <= kMaxCoord;
}

int32_t decode_paths(
    const double* xy,
    const int32_t* ring_lengths,
    int32_t n_rings,
    PathsD& out,
    int32_t& total_verts
) {
    total_verts = 0;
    out.clear();
    if (n_rings < 0 || n_rings > 1000000) return -1;
    if (n_rings == 0) return 0;
    if (!ring_lengths) return -1;
    int64_t sum = 0;
    for (int32_t r = 0; r < n_rings; ++r) {
        int32_t n = ring_lengths[r];
        if (n < 3 || n > 10000000) return -2;
        sum += n;
        if (sum > 50000000LL) return -2;
    }
    if (!xy) return -1;
    total_verts = static_cast<int32_t>(sum);
    out.reserve(static_cast<size_t>(n_rings));
    int64_t off = 0;
    for (int32_t r = 0; r < n_rings; ++r) {
        int32_t n = ring_lengths[r];
        PathD path;
        path.reserve(static_cast<size_t>(n));
        for (int32_t i = 0; i < n; ++i) {
            double x = xy[2 * (off + i)];
            double y = xy[2 * (off + i) + 1];
            if (!valid_coord(x) || !valid_coord(y)) return -3;
            path.emplace_back(x, y);
        }
        out.push_back(std::move(path));
        off += n;
    }
    return 0;
}

bool valid_fill_rule(int32_t fill_rule) {
    return fill_rule >= 0 && fill_rule <= 3;
}

FillRule to_fill_rule(int32_t fill_rule) {
    switch (fill_rule) {
        case 0: return FillRule::NonZero;
        case 1: return FillRule::EvenOdd;
        case 2: return FillRule::Positive;
        default: return FillRule::Negative;
    }
}

int32_t write_rings(
    const PathsD& rings,
    double* out_xy,
    int32_t max_out_verts,
    int32_t* out_ring_lengths,
    int32_t max_out_rings,
    int32_t* out_total_verts
) {
    int64_t total = 0;
    for (const auto& r : rings) total += static_cast<int64_t>(r.size());
    if (rings.size() > 1000000 || total > 50000000LL) return -4;
    int32_t nr = static_cast<int32_t>(rings.size());
    int32_t tot = static_cast<int32_t>(total);
    if (out_total_verts) *out_total_verts = tot;

    // Query mode: caller omits output buffers to size allocations first.
    if (out_xy == nullptr || out_ring_lengths == nullptr) {
        return nr;
    }
    if (nr > max_out_rings || tot > max_out_verts) return -4;

    int32_t off = 0;
    for (int32_t i = 0; i < nr; ++i) {
        const auto& r = rings[static_cast<size_t>(i)];
        int32_t n = static_cast<int32_t>(r.size());
        out_ring_lengths[i] = n;
        for (int32_t j = 0; j < n; ++j) {
            out_xy[2 * (off + j)] = r[static_cast<size_t>(j)].x;
            out_xy[2 * (off + j) + 1] = r[static_cast<size_t>(j)].y;
        }
        off += n;
    }
    return nr;
}

void bbox_of_paths(const PathsD& paths, double& x0, double& y0, double& x1, double& y1) {
    x0 = y0 = std::numeric_limits<double>::infinity();
    x1 = y1 = -std::numeric_limits<double>::infinity();
    for (const auto& r : paths) {
        for (const auto& p : r) {
            x0 = std::min(x0, p.x);
            y0 = std::min(y0, p.y);
            x1 = std::max(x1, p.x);
            y1 = std::max(y1, p.y);
        }
    }
}

// ------------------------- Cubic Bezier (Schneider) ------------------------

struct V2 {
    double x = 0.0;
    double y = 0.0;
};

V2 operator+(V2 a, V2 b) { return {a.x + b.x, a.y + b.y}; }
V2 operator-(V2 a, V2 b) { return {a.x - b.x, a.y - b.y}; }
V2 operator*(V2 a, double s) { return {a.x * s, a.y * s}; }
double dot(V2 a, V2 b) { return a.x * b.x + a.y * b.y; }
double norm(V2 a) { return std::sqrt(dot(a, a)); }

V2 normalize_safe(V2 v, V2 fallback) {
    double l = norm(v);
    if (l < 1e-12 || !std::isfinite(l)) return fallback;
    return {v.x / l, v.y / l};
}

V2 eval_cubic(const double* b, double t) {
    double mt = 1.0 - t;
    double w0 = mt * mt * mt;
    double w1 = 3.0 * mt * mt * t;
    double w2 = 3.0 * mt * t * t;
    double w3 = t * t * t;
    return {
        w0 * b[0] + w1 * b[2] + w2 * b[4] + w3 * b[6],
        w0 * b[1] + w1 * b[3] + w2 * b[5] + w3 * b[7],
    };
}

V2 eval_cubic_deriv(const double* b, double t) {
    double mt = 1.0 - t;
    return {
        3.0 * mt * mt * (b[2] - b[0]) + 6.0 * mt * t * (b[4] - b[2]) + 3.0 * t * t * (b[6] - b[4]),
        3.0 * mt * mt * (b[3] - b[1]) + 6.0 * mt * t * (b[5] - b[3]) + 3.0 * t * t * (b[7] - b[5]),
    };
}

V2 eval_cubic_second(const double* b, double t) {
    double mt = 1.0 - t;
    return {
        6.0 * mt * (b[4] - 2.0 * b[2] + b[0]) + 6.0 * t * (b[6] - 2.0 * b[4] + b[2]),
        6.0 * mt * (b[5] - 2.0 * b[3] + b[1]) + 6.0 * t * (b[7] - 2.0 * b[5] + b[3]),
    };
}

// Minimum squared Euclidean distance from p to cubic segment (coarse bracket + ternary refinement).
double dist_sq_point_to_cubic(V2 p, const double* b, double hint_u) {
    auto f = [&](double u) {
        V2 q = eval_cubic(b, u);
        V2 d = q - p;
        return dot(d, d);
    };
    double best_u = std::max(0.0, std::min(1.0, hint_u));
    double best_v = f(best_u);
    const int kSamples = 24;
    double s_u = 0.0, s_v = 1e30;
    for (int k = 0; k <= kSamples; ++k) {
        double u = static_cast<double>(k) / static_cast<double>(kSamples);
        double v = f(u);
        if (v < s_v) { s_v = v; s_u = u; }
    }
    if (s_v < best_v) { best_v = s_v; best_u = s_u; }
    double lo = std::max(0.0, best_u - 1.0 / kSamples);
    double hi = std::min(1.0, best_u + 1.0 / kSamples);
    for (int it = 0; it < 24; ++it) {
        double m1 = lo + (hi - lo) / 3.0;
        double m2 = hi - (hi - lo) / 3.0;
        if (f(m1) < f(m2)) hi = m2; else lo = m1;
    }
    double u = 0.5 * (lo + hi);
    best_v = std::min(best_v, f(u));
    return best_v;
}

void generate_bezier(
    const std::vector<V2>& pts,
    size_t first,
    size_t last,
    const std::vector<double>& u,
    V2 t_start_fwd,
    V2 t_end_fwd,
    double b[8]
) {
    V2 p0 = pts[first];
    V2 p3 = pts[last];
    b[0] = p0.x; b[1] = p0.y;
    b[6] = p3.x; b[7] = p3.y;
    size_t n = last - first;  // number of spans
    if (n == 0) {
        b[2] = b[4] = p0.x; b[3] = b[5] = p0.y;
        return;
    }
    if (n == 1) {
        V2 d = p3 - p0;
        b[2] = p0.x + d.x / 3.0; b[3] = p0.y + d.y / 3.0;
        b[4] = p0.x + 2.0 * d.x / 3.0; b[5] = p0.y + 2.0 * d.y / 3.0;
        return;
    }

    double c00 = 0.0, c01 = 0.0, c11 = 0.0, x0 = 0.0, x1 = 0.0;
    for (size_t i = 0; i <= n; ++i) {
        double t = u[i];
        double mt = 1.0 - t;
        double b0 = mt * mt * mt;
        double b1 = 3.0 * mt * mt * t;
        double b2 = 3.0 * mt * t * t;
        double b3 = t * t * t;
        V2 a1 = t_start_fwd * b1;
        V2 a2 = (t_end_fwd * -1.0) * b2;
        V2 tmp = pts[first + i] - (p0 * (b0 + b1) + p3 * (b2 + b3));
        c00 += dot(a1, a1);
        c01 += dot(a1, a2);
        c11 += dot(a2, a2);
        x0 += dot(a1, tmp);
        x1 += dot(a2, tmp);
    }

    double seg_len = norm(p3 - p0);
    double alpha1 = seg_len / 3.0;
    double alpha2 = seg_len / 3.0;
    double det = c00 * c11 - c01 * c01;
    if (std::fabs(det) > 1e-12) {
        alpha1 = (x0 * c11 - x1 * c01) / det;
        alpha2 = (c00 * x1 - c01 * x0) / det;
    }
    double min_a = seg_len * 0.01;
    double max_a = std::max(seg_len * 3.0, 1e-3);
    if (!std::isfinite(alpha1) || alpha1 < min_a) alpha1 = seg_len / 3.0;
    if (!std::isfinite(alpha2) || alpha2 < min_a) alpha2 = seg_len / 3.0;
    alpha1 = std::max(min_a, std::min(max_a, alpha1));
    alpha2 = std::max(min_a, std::min(max_a, alpha2));

    V2 c1 = p0 + t_start_fwd * alpha1;
    V2 c2 = p3 - t_end_fwd * alpha2;
    b[2] = c1.x; b[3] = c1.y;
    b[4] = c2.x; b[5] = c2.y;
}

std::vector<double> chord_length_parameterize(
    const std::vector<V2>& pts, size_t first, size_t last
) {
    size_t n = last - first;
    std::vector<double> u(n + 1, 0.0);
    for (size_t i = 1; i <= n; ++i) {
        u[i] = u[i - 1] + norm(pts[first + i] - pts[first + i - 1]);
    }
    double total = u[n];
    if (total < 1e-12) {
        for (size_t i = 1; i <= n; ++i) u[i] = static_cast<double>(i) / static_cast<double>(n);
    } else {
        for (size_t i = 1; i <= n; ++i) u[i] /= total;
    }
    return u;
}

std::vector<double> reparameterize(
    const double* b, const std::vector<V2>& pts, size_t first, size_t last,
    const std::vector<double>& u_old
) {
    size_t n = last - first;
    std::vector<double> u_new(n + 1, 0.0);
    u_new[0] = 0.0;
    u_new[n] = 1.0;
    for (size_t i = 1; i < n; ++i) {
        double u = u_old[i];
        V2 diff = eval_cubic(b, u) - pts[first + i];
        V2 q1 = eval_cubic_deriv(b, u);
        V2 q2 = eval_cubic_second(b, u);
        double num = dot(diff, q1);
        double den = dot(q1, q1) + dot(diff, q2);
        double un = (std::fabs(den) > 1e-12) ? (u - num / den) : u;
        if (!std::isfinite(un)) un = u;
        u_new[i] = std::max(u_new[i - 1], std::min(1.0, un));
    }
    return u_new;
}

// Returns max squared distance from interior data points to curve and split index.
double max_error_geometric(
    const double* b, const std::vector<V2>& pts, size_t first, size_t last,
    const std::vector<double>& u, size_t& split_idx
) {
    double max_err = 0.0;
    split_idx = (first + last) / 2;
    if (last <= first + 1) return 0.0;
    for (size_t i = first + 1; i < last; ++i) {
        double d2 = dist_sq_point_to_cubic(pts[i], b, u[i - first]);
        if (d2 > max_err) {
            max_err = d2;
            split_idx = i;
        }
    }
    if (split_idx <= first || split_idx >= last) split_idx = (first + last) / 2;
    return max_err;
}

void fit_cubic(
    const std::vector<V2>& pts,
    size_t first,
    size_t last,
    V2 t_start_fwd,
    V2 t_end_fwd,
    double error_sq,
    int max_reparam,
    std::vector<std::array<double, 8>>& out,
    int depth
) {
    if (last <= first) return;
    if (last - first == 1) {
        double b[8];
        generate_bezier(pts, first, last, {0.0, 1.0}, t_start_fwd, t_end_fwd, b);
        out.push_back({b[0], b[1], b[2], b[3], b[4], b[5], b[6], b[7]});
        return;
    }

    std::vector<double> u = chord_length_parameterize(pts, first, last);
    double b[8];
    generate_bezier(pts, first, last, u, t_start_fwd, t_end_fwd, b);
    size_t split_idx = (first + last) / 2;
    double err = max_error_geometric(b, pts, first, last, u, split_idx);

    if (err > error_sq) {
        int iters = std::max(0, std::min(max_reparam, 16));
        for (int k = 0; k < iters; ++k) {
            u = reparameterize(b, pts, first, last, u);
            generate_bezier(pts, first, last, u, t_start_fwd, t_end_fwd, b);
            err = max_error_geometric(b, pts, first, last, u, split_idx);
            if (err <= error_sq) break;
        }
    }

    if (err <= error_sq || depth >= 48) {
        out.push_back({b[0], b[1], b[2], b[3], b[4], b[5], b[6], b[7]});
        return;
    }

    if (split_idx <= first + 0 || split_idx >= last) split_idx = (first + last) / 2;
    size_t center = split_idx;
    V2 v_center = normalize_safe(pts[center + 1] - pts[center - 1], t_start_fwd);
    // Ensure exact shared endpoint at center regardless of floating path.
    fit_cubic(pts, first, center, t_start_fwd, v_center, error_sq, max_reparam, out, depth + 1);
    fit_cubic(pts, center, last, v_center, t_end_fwd, error_sq, max_reparam, out, depth + 1);
}

}  // namespace

extern "C" {

int32_t pg_polygon_simplify(
    const double* pts,
    int32_t n_pts,
    double epsilon,
    double* out_pts,
    int32_t max_out
) {
    if (!pts || !out_pts || n_pts < 3 || epsilon < 0.0 || !std::isfinite(epsilon) || max_out < 3) {
        return -1;
    }
    try {
        PathD clean;
        clean.reserve(static_cast<size_t>(n_pts));
        for (int32_t i = 0; i < n_pts; ++i) {
            double x = pts[2 * i], y = pts[2 * i + 1];
            if (!valid_coord(x) || !valid_coord(y)) return -3;
            if (!clean.empty()) {
                double dx = x - clean.back().x, dy = y - clean.back().y;
                if (dx * dx + dy * dy < 1e-12) continue;
            }
            clean.emplace_back(x, y);
        }
        if (clean.size() > 1) {
            double dx = clean.front().x - clean.back().x;
            double dy = clean.front().y - clean.back().y;
            if (dx * dx + dy * dy < 1e-12) clean.pop_back();
        }
        if (clean.size() < 3) return -2;

        PathD trimmed = Clipper2Lib::TrimCollinear(clean, false);
        if (trimmed.size() < 3) trimmed = clean;

        PathD result = trimmed;
        if (epsilon > 0.0 && trimmed.size() >= 4) {
            size_t n = trimmed.size();
            size_t k_far = 1;
            double best_d2 = -1.0;
            for (size_t i = 1; i < n; ++i) {
                double dx = trimmed[i].x - trimmed[0].x;
                double dy = trimmed[i].y - trimmed[0].y;
                double d2 = dx * dx + dy * dy;
                if (d2 > best_d2) { best_d2 = d2; k_far = i; }
            }
            PathD c1(trimmed.begin(), trimmed.begin() + static_cast<ptrdiff_t>(k_far + 1));
            PathD c2(trimmed.begin() + static_cast<ptrdiff_t>(k_far), trimmed.end());
            c2.push_back(trimmed[0]);
            PathD r1 = Clipper2Lib::RamerDouglasPeucker<double>(c1, epsilon);
            PathD r2 = Clipper2Lib::RamerDouglasPeucker<double>(c2, epsilon);
            result.clear();
            for (size_t i = 0; i + 1 < r1.size(); ++i) result.push_back(r1[i]);
            for (size_t i = 0; i + 1 < r2.size(); ++i) result.push_back(r2[i]);
            if (result.size() < 3) result = trimmed;
        }

        if (static_cast<int32_t>(result.size()) > max_out) return -4;
        for (size_t i = 0; i < result.size(); ++i) {
            out_pts[2 * i] = result[i].x;
            out_pts[2 * i + 1] = result[i].y;
        }
        return static_cast<int32_t>(result.size());
    } catch (...) {
        return -99;
    }
}

int32_t pg_polygons_boolean(
    const double* xy_a,
    const int32_t* ring_lengths_a,
    int32_t n_rings_a,
    const double* xy_b,
    const int32_t* ring_lengths_b,
    int32_t n_rings_b,
    int32_t op,
    int32_t fill_rule,
    int32_t precision,
    double* out_xy,
    int32_t max_out_verts,
    int32_t* out_ring_lengths,
    int32_t max_out_rings,
    int32_t* out_total_verts
) {
    if (op < 0 || op > 3 || !valid_fill_rule(fill_rule) || precision < 0 || precision > 8) {
        return -1;
    }
    try {
        PathsD subject, clip;
        int32_t ta = 0, tb = 0;
        int32_t rc = decode_paths(xy_a, ring_lengths_a, n_rings_a, subject, ta);
        if (rc != 0) return rc;
        rc = decode_paths(xy_b, ring_lengths_b, n_rings_b, clip, tb);
        if (rc != 0) return rc;
        ClipType ct = ClipType::Union;
        if (op == 1) ct = ClipType::Intersection;
        else if (op == 2) ct = ClipType::Difference;
        else if (op == 3) ct = ClipType::Xor;

        PathsD sol = Clipper2Lib::BooleanOp(ct, to_fill_rule(fill_rule), subject, clip, precision);
        return write_rings(sol, out_xy, max_out_verts, out_ring_lengths, max_out_rings, out_total_verts);
    } catch (...) {
        return -99;
    }
}

int32_t pg_polygons_offset(
    const double* xy,
    const int32_t* ring_lengths,
    int32_t n_rings,
    double delta,
    int32_t join_type,
    double miter_limit,
    int32_t fill_rule,
    double* out_xy,
    int32_t max_out_verts,
    int32_t* out_ring_lengths,
    int32_t max_out_rings,
    int32_t* out_total_verts
) {
    if (!std::isfinite(delta) || std::fabs(delta) > 1e7 ||
        join_type < 0 || join_type > 3 || !valid_fill_rule(fill_rule) ||
        !std::isfinite(miter_limit) || miter_limit <= 0.0) {
        return -1;
    }
    try {
        PathsD paths;
        int32_t tot = 0;
        int32_t rc = decode_paths(xy, ring_lengths, n_rings, paths, tot);
        if (rc != 0) return rc;
        if (paths.empty()) return 0;

        JoinType jt = JoinType::Round;
        if (join_type == 1) jt = JoinType::Miter;
        else if (join_type == 2) jt = JoinType::Square;
        else if (join_type == 3) jt = JoinType::Bevel;

        PathsD sol = Clipper2Lib::InflatePaths(
            paths, delta, jt, EndType::Polygon, std::max(1.0, miter_limit), 3, 0.0);
        return write_rings(sol, out_xy, max_out_verts, out_ring_lengths, max_out_rings, out_total_verts);
    } catch (...) {
        return -99;
    }
}

int32_t pg_polygon_topology(
    const double* xy,
    const int32_t* ring_lengths,
    int32_t total_rings,
    const int32_t* part_ring_offsets,
    int32_t n_parts,
    double area_eps,
    double contact_tol,
    double* out_areas,
    double* out_inter_area,
    double* out_overlap_ratio,
    int32_t* out_relation
) {
    if (!xy && total_rings > 0) return -1;
    if (!ring_lengths || !part_ring_offsets || n_parts <= 0 || n_parts > 10000 ||
        !out_areas || !out_inter_area || !out_overlap_ratio || !out_relation ||
        !std::isfinite(area_eps) || area_eps < 0.0 ||
        !std::isfinite(contact_tol) || contact_tol < 0.0) {
        return -1;
    }
    try {
        if (part_ring_offsets[0] != 0 || part_ring_offsets[n_parts] != total_rings) return -2;
        for (int32_t i = 0; i < n_parts; ++i) {
            if (part_ring_offsets[i] > part_ring_offsets[i + 1]) return -2;
        }

        std::vector<PathsD> polys(static_cast<size_t>(n_parts));
        std::vector<double> areas(static_cast<size_t>(n_parts), 0.0);
        std::vector<double> bx0(n_parts), by0(n_parts), bx1(n_parts), by1(n_parts);

        // Compute vertex offsets for all rings once.
        std::vector<int64_t> vert_offsets(static_cast<size_t>(total_rings + 1), 0);
        for (int32_t r = 0; r < total_rings; ++r) {
            if (ring_lengths[r] < 3 || ring_lengths[r] > 10000000) return -2;
            vert_offsets[static_cast<size_t>(r + 1)] =
                vert_offsets[static_cast<size_t>(r)] + ring_lengths[r];
        }
        if (vert_offsets[static_cast<size_t>(total_rings)] > 50000000LL) return -2;

        for (int32_t p = 0; p < n_parts; ++p) {
            int32_t r_begin = part_ring_offsets[p];
            int32_t r_end = part_ring_offsets[p + 1];
            PathsD raw;
            for (int32_t r = r_begin; r < r_end; ++r) {
                int64_t vo = vert_offsets[static_cast<size_t>(r)];
                int32_t n = ring_lengths[r];
                PathD path;
                path.reserve(static_cast<size_t>(n));
                for (int32_t k = 0; k < n; ++k) {
                    double x = xy[2 * (vo + k)];
                    double y = xy[2 * (vo + k) + 1];
                    if (!valid_coord(x) || !valid_coord(y)) return -3;
                    path.emplace_back(x, y);
                }
                raw.push_back(std::move(path));
            }
            PathsD clean = raw.empty()
                ? PathsD()
                : Clipper2Lib::Union(raw, FillRule::NonZero, 3);
            double a = std::fabs(Clipper2Lib::Area(clean));
            areas[static_cast<size_t>(p)] = a;
            out_areas[p] = a;
            polys[static_cast<size_t>(p)] = std::move(clean);
            bbox_of_paths(polys[static_cast<size_t>(p)], bx0[p], by0[p], bx1[p], by1[p]);
        }

        for (int32_t i = 0; i < n_parts; ++i) {
            int32_t diag = i * n_parts + i;
            out_inter_area[diag] = areas[static_cast<size_t>(i)];
            out_overlap_ratio[diag] = 1.0;
            out_relation[diag] = 5;
            for (int32_t j = i + 1; j < n_parts; ++j) {
                int32_t ij = i * n_parts + j;
                int32_t ji = j * n_parts + i;
                const PathsD& pi = polys[static_cast<size_t>(i)];
                const PathsD& pj = polys[static_cast<size_t>(j)];
                if (pi.empty() || pj.empty()) {
                    out_inter_area[ij] = out_inter_area[ji] = 0.0;
                    out_overlap_ratio[ij] = out_overlap_ratio[ji] = 0.0;
                    out_relation[ij] = out_relation[ji] = 0;
                    continue;
                }

                double inter = std::fabs(Clipper2Lib::Area(
                    Clipper2Lib::Intersect(pi, pj, FillRule::NonZero, 3)));
                out_inter_area[ij] = out_inter_area[ji] = inter;
                out_overlap_ratio[ij] = areas[static_cast<size_t>(i)] > 1e-9
                    ? inter / areas[static_cast<size_t>(i)] : 0.0;
                out_overlap_ratio[ji] = areas[static_cast<size_t>(j)] > 1e-9
                    ? inter / areas[static_cast<size_t>(j)] : 0.0;

                bool assigned = false;
                if (areas[static_cast<size_t>(i)] > area_eps && areas[static_cast<size_t>(j)] > area_eps) {
                    double diff_ij = std::fabs(Clipper2Lib::Area(
                        Clipper2Lib::Difference(pi, pj, FillRule::NonZero, 3)));
                    double diff_ji = std::fabs(Clipper2Lib::Area(
                        Clipper2Lib::Difference(pj, pi, FillRule::NonZero, 3)));
                    bool i_in_j = diff_ij <= area_eps;
                    bool j_in_i = diff_ji <= area_eps;
                    if (i_in_j && !j_in_i) {
                        out_relation[ij] = 2;  // i inside j
                        out_relation[ji] = 1;  // j contains i
                        assigned = true;
                    } else if (j_in_i && !i_in_j) {
                        out_relation[ij] = 1;  // i contains j
                        out_relation[ji] = 2;  // j inside i
                        assigned = true;
                    }
                }
                if (!assigned && inter > area_eps) {
                    out_relation[ij] = out_relation[ji] = 3;
                    assigned = true;
                }
                if (!assigned) {
                    bool near = (bx0[i] - contact_tol <= bx1[j]) && (bx0[j] - contact_tol <= bx1[i]) &&
                                (by0[i] - contact_tol <= by1[j]) && (by0[j] - contact_tol <= by1[i]);
                    bool touching = false;
                    if (near && contact_tol > 0.0) {
                        PathsD infl = Clipper2Lib::InflatePaths(
                            pi, contact_tol, JoinType::Round, EndType::Polygon, 2.0, 3);
                        if (!infl.empty()) {
                            double ta = std::fabs(Clipper2Lib::Area(
                                Clipper2Lib::Intersect(infl, pj, FillRule::NonZero, 3)));
                            touching = ta > 1e-6;
                        }
                    }
                    out_relation[ij] = out_relation[ji] = touching ? 4 : 0;
                }
            }
        }
        return 0;
    } catch (...) {
        return -99;
    }
}

int32_t pg_fit_bezier(
    const double* pts,
    int32_t n_pts,
    int32_t is_closed,
    double max_error,
    int32_t max_iterations,
    double* out_beziers,
    int32_t max_segments
) {
    if (!pts || !out_beziers || max_error <= 0.0 || !std::isfinite(max_error) || max_segments <= 0) {
        return -1;
    }
    int min_pts = is_closed ? 3 : 2;
    if (n_pts < min_pts) return -1;
    if (max_error > 1e6) return -1;
    try {
        std::vector<V2> clean;
        clean.reserve(static_cast<size_t>(n_pts) + 1);
        for (int32_t i = 0; i < n_pts; ++i) {
            double x = pts[2 * i], y = pts[2 * i + 1];
            if (!valid_coord(x) || !valid_coord(y)) return -3;
            if (!clean.empty()) {
                double dx = x - clean.back().x, dy = y - clean.back().y;
                if (dx * dx + dy * dy < 1e-12) continue;
            }
            clean.push_back({x, y});
        }
        if (is_closed && clean.size() > 1) {
            double dx = clean.front().x - clean.back().x;
            double dy = clean.front().y - clean.back().y;
            if (dx * dx + dy * dy < 1e-12) clean.pop_back();
        }
        if (static_cast<int>(clean.size()) < min_pts) return -2;

        std::vector<std::array<double, 8>> segs;
        double error_sq = max_error * max_error;
        if (is_closed) {
            size_t n = clean.size();
            std::vector<V2> loop(clean);
            loop.push_back(clean[0]);
            V2 t0 = normalize_safe(clean[1] - clean[n - 1], clean[1] - clean[0]);
            fit_cubic(loop, 0, n, t0, t0, error_sq, max_iterations, segs, 0);
        } else {
            size_t m = clean.size();
            V2 ts = normalize_safe(clean[1] - clean[0], {1.0, 0.0});
            V2 te = normalize_safe(clean[m - 1] - clean[m - 2], ts);
            fit_cubic(clean, 0, m - 1, ts, te, error_sq, max_iterations, segs, 0);
        }
        if (segs.empty()) return -99;
        if (static_cast<int32_t>(segs.size()) > max_segments) return -4;

        for (size_t s = 0; s < segs.size(); ++s) {
            double* dst = out_beziers + 8 * s;
            for (int k = 0; k < 8; ++k) dst[k] = segs[s][static_cast<size_t>(k)];
        }
        return static_cast<int32_t>(segs.size());
    } catch (...) {
        return -99;
    }
}

namespace {

bool point_inside_multi(
    const PointD& pt,
    const std::vector<PathD>& rings,
    const std::vector<int>& signs,
    bool even_odd
) {
    if (even_odd) {
        bool inside = false;
        for (const auto& r : rings) {
            Clipper2Lib::PointInPolygonResult res = Clipper2Lib::PointInPolygon(pt, r);
            if (res == Clipper2Lib::PointInPolygonResult::IsOn) return true;
            if (res == Clipper2Lib::PointInPolygonResult::IsInside) inside = !inside;
        }
        return inside;
    }
    int winding = 0;
    for (size_t k = 0; k < rings.size(); ++k) {
        Clipper2Lib::PointInPolygonResult res = Clipper2Lib::PointInPolygon(pt, rings[k]);
        if (res == Clipper2Lib::PointInPolygonResult::IsOn) return true;
        if (res == Clipper2Lib::PointInPolygonResult::IsInside) winding += signs[k];
    }
    return winding != 0;
}

int32_t build_ring_winding(
    const double* poly_xy,
    const int32_t* ring_lengths,
    int32_t n_rings,
    std::vector<PathD>& rings,
    std::vector<int>& signs
) {
    rings.clear();
    signs.clear();
    if (n_rings < 0 || n_rings > 1000000) return -1;
    if (n_rings == 0) return 0;
    if (!poly_xy || !ring_lengths) return -1;
    int64_t off = 0;
    for (int32_t r = 0; r < n_rings; ++r) {
        int32_t n = ring_lengths[r];
        if (n < 3 || n > 10000000) return -2;
        PathD p;
        p.reserve(static_cast<size_t>(n));
        for (int32_t i = 0; i < n; ++i) {
            double x = poly_xy[2 * (off + i)];
            double y = poly_xy[2 * (off + i) + 1];
            if (!valid_coord(x) || !valid_coord(y)) return -3;
            p.emplace_back(x, y);
        }
        double a = Clipper2Lib::Area(p);
        signs.push_back(a >= 0.0 ? 1 : -1);
        rings.push_back(std::move(p));
        off += n;
        if (off > 50000000LL) return -2;
    }
    return 0;
}

}  // namespace

int32_t pg_points_in_rings(
    const double* pts,
    int32_t n_pts,
    const double* poly_xy,
    const int32_t* ring_lengths,
    int32_t n_rings,
    int32_t fill_rule,
    uint8_t* out_inside
) {
    if (!pts || !out_inside || n_pts <= 0 || (fill_rule != 0 && fill_rule != 1)) return -1;
    try {
        std::vector<PathD> rings;
        std::vector<int> signs;
        int32_t rc = build_ring_winding(poly_xy, ring_lengths, n_rings, rings, signs);
        if (rc != 0) return rc;
        bool eo = (fill_rule == 1);
        for (int32_t i = 0; i < n_pts; ++i) {
            double x = pts[2 * i], y = pts[2 * i + 1];
            if (!valid_coord(x) || !valid_coord(y)) return -3;
            out_inside[i] = point_inside_multi(PointD(x, y), rings, signs, eo) ? 1 : 0;
        }
        return 0;
    } catch (...) {
        return -99;
    }
}

int32_t pg_filter_mesh_triangles(
    const double* verts,
    int32_t n_verts,
    const int32_t* tris,
    int32_t n_tris,
    const double* poly_xy,
    const int32_t* ring_lengths,
    int32_t n_rings,
    int32_t mode,
    uint8_t* out_keep
) {
    if (!verts || !tris || !out_keep || n_verts <= 0 || n_tris <= 0 || (mode != 0 && mode != 1)) {
        return -1;
    }
    try {
        std::vector<PathD> rings;
        std::vector<int> signs;
        int32_t rc = build_ring_winding(poly_xy, ring_lengths, n_rings, rings, signs);
        if (rc != 0) return rc;

        std::vector<uint8_t> vertex_ok(static_cast<size_t>(n_verts), 1);
        if (mode == 1) {
            for (int32_t v = 0; v < n_verts; ++v) {
                double x = verts[2 * v], y = verts[2 * v + 1];
                if (!valid_coord(x) || !valid_coord(y)) return -3;
                vertex_ok[static_cast<size_t>(v)] =
                    point_inside_multi(PointD(x, y), rings, signs, true) ? 1 : 0;
            }
        }

        int32_t kept = 0;
        for (int32_t t = 0; t < n_tris; ++t) {
            int32_t a = tris[3 * t], b = tris[3 * t + 1], c = tris[3 * t + 2];
            if (a < 0 || a >= n_verts || b < 0 || b >= n_verts || c < 0 || c >= n_verts) return -2;
            double cx = (verts[2 * a] + verts[2 * b] + verts[2 * c]) / 3.0;
            double cy = (verts[2 * a + 1] + verts[2 * b + 1] + verts[2 * c + 1]) / 3.0;
            bool ok = point_inside_multi(PointD(cx, cy), rings, signs, true);
            if (ok && mode == 1) {
                ok = vertex_ok[static_cast<size_t>(a)] &&
                     vertex_ok[static_cast<size_t>(b)] &&
                     vertex_ok[static_cast<size_t>(c)];
            }
            out_keep[t] = ok ? 1 : 0;
            if (ok) ++kept;
        }
        return kept;
    } catch (...) {
        return -99;
    }
}

}  // extern "C"
