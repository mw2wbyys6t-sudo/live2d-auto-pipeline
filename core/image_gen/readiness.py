"""Read-only drawing inspection for the studio. Never sends data or edits the input."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import numpy as np
from PIL import Image


def _rect(box, width, height):
    bounds = [min(1., max(0., p / dim)) for p, dim in zip(box, (width, height, width, height))]
    if bounds[2] - bounds[0] < .02 or bounds[3] - bounds[1] < .02:
        return None
    return [round(float(p), 5) for p in bounds]


def _portrait(rgb, mask):
    from core.segment_engine.face_detect import detect_face
    from core.segment_engine.head_parse import refine

    a = detect_face(rgb, mask)
    if a is None or a.source != "yunet":
        return None, {"state": "no_landmarks"}
    try:
        _, details = refine({}, np.dstack([rgb, mask.astype(np.uint8) * 255]), mask, a)
    except Exception:
        details = {"state": "unavailable"}
    return a, details


def inspect_art(image: Image.Image) -> dict:
    """Use the same subject, anchor and semantic decisions as the layer worker.

    The result is a set of measurable risks and edit regions, never an aesthetic
    score. It cannot certify hands, anatomy, lettering, or model compatibility.
    """
    import cv2
    from scripts.studio_segment_52 import _ensure_transparent_foreground

    src = image.convert("RGBA")
    size = list(src.size)
    src.thumbnail((1024, 1024), Image.Resampling.LANCZOS)
    w, h = src.size
    info, risks = {}, []
    result = {"version": 1, "size": size, "issues": risks, "foreground": info,
              "face": "unknown", "eye_pixels": [], "sample": [w, h]}

    def add(code, text, box=None):
        risks.append({"kind": code, "text": text, "rect": _rect(box, w, h) if box else None})

    cutout, _ = _ensure_transparent_foreground(src, evidence=info)
    mask = np.asarray(cutout.getchannel("A")) > 128
    result["coverage"] = round(float(mask.mean()), 4)
    if mask.sum() < max(12, .02 * w * h):
        add("empty", "可见主体太小或为空，先换一张立绘。")
        return result
    clipped = info.get("clipped_edges", [])
    if clipped:
        sides = "、".join({"top": "上", "bottom": "下", "left": "左", "right": "右"}[e] for e in clipped)
        add("crop", f"主体贴近画布{sides}边，请检查发顶、手和鞋是否被裁切。")
    if info.get("decision") in {"missing", "unavailable", "uncertain"} or mask.mean() > .93:
        add("ground", "主体和背景难分离，先查看边缘或改用单色底。")
    # Exclude tiny detached dots from body extent, report clustered small marks
    # separately. A row of strokes may also be jewellery. Do not claim OCR.
    n, _, stats, _ = cv2.connectedComponentsWithStats(mask.astype("uint8"))
    main = int(np.argmax(stats[1:, 4])) + 1
    x, y, bw, bh, area = map(int, stats[main])
    result["bounds"] = _rect([x, y, x+bw, y+bh], w, h)
    if n > 2 and (np.count_nonzero(stats[1:, 4] > .19 * area) > 1):
        add("split", "存在多个大轮廓，请核对是否多角色、道具分离或断肢。")
    islands = [s for i, s in enumerate(stats) if i and i != main and 4 <= s[4] <= max(8, .015*area)
               and (s[0]+s[2] < x or s[0] >= x+bw or s[1]+s[3] < y or s[1] >= y+bh)]
    if len(islands) >= 3:
        add("marks", "主体外有多处碎片，请放大检查文字、标记或悬空饰品。")
    rgb = np.array(src.convert("RGB"))
    rgb[~mask] = 246
    try:
        anchor, head = _portrait(rgb, mask)
    except Exception:
        anchor, head = None, {"state": "unavailable"}
    result["head_parser"] = head.get("state", "unknown")
    # Human-face detectors are often silent on a large cartoon head.
    # Use exactly the same two-scale gate as the production partitioner.
    anime = None
    if anchor is None or (anchor.box[2]-anchor.box[0]) > .14*bh:
        try:
            from core.segment_engine import figure_head
            anime = figure_head.locate(rgb, mask)
        except Exception:
            anime = None
    if anime:
        regions = figure_head.regions(anime, rgb, mask)
        cx, cy, d = anime["x"], anime["y"], anime["d"]
        result.update(face="anime_pair", head_parser="two_scale", pair_error=anime["pair_error"],
                      face_rect=_rect([cx-d,cy-d,cx+d,anime["chin"]],w,h),
                      eye_pixels=[int(regions["eyes_"+s].sum()) for s in ("left","right")])
        if "mouth" not in regions:
            add("mouth", "双眼定位成功，但未分出明确唇线。请核对点状嘴或局部补画。",
                [cx-.46*d, cy+.29*d, cx+.46*d, anime["chin"]])
        elif regions["mouth"].sum() < max(8,.011*d*d):
            add("mouth", "嘴线较细，请放大核对开合时的边缘。",
                [cx-.46*d,cy+.29*d,cx+.46*d,anime["chin"]])
    elif anchor is None:
        result["face"] = "unverified"
        add("face", "未可靠定位五官，需核对脸部方向、遮挡和尺寸。")
    else:
        result["face"] = "yunet"
        x0, y0, x1, y1 = anchor.box
        fw, fh = max(x1 - x0, 1), max(y1 - y0, 1)
        mid_x, mid_y = anchor.eye_mid
        result["face_rect"] = _rect(anchor.box, w, h)
        eyes = [int(head.get("eyes", {}).get("eyes_"+s, 0)) for s in ("left", "right")]
        result["eye_pixels"] = eyes
        eye_box = [x0, mid_y - .23 * fh, x1, mid_y + .24 * fh]
        if head.get("state") != "applied":
            add("eyes", "面部有定位点，眼部语义分区未确认。", eye_box)
        elif min(eyes) < max(4, .42 * max(eyes)):
            add("eyes", "两眼可分离面积不均，请检查刘海遮挡、侧脸或闭眼。", eye_box)
        if min(fw, fh) * size[0] / w < 60:
            add("detail", "脸部有效像素偏少，瞳孔与嘴线可能难以独立变形。")
        # Inspect local contrast, not the visually unreliable skin-tone threshold.
        xa, xb = max(0, int(mid_x-.27*fw)), min(w, int(mid_x+.27*fw))
        my = (anchor.right_mouth[1]+anchor.left_mouth[1])*.5
        ya, yb = max(0, int(my-.11*fh)), min(h, int(my+.10*fh)+1)
        perioral = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)[ya:yb, xa:xb][mask[ya:yb, xa:xb]]
        if len(perioral) > 8:
            contrast = np.percentile(perioral, 55) - np.percentile(perioral, 5)
            result["mouth_contrast"] = round(float(contrast), 2)
            if contrast < 14:
                add("mouth", "嘴部明暗差较弱，请放大检查是否有连续的唇线。", [xa, ya, xb, yb])
    if min(size) < 512:
        add("resolution", "短边小于 512 像素，精修时建议使用更高分辨率原图。")
    return result


def main(path: str):
    from core.image_gen.studio_edit import read_image
    models = Path(sys.executable).resolve().parent.parent / "models"
    if models.is_dir():
        os.environ.setdefault("LIVE2D_MODELS_DIR", str(models))
    try:
        report = inspect_art(read_image(path))
        print(json.dumps(report, allow_nan=False))
    except Exception:
        print('{"version":0}')
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1]))
