"""Regression cases for local shape and warp certification."""
from dataclasses import replace

from live2d_builder.exporter.moc3_model import (
    DeformerGrid, KeyformShape, MeshSpec, ParameterSpec, RigSpec, WarpDeformerSpec,
)
from live2d_builder.mesh.dynamic_quality import inspect_rig


BASE = [[0., 0.], [10., 0.], [0., 10.]]
UVS = [[0., 0.], [1., 0.], [0., 1.]]


def _rig(end, *, separate=False):
    rest, faces, uvs = BASE, [[0, 1, 2]], UVS
    if separate:
        other = [[100., 100.], [110., 100.], [100., 110.]]
        rest, end = rest + other, end + [[x + 5, y] for x, y in other]
        faces += [[3, 4, 5]]
        uvs = uvs + uvs
    static = MeshSpec('sleeve', BASE, [[0, 1, 2]], UVS)
    joint = MeshSpec('elbow', rest, faces, uvs, keyform_parameter_id='Bend',
                     keyform_shapes=[KeyformShape(0., rest), KeyformShape(1., end, .7, 3.)])
    spec = RigSpec([static, joint], [ParameterSpec('Bend', 0., 1.)])
    spec.validate()
    return spec


def test_rigid_translation_is_not_a_fault():
    spec = _rig([[4., -3.], [14., -3.], [4., 7.]])
    fixed, audit = inspect_rig(spec)
    assert fixed is spec
    assert audit['passed'] and audit['checked_edges'] == 1
    assert audit['checked_meshes'] == 2 and audit['static_meshes'] == 1


def test_local_relaxation_preserves_other_parts_and_nonpositional_keys():
    spec = _rig([[0., 0.], [10., 0.], [0., -4.]], separate=True)
    fixed, report = inspect_rig(spec)
    assert report['passed'] and report['flipped_before'] == 1 and report['flipped_after'] == 0
    assert fixed.meshes[0] is spec.meshes[0]
    before, after = spec.meshes[1], fixed.meshes[1]
    assert after.keyform_shapes[0] is before.keyform_shapes[0]
    assert after.keyform_shapes[1].vertices[3:] == before.keyform_shapes[1].vertices[3:]
    assert after.uvs == before.uvs and after.triangles == before.triangles
    assert after.keyform_shapes[1].opacity == .7 and after.keyform_shapes[1].draw_order == 3.
    assert inspect_rig(fixed, repair=False)[1]['passed']


def test_interior_quadratic_fold_protected_edits_and_audit_only():
    # Two positively oriented triangles. X crosses zero at 1/3, Y at 2/3.
    spec = _rig([[0., 0.], [-20., 0.], [0., -5.]])
    for opts in ({'repair': False}, {'protected': ['elbow']}):
        fixed, report = inspect_rig(spec, **opts)
        assert fixed is spec and not report['passed']
        assert report['issues'][0]['reason'] == 'edge_fold'
        assert report['issues'][0]['parameter'] == 'Bend'
        assert report['flipped_after'] == 1
    fixed, report = inspect_rig(spec)
    assert report['passed'] and report['repaired_forms'] == 1
    assert inspect_rig(fixed, repair=False)[1]['passed']


def test_both_diagonals_of_warp_cell_and_stationary_seams():
    spec = _rig(BASE)
    points = BASE + [[10., 10.]]
    # Concave quad with the top-left diagonal still giving two valid triangles.
    extreme = BASE + [[3., 3.]]
    warp = WarpDeformerSpec('NeckBand', 1, 1, [DeformerGrid(0., points),
                                                  DeformerGrid(1., extreme)], 'Bend')
    spec = replace(spec, deformers=[warp])
    spec.validate()
    fixed, report = inspect_rig(spec)
    assert report['passed'] and report['flipped_before'] == 1
    assert report['repaired_forms'] == 1 and report['checked_warps'] == 1
    before, after = fixed.deformers[0].grids
    assert before is warp.grids[0] and after.points[:3] == BASE
    assert 5. < after.points[3][0] < 6.
    assert inspect_rig(fixed, repair=False)[1]['passed']


def test_degenerate_reference_does_not_get_a_false_certificate():
    spec = _rig(BASE)
    invalid = replace(spec.meshes[0], vertices=[[0., 0.], [1., 0.], [2., 0.]])
    _, report = inspect_rig(replace(spec, meshes=[invalid]))
    assert not report['passed'] and report['unchecked_meshes'] == 1
    assert report['issues'][0]['reason'] == 'degenerate_rest'
