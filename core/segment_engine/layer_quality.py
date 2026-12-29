#!/usr/bin/env python3
"""
Ground-truth-free quality score for a set of Live2D part layers.

Why this exists: mean mask coverage ranks parts by *size*, not by correctness.
Measured on docs/assets/demo_input.png, the seven smallest parts (eyes, nose,
brows, hands) are visually correct while ``face`` (coverage 0.0084) fills only
61% of its own box and leaves 22% of the eyebrows outside it — so tuning
against coverage would "fix" the number by breaking the parts that already
work.

Every check is an internal relation that must hold between parts no matter what
the character looks like, so this runs without labels and without torch (pure
numpy/cv2, ~1s) and can sit inside a parameter sweep or the workflow itself.

The negative controls live here too (:func:`selftest`): a defect count means
nothing unless the checks are demonstrably capable of firing, and a clean set
must produce zero defects or the metric is just a machine that complains.
"""

from __future__ import annotations

import json
import re
from functools import partial
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
from PIL import Image
import cv2

# Parts that must come back non-empty for a standing character.
#
# ``mouth`` is required here but NOT part of the per-backend smoke lists: those
# check "did the backend separate anything", where an illustration may
# legitimately hide a feature. This module gates the *product*, and a Live2D
# pet with no mouth layer has no mouth motion at all — measured, the production
# defaults miss the mouth on 4 of 5 test inputs, and the face-crop pass is what
# recovers it (mouth_in_face 1.00).
REQUIRED_PARTS = (
    "hair_back", "hair_front", "face", "eyes_left", "eyes_right", "mouth",
    "neck", "clothes_top",
)

#: Features that live on the face: their pixels must be inside the face mask.
FEATURES_IN_FACE = ("eyebrows", "eyes_left", "eyes_right", "nose", "mouth")

#: Top-to-bottom body order. Two parts both present must respect it, which is
#: what catches a "mouth" box that actually landed on the character's knees.
VERTICAL_CHAIN = (
    "eyes_left", "nose", "mouth", "neck", "clothes_top", "clothes_bottom",
    "legs",
)

CONTAIN_MIN = 0.80      # feature-inside-face fraction
DUP_CONTAINMENT = 0.60  # smaller mask swallowed by a bigger one => duplicate
IOU_MAX = 0.25          # pairwise overlap ceiling
LARGEST_CC_MIN = 0.60   # anti-fragmentation share of one part's own pixels
FRAGMENT_MIN_PIXELS = 200  # parts below this are single dots by nature (a nose)
MAX_BLOBS = 2           # hands/legs are two blobs each; more is shattering
LEAK_MAX = 0.05         # part pixels allowed outside the character silhouette
EXPLAINED_MIN = 0.70    # silhouette area that must be claimed by some part

#: Gate for the workflow. Measured spread over five inputs with the production
#: defaults: 2 defects on docs/assets/demo_input.png, 7/9/13/15 on the four
#: generated characters in output/. 4 sits between the good case and every
#: observed failure rather than being picked from thin air.
MAX_DEFECTS = 4


def load_masks(layers_dir: Path) -> Dict[str, np.ndarray]:
    """Every ``<part>.png`` in *layers_dir* as a boolean mask (alpha > 0)."""
    # 局部导入：composer 在函数内引用本模块，模块级互相引用会成环。
    from core.segment_engine.composer import LayerComposer

    masks: Dict[str, np.ndarray] = {}
    # 垫底层不参与评分：它按定义压在所有部件的像素之下，算进去会把大批层
    # 判成「越界扩张」，还会把「前景未被解释」的证据全部盖掉。
    skipped = ("preview", "composite_preview", LayerComposer.UNDERLAY_LAYER)
    for png in sorted(Path(layers_dir).glob("*.png")):
        if png.stem in skipped:
            continue
        alpha = np.asarray(Image.open(png).convert("RGBA"))[..., 3]
        masks[png.stem] = alpha > 0
    return masks


def load_joints(layers_dir: Path) -> Dict[str, dict]:
    """Read top-level joint evidence without making quality scoring fragile.

    Missing/corrupt manifests and old 1.1 manifests simply have no joints;
    that means "not approved", never "passed".
    """
    manifest_path = Path(layers_dir) / "layer_manifest.json"
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    joints = data.get("joints")
    if not isinstance(joints, dict):
        return {}
    return {
        str(joint_id): record
        for joint_id, record in joints.items()
        if isinstance(record, dict)
    }


def foreground_of(image: Image.Image) -> Optional[np.ndarray]:
    """The character silhouette, when the image actually carries one.

    The pipeline segments the *optimized* image (background removed), so in
    production that alpha is real and makes the leak / unexplained checks
    truth-backed. A flat-alpha input yields ``None`` and those checks stay off
    rather than firing on a silhouette this module invented.
    """
    if "A" not in image.getbands():
        return None
    alpha = np.asarray(image.convert("RGBA"))[..., 3]
    frac = float((alpha > 10).mean())
    if frac <= 0.0 or frac >= 0.999:
        return None
    return alpha > 10


def _bbox(mask: np.ndarray) -> Optional[List[int]]:
    ys, xs = np.nonzero(mask)
    if len(xs) == 0:
        return None
    return [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())]


def _components(mask: np.ndarray) -> Tuple[int, float]:
    """(connected component count, largest component / total pixels)."""
    if not mask.any():
        return 0, 0.0
    n, _, stats, _ = cv2.connectedComponentsWithStats(
        mask.astype(np.uint8), connectivity=8
    )
    if n <= 1:
        return 0, 0.0
    areas = stats[1:, cv2.CC_STAT_AREA]
    return int(len(areas)), float(areas.max() / areas.sum())


def _centroid(mask: np.ndarray) -> Optional[float]:
    ys, _ = np.nonzero(mask)
    return float(ys.mean()) if len(ys) else None


