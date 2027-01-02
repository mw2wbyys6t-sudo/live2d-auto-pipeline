"""纯几何的肘部接缝测量与重叠带搜索。

本模块只处理二值掩码和可 JSON 序列化的记录，不依赖 composer、manifest 或
Live2D 导出器。图像坐标约定为 ``(x, y)``，旋转和距离均以源图像像素为单位。
"""

from __future__ import annotations

import math
from typing import Any, Dict, Optional, Sequence, Tuple

import cv2
import numpy as np


SCHEMA_VERSION = 1
ANGLES: Tuple[int, ...] = (-30, -20, -10, 0, 10, 20, 30)
METHOD = "source_mask_rotation_scan"

_GAP95_MAX = 1.5
_GAP_MAX = 3.0
_MIN_CONTACT_WIDTH = 4
_CONTACT_ROWS = 2
_INTERFACE_ROWS = 3


def _as_mask(mask: np.ndarray, name: str = "mask") -> np.ndarray:
    array = np.asarray(mask, dtype=bool)
    if array.ndim != 2:
        raise ValueError(f"{name} must be a 2D array; got shape {array.shape}")
    if array.shape[0] == 0 or array.shape[1] == 0:
        raise ValueError(
            f"{name} must have non-zero height and width; got shape {array.shape}"
        )
    return array


def _validate_mask_triplet(
    upper: np.ndarray, lower: np.ndarray, source: np.ndarray
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    upper_array = _as_mask(upper, "upper")
    lower_array = _as_mask(lower, "lower")
    source_array = _as_mask(source, "source_mask")
    shape = source_array.shape
    for name, array in (("upper", upper_array), ("lower", lower_array)):
        if array.shape != shape:
            raise ValueError(
                f"{name} shape {array.shape} does not match source_mask shape {shape}"
            )
    return upper_array, lower_array, source_array


def _validate_cut_y(cut_y: Any, height: int) -> float:
    try:
        value = float(cut_y)
    except (TypeError, ValueError) as exc:
        raise ValueError("cut_y must be a finite numeric coordinate") from exc
    if not math.isfinite(value):
        raise ValueError("cut_y must be finite")
    if value < 0 or value >= height:
        raise ValueError(f"cut_y={value} is outside the image height {height}")
    return value


def _validate_pivot(pivot: Any, shape: Tuple[int, int]) -> Tuple[float, float]:
    try:
        if pivot is None or len(pivot) != 2:
            raise TypeError
        x, y = float(pivot[0]), float(pivot[1])
    except (TypeError, ValueError, IndexError) as exc:
        raise ValueError("pivot must contain two numeric (x, y) coordinates") from exc
    if not (math.isfinite(x) and math.isfinite(y)):
        raise ValueError("pivot coordinates must be finite")
    height, width = shape
    if not (0 <= x < width and 0 <= y < height):
        raise ValueError(
            f"pivot=({x}, {y}) is outside the {width}x{height} image"
        )
    return x, y


def _row_center(cut_y: float) -> int:
    return int(round(float(cut_y)))


def _contact_columns(mask: np.ndarray, cut_y: float) -> np.ndarray:
    """Return distinct x coordinates present in ``cut_y +/- 2`` rows."""

    if mask.ndim != 2 or mask.size == 0:
        return np.empty(0, dtype=np.int64)
    center = _row_center(cut_y)
    y0 = max(0, center - _CONTACT_ROWS)
    y1 = min(mask.shape[0], center + _CONTACT_ROWS + 1)
    if y1 <= y0:
        return np.empty(0, dtype=np.int64)
    return np.flatnonzero(mask[y0:y1, :].any(axis=0))


def raised_elbow(upper, lower, palm):
    """Infer a bent joint from a shared seam with an upturned wrist.

    Returns a pixel-space centre and radius. Never change ordinary vertical
    sleeves, missing hands, or disconnected upper and lower masks.
    """
    import cv2
    if any(m is None or not np.any(m) for m in (upper, lower, palm)):
        return None
    uy, ux = np.where(upper)
    ly, lx = np.where(lower)
    py, px = np.where(palm)
    span = max(1, int(np.ptp(uy)), int(np.ptp(ly)), int(np.ptp(lx)))
    if span < 12 or min(uy.max(), ly.max()) - np.median(py) < .16*span:
        return None
    radius = max(2, min(6, round(span*.035)))
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (radius*2+1,)*2)
    near = lambda a: cv2.dilate(np.uint8(a), k) > 0
    if not (near(lower) & palm).any():
        return None
    touch = near(upper) & near(lower) & (upper | lower)
    n, ids, box, _ = cv2.connectedComponentsWithStats(np.uint8(touch))
    if n < 2:
        return None
    y, x = np.where(ids == 1+int(np.argmax(box[1:, 4])))
    if len(y) < max(6, .1*span):
        return None
    cx, cy = float(np.median(x)), float(np.median(y))
    if cy < np.median(py)+.16*span or cy < uy.min()+.36*np.ptp(uy):
        return None
    half = max(np.ptp(x), np.ptp(y))*.5
    return (cx,cy), max(2,min(round(.23*span), round(half+1)))


