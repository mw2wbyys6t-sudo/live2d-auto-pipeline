"""Unit tests for Live2D portrait prompt specialization, layerability scoring, and DNSPin."""
from __future__ import annotations

import socket
from PIL import Image, ImageDraw

from core.image_gen.base import DNSPin
from core.image_gen.portrait_spec import (
    CharacterDesignSpec,
    DEFAULT_NEGATIVE_PROMPT,
    build_live2d_moss_prompt,
    evaluate_live2d_layerability,
)


def _synthetic_front_portrait(w: int = 384, h: int = 512) -> Image.Image:
    img = Image.new("RGBA", (w, h), (255, 255, 255, 255))
    d = ImageDraw.Draw(img)
    cx = w // 2
    # Back hair silhouette
    d.ellipse((cx - 72, 48, cx + 72, 230), fill=(72, 86, 130, 255))
    # Torso & skirt
    d.polygon([(cx - 46, 185), (cx + 46, 185), (cx + 68, 370), (cx - 68, 370)], fill=(54, 72, 128, 255))
    # Arms slightly separated from torso
    d.rectangle((cx - 88, 195, cx - 54, 325), fill=(246, 220, 202, 255))
    d.rectangle((cx + 54, 195, cx + 88, 325), fill=(246, 220, 202, 255))
    # Legs
    d.rectangle((cx - 38, 370, cx - 10, 485), fill=(246, 220, 202, 255))
    d.rectangle((cx + 10, 370, cx + 38, 485), fill=(246, 220, 202, 255))
    # Neck & head
    d.rectangle((cx - 14, 155, cx + 14, 195), fill=(244, 214, 194, 255))
    d.ellipse((cx - 52, 64, cx + 52, 174), fill=(252, 228, 212, 255))
    # Eyes + mouth
    d.ellipse((cx - 30, 108, cx - 12, 128), fill=(48, 92, 186, 255))
    d.ellipse((cx + 12, 108, cx + 30, 128), fill=(48, 92, 186, 255))
    d.arc((cx - 12, 138, cx + 12, 152), 15, 165, fill=(195, 92, 102, 255), width=2)
    return img


def test_build_live2d_moss_prompt_enforces_clean_layerable_constraints():
    prompt, neg = build_live2d_moss_prompt("银发蓝瞳少女，学院风短外套")
    assert "正面平视" in prompt
    assert "前发、鬓发与后发" in prompt
    assert "领口" in prompt
    assert "纯白色背景" in prompt
    assert "只绘制一个完整角色" in prompt
    assert neg == DEFAULT_NEGATIVE_PROMPT
    assert len(prompt) <= 4000


def test_build_live2d_moss_prompt_from_structured_spec():
    spec = CharacterDesignSpec(
        name="星璃",
        framing="half_body",
        accessories="左侧星形发夹",
    )
    prompt, neg = build_live2d_moss_prompt("", spec)
    assert "左侧星形发夹" in prompt
    assert "半身" in prompt
    assert "多人" in neg


def test_evaluate_live2d_layerability_passes_clean_front_portrait():
    img = _synthetic_front_portrait()
    report = evaluate_live2d_layerability(img)
    assert report.overall_score >= 0.68
    assert report.head_clearance_ok is True
    assert report.margins_ok is True
    assert report.background_type in ("flat_solid", "transparent")
    assert report.symmetry_score > 0.75


def test_dns_pin_applies_requested_port_and_filters_socktype():
    cached = [
        (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("47.100.61.37", 0)),
        (socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP, "", ("47.100.61.37", 0)),
        (socket.AF_INET, socket.SOCK_RAW, 0, "", ("47.100.61.37", 0)),
    ]
    with DNSPin("api.moss.cn", cached):
        res = socket.getaddrinfo("API.MOSS.CN", 443, 0, socket.SOCK_STREAM)
    assert len(res) == 1
    af, socktype, proto, _, sockaddr = res[0]
    assert af == socket.AF_INET
    assert socktype == socket.SOCK_STREAM
    assert sockaddr == ("47.100.61.37", 443)
