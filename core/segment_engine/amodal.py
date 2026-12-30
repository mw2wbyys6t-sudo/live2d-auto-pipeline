#!/usr/bin/env python3
"""
Pygmalion Studio - Amodal Completion

Fills in occluded regions (e.g. hair behind the face, clothes behind arms)
so that extracted layers remain complete as standalone textures for Live2D
rigging. Local LaMa refines the classical underpainting when installed.

``content_evidence`` scores each completion on six independent axes
(boundary continuity, palette conformance, neighbour support, texture
preservation, structure continuation, gradient/detail consistency). The last
four exist specifically for the blind spot of purely local scores — a fill can
be *locally* continuous yet semantically wrong (nearest-neighbour smearing
turns a textured region into a flat plateau, cuts off line work at the hole
edge, extrapolates a layer's colour across another part, or smooths away the
line work / text that sits right next to the hole).

The gradient axis is deliberately *not* just another weighted term: a weighted
mean lets four healthy axes outvote one collapsed axis (measured: a fill with
detail 0.06 still scored 0.78), so detail retention is applied as a necessary
condition — the final score is capped by it.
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


def _plane_rate(lum: np.ndarray, mask: np.ndarray) -> float:
    """区域内亮度对坐标做最小二乘平面拟合，返回斜率模长（灰度/像素）。

    用来描述「阴影/渐变有多陡」：0 表示平涂，几以上表示强方向性明暗变化。
    只作为诊断量记录，不参与评分（原因见 ``content_evidence`` 的说明）。
    """
    ys, xs = np.nonzero(mask)
    if xs.size < 8:  # 少于 8 个像素的平面拟合没有意义
        return 0.0
    design = np.stack([
        xs.astype(np.float64), ys.astype(np.float64), np.ones_like(xs, dtype=np.float64),
    ], axis=1)
    coef, *_ = np.linalg.lstsq(design, lum[mask].astype(np.float64), rcond=None)
    return float(np.hypot(coef[0], coef[1]))


def lock_columns(visible):
    """Column indices in a sheared frame aligned with the visible strand."""
    ys, xs = np.nonzero(visible)
    mid = (ys.min() + ys.max()) * .5
    low = ys > mid
    slope = (np.median(xs[low]) - np.median(xs[~low])) / (
        np.median(ys[low]) - np.median(ys[~low]))
    height, width = visible.shape
    offsets = np.rint(np.arange(height) * np.clip(slope, -.6, .6)).astype(int)
    return np.arange(width)[None, :] + offsets.max() - offsets[:, None]


def _transfer_lock_texture(source, known, occ, tone, distance):
    """Interpolate colours along the lock only between supported endpoints."""
    height, width = known.shape
    cols = lock_columns(known)
    rows = np.arange(height, dtype=np.int32)[:, None]
    aligned = np.zeros((height, int(cols.max()) + 1), bool)
    aligned[rows, cols] = known
    above = np.maximum.accumulate(np.where(aligned, rows, -1), axis=0)
    below = np.minimum.accumulate(np.where(aligned, rows, height)[::-1], axis=0)[::-1]
    y, x = np.nonzero(occ)
    c = cols[y, x]
    a, b = above[y, c], below[y, c]
    valid = (a >= 0) & (b < height) & (b - a <= height // 3 + 1) & (b - a >= 5)
    a, b, c = a[valid], b[valid], c[valid]
    if not len(a):
        return

    def sample(endpoint, direction):
        # A single boundary pixel may contain skin or garment antialiasing.
        # Follow the same strand inward, stopping at the next visibility break.
        indices = endpoint[:, None] + direction * np.arange(7)
        indices = np.clip(indices, 0, height - 1)
        supported = np.logical_and.accumulate(aligned[indices, c[:, None]], axis=1)
        colors = source[indices, np.clip(c[:, None] - cols[indices, 0], 0, width - 1)]
        return np.nanmedian(np.where(supported[..., None], colors, np.nan), axis=1)

    start = sample(a, -1)
    end = sample(b, 1)
    t = ((y[valid] - a) / (b - a))[:, None]
    mix = np.clip(distance[occ][valid, None] / 3, 0, .94)
    transfer = (1 - t) * start + t * end
    # Neutral seams can persist for several rows along a garment boundary.
    # Only tint those samples when the visible lock has a consistent strong hue.
    palette = source[known].astype(np.float32)
    chroma = palette - palette.mean(axis=1, keepdims=True)
    hue = np.median(chroma, axis=0)
    strength = np.ptp(hue)
    if strength > 35 and np.mean(chroma @ hue > .35 * (hue @ hue)) > .75:
        neutral = np.clip(1 - np.ptp(transfer, axis=1) / strength, 0, 1)[:, None]
        level = transfer.mean(axis=1, keepdims=True)
        midtone = np.median(palette.mean(axis=1))
        target = np.minimum(level, midtone * 1.15) + hue
        transfer += neutral * np.clip(level / 90, 0, 1) * (target - transfer)
    tone[valid] += mix * (np.clip(transfer, 0, 255) - tone[valid])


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

    #: 各补画方法的静态先验（非像素内容质量评分）：Laplace 调和填充（旧键名
    #: diffusion）在平涂上有边界约束；Telea 适合小洞；最近邻兜底只保证不漏底。
    #: 实际边界连续性见 last_completion_info；方法先验与内容证据（content_evidence）
    #: 分开记录，两者不可互相替代。
    COMPLETION_CONFIDENCE = {
        "lama_onnx": 0.65,
        # No calibrated quality prior is available for generated hidden parts.
        "sd15_inpaint": 0.0,
        "mirror_texture": 0.55,
        "laplace_harmonic": 0.40,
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

    #: 梯度/细节一致性：洞外一圈灰度高频（``|L - σ2 高斯|``）的中位数区间。
    #: 低于 ``FLOOR`` 视为平涂/软阴影，不要求补画带细节；达到 ``FULL`` 说明
    #: 紧邻区域是线稿、文字、描边级结构，补画必须保留同量级细节，否则按比例
    #: 扣分（中间线性过渡，避免阈值悬崖）。这两个值由
    #: ``tools/calibrate_content_score.py`` 的实测分布定：demo 图上文字区域的
    #: 环高频中位数 14~16，而可用样本里最高的线稿环境只有 7.9。
    DETAIL_HF_FLOOR = 6.0
    DETAIL_HF_FULL = 14.0
    #: 补画区高频能量相对洞外环的期望比例（1.0 = 与周围同量级）。
    DETAIL_TARGET_RATIO = 1.0
    #: 近邻环宽度 = 洞跨度 × 该比例（下限 4px）。
    DETAIL_RING_FRAC = 0.25
    #: 细节保留度低于这个值时给出 ``detail_flattened`` 标签。
    DETAIL_FLAG_BELOW = 0.5

    def __init__(self, device: str = "auto") -> None:
        """Initialize the completer.

        Args:
            device: Torch device string (``"auto"``, ``"cpu"``, ``"cuda"``).
                Used for compatibility with the calling workflow. Classical
                methods run on CPU. The selected local model resolves its own
                available inference device and records it in the evidence.
        """
        self.device = self._resolve_device(device)
        #: 最近一次 :meth:`complete` 实际使用的补画方法（供 composer 记入
        #: manifest；``None`` 表示还没调用过）。
        self.last_method: Optional[str] = None
        #: 最近一次 :meth:`complete` 的结构化证据（方法、先验、填充面积、边界色差）。
        self.last_completion_info: Optional[dict] = None
        #: 最近一次补画的**内容证据**：洞面积、边界连续性、调色板一致性与
        #: 综合内容评分。与 ``COMPLETION_CONFIDENCE``（方法先验）分开记录：
        #: 先验说明「这个方法一般多可信」，这里说明「这一块补得怎么样」。
        self.last_evidence: Optional[Dict] = None
        log.debug(f"AmodalCompleter ready (cv2={HAS_CV2}, device={self.device})")

    @staticmethod
    def _resolve_device(device: str) -> str:
        if device == "auto":
            # A queued CPU worker must not load the diffusion runtime on import.
            try:
                import torch  # type: ignore
            except ImportError:
                return "cpu"
            return "cuda" if torch.cuda.is_available() else "cpu"
        return device

    # ------------------------------------------------------------------ public

    @staticmethod
    def _skin_completion(rgb, known, occ, predicted):
        """Reconstruct the underpainting below moving facial features.

        The visible skin tone is fitted independently per portrait. Ink, hair
        and other occluders must not become the boundary conditions of an
        empty eye socket. Limit colour drift only inside the hidden mask.
        """
        if known.sum() < 96 or not occ.any():
            return predicted, {}
        yy, xx = np.where(known | occ)
        roi = np.s_[yy.min():yy.max()+1, xx.min():xx.max()+1]
        k = known[roi]
        source = rgb[roi].astype(np.float32)
        gen = predicted[roi].astype(np.float32)
        y, x = np.indices(k.shape, dtype=np.float32)
        y = y / max(1, k.shape[0]-1)
        x = x / max(1, k.shape[1]-1)
        inner = k & (x>.17) & (x<.83) & (y>.38) & (y<.89)
        if inner.sum() < 64:
            inner = k
        median = np.median(source[inner], axis=0)
        distances = np.linalg.norm(source-median, axis=-1)
        cutoff = float(np.clip(3.5*np.median(distances[inner]), 27., 78.))
        good = k & (distances < cutoff)
        if good.sum() < 60 or good.sum() < .18 * k.sum():
            return predicted, {}
        # A robust low-order illumination field, followed by local residual
        # correction, extrapolates across the forehead and eye openings.
        basis = np.stack([np.ones_like(x), x, y, x*y, x*x, y*y], axis=-1)
        A = basis[good]
        b = source[good]
        weights = np.ones(len(A), dtype=np.float32)
        for _ in range(3):
            sample = A.T*weights
            fit = np.linalg.solve(sample@A+np.eye(6)*.025, sample@b)
            resid = np.linalg.norm(A@fit - b, axis=1)
            weights = np.minimum(1., 11./np.maximum(resid, 1e-6))
        trend = basis@fit
        low, high = np.percentile(b, [3,97], axis=0)
        trend = np.clip(trend, low-5, high+5)
        residual = (source-trend)*good[...,None]
        for sigma in (max(1.2,min(k.shape)*.04), max(1.,min(k.shape)*.013)):
            den = cv2.GaussianBlur(good.astype(np.float32), (0,0), sigma)
            corr = cv2.GaussianBlur(residual, (0,0), sigma)
            trend += corr / np.maximum(.16, den[...,None])
            residual = (source-trend)*good[...,None]
        error = np.linalg.norm(gen-trend, axis=2)
        trust = np.clip((cutoff-error)/(.75*cutoff),0.,1.)[...,None]
        result = predicted.copy()
        fill = occ[roi]
        result[roi][fill] = np.clip(trend*(1.-trust)+gen*trust,0.,255.)[fill].round().astype("uint8")
        return result, {"basis": "robust_local_skin", "samples": int(good.sum()),
                        "adjusted_pixels": int(((trust[...,0]<.99)&fill).sum()),
                        "median_visible_rgb": median.tolist(),
                        "generator_fraction": round(float(trust[...,0][fill].mean()),4)}

    @staticmethod
    def _extend_waist(rgb, known, occ, waistband):
        """Extend the visible textile colours through a short hidden overlap."""
        h = known.shape[0]
        band = np.asarray(waistband, dtype=bool)
        if band.shape != known.shape:
            raise ValueError("Waistband must match the layer canvas")
        y = band.argmax(axis=0)
        x = np.flatnonzero(band.any(axis=0) & (y >= 2))
        y = y[x]
        supported = known[y-1, x] & known[y-2, x] & occ[y, x]
        x, y = x[supported], y[supported]
        if not x.size:
            return 0
        # Stop at any interruption. Never sample the garment in front.
        edge = rgb[y-1, x].copy()
        # A one-row highlight at the cut should not become a long stripe.
        rows = y[:, None] - np.arange(1, 6)
        stable = (y >= 5) & known[rows.clip(min=0), x[:, None]].all(axis=1)
        if stable.any():
            edge[stable] = np.median(rgb[rows[stable], x[stable, None]], axis=1)
        active = np.ones(x.size, dtype=bool)
        changed = 0
        for offset in range(min(32, max(2, round(h * .018)))):
            row = np.minimum(y + offset, h - 1)
            active &= (y + offset < h) & occ[row, x] & ~known[row, x]
            if not active.any():
                break
            rgb[row[active], x[active]] = edge[active]
            changed += int(active.sum())
        return changed

    @staticmethod
    def _shade_long_lock(rgb, known, occ, prediction):
        """Continue nearby strand colours and shade the exposed outer contour."""
        y, x = np.nonzero(known)
        if x.size < 256 or np.ptp(y) < 1.6 * (np.ptp(x) + 1):
            return 0
        # Bound the distance fields and RGB buffers to this lock.
        left, top, width, height = cv2.boundingRect((known | occ).astype(np.uint8))
        box = np.s_[top:top + height, left:left + width]
        known, occ = known[box], occ[box]
        prediction = prediction[box]
        samples = rgb[box][known].astype(np.float32)
        light = samples @ np.array([.299, .587, .114])
        dark, high = np.percentile(light, [8, 90])
        if high - dark < 30:
            return 0
        ink = np.median(samples[light <= dark], axis=0)
        # Labels index only the visible lock, never the foreground occluder.
        distance, labels = cv2.distanceTransformWithLabels(
            (~known).astype(np.uint8), cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)
        palette = np.zeros((labels.max() + 1, 3), np.float32)
        palette[labels[known]] = samples
        near = cv2.GaussianBlur(palette[labels], (5, 5), 1.1)
        edge = cv2.distanceTransform(np.pad((known | occ).astype(np.uint8), 1),
                                     cv2.DIST_L2, 5)[1:-1, 1:-1]
        # Fade source transfer away from contact to avoid stretching highlights.
        blend = (.76 * np.exp(-distance[occ] / 5))[:, None]
        tone = prediction[occ] * (1 - blend) + near[occ] * blend
        if height >= 80:
            _transfer_lock_texture(rgb[box], known, occ, tone, distance)
        width = np.clip(np.ptp(y) / 180, 1, 4)
        shade = .90 * np.exp(-(edge[occ] - 1) / width)
        shaded = tone + (ink - tone) * shade[:, None]
        # Ease the dark contour into the actual strand at its attachment.
        contact = np.clip(1.5 - distance[occ] * .65, 0, .75)[:, None]
        anchor = palette[labels[occ]]
        # Avoid extending neutral garment edges or skin into a saturated lock.
        hue = np.median(samples - samples.mean(axis=1, keepdims=True), axis=0)
        if np.ptp(hue) > 35:
            aligned = (anchor - anchor.mean(axis=1, keepdims=True)) @ hue
            contact[aligned < .55 * (hue @ hue)] = 0
        prediction[occ] = np.clip(shaded + (anchor - shaded) * contact, 0, 255)
        return int(occ.sum())

    @staticmethod
    def _mirror_texture(source, known, occ):
        """Only borrow from an observed, locally verified symmetric counterpart."""
        columns = np.flatnonzero((known | occ).any(axis=0))
        if not len(columns) or occ.sum() < 16:
            return None
        axis_twice = int(columns[0] + columns[-1])
        y, x = np.nonzero(occ)
        mirror_x = axis_twice - x
        if np.any(mirror_x < 0) or np.any(mirror_x >= source.shape[1]):
            return None
        if not known[y, mirror_x].all():
            return None
        band = cv2.dilate(occ.astype(np.uint8), np.ones((9, 9), np.uint8)) > 0
        sy, sx = np.nonzero(band & known)
        paired = known[sy, axis_twice - sx]
        if paired.sum() < 32 or paired.sum() < .95 * len(sy):
            return None
        sy, sx = sy[paired], sx[paired]
        actual = source[sy, sx].astype(np.float32)
        residual = actual - source[sy, axis_twice - sx]
        mae = np.abs(residual).mean(axis=1)
        # Flat colours provide no alignment evidence. Veto asymmetric
        # accessories, outline mismatches and differently posed body parts.
        if (actual.std(axis=0).max() < 10 or mae.mean() > 6 or np.percentile(mae, 95) > 16):
            return None
        candidate = source.copy()
        candidate[y, x] = np.clip(np.rint(source[y, mirror_x] + np.median(residual, axis=0)), 0, 255)
        return candidate

    def complete(
        self,
        image: Image.Image,
        visible_mask: np.ndarray,
        occluded_mask: np.ndarray,
        *,
        part: str = "",
        strategy: str = "auto",
        waistband: Optional[np.ndarray] = None,
    ) -> Image.Image:
        """Fill in occluded regions of ``image``.

        Args:
            waistband: Optional lower garment mask locating the shirt seam.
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
            channel preserves visible source alpha and is opaque only on the
            completed area.
        """
        if strategy not in {"auto", "lama", "classical", "sd15"}:
            raise ValueError(f"Unknown completion strategy: {strategy}")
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

        self.last_method = None
        self.last_completion_info = None
        self.last_evidence = None
        # Nothing to fill
        if not occ.any():
            log.debug("complete: no occluded pixels; returning image unchanged")
            self.last_method = "none"
            self.last_completion_info = {
                "method": "none",
                "method_prior": self.COMPLETION_CONFIDENCE["none"],
                "is_learned": False,
                "filled_pixels": 0,
                "visible_pixels": int(vis.sum()),
                "boundary_rgb_mae": 0.0,
                "quality_note": "无遮挡区域需要补全",
            }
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
        fill_known = self._prefer_interior_known(arr[:, :, :3], known)
        rgb = arr[:, :, :3].copy()
        rgb[~fill_known] = 0

        unknown = (~fill_known).astype(np.uint8) * 255
        self.last_method = "unknown"

        # 先生成补画底色：大洞扩散（调和填充）、小洞 Telea、无 cv2 时
        # 最近邻兜底。本地模型随后只修改遮挡区。
        if HAS_CV2 and fill_known.any():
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
                    self.last_method = "laplace_harmonic"
                else:
                    rgb[y0:y1, x0:x1] = self._inpaint_cv2(sub, sub_unknown)
                    self.last_method = "telea"
            except Exception as exc:
                log.warning(f"OpenCV inpainting failed ({exc}); using simple fill")
                rgb = self._simple_fill(rgb, occ, known=fill_known)
                self.last_method = "simple_fill"
        else:
            rgb = self._simple_fill(rgb, occ, known=fill_known)
            self.last_method = "simple_fill"

        from .neural import generate
        reason = ""
        candidates = {}
        try:
            prediction = None if strategy in {"classical", "sd15"} else generate(arr[..., :3], fill_known, occ, rgb)
            if prediction is not None:
                # Evaluate only the actual visible colours and proposed fill.
                ys,xs=np.nonzero(known|occ)
                roi=np.s_[max(0,ys.min()-5):ys.max()+6,max(0,xs.min()-5):xs.max()+6]
                for label, candidate in ((self.last_method,rgb),("lama_onnx",prediction)):
                    patch=candidate[roi].copy()
                    patch[known[roi]]=arr[roi][known[roi],:3]
                    metrics=self.content_evidence(patch,known[roi],occ[roi])
                    candidates[label]={k:metrics.get(k) for k in
                        ("content_score","boundary_score","texture_score","palette_score","semantic_flags")}
                prior=candidates[self.last_method]
                learned=candidates["lama_onnx"]
                if strategy != 'lama' and (prior['content_score'] or 0) > (learned['content_score'] or 0)+.025 and (
                        prior['boundary_score'] or 0) >= (learned['boundary_score'] or 0):
                    reason="local candidate has better measured continuity and content"
                else:
                    rgb = prediction
                    self.last_method = "lama_onnx"
            else:
                reason = "classical requested" if strategy == "classical" else "weights unavailable or mask too small"
        except Exception as exc:
            reason = str(exc)
            log.warning(f"LaMa unavailable, keeping {self.last_method}: {exc}")
        # Composite: keep original visible pixels bit-exact, take filled for occluded
        if strategy == "lama" and self.last_method != "lama_onnx":
            raise ValueError("LaMa 不可用或选区过小，请检查模型文件和选区")
        generation_info = None
        if strategy == "sd15":
            from .sd15_inpaint import generate as generate_diffusion
            # Only this part's known pixels may guide its hidden continuation.
            # The original artwork contains other parts inside and around occ.
            isolated = np.zeros_like(arr)
            isolated[known] = arr[known]
            generated, generation_info = generate_diffusion(isolated, occ, part=part, seed=19)
            if (generated.shape != arr.shape or generated.dtype != np.uint8
                    or not np.array_equal(generated[~occ], isolated[~occ])):
                raise RuntimeError("生成式补画选区保护校验失败，未接受候选")
            rgb = generated[..., :3]
            self.last_method = "sd15_inpaint"
            reason = ""
        if strategy == "auto" and HAS_CV2 and part != "face":
            mirror = self._mirror_texture(arr[..., :3], known, occ)
            if mirror is not None:
                ys, xs = np.nonzero(known | occ)
                roi = np.s_[max(0, ys.min()-5):ys.max()+6, max(0, xs.min()-5):xs.max()+6]
                for label, candidate in ((self.last_method, rgb), ("mirror_texture", mirror)):
                    if label not in candidates:
                        patch = candidate[roi].copy()
                        patch[known[roi]] = arr[roi][known[roi], :3]
                        metrics = self.content_evidence(patch, known[roi], occ[roi])
                        candidates[label] = {k: metrics[k] for k in (
                            "content_score", "boundary_score", "texture_score", "palette_score", "semantic_flags")}
                baseline = candidates[self.last_method]
                trial = candidates["mirror_texture"]
                if ((trial["content_score"] or 0) > (baseline["content_score"] or 0) + .025
                        and (trial["boundary_score"] or 0) >= (baseline["boundary_score"] or 0) - .03):
                    self.last_method = "mirror_texture"
                    rgb = mirror
                    reason = "verified mirrored texture has better measured continuity and content"
        correction = {}
        if part == "face" and HAS_CV2 and strategy != "sd15":
            try:
                rgb, correction = self._skin_completion(arr[..., :3], known, occ, rgb)
            except (ValueError, np.linalg.LinAlgError, cv2.error) as exc:
                correction = {"error": str(exc)}
        out_rgb = arr[:, :, :3].copy()
        out_rgb[occ] = rgb[occ]

        if waistband is not None and self.last_method not in {"lama_onnx", "sd15_inpaint"}:
            correction["waist_extension_pixels"] = self._extend_waist(
                out_rgb, known, occ, waistband)
        if part == "hair_back" and HAS_CV2 and self.last_method not in {"lama_onnx", "sd15_inpaint"}:
            correction["strand_pixels"] = self._shade_long_lock(
                arr[..., :3], known, occ, out_rgb)
        out_alpha = np.zeros((h, w), dtype=np.uint8)
        out_alpha[vis] = arr[vis, 3]
        out_alpha[occ] = 255
        boundary_mae = self._boundary_rgb_mae(out_rgb, known, occ)
        method = self.last_method or "unknown"
        is_learned = method in {"lama_onnx", "sd15_inpaint"}
        self.last_completion_info = {
            "method": method,
            "method_prior": self.COMPLETION_CONFIDENCE.get(method, 0.0),
            "is_learned": is_learned,
            "review_required": method == "sd15_inpaint",
            **({"generation": generation_info, "method_prior_calibrated": False}
               if generation_info is not None else {}),
            "fallback_reason": reason,
            "candidates": candidates,
            "correction": correction,
            "filled_pixels": int(occ.sum()),
            "visible_pixels": int(known.sum()),
            "boundary_rgb_mae": boundary_mae,
            "quality_note": (
                "本地扩散模型生成隐藏区域，需要人工复核部件形状和纹理"
                if method == "sd15_inpaint" else "学习式遮挡补全推理" if is_learned
                else f"确定性经典填充（{method}），非学习式扩散模型语义重建"
            ),
        }
        out = np.dstack([out_rgb, out_alpha])

        evidence = self.content_evidence(out_rgb, known, occ)
        evidence["method"] = self.last_method
        self.last_evidence = evidence
        return Image.fromarray(out, "RGBA")

    @staticmethod
    def _prefer_interior_known(rgb: np.ndarray, known: np.ndarray, ink_luma: float = 95.0) -> np.ndarray:
        """Exclude dark ink outline pixels and anti-aliased occluder fringes from amodal seeds.

        Lineart borders sit right along part silhouettes; treating them as Dirichlet boundary
        seeds floods brown/black ink across occluded white shirts, skin, or bright hair.
        Similarly, 1-2px boundary fringes along an occluder (e.g. white shirt AA pixels next
        to blue hair, or brown arm outline next to a white shirt) bleed glowing halos into
        the occluded zone. Eroding seeds inward and rejecting extreme pale outliers on
        darker colored parts keeps fills clean while preserving visible pixels bit-exact.
        """
        if not known.any():
            return known
        cand = known
        if HAS_CV2 and int(known.sum()) >= 64:
            k3 = np.ones((3, 3), dtype=np.uint8)
            min_keep = max(32, int(0.35 * int(known.sum())))
            er2 = cv2.erode(known.astype(np.uint8), k3, iterations=2).astype(bool)
            if int(er2.sum()) >= min_keep:
                cand = er2
            else:
                er1 = cv2.erode(known.astype(np.uint8), k3, iterations=1).astype(bool)
                if int(er1.sum()) >= min_keep:
                    cand = er1
        luma = (
            0.299 * rgb[..., 0].astype(np.float32)
            + 0.587 * rgb[..., 1].astype(np.float32)
            + 0.114 * rgb[..., 2].astype(np.float32)
        )
        interior = cand & (luma >= ink_luma)
        if int(interior.sum()) >= max(16, int(0.25 * int(cand.sum()))):
            cand = interior
        # Reject extreme pale fringe outliers (e.g. white shirt/background halo leaking
        # into blue/colored hair) when the part's own body is clearly darker.
        vals = luma[cand]
        if vals.size >= 32:
            med_luma = float(np.median(vals))
            if med_luma < 185.0:
                hi_cap = min(240.0, med_luma + 65.0)
                no_halo = cand & (luma <= hi_cap)
                if int(no_halo.sum()) >= max(24, int(0.35 * int(cand.sum()))):
                    cand = no_halo
        return cand if cand.any() else known

    @staticmethod
    def _boundary_rgb_mae(
        rgb: np.ndarray,
        known: np.ndarray,
        occ: np.ndarray,
    ) -> Optional[float]:
        """Compute mean abs RGB jump across the 1px seam between known and filled pixels."""
        if not known.any() or not occ.any():
            return None
        diffs = []
        # Horizontal seam neighbors
        m_lr = known[:, :-1] & occ[:, 1:]
        if m_lr.any():
            diffs.append(np.abs(rgb[:, :-1][m_lr].astype(np.float32) - rgb[:, 1:][m_lr].astype(np.float32)))
        m_rl = occ[:, :-1] & known[:, 1:]
        if m_rl.any():
            diffs.append(np.abs(rgb[:, :-1][m_rl].astype(np.float32) - rgb[:, 1:][m_rl].astype(np.float32)))
        # Vertical seam neighbors
        m_tb = known[:-1, :] & occ[1:, :]
        if m_tb.any():
            diffs.append(np.abs(rgb[:-1, :][m_tb].astype(np.float32) - rgb[1:, :][m_tb].astype(np.float32)))
        m_bt = occ[:-1, :] & known[1:, :]
        if m_bt.any():
            diffs.append(np.abs(rgb[:-1, :][m_bt].astype(np.float32) - rgb[1:, :][m_bt].astype(np.float32)))
        if not diffs:
            return None
        all_d = np.concatenate(diffs, axis=0)
        return round(float(all_d.mean()), 3)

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
        用于交付判断，也无法暴露补画失败。这里只看补画结果本身，六个轴：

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
        * ``gradient_score``：梯度/细节一致性。取洞外**近邻一圈**的灰度高频
          （``|L - σ2 高斯|``）中位数当参照：周围是线稿/文字级细节而补画区
          几乎无高频时按比例扣分（``detail_hf_*`` 记录原始量）。这一项同时
          作为**必要条件**给总分封顶——六个轴做加权平均时，一个塌到 0.06 的
          细节分会被其余健康轴投成 0.78，封顶才能把它暴露出来。
          ``shadow_trend_*`` 只记录洞外/洞内的线性亮度趋势（阴影方向），不参与
          打分：标定时「洞内真值平涂、洞外强亮度趋势」的样本里，真值补画的
          趋势比 0.05、错误补画是 0.73~1.43，任何"延续洞外趋势"的判据都会把
          真值判错、把错误判对（数据见 ``docs/audit/EXECUTION_LOG.md``）。

        ``semantic_flags`` 把上述失分点写成机器可读的标签，供清单/审计直接
        引用，而不是让使用者去猜分数含义。

        分数仍不等于「语义一定正确」——那需要带标注的真值评估；但它能把
        「方法先验」和「本块内容证据」分开，并覆盖纯局部指标看不到的三类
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
            "gradient_score": None,
            "detail_hf_ring": None,
            "detail_hf_fill": None,
            "detail_gate": None,
            "shadow_trend_ring": None,
            "shadow_trend_fill": None,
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
            # Foreground occluders and RGB stored under transparent pixels are
            # not evidence for linework on this layer. Mask derivative kernels
            # crossing its contour and normalize blur near the silhouette.
            domain = (vis | occ).astype(np.uint8)
            gray[domain == 0] = 0
            edge = (cv2.Canny(gray, 40, 120) > 0) & (cv2.erode(domain, kernel) > 0)
            edge_ring = edge & ring_out
            if int(edge_ring.sum()) >= 8:
                big = np.ones((11, 11), np.uint8)
                inner_near = cv2.dilate(
                    edge_ring.astype(np.uint8), big).astype(bool) & occ & edge
                continued = cv2.dilate(
                    inner_near.astype(np.uint8), big).astype(bool) & edge_ring
                evidence["edge_score"] = round(
                    float(continued.sum()) / float(edge_ring.sum()), 4)

            # 梯度/细节一致性：洞外**近邻一圈**的高频细节 vs 洞内补画的高频。
            # 文字、描边、发丝级结构在洞里被平滑补画抹掉时，低频统计（调色板、
            # 边界、支撑）全都正常，只有高频能量掉一个量级。环宽度取洞跨度的
            # 1/4（下限 4px）：太窄会只框到描边的一侧，太宽会把无关结构算进来。
            ys, xs = np.nonzero(occ)
            span = int(max(ys.max() - ys.min() + 1, xs.max() - xs.min() + 1))
            wdt = max(4, int(span * cls.DETAIL_RING_FRAC))
            ring_wide = cv2.dilate(
                occ.astype(np.uint8), np.ones((2 * wdt + 1, 2 * wdt + 1), np.uint8)
            ).astype(bool) & vis
            if ring_wide.any():
                lum = gray.astype(np.float32)
                den = cv2.GaussianBlur(domain.astype(np.float32), (0, 0), 2.0)
                hf = np.abs(lum - cv2.GaussianBlur(lum, (0, 0), 2.0) / np.maximum(den, 1e-6))
                hf_ring = float(np.median(hf[ring_wide]))
                hf_fill = float(np.median(hf[occ]))
                ratio = min(1.0, hf_fill / max(1e-3, hf_ring * cls.DETAIL_TARGET_RATIO))
                gate = min(1.0, max(0.0, (hf_ring - cls.DETAIL_HF_FLOOR)
                                   / (cls.DETAIL_HF_FULL - cls.DETAIL_HF_FLOOR)))
                evidence["detail_hf_ring"] = round(hf_ring, 2)
                evidence["detail_hf_fill"] = round(hf_fill, 2)
                evidence["detail_gate"] = round(gate, 3)
                evidence["gradient_score"] = round(1.0 - gate * (1.0 - ratio), 4)
                # 亮度趋势（阴影方向）只记录不评分，原因见 docstring。
                evidence["shadow_trend_ring"] = round(_plane_rate(lum, ring_wide), 3)
                evidence["shadow_trend_fill"] = round(_plane_rate(lum, occ), 3)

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
        gradient = evidence["gradient_score"]
        parts = [
            (0.35, boundary), (0.25, palette), (0.15, support),
            (0.10, texture), (0.15, edge),
        ]
        available = [(wgt, val) for wgt, val in parts if val is not None]
        if available:
            total_w = sum(wgt for wgt, _ in available)
            score = sum(wgt * val for wgt, val in available) / total_w
            # 细节保留是"必要条件"而不是可加权项：实测一个高频保留度 0.06 的
            # 平滑补画在其余五轴上拿到 0.78（调色板 1.0、边界 0.69、支撑 0.82、
            # 结构延续 1.0），加权平均根本压不下去。封顶后它直接反映在总分上。
            if gradient is not None:
                score = min(score, gradient)
            evidence["content_score"] = round(score, 4)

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
        if gradient is not None and gradient < cls.DETAIL_FLAG_BELOW:
            flags.append("detail_flattened")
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

        mask8 = fill.astype('uint8')*255
        for i in range(max_iters):
            blurred = cv2.blur(cur, (3,3))
            # OpenCV masks work per pixel, without Python-side gathers.
            # Test the same mean absolute residual as the dense version.
            if i % 8 == 0:
                residual = sum(cv2.mean(cv2.absdiff(blurred,cur),mask=mask8)[:3])/3
            cv2.copyTo(blurred,mask8,cur)
            if i % 8 == 0 and residual<tol:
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
