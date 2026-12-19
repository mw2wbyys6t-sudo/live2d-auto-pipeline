#!/usr/bin/env python3
"""把分层结果绑到一套 2D 骨架上，导出网页可直接播放的 ``rig.json``。

分工（与仓库既有模块的关系）
----------------------------
* 蒙皮权重 **复用** ``live2d_builder.mesh.generator.MeshGenerator.compute_bone_weights``：
  它把每个顶点分给「所属骨骼 + 父骨骼」，按到枢轴的距离倒数加权并保证每行和为 1。
  这里把"网格顶点"换成"形变网格的格点"，权重模型完全一致，不另造一套算法。
* 骨骼枢轴按**生成素材的确切几何**给出（肩、肘、胯、膝、颈根都是画的时候就知道的
  坐标），不像自动绑骨那样靠语义层名猜——本测试要的是"绑定正确"，不是"绑定鲁棒"。
* 与 moc3 的关系：这里**不碰** moc3 编译器与 Cubism 验收链路，只产出网页播放用的
  轻量 rig（骨架 + 每层形变网格 + 权重 + 动作曲线定义）。

侧别约定（重要）
----------------
骨骼名里的 ``L``/``R`` 指**画面左右**（``x < midline`` 为 L）。合成器产出的层名
沿用解剖学左右（角色的左手在画面右侧），所以 ``thigh_L`` 这类层会被绑到画面
右侧的骨骼上——绑定按**层包围盒中心**判侧，与层名的 L/R 无关。

为什么还保留"按关节拆层"
------------------------
合成器通常已经把 ``leg_L`` 拆成 ``thigh_L``/``calf_L``，但后端不同、素材不同时会
输出整块的 ``arms``/``legs``。那种情况按中线与肘/膝高度把一层裁成可独立驱动的
几块（像素不变，拆完的合成图与拆前逐像素一致，见 ``split_identity_error``）。

用法::

    python tools/visual_rig.py --layers output/visual_test_20261215/layers_self_split \
        --out output/visual_test_20261215/player
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from live2d_builder.mesh.generator import MeshGenerator  # noqa: E402

#: 基准画布与基准中线：**只在素材里没有任何可识别的部件掩码时**兜底使用。
CANVAS = (600, 900)
BASE_MID_X = 300

#: 骨架层级（13 根，顺序即父先子后）::

#:     root ─ spine ─ chest ─ neck ─ head
#:              ├ arm_upper_L ─ arm_forearm_L
#:              └ arm_upper_R ─ arm_forearm_R
#:     root ─ thigh_L ─ shin_L / thigh_R ─ shin_R

#: 枢轴**不写死**：由 :func:`derive_layout` 从部件掩码解出来（肩=手臂层顶端、
#: 肘=上臂/前臂交界、胯=腿层顶端、膝=大腿/小腿交界、颈=下巴）。写死 600×900
#: 的坐标会让 900×1600 的素材整套骨架错位——上一版就是这么错的。
BONE_TREE: List[Tuple[str, Optional[str]]] = [
    ("root", None),
    ("spine", "root"),
    ("chest", "spine"),
    ("neck", "chest"),
    ("head", "neck"),
    ("arm_upper_L", "chest"),
    ("arm_forearm_L", "arm_upper_L"),
    ("arm_upper_R", "chest"),
    ("arm_forearm_R", "arm_upper_R"),
    ("leg_hip_L", "root"),
    ("thigh_L", "leg_hip_L"),
    ("shin_L", "thigh_L"),
    ("leg_hip_R", "root"),
    ("thigh_R", "leg_hip_R"),
    ("shin_R", "thigh_R"),
]

#: 根级 rotation 的骨骼：ArmRotation / LegRotation 在 Cubism 里是不继承
#: BodySway 的独立参数。播放器用「解析场」把它们接到身体锚点上（见
#: ``player.js`` 的 ``resolveRootRotation``），保证肩/胯始终跟着躯干。
ROOT_LEVEL_BONES: Dict[str, str] = {
    "arm_upper_L": "shoulder_L", "arm_forearm_L": "shoulder_L",
    "arm_upper_R": "shoulder_R", "arm_forearm_R": "shoulder_R",
    "thigh_L": "hip_L", "shin_L": "hip_L",
    "thigh_R": "hip_R", "shin_R": "hip_R",
}

PARENT = dict(BONE_TREE)

#: 关键词 -> 骨骼基名（``*`` 表示按包围盒中心判画面左右）。
HEAD_PARTS = ("hair", "face", "eye", "irides", "eyelid", "eyewhite", "tear",
              "cheek", "brow", "mouth", "nose", "ear")
ARM_UPPER = ("arm_upper", "upper_arm", "arm")
ARM_FORE = ("arm_lower", "forearm", "elbow", "hand", "cuff")
THIGH = ("thigh", "leg_upper", "leg")
SHIN = ("calf", "leg_lower", "sock", "boot", "legwear", "footwear", "shoe")

#: 需要按关节拆开的"整块"层（合成器已经拆过时不会命中）。
#: ``joint`` 指向 :func:`derive_layout` 解出的关节高度，不再写死像素值。
SPLIT = {
    "arms": {"joint": "elbow"},
    "hands": {"joint": None},
    "legs": {"joint": "knee"},
}

#: 设计规范（权威数值）。rig.json 原样带出，播放器与校验脚本都读这一份，
#: 避免"文档写 0.5s、代码写 0.35s"这种漂移。
DESIGN_SPEC: Dict[str, object] = {
    "container": {"duration_s": 12.0, "fps": 30, "switch_fade_s": 0.5},
    "bone_count": 15,
    "root_level_rotation": {
        "bones": sorted(ROOT_LEVEL_BONES),
        "rule": "ArmRotation/LegRotation 是根级 rotation，不继承 BodySway；"
                "由解析场把骨骼世界矩阵接到肩/胯锚点上，保证肩/胯跟随躯干",
    },
    "thresholds_px": {
        "head": 1.0, "torso": 1.5, "shoulder": 2.0, "wrist": 1.5,
        "elbow": 1.5, "hip": 2.0, "knee": 1.5,
    },
    "new_transparent_ratio": 0.0002,
    "jitter_px": 0.35,
    "mapping_notes": [
        "ParamAngleX（点头）在 2D 播放器里按 1°≈1px 的纵向位移近似",
        "ParamAngleY（转头）按 1°≈1px 的横向位移近似",
        "ParamAngleZ 直接用头部骨骼旋转（度）",
        "ParamBreath 1.0 ≈ 8px 的胸部起伏（px_per_unit=8）",
        "ParamMouthOpenY 驱动嘴层纵向缩放 1+3·v（±0.15 → ±45%）",
    ],
}

#: 参数表：参数名 -> 单位/范围/周期/idle 幅度。左右参数分开登记，禁止被
#: ``idle_group`` 合并（否则左右手臂会同步成一个整体）。
PARAM_TABLE: Dict[str, Dict[str, object]] = {
    "ParamBreath": {"unit": "normalized", "min": 0.0, "max": 1.0,
                    "period_s": 4.0, "idle_amp": 0.34, "px_per_unit": 8.0},
    "ParamAngleX": {"unit": "deg", "min": -3.6, "max": 3.6,
                    "period_s": 6.0, "idle_amp": 3.6},
    "ParamAngleY": {"unit": "deg", "min": -2.4, "max": 2.4,
                    "period_s": 6.0, "idle_amp": 2.4},
    "ParamAngleZ": {"unit": "deg", "min": -1.2, "max": 1.2,
                    "period_s": 6.0, "idle_amp": 1.2},
    "ParamArmL": {"unit": "deg", "min": -6.0, "max": 6.0, "period_s": 4.0,
                  "idle_amp": 2.0, "root_level": True, "follows": "shoulder_L"},
    "ParamArmR": {"unit": "deg", "min": -6.0, "max": 6.0, "period_s": 4.0,
                  "idle_amp": -2.0, "root_level": True, "follows": "shoulder_R"},
    "ParamArmForearmL": {"unit": "deg", "min": -6.0, "max": 6.0, "period_s": 4.0,
                         "idle_amp": 2.5, "lag_cycle": 0.10,
                         "root_level": True, "follows": "shoulder_L"},
    "ParamArmForearmR": {"unit": "deg", "min": -6.0, "max": 6.0, "period_s": 4.0,
                         "idle_amp": -2.5, "lag_cycle": 0.10,
                         "root_level": True, "follows": "shoulder_R"},
    "ParamLegL": {"unit": "deg", "min": -6.0, "max": 6.0, "period_s": 4.0,
                  "idle_amp": 3.0, "root_level": True, "follows": "hip_L"},
    "ParamLegR": {"unit": "deg", "min": -6.0, "max": 6.0, "period_s": 4.0,
                  "idle_amp": 3.0, "root_level": True, "follows": "hip_R"},
    "ParamLegShinL": {"unit": "deg", "min": -6.0, "max": 6.0, "period_s": 4.0,
                      "idle_amp": -2.0, "root_level": True, "follows": "hip_L"},
    "ParamLegShinR": {"unit": "deg", "min": -6.0, "max": 6.0, "period_s": 4.0,
                      "idle_amp": -2.0, "root_level": True, "follows": "hip_R"},
    "ParamMouthOpenY": {"unit": "ratio", "min": -0.15, "max": 0.15,
                        "period_s": 6.0, "idle_amp": 0.15},
    # 眨眼不是正弦循环（一次闭合只有 100~150ms），曲线表达不了这个脉冲，所以
    # 登记进参数表只为了**夹取范围 + motion3 参数声明**，实际值由播放器的眨眼
    # 状态机每帧写进参数（见 player.js 的 blinkClosure）。
    "ParamEyeClose": {"unit": "ratio", "min": 0.0, "max": 1.0,
                      "period_s": 4.0, "idle_amp": 0.0,
                      "note": "0=睁眼，1=全闭；播放器状态机驱动，动作曲线里恒为 0"},
    # 身体摇摆（舞蹈用）：绕胸/脊柱的缓慢左右摆，待机幅度 0 不驱动。
    "ParamBodyAngleZ": {"unit": "deg", "min": -4.0, "max": 4.0,
                        "period_s": 6.0, "idle_amp": 0.0},
    # 重心横移（舞蹈用）：整体左右挪几像素。旋转会剪开肩缝（实测 3° 就把肩接缝
    # 顶到 2.5px），横移是刚体平移，不产生接缝差，所以摆动的"幅度"主要交给它。
    "ParamBodyShift": {"unit": "px", "min": -10.0, "max": 10.0,
                       "period_s": 6.0, "idle_amp": 0.0},
}

#: 参数 -> 骨骼通道。``scale`` 把参数值换算成通道单位（度 / 像素）。
PARAM_MAP: Dict[str, List[Dict[str, object]]] = {
    # 呼吸同时抬 root（裙/腰带跟着呼吸）与 chest（胸口起伏）：只驱动 chest 时
    # 挂在 root 上的下装是静止的，"整张人物都在动"就不成立。
    "ParamBreath": [{"bone": "root", "channel": "ty", "scale": -2.4},
                    {"bone": "chest", "channel": "ty", "scale": -8.0}],
    "ParamAngleX": [{"bone": "head", "channel": "ty", "scale": 1.0}],
    "ParamAngleY": [{"bone": "head", "channel": "tx", "scale": 1.0}],
    "ParamAngleZ": [{"bone": "head", "channel": "rot", "scale": 1.0}],
    "ParamArmL": [{"bone": "arm_upper_L", "channel": "rot", "scale": 1.0}],
    "ParamArmR": [{"bone": "arm_upper_R", "channel": "rot", "scale": 1.0}],
    "ParamArmForearmL": [{"bone": "arm_forearm_L", "channel": "rot", "scale": 1.0}],
    "ParamArmForearmR": [{"bone": "arm_forearm_R", "channel": "rot", "scale": 1.0}],
    # 髋辅助骨：吃 thigh 旋转的 1.0 倍（scale 1 = 参数值即角度）。待机动作里这两
    # 个参数的 amp 全是 0（见 _pad_motions），所以静止姿态与 28px 贴缝带标定不受
    # 影响；舞蹈动作才用它们做左右反向的胯部转动。
    "ParamLegHipL": [{"bone": "leg_hip_L", "channel": "rot", "scale": 1.0}],
    "ParamLegHipR": [{"bone": "leg_hip_R", "channel": "rot", "scale": 1.0}],
    "ParamLegL": [{"bone": "thigh_L", "channel": "rot", "scale": 1.0}],
    "ParamLegR": [{"bone": "thigh_R", "channel": "rot", "scale": 1.0}],
    "ParamLegShinL": [{"bone": "shin_L", "channel": "rot", "scale": 1.0}],
    "ParamLegShinR": [{"bone": "shin_R", "channel": "rot", "scale": 1.0}],
    # 身体摇摆：胸椎各转一部分，叠加起来才是"整个人在摆"而不是"胸在扭"。
    "ParamBodyAngleZ": [{"bone": "chest", "channel": "rot", "scale": 1.0},
                        {"bone": "spine", "channel": "rot", "scale": 0.5}],
    # 重心横移：整幅平移（刚体），不剪接缝。
    "ParamBodyShift": [{"bone": "root", "channel": "tx", "scale": 1.0}],
}

#: 参数 -> 图层缩放（嘴、眼睛没有独立骨骼，用图层纵向缩放表达开合）。
PARAM_LAYER_MAP: Dict[str, Dict[str, object]] = {
    "ParamMouthOpenY": {"prefixes": ["mouth", "lip"], "axis": "y", "scale": 3.0},
    # 眨眼：只压缩**眼睛本身**的层（eyelid/eyewhite/irides/eye_pupil/eyes_/tear），
    # 眉毛(eyebrow)、腮红(cheek)不参与——名字前缀不同，不会命中。泪光层也跟着压缩，
    # 否则眼睛闭上了、高光还浮在原地。
    # mode=geometry：压缩的是**形变网格的纵向尺寸**（眼睛整体变薄、露出下面的皮肤），
    # 不是采样区域——采样压缩只会把眼睛放大，看起来不会闭眼。
    # 1 + (-0.88)·close：睁眼 1.00、全闭 0.12。
    "ParamEyeClose": {"prefixes": ["eyelid", "eyewhite", "irides", "eye_pupil", "eyes_", "tear"],
                      "axis": "y", "scale": -0.88, "mode": "geometry"},
}

#: 动作曲线：动作名 -> {参数: {amp, period, phase}}。
#: ``amp`` 是**参数本单位**的幅度（度 / 归一化 / ratio），``period`` 是周期（秒），
#: ``phase`` 是相位（0~1 圈）。所有周期都是 12s 的整除因子，容器循环处无缝。
MOTIONS: Dict[str, Dict[str, Dict[str, float]]] = {
    "idle": {
        # 呼吸 4s / 0.34
        "ParamBreath": {"amp": 0.34, "period": 4.0, "phase": 0.0},
        # 头 6s：±3.6 / 2.4 / 1.2
        "ParamAngleX": {"amp": 3.6, "period": 6.0, "phase": 0.0},
        "ParamAngleY": {"amp": 2.4, "period": 6.0, "phase": 0.25},
        "ParamAngleZ": {"amp": 1.2, "period": 6.0, "phase": 0.0},
        # 手臂 ±2.0 / 前臂 ±2.5，左右反号，前臂滞后 0.10 圈
        "ParamArmL": {"amp": 2.0, "period": 4.0, "phase": 0.0},
        "ParamArmR": {"amp": -2.0, "period": 4.0, "phase": 0.0},
        "ParamArmForearmL": {"amp": 2.5, "period": 4.0, "phase": 0.10},
        "ParamArmForearmR": {"amp": -2.5, "period": 4.0, "phase": 0.10},
        # 腿踏步：左右反相，小腿跟着摆
        "ParamLegL": {"amp": 3.0, "period": 4.0, "phase": 0.0},
        "ParamLegR": {"amp": 3.0, "period": 4.0, "phase": 0.5},
        "ParamLegShinL": {"amp": -2.0, "period": 4.0, "phase": 0.25},
        "ParamLegShinR": {"amp": -2.0, "period": 4.0, "phase": 0.75},
        # 嘴 6s ±0.15
        "ParamMouthOpenY": {"amp": 0.15, "period": 6.0, "phase": 0.25},
    },
    "head_sway": {
        "ParamAngleZ": {"amp": 6.0, "period": 3.0, "phase": 0.0},
        "ParamAngleY": {"amp": 2.4, "period": 3.0, "phase": 0.25},
    },
    "arm_swing": {
        "ParamArmL": {"amp": 6.0, "period": 3.0, "phase": 0.0},
        "ParamArmR": {"amp": -6.0, "period": 3.0, "phase": 0.0},
        "ParamArmForearmL": {"amp": 4.5, "period": 3.0, "phase": 0.10},
        "ParamArmForearmR": {"amp": -4.5, "period": 3.0, "phase": 0.10},
    },
    "leg_walk": {
        "ParamLegL": {"amp": 6.0, "period": 3.0, "phase": 0.0},
        "ParamLegR": {"amp": 6.0, "period": 3.0, "phase": 0.5},
        "ParamLegShinL": {"amp": -4.0, "period": 3.0, "phase": 0.25},
        "ParamLegShinR": {"amp": -4.0, "period": 3.0, "phase": 0.75},
    },
    # 舞蹈：所有周期都是 3/4/6s，最小公倍数 12s，正好等于容器时长——
    # 所以整个组合每 12s 精确重复一次，容器回绕处参数连续（无跳变）。
    # 舞蹈：所有周期都是 3/4/6s，最小公倍数 12s，正好等于容器时长——
    # 所以整个组合每 12s 精确重复一次，容器回绕处参数连续（无跳变）。
    # 幅度是**按接缝阈值标定**的：肘/肩接缝每多转 1° 大约多开 1.2px（AI 素材的
    # 前臂层最敏感），±6° 的臂摆会把肘缝顶到 2.5–6.9px。所以"跳"的观感交给
    # 节奏（3s 臂/踏步、6s 摇摆/胯、4s 呼吸）与重心横移，关节角度保持在阈值内。
    # 舞蹈参数来自参考片**逐帧测量**（pexels 9499408 棚拍 25fps/22.5s，另一条
    # pexels 3524778 复核）：重心/竖直起伏主周期 5.63s（两条片 5.42–5.63s）、
    # 身体宽度（手臂开合）4.50s、肩相对胯 **超前 0.44s**、脚相对重心 **超前 0.40s**。
    # 12s 容器要求周期整除 12，取最近的合法值：摇摆 6.0（+6%）、手臂 4.0（-11%）、
    # 踏步 3.0（≈摇摆的一半）。相位按 0.44s/6s=0.073 圈折算。
    "dance": {
        "ParamBodyAngleZ": {"amp": 0.5, "period": 6.0, "phase": 0.0},
        "ParamBodyShift": {"amp": 7.0, "period": 6.0, "phase": 0.0},
        "ParamBreath": {"amp": 0.30, "period": 4.0, "phase": 0.0},
        "ParamAngleX": {"amp": 3.6, "period": 6.0, "phase": 0.25},
        "ParamAngleY": {"amp": 2.4, "period": 6.0, "phase": 0.5},
        "ParamAngleZ": {"amp": 1.2, "period": 3.0, "phase": 0.0},
        "ParamArmL": {"amp": 2.5, "period": 4.0, "phase": 0.0},
        "ParamArmR": {"amp": -2.5, "period": 4.0, "phase": 0.0},
        "ParamArmForearmL": {"amp": 1.0, "period": 4.0, "phase": 0.10},
        "ParamArmForearmR": {"amp": -1.0, "period": 4.0, "phase": 0.10},
        "ParamLegL": {"amp": 3.3, "period": 3.0, "phase": 0.067},
        "ParamLegR": {"amp": 3.3, "period": 3.0, "phase": 0.567},
        "ParamLegShinL": {"amp": -2.0, "period": 3.0, "phase": 0.317},
        "ParamLegShinR": {"amp": -2.0, "period": 3.0, "phase": 0.817},
        "ParamLegHipL": {"amp": 2.5, "period": 6.0, "phase": -0.073},
        "ParamLegHipR": {"amp": -2.5, "period": 6.0, "phase": -0.073},
        "ParamMouthOpenY": {"amp": 0.10, "period": 6.0, "phase": 0.25},
    },
}

#: 网页里的动作组合：``parts`` 列出的子动作同时叠加（参数会按 PARAM_TABLE 夹取）。
MOTION_PRESETS: Dict[str, Dict[str, object]] = {
    "idle": {"label": "待机（呼吸+头+臂+腿踏步+嘴）", "parts": ["idle"]},
    "head_sway": {"label": "头部摆动", "parts": ["head_sway"]},
    "arm_swing": {"label": "手臂摆动（±6°）", "parts": ["arm_swing"]},
    "leg_walk": {"label": "腿部踏步（±6°）", "parts": ["leg_walk"]},
    "all": {"label": "呼吸 + 头摆 + 臂摆", "parts": ["idle", "head_sway", "arm_swing"]},
    "full": {"label": "全动作（含腿部踏步）",
             "parts": ["idle", "head_sway", "arm_swing", "leg_walk"]},
    "dance": {"label": "舞蹈（12s 循环：摇摆+胯肩+臂+踏步+头）", "parts": ["dance"]},
}

#: 形变网格的目标格边长（像素）：越小越平滑，代价是网页每帧的三角形数量。
#: 80px 时关节处的权重在格内无法形成梯度，30fps 下裂缝会到 2px 以上。
#: 48px + 锐化 1.5 + 跨层平滑（半径 2.5 格、4 次、λ=0.6）是实测扫描出来的：
#: 两张素材的关节裂缝分别落在 1.75px / 0.48px，均在规范阈值内
#: （扫描记录见 docs/audit/EXECUTION_LOG.md）。
CELL_PX = 48

#: 反距离权重的锐化指数（1 = 不锐化）。见 ``_layer_entry`` 的说明。
WEIGHT_SHARPEN = 1.5

#: 定向 glue（按 seams[].pairs 顶点对）与肩线过渡的开关：实测对肩缝无改善且会让
#: edge_lost 从 0 涨到 2.3k~13.7k px，默认关闭，保留代码与数据供复核。
TARGETED_GLUE = False
SHOULDER_BLEND = False

#: glue 的配对半径（px）：接缝两侧顶点在这个距离内就强制共用平均权重。
GLUE_PX = 14.0

#: 髋辅助骨的过渡半径（px）：髋关节附近这个范围内的顶点分一部分权重给 leg_hip_*。
HIP_BLEND_PX = 0.0

#: 胯缝刚性带的半宽（px）：贴缝这个范围内的顶点权重被拉平成同一行。
SEAM_REFINE_BONES = ("root", "thigh_L", "thigh_R",
                     "arm_upper_L", "arm_upper_R", "arm_forearm_L", "arm_forearm_R",
                     # 颈/膝：审计里这两处接缝的对齐顶点最少（颈 0~6 对、膝 1~3 对），
                     # 补一圈 28px 网格，权重过渡才有顶点可落。
                     "neck", "shin_L", "shin_R")
SEAM_CELL_PX = 28.0

#: 手臂段网格边长（px）：抬臂 75° 时肘/肩位移场在格内的插值误差按 h² 增长，
#: 实测 28px → 4.4px 的假缝、18px → 1px 以内；手臂层面积小，加密代价可控。
ARM_CELL_PX = 18.0

#: 关节附近网格的加密上限（px）：抬臂 75° 时肘部离转轴只有几十像素，位移场在格内的
#: **线性插值误差**约为 (θ²/R)·h²/8。实测 28px 就够（肘缝 0.0px），再细只会拖 FPS，
#: 所以手臂/胸颈都回到 SEAM_CELL_PX，不做单独加密。

HIP_STRIP_PX = 0.0  # 实测无效（胯缝配对多数远离髋枢轴，带没盖住），见审计日志  # 实测开启只会让 hip_L 从 2.79 涨到 3.31（原因见审计日志）

#: 每个顶点给"自己那根骨骼"保留的最小权重份额。跨层平滑会把手脚零件的权重抹给
#: 邻居（合成素材靴子层 45% 跑到 root，脚就不跟腿动了）；下限保证每层主导骨骼
#: 必是自己的骨骼，同时接缝仍有 60% 权重可以共享。
MIN_OWN_SHARE = 0.0


def _pad_motions(motions: Dict[str, Dict[str, Dict[str, Dict[str, float]]]]
                 ) -> Dict[str, Dict[str, Dict[str, Dict[str, float]]]]:
    """把每个子动作补齐到**全部参数**（缺的写成 amp 0）。

    动机：动作切换时，"新动作引入旧动作没有的参数"在播放器里只能瞬间跳到新值
    ——切到 head_sway 时 ParamMouthOpenY 从 0.15 直接落 0，一帧跳 50% 参数区间
    （质量侧验收工具按 updateMotion 语义算出来的就是这个数）。把每个动作都显式
    声明全部参数（不驱动时 amp=0），切换才能整段交叉淡化；数值上 amp=0 不改变
    任何姿态。
    """
    names = sorted({name for curves in motions.values() for name in curves})
    out: Dict[str, Dict[str, Dict[str, Dict[str, float]]]] = {}
    for part, curves in motions.items():
        padded = {name: dict(curves[name]) for name in curves}
        for name in names:
            if name not in padded:
                padded[name] = {"amp": 0.0, "period": float(
                    (PARAM_TABLE.get(name) or {}).get("period_s") or 4.0), "phase": 0.0}
        out[part] = padded
    return out


MOTIONS = _pad_motions(MOTIONS)


def _normalise(name: str) -> str:
    return name.strip().lower().replace("-", "_").replace(" ", "_")


def side_of(x_center: float, mid_x: float = BASE_MID_X) -> str:
    """**画面**左右：``x < 中线`` 记 L（与浏览器里的 ``x ∈ [0, W)`` 一致）。"""
    return "L" if x_center < mid_x else "R"


def anatomical_side(screen_side: str) -> str:
    """画面侧 -> 角色自身侧（互为镜像）。

    骨骼名必须和**图层名**用同一套侧别：合成器的层名是解剖学左右（``boot_L``
    是角色左脚，画在画面右侧）。早先骨骼按画面侧命名，于是 ``boot_L`` 被绑到
    ``shin_R``——物理上没错（确实在画面右侧），但审计时看起来像绑错，质量侧
    复核就是这么报的（boot_L→shin_R、hand_l_lower→arm_forearm_R）。
    现在统一为：**骨骼名的 L/R = 角色自身的左/右**，画面位置由 ``x`` 决定。
    """
    return "R" if screen_side == "L" else "L"


#: 判定部件组的关键词（用于 :func:`derive_layout` 从掩码解关节）。
GROUP_KEYS: Dict[str, Tuple[str, ...]] = {
    "head": ("hair", "face", "eye", "irides", "eyelid", "eyewhite", "tear",
             "cheek", "brow", "mouth", "nose", "ear"),
    "torso": ("clothes", "torso", "chest", "waist", "collar", "neck", "sleeve",
              "skirt", "bottomwear", "lining", "brooch", "pendant"),
    "arm": ("arm", "hand", "cuff", "armwear", "handwear"),
    "leg": ("thigh", "calf", "leg", "sock", "boot", "legwear", "footwear"),
}


def _bbox_of(mask: np.ndarray) -> Optional[Tuple[int, int, int, int]]:
    ys, xs = np.nonzero(mask)
    if ys.size == 0:
        return None
    return int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())


def _group_mask(masks: Dict[str, np.ndarray],
                keys: Sequence[str]) -> Optional[np.ndarray]:
    out = None
    for name, mask in masks.items():
        if not any(k in _normalise(name) for k in keys):
            continue
        out = mask.copy() if out is None else (out | mask)
    return out


def derive_layout(masks: Dict[str, np.ndarray],
                  canvas: Tuple[int, int]) -> Dict[str, object]:
    """从部件掩码解出 13 根骨骼的枢轴（解不出才退回基准比例）。

    每个关节都有一条几何证据，不是按比例猜的：

    * 颈 = 下巴（脸层下沿）与脖子层下沿的较小者；
    * 肩 = 手臂层顶端高度，肩点 = 该侧上臂包围盒中心；
    * 肘 = 上臂/前臂交界（没拆开时取手臂纵向中点）；
    * 胯 = 腿层顶端，胯点 = 该侧大腿包围盒中心；
    * 膝 = 大腿/小腿交界（没拆开时取腿纵向中点）；
    * 胸/脊柱/根 = 颈到胯之间的 0.12 / 0.38 / 0.60 分位（Live2D 常规摆法）。
    """
    head = _group_mask(masks, GROUP_KEYS["head"])
    torso = _group_mask(masks, GROUP_KEYS["torso"])
    arms = _group_mask(masks, GROUP_KEYS["arm"])
    legs = _group_mask(masks, GROUP_KEYS["leg"])
    face = None
    for name, mask in masks.items():
        if _normalise(name).startswith("face"):
            face = mask if face is None else (face | mask)

    width, height = canvas
    if head is None and torso is None and arms is None and legs is None:
        # 完全没有部件语义：按基准比例铺一套骨架（如实标注 source=proportional）
        scale_x, scale_y = width / float(CANVAS[0]), height / float(CANVAS[1])
        base = {
            "root": (300.0, 566.0), "spine": (300.0, 500.0), "chest": (300.0, 420.0),
            "neck": (300.0, 382.0), "head": (300.0, 320.0),
            "arm_upper_L": (233.0, 385.0), "arm_forearm_L": (233.0, 465.0),
            "arm_upper_R": (367.0, 385.0), "arm_forearm_R": (367.0, 465.0),
            "leg_hip_L": (269.0, 690.0), "leg_hip_R": (331.0, 690.0),
            "thigh_L": (269.0, 690.0), "shin_L": (269.0, 800.0),
            "thigh_R": (331.0, 690.0), "shin_R": (331.0, 800.0),
        }
        bones = [{"name": name, "parent": parent,
                  "pivot": [round(base[name][0] * scale_x, 2),
                            round(base[name][1] * scale_y, 2)]}
                 for name, parent in BONE_TREE]
        return {
            "bones": bones,
            "mid_x": round(BASE_MID_X * scale_x, 2),
            "joints": {"elbow": {"L": 465.0 * scale_y, "R": 465.0 * scale_y},
                       "knee": {"L": 800.0 * scale_y, "R": 800.0 * scale_y}},
            "evidence": {"source": "proportional", "note": "素材没有可识别的部件掩码"},
        }

    torso_box = _bbox_of(torso) if torso is not None else _bbox_of(head)
    head_box = _bbox_of(head)
    face_box = _bbox_of(face) if face is not None else head_box
    mid_x = (torso_box[0] + torso_box[2]) / 2.0 if torso_box else width / 2.0

    chin_y = float(face_box[3]) if face_box else float(head_box[3])
    neck_layer = None
    for name, mask in masks.items():
        if _normalise(name).startswith("neck"):
            box = _bbox_of(mask)
            if box:
                neck_layer = max(neck_layer or box[3], box[3])
    neck_y = (float(min(chin_y + 0.02 * (height - chin_y), neck_layer))
              if neck_layer else chin_y + 0.02 * height)

    leg_top = (float(_bbox_of(legs)[1]) if legs is not None
               else chin_y + 0.75 * (height - chin_y))
    # 胯高只认大腿/整腿层：袜口/靴筒的顶端可以高到腰（实测 AI 素材的袜层从
    # y=719 起，比大腿层高 185px），拿它当胯会把整条腿的旋转中心提到腰部。
    thigh_only = _group_mask(masks, ("thigh", "leg_upper", "leg", "legs"))
    if thigh_only is not None:
        box = _bbox_of(thigh_only)
        if box:
            leg_top = float(box[1])
    hip_y = leg_top
    arm_top = (float(_bbox_of(arms)[1]) if arms is not None
               else neck_y + 0.1 * (hip_y - neck_y))

    head_cx = (face_box[0] + face_box[2]) / 2.0 if face_box else mid_x
    head_h = float(face_box[3] - face_box[1]) if face_box else 0.2 * height

    span = max(1.0, hip_y - neck_y)
    chest_y = neck_y + 0.12 * span
    spine_y = neck_y + 0.38 * span
    root_y = neck_y + 0.60 * span

    def _side_joint(group: Dict[str, np.ndarray], top_frac: float
                    ) -> Dict[str, Tuple[float, float]]:
        """按画面左右拆出两侧关节：横向取该侧包围盒中心，纵向取 ``top_frac`` 分位。"""
        out: Dict[str, Tuple[float, float]] = {}
        for side in ("L", "R"):
            best = None
            for name, mask in group.items():
                norm = _normalise(name)
                box = _bbox_of(mask)
                if not box:
                    continue
                cx = (box[0] + box[2]) / 2.0
                if side_of(cx, mid_x) != side:
                    continue
                if best is None or "upper" in norm or "thigh" in norm:
                    best = (cx, box, norm)
            if best is not None:
                cx, box, _norm = best
                out[side] = (cx, float(box[1]) + top_frac * (box[3] - box[1]))
            else:
                out[side] = (mid_x + (-1 if side == "L" else 1) * 0.12 * width, arm_top)
        return out

    arm_group = {name: mask for name, mask in masks.items()
                 if any(k in _normalise(name) for k in GROUP_KEYS["arm"])}
    leg_group = {name: mask for name, mask in masks.items()
                 if any(k in _normalise(name) for k in GROUP_KEYS["leg"])}
    shoulders = _side_joint(arm_group, 0.0)
    elbows = _side_joint(arm_group, 0.5)
    hips = _side_joint(leg_group, 0.0)
    knees = _side_joint(leg_group, 0.5)
    # 已按关节拆好上下段的素材：肘/膝用两段的交界，比"取中点"更准
    for group, key, target in ((arm_group, ("upper",), elbows),
                               (leg_group, ("thigh",), knees)):
        for name, mask in group.items():
            norm = _normalise(name)
            box = _bbox_of(mask)
            if box and any(k in norm for k in key):
                target[side_of((box[0] + box[2]) / 2.0, mid_x)] = (
                    (box[0] + box[2]) / 2.0, float(box[3]))

    pivots: Dict[str, Tuple[float, float]] = {
        "root": (mid_x, root_y),
        "spine": (mid_x, spine_y),
        "chest": (mid_x, chest_y),
        "neck": (head_cx, neck_y),
        "head": (head_cx, chin_y + 0.08 * head_h),
        # 关节按画面侧解出来，命名换成角色自身侧（见 anatomical_side）
        f"arm_upper_{anatomical_side('L')}": shoulders["L"],
        f"arm_forearm_{anatomical_side('L')}": elbows["L"],
        f"arm_upper_{anatomical_side('R')}": shoulders["R"],
        f"arm_forearm_{anatomical_side('R')}": elbows["R"],
        f"leg_hip_{anatomical_side('L')}": hips["L"],
        f"leg_hip_{anatomical_side('R')}": hips["R"],
        f"thigh_{anatomical_side('L')}": hips["L"],
        f"shin_{anatomical_side('L')}": knees["L"],
        f"thigh_{anatomical_side('R')}": hips["R"],
        f"shin_{anatomical_side('R')}": knees["R"],
    }
    # ---- 枢轴：仍是"关节解出来的位置"；肩点会在拆层之后按几何重解 ----
    # 审计发现 AI 素材的 `arm_upper_L`/`arm_forearm_L`/`arm_upper_R` 枢轴落在自己网格外
    # （偏出 40~136px）：`_side_joint` 每侧只取一个代表包围盒，左右手高度不同时就会偏。
    # 修法不是夹取转轴（那会让枢轴与转轴分离、肩部跟随漂 3~4px），而是在拆层之后由
    # `solve_arm_joints` 按"手臂链离胸枢轴最近端 / 前臂贴上臂处"重解肩肘并重算权重。
    bones = [{"name": name, "parent": parent,
              "pivot": [round(pivots[name][0], 2), round(pivots[name][1], 2)]}
             for name, parent in BONE_TREE]
    return {
        "bones": bones,
        "mid_x": round(mid_x, 2),
        "joints": {"elbow": {anatomical_side(k): round(v[1], 2) for k, v in elbows.items()},
                   "knee": {anatomical_side(k): round(v[1], 2) for k, v in knees.items()}},
        "evidence": {
            "source": "layers",
            "side_convention": ("骨骼名的 L/R = 角色自身左右；"
                                "画面位置由 pivot.x 与中线决定（x < 中线 = 角色右侧）"),
            "head_box": list(head_box) if head_box else None,
            "face_box": list(face_box) if face_box else None,
            "torso_box": list(torso_box) if torso_box else None,
            "chin_y": chin_y,
            "neck_y": neck_y,
            "hip_y": hip_y,
            "shoulder_y": arm_top,
        },
    }


def resolve_bone(name: str, x_center: float,
                 mid_x: float = BASE_MID_X) -> Tuple[str, Optional[str]]:
    """层名 + 包围盒中心 -> (所属骨骼, 权重混合的父骨骼)。

    侧别用 ``anatomical_side(side_of(x))``：层名是解剖学左右，骨骼名也统一成
    解剖学左右，所以 ``boot_L``（角色左脚、画在画面右侧）绑到 ``shin_L``。
    """
    norm = _normalise(name)
    side = anatomical_side(side_of(x_center, mid_x))
    # 从衬衫里拆出来的袖子（clothes_top_L / clothes_top_R / *sleeve*）绑到上臂骨：
    # 必须在 "clothes_top → chest" 规则之前判，否则袖子又落回躯干。
    if _is_sleeve_layer_name(name):
        bone = f"arm_upper_{side}"
        return bone, PARENT[bone]
    if any(key in norm for key in HEAD_PARTS):
        return "head", PARENT["head"]
    if "neck" in norm or "collar" in norm:
        return "neck", PARENT["neck"]
    if "waistband" in norm or "skirt" in norm or "clothes_bottom" in norm:
        return "root", PARENT["root"]
    if "clothes_top" in norm or "clothes" in norm:
        return "chest", PARENT["chest"]
    # 腿部关键词必须先判：``boot_cuff``（靴口）里有 "cuff"，晚判就会被绑到
    # 前臂骨上——实测 AI 素材的两个靴口跟着手臂甩。
    if any(key in norm for key in ("boot", "footwear", "shoe", "sock",
                                   "legwear", "calf", "leg_lower")):
        bone = f"shin_{side}"
        return bone, PARENT[bone]
    if any(key in norm for key in ARM_FORE) and "arm_upper" not in norm:
        bone = f"arm_forearm_{side}"
        return bone, PARENT[bone]
    if any(key in norm for key in ARM_UPPER):
        bone = f"arm_upper_{side}"
        return bone, PARENT[bone]
    if any(key in norm for key in SHIN):
        bone = f"shin_{side}"
        return bone, PARENT[bone]
    if any(key in norm for key in THIGH):
        bone = f"thigh_{side}"
        return bone, PARENT[bone]
    return "chest", PARENT["chest"]


def _grid(cols: int, rows: int, box: Sequence[int]) -> List[Tuple[float, float]]:
    """在 ``box`` 内均匀取 ``(cols+1)×(rows+1)`` 个格点（图像坐标）。"""
    x0, y0, x1, y1 = (float(v) for v in box)
    xs = np.linspace(x0, x1, cols + 1)
    ys = np.linspace(y0, y1, rows + 1)
    return [(float(x), float(y)) for y in ys for x in xs]


def _cells_for(box: Sequence[int], cell_px: float = 0) -> Tuple[int, int]:
    cell = cell_px or CELL_PX
    w = max(1, int(box[2]) - int(box[0]))
    h = max(1, int(box[3]) - int(box[1]))
    # 细化后上限同步放宽（贴缝带层允许更密的网格，其余层仍按 14×18 封顶）
    cap = (40, 56) if cell < CELL_PX else (14, 18)
    cols = int(min(cap[0], max(2, round(w / cell))))
    rows = int(min(cap[1], max(2, round(h / cell))))
    # 长细单元修正：Live2D 的网格要求接近正方，细长条（领口 48×9.5、靴口 34×10、
    # 嘴 8×2）会让三角形成 5:1~7:1 的长条，变形时沿短边几乎无采样、权重过渡只能
    # 落在一条线上。这里只**在短边补分格**把长宽比压到 ≤2.5，不整体加密。
    if w / cols > 2.5 * (h / rows):
        rows = int(min(cap[1], max(rows, round(h / max(1e-6, (w / cols) / 2.5)))))
    elif h / rows > 2.5 * (w / cols):
        cols = int(min(cap[0], max(cols, round(w / max(1e-6, (h / rows) / 2.5)))))
    return cols, rows


def _crop(image: Image.Image, mask: np.ndarray) -> Tuple[Image.Image, Tuple[int, int, int, int]]:
    """按 mask 裁出子层 PNG（只保留 mask 内的 alpha，其余清零）。"""
    arr = np.array(image.convert("RGBA"))
    arr[:, :, 3] = np.where(mask, arr[:, :, 3], 0)
    ys, xs = np.nonzero(mask)
    if ys.size == 0:
        return Image.new("RGBA", (1, 1), (0, 0, 0, 0)), (0, 0, 0, 0)
    box = (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)
    return Image.fromarray(arr, "RGBA").crop(box), box


def _visible(path: Path) -> np.ndarray:
    return np.array(Image.open(path).convert("RGBA"))[:, :, 3] > 0


def _assign_rotation_centers(bones: List[Dict[str, object]],
                             rig_layers: List[Dict[str, object]]) -> None:
    """给四肢骨写 ``rotation_center``：转轴 = 枢轴，但**必须落在自己的网格里**。

    审计发现 AI 素材的 ``arm_upper_L`` 枢轴落在网格外 136px、``arm_forearm_L`` 偏 40px
    （``_side_joint`` 每侧只取一个代表包围盒，左右手高度不同就会偏）。Cubism 里枢轴就是
    网格上的关节中心，绕网格外的点旋转等于给接缝加杠杆。这里不移动 ``pivot``（权重锚点
    仍按关节位置算），而是把播放器用的**旋转中心**夹到绑定层联合包围盒内；rest 姿态下
    局部矩阵仍是单位阵，所以待机姿态与权重一个字节都不变。
    """
    for bone in bones:
        name = str(bone.get("name") or "")
        if not name.startswith(("arm_upper_", "arm_forearm_", "thigh_", "shin_")):
            continue
        boxes = [layer["box"] for layer in rig_layers if layer.get("assigned_bone") == name]
        if not boxes:
            continue
        x0 = min(float(b[0]) for b in boxes)
        y0 = min(float(b[1]) for b in boxes)
        x1 = max(float(b[2]) for b in boxes)
        y1 = max(float(b[3]) for b in boxes)
        px, py = bone.get("rotation_center") or bone["pivot"]
        bone["rotation_center"] = [round(min(max(float(px), x0), x1), 2),
                                   round(min(max(float(py), y0), y1), 2)]


def _limb_split_frame(visible: np.ndarray,
                      chest: Optional[Sequence[float]]) -> Optional[Tuple[np.ndarray, Tuple[float, float]]]:
    """算肢体层的"沿主轴切开"坐标：返回 (单位主轴, 分割点)。

    跨关节的整块手臂层以前按**水平线**切（``yy < pivot_y``）：手臂平举/斜伸时，
    水平线是顺着手臂长度切的，接缝会沿整条手臂延伸，肘一转就裂 1.6px（实测 AI
    素材右臂被切成上下两片、肘缝 1.651px）。这里改用主轴（PCA 第一主成分）的
    中位分割点，切面始终垂直于肢体走向；对竖直的手臂（合成素材）结果与原来的
    水平切几乎重合。
    """
    ys, xs = np.nonzero(visible)
    if ys.size < 32:
        return None
    cx, cy = float(xs.mean()), float(ys.mean())
    cov = np.cov(np.stack([xs - cx, ys - cy]))
    vals, vecs = np.linalg.eigh(cov)
    axis = vecs[:, int(np.argmax(vals))]
    # 主轴朝"远离躯干"的一侧，保证 proj<0 那半是近端（上臂 / 大腿）
    if chest is not None and (axis[0] * (cx - float(chest[0]))
                              + axis[1] * (cy - float(chest[1]))) < 0:
        axis = -axis
    proj = (xs - cx) * axis[0] + (ys - cy) * axis[1]
    mid = float(np.median(proj))
    return axis, (cx + axis[0] * mid, cy + axis[1] * mid)


def _bone_union_masks(rig_layers: List[Dict[str, object]], out_dir: Path,
                      shape: Tuple[int, int]) -> Dict[str, np.ndarray]:
    """按 ``assigned_bone`` 把子层掩码按 ``box`` 贴回整幅画布后求并集。"""
    masks: Dict[str, np.ndarray] = {}
    for layer in rig_layers:
        path = Path(out_dir) / str(layer["src"])
        if not path.is_file():
            continue
        vis = _visible(path)
        x0, y0 = int(layer["box"][0]), int(layer["box"][1])
        full = np.zeros(shape, dtype=bool)
        h = min(vis.shape[0], shape[0] - y0)
        w = min(vis.shape[1], shape[1] - x0)
        if h <= 0 or w <= 0:
            continue
        full[y0:y0 + h, x0:x0 + w] = vis[:h, :w]
        bone = str(layer["assigned_bone"])
        masks[bone] = masks[bone] | full if bone in masks else full
    return masks


def solve_arm_joints(bones: List[Dict[str, object]],
                        rig_layers: List[Dict[str, object]],
                        out_dir: Path, mid_x: float) -> List[Dict[str, object]]:
    """按像素几何重解手腕链的肩/肘枢轴，并让转轴与枢轴重合。

    为什么要重解
    ------------
    ``derive_layout`` 每侧只取**一个**代表层包围盒来定肩点；素材里左右手高度、
    朝向不同时（AI 素材左臂上举、右臂平伸）肩点会偏出 130px 以上。上一轮的
    补救是把 ``rotation_center`` 夹回网格：转轴回到网格上，但枢轴与转轴分离，
    手臂一转枢轴就相对胸锚点漂 3~4px（``shoulder_hip_follow_px`` 3.075/3.857，
    超 1.0 门限）。而 Cubism 里枢轴本来就是网格上的关节中心，两者不该分离。

    做法（纯几何，不靠层名猜）
    --------------------------
    * 肩 = **手臂链**（该侧上臂 + 前臂的全部绑定层）掩码里离**胸枢轴**最近的那片
      像素的中心。用胸枢轴而不是"躯干掩码最近点"：手臂画在身体上时整段都会和躯干
      重叠（实测合成素材接触区 2560px，取最近点的中心会把肩点拉低 88px），而
      到胸枢轴的距离沿手臂单调增，最近端就是肩窝。
    * 肘 = 前臂层掩码里离**上臂掩码**最近的那片像素的中心（两段真正接上的地方）。
      接不上（间距 >40px，例如 AI 素材上臂只剩断续残段）就不动肘，保持原值。
    * 解出来的点同时写进 ``pivot`` 与 ``rotation_center``：绕枢轴旋转时枢轴本身
      不动，肩部跟随误差恒为 0。
    """
    import cv2

    shape = (max(int(l["box"][3]) for l in rig_layers) + 1,
             max(int(l["box"][2]) for l in rig_layers) + 1) if rig_layers else (0, 0)
    if not shape[0]:
        return []
    masks = _bone_union_masks(rig_layers, out_dir, shape)
    chest = next((tuple(float(v) for v in b["pivot"]) for b in bones
                  if b.get("name") == "chest"), None)
    if chest is None:
        return []

    def _nearest(ys, xs, d, tol=1.5):
        """取距离最小的一圈像素的中心（顶点/像素级平均，抗单点噪声）。"""
        near = d <= float(d.min()) + tol
        return float(xs[near].mean()), float(ys[near].mean()), float(d.min()), int(near.sum())

    solved: List[Dict[str, object]] = []
    for side in ("L", "R"):
        upper, fore = f"arm_upper_{side}", f"arm_forearm_{side}"
        if upper not in masks:
            continue
        chain = masks[upper] | masks.get(fore, np.zeros(shape, dtype=bool))
        ys, xs = np.nonzero(chain)
        if not ys.size:
            continue
        # 只认这条手臂自己所在的半幅，避免把对侧手臂算进同一片"最近像素"
        keep = (xs >= mid_x) if float(xs.mean()) >= mid_x else (xs < mid_x)
        if not keep.any():
            continue
        ys, xs = ys[keep], xs[keep]
        px, py, mind, npix = _nearest(
            ys, xs, np.hypot(xs - chest[0], ys - chest[1]))
        bone = next((b for b in bones if b.get("name") == upper), None)
        if bone is None:
            continue
        before = [round(float(v), 2) for v in bone["pivot"]]
        # 枢轴本来就落在手臂网格上（偏差 ≤12px）时**不动**：合成素材的肩点虽然
        # 取的是上臂包围盒中心而不是内缘，肩缝 0.663/0.918px 已在阈值内、跟随
        # 误差本来也是 0；无差别重解只会把枢轴向内挪 23px、把肩缝顶到 1.079px。
        chain_dist = cv2.distanceTransform(
            (~chain).astype(np.uint8), cv2.DIST_L2, 5)
        ox = int(np.clip(round(before[0]), 0, shape[1] - 1))
        oy = int(np.clip(round(before[1]), 0, shape[0] - 1))
        off = float(chain_dist[oy, ox])
        if off <= 12.0:
            solved.append({"bone": upper, "joint": "shoulder", "status": "kept",
                           "reason": f"枢轴离手臂网格 {off:.1f}px ≤ 12px，不需要重解"})
            continue
        bone["pivot"] = [round(px, 2), round(py, 2)]
        bone["rotation_center"] = [round(px, 2), round(py, 2)]
        bone["pivot_source"] = "arm_chain_chest_proximal"
        solved.append({"bone": upper, "joint": "shoulder", "pivot_before": before,
                       "pivot_after": bone["pivot"],
                       "rotation_center": bone["rotation_center"],
                       "chest_distance_px": round(mind, 3),
                       "contact_pixels": npix})
        # ---- 肘：前臂离上臂最近的一圈像素（两段真正接上的地方）----
        if fore not in masks or not masks[fore].any():
            continue
        dist_to_upper = cv2.distanceTransform(
            (~masks[upper]).astype(np.uint8), cv2.DIST_L2, 5)
        ys2, xs2 = np.nonzero(masks[fore])
        px2, py2, mind2, npix2 = _nearest(ys2, xs2, dist_to_upper[ys2, xs2])
        if mind2 > 40.0:
            solved.append({"bone": fore, "joint": "elbow", "status": "kept",
                           "reason": f"前臂与上臂最近距离 {mind2:.1f}px > 40px，不动肘"})
            continue
        bone2 = next((b for b in bones if b.get("name") == fore), None)
        if bone2 is None:
            continue
        before2 = [round(float(v), 2) for v in bone2["pivot"]]
        bone2["pivot"] = [round(px2, 2), round(py2, 2)]
        bone2["rotation_center"] = [round(px2, 2), round(py2, 2)]
        bone2["pivot_source"] = "forearm_upper_contact"
        solved.append({"bone": fore, "joint": "elbow", "pivot_before": before2,
                       "pivot_after": bone2["pivot"],
                       "rotation_center": bone2["rotation_center"],
                       "upper_distance_px": round(mind2, 3),
                       "contact_pixels": npix2})
    return solved


def _recompute_layer_weights(rig_layers: List[Dict[str, object]],
                             anchors: Dict[str, Tuple[float, float]],
                             mesher: MeshGenerator) -> None:
    """枢轴改过之后按新锚点重算每层的蒙皮权重（与 ``_layer_entry`` 同一套算法）。"""
    for layer in rig_layers:
        verts = layer.get("vertices")
        if verts is None:
            verts = _grid(int(layer["cols"]), int(layer["rows"]), layer["box"])
        mesh = {"vertices": np.asarray(verts, dtype=float)}
        skin = mesher.compute_bone_weights(
            mesh, anchors, str(layer["assigned_bone"]), layer.get("parent_bone"))
        weights = np.asarray(skin["weights"], dtype=float)
        if weights.size:
            sharp = np.power(np.clip(weights, 0.0, 1.0), WEIGHT_SHARPEN)
            sums = sharp.sum(axis=1, keepdims=True)
            sharp = np.divide(sharp, sums, out=weights.copy(), where=sums > 1e-12)
            skin["weights"] = sharp.tolist()
        layer["bones"] = skin["bone_names"]
        layer["weights"] = skin["weights"]


def _weight_anchors(pivots: Dict[str, Tuple[float, float]],
                    canvas: Sequence[int],
                    head_box: Optional[Sequence[int]] = None
                    ) -> Dict[str, Tuple[float, float]]:
    """每根骨骼的"权重锚点"= 骨骼段中点（Cubism 按到骨段的距离算权重）。

    枢轴是转轴（不能动），锚点只用于 ``compute_bone_weights`` 的反距离加权。
    有子骨骼的取父子枢轴中点；叶骨骼（头、前臂、小腿）沿自身方向再往外推半个
    段长——头的方向朝上，前臂/小腿朝下。
    """
    children: Dict[str, List[str]] = {}
    for name, parent in BONE_TREE:
        if parent:
            children.setdefault(parent, []).append(name)
    out: Dict[str, Tuple[float, float]] = {}
    for name, parent in BONE_TREE:
        px, py = pivots[name]
        kids = [k for k in children.get(name, []) if k != "neck"]
        if name == "head":
            # 头骨的方向朝上：锚点取头部包围盒中心，而不是"枢轴向颈推半段"
            if head_box:
                out[name] = ((head_box[0] + head_box[2]) / 2.0,
                             (head_box[1] + head_box[3]) / 2.0)
            else:
                out[name] = (px, py - 0.5 * (pivots["neck"][1] - py))
        elif kids:
            kx, ky = pivots[kids[0]]
            out[name] = ((px + kx) / 2.0, (py + ky) / 2.0)
        elif parent and parent in pivots:
            qx, qy = pivots[parent]
            # 叶骨骼沿"父->自身"方向再推半个段长（前臂、小腿）
            out[name] = (px + 0.5 * (px - qx), py + 0.5 * (py - qy))
        else:
            out[name] = (px, py)
    return out



def _seam_vertex_pairs(rig_layers: List[Dict[str, object]],
                       masks: Dict[str, np.ndarray],
                       canvas: Tuple[int, int]) -> List[Dict[str, object]]:
    """把验收侧的接缝像素对（``seams[].pairs``）换算成**顶点对**。

    接缝定义与 ``evaluate_deformation`` 完全一致：``dilate(子骨骼掩码) & 父骨骼掩码``
    里每个接触像素，向四邻域找属于子骨骼的像素 → 一对 (子像素, 父像素)。再各自
    映射到所属图层网格中**最近的格点**，得到 (层, 顶点) 对。这些对是纯几何量，
    与权重无关，所以可以在权重生成阶段直接用来做 glue。
    """
    import cv2

    shape = (canvas[1], canvas[0])
    bone_mask: Dict[str, np.ndarray] = {}
    bone_layers: Dict[str, List[int]] = {}
    grids: Dict[int, np.ndarray] = {}
    for i, layer in enumerate(rig_layers):
        mask = masks.get(str(layer["name"]))
        if mask is None:
            continue
        bone = str(layer.get("assigned_bone") or "")
        bone_mask[bone] = bone_mask.get(bone, np.zeros(shape, dtype=bool)) | mask
        bone_layers.setdefault(bone, []).append(i)
        pts = np.zeros((int(layer["rows"]) + 1, int(layer["cols"]) + 1, 2))
        box = layer["box"]
        for r in range(int(layer["rows"]) + 1):
            for c in range(int(layer["cols"]) + 1):
                pts[r, c] = (box[0] + (box[2] - box[0]) * c / int(layer["cols"]),
                             box[1] + (box[3] - box[1]) * r / int(layer["rows"]))
        grids[i] = pts.reshape(-1, 2)

    kernel = np.ones((3, 3), dtype=np.uint8)

    def nearest_vertex(layer_ids: List[int], x: int, y: int) -> Optional[Tuple[int, int]]:
        best = None
        for li in layer_ids:
            pts = grids.get(li)
            if pts is None:
                continue
            d = np.hypot(pts[:, 0] - x, pts[:, 1] - y)
            k = int(np.argmin(d))
            if best is None or d[k] < best[0]:
                best = (float(d[k]), li, k)
        return (best[1], best[2]) if best else None

    out: List[Dict[str, object]] = []
    for joint, region, parent_bone, child_bone in SEAMS:
        child = bone_mask.get(child_bone)
        parent = bone_mask.get(parent_bone)
        if child is None or parent is None:
            continue
        contact = cv2.dilate(child.astype(np.uint8), kernel).astype(bool) & parent
        ys, xs = np.nonzero(contact)
        pairs: List[Dict[str, object]] = []
        for y, x in zip(ys.tolist(), xs.tolist()):
            for dy, dx in ((0, 1), (0, -1), (1, 0), (-1, 0)):
                yy, xx = y + dy, x + dx
                if 0 <= yy < shape[0] and 0 <= xx < shape[1] and child[yy, xx]:
                    a = nearest_vertex(bone_layers.get(child_bone, []), xx, yy)
                    b = nearest_vertex(bone_layers.get(parent_bone, []), x, y)
                    if a and b:
                        pairs.append({"child_xy": [xx, yy], "parent_xy": [x, y],
                                      "child": [rig_layers[a[0]]["name"], a[1]],
                                      "parent": [rig_layers[b[0]]["name"], b[1]]})
                    break
        out.append({"joint": joint, "region": region, "pairs": pairs})
    return out


def glue_seam_pairs(rig_layers: List[Dict[str, object]],
                    seam_pairs: List[Dict[str, object]],
                    iterations: int = 2) -> Dict[str, object]:
    """定向 glue：对每个接缝顶点对把两侧权重行**取平均并同时写回**。

    与"最近邻 glue"的区别：配对来自验收侧接缝口径（骨骼掩码接触 + 四邻域），
    所以被平均的正是裂缝度量用的那两行，而不是几何上碰巧最近的顶点。
    """
    rows: Dict[int, np.ndarray] = {
        i: np.asarray(layer["weights"], dtype=float) for i, layer in enumerate(rig_layers)}
    links: List[Tuple[int, int, int, int]] = []
    for seam in seam_pairs:
        for pair in seam.get("pairs") or []:
            li = next(i for i, l in enumerate(rig_layers) if l["name"] == pair["child"][0])
            lj = next(i for i, l in enumerate(rig_layers) if l["name"] == pair["parent"][0])
            links.append((li, int(pair["child"][1]), lj, int(pair["parent"][1])))
    glued = 0
    for _ in range(max(1, iterations)):
        changed = 0
        for li, vi, lj, vj in links:
            if vi >= rows[li].shape[0] or vj >= rows[lj].shape[0]:
                continue          # 层网格尺寸与顶点索引不一致时跳过（不该发生）
            a, b = rows[li][vi], rows[lj][vj]
            if a.shape != b.shape:
                continue
            avg = (a + b) / 2.0
            if np.abs(avg - a).max() > 1e-9 or np.abs(avg - b).max() > 1e-9:
                rows[li][vi] = avg
                rows[lj][vj] = avg
                changed += 1
        glued = changed
        if not changed:
            break
    for i, layer in enumerate(rig_layers):
        w = rows[i]
        sums = w.sum(axis=1, keepdims=True)
        w = np.divide(w, sums, out=np.zeros_like(w), where=sums > 1e-12)
        layer["weights"] = np.round(w, 6).tolist()
    return {"links": len(links), "updated_last_pass": glued}


def glue_seam_strip(rig_layers: List[Dict[str, object]],
                    masks: Dict[str, np.ndarray],
                    canvas: Tuple[int, int]) -> Dict[str, object]:
    """共享权重的过渡网格条带（按接缝像素对做**重心插值级** glue）。

    裂缝度量比较的是两个像素（子侧/父侧各一个）的位移，而像素位移是所在单元四个
    顶点权重的重心插值；只把最近顶点抹平，两侧插值仍可能不同（残差来自插值）。
    这里：① 对接缝像素对求各自单元的重心坐标；② 用重心坐标采样两侧权重行取平均；
    ③ 按重心权重累加回两侧 4 个格点。等价于沿接缝铺一条共享权重的过渡带，
    两侧像素按同一套权重插值 → 位移一致。只影响贴缝一圈顶点。
    """
    import cv2

    shape = (canvas[1], canvas[0])
    bone_mask: Dict[str, np.ndarray] = {}
    bone_layers: Dict[str, List[int]] = {}
    for i, layer in enumerate(rig_layers):
        mask = masks.get(str(layer["name"]))
        if mask is None:
            continue
        bone = str(layer.get("assigned_bone") or "")
        bone_mask[bone] = bone_mask.get(bone, np.zeros(shape, dtype=bool)) | mask
        bone_layers.setdefault(bone, []).append(i)

    def cell_of(layer, x, y):
        box = layer["box"]
        cols, rows = int(layer["cols"]), int(layer["rows"])
        dx = (box[2] - box[0]) / max(1, cols)
        dy = (box[3] - box[1]) / max(1, rows)
        fx = min(max((x - box[0]) / dx, 0.0), cols - 1e-6)
        fy = min(max((y - box[1]) / dy, 0.0), rows - 1e-6)
        c, r = int(fx), int(fy)
        tx, ty = fx - c, fy - r
        stride = cols + 1
        idx = [r * stride + c, r * stride + c + 1,
               (r + 1) * stride + c, (r + 1) * stride + c + 1]
        w = np.asarray([(1 - tx) * (1 - ty), tx * (1 - ty), (1 - tx) * ty, tx * ty])
        return idx, w

    def owner(bone, x, y):
        for li in bone_layers.get(bone, []):
            mask = masks.get(str(rig_layers[li]["name"]))
            if mask is not None and mask[y, x]:
                return li
        return None

    kernel = np.ones((3, 3), dtype=np.uint8)
    acc: Dict[Tuple[int, int], List[np.ndarray]] = {}
    stats: Dict[str, int] = {}
    for joint, _region, parent_bone, child_bone in SEAMS:
        child = bone_mask.get(child_bone)
        parent = bone_mask.get(parent_bone)
        if child is None or parent is None:
            continue
        contact = cv2.dilate(child.astype(np.uint8), kernel).astype(bool) & parent
        ys, xs = np.nonzero(contact)
        used = 0
        for y, x in zip(ys.tolist(), xs.tolist()):
            for dy_, dx_ in ((0, 1), (0, -1), (1, 0), (-1, 0)):
                yy, xx = y + dy_, x + dx_
                if not (0 <= yy < shape[0] and 0 <= xx < shape[1]) or not child[yy, xx]:
                    continue
                ci, pi = owner(child_bone, xx, yy), owner(parent_bone, x, y)
                if ci is None or pi is None:
                    continue
                cidx, cw = cell_of(rig_layers[ci], xx, yy)
                pidx, pw = cell_of(rig_layers[pi], x, y)
                crows = np.asarray(rig_layers[ci]["weights"], dtype=float)
                prows = np.asarray(rig_layers[pi]["weights"], dtype=float)
                if crows.shape[1] != prows.shape[1]:
                    continue
                shared = (cw @ crows[cidx] + pw @ prows[pidx]) / 2.0
                for vi, wi in zip(cidx, cw):
                    acc.setdefault((ci, int(vi)), []).append(shared * float(wi))
                for vi, wi in zip(pidx, pw):
                    acc.setdefault((pi, int(vi)), []).append(shared * float(wi))
                used += 1
                break
        stats[joint] = used

    touched = 0
    for li in {li for (li, _vi) in acc}:
        rows = np.asarray(rig_layers[li]["weights"], dtype=float)
        for (layer_i, vi), samples in acc.items():
            if layer_i != li or vi >= rows.shape[0]:
                continue
            total = sum(samples)
            if total.sum() > 1e-12:
                rows[vi] = total / total.sum()
                touched += 1
        sums = rows.sum(axis=1, keepdims=True)
        rows = np.divide(rows, sums, out=rows, where=sums > 1e-12)
        rig_layers[li]["weights"] = np.round(rows, 6).tolist()
    return {"seam_pixel_pairs": stats, "stabilised_vertices": touched}


def _contour_vertices(mask: np.ndarray, box: Sequence[int],
                      cols: int, rows: int) -> List[List[float]]:
    """按 alpha 轮廓排布顶点：每一列的顶点落在该列**内容的上沿/下沿之间**。

    规则网格硬切薄层（领口 93×21、靴口 34×10、嘴腔 16×4）时，中间那几行会横穿
    形状外面，顶点既不在轮廓上、也拿不到有效像素，权重过渡只能落在一条线上。
    Cubism 的做法是让 ArtMesh 顶点贴着轮廓走；这里保持"每层一个 quad 网格"的
    拓扑不变（播放器仍是逐格贴图），只在**纵向上按列贴合轮廓**：
    每列取 alpha 的最高/最低行，行坐标在两者之间插值。
    顶点数不变（还是 (cols+1)×(rows+1)），只是位置不再是等分网格。
    """
    x0, y0, x1, y1 = [int(v) for v in box]
    sub = mask[y0:y1, x0:x1]
    h, w = sub.shape
    if h < 2 or w < 2:
        return _grid(cols, rows, box)
    covered = sub.any(axis=0)
    tops: List[int] = []
    bots: List[int] = []
    for i in range(cols + 1):
        xi = int(round((w - 1) * i / cols))
        # 该列没覆盖时取最近的有效列（避免薄层两端出现 0 高度）
        if not covered[xi]:
            left = xi
            right = xi
            while left > 0 and not covered[left]:
                left -= 1
            while right < w - 1 and not covered[right]:
                right += 1
            xi = left if covered[left] else right
        if not covered[xi]:
            tops.append(0)
            bots.append(h - 1)
            continue
        rows_idx = np.nonzero(sub[:, xi])[0]
        tops.append(int(rows_idx.min()))
        bots.append(int(rows_idx.max()))
    verts: List[List[float]] = []
    for j in range(rows + 1):
        for i in range(cols + 1):
            x = x0 + (w - 1) * i / cols
            top, bot = tops[i], bots[i]
            if bot - top < 2:          # 1px 高的列会把格子压成退化四边形，夹到 3px
                mid = (top + bot) / 2.0
                top, bot = mid - 1.0, mid + 1.0
            y = y0 + top + (bot - top) * (j / rows)
            verts.append([round(float(x), 2), round(float(y), 2)])
    return verts


def _ribbon_mesh(mask: np.ndarray, box: Sequence[int], cols: int, rows: int
                 ) -> Dict[str, object]:
    """宽/薄层：按 alpha 轮廓生成**显式顶点 + 三角形列表**（不再用规则四边形）。

    与 ``_contour_vertices`` 的区别：这里不再假装"每层是一个 quad 网格"，而是直接把
    每一列的上沿/下沿连成带状条（ribbon），中间按 ``rows`` 插值，三角形逐格给出。
    这样领口/靴口/袜子/小腿这类整层很薄或长宽比很大的层，顶点才会真正落在轮廓上，
    又不会出现被拉成斜条的退化四边形（上一轮 3.655/6.078px 的裂缝就是退化格子造成的）。

    每列跨度不足 2px 时上下沿夹到 2px，保证三角形不退化；面积 < 0.5px² 的三角形丢弃。
    """
    x0, y0, x1, y1 = [int(v) for v in box]
    sub = mask[y0:y1, x0:x1]
    h, w = sub.shape
    if h < 2 or w < 2:
        verts = _grid(cols, rows, box)
        tris = []
        for j in range(rows):
            for i in range(cols):
                a = j * (cols + 1) + i
                tris += [[a, a + 1, a + cols + 2], [a, a + cols + 2, a + cols + 1]]
        return {"vertices": verts, "triangles": tris}
    covered = sub.any(axis=0)
    tops: List[float] = []
    bots: List[float] = []
    for i in range(cols + 1):
        xi = int(round((w - 1) * i / cols))
        if not covered[xi]:
            left, right = xi, xi
            while left > 0 and not covered[left]:
                left -= 1
            while right < w - 1 and not covered[right]:
                right += 1
            xi = left if covered[left] else right
        if not covered[xi]:
            tops.append(0.0)
            bots.append(float(h - 1))
            continue
        rows_idx = np.nonzero(sub[:, xi])[0]
        top, bot = float(rows_idx.min()), float(rows_idx.max())
        if bot - top < 1.0:
            mid = (top + bot) / 2.0
            top, bot = mid - 1.0, mid + 1.0
        tops.append(top)
        bots.append(bot)
    verts: List[List[float]] = []
    for j in range(rows + 1):
        for i in range(cols + 1):
            x = x0 + (w - 1) * i / cols
            # 上/下两排严格贴轮廓；中间排与规则网格各取一半，避免整列被拉成斜条
            # （AI 领口全贴轮廓时 shoulder_L 裂缝 0.941→1.261px）。
            contour_y = tops[i] + (bots[i] - tops[i]) * (j / rows)
            grid_y = (h - 1) * (j / rows)
            mix = 1.0 if j in (0, rows) else 0.45
            y = y0 + grid_y * (1 - mix) + contour_y * mix
            verts.append([round(float(x), 2), round(float(y), 2)])
    tris: List[List[int]] = []
    for j in range(rows):
        for i in range(cols):
            a = j * (cols + 1) + i
            for tri in ((a, a + 1, a + cols + 2), (a, a + cols + 2, a + cols + 1)):
                p0, p1, p2 = (verts[tri[0]], verts[tri[1]], verts[tri[2]])
                area = abs((p1[0] - p0[0]) * (p2[1] - p0[1]) - (p2[0] - p0[0]) * (p1[1] - p0[1])) / 2
                if area >= 0.5:
                    tris.append(list(tri))
    return {"vertices": verts, "triangles": tris}


def _layer_entry(
    mesher: MeshGenerator,
    filename: str,
    name: str,
    box: Sequence[int],
    bone: str,
    parent: Optional[str],
    anchors: Dict[str, Tuple[float, float]],
    mask: Optional[np.ndarray] = None,
) -> Dict[str, object]:
    """构造单层的形变网格 + 逐顶点蒙皮权重。"""
    # 贴缝带层（root / thigh_*）单独细化：胯缝的裂缝度量比较的是同层 1px 邻点，
    # 单元内权重梯度造成的 LBS 剪切随单元尺寸线性下降，把这两类层的网格从 48px
    # 收到 24px，其余层不动（全图细化会把顶点数翻 4 倍、FPS 掉到 40 以下）。
    cell = SEAM_CELL_PX if bone in SEAM_REFINE_BONES else CELL_PX
    cols, rows = _cells_for(box, cell)
    w_px = max(1, int(box[2]) - int(box[0]))
    h_px = max(1, int(box[3]) - int(box[1]))
    # 薄层与宽薄层都换成"显式顶点 + 三角形列表"的带状网格（ribbon）：
    #   * 短边 ≤14px（嘴、嘴腔、泪光）—— 3 排顶点；
    #   * 短边 15~44px 且长宽比 ≥2.2（领口、靴口、袜子、小腿）—— 4 排顶点、列数封顶 8。
    # 上一轮用"四边形 + 轮廓顶点"在这类层上会剪出斜条（裂缝 3.655/6.078px），
    # 改成 ribbon 后每个三角形都贴着轮廓，且逐三角形贴图不依赖四边形共面。
    slender = max(w_px, h_px) / max(1, min(w_px, h_px))
    thin = min(w_px, h_px) <= 14
    wide_thin = (15 <= min(w_px, h_px) <= 44 and slender >= 2.2)
    # 颈/头/手臂这些**接缝敏感**的层不做 ribbon（实测 AI neck 换 ribbon 后 idle 裂缝
    # 0.945→1.251px）；领口/靴口/袜子/小腿这类"衣物薄层"才用带状网格。
    seam_critical = bone.startswith(("neck", "head", "arm_"))
    # 用户点名的"衣物薄层"：即使绑在颈/腿这类接缝骨上也要按轮廓排（领口、靴口、
    # 袜子、小腿、腰带、嘴/鼻/泪）；其余层仍走规则网格，避免把接缝敏感层整体改形。
    named = name.startswith(("collar", "boot_cuff", "sock", "calf", "legwear",
                             "waistband", "mouth", "nose", "tear", "cheek"))
    ribbon = None
    if mask is not None and named and min(w_px, h_px) <= 64:
        use_ribbon = True
    else:
        use_ribbon = (thin or wide_thin) and not seam_critical
    if mask is not None and use_ribbon:
        ribbon_rows = 2 if thin else (4 if min(w_px, h_px) >= 20 else 3)
        ribbon = _ribbon_mesh(mask, box,
                              cols if thin else min(max(cols, 4), 8),
                              ribbon_rows)
        verts = ribbon["vertices"]
        cols, rows = (cols if thin else min(max(cols, 4), 8)), ribbon_rows
    else:
        verts = _grid(cols, rows, box)
    mesh = {"vertices": np.asarray(verts, dtype=float)}
    skin = mesher.compute_bone_weights(mesh, anchors, bone, parent)
    # 反距离权重太"软"：肘部顶点离肩枢轴 177px、离胸枢轴 300px，仍吃到 37%
    # 的胸权重，前臂一转就在肘线拉开 2px。先按幂次锐化（仍保持行和 1），
    # 再由 smooth_seam_weights 负责跨层连续——"锐化 + 跨层平滑"比"一味平滑"
    # 更能同时满足「关节不裂」和「肢体跟自己的骨骼走」。
    weights = np.asarray(skin["weights"], dtype=float)
    if weights.size:
        sharp = np.power(np.clip(weights, 0.0, 1.0), WEIGHT_SHARPEN)
        sums = sharp.sum(axis=1, keepdims=True)
        sharp = np.divide(sharp, sums, out=weights.copy(), where=sums > 1e-12)
        skin["weights"] = sharp.tolist()
    return {
        "name": name,
        "src": f"layers/{filename}",
        "box": [int(v) for v in box],
        "cols": cols,
        "rows": rows,
        "bones": skin["bone_names"],
        "weights": skin["weights"],
        "assigned_bone": bone,
        "parent_bone": parent,
        "vertex_count": len(verts),
        **({"vertices": ribbon["vertices"], "triangles": ribbon["triangles"]}
           if ribbon is not None else {}),
    }


def smooth_seam_weights(rig_layers: List[Dict[str, object]], radius: float = 60.0,
                        iterations: int = 2, lam: float = 0.6,
                        top_k: int = 4,
                        pivots: Optional[Dict[str, Tuple[float, float]]] = None
                        ) -> Dict[str, object]:
    """跨层平滑蒙皮权重：接缝两侧共享一套权重，关节才不会被拉开。

    只按「所属骨骼 + 父骨骼」分层权重时，接缝两侧是两个互不相干的刚体：头层
    跟头走、颈层跟脖子走，头一平移，下颌处立刻开出 3px 的错位（实测 AI 素材
    颈缝 3.03px）。Live2D 的做法是 ArtMesh 顶点跨接缝共用权重；这里用点云上的
    Laplacian 平滑近似：半径 ``0.75·CELL_PX`` 内的顶点（含邻层）取加权平均。

    平滑后再按顶点裁到 ``top_k`` 根骨骼并重新归一化，行和仍严格为 1。
    """
    from scipy.spatial import cKDTree

    bone_names = [name for name, _parent in BONE_TREE]
    index = {name: i for i, name in enumerate(bone_names)}
    points: List[Tuple[float, float]] = []
    blocks: List[np.ndarray] = []
    for layer in rig_layers:
        box = layer["box"]
        cols, rows = int(layer["cols"]), int(layer["rows"])
        x0, y0, x1, y1 = (float(v) for v in box)
        local = np.asarray(layer["weights"], dtype=float)
        full = np.zeros((local.shape[0], len(bone_names)), dtype=float)
        for k, bone in enumerate(layer["bones"]):
            full[:, index[bone]] = local[:, k]
        blocks.append(full)
        for j in range(rows + 1):
            for i in range(cols + 1):
                points.append((x0 + (x1 - x0) * i / cols, y0 + (y1 - y0) * j / rows))
    if not blocks:
        return {"vertices": 0}
    weights = np.vstack(blocks)
    pts = np.asarray(points, dtype=float)
    tree = cKDTree(pts)
    before = weights.copy()

    # 只在**接缝带**上平滑：按"到最近异层顶点的距离"给每个顶点一个权重衰减系数。
    # 全图均匀平滑会把头层的权重摊到脖子骨上（实测头发只剩 48% head + 50% neck，
    # 头几乎不动，等于用"头不动"换"关节不裂"）。接缝带平滑既保住肢体跟随，
    # 又让接缝两侧共享同一套权重。
    layer_id = np.zeros(len(pts), dtype=int)
    offset = 0
    for li, block in enumerate(blocks):
        layer_id[offset:offset + block.shape[0]] = li
        offset += block.shape[0]

    # 说明：这里**故意**不按骨骼链过滤。试过"只让父子骨骼的层互相平滑"：
    # 合成素材颈缝 0.938→2.245px、AI 素材胯缝 1.905→16.341px；再试"只挡头/颈
    # 与手臂互借"：肩缝 1.905→4.081px。跨层共享权重是接缝闭合的唯一手段，
    # 头/臂之间那点互借（见 report.json 的 side_evidence/matrix 里 arm 探针对
    # head_top 的位移）是必须付的代价，用数据记录而不是靠过滤掉。
    assigned_names = [str(layer.get("assigned_bone") or "") for layer in rig_layers]
    bone_index_of = {name: i for i, name in enumerate(bone_names)}
    cursor0 = 0
    for layer, block in zip(rig_layers, blocks):
        layer["_row_start"] = cursor0
        cursor0 += block.shape[0]

    def chain(a: str) -> set:
        """同一骨骼链上的骨骼集合（a 的祖先 + a 的子孙 + a 自己）。"""
        up, cur = {a}, PARENT.get(a)
        while cur:
            up.add(cur)
            cur = PARENT.get(cur)
        down, stack = set(), [a]
        while stack:
            node = stack.pop()
            for name, par in PARENT.items():
                if par == node and name not in down:
                    down.add(name)
                    stack.append(name)
        return up | down

    def same_chain(i: int, j: int) -> bool:
        """只有同在一条骨骼链上的层才共享权重。

        跨层平滑最初的目的是"接缝两侧连成一片"，但按距离无差别平滑会把不相干
        的肢体权重抹过来：实测 ``thigh_L`` 层带 0.2239 的 ``thigh_R`` 权重、
        ``boot_L`` 带 0.1970 的 ``shin_R``、``clothes_top`` 同时带左右手臂
        0.38~0.41，单骨骼旋转下衣服被拽动 27.4px（AI 素材 81.5px）。同链约束
        保留全部关节接缝（父↔子/祖孙同链），只切断跨肢体、跨左右、跨"衣服↔
        腿"这类非接缝关系。
        """
        a, b = assigned_names[layer_id[i]], assigned_names[layer_id[j]]
        if not a or not b:
            return False
        return b in chain(a) or a in chain(b)

    other_dist = np.full(len(pts), np.inf)
    for i in range(len(pts)):
        near = tree.query_ball_point(pts[i], radius * 2.0)
        diffs = [j for j in near if layer_id[j] != layer_id[i] and same_chain(i, j)]
        if diffs:
            other_dist[i] = min(float(np.hypot(*(pts[j] - pts[i]))) for j in diffs)
    band = np.exp(-np.square(np.minimum(other_dist, radius * 3) / radius))

    for _ in range(max(0, iterations)):
        nxt = weights.copy()
        for i in range(len(pts)):
            if band[i] < 1e-3:
                continue
            near = [j for j in tree.query_ball_point(pts[i], radius)
                    if layer_id[j] == layer_id[i] or same_chain(i, j)]
            if len(near) <= 1:
                continue
            lam_i = lam * band[i]
            nxt[i] = (1.0 - lam_i) * weights[i] + lam_i * weights[near].mean(axis=0)
        weights = nxt
        sums = weights.sum(axis=1, keepdims=True)
        weights = np.divide(weights, sums, out=np.full_like(weights, 1.0 / len(bone_names)),
                            where=sums > 1e-12)
    # 第二遍：只在**紧贴接触带**（<= 0.5 格）内做跨链平滑。同链约束会切断
    # "头发盖在肩上"这种真实接缝（AI 素材左肩缝 3.297px > 2.0px 阈值），但把
    # 半径放回 2.5 格又会把衣服和腿的权重搅在一起（单骨骼旋转拽动 27px）。
    # 折中：宽半径只允许同链，跨链只允许 0.5 格内的像素级接触。
    contact = CELL_PX * 1.2

    def same_side(i: int, j: int) -> bool:
        """左右侧不能互相借权重（对侧串扰就是这么来的：中线两侧的靴子/袜子
        挨着，接触带平滑把对侧骨骼权重抹过来，单骨骼一转对侧零件就被拽 6.6px）。"""
        def side_of(bone: str) -> Optional[str]:
            if bone.endswith("_L"):
                return "L"
            if bone.endswith("_R"):
                return "R"
            return None

        a = side_of(assigned_names[layer_id[i]])
        b = side_of(assigned_names[layer_id[j]])
        return not (a and b and a != b)

    for _ in range(2):
        nxt = weights.copy()
        for i in range(len(pts)):
            near = [j for j in tree.query_ball_point(pts[i], contact)
                    if layer_id[j] == layer_id[i] or same_side(i, j)]
            if len(near) <= 1:
                continue
            nxt[i] = 0.6 * weights[i] + 0.4 * weights[near].mean(axis=0)
        weights = nxt
        sums = weights.sum(axis=1, keepdims=True)
        weights = np.divide(weights, sums, out=np.full_like(weights, 1.0 / len(bone_names)),
                            where=sums > 1e-12)

    # ---- glue：接缝两侧顶点强制共用同一行平均权重（HANDOFF 的 glue 方案）----
    # 之前所有手段都是"各自平滑、希望趋同"，但两张网格在接缝处从来没有**相等的
    # 权重行**，只要两侧差 5%，20° 的旋转在 60px 力臂上就是 2px 的缝。glue 直接
    # 把跨层相邻顶点对（距离 <= GLUE_PX、同链、不跨左右）的权重行取平均写回两边，
    # 接缝处两行完全相同 → 该接缝理论上不会开缝。
    glued = 0
    partner = np.full(len(pts), -1, dtype=int)
    best = np.full(len(pts), np.inf)
    for i in range(len(pts)):
        for j in tree.query_ball_point(pts[i], GLUE_PX):
            if layer_id[j] == layer_id[i] or not same_side(i, j):
                continue
            if not same_chain(i, j):
                continue
            d = float(np.hypot(*(pts[j] - pts[i])))
            if d < best[i]:
                best[i], partner[i] = d, j
    for i in np.nonzero(partner >= 0)[0]:
        j = int(partner[i])
        if i > j and partner[j] == i:      # 互为最近伙伴：只处理一次
            continue
        avg = (weights[i] + weights[j]) / 2.0
        if np.abs(avg - weights[i]).max() > 1e-6 or np.abs(avg - weights[j]).max() > 1e-6:
            weights[i] = avg
            weights[j] = avg
            glued += 1
    sums = weights.sum(axis=1, keepdims=True)
    weights = np.divide(weights, sums, out=np.full_like(weights, 1.0 / len(bone_names)),
                        where=sums > 1e-12)

    # 归一化后给"自己的骨骼"压一个下限：跨层平滑的目的是让接缝连成一片，不是
    # 让零件改籍。实测不设限时，合成素材的靴子层 45% 权重跑到 root（靴子贴着裙
    # 摆，平滑把裙子的 root 权重抹了过来），外观表现就是脚不跟腿动——质量侧复核
    # 说的"主导骨骼集中在 chest/neck/root"就是这一条。设 ``MIN_OWN_SHARE`` 后
    # 每层的主导骨骼一定是它自己的骨骼（接缝那部分权重仍然共享）。
    bone_index = {name: i for i, name in enumerate(bone_names)}
    assigned = [str(layer.get("assigned_bone") or "") for layer in rig_layers]
    row_own = np.full(len(pts), -1, dtype=int)
    row_layer = np.zeros(len(pts), dtype=int)
    cursor = 0
    for li, (layer, block) in enumerate(zip(rig_layers, blocks)):
        row_own[cursor:cursor + block.shape[0]] = bone_index.get(assigned[li], -1)
        row_layer[cursor:cursor + block.shape[0]] = li
        cursor += block.shape[0]

    def related(a: str, b: str) -> bool:
        """是否是一条骨骼链上的相邻骨骼（父子或同骨）——只有这种邻居才是"接缝"。"""
        return bool(a and b) and (a == b or PARENT.get(a) == b or PARENT.get(b) == a)

    seam_dist = np.full(len(pts), np.inf)
    for i in range(len(pts)):
        own = assigned[row_layer[i]]
        near = tree.query_ball_point(pts[i], radius * 3)
        best = np.inf
        for j in near:
            if row_layer[j] == row_layer[i]:
                continue
            if related(own, assigned[row_layer[j]]):
                best = min(best, float(np.hypot(*(pts[j] - pts[i]))))
        seam_dist[i] = best

    for i in np.nonzero(row_own >= 0)[0]:
        if seam_dist[i] <= radius:
            continue          # 站在真正的关节缝上：跨骨共享权重，不设下限
        col = row_own[i]
        w_own = weights[i, col]
        if w_own >= MIN_OWN_SHARE:
            continue
        rest = weights[i].copy()
        rest[col] = 0.0
        rest_sum = rest.sum()
        if rest_sum <= 1e-12:
            continue
        weights[i] = rest * ((1.0 - MIN_OWN_SHARE) / rest_sum)
        weights[i, col] = MIN_OWN_SHARE
    # ---- 肩线过渡：上臂最上一段权重向 chest 收敛（Live2D 的"肩垫"做法）----
    # 肩缝的残差不是权重不连续（glue 已把两侧顶点行抹平），而是**两张网格各自
    # 插值**的差异：袖子属于 chest、上臂属于 arm_upper，两者绕不同枢轴转，1px 的
    # 接缝像素对在插值后必然张开。把上臂靠近肩枢轴的顶点权重向 chest 收敛，肩部
    # 那一段就跟着躯干走、由下面几行承担旋转，缝自然合上。
    pivots = pivots or {}
    shoulder_blend: Dict[str, int] = {}
    if not SHOULDER_BLEND:
        _skip = True
    for layer, block in ([] if not SHOULDER_BLEND else zip(rig_layers, blocks)):
        own = str(layer.get("assigned_bone") or "")
        if not own.startswith("arm_upper_"):
            continue
        col_chest = bone_index_of.get("chest")
        if col_chest is None:
            continue
        start = layer.get("_row_start", 0)
        piv = pivots.get(own)
        if piv is None:
            continue
        touched = 0
        for k in range(block.shape[0]):
            i = start + k
            vy = pts[i][1]
            d = abs(float(vy) - float(piv[1]))
            t = max(0.0, 1.0 - d / (1.5 * CELL_PX))
            if t <= 0:
                continue
            row = weights[i].copy()
            row = (1.0 - t) * row
            row[col_chest] += t
            weights[i] = row
            touched += 1
        if touched:
            shoulder_blend[own] = touched
    sums = weights.sum(axis=1, keepdims=True)
    weights = np.divide(weights, sums, out=np.full_like(weights, 1.0 / len(bone_names)),
                        where=sums > 1e-12)

    # ---- 髋部过渡：胯缝附近的顶点分一部分权重给 leg_hip_* 辅助骨 ----
    # 胯缝两侧（裙摆=root / 大腿=thigh）绕不同枢轴转，1px 的像素对在插值后张开
    # 2.79px。辅助骨在髋关节处、只吃半程旋转，把两侧贴近关节的顶点都分一部分给
    # 它，两侧就朝同一"半程"收敛，相对位移差缩小。
    hip_blend: Dict[str, int] = {}
    for side in (("L", "R") if HIP_BLEND_PX > 0 else ()):
        hip_bone = f"leg_hip_{side}"
        col_hip = bone_index_of.get(hip_bone)
        piv = pivots.get(hip_bone)
        if col_hip is None or piv is None:
            continue
        touched = 0
        for i in range(len(pts)):
            own = assigned_names[row_layer[i]]
            if own not in ("root", "thigh_" + side):
                continue
            d = float(np.hypot(pts[i][0] - piv[0], pts[i][1] - piv[1]))
            t = max(0.0, 1.0 - d / HIP_BLEND_PX)
            if t <= 0:
                continue
            row = weights[i] * (1.0 - 0.35 * t)
            row[col_hip] += 0.35 * t
            weights[i] = row
            touched += 1
        hip_blend[hip_bone] = touched
    sums = weights.sum(axis=1, keepdims=True)
    weights = np.divide(weights, sums, out=np.full_like(weights, 1.0 / len(bone_names)),
                        where=sums > 1e-12)

    # ---- 胯缝刚性带：把贴缝一圈的权重**拉平**（同层内梯度归零）----
    # 诊断：hip_L 的 1029 对像素里 68.7% 两侧同属一个图层，跨层 glide/glue 对它们
    # 无效——同一图层内两个像素在 1px 距离上位移不同，只能来自"单元内权重梯度"
    # 造成的 LBS 剪切。把贴缝带宽内的顶点权重拉平成同一个行（局部刚体），
    # 该带内任意两点的相对距离在旋转下保持不变 → 裂缝归零。
    strip_stats: Dict[str, int] = {}
    if HIP_STRIP_PX > 0:
        for side in ("L", "R"):
            piv = pivots.get(f"thigh_{side}")
            if piv is None:
                continue
            rows_idx = [i for i in range(len(pts))
                        if assigned_names[row_layer[i]] in ("root", f"thigh_{side}")
                        and abs(float(pts[i][1]) - float(piv[1])) <= HIP_STRIP_PX
                        and abs(float(pts[i][0]) - float(piv[0])) <= 3.0 * CELL_PX]
            if len(rows_idx) < 2:
                continue
            mean_row = weights[rows_idx].mean(axis=0)
            mean_row = mean_row / max(1e-9, mean_row.sum())
            weights[rows_idx] = mean_row
            strip_stats[f"hip_{side}"] = len(rows_idx)

    # ---- 同侧约束：带侧别的零件只能吃同侧骨骼权重 ----
    # 对侧权重是"经躯干层中转"传进来的：裙摆层(root，跨中线)在宽半径平滑里同时
    # 拿到 shin_L 与 shin_R，再经接触带/glue 把 shin_R 抹给 boot_L。实测 boot_L
    # 带 0.112 的 shin_R、单骨骼转 15° 拽动对侧靴子 6.04px。
    # 规则：own_bone 带侧别时，把另一侧的所有列清零并重新归一化。中性层
    # (root/head/neck/chest) 不动——裙摆本来就该同时跟两侧大腿走。
    cleared = 0
    for layer, block in zip(rig_layers, blocks):
        own = str(layer.get("assigned_bone") or "")
        own_side = own[-2:] if own.endswith(("_L", "_R")) else ""
        if not own_side:
            continue
        other = "_R" if own_side == "_L" else "_L"
        start = int(layer.get("_row", 0))
    row_side = [""] * len(pts)
    cursor = 0
    for layer, block in zip(rig_layers, blocks):
        own = str(layer.get("assigned_bone") or "")
        side = own[-2:] if own.endswith(("_L", "_R")) else ""
        for _ in range(block.shape[0]):
            row_side[cursor] = side
            cursor += 1
    for i in range(len(pts)):
        side = row_side[i]
        if not side:
            continue
        other = "_R" if side == "_L" else "_L"
        cols = [k for k, bn in enumerate(bone_names) if bn.endswith(other)]
        if not cols:
            continue
        if weights[i, cols].sum() <= 1e-9:
            continue
        weights[i, cols] = 0.0
        total = weights[i].sum()
        if total > 1e-12:
            weights[i] /= total
            cleared += 1
    side_cleared = cleared

    # 逐顶点裁到 top_k
    keep = np.zeros_like(weights)
    for i in range(len(pts)):
        row = weights[i]
        top = np.argsort(-row)[:max(1, top_k)]
        keep[i, top] = row[top]
    sums = keep.sum(axis=1, keepdims=True)
    keep = np.divide(keep, sums, out=np.zeros_like(keep), where=sums > 1e-12)
    # 回写到各层（按该层实际用到的骨骼裁剪列）
    offset = 0
    for layer, block in zip(rig_layers, blocks):
        n = block.shape[0]
        chunk = keep[offset:offset + n]
        offset += n
        used = np.nonzero(chunk.sum(axis=0) > 1e-4)[0]
        if used.size == 0:
            continue
        layer["bones"] = [bone_names[i] for i in used]
        layer["weights"] = np.round(chunk[:, used], 6).tolist()
        # 列裁剪后行和可能因四舍五入偏离 1，重新归一化一次
        rows = np.asarray(layer["weights"], dtype=float)
        sums2 = rows.sum(axis=1, keepdims=True)
        rows = np.divide(rows, sums2, out=np.zeros_like(rows), where=sums2 > 0)
        layer["weights"] = rows.tolist()
    changed = float(np.abs(keep - before).max()) if keep.size else 0.0
    return {"vertices": int(len(pts)), "radius": radius, "iterations": iterations,
            "lambda": lam, "max_weight_delta": round(changed, 4),
            "glue_px": GLUE_PX, "glued_pairs": int(glued),
            "side_cleared_vertices": int(side_cleared),
            "shoulder_blend_vertices": shoulder_blend,
            "hip_blend_vertices": hip_blend,
            "hip_rigid_strip_vertices": strip_stats}


#: 肢体层里"离主体很远"的碎片：面积占比上限与最小间距（px）。
#: 背景：AI 素材的 ``hand_l_upper`` 层除了手臂，还吃到 7 块贴着发丝的碎片
#: （68~125px，在头发轮廓上）。静止看不出（被 hair_front 盖住），一抬臂整片
#: 碎片跟着手臂飞走，肩缝直接从 0.67px 顶到 14.27px —— 那不是蒙皮撕裂，是
#: **像素归属错**。碎片不该跟着肢体骨走，应交给覆盖该处的邻层骨骼。
STRAY_AREA_RATIO = 0.08
STRAY_MIN_GAP_PX = 0.8 * CELL_PX


def split_stray_components(visible: np.ndarray, masks: Dict[str, np.ndarray],
                           own_name: str, mid_x: float,
                           own_key: Optional[str] = None,
                           head_layers: Sequence[str] = ()) -> List[Tuple[np.ndarray, str]]:
    """把肢体层里"离主体很远"的碎片剥出来，返回 [(碎片掩码, 邻层骨骼)]。

    判据全是几何的：面积 < ``STRAY_AREA_RATIO`` × 本层、到主体最近距离
    ≥ ``STRAY_MIN_GAP_PX``。邻层骨骼取"碎片质心处最近的另一层"的归属骨骼——
    发丝旁的碎片交给头发层（head），裙摆旁的交给裙摆层（root），不猜语义。
    """
    import cv2

    num, labels, stats, _centroids = cv2.connectedComponentsWithStats(
        visible.astype(np.uint8), 8)
    if num <= 2:
        return []
    areas = stats[1:, cv2.CC_STAT_AREA]
    main = 1 + int(np.argmax(areas))
    main_area = int(areas.max())
    main_mask = labels == main
    others = np.zeros_like(visible)
    for name, mask in masks.items():
        if name != (own_key or own_name):
            others |= mask
    if not others.any():
        return []
    from scipy import ndimage

    dist_main = ndimage.distance_transform_edt(~main_mask)
    dist_other, inds = ndimage.distance_transform_edt(~others, return_indices=True)
    out: List[Tuple[np.ndarray, str]] = []
    for comp in range(1, num):
        if comp == main:
            continue
        area = int(stats[comp, cv2.CC_STAT_AREA])
        if area > STRAY_AREA_RATIO * max(1, main_area) or area < 24:
            continue
        comp_mask = labels == comp
        if float(dist_main[comp_mask].min()) < STRAY_MIN_GAP_PX:
            continue
        # 碎片质心处最近的另一层 -> 骨骼
        ys, xs = np.nonzero(comp_mask)
        cy, cx = int(round(ys.mean())), int(round(xs.mean()))
        ny, nx = int(inds[0][cy, cx]), int(inds[1][cy, cx])
        if float(dist_other[cy, cx]) > 3.0 * CELL_PX:
            continue
        names = [n for n, m in masks.items() if m[ny, nx]]
        if not names:
            continue
        # 贴着头发轮廓的碎片优先归给 head：这些像素本来就是发丝边缘，归到衬衫
        # （最近的层是衣服）会把衬衫的包围盒撑大，网格变粗、肩缝反而变差。
        head_mask = np.zeros_like(visible)
        for n, m in masks.items():
            if n in head_layers:
                head_mask |= m
        from scipy import ndimage as _nd
        near_head = bool(_nd.binary_dilation(head_mask, iterations=12)[ys, xs].any())
        own_cx = float(xs.mean())
        bone, _parent = resolve_bone(names[0], own_cx, mid_x)
        if near_head:
            bone = "head"
        out.append((comp_mask, bone))
    return out


#: 肘部"矫正权重带"：接缝两侧共用同一个几何权重场，缝上两行才可能相等。
#:
#: 诊断：仅靠跨层平滑时，上臂层在肘部带 chest .17、前臂层带 chest .06~.17，两行
#: 的"跟臂份额"差 0.1，75° 抬臂在 100px 力臂上就是 10px 的开缝。
#: 带内按到接缝的有符号距离线性混合（缝上 t=0.5，两层都是各半），带外一律不碰。
CORRECTION_BAND_PX = 44.0

#: 矫正带的作用半径（相对"肩到肘"的距离倍率），超出关节邻域不参与。
CORRECTION_ZONE = 0.55


def apply_correction_bands(rig_layers: List[Dict[str, object]], out_dir: Path,
                           canvas: Tuple[int, int],
                           pivots: Dict[str, Tuple[float, float]]) -> Dict[str, object]:
    """在肘部铺"共享权重场"（见 ``CORRECTION_BAND_PX``）。

    只改权重，不动像素、不动枢轴；带外一个顶点都不碰。

    肩窝**不做**权重带：手臂是刚性肢体，把它靠近缝的一段拌到胸/肩骨上，上臂在
    45°/75° 会明显变"橡皮管"（条带证据里能直接看到波浪边）。肩缝的成因是静止时
    手臂画在躯干旁边、抬臂后手臂离开袖口，属于叠压关系的正常相对位移，不是撕裂；
    实测内部空洞 0px、新增透明 0px。
    """
    from scipy.spatial import cKDTree

    shape = (int(canvas[1]), int(canvas[0]))
    bone_mask = _bone_union_masks(rig_layers, out_dir, shape)
    # 带宽按画布长边缩放：44px 在 900×1600 上是"肘窝"，在 600×900 的合成素材上
    # 已经盖住大半条前臂，静止姿态的 ±2° 臂摆会被放大成假缝。
    band_scale = float(np.clip(max(canvas) / 1600.0, 0.55, 1.0))
    band = CORRECTION_BAND_PX * band_scale
    stats: Dict[str, object] = {"band_px": round(band, 1), "band_scale": round(band_scale, 3)}

    def _joint_points(parent_mask: np.ndarray, child_mask: np.ndarray,
                      pivot: Tuple[float, float], radius: float) -> np.ndarray:
        """接缝像素集合：父/子掩码的接触点，只取关节半径内的。"""
        import cv2

        kernel = np.ones((3, 3), dtype=np.uint8)
        contact = (cv2.dilate(child_mask.astype(np.uint8), kernel).astype(bool)
                   & parent_mask)
        ys, xs = np.nonzero(contact)
        if ys.size == 0:
            return np.zeros((0, 2))
        keep = np.hypot(xs - pivot[0], ys - pivot[1]) <= radius
        return np.stack([xs[keep], ys[keep]], axis=1).astype(float)

    for side in ("L", "R"):
        upper = f"arm_upper_{side}"
        fore = f"arm_forearm_{side}"
        if upper not in bone_mask or fore not in bone_mask:
            stats[f"elbow_{side}"] = {"absent": True}
            continue
        shoulder_p = pivots.get(upper)
        elbow_p = pivots.get(fore)
        if shoulder_p is None or elbow_p is None:
            stats[f"elbow_{side}"] = {"absent": True}
            continue
        arm_len = max(1.0, math.hypot(elbow_p[0] - shoulder_p[0],
                                      elbow_p[1] - shoulder_p[1]))
        zone = CORRECTION_ZONE * arm_len
        points = _joint_points(bone_mask[upper], bone_mask[fore], elbow_p, zone)
        if len(points) == 0:
            stats[f"elbow_{side}"] = {"joints": 0}
            continue
        tree = cKDTree(points)
        touched = 0
        max_shift = 0.0
        for layer in rig_layers:
            if layer.get("role") == "sleeve":
                continue     # 袖子的权重由 apply_sleeve_rigging 统一重写
            own = str(layer["assigned_bone"])
            if own not in (upper, fore):
                continue
            sign = 1.0 if own == fore else -1.0
            box = layer["box"]
            cols, rows = int(layer["cols"]), int(layer["rows"])
            x0, y0, x1, y1 = (float(v) for v in box)
            names = list(layer["bones"])
            weights = np.asarray(layer["weights"], dtype=float)
            if weights.ndim != 2:
                continue
            extra = [k for k in (upper, fore) if k not in names]
            if extra:
                names = names + extra
                weights = np.concatenate(
                    [weights, np.zeros((weights.shape[0], len(extra)))], axis=1)
            col = {k: i for i, k in enumerate(names)}
            verts = layer.get("vertices") if layer.get("custom_grid") else None
            # 共享场 = 沿"肩→肘"轴上到肘枢轴的有符号距离 s 的线性函数：
            #   w_fore(p) = clamp(0.5 + s/band, 0, 1)
            # 两层用同一个 w_fore(p)，线性函数在任意网格上插值都精确，所以缝两侧
            # 相邻像素插出来的权重严格一致（旧版用"到最近接触像素的距离"再按层
            # 加符号，两套网格重叠但顶点不对齐，插值后在肘缝差 0.2 权重 →
            # 45° 前臂 ±16° 摆时肘缝 2.69px）。轴外（s<-band/2 / s>+band/2）
            # 权重夹到 0/1：整条上臂只跟上臂、前臂只跟前臂，不再吃平滑残值。
            u_axis = np.array([elbow_p[0] - shoulder_p[0],
                               elbow_p[1] - shoulder_p[1]], dtype=float)
            u_len = float(np.hypot(*u_axis))
            u_axis = u_axis / u_len if u_len > 1e-6 else np.array([0.0, 1.0])
            vi = 0
            for j in range(rows + 1):
                vy = y0 + (y1 - y0) * (j / rows)
                for i in range(cols + 1):
                    vx = x0 + (x1 - x0) * (i / cols)
                    if verts is not None:
                        vx, vy = float(verts[vi][0]), float(verts[vi][1])
                    s_val = (vx - elbow_p[0]) * u_axis[0] + (vy - elbow_p[1]) * u_axis[1]
                    t = min(1.0, max(0.0, 0.5 + s_val / band))
                    row = {fore: t, upper: 1.0 - t}
                    row = {k: v for k, v in row.items() if v > 1e-6}
                    shift = max((abs(row.get(k, 0.0) - weights[vi, col[k]])
                                 for k in set(row) | set(names)), default=0.0)
                    max_shift = max(max_shift, shift)
                    weights[vi, :] = 0.0
                    for k, value in row.items():
                        weights[vi, col[k]] = value
                    touched += 1
                    vi += 1
            layer["bones"] = names
            layer["weights"] = weights.tolist()
        stats[f"elbow_{side}"] = {"joints": int(len(points)), "vertices": touched,
                                  "max_weight_shift": round(max_shift, 4)}
    return stats


#: ---- 袖子拆分与绑定（AI 素材的衬衫把袖子和躯干画在同一层，单独拆出）----------
#:
#: 背景：衬衫层 ``clothes_top`` 同时包含躯干和两只短袖。抬臂 75° 时静止的袖子
#: 留在躯干上、只转手臂皮肤，袖口张开 4.4px；把袖口那一圈衬衫顶点硬拌到手臂
#: 骨上，又会把整件衬衫拽出鼓包（见 2026-12-18 实验记录）。正解是按袖窿把袖子
#: 拆成独立层，绑到 ``arm_upper_*``（复用既有骨骼，不新增第 16/17 根骨）：
#:
#: * 袖窿切开：在手臂主轴与躯干侧缘交点（解剖肩点）附近，从袖山外轮廓拐点
#:   ``Q_top`` 到腋下透明缺口顶点 ``Q_armpit`` 连一条直线，切开 ``clothes_top``；
#:   拆层只做**像素分区**（互斥、并集不变），合成结果逐像素不变（max diff 0）。
#: * 肩枢轴：手臂层（``hand_*``）的主轴与竖直 x=Q_armpit.x 的交点。旧枢轴落在
#:   袖口外的可见手臂根部（PC 最近点），绕它转袖子会把袖窿甩开 ~80px；移到
#:   解剖肩点后，袖口与手臂皮肤一起绕肩转，袖窿才是"绕枢轴滑动"而不是"被撕开"。
#: * 袖子权重：沿袖窿外法向 s 的共享梯度 ``w_arm = smoothstep(s/ramp)``——
#:   缝上一列顶点 ``s=0`` 权重 0（跟躯干静止），袖口方向 ``s>=ramp`` 权重 1
#:   （跟手臂）。网格列与袖窿缝平行对齐（第一列落在缝上），接触像素插值出来
#:   的权重≈0，缝上两侧位移一致 → 读数 ≤2px；躯干层去掉全部手臂权重、保持
#:   静止，因此不会出现之前"拉衬衫鼓包"的问题。
#: * 手臂皮肤层（``hand_*``）只保留手臂骨权重：跨层平滑曾把胸/根的份额摊到
#:   上臂上（v00 仅 28% 跟手臂），手臂变橡皮管、袖口也对不齐；改后整条手臂
#:   绕肩做刚体旋转，肘部仍由 ``apply_correction_bands`` 的共享权重场过渡。
SLEEVE_RAMP_PX = 40.0
SLEEVE_CELL_S = 8.0
SLEEVE_GRID_ROWS = 2
SLEEVE_MIN_AREA = 600
SLEEVE_NAME_RE = re.compile(r"^(?:clothes_top|shirt|top)_(l|r)$")


def _is_sleeve_layer_name(name: str) -> bool:
    norm = _normalise(name)
    return bool(SLEEVE_NAME_RE.match(norm)) or "sleeve" in norm


def _smoothstep(x: float) -> float:
    t = min(1.0, max(0.0, float(x)))
    return t * t * (3.0 - 2.0 * t)


def _runs_1d(row: np.ndarray) -> List[Tuple[int, int]]:
    idx = np.nonzero(row)[0]
    if idx.size == 0:
        return []
    out: List[Tuple[int, int]] = []
    start = prev = int(idx[0])
    for value in idx[1:].tolist():
        if value != prev + 1:
            out.append((start, prev))
            start = value
        prev = value
    out.append((start, prev))
    return out


def _layer_mask(path: Path, canvas: Tuple[int, int]) -> Optional[np.ndarray]:
    if not path.is_file():
        return None
    arr = np.array(Image.open(path).convert("RGBA"))
    if arr.shape[:2] != (int(canvas[1]), int(canvas[0])):
        return None
    return arr[:, :, 3] > 0


def detect_shirt_sleeves(layers_dir: Path, layers: Sequence[Dict[str, object]],
                         canvas: Tuple[int, int]) -> Dict[str, object]:
    """检测 ``clothes_top`` 里是否含袖子，并解出两侧袖窿切线 / 解剖肩点。

    只在**没有独立手臂层**（``arm_upper_*`` / ``arm_lower_*``）的素材上启用：
    合成素材的 ``clothes_top`` 就是纯躯干矩形、手臂本来就是独立层，不能按这套
    几何去切它（也不该把它的手臂权重改成刚体）。
    """
    import cv2

    layers_dir = Path(layers_dir)
    norm_layers = [(str(l.get("name") or ""), Path(str(l.get("path") or "")))
                   for l in layers]
    if any(_normalise(n).startswith(("arm_upper_", "arm_lower_", "arm_forearm_"))
           for n, _ in norm_layers):
        return {"applied": False,
                "reason": "素材已有独立手臂层（arm_upper_*/arm_lower_*），clothes_top 只是躯干"}
    top = [(n, p) for n, p in norm_layers if _normalise(n) == "clothes_top"]
    if not top:
        return {"applied": False, "reason": "没有 clothes_top 层"}
    top_name, top_path = top[0]
    rgba = np.array(Image.open(top_path).convert("RGBA"))
    if rgba.shape[:2] != (int(canvas[1]), int(canvas[0])):
        return {"applied": False, "reason": "clothes_top 画布尺寸与 canvas 不一致"}
    mask = rgba[:, :, 3] > 0
    H, W = mask.shape
    masks: Dict[str, np.ndarray] = {}
    for n, p in norm_layers:
        m = _layer_mask(p, canvas)
        if m is not None and m.any():
            masks[n] = m
    mid_x = float(derive_layout(masks, canvas)["mid_x"])
    yy, xx = np.mgrid[0:H, 0:W]
    sides: Dict[str, Dict[str, object]] = {}
    for screen_side in ("L", "R"):
        side_sign = -1 if screen_side == "L" else 1
        side_mask = (xx < mid_x) if screen_side == "L" else (xx >= mid_x)
        arm = np.zeros_like(mask)
        for n, _p in norm_layers:
            m = masks.get(n)
            if m is None or _is_sleeve_layer_name(n):
                continue
            norm = _normalise(n)
            if "clothes" in norm:
                continue
            ys_n, xs_n = np.nonzero(m)
            if ys_n.size == 0:
                continue
            cx_n = float(xs_n.mean())
            bone_n, _ = resolve_bone(n, cx_n, mid_x)
            if not bone_n.startswith(("arm_upper_", "arm_forearm_")):
                continue
            if side_of(cx_n, mid_x) != screen_side:
                continue
            arm |= m
        if not arm.any():
            continue
        num, labels, stats, _ = cv2.connectedComponentsWithStats(
            arm.astype(np.uint8), 8)
        main = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
        comp = labels == main
        ys, xs = np.nonzero(comp)
        C = np.array([float(xs.mean()), float(ys.mean())])
        cov = np.cov(np.stack([xs - C[0], ys - C[1]]))
        vals, vecs = np.linalg.eigh(cov)
        u = vecs[:, int(np.argmax(vals))]
        if float(u[0]) * side_sign < 0:
            u = -u
        y0, y1 = int(ys.min()), int(ys.max())
        # 躯干侧缘：手臂下半段那些行里，含中线的躯干 run 的外边界。
        edge_samples = []
        for y in range(max(0, y1 - 60), max(1, min(H, y1 - 15))):
            tr = next((r for r in _runs_1d(mask[y]) if r[0] <= mid_x <= r[1]), None)
            if tr is not None:
                edge_samples.append(tr[1] if screen_side == "R" else tr[0])
        if not edge_samples:
            continue
        torso_edge = float(np.median(edge_samples))
        # 腋下：躯干 run 与袖子 run 之间、**贴着躯干侧缘**的第一条 1..12px 透明缺口。
        # 只要求 gap 小不够：袖口下角自己也有 2px 缺口（x=599），会把腋点认到袖子上。
        armpit = None
        for y in range(y0 + 2, min(H, y1 + 1)):
            rs = _runs_1d(mask[y])
            torso_run = next((r for r in rs if r[0] <= mid_x <= r[1]), None)
            if torso_run is None:
                continue
            if screen_side == "R":
                nxt = [r for r in rs if r[0] > torso_run[1]]
                if not nxt:
                    continue
                a = nxt[0][0]
                gap = a - torso_run[1] - 1
                center = (torso_run[1] + a) / 2.0
                if 1 <= gap <= 12 and abs(center - torso_edge) <= 25:
                    armpit = (center, float(y))
                    break
            else:
                prv = [r for r in rs if r[1] < torso_run[0]]
                if not prv:
                    continue
                b = prv[-1][1]
                gap = torso_run[0] - b - 1
                center = (b + torso_run[0]) / 2.0
                if 1 <= gap <= 12 and abs(center - torso_edge) <= 25:
                    armpit = (center, float(y))
                    break
        if armpit is None:
            continue
        q_arm = np.array(armpit, dtype=float)
        # 袖山外轮廓拐点：外轮廓在 4 行内开始快速外扩的位置
        ext: Dict[int, int] = {}
        for y in range(int(q_arm[1]) - 10):
            xs_row = np.nonzero(mask[y] & side_mask[y])[0]
            if xs_row.size:
                ext[y] = int(xs_row.min()) if screen_side == "L" else int(xs_row.max())
        q_top = None
        for y in sorted(ext):
            if y + 4 in ext and abs(ext[y + 4] - ext[y]) >= 5:
                q_top = np.array([float(ext[y]), float(y)])
                break
        if q_top is None:
            continue
        tvec = q_arm - q_top
        tlen = float(np.hypot(*tvec))
        if tlen < 10:
            continue
        tdir = tvec / tlen
        nvec = np.array([tdir[1], -tdir[0]])
        if float(np.dot(nvec, C - q_top)) < 0:
            nvec = -nvec
        s_map = (xx - q_top[0]) * nvec[0] + (yy - q_top[1]) * nvec[1]
        below = yy > q_arm[1]
        arm_side_below = ((xx - q_arm[0]) * side_sign) > 1.5
        slv = (mask & side_mask & (s_map > 0) & (yy >= q_top[1] - 1)
               & (~below | arm_side_below))
        num2, labels2, stats2, _ = cv2.connectedComponentsWithStats(
            slv.astype(np.uint8), 8)
        keep = np.zeros_like(slv)
        for comp_i in range(1, num2):
            if int(stats2[comp_i, cv2.CC_STAT_AREA]) >= SLEEVE_MIN_AREA:
                keep |= labels2 == comp_i
        slv = keep
        if int(slv.sum()) < SLEEVE_MIN_AREA:
            continue
        t_axis = (q_arm[0] - C[0]) / float(u[0])
        pivot = np.array([q_arm[0], C[1] + t_axis * float(u[1])])
        anat = anatomical_side(screen_side)
        sides[anat] = {
            "side": anat, "screen_side": screen_side,
            "q_top": [round(float(q_top[0]), 2), round(float(q_top[1]), 2)],
            "q_armpit": [round(float(q_arm[0]), 2), round(float(q_arm[1]), 2)],
            "pivot": [round(float(pivot[0]), 2), round(float(pivot[1]), 2)],
            "normal": [round(float(nvec[0]), 4), round(float(nvec[1]), 4)],
            "tangent": [round(float(tdir[0]), 4), round(float(tdir[1]), 4)],
            "arm_axis": [round(float(u[0]), 4), round(float(u[1]), 4)],
            "ramp_px": SLEEVE_RAMP_PX,
            "area_px": int(slv.sum()),
            "mask": slv,
        }
    if len(sides) != 2:
        return {"applied": False, "reason": "未能解出两侧袖窿几何",
                "detected": sorted(sides)}
    return {"applied": True, "top_layer": top_name, "mid_x": round(mid_x, 2),
            "sides": sides}


def _composite_layers(rgba_list: Sequence[np.ndarray]) -> np.ndarray:
    """按层序做 source-over，返回 uint8 RGBA（用于核对拆层前后合成不变）。"""
    out = np.zeros(rgba_list[0].shape, dtype=np.float32)
    for arr in rgba_list:
        src = arr.astype(np.float32)
        sa = src[:, :, 3:4] / 255.0
        da = out[:, :, 3:4] / 255.0
        oa = sa + da * (1.0 - sa)
        rgb = (src[:, :, :3] * sa + out[:, :, :3] * da * (1.0 - sa)) / np.maximum(oa, 1e-6)
        out = np.concatenate([rgb, oa * 255.0], axis=2)
    return np.clip(np.round(out), 0, 255).astype(np.uint8)


def split_shirt_sleeves(layers_dir: Path, layers: Sequence[Dict[str, object]],
                        canvas: Tuple[int, int]) -> Dict[str, object]:
    """把 ``clothes_top`` 里的两只袖子拆成独立层并更新清单（层数变化写清楚）。

    只做像素分区：袖子 / 躯干互斥、并集等于原层，RGB 与 alpha 逐位不变。
    返回的 ``composite_max_diff`` 来自拆分前后全部图层按层序合成后的逐通道差。
    """
    layers_dir = Path(layers_dir)
    info = detect_shirt_sleeves(layers_dir, layers, canvas)
    if not info.get("applied"):
        return info
    manifest_path = layers_dir / "layer_manifest.json"
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    entries: List[Dict[str, object]] = list(data.get("layers") or [])
    draw_order: List[str] = list(data.get("draw_order") or [])
    idx = next(i for i, e in enumerate(entries)
               if str(e.get("id") or e.get("name")) == "clothes_top")
    template = dict(entries[idx])
    top_png = layers_dir / str(template.get("file") or "clothes_top.png")
    orig = np.array(Image.open(top_png).convert("RGBA"))
    orig_mask = orig[:, :, 3] > 0

    # 拆分前合成（用拆层前的全部图层）
    order_before = [str(e.get("file")) for e in entries
                    if e.get("file") and (layers_dir / str(e.get("file"))).is_file()]
    before_imgs = [np.array(Image.open(layers_dir / f).convert("RGBA"))
                   for f in order_before]

    sleeves = [info["sides"][k] for k in ("L", "R") if k in info["sides"]]
    union = np.zeros_like(orig_mask)
    for s in sleeves:
        m = s["mask"]
        if (union & m).any():
            raise RuntimeError("袖子掩码互相重叠")
        union |= m
    if (union & ~orig_mask).any():
        raise RuntimeError("袖子掩码越出 clothes_top 可见区域")
    torso_mask = orig_mask & ~union

    new_files: List[str] = []
    new_entries: List[Dict[str, object]] = []
    for s in sleeves:
        anat = str(s["side"])
        fname = f"clothes_top_{anat}.png"
        arr = np.zeros_like(orig)
        m = s["mask"]
        arr[m] = orig[m]
        Image.fromarray(arr, "RGBA").save(layers_dir / fname)
        ys, xs = np.nonzero(m)
        entry = dict(template)
        entry.update({
            "id": f"clothes_top_{anat}",
            "name_zh": f"服装_上装_袖_{anat}",
            "side": anat,
            "file": fname,
            "bbox": [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())],
            "pixel_count": int(m.sum()),
            "status": "derived",
            "provenance": "split_from_clothes_top",
            "source_mask": "clothes_top",
            "derived": True,
            "split_from": "clothes_top",
            "role": "sleeve",
            "sleeve_geometry": {k: v for k, v in s.items() if k != "mask"},
        })
        new_entries.append(entry)
        new_files.append(fname)

    torso = np.zeros_like(orig)
    torso[torso_mask] = orig[torso_mask]
    Image.fromarray(torso, "RGBA").save(layers_dir / "clothes_top.png")
    ys_t, xs_t = np.nonzero(torso_mask)
    template.update({
        "bbox": [int(xs_t.min()), int(ys_t.min()), int(xs_t.max()), int(ys_t.max())],
        "pixel_count": int(torso_mask.sum()),
        "derived": True,
        "split_children": [f"clothes_top_{s['side']}" for s in sleeves],
        "role": "torso",
        "split_note": "袖子已拆为 clothes_top_L / clothes_top_R 独立层（像素分区，合成不变）",
    })
    entries[idx] = template
    entries[idx + 1:idx + 1] = new_entries
    pos = draw_order.index("clothes_top") if "clothes_top" in draw_order else idx
    draw_order[pos + 1:pos + 1] = [f"clothes_top_{s['side']}" for s in sleeves]
    data["layers"] = entries
    data["draw_order"] = draw_order
    data["layer_changes"] = {
        "operation": "split_sleeves_from_clothes_top",
        "before": len(order_before),
        "after": len(entries),
        "added": [f"clothes_top_{s['side']}" for s in sleeves],
        "updated": ["clothes_top"],
        "note": ("把袖子从衬衫/躯干同层拆成独立层并绑到 arm_upper_L/R；"
                 "只做像素分区，拆层合成逐像素不变（max diff 0）"),
    }
    manifest_path.write_text(json.dumps(data, ensure_ascii=False, indent=2),
                             encoding="utf-8")

    # 拆分后合成，核对 max diff
    order_after = [str(e.get("file")) for e in entries
                   if e.get("file") and (layers_dir / str(e.get("file"))).is_file()]
    after_imgs = [np.array(Image.open(layers_dir / f).convert("RGBA"))
                  for f in order_after]
    comp_before = _composite_layers(before_imgs)
    comp_after = _composite_layers(after_imgs)
    max_diff = int(np.abs(comp_before.astype(np.int16) - comp_after.astype(np.int16)).max())
    pixel_diff = int(np.any(comp_before != comp_after, axis=2).sum())

    # 更新 layer_provenance.json / layer_guide.json（如果存在）
    prov_path = layers_dir / "layer_provenance.json"
    if prov_path.is_file():
        prov = json.loads(prov_path.read_text(encoding="utf-8"))
        pl = prov.get("layers") or {}
        if "clothes_top" in pl:
            pl["clothes_top"]["bbox"] = template["bbox"]
        for s in sleeves:
            anat = str(s["side"])
            arr = np.array(Image.open(layers_dir / f"clothes_top_{anat}.png").convert("RGBA"))
            ys, xs = np.nonzero(arr[:, :, 3] > 0)
            import hashlib
            pl[f"clothes_top_{anat}"] = {
                "bbox": [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())],
                "origin": [0, 0], "synthesized": False,
                "alpha_checksum": hashlib.sha256(arr[:, :, 3].tobytes()).hexdigest(),
            }
        prov["layers"] = pl
        prov_path.write_text(json.dumps(prov, ensure_ascii=False, indent=2),
                             encoding="utf-8")
    guide_path = layers_dir / "layer_guide.json"
    if guide_path.is_file():
        guide = json.loads(guide_path.read_text(encoding="utf-8"))
        gl = list(guide.get("layers") or [])
        gpos = next((i for i, e in enumerate(gl)
                     if str(e.get("name")) == "clothes_top"), None)
        if gpos is not None:
            base = dict(gl[gpos])
            base["bbox"] = template["bbox"]
            base["pixel_count"] = template["pixel_count"]
            base["size"] = [int(template["bbox"][2] - template["bbox"][0] + 1),
                            int(template["bbox"][3] - template["bbox"][1] + 1)]
            gl[gpos] = base
            add = []
            for s in sleeves:
                anat = str(s["side"])
                arr = np.array(Image.open(layers_dir / f"clothes_top_{anat}.png").convert("RGBA"))
                ys, xs = np.nonzero(arr[:, :, 3] > 0)
                rgb = arr[ys, xs, :3].mean(axis=0).round().astype(int).tolist() if ys.size else [0, 0, 0]
                ent = dict(base)
                ent.update({
                    "name": f"clothes_top_{anat}",
                    "path": str(layers_dir / f"clothes_top_{anat}.png"),
                    "bbox": [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())],
                    "size": [int(xs.max() - xs.min() + 1), int(ys.max() - ys.min() + 1)],
                    "pixel_count": int(len(xs)),
                    "mean_color": rgb,
                    "occluded_by": [],
                    "split_from": "clothes_top",
                })
                add.append(ent)
            gl[gpos + 1:gpos + 1] = add
            for i, e in enumerate(gl):
                e["draw_index"] = i
            guide["layers"] = gl
            guide["layer_count"] = len(gl)
            guide_path.write_text(json.dumps(guide, ensure_ascii=False, indent=2),
                                  encoding="utf-8")

    side_summary = {}
    for s in sleeves:
        side_summary[str(s["side"])] = {k: v for k, v in s.items() if k != "mask"}
    return {
        "applied": True,
        "operation": "split_sleeves_from_clothes_top",
        "before_layers": len(order_before),
        "after_layers": len(entries),
        "added_layers": [f"clothes_top_{s['side']}" for s in sleeves],
        "sleeve_area_px": int(union.sum()),
        "torso_area_px": int(torso_mask.sum()),
        "composite_max_diff": max_diff,
        "composite_changed_pixels": pixel_diff,
        "sides": side_summary,
    }


def _sleeve_layer_entry(filename: str, name: str, box: Sequence[int],
                        bone: str, parent: Optional[str],
                        geometry: Dict[str, object]) -> Dict[str, object]:
    """袖子层：顶点按袖窿切线对齐（第一列正好落在缝上，法向 s=0）。"""
    q_top = np.array(geometry["q_top"], dtype=float)
    nvec = np.array(geometry["normal"], dtype=float)
    tdir = np.array(geometry["tangent"], dtype=float)
    ramp = float(geometry.get("ramp_px") or SLEEVE_RAMP_PX)
    x0, y0, x1, y1 = (float(v) for v in box)
    corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    s_corner = [float((np.array(p) - q_top) @ nvec) for p in corners]
    t_corner = [float((np.array(p) - q_top) @ tdir) for p in corners]
    s_hi = max(SLEEVE_CELL_S * 2.0, max(s_corner))
    cols = max(2, int(round(s_hi / SLEEVE_CELL_S)))
    rows = SLEEVE_GRID_ROWS
    t_lo, t_hi = min(t_corner), max(t_corner)
    vertices: List[List[float]] = []
    weights: List[List[float]] = []
    for j in range(rows + 1):
        tj = t_lo + (t_hi - t_lo) * (j / rows)
        for i in range(cols + 1):
            si = s_hi * (i / cols)
            p = q_top + tdir * tj + nvec * si
            vertices.append([round(float(p[0]), 3), round(float(p[1]), 3)])
            w = round(_smoothstep(si / max(1e-6, ramp)), 6)
            weights.append([w, round(1.0 - w, 6)])
    return {
        "name": name,
        "src": f"layers/{filename}",
        "box": [int(v) for v in box],
        "cols": cols,
        "rows": rows,
        "bones": [bone, "chest"],
        "weights": weights,
        "assigned_bone": bone,
        "parent_bone": parent,
        "vertex_count": len(vertices),
        "vertices": vertices,
        "custom_grid": True,
        "role": "sleeve",
        "sleeve_geometry": {k: v for k, v in geometry.items() if k != "mask"},
    }


def apply_sleeve_rigging(rig_layers: List[Dict[str, object]],
                         canvas: Tuple[int, int]) -> Dict[str, object]:
    """袖子层的最终权重：躯干不动、手臂刚性、袖子沿袖窿法向在两者间做梯度。

    放在 ``smooth_seam_weights`` / ``apply_correction_bands`` 之后：跨层平滑会把
    躯干/胸的权重抹到手臂与袖子上（正是"袖子跟不动、手臂变软"的来源），这一
    步把三类层的权重重写为确定形式：

    * 躯干 ``clothes_top``：手臂列清零并归一化（躯干保持静止，不被手臂拽动）；
    * 袖子层：``w_arm(p) = smoothstep(s/ramp)``（s 为到袖窿切线的有符号距离，
      缝上 s=0）。**缝上一列（s=0）直接取躯干层在投影点的权重**，再按 ``w_arm``
      过渡到 ``arm_upper_side``——这样呼吸/头部小动作时缝两侧位移完全一致
      （只取 chest 会在 idle 的 ±2° 臂摆/呼吸下留下 2.1px 假缝）；
    * 手臂皮肤层（``hand_*`` 等归到 arm_upper/arm_forearm 的非袖子层）：只保留
      同侧上臂/前臂两列并归一化，肘部混合比例沿用矫正带的结果。
    """
    sleeve_layers = [l for l in rig_layers if l.get("role") == "sleeve"]
    if not sleeve_layers:
        return {"applied": False}
    stats: Dict[str, object] = {"sleeve_layers": [], "torso": None, "arm_layers": []}

    def _quant(row: Sequence[float]) -> List[float]:
        """量化到 6 位小数并保证行和恰为 1.000000。

        验收输入导出会把权重再 round(·, 6) 一次；长小数行（smoothstep 出来的
        0.216853…）二次舍入后行和会变成 0.999999/1.000001，bone_weights 判
        FAIL（实测袖层 14 行）。这里先按最大项配平到 6 位，二次舍入不再漂移。
        """
        vals = [round(float(v), 6) for v in row]
        diff = round(1.0 - sum(vals), 6)
        if diff != 0.0 and vals:
            k = max(range(len(vals)), key=lambda i: vals[i])
            vals[k] = round(vals[k] + diff, 6)
        return vals

    torso = next((l for l in rig_layers
                  if l.get("role") != "sleeve"
                  and _normalise(str(l.get("name") or "")) == "clothes_top"), None)
    if torso is None:
        return {"applied": False, "reason": "找不到躯干层的 clothes_top"}

    # ---- 1) 所有"非手臂"层：清掉跨层平滑借来的手臂权重 ----
    # 跨层平滑会把手臂权重抹到头发/脸/裙摆/腰封/领口上（实测 hair_back 0.168、
    # clothes_bottom 0.297、frag_chest 0.283）。手臂只抬 ±2° 时看不出来；袖子拆层
    # 后手臂绕肩抬 75°，这些残留会把裙摆拽出红块、把头发拉变形。袖子/手臂以外
    # 的层都不该跟手臂骨走，这里统一清零并归一化、裁掉全零列。
    arm_bones = {"arm_upper_L", "arm_forearm_L", "arm_upper_R", "arm_forearm_R"}
    cleaned_layers = []
    for layer in rig_layers:
        own = str(layer.get("assigned_bone") or "")
        if own in arm_bones:
            continue
        names = list(layer["bones"])
        weights = np.asarray(layer["weights"], dtype=float)
        arm_cols = [i for i, b in enumerate(names) if str(b) in arm_bones]
        if not arm_cols:
            continue
        fallback_col = next((i for i, b in enumerate(names)
                             if str(b) == own or str(b) == "chest"), 0)
        for k in range(weights.shape[0]):
            row = weights[k].copy()
            for i in arm_cols:
                row[i] = 0.0
            total = float(row.sum())
            if total <= 1e-9:
                row[fallback_col] = 1.0
                total = 1.0
            weights[k] = row / total
        keep_cols = [i for i in range(len(names)) if float(weights[:, i].max()) > 1e-9]
        layer["bones"] = [names[i] for i in keep_cols]
        layer["weights"] = [_quant(r) for r in weights[:, keep_cols].tolist()]
        cleaned_layers.append({"layer": layer["name"], "arm_columns_zeroed": len(arm_cols)})
    torso_names = list(torso["bones"])
    torso_w = np.asarray(torso["weights"], dtype=float)
    stats["torso"] = {"layer": torso["name"], "columns_kept": len(torso_names)}
    stats["arm_weights_cleared"] = cleaned_layers

    # 躯干层（规则网格）在任意点的权重：与 _pixel_displacement 同一套三角形重心插值
    box = torso["box"]
    t_cols, t_rows = int(torso["cols"]), int(torso["rows"])
    x0, y0, x1, y1 = (float(v) for v in box)
    t_width, t_height = max(1e-6, x1 - x0), max(1e-6, y1 - y0)

    def torso_weights_at(qx: float, qy: float) -> np.ndarray:
        fu = min(max((qx - x0) / t_width * t_cols, 0.0), t_cols - 1e-6)
        fv = min(max((qy - y0) / t_height * t_rows, 0.0), t_rows - 1e-6)
        ci, cj = int(math.floor(fu)), int(math.floor(fv))
        u, v = fu - ci, fv - cj
        i0 = cj * (t_cols + 1) + ci
        i1, i2, i3 = i0 + 1, i0 + t_cols + 2, i0 + t_cols + 1
        if u >= v:
            lam = ((1.0 - u, i0), (u - v, i1), (v, i2))
        else:
            lam = ((1.0 - v, i0), (u, i2), (v - u, i3))
        out = np.zeros(len(torso_names), dtype=float)
        for w, idx in lam:
            if w > 0:
                out += w * torso_w[idx]
        total = float(out.sum())
        return out / total if total > 1e-12 else out

    # ---- 2) 袖子：缝上一列复制躯干权重，沿法向渐变到手臂骨 ----
    for layer in sleeve_layers:
        own = str(layer["assigned_bone"])
        geom = layer.get("sleeve_geometry") or {}
        q_top = np.array(geom.get("q_top", [0.0, 0.0]), dtype=float)
        nvec = np.array(geom.get("normal", [1.0, 0.0]), dtype=float)
        ramp = float(geom.get("ramp_px") or SLEEVE_RAMP_PX)
        verts = np.asarray(layer.get("vertices") or [], dtype=float)
        bones = list(torso_names)
        if own not in bones:
            bones.append(own)
        arm_idx = bones.index(own)
        rows_out = []
        for p in verts:
            s_vec = p - q_top
            s = float(s_vec @ nvec)
            w = _smoothstep(s / max(1e-6, ramp))
            q = p - nvec * s
            base = torso_weights_at(float(q[0]), float(q[1]))
            # 验收限制单顶点影响骨骼数 ≤4：躯干缝上顶点最多带 5 根（root/spine/
            # chest/neck/head），袖子再叠 arm 会到 6 根。这里把躯干基权重截到
            # 最大的 3 根（重归一化），叠上手臂后最多 4 根；在 75° 抬臂时躯干骨
            # 全体静止，截断不改变缝上位移（idle 呼吸/转头差异 <0.4px）。
            if len(base) > 3:
                top = np.argsort(base)[-3:]
                kept = np.zeros_like(base)
                kept[top] = base[top]
                total_kept = float(kept.sum())
                if total_kept > 1e-12:
                    base = kept / total_kept
            row = np.zeros(len(bones), dtype=float)
            row[:len(torso_names)] = (1.0 - w) * base
            row[arm_idx] = w
            total = float(row.sum())
            if total > 1e-12:
                row /= total
            rows_out.append(_quant(row))
        layer["bones"] = bones
        layer["weights"] = rows_out
        stats["sleeve_layers"].append(layer["name"])

    # ---- 3) 手臂皮肤：只保留同侧上臂 + 前臂 ----
    sleeve_sides = {str(l["assigned_bone"]).rsplit("_", 1)[-1] for l in sleeve_layers}
    for layer in rig_layers:
        own = str(layer.get("assigned_bone") or "")
        if layer.get("role") == "sleeve":
            continue
        if not own.startswith(("arm_upper_", "arm_forearm_")):
            continue
        side = own.rsplit("_", 1)[-1]
        if side not in sleeve_sides:
            continue
        keep = {f"arm_upper_{side}", f"arm_forearm_{side}"}
        names = list(layer["bones"])
        weights = np.asarray(layer["weights"], dtype=float)
        cols = [i for i, b in enumerate(names) if b in keep]
        if not cols:
            names = names + sorted(keep)
            weights = np.concatenate(
                [weights, np.zeros((weights.shape[0], len(keep)))], axis=1)
            cols = [i for i, b in enumerate(names) if b in keep]
        own_col = names.index(own) if own in names else cols[0]
        for k in range(weights.shape[0]):
            row = np.zeros(len(names))
            vals = weights[k, cols]
            total = float(vals.sum())
            if total <= 1e-9:
                row[own_col] = 1.0
            else:
                for i, v in zip(cols, vals):
                    row[i] = float(v) / total
            weights[k] = row
        layer["bones"] = names
        layer["weights"] = [_quant(r) for r in weights.tolist()]
        stats["arm_layers"].append(layer["name"])
    return {"applied": True, **stats}


def build_rig(
    layers: Sequence[Dict[str, object]],
    canvas: Tuple[int, int],
    out_dir: Path,
    backbone_prefix: str = "source",
) -> Dict[str, object]:
    """把 ``layers``（分层结果的层列表）绑成 rig 并写盘，返回 rig 字典。"""
    out_dir = Path(out_dir)
    layer_dir = out_dir / "layers"
    layer_dir.mkdir(parents=True, exist_ok=True)
    mesher = MeshGenerator()
    yy, xx = np.mgrid[0:canvas[1], 0:canvas[0]]

    # 掩码先读一遍：关节位置由它们解出来（见 derive_layout），不是写死的坐标
    masks: Dict[str, np.ndarray] = {}
    for layer in layers:
        path = Path(str(layer.get("path") or ""))
        name = str(layer.get("name") or "")
        if not name or not path.is_file():
            continue
        vis = _visible(path)
        if vis.shape == (canvas[1], canvas[0]) and vis.any():
            masks[name] = vis
    layout = derive_layout(masks, canvas)
    bone_positions = {b["name"]: tuple(b["pivot"]) for b in layout["bones"]}
    # 权重用的"锚点"取骨骼段中点，不是枢轴点：反距离权重按枢轴算时，头骨枢轴
    # 在颈根，脸的上半部分离颈枢轴反而更近——实测 AI 素材整张脸 45% 权重落到
    # neck，头一转人脸就跟着脖子走一半。Cubism 的网格权重按"到骨骼段（线段）
    # 的距离"算，这里用段中点近似，转轴仍然是枢轴（bone_positions 不动）。
    weight_anchors = _weight_anchors(bone_positions, canvas,
                                    (layout.get("evidence") or {}).get("head_box"))
    mid_x = float(layout["mid_x"])
    joints = layout["joints"]

    rig_layers: List[Dict[str, object]] = []
    pending_frag: Dict[str, np.ndarray] = {}
    # 哪些源层最终会绑到 head（发/脸/五官）：碎片归位时用来判"贴着头发"
    head_names = []
    for name_p, mask_p in masks.items():
        ys_p, xs_p = np.nonzero(mask_p)
        if ys_p.size == 0:
            continue
        bone_p, _ = resolve_bone(name_p, float(xs_p.mean()), float(BASE_MID_X))
        if bone_p == "head":
            head_names.append(name_p)
    # 合成图：碎片并层时要从这里取像素（碎片来自别的源层，宿主层 PNG 里没有）
    composite_path = Path(out_dir) / "transparent.png"
    composite = (Image.open(composite_path).convert("RGBA")
                 if composite_path.is_file() else None)
    for layer in layers:
        name = str(layer.get("name") or "")
        path = Path(str(layer.get("path") or ""))
        if not name or not path.is_file():
            continue
        image = Image.open(path).convert("RGBA")
        visible = _visible(path)
        if visible.shape != (canvas[1], canvas[0]) or not visible.any():
            continue

        raw = _normalise(name)
        sleeve_geom = layer.get("sleeve_geometry")
        is_sleeve = bool(sleeve_geom)
        spec = SPLIT.get(raw)
        if spec is None:
            ys, xs = np.nonzero(visible)
            x_center = float(xs.mean())
            bone, parent = resolve_bone(name, x_center, mid_x)

            def _emit(sub_name: str, mask: np.ndarray, sub_bone: str,
                      sub_parent: Optional[str]) -> None:
                src_img = image
                if sleeve_geom:
                    # 袖子：网格列沿袖窿切线对齐（见 _sleeve_layer_entry），
                    # 不做碎片剥离（袖子本身就是分区后的整块），权重稍后由
                    # apply_sleeve_rigging 按共享梯度重写。
                    sub, box = _crop(src_img, mask)
                    fname = f"{len(rig_layers):03d}_{sub_name}.png"
                    sub.save(layer_dir / fname)
                    rig_layers.append(_sleeve_layer_entry(
                        fname, sub_name, box, sub_bone, sub_parent, sleeve_geom))
                    return
                """落盘一层；肢体段先剥掉"离主体很远"的碎片（见 split_stray_components）。

                碎片在静止时被上层盖住、看不出来，一抬臂就整片跟着肢体飞走：
                AI 素材的上臂层吃到 7 块发丝碎片，75° 时肩缝从 0.67px 顶到 14.27px。
                """
                if sub_bone.startswith(("arm_upper_", "arm_forearm_", "thigh_", "shin_")):
                    strays = split_stray_components(mask, masks, sub_name, mid_x,
                                                    own_key=name, head_layers=head_names)
                    if strays:
                        # 碎片**不单独成层**：多一个图层就多一轮 clip+drawImage，
                        # 7 块碎片把浏览器实测从 59fps 拉到 38fps。并回同骨骼的宿主层
                        # 即可——像素归属不变，绑定也正确，只是不再是一个独立图层。
                        for frag, frag_bone in strays:
                            pending_frag[frag_bone] = (pending_frag[frag_bone] | frag
                                                       if frag_bone in pending_frag else frag)
                        mask = mask & ~np.any(np.stack([m for m, _ in strays]), axis=0)
                        if not mask.any():
                            return
                if sub_bone in pending_frag:
                    frag_mask = pending_frag.pop(sub_bone)
                    mask = mask | frag_mask
                    # 碎片像素来自**它自己的源层**（上臂层），宿主层的 PNG 里没有这些
                    # 像素。合并时把它们从合成图取过来，否则并层会把它们变成全透明。
                    if composite is not None:
                        arr = np.array(src_img.convert("RGBA"))
                        comp = np.array(composite)
                        arr[frag_mask] = comp[frag_mask]
                        src_img = Image.fromarray(arr, "RGBA")
                sub, box = _crop(src_img, mask)
                fname = f"{len(rig_layers):03d}_{sub_name}.png"
                sub.save(layer_dir / fname)
                rig_layers.append(_layer_entry(
                    mesher, fname, sub_name, box, sub_bone, sub_parent,
                    weight_anchors, mask))

            # 跨关节的层（长袜、袖口、被并成一整条的手臂）按关节再切一刀：
            # 整层绑到小腿时，袜口那一段会跟着小腿转，而它底下的 thigh 层不转，
            # 关节处就会被拉开（实测跨过膝盖的长袜让 knee 裂缝到 2.1px）。
            # 切分只改层的归属，不改像素（split_identity 仍为 0）。
            pivot_y = bone_positions[bone][1] if bone in bone_positions else None
            parent_bone = PARENT.get(bone)
            parent_y = (bone_positions[parent_bone][1]
                        if parent_bone in bone_positions else None)
            # 只对"父骨骼在上方"的层（手臂/腿）做跨关节切分：长袜、靴筒、袖子
            # 常常从腰/肩一直画到脚/手。整块绑到肢体骨时，它在关节上方那段会跟着
            # 肢体甩（实测 AI 素材的袜子从 y=719 起、胯在 903，3° 就把胯缝拉到
            # 16px）。切分只改归属，不改像素（split_identity 仍为 0）。
            # 只对"肢体段"（上臂/前臂/大腿/小腿）做跨关节切分：头骨虽然也在
            # 父骨骼下方、枢轴关系反过来（父在上方），把脸按颈关节切开会把脸的
            # 上半部判给脖子骨（实测 face/hair_back 被切成 _upper/_lower 两层）。
            limb_segment = bone.startswith(("arm_upper_", "arm_forearm_",
                                            "thigh_", "shin_"))
            crosses = (limb_segment and not is_sleeve
                       and pivot_y is not None and parent_y is not None
                       and parent_y < pivot_y - 1.0
                       and ys.min() < pivot_y - 0.35 * (pivot_y - parent_y))
            if crosses:
                # 手臂按垂直于走向的切面切（Pivot 处沿主轴的中位点）；腿仍按水平线切，
                # 竖直的腿两者等价，不动腿能少一片回归面。
                frame = (_limb_split_frame(visible, bone_positions.get("chest"))
                         if bone.startswith("arm_") else None)
                if frame is not None:
                    axis, origin = frame
                    proj = ((xx - origin[0]) * axis[0] + (yy - origin[1]) * axis[1])
                    segments = (("_upper", visible & (proj < 0)),
                                ("_lower", visible & (proj >= 0)))
                else:
                    segments = (("_upper", visible & (yy < pivot_y)),
                                ("_lower", visible & (yy >= pivot_y)))
                for suffix, mask in segments:
                    if not mask.any():
                        continue
                    sub_bone = parent_bone if suffix == "_upper" else bone
                    _emit(f"{raw}{suffix}", mask, sub_bone, PARENT.get(sub_bone))
                continue
            _emit(raw, visible, bone, parent)
            continue

        joint_key = spec.get("joint")
        split_y = float(joints[joint_key]["L"]) if joint_key else None
        for side in ("L", "R"):
            anat = anatomical_side(side)   # 骨骼/子层名用角色自身侧，掩码用画面侧
            if joint_key:
                split_y = float(joints[joint_key][anat])
            side_mask = visible & ((xx < mid_x) if side == "L" else (xx >= mid_x))
            if not side_mask.any():
                continue
            segments = [("", side_mask)] if split_y is None else [
                ("_upper", side_mask & (yy < split_y)),
                ("_lower", side_mask & (yy >= split_y)),
            ]
            for suffix, mask in segments:
                if not mask.any():
                    continue
                sub_name = f"{raw}_{anat}{suffix}"
                ys, xs = np.nonzero(mask)
                x_center = float(xs.mean())
                bone, parent = resolve_bone(
                    f"{sub_name}", x_center, mid_x) if split_y is None else _split_bone(
                        raw, anat, suffix)
                sub, box = _crop(src_img, mask)
                fname = f"{len(rig_layers):03d}_{sub_name}.png"
                sub.save(layer_dir / fname)
                rig_layers.append(_layer_entry(
                    mesher, fname, sub_name, box, bone, parent, weight_anchors, mask))

    # 碎片没等到宿主骨骼的层（该骨骼在本素材里没有别的层）：单独落一层，别丢像素
    for frag_bone, frag_mask in list(pending_frag.items()):
        if not frag_mask.any() or composite is None:
            continue
        sub, box = _crop(composite, frag_mask)
        fname = f"{len(rig_layers):03d}_frag_{frag_bone}.png"
        sub.save(layer_dir / fname)
        rig_layers.append(_layer_entry(mesher, fname, f"frag_{frag_bone}", box, frag_bone,
                                       PARENT.get(frag_bone), weight_anchors, frag_mask))
    pending_frag.clear()

    # ---- 手臂/腿的旋转中心夹回自己的网格（改语义，不改权重）----
    _assign_rotation_centers(layout["bones"], rig_layers)
    # ---- 肩枢轴按几何重解：pivot 落在手臂链与躯干的连接处，转轴与它重合 ----
    # 顺序有意放在夹取之后：重解的结果就是"枢轴自己已经在网格上"，不需要再夹；
    # 改完枢轴必须按新锚点重算权重，否则权重还按旧肩点算（见 _recompute_layer_weights）。
    # 袖子层不参与肩/肘重解：它铺在袖窿上方，拿它当"手臂链"会把肩点拉进衣服里；
    # 上臂/前臂枢轴仍由可见手臂皮肤（hand_*）解出，随后再按袖窿几何覆盖肩点。
    arm_solve = solve_arm_joints(
        layout["bones"],
        [l for l in rig_layers if l.get("role") != "sleeve"],
        out_dir, mid_x)
    sleeve_pivot_log: List[Dict[str, object]] = []
    for layer in rig_layers:
        if layer.get("role") != "sleeve":
            continue
        own = str(layer["assigned_bone"])
        side = own.rsplit("_", 1)[-1]
        geom = layer.get("sleeve_geometry") or {}
        pivot = geom.get("pivot")
        bone = next((b for b in layout["bones"] if b["name"] == own), None)
        if pivot is None or bone is None:
            continue
        before = [round(float(v), 2) for v in bone["pivot"]]
        bone["pivot"] = [round(float(pivot[0]), 2), round(float(pivot[1]), 2)]
        bone["rotation_center"] = list(bone["pivot"])
        bone["pivot_source"] = "sleeve_armhole_arm_axis"
        sleeve_pivot_log.append({"bone": own, "joint": "shoulder",
                                 "pivot_before": before, "pivot_after": bone["pivot"],
                                 "rotation_center": bone["rotation_center"]})
    if arm_solve or sleeve_pivot_log:
        arm_solve = list(arm_solve) + sleeve_pivot_log
        bone_positions = {b["name"]: tuple(b["pivot"]) for b in layout["bones"]}
        weight_anchors = _weight_anchors(
            bone_positions, canvas, (layout.get("evidence") or {}).get("head_box"))
        _recompute_layer_weights(rig_layers, weight_anchors, mesher)

    # 每个参数按**自己的前缀**找目标层（以前所有参数共用 mouth_targets，
    # 加第二个参数时会让眼睛也被当成嘴层去缩放）。
    def _layer_targets(prefixes: Sequence[str]) -> List[str]:
        return [layer["name"] for layer in rig_layers
                if any(_normalise(layer["name"]).startswith(p) for p in prefixes)]
    # 平滑半径按画布长边缩放：同一个 48px 网格在 600×900 和 900×1600 上覆盖的
    # 相对面积不同，固定 120px 会把大图的小零件整块抹平（靴子层 45% 权重跑到
    # root），固定 58px 又压不住大图的胯缝（3.29px）。
    smooth_radius = CELL_PX * 2.5 * max(canvas) / 1600.0
    smooth_radius = float(np.clip(smooth_radius, CELL_PX * 1.2, CELL_PX * 3.0))
    smoothing = smooth_seam_weights(rig_layers, radius=smooth_radius,
                                   iterations=4, lam=0.6,
                                   pivots=bone_positions)
    # ---- 肩窝/肘部矫正权重带（接缝两侧共用一个几何权重场）----
    correction = apply_correction_bands(rig_layers, out_dir, canvas, bone_positions)
    # ---- 袖子绑定（仅当 clothes_top 拆出了袖子层）：见 apply_sleeve_rigging ----
    sleeve_rigging = apply_sleeve_rigging(rig_layers, canvas)
    # 定向 glue：按接缝口径的像素对做权重平均（见 _seam_vertex_pairs）
    seam_pairs = _seam_vertex_pairs(rig_layers, masks, canvas)
    glue_info = (glue_seam_strip(rig_layers, masks, canvas) if TARGETED_GLUE
                 else {"links": 0, "updated_last_pass": 0, "disabled": True})
    smoothing = {**smoothing, "seam_glue": glue_info,
                 "correction_bands": correction,
                 "sleeve_rigging": sleeve_rigging,
                 "seam_pair_counts": {s["joint"]: len(s["pairs"]) for s in seam_pairs}}
    param_layer_map = {
        name: {**spec, "layers": _layer_targets(spec["prefixes"])}
        for name, spec in PARAM_LAYER_MAP.items()
    }
    # 眨眼遮罩：有的素材把眼白**烘焙在 face 层里**（合成素材），只压缩眼睛层闭不上，
    # 脸层原有的白色眼球会露出来。这种情况记一个 patch 标记，播放器用 face 层自己的
    # 皮肤区域把眼睛盖住——颜色和纹理都来自已有图层，不新增素材。
    eye_spec = param_layer_map.get("ParamEyeClose")
    if eye_spec:
        face_layer = next((l for l in rig_layers if l["name"] == "face"), None)
        baked = 0
        eye_area = 0
        if face_layer is not None:
            face_rgb = np.array(Image.open(out_dir / str(face_layer["src"])).convert("RGB"))
            fx0, fy0 = int(face_layer["box"][0]), int(face_layer["box"][1])
            for eye_name in eye_spec["layers"]:
                eye = next(l for l in rig_layers if l["name"] == eye_name)
                x0, y0, x1, y1 = [int(v) for v in eye["box"]]
                eye_area += max(0, x1 - x0) * max(0, y1 - y0)
                sub = face_rgb[max(0, y0 - fy0):max(0, y1 - fy0), max(0, x0 - fx0):max(0, x1 - fx0)]
                if sub.size:
                    baked += int(((sub[:, :, 0] > 225) & (sub[:, :, 1] > 225) & (sub[:, :, 2] > 225)).sum())
        eye_spec["patch"] = bool(baked > 0.25 * max(1, eye_area))
        eye_spec["patch_source"] = "face" if face_layer is not None else None
        eye_spec["baked_eye_white_px"] = baked
        eye_spec["eye_box_area_px"] = eye_area
        eye_spec["baked_ratio"] = round(baked / max(1, eye_area), 4)
        # 遮罩色：取眼睛包围盒正下方那条皮肤的平均色（合成素材是平涂，直接用平色；
        # AI 素材也够接近，比拉伸一小块纹理更稳）。
        color = None
        if face_layer is not None:
            fx0, fy0 = int(face_layer["box"][0]), int(face_layer["box"][1])
            samples = []
            for eye_name in eye_spec["layers"]:
                eye = next(l for l in rig_layers if l["name"] == eye_name)
                x0, _, x1, y3 = [int(v) for v in eye["box"]]
                sub = face_rgb[max(0, y3 + 4 - fy0):max(0, y3 + 12 - fy0),
                               max(0, x0 - fx0):max(0, x1 - fx0)]
                if sub.size:
                    samples.append(sub.reshape(-1, 3))
            if samples:
                color = np.concatenate(samples).mean(axis=0).round().astype(int).tolist()
        eye_spec["patch_color"] = color
    # 绑定审计表：名字里的侧别 vs 画面位置 vs 实际骨骼，一列一列摆出来。
    bone_pivot = {b["name"]: b["pivot"] for b in layout["bones"]}
    bindings_detail = []
    for layer in rig_layers:
        box = layer["box"]
        cx = (box[0] + box[2]) / 2.0
        weights = np.asarray(layer["weights"], dtype=float)
        names = list(layer["bones"])
        totals = weights.sum(axis=0) if weights.size else np.zeros(len(names))
        share = (totals / totals.sum()) if totals.sum() > 0 else totals
        order = np.argsort(-share)
        bindings_detail.append({
            "layer": layer["name"],
            "name_side": ("L" if layer["name"].lower().endswith(("_l", "_left"))
                          or "_l_" in layer["name"].lower() else
                          "R" if layer["name"].lower().endswith(("_r", "_right"))
                          or "_r_" in layer["name"].lower() else None),
            "screen_side": side_of(cx, mid_x),
            "bone": layer["assigned_bone"],
            "bone_side": (str(layer["assigned_bone"]).split("_")[-1]
                          if str(layer["assigned_bone"]).endswith(("_L", "_R")) else None),
            "parent_bone": layer["parent_bone"],
            "pivot_x": bone_pivot.get(str(layer["assigned_bone"]), [None])[0],
            "dominant_bone": names[int(order[0])] if names else None,
            "dominant_share": round(float(share[int(order[0])]), 4) if names else None,
            "top_bones": [[names[i], round(float(share[i]), 4)] for i in order[:3]],
        })
    rig = {
        "canvas": list(canvas),
        "midline": mid_x,
        "bones": layout["bones"],
        "bone_layout": layout["evidence"],
        "joints": joints,
        "layers": rig_layers,
        "bindings_detail": bindings_detail,
        "side_convention": {
            "bones": "L/R = 角色自身左右（与图层名同一套侧别）",
            "screen": "x < midline 为画面左侧 = 角色右侧",
            "rule": "层名带 _L/_R 时其绑定的骨骼侧别必须与层名一致（side_consistent）",
        },
        "container": DESIGN_SPEC["container"],
        "design_spec": DESIGN_SPEC,
        "params": {
            "speed": {"min": 0.2, "max": 2.0, "default": 1.0, "label": "速度"},
            "amplitude": {"min": 0.0, "max": 2.0, "default": 1.0, "label": "幅度"},
        },
        "param_table": PARAM_TABLE,
        "param_map": PARAM_MAP,
        "param_layer_map": param_layer_map,
        "weight_smoothing": smoothing,
        "motions": MOTIONS,
        "motion_presets": MOTION_PRESETS,
        "draw_order": [layer["name"] for layer in rig_layers],
        "arm_pivot_solve": arm_solve,
        "source_prefix": backbone_prefix,
        # 能力声明：wave（抬臂 75° + 前臂摆动）只对"袖子已拆成独立层、共享梯度
        # 权重"的素材启用（AI 立绘）。合成测试素材手臂是独立矩形、无袖可拆，
        # 75° 肩部开口是真实可见的腋下开口，不声明 wave。
        "capabilities": {
            "sleeve_split": bool(sleeve_rigging.get("applied")),
            "wave": bool(sleeve_rigging.get("applied")),
            "wave_note": ("wave 只在袖子已拆层并做共享梯度绑定的素材上启用；"
                           "其它素材的肩部开口为真实几何开口，不启用 wave"),
        },
    }
    (out_dir / "rig.json").write_text(
        json.dumps(rig, ensure_ascii=False), encoding="utf-8")
    return rig


def _split_bone(base: str, side: str, suffix: str) -> Tuple[str, Optional[str]]:
    """整块层按关节拆开后的骨骼：``arms_L_upper`` -> ``arm_upper_L``。"""
    if base == "hands":
        bone = f"arm_forearm_{side}"
    elif base == "arms":
        bone = f"arm_upper_{side}" if suffix == "_upper" else f"arm_forearm_{side}"
    elif base == "legs":
        bone = f"thigh_{side}" if suffix == "_upper" else f"shin_{side}"
    else:
        bone = "chest"
    return bone, PARENT.get(bone)


def split_identity_error(
    layers: Sequence[Dict[str, object]], canvas: Tuple[int, int], rig: Dict[str, object],
    rig_dir: Path,
) -> Dict[str, object]:
    """核对"拆层后合成"与"原分层合成"是否逐像素一致（拆分不许改画面）。"""
    union_src = np.zeros(canvas[::-1], dtype=bool)
    for layer in layers:
        path = Path(str(layer.get("path") or ""))
        if path.is_file():
            vis = _visible(path)
            if vis.shape == union_src.shape:
                union_src |= vis
    union_rig = np.zeros_like(union_src)
    for layer in rig["layers"]:
        path = Path(rig_dir) / str(layer["src"])
        if not path.is_file():
            continue
        vis = _visible(path)
        x0, y0, x1, y1 = (int(v) for v in layer["box"])
        h = min(vis.shape[0], union_rig.shape[0] - y0)
        w = min(vis.shape[1], union_rig.shape[1] - x0)
        if h <= 0 or w <= 0:
            continue
        # 子层 PNG 是裁到 bbox 的，按 box 贴回整幅画布再比
        union_rig[y0:y0 + h, x0:x0 + w] |= vis[:h, :w]
    diff = int(np.logical_xor(union_src, union_rig).sum())
    return {
        "source_pixels": int(union_src.sum()),
        "rig_pixels": int(union_rig.sum()),
        "xor_pixels": diff,
        "identical": diff == 0,
    }


def _param_values(rig: Dict[str, object], motion: str, t: float,
                  amp: float = 1.0) -> Dict[str, float]:
    """按动作组合求参数值（与播放器同一套公式，含范围夹取）。"""
    preset = (rig.get("motion_presets") or {}).get(motion) or {}
    parts = preset.get("parts") or []
    table = rig.get("param_table") or {}
    raw: Dict[str, float] = {}
    for part in parts:
        for param, curve in ((rig.get("motions") or {}).get(part) or {}).items():
            period = float(curve.get("period") or 1.0)
            phase = 2.0 * math.pi * (t / period + float(curve.get("phase") or 0.0))
            raw[param] = raw.get(param, 0.0) + float(curve.get("amp") or 0.0) * amp * math.sin(phase)
    out: Dict[str, float] = {}
    for param, value in raw.items():
        spec = table.get(param) or {}
        lo = float(spec.get("min", -1e9))
        hi = float(spec.get("max", 1e9))
        out[param] = min(max(value, lo), hi)
    return out


def _channels(rig: Dict[str, object], motion: str, t: float,
              amp: float = 1.0) -> Dict[str, Dict[str, float]]:
    """参数 -> 骨骼通道（``rot`` 度 / ``tx``/``ty`` 像素）。"""
    values = _param_values(rig, motion, t, amp)
    out: Dict[str, Dict[str, float]] = {}
    for param, targets in (rig.get("param_map") or {}).items():
        value = values.get(param)
        if value is None:
            continue
        for target in targets:
            bone = str(target["bone"])
            channel = str(target["channel"])
            acc = out.setdefault(bone, {"rot": 0.0, "tx": 0.0, "ty": 0.0})
            acc[channel] += value * float(target.get("scale", 1.0))
    return out


def _mul(m: Sequence[float], n: Sequence[float]) -> List[float]:
    return [
        m[0] * n[0] + m[2] * n[1],
        m[1] * n[0] + m[3] * n[1],
        m[0] * n[2] + m[2] * n[3],
        m[1] * n[2] + m[3] * n[3],
        m[0] * n[4] + m[2] * n[5] + m[4],
        m[1] * n[4] + m[3] * n[5] + m[5],
    ]


def _apply(m: Sequence[float], x: float, y: float) -> Tuple[float, float]:
    return (m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5])


def _bone_matrices(rig: Dict[str, object],
                   channels: Dict[str, Dict[str, float]]) -> Dict[str, List[float]]:
    """正向运动学 + 根级 rotation 的解析场（与 ``player.js`` 一一对应）。"""
    mats: Dict[str, List[float]] = {}
    for bone in rig["bones"]:
        ch = channels.get(bone["name"]) or {"rot": 0.0, "tx": 0.0, "ty": 0.0}
        px, py = bone.get("rotation_center") or bone["pivot"]
        rad = math.radians(float(ch.get("rot") or 0.0))
        if rad:
            c, s = math.cos(rad), math.sin(rad)
            local = [c, s, -s, c,
                     px - c * px + s * py + float(ch.get("tx") or 0.0),
                     py - s * px - c * py + float(ch.get("ty") or 0.0)]
        else:
            local = [1.0, 0.0, 0.0, 1.0,
                     float(ch.get("tx") or 0.0), float(ch.get("ty") or 0.0)]
        parent = bone.get("parent")
        # 解析场：根级 rotation 的骨骼 world = 身体锚点(父链) ∘ 自身绕枢轴旋转。
        # ArmRotation/LegRotation 不继承 BodySway，但肩/胯必须跟着躯干走 ——
        # 这一步就是"肩/胯跟随"的解析保证。
        mats[bone["name"]] = _mul(mats[parent], local) if parent in mats else local
    return mats


def _layer_points(layer: Dict[str, object],
                  mats: Dict[str, List[float]]) -> np.ndarray:
    """形变网格格点的当前世界坐标（LBS，与播放器同一套权重）。"""
    box = layer["box"]
    cols, rows = int(layer["cols"]), int(layer["rows"])
    x0, y0, x1, y1 = (float(v) for v in box)
    names = layer["bones"]
    weights = np.asarray(layer["weights"], dtype=float)
    verts = layer.get("vertices") if layer.get("custom_grid") else None
    if verts is not None and len(verts) != (cols + 1) * (rows + 1):
        verts = None
    pts = np.zeros(((cols + 1) * (rows + 1), 2), dtype=float)
    vi = 0
    for j in range(rows + 1):
        ry = y0 + (y1 - y0) * (j / rows)
        for i in range(cols + 1):
            rx = x0 + (x1 - x0) * (i / cols)
            if verts is not None:
                # 自定义网格（袖子等）：顶点位置就是 rest 坐标，与播放器一致
                rx, ry = float(verts[vi][0]), float(verts[vi][1])
            x = y = 0.0
            for k, bone in enumerate(names):
                wk = float(weights[vi, k]) if vi < weights.shape[0] else 0.0
                if wk <= 0.0:
                    continue
                m = mats.get(bone)
                if m is None:
                    continue
                x += wk * (m[0] * rx + m[2] * ry + m[4])
                y += wk * (m[1] * rx + m[3] * ry + m[5])
            pts[vi] = (x, y)
            vi += 1
    return pts


def _pixel_displacement(layer: Dict[str, object], rest: np.ndarray, posed: np.ndarray,
                        ys: np.ndarray, xs: np.ndarray) -> np.ndarray:
    """像素处的位移：按所在格子的三角形做重心插值（与播放器的三角形划分一致）。"""
    cols, rows = int(layer["cols"]), int(layer["rows"])
    verts = layer.get("vertices") if layer.get("custom_grid") else None
    if verts is not None and len(verts) == (cols + 1) * (rows + 1):
        # 自定义网格（袖子）：顶点不在规则矩形上，不能在 bbox 里按比例求 (u,v)。
        # 直接在 rest 顶点坐标里逐个三角形定位像素，再按重心坐标插值位移。
        rest_v = np.asarray(rest, dtype=float)
        disp_v = np.asarray(posed, dtype=float) - rest_v
        out = np.zeros((len(xs), 2), dtype=float)
        done = np.zeros(len(xs), dtype=bool)
        px = np.asarray(xs, dtype=float)
        py = np.asarray(ys, dtype=float)
        for j in range(rows):
            for i in range(cols):
                i0 = j * (cols + 1) + i
                i1 = i0 + 1
                i2 = i0 + cols + 2
                i3 = i0 + cols + 1
                for a, b, c in ((i0, i1, i2), (i0, i2, i3)):
                    todo = ~done
                    if not todo.any():
                        continue
                    pa, pb, pc = rest_v[a], rest_v[b], rest_v[c]
                    den = ((pb[0] - pa[0]) * (pc[1] - pa[1])
                           - (pc[0] - pa[0]) * (pb[1] - pa[1]))
                    if abs(den) < 1e-9:
                        continue
                    qx = px[todo] - pa[0]
                    qy = py[todo] - pa[1]
                    l1 = ((qx * (pc[1] - pa[1]) - qy * (pc[0] - pa[0])) / den)
                    l2 = (((pb[0] - pa[0]) * qy - (pb[1] - pa[1]) * qx) / den)
                    l0 = 1.0 - l1 - l2
                    inside = (l0 >= -1e-6) & (l1 >= -1e-6) & (l2 >= -1e-6)
                    if inside.any():
                        idx = np.nonzero(todo)[0][inside]
                        out[idx] = (l0[inside, None] * disp_v[a]
                                    + l1[inside, None] * disp_v[b]
                                    + l2[inside, None] * disp_v[c])
                        done[idx] = True
        if not done.all() and done.any():
            # 少数落在网格外的抗锯齿边像素：取最近三角形顶点的位移
            from scipy.spatial import cKDTree
            tree = cKDTree(rest_v)
            _d, nn = tree.query(np.stack([px[~done], py[~done]], axis=1))
            out[~done] = disp_v[nn]
        return out
    box = layer["box"]
    x0, y0, x1, y1 = (float(v) for v in box)
    width = max(1e-6, x1 - x0)
    height = max(1e-6, y1 - y0)
    fu_all = np.clip((xs - x0) / width * cols, 0, cols - 1e-6)
    fv_all = np.clip((ys - y0) / height * rows, 0, rows - 1e-6)
    ci = np.floor(fu_all).astype(int)
    cj = np.floor(fv_all).astype(int)
    u = fu_all - ci
    v = fv_all - cj
    i0 = cj * (cols + 1) + ci
    i1 = i0 + 1
    i2 = i0 + cols + 2
    i3 = i0 + cols + 1
    # 三角形 1: (i0,i1,i2) 覆盖 u>=v；三角形 2: (i0,i2,i3) 覆盖 u<v
    # 三角形 2 的重心坐标是 λ(i0)=1-v、λ(i2)=u、λ(i3)=v-u —— 早先把 i2/i3 的权重
    # 写反了，`u<v` 的那半格子会把位移摊到对角点，旋转一大就凭空多出几 px 的缝
    # （75° 抬臂时肘部实测 8px 全是这个假读数，与蒙皮无关）。
    upper = u >= v
    w0 = np.where(upper, 1.0 - u, 1.0 - v)
    w1 = np.where(upper, u - v, 0.0)
    w2 = np.where(upper, v, u)
    w3 = np.where(upper, 0.0, v - u)
    out = np.zeros((len(xs), 2), dtype=float)
    for idx, w in ((i0, w0), (i1, w1), (i2, w2), (i3, w3)):
        sel = w > 0
        if not sel.any():
            continue
        out[sel] += w[sel, None] * (posed[idx[sel]] - rest[idx[sel]])
    return out


def _coverage(layer: Dict[str, object], pts: np.ndarray,
              shape: Tuple[int, int], expand: float = 0.6) -> np.ndarray:
    """把形变后的三角形栅格化成覆盖掩码（三角形沿质心外扩 ``expand`` 像素）。

    外扩与播放器 ``SEAM`` 一致：相邻三角形共享边在整数栅格化时会漏 1px，
    但那不是"裂开"，是栅格化误差，必须用同一口径抵消。
    """
    import cv2

    cols, rows = int(layer["cols"]), int(layer["rows"])
    mask = np.zeros(shape, dtype=np.uint8)
    for j in range(rows):
        for i in range(cols):
            i0 = j * (cols + 1) + i
            tri = ((i0, i0 + 1, i0 + cols + 2), (i0, i0 + cols + 2, i0 + cols + 1))
            for a, b, c in tri:
                p = np.array([pts[a], pts[b], pts[c]], dtype=np.float64)
                cen = p.mean(axis=0)
                vec = p - cen
                norm = np.linalg.norm(vec, axis=1)
                norm[norm < 1e-9] = 1.0
                p = cen + vec * ((norm + expand) / norm)[:, None]
                cv2.fillConvexPoly(mask, np.round(p).astype(np.int32), 1)
    return mask.astype(bool)


#: 接缝检查表：(关节名, 区域阈值名, 父骨骼, 子骨骼)。
SEAMS: List[Tuple[str, str, str, str]] = [
    ("neck", "head", "neck", "head"),
    ("chest", "torso", "spine", "chest"),
    ("waist", "torso", "root", "spine"),
    ("shoulder_L", "shoulder", "chest", "arm_upper_L"),
    ("shoulder_R", "shoulder", "chest", "arm_upper_R"),
    ("elbow_L", "elbow", "arm_upper_L", "arm_forearm_L"),
    ("elbow_R", "elbow", "arm_upper_R", "arm_forearm_R"),
    ("hip_L", "hip", "root", "thigh_L"),
    ("hip_R", "hip", "root", "thigh_R"),
    ("knee_L", "knee", "thigh_L", "shin_L"),
    ("knee_R", "knee", "thigh_R", "shin_R"),
]


def _erode(mask: np.ndarray) -> np.ndarray:
    """3×3 腐蚀 1px：把轮廓边缘的像素剔掉（判定"身上开洞"时的口径）。"""
    import cv2

    return cv2.erode(mask.astype(np.uint8),
                     cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))).astype(bool)


def _dilate1(mask: np.ndarray) -> np.ndarray:
    """3×3 膨胀 1px：把 1px 宽的抗锯齿缝补掉（判定洞时的容差口径）。"""
    import cv2

    return cv2.dilate(mask.astype(np.uint8),
                      cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))).astype(bool)


def _interior_holes(cov: np.ndarray) -> np.ndarray:
    """被覆盖区围住、且不与画布边缘连通的透明区（= 新开的口子）。"""
    import cv2

    free = (~cov).astype(np.uint8)
    num, labels = cv2.connectedComponents(free, connectivity=8)
    if num <= 1:
        return np.zeros(cov.shape, dtype=bool)
    border = set(np.unique(np.concatenate(
        [labels[0, :], labels[-1, :], labels[:, 0], labels[:, -1]])).tolist())
    holes = np.zeros(cov.shape, dtype=bool)
    for label in range(1, num):
        if label in border:
            continue
        holes |= labels == label
    return holes


def limb_response(rig: Dict[str, object]) -> Dict[str, object]:
    """单参数探针 -> 各肢体关节位移矩阵（证明左右没有串、头真的会转）。

    做法：只给一根骨骼一个旋转，量所有末端关节（model 坐标）的位移。同侧应该
    明显动、对侧应该几乎不动；对角线占比就是"左右是否绑反"的直接证据。
    """
    identity = {b["name"]: [1.0, 0.0, 0.0, 1.0, 0.0, 0.0] for b in rig["bones"]}
    probes = {
        "head_turn": ("head", 15.0),
        "arm_L_raise": ("arm_upper_L", 20.0),
        "arm_R_raise": ("arm_upper_R", 20.0),
        "leg_L_step": ("thigh_L", 15.0),
        "leg_R_step": ("thigh_R", 15.0),
    }
    targets = ["head", "arm_forearm_L", "arm_forearm_R", "shin_L", "shin_R"]
    rest = _bone_points(rig, identity)
    # 头骨骼自己的枢轴在旋转中不动，得量一个偏离枢轴的点（头顶）才看得出转头
    head_pivot = next((b["pivot"] for b in rig["bones"] if b["name"] == "head"), [0, 0])
    crown = (float(head_pivot[0]), float(head_pivot[1]) - 80.0)

    def _probe_point(mats: Dict[str, Sequence[float]]) -> Tuple[float, float]:
        m = mats["head"]
        return (m[0] * crown[0] + m[2] * crown[1] + m[4],
                m[1] * crown[0] + m[3] * crown[1] + m[5])

    rest["head_top"] = _probe_point(identity)
    matrix: Dict[str, Dict[str, float]] = {}
    for probe, (bone, degrees) in probes.items():
        channels = {bone: {"rot": degrees, "tx": 0.0, "ty": 0.0}}
        mats = _bone_matrices(rig, channels)
        posed = _bone_points(rig, mats)
        posed["head_top"] = _probe_point(mats)
        matrix[probe] = {
            target: round(float(np.hypot(posed[target][0] - rest[target][0],
                                         posed[target][1] - rest[target][1])), 2)
            for target in targets + ["head_top"]
        }
    # 左右串扰：对侧位移 / 同侧位移
    ratios = []
    for probe, same, other in (("arm_L_raise", "arm_forearm_L", "arm_forearm_R"),
                               ("arm_R_raise", "arm_forearm_R", "arm_forearm_L"),
                               ("leg_L_step", "shin_L", "shin_R"),
                               ("leg_R_step", "shin_R", "shin_L")):
        own = matrix[probe][same]
        cross = matrix[probe][other]
        ratios.append(cross / own if own > 1e-6 else 0.0)
    return {
        "matrix_px": matrix,
        "cross_side_ratio_max": round(max(ratios), 4) if ratios else None,
        "head_turn_px": matrix["head_turn"]["head_top"],
        "arm_L_px": matrix["arm_L_raise"]["arm_forearm_L"],
        "arm_R_px": matrix["arm_R_raise"]["arm_forearm_R"],
        "leg_L_px": matrix["leg_L_step"]["shin_L"],
        "leg_R_px": matrix["leg_R_step"]["shin_R"],
        "note": "探针=单骨骼旋转 15°/20°，单位像素位移；cross_side_ratio_max 是左右串扰上限",
    }


def _bone_points(rig: Dict[str, object], mats: Dict[str, Sequence[float]]
                 ) -> Dict[str, Tuple[float, float]]:
    out = {}
    for bone in rig["bones"]:
        m = mats[bone["name"]]
        px, py = bone.get("rotation_center") or bone["pivot"]
        out[bone["name"]] = (m[0] * px + m[2] * py + m[4], m[1] * px + m[3] * py + m[5])
    return out


class SeamRuler:
    """关节接缝尺子：相邻骨骼层的接触像素对 + 姿态下的法向开口。

    抽成独立对象是因为它不止服务 ``evaluate_deformation``：单姿态探针（抬臂
    0/45/75°）必须用**同一把尺子**量，否则"峰值肩缝 14.61px → 0.9px"这种前后
    对比会因为换了量法而不可比。``evaluate_deformation`` 与
    ``tools/probe_arm_pose.py`` 都走这一份实现。
    """

    def __init__(self, rig: Dict[str, object], canvas: Tuple[int, int],
                 rig_dir: Path, max_pairs: int = 4000, seed: int = 7) -> None:
        import cv2

        self.shape = (int(canvas[1]), int(canvas[0]))
        self.rig = rig
        self.layers = rig["layers"]
        identity = {b["name"]: [1.0, 0.0, 0.0, 1.0, 0.0, 0.0] for b in rig["bones"]}
        self.rest_pts = [_layer_points(layer, identity) for layer in self.layers]

        # ---- 骨骼 -> 层掩码（接缝配对用）
        bone_mask: Dict[str, np.ndarray] = {}
        for layer in self.layers:
            src = Path(str(layer["src"]))
            path = Path(rig_dir) / src
            arr = np.array(Image.open(path).convert("RGBA"))
            x0, y0 = int(layer["box"][0]), int(layer["box"][1])
            full = np.zeros(self.shape, dtype=bool)
            h = min(arr.shape[0], self.shape[0] - y0)
            w = min(arr.shape[1], self.shape[1] - x0)
            if h > 0 and w > 0:
                full[y0:y0 + h, x0:x0 + w] = arr[:h, :w, 3] > 0
            bone = str(layer["assigned_bone"])
            bone_mask[bone] = bone_mask.get(bone, np.zeros(self.shape, dtype=bool)) | full

        rng = np.random.default_rng(seed)
        kernel = np.ones((3, 3), dtype=bool)
        self.seams: List[Dict[str, object]] = []
        for name, region, parent_bone, child_bone in SEAMS:
            child = bone_mask.get(child_bone)
            parent = bone_mask.get(parent_bone)
            if child is None or parent is None:
                self.seams.append({"joint": name, "region": region, "status": "absent"})
                continue
            contact = cv2.dilate(child.astype(np.uint8), kernel.astype(np.uint8)).astype(bool) & parent
            ys, xs = np.nonzero(contact)
            pairs: List[Tuple[int, int, int, int]] = []
            for y, x in zip(ys.tolist(), xs.tolist()):
                for dy, dx in ((0, 1), (0, -1), (1, 0), (-1, 0)):
                    yy, xx = y + dy, x + dx
                    if 0 <= yy < self.shape[0] and 0 <= xx < self.shape[1] and child[yy, xx]:
                        pairs.append((yy, xx, y, x))
                        break
            if len(pairs) > max_pairs:
                pick = rng.choice(len(pairs), max_pairs, replace=False)
                pairs = [pairs[i] for i in pick]
            self.seams.append({"joint": name, "region": region, "status": "ok",
                               "pairs": pairs, "pair_count": len(pairs),
                               "parent_bone": parent_bone, "child_bone": child_bone})

        # 每个接缝像素属于哪一层（决定用哪张网格插值位移）。
        # 关键：**按骨骼分别取层**，不能取"最上层"——手臂画在衬衫上面时，衬衫
        # 那一侧像素的最上层是手臂层，两侧都用同一条手臂网格，缝宽恒等于 0，
        # 肩缝就成了假读数（实测改前 L 肩 0.00px、右肩 2.63px，只是取层不同）。
        pixel_layer = np.full(self.shape, -1, dtype=np.int32)
        bone_pixel_layer: Dict[str, np.ndarray] = {}
        # 同一骨骼可能有多层覆盖同一像素（例如从肢体层剥出来的碎片层，网格只有
        # 2×2，却盖在关节接触带上）。取层时**按面积从大到小**，先写者优先：
        # 否则碎片层的粗网格会给接缝位移插值出十几像素的假读数。
        areas = []
        for layer in self.layers:
            box = layer["box"]
            areas.append((float(box[2] - box[0]) * float(box[3] - box[1])))
        order = sorted(range(len(self.layers)), key=lambda idx: -areas[idx])
        for idx in order:
            layer = self.layers[idx]
            src = Path(str(layer["src"]))
            path = Path(rig_dir) / src
            arr = np.array(Image.open(path).convert("RGBA"))
            x0, y0 = int(layer["box"][0]), int(layer["box"][1])
            h = min(arr.shape[0], self.shape[0] - y0)
            w = min(arr.shape[1], self.shape[1] - x0)
            if h <= 0 or w <= 0:
                continue
            mask = arr[:h, :w, 3] > 0
            sub = pixel_layer[y0:y0 + h, x0:x0 + w]
            sub[mask & (sub < 0)] = idx
            bone = str(layer["assigned_bone"])
            per_bone = bone_pixel_layer.setdefault(bone, np.full(self.shape, -1, np.int32))
            sub_bone = per_bone[y0:y0 + h, x0:x0 + w]
            sub_bone[mask & (sub_bone < 0)] = idx
        # 接缝像素按（子层, 父层）分组：同组一次向量化算完，避免逐像素调 numpy
        self.pixel_layer = pixel_layer
        self.bone_pixel_layer = bone_pixel_layer
        for seam in self.seams:
            if seam.get("status") != "ok":
                continue
            child_map = bone_pixel_layer.get(str(seam.get("child_bone")), None)
            parent_map = bone_pixel_layer.get(str(seam.get("parent_bone")), None)
            groups: Dict[Tuple[int, int], List[Tuple[int, int, int, int]]] = {}
            for (cy, cx, py, px) in seam["pairs"]:
                li_c = int(pixel_layer[cy, cx])
                li_p = int(pixel_layer[py, px])
                if child_map is not None:
                    cand = int(child_map[cy, cx])
                    if cand >= 0:
                        li_c = cand
                if parent_map is not None:
                    cand = int(parent_map[py, px])
                    if cand >= 0:
                        li_p = cand
                if li_c < 0 or li_p < 0:
                    continue
                groups.setdefault((li_c, li_p), []).append((cy, cx, py, px))
            seam["groups"] = groups

    def gaps(self, mats: Dict[str, Sequence[float]],
             posed: Optional[List[np.ndarray]] = None) -> Dict[str, float]:
        """给定骨骼矩阵，返回每个关节的**法向**接缝开口最大值（像素）。

        只取法向分量：两块部件沿接缝切向滑动是正常的（大小腿转 3° 时，膝线
        两侧本来就会横移几像素），那不是裂缝；真正会让画面破洞的是法向张开。
        """
        if posed is None:
            posed = [_layer_points(layer, mats) for layer in self.layers]
        result: Dict[str, float] = {}
        for seam in self.seams:
            if seam.get("status") != "ok":
                continue
            worst = 0.0
            for (li_c, li_p), pairs in (seam.get("groups") or {}).items():
                arr = np.asarray(pairs, dtype=np.int64)
                cy, cx, py, px = arr[:, 0], arr[:, 1], arr[:, 2], arr[:, 3]
                dc = _pixel_displacement(self.layers[li_c], self.rest_pts[li_c], posed[li_c], cy, cx)
                dp = _pixel_displacement(self.layers[li_p], self.rest_pts[li_p], posed[li_p], py, px)
                nx = (cx - px).astype(float)
                ny = (cy - py).astype(float)
                norm = np.hypot(nx, ny)
                norm[norm < 1e-9] = 1.0
                nx, ny = nx / norm, ny / norm
                rel = (dc - dp)
                opening = rel[:, 0] * nx + rel[:, 1] * ny
                worst = max(worst, float(opening.max()))
            result[seam["joint"]] = worst
        return result


def evaluate_deformation(
    rig: Dict[str, object],
    canvas: Tuple[int, int],
    rig_dir: Path,
    foreground: Optional[np.ndarray] = None,
    motion: str = "idle",
    frames: int = 24,
    raster_frames: int = 6,
    seed: int = 7,
) -> Dict[str, object]:
    """全人物变形覆盖与关节稳定性验收（Python 侧直接算，不依赖浏览器）。

    量化项：

    * 三角形覆盖 / 未绑定像素：每个前景像素必须落在某个形变三角形内；
    * 权重：逐顶点行和、零权重顶点数、最小非零权重；
    * 关节（肩/肘/胯/膝/颈/腰）：接缝两侧相邻像素在姿态下的间距变化 = 裂缝；
      ``≥0`` 才算裂开，负值说明被压紧（不算裂缝）；
    * 新增透明：姿态覆盖掩码丢掉的前景像素；
    * 帧间抖动：接缝间距的二阶差分；
    * 跟随性：根级 rotation 骨骼的肩/胯点到身体锚点的距离变化（解析场是否生效）；
    * 逐骨骼运动量：证明整张人物都在动，而不是只有头/手。
    """
    import cv2  # noqa: F401  (coverage 内部使用)

    shape = (int(canvas[1]), int(canvas[0]))
    layers = rig["layers"]
    # 接缝尺子（接触像素对 + 法向开口）与单姿态探针共用一份实现
    ruler = SeamRuler(rig, canvas, rig_dir, seed=seed)
    rest_pts = ruler.rest_pts
    seams = ruler.seams
    rest_cov = np.zeros(shape, dtype=bool)
    for idx, layer in enumerate(layers):
        rest_cov |= _coverage(layer, rest_pts[idx], shape)

    # ---- 权重与绑定
    row_sums: List[float] = []
    zero_rows = 0
    min_positive = 1.0
    for layer in layers:
        w = np.asarray(layer["weights"], dtype=float)
        if w.size == 0:
            zero_rows += int(layer["vertex_count"])
            continue
        sums = w.sum(axis=1)
        row_sums.extend(sums.tolist())
        zero_rows += int((sums <= 1e-9).sum())
        positive = w[w > 0]
        if positive.size:
            min_positive = min(min_positive, float(positive.min()))
    fg = (np.asarray(foreground, dtype=bool) if foreground is not None
          else rest_cov.copy())
    unbound = int((fg & ~rest_cov).sum())

    # ---- 骨骼 -> 层掩码 / 接缝配对 / 接缝像素归属：全部在 SeamRuler 里 ----

    duration = float((rig.get("container") or {}).get("duration_s") or 12.0)
    fps = float((rig.get("container") or {}).get("fps") or 30)
    steps = max(2, int(round(duration * fps)))
    sample = np.linspace(0.0, duration, frames, endpoint=False)

    def pose_at(t: float):
        ch = _channels(rig, motion, t)
        mats = _bone_matrices(rig, ch)
        return mats, [_layer_points(layer, mats) for layer in layers]

    def seam_gaps(mats, posed) -> Dict[str, float]:
        """每个关节在给定姿态下**法向**接缝开口的最大值（像素），见 SeamRuler。"""
        return ruler.gaps(mats, posed)

    gaps: Dict[str, List[float]] = {s["joint"]: [] for s in seams}
    new_transparent = 0
    lost_edge_pixels = 0
    interior_rest = _erode(_erode(fg))
    follow: Dict[str, float] = {}
    motion_amount: Dict[str, float] = {}
    layer_motion: Dict[str, float] = {}
    rest_pivots = {b["name"]: tuple(b["pivot"]) for b in rig["bones"]}
    for fi, t in enumerate(sample):
        mats, posed = pose_at(float(t))
        for joint, gap in seam_gaps(mats, posed).items():
            gaps[joint].append(gap)
        # 新增透明（只在前几帧做栅格化，代价较高）
        if fi < raster_frames:
            cov = np.zeros(shape, dtype=bool)
            for idx, layer in enumerate(layers):
                cov |= _coverage(layer, posed[idx], shape)
            # 新增透明 = **被覆盖区围住**、且落在身上（腐蚀掉 2px 轮廓边）的透明
            # 像素。只数"洞"，不数"零件滑走后腾空的旧位置"：后者是运动本身
            # （脚摆出去，原地当然是空的），把它算成洞会把任何摆动都判失败
            # ——实测 AI 素材上会虚报 1596px。膨胀 1px 去掉整数栅格化的 1px 缝。
            holes = _interior_holes(_dilate1(cov)) & interior_rest
            new_transparent = max(new_transparent, int(holes.sum()))
            lost_edge_pixels = max(lost_edge_pixels, int((rest_cov & ~cov).sum()))
        # 跟随性：肩/胯到身体锚点的距离变化
        for child_bone, anchor in (("arm_upper_L", "chest"), ("arm_upper_R", "chest"),
                                   ("thigh_L", "root"), ("thigh_R", "root")):
            if child_bone not in rest_pivots or anchor not in rest_pivots:
                continue
            m_child = mats.get(child_bone)
            m_anchor = mats.get(anchor)
            if m_child is None or m_anchor is None:
                continue
            c = _apply(m_child, *rest_pivots[child_bone])
            a = _apply(m_anchor, *rest_pivots[anchor])
            rest_dist = math.hypot(rest_pivots[child_bone][0] - rest_pivots[anchor][0],
                                   rest_pivots[child_bone][1] - rest_pivots[anchor][1])
            err = abs(math.hypot(c[0] - a[0], c[1] - a[1]) - rest_dist)
            follow[child_bone] = max(follow.get(child_bone, 0.0), err)
        # 逐骨骼 / 逐层运动量（所有层位移的最大值）
        for idx, layer in enumerate(layers):
            delta = (np.linalg.norm(posed[idx] - rest_pts[idx], axis=1).max()
                     if len(posed[idx]) else 0.0)
            bone = str(layer["assigned_bone"])
            motion_amount[bone] = max(motion_amount.get(bone, 0.0), float(delta))
            layer_motion[str(layer["name"])] = max(
                layer_motion.get(str(layer["name"]), 0.0), float(delta))

    # 帧间抖动按容器帧率逐帧量：24 个 0.5s 采样点做二阶差分，量到的是 0.5s 的
    # 加速度（实测 4.6px 的假数字），不是抖动。这里按 30fps 把整段 12s 走一遍。
    jitter_series: Dict[str, List[float]] = {s["joint"]: [] for s in seams}
    for frame in range(steps):
        mats, posed = pose_at(frame / fps)
        for joint, gap in seam_gaps(mats, posed).items():
            jitter_series[joint].append(gap)

    thresholds = (rig.get("design_spec") or {}).get("thresholds_px") or {}
    seam_report: List[Dict[str, object]] = []
    max_crack = 0.0
    max_jitter = 0.0
    for seam in seams:
        if seam.get("status") != "ok":
            seam_report.append({"joint": seam["joint"], "status": "absent"})
            continue
        series = gaps[seam["joint"]]
        crack = max([0.0] + series) if series else 0.0
        frame_series = jitter_series[seam["joint"]]
        jitter = 0.0
        for k in range(1, len(frame_series) - 1):
            jitter = max(jitter,
                         abs(frame_series[k + 1] - 2 * frame_series[k] + frame_series[k - 1]))
        limit = float(thresholds.get(seam["region"], 1.5))
        seam_report.append({
            "joint": seam["joint"],
            "region": seam["region"],
            "pairs": seam["pair_count"],
            "crack_px": round(crack, 3),
            "jitter_px": round(jitter, 3),
            "threshold_px": limit,
            "passed": crack <= limit and jitter <= float(
                (rig.get("design_spec") or {}).get("jitter_px", 0.35)),
        })
        max_crack = max(max_crack, crack)
        max_jitter = max(max_jitter, jitter)

    fg_px = int(fg.sum())
    ratio_limit = float((rig.get("design_spec") or {}).get("new_transparent_ratio", 0.0002))
    new_ratio = new_transparent / max(1, fg_px)
    moving = {k: round(v, 3) for k, v in sorted(motion_amount.items())}
    # 静止判定按**图层**：整张人物都要动。骨骼里 root 只做基准不带参数，不算静止项。
    static = sorted([name for name, v in layer_motion.items() if v < 0.05])
    max_threshold = max([float(v) for v in thresholds.values()] or [2.0])
    seams_ok = all(bool(item.get("passed")) for item in seam_report
                   if item.get("status") != "absent")
    # 左右绑定一致性：层名带的侧别必须等于其骨骼名的侧别
    side_mismatch = [item for item in (rig.get("bindings_detail") or [])
                     if item.get("name_side") and item.get("bone_side")
                     and item["name_side"] != item["bone_side"]]
    response = limb_response(rig)
    side_ok = not side_mismatch and (response.get("cross_side_ratio_max") or 0.0) <= 0.2
    passed = (
        unbound == 0
        and zero_rows == 0
        and abs(min(row_sums) - 1.0) < 1e-6 and abs(max(row_sums) - 1.0) < 1e-6
        and new_ratio <= ratio_limit
        and seams_ok and max_crack <= max_threshold
        and max_jitter <= float((rig.get("design_spec") or {}).get("jitter_px", 0.35))
        and not static
        and all(v <= 1.0 for v in follow.values())
        and side_ok
    )
    return {
        "side_evidence": {
            "mismatched_layers": side_mismatch,
            "response": response,
            "passed": side_ok,
        },
        "motion": motion,
        "frames": len(sample),
        "container": {"duration_s": duration, "fps": fps, "steps": steps},
        "foreground_pixels": fg_px,
        "triangles": int(sum(int(l["cols"]) * int(l["rows"]) * 2 for l in layers)),
        "coverage": {
            "covered_pixels": int((fg & rest_cov).sum()),
            "unbound_pixels": unbound,
            "coverage_rate": round(float((fg & rest_cov).sum()) / max(1, fg_px), 6),
        },
        "weights": {
            "vertices": len(row_sums),
            "row_sum_min": round(min(row_sums), 6) if row_sums else None,
            "row_sum_max": round(max(row_sums), 6) if row_sums else None,
            "zero_weight_vertices": zero_rows,
            "min_positive_weight": round(min_positive, 6),
        },
        "seams": seam_report,
        "max_crack_px": round(max_crack, 3),
        "max_jitter_px": round(max_jitter, 3),
        "new_transparent_pixels": new_transparent,
        "new_transparent_ratio": round(new_ratio, 6),
        "edge_lost_pixels": lost_edge_pixels,
        "shoulder_hip_follow_px": {k: round(v, 3) for k, v in follow.items()},
        "motion_per_bone_px": moving,
        "static_layers": static,
        "passed": bool(passed),
    }


def load_layers(layers_dir: Path, manifest_path: Optional[Path] = None) -> Tuple[
        List[Dict[str, object]], Tuple[int, int]]:
    """从 manifest 读出层列表（``file``/``id``/``canvas`` 两种写法都兼容）。"""
    path = manifest_path or (layers_dir / "layer_manifest.json")
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    canvas_raw = data.get("canvas")
    if isinstance(canvas_raw, dict):
        canvas = (int(canvas_raw.get("width")), int(canvas_raw.get("height")))
    elif isinstance(canvas_raw, (list, tuple)) and len(canvas_raw) == 2:
        canvas = (int(canvas_raw[0]), int(canvas_raw[1]))
    else:
        canvas = CANVAS
    layers: List[Dict[str, object]] = []
    for entry in data.get("layers") or []:
        file_name = entry.get("file") or entry.get("path")
        if not file_name:
            continue
        layer_path = Path(str(file_name))
        if not layer_path.is_absolute():
            layer_path = layers_dir / layer_path.name
        item = {
            "name": entry.get("id") or entry.get("part_name") or entry.get("name"),
            "path": str(layer_path),
            "z": entry.get("z"),
        }
        if entry.get("role"):
            item["role"] = entry["role"]
        if entry.get("sleeve_geometry"):
            item["sleeve_geometry"] = entry["sleeve_geometry"]
        layers.append(item)
    layers.sort(key=lambda item: (item.get("z") is None, item.get("z") or 0))
    return layers, canvas


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--layers", required=True, help="分层输出目录（含图层 PNG + layer_manifest.json）")
    ap.add_argument("--manifest", default=None)
    ap.add_argument("--out", required=True, help="rig 输出目录")
    ap.add_argument("--prefix", default="source")
    ap.add_argument("--image", default=None,
                    help="原透明图（算前景与新增透明；默认取 --layers 同级的 transparent.png）")
    ap.add_argument("--motion", default="idle", help="验收用的动作组合")
    args = ap.parse_args()

    layers_dir = Path(args.layers)
    layers, canvas = load_layers(
        layers_dir, Path(args.manifest) if args.manifest else None)
    rig = build_rig(layers, canvas, Path(args.out), args.prefix)
    check = split_identity_error(layers, canvas, rig, Path(args.out))
    image_path = Path(args.image) if args.image else layers_dir.parent / "transparent.png"
    foreground = None
    if image_path.is_file():
        foreground = np.array(
            Image.open(image_path).convert("RGBA"))[:, :, 3] > 0
    deform = evaluate_deformation(rig, canvas, Path(args.out), foreground,
                                  motion=args.motion)
    print(json.dumps({
        "layers": len(rig["layers"]),
        "bones": len(rig["bones"]),
        "bindings": {layer["name"]: layer["assigned_bone"] for layer in rig["layers"]},
        "split_identity": check,
        "deformation": deform,
    }, ensure_ascii=False, indent=2))
    return 0 if check["identical"] and deform["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