def per_part(mask: np.ndarray, total_pixels: int) -> Dict[str, float]:
    cc, largest = _components(mask)
    return {
        "pixel_count": int(mask.sum()),
        "coverage": float(mask.sum() / total_pixels),
        "components": cc,
        "largest_cc_share": largest,
        "bbox": _bbox(mask) or [],
        "centroid_y": _centroid(mask),
    }


def _containment(a: np.ndarray, b: np.ndarray) -> float:
    """Fraction of *a* that sits inside *b*."""
    denom = int(a.sum())
    return float((a & b).sum() / denom) if denom else 0.0


def _iou(a: np.ndarray, b: np.ndarray) -> float:
    union = int((a | b).sum())
    return float((a & b).sum() / union) if union else 0.0


def _iou_from_counts(inter: int, sa: int, sb: int) -> float:
    """用已知的 |A|、|B|、|A∩B| 直接算 IoU，不再扫全数组。

    数学恒等：``|A∪B| = |A| + |B| - |A∩B|``。掩码是布尔/整数数组，
    这三项都是精确整数，所以结果与 ``_iou`` 逐位一致（不存在浮点漂移）。

    为什么单独开一个函数：两两配对的检查里，调用方**本来就已经算过**
    ``sa``、``sb``、``inter``，再调 ``_iou`` 会把 60 万像素的掩码多扫两遍。
    实测 35 层时两两配对共 1091 次 ``_iou``，这一项占质量评分近三成 CPU。
    """
    union = sa + sb - inter
    return float(inter / union) if union else 0.0


def _canonical(name: str) -> Tuple[str, Optional[str]]:
    """把层名归一到 ``layer_manifest`` 的规范部件名（含侧别）。"""
    from core.segment_engine.layer_manifest import resolve_part

    _pid, base, side = resolve_part(name)
    return base, side


def canonical_index(
    masks: Dict[str, np.ndarray],
) -> Dict[Tuple[str, Optional[str]], np.ndarray]:
    """按规范部件名聚合掩码，同名的拆分层直接并起来。

    合成器会把 ``eyes_left`` 拆成 ``eyewhite_left`` + ``irides_left``，
    把 ``legs`` 拆成 ``leg_L``/``leg_R``。质量门如果直接拿原始层名比对，
    就会把**已经分好的**眼睛和腿报成缺失——实测 demo 输入上白报 2 条缺陷，
    正好把 defect_count 顶到 ``MAX_DEFECTS``，等于一台只会误报的机器。
    """
    index: Dict[Tuple[str, Optional[str]], np.ndarray] = {}
    mouth_subparts = {"lip_upper", "lip_lower", "teeth", "tongue"}
    mouth_present: set[str] = set()
    mouth_union = None
    for name, mask in masks.items():
        key = _canonical(name)
        if key[0] == "unknown":
            # 认不出的层名不参与归并：否则两个不相干的未知层会撞到同一个
            # ("unknown", side) 键上被并成一块，反而制造出假部件。
            continue
        index[key] = (index[key] | mask) if key in index else mask
        if key[0] in mouth_subparts:
            mouth_present.add(key[0])
            mouth_union = mask if mouth_union is None else (mouth_union | mask)
    # 口部细节拆分会把 mouth 换成 lip_upper + lip_lower（见 layer_manifest
    # _SLOT_ALTS「张开嘴不算缺嘴」）；质量门若不按同一口径聚合，就会把
    # 已经正确拆出上下唇的模型误报成「必需部件 mouth 没有掩码」。
    if ("mouth", None) not in index and {"lip_upper", "lip_lower"} <= mouth_present and mouth_union is not None:
        index[("mouth", None)] = mouth_union
    return index


def has_part(
    index: Dict[Tuple[str, Optional[str]], np.ndarray], part: str
) -> bool:
    base, side = _canonical(part)
    if side is not None:
        # 问「左眼有没有」：分侧的层命中，或者没拆分时的 "eyes" 也算
        return (base, side) in index or (base, None) in index
    # 问「眼睛/腿有没有」：任意一侧存在就算有
    if (base, None) in index:
        return True
    return any(existing == base for existing, _side in index)


def part_mask(
    index: Dict[Tuple[str, Optional[str]], np.ndarray], part: str
) -> Optional[np.ndarray]:
    base, side = _canonical(part)
    if (base, side) in index:
        return index[(base, side)]
    return index.get((base, None))


def check_features_in_face(masks: Dict[str, np.ndarray]) -> List[str]:
    index = canonical_index(masks)
    face = part_mask(index, "face")
    if face is None:
        return ["face 掩码缺失，无法校验五官归属"]
    bad = []
    for part in FEATURES_IN_FACE:
        m = part_mask(index, part)
        if m is None:
            continue
        frac = _containment(m, face)
        if frac < CONTAIN_MIN:
            bad.append(
                f"{part} 只有 {frac:.2f} 的像素落在 face 掩码内（下限 {CONTAIN_MIN}）"
                "——face 掩码没有覆盖到该五官"
            )
    return bad


def _amodal_parts() -> set:
    """Layers the composer deliberately grows into their occluded region."""
    from core.segment_engine.composer import LayerComposer
    return set(LayerComposer.AMODAL_PARTS)


def _synthesized_overlay_sources() -> Dict[str, set]:
    """合成层 → 它取自的层（闭眼图取自眼球层、口内取自嘴线层）。

    这些层是**故意**与源层 100% 重叠的：闭眼图就是眼睛那块面积填了皮肤，口内
    就是嘴线那块面积填了暖色。质量门按"谁盖住谁"判缺陷，认不出这条关系就会把
    设计报成越界扩张（实测 5 条，占满 MAX_DEFECTS 门槛，把整轮分层判为不合格）。
    """
    from core.segment_engine.composer import LayerComposer
    return {
        name: set(sources)
        for name, sources in LayerComposer.synthesized_overlay_sources().items()
    }


