"""Promptable, local SAM 2.1 correction with source-coordinate masks.

Predicted IoU ranks candidate masks. It is never reported as semantic accuracy.
The encoder cache contains local image features and can be safely discarded.
"""
from __future__ import annotations

import base64
from functools import lru_cache
import hashlib
import io
import json
import math
import os
from pathlib import Path
import re
import time
import uuid

import numpy as np
from PIL import Image

from core.app_paths import data_root
from .inference_guard import cpu_threads, inference_slot
from .local_patch import decode

REVISION = "b9034919d2d898944252ac8984061e0efa48ed21"
MODEL_HASHES = {
    "vision_encoder_quantized.onnx": "8800fdd04b9045cb6060ba8962b83c78ce9bb0976da8f030afa073467a888524",
    "vision_encoder_quantized.onnx_data": "ea1f677596dc82cef0dc317d78135d892f4b26e20a4439f899aa58d84965b324",
    "prompt_encoder_mask_decoder.onnx": "874414704c5d686db7d206a35f6e15d26563d50c8c4468fccc6739bd7e491dcf",
    "prompt_encoder_mask_decoder.onnx_data": "e9874d900dd4134ed60eab1e97910327c2419e0b2954485d8fd6e7f1a1470f47",
}
FEATURE_SHAPES = ((1, 32, 256, 256), (1, 64, 128, 128), (1, 256, 64, 64))
CACHE_LIMIT = 384 * 1024 * 1024


