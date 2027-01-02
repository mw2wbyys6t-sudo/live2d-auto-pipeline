"""Private, single-request image worker for the native studio.

Request fields, including transient credentials, are received on stdin. Only the
chosen engine is contacted. Never substitute placeholder artwork or switch engines.
"""
from __future__ import annotations

import base64
import contextlib
import io
import json
import os
import secrets
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    # Image/segmentation modules can import torch eagerly. Choose the configured
    # stack before either can cache a system CPU torch next to CUDA torchvision.
    from core.optional_runtime import activate
    activate("diffusion")

from PIL import Image, ImageOps
from core.image_gen.prompt_lang import adapt_prompt, merge_negative, negative_tags, dedupe_tags
from core.image_gen.studio_edit import ArtError, Edit, png_bytes, use_figure_guide


def _check_safe(flags):
    if flags is None or len(flags) != 1 or flags[0] is None or bool(flags[0]):
        raise ArtError("图片未通过安全检查，请调整描述后重试。")


def _events(path):
    def publish(stage, step=0, total=0, **extra):
        if not path:
            return
        try:
            with path.open("ab") as stream:
                event = dict(stage=stage, step=step, total=total, **extra)
                stream.write(json.dumps(event).encode("ascii") + b"\n")
        except OSError:
            pass  # progress is optional, a missing event must not discard an image
    return publish


