#!/usr/bin/env python3
"""图层边缘外扩（edge bleed），让相邻部件在渲染时互相压住半个像素。

分层的每一层都是硬 alpha 切出来的：部件内 alpha=255，部件外 alpha=0。网格轮廓
落在最外侧像素的**中心**，所以每个部件渲染时都会沿轮廓少画约一个像素；两个
部件相接处两边各少一点，露出来的背景就是画面上的一条细亮缝。实测 singer 样例
中躯干 477/506/833 三行（衣服上摆/腰带、腰带/裙摆、裙摆/裙边）整行丢失，静止
姿态下就看得见，动起来还会随部件位移时隐时现。

这里把每层的颜色和 alpha 向外扩 ``radius`` 像素：

* 颜色取最近的实像素，扩出来的环与边界同色，不会出现黑边或白边；
* alpha 取四邻域里的**最大值**而不是直接填 255 —— 腮红、眼泪这类柔和渐变层的
  外缘 alpha 本来就接近 0，填 255 会在柔和轮廓外拉出一圈硬边。

扩出来的环对网格来说就是"重叠量"：轮廓采样因此外移 ``radius`` 像素，相邻部件
互相压住，接缝闭合。
"""

from __future__ import annotations

from typing import Dict

import numpy as np
from PIL import Image

#: 外扩像素数。1px 已能闭合最常见的半像素接缝，再多只会把剪影整体撑大。
EDGE_BLEED_PX = 1


def _shift(a: np.ndarray, dy: int, dx: int) -> np.ndarray:
    """把数组整体平移，空出来的边填 0（不用 np.roll，避免跨边回卷）。"""
    out = np.zeros_like(a)
    h, w = a.shape[:2]
    out[max(0, dy):h + min(0, dy), max(0, dx):w + min(0, dx)] = \
        a[max(0, -dy):h + min(0, -dy), max(0, -dx):w + min(0, -dx)]
    return out


def bleed_rgba(img: Image.Image, radius: int = EDGE_BLEED_PX) -> Image.Image:
    """把不透明区域的颜色与 alpha 向透明邻域外扩 ``radius`` 圈。"""
    if radius <= 0:
        return img
    arr = np.array(img.convert("RGBA"))
    alpha = arr[:, :, 3].copy()
    rgb = arr[:, :, :3].copy()

    for _ in range(radius):
        known = alpha > 0
        if not known.any():
            break
        best_a = np.zeros_like(alpha)
        best_rgb = np.zeros_like(rgb)
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            sa = _shift(alpha, dy, dx)
            srgb = _shift(rgb, dy, dx)
            take = _shift(known, dy, dx) & (sa > best_a)
            best_a[take] = sa[take]
            best_rgb[take] = srgb[take]
        fill = (alpha == 0) & (best_a > 0)
        if not fill.any():
            break
        alpha[fill] = best_a[fill]
        rgb[fill] = best_rgb[fill]

    out = arr.copy()
    out[:, :, :3] = rgb
    out[:, :, 3] = alpha
    return Image.fromarray(out, "RGBA")


def bleed_layers(layers: Dict[str, Image.Image],
                 radius: int = EDGE_BLEED_PX) -> Dict[str, Image.Image]:
    """逐层外扩；保持原有键序（层序就是绘制顺序）。"""
    return {name: bleed_rgba(img, radius) for name, img in layers.items()}


