from __future__ import annotations

from typing import Dict, Optional, Sequence, Tuple

import cv2
import numpy as np

from core.segment_engine.joint_seam import elbow_pivot


def _contact_axis(back: np.ndarray, front: np.ndarray):
    contact = back & cv2.dilate(
        front.astype(np.uint8), np.ones((3, 3), np.uint8)
    ).astype(bool)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(
        contact.astype(np.uint8), 8
    )
    if count <= 1:
        return None
    component = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    ys, xs = np.where(labels == component)
    if len(xs) < 4:
        return None
    points = np.column_stack((xs, ys)).astype(float)
    center = np.median(points, axis=0)
    covariance = np.cov(points, rowvar=False)
    values, vectors = np.linalg.eigh(covariance)
    if values[-1] <= 0 or values[0] > 0.25 * values[-1]:
        return None
    tangent = vectors[:, -1]
    width = float(np.ptp(points @ tangent) + 1.0)
    if abs(tangent[0]) > 0.95:
        measured = elbow_pivot(contact, float(center[1]))
        if measured is not None:
            pivot, width = measured
            center = np.asarray(pivot)
    if width < 4:
        return None
    return center, float(width)


def postprocess_masks(
    part_masks: Dict[str, np.ndarray],
    draw_order: Sequence[str],
    amodal_parts: Sequence[str],
    originals: Optional[Dict[str, np.ndarray]] = None,
    joint_records: Optional[Dict[str, Dict]] = None,
    skeleton_evidence: Optional[Dict] = None,
    domain_masks: Optional[Dict[str, np.ndarray]] = None,
    foreground: Optional[np.ndarray] = None,
) -> Tuple[Dict[str, np.ndarray], Dict[str, np.ndarray], Dict[str, Dict]]:
    masks = {name: np.asarray(mask, dtype=bool).copy()
             for name, mask in part_masks.items()}
    if not masks:
        return {}, {}, {}
    shape = next(iter(masks.values())).shape
    if len(shape) != 2 or min(shape) == 0:
        raise ValueError("part masks must be non-empty 2D arrays")
    if any(mask.shape != shape for mask in masks.values()):
        raise ValueError("part masks must have the same shape")
    sources = {name: mask.copy() for name, mask in masks.items()} if originals is None else {
        name: np.asarray(mask, dtype=bool) for name, mask in originals.items()
    }
    if any(mask.shape != shape for mask in sources.values()):
        raise ValueError("original masks must match part masks")
    ordered = [name for name in draw_order if name in masks]
    ordered += sorted(set(masks) - set(ordered))
    positions = {name: index for index, name in enumerate(ordered)}
    fills = {name: np.zeros(shape, dtype=bool) for name in masks}
    evidence = {name: {
        "method": "z_order_local_inset", "excluded_pixels": 0,
        "inferred_pixels": 0, "joints": [], "occluders": [],
        "domain_sources": [], "degradation": "no_local_occlusion_evidence",
    } for name in masks}
    domains = [name for name in masks if
               name.startswith(("sleeve_", "cuff_", "skirt"))
               or name in ("clothes_bottom", "bottomwear", "bottomwear_front", "bottomwear_back")]
    protected = np.zeros(shape, dtype=bool)
    for name in domains:
        protected |= sources.get(name, masks[name])
    for name, domain_mask in (domain_masks or {}).items():
        array = np.asarray(domain_mask, dtype=bool)
        if array.shape != shape:
            raise ValueError("domain masks must match part masks")
        if name.startswith(("sleeve_", "cuff_", "skirt")) or name in ("clothes_bottom", "bottomwear", "bottomwear_front", "bottomwear_back"):
            sources[name] = array
            protected |= array
            if name not in domains:
                domains.append(name)
    yy, xx = np.ogrid[:shape[0], :shape[1]]
    silhouette = None if foreground is None else np.asarray(foreground, dtype=bool)
    if silhouette is not None and silhouette.shape != shape:
        raise ValueError("foreground must match part masks")
    for name, mask in masks.items():
        excluded = np.zeros(shape, dtype=bool)
        if silhouette is not None:
            excluded |= mask & ~silhouette
        masks[name] &= ~excluded
        evidence[name]["ownership_excluded_pixels"] = int(excluded.sum())
        evidence[name]["silhouette_excluded_pixels"] = int((excluded & ~silhouette).sum()) if silhouette is not None else 0
    explicit = skeleton_evidence if isinstance(skeleton_evidence, dict) else {}
    trusted = (explicit.get("status") == "passed" and bool(explicit.get("source"))
               and explicit.get("image_size") == [shape[1], shape[0]])
    supplied_joints = explicit.get("joints", {}) if trusted else {}
    joint_records = {**(supplied_joints if isinstance(supplied_joints, dict) else {}),
                     **(joint_records or {})}
    joint_records = {name: record for name, record in joint_records.items()
                     if isinstance(record, dict)}
    trusted_domains = np.zeros(shape, dtype=bool)
    domain_proofs = []
    inferred_proofs = []
    inferred_domains = np.zeros(shape, dtype=bool)
    supplied_domains = explicit.get("domains", {}) if trusted else {}
    for name, domain in (supplied_domains if isinstance(supplied_domains, dict) else {}).items():
        if name not in domains or not isinstance(domain, dict):
            continue
        try:
            points = np.asarray([domain["start"], domain["end"]], dtype=float)
            radius = float(domain["radius_px"])
        except (KeyError, TypeError, ValueError):
            continue
        if (points.shape != (2, 2) or not np.isfinite(points).all()
                or not np.isfinite(radius) or radius <= 0
                or (points < 0).any() or (points >= [shape[1], shape[0]]).any()):
            continue
        vector = points[1] - points[0]
        length_sq = float(vector @ vector)
        if length_sq <= 0 or radius > np.sqrt(length_sq):
            continue
        projection = np.clip(((xx - points[0, 0]) * vector[0]
                              + (yy - points[0, 1]) * vector[1]) / length_sq, 0, 1)
        capsule = ((xx - points[0, 0] - projection * vector[0]) ** 2
                   + (yy - points[0, 1] - projection * vector[1]) ** 2 <= radius ** 2)
        interior = cv2.erode(sources[name].astype(np.uint8),
                             np.ones((3, 3), np.uint8)).astype(bool)
        domain_mask = capsule & interior
        for record in (joint_records or {}).values():
            if record.get("status") != "passed" or name not in (record.get("upper_layer"), record.get("lower_layer")):
                continue
            try:
                pivot = np.asarray(record["pivot"], dtype=float)
                width = float(record.get("local_width_px", radius * 2))
            except (KeyError, TypeError, ValueError):
                continue
            if pivot.shape == (2,) and np.isfinite(pivot).all() and np.isfinite(width) and 0 < width <= radius * 4:
                domain_mask &= (xx - pivot[0]) ** 2 + (yy - pivot[1]) ** 2 > (width * 0.55) ** 2
        trusted_domains |= domain_mask
        domain_proofs.append(name)
    for name in domains:
        if name in domain_proofs or name not in sources:
            continue
        interior = cv2.erode(sources[name].astype(np.uint8),
                             np.ones((3, 3), np.uint8)).astype(bool)
        ys, xs = np.where(interior)
        if len(xs) < 64:
            continue
        points = np.column_stack((xs, ys)).astype(float)
        center = np.median(points, axis=0)
        values, vectors = np.linalg.eigh(np.cov(points, rowvar=False))
        if values[0] <= 0 or values[1] < 2 * values[0]:
            continue
        axis = vectors[:, 1]
        projection = (points - center) @ axis
        start, end = np.percentile(projection, [20, 80])
        radius = min(float(np.sqrt(values[0]) * 0.5), float((end - start) * 0.25))
        if radius < 2 or end <= start:
            continue
        along = (xx - center[0]) * axis[0] + (yy - center[1]) * axis[1]
        across = (xx - center[0]) * axis[1] - (yy - center[1]) * axis[0]
        inferred_domains |= interior & (along >= start) & (along <= end) & (np.abs(across) <= radius)
        inferred_proofs.append({"part": name, "method": "mask_pca_interior",
                                "status": "inferred", "landmark_verified": False,
                                "applied": True, "degradation": "inferred_garment_interior",
                                "source_parts": [name], "center": center.tolist(),
                                "axis": axis.tolist(), "range": [float(start), float(end)],
                                "radius_px": radius, "eigenvalues": values.tolist()})
    hair_names = {name for name in masks if name == "hair" or name.startswith("hair_back")}
    for name in hair_names:
        original = sources.get(name, masks[name])
        source_excluded = masks[name] & original & (trusted_domains | inferred_domains)
        excluded = masks[name] & ((protected & ~original) | trusted_domains | inferred_domains)
        inferred_excluded = int((masks[name] & inferred_domains).sum())
        masks[name] &= ~excluded
        evidence[name]["excluded_pixels"] = int(excluded.sum())
        evidence[name]["domain_sources"] = list(domains)
        evidence[name]["source_excluded_pixels"] = int(source_excluded.sum())
        evidence[name]["trusted_domain_sources"] = domain_proofs
        evidence[name]["inferred_domains"] = inferred_proofs
        evidence[name]["inferred_domain_excluded_pixels"] = inferred_excluded
        evidence[name]["skeleton_source"] = explicit.get("source") if trusted else None
        evidence[name]["source_exclusion_degradation"] = None if domain_proofs else "anatomical_skeleton_unavailable"
    pairs = [("neck", "neck", name) for name in ("clothes_top", "topwear", "collar")]
    for side in ("L", "R"):
        pairs.extend([
            ("shoulder", f"sleeve_{side}", f"arm_upper_{side}"),
            ("shoulder", f"sleeve_{side}", f"arm_{side}"),
            ("shoulder", "clothes_top", f"arm_upper_{side}"),
            ("shoulder", "topwear", f"arm_upper_{side}"),
            ("elbow", f"arm_upper_{side}", f"arm_lower_{side}"),
            ("knee", f"thigh_{side}", f"calf_{side}"),
        ])
        pairs.extend(("hip", garment, f"thigh_{side}") for garment in
                     ("skirt", "skirt_front", "clothes_bottom", "bottomwear"))
    joint_bands: Dict[Tuple[str, str], np.ndarray] = {}
    for kind, first, second in pairs:
        if first not in masks or second not in masks:
            continue
        back, front = sorted((first, second), key=positions.get)
        if kind == "elbow" and (masks[back] & masks[front]).any() and any(
            record.get("status") == "passed"
            and {record.get("upper_layer"), record.get("lower_layer")} == {back, front}
            for record in (joint_records or {}).values()
        ):
            evidence[back]["preserved_joint_seam"] = True
            continue
        contact = _contact_axis(sources.get(back, masks[back]), sources.get(front, masks[front]))
        if kind == "neck" and back == "neck" and (contact is None or (
                skeleton_evidence is None and "face" in sources
                and contact[1] < 0.5 * (np.ptp(np.where(sources.get("neck", masks["neck"]))[1]) + 1))):
            neck_y, neck_x = np.where(sources.get("neck", masks["neck"]))
            near = cv2.dilate(sources.get(front, masks[front]).astype(np.uint8),
                              np.ones((7, 7), np.uint8)).astype(bool)
            bottom = sources.get("neck", masks["neck"]) & near
            if len(neck_y):
                bottom &= yy >= neck_y.min() + 0.75 * np.ptp(neck_y)
            by, bx = np.where(bottom)
            if len(bx) >= 4:
                contact = (np.array([float(np.median(bx)), float(by.max())]),
                           float(np.ptp(neck_x) + 1))
        if contact is None:
            continue
        center, width = contact
        if kind == "neck":
            neck_y, neck_x = np.where(sources.get("neck", masks["neck"]))
            if (back != "neck" or not len(neck_y)
                    or center[1] < neck_y.min() + 0.75 * np.ptp(neck_y)
                    or width < 0.5 * (np.ptp(neck_x) + 1)):
                continue
        pivot_source = "mask_contact_axis"
        for record in (joint_records or {}).values():
            if {record.get("upper_layer"), record.get("lower_layer")} != {back, front}:
                continue
            pivot = record.get("pivot")
            if record.get("status") == "passed" and pivot is not None:
                candidate = np.asarray(pivot, dtype=float)
                if candidate.shape == (2,) and np.isfinite(candidate).all() and np.linalg.norm(candidate - center) <= width * 0.55:
                    center = candidate
                    pivot_source = "joint_seam"
        radius = width * 0.55
        arc = (xx - center[0]) ** 2 + (yy - center[1]) ** 2 <= radius ** 2
        if kind == "neck":
            arc &= yy >= center[1]
            clavicle = explicit.get("clavicle") if trusted else None
            if clavicle is None and "face" in sources:
                face_y, face_x = np.where(sources["face"])
                if len(face_y) and float(np.median(face_y)) < center[1]:
                    neck_width = float(np.ptp(neck_x) + 1)
                    target_y = min(shape[0] - 1, int(np.ceil(center[1] + neck_width * 0.65)))
                    clavicle = {
                        "point": [float(center[0]), float(center[1] + neck_width * 0.45)],
                        "below_px": max(1.0, neck_width * 0.2),
                        "chest_polygon": [[max(0, center[0] - neck_width), center[1]],
                                          [min(shape[1] - 1, center[0] + neck_width), center[1]],
                                          [min(shape[1] - 1, center[0] + neck_width), target_y],
                                          [max(0, center[0] - neck_width), target_y]],
                    }
                    evidence[back]["clavicle_inference"] = {
                        "method": "face_neck_contact_geometry", "status": "inferred", "confidence": 0.3,
                        "anatomical_landmark_verified": False,
                        "source_parts": ["face", "neck", front],
                    }
            if isinstance(clavicle, dict):
                try:
                    point = np.asarray(clavicle["point"], dtype=float)
                    polygon = np.asarray(clavicle["chest_polygon"], dtype=float)
                    below = float(clavicle["below_px"])
                except (KeyError, TypeError, ValueError):
                    point, polygon, below = np.array([]), np.array([]), 0.0
                if (point.shape == (2,) and polygon.ndim == 2 and polygon.shape[1] == 2
                        and len(polygon) >= 3 and np.isfinite(point).all()
                        and np.isfinite(polygon).all() and np.isfinite(below) and below >= 1
                        and (point >= 0).all() and (point < [shape[1], shape[0]]).all()
                        and (polygon >= 0).all() and (polygon < [shape[1], shape[0]]).all()
                        and point[1] >= center[1] and point[1] + below < shape[0]):
                    target = np.array([point[0], np.ceil(point[1] + below)])
                    chest = np.zeros(shape, np.uint8)
                    cv2.fillPoly(chest, [np.rint(polygon).astype(np.int32)], 1)
                    travel = target - center
                    length_sq = float(travel @ travel)
                    projection = np.clip(((xx - center[0]) * travel[0]
                                          + (yy - center[1]) * travel[1]) / max(length_sq, 1), 0, 1)
                    arc = (((xx - center[0] - projection * travel[0]) ** 2
                            + (yy - center[1] - projection * travel[1]) ** 2 <= radius ** 2)
                           & (yy >= center[1]) & (yy <= target[1]) & chest.astype(bool))
                    evidence[back]["clavicle_target"] = target.tolist()
                    evidence[back]["skeleton_source"] = explicit.get("source", "face_neck_contact_geometry")
                    for chest_name in ("clothes_top", "topwear", "collar"):
                        if chest_name in positions and positions[chest_name] > positions[back]:
                            joint_bands[(back, chest_name)] = arc
        joint_bands[(back, front)] = arc
        evidence[back]["joints"].append({
            "kind": kind, "pivot": center.tolist(),
            "pivot_source": pivot_source, "local_width_px": width,
            "radius_px": radius, "front_layer": front,
        })
    for index, name in enumerate(ordered):
        mask = masks[name]
        distance = cv2.distanceTransform((~mask).astype(np.uint8), cv2.DIST_L2, 5)
        for front_name in ordered[index + 1:]:
            arc = joint_bands.get((name, front_name))
            if arc is None and name not in hair_names:
                continue
            if arc is None and name not in amodal_parts:
                continue
            front = masks[front_name]
            interior = cv2.erode(front.astype(np.uint8), np.ones((3, 3), np.uint8),
                                 borderType=cv2.BORDER_CONSTANT, borderValue=0).astype(bool)
            if name == "neck" and "clavicle_target" in evidence[name]:
                interior = front
            band = arc if arc is not None else distance <= 3.0
            if name != "neck":
                band = band & (distance <= 3.0)
            if name == "neck" and "clavicle_target" in evidence[name] and arc is None:
                continue
            addition = band & interior & ~mask
            if name in hair_names:
                addition &= ~protected
                if silhouette is not None:
                    addition &= silhouette
            if name.startswith(("leg_", "thigh_", "calf_", "sock_")):
                addition &= ~protected
            if addition.any():
                fills[name] |= addition
                evidence[name]["occluders"].append(front_name)
        evidence[name]["inferred_pixels"] = int(fills[name].sum())
        if fills[name].any():
            evidence[name]["degradation"] = None
        if name == "neck":
            evidence[name]["degradation"] = "clavicle_landmark_unavailable"
            evidence[name]["clavicle_extension_verified"] = False
            target = evidence[name].get("clavicle_target")
            if target is not None:
                connected = mask | fills[name]
                _, labels = cv2.connectedComponents(connected.astype(np.uint8), 8)
                source_labels = np.unique(labels[mask])
                fills[name] &= np.isin(labels, source_labels[source_labels > 0])
                reached = bool(fills[name][int(target[1]), int(round(target[0]))])
                evidence[name]["clavicle_extension_verified"] = reached and "clavicle_inference" not in evidence[name]
                evidence[name]["clavicle_extension_status"] = "inferred" if "clavicle_inference" in evidence[name] else "verified" if reached else "failed"
                evidence[name]["target_validation"] = {
                    "connected_target_reached": reached,
                    "anatomical_landmark_verified": False,
                }
                if not reached:
                    evidence[name]["degradation"] = "clavicle_target_outside_connected_chest_occlusion"
                elif "clavicle_inference" in evidence[name]:
                    evidence[name]["degradation"] = "inferred_clavicle_low_confidence"
                else:
                    evidence[name]["degradation"] = None
                evidence[name]["inferred_pixels"] = int(fills[name].sum())
    return masks, fills, evidence
