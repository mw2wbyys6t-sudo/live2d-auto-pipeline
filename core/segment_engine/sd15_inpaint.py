"""Offline SD 1.5 inpainting with pinned weights and an enabled safety checker.

Only pixels explicitly selected by the user are returned to the layer. Generated
content is a reviewable candidate and cannot establish the hidden ground truth.
"""
from __future__ import annotations

import hashlib
import gc
import json
import os
import threading
import time
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

MANIFEST_PATH = Path(__file__).with_name("sd15_manifest.json")
MANIFEST = json.loads(MANIFEST_PATH.read_text(encoding="utf8"))
_verified: dict[str, tuple[int, int, str]] = {}
_pipeline = None
_pipeline_key = None
_lock = threading.Lock()


def _low_commit_memory() -> bool:
    if os.name != "nt":
        return False
    try:
        import ctypes
        class MemoryStatus(ctypes.Structure):
            _fields_ = [("length", ctypes.c_uint32), ("load", ctypes.c_uint32)] + [
                (name, ctypes.c_uint64) for name in ("total", "available", "page_total", "page_available",
                                                   "virtual_total", "virtual_available", "extended")]
        status = MemoryStatus()
        status.length = ctypes.sizeof(status)
        return bool(ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))) and status.page_available < 8 * (1 << 30)
    except (OSError, AttributeError):
        return False


def model_directory() -> Path:
    candidates = []
    failures = []
    for name in ("HUGGINGFACE_HUB_CACHE", "HF_HOME"):
        if os.environ.get(name):
            candidates.append(Path(os.environ[name]) / MANIFEST["name"])
    for base in os.environ.get("LIVE2D_MODELS_DIR", "models").split(os.pathsep):
        if base:
            candidates.append(Path(base) / MANIFEST["name"])
    for candidate in candidates:
        if (candidate / "model_index.json").is_file():
            try:
                verify_bundle(candidate)
                return candidate.resolve()
            except RuntimeError as exc:
                failures.append(str(exc))
    if failures:
        raise RuntimeError("本地补画模型未通过完整校验。" + failures[-1])
    raise RuntimeError("SD 1.5 补画模型尚未安装，请在运行环境页下载并校验模型")


def verify_bundle(directory: Path) -> None:
    root = directory.resolve()
    for record in MANIFEST["files"]:
        relative = Path(record["file"])
        if relative.is_absolute() or ".." in relative.parts:
            raise RuntimeError("补画模型清单路径无效")
        path = root / relative
        if any(parent.is_symlink() for parent in (path, *path.parents) if parent != root.parent):
            raise RuntimeError("补画模型文件不能使用链接")
        try:
            stat = path.stat()
        except OSError as exc:
            raise RuntimeError(f"补画模型文件缺失，请重新下载 {relative}") from exc
        if not path.is_file() or stat.st_size != record["size"]:
            raise RuntimeError(f"补画模型文件体积不匹配，请重新下载 {relative}")
        key = str(path)
        identity = (stat.st_size, stat.st_mtime_ns)
        cached = _verified.get(key)
        if cached is None or cached[:2] != identity:
            digest = hashlib.sha256()
            with path.open("rb") as stream:
                for chunk in iter(lambda: stream.read(1 << 20), b""):
                    digest.update(chunk)
            cached = (*identity, digest.hexdigest())
            _verified[key] = cached
        if cached[2] != record["sha256"]:
            raise RuntimeError(f"补画模型 SHA-256 校验失败，请重新下载 {relative}")


def _load_pipeline():
    global _pipeline, _pipeline_key
    from core.optional_runtime import activate
    activate("diffusion")
    try:
        import torch
        from diffusers import StableDiffusionInpaintPipeline, DPMSolverMultistepScheduler
    except (ImportError, OSError) as exc:
        raise RuntimeError("扩散运行时不可用，请在运行环境页安装扩散依赖后重试") from exc
    directory = model_directory()
    verify_bundle(directory)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    key = (str(directory), device, tuple(sorted(_verified.items())))
    if _pipeline is not None and key == _pipeline_key:
        return _pipeline, device, torch
    # Loading is always local. No model code or pickle files are accepted.
    os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
    torch.set_num_threads(max(1, min(4, os.cpu_count() or 1)))
    pipeline = StableDiffusionInpaintPipeline.from_pretrained(
        directory, torch_dtype=torch.float16 if device == "cuda" else torch.float32,
        variant="fp16", use_safetensors=True, local_files_only=True,
    )
    if pipeline.safety_checker is None:
        raise RuntimeError("补画安全检查器缺失，未生成候选")
    pipeline.scheduler = DPMSolverMultistepScheduler.from_config(pipeline.scheduler.config)
    pipeline.vae.enable_slicing()
    pipeline.set_progress_bar_config(disable=True)
    if device == "cuda":
        if _low_commit_memory():
            pipeline.enable_sequential_cpu_offload()
            pipeline._pygmalion_memory_mode = "sequential_cpu_offload"
        elif torch.cuda.get_device_properties(0).total_memory < 8 * (1 << 30):
            pipeline.enable_model_cpu_offload()
            pipeline._pygmalion_memory_mode = "model_cpu_offload"
        else:
            pipeline = pipeline.to(device)
            pipeline._pygmalion_memory_mode = "cuda"
    else:
        pipeline._pygmalion_memory_mode = "cpu"
    _pipeline, _pipeline_key = pipeline, key
    return pipeline, device, torch


