"""Win32 desktop controls owned by the independent pet process.

No global mouse hooks, background screen capture or OS configuration changes.
"""
import ctypes as c
from ctypes import wintypes as w
from pathlib import Path


class _Monitor(c.Structure):
    _fields_ = [('cb', w.DWORD), ('area', w.RECT), ('work', w.RECT), ('flags', w.DWORD)]


def monitor_bounds(hwnd=None, point=None):
    user = c.WinDLL('user32', use_last_error=True)
    if point is not None:
        user.MonitorFromPoint.argtypes = [w.POINT, w.DWORD]
        user.MonitorFromPoint.restype = w.HANDLE
        monitor = user.MonitorFromPoint(w.POINT(*point), 2)
    else:
        user.MonitorFromWindow.argtypes = [w.HWND, w.DWORD]
        user.MonitorFromWindow.restype = w.HANDLE
        monitor = user.MonitorFromWindow(hwnd, 2)
    info = _Monitor()
    info.cb = c.sizeof(info)
    user.GetMonitorInfoW.argtypes = [w.HANDLE, c.POINTER(_Monitor)]
    if not user.GetMonitorInfoW(monitor, c.byref(info)):
        raise c.WinError(c.get_last_error())
    return tuple((r.left, r.top, r.right, r.bottom) for r in (info.area, info.work))


def constrain(point, size, bounds):
    x, y = point
    left, top, right, bottom = bounds
    return max(left, min(x, right - size[0])), max(top, min(y, bottom - size[1]))


class _Icon(c.Structure):
    # Version 1 NOTIFYICONDATAW. Keep the callback alive until NIM_DELETE.
    _fields_ = [('size', w.DWORD), ('hwnd', w.HWND), ('uid', w.UINT),
                ('flags', w.UINT), ('callback', w.UINT), ('icon', w.HICON),
                ('tip', w.WCHAR * 64)]


