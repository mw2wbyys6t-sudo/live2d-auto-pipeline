"""Studio must publish pixel evidence for the actual, final PNGs."""
import hashlib
import json

import numpy as np
import pytest
from PIL import Image

from core.segment_engine.composer import finalize_layer_provenance
from scripts.studio_segment_52 import _trim_visible_spill


def _write(root, name, pixels, **extra):
    Image.fromarray(pixels).save(root / f"{name}.png")
    return dict(name=name, file=f"{name}.png", **extra)


def test_final_pixels_include_shadows_trim_removed_owners_and_hidden_layers(tmp_path):
    ledger = tmp_path / "layer_provenance.json"
    original = json.dumps({"layers": {
        "cuff_R": {"obsolete": True},
        "body": {"alpha_checksum": "outdated", "pixel_evidence": {
            "completion_method": "example",
            "completion_runs": [[1, 1, 5]], "altered_runs": [[1, 3, 5]],
        }},
    }}).encode()
    ledger.write_bytes(original)
    src = np.zeros((5, 7, 4), np.uint8)
    src[1, 1:6] = [30, 60, 90, 255]
    src[2, 3] = [69, 85, 100, 100]
    base = src.copy()
    base[2] = 0
    base[1, 4, 0] = 25  # RGB-only change
    base[0, 6] = 255  # removed spill
    shadow = np.zeros_like(base)
    shadow[1, 4] = [30, 60, 90, 150]
    entries = [_write(tmp_path, "body", base), _write(tmp_path, "face_shadow", shadow),
               _write(tmp_path, "hidden", src, visible=False),
               _write(tmp_path, "invisible", src, opacity=0)]
    count, trimmed = _trim_visible_spill(Image.fromarray(src), tmp_path, entries)
    assert count == 1
    finalize_layer_provenance(tmp_path, entries, src, {}, trimmed)
    payload = ledger.read_bytes()
    doc = json.loads(payload)
    assert (tmp_path / doc["composed_evidence"]).read_bytes() == original
    assert list(doc["layers"]) == [item["name"] for item in entries]
    assert doc["pixel_evidence"]["unclaimed_source_pixels"] == 1
    body = doc["layers"]["body"]
    assert body["trimmed_pixels"] == 1 and body["bbox"] == [1, 1, 5, 1]
    proof = body["pixel_evidence"]
    assert proof["altered_runs"] == [[1, 4, 5]]
    # Identical-color fill at x1 and x2 remains inferred. A formerly changed
    # pixel returned to the original source at x3 is no longer counted as fill.
    assert proof["completion_runs"] == [[1, 1, 3], [1, 4, 5]]
    assert proof["fill_pixels"] == 3 and proof["source_pixels"] == 2
    assert proof["copied_pixels"] == 4 and proof["altered_pixels"] == 1
    overlay = doc["layers"]["face_shadow"]
    assert overlay["shadow_overlay"] and not overlay["synthesized"]
    assert overlay["pixel_evidence"]["derived_runs"] == [[1, 4, 5]]
    for item in entries:
        rgba = Image.open(tmp_path / item["file"]).convert("RGBA")
        record = doc["layers"][item["name"]]
        assert record["alpha_checksum"] == hashlib.sha256(rgba.getchannel("A").tobytes()).hexdigest()
        assert record["rgba_checksum"] == hashlib.sha256(rgba.tobytes()).hexdigest()
    finalize_layer_provenance(tmp_path, entries, src, {}, trimmed)
    assert ledger.read_bytes() == payload
    assert (tmp_path / doc["composed_evidence"]).read_bytes() == original


def test_rebuilt_arm_has_no_stale_completion_and_hair_backing_is_inferred(tmp_path):
    ledger = tmp_path / "layer_provenance.json"
    ledger.write_text(json.dumps({"layers": {"arm_lower_L": {"pixel_evidence": {
        "completion_runs": [[0, 0, 2]], "completion_method": "old"}}}}))
    src = np.full((4, 4, 4), 255, np.uint8)
    hair = src.copy()
    hair[2, 1:, :3] = 90
    entries = [_write(tmp_path, "arm_lower_L", src), _write(tmp_path, "hair_back", hair)]
    ownership = {"arms": {"applied": True, "changed": ["arm_lower_L", "hair_back"]}}
    finalize_layer_provenance(tmp_path, entries, src, ownership, {})
    records = json.loads(ledger.read_text())["layers"]
    assert not records["arm_lower_L"]["synthesized"]
    assert records["arm_lower_L"]["pixel_evidence"]["completion_method"] is None
    assert records["hair_back"]["pixel_evidence"]["completion_runs"] == [[2, 1, 4]]
    assert records["hair_back"]["pixel_evidence"]["completion_method"] == "arm_hair_underpaint"


@pytest.mark.parametrize("issue", ["absent", "size", "duplicate", "path", "rgb"])
def test_invalid_final_layer_never_publishes_partial_proof(tmp_path, issue):
    ledger = tmp_path / "layer_provenance.json"
    baseline = b'{"layers": {}}'
    ledger.write_bytes(baseline)
    src = np.full((8, 6, 4), 255, np.uint8)
    first = _write(tmp_path, "head", src)
    second = {"name": "neck", "file": "neck.png"}
    if issue == "size":
        second = _write(tmp_path, "neck", src[:4])
    elif issue == "duplicate":
        second = first.copy()
    elif issue == "path":
        second["file"] = "../head.png"
    elif issue == "rgb":
        second = _write(tmp_path, "neck", src[:, :, :3])
    with pytest.raises(ValueError):
        finalize_layer_provenance(tmp_path, [first, second], src, {}, {})
    assert ledger.read_bytes() == baseline
