"""Small deterministic tests for Studio's opt-in inference and audit contracts."""
from __future__ import annotations

import hashlib
import json

import numpy as np
import pytest
from PIL import Image

from core.image_gen.studio_edit import Edit, ArtError
from core.segment_engine import figure_head, figure_fusion
from core.segment_engine.character_graph import classify_semantic_part, build_character_graph
from core.segment_engine.graph_review import write_review


def test_figure_guide_is_local_opt_in_only():
    size = 192, 288
    for d in ({}, {"engine":"api","figure_guide":True}, {"engine":"builtin","figure_guide":False}):
        assert Edit.prepare(d,size).mask.getextrema()==(255,255)
    opt={"engine":"builtin","figure_guide":True}
    edit=Edit.prepare(opt,size)
    mask=np.asarray(edit.mask)
    assert mask[0].max()==mask[-1].max()==mask[:,0].max()==0
    assert mask[144,96]==255 and 0.32<(mask>0).mean()<.68
    assert edit.original is None and edit.selection is None
    with pytest.raises(ArtError):
        Edit.prepare(dict(opt,reference="ignored.png"),size)


def test_no_foreground_and_exact_clipped_edges(monkeypatch):
    from core.image_gen import readiness
    monkeypatch.setattr(readiness,"_portrait", lambda *a:(None,{}))
    monkeypatch.setattr(figure_head,"locate",lambda *a:None)
    image=Image.new("RGBA",(96,154))
    assert [v["kind"] for v in readiness.inspect_art(image)["issues"]]==["empty"]
    image.paste((65,69,94,255),(23,0,78,145))
    a=readiness.inspect_art(image)
    assert "top" in a["foreground"]["clipped_edges"]
    assert a["face"]=="unverified" and "crop" in [v["kind"] for v in a["issues"]]
    assert readiness._rect((-10,5,60,110),100,100)==[0.,.05,.6,1.]
    assert readiness._rect((10,10,10,12),100,100) is None


def test_eyes_must_repeat_and_the_lip_must_exist():
    a=dict(x=110.,y=95.,chin=133.,d=48.)
    assert figure_head._agree(a,dict(a,x=109.,chin=132.))
    assert not figure_head._agree(a,dict(a,x=95.))
    assert not figure_head._agree(a,None)
    face=np.ones((160,170),bool)
    rgb=np.full((160,170,3),232,np.uint8)
    assert not figure_head._lip(rgb,face,80,65,50,115).any()
    rgb[94,80]=63
    assert not figure_head._lip(rgb,face,80,65,50,115).any()
    rgb[97,71:88]=143
    m=figure_head._lip(rgb,face,80,65,50,115)
    assert m.sum()==17 and m[97,72] and not m[94,80]


def test_crown_never_paints_exposed_edges_or_unrelated_clothes():
    shape=(140,145)
    ya,xa=np.ogrid[:shape[0],:shape[1]]
    root=(xa>15)&(xa<42)&(ya>24)&(ya<110)
    face=(xa>41)&(xa<109)&(ya>50)&(ya<124)
    front=(xa>35)&(xa<113)&(ya>8)&(ya<60)
    alpha=(face|front|root).astype("uint8")*255
    alpha[:22,:]=155
    p=dict(hair_back=root,face=face,hair_front=front)
    got=figure_fusion.crown_support(p,root,np.zeros(shape,bool),alpha,68,74)
    assert got.any() and not (got&~front).any() and not (got&(alpha<255)).any()
    assert not figure_fusion.crown_support(p,np.zeros(shape,bool),root,alpha,68,74).any()


def test_fusion_missing_weights_and_abstention_do_not_mutate(monkeypatch,tmp_path):
    monkeypatch.setenv("LIVE2D_MODELS_DIR",str(tmp_path))
    image=Image.new("RGBA",(192,352))
    image.paste((80,100,128,255),(38,20,157,321))
    parts={"face":np.asarray(image)[:,:,3]>0}
    out,meta=figure_fusion.fuse(image,parts,{})
    assert out is parts and meta["reason"]=="no_local_weights"
    (tmp_path/"anime-head.onnx").write_bytes(b"unavailable")
    monkeypatch.setattr(figure_fusion,"_learned",lambda x:({}, {}, None))
    monkeypatch.setattr(figure_head,"locate",lambda *a:None)
    out,meta=figure_fusion.fuse(image,parts,{})
    assert out is parts and meta["reason"]=="unconfirmed_landmarks"
    monkeypatch.setattr(figure_head,"locate",lambda *a:dict(x=71,y=99))
    monkeypatch.setattr(figure_fusion,"_compact",lambda *a:{})
    out,meta=figure_fusion.fuse(image,parts,{})
    assert out is parts and meta["reason"]=="partition_mismatch"


