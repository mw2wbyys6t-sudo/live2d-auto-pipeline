"""合成训练数据：逐层绘制，遮挡前的完整层就是隐藏真值。

为什么自己画而不是只标注真实图：被挡住的像素在成图里根本不存在，真实标注
永远拿不到它。逐层绘制时每一层在遮挡前的完整 RGBA 都已知，于是

* 遮挡补全从"生成"变成"有监督回归"（可见图 → 完整层）；
* 评估有真值（mIoU / 解释率 / 接缝），不必靠肉眼；
* 数据可复现（同一个种子永远同一张图）。

标签体系直接用 :mod:`training.labels` 的 9 类，产物可以直接喂
:class:`training.dataset.LayeringDataset`。

只依赖 numpy / Pillow，不 import torch，标注与测试在无 torch 环境也能跑。
"""

from __future__ import annotations

import argparse
import json
import random
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from training.labels import LABELS, LABEL_TO_INDEX, NUM_CLASSES

#: 超采样倍数：先在 2 倍画布上画，再缩回目标尺寸，边缘才有抗锯齿。
SUPERSAMPLE = 2

#: 绘制顺序（从后往前）。后画的盖住先画的，标签图取最上层。
DRAW_ORDER: Tuple[str, ...] = (
    "background", "hair_back", "neck", "clothes_top", "face",
    "eyes_left", "eyes_right", "mouth", "hair_front",
)

SKIN = [(250, 214, 184), (240, 200, 170), (255, 224, 196), (232, 190, 160)]
HAIR = [(60, 42, 54), (82, 58, 70), (40, 40, 48), (110, 80, 60), (150, 110, 80)]
CLOTH = [(58, 92, 156), (180, 70, 90), (60, 140, 120), (150, 120, 200), (200, 160, 60)]
BACKGROUND = [(245, 245, 245), (230, 236, 244), (250, 240, 230), (235, 250, 240)]


@dataclass
class SynthSample:
    """一张合成样本：成图 + 可见标签 + 遮挡前完整层。"""

    image: np.ndarray                      # HxWx3 uint8
    label_map: np.ndarray                  # HxW uint8，取值是 LABELS 的索引
    layers: Dict[str, np.ndarray]          # 部件名 -> HxWx4 uint8（遮挡前完整层）
    visible: np.ndarray                    # HxW bool，False = 该像素被遮挡/不可信
    seed: int = 0
    tier: int = 0
    meta: Dict[str, object] = field(default_factory=dict)


def _shade(color, k: float):
    return tuple(max(0, min(255, int(v * k))) for v in color[:3])


def _new_layer(size: int) -> Image.Image:
    return Image.new("RGBA", (size, size), (0, 0, 0, 0))


def _downsample(layer: Image.Image, size: int) -> np.ndarray:
    """预乘 alpha 后缩放，避免透明边缘把背景色混进部件里。"""
    arr = np.asarray(layer, dtype=np.float32)
    alpha = arr[..., 3:4] / 255.0
    premultiplied = np.concatenate([arr[..., :3] * alpha, arr[..., 3:4]], axis=2)
    small = Image.fromarray(np.clip(premultiplied, 0, 255).astype(np.uint8)).resize(
        (size, size), Image.BOX)
    out = np.asarray(small, dtype=np.float32)
    out_alpha = out[..., 3:4]
    rgb = np.where(out_alpha > 0, out[..., :3] * 255.0 / np.maximum(out_alpha, 1e-6), 0)
    return np.concatenate([np.clip(rgb, 0, 255), out_alpha], axis=2).astype(np.uint8)


def composite(layers: Dict[str, np.ndarray], size: int) -> np.ndarray:
    """按 :data:`DRAW_ORDER` 合成成图。生成器自己就是用它出的图，
    所以「完整层按序合成 == 成图」是构造性成立的。"""
    canvas = np.zeros((size, size, 3), dtype=np.float32)
    for name in DRAW_ORDER:
        layer = layers.get(name)
        if layer is None:
            continue
        alpha = layer[..., 3:4].astype(np.float32) / 255.0
        canvas = canvas * (1.0 - alpha) + layer[..., :3].astype(np.float32) * alpha
    return np.clip(canvas + 0.5, 0, 255).astype(np.uint8)


def label_from_layers(layers: Dict[str, np.ndarray], size: int) -> np.ndarray:
    """可见标签图：每个像素取最靠前（最后画）且不透明的层。"""
    label = np.zeros((size, size), dtype=np.uint8)
    for name in DRAW_ORDER:
        layer = layers.get(name)
        if layer is None or name == "background":
            continue
        opaque = layer[..., 3] >= 128
        label[opaque] = LABEL_TO_INDEX[name]
    return label


