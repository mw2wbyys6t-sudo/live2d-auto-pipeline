"""Offline semantic parsing and fusion with Studio's local fine-part detector."""
from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path

import cv2
import numpy as np

MANIFEST = json.loads(Path(__file__).with_name("anime_body_manifest.json").read_text("utf8"))
LABELS = ("hair", "headwear", "face", "eyes", "eyewear", "ears", "earwear", "nose",
          "mouth", "neck", "neckwear", "topwear", "handwear", "bottomwear",
          "legwear", "footwear", "tail", "wings", "objects")
MODES = ("auto", "fast", "standard", "professional")


def verify_bundle(folder: Path) -> Path:
    if folder.is_symlink():
        raise ValueError("模型目录不能是符号链接")
    for entry in MANIFEST["files"]:
        path = folder / entry["file"]
        if (path.parent != folder or path.is_symlink() or not path.is_file()
                or path.stat().st_size != entry["size"]):
            raise ValueError(f"模型缺失或长度错误 {path.name}")
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for block in iter(lambda: stream.read(4 << 20), b""):
                digest.update(block)
        if digest.hexdigest() != entry["sha256"]:
            raise ValueError(f"模型 SHA-256 不符 {path.name}")
    return folder / "checkpoint-18000.pt"


def checkpoint() -> Path:
    bases = [Path(p) for p in os.environ.get("LIVE2D_MODELS_DIR", "").split(os.pathsep) if p]
    bases += [Path(os.environ[key]) for key in ("HUGGINGFACE_HUB_CACHE", "HF_HOME") if os.getenv(key)]
    if os.getenv("LIVE2D_DATA_DIR"):
        bases.append(Path(os.environ["LIVE2D_DATA_DIR"]) / "hf-cache")
    if os.getenv("APPDATA"):
        bases.append(Path(os.environ["APPDATA"]) / "PygmalionStudio" / "hf-cache")
    bases += [Path(sys.executable).resolve().parent.parent / "models",
              Path(__file__).resolve().parents[2] / "models"]
    errors = []
    for base in dict.fromkeys(bases):
        directory = base / MANIFEST["name"]
        if directory.is_dir():
            try:
                return verify_bundle(directory)
            except (ValueError, OSError) as exc:
                errors.append(str(exc))
    if errors:
        raise ValueError("精细分层模型校验失败。" + errors[-1])
    raise FileNotFoundError("未安装 anime-body 精细分层模型，请安装完整版或改用标准分层")


def predict_labels(rgba: np.ndarray, weights: Path):
    from .inference_guard import cpu_threads, require_commit
    require_commit(weights.stat().st_size + (1 << 30))
    from core.optional_runtime import activate
    activate("diffusion")
    import torch
    from core.segment_engine.anime_body_network import BodyNetwork

    y, x = np.where(rgba[..., 3] > 25)
    if x.size < 128:
        raise ValueError("角色有效像素过少")
    region = np.s_[y.min():y.max()+1, x.min():x.max()+1]
    crop = rgba[region]
    rgb = (crop[..., :3].astype(np.float32) * (crop[..., 3:4].astype(np.float32) / 255)).astype(np.uint8)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    previous_threads = torch.get_num_threads()
    try:
        torch.set_num_threads(min(cpu_threads(6), previous_threads))
        model = BodyNetwork(weights, device)
        winner = np.zeros(crop.shape[:2], np.float32)
        labels = np.full(winner.shape, -1, np.int16)
        index = 0
        for scores in model.predict(rgb):
            if not np.isfinite(scores).all():
                raise RuntimeError("部件概率无效")
            for plane in scores:
                better = plane > winner
                labels[better] = index
                np.maximum(winner, plane, out=winner)
                index += 1
        if index != len(LABELS):
            raise RuntimeError("部件类别数不匹配")
    finally:
        torch.set_num_threads(previous_threads)
    result = np.full(rgba.shape[:2], -1, np.int16)
    result[region] = labels
    result[rgba[..., 3] <= 8] = -1
    return result, device


