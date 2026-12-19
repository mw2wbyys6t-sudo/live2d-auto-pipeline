#!/usr/bin/env python3
"""把本仓库的 ``rig.json`` 导出成**验收工具认识的输入**（不改业务代码 / 不改产物）。

质量与交付事业部的独立验收工具（``layering_rig_acceptance.py``）读的是
Cubism 风格的 ``rig.json``（bones + parameters + meshes[].vertices/weights）和
播放器目录（``*.model3.json`` + ``motions/*.motion3.json`` + ``fps.json``）。
本仓库的 rig 是"每层一个形变网格 + 逐顶点骨骼名/权重并行数组"，字段名不同、
但信息等价，所以在验收侧做一次**只读转换**：

* ``bones``      ← ``rig["bones"]``（name/parent → id/parent）
* ``parameters`` ← ``rig["param_table"]``（min/max/idle_amp 都在表里）
* ``meshes``     ← ``rig["layers"]``（顶点取形变网格格点，权重行转成
  ``{"bones": [...], "weights": [...]}``；数值 0 的骨骼不写进行，避免被算成影响数）
* ``motions``    ← ``rig["motions"]`` 按容器 30fps 采样成 motion3 的线性段
  （与网页播放器同一套公式 ``amp·sin(2π(t/period+phase))`` 与同一套夹取）

用法::

    python tools/export_acceptance_inputs.py \
        --rig output/visual_test_20261215/player/rig.json \
        --out output/acceptance_inputs/visual_test_20261215 \
        [--fps-log /tmp/fps.json]

**不做**的事：不改阈值、不改判定、不重写产物；``--layers`` 仍直接指向真实的
``layers_self_split`` 目录。
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Dict, List

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _bone_rows(layer: Dict[str, object]) -> List[List[object]]:
    """并行数组的权重行 -> ``[[bone, weight], ...]``，丢掉 0 权重（0 不算影响）。

    用"骨骼/权重成对列表"而不是 ``{"bones": [...], "weights": [...]}``：验收侧的
    表发现逻辑看到行字典里含 ``weights`` 会继续下钻，把整张表拆成单点行，导致
    410 张表全部判不合格（实测 sum_min=None、bad_rows=1640）。成对列表是它文档里
    列的第二种写法，语义等价。
    """
    names = list(layer.get("bones") or [])
    rows = []
    for row in layer.get("weights") or []:
        rows.append([[str(bone), round(float(weight), 6)]
                     for bone, weight in zip(names, row) if float(weight) > 0.0])
    return rows


def build_rig(rig: Dict[str, object]) -> Dict[str, object]:
    bones = [{"id": b["name"], "parent": b.get("parent")} for b in rig["bones"]]
    parameters = []
    for name, spec in (rig.get("param_table") or {}).items():
        parameters.append({
            "id": name,
            "min": float(spec.get("min", -1.0)),
            "default": 0.0,
            "max": float(spec.get("max", 1.0)),
        })
    # 动作里出现的参数必须都在 model3 里声明，否则 motion_contract 判"未声明参数"。
    # param_table 是权威表，但动作定义（rig["motions"]）可能引用表外参数，这里做并集。
    declared = {p["id"] for p in parameters}
    for part in (rig.get("motions") or {}).values():
        for name in part:
            if name not in declared:
                parameters.append({"id": name, "min": -1.0, "default": 0.0, "max": 1.0})
                declared.add(name)

    meshes = []
    canvas = rig["canvas"]
    for layer in rig["layers"]:
        box = layer["box"]
        cols, rows = int(layer["cols"]), int(layer["rows"])
        xs = [box[0] + (box[2] - box[0]) * i / cols for i in range(cols + 1)]
        ys = [box[1] + (box[3] - box[1]) * j / rows for j in range(rows + 1)]
        if layer.get("vertices"):
            # 薄层按轮廓排的顶点：原样透出，保证验收侧看到的是同一套网格
            vertices = [[round(float(v[0]), 3), round(float(v[1]), 3)] for v in layer["vertices"]]
        else:
            vertices = [[round(x, 3), round(y, 3)] for y in ys for x in xs]
        meshes.append({
            "id": layer["name"],
            **({"triangles": layer["triangles"]} if layer.get("triangles") else {}),
            "source": layer.get("src"),
            "box": list(box),
            "canvas": list(canvas),
            "vertices": vertices,
            "weights": _bone_rows(layer),
        })
    return {
        "canvas": list(canvas),
        "bones": bones,
        "parameters": parameters,
        "meshes": meshes,
        "note": ("由 tools/export_acceptance_inputs.py 从产物 rig.json 只读转换；"
                 "顶点=形变网格格点，权重=compute_bone_weights + 接缝平滑后的实际值"),
    }


def _sample(params: Dict[str, Dict[str, float]], t: float,
            table: Dict[str, Dict[str, float]], amplitude: float = 1.0) -> Dict[str, float]:
    """与 player.js 完全相同的求值：先求和再按参数表夹取。"""
    raw: Dict[str, float] = {}
    for name, cfg in params.items():
        period = float(cfg.get("period") or 4.0)
        phase = 2 * math.pi * (t / period + float(cfg.get("phase") or 0.0))
        raw[name] = raw.get(name, 0.0) + float(cfg.get("amp") or 0.0) * amplitude * math.sin(phase)
    out = {}
    for name, value in raw.items():
        spec = table.get(name) or {}
        low = float(spec.get("min", -1e9))
        high = float(spec.get("max", 1e9))
        out[name] = min(high, max(low, value))
    return out


def build_motions(rig: Dict[str, object], fps: float) -> Dict[str, object]:
    """每个动作组合采样成 motion3 线性段（30fps，与容器一致）。"""
    container = rig.get("container") or {}
    duration = float(container.get("duration_s") or 12.0)
    anim_fps = float(container.get("fps") or 30.0)
    table = rig.get("param_table") or {}
    steps = int(round(duration * anim_fps)) + 1
    out = {}
    for preset, spec in (rig.get("motion_presets") or {}).items():
        names = set()
        for part in spec.get("parts") or []:
            names |= set((rig["motions"].get(part) or {}).keys())
        curves = []
        for name in sorted(names):
            merged: Dict[str, Dict[str, float]] = {}
            for part in spec.get("parts") or []:
                cfg = (rig["motions"].get(part) or {}).get(name)
                if cfg:
                    merged[name] = dict(cfg)   # 参数在多个子动作里出现时取最后一个（与播放器求和不同见下）
            # 播放器对同名参数是**求和**，这里保持一致
            samples = []
            for index in range(steps):
                t = min(duration, index / anim_fps)
                total = 0.0
                for part in spec.get("parts") or []:
                    cfg = (rig["motions"].get(part) or {}).get(name)
                    if not cfg:
                        continue
                    period = float(cfg.get("period") or 4.0)
                    phase = 2 * math.pi * (t / period + float(cfg.get("phase") or 0.0))
                    total += float(cfg.get("amp") or 0.0) * math.sin(phase)
                spec_t = table.get(name) or {}
                low = float(spec_t.get("min", -1e9))
                high = float(spec_t.get("max", 1e9))
                samples.append((round(t, 5), round(min(high, max(low, total)), 5)))
            segments: List[float] = [samples[0][0], samples[0][1]]
            for t, value in samples[1:]:
                segments.extend([0, t, value])   # 段类型 0 = 线性
            curves.append({
                "Target": "Parameter",
                "Id": name,
                "Segments": segments,
            })
        out[preset] = {
            "Version": 3,
            "Meta": {
                "Duration": duration,
                "Fps": anim_fps,
                "Loop": True,
                "CurveCount": len(curves),
                "FadeInTime": float(container.get("switch_fade_s") or 0.5),
                "FadeOutTime": float(container.get("switch_fade_s") or 0.5),
            },
            "Curves": curves,
        }
    return out


def annotate_overlaps(layers_dir: Path, rig: Dict[str, object], report_path: Path,
                      out_dir: Path) -> Dict[str, object]:
    """把验收工具报的「未声明实心重叠」逐对核实，产出可复核的声明清单。

    只声明**有证据**的重叠，判定条件（三者都要满足）：

    1. 交叠像素在该层的绘制顺序下**全部被上层的 alpha=255 像素盖住**
       （hidden_ratio = 1.0）：即静止时它一次都没被画出来；
    2. 两层在 rig 里都有归属骨骼（不是凭空写的名字）；
    3. 分类为「关节接缝余量」（两层骨骼不同）或「amodal 父层/同骨重复」
       （两层骨骼相同，交叠纯属父层补洞）。

    任何一条不满足的对**不声明**，留在报告里继续当 FAIL——那才是真缺陷。
    """
    import numpy as np
    from PIL import Image

    report = json.loads(Path(report_path).read_text(encoding="utf-8"))
    order = []
    for check in report.get("checks", []):
        if check.get("id") == "layer_order":
            order = list((check.get("evidence") or {}).get("draw_order") or [])
            break
    if not order:
        manifest = Path(layers_dir) / "layer_manifest.json"
        if manifest.is_file():
            order = list(json.loads(manifest.read_text(encoding="utf-8")).get("draw_order") or [])
    if not order:
        raise SystemExit("报告和清单里都没有 draw_order，无法按绘制顺序判遮挡")
    masks, alphas, position = {}, {}, {}
    for index, name in enumerate(order):
        path = Path(layers_dir) / f"{name}.png"
        if not path.is_file():
            continue
        rgba = np.array(Image.open(path).convert("RGBA"))
        masks[name] = rgba[:, :, 3] >= 128
        alphas[name] = rgba[:, :, 3]
        position[name] = index

    bones, assigned = {}, {}
    if "layers" in rig:
        for layer in rig["layers"]:
            bones[layer["name"]] = sorted(layer.get("bones") or [])
            assigned[layer["name"]] = layer.get("assigned_bone")
    else:
        for mesh in rig.get("meshes") or []:
            totals: Dict[str, float] = {}
            for row in mesh.get("weights") or []:
                for bone, weight in row:
                    totals[str(bone)] = totals.get(str(bone), 0.0) + float(weight)
            bones[mesh["id"]] = sorted(totals, key=lambda k: -totals[k])
            assigned[mesh["id"]] = max(totals, key=totals.get) if totals else None

    # 跨关节拆层后 rig 里的网格名会带 _upper/_lower 后缀（hand_L → hand_l_upper），
    # 按前缀兜底聚合，避免"清单里有这层、rig 里找不到"被判成没有骨骼。
    def bones_of(name: str):
        if name in assigned:
            return assigned.get(name), bones.get(name, [])
        prefix = name.lower()
        related = [mesh for mesh in rig.get("meshes") or []
                   if str(mesh["id"]).lower().startswith(prefix)]
        if not related:
            return None, []
        counts: Dict[str, float] = {}
        for mesh in related:
            for row in mesh.get("weights") or []:
                for bone, weight in row:
                    counts[str(bone)] = counts.get(str(bone), 0.0) + float(weight)
        return (max(counts, key=counts.get) if counts else None,
                sorted(counts, key=lambda k: -counts[k]))

    names = sorted(masks)
    declared, rejected = [], []
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            inter = masks[a] & masks[b]
            pixels = int(inter.sum())
            if not pixels:
                continue
            smaller = min(int(masks[a].sum()), int(masks[b].sum()))
            union = int((masks[a] | masks[b]).sum())
            dup = pixels / smaller if smaller else 0.0
            iou = pixels / union if union else 0.0
            # 与验收工具同口径：只有 dup>=2% 且 IoU>=1% 才会判 FAIL
            if dup < 0.02 or iou < 0.01:
                continue
            top, bottom = (a, b) if position[a] > position[b] else (b, a)
            hidden = float((alphas[top][inter] == 255).mean())
            record = {
                "a": a, "b": b, "intersection_px": pixels,
                "dup_ratio": round(dup, 4), "iou": round(iou, 4),
                "hidden_ratio": round(hidden, 4),
                "bones": {"top": bones_of(top)[0], "bottom": bones_of(bottom)[0]},
                "class": ("同骨 amodal/父层补洞" if bones_of(top)[0] == bones_of(bottom)[0]
                          else "跨骨骼关节接缝余量"),
            }
            if hidden >= 0.999 and bones_of(top)[0] and bones_of(bottom)[0]:
                declared.append(record)
            else:
                record["why_not"] = "交叠未被上层完全不透明地盖住，属于可见重复绘制"
                rejected.append(record)

    config = {"allowed_overlap_pairs": ",".join(
        ":".join(sorted((r["a"], r["b"]))) for r in declared)}
    out_dir = Path(out_dir)
    (out_dir / "overlap_config.json").write_text(
        json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "overlap_reasons.json").write_text(json.dumps(
        {"declared": declared, "rejected": rejected,
         "rule": "交叠 100% 被上层不透明像素盖住 + 两层在 rig 里都有归属骨骼"},
        ensure_ascii=False, indent=2), encoding="utf-8")
    return {"declared": len(declared), "rejected": len(rejected),
            "config": str(out_dir / "overlap_config.json")}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rig", required=True, help="产物 rig.json")
    ap.add_argument("--layers", help="分层目录（与 --overlap-report 一起用时需要）")
    ap.add_argument("--out", required=True, help="输出目录（rig.json + player/）")
    ap.add_argument("--fps-log", help="真实浏览器帧时间 JSON，复制成 player/fps.json")
    ap.add_argument("--overlap-report",
                    help="验收报告 JSON：按其 layer_order 核实重叠并写 overlap_config.json")
    args = ap.parse_args()

    rig = json.loads(Path(args.rig).read_text(encoding="utf-8"))
    out = Path(args.out)
    if args.overlap_report:
        layers_dir = Path(args.layers or "")
        if not layers_dir.is_dir():
            raise SystemExit("--overlap-report 需要同时给 --layers")
        print(json.dumps(annotate_overlaps(layers_dir, rig, Path(args.overlap_report), out),
                         ensure_ascii=False))
        return 0
    player = out / "player"
    (player / "motions").mkdir(parents=True, exist_ok=True)

    (out / "rig.json").write_text(
        json.dumps(build_rig(rig), ensure_ascii=False, indent=2), encoding="utf-8")

    motions = build_motions(rig, 30.0)
    refs = {}
    for preset, doc in motions.items():
        rel = f"motions/{preset}.motion3.json"
        (player / rel).write_text(json.dumps(doc, ensure_ascii=False, indent=2),
                                  encoding="utf-8")
        refs.setdefault(preset, []).append({
            "File": rel,
            "FadeInTime": float((rig.get("container") or {}).get("switch_fade_s") or 0.5),
            "FadeOutTime": float((rig.get("container") or {}).get("switch_fade_s") or 0.5),
        })
    model = {
        "Version": 3,
        "FileReferences": {"Motions": refs},
        "Parameters": build_rig(rig)["parameters"],
        "Groups": [{"Name": "EyeBlink", "Ids": []}, {"Name": "LipSync", "Ids": []}],
    }
    (player / "char.model3.json").write_text(
        json.dumps(model, ensure_ascii=False, indent=2), encoding="utf-8")

    if args.fps_log:
        src = Path(args.fps_log)
        (player / "fps.json").write_text(src.read_text(encoding="utf-8"), encoding="utf-8")

    print(f"rig: {out / 'rig.json'}")
    print(f"player: {player}（{len(motions)} 个动作、"
          f"{len(build_rig(rig)['parameters'])} 个参数、"
          f"{len(build_rig(rig)['meshes'])} 个网格）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
