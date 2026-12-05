"""部分成功契约（Python 侧）：立绘已生成、后续阶段失败时，真图必须留在结果里。

背景：2026-11-13 实测，Pollinations 已经成功出图，随后分层阶段因
`_fblas` DLL 缺失抛错；旧实现把整条结果判失败，Go 侧再回退本地占位图 ——
用户手里那张真图被几何剪影替换。这里钉住：失败结果必须带
`partial=true` 与 `character_image`，供上层交出真图。
"""

import json

import numpy as np
from PIL import Image

from core.image_gen.base import GenerationResult
from core.workflow import WorkflowEngine


def test_later_stage_failure_keeps_generated_image(tmp_path, monkeypatch):
    engine = WorkflowEngine(
        output_dir=str(tmp_path),
        width=1024,
        height=1536,
        use_semantic_segmentation=False,
    )
    image_path = tmp_path / "character_partial.png"
    Image.new("RGBA", (1024, 1536), (255, 255, 255, 0)).save(image_path)

    def fake_generate(**kwargs):
        return GenerationResult(
            success=True,
            image_path=str(image_path),
            provider="fake",
            model="fake",
            prompt=kwargs.get("prompt", ""),
            width=1024,
            height=1536,
            metadata={"prompt_lang": "zh"},
        )

    monkeypatch.setattr(engine.router, "generate", fake_generate)

    def boom(_img):
        raise RuntimeError("分层阶段崩了")

    monkeypatch.setattr(engine, "_optimize_image", boom)

    result = engine.run(prompt="粉色双马尾少女")

    assert result["success"] is False
    assert result["partial"] is True, "立绘已落盘时必须标记 partial，否则上层只能回退占位图"
    assert result["character_image"] == str(image_path)
    assert "分层阶段崩了" in result["error"]
    assert result["error_state"]


def test_explicit_local_placeholder_is_marked_in_workflow_step(tmp_path, monkeypatch):
    engine = WorkflowEngine(
        output_dir=str(tmp_path),
        width=1024,
        height=1536,
        use_semantic_segmentation=False,
        provider="local_placeholder",
    )
    image_path = tmp_path / "placeholder.png"
    Image.new("RGBA", (1024, 1536), (255, 255, 255, 255)).save(image_path)

    def fake_generate(**kwargs):
        return GenerationResult(
            success=True,
            image_path=str(image_path),
            provider="local_placeholder",
            model="local-placeholder-v1",
            prompt=kwargs.get("prompt", ""),
            width=1024,
            height=1536,
            metadata={"local_placeholder": True},
        )

    monkeypatch.setattr(engine.router, "generate", fake_generate)
    monkeypatch.setattr(engine, "_optimize_image", lambda img: img)
    monkeypatch.setattr(engine.qa_engine, "assess_image", lambda img: type(
        "QAResult", (), {"score": 100, "valid": True, "issues": []})())
    monkeypatch.setattr(engine, "_step_layering", lambda *_args, **_kwargs: (_ for _ in ()).throw(
        RuntimeError("test stop")))

    result = engine.run(prompt="离线测试")

    generate = result["steps"]["generate"]
    assert generate["provider"] == "local_placeholder"
    assert generate["local_placeholder"] is True


