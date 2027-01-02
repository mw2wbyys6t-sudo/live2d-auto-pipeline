"""Conservative hidden-clothing support from visible material on opposed sides."""
from __future__ import annotations

import numpy as np


def supported_garment_fill(visible: np.ndarray, proposed: np.ndarray, alpha: np.ndarray):
    """Keep only inferred material connected to original garment pixels."""
    import cv2

    visible = np.asarray(visible, dtype=bool)
    proposed = np.asarray(proposed, dtype=bool)
    if visible.ndim != 2 or proposed.shape != visible.shape or alpha.shape != visible.shape:
        raise ValueError("Garment support masks must share the source canvas")
    # Use the same silhouette as the exported layers. Barely transparent pixels
    # would otherwise form temporary bridges, removed by the spill pass.
    silhouette = alpha > 8
    seeds = visible & silhouette
    candidate = proposed & ~visible & silhouette
    if not candidate.any() or not seeds.any():
        return np.zeros_like(visible)
    count, labels = cv2.connectedComponents((seeds | candidate).astype(np.uint8), connectivity=8)
    anchored = np.zeros(count, dtype=bool)
    anchored[labels[seeds]] = True
    return candidate & anchored[labels]


def crossing_limb_fill(visible: np.ndarray, limbs: np.ndarray, alpha: np.ndarray):
    visible = np.asarray(visible, dtype=bool)
    limbs = np.asarray(limbs, dtype=bool)
    if visible.ndim != 2 or limbs.shape != visible.shape or alpha.shape != visible.shape:
        raise ValueError("Garment support masks must share the source canvas")
    empty = np.zeros_like(visible)
    proof = {"basis": "opposed_visible_garment", "inferred_pixels": 0,
             "review_required": False}
    ys, xs = np.nonzero(visible)
    if len(xs) < 64 or not limbs.any():
        return empty, proof
    # A sleeve crossing a garment can connect its occlusion to the exterior.
    # Flood-filled enclosed holes alone cannot recover this hidden material.
    # Require actual garment samples on both sides along at least one axis.
    height, width = visible.shape
    rows = np.arange(height, dtype=np.int32)[:, None]
    cols = np.arange(width, dtype=np.int32)[None, :]
    above = np.maximum.accumulate(np.where(visible, rows, -1), axis=0)
    below = np.minimum.accumulate(np.where(visible, rows, height)[::-1], axis=0)[::-1]
    left = np.maximum.accumulate(np.where(visible, cols, -1), axis=1)
    right = np.minimum.accumulate(np.where(visible, cols, width)[:, ::-1], axis=1)[:, ::-1]
    max_y = max(8, round(.40 * (int(np.ptp(ys)) + 1)))
    max_x = max(8, round(.40 * (int(np.ptp(xs)) + 1)))
    vertical = (above >= 0) & (below < height) & ((below - above) <= max_y)
    horizontal = (left >= 0) & (right < width) & ((right - left) <= max_x)
    fill = limbs & ~visible & (alpha >= 200) & (vertical | horizontal)
    proof.update(inferred_pixels=int(fill.sum()), review_required=bool(fill.any()),
                 max_vertical_gap=max_y, max_horizontal_gap=max_x,
                 vertical_supported_pixels=int((fill & vertical).sum()),
                 horizontal_supported_pixels=int((fill & horizontal).sum()))
    return fill, proof
