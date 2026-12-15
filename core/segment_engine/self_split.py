#!/usr/bin/env python3
"""Pygmalion Studio - 自有部件拆分（无外部检测/分割权重）。

为什么有这个模块
----------------
分层路径此前依赖 GroundingDINO（文本提示出框）+ SAM2（框出掩码）来获得**部件级**
掩码。产品决定不再使用 SAM/SAM2+GroundingDINO，默认只保留 KMeans + ISNet 前景
与自有颜色/语义分层，于是缺口变成：ISNet 只给一张前景剪影，部件边界全靠颜色
规则，同色相邻部件（手臂压上衣、裙压腿、袖子与手）会被并成一块。

本模块用五个**自有**信号补上这部分能力：

1. **边缘**：灰度 + 饱和度双通道 Canny，得到「不该跨越」的绘制边界；
2. **连通域**：在前景内扣掉边缘带后做 8 邻域连通域，天然把被描线隔开的部件分开；
3. **几何先验**：YuNet/肤色定位的脸框与双眼/嘴角锚点，推出头部、眼带、下巴、
   腰线、身体中轴；
4. **颜色**：肤色/发色/浅色（眼白、长袜）/墨线四类统计量，给每个连通域定语义；
5. **语义掩码**：ISNet（或 alpha）前景剪影当画布，杜绝背景色被算成部件。

输出与 :class:`core.segment_engine.semantic.SemanticSegmenter.segment` 相同
（部件名 -> 布尔掩码），并附一份 ``report``：每个部件的像素数/连通域数/判定
依据，以及前景归属率、重叠率、耗时与峰值内存——这些是「和旧 SAM2 路径比质量与
性能」的可核对数据，而不是一句「更快了」。

已知边界
--------
* 它不做学习式语义推理：分不清「背心 vs 衬衫」这类同色同类 garment；
* 边缘极弱（平涂无描线）时退化为颜色连通域，效果与颜色启发式相同；
* 输出仍是**可见像素**掩码，遮挡区由 :class:`core.segment_engine.composer.LayerComposer`
  的补全路径处理。
"""

from __future__ import annotations

import resource
import sys
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image

from core.logger import get_logger
from core.segment_engine import face_detect

log = get_logger("segment.self_split")

try:
    import cv2  # type: ignore
    HAS_CV2 = True
except ImportError:  # pragma: no cover
    HAS_CV2 = False

#: 后端标识。写进 ``layer()`` 的 ``method`` 与 layer_manifest 的来源映射。
METHOD_SELF_SPLIT = "self_split"

#: 连通域面积小于「前景面积 × 该比例」时视为碎点，并按颜色并进相邻域。
#: 0.15% 在 1536×1024 立绘上约 500px：再小基本是描线/高光的残渣。
MIN_COMPONENT_RATIO = 0.0015

#: 连通域绝对下限（像素）。小图（缩略图/测试图）按比例会得到 <1px 的阈值。
MIN_COMPONENT_PX = 24

#: 边缘障碍带的膨胀次数。1 次（3×3）刚好盖住抗锯齿描线，再宽会吃掉细部件
#: （睫毛、手指）的连通性。
EDGE_DILATE = 1

#: 判定「贴着嘴角/下巴」等几何带时用的脸部比例系数。
MOUTH_BAND_RATIO = 0.16
BROW_BAND_RATIO = 0.22