def make_sample(seed: int, size: int = 256) -> SynthSample:
    """画一张合成角色。同一 ``seed`` 永远得到同一张图。"""
    rnd = random.Random(seed)
    big = size * SUPERSAMPLE
    scale = big / 256.0

    def p(value: float) -> int:
        return int(round(value * scale))

    skin = rnd.choice(SKIN)
    hair = rnd.choice(HAIR)
    cloth = rnd.choice(CLOTH)
    background = rnd.choice(BACKGROUND)
    outline = _shade(hair, 0.55)

    cx = rnd.randint(int(256 * 0.44), int(256 * 0.56))
    head_y = rnd.randint(int(256 * 0.20), int(256 * 0.28))
    head_rx = rnd.randint(int(256 * 0.13), int(256 * 0.17))
    head_ry = rnd.randint(int(256 * 0.15), int(256 * 0.19))

    layers: Dict[str, Image.Image] = {name: _new_layer(big) for name in DRAW_ORDER}

    # 背景：纵向渐变 + 地面软阴影
    draw = ImageDraw.Draw(layers["background"])
    for y in range(big):
        t = y / big
        draw.line([(0, y), (big, y)],
                  fill=tuple(int(background[i] * (1 - 0.12 * t) + 255 * 0.12 * t)
                             for i in range(3)) + (255,))
    draw.ellipse([p(cx - 80), p(256 * 0.88), p(cx + 80), p(256 * 0.95)],
                 fill=(212, 212, 218, 255))

    # 后发：头的椭圆 + 可选双马尾
    draw = ImageDraw.Draw(layers["hair_back"])
    back_box = [p(cx - head_rx - 10), p(head_y - head_ry - 6),
                p(cx + head_rx + 10), p(head_y + head_ry + 22)]
    draw.ellipse(back_box, fill=_shade(hair, 0.92) + (255,),
                 outline=outline + (255,), width=max(1, p(1.5)))
    if rnd.random() < 0.55:
        for side in (-1, 1):
            tail_x = cx + side * (head_rx + rnd.randint(10, 22))
            tail = [p(tail_x - 13), p(head_y + 24), p(tail_x + 13), p(head_y + 112)]
            draw.ellipse(tail, fill=_shade(hair, 0.88) + (255,),
                         outline=outline + (255,), width=max(1, p(1.5)))

    # 脖子：完整画出来，下半截会被衣服盖住（这正是隐藏真值的来源）
    draw = ImageDraw.Draw(layers["neck"])
    neck_top = head_y + head_ry - 12
    draw.rounded_rectangle(
        [p(cx - 16), p(neck_top), p(cx + 16), p(neck_top + 64)],
        radius=p(6), fill=_shade(skin, 0.94) + (255,),
        outline=_shade(skin, 0.72) + (255,), width=max(1, p(1.2)))

    # 上衣：梯形躯干 + 褶皱
    shoulder_y = head_y + head_ry + rnd.randint(14, 24)
    torso_bottom = 256 - rnd.randint(18, 30)
    half = rnd.randint(int(256 * 0.17), int(256 * 0.22))
    draw = ImageDraw.Draw(layers["clothes_top"])
    draw.polygon([(p(cx - half), p(shoulder_y)), (p(cx + half), p(shoulder_y)),
                  (p(cx + half + 8), p(torso_bottom)), (p(cx - half - 8), p(torso_bottom))],
                 fill=cloth + (255,), outline=_shade(cloth, 0.6) + (255,))
    for _ in range(rnd.randint(2, 4)):
        fold_x = cx + rnd.randint(-half + 6, half - 6)
        draw.line([(p(fold_x), p(shoulder_y + 8)), (p(fold_x + rnd.randint(-4, 4)),
                                                    p(torso_bottom - 6))],
                  fill=_shade(cloth, 0.8) + (255,), width=max(1, p(1.2)))

    # 脸：完整椭圆（眼睛/嘴会盖在上面）
    draw = ImageDraw.Draw(layers["face"])
    draw.ellipse([p(cx - head_rx), p(head_y - head_ry), p(cx + head_rx), p(head_y + head_ry)],
                 fill=skin + (255,), outline=_shade(skin, 0.7) + (255,),
                 width=max(1, p(1.5)))

    # 眼睛：左右各一个（眼白 + 虹膜 + 高光），整块算一个类别
    eye_w = rnd.randint(9, 12)
    eye_h = rnd.randint(6, 9)
    eye_y = head_y - rnd.randint(2, 8)
    for name, side in (("eyes_left", -1), ("eyes_right", 1)):
        draw = ImageDraw.Draw(layers[name])
        ex = cx + side * rnd.randint(int(head_rx * 0.45), int(head_rx * 0.62))
        box = [p(ex - eye_w), p(eye_y - eye_h), p(ex + eye_w), p(eye_y + eye_h)]
        draw.ellipse(box, fill=(252, 252, 252, 255), outline=outline + (255,),
                     width=max(1, p(1.2)))
        draw.ellipse([p(ex - eye_w * 0.5), p(eye_y - eye_h * 0.7),
                      p(ex + eye_w * 0.5), p(eye_y + eye_h * 0.7)],
                     fill=(60, 48, 70, 255))
        draw.ellipse([p(ex - 2), p(eye_y - eye_h * 0.5), p(ex + 1), p(eye_y - 1)],
                     fill=(255, 255, 255, 255))

    # 嘴
    draw = ImageDraw.Draw(layers["mouth"])
    mouth_y = head_y + int(head_ry * 0.45)
    draw.ellipse([p(cx - 8), p(mouth_y - 3), p(cx + 8), p(mouth_y + 3)],
                 fill=(196, 96, 104, 255), outline=(140, 60, 70, 255),
                 width=max(1, p(1)))

    # 刘海：盖在脸上沿的一条带 + 几缕发丝高光
    draw = ImageDraw.Draw(layers["hair_front"])
    bang_top = head_y - head_ry - 4
    bang_bottom = head_y - int(head_ry * rnd.uniform(0.15, 0.4))
    draw.pieslice([p(cx - head_rx - 6), p(bang_top), p(cx + head_rx + 6),
                   p(head_y + head_ry)], 180, 360,
                  fill=hair + (255,), outline=outline + (255,), width=max(1, p(1.5)))
    draw.rectangle([p(cx - head_rx - 6), p(bang_top),
                    p(cx + head_rx + 6), p(bang_bottom)],
                   fill=hair + (255,))
    for _ in range(rnd.randint(2, 4)):
        hx = cx + rnd.randint(-head_rx + 4, head_rx - 4)
        draw.line([(p(hx), p(bang_top + 6)), (p(hx + rnd.randint(-5, 5)), p(bang_bottom))],
                  fill=_shade(hair, 1.25) + (255,), width=max(1, p(1.4)))

    small = {name: _downsample(layer, size) for name, layer in layers.items()}
    image = composite(small, size)
    label_map = label_from_layers(small, size)
    visible = np.ones((size, size), dtype=bool)

    return SynthSample(
        image=image,
        label_map=label_map,
        layers=small,
        visible=visible,
        seed=seed,
        tier=0,
        meta={"size": size, "supersample": SUPERSAMPLE, "order": list(DRAW_ORDER)},
    )


