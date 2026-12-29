"""分层质量门的设计关系回归：口部聚合、眼白补底不算重复/重叠。"""

import numpy as np

from core.segment_engine.layer_quality import (
    canonical_index,
    check_duplicates,
    check_overlap,
)


def test_canonical_index_aggregates_lips_into_mouth():
    upper = np.zeros((12, 12), dtype=bool)
    lower = np.zeros((12, 12), dtype=bool)
    upper[2:5, 3:9] = True
    lower[5:8, 3:9] = True
    index = canonical_index({"lip_upper": upper, "lip_lower": lower})
    assert ("mouth", None) in index
    assert np.array_equal(index[("mouth", None)], upper | lower)
    # 只拆了上唇时不能冒充完整嘴层。
    assert ("mouth", None) not in canonical_index({"lip_upper": upper})


def test_sclera_base_relation_is_design_not_defect():
    sclera = np.zeros((20, 20), dtype=bool)
    iris = np.zeros((20, 20), dtype=bool)
    sclera[4:16, 4:16] = True
    iris[6:14, 6:14] = True
    masks = {"eyewhite_left": sclera, "irides_left": iris}
    bad, notes = check_duplicates(masks)
    assert bad == []
    assert any("眼白" in note for note in notes)
    assert check_overlap(masks) == []


def test_sclera_exemption_requires_same_side_and_iris_kind():
    sclera = np.zeros((20, 20), dtype=bool)
    iris = np.zeros((20, 20), dtype=bool)
    sclera[4:16, 4:16] = True
    iris[6:14, 6:14] = True
    # 跨侧包含仍是缺陷。
    bad, _notes = check_duplicates(
        {"eyewhite_left": sclera, "irides_right": iris}
    )
    assert bad
    # 非虹膜层落在眼白里不享受眼白补底豁免。
    bad_other, _notes = check_duplicates(
        {"eyewhite_left": sclera, "mouth": iris}
    )
    assert bad_other


def test_sclera_partial_overlap_is_skipped():
    sclera = np.zeros((20, 20), dtype=bool)
    iris = np.zeros((20, 20), dtype=bool)
    sclera[0:10, 0:10] = True
    iris[5:15, 0:10] = True
    assert check_overlap({"eyewhite_left": sclera, "irides_left": iris}) == []
