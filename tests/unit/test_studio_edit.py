"""Regression tests for masked I/O, request privacy and progress events in Studio."""
import base64
import io
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread
from email import policy
from email.parser import BytesParser

import numpy as np
from PIL import Image
import pytest

from core.image_gen import studio_art as worker
from core.image_gen.studio_edit import Edit, ArtError, png_bytes


@pytest.fixture
def source(tmp_path):
    ref=tmp_path/"source.png"
    source=Image.new("RGBA",(242,376),(20,30,50,240))
    source.paste((100,110,130,190),(36,60,190,290))
    source.save(ref)
    return dict(reference=str(ref),mode="patch",rect=[.3,.42,.6,.65],engine="local",seed=42,
                width=320,height=480,steps=12,strength=.66,guidance=6.25,prompt="blue jacket")

@pytest.fixture
def server():
    calls=[]
    png=png_bytes(Image.new("RGBA",(320,480),(150,90,240,255)))
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):
            pass
        def do_POST(self):
            body=self.rfile.read(int(self.headers["Content-Length"]))
            content=self.headers["Content-Type"]
            if content.startswith("multipart"):
                message=BytesParser(policy=policy.default).parsebytes(
                    ("Content-Type: "+content+"\r\n\r\n").encode()+body)
                fields={p.get_param("name",header="content-disposition"):p.get_payload(decode=True)
                        for p in message.iter_parts()}
            else:
                fields=json.loads(body)
            calls.append((self.path,fields))
            encoded=base64.b64encode(png).decode()
            answer=json.dumps({"images":[encoded],"data":[{"b64_json":encoded}]}).encode()
            self.send_response(200)
            self.send_header("Content-Length",str(len(answer)))
            self.end_headers()
            self.wfile.write(answer)
    with HTTPServer(("127.0.0.1",0),Handler) as srv:
        thread=Thread(target=srv.serve_forever,daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{srv.server_port}",calls
        finally:
            srv.shutdown()
            thread.join()

@pytest.mark.parametrize("engine",["api","local"])
def test_edit_protocol_and_exact_untouched_pixels(tmp_path,source,server,engine):
    endpoint,calls=server
    path=tmp_path/"result.png"
    events=tmp_path/"progress.jsonl"
    source.update(engine=engine,send_image=True,send_prompt=True,model="fixture",
                  endpoint=endpoint+("/v1/images/generations" if engine=="api" else "/sdapi/v1/txt2img"))
    info=worker.render(source,path,events)
    assert info["ok"] and info["width"]==242 and info["height"]==376
    assert len(calls)==1
    url,body=calls[0]
    if engine=="api":
        assert url=="/v1/images/edits"
        assert Image.open(io.BytesIO(body["image"])).size==(320,480)
        mask=np.asarray(Image.open(io.BytesIO(body["mask"])))[:,:,3]
        assert set(np.unique(mask))=={0,255}
        assert mask[240,160]==0 and mask[0,0]==255
    else:
        assert url=="/sdapi/v1/img2img"
        assert body["cfg_scale"]==6.25 and body["steps"]==12 and body["denoising_strength"]==.66
        assert "reference" not in body and "token" not in body
        mask=np.asarray(Image.open(io.BytesIO(base64.b64decode(body["mask"]))))
        assert mask[240,160]==255 and mask[0,0]==0
    before=np.asarray(Image.open(source["reference"]))
    result=np.asarray(Image.open(path))
    selected=np.asarray(Edit.prepare(source,(320,480)).selection)>0
    assert np.array_equal(before[~selected],result[~selected])
    assert not np.array_equal(before[selected],result[selected])
    stages=[json.loads(r)["stage"] for r in events.read_text().splitlines()]
    assert stages==["reference","wait","composite","save"]

def test_remote_image_needs_consent_separate_from_prompt(server,source,tmp_path):
    endpoint,calls=server
    source.update(engine="api",send_prompt=True,endpoint=endpoint)
    with pytest.raises(ArtError,match="确认发送本次图片"):
        worker.render(source,tmp_path/"bad.png")
    assert calls==[]

@pytest.mark.parametrize("override",[
    {"rect":[0,0,0,0]}, {"rect":[.5,.2,.1,.9]}, {"rect":[-1,0,1,1]},
    {"strength":1., "mode":"reference"}, {"mode":"new"}, {"steps":0},
    {"guidance":100}, {"mode":"patch","reference":None},
])
def test_invalid_requests_stop_before_network(server,source,tmp_path,override):
    endpoint,calls=server
    source.update(override,endpoint=endpoint)
    with pytest.raises(ArtError):
        worker.render(source,tmp_path/"bad.png")
    assert calls==[]

def test_layer_mask_replaces_rect_and_preserves_unselected_rgba(source,tmp_path):
    mask=Image.new("L",(242,376))
    mask.paste(255,(14,27,180,96))
    mask.paste(0,(60,40,90,80))
    mask.save(tmp_path/"mask.png")
    source.update(mask=str(tmp_path/"mask.png"))
    edit=Edit.prepare(source,(320,480))
    out=edit.finish(Image.new("RGB",(320,480),"white"))
    assert np.array_equal(np.asarray(out)[np.asarray(mask)==0],np.asarray(edit.original)[np.asarray(mask)==0])
    with pytest.raises(ArtError,match="尺寸"):
        edit.finish(Image.new("RGBA",(321,480)))

def test_empty_mask_never_causes_full_redraw(source,tmp_path):
    mask=Image.new("L",(242,376))
    mask.save(tmp_path/"empty.png")
    source.update(mask=str(tmp_path/"empty.png"))
    with pytest.raises(ArtError,match="为空"):
        Edit.prepare(source,(320,480))

def test_safety_failure_does_not_write_composite(tmp_path,source,monkeypatch):
    import contextlib
    from types import SimpleNamespace
    class Runtime:
        inference_mode=staticmethod(contextlib.nullcontext)
        class Generator:
            def __init__(self,device):
                pass
            def manual_seed(self,seed):
                return seed
    class Pipeline:
        text_encoder=SimpleNamespace(dtype="float32")
        num_timesteps=2
        def __call__(self,**kw):
            for n in range(2):
                kw["callback_on_step_end"](self,n,n,{})
            return SimpleNamespace(nsfw_content_detected=[False],images=[Image.new("RGB",(320,480))])
        def run_safety_checker(self,*args):
            return None,[True]
    monkeypatch.setattr(worker,"_pipeline",lambda:((Pipeline(),"cpu",Runtime),False))
    monkeypatch.setattr(worker.os,"environ",dict(worker.os.environ))
    source.update(engine="builtin")
    with pytest.raises(ArtError,match="安全检查"):
        worker.render(source,tmp_path/"bad.png",tmp_path/"steps")
    assert not (tmp_path/"bad.png").exists()
    progress=[json.loads(x) for x in (tmp_path/"steps").read_text().splitlines()]
    assert [s["step"] for s in progress if s["stage"]=="step"]==[1,2]


def test_preview_frequency_bound():
    for total in range(1, 51):
        steps = worker._preview_steps(total)
        assert len(steps) <= 2
        assert len(steps) == len(set(steps))
        assert all(0 < k < total for k in steps)
    assert worker._preview_steps(3) == ()
    assert worker._preview_steps(8) == (5,)
    assert worker._preview_steps(4) == (3,)
    assert worker._preview_steps(14) == (7,11)


@pytest.mark.parametrize("verdict", [None, [None], [True], [False]])
def test_preview_is_checked_and_thumbnail_uses_a_copy(verdict):
    torch = pytest.importorskip("torch")
    from types import SimpleNamespace as NS
    # DPM++ history is private mutable scheduler state. Preview must not change it.
    history = torch.ones(1,4,96,64)
    noisy = torch.zeros_like(history)
    processed = []
    def decode(latents, return_dict):
        assert not return_dict and latents.shape == (1,4,48,32)
        assert latents.mean() == 2
        return (torch.zeros(1,3,384,256),)
    def postprocess(value, output_type):
        processed.append(output_type)
        return [Image.new("RGB",(256,384),"navy")]
    pipe = NS(scheduler=NS(model_outputs=[history],config=NS(algorithm_type="dpmsolver++")),
              vae=NS(dtype=torch.float32,config=NS(scaling_factor=.5),decode=decode),
              run_safety_checker=lambda x,*args:(x,verdict),text_encoder=NS(dtype=torch.float32),
              image_processor=NS(postprocess=postprocess))
    if verdict != [False]:
        with pytest.raises(ArtError):
            worker._preview_frame(pipe, {"latents": noisy}, torch, "cpu")
        assert not processed
    else:
        png=worker._preview_frame(pipe, {"latents": noisy}, torch, "cpu")
        with Image.open(io.BytesIO(base64.b64decode(png))) as im:
            assert im.size==(85,128)
        assert processed==["pil"]
    assert noisy.sum()==0 and history.mean()==1


@pytest.mark.parametrize("requested,offload,verdict,reason", [
    (False,False,"checked",None),
    (True,True,"checked","offload"),
    (True,False,"check","check"),
    (True,False,"broken","unavailable"),
    (True,False,"checked",None),
])
def test_only_approved_preview_enters_progress_and_final_check_is_independent(
        tmp_path, monkeypatch, requested, offload, verdict, reason):
    import contextlib
    from types import SimpleNamespace as NS
    calls = []
    torch = NS(inference_mode=contextlib.nullcontext,
               Generator=lambda device: NS(manual_seed=lambda seed:seed))
    class Pipeline:
        num_timesteps=4
        _pygmalion_memory_mode="model_cpu_offload" if offload else "cpu"
        def __call__(self, **kw):
            for n in range(self.num_timesteps):
                values={"latents":n}
                assert kw["callback_on_step_end"](self,n,100-n,values) is values
            return NS(nsfw_content_detected=[True], images=[Image.new("RGB",(128,128))])
    def frame(pipe, values, torch, device):
        calls.append(values["latents"])
        if verdict=="check":
            raise ArtError("not approved")
        if verdict=="broken":
            raise RuntimeError("private diagnostic")
        return "checked"
    monkeypatch.setattr(worker,"_pipeline",lambda:((Pipeline(),"cpu",torch),False))
    monkeypatch.setattr(worker,"_preview_frame",frame)
    monkeypatch.setattr(worker.os,"environ",dict(worker.os.environ))
    data=dict(engine="builtin",prompt="grass field",width=128,height=128,preview=requested)
    with pytest.raises(ArtError,match="安全检查"):
        worker.render(data,tmp_path/"final.png",tmp_path/"events")
    assert not (tmp_path/"final.png").exists()
    raw=(tmp_path/"events").read_text()
    assert "private diagnostic" not in raw
    events=[json.loads(line) for line in raw.splitlines()]
    assert calls==([2] if requested and not offload else [])
    assert [e["reason"] for e in events if e["stage"]=="preview_off"]==([reason] if reason else [])
    previews=[e for e in events if "png" in e]
    assert len(previews)==int(requested and not offload and verdict=="checked")
    if previews:
        assert previews[0]==dict(stage="preview",step=3,total=4,png="checked")