def write_dataset(root: Path, count: int, size: int = 256,
                  tiers: Tuple[int, ...] = (0,), base_seed: int = 1000) -> Dict[str, object]:
    """把合成样本写成 ``images/`` + ``masks/``（+ ``layers/`` 完整层）目录。

    ``layers/`` 是遮挡前的完整层，供遮挡补全做有监督训练；``manifest.json``
    记下每张图的种子与难度档，样本可复现、可追溯。
    """
    from training.degrade import degrade

    root = Path(root)
    (root / "images").mkdir(parents=True, exist_ok=True)
    (root / "masks").mkdir(parents=True, exist_ok=True)
    (root / "layers").mkdir(parents=True, exist_ok=True)

    records: List[Dict[str, object]] = []
    for index in range(count):
        tier = tiers[index % len(tiers)]
        seed = base_seed + index
        sample = degrade(make_sample(seed, size), tier, seed)
        name = f"synth_{seed:05d}_t{tier}"
        Image.fromarray(sample.image).save(root / "images" / f"{name}.png")
        Image.fromarray(sample.label_map).save(root / "masks" / f"{name}.png")
        for part, layer in sample.layers.items():
            if part == "background":
                continue
            Image.fromarray(layer).save(root / "layers" / f"{name}__{part}.png")
        records.append({
            "name": name,
            "seed": seed,
            "tier": tier,
            "occluded_pixels": int((~sample.visible).sum()),
        })

    manifest = {
        "format": "synth-dataset/1",
        "labels": list(LABELS),
        "size": size,
        "count": count,
        "tiers": list(tiers),
        "samples": records,
    }
    (root / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description="生成合成训练数据")
    parser.add_argument("--out", required=True, help="输出目录（含 images/ 与 masks/）")
    parser.add_argument("--count", type=int, default=16)
    parser.add_argument("--size", type=int, default=256)
    parser.add_argument("--tiers", default="0", help="逗号分隔的难度档，如 0,1,2,3")
    parser.add_argument("--seed", type=int, default=1000)
    args = parser.parse_args()

    tiers = tuple(int(part) for part in args.tiers.split(",") if part.strip())
    manifest = write_dataset(Path(args.out), args.count, args.size, tiers, args.seed)
    print(json.dumps({"out": args.out, "count": manifest["count"],
                      "tiers": manifest["tiers"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
