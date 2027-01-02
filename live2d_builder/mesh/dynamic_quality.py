"""Local geometry checks before a rig is written to both bindings and MOC3.

A triangle's signed area is quadratic in the blend weight between two forms.
Testing its stationary point also finds inversions that endpoints alone miss.
We check each Cartesian lattice edge, not arbitrary multi-axis trajectories.
"""
from __future__ import annotations

from dataclasses import replace
import math

import numpy as np

from live2d_builder.exporter.moc3_model import (
    WarpDeformerSpec, _axes_key_index, _mesh_axes,
)


def _area(points, tri):
    a, b, c = points[tri].transpose(1, 0, 2)
    x, y = b - a, c - a
    return x[:, 0] * y[:, 1] - x[:, 1] * y[:, 0]


def _edges(axes):
    """First parameter varies fastest, as in the native compiler."""
    count = math.prod(len(keys) for _, keys in axes)
    stride = 1
    for pid, keys in axes:
        for index in range(count - stride):
            if (index // stride) % len(keys) < len(keys) - 1:
                yield index, index + stride, pid
        stride *= len(keys)


def _folds(base, shapes, tri, axes):
    """Return failures per shape and per interpolation edge, normalized by rest area."""
    try:
        from core import cpp_core as _cpp_core
        if _cpp_core.available():
            edge_triples = list(_edges(axes))
            edge_pairs = [(i, j) for i, j, _ in edge_triples]
            pid_by_pair = {(i, j): pid for i, j, pid in edge_triples}
            cap = max(4096, len(tri) * max(1, len(shapes) + len(edge_pairs)))
            res = _cpp_core.audit_mesh_batch(
                base, shapes, tri, edge_pairs, area_floor_ratio=1e-5, max_failures=cap
            )
            if res is not None:
                summary, failures = res
                total_expected = int(summary["keyform_fold_count"]) + int(summary["edge_fold_count"])
                if len(failures) == total_expected:
                    grouped: dict[tuple[int, int, str], list[int]] = {}
                    for fa, fb, t_idx in failures:
                        key = (fa, fa, '') if fa == fb else (fa, fb, pid_by_pair.get((fa, fb), ''))
                        grouped.setdefault(key, []).append(t_idx)
                    return {k: np.asarray(v, dtype=np.intp) for k, v in grouped.items()}
    except Exception:
        pass

    denom = _area(base, tri)
    signs = np.sign(denom)
    floor = np.abs(denom) * 1e-5
    areas = [signs * _area(points, tri) for points in shapes]
    bad = {}
    for i, a in enumerate(areas):
        if (indices := np.flatnonzero(a <= floor)).size:
            bad[(i, i, '')] = indices
    for i, j, pid in _edges(axes):
        # A(t) = A(0) + b*t + c*t², with c equal to area of the vertex deltas.
        # Only the interior minimum of a convex quadratic can add a failure.
        c = signs * _area(shapes[j] - shapes[i], tri)
        b = areas[j] - areas[i] - c
        mask = (b < 0) & (-b < 2*c) & (areas[i] > floor) & (areas[j] > floor)
        if (indices := np.flatnonzero(mask & (4*c*(areas[i]-floor) <= b*b))).size:
            bad[(i, j, pid)] = indices
    return bad


def _repair(base, shapes, tri, axes, initial, *, warp):
    """Relax affected mesh vertices or the local warp key, then re-test all faces.

    A repair is committed only if it removes every fold for this mesh. Disconnected
    geometry and unaffected keyforms keep their exact coordinates, UV and bindings.
    """
    edited = list(shapes)
    changed = set()
    bad = initial
    if warp:
        # Attenuate a single key's whole displacement field rather than
        # independently shifting shared grid corners. This keeps fixed seam
        # controls fixed. First find the safe fraction of the original motion.
        rest = _area(base, tri)
        signs, floor = np.sign(rest), np.abs(rest) * .02
        for (i, j, _), _faces in initial.items():
            if i != j:
                continue
            delta = shapes[i] - base
            lo, hi = 0., 1.
            for _ in range(14):
                mid = (lo + hi) / 2.
                if np.all(signs * _area(base + mid * delta, tri) >= floor):
                    lo = mid
                else:
                    hi = mid
            edited[i] = base + lo * delta
            changed.add(i)
        bad = _folds(base, edited, tri, axes)
        if not bad:
            return edited, changed
    for _ in range(14):
        affected = {}
        for (i, j, _pid), faces in bad.items():
            for form in {i, j}:
                affected.setdefault(form, []).append(faces)
        for index, faces in affected.items():
            points = edited[index].copy()
            if warp:
                if not np.array_equal(points, base):
                    edited[index] = base + .8 * (points - base)
                    changed.add(index)
                continue
            vertices = np.unique(tri[np.concatenate(faces)])
            # Remove the common translation before damping to avoid pulling
            # translated parts toward the origin (especially a moving head).
            translation = np.median(points - base, axis=0)
            target = base[vertices] + translation
            if np.array_equal(points[vertices], target):
                continue
            points[vertices] = .6 * target + .4 * points[vertices]
            edited[index] = points
            changed.add(index)
        bad = _folds(base, edited, tri, axes)
        if not bad:
            return edited, changed
    return shapes, set()


def _warp_faces(rows, cols):
    """Both diagonals test the four Jacobian corners of each bilinear cell."""
    faces = []
    for y in range(rows):
        for x in range(cols):
            a = y*(cols+1)+x
            b, c, d = a+1, a+cols+2, a+cols+1
            faces.extend(((a,b,c), (a,c,d), (a,b,d), (b,c,d)))
    return faces


def inspect_rig(spec, *, repair=True, protected=()):
    """Inspect a validated native RigSpec. Never modify an input or an edited mesh."""
    report = dict(checked_meshes=0, checked_forms=0, checked_edges=0,
                  checked_warps=0, checked_rotation_chains=0, static_meshes=0,
                  unchecked_meshes=0, flipped_before=0, flipped_after=0,
                  repaired_forms=0, degenerate_rest=0, issues=[], repairs=[])
    by_id = {p.parameter_id:p for p in spec.parameters}
    protect = set(protected)

    def inspect(name, rest, forms, triangles, axes, field, kind):
        base = np.asarray(rest, dtype=np.float64)
        tri = np.asarray(triangles, dtype=np.intp).reshape(-1, 3)
        points = [np.asarray(getattr(f, field), dtype=np.float64) for f in forms]
        total = int(np.count_nonzero(np.abs(_area(base, tri)) < 1e-8))
        if total or not len(tri):
            report['degenerate_rest'] += total
            report['unchecked_meshes'] += int(kind == 'mesh')
            report['issues'].append(dict(layer=name, parameter='', flipped=0, kind=kind,
                                         reason='degenerate_rest', triangles=total))
            return forms
        if kind == 'mesh':
            report['checked_meshes'] += 1
        else:
            report['checked_warps'] += 1
        if not forms:
            return forms
        report['checked_forms'] += len(forms)
        report['checked_edges'] += sum(1 for _ in _edges(axes))
        failures = _folds(base, points, tri, axes)
        if not failures:
            return forms
        before = sum(len(v) for v in failures.values())
        report['flipped_before'] += before
        affected = set()
        if repair and name not in protect:
            points, affected = _repair(base, points, tri, axes, failures, warp=kind == 'warp')
        if affected:
            report['repaired_forms'] += len(affected)
            report['repairs'].append(dict(layer=name, kind=kind, forms=sorted(affected),
                                          corrected=before,
                                          parameters=[pid for pid, _ in axes]))
            return [replace(form, **{field: points[i].tolist()}) if i in affected else form
                    for i, form in enumerate(forms)]
        report['flipped_after'] += before
        for (i, j, axis), faces in failures.items():
            report['issues'].append(dict(layer=name, parameter=axis or ','.join(k for k,_ in axes),
                                         flipped=len(faces), kind=kind, forms=[i, j],
                                         reason='edge_fold' if i != j else 'keyform_fold',
                                         faces=faces[:12].tolist(), protected=name in protect))
        return forms

    meshes, deformers = [], []
    for mesh in spec.meshes:
        if not mesh.keyform_shapes:
            report['static_meshes'] += 1
        shapes = inspect(mesh.mesh_id, mesh.vertices, mesh.keyform_shapes, mesh.triangles,
                         _mesh_axes(mesh) if mesh.keyform_shapes else (), 'vertices', 'mesh')
        meshes.append(mesh if shapes is mesh.keyform_shapes else replace(mesh, keyform_shapes=shapes))
    for d in spec.deformers:
        item = d
        if isinstance(d, WarpDeformerSpec):
            index = _axes_key_index(d.axes_spec, by_id) if d.is_keyformed else 0
            grids = inspect(d.deformer_id, d.grids[index].points, d.grids,
                            _warp_faces(d.rows, d.cols), d.axes_spec, 'points', 'warp')
            if grids is not d.grids:
                item = replace(d, grids=grids)
        else:
            report['checked_rotation_chains'] += 1
            scales = [k.scale for k in d.keyforms]
            if min(scales) <= 0 <= max(scales):
                report['issues'].append(dict(layer=d.deformer_id, parameter=d.parameter_id,
                                             kind='rotation', reason='scale_crosses_zero', flipped=0))
        deformers.append(item)
    report['passed'] = not report['issues'] and report['checked_meshes'] == len(spec.meshes)
    report['scope'] = 'local_artmesh_warp_edges_rotation_scale'
    if report['repaired_forms']:
        spec = replace(spec, meshes=meshes, deformers=deformers)
        spec.validate()
    return spec, report