def elbow_pivot(mask: np.ndarray, cut_y: float):
    """Measure the contact center at the proposed cut.

    Returns ``(pivot, width)`` where ``pivot == (median_x, cut_y)``.  ``None``
    means that the contact has fewer than four distinct foreground columns.
    """

    mask = _as_mask(mask, "mask")
    cut_y = _validate_cut_y(cut_y, mask.shape[0])
    xs = _contact_columns(mask, cut_y)
    if xs.size < _MIN_CONTACT_WIDTH:
        return None
    pivot = (float(np.median(xs)), float(cut_y))
    return pivot, int(xs.size)


def _lower_top_rows(lower: np.ndarray) -> Tuple[int, int]:
    rows = np.flatnonzero(lower.any(axis=1))
    if rows.size == 0:
        return 0, 0
    top = int(rows[0])
    return top, min(lower.shape[0], top + _INTERFACE_ROWS)


def _fallback_contact_width(source: np.ndarray, lower: np.ndarray, pivot_y: float) -> int:
    """Derive a ROI width for direct ``evaluate_elbow`` callers.

    The public evaluator intentionally has no ``cut_y`` argument.  Prefer the
    source columns around the pivot; for empty/invalid source rows, use the
    lower segment's three interface rows instead.
    """

    xs = _contact_columns(source, pivot_y)
    if xs.size:
        return int(xs.size)
    y0, y1 = _lower_top_rows(lower)
    if y1 > y0:
        return int(np.flatnonzero(lower[y0:y1, :].any(axis=0)).size)
    return 0


def _top_edge_coordinates(
    mask: np.ndarray,
    x0: int = 0,
    x1: Optional[int] = None,
    y0: int = 0,
    y1: Optional[int] = None,
) -> Tuple[np.ndarray, np.ndarray]:
    """Return topmost ``(y, x)`` coordinates for selected columns.

    The scan is restricted to a narrow column range but deliberately spans
    all requested rows: a lower decorative fragment must not be mistaken for
    the global top edge of its column.
    """

    height, width = mask.shape
    if x1 is None:
        x1 = width
    if y1 is None:
        y1 = height
    x0 = max(0, int(x0))
    x1 = min(width, int(x1))
    y0 = max(0, int(y0))
    y1 = min(height, int(y1))
    if x1 <= x0 or y1 <= y0:
        return np.empty(0, dtype=np.intp), np.empty(0, dtype=np.intp)
    band = mask[y0:y1, x0:x1]
    columns = np.flatnonzero(band.any(axis=0))
    if columns.size == 0:
        return np.empty(0, dtype=np.intp), np.empty(0, dtype=np.intp)
    top_offsets = np.argmax(band[:, columns], axis=0)
    return y0 + top_offsets.astype(np.intp), x0 + columns.astype(np.intp)


