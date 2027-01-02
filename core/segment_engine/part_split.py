#!/usr/bin/env python3
"""
Pygmalion Studio - Left/Right Part Splitting

Semantic segmenters detect limbs as one coarse mask (``arms``, ``hands``,
``legs``). Live2D rigging needs each side as an independent layer, because a
left arm and a right arm deform under different parameters.

Splitting by a text prompt such as "left arm" is unreliable: open-vocabulary
detectors confuse the two sides and the character's left is the viewer's right.
This module therefore splits an already-detected mask along the character's
body midline, which is estimated from the face/neck box.

Side convention: ``_L`` is the **character's** left, which appears on the
viewer's right for a front-facing character (larger x).
"""

from __future__ import annotations

from typing import Dict, Iterable, List, Optional, Tuple

import numpy as np


class SplitNote(str):
    """与 ``str`` 完全兼容的拆分备注，额外携带机器可读的 ``code`` / ``part``。

    为什么不是普通 dataclass：现有的拆分函数返回 ``List[str]``，调用方与测试既做
    ``"肘部" in message`` 子串判断，也做 ``not warnings`` 空表判断，还会直接
    ``log.warning(message)``。继承 ``str`` 可以零成本保留这些语义，同时让 manifest
    拿到结构化字段，把「降级原因」从日志提升为可审计证据。
    """

    code: str
    part: Optional[str]

    def __new__(cls, message: str, code: str, part: Optional[str] = None) -> "SplitNote":
        obj = super().__new__(cls, message)
        obj.code = code
        obj.part = part
        return obj


#: 会让被拆分部件「不能按语义安全拆分」的机器码。命中即标 ``split_limited``，
#: 该层可继续作为导出候选，但不得宣称高质量（见 staging spec 2026-11-19 INV-A2）。
DEGRADATION_CODES = frozenset({
    "limb_no_midline",
    "limb_single_side",
    "eye_low_contrast",
    "eye_ratio_abnormal",
    "hair_front_back_failed",
    "depth_insufficient",
    "depth_ratio_unbalanced",
    "eye_detail_low_evidence",
    "lash_not_separable",
    "mouth_detail_low_evidence",
    "mouth_closed_line",
})

#: Coarse mask name -> canonical base name used for the split layers.
SIDED_SOURCE_PARTS: Dict[str, str] = {
    "arms": "arm",
    "arm": "arm",
    "hands": "hand",
    "hand": "hand",
    "legs": "leg",
    "leg": "leg",
    "sleeves": "sleeve",
    "sleeve": "sleeve",
    "socks": "sock",
    "sock": "sock",
    "boots": "boot",
    "boot": "boot",
    "eyebrows": "eyebrow",
    "eyes": "eye_white",
    "eyewhite": "eye_white",
    "irides": "eye_iris",
    "eyelash": "eyelash",
    "ears": "ear",
    "earwear": "earwear",
    "handwear": "handwear",
    "legwear": "sock",
    "footwear": "boot",
}

#: Mask names whose bounding box is used to estimate the body midline, in
#: order of preference. The face is the most reliable anchor.
_MIDLINE_ANCHORS: Tuple[str, ...] = ("face", "head", "neck", "clothes_top")

#: A side smaller than this fraction of the parent mask is treated as noise.
_MIN_SIDE_RATIO = 0.02

#: Edge-band ratios, as a fraction of the parent part's height. These are the
#: tuning knobs for derived garment pieces: smaller values give thinner bands.
CUFF_BAND_RATIO = 0.10
SKIRT_HEM_BAND_RATIO = 0.08

#: Minimum band height in pixels so small parts still produce a usable strip.
MIN_BAND_PX = 4

#: 一行至少要占该部件最宽行的这个比例，才算"实体行"。
#: 立绘里常有几根飘带／缎带尾巴伸到裙子下方很远；若按 ``rows.max()`` 取底边，
#: 8% 的裙摆带会整条落在飘带尖上（实测只剩 74px，随后被空层剪枝丢掉，
#: SkirtHem 物理链也跟着消失）。改用"实体行"范围后，带子切在裙体上。
DENSE_ROW_RATIO = 0.15

#: Garment pieces whose edge bands are promoted to their own layers.
#: ``name -> ((derived base, edge, band ratio of the parent height), ...)``
#: Multiple bands may be cut from one parent; they are taken in order from the
#: remaining mask, so later cuts never overlap earlier ones.
_BAND_DERIVATIONS: Dict[str, Tuple[Tuple[str, str, float], ...]] = {
    "arm_L": (("cuff", "bottom", CUFF_BAND_RATIO),),
    "arm_R": (("cuff", "bottom", CUFF_BAND_RATIO),),
    "sleeve_L": (("cuff", "bottom", CUFF_BAND_RATIO),),
    "sleeve_R": (("cuff", "bottom", CUFF_BAND_RATIO),),
    "skirt": (("skirt_hem", "bottom", SKIRT_HEM_BAND_RATIO), ("waistband", "top", 0.08)),
    "skirt_body": (("skirt_hem", "bottom", SKIRT_HEM_BAND_RATIO), ("waistband", "top", 0.08)),
    "clothes_bottom": (("skirt_hem", "bottom", SKIRT_HEM_BAND_RATIO), ("waistband", "top", 0.08)),
    "clothes_top": (("collar", "top", 0.10),),
    "outer_body": (("collar", "top", 0.10),),
    "shirt": (("collar", "top", 0.10),),
    "boot_L": (("boot_cuff", "top", 0.15),),
    "boot_R": (("boot_cuff", "top", 0.15),),
}

#: Parts produced by geometric edge bands rather than by detection.
DERIVED_PARTS = frozenset({"cuff", "skirt_hem", "collar", "waistband", "boot_cuff",
                           "skirt_inner",
                           # P1 眼/口细节：全部由母掩码按像素证据再分，属派生层。
                           "eye_pupil", "eye_highlight",
                           "eyelash_upper", "eyelash_lower",
                           "teeth", "tongue", "lip_upper", "lip_lower"})

#: Eye masks that can be split into sclera (white) and iris by luminance.
EYE_SOURCES: Dict[str, str] = {
    "eyes_left": "left",
    "eyes_right": "right",
    "eye_left": "left",
    "eye_right": "right",
    "eye_white_L": "left",
    "eye_white_R": "right",
    "eye_white_left": "left",
    "eye_white_right": "right",
}

#: Hair masks that must end up split into front/back.
HAIR_FRONT = "hair_front"
HAIR_BACK = "hair_back"
#: 后发两侧的独立束（角色左 = 观察者右）。四条摆链靠这三个名字分工：
#: ``hair_back`` 走 ParamHairSwingBack，左右两束各自一条侧摆链。
HAIR_BACK_LEFT = "hair_back_left"
HAIR_BACK_RIGHT = "hair_back_right"
#: 前发左右两束（角色左 = 观察者右）。它们各走一条前发侧摆链。
HAIR_FRONT_LEFT = "hair_front_left"
HAIR_FRONT_RIGHT = "hair_front_right"

#: 前发分左右的门槛：某一侧像素 ≥ 前发总量的 8% 且 ≥ 300px。
#: 只按**连通块**归属分束，不做列切：前发本来就是几缕分开画的，按连通块归类
#: 不会产生新缝隙，也就不存在"摆动时从切缝裂开"的风险 —— 后发拒绝硬切正是
#: 因为这个（见 ``split_hair_strands`` 的说明）。
HAIR_FRONT_SIDE_MIN_RATIO = 0.08
HAIR_FRONT_SIDE_MIN_PX = 300

#: 后发分束的**自适应门槛**：每一束（含中间那束）至少要占后发总像素的这个比例，
#: 否则不切 —— 窄发/整块发被硬切成三份只会多出两条假缝。
HAIR_STRAND_MIN_RATIO = 0.12
#: 分割谷的判定：候选列的占用像素数 ≤ 该侧平均占用的这个比例才算「能分开」。
#: 1.0 表示不要求谷深（等于硬切），太松会把一整块平发切成三份。
HAIR_VALLEY_RATIO = 0.75


def _bbox_center_x(mask: np.ndarray) -> Optional[float]:
    cols = np.where(mask.any(axis=0))[0]
    if cols.size == 0:
        return None
    return float(cols.min() + cols.max()) / 2.0


def estimate_midline(part_masks: Dict[str, np.ndarray], width: int) -> float:
    """Estimate the vertical body midline in pixel coordinates."""
    for anchor in _MIDLINE_ANCHORS:
        mask = part_masks.get(anchor)
        if mask is None:
            continue
        mask = np.asarray(mask, dtype=bool)
        center = _bbox_center_x(mask)
        if center is not None and 0 <= center <= width:
            return center

    union = np.zeros((1, width), dtype=bool)
    for mask in part_masks.values():
        mask = np.asarray(mask, dtype=bool)
        if mask.ndim == 2:
            union = np.zeros(mask.shape, dtype=bool)
            for other in part_masks.values():
                other = np.asarray(other, dtype=bool)
                if other.shape == mask.shape:
                    union |= other
            center = _bbox_center_x(union)
            if center is not None:
                return center
            break

    return width / 2.0


def _component_labels(mask: np.ndarray):
    """Return a label image, preferring cv2 then scipy; None when unavailable."""
    try:
        import cv2  # type: ignore

        count, labels = cv2.connectedComponents(mask.astype(np.uint8))
        return labels if count > 1 else None
    except Exception:
        pass
    try:
        from scipy import ndimage  # type: ignore

        labels, count = ndimage.label(mask)
        return labels if count > 1 else None
    except Exception:
        return None


def _split_by_components(
    mask: np.ndarray,
    midline: float,
    minimum: int,
) -> Dict[str, np.ndarray]:
    """Assign each connected component to a side by its bbox centre.

    Components are never cut, so a limb drawn across the midline stays whole.
    """
    labels = _component_labels(mask)
    if labels is None:
        return {}

    left = np.zeros_like(mask, dtype=bool)
    right = np.zeros_like(mask, dtype=bool)
    found_left = found_right = False

    for label in range(1, int(labels.max()) + 1):
        component = labels == label
        if int(component.sum()) < minimum:
            continue
        cols = np.where(component.any(axis=0))[0]
        centre = float(cols.min() + cols.max()) / 2.0
        if centre >= midline:
            left |= component
            found_left = True
        else:
            right |= component
            found_right = True

    if not (found_left and found_right):
        return {}
    return {"L": left, "R": right}


def _split_by_column_gap(
    mask: np.ndarray,
    midline: float,
    minimum: int,
) -> Dict[str, np.ndarray]:
    """Split at the empty column closest to the body midline.

    Used when no labeling library is available. Only splits when a genuinely
    empty (or near-empty) column exists, so it cannot cut through a limb.
    """
    height, width = mask.shape
    columns = mask.sum(axis=0).astype(np.int64)
    occupied = np.where(columns > 0)[0]
    if occupied.size < 2:
        return {}

    left_edge, right_edge = int(occupied.min()), int(occupied.max())
    span = right_edge - left_edge
    if span < 8:
        return {}

    low = left_edge + max(1, int(span * 0.15))
    high = right_edge - max(1, int(span * 0.15))
    if high <= low:
        return {}

    best = low + int(np.argmin(columns[low : high + 1]))
    if int(columns[best]) > max(1, int(columns.max() * 0.05)):
        return {}

    xs = np.arange(width)[None, :]
    left = mask & (xs >= best)
    right = mask & (xs < best)
    if int(left.sum()) < minimum or int(right.sum()) < minimum:
        return {}
    return {"L": left, "R": right}


def split_mask_sides(
    mask: np.ndarray,
    midline: float,
    min_side_ratio: float = _MIN_SIDE_RATIO,
    use_components: bool = True,
) -> Dict[str, np.ndarray]:
    """Split one mask into character-left / character-right parts.

    Order of preference: connected components (keeps each limb whole), then an
    empty column gap, then a hard cut at the midline.
    """
    mask = np.asarray(mask, dtype=bool)
    if mask.ndim != 2 or not mask.any():
        return {}

    total = int(mask.sum())
    minimum = max(1, int(total * min_side_ratio))

    if use_components:
        sides = _split_by_components(mask, midline, minimum)
        if sides:
            return sides

    sides = _split_by_column_gap(mask, midline, minimum)
    if sides:
        return sides

    width = mask.shape[1]
    xs = np.arange(width)[None, :]
    left = mask & (xs >= midline)
    right = mask & (xs < midline)

    result: Dict[str, np.ndarray] = {}
    if int(left.sum()) >= minimum:
        result["L"] = left
    if int(right.sum()) >= minimum:
        result["R"] = right
    return result


