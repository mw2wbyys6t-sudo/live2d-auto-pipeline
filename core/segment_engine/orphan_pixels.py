#!/usr/bin/env python3
"""Pygmalion Studio - 剩余像素归属（orphan pixel assignment）。

分割掩码沿抗锯齿边对不齐时，源图里可见、却没有任何一层认领的像素（孤儿像素）
会成为层与层之间的洞：静止合成透出背景，图层一移动就露底。本模块把每块孤儿
像素归给最合理的宿主层：

=================  =====================================================
规则               判据与去向
=================  =====================================================
``dust``           < 16px 的碎屑：逐像素并入 6px 内最近的层
``bg_residue``     不透明且颜色接近背景的块（抠图残留）：不并入，进复核清单
``feather``        半透明羽化边：逐像素并入 6px 内最近的层，超距归多数宿主
``thin``           细而不透明的描边/缝线：整块并入多数宿主
``merged``         较厚的实心块：只交给接触它且颜色相容（比例 >= 0.8）的层，
                   逐像素按距离及边缘色差分配
``review``         其余：不并入，进复核清单
=================  =====================================================

并入的像素此前不属于任何层，层与层之间不会因此产生新的重叠，宿主层原有像素
一个不动。守卫不通过或任何一步出错都原样返回输入（不改动掩码）。
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from core.logger import get_logger

log = get_logger("segment.orphan")

#: 源图可见判定：alpha 超过它才算画了东西。
ALPHA_MIN = 8
#: 「细块」判据：块内厚度（到块外缘的距离）中位数不超过该值。
THIN_MED = 1.5
#: 「最近层」的最大距离；逐像素归属只在这个范围内进行。
MAX_D = 6.0
#: 半透明块 / 不透明块的 alpha 中位数门限。
FEATHER_MED = 128
OPAQUE_MED = 200
#: 块内像素与宿主层环内颜色的 RGB 距离上限、该层可接收块内像素所需的相容比例。
COLOR_TOL = 48.0
MERGE_FRAC = 0.8
#: 「与层接触」：距该层不超过 CONTACT_D 的块内像素数达到 CONTACT_MIN。
CONTACT_D = 3.0
CONTACT_MIN = 8
#: 「背景残留」：块平均色与背景色的距离上限。
BG_TOL = 12.0
MIN_BLOB = 16
#: 背景色至少需要这么多全透明像素来估计，否则视为「背景未抠除」。
MIN_BG_PX = 64
#: 孤儿像素占可见像素的比例超过它，说明分割整体失效，不做归属。
MAX_ORPHAN_RATIO = 0.20
#: 复核清单每类最多写多少块（按像素数降序）。
MAX_REVIEW_ENTRIES = 40


def _alpha_owner(mask: np.ndarray) -> np.ndarray:
    """该层导出后 alpha > 0 的像素（布尔掩码原样，浮点软掩码按取整后判定）。"""
    array = np.asarray(mask)
    if array.dtype.kind != "f":
        return array.astype(bool)
    scale = 255.0 if array.size and float(np.nanmax(array)) <= 1.0 else 1.0
    return np.rint(array.astype(np.float64) * scale) >= 1


def _assign(
    orphan: np.ndarray,
    masks: List[np.ndarray],
    names: List[str],
    rgb: np.ndarray,
    alpha: np.ndarray,
    cv2: Any,
) -> Tuple[List[np.ndarray], Dict[str, Any]]:
    """逐块判定孤儿像素的宿主层，返回每层新增的像素掩码与统计。"""
    h, w = orphan.shape
    ys, xs = np.nonzero(orphan)
    count = len(ys)
    n_comp, labels, stats, _ = cv2.connectedComponentsWithStats(
        orphan.astype(np.uint8), 8)
    comp = labels[ys, xs]
    px_rgb = rgb[ys, xs]
    px_alpha = alpha[ys, xs]
    thickness = cv2.distanceTransform(
        orphan.astype(np.uint8), cv2.DIST_L2, 5)[ys, xs]
    bg_pixels = rgb[alpha == 0]
    bg = (np.median(bg_pixels, axis=0) if len(bg_pixels) >= MIN_BG_PX else None)

    # 候选层 = 孤儿区 6px 膨胀带内出现的层；层序由后到前，平局取靠后的层。
    zone = cv2.dilate(
        orphan.astype(np.uint8),
        cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (13, 13))).astype(bool)
    cand = [i for i, mask in enumerate(masks) if (mask & zone).any()]
    cand_arr = np.asarray(cand, dtype=int)
    dist = np.stack([
        cv2.distanceTransform((~masks[i]).astype(np.uint8), cv2.DIST_L2, 5)[ys, xs]
        for i in cand]) if cand else np.zeros((0, count), np.float32)
    nearest = dist.min(axis=0) if cand else np.full(count, np.inf)
    nearest_idx = dist.argmin(axis=0) if cand else np.zeros(count, dtype=int)

    take = np.zeros(count, dtype=bool)
    host = np.full(count, -1)
    rule_stats: Dict[str, List[int]] = {}
    merged: List[Dict[str, Any]] = []
    review: List[Dict[str, Any]] = []
    kernel9 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))

    def give(sel: np.ndarray, layer: Optional[int] = None) -> None:
        # layer 是候选表 cand 中的位置，不是层下标：必须换算成层下标再写 host。
        take[sel] = True
        host[sel] = (cand_arr[nearest_idx[sel]] if layer is None
                     else cand_arr[layer])

    def note(rule: str, sel: np.ndarray) -> None:
        entry = rule_stats.setdefault(rule, [0, 0, 0])
        entry[0] += 1
        entry[1] += int(sel.sum())
        entry[2] += int((sel & take).sum())

    def entry(j: int, rule: str, detail: str) -> Dict[str, Any]:
        x, y, bw, bh = (int(v) for v in stats[j][:4])
        return {"rule": rule, "bbox": [x, y, bw, bh],
                "pixels": int((comp == j).sum()), "detail": detail}

    for j in range(1, n_comp):
        sel = comp == j
        if int(sel.sum()) < MIN_BLOB:
            give(sel & (nearest <= MAX_D))
            note("dust", sel)
            continue
        med_alpha = float(np.median(px_alpha[sel]))
        med_thick = float(np.median(thickness[sel]))
        if (bg is not None and med_alpha >= OPAQUE_MED
                and float(np.linalg.norm(px_rgb[sel].mean(axis=0) - bg)) <= BG_TOL):
            note("bg_residue", sel)
            review.append(entry(j, "bg_residue", ""))
            continue
        near = sel & (nearest <= MAX_D)
        votes = (np.bincount(nearest_idx[near], minlength=len(cand))
                 if near.any() else None)
        majority = None if votes is None else int(votes.argmax())
        if med_alpha < FEATHER_MED:
            give(near)
            rest = sel & ~near
            if majority is not None:
                give(rest, majority)
            note("feather", sel)
            continue
        if med_thick <= THIN_MED:
            if majority is None:
                note("review", sel)
                review.append(entry(j, "review", f"no layer within {MAX_D:g}px"))
                continue
            give(sel, majority)
            note("thin", sel)
            continue

        # 厚实块：宿主环颜色（距块 4px 内的该层像素）须与块内颜色相容。
        x, y, bw, bh = (int(v) for v in stats[j][:4])
        y0, y1 = max(0, y - 4), min(h, y + bh + 4)
        x0, x1 = max(0, x - 4), min(w, x + bw + 4)
        ring = cv2.dilate(
            (labels[y0:y1, x0:x1] == j).astype(np.uint8), kernel9).astype(bool)
        crop_rgb = rgb[y0:y1, x0:x1]
        blob_rgb = px_rgb[sel]
        if len(blob_rgb) > 2000:
            blob_rgb = blob_rgb[::len(blob_rgb) // 2000 + 1]
        scores = []
        for k, i in enumerate(cand):
            contact = int((sel & (dist[k] <= CONTACT_D)).sum())
            if contact < CONTACT_MIN:
                continue
            ring_rgb = crop_rgb[ring & masks[i][y0:y1, x0:x1]]
            if len(ring_rgb) < 4:
                continue
            if len(ring_rgb) > 400:
                ring_rgb = ring_rgb[::len(ring_rgb) // 400 + 1]
            gap = np.linalg.norm(
                blob_rgb[:, None, :] - ring_rgb[None], axis=-1).min(axis=1)
            scores.append((float((gap <= COLOR_TOL).mean()), contact, k))
        best = max(scores) if scores else None
        eligible = [s[2] for s in scores if s[0] >= MERGE_FRAC]
        if eligible:
            # 在「接触且整体颜色相容」的候选层中，逐像素同时考虑几何距离
            # 和边界颜色。旧逻辑只按距离，交叉手臂/衣袖、靴筒/腿和领口/
            # 衣身的同一孤儿块会把靠近的颜色边缘并到错误宿主。
            # 颜色只作有限权重，避免抗锯齿边因单个像素色差跳层。
            sel_idx = np.flatnonzero(sel)
            geometry = dist[eligible][:, sel_idx] / MAX_D
            pixel_colors = px_rgb[sel]
            color_cost = []
            for k in eligible:
                i = cand[k]
                ring_rgb = crop_rgb[ring & masks[i][y0:y1, x0:x1]]
                # Median is robust to highlights and line art in a collar or cuff.
                center = np.median(ring_rgb, axis=0)
                color_cost.append(
                    np.linalg.norm(pixel_colors - center, axis=1) / COLOR_TOL)
            combined = geometry + 0.25 * np.minimum(
                np.stack(color_cost), 2.0)
            pick = combined.argmin(axis=0)
            take[sel] = True
            host[sel] = cand_arr[np.asarray(eligible, dtype=int)[pick]]
            note("merged", sel)
            split = np.bincount(pick, minlength=len(eligible))
            order = sorted(range(len(eligible)), key=lambda e: -int(split[e]))
            merged.append(entry(
                j, "merged", " ".join(
                    f"{names[cand[eligible[e]]]}:{int(split[e])}" for e in order[:4])))
        else:
            note("review", sel)
            review.append(entry(j, "review", "" if best is None else
                                f"best={names[cand[best[2]]]} "
                                f"compat={best[0]:.2f} contact={best[1]}"))

    added = [np.zeros((h, w), dtype=bool) for _ in masks]
    host_y, host_x, host_i = ys[take], xs[take], host[take]
    for i in np.unique(host_i):
        picked = host_i == i
        added[i][host_y[picked], host_x[picked]] = True

    def top(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        return sorted(rows, key=lambda row: -row["pixels"])[:MAX_REVIEW_ENTRIES]

    return added, {
        "components": int(n_comp - 1),
        "candidate_layers": len(cand),
        "background_color": None if bg is None else [float(v) for v in bg],
        "by_rule": {
            rule: {"components": counts[0], "pixels": counts[1],
                   "assigned_pixels": counts[2]}
            for rule, counts in sorted(rule_stats.items())
        },
        "review_total": len(review),
        "review": top(review),
        "merged_total": len(merged),
        "merged": top(merged),
    }


def assign_orphan_pixels(
    part_masks: Dict[str, np.ndarray],
    img_arr: np.ndarray,
    standard_order: Sequence[str],
    soft_masks: Optional[Dict[str, np.ndarray]] = None,
) -> Tuple[Dict[str, np.ndarray], Dict[str, np.ndarray], Dict[str, Any]]:
    """把没有层认领的可见源图像素并入宿主层。

    Args:
        part_masks: 层名 -> 掩码 ``(H, W)``（布尔或归一化浮点）。
        img_arr: 源图 RGBA 数组。
        standard_order: 由后到前的绘制顺序；未列出的层排在最后。
        soft_masks: 层名 -> 浮点软掩码；并入的像素在其中置 1.0。

    Returns:
        ``(masks, soft_masks, report)``。传入的数组与字典不会被改动；
        ``report["status"]`` 为 ``applied`` / ``skipped`` / ``failed``。
    """
    base_soft = dict(soft_masks or {})
    try:
        import cv2  # type: ignore
    except ImportError:
        log.info("剩余像素归属已跳过：未安装 cv2")
        return part_masks, base_soft, {
            "status": "skipped", "reason": "cv2_unavailable"}

    h, w = img_arr.shape[:2]
    known = set(standard_order)
    names = [str(name) for name in standard_order if name in part_masks]
    names += sorted(str(name) for name in part_masks if name not in known)
    masks: List[np.ndarray] = []
    valid: List[str] = []
    for name in names:
        array = np.asarray(part_masks[name])
        if array.shape == (h, w):
            valid.append(name)
            masks.append(_alpha_owner(array))
    names = valid

    rgb = img_arr[..., :3].astype(np.float32)
    alpha = img_arr[..., 3]
    visible = alpha > ALPHA_MIN
    owned = np.zeros((h, w), dtype=bool)
    for mask in masks:
        owned |= mask
    orphan = visible & ~owned
    total = int(orphan.sum())
    visible_px = int(visible.sum())
    report: Dict[str, Any] = {
        "status": "skipped", "visible_pixels": visible_px, "orphan_pixels": total}

    def skip(reason: str) -> Tuple[Dict[str, np.ndarray], Dict[str, np.ndarray], Dict[str, Any]]:
        report["reason"] = reason
        log.info(f"剩余像素归属已跳过：{reason}（孤儿 {total}px）")
        return part_masks, base_soft, report

    if int((alpha == 0).sum()) < MIN_BG_PX:
        return skip("no_transparent_background")
    if not total or not masks:
        return skip("no_orphans")
    if total > MAX_ORPHAN_RATIO * visible_px:
        return skip("orphan_ratio_too_high")

    try:
        added, result = _assign(orphan, masks, names, rgb, alpha, cv2)
    except Exception as exc:
        log.warning(f"剩余像素归属失败，掩码保持不变：{exc}")
        report.update(status="failed", reason=str(exc))
        return part_masks, base_soft, report

    new_masks = dict(part_masks)
    new_soft = dict(base_soft)
    per_layer: Dict[str, int] = {}
    for i, name in enumerate(names):
        pixels = int(added[i].sum())
        if not pixels:
            continue
        array = np.asarray(part_masks[name])
        new_masks[name] = np.maximum(array, added[i].astype(array.dtype))
        soft = new_soft.get(name)
        if soft is not None:
            new_soft[name] = np.where(added[i], 1.0, soft)
        per_layer[name] = pixels
    per_layer = dict(sorted(per_layer.items(), key=lambda item: -item[1]))

    assigned = sum(per_layer.values())
    report.update(result)
    report.update(
        status="applied",
        assigned_pixels=assigned,
        remaining_pixels=total - assigned,
        per_layer=per_layer,
        parameters={
            "alpha_min": ALPHA_MIN, "max_distance_px": MAX_D,
            "thin_median": THIN_MED, "feather_median": FEATHER_MED,
            "opaque_median": OPAQUE_MED, "color_tolerance": COLOR_TOL,
            "merge_fraction": MERGE_FRAC, "background_tolerance": BG_TOL,
        },
    )
    log.info(
        f"剩余像素归属：孤儿 {total}px，并入 {assigned}px，剩余 {total - assigned}px；"
        + "，".join(f"{rule} {counts['assigned_pixels']}/{counts['pixels']}px"
                    for rule, counts in report["by_rule"].items()))
    if result["review"]:
        biggest = result["review"][0]
        log.warning(
            f"剩余像素归属：{result['review_total']} 块未并入需复核"
            f"（最大 {biggest['pixels']}px @ {biggest['bbox']}），"
            f"详见 orphan_pixels.json")
    return new_masks, new_soft, report
