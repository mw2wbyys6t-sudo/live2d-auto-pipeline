#!/usr/bin/env python3
"""Physics configuration builder for Live2D Cubism 4 physics3.json.

Generates physics groups using a pendulum model with proper gravity,
resistance, mobility, and delay parameters for:
- Hair swing (front, back, side)
- Body bounce / sway
- Breathing
- Skirt / cloth
- Animal ears and tail (optional)
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from core.logger import get_logger
from live2d_builder.layer_naming import (
    ACCESSORY_KEYWORDS,
    HAIR_BACK_KEYWORDS,
    HAIR_KEYWORDS,
    SKIRT_HEM_KEYWORDS,
    SKIRT_KEYWORDS,
    matches_keywords,
)

# 摆长（内部无量纲值）到 Cubism 顶点 Radius/Y 的长度单位。官方 Haru 的发型
# 子顶点 Radius 是 8 这个量级，而我们的摆长在 0.15~1.2 之间。
_PENDULUM_UNIT = 10.0

#: 后发左右两束的层名写法（与 ``part_split.split_hair_strands`` 产出一致；
#: 中文别名给 PSD 手工命名的素材兜底）。
HAIR_SIDE_L_KEYWORDS = ("hair_back_left", "左后发")
HAIR_SIDE_R_KEYWORDS = ("hair_back_right", "右后发")
#: 前发左右两缕（与 ``part_split.split_hair_front_sides`` 的产出一致）。
HAIR_FRONT_SIDE_L_KEYWORDS = ("hair_front_left", "hair_bangs_left", "左前发")
HAIR_FRONT_SIDE_R_KEYWORDS = ("hair_front_right", "hair_bangs_right", "右前发")


def _as_percent(weight: float) -> float:
    """把权重统一到 Cubism 的 0-100 制（历史上这里混用过 0-1 与 0-100）。"""
    value = float(weight)
    return value * 100.0 if 0.0 < value <= 1.0 else value

log = get_logger("rigging.physics")


def geometry_spring_params(height_px: float) -> Tuple[float, float]:
    """Map a layer's pixel height to (stiffness, length_scale).

    Short hair (e.g. <100px) is stiff with a short pendulum; long hair
    (e.g. >400px) is soft with a long, flowing pendulum.

    stiffness_raw follows the design formula ``max(15, 90 - h/6)`` on a
    0..100 rigidity scale; it is normalised to the 0..1 pendulum domain the
    physics3.json schema expects. length grows proportionally with height,
    clamped to a sane 0.5x..2x range.
    """
    h = max(1.0, float(height_px))
    rigidity = max(15.0, 90.0 - h / 6.0)          # 15 (very long) .. 90 (short)
    stiffness = min(0.9, max(0.05, rigidity / 100.0))
    length_scale = max(0.5, min(2.0, h / 200.0))
    return stiffness, length_scale


#: 下装层名的识别关键词（与变形器共用同一张表，避免两处判定漂移）。
SKIRT_LAYER_KEYWORDS: Tuple[str, ...] = SKIRT_KEYWORDS


def is_skirt_layer(name: str) -> bool:
    """该层名是否属于下装（裙 / 裤）。"""
    return matches_keywords(name, SKIRT_LAYER_KEYWORDS)


def prune_physics_to_parameters(physics_data: Dict[str, Any],
                                declared) -> Dict[str, Any]:
    """丢掉引用了「模型里没声明的参数」的物理链。

    Cubism 对这种链是**静默丢弃**：文件合 schema、能加载、一致性全绿，参数却一动
    不动（官方内核实测：``drivers/live2d_runtime/moc3_physics_probe.py`` 直接报
    「physics 引用了模型里没有的参数」）。所以只能在产物侧保证自洽：
    输入或输出任一端未声明就砍掉该链，砍空了的整组也一并去掉。
    ``declared`` 为空（调用方没给参数表）时原样返回，不做臆测。
    """
    names = {str(p.get("Id")) for p in declared or [] if p.get("Id")}
    if not names or not physics_data:
        return physics_data
    kept_settings = []
    dropped = []
    for setting in physics_data.get("PhysicsSettings") or []:
        inputs = [i for i in setting.get("Input") or []
                  if i.get("Source", {}).get("Target") != "Parameter"
                  or i["Source"]["Id"] in names]
        outputs = [o for o in setting.get("Output") or []
                   if o.get("Destination", {}).get("Target") != "Parameter"
                   or o["Destination"]["Id"] in names]
        kept_inputs = {id(entry) for entry in inputs}
        kept_outputs = {id(entry) for entry in outputs}
        for entry in setting.get("Input") or []:
            if id(entry) not in kept_inputs:
                dropped.append(f"{setting.get('Id')}: 输入 "
                               f"{entry.get('Source', {}).get('Id')}")
        for entry in setting.get("Output") or []:
            if id(entry) not in kept_outputs:
                dropped.append(f"{setting.get('Id')}: 输出 "
                               f"{entry.get('Destination', {}).get('Id')}")
        has_input = any((i.get("Source") or {}).get("Target") == "Parameter"
                        for i in inputs)
        has_output = any((o.get("Destination") or {}).get("Target") == "Parameter"
                         for o in outputs)
        if has_input and has_output:
            setting["Input"] = inputs
            setting["Output"] = outputs
            kept_settings.append(setting)
        elif setting.get("Input") or setting.get("Output"):
            dropped.append(f"{setting.get('Id')}: 整组（输入或输出已被清空）")
    if not dropped:
        return physics_data
    physics_data["PhysicsSettings"] = kept_settings
    meta = physics_data.get("Meta") or {}
    meta["PhysicsSettingCount"] = len(kept_settings)
    meta["TotalInputCount"] = sum(len(s.get("Input") or [])
                                  for s in kept_settings)
    meta["TotalOutputCount"] = sum(len(s.get("Output") or [])
                                   for s in kept_settings)
    meta["VertexCount"] = sum(len(s.get("Vertices") or [])
                              for s in kept_settings)
    meta["PhysicsDictionary"] = [
        {"Id": s.get("Id"), "Name": s.get("Name") or ""}
        for s in kept_settings]
    log.warning(f"物理链引用了模型里未声明的参数，已剔除：{sorted(set(dropped))}")
    return physics_data


class PhysicsBuilder:
    """Build physics3.json settings for a Live2D model.

    Each physics group uses a second-order pendulum model. The pendulum
    chain is represented as a list of ``vertices`` with input/output
    mappings and normalisation parameters.
    """

    def __init__(self, fps: int = 60) -> None:
        self.fps = max(1, fps)
        self._groups: List[Dict[str, Any]] = []

    # ------------------------------------------------------------------
    # Group builders
    # ------------------------------------------------------------------

    def build_hair_physics(self, hair_layers: List[str]) -> Dict[str, Any]:
        """Build pendulum physics for hair layers.

        Creates separate physics groups for front hair (fast, short swing),
        back hair (slow, long swing), and side hair if present.
        """
        groups: List[Dict[str, Any]] = []

        # 前发整体链只在前发**还没被拆成左右两缕**时创建。
        # 拆开之后 ParamHairSwing 没有任何变形器消费（HairFrontSwing 把左/右
        # 前发让给了 HairFrontSwing_L/R），再留一条就是空转的链。
        side_names = (HAIR_FRONT_SIDE_L_KEYWORDS + HAIR_FRONT_SIDE_R_KEYWORDS
                      + HAIR_SIDE_L_KEYWORDS + HAIR_SIDE_R_KEYWORDS
                      + HAIR_BACK_KEYWORDS)
        has_generic_front = any(
            matches_keywords(n, HAIR_KEYWORDS)
            and not matches_keywords(n, side_names)
            for n in hair_layers
        )
        if has_generic_front:
            # Hair front — short pendulum, quick response
            groups.append(self._make_pendulum_group(
                group_id="HairFront",
                name="前发摇摆 (Hair Front Swing)",
                inputs=[
                    {"target": "Parameter", "id": "ParamAngleX", "weight": 10.0},
                    {"target": "Parameter", "id": "ParamBodyAngleX", "weight": 5.0},
                    # 歪头也必须驱动横摆：只吃 AngleX 时，头部一歪头发像
                    # 刚体一样跟着转过去，正是"发丝不跟手"的观感来源。
                    {"target": "Parameter", "id": "ParamAngleZ", "weight": 7.0},
                ],
                outputs=[
                    {"target": "Parameter", "id": "ParamHairSwing", "weight": 100, "scale": 1.0, "reflect": False},
                ],
                pendulums=[
                    {"length": 0.30, "damping": 0.85, "stiffness": 0.30, "mass": 1.0},
                    {"length": 0.50, "damping": 0.90, "stiffness": 0.20, "mass": 0.8},
                ],
                vertices=3,
                normalization_angle=90.0,
            ))

        # 前发左右两缕：各自一条短摆链。与整块前发共用 ParamHairSwing 时
        # 内核只保留一条输出，两缕的相位差被抹平（与后发左右束同一个坑）。
        for suffix, keywords, param_id in (
                ("L", HAIR_FRONT_SIDE_L_KEYWORDS, "ParamHairSwingFrontL"),
                ("R", HAIR_FRONT_SIDE_R_KEYWORDS, "ParamHairSwingFrontR")):
            if not any(matches_keywords(n, keywords) for n in hair_layers):
                continue
            groups.append(self._make_pendulum_group(
                group_id=f"HairFront{suffix}",
                name=f"前发{suffix}摆 (Hair Front {suffix})",
                inputs=[
                    {"target": "Parameter", "id": "ParamAngleX", "weight": 11.0},
                    {"target": "Parameter", "id": "ParamBodyAngleX", "weight": 6.0},
                    {"target": "Parameter", "id": "ParamAngleZ", "weight": 7.0},
                ],
                outputs=[
                    {"target": "Parameter", "id": param_id,
                     "weight": 100, "scale": 1.1, "reflect": False},
                ],
                pendulums=[
                    {"length": 0.28, "damping": 0.84, "stiffness": 0.34, "mass": 0.9},
                    {"length": 0.46, "damping": 0.90, "stiffness": 0.22, "mass": 0.7},
                ],
                vertices=3,
                normalization_angle=90.0,
            ))

        # Hair back — longer, slower swing
        if any(matches_keywords(n, HAIR_BACK_KEYWORDS) for n in hair_layers):
            groups.append(self._make_pendulum_group(
                group_id="HairBack",
                name="后发摇摆 (Hair Back Swing)",
                inputs=[
                    {"target": "Parameter", "id": "ParamAngleX", "weight": 8.0},
                    {"target": "Parameter", "id": "ParamBodyAngleX", "weight": 8.0},
                    {"target": "Parameter", "id": "ParamAngleZ", "weight": 6.0},
                ],
                # 后发写自己的参数：HairFront 已经占了 ParamHairSwing。
                # 两个组写同一参数时内核只保留一条，后发的慢摆会被整条丢掉
                # （实测旧产物里 HairFront / HairBack 的输出完全一样）。
                outputs=[
                    {"target": "Parameter", "id": "ParamHairSwingBack", "weight": 100, "scale": 1.5, "reflect": False},
                ],
                pendulums=[
                    {"length": 0.80, "damping": 0.92, "stiffness": 0.15, "mass": 1.2},
                    {"length": 1.00, "damping": 0.95, "stiffness": 0.10, "mass": 1.0},
                    {"length": 1.20, "damping": 0.97, "stiffness": 0.08, "mass": 0.8},
                ],
                vertices=4,
                normalization_angle=90.0,
            ))

        # 后发左右两束：各一条独立的摆链与参数。侧束比中束短、离头更近，
        # 摆起来比中束快一档；三条链共用 ParamHairSwingBack 时内核只保留一条
        # 输出，侧束与中束的相位差会被抹平（四束拆分就白拆了）。
        for suffix, keywords, param_id in (
                ("L", HAIR_SIDE_L_KEYWORDS, "ParamHairSwingSideL"),
                ("R", HAIR_SIDE_R_KEYWORDS, "ParamHairSwingSideR")):
            if not any(matches_keywords(n, keywords) for n in hair_layers):
                continue
            groups.append(self._make_pendulum_group(
                group_id=f"HairSide{suffix}",
                name=f"侧发摇摆 (Hair Side {suffix} Swing)",
                inputs=[
                    {"target": "Parameter", "id": "ParamAngleX", "weight": 9.0},
                    {"target": "Parameter", "id": "ParamBodyAngleX", "weight": 7.0},
                    {"target": "Parameter", "id": "ParamAngleZ", "weight": 6.0},
                ],
                outputs=[
                    {"target": "Parameter", "id": param_id,
                     "weight": 100, "scale": 1.3, "reflect": False},
                ],
                pendulums=[
                    {"length": 0.55, "damping": 0.88, "stiffness": 0.24, "mass": 1.0},
                    {"length": 0.75, "damping": 0.93, "stiffness": 0.14, "mass": 0.9},
                ],
                vertices=3,
                normalization_angle=90.0,
            ))

        # Pitch drives a separate vertical bend shared by the fringe pieces.
        # A small normalization range lowers the solver’s horizontal snap threshold
        # for gentle nods. Keep input weight high to preserve motion at full pitch.
        if has_generic_front or any(matches_keywords(n, HAIR_FRONT_SIDE_L_KEYWORDS +
                                                      HAIR_FRONT_SIDE_R_KEYWORDS) for n in hair_layers):
            groups.append(self._make_pendulum_group(
                group_id="HairPitch",
                name="前发纵向回摆 (Hair Pitch)",
                inputs=[{"target": "Parameter", "id": "ParamAngleY", "weight": 99.0}],
                outputs=[{"target": "Parameter", "id": "ParamHairPitch",
                          "weight": 100, "scale": 0.764, "reflect": False}],
                pendulums=[
                    {"length": 1.05, "damping": 0.91, "stiffness": 0.08, "mass": 1.0},
                ],
                vertices=2,
                normalization_angle=6.0,
            ))

        # The side locks have matching vertical inertia and separate lateral swings.
        for suffix, active, length, stiffness in (
            ("Back", any(matches_keywords(n, HAIR_BACK_KEYWORDS) and not
                         matches_keywords(n, HAIR_SIDE_L_KEYWORDS + HAIR_SIDE_R_KEYWORDS)
                         for n in hair_layers), 1.85, 0.10),
            ("Side", any(matches_keywords(n, HAIR_SIDE_L_KEYWORDS + HAIR_SIDE_R_KEYWORDS)
                         for n in hair_layers), 1.40, 0.09),
        ):
            if active:
                groups.append(self._make_pendulum_group(
                    group_id=f"HairPitch{suffix}", name=f"Hair Pitch {suffix}",
                    inputs=[{"target": "Parameter", "id": "ParamAngleY", "weight": 99.0}],
                    outputs=[{"target": "Parameter", "id": f"ParamHairPitch{suffix}",
                              "weight": 100, "scale": 0.70, "reflect": False}],
                    pendulums=[{"length": length, "damping": 0.91,
                                "stiffness": stiffness, "mass": 1.0}],
                    vertices=2, normalization_angle=6.0,
                ))

        self._groups.extend(groups)
        log.info(f"Built hair physics: {len(groups)} group(s)")
        return {"groups": groups}

    def build_body_physics(self) -> Dict[str, Any]:
        """Build body bounce and sway physics."""
        group = self._make_pendulum_group(
            group_id="BodyBounce",
            name="身体弹跳 (Body Bounce)",
            inputs=[
                {"target": "Parameter", "id": "ParamBodyAngleY", "weight": 10.0},
                {"target": "Parameter", "id": "ParamAngleY", "weight": 5.0},
            ],
            outputs=[
                # 只输出 ParamBodySway。曾经这里还输出 ParamBreath，而
                # Breathing 组又以 ParamBreath 为输入 —— 官方内核把这种
                # 参数环当循环依赖丢弃，实测那两条链 peak 恒为 0
                # （drivers/live2d_runtime/moc3_physics_probe.py）。
                {"target": "Parameter", "id": "ParamBodySway", "weight": 100, "scale": 1.0, "reflect": False},
            ],
            pendulums=[
                {"length": 0.20, "damping": 0.70, "stiffness": 0.50, "mass": 1.5},
            ],
            vertices=2,
            normalization_angle=10.0,
        )
        self._groups.append(group)
        log.info("Built body bounce physics")
        return group

    def build_breathing_physics(self) -> Dict[str, Any]:
        """Build breathing motion physics (slow sinusoidal)."""
        group = self._make_pendulum_group(
            group_id="Breathing",
            name="呼吸 (Breathing)",
            inputs=[
                {"target": "Parameter", "id": "ParamBreath", "weight": 1.0},
            ],
            outputs=[
                # 双肩而不是 ParamBodyAngleY：物理参数**不得成环** ——
                # BodyBounce 以 ParamBodyAngleY 为输入，而官方 Haru 里
                # 「既被某组输出、又被另一组读取」的参数数量是 0；我们曾写成
                # BodyAngleY，实测该链被内核整个丢掉（peak 恒为 0）。
                # 吸气抬肩是常规做法，且这两个参数没有任何物理组读取。
                {"target": "Parameter", "id": "ParamShoulderL", "weight": 50,
                 "scale": 0.3, "reflect": False},
                {"target": "Parameter", "id": "ParamShoulderR", "weight": 50,
                 "scale": 0.3, "reflect": False},
            ],
            pendulums=[
                {"length": 2.00, "damping": 0.99, "stiffness": 0.05, "mass": 2.0},
            ],
            vertices=2,
            normalization_angle=10.0,
        )
        self._groups.append(group)
        log.info("Built breathing physics")
        return group

    def build_skirt_physics(self, skirt_layers: List[str]) -> Dict[str, Any]:
        """Build cloth/skirt sway physics.

        Skirt physics uses a multi-segment pendulum with medium stiffness
        and gravity for realistic cloth motion.
        """
        if not skirt_layers:
            log.debug("No skirt layers provided; skipping skirt physics")
            return {"groups": []}

        groups: List[Dict[str, Any]] = []
        hem_layers = [n for n in skirt_layers
                      if matches_keywords(n, SKIRT_HEM_KEYWORDS)]
        body_layers = [n for n in skirt_layers if n not in hem_layers]

        if body_layers:
            groups.append(self._make_pendulum_group(
                group_id="Skirt",
                name="裙摆 (Skirt)",
                inputs=[
                    {"target": "Parameter", "id": "ParamBodyAngleX", "weight": 10.0},
                    {"target": "Parameter", "id": "ParamAngleX", "weight": 5.0},
                    # 侧身（ParamBodyAngleZ）同样甩裙子：没有这一项时侧倾身体
                    # 只有头发动、裙子像焊在胯上。
                    {"target": "Parameter", "id": "ParamBodyAngleZ", "weight": 8.0},
                ],
                # 输出必须是**裙摆自己的**参数：BodyBounce 已经写了 ParamBodySway，
                # 两个组写同一个参数时内核只保留一条，裙摆这条会被整个丢掉 ——
                # 这正是此前「physics3 里有 Skirt 组、裙子却一动不动」的原因。
                outputs=[
                    {"target": "Parameter", "id": "ParamSkirtSwing", "weight": 80, "scale": 1.2, "reflect": False},
                ],
                pendulums=[
                    {"length": 0.40, "damping": 0.88, "stiffness": 0.25, "mass": 1.0},
                    {"length": 0.60, "damping": 0.92, "stiffness": 0.15, "mass": 0.9},
                    {"length": 0.80, "damping": 0.95, "stiffness": 0.10, "mass": 0.7},
                ],
                vertices=4,
                normalization_angle=30.0,
            ))

        # 下摆独立成链：它画在裙体下方、末端更轻，摆幅要更大、回正更慢。
        # 与裙体共用 ParamSkirtSwing 时内核只留一条输出，下摆就永远是刚体。
        if hem_layers:
            groups.append(self._make_pendulum_group(
                group_id="SkirtHem",
                name="裙下摆 (Skirt Hem)",
                inputs=[
                    {"target": "Parameter", "id": "ParamBodyAngleX", "weight": 12.0},
                    {"target": "Parameter", "id": "ParamAngleX", "weight": 6.0},
                    {"target": "Parameter", "id": "ParamBodyAngleZ", "weight": 9.0},
                ],
                outputs=[
                    {"target": "Parameter", "id": "ParamSkirtHemSwing",
                     "weight": 70, "scale": 1.6, "reflect": False},
                ],
                pendulums=[
                    {"length": 0.50, "damping": 0.90, "stiffness": 0.18, "mass": 0.8},
                    {"length": 0.75, "damping": 0.94, "stiffness": 0.09, "mass": 0.6},
                ],
                vertices=3,
                normalization_angle=30.0,
            ))

        self._groups.extend(groups)
        log.info(f"Built skirt physics for {len(skirt_layers)} layer(s) "
                 f"-> {len(groups)} group(s)（下摆 {len(hem_layers)} 层独立成链）")
        return {"groups": groups}

    def build_accessory_physics(self, accessory_layers: List[str]) -> Dict[str, Any]:
        """头饰 / 飘带的短摆链。

        这些碎件挂在头部外沿，头一转就被甩出去、比头发晚一档回正。它们没有
        自己的摆链时整块跟着 HeadRig 刚体转，看起来像贴图。
        """
        if not accessory_layers:
            return {"groups": []}
        group = self._make_pendulum_group(
            group_id="Accessory",
            name="头饰摇摆 (Accessory Swing)",
            inputs=[
                {"target": "Parameter", "id": "ParamAngleX", "weight": 10.0},
                {"target": "Parameter", "id": "ParamAngleZ", "weight": 8.0},
                {"target": "Parameter", "id": "ParamAngleY", "weight": 4.0},
            ],
            outputs=[
                {"target": "Parameter", "id": "ParamAccessorySwing",
                 "weight": 100, "scale": 0.8, "reflect": False},
            ],
            pendulums=[
                {"length": 0.22, "damping": 0.82, "stiffness": 0.42, "mass": 0.5},
            ],
            vertices=2,
            normalization_angle=45.0,
        )
        self._groups.append(group)
        log.info(f"Built accessory physics for {len(accessory_layers)} layer(s)")
        return group

    def build_ear_tail_physics(
        self,
        has_animal_ears: bool = False,
        has_tail: bool = False,
    ) -> Dict[str, Any]:
        """Build physics for animal ears and/or tail.

        Args:
            has_animal_ears: If True, adds ear physics.
            has_tail: If True, adds tail physics.
        """
        groups: List[Dict[str, Any]] = []

        if has_animal_ears:
            groups.append(self._make_pendulum_group(
                group_id="AnimalEars",
                name="兽耳 (Animal Ears)",
                inputs=[
                    {"target": "Parameter", "id": "ParamAngleX", "weight": 8.0},
                    {"target": "Parameter", "id": "ParamAngleY", "weight": 6.0},
                ],
                # 兽耳写自己的参数：ParamHairSwing 归前发，两个组写同一参数时
                # 内核只保留一条输出（兽耳这条会被整条丢掉）。
                outputs=[
                    {"target": "Parameter", "id": "ParamEarSwing", "weight": 50, "scale": 0.5, "reflect": False},
                ],
                pendulums=[
                    {"length": 0.25, "damping": 0.80, "stiffness": 0.40, "mass": 0.6},
                ],
                vertices=2,
                normalization_angle=45.0,
            ))

        if has_tail:
            groups.append(self._make_pendulum_group(
                group_id="Tail",
                name="尾巴 (Tail)",
                inputs=[
                    {"target": "Parameter", "id": "ParamBodyAngleX", "weight": 10.0},
                    {"target": "Parameter", "id": "ParamBodyAngleY", "weight": 8.0},
                ],
                # 尾巴也必须有独立参数：ParamBodySway 归 BodyBounce，
                # 两个组写同一参数时内核只保留一条（尾巴这条会被整条丢掉）。
                outputs=[
                    {"target": "Parameter", "id": "ParamTailSwing", "weight": 100, "scale": 2.0, "reflect": False},
                ],
                pendulums=[
                    {"length": 0.50, "damping": 0.85, "stiffness": 0.20, "mass": 1.0},
                    {"length": 0.70, "damping": 0.90, "stiffness": 0.12, "mass": 0.8},
                    {"length": 0.90, "damping": 0.93, "stiffness": 0.08, "mass": 0.6},
                ],
                vertices=4,
                normalization_angle=60.0,
            ))

        self._groups.extend(groups)
        if groups:
            log.info(f"Built ear/tail physics: {len(groups)} group(s)")
        return {"groups": groups}

    # ------------------------------------------------------------------
    # Export
    # ------------------------------------------------------------------

    def to_physics3_json(self) -> Dict[str, Any]:
        """Generate the full physics3.json data structure.

        Returns:
            dict conforming to the Live2D Cubism 4 physics3.json schema
            with version, meta, and physics_settings sections.
        """
        settings: List[Dict[str, Any]] = []
        for g in self._groups:
            settings.append(self._group_to_setting(g))

        physics_json: Dict[str, Any] = {
            "Version": 3,
            "Meta": {
                "PhysicsSettingCount": len(settings),
                "TotalInputCount": sum(len(s["Input"]) for s in settings),
                "TotalOutputCount": sum(len(s["Output"]) for s in settings),
                "VertexCount": sum(len(s["Vertices"]) for s in settings),
                "Fps": self.fps,
                "EffectiveForces": {
                    "Gravity": {"X": 0, "Y": -1},
                    "Wind": {"X": 0, "Y": 0},
                },
                "PhysicsDictionary": [
                    {"Id": s["Id"], "Name": s.get("Name", s["Id"])}
                    for s in settings
                ],
            },
            "PhysicsSettings": settings,
        }
        ns = len(settings)
        ni = physics_json["Meta"]["TotalInputCount"]
        no = physics_json["Meta"]["TotalOutputCount"]
        nv = physics_json["Meta"]["VertexCount"]
        log.info(f"physics3.json: {ns} settings, {ni} inputs, {no} outputs, {nv} vertices")
        return physics_json

    def reset(self) -> None:
        """Clear all accumulated physics groups."""
        self._groups = []

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _make_pendulum_group(
        group_id: str,
        name: str,
        inputs: List[Dict[str, Any]],
        outputs: List[Dict[str, Any]],
        pendulums: List[Dict[str, float]],
        vertices: int = 2,
        normalization_angle: float = 30.0,
    ) -> Dict[str, Any]:
        """Assemble a physics group definition (pre JSON conversion)."""
        return {
            "id": group_id,
            "name": name,
            "inputs": inputs,
            "outputs": outputs,
            "pendulums": pendulums,
            "vertices": max(2, vertices),
            "normalization_angle": normalization_angle,
        }

    @staticmethod
    def _group_to_setting(group: Dict[str, Any]) -> Dict[str, Any]:
        """内部摆参数 -> physics3.json 的 PhysicsSettings 条目。

        Cubism 的 physics3 **没有** length/damping/stiffness/mass 这套摆模型，
        它用的是逐顶点的 Mobility / Delay / Acceleration / Radius（官方 Haru：
        根顶点 Position(0,0) Radius 0 Mobility 1 Delay 1 Acceleration 1，
        子顶点如 Position(0,8) Mobility 0.95 Delay 0.8 Acceleration 1.5 Radius 8）。
        映射关系（内部值 -> 官方字段）：

          Delay        <- damping        阻尼越大越拖后
          Mobility     <- 1 - stiffness  刚度越高越不跟随
          Acceleration <- 1 + mass/2     质量越大加速越猛
          Radius/Y     <- 累计 length×长度单位

        输出必须是 ``Type: "Angle"``、VertexIndex 指向**会动的**顶点（≥1）：
        实测写成 ``"X"`` 时官方内核完全不产生运动
        （`drivers/live2d_runtime/moc3_physics_probe.py`，同法在 Haru 上 14 条链全动）。
        Weight 是 0-100 制，不是 0-1 制。
        """
        verts: List[Dict[str, Any]] = [{
            # 根顶点是锚点：Radius 必须为 0，否则整条链被几何带偏
            "Position": {"X": 0, "Y": 0},
            "Mobility": 1, "Delay": 1, "Acceleration": 1, "Radius": 0,
        }]
        y = 0.0
        for pend in group["pendulums"]:
            y += float(pend.get("length", 0.5)) * _PENDULUM_UNIT
            mobility = 1.0 - float(pend.get("stiffness", 0.2))
            verts.append({
                "Position": {"X": 0, "Y": round(y, 3)},
                "Mobility": round(min(1.0, max(0.0, mobility)), 3),
                "Delay": round(min(1.0, max(0.0, float(
                    pend.get("damping", 0.9)))), 3),
                "Acceleration": round(
                    1.0 + float(pend.get("mass", 1.0)) / 2.0, 3),
                "Radius": round(y, 3),
            })
        # 顶点数按摆段数生成，保证每个输出引用的索引都存在
        group["vertices"] = len(verts)

        input_list = [{
            "Source": {"Target": inp["target"], "Id": inp["id"]},
            # 0-100 制；数量级对齐官方同类设置（发型 60/40、身体 50、呼吸 100），
            # 具体幅度属可调项，不宣称是推导结果。
            "Weight": _as_percent(inp.get("weight", 1.0)),
            "Type": "X",
            "Reflect": bool(inp.get("reflect", False)),
        } for inp in group["inputs"]]

        output_list = [{
            "Destination": {"Target": out["target"], "Id": out["id"]},
            "VertexIndex": min(len(verts) - 1, int(out.get("vertex", 1))),
            "Scale": float(out.get("scale", 1.0)),
            "Weight": _as_percent(out.get("weight", 100.0)),
            "Type": "Angle",
            "Reflect": bool(out.get("reflect", False)),
        } for out in group["outputs"]]

        limit = float(group.get("normalization_angle", 10.0)) or 10.0
        return {
            "Id": group["id"],
            "Name": group["name"],
            "Input": input_list,
            "Output": output_list,
            "Vertices": verts,
            "Normalization": {
                "Position": {"Minimum": -limit, "Default": 0, "Maximum": limit},
                "Angle": {"Minimum": -limit, "Default": 0, "Maximum": limit},
            },
        }