def _rest_invisible_parts() -> set:
    """静止时**不画出来**的合成层（腮红 / 眼泪，靠不透明度键形淡入）。

    它们与任何层的重叠都不是"越界扩张"：静止姿态下它们根本不存在，运行时的
    可见性完全由参数控制。所以两两重叠/包含检查都要绕过它们。
    """
    from core.segment_engine.composer import LayerComposer
    return set(LayerComposer.REST_INVISIBLE_PARTS)


def _is_synthesized_overlay_pair(overlays: Dict[str, set],
                                 small: str, large: str) -> bool:
    """``small``/``large`` 是不是「合成层 ↔ 它取自的层」这一对。

    与面积无关：合成层可能比源层大（闭眼图填了整块眼睛区域），也可能更小
    （抗锯齿边缘被切掉），所以两个方向都要认。
    """
    return (small in overlays.get(large, ())
            or large in overlays.get(small, ()))


def _is_sclera_base_pair(small: str, large: str) -> bool:
    """眼白是虹膜/瞳孔/高光的底层：``_sclera_base`` 会主动把眼白补到
    注视圆盘下面（防止转眼出现空洞），因此「虹膜 100% 落在眼白内」是设计
    行为，不是眼白越界扩张。"""
    s_base, s_side = _canonical(small)
    l_base, l_side = _canonical(large)
    if l_base != "eye_white" or s_base not in ("eye_iris", "eye_pupil", "eye_highlight"):
        return False
    return s_side is None or l_side is None or s_side == l_side


def check_duplicates(masks: Dict[str, np.ndarray]) -> Tuple[List[str], List[str]]:
    """A layer swallowed whole by another one.

    An amodal layer (hair_back, clothes_top, neck, ...) is *supposed* to grow
    behind the parts in front of it, so it containing another part is design,
    not a defect — those go to ``notes``. A non-amodal layer covering another
    part is a real over-extension. The same holds for a **synthesized overlay**
    (closed-eye image, mouth cavity) against the layers it was built from.
    """
    amodal = _amodal_parts()
    overlays = _synthesized_overlay_sources()
    hidden = _rest_invisible_parts()
    names = sorted(masks)
    # 每层面积只算一次。原先在双重循环里对每对都做 ma.sum()/mb.sum()，
    # 35 层就是 ~1190 次 60 万像素的全数组归约；预计算后只需 35 次。
    areas = {n: int(m.sum()) for n, m in masks.items()}
    bad: List[str] = []
    notes: List[str] = []
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            ma, mb = masks[a], masks[b]
            sa, sb = areas[a], areas[b]
            if not sa or not sb:
                continue
            small, large = (a, b) if sa <= sb else (b, a)
            inter = int((ma & mb).sum())
            dup = inter / min(sa, sb)
            iou = _iou_from_counts(inter, sa, sb)
            if dup <= DUP_CONTAINMENT or iou <= IOU_MAX:
                continue
            if small in hidden or large in hidden:
                continue
            if _is_sclera_base_pair(small, large):
                notes.append(
                    f"{small} 落在眼白底层 {large} 内（{dup:.2f}，IoU {iou:.2f}）"
                    "——眼白在眼球下补底，设计如此"
                )
            elif large in amodal:
                notes.append(
                    f"{small} 落在 amodal 层 {large} 内（{dup:.2f}，IoU {iou:.2f}）"
                    "——补全设计如此"
                )
            elif _is_synthesized_overlay_pair(overlays, small, large):
                notes.append(
                    f"{small} 落在合成层 {large} 内（{dup:.2f}，IoU {iou:.2f}）"
                    "——合成层就是照着它造的"
                )
            else:
                bad.append(
                    f"{small} 的 {dup:.2f} 面积被非 amodal 层 {large} 覆盖"
                    f"（IoU {iou:.2f}）——{large} 越界扩张，合成时会盖掉 {small}"
                )
    return bad, notes


def _normalized_layer_name(name: object) -> str:
    """Strip emitted numeric prefixes such as ``000_arm_upper_R``."""
    text = str(name or "").strip()
    return re.sub(r"^\d+_", "", text)


def _elbow_pair(a: str, b: str) -> Optional[Tuple[str, str, str]]:
    """Return ``(side, upper_name, lower_name)`` for the exact arm pair."""
    for upper, lower in ((a, b), (b, a)):
        normalized_upper = _normalized_layer_name(upper)
        normalized_lower = _normalized_layer_name(lower)
        prefix = "arm_upper_"
        if not normalized_upper.startswith(prefix):
            continue
        side = normalized_upper[len(prefix):]
        if (side and normalized_lower == f"arm_lower_{side}"
                and "/" not in side and "\\" not in side):
            return side, upper, lower
    return None


def _valid_elbow_record(record: object, joint_id: str,
                        upper_name: str, lower_name: str) -> Optional[str]:
    """Validate identity and layer bindings before any exemption/evidence."""
    if not isinstance(record, dict):
        return f"关节 {joint_id} 的记录不是对象，按无效证据处理"
    if record.get("status") != "passed":
        return ""
    if str(record.get("joint_id") or "") != joint_id:
        return (
            f"关节键 {joint_id} 与记录 joint_id "
            f"{record.get('joint_id')!r} 不一致"
        )
    expected_upper = _normalized_layer_name(upper_name)
    expected_lower = _normalized_layer_name(lower_name)
    recorded_upper = _normalized_layer_name(record.get("upper_layer"))
    recorded_lower = _normalized_layer_name(record.get("lower_layer"))
    if recorded_upper != expected_upper or recorded_lower != expected_lower:
        return (
            f"关节 {joint_id} 的层声明 "
            f"{record.get('upper_layer')!r}/{record.get('lower_layer')!r} "
            f"与实际层 {upper_name!r}/{lower_name!r} 不一致"
        )
    return None