@pytest.mark.parametrize("key,cat,side",[
    ("arm_lower_R","arm_lower","right"), ("tear_left","eyelid","left"),
    ("ear_R","ear","right"), ("hair_side_L_inner","hair_side","left"),
    ("eyelash_lower_R","eyelid","right"), ("lip_lower","mouth","center")])
def test_substrings_are_not_body_sides(key,cat,side):
    p=classify_semantic_part(key)
    assert (p["category"],p["side"])==(cat,side)


def test_graph_verifies_completions_joins_axes_and_ignores_stale_ink(tmp_path):
    src=tmp_path/"edited"
    src.mkdir()
    under=Image.new("RGBA",(10,10))
    under.paste((40,50,160,255),(1,2,7,8))
    under.save(src/"hair_back.png")
    front=Image.new("RGBA",(10,10))
    front.paste((160,60,55,255),(4,4,9,9))
    front.save(src/"face.png")
    entries=[dict(name=k,file=k+".png") for k in ["hair_back","face"]]
    item=dict(rgba_checksum=hashlib.sha256(under.tobytes()).hexdigest(),pixel_count=36,
              pixel_evidence=dict(source_pixels=24,fill_pixels=12,derived_pixels=0,completion_method="test"))
    (src/"layer_provenance.json").write_text(json.dumps({"layers":{"hair_back":item}}))
    before={f.name:f.read_bytes() for f in src.iterdir()}
    bindings={"canvas":{"width":10,"height":10},
              "meshes":[dict(id="hair_back",vertices=[1,2,3,4,5,6],indices=[0,1,2],deformer="Swing")],
              "deformers":[dict(id="Swing",axes=[["ParamA",[-1,1]]])]}
    model=tmp_path/"model"
    (model/"motions").mkdir(parents=True)
    (model/"Self.bindings.json").write_text(json.dumps(bindings))
    (model/"motions/test.motion3.json").write_text(json.dumps({"Curves":[dict(Target="Parameter",Id="ParamA")]}))
    (model/"Self.physics3.json").write_text(json.dumps({"PhysicsSettings":[{"Id":"Lock","Output":[{"Destination":{"Target":"Parameter","Id":"ParamA"}}]}]}))
    report=dict(binding_audit=dict(available=True,chains={"hair_back":["Swing"]}),
                motion_review=dict(state="review",samples=[dict(frame=2,parts=["hair_back"])]))
    r=write_review(src,entries,tmp_path,"Self",report)
    assert r["provenance_verified"]==1 and r["connected"]==1
    g=json.loads((tmp_path/r["file"]).read_text(encoding="utf8"))
    assert g["overlaps"]==[dict(behind="hair_back",ahead="face",pixels=12)]
    p=g["parts"][0]
    assert p["provenance"]["amodal_px"]==12 and p["compiled"]["physics_outputs"]==["Lock"]
    assert p["compiled"]["motion_outputs"]==["test.motion3.json"]
    assert p["review_poses"][0]["frame"]==2
    assert g["landmark_sources"]["mouth"]=="estimate"
    assert {f.name:f.read_bytes() for f in src.iterdir()}==before
    under.putpixel((1,2),(7,7,7,255))
    under.save(src/"hair_back.png")
    fresh=build_character_graph((10,10),src,entries)
    assert not fresh["parts"][0]["provenance"]["verified"]


