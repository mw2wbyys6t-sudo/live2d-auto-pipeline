"""motion3.json 生成器：只给真正有键形驱动的参数排曲线。

三个刻意的取舍：

* **动画范围不越出键形区间**。曲线在 ``drivable_parameters()`` 给出的首末键值
  之内摆动，而不是参数声明的 Min/Max —— 超出已编译键形的区间内核只能外推，
  那正是「文件看着对、画面乱掉」的来源。
* **出厂 idle 只走一部分行程**。全行程（转头 ±30°、眼睛每秒全闭一次）是扫掠
  诊断的形态；本机实测播放时读起来就是抽搐。默认按参数语义取行程的一小段
  （见 ``_IDLE_AMPLITUDE_PREFIXES``），需要扫满时显式 ``full_range=True``。
* **密集线性采样，不用贝塞尔**。这样「运行时在 t 时刻应当取到的值」可以直接由
  Segments 线性插值得到，验收测试就能逐帧比对文件与内核观测值，而不是只判断
  「画面好像动了」。观感需要贝塞尔时再升级，判据不变。
* **首尾取值相同**，配合 ``Meta.Loop`` 才能无缝循环（各次谐波周期取整数圈）。
"""
from __future__ import annotations

import json
import math
import re
import zlib
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

# 每条曲线用哪组谐波（权重, 圈数）。圈数必须是整数，否则循环处会跳变。
HARMONIC_SETS = (
    ((1.0, 1), (0.35, 2)),
    ((1.0, 1), (0.25, 3)),
    ((1.0, 2), (0.30, 5)),
    ((1.0, 1), (0.40, 4)),
)

# 出厂 idle 的幅度：占「静止值 → 该侧键形端」行程的比例，按参数语义定。
# 依据是播放观感：全行程时头部每 6 秒甩到 ±30°、眼睛每秒完全闭合一次，
# 实测看下来是抽搐而不是待机。前缀按**最长优先**匹配。
_IDLE_AMPLITUDE_PREFIXES = (
    ("ParamEyeBall", 0.22),   # 眼球轻微游移
    ("ParamBreath", 0.55),    # 呼吸自然可见
    ("ParamTears", 0.0),      # 待机不无故流泪
    ("ParamCheek", 0.08),
    # 手臂与腿部必须显式收窄：Round 3 将关节行程放宽至 ±160°/±135°/±90°/±120° 后，
    # 若继续回退 _DEFAULT_IDLE_AMPLITUDE=0.20，待机时会狂甩手臂 ±32°、踢腿 ±24°。
    ("ParamArmLB", 0.015),    # 肘部自然微松 ±2°
    ("ParamArmRB", 0.015),
    ("ParamArmLA", 0.022),    # 手臂随呼吸轻摆 ±3.5°
    ("ParamArmRA", 0.022),
    ("ParamLegLB", 0.008),    # 双膝自然站立微稳 ±1°
    ("ParamLegRB", 0.008),
    ("ParamLegLA", 0.008),    # 双腿站稳 ±0.7°
    ("ParamLegRA", 0.008),
    ("ParamShoulder", 0.035),
    ("ParamAngleZ", 0.12),    # 头部轻微歪头 ±3.6°
    ("ParamAngle", 0.14),     # 头部轻微环顾 ±4.2°
    ("AngleZ", 0.12),         # 控制器头部 Z（双级物理驱动）
    ("Angle", 0.14),          # 控制器头部 X/Y（双级物理驱动）
    ("ParamBodyAngleZ", 0.04),# 躯干微晃 ±0.8°
    ("ParamBodyAngle", 0.12),
    ("ParamMouthOpenY", 0.0), # 待机嘴唇自然轻闭
    ("ParamMouthForm", 0.08),
    ("ParamMouth", 0.06),
    ("ParamBrow", 0.12),
    ("ParamEye", 0.18),       # 其余眼部参数；眼睑开合走 build_blink_curve
    ("ParamHair", 0.05),      # 头发主摆由物理驱动，这里只给一点偏移
)
_DEFAULT_IDLE_AMPLITUDE = 0.15
# 相位错开，避免所有参数同相（实测同相时呼吸与嘴部曲线逐值相同，像在喘气）。
# 黄金分割比的小数部分：相邻组相位差异最大、且不落在 2π 的有理倍数上。
_IDLE_PHASE_STEP = 0.6180339887498949

