#!/usr/bin/env python3
"""单姿态接缝探针：抬臂 0° / 45° / 75° 的肩缝、肘缝、腋下拉伸。

为什么单独做姿态注入：``evaluate_deformation`` 只跑 rig.json 里登记的动作曲线
（待机最大 ±6°、舞蹈 ±5°），而挥手要把上臂抬到 75° —— 那是曲线表的 12 倍。
直接改``ParamArmL`` 的范围会连带改掉 13 项验收里的参数区间，所以这里**绕过参数
层**，直接给骨骼通道写角度（与播放器 ``videoChannels`` 的做法一致）。

量法与验收完全同一把尺子：``visual_rig.SeamRuler``（接触像素对 + 法向开口）。
额外量两项肩部专项指标：

* ``armpit_open_px``   腋下接触带（肩枢轴以下的胸↔上臂接触像素）的法向开口；
* ``armpit_stretch_px``同一带内像素对的距离变化最大值（含切向滑移，即"皮肤被拉伸"）。

用法::

    python tools/probe_arm_pose.py --player-dir output/visual_test_gen_20261215/player
    python tools/probe_arm_pose.py --player-dir <dir> --angles 0,45,75 --swing 16 \\
        --out docs/audit/evidence/20261218-wave-turn/arm_pose_baseline.json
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


def _matrix(rig: Dict[str, object], rot: Dict[str, float]) -> Dict[str, Dict[str, float]]:
    channels: Dict[str, Dict[str, float]] = {}
    for bone, deg in rot.items():
        channels[bone] = {"rot": float(deg), "tx": 0.0, "ty": 0.0}
    return channels


def _raise_sign(rig: Dict[str, object], bone: str) -> float:
    """让上臂**向上**抬（画面外上）的旋转符号。

    画布 y 轴向下，正角度在视觉上是顺时针；手臂枢轴在躯干外侧，所以
    "画面右侧的手臂"要用负角度才往抬。用枢轴相对中线的关系判，不写死侧别。
    """
    pivot = next((b.get("rotation_center") or b["pivot"]
                  for b in rig["bones"] if b["name"] == bone), None)
    if pivot is None:
        raise KeyError(bone)
    mid = float(rig.get("midline") or 0.0)
    return -1.0 if float(pivot[0]) >= mid else 1.0


def _arm_layers(rig: Dict[str, object], bone: str) -> List[Dict[str, object]]:
    return [l for l in rig["layers"] if str(l.get("assigned_bone")) == bone]


def measure_pose(rig: Dict[str, object], ruler: visual_rig.SeamRuler,
                 rot: Dict[str, float]) -> Dict[str, object]:
    channels = _matrix(rig, rot)
    mats = visual_rig._bone_matrices(rig, channels)
    posed = [visual_rig._layer_points(layer, mats) for layer in rig["layers"]]
    gaps = ruler.gaps(mats, posed)
    return {"channels": rot, "gaps": {k: round(v, 3) for k, v in gaps.items()},
            "posed": posed, "mats": mats}


def armpit_metrics(rig: Dict[str, object], ruler: visual_rig.SeamRuler,
                   side: str, posed: List[np.ndarray],
                   shoulder_y: float, band_px: float) -> Dict[str, float]:
    """腋下（肩缝靠下的那一半接触像素）的开口与拉伸。

    肩缝的接触点沿肩窝分布：上端是肩线、下端是腋窝。取 y 在中位数以下的接触对
    作为"腋下带"，与 ``band_px`` 一起决定取样范围（band 只是下限保护）。
    """
    joint = f"shoulder_{side}"
    seam = next((s for s in ruler.seams if s.get("joint") == joint), None)
    if not seam or seam.get("status") != "ok":
        return {"armpit_open_px": 0.0, "armpit_stretch_px": 0.0, "armpit_pairs": 0}
    groups = (seam.get("groups") or {})
    all_y = np.concatenate([np.asarray(p, dtype=np.int64)[:, 0] for p in groups.values()]) \
        if groups else np.zeros(0)
    if all_y.size == 0:
        return {"armpit_open_px": 0.0, "armpit_stretch_px": 0.0, "armpit_pairs": 0}
    cut = float(np.median(all_y))
    opening = 0.0
    stretch = 0.0
    count = 0
    for (li_c, li_p), pairs in groups.items():
        arr = np.asarray(pairs, dtype=np.int64)
        cy, cx, py, px = arr[:, 0], arr[:, 1], arr[:, 2], arr[:, 3]
        zone = (cy >= cut) & (py >= cut)
        if not zone.any():
            continue
        dc = visual_rig._pixel_displacement(ruler.layers[li_c], ruler.rest_pts[li_c],
                                            posed[li_c], cy[zone], cx[zone])
        dp = visual_rig._pixel_displacement(ruler.layers[li_p], ruler.rest_pts[li_p],
                                            posed[li_p], py[zone], px[zone])
        nx = (cx[zone] - px[zone]).astype(float)
        ny = (cy[zone] - py[zone]).astype(float)
        norm = np.hypot(nx, ny)
        norm[norm < 1e-9] = 1.0
        rel = dc - dp
        opening = max(opening, float(((rel[:, 0] * nx + rel[:, 1] * ny) / norm).max()))
        rest_d = np.hypot(cx[zone] - px[zone], cy[zone] - py[zone])
        moved_d = np.hypot((cx[zone] + dc[:, 0]) - (px[zone] + dp[:, 0]),
                           (cy[zone] + dc[:, 1]) - (py[zone] + dp[:, 1]))
        stretch = max(stretch, float(np.abs(moved_d - rest_d).max()))
        count += int(zone.sum())
    return {"armpit_open_px": round(opening, 3),
            "armpit_stretch_px": round(stretch, 3), "armpit_pairs": count}


def arm_span(rig: Dict[str, object], side: str) -> float:
    """肩到肘的距离（用来把"肩窝"半径换算成比例）。"""
    bones = {b["name"]: b for b in rig["bones"]}
    s = bones.get(f"arm_upper_{side}")
    e = bones.get(f"arm_forearm_{side}")
    if not s or not e:
        return 0.0
    sp = s.get("rotation_center") or s["pivot"]
    ep = e.get("rotation_center") or e["pivot"]
    return float(np.hypot(float(ep[0]) - float(sp[0]), float(ep[1]) - float(sp[1])))


def socket_gap(rig: Dict[str, object], ruler: visual_rig.SeamRuler, side: str,
               posed: List[np.ndarray], shoulder_y: float, span: float,
               zone: float) -> Optional[float]:
    """肩窝接缝开口：只取距肩枢轴 ``zone × 肩肘距`` 以内的接触像素。

    为什么还要这个数：静止时手臂贴着躯干画的素材（合成素材）肩部接触带会沿整条
    上臂延伸，抬臂时"手臂离开身体"也会被全接触口径记进去——那不是撕裂。肩窝口径
    只量肩关节周围的接触，和"接缝"的物理含义一致；两者都输出，不藏。
    """
    joint = f"shoulder_{side}"
    seam = next((s for s in ruler.seams if s.get("joint") == joint), None)
    if not seam or seam.get("status") != "ok" or span <= 0:
        return None
    pivot = next((b.get("rotation_center") or b["pivot"] for b in rig["bones"]
                  if b["name"] == f"arm_upper_{side}"), None)
    if pivot is None:
        return None
    worst = 0.0
    for (li_c, li_p), pairs in (seam.get("groups") or {}).items():
        arr = np.asarray(pairs, dtype=np.int64)
        cy, cx, py, px = arr[:, 0], arr[:, 1], arr[:, 2], arr[:, 3]
        keep = np.hypot(cx - float(pivot[0]), cy - float(pivot[1])) <= zone * span
        if not keep.any():
            continue
        dc = visual_rig._pixel_displacement(ruler.layers[li_c], ruler.rest_pts[li_c],
                                            posed[li_c], cy[keep], cx[keep])
        dp = visual_rig._pixel_displacement(ruler.layers[li_p], ruler.rest_pts[li_p],
                                            posed[li_p], py[keep], px[keep])
        nx = (cx[keep] - px[keep]).astype(float)
        ny = (cy[keep] - py[keep]).astype(float)
        norm = np.hypot(nx, ny)
        norm[norm < 1e-9] = 1.0
        rel = dc - dp
        worst = max(worst, float(((rel[:, 0] * nx + rel[:, 1] * ny) / norm).max()))
    return round(worst, 3)


def run(player_dir: Path, angles: Sequence[float], swing: float,
        sides: Sequence[str], band_px: float, share: float,
        zone: float) -> Dict[str, object]:
    rig = json.loads((player_dir / "rig.json").read_text(encoding="utf-8"))
    canvas = (int(rig["canvas"][0]), int(rig["canvas"][1]))
    ruler = visual_rig.SeamRuler(rig, canvas, player_dir)
    bones = {b["name"]: b for b in rig["bones"]}
    out: Dict[str, object] = {"player_dir": str(player_dir), "canvas": list(canvas),
                              "bones": len(rig["bones"]),
                              "shoulder_share": share, "poses": {}}
    for side in sides:
        upper = f"arm_upper_{side}"
        fore = f"arm_forearm_{side}"
        shoulder = f"arm_shoulder_{side}"
        if upper not in bones:
            out["poses"][side] = {"error": f"没有 {upper}"}
            continue
        sign = _raise_sign(rig, upper)
        shoulder_y = float((bones[upper].get("rotation_center")
                            or bones[upper]["pivot"])[1])
        rows = []
        for angle in angles:
            for fore_deg in (0.0, swing, -swing):
                if angle == 0 and fore_deg != 0.0:
                    continue
                rot: Dict[str, float] = {}
                if shoulder in bones:
                    # 与播放器同一条拆分：肩辅助骨吃 share，上臂吃余量
                    rot[shoulder] = sign * float(angle) * share
                    rot[upper] = sign * float(angle) * (1.0 - share)
                else:
                    rot[upper] = sign * float(angle)
                if fore_deg:
                    rot[fore] = float(fore_deg)
                res = measure_pose(rig, ruler, rot)
                armpit = armpit_metrics(rig, ruler, side, res["posed"], shoulder_y, band_px)
                socket = socket_gap(rig, ruler, side, res["posed"], shoulder_y,
                                    arm_span(rig, side), zone)
                row = {
                    "angle_deg": float(angle),
                    "forearm_deg": float(fore_deg),
                    "shoulder_gap_px": res["gaps"].get(f"shoulder_{side}"),
                    "elbow_gap_px": res["gaps"].get(f"elbow_{side}"),
                    "shoulder_socket_gap_px": socket,
                    **armpit,
                }
                rows.append(row)
                print(f"  {side} 上臂 {angle:5.1f}° 前臂 {fore_deg:+5.1f}°："
                      f"肩缝 {row['shoulder_gap_px']}px（肩窝 {socket}px）"
                      f" 肘缝 {row['elbow_gap_px']}px "
                      f"腋下开口 {armpit['armpit_open_px']}px "
                      f"拉伸 {armpit['armpit_stretch_px']}px", flush=True)
        out["poses"][side] = rows
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="抬臂姿态接缝探针（0/45/75°）")
    ap.add_argument("--player-dir", default="output/visual_test_gen_20261215/player")
    ap.add_argument("--angles", default="0,45,75")
    ap.add_argument("--swing", type=float, default=16.0, help="前臂摆动角度（±）")
    ap.add_argument("--sides", default="L,R")
    ap.add_argument("--band", type=float, default=24.0, help="腋下带起点相对肩枢轴的像素")
    ap.add_argument("--share", type=float, default=0.0,
                    help="可选：肩辅助骨承担的抬臂比例（当前 rig 没有肩骨，默认 0）")
    ap.add_argument("--zone", type=float, default=0.55,
                    help="肩窝半径（相对肩肘距）")
    ap.add_argument("--out", default=None, help="把 JSON 写到该路径")
    args = ap.parse_args()
    player_dir = (ROOT / args.player_dir).resolve() if not Path(args.player_dir).is_absolute() \
        else Path(args.player_dir)
    angles = [float(v) for v in args.angles.split(",") if v.strip()]
    sides = [v.strip().upper() for v in args.sides.split(",") if v.strip()]
    report = run(player_dir, angles, args.swing, sides, args.band, args.share, args.zone)
    if args.out:
        path = (ROOT / args.out).resolve() if not Path(args.out).is_absolute() else Path(args.out)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"写盘 {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