def _top_edge_per_column(
    mask: np.ndarray, y0: int = 0, y1: Optional[int] = None
) -> np.ndarray:
    """Return a full-shape top-edge mask (used once for the static interface)."""

    edge = np.zeros(mask.shape, dtype=bool)
    ys, xs = _top_edge_coordinates(mask, y0=y0, y1=y1)
    edge[ys, xs] = True
    return edge


def _interface_mask(lower: np.ndarray) -> np.ndarray:
    """Return one topmost interface pixel per occupied column.

    Only the global top three rows are searched.  Taking the whole three-row
    band would measure the depth of the lower segment rather than the seam
    distance at its upper boundary.
    """

    y0, y1 = _lower_top_rows(lower)
    return _top_edge_per_column(lower, y0, y1)


def _upper_contact_coordinates(
    upper: np.ndarray,
    pivot_y: float,
    overlap_px: int,
    x0: Optional[int] = None,
    x1: Optional[int] = None,
) -> Tuple[np.ndarray, np.ndarray]:
    """Return bottommost contact-band ``(y, x)`` pixels for selected columns."""

    height, width = upper.shape
    reach = max(3, int(overlap_px))
    y0 = max(0, int(math.floor(float(pivot_y) - 3)))
    # The specified band is inclusive at both ends; +1 converts it to a
    # Python slice endpoint.
    y1 = min(
        height,
        int(math.ceil(float(pivot_y) + reach + 3)) + 1,
    )
    x0 = 0 if x0 is None else max(0, int(x0))
    x1 = width if x1 is None else min(width, int(x1))
    if y1 <= y0 or x1 <= x0:
        return np.empty(0, dtype=np.intp), np.empty(0, dtype=np.intp)

    band = upper[y0:y1, x0:x1]
    columns = np.flatnonzero(band.any(axis=0))
    if columns.size == 0:
        return np.empty(0, dtype=np.intp), np.empty(0, dtype=np.intp)
    reversed_band = band[::-1, columns]
    bottom_offsets = band.shape[0] - 1 - np.argmax(reversed_band, axis=0)
    return (
        y0 + bottom_offsets.astype(np.intp),
        x0 + columns.astype(np.intp),
    )


def _upper_contact_edge(
    upper: np.ndarray,
    pivot_y: float,
    overlap_px: int,
    x0: Optional[int] = None,
    x1: Optional[int] = None,
) -> np.ndarray:
    """Full-shape wrapper around the local contact-edge coordinate search."""

    edge = np.zeros(upper.shape, dtype=bool)
    ys, xs = _upper_contact_coordinates(
        upper, pivot_y, overlap_px, x0=x0, x1=x1
    )
    edge[ys, xs] = True
    return edge


def _dilate_3x3(mask: np.ndarray) -> np.ndarray:
    return cv2.dilate(
        mask.astype(np.uint8), np.ones((3, 3), dtype=np.uint8)
    ).astype(bool)


def _rotate_nearest(mask: np.ndarray, pivot: Sequence[float], angle: int) -> np.ndarray:
    height, width = mask.shape[:2]
    matrix = cv2.getRotationMatrix2D(
        (float(pivot[0]), float(pivot[1])), float(angle), 1.0
    )
    rotated = cv2.warpAffine(
        mask.astype(np.uint8),
        matrix,
        (width, height),
        flags=cv2.INTER_NEAREST,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=0,
    )
    return rotated.astype(bool)


def _overlap_bbox(upper: np.ndarray, lower: np.ndarray):
    ys, xs = np.nonzero(upper & lower)
    if xs.size == 0:
        return None
    # Closed interval: x1/y1 are the last foreground pixel coordinates.
    return [
        int(xs.min()),
        int(ys.min()),
        int(xs.max()),
        int(ys.max()),
    ]


