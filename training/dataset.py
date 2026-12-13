"""数据集读取：``images/<name>.png`` 配 ``masks/<name>.png``。

标注约定：mask 是单通道 PNG（L 模式），像素值就是 ``training.labels.LABELS``
里的类别索引。用 ``label_map_to_rgb`` 可以把它转成可视化彩色图，方便人工修。
"""

from __future__ import annotations

from pathlib import Path
from typing import List, Optional, Tuple

import numpy as np
import torch
from PIL import Image
from torch.utils.data import Dataset

from training.labels import MIRROR_INDEX, NUM_CLASSES

IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp")


def mirror_sample(image_array: np.ndarray,
                  mask_array: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    """水平翻转一份样本，并同步交换左右类别标签。

    只翻空间不换标签会把 ``eyes_left`` 标到右眼上，模型学到的左右关系整体反掉；
    标签交换走 :data:`training.labels.MIRROR_INDEX`，成对关系由后缀推导。
    """
    flipped_image = np.ascontiguousarray(image_array[:, ::-1])
    flipped_mask = MIRROR_INDEX[np.ascontiguousarray(mask_array[:, ::-1])]
    return flipped_image, flipped_mask


def paired_files(root: Path) -> List[Tuple[Path, Path]]:
    root = Path(root)
    images_dir = root / "images"
    masks_dir = root / "masks"
    if not images_dir.is_dir():
        return []

    pairs: List[Tuple[Path, Path]] = []
    for image_path in sorted(images_dir.iterdir()):
        if image_path.suffix.lower() not in IMAGE_SUFFIXES:
            continue
        mask_path = masks_dir / f"{image_path.stem}.png"
        if mask_path.is_file():
            pairs.append((image_path, mask_path))
    return pairs


class LayeringDataset(Dataset):
    def __init__(self, root, size: int = 512, augment: bool = False,
                 seed: Optional[int] = None) -> None:
        self.root = Path(root)
        self.size = int(size)
        self.augment = augment
        # 给定种子时增强决策走独立 Generator，训练可复现；不给则沿用全局随机数。
        self._rng = np.random.default_rng(seed) if seed is not None else None
        self.pairs = paired_files(self.root)
        if not self.pairs:
            raise FileNotFoundError(
                f"{self.root} 下没有找到 images/ 与 masks/ 的同名配对样本"
            )

    def _flip(self) -> bool:
        if self._rng is not None:
            return bool(self._rng.random() < 0.5)
        return bool(np.random.rand() < 0.5)

    def __len__(self) -> int:
        return len(self.pairs)

    def __getitem__(self, index: int) -> Tuple[torch.Tensor, torch.Tensor]:
        image_path, mask_path = self.pairs[index]

        image = Image.open(image_path).convert("RGB").resize(
            (self.size, self.size), Image.BILINEAR
        )
        mask = Image.open(mask_path).convert("L")
        invalid = np.unique(np.asarray(mask)[np.asarray(mask) >= NUM_CLASSES])
        if invalid.size:
            raise ValueError(f"mask {mask_path} 包含非法类别：{invalid.tolist()}")
        mask = mask.resize((self.size, self.size), Image.NEAREST)

        image_array = np.asarray(image, dtype=np.float32) / 255.0
        mask_array = np.asarray(mask, dtype=np.int64)

        if self.augment and self._flip():
            image_array, mask_array = mirror_sample(image_array, mask_array)

        tensor = torch.from_numpy(np.ascontiguousarray(image_array.transpose(2, 0, 1)))
        target = torch.from_numpy(np.ascontiguousarray(mask_array))
        return tensor, target
