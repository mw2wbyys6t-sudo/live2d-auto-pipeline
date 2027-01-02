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
5. **语义掩码**：ISNet（或 alpha）前景剪影当画布，杜绝背景色被算成部件；
6. **五官补切**：脸部没被描线断开时（眼/嘴与皮肤同连通域），按锚点椭圆/矩形
   区域 + 脸核心肤色的色差把眼/眉/嘴切出来，并从脸里扣掉。

输出与 :class:`core.segment_engine.semantic.SemanticSegmenter.segment` 相同
（部件名 -> 布尔掩码），并附一份 ``report``：每个部件的像素数/连通域数/判定
依据，以及前景归属率、重叠率、耗时与峰值内存——这些是「和旧 SAM2 路径比质量与
性能」的可核对数据，而不是一句「更快了」。

已知边界
--------
* 它不做学习式语义推理：分不清「背心 vs 衬衫」这类同色同类 garment；
* 边缘极弱（平涂无描线）时退化为颜色连通域；五官这时靠
  :func:`_carve_face_features` 按锚点区域 + 肤色色差补切，证据不足就不切；
* 无学习式前景时按边框色自估剪影，并过滤与角色不连通的背景孤岛（标注文字、
  浮标、格子）；与 ISNet 前景对照 precision 0.951 / recall 0.748，差异主要在
  ISNet 的软边与发丝；
* 几何先验全部按图幅比例推导：等比放大的 4K 画布与 600×900 行为一致，但
  **非等比拉伸**（600×900 → 16:9）后检测框会落到头发/躯干上，靠框内肤色覆盖率
  校验 + 头部 ROI 候选兜底（见 :func:`_validate_anchors`）把脸高占角色比从 0.31
  拉回 0.13；兜底仍失败时 ``geometry.degraded=True``，上层应改用 ISNet 前景或
  显式传 alpha；
* 输出仍是**可见像素**掩码，遮挡区由 :class:`core.segment_engine.composer.LayerComposer`
  的补全路径处理。
