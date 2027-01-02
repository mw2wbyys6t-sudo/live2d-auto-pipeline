"""MOSS 自定义 Key（加密保险库）、自定义 endpoint/model 与默认免费探针契约测试。

所有用例完全离线、使用假密钥，并把 HOME/XDG_CONFIG_HOME/LIVE2D_DATA_DIR/
LIVE2D_VAULT_KEY_FILE 全部隔离到 tmp_path，绝不接触真实用户保险库或发起真实生图请求。
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import socket
import subprocess
import sys
from types import SimpleNamespace

import pytest
import requests
from PIL import Image

from core import settings_ops
from core.config import SecureConfig
import core.config as config_mod
from core.image_gen import moss, probe as probe_mod, registry
from core.image_gen.base import CheckedURL
from core.image_gen.probe import probe
from core.image_gen.studio_edit import ArtError

FAKE_KEY = "unit-test-moss-key-123"
FAKE_KEY_2 = "unit-test-moss-key-456"
REPO_ROOT = str(Path(__file__).resolve().parents[2])


@pytest.fixture
def isolated_vault(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    key_file = tmp_path / "cfg" / "vault.key"
    monkeypatch.setenv("LIVE2D_DATA_DIR", str(data_dir))
    monkeypatch.setenv("LIVE2D_PROJECT_ROOT", str(tmp_path / "proj"))
    monkeypatch.setenv("LIVE2D_VAULT_KEY_FILE", str(key_file))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.setenv("LIVE2D_SETTINGS_FILE", str(tmp_path / "settings.json"))
    monkeypatch.delenv("MOSS_API_KEY", raising=False)
    monkeypatch.setattr(SecureConfig, "_instance", None)
    monkeypatch.setattr(SecureConfig, "_loaded", False)
    fresh = SecureConfig()
    monkeypatch.setattr(config_mod, "config", fresh)
    assert key_file.parent.is_relative_to(tmp_path)
    return SimpleNamespace(cfg=fresh, data_dir=data_dir, key_file=key_file, tmp=tmp_path)


@pytest.fixture
def public_dns_only(monkeypatch):
    """让 CheckedURL.parse 真实运行其 IP/协议边界逻辑，但不产生真实 DNS 网络请求。"""
    original = socket.getaddrinfo

    def fake_getaddrinfo(host, port, *args, **kwargs):
        text = str(host)
        try:
            socket.inet_pton(socket.AF_INET, text)
            return original(host, port, *args, **kwargs)
        except OSError:
            pass
        if text == "api.moss.cn" or text.endswith(".example.com") or text == "localhost":
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port or 0))]
        raise socket.gaierror(f"offline test DNS blocked for {text}")

    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)


def _request(root, **kw):
    return dict(dict(engine="moss", width=768, height=1280, seed=224, steps=25,
                     prompt="成年飞行员，青绿色夹克", token="UNIT-TEST-ONLY",
                     approved_credits=4, send_prompt=True,
                     art_root=str(root), request_tag="ab" * 16), **kw)


def _forbid_network(monkeypatch):
    calls = []

    def boom(*args, **kwargs):
        calls.append((args, kwargs))
        raise AssertionError("network call forbidden in this test")

    monkeypatch.setattr(moss, "_post", boom)
    monkeypatch.setattr(moss.MossProvider, "generate", boom)
    monkeypatch.setattr(requests.Session, "post", boom)
    monkeypatch.setattr(requests.Session, "request", boom)
    monkeypatch.setattr(requests, "get", boom)
    monkeypatch.setattr(requests, "post", boom)
    return calls


# ---------------------------------------------------------------------------
# 1. 保险库加密读写与跨进程读回
# ---------------------------------------------------------------------------

def test_save_and_delete_moss_key_and_reload_from_vault(isolated_vault):
    assert settings_ops.key_status()["moss"] is False
    assert settings_ops.save_key("moss", FAKE_KEY) is True
    assert settings_ops.key_status()["moss"] is True
    assert isolated_vault.cfg._get_secret("MOSS_API_KEY") == FAKE_KEY
    assert isolated_vault.cfg.get("MOSS_API_KEY") == FAKE_KEY

    vault_file = isolated_vault.data_dir / ".env.encrypted"
    assert vault_file.is_file()
    assert FAKE_KEY.encode() not in vault_file.read_bytes()
    assert FAKE_KEY.encode() not in isolated_vault.key_file.read_bytes()

    # 全新 EncryptedConfig（空内存缓存）直接从密文读回
    from core.secure_storage import EncryptedConfig
    fresh_ec = EncryptedConfig()
    assert fresh_ec.get_api_key("moss") == FAKE_KEY

    # 真正起一个全新 Python 子进程验证跨进程持久化
    code = (
        "from core.config import config; "
        f"v = config._get_secret('MOSS_API_KEY'); "
        "print('MATCH' if v == 'unit-test-moss-key-123' else 'MISSING:' + str(bool(v)))"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code],
        cwd=REPO_ROOT,
        env={**os.environ, "PYTHONPATH": REPO_ROOT},
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip().endswith("MATCH")
    assert FAKE_KEY not in proc.stdout and FAKE_KEY not in proc.stderr

    assert settings_ops.delete_key("moss") is True
    assert settings_ops.key_status()["moss"] is False
    assert settings_ops.delete_key("moss") is True  # 幂等
    assert isolated_vault.cfg._get_secret("MOSS_API_KEY") is None

    proc2 = subprocess.run(
        [sys.executable, "-c", code],
        cwd=REPO_ROOT,
        env={**os.environ, "PYTHONPATH": REPO_ROOT},
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert proc2.returncode == 0, proc2.stderr
    assert proc2.stdout.strip().endswith("MISSING:False")


def test_moss_provider_token_reads_env_then_vault(isolated_vault, monkeypatch):
    p = moss.MossProvider()
    assert p._token() == ""
    assert p.is_available() is False

    settings_ops.save_key("moss", FAKE_KEY)
    p2 = moss.MossProvider()
    assert p2._token() == FAKE_KEY
    assert p2.is_available() is True

    monkeypatch.setenv("MOSS_API_KEY", FAKE_KEY_2)
    assert p2._token() == FAKE_KEY_2
    assert moss.resolve_token() == FAKE_KEY_2
    assert moss.resolve_token("  unit-test-explicit-789  ") == "unit-test-explicit-789"


# ---------------------------------------------------------------------------
# 2. resolve_endpoint / resolve_model / body_for
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("raw", [None, "", "   ", moss.ENDPOINT])
def test_resolve_endpoint_default(raw, public_dns_only):
    assert moss.resolve_endpoint(raw) == moss.ENDPOINT


def test_resolve_endpoint_normalization_and_real_checked_url(public_dns_only):
    assert moss.resolve_endpoint("https://api.moss.cn") == moss.ENDPOINT
    assert moss.resolve_endpoint("https://api.moss.cn/") == moss.ENDPOINT
    assert moss.resolve_endpoint("https://api.moss.cn/v1/images/generations/") == moss.ENDPOINT
    assert (
        moss.resolve_endpoint("https://gateway.example.com/custom")
        == "https://gateway.example.com/custom/v1/images/generations"
    )
    assert (
        moss.resolve_endpoint("https://gateway.example.com/custom/images/generations")
        == "https://gateway.example.com/custom/images/generations"
    )
    # 回环 http 允许，且真实 CheckedURL.parse（不经 mock）也能通过
    assert moss.resolve_endpoint("http://127.0.0.1:18080") == "http://127.0.0.1:18080/v1/images/generations"
    assert moss.resolve_endpoint("http://localhost:18080") == "http://localhost:18080/v1/images/generations"


@pytest.mark.parametrize("bad", [
    "http://evil.example.com",
    "http://93.184.216.34",
    "https://user:pass@api.moss.cn",
    "https://user@api.moss.cn",
    "https://api.moss.cn\\evil",
    "https://api.moss.cn /v1",
    "https://api.moss.cn/a\tb",
    "ftp://api.moss.cn",
    "file:///etc/passwd",
    "https://10.1.2.3/v1/images/generations",
    "https://169.254.169.254",
    "not-a-url",
    12345,
])
def test_resolve_endpoint_rejects_unsafe(bad, public_dns_only):
    with pytest.raises(ArtError):
        moss.resolve_endpoint(bad)


def test_resolve_model_rules():
    assert moss.resolve_model(None) == moss.MODEL
    assert moss.resolve_model("") == moss.MODEL
    assert moss.resolve_model("  custom-sft-v2  ") == "custom-sft-v2"
    for bad in ("   ", "a\nb", "a b", "a\tb", "x" * 121, "\x00bad", 123):
        with pytest.raises(ArtError):
            moss.resolve_model(bad)


def test_body_for_custom_model_and_endpoint(tmp_path, public_dns_only):
    base = moss.body_for(_request(tmp_path), 224)
    assert base["model"] == moss.MODEL

    custom = moss.body_for(
        _request(tmp_path, model="  moss-custom-2  ", endpoint="http://127.0.0.1:18080"),
        224,
    )
    assert custom["model"] == "moss-custom-2"
    assert "endpoint" not in custom  # endpoint 是传输目标，不进 POST JSON

    # 显式传入完整 endpoint 字符串也合法
    full = moss.body_for(_request(tmp_path, endpoint=moss.ENDPOINT), 224)
    assert full == base


def test_generate_posts_to_custom_endpoint_and_recovers_custom_model(tmp_path, monkeypatch, public_dns_only):
    seen = {}

    def fake_post(payload, token, endpoint=None):
        seen["payload"] = payload
        seen["token"] = token
        seen["endpoint"] = endpoint
        return {
            "data": [{"url": "https://media.example.invalid/custom.png"}],
            "usage": {"output_width": 768, "output_height": 1280, "generated_images": 1},
        }

    monkeypatch.setattr(moss, "_post", fake_post)
    monkeypatch.setattr(moss, "_local_link", lambda value, **kw: value[::-1])
    monkeypatch.setattr(
        moss, "_download",
        lambda url, size: Image.new("RGBA", size, "blue") if not seen.get("fail_dl") else (_ for _ in ()).throw(TimeoutError("x")),
    )

    req = _request(tmp_path, model="other", endpoint="http://127.0.0.1:18080")
    # 第一次下载失败 -> 进入 retry_download，验证自定义 model 的 Ticket.recover 能恢复
    seen["fail_dl"] = True
    with pytest.raises(ArtError, match="仅重试下载"):
        moss.generate(req, 224, lambda *_: None)
    assert seen["endpoint"] == "http://127.0.0.1:18080/v1/images/generations"
    assert seen["payload"]["model"] == "other"
    assert seen["token"] == "UNIT-TEST-ONLY"

    receipt_path = next(tmp_path.rglob("*.json"))
    saved = json.loads(receipt_path.read_text("utf8"))
    assert saved["model"] == "other"
    assert FAKE_KEY not in receipt_path.read_text("utf8")

    monkeypatch.setattr(moss, "_post", lambda *_a, **_k: pytest.fail("download_only must not regenerate"))
    monkeypatch.setattr(moss, "_download", lambda url, size: Image.new("RGBA", size, "blue"))
    dl_req = {"engine": "moss_download", "download_only": True,
              "request_tag": req["request_tag"], "art_root": str(tmp_path)}
    _, meta = moss.download_only(dl_req, lambda *_: None)
    assert meta["model"] == "other"


def test_custom_endpoint_transport_errors_never_leak_token_or_body(tmp_path, monkeypatch):
    endpoint_base = "http://127.0.0.1:18080"
    expected_url = "http://127.0.0.1:18080/v1/images/generations"
    seen_urls = []

    for status in (401, 403):
        def fake_post(session, url, **kw):
            seen_urls.append(url)
            assert kw["allow_redirects"] is False and session.trust_env is False
            assert kw["headers"]["Authorization"] == f"Bearer {FAKE_KEY}"
            resp = requests.Response()
            resp.status_code = status
            resp._content_consumed = True
            resp._content = f"upstream secret body {FAKE_KEY}".encode()
            return resp

        monkeypatch.setattr(requests.Session, "post", fake_post)
        with pytest.raises(ArtError) as exc:
            moss._post({"model": "other"}, FAKE_KEY, endpoint=endpoint_base)
        assert str(status) in str(exc.value)
        assert FAKE_KEY not in str(exc.value) and "upstream secret body" not in str(exc.value)

    assert seen_urls == [expected_url, expected_url]


# ---------------------------------------------------------------------------
# 3. probe：默认免费本地检查，confirm_paid=True 才付费出图
# ---------------------------------------------------------------------------

def test_registry_moss_probe_note_describes_free_default():
    spec = registry.spec_for("moss")
    assert spec is not None
    assert spec.probe_size == (512, 512)
    assert "默认仅做本地配置检查" in spec.probe_note
    assert "不消耗积分" in spec.probe_note
    assert "4 积分" in spec.probe_note


def test_probe_moss_free_check_with_and_without_key_never_touches_network(isolated_vault, monkeypatch):
    calls = _forbid_network(monkeypatch)
    out_dir = str(isolated_vault.tmp / "probes")
    os.makedirs(out_dir, exist_ok=True)

    missing = probe("moss", out_dir, confirm_paid=False)
    assert missing["ok"] is False
    assert missing["paid"] is False
    assert missing["charged_credits"] == 0
    assert "MOSS" in missing["message"] and ("未配置" in missing["message"] or "密钥" in missing["message"])

    # 旧两参调用默认也是免费检查（confirm_paid 缺省 False）
    missing_legacy = probe("moss", out_dir)
    assert missing_legacy["paid"] is False and missing_legacy["charged_credits"] == 0

    settings_ops.save_key("moss", FAKE_KEY)
    ok = probe("moss", out_dir, confirm_paid=False)
    assert ok["ok"] is True, ok
    assert ok["provider"] == "moss"
    assert ok["paid"] is False
    assert ok["charged_credits"] == 0
    assert "未发起真实生图" in ok["message"] and "未消耗积分" in ok["message"]
    assert ok["probe_note"] == registry.spec_for("moss").probe_note
    assert "image_path" not in ok
    assert FAKE_KEY not in json.dumps(ok, ensure_ascii=False)
    assert calls == []

    # settings.json 里的非法 endpoint 也要被本地拦下，且绝不联网
    settings_path = Path(os.environ["LIVE2D_SETTINGS_FILE"])
    settings_path.write_text(json.dumps({
        "providers": {"moss": {"base_url": "https://user:pass@api.moss.cn", "model": "moss-image-sft-1.0"}}
    }), encoding="utf-8")
    bad_cfg = probe("moss", out_dir, confirm_paid=False)
    assert bad_cfg["ok"] is False and bad_cfg["charged_credits"] == 0 and bad_cfg["paid"] is False
    assert FAKE_KEY not in json.dumps(bad_cfg, ensure_ascii=False)
    assert calls == []


def test_probe_moss_paid_requires_confirm_and_passes_custom_options(isolated_vault, monkeypatch, public_dns_only):
    settings_ops.save_key("moss", FAKE_KEY)
    out_dir = str(isolated_vault.tmp / "probes_paid")
    os.makedirs(out_dir, exist_ok=True)

    posted = []

    def fake_post(payload, token, endpoint=None):
        posted.append((payload, token, endpoint))
        w_s, h_s = payload["size"].split("x")
        return {
            "data": [{"url": "https://media.example.invalid/paid-probe.png"}],
            "usage": {"output_width": int(w_s), "output_height": int(h_s), "generated_images": 1},
        }

    monkeypatch.setattr(moss, "_post", fake_post)
    monkeypatch.setattr(moss, "_download", lambda url, size: Image.new("RGBA", size, "green"))

    # 不传 confirm_paid（默认 False）：即使 mock 了 _post，也绝不调用
    res_free = probe("moss", out_dir)
    assert res_free["ok"] is True and res_free["paid"] is False and res_free["charged_credits"] == 0
    assert posted == []

    res_paid = probe(
        "moss", out_dir, confirm_paid=True,
        base_url="http://127.0.0.1:18080", model="custom-probe-model",
    )
    assert res_paid["ok"] is True, res_paid
    assert res_paid["paid"] is True
    assert res_paid["charged_credits"] == 4
    assert res_paid["model"] == "custom-probe-model"
    assert Path(res_paid["image_path"]).is_file()
    assert len(posted) == 1
    payload, token, endpoint = posted[0]
    assert token == FAKE_KEY
    assert payload["model"] == "custom-probe-model"
    assert payload["size"] == "512x512"
    assert endpoint == "http://127.0.0.1:18080/v1/images/generations"
    assert FAKE_KEY not in json.dumps(res_paid, ensure_ascii=False)


def test_probe_moss_paid_failure_is_sanitized(isolated_vault, monkeypatch):
    settings_ops.save_key("moss", FAKE_KEY)
    out_dir = str(isolated_vault.tmp / "probes_fail")

    def fail_post(payload, token, endpoint=None):
        from core.image_gen.base import GenerationError
        raise GenerationError(f"401 unauthorized: {token} upstream raw body", provider="moss", code="http_401")

    monkeypatch.setattr(moss, "_post", fail_post)
    # MossProvider.generate 内部调用模块级 generate -> _post；确保异常不外抛为 500
    res = probe("moss", out_dir, confirm_paid=True)
    assert res["ok"] is False
    assert res["paid"] is True
    assert FAKE_KEY not in json.dumps(res, ensure_ascii=False)
    assert "upstream raw body" not in json.dumps(res, ensure_ascii=False)


def test_moss_provider_generate_resolves_kwargs_and_settings(isolated_vault, monkeypatch):
    settings_ops.save_key("moss", FAKE_KEY)
    settings_path = Path(os.environ["LIVE2D_SETTINGS_FILE"])
    settings_path.write_text(json.dumps({
        "providers": {"moss": {"base_url": "http://127.0.0.1:18080", "model": "settings-model"}}
    }), encoding="utf-8")

    captured = []

    def fake_generate(data, seed, publish):
        payload = moss.body_for(data, seed)
        captured.append((payload, data.get("token"), data.get("endpoint")))
        img = Image.new("RGBA", (data["width"], data["height"]), "blue")
        return img, {"estimated_credits": data["approved_credits"], "model": payload["model"]}

    monkeypatch.setattr(moss, "generate", fake_generate)
    p = moss.MossProvider()

    out1 = isolated_vault.tmp / "out1.png"
    r1 = p.generate("a girl", str(out1), width=512, height=512, send_prompt=True)
    assert r1.success and Path(r1.image_path).is_file()
    assert r1.model == "settings-model"
    assert captured[-1][0]["model"] == "settings-model"
    assert captured[-1][1] == FAKE_KEY
    assert captured[-1][2] == "http://127.0.0.1:18080/v1/images/generations"

    out2 = isolated_vault.tmp / "out2.png"
    r2 = p.generate("a girl", str(out2), width=512, height=512, send_prompt=True,
                    base_url="http://127.0.0.1:19000", model="kw-model")
    assert r2.model == "kw-model"
    assert captured[-1][0]["model"] == "kw-model"
    assert captured[-1][2] == "http://127.0.0.1:19000/v1/images/generations"

    # 非云端默认时也不应把无效配置写进 payload；坏 model 报 GenerationError
    with pytest.raises(Exception):
        p.generate("a girl", str(isolated_vault.tmp / "out3.png"), width=512, height=512,
                   send_prompt=True, model="bad\nmodel")
