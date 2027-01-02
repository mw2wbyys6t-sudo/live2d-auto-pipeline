"""Static SVG paint ownership and path-supported raster segmentation.

Only integer owner IDs travel through the fusion step. Geometry is a boundary
hint, never the source of a replacement visible colour. PNG export keeps its
original alpha. Hidden paint is recovered separately beneath opaque layers.
"""
from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

if __package__:
    from .svg_source import BOTH, semantic
else:
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from svg_source import BOTH, semantic


def _family(name):
    if name.startswith(("hair", "scalp")):
        return "hair"
    if name.startswith(("arm", "sleeve", "cuff")):
        return "arm"
    if name.startswith(("leg", "boot", "sock", "foot")):
        return "leg"
    if name.startswith(("eye", "irides", "nose", "mouth", "ear", "lip", "teeth", "tongue")):
        return "features"
    if name.startswith(("clothes", "waist", "skirt", "collar", "neckwear")):
        return "fabric"
    return name


def _slot(keys, name):
    if name not in keys:
        keys.append(name)
    return keys.index(name)+1


def _palette_regions(rgba, fg, owner, keys, witness):
    """Trace enclosed colour regions. Only move disputed boundary fragments.

    Use the original colour and edge evidence, never the final cut, to trace
    polygons. Reject limbs crossing the midline, thin strokes and feature
    boundaries. Polygon holes are excluded by intersecting the exact component.
    """
    h, w = fg.shape
    rgb = np.ascontiguousarray(rgba[:, :, :3])
    lab = cv2.cvtColor(cv2.GaussianBlur(rgb, (3, 3), .7), cv2.COLOR_RGB2LAB)
    kernel = cv2.getStructuringElement(cv2.MORPH_CROSS, (3, 3))
    gradient = cv2.morphologyEx(lab, cv2.MORPH_GRADIENT, kernel).max(2)
    cut = max(8., min(24., float(np.percentile(gradient[fg], 53))))
    interior = fg & (rgba[:, :, 3] > 96) & (gradient <= cut)
    n, labels, boxes, _ = cv2.connectedComponentsWithStats(np.uint8(interior), connectivity=4)
    area = int(fg.sum())
    seen = vertices = moved = joined = disagreements = 0
    compatible = {("hair", "hair"), ("arm", "arm"), ("fabric", "fabric"),
                  ("arm", "fabric"), ("fabric", "arm")}
    # Size and count caps also bound work on noisy photographic backgrounds.
    eligible = np.flatnonzero((boxes[1:, 4] >= max(15, area*.00013)) &
                              (boxes[1:, 4] <= .22*area))+1
    work = 0
    for label in eligible[np.argsort(-boxes[eligible, 4])[:768]]:
        x, y, bw, bh, count = map(int, boxes[label])
        if min(bw, bh) < 3 or count < bw*bh*.08:
            continue
        work += bw*bh
        if work > 12*h*w:
            break
        roi = np.s_[y:y+bh, x:x+bw]
        region = labels[roi] == label
        rings, _ = cv2.findContours(region.astype(np.uint8), cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
        curves = [cv2.approxPolyDP(c, .75, True) for c in rings]
        curves = [p for p in curves if len(p) >= 3]
        if not curves:
            continue
        polygon = np.zeros((bh, bw), np.uint8)
        cv2.fillPoly(polygon, curves, 1)
        region &= polygon > 0
        if region.sum() < .90*count:
            continue
        seen += 1
        vertices += sum(len(p) for p in curves)
        view = owner[roi]
        tally = np.bincount(view[region], minlength=len(keys)+1)
        winner = int(tally[1:].argmax())+1
        if tally[winner] == region.sum():
            continue
        disagreements += 1
        if tally[winner] < .78*region.sum():
            continue
        target = keys[winner-1]
        major = _family(target)
        # Prefer wide, filled sections over narrow bridges at a bend.
        inside = cv2.distanceTransform(np.pad(np.uint8(region), 1), cv2.DIST_L2, 3)[1:-1, 1:-1]
        if inside.max() < 1.8:
            continue
        touched = False
        for loser in np.flatnonzero(tally[1:])+1:
            if loser == winner:
                continue
            other = keys[loser-1]
            if (major, _family(other)) not in compatible:
                continue
            if target.endswith(("_L", "_R")) and other.endswith(("_L", "_R")) and target[-1]!=other[-1]:
                continue
            piece = region & (view == loser)
            # Require support from the independent edge segmentation or a
            # tiny disputed island, never unconditionally majority-smooth.
            agreed = witness[roi] == winner
            if tally[loser] <= min(20, .04*count):
                agreed |= inside > .9
            edit = piece & agreed
            if edit.any():
                view[edit] = winner
                moved += int(edit.sum())
                touched = True
        joined += int(touched)
    return {"regions": seen, "vertices": vertices, "disputed": disagreements,
            "adjusted_regions": joined, "adjusted_px": moved}


def _index(parts, fg, keys):
    result = np.zeros(fg.shape, np.uint16)
    for name, mask in parts.items():
        if np.shape(mask) != fg.shape:
            raise ValueError("部件轮廓尺寸不一致。")
        result[np.asarray(mask, bool) & fg] = _slot(keys, name)
    return result


def _custom(folder, owner, keys, fg, witness):
    """Read the native decoder's indexed mask, never a user-provided path per label."""
    folder = Path(folder)
    data = (folder/"labels.json").read_bytes()
    if len(data) > 65536:
        raise ValueError("模型标签文件过大。")
    names = json.loads(data)
    if not isinstance(names, list) or not 1 <= len(names) <= 128:
        raise ValueError("模型标签无效。")
    with Image.open(folder/"owners.png") as image:
        if image.mode != "L" or max(image.size) > 8192:
            raise ValueError("模型结果需要单通道索引图。")
        labels = np.asarray(image.resize((fg.shape[1], fg.shape[0]), Image.Resampling.NEAREST))
    edited = mapped = supported = 0
    for i, raw in enumerate(names, 1):
        key = semantic([raw]) if isinstance(raw, str) else None
        if not key or key.startswith("@"):
            continue
        part = fg & (labels == i)
        if not part.any():
            continue
        mapped += 1
        idx = _slot(keys, key)
        same = (owner == idx) | (witness == idx)
        kin = np.isin(owner, [i for i, name in enumerate(keys, 1) if _family(name) == _family(key)])
        matched = same | kin
        if np.mean(matched[part]) < .28:
            continue
        supported += 1
        # The registered decoder can contribute new islands only where
        # one other source agrees or the existing segmentation is absent.
        choose = part & (same | (owner == 0))
        if key.endswith(("_L", "_R")):
            coarse = [j for j, s in enumerate(keys, 1) if s in BOTH.values() and _family(s)==_family(key)]
            choose |= part & np.isin(owner, coarse)
        edited += int((choose & (owner != idx)).sum())
        owner[choose] = idx
    return {"labels": len(names), "mapped": mapped, "supported": supported, "adjusted_px": edited}



def _paint_groups(art, owner, keys, fg, details):
    """Walk visible paint from front to back. Accumulate original hidden colour in tiles."""
    h, w = fg.shape
    # Contiguous runs preserve an interleaved order such as hair, ear, hair.
    runs = []
    for i, (_, names) in enumerate(art.shapes):
        label = semantic(names)
        if label == "@background":
            continue
        if label and runs and runs[-1][0] == label:
            runs[-1][1].add(i)
        else:
            runs.append((label, {i}))
    budget = max(10, min(120, (80*1024**2)//(w*h), 190000//max(1, len(art.shapes))))
    if len(runs) > budget:
        # Group adjacent unlabelled paths. Never skip paint in the middle of
        # the stack and then let a shape behind it claim the same pixels.
        groups = []
        for label, items in runs:
            if groups and groups[-1][0] == label:
                groups[-1][1].update(items)
            else:
                groups.append((label, set(items)))
        runs = groups
        details["grouped"] = True
    if len(runs) > budget:
        details["limited"] = "paint_budget"
        return []
    named = {key for key, _ in runs if key}
    has_face_detail = any(key.startswith(("eye","mouth","nose")) for key in named)
    has_limbs = any(key.startswith(("arm","hand","boot","leg")) for key in named)
    has_hair = any(key.startswith("hair_") for key in named)
    cover = np.zeros_like(fg)
    hidden = []
    assigned = np.zeros_like(owner)
    original = owner.copy()
    inferred = hidden_area = 0
    for label, indices in reversed(runs):
        rendered = np.asarray(art.isolated(indices, (w, h)))
        a = rendered[:, :, 3]
        visible = fg & (a >= 24) & ~cover
        if label is None and len(indices) == 1 and visible.sum() >= 12:
            counts = np.bincount(owner[visible], minlength=len(keys)+1)
            i = int(counts[1:].argmax())+1 if keys else 0
            if i and counts[i] >= .86*visible.sum() and visible.sum() <= .15*fg.sum():
                name = keys[i-1]
                # Respect tiny high-value facial features even inside a
                # large anonymous face or fringe path.
                if _family(name) in ("arm", "hair", "fabric"):
                    allowed = [j for j, n in enumerate(keys, 1) if _family(n) == _family(name)]
                    visible &= np.isin(owner, allowed)
                    label = name
                    inferred += 1
        if label:
            idx = _slot(keys, label)
            # A named whole-body group can enclose finer unnamed eyes, lips,
            # fingers or clothes. Broad labels cannot erase those details.
            if label in ("face", "hair", "clothes_top", "clothes_bottom", "arms", "legs") and len(indices) > 1:
                keep = [i for i, name in enumerate(keys, 1)
                        if (not has_face_detail and _family(name) == "features")
                        or (not has_limbs and name.startswith(("hand_", "boot_")))
                        or (not has_hair and name.startswith("hair_"))]
                visible &= ~np.isin(owner, keep)
            if visible.any():
                owner[visible] = idx
                assigned[visible] = idx
            behind = fg & cover & (a == 255)
            if behind.any() and hidden_area + int(behind.sum()) <= 4*w*h:
                # Only author-named geometry can supply an occluded colour.
                if all(semantic(art.shapes[i][1]) == label for i in indices):
                    y, x = np.where(behind)
                    hidden.append((label, y, x, rendered[behind].copy()))
                    hidden_area += len(y)
        cover |= a >= 128
    # Two partially transparent paths can both cover the same edge.
    # Count its final owner exactly once, not the number of paint operations.
    totals = np.bincount(assigned.ravel(), minlength=len(keys)+1)
    painted = {k:int(totals[i]) for i,k in enumerate(keys,1) if totals[i]}
    details.update(scanned=len(runs), assigned_px=sum(painted.values()),
                   changed_px=int((original != owner).sum()), inferred=inferred,
                   parts=painted, hidden_candidates=hidden_area)
    return hidden


def combine(rgba, proposal, base, *, art=None, custom=None):
    """Merge identified paths and independent masks into one complete visible partition."""
    fg = rgba[:, :, 3] > 8
    if not fg.any():
        raise ValueError("原画中没有可用的人物轮廓。")
    keys = []
    owner = _index(proposal, fg, keys)
    witness = _index(base, fg, keys)
    blank = fg & (owner == 0)
    owner[blank] = witness[blank]
    facts = {"version": 1, "source": "svg" if art is not None else "raster"}
    if custom:
        facts["registered_model"] = _custom(custom, owner, keys, fg, witness)
    facts["paths"] = _palette_regions(rgba, fg, owner, keys, witness)
    hidden = []
    if art is not None:
        info = facts["svg"] = {"groups": art.groups, "shapes": len(art.shapes)}
        hidden = _paint_groups(art, owner, keys, fg, info)
    missing = fg & (owner == 0)
    facts["unassigned_before_repair"] = int(missing.sum())
    if missing.any() and owner.any():
        _, nearest = cv2.distanceTransformWithLabels(np.uint8(owner == 0), cv2.DIST_L2, 5,
                                                    labelType=cv2.DIST_LABEL_PIXEL)
        lookup = np.zeros(int(nearest.max())+1, np.uint16)
        fixed = owner != 0
        lookup[nearest[fixed]] = owner[fixed]
        owner[missing] = lookup[nearest[missing]]
    if not np.array_equal(owner != 0, fg):
        raise ValueError("路径和可见区域未能对齐，保留原图。")
    valid = np.bincount(owner.ravel(), minlength=len(keys)+1)
    parts = {k: owner == i for i, k in enumerate(keys, 1) if valid[i]}
    # A dedicated iris makes its surrounding white a completed sclera.
    # Passing it through luminance splitting again creates a second iris
    # from the dark outline. Use the composer's existing post-split names.
    aliases = {}
    for side, suffix in (("L", "left"), ("R", "right")):
        white, iris = "eye_white_"+side, "eye_iris_"+side
        if white in parts and iris in parts:
            for source, target in ((white, "eyewhite_"+suffix), (iris, "irides_"+suffix)):
                parts[target] = parts.get(target, False) | parts.pop(source)
                aliases[source] = target
    if aliases:
        hidden = [(aliases.get(k,k), y, x, p) for k,y,x,p in hidden]
        facts["aliases"] = aliases
    facts.update(parts=len(parts), foreground_px=int(fg.sum()))
    return parts, facts, hidden


def restore_underpaint(output, layers, hidden):
    """Recover real SVG pixels only beneath a different, fully opaque front part."""
    from .composer import _pixel_runs
    if not hidden:
        return {}
    cover, saved = None, {}
    for entry in reversed(layers):
        if not entry.get("visible", True) or entry.get("opacity", 255) != 255:
            continue
        name = entry["name"]
        path = Path(output)/entry["file"]
        with Image.open(path) as im:
            layer = np.array(im.convert("RGBA"))
        if cover is None:
            cover = np.zeros(layer.shape[:2], bool)
        # Only exact semantic matches. If the composer subdivided a layer,
        # never duplicate its entire hidden silhouette on every child.
        touched = np.zeros_like(cover)
        for key, y, x, rgba in hidden:
            if name != key:
                continue
            take = cover[y, x] & ~touched[y, x]
            layer[y[take], x[take]] = rgba[take]
            touched[y[take], x[take]] = True
        if touched.any():
            Image.fromarray(layer).save(path)
            saved[name] = _pixel_runs(touched)
        cover |= layer[:, :, 3] == 255
    return saved


def outline_svg(output, entries):
    """Emit compact inspection paths in canvas coordinates, including holes."""
    from xml.etree import ElementTree as ET
    ET.register_namespace("", "http://www.w3.org/2000/svg")
    root = None
    budget = 140000
    total = paths = 0
    limited = False
    for i, entry in enumerate(entries):
        with Image.open(Path(output) / entry["file"]) as im:
            alpha = np.asarray(im.getchannel("A"))
            w, h = im.size
        if root is None:
            root = ET.Element("{http://www.w3.org/2000/svg}svg", {
                "viewBox": f"0 0 {w} {h}", "width": str(w), "height": str(h)})
        rings, _ = cv2.findContours(np.uint8(alpha > 8), cv2.RETR_TREE, cv2.CHAIN_APPROX_SIMPLE)
        pieces = []
        for ring in sorted(rings, key=cv2.contourArea, reverse=True):
            pts = cv2.approxPolyDP(ring, max(.55, max(w, h)/2200), True).reshape(-1, 2)
            if len(pts) < 3:
                continue
            if total+len(pts) > budget:
                limited = True
                break
            pieces.append("M"+" ".join(f"{x},{y}" for x, y in pts)+"Z")
            total += len(pts)
        if pieces:
            color = "#{:02x}{:02x}{:02x}".format(*(48+(i*k+v)%184 for k,v in ((67,50),(83,23),(37,154))))
            ET.SubElement(root, "{http://www.w3.org/2000/svg}path", {
                "id": "part-"+str(i), "data-name": entry["name"], "fill": color,
                "stroke": "#302a52", "stroke-width": "0.55", "fill-rule": "evenodd",
                "display": "inline" if entry.get("visible", True) and entry.get("opacity",255)>0 else "none",
                "d": "".join(pieces)})
            paths += 1
    if root is not None:
        path = Path(output)/"review"/"contours.svg"
        if path.is_symlink() or path.parent.resolve().parent != Path(output).resolve():
            raise ValueError("轮廓文件路径无效。")
        ET.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)
    return {"part_paths": paths, "vertices": total, "limited": limited}


if __name__ == "__main__":
    # Called only for a freshly exported PNG set. Never trust a relative
    # layer file, a symlink, or names from an imported project as XML.
    out = Path(sys.argv[1]).resolve(strict=True)
    entries = json.loads((out/"layers.json").read_text("utf8"))["layers"]
    for item in entries:
        file = out/item["file"]
        if (file.name != item["file"] or file.suffix.lower() != ".png" or
                file.resolve(strict=True).parent != out or file.is_symlink()):
            raise ValueError("图层目录无效")
        item["name"] = "".join(c for c in item["name"][:128] if c.isprintable())
    (out/"review").mkdir(exist_ok=True)
    outline_svg(out, entries)
