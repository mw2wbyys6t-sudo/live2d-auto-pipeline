import asyncio
import copy
import json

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


@pytest.fixture
def quality_layers(tmp_path):
    from core.segment_engine.layer_manifest import REQUIRED_FOR_RIG

    layers = []
    for i, slot in enumerate(REQUIRED_FOR_RIG):
        name = slot.replace(':', '_')
        mask = np.zeros((128, 128), dtype=np.uint8)
        y, x = 5 + (i // 4) * 25, 5 + (i % 4) * 25
        mask[y:y + 10, x:x + 10] = 255
        rgba = np.zeros((128, 128, 4), dtype=np.uint8)
        rgba[..., 3] = mask
        path = tmp_path / f'{name}.png'
        Image.fromarray(rgba).save(path)
        layers.append(dict(name=name, path=str(path), pixel_count=100,
                           provenance='model', status='detected', confidence=0.9))
    return layers


def make_quality_manifest(layers, **kwargs):
    from core.segment_engine.layer_manifest import build_manifest, SOURCE_CUSTOM

    return build_manifest(layers, SOURCE_CUSTOM, (128, 128), **kwargs)


@pytest.mark.parametrize('case', ['clean', 'missing', 'empty', 'unreadable',
                                  'nan', 'over_one', 'completion', 'missing_status',
                                  'invalid_absence', 'bare_absence'])
def test_quality_gate_actual_evidence(quality_layers, case):
    layers = copy.deepcopy(quality_layers)
    kwargs = {}
    mouth = next(layer for layer in layers if layer['name'] == 'mouth')
    if case in {'missing', 'invalid_absence', 'bare_absence'}:
        layers.remove(mouth)
        if case != 'missing':
            kwargs['slot_absence_evidence'] = {'mouth': {'absent': True, 'reason': 'hidden'}}
    elif case == 'empty':
        Image.new('RGBA', (128, 128)).save(mouth['path'])
    elif case == 'unreadable':
        mouth['path'] += '.missing'
    elif case == 'nan':
        mouth['confidence'] = float('nan')
    elif case == 'over_one':
        mouth['confidence'] = 2.0
    elif case == 'completion':
        mouth['completed'] = True
        mouth['completed_pixels'] = 10
    elif case == 'missing_status':
        mouth['status'] = 'missing'
    if case == 'bare_absence':
        layers = [layer for layer in quality_layers if layer['name'] != 'hand_R']
        kwargs['slot_absence_evidence'] = {'hand:R': {'absent': True}}
    manifest = make_quality_manifest(layers, **kwargs)
    assert manifest.quality_ready == (case == 'clean')


@pytest.mark.parametrize('evidence', [False, True])
def test_hidden_hand_exemption_preserved(quality_layers, evidence):
    layers = [layer for layer in quality_layers if layer['name'] != 'hand_R']
    kwargs = {'slot_absence_evidence': {'hand:R': {'absent': True, 'reason':
              'R 侧手臂末端窗口内可见皮肤像素 0/100'}}} if evidence else {}
    manifest = make_quality_manifest(layers, **kwargs)
    assert manifest.quality_ready == evidence
    assert ('hand:R' in manifest.not_applicable) == evidence


@pytest.mark.parametrize('case', ['clean', 'empty', 'nan', 'completion'])
def test_api_quality_matches_written_manifest(quality_layers, tmp_path, monkeypatch, case):
    import core.segment_engine.composer as composer_module
    from core.psd.creator import PSDCreator

    layers = copy.deepcopy(quality_layers)
    mouth = next(layer for layer in layers if layer['name'] == 'mouth')
    if case == 'empty':
        Image.new('RGBA', (128, 128)).save(mouth['path'])
    elif case == 'nan':
        mouth['confidence'] = float('nan')
    elif case == 'completion':
        mouth.update(completed=True, completed_pixels=10)
    monkeypatch.setattr(api_server, 'OUTPUT_DIR', tmp_path)
    Image.new('RGBA', (128, 128), 'blue').save(tmp_path / 'input.png')
    monkeypatch.setattr(custom, 'find_task', lambda *_: object())
    monkeypatch.setattr(custom, 'run', lambda *_: {'face': np.ones((128, 128), dtype=bool)})
    monkeypatch.setattr(composer_module.LayerComposer, 'compose', lambda *args, **kwargs: {
        layer['name']: layer for layer in layers})
    monkeypatch.setattr(PSDCreator, 'create_psd', lambda *args, **kwargs: {'success': False})
    response = asyncio.run(api_server.segment_image(api_server.SegmentRequest(image_path='input.png')))
    payload = response['data']
    saved = json.loads((tmp_path / payload['manifest_path']).read_text())
    assert payload['quality_ready'] == saved['quality_ready'] == (case == 'clean')


def test_required_masks_reject_empty_alpha():
    from core.segment_engine.layer_quality import check_required

    assert check_required({'mouth': np.zeros((8, 8), dtype=bool)}, ('mouth',))
    assert not check_required({'mouth': np.ones((8, 8), dtype=bool)}, ('mouth',))


@pytest.mark.parametrize('value', [None, float('nan'), float('inf'), -0.1, 1.1, 0.7])
def test_completion_confidence_must_be_valid(quality_layers, value):
    layer = next(layer for layer in quality_layers if layer['name'] == 'mouth')
    layer.update(status='completed', completed=True, completed_pixels=10,
                 completion_method='telea', completion_confidence=value)
    manifest = make_quality_manifest(quality_layers)
    assert manifest.quality_ready == (value == 0.7)
    json.dumps(manifest.to_dict(), allow_nan=False)


@pytest.mark.parametrize('reason', ['', '刘海窗口内无可分离眉毛像素'])
def test_eyebrow_absence_requires_reason(quality_layers, reason):
    layers = [layer for layer in quality_layers if not layer['name'].startswith('eyebrow_')]
    manifest = make_quality_manifest(layers, eyebrow_evidence={'absent': True, 'reason': reason})
    assert manifest.quality_ready == bool(reason)
    assert bool(manifest.not_applicable) == bool(reason)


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