def split_limb_parts(
    part_masks: Dict[str, np.ndarray],
    size: Tuple[int, int],
) -> Tuple[Dict[str, np.ndarray], List[str]]:
    """Replace coarse limb masks with per-side masks.

    Args:
        part_masks: mapping of part name -> boolean mask.
        size: ``(width, height)`` of the canvas.

    Returns:
        ``(new_masks, warnings)``. Coarse keys that were split are removed and
        replaced by ``<base>_L`` / ``<base>_R`` entries.
    """
    width = int(size[0])
    midline = estimate_midline(part_masks, width)

    result: Dict[str, np.ndarray] = {}
    warnings: List[str] = []

    for name, mask in part_masks.items():
        base = SIDED_SOURCE_PARTS.get(str(name))
        if base is None:
            # Explicit SVG or model labels and a coarse bilateral mask
            # may contribute disjoint pixels to the same named limb.
            result[name] = (result[name] | mask) if name in result else mask
            continue

        sides = split_mask_sides(mask, midline)
        if len(sides)==2:
            # Return small detached ink/antialias regions to their own side.
            remaining=np.asarray(mask,bool) & ~(sides["L"]|sides["R"])
            if remaining.any():
                left=np.arange(width)[None,:]>=midline
                sides["L"] |= remaining & left
                sides["R"] |= remaining & ~left
        if not sides:
            result[name] = mask
            warnings.append(SplitNote(
                f"{name} 未能按中线拆分，保留整块", "limb_no_midline", name))
            continue

        for side, side_mask in sides.items():
            target = f"{base}_{side}"
            result[target] = (result[target] | side_mask) if target in result else side_mask

        if len(sides) < 2:
            warnings.append(SplitNote(
                f"{name} 只检测到单侧（{next(iter(sides))}），另一侧缺失",
                "limb_single_side", name))

    return result, warnings


def _chromatic_iris(mask, rgb):
    """Recover a compact coloured disc including enclosed catchlights."""
    try:
        import cv2
    except ImportError:
        return None
    ys, xs = np.nonzero(mask)
    if not len(xs):
        return None
    box = np.s_[ys.min():ys.max()+1, xs.min():xs.max()+1]
    eye = mask[box]
    h, w = eye.shape
    if h < 8 or w < 10:
        return None
    patch = rgb[box][..., :3].astype(np.int16)
    colour = eye & (np.ptp(patch, axis=2) >= 36)
    count, labels, stats, centers = cv2.connectedComponentsWithStats(colour.astype("uint8"))
    if count < 2:
        return None
    idx = 1 + int(stats[1:, cv2.CC_STAT_AREA].argmax())
    left, top, width, height, area = stats[idx]
    cx, cy = centers[idx]
    if not (.18 <= area / eye.sum() <= .72 and .55 <= width/height <= 1.65
            and .2*w <= cx <= .8*w and .2*h <= cy <= .85*h):
        return None
    points = cv2.findNonZero((labels == idx).astype("uint8"))
    hull = np.zeros_like(eye, dtype="uint8")
    cv2.fillConvexPoly(hull, cv2.convexHull(points), 1)
    disc = eye & hull.astype(bool)
    if area < .62 * disc.sum() or disc.sum() > .78 * eye.sum():
        return None
    # The dark limbus is often achromatic. Recover its lateral edges
    # and the glint inside the disc without admitting the upper lash.
    y, x = np.ogrid[:h, :w]
    dx = (x - (left + (width - 1) / 2)) / (width * .5 + 1)
    dy = (y - (top + (height - 1) / 2)) / (height * .5 + 1)
    interior = (dx**2 + dy**2 <= 1) & (y >= top)
    rim = cv2.dilate(hull, np.ones((3, 3), np.uint8)) > 0
    disc |= eye & interior & (rim | (dx**2 + dy**2 < .72))
    if disc.sum() > .78 * eye.sum():
        return None
    outside = patch[eye & ~disc].mean(axis=1)
    if (outside > 150).sum() < .08 * eye.sum():
        return None
    result = np.zeros_like(mask)
    result[box] = disc
    return result


def _lower_eye_edge(mask, face, rgb):
    """Recover antialiased lower lashes and sclera fringes left on the face."""
    try:
        import cv2
    except ImportError:
        return np.zeros_like(mask)

    ys, xs = np.nonzero(mask)
    height = int(np.ptp(ys)) + 1
    if height < 8 or np.ptp(xs) < 10:
        return np.zeros_like(mask)
    radius = max(1, min(3, round(height / 18)))
    ring = cv2.dilate(mask.astype(np.uint8), np.ones((3, 3), np.uint8),
                      iterations=radius).astype(bool) & ~mask & face
    ring[:int(ys.min() + .70 * height)] = False
    # Leave the canthi and adjacent hair strands in their original layers.
    inset = max(1, round(.14 * (np.ptp(xs) + 1)))
    ring[:, :xs.min() + inset] = False
    ring[:, xs.max() + 1 - inset:] = False
    # Sample skin below the eye, outside the transition band.
    patch = np.s_[ys.max()+radius+1:ys.max()+radius+1+height//3, xs.min():xs.max()+1]
    skin = rgb[patch][face[patch], :3]
    if len(skin) < 12:
        return np.zeros_like(mask)
    tone = np.median(skin, axis=0)
    if tone[0] - tone[2] < 12:
        return np.zeros_like(mask)
    colors = rgb[ring, :3].astype(float)
    neutral = np.ptp(colors, axis=1) < .65 * np.ptp(tone)
    ring[ring] = (neutral & (colors[:, 2] > tone[2] + 18)) | (
        (colors.mean(axis=1) < tone.mean() - 32) & (np.ptp(colors, axis=1) < 48))
    return ring


def split_eye_parts(
    part_masks: Dict[str, np.ndarray],
    image_rgb: np.ndarray,
) -> Tuple[Dict[str, np.ndarray], List[str]]:
    """Split each eye mask into sclera (``eyewhite_*``) and iris (``irides_*``).

    Within a high-contrast eye, prefer a compact chromatic disc. Fall back
    to luminance for neutral eyes and keep the input when neither split
    has enough evidence.
    """
    result: Dict[str, np.ndarray] = dict(part_masks)
    warnings: List[str] = []

    rgb = np.asarray(image_rgb)
    if rgb.ndim != 3 or rgb.shape[2] < 3:
        return result, warnings

    luminance = (
        0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]
    ).astype(np.float32)

    for name, side in EYE_SOURCES.items():
        mask = result.pop(name, None)
        if mask is None:
            continue

        mask = np.asarray(mask, dtype=bool)
        if int(mask.sum()) < 30:
            result[name] = mask
            continue

        values = luminance[mask]
        low, high = np.percentile(values, 20), np.percentile(values, 80)
        if high - low < 10:
            result[name] = mask
            warnings.append(SplitNote(
                f"{name} 明暗差不足，未拆分眼白/瞳孔", "eye_low_contrast", name))
            continue

        threshold = (low + high) / 2.0
        iris = _chromatic_iris(mask, rgb)
        if iris is None:
            iris = mask & (luminance <= threshold)
        sclera = mask & ~iris
        iris_ratio = float(iris.sum()) / max(1, int(mask.sum()))
        if not iris.any() or not sclera.any() or not 0.08 <= iris_ratio <= 0.85:
            result[name] = mask
            warnings.append(SplitNote(
                f"{name} 眼白/瞳孔比例异常（{iris_ratio:.0%}），保留整块",
                "eye_ratio_abnormal", name))
            continue

        if "face" in result and result["face"].dtype == np.bool_:
            fringe = _lower_eye_edge(mask, result["face"], rgb)
            result["face"] = result["face"] & ~fringe
            sclera = sclera | fringe
        result[f"irides_{side}"] = iris
        result[f"eyewhite_{side}"] = sclera

    return result, warnings


def _valley_candidates(columns: np.ndarray, lo: int, hi: int) -> List[int]:
    """``[lo, hi)`` 内按占用升序给出候选切列（最多 3 个，且必须真的形成谷）。

    「谷」的判据是占用 ≤ 该侧平均占用的 ``HAIR_VALLEY_RATIO``。没有这个判据时
    一整块平直的后发也会被切成三份，凭空多出两条会在摆动时张开的假缝。
    """
    if hi <= lo:
        return []
    segment = columns[lo:hi]
    mean = float(segment.mean()) or 1.0
    picked: List[int] = []
    for offset in np.argsort(segment)[:3]:
        if int(segment[offset]) > HAIR_VALLEY_RATIO * mean:
            continue
        picked.append(lo + int(offset))
    return picked


def split_hair_strands(
    mask: np.ndarray,
    midline: float,
) -> Tuple[Dict[str, np.ndarray], List[str]]:
    """把后发按「能分开的束」切成 中/左/右，束数自适应（1~3）。

    四条头发摆链的名字分工是固定的：``hair_back``（中）走慢摆，
    ``hair_back_left`` / ``hair_back_right`` 各走一条侧摆。但**不能无条件**切成
    三束 —— 窄发或整块平发被硬切，静止时看不出来，摆起来就会从切缝裂开。
    所以这里的束数由几何决定：

    * 两侧各找到一个「谷」且三束都够大 → 3 束（四束头发的完整形态）；
    * 只有一侧分得开 → 2 束（该侧独立，其余留在 ``hair_back``）；
    * 都不成立 → 原样返回，交给 ``split_hair_parts`` 保留单束 ``hair_back``。

    返回的掩码**互不重叠且并集等于输入**，所以切分本身不丢像素。
    """
    mask = np.asarray(mask, dtype=bool)
    if mask.ndim != 2 or not mask.any():
        return {}, []

    total = int(mask.sum())
    minimum = max(1, int(total * HAIR_STRAND_MIN_RATIO))
    columns = mask.sum(axis=0).astype(np.int64)
    occupied = np.where(columns > 0)[0]
    if occupied.size < 3:
        return {}, []
    x0, x1 = int(occupied.min()), int(occupied.max())
    if x1 - x0 < 4:
        return {}, []

    def part_px(lo: int, hi: int) -> int:
        return int(columns[lo:hi].sum())

    def band(lo: int, hi: int) -> np.ndarray:
        """``[lo, hi)`` 列范围的原尺寸掩码 —— 切列不能把数组裁窄，
        否则和其它层做按位与/或时形状对不上。"""
        out = np.zeros_like(mask)
        out[:, max(0, lo):max(0, hi)] = mask[:, max(0, lo):max(0, hi)]
        return out

    mid = int(round(float(midline)))
    mid = min(max(mid, x0 + 1), x1 - 1) if x1 - x0 >= 2 else x0

    # 三束：左切点在中线左边、右切点在中线右边；三束都必须 ≥ minimum。
    best3 = None
    for left_cut in _valley_candidates(columns, x0 + 1, mid):
        for right_cut in _valley_candidates(columns, mid + 1, x1):
            parts = (part_px(x0, left_cut), part_px(left_cut, right_cut),
                     part_px(right_cut, x1 + 1))
            if min(parts) < minimum:
                continue
            score = int(columns[left_cut]) + int(columns[right_cut])
            if best3 is None or score < best3[0]:
                best3 = (score, left_cut, right_cut)
    if best3 is not None:
        _, left_cut, right_cut = best3
        return {
            HAIR_BACK_RIGHT: band(0, left_cut),
            HAIR_BACK: band(left_cut, right_cut),
            HAIR_BACK_LEFT: band(right_cut, mask.shape[1]),
        }, ["后发按谷切成中/左/右三束（自适应：三束都够大）"]

    # 两束：只在分得开的那一侧切一刀，其余仍归 hair_back。
    best2 = None
    for cut in _valley_candidates(columns, x0 + 1, mid):
        if part_px(x0, cut) >= minimum and part_px(cut, x1 + 1) >= minimum:
            if best2 is None or int(columns[cut]) < best2[0]:
                best2 = (int(columns[cut]), cut, HAIR_BACK_RIGHT)
    for cut in _valley_candidates(columns, mid + 1, x1):
        if part_px(cut, x1 + 1) >= minimum and part_px(x0, cut) >= minimum:
            if best2 is None or int(columns[cut]) < best2[0]:
                best2 = (int(columns[cut]), cut, HAIR_BACK_LEFT)
    if best2 is not None:
        _, cut, side_name = best2
        if side_name == HAIR_BACK_RIGHT:
            outside, rest = band(0, cut), band(cut, mask.shape[1])
        else:
            outside, rest = band(cut, mask.shape[1]), band(0, cut)
        return {side_name: outside, HAIR_BACK: rest}, [
            f"后发只有一侧能分开，切成两束（{side_name} + {HAIR_BACK}）"]

    return {}, []