def _peak_rss_mb() -> float:
    """当前进程峰值 RSS（MB）。

    ``ru_maxrss`` 的单位随平台不同：Linux/BSD 是 KB，macOS 是字节。之前用
    「数值是否大于 1e6」猜单位，在 1.3GB 的进程上会猜错（1.3e6 KB 被当成字节，
    报成 1.3MB）。直接按平台判断，不做启发式。
    """
    raw = float(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    if sys.platform == "darwin":
        return raw / (1024.0 * 1024.0)
    return raw / 1024.0


@dataclass
class _Comp:
    """一个连通域及其统计特征。"""

    label: int
    mask: np.ndarray
    area: int
    bbox: Tuple[int, int, int, int]
    mean_rgb: np.ndarray
    skin: bool = False
    hair: bool = False
    light: bool = False
    ink: bool = False
    part: str = ""
    reason: str = ""


@dataclass
class SelfSplitResult:
    """拆分结果 + 可核对证据。"""

    parts: Dict[str, np.ndarray]
    report: Dict[str, object] = field(default_factory=dict)

    def __iter__(self):
        return iter(self.parts.items())


class SelfSplitSegmenter:
    """自有的边缘/连通域/几何/颜色/前景组合拆分器（无外部权重）。

    用法与 :class:`core.segment_engine.semantic.SemanticSegmenter` 一致::

        seg = SelfSplitSegmenter()
        parts = seg.segment(image)          # Dict[str, bool mask]
        parts, report = seg.segment_detailed(image)
    """

    STANDARD_PARTS: Sequence[str] = (
        "hair_back", "hair_front", "face", "eyebrows", "eyes_left", "eyes_right",
        "nose", "mouth", "neck", "clothes_top", "clothes_bottom", "arms", "hands",
        "legs", "legwear", "footwear", "accessories",
    )

    def __init__(
        self,
        min_component_ratio: float = MIN_COMPONENT_RATIO,
        edge_dilate: int = EDGE_DILATE,
    ) -> None:
        self.min_component_ratio = float(min_component_ratio)
        self.edge_dilate = int(edge_dilate)
        self.last_report: Dict[str, object] = {}

    # ------------------------------------------------------------------ public

    def segment(self, image: Image.Image) -> Dict[str, np.ndarray]:
        parts, _ = self.segment_detailed(image)
        return parts

    def segment_detailed(
        self,
        image: Image.Image,
        fg: Optional[np.ndarray] = None,
    ) -> Tuple[Dict[str, np.ndarray], Dict[str, object]]:
        """拆分 ``image`` 并返回 ``(parts, report)``。

        Args:
            image: 源图（任意模式）。
            fg: 可选前景掩码（ISNet / alpha）。为 ``None`` 时按 alpha 或合成剪影
                自估，并在 ``report["foreground_source"]`` 里如实标注。

        Returns:
            ``parts``: 部件名 -> 布尔掩码（只含非空部件）。
            ``report``: 拆分证据（部件统计、归属率、耗时、峰值内存）。
        """
        t0 = time.time()
        rgb = np.array(image.convert("RGB"))
        h, w = rgb.shape[:2]
        if not HAS_CV2:
            raise RuntimeError("自有的边缘/连通域拆分需要 OpenCV（cv2）")

        fg_mask, fg_source = _resolve_foreground(image, rgb, fg)
        if not fg_mask.any():
            self.last_report = {"method": METHOD_SELF_SPLIT, "parts": {}, "foreground_source": fg_source}
            return {}, self.last_report

        anchors = face_detect.detect_face(rgb, fg_mask)
        face_source = "yunet"
        if anchors is None:
            anchors = face_detect.estimate_anchors_from_box(
                (int(w * 0.38), int(h * 0.18), int(w * 0.62), int(h * 0.42))
            )
            face_source = "estimated_box"

        barrier = _edge_barrier(rgb, self.edge_dilate)
        labels, comps = _components(fg_mask & ~barrier, rgb)
        geometry = _Geometry(anchors, fg_mask)
        merged = _merge_specks(
            labels, comps, rgb, fg_mask,
            min_px=max(MIN_COMPONENT_PX, int(fg_mask.sum() * self.min_component_ratio)),
            face_box=geometry.box,
        )

        for comp in merged:
            _assign_part(comp, geometry, fg_mask)

        parts = _collect_parts(merged, fg_mask.shape)
        # 边缘带上的像素不属于任何连通域，但它们确实属于前景：按最近邻归属
        # 补回，否则「可见像素归属率」会停在 ~40%，导出的层在描线处镂空。
        parts = _grow_to_fg(parts, fg_mask)
        report = self._build_report(
            parts, merged, fg_mask, geometry, fg_source, face_source,
            elapsed=time.time() - t0,
        )
        self.last_report = report
        return parts, report

    # ----------------------------------------------------------------- report

    def _build_report(
        self,
        parts: Dict[str, np.ndarray],
        comps: List[_Comp],
        fg: np.ndarray,
        geometry: "_Geometry",
        fg_source: str,
        face_source: str,
        elapsed: float,
    ) -> Dict[str, object]:
        total_fg = int(fg.sum())
        attributed = int((np.any(list(parts.values()), axis=0) & fg).sum()) if parts else 0
        overlap = int(sum(m.sum() for m in parts.values()) - attributed) if parts else 0
        per_part = {}
        for name, mask in sorted(parts.items(), key=lambda kv: -int(kv[1].sum())):
            own = [c for c in comps if c.part == name]
            ys, xs = np.nonzero(mask)
            mean = (np.average([c.mean_rgb for c in own], axis=0,
                               weights=[c.area for c in own]) if own else np.zeros(3))
            per_part[name] = {
                "pixels": int(mask.sum()),
                "share_of_fg": round(float(mask.sum()) / max(1, total_fg), 4),
                "components": len(own),
                "bbox": [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())] if xs.size else None,
                "mean_rgb": [int(v) for v in mean],
            }
        report: Dict[str, object] = {
            "method": METHOD_SELF_SPLIT,
            "parts": per_part,
            "part_count": len(parts),
            "components_total": len(comps),
            "foreground_pixels": total_fg,
            "attributed_pixels": attributed,
            # 可见像素归属率：前景里有多少像素被某个部件认领。低于 1 说明有前景
            # 像素没被任何规则命中（会以「无部件」的形式丢失）。
            "attribution_rate": round(attributed / max(1, total_fg), 4),
            "overlap_pixels": overlap,
            "overlap_rate": round(overlap / max(1, total_fg), 4),
            "face_source": face_source,
            "face_box": [int(v) for v in geometry.box],
            "midline": round(float(geometry.mid_x), 1),
            "waist_y": int(geometry.waist_y),
            "foreground_source": fg_source,
            "elapsed_s": round(elapsed, 3),
            # 进程峰值 RSS（含 numpy/onnxruntime 等已加载依赖的基线），
            # 用于和旧 SAM2 路径的峰值内存对比，不是本模块独占内存。
            "peak_rss_mb": round(_peak_rss_mb(), 1),
        }
        return report


