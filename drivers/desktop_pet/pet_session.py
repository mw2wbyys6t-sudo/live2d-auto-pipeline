"""Per-character local Cubism session. No network, microphone or model downloads."""
from __future__ import annotations

import ctypes
import json
import math
import os
from pathlib import Path
import time

from .mouth_map import MouthMap
from .desktop_controls import DesktopControls, constrain, monitor_bounds


def _read(path):
    try:
        if path.stat().st_size > 65536:
            return {}
        data = json.loads(path.read_bytes())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _put(path, value):
    temp = path.with_suffix('.new')
    try:
        temp.write_bytes(json.dumps(value, ensure_ascii=False, allow_nan=False).encode('utf8'))
        temp.replace(path)
        return True
    except OSError:
        return False


def _number(value, low, high, default):
    return min(high, max(low, value)) if type(value) in (int, float) and math.isfinite(value) else default


def _find(available, choices):
    names = {name.casefold(): name for name in available}
    return next((names[c.casefold()] for c in choices if c.casefold() in names), '')


def fit_view(bounds, width, height, probe):
    """Translate from the measured alpha bounds to the SDK's height-based NDC."""
    left, top, right, bottom = bounds
    scale = min(3.0, .88 * width * probe / max(1, right - left),
                .90 * height * probe / max(1, bottom - top))
    return (scale, (width - left - right) * scale / (height * probe),
            (top + bottom - height) * scale / (height * probe))


def _view_files(manifest):
    path = Path(manifest)
    name = path.name.removesuffix(".model3.json")
    return (path.with_name(name + ".studio-view.json"), path.with_name(name + ".moc3"))


def _rig_digest(rig):
    import hashlib
    if rig.is_symlink() or not rig.is_file() or rig.stat().st_size > 128 << 20:
        raise ValueError("模型文件无法校验")
    digest = hashlib.sha256()
    with rig.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def save_motion_view(manifest, check):
    """Persist only verified camera data in a newly built model directory."""
    if check.get("state") != "passed":
        return False
    try:
        path, rig = _view_files(manifest)
        data = dict(schema=1, model=_rig_digest(rig), scale=check["scale"],
                    offset=check["offset"], viewport=[556, 720])
        with path.open("x", encoding="utf8") as output:
            json.dump(data, output, allow_nan=False)
        return True
    except (OSError, ValueError, KeyError, TypeError):
        return False


def motion_view(manifest, width, height, rest):
    """Reject stale/invalid camera data. User zoom is applied separately."""
    try:
        path, rig = _view_files(manifest)
        if not path.is_file() or path.is_symlink():
            return rest
        data = _read(path)
        if (data.get("schema") != 1 or data.get("viewport") != [556, 720]
                or data.get("model") != _rig_digest(rig)):
            return rest
        scale = data["scale"]
        x, y = data["offset"]
        if not all(type(v) in (int, float) and math.isfinite(v) for v in (scale, x, y)):
            return rest
        if not (.35 * rest[0] <= scale <= 1.05 * rest[0] and max(abs(x), abs(y)) < 1.):
            return rest
        adjust = min(1., width * 720 / (height * 556))
        return scale * adjust, x * adjust, y * adjust
    except (OSError, TypeError, ValueError, KeyError, ZeroDivisionError):
        return rest


def hit(alpha, pos):
    x, y = pos
    return 0 <= x < alpha.shape[1] and 0 <= y < alpha.shape[0] and alpha[y, x] >= 16


def _fit(window, model):
    import numpy as np
    model.Update()
    for scale in (.48, .22, .10):
        model.SetScale(scale)
        model.SetOffset(0., 0.)
        window.clear()
        model.Draw()
        alpha = window.read_frame()[:, :, 3]
        yy, xx = np.nonzero(alpha >= 16)
        if not len(xx):
            continue
        box = (int(xx.min()), int(yy.min()), int(xx.max()) + 1, int(yy.max()) + 1)
        if box[0] > 0 and box[1] > 0 and box[2] < window.width and box[3] < window.height:
            return fit_view(box, window.width, window.height, scale)
    raise ValueError("无法从原生渲染结果定位完整角色，请检查贴图或模型画布")