def test_missing_clip_incomplete_not_passing(tmp_path):
    from drivers.live2d_runtime.motion_review import _summary, _plan, run_check
    model=tmp_path/"actor.model3.json"
    model.write_text(json.dumps({"FileReferences":{"Motions":{}}}))
    assert not _plan(model) and run_check(tmp_path,model)["reason"]=="missing_clips"
    model.write_text(json.dumps({"FileReferences":{"Motions":{"dance":[{}]}}}))
    assert _plan(model)==("dance","dance")
    rows=[dict(clip=i,frame=0,group="dance",body=11,moved=True,edge=False,largest=0,outside=0) for i in (0,1)]
    book=dict(model=model.name,fps=60,viewport=[556,720],alpha=128,min_island=64,frames=2,
              clips=[["dance",1,"tag"]]*2,samples=[dict(row,index=i) for i,row in enumerate(rows)],rows=rows,
              maximum_outside=0,scale=.83,offset=[0,0],frames_with_islands=0,review_required=False)
    (tmp_path/"motion-check.json").write_text(json.dumps(book))
    for i in (0,1):
        Image.new("RGBA",(556,720)).save(tmp_path/f"pose-{i}.png")
    out=_summary(tmp_path,model,0,_plan(model))
    assert out["state"]=="review" and out["missing_clips"]==["wave"]
    with pytest.raises(ValueError):
        _summary(tmp_path,model,0)


def test_coat_support_stays_inside_opaque_overlap():
    from core.segment_engine.figure_contacts import support_for
    y, x = np.ogrid[:120, :110]
    body = (x >= 35) & (x < 76) & (y > 15) & (y < 92)
    sleeve = (x >= 22) & (x < 35) & (y > 20) & (y < 83)
    gold = (x < 16) & (y > 20) & (y < 40)
    parts = {"tucked_sleeve_R":sleeve | gold, "clothes_top":body}
    alpha = (body | sleeve | gold).astype("uint8")*255
    alpha[42:48, 24:35] = 230
    fill = support_for("clothes_top",body,parts,alpha)
    assert fill.sum()>160 and not (fill & ~sleeve).any()
    assert not (fill & (alpha<255)).any() and not (fill & body).any()
    assert not fill[:,22].any()
    assert not support_for("clothes_top",body,{"arm_R":sleeve},alpha).any()


def test_folded_hand_never_from_brass_buttons():
    from core.segment_engine.figure_contacts import folded_gesture
    y,x=np.ogrid[:180,:140]
    buttons = (abs(x-70)<5) & (y%17<5) & (y>60)
    head=dict(center=[70,35],distance=50,jaw=62)
    parts={"hands":buttons,"arms":buttons,"face":y+x<30,"clothes_top":~buttons}
    assert not folded_gesture(parts,np.zeros((180,140,3),np.uint8),head)


def test_side_seam_follows_footwear_not_shifted_head():
    from core.segment_engine.figure_contacts import divide_trousers
    y,x=np.ogrid[:220,:191]
    legs=(y>=75)&(x>=66)&(x<146)
    rgb=np.zeros(legs.shape+(3,),np.uint8)
    rgb[:,105:107]=252
    left,right,info=divide_trousers(legs,rgb,75,185,80)
    assert np.array_equal(left|right,legs) and not (left&right).any()
    assert abs(info["center"]-106)<1
    assert right[163,105] and left[163,106]
    assert not right[:,107:].any()
    assert divide_trousers(legs, np.zeros_like(rgb),75,185,80) is None


def test_white_matte_preserves_authored_alpha_and_no_colour_bleed():
    from core.segment_engine.scene_foreground import recover_matte_edges
    src=np.full((80,90,4),255,np.uint8)
    src[17:64,22:66,:3]=[28,35,40]
    src[17:64,21,:3]=[141,145,147]
    alpha=np.zeros((80,90),np.uint8)
    alpha[17:64,20:67]=255
    cut=Image.fromarray(src.copy())
    cut.putalpha(Image.fromarray(alpha))
    clean,stats=recover_matte_edges(Image.fromarray(src),cut)
    a=np.asarray(clean)
    assert stats["removed"]>=40 and a[40,20,3]==0
    assert 110<a[40,21,3]<145 and a[40,21,0]<50
    assert np.array_equal(a[35,50],src[35,50])
    src[0,1,3]=65
    assert recover_matte_edges(Image.fromarray(src),cut)==(cut,{})


