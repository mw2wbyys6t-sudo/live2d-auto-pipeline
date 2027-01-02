"""Windows native OpenGL pet window with per-pixel alpha transparency.

The window is ``WS_EX_LAYERED`` and every frame is delivered with
``UpdateLayeredWindow(..., ULW_ALPHA)``: after drawing, the GL back buffer
(pre-multiplied RGBA, cleared to (0,0,0,0), blended with
``GL_ONE, GL_ONE_MINUS_SRC_ALPHA``) is read back with ``glReadPixels`` into a
top-down 32-bpp DIB section and handed to DWM as the window content. Because
alpha is supplied per pixel — including antialiased silhouette edges — the
character composites cleanly against the desktop with no magenta color-key
fringe. No color key, no PNG simulation, no visible GL surface.
"""
import ctypes
import json
import math
import os
import sys
import threading
import time

from core.logger import get_logger
from drivers.desktop_pet.window import DesktopPetWindow

log = get_logger("pet_native")

# 无人脸数据时回落到中性姿势的参数（ParamAngleX 由待机正弦驱动，不在此列）。
# 数值采用跟踪器的中性约定（ParamMouthForm/ParamBrow* 的 0.5），避免面捕
# 接管与释放之间出现跳变。
_NEUTRAL_PARAMS = {
    "ParamAngleY": 0.0, "ParamAngleZ": 0.0,
    "ParamBodyAngleX": 0.0, "ParamBodyAngleY": 0.0,
    "ParamEyeLOpen": 1.0, "ParamEyeROpen": 1.0,
    "ParamEyeBallX": 0.0, "ParamEyeBallY": 0.0,
    "ParamMouthOpenY": 0.0, "ParamMouthForm": 0.5,
    "ParamBrowLY": 0.5, "ParamBrowRY": 0.5,
    "ParamCheek": 0.0, "ParamBreath": 0.5,
}

# 待机摆动幅度（度）——无面捕时的原有行为
_IDLE_ANGLE_X_SWING = 20.0


def _apply_params(renderer, params):
    """把一帧面捕参数写入模型；无可用人脸数据时回落到待机摆动。

    renderer.set_parameter 会对越界/非有限值抛错，逐参数兜住以免中断渲染循环。
    """
    if params:
        items = params.items()
    else:
        items = _idle_items(renderer)
    for name, value in items:
        if name not in renderer.parameter_ids:
            continue
        try:
            renderer.set_parameter(name, value)
        except (KeyError, ValueError, RuntimeError):
            continue


def _idle_items(renderer):
    """无面捕时的待机参数：AngleX 正弦摆动，其余回中。"""
    items = []
    if "ParamAngleX" in renderer.parameter_ids:
        items.append(("ParamAngleX", math.sin(time.monotonic()) * _IDLE_ANGLE_X_SWING))
    items.extend(_NEUTRAL_PARAMS.items())
    return items


class _ParamFeed:
    """从 stdin 读取后端转发的面捕参数（JSON Lines）。

    后端只在检测到人脸时才推送，因此超过 STALE_SECONDS 未更新即视为
    「画面中无人脸」，渲染循环随之回落到待机动画。
    """

    STALE_SECONDS = 0.5

    def __init__(self, stream=None):
        self._stream = stream if stream is not None else sys.stdin
        self._lock = threading.Lock()
        self._params = None
        self._updated = 0.0

    def start(self):
        if self._stream is None:
            return
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        try:
            while True:
                # 显式 readline：管道语义下逐行即到即取，不走迭代器预读缓冲
                line = self._stream.readline()
                if not line:
                    break
                line = line.strip()
                if not line:
                    continue
                try:
                    payload = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(payload, dict):
                    continue
                raw = payload.get("live2d_params")
                if not isinstance(raw, dict):
                    continue
                clean = {
                    name: float(value)
                    for name, value in raw.items()
                    if isinstance(name, str) and isinstance(value, (int, float))
                    and not isinstance(value, bool)
                }
                if clean:
                    with self._lock:
                        self._params = clean
                        self._updated = time.monotonic()
        except Exception:
            # stdin 关闭（后端退出/桌宠被回收）即正常结束
            return

    def latest(self):
        """返回最近一帧参数；无数据或已过期则返回 None。"""
        with self._lock:
            params = self._params
            age = time.monotonic() - self._updated
        if params is None or age > self.STALE_SECONDS:
            return None
        return params


