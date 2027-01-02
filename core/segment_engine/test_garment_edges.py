"""RGB/semantic regression fixtures. No character artwork is needed."""
import cv2
import numpy as np
import pytest

from core.segment_engine.garment_edges import hanging_wrist, neckline_bow
from core.segment_engine.part_split import split_garment_details


def _hanging():
    yy, xx = np.indices((260, 220))
    face = (xx >= 92) & (xx < 128) & (yy < 65)
    shaft = np.abs(xx - 85 + .33 * (yy - 75)) < 12
    limb = shaft & (yy >= 75) & (yy < 235)
    depth = yy - .33 * (xx - 44)
    palm = limb & (depth >= 201)
    trim = limb & (depth >= 173) & (depth < 181)
    rgb = np.zeros((260, 220, 4), np.uint8)
    rgb[limb] = (37, 51, 81, 255)
    rgb[trim] = (240, 241, 252, 255)
    rgb[face | palm] = (245, 192, 168, 255)
    hint = palm & (yy >= 220) & (xx < 39)
    return rgb, face, limb & ~hint, hint, palm, trim


@pytest.mark.parametrize("reverse", [False, True])
def test_hanging_palm_traces_slanted_wrist_without_claiming_shirt(reverse):
    rgb, face, arm, hand, palm, trim = _hanging()
    if reverse:
        rgb, face, arm, hand, palm, trim = (
            x[:, ::-1] for x in (rgb, face, arm, hand, palm, trim))
    side = "L" if reverse else "R"
    src = {f"hand_{side}": hand, "face": face, f"arm_{side}": arm}
    original = {k: v.copy() for k, v in src.items()}
    final, derived = split_garment_details(src, (220, 260), rgb)
    assert derived == [f"cuff_{side}"]
    a, c, fingers = (final[f"{key}_{side}"] for key in ("arm", "cuff", "hand"))
    assert np.array_equal(a | c | fingers, arm | hand)
    assert not np.any((a & c) | (c & fingers) | (a & fingers))
    assert np.all(c[trim])
    assert (fingers & palm).sum() > .94 * (fingers | palm).sum()
    assert all(np.array_equal(m, src[k]) for k, m in original.items())


def test_preserve_raised_wrist_gloves_bare_skin_and_explicit_cuff():
    rgba, face, arm, hint, palm, trim = _hanging()
    assert hanging_wrist(arm[::-1], hint[::-1], face[::-1], rgba[::-1]) is None
    for mask in (trim, palm):
        altered = rgba.copy()
        altered[mask] = (37, 51, 81, 255)
        assert hanging_wrist(arm, hint, face, altered) is None
    bare = rgba.copy()
    bare[arm] = (245, 192, 168, 255)
    assert hanging_wrist(arm, hint, face, bare) is None
    explicit = {"face": face, "arm_R": arm & ~trim, "hand_R": hint, "cuff_R": trim}
    out, _ = split_garment_details(explicit, (220, 260), rgba)
    assert np.array_equal(out["hand_R"], hint)


def _bow():
    seed = np.zeros((160, 160), bool)
    seed[40:55, 63:98] = True
    garment = seed.copy()
    garment[40:150, 25:136] = True
    rgb = np.full(seed.shape + (3,), 230, np.uint8)
    cv2.rectangle(rgb, (57, 52), (103, 66), (34, 20, 40), -1)
    for x in (64, 96):
        cv2.line(rgb, (80, 60), (x, 85), (34, 20, 40), 8)
    rgb[59:63, 78:83] = 255
    return seed, garment, rgb


def test_connected_bow_keeps_gem_without_bridging_tie_ends():
    seed, garment, rgb = _bow()
    result = neckline_bow(seed, garment, rgb, 80, 60)
    assert result[61, 80] and result[84, 64] and result[84, 96]
    assert not result[84, 80] and not result[100, 80]
    assert not np.any(result & ~garment)
    assert np.all(result[seed])


@pytest.mark.parametrize("negative", ["shirt", "placket", "one_side", "detached"])
def test_bow_rejects_unrelated_dark_garments(negative):
    seed, garment, rgb = _bow()
    if negative == "shirt":
        rgb[garment] = 32
    elif negative == "placket":
        rgb[52:140, 77:83] = 32
    elif negative == "one_side":
        rgb[:, 80:] = 230
    else:
        rgb[50:57] = 230
    assert np.array_equal(neckline_bow(seed, garment, rgb, 80, 60), seed)
