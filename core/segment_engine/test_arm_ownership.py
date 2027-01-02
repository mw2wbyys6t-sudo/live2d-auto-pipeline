"""Independent colour cards for split hands and moving hair, without weights."""
import json

import cv2
import numpy as np
import pytest
from PIL import Image

from core.segment_engine.arm_ownership import repair


def _portrait(folder, scale=1, *, badge=False, split=True):
    y, x = np.indices((256, 144))
    source = np.zeros((*y.shape, 4), np.uint8)
    skin = [250, 211, 183, 255]
    fabric = [242, 246, 250, 255]
    hair = [78, 120, 171, 255]
    masks = {
        "face": (abs(x - 72) < 16) & (y > 22) & (y < 55),
        "hair_front": (abs(x - 72) < 20) & (y > 5) & (y <= 22),
        "clothes_top": (abs(x - 72) <= 18) & (y >= 60) & (y < 120),
        "clothes_bottom": (abs(x - 72) <= 18) & (y >= 120) & (y < 245),
        "accessories": np.zeros_like(x, bool),
    }
    source[masks["face"]] = skin
    source[masks["hair_front"]] = hair
    source[masks["clothes_top"]] = fabric
    source[masks["clothes_bottom"]] = [112, 66, 121, 255]
    for side, sign, root in (("L", 1, "hair_back"), ("R", -1, "hair_back_right")):
        d = (x - 72) * sign
        sleeve = (d > 18) & (d <= 27) & (y >= 62) & (y < 92)
        arm = (d > 18) & (d <= 27) & (y >= 92) & (y < 157)
        locks = (d > 27) & (d <= 41) & (y >= 30) & (y < 136)
        source[sleeve] = fabric
        source[arm] = skin
        source[locks] = hair
        masks[root] = locks & (y < 63)
        masks["arm_upper_" + side] = sleeve | (arm & (y < 120)) | (locks & (y >= 63) & (y < 106))
        masks["arm_lower_" + side] = arm & (y >= 118) & (y < 144)
        masks["cuff_" + side] = arm & (y >= 144) & (y < 149)
        masks["hand_" + side] = arm & ((y >= 149) | ((y < 99) & split))
        masks["accessories"] |= locks & (y >= 106)
    if badge:
        jewel = (x >= 68) & (x <= 71) & (y >= 81) & (y <= 84)
        source[jewel] = [241, 173, 33, 255]
        masks["accessories"] |= jewel

    source = source.repeat(scale, axis=0).repeat(scale, axis=1)
    items = {}
    for name, mask in masks.items():
        out = source.copy()
        out[~mask.repeat(scale, axis=0).repeat(scale, axis=1)] = 0
        path = folder / (name + ".png")
        Image.fromarray(out).save(path)
        items[name] = {"path": str(path)} if scale == 1 else str(path)
    return source, items


def _layer(folder, name):
    with Image.open(folder / (name + ".png")) as im:
        return np.array(im)


@pytest.mark.parametrize("scale", [1, 2])
def test_recovers_both_forearms_without_new_visible_pixels(tmp_path, scale):
    rgba, composed = _portrait(tmp_path, scale)
    rgba.setflags(write=False)
    sidecar = tmp_path / "personal.png"
    sidecar.write_bytes(b"not a generated layer")
    result = repair(tmp_path, rgba, composed)
    assert json.loads(json.dumps(result))["applied"]
    assert result["hidden_hair_pixels"] > 0
    assert result["removed_layers"] == ["accessories", "cuff_L", "cuff_R"]
    assert sidecar.read_bytes() == b"not a generated layer"
    assert all(name not in composed and not (tmp_path / (name + ".png")).exists()
               for name in result["removed_layers"])
    for side in ("L", "R"):
        upper, lower, hand = [_layer(tmp_path, name + "_" + side)
                              for name in ("arm_upper", "arm_lower", "hand")]
        assert (upper[:, :, 3] & lower[:, :, 3]).any()
        assert (lower[:, :, 3] & hand[:, :, 3]).any()
        for part in (upper, lower, hand):
            visible = part[:, :, 3] > 0
            assert cv2.connectedComponents(visible.astype(np.uint8))[0] == 2
            assert np.array_equal(rgba[visible], part[visible])
        assert not hand[:110 * scale, :, 3].any()
    for name in composed:
        assert not _layer(tmp_path, name)[rgba[:, :, 3] == 0, 3].any()
    assert not repair(tmp_path, rgba, composed)["applied"]


def test_keeps_unrelated_badge(tmp_path):
    rgba, names = _portrait(tmp_path, badge=True)
    assert repair(tmp_path, rgba, names)["applied"]
    badge = _layer(tmp_path, "accessories")
    assert (badge[:, :, 3] > 0).sum() == 16
    assert np.array_equal(badge[82, 69], rgba[82, 69])


@pytest.mark.parametrize("case", ["manual", "intact", "absent", "incomplete", "other_path", "same_colour"])
def test_abstains_without_bilateral_evidence(tmp_path, case):
    rgba, names = _portrait(tmp_path, split=case != "intact")
    if case == "manual":
        names["hand_R"]["locked"] = True
    elif case == "absent":
        names.pop("hand_L")
    elif case == "incomplete":
        hand = _layer(tmp_path, "hand_L")
        hand[:110] = 0
        Image.fromarray(hand).save(tmp_path / "hand_L.png")
    elif case == "other_path":
        names["hand_L"]["path"] = str(tmp_path / "hand_R.png")
    elif case == "same_colour":
        rgba[_layer(tmp_path, "hair_front")[:, :, 3] > 0] = rgba[32, 70]
    before = {p.name: p.read_bytes() for p in tmp_path.glob("*.png")}
    assert not repair(tmp_path, rgba, names)["applied"]
    assert before == {p.name: p.read_bytes() for p in tmp_path.glob("*.png")}