class _BLENDFUNCTION(ctypes.Structure):
    _fields_ = [('BlendOp', ctypes.c_ubyte), ('BlendFlags', ctypes.c_ubyte),
                ('SourceConstantAlpha', ctypes.c_ubyte),
                ('AlphaFormat', ctypes.c_ubyte)]


class _POINT(ctypes.Structure):
    _fields_ = [('x', ctypes.c_long), ('y', ctypes.c_long)]


class _SIZE(ctypes.Structure):
    _fields_ = [('cx', ctypes.c_long), ('cy', ctypes.c_long)]


class _PIXELFORMATDESCRIPTOR(ctypes.Structure):
    _fields_ = [('nSize', ctypes.c_uint16), ('nVersion', ctypes.c_uint16),
                ('dwFlags', ctypes.c_uint32), ('iPixelType', ctypes.c_ubyte),
                ('cColorBits', ctypes.c_ubyte), ('cRedBits', ctypes.c_ubyte),
                ('cRedShift', ctypes.c_ubyte), ('cGreenBits', ctypes.c_ubyte),
                ('cGreenShift', ctypes.c_ubyte), ('cBlueBits', ctypes.c_ubyte),
                ('cBlueShift', ctypes.c_ubyte), ('cAlphaBits', ctypes.c_ubyte),
                ('cAlphaShift', ctypes.c_ubyte), ('cAccumBits', ctypes.c_ubyte),
                ('cAccumRedBits', ctypes.c_ubyte), ('cAccumGreenBits', ctypes.c_ubyte),
                ('cAccumBlueBits', ctypes.c_ubyte), ('cAccumAlphaBits', ctypes.c_ubyte),
                ('cDepthBits', ctypes.c_ubyte), ('cStencilBits', ctypes.c_ubyte),
                ('cAuxBuffers', ctypes.c_ubyte), ('iLayerType', ctypes.c_ubyte),
                ('bReserved', ctypes.c_ubyte), ('dwLayerMask', ctypes.c_uint32),
                ('dwVisibleMask', ctypes.c_uint32), ('dwDamageMask', ctypes.c_uint32)]


class _BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [('biSize', ctypes.c_uint32), ('biWidth', ctypes.c_int32),
                ('biHeight', ctypes.c_int32), ('biPlanes', ctypes.c_uint16),
                ('biBitCount', ctypes.c_uint16), ('biCompression', ctypes.c_uint32),
                ('biSizeImage', ctypes.c_uint32), ('biXPelsPerMeter', ctypes.c_int32),
                ('biYPelsPerMeter', ctypes.c_int32), ('biClrUsed', ctypes.c_uint32),
                ('biClrImportant', ctypes.c_uint32)]


class _BITMAPINFO(ctypes.Structure):
    _fields_ = [('bmiHeader', _BITMAPINFOHEADER),
                ('bmiColors', ctypes.c_uint32 * 3)]