# ---------------------------------------------------------------- foreground


def _resolve_foreground(
    image: Image.Image,
    rgb: np.ndarray,
    fg: Optional[np.ndarray],
) -> Tuple[np.ndarray, str]:
    """确定前景画布：显式掩码 > alpha > 边框色自估。"""
    h, w = rgb.shape[:2]
    if fg is not None:
        arr = np.asarray(fg, dtype=bool)
        if arr.shape != (h, w):
            arr = np.array(
                Image.fromarray(arr.astype(np.uint8) * 255, "L").resize((w, h), Image.NEAREST)
            ) > 0
        return arr, "provided"
    if image.mode == "RGBA":
        alpha = np.array(image.convert("RGBA"))[:, :, 3]
        if alpha.any() and not alpha.all():
            return alpha > 10, "alpha"
    # 边框色自估：把四周边框的高频中位色当背景。
    border = np.concatenate([
        rgb[0, :, :], rgb[-1, :, :], rgb[:, 0, :], rgb[:, -1, :],
    ]).astype(np.int32)
    bg = np.median(border, axis=0)
    dist = np.sqrt(((rgb.astype(np.int32) - bg) ** 2).sum(axis=2))
    return dist > 48.0, "border_color"


# --------------------------------------------------------------------- edges


def _edge_barrier(rgb: np.ndarray, dilate: int) -> np.ndarray:
    """绘制边界障碍带：灰度 + 饱和度双通道 Canny。

    为什么要饱和度通道：立绘里同明度的换色（藏蓝上衣→藏蓝裙）在灰度上几乎
    没有梯度，但在饱和度/色相上有；只用灰度 Canny 会把这类部件并成一块。
    """
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    sat = hsv[:, :, 1]
    e_gray = cv2.Canny(cv2.GaussianBlur(gray, (3, 3), 0), 32, 96)
    e_sat = cv2.Canny(cv2.GaussianBlur(sat, (3, 3), 0), 28, 84)
    edge = cv2.bitwise_or(e_gray, e_sat)
    if dilate > 0:
        edge = cv2.dilate(edge, np.ones((3, 3), np.uint8), iterations=dilate)
    return edge > 0


