"""分层后端降级路径回归：OOM 有界重试、异常不再静默、降级原因可回读。"""

import numpy as np
import pytest
from PIL import Image

from core.segment_engine import isnet_onnx
from core.segment_engine.semantic import SemanticSegmenter


def _image(size=(64, 48)) -> Image.Image:
    arr = np.zeros((size[1], size[0], 4), dtype=np.uint8)
    arr[..., :3] = (230, 180, 150)
    arr[..., 3] = 255
    return Image.fromarray(arr, "RGBA")


def _mask_dict(height, width):
    mask = np.zeros((height, width), dtype=bool)
    mask[: height // 2] = True
    return [{"segmentation": mask, "label": "foreground"}]


def test_oom_retry_downscales_and_upscales_masks():
    seg = SemanticSegmenter(model_type="isnet")
    calls = []

    def runner(image):
        calls.append(image.size)
        if image.size == (64, 48):
            raise MemoryError("simulated")
        return _mask_dict(image.height, image.width)

    masks = seg._run_backend_with_oom_retry(runner, _image())
    assert calls == [(64, 48), (32, 24)]
    assert masks[0]["segmentation"].shape == (48, 64)
    assert masks[0]["segmentation"].sum() > 0
    assert seg._last_degradation["kind"] == "oom_retry"
    assert seg._last_degradation["scale"] == 0.5


def test_oom_retry_exhausted_raises_instead_of_silent_fallback():
    seg = SemanticSegmenter(model_type="isnet")

    def runner(image):
        raise MemoryError("always")

    with pytest.raises(MemoryError):
        seg._run_backend_with_oom_retry(runner, _image())
    assert seg._last_degradation["kind"] == "oom"


def test_backend_oom_is_not_swallowed_by_segment(monkeypatch):
    seg = SemanticSegmenter(model_type="isnet")
    monkeypatch.setattr(seg, "_segment_isnet",
                        lambda image: (_ for _ in ()).throw(MemoryError("oom")))
    with pytest.raises(MemoryError):
        seg.segment(_image())
    assert seg._last_degradation["kind"] == "oom"


def test_predict_failure_is_recorded_not_silent():
    seg = SemanticSegmenter(model_type="isnet")

    class FailingModel:
        session = None

        def predict(self, image):
            raise RuntimeError("ort session died")

    seg._model = FailingModel()
    seg._model_loaded = True
    assert seg._segment_isnet(_image()) == []
    assert seg._last_degradation["kind"] == "backend_error"
    assert "ort session died" in seg._last_degradation["detail"]


def test_missing_model_is_labelled(monkeypatch):
    seg = SemanticSegmenter(model_type="isnet")
    monkeypatch.setattr(isnet_onnx, "find_model", lambda *a, **k: None)
    assert seg._segment_isnet(_image()) == []
    assert seg._last_degradation["kind"] == "model_unavailable"


def test_corrupt_weight_reports_load_failure_not_missing(monkeypatch, tmp_path):
    """权重存在但加载失败，不能报成"未找到权重"（排查方向完全不同）。"""
    bad = tmp_path / "isnet-anime.onnx"
    bad.write_bytes(b"not an onnx model" * 64)
    seg = SemanticSegmenter(model_type="isnet")
    monkeypatch.setattr(isnet_onnx, "find_model", lambda *a, **k: bad)

    class Broken:
        def __init__(self, *args, **kwargs):
            raise RuntimeError("INVALID_PROTOBUF: Protobuf parsing failed")

    monkeypatch.setattr(isnet_onnx, "OnnxForegroundModel", Broken)
    assert seg._segment_isnet(_image()) == []
    detail = seg._last_degradation["detail"]
    assert "加载失败" in detail
    assert "INVALID_PROTOBUF" in detail


def test_generic_backend_error_falls_back_with_reason(monkeypatch):
    seg = SemanticSegmenter(model_type="isnet")

    def boom(image):
        raise RuntimeError("backend exploded")

    monkeypatch.setattr(seg, "_segment_isnet", boom)
    masks = seg.segment(_image())
    assert isinstance(masks, dict)
    assert seg._last_was_fallback is True
    assert seg._last_degradation["kind"] == "backend_error"
    assert "backend exploded" in seg._last_degradation["detail"]


def test_layer_result_exposes_degradation(monkeypatch, tmp_path):
    seg = SemanticSegmenter(model_type="isnet")
    seg._last_degradation = {
        "kind": "backend_error", "backend": "isnet", "detail": "test"}
    monkeypatch.setattr(seg, "segment", lambda image: {})
    result = seg.layer(_image(), output_dir=str(tmp_path))
    assert result["degradation"]["kind"] == "backend_error"