def test_windows_tile_safety_restores_pipeline_on_error():
    from types import SimpleNamespace
    from core.image_gen.studio_art import _bounded_decode
    vae=SimpleNamespace(use_tiling=False,tile_sample_min_size=256,tile_latent_min_size=32)
    vae.enable_tiling=lambda:setattr(vae,"use_tiling",True)
    pipe=SimpleNamespace(vae=vae,vae_scale_factor=8)
    before=vars(vae).copy()
    with pytest.raises(RuntimeError):
        with _bounded_decode(pipe,"cpu",480,768) as scale:
            assert scale==384 and vae.use_tiling and vae.tile_latent_min_size==48
            raise RuntimeError("interrupted")
    assert vars(vae)==before
    for device, w, h in [("cpu",448,672), ("cuda",512,768)]:
        with _bounded_decode(pipe,device,w,h) as scale:
            assert scale==0 and vars(vae)==before


def test_face_base_forces_eye_whites_out_of_pale_hair_exception():
    """A white eye must not survive as a ghost in the driven face layer."""
    from core.segment_engine.composer import LayerComposer

    rgba = np.zeros((32, 40, 4), dtype=np.uint8)
    face = np.zeros((32, 40), dtype=bool)
    face[6:25, 8:32] = True
    # Pale, low-saturation eye-white texels trigger the historical hair guard.
    rgba[13:17, 13:19, :3] = [245, 245, 244]
    rgba[13:17, 13:19, 3] = 255
    feature = np.zeros_like(face)
    feature[13:17, 13:19] = True
    forced = feature.copy()
    layer = rgba.copy()
    out = LayerComposer._erase_features(layer, face, feature, force_mask=forced)
    assert np.all(out[feature, :3] == 0) or np.all(out[feature, :3] != [245, 245, 244])


def test_generated_completion_island_is_removed_but_visible_pixels_remain():
    """Generated shards without a visible attachment must not enter the model."""
    from core.segment_engine.composer import LayerComposer

    layer = np.zeros((40, 50, 4), dtype=np.uint8)
    visible = np.zeros((40, 50), dtype=bool)
    visible[10:30, 12:28] = True
    layer[visible, :3] = [20, 120, 90]
    layer[visible, 3] = 255
    completion = np.zeros_like(visible)
    completion[12:16, 28:31] = True  # attached to the visible edge
    completion[24:29, 36:40] = True  # isolated generated shard
    layer[completion, :3] = [2, 205, 189]
    layer[completion, 3] = 255
    out, removed = LayerComposer._remove_isolated_completion(layer, visible, completion)
    assert removed == 20
    assert np.all(out[24:29, 36:40, 3] == 0)
    assert np.all(out[12:16, 28:31, 3] == 255)
    assert np.all(out[visible, 3] == 255)


@pytest.mark.parametrize("attached", [True, False])
def test_completion_ledger_matches_saved_alpha(tmp_path, monkeypatch, attached):
    from core.segment_engine.composer import LayerComposer
    from core.segment_engine import composer as composer_module, figure_contacts

    visible = np.zeros((48, 64), dtype=bool)
    visible[12:36, 10:31] = True
    fill = np.zeros_like(visible)
    fill[15:22, 39:44] = True
    if attached:
        fill[20:25, 31:33] = True
    rgba = np.full((*visible.shape, 4), 255, dtype=np.uint8)
    composer = LayerComposer(device="cpu")
    # Isolate the requested fill. A derived collar would add a second occluder.
    monkeypatch.setattr(composer_module, "split_garment_details", lambda masks, size, *args: (masks, []))
    monkeypatch.setattr(figure_contacts, "support_for", lambda *args: fill.copy())
    monkeypatch.setattr(composer.amodal, "complete", lambda *args, **kw: Image.fromarray(rgba))
    rows = composer.compose({"clothes_top": visible}, Image.fromarray(rgba), str(tmp_path))
    row = rows["clothes_top"]
    with Image.open(row["path"]) as saved:
        alpha = np.asarray(saved)[..., 3] > 0
    evidence = json.loads((tmp_path / "layer_provenance.json").read_text(encoding="utf8"))
    recorded = np.zeros_like(visible)
    for y, start, stop in evidence["layers"]["clothes_top"]["pixel_evidence"]["completion_runs"]:
        recorded[y, start:stop] = True
    assert not alpha[15:22, 39:44].any()
    assert np.array_equal(recorded, alpha & fill)
    assert row["completed"] is attached
    assert row["completed_pixels"] == (10 if attached else 0)
    assert row["completion_info"]["isolated_components_removed_px"] == 35
