#!/usr/bin/env python3
"""生成一套「适合分层」的测试立绘（自生成素材，不依赖任何模型或外部图片）。

为什么自己画而不是找图
----------------------
分层/绑定/运动要能被逐层核对，素材就必须**已知真值**：每个部件的位置、颜色、
遮挡关系都由代码决定，才能算出"某个图层盖住了多少别的部件"这种指标。仓库里唯一
的立绘 ``docs/assets/demo_input.png`` 是成品插画，部件互相遮挡、发丝半透明，
不适合当"干净可用"的验收对象。

设计约束（对应 self_split 的判据）
----------------------------------
* 前景靠**边框色自估**或 alpha，所以背景必须是一片纯色、且与**每个部件**的色差
  都大于 ``FG_BORDER_TOLERANCE``(48)——白衬衫配浅灰背景只差 22，会被当成背景
  抠掉（实测归属率掉到 0.82）；
* 部件靠**描线**（灰度/饱和度双通道 Canny）断开，所以每个部件都有 3px 深色描线；
* 语义靠**颜色 + 几何带**：脸框由肤色连通域推、眼睛在框高 39%、嘴 74%、下巴再
  向下延伸 18%——五官位置按这个比例摆，否则会被判成鼻子/丢层；
* 脖子必须比"下巴线"更长，不然整段会被算进脸（``chin_y = 脸框底 + 18%``）；
* 手臂是**细长**肤色块（宽高比 < 1/1.8），手是**紧凑**小块，两者靠形状区分；
* 双腿之间留背景缝、腿的横向位置离中线 > 0.25 脸宽（袜子/鞋要靠这个判据）。

产出
----
``out/original.png``、``out/transparent.png``、``out/truth/<part>.png``（逐部件
真值掩码，含描线）、``out/truth/meta.json``（画布、配色、部件矩形）。

用法::

    python tools/visual_test_assets.py --out output/visual_test_20261215
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Dict, List, Tuple

from PIL import Image, ImageDraw

W, H = 600, 900

BG = (196, 214, 236)        # 纯色背景：与白衬衫/肤色/袜色都差 > 48
INK = (26, 28, 40)          # 描线
SKIN = (246, 214, 196)
HAIR = (58, 70, 104)        # 藏蓝头发（刘海与后发同色，靠描线分开）
BROW = (60, 42, 36)         # 深棕眉毛：与发色距离 ~55，暗到能算"墨线"
TOP = (250, 250, 252)       # 白衬衫
SKIRT = (46, 58, 110)
SOCK = (150, 190, 220)
SHOE = (52, 44, 60)
EYE_WHITE = (252, 252, 255)
IRIS = (38, 62, 120)
MOUTH = (168, 84, 88)

STROKE = 3

#: 眼睛/眉毛/嘴的纵向位置（按 self_split 的比例模型：脸框高 39% / 74%）。
EYE_Y = (202, 230)
BROW_Y = (168, 180)
MOUTH_Y = (268, 276)

#: 部件真值配色（写进 meta.json，便于核对"图层均色 vs 设计色"）。
PALETTE = {
    "hair_back": HAIR, "hair_front": HAIR, "face": SKIN, "eyes_left": EYE_WHITE,
    "eyes_right": EYE_WHITE, "eyebrows": BROW, "mouth": MOUTH, "neck": SKIN,
    "clothes_top": TOP, "clothes_bottom": SKIRT, "arms": SKIN, "hands": SKIN,
    "legs": SKIN, "legwear": SOCK, "footwear": SHOE,
}


class Sheet:
    """同时往"彩色图"和"逐部件真值掩码"上画同一个形状。"""

    def __init__(self) -> None:
        self.image = Image.new("RGB", (W, H), BG)
        self.masks: Dict[str, Image.Image] = {}
        self.rects: Dict[str, Tuple[int, int, int, int]] = {}

    def part(self, name: str, draw_fn, fill, stroke=True) -> None:
        d = ImageDraw.Draw(self.image)
        draw_fn(d, fill, INK if stroke else None)
        mask = self.masks.get(name)
        if mask is None:
            mask = Image.new("L", (W, H), 0)
            self.masks[name] = mask
        dm = ImageDraw.Draw(mask)
        draw_fn(dm, 255, 255 if stroke else None)
        self.rects[name] = mask.getbbox() or (0, 0, 0, 0)


def _rect(box, radius: int = 0, width: int = STROKE):
    def draw(d, fill, outline):
        if radius:
            d.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=width or 1)
        else:
            d.rectangle(box, fill=fill, outline=outline, width=width or 1)
    return draw


def _ellipse(box, width: int = STROKE):
    def draw(d, fill, outline):
        d.ellipse(box, fill=fill, outline=outline, width=width or 1)
    return draw


def _poly(points: List[Tuple[int, int]], width: int = STROKE):
    def draw(d, fill, outline):
        d.polygon(points, fill=fill)
        if outline is not None:
            d.line(points + [points[0]], fill=outline, width=width)
    return draw


def build() -> Sheet:
    """按"后发 → 身体 → 服装 → 头 → 五官"的顺序绘制（顺序即遮挡顺序）。"""
    s = Sheet()

    # 后发：头部外轮廓 + 两侧垂发（被躯干/脸遮住属正常遮盖）
    s.part("hair_back", _ellipse((196, 112, 404, 348)), HAIR)
    s.part("hair_back", _poly([(202, 250), (232, 250), (246, 486), (214, 486)]), HAIR)
    s.part("hair_back", _poly([(368, 250), (398, 250), (386, 486), (354, 486)]), HAIR)

    # 脖子：必须比"下巴线（脸框底 + 18% 脸高，约 y=337）"更长，否则会被并进脸
    s.part("neck", _rect((282, 300, 318, 382)), SKIN)

    # 上衣（躯干）：从脖子下方开始，盖住脖子底端
    s.part("clothes_top", _rect((252, 376, 348, 566), radius=10), TOP)

    # 手臂：贴着上衣外轮廓（描线断开）；上臂/前臂细长（宽高比 1:2 以上 → arms），
    # 手是紧凑小块（→ hands）。
    for x0, x1 in ((214, 252), (348, 386)):
        s.part("arms", _rect((x0, 385, x1, 465), radius=6), SKIN)      # 上臂 38×80
        s.part("arms", _rect((x0, 465, x1, 529), radius=6), SKIN)      # 前臂 38×64
        hx0 = x0 - 4 if x0 == 214 else x0
        hx1 = x1 + 4 if x0 == 348 else x1
        s.part("hands", _rect((hx0, 529, hx1, 565), radius=10), SKIN)   # 手 44×36

    # 裙：腰线（约 y=560）以下
    s.part("clothes_bottom", _poly([(242, 566), (358, 566), (378, 690), (222, 690)]), SKIRT)

    # 腿 / 袜 / 鞋：离中线 34px（判袜子要求 > 0.25 脸宽 ≈ 28px）
    for x0 in (252, 314):
        s.part("legs", _rect((x0, 690, x0 + 34, 800)), SKIN)
        s.part("legwear", _rect((x0, 800, x0 + 34, 836)), SOCK)
    s.part("footwear", _rect((248, 836, 290, 866), radius=5), SHOE)
    s.part("footwear", _rect((310, 836, 352, 866), radius=5), SHOE)

    # 脸
    s.part("face", _ellipse((250, 150, 350, 310)), SKIN)

    # 刘海：压住额头，但**不碰眉毛**（眉毛 y 168~180）。除了 above_eye_band 的
    # 比例要求，还必须在刘海与眉之间留 ≥4px 间隙：描线障碍带会把只差 1~2px 的
    # 两块并成一个连通域，bbox 被撑高后眉毛就跌出眉带、被判成眼睛（实测右侧）。
    s.part("hair_front", _poly([
        (250, 150), (350, 150), (350, 152), (342, 160), (334, 150), (326, 162),
        (318, 150), (310, 162), (302, 150), (294, 162), (286, 150), (278, 162),
        (270, 150), (262, 158), (250, 152),
    ]), HAIR)

    # 眼：眼白 + 虹膜（虹膜不描线，避免把眼白切成碎块）
    for x0, name in ((258, "eyes_left"), (308, "eyes_right")):
        s.part(name, _rect((x0, EYE_Y[0], x0 + 34, EYE_Y[1]), radius=6), EYE_WHITE)
        s.part(name, _ellipse((x0 + 10, EYE_Y[0] + 4, x0 + 26, EYE_Y[1] - 2), width=0), IRIS)
    # 眉毛：眼带上方 10px 的横条（above_eye_band 要求眉底 < 眼线 - 0.45 眼间距）。
    # 厚度必须 ≥ 10px：描线障碍带（Canny + 膨胀 1px）会从上下各吃掉 2~3px，
    # 7px 的细眉只剩 1~3 行，会被碎点合并（阈值 ≈162px）吞掉，眉毛层直接消失。
    s.part("eyebrows", _rect((256, BROW_Y[0], 294, BROW_Y[1]), width=0), BROW)
    s.part("eyebrows", _rect((306, BROW_Y[0], 344, BROW_Y[1]), width=0), BROW)
    # 嘴
    s.part("mouth", _rect((288, MOUTH_Y[0], 312, MOUTH_Y[1]), radius=3, width=0), MOUTH)

    return s


def transparent(image: Image.Image) -> Image.Image:
    """把纯色背景抠成透明（背景是平涂色，未做抗锯齿，可精确匹配）。"""
    rgba = image.convert("RGBA")
    px = rgba.load()
    for y in range(rgba.height):
        for x in range(rgba.width):
            r, g, b, _ = px[x, y]
            if (r, g, b) == BG:
                px[x, y] = (0, 0, 0, 0)
    return rgba


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="output/visual_test_20261215")
    args = ap.parse_args()

    out = Path(args.out)
    truth_dir = out / "truth"
    truth_dir.mkdir(parents=True, exist_ok=True)

    sheet = build()
    sheet.image.save(out / "original.png")
    transparent(sheet.image).save(out / "transparent.png")
    for name, mask in sheet.masks.items():
        mask.save(truth_dir / f"{name}.png")

    meta = {
        "canvas": [W, H],
        "background_rgb": list(BG),
        "stroke_px": STROKE,
        "palette": {k: list(v) for k, v in PALETTE.items()},
        "truth_bbox": {k: list(v) for k, v in sheet.rects.items()},
        "files": {
            "original": "original.png",
            "transparent": "transparent.png",
            "truth_dir": "truth/",
        },
    }
    (truth_dir / "meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"素材已生成: {out}/original.png、transparent.png、truth/*.png（{len(sheet.masks)} 个部件）")
    for name, box in sorted(sheet.rects.items()):
        print(f"  {name:<15} bbox={tuple(box)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
