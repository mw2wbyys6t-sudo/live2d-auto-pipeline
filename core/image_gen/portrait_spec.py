#!/usr/bin/env python3
"""Application-layer Live2D Character Prompt Specialization & Pre-Layering Quality Evaluator.

Honest architectural boundary:
- This module performs **structured prompt specialization** (front-view,
  layer-friendly silhouette, unobstructed collar/hands, clean neutral backdrop,
  no text/split-sheet artifacts) and **objective post-generation layerability
  evaluation** backed by :class:`VisualUnderstandingEngine`.
- It is NOT model-weight fine-tuning; it optimizes upstream API requests (such
  as MOSS ``moss-image-sft-1.0``) so generated illustrations flow cleanly into
  the unified ``拆分部件`` -> ``制作模型`` pipeline.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List

import numpy as np
from PIL import Image

from core.segment_engine.visual_understanding import VisualUnderstandingEngine


@dataclass
class CharacterDesignSpec:
    name: str = ""
    age_proportion: str = "成年二次元少女，标准头身比"
    face_eyes: str = "精致二次元五官，清晰瞳孔高光与睫毛，微微笑容"
    hair: str = "层次分明的前发刘海、两侧鬓发与后发，发丝不遮挡眼睛"
    outfit: str = "设计精致的学院/奇幻服饰，衣领与颈部分明，衣袖与躯干自然分离"
    accessories: str = ""
    framing: str = "full_body"  # full_body | half_body | bust_upper
    style: str = "高质量二次元日系平涂插画，线条清晰干净，色彩明快柔和"
    background: str = "均匀纯白色背景，画面四周留白，无文字水印"


@dataclass
class LayerabilityReport:
    overall_score: float
    passed: bool
    art_style: str
    framing: str
    foreground_method: str
    background_type: str
    head_clearance_ok: bool
    margins_ok: bool
    symmetry_score: float
    face_detected: bool
    recommendations: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


DEFAULT_NEGATIVE_PROMPT = (
    "多人, 背面, 侧脸, 裁剪头顶, 裁剪脚部, 复杂杂乱背景, 文字, 水印, 签名, 网格线, "
    "拆件图, 三视图, 多余手指, 畸形手部, 模糊, 低分辨率, 阴影遮脸, 手遮挡脸部"
)


def build_live2d_moss_prompt(
    user_description: str,
    spec: CharacterDesignSpec | None = None,
) -> tuple[str, str]:
    """Build a Live2D-layering-friendly Chinese prompt & negative prompt for MOSS SFT 1.0."""
    sp = spec or CharacterDesignSpec()
    desc = user_description.strip()
    lower = desc.lower()

    framing_phrase = {
        "full_body": "单人完整全身站姿，从发顶到鞋底完整处于画面内，双臂自然微张与躯干留有间隙，双手五指自然清晰可见",
        "half_body": "单人半身正面立绘，头顶留白充足，肩部与双臂结构清晰完整",
        "bust_upper": "单人胸像正面立绘，头顶留白充足，颈部与衣领轮廓清晰",
    }.get(sp.framing, "单人完整全身站姿，头顶和脚底留白充足")

    parts: List[str] = []
    if desc:
        parts.append(desc)
    else:
        parts.extend([sp.age_proportion, sp.face_eyes, sp.hair, sp.outfit])
        if sp.accessories:
            parts.append(sp.accessories)

    if not any(k in lower for k in ("正面", "平视", "front")):
        parts.append("正面平视居中构图")
    if not any(k in lower for k in ("全身", "半身", "胸像", "full body", "bust")):
        parts.append(framing_phrase)
    if not any(k in lower for k in ("前发", "后发", "发束", "hair")):
        parts.append("前发、鬓发与后发结构分明，不遮挡五官")
    parts.append("领口、颈部、袖口和躯干边界清晰，适合 Live2D 部件拆分与动画绑定")
    if not any(k in lower for k in ("背景", "白底", "纯色", "background")):
        parts.append(sp.background)
    if not any(k in lower for k in ("水彩", "油画", "厚涂", "赛璐璐", "平涂", "画风", "style")):
        parts.append(sp.style)
    parts.append("只绘制一个完整角色，无多视角拼图、无文字标签、无边框装饰")

    return "，".join(p.strip("，, ") for p in parts if p.strip()), DEFAULT_NEGATIVE_PROMPT


def evaluate_live2d_layerability(image: Image.Image) -> LayerabilityReport:
    """Objectively score a generated or imported illustration for Live2D layering readiness."""
    eng = VisualUnderstandingEngine(vlm_backend="local")
    u, fg, _ = eng.understand(image)
    h, w = fg.shape
    bx0, by0, bx1, by1 = u.framing.body_bbox
    recs: List[str] = []

    top_margin = by0 / max(1.0, float(h))
    left_margin = bx0 / max(1.0, float(w))
    right_margin = (w - 1 - bx1) / max(1.0, float(w))
    head_ok = top_margin >= 0.025 and "top" not in u.foreground.clipped_edges
    margins_ok = left_margin >= 0.02 and right_margin >= 0.02

    # Horizontal silhouette symmetry around detected face midline
    mid = int(round(u.framing.mid_x))
    half = min(mid, w - 1 - mid)
    if half > 16:
        left_s = fg[:, mid - half : mid][:, ::-1]
        right_s = fg[:, mid : mid + half]
        inter = int((left_s & right_s).sum())
        union = max(1, int((left_s | right_s).sum()))
        sym = inter / float(union)
    else:
        sym = 0.5

    face_detected = u.anchors.get("confidence", 0.0) >= 0.65
    bg_clean = u.foreground.background_type in ("transparent", "flat_solid")

    score = 0.0
    score += 0.28 if bg_clean else (0.18 if u.foreground.confidence >= 0.72 else 0.08)
    score += 0.24 if face_detected else 0.10
    score += 0.20 if head_ok else 0.05
    score += 0.14 if margins_ok else 0.06
    score += 0.14 * min(1.0, sym / 0.78)

    if not head_ok:
        recs.append("头顶距画布上沿过近或被裁切，建议增加顶部留白")
    if not margins_ok:
        recs.append("角色左右边缘贴边，建议增加左右留白以免转头/摆臂穿帮")
    if not bg_clean:
        recs.append("背景存在纹理或渐变，已自动启用复杂背景前景剥离")
    if not face_detected:
        recs.append("面部轮廓不够清晰，建议正面光照明亮且发丝不遮挡双眼")

    return LayerabilityReport(
        overall_score=round(score, 3),
        passed=score >= 0.68 and head_ok,
        art_style=u.style.art_style,
        framing=u.framing.framing,
        foreground_method=u.foreground.method,
        background_type=u.foreground.background_type,
        head_clearance_ok=head_ok,
        margins_ok=margins_ok,
        symmetry_score=round(sym, 3),
        face_detected=face_detected,
        recommendations=recs,
    )