def _layer_names(joint_id: str) -> Tuple[Optional[str], str, str]:
    parts = str(joint_id).rsplit("_", 1)
    if len(parts) == 2 and parts[1] in {"L", "R"}:
        base, side = parts
        return side, f"{base}_upper_{side}", f"{base}_lower_{side}"
    return None, f"{joint_id}_upper", f"{joint_id}_lower"


def _base_record(
    joint_id: str,
    pivot: Optional[Sequence[float]],
    cut_y: int,
    contact_width: int,
    overlap_px: int,
    upper: np.ndarray,
    lower: np.ndarray,
) -> Dict[str, Any]:
    side, upper_layer, lower_layer = _layer_names(joint_id)
    return {
        "schema_version": SCHEMA_VERSION,
        "joint_id": str(joint_id),
        "source": str(joint_id),
        "side": side,
        "upper_layer": upper_layer,
        "lower_layer": lower_layer,
        "pivot": None if pivot is None else [float(pivot[0]), float(pivot[1])],
        "cut_y": int(cut_y),
        "contact_width_px": int(contact_width),
        "overlap_px": int(overlap_px),
        "overlap_bbox": _overlap_bbox(upper, lower),
        "status": "rejected",
        "reason_code": None,
        "reason": None,
        "angles_tested": [],
        "per_angle": {},
        "method": METHOD,
    }


def _pivot_roi(
    pivot: Sequence[float], contact_width: int, shape: Tuple[int, int]
) -> Tuple[int, int, int, int]:
    width = max(0, int(contact_width))
    height, image_width = shape
    px, py = float(pivot[0]), float(pivot[1])
    # A centered square with side ``2 * contact_width``.  floor/floor keeps
    # the requested side length for integer pivots and clips at canvas edges.
    x0 = max(0, int(math.floor(px - width)))
    x1 = min(image_width, int(math.floor(px + width)))
    y0 = max(0, int(math.floor(py - width)))
    y1 = min(height, int(math.floor(py + width)))
    return x0, x1, y0, y1


def _local_dilated_edge_roi(
    edge_y: np.ndarray,
    edge_x: np.ndarray,
    x0: int,
    x1: int,
    y0: int,
    y1: int,
    shape: Tuple[int, int],
) -> np.ndarray:
    """Dilate edge coordinates locally and return only the pivot ROI crop."""

    height, width = shape
    ex0 = max(0, x0 - 1)
    ex1 = min(width, x1 + 1)
    ey0 = max(0, y0 - 1)
    ey1 = min(height, y1 + 1)
    in_halo = (
        (edge_y >= ey0) & (edge_y < ey1)
        & (edge_x >= ex0) & (edge_x < ex1)
    )
    local_y = edge_y[in_halo] - ey0
    local_x = edge_x[in_halo] - ex0
    expanded_edge = np.zeros((ey1 - ey0, ex1 - ex0), dtype=np.uint8)
    expanded_edge[local_y, local_x] = 1
    dilated = cv2.dilate(
        expanded_edge, np.ones((3, 3), dtype=np.uint8)
    ).astype(bool)
    return dilated[y0 - ey0:y1 - ey0, x0 - ex0:x1 - ex0]


