#!/usr/bin/env python3
"""Recompile an edited ``bindings.json`` (version 1) back into a binary ``.moc3``.

This is the inverse projection of :mod:`live2d_builder.exporter.bindings_export`.
It reconstructs a :class:`RigSpec` in model coordinates (subtracting half the
canvas width/height, matching :func:`to_model_xy` without flipping Y), compiles
it via :func:`compile_static_rig`, writes ``<output_moc3>``, and optionally
updates ``model3.json`` with honest verification metadata (never faking
official Cubism Core checks when ``live2d-py`` is unavailable).
"""
from __future__ import annotations

import argparse
import itertools
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from live2d_builder.exporter.moc3_model import (
    DeformerGrid,
    KeyformShape,
    MeshSpec,
    ParameterSpec,
    RigSpec,
    RotationDeformerSpec,
    RotationKeyform,
    UnsupportedRig,
    WarpDeformerSpec,
    compile_static_rig,
)


def _unflat_points(
    flat: Sequence[float],
    off_x: float,
    off_y: float,
) -> Tuple[Tuple[float, float], ...]:
    if len(flat) % 2 != 0:
        raise UnsupportedRig(f"顶点/控制点扁平数组长度必须为偶数，实际 {len(flat)}")
    return tuple(
        (float(flat[i]) - off_x, float(flat[i + 1]) - off_y)
        for i in range(0, len(flat), 2)
    )


def _unflat_uvs(flat: Sequence[float]) -> Tuple[Tuple[float, float], ...]:
    if len(flat) % 2 != 0:
        raise UnsupportedRig(f"UV 扁平数组长度必须为偶数，实际 {len(flat)}")
    return tuple((float(flat[i]), float(flat[i + 1])) for i in range(0, len(flat), 2))


def _unflat_triangles(flat: Sequence[int]) -> Tuple[Tuple[int, int, int], ...]:
    if len(flat) % 3 != 0:
        raise UnsupportedRig(f"三角形索引长度必须为 3 的倍数，实际 {len(flat)}")
    return tuple((int(flat[i]), int(flat[i + 1]), int(flat[i + 2])) for i in range(0, len(flat), 3))


def _parse_axes(raw_axes: Any) -> Tuple[Tuple[str, Tuple[float, ...]], ...]:
    if not isinstance(raw_axes, list):
        return ()
    out: List[Tuple[str, Tuple[float, ...]]] = []
    for axis in raw_axes:
        if not isinstance(axis, (list, tuple)) or len(axis) != 2:
            raise UnsupportedRig(f"非法轴定义：{axis!r}")
        pid, keys = axis
        if not isinstance(keys, (list, tuple)) or not keys:
            raise UnsupportedRig(f"轴 {pid!r} 缺少键值列表")
        out.append((str(pid), tuple(float(k) for k in keys)))
    return tuple(out)


def _grid_keys(axes: Sequence[Tuple[str, Tuple[float, ...]]], count: int) -> List[float]:
    if not axes:
        return [0.0] * count
    if len(axes) == 1:
        keys = list(axes[0][1])
        if len(keys) == count:
            return keys
    # Multi-axis grids are flattened in first-axis-fastest order matching bindings_export.py.
    combos = list(itertools.product(*(reversed([a[1] for a in axes]))))
    if len(combos) == count:
        # First-axis value retained as nominal key_value for DeformerGrid (axes holds full grid).
        return [float(combo[-1]) for combo in combos]
    return [float(i) for i in range(count)]


