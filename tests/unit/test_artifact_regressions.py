"""Regression tests for artifact truthfulness and PSD compositing."""
import json
from pathlib import Path

from PIL import Image
from psd_tools import PSDImage
from core.psd.creator import PSDCreator
from live2d_builder.exporter.model3_exporter import Model3Exporter
from live2d_builder.validator.model_validator import ModelValidator


def test_psd_layer_order_and_count(tmp_path):
    layers = tmp_path / 'layers'
    layers.mkdir()
    Image.new('RGBA', (16, 16), 'red').save(layers / 'layer_00.png')
    Image.new('RGBA', (16, 16), 'blue').save(layers / 'layer_01.png')
    result = PSDCreator().create_psd(str(layers), str(tmp_path / 'nested' / 'hero.psd'))
    assert result['success'] and not result['fallback']
    psd = PSDImage.open(result['psd_path'])
    assert len(psd) == 2
    assert [layer.name for layer in psd] == ['layer_00', 'layer_01']
    assert psd.composite().convert('RGB').getpixel((8, 8)) == (0, 0, 255)


def test_missing_moc_is_not_a_valid_deployment(tmp_path):
    Model3Exporter(max_atlas_size=64).export(
        {'layers': {'face': Image.new('RGBA', (16, 16), 'red')}}, str(tmp_path))
    result = ModelValidator().validate_all(str(tmp_path))
    assert not result['valid']
    assert result['deployment_status'] == 'blocked'
    assert not result['runtime_verified']
    assert any('moc3 unavailable' in error for error in result['errors'])


def test_invalid_moc_header_is_rejected(tmp_path):
    result = Model3Exporter(max_atlas_size=64).export(
        {'layers': {'face': Image.new('RGBA', (16, 16), 'red')}}, str(tmp_path))
    (tmp_path / result['moc3_ref']).write_bytes(b'not a model' * 10)
    assert not ModelValidator().validate_all(str(tmp_path))['valid']


def test_preview_layers_reach_model3(tmp_path):
    """整幅画布图层清单必须写进 model3.json。

    浏览器播放器优先按 PreviewLayers 叠图层；清单缺失时退回叠「图集切片」，
    每张图集都是角色的一个局部切片却被铺满整个画布，画面变成错位的重影。
    """
    result = Model3Exporter(max_atlas_size=64).export(
        {'layers': {'face': Image.new('RGBA', (16, 16), 'red'),
                    'hair_front': Image.new('RGBA', (16, 16), 'blue')}},
        str(tmp_path))
    model3 = json.loads(Path(result['model3_json']).read_text(encoding='utf-8'))

    preview = model3.get('PreviewLayers')
    assert preview, 'model3.json 缺少 PreviewLayers，网页预览会退化成重影'
    assert [entry['Name'] for entry in preview] == ['face', 'hair_front']
    assert [entry['Z'] for entry in preview] == [0, 1]
    for entry in preview:
        assert (tmp_path / entry['Texture']).is_file()
        assert entry['Width'] == 16 and entry['Height'] == 16
        assert entry['Group'] in {'face', 'hair', 'body', 'mouth', 'other'}


def test_python_export_loader_returns_layers_opacity_and_joints(tmp_path):
    import api_server as srv

    layers_dir = tmp_path / "layers"
    layers_dir.mkdir()
    Image.new("RGBA", (32, 32), "red").save(layers_dir / "arm_R.png")
    joints = {
        "arm_R": {
            "status": "passed",
            "joint_id": "arm_R",
            "source": "arm_R",
            "pivot": [20.5, 18.25],
        }
    }
    (layers_dir / "layer_manifest.json").write_text(json.dumps({
        "schema_version": "1.2",
        "preview_ready": True,
        "missing_preview": [],
        "joints": joints,
    }), encoding="utf-8")

    layers, opacity, loaded_joints = srv._load_layers_for_export(str(layers_dir))

    assert list(layers) == ["arm_R"]
    assert opacity == {}
    assert loaded_joints == joints


