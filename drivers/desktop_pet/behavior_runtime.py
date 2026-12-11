"""把行为状态机接到真实桌宠窗口上的适配层。

状态机（:mod:`drivers.desktop_pet.behavior`）只管「该处于什么状态」；这里负责
把输入变成事件、把动作变成窗口移动。所有外部依赖（鼠标、窗口探测、屏幕、
移动窗口）都是注入的，所以逻辑可以脱离真实桌面单测。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Optional, Tuple

from drivers.desktop_pet.behavior import BehaviorAction, PetBehavior, Rect
from drivers.desktop_pet.window_probe import (
    horizontally_overlaps,
    window_edge_below,
)

MousePosition = Callable[[], Tuple[int, int]]
MouseDown = Callable[[], bool]
ProbeWindow = Callable[[], Optional[Rect]]
ScreenRect = Callable[[], Rect]
MoveWindow = Callable[[int, int], None]
WindowRect = Callable[[], Rect]


@dataclass
class RuntimeConfig:
    """适配层参数。"""

    width: int
    height: int
    #: 坐靠时允许脚底与窗口上沿的最大偏差（像素）。
    sit_tolerance: int = 8
    #: 下落落地时与屏幕底边的留白。
    floor_margin: int = 0


class BehaviorRuntime:
    """每帧调用一次 :meth:`step`，它会自己派发事件并移动窗口。"""

    def __init__(
        self,
        config: RuntimeConfig,
        behavior: PetBehavior,
        *,
        mouse_position: MousePosition,
        mouse_down: MouseDown,
        probe_window: ProbeWindow,
        screen_rect: ScreenRect,
        move_window: MoveWindow,
        window_rect: WindowRect,
    ) -> None:
        self.config = config
        self.behavior = behavior
        self._mouse_position = mouse_position
        self._mouse_down = mouse_down
        self._probe_window = probe_window
        self._screen_rect = screen_rect
        self._move_window = move_window
        self._window_rect = window_rect
        self._prev_down = False
        self._grab_offset = (0, 0)

    def step(self, dt: float) -> BehaviorAction:
        position = self._mouse_position()
        down = self._mouse_down()

        # 指针事件按「按下 / 移动 / 松开」的边沿派发，状态机自己决定要不要响应。
        if down and not self._prev_down:
            pet = self._window_rect()
            self._grab_offset = (position[0] - pet.left, position[1] - pet.top)
            self.behavior.dispatch("pointer_down", position=position)
        elif down:
            self.behavior.dispatch("pointer_move", position=position)
        elif self._prev_down:
            self.behavior.dispatch("pointer_up")
        self._prev_down = down

        window = self._probe_window()
        pet = self._window_rect()
        if self.behavior.state == "sit":
            # 已经坐靠时只看窗口还在不在（横向是否仍重叠）：窗口被拖动是常态，
            # 不能因为它离开了脚底就判「窗口丢了」，否则永远跟不上。
            if window is None or not horizontally_overlaps(pet, window):
                self.behavior.dispatch("window_lost")
        elif window is not None and window_edge_below(pet, window, self.config.sit_tolerance):
            self.behavior.dispatch("window_edge_detected", window=window)

        action = self.behavior.tick(dt, window=window)

        if action.follow_pointer:
            self._move_window(
                position[0] - self._grab_offset[0],
                position[1] - self._grab_offset[1],
            )
        elif action.gravity:
            self._apply_fall(action, window, dt)
        elif action.anchor == "window_top" and window is not None:
            # 坐靠时跟着窗口上沿走：窗口被拖动，桌宠不能留在原地。
            self._move_window(pet.left, int(window.top - self.config.height))

        return action

    def _apply_fall(self, action: BehaviorAction, window: Optional[Rect],
                    dt: float) -> None:
        pet = self._window_rect()
        bottom = pet.bottom
        target_bottom = bottom + action.fall_velocity * dt
        floor = self._screen_rect().bottom - self.config.floor_margin

        # 下落是「穿过窗口上沿就落在它上面」：高速下落时每帧位移远大于容差，
        # 只判「脚底是否在容差内」会直接穿过去。已经在上沿下方的不追溯。
        if window is not None and horizontally_overlaps(pet, window):
            if (bottom <= window.top + self.config.sit_tolerance
                    and target_bottom >= window.top):
                floor = window.top

        if target_bottom >= floor:
            self._move_window(pet.left, int(floor - self.config.height))
            self.behavior.dispatch("grounded")
        else:
            self._move_window(pet.left, int(target_bottom - self.config.height))
