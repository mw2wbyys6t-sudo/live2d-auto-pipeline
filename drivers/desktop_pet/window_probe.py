"""前台窗口矩形探测：优先 DWM 扩展边框，失败回退 ``GetWindowRect``。

为什么用 DWM：``GetWindowRect`` 返回的是含阴影的整窗矩形，桌宠坐上去会悬空
一截；``DWMWA_EXTENDED_FRAME_BOUNDS`` 给的是真正可见的边框。

探测本身依赖 Windows API，所以抽成可注入的 ``probe``：单元测试不需要真桌面。
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Callable, Optional

from drivers.desktop_pet.behavior import Rect

#: DWMWA_EXTENDED_FRAME_BOUNDS：不含阴影的可见边框。
DWMWA_EXTENDED_FRAME_BOUNDS = 9


@dataclass(frozen=True)
class WindowProbe:
    """一次探测结果。"""

    hwnd: int
    rect: Rect
    minimized: bool = False


def normalize_rect(left, top, right, bottom) -> Optional[Rect]:
    """把原始四元组规整成矩形；空矩形或反了的矩形一律返回 None。"""
    try:
        rect = Rect(int(left), int(top), int(right), int(bottom))
    except (TypeError, ValueError):
        return None
    return None if rect.is_empty() else rect


def _probe_windows() -> Optional[WindowProbe]:
    """真实探测；非 Windows 平台直接返回 None。"""
    if os.name != "nt":
        return None

    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return None
    minimized = bool(user32.IsIconic(hwnd))

    rect: Optional[Rect] = None
    try:
        dwmapi = ctypes.WinDLL("dwmapi", use_last_error=True)

        class _RECT(ctypes.Structure):
            _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                        ("right", ctypes.c_long), ("bottom", ctypes.c_long)]

        box = _RECT()
        if dwmapi.DwmGetWindowAttribute(
            hwnd, DWMWA_EXTENDED_FRAME_BOUNDS,
            ctypes.byref(box), ctypes.sizeof(box),
        ) == 0:
            rect = normalize_rect(box.left, box.top, box.right, box.bottom)
    except (OSError, AttributeError):
        rect = None

    if rect is None:
        box = wintypes.RECT()
        if user32.GetWindowRect(hwnd, ctypes.byref(box)):
            rect = normalize_rect(box.left, box.top, box.right, box.bottom)

    if rect is None:
        return None
    return WindowProbe(hwnd=int(hwnd), rect=rect, minimized=minimized)


def foreground_window_rect(
    exclude_hwnd: Optional[int] = None,
    probe: Optional[Callable[[], Optional[WindowProbe]]] = None,
) -> Optional[Rect]:
    """前台窗口的可见矩形。

    桌宠自己的窗口（它可能就是前台）、最小化窗口与空矩形都跳过——否则桌宠会
    坐到自己身上，或者坐到一个看不见的窗口上。
    """
    result = (probe or _probe_windows)()
    if result is None or result.minimized:
        return None
    if exclude_hwnd is not None and result.hwnd == exclude_hwnd:
        return None
    return None if result.rect.is_empty() else result.rect


def horizontally_overlaps(a: Rect, b: Rect) -> bool:
    """两个矩形在横向上是否有重叠（坐靠后判断「窗口还在不在」用）。"""
    return min(a.right, b.right) - max(a.left, b.left) > 0


def window_edge_below(pet: Rect, window: Rect, tolerance: int = 8) -> bool:
    """桌宠脚底是否贴着某个窗口的上沿（横向有重叠、纵向在容差内）。"""
    if not horizontally_overlaps(pet, window):
        return False
    return abs(pet.bottom - window.top) <= tolerance
