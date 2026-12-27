"""Local inpainting for the manual layer editor. Input and output are PNGs."""
import base64
import io

import numpy as np
from PIL import Image

from .amodal import AmodalCompleter


def decode(data, mode):
    prefix = "data:image/png;base64,"
    if not data.startswith(prefix):
        raise ValueError("PNG 格式不正确")
    with Image.open(io.BytesIO(base64.b64decode(data[len(prefix):], validate=True))) as im:
        if im.format != "PNG" or im.width * im.height > 16777216:
            raise ValueError("PNG 格式或尺寸不正确")
        return np.array(im.convert(mode))


def repair(image, selection, part="", strategy="auto", context="", prompt="", seed=19):
    if strategy not in ("auto", "lama", "classical", "sd15"):
        raise ValueError("未知的补画模式")
    layer = decode(image, "RGBA")
    mask = decode(selection, "L") >= 128
    if mask.shape != layer.shape[:2] or not mask.any():
        raise ValueError("请先绘制要重画的区域")
    if strategy == "sd15":
        from .sd15_inpaint import generate
        layer, info = generate(layer, mask, context=decode(context,"RGBA") if context else None,
                               part=part, prompt=prompt, seed=seed)
        stream = io.BytesIO()
        Image.fromarray(layer).save(stream,format="PNG")
        return {"png":"data:image/png;base64,"+base64.b64encode(stream.getvalue()).decode("ascii"), **info}
    y, x = np.nonzero(mask)
    h, w = mask.shape
    pad = max(32, min(192, max(int(np.ptp(x)),int(np.ptp(y)))))
    box = np.s_[max(0,y.min()-pad):min(h,y.max()+1+pad),
                max(0,x.min()-pad):min(w,x.max()+1+pad)]
    local = layer[box].copy()
    target = mask[box]
    known = (local[...,3] > 32) & ~target
    if known.sum() < 24:
        raise ValueError("选区周围没有足够的可见像素，请缩小选区或靠近已有轮廓")
    worker = AmodalCompleter(device="cpu")
    output = np.asarray(worker.complete(Image.fromarray(local),known,target,
        part=part if part=="face" else "",strategy=strategy))
    # Do not let transparent, unselected pixels acquire RGB or alpha.
    local[target] = output[target]
    layer[box] = local
    stream = io.BytesIO()
    Image.fromarray(layer).save(stream,format="PNG")
    info = worker.last_completion_info or {}
    return {"png":"data:image/png;base64,"+base64.b64encode(stream.getvalue()).decode("ascii"),
            "method":worker.last_method,"pixels":int(target.sum()),
            "score":(worker.last_evidence or {}).get("content_score"),
            "correction":info.get("correction"), "fallback":info.get("fallback_reason")}