"""

from __future__ import annotations

try:
    import resource
except ImportError:  # Windows
    resource = None
import sys
import time
from dataclasses import dataclass, field, replace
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

#: 判定「贴着嘴角」等几何带时用的脸部比例系数。
MOUTH_BAND_RATIO = 0.16

#: 无学习式前景时，与边框背景色的 RGB 欧氏距离阈值。
FG_BORDER_TOLERANCE = 48.0
#: 孤岛过滤：面积 ≥ 最大连通域的该比例，且离主体足够近 → 视为角色的一部分。
FG_KEEP_RATIO = 0.03
#: 孤岛过滤：面积 ≥ 最大连通域的该比例 → 无论远近都保留（角色被切成两半）。
FG_BIG_RATIO = 0.25
#: 孤岛过滤：「离主体足够近」的判定半径（画面对角线的比例）。
FG_NEAR_RATIO = 0.02

#: 五官补切：与脸核心肤色的 RGB 距离超过它，视为「不是皮肤」（眼线/眼白/眉）。
FACE_FEATURE_DIST = 38.0
#: 五官补切：比肤色暗这么多灰度也算证据（没有色差的淡嘴线只有明度差）。
FACE_FEATURE_DROP = 22.0
#: 眼/眉/嘴的最小像素数：低于它宁可不切，避免把噪点当器官。
EYE_MIN_PX = 24
BROW_MIN_PX = 10
MOUTH_MIN_PX = 6
#: 允许被五官补切"借用"像素的宿主部件（脸内小连通域常被并进 nose）。
FACE_CARVE_HOSTS = ("face", "nose")
#: 几何定位（YuNet/肤色启发式）的归一化尺度上限（最长边像素）。超过就在
#: 缩放后的图上定位，再把坐标还原，保证 4K 与 600×900 的行为一致。
GEOMETRY_MAX_SIDE = 1536
#: 脸高 / 角色高度超过这个比例就认为几何先验失效：正常立绘 10~15%，半身像
#: 会到 30% 以上，而腰线/身体中轴是按全身比例推的。超过就写
#: ``geometry.degraded=True``，提示上层改用 ISNet 前景或显式传 alpha。
GEOMETRY_MAX_FACE_RATIO = 0.28
#: 眼/眉补切椭圆与矩形相对双眼间距的尺寸系数（rx/ry 与眉带上下界）。
EYE_RX_RATIO = 0.55
EYE_RY_RATIO = 0.38
#: 眼白判定：灰度 ≥ 肤色灰度 × 该比例（且本身是非肤色证据），用来把眼睛上边界
#: 钉在眼白最高行，从而与紧邻的眉毛分开。少于 ``EYE_SCLERA_MIN_PX`` 个像素时
#: 认为这张图没有眼白（纯描边眼），退回"最大暗块"。
EYE_SCLERA_RATIO = 0.88
EYE_SCLERA_MIN_PX = 3
BROW_X_RATIO = 0.52
#: 眉毛必须是横向细线：宽 ≥ 该倍数 × 高（把发丝团挡在外面）。
BROW_ELONGATION = 1.2
#: 眉毛判定的多证据参数：
#: * 位置：眼顶以上 ``BELOW``~``ABOVE`` 个眼间距（不打到眼睛也不打到额头）；
#: * 颜色：比肤色暗 ``DARK_DROP`` 灰度以上，且与发色均值距离 > ``HAIR_DIST``；
#: * 形状：高度 ≤ ``THICK`` × 眼间距，宽 ≥ ``ELONGATION`` × 高；无发色参照时
#:   用更严的 ``STRICT_ELONGATION`` 重试一次。
#: 眉毛必须两侧成对且量级相当：只找到一侧（另一侧被刘海完全遮住/被误切）时
#: 宁可不输出眉毛层，也不要把一块头发当眉毛导出。
#: * ``BROW_SYMMETRY_RATIO``：左右眉毛像素数的最大比值；
#: * ``BROW_TOTAL_EYE_RATIO``：眉毛总像素 ≤ 双眼像素之和 × 该比例。
BROW_SYMMETRY_RATIO = 2.5
BROW_TOTAL_EYE_RATIO = 0.6
#: ``BROW_RY_RATIO`` 是拿不到眼掩码时估眼顶的比例（与 EYE_RY_RATIO 一致）。
BROW_ABOVE_RATIO = 0.55
BROW_BELOW_RATIO = 0.06
BROW_DARK_DROP = 12.0
BROW_HAIR_DIST = 30.0
BROW_THICK_RATIO = 0.30
BROW_STRICT_ELONGATION = 2.5
BROW_RY_RATIO = 0.38
#: 锚点可信度校验：脸框内肤色像素占比低于该值，认为定位落在了头发/躯干/背景
#: 纹理上。实测可信框都在 0.41~0.45（demo、4K 等比、YuNet 与肤色两条路都一样）；
#: 4K **非等比拉伸**画布上 YuNet 给出 0.16（框落在发丝上）、肤色启发式给出 0.25
#: （框落在躯干上），只有这两个场景跌破 0.30。
FACE_SKIN_MIN_COVERAGE = 0.30
#: 头部 ROI 候选：按角色高度从顶部取带，在带内找肤色块当脸框。脸被刘海压住时
#: 22% 的带里可能只有额头一条，故依次放宽；第一个同时满足「脸高占角色 6%~28%」
#: 与「框内肤色 ≥ ``FACE_SKIN_MIN_COVERAGE``」的候选胜出。
HEAD_BAND_RATIOS = (0.22, 0.30, 0.40)
#: 头部带内把被描线切成横条的肤色重新连通用的竖直闭运算核（占角色高度的比例）。
#: 非等比拉伸后脸上的描线也被横向拉长，一条线就能把脸切成上下两块，不闭运算
#: 就只剩一条 170px 高的横条（实测）。
HEAD_BAND_CLOSE_RATIO = 0.02


def _peak_rss_mb() -> float:
    """当前进程峰值 RSS（MB）。

    ``ru_maxrss`` 的单位随平台不同：Linux/BSD 是 KB，macOS 是字节。之前用
    「数值是否大于 1e6」猜单位，在 1.3GB 的进程上会猜错（1.3e6 KB 被当成字节，
    报成 1.3MB）。直接按平台判断，不做启发式。
    """
    if resource is None:
        import ctypes as ct
        from ctypes import wintypes as win
        class Counters(ct.Structure):
            _fields_ = [("cb", win.DWORD), ("faults", win.DWORD),
                        ("peak", ct.c_size_t), ("rest", ct.c_size_t * 7)]
        stats = Counters()
        stats.cb = ct.sizeof(stats)
        query = ct.WinDLL("psapi").GetProcessMemoryInfo
        query.argtypes = [win.HANDLE, ct.POINTER(Counters), win.DWORD]
        query.restype = win.BOOL
        if not query(win.HANDLE(-1), ct.byref(stats), stats.cb):
            return 0.0
        return stats.peak / (1024.0 * 1024.0)
    raw = float(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    if sys.platform == "darwin":
        return raw / (1024.0 * 1024.0)
    return raw / 1024.0


@dataclass
class _Comp:
    """一个连通域及其统计特征。

    不持有整幅掩码：4K 画布上每个连通域的布尔掩码就是 8.3MB，几百个连通域
    直接吃光内存（实测 3840×2160 分层被 OOM kill）。掩码按需从标签图的
    bbox 切片生成（见 :func:`_collect_parts`），统计量由 ``bincount`` 一次算出。
    """

    label: int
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
        "legs", "legwear", "footwear", "tail", "accessories",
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

        fg_mask, fg_source, fg_note = _resolve_foreground(image, rgb, fg)
        if not fg_mask.any():
            self.last_report = {"method": METHOD_SELF_SPLIT, "parts": {}, "foreground_source": fg_source}
            return {}, self.last_report

        anchors = _detect_anchors_scaled(rgb, fg_mask)
        # 如实标注定位来源：YuNet 未命中或框不可信时 detect_face 会退到肤色
        # 启发式，那时光有 anchors 也不代表做过人脸检测。
        face_source = str(getattr(anchors, "source", "none")) if anchors is not None else "none"
        if anchors is None:
            anchors = face_detect.estimate_anchors_from_box(
                (int(w * 0.38), int(h * 0.18), int(w * 0.62), int(h * 0.42))
            )
            face_source = "estimated_box"
        # 检测框仍可能落在头发/躯干上（4K 非等比拉伸实测），用框内肤色证据复核，
        # 不可信时换成头部 ROI 候选，并把两个候选的框与覆盖率写进报告。
        anchors, face_source, anchor_note = _validate_anchors(
            anchors, rgb, fg_mask, face_source)

        barrier = _edge_barrier(rgb, self.edge_dilate)
        labels, comps = _components(fg_mask & ~barrier, rgb)
        geometry = _Geometry(anchors, fg_mask, rgb)
        merged, labels = _merge_specks(
            labels, comps,
            min_px=max(MIN_COMPONENT_PX, int(fg_mask.sum() * self.min_component_ratio)),
            face_box=geometry.box,
        )

        for comp in merged:
            _assign_part(comp, geometry, fg_mask)

        parts = _collect_parts(merged, fg_mask.shape, labels)
        # 边缘带上的像素不属于任何连通域，但它们确实属于前景：按最近邻归属
        # 补回，否则「可见像素归属率」会停在 ~40%，导出的层在描线处镂空。
        parts = _grow_to_fg(parts, fg_mask)
        # 五官补切：脸是一整块、没有被描线断开时，连通域法拿不到眼/嘴/眉，
        # 这里按锚点区域 + 局部色差把五官从脸里再切出来（见函数说明）。
        parts = _carve_face_features(parts, rgb, geometry, fg_mask)
        if face_source == "head_band":
            corrected = _recover_small_eye_pair(parts, rgb, geometry, fg_mask)
            if corrected is not parts:
                anchor_note = dict(anchor_note or {}, eye_recovery="bilateral_ink")
                parts = corrected
        # 纯色无袖笼描线的针织衫/开衫：若外展袖管并入 clothes_top 导致侧臂缺失，沿腋下凹口切出衣袖。
        parts = _carve_uniform_sleeves(parts, fg_mask, geometry)
        # 边缘带归属合并后，从 accessories 中把完整的大尺寸远外侧兽尾轮廓提升为独立 tail 层。
        parts = _promote_protruding_tail(parts, geometry)
        report = self._build_report(
            parts, merged, fg_mask, geometry, fg_source, face_source,
            elapsed=time.time() - t0, fg_note=fg_note, anchor_note=anchor_note,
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
        fg_note: Optional[Dict[str, object]] = None,
        anchor_note: Optional[Dict[str, object]] = None,
    ) -> Dict[str, object]:
        total_fg = int(fg.sum())
        attributed = int((np.any(list(parts.values()), axis=0) & fg).sum()) if parts else 0
        overlap = int(sum(m.sum() for m in parts.values()) - attributed) if parts else 0
        # 几何健康度：脸高相对角色高度。正常立绘 10~15%；接近 1 说明定位把整个
        # 头/身当成了脸，按脸高推出来的颈/腰线必然错位（大图或非等比放大的输入
        # 上出现过颈 35 万 px、腿 436px 的退化）。这里如实报出来，让上层能提示
        # "改用 ISNet 前景 / 传 alpha"，而不是悄悄输出错层。
        fg_rows = np.nonzero(fg.any(axis=1))[0]
        body_h = int(fg_rows.max() - fg_rows.min() + 1) if fg_rows.size else 0
        face_h = int(geometry.box[3] - geometry.box[1] + 1)
        face_ratio = float(face_h) / max(1, body_h)
        geometry_ok = face_ratio <= GEOMETRY_MAX_FACE_RATIO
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
            # 锚点可信度证据：检测框与头部 ROI 候选的框/肤色覆盖率、最终取舍原因。
            "anchors": dict(anchor_note or {}),
            "geometry": {
                "body_height": body_h,
                "face_height_ratio": round(face_ratio, 4),
                "degraded": not geometry_ok,
            },
            "midline": round(float(geometry.mid_x), 1),
            "waist_y": int(geometry.waist_y),
            "foreground_source": fg_source,
            # 自估前景时的可核对证据（背景色、孤岛过滤保留/丢弃数量）。
            "foreground_note": dict(fg_note or {}),
            "elapsed_s": round(elapsed, 3),
            # 进程峰值 RSS（含 numpy/onnxruntime 等已加载依赖的基线），
            # 用于和旧 SAM2 路径的峰值内存对比，不是本模块独占内存。
            "peak_rss_mb": round(_peak_rss_mb(), 1),
        }
        return report


# ---------------------------------------------------------------- foreground


def _detect_anchors_scaled(
    rgb: np.ndarray,
    fg: np.ndarray,
    max_side: Optional[int] = None,
) -> Optional["face_detect.FaceAnchors"]:
    """在归一化尺度上定位五官锚点，再把坐标还原到原画布。

    为什么要降采样：几何先验（脸框、眼带、腰线）全是按比例推的，但肤色连通域
    在 4K 上会把头发/皮肤连成一片，得到的"脸"比真实脸大一圈，于是颈和腰线整体
    下移（实测 4K 立绘颈 352392px、腿 436px）。把检测和启发式都放到最长边
    ≤ ``GEOMETRY_MAX_SIDE`` 的尺度上跑，行为与 600×900 一致，坐标再乘回去。
    """
    h, w = rgb.shape[:2]
    max_side = GEOMETRY_MAX_SIDE if max_side is None else int(max_side)
    longest = max(h, w)
    if longest <= max_side:
        return face_detect.detect_face(rgb, fg)
    scale = max_side / float(longest)
    sw, sh = max(32, int(round(w * scale))), max(32, int(round(h * scale)))
    small_rgb = cv2.resize(rgb, (sw, sh), interpolation=cv2.INTER_AREA)
    small_fg = cv2.resize(fg.astype(np.uint8), (sw, sh), interpolation=cv2.INTER_NEAREST).astype(bool)
    anchors = face_detect.detect_face(small_rgb, small_fg)
    if anchors is None:
        return None
    kx, ky = w / float(sw), h / float(sh)
    return face_detect.FaceAnchors(
        box=(int(round(anchors.box[0] * kx)), int(round(anchors.box[1] * ky)),
             int(round(anchors.box[2] * kx)), int(round(anchors.box[3] * ky))),
        right_eye=(anchors.right_eye[0] * kx, anchors.right_eye[1] * ky),
        left_eye=(anchors.left_eye[0] * kx, anchors.left_eye[1] * ky),
        nose=(anchors.nose[0] * kx, anchors.nose[1] * ky),
        right_mouth=(anchors.right_mouth[0] * kx, anchors.right_mouth[1] * ky),
        left_mouth=(anchors.left_mouth[0] * kx, anchors.left_mouth[1] * ky),
        source=anchors.source + "_scaled" if anchors.source else "scaled",
    )


def _box_skin_coverage(skin: np.ndarray, box: Sequence[int]) -> float:
    """脸框内肤色像素占比。"""
    x0, y0, x1, y1 = (int(v) for v in box)
    sub = skin[max(0, y0):max(0, y1) + 1, max(0, x0):max(0, x1) + 1]
    if sub.size == 0:
        return 0.0
    return float(sub.mean())


def _head_band_anchors(
    rgb: np.ndarray,
    fg: np.ndarray,
    skin: Optional[np.ndarray] = None,
) -> Tuple[Optional["face_detect.FaceAnchors"], Dict[str, object]]:
    """在角色顶部 ROI 里找脸框（不依赖检测器给出的框）。

    为什么需要这条路径：锚点定位在**非等比拉伸**的画布上会两头失效——YuNet 是
    真人脸先验，拉伸后把发丝当成人脸（脸框内肤色只有 0.16）；肤色启发式的
    「脸偏方」形状约束（宽高比 0.5~2.0）也会因为脸被横向拉宽而挑错块，选到躯干
    （肤色 0.25、脸高占角色 31%）。两者都会让按脸高推出来的颈线/腰线整体错位。

    这里换一个不依赖宽高比先验的证据链：立绘的**头一定在角色顶部**，所以按角色
    高度取顶部带，在带内取肤色、用竖直闭运算把被（同样被拉长的）描线切成横条的
    脸重新连通，取最大块作为脸框候选，再按「脸高占角色 6%~28%」与「框内肤色
    ≥ ``FACE_SKIN_MIN_COVERAGE``」验收。

    Returns:
        ``(anchors, evidence)``；没有可用候选时 ``anchors`` 为 ``None``，
        ``evidence`` 里仍带着每个被拒候选的框与覆盖率，便于审计。
    """
    if not HAS_CV2 or not fg.any():
        return None, {"band": "skipped"}
    if skin is None:
        skin = face_detect.skin_mask(rgb) & fg
    rows = np.nonzero(fg.any(axis=1))[0]
    if rows.size == 0:
        return None, {"band": "empty_fg"}
    y_top, y_bottom = int(rows.min()), int(rows.max())
    body_h = y_bottom - y_top + 1
    kernel_h = max(1, int(round(body_h * HEAD_BAND_CLOSE_RATIO)))
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (3, kernel_h))
    tried: List[Dict[str, object]] = []
    for ratio in HEAD_BAND_RATIOS:
        band_y1 = min(y_bottom + 1, y_top + max(2, int(round(body_h * ratio))))
        band = skin[y_top:band_y1, :]
        if not band.any():
            tried.append({"band_ratio": ratio, "box": None, "reason": "no_skin"})
            continue
        closed = cv2.morphologyEx(band.astype(np.uint8), cv2.MORPH_CLOSE, kernel)
        num, labels, stats, _ = cv2.connectedComponentsWithStats(closed, 8)
        if num <= 1:
            tried.append({"band_ratio": ratio, "box": None, "reason": "no_component"})
            continue
        best = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
        keep = (labels == best) & band          # 只取闭运算后仍属肤色的像素
        ys, xs = np.nonzero(keep)
        if ys.size == 0:  # pragma: no cover - 闭运算不会删像素
            tried.append({"band_ratio": ratio, "box": None, "reason": "empty_component"})
            continue
        box = (int(xs.min()), int(y_top + ys.min()), int(xs.max()), int(y_top + ys.max()))
        face_ratio = (box[3] - box[1] + 1) / float(body_h)
        cover = _box_skin_coverage(skin, box)
        # 上下界都要卡：只卡上界时，被刘海切成一条额头的候选会以 1.9% 的脸高胜出
        # （实测 ``_character()`` 的 22% 带只剩 4 行肤色），五官锚点全挤在额头。
        ok = (
            face_detect.FG_FACE_MIN_RATIO <= face_ratio <= GEOMETRY_MAX_FACE_RATIO
            and cover >= FACE_SKIN_MIN_COVERAGE
        )
        tried.append({
            "band_ratio": ratio, "box": list(box),
            "face_height_ratio": round(face_ratio, 4),
            "skin_coverage": round(cover, 3), "accepted": bool(ok),
        })
        if ok:
            anchors = face_detect.estimate_anchors_from_box(box)
            anchors = replace(anchors, source="head_band")
            return anchors, {"band_tried": tried, "band_ratio": ratio}
    return None, {"band_tried": tried}


def _validate_anchors(
    anchors: "face_detect.FaceAnchors",
    rgb: np.ndarray,
    fg: np.ndarray,
    source: str,
) -> Tuple["face_detect.FaceAnchors", str, Dict[str, object]]:
    """校验检测框的肤色证据，不可信时改用头部 ROI 候选。

    判据只有一条：脸框内肤色占比 < ``FACE_SKIN_MIN_COVERAGE`` 就认为框没落在
    脸上（头发/躯干/背景纹理），此时用 :func:`_head_band_anchors` 的候选替换，
    并在报告里留两个候选的框与覆盖率。替换不成功就原样返回——宁可让
    ``geometry.degraded`` 如实报出来，也不把兜底框冒充检测结果。

    Returns:
        ``(anchors, source, note)``。``note`` 写进 ``report["anchors"]``。
    """
    skin = face_detect.skin_mask(rgb) & fg if fg.any() else face_detect.skin_mask(rgb)
    cover = _box_skin_coverage(skin, anchors.box)
    note: Dict[str, object] = {
        "detected_source": source,
        "detected_box": [int(v) for v in anchors.box],
        "detected_skin_coverage": round(cover, 3),
    }
    if cover >= FACE_SKIN_MIN_COVERAGE:
        note["chosen"] = source
        return anchors, source, note
    band_anchors, band_note = _head_band_anchors(rgb, fg, skin=skin)
    note.update(band_note)
    note["reason"] = (
        f"detected skin coverage {cover:.3f} < {FACE_SKIN_MIN_COVERAGE}"
    )
    if band_anchors is None:
        note["chosen"] = source
        note["fallback"] = "none"
        return anchors, source, note
    band_cover = _box_skin_coverage(skin, band_anchors.box)
    note.update({
        "chosen": "head_band",
        "band_box": [int(v) for v in band_anchors.box],
        "band_skin_coverage": round(band_cover, 3),
    })
    log.info(
        "self_split: 脸框肤色覆盖率 %.2f 过低，改用头部 ROI 候选 %s（覆盖率 %.2f）"
        % (cover, band_anchors.box, band_cover)
    )
    return band_anchors, "head_band", note


def _resolve_foreground(
    image: Image.Image,
    rgb: np.ndarray,
    fg: Optional[np.ndarray],
) -> Tuple[np.ndarray, str, Dict[str, object]]:
    """确定前景画布：显式掩码 > alpha > 边框色自估（+ 孤岛过滤）。

    Returns:
        ``(mask, source, note)``。``note`` 是自估路径的可核对证据（背景色、
        保留/丢弃的连通域数量与像素数），写进报告供审计。
    """
    h, w = rgb.shape[:2]
    if fg is not None:
        arr = np.asarray(fg, dtype=bool)
        if arr.shape != (h, w):
            arr = np.array(
                Image.fromarray(arr.astype(np.uint8) * 255, "L").resize((w, h), Image.NEAREST)
            ) > 0
        return arr, "provided", {}
    if image.mode == "RGBA":
        alpha = np.array(image.convert("RGBA"))[:, :, 3]
        if alpha.any() and not alpha.all():
            return alpha > 10, "alpha", {}
    # 边框色自估：把四周边框的高频中位色当背景。
    border = np.concatenate([
        rgb[0, :, :], rgb[-1, :, :], rgb[:, 0, :], rgb[:, -1, :],
    ]).astype(np.int32)
    bg = np.median(border, axis=0)
    dist = np.sqrt(((rgb.astype(np.int32) - bg) ** 2).sum(axis=2))
    candidate = dist > FG_BORDER_TOLERANCE
    mask, note = _drop_background_islands(candidate)
    note["bg_rgb"] = [int(v) for v in bg]
    note["candidate_pixels"] = int(candidate.sum())
    note["kept_pixels"] = int(mask.sum())
    return mask, "border_color", note


def _drop_background_islands(candidate: np.ndarray) -> Tuple[np.ndarray, Dict[str, object]]:
    """只保留角色本体（最大连通域）与和它同量级的碎片，去掉文字/格子/浮标。

    为什么需要：没有学习式前景时只能按"和边框色差多少"判前景。立绘边上常有
    水印文字、文字标注、背景网格——它们和背景色差很大但**与角色不连通**，
    留着会被自有拆分当成部件（实测 demo 图上 26% 的"前景"是标注文字，它们
    还整块落在 Canny 描线带里，最终既没被任何部件认领、又拉低了归属率）。

    判定规则（按连通域）：
    * 面积 ≥ 最大连通域的 ``FG_BIG_RATIO``（25%）→ 保留（角色被切成两大块）；
    * 否则若面积 ≥ 3% 且与主体相距不超过画面对角线的 2% → 保留（断开的手/发）；
    * 其余丢弃。
    只看面积比会误留紧凑的文字块（实测 320×420 合成图上 738px 的文字占主体
    3.4%，面积规则留得住），所以面积条件必须再叠一个"离主体够近"。过滤后小于
    候选前景一半时放弃过滤（例如线稿图里角色本身就是很多碎片），避免把角色
    删掉——宁可退回旧行为，也不制造"空画布"。
    """
    if not HAS_CV2 or not candidate.any():
        return candidate, {"island_filter": "skipped"}
    num, labels, stats, _ = cv2.connectedComponentsWithStats(
        candidate.astype(np.uint8), connectivity=8)
    if num <= 2:
        return candidate, {"island_filter": "single_component"}
    areas = stats[1:, cv2.CC_STAT_AREA].astype(np.int64)
    core_label = 1 + int(np.argmax(areas))
    core_area = int(areas[core_label - 1])
    margin = max(3, int(round(np.hypot(*candidate.shape) * FG_NEAR_RATIO)))
    near = cv2.dilate(
        (labels == core_label).astype(np.uint8),
        np.ones((2 * margin + 1, 2 * margin + 1), np.uint8),
    ).astype(bool)

    keep = np.zeros(num, dtype=bool)
    keep[core_label] = True
    dropped = kept_small = 0
    for label in range(1, num):
        if label == core_label:
            continue
        area = int(stats[label, cv2.CC_STAT_AREA])
        if area >= core_area * FG_BIG_RATIO:
            keep[label] = True
            kept_small += 1
        elif area >= core_area * FG_KEEP_RATIO and near[labels == label].any():
            keep[label] = True
            kept_small += 1
        else:
            dropped += 1
    mask = keep[labels]
    if int(mask.sum()) < int(candidate.sum()) * 0.5:
        return candidate, {"island_filter": "aborted", "components": int(num - 1)}
    return mask, {
        "island_filter": "applied",
        "components": int(num - 1),
        "kept_fragments": kept_small,
        "dropped_islands": dropped,
        "core_area": core_area,
    }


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
    """在 ``free`` 上做 8 邻域连通域，返回标签图与统计（不物化每个连通域的掩码）。

    面积/包围盒用 ``connectedComponentsWithStats``，颜色均值用 ``bincount``
    一次算完：4K 画布上逐个 ``labels == label`` 会产生几百张 8.3MB 的布尔图，
    旧的实现就是这样被 OOM kill 的。
    """
    num, labels, stats, _ = cv2.connectedComponentsWithStats(
        free.astype(np.uint8), connectivity=8)
    if num <= 1:
        return labels.astype(np.int32), []
    flat = labels.ravel()
    counts = np.bincount(flat, minlength=num).astype(np.float64)
    rgb_flat = rgb.reshape(-1, 3).astype(np.float64)
    sums = np.stack([
        np.bincount(flat, weights=rgb_flat[:, ch], minlength=num) for ch in range(3)
    ], axis=1)
    comps: List[_Comp] = []
    for label in range(1, num):
        area = int(stats[label, cv2.CC_STAT_AREA])
        if area <= 0:
            continue
        x, y, bw, bh = (int(v) for v in stats[label, :4])
        mean_rgb = sums[label] / max(1.0, counts[label])
        comps.append(_Comp(label=label, area=area,
                           bbox=(x, y, x + bw - 1, y + bh - 1),
                           mean_rgb=mean_rgb))
    return labels.astype(np.int32), comps


def _merge_specks(
    labels: np.ndarray,
    comps: List[_Comp],
    min_px: int,
    face_box: Optional[Tuple[int, int, int, int]] = None,
) -> Tuple[List[_Comp], np.ndarray]:
    """把碎点连通域并进相邻的、颜色最近的连通域。

    碎点来自描线/高光在边缘带里被切出来的小岛。留着它们会让 ``eyes_left`` 之类
    的部件多出几十个 1~20px 的散点，导出后是不可见的噪点，无法绑定。

    例外：**脸框内**的碎点不并。眼白、瞳孔、嘴线本来就只有几十像素，按碎点
    并掉会让眼睛和嘴整体消失（实测合并后 eyes/mouth 两个部件为空）。

    合并通过标签 LUT 完成（``remap[label] = 目标标签``），最后一次性套到标签图
    上；这样不需要为每个连通域保留整幅掩码，4K 画布也不会炸内存。

    Returns:
        ``(合并后的连通域列表, 重映射后的标签图)``。
    """
    if not comps:
        return [], labels
    big = [c for c in comps if c.area >= min_px]
    small = [c for c in comps if c.area < min_px]
    if not small:
        return big, labels

    remap = np.arange(int(labels.max()) + 1, dtype=np.int32)
    if not big:
        # 全是碎点：合成一块，避免返回空结果。
        base = max(comps, key=lambda c: c.area)
        for c in comps:
            if c.label == base.label:
                continue
            weight = c.area / float(base.area + c.area)
            base.mean_rgb = base.mean_rgb * (1.0 - weight) + c.mean_rgb * weight
            base.area += c.area
            base.bbox = (min(base.bbox[0], c.bbox[0]), min(base.bbox[1], c.bbox[1]),
                         max(base.bbox[2], c.bbox[2]), max(base.bbox[3], c.bbox[3]))
            remap[c.label] = base.label
        return [base], remap[labels]

    kernel = np.ones((3, 3), np.uint8)
    h, w = labels.shape
    for speck in small:
        if face_box is not None and _inside_box(speck, face_box):
            big.append(speck)
            continue
        # 只在碎点的 bbox（外扩 1px）里做膨胀，找相邻的「大」连通域标签。
        y0 = max(0, speck.bbox[1] - 1)
        y1 = min(h, speck.bbox[3] + 2)
        x0 = max(0, speck.bbox[0] - 1)
        x1 = min(w, speck.bbox[2] + 2)
        crop = labels[y0:y1, x0:x1]
        own = crop == speck.label
        grown = cv2.dilate(own.astype(np.uint8), kernel).astype(bool)
        neighbour_labels = np.unique(crop[grown & ~own])
        best: Optional[_Comp] = None
        best_cost = float("inf")
        for lab in neighbour_labels.tolist():
            if lab <= 0 or lab == speck.label:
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
        weight = speck.area / float(best.area + speck.area)
        best.mean_rgb = best.mean_rgb * (1.0 - weight) + speck.mean_rgb * weight
        best.area += speck.area
        best.bbox = (min(best.bbox[0], speck.bbox[0]), min(best.bbox[1], speck.bbox[1]),
                     max(best.bbox[2], speck.bbox[2]), max(best.bbox[3], speck.bbox[3]))
        remap[speck.label] = best.label
    return big, remap[labels]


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
    max_iters: int = 64,
) -> Dict[str, np.ndarray]:
    """把边缘带里未归属的前景像素按最近邻补回某个部件。

    原理：给每个部件一个整数编号，在编号图上反复做 3×3 最大值膨胀——未归属
    像素取邻域里已归属的编号，直到填满或达到迭代上限。描线带宽只有 1~2px，
    实际 1~2 轮就收敛；上限只是为了兜住"整块落在线稿/文字笔画里、没有连通的
    已归属邻居"的前景（这类像素在旧实现里会一直停在未归属，拖低归属率）。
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


