"""The managed desktop worker uses json.dumps on the complete patch response."""
import json
import numpy as np
import pytest

from core.segment_engine import local_patch, sd15_inpaint


@pytest.mark.parametrize("candidate_count, compact", [(1, False), (3, True)])
def test_patch_ranking_serializes_all_candidates(monkeypatch, candidate_count, compact):
    rng = np.random.default_rng(42)
    ref = rng.integers(40, 220, size=(90, 94, 4), dtype=np.uint8)
    ref[..., 3] = 255
    mask = np.zeros(ref.shape[:2], dtype=np.uint8)
    mask[30:50, 15:40] = 255

    def fill(layer, selection, seed, **kw):
        layer = layer.copy()
        layer[selection, :3] = (seed, 45, 99)
        return layer, {"method": "sd15_inpaint", "seed": seed}

    monkeypatch.setattr(sd15_inpaint, "generate", fill)
    # A genuine rank comparison on two unequal NumPy scores is a NumPy bool.
    # Drive both sides of the colour-correction decision deterministically.
    scores = iter(map(np.float64, [.62, .77, .79, .71, .68, .69]))
    monkeypatch.setattr(local_patch, "_measure",
        lambda *args: {"score": next(scores), "boundary_rgb_mae": 6.5})
    doc = local_patch.repair(local_patch.encode(ref), local_patch.encode(mask),
                             strategy="sd15", candidate_count=candidate_count, compact=compact)
    decoded = json.loads(json.dumps(doc, ensure_ascii=True, allow_nan=False))
    candidates = [decoded, *decoded["alternatives"]]
    assert len(candidates) == candidate_count
    assert all(type(c["colour_matched"]) is bool for c in candidates)
    assert [c["colour_matched"] for c in candidates] == ([True] if candidate_count == 1 else [False, True, True])
    if not compact:
        output = local_patch.decode(decoded["png"], "RGBA")
        assert np.array_equal(output[mask == 0], ref[mask == 0])