def _crack_count(
    source: np.ndarray,
    upper: np.ndarray,
    rotated_lower: np.ndarray,
    pivot: Sequence[float],
    contact_width: int,
    upper_edge_y: np.ndarray,
    upper_edge_x: np.ndarray,
) -> int:
    x0, x1, y0, y1 = _pivot_roi(pivot, contact_width, source.shape)
    if x1 <= x0 or y1 <= y0:
        return 0

    # Only a one-pixel halo around the ROI can contribute to a 3x3 dilation
    # inside it.  Top-edge extraction scans these columns over all rows to
    # preserve the old global-per-column semantics.  All boolean work below
    # is proportional to the local ROI (roughly 4*contact_width^2), not the
    # full image canvas; rotation itself is still a full-canvas OpenCV call.
    height, width = source.shape
    lower_edge_y, lower_edge_x = _top_edge_coordinates(
        rotated_lower,
        x0=max(0, x0 - 1),
        x1=min(width, x1 + 1),
    )
    lower_dilated_roi = _local_dilated_edge_roi(
        lower_edge_y, lower_edge_x, x0, x1, y0, y1, source.shape
    )
    upper_dilated_roi = _local_dilated_edge_roi(
        upper_edge_y, upper_edge_x, x0, x1, y0, y1, source.shape
    )

    source_roi = source[y0:y1, x0:x1]
    upper_roi = upper[y0:y1, x0:x1]
    lower_roi = rotated_lower[y0:y1, x0:x1]
    seam_roi = upper_dilated_roi | lower_dilated_roi
    missing = source_roi & ~(upper_roi | lower_roi) & seam_roi
    return int(missing.sum())


def _finite_or_none(value: Optional[float]) -> Optional[float]:
    if value is None or not math.isfinite(value):
        return None
    return float(value)


def _evaluate_with_context(
    joint_id: str,
    upper: np.ndarray,
    lower: np.ndarray,
    pivot: Sequence[float],
    source: np.ndarray,
    overlap_px: int,
    cut_y: int,
    contact_width: int,
) -> Dict[str, Any]:
    upper = _as_mask(upper)
    lower = _as_mask(lower)
    source = _as_mask(source)

    record = _base_record(
        joint_id, pivot, cut_y, contact_width, overlap_px, upper, lower
    )

    # Distance to the nearest upper-arm foreground pixel.  Zero is "on or
    # inside the upper mask"; positive values quantify the remaining gap.
    distance = cv2.distanceTransform(
        (~upper).astype(np.uint8), cv2.DIST_L2, 5
    )
    dilated_upper = _dilate_3x3(upper)
    interface = _interface_mask(lower)
    roi_x0, roi_x1, _, _ = _pivot_roi(pivot, contact_width, source.shape)
    upper_edge_y, upper_edge_x = _upper_contact_coordinates(
        upper,
        pivot[1],
        overlap_px,
        x0=max(0, roi_x0 - 1),
        x1=min(source.shape[1], roi_x1 + 1),
    )
    crack_limit = max(8.0, 0.001 * int(source.sum()))

    per_angle: Dict[int, Dict[str, Any]] = {}
    first_failure: Optional[Dict[str, Any]] = None

    for angle in ANGLES:
        rotated_lower = _rotate_nearest(lower, pivot, angle)
        rotated_interface = _rotate_nearest(interface, pivot, angle)

        if rotated_interface.any():
            interface_distances = distance[rotated_interface]
            gap95: Optional[float] = float(np.percentile(interface_distances, 95))
            gap_max: Optional[float] = float(np.max(interface_distances))
        else:
            gap95 = None
            gap_max = None

        interface_contact = bool((dilated_upper & rotated_interface).any())
        crack_px = _crack_count(
            source,
            upper,
            rotated_lower,
            pivot,
            contact_width,
            upper_edge_y,
            upper_edge_x,
        )

        failed_checks = []
        if gap95 is None or gap95 > _GAP95_MAX:
            failed_checks.append("gap95")
        if gap_max is None or gap_max > _GAP_MAX:
            failed_checks.append("gap_max")
        if not interface_contact:
            failed_checks.append("interface_contact")
        if crack_px > crack_limit:
            failed_checks.append("crack_px")

        first_check = failed_checks[0] if failed_checks else None
        row = {
            "gap95": _finite_or_none(gap95),
            "gap_max": _finite_or_none(gap_max),
            # Explicit pixel-suffixed aliases match the manifest contract.
            "gap95_px": _finite_or_none(gap95),
            "gap_max_px": _finite_or_none(gap_max),
            "interface_contact": interface_contact,
            "crack_px": int(crack_px),
            "crack_limit_px": float(crack_limit),
            "passed": not failed_checks,
            "reason_code": first_check,
            "failed_checks": failed_checks,
        }
        per_angle[int(angle)] = row
        if failed_checks and first_failure is None:
            first_failure = {
                "angle": int(angle),
                "reason_code": first_check,
                "failed_checks": list(failed_checks),
            }

    record["angles_tested"] = list(ANGLES)
    record["per_angle"] = per_angle

    valid_gap95 = [
        row["gap95"] for row in per_angle.values() if row["gap95"] is not None
    ]
    valid_gap_max = [
        row["gap_max"] for row in per_angle.values() if row["gap_max"] is not None
    ]
    record["gap95_px"] = max(valid_gap95) if valid_gap95 else None
    record["gap_max_px"] = max(valid_gap_max) if valid_gap_max else None
    record["crack_px"] = max(
        int(row["crack_px"]) for row in per_angle.values()
    )
    safe_angles = [
        abs(int(angle))
        for angle, row in per_angle.items()
        if row["passed"]
    ]
    record["max_observed_safe_angle"] = max(safe_angles) if safe_angles else None

    if first_failure is None:
        record["status"] = "passed"
        record["reason_code"] = None
        record["reason"] = None
        record["first_failure"] = None
    else:
        record["status"] = "rejected"
        # Stable top-level code for callers that only distinguish seam failure
        # from pivot failure.  The precise first failed check is also retained.
        record["reason_code"] = "seam_angle_failed"
        record["first_failure_reason"] = first_failure["reason_code"]
        record["first_failure"] = first_failure
        record["reason"] = (
            f"angle {first_failure['angle']} failed "
            f"{first_failure['reason_code']}"
        )

    return record


