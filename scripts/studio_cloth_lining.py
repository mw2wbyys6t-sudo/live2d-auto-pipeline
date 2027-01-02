"""Add a reversible lining, hidden hair joins and transparent RGB padding.

Usage: python studio_cloth_lining.py path/to/layers.json
Outputs a sibling directory. Does not modify a project or replace edited meshes.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from uuid import uuid4

import cv2
import numpy as np
from PIL import Image


def _bbox(m):
    x, y, w, h = cv2.boundingRect(m.astype(np.uint8))
    if not w or not h:
        raise ValueError("需要能辨认的上衣和腰带")
    return x, y, w, h


def _dilate(m, r):
    size = 2 * r + 1
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (size, size))
    return cv2.dilate(m.astype(np.uint8), k) != 0


def lining(layers, rest):
    """Use cover at rest to limit a torso backing to opaque garment joins."""
    a = {key: value[:, :, 3] >= 192 for key, value in layers.items()}
    top, waist = a["clothes_top"], a["waistband"]
    x, y, w, h = _bbox(top)
    bx, by, bw, bh = _bbox(waist)
    if w < 32 or h < 32 or not (.35*w < bw < 1.65*w and y + h*.42 < by <= y + h*1.12):
        raise ValueError("腰带和上衣位置不匹配，请先检查分层")
    if abs(x + .5*w - bx - .5*bw) > .20*w or bh > .45*h:
        raise ValueError("衣物中心偏差或腰带高度过大")
    # Don't attach distant hair, a raised hand or trailing garment details.
    row, col = np.ogrid[:rest.shape[0], :rest.shape[1]]
    near_top = (col >= x) & (col < x+w) & (row >= y) & (row < by)
    near_waist = (col >= bx) & (col < bx+bw) & (row >= by) & (row < by+bh)
    radius = max(3, min(48, round(w*.18)))
    # Use a fill of the upper outline restricted to places hidden by the
    # current drawing. The facing edge can move away during a head turn.
    contour = np.zeros(top.shape, np.uint8)
    hull = cv2.convexHull(cv2.findNonZero(top.astype(np.uint8)))
    cv2.fillConvexPoly(contour, hull, 1)
    opaque = rest[:, :, 3] == 255
    interior = cv2.erode(opaque.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    bodice = near_top & (contour > 0) & _dilate(top, radius)
    belt = _dilate(near_waist & waist, max(3, round(.08*w)))
    protected = interior & (bodice | belt)
    if protected.sum() < 64:
        raise ValueError("可补画的衣物遮挡范围不足")
    # The underlay must not repeat hair accessories or primary contour lines.
    # Extend colour from the closest opaque textile, with a low-pass blend
    # under the moving edge to reduce line duplication and colour discontinuity.
    material = top | waist
    for name in ("collar", "clothes_bottom"):
        if name in a:
            material = material | a[name]
    samples = interior & material & (rest[:, :, :3].max(axis=2) > 32)
    if samples.sum() < 32:
        raise ValueError("衣料色样不足")
    _, ids = cv2.distanceTransformWithLabels(
        (~samples).astype(np.uint8), cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)
    palette = np.zeros((int(ids.max()) + 1, 3), np.uint8)
    palette[ids[samples]] = rest[:, :, :3][samples]
    smooth = cv2.GaussianBlur(palette[ids], (0, 0), max(1., .012*w))
    back = np.zeros_like(rest)
    back[protected, :3] = smooth[protected]
    back[protected, 3] = 255
    return back


def _gutter(texture):
    """Extend RGB by one texel for the straight-alpha bilinear sampler."""
    covered = texture[:, :, 3] > 0
    if not covered.any():
        return 0
    x, y, w, h = _bbox(covered)
    roi = np.s_[max(0, y-1):y+h+1, max(0, x-1):x+w+1]
    mask = covered[roi]
    dist, labels = cv2.distanceTransformWithLabels(
        (~mask).astype(np.uint8), cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)
    rim = (~mask) & (dist < 1.5)
    rgb = texture[roi][:, :, :3]
    values = np.zeros((int(labels.max()) + 1, 3), np.uint8)
    values[labels[mask]] = rgb[mask]
    rgb[rim] = values[labels[rim]]
    return int(rim.sum())


def reconnect_locks(texture, covered):
    """Connect close, similarly coloured back-hair regions under occluders."""
    mask = texture[:, :, 3] >= 160
    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8))
    if count <= 2 or count > 128:
        return 0
    main = int(stats[1:, 4].argmax()) + 1
    primary = labels == main
    max_gap = min(64, max(4, round(.15*stats[main, 3])))
    distance, ids = cv2.distanceTransformWithLabels(
        (~primary).astype(np.uint8), cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)
    points = np.zeros((int(ids.max())+1, 2), np.int32)
    points[ids[primary]] = np.argwhere(primary)
    filled = 0
    for i in range(1, count):
        if i == main or stats[i, 4] < max(16, .018*stats[main, 4]):
            continue
        x, y, w, h, _ = map(int, stats[i])
        box = np.s_[y:y+h, x:x+w]
        cost = np.where(labels[box] == i, distance[box], np.inf)
        if not 2 <= cost.min() <= max_gap:
            continue
        r, c = np.unravel_index(cost.argmin(), cost.shape)
        r, c = int(r+y), int(c+x)
        u, v = map(int, points[ids[r, c]])
        color1, color2 = [texture[j, k, :3].astype(float) for j, k in ((r, c), (u, v))]
        if np.linalg.norm(color1-color2) > 58:
            continue
        dr, dc = u-r, v-c
        length = np.hypot(dr, dc)
        thickness = max(2., min(10., .36*min(w,h), .30*length))
        # Follow the larger strand into a smaller wisp. Curvature is measured
        # in the local normal frame and tapers to zero at both attachment points.
        sign = -1. if dc >= 0 else 1.
        bend = sign * min(8., .20*length)
        bridge = np.zeros(mask.shape, np.uint8)
        box0 = np.s_[max(0,min(r,u)-22):min(mask.shape[0],max(r,u)+23), max(0,min(c,v)-22):min(mask.shape[1],max(c,v)+23)]
        gy,gx = np.ogrid[box0]
        along = ((gy-r)*dr + (gx-c)*dc)/(length*length)
        t0 = np.clip(along, 0., 1.)
        offset = ((gy-r)*dc-(gx-c)*dr)/length - bend*np.sin(np.pi*t0)
        width = np.maximum(1.5, .5*thickness*(.68+.32*t0-.22*np.sin(np.pi*t0)))
        bridge[box0] = (np.hypot(offset,(along-t0)*length) <= width)
        region = (bridge > 0) & (texture[:, :, 3] == 0)
        if not region.any() or covered[region].mean() < .88:
            continue
        # Crop at the original silhouette. Require a genuine connection to
        # both patches without crossing an exposed background pixel.
        region &= covered
        _, connected = cv2.connectedComponents((region | primary | (labels == i)).astype(np.uint8))
        if connected[r,c] != connected[u,v]:
            continue
        region &= connected == connected[u,v]
        # Shade edges in the local strand direction, sampling both ends.
        t = t0[region[box0]][:,None]
        transverse = (offset/width)[region[box0]]
        # Sample local strand pigments instead of dark outline texels.
        for point, label, color in (((r,c),i,color1),((u,v),main,color2)):
            py, px = point
            local = (labels[box0] == label) & ((gx-px)**2+(gy-py)**2 <= thickness**2)
            if local.sum() >= 4:
                samples = texture[box0][local,:3]
                pigment = np.percentile(samples, 65, axis=0)
                color[:] = .16*color + .84*pigment
        shade = .98 - .20*transverse**2 + .07*np.exp(-((transverse-.20)/.22)**2)
        texture[region, :3] = np.clip(((1.-t)*color1+t*color2)*shade[:, None], 0, 255)
        texture[region, 3] = 255
        filled += int(region.sum())
    return filled


def build(path: Path, output: Path | None = None):
    path = path.resolve(strict=True)
    if path.name.lower() != "layers.json" or path.stat().st_size > 8*1024**2:
        raise ValueError("请选择分层输出目录中的 layers.json")
    doc = json.loads(path.read_text(encoding="utf-8-sig"))
    items = doc["layers"]
    if not isinstance(items, list) or not all(isinstance(x, dict) for x in items):
        raise ValueError("图层清单格式错误")
    w, h = doc["canvas"]
    if (not all(type(i) is int and 0 < i <= 4096 for i in (w, h))
            or not 2 <= len(items) < 128 or w*h*(len(items)+2) > 150_000_000):
        raise ValueError("画布或图层超出处理范围")
    if "clothes_top_lining" in {x["name"] for x in items}:
        raise ValueError("此输出已经包含衬底")
    if any(layer.get("id") for layer in items):
        raise ValueError("只能使用首次分层清单，避免丢失旧工程的绑定和手调数据")
    out = output.absolute() if output else path.parent.with_name(path.parent.name + "-lining")
    if out.exists() or out.is_symlink():
        raise FileExistsError(f"保留已有目录，请另选输出位置：{out}")
    if out.resolve().is_relative_to(path.parent):
        raise ValueError("请将新副本保存在原分层目录外面")
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out.parent, prefix=".lining-") as tmp:
        dest = Path(tmp) / "layers"
        dest.mkdir()
        rest = Image.new("RGBA", (w, h))
        layers = {}
        names = {"clothes_top_lining.png"}
        for layer in items:
            name, filename = layer["name"], layer["file"]
            file = Path(filename)
            if (not isinstance(name, str) or file.name != filename or file.suffix.lower() != ".png"
                    or any(c in filename for c in (":", "/", "\\")) or not isinstance(layer.get("visible", True), bool)
                    or filename.casefold() in names):
                raise ValueError("清单中存在异常或重复的图层文件")
            names.add(filename.casefold())
            source = (path.parent / file).resolve(strict=True)
            if source.parent != path.parent or not source.is_file():
                raise ValueError("图层文件不在清单目录内")
            shutil.copyfile(source, dest / file)
            with Image.open(dest / file, formats=["PNG"]) as original:
                if original.size != (w, h):
                    raise ValueError("图层尺寸不一致")
                img = original.convert("RGBA")
            if not layer.get("visible", True):
                continue
            if layer.get("opacity", 255) != 255:
                raise ValueError("仅支持未调整不透明度的原始分层")
            if name in ("clothes_top", "waistband", "collar", "clothes_bottom"):
                if name in layers:
                    raise ValueError("存在同名衣物图层")
                layers[name] = np.array(img)
            rest.alpha_composite(img)
        if not {"clothes_top", "waistband"} <= layers.keys():
            raise ValueError("需要单独的 clothes_top 与 waistband 图层")
        pixels = lining(layers, np.asarray(rest))
        backing = Image.fromarray(pixels)
        if Image.alpha_composite(backing, rest).tobytes() != rest.tobytes():
            raise ValueError("衬底影响了静态原画，已停止输出")
        above = np.zeros((h,w), bool)
        padded = joined = 0
        for layer in reversed(items):
            if not layer.get("visible", True):
                continue
            current = dest / layer["file"]
            with Image.open(current) as im:
                rgba = np.array(im.convert("RGBA"))
            n = layer["name"]
            if n in {"hair_back", "hair_back_right", "hair_back_left"}:
                added = reconnect_locks(rgba, above)
                if added:
                    joined += added
                    layer.update(completion_lock_bridge_pixels=added, review_required=True,
                                 completion_evidence_scope="source_pixels_before_extension")
            if n.startswith(("hair_", "clothes_", "arm_", "skirt_", "hand_", "cuff_", "waistband", "collar")):
                rim = _gutter(rgba)
                layer["completion_edge_rgb_padding"] = rim
                padded += rim
                Image.fromarray(rgba).save(current)
            above |= rgba[:, :, 3] == 255
        _gutter(pixels)
        Image.fromarray(pixels).save(dest / "clothes_top_lining.png")
        check = Image.fromarray(pixels)
        for layer in items:
            if layer.get("visible", True):
                with Image.open(dest / layer["file"]) as im:
                    check.alpha_composite(im.convert("RGBA"))
        visible = np.asarray(rest)[:, :, 3] != 0
        if not np.array_equal(np.asarray(rest)[visible],np.asarray(check)[visible]) or not np.array_equal(
                np.asarray(rest)[:, :, 3],np.asarray(check)[:, :, 3]):
            raise ValueError("动态补画改变静态可见像素，已停止输出")
        top = next(x for x in items if x["name"] == "clothes_top")
        count = int(np.count_nonzero(pixels[:, :, 3]))
        items.insert(0, dict(name="clothes_top_lining", file="clothes_top_lining.png",
                             visible=True, opacity=255, group_path=top.get("group_path", ""),
                             parent_part=top.get("parent_part", "Part_UpperBody"),
                             part_id="Part_TorsoLining_" + uuid4().hex[:8],
                             display_name_cn="上衣衬底", synthesized=True,
                             status="synthesized", provenance="synthesized",
                             completion_method="cloth_extension", completed_pixels=count,
                             completion_evidence={"basis": "covered_at_rest", "is_learned": False,
                                                  "original_files_changed": 0},
                             review_required=True))
        doc["review_required"] = True
        doc["completion_lining"] = {"pixels": count, "original_layers": len(items)-1,
                                    "hair_occluded_fill_pixels": joined, "zero_alpha_gutter_pixels": padded,
                                    "rest_composite_verified": True, "review_required": True}
        doc.setdefault("completion_method_counts", {})["cloth_extension"] = 1
        if "layer_count" in doc:
            doc["layer_count"] = len(items)
        (dest / "layers.json").write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
        dest.rename(out)
    return out / "layers.json"


def main():
    parser = argparse.ArgumentParser(description="在自动分层结果旁生成带独立上衣衬底的新副本")
    parser.add_argument("layers", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        print(build(args.layers, args.output))
    except (OSError, KeyError, ValueError, TypeError, AttributeError, cv2.error) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