def test_python_build_helper_forwards_joints_and_defaults_to_none(
        tmp_path, monkeypatch):
    import api_server as srv
    import live2d_builder.pipeline as pipeline

    calls = []

    class FakeBuilder:
        def __init__(self, output_dir, character_name="character"):
            self.output_dir = output_dir
            self.character_name = character_name

        def build(self, layers, layer_opacity=None, joints=None):
            calls.append({
                "layers": layers,
                "layer_opacity": layer_opacity,
                "joints": joints,
            })
            return {}

    monkeypatch.setattr(pipeline, "Live2DBuilder", FakeBuilder)
    layers = {"face": object()}
    joints = {"arm_R": {"status": "passed", "pivot": [1, 2]}}

    srv._build_live2d_model(layers, str(tmp_path), "hero", joints=joints)
    srv._build_live2d_model(layers, str(tmp_path), "hero")

    assert calls[0]["joints"] is joints
    assert calls[0]["layer_opacity"] is None
    assert calls[1]["joints"] is None


def test_builder_uses_same_elbow_positions_for_bones_weights_and_deformers(
        tmp_path, monkeypatch):
    from live2d_builder.pipeline import Live2DBuilder
    from live2d_builder.exporter import moc3_pipeline

    builder = Live2DBuilder(output_dir=str(tmp_path), character_name="joints")
    monkeypatch.setattr(builder, "_ensure_atlas_capacity", lambda layers: None)
    monkeypatch.setattr(
        "live2d_builder.pipeline.bleed_layers", lambda layers, pixels: layers)
    meshes = {
        "arm_upper_R": {"vertices": [], "indices": []},
        "arm_lower_R": {"vertices": [], "indices": []},
    }
    monkeypatch.setattr(builder, "_generate_meshes", lambda layers: meshes)
    monkeypatch.setattr(builder, "_layout_uvs", lambda *args, **kwargs: {})
    monkeypatch.setattr(builder, "_compute_centroids", lambda layers: {})
    monkeypatch.setattr(
        "live2d_builder.pipeline.content_box", lambda image: (0, 0, 1, 1))

    expected_point = (400.5, 319.8)
    joints = {
        "arm_R": {
            "status": "passed",
            "joint_id": "arm_R",
            "source": "arm_R",
            "pivot": list(expected_point),
            "upper_layer": "arm_upper_R",
            "lower_layer": "arm_lower_R",
        },
        "arm_L": {
            "status": "rejected",
            "joint_id": "arm_L",
            "source": "arm_L",
            "pivot": [10.0, 20.0],
            "upper_layer": "arm_upper_L",
            "lower_layer": "arm_lower_L",
        },
        "leg_R": {
            "status": "passed",
            "joint_id": "leg_R",
            "source": "leg_R",
            "pivot": [30.0, 40.0],
        },
    }
    expected_positions = {"ForearmBack_R": expected_point}

    bone_calls = []
    position_calls = []
    deformer_calls = []
    weight_positions = []

    def fake_bone_build(layer_names, centroids=None, joint_positions=None):
        bone_calls.append({
            "layer_names": layer_names,
            "centroids": centroids,
            "joint_positions": joint_positions,
        })
        return {"layer_assignments": {
            "arm_upper_R": "ArmBack_R",
            "arm_lower_R": "ForearmBack_R",
        }}

    def fake_bone_positions(centroids=None, joint_positions=None):
        position_calls.append({
            "centroids": centroids,
            "joint_positions": joint_positions,
        })
        return dict(joint_positions or {})

    def fake_deformer_build(bone_tree, meshes, layer_names=None, joints=None):
        deformer_calls.append({
            "bone_tree": bone_tree,
            "meshes": meshes,
            "layer_names": layer_names,
            "joints": joints,
        })
        return {"deformers": []}

    def fake_compute_weights(mesh, positions, assigned, parent):
        weight_positions.append(positions)
        return {"bone_names": [assigned], "weights": []}

    monkeypatch.setattr(builder.bones, "build", fake_bone_build)
    monkeypatch.setattr(
        builder.bones, "get_bone_positions", fake_bone_positions)
    monkeypatch.setattr(builder.deformers, "build", fake_deformer_build)
    monkeypatch.setattr(
        builder.mesh_gen, "compute_bone_weights", fake_compute_weights)
    monkeypatch.setattr(builder, "_setup_parameters", lambda: {"count": 0})
    monkeypatch.setattr(builder, "_generate_expressions", lambda: [])
    monkeypatch.setattr(builder, "_generate_physics", lambda layers: {})

    model3_json = tmp_path / "model3.json"
    model3_json.write_text('{"Parameters": []}', encoding="utf-8")
    exporter_calls = []

    def fake_export(**kwargs):
        exporter_calls.append(kwargs["builder_result"])
        return {"model3_json": str(model3_json)}

    monkeypatch.setattr(builder.exporter, "export", fake_export)
    moc3_result = {
        "moc3_written": True,
        "moc3_path": str(tmp_path / "model.moc3"),
        "bytes": 0,
        "runtime_ready": True,
        "blocker": None,
        "dropped": [],
        "deformers_compiled": [],
        "deformers_uncompiled": [],
        "deformers_static": [],
        "motion_verified": None,
        "physics_verified": None,
        "bindings_path": None,
        "consistency": {},
    }
    monkeypatch.setattr(
        moc3_pipeline, "compile_export_moc3", lambda **kwargs: moc3_result)
    monkeypatch.setattr(
        builder.validator, "validate_all",
        lambda output_dir: {"valid": False, "errors": []})
    monkeypatch.setattr(
        builder.validator, "check_cubism_compatibility", lambda output_dir: {})
    monkeypatch.setattr(
        builder, "_write_mesh_guide", lambda: tmp_path / "mesh_guide.json")

    result = builder.build(
        {"arm_upper_R": object(), "arm_lower_R": object()}, joints=joints)

    assert bone_calls[0]["joint_positions"] == expected_positions
    assert position_calls[0]["joint_positions"] == expected_positions
    assert weight_positions and all(
        positions == expected_positions for positions in weight_positions)
    assert deformer_calls[0]["joints"] == joints
    assert result["joints"] == joints
    assert exporter_calls[0]["joints"] == joints
    assert "ForearmBack_L" not in bone_calls[0]["joint_positions"]