# 出厂附带的关键帧动作。键是动作组名（Cubism 的 Motions 分组），值是
# 「参数 → [(时间占比 0..1, 键形内的归一化位置 0..1), ...]」。
#
# 归一化位置的含义：0 = 该参数键形最小值、1 = 最大值。这样同一份表既能驱动
# ±30° 的头角，也能驱动 0..1 的嘴部开合，不必为每类参数写一套换算。
#
# 只使用**键形里真实存在**的参数：缺失的参数会被 build_keyframed 跳过，
# 所以没有手臂参数的模型不会因为「挥手」动作而产出空文件。
_ACTION_SPECS: Dict[str, Dict[str, Any]] = {
    # 点头：先微吸气抬头再轻柔低头，同时眨一次眼、眉眼微随。
    "nod": {
        "duration": 2.4,
        "loop": False,
        "tracks": {
            "ParamAngleY": [(0.0, 0.50), (0.12, 0.44), (0.30, 0.80), (0.50, 0.34), (0.72, 0.52), (1.0, 0.50)],
            "ParamBodyAngleY": [(0.0, 0.50), (0.14, 0.46), (0.32, 0.64), (0.54, 0.42), (0.76, 0.50), (1.0, 0.50)],
            "ParamAngleZ": [(0.0, 0.50), (0.28, 0.54), (0.58, 0.47), (1.0, 0.50)],
            "ParamEyeLOpen": [(0.0, 1.0), (0.22, 1.0), (0.28, 0.0), (0.42, 1.0), (1.0, 1.0)],
            "ParamEyeROpen": [(0.0, 1.0), (0.22, 1.0), (0.28, 0.0), (0.42, 1.0), (1.0, 1.0)],
            "ParamBrowLY": [(0.0, 0.50), (0.32, 0.38), (0.62, 0.52), (1.0, 0.50)],
            "ParamBrowRY": [(0.0, 0.50), (0.32, 0.38), (0.62, 0.52), (1.0, 0.50)],
            "ParamMouthForm": [(0.0, 0.50), (0.32, 0.68), (0.76, 0.58), (1.0, 0.50)],
        },
    },
    # 环顾：眼球先于头部到位（真实注视是眼先动），伴随自然微侧身。
    "look": {
        "duration": 3.2,
        "loop": False,
        "tracks": {
            "ParamAngleX": [(0.0, 0.50), (0.22, 0.80), (0.54, 0.20), (0.82, 0.52), (1.0, 0.50)],
            "ParamAngleZ": [(0.0, 0.50), (0.22, 0.57), (0.54, 0.43), (0.82, 0.50), (1.0, 0.50)],
            "ParamBodyAngleX": [(0.0, 0.50), (0.24, 0.60), (0.56, 0.40), (0.84, 0.50), (1.0, 0.50)],
            "ParamEyeBallX": [(0.0, 0.50), (0.14, 0.88), (0.46, 0.12), (0.74, 0.50), (1.0, 0.50)],
            "ParamEyeBallY": [(0.0, 0.50), (0.28, 0.58), (0.62, 0.44), (1.0, 0.50)],
            "ParamEyeLOpen": [(0.0, 1.0), (0.36, 1.0), (0.41, 0.0), (0.49, 1.0), (1.0, 1.0)],
            "ParamEyeROpen": [(0.0, 1.0), (0.36, 1.0), (0.41, 0.0), (0.49, 1.0), (1.0, 1.0)],
        },
    },
    # 说话：节奏错落的自然口型 + 轻点头摇摆与眨眼，循环无缝收口。
    "talk": {
        "duration": 4.0,
        "loop": True,
        "tracks": {
            "ParamMouthOpenY": [(0.0, 0.0), (0.10, 0.58), (0.20, 0.10), (0.32, 0.48),
                                (0.44, 0.05), (0.56, 0.62), (0.68, 0.16), (0.80, 0.42),
                                (0.90, 0.08), (1.0, 0.0)],
            "ParamMouthForm": [(0.0, 0.54), (0.22, 0.72), (0.48, 0.48), (0.74, 0.68), (1.0, 0.54)],
            "ParamCheek": [(0.0, 0.18), (0.50, 0.34), (1.0, 0.18)],
            "ParamAngleX": [(0.0, 0.50), (0.28, 0.56), (0.72, 0.44), (1.0, 0.50)],
            "ParamAngleY": [(0.0, 0.50), (0.20, 0.55), (0.48, 0.46), (0.76, 0.54), (1.0, 0.50)],
            "ParamAngleZ": [(0.0, 0.50), (0.30, 0.54), (0.70, 0.46), (1.0, 0.50)],
            "ParamBodyAngleX": [(0.0, 0.50), (0.34, 0.54), (0.76, 0.46), (1.0, 0.50)],
            "ParamEyeLOpen": [(0.0, 1.0), (0.42, 1.0), (0.47, 0.0), (0.56, 1.0), (1.0, 1.0)],
            "ParamEyeROpen": [(0.0, 1.0), (0.42, 1.0), (0.47, 0.0), (0.56, 1.0), (1.0, 1.0)],
        },
    },
    # 自然挥手：轻柔预备动作 → 右臂高举约 122°（0.88），前臂在 52°~86° 间柔和挥动，
    # 头部轻微歪向挥手侧并带温暖笑容与自然眨眼。
    "wave": {
        "duration": 3.8,
        "loop": False,
        "requires": ["ParamArmRA"],
        "tracks": {
            "ParamArmRA": [
                (0.00, 0.50), (0.09, 0.47), (0.22, 0.88), (0.36, 0.86),
                (0.54, 0.89), (0.70, 0.87), (0.88, 0.50), (1.00, 0.50),
            ],
            "ParamArmRB": [
                (0.00, 0.50), (0.14, 0.54), (0.28, 0.81), (0.41, 0.65),
                (0.53, 0.82), (0.65, 0.66), (0.76, 0.77), (0.89, 0.50), (1.00, 0.50),
            ],
            "ParamArmLA": [
                (0.00, 0.50), (0.24, 0.48), (0.68, 0.485), (0.90, 0.50), (1.00, 0.50),
            ],
            "ParamArmLB": [
                (0.00, 0.50), (0.24, 0.47), (0.68, 0.48), (0.90, 0.50), (1.00, 0.50),
            ],
            "ParamShoulderR": [
                (0.00, 0.50), (0.09, 0.47), (0.22, 0.80), (0.70, 0.76),
                (0.89, 0.50), (1.00, 0.50),
            ],
            "ParamAngleZ": [
                (0.00, 0.50), (0.24, 0.39), (0.68, 0.41), (0.90, 0.50), (1.00, 0.50),
            ],
            "ParamAngleX": [
                (0.00, 0.50), (0.24, 0.45), (0.68, 0.48), (0.90, 0.50), (1.00, 0.50),
            ],
            "ParamBodyAngleZ": [
                (0.00, 0.50), (0.24, 0.55), (0.68, 0.54), (0.90, 0.50), (1.00, 0.50),
            ],
            "ParamBodyAngleX": [
                (0.00, 0.50), (0.24, 0.46), (0.68, 0.48), (0.90, 0.50), (1.00, 0.50),
            ],
            "ParamMouthForm": [
                (0.00, 0.50), (0.22, 0.86), (0.74, 0.80), (0.92, 0.50), (1.00, 0.50),
            ],
            "ParamMouthOpenY": [
                (0.00, 0.0), (0.26, 0.28), (0.54, 0.18), (0.78, 0.0), (1.00, 0.0),
            ],
            "ParamCheek": [
                (0.00, 0.0), (0.24, 0.46), (0.74, 0.42), (0.92, 0.0), (1.00, 0.0),
            ],
            "ParamEyeLOpen": [(0.0, 1.0), (0.44, 1.0), (0.49, 0.0), (0.57, 1.0), (1.0, 1.0)],
            "ParamEyeROpen": [(0.0, 1.0), (0.44, 1.0), (0.49, 0.0), (0.57, 1.0), (1.0, 1.0)],
        },
    },
    # 走路（正面视角原地轻步）：收窄至人类正面步行自然幅度（髋 ±6.3°、膝 ±8°、
    # 躯干微摆 ±2.2°），消除放宽关节行程后出现的 ±40° 侧向劈叉与交叉 X 腿。
    "walk": {
        "duration": 2.2,
        "loop": True,
        "requires": ["ParamLegLA", "ParamLegLB", "ParamLegRA", "ParamLegRB"],
        "tracks": {
            "ParamLegLA": [(0.0, 0.50), (0.25, 0.535), (0.50, 0.50), (0.75, 0.465), (1.0, 0.50)],
            "ParamLegRA": [(0.0, 0.50), (0.25, 0.530), (0.50, 0.50), (0.75, 0.470), (1.0, 0.50)],
            "ParamLegLB": [(0.0, 0.50), (0.25, 0.468), (0.50, 0.50), (0.75, 0.532), (1.0, 0.50)],
            "ParamLegRB": [(0.0, 0.50), (0.25, 0.468), (0.50, 0.50), (0.75, 0.532), (1.0, 0.50)],
            "ParamBodyAngleZ": [(0.0, 0.50), (0.25, 0.555), (0.50, 0.50), (0.75, 0.445), (1.0, 0.50)],
            "ParamBodyAngleY": [(0.0, 0.50), (0.125, 0.60), (0.25, 0.48), (0.375, 0.60),
                                (0.50, 0.48), (0.625, 0.60), (0.75, 0.48), (0.875, 0.60), (1.0, 0.50)],
            "ParamBodyAngleX": [(0.0, 0.50), (0.25, 0.55), (0.50, 0.50), (0.75, 0.45), (1.0, 0.50)],
            "ParamAngleZ": [(0.0, 0.50), (0.25, 0.455), (0.50, 0.50), (0.75, 0.545), (1.0, 0.50)],
            "ParamArmLA": [(0.0, 0.50), (0.25, 0.460), (0.50, 0.50), (0.75, 0.525), (1.0, 0.50)],
            "ParamArmRA": [(0.0, 0.50), (0.25, 0.525), (0.50, 0.50), (0.75, 0.460), (1.0, 0.50)],
            "ParamArmLB": [(0.0, 0.47), (0.25, 0.445), (0.50, 0.47), (0.75, 0.485), (1.0, 0.47)],
            "ParamArmRB": [(0.0, 0.53), (0.25, 0.515), (0.50, 0.53), (0.75, 0.555), (1.0, 0.53)],
            "ParamMouthForm": [(0.0, 0.58), (0.50, 0.66), (1.0, 0.58)],
            "ParamEyeLOpen": [(0.0, 1.0), (0.62, 1.0), (0.67, 0.0), (0.75, 1.0), (1.0, 1.0)],
            "ParamEyeROpen": [(0.0, 1.0), (0.62, 1.0), (0.67, 0.0), (0.75, 1.0), (1.0, 1.0)],
        },
    },
    # 欢呼高举：双臂 V 字高举（R:+138°~147°, L:-138°~-147°），肘部柔缓微弯，
    # 下肢改为轻快平行微晃（髋 ±3.2°、膝 ±5°），避免 O 型腿/菱形屈膝。
    "cheer": {
        "duration": 2.8,
        "loop": True,
        "requires": ["ParamArmLA", "ParamArmRA"],
        "tracks": {
            "ParamArmRA": [(0.0, 0.50), (0.24, 0.94), (0.50, 0.90), (0.76, 0.95), (1.0, 0.50)],
            "ParamArmLA": [(0.0, 0.50), (0.24, 0.06), (0.50, 0.10), (0.76, 0.05), (1.0, 0.50)],
            "ParamArmRB": [(0.0, 0.50), (0.24, 0.57), (0.50, 0.63), (0.76, 0.56), (1.0, 0.50)],
            "ParamArmLB": [(0.0, 0.50), (0.24, 0.43), (0.50, 0.37), (0.76, 0.44), (1.0, 0.50)],
            "ParamShoulderR": [(0.0, 0.50), (0.24, 0.88), (0.50, 0.78), (0.76, 0.90), (1.0, 0.50)],
            "ParamShoulderL": [(0.0, 0.50), (0.24, 0.88), (0.50, 0.78), (0.76, 0.90), (1.0, 0.50)],
            "ParamBodyAngleZ": [(0.0, 0.50), (0.25, 0.58), (0.50, 0.50), (0.75, 0.42), (1.0, 0.50)],
            "ParamBodyAngleY": [(0.0, 0.50), (0.25, 0.68), (0.50, 0.46), (0.75, 0.68), (1.0, 0.50)],
            "ParamAngleZ": [(0.0, 0.50), (0.25, 0.44), (0.50, 0.50), (0.75, 0.56), (1.0, 0.50)],
            "ParamLegRA": [(0.0, 0.50), (0.25, 0.52), (0.50, 0.50), (0.75, 0.48), (1.0, 0.50)],
            "ParamLegLA": [(0.0, 0.50), (0.25, 0.52), (0.50, 0.50), (0.75, 0.48), (1.0, 0.50)],
            "ParamLegRB": [(0.0, 0.50), (0.25, 0.48), (0.50, 0.50), (0.75, 0.52), (1.0, 0.50)],
            "ParamLegLB": [(0.0, 0.50), (0.25, 0.48), (0.50, 0.50), (0.75, 0.52), (1.0, 0.50)],
            "ParamMouthOpenY": [(0.0, 0.0), (0.22, 0.68), (0.76, 0.64), (1.0, 0.0)],
            "ParamMouthForm": [(0.0, 0.50), (0.22, 0.92), (0.76, 0.90), (1.0, 0.50)],
            "ParamCheek": [(0.0, 0.0), (0.24, 0.72), (0.76, 0.68), (1.0, 0.0)],
            "ParamEyeLOpen": [(0.0, 1.0), (0.46, 1.0), (0.52, 0.0), (0.60, 1.0), (1.0, 1.0)],
            "ParamEyeROpen": [(0.0, 1.0), (0.46, 1.0), (0.52, 0.0), (0.60, 1.0), (1.0, 1.0)],
        },
    },
    # 90° 肘弯演示：自然下垂 → 双臂水平 T 字(±88°) → 双肘精准内弯 90° → 高举过头(±142°)。
    "flex_90": {
        "duration": 4.2,
        "loop": True,
        "requires": ["ParamArmLA", "ParamArmRA", "ParamArmLB", "ParamArmRB"],
        "tracks": {
            "ParamArmRA": [(0.0, 0.50), (0.24, 0.775), (0.50, 0.775), (0.76, 0.945), (1.0, 0.50)],
            "ParamArmLA": [(0.0, 0.50), (0.24, 0.225), (0.50, 0.225), (0.76, 0.055), (1.0, 0.50)],
            "ParamArmRB": [(0.0, 0.50), (0.24, 0.52), (0.50, 0.833), (0.76, 0.60), (1.0, 0.50)],
            "ParamArmLB": [(0.0, 0.50), (0.24, 0.48), (0.50, 0.167), (0.76, 0.40), (1.0, 0.50)],
            "ParamShoulderR": [(0.0, 0.50), (0.24, 0.66), (0.50, 0.72), (0.76, 0.90), (1.0, 0.50)],
            "ParamShoulderL": [(0.0, 0.50), (0.24, 0.66), (0.50, 0.72), (0.76, 0.90), (1.0, 0.50)],
            "ParamBodyAngleY": [(0.0, 0.50), (0.24, 0.56), (0.50, 0.48), (0.76, 0.62), (1.0, 0.50)],
            "ParamAngleZ": [(0.0, 0.50), (0.50, 0.43), (0.76, 0.57), (1.0, 0.50)],
            "ParamMouthForm": [(0.0, 0.50), (0.50, 0.82), (0.76, 0.90), (1.0, 0.50)],
            "ParamMouthOpenY": [(0.0, 0.0), (0.50, 0.12), (0.76, 0.58), (1.0, 0.0)],
            "ParamCheek": [(0.0, 0.0), (0.50, 0.35), (0.76, 0.52), (1.0, 0.0)],
            "ParamEyeLOpen": [(0.0, 1.0), (0.60, 1.0), (0.65, 0.0), (0.73, 1.0), (1.0, 1.0)],
            "ParamEyeROpen": [(0.0, 1.0), (0.60, 1.0), (0.65, 0.0), (0.73, 1.0), (1.0, 1.0)],
        },
    },
    # 跳舞（站地节拍律动）：稳住重心（BodyZ ±6.8°、腿部平行轻摆 ±10°/±14°），
    # 头部反向轻歪、双臂交替高举与 90° 内弯，配合自然眨眼与微笑。
    "dance": {
        "duration": 3.2,
        "loop": True,
        "tracks": {
            "ParamBodyAngleZ": [(0.0, 0.50), (0.25, 0.67), (0.50, 0.50), (0.75, 0.33), (1.0, 0.50)],
            "ParamBodyAngleX": [(0.0, 0.50), (0.25, 0.62), (0.50, 0.50), (0.75, 0.38), (1.0, 0.50)],
            "ParamBodyAngleY": [(0.0, 0.50), (0.125, 0.66), (0.25, 0.44), (0.375, 0.66),
                                (0.50, 0.44), (0.625, 0.66), (0.75, 0.44), (0.875, 0.66), (1.0, 0.50)],
            "ParamAngleZ": [(0.0, 0.50), (0.25, 0.34), (0.50, 0.50), (0.75, 0.66), (1.0, 0.50)],
            "ParamAngleX": [(0.0, 0.50), (0.25, 0.62), (0.50, 0.50), (0.75, 0.38), (1.0, 0.50)],
            "ParamAngleY": [(0.0, 0.50), (0.125, 0.60), (0.25, 0.44), (0.375, 0.60),
                            (0.50, 0.44), (0.625, 0.60), (0.75, 0.44), (0.875, 0.60), (1.0, 0.50)],
            # 交替高举（R:+136°, L:-136°）与胸侧柔和 90° 曲肘
            "ParamArmRA": [(0.0, 0.50), (0.25, 0.92), (0.50, 0.66), (0.75, 0.54), (1.0, 0.50)],
            "ParamArmLA": [(0.0, 0.50), (0.25, 0.46), (0.50, 0.34), (0.75, 0.08), (1.0, 0.50)],
            "ParamArmRB": [(0.0, 0.50), (0.25, 0.64), (0.50, 0.81), (0.75, 0.24), (1.0, 0.50)],
            "ParamArmLB": [(0.0, 0.50), (0.25, 0.76), (0.50, 0.19), (0.75, 0.36), (1.0, 0.50)],
            "ParamShoulderL": [(0.0, 0.50), (0.25, 0.44), (0.50, 0.62), (0.75, 0.86), (1.0, 0.50)],
            "ParamShoulderR": [(0.0, 0.50), (0.25, 0.86), (0.50, 0.62), (0.75, 0.44), (1.0, 0.50)],
            # 平行轻步律动：重心向倾身侧微微移步，避免甩飞离地或双腿打叉
            "ParamLegLA": [(0.0, 0.50), (0.25, 0.555), (0.50, 0.50), (0.75, 0.445), (1.0, 0.50)],
            "ParamLegRA": [(0.0, 0.50), (0.25, 0.545), (0.50, 0.50), (0.75, 0.455), (1.0, 0.50)],
            "ParamLegLB": [(0.0, 0.50), (0.25, 0.445), (0.50, 0.50), (0.75, 0.555), (1.0, 0.50)],
            "ParamLegRB": [(0.0, 0.50), (0.25, 0.455), (0.50, 0.50), (0.75, 0.545), (1.0, 0.50)],
            "ParamEyeLOpen": [(0.0, 1.0), (0.45, 1.0), (0.50, 0.0), (0.58, 1.0), (1.0, 1.0)],
            "ParamEyeROpen": [(0.0, 1.0), (0.45, 1.0), (0.50, 0.0), (0.58, 1.0), (1.0, 1.0)],
            "ParamCheek": [(0.0, 0.25), (0.25, 0.58), (0.75, 0.58), (1.0, 0.25)],
            "ParamMouthForm": [(0.0, 0.58), (0.25, 0.90), (0.75, 0.90), (1.0, 0.58)],
            "ParamMouthOpenY": [(0.0, 0.0), (0.25, 0.52), (0.50, 0.12), (0.75, 0.58), (1.0, 0.0)],
        },
    },
    # 脱捕循环（TrackingLost）：摄像头脱捕时自动平滑切换的自然待机呼吸 + 缓慢张望 + 双次眨眼，
    # 兼容 Controller（AngleX/Y/Z）与直驱（ParamAngleX/Y/Z）两套参数。
    "tracking_lost": {
        "duration": 10.0,
        "loop": True,
        "tracks": {
            "AngleX": [(0.0, 0.50), (0.22, 0.62), (0.48, 0.48), (0.74, 0.38), (1.0, 0.50)],
            "AngleY": [(0.0, 0.50), (0.28, 0.42), (0.55, 0.52), (0.82, 0.45), (1.0, 0.50)],
            "AngleZ": [(0.0, 0.50), (0.25, 0.56), (0.55, 0.46), (0.80, 0.44), (1.0, 0.50)],
            "ParamAngleX": [(0.0, 0.50), (0.22, 0.62), (0.48, 0.48), (0.74, 0.38), (1.0, 0.50)],
            "ParamAngleY": [(0.0, 0.50), (0.28, 0.42), (0.55, 0.52), (0.82, 0.45), (1.0, 0.50)],
            "ParamAngleZ": [(0.0, 0.50), (0.25, 0.56), (0.55, 0.46), (0.80, 0.44), (1.0, 0.50)],
            "ParamBodyAngleX": [(0.0, 0.50), (0.26, 0.55), (0.76, 0.45), (1.0, 0.50)],
            "ParamBodyAngleZ": [(0.0, 0.50), (0.30, 0.53), (0.78, 0.47), (1.0, 0.50)],
            "ParamBreath": [(0.0, 0.25), (0.25, 0.78), (0.50, 0.25), (0.75, 0.78), (1.0, 0.25)],
            "ParamEyeBallX": [(0.0, 0.50), (0.18, 0.64), (0.46, 0.48), (0.70, 0.36), (1.0, 0.50)],
            "ParamEyeBallY": [(0.0, 0.50), (0.30, 0.40), (0.60, 0.52), (0.85, 0.44), (1.0, 0.50)],
            "ParamEyeLOpen": [
                (0.0, 1.0), (0.26, 1.0), (0.28, 0.0), (0.32, 1.0),
                (0.72, 1.0), (0.74, 0.0), (0.78, 1.0), (1.0, 1.0),
            ],
            "ParamEyeROpen": [
                (0.0, 1.0), (0.26, 1.0), (0.28, 0.0), (0.32, 1.0),
                (0.72, 1.0), (0.74, 0.0), (0.78, 1.0), (1.0, 1.0),
            ],
            "ParamBrowLY": [(0.0, 0.50), (0.30, 0.46), (0.65, 0.53), (1.0, 0.50)],
            "ParamBrowRY": [(0.0, 0.50), (0.30, 0.46), (0.65, 0.53), (1.0, 0.50)],
            "ParamMouthForm": [(0.0, 0.54), (0.50, 0.58), (1.0, 0.54)],
        },
    },
}


