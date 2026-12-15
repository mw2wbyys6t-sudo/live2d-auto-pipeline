#!/usr/bin/env python3
"""
Pygmalion Studio - Amodal Completion

Fills in occluded regions (e.g. hair behind the face, clothes behind arms)
so that extracted layers remain complete as standalone textures for Live2D
rigging. Primary method is OpenCV inpainting; falls back to nearest-neighbor
color fill if OpenCV is unavailable, and exposes a stub for a learned
pix2gestalt-style model.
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
    #: 学习式补画最可信；扩散在平涂上有边界约束；Telea 小洞可用；
    #: 最近邻兜底只保证不漏底。
    COMPLETION_CONFIDENCE = {
        "pix2gestalt": 0.90,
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

    def __init__(self, device: str = "auto") -> None:
        """Initialize the completer.

        Args:
            device: Torch device string (``"auto"``, ``"cpu"``, ``"cuda"``).
                Only meaningful for the learned pix2gestalt stub.
        """
        self.device = self._resolve_device(device)
        self._pix2gestalt = None  # lazily loaded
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
                "content_score": None,
            }
            return image

        target_pixels = vis | occ
        # 本层可见像素之外的区域一律视为待补：原图在遮挡区显示的是前排层的
        # 颜色，若只把 occ 标成待补，inpaint 会拿前排衣服色当已知色渗进来。
        known = vis & ~occ
        rgb = arr[:, :, :3].copy()

        unknown = (~known).astype(np.uint8) * 255

        filled: Optional[np.ndarray] = None

        # 1) Try pix2gestalt learned model if available
        self.last_method = "unknown"
        try:
            filled = self._inpaint_pix2gestalt(Image.fromarray(rgb, "RGB"), ~known)
            if filled is not None:
                rgb = np.array(filled.convert("RGB"))
                self.last_method = "pix2gestalt"
        except Exception as exc:  # pragma: no cover - model/runtime
            log.warning(f"pix2gestalt inpainting failed ({exc}); trying cv2")

        # 2) OpenCV Telea inpainting on RGB
        if filled is None and HAS_CV2 and known.any():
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
        elif filled is None:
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

        为什么需要：``COMPLETION_CONFIDENCE`` 只按方法名给固定分（学习式 0.9、
        Telea 0.6……），同一方法在平涂小洞和复杂遮挡上得分完全一样，既不能
        用于交付判断，也无法暴露补画失败。这里只看补画结果本身：

        * ``boundary_score``：洞内侧一圈与洞外可见一圈的**平均色差**。补画的
          边界应该和四周衔接；色差越大越可能是错色/条纹。
        * ``palette_score``：补出来的像素有多少落在可见区颜色范围（含余量）
          之外。整块灰底、越界色渗出都会在这里掉分。
        * ``content_score``：两者加权（各 0.6 / 0.4，边界缺失时只用调色板）。

        分数不代表语义正确（那需要真实学习式补全与标注评估），但它把「方法
        先验」和「本块内容证据」分成了两个可独立核对的字段。
        """
        vis = np.asarray(visible_mask, dtype=bool)
        occ = np.asarray(occluded_mask, dtype=bool)
        rgb = np.asarray(filled_rgb)
        evidence: Dict = {
            "hole_pixels": int(occ.sum()),
            "visible_pixels": int(vis.sum()),
            "boundary_score": None,
            "palette_score": None,
            "content_score": None,
        }
        if not occ.any() or not vis.any():
            return evidence

        filled = rgb[occ].astype(np.float32)
        known = rgb[vis].astype(np.float32)
        if HAS_CV2:
            kernel = np.ones((3, 3), np.uint8)
            ring_out = cv2.dilate(occ.astype(np.uint8), kernel).astype(bool) & vis
            ring_in = cv2.dilate(vis.astype(np.uint8), kernel).astype(bool) & occ
            if ring_out.any() and ring_in.any():
                delta = float(np.abs(rgb[ring_in].astype(np.float32).mean(axis=0)
                                     - rgb[ring_out].astype(np.float32).mean(axis=0)).mean())
                evidence["boundary_score"] = round(
                    max(0.0, 1.0 - delta / cls.BOUNDARY_TOLERANCE), 4)

        low = known.min(axis=0)
        high = known.max(axis=0)
        margin = np.maximum(cls.PALETTE_MARGIN, (high - low) * 0.15)
        outside = ((filled < low - margin) | (filled > high + margin)).any(axis=1)
        evidence["palette_score"] = round(1.0 - float(outside.mean()), 4)

        boundary = evidence["boundary_score"]
        palette = evidence["palette_score"]
        if boundary is None:
            evidence["content_score"] = palette
        else:
            evidence["content_score"] = round(0.6 * boundary + 0.4 * palette, 4)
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

    def _inpaint_pix2gestalt(
        self,
        image: Image.Image,
        occluded_mask: np.ndarray,
    ) -> Optional[Image.Image]:
        """Stub for a learned pix2gestalt-style amodal completion model.

        This hook exists so that future integration of a generative inpainter
        does not require changing call sites. It currently returns ``None``
        (meaning "not available") unless a ``_pix2gestalt`` object has been
        injected with a callable ``__call__(image, mask) -> Image``.

        Args:
            image: RGB source image.
            occluded_mask: Boolean mask of pixels to fill.

        Returns:
            Filled RGB PIL Image or ``None`` if no model is available.
        """
        if self._pix2gestalt is None:
            # Try to load gracefully
            try:  # pragma: no cover - optional integration
                import importlib  # noqa: F401 (placeholder for future model)
                # from somemodule import Pix2Gestalt  # type: ignore
                # self._pix2gestalt = Pix2Gestalt(device=self.device)
            except Exception:
                return None
            if self._pix2gestalt is None:
                return None

        try:  # pragma: no cover - optional integration
            mask_img = Image.fromarray((occluded_mask.astype(np.uint8) * 255), "L")
            result = self._pix2gestalt(image, mask_img)  # type: ignore[misc]
            return result.convert("RGB") if hasattr(result, "convert") else result
        except Exception as exc:
            log.warning(f"pix2gestalt call failed: {exc}")
            return None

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