def _overlap_bbox_error(joint_id: str, bbox: object,
                        xs: np.ndarray, ys: np.ndarray,
                        canvas_width: int,
                        canvas_height: int) -> Optional[str]:
    """Check canvas bounds and close agreement with the actual intersection.

    Coordinates are closed intervals.  A passed joint may exempt only the
    measured overlap, not an arbitrary canvas-sized box that happens to contain
    it.  Keep a 2px tolerance for mask stabilization / raster rounding.
    """
    if bbox is None:
        return f"关节 {joint_id} 已 passed，但实际有交集且缺少 overlap_bbox"
    if not isinstance(bbox, (list, tuple)) or len(bbox) != 4:
        return f"关节 {joint_id} 的 overlap_bbox 无效（应为 [x0, y0, x1, y1]）"
    try:
        x0, y0, x1, y1 = (float(value) for value in bbox)
    except (TypeError, ValueError, OverflowError):
        return f"关节 {joint_id} 的 overlap_bbox 含非数值坐标: {bbox!r}"
    if not all(np.isfinite(value) for value in (x0, y0, x1, y1)):
        return f"关节 {joint_id} 的 overlap_bbox 含非有限坐标: {bbox!r}"
    if not all(value.is_integer() for value in (x0, y0, x1, y1)):
        return f"关节 {joint_id} 的 overlap_bbox 坐标必须为整数: {bbox!r}"
    if x0 > x1 or y0 > y1:
        return f"关节 {joint_id} 的 overlap_bbox 坐标顺序无效: {bbox!r}"
    if x0 < 0 or y0 < 0 or x1 >= canvas_width or y1 >= canvas_height:
        return (
            f"关节 {joint_id} 的 overlap_bbox {list(bbox)} 超出 "
            f"{canvas_width}x{canvas_height} 画布边界"
        )

    actual = [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())]
    tolerance = 2
    if any(abs(declared - measured) > tolerance
           for declared, measured in zip((x0, y0, x1, y1), actual)):
        return (
            f"关节 {joint_id} 的 overlap_bbox {list(bbox)} 与实际交集 bbox "
            f"{actual} 不一致（允许 {tolerance}px 误差）"
        )
    return None


def check_overlap(masks: Dict[str, np.ndarray],
                  joints: Optional[Dict[str, dict]] = None) -> List[str]:
    """Pairwise IoU that is high but not a duplicate (partial collisions).

    A passed elbow joint may exempt only its matching upper/lower arm pair and
    only while the declared bbox closely matches the actual intersection.
    Pixel equality is checked separately by :func:`joint_overlap_evidence`;
    geometry alone must not hide conflicting RGBA pixels.
    """
    hidden = _rest_invisible_parts()
    names = sorted(masks)
    # 同上：面积预计算，避免 O(n²) 次全数组归约。
    areas = {n: int(m.sum()) for n, m in masks.items()}
    bad = []
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            if a in hidden or b in hidden:
                # 静止时不画的层不参与两两重叠判定（见 _rest_invisible_parts）
                continue
            if _is_sclera_base_pair(a, b) or _is_sclera_base_pair(b, a):
                continue
            ma, mb = masks[a], masks[b]
            sa, sb = areas[a], areas[b]
            smaller = min(sa, sb)
            if not smaller:
                continue
            inter_mask = ma & mb
            inter = int(inter_mask.sum())
            iou = _iou_from_counts(inter, sa, sb)
            dup = inter / smaller
            if iou > IOU_MAX and dup <= DUP_CONTAINMENT:
                pair = _elbow_pair(a, b)
                if pair is not None and isinstance(joints, dict):
                    side, upper_name, lower_name = pair
                    joint_id = f"arm_{side}"
                    record = joints.get(joint_id)
                    record_error = _valid_elbow_record(
                        record, joint_id, upper_name, lower_name)
                    if record_error is None:
                        ys, xs = np.nonzero(inter_mask)
                        bbox_error = _overlap_bbox_error(
                            joint_id, record.get("overlap_bbox"), xs, ys,
                            ma.shape[1], ma.shape[0],
                        )
                        if bbox_error is None:
                            continue
                bad.append(f"{a} ∩ {b} IoU {iou:.2f} 超过上限 {IOU_MAX}")
    return bad


def _find_layer_png(layers_path: Path, logical_name: str,
                    recorded_name: object = None) -> Optional[Path]:
    """Resolve canonical or numeric-prefixed layer names to an existing PNG."""
    candidates = []
    for raw_name in (recorded_name, logical_name):
        normalized = _normalized_layer_name(raw_name)
        if normalized:
            candidates.append(layers_path / f"{normalized}.png")
        text = str(raw_name or "").strip()
        if text and text != normalized:
            candidates.append(layers_path / f"{text}.png")
    for path in candidates:
        if path.is_file():
            return path

    # Some emitted files use ``000_arm_upper_R.png`` while the joint record
    # stores the logical name.  Match by the same prefix stripping as geometry.
    expected = _normalized_layer_name(logical_name)
    matches = sorted(
        path for path in layers_path.glob("*.png")
        if _normalized_layer_name(path.stem) == expected
    )
    return matches[0] if matches else None


