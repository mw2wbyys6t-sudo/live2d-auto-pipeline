"""Bake Studio's artist adjustments in source pixel space, after UV assignment."""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field, replace
from pathlib import Path

import numpy as np


_DENSITY = {None: 1., "Low": .72, "Standard": 1., "High": 1.38}


@dataclass
class Adjustment:
    turn: float
    bend: float
    pin: float
    handles: np.ndarray
    density: str | None

    @classmethod
    def read(cls, value):
        if not isinstance(value, dict):
            raise ValueError("手动绑定需要有效的编辑数据")
        turn, bend, pin = (value.get(k, 0) for k in ("turn", "bend", "pin"))
        density = value.get("density")
        if (any(type(v) not in (float, int) for v in (turn, bend, pin))
                or not (-90 <= turn <= 90 and -.5 <= bend <= .5 and 0 <= pin <= 1)
                or density not in (None, "Low", "Standard", "High")):
            raise ValueError("手动绑定的旋转、弯曲、固定或密度设置无效")
        lattice = value.get("lattice", {})
        if not isinstance(lattice, dict) or ("lattice" in value and "keyform_deltas" not in lattice):
            raise ValueError("手动绑定缺少控制点")
        handles = np.asarray(lattice.get("keyform_deltas", np.zeros((9, 9, 2))))
        if (handles.shape != (9, 9, 2) or handles.dtype.kind not in "iuf"
                or not np.all(np.abs(handles.astype(float)) <= .35)):
            raise ValueError("手动绑定控制点数量或偏移量无效")
        return cls(turn, bend, pin, handles.astype(float), density)

    def moves(self):
        return bool(self.turn or self.bend or self.handles.any())

    def offsets(self, points, bounds):
        """Nine poses, X fastest. Pixel space cancels the preview's aspect correction."""
        left, top, right, bottom = bounds
        w, h = right-left, bottom-top
        u, v = ((points - [left, top]) / [w, h]).clip(0., 1.).T
        def basis(t):
            return np.stack(((1-t)**2, 2*t*(1-t), t*t), axis=1)
        basis2 = (basis(v)[:, :, None] * basis(u)[:, None, :]).reshape(-1, 9)
        delta = (basis2 @ self.handles) * [w, h]
        angle = math.radians(self.turn)
        sin, cos = math.sin(angle), math.cos(angle)
        x, y = (u-.5)*w, (v-.5*(1-self.pin))*h
        delta[:, :, 0] += x*(cos-1)-y*sin+w*self.bend*v*v
        delta[:, :, 1] += x*sin+y*(cos-1)
        return delta * (1-self.pin*(1-v)**3)[None, :, None]


def _bounds(image):
    # Match non_empty_bbox and the two-pixel padding in live_preview.rs,
    # before the builder extends visible edges into the texture atlas.
    box = image.getchannel("A").point([0]*5 + [255]*251).getbbox()
    if box:
        x, y, r, b = box
        return (max(0, x-2), max(0, y-2), min(r+2, image.width), min(b+2, image.height))


def load_studio_bindings(directory: Path, layers):
    path = directory / "studio-bindings.json"
    if not path.exists():
        return None
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 4 * 1024 * 1024:
        raise ValueError("手动绑定文件异常或过大")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("parts", {}), dict) or len(data.get("parts", {})) > 1024:
        raise ValueError("手动绑定文件无效")
    body = Adjustment.read(data.get("body", {}))
    parts = {k: Adjustment.read(v) for k, v in data.get("parts", {}).items() if k in layers}
    scales = {}
    for name in layers:
        scale = _DENSITY[(parts[name].density if name in parts else None) or body.density]
        if scale != 1.:
            scales[name] = scale
    parts = {name: adj for name, adj in parts.items() if adj.moves()}
    if not (parts or body.moves() or scales):
        return None
    boxes = {name: box for name, image in layers.items() if (box := _bounds(image))}
    if not boxes or not parts.keys() <= boxes.keys():
        raise ValueError("手动绑定需要可见的部件轮廓")
    lows, tops, rights, bottoms = zip(*boxes.values())
    return StudioBindings(body, parts, scales, boxes,
                          (min(lows), min(tops), max(rights), max(bottoms)))