def _boot_transition(legs, rgb):
    """Look for a sustained material change on both legs, never split by height alone."""
    y, x = np.nonzero(legs)
    if y.size < 400 or np.ptp(y) < 90:
        return np.zeros_like(legs)
    # A median over all pixels cuts into the larger leg when one side is
    # foreshortened. Use the centre of the silhouette without stray outliers.
    split = np.percentile(x, [1, 99]).mean()
    xx = np.arange(legs.shape[1])
    cuts = []
    boot = np.zeros_like(legs)
    for half in (legs & (xx < split), legs & (xx >= split)):
        rows = np.nonzero(half)[0]
        if rows.size < 150:
            return np.zeros_like(legs)
        height = int(np.ptp(rows))
        band = max(3, height // 28)
        start = int(rows.min() + height * .57)
        stop = int(rows.max() - height * .09)
        candidates = []
        for cut in range(start, stop):
            above = rgb[cut-band:cut][half[cut-band:cut]]
            below = rgb[cut:cut+band][half[cut:cut+band]]
            if min(len(above), len(below)) < 20:
                continue
            upper, lower = np.median(above, 0), np.median(below, 0)
            delta = lower - upper
            change = np.linalg.norm(delta)
            # Low-contrast boots: insist on BOTH a hue change (not just
            # shading) and a widening shaft that retains the new material.
            if change < 36:
                if (change < 22 or np.linalg.norm(delta - delta.mean()) < 17
                        or len(below) < 1.10 * len(above)):
                    continue
                beyond = rgb[cut+band:cut+3*band][half[cut+band:cut+3*band]]
                if len(beyond) < 20:
                    continue
                tail = np.median(beyond, 0)
                if np.linalg.norm(tail - lower) >= np.linalg.norm(tail - upper):
                    continue
            candidates.append((change, cut, upper, lower))
        if not candidates:
            return np.zeros_like(legs)
        _, cut, upper, lower = max(candidates, key=lambda item: item[0])
        cuts.append(cut)
        # Trace the curved top inside a narrow strip around the paired cuts.
        # A contiguous suffix per column keeps isolated lace/ink on the boot.
        roi = np.s_[cut-band:cut+band]
        strip = rgb[roi].astype(np.float32)
        material = lower - upper
        vote = np.clip(((strip - (upper + lower) * .5) @ material)
                       / (material @ material), -.5, .5) * half[roi]
        costs = np.cumsum(vote, axis=0)
        contour = np.argmin(costs, axis=0) + 1
        contour[~half[roi].any(axis=0)] = band
        contour = cv2.medianBlur(contour.astype(np.float32)[None], 5)[0]
        contour = np.clip(contour, .50 * band, 1.5 * band)
        boot[cut+band:] |= half[cut+band:]
        boot[roi] |= half[roi] & (np.arange(2 * band)[:, None] >= contour)
    if abs(cuts[0] - cuts[1]) > .065 * np.ptp(y):
        return np.zeros_like(legs)
    return boot


def _terminal_hands(arms, hints, face, shirt, rgb, cx):
    """Recover terminal fingers, including a raised hand, without copying sleeve highlights."""
    skin = np.median(rgb[face], 0)
    rows, cols = np.nonzero(arms)
    colors = rgb[rows, cols].astype(np.float32)
    # RGB proximity alone makes white sleeves look like skin. Check the
    # chromatic component independently, allowing darker shaded fingertips.
    diff = colors - skin
    tone = (np.linalg.norm(diff - diff.mean(1, keepdims=True), axis=1) <
            max(12., .48 * np.linalg.norm(skin - skin.mean())))
    seeds = np.zeros_like(arms)
    seeds[rows, cols] = tone & (np.linalg.norm(diff, axis=1) < 100)
    hands = np.zeros_like(arms)
    shirt_rows = np.flatnonzero(shirt.any(1))
    for side in (cols < cx, cols >= cx):
        if side.sum() < 100:
            continue
        ys, xs = rows[side], cols[side]
        y0, y1, x0, x1 = ys.min(), ys.max()+1, xs.min(), xs.max()+1
        box = np.s_[y0:y1, x0:x1]
        limb, support = arms[box], hints[box]
        height, width = limb.shape
        n, components, stats, _ = cv2.connectedComponentsWithStats(seeds[box].astype('uint8'))
        # A contiguous skin patch near the end of a hanging arm. Grow only
        # within its terminal silhouette to include outlines and nail colours.
        for idx in range(1, n):
            x, y, w, h, area = stats[idx]
            if (area < 16 or h < .07 * height or y+h < .88 * height
                    or y < .52 * height or (support & (components == idx)).sum() < .2 * area):
                continue
            patch = limb.copy()
            patch[:y] = False
            _, owners = cv2.connectedComponents(patch.astype('uint8'))
            hand = owners == owners[components == idx][0]
            if area >= .32 * hand.sum():
                hands[box] |= hand
        # On a raised arm the salient finger runs ABOVE the shoulder line.
        # Follow the connected palm to its wrist instead of cutting the finger
        # into upper-arm and hand fragments at the body midline.
        if not shirt_rows.size or shirt_rows[0] - y0 < .08 * height:
            continue
        tip = seeds[box].copy()
        tip[round(.34 * height):] = False
        ty, tx = np.nonzero(tip)
        if (ty.size < 30 or ty.min() > .05 * height
                or np.ptp(tx) < 6 or np.ptp(ty) < .12 * height):
            continue
        span = int(np.ptp(tx)) + 1
        pad = max(2, round(.07 * span))
        palm = limb.copy()
        palm[min(round(.45*height), int(ty.max()) + round(.48 * span)):] = False
        palm[:, :max(0, int(tx.min()) - pad)] = False
        palm[:, int(tx.max()) + pad + 1:] = False
        _, owners = cv2.connectedComponents(palm.astype('uint8'))
        hand = owners == owners[ty[0], tx[0]]
        if .04 * limb.sum() < hand.sum() < .42 * limb.sum():
            hands[box] |= hand
    return hands


def _crossing_sleeve(parts, rgb, cx):
    """Keep a forearm crossing the torso on the elbow side of the opposite wrist."""
    if not all(key in parts for key in ("arms", "hands", "clothes_top")):
        return False
    arm, hand, shirt = (parts[key] for key in ("arms", "hands", "clothes_top"))
    y, x = np.nonzero(arm)
    hy, hx = np.nonzero(hand)
    if not (len(y) and len(hy)) or np.ptp(y) < 80 or hy.max() > np.median(y):
        return False
    # Work with the raised hand on the viewer's left. The opposite sleeve
    # should pass the torso centre and reach the inside of this elbow.
    step = 1 if np.median(hx) < cx else -1
    if step < 0:
        cx = arm.shape[1] - 1 - cx
    arm, shirt, rgb = (a[:, ::step] for a in (arm, shirt, rgb))
    top, bottom = int(y.min()), int(y.max())
    height = bottom - top
    columns = np.arange(arm.shape[1])
    mid = arm[top+height//3:top+2*height//3].mean(0) > .70
    near = np.flatnonzero(mid & (columns < cx))
    far = np.flatnonzero(mid & (columns >= cx))
    if not len(near) or not len(far) or far.min()-near.max() < .2 * np.ptp(x):
        return False
    left, right = int(near.max()), int(far.min())
    bridge = np.s_[top+height*2//3:bottom+1, left:right+1]
    existing = arm[bridge]
    if existing.any(0).mean() < .85:
        return False
    sleeve = np.median(rgb[bridge][existing], axis=0)
    cloth = shirt[top+height//3:top+height*2//3, left:right+1]
    if not cloth.any():
        return False
    fabric = np.median(rgb[top+height//3:top+height*2//3, left:right+1][cloth], axis=0)
    # A narrow missing island in the sleeve can be mislabelled as torso.
    # Only restore continuous matching material in the supported bridge.
    add = np.zeros_like(arm)
    if np.linalg.norm(sleeve - fabric) > 48:
        matched = np.linalg.norm(rgb[bridge] - sleeve, axis=2) < 35
        eligible = matched & (existing | shirt[bridge])
        _, ids = cv2.connectedComponents(eligible.astype("uint8"))
        supported = np.bincount(ids[matched & existing], minlength=1)
        keep = np.flatnonzero(supported >= max(12, existing.sum() * .20))
        add[bridge] = shirt[bridge] & np.isin(ids, keep) & (ids != 0)
    complete = arm | add
    # Do not classify two merely adjacent arms as a crossed pair.
    crossing = np.flatnonzero(complete[bridge].all(1))
    if not crossing.size:
        return False
    # Above the crossing keep both original upper-arm outlines, including
    # protruding sleeve trim. Shift ownership only at the point of contact.
    contact_y = top + height*2//3
    limit = np.where(np.arange(arm.shape[0]) < contact_y, cx, left)
    near_arm = complete & (columns <= limit[:, None])
    far_arm = complete & ~near_arm
    for limb in (near_arm, far_arm):
        _, _, stats, _ = cv2.connectedComponentsWithStats(limb.astype('uint8'))
        if not limb.any() or stats[1:, 4].max() < limb.sum() * .90:
            return False
    parts.pop("arms")
    parts["arm_R" if step > 0 else "arm_L"] = near_arm[:, ::step]
    parts["arm_L" if step > 0 else "arm_R"] = far_arm[:, ::step]
    parts["clothes_top"] &= ~add[:, ::step]
    return True


def fuse_labels(labels, rgba, baseline):
    fg = rgba[..., 3] > 8
    valid = fg & (labels >= 0) & (labels < len(LABELS))
    hist = np.bincount(labels[valid], minlength=len(LABELS))
    coverage = float(valid.sum() / max(1, fg.sum()))
    detected = {name: int(n) for name, n in zip(LABELS, hist) if n}
    if coverage < .45 or (hist >= 12).sum() < 3 or hist.max() > .85 * valid.sum():
        raise ValueError("语义覆盖不足或类别坍缩，请检查透明背景和图像内容")
    # Bridge small, low-confidence gaps within the silhouette, e.g. a sleeve
    # crossing a blouse. Leave large unknown regions to the local detector.
    distance, owner = cv2.distanceTransformWithLabels(
        (~valid).astype(np.uint8), cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)
    lut = np.full(int(owner.max()) + 1, -1, np.int16)
    lut[owner[valid]] = labels[valid]
    use = fg & (distance <= max(2, min(12, max(fg.shape) // 120)))
    resolved = np.where(use, lut[owner], -1)
    out = {}
    mapping = dict(topwear="clothes_top", bottomwear="clothes_bottom",
                   handwear="arms", legwear="legs", objects="accessories")
    for i, name in enumerate(LABELS):
        mask = resolved == i
        if mask.any():
            out[mapping.get(name, name)] = mask
    empty = np.zeros_like(fg)
    x = np.arange(fg.shape[1])
    y = np.arange(fg.shape[0])[:, None]
    face = out.get("face", empty)
    fy, fx = np.nonzero(face)
    cx = (np.percentile(fx, 2) + np.percentile(fx, 98)) * .5 if fx.size else fg.shape[1] * .5
    if "eyes" in out:
        eyes = out.pop("eyes")
        out["eyes_left"], out["eyes_right"] = eyes & (x < cx), eyes & (x >= cx)
    if "hair" in out:
        hair = out.pop("hair")
        front = hair & baseline.get("hair_front", empty)
        if fx.size:
            fw = max(1, np.percentile(fx, 98) - np.percentile(fx, 2))
            # A strand over the chest must stay in front of the clothing.
            chest = cv2.dilate(out.get("clothes_top", empty).astype("uint8"),
                               np.ones((7, 7), np.uint8)).astype(bool)
            reach = (y > np.median(fy)) & (np.abs(x - cx) < 1.45 * fw)
            front = hair & ((np.abs(x - cx) <= .60 * fw) | (chest & reach) | (front & reach))
            # Grow seeds inside the strand, limited to the frontal region.
            for _ in range(3):
                grown = cv2.dilate(front.astype("uint8"), np.ones((7, 7), np.uint8))
                front |= hair & reach & (grown > 0)
        out["hair_front"], out["hair_back"] = front, hair & ~front
    if fx.size:
        for name in ("eyebrows", "mouth", "nose", "eyes_left", "eyes_right"):
            if name in baseline and not out.get(name, empty).any():
                mask = baseline[name] & face
                if 0 < mask.sum() < .15 * fx.size:
                    out[name] = mask
                    face &= ~mask
        if "arms" in out and face.any():
            hands = _terminal_hands(out["arms"], baseline.get("hands", empty), face,
                                    out.get("clothes_top", empty), rgba[..., :3], cx)
            if 16 <= hands.sum() < .45 * out["arms"].sum():
                out["hands"] = hands
                out["arms"] &= ~hands
    if "legs" in out and "footwear" not in out:
        boots = _boot_transition(out["legs"], rgba[..., :3])
        if boots.any():
            out["footwear"] = boots
            out["legs"] &= ~boots
    remaining = fg & ~use
    for name, mask in baseline.items():
        extra = remaining & mask
        if extra.any():
            out[name] = out.get(name, empty) | extra
            remaining &= ~extra
    if remaining.any():
        out["accessories"] = out.get("accessories", empty) | remaining
    crossed = _crossing_sleeve(out, rgba[..., :3], cx)
    return {k: m for k, m in out.items() if m.any()}, {
        "positive_coverage": round(coverage, 5), "semantic_pixels": detected,
        "local_fallback_pixels": int((fg & ~use).sum()),
        "crossing_sleeve": crossed,
        "review": [name for name in ("eyes_left", "eyes_right", "mouth") if not out.get(name, empty).any()],
    }


def refine(rgba, baseline, mode="auto"):
    if mode not in MODES:
        raise ValueError(f"未知分层模式 {mode}")
    report = {"requested_mode": mode, "engine": "self_split_52"}
    if mode in ("fast", "standard"):
        return baseline, report
    try:
        weights = checkpoint()
        labels, device = predict_labels(rgba, weights)
        parts, evidence = fuse_labels(labels, rgba, baseline)
        return parts, {**report, **evidence, "engine": "anime_body_52", "device": device,
                       "revision": MANIFEST["revision"]}
    except Exception as exc:
        if mode == "professional":
            raise RuntimeError(f"精细分层失败。{exc}") from exc
        return baseline, {**report, "fallback_reason": str(exc)}