class NativePetWindow(DesktopPetWindow):
    def show(self):
        if os.name != 'nt':
            raise RuntimeError('Native transparent pet currently supports Windows only')
        import pygame
        pygame.display.init()
        os.environ['SDL_VIDEO_WINDOW_POS'] = f'{self._x},{self._y}'
        pygame.display.gl_set_attribute(pygame.GL_ALPHA_SIZE, 8)
        pygame.display.gl_set_attribute(pygame.GL_CONTEXT_PROFILE_MASK,
                                        pygame.GL_CONTEXT_PROFILE_COMPATIBILITY)
        self._screen = pygame.display.set_mode((self.width, self.height),
                        pygame.OPENGL | pygame.DOUBLEBUF | pygame.NOFRAME)
        self._clock = pygame.time.Clock()
        self.hwnd = pygame.display.get_wm_info()['window']
        user32 = ctypes.WinDLL('user32', use_last_error=True)
        from ctypes import wintypes as w
        get_style = user32.GetWindowLongPtrW
        get_style.argtypes = [w.HWND, ctypes.c_int]; get_style.restype = ctypes.c_ssize_t
        set_style = user32.SetWindowLongPtrW
        set_style.argtypes = [w.HWND, ctypes.c_int, ctypes.c_ssize_t]; set_style.restype = ctypes.c_ssize_t
        ex_style = (get_style(self.hwnd, -20) | 0x80000 | 0x80) & ~0x40000
        if os.environ.get('PYGMALION_PET_CLICK_THROUGH') == '1':
            ex_style |= 0x20  # WS_EX_TRANSPARENT
        set_style(self.hwnd, -20, ex_style)
        # 后加 WS_EX_LAYERED 必须触发一次帧变更，否则 DWM 只把窗口变透明、
        # 不会开始合成 UpdateLayeredWindow 送去的 DIB。
        set_pos = user32.SetWindowPos
        set_pos.argtypes = [w.HWND, w.HWND, ctypes.c_int, ctypes.c_int,
                            ctypes.c_int, ctypes.c_int, w.UINT]
        set_pos(self.hwnd, None, 0, 0, 0, 0,
                0x0001 | 0x0002 | 0x0004 | 0x0020)  # NOSIZE|NOMOVE|NOZORDER|FRAMECHANGED
        self._gl = __import__('OpenGL.GL', fromlist=['GL'])
        self._gl.glEnable(self._gl.GL_BLEND)
        self._gl.glBlendFunc(self._gl.GL_ONE, self._gl.GL_ONE_MINUS_SRC_ALPHA)
        self._setup_layered_presentation(user32, w)
        self._running = self._visible = True
        if os.environ.get('PYGMALION_PET_TOPMOST', '1') != '0':
            self._set_always_on_top()

    def _setup_layered_presentation(self, user32, wintypes):
        """校验 GL 像素格式带 8 位 alpha，并建好每帧 ULW 供帧所需的 DIB 资源。

        WS_EX_LAYERED 窗口一旦收到过带 DIB 的 ``UpdateLayeredWindow`` 调用，
        其可见内容就完全由该 DIB 决定——GL 前台缓冲不再被 DWM 合成，所以
        必须每帧把回读像素喂给 ULW（见 ``present``），一次性空源激活只会让
        窗口变成「等帧」状态而永远不可见。
        """
        import numpy as np
        gdi32 = ctypes.WinDLL('gdi32', use_last_error=True)
        get_dc = user32.GetDC
        get_dc.argtypes = [wintypes.HWND]
        get_dc.restype = wintypes.HDC
        release_dc = user32.ReleaseDC
        release_dc.argtypes = [wintypes.HWND, wintypes.HDC]
        release_dc.restype = ctypes.c_int
        describe_pixel_format = gdi32.DescribePixelFormat
        describe_pixel_format.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_uint32,
                                          ctypes.POINTER(_PIXELFORMATDESCRIPTOR)]
        describe_pixel_format.restype = ctypes.c_int
        dc = get_dc(self.hwnd)
        if not dc:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            descriptor = _PIXELFORMATDESCRIPTOR()
            gdi32.GetPixelFormat.argtypes = [wintypes.HDC]
            pixel_format = describe_pixel_format(dc, gdi32.GetPixelFormat(dc), ctypes.sizeof(descriptor),
                                                 ctypes.byref(descriptor))
            if not pixel_format:
                raise ctypes.WinError(ctypes.get_last_error())
            if descriptor.cAlphaBits < 8:
                raise RuntimeError('OpenGL window pixel format has no 8-bit alpha channel')
        finally:
            release_dc(self.hwnd, dc)

        create_dc = gdi32.CreateCompatibleDC
        create_dc.argtypes = [ctypes.c_void_p]
        create_dc.restype = wintypes.HDC
        create_dib = gdi32.CreateDIBSection
        create_dib.argtypes = [wintypes.HDC, ctypes.POINTER(_BITMAPINFO),
                               ctypes.c_uint32, ctypes.POINTER(ctypes.c_void_p),
                               ctypes.c_void_p, ctypes.c_uint32]
        create_dib.restype = ctypes.c_void_p
        select_object = gdi32.SelectObject
        select_object.argtypes = [wintypes.HDC, ctypes.c_void_p]
        select_object.restype = ctypes.c_void_p
        screen_dc = get_dc(None)
        try:
            mem_dc = create_dc(screen_dc)
        finally:
            release_dc(None, screen_dc)
        if not mem_dc:
            raise ctypes.WinError(ctypes.get_last_error())
        info = _BITMAPINFO()
        info.bmiHeader.biSize = ctypes.sizeof(_BITMAPINFOHEADER)
        info.bmiHeader.biWidth = self.width
        info.bmiHeader.biHeight = -self.height  # 负值 = top-down，行序与屏幕一致
        info.bmiHeader.biPlanes = 1
        info.bmiHeader.biBitCount = 32
        info.bmiHeader.biCompression = 0  # BI_RGB
        bits = ctypes.c_void_p()
        dib = create_dib(mem_dc, ctypes.byref(info), 0, ctypes.byref(bits), None, 0)
        if not dib:
            gdi32.DeleteDC(mem_dc)
            raise ctypes.WinError(ctypes.get_last_error())
        nbytes = self.width * self.height * 4
        self._mem_dc = mem_dc
        gdi32.DeleteDC.argtypes = [wintypes.HDC]
        gdi32.DeleteObject.argtypes = [ctypes.c_void_p]
        self._dib = dib
        self._old_bmp = select_object(mem_dc, dib)
        self._gdi32 = gdi32
        self._select_object = select_object
        self._dib_np = np.frombuffer(
            (ctypes.c_ubyte * nbytes).from_address(bits.value),
            dtype=np.uint8).reshape(self.height, self.width, 4)
        self._read_buf = (ctypes.c_ubyte * nbytes)()
        self._read_np = np.frombuffer(self._read_buf,
                                      dtype=np.uint8).reshape(self.height, self.width, 4)
        update = user32.UpdateLayeredWindow
        update.argtypes = [wintypes.HWND, wintypes.HDC, ctypes.POINTER(_POINT),
                           ctypes.POINTER(_SIZE), wintypes.HDC, ctypes.POINTER(_POINT),
                           wintypes.COLORREF, ctypes.POINTER(_BLENDFUNCTION),
                           ctypes.c_uint32]
        update.restype = wintypes.BOOL
        get_rect = user32.GetWindowRect
        get_rect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
        get_rect.restype = wintypes.BOOL
        self._update_layered = update
        self._get_window_rect = get_rect
        # AC_SRC_OVER + AC_SRC_ALPHA：DIB 里的 alpha 已是 GL 预混合结果
        self._blend = _BLENDFUNCTION(0, 0, 255, 1)
        self._dib_size = _SIZE(self.width, self.height)
        self._wintypes = wintypes
        self._read_format = None
        self._present_count = 0

    def read_frame(self):
        """Cache the pixel format, never the pixels of the previous frame."""
        gl = self._gl
        buf = ctypes.byref(self._read_buf)
        if self._read_format != 0x1908:
            try:
                gl.glReadPixels(0, 0, self.width, self.height,
                                getattr(gl, 'GL_BGRA', 0x80E1), gl.GL_UNSIGNED_BYTE, buf)
                if self._read_format is None:
                    self._read_format = 0x80E1 if gl.glGetError() in (None, 0) else 0x1908
            except Exception:
                if self._read_format is not None:
                    raise
                self._read_format = 0x1908
        if self._read_format == 0x1908:
            gl.glReadPixels(0, 0, self.width, self.height, gl.GL_RGBA,
                            gl.GL_UNSIGNED_BYTE, buf)
            self._read_np[...] = self._read_np[..., [2, 1, 0, 3]]  # RGBA→BGRA
        self._dib_np[:] = self._read_np[::-1]  # GL 自底向上 → 屏幕自顶向下
        return self._dib_np

    def present(self, *, pace=True):
        """回读 GL 后台缓冲 → 拷进 top-down DIB → UpdateLayeredWindow 供帧。"""
        self.read_frame()
        self._present_count += 1
        dump_dir = os.environ.get('NATIVE_PET_DEBUG_DUMP')
        if dump_dir and os.path.isdir(dump_dir) and self._present_count % 10 == 0:
            import numpy as np
            from PIL import Image
            top = np.ascontiguousarray(self._dib_np)
            Image.fromarray(top[..., [2, 1, 0, 3]], 'RGBA').save(
                os.path.join(dump_dir, f'present_{self._present_count}.png'))
        rect = self._wintypes.RECT()
        if not self._get_window_rect(self.hwnd, ctypes.byref(rect)):
            raise ctypes.WinError(ctypes.get_last_error())
        dst = _POINT(int(rect.left), int(rect.top))
        src = _POINT(0, 0)
        if not self._update_layered(self.hwnd, None, ctypes.byref(dst),
                                    ctypes.byref(self._dib_size), self._mem_dc,
                                    ctypes.byref(src), 0, ctypes.byref(self._blend), 2):
            raise ctypes.WinError(ctypes.get_last_error())
        if pace and self._clock:
            self._clock.tick(self._fps)

    def close(self):
        mem_dc = getattr(self, '_mem_dc', None)
        if mem_dc:
            try:
                if getattr(self, '_old_bmp', None) is not None:
                    self._select_object(mem_dc, self._old_bmp)
                if getattr(self, '_dib', None):
                    self._gdi32.DeleteObject(self._dib)
                self._gdi32.DeleteDC(mem_dc)
            except Exception:
                pass
        self._mem_dc = self._dib = None
        super().close()

    def clear(self):
        self._gl.glClearColor(0, 0, 0, 0)
        self._gl.glClear(self._gl.GL_COLOR_BUFFER_BIT)

    def set_position(self, x, y):
        self._x = self._target_x = x
        self._y = self._target_y = y
        from ctypes import wintypes as w
        move = ctypes.windll.user32.SetWindowPos
        move.argtypes = [w.HWND, w.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, w.UINT]
        if not move(self.hwnd, None, x, y, 0, 0, 0x0001 | 0x0004 | 0x0010):
            raise ctypes.WinError()


