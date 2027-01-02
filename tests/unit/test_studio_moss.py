"""Offline contract tests. These fixtures do not exercise the paid service."""
import json
import os
import time

import pytest
from PIL import Image
from core.image_gen import moss, studio_art
from core.image_gen.studio_edit import ArtError


def request(root, **kw):
    return dict(dict(engine="moss", width=768, height=1280, seed=224, steps=25,
                     prompt="成年飞行员，青绿色夹克", token="UNIT-TEST-ONLY",
                     approved_credits=4, send_prompt=True,
                     art_root=str(root), request_tag="ab"*16), **kw)


def raw():
    return dict(data=[dict(url="https://media.example.invalid/a?private=shortlived")],
                usage=dict(output_width=768, output_height=1280, generated_images=1))


def test_contract_never_includes_credentials_or_client_fields(tmp_path):
    req = request(tmp_path, negative_prompt="crowd")
    assert moss.body_for(req, 224) == dict(
        model="moss-image-sft-1.0", prompt=req["prompt"], negative_prompt="crowd",
        size="768x1280", seed=224, num_inference_steps=25, guidance_scale=3,
        n=1, response_format="url", prompt_enhance=False)
    assert moss.quote(1024, 1024) == 4 and moss.quote(1024, 2048) == 6
    assert moss.body_for(request(tmp_path, guidance=0, steps=1), 2**53 - 1)["guidance_scale"] == 0


@pytest.mark.parametrize("override", [
    {"width": 767}, {"width": 1024}, {"height": 240}, {"height": 4096},
    {"seed": 2**53}, {"seed": True}, {"guidance": 11}, {"guidance": 1, "negative_prompt": "x"},
    {"steps": 101}, {"reference": "never-read.png"}, {"rect": [0, 0, 1, 1]},
    {"mode": "patch"}, {"inputs": []}, {"send_image": True}, {"send_prompt": False},
    {"approved_credits": 6}, {"prompt_enhance": True}, {"negative_prompt": "x"*4001},
    {"model": "bad\nmodel"}, {"model": "   "}, {"model": "m" * 121}, {"model": 123},
    {"endpoint": "http://evil.example.invalid"}, {"endpoint": "https://user:pass@api.moss.cn"},
    {"endpoint": "ftp://api.moss.cn"}, {"endpoint": "https://api.moss.cn/a b"}, {"n": 2},
    {"prompt": " "}, {"token": "line\nbreak"}, {"request_tag": "../another"},
])
def test_reject_before_network(tmp_path, override, monkeypatch):
    monkeypatch.setattr(moss, "_post", lambda *_: pytest.fail("unexpected request"))
    with pytest.raises(ArtError):
        studio_art.render(request(tmp_path, **override), tmp_path / "result.png")
    assert not list(tmp_path.rglob("*.json"))


def test_timeout_does_not_resubmit_or_echo_private_strings(tmp_path, monkeypatch):
    calls = []
    def timeout(payload, token, *args, **kwargs):
        calls.append(1)
        raise TimeoutError(token)
    monkeypatch.setattr(moss, "_post", timeout)
    for _ in range(2):
        with pytest.raises(ArtError) as exc:
            studio_art.render(request(tmp_path), tmp_path / "result.png")
        assert "UNIT-TEST-ONLY" not in str(exc.value)
    assert calls == [1]
    text = next(tmp_path.rglob("*.json")).read_text("utf8")
    assert "UNIT-TEST-ONLY" not in text and "prompt" not in text
    assert json.loads(text)["state"] == "verify_usage"


def test_paid_result_persisted_and_download_recovery_never_calls_post(tmp_path, monkeypatch):
    monkeypatch.setattr(moss, "_post", lambda *_: raw())
    monkeypatch.setattr(moss, "_local_link", lambda value, **kw: value[::-1])
    def interrupted(*_):
        raise TimeoutError("private")
    monkeypatch.setattr(moss, "_download", interrupted)
    with pytest.raises(ArtError, match="仅重试下载"):
        studio_art.render(request(tmp_path), tmp_path / "first.png")
    receipt = next(tmp_path.rglob("*.json"))
    assert b"shortlived" not in receipt.read_bytes()
    assert json.loads(receipt.read_bytes())["state"] == "retry_download"
    monkeypatch.setattr(moss, "_post", lambda *_: pytest.fail("duplicate charge"))
    monkeypatch.setattr(moss, "_download", lambda url, size: Image.new("RGBA", size, "blue"))
    tag = "ab"*16
    req = dict(engine="moss_download", download_only=True, request_tag=tag, art_root=str(tmp_path))
    info = studio_art.render(req, tmp_path / "copy.png")
    assert info["estimated_credits"] == 4 and info["seed"] == 224
    assert info["engine"] == "moss" and info["model"] == moss.MODEL
    assert json.loads(receipt.read_bytes())["state"] == "ready"
    assert not list(tmp_path.rglob("*.bin"))
    assert (tmp_path / f"{tag}.png").read_bytes() == (tmp_path / "copy.png").read_bytes()
    with pytest.raises(ArtError):
        studio_art.render(req, tmp_path / "repeat.png")


@pytest.mark.skipif(os.name != "nt", reason="Windows DPAPI")
def test_protect_result_for_this_windows_user():
    sample = b"https://images.example.invalid/content?expires=" + str(time.time()).encode()
    encoded = moss._local_link(sample)
    assert sample not in encoded and encoded != moss._local_link(sample)
    assert moss._local_link(encoded, unlock=True) == sample


@pytest.mark.parametrize("status", [401, 402, 403, 429, 503, 504, 302, 202])
def test_transport_errors_are_redacted_and_redirects_off(tmp_path, status, monkeypatch):
    import requests
    from core.image_gen.base import CheckedURL
    from types import SimpleNamespace
    monkeypatch.setattr(CheckedURL, "parse", lambda *a: SimpleNamespace(
        host="api.moss.cn", url=moss.ENDPOINT, addr_infos=[]))
    calls = []
    def post(session, url, **kw):
        calls.append(url)
        assert kw["allow_redirects"] is False and session.trust_env is False
        assert kw["headers"]["Authorization"] == "Bearer UNIT-TEST-ONLY"
        response = requests.Response()
        response.status_code = status
        response._content_consumed = True
        response._content = b"upstream private body"
        return response
    monkeypatch.setattr(requests.Session, "post", post)
    with pytest.raises(ArtError, match=str(status)) as exc:
        studio_art.render(request(tmp_path), tmp_path / "result.png")
    assert "upstream" not in str(exc.value) and "UNIT-TEST" not in str(exc.value)
    assert calls == [moss.ENDPOINT]


def test_only_validated_single_image_with_matching_usage():
    result = raw()
    assert moss._result(result, 768, 1280).startswith("https://")
    with pytest.raises(ArtError):
        moss._result(result, 768, 1296)
    for url in ("http://example.org", "https://bad:secret@example.org", "data:image/png;x"):
        result["data"][0]["url"] = url
        with pytest.raises(ArtError):
            moss._result(result, 768, 1280)
    result["data"].append({})
    with pytest.raises(ArtError):
        moss._result(result, 768, 1280)
