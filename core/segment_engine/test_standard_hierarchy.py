import numpy as np
import pytest

from core.segment_engine.standard_hierarchy import (
    STANDARD_PARAMETER_GROUPS,
    build_standard_hierarchy_and_cdi3,
    classify_hierarchy_node,
    extract_standard_sublayers,
    sanitize_eye_midline,
    sanitize_mouth_bounds,
)


@pytest.mark.parametrize("name,parent,label", [
    ("arm_lower_R", "Part_ArmR", "右臂"),
    ("arm_lower_L", "Part_ArmL", "左臂"),
    ("arm_lower", "Part_Arms", "手臂"),
    ("arm_lower_right", "Part_ArmR", "右臂"),
    ("armLowerR", "Part_ArmR", "右臂"),
    ("leftArm", "Part_ArmL", "左臂"),
    ("forearm_R", "Part_ArmR", "右臂"),
    ("cuff-right", "Part_ArmR", "右臂"),
    ("leg_lower_R", "Part_LegR", "右腿"),
    ("boot_lace", "Part_Legs", "腿"),
    ("eyelash_lower_R", "Part_EyeR", "右眼"),
    ("eye_light", "Part_Eyes", "眼睛"),
    ("eye_bright", "Part_Eyes", "眼睛"),
    ("eyes_left", "Part_EyeL", "左眼"),
    ("eye_highlight_L2", "Part_EyeL", "左眼"),
])
def test_explicit_hierarchy_side_matches_tokens_not_material_words(name, parent, label):
    node = classify_hierarchy_node(name)
    assert node["parent_part"] == parent
    assert node["group_path"].split("/")[-1] == label


def test_lower_arm_and_hand_share_the_same_hierarchy_and_cdi3_parent():
    names = ["arm_upper_R", "arm_lower_R", "hand_R", "arm_lower_L", "hand_L"]
    entries = [{"name": name} for name in names]
    hierarchy, cdi3 = build_standard_hierarchy_and_cdi3(entries)
    paths = {group["path"]: group["layers"] for group in hierarchy["groups"]}
    assert paths["身体/手臂/右臂"] == names[:3]
    assert paths["身体/手臂/左臂"] == names[3:]
    assert [row["name"] for row in entries] == names
    assert [row["parent_part"] for row in entries] == ["Part_ArmR"] * 3 + ["Part_ArmL"] * 2
    assert [p["Id"] for p in cdi3["Parts"] if p["Id"].startswith("Part_Arm")] == [
        "Part_ArmR", "Part_ArmL"]
    assert classify_hierarchy_node("hair_side_lower_R")["display_name"] == "右侧发"
    assert classify_hierarchy_node("hair_side_L2")["display_name"] == "左侧发"
    assert classify_hierarchy_node("hair_side_long")["display_name"] == "侧发"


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


def test_colored_iris_captured_in_eyes_and_saturation_split():
    """明亮彩色虹膜（翠绿/天蓝）应完整归入 eyes_* 且 split_eye_parts 按饱和度保留在 irides_* 中，绝不渗入 hair_back。"""
    from PIL import Image
    from core.segment_engine.part_split import split_eye_parts
    from core.segment_engine.self_split import SelfSplitSegmenter

    h, w = 360, 240
    arr = np.zeros((h, w, 4), dtype=np.uint8)
    arr[20:105, 45:195] = (251, 209, 195, 255)
    arr[105:195, 72:168] = (255, 240, 225, 255)
    # 白色眼白 + 高亮翠绿虹膜（高明度但高饱和度）
    arr[130:156, 82:112] = (252, 252, 255, 255)
    arr[130:156, 128:158] = (252, 252, 255, 255)
    arr[133:153, 89:105] = (80, 215, 130, 255)
    arr[133:153, 135:151] = (80, 215, 130, 255)
    arr[195:330, 65:175] = (180, 225, 210, 255)

    parts, _ = SelfSplitSegmenter().segment_detailed(Image.fromarray(arr, "RGBA"))
    assert "eyes_left" in parts and "eyes_right" in parts
    hb = parts.get("hair_back", np.zeros((h, w), dtype=bool))
    assert int(hb[133:153, 89:105].sum()) == 0, "左眼绿虹膜渗入了 hair_back"
    assert int(hb[133:153, 135:151].sum()) == 0, "右眼绿虹膜渗入了 hair_back"

    split, _ = split_eye_parts(parts, arr[..., :3])
    assert "irides_left" in split and "eyewhite_left" in split
    # 翠绿虹膜核心像素应归 irides_left 而非被高明度误划入 eyewhite_left
    assert int(split["irides_left"][135:151, 91:103].sum()) >= 120


def test_protruding_tail_and_uniform_cardigan_sleeves():
    """纯色宽开衫应沿肩-腋切出外展衣袖到 arms，腰线以下远外侧大型兽尾应归为 tail。"""
    from core.segment_engine.face_detect import estimate_anchors_from_box
    from core.segment_engine.self_split import _Comp, _Geometry, _assign_part, _carve_uniform_sleeves

    h, w = 1000, 800
    fg = np.zeros((h, w), dtype=bool)
    fg[80:940, 280:520] = True
    anchors = estimate_anchors_from_box((320, 120, 480, 280))
    geo = _Geometry(anchors, fg)

    # 1) 远外侧大型白狐尾 -> tail
    tail_comp = _Comp(label=1, area=18000, bbox=(515, 680, 710, 840), mean_rgb=np.array([210.0, 212.0, 220.0]))
    _assign_part(tail_comp, geo, fg)
    assert tail_comp.part == "tail", f"期望归为 tail，实际为 {tail_comp.part}"

    # 2) 纯色宽开衫外展袖管 -> arms
    ct = np.zeros((h, w), dtype=bool)
    ct[320:580, 170:630] = True
    cb = np.zeros((h, w), dtype=bool)
    cb[580:840, 310:490] = True
    parts = _carve_uniform_sleeves({"clothes_top": ct, "clothes_bottom": cb}, fg, geo)
    assert "arms" in parts and int(parts["arms"].sum()) >= 8000
    assert int(parts["clothes_top"].sum()) < int(ct.sum())
