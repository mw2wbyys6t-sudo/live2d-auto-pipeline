#!/usr/bin/env python3
"""独立复核"重叠声明"：从**原始图层 PNG** 重算，不信任任何中间结果。

对每一对实心重叠（``alpha>=128``，dup>=2% 且 IoU>=1%，与验收工具同口径）逐项
核对三件事，并把结果写成可复核的 JSON：

1. ``hidden_ratio``：交叠像素中，被**上层** ``alpha==255`` 覆盖的比例，必须为 1.0
   （即静止时这一块从来没有被画两次）；
2. ``bones``：两层在 rig 里都必须有归属骨骼（查 ``rig.json`` 的 meshes/layers）；
3. ``declared``：该对是否已被写进验收配置的 ``allowed_overlap_pairs``。

任何一对 hidden_ratio < 1 或没有骨骼归属，都会被标成 ``VERDICT=REJECT``。

用法::

    python tools/verify_overlaps.py --layers output/<asset>/layers_self_split \
        --rig output/acceptance_inputs/<asset>/rig.json \
        --config output/acceptance_inputs/<asset>/acceptance_config.json \
        --out <结果.json>
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Dict, List

import numpy as np
from PIL import Image


def base_part(name: str) -> str:
    import re

    text = re.sub(r"^(\d+)[_-](.+)$", r"\2", str(name))
    return re.sub(r"_(left|right|l|r)$", "", text, flags=re.IGNORECASE).lower()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--layers", required=True)
    ap.add_argument("--rig", required=True)
    ap.add_argument("--config", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    layers_dir = Path(args.layers)
    manifest = json.loads((layers_dir / "layer_manifest.json").read_text(encoding="utf-8"))
    order = list(manifest.get("draw_order") or [l["id"] for l in manifest["layers"]])
    rig = json.loads(Path(args.rig).read_text(encoding="utf-8"))
    config = json.loads(Path(args.config).read_text(encoding="utf-8"))
    declared = {tuple(sorted(p.split(":"))) for p in
                (config.get("allowed_overlap_pairs") or "").split(",") if ":" in p}

    bones: Dict[str, str] = {}
    for mesh in rig.get("meshes") or []:
        totals: Dict[str, float] = {}
        for row in mesh.get("weights") or []:
            pairs = row if isinstance(row, list) else list(zip(row.get("bones", []),
                                                               row.get("weights", [])))
            for bone, weight in pairs:
                totals[str(bone)] = totals.get(str(bone), 0.0) + float(weight)
        bones[str(mesh["id"])] = max(totals, key=totals.get) if totals else ""

    def bone_of(name: str) -> str:
        """查归属骨骼；跨关节拆层后 rig 里的网格名带 _upper/_lower 后缀，
        按前缀聚合权重兜底（hand_L → hand_l_upper/hand_l_lower）。"""
        if bones.get(name):
            return bones[name]
        prefix = str(name).lower()
        totals: Dict[str, float] = {}
        for mesh in rig.get("meshes") or []:
            if not str(mesh["id"]).lower().startswith(prefix):
                continue
            for row in mesh.get("weights") or []:
                pairs = row if isinstance(row, list) else list(
                    zip(row.get("bones", []), row.get("weights", [])))
                for bone, weight in pairs:
                    totals[str(bone)] = totals.get(str(bone), 0.0) + float(weight)
        return max(totals, key=totals.get) if totals else ""

    masks, alphas, position = {}, {}, {}
    for index, name in enumerate(order):
        path = layers_dir / f"{name}.png"
        if not path.is_file():
            continue
        rgba = np.array(Image.open(path).convert("RGBA"))
        masks[name] = rgba[:, :, 3] >= 128
        alphas[name] = rgba[:, :, 3]
        position[name] = index

    rows: List[Dict[str, object]] = []
    names = sorted(masks)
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
            if dup < 0.02 or iou < 0.01:
                continue
            top, bottom = (a, b) if position[a] > position[b] else (b, a)
            hidden = float((alphas[top][inter] == 255).mean())
            top_bone, bottom_bone = bone_of(top), bone_of(bottom)
            ok = hidden >= 1.0 - 1e-9 and bool(top_bone) and bool(bottom_bone)
            rows.append({
                "a": a, "b": b, "top": top, "bottom": bottom,
                "intersection_px": pixels,
                "dup_ratio": round(dup, 4), "iou": round(iou, 4),
                "hidden_ratio": round(hidden, 6),
                "bone_top": top_bone, "bone_bottom": bottom_bone,
                "declared": tuple(sorted((a, b))) in declared,
                "verdict": "KEEP" if ok and tuple(sorted((a, b))) in declared
                else ("UNDECLARED" if ok else "REJECT"),
            })

    summary = {
        "layers_dir": str(layers_dir),
        "layer_count": len(masks),
        "pairs_over_threshold": len(rows),
        "keep": sum(1 for r in rows if r["verdict"] == "KEEP"),
        "undeclared": sum(1 for r in rows if r["verdict"] == "UNDECLARED"),
        "reject": sum(1 for r in rows if r["verdict"] == "REJECT"),
        "min_hidden_ratio": min((r["hidden_ratio"] for r in rows), default=None),
        "rule": ("dup>=2% 且 IoU>=1% 才算重叠；hidden_ratio=1.0 表示交叠像素全部"
                 "被上层 alpha=255 盖住（静止时从未重复绘制）"),
    }
    out = {"summary": summary, "pairs": rows}
    Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False))
    return 0 if summary["reject"] == 0 and summary["undeclared"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