def split_hair_front_sides(
    mask: np.ndarray,
    midline: float,
) -> Tuple[Dict[str, np.ndarray], List[str]]:
    """把前发按**连通块**归到左右两束，分不开就原样保留单束。

    为什么不像后发那样列切：后发是一整块连续的发片，列切会在摆动时从切缝
    裂开，所以那边用"谷 + 三束都够大"的严格判据；前发则本来就是几缕分开
    画出来的（实测这块前发有 5 个 ≥150px 的连通块），按连通块归类天然没有
    接缝，不需要额外重叠。

    判据：左右各 ≥ ``HAIR_FRONT_SIDE_MIN_PX`` 且 ≥ 前发总量的
    ``HAIR_FRONT_SIDE_MIN_RATIO``。任一侧不够就返回空字典。
    """
    mask = np.asarray(mask, dtype=bool)
    if mask.ndim != 2 or not mask.any():
        return {}, []
    total = int(mask.sum())
    labels = _component_labels(mask)
    if labels is None:
        return {}, []

    minimum = max(HAIR_FRONT_SIDE_MIN_PX, int(total * HAIR_FRONT_SIDE_MIN_RATIO))
    left = np.zeros_like(mask)
    right = np.zeros_like(mask)
    for index in range(1, int(labels.max()) + 1):
        component = labels == index
        if not component.any():
            continue
        xs = np.nonzero(component)[1]
        if float(xs.mean()) < float(midline):
            left |= component
        else:
            right |= component

    left_px, right_px = int(left.sum()), int(right.sum())
    if left_px < minimum or right_px < minimum:
        return {}, []
    return {HAIR_FRONT_LEFT: left, HAIR_FRONT_RIGHT: right}, [
        f"前发按连通块分成左右两束（{left_px} / {right_px} px）"]


def split_hair_parts(
    part_masks: Dict[str, np.ndarray],
) -> Tuple[Dict[str, np.ndarray], List[str]]:
    """Ensure hair is split into distinct front/back masks（并尽量拆出左右两束）。

    Some backends emit one hair mask and copy it into both slots, which draws
    the same pixels twice. When the two masks are identical (or one is
    missing), the hair mass is split against the face box: hair covering the
    face is front hair, the rest is back hair.

    前后确定以后，后发交给 :func:`split_hair_strands` 按几何拆成中/左/右，
    前发交给 :func:`split_hair_front_sides` 按连通块归到左右两束 —— 两者都是
    自适应：拆不开就保持单束，绝不硬切出假缝。
    """
    result, warnings = _ensure_hair_front_back(part_masks)

    front = result.get(HAIR_FRONT)
    if front is not None:
        front_mask = np.asarray(front, dtype=bool)
        if front_mask.any():
            midline = estimate_midline(result, front_mask.shape[1])
            sides, side_warnings = split_hair_front_sides(front_mask, midline)
            if sides:
                result.pop(HAIR_FRONT, None)
                result.update(sides)
                warnings.extend(side_warnings)

    back = result.get(HAIR_BACK)
    if back is None:
        return result, warnings
    back_mask = np.asarray(back, dtype=bool)
    if not back_mask.any():
        return result, warnings
    midline = estimate_midline(result, back_mask.shape[1])
    strands, strand_warnings = split_hair_strands(back_mask, midline)
    if strands:
        result.pop(HAIR_BACK, None)
        result.update(strands)
        warnings.extend(strand_warnings)
    return result, warnings


def _ensure_hair_front_back(
    part_masks: Dict[str, np.ndarray],
) -> Tuple[Dict[str, np.ndarray], List[str]]:
    """把「同一块掩码同时当刘海和后发」的情况拆成前后两份。"""
    result: Dict[str, np.ndarray] = dict(part_masks)
    warnings: List[str] = []

    front = result.get(HAIR_FRONT)
    back = result.get(HAIR_BACK)
    if front is None and back is None:
        return result, warnings

    front_mask = np.asarray(front, dtype=bool) if front is not None else None
    back_mask = np.asarray(back, dtype=bool) if back is not None else None
    if front_mask is not None and back_mask is not None and not np.array_equal(front_mask, back_mask):
        return result, warnings

    shape = front_mask.shape if front_mask is not None else back_mask.shape
    hair = np.zeros(shape, dtype=bool)
    if front_mask is not None:
        hair |= front_mask
    if back_mask is not None:
        hair |= back_mask
    if not hair.any():
        return result, warnings

    face = result.get("face")
    face_mask = np.asarray(face, dtype=bool) if face is not None else None

    if face_mask is not None and face_mask.shape == shape and face_mask.any():
        new_front = hair & face_mask
        new_back = hair & ~face_mask
        source = "面部包围盒"
    else:
        rows = np.where(hair.any(axis=1))[0]
        top, bottom = int(rows.min()), int(rows.max())
        cut = top + max(1, int((bottom - top + 1) * 0.4))
        new_front = hair.copy()
        new_front[cut:, :] = False
        new_back = hair.copy()
        new_back[:cut, :] = False
        source = "上部 40%"

    if not new_front.any() or not new_back.any():
        warnings.append(SplitNote(
            "头发前后拆分失败，保留原掩码", "hair_front_back_failed", "hair"))
        return result, warnings

    result[HAIR_FRONT] = new_front
    result[HAIR_BACK] = new_back
    warnings.append(SplitNote(
        f"头发前后由同一掩码按{source}拆分", "hair_front_back_inferred", "hair"))
    return result, warnings


#: Parent masks that can be split into front/back by a depth map.
#: Larger depth = nearer to the viewer = front layer.
DEPTH_SPLIT_PARENTS: Dict[str, Tuple[str, str]] = {
    "hair": ("hair_front", "hair_back"),
    "hair_mid": ("hair_front", "hair_back"),
    "skirt": ("skirt_front", "skirt_back"),
    "skirt_body": ("skirt_front", "skirt_back"),
    "clothes_bottom": ("bottomwear_front", "bottomwear_back"),
}


def _normalize_depth(depth_map) -> Optional[np.ndarray]:
    depth = np.asarray(depth_map, dtype=np.float32)
    if depth.ndim != 2 or depth.size == 0:
        return None
    finite = depth[np.isfinite(depth)]
    if finite.size == 0:
        return None
    peak = float(np.nanmax(finite))
    if peak > 1.0:
        depth = depth / peak
    return depth


def split_depth_parts(
    part_masks: Dict[str, np.ndarray],
    depth_map,
) -> Tuple[Dict[str, np.ndarray], List[str]]:
    """Split selected parts into front/back using a per-pixel depth map.

    No depth map means no split: this function never invents depth values.
    """
    depth = _normalize_depth(depth_map)
    if depth is None:
        return part_masks, ["深度图不可用，跳过前后分层"]

    result: Dict[str, np.ndarray] = dict(part_masks)
    warnings: List[str] = []

    for parent, (front_name, back_name) in DEPTH_SPLIT_PARENTS.items():
        mask = result.get(parent)
        if mask is None:
            continue

        mask = np.asarray(mask, dtype=bool)
        if mask.shape != depth.shape:
            warnings.append(SplitNote(
                f"{parent} 与深度图尺寸不一致，跳过", "depth_size_mismatch", parent))
            continue
        total = int(mask.sum())
        if total < 100:
            continue

        values = depth[mask]
        low, high = np.percentile(values, 10), np.percentile(values, 90)
        if high - low < 0.02:
            warnings.append(SplitNote(
                f"{parent} 深度差不足，未拆前后", "depth_insufficient", parent))
            continue

        threshold = float(np.median(values))
        front = mask & (depth >= threshold)
        back = mask & (depth < threshold)
        if int(front.sum()) < total * 0.1 or int(back.sum()) < total * 0.1:
            warnings.append(SplitNote(
                f"{parent} 前后比例失衡，保留整块", "depth_ratio_unbalanced", parent))
            continue

        result.pop(parent, None)
        result[front_name] = result.get(front_name, np.zeros_like(mask)) | front
        result[back_name] = result.get(back_name, np.zeros_like(mask)) | back
        warnings.append(SplitNote(
            f"{parent} 按深度拆为 {front_name}/{back_name}", "depth_split_done", parent))

    return result, warnings


def attach_depths(
    layers: Dict[str, Dict],
    part_masks: Dict[str, np.ndarray],
    depth_map,
) -> Dict[str, Dict]:
    """Attach each layer's mean depth so ordering can use depth instead of z."""
    depth = _normalize_depth(depth_map)
    if depth is None:
        return layers

    for name, info in layers.items():
        mask = part_masks.get(name)
        if mask is None:
            continue
        mask = np.asarray(mask, dtype=bool)
        if mask.shape != depth.shape or not mask.any():
            continue
        info["depth"] = round(float(depth[mask].mean()), 6)
    return layers


def _side_suffix(name: str) -> Optional[str]:
    lowered = str(name).lower()
    for suffix, side in (("_left", "L"), ("_right", "R"), ("_l", "L"), ("_r", "R")):
        if lowered.endswith(suffix):
            return side
    return None


def _edge_band(mask: np.ndarray, edge: str, ratio: float) -> Tuple[Optional[np.ndarray], Optional[np.ndarray]]:
    """Return ``(band, remainder)`` for the top or bottom band of a mask."""
    mask = np.asarray(mask, dtype=bool)
    rows = np.where(mask.any(axis=1))[0]
    if rows.size == 0:
        return None, None

    # 边缘按"实体行"算，而不是最上/最下任意一行：细长的飘带尾巴会把范围
    # 拉长一百多行，导致按比例切出来的带子落在尾巴上（实测 74px）。
    widths = mask.sum(axis=1)
    widest = int(widths.max())
    threshold = max(1, int(round(widest * DENSE_ROW_RATIO)))
    dense = np.where(widths >= threshold)[0]
    solid = dense if dense.size >= 2 else rows

    top, bottom = int(solid.min()), int(solid.max())
    height = bottom - top + 1
    band_height = max(MIN_BAND_PX, int(round(height * ratio)))
    if band_height >= height:
        return None, None

    band = np.zeros_like(mask, dtype=bool)
    if edge == "bottom":
        band[bottom - band_height + 1 : bottom + 1, :] = mask[bottom - band_height + 1 : bottom + 1, :]
    else:
        band[top : top + band_height, :] = mask[top : top + band_height, :]

    return band, mask & ~band


def _collar_band(
    mask: np.ndarray,
    part_masks: Dict[str, np.ndarray],
    image_rgb: Optional[np.ndarray] = None,
) -> Tuple[Optional[np.ndarray], Optional[np.ndarray]]:
    """Extract clothing immediately supported by the neck.

    A fixed top-of-bounding-box band works for high collars, but it selects
    shoulder pixels on long coats and misses collars that sit below the jaw.
    Use the detected neck as an anchor and keep only the coherent portion of
    the garment in a narrow neck-height window. If the anchor is absent or the
    evidence is too small, callers retain the original garment unchanged.
    """
    neck = np.asarray(part_masks.get("neck"), dtype=bool)
    if neck.shape != mask.shape or not neck.any():
        return None, None
    rows, cols = np.nonzero(neck)
    garment_rows, garment_cols = np.nonzero(mask)
    if not len(garment_rows):
        return None, None
    face = np.asarray(part_masks.get("face"), dtype=bool)
    face_h = int(np.ptp(np.nonzero(face)[0]) + 1) if face.shape == mask.shape and face.any() else int(np.ptp(rows) + 1)
    # A collar may overlap the lower jaw, while a shirt body begins further
    # below. Keep the window proportional to the face and neck sizes.
    top = max(int(garment_rows.min()), int(rows.max()) - max(2, round(face_h * .08)))
    bottom = min(int(garment_rows.max()), int(rows.max()) + max(3, round(face_h * .20)))
    if bottom <= top:
        return None, None
    center = float(np.median(cols))
    width = max(float(np.ptp(cols) + 1) * 1.8, face_h * .32)
    x0 = max(int(garment_cols.min()), round(center - width / 2))
    x1 = min(int(garment_cols.max()), round(center + width / 2))
    yy, xx = np.ogrid[:mask.shape[0], :mask.shape[1]]
    candidate = mask & (yy >= top) & (yy <= bottom) & (xx >= x0) & (xx <= x1)
    if not candidate.any():
        return None, None
    # A fabric fold detached from the neckline must not become a collar.
    try:
        import cv2
        radius = max(3, round(.13 * face_h))
        support = cv2.dilate(neck.astype(np.uint8), np.ones((radius*2+1,)*2, np.uint8))
        candidate &= support.astype(bool)
        touching = cv2.dilate(neck.astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool)
        if not (touching & candidate).any():
            return None, None
    except ImportError:  # pragma: no cover
        return None, None
    if image_rgb is not None and image_rgb.shape[:2] == mask.shape:
        # The parser can put bare upper chest in topwear. Retain those pixels
        # in the torso instead of promoting them to an invented fabric collar.
        rgb = image_rgb[..., :3].astype(np.float32)
        skin = np.median(rgb[neck], axis=0)
        delta = rgb - skin
        skin_colour = (
            np.linalg.norm(delta - delta.mean(2, keepdims=True), axis=2) < 15
        ) & (np.linalg.norm(delta, axis=2) < 85)
        candidate &= ~skin_colour
        cy, cx = np.nonzero(candidate)
        if not cy.size or candidate.sum() < .30 * (np.ptp(cy)+1) * (np.ptp(cx)+1):
            # A sparse necklace/chain over bare skin remains with the torso.
            return None, None
    if int(candidate.sum()) < max(8, int(mask.sum() * .01)) or not _is_coherent(candidate):
        return None, None
    if image_rgb is not None and image_rgb.shape[:2] == mask.shape and face.shape == mask.shape:
        from core.segment_engine.garment_edges import neckline_bow
        candidate = neckline_bow(candidate, mask, image_rgb, center, face_h)
    return candidate, mask & ~candidate
