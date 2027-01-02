#ifndef PYGMALION_CORE_H
#define PYGMALION_CORE_H

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#if defined(_WIN32) || defined(__CYGWIN__)
  #define PG_API __declspec(dllexport)
#else
  #define PG_API __attribute__((visibility("default")))
#endif

#define PG_CORE_ABI_VERSION 1u

typedef struct {
    int32_t form_a;
    int32_t form_b;
    int32_t tri_index;
} PgFoldFailure;

typedef struct {
    int32_t degenerate_rest_count;
    int32_t keyform_fold_count;
    int32_t edge_fold_count;
    double max_stretch_ratio;
    double min_angle_deg;
    int32_t recorded_failures;
} PgAuditSummary;

PG_API uint32_t pg_abi_version(void);

/* Semi-weighted Laplacian interior relaxation matching MeshGenerator._relax_interior.
 * verts_inout: [n_verts * 2] double array (x, y) updated in-place.
 * tris:        [n_tris * 3] int32 vertex indices.
 * fixed_mask:  [n_verts] uint8 (1 = pinned boundary/feature vertex, 0 = movable).
 * inside_mask: [mask_h * mask_w] uint8 (>0 = valid interior pixel).
 * Returns number of accepted relaxation iterations (>= 0), or < 0 on invalid input.
 */
PG_API int32_t pg_relax_interior(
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
);

/* Exact quadratic triangle fold & stretch auditor matching dynamic_quality._folds.
 * base_verts: [n_verts * 2] double
 * forms:      [n_forms * n_verts * 2] double (row-major by form, then vertex)
 * tris:       [n_tris * 3] int32
 * edges:      [n_edges * 2] int32 pairs (form_i, form_j)
 * out_fail:   optional buffer of capacity max_failures to collect PgFoldFailure entries.
 */
PG_API int32_t pg_audit_mesh_batch(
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
);

/* Curvature-adaptive resampling of a closed 2D polyline.
 * poly_in:   [n_in * 2] double
 * out_pts:   [max_out * 2] double
 * Returns number of output points written, or < 0 on error.
 */
PG_API int32_t pg_resample_contour_adaptive(
    const double* poly_in,
    int32_t n_in,
    double min_step,
    double max_step,
    double curvature_gain,
    double* out_pts,
    int32_t max_out
);

/* Deterministic Bridson Poisson-disk interior point sampler inside a binary mask.
 * mask:       [h * w] uint8 (>0 = allowed)
 * dist_field: optional [h * w] float32 distance-to-edge (may be NULL)
 * out_pts:    [max_out * 2] double
 * Returns number of points written, or < 0 on error.
 */
PG_API int32_t pg_poisson_disk_sample(
    const uint8_t* mask,
    const float* dist_field,
    int32_t w,
    int32_t h,
    double radius,
    double min_edge_margin,
    uint32_t seed,
    double* out_pts,
    int32_t max_out
);

/* Bowyer-Watson 2D Delaunay triangulation.
 * pts:      [n_pts * 2] double
 * out_tris: [max_tris * 3] int32 (CCW orientation)
 * Returns number of triangles written, or < 0 on error.
 */
PG_API int32_t pg_delaunay_triangulate(
    const double* pts,
    int32_t n_pts,
    int32_t* out_tris,
    int32_t max_tris
);

/* Rigid Moving Least Squares (Schaefer et al., SIGGRAPH 2006) 2D mesh deformation.
 * verts_in:  [n_verts * 2] double
 * handles_p: [n_handles * 2] double (rest control positions)
 * handles_q: [n_handles * 2] double (deformed control positions)
 * alpha:     weight exponent (typically 1.0 or 2.0)
 * verts_out: [n_verts * 2] double
 */
PG_API int32_t pg_mls_rigid_deform(
    const double* verts_in,
    int32_t n_verts,
    const double* handles_p,
    const double* handles_q,
    int32_t n_handles,
    double alpha,
    double* verts_out
);

/* Live2D-style bilinear FFD Warp Deformer grid evaluation.
 * uv_in:     [n_verts * 2] double in [0, 1]^2 (clamped safely)
 * grid_pts:  [(rows + 1) * (cols + 1) * 2] double row-major control lattice
 * verts_out: [n_verts * 2] double
 */
PG_API int32_t pg_eval_ffd_grid(
    const double* uv_in,
    int32_t n_verts,
    const double* grid_pts,
    int32_t rows,
    int32_t cols,
    double* verts_out
);

/* Multi-channel parameter fusion with speech mouth-ownership arbitration.
 * Channel arrays are all length n_params (parallel to param IDs):
 *   base_vals, timeline_vals, face_vals, speech_vals, physics_vals
 * Mask arrays (uint8, length n_params): 1 if channel drives parameter i, else 0.
 * is_mouth_mask (uint8, length n_params): 1 if parameter i is a mouth articulation param.
 * speech_active: 1 if audio TTS lip-sync currently owns mouth articulation.
 */
PG_API int32_t pg_fuse_params(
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
);

#ifdef __cplusplus
}
#endif

#endif /* PYGMALION_CORE_H */
