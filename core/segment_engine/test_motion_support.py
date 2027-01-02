"""Regression fixtures exercise invariants. Real character comparisons are separate."""
import json
import numpy as np
import pytest
from PIL import Image
from core.segment_engine.motion_support import repair
from core.segment_engine.composer import finalize_layer_provenance
from core.segment_engine.scene_foreground import _upper_recovery


def _rig(folder, opacity=255, reverse=False):
    face = np.zeros((132, 110, 4), np.uint8)
    face[32:96, 18:93] = (220, 181, 154, 255)
    bangs = np.zeros_like(face)
    bangs[28:46, 11:100] = (60, 31, 33, opacity)
    bangs[45:68, 40:46] = (50, 20, 22, opacity)
    bangs[29:31, 47:54] = (42, 30, 18, 110)
    entries = []
    for name, a in (("face", face), ("hair_front", bangs)):
        file = name + ".png"
        Image.fromarray(a).save(folder/file)
        entries.append(dict(name=name, file=file, visible=True, opacity=255))
    if reverse:
        entries.reverse()
    rgba = _stack(folder, entries)
    return entries, rgba, face, bangs


def _stack(folder, entries):
    d = Image.new("RGBA", (110, 132))
    for entry in entries:
        with Image.open(folder/entry["file"]) as layer:
            d.alpha_composite(layer)
    return np.array(d)


def test_reveal_fills_only_hidden_empty_pixels_and_preserves_rest(tmp_path):
    entries, src, face, bangs = _rig(tmp_path)
    report, fills = repair(tmp_path, entries, src)
    assert report["applied"] and fills["face"]
    assert report["regions"]["hair"]["after"] < report["regions"]["hair"]["before"]
    np.testing.assert_array_equal(_stack(tmp_path, entries), src)
    current = np.array(Image.open(tmp_path/"face.png"))
    changed = np.any(current != face, axis=-1)
    assert not np.any(changed & ((face[..., 3] > 0) | (bangs[..., 3] < 255)))
    assert changed.sum() == report["changed"]["face"]
    np.testing.assert_array_equal(np.asarray(Image.open(tmp_path/"hair_front.png")), bangs)
    (tmp_path/"layer_provenance.json").write_text('{"layers":{}}', encoding="utf8")
    finalize_layer_provenance(tmp_path, entries, src, {}, {}, motion_fills=fills)
    evidence = json.loads((tmp_path/"layer_provenance.json").read_text(encoding="utf8"))
    counts = evidence["layers"]["face"]["pixel_evidence"]
    assert counts["fill_pixels"] == int(changed.sum())
    occupied = face[..., 3] > 0
    exact = np.all(face == src, axis=-1)
    assert counts["source_pixels"] == int((occupied & exact).sum())
    assert counts["derived_pixels"] == int((occupied & ~exact).sum())
    assert sum(counts[k] for k in ("source_pixels","derived_pixels","fill_pixels")) == int((current[...,3] > 0).sum())


@pytest.mark.parametrize("opacity,reverse", [(128, False), (255, True)])
def test_translucent_or_inverted_occluders_do_not_write(tmp_path, opacity, reverse):
    entries, source, *_ = _rig(tmp_path, opacity, reverse)
    before = {p.name: p.read_bytes() for p in tmp_path.glob("*.png")}
    result, fills = repair(tmp_path, entries, source)
    assert not result["applied"] and not fills
    assert before == {p.name: p.read_bytes() for p in tmp_path.glob("*.png")}


def test_distant_prop_is_not_a_connected_head_or_a_floor():
    base = np.zeros((400, 300), bool)
    base[75:380, 87:209] = True
    real = base.copy()
    real[13:90, 110:180] = True
    assert not _upper_recovery(base, real, {})
    base[335:375, :] = True
    info = {}
    assert _upper_recovery(base, real, info)
    assert info["upper_recovery"]["removed_floor_rows"] == 40
    real[68:74, :] = False
    assert not _upper_recovery(base, real, {})

