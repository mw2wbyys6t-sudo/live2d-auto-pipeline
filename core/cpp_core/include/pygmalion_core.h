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

#define PG_CORE_ABI_VERSION 2u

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

/* -------------------------------------------------------------------------
 * ABI v2: Pixel + vector hybrid geometry kernel (Clipper2 BSL-1.0 + Schneider).
 * All functions validate pointers, counts, finite coordinates and enum ranges.
 * Negative return codes indicate errors (-1 invalid argument, -2 index/ring size
 * mismatch, -3 non-finite or out-of-range coordinate, -4 output buffer too small,
 * -99 internal geometry exception caught at C ABI boundary). No C++ exception
 * ever crosses the C ABI.
 * ------------------------------------------------------------------------- */

/* Simplify and clean a single closed ring (de-duplicate + TrimCollinear +
 * closed Ramer-Douglas-Peucker via Clipper2).
 * pts: [n_pts * 2] double; epsilon >= 0 (px).
 * Returns output vertex count (>= 3), or < 0 on error (-4 if > max_out).
 */
PG_API int32_t pg_polygon_simplify(
    const double* pts,
    int32_t n_pts,
    double epsilon,
    double* out_pts,
    int32_t max_out
);

/* Boolean operations on two sets of closed rings (Clipper2 BooleanOp).
 * Ring buffers: xy [sum(ring_lengths) * 2], ring_lengths [n_rings] each >= 3.
 * op:       0 = Union, 1 = Intersection, 2 = Difference (A \ B), 3 = Xor.
 * fill_rule: 0 = NonZero, 1 = EvenOdd, 2 = Positive, 3 = Negative.
 * precision: decimal digits for ClipperD, range 0..8.
 * Query mode: pass out_xy = NULL or out_ring_lengths = NULL to compute counts
 * without writing output buffers (*out_total_verts is always set to required
 * total vertices on success or -4). Returns number of output rings (>= 0).
 */
PG_API int32_t pg_polygons_boolean(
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
);

/* Offset (inflate/deflate) closed polygons (Clipper2 InflatePaths).
 * join_type: 0 = Round, 1 = Miter, 2 = Square, 3 = Bevel.
 * fill_rule: same encoding as pg_polygons_boolean.
 * Same ring layout, query-mode and return convention as pg_polygons_boolean.
 */
PG_API int32_t pg_polygons_offset(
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
);

/* Pairwise containment / overlap / adjacency topology for n_parts parts.
 * Each part owns ring_lengths[part_ring_offsets[p] .. part_ring_offsets[p+1]).
 * out_areas:          [n_parts] net absolute area of each part.
 * out_inter_area:     [n_parts * n_parts] area(part_i INTERSECT part_j).
 * out_overlap_ratio:  [n_parts * n_parts] inter_area / area(part_i).
 * out_relation:       [n_parts * n_parts] int32 codes:
 *   0 = disjoint, 4 = adjacent/touching (within contact_tol, no area overlap),
 *   1 = part_i contains part_j, 2 = part_i inside part_j,
 *   3 = partial overlap (or identical), 5 = self (diagonal).
 * Returns 0 on success, < 0 on error.
 */
PG_API int32_t pg_polygon_topology(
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
);

/* Cubic Bezier curve fitting (Schneider, Graphics Gems 1990, least-squares
 * tangent-constrained fit + Newton-Raphson reparameterization + true geometric
 * point-to-curve max distance check).
 * is_closed: nonzero -> closed loop with C1-continuous seam at pts[0].
 * out_beziers: [max_segments * 8] doubles per segment:
 *   P0x, P0y, C1x, C1y, C2x, C2y, P3x, P3y. Adjacent P0 == previous P3 exactly.
 * Returns number of cubic segments (>= 1), or < 0 (-4 if > max_segments).
 */
PG_API int32_t pg_fit_bezier(
    const double* pts,
    int32_t n_pts,
    int32_t is_closed,
    double max_error,
    int32_t max_iterations,
    double* out_beziers,
    int32_t max_segments
);

/* Point-in-polygon containment over multi-ring polygons (Clipper2 PointInPolygon).
 * fill_rule: 0 = NonZero (winding via ring signed area sign), 1 = EvenOdd.
 * out_inside: [n_pts] uint8 (1 = inside or on boundary, 0 = outside).
 * Returns 0 on success, < 0 on error.
 */
PG_API int32_t pg_points_in_rings(
    const double* pts,
    int32_t n_pts,
    const double* poly_xy,
    const int32_t* ring_lengths,
    int32_t n_rings,
    int32_t fill_rule,
    uint8_t* out_inside
);

/* Filter Delaunay triangles against vector boundary rings (EvenOdd parity rule
 * so inner hole rings are excluded regardless of winding), for Live2D meshes.
 * mode: 0 = keep when triangle centroid is inside/on boundary;
 *       1 = keep when centroid AND all 3 vertices are inside/on boundary.
 * out_keep: [n_tris] uint8 (1 = keep, 0 = drop). Does not reorder tris.
 * Returns number of kept triangles (>= 0), or < 0 on error.
 */
PG_API int32_t pg_filter_mesh_triangles(
    const double* verts,
    int32_t n_verts,
    const int32_t* tris,
    int32_t n_tris,
    const double* poly_xy,
    const int32_t* ring_lengths,
    int32_t n_rings,
    int32_t mode,
    uint8_t* out_keep
);

#ifdef __cplusplus
}
#endif

#endif /* PYGMALION_CORE_H */
