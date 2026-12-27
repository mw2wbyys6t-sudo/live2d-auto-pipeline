import base64
import io
import json
from pathlib import Path
import numpy as np
import pytest
from PIL import Image

from . import prompted as p


def png(array):
    stream=io.BytesIO(); Image.fromarray(array).save(stream,"PNG")
    return "data:image/png;base64,"+base64.b64encode(stream.getvalue()).decode()


@pytest.mark.parametrize("points,box,crop", [
    ([],None,None),([{"x":float("nan"),"y":1,"label":1}],None,None),
    ([{"x":64,"y":1,"label":1}],None,None),([{"x":1,"y":1,"label":2}],None,None),
    ([{"x":1,"y":1,"label":True}],None,None),([{"x":1,"y":1,"label":0}],None,None),
    ([],[0,0,0,10],None),([],[0,0,65,10],None),
    ([{"x":1,"y":1,"label":1}],[0,0,30,30],[5,5,40,40]),
    ([{"x":1,"y":1,"label":1}],None,[10,10,30,30]),
    ([{"x":1,"y":1,"label":1}]*65,None,None),
])
def test_reject_bad_coordinates(points,box,crop):
    with pytest.raises(ValueError): p.validate_prompts(64,48,points,box,crop)


def test_coordinate_crop_is_explicit():
    points,box,crop=p.validate_prompts(80,60,[{"x":12.5,"y":15,"label":1}],[10,12,20,25],[8.2,9.1,24.5,27.2])
    assert crop==(8,9,25,28)
    assert points==[(12.5,15.,1)] and box==(10.,12.,20.,25.)


def test_preprocess_transparency_and_channels():
    rgba=np.zeros((8,12,4),np.uint8)
    result=p._preprocess(rgba)
    assert result.shape==(1,3,1024,1024)
    assert result.dtype==np.float32
    expected=(245/255-np.array([.485,.456,.406]))/np.array([.229,.224,.225])
    np.testing.assert_allclose(result[0,:,0,0],expected,rtol=1e-6)


def test_feature_cache_roundtrip_and_corruption(tmp_path):
    values=[np.zeros(shape,np.float32) for shape in p.FEATURE_SHAPES]
    path=tmp_path/("a"*64+".npz")
    p._write_cache(path,values)
    assert all(np.array_equal(a,b) for a,b in zip(values,p._read_cache(path)))
    path.write_bytes(b"partial")
    assert p._read_cache(path) is None
    p._write_cache(path,[np.zeros((1,),np.float32)]*3)
    assert p._read_cache(path) is None
    assert not list(tmp_path.glob("*.tmp"))


def test_cache_only_evicts_owned_files(tmp_path,monkeypatch):
    monkeypatch.setattr(p,"CACHE_LIMIT",1)
    user=tmp_path/"my-portrait.npz"; user.write_bytes(b"keep")
    old=tmp_path/("a"*64+".npz");old.write_bytes(b"old")
    current=tmp_path/("b"*64+".npz")
    p._write_cache(current,[np.zeros((1,),np.float32)]*3)
    assert not old.exists() and current.exists() and user.read_bytes()==b"keep"


class Decoder:
    def get_outputs(self):
        return [type("Output",(),{"name":name}) for name in ["iou_scores","pred_masks","object_score_logits"]]
    def run(self,_,inputs):
        self.inputs=inputs
        masks=np.full((1,1,3,256,256),10,np.float32)
        return [np.array([[[.2,.9,.5]]],np.float32),masks,np.ones((1,1,1),np.float32)]


def test_restores_original_canvas_and_clips_transparency(tmp_path,monkeypatch):
    decoder=Decoder()
    encoder=type("Encoder",(),{"run":lambda self,*args:[np.zeros(s,np.float32) for s in p.FEATURE_SHAPES]})()
    monkeypatch.setattr(p,"_sessions",lambda _: (encoder,decoder))
    monkeypatch.setattr(p,"_model_directory",lambda:tmp_path)
    monkeypatch.setattr(p,"data_root",lambda:tmp_path)
    image=np.full((60,80,4),255,np.uint8);image[20:25,30:35,3]=0
    args=dict(image=png(image),points=[{"x":25,"y":20,"label":1}],box=[20,15,50,35],crop=[10,10,60,50])
    result=p.segment(**args)
    assert [c["id"] for c in result["candidates"]]==[1,2,0]
    mask=p.decode(result["candidates"][0]["mask"],"L")>0
    assert mask.shape==(60,80) and mask.sum()==50*40-25
    assert not mask[:10].any() and not mask[20:25,30:35].any()
    np.testing.assert_allclose(decoder.inputs["input_points"],[[[[(25-10)/50*1024,(20-10)/40*1024]]]])
    assert not result["evidence"]["semantic_label_verified"]
    assert not result["performance"]["feature_cache_hit"]
    assert p.segment(**args)["performance"]["feature_cache_hit"]
