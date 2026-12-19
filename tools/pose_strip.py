#!/usr/bin/env python3
"""固定姿态证据条带：抬臂 0°/45°/75° 的肩窝、肘部前后对比图。

做法：起一个无头 Chrome 打开播放器（``?video=1``），逐姿态调
``window.__video.renderPose({bone:{rot}})`` 把姿态钉死，再用
``canvas.toDataURL`` 取回 1080×1920 的设备像素，按 rig 的关节位置裁出肩窝/肘部
窗口，拼成"行=姿态、列=前后"的条带。

为什么不在 Python 里自己光栅化：播放器就是最终交付的渲染路径，条带必须来自
**真正会跑的那套代码**，否则条带好看、成片开裂。

用法::

    python tools/pose_strip.py \
        --before /tmp/base/output/visual_test_gen_20261215/player \
        --after output/visual_test_gen_20261215/player \
        --out docs/audit/evidence/20261218-wave-turn/wave_pose_strip_ai.png
"""

from __future__ import annotations

import argparse
import base64
import io
import json
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import render_video as rv  # noqa: E402

ANGLES = (0, 45, 75)


def pose_channels(rig: Dict[str, object], side: str, angle: float,
                  fore: float, share: float) -> Dict[str, Dict[str, float]]:
    bones = {b["name"]: b for b in rig["bones"]}
    pivot = bones[f"arm_upper_{side}"].get("rotation_center") or bones[f"arm_upper_{side}"]["pivot"]
    sign = -1.0 if float(pivot[0]) >= float(rig.get("midline") or 0) else 1.0
    out: Dict[str, Dict[str, float]] = {}
    if f"arm_shoulder_{side}" in bones:
        out[f"arm_shoulder_{side}"] = {"rot": sign * angle * share}
    out[f"arm_upper_{side}"] = {"rot": sign * angle * (1 - share)}
    if fore:
        out[f"arm_forearm_{side}"] = {"rot": fore}
    return out


def render_pose(cdp: rv.CDP, channels: Dict[str, Dict[str, float]]) -> Image.Image:
    cdp.js(f"window.__video.renderPose({json.dumps(channels)}, false)")
    data = cdp.js("document.getElementById('stage').toDataURL('image/png')")
    if not data or "," not in data:
        raise RuntimeError("取图失败")
    return Image.open(io.BytesIO(base64.b64decode(data.split(",", 1)[1]))).convert("RGB")


def joint_px(rig: Dict[str, object], name: str, scale: float,
             offset: Tuple[float, float]) -> Tuple[float, float]:
    bone = next(b for b in rig["bones"] if b["name"] == name)
    pivot = bone.get("rotation_center") or bone["pivot"]
    return (float(pivot[0]) * scale + offset[0], float(pivot[1]) * scale + offset[1])


def strip(player_dir: Path, side: str, share: float, cut: int,
          pad: int, anchor: Optional[Tuple[float, float]] = None) -> Tuple[Image.Image, Dict[str, object]]:
    rig = json.loads((player_dir / "rig.json").read_text(encoding="utf-8"))
    port = rv.free_port()
    server = rv.start_server(player_dir, port)
    chrome_port = rv.free_port()
    chrome = rv.start_chrome(chrome_port, Path(f"/tmp/chrome-strip-{port}"), 1080, 1920)
    cdp = None
    try:
        cdp, _ = rv.open_video_page(chrome_port, f"http://127.0.0.1:{port}/?video=1")
        scale = 1080 / float(rig["canvas"][0]) * 0.96
        offset = (round((1080 - float(rig["canvas"][0]) * scale) / 2),
                  round((1920 - float(rig["canvas"][1]) * scale) / 2))
        shoulder = joint_px(rig, f"arm_upper_{side}", scale, offset)
        elbow = joint_px(rig, f"arm_forearm_{side}", scale, offset)
        # 前后两套 rig 的肩枢轴可能不同（碎片剥离后重新解出的肩点会移动），
        # 各自裁自己的肩点会让两行窗口错位、看着像缩放不同。给 --anchor 就把
        # 两行钉在同一个模型坐标窗口上，逐像素可比。
        if anchor is not None:
            shoulder = (float(anchor[0]) * scale + offset[0],
                        float(anchor[1]) * scale + offset[1])
        rows: List[Image.Image] = []
        for angle in ANGLES:
            img = render_pose(cdp, pose_channels(rig, side, angle, 0.0, share))
            rows.append(img)
        crops = []
        for img in rows:
            sx = int(max(0, min(1080 - 2 * cut, shoulder[0] - cut)))
            sy = int(max(0, min(1920 - 2 * cut, shoulder[1] - cut)))
            crops.append(img.crop((sx, sy, sx + 2 * cut, sy + 2 * cut)))
        band = Image.new("RGB", (2 * cut * len(crops), 2 * cut + 28), (255, 255, 255))
        draw = ImageDraw.Draw(band)
        for i, crop in enumerate(crops):
            band.paste(crop, (i * 2 * cut, 28))
            draw.text((i * 2 * cut + 6, 8), f"{ANGLES[i]}deg", fill=(20, 20, 20))
        return band, {"shoulder_px": shoulder, "elbow_px": elbow,
                      "scale": round(scale, 4), "offset": offset}
    finally:
        if cdp is not None:
            cdp.close()
        chrome.terminate()
        server.terminate()


