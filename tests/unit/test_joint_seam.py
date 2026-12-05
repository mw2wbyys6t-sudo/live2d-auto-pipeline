import json

import numpy as np
import pytest

from core.segment_engine.joint_seam import (
    elbow_pivot,
    evaluate_elbow,
    plan_elbow_overlap,
)


def _arm(width=80, top=20, cut=90, bottom=160):
    mask = np.zeros((200, 200), dtype=bool)
    for y in range(top, bottom):
        inset = abs(y - 90) // 12
        mask[y, 60 + inset:140 - inset] = True
    return mask


def test_pivot_is_the_contact_center_not_the_lower_centroid():
    arm = _arm()
    upper, lower = arm.copy(), arm.copy()
    upper[90:] = False
    lower[:90] = False
    _upper, _lower, record = plan_elbow_overlap("arm_R", arm, upper, lower, cut_y=90)
    assert record["pivot"][1] == 90.0
    assert 90 <= record["pivot"][0] <= 110
    assert record["contact_width_px"] >= 4


def _assert_record_matches_returned_masks(upper, lower, record):
    ys, xs = np.nonzero(upper & lower)
    expected_bbox = None if xs.size == 0 else [
        int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())
    ]
    assert record["overlap_bbox"] == expected_bbox
    if record["status"] == "passed":
        assert record["overlap_bbox"] is not None
    else:
        assert record["reason_code"]


def test_wide_arm_rejects_after_scan_and_returns_original_disjoint_cut():
    arm = _arm()
    upper, lower = arm.copy(), arm.copy()
    upper[90:] = False
    lower[:90] = False
    planned_upper, planned_lower, record = plan_elbow_overlap(
        "arm_R", arm, upper, lower, cut_y=90
    )

    assert record["overlap_px"] == 0
    assert record["overlap_px"] % 2 == 0
    assert record["status"] == "rejected"
    assert record["reason_code"] == "seam_angle_failed"
    assert record["overlap_bbox"] is None
    assert record["overlap_exhausted"] is True
    assert record["last_attempt"]["overlap_px"] == 16
    assert not (planned_upper & planned_lower).any()
    _assert_record_matches_returned_masks(planned_upper, planned_lower, record)


def test_all_seven_angles_have_measurements_before_rejection():
    arm = _arm()
    upper, lower = arm.copy(), arm.copy()
    upper[90:] = False
    lower[:90] = False
    record = evaluate_elbow("arm_R", upper, lower, (100.0, 90.0), arm, overlap_px=0)

    assert set(record["per_angle"]) == {-30, -20, -10, 0, 10, 20, 30}
    assert record["angles_tested"] == [-30, -20, -10, 0, 10, 20, 30]
    assert record["status"] == "rejected"
    assert record["reason_code"] == "seam_angle_failed"
    for row in record["per_angle"].values():
        assert row["gap95_px"] is not None
        assert row["gap_max_px"] is not None
        assert isinstance(row["interface_contact"], bool)
        assert row["crack_px"] >= 0
        assert row["passed"] == (not row["failed_checks"])
    assert record["first_failure"]["angle"] == -30


def test_pivot_returns_median_contact_and_width():
    arm = _arm()
    pivot, width = elbow_pivot(arm, 90)
    assert pivot == (99.5, 90.0)
    assert width == 80

    narrow = np.zeros_like(arm)
    narrow[88:93, 100:102] = True
    assert elbow_pivot(narrow, 90) is None


def test_unavailable_pivot_is_rejected_and_inputs_are_not_mutated():
    source = np.zeros((40, 40), dtype=bool)
    upper = source.copy()
    lower = source.copy()
    upper[10:20, 18:22] = True
    lower[20:30, 18:22] = True
    upper_before = upper.copy()
    lower_before = lower.copy()

    planned_upper, planned_lower, record = plan_elbow_overlap(
        "arm_L", source, upper, lower, cut_y=20
    )

    assert np.array_equal(planned_upper, upper)
    assert np.array_equal(planned_lower, lower)
    assert np.array_equal(upper, upper_before)
    assert np.array_equal(lower, lower_before)
    assert record["status"] == "rejected"
    assert record["reason_code"] == "elbow_pivot_unavailable"
    assert record["side"] == "L"
    assert record["pivot"] is None
    assert record["overlap_bbox"] is None
    _assert_record_matches_returned_masks(planned_upper, planned_lower, record)


def test_narrow_arm_selects_first_passing_even_overlap():
    arm = np.zeros((200, 200), dtype=bool)
    arm[20:140, 60:80] = True
    upper, lower = np.zeros_like(arm), np.zeros_like(arm)
    upper[20:90, 60:80] = True
    lower[90:140, 60:80] = True

    planned_upper, _planned_lower, record = plan_elbow_overlap(
        "arm_L", arm, upper, lower, cut_y=90
    )

    assert record["status"] == "passed"
    assert record["overlap_px"] == 4
    assert record["overlap_bbox"] is not None
    assert all(row["passed"] for row in record["per_angle"].values())
    assert planned_upper[90:94, 60:80].all()
    assert not planned_upper[94:96, 60:80].any()

    previous_upper = upper.copy()
    previous_upper[90:92, 60:80] = True
    previous = evaluate_elbow(
        "arm_L", previous_upper, lower, (69.5, 90.0), arm, overlap_px=2
    )
    assert previous["status"] == "rejected"
    assert previous["first_failure"]["angle"] == -30
    assert previous["per_angle"][-30]["failed_checks"]
    _assert_record_matches_returned_masks(planned_upper, _planned_lower, record)