def evaluate_elbow(
    joint_id: str,
    upper: np.ndarray,
    lower: np.ndarray,
    pivot: Sequence[float],
    source_mask: np.ndarray,
    overlap_px: int = 0,
) -> Dict[str, Any]:
    """Evaluate all seven angles without modifying any input mask."""

    upper_mask, lower_mask, source = _validate_mask_triplet(
        upper, lower, source_mask
    )
    pivot = _validate_pivot(pivot, source.shape)
    try:
        overlap_value = float(overlap_px)
    except (TypeError, ValueError) as exc:
        raise ValueError("overlap_px must be a finite non-negative integer") from exc
    if (
        not math.isfinite(overlap_value)
        or overlap_value < 0
        or not overlap_value.is_integer()
    ):
        raise ValueError("overlap_px must be a finite non-negative integer")
    overlap = int(overlap_value)
    cut_y = _row_center(pivot[1])
    contact_width = _fallback_contact_width(source, lower_mask, pivot[1])
    return _evaluate_with_context(
        joint_id,
        upper_mask,
        lower_mask,
        pivot,
        source,
        overlap,
        cut_y,
        contact_width,
    )


def _validate_contact_width(width: Any) -> int:
    try:
        value = float(width)
    except (TypeError, ValueError) as exc:
        raise ValueError("contact_width must be a finite non-negative integer") from exc
    if (
        not math.isfinite(value)
        or value < 0
        or not value.is_integer()
    ):
        raise ValueError("contact_width must be a finite non-negative integer")
    return int(value)


def _lower_height(lower: np.ndarray) -> int:
    rows = np.flatnonzero(lower.any(axis=1))
    if rows.size == 0:
        return 0
    return int(rows[-1] - rows[0] + 1)