# ---------------------------------------------------------------- components


def _components(free: np.ndarray, rgb: np.ndarray) -> Tuple[np.ndarray, List[_Comp]]:
    """在 ``free`` 上做 8 邻域连通域，返回标签图与统计。"""
    num, labels = cv2.connectedComponents(free.astype(np.uint8), connectivity=8)
    comps: List[_Comp] = []
    h, w = free.shape
    for label in range(1, num):
        mask = labels == label
        area = int(mask.sum())
        if area <= 0:
            continue
        ys, xs = np.nonzero(mask)
        bbox = (int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max()))
        mean_rgb = rgb[mask].mean(axis=0)
        comps.append(_Comp(label=label, mask=mask, area=area, bbox=bbox, mean_rgb=mean_rgb))
    return labels, comps


def _merge_specks(
    labels: np.ndarray,
    comps: List[_Comp],
    rgb: np.ndarray,
    fg: np.ndarray,
    min_px: int,
    face_box: Optional[Tuple[int, int, int, int]] = None,
) -> List[_Comp]:
    """把碎点连通域并进相邻的、颜色最近的连通域。

    碎点来自描线/高光在边缘带里被切出来的小岛。留着它们会让 ``eyes_left`` 之类
    的部件多出几十个 1~20px 的散点，导出后是不可见的噪点，无法绑定。

    例外：**脸框内**的碎点不并。眼白、瞳孔、嘴线本来就只有几十像素，按碎点
    并掉会让眼睛和嘴整体消失（实测合并后 eyes/mouth 两个部件为空）。
    """
    if not comps:
        return []
    big = [c for c in comps if c.area >= min_px]
    small = [c for c in comps if c.area < min_px]
    if not small:
        return big
    if not big:
        # 全是碎点：合成一块，避免返回空结果。
        merged_mask = np.zeros_like(fg)
        for c in comps:
            merged_mask |= c.mask
        ys, xs = np.nonzero(merged_mask)
        return [_Comp(label=0, mask=merged_mask, area=int(merged_mask.sum()),
                      bbox=(int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())),
                      mean_rgb=rgb[merged_mask].mean(axis=0))]

    kernel = np.ones((3, 3), np.uint8)
    for speck in small:
        if face_box is not None and _inside_box(speck, face_box):
            big.append(speck)
            continue
        # 找与碎点相邻的「大」连通域标签（膨胀后取交集）。
        grown = cv2.dilate(speck.mask.astype(np.uint8), kernel).astype(bool) & fg
        neighbour_labels = np.unique(labels[grown & (labels > 0)])
        best: Optional[_Comp] = None
        best_cost = float("inf")
        for lab in neighbour_labels.tolist():
            if lab == speck.label:
                continue
            cand = next((c for c in big if c.label == lab), None)
            if cand is None:
                continue
            cost = float(np.sqrt(((cand.mean_rgb - speck.mean_rgb) ** 2).sum()))
            if cost < best_cost:
                best, best_cost = cand, cost
        if best is None:
            # 完全孤立（例如前景里单独一根发丝）：保留为独立域，交给几何规则。
            big.append(speck)
            continue
        best.mask = best.mask | speck.mask
        best.area = int(best.mask.sum())
        ys, xs = np.nonzero(best.mask)
        best.bbox = (int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max()))
        best.mean_rgb = rgb[best.mask].mean(axis=0)
    return big


