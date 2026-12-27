"""Regression for detached limbs at angles between authored rotation keys."""
import math

import numpy as np
import pytest

from live2d_builder.exporter.moc3_lint import lint_document
from live2d_builder.exporter.moc3_model import (
    DeformerGrid, MeshSpec, ParameterSpec, RigSpec, RotationDeformerSpec,
    RotationKeyform, UnsupportedRig, WarpDeformerSpec,
    _pivot_to_offset, _subdivide_rotation_keyforms, apply_deformer_offsets,
    compile_static_rig,
)


def rotation(parent="", origins=((700, 1000), (700, 1000), (700, 1000))):
    return RotationDeformerSpec("joint", [
        RotationKeyform(value, angle=value, origin=origin)
        for value, origin in zip((-160, 0, 160), origins)
    ], parameter_id="angle", parent_deformer_id=parent)


def rig(deformer, parent=None):
    mesh = MeshSpec("limb", [(700, 1000), (720, 1000), (700, 1050)],
                    [(0, 1, 2)], [(0, 0), (1, 0), (0, 1)],
                    deformer_id="joint")
    return RigSpec([mesh], [ParameterSpec("angle", -160, 160, 0)],
                   deformers=([parent] if parent else []) + [deformer])


@pytest.mark.parametrize("origin", [(700, 1000), (-1400, 2300), (0, 0)])
@pytest.mark.parametrize("moving", [False, True])
def test_interpolated_translation_stays_within_subpixel_error(origin, moving):
    origins = [origin] * 3
    if moving:
        origins = [(origin[0]-100, origin[1]+50), origin,
                   (origin[0]+150, origin[1]-20)]
    original = rotation(origins=origins)
    result = _subdivide_rotation_keyforms(rig(original))
    refined = result.deformers[-1]
    assert [k for k in refined.keyforms if k.key_value in (-160, 0, 160)] == list(original.keyforms)
    for left, right in zip(refined.keyforms, refined.keyforms[1:]):
        a = np.array(_pivot_to_offset(left.origin, 1, left.angle))
        b = np.array(_pivot_to_offset(right.origin, 1, right.angle))
        for t in (.01, .25, .5, .75, .99):
            angle = left.angle + (right.angle-left.angle)*t
            pivot = np.array(left.origin) + (np.array(right.origin)-left.origin)*t
            expected = np.array(_pivot_to_offset(pivot, 1, angle))
            assert np.linalg.norm(expected - (a+(b-a)*t)) <= .1250001


def test_parent_warp_uses_its_local_pixel_origin_for_error_bound():
    parent = WarpDeformerSpec("parent", 1, 1, grids=[DeformerGrid(0,
        [(400, 200), (800, 200), (400, 1000), (800, 1000)])])
    spec = apply_deformer_offsets(rig(rotation("parent"), parent))
    refined = _subdivide_rotation_keyforms(spec).deformers[-1]
    # Relative to parent min, the pivot radius is sqrt(300^2 + 800^2).
    pieces = math.ceil(math.sqrt(math.radians(160)**2 * math.hypot(300, 800)))
    assert len(refined.keyforms) == 2 * pieces + 1
    assert spec.deformers[-1].keyforms[1].origin == (700, 1000)


def test_compiler_subdivides_rotation_and_preserves_valid_binary():
    doc = compile_static_rig(rig(rotation()))
    assert not lint_document(doc)
    assert doc.get("rotation_deformer.keyform_counts")[0] > 3
    assert len(doc.get("rotation_deformer_keyform.origin_xs")) == len(doc.get("rotation_deformer_keyform.angles"))
    assert doc.to_bytes().startswith(b"MOC3")


def test_zero_radius_rotation_needs_no_extra_translation_keys():
    spec = rig(rotation(origins=[(0, 0)] * 3))
    assert _subdivide_rotation_keyforms(spec) is spec


def test_unreasonable_precision_expansion_is_rejected():
    spec = rig(rotation(origins=[(1e20, 0)] * 3))
    with pytest.raises(UnsupportedRig, match="precision keys"):
        _subdivide_rotation_keyforms(spec)


@pytest.mark.parametrize("tolerance", [0, -1, math.inf, math.nan])
def test_invalid_tolerance_is_rejected(tolerance):
    with pytest.raises(ValueError):
        _subdivide_rotation_keyforms(rig(rotation()), tolerance)
