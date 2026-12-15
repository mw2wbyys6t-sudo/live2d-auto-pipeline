#!/usr/bin/env python3
"""分层引擎的共享异常。

``ModelUnavailable`` 原来定义在 ``core/segment_engine/sam2_gd.py``。SAM2 +
GroundingDINO 后端按产品决定移除后，这个异常仍是「点名后端缺模型/权重」的唯一
信号（自定义分层模型也在用），所以单独放在这里，避免调用方依赖已删除的模块。

约定：**只有**用户显式点名的后端（``custom`` / ``custom:<name>``）才抛这个
异常；``auto`` 与内置后端走如实留痕的降级路径（见 ``semantic._last_degradation``）。
"""

from __future__ import annotations


class ModelUnavailable(RuntimeError):
    """A required model dependency (weights / runtime) is unavailable.

    Raised instead of silently degrading to a colour heuristic. Callers that
    want a fallback must opt into it explicitly.
    """
