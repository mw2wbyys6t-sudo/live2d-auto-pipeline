import math
import pytest
from core.character.semantic_graph import build_graph, image_to_local, local_to_image, link_rig, physical_to_canvas


def manifest():
    return {"canvas": {"width": 400, "height": 600}, "layers": [
        {"id": "face", "bbox": [100, 50, 299, 249], "pixel_count": 100, "completed_pixels": 20},
        {"id": "irides_L", "bbox": [140, 120, 160, 150]},
        {"id": "tail", "bbox": [300, 300, 390, 580]},
    ]}


def test_shared_graph_preserves_evidence_and_observed_structure():
    graph = build_graph(manifest())
    assert [n["id"] for n in graph["nodes"]] == ["face", "irides_L", "tail"]
    assert graph["nodes"][0]["observed_pixels"] == 80
    assert graph["nodes"][0]["inferred_pixels"] == 20
    assert graph["nodes"][1]["parent"] == "face"
    assert graph["nodes"][1]["side"] == "L"
    assert graph["nodes"][2]["category"] == "special"
    assert graph["capabilities"]["state"] == "requires_rig"


def test_coordinate_roundtrip_and_negative_desktop_origin():
    canvas = (400, 600)
    for p in [(0, 0), (100, 299), (399, 599)]:
        assert local_to_image(image_to_local(p, canvas), canvas) == list(p)
    assert physical_to_canvas((-1820, 200), (-1920, 0), (200, 400), canvas, 1) == [200, 300]
    with pytest.raises(ValueError):
        physical_to_canvas((0, 0), (0, 0), (0, 100), canvas, 1)


def test_only_actual_rig_parameters_are_declared():
    graph = build_graph(manifest())
    linked = link_rig(graph, {"meshes": [{"id": "ArtMesh_irides_L", "deformer": "Head",
                                        "keyforms": {"axes": [["ParamEyeBallX", [-1, 0, 1]]]}}],
                              "deformers": [{"id": "Head", "keyforms": {"axes": [["ParamAngleX", [-30, 0, 30]]]}}]})
    assert linked["capabilities"]["parameters"] == ["ParamAngleX", "ParamEyeBallX"]
    assert linked["nodes"][2]["rig"]["meshes"] == []
    assert graph["capabilities"]["state"] == "requires_rig"


def test_invalid_canvas_and_duplicate_nodes_fail():
    data = manifest()
    data["layers"].append(data["layers"][0])
    with pytest.raises(ValueError):
        build_graph(data)


def test_exported_binding_axes_are_linked():
    linked = link_rig(build_graph(manifest()), {
        "meshes": [{"id": "irides_L", "deformer": "Head", "axes": [["ParamEyeBallX", [-1, 0, 1]]]}],
        "deformers": [{"id": "Head", "axes": [["ParamAngleY", [-30, 0, 30]]]}],
    })
    assert linked["capabilities"]["parameters"] == ["ParamAngleY", "ParamEyeBallX"]