def _inside_box(comp: _Comp, box: Tuple[int, int, int, int]) -> bool:
    """连通域质心是否落在 ``box`` 内（含 5% 外扩）。"""
    x0, y0, x1, y1 = box
    pad_x = max(2, int((x1 - x0) * 0.05))
    pad_y = max(2, int((y1 - y0) * 0.05))
    cx = (comp.bbox[0] + comp.bbox[2]) / 2.0
    cy = (comp.bbox[1] + comp.bbox[3]) / 2.0
    return x0 - pad_x <= cx <= x1 + pad_x and y0 - pad_y <= cy <= y1 + pad_y


def _grow_to_fg(
    parts: Dict[str, np.ndarray],
    fg: np.ndarray,
    max_iters: int = 8,
) -> Dict[str, np.ndarray]:
    """把边缘带里未归属的前景像素按最近邻补回某个部件。

    原理：给每个部件一个整数编号，在编号图上反复做 3×3 最大值膨胀——未归属
    像素取邻域里已归属的编号，直到填满或达到迭代上限。边缘带宽只有 1~2px，
    实际 1~2 轮就收敛；上限只是防止异常输入下的无界循环。
    """
    if not parts:
        return parts
    names = list(parts.keys())
    index = np.zeros(fg.shape, dtype=np.float32)
    for i, name in enumerate(names, start=1):
        index[parts[name]] = float(i)
    todo = fg & (index == 0)
    if not todo.any():
        return parts

    kernel = np.ones((3, 3), np.uint8)
    for _ in range(max_iters):
        if not todo.any():
            break
        grown = cv2.dilate(index, kernel)
        take = todo & (grown > 0)
        if not take.any():
            break
        index[take] = grown[take]
        todo &= ~take

    grown_parts: Dict[str, np.ndarray] = {}
    for i, name in enumerate(names, start=1):
        mask = index == float(i)
        if mask.any():
            grown_parts[name] = mask
    return grown_parts


# ------------------------------------------------------------------ geometry


class _Geometry:
    """从脸框/眼/嘴锚点与前景范围推出的几何先验（全部相对图幅）。"""

    def __init__(self, anchors: "face_detect.FaceAnchors", fg: np.ndarray) -> None:
        h, w = fg.shape
        self.width = w
        self.height = h
        self.box = tuple(int(v) for v in anchors.box)
        fx0, fy0, fx1, fy1 = self.box
        self.face_h = max(1, fy1 - fy0)
        self.face_w = max(1, fx1 - fx0)
        self.eye_y = float(anchors.eye_mid[1])
        self.eye_gap = max(1.0, float(anchors.eye_distance))
        self.mouth_y = float(anchors.mouth_mid[1])
        self.chin_y = fy1 + int(self.face_h * 0.18)
        self.mid_x = (fx0 + fx1) / 2.0

        rows = np.where(fg.any(axis=1))[0]
        self.fg_top = int(rows.min()) if rows.size else 0
        self.fg_bottom = int(rows.max()) if rows.size else h - 1
        self.body_h = max(1, self.fg_bottom - self.fg_top)

        # 腰线：下巴以下到全身 65% 之间，取身体中轴非肤色像素的换色最大跳变。
        self.waist_y = self.chin_y + int((self.fg_bottom - self.chin_y) * 0.42)

    def head_region(self, comp: _Comp) -> bool:
        _, y0, _, y1 = comp.bbox
        return y1 <= self.chin_y + int(self.face_h * 0.05)

    def on_face(self, comp: _Comp) -> bool:
        fx0, fy0, fx1, fy1 = self.box
        x0, y0, x1, y1 = comp.bbox
        inter = max(0, min(x1, fx1) - max(x0, fx0)) * max(0, min(y1, fy1) - max(y0, fy0))
        own = max(1, (x1 - x0 + 1) * (y1 - y0 + 1))
        return inter / float(own) >= 0.35

    def in_eye_band(self, comp: _Comp) -> bool:
        _, y0, _, y1 = comp.bbox
        lo = self.eye_y - self.eye_gap * 0.75
        hi = self.eye_y + self.eye_gap * 0.75
        return y1 >= lo and y0 <= hi

    def above_eye_band(self, comp: _Comp) -> bool:
        _, _, _, y1 = comp.bbox
        return y1 < self.eye_y - self.eye_gap * 0.45

    def in_mouth_band(self, comp: _Comp) -> bool:
        _, y0, _, y1 = comp.bbox
        return y1 >= self.mouth_y - self.face_h * MOUTH_BAND_RATIO and y0 <= self.chin_y

    def side(self, comp: _Comp) -> str:
        cx = (comp.bbox[0] + comp.bbox[2]) / 2.0
        return "L" if cx < self.mid_x else "R"

    def elongated(self, comp: _Comp, ratio: float = 1.8) -> bool:
        x0, y0, x1, y1 = comp.bbox
        return (y1 - y0 + 1) >= ratio * max(1, (x1 - x0 + 1))


