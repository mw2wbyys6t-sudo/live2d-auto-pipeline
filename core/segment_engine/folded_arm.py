"""Separate a raised forearm from a shoulder touching it in projection.

A horizontal cut through a folded silhouette incorrectly assigns both sides of
the wrist to different bones. Require a real hand contact, an independent
shoulder above the contact, and sustained in-image evidence for two materials.
All coordinates refer to original image samples. No new pixels are painted.
"""

from __future__ import annotations

import cv2
import numpy as np


def _material_edge(pixels, mask, start, stop, width, cuff_end):
    """Trace the interior sleeve edge with a smooth, bounded row-to-row path."""
    rows = mask[start:stop]
    outer = np.argmax(rows, axis=1)
    inner = rows.shape[1] - 1 - np.argmax(rows[:, ::-1], axis=1)
    if not rows.any(axis=1).all() or np.any(inner - outer < .72 * width):
        return None
    # Edge evidence uses RGB, so a chromatic seam can have constant luminance.
    # Test both a local outline and the contrast across a softly shaded edge.
    color = pixels[start:stop, :, :3].astype(np.float32)
    step = max(1, int(round(.035 * width)))
    def contrast(distance):
        diff = np.zeros(rows.shape, np.float32)
        diff[:, distance:-distance] = np.abs(
            color[:, 2 * distance:] - color[:, :-2 * distance]).mean(axis=2)
        return diff

    contrast_score = np.maximum(contrast(step), .75 * contrast(2 * step))
    x = np.arange(rows.shape[1])
    allowed = (rows & (x >= outer[:, None] + .63 * width)
               & (x <= outer[:, None] + 1.28 * width)
               & (x <= inner[:, None] - max(3, .085 * width)))
    if not allowed.any(axis=1).all():
        return None
    # Keep one path through uncertain lace/texture rows instead of independently
    # picking each local maximum. Use an explicit backpointer for a global fit.
    score = np.minimum(contrast_score / 65, 1.5) - .5 * np.abs(
        (x - outer[:, None]) / width - 1.)
    score[~allowed] = -np.inf
    score[0] -= np.abs(x - cuff_end) / max(1, width * .10)
    stride = max(1, int(round(width * .045)))
    shifts = np.arange(-stride, stride+1)
    predecessors = x + shifts[:, None]
    valid = (predecessors >= 0) & (predecessors < len(x))
    predecessors = predecessors.clip(0, len(x)-1)
    parent = np.zeros(rows.shape, np.int32)
    for i in range(1, len(rows)):
        choices = score[i-1][predecessors] - np.abs(shifts[:, None]) * .36 / stride
        choices[~valid] = -np.inf
        parent[i] = predecessors[np.argmax(choices, axis=0), x]
        score[i] += choices.max(axis=0)
    if not np.isfinite(score[-1]).any():
        return None
    edge = np.zeros(len(rows), np.int32)
    edge[-1] = np.argmax(score[-1])
    for i in range(len(rows)-1, 0, -1):
        edge[i-1] = parent[i, edge[i]]
    support = contrast_score[np.arange(len(rows)), edge] >= 25.
    # A cuff decoration alone is insufficient. Require repeated evidence in
    # both halves of the forearm and a seam that begins near the contact.
    if (abs(edge[0] - cuff_end) > .24 * width or support.mean() < .57
            or min(chunk.mean() for chunk in np.array_split(support, 2)) < .35):
        return None
    # Suppress quantized jumps where the seam crosses a second (e.g. lace)
    # contour. Filter only within the supported edge corridor.
    sigma = max(1., .070 * width)
    smooth = cv2.GaussianBlur(edge.astype(np.float32)[:, None], (1, 0),
                              sigma, borderType=cv2.BORDER_REPLICATE).ravel()
    edge = np.rint(smooth).astype(np.int32)
    # The complete direct wrist contact belongs to the forearm, including
    # contour samples. Blend back to the traced boundary over a short distance.
    n = min(len(edge), max(2, int(round(.27 * width))))
    edge[:n] += np.rint(np.linspace(max(0, cuff_end - edge[0]), 0, n)).astype(np.int32)
    return edge, float(support.mean())