def test_repeated_builder_build_resets_previous_elbow_positions(
        tmp_path, monkeypatch):
    from live2d_builder.pipeline import Live2DBuilder
    from live2d_builder.exporter import moc3_pipeline

    builder = Live2DBuilder(output_dir=str(tmp_path), character_name="repeat")
    monkeypatch.setattr(builder, "_ensure_atlas_capacity", lambda layers: None)
    monkeypatch.setattr(
        "live2d_builder.pipeline.bleed_layers", lambda layers, pixels: layers)
    monkeypatch.setattr(builder, "_generate_meshes", lambda layers: {
        "arm_upper_R": {"vertices": [], "indices": []},
        "arm_lower_R": {"vertices": [], "indices": []},
    })
    monkeypatch.setattr(builder, "_layout_uvs", lambda *args, **kwargs: {})
    monkeypatch.setattr(builder, "_compute_centroids", lambda layers: {})
    monkeypatch.setattr(
        "live2d_builder.pipeline.content_box", lambda image: (0, 0, 1, 1))

    position_calls = []

    def fake_bone_build(layer_names, centroids=None, joint_positions=None):
        position_calls.append(dict(joint_positions or {}))
        return {"layer_assignments": {}}

    def fake_bone_positions(centroids=None, joint_positions=None):
        position_calls.append(dict(joint_positions or {}))
        return dict(joint_positions or {})

    monkeypatch.setattr(builder.bones, "build", fake_bone_build)
    monkeypatch.setattr(
        builder.bones, "get_bone_positions", fake_bone_positions)
    monkeypatch.setattr(
        builder.mesh_gen, "compute_bone_weights",
        lambda mesh, positions, assigned, parent: {"bone_names": []})
    monkeypatch.setattr(
        builder.deformers, "build",
        lambda *args, **kwargs: {"deformers": [], "rotation_skipped": []})
    monkeypatch.setattr(builder, "_setup_parameters", lambda: {"count": 0})
    monkeypatch.setattr(builder, "_generate_expressions", lambda: [])
    monkeypatch.setattr(builder, "_generate_physics", lambda layers: {})

    model3_json = tmp_path / "model3.json"
    model3_json.write_text('{"Parameters": []}', encoding="utf-8")
    monkeypatch.setattr(
        builder.exporter, "export",
        lambda **kwargs: {"model3_json": str(model3_json)})
    monkeypatch.setattr(moc3_pipeline, "compile_export_moc3", lambda **kwargs: {
        "moc3_written": True,
        "moc3_path": str(tmp_path / "model.moc3"),
        "bytes": 0,
        "runtime_ready": True,
        "blocker": None,
        "dropped": [],
        "consistency": {},
    })
    monkeypatch.setattr(
        builder.validator, "validate_all",
        lambda output_dir: {"valid": False, "errors": []})
    monkeypatch.setattr(
        builder.validator, "check_cubism_compatibility", lambda output_dir: {})
    monkeypatch.setattr(
        builder, "_write_mesh_guide", lambda: tmp_path / "mesh_guide.json")

    layers = {"arm_upper_R": object(), "arm_lower_R": object()}
    passed = {
        "arm_R": {
            "status": "passed",
            "joint_id": "arm_R",
            "source": "arm_R",
            "pivot": [400.5, 319.8],
            "upper_layer": "arm_upper_R",
            "lower_layer": "arm_lower_R",
        }
    }

    builder.build(layers, joints=passed)
    assert position_calls[-1] == {"ForearmBack_R": (400.5, 319.8)}

    result = builder.build(layers, joints={})

    assert position_calls[-2:] == [{}, {}]
    assert builder._joint_positions == {}
    assert builder._bone_positions == {}
    assert "ForearmBack_R" not in str(builder._bone_tree)
    assert result["joints"] == {}