# 左右侧别标记：``ParamEyeLOpen`` / ``ParamBrowLY`` / ``ParamTearsL`` / ``ParamShoulderL``。
# 只换左右、不换轴向 —— ``ParamAngleX`` 与 ``ParamAngleY`` 不共用波形。
_SIDE_MARKER = re.compile(r"(?<=[a-z])[LR](?=[A-Z0-9]|$)")

# 眼睑走离散眨眼，不走谐波（谐波只能做「一直半睁半闭」的眯眼）。
# 时刻按循环比例给，避开谐波用的黄金分割相位；闭比睁快，接近真实眨眼。
_EYE_OPEN_GROUP = "ParamEye*Open"
_BLINK_AT = (0.29, 0.78)
_BLINK_CLOSE_SECONDS = 0.10
_BLINK_HOLD_SECONDS = 0.03
_BLINK_OPEN_SECONDS = 0.21


def idle_group(parameter_id: str) -> str:
    """同一条波形的判据：左右对称件共用，不同轴向各自一条。

    曾按「前缀」分组，于是 ``ParamAngleX`` / ``Y`` / ``Z`` 拿到同一条曲线 ——
    实测（2026-11-01，工作台预览 singer）三条曲线的 min/max/首末值逐位相同，
    头只是在同一平面里来回摆。左右眼/左右眉却必须共用，否则看起来在抽动。
    """
    return _SIDE_MARKER.sub("*", parameter_id)