def joint_overlap_evidence(layers_dir: Path,
                            joints: Dict[str, dict]) -> List[str]:
    """Validate RGBA evidence for passed elbow overlaps.

    Only actual intersecting pixels are compared.  A zero-delta split can
    legitimately have an empty intersection and a ``None`` bbox, so it needs
    neither bbox containment nor pixel equality.  Rejected/unknown records are
    not evidence and are left to the ordinary overlap check.
    """
    errors: List[str] = []
    layers_path = Path(layers_dir)
    if not isinstance(joints, dict):
        return errors

    for raw_joint_id, record in sorted(joints.items(), key=lambda item: str(item[0])):
        joint_id = str(raw_joint_id)
        prefix = "arm_"
        if not joint_id.startswith(prefix):
            continue
        side = joint_id[len(prefix):]
        if not side or "/" in side or "\\" in side:
            continue

        upper_name = f"arm_upper_{side}"
        lower_name = f"arm_lower_{side}"
        record_error = _valid_elbow_record(
            record, joint_id, upper_name, lower_name)
        if record_error == "":
            # rejected/unknown 不是通过证据，交给普通 overlap 检查。
            continue
        if record_error is not None:
            if isinstance(record, dict) and record.get("status") == "passed":
                errors.append(record_error)
            continue

        upper_path = _find_layer_png(
            layers_path, upper_name, record.get("upper_layer"))
        lower_path = _find_layer_png(
            layers_path, lower_name, record.get("lower_layer"))
        if upper_path is None or lower_path is None:
            missing = upper_name if upper_path is None else lower_name
            errors.append(
                f"关节 {joint_id} 无法读取上下臂 RGBA 图层：缺少 {missing}.png")
            continue
        try:
            with Image.open(upper_path) as image:
                upper = np.asarray(image.convert("RGBA"))
            with Image.open(lower_path) as image:
                lower = np.asarray(image.convert("RGBA"))
        except Exception as exc:
            errors.append(f"关节 {joint_id} 无法读取上下臂 RGBA 图层: {exc}")
            continue

        if upper.shape[:2] != lower.shape[:2]:
            errors.append(
                f"关节 {joint_id} 上下臂尺寸不一致: "
                f"{upper_name} {upper.shape[:2]} vs "
                f"{lower_name} {lower.shape[:2]}"
            )
            continue

        canvas_height, canvas_width = upper.shape[:2]
        inter_mask = (upper[..., 3] > 0) & (lower[..., 3] > 0)
        if not inter_mask.any():
            # δ=0 / 硬切后的空交集是合法状态；没有像素需要相等。
            continue

        ys, xs = np.nonzero(inter_mask)
        bbox_error = _overlap_bbox_error(
            joint_id, record.get("overlap_bbox"), xs, ys,
            canvas_width, canvas_height,
        )
        if bbox_error is not None:
            errors.append(bbox_error)

        upper_pixels = upper[inter_mask]
        lower_pixels = lower[inter_mask]
        different = np.any(upper_pixels != lower_pixels, axis=1)
        different_count = int(different.sum())
        if different_count:
            rgb_different = int(np.any(
                upper_pixels[different, :3] != lower_pixels[different, :3],
                axis=1,
            ).sum())
            alpha_different = int(
                (upper_pixels[different, 3] != lower_pixels[different, 3]).sum()
            )
            errors.append(
                f"关节 {joint_id} 实际交集 {int(inter_mask.sum())}px 中 "
                f"{different_count}px 的 RGBA 不一致"
                f"（RGB {rgb_different}px，alpha {alpha_different}px）"
            )

    return errors


def check_fragmentation(masks: Dict[str, np.ndarray]) -> List[str]:
    """A part shattered into many comparable specks.

    ``> MAX_BLOBS`` is part of the test on purpose: two hands and two legs are
    two connected components each and are not fragmentation.
    """
    bad = []
    for part, m in sorted(masks.items()):
        if int(m.sum()) < FRAGMENT_MIN_PIXELS:
            continue
        n, largest = _components(m)
        if n > MAX_BLOBS and largest < LARGEST_CC_MIN:
            bad.append(
                f"{part} 碎成 {n} 块且最大块只占自身 {largest:.2f}"
                f"（下限 {LARGEST_CC_MIN}）"
            )
    return bad


def check_vertical_order(masks: Dict[str, np.ndarray]) -> List[str]:
    present = [p for p in VERTICAL_CHAIN if p in masks]
    bad = []
    for a, b in zip(present, present[1:]):
        ya, yb = _centroid(masks[a]), _centroid(masks[b])
        if ya is None or yb is None:
            continue
        if ya >= yb:
            bad.append(
                f"{a} 的重心 y={ya:.0f} 不在 {b} (y={yb:.0f}) 上方"
                "——身体顺序反了，多半是某一层框错了位置"
            )
    return bad


def check_required(masks: Dict[str, np.ndarray],
                   require: Tuple[str, ...] = REQUIRED_PARTS) -> List[str]:
    index = canonical_index({name: mask for name, mask in masks.items() if mask.any()})
    return [f"必需部件 {p} 没有掩码" for p in require if not has_part(index, p)]


def missing_standard(masks: Dict[str, np.ndarray]) -> List[str]:
    """Parts the prompt table can name but this run did not emit.

    Reported, not failed: an illustration may genuinely hide hands or a mouth.
    """
    from core.segment_engine.semantic import SemanticSegmenter
    index = canonical_index(masks)
    return [p for p in SemanticSegmenter.STANDARD_PARTS if not has_part(index, p)]


CHECKS = (
    ("features_in_face", check_features_in_face),
    ("pairwise_overlap", check_overlap),
    ("fragmentation", check_fragmentation),
    ("vertical_order", check_vertical_order),
)


def check_silhouette_leak(masks: Dict[str, np.ndarray],
                          fg: np.ndarray) -> List[str]:
    """Masks must stay on the character. Only possible with a real silhouette
    (the pipeline's cutout gives one for free)."""
    bad = []
    for part, m in sorted(masks.items()):
        pixels = int(m.sum())
        if not pixels:
            continue
        leak = int((m & ~fg).sum()) / pixels
        if leak > LEAK_MAX:
            bad.append(
                f"{part} 有 {leak:.2f} 的像素在角色轮廓外（上限 {LEAK_MAX}）"
            )
    return bad


def check_unexplained(masks: Dict[str, np.ndarray],
                      fg: np.ndarray) -> List[str]:
    """Most of the character must be claimed by some part."""
    union = np.logical_or.reduce([m for m in masks.values()])
    frac = float((union & fg).sum()) / max(1, int(fg.sum()))
    if frac < EXPLAINED_MIN:
        return [f"部件只解释了角色面积的 {frac:.2f}（下限 {EXPLAINED_MIN}）"]
    return []


