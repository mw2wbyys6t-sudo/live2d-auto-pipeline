import numpy as np
from core.segment_engine.part_split import split_garment_details


def test_hem_stays_with_torso_when_face_extent_changes():
    bottom = np.zeros((240, 200), bool)
    bottom[110:210, 45:155] = True
    neck = np.zeros_like(bottom)
    neck[42:60, 91:109] = True
    results = []
    for start in (65, 71):
        face = np.zeros_like(bottom)
        face[10:42, start:125] = True
        parts, _ = split_garment_details(
            {"face": face, "neck": neck, "clothes_bottom": bottom}, (200, 240))
        results.append(parts)
    for side in ("skirt_hem_L", "skirt_hem_R"):
        np.testing.assert_array_equal(results[0][side], results[1][side])
