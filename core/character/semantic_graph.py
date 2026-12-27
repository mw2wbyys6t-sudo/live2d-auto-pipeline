"""Shared, evidence-preserving character structure for production and editing."""
from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any

SCHEMA_VERSION = "1.0"


def image_to_local(point, canvas):
    return [float(point[0]) - canvas[0] / 2, float(point[1]) - canvas[1] / 2]


def local_to_image(point, canvas):
    return [float(point[0]) + canvas[0] / 2, float(point[1]) + canvas[1] / 2]


def physical_to_canvas(point, window_origin, physical_size, canvas, fit):
    if min(*physical_size, *canvas, fit) <= 0:
        raise ValueError("Coordinate extents and scale must be positive")
    # Both cursor and window origin must use physical desktop pixels.
    # Their ratio is independent of per-monitor DPI and negative screen origins.
    local = [(point[i] - window_origin[i] - physical_size[i] / 2) / fit for i in range(2)]
    return local_to_image(local, canvas)


def _finite(value):
    return float(value) if isinstance(value, (int, float)) and math.isfinite(value) else None


def _family(name: str) -> str:
    for family, pattern in (
        ("eyes", r"^(eye|iris|irides|pupil|lash)"),
        ("brows", r"^(brow|eyebrow)"), ("mouth", r"^(mouth|lip|tooth|teeth|tongue)"),
        ("hair", r"^(hair|bang)"), ("head", r"^(face|nose|ear|head)"),
        ("neck", r"^neck"), ("clothing", r"^(collar|clothes|cuff|sleeve|skirt|belt|ribbon|bow)"),
        ("arms", r"^(arm|shoulder|hand|finger)"), ("legs", r"^(thigh|calf|leg|foot|shoe|boot|sock)"),
        ("body", r"^(torso|body|waist|hip|chest)"),
        ("special", r"^(tail|wing|horn|antenna)"),
    ):
        if re.search(pattern, name, re.I):
            return family
    return "unclassified"


def build_graph(manifest: dict[str, Any]) -> dict:
    canvas = manifest.get("canvas") or {}
    if isinstance(canvas, dict):
        width, height = canvas.get("width", 0), canvas.get("height", 0)
    else:
        width, height = canvas[:2]
    if not isinstance(width, (int, float)) or not isinstance(height, (int, float)) or min(width, height) <= 0:
        raise ValueError("Semantic graph requires a valid canvas")
    layers = manifest.get("layers") or []
    ids = {item["id"] for item in layers}
    if len(ids) != len(layers):
        raise ValueError("Duplicate semantic part IDs")
    families = {item["id"]: _family(item["id"]) for item in layers}

    def first(*names):
        return next((name for name in names if name in ids), None)

    nodes = []
    for entry in layers:
        name = entry["id"]
        side = entry.get("side")
        if not side:
            match = re.search(r"(?:_|-)([LR])(?:_|$)", name, re.I)
            side = match[1].upper() if match else None
        family = families[name]
        parent = None
        if family in ("eyes", "brows", "mouth", "hair", "head"):
            parent = first("face", "head", "neck", "body", "torso", "clothes_top")
        elif family in ("arms", "legs") and side:
            if name.startswith(("arm_lower", "hand")):
                parent = first(f"arm_upper_{side}", f"arm_{side}", "body", "clothes_top")
            elif name.startswith(("calf", "foot", "boot", "shoe")):
                parent = first(f"thigh_{side}", f"leg_{side}", "body", "clothes_bottom")
            else:
                parent = first("body", "torso", "clothes_top", "clothes_bottom")
        else:
            parent = first("body", "torso")
        if parent == name:
            parent = None
        bbox = entry.get("bbox")
        pivot = None
        if bbox and len(bbox) == 4 and all(_finite(n) is not None for n in bbox):
            pivot = [(bbox[0] + bbox[2]) / 2, float(bbox[1])]
        nodes.append({
            "id": name, "name": entry.get("name_zh") or name,
            "category": family, "side": side, "parent": parent,
            "hierarchy_evidence": "semantic_policy",
            "image_bbox_inclusive": bbox,
            "local_bbox": [bbox[0] - width / 2, bbox[1] - height / 2,
                           bbox[2] - width / 2, bbox[3] - height / 2] if bbox else None,
            "alpha": entry.get("file"), "masks": entry.get("masks") or {},
            "observed_pixels": max(0, int(entry.get("pixel_count") or 0) - int(entry.get("completed_pixels") or 0)),
            "inferred_pixels": int(entry.get("completed_pixels") or 0),
            "hidden_extent": "unknown" if not entry.get("amodal_completed") else "estimated",
            "occluded_by": [other for other in entry.get("occluded_by", []) if other in ids],
            "draw_order": entry.get("z"),
            "pivot_candidate": pivot, "pivot_evidence": "alpha_bbox_top" if pivot else "unavailable",
            "joint_id": entry.get("joint_id"), "depth": _finite(entry.get("depth")),
            "rigidity": "flexible" if family in ("hair", "clothing", "special") else "unspecified",
            "evidence": entry.get("segmentation_evidence") or {},
            "provenance": entry.get("provenance", "unknown"),
            "confidence": _finite(entry.get("confidence")),
            "quality": {"status": entry.get("status", "unknown"),
                        "warnings": entry.get("split_warnings") or [],
                        "completion": entry.get("completion_info")},
            "rig": {"meshes": [], "deformers": [], "parameters": []},
        })
    # Existing manifests can contain mutually referring broad body categories.
    # Break structural cycles without changing the draw order or image data.
    parents = {n["id"]: n["parent"] for n in nodes}
    for node in nodes:
        seen, current = {node["id"]}, node["parent"]
        while current:
            if current in seen:
                node["parent"] = None
                node["hierarchy_evidence"] = "cycle_removed"
                break
            seen.add(current)
            current = parents.get(current)
    return {
        "schema_version": SCHEMA_VERSION,
        "coordinate_system": {"image_origin": "top_left", "image_y": "down",
                              "canvas": [width, height], "local_origin": "canvas_center",
                              "bbox_end": "inclusive", "texture_space": "atlas_uv"},
        "nodes": nodes, "joints": manifest.get("joints") or {},
        "capabilities": {"state": "requires_rig", "parameters": []},
        "quality_ready": manifest.get("quality_ready") is True,
    }


def link_rig(graph: dict, bindings: dict) -> dict:
    """Attach actual binding relationships, without inventing missing controls."""
    import copy
    result = copy.deepcopy(graph)
    deformers = {d["id"]: d for d in bindings.get("deformers", [])}
    params = set()
    for node in result["nodes"]:
        linked, parents, axes = [], set(), set()
        for mesh in bindings.get("meshes", []):
            if mesh.get("id") not in (node["id"], "ArtMesh_" + node["id"]):
                continue
            linked.append(mesh["id"])
            axes.update(a[0] for a in (mesh.get("axes") or (mesh.get("keyforms") or {}).get("axes", [])))
            parent = mesh.get("deformer")
            while parent and parent not in parents:
                parents.add(parent)
                deformer = deformers.get(parent, {})
                axes.update(a[0] for a in (deformer.get("axes") or (deformer.get("keyforms") or {}).get("axes", [])))
                parent = deformer.get("parent")
        node["rig"] = {"meshes": linked, "deformers": sorted(parents), "parameters": sorted(axes)}
        params.update(axes)
    result["capabilities"] = {"state": "bound" if params else "unbound", "parameters": sorted(params)}
    return result


def write_graph(path: Path, graph: dict) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(graph, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    tmp.replace(path)