def partition_folded_arm(arm, hand, image, *, foreground=None):
    """Return upper, lower, JSON evidence or None for unsupported geometry."""
    if hand is None or image is None:
        return None
    source = np.asarray(arm, dtype=bool)
    hand = np.asarray(hand, dtype=bool)
    image = np.asarray(image)
    if (source.ndim != 2 or source.shape != hand.shape or image.ndim != 3
            or image.shape[:2] != source.shape or image.shape[2] < 3):
        return None
    ys, xs = np.nonzero(source)
    hand_y = np.nonzero(hand)[0]
    if len(ys) < 300 or len(hand_y) < 40:
        return None
    top, bottom = int(ys.min()), int(ys.max())
    height = bottom - top + 1
    if (height < 40 or np.median(hand_y) > top + .15 * height
            or np.percentile(hand_y, 5) > top - .05 * height):
        return None
    # Look only at direct *downward* contact. A hand lying alongside a sleeve
    # may touch it vertically without having a lower wrist interface there.
    contact = source[1:] & hand[:-1]
    y = int(np.argmax(contact.sum(axis=1))) + 1
    if not top + .07 * height < y < top + .43 * height:
        return None
    touched = np.flatnonzero(contact[y-1])
    if len(touched) < max(8, .08 * height):
        return None
    runs = np.split(touched, np.flatnonzero(np.diff(touched) > 1) + 1)
    cuff = max(runs, key=len)
    width = len(cuff)
    if not max(8, .08 * height) <= width <= .45 * height:
        return None
    shoulder_y, shoulder_x = np.nonzero(source[top:y])
    if len(shoulder_x) < max(24, .12 * width**2):
        return None
    shoulder = float(np.median(shoulder_x))
    wrist = float(np.median(cuff))
    if not .56 * width <= abs(shoulder - wrist) <= 2.5 * width:
        return None
    # Work in a crop with shoulder to the right. This is symmetric under
    # horizontal reflection and independent of anatomical naming conventions.
    direction = 1 if shoulder > wrist else -1
    x0 = int(xs.min()) if direction == 1 else int(xs.max())
    indices = np.arange(x0, int(xs.max() if direction == 1 else xs.min()) + direction, direction)
    crop = source[top:bottom+1, :][:, indices]
    pixels = image[top:bottom+1, :][:, indices]
    cuff_end = int(np.max((cuff - x0) * direction))
    wrist_y = y - top
    # Estimate the bend at the distal end of the broad, two-material section.
    # Ignore thin tails from a crossed sleeve by using robust row support.
    spans = crop.sum(axis=1)
    broad = np.flatnonzero(spans >= .85 * width)
    if not len(broad):
        return None
    elbow_y = int(broad[-1] - round(.55 * width))
    if elbow_y - wrist_y < max(12, 1.35 * width):
        return None
    traced = _material_edge(pixels, crop, wrist_y, elbow_y + 1, width, cuff_end)
    if traced is None:
        return None
    edge, support = traced
    xx = np.arange(crop.shape[1])
    yy = np.arange(height)[:, None]
    elbow_x = int(round(np.median(np.flatnonzero(crop[elbow_y]))))
    radius = max(3, int(round(.48 * width)))
    disk = (xx - elbow_x)**2 + (yy - elbow_y)**2 <= radius**2
    opaque = pixels[:, :, 3] == 255 if pixels.shape[2] >= 4 else True
    shared = disk & crop & opaque
    if int(shared.sum()) < .80 * np.pi * radius**2:
        return None
    forearm = np.zeros_like(crop)
    forearm[wrist_y:elbow_y+1] = xx <= edge[:, None]
    forearm[elbow_y+1:] = True
    upper = np.zeros_like(source)
    lower = np.zeros_like(source)
    upper[top:bottom+1, :][:, indices] = crop & (~forearm | shared)
    lower[top:bottom+1, :][:, indices] = crop & (forearm | shared)
    # Existing foreground texels may already occlude a completed shirt behind
    # the elbow. Never send them behind the torso when extending the forearm.
    if foreground is not None:
        foreground = np.asarray(foreground, dtype=bool)
        if foreground.shape != source.shape or np.any(foreground & ~source):
            return None
        if foreground[:y].any():
            return None
        lower |= foreground
        if image.shape[2] >= 4:
            upper &= ~(lower & (image[:, :, 3] != 255))
    if not lower[y, cuff].all() or upper[y, cuff].any():
        return None
    for material in (upper, lower):
        count, _, components, _ = cv2.connectedComponentsWithStats(
            material.astype(np.uint8), connectivity=8)
        if count <= 1 or components[1:, cv2.CC_STAT_AREA].max() < .985 * material.sum():
            return None
    proof = {
        "method": "folded_cuff_material_edge",
        "wrist_contact": [wrist, y],
        "wrist_contact_width": width,
        "shoulder_sample": [shoulder, float(top + np.median(shoulder_y))],
        "elbow": [int(x0 + direction * elbow_x), top + elbow_y],
        "overlap_radius_px": radius,
        "material_edge_support": round(support, 5),
        "shared_opaque_pixels": int((upper & lower).sum()),
        "source_pixels": int(source.sum()),
    }
    return upper, lower, proof