def _waist_from_clothing(rgb: np.ndarray, fg: np.ndarray, chin_y: int,
                         fg_bottom: int, mid_x: float) -> Optional[int]:
    """身体中轴的服装换色行（上衣→下装）当作腰线；拿不到返回 ``None``。

    只在中轴一条窄带里看颜色，避免被外伸的手臂/裙摆影响；要求换色后**持续**
    保持新颜色（≥60% 的行），否则（印花、口袋、阴影）不算腰线。
    """
    span = max(1, int(fg_bottom) - int(chin_y))
    lo = int(chin_y) + int(span * 0.12)
    hi = int(chin_y) + int(span * 0.62)
    if hi <= lo + 8:
        return None
    half = max(6, int(rgb.shape[1] * 0.04))
    x0 = max(0, int(mid_x) - half)
    x1 = min(rgb.shape[1], int(mid_x) + half)
    colors: List[Optional[np.ndarray]] = []
    for y in range(lo, hi + 1):
        band = rgb[y, x0:x1].astype(np.float32)
        mask = fg[y, x0:x1]
        colors.append(band[mask].mean(axis=0) if int(mask.sum()) >= 3 else None)
    torso = [c for c in colors[:8] if c is not None]
    if len(torso) < 4:
        return None
    base = np.median(np.asarray(torso), axis=0)
    differs = [c is not None and float(np.linalg.norm(c - base)) > 45.0 for c in colors]
    run = 0
    for i, hit in enumerate(differs):
        run = run + 1 if hit else 0
        if run >= 4:
            cut = lo + i - 3
            tail = differs[i - 3:]
            if sum(tail) < 0.6 * len(tail):
                return None
            return cut
    return None