# ----------------------------------------------------------------- assigning


def _assign_part(comp: _Comp, geo: _Geometry, fg: np.ndarray) -> None:
    """给一个连通域定部件名（颜色 → 几何 → 位置）。"""
    rgb = comp.mean_rgb
    hsv = _rgb_to_hsv_one(rgb)
    comp.skin = _is_skin(rgb)
    comp.light = _is_light(rgb)
    comp.ink = _is_ink(rgb, hsv)
    comp.hair = _is_hair(rgb)

    cy = (comp.bbox[1] + comp.bbox[3]) / 2.0
    cx = (comp.bbox[0] + comp.bbox[2]) / 2.0
    on_face = geo.on_face(comp)
    starts_in_head = comp.bbox[1] <= geo.chin_y
    face_area = float(geo.face_w * geo.face_h)

    # ---- 五官先判：眼白/瞳孔比整块头发小得多，且必须在脸框内 ----
    if on_face:
        if comp.light and geo.in_eye_band(comp):
            comp.part = "eyes_left" if cx < geo.mid_x else "eyes_right"
            comp.reason = "眼带内浅色连通域（眼白）"
            return
        if comp.ink and geo.in_eye_band(comp) and comp.area < face_area * 0.08:
            comp.part = "eyes_left" if cx < geo.mid_x else "eyes_right"
            comp.reason = "眼带内墨线（睫毛/瞳孔）"
            return
        if comp.ink and geo.above_eye_band(comp) and comp.area < face_area * 0.04:
            comp.part, comp.reason = "eyebrows", "眼带上方细墨线"
            return
        if comp.ink and geo.in_mouth_band(comp) and comp.area < face_area * 0.02:
            comp.part, comp.reason = "mouth", "嘴带内小连通域"
            return
        if comp.area < face_area * 0.02:
            comp.part, comp.reason = "nose", "脸内细小非肤色块"
            return

    # ---- 头发：长发会一直垂到腰线以下，若先按 y 分带会被算成衣服 ----
    if comp.hair and not comp.skin and starts_in_head:
        overlaps_brow = comp.bbox[1] <= geo.box[1] + geo.face_h * 0.35
        comp.part = "hair_front" if overlaps_brow else "hair_back"
        comp.reason = "发色连通域压住脸框上缘" if overlaps_brow else "发色连通域"
        return

    # ---- 皮肤：脸 / 脖子 / 手臂 / 腿 ----
    if comp.skin:
        if cy <= geo.chin_y and (on_face or starts_in_head):
            comp.part, comp.reason = "face", "脸框内肤色"
            return
        if cy <= geo.chin_y + geo.face_h * 0.35:
            comp.part, comp.reason = "neck", "下巴下方肤色"
            return
        if cy < geo.waist_y:
            if (comp.area < (geo.fg_bottom - geo.fg_top) ** 2 * 0.01
                    and abs(cx - geo.mid_x) > geo.face_w * 0.5):
                comp.part, comp.reason = "hands", "腰线上方外侧小块肤色（手）"
                return
            comp.part, comp.reason = "arms", "腰线上方肤色"
            return
        comp.part, comp.reason = "legs", "腰线以下肤色"
        return

    # ---- 非肤色：脚部 / 袜 / 衣袖 / 上衣 / 下装 ----
    body_span = geo.fg_bottom - geo.fg_top
    band = max(8, int(body_span * 0.08))
    if comp.bbox[1] >= geo.fg_bottom - band and comp.area < body_span ** 2 * 0.02:
        comp.part, comp.reason = "footwear", "最底部小连通域（鞋）"
        return
    if comp.light and cy > geo.waist_y and abs(cx - geo.mid_x) > geo.face_w * 0.25:
        comp.part, comp.reason = "legwear", "腰线以下外侧浅色（袜）"
        return
    if cy < geo.waist_y:
        if abs(cx - geo.mid_x) > geo.face_w * 1.1 or geo.elongated(comp, 2.2):
            comp.part, comp.reason = "arms", "身体外侧/细长非肤色（衣袖）"
            return
        comp.part, comp.reason = "clothes_top", "腰线以上中轴非肤色"
        return
    if abs(cx - geo.mid_x) > geo.face_w * 1.1:
        comp.part, comp.reason = "accessories", "腰线以下外侧非肤色"
        return
    comp.part, comp.reason = "clothes_bottom", "腰线以下中轴非肤色"


