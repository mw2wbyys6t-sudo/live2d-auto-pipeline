"""Only final-pixel, paired evidence can establish a folded elbow."""
import copy

import numpy as np
import pytest
from PIL import Image

from core.production.studio_layers import _verify_folded_arms


def fixture(tmp_path):
    method = "folded_cuff_material_edge"
    rows, proof = [], {}
    for name, x in (("arm_lower_R", 8), ("arm_upper_R", 29)):
        path = tmp_path / (name + ".png")
        image = np.zeros((96, 64, 4), np.uint8)
        image[10:70, x:x+20] = 255
        image[60:78, 18:44] = 255
        Image.fromarray(image).save(path)
        rows.append(dict(name=name, visible=True, opacity=255, path=str(path), provenance=method))
        proof[name] = dict(folded_material=dict(method=method, elbow=[30, 69], overlap_radius_px=6),
                           pixel_evidence=dict(copied_pixels=1250))
    return rows, proof


def test_reports_joint_using_final_alpha_and_preserves_review(tmp_path):
    rows, proof = fixture(tmp_path)
    _verify_folded_arms(rows, proof)
    for row in rows:
        assert row["status"] == "derived" and row["joint_id"] == "arm_R"
        assert row["review_required"] and row["joint"]["status"] == "passed"
        assert row["joint"]["checked_on"] == "final_layer_png"
        assert len(row["joint"]["angles_tested"]) >= 13 and not row.get("confidence")


@pytest.mark.parametrize("case", ["missing", "different", "hidden", "manual", "no_source", "outside"])
def test_incomplete_or_untrusted_source_is_not_promoted(tmp_path, case):
    rows, proof = fixture(tmp_path)
    if case == "missing":
        del proof["arm_lower_R"]
    if case == "different":
        proof["arm_lower_R"]["folded_material"]["elbow"][0] += 1
    if case == "outside":
        for p in proof.values():
            p["folded_material"]["elbow"] = [-1, 69]
    if case == "hidden":
        rows[1]["visible"] = False
    if case == "manual":
        rows[0]["status"] = "manual_required"
    if case == "no_source":
        proof["arm_upper_R"]["pixel_evidence"]["copied_pixels"] = 0
    prior = copy.deepcopy(rows)
    _verify_folded_arms(rows, proof)
    assert rows == prior


def test_changed_png_rejects_original_seam(tmp_path):
    rows, proof = fixture(tmp_path)
    path = rows[1]["path"]
    with Image.open(path) as src:
        cut = np.array(src)
    cut[46:] = 0
    Image.fromarray(cut).save(path)
    _verify_folded_arms(rows, proof)
    assert all(row["joint"]["status"] == "rejected" and not row.get("status") for row in rows)
