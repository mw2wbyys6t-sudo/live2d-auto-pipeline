"""Controlled fixtures and mocked inference only, never real-model or host validation."""
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from PIL import Image
import pytest

from tools import layering_prototype as prototype


@pytest.fixture
def scene(tmp_path):
    source = tmp_path / "source.png"
    Image.new("RGBA", (48, 40), (170, 100, 70, 255)).save(source)
    masks = tmp_path / "masks.npz"
    np.savez(masks, face=np.ones((40, 48), dtype=bool))
    return source, masks, tmp_path / "result"


def test_controlled_cli_real_artifacts_not_model_or_host(scene):
    source, masks, output = scene
    assert prototype.main(["--source", str(source), "--masks", str(masks),
                           "--output", str(output)]) == 0
    report = json.loads((output / "prototype.json").read_text())
    assert len(report["steps"]) == 5
    assert report["model_name"] is None
    assert report["scores"] is None
    assert report["segmentation_source"] == "explicit_manual_or_test_masks"
    assert report["canvas_size"] == [48, 40]
    assert Path(report["pixel_evidence"]).is_file()
    assert (output / "motion" / "motion.json").is_file()
    assert not list(output.rglob("*.psd"))
    for layer in report["parts"].values():
        with Image.open(layer["path"]) as image:
            assert image.size == (48, 40)
    with Image.open(output / "motion" / "motion.gif") as image:
        assert image.n_frames >= 1  # Identical static poses may be coalesced by GIF.
    motion = json.loads((output / "motion" / "motion.json").read_text())
    assert len(motion["poses"]) == 7


@pytest.mark.parametrize("kind", ["shape", "nan", "float", "unsafe"])
def test_invalid_explicit_masks_hard_fail_not_model_or_host(scene, kind):
    source, masks, output = scene
    array = np.ones((39, 48) if kind == "shape" else (40, 48),
                    dtype=float if kind in ("nan", "float") else bool)
    if kind == "nan":
        array[0, 0] = np.nan
    np.savez(masks, **{"../escape" if kind == "unsafe" else "face": array})
    with pytest.raises(ValueError):
        prototype.main(["--source", str(source), "--masks", str(masks),
                        "--output", str(output)])
    assert not output.exists()


def test_missing_model_hard_fails_not_real_inference(scene, monkeypatch):
    source, _, output = scene
    monkeypatch.setattr(prototype, "find_task", lambda roots, task: None)
    with pytest.raises(FileNotFoundError):
        prototype.main(["--source", str(source), "--output", str(output)])
    assert not output.exists()


def test_mock_scores_preserved_without_probability_claim(scene, monkeypatch):
    source, _, output = scene
    model = SimpleNamespace(name="mock-only", model_path=str(source))
    monkeypatch.setattr(prototype, "find_task", lambda roots, task: model)
    score = np.full((40, 48), 1.7, dtype=np.float32)
    monkeypatch.setattr(prototype.runner, "run_segmentation_with_evidence",
                        lambda manifest, image: ({"face": score > .5}, {"face": score}))
    prototype.main(["--source", str(source), "--output", str(output)])
    with np.load(output / "scores.npz") as saved:
        np.testing.assert_array_equal(saved["face"], score)
    report = json.loads((output / "prototype.json").read_text())
    assert report["model_name"] == "mock-only"


def test_mock_nonfinite_scores_fail(scene, monkeypatch):
    source, _, output = scene
    monkeypatch.setattr(prototype, "find_task", lambda roots, task:
                        SimpleNamespace(name="mock-only", model_path=str(source)))
    monkeypatch.setattr(prototype.runner, "run_segmentation_with_evidence",
                        lambda manifest, image: ({"face": np.ones((40, 48), bool)},
                                                  {"face": np.full((40, 48), np.inf)}))
    with pytest.raises(ValueError):
        prototype.main(["--source", str(source), "--output", str(output)])


def test_expected_static_support_passthrough_not_model_or_host(scene):
    source, masks, output = scene
    prototype.main(["--source", str(source), "--masks", str(masks),
                    "--output", str(output), "--expected-support", str(source)])
    motion = json.loads((output / "motion" / "motion.json").read_text())
    assert motion["expected_support"] == str(source)
    assert motion["expected_support_pass"] is True
    assert motion["dynamic_outline_ground_truth"] is False


def test_required_cli_arguments_not_model_or_host():
    with pytest.raises(SystemExit):
        prototype.main([])
