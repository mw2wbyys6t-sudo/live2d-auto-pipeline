"""Local anime head parsing, constrained by verified facial landmarks.

The upstream MIT checkpoint has seven coarse classes. This module refines
visible ownership around the head. It does not infer hidden pixels or assign
body parts from a head-only network. Missing weights preserve the existing
segmentation route.
"""
from functools import lru_cache
import hashlib
import os
from pathlib import Path
import time

import numpy as np
from PIL import Image

MODEL_SHA256 = "85e7862ce5c241877b59e778c07f2d20685408ef39033f045e44448c28463a61"
SOURCE_REVISION = "7107bfc64610cec5b9e64a2c16a4f011b5f513e5"


@lru_cache(maxsize=2)
def _session(path, size, modified):
    # Include stat identity in the cache key so a replaced file is rechecked.
    digest = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    if digest != MODEL_SHA256:
        raise ValueError("动漫头部分割权重校验失败，请重新安装对应资源")
    from .neural import session
    return session(path)


def _model():
    for directory in os.environ.get("LIVE2D_MODELS_DIR", "models").split(os.pathsep):
        if not directory.strip():
            continue
        path = Path(directory.strip()) / "anime-head.onnx"
        if path.is_file():
            stat = path.stat()
            return _session(str(path.resolve()), stat.st_size, stat.st_mtime_ns)
    return None


def head_crop(anchors, width, height):
    x0, y0, x1, y1 = anchors.box
    edge = max(x1-x0, y1-y0)*1.8
    cx, cy = (x0+x1)/2, y0+(y1-y0)*.45
    return (max(0, round(cx-edge/2)), max(0, round(cy-edge/2)),
            min(width, round(cx+edge/2)), min(height, round(cy+edge/2)))


def apply_probabilities(parts, foreground, anchors, probabilities, box):
    """Apply confident head labels in source coordinates, retaining fine ink."""
    import cv2
    h, w = foreground.shape
    x0, y0, x1, y1 = map(int, box)
    p = np.asarray(probabilities, dtype=np.float32)
    if (p.ndim != 3 or p.shape[0] != 7 or not np.isfinite(p).all()
            or float(p.min()) < -.001 or float(p.max()) > 1.001
            or not (0 <= x0 < x1 <= w and 0 <= y0 < y1 <= h)):
        raise ValueError("动漫头部分割返回了无效的概率或裁剪范围")
    p = np.stack([cv2.resize(v, (x1-x0, y1-y0), interpolation=cv2.INTER_LINEAR) for v in p])
    labels, confidence = p.argmax(0), p.max(0)
    region = np.s_[y0:y1, x0:x1]
    active = foreground[region].astype(bool)
    fx0, fy0, fx1, fy1 = anchors.box
    fw, fh = max(1, fx1-fx0), max(1, fy1-fy0)
    cx, ey = anchors.eye_mid
    yy, xx = np.mgrid[y0:y1, x0:x1]
    face = (labels == 4) & (confidence >= .62) & active
    face &= (xx >= fx0-.12*fw) & (xx <= fx1+.12*fw) & (yy >= fy0) & (yy <= fy1+.12*fh)
    # A missing face or a tiny incidental detection cannot license reassignment.
    if face.sum() < .10*fw*fh or face.sum() > 1.3*fw*fh:
        return parts, {"state": "rejected", "reason": "face_support", "face_pixels": int(face.sum())}
    hair = (labels == 1) & (confidence >= .72) & active
    hair &= (yy < fy1+.25*fh) & (abs(xx-cx) < 1.15*fw)
    # Dark cheek shadows can be mistaken for hair. Restrict changes within
    # the face below the eyes to its outer contour.
    hair &= (yy < ey+.09*fh) | (xx < fx0+.04*fw) | (xx > fx1-.04*fw)
    out = {key: value.copy() for key, value in parts.items()}
    protected = np.zeros(active.shape, bool)
    for key in ("eyebrows", "eyes_left", "eyes_right", "nose", "mouth"):
        if key in out:
            protected |= out[key][region]
    hair &= ~protected
    face &= ~protected
    selected = hair | face
    old_front = out.get("hair_front", np.zeros_like(foreground))[region].copy()
    old_back = out.get("hair_back", np.zeros_like(foreground))[region].copy()
    front_zone = (yy < ey+.06*fh) & (abs(xx-cx) < .70*fw)
    front = hair & (old_front | (~old_back & front_zone))
    back = hair & ~front
    changed = {}
    for key in out:
        removed = out[key][region] & selected
        if removed.any():
            changed[key] = -int(removed.sum())
            out[key][region][selected] = False
    for key, mask in (("hair_front", front), ("hair_back", back), ("face", face)):
        out.setdefault(key, np.zeros_like(foreground, dtype=bool))[region] |= mask
        changed[key] = changed.get(key, 0) + int(mask.sum())
    eye_updates = {}
    d = max(1., float(anchors.eye_distance))
    for key, (ax, ay) in (("eyes_left", anchors.right_eye), ("eyes_right", anchors.left_eye)):
        eye = (labels == 2) & (confidence >= .55) & active
        eye &= (abs(xx-ax) < .51*d) & (abs(yy-ay) < .38*d)
        count, component, stats, centers = cv2.connectedComponentsWithStats(eye.astype("uint8"))
        choices = [i for i in range(1, count) if stats[i, cv2.CC_STAT_AREA] >= max(4, .002*fw*fh)
                   and np.hypot(centers[i, 0]+x0-ax, centers[i, 1]+y0-ay) < .36*d]
        if not choices:
            continue
        choice = min(choices, key=lambda i: np.hypot(centers[i, 0]+x0-ax, centers[i, 1]+y0-ay))
        eye = component == choice
        old = out.get(key, np.zeros_like(foreground))[region].copy()
        if old.any() and not (.30*old.sum() <= eye.sum() <= 3.2*old.sum()):
            continue
        out.setdefault("face", np.zeros_like(foreground, dtype=bool))[region] |= old
        for mask in out.values():
            mask[region][eye] = False
        out.setdefault(key, np.zeros_like(foreground, dtype=bool))[region] = eye
        eye_updates[key] = int(eye.sum())
    return {key: mask for key, mask in out.items() if mask.any()}, {
        "state": "applied", "crop": [x0, y0, x1, y1], "net_ownership_change": changed,
        "face_pixels": int(face.sum()), "hair_pixels": int(hair.sum()), "eyes": eye_updates,
        "scope": "visible_head_coarse_classes", "model_sha256": MODEL_SHA256,
        "source_revision": SOURCE_REVISION,
    }


def refine(parts, rgba, foreground, anchors):
    if anchors is None or anchors.source != "yunet":
        return parts, {"state": "skipped", "reason": "verified_landmarks_unavailable"}
    net = _model()
    if net is None:
        return parts, {"state": "unavailable", "reason": "anime-head.onnx missing"}
    box = head_crop(anchors, rgba.shape[1], rgba.shape[0])
    x0, y0, x1, y1 = box
    rgb = np.where(foreground[y0:y1, x0:x1, None], rgba[y0:y1, x0:x1, :3], 245).astype("uint8")
    pixels = np.asarray(Image.fromarray(rgb).resize((512, 512), Image.Resampling.BILINEAR), dtype=np.float32)
    started = time.perf_counter()
    prediction = net.run(["probabilities"], {"pixel_values": (pixels/255.).transpose(2, 0, 1)[None]})[0]
    result, report = apply_probabilities(parts, foreground, anchors, prediction[0], box)
    report["inference_seconds"] = round(time.perf_counter()-started, 4)
    return result, report