class _Geometry:
    """从脸框/眼/嘴锚点与前景范围推出的几何先验（全部相对图幅）。"""
    def __init__(self, anchors: "face_detect.FaceAnchors", fg: np.ndarray,
                 rgb: Optional[np.ndarray] = None) -> None:
        h, w = fg.shape
        self.width = w
        self.height = h
        self.box = tuple(int(v) for v in anchors.box)
        fx0, fy0, fx1, fy1 = self.box
        self.face_h = max(1, fy1 - fy0)
        self.face_w = max(1, fx1 - fx0)
        self.eye_y = float(anchors.eye_mid[1])
        self.eye_gap = max(1.0, float(anchors.eye_distance))
        # 图像左右（不是角色左右）：``_assign_part`` 也是按 ``cx < mid_x`` 分左右。
        self.eye_x_left = float(min(anchors.right_eye[0], anchors.left_eye[0]))
        self.eye_x_right = float(max(anchors.right_eye[0], anchors.left_eye[0]))
        self.mouth_y = float(anchors.mouth_mid[1])
        self.nose_x = float(anchors.nose[0])
        self.nose_y = float(anchors.nose[1])
        self.chin_y = fy1 + int(self.face_h * 0.18)
        self.mid_x = (fx0 + fx1) / 2.0

        rows = np.where(fg.any(axis=1))[0]
        self.fg_top = int(rows.min()) if rows.size else 0
        self.fg_bottom = int(rows.max()) if rows.size else h - 1
        self.body_h = max(1, self.fg_bottom - self.fg_top)

        # 腰线：优先取"身体中轴的服装换色行"（上衣→下装），拿不到才按头身比自适应插值。
        # 5~7 头身标准立绘（head_ratio≈0.11~0.15）腰在 chin + 0.30*lower_h（≈45% 身位）；
        # Q 版角色（head_ratio≥0.22）腰在 chin + 0.42*lower_h（≈58% 身位）。
        head_ratio = float(self.face_h) / float(self.body_h)
        waist_frac = float(np.clip(0.30 + (head_ratio - 0.14) * 1.25, 0.28, 0.43))
        self.waist_y = self.chin_y + int((self.fg_bottom - self.chin_y) * waist_frac)
        if rgb is not None:
            found = _waist_from_clothing(rgb, fg, self.chin_y, self.fg_bottom, self.mid_x)
            # 只接受"比比例公式更靠上"的换色行：公式偏低时（下装被算成上衣）换色行
            # 会明显在上面；而把腰线往下挪一截没有任何证据支撑，宁可不改。
            if found is not None and int(found) < self.waist_y - int(0.03 * self.body_h):
                self.waist_y = int(found)
                self.waist_source = "clothing_boundary"
            else:
                self.waist_source = "proportion"
        else:
            self.waist_source = "proportion"

        # 腿部/躯干中轴半宽：站立角色的双腿落在中轴窄带内，外侧垂下的小臂、手与外套袖子
        # 落在带外，不能仅凭 cy >= waist_y 误划进腿或配饰。
        self.leg_zone_half_w = min(
            max(self.face_w * 0.78, self.body_h * 0.095),
            self.body_h * 0.145,
        )

        # 自适应发色/肤色原型：从头顶发冠区与中下脸区实测采样，避免硬编码蓝/黑发
        # 导致蜜桃粉/金发/银发/紫发漏识别或并入脸部。
        self.hair_rgb: Optional[np.ndarray] = None
        self.skin_rgb: Optional[np.ndarray] = None
        if rgb is not None:
            crown_y0 = self.fg_top
            crown_y1 = min(h, max(self.fg_top + 4, fy0 + int(self.face_h * 0.14)))
            crown_x0 = max(0, fx0 - int(self.face_w * 0.80))
            crown_x1 = min(w, fx1 + int(self.face_w * 0.80))
            if crown_y1 > crown_y0 and crown_x1 > crown_x0:
                c_fg = fg[crown_y0:crown_y1, crown_x0:crown_x1]
                if int(c_fg.sum()) >= 60:
                    c_px = rgb[crown_y0:crown_y1, crown_x0:crown_x1][c_fg].astype(np.float32)
                    c_lum = 0.299 * c_px[:, 0] + 0.587 * c_px[:, 1] + 0.114 * c_px[:, 2]
                    valid_c = c_px[c_lum > 18.0]
                    if len(valid_c) >= 40:
                        self.hair_rgb = np.median(valid_c, axis=0)

            sk_y0 = max(0, int(round(self.eye_y + self.face_h * 0.14)))
            sk_y1 = min(h, fy1)
            sk_x0 = max(0, int(round(self.mid_x - self.face_w * 0.30)))
            sk_x1 = min(w, int(round(self.mid_x + self.face_w * 0.30)))
            if sk_y1 > sk_y0 and sk_x1 > sk_x0:
                patch = rgb[sk_y0:sk_y1, sk_x0:sk_x1]
                s_mask = face_detect.skin_mask(patch) & fg[sk_y0:sk_y1, sk_x0:sk_x1]
                if int(s_mask.sum()) >= 30:
                    self.skin_rgb = np.median(patch[s_mask].astype(np.float32), axis=0)

    def matches_crown_hair(self, rgb: np.ndarray) -> bool:
        """颜色是否匹配本角色头顶发冠色（且比脸部核心肤色更接近发色）。"""
        if self.hair_rgb is None:
            return False
        col = np.asarray(rgb[:3], dtype=np.float32)
        d_hair = float(np.linalg.norm(col - self.hair_rgb))
        if d_hair > 42.0:
            return False
        if self.skin_rgb is not None:
            d_skin = float(np.linalg.norm(col - self.skin_rgb))
            if d_skin <= d_hair + 8.0:
                return False
        return True

    def near_eye_anchor(self, comp: _Comp) -> bool:
        """眼部连通域的尺寸与位置合理性约束（防止整块浅白脸颊皮肤被标成眼白）。"""
        x0, y0, x1, y1 = comp.bbox
        bw = x1 - x0 + 1
        bh = y1 - y0 + 1
        cy = 0.5 * (y0 + y1)
        face_area = float(self.face_w * self.face_h)
        if comp.area > face_area * 0.085:
            return False
        if bw > self.face_w * 0.46 or bh > self.face_h * 0.42:
            return False
        if abs(cy - self.eye_y) > max(self.eye_gap * 0.58, self.face_h * 0.24):
            return False
        return True

    def in_eye_socket_core(self, comp: _Comp) -> bool:
        """位于左/右眼窝核心区且未向上延伸至额顶发冠（准确捕获彩色动漫虹膜而不吞长刘海）。"""
        if not self.near_eye_anchor(comp):
            return False
        x0, y0, x1, y1 = comp.bbox
        cx = 0.5 * (x0 + x1)
        cy = 0.5 * (y0 + y1)
        anchor_x = self.eye_x_left if cx < self.mid_x else self.eye_x_right
        return (
            abs(cx - anchor_x) <= self.eye_gap * 0.48
            and abs(cy - self.eye_y) <= max(self.eye_gap * 0.40, self.face_h * 0.19)
            and y0 >= self.eye_y - max(self.eye_gap * 0.52, self.face_h * 0.25)
            and y1 <= self.eye_y + max(self.eye_gap * 0.54, self.face_h * 0.26)
        )

    def in_central_mouth_zone(self, comp: _Comp) -> bool:
        """嘴部连通域必须位于嘴部锚点附近中轴带内（防颈部阴影与两侧脸颊误判为嘴）。"""
        if not self.in_mouth_band(comp):
            return False
        x0, y0, x1, y1 = comp.bbox
        cx = 0.5 * (x0 + x1)
        cy = 0.5 * (y0 + y1)
        bw = x1 - x0 + 1
        bh = y1 - y0 + 1
        return (
            abs(cx - self.mid_x) <= self.face_w * 0.25
            and abs(cy - self.mouth_y) <= max(self.face_h * 0.12, self.eye_gap * 0.26)
            and bw <= self.face_w * 0.42
            and bh <= max(8.0, self.face_h * 0.16)
            and cy >= self.eye_y + self.face_h * 0.18
        )

    def in_nose_zone(self, comp: _Comp) -> bool:
        """鼻部连通域必须落在面部中轴、鼻锚点附近的小范围内。

        不能把脸上任意小非肤色块都当鼻子：实测立绘里刘海高光条（额头）
        与颈侧红色发带会被误标成 nose，拼成 4 块碎片；真正的鼻子只在
        两眼与嘴之间的中轴窄带内。
        """
        x0, y0, x1, y1 = comp.bbox
        cx = 0.5 * (x0 + x1)
        cy = 0.5 * (y0 + y1)
        return (
            abs(cx - self.mid_x) <= self.face_w * 0.16
            and abs(cy - self.nose_y) <= self.face_h * 0.16
            and (x1 - x0 + 1) <= self.face_w * 0.22
            and (y1 - y0 + 1) <= self.face_h * 0.14
        )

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

    def in_brow_band(self, comp: _Comp) -> bool:
        """眉带：眼线上方 0.2~0.9 个眼间距之间（不要整个额头）。

        上界 0.9 而不是 ``above_eye_band`` 的 0.45：眉毛贴近眼睛是常态（真实
        立绘上眉底距眼线常只有 0.3 个眼间距），0.45 会把它判成眼睛；下界 0.2
        则挡掉贴着眼线的那一行眼框描线。
        """
        _, y0, _, y1 = comp.bbox
        return (y0 >= self.eye_y - self.eye_gap * 0.75
                and y1 <= self.eye_y - self.eye_gap * 0.2)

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
    crown_hair = geo.matches_crown_hair(rgb)
    # 浅色中性面料（白衬衫/白袜，允许轻微冷蓝偏色）不是发色：
    # 只有「蓝通道主导且非浅色」或「与头顶发冠色匹配」才算头发。
    # 否则白衬衫的平均色 (229,224,246) 会因 B-R=17 被误判成发色，
    # 整块上衣并入 hair_back，clothes_top 只剩领口/袖口碎片。
    comp.hair = (_is_hair(rgb) and not comp.light) or crown_hair
    # 若该块颜色显著更贴近头顶发冠色而非脸部核心肤色（例如蜜桃粉/浅金发），
    # 不允许再按肤色并入脸部。
    if crown_hair and comp.skin:
        comp.skin = False

    cy = (comp.bbox[1] + comp.bbox[3]) / 2.0
    cx = (comp.bbox[0] + comp.bbox[2]) / 2.0
    on_face = geo.on_face(comp)
    starts_in_head = comp.bbox[1] <= geo.chin_y
    face_area = float(geo.face_w * geo.face_h)

    # ---- 五官先判：眼白/瞳孔比整块头发小得多，且必须在脸框内 ----
    if on_face:
        # 眉毛必须先于眼睛判：``in_eye_band`` 的眼带是「眼线 ±0.75 眼间距」，
        # 而眉毛正常就长在眼线上方 0.3~0.6 个眼间距处，落在同一条带里。按原来的
        # 顺序（先眼带、后眉）整条眉毛会被并进 eyes_left/right，眉毛层只剩眼线那一行
        # （实测自生成素材：眉 27px、位置在 y=202 的眼线，与真值 precision 0）。
        # 判据要**横向**细长（``elongated`` 是纵向的，别拿反）：刘海碎片同样又暗又宽，
        # 但它落在眉毛上方那条额头带里，由 ``in_brow_band`` 的上界挡掉。
        bw = comp.bbox[2] - comp.bbox[0] + 1
        bh = comp.bbox[3] - comp.bbox[1] + 1
        if (comp.ink and geo.in_brow_band(comp) and comp.area < face_area * 0.04
                and bw >= 1.6 * bh):
            comp.part, comp.reason = "eyebrows", "眉带内横向细长暗块"
            return
        if (comp.light and not comp.skin and geo.in_eye_band(comp)
                and geo.near_eye_anchor(comp)):
            comp.part = "eyes_left" if cx < geo.mid_x else "eyes_right"
            comp.reason = "眼带内浅色连通域（眼白）"
            return
        if (comp.ink and geo.in_eye_band(comp) and geo.near_eye_anchor(comp)):
            comp.part = "eyes_left" if cx < geo.mid_x else "eyes_right"
            comp.reason = "眼带内墨线（睫毛/瞳孔）"
            return
        # 动漫彩色虹膜（蓝/绿/紫/琥珀等）既非白眼白也非黑墨线，只要完整落在眼窝核心内
        # 且未延伸至额顶刘海，必须在 nose / hair 规则之前直接归入 eyes_left/right，
        # 防止虹膜渗入 hair_back（转头时从脸颊滑出幽灵眼）或误标为 nose。
        if (not comp.skin and geo.in_eye_band(comp) and geo.in_eye_socket_core(comp)):
            comp.part = "eyes_left" if cx < geo.mid_x else "eyes_right"
            comp.reason = "眼窝核心内彩色虹膜/高光"
            return
        if comp.ink and geo.in_central_mouth_zone(comp) and comp.area < face_area * 0.025:
            comp.part, comp.reason = "mouth", "嘴带内小连通域"
            return
        # 有色的嘴（深红/深粉）不是"墨线"，但同样只能落在中轴嘴带里。原来这条
        # 只认墨线，彩色的嘴会一路掉到"脸内细小非肤色块"被标成 nose（实测生成
        # 素材：嘴 213px 变成 nose，mouth 层直接缺失）。判据要带**暖色**这一条：
        # 只放宽成"嘴带内的小块"会把 demo 立绘上 783px 的下巴阴影吃进嘴层。
        r, g, b = (float(v) for v in comp.mean_rgb[:3])
        if (geo.in_central_mouth_zone(comp) and comp.area < face_area * 0.025
                and not comp.skin
                and r >= g + 18 and r >= b + 18):
            comp.part, comp.reason = "mouth", "嘴带内暖色小块（非墨线）"
            return
        # 发色块不能当鼻子：刘海被描线切成一条横带时，它落在脸框内、面积又小，
        # 原来会一路掉到这里被命名 nose（实测自生成素材：1221px 的额头刘海带
        # 变成 nose，且它在 face 掩码之外，质量门直接报 features_in_face 缺陷）。
        if (comp.area < face_area * 0.02 and not comp.hair and not comp.skin
                and geo.in_nose_zone(comp)):
            comp.part, comp.reason = "nose", "鼻区中轴细小非肤色块"
            return

    # ---- 头发：长发会一直垂到腰线以下，若先按 y 分带会被算成衣服 ----
    if comp.hair and not comp.skin and (
        starts_in_head or (crown_hair and comp.bbox[1] <= geo.chin_y + geo.face_h * 0.45)
    ):
        overlaps_brow = (
            comp.bbox[1] <= geo.box[1] + geo.face_h * 0.35
            and comp.bbox[2] >= geo.box[0] - geo.face_w * 0.15
            and comp.bbox[0] <= geo.box[2] + geo.face_w * 0.15
        )
        comp.part = "hair_front" if overlaps_brow else "hair_back"
        comp.reason = "发色连通域压住脸框上缘" if overlaps_brow else "发色连通域"
        return

    # ---- 皮肤：脸 / 脖子 / 手臂 / 腿 ----
    body_span = max(1, geo.fg_bottom - geo.fg_top)
    lat = abs(cx - geo.mid_x)
    knee_guard_y = geo.fg_bottom - body_span * 0.28
    if comp.skin:
        # 脸部肤色必须位于脸框内或紧贴脸中轴，避免外侧浅色双马尾高光丝或金色肩甲并入 face。
        if cy <= geo.chin_y and (
            on_face or (lat <= geo.face_w * 0.62 and comp.bbox[1] >= geo.box[1] - geo.face_h * 0.15)
        ):
            comp.part, comp.reason = "face", "脸框内肤色"
            return
        # 位于头区高度但落在脸框上方（如蜜桃粉/浅金刘海高光）或脸框外侧（双马尾高光丝）的浅暖色块归为头发。
        if cy <= geo.chin_y:
            if lat > geo.face_w * 0.62:
                comp.part, comp.reason = "hair_back", "头区外侧浅暖高光（双马尾/侧发）"
            else:
                comp.part, comp.reason = "hair_front", "额顶上方浅暖发色高光"
            return
        # 脖子仅限下巴正下方中轴带内，且起点不得高于眼线，防止额顶高光或宽肩甲误并入 neck。
        if (cy >= geo.mouth_y and comp.bbox[1] >= geo.eye_y
                and cy <= geo.chin_y + geo.face_h * 0.35 and lat <= geo.face_w * 0.48):
            comp.part, comp.reason = "neck", "下巴下方中轴肤色"
            return
        # 垂过腰线的外侧裸露小臂与手（如短袖垂臂立绘）：重心虽可略低于腰线，
        # 但横向位于腿部中轴带外，绝不能误归为 legs/thigh。
        is_outer_arm = (
            cy < knee_guard_y
            and (
                lat > geo.leg_zone_half_w
                or (comp.bbox[1] < geo.waist_y and lat > geo.leg_zone_half_w * 0.68)
            )
        )
        if cy < geo.waist_y or is_outer_arm:
            if (comp.area < body_span ** 2 * 0.0085
                    and lat > geo.leg_zone_half_w * 0.65
                    and not geo.elongated(comp, 1.8)):
                comp.part, comp.reason = "hands", "外侧小块肤色（手）"
                return
            comp.part, comp.reason = "arms", "上身/外侧肤色（手臂）"
            return
        comp.part, comp.reason = "legs", "腰线以下中轴肤色"
        return

    # ---- 非肤色：下巴/上颈中轴阴影绝不归入 hair_back（否则低头/转头时下巴与衣领间出现黑缝）----
    if (not comp.hair and lat <= geo.face_w * 0.46
            and comp.bbox[1] >= geo.eye_y + geo.face_h * 0.15
            and comp.bbox[3] <= geo.chin_y + geo.face_h * 0.35
            and cy >= geo.mouth_y):
        if cy <= geo.box[3] + geo.face_h * 0.04:
            comp.part, comp.reason = "face", "下颌/下巴阴影归脸"
        else:
            comp.part, comp.reason = "neck", "下巴下方颈影归颈"
        return

    # ---- 非肤色：头区发饰/兽耳先拦截，绝不能误归进手臂或上衣 ----
    if cy <= geo.chin_y and comp.bbox[3] <= geo.chin_y + geo.face_h * 0.25:
        overlaps_brow = (
            comp.bbox[1] <= geo.box[1] + geo.face_h * 0.35
            and comp.bbox[2] >= geo.box[0] - geo.face_w * 0.15
            and comp.bbox[0] <= geo.box[2] + geo.face_w * 0.15
        )
        comp.part = "hair_front" if overlaps_brow else "hair_back"
        comp.reason = "头区非肤色（兽耳/发饰/刘海暗部）"
        return

    # ---- 非肤色：脚部 / 袜 / 衣袖 / 上衣 / 尾巴 / 下装 ----
    band = max(8, int(body_span * 0.08))
    if comp.bbox[1] >= geo.fg_bottom - band and comp.area < body_span ** 2 * 0.025 and lat <= geo.leg_zone_half_w * 1.15:
        comp.part, comp.reason = "footwear", "最底部中轴小连通域（鞋）"
        return
    # 袜子必须落在腿部中轴带内且位于下肢小腿区，避免腰臀外侧白色狐尾或裙边蕾丝误判为 legwear。
    sock_y_floor = geo.waist_y + (geo.fg_bottom - geo.waist_y) * 0.34
    if (comp.light and cy >= sock_y_floor and lat <= geo.leg_zone_half_w * 1.05
            and lat > geo.face_w * 0.16):
        comp.part, comp.reason = "legwear", "下肢中轴带浅色（袜）"
        return
    # 外套/开衫长袖可能垂过腰线，只要起于腰线之上、横向在躯干带外且未拖至小腿，仍归为 arms。
    sleeve_hanging = (
        comp.bbox[1] < geo.waist_y
        and comp.bbox[3] < geo.fg_bottom - body_span * 0.24
        and lat > geo.leg_zone_half_w * 0.85
    )
    if cy < geo.waist_y or sleeve_hanging:
        if lat > max(geo.face_w * 0.95, geo.leg_zone_half_w * 0.92) or (
            lat > geo.leg_zone_half_w * 0.68 and geo.elongated(comp, 2.0)
        ):
            comp.part, comp.reason = "arms", "身体外侧/细长非肤色（衣袖）"
            return
        comp.part, comp.reason = "clothes_top", "腰线以上中轴非肤色"
        return
    outer_reach = max(abs(comp.bbox[0] - geo.mid_x), abs(comp.bbox[2] - geo.mid_x))
    tail_y_floor = geo.waist_y + (geo.fg_bottom - geo.waist_y) * 0.12
    if (comp.bbox[1] >= geo.waist_y and cy >= tail_y_floor
            and comp.area >= body_span ** 2 * 0.010
            and outer_reach > max(geo.face_w * 1.45, geo.leg_zone_half_w * 1.55)):
        comp.part, comp.reason = "tail", "腰线以下远外侧大型兽尾轮廓"
        return
    if lat > max(geo.face_w * 1.15, geo.leg_zone_half_w * 1.35):
        # 下半身远外侧独立毛绒/小型侧延块（如披风角/挂饰）不混入腿或袜。
        comp.part, comp.reason = "accessories", "腰线以下远外侧非肤色"
        return
    comp.part, comp.reason = "clothes_bottom", "腰线以下中轴非肤色"


