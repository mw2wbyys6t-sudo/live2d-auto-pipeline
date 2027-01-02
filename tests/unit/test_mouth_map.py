import math
from types import SimpleNamespace

import numpy as np
import pytest

from drivers.desktop_pet.mouth_map import MouthMap
from drivers.desktop_pet.pet_session import PetSession


def test_detection_uses_valid_group_aliases_and_rest_relative_ranges():
    rig = MouthMap({'Speak': (-2., 4., 1.), 'P': (-4., 3., 1.),
                    'PARAM_MOUTH_SIZE': (-2., 2., 0.), 'ParamVowelU': (0., .5, 0.),
                    'ParamAngleY': (-10., 12., 0.), 'ParamEyeLOpen': (0., 1., 1.)},
                   {'P': '嘴　变形'}, ['Speak'])
    assert rig.mapping == {'open': 'Speak', 'form': 'P', 'width': 'PARAM_MOUTH_SIZE', 'u': 'ParamVowelU'}
    values = rig.resolve({'open': .5, 'form': -.5, 'vowels': [0, 0, 1, 0, 0],
                          'face': {'ParamAngleY': 65., 'ParamEyeLOpen': float('nan'), 'Speak': 99}})
    assert values == pytest.approx({'Speak': 2.5, 'P': -1.5, 'PARAM_MOUTH_SIZE': -.88,
                                    'ParamVowelU': .5, 'ParamAngleY': 12., 'ParamEyeLOpen': 1.})
    muted = rig.resolve({'open': float('inf'), 'form': 'bad', 'vowels': [1., 0., 1., 0., 0.]})
    assert muted['ParamVowelU'] == 0 and muted['PARAM_MOUTH_SIZE'] == 0
    assert all(math.isfinite(x) for x in muted.values())


def test_manual_conflicts_do_not_change_current_and_multichannel_is_not_guessable():
    rig = MouthMap({k: (0., 1., 0.) for k in ('X', 'Y', 'ParamAngleX')}, group=['X','Y'])
    assert not rig.mapping
    assert rig.probe(None, None)['state'] == 'missing'
    rig.configure({'open': 'X', 'form': 'Y'})
    for bad in (None, {'open': 'None'}, {'open': 'ParamAngleX'}, {'open': 'X', 'form': 'X'},
                {'unused': 'Y'}, {'form': 42}):
        with pytest.raises(ValueError):
            rig.configure(bad)
        assert rig.mapping == {'open': 'X', 'form': 'Y'}
    rig.configure({})
    assert not rig.mapping


def test_released_packet_restores_only_owned_keys_once(tmp_path):
    pet = PetSession(tmp_path, 'mock.model3.json', True)
    pet.lips = MouthMap({'JawOpen': (0., 2., 0.), 'ParamEyeROpen': (0., 1., 1.)})
    pet._packet = {'open': .75, 'face': {'ParamEyeROpen': .2}}
    pet.mouth_until = 10.
    assert pet._drive_lips(9.) == {'JawOpen': 1.5, 'ParamEyeROpen': .2}
    assert pet._drive_lips(10.) == {'JawOpen': 0., 'ParamEyeROpen': 1.}
    assert not pet._drive_lips(11.)


@pytest.mark.parametrize('effective', [True, False])
def test_probe_refuses_name_only_and_restores_value(effective):
    rig = MouthMap({'ParamMouthOpenY': (0., 1., 0.)})
    model = SimpleNamespace(value=.6, Draw=lambda: None)
    model.GetParameterValue = lambda _: model.value
    renderer = SimpleNamespace(_model=model, parameter_ids=['ParamMouthOpenY'],
                               set_parameter=lambda k, v: setattr(model, 'value', v))
    pixels = np.zeros((5, 5, 4), dtype=np.uint8)
    def read():
        if effective:
            pixels[1:4, 1:3] = int(255 * model.value)
        return pixels
    window = SimpleNamespace(read_frame=read, clear=lambda: None)
    result = rig.probe(renderer, window)
    assert result['state'] == ('visible' if effective else 'no_change')
    assert result['pixels'] == (6 if effective else 0)
    assert result['residual'] == 0 and model.value == .6
