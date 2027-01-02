"""Broken-line portraits, abstentions and paired cavity fade."""
import numpy as np
from PIL import Image, ImageDraw
import pytest

from core.lip_stroke import recover_smile


def split(second=True, flip=False):
    layers = {n: Image.new('RGBA', (96, 96)) for n in (
        'face', 'eyewhite_left', 'eyewhite_right', 'mouth')}
    for name, x in [('eyewhite_left', 22), ('eyewhite_right', 54)]:
        ImageDraw.Draw(layers[name]).rectangle((x, 23, x+19, 32), 'white')
    draw = ImageDraw.Draw(layers['face'])
    draw.rectangle((10, 8, 85, 87), '#ffe0d3')
    if second:
        draw.line((49, 56, 55, 55), '#b88f89', width=2)
    ImageDraw.Draw(layers['mouth']).line((40, 55, 46, 56), '#b89185', width=2)
    return {k: v.transpose(Image.Transpose.FLIP_LEFT_RIGHT) if flip else v
            for k, v in layers.items()}


@pytest.mark.parametrize("flip", (True, False))
def test_rescue_keeps_neutral_and_is_idempotent(flip):
    src = split(flip=flip)
    old = {k: v.tobytes() for k, v in src.items()}
    joined = recover_smile(src)
    assert joined is not None
    assert old == {k: v.tobytes() for k, v in src.items()}
    assert Image.alpha_composite(joined['face'], joined['mouth']).tobytes() == (
        Image.alpha_composite(src['face'], src['mouth']).tobytes())
    moved = np.count_nonzero(np.asarray(src['face'])[..., 0] == 184)
    assert moved >= 5
    assert np.count_nonzero(np.array(joined['mouth'])[..., 3]) == (
        np.count_nonzero(np.array(src['mouth'])[..., 3]) + moved)
    assert recover_smile({**src, **joined}) is None


@pytest.mark.parametrize('artifact', ['missing', 'dot', 'shadow', 'outline', 'no_eyes', 'alpha'])
def test_rejects_absent_or_unrelated_pixels(artifact):
    src = split(False)
    draw = ImageDraw.Draw(src['face'])
    if artifact == 'dot':
        draw.ellipse((51, 54, 53, 56), '#b89185')
    if artifact == 'shadow':
        draw.rectangle((48, 51, 66, 58), '#b89185')
    if artifact == 'outline':
        draw.line((50, 55, 56, 56), '#110d03', width=2)
    if artifact == 'alpha':
        draw.line((50, 55, 56, 56), (184, 145, 133, 120), width=2)
    if artifact == 'no_eyes':
        del src['eyewhite_left']
    assert recover_smile(src) is None