def recover_reaching_sleeves(parts, rgba):
    """Isolate an outstretched palm before a vertical cuff/elbow cut.

    Require an external, face-coloured hand component at shoulder level
    connected to a broad sleeve. Detached strips below the sleeve belong
    to the outfit, not to a rotating wrist. Uncertain poses stay untouched.
    """
    if not {"clothes_top", "face"} <= parts.keys():
        return parts
    ty, tx = np.nonzero(parts["clothes_top"])
    fy, fx = np.nonzero(parts["face"])
    if min(tx.size, fx.size) < 150 or parts["face"].dtype != bool:
        return parts
    center = float(np.median(tx))
    scale = float(np.ptp(fx)) + 1
    if scale < 32 or not .5*scale < np.ptp(ty) < 3*scale:
        return parts
    import cv2
    rgb = rgba[:, :, :3]
    skin = np.median(rgb[parts["face"]], axis=0)
    result = dict(parts)
    for side in ("L", "R"):
        arm, hand = f"arm_{side}", f"hand_{side}"
        upper, lower = f"arm_upper_{side}", f"arm_lower_{side}"
        if arm not in parts or hand not in parts or upper in parts or lower in parts:
            continue
        if parts[arm].dtype != bool or parts[hand].dtype != bool:
            continue
        count, ids, stats, centers = cv2.connectedComponentsWithStats(parts[hand].astype(np.uint8))
        if count < 3:
            continue
        # A mislabelled sash often dominates the hand mask. Only the
        # outlying compact skin island should anchor a sideways reach.
        for i in np.argsort(-stats[1:, 4])+1:
            x, y, w, h, size = map(int, stats[i])
            if size < max(80, .04*scale*scale):
                break
            cx, cy = centers[i]
            sign = 1 if cx > center else -1
            wrist = x if sign > 0 else x+w-1
            if (not .45*scale <= w <= 1.45*scale or not .65 <= w/h <= 2.
                    or not .2 < size/(w*h) < .85
                    or abs(cx-center) < 1.55*scale
                    or not ty.min()-.35*scale < cy < ty.max()+.1*scale
                    or not .08*scale < sign*(wrist-(tx.max() if sign > 0 else tx.min())) < 1.2*scale):
                continue
            palm = ids == i
            if np.linalg.norm(np.median(rgb[palm], axis=0)-skin) > 42:
                continue
            # Profile the sleeve moving from the wrist towards the torso.
            # Stop once the section ceases to support an upper arm.
            candidates = parts[arm] | parts[hand]
            y0 = max(0, int(cy-.68*h))
            y1 = min(candidates.shape[0], int(cy+1.02*h))
            distances = np.arange(1, min(int(1.6*scale), int(abs(wrist-center))))
            widths = candidates[y0:y1, wrist-sign*distances].sum(axis=0)
            narrow = np.flatnonzero(widths < .32*h)
            length = int(narrow[0]) if narrow.size else len(distances)
            if length < .60*scale or np.median(widths[:length]) < .56*h:
                continue
            yy, xx = np.ogrid[:candidates.shape[0], :candidates.shape[1]]
            along = (wrist-xx)*sign
            # A small rim captures ink around fingertips. Do not expand
            # into the cuff or consume other nearby isolated ornaments.
            rim = cv2.dilate(palm.astype(np.uint8), np.ones((5, 5), np.uint8))
            palm = (rim > 0) & candidates & (along <= 0)
            # A slim finger may be disconnected by the wrist ink.
            size_px = max(3, round(.16*w))
            near = cv2.dilate(palm.astype(np.uint8), np.ones((size_px, size_px), np.uint8))
            nearby = (near > 0) & candidates & (along <= 0)
            palm[nearby] |= np.linalg.norm(rgb[nearby]-skin, axis=1) < 74
            # Follow the rounded underside of the sleeve, excluding the
            # long fabric and background below the forearm.
            reach = (along >= -.43*w) & (along <= length)
            edge = cy + .97*h - .52*h*((along-.12*length)/length)**2
            sleeve = candidates & ~palm & reach & (yy >= y0) & (yy <= edge)
            _, groups, areas, _ = cv2.connectedComponentsWithStats(sleeve.astype(np.uint8))
            if len(areas) < 2:
                continue
            sleeve &= groups == 1 + np.argmax(areas[1:, 4])
            split = int(.53*length)
            a = sleeve & (along > split)
            b = sleeve & (along <= split)
            if min(a.sum(), b.sum()) < .12*scale**2:
                continue
            cap = max(2, int(.09*length))
            shared = sleeve & (np.abs(along-split) <= cap) & (rgba[:, :, 3] == 255)
            # Keep every source texel, with duplication limited to the
            # opaque elbow overlap. Fragments remain attached to clothing.
            trim = candidates & ~(palm | sleeve)
            result["accessories"] = result.get("accessories", False) | trim
            del result[arm]
            result[upper], result[lower], result[hand] = a | shared, b | shared, palm
            break
    return result


def _sleeve_edge(colors, expected, radius, side):
    """Trace a continuous sleeve outline between shoulder and wrist."""
    # Ignore alpha-only edges of the rough cutout. Reward ink gradients
    # near the expected side and penalize jumps to unrelated detail.
    strength = np.linalg.norm(np.diff(colors.astype(np.float32), axis=1), axis=2)
    x = np.arange(strength.shape[1])
    distance = (x[None, :] - expected[:, None]) / radius
    scores = np.minimum(1., strength / 53.) - .55 * distance**2 + side * .10 * distance
    scores[np.abs(distance) > 1.4] = -1e5
    prior = scores[0]
    back = np.zeros(scores.shape, dtype=np.int32)
    offsets = np.arange(-3, 4)
    previous = np.clip(x[None, :] + offsets[:, None], 0, len(x)-1)
    cost = .055 * offsets[:, None]**2
    for row in range(1, len(scores)):
        links = prior[previous] - cost
        best = links.argmax(axis=0)
        back[row] = previous[best, x]
        prior = scores[row] + links[best, x]
    path = np.empty(len(scores), dtype=int)
    path[-1] = prior.argmax()
    for row in range(len(path)-1, 0, -1):
        path[row-1] = back[row, path[row]]
    support = np.mean(strength[np.arange(len(path)), path] > 17)
    return path, support


