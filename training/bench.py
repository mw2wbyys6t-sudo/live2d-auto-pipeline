"""可控难度基准：同一批种子在 T0~T3 上跑模型，按可见性算指标。

回答的问题是「哪种输入退化最伤哪一环」，而不是「这个模型能不能上线」——
后者由分层质量门禁负责（见 ``core.segment_engine.layer_quality``）。
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence

import numpy as np

from training.degrade import TIER_NAMES, degrade, visible_metrics
from training.labels import NUM_CLASSES
from training.synth import make_sample


def summarize(rows: Sequence[Dict[str, float]]) -> Dict[str, float]:
    """把逐样本指标聚合成一档的均值（空输入返回 0）。"""
    if not rows:
        return {"samples": 0, "miou": 0.0, "acc": 0.0}
    return {
        "samples": len(rows),
        "miou": round(float(np.mean([row["miou"] for row in rows])), 4),
        "acc": round(float(np.mean([row["acc"] for row in rows])), 4),
    }


def _tensor_from_image(image: np.ndarray, size: int):
    """与 :class:`training.dataset.LayeringDataset` 一致的预处理。"""
    import torch
    from PIL import Image

    resized = Image.fromarray(image).convert("RGB").resize((size, size), Image.BILINEAR)
    array = np.asarray(resized, dtype=np.float32) / 255.0
    return torch.from_numpy(np.ascontiguousarray(array.transpose(2, 0, 1)))


def evaluate_tiers(checkpoint, seeds: Iterable[int], size: int,
                   tiers: Sequence[int] = (0, 1, 2, 3),
                   device: str = "cpu") -> Dict[str, object]:
    """加载权重并在各难度档上评测，返回可直接写盘的报告。"""
    import torch

    from training.eval import load_checkpoint
    from training.model import build_model

    state = load_checkpoint(checkpoint)
    model = build_model(
        num_classes=int(state.get("num_classes", NUM_CLASSES)),
        base=int(state.get("base", 32)),
    )
    model.load_state_dict(state["model"])
    model.eval().to(device)

    report: Dict[str, object] = {"size": size, "tiers": {}}
    with torch.no_grad():
        for tier in tiers:
            rows: List[Dict[str, float]] = []
            occluded = 0
            for seed in seeds:
                sample = degrade(make_sample(seed, size), tier, seed)
                logits = model(_tensor_from_image(sample.image, size)
                               .unsqueeze(0).to(device))
                prediction = logits.argmax(dim=1)[0].cpu().numpy()
                miou, accuracy = visible_metrics(prediction, sample)
                rows.append({"miou": miou, "acc": accuracy})
                occluded += int((~sample.visible).sum())
            summary = summarize(rows)
            summary["occluded_pixels"] = occluded
            report["tiers"][str(tier)] = {
                "name": TIER_NAMES.get(tier, str(tier)),
                **summary,
            }
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="可控难度基准")
    parser.add_argument("--checkpoint", required=True)
    parser.add_argument("--count", type=int, default=8, help="每档样本数")
    parser.add_argument("--seed", type=int, default=1000)
    parser.add_argument("--size", type=int, default=None)
    parser.add_argument("--tiers", default="0,1,2,3")
    parser.add_argument("--device", default="cpu")
    parser.add_argument("--json", default=None)
    args = parser.parse_args()

    from training.eval import load_checkpoint

    state = load_checkpoint(args.checkpoint)
    size = int(args.size or state.get("size", 512))
    tiers = tuple(int(part) for part in args.tiers.split(",") if part.strip())
    seeds = [args.seed + index for index in range(args.count)]

    report = evaluate_tiers(args.checkpoint, seeds, size, tiers, args.device)
    report["checkpoint"] = str(args.checkpoint)
    report["seeds"] = seeds

    text = json.dumps(report, ensure_ascii=False, indent=2)
    print(text)
    if args.json:
        Path(args.json).write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
