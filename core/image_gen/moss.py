"""MOSS Image SFT single-image transport and recoverable local receipt.

Only text crosses the service boundary. Never retry a generation, even if the
connection dies after submission. Recovery only re-downloads an existing result.
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import re
import tempfile
import time
from urllib.parse import urlsplit

from PIL import Image, ImageOps

from core.image_gen.studio_edit import ArtError

ENDPOINT = "https://api.moss.cn/v1/images/generations"
MODEL = "moss-image-sft-1.0"
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


def _checked_target(url: str):
    from core.image_gen.base import CheckedURL, GenerationError

    host = (urlsplit(url).hostname or "").lower()
    loopback = host in _LOOPBACK_HOSTS
    try:
        # 回环主机显式加入 trusted_hosts（CheckedURL 默认拒绝非公网字面量 IP）；
        # 公网主机 trusted_hosts 为空，强制要求解析结果为公网 IP（防 SSRF / DNS rebinding）。
        return CheckedURL.parse(url, frozenset({host}) if loopback else frozenset())
    except (GenerationError, ValueError):
        raise ArtError("MOSS 接口地址未通过安全校验（需为公网 HTTPS 地址或本机回环地址）。") from None


def resolve_endpoint(base_or_endpoint: str | None) -> str:
    """把用户填写的 MOSS 接口地址规范化为完整 images/generations URL 并做安全校验。

    规则：
    - None、空字符串或纯空白 -> 官方默认 ``ENDPOINT``；
    - 非空时拒绝反斜杠、任何空白/控制字符、用户名密码（userinfo）、query/fragment；
    - 公网仅允许 https，回环（127.0.0.1 / localhost / ::1）额外允许 http；
    - 去掉末尾 ``/``；若以 ``/images/generations`` 结尾原样返回，否则拼接 ``/v1/images/generations``；
    - 最后经 ``CheckedURL.parse`` 做 SSRF 校验（公网要求解析结果为公网 IP）。
    """
    if base_or_endpoint is None:
        return ENDPOINT
    if not isinstance(base_or_endpoint, str):
        raise ArtError("MOSS 接口地址格式不正确。")
    if not base_or_endpoint.strip():
        return ENDPOINT
    raw = base_or_endpoint
    if (len(raw) > 2048 or "\\" in raw
            or any(ch.isspace() or ord(ch) < 0x20 or ord(ch) == 0x7f for ch in raw)):
        raise ArtError("MOSS 接口地址不能包含空格或反斜杠。")
    try:
        parsed = urlsplit(raw)
        host = (parsed.hostname or "").lower()
        _ = parsed.port
    except ValueError:
        raise ArtError("MOSS 接口地址不是合法的 URL。") from None
    loopback = host in _LOOPBACK_HOSTS
    scheme = (parsed.scheme or "").lower()
    if not host or parsed.username is not None or parsed.password is not None or "@" in parsed.netloc:
        raise ArtError("MOSS 接口地址缺少主机名或包含内嵌用户名密码。")
    if parsed.query or parsed.fragment:
        raise ArtError("MOSS 接口地址请勿携带查询参数或片段（#）。")
    if scheme != "https" and not (scheme == "http" and loopback):
        raise ArtError("MOSS 外部接口地址必须使用 HTTPS（仅本机回环地址可用 http）。")
    base = raw.rstrip("/")
    result = base if base.endswith("/images/generations") else base + "/v1/images/generations"
    _checked_target(result)
    return result


def _valid_model_text(text) -> bool:
    return (isinstance(text, str) and 1 <= len(text) <= 120
            and not any(ch.isspace() or ord(ch) < 0x20 or ord(ch) == 0x7f for ch in text))


def resolve_model(model: str | None) -> str:
    """None 或空字符串返回默认模型；否则 strip 后须为 1..120 字符、无空白/控制字符。"""
    if model is None or model == "":
        return MODEL
    if not isinstance(model, str):
        raise ArtError("MOSS 模型名格式不正确。")
    text = model.strip()
    if not _valid_model_text(text):
        raise ArtError("MOSS 模型名须为 1 至 120 个字符，且不能包含空白或控制字符。")
    return text


def _moss_settings_defaults() -> tuple[str, str]:
    """读取设置页保存的 providers.moss.base_url / model（缺省再看非敏感环境变量）。"""
    base, model = "", ""
    try:
        from core.settings_file import settings_path

        path = settings_path()
        if path is not None and path.is_file():
            data = json.loads(path.read_text(encoding="utf-8-sig"))
            providers = data.get("providers") if isinstance(data, dict) else None
            section = providers.get("moss") if isinstance(providers, dict) else None
            if isinstance(section, dict):
                raw_base, raw_model = section.get("base_url"), section.get("model")
                base = raw_base.strip() if isinstance(raw_base, str) else ""
                model = raw_model.strip() if isinstance(raw_model, str) else ""
    except Exception:
        base, model = "", ""
    if not base:
        base = (os.environ.get("MOSS_BASE_URL") or "").strip()
    if not model:
        model = (os.environ.get("MOSS_MODEL") or "").strip()
    return base, model


def resolve_token(explicit: str | None = None) -> str:
    """MOSS 密钥解析顺序：显式传入 -> 环境变量 MOSS_API_KEY -> 加密保险库/内存配置。"""
    if isinstance(explicit, str) and explicit.strip():
        return explicit.strip()
    env_token = (os.environ.get("MOSS_API_KEY") or "").strip()
    if env_token:
        return env_token
    try:
        from core.config import config as global_cfg

        stored = global_cfg._get_secret("MOSS_API_KEY")
        if isinstance(stored, str) and stored.strip():
            return stored.strip()
    except Exception:
        pass
    return ""


def _validate_token(token) -> str:
    value = (token or "").strip() if isinstance(token, str) else ""
    if not value or len(value) > 2048 or not value.isascii() or not value.isprintable() or " " in value:
        raise ArtError("请填写有效的 MOSS 密钥，或在设置页配置 MOSS 密钥。")
    return value


def quote(width: int, height: int) -> int:
    if (not all(type(v) is int and 256 <= v <= 2048 and v % 16 == 0 for v in (width, height))
            or width * height > 2_097_152):
        raise ArtError("MOSS 宽高须为 256 到 2048 之间的 16 的倍数，总像素不超过 2097152。")
    return 4 if width * height <= 1_048_576 else 6


def body_for(data, seed):
    if (data.get("engine") != "moss" or data.get("send_prompt") is not True
            or data.get("prompt_enhance", False) is not False or data.get("n", 1) != 1):
        raise ArtError("请确认仅发送本次文字，单张生成且关闭额外计费的提示改写。")
    model = resolve_model(data.get("model"))
    resolve_endpoint(data.get("endpoint"))
    if data.get("mode", "new") != "new" or any(k in data for k in (
            "reference", "image", "inputs", "rect", "mask", "send_image", "sync")):
        raise ArtError("MOSS Image SFT 仅支持文生图。参考与局部重绘请使用支持编辑的来源。")
    width, height = data.get("width"), data.get("height")
    credits = quote(width, height)
    if type(data.get("approved_credits")) is not int or data["approved_credits"] != credits:
        raise ArtError("请核对本次尺寸与积分估算后重新确认。")
    prompt, negative = data.get("prompt"), data.get("negative_prompt", "")
    if (not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 4000
            or not isinstance(negative, str) or len(negative) > 4000):
        raise ArtError("请填写角色描述。正反向描述各不超过 4000 字符。")
    if type(seed) is not int or not 0 <= seed < 2**53:
        raise ArtError("MOSS 随机编号应为 0 至 2 的 53 次方减一。")
    cfg = data.get("guidance", 3)
    if type(cfg) not in (float, int) or not 0 <= cfg <= 10:
        raise ArtError("MOSS 引导系数应为 0 至 10。")
    payload = dict(model=model, prompt=prompt, n=1, response_format="url",
                   size=f"{width}x{height}", seed=seed, guidance_scale=cfg, prompt_enhance=False)
    if negative.strip():
        if cfg <= 1:
            raise ArtError("使用反向描述时请将引导系数设为大于 1。")
        payload["negative_prompt"] = negative
    if "steps" in data:
        if type(data["steps"]) is not int or not 1 <= data["steps"] <= 100:
            raise ArtError("MOSS 采样步数应为 1 至 100。")
        payload["num_inference_steps"] = data["steps"]
    return payload


def _local_link(value: bytes, *, unlock=False) -> bytes:
    """Protect expiring result URLs for the signed-in Windows user only."""
    if os.name != "nt":
        raise OSError("Windows only")
    import ctypes as c
    from ctypes import wintypes as wt

    class Blob(c.Structure):
        _fields_ = [("length", wt.DWORD), ("data", c.c_void_p)]

    crypt = c.WinDLL("crypt32", use_last_error=True)
    free = c.WinDLL("kernel32").LocalFree
    free.argtypes, free.restype = [c.c_void_p], c.c_void_p
    op = crypt.CryptUnprotectData if unlock else crypt.CryptProtectData
    op.argtypes = [c.POINTER(Blob), c.c_void_p, c.POINTER(Blob), c.c_void_p,
                   c.c_void_p, wt.DWORD, c.POINTER(Blob)]
    op.restype = wt.BOOL
    buffer = c.create_string_buffer(value)
    src = Blob(len(value), c.addressof(buffer))
    dst = Blob()
    if not op(c.byref(src), None, None, None, None, 1, c.byref(dst)):
        raise OSError("Windows data protection failed")
    try:
        return c.string_at(dst.data, dst.length)
    finally:
        free(dst.data)


def _atomic(path: Path, contents: bytes):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        temp = Path(tmp.name)
        try:
            tmp.write(contents)
            tmp.flush()
            os.fsync(tmp.fileno())
        except OSError:
            tmp.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def _validate_link(url):
    if not isinstance(url, str) or len(url) > 16384:
        raise ArtError("服务返回的下载地址无效，请核对用量。")
    parsed = urlsplit(url)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
            or parsed.password is not None or "\\" in url or any(ch.isspace() for ch in url)):
        raise ArtError("仅接受安全的 HTTPS 下载地址，请核对用量。")
    return url


def _post(payload, token, endpoint=None):
    import requests
    from core.image_gen.base import DNSPin, read_bounded

    target = _checked_target(resolve_endpoint(endpoint))
    pin = DNSPin(target.host, target.addr_infos) if target.addr_infos else contextlib.nullcontext()
    headers = {"Authorization": "Bearer " + token}
    with requests.Session() as session, pin:
        session.trust_env = False
        with session.post(target.url, json=payload, headers=headers, timeout=(12, 600),
                          allow_redirects=False, stream=True) as response:
            status = response.status_code
            if status != 200:
                message = {
                    400: "描述、模型或尺寸不符合要求",
                    401: "密钥无效或过期",
                    402: "账户余额不足",
                    403: "账户没有调用权限",
                    429: "已达到调用频率或并发限制",
                    504: "服务等待超时，实际扣费状态未知",
                }.get(status, "服务未返回完整图片")
                raise ArtError(f"MOSS {status} · {message}。请核对平台用量，未自动重试。")
            result = json.loads(read_bounded(response, 1 << 20))
    return result


def _result(result, width, height):
    if not isinstance(result, dict) or result.get("error") or result.get("fallback"):
        raise ArtError("MOSS 返回异常，请核对平台用量，未自动重试。")
    items = result.get("data")
    if not isinstance(items, list) or len(items) != 1 or not isinstance(items[0], dict):
        raise ArtError("MOSS 没有返回单张图片，请核对平台用量。")
    usage = result.get("usage")
    if (not isinstance(usage, dict) or type(usage.get("generated_images")) is not int
            or usage.get("generated_images") != 1 or usage.get("output_width") != width
            or usage.get("output_height") != height):
        raise ArtError("MOSS 返回用量与要求不一致，请核对账单。未自动重试。")
    return _validate_link(items[0].get("url"))


def _download(url, size):
    from core.image_gen.base import checked_image_download

    content = checked_image_download(_validate_link(url))
    with Image.open(io.BytesIO(content), formats=("PNG", "JPEG", "WEBP")) as src:
        if src.size != size or getattr(src, "is_animated", False):
            raise ValueError("size")
        src.verify()
    with Image.open(io.BytesIO(content), formats=("PNG", "JPEG", "WEBP")) as src:
        picture = ImageOps.exif_transpose(src).convert("RGBA")
        if picture.size != size or not picture.getbbox():
            raise ValueError("empty")
        return picture


class Ticket:
    def __init__(self, data):
        tag = data.get("request_tag", "")
        if not isinstance(tag, str) or not re.fullmatch("[a-f0-9]{32}", tag):
            raise ArtError("缺少有效的本地任务编号。")
        root = Path(data.get("art_root", ""))
        if not root.is_absolute() or root.is_symlink():
            raise ArtError("请先设置可写的本机素材库。")
        root.mkdir(exist_ok=True, parents=True)
        store = root / "Moss"
        store.mkdir(exist_ok=True)
        if store.is_symlink() or store.resolve().parent != root.resolve():
            raise ArtError("素材记录目录无效。")
        self.receipt = store / f"{tag}.json"
        self.link = store / f"{tag}.bin"
        self.target = root / f"{tag}.png"
        self.tag = tag
        self.data = {}

    def update(self, state, **details):
        self.data.update(state=state, updated=int(time.time()), **details)
        _atomic(self.receipt, json.dumps(self.data, sort_keys=True).encode("ascii"))

    def claim(self, payload, data):
        if self.target.exists() or self.link.exists():
            raise ArtError("已有同编号结果，请在素材库查看。")
        fingerprint = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
        self.data = dict(version=1, tag=self.tag, model=payload.get("model") or MODEL, seed=payload["seed"],
                         width=data["width"], height=data["height"],
                         estimated_credits=data["approved_credits"], fingerprint=fingerprint,
                         created=int(time.time()), state="submitting")
        try:
            with self.receipt.open("xb") as output:
                output.write(json.dumps(self.data).encode("ascii"))
                output.flush()
                os.fsync(output.fileno())
        except FileExistsError:
            raise ArtError("此任务已经提交。请在历史中查看，未重复生图。") from None

    def recover(self):
        if (self.receipt.is_symlink() or self.link.is_symlink()
                or self.receipt.stat().st_size > 8192 or self.link.stat().st_size > 32768):
            raise ArtError("本地任务记录损坏。")
        self.data = json.loads(self.receipt.read_bytes())
        d = self.data
        # 自定义模型任务按 receipt 中实际记录的 model 恢复（默认模型仍是 MODEL）；
        # 不在此处恢复模型名不合法的损坏记录，也绝不重发生图。
        model = d.get("model")
        valid_model = (isinstance(model, str) and model == model.strip() and _valid_model_text(model))
        if (d.get("tag") != self.tag or not valid_model
                or d.get("state") not in ("downloading", "retry_download")
                or quote(d["width"], d["height"]) != d["estimated_credits"]):
            raise ArtError("没有可以重新下载的图片。")
        return _validate_link(_local_link(self.link.read_bytes(), unlock=True).decode("utf8"))

    def finish(self, url, publish):
        publish("download")
        try:
            image = _download(url, (self.data["width"], self.data["height"]))
            buf = io.BytesIO()
            image.save(buf, format="PNG")
            _atomic(self.target, buf.getvalue())
            with Image.open(self.target, formats=("PNG",)) as saved:
                saved.load()
                if saved.size != image.size:
                    raise ValueError("size")
            self.update("ready", sha256=hashlib.sha256(buf.getvalue()).hexdigest())
            with contextlib.suppress(OSError):
                self.link.unlink(missing_ok=True)
        except Exception:
            recoverable = self.link.is_file()
            self.update("retry_download" if recoverable else "download_failed")
            note = "可在历史中仅重试下载。" if recoverable else "请前往平台核对结果。"
            raise ArtError("MOSS 已返回结果，下载或图片验证失败。" + note + "未重新生图。") from None
        return image, dict(estimated_credits=self.data["estimated_credits"],
                           request_tag=self.tag, model=self.data.get("model", MODEL))


def generate(data, seed, publish):
    payload = body_for(data, seed)
    endpoint = resolve_endpoint(data.get("endpoint"))
    token = _validate_token(resolve_token(data.get("token")))
    ticket = Ticket(data)
    ticket.claim(payload, data)
    publish("wait")
    try:
        result = _post(payload, token, endpoint)
        url = _result(result, data["width"], data["height"])
    except Exception as exc:
        ticket.update("verify_usage")
        if isinstance(exc, ArtError):
            raise
        raise ArtError("MOSS 通信中断或响应无效。请先核对用量，未自动重试。") from None
    # A local protection failure must never discard a paid image.
    with contextlib.suppress(OSError):
        _atomic(ticket.link, _local_link(url.encode("utf8")))
    with contextlib.suppress(OSError):
        ticket.update("downloading", generated_images=1)
    return ticket.finish(url, publish)


def download_only(data, publish):
    if data.get("download_only") is not True:
        raise ArtError("请确认仅重新下载已生成的图片。")
    try:
        ticket = Ticket(data)
        url = ticket.recover()
    except Exception:
        raise ArtError("无法恢复当前用户的下载记录，未发起新的生图请求。") from None
    image, meta = ticket.finish(url, publish)
    return image, dict(meta, seed=ticket.data["seed"])


class MossProvider:
    """Built-in MOSS Image SFT provider adapter for ProviderRouter.

    Reuses the strict single-shot transport in this module (no retries,
    text-only request boundary, local recoverable receipt).
    """

    name = "moss"
    display_name = "MOSS (moss-image-sft-1.0)"
    requires_api_key = True
    is_local = False
    max_retries = 1
    timeout = 600

    def __init__(self, config=None):
        self.config = config
        self._on_progress = None

    def set_progress_callback(self, callback):
        self._on_progress = callback

    def _report_progress(self, phase: str, percent: float):
        if self._on_progress:
            self._on_progress(phase, min(max(percent, 0), 100))

    def _token(self) -> str:
        return resolve_token()

    def is_available(self) -> bool:
        return bool(self._token())

    def get_setup_guide(self) -> str:
        return "在设置中心填写 MOSS API Key 保存到加密保险库，或设置环境变量 MOSS_API_KEY 即可启用内置 MOSS 图像生成。"

    def generate(
        self,
        prompt: str,
        output_path: str,
        width: int = 768,
        height: int = 1024,
        negative_prompt=None,
        seed=None,
        **kwargs,
    ):
        import secrets
        from core.image_gen.base import GenerationError, GenerationResult

        start = time.time()
        token = resolve_token(kwargs.get("token"))
        if not token:
            raise GenerationError(
                "尚未配置 MOSS_API_KEY，请在设置中填写 MOSS 密钥后重试。",
                provider=self.name,
                retryable=False,
                code="missing_api_key",
            )
        settings_base, settings_model = _moss_settings_defaults()
        kw_ep = kwargs.get("endpoint") if kwargs.get("endpoint") is not None else kwargs.get("base_url")
        ep_in = kw_ep if (kw_ep is not None and kw_ep != "") else (settings_base or None)
        kw_model = kwargs.get("model")
        model_in = kw_model if (kw_model is not None and kw_model != "") else (settings_model or None)
        try:
            endpoint = resolve_endpoint(ep_in)
            model = resolve_model(model_in)
        except ArtError as exc:
            raise GenerationError(str(exc), provider=self.name, retryable=False, code="invalid_moss_config") from exc

        w = int(width)
        h = int(height)
        try:
            credits = quote(w, h)
        except ArtError as exc:
            raise GenerationError(str(exc), provider=self.name, retryable=False, code="invalid_size") from exc

        actual_seed = int(seed) if seed is not None else secrets.randbelow(2**31)
        out_path = Path(output_path).resolve()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        request_tag = hashlib.sha256(f"{time.time_ns()}:{actual_seed}:{out_path}".encode()).hexdigest()[:32]

        payload = {
            "engine": "moss",
            "model": model,
            "endpoint": endpoint,
            "mode": "new",
            "prompt": prompt,
            "negative_prompt": negative_prompt or "",
            "width": w,
            "height": h,
            "n": 1,
            "prompt_enhance": False,
            "send_prompt": bool(kwargs.get("send_prompt", False)),
            "approved_credits": kwargs.get("approved_credits", credits),
            "guidance": float(kwargs.get("guidance", 3.0)),
            "token": token,
            "request_tag": request_tag,
            "art_root": str(out_path.parent),
        }
        if "steps" in kwargs and kwargs["steps"] is not None:
            payload["steps"] = int(kwargs["steps"])

        if not payload["send_prompt"]:
            raise GenerationError(
                "MOSS 调用需要显式确认发送文字并核对积分估算（send_prompt=True）。",
                provider=self.name,
                retryable=False,
                code="consent_required",
            )

        self._report_progress("Generating (MOSS)", 15)
        try:
            image, meta = generate(payload, actual_seed, lambda phase: self._report_progress(f"MOSS: {phase}", 60))
        except ArtError as exc:
            raise GenerationError(str(exc), provider=self.name, retryable=False, code="moss_error") from exc

        image.save(out_path, format="PNG")
        self._report_progress("Done", 100)
        return GenerationResult(
            success=True,
            image_path=str(out_path),
            provider=self.name,
            model=model,
            prompt=prompt,
            width=w,
            height=h,
            seed=actual_seed,
            elapsed_seconds=time.time() - start,
            metadata=meta,
        )

