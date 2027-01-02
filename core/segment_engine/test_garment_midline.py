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


def test_collar_band_anchors_to_neck_below_jaw():
    """A broad shirt should yield a collar at the neck contact, not its shoulders."""
    clothes = np.zeros((240, 200), bool)
    clothes[70:190, 35:165] = True
    neck = np.zeros_like(clothes)
    neck[40:90, 85:115] = True
    face = np.zeros_like(clothes)
    face[10:45, 70:130] = True

    parts, derived = split_garment_details(
        {"face": face, "neck": neck, "clothes_top": clothes}, (200, 240))

    assert "collar" in derived
    collar = parts["collar"]
    assert collar.any()
    # The collar is supported by the lower neck and remains disjoint from the
    # retained torso mask after promotion.
    ys = np.where(collar)[0]
    assert int(ys.min()) >= 84
    assert int(ys.max()) <= 100
    assert not np.any(collar & parts["clothes_top"])
    np.testing.assert_array_equal(collar | parts["clothes_top"], clothes)


def test_exposed_chest_is_retained_in_torso_instead_of_collar():
    clothes = np.zeros((240, 200), bool)
    clothes[70:190, 35:165] = True
    neck = np.zeros_like(clothes)
    neck[40:90, 85:115] = True
    rgb = np.full((240, 200, 3), (246, 201, 169), np.uint8)
    parts, derived = split_garment_details(
        {"neck": neck, "clothes_top": clothes}, (200, 240), rgb)
    assert "collar" not in derived
    np.testing.assert_array_equal(parts["clothes_top"], clothes)


def test_raised_hand_does_not_create_cuff_on_elbow():
    arm = np.zeros((200, 200), bool)
    arm[50:180, 50:80] = True
    hand = arm & False
    hand[10:50, 50:80] = True
    parts, derived = split_garment_details({"arm_L": arm, "hand_L": hand}, (200, 200))
    assert "cuff_L" not in derived
    np.testing.assert_array_equal(parts["arm_L"], arm)


def test_sparse_necklace_over_skin_is_not_promoted_to_collar():
    import cv2

    clothes = np.zeros((180, 160), bool)
    clothes[45:130, 40:120] = True
    neck = clothes & False
    neck[20:65, 60:100] = True
    rgb = np.full((180, 160, 3), (246, 201, 169), np.uint8)
    cv2.line(rgb, (50, 63), (80, 75), (50, 50, 50), 2)
    cv2.line(rgb, (80, 75), (110, 63), (50, 50, 50), 2)
    parts, derived = split_garment_details(
        {"neck": neck, "clothes_top": clothes}, (160, 180), rgb)
    assert "collar" not in derived
    np.testing.assert_array_equal(parts["clothes_top"], clothes)
