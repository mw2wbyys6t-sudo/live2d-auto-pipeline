"""Pause, cancel and resume at real artifact boundaries."""
from concurrent.futures import ThreadPoolExecutor
import json
import time

import pytest

from scripts.studio_build_deploy import _checkpoint


def test_stop_keeps_last_completed_layer_path(tmp_path):
    layers = tmp_path / "layers"
    layers.mkdir()
    (tmp_path / "control.json").write_text('"cancel"', encoding="utf8")
    with pytest.raises(InterruptedError):
        _checkpoint(tmp_path, 3, "seams", layers)
    checkpoint = json.loads((tmp_path / "checkpoint.json").read_text(encoding="utf8"))
    assert checkpoint["layers"] == str(layers.resolve())
    with pytest.raises(InterruptedError):
        _checkpoint(tmp_path, 2, "before segmentation", layers)
    assert json.loads((tmp_path / "checkpoint.json").read_text(encoding="utf8"))["layers"] is None


def test_pause_waits_until_resume(tmp_path, capsys):
    control = tmp_path / "control.json"
    control.write_text('"pause"', encoding="utf8")
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(_checkpoint, tmp_path, 1, "check")
        try:
            for _ in range(120):
                if (tmp_path / "checkpoint.json").exists():
                    break
                time.sleep(0.02)
            time.sleep(0.22)
            assert (tmp_path / "checkpoint.json").is_file() and not future.done()
        finally:
            control.unlink()
        future.result(timeout=5)
    events = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert len(events) == 2
    assert events[-1]["step"] == 1 and events[-1]["label"] == "check"
