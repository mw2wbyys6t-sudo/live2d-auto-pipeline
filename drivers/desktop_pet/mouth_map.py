"""Resolve mouth controls from the loaded Cubism model, not from file names."""
from __future__ import annotations

import json
import math
from pathlib import Path

ROLES = {
    'open': ('ParamMouthOpenY', 'PARAM_MOUTH_OPEN_Y', 'MouthOpenY', 'MouthOpen',
             'JawOpen', 'ParamJawOpen', '口開閉', '嘴张开和闭合', '嘴巴开合', '嘴部开合'),
    'form': ('ParamMouthForm', 'PARAM_MOUTH_FORM', 'MouthForm', '口変形', '嘴变形', '嘴形'),
    'width': ('ParamMouthSize', 'ParamMouthWidth', 'MouthPuckerWiden', 'MouthWidth', '嘴宽窄'),
    **{c: ('ParamMouth' + c, 'ParamVowel' + c, 'Vowel' + c, 'Mouth' + c, '口' + jp)
       for c, jp in zip('aiueo', 'あいうえお')},
}
FACE = frozenset(('ParamAngleX', 'ParamAngleY', 'ParamAngleZ', 'ParamEyeLOpen',
                  'ParamEyeROpen', 'ParamEyeBallX', 'ParamEyeBallY',
                  'ParamBodyAngleX', 'ParamBodyAngleZ', 'ParamBrowLY', 'ParamBrowRY',
                  'ParamEyeLSmile', 'ParamEyeRSmile', 'ParamCheekPuff'))


def _norm(name):
    return ''.join(c for c in name.casefold() if c.isalnum())


def _clamp(x, lo, hi, fallback=0.):
    if type(x) not in (float, int) or abs(x) > 1e15 or not math.isfinite(x):
        return fallback
    return min(hi, max(lo, x))


def _labels(root, file):
    if not isinstance(file, str) or not file:
        return {}
    try:
        path = (root / file).resolve(strict=True)
        if not path.is_relative_to(root) or path.stat().st_size > 4 << 20:
            return {}
        obj = json.loads(path.read_text('utf-8-sig'))
        return {p['Id']: p['Name'][:80] for p in obj['Parameters'] if isinstance(p, dict)
                and isinstance(p.get('Id'), str) and isinstance(p.get('Name'), str)}
    except (KeyError, ValueError, TypeError, OSError, RuntimeError):
        return {}


