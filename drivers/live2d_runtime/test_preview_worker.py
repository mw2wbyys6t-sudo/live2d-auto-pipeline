import pytest

from drivers.live2d_runtime.preview_worker import dimensions, parameters


@pytest.mark.parametrize('size', [(0, 800), (128, 2048), (True, 800), (1025, 128), (128.5, 128), ('128', 128)])
def test_rejects_unsafe_dimensions(size):
    with pytest.raises(ValueError):
        dimensions(*size)


@pytest.mark.parametrize('value', [[], {'x': float('nan')}, {'x': float('inf')},
                                  {'x': True}, {'': 1}, {'x' * 129: 0},
                                  {str(i): 0 for i in range(513)}])
def test_rejects_invalid_parameters(value):
    with pytest.raises(ValueError):
        parameters(value)


def test_valid_parameters_and_dimensions():
    assert dimensions(640, 800) == (640, 800)
    assert parameters({'ParamAngleX': -12.5, 'ParamEyeLOpen': 1}) == {
        'ParamAngleX': -12.5, 'ParamEyeLOpen': 1.0}


@pytest.mark.parametrize("overrides, expected", [({}, 4), ({"mask_buffer_count": 1}, 1)])
def test_native_renderer_mask_budget(monkeypatch, overrides, expected):
    from types import SimpleNamespace
    from drivers.live2d_runtime import native

    counts = []
    model = SimpleNamespace(LoadModelJson=lambda path: None, Resize=lambda w, h: None,
                            CreateRenderer=counts.append, GetParameterIds=lambda: ["ParamAngleX"])
    sdk = SimpleNamespace(Model=lambda: model)
    monkeypatch.setattr(native, "validate_package", lambda path: (path, {}))
    monkeypatch.setattr(native, "importlib", SimpleNamespace(import_module=lambda name: sdk))
    session = native.CubismModelSession(**overrides)
    session.load_model("test.model3.json")
    assert counts == [expected]
    assert session.mask_buffer_count == expected
    session.close()