def test_layering_quality_reads_joint_manifest_and_counts_evidence(tmp_path):
    layers_dir = tmp_path / "layers"
    layers_dir.mkdir()
    size = 80
    upper = np.zeros((size, size, 4), dtype=np.uint8)
    lower = np.zeros_like(upper)
    upper[10:50, 10:50] = (100, 150, 200, 255)
    lower[20:60, 20:60] = (100, 150, 200, 255)
    # 交集内一个像素 RGB 冲突：普通重叠被 bbox 豁免，但证据缺陷必须计数。
    lower[20, 20, :3] = (1, 2, 3)
    Image.fromarray(upper, "RGBA").save(layers_dir / "arm_upper_R.png")
    Image.fromarray(lower, "RGBA").save(layers_dir / "arm_lower_R.png")
    joint = {
        "joint_id": "arm_R",
        "status": "passed",
        "upper_layer": "arm_upper_R",
        "lower_layer": "arm_lower_R",
        "overlap_bbox": [20, 20, 49, 49],
    }
    (layers_dir / "layer_manifest.json").write_text(
        json.dumps({"schema_version": "1.2", "joints": {"arm_R": joint}}),
        encoding="utf-8",
    )
    engine = WorkflowEngine(
        output_dir=str(tmp_path),
        width=80,
        height=80,
        use_semantic_segmentation=False,
    )

    quality = engine._score_layering_quality(str(layers_dir), None)

    assert "pairwise_overlap" not in quality["defects"]
    evidence = quality["defects"]["joint_overlap_evidence"]
    assert any("RGBA 不一致" in message for message in evidence)
    assert quality["defect_count"] >= len(evidence)
    assert quality["ok"] is False
    # 证据只增加 defect_count；既有 verdict reasons 仍是门槛原因。
    assert quality["reasons"]


def test_first_score_uses_in_memory_joints_before_manifest_exists(
    tmp_path, monkeypatch
):
    from core.segment_engine import layer_quality as lq

    layers_dir = tmp_path / "layers_first_run"
    layers_dir.mkdir()
    size = 80
    upper = np.zeros((size, size, 4), dtype=np.uint8)
    lower = np.zeros_like(upper)
    upper[10:50, 10:50] = (100, 150, 200, 255)
    lower[20:60, 20:60] = (100, 150, 200, 255)
    lower[20, 20, :3] = (1, 2, 3)
    Image.fromarray(upper, "RGBA").save(layers_dir / "arm_upper_R.png")
    Image.fromarray(lower, "RGBA").save(layers_dir / "arm_lower_R.png")
    joint = {
        "joint_id": "arm_R",
        "status": "passed",
        "upper_layer": "arm_upper_R",
        "lower_layer": "arm_lower_R",
        "overlap_bbox": [20, 20, 49, 49],
    }
    # 关键时序：manifest 尚未由 _export_layers 写出，只有内存层记录。
    assert not (layers_dir / "layer_manifest.json").exists()
    layer_result = {
        "layer_count": 2,
        "layers": [
            {"name": "arm_upper_R", "joint_id": "arm_R", "joint": joint},
            # 同时覆盖审查指出的 info["joint"] 包装形式。
            {"name": "arm_lower_R", "info": {"joint_id": "arm_R", "joint": joint}},
        ],
    }
    engine = WorkflowEngine(
        output_dir=str(tmp_path), width=80, height=80,
        use_semantic_segmentation=False,
    )
    seen = {}
    real_check_overlap = lq.check_overlap
    real_evidence = lq.joint_overlap_evidence

    def spy_check_overlap(masks, joints=None):
        seen["check_joints"] = joints
        return real_check_overlap(masks, joints)

    def spy_evidence(directory, joints):
        seen["evidence_joints"] = joints
        return real_evidence(directory, joints)

    monkeypatch.setattr(lq, "check_overlap", spy_check_overlap)
    monkeypatch.setattr(lq, "joint_overlap_evidence", spy_evidence)
    result = {"steps": {"layering": {"degraded": False}}}

    step = engine._record_layering_step(
        result, str(layers_dir), layer_result, image=None)

    assert seen["check_joints"] == {"arm_R": joint}
    assert seen["evidence_joints"] == {"arm_R": joint}
    quality = step["quality"]
    assert "pairwise_overlap" not in quality["defects"]
    assert any(
        "RGBA 不一致" in message
        for message in quality["defects"]["joint_overlap_evidence"]
    )
    assert not (layers_dir / "layer_manifest.json").exists()


