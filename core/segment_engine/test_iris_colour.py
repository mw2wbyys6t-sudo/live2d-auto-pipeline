import numpy as np
import pytest

from core.segment_engine.part_split import _chromatic_iris, split_eye_parts


def test_colour_separates_bright_iris_and_glint_from_dark_lash():
    pytest.importorskip("cv2")
    y, x = np.ogrid[:40, :60]
    eye = (x >= 10) & (x < 50) & (y >= 8) & (y <= 31)
    image = np.full((*eye.shape, 3), 230, np.uint8)
    image[8:11] = 10
    disc = (x-30)**2 + (y-21)**2 <= 9**2
    image[disc] = (65, 120, 220)
    image[disc & (y > 23)] = (160, 215, 250)
    image[17:20, 27:30] = 255
    parts, _ = split_eye_parts({"eyes_left": eye}, image)
    iris = parts["irides_left"]
    assert iris[disc].all()
    assert not iris[:11].any()
    assert not (iris & parts["eyewhite_left"]).any()
    np.testing.assert_array_equal(iris | parts["eyewhite_left"], eye)


def test_colour_fallback_for_gray_and_peripheral_ink():
    eye = np.ones((24, 40), bool)
    rgb = np.full((24, 40, 3), 210, np.uint8)
    rgb[5:20, 10:30] = 40
    assert _chromatic_iris(eye, rgb) is None
    rgb[:6] = (90, 50, 120)
    assert _chromatic_iris(eye, rgb) is None


def test_lower_edge_moves_with_eye_without_stealing_cheek_or_brow():
    pytest.importorskip("cv2")
    eye = np.zeros((36, 48), bool)
    eye[8:22, 10:34] = True
    face = ~eye
    rgb = np.full((*eye.shape, 3), (251, 214, 195), np.uint8)
    rgb[eye] = 255
    rgb[8:22, 18:26] = 20
    rgb[22, 15] = (244, 241, 238)
    rgb[22, 19] = (136, 124, 116)
    rgb[22, 23] = (215, 113, 110)
    rgb[7, 20] = rgb[23, 15] = rgb[22, 10] = 60
    parts, _ = split_eye_parts({"eyes_left": eye, "face": face}, rgb)
    moved = np.zeros_like(eye)
    moved[22, [15, 19]] = True
    np.testing.assert_array_equal(parts["face"], face & ~moved)
    np.testing.assert_array_equal(parts["eyewhite_left"] | parts["irides_left"], eye | moved)
    np.testing.assert_array_equal(face, ~eye)


def test_lower_edge_skips_ambiguous_skin_and_missing_samples():
    pytest.importorskip("cv2")
    from core.segment_engine.part_split import _lower_eye_edge

    eye = np.zeros((25, 35), bool)
    eye[3:18, 5:29] = True
    rgb = np.full((*eye.shape, 3), 190, np.uint8)
    rgb[18, 17] = 30
    assert not _lower_eye_edge(eye, ~eye, rgb).any()
    rgb[19:] = (240, 180, 150)
    face = ~eye
    face[19:] = False
    assert not _lower_eye_edge(eye, face, rgb).any()
