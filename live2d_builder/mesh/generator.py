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
        """小部件兜底：用 alpha 包围盒的 **3×2 面片**代替 Delaunay 网格。

        四边形覆盖的区域里，图层本身是透明的，所以画面不会多出像素；只是让
        "有内容但点太少" 的图层也能进模型、能被参数驱动。

        为什么是 3 列而不是 4 个角点：变形器/键形只能移动**顶点**，4 角面片的内部
        形变只能是双线性插值，中间的列即使被控制网格推动也不影响任何顶点 ——
        实测 ``ParamMouthForm``（口型）与 ``ParamBrowAngle``（眉角）这类"两端动、
        中间不动"的形变，在 4 角面片上退化成整体平移（嘴整体上移 4px）。
        加一列中间顶点后，弯曲才真的能表达出来。
        """
        ys, xs = np.where(mask > 0)
        if len(xs) == 0:
            return self._empty_mesh(w, h)
        # 四周各留 1px：抗锯齿边低于 alpha_threshold 不计入 mask，没余量会被切掉
        x0 = float(max(0, int(xs.min()) - 1))
        x1 = float(min(w - 1, int(xs.max()) + 1))
        y0 = float(max(0, int(ys.min()) - 1))
        y1 = float(min(h - 1, int(ys.max()) + 1))
        if x1 - x0 < 2.0 or y1 - y0 < 1.0:
            return self._empty_mesh(w, h)
        xm = (x0 + x1) / 2.0
        pts = np.array([[x0, y0], [xm, y0], [x1, y0],
                        [x0, y1], [xm, y1], [x1, y1]], dtype=float)
        norm = pts.copy()
        norm[:, 0] /= w
        norm[:, 1] /= h
        return {
            "vertices": pts,
            "vertices_norm": norm,
            # 2 行 × 2 列 = 4 个四边形、8 个三角形
            "indices": [[0, 1, 4], [0, 4, 3], [1, 2, 5], [1, 5, 4]],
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

    def generate_combined_mesh(
        self,
        image: Image.Image,
        grid_spacing: int = 20,
        contour_spacing: int = 12,
        full_coverage: Optional[bool] = None,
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

        # Dense contour —— 按连通域逐条补点，绝不跨块连线（见
        # ``_contour_polylines`` 的说明）。
        for line in self._contour_polylines(
                mask, target_spacing=contour_spacing, include_tiny=full_coverage):
            vertices.extend(
                self._subdivide_boundary(line, target_spacing=contour_spacing))

        # Hexagonal staggered interior grid (borrowed from Cubism auto-mesh):
        # odd rows offset half a step, row spacing = step*sqrt(3)/2. Delaunay of a
        # staggered lattice yields near-equilateral triangles instead of the right
        # triangles a square grid produces, so the texture samples more evenly
        # when the mesh deforms.
        ys, xs = np.where(mask > 0)
        if len(xs) > 0:
            x_min, x_max = int(xs.min()), int(xs.max())
            y_min, y_max = int(ys.min()), int(ys.max())
            step = float(grid_spacing)
            row_step = step * math.sqrt(3.0) / 2.0
            margin = self.INNER_MARGIN_FACTOR * step
            dist = cv2.distanceTransform(
                np.asarray(mask).astype(np.uint8), cv2.DIST_L2, 3)
            row = 0
            y = y_min + row_step
            while y < y_max:
                offset = step / 2.0 if row % 2 else 0.0
                x = x_min + step + offset
                yi = int(round(y))
                while x < x_max:
                    xi = int(round(x))
                    if (0 <= yi < h and 0 <= xi < w and mask[yi, xi] > 0
                            and dist[yi, xi] >= margin):
                        vertices.append((float(x), float(y)))
                    x += step
                y += row_step
                row += 1

        mesh = self._build_delaunay(vertices, mask, w, h, keep_touching=full_coverage)
        if int(mask.sum()) <= self.TINY_FEATURE_PIXELS:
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
            mesh = self._relax_interior(mesh, mask)
        if full_coverage:
            mesh = self.complete_coverage(mesh, mask, w, h)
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
            binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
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
    ) -> List[Tuple[float, float]]:
        """Insert extra vertices along the boundary polyline so that no
        consecutive pair is farther apart than ``target_spacing``."""
        if len(points) < 2:
            return list(points)
        result: List[Tuple[float, float]] = []
        n = len(points)
        for i in range(n):
            p0 = points[i]
            p1 = points[(i + 1) % n]
            result.append(p0)
            dx = p1[0] - p0[0]
            dy = p1[1] - p0[1]
            dist = math.hypot(dx, dy)
            if dist <= target_spacing:
                continue
            n_sub = max(1, int(math.ceil(dist / target_spacing)) - 1)
            for k in range(1, n_sub + 1):
                t = k / (n_sub + 1)
                result.append((p0[0] + dx * t, p0[1] + dy * t))
        return result

    def _relax_interior(self, mesh: Dict, mask: np.ndarray) -> Dict:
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
            # 质心落在透明区的三角形，只要压到 1 个不透明像素也保留：内部洞、
            # 狭窄凹口边缘的像素只能由这类三角形盖住。
            if filter_mask[cy, cx] > 0 or (
                    keep_touching and opaque_box is not None
                    and self._touches_opaque(pts[t], mask, opaque_box)):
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

    def _touches_opaque(self, tri: np.ndarray, mask: np.ndarray,
                        box: Tuple[int, int, int, int]) -> bool:
        """三角形内是否至少压到 1 个不透明像素的**中心**。"""
        h, w = mask.shape
        x0 = max(0, box[0], int(math.floor(float(tri[:, 0].min()))))
        y0 = max(0, box[1], int(math.floor(float(tri[:, 1].min()))))
        x1 = min(w - 1, box[2], int(math.ceil(float(tri[:, 0].max()))))
        y1 = min(h - 1, box[3], int(math.ceil(float(tri[:, 1].max()))))
        if x0 > x1 or y0 > y1:
            return False
        sub = mask[y0:y1 + 1, x0:x1 + 1]
        return bool(np.any(self._raster_triangle(tri, (x0, y0), sub.shape) & sub))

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
        """把网格补到盖住图层的每一个可见像素（见 ``full_coverage``）。"""
        gaps = self._gap_mask(mask, mesh)
        for _ in range(self.COVERAGE_MAX_ROUNDS):
            if int(gaps.sum()) == 0:
                return mesh
            seeds = self._gap_seeds(gaps)
            rebuilt_ok = False
            if seeds:
                rebuilt = self._build_delaunay(
                    [tuple(p) for p in np.asarray(mesh["vertices"], dtype=float)]
                    + seeds, mask, w, h, keep_touching=True)
                # 重建反而丢了三角形（共线退化等）：保留原网格，只做单像素补片。
                if len(rebuilt["indices"]) >= len(mesh["indices"]):
                    mesh = rebuilt
                    rebuilt_ok = True
            if not rebuilt_ok:
                break
            gaps = self._gap_mask(mask, mesh)
        return self._patch_single_pixels(mesh, mask, w, h)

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

    def _patch_single_pixels(self, mesh: Dict, mask: np.ndarray, w: int, h: int) -> Dict:
        """逐像素兜底：还漏掉的每个像素盖一个只含它自己的小三角形。"""
        gaps = self._gap_mask(mask, mesh)
        count = int(gaps.sum())
        if count == 0:
            return mesh
        if count > self.COVERAGE_MAX_SEEDS:
            log.warning(
                f"mesh coverage: {count} visible pixels were still outside the "
                f"mesh; patching them one by one")
        ys, xs = np.where(gaps > 0)
        radius = self.MICRO_PATCH_RADIUS
        offsets = np.array([
            [0.0, -radius],
            [-radius * math.cos(math.radians(30)), radius * 0.5],
            [radius * math.cos(math.radians(30)), radius * 0.5]])
        verts = np.vstack([
            np.asarray(mesh["vertices"], dtype=float),
            (np.stack([xs, ys], axis=1)[:, None, :] + offsets[None]).reshape(-1, 2)])
        indices = list(mesh["indices"]) + [
            (base, base + 1, base + 2)
            for base in range(len(mesh["vertices"]), len(verts), 3)]
        norm = verts.copy()
        if w > 0 and h > 0:
            norm[:, 0] /= w
            norm[:, 1] /= h
        return {"vertices": verts, "vertices_norm": norm,
                "indices": indices, "width": w, "height": h}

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
