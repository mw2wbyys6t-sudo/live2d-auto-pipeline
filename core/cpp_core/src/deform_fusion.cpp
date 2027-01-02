#include "pygmalion_core.h"

#include <algorithm>
#include <cmath>
#include <vector>

extern "C" {

int32_t pg_mls_rigid_deform(
    const double* verts_in,
    int32_t n_verts,
    const double* handles_p,
    const double* handles_q,
    int32_t n_handles,
    double alpha,
    double* verts_out
) {
    if (!verts_in || !handles_p || !handles_q || !verts_out || n_verts <= 0 || n_handles <= 0) {
        return -1;
    }
    if (n_handles == 1) {
        double dx = handles_q[0] - handles_p[0];
        double dy = handles_q[1] - handles_p[1];
        for (int32_t v = 0; v < n_verts; ++v) {
            verts_out[2 * v + 0] = verts_in[2 * v + 0] + dx;
            verts_out[2 * v + 1] = verts_in[2 * v + 1] + dy;
        }
        return 0;
    }

    std::vector<double> w(static_cast<size_t>(n_handles));
    const double eps = 1e-10;

    for (int32_t v = 0; v < n_verts; ++v) {
        double vx = verts_in[2 * v + 0];
        double vy = verts_in[2 * v + 1];

        int32_t exact = -1;
        double wsum = 0.0;
        double pstar_x = 0.0, pstar_y = 0.0;
        double qstar_x = 0.0, qstar_y = 0.0;

        for (int32_t i = 0; i < n_handles; ++i) {
            double dx = handles_p[2 * i + 0] - vx;
            double dy = handles_p[2 * i + 1] - vy;
            double d2 = dx * dx + dy * dy;
            if (d2 < eps) {
                exact = i;
                break;
            }
            double wi = (alpha == 1.0) ? (1.0 / d2) : std::pow(d2, -alpha);
            w[i] = wi;
            wsum += wi;
            pstar_x += wi * handles_p[2 * i + 0];
            pstar_y += wi * handles_p[2 * i + 1];
            qstar_x += wi * handles_q[2 * i + 0];
            qstar_y += wi * handles_q[2 * i + 1];
        }

        if (exact >= 0) {
            verts_out[2 * v + 0] = handles_q[2 * exact + 0];
            verts_out[2 * v + 1] = handles_q[2 * exact + 1];
            continue;
        }

        double inv_w = 1.0 / wsum;
        pstar_x *= inv_w;
        pstar_y *= inv_w;
        qstar_x *= inv_w;
        qstar_y *= inv_w;

        // Schaefer et al. (SIGGRAPH 2006) Eq. (7)-(8) Rigid MLS:
        // f_r(v) = |v - p*| * f_vec(v) / |f_vec(v)| + q*
        double vp_x = vx - pstar_x;
        double vp_y = vy - pstar_y;
        double vp_len = std::hypot(vp_x, vp_y);
        if (vp_len < 1e-12) {
            verts_out[2 * v + 0] = qstar_x;
            verts_out[2 * v + 1] = qstar_y;
            continue;
        }

        double f_x = 0.0, f_y = 0.0;
        for (int32_t i = 0; i < n_handles; ++i) {
            double ph_x = handles_p[2 * i + 0] - pstar_x;
            double ph_y = handles_p[2 * i + 1] - pstar_y;
            double qh_x = handles_q[2 * i + 0] - qstar_x;
            double qh_y = handles_q[2 * i + 1] - qstar_y;

            // A_i = w_i * [ph, -ph^perp]^T * [vp, -vp^perp]
            // Applying A_i^T to qh directly in 2D complex-like coordinates:
            double a00 = ph_x * vp_x + ph_y * vp_y;
            double a01 = ph_x * vp_y - ph_y * vp_x;
            double wi = w[i];
            f_x += wi * (qh_x * a00 - qh_y * a01);
            f_y += wi * (qh_x * a01 + qh_y * a00);
        }

        double f_len = std::hypot(f_x, f_y);
        if (f_len < 1e-12) {
            verts_out[2 * v + 0] = qstar_x + vp_x;
            verts_out[2 * v + 1] = qstar_y + vp_y;
        } else {
            double scale = vp_len / f_len;
            verts_out[2 * v + 0] = qstar_x + f_x * scale;
            verts_out[2 * v + 1] = qstar_y + f_y * scale;
        }
    }
    return 0;
}

int32_t pg_eval_ffd_grid(
    const double* uv_in,
    int32_t n_verts,
    const double* grid_pts,
    int32_t rows,
    int32_t cols,
    double* verts_out
) {
    if (!uv_in || !grid_pts || !verts_out || n_verts <= 0 || rows <= 0 || cols <= 0) {
        return -1;
    }
    const int32_t stride = cols + 1;
    for (int32_t i = 0; i < n_verts; ++i) {
        double u = std::max(0.0, std::min(1.0, uv_in[2 * i + 0]));
        double v = std::max(0.0, std::min(1.0, uv_in[2 * i + 1]));
        double gx = u * static_cast<double>(cols);
        double gy = v * static_cast<double>(rows);
        int32_t c0 = std::min(cols - 1, static_cast<int32_t>(std::floor(gx)));
        int32_t r0 = std::min(rows - 1, static_cast<int32_t>(std::floor(gy)));
        double tx = gx - static_cast<double>(c0);
        double ty = gy - static_cast<double>(r0);

        int32_t i00 = r0 * stride + c0;
        int32_t i10 = i00 + 1;
        int32_t i01 = i00 + stride;
        int32_t i11 = i01 + 1;

        double w00 = (1.0 - tx) * (1.0 - ty);
        double w10 = tx * (1.0 - ty);
        double w01 = (1.0 - tx) * ty;
        double w11 = tx * ty;

        verts_out[2 * i + 0] =
            w00 * grid_pts[2 * i00 + 0] + w10 * grid_pts[2 * i10 + 0] +
            w01 * grid_pts[2 * i01 + 0] + w11 * grid_pts[2 * i11 + 0];
        verts_out[2 * i + 1] =
            w00 * grid_pts[2 * i00 + 1] + w10 * grid_pts[2 * i10 + 1] +
            w01 * grid_pts[2 * i01 + 1] + w11 * grid_pts[2 * i11 + 1];
    }
    return 0;
}

int32_t pg_fuse_params(
    int32_t n_params,
    const double* min_vals,
    const double* max_vals,
    const double* base_vals,
    const double* timeline_vals,
    const uint8_t* timeline_mask,
    double timeline_weight,
    const double* face_vals,
    const uint8_t* face_mask,
    double face_weight,
    const double* speech_vals,
    const uint8_t* speech_mask,
    const uint8_t* is_mouth_mask,
    int32_t speech_active,
    const double* physics_vals,
    const uint8_t* physics_mask,
    double* out_vals
) {
    if (n_params <= 0 || !min_vals || !max_vals || !base_vals || !out_vals) {
        return -1;
    }
    double tw = std::max(0.0, std::min(1.0, timeline_weight));
    double fw = std::max(0.0, std::min(1.0, face_weight));

    for (int32_t i = 0; i < n_params; ++i) {
        double v = base_vals[i];

        // 1. Timeline motion layer
        if (timeline_vals && timeline_mask && timeline_mask[i]) {
            v = v * (1.0 - tw) + timeline_vals[i] * tw;
        }

        // 2. Face capture layer (yields mouth parameters while audio speech owns mouth)
        bool is_mouth = (is_mouth_mask && is_mouth_mask[i] != 0);
        bool speech_owns_mouth = (speech_active != 0) && is_mouth;
        if (!speech_owns_mouth && face_vals && face_mask && face_mask[i]) {
            v = v * (1.0 - fw) + face_vals[i] * fw;
        }

        // 3. Audio TTS lip-sync takes clean priority on active mouth channels
        if (speech_active != 0 && speech_vals && speech_mask && speech_mask[i]) {
            v = speech_vals[i];
        }

        // 4. Secondary physics additive offset
        if (physics_vals && physics_mask && physics_mask[i]) {
            v += physics_vals[i];
        }

        if (v < min_vals[i]) v = min_vals[i];
        if (v > max_vals[i]) v = max_vals[i];
        out_vals[i] = v;
    }
    return 0;
}

}  // extern "C"
