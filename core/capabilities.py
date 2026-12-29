"""可选重型能力探测与安装计划。

基础包（requirements.desktop.txt）只带零前提主链路所需的轻依赖；rembg、
mediapipe、ASR、TTS、diffusers 等重能力不进包，由应用内按需下载器落
site-packages / 用户缓存。本模块只做「可导入性」探测 + 给出 pip 安装计划，
不自行联网安装（安装由 Go 后端以受控子进程执行，便于进度/失败跟踪）。

内置 ONNX 分层、头部细化和人工提示选区独立于这些按需依赖。
"""

from __future__ import annotations

import importlib.util
import sys
from typing import Dict, List

# 能力组 → 探测模块 + pip 包名（用于按需下载）。
# 探测用 importlib 模块名；pip spec 与模块名不同的（segment-anything→segment_anything）
# 在 spec 里单独给。
GROUPS: Dict[str, Dict[str, object]] = {
    "rembg": {
        "label": "rembg 背景移除（u2net 模型）",
        "probe": ["rembg"],
        "pip": ["rembg[cpu]"],
        "optional": True,
    },
    "mediapipe": {
        "label": "MediaPipe Python 面捕（学习式表情系数，另有原生面捕）",
        "probe": ["mediapipe"],
        "pip": ["mediapipe"],
        "optional": True,
    },
    "asr": {
        "label": "离线语音识别（faster-whisper）",
        "probe": ["faster_whisper"],
        "pip": ["faster-whisper"],
        "optional": True,
    },
    "tts": {
        "label": "Edge 在线 TTS（edge-tts，需联网）",
        "probe": ["edge_tts"],
        "pip": ["edge-tts"],
        "optional": True,
    },
    "tts_local": {
        "label": "本地离线神经网络 TTS（sherpa-onnx / Kokoro v1.1，Apache-2.0，不冲突 DirectML）",
        "probe": ["sherpa_onnx"],
        "pip": ["sherpa-onnx>=2.0.0"],
        "optional": True,
    },
    "diffusion": {
        "label": "本机 SD 1.5 生成式局部补画运行时",
        "probe": ["torch", "torchvision", "diffusers", "transformers", "accelerate", "safetensors"],
        "pip": ["torch==2.14.1", "torchvision==0.29.1", "diffusers==0.43.0", "transformers==5.19.0", "accelerate==1.16.0", "safetensors==0.8.0"],
        "optional": True,
    },
}


def _importable(module: str) -> bool:
    try:
        return importlib.util.find_spec(module) is not None
    except (ImportError, ValueError, ModuleNotFoundError):
        return False


def group_status(name: str) -> Dict[str, object]:
    spec = GROUPS[name]
    probes: List[str] = spec["probe"]  # type: ignore[assignment]
    from core.optional_runtime import activate, package_directory
    previous = sys.path[:]
    try:
        activate(name)
        present = {m: _importable(m) for m in probes}
    finally:
        sys.path[:] = previous
    installed = all(present.values())
    partial = any(present.values()) and not installed
    return {
        "group": name,
        "label": spec["label"],
        "installed": installed,
        "partial": partial,
        "modules": present,
        "pip_spec": spec["pip"],
        "optional": True,
        "package_directory": str(package_directory(name) or ""),
    }


def report() -> Dict[str, object]:
    """返回全部能力组状态，供 /api/capabilities 使用。"""
    return {
        "capabilities": [group_status(g) for g in GROUPS],
        "note": "可选运行时安装到应用自己的可写目录。模型文件与依赖分别校验，"
                "离线完整版已包含 SD 1.5 补画模型。内置分层无需这些可选依赖。",
    }


if __name__ == "__main__":
    import json
    print(json.dumps(report(), ensure_ascii=False, indent=2))
