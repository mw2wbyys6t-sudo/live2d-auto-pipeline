#!/usr/bin/env python3
"""
Pygmalion Studio - Amodal Completion

Fills in occluded regions (e.g. hair behind the face, clothes behind arms)
so that extracted layers remain complete as standalone textures for Live2D
rigging. Everything here is repo-owned: large holes use an isotropic diffusion
(Laplace) fill, small holes use OpenCV Telea, and the last resort is a
nearest-neighbour fill. There is deliberately **no** learned / pix2gestalt
backend: the product decision is that occlusion completion stays on the
diffusion/Telea + content-scoring route.

``content_evidence`` scores each completion on five independent axes
(boundary continuity, palette conformance, neighbour support, texture
preservation, structure continuation). The last three exist specifically for
the blind spot of purely local scores — a fill can be *locally* continuous yet
semantically wrong (nearest-neighbour smearing turns a textured region into a
flat plateau, cuts off line work at the hole edge, or extrapolates a layer's
colour across another part).
"""

from __future__ import annotations

from typing import Dict, Optional

import numpy as np
from PIL import Image

from core.logger import get_logger

log = get_logger("segment.amodal")

try:
    import cv2  # type: ignore
    HAS_CV2 = True
except ImportError:  # pragma: no cover
    HAS_CV2 = False
    log.debug("opencv-python not available; amodal completion will use nearest-neighbor fill")

try:
    import torch  # type: ignore  # noqa: F401
    HAS_TORCH = True
except ImportError:  # pragma: no cover
    HAS_TORCH = False


