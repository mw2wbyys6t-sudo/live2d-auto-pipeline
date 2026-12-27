"""K-means 大图内存回归：分块 predict 不改变标签，且不整幅转 float64。"""

import numpy as np
import pytest
from PIL import Image

from core.segment_engine import kmeans as kmeans_module
from core.segment_engine.kmeans import KMeansLayerer


def _reference_labels(pixels: np.ndarray, k: int) -> np.ndarray:
    """旧实现：全量 float64 一次 predict。"""
    indices = np.linspace(0, len(pixels) - 1, 100_000).astype(np.int64)
    sample = np.asarray(pixels[indices], dtype=np.float64)
    model = kmeans_module.SKLearnKMeans(
        n_clusters=k, random_state=42, n_init=10, max_iter=100)
    model.fit(sample)
    return model.predict(np.asarray(pixels, dtype=np.float64)).astype(np.int32)


def test_chunked_prediction_matches_full_prediction():
    rng = np.random.default_rng(21)
    pixels = rng.integers(0, 256, size=(300_000, 3), dtype=np.uint8)
    got = KMeansLayerer()._sklearn_kmeans(pixels, 8)
    expected = _reference_labels(pixels, 8)
    assert np.array_equal(got, expected)


def test_prediction_is_chunked(monkeypatch):
    calls = []
    real = kmeans_module.SKLearnKMeans

    class Recording(real):
        def predict(self, X):
            calls.append(len(X))
            return super().predict(X)

    monkeypatch.setattr(kmeans_module, "SKLearnKMeans", Recording)
    rng = np.random.default_rng(8)
    pixels = rng.integers(0, 256, size=(700_000, 3), dtype=np.uint8)
    layerer = KMeansLayerer()
    layerer._sklearn_kmeans(pixels, 6)

    assert len(calls) >= 3
    assert max(calls) <= layerer.PREDICT_CHUNK
    assert sum(calls) == len(pixels)


def test_layer_writes_pngs_from_uint8_pixels(tmp_path):
    arr = np.zeros((96, 64, 4), dtype=np.uint8)
    arr[:48, :, :3] = (220, 40, 40)
    arr[48:, :, :3] = (40, 80, 220)
    arr[44:52, :, :3] = (110, 150, 60)
    arr[..., 3] = 255
    image = Image.fromarray(arr, "RGBA")

    result = KMeansLayerer(k_clusters=2).layer(image, output_dir=str(tmp_path))
    assert result["layer_count"] >= 2
    for layer in result["layers"]:
        assert layer["pixel_count"] > 0
        assert (tmp_path / f"layer_{layer['index']:03d}.png").is_file()


def test_layer_survives_missing_sklearn(monkeypatch, tmp_path):
    monkeypatch.setattr(kmeans_module, "HAS_SKLEARN", False)
    arr = np.zeros((48, 48, 4), dtype=np.uint8)
    arr[:, :, :3] = (10, 200, 90)
    arr[..., 3] = 255
    result = KMeansLayerer(k_clusters=4).layer(
        Image.fromarray(arr, "RGBA"), output_dir=str(tmp_path))
    assert result["layer_count"] >= 1