def _collect_parts(
    comps: List[_Comp],
    shape: Tuple[int, int],
    labels: np.ndarray,
) -> Dict[str, np.ndarray]:
    """把连通域按部件名合并成掩码表（只保留非空部件）。

    掩码按连通域的 bbox 从标签图切片生成：只为需要导出的部件申请整幅画布，
    4K 下也只有部件数量级的内存，而不是「连通域数量 × 整幅」。
    """
    parts: Dict[str, np.ndarray] = {}
    h, w = shape
    for comp in comps:
        name = comp.part or "accessories"
        x0, y0, x1, y1 = comp.bbox
        y0, x0 = max(0, int(y0)), max(0, int(x0))
        y1, x1 = min(h - 1, int(y1)), min(w - 1, int(x1))
        if y1 < y0 or x1 < x0:
            continue
        crop = labels[y0:y1 + 1, x0:x1 + 1] == comp.label
        if not crop.any():
            continue
        canvas = parts.get(name)
        if canvas is None:
            canvas = np.zeros(shape, dtype=bool)
            parts[name] = canvas
        canvas[y0:y1 + 1, x0:x1 + 1] |= crop
    return {name: mask for name, mask in parts.items() if mask.any()}


# ------------------------------------------------------------ face features


def _carve_face_features(
    parts: Dict[str, np.ndarray],
    rgb: np.ndarray,
    geo: "_Geometry",
    fg: np.ndarray,
) -> Dict[str, np.ndarray]:
    """按锚点区域从脸上补切五官（双眼 / 眉毛 / 嘴）。

    为什么需要：连通域法要求「部件被描线切开」。平涂脸上的描线很淡，眼白与
    肤色也常常直接相连，于是眼/嘴和脸落在同一个连通域里，整块被标成
    ``face``——导出后没有眼睛和嘴的层，表情绑定无从下手（实测 demo 图上
    ``self_split`` 有眼无嘴，去掉学习式前景后连眼也没有）。

    做法：以脸核心肤色为参照，在锚点推出的椭圆/矩形区域里挑出「明显不是
    肤色」的像素（色差超阈值，或明度比肤色低一截——淡嘴线只有明度差），
    按左右/器官归位后从 ``face`` 里扣掉，保证部件互不重叠。
    阈值和最小像素数都是保守值：宁可判不出，也不把皮肤切进眼睛——那样导出
    层的脸会出现洞，比缺一层更糟。

    Returns:
        新的 ``parts``（不修改入参）；没有可切证据时原样返回。
    """
    face = parts.get("face")
    if face is None or int(face.sum()) < 200 or not HAS_CV2:
        return parts

    skin_rgb, skin_lum = _skin_reference(rgb, face)
    if skin_rgb is None:
        return parts
    rgb_f = rgb.astype(np.float32)
    dist = np.sqrt(((rgb_f - skin_rgb.astype(np.float32)) ** 2).sum(axis=2))
    lum = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype(np.float32)
    skin_rb = float(skin_rgb[0]) - float(skin_rgb[2])
    # 浅白肤色下眼白与皮肤 RGB 距离常仅 25~36（略低于 38），但眼白明显更冷（R-B 低 ≥10）。
    cool_sclera = (lum >= skin_lum - 6.0) & ((rgb_f[:, :, 0] - rgb_f[:, :, 2]) < skin_rb - 10.0)
    evidence = (dist > FACE_FEATURE_DIST) | (lum < skin_lum - FACE_FEATURE_DROP) | cool_sclera

    # 已经被别的部件认领的像素（头发/描线带里已归属的）不再参与切分；但脸内
    # 已归属的 "face"/"nose" 例外——小连通域常被并进 nose，眉毛/眼白就在其中，
    # 一刀切排除会让五官永远切不出来。
    host_names = [n for n in FACE_CARVE_HOSTS if n in parts and parts[n] is not None]
    claimed_other = np.zeros(face.shape, dtype=bool)
    for name, mask in parts.items():
        if name not in host_names:
            claimed_other |= mask
    host = np.zeros(face.shape, dtype=bool)
    for name in host_names:
        host |= parts[name]
    # 还允许"前景里没有任何部件认领"的像素参与：细描线（眼线、眉线、嘴线）整条
    # 落在 Canny 障碍带里，既不在 face 也不在任何部件上，只按 face 取会一条都切
    # 不出来（实测合成脸上眉毛 320px 只有 140px 落在 face 内，其余全在障碍带）。
    claimed_any = np.zeros(face.shape, dtype=bool)
    for mask in parts.values():
        claimed_any |= mask
    base = (host | (fg & ~claimed_any)) & ~claimed_other

    h, w = face.shape
    mid_x = geo.mid_x
    gap = geo.eye_gap
    carved: Dict[str, np.ndarray] = {}
    brow_sides: List[np.ndarray] = []
    eye_sides: Dict[str, np.ndarray] = {}
    # 发色参照：眉毛常与头发同色，但形状不同；把"与发色的距离"作为眉判定的
    # 一个证据维度，可以在刘海压住眉毛时仍挑出细线（见 _brow_candidate）。
    hair_px = [parts[n] for n in ("hair_front", "hair_back")
               if n in parts and parts[n] is not None and int(parts[n].sum()) > 50]
    hair_ref = None
    if hair_px:
        stacked = np.concatenate([rgb[m] for m in hair_px], axis=0)
        hair_ref = stacked.mean(axis=0)

    def _grab(region: np.ndarray, min_px: int, keep_largest: bool,
              elongation: float = 0.0) -> Optional[np.ndarray]:
        cand = region & evidence & base
        if int(cand.sum()) < min_px:
            return None
        num, labels, stats, _ = cv2.connectedComponentsWithStats(
            cand.astype(np.uint8), connectivity=8)
        picked = np.zeros_like(cand)
        best_area = 0
        for label in range(1, num):
            x, y, bw, bh, area = (int(v) for v in stats[label])
            if area < min_px:
                continue
            if elongation > 0 and bw < elongation * max(1, bh):
                continue
            if keep_largest and area < best_area:
                continue
            if keep_largest:
                picked = labels == label
                best_area = area
            else:
                picked |= labels == label
        return picked if picked.any() else None

    def _ellipse(cx: float, cy: float, rx: float, ry: float,
                 left: bool = False, right: bool = False) -> np.ndarray:
        region = np.zeros((h, w), dtype=np.uint8)
        cv2.ellipse(region, (int(round(cx)), int(round(cy))),
                    (max(2, int(round(rx))), max(2, int(round(ry)))), 0, 0, 360, 1, -1)
        out = region.astype(bool)
        if left:
            out &= _column_band(w, 0, mid_x)
        if right:
            out &= _column_band(w, mid_x, w)
        return out

    for side, (ax, dir_left, dir_right) in (
        ("left", (geo.eye_x_left, True, False)),
        ("right", (geo.eye_x_right, False, True)),
    ):
        name = f"eyes_{side}"
        side_cols = _side_mask(w, mid_x, dir_left)
        region = _ellipse(ax, geo.eye_y, gap * EYE_RX_RATIO, gap * EYE_RY_RATIO, dir_left, dir_right)
        # 眼内可能被高光或睫毛分成眼白 + 虹膜多个连通域，但只在眼眶垂直核心带内合并，
        # 避免把椭圆最上缘紧挨着的眉毛吃进眼掩码导致 eye_top 上移。
        socket_band = _row_band(
            h,
            int(round(geo.eye_y - gap * 0.28)),
            int(round(geo.eye_y + gap * 0.36)),
        )
        picked = _grab(region & socket_band, max(10, EYE_MIN_PX // 2), keep_largest=False)
        if picked is None or int(picked.sum()) < EYE_MIN_PX:
            picked = _grab(region, EYE_MIN_PX, keep_largest=True)
        existing = parts.get(name)
        eye_mask = picked if picked is not None else existing
        if picked is not None and existing is not None:
            eye_mask = existing | picked
        # 回收被发色/非肤色兜底误划进 hair_back 的眼窝孤立虹膜块（仅限完整落在眼窝核心内
        # 的独立连通域，绝不触碰连向额顶或耳后的真正头发），消除转头时脸颊后的“幽灵眼”。
        hb = parts.get("hair_back")
        if hb is not None and hb.any():
            socket_core = _ellipse(ax, geo.eye_y, gap * 0.42, gap * 0.36, dir_left, dir_right) & socket_band
            hb_in = hb & socket_core
            if int(hb_in.sum()) >= 12:
                n_hb, lbl_hb, st_hb, _ = cv2.connectedComponentsWithStats(hb.astype(np.uint8), connectivity=8)
                for lbl_i in range(1, n_hb):
                    bx, by, bbw, bbh, barea = (int(v) for v in st_hb[lbl_i])
                    if barea < 12 or barea > int(geo.face_w * geo.face_h * 0.08):
                        continue
                    if (by >= int(geo.eye_y - gap * 0.45) and by + bbh <= int(geo.eye_y + gap * 0.50)
                            and bbw <= int(geo.face_w * 0.42) and bbh <= int(geo.face_h * 0.36)):
                        comp_m = lbl_hb == lbl_i
                        if int((comp_m & socket_core).sum()) >= int(barea * 0.65):
                            eye_mask = comp_m if eye_mask is None else (eye_mask | comp_m)
        # 闭合眼部掩码内部空洞（如被睫毛+眼白包围但未被单阈值全命中的彩色虹膜中心/高光），
        # 保证整颗眼球完整切出，face 底图下不再残留冻结的彩色虹膜。
        if eye_mask is not None and int(eye_mask.sum()) >= 20:
            hair_front_m = parts.get("hair_front")
            allowed = region & socket_band & fg
            if hair_front_m is not None:
                allowed = allowed & ~hair_front_m
            closed = cv2.morphologyEx(
                eye_mask.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8)
            )
            cnts, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            filled = np.zeros_like(closed)
            if cnts:
                cv2.drawContours(filled, cnts, -1, 1, thickness=-1)
            # 仅填补确实非纯肤色或紧包在眼轮廓内部的像素，防止把眼外大片脸颊皮肤并入眼球
            interior_add = (filled.astype(bool) & ~eye_mask) & allowed & (
                evidence | (dist > FACE_FEATURE_DIST * 0.55)
            )
            if interior_add.any():
                eye_mask = eye_mask | interior_add
        if eye_mask is not None:
            carved[name] = eye_mask
            eye_sides[side] = eye_mask

        # 眼顶：用眼中的**眼白**定位。眉毛只有暗色、眼睛里有高亮眼白，所以"眼白
        # 最高行"比"掩码最高行"更接近真实眼顶——组件路径常把眉毛一起标成 eyes_*，
        # 用掩码顶部会把眉毛带推到眼睛上方之外，永远框不到。
        eye_top = None
        # 眼白本身常常已经被标进 eyes_*（于是不在 base 里），取眼白时要把同侧
        # 眼部件一起算进来，否则眼顶会被低估成"眼睛中段"。
        sclera_usable = base if existing is None else (base | existing)
        sclera = region & sclera_usable & evidence & (lum >= skin_lum * EYE_SCLERA_RATIO)
        if int(sclera.sum()) >= EYE_SCLERA_MIN_PX:
            ys_s, _ = np.nonzero(sclera)
            eye_top = float(ys_s.min())
        if eye_top is None and eye_mask is not None:
            ys_e, _ = np.nonzero(eye_mask & side_cols)
            if ys_e.size:
                eye_top = float(ys_e.min())

        # 眉毛：位置（眼上方）、颜色（暗于肤色、且不像发色）、形状（横向细线）、
        # 与眼睛的相对几何（同一 x 跨度、必须高于眼顶）。刘海与眉毛常常同色，
        # 所以"不像发色"只是必要条件之一，最终由形状+位置决定。
        eye_xs = None
        if eye_mask is not None:
            _, xs_e = np.nonzero(eye_mask & side_cols)
            if xs_e.size:
                eye_xs = (int(xs_e.min()), int(xs_e.max()))
        picked_brow = _brow_candidate(
            eye_top=eye_top, eye_xs=eye_xs, anchor_x=ax, eye_y=geo.eye_y, gap=gap,
            shape=(h, w), lum=lum, skin_lum=skin_lum, rgb=rgb, hair_ref=hair_ref,
            base=base, allow=existing, left=dir_left, mid_x=mid_x,
        )
        if picked_brow is not None:
            brow_sides.append(picked_brow)

    # 眉毛判定：优先保留成对眉毛；若单侧被刘海遮挡，保留清晰可见的单侧眉毛（不再双向丢弃）。
    eye_total = int(sum(int(m.sum()) for m in eye_sides.values()))
    if len(brow_sides) == 2:
        a1, a2 = int(brow_sides[0].sum()), int(brow_sides[1].sum())
        ratio = max(a1, a2) / max(1, min(a1, a2))
        total = a1 + a2
        if ratio <= BROW_SYMMETRY_RATIO and total <= max(EYE_MIN_PX, eye_total * BROW_TOTAL_EYE_RATIO):
            merged_brow = brow_sides[0] | brow_sides[1]
            if "eyebrows" in parts:
                merged_brow = merged_brow | parts["eyebrows"]
            carved["eyebrows"] = merged_brow
        else:
            # 两侧大小悬殊时保留更合理的一侧（避免连到刘海块的一侧拖垮另一侧）
            smaller = brow_sides[0] if a1 <= a2 else brow_sides[1]
            if int(smaller.sum()) <= max(EYE_MIN_PX, eye_total * BROW_TOTAL_EYE_RATIO * 0.6):
                carved["eyebrows"] = (parts["eyebrows"] | smaller) if "eyebrows" in parts else smaller
    elif len(brow_sides) == 1:
        a1 = int(brow_sides[0].sum())
        if a1 <= max(EYE_MIN_PX, eye_total * BROW_TOTAL_EYE_RATIO * 0.6):
            carved["eyebrows"] = (parts["eyebrows"] | brow_sides[0]) if "eyebrows" in parts else brow_sides[0]

    mouth_rx = min(gap * 0.42, geo.face_w * 0.23)
    # 动漫五官人中偏短，真实人脸检测器给出的 mouth_y 常比实际微笑线略偏下，
    # 因此搜索椭圆中心略上移 0.06*gap，同时上界挡在鼻尖下方、下界挡在下巴描线上方。
    mouth_cy = geo.mouth_y - gap * 0.06
    mouth_ry = min(gap * 0.32, geo.face_h * 0.16)
    mouth_region = _ellipse(geo.mid_x, mouth_cy, mouth_rx, mouth_ry)
    nose_guard = int(round(geo.eye_y + 0.46 * max(4.0, geo.mouth_y - geo.eye_y)))
    mouth_bot_cap = int(round(geo.mouth_y + max(5.0, min(gap * 0.28, geo.face_h * 0.14))))
    # 防止嘴部椭圆下缘吃进 V 形下巴描线或颈部投影：要求每个候选嘴像素正下方 k 像素处
    # 仍落在闭合脸掩码内（真正嘴唇下方必然有下巴皮肤，而下巴轮廓线正下方已是颈/衣领）。
    face_rows = np.nonzero(face.any(axis=1))[0]
    if face_rows.size > 0:
        face_bot = int(face_rows.max())
        chin_guard = min(
            mouth_bot_cap,
            max(int(round(geo.mouth_y + 3)), face_bot - max(4, int(round(geo.face_h * 0.06)))),
        )
        mouth_region &= _row_band(h, nose_guard, chin_guard)
        chin_pad = max(3, int(round(geo.face_h * 0.045)))
        if chin_pad < h:
            face_closed = cv2.morphologyEx(
                face.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8)
            ) > 0
            has_chin_below = np.zeros_like(face)
            has_chin_below[:-chin_pad, :] = face_closed[chin_pad:, :]
            guarded = mouth_region & has_chin_below
            if int(guarded.sum()) >= 12:
                mouth_region = guarded
    else:
        mouth_region &= _row_band(h, nose_guard, mouth_bot_cap)
    # 嘴周局部肤色基准：用嘴周亮肤色做参考，避免额头刘海阴影拉低全脸参考亮度导致淡微笑线漏检。
    peri_ring = _ellipse(geo.mid_x, mouth_cy, mouth_rx * 1.45, mouth_ry * 1.65) & face
    local_lum = skin_lum
    local_rg = float(skin_rgb[0]) - float(skin_rgb[1])
    if int(peri_ring.sum()) >= 24:
        local_lum = float(np.percentile(lum[peri_ring], 72))
        peri_px = rgb_f[peri_ring]
        local_rg = float(np.median(peri_px[:, 0] - peri_px[:, 1]))
    lip_warm = (rgb_f[:, :, 0] - rgb_f[:, :, 1]) > (local_rg + 12.0)

    # 嘴线多是低频的明度差或淡粉色差：先常规阈值，未命中时放宽到细嘴线阈值。
    mouth_evidence = mouth_region & (
        (lum < local_lum - FACE_FEATURE_DROP * 0.55) | lip_warm
    ) & base
    if int(mouth_evidence.sum()) < MOUTH_MIN_PX:
        # 淡色二次元细微笑线：相对嘴周肤色有轻微明度下降或唇色红度偏移
        mouth_evidence = mouth_region & (
            (lum < local_lum - max(7.0, FACE_FEATURE_DROP * 0.35))
            | (dist > FACE_FEATURE_DIST * 0.65)
            | lip_warm
        ) & base
    mouth = None
    max_mouth_area = max(60, int(geo.face_w * geo.face_h * 0.035))
    max_mouth_h = max(8, int(round(geo.face_h * 0.16)))
    if int(mouth_evidence.sum()) >= max(6, MOUTH_MIN_PX // 2):
        num, labels, stats, _ = cv2.connectedComponentsWithStats(
            mouth_evidence.astype(np.uint8), connectivity=8)
        best, best_area = -1, 0
        min_mouth = max(6, MOUTH_MIN_PX // 2)
        for label in range(1, num):
            x, y, bw, bh, area = (int(v) for v in stats[label][:5])
            # 排除过高竖条（如垂直阴影）或吃进颈影的超大块
            if not (area >= min_mouth and area <= max_mouth_area
                    and bh <= max_mouth_h and bw >= bh * 0.8 and area > best_area):
                continue
            # 嘴必须在脸中轴附近且位于鼻下/下半脸；否则脸颊腮红/下眼睑阴影
            # 面积更大时会把它们误当成嘴（实测嘴被换成一个 392px 的左脸颊块）。
            cx_c = x + bw / 2.0
            cy_c = y + bh / 2.0
            if abs(cx_c - geo.mid_x) > geo.face_w * 0.18:
                continue
            if cy_c < geo.eye_y + (geo.mouth_y - geo.eye_y) * 0.72:
                continue
            best, best_area = label, area
        if best > 0:
            mouth = labels == best
    if mouth is not None:
        carved["mouth"] = (parts["mouth"] | mouth) if "mouth" in parts else mouth

    if not carved:
        return parts

    out = dict(parts)
    out.update(carved)
    # 五官之间按「嘴 > 眉 > 眼」去重：眉带与眼椭圆在眼角处本来就会重叠几个
    # 像素，重叠会让导出层重复叠色。
    assigned = np.zeros_like(face)
    for name in ("mouth", "eyebrows", "eyes_left", "eyes_right"):
        if name in out:
            kept = out[name] & ~assigned
            if kept.any():
                out[name] = kept
                assigned |= kept
            else:
                out.pop(name)
    # 切出去的像素必须从宿主部件与 hair_back 里扣掉，否则同一像素同时属于脸/后发和眼。
    for name in (*host_names, "hair_back"):
        if name not in out:
            continue
        remaining = out[name] & ~assigned
        if remaining.any():
            out[name] = remaining
        else:
            out.pop(name, None)
    return out


def _recover_small_eye_pair(
    parts: Dict[str, np.ndarray], rgb: np.ndarray, geo: "_Geometry", fg: np.ndarray,
) -> Dict[str, np.ndarray]:
    """Recover paired ink regions when a small head-band estimate lands on cheeks.

    Use the original pixels. An enlarged full silhouette can move elbows and
    wrists. Do not replace asymmetric expressions or a confidently detected eye.
    """
    face = parts.get("face")
    w, h = geo.face_w, geo.face_h
    if face is None or not 24 <= w <= 64 or not 28 <= h <= 96 or face.sum() < 200:
        return parts
    lum = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    skin = float(np.percentile(lum[face], 75))
    if skin < 160:
        return parts
    ink = (lum < min(145., skin * .55)) & fg
    names = ("eyes_left", "eyes_right")
    for name in names:
        old = parts.get(name)
        if old is not None and np.count_nonzero(old & ink) >= max(5, old.sum() * .18):
            return parts

    # Estimate a band independently on each side. Vertical hair strands have
    # dark pixels but lack a broad, bounded maximum surrounded by lighter rows.
    mid = round(geo.mid_x)
    y0 = max(0, round(geo.eye_y - h * .45))
    y1 = min(ink.shape[0], round(geo.eye_y + h * .21))
    pair = []
    for sign in (-1, 1):
        a, b = sorted((mid + sign * round(w * .12), mid + sign * round(w * .61)))
        if a < 0 or b > ink.shape[1] or y1 <= y0:
            return parts
        counts = ink[y0:y1, a:b].sum(axis=1)
        lo = hi = int(np.argmax(counts))
        if counts[lo] < .22 * w:
            return parts
        while lo and counts[lo - 1] >= w * .13:
            lo -= 1
        while hi + 1 < len(counts) and counts[hi + 1] >= w * .13:
            hi += 1
        if lo == 0 or hi == len(counts) - 1 or not w * .13 <= hi - lo + 1 <= w * .42:
            return parts
        top, bottom = y0 + lo, y0 + hi + 1
        region = ink[top:bottom, a:b].astype(np.uint8)
        _, labels, stats, _ = cv2.connectedComponentsWithStats(region, connectivity=8)
        best = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
        x, y, bw, bh, area = map(int, stats[best])
        if area < w * w * .034 or not .18 * w <= bw <= .49 * w or bh < .13 * w:
            return parts
        contour = cv2.convexHull(cv2.findNonZero((labels == best).astype(np.uint8)))
        filled = cv2.fillConvexPoly(np.zeros_like(region), contour, 1).astype(bool)
        mask = np.zeros_like(face)
        mask[top:bottom, a:b] = filled
        if np.count_nonzero(mask & face) < .32 * mask.sum():
            return parts
        pair.append((mask, a + x + bw / 2, top + y + bh / 2))

    (left, lx, ly), (right, rx, ry) = pair
    if (abs(ly - ry) > w * .12 or abs((lx + rx) / 2 - mid) > w * .12
            or not w * .37 <= rx - lx <= w * .89
            or not .5 <= left.sum() / right.sum() <= 2.):
        return parts
    # Preserve the original partition exactly outside the eye correction.
    hosts = ("face", "hair_front", "hair_back", *names)
    allowed = np.zeros_like(face)
    for key in hosts:
        if key in parts:
            allowed |= parts[key]
    cut = left | right
    if (cut & ~allowed).any():
        return parts
    out = dict(parts)
    for name in names:
        if name in parts:
            out["face"] = out["face"] | parts[name]
    for key in hosts[:3]:
        if key in out:
            kept = out[key] & ~cut
            if kept.any():
                out[key] = kept
            else:
                out.pop(key)
    out.update(zip(names, (left, right)))
    return out


def _carve_uniform_sleeves(
    parts: Dict[str, np.ndarray],
    fg: np.ndarray,
    geo: "_Geometry",
) -> Dict[str, np.ndarray]:
    """当纯色开衫/毛衣无袖笼描线时，将外展袖管从过宽的 clothes_top 中沿肩-腋线切入 arms。

    仅在该侧 arms 像素极少（< 上衣面积 8%）且 clothes_top 横向远超躯干自然半宽时触发，
    对已有袖笼分界的角色零干扰。
    """
    ct = parts.get("clothes_top")
    if ct is None or int(ct.sum()) < 400:
        return parts
    ys, xs = np.nonzero(ct)
    if xs.size == 0:
        return parts
    ty0, ty1 = int(ys.min()), int(ys.max())
    tx0, tx1 = int(xs.min()), int(xs.max())
    th = max(1, ty1 - ty0 + 1)
    ct_area = int(ct.sum())

    # 躯干参考半宽：优先由下装/裙腰宽度交叉约束，避免把宽开衫袖管算成躯干
    torso_hw = min(geo.face_w * 0.56, geo.leg_zone_half_w * 1.02)
    cb = parts.get("clothes_bottom")
    if cb is not None and int(cb.sum()) >= 300:
        _cys, cxs = np.nonzero(cb)
        if cxs.size:
            cb_hw = 0.5 * float(np.percentile(cxs, 92) - np.percentile(cxs, 8))
            if 0.35 * geo.face_w <= cb_hw <= 1.20 * geo.leg_zone_half_w:
                torso_hw = min(torso_hw, cb_hw * 0.92)

    arms = parts.get("arms")
    if arms is None:
        arms = np.zeros_like(ct)
    else:
        arms = arms.copy()
    ct_new = ct.copy()
    h, w = ct.shape
    yy, xx = np.ogrid[:h, :w]
    changed = False

    for side_sign in (-1.0, 1.0):
        side_mask = (xx < geo.mid_x) if side_sign < 0 else (xx >= geo.mid_x)
        side_arm_px = int((arms & side_mask).sum())
        side_reach = (geo.mid_x - tx0) if side_sign < 0 else (tx1 - geo.mid_x)
        if side_arm_px >= int(ct_area * 0.08):
            continue
        if side_reach <= max(torso_hw * 1.38, geo.leg_zone_half_w * 1.10):
            continue
        # 在肩点（上缘内缩）→ 腋下凹口（中部外缘）构造平滑解剖袖笼斜线
        x_shoulder = geo.mid_x + side_sign * (torso_hw * 0.78)
        x_armpit = geo.mid_x + side_sign * (torso_hw * 1.00)
        # 在 [0.78, 1.18] * torso_hw 区间扫描 clothes_top 下缘最高点作为真实腋下谷点
        best_armpit_x = x_armpit
        best_bot_y = ty1 + 1
        col_lo = int(round(min(geo.mid_x + side_sign * torso_hw * 0.78, geo.mid_x + side_sign * torso_hw * 1.18)))
        col_hi = int(round(max(geo.mid_x + side_sign * torso_hw * 0.78, geo.mid_x + side_sign * torso_hw * 1.18)))
        col_lo = max(0, col_lo)
        col_hi = min(w - 1, col_hi)
        for col in range(col_lo, col_hi + 1):
            col_ys = np.nonzero(ct[ty0:ty1 + 1, col])[0]
            if col_ys.size >= 8:
                bot_y = ty0 + int(col_ys.max())
                if bot_y < best_bot_y:
                    best_bot_y = bot_y
                    best_armpit_x = float(col)
        if best_bot_y < ty1 - int(th * 0.08):
            x_armpit = best_armpit_x
        y_armpit = ty0 + 0.55 * th
        # 逐行计算袖笼分界线（上方略靠内，腋下及以下垂直切出外展袖筒）
        t_row = np.clip((yy.astype(np.float32) - ty0) / max(1.0, y_armpit - ty0), 0.0, 1.0)
        seam_x = x_shoulder + (x_armpit - x_shoulder) * t_row
        outboard = (xx < seam_x) if side_sign < 0 else (xx > seam_x)
        sleeve = ct_new & outboard & side_mask
        if int(sleeve.sum()) >= max(300, int(ct_area * 0.04)):
            ct_new &= ~sleeve
            arms |= sleeve
            changed = True

    if not changed:
        return parts
    out = dict(parts)
    if ct_new.any():
        out["clothes_top"] = ct_new
    else:
        out.pop("clothes_top", None)
    out["arms"] = arms
    return out


def _promote_protruding_tail(
    parts: Dict[str, np.ndarray],
    geo: "_Geometry",
) -> Dict[str, np.ndarray]:
    """边缘归属合并后的两项几何收尾：

    1. 将 ``accessories`` 中位于腰线以下、远超腿带外侧的大型连通块提升为独立 ``tail`` 层
       （解决多色阶/描线在连通域阶段将毛绒兽尾拆成多块导致未命中单块面积阈值的问题）；
    2. 将 ``hair_back`` 中孤立落在下巴正下方颈部中轴（未连向头顶/双马尾）的小块颈影归还 ``neck``，
       避免低头/转头时后发反相视差把颈影拖出脸颊。
    """
    if not HAS_CV2:
        return parts
    out = dict(parts)
    body_span = max(1, geo.fg_bottom - geo.fg_top)

    # 1) 合并后的大型远外侧兽尾 -> tail
    acc = out.get("accessories")
    if acc is not None and int(acc.sum()) >= 500:
        n_c, lbl, stats, _ = cv2.connectedComponentsWithStats(acc.astype(np.uint8), connectivity=8)
        tail_mask = out.get("tail")
        tail_mask = tail_mask.copy() if tail_mask is not None else np.zeros_like(acc)
        acc_new = acc.copy()
        lower_h = max(1, geo.fg_bottom - geo.waist_y)
        tail_y_floor = geo.waist_y + lower_h * 0.12
        min_tail_area = max(3500, int((body_span ** 2) * 0.008))
        reach_thr = max(geo.face_w * 1.45, geo.leg_zone_half_w * 1.50)
        promoted = False
        for idx in range(1, n_c):
            x, y, bw, bh, area = (int(v) for v in stats[idx])
            cy = y + 0.5 * bh
            outer_reach = max(abs(x - geo.mid_x), abs((x + bw - 1) - geo.mid_x))
            if (area >= min_tail_area and y >= geo.waist_y
                    and cy >= tail_y_floor and outer_reach > reach_thr):
                comp = lbl == idx
                tail_mask |= comp
                acc_new &= ~comp
                promoted = True
        if promoted:
            out["tail"] = tail_mask
            if acc_new.any():
                out["accessories"] = acc_new
            else:
                out.pop("accessories", None)

    # 2) 孤立于下巴正下方中轴带的小块后发（实为下颌/颈部暖色阴影）归还 neck
    hb = out.get("hair_back")
    if hb is not None and hb.any():
        n_h, lbl_h, st_h, _ = cv2.connectedComponentsWithStats(hb.astype(np.uint8), connectivity=8)
        hb_new = hb.copy()
        neck_m = out.get("neck")
        neck_new = neck_m.copy() if neck_m is not None else np.zeros_like(hb)
        moved_neck = False
        for idx in range(1, n_h):
            x, y, bw, bh, area = (int(v) for v in st_h[idx])
            cx = x + 0.5 * bw
            cy = y + 0.5 * bh
            if (area < int(geo.face_w * geo.face_h * 0.08)
                    and abs(cx - geo.mid_x) <= geo.face_w * 0.44
                    and y >= int(geo.mouth_y)
                    and y + bh <= int(geo.chin_y + geo.face_h * 0.35)
                    and cy >= geo.box[3] - geo.face_h * 0.04):
                comp = lbl_h == idx
                hb_new &= ~comp
                neck_new |= comp
                moved_neck = True
        if moved_neck:
            if hb_new.any():
                out["hair_back"] = hb_new
            else:
                out.pop("hair_back", None)
            out["neck"] = neck_new

    return out


def _brow_candidate(
    *,
    eye_top: Optional[float],
    eye_xs: Optional[Tuple[int, int]],
    anchor_x: float,
    eye_y: float,
    gap: float,
    shape: Tuple[int, int],
    lum: np.ndarray,
    skin_lum: float,
    rgb: np.ndarray,
    hair_ref: Optional[np.ndarray],
    base: np.ndarray,
    allow: Optional[np.ndarray],
    left: bool,
    mid_x: float,
) -> Optional[np.ndarray]:
    """多证据眉毛判定：位置 + 颜色 + 形状 + 与眼睛的相对几何。

    为什么不能只用"眼上方一条暗带"：
    * 刘海正好压在眉毛上，同一条带里既有眉毛也有发丝，两者颜色接近；
    * 锚点有 4~24px 偏差，眼带位置跟着漂，固定的比例带会框到额头或眼睛。
    所以这里以**已切出的眼掩码**为基准（拿不到时才退回锚点）：
    * 位置：只取眼顶以上 0.06~0.55 个眼间距；
    * 相对几何：x 跨度 = 眼掩码 x 跨度外扩 0.12 个眼间距（眉毛与眼同宽略长）；
    * 颜色：比肤色暗 ≥ 12 灰度，且与发色均值距离 > ``BROW_HAIR_DIST``（排除刘海）；
    * 形状：高度 ≤ 0.30 个眼间距、宽 ≥ 2 倍高（眉毛是横向细线）、面积不小于 6px。
    若带发色过滤后一无所获（例如没有头发部件、或眉毛本身就是发色），再用更严的
    形状（宽 ≥ 2.5 倍高）重试一次，避免直接放弃。
    """
    h, w = shape
    if eye_xs is not None:
        band_x0, band_x1 = eye_xs[0] - 0.12 * gap, eye_xs[1] + 0.12 * gap
    else:
        band_x0 = anchor_x - gap * BROW_X_RATIO
        band_x1 = anchor_x + gap * BROW_X_RATIO
    if eye_top is None:
        eye_top = eye_y - BROW_RY_RATIO * gap
    y0 = int(np.floor(eye_top - BROW_ABOVE_RATIO * gap))
    y1 = int(np.ceil(eye_top - BROW_BELOW_RATIO * gap))
    x0 = int(np.floor(band_x0))
    x1 = int(np.ceil(band_x1))
    if y1 <= y0 or x1 <= x0:
        return None
    y0, x0 = max(0, y0), max(0, x0)
    y1, x1 = min(h, y1), min(w, x1)
    if y1 <= y0 or x1 <= x0:
        return None

    region = np.zeros((h, w), dtype=bool)
    region[y0:y1, x0:x1] = True
    if left:
        region &= _column_band(w, 0, mid_x)
    else:
        region &= _column_band(w, mid_x, w)

    # 眉毛常常已经被组件路径标成了 eyes_*（两者都是"脸上的小暗块"），所以
    # 允许从同侧眼部件里"借"像素；最终去重时眉毛优先，眼掩码会被扣掉这部分。
    usable = base if allow is None else (base | allow)
    dark = lum < skin_lum - BROW_DARK_DROP
    if hair_ref is not None:
        crop = rgb[y0:y1, x0:x1].astype(np.float32)
        hair_dist = np.sqrt(((crop - hair_ref.astype(np.float32)) ** 2).sum(axis=2))
        not_hair = np.ones((h, w), dtype=bool)
        not_hair[y0:y1, x0:x1] = hair_dist > BROW_HAIR_DIST
        seeds = region & usable & dark & not_hair
    else:
        seeds = region & usable & dark

    def _pick(cand: np.ndarray, elongation: float) -> Optional[np.ndarray]:
        if int(cand.sum()) < BROW_MIN_PX:
            return None
        num, labels, stats, _ = cv2.connectedComponentsWithStats(
            cand.astype(np.uint8), connectivity=8)
        found = []
        for label in range(1, num):
            x, y, bw, bh, area = (int(v) for v in stats[label])
            if area < BROW_MIN_PX:
                continue
            if bh > max(3.0, BROW_THICK_RATIO * gap):        # 太厚 = 发丝团/眼影
                continue
            if bw < elongation * max(1, bh):                  # 不够细长
                continue
            found.append((area, label))
        if not found:
            return None
        found.sort(reverse=True)
        picked = np.zeros_like(cand)
        for _, label in found[:2]:                            # 眉毛常被刘海切成两段
            picked |= labels == label
        return picked if picked.any() else None

    picked = _pick(seeds, BROW_ELONGATION)
    if picked is None:
        picked = _pick(region & usable & dark, BROW_STRICT_ELONGATION)
    return picked


def _column_band(width: int, x0: float, x1: float) -> np.ndarray:
    """构造 ``[x0, x1)`` 的列掩码，用于把左右眼/眉按中线分开。"""
    band = np.zeros((1, width), dtype=bool)
    band[0, max(0, int(round(x0))):min(width, int(round(x1)))] = True
    return band


def _row_band(height: int, y0: int, y1: int) -> np.ndarray:
    """构造 ``[y0, y1)`` 的行掩码，用于按高度裁剪掩码。"""
    band = np.zeros((height, 1), dtype=bool)
    band[max(0, int(y0)):min(height, int(y1)), 0] = True
    return band


def _side_mask(width: int, mid_x: float, left: bool) -> np.ndarray:
    """整幅高度的半区掩码（左/右），用于按侧统计像素数。"""
    band = np.zeros((1, width), dtype=bool)
    if left:
        band[0, :max(0, int(round(mid_x)))] = True
    else:
        band[0, max(0, int(round(mid_x))):] = True
    return band


def _skin_reference(rgb: np.ndarray, face: np.ndarray) -> Tuple[Optional[np.ndarray], float]:
    """取脸核心的肤色中位数与灰度中位数（腐蚀掉边缘抗锯齿/描线）。"""
    if not HAS_CV2:
        return None, 0.0
    eroded = cv2.erode(face.astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool)
    region = eroded if int(eroded.sum()) > 50 else face
    px = rgb[region].reshape(-1, 3)
    if px.size == 0:
        return None, 0.0
    skin = np.median(px, axis=0)
    lum = cv2.cvtColor(np.uint8([[skin]]), cv2.COLOR_RGB2GRAY)[0, 0]
    return skin, float(lum)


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
