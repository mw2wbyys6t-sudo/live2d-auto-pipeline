"""Bilateral recovery is conservative and does not reflow the body masks."""
from types import SimpleNamespace

import numpy as np
import pytest

pytest.importorskip("cv2")
from core.segment_engine.self_split import _recover_small_eye_pair


def _case():
    geo = SimpleNamespace(face_w=40, face_h=56, mid_x=50, eye_y=44)
    rgb = np.full((100, 100, 3), (245, 226, 205), dtype=np.uint8)
    fg = np.ones(rgb.shape[:2], dtype=bool)
    face = np.zeros_like(fg)
    face[15:70, 27:74] = True
    for x in (36, 64):
        rgb[30:39, x-5:x+5] = (55, 34, 99)
        rgb[32:34, x:x+2] = 255
    parts = {"face": face, "hair_front": ~face, "hand_R": np.zeros_like(fg)}
    parts["hand_R"][78:85, 88:96] = True
    parts["hair_front"] &= ~parts["hand_R"]
    return parts, rgb, geo, fg


@pytest.mark.parametrize("missed", [True, False])
def test_recover_real_ink_without_moving_other_parts(missed):
    parts, rgb, geo, fg = _case()
    if not missed:
        for name, x in (("eyes_left", 36), ("eyes_right", 64)):
            parts[name] = np.zeros_like(fg)
            parts[name][45:49, x-3:x+3] = True
            parts["face"] &= ~parts[name]
    before = {k: v.copy() for k, v in parts.items()}
    out = _recover_small_eye_pair(parts, rgb, geo, fg)
    assert all(np.array_equal(parts[n], mask) for n, mask in before.items())
    assert out["eyes_left"][32, 36] and out["eyes_right"][32, 64]
    assert out["face"][47, 36] and out["face"][47, 64]
    assert out["hand_R"] is parts["hand_R"]
    assert np.all(np.sum(list(out.values()), axis=0) == 1)


@pytest.mark.parametrize("case", ["blank", "one_eye", "strand", "known", "too_large", "offcenter", "unowned"])
def test_do_not_guess_on_weak_or_conflicting_evidence(case):
    parts, rgb, geo, fg = _case()
    if case == "blank":
        rgb[:] = 220
    elif case == "one_eye":
        rgb[:, :50] = 220
    elif case == "strand":
        rgb[15:63, 31:40] = 30
    elif case == "known":
        parts["eyes_left"] = np.zeros_like(fg)
        parts["eyes_left"][30:39, 31:41] = True
        parts["face"] &= ~parts["eyes_left"]
    elif case == "too_large":
        geo.face_w = 100
    elif case == "offcenter":
        geo.mid_x = 5
    elif case == "unowned":
        parts["face"][32, 36] = False
    assert _recover_small_eye_pair(parts, rgb, geo, fg) is parts
