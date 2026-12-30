import numpy as np
import pytest

from core.segment_engine.garment_completion import crossing_limb_fill, supported_garment_fill


def test_fill_needs_real_material_but_preserves_even_single_pixel_seeds():
    source = np.zeros((12, 16), bool)
    source[2:8, :4] = True
    source[10, 14] = True
    proposed = source.copy()
    proposed[5, 4:14] = True
    proposed[9, 13] = True
    alpha = np.full(source.shape, 255, np.uint8)
    alpha[5, 8] = 8
    expected = np.zeros_like(source)
    expected[5, 4:8] = True
    expected[9, 13] = True
    for direction in (1, -1):
        flip = np.s_[:, ::direction]
        actual = supported_garment_fill(source[flip], proposed[flip], alpha[flip])
        np.testing.assert_array_equal(actual, expected[flip])
    assert not supported_garment_fill(np.zeros_like(source), proposed, alpha).any()
    with pytest.raises(ValueError):
        supported_garment_fill(source, proposed, alpha[:3])


def test_supported_crossing_is_not_truncated():
    garment, visible, arm, alpha = fixture()
    fill, _ = crossing_limb_fill(visible, arm, alpha)
    np.testing.assert_array_equal(supported_garment_fill(visible, fill, alpha), garment & arm)


def fixture():
    garment = np.zeros((140, 180), bool)
    garment[15:125, 45:135] = True
    arm = np.zeros_like(garment)
    arm[65:85, 15:165] = True
    visible = garment & ~arm
    alpha = (garment | arm).astype(np.uint8) * 255
    return garment, visible, arm, alpha


def test_crossing_sleeve_supported_on_both_sides_only():
    garment, visible, arm, alpha = fixture()
    fill, proof = crossing_limb_fill(visible, arm, alpha)
    np.testing.assert_array_equal(fill, garment & arm)
    assert proof["review_required"] and proof["inferred_pixels"] == 1800
    assert proof["vertical_supported_pixels"] == 1800
    assert not (fill & visible).any()


def test_reflection_preserves_completion_domain():
    _, visible, arm, alpha = fixture()
    fill, _ = crossing_limb_fill(visible, arm, alpha)
    reflected, _ = crossing_limb_fill(visible[:, ::-1], arm[:, ::-1], alpha[:, ::-1])
    np.testing.assert_array_equal(reflected[:, ::-1], fill)


def test_long_or_unsupported_occlusions_are_not_filled():
    _, visible, arm, alpha = fixture()
    visible[15:125, 45:70] = False
    fill, _ = crossing_limb_fill(visible, arm, alpha)
    assert not fill[:, :70].any()
    garment = np.zeros_like(visible)
    garment[5:20, 40:140] = True
    garment[120:135, 40:140] = True
    fill, _ = crossing_limb_fill(garment, ~garment, np.full_like(alpha, 255))
    assert not fill.any()


def test_transparent_pixels_and_other_parts_are_excluded():
    _, visible, arm, alpha = fixture()
    alpha[70:73] = 0
    arm[:, 80:90] = False
    fill, _ = crossing_limb_fill(visible, arm, alpha)
    assert not fill[70:73].any() and not fill[:, 80:90].any()


def test_empty_and_bad_shapes():
    mask = np.zeros((32, 32), bool)
    fill, proof = crossing_limb_fill(mask, mask, mask)
    assert not fill.any() and not proof["review_required"]
    with pytest.raises(ValueError):
        crossing_limb_fill(mask, mask[:10], mask)
