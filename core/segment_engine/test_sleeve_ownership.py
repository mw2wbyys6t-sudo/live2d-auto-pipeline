"""Independent toy silhouettes, no trained weights or example files needed."""
import cv2
import numpy as np
from PIL import Image
import pytest

from core.segment_engine.sleeve_ownership import repair


def _drawing(path, scale=1, *, pocket=True, bare=False, split=True, raised=False):
    shape = (240, 260)
    y, x = np.indices(shape)
    source = np.zeros((*shape, 4), dtype=np.uint8)
    face = (x-130)**2 + (y-35)**2 < 24**2
    body = (abs(x-130) <= 29) & (y >= 53) & (y < 122)
    skirt = (abs(x-130) <= 28 + (y-122)*.22) & (y >= 122) & (y < 225)
    source[body | skirt] = [55, 42, 78, 255]
    skin = [232, 184, 155, 255]
    source[face] = skin
    parts = {"face": face, "clothes_top": body, "clothes_bottom": skirt}
    arms = np.zeros(shape, bool)
    for side, sign in [("L", 1), ("R", -1)]:
        inner = np.interp(y, [55, 94, 133, 156, 192], [23, 30, 45, 69, 87])
        outer = np.interp(y, [55, 94, 133, 156, 192], [37, 48, 80, 83, 99])
        arm = ((x-130)*sign > inner) & ((x-130)*sign < outer) & (y>=55) & (y<=192)
        source[arm] = skin if bare else [88, 177, 219, 255]
        source[arm & (y>=149) & (y<162)] = [38, 51, 68, 255]
        source[arm & (y>=162)] = skin
        arms |= arm
        parts["arm_upper_"+side] = arm & (y<118)
        parts["arm_lower_"+side] = arm & (y>=110) & (y<151)
        parts["hand_"+side] = arm & (y>=147)
        if sign==1:
            parts["cuff_L"] = arm & (y>=144) & (y<150)
            if split:
                parts["hand_L"] = arm & (y>=184)
                parts["accessories"] = arm & (y>=145) & (y<184)
            else:
                parts["accessories"] = arm & (y>=152) & (y<162)
            if raised:
                parts["hand_L"] |= arm & (y<65)
    plug = (x<130) & (x>70) & (y>=98) & (y<143) & (source[...,3]==0)
    if pocket:
        source[plug] = [254,254,254,255]
        parts['clothes_bottom'] |= plug
    pin = (abs(x-130)<4) & (abs(y-79)<4)
    source[pin] = [252,184,68,255]
    parts["accessories"] |= pin
    if scale != 1:
        source = cv2.resize(source, None, fx=scale, fy=scale, interpolation=cv2.INTER_NEAREST)
    for name, mask in parts.items():
        mask = np.repeat(np.repeat(mask, scale, 0), scale, 1)
        layer = np.zeros_like(source)
        layer[mask] = source[mask]
        Image.fromarray(layer).save(path / (name+".png"))
    return source, {name:str(path / (name+".png")) for name in parts}


def _layer(path, name):
    return np.asarray(Image.open(path/(name+".png")).convert("RGBA"))


@pytest.mark.parametrize("scale", [1,2])
def test_repair_returns_cloth_and_preserves_unrelated_pin(tmp_path,scale):
    src, names = _drawing(tmp_path,scale)
    original = src.copy()
    report = repair(tmp_path,src,names)
    assert report["applied"] and report["separated_palms"]==["L"]
    assert report["recovered_accessory_px"]>0 and report["removed_matte_px"]>0
    assert np.array_equal(original,src)
    assert _layer(tmp_path,"accessories")[79*scale,130*scale,3]==255
    for side in ("L","R"):
        assert report["arm_overlap_px"][side]>0
        hand = _layer(tmp_path,"hand_"+side)
        lower = _layer(tmp_path,"arm_lower_"+side)
        assert (hand[:,:,3] & lower[:,:,3]).any()
        assert np.array_equal(src[hand[...,3]>0],hand[hand[...,3]>0])
    # No visible pixel is created outside the source silhouette.
    visible = np.logical_or.reduce([_layer(tmp_path,key)[...,3]>0 for key in names])
    assert not np.any(visible & (src[...,3]==0))


@pytest.mark.parametrize("options", [{"bare":True},{"raised":True},{"split":False}])
def test_avoids_other_poses_bare_arms_and_intact_ornaments(tmp_path,options):
    src, names = _drawing(tmp_path,**options)
    before = {p.name:p.read_bytes() for p in tmp_path.glob("*.png")}
    assert repair(tmp_path,src,names)=={"applied":False}
    assert before=={p.name:p.read_bytes() for p in tmp_path.glob("*.png")}


def test_existing_alpha_gap_is_not_an_error(tmp_path):
    src,names = _drawing(tmp_path,pocket=False)
    report = repair(tmp_path,src,names)
    assert report["applied"] and report["removed_matte_px"]==0


def test_incomplete_input_is_untouched(tmp_path):
    src,names = _drawing(tmp_path)
    del names['hand_R']
    assert not repair(tmp_path,src,names)["applied"]


def test_only_retire_fully_reassigned_generated_layer(tmp_path):
    src, names = _drawing(tmp_path)
    acc = _layer(tmp_path, "accessories").copy()
    acc[:100] = 0  # remove the independent chest pin from the test input
    Image.fromarray(acc).save(tmp_path / "accessories.png")
    sidecar = tmp_path / "personal.png"
    sidecar.write_bytes(b"not part of this run")
    result = repair(tmp_path, src, names)
    assert result["removed_layers"] == ["accessories"]
    assert "accessories" not in names
    assert not (tmp_path / "accessories.png").exists()
    assert sidecar.read_bytes() == b"not part of this run"
    assert not repair(tmp_path, src, names)["applied"]