def _build_behavior_runtime(window):
    """构造行为适配层（拖拽 / 坐靠窗口 / 下落）。

    任何依赖缺失都返回 None：桌宠照常渲染，只是没有交互。行为层默认不启用，
    需要显式 ``--behavior``，因为它依赖真实桌面输入，无法在无桌面环境验证。
    """
    try:
        from ctypes import wintypes

        from drivers.desktop_pet.behavior import BehaviorConfig, PetBehavior, Rect
        from drivers.desktop_pet.behavior_runtime import BehaviorRuntime, RuntimeConfig
        from drivers.desktop_pet.window_probe import foreground_window_rect

        user32 = ctypes.WinDLL('user32', use_last_error=True)

        def cursor():
            point = wintypes.POINT()
            user32.GetCursorPos(ctypes.byref(point))
            return int(point.x), int(point.y)

        def button_down():
            # VK_LBUTTON；高位表示当前按下。
            # Never turn an unrelated desktop press into a drag.
            return bool(window._dragging) and bool(user32.GetAsyncKeyState(0x01) & 0x8000)

        def screen():
            from drivers.desktop_pet.desktop_controls import monitor_bounds
            return Rect(*monitor_bounds(window.hwnd)[1])

        def window_rect():
            box = wintypes.RECT()
            user32.GetWindowRect(window.hwnd, ctypes.byref(box))
            return Rect(int(box.left), int(box.top), int(box.right), int(box.bottom))

        def probe():
            # 排除桌宠自己的窗口，否则它会坐到自己身上。
            return foreground_window_rect(exclude_hwnd=window.hwnd)

        return BehaviorRuntime(
            RuntimeConfig(width=window.width, height=window.height),
            PetBehavior(BehaviorConfig()),
            mouse_position=cursor,
            mouse_down=button_down,
            probe_window=probe,
            screen_rect=screen,
            move_window=window.set_position,
            window_rect=window_rect,
        )
    except Exception as exc:
        log.warning(f'行为层不可用，桌宠将保持纯渲染: {exc}')
        return None


