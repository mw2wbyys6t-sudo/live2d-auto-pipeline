import numpy as np

from core.segment_engine.standard_hierarchy import (
    STANDARD_PARAMETER_GROUPS,
    build_standard_hierarchy_and_cdi3,
    extract_standard_sublayers,
    sanitize_eye_midline,
    sanitize_mouth_bounds,
)


def test_eye_midline_prevents_cross_bridge_bleed():
    h, w = 100, 100
    face = np.zeros((h, w), dtype=bool)
    face[20:80, 20:80] = True  # mid_x = 50
    ew_l = np.zeros((h, w), dtype=bool)
    ew_l[35:45, 25:42] = True
    ew_r = np.zeros((h, w), dtype=bool)
    ew_r[35:45, 30:75] = True  # bleeds across nose bridge

    out, clipped = sanitize_eye_midline(
        {"face": face, "eyewhite_left": ew_l, "eyewhite_right": ew_r}
    )
    assert clipped > 0
    assert out["eyewhite_right"][:, :50].sum() == 0
    assert out["eyewhite_left"][:, 51:].sum() == 0


def test_eye_midline_clips_plural_eyes_keys_and_returns_to_face():
    h, w = 100, 100
    face = np.zeros((h, w), dtype=bool)
    face[20:80, 20:80] = True
    eye_l = np.zeros((h, w), dtype=bool)
    eye_l[35:45, 28:46] = True
    eye_r = np.zeros((h, w), dtype=bool)
    eye_r[35:45, 38:72] = True  # bleeds across bridge into left eye
    mid = int(round(0.5 * (float(np.nonzero(eye_l)[1].min()) + float(np.nonzero(eye_r)[1].max()))))

    out, clipped = sanitize_eye_midline(
        {"face": face, "eyes_left": eye_l, "eyes_right": eye_r}
    )
    assert clipped > 0
    assert out["eyes_right"][:, :mid].sum() == 0
    assert out["eyes_left"][:, mid + 1 :].sum() == 0
    assert (out["face"] | out["eyes_left"] | out["eyes_right"]).sum() == (face | eye_l | eye_r).sum()


def test_mouth_bounds_clamps_wide_cheek_lips():
    h, w = 100, 100
    face = np.zeros((h, w), dtype=bool)
    face[20:80, 20:80] = True
    lip = np.zeros((h, w), dtype=bool)
    lip[62:68, 22:78] = True  # span 56 > 0.42 * 60 = 25

    out, clipped = sanitize_mouth_bounds({"face": face, "lip_lower": lip})
    assert clipped > 0
    xs = np.nonzero(out["lip_lower"])[1]
    assert int(xs.max() - xs.min() + 1) <= 27


def test_extracts_side_hair_and_shadow_sublayers():
    h, w = 120, 120
    rgba = np.full((h, w, 4), (240, 220, 210, 255), dtype=np.uint8)
    face = np.zeros((h, w), dtype=bool)
    face[20:80, 30:90] = True
    hf = np.zeros((h, w), dtype=bool)
    hf[10:70, 20:100] = True
    # Darken forehead band under bangs
    rgba[20:42, 35:85, :3] = 160
    neck = np.zeros((h, w), dtype=bool)
    neck[80:110, 50:70] = True
    rgba[80:92, 50:70, :3] = 165

    out, stats = extract_standard_sublayers(
        {"face": face, "hair_front": hf, "neck": neck}, rgba
    )
    assert "hair_side_L" in out and "hair_side_R" in out
    assert "face_shadow" in out and stats["face_shadow_px"] >= 60
    assert "neck_shadow" in out and stats["neck_shadow_px"] >= 40


def test_builds_21_group_cdi3_and_hierarchical_paths():
    entries = [
        {"name": "hair_back"},
        {"name": "neck"},
        {"name": "neck_shadow"},
        {"name": "face"},
        {"name": "face_shadow"},
        {"name": "eyewhite_left"},
        {"name": "hair_side_L"},
        {"name": "hair_front"},
    ]
    hierarchy, cdi3 = build_standard_hierarchy_and_cdi3(entries)
    assert len(cdi3["ParameterGroups"]) == len(STANDARD_PARAMETER_GROUPS) == 21
    assert cdi3["Version"] == 3
    assert hierarchy["layer_count"] == len(entries)
    paths = {e["name"]: e["group_path"] for e in entries}
    assert paths["hair_back"] == "头/后发"
    assert paths["hair_side_L"] == "头/侧发"
    assert paths["face_shadow"] == "头/脸/阴影"
    assert paths["neck_shadow"] == "身体/脖子/阴影"
    assert paths["eyewhite_left"] == "头/五官/左眼"
