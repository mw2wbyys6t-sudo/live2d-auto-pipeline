"""Recover visible ownership from silhouette topology and prompted local inference.

Only source foreground may change ownership here. Inferred pixels under
occluders are produced later and are never treated as semantic observations.
"""
from __future__ import annotations

from itertools import islice
from time import perf_counter

import cv2
import numpy as np


def _components(mask, minimum):
    n, cc, stats, _ = cv2.connectedComponentsWithStats(mask.astype("uint8"))
    for i in sorted(range(1, n), key=lambda v: -int(stats[v, 4])):
        if stats[i, 4] < minimum:
            break
        yield cc == i


def _inside(mask):
    field = cv2.distanceTransform(np.pad(mask.view("uint8"), 1), cv2.DIST_L2, 5)
    _, radius, _, (x, y) = cv2.minMaxLoc(field)
    return x-1, y-1, radius


def _runs(line):
    return np.flatnonzero(np.diff(np.r_[False, line, False])).reshape(-1, 2)


def _near(mask, radius):
    side = 2 * int(radius) + 1
    return cv2.dilate(mask.view("uint8"), np.ones((side, side), "uint8")).astype(bool)


def _assign(parts, name, pixels):
    if not pixels.any():
        return 0
    changed = int(np.count_nonzero(pixels & ~parts[name])) if name in parts else int(pixels.sum())
    for other, current in parts.items():
        if other != name:
            current[pixels] = False
    if name in parts:
        parts[name] |= pixels
    else:
        parts[name] = pixels.copy()
    return changed


