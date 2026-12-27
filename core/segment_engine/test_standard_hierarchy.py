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


def test_porcelain_pale_skin_is_not_stolen_as_eyes():
    from PIL import Image
    from core.segment_engine.self_split import SelfSplitSegmenter

    w, h = 240, 360
    arr = np.zeros((h, w, 4), dtype=np.uint8)
    # Dark gothic hair crown
    arr[24:90, 60:180] = (72, 64, 92, 255)
    # Very pale porcelain face skin (min=222>178, spread=32<34 -> previously triggered _is_light!)
    arr[90:175, 76:164] = (254, 236, 222, 255)
    # Small dark eyes inside face
    arr[118:130, 92:108] = (45, 38, 60, 255)
    arr[118:130, 132:148] = (45, 38, 60, 255)
    # Collar / dark dress
    arr[175:330, 64:176] = (42, 40, 56, 255)
    for y in (90, 175):
        arr[y:y + 2, 64:176] = (15, 15, 20, 255)

    parts, _ = SelfSplitSegmenter().segment_detailed(Image.fromarray(arr, "RGBA"))
    assert "face" in parts and int(parts["face"].sum()) >= 4000
    for k in ("eyes_left", "eyes_right"):
        if k in parts:
            assert int(parts[k].sum()) < 800, f"{k} swallowed porcelain skin: {int(parts[k].sum())}"


def test_peach_pink_crown_hair_separates_from_face_without_yunet(monkeypatch):
    from PIL import Image
    from core.segment_engine import face_detect
    from core.segment_engine.self_split import SelfSplitSegmenter

    # Force pure-CV fallback (no YuNet weights)
    monkeypatch.setattr(face_detect, "find_yunet_model", lambda *a, **k: None)

    w, h = 240, 360
    arr = np.zeros((h, w, 4), dtype=np.uint8)
    # Peach-pink anime hair ([251, 209, 195] triggers skin_mask!)
    arr[20:105, 45:195] = (251, 209, 195, 255)
    # Creamy pale face skin below bangs ([255, 240, 225])
    arr[105:195, 72:168] = (255, 240, 225, 255)
    # Green chibi eyes
    arr[132:154, 86:108] = (60, 165, 110, 255)
    arr[132:154, 132:154] = (60, 165, 110, 255)
    # Mint sweater
    arr[195:330, 65:175] = (180, 225, 210, 255)
    for y in (105, 195):
        arr[y:y + 2, 50:190] = (90, 70, 70, 255)

    parts, _ = SelfSplitSegmenter().segment_detailed(Image.fromarray(arr, "RGBA"))
    hair_px = int(parts.get("hair_front", np.zeros((1, 1), dtype=bool)).sum()) + int(
        parts.get("hair_back", np.zeros((1, 1), dtype=bool)).sum()
    )
    assert hair_px >= 6000, f"peach-pink crown hair was not classified as hair ({hair_px} px)"
    assert "face" in parts and int(parts["face"].sum()) >= 3500
    # Face must stay below the peach crown band
    ys_face = np.nonzero(parts["face"])[0]
    assert int(ys_face.min()) >= 95, f"face merged upward into peach crown (y_min={int(ys_face.min())})"
