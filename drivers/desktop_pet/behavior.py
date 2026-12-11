"""桌宠行为状态机：纯逻辑，不碰窗口、不碰渲染，所以可以完整单测。

线上桌宠（``native_window.run``）目前只会渲染与接面捕参数，没有任何交互。
这里把「桌宠该怎么动」抽成确定性状态机，适配层只负责把事件喂进来、把动作
应用到窗口上。

状态与事件
----------
状态：``idle`` 待机、``walk`` 闲逛、``sit`` 坐靠窗口、``pickup`` 被拿起、
``drag`` 拖动中、``fall`` 下落、``pet`` 被摸头、``notify`` 提醒。

事件：``pointer_down`` / ``pointer_move`` / ``pointer_up`` /
``window_edge_detected`` / ``window_lost`` / ``grounded`` /
``pet_head`` / ``notify``。

仲裁规则（冲突时谁说了算）
--------------------------
1. 指针事件优先：拖拽/下落期间不响应窗口事件、摸头与提醒。
2. 提醒与摸头只在 ``idle`` / ``walk`` / ``sit`` 生效；被拒绝的事件排队，
   回到可接受状态后再补发一次——不会因为正在下落就永久丢掉提醒。
3. 计时器只在这几个「可打断」状态里走；拖拽与下落期间不计时。
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

#: 全部状态（测试与适配层都用它做白名单）。
STATES: Tuple[str, ...] = (
    "idle", "walk", "sit", "pickup", "drag", "fall", "pet", "notify",
)

#: 可以被提醒/摸头打断的状态。
INTERRUPTIBLE: Tuple[str, ...] = ("idle", "walk", "sit")

#: 指针事件优先的状态：这些状态下不响应窗口事件、摸头与提醒。
POINTER_OWNED: Tuple[str, ...] = ("pickup", "drag", "fall")


@dataclass(frozen=True)
class Rect:
    """屏幕坐标下的矩形。"""

    left: int
    top: int
    right: int
    bottom: int

    @property
    def width(self) -> int:
        return self.right - self.left

    @property
    def height(self) -> int:
        return self.bottom - self.top

    def is_empty(self) -> bool:
        return self.width <= 0 or self.height <= 0


@dataclass
class BehaviorConfig:
    """行为节奏参数。全部可调，默认值偏保守（不折腾用户）。"""

    walk_interval: Tuple[float, float] = (8.0, 15.0)
    walk_duration: Tuple[float, float] = (1.5, 3.0)
    sit_dwell: float = 6.0
    pet_duration: float = 1.6
    notify_duration: float = 3.0
    drag_threshold: int = 4
    fall_gravity: float = 2400.0
    max_fall_speed: float = 2400.0


@dataclass(frozen=True)
class BehaviorAction:
    """一帧的动作建议：适配层照着做即可。"""

    state: str
    expression: str
    follow_pointer: bool = False
    gravity: bool = False
    anchor: Optional[str] = None
    fall_velocity: float = 0.0


#: 状态 → 表情（供适配层直接喂给桌宠的表情系统）。
EXPRESSIONS: Dict[str, str] = {
    "idle": "normal",
    "walk": "normal",
    "sit": "happy",
    "pickup": "surprised",
    "drag": "surprised",
    "fall": "surprised",
    "pet": "happy",
    "notify": "surprised",
}


def _distance(a: Tuple[int, int], b: Tuple[int, int]) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


class PetBehavior:
    """确定性桌宠行为状态机。

    ``seed`` 固定后闲逛节奏完全可复现，测试不需要 sleep。
    """

    def __init__(self, config: Optional[BehaviorConfig] = None,
                 seed: Optional[int] = None) -> None:
        self.config = config or BehaviorConfig()
        self._rng = random.Random(seed)
        self.state = "idle"
        self.state_time = 0.0
        self._next_walk = self._rng.uniform(*self.config.walk_interval)
        self._walk_remaining = 0.0
        self._pointer_start: Optional[Tuple[int, int]] = None
        self._anchor_window: Optional[Rect] = None
        self._fall_velocity = 0.0
        self._pending: List[Tuple[str, dict]] = []

    # ------------------------------------------------------------ 内部

    def _enter(self, state: str) -> None:
        if state not in STATES:
            raise ValueError(f"未知状态: {state}")
        self.state = state
        self.state_time = 0.0
        if state == "fall":
            self._fall_velocity = 0.0
        if state == "idle":
            self._next_walk = self._rng.uniform(*self.config.walk_interval)
            self._drain_pending()

    def _drain_pending(self) -> None:
        """回到可打断状态后，把排队的事件补发一次。"""
        queued, self._pending = self._pending, []
        for event, payload in queued:
            self.dispatch(event, **payload)

    @property
    def anchor_window(self) -> Optional[Rect]:
        """坐靠的窗口；不在 ``sit`` 时为 None。"""
        return self._anchor_window if self.state == "sit" else None

    @property
    def pending_events(self) -> int:
        return len(self._pending)

    # ------------------------------------------------------------ 事件

    def dispatch(self, event: str, **payload) -> str:
        """喂一个事件，返回（可能已变化的）当前状态。"""
        if event == "pointer_down":
            if self.state not in POINTER_OWNED:
                self._pointer_start = payload.get("position")
                self._anchor_window = None
                self._enter("pickup")
        elif event == "pointer_move":
            if self.state == "pickup":
                start, position = self._pointer_start, payload.get("position")
                if start and position and _distance(start, position) >= self.config.drag_threshold:
                    self._enter("drag")
        elif event == "pointer_up":
            if self.state in ("pickup", "drag"):
                self._pointer_start = None
                self._enter("fall")
        elif event == "window_edge_detected":
            if self.state in ("idle", "walk"):
                window = payload.get("window")
                if isinstance(window, Rect) and not window.is_empty():
                    self._anchor_window = window
                    self._enter("sit")
        elif event == "window_lost":
            if self.state == "sit":
                self._anchor_window = None
                self._enter("idle")
        elif event == "grounded":
            if self.state == "fall":
                self._enter("idle")
        elif event == "pet_head":
            if self.state in INTERRUPTIBLE:
                self._enter("pet")
        elif event == "notify":
            if self.state in INTERRUPTIBLE:
                self._enter("notify")
            elif self.state in POINTER_OWNED:
                # 拖拽/下落中不打断，但记下来，别把提醒弄丢。
                self._pending.append((event, payload))
        return self.state

    # ------------------------------------------------------------ 计时

    def tick(self, dt: float, window: Optional[Rect] = None) -> BehaviorAction:
        """推进 ``dt`` 秒并返回这一帧的动作建议。"""
        if dt < 0:
            raise ValueError("dt 不能为负")
        self.state_time += dt

        if self.state == "idle":
            self._next_walk -= dt
            if self._next_walk <= 0:
                self._enter("walk")
                self._walk_remaining = self._rng.uniform(*self.config.walk_duration)
        elif self.state == "walk":
            self._walk_remaining -= dt
            if self._walk_remaining <= 0:
                self._enter("idle")
        elif self.state == "sit":
            if isinstance(window, Rect) and not window.is_empty():
                self._anchor_window = window
            if self.state_time >= self.config.sit_dwell:
                self._anchor_window = None
                self._enter("idle")
        elif self.state == "pet":
            if self.state_time >= self.config.pet_duration:
                self._enter("idle")
        elif self.state == "notify":
            if self.state_time >= self.config.notify_duration:
                self._enter("idle")
        elif self.state == "fall":
            self._fall_velocity = min(
                self.config.max_fall_speed,
                self._fall_velocity + self.config.fall_gravity * dt,
            )

        return BehaviorAction(
            state=self.state,
            expression=EXPRESSIONS[self.state],
            follow_pointer=self.state in ("pickup", "drag"),
            gravity=self.state == "fall",
            anchor="window_top" if self.state == "sit" else None,
            fall_velocity=self._fall_velocity if self.state == "fall" else 0.0,
        )