def _bilateral_branches(fg):
    """Find a trunk separating into legs with two earlier, shorter lateral branches.

    Require long contiguous negative space, a centre gap that reaches the
    bottom and agreement between sides. Raised or crossed arms are ambiguous.
    """
    x, top, width, height = cv2.boundingRect(fg.view("uint8"))
    if min(width, height) < 55 or height > 2.2*width:
        return None
    bottom = top + height
    support = fg[bottom-max(2, height//36):bottom].any(0)
    feet = [(a, b) for a, b in _runs(support) if b-a > width*.065]
    if len(feet) != 2 or feet[0][1] >= feet[1][0]:
        return None
    cx = int((feet[0][1]+feet[1][0])//2)
    trunk = np.flatnonzero(fg[:bottom, cx])
    if not len(trunk):
        return None
    crotch = int(trunk[-1]+1)
    if not height*.08 < bottom-crotch < height*.51:
        return None
    groups = []
    for j in range(crotch-1, top, -1):
        runs = [(int(a), int(b)) for a, b in _runs(fg[j]) if b-a > width*.042]
        if len(runs) == 3 and runs[1][0] < cx < runs[1][1]:
            (l, a), (b, c), (d, r) = runs
            if min(a-l, r-d) > .35*max(a-l, r-d) and c-b > max(a-l, r-d):
                groups.append((j, (a+b)//2, (c+d)//2))
                continue
        if groups or j < crotch-height*.08:
            break
    if len(groups) < max(4, .046*height):
        return None
    split = groups[-1][0]
    cols = np.arange(fg.shape[1])[None, :]
    # Use actual branches, not canvas-relative strips. A foot joined to a
    # wrist invalidates that side and is never reassigned to an arm.
    free = fg.copy()
    free[:split] = False
    n, labels, stats, _ = cv2.connectedComponentsWithStats(free.view("uint8"))
    arms = []
    for is_left in (True, False):
        outside = cols < groups[-1][1] if is_left else cols > groups[-1][2]
        candidates = np.unique(labels[split][outside[0]])
        valid = [i for i in candidates if i and stats[i, 4] > .012*fg.sum()
                 and stats[i, 1]+stats[i, 3] < bottom-1 and stats[i, 3] > len(groups)]
        if not valid:
            return None
        arms.append(labels == max(valid, key=lambda i: stats[i, 4]))
    if (arms[0] & arms[1]).any() or min(a.sum() for a in arms) < .38*max(a.sum() for a in arms):
        return None
    widths = fg.sum(axis=1).astype(float)
    # The broadest row may be a sleeve, not the head. Find a local
    # constriction supported by wider material both above and below.
    begin = max(top + int(.24*height), split - int(.25*height))
    if begin >= split-3:
        return None
    band = widths[begin:split]
    prominence = np.minimum(np.maximum.accumulate(widths[:split])[begin:],
                            np.maximum.accumulate(band[::-1])[::-1]) - band
    trough = begin + int(np.argmax(prominence))
    if prominence.max() < max(3, width*.045):
        return None
    if widths[trough] > widths[split]*1.12 or split-trough > .25*height:
        return None
    for arm, limit in zip(arms, groups[-1][1:]):
        # Follow sleeve contour upwards to the shoulder indentation.
        start = np.flatnonzero(arm[split])
        outer_left = start.mean() < cx
        for j in range(split-1, trough-1, -1):
            span = np.flatnonzero(fg[j])
            if not len(span):
                break
            boundary = int(round(limit + (split-j)*(1 if outer_left else -1)*.31))
            if outer_left:
                arm[j, span[0]:min(cx, boundary)] = fg[j, span[0]:min(cx, boundary)]
            else:
                arm[j, max(cx, boundary):span[-1]+1] = fg[j, max(cx, boundary):span[-1]+1]
    return arms, trough, split, crotch, cx


def _row_transition(image, region, start, end):
    """Largest measured colour change between adjacent supported rows."""
    scores = []
    for j in range(max(1, start), min(end, len(region))):
        both = region[j] & region[j-1]
        if both.sum() < 4:
            continue
        difference = cv2.absdiff(image[j:j+1, both], image[j-1:j, both])
        scores.append((float(np.mean(difference)), j))
    return max(scores, default=(0, None))


def _repair_short_limbs(parts, rgba, fg, report):
    if parts.get("hands", np.zeros(1)).sum() > .003*fg.sum() and "arms" in parts:
        return
    anatomy = _bilateral_branches(fg)
    if anatomy is None:
        return
    arms, shoulder, armpit, crotch, cx = anatomy
    rows = np.arange(len(fg))[:, None]
    hands = np.zeros_like(fg)
    for arm in arms:
        widths = arm.sum(axis=1)
        end = np.flatnonzero(widths)[-1]+1
        # A wrist is a narrowing followed by a wider distal palm. Ignore the
        # final tapered tip and never split a uniformly wide branch by ratio.
        segment = widths[armpit:end]
        if len(segment) < 9:
            continue
        cut = int(np.argmin(segment[2:-4])) + armpit + 2
        if widths[cut]*1.18 < widths[cut+1:end].max() and widths[cut] > 2:
            hands |= arm & (rows > cut)
    joined = arms[0] | arms[1]
    torso = fg & ~joined & (rows >= shoulder) & (rows < crotch)
    legs = fg & ~joined & (rows >= crotch)
    if not torso.any() or not legs.any():
        return
    rgb = np.ascontiguousarray(rgba[..., :3])
    score, waist = _row_transition(rgb, torso, armpit, crotch)
    foot_score, feet = _row_transition(rgb, legs, crotch+2, len(fg)-2)
    # No material edge means a single garment, not an invented belt.
    if score < 12:
        waist = crotch
    if foot_score < 12:
        feet = len(fg)
    _assign(parts, "arms", joined & ~hands)
    _assign(parts, "hands", hands)
    _assign(parts, "legs", legs & (rows < feet))
    _assign(parts, "footwear", legs & (rows >= feet))
    _assign(parts, "clothes_bottom", torso & (rows >= waist))
    _assign(parts, "clothes_top", torso & (rows < waist))
    from .compact_features import resolve_head
    recovered = resolve_head(rgba, fg, cx, shoulder)
    if recovered:
        features, provenance = recovered
        support = np.logical_or.reduce(list(features.values()))
        # Replace stale feature seeds together. In particular, an estimated
        # face above the eyes must not leave behind a mouth on a hat.
        previously_unresolved = fg & (rows < shoulder) & ~support
        for current in parts.values():
            current[support | previously_unresolved] = False
        for name, observed in features.items():
            _assign(parts, name, observed)
        report["compact_head"] = provenance
    report["bilateral_branches"] = {
        "shoulder": int(shoulder), "armpit": armpit, "crotch": crotch,
        "waist_edge": int(waist), "footwear_edge": int(feet),
        "arm_pixels": int((joined & ~hands).sum()), "hand_pixels": int(hands.sum()),
        "basis": "silhouette_bifurcation_and_material_edges",
    }


class _LocalPrompts:
    """One verified SAM 2 encoder pass, shared by all proposals on this canvas."""

    def __init__(self, rgba, fg):
        from . import prompted
        encoder, self.decoder = prompted._sessions(str(prompted._model_directory()))
        pixels = rgba.copy()
        pixels[~fg] = 0
        embeddings = encoder.run(None, {"pixel_values": prompted._preprocess(pixels)})
        self.inputs = {f"image_embeddings.{i}": array for i, array in enumerate(embeddings)}
        self.fg = fg
        self.calls = 0

    def candidates(self, seed):
        h, w = self.fg.shape
        x, y, radius = _inside(seed)
        if radius < 2 or self.calls >= 12:
            return
        self.calls += 1
        inputs = dict(self.inputs, input_points=np.array([[[[x*1024/w, y*1024/h]]]], np.float32),
                      input_labels=np.ones((1, 1, 1), np.int64), input_boxes=np.zeros((1, 0, 4), np.float32))
        outputs = dict(zip([item.name for item in self.decoder.get_outputs()], self.decoder.run(None, inputs)))
        for logit, score in zip(outputs["pred_masks"][0, 0], outputs["iou_scores"][0, 0]):
            if not np.isfinite(score) or score < .72 or not np.isfinite(logit).all():
                continue
            mask = (cv2.resize(logit, (w, h)) > 0) & self.fg
            if mask[y, x]:
                yield mask, float(score), (x, y)


def _refine_regions(parts, rgba, fg, raster, report):
    labels, confidence = raster[:2]
    n = int(fg.sum())
    missing = fg & ~np.logical_or.reduce(list(parts.values()))
    if missing.sum() < max(24, n*.004):
        return
    engine = _LocalPrompts(rgba, fg)
    accepted = []
    blank = np.zeros_like(fg)
    features = np.logical_or.reduce([parts[k] for k in parts if k.startswith(
        ("eye", "irides", "mouth", "nose", "face", "brow"))] or [blank])
    def apply(name, mask, score, point, basis):
        changed = _assign(parts, name, mask & ~features)
        if changed:
            accepted.append({"target": name, "point": list(point), "model_score": round(score, 4),
                             "changed_pixels": changed, "support": basis})

    hair = parts.get("hair_front", blank) | parts.get("hair_back", blank)
    if hair.sum() > n*.02:
        best = None
        for source in ("hair_front", "hair_back"):
            seed = parts.get(source)
            if seed is None or seed.sum() < .01*n:
                continue
            for mask, score, point in engine.candidates(seed):
                overlap = (mask & hair).sum()
                if overlap < .60*hair.sum() or overlap < .48*mask.sum() or (mask & features).sum() > .13*mask.sum():
                    continue
                agreement = score*overlap/(hair | mask).sum()
                if best is None or agreement > best[0]:
                    best = agreement, mask, score, point
        if best:
            _, mask, score, point = best
            delta = mask & ~hair & (missing | parts.get("clothes_top", blank))
            apply("hair_back", delta, score, point, "head_and_hair_overlap")

    neck = parts.get("neck")
    if neck is not None and neck.any():
        for mask, score, point in engine.candidates(neck):
            if ((mask & neck).sum() > .65*neck.sum() and mask.sum() < 3*neck.sum()
                    and (mask & features).sum() < .12*mask.sum()):
                apply("neck", mask & missing & ~parts.get("hair_back", blank), score, point, "neck_overlap")
                break

    # Keep a bent sleeve together even when it crosses the torso midline.
    completed = blank.copy()
    for seed in islice(_components(parts.get("arms", blank), max(16, n*.001)), 4):
        if (seed & completed).sum() > .4*seed.sum():
            continue
        picks = []
        for mask, score, point in engine.candidates(seed):
            count = int(mask.sum())
            support = (seed & mask).sum()/seed.sum()
            if not .65*seed.sum() < count < min(.18*n, 12*seed.sum()) or support < .60 or score < .79:
                continue
            if (mask & (features | hair | completed)).sum() > .08*count:
                continue
            picks.append((score*support, mask, score, point))
        if picks:
            _, chosen, score, point = max(picks, key=lambda x: x[0])
            completed |= chosen
            apply("arms", chosen, score, point, "connected_arm_overlap")

    # A raised hand can sit higher than the face. Require class evidence,
    # skin affinity, and a neighbouring limb instead of assuming its row.
    face = parts.get("face", blank)
    if face.any() and completed.any():
        lab = cv2.cvtColor(rgba[..., :3], cv2.COLOR_RGB2LAB).astype(np.float32)
        skin = np.median(lab[face], axis=0)
        compatible = (np.linalg.norm(lab-skin, axis=2) < 41) & (np.linalg.norm(lab[..., 1:]-skin[1:], axis=2) < 15)
        seeds = np.isin(labels, (14, 15)) & (confidence >= .7) & compatible & ~features
        near_arm = _near(completed, max(3, int(np.sqrt(n)*.055)))
        for seed in islice(_components(seeds, max(18, n*.0004)), 4):
            if not (seed & near_arm).any():
                continue
            for mask, score, point in engine.candidates(seed):
                if mask.sum() > max(.035*n, seed.sum()*4) or (mask & compatible).sum() < mask.sum()*.54:
                    continue
                if (mask & seed).sum() < .52*seed.sum() or (mask & hair).sum() > .12*mask.sum():
                    continue
                apply("hands", mask, score, point, "skin_and_arm_class")
                break
        # Individual fingers may be too small for a coarse segmentation
        # decoder. Group observed skin islands only where a real gap separates
        # the raised extremity from the torso, above a neighbouring sleeve.
        for sleeve in islice(_components(completed, max(20, n*.012)), 2):
            sx, sy, sw, sh = cv2.boundingRect(sleeve.view("uint8"))
            ys, xs = np.nonzero(sleeve[sy:sy+max(2, sh//10)])
            if not len(xs):
                continue
            center = int(np.median(xs))
            window = max(3, int(np.sqrt(len(ys)*10)))
            stop = max(0, sy-2*window)
            band = np.zeros_like(fg)
            for row in range(sy-1, stop-1, -1):
                runs = [(lo, hi) for lo, hi in _runs(fg[row]) if lo-window*.25 <= center <= hi+window*.25]
                if len(runs) != 1 or runs[0][1]-runs[0][0] > 1.6*window:
                    break
                a, b = runs[0]
                band[row, a:b] = True
                center = (a+b)//2
            if (band & seeds).sum() < max(15, .001*n) or band.sum() > .04*n:
                continue
            if (band & features).any() or not (band & compatible).any():
                continue
            changed = _assign(parts, "hands", band)
            report["raised_hand_pixels"] = report.get("raised_hand_pixels", 0) + changed
    report["prompted"] = {"model": "sam2.1-hiera-tiny-int8", "encoder_passes": 1,
                          "decoder_calls": engine.calls, "accepted": accepted,
                          "score_scope": "mask_iou_prediction_not_semantic_confidence"}


def _garment_boundary(parts, fg, raster, report):
    if not {"clothes_top", "clothes_bottom"} <= parts.keys():
        return
    labels, confidence = raster[:2]
    skirt = (labels == 12) & (confidence > .70) & fg
    top = (labels == 5) & (confidence > .70) & fg
    if min(skirt.sum(), top.sum()) < .045*fg.sum():
        return
    belt = int(np.percentile(np.nonzero(skirt)[0], 2))
    rows = np.arange(len(fg))[:, None]
    lower = parts["clothes_bottom"]
    if np.count_nonzero(lower & top & (rows < belt)) < .1*lower.sum():
        return
    # Correct the seam only if both learned material classes support it.
    delta = lower & (rows < belt) & _near(top, max(2, len(fg)//70))
    report["learned_shirt_extension"] = _assign(parts, "clothes_top", delta)
    # Disconnected material below both thighs can be stockings. Require
    # support from a recognised leg and a continuous connection to legwear.
    if "legwear" in parts and "legs" in parts:
        base = parts["legwear"]
        main_skirt = next(_components(parts["clothes_bottom"], n_min := max(8, fg.sum()*.01)), None)
        if main_skirt is not None:
            below = rows > int(np.nonzero(main_skirt)[0].max())
            leg = parts["legs"] | (parts["clothes_bottom"] & below) | base
            moved = 0
            for stripe in islice(_components(leg & below, n_min), 3):
                if not (stripe & base).any() or not (stripe & np.isin(labels, [16, 17])).any():
                    continue
                anchors = stripe & (base | parts["clothes_bottom"])
                cut = int(np.percentile(np.nonzero(anchors)[0], 1))
                moved += _assign(parts, "legwear", stripe & (rows >= cut))
            report["legwear_extension"] = moved


def _fill_attached(parts, rgba, fg, report):
    """Propagate owners within visible material; leave isolated artwork for review."""
    owner = np.zeros(fg.shape, np.int32)
    # An eye or fine ink line should never grow into a large unknown patch.
    for i, key in enumerate(parts, 1):
        if key in {"arms", "hands", "legs", "legwear", "footwear", "neck", "clothes_top",
                   "clothes_bottom", "face", "hair_front", "hair_back", "ears"}:
            owner[parts[key]] = i
    lost = fg & ~np.logical_or.reduce(list(parts.values()))
    if not lost.any() or not owner.any():
        return
    # Grow through the foreground only. Prefer low colour differences across
    # neighbouring pixels, so a shirt cannot jump across transparent gaps.
    # After one dilation, visit only new frontier pixels. Scanning a 4K
    # canvas at every wave was costly even for a tiny missing outline.
    stride = fg.shape[1] + 2
    frontier = np.flatnonzero(np.pad(lost & _near(owner > 0, 1), 1))
    if not frontier.size:
        return
    owners = np.pad(owner, 1).ravel()
    todo = np.pad(lost, 1).ravel()
    rgb = np.pad(rgba[..., :3], ((1, 1), (1, 1), (0, 0))).reshape(-1, 3)
    steps = (-stride, stride, -1, 1, -stride-1, -stride+1, stride-1, stride+1)
    total = 0
    for _ in range(min(160, max(3, int(np.sqrt(fg.sum())*.12)))):
        if not frontier.size:
            break
        todo[frontier] = False
        best = np.full(len(frontier), 1024, np.int16)
        parent = np.zeros(len(frontier), np.int32)
        colours = rgb[frontier].astype(np.int16)
        children = []
        for index, step in enumerate(steps):
            neighbour = frontier + step
            cost = np.abs(colours - rgb[neighbour]).sum(1, dtype=np.int16)
            if index >= 4:
                cost += 3
            take = (owners[neighbour] > 0) & (cost < best)
            best[take], parent[take] = cost[take], owners[neighbour[take]]
            children.append(neighbour[todo[neighbour]])
        owners[frontier] = parent
        total += len(frontier)
        frontier = np.unique(np.concatenate(children))
    source = owners.reshape(-1, stride)[1:-1, 1:-1]
    yy, xx = np.nonzero(lost & (source > 0))
    chosen = source[yy, xx]
    per_layer = {}
    for i, key in enumerate(parts, 1):
        take = chosen == i
        if take.any():
            parts[key][yy[take], xx[take]] = True
            per_layer[key] = int(take.sum())
    report["propagated"] = total
    report["propagated_by_layer"] = per_layer
    report["propagation_scope"] = "adjacent_pixels_not_independent_detection"


def _repair_arm_gaps(parts, rgba, report):
    """Reclaim short clothing intrusions bounded by matching arm pixels."""
    if "arms" not in parts or "clothes_top" not in parts:
        return
    arm = parts["arms"]
    length = min(32, max(3, round(arm.shape[0] * .025)))
    closed = cv2.morphologyEx(arm.astype(np.uint8), cv2.MORPH_CLOSE,
                              np.ones((length | 1, 1), np.uint8),
                              borderType=cv2.BORDER_CONSTANT, borderValue=0)
    y, x = np.where(closed.astype(bool) & parts["clothes_top"] & ~arm)
    if not y.size:
        return
    rgb = rgba[y, x, :3].astype(np.int16)
    supported = np.ones(y.size, bool)
    for direction in (-1, 1):
        pending = np.ones(y.size, bool)
        for step in range(1, length + 1):
            row = np.clip(y + direction * step, 0, arm.shape[0] - 1)
            hit = pending & arm[row, x]
            delta = np.abs(rgb[hit] - rgba[row[hit], x[hit], :3])
            supported[hit] &= delta.max(axis=1) <= 32
            pending &= ~hit
            if not pending.any():
                break
        supported &= ~pending
    arm[y[supported], x[supported]] = True
    parts["clothes_top"][y[supported], x[supported]] = False
    report["arm_gap_pixels"] = int(supported.sum())


def _recover_paired_hair(parts, rgba, report):
    """Recover a disconnected lock only on near-symmetric frontal artwork."""
    if not {"hair_front", "hair_back", "clothes_top"} <= parts.keys():
        return
    front, back = parts["hair_front"], parts["hair_back"]
    rows, cols = np.where(front)
    if not cols.size or back.sum() < 64:
        return
    axis2 = int(cols.min() + cols.max())
    mirror = axis2 - np.arange(front.shape[1])
    valid = (mirror >= 0) & (mirror < front.shape[1])
    mirror = mirror.clip(0, front.shape[1] - 1)
    if (front & front[:, mirror] & valid).sum() < .9 * cols.size:
        return
    y, x = np.where(back)
    if min((2*x < axis2).sum(), (2*x > axis2).sum()) > .05 * x.size:
        return
    if y.max() - rows.max() < np.ptp(rows):
        return
    clothes = parts["clothes_top"] | parts.get("clothes_bottom", False)
    match = back[:, mirror] & valid & clothes & ~back
    y, x = np.where(match)
    if x.size < .9 * back.sum():
        return
    delta = np.abs(rgba[y, x, :3].astype(np.int16) - rgba[y, mirror[x], :3]).max(axis=1)
    if np.median(delta) > 12 or np.percentile(delta, 90) > 40:
        return
    # Mirrored highlights and outlines can differ sharply. Reclaim only
    # detached skirt fragments entirely adjacent to the newly recovered lock.
    match[y[delta > 80], x[delta > 80]] = False
    if "clothes_bottom" in parts and match.any():
        skirt = parts["clothes_bottom"] & ~match
        count, labels, stats, _ = cv2.connectedComponentsWithStats(skirt.astype("uint8"))
        if count > 2:
            areas = stats[:, cv2.CC_STAT_AREA]
            small = areas <= min(areas[1:].max() * .02, match.sum() * .005)
            small[0] = False
            eligible = _near(match, 1)
            small[np.unique(labels[skirt & ~eligible])] = False
            recovered = small[labels]
            match |= recovered
            report["hair_outline_pixels"] = int(recovered.sum())
    for key in ("clothes_top", "clothes_bottom"):
        if key in parts:
            parts[key] &= ~match
    back |= match
    report["paired_hair_pixels"] = int(match.sum())


def _recover_chin_arc(parts, rgba, report):
    """Keep a dark jaw line that crosses into the neck attached to the face."""
    face, neck = parts.get("face"), parts.get("neck")
    if face is None or neck is None or not face.any() or not neck.any():
        return
    y, x = np.where(neck)
    width = int(np.ptp(x)) + 1
    top = int(y.min())
    if width < 12 or abs(np.where(face)[0].max() - top) > .2 * width:
        return
    light = cv2.cvtColor(rgba[..., :3], cv2.COLOR_RGB2GRAY)
    tone = np.median(light[neck])
    if tone < 80:
        return
    ink = neck & (light < tone * .72)
    ink[top + round(.3 * width):] = False
    centre = (x.min() + x.max()) / 2
    for arc in _components(ink, 6):
        ys, xs = np.where(arc)
        if not (.3 * width < np.ptp(xs) < .87 * width
                and xs.min() < centre < xs.max() and ys.min() <= top + 1):
            continue
        if ys.max() <= top + 1 or not np.any((ys == ys.max()) & (np.abs(xs - centre) <= width * .15)):
            continue
        contact = np.where(arc & _near(face, 1))[1]
        if not contact.size or not contact.min() < centre < contact.max():
            continue
        patch = arc.copy()
        for col in np.unique(xs):
            last = ys[xs == col].max()
            patch[top:last+1, col] = neck[top:last+1, col]
        if patch.sum() <= .25 * neck.sum():
            face |= patch
            neck &= ~patch
            report["chin_arc_pixels"] = int(patch.sum())
            return


def _separate_eye_fragments(parts, report):
    """Keep small peripheral face fragments out of the blink deformer."""
    if "face" not in parts:
        return
    for name in ("eyes_left", "eyes_right"):
        if name not in parts:
            continue
        eye = parts[name]
        count, labels, stats, centers = cv2.connectedComponentsWithStats(eye.astype("uint8"))
        if count <= 2:
            continue
        main = 1 + int(stats[1:, cv2.CC_STAT_AREA].argmax())
        x, y, w, h, area = stats[main]
        if area < .8 * eye.sum() or w < 10:
            continue
        cx, cy = centers.T
        small = (stats[:, cv2.CC_STAT_AREA] <= .15 * area)
        distance = abs(cx - (x + w * .5))
        peripheral = ((cy >= y + .8 * h) & (cy <= y + 1.4 * h)
                      & (distance >= .35 * w) & (distance <= .75 * w))
        selected = small & peripheral
        selected[0] = False
        selected[main] = False
        adjacent = np.unique(labels[_near(parts["face"], 1)])
        transfer = selected[labels] & np.isin(labels, adjacent)
        if transfer.any():
            eye[transfer] = False
            parts["face"][transfer] = True
            report.setdefault("eye_fragments_to_face", {})[name] = int(transfer.sum())


def refine(parts, rgba, fg, raster, *, allow_prompts=True):
    if not parts or not fg.any():
        return parts, {}
    started = perf_counter()
    fg = np.asarray(fg, dtype=bool)
    if rgba.shape[:2] != fg.shape or any(m.shape != fg.shape for m in parts.values()):
        raise ValueError("Visible refinement requires an aligned canvas")
    out = {k: np.asarray(mask, dtype=bool) & fg for k, mask in parts.items()}
    report = {"unowned_before": int((fg & ~np.logical_or.reduce(list(parts.values()))).sum())}
    _repair_short_limbs(out, rgba, fg, report)
    if raster is not None:
        _garment_boundary(out, fg, raster, report)
        if allow_prompts and "bilateral_branches" not in report:
            try:
                _refine_regions(out, rgba, fg, raster, report)
            except (FileNotFoundError, RuntimeError, ValueError, OSError) as exc:
                report["prompted"] = {"state": "unavailable", "reason": str(exc)}
    # Resolve conflicts in the *visible* domain before the compositor
    # constructs separate, overlapping inpainted regions for animation.
    resolved = 0
    for back, front in (("hair_back", "hair_front"), ("face", "hair_front"),
                        ("face", "nose"), ("face", "mouth")):
        if back in out and front in out:
            resolved += int(np.count_nonzero(out[back] & out[front]))
            out[back] &= ~out[front]
    report["visibility_conflicts_resolved"] = resolved
    _recover_paired_hair(out, rgba, report)
    _repair_arm_gaps(out, rgba, report)
    fragments = None
    if report.get("paired_hair_pixels") and "neck" in out and out["neck"].any():
        # Separating a lock can leave tiny disconnected shirt islands on
        # the cheek and hair. Grow adjacent owners only through foreground.
        shirt = out["clothes_top"]
        collar = np.where(out["neck"])[0].min()
        candidate = shirt.copy()
        candidate[collar:] = False
        if "arms" in out:
            # Thin outline pixels attached to a sleeve can extend down the
            # forearm and seed a large spurious fill at the waist.
            width = max(3, min(9, round(shirt.shape[0] * .006) | 1))
            thick = cv2.morphologyEx(shirt.astype(np.uint8), cv2.MORPH_OPEN,
                                     np.ones((width, width), np.uint8))
            candidate |= (shirt & ~_near(thick.astype(bool), 1)
                          & _near(out["arms"], width) & ~_near(out["neck"], width))
        count, labels, stats, _ = cv2.connectedComponentsWithStats(
            (shirt & ~candidate).astype(np.uint8))
        if count > 1:
            small = stats[:, cv2.CC_STAT_AREA] < .01 * shirt.sum()
            small[0] = False
            nearby = np.unique(labels[_near(out["hair_back"] | out["neck"], 6)])
            candidate |= small[labels] & np.isin(labels, nearby)
        if candidate.sum() < .1 * shirt.sum():
            fragments = candidate
            shirt[fragments] = False
    _fill_attached(out, rgba, fg, report)
    if fragments is not None:
        shirt |= fragments & ~np.logical_or.reduce(list(out.values()))
        report["reassigned_shirt_fragments"] = int((fragments & ~shirt).sum())
    _recover_chin_arc(out, rgba, report)
    _separate_eye_fragments(out, report)
    report["unowned_after"] = int((fg & ~np.logical_or.reduce(list(out.values()))).sum())
    report["wall_seconds"] = round(perf_counter()-started, 4)
    return {k: m for k, m in out.items() if m.any()}, report
