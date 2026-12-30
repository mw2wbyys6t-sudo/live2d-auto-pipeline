"""Windows job admission tests. No model weights, live user data or UI required."""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
import time
from types import SimpleNamespace
from uuid import uuid4

import pytest

from core.segment_engine import inference_guard as guard

windows = pytest.mark.skipif(os.name != "nt", reason="Windows desktop only")


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    # Never occupy the session's production mutex during these checks.
    monkeypatch.setattr(guard, "_MUTEX", "Local\\PygmalionStudio.Test." + uuid4().hex)


def test_unknown_and_small_commit(monkeypatch):
    monkeypatch.setattr(guard, "available_commit", lambda: None)
    guard.require_commit()
    monkeypatch.setattr(guard, "available_commit", lambda: 1 << 30)
    guard.require_commit()
    with pytest.raises(guard.InferenceUnavailable, match="原图层已保留"):
        guard.require_commit((1 << 30) + 1)


def test_sd15_reserves_fp32_weights_before_cpu_load(monkeypatch, tmp_path):
    from core import optional_runtime
    from core.segment_engine import sd15_inpaint as sd
    monkeypatch.setattr(optional_runtime, "activate", lambda _name: None)
    monkeypatch.setattr(sd, "model_directory", lambda: tmp_path)
    monkeypatch.setattr(sd, "verify_bundle", lambda folder: None)
    monkeypatch.setattr(sd, "_pipeline", None)
    monkeypatch.setitem(sys.modules, "torch", SimpleNamespace(cuda=SimpleNamespace(is_available=lambda: False)))
    monkeypatch.setitem(sys.modules, "diffusers", SimpleNamespace(
        StableDiffusionInpaintPipeline=None, DPMSolverMultistepScheduler=None))
    # General worker preflight would have succeeded. The larger, uncached
    # float32 allocation must not be attempted at this commit level.
    monkeypatch.setattr(guard, "available_commit", lambda: 2 << 30)
    with pytest.raises(guard.InferenceUnavailable, match="提交内存不足"):
        sd._load_pipeline()


@windows
def test_nested_worker_limits_and_exception_restore(monkeypatch):
    import cv2
    before = cv2.getNumThreads()
    monkeypatch.setenv("OMP_NUM_THREADS", "6")
    monkeypatch.setenv("MKL_NUM_THREADS", "1")
    monkeypatch.delenv("OPENCV_FOR_THREADS_NUM", raising=False)
    monkeypatch.setattr(guard, "available_commit", lambda: 8 << 30)
    with pytest.raises(ValueError, match="abort"):
        with guard.inference_slot(wait_seconds=0):
            with guard.inference_slot(wait_seconds=0):
                assert guard.cpu_threads(4) == 2
                assert guard.cpu_threads(0) == 2
                assert cv2.getNumThreads() <= 2
                assert os.environ["MKL_NUM_THREADS"] == "1"
                assert os.environ["OMP_NUM_THREADS"] == "2"
            assert os.environ["OMP_NUM_THREADS"] == "2"
            raise ValueError("abort")
    assert os.environ["OMP_NUM_THREADS"] == "6"
    assert "OPENCV_FOR_THREADS_NUM" not in os.environ
    assert cv2.getNumThreads() == before
    assert guard.cpu_threads(4) == 4
    assert guard.cpu_threads(0) == 0


@windows
def test_refuse_before_writing_or_decoding_and_retry(monkeypatch, tmp_path):
    from scripts import studio_segment_52 as bridge
    from core.segment_engine import local_patch, prompted, semantic
    source = tmp_path / "test.png"
    source.write_bytes(b"unchanged")
    target = tmp_path / "layers"
    target.mkdir()
    marker = target / "layers.json"
    marker.write_bytes(b"previous")
    monkeypatch.setattr(guard, "available_commit", lambda: 128 << 20)
    with pytest.raises(guard.InferenceUnavailable, match="提交内存不足"):
        bridge.run_segment_52(source, target, mode="professional")
    with pytest.raises(guard.InferenceUnavailable):
        local_patch.repair("", "", strategy="sd15")
    with pytest.raises(guard.InferenceUnavailable):
        prompted.segment("")
    with pytest.raises(guard.InferenceUnavailable):
        semantic.SemanticSegmenter(device="cpu").layer(None)
    assert source.read_bytes() == b"unchanged"
    assert marker.read_bytes() == b"previous" and list(target.iterdir()) == [marker]
    monkeypatch.setattr(guard, "available_commit", lambda: 8 << 30)
    with guard.inference_slot(wait_seconds=0):
        assert guard.cpu_threads(6) == 2


@windows
def test_other_worker_timeout_and_process_exit_release(tmp_path):
    """Hold the same kernel mutex across distinct TMP and model directories."""
    ready = tmp_path / "ready"
    child = r"""
import sys, os
from pathlib import Path
from core.segment_engine import inference_guard as g
g._MUTEX = sys.argv[1]
with g.inference_slot(wait_seconds=0):
    Path(sys.argv[2]).write_text(str(os.getpid()))
    sys.stdin.buffer.read(1)
    os._exit(23)
"""
    assert guard.available_commit() is not None
    env = dict(os.environ, TMP=str(tmp_path), TEMP=str(tmp_path), LIVE2D_DATA_DIR=str(tmp_path))
    proc = subprocess.Popen([sys.executable, "-B", "-c", child, guard._MUTEX, str(ready)],
                            cwd=Path(__file__).resolve().parents[2], env=env, stdin=subprocess.PIPE,
                            creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        deadline = time.monotonic() + 60
        while not ready.exists() and proc.poll() is None and time.monotonic() < deadline:
            time.sleep(0.05)
        assert ready.exists() and proc.poll() is None
        with pytest.raises(guard.InferenceUnavailable, match="仍在运行"):
            with guard.inference_slot(wait_seconds=0):
                pytest.fail("two image workers overlapped")
        proc.communicate(b"x", timeout=15)
        assert proc.returncode == 23
        with guard.inference_slot(wait_seconds=0):
            assert guard.cpu_threads(6) == 2
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=15)
