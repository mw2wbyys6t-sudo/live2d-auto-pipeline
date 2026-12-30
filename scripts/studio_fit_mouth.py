"""Add editable open-mouth keyforms to a native project with a derived cavity.

Works offline with the desktop install's python/python.exe. The input project
must already contain the meshes (export a native model pack first). Original
project, texture pixels and existing artist keyforms are never overwritten.
"""
from __future__ import annotations

import argparse
import json
import math
import os
from pathlib import Path
import tempfile
import uuid

from PIL import Image


def _local(root: Path, name: str) -> Path:
    path = (root / name).resolve(strict=True)
    if not path.is_file() or not path.is_relative_to(root):
        raise ValueError("Expected a file inside the project")
    return path


def _read(path: Path) -> dict:
    if path.stat().st_size > 32 * 1024 * 1024:
        raise ValueError("Project document exceeds 32 MiB")
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError("Expected a JSON object")
    return data


def _unique(records, key, value):
    matches = [item for item in records if item.get(key) == value]
    if len(matches) != 1:
        raise ValueError(f"Expected one {key}={value}")
    return matches[0]


def mouth_keyforms(vertices, lip, cavity, face):
    """Use source alpha bounds, in pixels. Compensate native jaw stretch once."""
    x0, y0, x1, y1 = lip
    a, b, c, d = cavity
    fx, fy, rx, bottom = face
    fw, fh = rx - fx, bottom - fy
    center = (x0 + x1) / 2
    width, height = c - a, d - b
    if (min(fw, fh, width, height, x1 - x0, y1 - y0) <= 0
            or not (fx < center < rx and fy < y0 < y1 < bottom)
            or abs((a + c) / 2 - center) > (x1 - x0) * .6
            or abs(y0 - b) > .12 * fh):
        raise ValueError("Mouth is outside the detected face or misaligned")
    if len(vertices) < 6 or len(vertices) % 2 or not all(math.isfinite(x) for x in vertices):
        raise ValueError("Invalid mesh")
    target_width = min(width, .255 * fw, max((x1 - x0) * 1.14, .13 * fw))
    chin_space = bottom - y1
    target_height = min(.165 * fh, .80 * target_width, .64 * chin_space)
    if min(target_width, target_height) < 2:
        raise ValueError("Insufficient space for a mouth keyform")
    keys = [0., .08, .18, .32, .5, .7, .85, 1.]
    frames = []
    for key in keys:
        stretch = 1 + .92 * key
        sx = target_width / width * (.92 + .08 * key)
        # Opacity already fades near zero. Keep enough vertical separation
        # between rows for the independent lip-corner smile deformation.
        sy = (.32 + .68 * key) * target_height / (height * stretch)
        f = []
        for x, y in zip(vertices[::2], vertices[1::2]):
            f.extend((center + (x - (a + c) / 2) * sx, y0 + (y - b) * sy))
        frames.append(f)
    return {"axes": [["ParamMouthOpenY", keys]], "vertices": frames,
            "opacities": [1.] * len(keys)}


def fit_project(source: Path) -> Path:
    source = source.resolve(strict=True)
    data = _read(source)
    if data.get("version") != 2:
        raise ValueError("Expected a version 2 native project")
    mesh = data["settings"].get("native_mesh_document")
    if not mesh or mesh.get("format") != "pygmalion-native-mesh":
        raise ValueError("Export a native model pack with meshes first")
    layer_file = _local(source.parent, data["layers"])
    layers = _read(layer_file)["layers"]
    canvas = mesh["canvas"]
    bounds = {}
    selected = {}
    for name in ("face", "mouth", "mouth_cavity"):
        layer = _unique(layers, "name", name)
        entry = _unique(mesh["meshes"], "id", layer["id"])
        selected[name] = entry
        with Image.open(_local(layer_file.parent, layer["file"])) as img:
            if img.size != (canvas["width"], canvas["height"]) or "A" not in img.getbands():
                raise ValueError("Expected RGBA layers on the mesh canvas")
            rect = img.getchannel("A").point(lambda p: 255 if p >= 128 else 0).getbbox()
            if rect is None:
                raise ValueError(f"Empty layer {name}")
            bounds[name] = rect
    cavity = selected["mouth_cavity"]
    layer = _unique(layers, "name", "mouth_cavity")
    if (layer.get("synthesized") is not True or layer.get("visible") is not False
            or layer.get("provenance") != "synthesized"
            or layer.get("completion_evidence_scope") not in (None, "source_pixels")
            or cavity.get("binding") != "MouthCavity"
            or selected["mouth"].get("binding") != "Mouth"
            or any(m.get("keyforms") is not None for m in (cavity, selected["mouth"]))):
        raise ValueError("Only untouched hidden synthetic cavities are eligible")
    forms = mouth_keyforms(cavity["vertices"], bounds["mouth"], bounds["mouth_cavity"], bounds["face"])
    # Both components stretch around the same lip anchor in the preview.
    overlap = (bounds["mouth"][3] - bounds["mouth"][1]) * .40
    for frame in forms["vertices"]:
        frame[1::2] = [y + overlap for y in frame[1::2]]
    cavity["keyforms"] = forms
    data["project_id"] = str(uuid.uuid4())
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()
    if len(payload) > 32 * 1024 * 1024:
        raise ValueError("Fitted project exceeds the Studio limit")
    target = source.with_name(source.stem + "-mouth-fit.json")
    with tempfile.NamedTemporaryFile(dir=source.parent, delete=False) as stream:
        temp = Path(stream.name)
        try:
            stream.write(payload)
            stream.flush()
            stream.close()
            os.link(temp, target)  # atomic publish, fails if the destination exists
        finally:
            stream.close()
            temp.unlink(missing_ok=True)
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    args = parser.parse_args()
    try:
        print(fit_project(args.project))
    except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