def render_turn(cdp: rv.CDP, yaw: float) -> Image.Image:
    cdp.js(f"window.__video.renderTurn({yaw}, false)")
    data = cdp.js("document.getElementById('stage').toDataURL('image/png')")
    if not data or "," not in data:
        raise RuntimeError("取图失败")
    return Image.open(io.BytesIO(base64.b64decode(data.split(",", 1)[1]))).convert("RGB")


def strip_turn(player_dir: Path, yaws: Sequence[float], cut: int) -> Image.Image:
    rig = json.loads((player_dir / "rig.json").read_text(encoding="utf-8"))
    port = rv.free_port()
    server = rv.start_server(player_dir, port)
    chrome_port = rv.free_port()
    chrome = rv.start_chrome(chrome_port, Path(f"/tmp/chrome-turn-{port}"), 1080, 1920)
    cdp = None
    try:
        cdp, _ = rv.open_video_page(chrome_port, f"http://127.0.0.1:{port}/?video=1")
        scale = 1080 / float(rig["canvas"][0]) * 0.96
        offset = (round((1080 - float(rig["canvas"][0]) * scale) / 2),
                  round((1920 - float(rig["canvas"][1]) * scale) / 2))
        head = next(b for b in rig["bones"] if b["name"] == "head")
        pivot = head.get("rotation_center") or head["pivot"]
        cx = float(pivot[0]) * scale + offset[0]
        cy = float(pivot[1]) * scale + offset[1]
        crops = []
        for yaw in yaws:
            img = render_turn(cdp, yaw)
            sx = int(max(0, min(1080 - 2 * cut, cx - cut)))
            sy = int(max(0, min(1920 - 2 * cut, cy - cut)))
            crops.append(img.crop((sx, sy, sx + 2 * cut, sy + 2 * cut)))
        band = Image.new("RGB", (2 * cut * len(crops), 2 * cut + 28), (255, 255, 255))
        draw = ImageDraw.Draw(band)
        for i, crop in enumerate(crops):
            band.paste(crop, (i * 2 * cut, 28))
            draw.text((i * 2 * cut + 6, 8), f"yaw {yaws[i]:+.0f}", fill=(20, 20, 20))
        return band
    finally:
        if cdp is not None:
            cdp.close()
        chrome.terminate()
        server.terminate()


def main() -> int:
    ap = argparse.ArgumentParser(description="抬臂 / 转头 前后对比条带")
    ap.add_argument("--mode", choices=("wave", "turn"), default="wave")
    ap.add_argument("--before", default=None)
    ap.add_argument("--after", required=True)
    ap.add_argument("--side", default="L")
    ap.add_argument("--share", type=float, default=0.0)
    ap.add_argument("--yaws", default="-22,0,22")
    ap.add_argument("--cut", type=int, default=210, help="裁剪半宽（设备像素）")
    ap.add_argument("--anchor", default=None,
                    help="裁剪窗口的模型坐标锚点 x,y（前后两套 rig 用同一窗口）")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    def resolve(value: str) -> Path:
        path = Path(value)
        return path if path.is_absolute() else (ROOT / path)

    out = resolve(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    if args.mode == "turn":
        band = strip_turn(resolve(args.after), [float(v) for v in args.yaws.split(",")], args.cut)
        band.save(out)
        print(f"条带 {out} {band.width}×{band.height}")
        return 0

    panels = []
    anchor = None
    if args.anchor:
        ax, ay = (float(v) for v in args.anchor.split(","))
        anchor = (ax, ay)
    meta: Dict[str, object] = {"side": args.side, "share": args.share, "anchor": anchor}
    if args.before:
        band, info = strip(resolve(args.before), args.side, 0.0, args.cut, 0, anchor)
        panels.append(("before", band))
        meta["before"] = info
    band, info = strip(resolve(args.after), args.side, args.share, args.cut, 0, anchor)
    panels.append(("after", band))
    meta["after"] = info
    width = max(b.width for _, b in panels)
    height = sum(b.height + 24 for _, b in panels)
    sheet = Image.new("RGB", (width, height), (255, 255, 255))
    draw = ImageDraw.Draw(sheet)
    y = 0
    for label, band in panels:
        draw.text((4, y + 4), label, fill=(0, 0, 0))
        sheet.paste(band, (0, y + 22))
        y += band.height + 24
    sheet.save(out)
    print(f"条带 {out} {sheet.width}×{sheet.height}")
    print(json.dumps(meta, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
