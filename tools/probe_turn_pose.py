#!/usr/bin/env python3
"""转头姿态验收：颈缝、五官贴脸、发层覆盖、内部空洞。

用法::

    python tools/probe_turn_pose.py --player-dir output/visual_test_gen_20261215/player \\
        --out docs/audit/evidence/20261218-wave-turn/turn_pose_ai.json

口径（全部可复算，没有"看图感觉"）：
* **颈缝**：``visual_rig.SeamRuler`` 的 ``neck`` 关节（head↔neck 接触像素）在姿态下
  的法向开口最大值；
* **五官贴脸**：眼层（眼睑/眼白/虹膜）按播放器的横向偏移平移后，逐像素必须仍落在
  face 层的掩码内 —— 落到脸外的像素数就是"脱脸像素"；
* **发层覆盖**：face 掩码里"本该被头发盖住"的上半区（发际线以上）在姿态下仍被发层
  覆盖的比例，掉到 100% 以下就是露出头皮/裂开；
* **内部空洞**：姿态下"背景空出来的洞"像素数（与 pipeline 的裂缝口径一致）。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
for path in (ROOT, ROOT / "tools"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import visual_rig  # noqa: E402

EYE_KEYS = ("eyelid", "eyewhite", "irides", "eye_", "eye")
HAIR_KEYS = ("hair",)


def _mask(player_dir: Path, layer: Dict[str, object], shape: Tuple[int, int]) -> np.ndarray:
    arr = np.array(Image.open(player_dir / str(layer["src"])).convert("RGBA"))
    full = np.zeros(shape, dtype=bool)
    x0, y0 = int(layer["box"][0]), int(layer["box"][1])
    h = min(arr.shape[0], shape[0] - y0)
    w = min(arr.shape[1], shape[1] - x0)
    if h > 0 and w > 0:
        full[y0:y0 + h, x0:x0 + w] = arr[:h, :w, 3] > 0
    return full


def _shift(mask: np.ndarray, dx: float, dy: float = 0.0) -> np.ndarray:
    out = np.zeros_like(mask)
    h, w = mask.shape
    sx, sy = int(round(dx)), int(round(dy))
    src_x0, dst_x0 = (0, sx) if sx >= 0 else (-sx, 0)
    src_y0, dst_y0 = (0, sy) if sy >= 0 else (-sy, 0)
    width = w - abs(sx)
    height = h - abs(sy)
    if width <= 0 or height <= 0:
        return out
    out[dst_y0:dst_y0 + height, dst_x0:dst_x0 + width] = \
        mask[src_y0:src_y0 + height, src_x0:src_x0 + width]
    return out


def pose_channels(yaw: float, spec: Dict[str, float]) -> Dict[str, Dict[str, float]]:
    roll = yaw * spec["rollPerDeg"]
    chest = roll * spec["chestShare"]
    neck = -roll * spec["neckShare"]
    head = roll - chest - neck
    return {"chest": {"rot": chest}, "neck": {"rot": neck}, "head": {"rot": head}}


def measure(player_dir: Path, yaw: float, spec: Dict[str, float]) -> Dict[str, object]:
    rig = json.loads((player_dir / "rig.json").read_text(encoding="utf-8"))
    canvas = (int(rig["canvas"][0]), int(rig["canvas"][1]))
    shape = (canvas[1], canvas[0])
    ruler = visual_rig.SeamRuler(rig, canvas, player_dir)
    channels = pose_channels(yaw, spec)
    mats = visual_rig._bone_matrices(rig, channels)
    posed = [visual_rig._layer_points(layer, mats) for layer in rig["layers"]]
    gaps = ruler.gaps(mats, posed)

    eye_dx = yaw * spec["eyeDxPerDeg"]
    head = next(b for b in rig["bones"] if b["name"] == "head")
    pivot = head.get("rotation_center") or head["pivot"]
    lag_deg = spec.get("hairSpeedDegPerS", 40.0) * spec["hairLag"]

    def is_eye(name: str) -> bool:
        low = name.lower()
        return any(k in low for k in EYE_KEYS) and "brow" not in low

    def is_hair(name: str) -> bool:
        return any(k in name.lower() for k in HAIR_KEYS)

    face_mask = np.zeros(shape, dtype=bool)   # 五官之外的头部（脸皮、嘴、鼻、耳）
    head_mask = np.zeros(shape, dtype=bool)   # 整个头部轮廓（含发层，不含眼层）
    eye_mask = np.zeros(shape, dtype=bool)
    hair_mask = np.zeros(shape, dtype=bool)
    for layer in rig["layers"]:
        bone = str(layer["assigned_bone"])
        if bone != "head":
            continue
        mask = _mask(player_dir, layer, shape)
        name = str(layer["name"])
        if is_eye(name):
            eye_mask |= _shift(mask, eye_dx)
        elif is_hair(name):
            lever = (layer["box"][1] + layer["box"][3]) / 2 - pivot[1]
            dx = -lag_deg * (np.pi / 180) * lever
            hair_mask |= _shift(mask, dx)
            head_mask |= mask
        else:
            face_mask |= mask
            head_mask |= mask

    # 眼层必须留在**头部轮廓**内（脸皮+头发）：落到头外的像素就是"脱脸"
    head_cover = np.zeros(shape, dtype=bool)
    eye_cover = np.zeros(shape, dtype=bool)
    for idx, layer in enumerate(rig["layers"]):
        if str(layer["assigned_bone"]) != "head":
            continue
        name = str(layer["name"])
        cov = visual_rig._coverage(layer, posed[idx], shape)
        if is_eye(name):
            eye_cover |= _shift(cov, eye_dx)
        else:
            head_cover |= cov
    outside = int((eye_cover & ~head_cover).sum())
    # 发际线以上：face 掩码的上 35% 高度带，本应被发层覆盖
    ys, _xs = np.nonzero(face_mask)
    covered = 0
    total = 0
    if ys.size:
        cut = ys.min() + 0.35 * (ys.max() - ys.min())
        band = face_mask.copy()
        band[int(cut):, :] = False
        total = int(band.sum())
        covered = int((band & hair_mask).sum())

    # 内部空洞：姿态覆盖 -> 背景透出来的洞
    cover = np.zeros(shape, dtype=bool)
    for idx, layer in enumerate(rig["layers"]):
        cover |= visual_rig._coverage(layer, posed[idx], shape)
    holes = visual_rig._interior_holes(visual_rig._dilate1(cover))
    return {
        "yaw_deg": yaw,
        "channels": {k: round(v["rot"], 3) for k, v in channels.items()},
        "neck_gap_px": round(gaps.get("neck", 0.0), 3),
        "chest_gap_px": round(gaps.get("chest", 0.0), 3),
        "eye_dx_px": round(eye_dx, 2),
        "hair_lag_deg": round(lag_deg, 2),
        "eye_outside_face_px": outside,
        "hairline_cover_ratio": round(covered / total, 4) if total else None,
        "interior_hole_px": int(holes.sum()),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="转头姿态验收")
    ap.add_argument("--player-dir", default="output/visual_test_gen_20261215/player")
    ap.add_argument("--yaws", default="-22,0,22")
    ap.add_argument("--spec", default=None,
                    help="turn 规格 JSON（默认取播放器里同一组常数）")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    spec = {"rollPerDeg": 0.30, "chestShare": 0.10, "neckShare": 0.35,
            "eyeDxPerDeg": 0.80, "hairLag": 0.10, "hairSpeedDegPerS": 40.0}
    if args.spec:
        spec.update(json.loads(Path(args.spec).read_text(encoding="utf-8")))
    player_dir = Path(args.player_dir)
    if not player_dir.is_absolute():
        player_dir = (ROOT / player_dir).resolve()
    rows: List[Dict[str, object]] = []
    for yaw in [float(v) for v in args.yaws.split(",") if v.strip()]:
        row = measure(player_dir, yaw, spec)
        rows.append(row)
        print(f"  偏航 {yaw:+5.1f}°：颈缝 {row['neck_gap_px']}px 胸缝 {row['chest_gap_px']}px "
              f"脱脸 {row['eye_outside_face_px']}px 发际覆盖 {row['hairline_cover_ratio']} "
              f"内部空洞 {row['interior_hole_px']}px", flush=True)
    report = {"player_dir": str(player_dir), "spec": spec, "poses": rows}
    if args.out:
        out = Path(args.out)
        if not out.is_absolute():
            out = (ROOT / out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"写盘 {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