def idle_group_index(parameter_id: str) -> int:
    """组序号 → 相位与谐波。用内容哈希而不是排序下标：加一个参数不该让
    所有既有曲线换相位（那样每次导出动画都会整体变样）。"""
    return zlib.crc32(idle_group(parameter_id).encode("utf-8")) % 997


def idle_amplitude(parameter_id: str) -> float:
    """该参数在出厂 idle 里走行程的几成。"""
    for prefix, amplitude in _IDLE_AMPLITUDE_PREFIXES:
        if parameter_id.startswith(prefix):
            return amplitude
    return _DEFAULT_IDLE_AMPLITUDE



# JSON 数值位置的指数写法（``5.3e-05``）。只匹配值 token：字符串里的文字
# 前面不会紧挨着 ``[ , :`` 或空白。
_EXPONENT_NUMBER = re.compile(
    r'(?<=[\s\[,:])-?\d+(?:\.\d+)?[eE][+-]?\d+(?=[\s,\]])')


def _expand_exponent(match: "re.Match[str]") -> str:
    text = format(float(match.group(0)), ".9f").rstrip("0")
    return text + "0" if text.endswith(".") else text


def dumps_motion(document: dict) -> str:
    """motion3.json 文本：tab 缩进，数值一律写成十进制。

    两条都是实测出来的硬约束，不是风格：紧凑单行会被加载路径直接拒绝；
    而官方内核的 JSON 解析器不认 ``5.3e-05`` 这类指数写法 —— 2026-11-01 实测，
    同一份曲线里只有 3 处指数数值，内核就报 ``Json parse error @line`` 并拒绝
    整份文件，参数一动不动（``tools/diag_extra_motion.py`` 的同一现象）。
    Python 的 ``json.dumps`` 对 <1e-4 的浮点默认输出指数形式，而待机曲线幅度收窄
    后必然出现这种小值，所以在序列化层统一展开。
    """
    return _EXPONENT_NUMBER.sub(
        _expand_exponent,
        json.dumps(document, ensure_ascii=False, indent="\t"))