def evaluate_folded_elbow(joint_id, upper, lower, source, material):
    """Check both rotated materials at the actual shared elbow cap.

    A hanging forearm starts at its elbow. In this pose its top edge is the
    wrist, so measuring that edge against the shoulder reports the wrong seam.
    Sample the entire evidenced cap, using the same gap limits as joint_seam.
    This diagnostic deliberately makes no claim about the occluded upper arm.
    """
    from core.segment_engine.joint_seam import (
        ANGLES, _base_record, _GAP95_MAX, _GAP_MAX,
    )

    x, y = material["elbow"]
    r = material["overlap_radius_px"]
    record = _base_record(joint_id, (x, y), y, 2 * r + 1, r, upper, lower)
    record["method"] = "folded_elbow_cap_rotation_scan"
    record["folded_material"] = material
    record["review_required"] = True
    # Crop with a full radius of padding so rotation cannot clip the cap.
    margin = r * 2 + 2
    left, top = max(0, x - margin), max(0, y - margin)
    roi = np.s_[top:y + margin + 1, left:x + margin + 1]
    upper_roi, lower_roi = upper[roi], lower[roi]
    center = (int(x - left), int(y - top))
    h, w = upper_roi.shape
    yy, xx = np.ogrid[:h, :w]
    disk = (xx - center[0])**2 + (yy - center[1])**2 <= r**2
    n = int(disk.sum())
    angles = sorted({*ANGLES, -135, -90, -60, 60, 90, 135})
    per_angle = {}
    failures = []
    to_upper = cv2.distanceTransform((~upper_roi).astype(np.uint8), cv2.DIST_L2, 5)
    for angle in angles:
        matrix = cv2.getRotationMatrix2D(center, float(angle), 1.)
        moved = cv2.warpAffine(lower_roi.astype(np.uint8), matrix, (w, h),
                               flags=cv2.INTER_NEAREST).astype(bool)
        to_lower = cv2.distanceTransform((~moved).astype(np.uint8), cv2.DIST_L2, 5)
        distances = np.maximum(to_upper[disk], to_lower[disk])
        gap95 = float(np.percentile(distances, 95))
        gap_max = float(distances.max())
        shared = int((disk & upper_roi & moved).sum())
        cracks = int((disk & source[roi] & ~(upper_roi | moved)).sum())
        checks = []
        if shared < .9 * n:
            checks.append("interface_contact")
        if gap95 > _GAP95_MAX:
            checks.append("gap95")
        if gap_max > _GAP_MAX:
            checks.append("gap_max")
        if cracks > max(1, .001 * n):
            checks.append("crack_px")
        per_angle[angle] = {
            "gap95": gap95, "gap95_px": gap95,
            "gap_max": gap_max, "gap_max_px": gap_max,
            "interface_contact": shared >= .9 * n,
            "shared_cap_pixels": shared, "cap_pixels": n,
            "crack_px": cracks, "crack_limit_px": max(1, .001 * n),
            "passed": not checks, "failed_checks": checks,
            "reason_code": checks[0] if checks else None,
        }
        if checks:
            failures.append({"angle": angle, "reason_code": checks[0], "failed_checks": checks})
    record.update(
        angles_tested=angles, per_angle=per_angle,
        gap95_px=max(v["gap95"] for v in per_angle.values()),
        gap_max_px=max(v["gap_max"] for v in per_angle.values()),
        crack_px=max(v["crack_px"] for v in per_angle.values()),
        max_observed_safe_angle=max((abs(a) for a, v in per_angle.items() if v["passed"]), default=None),
        status="rejected" if failures else "passed",
        first_failure=failures[0] if failures else None,
        reason_code="seam_angle_failed" if failures else None,
        reason="折臂肘部接缝旋转检查未通过" if failures else None,
    )
    return record