def _crop(mask: np.ndarray) -> tuple[int, int, int, int]:
    ys, xs = np.nonzero(mask)
    if not len(xs):
        raise ValueError("请先绘制要补画的区域")
    height, width = mask.shape
    span = max(int(np.ptp(xs)) + 1, int(np.ptp(ys)) + 1)
    size = max(512, span * 6)
    cx, cy = (int(xs.min()) + int(xs.max())) / 2, (int(ys.min()) + int(ys.max())) / 2
    left, top = max(0, round(cx - size / 2)), max(0, round(cy - size / 2))
    right, bottom = min(width, left + size), min(height, top + size)
    return max(0, right - size), max(0, bottom - size), right, bottom


def default_prompt(part: str) -> str:
    if "hair" in part.lower():
        detail = "continuous matching hair strands, same hair color and shading"
    elif any(word in part.lower() for word in ("cloth", "shirt", "jacket", "outfit")):
        detail = "continuous matching fabric, same clothing design and colors"
    elif any(word in part.lower() for word in ("face", "neck", "skin")):
        detail = "smooth consistent illustrated shading, same character design"
    else:
        detail = "continuous matching shapes, same design and colors"
    return "a clean illustration of a fully clothed character, " + detail


def generate(layer: np.ndarray, mask: np.ndarray, *, context: np.ndarray | None = None,
             part: str = "", prompt: str = "", seed: int = 19) -> tuple[np.ndarray, dict]:
    if layer.ndim != 3 or layer.shape[2] != 4 or mask.shape != layer.shape[:2] or not mask.any():
        raise ValueError("补画图层或选区尺寸无效")
    if context is not None and context.shape != layer.shape:
        raise ValueError("角色上下文尺寸必须与图层一致")
    if isinstance(seed, bool) or not isinstance(seed, int) or not 0 <= seed <= 2147483647:
        raise ValueError("随机种子必须为 0..2147483647 的整数")
    if not isinstance(prompt, str) or len(prompt) > 600:
        raise ValueError("补画描述请控制在 600 字符以内")
    source = context.copy() if context is not None else layer.copy()
    # Preserve the edited layer's known pixels in the supplied full illustration.
    visible = (layer[..., 3] > 32) & ~mask
    source[visible] = layer[visible]
    alpha = source[..., 3:4].astype(np.float32) / 255
    rgb = np.clip(source[..., :3] * alpha + 245 * (1 - alpha), 0, 255).astype(np.uint8)
    left, top, right, bottom = _crop(mask)
    roi = np.s_[top:bottom, left:right]
    target = mask[roi]
    if np.count_nonzero((source[roi][..., 3] > 32) & ~target) < 24:
        raise ValueError("选区周围的可见上下文不足，请载入原始立绘或缩小选区")
    # Remove the selected reference pixels before inference, including holdout tests.
    clean = cv2.inpaint(rgb[roi], (target * 255).astype(np.uint8), 5, cv2.INPAINT_TELEA)
    image = Image.fromarray(clean).resize((512, 512), Image.Resampling.LANCZOS)
    selection = Image.fromarray((target * 255).astype(np.uint8)).resize((512, 512), Image.Resampling.NEAREST)
    started = time.perf_counter()
    with _lock:
        try:
            pipeline, device, torch = _load_pipeline()
            result = pipeline(
                prompt=prompt.strip() or default_prompt(part),
                negative_prompt="flower, ornament, mandala, jewelry, text, watermark, extra limbs, photo",
                image=image, mask_image=selection, width=512, height=512,
                num_inference_steps=24, guidance_scale=4.5, strength=.65,
                generator=torch.Generator(device=device).manual_seed(seed),
            )
        except Exception as exc:
            if "out of memory" in str(exc).lower() or isinstance(exc, MemoryError):
                gc.collect()
                raise RuntimeError("补画内存不足，原图层已保留。请释放本机内存后重试") from exc
            raise
    flags = result.nsfw_content_detected
    if flags is None or len(flags) != 1 or bool(flags[0]):
        raise RuntimeError("候选未通过模型安全检查，原图层保持不变。请调整选区或描述后重试")
    generated = np.asarray(result.images[0].convert("RGB").resize((right-left, bottom-top), Image.Resampling.LANCZOS))
    output = layer.copy()
    local = output[roi]
    local[target, :3] = generated[target]
    local[target, 3] = 255
    if not np.array_equal(output[~mask], layer[~mask]):
        raise RuntimeError("补画选区保护校验失败，原图层保持不变")
    return output, {"method": "sd15_inpaint", "pixels": int(mask.sum()), "seed": seed,
                    "prompt": prompt.strip() or default_prompt(part), "device": device,
                    "model_revision": MANIFEST["revision"], "safety_checked": True,
                    "memory_mode": getattr(pipeline, "_pygmalion_memory_mode", device),
                    "outside_selection_unchanged": True, "context_used": context is not None,
                    "seconds": round(time.perf_counter()-started, 3), "crop": [left, top, right, bottom],
                    "review_required": True}
