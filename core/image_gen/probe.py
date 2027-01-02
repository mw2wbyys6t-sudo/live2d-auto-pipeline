"""连接测试：默认仅做本地配置检查的上游不扣费，显式确认后才真实出图。

为什么绕开 workflow：``generateWithCharacter`` 在任意失败时都会回退
本地占位图并返回 success=true，用它做"测试连接"会把 402/缺 Key 也判成
成功。这里只调 provider 本身，失败就是失败。

输出只包含布尔/耗时/尺寸/脱敏后的错误摘要，**绝不回传 Key**。
"""

from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Dict, Optional

from core.image_gen.base import GenerationError
from core.image_gen.registry import spec_for

_REDACT = re.compile(r"(sk-[A-Za-z0-9_-]{8,}|Bearer\s+[A-Za-z0-9._\-]{8,})")


def _safe_message(text: str, limit: int = 300, token: str = "") -> str:
    out = str(text or "")
    if token and len(token) >= 4:
        out = out.replace(token, "[REDACTED]")
    return _REDACT.sub("[REDACTED]", out)[:limit]


def _moss_local_config(spec, base_url: Optional[str], model: Optional[str]):
    """MOSS 本地配置检查：只校验密钥格式与 endpoint/model，不发起任何生图或下载请求。"""
    from core.image_gen.moss import (
        _moss_settings_defaults,
        _validate_token,
        resolve_endpoint,
        resolve_model,
        resolve_token,
    )

    settings_base, settings_model = _moss_settings_defaults()
    ep_in = base_url if base_url is not None else (settings_base or None)
    model_in = model if model is not None else (settings_model or None)
    try:
        endpoint = resolve_endpoint(ep_in)
        resolved_model = resolve_model(model_in)
    except Exception as exc:
        from core.image_gen.studio_edit import ArtError

        msg = str(exc) if isinstance(exc, ArtError) else "MOSS 接口地址或模型名配置无效。"
        return None, {
            "ok": False,
            "provider": "moss",
            "paid": False,
            "charged_credits": 0,
            "error_code": "invalid_config",
            "message": msg,
            "probe_note": spec.probe_note,
        }

    token = resolve_token()
    try:
        _validate_token(token)
    except Exception:
        missing = not token
        return None, {
            "ok": False,
            "provider": "moss",
            "paid": False,
            "charged_credits": 0,
            "error_code": "missing_key" if missing else "invalid_key",
            "message": (
                "未配置 MOSS Key：请在设置页填写 MOSS API Key 并保存，或设置环境变量 MOSS_API_KEY"
                "（本次未发起生图，未消耗积分）。"
                if missing else
                "MOSS 密钥格式无效（长度或字符不符合要求），本次未发起生图，未消耗积分。"
            ),
            "probe_note": spec.probe_note,
        }
    return (token, endpoint, resolved_model), {
        "ok": True,
        "provider": "moss",
        "paid": False,
        "charged_credits": 0,
        "message": "MOSS 配置检查通过（密钥与接口地址格式有效），未发起真实生图，未消耗积分。",
        "endpoint": endpoint,
        "model": resolved_model,
        "probe_note": spec.probe_note,
    }


def _probe_moss_free(spec, base_url: Optional[str], model: Optional[str]) -> Dict:
    _, result = _moss_local_config(spec, base_url, model)
    return result


