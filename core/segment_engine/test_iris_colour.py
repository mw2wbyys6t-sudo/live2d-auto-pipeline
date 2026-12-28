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
