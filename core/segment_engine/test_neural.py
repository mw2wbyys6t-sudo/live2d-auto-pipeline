import os

import numpy as np

from core.segment_engine import neural
from core.segment_engine.composer import LayerComposer


def test_model_searches_desktop_path_list(monkeypatch, tmp_path):
    weights = tmp_path / "models with spaces"
    weights.mkdir()
    (weights / "schp.onnx").touch()
    monkeypatch.setenv("LIVE2D_MODELS_DIR", os.pathsep.join(
        [str(tmp_path / "missing"), str(weights), str(weights / "rembg")]))
    monkeypatch.setattr(neural, "session", lambda path: path)
    assert neural.model("schp") == (weights / "schp.onnx").resolve()
    assert neural.model("lama") is None


def test_lama_blending_never_overwrites_visible_pixels(monkeypatch):
    class Net:
        def run(self, _, inputs):
            assert inputs["image"].shape == (1, 3, 512, 512)
            assert inputs["mask"].max() == 1
            return [np.full_like(inputs["image"], 192)]
    monkeypatch.setattr(neural, "model", lambda name: Net())
    base = np.full((50, 80, 3), 50, np.uint8)
    hole = np.zeros(base.shape[:2], bool)
    hole[:14, 20:40] = True
    out = neural.generate(base, ~hole, hole, base)
    assert np.array_equal(out[~hole], base[~hole])
    assert out[6, 32, 0] == 192


def test_lama_retains_thin_mask_when_downscaling(monkeypatch):
    class Net:
        def run(self, _, inputs):
            assert inputs['mask'].sum() > 0
            return [np.full_like(inputs['image'], 192)]
    monkeypatch.setattr(neural, 'model', lambda name: Net())
    base = np.full((1200, 1200, 3), 50, np.uint8)
    hole = np.zeros(base.shape[:2], bool)
    hole[25:45, 501] = True
    out = neural.generate(base, ~hole, hole, base)
    assert out is not None
    assert np.array_equal(out[~hole], base[~hole])


def test_cheek_fade_has_a_visible_runtime_footprint():
    """The cheek fade must remain visible to the official pixel probe."""
    alpha = LayerComposer._radial_alpha(
        1024,
        1024,
        512,
        512,
        48 * LayerComposer.CHEEK_RADIUS_X,
        48 * LayerComposer.CHEEK_RADIUS_Y,
        LayerComposer.CHEEK_ALPHA,
    )
    assert int((alpha > 8).sum()) >= 900
    assert float(alpha.max()) == LayerComposer.CHEEK_ALPHA