def run(manifest, frames=0, expected_sha256=None, on_ready=None, behavior=False,
        studio_control=None, independent=False):
    from drivers.desktop_pet.pet_session import PetSession
    with PetSession(studio_control, manifest, independent) as session:
        return _run(session, manifest, frames, expected_sha256, on_ready, behavior, studio_control)


def _run(session, manifest, frames, expected_sha256, on_ready, behavior, studio_control):
    from drivers.live2d_runtime.studio_control import StudioControl
    control = StudioControl(studio_control)
    from drivers.live2d_runtime.native import CubismRenderer, validate_package, package_sha256
    import live2d.v3 as sdk
    validate_package(manifest)
    digest = package_sha256(manifest)
    if expected_sha256 and digest != expected_sha256:
        raise RuntimeError('Model changed after verification; launch rejected')
    window = NativePetWindow(*session.size())
    renderer = CubismRenderer(window.width, window.height)
    # 面捕参数来自后端 stdin 管道（JSON Lines）；后端未接入时该 feed 始终为空。
    feed = _ParamFeed()
    initialized = gl_ready = False
    count = 0
    runtime = None
    last_tick = time.monotonic()
    try:
        window.show()
        sdk.init(); initialized = True
        sdk.glInit(); gl_ready = True
        renderer.load_model(manifest)
        session.attach(window, renderer)
        feed.start()
        runtime = _build_behavior_runtime(window) if behavior else None
        while window.is_running() and not control.stopped():
            session.events(window, renderer)
            if not window.is_running(): break
            now = time.monotonic()
            if session.sleeping(window, renderer, now, count) and not frames:
                last_tick = now
                time.sleep(.12)
                continue
            action = None
            if runtime is not None:
                try:
                    action = runtime.step(min(.15, max(0.0, now - last_tick)))
                except Exception as exc:
                    # 行为层出错只停用交互，不能让桌宠整体退出——后端在等 ready。
                    log.warning(f'行为层异常，已停用交互: {exc}')
                    runtime = None
            last_tick = now
            # 先写入参数再 Update/Draw，模型当帧即反映面捕姿态
            params = session.drive(window, renderer, action, now)
            params.update(feed.latest() or {})
            params.update(control.latest())
            if params:
                _apply_params(renderer, params)
            renderer._model.Update()
            # Motion, expression and auto blink run in Update. Reapply only
            # explicitly owned channels immediately before drawing the frame.
            if session.priority:
                _apply_params(renderer, session.priority)
            window.clear()
            renderer._model.Draw()
            renderer.frames_drawn += 1
            window.present(pace=False)
            count += 1
            if count == 1 and on_ready:
                if package_sha256(manifest) != digest:
                    raise RuntimeError('Model changed while loading')
                on_ready({'event': 'ready', 'pid': os.getpid(), 'frames_drawn': count,
                          'package_sha256': digest, 'transparency': 'windows_per_pixel_alpha',
                          'visual_desktop_verified': False})
            # Publish the actual submission before the frame limiter sleeps.
            # Including the limiter would report a full frame of artificial delay.
            session.heartbeat(window, time.monotonic(), count)
            if frames and count >= frames: break
            if window._clock:
                window._clock.tick(window._fps)
        return {'frames_drawn': count, 'transparency': 'windows_per_pixel_alpha', 'visual_desktop_verified': False}
    finally:
        session.detach()
        renderer.close()
        if gl_ready: sdk.glRelease()
        if initialized: sdk.dispose()
        window.close()