def _probe_moss_paid(spec, out_dir: str, base_url: Optional[str], model: Optional[str]) -> Dict:
    """显式 confirm_paid=True 后的 MOSS 最小尺寸真实出图（512×512，4 积分）。"""
    from core.image_gen.moss import MossProvider, quote

    cfg_tuple, local_result = _moss_local_config(spec, base_url, model)
    width, height = spec.probe_size
    credits = quote(width, height)
    if cfg_tuple is None:
        local_result["paid"] = True
        local_result["charged_credits"] = 0
        local_result["probe_size"] = [width, height]
        return local_result
    token, endpoint, resolved_model = cfg_tuple

    instance = MossProvider()
    out_path = Path(out_dir) / f"probe_moss_{int(time.time())}.png"
    started = time.monotonic()
    try:
        result = instance.generate(
            prompt="anime girl, full body, front view, simple white background, clean line art",
            output_path=str(out_path),
            width=width,
            height=height,
            negative_prompt="low quality, blurry, extra fingers",
            seed=42,
            max_wait=5,
            send_prompt=True,
            approved_credits=credits,
            token=token,
            base_url=endpoint,
            model=resolved_model,
        )
    except Exception as exc:
        return {
            "ok": False,
            "provider": "moss",
            "paid": True,
            "charged_credits": 0,
            "error_code": getattr(exc, "code", "") or "generation_failed",
            "message": _safe_message(str(exc), token=token),
            "elapsed_ms": int((time.monotonic() - started) * 1000),
            "probe_size": [width, height],
            "probe_note": spec.probe_note,
        }

    return {
        "ok": True,
        "provider": "moss",
        "paid": True,
        "charged_credits": credits,
        "elapsed_ms": int((time.monotonic() - started) * 1000),
        "probe_size": [width, height],
        "model": getattr(result, "model", resolved_model),
        "image_path": getattr(result, "image_path", str(out_path)),
        "probe_note": spec.probe_note,
    }


def probe(provider: str, out_dir: str, confirm_paid: bool = False,
          base_url: Optional[str] = None, model: Optional[str] = None) -> Dict:
    """对指定 provider 做连接测试。

    - ``provider == "moss"`` 且 ``confirm_paid=False``（默认）：只做本地配置检查，
      不生图、不消耗积分、不实例化 provider 发起 generate；
    - ``provider == "moss"`` 且 ``confirm_paid=True``：最小尺寸（512×512）真实出图；
    - 其他上游：保持原有最小尺寸真实出图行为不变。
    """
    spec = spec_for(provider)
    if spec is None:
        return {"ok": False, "error_code": "unknown_provider",
                "message": f"未知的图像上游: {provider}"}

    if provider == "moss":
        if not confirm_paid:
            return _probe_moss_free(spec, base_url, model)
        return _probe_moss_paid(spec, out_dir, base_url, model)

    from core.image_gen.router import ProviderRouter

    router = ProviderRouter()
    instance = router._get_provider(provider)  # 同包内部入口，避免为测试新增公开 API
    if instance is None:
        return {"ok": False, "error_code": "unavailable",
                "message": "上游初始化失败（依赖缺失或配置不可读）"}

    if spec.requires_key and not instance.is_available():
        return {"ok": False, "error_code": "missing_key",
                "message": "尚未配置 API Key", "probe_note": spec.probe_note}
    if spec.local and not instance.is_available():
        return {"ok": False, "error_code": "offline",
                "message": "本地引擎未启动或地址不可达", "probe_note": spec.probe_note}

    width, height = spec.probe_size
    out_path = Path(out_dir) / f"probe_{provider}_{int(time.time())}.png"
    started = time.monotonic()
    try:
        result = instance.generate(
            prompt="anime girl, full body, front view, simple white background, clean line art",
            output_path=str(out_path),
            width=width,
            height=height,
            negative_prompt="low quality, blurry, extra fingers",
            seed=42,
            # 免费通道有 45 秒/张的硬限速：测试连接不该把界面挂住等满一轮，
            # 等不起就返回 rate_limited，让用户知道「过多久再来测」。
            max_wait=5,
        )
    except GenerationError as exc:
        code = getattr(exc, "code", "") or ""
        if not code and "402" in str(exc):
            code = "http_402"
        return {
            "ok": False,
            "error_code": code or "generation_failed",
            "message": _safe_message(str(exc)),
            "elapsed_ms": int((time.monotonic() - started) * 1000),
            "probe_size": [width, height],
            "probe_note": spec.probe_note,
        }
    except Exception as exc:  # 网络/依赖异常也按业务失败返回，不抛 500
        return {
            "ok": False,
            "error_code": "failed",
            "message": _safe_message(f"{type(exc).__name__}: {exc}"),
            "elapsed_ms": int((time.monotonic() - started) * 1000),
            "probe_size": [width, height],
            "probe_note": spec.probe_note,
        }

    return {
        "ok": True,
        "elapsed_ms": int((time.monotonic() - started) * 1000),
        "probe_size": [width, height],
        "provider": provider,
        "model": getattr(result, "model", ""),
        "image_path": getattr(result, "image_path", str(out_path)),
        "probe_note": spec.probe_note,
    }