def _finite(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError("坐标必须是有限数值")
    return float(value)


def validate_prompts(width, height, points=None, box=None, crop=None):
    """All coordinates refer to the original image, with exclusive box ends."""
    if not isinstance(points or [], list) or len(points or []) > 64:
        raise ValueError("一次最多使用 64 个提示点")
    clean = []
    for point in points or []:
        if not isinstance(point, dict):
            raise ValueError("提示点格式无效")
        x, y = _finite(point.get("x")), _finite(point.get("y"))
        label = point.get("label", 1)
        if type(label) is not int or label not in (0, 1):
            raise ValueError("提示点标签只能为 0 或 1")
        if not 0 <= x < width or not 0 <= y < height:
            raise ValueError("提示点超出原图")
        clean.append((x, y, label))

    def rectangle(value, name):
        if value is None:
            return None
        if not isinstance(value, (list, tuple)) or len(value) != 4:
            raise ValueError(name + "需要四个坐标")
        x0, y0, x1, y1 = map(_finite, value)
        if not (0 <= x0 < x1 <= width and 0 <= y0 < y1 <= height):
            raise ValueError(name + "超出原图或范围为空")
        return (x0, y0, x1, y1)

    box = rectangle(box, "选框")
    crop = rectangle(crop, "局部区域")
    if not any(p[2] == 1 for p in clean) and box is None:
        raise ValueError("至少添加一个正选点或选框")
    if crop:
        crop = (math.floor(crop[0]), math.floor(crop[1]), math.ceil(crop[2]), math.ceil(crop[3]))
        x0, y0, x1, y1 = crop
        if any(not (x0 <= x < x1 and y0 <= y < y1) for x, y, _ in clean):
            raise ValueError("所有提示点都必须位于局部区域内")
        if box and not (x0 <= box[0] < box[2] <= x1 and y0 <= box[1] < box[3] <= y1):
            raise ValueError("选框必须位于局部区域内")
    return clean, box, crop or (0, 0, width, height)


def _model_directory():
    for base in os.environ.get("LIVE2D_MODELS_DIR", "models").split(os.pathsep):
        if not base.strip():
            continue
        for candidate in (Path(base) / "sam2", Path(base)):
            if (candidate / "vision_encoder_quantized.onnx").is_file():
                return candidate.resolve()
    raise FileNotFoundError("未安装 SAM 2.1 精细选区模型，请在模型管理中安装对应资源")


@lru_cache(maxsize=2)
def _sessions(directory):
    import onnxruntime as ort
    directory = Path(directory)
    for name, expected in MODEL_HASHES.items():
        path = directory / name
        if path.is_symlink() or not path.is_file():
            raise ValueError("SAM 2.1 资源缺失或校验失败，请重新安装模型资源")
        with path.open("rb") as stream:
            actual = hashlib.file_digest(stream, "sha256").hexdigest()
        if actual != expected:
            raise ValueError("SAM 2.1 资源缺失或校验失败，请重新安装模型资源")
    options = ort.SessionOptions()
    options.intra_op_num_threads = min(os.cpu_count() or 2, cpu_threads(4))
    options.enable_cpu_mem_arena = False
    return (
        ort.InferenceSession(str(directory / "vision_encoder_quantized.onnx"), options, providers=["CPUExecutionProvider"]),
        ort.InferenceSession(str(directory / "prompt_encoder_mask_decoder.onnx"), options, providers=["CPUExecutionProvider"]),
    )


def _preprocess(rgba):
    image = Image.fromarray(rgba)
    background = Image.new("RGBA", image.size, (245, 245, 245, 255))
    image = Image.alpha_composite(background, image).convert("RGB")
    pixels = np.asarray(image.resize((1024, 1024), Image.Resampling.BILINEAR), dtype=np.float32) / 255
    pixels = (pixels - np.array([.485, .456, .406], np.float32)) / np.array([.229, .224, .225], np.float32)
    return pixels.transpose(2, 0, 1)[None].copy()


def _cache_path(key):
    directory = data_root() / "cache" / "prompted-sam2"
    directory.mkdir(parents=True, exist_ok=True)
    if directory.is_symlink():
        raise OSError("Refusing a symbolic feature cache")
    return directory / (key + ".npz")


def _read_cache(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 32 * 1024 * 1024:
        return None
    try:
        with np.load(path, allow_pickle=False) as archive:
            result = [archive[f"e{i}"].copy() for i in range(3)]
        if any(a.shape != shape or a.dtype != np.float32 or not np.isfinite(a).all()
               for a, shape in zip(result, FEATURE_SHAPES)):
            return None
        os.utime(path, None)
        return result
    except (ValueError, OSError, KeyError, EOFError):
        return None


def _write_cache(path, values):
    temporary = path.with_suffix("." + uuid.uuid4().hex + ".tmp")
    try:
        with temporary.open("xb") as stream:
            np.savez_compressed(stream, **{f"e{i}": value for i, value in enumerate(values)})
        os.replace(temporary, path)
        # Restrict eviction to files owned by this cache, never user projects.
        entries = [p for p in path.parent.iterdir()
                   if re.fullmatch(r"[a-f0-9]{64}\.npz", p.name) and not p.is_symlink() and p.is_file()]
        entries.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        size = 0
        for entry in entries:
            size += entry.stat().st_size
            if size > CACHE_LIMIT and entry != path:
                entry.unlink(missing_ok=True)
    finally:
        temporary.unlink(missing_ok=True)


def _png(mask):
    stream = io.BytesIO()
    Image.fromarray(mask.astype(np.uint8) * 255).save(stream, "PNG")
    return "data:image/png;base64," + base64.b64encode(stream.getvalue()).decode("ascii")


@inference_slot()
def segment(image, points=None, box=None, crop=None):
    started = time.perf_counter()
    rgba = decode(image, "RGBA")
    height, width = rgba.shape[:2]
    if max(width, height) > 8192:
        raise ValueError("原图边长超过 8192 像素")
    clean, box, crop = validate_prompts(width, height, points, box, crop)
    x0, y0, x1, y1 = crop
    local = rgba[y0:y1, x0:x1]
    encoder, decoder = _sessions(str(_model_directory()))
    digest = hashlib.sha256()
    digest.update(("sam2.1-tiny-square-v1/" + REVISION).encode())
    digest.update(np.array(local.shape, dtype="<i8").tobytes())
    digest.update(local.tobytes())
    cache_path = None
    embeddings = None
    try:
        cache_path = _cache_path(digest.hexdigest())
        embeddings = _read_cache(cache_path)
    except OSError:
        pass
    cache_hit = embeddings is not None
    encoding_started = time.perf_counter()
    if embeddings is None:
        embeddings = encoder.run(None, {"pixel_values": _preprocess(local)})
        if cache_path is not None:
            try:
                _write_cache(cache_path, embeddings)
            except OSError:
                pass  # A full/read-only cache must not disable inference.
    encoding_seconds = time.perf_counter() - encoding_started
    sx, sy = 1024 / (x1 - x0), 1024 / (y1 - y0)
    coords = np.array([[(x-x0)*sx, (y-y0)*sy] for x, y, _ in clean], dtype=np.float32).reshape(1, 1, len(clean), 2)
    labels = np.array([p[2] for p in clean], dtype=np.int64).reshape(1, 1, len(clean))
    boxes = np.array([[(box[0]-x0)*sx, (box[1]-y0)*sy, (box[2]-x0)*sx, (box[3]-y0)*sy]],
                     dtype=np.float32).reshape(1, 1, 4) if box else np.zeros((1, 0, 4), np.float32)
    inputs = {f"image_embeddings.{i}": value for i, value in enumerate(embeddings)}
    inputs.update(input_points=coords, input_labels=labels, input_boxes=boxes)
    values = dict(zip([o.name for o in decoder.get_outputs()], decoder.run(None, inputs)))
    logits = values["pred_masks"][0, 0]
    scores = values["iou_scores"][0, 0]
    candidates = []
    for index, (logit, score) in enumerate(zip(logits, scores)):
        # Bilinear interpolation in logit space, followed by the official zero threshold.
        resized = np.asarray(Image.fromarray(logit).resize((x1-x0, y1-y0), Image.Resampling.BILINEAR))
        mask = np.zeros((height, width), dtype=bool)
        mask[y0:y1, x0:x1] = resized > 0
        mask &= rgba[..., 3] > 0
        yy, xx = np.nonzero(mask)
        candidates.append({"id": index, "mask": _png(mask), "predicted_iou": float(score),
                           "pixels": int(mask.sum()),
                           "bbox": [int(xx.min()), int(yy.min()), int(xx.max()+1), int(yy.max()+1)] if len(xx) else None})
    candidates.sort(key=lambda item: (-item["predicted_iou"], item["id"]))
    return {
        "method": "sam2.1-hiera-tiny-int8", "revision": REVISION,
        "canvas": {"width": width, "height": height},
        "coordinates": "source_pixels_top_left_xy_exclusive_box_end",
        "prompts": {"points": [{"x": x, "y": y, "label": label} for x, y, label in clean],
                    "box": list(box) if box else None, "crop": list(crop)},
        "candidates": candidates,
        "evidence": {"scope": "prompted_visible_region", "semantic_label_verified": False,
                     "hidden_content_generated": False, "score_meaning": "model_predicted_mask_iou"},
        "performance": {"wall_seconds": round(time.perf_counter()-started, 4),
                        "encoding_seconds": round(encoding_seconds, 4), "feature_cache_hit": cache_hit,
                        "provider": "CPUExecutionProvider"},
    }