def explained_fraction(masks: Dict[str, np.ndarray],
                       fg: np.ndarray) -> float:
    union = np.logical_or.reduce([m for m in masks.values()])
    return float((union & fg).sum()) / max(1, int(fg.sum()))


#: 报告「未被任何部件认领」的区域时忽略的碎块（发丝、抗锯齿边）。
UNEXPLAINED_REGION_MIN_PX = 400
#: 最多报告几个区域（按面积降序）。
UNEXPLAINED_REGION_TOP_N = 5


def unexplained_regions(masks: Dict[str, np.ndarray],
                        fg: np.ndarray) -> List[Dict[str, object]]:
    """角色剪影里「没有任何部件认领」的连通区域。

    为什么只报告不拦截：全局覆盖率（:data:`EXPLAINED_MIN`）会把一块整区域
    平均掉 —— 实测一张图 7.7% 前景无人认领、其中最大一块 2254px，全局仍有
    0.92 而通过。但直接用面积阈值拦截会误伤发丝与半透明边缘，所以这里把
    **面积 + 位置**作为证据交给人工复核，闸门口径保持不动。
    """
    union = np.logical_or.reduce([m for m in masks.values()])
    lost = np.asarray(fg, dtype=bool) & ~union
    if not lost.any():
        return []
    num, labels = cv2.connectedComponents(lost.astype(np.uint8), connectivity=8)
    total_fg = max(1, int(fg.sum()))
    regions: List[Dict[str, object]] = []
    for label in range(1, num):
        area_mask = labels == label
        area = int(area_mask.sum())
        if area < UNEXPLAINED_REGION_MIN_PX:
            continue
        ys, xs = np.where(area_mask)
        regions.append({
            "area": area,
            "ratio": round(area / total_fg, 4),
            "bbox": [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())],
        })
    regions.sort(key=lambda item: int(item["area"]), reverse=True)
    return regions[:UNEXPLAINED_REGION_TOP_N]


def score(layers_dir: Path,
          require: Tuple[str, ...] = REQUIRED_PARTS,
          foreground: Optional[np.ndarray] = None) -> Dict[str, object]:
    layers_path = Path(layers_dir)
    masks = load_masks(layers_path)
    if not masks:
        return {"error": f"no layer PNGs in {layers_path}"}
    if foreground is not None:
        shape = next(iter(masks.values())).shape
        if tuple(foreground.shape) != tuple(shape):
            return {"error": f"轮廓图尺寸 {foreground.shape} 与图层 {shape} 不一致"}
    joints = load_joints(layers_path)
    return score_masks(masks, require, foreground,
                       joints=joints, layers_dir=layers_path)


def score_masks(masks: Dict[str, np.ndarray],
                require: Tuple[str, ...] = REQUIRED_PARTS,
                foreground: Optional[np.ndarray] = None,
                joints: Optional[Dict[str, dict]] = None,
                layers_dir: Optional[Path] = None) -> Dict[str, object]:
    """The checks, applied to an in-memory mask set (see :func:`selftest`)."""
    total = int(next(iter(masks.values())).size)
    defects: Dict[str, List[str]] = {}
    required_missing = check_required(masks, require)
    if required_missing:
        defects["required_parts"] = required_missing
    for name, fn in CHECKS:
        if name == "pairwise_overlap":
            fn = partial(check_overlap, joints=joints)
        found = fn(masks)
        if found:
            defects[name] = found
    if layers_dir is not None and joints:
        evidence_errors = joint_overlap_evidence(Path(layers_dir), joints)
        if evidence_errors:
            defects["joint_overlap_evidence"] = evidence_errors
    dup_defects, amodal_notes = check_duplicates(masks)
    if dup_defects:
        defects["duplicate_layers"] = dup_defects
    if foreground is not None:
        leak = check_silhouette_leak(masks, foreground)
        if leak:
            defects["silhouette_leak"] = leak
        unexplained = check_unexplained(masks, foreground)
        if unexplained:
            defects["unexplained_foreground"] = unexplained
    return {
        "part_count": len(masks),
        "total_pixels": total,
        "parts": {p: per_part(m, total) for p, m in sorted(masks.items())},
        "defects": defects,
        "defect_count": sum(len(v) for v in defects.values()),
        "missing_parts": missing_standard(masks),
        "amodal_notes": amodal_notes,
        "union_coverage": float(
            np.logical_or.reduce([m for m in masks.values()]).sum() / total
        ),
        "explained_fraction": (
            round(explained_fraction(masks, foreground), 4)
            if foreground is not None else None
        ),
        # 证据而非拦截：哪几块前景没有任何部件认领（见 unexplained_regions）。
        "unexplained_regions": (
            unexplained_regions(masks, foreground)
            if foreground is not None else None
        ),
    }


