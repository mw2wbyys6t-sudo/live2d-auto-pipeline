"""Commercial Live2D Part Hierarchy & Sublayer Extraction (clean-room schema).

Defines a canonical back-to-front hierarchical folder tree aligned with standard
VTube Studio / Cubism DisplayInfo conventions (Head -> Features/Face/Hair/Ear,
Body -> Neck/Collar/UpperBody/Arms/Skirt/Legs/Tail), emits standard
``hierarchy.json`` and ``standard.cdi3.json`` metadata, and provides real
pixel-grounded sublayer refinements:
  - strict eye midline isolation (prevents L/R eye masks spanning nose bridge)
  - mouth width clamping against face bounds (prevents lips bleeding onto cheeks)
  - side-hair (``hair_side_L`` / ``hair_side_R``) separation from ``hair_front``
  - real ``face_shadow`` (bangs shadow) & ``neck_shadow`` (jaw cast shadow) layers
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np

SCHEMA_VERSION = 1

# Clean-room standard Live2D parameter groups aligned with VTS/Cubism conventions.
STANDARD_PARAMETER_GROUPS: List[Tuple[str, str]] = [
    ("ParamGroup_Switches", "开关与表情"),
    ("ParamGroup_BodyAxis", "身体轴"),
    ("ParamGroup_Controllers", "控制器"),
    ("ParamGroup_Eyes", "眼睛"),
    ("ParamGroup_Mouth", "嘴"),
    ("ParamGroup_VB", "口型与元音"),
    ("ParamGroup_FacePhysics", "五官物理"),
    ("ParamGroup_HairFront", "前发物理"),
    ("ParamGroup_HairSide", "侧发物理"),
    ("ParamGroup_HairBack", "后发物理"),
    ("ParamGroup_Arms", "手臂"),
    ("ParamGroup_Chest", "胸"),
    ("ParamGroup_HeadAcc", "头配饰"),
    ("ParamGroup_Skirt", "裙子"),
    ("ParamGroup_Upper", "上衣"),
    ("ParamGroup_Ears", "兽耳"),
    ("ParamGroup_IdleAnim", "待机动画"),
    ("ParamGroup_EyeAnim", "眼睛动画"),
    ("ParamGroup_Tail", "尾巴"),
    ("ParamGroup_AnimParams", "动画参数"),
    ("ParamGroup_Sparkle", "高光与特效"),
]

# Core real parameters bound to every generated model (no fake dead parameters).
STANDARD_CORE_PARAMETERS: List[Tuple[str, str, str]] = [
    ("AngleX", "ParamGroup_Controllers", "控制器 X (Yaw)"),
    ("AngleY", "ParamGroup_Controllers", "控制器 Y (Pitch)"),
    ("AngleZ", "ParamGroup_Controllers", "控制器 Z (Roll)"),
    ("PositionX", "ParamGroup_Controllers", "位置 X"),
    ("PositionY", "ParamGroup_Controllers", "位置 Y"),
    ("PositionZ", "ParamGroup_Controllers", "位置 Z"),
    ("ParamAngleX", "ParamGroup_BodyAxis", "头部 X"),
    ("ParamAngleY", "ParamGroup_BodyAxis", "头部 Y"),
    ("ParamAngleZ", "ParamGroup_BodyAxis", "头部 Z"),
    ("ParamBodyAngleX", "ParamGroup_BodyAxis", "胸腔 X"),
    ("ParamBodyAngleY", "ParamGroup_BodyAxis", "胸腔 Y"),
    ("ParamBodyAngleZ", "ParamGroup_BodyAxis", "胸腔 Z"),
    ("HipAngleX", "ParamGroup_BodyAxis", "盆骨 X"),
    ("HipAngleY", "ParamGroup_BodyAxis", "盆骨 Y"),
    ("HipAngleZ", "ParamGroup_BodyAxis", "盆骨 Z"),
    ("ParamBreath", "ParamGroup_BodyAxis", "呼吸"),
    ("ParamEyeLOpen", "ParamGroup_Eyes", "左眼 开闭"),
    ("ParamEyeROpen", "ParamGroup_Eyes", "右眼 开闭"),
    ("ParamEyeLSmile", "ParamGroup_Eyes", "左眼 微笑"),
    ("ParamEyeRSmile", "ParamGroup_Eyes", "右眼 微笑"),
    ("ParamEyeBallX", "ParamGroup_Eyes", "眼珠 X"),
    ("ParamEyeBallY", "ParamGroup_Eyes", "眼珠 Y"),
    ("ParamBrowLY", "ParamGroup_Eyes", "左眉 上下"),
    ("ParamBrowRY", "ParamGroup_Eyes", "右眉 上下"),
    ("ParamBrowLAngle", "ParamGroup_Eyes", "左眉 角度"),
    ("ParamBrowRAngle", "ParamGroup_Eyes", "右眉 角度"),
    ("ParamMouthOpenY", "ParamGroup_Mouth", "嘴 开闭"),
    ("ParamMouthForm", "ParamGroup_Mouth", "嘴 变形"),
    ("ParamA", "ParamGroup_VB", "口型 A"),
    ("ParamI", "ParamGroup_VB", "口型 I"),
    ("ParamU", "ParamGroup_VB", "口型 U"),
    ("ParamE", "ParamGroup_VB", "口型 E"),
    ("ParamO", "ParamGroup_VB", "口型 O"),
    ("ParamCheek", "ParamGroup_Switches", "脸红"),
    ("ParamTears", "ParamGroup_Switches", "眼泪"),
    ("ParamEyePhysL", "ParamGroup_FacePhysics", "左眼高光果冻"),
    ("ParamEyePhysR", "ParamGroup_FacePhysics", "右眼高光果冻"),
    ("ParamCheekBounce", "ParamGroup_FacePhysics", "脸颊微弹"),
    ("ParamChestSway", "ParamGroup_Chest", "胸腔/衣领微晃"),
    ("ParamBodySway", "ParamGroup_BodyAxis", "身体弹跳"),
    ("ParamShoulderL", "ParamGroup_BodyAxis", "左肩 呼吸"),
    ("ParamShoulderR", "ParamGroup_BodyAxis", "右肩 呼吸"),
    ("ParamHairSwing", "ParamGroup_HairFront", "前发摇摆"),
    ("ParamHairSwingFrontL", "ParamGroup_HairFront", "左前发摇摆"),
    ("ParamHairSwingFrontR", "ParamGroup_HairFront", "右前发摇摆"),
    ("ParamHairPitch", "ParamGroup_HairFront", "前发纵向回摆"),
    ("ParamHairFrontX", "ParamGroup_HairFront", "前发摆动 X"),
    ("ParamHairFrontY", "ParamGroup_HairFront", "前发摆动 Y"),
    ("ParamHairSwingSideL", "ParamGroup_HairSide", "左侧发摇摆"),
    ("ParamHairSwingSideR", "ParamGroup_HairSide", "右侧发摇摆"),
    ("ParamHairPitchSide", "ParamGroup_HairSide", "侧发纵向回摆"),
    ("ParamHairSideLX", "ParamGroup_HairSide", "左侧发 X"),
    ("ParamHairSideRX", "ParamGroup_HairSide", "右侧发 X"),
    ("ParamHairSwingBack", "ParamGroup_HairBack", "后发摇摆"),
    ("ParamHairPitchBack", "ParamGroup_HairBack", "后发纵向回摆"),
    ("ParamHairBackX", "ParamGroup_HairBack", "后发摆动 X"),
    ("ParamHairBackY", "ParamGroup_HairBack", "后发摆动 Y"),
    ("ParamArmLA", "ParamGroup_Arms", "左臂 摆动"),
    ("ParamArmRA", "ParamGroup_Arms", "右臂 摆动"),
    ("ParamSkirtSwing", "ParamGroup_Skirt", "裙摆 摇摆"),
    ("ParamSkirtHemSwing", "ParamGroup_Skirt", "裙下摆 摇摆"),
    ("ParamSkirtX", "ParamGroup_Skirt", "裙摆 X"),
    ("ParamAccessorySwing", "ParamGroup_HeadAcc", "头饰 摇摆"),
    ("ParamEarSwing", "ParamGroup_Ears", "兽耳 摇摆"),
    ("ParamEarL", "ParamGroup_Ears", "左耳 物理"),
    ("ParamEarR", "ParamGroup_Ears", "右耳 物理"),
    ("ParamTailSwing", "ParamGroup_Tail", "尾巴 摇摆"),
    ("ParamTailX", "ParamGroup_Tail", "尾巴 X"),
]


def _layer_side(name: str) -> str:
    """Match an explicit side token. 'lower', 'lash' and 'bright' are not sides."""
    # Keep compound names such as leftArm and armLowerR, and numbered
    # strands such as hair_side_L2. Prefer the suffix in nested names.
    tokens = re.split(r"(?<=[a-z])(?=[A-Z])|[^A-Za-z]+", name)
    for token in reversed(tokens):
        if token.lower() in ("l", "left"):
            return "L"
        if token.lower() in ("r", "right"):
            return "R"
    return ""


def classify_hierarchy_node(name: str) -> Dict[str, str]:
    """Map a layer name to its commercial Live2D folder path and Chinese display name."""
    low = name.lower()
    side = _layer_side(name)
    if low == "underlay":
        return {"group_path": "系统/垫底层", "parent_part": "Root", "display_name": "垫底层"}
    if "hair_back" in low or "back_hair" in low or "scalp" in low:
        return {"group_path": "头/后发", "parent_part": "Part_HairBack", "display_name": name}
    if "ahoge" in low:
        return {"group_path": "头/呆毛", "parent_part": "Part_HairFront", "display_name": "呆毛"}
    if "hair_side" in low or "side_hair" in low:
        label = {"L": "左侧发", "R": "右侧发"}.get(side, "侧发")
        return {"group_path": "头/侧发", "parent_part": "Part_HairSide", "display_name": label}
    if "hair_front" in low or "bang" in low or low == "hair":
        return {"group_path": "头/前发", "parent_part": "Part_HairFront", "display_name": name}
    if "ear" in low and "wear" not in low and "tear" not in low and "forearm" not in low:
        return {"group_path": "头/耳朵", "parent_part": "Part_Ears", "display_name": name}
    if "eyebrow" in low or "brow" in low:
        return {"group_path": "头/五官/眉毛", "parent_part": "Part_Eyebrows", "display_name": name}
    if any(k in low for k in ("eyewhite", "eye_white", "irides", "iris", "pupil", "highlight", "eyelid", "eyelash", "eye_", "eyes_")):
        side_cn = {"L": "左眼", "R": "右眼"}.get(side, "眼睛")
        part_id = "Part_EyeL" if side_cn == "左眼" else ("Part_EyeR" if side_cn == "右眼" else "Part_Eyes")
        return {"group_path": f"头/五官/{side_cn}", "parent_part": part_id, "display_name": name}
    if "tear" in low or "sweat" in low or "effect" in low:
        return {"group_path": "头/五官/表情特效", "parent_part": "Part_Effects", "display_name": name}
    if "nose" in low:
        return {"group_path": "头/五官/鼻子", "parent_part": "Part_Nose", "display_name": "鼻子"}
    if any(k in low for k in ("mouth", "lip", "tongue", "teeth")):
        return {"group_path": "头/五官/嘴", "parent_part": "Part_Mouth", "display_name": name}
    if "cheek" in low or "blush" in low:
        return {"group_path": "头/五官/脸红", "parent_part": "Part_Cheek", "display_name": "脸红"}
    if "face_shadow" in low:
        return {"group_path": "头/脸/阴影", "parent_part": "Part_Face", "display_name": "脸阴影"}
    if "face" in low or "head" in low:
        return {"group_path": "头/脸/脸底", "parent_part": "Part_Face", "display_name": "脸底"}
    if "neck_shadow" in low:
        return {"group_path": "身体/脖子/阴影", "parent_part": "Part_Neck", "display_name": "颈阴影"}
    if "neck" in low:
        return {"group_path": "身体/脖子/颈底", "parent_part": "Part_Neck", "display_name": "脖子"}
    if "collar" in low or "tie" in low or "brooch" in low or "neckwear" in low:
        return {"group_path": "身体/领子", "parent_part": "Part_Collar", "display_name": name}
    if "skirt_inner" in low:
        return {"group_path": "身体/裙子/裙内", "parent_part": "Part_Skirt", "display_name": "裙内衬"}
    if "skirt_back" in low or "bottomwear_back" in low:
        return {"group_path": "身体/裙子/裙后", "parent_part": "Part_Skirt", "display_name": "裙后片"}
    if "skirt" in low or "bottomwear" in low or "clothes_bottom" in low:
        return {"group_path": "身体/裙子/裙前", "parent_part": "Part_Skirt", "display_name": name}
    if any(k in low for k in ("arm", "sleeve", "cuff", "hand")):
        side_cn = {"L": "左臂", "R": "右臂"}.get(side, "手臂")
        part_id = "Part_ArmL" if side_cn == "左臂" else ("Part_ArmR" if side_cn == "右臂" else "Part_Arms")
        return {"group_path": f"身体/手臂/{side_cn}", "parent_part": part_id, "display_name": name}
    if any(k in low for k in ("leg", "thigh", "calf", "sock", "boot", "shoe", "foot")):
        side_cn = {"L": "左腿", "R": "右腿"}.get(side, "腿")
        part_id = "Part_LegL" if side_cn == "左腿" else ("Part_LegR" if side_cn == "右腿" else "Part_Legs")
        return {"group_path": f"身体/腿/{side_cn}", "parent_part": part_id, "display_name": name}
    if "tail" in low:
        return {"group_path": "身体/尾巴", "parent_part": "Part_Tail", "display_name": "尾巴"}
    if "clothes" in low or "top" in low or "waist" in low or "chest" in low:
        return {"group_path": "身体/上身", "parent_part": "Part_UpperBody", "display_name": name}
    if "accessor" in low or "headwear" in low or "eyewear" in low:
        return {"group_path": "身体/配饰", "parent_part": "Part_Accessories", "display_name": name}
    return {"group_path": "身体/其他", "parent_part": "Part_Body", "display_name": name}


def _face_box_from_masks(part_masks: Dict[str, np.ndarray]) -> Optional[Tuple[int, int, int, int]]:
    face = part_masks.get("face")
    if face is None:
        face = part_masks.get("face_base")
    if face is None:
        return None
    ys, xs = np.nonzero(face)
    if ys.size < 64:
        return None
    return int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())


def sanitize_eye_midline(part_masks: Dict[str, np.ndarray]) -> Tuple[Dict[str, np.ndarray], int]:
    """Enforce strict nose-bridge midline isolation for L/R eye layers so no eye
    mask ever swallows pixels from the opposite eye (fixes gothic/wolf cases)."""
    fbox = _face_box_from_masks(part_masks)
    if fbox is None:
        return part_masks, 0
    fx0, fy0, fx1, fy1 = fbox
    mid_x = int(round(0.5 * (fx0 + fx1)))
    out = dict(part_masks)
    h, w = next(iter(out.values())).shape
    xx = np.arange(w)[None, :]
    clipped_px = 0

    eye_prefixes = (
        "eyes_",
        "eyewhite",
        "eye_white",
        "irides",
        "eye_iris",
        "eye_pupil",
        "eye_highlight",
        "eyelid",
        "eyelash",
    )
    # Detect whether naming convention puts _left on viewer-left (mean_x < mid_x) or viewer-right
    l_sample = out.get("eyewhite_left")
    if l_sample is None:
        l_sample = out.get("eyes_left")
    r_sample = out.get("eyewhite_right")
    if r_sample is None:
        r_sample = out.get("eyes_right")
    left_is_viewer_left = True
    if l_sample is not None and r_sample is not None:
        lx = np.nonzero(l_sample)[1]
        rx = np.nonzero(r_sample)[1]
        if lx.size > 0 and rx.size > 0:
            left_is_viewer_left = float(lx.mean()) < float(rx.mean())
            # Use outer eye corners so interior bridge bleed never skews the midline,
            # while still avoiding face-bbox skew from side bangs or asymmetric ears.
            if left_is_viewer_left:
                mid_x = int(round(0.5 * (float(lx.min()) + float(rx.max()))))
            else:
                mid_x = int(round(0.5 * (float(rx.min()) + float(lx.max()))))

    face_key = "face" if "face" in out else ("face_base" if "face_base" in out else None)
    for key, mask in list(out.items()):
        low = key.lower()
        if not any(low.startswith(p) for p in eye_prefixes):
            continue
        is_left = low.endswith("_left") or low.endswith("_l")
        is_right = low.endswith("_right") or low.endswith("_r")
        if not (is_left or is_right):
            continue
        on_viewer_left = is_left if left_is_viewer_left else is_right
        keep = (xx <= mid_x) if on_viewer_left else (xx >= mid_x)
        m = np.asarray(mask, dtype=bool)
        new_mask = m & keep
        spill = m & ~new_mask
        removed = int(spill.sum())
        if removed > 0 and int(new_mask.sum()) >= 16:
            out[key] = new_mask
            if face_key is not None:
                out[face_key] = np.asarray(out[face_key], dtype=bool) | spill
            clipped_px += removed
    return out, clipped_px


def sanitize_mouth_bounds(part_masks: Dict[str, np.ndarray]) -> Tuple[Dict[str, np.ndarray], int]:
    """Clamp mouth/lip masks strictly inside the central mouth zone so wide cheek
    regions are never mislabeled as lips (fixes chibi proportions)."""
    fbox = _face_box_from_masks(part_masks)
    if fbox is None:
        return part_masks, 0
    fx0, fy0, fx1, fy1 = fbox
    fw = max(1, fx1 - fx0)
    fh = max(1, fy1 - fy0)
    fcx = 0.5 * (fx0 + fx1)
    mx0 = int(round(fcx - fw * 0.21))
    mx1 = int(round(fcx + fw * 0.21))
    my0 = int(round(fy0 + fh * 0.58))
    my1 = int(round(fy0 + fh * 0.94))

    out = dict(part_masks)
    h, w = next(iter(out.values())).shape
    zone = np.zeros((h, w), dtype=bool)
    zone[max(0, my0):min(h, my1), max(0, mx0):min(w, mx1)] = True
    clipped_px = 0
    face_ref = out.get("face")
    if face_ref is None:
        face_ref = out.get("face_base")

    for key in ("mouth", "mouth_cavity", "lip_upper", "lip_lower", "teeth", "tongue"):
        mask = out.get(key)
        if mask is None:
            continue
        m = np.asarray(mask, dtype=bool)
        xs = np.nonzero(m)[1]
        if xs.size == 0:
            continue
        span = int(xs.max() - xs.min() + 1)
        if span > int(fw * 0.42):
            kept = m & zone
            spill = m & ~kept
            clipped_px += int(spill.sum())
            if face_ref is not None:
                out["face" if "face" in out else "face_base"] = np.asarray(face_ref, dtype=bool) | spill
                face_ref = out["face" if "face" in out else "face_base"]
            if int(kept.sum()) >= 8:
                out[key] = kept
            else:
                out.pop(key, None)
    return out, clipped_px


def extract_standard_sublayers(
    part_masks: Dict[str, np.ndarray],
    rgba: np.ndarray,
) -> Tuple[Dict[str, np.ndarray], Dict[str, int]]:
    """Extract real pixel-grounded commercial sublayers:
      - ``hair_side_L`` / ``hair_side_R`` split from lateral flanks of ``hair_front``
      - ``face_shadow`` (bangs shadow cast onto forehead/upper face)
      - ``neck_shadow`` (chin/jaw cast shadow on upper neck)
    """
    import cv2

    out = dict(part_masks)
    stats = {"hair_side_px": 0, "face_shadow_px": 0, "neck_shadow_px": 0}
    fbox = _face_box_from_masks(out)
    if fbox is None or rgba.ndim != 3:
        return out, stats

    fx0, fy0, fx1, fy1 = fbox
    fw = max(1, fx1 - fx0)
    fh = max(1, fy1 - fy0)
    fcx = 0.5 * (fx0 + fx1)
    h, w = rgba.shape[:2]
    rgb = rgba[:, :, :3].astype(np.float32)
    luma = 0.299 * rgb[:, :, 0] + 0.587 * rgb[:, :, 1] + 0.114 * rgb[:, :, 2]

    # 1. Split lateral side hair (hair_side_L / hair_side_R) from wide hair_front
    if not any("hair_side" in k.lower() for k in out) and "hair_front" in out:
        hf = np.asarray(out["hair_front"], dtype=bool)
        yy, xx = np.indices((h, w))
        side_y = yy >= fy0 + int(fh * 0.26)
        side_l = hf & side_y & (xx < fx0 + int(fw * 0.20))
        side_r = hf & side_y & (xx > fx1 - int(fw * 0.20))
        remain = hf & ~(side_l | side_r)
        if int(side_l.sum()) >= 220 and int(side_r.sum()) >= 220 and int(remain.sum()) >= 400:
            out["hair_front"] = remain
            out["hair_side_L"] = side_l
            out["hair_side_R"] = side_r
            stats["hair_side_px"] = int(side_l.sum() + side_r.sum())

    # 2. Real bangs shadow on forehead (`face_shadow`)
    face = out.get("face")
    if face is None:
        face = out.get("face_base")
    hair_fg = np.zeros((h, w), dtype=bool)
    for k, m in out.items():
        if any(t in k.lower() for t in ("hair_front", "hair_bangs")):
            hair_fg |= np.asarray(m, dtype=bool)
    if face is not None and hair_fg.any():
        face_b = np.asarray(face, dtype=bool)
        core_luma = float(np.percentile(luma[face_b], 72)) if int(face_b.sum()) >= 64 else 220.0
        dil = cv2.dilate(hair_fg.astype(np.uint8), np.ones((15, 15), np.uint8)).astype(bool)
        yy = np.arange(h)[:, None]
        forehead = yy <= fy0 + int(fh * 0.50)
        shadow = face_b & dil & forehead & (luma < core_luma - 12.0)
        if int(shadow.sum()) >= 60:
            out["face_shadow"] = shadow
            stats["face_shadow_px"] = int(shadow.sum())

    # 3. Real jaw cast shadow on upper neck (`neck_shadow`)
    neck = out.get("neck")
    if neck is not None:
        neck_b = np.asarray(neck, dtype=bool)
        if int(neck_b.sum()) >= 80:
            ys_n = np.nonzero(neck_b)[0]
            ny0, ny1 = int(ys_n.min()), int(ys_n.max())
            nh = max(1, ny1 - ny0)
            core_n = float(np.percentile(luma[neck_b], 75))
            yy = np.arange(h)[:, None]
            upper_neck = yy <= ny0 + int(nh * 0.52)
            n_shadow = neck_b & upper_neck & (luma < core_n - 10.0)
            if int(n_shadow.sum()) >= 40:
                out["neck_shadow"] = n_shadow
                stats["neck_shadow_px"] = int(n_shadow.sum())

    return out, stats


def build_standard_hierarchy_and_cdi3(
    layer_entries: List[Dict],
) -> Tuple[Dict, Dict]:
    """Build commercial-aligned ``hierarchy.json`` tree and ``standard.cdi3.json``."""
    groups_map: Dict[str, List[str]] = {}
    parts_list: List[Dict[str, str]] = []
    seen_parts = set()

    for idx, entry in enumerate(layer_entries):
        name = str(entry.get("name", ""))
        node = classify_hierarchy_node(name)
        entry["group_path"] = node["group_path"]
        entry["parent_part"] = node["parent_part"]
        entry["display_name_cn"] = node["display_name"]
        entry["part_id"] = f"Part_{idx:03d}_{name}"
        groups_map.setdefault(node["group_path"], []).append(name)
        if node["parent_part"] not in seen_parts:
            seen_parts.add(node["parent_part"])
            parts_list.append({"Id": node["parent_part"], "Name": node["group_path"].split("/")[-1]})
        parts_list.append({"Id": entry["part_id"], "Name": node["display_name"]})

    hierarchy = {
        "schema_version": SCHEMA_VERSION,
        "standard_profile": "vts_cubism_commercial_hierarchy_v1",
        "group_count": len(groups_map),
        "layer_count": len(layer_entries),
        "groups": [
            {"path": path, "layers": names}
            for path, names in sorted(groups_map.items())
        ],
    }

    cdi3 = {
        "Version": 3,
        "Parameters": [
            {"Id": pid, "GroupId": gid, "Name": label}
            for pid, gid, label in STANDARD_CORE_PARAMETERS
        ],
        "ParameterGroups": [
            {"Id": gid, "GroupId": "", "Name": label}
            for gid, label in STANDARD_PARAMETER_GROUPS
        ],
        "Parts": parts_list,
    }
    return hierarchy, cdi3


def write_standard_metadata(output_dir: Path, hierarchy: Dict, cdi3: Dict) -> Tuple[Path, Path]:
    h_path = output_dir / "hierarchy.json"
    c_path = output_dir / "standard.cdi3.json"
    h_path.write_text(json.dumps(hierarchy, ensure_ascii=False, indent=2), encoding="utf-8")
    c_path.write_text(json.dumps(cdi3, ensure_ascii=False, indent=2), encoding="utf-8")
    return h_path, c_path


def write_commercial_runtime_pack(
    output_dir: Path,
    layer_entries: List[Dict],
    layer_heights: Optional[Dict[str, float]] = None,
    character_name: str = "character",
) -> Dict:
    """Emit commercial 60fps physics3, atomic Exp3 switches, 60fps Animation clips & vtube.json."""
    from live2d_builder.blendshapes.expressions import ExpressionBuilder
    from live2d_builder.exporter.vtube_json import build_vts_expression_hotkeys, write_vtube_json
    from live2d_builder.motion.motion3 import Motion3Builder
    from live2d_builder.physics.config import PhysicsBuilder, validate_physics_dag

    layer_names = [str(e.get("name", "")) for e in layer_entries if e.get("name")]

    # 1. 60fps Commercial Physics3 (Controller -> Physics -> Driven + Tapered Hair/Cloth + Micro-Physics)
    phys_builder = PhysicsBuilder(fps=60)
    physics_doc = phys_builder.build_commercial_profile(
        layer_names,
        layer_heights=layer_heights,
        controller_driven=True,
    )
    dag_ok, dag_errors = validate_physics_dag(physics_doc)
    if not dag_ok:
        raise ValueError(f"Generated commercial physics3 DAG invalid: {dag_errors}")
    physics_path = output_dir / "standard.physics3.json"
    physics_path.write_text(json.dumps(physics_doc, ensure_ascii=False, indent=2), encoding="utf-8")

    # 2. Atomic mutually-exclusive Exp3 switch pack
    exp_manifest = ExpressionBuilder().export_commercial_pack(str(output_dir))

    # 3. 60fps Animation pack (driving controller inputs, excluding physics output parameters)
    physics_outputs = {
        str((o.get("Destination") or {}).get("Id", ""))
        for s in physics_doc.get("PhysicsSettings") or []
        for o in s.get("Output") or []
    }
    candidate_drivable: Dict[str, List[float]] = {
        "AngleX": [-30.0, 0.0, 30.0],
        "AngleY": [-30.0, 0.0, 30.0],
        "AngleZ": [-30.0, 0.0, 30.0],
        "ParamAngleX": [-30.0, 0.0, 30.0],
        "ParamAngleY": [-30.0, 0.0, 30.0],
        "ParamAngleZ": [-30.0, 0.0, 30.0],
        "ParamBodyAngleX": [-15.0, 0.0, 15.0],
        "ParamBodyAngleY": [-15.0, 0.0, 15.0],
        "ParamBodyAngleZ": [-20.0, 0.0, 20.0],
        "ParamBreath": [0.0, 0.5, 1.0],
        "ParamEyeLOpen": [0.0, 1.0],
        "ParamEyeROpen": [0.0, 1.0],
        "ParamEyeBallX": [-1.0, 0.0, 1.0],
        "ParamEyeBallY": [-1.0, 0.0, 1.0],
        "ParamBrowLY": [-1.0, 0.0, 1.0],
        "ParamBrowRY": [-1.0, 0.0, 1.0],
        "ParamMouthForm": [-1.0, 0.0, 1.0],
        "ParamMouthOpenY": [0.0, 1.0],
        "ParamCheek": [0.0, 1.0],
    }
    if any("arm" in n.lower() for n in layer_names):
        candidate_drivable.update({
            "ParamArmLA": [-160.0, 0.0, 160.0],
            "ParamArmRA": [-160.0, 0.0, 160.0],
            "ParamArmLB": [-135.0, 0.0, 135.0],
            "ParamArmRB": [-135.0, 0.0, 135.0],
        })
    if any(k in n.lower() for n in layer_names for k in ("leg", "thigh", "calf")):
        candidate_drivable.update({
            "ParamLegLA": [-90.0, 0.0, 90.0],
            "ParamLegRA": [-90.0, 0.0, 90.0],
            "ParamLegLB": [-120.0, 0.0, 120.0],
            "ParamLegRB": [-120.0, 0.0, 120.0],
        })

    drivable = {k: v for k, v in candidate_drivable.items() if k not in physics_outputs}
    defaults = {k: (1.0 if k in ("ParamEyeLOpen", "ParamEyeROpen") else (0.5 if k == "ParamBreath" else 0.0)) for k in drivable}
    anim_manifest = Motion3Builder(fps=60.0).export_commercial_animation_pack(
        str(output_dir),
        drivable=drivable,
        defaults=defaults,
    )

    # 4. VTube Studio configuration linking IDLE, TrackingLost, 60fps physics & Exp3 hotkeys
    hotkeys = build_vts_expression_hotkeys(exp_manifest)
    vtube_path = write_vtube_json(
        str(output_dir),
        character_name=character_name or "character",
        idle_animation=anim_manifest.get("idle_file", ""),
        tracking_lost_animation=anim_manifest.get("tracking_lost_file", ""),
        hotkeys=hotkeys,
    )

    return {
        "physics3_json": str(physics_path),
        "physics_settings": int(physics_doc["Meta"]["PhysicsSettingCount"]),
        "physics_vertices": int(physics_doc["Meta"]["VertexCount"]),
        "physics_fps": int(physics_doc["Meta"]["Fps"]),
        "exp3_dir": str(output_dir / "Exp3"),
        "exp3_count": int(exp_manifest["count"]),
        "animation_dir": str(output_dir / "Animation"),
        "animation_clip_count": int(anim_manifest["clip_count"]),
        "animation_fps": float(anim_manifest["fps"]),
        "vtube_json": str(vtube_path),
        "vtube_hotkey_count": len(hotkeys),
    }