class Motion3Builder:
    """按参数真实键形区间生成 idle 曲线并写出 motion3.json。"""

    def __init__(self, fps: float = 30.0, duration: float = 6.0,
                 full_range: bool = False) -> None:
        if fps <= 0 or duration <= 0:
            raise ValueError("fps 与 duration 必须为正")
        self.fps = float(fps)
        self.duration = float(duration)
        # 扫掠诊断（内核验收、tools）走满行程；出厂 idle 保持常态幅度。
        self.full_range = bool(full_range)

    # ------------------------------------------------------------------
    # 曲线
    # ------------------------------------------------------------------

    def sample_times(self) -> List[float]:
        steps = int(round(self.duration * self.fps))
        times = [round(i / self.fps, 6) for i in range(steps + 1)]
        end = round(self.duration, 6)
        if times[-1] < end:
            times.append(end)
        elif times[-1] > end:
            times[-1] = end
        return times

    def wave_at(self, time: float, harmonics: Sequence[tuple],
                phase: float = 0.0) -> float:
        """[-1, 1] 的归一化摆动；谐波权重之和归一到 1。

        ``phase`` 以「圈」为单位叠加到各次谐波上——正弦周期整数圈，所以
        相位偏移不影响首尾相等（无缝循环）。
        """
        total_weight = sum(weight for weight, _cycles in harmonics)
        value = 0.0
        for weight, cycles in harmonics:
            value += weight * math.sin(2.0 * math.pi * (
                cycles * (time / self.duration) + phase))
        return value / total_weight

    def build_curve(self, keys: Sequence[float],
                    harmonics: Sequence[tuple],
                    amplitude: float = 1.0,
                    phase: float = 0.0,
                    rest: Optional[float] = None) -> List[float]:
        """键形区间上的线性 Segments 数组 ``[t0, v0, 0, t, v, 0, t, v, ...]``。

        段编码按官方 Haru 样例实测对账（6 个官方文件与 Meta 逐项吻合）：
        前两个浮点是初始点（无前缀），其后**每段**先写段类型再写该段的点——
        0=线性(1 点)、1=贝塞尔(3 点：两控制点 + 终点)、2=阶跃(1 点)。
        生成器只用线性段，所以是 ``0, t, v`` 三元组重复。

        ``rest`` 是静止姿态的取值。必须来自参数声明而不是「离 0 最近的键」：
        眼睑的默认值是 1.0（睁开），按离 0 最近会取到 0.0，待机时眼睛就是闭的。
        """
        low, high = float(min(keys)), float(max(keys))
        if not high > low:
            raise ValueError(f"键形区间退化（{low}..{high}），无法生成曲线")
        default = (float(rest) if rest is not None
                   and low <= float(rest) <= high else self.rest_value(keys))
        times = self.sample_times()
        waves = [self.wave_at(t, harmonics, phase) for t in times]
        # 多次谐波叠加后峰值不再是 1，按自身峰值归一，再乘幅度：幅度 1 时
        # 曲线正好扫到键形两端，幅度小于 1 时按同一比例收窄。
        peak = max(abs(w) for w in waves)
        if peak <= 0.0:
            raise ValueError("谐波叠加后恒为 0，无法生成曲线")
        segments: List[float] = []
        for time, wave in zip(times, waves):
            wave = wave / peak * amplitude
            # 正负半周分别按到 max / min 的距离缩放：非对称参数（如 0..1 的
            # 嘴部开合）才不会一半行程被浪费或越界。
            value = (default + (high - default) * wave if wave >= 0.0
                     else default + (default - low) * wave)
            if segments:
                segments.append(0)            # 段类型：线性
            segments.append(round(time, 6))
            segments.append(round(value, 6))
        return segments

    def build_blink_curve(self, keys: Sequence[float],
                          rest: Optional[float] = None) -> List[float]:
        """睁开待着、偶尔眨到底：眼睑不能走连续正弦。

        实测（2026-11-01，工作台预览 singer）：正弦收窄到 0.8~1.0 时，180 帧里
        每帧都在微微开合，一次也没闭到底 —— 读起来是眯眼抽动，不是眨眼。
        ``rest`` 缺省取键形最大值（睁），闭眼端点取键形最小值（管线给眼睑的
        键形是 [0, 1]，0 才是闭上）。
        """
        low, high = float(min(keys)), float(max(keys))
        if not high > low:
            raise ValueError(f"键形区间退化（{low}..{high}），无法生成眨眼曲线")
        open_value = (float(rest) if rest is not None and low <= float(rest) <= high
                      else high)
        close = max(1e-3, _BLINK_CLOSE_SECONDS)
        hold = max(0.0, _BLINK_HOLD_SECONDS)
        reopen = max(1e-3, _BLINK_OPEN_SECONDS)
        starts = [self.duration * frac for frac in _BLINK_AT]

        def value_at(time: float) -> float:
            for start in starts:
                dt = time - start
                if dt < 0.0:
                    break
                if dt < close:
                    u = dt / close
                    eased = u * u * (3.0 - 2.0 * u)
                    return open_value + (low - open_value) * eased
                dt -= close
                if dt < hold:
                    return low
                dt -= hold
                if dt < reopen:
                    u = dt / reopen
                    eased = u * u * (3.0 - 2.0 * u)
                    return low + (open_value - low) * eased
            return open_value

        segments: List[float] = []
        for time in self.sample_times():
            if segments:
                segments.append(0)            # 段类型：线性
            segments.append(round(time, 6))
            segments.append(round(value_at(time), 6))
        return segments

    @staticmethod
    def rest_value(keys: Sequence[float]) -> float:
        """静止姿态 = 最接近 0 的那个键值（管线按 min/default/max 生成键形）。"""
        return float(min(keys, key=lambda k: abs(float(k))))

    # ------------------------------------------------------------------
    # 组装
    # ------------------------------------------------------------------

    def build_idle(self, drivable: Dict[str, Sequence[float]],
                   defaults: Optional[Dict[str, float]] = None
                   ) -> Optional[dict]:
        """drivable 为空时返回 None —— 没有可动的东西就不该产出动画文件。

        ``defaults`` 是参数声明里的默认值（模型静止姿态）。缺省时才退回
        「离 0 最近的键」，那只对以 0 为静止值的参数成立。
        """
        curves: List[Dict[str, Any]] = []
        for parameter_id in sorted(drivable):
            keys = [float(k) for k in drivable[parameter_id]]
            if len(keys) < 2:
                continue      # 单键形没有可插值的行程
            if max(keys) == min(keys):
                continue      # 键形全等 = 这个参数形变不出位移，排进曲线只会是噪声
            rest = (defaults or {}).get(parameter_id)
            if not self.full_range and idle_group(parameter_id) == _EYE_OPEN_GROUP:
                segments = self.build_blink_curve(keys, rest=rest)
            else:
                group = idle_group_index(parameter_id)
                amplitude = idle_amplitude(parameter_id)
                # Neutral-only channels belong to expressions and lip sync. A
                # constant idle curve overrides those controls and cannot move.
                if not self.full_range and amplitude == 0:
                    continue
                if self.full_range:
                    # 扫掠诊断只关心「打满键形两端」，因此统一用同一组无相位偏移的
                    # 谐波：相位一错开，采样网格就不再落在极值点上，量到的行程会比
                    # 键形区间短一截，验收判据也随之变松（实测 −29.5 vs −30.0）。
                    group, amplitude = 0, 1.0
                segments = self.build_curve(
                    keys,
                    HARMONIC_SETS[group % len(HARMONIC_SETS)],
                    amplitude=1.0 if self.full_range else amplitude,
                    phase=(group * _IDLE_PHASE_STEP) % 1.0,
                    rest=rest,
                )
            curves.append({
                "Target": "Parameter",
                "Id": parameter_id,
                "Segments": segments,
            })
        if not curves:
            return None

        # Segments 布局固定为 [t0,v0] + N 个 (0,t,v) 线性段：
        # 点数 = 段数 + 1（初始点），与官方 Meta 的计数语义一致。
        segment_count = sum((len(curve["Segments"]) - 2) // 3
                            for curve in curves)
        point_count = sum((len(curve["Segments"]) - 2) // 3 + 1
                          for curve in curves)
        # Meta 的字段集与计数语义按官方 Haru 样例核实
        # （tools/probe_motion3_meta_semantics.py）。漏掉 TotalPointCount 会让
        # 内核在 LoadModelJson 里直接段错误 —— 它按这个数分配缓冲。
        return {
            "Version": 3,
            "Meta": {
                "Duration": round(self.duration, 6),
                "Fps": self.fps,
                "Loop": True,
                "AreBeziersRestricted": True,
                "CurveCount": len(curves),
                "TotalSegmentCount": segment_count,
                "TotalPointCount": point_count,
                "UserDataCount": 0,
                "TotalUserDataSize": 0,
            },
            "Curves": curves,
        }

    # ------------------------------------------------------------------
    # 关键帧动作
    # ------------------------------------------------------------------

    def times_for(self, duration: float) -> List[float]:
        """按 fps 采样一条 ``duration`` 秒曲线的时间轴（含首尾）。"""
        if duration <= 0:
            raise ValueError("duration 必须为正")
        steps = int(round(duration * self.fps))
        times = [round(i / self.fps, 6) for i in range(steps + 1)]
        end = round(duration, 6)
        if times[-1] < end:
            times.append(end)
        elif times[-1] > end:
            times[-1] = end
        return times

    @staticmethod
    def _frame_value(frames: Sequence[tuple], frac: float) -> float:
        """在关键帧表上做缓入缓出（smoothstep）插值；``frac`` 是 0..1 的时间占比。

        相比生硬的折线插值，三次 Hermite 缓入缓出消除极值处的速度突变，
        同时严格落在相邻关键帧区间 ``[v0, v1]`` 内（无过冲越界风险）。
        """
        pts = sorted((float(t), float(v)) for t, v in frames)
        if not pts:
            return 0.5
        if frac <= pts[0][0]:
            return pts[0][1]
        if frac >= pts[-1][0]:
            return pts[-1][1]
        for (t0, v0), (t1, v1) in zip(pts, pts[1:]):
            if frac <= t1:
                span = t1 - t0
                if span <= 0:
                    return v1
                u = (frac - t0) / span
                eased = u * u * (3.0 - 2.0 * u)
                return v0 + (v1 - v0) * eased
        return pts[-1][1]

    def build_keyframed(
        self,
        drivable: Dict[str, Sequence[float]],
        defaults: Optional[Dict[str, float]],
        tracks: Dict[str, Sequence[tuple]],
        loop: bool,
        duration: Optional[float] = None,
    ) -> Optional[dict]:
        """按关键帧表生成一组动作曲线。

        关键帧值是该参数**键形区间内的归一化位置**（0=最小值，1=最大值），
        采样时映射回真实键值，因此天然不会越出已编译的键形 —— 与 ``build_idle``
        的约束一致（越界只能外推，画面会乱）。

        只保留 ``drivable`` 里真实存在、且键形非退化的参数：缺参数的模型不会
        得到「文件齐全但画面不动」的假动作。
        """
        dur = float(duration if duration is not None else self.duration)
        if dur <= 0:
            raise ValueError("duration 必须为正")
        times = self.times_for(dur)
        curves: List[Dict[str, Any]] = []

        for parameter_id, frames in tracks.items():
            keys = [float(k) for k in (drivable.get(parameter_id) or [])]
            if len(keys) < 2:
                continue
            low, high = float(min(keys)), float(max(keys))
            if not high > low:
                continue
            pts = sorted((float(t), float(v)) for t, v in frames)
            if loop and len(pts) >= 2 and abs(pts[0][1] - pts[-1][1]) > 1e-9:
                # 循环动作首尾不同会导致环回跳变：以首帧为准收口。
                pts = pts[:-1] + [(pts[-1][0], pts[0][1])]
            segments: List[float] = []
            for time_point in times:
                frac = time_point / dur
                pos = min(1.0, max(0.0, self._frame_value(pts, frac)))
                value = low + (high - low) * pos
                if segments:
                    segments.append(0)        # 段类型：线性
                segments.append(round(time_point, 6))
                segments.append(round(value, 6))
            curves.append({
                "Target": "Parameter",
                "Id": parameter_id,
                "Segments": segments,
            })

        if not curves:
            return None

        segment_count = sum((len(c["Segments"]) - 2) // 3 for c in curves)
        point_count = sum((len(c["Segments"]) - 2) // 3 + 1 for c in curves)
        return {
            "Version": 3,
            "Meta": {
                "Duration": round(dur, 6),
                "Fps": self.fps,
                "Loop": bool(loop),
                "AreBeziersRestricted": True,
                "CurveCount": len(curves),
                "TotalSegmentCount": segment_count,
                "TotalPointCount": point_count,
                "UserDataCount": 0,
                "TotalUserDataSize": 0,
            },
            "Curves": curves,
        }

    def build_action_set(
        self,
        drivable: Dict[str, Sequence[float]],
        defaults: Optional[Dict[str, float]] = None,
    ) -> Dict[str, dict]:
        """生成出厂动作组：idle + 关键帧动作（缺参数的组自动跳过）。

        返回 ``{组名: motion3 文档}``，可直接交给 ``export_to_directory``。
        组名与 Cubism 的 Motions 键一致，前端 ``playMotion(group)`` 就能点名播放。
        """
        documents: Dict[str, dict] = {}
        idle = self.build_idle(drivable, defaults=defaults)
        if idle is not None:
            documents["idle"] = idle
        for group, spec in _ACTION_SPECS.items():
            # ``requires``：这组动作依赖的参数必须**真能驱动**（有键形）才产出。
            # 只按「表里出现过的参数」过滤不够 —— 那样 walk 会在没腿的模型上
            # 只剩躯干晃动，产出名字对、画面对不上的假动作。
            required = spec.get("requires") or ()
            if any(pid not in drivable for pid in required):
                continue
            document = self.build_keyframed(
                drivable,
                defaults,
                spec["tracks"],
                loop=bool(spec["loop"]),
                duration=float(spec["duration"]),
            )
            if document is not None:
                documents[group] = document
        return documents

    # ------------------------------------------------------------------
    # 落盘
    # ------------------------------------------------------------------

    def export_to_directory(self, output_dir: str, character_name: str,
                            motions: Dict[str, dict]) -> Dict[str, List[dict]]:
        """写出 motion 文件，返回可直接塞进 FileReferences.Motions 的清单。

        必须按 Cubism Editor 的方式**带缩进**写，不能压成单行：实测
        （tools/bisect_motion_encoding.py + tools/diag_extra_motion.py）同一份
        内容 —— tab 缩进与 2 空格缩进能被 live2d-py 0.7.0.4 的加载路径接受并
        真的驱动参数；紧凑单行（无论逗号后有没有空格、无论每个元素是否换行）
        一律 `Load extra motion failed`，参数一动不动。官方 Haru 的 motion 文件
        本身就是 tab 缩进的。机制未证实，但改的是它的二进制，产物侧只能照官方
        写法来。
        """
        out = Path(output_dir) / "motions"
        out.mkdir(parents=True, exist_ok=True)
        manifest: Dict[str, List[dict]] = {}
        for group, document in motions.items():
            filename = f"{character_name}_{group}_00.motion3.json"
            (out / filename).write_text(dumps_motion(document),
                                        encoding="utf-8")
            manifest.setdefault(group, []).append({
                "File": f"motions/{filename}",
                # 淡入淡出用 Editor 默认的 0.5 秒，与官方 Haru 的写法一致
                "FadeInTime": 0.5,
                "FadeOutTime": 0.5,
            })
        return manifest

    def export_commercial_animation_pack(
        self,
        output_dir: str,
        drivable: Dict[str, Sequence[float]],
        defaults: Optional[Dict[str, float]] = None,
    ) -> Dict[str, Any]:
        """Write commercial 60fps ``Animation/`` clips (``IDLE.motion3.json``,
        ``TrackingLost.motion3.json``, plus action clips) and ``Animation/manifest.json``.
        """
        out = Path(output_dir) / "Animation"
        out.mkdir(parents=True, exist_ok=True)
        saved_fps = self.fps
        try:
            self.fps = 60.0
            docs = self.build_action_set(drivable, defaults=defaults)
        finally:
            self.fps = saved_fps

        file_map = {
            "idle": "IDLE.motion3.json",
            "tracking_lost": "TrackingLost.motion3.json",
        }
        clips: Dict[str, Dict[str, Any]] = {}
        for group, document in docs.items():
            fname = file_map.get(group, f"{group}.motion3.json")
            raw_text = dumps_motion(document)
            (out / fname).write_text(raw_text, encoding="utf-8")
            meta = document["Meta"]
            clips[group] = {
                "file": f"Animation/{fname}",
                "fps": float(meta["Fps"]),
                "duration": float(meta["Duration"]),
                "loop": bool(meta["Loop"]),
                "curve_count": int(meta["CurveCount"]),
                "segment_count": int(meta["TotalSegmentCount"]),
                "point_count": int(meta["TotalPointCount"]),
            }

        manifest = {
            "schema_version": 1,
            "standard_profile": "vts_60fps_animation_pack_v1",
            "fps": 60.0,
            "idle_file": clips["idle"]["file"] if "idle" in clips else "",
            "tracking_lost_file": clips["tracking_lost"]["file"] if "tracking_lost" in clips else "",
            "clip_count": len(clips),
            "clips": clips,
        }
        (out / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return manifest


def validate_motion3_document(document: Dict[str, Any], raw_text: Optional[str] = None) -> tuple:
    """Validate motion3.json Meta counts, loop endpoint continuity, and decimal formatting."""
    errors: List[str] = []
    if document.get("Version") != 3:
        errors.append(f"Version must be 3, got {document.get('Version')!r}")
    meta = document.get("Meta") or {}
    curves = document.get("Curves") or []
    if meta.get("CurveCount") != len(curves):
        errors.append("Meta.CurveCount mismatch")
    seg_total = sum((len(c.get("Segments") or []) - 2) // 3 for c in curves)
    pt_total = sum((len(c.get("Segments") or []) - 2) // 3 + 1 for c in curves)
    if meta.get("TotalSegmentCount") != seg_total:
        errors.append("Meta.TotalSegmentCount mismatch")
    if meta.get("TotalPointCount") != pt_total:
        errors.append("Meta.TotalPointCount mismatch")
    if meta.get("Loop"):
        for c in curves:
            segs = c.get("Segments") or []
            if len(segs) >= 5:
                v0, v1 = float(segs[1]), float(segs[-1])
                if abs(v0 - v1) > 1e-4:
                    errors.append(f"Loop curve {c.get('Id')} discontinuity: {v0} vs {v1}")
    if raw_text is not None and _EXPONENT_NUMBER.search(raw_text):
        errors.append("Scientific notation found in motion3.json")
    return len(errors) == 0, errors
