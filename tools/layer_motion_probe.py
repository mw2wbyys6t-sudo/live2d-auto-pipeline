#!/usr/bin/env python3
"""Offline triangle-rasterized layer probe, without Cubism Core validation.

Expected support is an optional static-part reference alpha domain. It cannot
establish the true moving outer silhouette or validate a Cubism runtime.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

import cv2
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.segment_engine.composer import LayerComposer
from live2d_builder.exporter import moc3_pipeline

HAIR_LAYERS = {
    base + suffix
    for base in ("hair_front", "hair_bangs")
    for suffix in ("", "_left", "_right", "_L", "_R")
}
POSE_VALUES = (-30, -20, -10, 0, 10, 20, 30)


def _read_rgba(path, shape=None):
    with Image.open(path) as image:
        array = np.array(image.convert("RGBA"))
    if shape is not None and array.shape != shape:
        raise ValueError(f"{path} must match the source canvas {shape}, got {array.shape}")
    return array


def _mesh(image, name):
    ys, xs = np.nonzero(image[..., 3])
    if not len(xs):
        return None
    rect = [float(xs.min()), float(ys.min()), float(xs.max() + 1), float(ys.max() + 1)]
    xx, yy = np.meshgrid(np.linspace(rect[0], rect[2], 9),
                         np.linspace(rect[1], rect[3], 9))
    vertices = np.stack((xx.ravel(), yy.ravel()), axis=1)
    indices = []
    for row in range(8):
        for col in range(8):
            a = row * 9 + col
            indices.extend((a, a + 1, a + 9, a + 1, a + 10, a + 9))
    binding = None
    if name in HAIR_LAYERS:
        binding = {"id": "ParamHairSwing", "minimum": -30, "default": 0,
                   "maximum": 30, "profile": "hair_sway", "role": "swing",
                   "normalization": "value / 30.0"}
    return {"vertices": vertices.tolist(), "indices": indices, "rect": rect,
            "parameter_binding": binding}


def _rasterize(image, mesh, deformed):
    """Inverse affine mapping per triangle, with premultiplied bilinear sampling."""
    height, width = image.shape[:2]
    map_x = np.full((height, width), -100, dtype=np.float32)
    map_y = map_x.copy()
    original = np.asarray(mesh["vertices"], dtype=np.float64)
    destination = np.asarray(deformed, dtype=np.float64)
    for ids in np.asarray(mesh["indices"]).reshape(-1, 3):
        triangle = destination[ids]
        lower = np.maximum(np.floor(triangle.min(axis=0)).astype(int), (0, 0))
        upper = np.minimum(np.ceil(triangle.max(axis=0)).astype(int), (width, height))
        if np.any(upper <= lower):
            continue
        matrix = np.column_stack((triangle[1] - triangle[0], triangle[2] - triangle[0]))
        if abs(np.linalg.det(matrix)) < 1e-10:
            continue
        x, y = np.meshgrid(np.arange(lower[0], upper[0]), np.arange(lower[1], upper[1]))
        pixels = np.stack((x + 0.5, y + 0.5), axis=-1)
        uv = (pixels - triangle[0]) @ np.linalg.inv(matrix).T
        inside = (uv[..., 0] >= -1e-8) & (uv[..., 1] >= -1e-8) & (uv.sum(axis=-1) <= 1 + 1e-8)
        texture = (original[ids[0]] + uv[..., :1] * (original[ids[1]] - original[ids[0]])
                   + uv[..., 1:] * (original[ids[2]] - original[ids[0]]))
        map_x[y[inside], x[inside]] = texture[..., 0][inside] - 0.5
        map_y[y[inside], x[inside]] = texture[..., 1][inside] - 0.5
    premultiplied = image.astype(np.float32)
    premultiplied[..., :3] *= premultiplied[..., 3:4] / 255.0
    warped = cv2.remap(premultiplied, map_x, map_y, cv2.INTER_LINEAR,
                       borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    alpha = warped[..., 3:4]
    warped[..., :3] = np.divide(warped[..., :3] * 255, alpha,
                               out=np.zeros_like(warped[..., :3]), where=alpha > 0)
    return np.clip(np.rint(warped), 0, 255).astype(np.uint8)


def _gif_frame(rgba):
    quantized = Image.fromarray(rgba[..., :3]).quantize(colors=255)
    indices = np.array(quantized, dtype=np.uint16) + 1
    indices[rgba[..., 3] == 0] = 0
    frame = Image.fromarray(indices.astype(np.uint8))
    frame.putpalette(([0, 0, 0] + quantized.getpalette())[:768])
    frame.info["transparency"] = 0
    return frame


def run_probe(source, layers, output, expected_support=None):
    source_array = _read_rgba(source)
    layers = Path(layers)
    provenance_path = layers / "layer_provenance.json"
    provenance = json.loads(provenance_path.read_text(encoding="utf-8"))["layers"]
    rank = {name: index for index, name in enumerate(LayerComposer.STANDARD_LAYER_ORDER)}
    names = sorted(provenance, key=lambda name: (rank.get(name, len(rank)), name))
    arrays = {}
    excluded = []
    for name in names:
        if Path(name).name != name or name in (".", ".."):
            raise ValueError(f"Invalid layer name {name!r}")
        image = _read_rgba(layers / f"{name}.png", source_array.shape)
        if provenance[name].get("origin", [0, 0]) != [0, 0]:
            raise ValueError(f"Layer {name} must have full-canvas origin [0, 0]")
        if name in LayerComposer.REST_INVISIBLE_PARTS:
            excluded.append(name)
        else:
            arrays[name] = image
    expected = None
    if expected_support is not None:
        expected = _read_rgba(expected_support, source_array.shape)[..., 3] > 0

    def composite(values):
        canvas = Image.new("RGBA", (source_array.shape[1], source_array.shape[0]))
        for value in values:
            canvas = Image.alpha_composite(canvas, Image.fromarray(value))
        return np.asarray(canvas)

    rest = composite(list(arrays.values()))
    foreground = source_array[..., 3] > 0
    delta = np.abs(rest.astype(np.int16) - source_array.astype(np.int16))[foreground]
    meshes = {name: mesh for name, image in arrays.items()
              if (mesh := _mesh(image, name)) is not None}
    poses = []
    frames = []
    for value in POSE_VALUES:
        rendered = []
        pose_vertices = {}
        for name, image in arrays.items():
            mesh = meshes.get(name)
            if mesh is None or mesh["parameter_binding"] is None:
                rendered.append(image)
                continue
            roles, deform = moc3_pipeline.DEFORMER_PROFILES["hair_sway"]
            vertices = deform(mesh["vertices"], mesh["rect"], mesh["rect"],
                              {roles[0]: value / 30.0}, {})
            pose_vertices[name] = np.asarray(vertices).tolist()
            rendered.append(_rasterize(image, mesh, vertices))
        frame = composite(rendered)
        uncovered = None if expected is None else int(np.count_nonzero(expected & (frame[..., 3] == 0)))
        poses.append({"parameter_value": value, "swing": value / 30.0,
                      "vertices": pose_vertices, "uncovered_expected_px": uncovered,
                      "changed_pixels_from_rest": int(np.count_nonzero(np.any(frame != rest, axis=2)))})
        frames.append(_gif_frame(frame))
    report = {
        "schema_version": 1,
        "is_cubism_core": False,
        "dynamic_outline_ground_truth": False,
        "scope": "Offline hair_sway triangle rasterization only. Expected support is a static-part alpha reference domain, not Cubism Core validation or dynamic outer-silhouette ground truth.",
        "source": str(source), "layer_provenance": str(provenance_path),
        "canvas_size": [source_array.shape[1], source_array.shape[0]],
        "expected_support": None if expected_support is None else str(expected_support),
        "expected_support_px": None if expected is None else int(expected.sum()),
        "expected_support_pass": None if expected is None else all(p["uncovered_expected_px"] == 0 for p in poses),
        "excluded_rest_layers": excluded,
        "layer_order": list(arrays),
        "reconstruction": {"domain": "source alpha > 0, RGBA absolute error",
                           "evaluated_source_px": int(foreground.sum()),
                           "unclaimed_source_px": int(np.count_nonzero(foreground & (rest[..., 3] == 0))),
                           "mae": float(delta.mean()) if delta.size else None,
                           "max_error": int(delta.max()) if delta.size else None},
        "mesh_coordinates": "canvas pixel edges, x right, y down",
        "meshes": meshes, "poses": poses,
    }
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    Image.fromarray(rest).save(output / "rest.png")
    frames[0].save(output / "motion.gif", save_all=True, append_images=frames[1:],
                   duration=120, loop=0, disposal=2, transparency=0, optimize=False)
    (output / "motion.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--layers", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--expected-support", type=Path,
                        help="Transparent PNG alpha domain for expected static parts only")
    args = parser.parse_args(argv)
    run_probe(args.source, args.layers, args.output, args.expected_support)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