def assess_geometry(layers, canvas, joints=None, foreground=None) -> Dict[str, object]:
    """Read actual alpha pixels and report conservative delivery blockers.

    Rest-pose alpha cannot prove animation seams or foreground completeness
    without their respective joint/source evidence. Those checks stay unknown.
    """
    checks = {}
    masks = {}
    paths = {}
    unreadable = []
    invalid = []
    for layer in layers:
        name = str(layer.get("name") or "")
        if not name or _canonical(name)[0] == "body_underlay":
            continue
        path = layer.get("path")
        if not path:
            unreadable.append(f"{name} 缺少实际 PNG 路径")
            continue
        try:
            with Image.open(path) as image:
                if "A" not in image.getbands():
                    unreadable.append(f"{name} 没有 alpha 通道")
                    continue
                mask = np.asarray(image.convert("RGBA"))[..., 3] > 0
        except (OSError, ValueError) as exc:
            unreadable.append(f"{name} 无法读取 PNG（{type(exc).__name__}）")
            continue
        if mask.shape != (canvas[1], canvas[0]):
            invalid.append(f"{name} 尺寸 {mask.shape} 与画布不一致")
            continue
        if not mask.any():
            invalid.append(f"{name} 实际 alpha 为空")
            continue
        masks[name] = mask
        paths[name] = Path(path)

    def record(name, reasons, unknown=False):
        checks[name] = {"status": "unknown" if unknown else (
            "failed" if reasons else "passed"), "reasons": reasons}

    record("pixel_input", invalid + unreadable)
    if unreadable and not invalid:
        checks["pixel_input"]["status"] = "unknown"
    duplicates = []
    amodal = {_canonical(name)[0] for name in _amodal_parts()}
    overlay_sources = _synthesized_overlay_sources()
    facial = {"face_base", "eyebrow", "eye_white", "eye_iris", "eye_pupil",
              "eye_highlight", "eyelash", "eyelash_upper", "eyelash_lower",
              "eyelid", "nose", "mouth", "mouth_cavity", "lip_upper", "lip_lower"}
    hidden = {"cheek", "tear"}
    clothing = {"clothes_top", "outer_body", "outer_collar", "collar", "cuff",
                "shirt_collar", "shirt_fold", "sleeve", "lining", "brooch",
                "skirt_body", "skirt_inner", "skirt_front", "skirt_back",
                "skirt_side", "skirt_hem", "clothes_bottom", "waistband"}
    areas = {name: int(mask.sum()) for name, mask in masks.items()}
    names = sorted(masks)
    for i, a in enumerate(names):
        ca, sa = _canonical(a)
        for b in names[i + 1:]:
            cb, sb = _canonical(b)
            if ca in hidden or cb in hidden or ca in amodal or cb in amodal:
                continue
            if ca in facial and cb in facial and not (sa and sb and sa != sb):
                continue
            if ca in clothing and cb in clothing:
                continue
            if ca == cb and sa == sb:
                continue
            if b in overlay_sources.get(a, ()) or a in overlay_sources.get(b, ()):
                continue
            sa_px, sb_px = areas[a], areas[b]
            smaller = min(sa_px, sb_px)
            if not smaller:
                continue
            inter_mask = masks[a] & masks[b]
            inter = int(inter_mask.sum())
            if not inter:
                continue
            # Passed elbow seam may overlap only within its declared overlap_bbox.
            pair = _elbow_pair(a, b)
            if pair and joints:
                side, upper, lower = pair
                joint_id = f"arm_{side}"
                record_data = joints.get(joint_id)
                if _valid_elbow_record(record_data, joint_id, upper, lower) is None:
                    ys, xs = np.nonzero(inter_mask)
                    if _overlap_bbox_error(
                        joint_id, record_data.get("overlap_bbox"),
                        xs, ys, canvas[0], canvas[1],
                    ) is None:
                        continue
            iou = _iou_from_counts(inter, sa_px, sb_px)
            dup = inter / smaller
            if iou >= 0.95:
                duplicates.append(f"{a} 与 {b} 实际 alpha 几乎完全重复（IoU >= 0.95）")
            elif dup > DUP_CONTAINMENT and iou > IOU_MAX:
                duplicates.append(
                    f"{a} 与 {b} 存在严重包含重叠（包含率 {dup:.2f} > {DUP_CONTAINMENT}，IoU {iou:.2f} > {IOU_MAX}）"
                )
            elif iou > IOU_MAX:
                duplicates.append(
                    f"{a} 与 {b} 存在局部重叠（IoU {iou:.2f} > {IOU_MAX}）"
                )
    record("duplicate_layers", duplicates, unknown=not bool(masks))
    record("fragmentation", check_fragmentation({
        name: mask for name, mask in masks.items()
        if _canonical(name)[0] not in hidden
    }), unknown=not bool(masks))
    joint_errors = [f"关节 {joint_id} 接缝检查 rejected"
                    for joint_id, record in (joints or {}).items()
                    if isinstance(record, dict) and record.get("status") == "rejected"]
    if joints:
        joint_dirs = {path.parent for path in paths.values()}
        if not joint_dirs:
            joint_dirs = {
                Path(layer["path"]).parent
                for layer in layers
                if isinstance(layer, dict) and layer.get("path")
            }
        for directory in joint_dirs:
            joint_errors.extend(joint_overlap_evidence(directory, joints))
    verified_joints = bool(joints) and all(
        isinstance(item, dict) and item.get("status") == "passed"
        for item in joints.values()
    )
    record("joint_overlap_evidence", joint_errors,
           unknown=not joint_errors and not verified_joints)
    if not joint_errors and not verified_joints:
        checks["joint_overlap_evidence"]["reasons"] = ["缺少通过的关节证据，未验证运动接缝"]
    if foreground is None:
        record("silhouette", ["无源图前景证据，未验证漏底与轮廓外泄漏"], unknown=True)
    elif tuple(foreground.shape) != (canvas[1], canvas[0]):
        record("silhouette", ["源图前景尺寸与画布不一致"], unknown=True)
    elif masks:
        record("silhouette", check_silhouette_leak(masks, foreground)
               + check_unexplained(masks, foreground))
    else:
        record("silhouette", ["无有效图层"], unknown=True)
    # 诊断项保持非阻断，避免破坏仅含离散网格块的单测契约，同时让下游可见五官/垂直序问题。
    diagnostic_checks = {}
    if masks:
        diagnostic_checks["features_in_face"] = check_features_in_face(masks)
        diagnostic_checks["vertical_order"] = check_vertical_order(masks)
    unverified_checks = [name for name, check in checks.items() if check["status"] == "unknown"]
    reasons = [reason for check in checks.values() if check["status"] == "failed"
               for reason in check["reasons"]]
    status = "failed" if reasons else (
        "unknown" if unreadable or not masks else "passed")
    if status == "unknown" and not unreadable:
        unreadable = ["没有可检查的实际图层 alpha"]
    return {"version": "1.0", "status": status, "checks": checks,
            "unverified_checks": unverified_checks,
            "diagnostic_checks": diagnostic_checks,
            "reasons": reasons or (unreadable if status == "unknown" else []),
            "scope": "rest_pose_alpha", "layer_count": len(masks)}


