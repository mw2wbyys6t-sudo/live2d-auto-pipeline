"""Adapt Studio's professional 52-slot result to the production layer contract."""
from __future__ import annotations

import json
from pathlib import Path
import re
import shutil
from tempfile import TemporaryDirectory

MAX_SIDE = 1536  # Same working resolution as the native Studio segmenter.
ENGINE = "anime_body_52"


def _read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _write(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def _layer_file(folder, name):
    if (not isinstance(name, str) or not name or name in (".", "..")
            or re.search(r'[<>:"/\\|?*\x00-\x1f]', name) or name.endswith((".", " "))):
        raise ValueError("精细分层的部件名称无效")
    path = folder / (name + ".png")
    if path.is_symlink() or path.resolve(strict=True).parent != folder.resolve() or not path.is_file():
        raise ValueError("精细分层需要清单目录内的 PNG 文件")
    return path


def prepare_canvas(image, root, manual_input):
    """The work copy, its masks and the workbench must always use the same canvas."""
    from PIL import Image
    original = image.size
    scale = min(1., MAX_SIDE / max(original))
    target = tuple(max(1, round(n * scale)) for n in original)
    if manual_input:
        # An old full-resolution workbench snapshot must never be resampled.
        # The layers stage will check every individual PNG against this canvas.
        folder = (root / manual_input).resolve(strict=True)
        if not folder.is_relative_to(root) or folder == root or not folder.is_dir():
            raise ValueError("手工图层副本超出当前任务目录")
        guide = folder / "layer_guide.json"
        if guide.is_symlink() or not guide.is_file():
            raise ValueError("手工图层副本缺少有效的分层清单")
        layers = _read(guide).get("layers")
        if not isinstance(layers, list) or not 1 <= len(layers) <= 128:
            raise ValueError("手工图层副本需要 1 至 128 个图层")
        with Image.open(_layer_file(folder, layers[0]["name"]), formats=["PNG"]) as first:
            if first.size not in (original, target):
                raise ValueError("手工副本的画布必须与原图或专业分层工作画布一致")
            target = first.size
    if target != original:
        image = image.resize(target, Image.Resampling.LANCZOS)
    return image, {"oriented_source_size": list(original), "work_canvas": list(target),
                   "work_max_side": MAX_SIDE, "resized": target != original,
                   "manual_canvas": bool(manual_input)}


def _generate(source, work, size, warnings):
    from scripts.studio_segment_52 import run_segment_52
    from scripts.studio_cloth_lining import build

    base = work / "segmented"
    result = run_segment_52(source, base, max_side=MAX_SIDE, mode="professional", completion="auto")
    layers = base / "layers.json"
    doc = _read(layers)
    if (result.get("engine") != ENGINE or doc.get("model") != ENGINE
            or doc.get("parsing", {}).get("engine") != ENGINE or doc["parsing"].get("fallback_reason")):
        raise ValueError("专业模型未执行，不能把降级结果作为精细图层")
    if doc.get("canvas") != list(size) or result.get("layer_count") != len(doc["layers"]):
        raise ValueError("精细分层的工作画布或部件数与输出不符")
    visible = {item["name"] for item in doc["layers"] if item["visible"]}
    if {"clothes_top", "waistband"} <= visible:
        # Reuse the single-image protection pass without performing inference twice.
        # Its rest-composite checks run before it publishes any modified files.
        try:
            lined = build(layers, work / "lined")
        except ValueError as exc:
            warnings.append(f"保留精细分层，未增加衬底。{exc}")
        else:
            doc = _read(lined)
            if not doc.get("completion_lining", {}).get("rest_composite_verified"):
                raise ValueError("衬底缺少静态合成校验")
            layers = lined
    else:
        warnings.append("未同时识别独立上衣和腰带，保留精细分层，未增加衬底。")
    return layers, doc


def _records(folder, output, doc, size, provenance):
    from PIL import Image
    import numpy as np

    records, states, guide = [], [], []
    seen = set()
    if not 1 <= len(doc["layers"]) <= 128 or doc["canvas"] != list(size):
        raise ValueError("精细分层图层数或画布无效")
    for i, item in enumerate(doc["layers"]):
        name = item["name"]
        raster = _layer_file(folder, name)
        if name.casefold() in seen or item["file"] != raster.name:
            raise ValueError("精细分层 PNG 名称重复或与图层清单不一致")
        seen.add(name.casefold())
        visible, opacity = item["visible"], item["opacity"]
        if type(visible) is not bool or type(opacity) is not int or not 0 <= opacity <= 255:
            raise ValueError("精细分层可见性或不透明度无效")
        with Image.open(raster, formats=["PNG"]) as image:
            if image.size != size or "A" not in image.getbands():
                raise ValueError(f"{name} 的画布尺寸或透明通道无效")
            alpha = image.getchannel("A")
            bounds = alpha.getbbox()
            count = int(np.count_nonzero(np.asarray(alpha)))
        if not bounds:
            raise ValueError(f"{name} 的透明通道无可用像素")
        bbox = [bounds[0], bounds[1], bounds[2]-1, bounds[3]-1]
        dest = output / raster.name
        shutil.copyfile(raster, dest)
        # A semantic class mask is not a calibrated per-part detection score.
        # Preserve generated/derived evidence and never invent confidence.
        proof = provenance.get(name, {})
        pixels = proof.get("pixel_evidence", {})
        evidence = {"method": ENGINE, "scope": "unverified",
                    "source_status": item.get("status"),
                    "reason": "fine_part_boundary_requires_review"}
        if pixels:
            evidence["pre_lining_pixels"] = {k: pixels.get(k) for k in ("copied_pixels", "altered_pixels")}
        record = dict(item, path=str(dest), pixel_count=count, bbox=bbox, z=i,
                      rest_opacity=opacity/255., segmentation_evidence=evidence)
        # Directly partitioned masks carry no detector score in layers.json.
        # Attribute them only if the composer actually traced input pixels.
        if (not item.get("status") and not item.get("provenance")
                and not proof.get("synthesized") and not item.get("synthesized")
                and pixels.get("copied_pixels", 0) > 0):
            record.update(status="derived", provenance="anime_body_52_hybrid_partition")
        if item.get("status") == "synthesized":
            record["status"] = "derived"
        if item.get("completed_pixels", 0) > 0:
            record["completed"] = True
        records.append(record)
        guide.append({"name": name, "path": dest.name, "draw_index": i, "size": list(size),
                      "bbox": bbox, "pixel_count": count})
        states.append({"name": name, "visible": visible, "opacity": opacity/255.})
    _verify_folded_arms(records, provenance)
    return records, guide, states


def _verify_folded_arms(records, provenance):
    """Recheck the final PNGs. A lining pass can change the original seam."""
    import numpy as np
    from PIL import Image
    from core.segment_engine.folded_arm import evaluate_folded_elbow

    by_name = {row["name"]: row for row in records}
    method = "folded_cuff_material_edge"
    for side in ("L", "R"):
        names = [f"arm_{part}_{side}" for part in ("upper", "lower")]
        pair = [by_name.get(k) for k in names]
        proofs = [provenance.get(k, {}) for k in names]
        material = proofs[0].get("folded_material")
        if (not isinstance(material, dict) or material.get("method") != method
                or proofs[1].get("folded_material") != material
                or any(not row or row.get("provenance") != method or row.get("status")
                       or not row["visible"] or row["opacity"] != 255 or row.get("synthesized")
                       or proof.get("synthesized") or not proof.get("pixel_evidence", {}).get("copied_pixels")
                       for row, proof in zip(pair, proofs))):
            continue
        masks = []
        for row in pair:
            with Image.open(row["path"]) as image:
                masks.append(np.asarray(image.getchannel("A")) >= 128)
        upper, lower = masks
        h, w = upper.shape
        pivot = material.get("elbow")
        radius = material.get("overlap_radius_px")
        if (not isinstance(pivot, (list, tuple)) or len(pivot) != 2
                or any(type(v) is not int for v in pivot) or type(radius) is not int
                or not 2 <= radius <= min(h, w) // 2
                or not (radius <= pivot[0] < w-radius and radius <= pivot[1] < h-radius)):
            continue
        joint_id = f"arm_{side}"
        joint = evaluate_folded_elbow(joint_id, upper, lower, upper | lower, material)
        joint["checked_on"] = "final_layer_png"
        for row in pair:
            row.update(joint_id=joint_id, joint=joint, review_required=True)
            # This proves the derivation and local joint only. Do not grant
            # detector confidence or waive other missing/occluded parts.
            if joint["status"] == "passed":
                row.update(status="derived")


def write_workbench_manifest(output, data, states):
    """Keep edit opacity and visibility independent across PSD and workbench saves."""
    from core.character.semantic_graph import build_graph, write_graph
    from core.segment_engine.layer_manifest import validate_manifest

    if data["draw_order"] != [s["name"] for s in states]:
        raise ValueError("精细图层转换改变了绘制顺序")
    for entry, state in zip(data["layers"], states):
        entry.update(visible=state["visible"], rest_opacity=state["opacity"])
    errors = validate_manifest(data)
    if errors:
        raise ValueError("；".join(errors))
    data["semantic_graph"] = "semantic_graph.json"
    _write(output / "layer_edits.json", {"canvas_width": data["canvas"]["width"],
                                         "canvas_height": data["canvas"]["height"], "layers": states})
    write_graph(output / "semantic_graph.json", build_graph(data))
    path = output / "layer_manifest.json"
    _write(path, data)
    return str(path)


def _export(source, output):
    from PIL import Image
    from psd_tools import PSDImage
    from core.psd.creator import PSDCreator
    from core.segment_engine.layer_manifest import SOURCE_SEMANTIC, build_manifest
    from core.segment_engine.layer_quality import foreground_of

    with Image.open(source) as image:
        size = image.size
        foreground = foreground_of(image.convert("RGBA"))
    warnings = ["动漫人体模型提供大类语义，细分边界与补画区域需人工检查。"]
    with TemporaryDirectory(dir=output, prefix=".studio-") as temp:
        work = Path(temp)
        layers, doc = _generate(source, work, size, warnings)
        provenance = work / "segmented" / "layer_provenance.json"
        evidence = {}
        if provenance.is_file():
            evidence = _read(provenance)
            if "completion_lining" in doc:
                evidence.update(pre_lining_geometry=True, completion_lining=doc["completion_lining"])
            _write(output / "layer_provenance.json", evidence)
        records, guide, states = _records(layers.parent, output, doc, size, evidence.get("layers", {}))

    # Use the same part completeness and geometry checks as the other tiers.
    manifest = build_manifest(records, source=SOURCE_SEMANTIC, canvas=size,
                              foreground=foreground, warnings=warnings)
    for i, entry in enumerate(manifest.layers):
        entry.z, entry.depth = i, None
        if entry.id == "clothes_top_lining":
            entry.name_zh, entry.group, entry.parent_group = "上衣衬底", "clothing", "clothing"
    manifest.order_source = "studio_52"
    manifest.quality_ready = False
    data = manifest.to_dict()
    for entry, native in zip(data["layers"], doc["layers"]):
        for key, value in native.items():
            if key.startswith("completion_") or key in {"review_required", "mouth_fit", "synthesized"}:
                entry[key] = value
    data.update(method=ENGINE, parsing=doc["parsing"],
                lining_applied="completion_lining" in doc, review_required=True,
                completion_method_counts=doc["completion_method_counts"],
                generated_part_count=doc["generated_part_count"],
                completion_strategy_requested=doc["completion_strategy_requested"])
    if data["lining_applied"]:
        data["completion_lining"] = doc["completion_lining"]
    manifest_path = write_workbench_manifest(output, data, states)
    _write(output / "layers.json", doc)
    _write(output / "layer_guide.json", {"layers": guide, "layer_count": len(guide)})
    _write(output / "joints.json", data["joints"])
    psd = output / "character.psd"
    report = PSDCreator().create_psd(str(output), str(psd), manifest_path=manifest_path)
    if not report.get("success") or report.get("fallback"):
        raise ValueError("专业分层 PSD 导出失败。"+str(report.get("error", "")))
    saved = PSDImage.open(psd)
    actual = [(x.name, x.visible, x.opacity) for x in saved.descendants() if not x.is_group()]
    if tuple(saved.size) != size or actual != [(x["name"], x["visible"], x["opacity"]) for x in doc["layers"]]:
        raise ValueError("专业分层 PSD 回读的画布、图层顺序、可见性或不透明度不一致")
    return data


def professional_layers(root, output, source):
    try:
        data = _export(source, output)
    except Exception as exc:
        _write(output / "layer_failure.json", {
            "stage": "layers", "method": ENGINE, "error": {
                "code": "professional_layers_failed", "message": str(exc), "type": type(exc).__name__}})
        raise RuntimeError(f"专业精修分层失败，未降级到其他模型。{exc}") from exc
    files = {"manifest": "layer_manifest.json", "graph": "semantic_graph.json",
             "joints": "joints.json", "psd": "character.psd", "studio_layers": "layers.json"}
    return {**{key: (output / name).relative_to(root).as_posix() for key, name in files.items()},
            "method": ENGINE, "psd_readback": True, "layer_count": len(data["layers"]),
            "rig_ready": data["rig_ready"], "reported_quality_ready": data["quality_ready"],
            "warnings": data["warnings"], "lining_applied": data["lining_applied"],
            "completion_method_counts": data["completion_method_counts"],
            "generated_part_count": data["generated_part_count"], "review_required": data["review_required"]}