def test_elbow_positions_reject_invalid_or_ambiguous_records():
    from live2d_builder.pipeline import Live2DBuilder

    def record(joint_id, source, pivot, status="passed"):
        side = "R" if joint_id == "arm_R" else "L"
        return {
            "status": status,
            "joint_id": joint_id,
            "source": source,
            "pivot": pivot,
            "upper_layer": f"arm_upper_{side}",
            "lower_layer": f"arm_lower_{side}",
        }

    indexed_only = {
        "arm_L": {
            "status": "passed",
            "pivot": [12.5, 34.5],
            "upper_layer": "arm_upper_L",
            "lower_layer": "arm_lower_L",
        },
    }
    assert Live2DBuilder._elbow_joint_positions(indexed_only) == {
        "ForearmBack_L": (12.5, 34.5),
    }

    joints = {
        "arm_R": record("arm_R", "arm_R", [400.5, 319.8]),
        "leg_R": record("leg_R", "leg_R", [30.0, 40.0]),
    }
    assert Live2DBuilder._elbow_joint_positions(joints) == {
        "ForearmBack_R": (400.5, 319.8),
    }

    invalid_records = [
        record("arm_L", "arm_L", [float("nan"), 10.0]),
        record("arm_L", "arm_L", ["10", "20"]),
        record("leg_L", "leg_L", [10.0, 20.0]),
        record("arm_L", "arm_R", [10.0, 20.0]),
    ]
    for invalid in invalid_records:
        assert Live2DBuilder._elbow_joint_positions(
            {"arm_L": invalid}) == {}


def test_python_fallback_export_forwards_rest_opacity(tmp_path):
    from api_server import _build_live2d_model

    layers = {
        "face": Image.new("RGBA", (32, 32), "red"),
        "cheek": Image.new("RGBA", (32, 32), "blue"),
    }
    result = _build_live2d_model(
        layers, str(tmp_path), "hero", layer_opacity={"cheek": 0.0})
    model3 = json.loads(Path(result["model3_json"]).read_text(encoding="utf-8"))

    assert "cheek" not in {entry["Name"] for entry in model3["PreviewLayers"]}