class MouthMap:
    """Positive channels go from rest to max. Form and width are bipolar."""

    @classmethod
    def load(cls, renderer, manifest):
        from drivers.live2d_runtime.native import validate_package
        path, obj = validate_package(str(manifest))
        refs = obj['FileReferences']
        labels = _labels(path.parent, refs.get('DisplayInfo'))
        ranges = {}
        for i, key in enumerate(renderer.parameter_ids):
            p = renderer._model.GetParameter(i)
            lo, hi, rest = float(p.min), float(p.max), float(p.default)
            if math.isfinite(lo) and math.isfinite(hi) and lo < hi and lo <= rest <= hi:
                ranges[key] = (lo, hi, rest)
        group = []
        for item in obj.get('Groups') or []:
            if (isinstance(item, dict) and item.get('Name') == 'LipSync'
                    and item.get('Target') == 'Parameter' and isinstance(item.get('Ids'), list)):
                group.extend(k for k in item['Ids'] if isinstance(k, str) and k in ranges)
        return cls(ranges, labels, group), path.parent / refs['Moc'].replace('\\', '/')

    def __init__(self, ranges, labels=None, group=()):
        self.ranges = ranges
        self.labels = labels or {}
        self.automatic = {}
        self.overrides = {}
        valid = {k for k in ranges if k not in FACE}
        by_id = {_norm(k): k for k in ranges if k in valid}
        names = {}
        for k, label in self.labels.items():
            if k in valid:
                names.setdefault(_norm(label), []).append(k)
        for role, aliases in ROLES.items():
            key = next((by_id[_norm(a)] for a in aliases if _norm(a) in by_id), None)
            if not key:
                key = next((names[_norm(a)][0] for a in aliases
                            if len(names.get(_norm(a), ())) == 1), None)
            if key and key not in self.automatic.values():
                self.automatic[role] = key
        # A multi-ID LipSync group can contain vowels or expression controls.
        # Never assign identical jaw motion to all of them.
        custom = [k for k in group if k in valid and k not in self.automatic.values()]
        if len(custom) == 1 and self.automatic.get('open') not in group:
            self.automatic['open'] = custom[0]
        self.mapping = self.automatic.copy()

    def configure(self, manual):
        if not isinstance(manual, dict) or any(
                role not in ROLES or not isinstance(k, str) or k in FACE or
                (k and k not in self.ranges) for role, k in manual.items()):
            raise ValueError('嘴部参数不可用，请重新选择')
        ids = [k for k in manual.values() if k]
        if len(set(ids)) != len(ids):
            raise ValueError('同一参数不能同时控制两种嘴型')
        merged = {r: k for r, k in self.automatic.items() if r not in manual and k not in ids}
        merged.update({r: k for r, k in manual.items() if k})
        self.overrides = dict(manual)
        self.mapping = merged

    def catalog(self):
        return [{'id': k, 'name': self.labels.get(k, ''), 'range': bounds}
                for k, bounds in self.ranges.items() if k not in FACE]

    def resolve(self, packet):
        opened = _clamp(packet.get('open'), 0., 1.)
        form = _clamp(packet.get('form'), -1., 1.)
        vowels = packet.get('vowels')
        a, i, u, e, o = ([_clamp(x, 0., 1.) for x in vowels]
                         if isinstance(vowels, list) and len(vowels) == 5 else [0.] * 5)
        # Keep residual vowel scores from leaving pursed lips on silence.
        act = min(1., 5. * opened)
        vals = {'open': opened, 'form': form,
                'width': act * (.34*i + .20*e - .44*u - .35*o),
                **{k: v * act for k, v in zip('aiueo', (a, i, u, e, o))}}
        result = {}
        for role, key in self.mapping.items():
            lo, hi, rest = self.ranges[key]
            v = vals[role]
            if role not in ('form', 'width') and rest == hi:
                rest = lo
            result[key] = rest + (hi - rest if v >= 0 else rest - lo) * v
        face = packet.get('face')
        if isinstance(face, dict):
            for k in FACE.intersection(face, self.ranges):
                result[k] = _clamp(face[k], *self.ranges[k])
        return result

    def probe(self, renderer, window, role='open'):
        """Hold SDK animation time fixed and compare 3 real pixel buffers.

        This tests a visible, reversible response. A custom user-selected ID
        still needs human confirmation that the response is in the mouth.
        """
        import numpy as np
        if role not in self.mapping:
            return {'state': 'missing', 'role': role}
        key = self.mapping[role]
        lo, hi, rest = self.ranges[key]
        model = renderer._model
        before = model.GetParameterValue(renderer.parameter_ids.index(key))

        def sample(value):
            window.clear()
            renderer.set_parameter(key, value)
            model.Draw()
            return window.read_frame().copy()

        try:
            neutral = sample(lo if rest == hi else rest)
            pose = sample(hi)
            closed = sample(lo if rest == hi else rest)
            def diff(frame):
                return np.max(np.abs(neutral.astype(np.int16) - frame), axis=2) > 6
            changed = diff(pose)
            ys, xs = np.nonzero(changed)
            count, residue = len(xs), int(diff(closed).sum())
            state = ('unstable' if residue > max(1, count * .05) else
                     'visible' if count >= 3 else 'no_change')
            return {'state': state, 'id': key, 'role': role, 'pixels': count, 'residual': residue,
                    'box': [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())] if count else []}
        finally:
            renderer.set_parameter(key, before)
