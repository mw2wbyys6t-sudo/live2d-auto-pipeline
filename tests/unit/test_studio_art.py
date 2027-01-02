"""Exercise the native worker via its real stdin/stdout and loopback endpoints."""
import base64
import io
import json
import os
from pathlib import Path
import subprocess
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread
import pytest
from PIL import Image

from core.image_gen import studio_art as worker


@pytest.fixture
def server():
    seen = []
    output = io.BytesIO()
    Image.new("RGBA", (257, 320), (30, 98, 75, 100)).save(output, format="PNG")
    encoded = base64.b64encode(output.getvalue()).decode()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen.append((self.path, self.headers.get("Authorization"), body))
            if self.path == "/v1/images/generations":
                data = {"data":[{"b64_json":encoded}]}
            elif self.path == "/invalid/images/generations":
                data = {"data":[{"b64_json":"dGVzdA=="}]}
            elif self.path == "/fallback/images/generations":
                data = {"data":[{"b64_json":encoded}], "fallback":True}
            elif self.path == "/sdapi/v1/txt2img":
                data = {"images":[encoded]}
            else:
                self.send_response(307)
                self.send_header("Location", "/v1/images/generations")
                self.end_headers()
                return
            content = json.dumps(data).encode()
            self.send_response(200)
            self.send_header("Content-Length",str(len(content)))
            self.end_headers()
            self.wfile.write(content)

    with HTTPServer(("127.0.0.1", 0), Handler) as httpd:
        thread=Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{httpd.server_port}", seen
        finally:
            httpd.shutdown()
            thread.join()


def run_cli(tmp_path, **fields):
    spec = dict(prompt="蓝发，白衬衣", negative_prompt="words", seed=23, width=512, height=768,
                token="SENSITIVE-TEST", model="fixture-model", send_prompt=True, engine="api")
    spec.update(fields)
    target = tmp_path/"test.png"
    proc = subprocess.run([sys.executable, "-B", "-X", "utf8", worker.__file__, str(target)],
                          input=json.dumps(spec).encode(),capture_output=True,timeout=50,
                          env={**os.environ,"LIVE2D_DATA_DIR":str(tmp_path/"data")})
    assert b"SENSITIVE-TEST" not in proc.stdout+proc.stderr
    info=json.loads(proc.stdout)
    assert info["ok"] == (proc.returncode==0)
    assert target.exists()==info["ok"]
    return info,target


@pytest.mark.parametrize("engine",["api","local"])
def test_service_request_and_png_roundtrip(server,tmp_path,engine):
    base,seen=server
    info,png=run_cli(tmp_path,engine=engine,endpoint=base+("/v1" if engine=="api" else ""))
    assert info["ok"] and info["width"] == 257 and info["height"] == 320
    with Image.open(png) as img:
        assert img.getpixel((42,70))==(30,98,75,100)
    assert len(seen)==1
    path,auth,body=seen[0]
    assert "蓝发" in body["prompt"]
    if engine=="api":
        assert path=="/v1/images/generations" and auth=="Bearer SENSITIVE-TEST"
        assert body["model"]=="fixture-model" and body["size"]=="512x768"
        assert info["seed"] is None
    else:
        assert path=="/sdapi/v1/txt2img" and auth is None and info["seed"]==23
        assert body["override_settings"]=={"sd_model_checkpoint":"fixture-model"}


@pytest.mark.parametrize("action",["redirect","invalid","fallback","refuse"])
def test_denies_redirect_garbage_placeholder_and_unapproved_send(server,tmp_path,action):
    base,seen=server
    info,_=run_cli(tmp_path,endpoint=base+"/"+action,send_prompt=action!="refuse")
    assert not info["ok"]
    assert len(seen)==(0 if action=="refuse" else 1)


@pytest.mark.parametrize("engine,endpoint",[
    ("local","https://example.org"),("api","http://example.org"),
    ("api","https://name:token@example.org"),("api","https://example.org?key=1"),
])
def test_invalid_endpoint_fails_before_network(engine,endpoint):
    with pytest.raises(worker.ArtError):
        worker._endpoint(endpoint,engine=="local")


def test_builtin_requires_safe_verdict(monkeypatch,tmp_path):
    import contextlib
    from types import SimpleNamespace
    class FakeTorch:
        inference_mode=staticmethod(contextlib.nullcontext)
        class Generator:
            def __init__(self,device):
                pass
            def manual_seed(self,seed):
                return seed
    def pipeline(**kw):
        assert kw["mask_image"].getextrema()==(255,255)
        return SimpleNamespace(nsfw_content_detected=[None],images=[Image.new("RGB",(128,128))])
    monkeypatch.setattr(worker,"_pipeline",lambda:((pipeline,"cpu",FakeTorch),False))
    monkeypatch.setattr(worker.os,"environ",dict(os.environ))
    with pytest.raises(worker.ArtError,match="安全检查"):
        worker.render({"engine":"builtin","prompt":"forest ranger","width":128,"height":128},
                      tmp_path/"bad.png")
    assert not (tmp_path/"bad.png").exists()


def test_mapped_cpu_math_is_scoped_and_preserves_weights():
    torch = pytest.importorskip("torch")
    if not hasattr(torch.overrides, "TorchFunctionMode"):
        pytest.skip("optional CPU runtime lacks per-thread dispatch")
    with torch.inference_mode(), torch.random.fork_rng(devices=[]):
        torch.manual_seed(145)
        for shape, op in (
            ((1, 16, 8, 12), torch.nn.Conv2d(16, 32, 3, padding=1).half()),
            ((1, 40, 32), torch.nn.Linear(32, 64).half()),
            ((1, 3, 8, 32), lambda t: torch.nn.functional.scaled_dot_product_attention(t, t, t)),
            ((1, 16, 16), lambda t: torch.bmm(t, t)),
        ):
            inputs = torch.randn(*shape).half()
            before = inputs.clone()
            original = op(inputs)
            with worker._mapped_cpu_math(torch):
                result = op(inputs)
                assert torch.bmm(torch.eye(3)[None], torch.eye(3)[None]).dtype == torch.float32
            torch.testing.assert_close(result, original, atol=0.01, rtol=0.01)
            assert result.dtype == torch.float16
            assert inputs.equal(before)
            assert op(inputs).equal(original)