def test_six_pixel_opening_fails_at_rest_without_contact():
    arm = _arm()
    upper, lower = arm.copy(), arm.copy()
    upper[84:] = False
    lower[:90] = False

    record = evaluate_elbow("arm_R", upper, lower, (100.0, 90.0), arm, overlap_px=0)
    rest = record["per_angle"][0]

    assert rest["gap_max_px"] > 3.0
    assert rest["interface_contact"] is False
    assert rest["passed"] is False
    assert record["status"] == "rejected"


def test_rest_single_pixel_top_edge_is_not_counted_as_depth_gap():
    arm = _arm()
    upper, lower = arm.copy(), arm.copy()
    upper[90:] = False
    lower[:90] = False

    record = evaluate_elbow("arm_R", upper, lower, (100.0, 90.0), arm, overlap_px=0)
    rest = record["per_angle"][0]

    assert rest["gap95_px"] <= 1.5
    assert rest["gap_max_px"] <= 3.0
    assert rest["interface_contact"] is True
    assert rest["crack_px"] <= 8
    assert rest["passed"] is True


def test_known_rest_distance_is_one_pixel():
    source = np.zeros((80, 80), dtype=bool)
    source[10:70, 30:50] = True
    upper, lower = source.copy(), source.copy()
    upper[40:] = False
    lower[:40] = False

    record = evaluate_elbow("arm_L", upper, lower, (39.5, 40.0), source)
    rest = record["per_angle"][0]

    assert rest["gap95_px"] == pytest.approx(1.0)
    assert rest["gap_max_px"] == pytest.approx(1.0)
    assert rest["interface_contact"] is True
    assert rest["crack_px"] == 0
    assert rest["passed"] is True


def test_empty_valid_masks_are_rejected_without_opencv_errors():
    source = np.zeros((80, 80), dtype=bool)
    upper = source.copy()
    lower = source.copy()

    assert elbow_pivot(source, 40) is None
    record = evaluate_elbow("arm_R", upper, lower, (40.0, 40.0), source)
    assert record["status"] == "rejected"
    assert record["reason_code"] == "seam_angle_failed"
    assert record["per_angle"][0]["gap95_px"] is None
    assert record["per_angle"][0]["interface_contact"] is False

    planned_upper, planned_lower, planned = plan_elbow_overlap(
        "arm_R", source, upper, lower, cut_y=40
    )
    assert not planned_upper.any() and not planned_lower.any()
    assert planned["status"] == "rejected"
    assert planned["reason_code"] == "elbow_pivot_unavailable"


@pytest.mark.parametrize(
    "array",
    [
        np.zeros(80, dtype=bool),
        np.zeros((0, 80), dtype=bool),
        np.zeros((80, 0), dtype=bool),
    ],
)
def test_invalid_mask_dimensions_raise_value_error(array):
    valid = np.zeros((80, 80), dtype=bool)
    with pytest.raises(ValueError, match="2D|non-zero"):
        elbow_pivot(array, 40)
    with pytest.raises(ValueError, match="2D|non-zero"):
        evaluate_elbow("arm_R", array, valid, (40, 40), valid)
    with pytest.raises(ValueError, match="2D|non-zero"):
        plan_elbow_overlap("arm_R", valid, valid, array, 40)


def test_shape_mismatches_and_invalid_pivots_raise_value_error():
    source = np.zeros((80, 80), dtype=bool)
    upper = source.copy()
    lower = source.copy()
    wrong = np.zeros((81, 80), dtype=bool)

    with pytest.raises(ValueError, match="upper shape"):
        evaluate_elbow("arm_R", wrong, lower, (40, 40), source)
    with pytest.raises(ValueError, match="lower shape"):
        evaluate_elbow("arm_R", upper, wrong, (40, 40), source)
    with pytest.raises(ValueError, match="source_mask"):
        evaluate_elbow("arm_R", upper, lower, (40, 40), wrong)
    with pytest.raises(ValueError, match="upper shape"):
        plan_elbow_overlap("arm_R", source, wrong, lower, 40)

    for pivot in ((np.nan, 40), (40, np.inf), (-1, 40), (40, 80)):
        with pytest.raises(ValueError, match="pivot"):
            evaluate_elbow("arm_R", upper, lower, pivot, source)
        with pytest.raises(ValueError, match="pivot"):
            plan_elbow_overlap(
                "arm_R", source, upper, lower, 40,
                pivot=pivot, contact_width=20,
            )

    with pytest.raises(ValueError, match="cut_y"):
        elbow_pivot(source, np.nan)
    with pytest.raises(ValueError, match="cut_y"):
        plan_elbow_overlap("arm_R", source, upper, lower, 80)


def test_record_is_json_serializable_and_contains_required_fields():
    arm = _arm()
    upper, lower = arm.copy(), arm.copy()
    upper[90:] = False
    lower[:90] = False
    _upper, _lower, record = plan_elbow_overlap("arm_R", arm, upper, lower, cut_y=90)

    encoded = json.dumps(record)
    assert json.loads(encoded)["schema_version"] == 1
    assert record["joint_id"] == "arm_R"
    assert record["source"] == "arm_R"
    assert record["upper_layer"] == "arm_upper_R"
    assert record["lower_layer"] == "arm_lower_R"
    assert record["cut_y"] == 90
    assert record["angles_tested"] == [-30, -20, -10, 0, 10, 20, 30]
    assert record["method"] == "source_mask_rotation_scan"