class DesktopControls:
    message = 0x8000 + 531

    def __init__(self, hwnd, title, independent):
        self.user = u = c.WinDLL('user32', use_last_error=True)
        self.shell = c.WinDLL('shell32', use_last_error=True)
        self.hwnd = w.HWND(hwnd)
        self.pending = None
        self.tray = self.owns_icon = False
        self.original = None
        u.SetWindowLongPtrW.argtypes = [w.HWND, c.c_int, c.c_ssize_t]
        u.SetWindowLongPtrW.restype = c.c_ssize_t
        u.GetWindowLongPtrW.argtypes = [w.HWND, c.c_int]
        u.GetWindowLongPtrW.restype = c.c_ssize_t
        u.SetWindowPos.argtypes = [w.HWND, w.HWND, c.c_int, c.c_int, c.c_int, c.c_int, w.UINT]
        u.GetForegroundWindow.restype = w.HWND
        u.GetWindowRect.argtypes = [w.HWND, c.POINTER(w.RECT)]
        u.ShowWindow.argtypes = [w.HWND, c.c_int]
        u.SetWindowTextW.argtypes = [w.HWND, w.LPCWSTR]
        u.SetWindowTextW(self.hwnd, title)
        u.CreatePopupMenu.restype = w.HMENU
        u.AppendMenuW.argtypes = [w.HMENU, w.UINT, c.c_size_t, w.LPCWSTR]
        u.TrackPopupMenu.argtypes = [w.HMENU, w.UINT, c.c_int, c.c_int, c.c_int, w.HWND, c.c_void_p]
        u.DestroyMenu.argtypes = [w.HMENU]
        if independent:
            self._install_icon(title)

    def _install_icon(self, title):
        u = self.user
        u.LoadImageW.argtypes = [w.HINSTANCE, w.LPCWSTR, w.UINT, c.c_int, c.c_int, w.UINT]
        u.LoadImageW.restype = w.HICON
        icon_file = Path(__file__).resolve().parents[3] / 'Pygmalion.ico'
        icon = u.LoadImageW(None, str(icon_file), 1, 32, 32, 0x10) if icon_file.is_file() else None
        self.owns_icon = bool(icon)
        if not icon:
            u.LoadIconW.restype = w.HICON
            icon = u.LoadIconW(None, 32512)
        self.notice = _Icon(c.sizeof(_Icon), self.hwnd, 1, 7, self.message, icon, title[:29])
        notify = self.shell.Shell_NotifyIconW
        notify.argtypes = [w.DWORD, c.POINTER(_Icon)]
        u.CallWindowProcW.argtypes = [c.c_ssize_t, w.HWND, w.UINT, w.WPARAM, w.LPARAM]
        u.CallWindowProcW.restype = c.c_ssize_t
        taskbar_created = u.RegisterWindowMessageW('TaskbarCreated')
        callback = c.WINFUNCTYPE(c.c_ssize_t, w.HWND, w.UINT, w.WPARAM, w.LPARAM)

        @callback
        def route(hwnd, msg, wp, lp):
            if msg == self.message:
                if lp == 0x205:
                    self.pending = 'menu'
                elif lp == 0x203:
                    self.pending = 'show'
                return 0
            if msg == taskbar_created:
                self.tray = bool(notify(0, c.byref(self.notice)))
            return u.CallWindowProcW(self.original, hwnd, msg, wp, lp)

        self.proc = route
        self.original = u.SetWindowLongPtrW(self.hwnd, -4, c.cast(route, c.c_void_p).value)
        if self.original:
            self.tray = bool(notify(0, c.byref(self.notice)))

    def close(self):
        if self.original:
            self.user.SetWindowLongPtrW(self.hwnd, -4, self.original)
            self.original = None
        if self.tray:
            self.shell.Shell_NotifyIconW(2, c.byref(self.notice))
            self.tray = False
        if self.owns_icon:
            self.user.DestroyIcon(w.HICON(self.notice.icon))
            self.owns_icon = False

    def configure(self, topmost, click_through):
        u = self.user
        style = u.GetWindowLongPtrW(self.hwnd, -20)
        u.SetWindowLongPtrW(self.hwnd, -20, style | 0x20 if click_through else style & ~0x20)
        if not u.SetWindowPos(self.hwnd, -1 if topmost else -2, 0, 0, 0, 0, 0x0033):
            raise c.WinError(c.get_last_error())

    def show(self, visible):
        self.user.ShowWindow(self.hwnd, 4 if visible else 0)

    def cursor(self):
        point = w.POINT()
        self.user.GetCursorPos(c.byref(point))
        return int(point.x), int(point.y)

    def fullscreen(self):
        u = self.user
        hwnd = u.GetForegroundWindow()
        if not hwnd or hwnd in (self.hwnd.value, u.GetShellWindow(), u.GetDesktopWindow()):
            return False
        box = w.RECT()
        name = c.create_unicode_buffer(64)
        u.GetClassNameW(w.HWND(hwnd), name, len(name))
        if name.value in ('Progman', 'WorkerW', 'Shell_TrayWnd') or not u.GetWindowRect(hwnd, c.byref(box)):
            return False
        area, _ = monitor_bounds(self.hwnd)
        left, top, right, bottom = area
        return box.left <= left and box.top <= top and box.right >= right and box.bottom >= bottom

    def menu(self, visible, topmost, through, motions, expressions):
        u = self.user
        entries = [('打招呼', {'emotion': 'happy'}), ('恢复默认大小', {'scale': 1.0}),
                   ('取消置顶' if topmost else '窗口置顶', {'topmost': not topmost})]
        if self.tray:
            entries.extend([('恢复鼠标交互' if through else '鼠标穿透', {'click_through': not through}),
                            ('隐藏桌宠' if visible else '显示桌宠', {'visible': not visible})])
        for name in motions[:7]:
            entries.append(('动作 · ' + name[:24], {'motion': name}))
        for name in expressions[:5]:
            entries.append(('表情 · ' + name[:24], {'expression': name}))
        entries.append(('退出桌宠', {'stop': True}))
        menu = u.CreatePopupMenu()
        try:
            for i, (label, _) in enumerate(entries):
                u.AppendMenuW(menu, 0, i + 1, label.replace('&', '&&'))
            x, y = self.cursor()
            u.SetForegroundWindow(self.hwnd)
            chosen = u.TrackPopupMenu(menu, 0x102, x, y, 0, self.hwnd, None)
            return entries[chosen - 1][1] if 0 < chosen <= len(entries) else {}
        finally:
            u.DestroyMenu(menu)
