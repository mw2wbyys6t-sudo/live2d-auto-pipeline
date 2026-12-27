"""Fast contract tests use an injected pipeline and never download weights."""
import json
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image

from core.segment_engine import sd15_inpaint as engine


def fake_pipeline(monkeypatch, *, flags=None):
    calls = []
    def run(**kwargs):
        calls.append(kwargs)
        return SimpleNamespace(images=[Image.new("RGB", (512, 512), (13, 27, 49))],
                               nsfw_content_detected=[False] if flags is None else flags)
    torch = SimpleNamespace(Generator=lambda **_: SimpleNamespace(manual_seed=lambda seed: seed),
                            OutOfMemoryError=MemoryError)
    monkeypatch.setattr(engine, "_load_pipeline", lambda: (run, "cpu", torch))
    return calls


def fixture():
    layer = np.full((80, 96, 4), [100, 150, 200, 255], dtype=np.uint8)
    mask = np.zeros(layer.shape[:2], dtype=bool)
    mask[30:45, 40:60] = True
    layer[mask] = [0, 0, 0, 0]
    return layer, mask


def test_changes_selected_pixels_only(monkeypatch):
    calls = fake_pipeline(monkeypatch)
    layer, mask = fixture()
    before = layer.copy()
    context = np.full_like(layer, [90, 140, 190, 255])
    output, info = engine.generate(layer, mask, context=context, part="hair_front", seed=42)
    assert np.array_equal(layer, before)
    assert np.array_equal(output[~mask], layer[~mask])
    assert np.all(output[mask] == [13, 27, 49, 255])
    assert info["review_required"] and info["safety_checked"] and info["context_used"]
    assert info["seed"] == 42 and info["pixels"] == 300
    assert calls[0]["image"].size == (512, 512)
    assert calls[0]["generator"] == 42


@pytest.mark.parametrize("flags", [[True], [], [False, False]])
def test_safety_failure_preserves_input(monkeypatch, flags):
    fake_pipeline(monkeypatch, flags=flags)
    layer, mask = fixture()
    before = layer.copy()
    with pytest.raises(RuntimeError, match="安全检查"):
        engine.generate(layer, mask)
    assert np.array_equal(layer, before)


@pytest.mark.parametrize("seed", [-1, True, 2147483648, 2.3])
def test_invalid_seed(seed):
    layer, mask = fixture()
    with pytest.raises(ValueError, match="随机种子"):
        engine.generate(layer, mask, seed=seed)


def test_context_shape_and_empty_mask():
    layer, mask = fixture()
    with pytest.raises(ValueError, match="上下文尺寸"):
        engine.generate(layer, mask, context=layer[:20])
    with pytest.raises(ValueError, match="选区尺寸"):
        engine.generate(layer, mask & False)


def test_crop_covers_selection():
    for x, y in ((0, 0), (799, 1199), (400, 600)):
        mask = np.zeros((1200, 800), dtype=bool)
        mask[y, x] = True
        left, top, right, bottom = engine._crop(mask)
        assert 0 <= left <= x < right <= 800
        assert 0 <= top <= y < bottom <= 1200


def test_corrupt_bundle_rejected_before_loading(tmp_path, monkeypatch):
    monkeypatch.setattr(engine, "MANIFEST", {"files": [{"file": "model.safetensors", "size": 3, "sha256": "0"*64}]})
    (tmp_path/"model.safetensors").write_bytes(b"bad")
    with pytest.raises(RuntimeError, match="SHA-256"):
        engine.verify_bundle(tmp_path)


def test_missing_bundle_and_path_escape(tmp_path, monkeypatch):
    monkeypatch.setenv("HUGGINGFACE_HUB_CACHE", str(tmp_path))
    monkeypatch.setenv("HF_HOME", str(tmp_path))
    monkeypatch.setenv("LIVE2D_MODELS_DIR", str(tmp_path))
    with pytest.raises(RuntimeError, match="尚未安装"):
        engine.model_directory()
    monkeypatch.setattr(engine, "MANIFEST", {"files": [{"file": "../escape", "size": 3, "sha256": "0"*64}]})
    with pytest.raises(RuntimeError, match="路径无效"):
        engine.verify_bundle(tmp_path)


def test_verified_installer_bundle_is_used_when_writable_cache_is_partial(tmp_path, monkeypatch):
    import hashlib
    cache, bundled = tmp_path/"cache", tmp_path/"bundled"
    for directory in (cache, bundled):
        (directory/"fixture").mkdir(parents=True)
        (directory/"fixture/model_index.json").write_bytes(b"{}")
    (bundled/"fixture/model.safetensors").write_bytes(b"verified")
    monkeypatch.setattr(engine, "MANIFEST", {"name": "fixture", "files": [
        {"file": "model_index.json", "size": 2, "sha256": hashlib.sha256(b"{}").hexdigest()},
        {"file": "model.safetensors", "size": 8, "sha256": hashlib.sha256(b"verified").hexdigest()}]})
    monkeypatch.setenv("HF_HOME", str(cache))
    monkeypatch.setenv("HUGGINGFACE_HUB_CACHE", str(cache))
    monkeypatch.setenv("LIVE2D_MODELS_DIR", str(bundled))
    assert engine.model_directory() == (bundled/"fixture").resolve()
    assert not (cache/"fixture/model.safetensors").exists()