class PetSession:
    def __init__(self, control, manifest, independent):
        self.root = Path(control) if independent and control else None
        self.name = Path(manifest).name.removesuffix('.model3.json')
        self.manifest = str(manifest)
        self.desktop = None
        self.options = _read(self.root / 'options.json') if self.root else {}
        self.last = {}
        self.last_sent = self.last_io = self.last_check = self.last_preview = 0.
        self.active_until = time.monotonic() + 2.
        self.visible = True
        self.hidden = self.blocked = self.through = self.reduced = False
        self.top = os.environ.get('PYGMALION_PET_TOPMOST', '1') != '0'
        self.through = os.environ.get('PYGMALION_PET_CLICK_THROUGH') == '1'
        self.gaze = (0., 0.)
        self.scale = 1.
        self.mouth_until = self.expression_until = self.preview_until = 0.
        self.mouth = 0.
        self._sent_us = None
        self._delay = None
        self.lips = None
        self._mouth_stamp = None
        self._packet = {}
        self._held_pose = {}
        self._pulse = 0.
        self._pulse_role = 'open'
        self.priority = {}
        self.state = 'idle'
        self.note = ''
        self.motions = []
        self.expressions = []
        self.last_action = ''
        self._lease = None
        self._cpu = time.process_time()
        self._wall = time.monotonic()
        self.idle_rate = 12
        self._last_pos = None
        self._last_pointer = None
        self._held = False

    def __enter__(self):
        if self.root:
            # An independent pet is single-instance per slot, including after a
            # workbench restart. The OS releases this lock even on a hard crash.
            import msvcrt
            self._lease = (self.root / 'running.lock').open('ab')
            try:
                msvcrt.locking(self._lease.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError:
                self._lease.close()
                raise RuntimeError('该角色已在运行')
            self._publish('loading')
        return self

    def __exit__(self, exc_type, exc, tb):
        if self.root:
            self._publish('error' if exc else 'stopped', error=str(exc)[:260] if exc else '')
            self._lease.close()
        return False

    def _publish(self, phase, **details):
        if self.root:
            self.last.update(details)
            self.last.update(pid=os.getpid(), phase=phase, model=self.manifest, timestamp=time.time())
            _put(self.root / 'status.json', self.last)

    def size(self):
        # Logical pet size is set at creation to preserve the GL/DIB dimensions.
        try:
            ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        except (AttributeError, OSError):
            pass
        height = int(_number(self.options.get('height'), 200, 1000, 500))
        return int(height * .8), height

    def attach(self, window, renderer):
        self.desktop = DesktopControls(window.hwnd, 'Pygmalion · ' + self.name, bool(self.root))
        rest = _fit(window, renderer._model)
        self._fit = motion_view(self.manifest, window.width, window.height, rest)
        self.motions = [k for k, v in (renderer._model.GetMotions() or {}).items() if v]
        self.expressions = list(renderer._model.GetExpressionIds() or [])
        self.last.update(motions=self.motions, expressions=self.expressions, tray=self.desktop.tray,
                         parameters=len(renderer.parameter_ids), fit=self._fit)
        if self.root:
            self.lips, rig = MouthMap.load(renderer, self.manifest)
            self.rig_key = _rig_digest(rig)
            saved = _read(self.root / 'mouth-map.json')
            if saved.get('rig') == self.rig_key:
                try:
                    self.lips.configure(saved.get('roles'))
                except ValueError as exc:
                    self.note = str(exc)
            _put(self.root / 'mouth-catalog.json',
                 {'rig': self.rig_key, 'items': self.lips.catalog()})
            self.last.update(mouth_map=self.lips.mapping, mouth_manual=self.lips.overrides,
                             rig=self.rig_key)
        self._apply(self.options, window, renderer)
        if self.lips:
            self._probe(window, renderer, 'open')
        saved = _read(self.root / 'position.json') if self.root else {}
        point = (int(_number(saved.get('x'), -100000, 100000, window._x)),
                 int(_number(saved.get('y'), -100000, 100000, window._y)))
        window.set_position(*constrain(point, (window.width, window.height), monitor_bounds(point=point)[1]))
        self._wall, self._cpu = time.monotonic(), time.process_time()

    def detach(self):
        if self.desktop:
            self.desktop.close()
            self.desktop = None

    def _probe(self, window, renderer, role):
        try:
            self.last['mouth_probe'] = self.lips.probe(renderer, window, role)
        except (KeyError, ValueError, RuntimeError):
            self.last['mouth_probe'] = {'state': 'error', 'role': role}

    def _apply(self, cmd, window, renderer):
        model = renderer._model
        if cmd.get('stop'):
            window._running = False
        for key, attr in (('topmost', 'top'), ('click_through', 'through'), ('visible', 'visible'),
                          ('reduce_motion', 'reduced')):
            if type(cmd.get(key)) is bool:
                setattr(self, attr, cmd[key])
        if self.root and not self.desktop.tray and (self.through or not self.visible):
            self.through = False
            self.visible = True
            self.note = '托盘不可用，已保留鼠标操作和可见窗口'
        if self.through:
            window._dragging = False
        if cmd is self.options or 'topmost' in cmd or 'click_through' in cmd:
            self.desktop.configure(self.top, self.through)
        if cmd is self.options or 'scale' in cmd:
            self.scale = _number(cmd.get('scale'), .45, 1.6, self.scale)
            scale, x, y = self._fit
            model.SetScale(scale * self.scale)
            model.SetOffset(x * self.scale, y * self.scale)
        if cmd is not self.options and self.root and any(
            key in cmd for key in ('avoid_fullscreen', 'fps', 'budget', 'topmost',
                                   'click_through', 'scale', 'reduce_motion', 'height')
        ):
            # Persist only explicit display choices. Never replay transient
            # mouth, motion, hide or stop commands when Windows signs in.
            options = dict(self.options, topmost=self.top, click_through=self.through,
                           scale=self.scale, reduce_motion=self.reduced)
            for key, low, high in (('fps', 12, 60), ('height', 200, 1000), ('budget', 2, 30)):
                if key in cmd and (value := _number(cmd[key], low, high, None)) is not None:
                    options[key] = value
            if type(cmd.get('avoid_fullscreen')) is bool:
                options['avoid_fullscreen'] = cmd['avoid_fullscreen']
            if options != self.options:
                self.options = options
                if not _put(self.root / 'options.json', options):
                    self.note = '已应用本次更改，无法保存下次启动设置'
        now = time.monotonic()
        if self.lips and 'mouth_map' in cmd and cmd.get('rig') == self.rig_key:
            try:
                self.lips.configure(cmd['mouth_map'])
                self.last.update(mouth_map=self.lips.mapping, mouth_manual=self.lips.overrides)
                self.note = '' if _put(self.root / 'mouth-map.json',
                    {'roles': self.lips.overrides, 'rig': self.rig_key}) else '本次已应用，保存映射失败'
                self._probe(window, renderer, 'open')
            except ValueError as exc:
                self.note = str(exc)
        if self.lips and isinstance(cmd.get('mouth_test'), str):
            self._pulse_role = cmd['mouth_test']
            self._probe(window, renderer, self._pulse_role)
            self._pulse = now if self._pulse_role in self.lips.mapping else 0.
        if 'mouth' in cmd:
            self._packet = {'open': cmd['mouth']}
            self.mouth = _number(cmd['mouth'], 0., 1., 0.)
            self.mouth_until = now + .24
        emotion = cmd.get('emotion', '')
        if not isinstance(emotion, str):
            return
        candidates = {'happy': ('happy', 'smile', 'excited'), 'smile': ('smile', 'happy'),
                      'sad': ('sad', 'crying'), 'shy': ('shy', 'embarrassed'),
                      'surprised': ('surprised', 'excited'), 'angry': ('angry', 'annoyed')}
        expression = cmd.get('expression') or _find(self.expressions, candidates.get(emotion, (emotion,)))
        if expression and expression in self.expressions:
            model.SetExpression(expression)
            self.expression_until = now + 3.5
            self.last['expression'] = expression
        if emotion == 'neutral':
            self.expression_until = 0.
            model.ResetExpression()
            self.last['expression'] = ''
        motion = cmd.get('motion')
        if not motion and emotion and not self.reduced:
            motion = _find(self.motions, ('wave', 'cheer', 'nod') if emotion in ('happy', 'smile') else ('nod', 'look'))
        if motion and motion in self.motions:
            renderer.start_motion(motion, 0)
            self.last['motion'] = motion
            self.active_until = now + 5.
        if 'seq' in cmd:
            self.last_action = cmd['seq']
        if cmd.get('reset_position'):
            area = monitor_bounds(window.hwnd)[1]
            window.set_position(area[2] - window.width - 12, area[3] - window.height - 12)

    def events(self, window, renderer):
        import pygame
        desktop = self.desktop
        menu = desktop.pending == 'menu'
        if desktop.pending == 'show':
            self.visible = True
        desktop.pending = None
        for event in pygame.event.get():
            if event.type == pygame.QUIT or (event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE):
                window._running = False
            elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                if window._dragging and self._held:
                    self._apply({'emotion': 'happy'}, window, renderer)
                window._dragging = self._held = False
            elif self.through or self.hidden:
                continue
            elif event.type == pygame.MOUSEBUTTONDOWN and hit(window._dib_np[:, :, 3], event.pos):
                if event.button == 1:
                    window._dragging = self._held = True
                    window._drag_offset = event.pos
                elif event.button == 3:
                    menu = True
            elif event.type == pygame.MOUSEMOTION and window._dragging:
                if math.dist(event.pos, window._drag_offset) > 4:
                    self._held = False
            elif event.type == pygame.MOUSEWHEEL:
                self._apply({'scale': self.scale * 1.075 ** max(-5, min(5, event.y))}, window, renderer)
                self.active_until = time.monotonic() + 2.
        if menu:
            cmd = desktop.menu(self.visible, self.top, self.through, self.motions, self.expressions)
            self._apply(cmd, window, renderer)

    def sleeping(self, window, renderer, now, count):
        if self.root and now - self.last_io > .035:
            self.last_io = now
            action = self.root / 'action.json'
            if action.exists():
                cmd = _read(action)
                if cmd and cmd.get('seq') != self.last_action:
                    self._apply(cmd, window, renderer)
            request = self.root / 'watch'
            if _fresh(request, 1.25):
                self.preview_until = now + .1
        if self.root:
            # Do not re-arm an old packet on every polling tick. An explicit
            # stop or a stalled producer releases all channels, including eyes.
            mouth = self.root / 'mouth.json'
            try:
                stamp = mouth.stat().st_mtime_ns
                if stamp != self._mouth_stamp:
                    age = time.time() - stamp / 1e9
                    self._mouth_stamp = stamp
                    value = _read(mouth) if -.05 <= age <= .22 else {}
                    if value.get('active', True) is True and 'open' in value:
                        self._packet = value
                        self._sent_us = value.get('sent_us')
                        self.mouth = _number(value['open'], 0., 1., 0.)
                        self.mouth_until = now + .22 - max(0., age)
                    else:
                        self.mouth_until = 0.
            except OSError:
                pass
        if now - self.last_check > .6:
            self.last_check = now
            self.blocked = bool(self.root and self.options.get('avoid_fullscreen', True)
                                and self.desktop.fullscreen())
        hidden = count > 0 and (not self.visible or self.blocked)
        if hidden != self.hidden:
            self.desktop.show(not hidden)
            self.hidden = hidden
            window._dragging = self._held = False
        if hidden:
            self.heartbeat(window, now, count)
        return hidden

    def _drive_lips(self, now):
        if not self.lips:
            return {}
        current = {}
        if now < self.mouth_until:
            current = self.lips.resolve(self._packet)
        if self._pulse:
            t = min(1., (now - self._pulse) / 1.6)
            v = math.sin(math.pi * t) ** 2
            key = self.lips.mapping.get(self._pulse_role)
            if key:
                lo, hi, rest = self.lips.ranges[key]
                base = lo if rest == hi else rest
                current[key] = base + (hi - base) * v
            if t >= 1.:
                self._pulse = 0.
        self.last['mouth'] = self.mouth if now < self.mouth_until else 0.
        # Reset only the channels we owned, once. Do not pin an idle mouth
        # over a native expression or motion on following frames.
        reset = {k: self.lips.ranges[k][2] for k in self._held_pose.keys() - current.keys()}
        self._held_pose = current
        if reset:
            self.last_sent = 0.
        return {**reset, **current}

    def drive(self, window, renderer, action, now):
        if self.expression_until and now > self.expression_until:
            renderer._model.ResetExpression()
            self.expression_until = 0.
            self.last['expression'] = ''
        cursor = self.desktop.cursor()
        if self._last_pointer and math.dist(cursor, self._last_pointer) > 3 and not self.through:
            self.active_until = max(self.active_until, now + 1.2)
        self._last_pointer = cursor
        self.state = action.state if action else 'idle'
        if action is None and window._dragging and not self.through:
            # The legacy pure rendering path has no behavior runtime to drag it.
            self.state = 'drag'
            window.set_position(cursor[0] - window._drag_offset[0], cursor[1] - window._drag_offset[1])
        if self.state == 'drag':
            self.active_until = now + 1.
        elif self.state != 'pickup' and self._last_pos != (window._x, window._y):
            point = window._x, window._y
            size = window.width, window.height
            bounds = monitor_bounds(window.hwnd)[1]
            safe = constrain(point, size, bounds)
            if safe != point:
                window.set_position(*safe)
        smooth = .18
        gx = (cursor[0] - window._x) / window.width * 2 - 1
        gy = 1 - (cursor[1] - window._y) / window.height * 2
        if self.reduced or self.through or now - self.active_until > 4:
            gx = gy = 0.
        self.gaze = tuple((1 - smooth) * old + smooth * max(-1., min(1., val))
                          for old, val in zip(self.gaze, (gx, gy)))
        x, y = self.gaze
        # SDK Update applies native motion curves, blinks, expressions and physics.
        # Avoid writing neutral values over active clips or unsupported parameters.
        params = {}
        if renderer._model.IsMotionFinished():
            sway = 0. if self.reduced else math.sin(now * .81) * 4.
            params.update(ParamAngleX=12*x + sway, ParamAngleY=9*y,
                          ParamAngleZ=5. if self.state == 'drag' else -1.7*x,
                          ParamEyeBallX=.75*x, ParamEyeBallY=.65*y)
        self.priority = self._drive_lips(now)
        params.update(self.priority)
        if now - self._wall >= 2.:
            used = 100. * (time.process_time() - self._cpu) / (now - self._wall)
            self._wall, self._cpu = now, time.process_time()
            target = _number(self.options.get('budget'), 2, 30, 10)
            if now > self.active_until:
                self.idle_rate = min(18, max(5, self.idle_rate + (1 if used < target else -2)))
        active = now <= self.active_until or self.mouth_until > now or bool(self._pulse)
        fps = int(_number(self.options.get('fps'), 12, 60, 30))
        window._fps = min(fps, (24 if active else 6) if self.reduced else (fps if active else self.idle_rate))
        return params

    def _record_latency(self):
        sent = self._sent_us
        self._sent_us = None
        if type(sent) is int:
            elapsed = (time.time_ns() // 1000 - sent) / 1000.
            if 0. <= elapsed <= 1000.:
                self._delay = elapsed if self._delay is None else .82 * self._delay + .18 * elapsed
                self.last['frame_ms'] = round(elapsed, 2)
                self.last['mean_frame_ms'] = round(self._delay, 2)
                self.last['sent_us'] = sent

    def heartbeat(self, window, now, count):
        if not self.root:
            return
        self._record_latency()
        live = now < self.mouth_until or bool(self._pulse)
        interval = 1. / 36. if live else .125
        if now < self.preview_until and not self.hidden and now - self.last_preview >= interval:
            # Premultiplied BGRA is consumed as such by egui. No conversion or
            # disk traffic when nobody is viewing the selected pet's live frame.
            self.last_preview = now
            temp = self.root / 'preview.tmp'
            try:
                temp.write_bytes(window._dib_np.tobytes())
                temp.replace(self.root / 'preview.bgra')
                self.last['preview'] = count
            except OSError:
                pass
        if now - self.last_sent < (interval if now < self.preview_until else .65) and self.last.get('ack') == self.last_action:
            return
        self.last_sent = now
        pos = window._x, window._y
        if not window._dragging and self._last_pos != pos:
            if _put(self.root / 'position.json', {'x': pos[0], 'y': pos[1]}):
                self._last_pos = pos
        self._publish('hidden' if self.hidden else 'ready', frames=count, state=self.state,
                      width=window.width, height=window.height, fps=0 if self.hidden else window._fps,
                      topmost=self.top, click_through=self.through, visible=self.visible,
                      blocked=self.blocked, scale=self.scale, ack=self.last_action, note=self.note)


def _fresh(path, age):
    try:
        return 0 <= time.time() - path.stat().st_mtime < age
    except OSError:
        return False