def test_workflow_rigging_receives_in_memory_joints(tmp_path, monkeypatch):
    """主链必须把分层阶段的完整 joint 记录传给兼容 rigging 入口。"""
    from live2d_builder import pipeline as rigging_module

    engine = WorkflowEngine(
        output_dir=str(tmp_path), width=64, height=1000,
        use_semantic_segmentation=False, normalize_canvas=False,
    )
    source = tmp_path / "input.png"
    Image.new("RGBA", (64, 1000), (255, 255, 255, 255)).save(source)
    monkeypatch.setattr(engine, "_optimize_image", lambda image: image)
    monkeypatch.setattr(engine.qa_engine, "assess_image", lambda image: type(
        "QAResult", (), {"score": 100, "valid": True, "issues": []})())

    layers_dir = tmp_path / "layers"
    layers_dir.mkdir()
    upper_path = layers_dir / "arm_upper_R.png"
    lower_path = layers_dir / "arm_lower_R.png"
    Image.new("RGBA", (64, 1000), (1, 2, 3, 255)).save(upper_path)
    Image.new("RGBA", (64, 1000), (1, 2, 3, 255)).save(lower_path)
    joint = {
        "joint_id": "arm_R", "status": "passed", "pivot": [30, 500],
        "upper_layer": "arm_upper_R", "lower_layer": "arm_lower_R",
    }
    layer_result = {
        "layer_count": 2,
        "layers": [
            {"path": str(upper_path), "name": "arm_upper_R",
             "joint_id": "arm_R", "joint": joint},
            {"path": str(lower_path), "name": "arm_lower_R",
             "info": {"joint_id": "arm_R", "joint": joint}},
        ],
    }
    monkeypatch.setattr(
        engine, "_step_layering", lambda *_args, **_kwargs: (
            str(layers_dir), layer_result))
    monkeypatch.setattr(
        engine, "_record_layering_step", lambda *_args, **_kwargs: {"ok": True})
    monkeypatch.setattr(
        engine.part_identifier, "identify_layers", lambda layers, *_args: layers)

    seen = []

    class SpyRiggingPipeline:
        def run(self, layers, **kwargs):
            seen.append({"layers": layers, **kwargs})
            return {}

    monkeypatch.setattr(rigging_module, "RiggingPipeline", SpyRiggingPipeline)
    monkeypatch.setattr(
        engine, "_export_layers",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            RuntimeError("stop after rigging")))

    result = engine.run(prompt="unused", input_image=str(source))

    assert result["success"] is False
    assert "stop after rigging" in result["error"]
    assert len(seen) == 1
    assert seen[0]["joints"] == {"arm_R": joint}
    assert set(seen[0]["layers"]) == {"arm_upper_R", "arm_lower_R"}


def test_rigging_pipeline_wrapper_forwards_joints_and_defaults_none(
        tmp_path, monkeypatch):
    from live2d_builder import pipeline as rigging_module

    calls = []

    class FakeBuilder:
        def __init__(self, output_dir, character_name="character"):
            pass

        def build(self, layers, layer_opacity=None, joints=None):
            calls.append({"layer_opacity": layer_opacity, "joints": joints})
            return {}

    monkeypatch.setattr(rigging_module, "Live2DBuilder", FakeBuilder)
    pipeline = rigging_module.RiggingPipeline()
    joints = {"arm_R": {"status": "passed"}}

    pipeline.run({}, output_dir=str(tmp_path))
    pipeline.run({}, output_dir=str(tmp_path), joints=joints)

    assert calls[0]["joints"] is None
    assert calls[1]["joints"] is joints


def test_failure_before_generation_has_no_partial(tmp_path, monkeypatch):
    engine = WorkflowEngine(
        output_dir=str(tmp_path),
        width=1024,
        height=1536,
        use_semantic_segmentation=False,
    )

    def no_engine(**kwargs):
        raise RuntimeError("还没有可用的图像引擎")

    monkeypatch.setattr(engine.router, "generate", no_engine)

    result = engine.run(prompt="粉色双马尾少女")

    assert result["success"] is False
    assert "partial" not in result, "没画出图时不能声称部分成功"
    assert not result.get("character_image")