def verdict(result: Dict[str, object],
            max_defects: int = MAX_DEFECTS) -> Dict[str, object]:
    """Pass/fail for the workflow gate, with the reasons attached.

    ``explained_fraction`` is only checked when a real silhouette was available
    (``None`` means the input had no alpha, not that coverage was zero).
    """
    reasons: List[str] = []
    count = int(result.get("defect_count") or 0)
    if count > max_defects:
        reasons.append(f"一致性缺陷 {count} 条，超过门槛 {max_defects}")
    explained = result.get("explained_fraction")
    if explained is not None and float(explained) < EXPLAINED_MIN:
        reasons.append(f"角色面积只被解释 {explained:.2f}，低于 {EXPLAINED_MIN}")
    return {"ok": not reasons, "reasons": reasons,
            "defect_count": count, "max_defects": max_defects}


def selftest() -> int:
    """Negative control: prove every check can actually fire.

    A "defects=2" reading only means something if the other checks are capable
    of reporting. Each mutation breaks exactly one relation and must be caught
    by the check that owns it; the clean set must produce zero defects, which
    is what stops the checks from being a machine that always complains.
    """
    h = w = 200

    def rect(x0: int, y0: int, x1: int, y1: int) -> np.ndarray:
        m = np.zeros((h, w), dtype=bool)
        m[y0:y1, x0:x1] = True
        return m

    def clean() -> Dict[str, np.ndarray]:
        return {
            "hair_back": rect(20, 10, 180, 120),
            "hair_front": rect(60, 10, 140, 55),
            "face": rect(70, 30, 130, 100),
            "eyebrows": rect(75, 40, 125, 48),
            "eyes_left": rect(78, 50, 96, 62),
            "eyes_right": rect(104, 50, 122, 62),
            "nose": rect(95, 66, 105, 78),
            "mouth": rect(85, 82, 115, 94),
            "neck": rect(88, 100, 112, 118),
            "clothes_top": rect(60, 118, 140, 160),
            "clothes_bottom": rect(65, 150, 135, 185),
            "arms": rect(40, 120, 60, 165),
            "hands": rect(38, 165, 52, 180),
            "legs": rect(80, 185, 120, 194),
            # 长袜与鞋现在是标准部位（检测器单独提示），干净集必须包含它们，
            # 否则自检会把它们报成"缺失"，看起来像误报。
            "legwear": rect(84, 194, 116, 197),
            "footwear": rect(86, 197, 114, 199),
            "accessories": rect(95, 120, 105, 150),
        }

    fg = rect(20, 10, 180, 200)   # the character silhouette

    cases = (
        ("features_in_face", "face 缩小到不含眼睛",
         lambda m: m.__setitem__("face", rect(70, 80, 130, 100)), False),
        ("duplicate_layers", "arms 吞掉整条裙子",
         lambda m: m.__setitem__("arms", m["clothes_bottom"].copy()), False),
        ("fragmentation", "hair_back 碎成 6 块",
         lambda m: m.__setitem__("hair_back", np.logical_or.reduce(
             [rect(20 + 25 * i, 10, 30 + 25 * i, 120) for i in range(6)])),
         False),
        ("vertical_order", "mouth 跑到眼睛上方",
         lambda m: m.__setitem__("mouth", rect(85, 20, 115, 30)), False),
        ("required_parts", "删掉 neck",
         lambda m: m.pop("neck"), False),
        ("silhouette_leak", "legs 画到角色轮廓外",
         lambda m: m.__setitem__("legs", rect(185, 150, 199, 195)), True),
        ("unexplained_foreground", "只剩头发，身体无人认领",
         lambda m: (m.clear(),
                    m.__setitem__("hair_back", rect(20, 10, 180, 60))), True),
    )

    failed = 0
    base = score_masks(clean(), foreground=fg)
    if base["defect_count"]:
        print(f"[selftest FAIL] 干净图层集报了 {base['defect_count']} 条: "
              f"{base['defects']}")
        failed += 1
    else:
        print("[selftest ok ] 干净集 0 缺陷（无系统性误报）")

    for group, label, mutate, use_fg in cases:
        masks = clean()
        mutate(masks)
        result = score_masks(masks, foreground=fg) if use_fg else score_masks(masks)
        fired = group in result["defects"]
        other = {k: v for k, v in result["defects"].items() if k != group}
        if fired:
            print(f"[selftest ok ] {label} -> {group} 命中"
                  + (f"（另触发 {sorted(other)}）" if other else ""))
        else:
            print(f"[selftest FAIL] {label} 未被 {group} 捕获: "
                  f"{result['defects'] or '无缺陷'}")
            failed += 1

    # 正向对照：合成器会把 eyes_left/eyes_right 拆成 eyewhite_*，把 legs 拆成
    # leg_L/leg_R。归一后不能再报「必需部件缺失」，否则正常输出会被误判。
    split = clean()
    split.pop("eyes_left")
    split.pop("eyes_right")
    split.pop("legs")
    split["eyewhite_left"] = rect(78, 50, 96, 62)
    split["eyewhite_right"] = rect(104, 50, 122, 62)
    split["leg_L"] = rect(80, 185, 100, 199)
    split["leg_R"] = rect(100, 185, 120, 199)
    split_result = score_masks(split, foreground=fg)
    if "required_parts" in split_result["defects"] or split_result["missing_parts"]:
        print("[selftest FAIL] 拆分层名（eyewhite_*/leg_*）仍被报成缺失: "
              f"{split_result['defects']} / {split_result['missing_parts']}")
        failed += 1
    else:
        print("[selftest ok ] 拆分层名（eyewhite_*/leg_*）被正确归一到必需部件")

    print(f"\n[selftest] {'全部通过' if not failed else f'{failed} 项未通过'}")
    return 1 if failed else 0