def _preview_steps(total):
    # Do not interrupt short jobs, and never decode again at the final step.
    if total < 4:
        return ()
    if total < 12:
        return ((total * 2 + 1) // 3,)
    return (total // 2, total * 4 // 5)


def _preview_frame(pipe, values, torch, device):
    """Decode a small, safety-checked estimate without advancing the scheduler."""
    # DPM++ stores an x0 estimate. Fall back to the actual current latent when
    # the scheduler exposes no clean prediction. Never mutate scheduler tensors.
    scheduler = pipe.scheduler
    history = getattr(scheduler, "model_outputs", None)
    latent = values["latents"]
    if (history and history[-1] is not None
            and getattr(scheduler.config, "algorithm_type", "") in ("dpmsolver++", "sde-dpmsolver++")):
        latent = history[-1]
    latent = latent[:1].detach()
    rows, cols = latent.shape[-2:]
    # Avoid blurring the latent for quick drafts. Decode no more than a 384²
    # estimate and keep the full decoded detail for the safety classifier.
    scale = min(1., 48 / max(rows, cols))
    shape = (max(1, round(rows * scale)), max(1, round(cols * scale)))
    small = (latent if scale == 1. else
             torch.nn.functional.interpolate(latent.float(), size=shape, mode="area"))
    source = small.to(dtype=pipe.vae.dtype) / pipe.vae.config.scaling_factor
    decoded = pipe.vae.decode(source, return_dict=False)[0]
    if not torch.isfinite(decoded).all().item():
        raise ValueError("invalid preview")
    checked, flags = pipe.run_safety_checker(decoded, device, pipe.text_encoder.dtype)
    _check_safe(flags)
    frame = pipe.image_processor.postprocess(checked, output_type="pil")[0].convert("RGB")
    if max(frame.size)>384:
        raise ValueError("preview size")
    frame.thumbnail((128,128), Image.Resampling.LANCZOS)
    return base64.b64encode(png_bytes(frame)).decode("ascii")


def _size(data: dict) -> tuple[int, int]:
    w, h = data["width"], data["height"]
    if not all(type(n) is int and 128 <= n <= 4096 and n % 8 == 0 for n in (w, h)):
        raise ArtError("图像宽高应为 128 到 4096 内的 8 的倍数。")
    return w, h


def _map_pinned_weights(module, folder: Path, torch):
    """Map the verified fp16 checkpoint without private Windows page-file copies.

    These views are read-only. They are only used by this dedicated CPU
    inference worker, never for training, device conversion, or merging weights.
    """
    import mmap
    import warnings
    filename = "diffusion_pytorch_model.fp16.safetensors" if folder.name == "unet" else "model.fp16.safetensors"
    with (folder / filename).open("rb") as stream:
        mapping = mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ)
    n = int.from_bytes(mapping[:8], "little")
    if not 1 <= n <= 8 * 1024 * 1024:
        raise ArtError("权重目录异常，请校验模型。")
    metadata = json.loads(mapping[8:8 + n])
    parameters = {}
    for name, expected in module.state_dict().items():
        # Some transformer versions remove redundant CLIP prefixes.
        key = name
        if key not in metadata:
            key = ("vision_model." if folder.name == "safety_checker" else "text_model.") + name
        item = metadata[key]
        dtype = {"F16": torch.float16, "I64": torch.int64}[item["dtype"]]
        start, end = item["data_offsets"]
        if not (0 <= start < end <= len(mapping) - 8 - n
                and end - start == expected.numel() * dtype.itemsize
                and list(expected.shape) == item["shape"]):
            raise ArtError("权重尺寸不匹配，生成已停止。")
        with warnings.catch_warnings():
            warnings.filterwarnings("ignore", message="The given buffer is not writable.*")
            tensor = torch.frombuffer(mapping, dtype=dtype, count=expected.numel(), offset=8+n+start)
        parameters[name] = tensor.view(expected.shape)
    module.load_state_dict(parameters, strict=True, assign=True)
    return module.eval().requires_grad_(False)


def _mapped_cpu_math(torch):
    """Keep memory-mapped storage in fp16 but use native float CPU kernels.

    Older x86 CPUs emulate half-precision convolutions in software. Only widen
    the current operation inside this thread and return its original dtype.
    Model weights, pipeline state and safety checks are left untouched.
    """
    ops = {torch.nn.functional.linear, torch.nn.functional.conv2d,
           torch.nn.functional.scaled_dot_product_attention, torch.bmm}

    class MappedMath(torch.overrides.TorchFunctionMode):
        def __torch_function__(self, func, types, args=(), kwargs=None):
            opts = kwargs or {}
            if (func in ops and args and isinstance(args[0], torch.Tensor)
                    and args[0].dtype == torch.float16 and "out" not in opts):
                def widen(value):
                    if isinstance(value, torch.Tensor) and value.dtype == torch.float16:
                        return value.float()
                    return value
                return func(*(widen(a) for a in args),
                            **{key: widen(v) for key, v in opts.items()}).half()
            return func(*args, **opts)

    return MappedMath()


def _pipeline():
    from core.segment_engine.sd15_inpaint import _load_pipeline, _low_commit_memory, model_directory
    if not _low_commit_memory():
        return _load_pipeline(), False
    from core.optional_runtime import activate
    activate("diffusion")
    import torch
    if torch.cuda.is_available():
        return _load_pipeline(), False
    from accelerate import init_empty_weights
    from diffusers import (UNet2DConditionModel, StableDiffusionInpaintPipeline,
                           DPMSolverMultistepScheduler)
    from diffusers.pipelines.stable_diffusion.safety_checker import StableDiffusionSafetyChecker
    from transformers import CLIPTextModel, CLIPTextConfig, CLIPConfig

    # model_directory verifies every file against the checked-in size + hash.
    directory = model_directory()
    torch.set_num_threads(max(1, min(4, os.cpu_count() or 1, torch.get_num_threads())))
    with init_empty_weights(include_buffers=False):
        checker = StableDiffusionSafetyChecker(
            CLIPConfig.from_pretrained(directory / "safety_checker", local_files_only=True))
        unet = UNet2DConditionModel.from_config(
            UNet2DConditionModel.load_config(directory / "unet", local_files_only=True))
        encoder = CLIPTextModel(
            CLIPTextConfig.from_pretrained(directory / "text_encoder", local_files_only=True))
    pipeline = StableDiffusionInpaintPipeline.from_pretrained(
        directory, dtype=torch.float16, variant="fp16", use_safetensors=True,
        local_files_only=True, safety_checker=_map_pinned_weights(checker, directory / "safety_checker", torch),
        unet=_map_pinned_weights(unet, directory / "unet", torch),
        text_encoder=_map_pinned_weights(encoder, directory / "text_encoder", torch))
    if pipeline.safety_checker is None:
        raise ArtError("缺少安全检查组件。")
    pipeline.scheduler = DPMSolverMultistepScheduler.from_config(pipeline.scheduler.config)
    pipeline.vae.enable_slicing()
    pipeline.set_progress_bar_config(disable=True)
    return (pipeline, "cpu", torch), True


@contextlib.contextmanager
def _bounded_decode(pipeline, device, width, height):
    """Bound peak VAE allocations on large CPU canvases, including edits.

    A single slicing pass only limits the batch dimension. Use the pinned
    decoder's overlapped spatial tiles and restore cached pipeline options.
    """
    if device != "cpu" or width * height <= 448 * 672:
        yield 0
        return
    vae = pipeline.vae
    previous = vae.use_tiling, vae.tile_sample_min_size, vae.tile_latent_min_size
    scale = int(pipeline.vae_scale_factor)
    tile = 384
    try:
        vae.tile_sample_min_size = tile
        vae.tile_latent_min_size = tile // scale
        vae.enable_tiling()
        yield tile
    finally:
        vae.use_tiling, vae.tile_sample_min_size, vae.tile_latent_min_size = previous


def _builtin(data: dict, seed: int, edit: Edit, publish):
    from core.segment_engine.sd15_inpaint import MANIFEST
    w, h = _size(data)
    if max(w, h) > 768 or w * h > 512 * 768:
        raise ArtError("内置模型支持最大 512 × 768 的竖图或同等面积的方图。")
    os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")
    models = Path(sys.executable).resolve().parent.parent / "models"
    if models.is_dir():
        os.environ.setdefault("LIVE2D_MODELS_DIR", str(models))
    publish("load")
    try:
        (pipeline, device, torch), mapped = _pipeline()
    except Exception as exc:
        raise ArtError("未能载入内置模型。请检查完整模型包、可用内存和本地生成组件。") from exc
    adaptation = adapt_prompt(data["prompt"])
    prompt = adaptation.text or data["prompt"]
    mode = data.get("mode")
    hint = {"left":"three-quarter view facing left", "right":"three-quarter view facing right",
            "back":"rear view", "front":"front view, arms apart, feet apart"}.get(mode, "standing front view")
    if edit.selection is not None:
        detail = {"outfit":"matching outfit, fully clothed", "expression":"expressive anime face",
                  "hair":"layered hair strands", "right_pin":"hair ornament", "left_pin":"hair ornament"}
        prompt = dedupe_tags(prompt + ", " + detail.get(mode,"") + ", same shading, continuous line art")
    elif mode:
        prompt = dedupe_tags("full length, head to toe, visible feet, " + hint + ", " + prompt +
                             ", solo, fully clothed, anime drawing, clear silhouette, white background")
    else:
        prompt += (", full body, solo adult character, fully clothed, anime illustration, "
                   "standing front view, arms apart, clean lines, flat white background")
    # Warn about actual encoder loss instead of pretending the whole brief was used.
    tokenizer = getattr(pipeline, "tokenizer", None)
    shortened = bool(tokenizer and len(tokenizer(prompt, truncation=False, verbose=False).input_ids)
                     > tokenizer.model_max_length)
    negative = data.get("negative_prompt", "")
    steps = data.get("steps", 16 if mapped and w<=320 else 24)
    guidance = data.get("guidance", 7.5)

    preview = data.get("preview") is True
    last_preview = None
    preview_count = 0
    preview_seconds = 0.
    if preview and getattr(pipeline, "_pygmalion_memory_mode", "").endswith("offload"):
        # Re-entering VAE / checker during a UNet offload hook can exhaust VRAM.
        preview = False
        publish("preview_off", reason="offload")

    def step_done(pipe, index, timestep, values):
        nonlocal preview, last_preview, preview_count, preview_seconds
        step, total = index + 1, pipe.num_timesteps
        publish("step", step, total)
        if preview and total < 4:
            publish("preview_off", reason="short")
            preview = False
        if preview and step in _preview_steps(total):
            started = time.monotonic()
            if last_preview is None or started - last_preview >= 4:
                try:
                    frame = _preview_frame(pipe, values, torch, device)
                    publish("preview", step, total, png=frame)
                    preview_count += 1
                except Exception as exc:
                    # A failed preview must not leak an unchecked image, upstream
                    # messages or stop the final independent safety check.
                    rejected = isinstance(exc, ArtError)
                    publish("preview_off", reason="check" if rejected else "unavailable")
                    # The rejected frame is discarded. A later scheduled estimate
                    # must pass its own full check before it can be published.
                    preview = rejected
                last_preview = time.monotonic()
                preview_seconds += last_preview - started
        if index+1 == pipe.num_timesteps:
            publish("decode")
        return values

    publish("synthesis")
    math_mode = _mapped_cpu_math(torch) if mapped and device == "cpu" else contextlib.nullcontext()
    with torch.inference_mode(), math_mode, _bounded_decode(pipeline, device, w, h) as tile:
        result = pipeline(
            prompt=prompt,
            negative_prompt=merge_negative(adapt_prompt(negative).text or negative, negative_tags("en")),
            width=w, height=h, image=edit.image, mask_image=edit.mask, strength=edit.strength,
            guidance_scale=guidance, num_inference_steps=steps, callback_on_step_end=step_done,
            generator=torch.Generator(device=device).manual_seed(seed),
        )
        _check_safe(result.nsfw_content_detected)
        image = result.images[0]
        if image.size != (w, h):
            raise ArtError("内置模型解码尺寸与请求不符，未保存图片。")
        if edit.selection is not None:
            import numpy as np
            publish("composite")
            image = edit.finish(image)
            check = image.convert("RGB")
            check.thumbnail((768,768))
            _, flags = pipeline.run_safety_checker(np.asarray(check, dtype=np.float32)[None]/255.,
                                                    device, pipeline.text_encoder.dtype)
            _check_safe(flags)
    return image, dict(device=device, model_revision=MANIFEST["revision"], steps=steps,
                       preview_count=preview_count, preview_seconds=round(preview_seconds, 3),
                       safety_checked=True, mapped=mapped, vae_tile=tile, figure_guide=use_figure_guide(data),
                       prompt_shortened=shortened, prompt_partial=bool(adaptation.residual_cjk))


def _endpoint(raw: str, local: bool):
    from core.image_gen.base import CheckedURL
    url = urlsplit(raw)
    host = url.hostname
    loopback = host in {"localhost", "127.0.0.1", "::1"}
    if (not host or url.username is not None or url.password is not None
            or url.query or url.fragment or "\\" in raw or any(c.isspace() for c in raw)):
        raise ArtError("请填写服务地址，勿在地址中加入密钥或查询参数。")
    if local and not loopback:
        raise ArtError("本机模式只能访问当前电脑的服务。")
    if url.scheme != "https" and not (loopback and url.scheme == "http"):
        raise ArtError("外部服务需要使用 HTTPS。")
    return CheckedURL.parse(raw, frozenset({host}) if loopback else frozenset())


def _remote(data: dict, seed: int, edit: Edit, publish):
    import requests
    from core.image_gen.base import (DNSPin, MAX_IMAGE_DOWNLOAD_BYTES,
                                     checked_image_download, read_bounded)
    local = data["engine"] == "local"
    if not local and data.get("send_prompt") is not True:
        raise ArtError("请先确认允许发送本次描述。")
    w, h = _size(data)
    text_route, edit_route = (("/sdapi/v1/txt2img","/sdapi/v1/img2img") if local else
                              ("/images/generations","/images/edits"))
    has_image = edit.original is not None
    suffix = edit_route if has_image else text_route
    files = {}
    base = data["endpoint"].strip().rstrip("/")
    if not base:
        raise ArtError("请填写服务地址。")
    base = base.removesuffix(text_route).removesuffix(edit_route)
    endpoint = _endpoint(base + suffix, local)
    headers = {}
    model = data.get("model", "").strip()
    if local:
        body = dict(prompt=data["prompt"], negative_prompt=data.get("negative_prompt",""),
                    width=w, height=h, seed=seed, batch_size=1, n_iter=1,
                    save_images=False, send_images=True)
        if "guidance" in data:
            body["cfg_scale"] = data["guidance"]
        if "steps" in data:
            body["steps"] = data["steps"]
        if has_image:
            body["init_images"] = [base64.b64encode(png_bytes(edit.image)).decode("ascii")]
            body["denoising_strength"] = edit.strength
            if edit.selection is not None:
                body["mask"] = base64.b64encode(png_bytes(edit.mask)).decode("ascii")
                body["mask_blur"] = 2
        if model:
            body["override_settings"] = {"sd_model_checkpoint": model}
            body["override_settings_restore_afterwards"] = True
    else:
        token = data.get("token", "").strip()
        if token:
            headers["Authorization"] = "Bearer " + token
        if not model:
            raise ArtError("请填写服务提供的模型名。")
        prompt = data["prompt"]
        if data.get("negative_prompt"):
            prompt += "\nAvoid: " + data["negative_prompt"]
        body = dict(prompt=prompt, size=f"{w}x{h}", n=1, model=model)
        if has_image:
            files["image"] = ("reference.png",png_bytes(edit.image.convert("RGBA")),"image/png")
            if edit.selection is not None:
                mask = Image.new("RGBA",edit.mask.size)
                mask.putalpha(ImageOps.invert(edit.mask))
                files["mask"] = ("region.png",png_bytes(mask),"image/png")
    pin = DNSPin(endpoint.host, endpoint.addr_infos) if endpoint.addr_infos else contextlib.nullcontext()
    with requests.Session() as session, pin:
        session.trust_env = False
        publish("wait")
        payload = dict(data=body,files=files) if files else dict(json=body)
        with session.post(endpoint.url, **payload, headers=headers, timeout=(12, 600),
                          allow_redirects=False, stream=True) as response:
            if response.status_code != 200:
                raise ArtError(f"请求失败（{response.status_code}），请检查地址、密钥、模型和尺寸。")
            result = json.loads(read_bounded(response, 70 << 20))
    if result.get("fallback") or result.get("incomplete") or result.get("error"):
        raise ArtError("服务未成功生成完整素材。")
    item = {"b64_json":result["images"][0]} if local else result["data"][0]
    if item.get("b64_json"):
        encoded = item["b64_json"]
        if encoded.startswith("data:image/"):
            encoded = encoded.split(",",1)[1]
        raw = base64.b64decode(encoded, validate=True)
    elif item.get("url") and not local:
        # No authorization header is forwarded to a CDN or other host.
        if urlsplit(item["url"]).scheme != "https":
            raise ArtError("只接受安全的图片下载地址。")
        raw = checked_image_download(item["url"])
    else:
        raise ArtError("服务没有返回可用的图片。")
    if len(raw) > MAX_IMAGE_DOWNLOAD_BYTES:
        raise ArtError("图片过大，请降低生成尺寸。")
    with Image.open(io.BytesIO(raw), formats=("PNG","JPEG","WEBP")) as source:
        if max(source.size)>8192 or source.width * source.height > 4096**2:
            raise ArtError("图片过大，请降低生成尺寸。")
        decoded = ImageOps.exif_transpose(source).convert("RGBA")
        if edit.selection is not None:
            publish("composite")
        return edit.finish(decoded), {}


def render(data: dict, out: Path, events: Path | None = None) -> dict:
    start = time.monotonic()
    if data.get("engine") in ("moss", "moss_download"):
        from core.image_gen import moss
        publish = _events(events)
        publish("prepare")
        if data["engine"] == "moss_download":
            image, meta = moss.download_only(data, publish)
        else:
            seed = data.get("seed", -1)
            if seed == -1:
                seed = secrets.randbelow(2**31)
            image, meta = moss.generate(data, seed, publish)
            meta["seed"] = seed
        publish("save")
        image.save(out, format="PNG")
        with Image.open(out, formats=("PNG",)) as persisted:
            persisted.load()
            if persisted.size != image.size:
                raise ArtError("请从素材库恢复已生成的图片。")
        return dict(ok=True, engine="moss", width=image.width, height=image.height,
                    mode="new", seconds=round(time.monotonic()-start, 2), **meta)
    if not data["prompt"].strip() or len(data["prompt"])>4000:
        raise ArtError("请填写不超过 4000 字符的角色描述。")
    engine = data["engine"]
    if engine not in ("builtin", "api", "local"):
        raise ArtError("请选择生图方式。")
    seed = data.get("seed", -1)
    if seed == -1:
        seed = secrets.randbelow(2**31)
    if type(seed) is not int or not 0<=seed<2**31:
        raise ArtError("请检查随机编号。")
    if engine == "api" and data.get("reference") and data.get("send_image") is not True:
        raise ArtError("外部接口需要你单独确认发送本次图片及遮罩。")
    if "steps" in data and not (type(data["steps"]) is int and 8<=data["steps"]<=50):
        raise ArtError("采样步数应在 8 至 50 之间。")
    if "guidance" in data and not (isinstance(data["guidance"],(int,float)) and 1<=data["guidance"]<=15):
        raise ArtError("描述引导应在 1 至 15 之间。")
    models = Path(sys.executable).resolve().parent.parent / "models"
    if models.is_dir():
        os.environ.setdefault("LIVE2D_MODELS_DIR", str(models))
    publish = _events(events)
    publish("reference" if data.get("reference") else "prepare")
    edit = Edit.prepare(data, _size(data))
    if not events and data.get("preview"):
        data = {**data, "preview": False}
    image, meta = (_builtin if engine=="builtin" else _remote)(data, seed, edit, publish)
    publish("save")
    image.save(out, format="PNG")
    with Image.open(out) as check:
        check.load()
        if check.size != image.size:
            raise ArtError("图片保存后校验失败。")
    return dict(ok=True,engine=engine,width=image.width,height=image.height,mode=data.get("mode","new"),
                seed=seed if engine!="api" else None,seconds=round(time.monotonic()-start,2),**meta)


def main() -> int:
    try:
        with contextlib.redirect_stdout(sys.stderr):
            data = json.loads(sys.stdin.buffer.read(65537))
            info = render(data, Path(sys.argv[1]), Path(sys.argv[2]) if len(sys.argv)>2 else None)
    except ArtError as exc:
        info = {"ok": False, "error": str(exc)}
    except Exception:
        # Upstream bodies and exception messages may contain tokens.
        info = {"ok": False, "error":"生成失败，请确认模型可用、接口格式正确且资源充足。"}
    sys.stdout.buffer.write(json.dumps(info).encode("ascii"))
    return 0 if info["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
