"""蒙皮权重回归：非有限顶点不得产出全 0 权重，且结果与原实现一致。"""

import math

import numpy as np

from live2d_builder.mesh.generator import MeshGenerator


def _reference_weights(mesh, bone_positions, assigned_bone, parent_bone=None):
    """向量化之前的逐顶点实现，作为对拍基准。"""
    vertices = mesh.get("vertices")
    if vertices is None or len(vertices) == 0:
        return {"bone_names": [], "weights": []}
    names = [assigned_bone]
    if parent_bone and parent_bone != assigned_bone:
        names.append(parent_bone)
    pivots = []
    for name in names:
        pos = bone_positions.get(name)
        pivots.append((float(pos[0]), float(pos[1])) if pos else None)
    if all(p is None for p in pivots):
        return {"bone_names": [assigned_bone],
                "weights": [[1.0]] * len(vertices)}

    rows = []
    for x, y in vertices:
        x, y = float(x), float(y)
        at_pivot, dists = [], []
        for pivot in pivots:
            if pivot is None:
                at_pivot.append(False)
                dists.append(float("inf"))
                continue
            d = math.hypot(x - pivot[0], y - pivot[1])
            at_pivot.append(d <= 1e-9)
            dists.append(0.0 if d <= 1e-9 else d)
        row = [0.0] * len(names)
        if any(at_pivot):
            hit = [i for i, flag in enumerate(at_pivot) if flag]
            share = 1.0 / len(hit)
            for i in hit:
                row[i] = share
        else:
            inv = [0.0 if math.isinf(d) else 1.0 / d for d in dists]
            total = sum(inv)
            if total > 0.0 and math.isfinite(total):
                row = [v / total for v in inv]
        rows.append(row)
    return {"bone_names": names, "weights": rows}


def test_non_finite_vertices_fall_back_to_assigned_bone():
    """NaN/Inf 坐标以前得到 [0,0]（和为 0），现在退回 assigned=1。"""
    mesh = {"vertices": np.array([
        [float("nan"), 10.0],
        [5.0, 5.0],
        [float("inf"), 20.0],
        [20.0, 20.0],
    ])}
    result = MeshGenerator.compute_bone_weights(
        mesh, {"a": (0.0, 0.0), "b": (20.0, 20.0)}, "a", "b")
    weights = np.asarray(result["weights"])
    assert np.isfinite(weights).all()
    assert np.allclose(weights.sum(axis=1), 1.0)
    assert np.array_equal(weights[0], [1.0, 0.0])
    assert np.array_equal(weights[2], [1.0, 0.0])


def test_vectorized_weights_match_reference():
    rng = np.random.default_rng(11)
    mesh = {"vertices": rng.uniform(0, 500, size=(400, 2))}
    cases = [
        ({"a": (10.0, 20.0), "b": (400.0, 480.0)}, "a", "b"),
        ({"a": (10.0, 20.0)}, "a", "b"),
        ({"a": (10.0, 20.0), "b": (10.0, 20.0)}, "a", "b"),
        ({}, "a", "b"),
        ({"a": (10.0, 20.0), "b": (400.0, 480.0)}, "a", None),
    ]
    for bone_positions, assigned, parent in cases:
        got = MeshGenerator.compute_bone_weights(
            mesh, bone_positions, assigned, parent)
        ref = _reference_weights(mesh, bone_positions, assigned, parent)
        assert got["bone_names"] == ref["bone_names"]
        assert np.allclose(got["weights"], ref["weights"], rtol=0, atol=1e-12)


def test_weights_sum_to_one_on_random_meshes():
    rng = np.random.default_rng(5)
    mesh = {"vertices": rng.uniform(-100, 900, size=(200, 2))}
    result = MeshGenerator.compute_bone_weights(
        mesh, {"root": (0.0, 0.0), "head": (300.0, 120.0)}, "head", "root")
    weights = np.asarray(result["weights"])
    assert weights.shape == (200, 2)
    assert np.allclose(weights.sum(axis=1), 1.0)
    assert (weights >= 0.0).all()


def test_empty_mesh_keeps_empty_contract():
    assert MeshGenerator.compute_bone_weights(
        {"vertices": np.zeros((0, 2))}, {"a": (0.0, 0.0)}, "a", "b"
    ) == {"bone_names": [], "weights": []}
