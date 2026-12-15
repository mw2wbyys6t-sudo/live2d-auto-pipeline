#!/usr/bin/env python3
"""把分层结果绑到一套 2D 骨架上，导出网页可直接播放的 ``rig.json``。

分工（与仓库既有模块的关系）
----------------------------
* 蒙皮权重 **复用** ``live2d_builder.mesh.generator.MeshGenerator.compute_bone_weights``：
  它把每个顶点分给「所属骨骼 + 父骨骼」，按到枢轴的距离倒数加权并保证每行和为 1。
  这里把"网格顶点"换成"形变网格的格点"，权重模型完全一致，不另造一套算法。
* 骨骼枢轴按**生成素材的确切几何**给出（肩、肘、胯、膝、颈根都是画的时候就知道的
  坐标），不像自动绑骨那样靠语义层名猜——本测试要的是"绑定正确"，不是"绑定鲁棒"。
* 与 moc3 的关系：这里**不碰** moc3 编译器与 Cubism 验收链路，只产出网页播放用的
  轻量 rig（骨架 + 每层形变网格 + 权重 + 动作曲线定义）。

侧别约定（重要）
----------------
骨骼名里的 ``L``/``R`` 指**画面左右**（``x < midline`` 为 L）。合成器产出的层名
沿用解剖学左右（角色的左手在画面右侧），所以 ``thigh_L`` 这类层会被绑到画面
右侧的骨骼上——绑定按**层包围盒中心**判侧，与层名的 L/R 无关。

为什么还保留"按关节拆层"
------------------------
合成器通常已经把 ``leg_L`` 拆成 ``thigh_L``/``calf_L``，但后端不同、素材不同时会
输出整块的 ``arms``/``legs``。那种情况按中线与肘/膝高度把一层裁成可独立驱动的
几块（像素不变，拆完的合成图与拆前逐像素一致，见 ``split_identity_error``）。

用法::

    python tools/visual_rig.py --layers output/visual_test_20261215/layers_self_split \
        --out output/visual_test_20261215/player
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from live2d_builder.mesh.generator import MeshGenerator  # noqa: E402

#: 画布尺寸（测试素材固定 600×900；与 manifest 的 canvas 必须一致）。
CANVAS = (600, 900)
#: 中线与关节高度（由生成素材的几何写死，见 tools/visual_test_assets.py）。
MID_X = 300
SHOULDER_Y = 385
ELBOW_Y = 465
HIP_Y = 690
KNEE_Y = 800

#: 骨架：名字 -> (父骨骼, 枢轴图像坐标)。顺序即父先子后。
BONES: List[Tuple[str, Optional[str], Tuple[float, float]]] = [
    ("root", None, (300.0, 566.0)),
    ("spine", "root", (300.0, 500.0)),
    ("chest", "spine", (300.0, 420.0)),
    ("neck", "chest", (300.0, 382.0)),
    ("head", "neck", (300.0, 320.0)),
    ("arm_upper_L", "chest", (233.0, SHOULDER_Y)),
    ("arm_forearm_L", "arm_upper_L", (233.0, ELBOW_Y)),
    ("arm_upper_R", "chest", (367.0, SHOULDER_Y)),
    ("arm_forearm_R", "arm_upper_R", (367.0, ELBOW_Y)),
    ("thigh_L", "root", (269.0, HIP_Y)),
    ("shin_L", "thigh_L", (269.0, KNEE_Y)),
    ("thigh_R", "root", (331.0, HIP_Y)),
    ("shin_R", "thigh_R", (331.0, KNEE_Y)),
]

PARENT = {name: parent for name, parent, _p in BONES}

#: 关键词 -> 骨骼基名（``*`` 表示按包围盒中心判画面左右）。
HEAD_PARTS = ("hair", "face", "eye", "irides", "eyelid", "eyewhite", "tear",
              "cheek", "brow", "mouth", "nose", "ear")
ARM_UPPER = ("arm_upper", "upper_arm", "arm")
ARM_FORE = ("arm_lower", "forearm", "elbow", "hand", "cuff")
THIGH = ("thigh", "leg_upper", "leg")
SHIN = ("calf", "leg_lower", "sock", "boot", "legwear", "footwear", "shoe")

#: 需要按关节拆开的"整块"层（合成器已经拆过时不会命中）。
SPLIT = {
    "arms": {"axis": "x", "y": ELBOW_Y},
    "hands": {"axis": "x", "y": None},
    "legs": {"axis": "x", "y": KNEE_Y},
}

#: 动作曲线定义：动作名 -> {骨骼: 通道定义}。
#: 通道：``rot`` 绕枢轴旋转（度）、``tx``/``ty`` 平移（像素）。
#: 每个通道是 ``{"amp": 幅度, "freq": 频率(Hz), "phase": 相位(0~1)}``，网页按
#: ``amp * sin(2π(freq·t + phase))`` 求值，再乘全局速度/幅度滑杆。
MOTIONS: Dict[str, Dict[str, Dict[str, Dict[str, float]]]] = {
    "idle": {
        "root": {"ty": {"amp": -3.0, "freq": 0.22, "phase": 0.0}},
        "spine": {"rot": {"amp": 1.2, "freq": 0.22, "phase": 0.0}},
        "chest": {"ty": {"amp": -2.0, "freq": 0.22, "phase": 0.0},
                  "rot": {"amp": -1.0, "freq": 0.22, "phase": 0.0}},
        "head": {"ty": {"amp": 1.5, "freq": 0.22, "phase": 0.25}},
    },
    "head_sway": {
        "neck": {"rot": {"amp": 3.0, "freq": 0.35, "phase": 0.0}},
        "head": {"rot": {"amp": 7.0, "freq": 0.35, "phase": 0.15},
                 "tx": {"amp": 2.0, "freq": 0.35, "phase": 0.15}},
    },
    "arm_swing": {
        "arm_upper_L": {"rot": {"amp": 9.0, "freq": 0.30, "phase": 0.0}},
        "arm_forearm_L": {"rot": {"amp": 6.0, "freq": 0.30, "phase": 0.25}},
        "arm_upper_R": {"rot": {"amp": -9.0, "freq": 0.30, "phase": 0.0}},
        "arm_forearm_R": {"rot": {"amp": -6.0, "freq": 0.30, "phase": 0.25}},
    },
    "leg_sway": {
        "thigh_L": {"rot": {"amp": 3.0, "freq": 0.20, "phase": 0.0}},
        "shin_L": {"rot": {"amp": -2.0, "freq": 0.20, "phase": 0.5}},
        "thigh_R": {"rot": {"amp": -3.0, "freq": 0.20, "phase": 0.0}},
        "shin_R": {"rot": {"amp": 2.0, "freq": 0.20, "phase": 0.5}},
    },
}

#: 网页里的动作组合：``parts`` 列出的子动作同时叠加。
MOTION_PRESETS: Dict[str, Dict[str, object]] = {
    "idle": {"label": "待机呼吸", "parts": ["idle"]},
    "head_sway": {"label": "头部摆动", "parts": ["head_sway"]},
    "arm_swing": {"label": "手臂摆动", "parts": ["arm_swing"]},
    "all": {"label": "呼吸 + 头摆 + 臂摆", "parts": ["idle", "head_sway", "arm_swing"]},
    "full": {"label": "全动作（含腿部微动）",
             "parts": ["idle", "head_sway", "arm_swing", "leg_sway"]},
}

#: 形变网格的目标格边长（像素）：越小越平滑，代价是网页每帧的三角形数量。
CELL_PX = 80


def _normalise(name: str) -> str:
    return name.strip().lower().replace("-", "_").replace(" ", "_")


def side_of(x_center: float) -> str:
    """画面左右：``x < 中线`` 记 L（与浏览器里的 ``x ∈ [0, W)`` 一致）。"""
    return "L" if x_center < MID_X else "R"


def resolve_bone(name: str, x_center: float) -> Tuple[str, Optional[str]]:
    """层名 + 包围盒中心 -> (所属骨骼, 权重混合的父骨骼)。"""
    norm = _normalise(name)
    side = side_of(x_center)
    if any(key in norm for key in HEAD_PARTS):
        return "head", PARENT["head"]
    if "neck" in norm or "collar" in norm:
        return "neck", PARENT["neck"]
    if "waistband" in norm or "skirt" in norm or "clothes_bottom" in norm:
        return "root", PARENT["root"]
    if "clothes_top" in norm or "clothes" in norm:
        return "chest", PARENT["chest"]
    if any(key in norm for key in ARM_FORE) and "arm_upper" not in norm:
        bone = f"arm_forearm_{side}"
        return bone, PARENT[bone]
    if any(key in norm for key in ARM_UPPER):
        bone = f"arm_upper_{side}"
        return bone, PARENT[bone]
    if any(key in norm for key in SHIN):
        bone = f"shin_{side}"
        return bone, PARENT[bone]
    if any(key in norm for key in THIGH):
        bone = f"thigh_{side}"
        return bone, PARENT[bone]
    return "chest", PARENT["chest"]


def _grid(cols: int, rows: int, box: Sequence[int]) -> List[Tuple[float, float]]:
    """在 ``box`` 内均匀取 ``(cols+1)×(rows+1)`` 个格点（图像坐标）。"""
    x0, y0, x1, y1 = (float(v) for v in box)
    xs = np.linspace(x0, x1, cols + 1)
    ys = np.linspace(y0, y1, rows + 1)
    return [(float(x), float(y)) for y in ys for x in xs]


def _cells_for(box: Sequence[int]) -> Tuple[int, int]:
    w = max(1, int(box[2]) - int(box[0]))
    h = max(1, int(box[3]) - int(box[1]))
    cols = int(min(14, max(2, round(w / CELL_PX))))
    rows = int(min(18, max(2, round(h / CELL_PX))))
    return cols, rows


def _crop(image: Image.Image, mask: np.ndarray) -> Tuple[Image.Image, Tuple[int, int, int, int]]:
    """按 mask 裁出子层 PNG（只保留 mask 内的 alpha，其余清零）。"""
    arr = np.array(image.convert("RGBA"))
    arr[:, :, 3] = np.where(mask, arr[:, :, 3], 0)
    ys, xs = np.nonzero(mask)
    if ys.size == 0:
        return Image.new("RGBA", (1, 1), (0, 0, 0, 0)), (0, 0, 0, 0)
    box = (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)
    return Image.fromarray(arr, "RGBA").crop(box), box


def _visible(path: Path) -> np.ndarray:
    return np.array(Image.open(path).convert("RGBA"))[:, :, 3] > 0


def _layer_entry(
    mesher: MeshGenerator,
    filename: str,
    name: str,
    box: Sequence[int],
    bone: str,
    parent: Optional[str],
    bone_positions: Dict[str, Tuple[float, float]],
) -> Dict[str, object]:
    """构造单层的形变网格 + 逐顶点蒙皮权重。"""
    cols, rows = _cells_for(box)
    verts = _grid(cols, rows, box)
    mesh = {"vertices": np.asarray(verts, dtype=float)}
    skin = mesher.compute_bone_weights(mesh, bone_positions, bone, parent)
    return {
        "name": name,
        "src": f"layers/{filename}",
        "box": [int(v) for v in box],
        "cols": cols,
        "rows": rows,
        "bones": skin["bone_names"],
        "weights": skin["weights"],
        "assigned_bone": bone,
        "parent_bone": parent,
        "vertex_count": len(verts),
    }


def build_rig(
    layers: Sequence[Dict[str, object]],
    canvas: Tuple[int, int],
    out_dir: Path,
    backbone_prefix: str = "source",
) -> Dict[str, object]:
    """把 ``layers``（分层结果的层列表）绑成 rig 并写盘，返回 rig 字典。"""
    out_dir = Path(out_dir)
    layer_dir = out_dir / "layers"
    layer_dir.mkdir(parents=True, exist_ok=True)
    bone_positions = {name: pivot for name, _parent, pivot in BONES}
    mesher = MeshGenerator()
    yy, xx = np.mgrid[0:canvas[1], 0:canvas[0]]

    rig_layers: List[Dict[str, object]] = []
    for layer in layers:
        name = str(layer.get("name") or "")
        path = Path(str(layer.get("path") or ""))
        if not name or not path.is_file():
            continue
        image = Image.open(path).convert("RGBA")
        visible = _visible(path)
        if visible.shape != (canvas[1], canvas[0]) or not visible.any():
            continue

        raw = _normalise(name)
        spec = SPLIT.get(raw)
        if spec is None:
            ys, xs = np.nonzero(visible)
            x_center = float(xs.mean())
            bone, parent = resolve_bone(name, x_center)
            sub, box = _crop(image, visible)
            fname = f"{len(rig_layers):03d}_{raw}.png"
            sub.save(layer_dir / fname)
            rig_layers.append(_layer_entry(
                mesher, fname, name, box, bone, parent, bone_positions))
            continue

        split_y = spec["y"]
        for side in ("L", "R"):
            side_mask = visible & ((xx < MID_X) if side == "L" else (xx >= MID_X))
            if not side_mask.any():
                continue
            segments = [("", side_mask)] if split_y is None else [
                ("_upper", side_mask & (yy < split_y)),
                ("_lower", side_mask & (yy >= split_y)),
            ]
            for suffix, mask in segments:
                if not mask.any():
                    continue
                sub_name = f"{raw}_{side}{suffix}"
                ys, xs = np.nonzero(mask)
                x_center = float(xs.mean())
                bone, parent = resolve_bone(
                    f"{sub_name}", x_center) if split_y is None else _split_bone(
                        raw, side, suffix)
                sub, box = _crop(image, mask)
                fname = f"{len(rig_layers):03d}_{sub_name}.png"
                sub.save(layer_dir / fname)
                rig_layers.append(_layer_entry(
                    mesher, fname, sub_name, box, bone, parent, bone_positions))

    rig = {
        "canvas": list(canvas),
        "midline": MID_X,
        "bones": [
            {"name": name, "parent": parent, "pivot": [pivot[0], pivot[1]]}
            for name, parent, pivot in BONES
        ],
        "layers": rig_layers,
        "motions": MOTIONS,
        "motion_presets": MOTION_PRESETS,
        "params": {
            "speed": {"min": 0.2, "max": 2.0, "default": 1.0, "label": "速度"},
            "amplitude": {"min": 0.0, "max": 2.0, "default": 1.0, "label": "幅度"},
        },
        "draw_order": [layer["name"] for layer in rig_layers],
        "source_prefix": backbone_prefix,
    }
    (out_dir / "rig.json").write_text(
        json.dumps(rig, ensure_ascii=False), encoding="utf-8")
    return rig


def _split_bone(base: str, side: str, suffix: str) -> Tuple[str, Optional[str]]:
    """整块层按关节拆开后的骨骼：``arms_L_upper`` -> ``arm_upper_L``。"""
    if base == "hands":
        bone = f"arm_forearm_{side}"
    elif base == "arms":
        bone = f"arm_upper_{side}" if suffix == "_upper" else f"arm_forearm_{side}"
    elif base == "legs":
        bone = f"thigh_{side}" if suffix == "_upper" else f"shin_{side}"
    else:
        bone = "chest"
    return bone, PARENT.get(bone)


def split_identity_error(
    layers: Sequence[Dict[str, object]], canvas: Tuple[int, int], rig: Dict[str, object],
    rig_dir: Path,
) -> Dict[str, object]:
    """核对"拆层后合成"与"原分层合成"是否逐像素一致（拆分不许改画面）。"""
    union_src = np.zeros(canvas[::-1], dtype=bool)
    for layer in layers:
        path = Path(str(layer.get("path") or ""))
        if path.is_file():
            vis = _visible(path)
            if vis.shape == union_src.shape:
                union_src |= vis
    union_rig = np.zeros_like(union_src)
    for layer in rig["layers"]:
        path = Path(rig_dir) / str(layer["src"])
        if not path.is_file():
            continue
        vis = _visible(path)
        x0, y0, x1, y1 = (int(v) for v in layer["box"])
        h = min(vis.shape[0], union_rig.shape[0] - y0)
        w = min(vis.shape[1], union_rig.shape[1] - x0)
        if h <= 0 or w <= 0:
            continue
        # 子层 PNG 是裁到 bbox 的，按 box 贴回整幅画布再比
        union_rig[y0:y0 + h, x0:x0 + w] |= vis[:h, :w]
    diff = int(np.logical_xor(union_src, union_rig).sum())
    return {
        "source_pixels": int(union_src.sum()),
        "rig_pixels": int(union_rig.sum()),
        "xor_pixels": diff,
        "identical": diff == 0,
    }


def load_layers(layers_dir: Path, manifest_path: Optional[Path] = None) -> Tuple[
        List[Dict[str, object]], Tuple[int, int]]:
    """从 manifest 读出层列表（``file``/``id``/``canvas`` 两种写法都兼容）。"""
    path = manifest_path or (layers_dir / "layer_manifest.json")
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    canvas_raw = data.get("canvas")
    if isinstance(canvas_raw, dict):
        canvas = (int(canvas_raw.get("width")), int(canvas_raw.get("height")))
    elif isinstance(canvas_raw, (list, tuple)) and len(canvas_raw) == 2:
        canvas = (int(canvas_raw[0]), int(canvas_raw[1]))
    else:
        canvas = CANVAS
    layers: List[Dict[str, object]] = []
    for entry in data.get("layers") or []:
        file_name = entry.get("file") or entry.get("path")
        if not file_name:
            continue
        layer_path = Path(str(file_name))
        if not layer_path.is_absolute():
            layer_path = layers_dir / layer_path.name
        layers.append({
            "name": entry.get("id") or entry.get("part_name") or entry.get("name"),
            "path": str(layer_path),
            "z": entry.get("z"),
        })
    layers.sort(key=lambda item: (item.get("z") is None, item.get("z") or 0))
    return layers, canvas


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--layers", required=True, help="分层输出目录（含图层 PNG + layer_manifest.json）")
    ap.add_argument("--manifest", default=None)
    ap.add_argument("--out", required=True, help="rig 输出目录")
    ap.add_argument("--prefix", default="source")
    args = ap.parse_args()

    layers_dir = Path(args.layers)
    layers, canvas = load_layers(
        layers_dir, Path(args.manifest) if args.manifest else None)
    rig = build_rig(layers, canvas, Path(args.out), args.prefix)
    check = split_identity_error(layers, canvas, rig, Path(args.out))
    print(json.dumps({
        "layers": len(rig["layers"]),
        "bones": len(rig["bones"]),
        "bindings": {layer["name"]: layer["assigned_bone"] for layer in rig["layers"]},
        "split_identity": check,
    }, ensure_ascii=False, indent=2))
    return 0 if check["identical"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