class AmodalCompleter:
    """Complete occluded regions of character layers.

    Given the visible (known) pixels and a mask of the occluded region that
    *should* be filled in, this class produces a plausible completion. Used
    when extracting layers such as ``hair_back`` (partially hidden by the
    face) or ``clothes`` (partially hidden by arms).
    """

    #: 超过这个像素数的遮挡区改走扩散补画。
    #:
    #: Telea 沿边界法向推色，小洞效果好；但被脸/衣服整块压住的洞（几万像素）
    #: 会推出放射状条纹，动起来非常明显。扩散解在洞内是调和函数，颜色从四周
    #: 平滑过渡，平涂风格的动漫色块上几乎看不出补痕。
    LARGE_HOLE_PIXELS = 4096
    #: 扩散迭代上限与收敛阈值（单通道灰度差）。
    DIFFUSION_MAX_ITERS = 512
    DIFFUSION_TOL = 0.05

    #: 各补画方法的基线可信度。按方法而非像素内容打分，单调、可解释：
    #: 扩散在平涂上有边界约束；Telea 小洞可用；最近邻兜底只保证不漏底。
    #: 方法先验与内容证据（content_evidence）分开记录，两者不可互相替代。
    COMPLETION_CONFIDENCE = {
        "diffusion": 0.40,
        "telea": 0.60,
        "simple_fill": 0.30,
        "none": 0.0,
        "unknown": 0.0,
    }

    #: 边界色差达到这个 RGB 均值绝对差时，边界连续性记为 0。
    BOUNDARY_TOLERANCE = 48.0
    #: 调色板一致性的通道余量下限（可见区通道跨度很窄时也要留出抗锯齿余量）。
    PALETTE_MARGIN = 16

    #: 纹理保持分：补画区与可见区的颜色标准差之比，落在 [1/ratio, ratio]
    #: 之外开始扣分。3 倍是标定得到的宽容度（±3 倍以内的纹理强弱都算合理）。
    TEXTURE_RATIO_TOLERANCE = 3.0
    #: 可见区标准差低于这个值时视为平涂，不做纹理判定（避免除零误伤）。
    TEXTURE_FLAT_STD = 3.0

    def __init__(self, device: str = "auto") -> None:
        """Initialize the completer.

        Args:
            device: Torch device string (``"auto"``, ``"cpu"``, ``"cuda"``).
                当前补画算法全部是 CPU 上的 OpenCV/NumPy 实现，参数保留只为
                与调用方（composer/workflow）的接口一致。
        """
        self.device = self._resolve_device(device)
        #: 最近一次 :meth:`complete` 实际使用的补画方法（供 composer 记入
        #: manifest；``None`` 表示还没调用过）。
        self.last_method: Optional[str] = None
        #: 最近一次补画的**内容证据**：洞面积、边界连续性、调色板一致性与
        #: 综合内容评分。与 ``COMPLETION_CONFIDENCE``（方法先验）分开记录：
        #: 先验说明「这个方法一般多可信」，这里说明「这一块补得怎么样」。
        self.last_evidence: Optional[Dict] = None
        log.debug(f"AmodalCompleter ready (cv2={HAS_CV2}, torch={HAS_TORCH}, device={self.device})")

    @staticmethod
    def _resolve_device(device: str) -> str:
        if device == "auto":
            if HAS_TORCH:
                import torch  # type: ignore
                return "cuda" if torch.cuda.is_available() else "cpu"
            return "cpu"
        return device

    # ------------------------------------------------------------------ public

    def complete(
        self,
        image: Image.Image,
        visible_mask: np.ndarray,
        occluded_mask: np.ndarray,
    ) -> Image.Image:
        """Fill in occluded regions of ``image``.

        Args:
            image: Full original image (RGB or RGBA). The visible content
                outside ``occluded_mask`` is preserved.
            visible_mask: Boolean ``(H, W)`` array marking known/visible pixels
                of the part being completed. These are the ONLY pixels fill
                colors may be derived from — the original image shows the
                front layer inside the occluded region, so treating the whole
                image as known would bleed front-layer colors into the fill.
            occluded_mask: Boolean ``(H, W)`` array marking pixels that need
                to be hallucinated for this part.

        Returns:
            RGBA PIL image with the occluded region filled in. The alpha
            channel is set to opaque on the union of visible + completed area.
        """
        if image.mode != "RGBA":
            image = image.convert("RGBA")
        arr = np.array(image)
        h, w = arr.shape[:2]

        vis = np.asarray(visible_mask, dtype=bool)
        occ = np.asarray(occluded_mask, dtype=bool)
        if vis.shape != (h, w):
            raise ValueError(f"visible_mask shape {vis.shape} != image shape {(h, w)}")
        if occ.shape != (h, w):
            raise ValueError(f"occluded_mask shape {occ.shape} != image shape {(h, w)}")

        self.last_evidence = None
        # Nothing to fill
        if not occ.any():
            log.debug("complete: no occluded pixels; returning image unchanged")
            self.last_method = "none"
            self.last_evidence = {
                "method": "none",
                "hole_pixels": 0,
                "visible_pixels": int(vis.sum()),
                "boundary_score": None,
                "palette_score": None,
                "support_score": None,
                "texture_score": None,
                "edge_score": None,
                "content_score": None,
                "semantic_flags": [],
            }
            return image

        target_pixels = vis | occ
        # 本层可见像素之外的区域一律视为待补：原图在遮挡区显示的是前排层的
        # 颜色，若只把 occ 标成待补，inpaint 会拿前排衣服色当已知色渗进来。
        known = vis & ~occ
        rgb = arr[:, :, :3].copy()

        unknown = (~known).astype(np.uint8) * 255
        self.last_method = "unknown"

        # 补画只有三条自有路线：大洞扩散（调和填充）、小洞 Telea、无 cv2 时
        # 最近邻兜底。没有任何学习式/外部补全后端。
        if HAS_CV2 and known.any():
            try:
                # 裁到目标包围盒再补：unknown 现在覆盖整张画布，全图 Telea
                # 会把几十万像素都推进 marching heap。已知像素全部在框内，
                # 填充结果不变。
                ys, xs = np.nonzero(target_pixels)
                pad = 8
                y0, y1 = max(0, int(ys.min()) - pad), min(h, int(ys.max()) + pad + 1)
                x0, x1 = max(0, int(xs.min()) - pad), min(w, int(xs.max()) + pad + 1)
                sub = np.ascontiguousarray(rgb[y0:y1, x0:x1])
                sub_unknown = np.ascontiguousarray(unknown[y0:y1, x0:x1])
                if int((sub_unknown > 0).sum()) >= self.LARGE_HOLE_PIXELS:
                    rgb[y0:y1, x0:x1] = self._diffusion_fill(sub, sub_unknown > 0)
                    self.last_method = "diffusion"
                else:
                    rgb[y0:y1, x0:x1] = self._inpaint_cv2(sub, sub_unknown)
                    self.last_method = "telea"
            except Exception as exc:
                log.warning(f"OpenCV inpainting failed ({exc}); using simple fill")
                rgb = self._simple_fill(rgb, occ, known=known)
                self.last_method = "simple_fill"
        else:
            rgb = self._simple_fill(rgb, occ, known=known)
            self.last_method = "simple_fill"

        # Composite: keep original visible pixels, take filled for occluded
        out_rgb = arr[:, :, :3].copy()
        out_rgb[occ] = rgb[occ]

        out_alpha = np.where(target_pixels, 255, 0).astype(np.uint8)
        out = np.dstack([out_rgb, out_alpha])

        evidence = self.content_evidence(rgb, vis, occ)
        evidence["method"] = self.last_method
        self.last_evidence = evidence
        return Image.fromarray(out, "RGBA")

    @classmethod
    def content_evidence(
        cls,
        filled_rgb: np.ndarray,
        visible_mask: np.ndarray,
        occluded_mask: np.ndarray,
    ) -> Dict:
        """给「这一块补得怎么样」打分，与方法先验分开。

        为什么需要：``COMPLETION_CONFIDENCE`` 只按方法名给固定分（扩散 0.4、
        Telea 0.6……），同一方法在平涂小洞和复杂遮挡上得分完全一样，既不能
        用于交付判断，也无法暴露补画失败。这里只看补画结果本身，四个轴：

        * ``boundary_score``：洞内侧一圈每个像素与它紧邻可见像素的**平均色差**
          （不是两圈均值之差——渐变、两色交界处均值天生差很多，真值补画也会
          被误判）。补画的边界应该和四周衔接；色差越大越可能是错色/条纹。
        * ``palette_score``：补出来的像素有多少落在可见区颜色范围（含余量）
          之外。整块灰底、越界色渗出都会在这里掉分。
        * ``support_score``：洞的相邻外圈里有多少像素**属于本层的可见像素**。
          本层可见像素离洞很远时，补画实际上是在别的部件颜色上外推——这是
          「局部连续但语义错误」的第一个来源（例如后排头发被脸压住，四周
          全是皮肤色）。
        * ``texture_score``：补画区与可见区的颜色标准差之比。最近邻/扩散把
          纹理区抹成一块平板时该比值趋近 0，是这类语义错误的第二个来源。

        ``semantic_flags`` 把上述失分点写成机器可读的标签，供清单/审计直接
        引用，而不是让使用者去猜分数含义。

        分数仍不等于「语义一定正确」——那需要带标注的真值评估；但它能把
        「方法先验」和「本块内容证据」分开，并覆盖纯局部指标看不到的两类
        语义错误。
        """
        vis = np.asarray(visible_mask, dtype=bool)
        occ = np.asarray(occluded_mask, dtype=bool)
        rgb = np.asarray(filled_rgb)
        evidence: Dict = {
            "hole_pixels": int(occ.sum()),
            "visible_pixels": int(vis.sum()),
            "boundary_score": None,
            "palette_score": None,
            "support_score": None,
            "texture_score": None,
            "edge_score": None,
            "content_score": None,
            "semantic_flags": [],
        }
        if not occ.any() or not vis.any():
            return evidence

        filled = rgb[occ].astype(np.float32)
        known = rgb[vis].astype(np.float32)
        if HAS_CV2:
            kernel = np.ones((3, 3), np.uint8)
            ring_in = cv2.dilate(vis.astype(np.uint8), kernel).astype(bool) & occ
            if ring_in.any() and vis.any():
                # 每个洞边像素只与它**紧邻**的可见像素比色差，而不是比两圈均值：
                # 洞两侧本来就是不同颜色（渐变、两色交界）时，环均值天生差很多，
                # 连"完美补画"都拿不到高分（标定时真值补画只有 0.798）。
                vis_f = vis.astype(np.float32)
                num = cv2.boxFilter(
                    rgb.astype(np.float32) * vis_f[..., None], -1, (3, 3),
                    normalize=False)
                den = cv2.boxFilter(vis_f, -1, (3, 3), normalize=False)
                ok = ring_in & (den > 0)
                if ok.any():
                    local = num[ok] / den[ok][:, None]
                    # 取中位数而不是均值：真值补画在层内描线/阴影交界处也有少数
                    # 像素色差很大，均值会被这些离群点拉低（标定时真值补画只能
                    # 拿 0.73），中位数才反映"整圈是否衔接得上"。
                    delta = float(np.median(np.abs(
                        rgb[ok].astype(np.float32) - local).mean(axis=1)))
                    evidence["boundary_score"] = round(
                        max(0.0, 1.0 - delta / cls.BOUNDARY_TOLERANCE), 4)

            # 邻域支撑：洞外一圈里属于本层可见像素的比例。低于一半说明补画
            # 主要在被别的部件包围的空洞里外推颜色。
            ring_out = cv2.dilate(occ.astype(np.uint8), kernel).astype(bool) & ~occ
            if ring_out.any():
                evidence["support_score"] = round(
                    float((ring_out & vis).sum()) / float(ring_out.sum()), 4)

            # 结构延续：洞外圈有描线/边的地方，洞里是否也有边接上。最近邻/平板
            # 补画会把线整根截断——这是"局部连续但语义错误"的第三类证据。
            gray = cv2.cvtColor(np.ascontiguousarray(rgb, dtype=np.uint8),
                                cv2.COLOR_RGB2GRAY)
            edge = cv2.Canny(gray, 40, 120) > 0
            edge_ring = edge & ring_out
            if int(edge_ring.sum()) >= 8:
                big = np.ones((11, 11), np.uint8)
                inner_near = cv2.dilate(
                    edge_ring.astype(np.uint8), big).astype(bool) & occ & edge
                continued = cv2.dilate(
                    inner_near.astype(np.uint8), big).astype(bool) & edge_ring
                evidence["edge_score"] = round(
                    float(continued.sum()) / float(edge_ring.sum()), 4)

        low = known.min(axis=0)
        high = known.max(axis=0)
        margin = np.maximum(cls.PALETTE_MARGIN, (high - low) * 0.15)
        outside = ((filled < low - margin) | (filled > high + margin)).any(axis=1)
        evidence["palette_score"] = round(1.0 - float(outside.mean()), 4)

        # 纹理保持：补画区 vs 可见区的颜色离散度。可见区本身是平涂（std 很小）
        # 时不做判定，避免把"平涂补平涂"误判成抹平。
        known_std = float(np.linalg.norm(known.std(axis=0)))
        fill_std = float(np.linalg.norm(filled.std(axis=0)))
        if known_std < cls.TEXTURE_FLAT_STD:
            evidence["texture_score"] = 1.0
        else:
            ratio = max(fill_std, 1e-3) / known_std
            worst = cls.TEXTURE_RATIO_TOLERANCE
            if ratio >= 1.0:
                ratio = min(ratio, worst)
                evidence["texture_score"] = round(
                    max(0.0, 1.0 - np.log(ratio) / np.log(worst)), 4)
            else:
                evidence["texture_score"] = round(
                    max(0.0, 1.0 - np.log(1.0 / max(ratio, 1.0 / worst)) / np.log(worst)), 4)

        boundary = evidence["boundary_score"]
        palette = evidence["palette_score"]
        support = evidence["support_score"]
        texture = evidence["texture_score"]
        edge = evidence["edge_score"]
        parts = [
            (0.35, boundary), (0.25, palette), (0.15, support),
            (0.10, texture), (0.15, edge),
        ]
        available = [(wgt, val) for wgt, val in parts if val is not None]
        if available:
            total_w = sum(wgt for wgt, _ in available)
            evidence["content_score"] = round(
                sum(wgt * val for wgt, val in available) / total_w, 4)

        flags = []
        if boundary is not None and boundary < 0.5:
            flags.append("boundary_discontinuity")
        if palette < 0.5:
            flags.append("palette_drift")
        if support is not None and support < 0.5:
            flags.append("extrapolated_support")
        if texture is not None and texture < 0.5:
            flags.append("texture_flattened")
        if edge is not None and edge < 0.5:
            flags.append("structure_not_continued")
        evidence["semantic_flags"] = flags
        return evidence

    # --------------------------------------------------------------- internal

    def _diffusion_fill(
        self,
        image: np.ndarray,
        hole: np.ndarray,
        max_iters: Optional[int] = None,
        tol: Optional[float] = None,
    ) -> np.ndarray:
        """用各向同性扩散补画大片遮挡区（Laplace 调和填充）。

        已知像素在迭代中保持钉死，未知像素反复取 3x3 邻域均值，收敛后洞内是
        调和函数：颜色从四周平滑过渡，不产生 Telea 那样的放射状条纹。

        Args:
            image: RGB uint8 数组 ``(H, W, 3)``。
            hole: 布尔数组 ``(H, W)``，True 表示要补的像素。
            max_iters: 迭代上限，默认 :attr:`DIFFUSION_MAX_ITERS`。
            tol: 收敛阈值（灰度平均变化），默认 :attr:`DIFFUSION_TOL`。

        Returns:
            补画后的 RGB uint8 数组，形状同 ``image``。
        """
        out = np.asarray(image, dtype=np.uint8).copy()
        fill = np.asarray(hole, dtype=bool)
        if not fill.any() or fill.all():
            # 全未知时没有边界条件，直接给中性灰
            if fill.all():
                out[fill] = (128, 128, 128)
            return out
        if not HAS_CV2:  # pragma: no cover - 依赖 cv2.blur
            return self._simple_fill(out, fill, known=~fill)

        max_iters = self.DIFFUSION_MAX_ITERS if max_iters is None else int(max_iters)
        tol = self.DIFFUSION_TOL if tol is None else float(tol)

        original = out.astype(np.float32)
        cur = original.copy()
        # 未知像素先取可见区均值做初值，收敛更快，也避免纯黑初值在大洞里
        # 需要几百轮才扩散到边界色。
        cur[fill] = original[~fill].mean(axis=0)

        for i in range(max_iters):
            blurred = cv2.blur(cur, (3, 3))
            prev = cur[fill].copy()
            cur[fill] = blurred[fill]
            cur[~fill] = original[~fill]  # 已知像素始终钉死
            if i % 8 == 0 and np.abs(cur[fill] - prev).mean() < tol:
                break
        return np.clip(cur, 0, 255).astype(np.uint8)

    def _inpaint_cv2(self, image: np.ndarray, mask: np.ndarray) -> np.ndarray:
        """Inpaint using OpenCV's Telea algorithm.

        Args:
            image: RGB uint8 array of shape ``(H, W, 3)``.
            mask: uint8 array (H, W) with 255 marking areas to fill.

        Returns:
            Inpainted RGB uint8 array.
        """
        # cv2 expects BGR
        bgr = cv2.cvtColor(image, cv2.COLOR_RGB2BGR)
        radius = max(3, min(15, int(round(min(image.shape[:2]) * 0.02))))
        result_bgr = cv2.inpaint(bgr, mask, radius, cv2.INPAINT_TELEA)
        return cv2.cvtColor(result_bgr, cv2.COLOR_BGR2RGB)

    def _simple_fill(
        self,
        image: np.ndarray,
        mask: np.ndarray,
        known: Optional[np.ndarray] = None,
    ) -> np.ndarray:
        """Nearest-neighbor color fill — ultimate fallback.

        Iteratively dilates known pixels into the masked region using a
        3x3 max-filter over distance. Produces a soft color-bleed fill rather
        than hard edges.

        Args:
            image: RGB uint8 array ``(H, W, 3)``.
            mask: Boolean array ``(H, W)`` (True = fill).
            known: Boolean array ``(H, W)`` of pixels colors may propagate
                from. Defaults to ``~mask``; callers completing a part must
                pass the part's own visible pixels so front-layer colors
                never enter the fill.

        Returns:
            RGB uint8 array with masked pixels filled.
        """
        h, w = image.shape[:2]
        fill = np.asarray(mask, dtype=bool)
        if known is None:
            known = ~fill
        else:
            known = np.asarray(known, dtype=bool) & ~fill
        # If we have no known pixels, just return mid-gray fill
        if not known.any():
            out = image.copy()
            out[fill] = (128, 128, 128)
            return out

        result = image.copy().astype(np.float32)

        if HAS_CV2:
            # Use cv2.distanceTransform to find nearest known pixel for each
            # masked pixel and copy its color via repeated dilation blending.
            try:
                # Repeatedly dilate known region inward to propagate color.
                # 只需覆盖 fill 区即可停：known 现在可能只是画布的一小块，
                # 推进到全画布 known 会白跑几百轮。
                cur_known = known.copy()
                iter_img = result.copy()
                kernel = np.ones((3, 3), np.uint8)
                while not cur_known[fill].all():
                    dilated = cv2.dilate(cur_known.astype(np.uint8), kernel, iterations=1).astype(bool)
                    new_pixels = dilated & ~cur_known
                    if not new_pixels.any():
                        break
                    # Average of 3x3 known neighbors；未知像素的残值必须先清零，
                    # 否则 sum 里混着前排颜色而 cnt 只数已知像素，均值会污染。
                    known_img = iter_img * cur_known[..., None]
                    sum_rgb = cv2.boxFilter(known_img, ddepth=-1, ksize=(3, 3), normalize=False)
                    cnt = cv2.boxFilter(cur_known.astype(np.float32), ddepth=-1, ksize=(3, 3), normalize=False)
                    cnt = np.maximum(cnt, 1.0)
                    avg = sum_rgb / cnt[..., None]
                    iter_img[new_pixels] = avg[new_pixels]
                    cur_known = dilated
                iter_img[fill & ~cur_known] = (128, 128, 128)
                return np.clip(iter_img, 0, 255).astype(np.uint8)
            except Exception as exc:
                log.warning(f"cv2-based simple_fill failed ({exc}); using pure numpy")

        # Pure numpy fallback: iterative 3x3 neighborhood-average dilations.
        # Each pass extends known coverage by one pixel with the local mean.
        cur = result.copy()
        cur_known = known.copy()
        max_iters = max(h, w)
        for _ in range(max_iters):
            if cur_known[fill].all():
                break
            # Compute 3x3 sum over known values and known-count
            padded = np.pad(cur, ((1, 1), (1, 1), (0, 0)), mode="edge")
            padded_known = np.pad(cur_known, 1, mode="constant", constant_values=False)
            neighbor_sum = np.zeros_like(cur, dtype=np.float32)
            neighbor_cnt = np.zeros((h, w), dtype=np.float32)
            for dy in range(3):
                for dx in range(3):
                    if dy == 1 and dx == 1:
                        # center handled below
                        continue
                    slab = padded[dy:dy + h, dx:dx + w]
                    kslab = padded_known[dy:dy + h, dx:dx + w]
                    neighbor_sum[kslab] += slab[kslab]
                    neighbor_cnt[kslab] += 1.0
            # Also include center if known
            center_known = cur_known
            neighbor_sum[center_known] += cur[center_known]
            neighbor_cnt[center_known] += 1.0
            new_pixels = (~cur_known) & (neighbor_cnt > 0)
            if not new_pixels.any():
                break
            avg = neighbor_sum[new_pixels] / neighbor_cnt[new_pixels, None]
            cur[new_pixels] = avg
            cur_known |= new_pixels
        # Any still-unknown fill pixels get neutral gray
        if not cur_known[fill].all():
            cur[fill & ~cur_known] = (128, 128, 128)
        return cur.astype(np.uint8)