@dataclass
class StudioBindings:
    body: Adjustment
    parts: dict
    scales: dict
    boxes: dict
    bounds: tuple
    applied: list = field(default_factory=list, init=False)
    animated: list = field(default_factory=list, init=False)

    @property
    def rigid_turn(self):
        # A pinned turn has a spatially varying weight and cannot be pulled
        # out as a single rotation without changing the artist's anchor.
        return self.body.turn if self.body.pin == 0 else 0.

    def wrap_turn(self, meshes, deformers, width, height):
        """Rotate the whole articulated rig, including pivots, below world travel."""
        from live2d_builder.exporter.moc3_model import RotationDeformerSpec, RotationKeyform
        if not self.rigid_turn:
            return meshes, deformers
        taken = {d.deformer_id for d in deformers}
        name = "StudioBodyTurn"
        while name in taken:
            name += "_"
        l, t, r, b = self.bounds
        pivot = ((l + r - width) * .5, (t + b - height) * .5)
        roots = [replace(d, parent_deformer_id=name) if not d.parent_deformer_id else d
                 for d in deformers]
        roots.append(RotationDeformerSpec(name, [
            RotationKeyform(0., angle=self.rigid_turn, origin=pivot)]))
        attached = [m if m.deformer_id else replace(m, deformer_id=name) for m in meshes]
        return attached, roots

    def bake(self, meshes, width, height, params, *, wrapped=False):
        # Only the attachment coordinates move. UVs, topology, draw order,
        # clipping, weights and existing expression channels remain intact.
        result = []
        self.applied = []
        self.animated = []
        turn = self.rigid_turn if wrapped else 0.
        body = replace(self.body, turn=0.) if turn else self.body
        if turn:
            angle = math.radians(turn)
            c, s = math.cos(angle), math.sin(angle)
            # Local offsets are authored in screen axes. Row vectors multiply
            # by the inverse rotation before the new parent rotates them back.
            inverse = np.asarray(((c, -s), (s, c)))
        for mesh in meshes:
            source = mesh.mesh_id
            if source == "clothes_top_neck" and source not in self.boxes:
                source = "clothes_top"
            local = self.parts.get(source)
            if turn:
                self.applied.append(mesh.mesh_id)
            if not body.moves() and local is None:
                result.append(mesh)
                continue
            points = np.asarray(mesh.vertices) + [width/2., height/2.]
            delta = np.zeros((9, len(points), 2))
            if body.moves():
                delta += body.offsets(points, self.bounds)
            if local:
                delta += local.offsets(points, self.boxes[source])
            if not delta.any():
                result.append(mesh)
                continue
            if turn:
                delta = delta @ inverse
            animated = bool(np.any(delta != delta[4]))
            result.append(_bake_mesh(mesh, delta, animated, params))
            if not turn:
                self.applied.append(mesh.mesh_id)
            if animated:
                self.animated.append(mesh.mesh_id)
        return result


def _bake_mesh(mesh, delta, animated, params):
    from live2d_builder.exporter.moc3_model import KeyformShape
    triangles = np.asarray(mesh.triangles, dtype=int)

    def shifted(vertices, movement):
        before = np.asarray(vertices)
        after = before + movement
        def areas(points):
            a, b, c = points[triangles].transpose(1, 0, 2)
            return (b[:, 0]-a[:, 0])*(c[:, 1]-a[:, 1]) - (c[:, 0]-a[:, 0])*(b[:, 1]-a[:, 1])
        original, moved = areas(before), areas(after)
        if np.any((original*moved <= 0.) & (np.abs(original) > 1e-7)):
            raise ValueError(f"手动绑定使 {mesh.mesh_id} 网格翻转，请减小弯曲或控制点偏移")
        return after.tolist()

    rest = shifted(mesh.vertices, delta[4])
    if not animated:
        shapes = [replace(k, vertices=shifted(k.vertices, delta[4])) for k in mesh.keyform_shapes]
        return replace(mesh, vertices=rest, keyform_shapes=shapes)
    axes = list(mesh.keyform_axes)
    if not axes and mesh.keyform_parameter_id:
        axes.append((mesh.keyform_parameter_id, tuple(k.key_value for k in mesh.keyform_shapes)))
    base = mesh.keyform_shapes or [KeyformShape(0., mesh.vertices)]
    for pid in ("ParamAngleX", "ParamAngleY"):
        if not any(name == pid for name, _ in axes):
            param = params.get(pid)
            if not param or not param.minimum < 0 < param.maximum:
                raise ValueError(f"{mesh.mesh_id} 缺少可用的转头参数 {pid}")
            axes.append((pid, (param.minimum, 0., param.maximum)))
    shapes = []
    for flat in range(math.prod(len(keys) for _, keys in axes)):
        # First axis varies fastest in both the exporter and native preview.
        index = flat
        angles = {}
        for pid, keys in axes:
            angles[pid] = keys[index % len(keys)]
            index //= len(keys)
        weights = []
        for pid in ("ParamAngleX", "ParamAngleY"):
            t = min(1., abs(angles[pid])/30.)
            s = t*t*(3.-2.*t)
            weights.append([s, 1.-s, 0.] if angles[pid] < 0 else [0., 1.-s, s])
        blend = np.outer(weights[1], weights[0]).ravel()
        offset = np.einsum("i,ijk->jk", blend, delta)
        key = base[flat % len(base)]
        shapes.append(replace(key, key_value=float(flat), vertices=shifted(key.vertices, offset)))
    return replace(mesh, vertices=rest, keyform_parameter_id="", keyform_axes=tuple(axes),
                   keyform_shapes=shapes)
