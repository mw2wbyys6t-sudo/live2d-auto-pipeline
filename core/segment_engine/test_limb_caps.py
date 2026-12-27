import numpy as np
from PIL import Image

from core.segment_engine.composer import LayerComposer


def test_knee_overlap_uses_real_calf_pixels_without_expanding_silhouette(tmp_path):
    h, w = 180, 120
    thigh = np.zeros((h, w, 4), dtype=np.uint8)
    calf = thigh.copy()
    thigh[20:90, 40:64] = (120, 110, 140, 255)
    calf[90:160, 42:61] = (110, 100, 130, 255)
    calf[90:160, 42, 3] = 96
    calf[90:160, 60, 3] = 180
    calf[90:110, 50:53, :3] = (50, 55, 75)
    layers = {}
    for name, array in (("thigh_L", thigh), ("calf_L", calf)):
        path = tmp_path / (name + ".png")
        Image.fromarray(array).save(path)
        layers[name] = {"path": str(path)}
    LayerComposer().synthesize_limb_joint_caps(layers, h, w, tmp_path)
    updated = np.array(Image.open(layers["thigh_L"]["path"]))
    introduced = (updated[..., 3] > 0) & (thigh[..., 3] == 0)
    assert introduced.sum() > 100
    assert not (introduced & (calf[..., 3] == 0)).any()
    np.testing.assert_array_equal(updated[introduced], calf[introduced])
    np.testing.assert_array_equal(updated[thigh[..., 3] > 0], thigh[thigh[..., 3] > 0])
