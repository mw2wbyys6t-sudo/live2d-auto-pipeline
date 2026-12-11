"""可控难度退化：给合成样本加可复现的输入退化。

| 档 | 名称 | 做了什么 | 为什么要单独一档 |
|---|---|---|---|
| T0 | 干净 | 不动 | 基线 |
| T1 | 遮挡 | 画遮挡条/圆，被遮像素标成不可见 | 遮挡必须用可见性评测：把被遮像素算进指标等于奖励瞎猜 |
| T2 | 风格 | 在 T1 之上加亮度/饱和度/色偏/模糊/噪声 | 画风是真实域差距的主要来源 |
| T3 | 低分辨率 | 在 T2 之上降到 1/4 再放大 | 主要伤边界，不伤语义 |

难度是**累加**的，但每种退化各自用独立的随机序列（只跟种子有关），所以
T2 相对 T1 的差异就是纯风格效应、T3 相对 T2 就是纯分辨率效应，不会因为
换档而换掉遮挡形状。

T1 的实现刻意只做一件事：遮挡**画在最终返回的那张图上**，并同步把被遮像素
写进 ``visible``。标签图保持不变——被遮住的像素没有真值，评测时按可见性忽略，
而不是把遮挡物当成某个部件。
"""

from __future__ import annotations

import random
from typing import Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

from training.synth import SynthSample

TIER_NAMES = {0: "干净", 1: "遮挡", 2: "风格", 3: "低分辨率"}


def degrade(sample: SynthSample, tier: int, seed: int) -> SynthSample:
    """按难度档退化样本，返回新样本（不改动入参）。"""
    if tier <= 0:
        return sample

    # 每种退化各用一条只跟种子有关的随机序列：换档不会换掉遮挡形状，
    # 于是 T2 相对 T1 的差异就是纯风格效应。
    occlusion_rnd = random.Random(seed * 7919 + 1)
    style_rnd = random.Random(seed * 7919 + 2)
    image = sample.image.copy()
    visible = sample.visible.copy()

    if tier >= 1:
        # 画在最终要返回的图像对象上；遮挡掩码单独画在同一尺寸的 L 图上，
        # 两边用同一组坐标，避免「画到了旧对象上、掩码却标了新对象」。
        picture = Image.fromarray(image)
        draw = ImageDraw.Draw(picture)
        mask = Image.new("L", picture.size, 255)
        mask_draw = ImageDraw.Draw(mask)
        width, height = picture.size
        for _ in range(occlusion_rnd.randint(1, 2)):
            color = tuple(occlusion_rnd.randint(30, 220) for _ in range(3))
            if occlusion_rnd.random() < 0.5:
                x0 = occlusion_rnd.randint(-20, width)
                box = [x0, 0, x0 + occlusion_rnd.randint(20, 60), height]
                draw.rectangle(box, fill=color)
                mask_draw.rectangle(box, fill=0)
            else:
                cx = occlusion_rnd.randint(0, width)
                cy = occlusion_rnd.randint(0, height)
                radius = occlusion_rnd.randint(25, 70)
                box = [cx - radius, cy - radius, cx + radius, cy + radius]
                draw.ellipse(box, fill=color)
                mask_draw.ellipse(box, fill=0)
        image = np.asarray(picture).copy()
        visible &= np.asarray(mask) > 0

    if tier >= 2:
        picture = Image.fromarray(image)
        picture = ImageEnhance.Brightness(picture).enhance(
            style_rnd.uniform(0.85, 1.15))
        picture = ImageEnhance.Color(picture).enhance(style_rnd.uniform(0.8, 1.2))
        array = np.asarray(picture).astype(np.int16)
        array[..., 0] = np.clip(array[..., 0] * style_rnd.uniform(0.95, 1.08), 0, 255)
        array[..., 2] = np.clip(array[..., 2] * style_rnd.uniform(0.92, 1.06), 0, 255)
        picture = Image.fromarray(array.astype(np.uint8))
        if style_rnd.random() < 0.5:
            picture = picture.filter(
                ImageFilter.GaussianBlur(style_rnd.uniform(0.4, 1.2)))
        noise = np.random.default_rng(seed).normal(
            0, style_rnd.uniform(2, 7), (picture.size[1], picture.size[0], 3))
        image = np.clip(np.asarray(picture).astype(np.float32) + noise,
                        0, 255).astype(np.uint8)

    if tier >= 3:
        picture = Image.fromarray(image)
        width, height = picture.size
        small = picture.resize((max(1, width // 4), max(1, height // 4)), Image.BILINEAR)
        image = np.asarray(small.resize((width, height), Image.BILINEAR)).copy()

    return SynthSample(
        image=image,
        label_map=sample.label_map,
        layers=sample.layers,
        visible=visible,
        seed=sample.seed,
        tier=tier,
        meta={**sample.meta, "tier": tier, "tier_name": TIER_NAMES.get(tier, str(tier))},
    )


def visible_metrics(prediction: np.ndarray, sample: SynthSample) -> Tuple[float, float]:
    """只在可见像素上算 (mIoU, 像素准确率)。

    被遮挡的像素既没有真值也不该被奖励：整张图一起算会把「把遮挡物猜成某个
    部件」和「真的分对了」混为一谈。
    """
    from training.labels import NUM_CLASSES

    valid = sample.visible
    if not valid.any():
        return 0.0, 0.0

    ious = []
    for index in range(NUM_CLASSES):
        predicted = (prediction == index) & valid
        expected = (sample.label_map == index) & valid
        union = int((predicted | expected).sum())
        if union:
            ious.append(float((predicted & expected).sum() / union))

    accuracy = float(((prediction == sample.label_map) & valid).sum()
                     / max(1, int(valid.sum())))
    return (float(np.mean(ious)) if ious else 0.0), accuracy