if __name__ == '__main__':
    import argparse
    import json
    parser = argparse.ArgumentParser()
    parser.add_argument('manifest')
    parser.add_argument('--frames', type=int, default=0)
    parser.add_argument('--expected-sha256')
    parser.add_argument('--behavior', action='store_true',
                        help='启用桌宠交互（拖拽/坐靠窗口/下落）；默认关闭')
    parser.add_argument('--studio-control')
    parser.add_argument('--independent', action='store_true',
                        help='Use an isolated persistent desktop session with native controls')
    parser.add_argument('--topmost', dest='topmost', action='store_true', default=True)
    parser.add_argument('--no-topmost', dest='topmost', action='store_false')
    parser.add_argument('--click-through', action='store_true', default=False,
                        help='启用窗口鼠标穿透（Windows WS_EX_TRANSPARENT）')
    args = parser.parse_args()
    if args.frames < 0: parser.error('--frames must be non-negative')
    if args.click_through:
        os.environ['PYGMALION_PET_CLICK_THROUGH'] = '1'
    if not args.topmost:
        os.environ['PYGMALION_PET_TOPMOST'] = '0'
    def ready(report):
        print('LIVE2D_PET=' + json.dumps(report), flush=True)
    print(json.dumps(run(args.manifest, args.frames, args.expected_sha256, ready,
                         behavior=args.behavior, studio_control=args.studio_control,
                         independent=args.independent)))
