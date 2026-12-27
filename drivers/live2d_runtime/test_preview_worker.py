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
