import asyncio

import numpy as np
import pytest
from PIL import Image

import api_server
import core.custom_model as custom


@pytest.mark.parametrize('case', ['missing', 'failed', 'empty', 'zero'])
def test_api_segment_blocks_invalid_model(tmp_path, monkeypatch, case):
    monkeypatch.setattr(api_server, 'OUTPUT_DIR', tmp_path)
    Image.new('RGBA', (16, 16), 'blue').save(tmp_path / 'input.png')
    monkeypatch.setattr(custom, 'find_task', lambda *_: None if case == 'missing' else object())

    def infer(*args):
        if case == 'failed':
            raise RuntimeError('private details')
        return {} if case == 'empty' else {'face': np.zeros((16, 16), dtype=bool)}

    monkeypatch.setattr(custom, 'run', infer)
    response = asyncio.run(api_server.segment_image(api_server.SegmentRequest(image_path='input.png')))
    assert response.status_code == 422
    assert b'private details' not in response.body
    assert not list(tmp_path.glob('layers_*'))


@pytest.mark.parametrize('backend', ['sam2_gd', 'sam', 'l2d_sam', 'l2d_sam_iter2'])
def test_retired_segmentation_backend_rejected_at_api_boundary(backend):
    """已移除的 SAM 后端必须在 API 边界得到 400，而不是工作流里抛 500。"""
    req = api_server.GenerateCharacterRequest(prompt='x', segmentation_backend=backend)
    with pytest.raises(api_server.ClientRequestError) as exc:
        api_server._validate_engine_request(req)
    assert '已移除' in str(exc.value)
    assert 'self_split' in str(exc.value)


def test_supported_segmentation_backend_passes_validation():
    for backend in ('auto', 'isnet', 'self_split', 'rembg', 'custom', 'custom:mine'):
        api_server._validate_engine_request(
            api_server.GenerateCharacterRequest(prompt='x', segmentation_backend=backend))
