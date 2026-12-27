"""Recover observable features on flat-shaded characters with a known shoulder.

The arm/torso gaps supply scale, not the position of the eyes. Require two
similar, high-contrast islands on a common colour field. Single optical
devices need a separate enclosing ring and a visible light inside the ring.
All returned pixels come from the input silhouette.
"""
from __future__ import annotations

import cv2
import numpy as np


def _blobs(mask, minimum):
    n, labels, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8))
    for index in sorted(range(1, n), key=lambda i: -int(stats[i, 4]))[:32]:
        if stats[index, 4] < minimum:
            break
        yield tuple(map(int, stats[index])), labels == index


def _dominant(lab):
    if len(lab) < 8:
        return None
    values = lab.astype(np.int32) // 8
    bins = (values[:, 0] * 32 + values[:, 1]) * 32 + values[:, 2]
    counts = np.bincount(bins)
    if counts.max() < .18 * len(lab):
        return None
    return np.median(lab[bins == counts.argmax()], axis=0).astype(np.float32)


def _lens(items, bright, fg, cx, shoulder, scale):
    for (x, y, w, h, total), mask in items:
        if not (.11 * scale < w < .30 * scale and .83 < w/h < 1.2
                and .45 < total/(w*h) < .83 and abs(x + w/2 - cx) < w*.42):
            continue
        contours, hierarchy = cv2.findContours(mask.view("uint8"), cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
        if len(contours) < 2:
            continue
        shell = np.zeros_like(mask, dtype=np.uint8)
        cv2.drawContours(shell, contours, int(np.argmax([cv2.contourArea(c) for c in contours])), 1, -1)
        hole = shell.astype(bool) & ~mask & fg
        if not (.045*total < hole.sum() < .42*total and (hole & bright).sum() > .65*hole.sum()):
            continue
        # No evidence for a second eye, hair, mouth, or skin. Preserve the
        # whole rigid panel as a single face layer with independent optics.
        domain = fg.copy()
        domain[shoulder:] = False
        optics = (mask | hole) & domain
        return {"face": domain & ~optics, "irides_center": optics}, {
            "basis": "concentric_luminous_aperture", "eyes": [[x + w/2, y + h/2]],
            "needs_review": True, "base_end": int(shoulder),
        }


def _pair(items, cx, scale):
    choices = []
    for i, (box, a) in enumerate(items):
        x, y, w, h, n = box
        for (u, v, dw, dh, m), b in items[i+1:]:
            if u < x:
                continue
            dx, dy = u + dw/2 - x - w/2, v + dh/2 - y - h/2
            if not (.17*scale < dx < .54*scale and abs(dy) < dx*.32
                    and .34 < n/m < 2.95 and .54 < h/dh < 1.85
                    and x+w*.5 < cx < u+dw*.5):
                continue
            error = abs((u+dw/2 + x+w/2)*.5 - cx)
            if error > .28*dx or min(h, dh) < .19*dx or max(h, dh) > .72*dx:
                continue
            choices.append((min(n, m)/(1 + (abs(dy)+error)/dx), a, b))
    return max(choices, key=lambda item: item[0])[1:] if choices else None


def _flat_head(rgb, fg, cx, shoulder, scale):
    height = fg.shape[0]
    rows, cols = np.ogrid[:height, :fg.shape[1]]
    # A pupil can interrupt the white. Use the bright island as a locator,
    # then recover its connected contrasting pixels against the base.
    upper = fg & (rows < shoulder) & (rows > shoulder-.65*scale)
    bright = (rgb.min(-1) > 208) & (np.ptp(rgb, axis=2) < 45) & upper
    vivid = (np.ptp(rgb, axis=2) > 151) & (rgb.max(-1) > 182) & upper
    candidates = None
    for binary in (bright, vivid):
        items = [(box, mask) for box, mask in _blobs(binary, max(6, scale**2 * .0015))
                 if .035*scale < box[2] < .27*scale and .05*scale < box[3] < .24*scale
                 and .27 < box[2]/box[3] < 1.56]
        candidates = _pair(sorted(items, key=lambda item: item[0][0]), cx, scale)
        if candidates:
            break
    if not candidates:
        return _lens(items, bright, fg, cx, shoulder, scale)

    (x1,y1,w1,h1),(x2,y2,w2,h2) = [cv2.boundingRect(a.view("uint8")) for a in candidates]
    mid = (x1+w1/2 + x2+w2/2)*.5
    level = (y1+h1/2 + y2+h2/2)*.5
    d = x2+w2/2 - x1-w1/2
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB)
    region = fg & (abs(cols-mid) < .86*d) & (abs(rows-level) < .54*d)
    base = _dominant(lab[region & ~(bright | vivid)])
    if base is None:
        return None
    distance = np.linalg.norm(lab.astype(np.float32) - base, axis=2)
    base_pixels = (distance < 15) & fg
    # Follow the observed jaw to the last substantial row. The bottom can
    # extend below the silhouette indentation when the shoulders are broad.
    central = (abs(cols-mid) < .76*d)
    coverage = (central & base_pixels).sum(1)
    active = np.flatnonzero((coverage > .19*d) & (np.arange(height) > level)
                            & (np.arange(height) < min(level+1.35*d, shoulder + .17*scale)))
    if not len(active) or active[-1] < level+.35*d:
        return None
    cut = int(active[-1] + 1)
    if abs(cut - shoulder) > .15*scale:
        return None
    base_pixels[cut:] = False
    plate = next((mask for _,mask in _blobs(base_pixels, d*d*.48) if (mask & region).sum() > d*d*.32), None)
    if plate is None:
        return None
    # Fill the interior of the face, retaining real concave locks outside.
    radius = max(1, int(d*.09))
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2*radius+1, 2*radius+1))
    closed = cv2.morphologyEx(plate.view("uint8"), cv2.MORPH_CLOSE, kernel)
    contours, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    filled = plate.astype(np.uint8)
    cv2.drawContours(filled, contours, -1, 1, -1)
    face = filled.astype(bool) & fg
    # A brow touching a lock can open the contour above a real eye.
    hull = np.zeros_like(filled)
    cv2.fillConvexPoly(hull, cv2.convexHull(cv2.findNonZero(plate.view("uint8"))), 1)
    local = (abs(cols-mid)<.82*d) & (rows >= min(y1,y2)) & (rows <= level+.36*d)
    face |= hull.astype(bool) & local & fg
    ink = (distance >= 15) & face
    features, centers = {}, []
    for side, seed, (x,y,w,h) in zip(("left","right"), candidates, ((x1,y1,w1,h1),(x2,y2,w2,h2))):
        if (face & seed).sum() < .70*seed.sum():
            return None
        eye_region = ink & (rows >= y) & (rows < y+h + max(1,d*.035)) & (abs(cols-x-w/2) < .34*d)
        eye = np.zeros_like(fg)
        for _, pixels in _blobs(eye_region, max(2,d*d*.001)):
            if (pixels & seed).any():
                eye |= pixels
        if not .035*d*d < eye.sum() < .42*d*d:
            return None
        white = bright & eye
        if (vivid & seed).any() and (vivid & eye).sum() > .3*eye.sum():
            # A bright aperture without a white has its own dark socket.
            # Keep that socket on the face, with no fabricated sclera.
            features["irides_"+side] = vivid & eye
        elif min(white.sum(), (eye & ~white).sum()) > eye.sum()*.08:
            # Drop disconnected antialias fringes from the movable pupil.
            core = next((p for _,p in _blobs(eye & ~white, 2)), None)
            if core is None:
                return None
            features["eyewhite_"+side] = eye & ~core
            features["irides_"+side] = core
        else:
            features["eyes_"+side] = eye
        centers.append([round(float(v.mean()), 2) for v in np.nonzero(eye)[::-1]])
        ink &= ~eye
        above = ink & (rows < y) & (rows > y-.42*d) & (abs(cols-x-w/2) < .36*d)
        for (_,_,bw,bh,_), pixels in _blobs(above, .018*d*d):
            if bw > 1.38*bh and bh <= .29*d:
                features["eyebrow_"+side[0].upper()] = pixels
                ink &= ~pixels
                break
    central_ink = ink & (abs(cols-mid)<.56*d) & (rows >= level-.13*d)
    # Separate touching nose and lower detail only when material changes.
    near_base = central_ink & (distance < 65)
    for (x,y,w,h,n), pixels in _blobs(near_base, max(3,d*d*.017)):
        if abs(x+w/2-mid)<.14*d and y+h/2<level+.34*d and w<.56*d and h<.42*d:
            features["nose"] = pixels
            central_ink &= ~pixels
            break
    for (x,y,w,h,n), pixels in _blobs(central_ink, max(3,d*d*.013)):
        if abs(x+w/2-mid) > .22*d:
            continue
        if y+h/2 < level+.34*d and w < .56*d and h < .42*d:
            features.setdefault("nose", pixels)
        elif y+h/2 >= level+.34*d and h < .53*d and h < w < .94*d:
            features.setdefault("mouth", pixels)
    detail = np.logical_or.reduce(list(features.values()))
    features["face"] = face & ~detail
    remainder = fg & (rows < cut) & ~face
    # A compact crown is separable from the edge projections by measured
    # colour continuity. Do not label the side projections as paired ears
    # unless they have supporting material on both sides.
    skin_family = (distance < 48) & remainder & (rows >= level - .39*d)
    sides = [mask for (x,y,w,h,n),mask in _blobs(skin_family, .035*d*d)
             if abs(x+w/2-mid) > .86*d and h > .2*d and w < .63*d]
    if len(sides) >= 2 and all((np.logical_or.reduce(sides) & side).any() for side in (cols < mid, cols > mid)):
        features["ears"] = np.logical_or.reduce(sides)
        remainder &= ~features["ears"]
    locks = np.zeros_like(remainder)
    for (x,y,w,h,n), pixels in _blobs(remainder, .007*d*d):
        if y < level+.39*d:
            locks |= pixels
    if locks.any():
        # A separated lower lock behind an ear should not swing as a bang.
        strands = [pixels for (x,y,w,h,n), pixels in _blobs(locks, .04*d*d) if y >= level-.2*d]
        if strands:
            features["hair_back"] = np.logical_or.reduce(strands)
            locks &= ~features["hair_back"]
        if locks.any():
            features["hair_front"] = locks
    # Retain a separate neck when the surface immediately under the chin
    # shares chroma with the face and ends at a measurable material edge.
    neck = fg & (rows >= cut) & (rows < cut+.70*d) & (abs(cols-mid) < .67*d)
    neck &= np.linalg.norm(lab[...,1:].astype(np.float32)-base[1:], axis=2) < 13
    for (x,y,w,h,n), pixels in _blobs(neck, .05*d*d):
        if y == cut and abs(x+w/2-mid)<.23*d and w > d*.38 and h < .69*d:
            features["neck"] = pixels
            break
    return features, {"basis": "bilateral_contrast_on_flat_material", "eyes": centers,
                      "needs_review": True, "base_end": cut}


def resolve_head(rgba, fg, cx, shoulder):
    """Use a bounded, local head crop. Return None when cues disagree."""
    _, top, scale, _ = cv2.boundingRect(fg.view("uint8"))
    end = min(len(fg), int(shoulder+.18*scale)+1)
    x, _, width, _ = cv2.boundingRect(fg[:end].view("uint8"))
    if scale < 54 or shoulder-top < .29*scale:
        return None
    box = np.s_[top:end, x:x+width]
    found = _flat_head(np.ascontiguousarray(rgba[box][..., :3]), fg[box], cx-x, shoulder-top, scale)
    if not found:
        return None
    masks, record = found
    record["base_end"] += top
    record["eyes"] = [[round(a+x,2), round(b+top,2)] for a,b in record["eyes"]]
    result = {}
    for name, mask in masks.items():
        result[name] = np.zeros_like(fg)
        result[name][box] = mask
    return result, record