def soften_feature_margin(source: Image.Image, expanded: Image.Image) -> Image.Image:
    """Keep mesh padding but attenuate added coverage around thin facial marks."""
    alpha = source.convert("RGBA").getchannel("A")
    box = alpha.getbbox()
    if not box or min(box[2] - box[0], box[3] - box[1]) > 4:
        return expanded
    before = np.asarray(alpha)
    after = np.array(expanded.getchannel("A"))
    ring = (before == 0) & (after > 0)
    # Preserve nonzero support for atlas cropping and UVs.
    after[ring] = np.maximum(1, after[ring] // 8)
    result = expanded.copy()
    result.putalpha(Image.fromarray(after))
    return result


def reattach_sleeve_slivers(layers, opacities):
    """Move tiny orphaned opaque skirt islands touching one sleeve to that sleeve.

    Transfer the exact pixels before edge bleed. No deletion or recolouring.
    Ambiguous contact, translucent art and islands near a skirt panel stay put.
    """
    skirt = layers.get("clothes_bottom")
    names = [f"arm_upper_{side}" for side in ("L", "R")]
    if (skirt is None or skirt.mode != "RGBA" or not skirt.getbbox()
            or not any(name in layers for name in names)
            or (opacities or {}).get("clothes_bottom", 1.) != 1.):
        return layers, {}
    import cv2
    x, y, right, bottom = skirt.getbbox()
    box = max(0, x-6), max(0, y-6), min(skirt.width, right+6), min(skirt.height, bottom+6)
    patch = np.array(skirt.crop(box))
    n, labels, stats, _ = cv2.connectedComponentsWithStats((patch[:, :, 3] > 0).astype(np.uint8))
    if n <= 2:
        return layers, {}
    limit = min(48, int(stats[1:, 4].max() * .001))
    if not limit:
        return layers, {}
    moves = {}
    for k in np.flatnonzero(stats[1:, 4] <= limit)+1:
        left, top, w, h, area = map(int, stats[k])
        if max(w, h) > 14:
            continue
        l, t = max(0, left-6), max(0, top-6)
        r, b = left+w+6, top+h+6
        around = labels[t:b, l:r]
        if np.any((around > 0) & (around != k)):
            continue
        mask = around == k
        rgba = patch[t:b, l:r]
        if not np.all(rgba[mask, 3] == 255):
            continue
        bounds = (box[0]+l, box[1]+t, box[0]+l+mask.shape[1], box[1]+t+mask.shape[0])
        candidates = []
        for name in names:
            sleeve = layers.get(name)
            if (sleeve is None or sleeve.mode != 'RGBA' or sleeve.size != skirt.size
                    or (opacities or {}).get(name, 1.) != 1.):
                continue
            tile = np.array(sleeve.crop(bounds))
            if tile[mask, 3].any():
                continue
            near = cv2.dilate(tile[:, :, 3], np.ones((5, 5), np.uint8))
            if np.all(near[mask] == 255):
                candidates.append((name, tile))
        if len(candidates) != 1:
            continue
        name, tile = candidates[0]
        if not moves:
            layers = layers.copy()
        if name not in moves:
            layers[name] = layers[name].copy()
        tile[mask] = rgba[mask]
        rgba[mask] = 0
        layers[name].paste(Image.fromarray(tile), bounds)
        moves[name] = moves.get(name, 0) + area
    if moves:
        layers["clothes_bottom"] = skirt.copy()
        layers["clothes_bottom"].paste(Image.fromarray(patch), box)
    return layers, moves


def prepare_shoulder_overlap(sleeve, torso, pivot):
    """Fit the proximal rotation centre to the actual seam and add a buried cap.

    Only write under fully opaque torso pixels. Existing sleeve art, semi-transparent
    contours and separated limbs are never repainted. Work in a small joint crop.
    """
    bounds = sleeve.getbbox()
    body = torso.getbbox()
    if not bounds or not body or sleeve.size != torso.size:
        return sleeve, pivot
    x0, y0, x1, y1 = bounds
    w, h = x1-x0, y1-y0
    radius = int(min(.2 * w, .22 * h, .14 * (body[2]-body[0])))
    if radius < 4 or not y0 <= pivot[1] < y0 + .6*h:
        return sleeve, pivot
    # Split-arm artwork has a narrow vertical contact strip near the socket.
    # Keep an existing artist-painted overlap instead of moving its pivot.
    import cv2
    left, top = max(0, x0-radius-1), max(0, y0-radius-1)
    box = (left, top, min(sleeve.width, x1+radius+1),
           min(sleeve.height, y0+round(.6*h)+radius+1))
    arm = np.array(sleeve.crop(box).convert("RGBA"))
    cover = np.asarray(torso.crop(box).getchannel("A")) == 255
    opaque = arm[:, :, 3] > 191
    if not opaque.any() or not cover.any():
        return sleeve, pivot
    contact = opaque & (cv2.dilate(cover.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0)
    ys, xs = np.nonzero(contact)
    valid = ys+top < y0+.54*h
    xs, ys = xs[valid], ys[valid]
    if len(xs) < radius or np.ptp(ys) < radius:
        return sleeve, pivot
    # Keep the original arm length and reach close to the posed illustration.
    # Use the proximal end of the contact strip, not the armpit.
    cx, cy = float(np.median(xs)), float(np.percentile(ys, 27))
    if abs(cx+left-pivot[0]) > .45*w or abs(cy+top-pivot[1]) > .34*h:
        return sleeve, pivot
    y, x = np.ogrid[:cover.shape[0], :cover.shape[1]]
    dist = np.hypot(x-cx, y-cy)
    disk = dist <= radius
    if np.count_nonzero(disk & opaque & cover) > .28 * disk.sum():
        return sleeve, pivot
    fill = disk & cover & (arm[:, :, 3] == 0)
    if fill.sum() < .15 * disk.sum():
        return sleeve, pivot
    # Nearest sleeve colours only. A small inward sample avoids extending an
    # antialiased edge across the interior of the joint.
    margin = max(2, round(.26*radius))
    interior = cv2.erode(opaque.astype(np.uint8), np.ones((2*margin+1,)*2, np.uint8))
    seed = interior & (cv2.dilate(cover.astype(np.uint8), np.ones((2*margin+1,)*2, np.uint8)) == 0)
    if not seed.any():
        return sleeve, pivot
    _, ids = cv2.distanceTransformWithLabels(1-seed, cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)
    palette = np.zeros((ids.max()+1, 3), dtype=np.uint8)
    palette[ids[seed != 0]] = arm[seed != 0, :3]
    arm[fill, :3] = palette[ids[fill]]
    arm[fill, 3] = np.rint(255 * np.clip(radius+.5-dist[fill], 0., 1.))
    result = sleeve.copy()
    result.paste(Image.fromarray(arm), (left, top))
    return result, (pivot[0]+.43*(cx+left-pivot[0]), pivot[1]+.32*(cy+top-pivot[1]))


def garment_attachment(accessory, skirt):
    """Return the pinned length fraction for a generic waist ornament."""
    a, s = accessory.getbbox(), skirt.getbbox()
    if not a or not s or accessory.size != skirt.size:
        return None
    span = s[3] - s[1]
    if a[1] < s[1] - .06*span or a[1] > s[3] or a[3] < s[3] + .08*span:
        return None
    left, top = max(a[0], s[0]), max(a[1], s[1])
    right, bottom = min(a[2], s[2]), min(a[3], s[3])
    if left >= right or top >= bottom:
        return None
    import cv2
    box = left, top, right, bottom
    strap = np.asarray(accessory.crop(box).getchannel("A")) > 127
    garment = np.asarray(skirt.crop(box).getchannel("A"))
    near = cv2.dilate(garment, np.ones((5, 5), np.uint8)) > 127
    if np.count_nonzero(strap & near) < max(8, span*.12):
        return None
    return (s[3]-a[1]) / (a[3]-a[1])


def prepare_knee_overlap(thigh, calf):
    """Blend the duplicated joint centre and round the hidden thigh cap."""
    box = calf.getbbox()
    if not box:
        return thigh, calf
    x0, y0, x1, y1 = box
    band = (x0, y0, x1, min(y1, y0 + x1 - x0))
    lower = np.array(calf.crop(band))
    upper = np.asarray(thigh.crop(band))
    cols = np.flatnonzero(lower[0, :, 3] > 128)
    if cols.size < 10:
        return thigh, calf
    radius = cols.size / 2
    centre = (cols[0] + cols[-1]) / 2
    y, x = np.ogrid[:lower.shape[0], :lower.shape[1]]
    distance = np.hypot(x - centre, y) / radius
    core = distance < .95
    duplicate = (upper[..., 3] == 255) & (lower[..., 3] == 255)
    duplicate &= np.all(upper[..., :3] == lower[..., :3], axis=2)
    # The first row is the one-pixel bleed from the calf edge. It can
    # differ slightly from the underlying original thigh texel.
    if lower.shape[0] > 1:
        duplicate[0] |= (duplicate[1] & (upper[0, :, 3] == 255)
                         & np.all(lower[0] == lower[1], axis=1))
    if np.count_nonzero(duplicate & core) < .85 * core.sum():
        return thigh, calf
    fade = np.clip((distance - .48) / .47, 0., 1.)
    lower[duplicate, 3] = np.maximum(1, np.rint(255 * fade[duplicate]))
    result = calf.copy()
    result.paste(Image.fromarray(lower), (x0, y0))
    # A split row or a thigh extending far below the pivot is not a round
    # overlap cap. Keep the existing lower-layer blend in these cases.
    if np.ptp(cols) + 1 != cols.size or thigh.getbbox()[3] - y0 > 1.35 * radius:
        return thigh, result
    # Trim only where the calf remains fully opaque. Preserve nonzero
    # support so atlas packing and the mesh UVs stay unchanged.
    trim = (lower[..., 3] == 255) & (upper[..., 3] > 0) & (y > 0)
    coverage = np.clip(radius * (1 - distance) + .5, 0., 1.)
    cap = upper.copy()
    cap[trim, 3] = np.maximum(1, np.rint(upper[trim, 3] * coverage[trim]))
    rounded = thigh.copy()
    rounded.paste(Image.fromarray(cap), (x0, y0))
    return rounded, result


def blend_knee_overlap(thigh, calf):
    """Return just the calf for callers using the original interface."""
    return prepare_knee_overlap(thigh, calf)[1]