def recover_diagonal_sleeves(parts, rgba):
    """Recover an oblique sleeve when cloth is mistaken for a hanging hand.

    The endpoint must match the face palette and be surrounded by a
    competing tail or trim mask, while a different strip labelled arm continues
    below the fingertips. Require two supported ink paths to the shoulder.
    """
    corrected = set()
    donors = ("hair_back", "clothes_top", "clothes_bottom", "accessories", "tail")
    if not {"clothes_top", "face"} <= parts.keys() or not {"tail", "accessories"} & parts.keys():
        return parts, corrected
    if any(parts[key].dtype != bool for key in (*donors, "face") if key in parts):
        return parts, corrected
    ty, tx = np.nonzero(parts["clothes_top"])
    fx = np.nonzero(parts["face"])[1]
    if min(tx.size, fx.size) < 150:
        return parts, corrected
    scale = int(np.ptp(fx)) + 1
    if scale < 45 or not .5*scale < np.ptp(ty) < 3*scale:
        return parts, corrected
    import cv2
    face_x = np.median(fx)
    skin = np.median(rgba[parts["face"], :3], axis=0)
    result = dict(parts)
    for side in ("L", "R"):
        arm, hand = f"arm_{side}", f"hand_{side}"
        if (arm not in parts or hand not in parts
                or f"arm_upper_{side}" in parts or f"arm_lower_{side}" in parts
                or parts[arm].dtype != bool or parts[hand].dtype != bool):
            continue
        count, ids, boxes, centers = cv2.connectedComponentsWithStats(parts[hand].astype(np.uint8))
        if count < 5:
            continue
        hand_size, arm_size = parts[hand].sum(), parts[arm].sum()
        for i in np.argsort(-boxes[1:, 4]) + 1:
            x, y, w, h, size = map(int, boxes[i])
            if size < max(80, .025*scale*scale):
                break
            cx, cy = centers[i]
            if not (.26*scale <= w <= .85*scale and 1.05 < h/w < 2.4 and size < .60*hand_size
                    and 1.3*scale < abs(cx-face_x) < 2.6*scale
                    and 1.6*scale < cy-ty.min() < 3.9*scale):
                continue
            palm = ids == i
            # Ink and palm creases may occupy half the hand. Require a
            # substantial area of actual skin, even on the shaded side.
            if np.mean(np.linalg.norm(rgba[palm, :3]-skin, axis=1) <= 38) < .30:
                continue
            rim = cv2.dilate(palm.astype(np.uint8), np.ones((7, 7), np.uint8)) > 0
            trim = parts.get("tail", False) | parts.get("accessories", False)
            if (trim & rim).sum() < .10*size or parts[arm][y+h:].sum() < .15*arm_size:
                continue
            sign = np.sign(cx-face_x)
            start = round(ty.min() + .33*scale)
            stop = min(len(rgba), round(y + .12*scale))
            if stop-start < 1.3*scale:
                continue
            wrist = np.median(np.nonzero(palm[y:y+max(3, h//4)])[1])
            shoulder = face_x + sign*.49*scale
            x0 = max(0, int(min(shoulder, wrist) - .82*scale))
            x1 = min(rgba.shape[1], int(max(shoulder, wrist) + .82*scale))
            crop = rgba[start:stop, x0:x1, :3]
            t = np.linspace(0., 1., len(crop))
            line = (1.-t)*shoulder + t*wrist - x0
            # A tapered prior only defines the search region. The two
            # paths themselves must follow visible edges over most rows.
            half = np.interp(t, [0, .22, .55, .85, 1], [.08, .34, .32, .31, .19]) * scale
            left, ls = _sleeve_edge(crop, line-half, .26*scale, -1)
            right, rs = _sleeve_edge(crop, line+half, .26*scale, 1)
            if min(ls, rs) < .55 or np.mean(right-left > .28*scale) < .76:
                continue
            candidates = parts[arm] | parts[hand]
            for key in donors:
                if key in result:
                    candidates |= result[key]
            # Recover shaded fingers only when connected to the palm.
            box = np.s_[y:y+h+4, max(0, x-w//3):x+w+w//3]
            matched = np.linalg.norm(rgba[box][:, :, :3].astype(float)-skin, axis=2) < 110
            _, labels = cv2.connectedComponents((matched & candidates[box]).astype(np.uint8))
            touches = np.unique(labels[palm[box]])
            palm[box] |= np.isin(labels, touches[touches != 0])
            palm = (cv2.dilate(palm.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0) & candidates
            sleeve = np.zeros_like(palm)
            xx = np.arange(x1-x0)
            sleeve[start:stop, x0:x1] = (xx >= left[:, None]) & (xx <= right[:, None]+1)
            sleeve &= candidates & ~palm
            if (sleeve & parts[arm]).sum() < .10*sleeve.sum() or not np.any(sleeve & rim):
                continue
            active = palm | sleeve
            trim = (parts[arm] | parts[hand]) & ~active
            for key in donors:
                if key in result:
                    result[key] = result[key] & ~active
            result["accessories"] = result.get("accessories", False) | trim
            result[hand], result[arm] = palm, sleeve
            corrected.add(side)
            break
    return result, corrected


def overlap_sleeve_texture(parts, side, source, alpha):
    """Extend a split sleeve behind its own opaque fabric at the elbow."""
    upper, lower = f"arm_upper_{side}", f"arm_lower_{side}"
    if upper not in parts or lower not in parts or source is None:
        return
    a, b = parts[upper], parts[lower]
    if not a.any() or not b.any() or (a & b).any():
        return
    import cv2
    ys, xs = np.nonzero(source)
    if not len(ys):
        return
    roi = np.s_[ys.min():ys.max()+1, xs.min():xs.max()+1]
    radius = max(2, round(.05 * np.ptp(ys)))
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2*radius+1, 2*radius+1))
    near = cv2.dilate(a[roi].astype(np.uint8), kernel)
    shared = source[roi] & b[roi] & (near > 0) & (alpha[roi] == 255)
    parts[upper] = a.copy()
    parts[upper][roi] |= shared


def split_garment_details(
    part_masks: Dict[str, np.ndarray],
    size: Tuple[int, int],
    image_rgb: Optional[np.ndarray] = None,
) -> Tuple[Dict[str, np.ndarray], List[str]]:
    """Promote cuffs, skirt hem and collar into independent layers.

    These are geometric bands cut from an already-detected garment mask. They
    are honest *derived* pieces, not learned detections, and are marked as such
    in the manifest.
    """
    width = int(size[0])
    # A face edit must not move the hem split on an unchanged torso.
    torso = {k: part_masks[k] for k in ("neck", "clothes_top") if k in part_masks
             and part_masks[k] is not None and np.any(part_masks[k])}
    midline = estimate_midline(torso or part_masks, width)

    result: Dict[str, np.ndarray] = {}
    derived: List[str] = []

    def _merge(name: str, mask: np.ndarray) -> None:
        if name in result:
            result[name] = result[name] | mask
        else:
            result[name] = mask

    # Resolve the wrist before the horizontal cuff fallback. The hand can
    # occur before the arm in imported dictionaries, so stage both together.
    traced = set()
    if image_rgb is not None and "face" in part_masks:
        from core.segment_engine.garment_edges import hanging_wrist
        part_masks = dict(part_masks)
        for side in ("L", "R"):
            arm, hand, cuff = f"arm_{side}", f"hand_{side}", f"cuff_{side}"
            if arm not in part_masks or hand not in part_masks or cuff in part_masks:
                continue
            boundary = hanging_wrist(
                np.asarray(part_masks[arm], dtype=bool), np.asarray(part_masks[hand], dtype=bool),
                np.asarray(part_masks["face"], dtype=bool), image_rgb)
            if boundary is not None:
                part_masks[arm], part_masks[cuff], part_masks[hand] = boundary
                traced.add(arm)
                derived.append(cuff)

    for name, mask in part_masks.items():
        specs = _BAND_DERIVATIONS.get(str(name))
        if specs is None or name in traced:
            _merge(str(name), np.asarray(mask, dtype=bool))
            continue

        side = _side_suffix(str(name))
        remaining = np.asarray(mask, dtype=bool)

        for base, edge, ratio in specs:
            # Raised wrists and crossed elbows are not the bottom of the
            # arm box. Do not turn an arbitrary strip of elbow into a cuff.
            if base == "cuff" and side and any(k in part_masks for k in ("hand_L", "hand_R")):
                hand = part_masks.get(f"hand_{side}")
                if hand is None or not hand.any() or not remaining.any():
                    continue
                if np.median(np.nonzero(hand)[0]) < np.percentile(np.nonzero(remaining)[0], 85):
                    continue
            if base == "collar":
                band, remainder = _collar_band(remaining, part_masks, image_rgb)
            else:
                band, remainder = _edge_band(remaining, edge, ratio)
            if band is None or not band.any() or remainder is None or not remainder.any():
                continue

            if base == "collar":
                # A verified neckline takes precedence over a second
                # horizontal strip across a shoulder, lapel or cape.
                if "collar" in part_masks and np.any(part_masks["collar"]):
                    continue
                if not _is_coherent(band):
                    continue
                face = part_masks.get("face")
                if face is not None and face.any():
                    chin = np.percentile(np.where(face)[0], 95)
                    if np.median(np.where(band)[0]) < chin:
                        continue
            if base == "skirt_hem":
                halves = split_mask_sides(band, midline, min_side_ratio=0.25)
                if len(halves) == 2:
                    for half_side, half_mask in halves.items():
                        _merge(f"{base}_{half_side}", half_mask)
                        derived.append(f"{base}_{half_side}")
                    remaining = remainder
                    continue

            derived_name = f"{base}_{side}" if side else base
            _merge(derived_name, band)
            derived.append(derived_name)
            remaining = remainder

        _merge(str(name), remaining)

    return result, derived


# ---------------------------------------------------------------------------
# 部件细化：刘海分束 / 后侧发再分束 / 手臂分段 / 裙内层
#
# 这一组函数只做**几何/规则层面能可靠实现**的细化——输入是已经分好的布尔掩码，
# 不引入任何新的学习模型。四条硬约束写在最前面：
#
# 1. 每处派生都有面积阈值（命名常量 + 注释里的依据）；
# 2. 拆不出来就原样保留原层名，绝不产出空层；
# 3. 切分出来的子层互不重叠、并集等于原层（不丢一个像素，也不会「吃掉」原层）；
# 4. 派生名必须登记进 ``composer.STANDARD_LAYER_ORDER``，否则会按字母序落到
#    最上层（画在脸和衣服之上）。
# ---------------------------------------------------------------------------

#: 刘海（``hair_front`` / ``hair_bangs``）可以被拆成左右两束的源层名。
HAIR_BANGS_SOURCES: Tuple[str, ...] = ("hair_front", "hair_bangs")

#: 刘海每侧至少占刘海总像素的这个比例。依据：本机实测一张 1024 宽立绘的刘海
#: 由 13 个连通域组成，右侧主体 80.3%、左侧独立发绺 19.7%，取 15% 刚好接住
#: 后者；再小的多是抗锯齿碎点，硬切出来只会得到 1~2px 宽的假发丝。
HAIR_BANGS_SIDE_MIN_RATIO = 0.15
#: 刘海每侧的绝对下限（小画布上比例值可能只剩几个像素）。
HAIR_BANGS_SIDE_MIN_PX = 120

#: 后发侧束（``hair_back_left`` / ``hair_back_right``）可以被再分束的源层名。
HAIR_SUBSTRAND_SOURCES: Tuple[str, ...] = ("hair_back_left", "hair_back_right")

#: 侧束再分出的每一束至少占该侧面积的比例。侧束本身是一整条发绺，硬切两半会
#: 让摆动时的接缝露出来，所以要求两束都占得住（各 30%）。
HAIR_SUBSTRAND_MIN_RATIO = 0.30
#: 侧束再分束的绝对下限。
HAIR_SUBSTRAND_MIN_PX = 150
#: 单块连通域内部找「谷」的深度下限：候选列的占用 ≤ 平均占用的这个比例才算
#: 分得开。1.0 等于硬切，会把一整条平发切成两条会张开的假缝。
HAIR_SUBSTRAND_VALLEY_RATIO = 0.70

#: 可以被肘部切成上臂/小臂的层名（角色左 = ``_L``）。
ARM_SEGMENT_SOURCES: Tuple[str, ...] = ("arm_L", "arm_R")

#: 手臂低于这个高度（像素）不拆。依据：肘部要求上下两段各留出足够的可动空间，
#: 40px 已是最小可用高度的一半；再矮的手臂分出来只是两块 5px 的碎条。
ARM_SEGMENT_MIN_HEIGHT_PX = 40
#: 每一段至少占原手臂面积的比例。
ARM_SEGMENT_MIN_RATIO = 0.20
#: 每一段的绝对下限。
ARM_SEGMENT_MIN_PX = 150

#: 可以被膝盖切成大腿/小腿的层名（角色左 = ``_L``）。
LEG_SEGMENT_SOURCES: Tuple[str, ...] = ("leg_L", "leg_R")

#: 与手臂同一组阈值：大腿/小腿的可动空间需求同量级，太矮的腿分出来只是碎条。
LEG_SEGMENT_MIN_HEIGHT_PX = 40
LEG_SEGMENT_MIN_RATIO = 0.20
LEG_SEGMENT_MIN_PX = 150

#: 会被拆出 ``skirt_inner`` 的下装层名：旧管线的 ``skirt`` / ``skirt_body`` 与
#: 实际在用的 ``clothes_bottom``（19 类后端没有更细的下装名）。
SKIRT_INNER_SOURCES: Tuple[str, ...] = ("skirt", "skirt_body", "clothes_bottom")

#: 裙内层的腐蚀半径 = 主体包围盒短边的这个比例。依据：本机立绘的下装掩码是
#: **带镂空的裙形**（bbox 填充率 51%），8% 腐蚀后只剩 4.4% 像素、无法成层；
#: 4% 能在这类镂空裙形上得到约 13% 的内层核心，在 1000px 级立绘上对应一道
#: 20~40px 的内衬宽度，同时保证外轮廓仍然占主体。
SKIRT_INNER_ERODE_RATIO = 0.04
#: 内层占主体的面积下限：低于它说明腐蚀把可用面积吃光（细裙/短裙），不拆。
SKIRT_INNER_MIN_RATIO = 0.12
#: 内层占主体的面积上限：高于它说明腐蚀几乎没生效（内层≈外层，等于复制一层）。
#: 取 90%：实心裙形在 4% 腐蚀下内层约 87%，那是正常的「薄壳 + 核心」，不是复制品。
SKIRT_INNER_MAX_RATIO = 0.90

#: 派生子层自身必须保持连贯：最大连通块至少占子层自身的这个比例。
#: 与质量门的 ``LARGEST_CC_MIN``（layer_quality.py，0.60）同源——低于它的子层
#: 会被直接报成「碎片化」缺陷，等于用一次细化换来一条质量告警。源掩码本来就
#: 碎（碎发、手套反光、抗锯齿点）时，保持原层比硬拆诚实。
DERIVED_CHILD_MIN_LARGEST_RATIO = 0.60


def _is_coherent(mask: np.ndarray) -> bool:
    """子层是否够连贯（最大连通块占比 ≥ ``DERIVED_CHILD_MIN_LARGEST_RATIO``）。

    没有可用的标签库时无法度量，按「不阻断」处理（与拆分本身同一条兜底策略）。
    """
    mask = np.asarray(mask, dtype=bool)
    total = int(mask.sum())
    if total == 0:
        return False
    parts = _component_parts(mask)
    if not parts:
        return True
    return max(part[1] for part in parts) >= total * DERIVED_CHILD_MIN_LARGEST_RATIO


def _component_parts(mask: np.ndarray) -> List[Tuple[np.ndarray, int, float, int, int]]:
    """把掩码拆成连通域清单：``(component, area, centre_x, x0, x1)``。

    与 :func:`_split_by_components` 不同，这里**不丢弃小连通域**：调用方负责把
    它们归到某一侧，切分后的并集因此仍等于输入（不丢像素是硬约束）。
    没有可用的标签库时返回空列表，调用方据此放弃拆分。
    """
    mask = np.asarray(mask, dtype=bool)
    labels = _component_labels(mask)
    if labels is None:
        return []

    parts: List[Tuple[np.ndarray, int, float, int, int]] = []
    for label in range(1, int(labels.max()) + 1):
        component = labels == label
        area = int(component.sum())
        if area == 0:
            continue
        cols = np.where(component.any(axis=0))[0]
        x0, x1 = int(cols.min()), int(cols.max())
        parts.append((component, area, (x0 + x1) / 2.0, x0, x1))
    return parts


def _partition_by_midline(
    mask: np.ndarray,
    midline: float,
) -> Tuple[Dict[str, np.ndarray], int]:
    """按连通域中心把掩码分到中线两侧，返回 ``({left,right}, 连通域数)``。

    ``left`` 是**角色左**（观察者右，列号更大），与本模块 ``_L`` 的约定一致。
    连接域按整块归属，不会被中线切断——硬切断会在一块造型上留下静止时就
    看得见的直缝。
    """
    parts = _component_parts(mask)
    if not parts:
        return {}, 0
    left = np.zeros(mask.shape, dtype=bool)
    right = np.zeros(mask.shape, dtype=bool)
    for component, _area, centre, _x0, _x1 in parts:
        if centre >= midline:
            left |= component
        else:
            right |= component
    return {"left": left, "right": right}, len(parts)


def _split_strand_in_two(
    mask: np.ndarray,
    minimum: int,
) -> Optional[Tuple[np.ndarray, np.ndarray]]:
    """把一条发束分成左右两段；分不开返回 ``None``。

    优先在连通域之间的**最大横向间隙**处切（不切断任何一块）；只有一整块连通
    域时才退回列投影找谷（见 ``HAIR_SUBSTRAND_VALLEY_RATIO``）。两条路都要求
    两段面积 ≥ ``minimum``，否则宁可整条保留。
    """
    mask = np.asarray(mask, dtype=bool)
    parts = _component_parts(mask)

    if len(parts) >= 2:
        ordered = sorted(parts, key=lambda item: item[2])
        best = None
        for index in range(len(ordered) - 1):
            gap = ordered[index + 1][3] - ordered[index][4]
            if best is None or gap > best[0]:
                best = (gap, index)
        if best is None:
            return None
        cut_index = best[1]
        lo = np.zeros(mask.shape, dtype=bool)
        hi = np.zeros(mask.shape, dtype=bool)
        for index, (component, *_rest) in enumerate(ordered):
            target = lo if index <= cut_index else hi
            target |= component
        if int(lo.sum()) < minimum or int(hi.sum()) < minimum:
            return None
        return lo, hi

    if len(parts) != 1:
        return None

    columns = mask.sum(axis=0).astype(np.int64)
    x0, x1 = parts[0][3], parts[0][4]
    span = x1 - x0
    if span < 8:
        return None
    low = x0 + max(1, int(span * 0.2))
    high = x1 - max(1, int(span * 0.2))
    if high <= low:
        return None

    mean = float(columns[x0:x1 + 1].mean()) or 1.0
    for offset in np.argsort(columns[low:high + 1])[:3]:
        cut = low + int(offset)
        if int(columns[cut]) > HAIR_SUBSTRAND_VALLEY_RATIO * mean:
            continue
        lo = np.zeros(mask.shape, dtype=bool)
        hi = np.zeros(mask.shape, dtype=bool)
        lo[:, :cut] = mask[:, :cut]
        hi[:, cut:] = mask[:, cut:]
        if int(lo.sum()) >= minimum and int(hi.sum()) >= minimum:
            return lo, hi
    return None


def split_hair_bangs_strands(
    part_masks: Dict[str, np.ndarray],
) -> Tuple[Dict[str, np.ndarray], List[str]]:
    """把刘海按「连通域 + 中线列投影」拆成 ``*_left`` / ``*_right``。

    只有一块连通域、或某一侧面积低于阈值时**保留原名不拆**：刘海主体是一条
    平直发块时，硬切成左右两半只会在眨眼/摆发时张开一条没有画稿的缝。
    """
    result: Dict[str, np.ndarray] = {}
    warnings: List[str] = []
    midline: Optional[float] = None

    for name, mask in part_masks.items():
        key = str(name)
        if key not in HAIR_BANGS_SOURCES:
            result[key] = mask
            continue

        mask = np.asarray(mask, dtype=bool)
        total = int(mask.sum())
        if total == 0:
            result[key] = mask
            continue
        if midline is None:
            midline = estimate_midline(part_masks, mask.shape[1])

        sides, components = _partition_by_midline(mask, midline or 0.0)
        minimum = max(HAIR_BANGS_SIDE_MIN_PX, int(total * HAIR_BANGS_SIDE_MIN_RATIO))
        if components < 2 or len(sides) != 2:
            result[key] = mask
            continue
        if int(sides["left"].sum()) < minimum or int(sides["right"].sum()) < minimum:
            result[key] = mask
            continue
        if not (_is_coherent(sides["left"]) and _is_coherent(sides["right"])):
            # 某一侧自己就是一堆碎发：硬拆只会把「碎片化」缺陷从母层搬到子层。
            result[key] = mask
            continue

        result[f"{key}_left"] = sides["left"]
        result[f"{key}_right"] = sides["right"]
        warnings.append(
            f"{key} 拆成左右两束（左 {int(sides['left'].sum())}px / "
            f"右 {int(sides['right'].sum())}px）"
        )

    return result, warnings


def split_hair_side_strands(
    part_masks: Dict[str, np.ndarray],
) -> Tuple[Dict[str, np.ndarray], List[str]]:
    """在 ``hair_back_left/right`` 内部再拆出一束（``*_inner`` / ``*_outer``）。

    命名策略：**较大的一束保留原名**。原因是绑定层的 ``HairSideSwing_L/R``
    只精确匹配 ``hair_back_left`` / ``hair_back_right``，两束都改名会让现有侧摆
    链失去全部目标；多出来的一束按位置叫 ``_inner`` / ``_outer``，等变形器支持
    多目标后再接进来。
    """
    result: Dict[str, np.ndarray] = {}
    warnings: List[str] = []
    midline: Optional[float] = None

    for name, mask in part_masks.items():
        key = str(name)
        if key not in HAIR_SUBSTRAND_SOURCES:
            result[key] = mask
            continue

        mask = np.asarray(mask, dtype=bool)
        total = int(mask.sum())
        if total == 0:
            result[key] = mask
            continue
        minimum = max(HAIR_SUBSTRAND_MIN_PX, int(total * HAIR_SUBSTRAND_MIN_RATIO))
        two = _split_strand_in_two(mask, minimum)
        if two is None:
            result[key] = mask
            continue

        first, second = two
        if int(first.sum()) >= int(second.sum()):
            main, extra = first, second
        else:
            main, extra = second, first
        if not (_is_coherent(main) and _is_coherent(extra)):
            result[key] = mask
            continue

        if midline is None:
            midline = estimate_midline(part_masks, mask.shape[1])
        centre_main = _bbox_center_x(main)
        centre_extra = _bbox_center_x(extra)
        if centre_main is None or centre_extra is None:
            result[key] = mask
            continue
        suffix = "inner" if abs(centre_extra - midline) < abs(centre_main - midline) else "outer"

        result[key] = main
        result[f"{key}_{suffix}"] = extra
        warnings.append(
            f"{key} 再分出一束 {key}_{suffix}（{int(extra.sum())}px）")

    return result, warnings


def _split_at_midheight(
    mask: np.ndarray,
    min_height_px: int,
    min_ratio: float,
    min_px: int,
    *, knee: bool = False, image_rgb: Optional[np.ndarray] = None,
) -> Optional[Tuple[np.ndarray, np.ndarray]]:
    """按高度中点把一条肢体切成上下两段；不满足可动条件时返回 ``None``。

    手臂与腿共用同一条判据：太矮、某段过小、或有碎块（不连贯）都不拆，
    原层原样保留 —— 硬切出来的两段会在变形时露缝。
    """
    mask = np.asarray(mask, dtype=bool)
    rows = np.where(mask.any(axis=1))[0]
    if rows.size == 0:
        return None
    top, bottom = int(rows.min()), int(rows.max())
    height = bottom - top + 1
    if height < min_height_px:
        return None

    total = int(mask.sum())
    minimum = max(min_px, int(total * min_ratio))
    cut = _knee_cut(mask, top, height, image_rgb) if knee else top + height // 2
    upper = np.zeros(mask.shape, dtype=bool)
    lower = np.zeros(mask.shape, dtype=bool)
    upper[top:cut, :] = mask[top:cut, :]
    lower[cut:bottom + 1, :] = mask[cut:bottom + 1, :]
    if int(upper.sum()) < minimum or int(lower.sum()) < minimum:
        return None
    if not (_is_coherent(upper) and _is_coherent(lower)):
        # 掩码本身碎（手套/袖口反光被算进来）时不拆：两段都会带上碎片。
        return None
    return upper, lower


def _clear_elbow_shifts(image, source, cut, height):
    """Avoid copying a high-contrast crease into both halves of a joint."""
    if image is None or image.ndim != 3 or image.shape[:2] != source.shape:
        return
    from core.segment_engine.joint_seam import elbow_pivot

    for shift in (0, .035, .04, .045, .05, -.035, -.04, -.045, -.05):
        row = int(round(cut + height * shift))
        joint = elbow_pivot(source, row)
        if not joint:
            continue
        (cx, cy), width = joint
        if width < 20:
            continue
        radius = round(width * .41)
        x0, y0 = max(0, int(cx)-radius), max(0, int(cy)-radius)
        roi = np.s_[y0:int(cy)+radius+1, x0:int(cx)+radius+1]
        y, x = np.ogrid[:source[roi].shape[0], :source[roi].shape[1]]
        disk = (x+x0-cx)**2 + (y+y0-cy)**2 <= radius**2
        if not source[roi][disk].all():
            if shift == 0:
                return
            continue
        pixels = image[roi][disk, :3].astype(float)
        deviation = np.max(np.abs(pixels - np.median(pixels, axis=0)), axis=1)
        if shift == 0 and (deviation > 45).sum() < 4:
            return
        if shift and deviation.max() <= 30:
            yield shift


def split_limb_segments(
    part_masks: Dict[str, np.ndarray],
    joint_records: Optional[Dict[str, Dict]] = None,
    image_rgb: Optional[np.ndarray] = None,
) -> Tuple[Dict[str, np.ndarray], List[str]]:
    """把 ``arm_L`` / ``arm_R`` 在肘部拆成上臂与小臂。

    若 ``clothes_top`` 盖住上臂肩头（如短袖），裸露手臂的 ``top`` 其实是袖口
    而非肩关节 —— 继续按裸露高度 50% 硬切会把肘关节下移到前臂中段，形成
    「肘部僵直、前臂中段弯折」的多余假关节。此时按上衣肩线
    （``ct_top + 0.22 * ct_h``）到腕底的 ``0.46`` 比例估计真实肘点，并校验两段
    连贯与最小面积，不满足时回退到旧中点切法。
    """
    # 局部导入避免 part_split ↔ segment_engine 包初始化之间的循环依赖。
    from core.segment_engine.joint_seam import elbow_pivot, plan_elbow_overlap

    result: Dict[str, np.ndarray] = {}
    warnings: List[str] = []

    shirt_top: Optional[int] = None
    shirt_h = 0
    ct_raw = part_masks.get("clothes_top")
    if ct_raw is not None:
        ct_rows = np.flatnonzero(np.asarray(ct_raw, dtype=bool).any(axis=1))
        if ct_rows.size > 0:
            shirt_top = int(ct_rows.min())
            shirt_h = max(1, int(ct_rows.max()) - shirt_top + 1)

    for name, mask in part_masks.items():
        key = str(name)
        if key not in ARM_SEGMENT_SOURCES:
            result[key] = mask
            continue

        split = _split_at_midheight(
            mask, ARM_SEGMENT_MIN_HEIGHT_PX, ARM_SEGMENT_MIN_RATIO,
            ARM_SEGMENT_MIN_PX)
        if split is None:
            result[key] = mask
            continue

        upper, lower = split
        source = np.asarray(mask, dtype=bool)
        rows = np.flatnonzero(source.any(axis=1))
        if rows.size == 0:  # 理论上已由 _split_at_midheight 排除，保留防御。
            result[key] = mask
            continue
        top, bottom = int(rows.min()), int(rows.max())
        exposed_h = bottom - top + 1
        cut_y = top + exposed_h // 2

        if shirt_top is not None and shirt_top < top - int(round(0.08 * shirt_h)):
            shoulder_y = shirt_top + 0.22 * shirt_h
            elbow_est = int(round(shoulder_y + 0.46 * (bottom - shoulder_y)))
            min_cut = top + max(18, int(round(exposed_h * 0.22)))
            elbow_est = max(min_cut, min(cut_y, elbow_est))
            if elbow_est != cut_y:
                cand_u = np.zeros(source.shape, dtype=bool)
                cand_l = np.zeros(source.shape, dtype=bool)
                cand_u[top:elbow_est, :] = source[top:elbow_est, :]
                cand_l[elbow_est:bottom + 1, :] = source[elbow_est:bottom + 1, :]
                minimum = max(ARM_SEGMENT_MIN_PX, int(int(source.sum()) * ARM_SEGMENT_MIN_RATIO))
                if (
                    int(cand_u.sum()) >= minimum
                    and int(cand_l.sum()) >= minimum
                    and _is_coherent(cand_u)
                    and _is_coherent(cand_l)
                ):
                    upper, lower, cut_y = cand_u, cand_l, elbow_est

        pivot_info = elbow_pivot(source, cut_y)
        if pivot_info is None:
            # 没有合法肘点就不产生子层或关节记录，原始整臂继续走肩臂绑定。
            result[key] = mask
            continue

        pivot, contact_width = pivot_info
        # A rounded proximal cap overlaps the elbow even when a wide
        # sleeve rolls. Only copy pixels within the original arm silhouette.
        from core.segment_engine.joint_seam import evaluate_elbow
        record = None
        if contact_width >= 20:
            # Search on the limb crop, then verify on the original canvas.
            rows, cols = np.where(source)
            y0, y1 = max(0,int(rows.min())-4), int(rows.max())+5
            x0, x1 = max(0,int(cols.min())-4), int(cols.max())+5
            roi = np.s_[y0:y1,x0:x1]
            limb = source[roi]
            y,x = np.ogrid[y0:y0+limb.shape[0], x0:x0+limb.shape[1]]
            preferred = tuple(_clear_elbow_shifts(image_rgb, source, cut_y, exposed_h))
            shifts = (*preferred, 0, -.05, .05, -.1, .1, -.15, .15, .19, -.19)
            for index, shift in enumerate(shifts):
                alt = int(round(cut_y+exposed_h*shift))
                joint = elbow_pivot(source,alt)
                if not joint:
                    continue
                center, width = joint
                dist = (x-center[0])**2 + (y-center[1])**2
                # Prefer a common circular end on both bones. A flat upper
                # extension exposes its corners when the forearm rotates.
                # Retain the previous shapes for irregular silhouettes.
                limit = max(1, int(.21 * exposed_h))
                radii = dict.fromkeys(round(width * f) for f in (.48, .45, .42))
                shapes = [(r, r, True) for r in radii if 0 < r <= limit]
                shapes.extend((int(width*f), min(int(reach*width), limit), False)
                              for f, reach in ((.24,.28),(.21,.22),(.16,.32),(.3,.35),(.17,.15)))
                for radius, overlap, rounded in shapes:
                    if index < len(preferred) and not rounded:
                        continue
                    candidate = limb & ((y>=alt) | (dist <= radius**2))
                    if rounded:
                        extended = limb & ((y < alt) | (dist <= radius**2))
                    else:
                        extended = limb & (y < alt + overlap)
                    local = (center[0]-x0,center[1]-y0)
                    trial = evaluate_elbow(key, extended, candidate, local, limb, overlap_px=overlap)
                    if trial["status"] != "passed":
                        continue
                    au, al = np.zeros_like(source), np.zeros_like(source)
                    au[roi], al[roi] = extended, candidate
                    if not (_is_coherent(au) and _is_coherent(al)):
                        continue
                    check = evaluate_elbow(key,au,al,center,source,overlap_px=overlap)
                    if check["status"] == "passed":
                        upper,lower,record,cut_y = au,al,check,alt
                        break
                if record is not None:
                    break
        if record is None:
            upper, lower, record = plan_elbow_overlap(
                key, source, upper, lower, cut_y,
                pivot=pivot, contact_width=contact_width,
            )
        # Wide sleeves can put the nominal pivot on a flare. Try nearby
        # coherent sections, retaining the same seven-angle seam criteria.
        if record["status"] != "passed" and contact_width >= 20:
            for shift in (-.10, .08, -.16, .14, -.05, .045, .065, .095, .115, -.125, -.185):
                alt = int(round(cut_y + shift * exposed_h))
                joint = elbow_pivot(source, alt)
                if not joint:
                    continue
                au, al = source.copy(), source.copy()
                au[alt:] = False
                al[:alt] = False
                minimum = max(ARM_SEGMENT_MIN_PX, int(source.sum()*ARM_SEGMENT_MIN_RATIO))
                if min(au.sum(), al.sum()) < minimum or not (_is_coherent(au) and _is_coherent(al)):
                    continue
                au, al, check = plan_elbow_overlap(key, source, au, al, alt, pivot=joint[0], contact_width=joint[1])
                if check["status"] == "passed":
                    upper, lower, record, cut_y = au, al, check, alt
                    break
        side = key.rsplit("_", 1)[-1]
        hand = part_masks.get(f"hand_{side}")
        if hand is not None and image_rgb is not None:
            from core.segment_engine.folded_arm import partition_folded_arm, evaluate_folded_elbow
            from core.segment_engine.crossed_joints import folded_foreground
            foreground = folded_foreground(part_masks, side, lower)
            folded = partition_folded_arm(source, hand, image_rgb, foreground=foreground)
            if folded is None and foreground is not lower:
                folded = partition_folded_arm(source, hand, image_rgb, foreground=lower)
            if folded is not None:
                upper, lower, material = folded
                # Do not retain the initial straight-arm seam's success after
                # changing ownership. The raised forearm starts at its wrist.
                record = evaluate_folded_elbow(key, upper, lower, source, material)
                warnings.append(
                    f"{key} 根据腕部接触和袖面边缘拆分折臂，"
                    f"接触宽度 {material['wrist_contact_width']}px，需复核遮挡区")
        result[f"arm_upper_{side}"] = upper
        result[f"arm_lower_{side}"] = lower
        if joint_records is not None:
            joint_records[key] = record
        warnings.append(
            f"{key} 按肘部拆成 arm_upper_{side} / arm_lower_{side}"
            f"（{int(upper.sum())}px / {int(lower.sum())}px，"
            f"接缝 {record['status']}，overlap={record['overlap_px']}px）")

    return result, warnings


def _knee_cut(mask, top, height, image_rgb=None):
    """Prefer a persistent waist between thigh and calf near mid-height."""
    fallback = top + height // 2
    if height < 60:
        return fallback
    widths = np.count_nonzero(mask[top:top + height], axis=1)
    radius = max(2, round(.02 * height))
    window = 2 * radius + 1
    smooth = np.convolve(widths, np.ones(window) / window, mode="same")
    lo, hi = round(.40 * height), round(.60 * height)
    index = lo + int(np.argmin(smooth[lo:hi]))
    # Centre a broad minimum instead of picking its first noisy row.
    valley = np.flatnonzero(smooth[lo:hi] <= smooth[index] + .6) + lo
    if np.ptp(valley) > height * .10:
        return fallback
    index = int(np.median(valley))
    span = round(.12 * height)
    width = smooth[index]
    if width < 5 or width > height * .35:
        return fallback
    if min(smooth[index-span], smooth[index+span]) < width * 1.06:
        return fallback
    if np.min(widths[index-span:index+span+1]) < width * .85:
        return fallback
    # Avoid dividing the painted kneecap. Look for a persistent return to
    # lighter skin in the centre of the limb, away from the ink contour.
    row = top + index
    if image_rgb is None or image_rgb.shape[:2] != mask.shape or image_rgb.ndim != 3:
        return fallback
    end = min(row + round(.65 * width), top + hi)
    centres = []
    for y in range(row, end):
        cols = np.flatnonzero(mask[y])
        # Ignore isolated narrow fragments beside the leg.
        if cols.size:
            cols = max(np.split(cols, np.flatnonzero(np.diff(cols) > 1) + 1), key=len)
        if cols.size < width * .85:
            return fallback
        core = cols[cols.size // 3: 2 * cols.size // 3]
        centres.append(np.median(image_rgb[y, core, :3], axis=0))
    if len(centres) < 6:
        return fallback
    level = np.mean(centres, axis=1)
    step = int(np.argmax(np.diff(level))) + 1
    if (step >= 2 and step + 3 <= len(level)
            and level[step:].min() - np.median(level[:step]) > 14
            and level[step] - level[step-1] > 6):
        return row + step + 1
    return fallback


def split_leg_segments(
    part_masks: Dict[str, np.ndarray],
    image_rgb: Optional[np.ndarray] = None,
) -> Tuple[Dict[str, np.ndarray], List[str]]:
    """把 ``leg_L`` / ``leg_R`` 在膝盖（轮廓收窄处，缺少证据时取高度中点）拆成大腿/小腿。

    与手臂同理：膝部是大腿/小腿两级动作的分界。腿太矮或两段过小时不拆，
    原层原样保留（缺段会在 manifest 里按 limb chain 报未齐全）。
    """
    result: Dict[str, np.ndarray] = {}
    warnings: List[str] = []

    for name, mask in part_masks.items():
        key = str(name)
        if key not in LEG_SEGMENT_SOURCES:
            result[key] = mask
            continue

        split = _split_at_midheight(
            mask, LEG_SEGMENT_MIN_HEIGHT_PX, LEG_SEGMENT_MIN_RATIO,
            LEG_SEGMENT_MIN_PX, knee=True, image_rgb=image_rgb)
        if split is None:
            result[key] = mask
            continue

        upper, lower = split
        side = key.rsplit("_", 1)[-1]
        result[f"thigh_{side}"] = upper
        result[f"calf_{side}"] = lower
        warnings.append(
            f"{key} 按膝盖拆成 thigh_{side} / calf_{side}"
            f"（{int(upper.sum())}px / {int(lower.sum())}px）")

    return result, warnings


def _erode_mask(mask: np.ndarray, radius: int) -> np.ndarray:
    """二值腐蚀 ``radius`` 像素（cv2 椭圆核；无 cv2 时按 4 邻域迭代）。"""
    mask = np.asarray(mask, dtype=bool)
    radius = max(1, int(radius))
    try:
        import cv2  # type: ignore

        size = radius * 2 + 1
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (size, size))
        return cv2.erode(mask.astype(np.uint8), kernel).astype(bool)
    except Exception:
        out = mask.copy()
        for _ in range(radius):
            nxt = out.copy()
            nxt[1:, :] &= out[:-1, :]
            nxt[:-1, :] &= out[1:, :]
            nxt[:, 1:] &= out[:, :-1]
            nxt[:, :-1] &= out[:, 1:]
            out = nxt
        return out


def split_skirt_inner(
    part_masks: Dict[str, np.ndarray],
) -> Tuple[Dict[str, np.ndarray], List[str]]:
    """按内外轮廓把下装拆出 ``skirt_inner``（内层）。

    内层 = 主体腐蚀后的核心，外轮廓 = 主体减去内层。两者**不重叠、并集等于
    原层**，所以静止画面逐像素不变，只是多了一层可以在摆裙时单独驱动的内衬。
    腐蚀把整块吃光、或内层碎成多块时保留原层（宁可不拆，也不交半层）。
    """
    result: Dict[str, np.ndarray] = {}
    warnings: List[str] = []

    for name, mask in part_masks.items():
        key = str(name)
        if key not in SKIRT_INNER_SOURCES:
            result[key] = mask
            continue

        mask = np.asarray(mask, dtype=bool)
        total = int(mask.sum())
        if total == 0:
            result[key] = mask
            continue

        rows = np.where(mask.any(axis=1))[0]
        cols = np.where(mask.any(axis=0))[0]
        if rows.size == 0 or cols.size == 0:
            result[key] = mask
            continue
        short = min(int(rows.max() - rows.min() + 1), int(cols.max() - cols.min() + 1))
        radius = max(2, int(round(short * SKIRT_INNER_ERODE_RATIO)))

        eroded = _erode_mask(mask, radius)
        # 只把腐蚀后**最大的一块**当内层：剩下的零碎小岛留在外轮廓里，并集
        # 仍然等于原层；内层因此不会碎成多块，被质量门的「碎片化」判定报缺陷。
        parts = _component_parts(eroded)
        if not parts:
            result[key] = mask
            continue
        inner = max(parts, key=lambda part: part[1])[0]
        area = int(inner.sum())
        if area < max(1, int(total * SKIRT_INNER_MIN_RATIO)):
            result[key] = mask
            continue
        if area > int(total * SKIRT_INNER_MAX_RATIO):
            result[key] = mask
            continue

        outer = mask & ~inner
        if not outer.any():
            result[key] = mask
            continue

        result[key] = outer
        if "skirt_inner" in result:
            result["skirt_inner"] = result["skirt_inner"] | inner
        else:
            result["skirt_inner"] = inner
        warnings.append(
            f"{key} 按内外轮廓拆出 skirt_inner（内层 {area}px / 外轮廓 "
            f"{int(outer.sum())}px）")

    return result, warnings


def refine_part_masks(
    part_masks: Dict[str, np.ndarray],
    image_rgb: Optional[np.ndarray] = None,
    joint_records: Optional[Dict[str, Dict]] = None,
    detail: str = "high",
) -> Tuple[Dict[str, np.ndarray], List[str]]:
    """对已分好的部件做几何细化：刘海分束 / 后侧发再分束 / 手臂分段 / 裙内层。

    必须在 ``split_hair_parts`` 与 ``split_garment_details`` **之后**调用：
    前者的前后发与侧束、后者的裙摆与腰带都已经切好，这里的阈值才是在真实
    剩余面积上判断的（否则会被即将切走的裙摆/袖口撑大）。

    传入 ``image_rgb`` 时还会做 P1 眼/口细节拆分（瞳孔/高光/睫毛、牙齿/舌头/
    上下唇）；不传时行为与原来完全一致，便于旧调用方与单测零改动。
    """
    result, warnings = dict(part_masks), []
    if detail == "high":
        result, warnings = split_hair_bangs_strands(result)
        result, more = split_hair_side_strands(result)
        warnings.extend(more)
    result, more = split_limb_segments(result, joint_records=joint_records, image_rgb=image_rgb)
    warnings.extend(more)
    result, more = split_leg_segments(result, image_rgb=image_rgb)
    warnings.extend(more)
    if detail == "high":
        result, more = split_skirt_inner(result)
        warnings.extend(more)
    if image_rgb is not None and detail == "high":
        result, more = split_eye_details(result, image_rgb)
        warnings.extend(more)
        result, more = split_mouth_details(result, image_rgb)
        warnings.extend(more)
    return result, warnings


def is_sided_name(name: str) -> bool:
    return _side_suffix(name) is not None


def sided_bases(names: Iterable[str]) -> List[str]:
    bases: List[str] = []
    for name in names:
        lowered = str(name).lower()
        for suffix in ("_left", "_right", "_l", "_r"):
            if lowered.endswith(suffix):
                bases.append(lowered[: -len(suffix)])
                break
    return bases


# ─────────────────── P1 眼部 / 口部细节拆分 ───────────────────
#
# 原则：只从**已归本层所有**的掩码里按像素证据再分，绝不跨层搬像素
# （越界拆分会破坏 INV-3 的拆分守恒）。证据不足时保留整块并写出机器码，
# 由 manifest 标成 split_limited / manual_required，而不是猜着拆。

#: 眼部细节的证据阈值。
EYE_DETAIL_MIN_AREA = 40
EYE_DETAIL_MIN_CONTRAST = 25.0
HIGHLIGHT_MIN_LUMA = 235.0
HIGHLIGHT_MIN_GAP = 55.0
HIGHLIGHT_RATIO_RANGE = (0.002, 0.15)
PUPIL_RATIO_RANGE = (0.08, 0.60)
LASH_MIN_SIDE_RATIO = 0.15

#: 口部细节的证据阈值。闭口线高度不足时整块保留。
MOUTH_DETAIL_MIN_HEIGHT = 10
TEETH_MIN_LUMA = 195.0
TEETH_MAX_SATURATION = 32.0
TEETH_RATIO_RANGE = (0.01, 0.50)
TONGUE_RED_MARGIN = 18.0
TONGUE_RATIO_RANGE = (0.01, 0.40)


def _luminance(rgb: np.ndarray) -> np.ndarray:
    return (0.299 * rgb[..., 0] + 0.587 * rgb[..., 1]
            + 0.114 * rgb[..., 2]).astype(np.float32)


def _saturation(rgb: np.ndarray) -> np.ndarray:
    arr = rgb[..., :3].astype(np.float32)
    return (arr.max(axis=-1) - arr.min(axis=-1)).astype(np.float32)


def _otsu_threshold(values: np.ndarray) -> Optional[float]:
    """对一组亮度值做 Otsu 二分，返回阈值；全部同值时返回 ``None``。

    为什么不用 p20/p80 的中点：瞳孔/高光在整块虹膜里往往只占几个百分点，
    分位数会双双落在背景簇上（实测 9% 的瞳芯让 p20==p80），阈值于是退化成
    「整块都算瞳孔」。Otsu 最大化类间方差，对小簇同样成立。
    """
    arr = np.asarray(values, dtype=np.float64).ravel()
    if arr.size < 2:
        return None
    lo, hi = float(arr.min()), float(arr.max())
    if hi - lo < 1.0:
        return None
    hist, edges = np.histogram(arr, bins=64, range=(lo, hi))
    hist = hist.astype(np.float64)
    total = hist.sum()
    if total <= 0:
        return None
    p = hist / total
    omega = np.cumsum(p)
    centres = (edges[:-1] + edges[1:]) / 2.0
    mu = np.cumsum(p * centres)
    mu_t = mu[-1]
    denom = omega * (1.0 - omega)
    with np.errstate(divide="ignore", invalid="ignore"):
        sigma_b = np.where(denom > 1e-12, (mu_t * omega - mu) ** 2 / denom, 0.0)
    idx = int(np.argmax(sigma_b))
    return float(centres[idx])


def split_eye_details(
    part_masks: Dict[str, np.ndarray],
    image_rgb: np.ndarray,
) -> Tuple[Dict[str, np.ndarray], List[str]]:
    """在虹膜内拆瞳孔/高光，在睫毛内拆上下睫毛。

    * 瞳孔：虹膜区域亮度较低的簇（占比须在合理区间，否则判为证据不足）；
    * 高光：虹膜内接近镜面的极小亮簇；
    * 上下睫毛：只对**已存在的** eyelash 掩码按眼睛中心线上下分区。

    任何一步证据不足都保留母层，并写 ``SplitNote`` 说明原因。
    """
    result: Dict[str, np.ndarray] = dict(part_masks)
    warnings: List[str] = []
    rgb = np.asarray(image_rgb)
    if rgb.ndim != 3 or rgb.shape[2] < 3:
        return result, warnings

    lum = _luminance(rgb)

    for side in ("L", "R"):
        iris_key = next((k for k in result
                         if k.rsplit("_", 1)[0] in ("irides", "eye_iris")
                         and _side_suffix(k) == side), None)
        if iris_key is None:
            continue
        # Respect independently authored eye pieces instead of replacing
        # the original pupil or specular highlight with a thresholded one.
        if any(f"{key}_{side}" in result for key in ("eye_pupil", "eye_highlight")):
            continue
        iris = np.asarray(result[iris_key], dtype=bool)
        area = int(iris.sum())
        if area < EYE_DETAIL_MIN_AREA:
            warnings.append(SplitNote(
                f"{iris_key} 面积 {area}px 不足以拆瞳孔/高光",
                "eye_detail_low_evidence", iris_key))
            continue

        values = lum[iris]
        low = float(np.percentile(values, 2))
        high = float(np.percentile(values, 98))
        if high - low < EYE_DETAIL_MIN_CONTRAST:
            warnings.append(SplitNote(
                f"{iris_key} 虹膜明暗差 {high - low:.0f} 不足，未拆瞳孔/高光",
                "eye_detail_low_evidence", iris_key))
            continue

        lum_iris = float(values.mean())
        # 高光：接近镜面的小亮簇
        highlight = iris & (lum >= HIGHLIGHT_MIN_LUMA)
        hr = float(highlight.sum()) / area
        has_highlight = (
            HIGHLIGHT_RATIO_RANGE[0] <= hr <= HIGHLIGHT_RATIO_RANGE[1]
            and float(values.max()) - lum_iris >= HIGHLIGHT_MIN_GAP
        )
        if not has_highlight:
            highlight = np.zeros_like(iris)

        base = iris & ~highlight
        base_area = int(base.sum())
        # 瞳孔：剩余虹膜用 Otsu 二分（小簇也成立，不依赖分位点）
        if base_area >= EYE_DETAIL_MIN_AREA:
            thr = _otsu_threshold(lum[base])
            if thr is None:
                warnings.append(SplitNote(
                    f"{iris_key} 虹膜亮度单一，未拆瞳孔",
                    "eye_detail_low_evidence", iris_key))
                continue
            pupil = base & (lum <= thr)
            # A peripheral dark arc is often the iris rim. If Otsu includes
            # it, retry with the darkest central connected component.
            ys,xs=np.where(iris)
            rx,ry=max(1,np.ptp(xs)/2),max(1,np.ptp(ys)/2)
            cy,cx=np.median(ys),np.median(xs)
            if rx>=4 and ry>=3 and max(rx/ry,ry/rx)<2.3:
                yy,xx=np.ogrid[:iris.shape[0],:iris.shape[1]]
                central=((xx-cx)/rx)**2+((yy-cy)/ry)**2 < .62
                inner=base & central & (lum<=min(thr,float(np.percentile(lum[base],28))))
                choices=[p for p in _component_parts(inner) if p[1]>=.08*base_area]
                if choices:
                    best=max(choices,key=lambda p:p[1])[0]
                    if _is_coherent(base & ~best):
                        pupil=best
            pr = float(pupil.sum()) / max(1, base_area)
            if PUPIL_RATIO_RANGE[0] <= pr <= PUPIL_RATIO_RANGE[1]:
                result.pop(iris_key, None)
                result[f"eye_pupil_{side}"] = pupil
                # 虹膜余量沿用原键名，避免打断下游的 irides_* 绑定。
                result[iris_key] = base & ~pupil
                if has_highlight:
                    result[f"eye_highlight_{side}"] = highlight
            else:
                warnings.append(SplitNote(
                    f"{iris_key} 瞳孔占比 {pr:.0%} 异常，保留整块虹膜",
                    "eye_detail_low_evidence", iris_key))

    # 上下睫毛：只在已有 eyelash 掩码上按眼睛中心线分区
    for side in ("L", "R"):
        lash_key = next((k for k in result
                         if k.rsplit("_", 1)[0] == "eyelash"
                         and _side_suffix(k) == side), None)
        lash = result.get(lash_key)
        if lash is None:
            continue
        lash = np.asarray(lash, dtype=bool)
        total = int(lash.sum())
        if total == 0:
            continue
        rows = np.where(lash.any(axis=1))[0]
        top, bottom = int(rows.min()), int(rows.max())
        if bottom - top < 3:
            warnings.append(SplitNote(
                f"{lash_key} 只有 {bottom - top + 1}px 高，无法分上下睫毛",
                "lash_not_separable", lash_key))
            continue
        cut = (top + bottom) // 2
        upper = lash.copy()
        upper[cut:, :] = False
        lower = lash.copy()
        lower[:cut, :] = False
        if (int(upper.sum()) < total * LASH_MIN_SIDE_RATIO
                or int(lower.sum()) < total * LASH_MIN_SIDE_RATIO):
            warnings.append(SplitNote(
                f"{lash_key} 上下比例失衡，未拆上下睫毛",
                "lash_not_separable", lash_key))
            continue
        result.pop(lash_key, None)
        result[f"eyelash_upper_{side}"] = upper
        result[f"eyelash_lower_{side}"] = lower

    return result, warnings


def split_mouth_details(
    part_masks: Dict[str, np.ndarray],
    image_rgb: np.ndarray,
) -> Tuple[Dict[str, np.ndarray], List[str]]:
    """把嘴部分成牙齿 / 舌头 / 上下唇。

    只有**张口证据**（嘴部高度足够且能分出牙齿或舌头）才拆；闭口线一律整块
    保留并写 ``mouth_closed_line``，绝不把一条唇线拆成上下两片假嘴唇。
    """
    result: Dict[str, np.ndarray] = dict(part_masks)
    warnings: List[str] = []
    mouth = result.get("mouth")
    if mouth is None:
        return result, warnings
    mouth = np.asarray(mouth, dtype=bool)
    total = int(mouth.sum())
    if total == 0:
        return result, warnings

    rgb = np.asarray(image_rgb)
    rows = np.where(mouth.any(axis=1))[0]
    height = int(rows.max() - rows.min() + 1) if rows.size else 0
    if height < MOUTH_DETAIL_MIN_HEIGHT:
        warnings.append(SplitNote(
            f"mouth 高度 {height}px（疑似闭口线），未拆唇/齿/舌",
            "mouth_closed_line", "mouth"))
        return result, warnings

    lum = _luminance(rgb)
    sat = _saturation(rgb)

    teeth = mouth & (lum >= TEETH_MIN_LUMA) & (sat <= TEETH_MAX_SATURATION)
    tr = float(teeth.sum()) / total
    has_teeth = TEETH_RATIO_RANGE[0] <= tr <= TEETH_RATIO_RANGE[1]

    red = ((rgb[..., 0].astype(np.float32) - rgb[..., 1].astype(np.float32) > TONGUE_RED_MARGIN)
           & (rgb[..., 0].astype(np.float32) - rgb[..., 2].astype(np.float32) > TONGUE_RED_MARGIN)
           & (lum < TEETH_MIN_LUMA))
    tongue = mouth & red
    if has_teeth:
        tongue = tongue & ~teeth
    gr = float(tongue.sum()) / total
    has_tongue = TONGUE_RATIO_RANGE[0] <= gr <= TONGUE_RATIO_RANGE[1]

    if not has_teeth and not has_tongue:
        warnings.append(SplitNote(
            "mouth 未找到牙齿/舌头证据，未拆口部细节",
            "mouth_detail_low_evidence", "mouth"))
        return result, warnings

    base = mouth.copy()
    if has_teeth:
        base &= ~teeth
    if has_tongue:
        base &= ~tongue
    if not base.any():
        warnings.append(SplitNote(
            "mouth 扣除牙齿/舌头后没有剩余唇部像素，保留整块",
            "mouth_detail_low_evidence", "mouth"))
        return result, warnings

    base_rows = np.where(base.any(axis=1))[0]
    cut = (int(base_rows.min()) + int(base_rows.max())) // 2
    upper = base.copy()
    upper[cut:, :] = False
    lower = base.copy()
    lower[:cut, :] = False

    result.pop("mouth", None)
    if has_teeth:
        result["teeth"] = teeth
    if has_tongue:
        result["tongue"] = tongue
    if upper.any():
        result["lip_upper"] = upper
    if lower.any():
        result["lip_lower"] = lower
    return result, warnings
