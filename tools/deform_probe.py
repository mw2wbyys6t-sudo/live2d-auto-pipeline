#!/usr/bin/env python3
"""形变探针：单骨骼旋转下，逐层/逐点测位移，并把原始日志落盘（可独立复算）。

为什么单独一个脚本
------------------
``report.json`` 里的 ``side_evidence`` 是流水线内部算的，审阅方拿不到中间量。
这里只依赖 ``rig.json``（骨骼枢轴 + 每层形变网格 + 逐顶点权重）和图层 PNG，
用同一套 LBS 公式重算，把「旋转角度 / 目标骨骼 / 被测网格 / 单位 / 结果」全部
写进日志，任何一步都能对上。

定义（全部写进输出的 ``definitions`` 字段）
-------------------------------------------
* **单位**：位移 px（图像坐标，与原图同尺度）；角度 deg（绕骨骼枢轴，图像 y 轴向下，
  正角为顺时针）。
* **跟随位移 follow_px**：``own_bone == probe_bone`` 的层，其**离枢轴最远的可见
  像素**在该骨骼旋转下的位移。这是"这个部件动没动"。
* **串扰位移 crosstalk_px**：``own_bone`` 既不是 probe_bone、也不是它的祖先的层，
  在同一旋转下的**最大顶点位移**。这块像素本来不该动。
  * 串扰阈值 ``CROSSTALK_PX = 1.0``：与设计规范里最严的头部阈值同量级（亚像素级
    不可见）。超过就要么改权重、要么在报告里说明。
* **左右串扰 crosstalk_side_px**：probe_bone 与层 own_bone 都带侧别且侧别相反。
* **留存率**：``follow_px / (理论刚体位移)``，说明部件是否"跟着自己的骨骼走"。

用法::

    python tools/deform_probe.py --rig output/<asset>/player/rig.json \
        --layers output/<asset>/layers_self_split --angle 15 --out <日志.json>
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
from PIL import Image

#: 串扰判定阈值（px）：与设计规范里最严的头部阈值同量级。
CROSSTALK_PX = 1.0


def _rot(deg: float, px: float, py: float) -> List[float]:
    """绕 (px,py) 旋转 deg 度的 2×3 仿射矩阵（与播放器/visual_rig 同公式）。"""
    rad = math.radians(deg)
    c, s = math.cos(rad), math.sin(rad)
    return [c, s, -s, c, px - c * px + s * py, py - s * px - c * py]


def _mul(m: List[float], n: List[float]) -> List[float]:
    return [
        m[0] * n[0] + m[2] * n[1], m[1] * n[0] + m[3] * n[1],
        m[0] * n[2] + m[2] * n[3], m[1] * n[2] + m[3] * n[3],
        m[0] * n[4] + m[2] * n[5] + m[4], m[1] * n[4] + m[3] * n[5] + m[5],
    ]


IDENT = [1.0, 0.0, 0.0, 1.0, 0.0, 0.0]


def _world(rig: Dict[str, object], pose: Dict[str, List[float]]) -> Dict[str, List[float]]:
    """父先子后的正向运动学；``pose`` 里没有的骨骼用单位矩阵。"""
    out: Dict[str, List[float]] = {}
    for bone in rig["bones"]:
        name = bone["name"]
        local = pose.get(name, IDENT)
        out[name] = _mul(out[bone["parent"]], local) if bone.get("parent") else local
    return out


def _deform(layer: Dict[str, object], mats: Dict[str, List[float]]) -> np.ndarray:
    """线性混合蒙皮：返回该层每个顶点的世界坐标（与播放器 deformLayer 同公式）。"""
    box = layer["box"]
    cols, rows = int(layer["cols"]), int(layer["rows"])
    names = list(layer["bones"])
    weights = np.asarray(layer["weights"], dtype=float)
    pts = np.zeros(((cols + 1) * (rows + 1), 2), dtype=float)
    vi = 0
    for j in range(rows + 1):
        y = box[1] + (box[3] - box[1]) * (j / rows)
        for i in range(cols + 1):
            x = box[0] + (box[2] - box[0]) * (i / cols)
            px, py = 0.0, 0.0
            for k, bone in enumerate(names):
                w = weights[vi, k]
                if not w:
                    continue
                m = mats[bone]
                px += w * (m[0] * x + m[2] * y + m[4])
                py += w * (m[1] * x + m[3] * y + m[5])
            pts[vi] = (px, py)
            vi += 1
    return pts


def _visible_points(layers_dir: Path, name: str) -> Optional[np.ndarray]:
    path = layers_dir / f"{name}.png"
    if not path.is_file():
        return None
    alpha = np.array(Image.open(path).convert("RGBA"))[:, :, 3]
    ys, xs = np.nonzero(alpha > 0)
    return np.stack([xs, ys], axis=1) if len(xs) else None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rig", required=True)
    ap.add_argument("--layers", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--angle", type=float, default=15.0)
    args = ap.parse_args()

    rig = json.loads(Path(args.rig).read_text(encoding="utf-8"))
    layers_dir = Path(args.layers)
    layers = [l for l in rig["layers"] if (layers_dir / Path(l["src"]).name).is_file()]
    pivots = {b["name"]: tuple(b["pivot"]) for b in rig["bones"]}
    parent = {b["name"]: b.get("parent") for b in rig["bones"]}

    def ancestors(bone: str) -> set:
        out, cur = set(), parent.get(bone)
        while cur:
            out.add(cur)
            cur = parent.get(cur)
        return out

    def descendants(bone: str) -> set:
        out, stack = set(), list(children.get(bone, []))
        while stack:
            cur = stack.pop()
            out.add(cur)
            stack.extend(children.get(cur, []))
        return out

    children: Dict[str, List[str]] = {}
    for name, par in parent.items():
        if par:
            children.setdefault(par, []).append(name)

    def side(bone: str) -> Optional[str]:
        for token, value in (("_L", "L"), ("_R", "R")):
            if bone.endswith(token):
                return value
        return None

    # 静止姿态的顶点位置（用于算位移）
    rest_mats = _world(rig, {})
    rest = {l["name"]: _deform(l, rest_mats) for l in layers}

    rows: List[Dict[str, object]] = []
    for bone in [b["name"] for b in rig["bones"]]:
        if bone in {"root"}:
            continue        # root 只有平移，没有"旋转串扰"可测
        pose = {bone: _rot(args.angle, *pivots[bone])}
        mats = _world(rig, pose)
        for layer in layers:
            name = layer["name"]
            own = str(layer.get("assigned_bone") or "")
            now = _deform(layer, mats)
            delta = np.linalg.norm(now - rest[name], axis=1)
            entry = {
                "probe_bone": bone,
                "angle_deg": args.angle,
                "layer": name,
                "own_bone": own,
                "mesh_vertices": int(len(delta)),
                "max_px": round(float(delta.max()), 4),
                "mean_px": round(float(delta.mean()), 4),
                "relation": ("own" if own == bone
                             else ("ancestor" if bone in ancestors(own)
                                   else ("descendant" if own in descendants(bone)
                                         else "cross"))),
            }
            if entry["relation"] in ("own", "ancestor", "descendant"):
                # 被判为"应该动"的层：follow 用最远可见像素算，便于和报告对照
                vis = _visible_points(layers_dir, Path(str(layer["src"])).name[:-4])
                if vis is not None:
                    box = layer["box"]
                    cols, rows_n = int(layer["cols"]), int(layer["rows"])
                    xs = box[0] + (box[2] - box[0]) * (np.arange(cols + 1) / cols)
                    ys = box[1] + (box[3] - box[1]) * (np.arange(rows_n + 1) / rows_n)
                    grid = np.stack(np.meshgrid(xs, ys), axis=-1).reshape(-1, 2)
                    px, py = pivots.get(own, pivots[bone])
                    far_index = int(np.argmax(np.hypot(grid[:, 0] - px,
                                                      grid[:, 1] - py)))
                    # 用同一条权重行把该格点位移出来（与顶点同公式）
                    weights = np.asarray(layer["weights"], dtype=float)
                    names = list(layer["bones"])
                    x0, y0 = grid[far_index]
                    p0 = np.zeros(2)
                    p1 = np.zeros(2)
                    for k, bn in enumerate(names):
                        w = weights[far_index, k]
                        if not w:
                            continue
                        m0, m1 = rest_mats[bn], mats[bn]
                        p0 += w * np.array([m0[0] * x0 + m0[2] * y0 + m0[4],
                                            m0[1] * x0 + m0[3] * y0 + m0[5]])
                        p1 += w * np.array([m1[0] * x0 + m1[2] * y0 + m1[4],
                                            m1[1] * x0 + m1[3] * y0 + m1[5]])
                    entry["follow_pivot"] = [round(float(v), 2) for v in grid[far_index]]
                    entry["follow_px"] = round(float(np.linalg.norm(p1 - p0)), 3)
            if entry["relation"] == "cross":
                entry["crosstalk_px"] = entry["max_px"]
                entry["crosstalk_side_px"] = (
                    entry["max_px"] if (side(bone) and side(own) and side(bone) != side(own))
                    else 0.0)
            rows.append(entry)

    cross = [r for r in rows if r["relation"] == "cross"]
    side_cross = [r for r in rows if r["relation"] == "cross" and r["crosstalk_side_px"]]
    follows = {(r["probe_bone"], r["layer"]): r.get("follow_px") for r in rows
               if "follow_px" in r}
    out = {
        "definitions": {
            "unit": "px（图像坐标，与原图同尺度）；角度 deg，绕骨骼枢轴，正角顺时针",
            "follow_px": "own_bone==probe_bone 的层上，离枢轴最远的格点在该旋转下的位移",
            "crosstalk_px": "关系为 cross（own_bone 既不是 probe 也不是它的祖先）的层的最大顶点位移",
            "crosstalk_side_px": "cross 且 probe 与 own_bone 侧别相反时的最大顶点位移",
            "crosstalk_threshold_px": CROSSTALK_PX,
            "angle_deg": args.angle,
            "layers_dir": str(layers_dir),
            "rig": str(args.rig),
            "note": "LBS 公式与 tools/visual_player/player.js 的 deformLayer 相同："
                    "顶点位置 = Σ w_b · M_b·v（M_b 为父先子后正向运动学矩阵）",
        },
        "summary": {
            "layer_count": len(layers),
            "bone_count": len(rig["bones"]) - 1,
            "crosstalk_pairs": len(cross),
            "crosstalk_max_px": round(max(r["max_px"] for r in cross), 4) if cross else 0.0,
            "crosstalk_over_threshold": sum(1 for r in cross if r["max_px"] > CROSSTALK_PX),
            "crosstalk_side_pairs": len(side_cross),
            "crosstalk_side_max_px": round(max(r["crosstalk_side_px"] for r in side_cross), 4)
            if side_cross else 0.0,
            "crosstalk_side_over_threshold": sum(
                1 for r in side_cross if r["crosstalk_side_px"] > CROSSTALK_PX),
            "follow": {f"{b}->{l}": v for (b, l), v in follows.items()
                       if b in ("head", "arm_forearm_L", "arm_forearm_R",
                                "shin_L", "shin_R", "thigh_L", "thigh_R")},
        },
        "rows": rows,
    }
    Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(out["summary"], ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
