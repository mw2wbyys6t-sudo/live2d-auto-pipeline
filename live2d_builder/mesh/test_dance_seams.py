"""Local seam regressions for arm sweeps and garment attachment."""
import numpy as np
from PIL import Image

from live2d_builder.mesh.edge_bleed import (
    garment_attachment, prepare_shoulder_overlap, reattach_sleeve_slivers,
)
from live2d_builder.physics.config import PhysicsBuilder


def _panel(bounds, color=(41, 22, 70, 255)):
    panel = Image.new("RGBA", (180, 220))
    panel.paste(color, bounds)
    return panel


def test_hidden_seam_cap_keeps_rest_art_and_existing_sleeve():
    shirt = _panel((75, 16, 161, 112), (200, 128, 192, 255))
    sleeve = _panel((30, 20, 75, 104))
    fixed, centre = prepare_shoulder_overlap(sleeve, shirt, (61., 32.))
    assert 61. < centre[0] < 75. and 30. <= centre[1] <= 44.
    src, dst = map(np.asarray, (sleeve, fixed))
    assert np.count_nonzero(dst[:,:,3]) > np.count_nonzero(src[:,:,3])
    assert np.array_equal(dst[src[:,:,3] > 0], src[src[:,:,3] > 0])
    assert np.array_equal(np.asarray(Image.alpha_composite(sleeve, shirt)),
                          np.asarray(Image.alpha_composite(fixed, shirt)))


def test_no_repaint_when_separated_tinted_or_artist_backed():
    sleeve = _panel((30, 20, 75, 104))
    for shirt in (_panel((90, 16, 161, 112)), _panel((75, 16, 161, 112), (21, 5, 4, 140)),
                  _panel((54, 16, 161, 112))):
        fixed, centre = prepare_shoulder_overlap(sleeve, shirt, (61., 32.))
        assert fixed is sleeve and centre == (61., 32.)


def test_wrong_panel_island_transfers_texels_without_deleting_details():
    skirt = _panel((66, 80, 156, 172))
    skirt.paste((170, 89, 21, 255), (48, 51, 50, 54))
    arm = _panel((50, 26, 74, 75))
    layers = {"clothes_bottom":skirt, "arm_upper_R":arm}
    corrected, moved = reattach_sleeve_slivers(layers, {})
    assert moved == {"arm_upper_R":6}
    assert corrected["arm_upper_R"].getpixel((48, 52)) == (170, 89, 21, 255)
    assert corrected["clothes_bottom"].getpixel((48, 52))[3] == 0
    assert np.array_equal(np.asarray(Image.alpha_composite(arm, skirt)), np.asarray(
        Image.alpha_composite(corrected["arm_upper_R"], corrected["clothes_bottom"])))
    assert reattach_sleeve_slivers(layers, {"arm_upper_R":.4})[1] == {}
    assert reattach_sleeve_slivers({**layers, "arm_upper_L":arm}, {})[1] == {}


def test_only_ornaments_touching_lower_garment_change_their_parent():
    skirt = _panel((50, 92, 130, 168))
    strap = _panel((122, 110, 136, 200))
    assert .6 < garment_attachment(strap, skirt) < .7
    for prop in (_panel((120, 17, 140, 54)), _panel((135, 96, 145, 202)),
                 _panel((124, 130, 154, 164))):
        assert garment_attachment(prop, skirt) is None
    for garment, prefix in ((False, "ParamAngle"), (True, "ParamBodyAngle")):
        builder = PhysicsBuilder()
        builder.build_accessory_physics(["accessories"], garment=garment)
        group = builder.to_physics3_json()["PhysicsSettings"][0]
        assert {v["Source"]["Id"] for v in group["Input"]} == {prefix+s for s in "XYZ"}
        assert group["Output"][0]["Destination"]["Id"] == "ParamAccessorySwing"