def bindings_to_rig_spec(document: Dict[str, Any]) -> RigSpec:
    """Convert a parsed ``bindings.json`` (version 1) dict into a :class:`RigSpec`."""
    if not isinstance(document, dict) or document.get("version") != 1:
        raise UnsupportedRig("bindings.json 版本必须为 1")

    canvas = document.get("canvas") or {}
    width = float(canvas.get("width") or 0.0)
    height = float(canvas.get("height") or 0.0)
    if width <= 0.0 or height <= 0.0:
        raise UnsupportedRig("bindings.json canvas 宽高必须大于 0")
    ppu = float(canvas.get("pixelsPerUnit") or max(width, height))
    off_x = width / 2.0
    off_y = height / 2.0

    params: List[ParameterSpec] = []
    for raw_p in document.get("parameters") or []:
        params.append(
            ParameterSpec(
                parameter_id=str(raw_p["id"]),
                minimum=float(raw_p["min"]),
                maximum=float(raw_p["max"]),
                default=float(raw_p["default"]),
            )
        )

    raw_meshes = document.get("meshes") or []
    if not raw_meshes:
        raise UnsupportedRig("bindings.json 至少需要一个网格")

    meshes: List[MeshSpec] = []
    for raw_m in raw_meshes:
        mesh_id = str(raw_m["id"])
        part_id = str(raw_m.get("part") or mesh_id)
        verts = _unflat_points(raw_m["vertices"], off_x, off_y)
        uvs = _unflat_uvs(raw_m["uvs"])
        tris = _unflat_triangles(raw_m["indices"])
        draw_order = float(raw_m.get("drawOrder", 0.0))
        opacity = float(raw_m.get("opacity", 1.0))
        tex_idx = int(raw_m.get("texture", 0))
        deformer_id = str(raw_m.get("deformer") or "")

        kf_param = ""
        kf_axes: Tuple[Tuple[str, Tuple[float, ...]], ...] = ()
        kf_shapes: Tuple[KeyformShape, ...] = ()
        raw_kf = raw_m.get("keyforms")
        if isinstance(raw_kf, dict):
            parsed_axes = _parse_axes(raw_kf.get("axes"))
            raw_verts_list = raw_kf.get("vertices") or []
            raw_opacities = raw_kf.get("opacities")
            if parsed_axes and raw_verts_list:
                keys = _grid_keys(parsed_axes, len(raw_verts_list))
                shapes: List[KeyformShape] = []
                for idx, flat_v in enumerate(raw_verts_list):
                    op = None
                    if isinstance(raw_opacities, list) and idx < len(raw_opacities):
                        op = float(raw_opacities[idx])
                    shapes.append(
                        KeyformShape(
                            key_value=keys[idx],
                            vertices=_unflat_points(flat_v, off_x, off_y),
                            opacity=op,
                        )
                    )
                kf_shapes = tuple(shapes)
                if len(parsed_axes) == 1:
                    kf_param = parsed_axes[0][0]
                else:
                    kf_axes = parsed_axes

        meshes.append(
            MeshSpec(
                mesh_id=mesh_id,
                vertices=verts,
                uvs=uvs,
                triangles=tris,
                draw_order=draw_order,
                opacity=opacity,
                texture_index=tex_idx,
                part_id=part_id,
                deformer_id=deformer_id,
                keyform_parameter_id=kf_param,
                keyform_shapes=kf_shapes,
                keyform_axes=kf_axes,
            )
        )

    deformers: List[Any] = []
    for raw_d in document.get("deformers") or []:
        did = str(raw_d["id"])
        dtype = str(raw_d.get("type") or "warp")
        parent = str(raw_d.get("parent") or "")
        axes = _parse_axes(raw_d.get("axes"))
        if dtype == "warp":
            rows = int(raw_d["rows"])
            cols = int(raw_d["cols"])
            raw_grids = raw_d.get("grids") or []
            if not raw_grids:
                raise UnsupportedRig(f"warp 变形器 {did} 缺少 grids")
            keys = _grid_keys(axes, len(raw_grids))
            grids = tuple(
                DeformerGrid(
                    key_value=keys[idx],
                    points=_unflat_points(g, off_x, off_y),
                )
                for idx, g in enumerate(raw_grids)
            )
            param_id = axes[0][0] if len(axes) == 1 else ""
            deformers.append(
                WarpDeformerSpec(
                    deformer_id=did,
                    rows=rows,
                    cols=cols,
                    parameter_id=param_id,
                    axes=axes if len(axes) > 1 else (),
                    grids=grids,
                    parent_deformer_id=parent,
                )
            )
        elif dtype == "rotation":
            raw_kfs = raw_d.get("keyforms") or []
            if not raw_kfs:
                raise UnsupportedRig(f"rotation 变形器 {did} 缺少 keyforms")
            keys = _grid_keys(axes, len(raw_kfs))
            base_angle = float(raw_d.get("baseAngle", 0.0))
            kfs = tuple(
                RotationKeyform(
                    key_value=keys[idx],
                    angle=float(k.get("angle", 0.0)),
                    origin=(
                        float(k["origin"][0]) - off_x,
                        float(k["origin"][1]) - off_y,
                    ),
                    scale=float(k.get("scale", 1.0)),
                )
                for idx, k in enumerate(raw_kfs)
            )
            param_id = axes[0][0] if len(axes) == 1 else ""
            deformers.append(
                RotationDeformerSpec(
                    deformer_id=did,
                    parameter_id=param_id,
                    base_angle=base_angle,
                    keyforms=kfs,
                    parent_deformer_id=parent,
                )
            )
        else:
            raise UnsupportedRig(f"不支持的变形器类型：{dtype!r} ({did})")

    return RigSpec(
        meshes=tuple(meshes),
        parameters=tuple(params),
        deformers=tuple(deformers),
        canvas_width=width,
        canvas_height=height,
        pixels_per_unit=ppu,
    )


