"""Regression tests for full-body contact and reveal failures."""

import numpy as np
import pytest
from PIL import Image

from core.segment_engine import neural
from core.segment_engine.motion_contacts import (
    clean_dark_backdrop,
    make_skirt_lining,
    overlap_boot_cuff,
    repair_lower_contacts,
)


def test_lama_resizes_context_without_a_black_ring(monkeypatch):
    class Model:
        def run(self, _, feeds):
            data, mask = feeds["image"][0], feeds["mask"][0, 0].astype(bool)
            assert mask.any() and (~mask).any()
            assert (data[:, mask] == 0).all()
            np.testing.assert_allclose(data[:, ~mask], 200 / 255, atol=1e-5)
            return [np.full_like(feeds["image"], 201)]

    monkeypatch.setattr(neural, "model", lambda name: Model())
    hole = np.zeros((65, 71), bool)
    hole[18:55, 10:57] = True
    rgb = np.full((*hole.shape, 3), 200, np.uint8)
    obs = rgb.copy()
    obs[hole] = 0
    result = neural.generate(obs, ~hole, hole, rgb)
    np.testing.assert_array_equal(result[~hole], rgb[~hole])


def test_connected_gradient_removed_but_enclosed_dark_shadows_remain():
    src = np.full((150, 150, 4), (27, 33, 38, 255), np.uint8)
    src[23:127, 40:110] = (202, 165, 116, 255)
    src[60:85, 60:85, :3] = (27, 33, 38)
    for x in range(20, 40):
        src[40:110, x, :3] += x-20
    cut = src.copy()
    cut[:, :, 3] = 0
    cut[23:127, 40:110, 3] = 255
    cut[40:110, 20:40, 3] = 255
    out, count = clean_dark_backdrop(Image.fromarray(src), Image.fromarray(cut))
    assert count == 20*70 and not np.asarray(out)[40:110, 20:40, 3].any()
    np.testing.assert_array_equal(np.asarray(out)[23:127, 40:110], cut[23:127, 40:110])
    src[5, 6, 3] = 89
    assert clean_dark_backdrop(Image.fromarray(src), Image.fromarray(cut))[1] == 0


def _paired_legs():
    shape = (400, 230)
    parts = {k: np.zeros(shape, bool) for k in
             ("face", "clothes_bottom", "legs", "footwear", "tail", "accessories")}
    parts["face"][:35, 85:126] = True
    parts["clothes_bottom"][150:215, 48:182] = True
    skin = (206, 147, 102, 255)
    image = np.zeros((*shape, 4), np.uint8)
    image[parts["face"]] = skin
    image[parts["clothes_bottom"]] = (21, 83, 95, 255)
    for x, extra in ((78, "tail"), (152, "accessories")):
        parts["legs"][215:300, x-9:x+9] = True
        parts["legs"][300:370, x:x+18] = True
        parts[extra][300:370, x-18:x] = True
        parts["footwear"][370:400, x-18:x+18] = True
        image[175:300, x-9:x+9] = skin
        image[188:192, x-9:x+9] = (31, 12, 26, 255)
        image[300:400, x-18:x+18] = (172, 111, 34, 255)
    return parts, image


def test_boot_and_strap_recovery_preserves_input_union_and_clears_static_edge():
    parts, image = _paired_legs()
    before = np.logical_or.reduce(list(parts.values()))
    stats = repair_lower_contacts(parts, image)
    assert stats["boot_recovered_px"] == 2*36*70
    assert stats["boot_static_edge_before_px"] > 0 and stats["boot_static_edge_after_px"] == 0
    assert parts["footwear"][325, 69] and "tail" not in parts
    assert parts["legs"][190, 80] and not parts["clothes_bottom"][190, 80]
    assert parts["clothes_bottom"][190, 112]
    np.testing.assert_array_equal(np.logical_or.reduce(list(parts.values())), before)
    np.testing.assert_array_equal(sum(parts.values()), before.astype(int))


@pytest.mark.parametrize("reason", ("joined", "one_shoe", "no_flare", "mismatched_skin"))
def test_ambiguous_evidence_is_not_reassigned(reason):
    parts, image = _paired_legs()
    if reason == "joined":
        image[305:327, 93:145] = (100, 120, 40, 255)
    if reason == "one_shoe":
        parts["footwear"][:, :115] = False
    if reason == "no_flare":
        image[230:300, 60:96] = (25, 50, 160, 255)
    if reason == "mismatched_skin":
        image[parts["face"]] = (31, 220, 240, 255)
    stats = repair_lower_contacts(parts, image)
    if reason != "mismatched_skin":
        assert stats["boot_recovered_px"] == 0
    if reason != "no_flare":
        assert stats["hem_recovered_px"] == 0


def test_real_tail_extending_above_boot_is_kept():
    parts, image = _paired_legs()
    parts["tail"][130:315, 54:62] = True
    original = parts["tail"].copy()
    repair_lower_contacts(parts, image)
    np.testing.assert_array_equal(parts["tail"], original)


def test_cuff_extension_only_under_opaque_material():
    calf = np.zeros((80, 80, 4), np.uint8)
    cuff = calf.copy()
    calf[10:30, 20:47] = (45, 111, 132, 255)
    calf[29, 31:35, :3] = (200, 80, 125)
    cuff[30:55, 10:60] = (20, 70, 110, 255)
    cuff[33:36, 26:32, 3] = 120
    original = calf.copy()
    assert overlap_boot_cuff(calf, cuff) > 0
    assert np.array_equal(calf[30, 33], original[29, 33])
    assert not calf[33:, 28, 3].any()
    np.testing.assert_array_equal(calf[cuff[..., 3] < 255], original[cuff[..., 3] < 255])
    assert overlap_boot_cuff(calf, cuff) == 0


def test_skirt_lining_uses_only_bracketed_hidden_thigh_pixels():
    from core.segment_engine.composer import LayerComposer

    parts, image = _paired_legs()
    repair_lower_contacts(parts, image)
    parts["thigh_L"] = parts["legs"] & (np.arange(image.shape[1]) < 110)
    parts["thigh_R"] = parts["legs"] & ~parts["thigh_L"]
    layer = make_skirt_lining(parts, image)
    assert layer is not None
    assert layer[181, 78].tolist() == [21, 83, 95, 255]
    assert not layer[~parts["legs"]].any() and not layer[215:].any()
    order = LayerComposer.STANDARD_LAYER_ORDER
    assert order.index("skirt_side") < order.index("thigh_L") < order.index("skirt_inner")
    parts["clothes_bottom"][:, 153:] = False
    assert make_skirt_lining(parts, image) is None
