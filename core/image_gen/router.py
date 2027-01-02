#!/usr/bin/env python3
"""
Pygmalion Studio - Provider Router (Abstract Provider Registry)

Automatically discovers and routes to the best available image provider.
Priority: local (comfyui/sd_webui) > moss (built-in) > seedream > sensenova > openai.
"""

import os
import time
from pathlib import Path
from typing import Optional, Dict, List, Callable, Type

from core.image_gen.base import ImageProvider, GenerationResult, GenerationError
from core.image_gen.registry import PRIORITY_NAMES, spec_for
from core.logger import get_logger

log = get_logger("image_gen")


class ProviderRouter:
    """Routes image generation to the best available provider.

    Provider priority (from registry.py):
    1. Local engines (ComfyUI / SD WebUI)
    2. MOSS (built-in default cloud engine, requires MOSS_API_KEY)
    3. Seedream/ARK, SenseNova, OpenAI-compatible (if key available)
    """

    def __init__(self, config=None):
        from core.config import config as global_config
        self.config = config or global_config
        self._providers: Dict[str, ImageProvider] = {}
        self._registry: Dict[str, Type[ImageProvider]] = {}
        self._on_progress: Optional[Callable[[str, float], None]] = None
        self._register_defaults()

    def _register_defaults(self):
        """Register built-in providers."""
        from core.image_gen.comfyui import ComfyUIProvider
        from core.image_gen.local_placeholder import LocalPlaceholderProvider
        from core.image_gen.moss import MossProvider
        from core.image_gen.openai_compat import OpenAICompatProvider
        from core.image_gen.sd_webui import SDWebUIProvider
        from core.image_gen.sensenova import SenseNovaProvider
        from core.image_gen.seedream import SeedreamProvider
        # 本地引擎优先：ComfyUI / SD WebUI（必须本机地址，见 local_http）。
        self.register_provider("comfyui", ComfyUIProvider)
        self.register_provider("sd_webui", SDWebUIProvider)
        self.register_provider("moss", MossProvider)
        self.register_provider("sensenova", SenseNovaProvider)
        self.register_provider("seedream", SeedreamProvider)
        # OpenAI Images API 兼容端点（官方/one-api 等网关/本地自建），
        # 使任意外部生成大模型都能接入上游路由。
        self.register_provider("openai", OpenAICompatProvider)
        # 离线占位图不参与正常优先级，但会在 auto_fallback=True 且所有真实引擎
        # 失败时接住主链路。结果带 local_placeholder 标记，界面和历史记录都能
        # 明确告诉用户这不是真实生成图，同时保证安装后无密钥、断网也能继续做
        # 分层、PSD 和 Live2D 导出。
        self.register_provider("local_placeholder", LocalPlaceholderProvider)

    # 统一的路由优先级：本机引擎优先，其次才是云端（付费 Key / 免费兜底）。
    # 顺序的唯一来源是 core/image_gen/registry.py；``local_placeholder``
    # 不在表内 —— 见 ``_register_defaults`` 的说明。
    PRIORITY = list(PRIORITY_NAMES)

    # 只连本机、不发外网请求的 provider。
    LOCAL_PROVIDERS = ("comfyui", "sd_webui", "local_placeholder")

    @staticmethod
    def local_only() -> bool:
        """LIVE2D_LOCAL_ONLY=1 时只允许本地 provider（零外网请求）。"""
        return (os.environ.get("LIVE2D_LOCAL_ONLY", "") or "").strip().lower() in (
            "1", "true", "yes", "on",
        )

    def effective_priority(self) -> List[str]:
        """本次运行实际会尝试的 provider 顺序。"""
        if self.local_only():
            return [n for n in self.PRIORITY if n in self.LOCAL_PROVIDERS]
        return list(self.PRIORITY)

    def register_provider(self, name: str, provider_cls: Type[ImageProvider]):
        """Register a new provider class."""
        self._registry[name] = provider_cls

    def set_progress_callback(self, callback: Callable[[str, float], None]):
        self._on_progress = callback

    def _get_provider(self, name: str) -> Optional[ImageProvider]:
        """Get or create a provider instance."""
        if name not in self._providers and name in self._registry:
            try:
                instance = self._registry[name](config=self.config)
                if self._on_progress:
                    instance.set_progress_callback(self._on_progress)
                self._providers[name] = instance
            except Exception as e:
                log.warning(f"Failed to initialize provider {name}: {e}")
                return None
        return self._providers.get(name)

    def get_available_providers(self) -> List[Dict[str, str]]:
        """Return list of available providers with metadata."""
        result = []
        # Priority order（本地模式下列表里只剩本机引擎，不会出现云端项）
        priority = self.effective_priority()
        for name in priority:
            if name in self._registry:
                p = self._get_provider(name)
                if p and p.is_available():
                    result.append({
                        "name": name,
                        "display_name": p.display_name,
                        "requires_key": p.requires_api_key,
                    })
        return result

    def auto_select(self) -> Optional[ImageProvider]:
        """Auto-select the best available provider."""
        for name in self.effective_priority():
            p = self._get_provider(name)
            if p and p.is_available():
                log.debug(f"Auto-selected provider: {p.display_name}")
                return p
        return None

    def generate(
        self,
        prompt: str,
        output_path: Optional[str] = None,
        width: int = 1024,
        height: int = 1024,
        provider: Optional[str] = None,
        negative_prompt: Optional[str] = None,
        seed: Optional[int] = None,
        auto_fallback: bool = True,
        **kwargs
    ) -> GenerationResult:
        """Generate an image using the specified or auto-selected provider.

        If auto_fallback is True, tries next provider on failure.
        P1-2 FIX: Cleans up temp files on failure.
        """
        # Determine output path
        if output_path is None:
            out_dir = Path(self.config.output_dir)
            out_dir.mkdir(parents=True, exist_ok=True)
            timestamp = int(time.time())
            output_path = str(out_dir / f"generated_{timestamp}.png")

        # Select provider(s) to try
        if provider:
            providers_to_try = [provider]
        else:
            providers_to_try = self.effective_priority()
        if auto_fallback and "local_placeholder" not in providers_to_try:
            providers_to_try = list(providers_to_try) + ["local_placeholder"]

        last_error = None
        temp_files = set()
        attempted = 0

        for prov_name in providers_to_try:
            p = self._get_provider(prov_name)
            if p is None or not p.is_available():
                continue
            attempted += 1

            # Track output for cleanup
            temp_files.add(output_path)

            try:
                log.info(f"Trying provider: {p.display_name}")
                result = p.generate(
                    prompt=prompt,
                    output_path=output_path,
                    width=width,
                    height=height,
                    negative_prompt=negative_prompt,
                    seed=seed,
                    **kwargs
                )
                if result.success:
                    log.success(f"Image generated via {p.display_name}: {result.image_path}")
                    return result
                last_error = GenerationError(result.error or "Unknown error", provider=prov_name)
            except GenerationError as e:
                last_error = e
                log.warning(f"Provider {prov_name} failed: {e}")
                if not auto_fallback or not e.retryable:
                    break
            except Exception as e:
                last_error = GenerationError(str(e), provider=prov_name)
                log.warning(f"Provider {prov_name} error: {e}")

            # P1-2 FIX: Clean up partial output on failure
            if os.path.exists(output_path):
                try:
                    os.remove(output_path)
                except OSError:
                    pass

            if not auto_fallback:
                break

        # 一个引擎都没试成过 vs 试了全部失败：前者要给出**能照做**的下一步，
        # 不能只说 "Last error: None"。
        if attempted == 0:
            raise GenerationError(
                "还没有可用的图像引擎。请在「设置」里配置 MOSS / Seedream / SenseNova / "
                "OpenAI 兼容端点的密钥，或在本机启动 ComfyUI / SD WebUI 后重试。",
                provider="none",
                retryable=False,
                code="no_image_engine",
            )
        raise GenerationError(
            f"All providers failed. Last error: {last_error}",
            provider="all",
            retryable=False
        )

    def get_provider_info(self) -> List[Dict]:
        """Return info about all registered providers (available or not)."""
        info = []
        for name, cls in self._registry.items():
            try:
                p = self._get_provider(name)
                if p:
                    spec = spec_for(name)
                    info.append({
                        "name": name,
                        "display_name": p.display_name,
                        "available": p.is_available(),
                        "requires_key": p.requires_api_key,
                        "local": name in self.LOCAL_PROVIDERS,
                        "setup_guide": p.get_setup_guide(),
                        # 「测试连接」用多大图 / 是否消耗额度：前端据此提示成本。
                        "probe_size": list(spec.probe_size) if spec else None,
                        "probe_note": spec.probe_note if spec else "",
                    })
            except Exception as e:
                info.append({
                    "name": name,
                    "available": False,
                    "error": str(e),
                })
        return info


# Singleton
_router: Optional[ProviderRouter] = None


def get_router(config=None) -> ProviderRouter:
    global _router
    if _router is None:
        _router = ProviderRouter(config=config)
    return _router


if __name__ == "__main__":
    router = get_router()
    print("Available providers:")
    for info in router.get_provider_info():
        status = "✓" if info.get("available") else "✗"
        key = " (needs API key)" if info.get("requires_key") else " (free)"
        print(f"  [{status}] {info.get('display_name', info['name'])}{key}")
