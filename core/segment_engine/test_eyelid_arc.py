import numpy as np
import pytest

from core.segment_engine.composer import LayerComposer


def test_detached_patch_does_not_move_or_duplicate_lash():
    pytest.importorskip("cv2")
    mask = np.zeros((24, 40), bool)
    mask[2:18, 6:35] = True
    expected = LayerComposer._closed_lash_coverage(mask)
    mask[19:24, :6] = True
    actual = LayerComposer._closed_lash_coverage(mask)
    np.testing.assert_array_equal(actual, expected)
    assert ((actual > 0) & (actual < 1)).any()
    assert not actual[~mask].any()


def test_closed_lash_mirrors_and_preserves_holes():
    mask = np.ones((17, 30), bool)
    mask[9:11, 7] = False
    arc = LayerComposer._closed_lash_coverage(mask)
    np.testing.assert_allclose(arc, LayerComposer._closed_lash_coverage(mask[:, ::-1])[:, ::-1])
    assert not arc[~mask].any()
    assert arc[:, 15].argmax() > arc[:, 0].argmax()
    assert not LayerComposer._closed_lash_coverage(~np.ones_like(mask)).any()


def test_only_small_lower_corner_fragments_move_to_adjacent_face():
    from core.segment_engine.visible_refinement import _separate_eye_fragments
    eye = np.zeros((60, 70), bool)
    eye[10:26, 20:50] = True
    eye[27:31, 18:22] = True
    eye[27:31, 34:37] = True
    eye[5:8, 16:21] = True
    eye[46:49, 50:55] = True
    eye[27:30, 61:65] = True
    face = ~eye
    face[40:] = False
    eye[28:30, 51:54] = True
    face[27:31, 50:55] = False
    union = eye | face
    report = {}
    _separate_eye_fragments({"eyes_left": eye, "face": face}, report)
    assert report["eye_fragments_to_face"] == {"eyes_left": 16}
    assert face[27:31, 18:22].all()
    assert not (face & eye).any()
    np.testing.assert_array_equal(face | eye, union)


def test_closed_lash_omits_isolated_tip_without_filling_gap():
    mask = np.ones((17, 30), bool)
    mask[5:14, 2] = False
    arc = LayerComposer._closed_lash_coverage(mask)
    assert not arc[:, :3].any()
    assert arc[:, 3:].max(axis=0).min() > .5
    np.testing.assert_allclose(arc, LayerComposer._closed_lash_coverage(mask[:, ::-1])[:, ::-1])


def test_lash_routes_around_tip_gap_without_moving_centre():
    mask = np.ones((18, 29), bool)
    baseline = LayerComposer._closed_lash_coverage(mask)
    mask[8:12, 3] = False
    assert not (baseline[:, 3][mask[:, 3]] >= .6).any()
    actual = LayerComposer._closed_lash_coverage(mask)
    assert (actual.max(axis=0) >= .6).all()
    assert not actual[~mask].any()
    np.testing.assert_array_equal(actual[:, 14], baseline[:, 14])
    np.testing.assert_allclose(actual, LayerComposer._closed_lash_coverage(mask[:, ::-1])[:, ::-1])
