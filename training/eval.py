"""评估训练结果。

两套指标：
- per-class IoU：纯模型质量，用于挑 checkpoint。
- 项目的分层质量门禁：直接调 ``core.segment_engine.layer_quality.score_masks``，
  回答「这个模型产出的分层，管线认不认」。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Dict, List

import numpy as np
import torch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.segment_engine.layer_quality import REQUIRED_PARTS, score_masks
from training.dataset import LayeringDataset
from training.labels import (BACKGROUND, INDEX_TO_LABEL, LABEL_TO_INDEX,
                             NUM_CLASSES, label_map_to_rgb)
from training.model import build_model

#: ``score_masks`` 无论如何都会跑的检查（与剪影、关节无关）。
BASE_CHECKS = ("required_parts", "pairwise_overlap",
               "fragmentation", "vertical_order", "duplicate_layers")
#: 只有拿到角色剪影才会跑的检查。
FOREGROUND_CHECKS = ("silhouette_leak", "unexplained_foreground")
#: 评估集没有分层清单，关节像素证据无从谈起——如实标成未参与，而不是当成通过。
SKIPPED_CHECKS = {
    "joint_overlap_evidence": "评估集没有 layer_manifest.json，关节证据不参与",
    "features_in_face": (
        "训练输出是每像素单类别的标签图：五官像素必然从 face 掩码里被挖掉，"
        "而该检查假设 face 层盖住五官（分层 PNG 才有重叠）。结构性不适用，"
        "因此排除并如实标注，不计入通过率"
    ),
}


def load_checkpoint(path) -> dict:
    try:
        return torch.load(path, map_location="cpu", weights_only=False)
    except TypeError:
        return torch.load(path, map_location="cpu")


def masks_from_label_map(label_map: np.ndarray) -> dict:
    masks = {}
    for index in range(1, NUM_CLASSES):
        mask = label_map == index
        if mask.any():
            masks[INDEX_TO_LABEL[index]] = mask
    return masks


def foreground_from_truth(truth: np.ndarray) -> np.ndarray:
    """真值标签图里非背景的像素就是角色剪影。

    评估集没有 alpha 通道，但标签图的背景类已经给出了真实轮廓；把它传给
    ``score_masks``，轮廓泄漏与未解释前景两项检查才会真的参与门禁——否则
    ``gate_pass_rate`` 只覆盖一半判据，读起来却像完整门禁。
    """
    return truth != LABEL_TO_INDEX[BACKGROUND]


def gate_report(prediction: np.ndarray, truth: np.ndarray) -> Dict[str, object]:
    """对一张预测跑分层质量门禁，并说明哪些检查真的参与了。

    ``features_in_face`` 会被剔除：标签图无法表达「face 层盖住五官」，让它参与
    只会让每张样本都必然报缺陷，通过率恒为 0。剔除理由写进 ``checks_skipped``。
    """
    result = score_masks(masks_from_label_map(prediction), REQUIRED_PARTS,
                         foreground_from_truth(truth))
    defects = dict(result.get("defects") or {})
    defects.pop("features_in_face", None)
    return {
        "defects": defects,
        "defect_count": sum(len(v) for v in defects.values()),
        "explained_fraction": result.get("explained_fraction"),
        "checks_active": BASE_CHECKS + FOREGROUND_CHECKS,
        "checks_skipped": dict(SKIPPED_CHECKS),
    }


@torch.no_grad()
def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--checkpoint", required=True)
    parser.add_argument("--data", required=True)
    parser.add_argument("--size", type=int, default=None)
    parser.add_argument("--device", default="auto")
    parser.add_argument("--limit", type=int, default=0, help="只评估前 N 张，0 表示全部")
    parser.add_argument("--dump", default=None, help="把每张图的预测彩色图存到这个目录")
    parser.add_argument("--json", default=None)
    args = parser.parse_args()

    device = args.device
    if device == "auto":
        device = "cuda" if torch.cuda.is_available() else "cpu"

    checkpoint = load_checkpoint(args.checkpoint)
    model = build_model(
        num_classes=int(checkpoint.get("num_classes", NUM_CLASSES)),
        base=int(checkpoint.get("base", 32)),
    )
    model.load_state_dict(checkpoint["model"])
    model.eval().to(device)

    size = int(args.size or checkpoint.get("size", 512))
    dataset = LayeringDataset(args.data, size=size, augment=False)
    limit = len(dataset) if args.limit <= 0 else min(args.limit, len(dataset))

    intersection = np.zeros(NUM_CLASSES, dtype=np.float64)
    union = np.zeros(NUM_CLASSES, dtype=np.float64)
    passed = 0
    defect_log = []
    explained: List[float] = []
    checks_active: List[str] = []
    dump_dir = Path(args.dump) if args.dump else None
    if dump_dir:
        dump_dir.mkdir(parents=True, exist_ok=True)

    for index in range(limit):
        image, target = dataset[index]
        prediction = model(image.unsqueeze(0).to(device)).argmax(dim=1)[0].cpu().numpy()
        truth = target.numpy()

        for class_index in range(NUM_CLASSES):
            predicted = prediction == class_index
            expected = truth == class_index
            intersection[class_index] += np.logical_and(predicted, expected).sum()
            union[class_index] += np.logical_or(predicted, expected).sum()

        gate = gate_report(prediction, truth)
        checks_active = list(gate["checks_active"])
        if gate["explained_fraction"] is not None:
            explained.append(float(gate["explained_fraction"]))
        if not gate["defects"]:
            passed += 1
        else:
            defect_log.append({
                "sample": dataset.pairs[index][0].name,
                "defects": gate["defects"],
            })

        if dump_dir:
            from PIL import Image

            name = dataset.pairs[index][0].stem
            Image.fromarray(label_map_to_rgb(prediction)).save(dump_dir / f"{name}.png")

    present = union > 0
    per_class = {
        INDEX_TO_LABEL[i]: round(float(intersection[i] / union[i]), 4)
        for i in range(NUM_CLASSES)
        if present[i]
    }
    overall = float((intersection[present] / union[present]).mean()) if present.any() else 0.0

    report = {
        "samples": limit,
        "miou": round(overall, 4),
        "per_class_iou": per_class,
        "gate_passed": passed,
        "gate_pass_rate": round(passed / limit, 4) if limit else 0.0,
        "gate_checks_active": checks_active,
        "gate_checks_skipped": dict(SKIPPED_CHECKS),
        "explained_fraction_mean": (
            round(float(np.mean(explained)), 4) if explained else None
        ),
        "defects": defect_log[:50],
    }

    print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.json:
        Path(args.json).write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
