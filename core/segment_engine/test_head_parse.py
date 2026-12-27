from dataclasses import replace

import numpy as np
import pytest

from core.segment_engine import head_parse
from core.segment_engine.face_detect import FaceAnchors


def fixture():
    foreground = np.zeros((80, 100), bool)
    foreground[3:75, 15:85] = True
    anchors = FaceAnchors((30, 15, 70, 55), (40, 30), (60, 30), (50, 40), (44, 48), (56, 48))
    parts = {"hair_back": foreground.copy(), "face": np.zeros_like(foreground),
             "mouth": np.zeros_like(foreground), "clothes_top": np.zeros_like(foreground)}
    parts["mouth"][48, 45:55] = True
    parts["hair_back"][parts["mouth"]] = False
    p = np.full((7, 80, 100), .005, np.float32)
    p[0] = .97
    def mark(label, region):
        p[:, region[0], region[1]] = .005
        p[label, region[0], region[1]] = .97
    mark(4, np.s_[19:52, 32:68])
    mark(1, np.s_[5:25, 20:80])
    mark(2, np.s_[27:34, 36:45])
    mark(2, np.s_[27:34, 56:65])
    return parts, foreground, anchors, p


def test_head_labels_recover_face_and_both_eyes_without_changing_silhouette():
    parts, fg, anchors, p = fixture()
    before = {key: mask.copy() for key, mask in parts.items()}
    out, report = head_parse.apply_probabilities(parts, fg, anchors, p, (0, 0, 100, 80))
    assert report["state"] == "applied"
    assert out["face"].sum() > 400
    assert set(report["eyes"]) == {"eyes_left", "eyes_right"}
    assert np.array_equal(out["mouth"], before["mouth"])
    assert not np.any(np.logical_or.reduce(list(out.values())) & ~fg)
    assert np.array_equal(np.logical_or.reduce(list(out.values())), fg)
    assert all(np.array_equal(before[key], parts[key]) for key in parts)


def test_head_crop_does_not_reassign_body_or_dark_cheek_shadows():
    parts, fg, anchors, p = fixture()
    p[:, 34:50, 35:45] = .005
    p[1, 34:50, 35:45] = .97
    # This face is too dark for the head model. Keep its existing ownership.
    parts["face"][34:50, 35:45] = True
    parts["hair_back"][34:50, 35:45] = False
    out, _ = head_parse.apply_probabilities(parts, fg, anchors, p, (0, 0, 100, 80))
    assert out["face"][34:50, 35:45].all()
    assert np.array_equal(out["hair_back"][65:], parts["hair_back"][65:])


def test_incidental_or_missing_face_does_not_change_ownership():
    parts, fg, anchors, p = fixture()
    p[4] = 0
    out, report = head_parse.apply_probabilities(parts, fg, anchors, p, (0, 0, 100, 80))
    assert out is parts
    assert report["state"] == "rejected"


@pytest.mark.parametrize("invalid", ["nan", "range", "channels", "crop"])
def test_invalid_network_output_is_rejected(invalid):
    parts, fg, anchors, p = fixture()
    box = (0, 0, 100, 80)
    if invalid == "nan": p[0, 0, 0] = np.nan
    if invalid == "range": p[0, 0, 0] = 2
    if invalid == "channels": p = p[:6]
    if invalid == "crop": box = (0, 0, 101, 80)
    with pytest.raises(ValueError):
        head_parse.apply_probabilities(parts, fg, anchors, p, box)


def test_missing_weights_and_unverified_anchors_keep_existing_route(monkeypatch, tmp_path):
    parts, fg, anchors, _ = fixture()
    monkeypatch.setenv("LIVE2D_MODELS_DIR", str(tmp_path))
    rgba = np.zeros((*fg.shape, 4), np.uint8)
    out, report = head_parse.refine(parts, rgba, fg, anchors)
    assert out is parts and report["state"] == "unavailable"
    out, report = head_parse.refine(parts, rgba, fg, replace(anchors, source="skin_heuristic"))
    assert out is parts and report["state"] == "skipped"


def test_corrupt_head_model_is_reported_before_onnx_load(monkeypatch, tmp_path):
    (tmp_path / "anime-head.onnx").write_bytes(b"broken weight")
    monkeypatch.setenv("LIVE2D_MODELS_DIR", str(tmp_path))
    with pytest.raises(ValueError, match="校验失败"):
        head_parse._model()
