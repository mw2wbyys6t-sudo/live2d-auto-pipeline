#!/usr/bin/env python3
"""Generate deformable triangular meshes from RGBA layer images.

Supports Delaunay triangulation with:
- Boundary subdivision for smooth edges
- Grid-based interior vertices (adjustable spacing)
- Contour-following meshes for organic shapes
- Mesh quality validation (degenerate triangle rejection, aspect ratio)
"""

from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple

import cv2
import numpy as np
from PIL import Image
from scipy.spatial import Delaunay
from scipy.spatial import QhullError

from core.logger import get_logger

log = get_logger("rigging.mesh")


class MeshGenerator:
    """Create triangulated meshes from opaque regions of RGBA images.

    All returned vertex coordinates are in pixel space. Normalized (0-1)
    coordinates are included under the ``vertices_norm`` key when the
    image dimensions are non-zero.
    """

    #: 网格取样用的 alpha 下限。立绘边缘有 1~3px 抗锯齿过渡（alpha 1~128），
    #: 按 128 取轮廓会把这一圈整圈漏在网格之外：网格边界是折线，于是边缘被
    #: 切成台阶，相邻部件之间留下 2~4px 透明缝 —— 在 VTS 里放大后就是"洞"。
    #: 实测腿 7.54%、手臂 5.00%、袜 2.28% 的可见像素根本不在网格内。
    #: 取 8 只多覆盖肉眼可见的边缘墨迹，低于 8 的像素本就看不见。
    MESH_ALPHA_FLOOR = 8

    def _mask(self, alpha: np.ndarray) -> np.ndarray:
        """三角化用的二值掩码：把可见的软边一并算进网格覆盖。"""
        floor = min(self.alpha_threshold, self.MESH_ALPHA_FLOOR)
        return (alpha > floor).astype(np.uint8)

    def __init__(
        self,
        internal_spacing: int = 24,
        contour_spacing: int = 12,
        alpha_threshold: int = 128,
        full_coverage: bool = True,
    ) -> None:
        self.internal_spacing = max(4, internal_spacing)
        self.contour_spacing = max(4, contour_spacing)
        self.alpha_threshold = max(1, min(255, alpha_threshold))
        self.full_coverage = bool(full_coverage)

    #: 小部件兜底阈值（像素）。轮廓采样与 Delaunay 都要求足够多的边界点，低于这个
    #: 规模的图层会得到 0 顶点、整层从模型里**静默消失**：实测 demo 立绘的嘴 27px、
    #: 鼻 11px 全部丢失，于是 ParamMouthOpenY 连可驱动的网格都不存在。
    #: Live2D 里这类五官本来就是一张四顶点面片，兜底直接给包围盒四边形。
    TINY_FEATURE_PIXELS = 400

    #: 三角化时质心判定用的掩码向外放几像素。cv2 的轮廓顶点落在最外侧像素的
    #: **中心**，紧贴边界的三角形质心必然落在掩码之外，被整片丢掉 —— 每个图层
    #: 沿轮廓被蚀掉约 1px，相邻部件之间因此漏出背景（实测躯干 477/506/833 三行
    #: 整行丢失）。放 1px 只影响边界那一圈三角形，掩码之外的像素本来也是透明的。
    FILTER_PAD_PX = 1

    #: 像素级全覆盖（默认开；``MeshGenerator(full_coverage=False)`` 关闭）。质心过滤
    #: 只看三角形**中心**落在哪：跨在内部洞、狭窄凹口边缘上的三角形，中心在透明区
    #: 就被整块丢掉，而洞边又没有内部网格点，于是沿边留下约一个三角形宽的不透明
    #: 像素带 —— 实测真实样例 1.64% 的不透明像素（下装 11.59%）不在任何三角形里，
    #: 渲染出来就是透明条带。开启后：
    #:   1. 三角形只要压到 1 个不透明像素就保留（``_touches_opaque``）；
    #:   2. 剩下的缺口逐像素检查，补顶点重新三角化，最后单像素补片
    #:      （``complete_coverage``）。
    #: 两者都只在原先漏掉的像素上增加三角形，已覆盖像素的画法不变。

    #: 覆盖判定的定点精度（位）：顶点放大 2^4 后光栅化，等价于判断**像素中心**
    #: 是否落在三角形内（GPU 的画法），而不是把顶点取整到整数格再画。
    COVERAGE_SHIFT = 4
    #: 兜底的轮数上限、每轮最多补的顶点数、补点之间的最小间距（px）。
    COVERAGE_MAX_ROUNDS = 4
    COVERAGE_MAX_SEEDS = 96
    COVERAGE_SEED_SPACING = 6.0
    #: 单像素补片的外接圆半径（px）。小于 1，所以只盖住这一个像素，相邻像素
    #: 不会被重复绘制（半透明边缘重复绘制会在静止帧上叠深）。
    MICRO_PATCH_RADIUS = 0.8

    #: 缺口块补片策略（见 ``_patch_gaps``）：
    #: 逐像素补片的最小三角形就是 1 个像素 1 个三角形，缺口一多三角形数就爆
    #: （上一轮实测 12 层 10.68 万三角形里约 9.8 万个是这种微片）。改成按连通
    #: 块补：形状接近凸的块用凸包扇形（k 个顶点 → k-2 个三角形），大的凹陷块
    #: 单独做一次局部 Delaunay，只有 1~2 像素的碎片才退回逐像素微片。
    #: 补片会盖到块外透明像素，所以必须检查它没有压到**已被覆盖的不透明像素**
    #: （重复绘制会让半透明边变深）——压到就退回微片。
    GAP_HULL_RATIO = 1.5
    GAP_LOCAL_DELAUNAY_PIXELS = 64
    #: 凸包扇形顶点向外扩的距离（px）。扇形顶点就是缺口像素中心，像素中心正好
    #: 落在三角形边界上，光栅化按边界含不含会差一个像素；外扩后严格在内。
    GAP_HULL_INFLATE = 0.5

    #: 细长针状三角形的高度下限（px，= 2×面积/最长边）。低于它的三角形两条
    #: 长边几乎重合、只覆盖一两个像素，却贡献了最大长宽比：实测 154px 长、
    #: 0.01px 高、长宽比 2829（1px 宽的孤立描线，cv2 轮廓两侧坐标几乎共线，
    #: 任何三角剖分都是针状）。丢弃后由 ``_patch_gaps`` 补回那几个像素，
    #: 微片长宽比接近 1，三角形总数只多一两个。
    NEEDLE_HEIGHT_PX = 0.5
    #: 长宽比（``longest² / (4√3·area)``，等边三角形 = 1）超过 ``SLIVER_AR``
    #: 且最长边长于 ``SLIVER_MIN_EDGE`` 的三角形沿最长边作红绿细分：共享边两侧
    #: 同时劈开，顶点落在原边上，覆盖面积逐位不变、不留 T 形接缝。
    SLIVER_AR = 12.5
    SLIVER_MIN_EDGE = 6.0
    SLIVER_MAX_ROUNDS = 8

    #: Exclude triangles whose doubled area is below this pixel-space tolerance.
    DEGENERATE_AREA2_EPSILON = 1e-8

    #: 轮廓折线的弦高误差上限（px）。早先把 ``contour_spacing``（12px）直接当
    #: approxPolyDP 的 epsilon，140×160 的矩形会被削成斜四边形：右边界从 x=170
    #: 斜到 169，整列墨水落到网格外；有机轮廓的凹口同样被弦切掉。1px 是"看不出
    #: 差别"的上限，把线段数交给 ``_subdivide_boundary`` 按间距补点控制。
    CONTOUR_EPSILON_PX = 1.0

    #: 内部网格松弛（借鉴 Cubism 自动网格：半权重 Laplacian，迭代 100 次）。
    #: 边界顶点钉在轮廓上不动，内部顶点向邻居重心靠拢，把三角形拉向等边，
    #: 提高最小内角；任何一步若会让三角形翻转或塌缩就停在上一个合法状态。
    RELAX_ITERATIONS = 100
    RELAX_WEIGHT = 0.5

    #: 内部网格点距轮廓的最小余量（×grid_spacing）。借鉴 Cubism 的 innerMargin：
    #: 贴着轮廓的内部点会和密集的轮廓点挤出狭长三角形，留出余量让边界三角形由
    #: 轮廓点＋第一圈真正的内部点构成，最坏内角才不会塌下去。
    INNER_MARGIN_FACTOR = 0.25

    def _tiny_feature_mesh(self, mask: np.ndarray, w: int, h: int) -> Dict:
        """小部件兜底：沿真实上下轮廓曲线贴合的 **5×3 弧形面片**（15 顶点、16 三角形）。

        相比死板的包围盒矩形，按每一采样列的真实像素上下界 ``[y_top(x), y_bot(x)]``
        布点（四周留 1.5px 抗锯齿出血并做单调平滑防翻转），使弯眉、上眼睑弧线、
        微笑嘴角都拥有贴合曲率的控制点，``ParamMouthForm`` / ``ParamEyeOpen`` /
        ``ParamBrowAngle`` 弯曲变形不再像硬纸板整体平移。
        """
        ys, xs = np.where(mask > 0)
        if len(xs) == 0:
            return self._empty_mesh(w, h)
        # 四周留足抗锯齿余量（1.5px），避免边缘裁切
        x0 = float(max(0.0, float(xs.min()) - 1.5))
        x1 = float(min(float(w - 1), float(xs.max()) + 1.5))
        y0 = float(max(0.0, float(ys.min()) - 1.5))
        y1 = float(min(float(h - 1), float(ys.max()) + 1.5))
        if x1 - x0 < 2.0 or y1 - y0 < 1.0:
            return self._empty_mesh(w, h)
        cols, rows = 5, 3
        xs_lin = np.linspace(x0, x1, cols)
        # 按列窗口采样本部件的真实上/下轮廓曲线（保底最小高度 2px 防翻转）
        col_top = np.empty(cols, dtype=float)
        col_bot = np.empty(cols, dtype=float)
        half_win = max(1.5, (x1 - x0) / (2.0 * cols))
        for ci, xv in enumerate(xs_lin):
            cx0 = max(0, int(math.floor(xv - half_win)))
            cx1 = min(w - 1, int(math.ceil(xv + half_win)))
            sub = mask[int(math.floor(y0)):int(math.ceil(y1)) + 1, cx0:cx1 + 1]
            sub_ys = np.where(sub > 0)[0]
            if sub_ys.size > 0:
                base_y = int(math.floor(y0))
                t_y = max(y0, float(base_y + sub_ys.min()) - 1.5)
                b_y = min(y1, float(base_y + sub_ys.max()) + 1.5)
                if b_y - t_y < 2.0:
                    mid = 0.5 * (t_y + b_y)
                    t_y = max(0.0, mid - 1.0)
                    b_y = min(float(h - 1), mid + 1.0)
                col_top[ci] = t_y
                col_bot[ci] = b_y
            else:
                col_top[ci] = y0
                col_bot[ci] = y1
        # 与全局外框做温和混合（0.75 贴合轮廓 + 0.25 外框），避免窄角列塌缩又保持全覆盖
        col_top = np.minimum(col_top, 0.75 * col_top + 0.25 * y0)
        col_bot = np.maximum(col_bot, 0.75 * col_bot + 0.25 * y1)
        pts = np.empty((rows * cols, 2), dtype=float)
        for r in range(rows):
            frac = r / float(rows - 1)
            for c in range(cols):
                pts[r * cols + c, 0] = xs_lin[c]
                pts[r * cols + c, 1] = col_top[c] + (col_bot[c] - col_top[c]) * frac
        norm = pts.copy()
        norm[:, 0] /= w
        norm[:, 1] /= h
        indices: List[List[int]] = []
        for r in range(rows - 1):
            for c in range(cols - 1):
                a = r * cols + c
                b = a + 1
                d = a + cols
                e = d + 1
                indices.append([a, b, e])
                indices.append([a, e, d])
        return {
            "vertices": pts,
            "vertices_norm": norm,
            "indices": indices,
            "width": w,
            "height": h,
        }

    # ------------------------------------------------------------------
    # Primary entry points
    # ------------------------------------------------------------------

    def generate(self, image: Image.Image) -> Dict:
        """Generate a Delaunay mesh for a single layer (backward compatible).

        Returns:
            dict with keys ``vertices`` (N,2 float array in pixel space),
            ``vertices_norm`` (N,2 float array normalised to image size),
            ``indices`` (list of 3-tuples), ``width``, ``height``.
            Empty mesh returned when the alpha channel is fully transparent.
        """
        if image.mode != "RGBA":
            image = image.convert("RGBA")
        arr = np.array(image)
        alpha = arr[:, :, 3]
        h, w = alpha.shape

        mask = self._mask(alpha)
        if mask.sum() == 0:
            return self._empty_mesh(w, h)

        vertices, vertices_norm, indices = self._triangulate(mask, w, h)
        if vertices is None:
            return self._empty_mesh(w, h)
        return {
            "vertices": vertices,
            "vertices_norm": vertices_norm,
            "indices": indices,
            "width": w,
            "height": h,
        }

    def generate_grid_mesh(self, image: Image.Image, spacing: int = 20) -> Dict:
        """Generate a regular grid mesh (uniform spacing).

        Args:
            image: RGBA layer image.
            spacing: Distance between interior grid vertices in pixels.

        Returns:
            Mesh dict with pixel + normalised vertices and triangle indices.
        """
        if image.mode != "RGBA":
            image = image.convert("RGBA")
        arr = np.array(image)
        alpha = arr[:, :, 3]
        h, w = alpha.shape

        mask = self._mask(alpha)
        if mask.sum() == 0:
            return self._empty_mesh(w, h)

        # Find bounding box
        ys, xs = np.where(mask > 0)
        x_min, x_max = int(xs.min()), int(xs.max())
        y_min, y_max = int(ys.min()), int(ys.max())

        vertices: List[Tuple[float, float]] = []

        # Boundary vertices via contour
        boundary_pts = self._sample_contour(mask)
        vertices.extend(boundary_pts)

        # Interior grid
        spacing = max(4, spacing)
        for y in range(y_min + spacing, y_max, spacing):
            for x in range(x_min + spacing, x_max, spacing):
                if 0 <= y < h and 0 <= x < w and mask[y, x] > 0:
                    vertices.append((float(x), float(y)))

        return self._build_delaunay(vertices, mask, w, h)

    def generate_contour_mesh(self, image: Image.Image, spacing: int = 18) -> Dict:
        """Generate a contour-following mesh good for organic shapes.

        Vertices are placed along the alpha contour at approximately
        ``spacing`` pixel intervals, with a sparse interior grid.
        """
        if image.mode != "RGBA":
            image = image.convert("RGBA")
        arr = np.array(image)
        alpha = arr[:, :, 3]
        h, w = alpha.shape

        mask = self._mask(alpha)
        if mask.sum() == 0:
            return self._empty_mesh(w, h)

        vertices: List[Tuple[float, float]] = []

        # Dense boundary sampling
        boundary_pts = self._sample_contour(mask, target_spacing=spacing)
        vertices.extend(boundary_pts)

        # Add some interior points spaced further apart for rigidity
        ys, xs = np.where(mask > 0)
        x_min, x_max = int(xs.min()), int(xs.max())
        y_min, y_max = int(ys.min()), int(ys.max())
        interior_spacing = max(spacing * 2, 16)
        for y in range(y_min + interior_spacing, y_max, interior_spacing):
            for x in range(x_min + interior_spacing, x_max, interior_spacing):
                if 0 <= y < h and 0 <= x < w and mask[y, x] > 0:
                    vertices.append((float(x), float(y)))

        return self._build_delaunay(vertices, mask, w, h)

    @staticmethod
    def _feature_seeds(arr, mask, distance, bbox, step, name, joints, boundary):
        """Select part-aware anatomical anchors first, then high-contrast texture corners.

        - **Face**: vertical symmetry spine + jawline/cheek inset ring + eye/mouth anchors.
        - **Limbs**: 8-point radial joint fan rings around shoulder/elbow/hip/knee/ankle pivots.
        - **Hair/Skirt/Tail**: 3-track root-to-tip flow ribbons (left/medial/right) for crease-free sway.
        - **Neck/Collar**: horizontal articulation bands across the neck hinge.
        Reuse the interior point budget by suppressing regular samples in populated cells.
        """
        x0, y0, x1, y1 = bbox
        roi = np.s_[y0:y1+1, x0:x1+1]
        local = mask[roi].astype(np.uint8)
        dist = distance[roi]
        height, width = local.shape
        if min(height, width) < 3:
            return [], {}
        tag = name.lower()
        is_face_base = tag in ("face", "face_base", "face_shadow")
        face = tag.startswith(("eye", "brow", "iris", "irides", "mouth", "lip", "face"))
        flowing = tag.startswith(("hair", "skirt", "ribbon", "clothes_bottom", "tail", "wing"))
        limb = tag.startswith(("arm", "thigh", "calf", "leg", "hand", "boot", "cuff", "foot"))
        neck_collar = tag.startswith(("neck", "collar"))
        density = 0.56 if face else 0.70 if (flowing or limb or neck_collar) else 1.0
        spacing = max(1.4, step*density)
        min_wall = max(1., min(.38*spacing, float(dist.max())*.6))
        eligible = (dist>=min_wall) & (local>0)
        selected = []
        stats = {"landmarks": 0, "texture": 0, "centerline": 0}
        border = np.asarray(boundary, dtype=float).reshape(-1, 2)

        def accept(x, y, family, separation):
            candidate = np.array([x+x0, y+y0], float)
            if len(border) and ((border-candidate)**2).sum(1).min() < (.42*separation)**2:
                return False
            if selected and ((np.asarray(selected)-candidate)**2).sum(1).min() < separation**2:
                return False
            selected.append(tuple(map(float, candidate)))
            stats[family] += 1
            return True

        def snap_eligible(xx, yy, radius, family, separation):
            xi, yi = int(round(xx)), int(round(yy))
            r = int(max(2., radius))
            sx, sy = max(0, xi - r), max(0, yi - r)
            ex, ey = min(width, xi + r + 1), min(height, yi + r + 1)
            if sx >= ex or sy >= ey:
                return False
            ys_e, xs_e = np.where(eligible[sy:ey, sx:ex])
            if not len(xs_e):
                return False
            j = int(np.argmin((xs_e + sx - xi)**2 + (ys_e + sy - yi)**2))
            return accept(xs_e[j] + sx, ys_e[j] + sy, family, separation)

        if limb:
            side = tag.rsplit("_", 1)[-1].upper()
            chain = ("ArmBack", "ForearmBack", "Hand") if tag.startswith(
                ("arm", "cuff", "hand")) else ("Leg", "Calf", "Foot")
            for label in chain:
                center = joints.get(f"{label}_{side}")
                if center is None or not np.isfinite(center).all():
                    continue
                xx, yy = float(center[0]) - x0, float(center[1]) - y0
                if xx < -step or xx >= width + step or yy < -step or yy >= height + step:
                    continue
                hw = max(2., min(.14 * max(height, width), spacing * .72))
                diag = hw * 0.7071
                offsets = (
                    (0, 0), (-hw, 0), (hw, 0), (0, -hw), (0, hw),
                    (-diag, -diag), (diag, -diag), (-diag, diag), (diag, diag),
                )
                for dx, dy in offsets:
                    snap_eligible(xx + dx, yy + dy, hw * .6, "landmarks", max(1.2, .45 * spacing))

        if is_face_base:
            # 1) 脸部五官锚点环（若管线传入 Eye_L/Eye_R/Mouth/Nose 枢轴则精准围绕布点）
            for label in ("Eye_L", "Eye_R", "Mouth", "Nose"):
                center = joints.get(label)
                if center is None or not np.isfinite(center).all():
                    continue
                xx, yy = float(center[0]) - x0, float(center[1]) - y0
                if xx < -step or xx >= width + step or yy < -step or yy >= height + step:
                    continue
                ring_r = max(3.0, min(0.14 * width, spacing * 0.85))
                snap_eligible(xx, yy, ring_r * 0.6, "landmarks", max(1.4, 0.50 * spacing))
                for ang in (0.0, 1.047, 2.094, 3.1416, 4.1888, 5.236):
                    snap_eligible(
                        xx + math.cos(ang) * ring_r,
                        yy + math.sin(ang) * ring_r * 0.75,
                        ring_r * 0.5,
                        "landmarks",
                        max(1.4, 0.52 * spacing),
                    )
            # 2) 下颌/脸颊内缩轮廓环（使 2.5D 转头时脸缘平滑弯曲而非硬折）
            dmax = float(dist.max())
            if dmax >= spacing * 0.9:
                inset_lo = max(min_wall * 1.15, dmax * 0.22)
                inset_hi = max(inset_lo + 1.5, dmax * 0.36)
                ring_rows = np.linspace(0.14, 0.90, min(10, max(4, int(height / spacing))))
                for t in ring_rows:
                    ry = min(height - 1, int(t * height))
                    xs_ring = np.flatnonzero((dist[ry] >= inset_lo) & (dist[ry] <= inset_hi) & (local[ry] > 0))
                    if xs_ring.size >= 2:
                        accept(float(xs_ring[0]), float(ry), "landmarks", 0.72 * spacing)
                        accept(float(xs_ring[-1]), float(ry), "landmarks", 0.72 * spacing)

        if neck_collar:
            # 颈部与衣领：水平铰链带布点，支撑 NeckBand 扭转不折皱
            for t in (0.20, 0.50, 0.80):
                ry = min(height - 1, int(t * height))
                xs_row = np.flatnonzero(eligible[ry])
                if xs_row.size >= 3:
                    for q in (0.15, 0.50, 0.85):
                        qx = float(xs_row[min(xs_row.size - 1, int(q * (xs_row.size - 1)))])
                        accept(qx, float(ry), "landmarks", 0.65 * spacing)

        if flowing or face or tag.startswith(("hand_", "palm_")):
            # 顺流向中轴 + 宽幅部件的左/中/右三轨布点（发束/裙摆/手掌弯曲不生斜折）
            vertical = height > width
            response = dist if vertical else dist.T
            mask_view = eligible if vertical else eligible.T
            edges = np.linspace(.08, .94, min(16, max(3, int(len(response) / spacing))))
            for t in edges:
                j = min(len(response) - 1, int(t * len(response)))
                u = int(np.argmax(response[j]))
                if response[j, u] >= min_wall:
                    accept(u if vertical else j, j if vertical else u, "centerline", .72 * spacing)
                if flowing:
                    span_u = np.flatnonzero(mask_view[j])
                    if span_u.size >= 4 and (int(span_u[-1]) - int(span_u[0])) >= 2.2 * spacing:
                        u_lo = float(span_u[int(0.22 * (span_u.size - 1))])
                        u_hi = float(span_u[int(0.78 * (span_u.size - 1))])
                        for ut in (u_lo, u_hi):
                            accept(ut if vertical else float(j), float(j) if vertical else ut,
                                   "centerline", .75 * spacing)

        budget = min(90, max(3, int(local.sum() / (step**2) * (.58 if face or flowing else .26))))
        corners = cv2.goodFeaturesToTrack(
            cv2.cvtColor(arr[roi][..., :3], cv2.COLOR_RGB2GRAY), maxCorners=budget,
            qualityLevel=.035, minDistance=spacing, mask=eligible.astype(np.uint8), blockSize=3)
        if corners is not None:
            for x, y in corners.reshape(-1, 2):
                accept(x, y, "texture", spacing * .78)
        return selected, stats

    @staticmethod
    def constrain_weights(mesh, skin, name, positions):
        """Limit parent influence to the joint's connected neighbourhood.

        Neither gaze dots nor rigid accessories borrow influence from the
        torso. Variable-weight parts diffuse over triangle adjacency only.
        """
        names = list(skin.get("bone_names", []))
        if not names or not len(mesh.get("vertices", [])):
            return skin
        points = np.asarray(mesh["vertices"], float)
        owned = names[0]
        tag = name.lower()
        values = np.asarray(skin["weights"], float)
        if values.shape != (len(points), len(names)):
            raise ValueError(f"Invalid weight dimensions for {name}")
        rigid = tag.startswith(("eye", "iris", "irides", "hand", "held_item", "boot", "foot", "cuff", "mouth",
                                "lip", "teeth", "tongue", "nose", "tear", "brow", "ear", "collar"))
        bend = owned.startswith(("ArmBack_", "ForearmBack_", "Leg_", "Calf_"))
        flow = tag.startswith(("hair", "ribbon", "skirt", "tail", "wing", "clothes_bottom"))
        neck_hinge = owned == "Neck" and tag.startswith("neck")
        if len(names) == 1 or rigid:
            return {"bone_names": [owned], "weights": [[1.0] for _ in points],
                    "method": "owned_rigid"}
        if len(names) != 2:
            return skin
        parent = names[1]
        if (owned.endswith(("_L", "_R")) and parent.endswith(("_L", "_R"))
                and parent[-1] != owned[-1]):
            raise ValueError(f"Cross-side parent link {owned} -> {parent}")
        assigned = np.nan_to_num(values[:, 0], nan=1.)
        pivot = positions.get(owned)
        pinned = np.zeros(len(points), dtype=bool)
        if bend and pivot is not None:
            # The proximal ring follows the parent. Only the child moves
            # beyond the transition band, even when two limbs cross.
            along = np.linalg.norm(points - np.asarray(pivot), axis=1)
            length = max(1., float(np.percentile(along, 94)))
            t = np.clip(along / (.31 * length), 0., 1.)
            assigned = .52 + .48 * t * t * (3. - 2. * t)
            pinned = (t > .96) | (t < .10)
        elif neck_hinge:
            # 脖子底缘固定在躯干（parent=Body），顶缘平滑过渡到颈/头枢轴
            y_min, y_max = float(points[:, 1].min()), float(points[:, 1].max())
            t = np.clip((y_max - points[:, 1]) / max(1.0, y_max - y_min), 0.0, 1.0)
            assigned = 0.20 + 0.80 * t * t * (3.0 - 2.0 * t)
            pinned = (t <= 0.10) | (t >= 0.90)
        elif flow:
            span = np.ptp(points, axis=0)
            axis = 1 if span[1] >= .4 * span[0] else 0
            dist = points[:, axis] - points[:, axis].min()
            if axis == 0 and pivot is not None:
                dist = abs(points[:, 0] - float(pivot[0]))
            t = np.clip(dist / max(1., float(dist.max())), 0., 1.)
            assigned = .12 + .88 * t * t * (3. - 2. * t)
            pinned = (t <= .08) | (t >= .92)
        elif not bend:
            # Head/torso groups need their local parent for rigid turns.
            assigned = np.clip(assigned, .55, 1.)
        tri = np.asarray(mesh["indices"], int).reshape(-1, 3)
        if len(tri):
            edges = np.vstack([tri[:, [0, 1]], tri[:, [1, 2]], tri[:, [2, 0]]])
            edges = np.unique(np.vstack([edges, edges[:, ::-1]]), axis=0)
            a, b = edges.T
            inv = 1. / np.maximum(1., np.linalg.norm(points[a] - points[b], axis=1))
            mass = np.bincount(a, weights=inv, minlength=len(assigned))
            for _ in range(4):
                average = np.bincount(a, weights=inv * assigned[b], minlength=len(assigned))
                use = (mass > 0) & ~pinned
                assigned[use] = .65 * assigned[use] + .35 * average[use] / mass[use]
        assigned = np.clip(assigned, 0., 1.)
        method = (
            "proximal_ring" if bend
            else "neck_hinge" if neck_hinge
            else "root_tip" if flow
            else "bounded_adjacency"
        )
        return {"bone_names": names, "weights": np.stack([assigned, 1. - assigned], axis=1).tolist(),
                "method": method}

    @staticmethod
    def topology_report(mesh, uncovered):
        vertices = np.asarray(mesh["vertices"], dtype=np.float64).reshape(-1,2)
        tri = np.asarray(mesh["indices"],dtype=int).reshape(-1,3)
        edge_ids = np.sort(tri[:, [[0,1],[1,2],[2,0]]].reshape(-1,2), axis=1)
        _, counts = np.unique(edge_ids, axis=0, return_counts=True)
        check = MeshGenerator.validate_mesh_quality(vertices,tri)
        return {"vertices": len(vertices), "triangles": len(tri),
                "uncovered_pixels": int(uncovered),
                "nonmanifold_edges": int((counts>2).sum()),
                "duplicate_vertices": len(vertices)-len(np.unique(vertices.round(5),axis=0)),
                "duplicate_triangles": len(tri)-len(np.unique(np.sort(tri,axis=1),axis=0)),
                "unused_vertices": len(vertices)-len(np.unique(tri)),
                "degenerate": int(check["degenerate_count"]),
                "max_aspect_ratio": round(float(check["max_aspect_ratio"]),4),
                "slivers": int((np.asarray(check["aspect_ratios"])>20).sum())}

    def generate_combined_mesh(
        self,
        image: Image.Image,
        grid_spacing: int = 20,
        contour_spacing: int = 12,
        full_coverage: Optional[bool] = None,
        *,
        layer_name: str = "",
        joints: Optional[Dict] = None,
    ) -> Dict:
        """Generate a mesh combining dense contour boundary and interior grid.

        This is the recommended method for most character layers as it
        gives smooth edges while maintaining interior stability.

        ``full_coverage`` 补齐质心过滤漏掉的像素（默认取 ``self.full_coverage``）。
        """
        if image.mode != "RGBA":
            image = image.convert("RGBA")
        arr = np.array(image)
        alpha = arr[:, :, 3]
        h, w = alpha.shape

        mask = self._mask(alpha)
        if mask.sum() == 0:
            return self._empty_mesh(w, h)
        if full_coverage is None:
            full_coverage = self.full_coverage

        vertices: List[Tuple[float, float]] = []

        # Dense curvature-aware contour —— 按连通域逐条补点，并在高曲率转角处加密顶点
        for line in self._contour_polylines(
                mask, target_spacing=contour_spacing, include_tiny=full_coverage):
            vertices.extend(
                self._subdivide_boundary(
                    line, target_spacing=contour_spacing, curvature_refine=True
                )
            )

        # Hexagonal staggered interior grid (borrowed from Cubism auto-mesh):
        # odd rows offset half a step, row spacing = step*sqrt(3)/2. Delaunay of a
        # staggered lattice yields near-equilateral triangles instead of the right
        # triangles a square grid produces, so the texture samples more evenly
        # when the mesh deforms.
        ys, xs = np.where(mask > 0)
        seeds, stats = [], {}
        if len(xs) > 0:
            x_min, x_max = int(xs.min()), int(xs.max())
            y_min, y_max = int(ys.min()), int(ys.max())
            step = max(1.,float(grid_spacing))
            row_step = step * math.sqrt(3.0) / 2.0
            margin = self.INNER_MARGIN_FACTOR * step
            dist = cv2.distanceTransform(
                np.asarray(mask).astype(np.uint8), cv2.DIST_L2, 3)
            if layer_name and len(xs) > 80:
                seeds, stats = self._feature_seeds(
                    arr, mask, dist, (x_min, y_min, x_max, y_max), step,
                    layer_name, joints or {}, vertices)
                vertices.extend(seeds)
            seed_points = np.asarray(seeds)
            row = 0
            y = y_min + row_step
            while y < y_max:
                offset = step / 2.0 if row % 2 else 0.0
                x = x_min + step + offset
                yi = int(round(y))
                while x < x_max:
                    xi = int(round(x))
                    if (0 <= yi < h and 0 <= xi < w and mask[yi, xi] > 0
                            and dist[yi, xi] >= margin
                            and (not seeds or ((seed_points - [x,y])**2).sum(1).min() > (.76*step)**2)):
                        vertices.append((float(x), float(y)))
                    x += step
                y += row_step
                row += 1

        mesh = self._build_delaunay(vertices, mask, w, h, keep_touching=full_coverage)
        if int(mask.sum()) <= self.TINY_FEATURE_PIXELS and not (seeds and len(mesh["indices"])>=4):
            # 五官这类小图层一律用四顶点面片，**不管 Delaunay 有没有出结果**。
            # 轮廓采样按 12px 间距取点，39×30 的眼睛只取到 6 个边界点，再经
            # 三角化+质心过滤后只有 9 个三角形：实测网格只盖住眼睛的 27%
            # （眼白 IoU 0.275、瞳孔 0.392），渲染出来就是几块碎片。
            # 面片覆盖整个 alpha 包围盒，包围盒内的图层像素本身是透明的，
            # 所以画面不会多出东西，只是不会再把五官切碎。
            quad = self._tiny_feature_mesh(mask, w, h)
            if len(quad["vertices"]):
                if len(mesh["vertices"]):
                    log.debug(
                        f"tiny feature ({int(mask.sum())}px) quad fallback "
                        f"(was {len(mesh['vertices'])} verts / "
                        f"{len(mesh['indices'])} tris)")
                mesh = quad
        else:
            mesh = self._relax_interior(mesh, mask, fixed=seeds)
        if full_coverage:
            mesh = self.complete_coverage(mesh, mask, w, h)
        if layer_name:
            mesh["sampling"] = stats
        return mesh

    # ------------------------------------------------------------------
    # Skinning weights
    # ------------------------------------------------------------------

    @staticmethod
    def compute_bone_weights(
        mesh: Dict,
        bone_positions: Dict[str, Tuple[float, float]],
        assigned_bone: str,
        parent_bone: Optional[str] = None,
    ) -> Dict:
        """为单个网格计算逐顶点蒙皮权重（ assigned 骨骼 + 父骨骼）。

        返回 ``{"bone_names": [...], "weights": [[...], ...]}``，其中
        ``weights[i][j]`` 是顶点 *i* 在 ``bone_names[j]`` 上的权重，和为 1。

        权重模型（从简到够用，不引入臆造的骨骼动力学）：

        * 顶点只受 **assigned 与其父骨骼** 影响 —— 自动绑骨的语义就是"整层
          跟着它归属的那根骨骼走"，再多分骨骼既无输入数据也无从验证。
        * 两者按**到各自枢轴的距离倒数**分配，使靠近枢轴的部分更"钉"在骨骼上；
          距离为 0 时该骨骼独占权重。
        * 父骨骼缺席（根骨骼）时 assigned 独占全部权重。

        这个格式正是 ``moc3_pipeline.rotation_keyforms`` /
        ``head_angle_keyforms`` 消费的输入：没有它，参数键形根本不会被烘焙，
        moc3 里 ``KEYS``/``KEYFORM_BINDINGS`` 恒为 0，模型"能画不动"。
        """
        # 注意：mesh["vertices"] 可能是 numpy 数组，不能用 `or []` 判空
        # （那会抛 "truth value is ambiguous"）。
        vertices = mesh.get("vertices")
        if vertices is None:
            vertices = []
        if len(vertices) == 0:
            return {"bone_names": [], "weights": []}

        names = [assigned_bone]
        if parent_bone and parent_bone != assigned_bone:
            names.append(parent_bone)

        pivots = []
        for name in names:
            pos = bone_positions.get(name)
            pivots.append((float(pos[0]), float(pos[1])) if pos else None)

        if all(p is None for p in pivots):
            # 一根骨骼位置都没有：退化为单骨骼全权重，至少让键形能被烘焙出来。
            return {"bone_names": [assigned_bone],
                    "weights": [[1.0]] * len(vertices)}

        points = np.asarray(vertices, dtype=float).reshape(-1, 2)
        n = len(points)
        finite = np.isfinite(points).all(axis=1)
        # 逐骨骼距离；缺席的枢轴保持 inf（不参与分配）。
        dists = np.full((n, len(names)), np.inf, dtype=float)
        for j, pivot in enumerate(pivots):
            if pivot is None:
                continue
            with np.errstate(invalid="ignore", over="ignore"):
                dists[:, j] = np.hypot(points[:, 0] - pivot[0],
                                       points[:, 1] - pivot[1])
        dists[~finite] = np.inf

        # 距离为 0 => 该骨骼独占；多个枢轴重合（父子骨骼同点）时平均分配。
        at_pivot = dists <= 1e-9
        hit_count = at_pivot.sum(axis=1)
        weights = np.zeros((n, len(names)), dtype=float)
        pinned = hit_count > 0
        weights[pinned] = (at_pivot[pinned]
                           / hit_count[pinned, None].astype(float))

        inv = np.zeros_like(dists)
        np.divide(1.0, dists, out=inv,
                  where=np.isfinite(dists) & (dists > 1e-9))
        total = inv.sum(axis=1)
        assign = (~pinned) & np.isfinite(total) & (total > 0.0)
        weights[assign] = inv[assign] / total[assign, None]

        # 非有限顶点（NaN/Inf 坐标）无法算距离：退回「整点跟随 assigned」。
        # 以前这种行会留下全 0 权重 —— 归一化契约（每行和为 1）被破坏，
        # 导出侧拿到一个既不属于任何骨骼、又不报错的顶点。
        weights[~finite] = 0.0
        weights[~finite, 0] = 1.0

        return {"bone_names": names,
                "weights": weights.tolist()}

    # ------------------------------------------------------------------
    # Mesh quality validation
    # ------------------------------------------------------------------

    @staticmethod
    def validate_mesh_quality(
        vertices: np.ndarray,
        indices: List[Tuple[int, int, int]],
        min_edge_length: float = 1.0,
        max_aspect_ratio: float = 20.0,
    ) -> Dict:
        """Check mesh quality metrics.

        Returns:
            dict with ``valid`` (bool), ``degenerate_count``, ``aspect_ratios``
            (list of float), ``max_aspect_ratio``, ``min_edge``, ``warnings``.
        """
        warnings: List[str] = []
        if len(indices) == 0 or len(vertices) < 3:
            return {
                "valid": False,
                "degenerate_count": 0,
                "aspect_ratios": [],
                "max_aspect_ratio": 0.0,
                "min_edge": 0.0,
                "warnings": ["Empty mesh"],
            }

        aspect_ratios: List[float] = []
        min_edge = float("inf")
        degenerate = 0

        for tri in indices:
            p0, p1, p2 = vertices[tri[0]], vertices[tri[1]], vertices[tri[2]]
            e0 = float(np.linalg.norm(p1 - p0))
            e1 = float(np.linalg.norm(p2 - p1))
            e2 = float(np.linalg.norm(p0 - p2))
            edges = [e0, e1, e2]
            min_edge = min(min_edge, min(edges))

            # Area via cross product
            area = 0.5 * abs(
                (p1[0] - p0[0]) * (p2[1] - p0[1])
                - (p2[0] - p0[0]) * (p1[1] - p0[1])
            )
            if area < 1e-6:
                degenerate += 1
                aspect_ratios.append(float("inf"))
                continue

            # Aspect ratio: longest edge / (2 * sqrt(3) * inradius)
            longest = max(edges)
            # aspect ~ longest^2 / (4*sqrt(3)*area)
            ar = (longest * longest) / (4.0 * math.sqrt(3.0) * area) if area > 0 else float("inf")
            aspect_ratios.append(ar)

        finite_ratios = [r for r in aspect_ratios if math.isfinite(r)]
        max_ar = max(finite_ratios) if finite_ratios else float("inf")

        if min_edge < min_edge_length:
            warnings.append(f"Minimum edge length {min_edge:.2f}px below threshold {min_edge_length}")
        if max_ar > max_aspect_ratio:
            warnings.append(f"Max aspect ratio {max_ar:.1f} exceeds threshold {max_aspect_ratio}")
        if degenerate > 0:
            warnings.append(f"{degenerate} degenerate triangles found")

        return {
            "valid": len(warnings) == 0,
            "degenerate_count": degenerate,
            "aspect_ratios": aspect_ratios,
            "max_aspect_ratio": max_ar if math.isfinite(max_ar) else -1.0,
            "min_edge": min_edge,
            "warnings": warnings,
        }

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _triangulate(
        self, mask: np.ndarray, w: int, h: int
    ) -> Tuple[Optional[np.ndarray], Optional[np.ndarray], List[Tuple[int, int, int]]]:
        """Run the full Delaunay triangulation pipeline used by ``generate``."""
        contour_pts = self._sample_contour(mask)

        ys, xs = np.where(mask > 0)
        if len(xs) == 0:
            return None, None, []
        x_min, x_max = int(xs.min()), int(xs.max())
        y_min, y_max = int(ys.min()), int(ys.max())

        grid_pts: List[Tuple[float, float]] = []
        for y in range(y_min, y_max + 1, self.internal_spacing):
            for x in range(x_min, x_max + 1, self.internal_spacing):
                if 0 <= y < h and 0 <= x < w and mask[y, x] > 0:
                    grid_pts.append((float(x), float(y)))

        vertices = contour_pts + grid_pts
        if len(vertices) < 3:
            return None, None, []

        result = self._build_delaunay(vertices, mask, w, h)
        if len(result["indices"]) == 0:
            return None, None, []
        return result["vertices"], result["vertices_norm"], result["indices"]

    def _contour_polylines(
        self, mask: np.ndarray, target_spacing: Optional[int] = None,
        include_tiny: bool = False,
    ) -> List[List[Tuple[float, float]]]:
        """按**连通域**返回轮廓折线，每条折线单独闭合。

        分开返回而不是拉平成一个大列表：一个图层常有多块互不相连的像素
        （双马尾、左右手、分离的饰品）。拉平之后 ``_subdivide_boundary``
        会把上一块的末点接到下一块的首点，沿两块之间的透明空隙插出一串
        假顶点——实测两块 60×60 方块之间凭空多出 4 个顶点，Delaunay 再
        用它们和两侧顶点连成跨空隙的大三角形（透明区被盖 10912px，
        最大长宽比 48.4）。按折线分别补点后，每块只在自己的轮廓上加点。
        """
        spacing = target_spacing or self.contour_spacing
        binary = np.asarray(mask)
        if binary.dtype != np.uint8:
            binary = (binary > 0).astype(np.uint8)
        contours, _ = cv2.findContours(
            binary, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
        lines: List[List[Tuple[float, float]]] = []
        for cnt in contours:
            cnt = cnt.squeeze()
            if cnt.ndim < 2 or len(cnt) < 3:
                if include_tiny:
                    # 单像素 / 两像素的小岛：以前整块跳过，岛上的像素永远不在网格里。
                    # 逐点记下像素中心；单点小岛自成一个顶点，由 complete_coverage 接住。
                    pts = [(float(pt[0]), float(pt[1]))
                           for pt in cnt.reshape(-1, 2)]
                    if pts:
                        lines.append(pts)
                continue
            arclen = cv2.arcLength(cnt, True)
            if arclen <= 0:
                continue
            # approxPolyDP 的 epsilon 是**像素**弦高，不是归一化比例
            eps_px = min(float(spacing), self.CONTOUR_EPSILON_PX)
            approx = cv2.approxPolyDP(cnt, eps_px, True).squeeze()
            if approx.ndim == 1:
                approx = approx[np.newaxis, :]
            pts = [(float(pt[0]), float(pt[1])) for pt in approx]
            if pts:
                lines.append(pts)
        return lines

    def _sample_contour(
        self, mask: np.ndarray, target_spacing: Optional[int] = None,
        include_tiny: bool = False,
    ) -> List[Tuple[float, float]]:
        """Sample points along the alpha contour using OpenCV findContours.

        返回值是拉平后的点集（旧调用方的契约）。需要保留连通域边界的
        调用方请用 :meth:`_contour_polylines`。
        """
        return [
            point
            for line in self._contour_polylines(
                mask, target_spacing=target_spacing, include_tiny=include_tiny)
            for point in line
        ]

    @staticmethod
    def _subdivide_boundary(
        points: List[Tuple[float, float]],
        target_spacing: float,
        curvature_refine: bool = False,
    ) -> List[Tuple[float, float]]:
        """Insert extra vertices along the boundary polyline so that no
        consecutive pair is farther apart than ``target_spacing``.

        When ``curvature_refine=True``, segments adjacent to sharp turning angles
        (ear tips, eye/lip corners, chin point, collar lapels, fingertips) use
        tighter spacing ``0.58 * target_spacing`` (min 4px) for smooth bending.
        """
        if len(points) < 2:
            return list(points)
        n = len(points)
        sharp: Optional[List[bool]] = None
        if curvature_refine and n >= 3:
            sharp = [False] * n
            for i in range(n):
                p_prev = points[(i - 1) % n]
                p_curr = points[i]
                p_next = points[(i + 1) % n]
                v1x, v1y = p_curr[0] - p_prev[0], p_curr[1] - p_prev[1]
                v2x, v2y = p_next[0] - p_curr[0], p_next[1] - p_curr[1]
                n1 = math.hypot(v1x, v1y)
                n2 = math.hypot(v2x, v2y)
                if n1 > 1e-6 and n2 > 1e-6:
                    cos_t = (v1x * v2x + v1y * v2y) / (n1 * n2)
                    # Turning angle > ~42 deg => high-curvature feature corner
                    if cos_t < 0.74:
                        sharp[i] = True

        result: List[Tuple[float, float]] = []
        fine_spacing = max(4.0, float(target_spacing) * 0.58)
        for i in range(n):
            p0 = points[i]
            p1 = points[(i + 1) % n]
            result.append(p0)
            dx = p1[0] - p0[0]
            dy = p1[1] - p0[1]
            dist = math.hypot(dx, dy)
            seg_spacing = (
                fine_spacing
                if (sharp is not None and (sharp[i] or sharp[(i + 1) % n]))
                else float(target_spacing)
            )
            if dist <= seg_spacing:
                continue
            n_sub = max(1, int(math.ceil(dist / seg_spacing)) - 1)
            for k in range(1, n_sub + 1):
                t = k / (n_sub + 1)
                result.append((p0[0] + dx * t, p0[1] + dy * t))
        return result

    def _relax_interior(self, mesh: Dict, mask: np.ndarray, fixed=()) -> Dict:
        """半权重 Laplacian 松弛：只移动内部顶点，边界钉死，绝不翻转三角形。

        边界顶点＝关联到"只被一个三角形使用的边"的顶点（即覆盖区域的轮廓），
        它们保持不动，所以轮廓覆盖（接缝/外扩那套验收）不受影响。内部顶点每轮
        向邻居重心移动 ``RELAX_WEIGHT`` 倍距离；候选位置若落在掩码外则该点不动，
        若整批移动会让任何三角形反向或塌缩则停在上一个合法状态。连通关系不变，
        只改顶点坐标，最后按新坐标重算归一化值。
        """
        verts = np.asarray(mesh["vertices"], dtype=float).copy()
        indices = mesh["indices"]
        n = len(verts)
        if n < 4 or len(indices) == 0:
            return mesh
        tris = np.asarray(indices, dtype=int)

        neighbors = [set() for _ in range(n)]
        edge_count: Dict[Tuple[int, int], int] = {}
        for a, b, c in tris:
            for i, j in ((a, b), (b, c), (c, a)):
                neighbors[int(i)].add(int(j))
                neighbors[int(j)].add(int(i))
                key = (int(i), int(j)) if i < j else (int(j), int(i))
                edge_count[key] = edge_count.get(key, 0) + 1
        boundary = set()
        for (i, j), cnt in edge_count.items():
            if cnt == 1:
                boundary.add(i)
                boundary.add(j)
        if fixed:
            pins = set(map(tuple,np.asarray(fixed).round(4)))
            boundary.update(i for i,v in enumerate(verts.round(4)) if tuple(v) in pins)
        interior = [i for i in range(n) if i not in boundary and neighbors[i]]
        if not interior:
            return mesh

        def signed_areas(p: np.ndarray) -> np.ndarray:
            a = p[tris[:, 0]]
            b = p[tris[:, 1]]
            c = p[tris[:, 2]]
            return ((b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1])
                    - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0]))

        sign0 = np.sign(signed_areas(verts))
        if self.FILTER_PAD_PX > 0:
            k = 2 * self.FILTER_PAD_PX + 1
            inside_mask = cv2.dilate(
                np.asarray(mask).astype(np.uint8), np.ones((k, k), np.uint8))
        else:
            inside_mask = np.asarray(mask).astype(np.uint8)

        # Optional C++17 fast path (exact algorithmic parity; falls back cleanly if unavailable)
        try:
            from core import cpp_core as _cpp_core
            fixed_mask = np.zeros(n, dtype=np.uint8)
            for idx in boundary:
                fixed_mask[idx] = 1
            cpp_res = _cpp_core.relax_interior(
                verts, tris, inside_mask,
                fixed_mask=fixed_mask,
                max_iters=self.RELAX_ITERATIONS,
                weight=self.RELAX_WEIGHT,
                area_eps=self.DEGENERATE_AREA2_EPSILON,
            )
            if cpp_res is not None:
                verts, _ = cpp_res
                norm = verts.copy()
                if mesh["width"] > 0 and mesh["height"] > 0:
                    norm[:, 0] /= mesh["width"]
                    norm[:, 1] /= mesh["height"]
                else:
                    norm = np.zeros_like(verts)
                return {
                    "vertices": verts,
                    "vertices_norm": norm,
                    "indices": indices,
                    "width": mesh["width"],
                    "height": mesh["height"],
                }
        except Exception:
            pass

        mh, mw = inside_mask.shape
        nbr_list = [sorted(neighbors[i]) for i in interior]

        for _ in range(self.RELAX_ITERATIONS):
            cand = verts.copy()
            moved = False
            for i, nbrs in zip(interior, nbr_list):
                mean = verts[nbrs].mean(axis=0)
                nx = verts[i, 0] + self.RELAX_WEIGHT * (mean[0] - verts[i, 0])
                ny = verts[i, 1] + self.RELAX_WEIGHT * (mean[1] - verts[i, 1])
                xi = int(round(nx))
                yi = int(round(ny))
                if 0 <= yi < mh and 0 <= xi < mw and inside_mask[yi, xi] > 0:
                    cand[i, 0] = nx
                    cand[i, 1] = ny
                    moved = True
            if not moved:
                break
            area1 = signed_areas(cand)
            if (np.any(np.sign(area1) != sign0)
                    or np.any(np.abs(area1) <= self.DEGENERATE_AREA2_EPSILON)):
                break
            verts = cand

        norm = verts.copy()
        if mesh["width"] > 0 and mesh["height"] > 0:
            norm[:, 0] /= mesh["width"]
            norm[:, 1] /= mesh["height"]
        else:
            norm = np.zeros_like(verts)
        return {
            "vertices": verts,
            "vertices_norm": norm,
            "indices": indices,
            "width": mesh["width"],
            "height": mesh["height"],
        }

    @staticmethod
    def _vertex_component_labels(
        points: np.ndarray, components: np.ndarray, radius: int = 2,
    ) -> np.ndarray:
        """给每个顶点标上它所属的掩码连通域 id（0 = 附近没有掩码像素）。

        顶点按最近像素取标签，再在 ``radius`` 邻域里兜底：轮廓点落在掩码
        像素中心，可以直接命中；``_subdivide_boundary`` 插出来的点可能落在
        两个轮廓点连线的像素上，邻域查找能把它归到同一块。
        """
        h, w = components.shape
        xi = np.clip(np.rint(points[:, 0]).astype(int), 0, w - 1)
        yi = np.clip(np.rint(points[:, 1]).astype(int), 0, h - 1)
        labels = components[yi, xi].astype(int)
        unknown = labels == 0
        for dy in range(-radius, radius + 1):
            if not unknown.any():
                break
            for dx in range(-radius, radius + 1):
                if dy == 0 and dx == 0:
                    continue
                sy = np.clip(yi + dy, 0, h - 1)
                sx = np.clip(xi + dx, 0, w - 1)
                values = components[sy, sx]
                take = unknown & (values > 0)
                labels[take] = values[take]
                unknown &= ~take
        return labels

    def _build_delaunay(
        self,
        vertices: List[Tuple[float, float]],
        mask: np.ndarray,
        w: int,
        h: int,
        keep_touching: Optional[bool] = None,
    ) -> Dict:
        """Run Delaunay triangulation, filter out-of-mask tris, return mesh dict.

        ``keep_touching``：质心落在透明区、但压到不透明像素的三角形也保留
        （默认取 ``self.full_coverage``；关闭即回到只看质心的旧行为）。
        """
        if len(vertices) < 3:
            return self._empty_mesh(w, h)

        pts = np.array(vertices, dtype=float)
        # Deduplicate
        rounded = np.round(pts, decimals=3)
        _, unique_idx = np.unique(rounded, axis=0, return_index=True)
        pts = pts[np.sort(unique_idx)]
        if len(pts) < 3:
            return self._empty_mesh(w, h)

        # Reject 1-D inputs
        if pts[:, 0].max() - pts[:, 0].min() < 1e-6:
            return self._empty_mesh(w, h)
        if pts[:, 1].max() - pts[:, 1].min() < 1e-6:
            return self._empty_mesh(w, h)

        try:
            tri = Delaunay(pts)
        except (QhullError, ValueError, RuntimeError) as exc:
            log.debug(f"Delaunay failed ({exc}); returning empty mesh")
            return self._empty_mesh(w, h)

        # 连通域过滤：Delaunay 只认点集，会把互不相连的两块（双马尾、左右手、
        # 分离饰品）用跨越透明空隙的三角形连起来；只要三角形各压到 1 个不透明
        # 像素，``keep_touching`` 就会保留它。实测两块 60×60 方块被 12 条跨界
        # 大三角形桥接（最大长宽比 48.4、透明区被盖 10912px），变形时顶点权重
        # 还会跨空隙插值。顶点分属不同连通域就丢弃该三角形。
        n_components, component_map = cv2.connectedComponents(
            np.asarray(mask).astype(np.uint8), connectivity=8)
        vertex_components: Optional[np.ndarray] = None
        if int(n_components) > 2:  # 背景 + 至少两块前景
            vertex_components = self._vertex_component_labels(pts, component_map)

        cross_component_skipped = 0
        # Keep only triangles whose centroid is inside mask
        if self.FILTER_PAD_PX > 0:
            k = 2 * self.FILTER_PAD_PX + 1
            filter_mask = cv2.dilate(
                np.asarray(mask).astype(np.uint8), np.ones((k, k), np.uint8))
        else:
            filter_mask = mask
        kept: List[Tuple[int, int, int]] = []
        if keep_touching is None:
            keep_touching = self.full_coverage
        # 触边判定的搜索范围：图像的不透明包围盒。凸包之外的大三角形绝大多数整块
        # 浮在透明区，先按包围盒排除，不必逐个光栅化。
        ys, xs = np.where(mask > 0)
        opaque_box: Optional[Tuple[int, int, int, int]] = None
        if len(xs):
            opaque_box = (int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max()))
        for t in tri.simplices:
            if vertex_components is not None:
                owned = {int(vertex_components[i]) for i in t
                         if vertex_components[i] > 0}
                if len(owned) > 1:
                    cross_component_skipped += 1
                    continue
            a, b, c = pts[t]
            area2 = abs((b[0] - a[0]) * (c[1] - a[1]) -
                        (b[1] - a[1]) * (c[0] - a[0]))
            if not math.isfinite(float(area2)) or area2 <= self.DEGENERATE_AREA2_EPSILON:
                continue
            cx = int(round(pts[t].mean(axis=0)[0]))
            cy = int(round(pts[t].mean(axis=0)[1]))
            cx = max(0, min(w - 1, cx))
            cy = max(0, min(h - 1, cy))
            # 质心落在透明区的三角形：短边贴边片只要压到不透明像素就保留；
            # 但跨越大凹口（如猫耳之间、左右袖之间跨裙摆）的长弦空洞桥接三角形
            # 必须满足有效像素填充率 >= 0.30，避免在透明空隙里拉出巨型畸形三角。
            if filter_mask[cy, cx] > 0:
                kept.append((int(t[0]), int(t[1]), int(t[2])))
            elif keep_touching and opaque_box is not None:
                longest = max(
                    math.hypot(b[0] - a[0], b[1] - a[1]),
                    math.hypot(c[0] - b[0], c[1] - b[1]),
                    math.hypot(a[0] - c[0], a[1] - c[1]),
                )
                bridge_len = max(2.4 * float(self.contour_spacing), 26.0)
                if longest <= bridge_len:
                    if self._touches_opaque(pts[t], mask, opaque_box):
                        kept.append((int(t[0]), int(t[1]), int(t[2])))
                else:
                    hit, ratio = self._triangle_opaque_ratio(pts[t], mask, opaque_box)
                    if hit and ratio >= 0.30:
                        kept.append((int(t[0]), int(t[1]), int(t[2])))
        if cross_component_skipped:
            log.debug(
                f"mesh: dropped {cross_component_skipped} triangles bridging "
                f"disconnected mask components")

        # Normalise to [0,1]
        if w > 0 and h > 0:
            norm = pts.copy()
            norm[:, 0] /= w
            norm[:, 1] /= h
        else:
            norm = np.zeros_like(pts)

        return {
            "vertices": pts,
            "vertices_norm": norm,
            "indices": kept,
            "width": w,
            "height": h,
        }

    # ------------------------------------------------------------------
    # Pixel-level coverage
    # ------------------------------------------------------------------

    def _raster_triangle(self, tri: np.ndarray, origin: Tuple[int, int],
                         shape: Tuple[int, int]) -> np.ndarray:
        """把一个三角形画进位于 ``origin`` 的 ``shape`` 大小画布（像素中心判定）。"""
        canvas = np.zeros(shape, dtype=np.uint8)
        scale = float(1 << self.COVERAGE_SHIFT)
        poly = np.round((np.asarray(tri, dtype=float) - origin) * scale)
        cv2.fillPoly(canvas, [poly.astype(np.int32).reshape(-1, 1, 2)], 1,
                     lineType=cv2.LINE_8, shift=self.COVERAGE_SHIFT)
        return canvas

    def _triangle_opaque_ratio(
        self, tri: np.ndarray, mask: np.ndarray, box: Tuple[int, int, int, int]
    ) -> Tuple[bool, float]:
        """返回 ``(是否压到不透明像素, 有效像素占三角形光栅面积的比例)``。"""
        h, w = mask.shape
        x0 = max(0, box[0], int(math.floor(float(tri[:, 0].min()))))
        y0 = max(0, box[1], int(math.floor(float(tri[:, 1].min()))))
        x1 = min(w - 1, box[2], int(math.ceil(float(tri[:, 0].max()))))
        y1 = min(h - 1, box[3], int(math.ceil(float(tri[:, 1].max()))))
        if x0 > x1 or y0 > y1:
            return False, 0.0
        sub = mask[y0:y1 + 1, x0:x1 + 1]
        rast = self._raster_triangle(tri, (x0, y0), sub.shape)
        total = int(rast.sum())
        if total <= 0:
            return False, 0.0
        hit = int((rast & sub).sum())
        return hit > 0, float(hit) / float(total)

    def _touches_opaque(self, tri: np.ndarray, mask: np.ndarray,
                        box: Tuple[int, int, int, int]) -> bool:
        """三角形内是否至少压到 1 个不透明像素的**中心**。"""
        hit, _ratio = self._triangle_opaque_ratio(tri, mask, box)
        return hit

    def coverage_mask(self, mesh: Dict, shape: Tuple[int, int]) -> np.ndarray:
        """网格三角形盖住的像素（1/0 图，像素中心判定）。

        每个三角形直接画进同一张画布，不再逐三角形分配子画布、再把切片
        OR 回去。坐标按 ``COVERAGE_SHIFT`` 放大交给 ``shift`` 解释，与
        :meth:`_raster_triangle` 的像素中心判定逐位一致（有回归测试对拍）。

        注意**不能**把所有三角形放进一次 ``cv2.fillPoly`` 调用：多轮廓
        fillPoly 用的是 even-odd 规则，三角形之间的重叠会互相抵消（实测
        60 个随机三角形少覆盖 20%）。逐次调用是并集，才是网格覆盖的语义。
        """
        cover = np.zeros(shape, dtype=np.uint8)
        if not len(mesh.get("indices") or []):
            return cover
        verts = np.asarray(mesh["vertices"], dtype=float)
        scale = float(1 << self.COVERAGE_SHIFT)
        for idx in mesh["indices"]:
            poly = np.round(verts[list(idx)] * scale).astype(
                np.int32).reshape(-1, 1, 2)
            cv2.fillPoly(cover, [poly], 1, lineType=cv2.LINE_8,
                         shift=self.COVERAGE_SHIFT)
        return cover

    def _gap_mask(self, mask: np.ndarray, mesh: Dict) -> np.ndarray:
        """可见像素里没有被任何三角形盖住的部分（1/0 图）。"""
        if len(mesh["indices"]) == 0:
            return mask.copy()
        return ((mask > 0) & (self.coverage_mask(mesh, mask.shape) == 0)
                ).astype(np.uint8)

    def uncovered_pixels(self, mesh: Dict, alpha: np.ndarray) -> np.ndarray:
        """可见像素（alpha > 采样下限）里没有被任何三角形盖住的部分。"""
        return self._gap_mask(self._mask(alpha), mesh)

    def uncovered_count(self, mesh: Dict, image: Image.Image) -> int:
        """图层里没有被网格盖住的可见像素数（供管线记账与告警）。"""
        arr = np.asarray(image.convert("RGBA"))
        return int(self.uncovered_pixels(mesh, arr[:, :, 3]).sum())

    def complete_coverage(self, mesh: Dict, mask: np.ndarray, w: int, h: int) -> Dict:
        """把网格补到盖住图层的每一个可见像素（见 ``full_coverage``）。

        顺序：缺口种子重建 → 按连通块补片 → 剔除针状三角形 → 只给丢弃处补
        微片 → 细长三角形细分 → 压掉未引用顶点。后两步只改三角形形状、不改
        覆盖面积（细分顶点落在原边上），所以覆盖率不会因为"治理碎片"而下降。
        """
        gaps = self._gap_mask(mask, mesh)
        for _ in range(self.COVERAGE_MAX_ROUNDS):
            if int(gaps.sum()) == 0:
                break
            seeds = self._gap_seeds(gaps)
            if not seeds:
                break
            rebuilt = self._build_delaunay(
                [tuple(p) for p in np.asarray(mesh["vertices"], dtype=float)]
                + seeds, mask, w, h, keep_touching=True)
            # 重建反而丢了三角形（共线退化等）：保留原网格，交给补片。
            if len(rebuilt["indices"]) < len(mesh["indices"]):
                break
            mesh = rebuilt
            gaps = self._gap_mask(mask, mesh)
        mesh = self._patch_gaps(mesh, mask, w, h)
        # 「剔除针状 → 补微片 → 细分细长」迭代两轮：细分会把一个 h≈0.5px 的
        # 三角形劈成两个 h≈0.25px 的子三角形（相似形，长宽比不变），所以细分
        # 之后还要再剔一次，不能只做一轮。
        for _ in range(2):
            mesh = self._drop_needles(mesh, w, h)
            if int(self._gap_mask(mask, mesh).sum()):
                # 针状三角形只覆盖一两个像素，丢弃后必须用微片补回，不能再交给
                # ``_patch_gaps``：那里会重新长出同样的针状三角形。
                mesh = self._patch_gaps(mesh, mask, w, h, micro_only=True)
            mesh = self._split_slivers(mesh, w, h)
        mesh = self._drop_needles(mesh, w, h)
        if int(self._gap_mask(mask, mesh).sum()):
            # 细分顶点落在原边上，像素中心恰好压在切分线上时会差一个像素。
            mesh = self._patch_gaps(mesh, mask, w, h, micro_only=True)
        # A sliver running along an empty convex-hull chord is often covered
        # entirely by neighbours. Remove it only if the raster remains covered.
        verts, tris = self._mesh_arrays(mesh)
        if len(tris):
            poor = self._triangle_metrics(verts, tris)["aspect"] > 20
            if poor.any() and (~poor).any():
                candidate = {**mesh, "indices": tris[~poor].tolist()}
                lost = self._gap_mask(mask, candidate)
                if not lost.any():
                    mesh = candidate
                else:
                    # Repair isolated gaps locally instead of creating a long
                    # bridge across a transparent skirt / hair opening.
                    repaired = self._patch_gaps(candidate, mask, w, h, micro_only=True)
                    if not self._gap_mask(mask,repaired).any():
                        mesh = repaired
        return self._compact(mesh, w, h)

    def _gap_seeds(self, gaps: np.ndarray) -> List[Tuple[float, float]]:
        """缺口里离已覆盖像素最远的点，按间距挑一批作为新顶点。"""
        dist = cv2.distanceTransform(gaps, cv2.DIST_L2, 5)
        peaks = (dist >= cv2.dilate(dist, np.ones((3, 3), np.uint8))) & (gaps > 0)
        ys, xs = np.where(peaks)
        if len(xs) == 0:
            ys, xs = np.where(gaps > 0)
        order = np.argsort(-dist[ys, xs], kind="stable")
        picked: List[Tuple[float, float]] = []
        for idx in order[: self.COVERAGE_MAX_SEEDS * 8]:
            x, y = float(xs[idx]), float(ys[idx])
            if all(math.hypot(x - px, y - py) >= self.COVERAGE_SEED_SPACING
                   for px, py in picked):
                picked.append((x, y))
                if len(picked) >= self.COVERAGE_MAX_SEEDS:
                    break
        return picked

    # ------------------------------------------------------------------
    # Gap repair / triangle shape cleanup
    # ------------------------------------------------------------------

    @staticmethod
    def _mesh_arrays(mesh: Dict) -> Tuple[np.ndarray, np.ndarray]:
        """网格 → ``(vertices (N,2), indices (M,3))``，空网格返回空数组。"""
        verts = np.asarray(mesh.get("vertices"), dtype=float)
        if verts.ndim != 2 or len(verts) == 0:
            verts = np.zeros((0, 2), dtype=float)
        indices = np.asarray(mesh.get("indices"), dtype=int)
        if indices.ndim != 2 or len(indices) == 0:
            indices = np.zeros((0, 3), dtype=int)
        return verts, indices

    @staticmethod
    def _normalise(verts: np.ndarray, w: int, h: int) -> np.ndarray:
        norm = np.array(verts, dtype=float, copy=True)
        if w > 0 and h > 0 and len(norm):
            norm[:, 0] /= w
            norm[:, 1] /= h
        return norm

    @classmethod
    def _triangle_metrics(cls, verts: np.ndarray, tris: np.ndarray) -> Dict:
        p0, p1, p2 = verts[tris[:, 0]], verts[tris[:, 1]], verts[tris[:, 2]]
        e01 = np.linalg.norm(p1 - p0, axis=1)
        e12 = np.linalg.norm(p2 - p1, axis=1)
        e20 = np.linalg.norm(p0 - p2, axis=1)
        area = 0.5 * np.abs(
            (p1[:, 0] - p0[:, 0]) * (p2[:, 1] - p0[:, 1])
            - (p2[:, 0] - p0[:, 0]) * (p1[:, 1] - p0[:, 1]))
        longest = np.maximum(np.maximum(e01, e12), e20)
        with np.errstate(divide="ignore", invalid="ignore"):
            aspect = np.where(
                area > 1e-9,
                longest ** 2 / (4.0 * math.sqrt(3.0) * np.maximum(area, 1e-9)),
                np.inf)
            height = np.where(
                longest > 1e-9, 2.0 * area / np.maximum(longest, 1e-9), 0.0)
        return {"e01": e01, "e12": e12, "e20": e20, "area": area,
                "longest": longest, "aspect": aspect, "height": height}

    def _patch_gaps(self, mesh: Dict, mask: np.ndarray, w: int, h: int,
                    micro_only: bool = False) -> Dict:
        """按连通块给缺口补三角形（``micro_only`` 时退回逐像素微片）。"""
        gaps = self._gap_mask(mask, mesh)
        if int(gaps.sum()) == 0:
            return mesh
        verts, tris = self._mesh_arrays(mesh)
        base = len(verts)
        new_pts: List[np.ndarray] = []
        new_tris: List[Tuple[int, int, int]] = []
        cover = self.coverage_mask(mesh, mask.shape)
        mask_bool = np.asarray(mask).astype(np.uint8) > 0
        scale = float(1 << self.COVERAGE_SHIFT)

        def add(points: List[np.ndarray]) -> None:
            nonlocal base
            ids = []
            for p in points:
                new_pts.append(np.asarray(p, dtype=float))
                ids.append(base)
                base += 1
            new_tris.append((ids[0], ids[1], ids[2]))
            poly = np.round(np.asarray(points, dtype=float) * scale).astype(
                np.int32).reshape(-1, 1, 2)
            cv2.fillPoly(cover, [poly], 1, lineType=cv2.LINE_8,
                         shift=self.COVERAGE_SHIFT)

        count, labels, _, _ = cv2.connectedComponentsWithStats(
            gaps.astype(np.uint8), 8, cv2.CV_32S)
        ys, xs = np.nonzero(gaps)
        comp = labels[ys, xs]
        order = np.argsort(comp, kind="stable")
        ys, xs, comp = ys[order], xs[order], comp[order]
        ends = np.searchsorted(comp, np.arange(count + 1), side="right")

        radius = self.MICRO_PATCH_RADIUS
        offsets = np.array([
            [0.0, -radius],
            [-radius * math.cos(math.radians(30)), radius * 0.5],
            [radius * math.cos(math.radians(30)), radius * 0.5]])
        stats = {"micro": 0, "fan": 0, "local": 0, "micro_pixels": 0}
        for j in range(1, count):
            start, end = int(ends[j - 1]), int(ends[j])
            if start >= end:
                continue
            cy, cx = ys[start:end], xs[start:end]
            if bool((cover[cy, cx] > 0).all()):
                continue  # 已被前面的补片顺带盖住
            pixel_area = end - start
            patch: Optional[List[np.ndarray]] = None
            if not micro_only and pixel_area >= 3:
                patch = self._fan_patch(cx, cy, cover, mask_bool)
                if patch is not None:
                    stats["fan"] += 1
                elif pixel_area >= self.GAP_LOCAL_DELAUNAY_PIXELS:
                    patch = self._local_patch(cx, cy, mask, w, h, cover, mask_bool)
                    if patch is not None:
                        stats["local"] += 1
            if patch is not None:
                for tri in patch:
                    add(list(tri))
                continue
            stats["micro"] += 1
            stats["micro_pixels"] += int(pixel_area)
            for x, y in zip(cx, cy):
                tri = (np.array([x, y], dtype=float) + offsets)
                add([tri[0], tri[1], tri[2]])
        if not new_tris:
            return mesh
        merged_verts = np.vstack([verts, np.asarray(new_pts, dtype=float)]) \
            if len(verts) else np.asarray(new_pts, dtype=float)
        merged = {
            "vertices": merged_verts,
            "vertices_norm": self._normalise(merged_verts, w, h),
            "indices": [tuple(int(i) for i in t) for t in tris] + new_tris,
            "width": w, "height": h,
        }
        log.debug(
            f"mesh coverage: patched {count - 1} gap components "
            f"(fan {stats['fan']}, local {stats['local']}, micro {stats['micro']})")
        if stats["micro_pixels"] > self.COVERAGE_MAX_SEEDS:
            log.warning(
                f"mesh coverage: {stats['micro_pixels']} visible pixels were "
                f"only coverable one by one (thin 1px strokes or sub-3px "
                f"specks); triangle count grows with them")
        return merged

    def _fan_patch(self, cx: np.ndarray, cy: np.ndarray, cover: np.ndarray,
                   mask_bool: np.ndarray) -> Optional[List[np.ndarray]]:
        """用缺口块像素中心的凸包扇形覆盖整块，压到已覆盖不透明像素就放弃。"""
        pts = np.stack([cx, cy], axis=1).astype(np.float32)
        if len(pts) < 3:
            return None
        hull = cv2.convexHull(pts).reshape(-1, 2)
        if len(hull) < 3:
            return None
        hull_area = float(cv2.contourArea(hull))
        if hull_area <= 0.0 or hull_area > self.GAP_HULL_RATIO * len(pts):
            return None
        centre = hull.mean(axis=0)
        delta = hull - centre
        norm = np.linalg.norm(delta, axis=1, keepdims=True)
        delta = np.divide(delta, norm, out=np.zeros_like(delta),
                          where=norm > 1e-6)
        hull = hull + delta * self.GAP_HULL_INFLATE
        tris = [np.array([hull[0], hull[i], hull[i + 1]], dtype=float)
                for i in range(1, len(hull) - 1)]
        if self._patch_overlaps(tris, cover, mask_bool):
            return None
        return tris

    def _local_patch(self, cx: np.ndarray, cy: np.ndarray, mask: np.ndarray,
                     w: int, h: int, cover: np.ndarray,
                     mask_bool: np.ndarray) -> Optional[List[np.ndarray]]:
        """大缺口块单独做一次局部 Delaunay（轮廓 + 内部点，只认本块的点）。"""
        x0, x1 = int(cx.min()), int(cx.max())
        y0, y1 = int(cy.min()), int(cy.max())
        sub = np.zeros((y1 - y0 + 1, x1 - x0 + 1), dtype=np.uint8)
        sub[cy - y0, cx - x0] = 1
        pts = np.stack([cx, cy], axis=1).astype(np.float32)
        hull = cv2.convexHull(pts).reshape(-1, 2)
        hull_area = float(cv2.contourArea(hull)) if len(hull) >= 3 else 0.0
        # 细条（1px 描线、弧形边）凸包面积接近 0：任何剖分都是针状三角形，
        # 交给逐像素微片，长宽比才可能接近 1。
        if hull_area < 0.2 * len(pts):
            return None
        spacing = max(4.0, min(float(self.contour_spacing), 8.0))
        local: List[Tuple[float, float]] = []
        for line in self._contour_polylines(sub, target_spacing=int(spacing)):
            local.extend(self._subdivide_boundary(line, target_spacing=spacing))
        dist = cv2.distanceTransform(sub, cv2.DIST_L2, 3)
        step = 6
        for yy in range(step, sub.shape[0], step):
            for xx in range(step, sub.shape[1], step):
                if sub[yy, xx] and dist[yy, xx] >= 1.5:
                    local.append((float(xx), float(yy)))
        if len(local) < 3:
            return None
        points = [(p[0] + x0, p[1] + y0) for p in local]
        local_mesh = self._build_delaunay(points, mask, w, h, keep_touching=False)
        lv, lt = self._mesh_arrays(local_mesh)
        if len(lt) == 0:
            return None
        tris = [np.asarray(lv[t], dtype=float) for t in lt]
        if self._patch_overlaps(tris, cover, mask_bool):
            return None
        return tris

    def _patch_overlaps(self, tris: List[np.ndarray], cover: np.ndarray,
                        mask_bool: np.ndarray) -> bool:
        """补片是否压到**已被覆盖的不透明像素**（重复绘制会让半透明边变深）。"""
        pts = np.concatenate(tris, axis=0)
        h, w = cover.shape
        x0 = max(0, int(math.floor(float(pts[:, 0].min()))))
        y0 = max(0, int(math.floor(float(pts[:, 1].min()))))
        x1 = min(w - 1, int(math.ceil(float(pts[:, 0].max()))))
        y1 = min(h - 1, int(math.ceil(float(pts[:, 1].max()))))
        if x0 > x1 or y0 > y1:
            return False
        canvas = np.zeros((y1 - y0 + 1, x1 - x0 + 1), dtype=np.uint8)
        scale = float(1 << self.COVERAGE_SHIFT)
        for tri in tris:
            poly = np.round((np.asarray(tri, dtype=float) - (x0, y0)) * scale)
            cv2.fillPoly(canvas, [poly.astype(np.int32).reshape(-1, 1, 2)], 1,
                         lineType=cv2.LINE_8, shift=self.COVERAGE_SHIFT)
        hit = canvas & cover[y0:y1 + 1, x0:x1 + 1] & \
            mask_bool[y0:y1 + 1, x0:x1 + 1].astype(np.uint8)
        return bool(hit.any())

    def _drop_needles(self, mesh: Dict, w: int, h: int) -> Dict:
        """剔除针状三角形：长边几乎重合、只覆盖一两个像素的退化片。"""
        verts, tris = self._mesh_arrays(mesh)
        if len(tris) == 0:
            return mesh
        metrics = self._triangle_metrics(verts, tris)
        keep = (metrics["height"] >= self.NEEDLE_HEIGHT_PX) & \
               (metrics["area"] > self.DEGENERATE_AREA2_EPSILON)
        dropped = int((~keep).sum())
        if dropped == 0:
            return mesh
        log.debug(f"mesh: dropped {dropped} needle triangles "
                  f"(height < {self.NEEDLE_HEIGHT_PX}px)")
        return {
            "vertices": verts,
            "vertices_norm": self._normalise(verts, w, h),
            "indices": [tuple(int(i) for i in t) for t in tris[keep]],
            "width": w, "height": h,
        }

    def _split_slivers(self, mesh: Dict, w: int, h: int) -> Dict:
        """沿最长边作红绿细分，把长宽比压到 ``SLIVER_AR`` 附近。

        顶点插在原边中点上，三角形并集逐位不变，所以覆盖不受影响；共享边两侧
        同时劈开，不会留下 T 形接缝。每轮只处理"又细又长"的三角形，最多
        ``SLIVER_MAX_ROUNDS`` 轮，避免碎片化失控。
        """
        verts, tris = self._mesh_arrays(mesh)
        if len(tris) == 0:
            return mesh
        verts = verts.copy()
        tri_list = [tuple(int(i) for i in t) for t in tris]
        total_split = 0
        for _ in range(self.SLIVER_MAX_ROUNDS):
            arr = np.asarray(tri_list, dtype=int)
            metrics = self._triangle_metrics(verts, arr)
            bad = np.flatnonzero((metrics["aspect"] > self.SLIVER_AR)
                                 & (metrics["longest"] > self.SLIVER_MIN_EDGE))
            if len(bad) == 0:
                break
            edge_mid: Dict[Tuple[int, int], int] = {}
            for t in bad:
                a, b, c = tri_list[t]
                edges = ((a, b, metrics["e01"][t]), (b, c, metrics["e12"][t]),
                         (c, a, metrics["e20"][t]))
                i, j, _ = max(edges, key=lambda item: item[2])
                key = (i, j) if i < j else (j, i)
                if key not in edge_mid:
                    edge_mid[key] = len(verts)
                    verts = np.vstack([verts, ((verts[i] + verts[j]) / 2.0)[None]])
            if not edge_mid:
                break

            def mid(i: int, j: int) -> Optional[int]:
                return edge_mid.get((i, j) if i < j else (j, i))

            new_tris: List[Tuple[int, int, int]] = []
            for a, b, c in tri_list:
                ab, bc, ca = mid(a, b), mid(b, c), mid(c, a)
                cut = (ab is not None) + (bc is not None) + (ca is not None)
                if cut == 0:
                    new_tris.append((a, b, c))
                elif cut == 3:
                    new_tris += [(a, ab, ca), (ab, b, bc),
                                 (ca, bc, c), (ab, bc, ca)]
                elif cut == 1:
                    if ab is not None:
                        new_tris += [(a, ab, c), (ab, b, c)]
                    elif bc is not None:
                        new_tris += [(b, bc, a), (bc, c, a)]
                    else:
                        new_tris += [(c, ca, b), (ca, a, b)]
                else:
                    if ab is None:
                        new_tris += [(b, bc, a), (bc, c, ca), (bc, ca, a)]
                    elif bc is None:
                        new_tris += [(c, ca, b), (ca, a, ab), (ca, ab, b)]
                    else:
                        new_tris += [(a, ab, c), (ab, b, bc), (ab, bc, c)]
            total_split += len(bad)
            tri_list = new_tris
        if total_split:
            log.debug(f"mesh: split {total_split} sliver triangles "
                      f"(aspect > {self.SLIVER_AR:g})")
        return {
            "vertices": verts,
            "vertices_norm": self._normalise(verts, w, h),
            "indices": tri_list,
            "width": w, "height": h,
        }

    def _compact(self, mesh: Dict, w: int, h: int) -> Dict:
        """压掉没有被任何三角形引用的顶点（针状三角形剔除后会留下孤立点）。"""
        verts, tris = self._mesh_arrays(mesh)
        if len(tris) == 0:
            return self._empty_mesh(w, h)
        # Adjacent micro-patches and edge splits may independently place the
        # exact same endpoint. Weld them before assigning weights and UVs.
        _, first, mapping = np.unique(verts.round(5), axis=0, return_index=True,
                                      return_inverse=True)
        if len(first) < len(verts):
            mapped = first[mapping.reshape(-1)[tris]]
            ordered = np.sort(mapped, axis=1)
            mapped = mapped[(ordered[:,0]!=ordered[:,1]) & (ordered[:,1]!=ordered[:,2])]
            _, keep = np.unique(np.sort(mapped,axis=1), axis=0, return_index=True)
            tris = mapped[np.sort(keep)]
            if len(tris) == 0:
                return self._empty_mesh(w,h)
        used, inverse = np.unique(tris.reshape(-1), return_inverse=True)
        kept = verts[used]
        return {
            "vertices": kept,
            "vertices_norm": self._normalise(kept, w, h),
            "indices": [tuple(int(i) for i in row)
                        for row in inverse.reshape(-1, 3)],
            "width": w, "height": h,
        }

    @staticmethod
    def _empty_mesh(w: int = 0, h: int = 0) -> Dict:
        """Return a canonical empty mesh dictionary."""
        return {
            "vertices": np.zeros((0, 2), dtype=float),
            "vertices_norm": np.zeros((0, 2), dtype=float),
            "indices": [],
            "width": w,
            "height": h,
        }