def _collect_parts(comps: List[_Comp], shape: Tuple[int, int]) -> Dict[str, np.ndarray]:
    """把连通域按部件名合并成掩码表（只保留非空部件）。"""
    parts: Dict[str, np.ndarray] = {}
    for comp in comps:
        name = comp.part or "accessories"
        if name not in parts:
            parts[name] = np.zeros(shape, dtype=bool)
        parts[name] |= comp.mask
    return {name: mask for name, mask in parts.items() if mask.any()}


# -------------------------------------------------------------------- colours


def _rgb_to_hsv_one(rgb: np.ndarray) -> np.ndarray:
    """单个 RGB 的 HSV（H 0~360, S/V 0~1）。"""
    arr = np.array(rgb, dtype=np.float32) / 255.0
    mx, mn = float(arr.max()), float(arr.min())
    diff = mx - mn
    if diff < 1e-6:
        return np.array([0.0, 0.0, mx], dtype=np.float32)
    if mx == arr[0]:
        hue = 60.0 * (((arr[1] - arr[2]) / diff) % 6.0)
    elif mx == arr[1]:
        hue = 60.0 * (((arr[2] - arr[0]) / diff) + 2.0)
    else:
        hue = 60.0 * (((arr[0] - arr[1]) / diff) + 4.0)
    return np.array([hue, diff / mx, mx], dtype=np.float32)


def _is_skin(rgb: np.ndarray) -> bool:
    """与 ``semantic._fallback_color_segment`` 同一口径，避免出现两套肤色阈值。"""
    r, g, b = (float(v) for v in rgb[:3])
    return r > 150 and g > 95 and b > 75 and r > g + 8 and r > b


def _is_light(rgb: np.ndarray) -> bool:
    """浅色（眼白/白袜/白衬衫）：三通道都亮且通道差小。"""
    r, g, b = (float(v) for v in rgb[:3])
    return min(r, g, b) > 178 and (max(r, g, b) - min(r, g, b)) < 34


def _is_ink(rgb: np.ndarray, hsv: np.ndarray) -> bool:
    """墨线：很暗，或高饱和暗色（睫毛/口红/瞳孔）。"""
    return float(hsv[2]) < 0.36 or (float(hsv[1]) > 0.55 and float(hsv[2]) < 0.62)


def _is_hair(rgb: np.ndarray) -> bool:
    """发色：暗色，或蓝通道主导（与 ``semantic`` 的发色判据同向）。"""
    r, g, b = (float(v) for v in rgb[:3])
    if b > r + 12 and b > 90:
        return True
    return max(r, g, b) < 110
