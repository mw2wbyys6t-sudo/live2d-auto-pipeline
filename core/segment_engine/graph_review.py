"""Join a fresh layer snapshot to the actual compiled bindings and QA results.

This diagnostic sidecar is written to the new build directory only. The old
project, original layer names and user-authored control points remain intact.
"""
from __future__ import annotations

import collections
import json
from pathlib import Path

from .character_graph import build_character_graph


def _drivers(bindings, chains, model_dir: Path, stem: str):
    motions = collections.defaultdict(set)
    physics = collections.defaultdict(set)
    for path in (model_dir/"motions").glob("*.motion3.json"):
        data = json.loads(path.read_bytes())
        for curve in data.get("Curves", []):
            if curve.get("Target") == "Parameter":
                motions[curve["Id"]].add(path.name)
    physical = model_dir/(stem+".physics3.json")
    if physical.is_file():
        for strand in json.loads(physical.read_bytes()).get("PhysicsSettings", []):
            for item in strand.get("Output", []):
                parameter = item.get("Destination", {})
                if parameter.get("Target") == "Parameter":
                    physics[parameter["Id"]].add(str(strand["Id"]))
    profiles = {}
    deform = {item["id"]:item for item in bindings.get("deformers", [])}
    for m in bindings["meshes"]:
        name = m["id"]
        chain = chains.get(name, [])
        local = m.get("keyforms") or {}
        controls = {ax[0] for ax in local.get("axes", [])}
        for ref in chain:
            controls.update(axis[0] for axis in deform.get(ref,{}).get("axes",[]))
        profiles[name] = {
            "vertices": len(m.get("vertices", []))//2,
            "triangles": len(m.get("indices", []))//3,
            "skin": (m.get("skinning") or {}).get("bone_names", []),
            "order": m.get("drawOrder"),
            "chain": chain, "validated": name in chains,
            "parameters": sorted(controls),
            "motion_outputs": sorted({path for key in controls for path in motions.get(key,())}),
            "physics_outputs": sorted({key for pid in controls for key in physics.get(pid,())}),
        }
    return profiles


def write_review(layers_dir, entries, output, stem, report):
    """Add inspectable links, without promoting logical bindings to visual proof."""
    model_dir = output/"model"
    audit = report["binding_audit"]
    if not audit.get("available"):
        return {"state":"missing_bindings"}
    bindings = json.loads((model_dir/(stem+".bindings.json")).read_bytes())
    canvas = bindings["canvas"]
    graph = build_character_graph((int(canvas["width"]),int(canvas["height"])),layers_dir,entries)
    controls = _drivers(bindings,audit.get("chains",{}),model_dir,stem)
    poses = report.get("motion_review") or {}
    incidents = collections.defaultdict(list)
    for sample in poses.get("samples",[]):
        for name in sample.get("parts",[]):
            incidents[name].append({k:sample.get(k) for k in ("group","clip","frame","box","largest")})
    source = (report.get("segment_summary") or {}).get("fusion")
    graph["partition"] = source or {"method":"existing_layers"}
    counters = {}
    flagged = []
    for part in graph["parts"]:
        name = part["semantic_id"]
        drive = controls.get(name)
        part["compiled"] = drive
        part["review_poses"] = incidents.get(name,[])
        if drive:
            audit.setdefault("parameters_by_part",{})[name] = drive["parameters"]
            if drive["physics_outputs"]:
                audit.setdefault("physics_by_part",{})[name] = drive["physics_outputs"]
        pixels = part["provenance"]
        if pixels["verified"]:
            counters[name] = pixels["amodal_px"]
        if incidents.get(name):
            flagged.append({"layer":name,"stage":"motion","reason":"separation","bbox":part["bbox"]})
        if part["visible"] and not (drive and drive["validated"]):
            flagged.append({"layer":name,"stage":"bindings","reason":"missing_or_inactive","bbox":part["bbox"]})
    graph["review"]={"flags":flagged,"missing":audit.get("missing_or_inactive",[]),
                     "motion_state":poses.get("state","not_run"),
                     "frame_count":poses.get("frames",0),
                     "clips_missing":poses.get("missing_clips",[])}
    graph["data_sources"]={"overlaps":"adjacent RGBA layers above alpha 8 in source stack order",
        "physics_chain":"semantic suggestion only","compiled":"actual exported axes, motions and physics links",
        "review_poses":"runtime hit test on recorded incident frames, not causal proof"}
    dest=output/"studio-graph.json"
    tmp=dest.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(graph,ensure_ascii=False,indent=2,allow_nan=False),encoding="utf-8")
    tmp.replace(dest)
    audit["completion_by_part"] = counters
    return {"state":"written","file":dest.name,"parts":len(graph["parts"]),
            "connected":sum(1 for p in graph["parts"] if (p.get("compiled") or {}).get("validated")),
            "provenance_verified":len(counters),"overlaps":len(graph["overlaps"]),"flags":flagged}