def recompile_bindings_to_moc3(
    bindings_path: str | Path,
    output_moc3_path: str | Path,
    *,
    model3_path: Optional[str | Path] = None,
    verify_core: bool = True,
) -> Dict[str, Any]:
    """Compile ``bindings_path`` into ``output_moc3_path`` and optionally update ``model3.json``."""
    b_path = Path(bindings_path)
    out_moc = Path(output_moc3_path)
    document = json.loads(b_path.read_text(encoding="utf-8"))
    spec = bindings_to_rig_spec(document)
    container = compile_static_rig(spec)
    moc_bytes = container.to_bytes()
    if len(moc_bytes) < 64 or moc_bytes[:4] != b"MOC3":
        raise UnsupportedRig("编译产物不是有效的 MOC3 二进制（头部或长度异常）")

    out_moc.parent.mkdir(parents=True, exist_ok=True)
    out_moc.write_bytes(moc_bytes)

    runtime_ready = False
    core_consistent: Optional[bool] = None
    blocker: Optional[str] = None
    if verify_core:
        try:
            from drivers.live2d_runtime.moc3_verify import verify_moc3_consistency

            ver = verify_moc3_consistency(str(out_moc))
            core_consistent = bool(ver.get("ok"))
            if core_consistent:
                runtime_ready = True
            else:
                blocker = str(ver.get("blocker") or ver.get("error") or ver.get("reason") or "官方内核未通过一致性校验")
        except Exception as exc:
            blocker = f"官方内核校验不可用: {exc}"

    if model3_path is not None:
        m3_path = Path(model3_path)
        manifest = json.loads(m3_path.read_text(encoding="utf-8"))
        refs = manifest.setdefault("FileReferences", {})
        refs["Moc"] = out_moc.name
        editor = dict(manifest.get("RigEditor") or {})
        editor["moc3RequiresRecompile"] = False
        editor["recompiled"] = True
        editor["previewOnly"] = not runtime_ready
        editor["moc3Bytes"] = len(moc_bytes)
        if blocker:
            editor["runtimeBlocker"] = blocker
        manifest["RigEditor"] = editor
        m3_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    return {
        "success": True,
        "moc3_path": str(out_moc),
        "moc3_bytes": len(moc_bytes),
        "mesh_count": len(spec.meshes),
        "deformer_count": len(spec.deformers),
        "parameter_count": len(spec.parameters),
        "official_core_consistent": core_consistent,
        "runtime_ready": runtime_ready,
        "blocker": blocker,
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Recompile edited bindings.json to .moc3")
    parser.add_argument("--bindings", required=True, help="Path to bindings.json")
    parser.add_argument("--out", required=True, help="Output .moc3 path")
    parser.add_argument("--model3", default=None, help="Optional model3.json to update")
    parser.add_argument("--no-verify", action="store_true", help="Skip Cubism Core probe")
    args = parser.parse_args(argv)
    result = recompile_bindings_to_moc3(
        args.bindings,
        args.out,
        model3_path=args.model3,
        verify_core=not args.no_verify,
    )
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