def plan_elbow_overlap(
    joint_id: str,
    source_mask: np.ndarray,
    upper: np.ndarray,
    lower: np.ndarray,
    cut_y: int,
    pivot: Optional[Sequence[float]] = None,
    contact_width: Optional[int] = None,
):
    """Find the smallest even upper-arm extension that passes every angle.

    Returns ``(upper, lower, record)``.  Both returned masks are copies; input
    masks are never modified.  If no legal contact center exists, the original
    segmentation is returned unchanged (by value) with a rejected record.
    """

    upper_original, lower_validated, source = _validate_mask_triplet(
        upper, lower, source_mask
    )
    lower_result = lower_validated.copy()
    upper_base = upper_original.copy()
    cut_value = _validate_cut_y(cut_y, source.shape[0])
    cut = _row_center(cut_value)

    needs_measurement = pivot is None or contact_width is None
    pivot_info = elbow_pivot(source, cut) if needs_measurement else None

    resolved_pivot = (
        None if pivot is None else _validate_pivot(pivot, source.shape)
    )
    resolved_width = (
        None if contact_width is None else _validate_contact_width(contact_width)
    )

    if pivot_info is not None:
        if resolved_pivot is None:
            resolved_pivot = pivot_info[0]
        if resolved_width is None:
            resolved_width = pivot_info[1]

    # Preserve a useful measured width (0..3) in the diagnostic record when
    # elbow_pivot rejects it, but never use it to bypass measurement failure.
    if resolved_width is None:
        resolved_width = _fallback_contact_width(
            source, lower_result, float(cut)
        )

    unavailable_reason = None
    if needs_measurement and pivot_info is None:
        unavailable_reason = "elbow_pivot_unavailable"
    elif resolved_pivot is None or resolved_width is None:
        unavailable_reason = "elbow_pivot_unavailable"
    elif resolved_width < _MIN_CONTACT_WIDTH:
        # Explicit overrides must not bypass the same minimum-contact gate.
        unavailable_reason = "elbow_pivot_unavailable"

    if unavailable_reason is not None:
        record = _base_record(
            joint_id,
            resolved_pivot,
            cut,
            resolved_width,
            0,
            upper_base,
            lower_result,
        )
        record["status"] = "rejected"
        record["reason_code"] = unavailable_reason
        record["reason"] = (
            "elbow contact has fewer than four distinct foreground columns"
        )
        return upper_base, lower_result, record

    assert resolved_pivot is not None
    assert resolved_width is not None

    lower_height = _lower_height(lower_result)
    raw_limit = min(0.25 * lower_height, 0.75 * resolved_width)
    delta_max = max(0, int(math.floor(raw_limit / 2.0)) * 2)

    zero_record: Optional[Dict[str, Any]] = None
    last_record: Optional[Dict[str, Any]] = None

    for delta in range(0, delta_max + 1, 2):
        candidate_upper = upper_base.copy()
        if delta:
            y0 = max(0, cut)
            y1 = min(source.shape[0], cut + delta)
            if y1 > y0:
                candidate_upper[y0:y1, :] |= source[y0:y1, :]

        record = _evaluate_with_context(
            joint_id,
            candidate_upper,
            lower_result,
            resolved_pivot,
            source,
            delta,
            cut,
            resolved_width,
        )
        record["delta_max_px"] = int(delta_max)
        if delta == 0:
            zero_record = record
        last_record = record
        if record["status"] == "passed":
            return candidate_upper, lower_result, record

    assert last_record is not None
    assert zero_record is not None
    zero_record["delta_max_px"] = int(delta_max)
    zero_record["overlap_exhausted"] = True
    zero_record["last_attempt"] = {
        "overlap_px": int(last_record["overlap_px"]),
        "status": last_record["status"],
        "first_failure": last_record.get("first_failure"),
    }
    # A rejected joint receives no overlap whitelist.  Returning the original
    # upper mask prevents an exploratory extension from becoming an
    # unexplained ordinary-layer overlap.  The primary record therefore
    # describes the returned delta=0 masks; last_attempt retains the largest
    # candidate's failure for diagnosis.
    return upper_base, lower_result, zero_record
