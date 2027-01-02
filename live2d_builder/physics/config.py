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

#: 后发/侧发左右两束的层名写法（与 ``part_split.split_hair_strands`` 及 ``standard_hierarchy`` 产出一致；
#: 中文别名给 PSD 手工命名的素材兜底）。
HAIR_SIDE_L_KEYWORDS = ("hair_back_left", "hair_side_l", "hair_side_left", "左后发", "左侧发")
HAIR_SIDE_R_KEYWORDS = ("hair_back_right", "hair_side_r", "hair_side_right", "右后发", "右侧发")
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

    @staticmethod
    def _tapered_chain(
        radii: Tuple[float, ...],
        delays: Tuple[float, ...],
        mobilities: Tuple[float, ...],
        accelerations: Tuple[float, ...],
        length_scale: float = 1.0,
        stiffness_shift: float = 0.0,
    ) -> List[Dict[str, float]]:
        """Build a commercial tapered pendulum vertex specification (Radius & Delay taper root -> tip)."""
        chain: List[Dict[str, float]] = []
        for index, (r, d, m, a) in enumerate(zip(radii, delays, mobilities, accelerations)):
            # Tall art increases both radius and momentum. At mobility near 1
            # the next joint can still be swinging when the root has returned.
            # Limit retained velocity towards the tip while keeping the original
            # geometry-dependent damping of shorter / stiffer segments.
            ceiling = max(0.35, 0.90 - 0.045 * index)
            chain.append({
                "radius": round(max(2.0, float(r) * float(length_scale)), 3),
                "delay": round(min(0.99, max(0.55, float(d))), 3),
                "mobility": round(min(ceiling, max(0.35, float(m) - float(stiffness_shift))), 3),
                "acceleration": round(max(0.8, float(a)), 3),
            })
        return chain

    @staticmethod
    def _layer_height_scale(
        matched_layers: List[str],
        layer_heights: Optional[Dict[str, float]],
    ) -> Tuple[float, float]:
        """Return (length_scale, stiffness_shift) from actual layer pixel height if supplied."""
        if not layer_heights or not matched_layers:
            return 1.0, 0.0
        heights = [float(layer_heights[n]) for n in matched_layers if n in layer_heights and layer_heights[n] > 0]
        if not heights:
            return 1.0, 0.0
        stiff, lscale = geometry_spring_params(max(heights))
        # Short hair (<150px) gets slightly higher stiffness (lower mobility) & shorter radius
        return max(0.65, min(1.45, lscale)), max(-0.08, min(0.18, (stiff - 0.50) * 0.35))

    def build_hair_physics(
        self,
        hair_layers: List[str],
        layer_heights: Optional[Dict[str, float]] = None,
    ) -> Dict[str, Any]:
        """Build 60fps tapered pendulum physics for hair layers.

        Creates separate physics groups for front hair (fast, crisp taper),
        side hair (medium tapered chain), and back hair (long, flowing taper).
        """
        groups: List[Dict[str, Any]] = []

        # 前发整体链只在前发**还没被拆成左右两缕**时创建。
        # 拆开之后 ParamHairSwing 没有任何变形器消费（HairFrontSwing 把左/右
        # 前发让给了 HairFrontSwing_L/R），再留一条就是空转的链。
        side_names = (HAIR_FRONT_SIDE_L_KEYWORDS + HAIR_FRONT_SIDE_R_KEYWORDS
                      + HAIR_SIDE_L_KEYWORDS + HAIR_SIDE_R_KEYWORDS
                      + HAIR_BACK_KEYWORDS)
        generic_front_layers = [
            n for n in hair_layers
            if matches_keywords(n, HAIR_KEYWORDS) and not matches_keywords(n, side_names)
        ]
        if generic_front_layers:
            lscale, sshift = self._layer_height_scale(generic_front_layers, layer_heights)
            # Hair front — tapered short pendulum (Radius 8.5 -> 6.5, Delay 0.88 -> 0.80)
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
                pendulums=self._tapered_chain(
                    radii=(8.5, 6.5),
                    delays=(0.88, 0.80),
                    mobilities=(0.92, 0.85),
                    accelerations=(1.40, 1.30),
                    length_scale=lscale,
                    stiffness_shift=sshift,
                ),
                vertices=3,
                normalization_angle=90.0,
            ))

        # 前发左右两缕：各自一条短摆链。
        for suffix, keywords, param_id in (
                ("L", HAIR_FRONT_SIDE_L_KEYWORDS, "ParamHairSwingFrontL"),
                ("R", HAIR_FRONT_SIDE_R_KEYWORDS, "ParamHairSwingFrontR")):
            matched = [n for n in hair_layers if matches_keywords(n, keywords)]
            if not matched:
                continue
            lscale, sshift = self._layer_height_scale(matched, layer_heights)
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
                pendulums=self._tapered_chain(
                    radii=(8.0, 6.0),
                    delays=(0.86, 0.78),
                    mobilities=(0.90, 0.84),
                    accelerations=(1.45, 1.35),
                    length_scale=lscale,
                    stiffness_shift=sshift,
                ),
                vertices=3,
                normalization_angle=90.0,
            ))

        # Hair back — longer, tapered flowing swing (Radius 11.0 -> 9.0 -> 7.0, Delay 0.96 -> 0.89 -> 0.82)
        back_layers = [n for n in hair_layers if matches_keywords(n, HAIR_BACK_KEYWORDS)]
        if back_layers:
            lscale, sshift = self._layer_height_scale(back_layers, layer_heights)
            groups.append(self._make_pendulum_group(
                group_id="HairBack",
                name="后发摇摆 (Hair Back Swing)",
                inputs=[
                    {"target": "Parameter", "id": "ParamAngleX", "weight": 8.0},
                    {"target": "Parameter", "id": "ParamBodyAngleX", "weight": 8.0},
                    {"target": "Parameter", "id": "ParamAngleZ", "weight": 6.0},
                ],
                outputs=[
                    {"target": "Parameter", "id": "ParamHairSwingBack", "weight": 100, "scale": 1.5, "reflect": False},
                ],
                pendulums=self._tapered_chain(
                    radii=(11.0, 9.0, 7.0),
                    delays=(0.96, 0.89, 0.82),
                    mobilities=(0.95, 0.90, 0.85),
                    accelerations=(1.60, 1.45, 1.35),
                    length_scale=lscale,
                    stiffness_shift=sshift,
                ),
                vertices=4,
                normalization_angle=90.0,
            ))

        # 侧发/后发左右两束：独立渐缩摆链（Radius 10.0 -> 8.2 -> 6.8, Delay 0.92 -> 0.86 -> 0.80）
        for suffix, keywords, param_id in (
                ("L", HAIR_SIDE_L_KEYWORDS, "ParamHairSwingSideL"),
                ("R", HAIR_SIDE_R_KEYWORDS, "ParamHairSwingSideR")):
            matched = [n for n in hair_layers if matches_keywords(n, keywords)]
            if not matched:
                continue
            lscale, sshift = self._layer_height_scale(matched, layer_heights)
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
                pendulums=self._tapered_chain(
                    radii=(10.0, 8.2, 6.8),
                    delays=(0.92, 0.86, 0.80),
                    mobilities=(0.94, 0.88, 0.82),
                    accelerations=(1.50, 1.40, 1.30),
                    length_scale=lscale,
                    stiffness_shift=sshift,
                ),
                vertices=4,
                normalization_angle=90.0,
            ))

        # Pitch drives a separate vertical bend shared by the fringe pieces.
        # A small normalization range lowers the solver’s horizontal snap threshold
        # for gentle nods. Keep input weight high to preserve motion at full pitch.
        if generic_front_layers or any(matches_keywords(n, HAIR_FRONT_SIDE_L_KEYWORDS +
                                                      HAIR_FRONT_SIDE_R_KEYWORDS) for n in hair_layers):
            groups.append(self._make_pendulum_group(
                group_id="HairPitch",
                name="前发纵向回摆 (Hair Pitch)",
                # Pitch is a depth-plane pendulum. Its screen-space source is
                # head Y, while the pendulum needs transverse (X) excitation.
                # Axial Y excitation leaves a straight hanging chain at zero.
                inputs=[{"target": "Parameter", "id": "ParamAngleY", "weight": 99.0, "type": "X"}],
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
                    inputs=[{"target": "Parameter", "id": "ParamAngleY", "weight": 99.0, "type": "X"}],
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
                # A vertical translation along a resting vertical pendulum
                # produces zero swing. Project pitch across its local X axis.
                {"target": "Parameter", "id": "ParamBodyAngleY", "weight": 10.0, "type": "X"},
                {"target": "Parameter", "id": "ParamAngleY", "weight": 5.0, "type": "X"},
            ],
            outputs=[
                # 只输出 ParamBodySway。曾经这里还输出 ParamBreath，而
                # Breathing 组又以 ParamBreath 为输入 —— 官方内核把这种
                # 参数环当循环依赖丢弃，实测那两条链 peak 恒为 0
                # （drivers/live2d_runtime/moc3_physics_probe.py）。
                {"target": "Parameter", "id": "ParamBodySway", "weight": 100, "scale": 1.0, "reflect": False},
            ],
            pendulums=[
                {"radius": 6.0, "delay": 0.86, "mobility": 0.79, "acceleration": 1.75},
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

    def build_skirt_physics(
        self,
        skirt_layers: List[str],
        layer_heights: Optional[Dict[str, float]] = None,
    ) -> Dict[str, Any]:
        """Build 60fps tapered cloth/skirt sway physics."""
        if not skirt_layers:
            log.debug("No skirt layers provided; skipping skirt physics")
            return {"groups": []}

        groups: List[Dict[str, Any]] = []
        hem_layers = [n for n in skirt_layers
                      if matches_keywords(n, SKIRT_HEM_KEYWORDS)]
        body_layers = [n for n in skirt_layers if n not in hem_layers]

        if body_layers:
            lscale, sshift = self._layer_height_scale(body_layers, layer_heights)
            groups.append(self._make_pendulum_group(
                group_id="Skirt",
                name="裙摆 (Skirt)",
                inputs=[
                    {"target": "Parameter", "id": "ParamBodyAngleX", "weight": 10.0},
                    {"target": "Parameter", "id": "ParamAngleX", "weight": 5.0},
                    # Lean moves the waist pivot laterally. Rotating gravity
                    # alone can leave the cloth still during a short lean.
                    {"target": "Parameter", "id": "ParamBodyAngleZ", "weight": 8.0, "type": "X"},
                ],
                outputs=[
                    {"target": "Parameter", "id": "ParamSkirtSwing", "weight": 80, "scale": 1.2, "reflect": False},
                ],
                pendulums=self._tapered_chain(
                    radii=(10.5, 8.5, 7.0),
                    delays=(0.94, 0.88, 0.82),
                    mobilities=(0.92, 0.87, 0.82),
                    accelerations=(1.50, 1.40, 1.30),
                    length_scale=lscale,
                    stiffness_shift=sshift,
                ),
                vertices=4,
                normalization_angle=30.0,
            ))

        if hem_layers:
            lscale, sshift = self._layer_height_scale(hem_layers, layer_heights)
            groups.append(self._make_pendulum_group(
                group_id="SkirtHem",
                name="裙下摆 (Skirt Hem)",
                inputs=[
                    {"target": "Parameter", "id": "ParamBodyAngleX", "weight": 12.0},
                    {"target": "Parameter", "id": "ParamAngleX", "weight": 6.0},
                    {"target": "Parameter", "id": "ParamBodyAngleZ", "weight": 9.0, "type": "X"},
                ],
                outputs=[
                    {"target": "Parameter", "id": "ParamSkirtHemSwing",
                     "weight": 70, "scale": 1.6, "reflect": False},
                ],
                pendulums=self._tapered_chain(
                    radii=(9.0, 6.8),
                    delays=(0.92, 0.84),
                    mobilities=(0.94, 0.88),
                    accelerations=(1.45, 1.35),
                    length_scale=lscale,
                    stiffness_shift=sshift,
                ),
                vertices=3,
                normalization_angle=30.0,
            ))

        self._groups.extend(groups)
        log.info(f"Built skirt physics for {len(skirt_layers)} layer(s) "
                 f"-> {len(groups)} group(s)（下摆 {len(hem_layers)} 层独立成链）")
        return {"groups": groups}

    def build_accessory_physics(self, accessory_layers: List[str], *, garment=False, scarf=False) -> Dict[str, Any]:
        """头饰 / 飘带的短摆链。"""
        if not accessory_layers:
            return {"groups": []}
        group = self._make_pendulum_group(
            group_id="Scarf" if scarf else "Accessory",
            name="围巾摆动 (Scarf Swing)" if scarf else "腰饰摇摆 (Garment Swing)" if garment else "头饰摇摆 (Accessory Swing)",
            inputs=[
                {"target": "Parameter", "id": "ParamBodyAngleX", "weight": 10.0},
                {"target": "Parameter", "id": "ParamBodyAngleZ", "weight": 8.0},
                {"target": "Parameter", "id": "ParamBodyAngleY", "weight": 4.0, "type": "X"},
            ] if garment or scarf else [
                {"target": "Parameter", "id": "ParamAngleX", "weight": 10.0},
                {"target": "Parameter", "id": "ParamAngleZ", "weight": 8.0},
                {"target": "Parameter", "id": "ParamAngleY", "weight": 4.0, "type": "X"},
            ],
            outputs=[
                {"target": "Parameter", "id": "ParamScarfSwing" if scarf else "ParamAccessorySwing",
                 "weight": 100, "scale": 0.8, "reflect": False},
            ],
            pendulums=self._tapered_chain(
                radii=(6.5, 4.8),
                delays=(0.84, 0.76),
                mobilities=(0.85, 0.78),
                accelerations=(1.35, 1.25),
            ),
            vertices=3,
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
        """Build 60fps tapered physics for animal ears and/or tail."""
        groups: List[Dict[str, Any]] = []

        if has_animal_ears:
            groups.append(self._make_pendulum_group(
                group_id="AnimalEars",
                name="兽耳 (Animal Ears)",
                inputs=[
                    {"target": "Parameter", "id": "ParamAngleX", "weight": 8.0},
                    {"target": "Parameter", "id": "ParamAngleY", "weight": 6.0, "type": "X"},
                    {"target": "Parameter", "id": "ParamAngleZ", "weight": 5.0},
                ],
                outputs=[
                    {"target": "Parameter", "id": "ParamEarSwing", "weight": 50, "scale": 0.5, "reflect": False},
                ],
                pendulums=self._tapered_chain(
                    radii=(6.0, 4.5),
                    delays=(0.82, 0.74),
                    mobilities=(0.86, 0.78),
                    accelerations=(1.40, 1.30),
                ),
                vertices=3,
                normalization_angle=45.0,
            ))

        if has_tail:
            groups.append(self._make_pendulum_group(
                group_id="Tail",
                name="尾巴 (Tail)",
                inputs=[
                    {"target": "Parameter", "id": "ParamBodyAngleX", "weight": 10.0},
                    {"target": "Parameter", "id": "ParamBodyAngleY", "weight": 8.0, "type": "X"},
                    {"target": "Parameter", "id": "ParamBodyAngleZ", "weight": 6.0},
                ],
                outputs=[
                    {"target": "Parameter", "id": "ParamTailSwing", "weight": 100, "scale": 2.0, "reflect": False},
                ],
                pendulums=self._tapered_chain(
                    radii=(11.0, 9.0, 7.0),
                    delays=(0.93, 0.87, 0.80),
                    mobilities=(0.94, 0.88, 0.82),
                    accelerations=(1.55, 1.42, 1.30),
                ),
                vertices=4,
                normalization_angle=60.0,
            ))

        self._groups.extend(groups)
        if groups:
            log.info(f"Built ear/tail physics: {len(groups)} group(s)")
        return {"groups": groups}

    def build_face_micro_physics(
        self,
        has_eyes: bool = True,
        has_cheek: bool = True,
        has_chest: bool = False,
    ) -> Dict[str, Any]:
        """Build commercial 60fps facial micro-physics (eye highlight/iris jiggle & cheek bounce)."""
        groups: List[Dict[str, Any]] = []
        if has_eyes:
            for side, open_pid, out_pid, label in (
                ("L", "ParamEyeLOpen", "ParamEyePhysL", "左眼高光果冻 (Eye Physics L)"),
                ("R", "ParamEyeROpen", "ParamEyePhysR", "右眼高光果冻 (Eye Physics R)"),
            ):
                groups.append(self._make_pendulum_group(
                    group_id=f"EyePhysics{side}",
                    name=label,
                    inputs=[
                        {"target": "Parameter", "id": open_pid, "weight": 60.0, "type": "Y"},
                        {"target": "Parameter", "id": "ParamEyeBallX", "weight": 25.0, "type": "X"},
                        {"target": "Parameter", "id": "ParamAngleX", "weight": 15.0, "type": "X"},
                    ],
                    outputs=[
                        {"target": "Parameter", "id": out_pid, "weight": 100, "scale": 1.0, "reflect": False},
                    ],
                    pendulums=self._tapered_chain(
                        radii=(6.0, 4.5),
                        delays=(0.78, 0.70),
                        mobilities=(0.90, 0.82),
                        accelerations=(1.45, 1.35),
                    ),
                    vertices=3,
                    normalization_angle=10.0,
                ))
        if has_cheek:
            groups.append(self._make_pendulum_group(
                group_id="CheekBounce",
                name="脸颊微弹 (Cheek Bounce)",
                inputs=[
                    {"target": "Parameter", "id": "ParamMouthOpenY", "weight": 55.0, "type": "Y"},
                    {"target": "Parameter", "id": "ParamAngleY", "weight": 25.0, "type": "Y"},
                    {"target": "Parameter", "id": "ParamAngleX", "weight": 20.0, "type": "X"},
                ],
                outputs=[
                    {"target": "Parameter", "id": "ParamCheekBounce", "weight": 100, "scale": 0.9, "reflect": False},
                ],
                pendulums=self._tapered_chain(
                    radii=(5.5, 4.0),
                    delays=(0.82, 0.74),
                    mobilities=(0.88, 0.80),
                    accelerations=(1.35, 1.25),
                ),
                vertices=3,
                normalization_angle=10.0,
            ))
        if has_chest:
            groups.append(self._make_pendulum_group(
                group_id="ChestBounce",
                name="胸腔/衣领微晃 (Chest Bounce)",
                inputs=[
                    {"target": "Parameter", "id": "ParamBodyAngleY", "weight": 55.0, "type": "Y"},
                    {"target": "Parameter", "id": "ParamBreath", "weight": 45.0, "type": "Y"},
                ],
                outputs=[
                    {"target": "Parameter", "id": "ParamChestSway", "weight": 100, "scale": 1.0, "reflect": False},
                ],
                pendulums=self._tapered_chain(
                    radii=(7.5, 5.5),
                    delays=(0.86, 0.78),
                    mobilities=(0.90, 0.84),
                    accelerations=(1.40, 1.30),
                ),
                vertices=3,
                normalization_angle=15.0,
            ))
        self._groups.extend(groups)
        log.info(f"Built facial micro-physics: {len(groups)} group(s)")
        return {"groups": groups}

    def build_controller_driven_physics(self) -> Dict[str, Any]:
        """Commercial two-stage Controller -> Physics -> Driven DAG stage.

        Face tracker / motion writes raw Controller inputs (`AngleX`, `AngleY`, `AngleZ`),
        and low-delay damped physics drives `ParamAngleX`, `ParamAngleY`, `ParamAngleZ`,
        which in turn feed downstream hair/cloth/eye chains strictly acyclically.
        """
        specs = (
            ("CtrlHeadX", "控制器驱动 头部 X", "AngleX", "ParamAngleX", "X", 30.0),
            ("CtrlHeadY", "控制器驱动 头部 Y", "AngleY", "ParamAngleY", "Y", 30.0),
            ("CtrlHeadZ", "控制器驱动 头部 Z", "AngleZ", "ParamAngleZ", "Angle", 30.0),
        )
        groups: List[Dict[str, Any]] = []
        for gid, name, src_id, dst_id, inp_type, limit in specs:
            groups.append(self._make_pendulum_group(
                group_id=gid,
                name=name,
                inputs=[
                    {"target": "Parameter", "id": src_id, "weight": 100.0, "type": inp_type},
                ],
                outputs=[
                    {"target": "Parameter", "id": dst_id, "weight": 100.0, "scale": 1.0, "reflect": False},
                ],
                pendulums=self._tapered_chain(
                    radii=(7.0, 5.0),
                    delays=(0.82, 0.75),
                    mobilities=(0.95, 0.90),
                    accelerations=(1.50, 1.40),
                ),
                vertices=3,
                normalization_angle=limit,
            ))
        # Prepend so Controller -> Driven evaluates before downstream Hair/Skirt/Eye chains
        self._groups = groups + self._groups
        log.info(f"Built Controller->Driven physics stage: {len(groups)} group(s)")
        return {"groups": groups}

    def build_commercial_profile(
        self,
        layer_names: List[str],
        layer_heights: Optional[Dict[str, float]] = None,
        controller_driven: bool = True,
    ) -> Dict[str, Any]:
        """Assemble a complete 60fps commercial physics3.json matching actual character layers."""
        from live2d_builder.layer_naming import ANIMAL_EAR_KEYWORDS, TAIL_KEYWORDS

        self.reset()
        self.fps = 60
        hair_layers = [n for n in layer_names if matches_keywords(n, HAIR_KEYWORDS)]
        skirt_layers = [n for n in layer_names if is_skirt_layer(n)]
        accessory_layers = [n for n in layer_names if matches_keywords(n, ACCESSORY_KEYWORDS)]
        has_ears = any(matches_keywords(n, ANIMAL_EAR_KEYWORDS) for n in layer_names)
        has_tail = any(matches_keywords(n, TAIL_KEYWORDS) for n in layer_names)
        has_eyes = any(
            any(t in n.lower() for t in ("eye", "iris", "irides", "eyewhite"))
            for n in layer_names
        )
        has_chest = any(
            any(t in n.lower() for t in ("clothes_top", "topwear", "collar", "chest"))
            for n in layer_names
        )

        if controller_driven:
            self.build_controller_driven_physics()
        if hair_layers:
            self.build_hair_physics(hair_layers, layer_heights=layer_heights)
        self.build_body_physics()
        self.build_breathing_physics()
        self.build_face_micro_physics(has_eyes=has_eyes, has_cheek=True, has_chest=has_chest)
        if skirt_layers:
            self.build_skirt_physics(skirt_layers, layer_heights=layer_heights)
        if "scarf_drape" in layer_names:
            self.build_accessory_physics(["scarf_drape"], scarf=True)
        if accessory_layers:
            self.build_accessory_physics(accessory_layers)
        self.build_ear_tail_physics(has_animal_ears=has_ears, has_tail=has_tail)
        return self.to_physics3_json()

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

        支持两种逐顶点配置：
        1. 商业渐缩写法：显式 ``radius`` / ``delay`` / ``mobility`` / ``acceleration``；
        2. 经典摆参数写法（旧调用方兼容）：``length`` / ``damping`` / ``stiffness`` / ``mass``。
        """
        verts: List[Dict[str, Any]] = [{
            # 根顶点是锚点：Radius 必须为 0，否则整条链被几何带偏
            "Position": {"X": 0, "Y": 0},
            "Mobility": 1, "Delay": 1, "Acceleration": 1, "Radius": 0,
        }]
        y = 0.0
        for pend in group["pendulums"]:
            if "radius" in pend:
                seg_len = max(1.0, float(pend["radius"]))
                mobility = float(pend.get("mobility", 0.9))
                delay = float(pend.get("delay", 0.85))
                accel = float(pend.get("acceleration", 1.4))
            else:
                seg_len = float(pend.get("length", 0.5)) * _PENDULUM_UNIT
                mobility = 1.0 - float(pend.get("stiffness", 0.2))
                delay = float(pend.get("damping", 0.9))
                accel = 1.0 + float(pend.get("mass", 1.0)) / 2.0
            y += seg_len
            verts.append({
                "Position": {"X": 0, "Y": round(y, 3)},
                "Mobility": round(min(1.0, max(0.0, mobility)), 3),
                "Delay": round(min(1.0, max(0.0, delay)), 3),
                "Acceleration": round(max(0.5, accel), 3),
                "Radius": round(seg_len, 3),
            })
        # 顶点数按摆段数生成，保证每个输出引用的索引都存在
        group["vertices"] = len(verts)

        def _input_type(inp: Dict[str, Any]) -> str:
            explicit = inp.get("type")
            if explicit in ("X", "Y", "Angle"):
                return explicit
            pid = str(inp.get("id", ""))
            if pid.endswith("AngleZ") or "RotationZ" in pid:
                return "Angle"
            if pid.endswith("AngleY") or "MoveY" in pid:
                return "Y"
            return "X"

        input_list = [{
            "Source": {"Target": inp["target"], "Id": inp["id"]},
            "Weight": _as_percent(inp.get("weight", 1.0)),
            "Type": _input_type(inp),
            "Reflect": bool(inp.get("reflect", False)),
        } for inp in group["inputs"]]

        output_list = []
        max_vert = max(1, len(verts) - 1)
        for out_idx, out in enumerate(group["outputs"]):
            default_v = max_vert if len(group["outputs"]) == 1 else min(max_vert, out_idx + 1)
            v_idx = max(1, min(max_vert, int(out.get("vertex", default_v))))
            output_list.append({
                "Destination": {"Target": out["target"], "Id": out["id"]},
                "VertexIndex": v_idx,
                "Scale": float(out.get("scale", 1.0)),
                "Weight": _as_percent(out.get("weight", 100.0)),
                "Type": "Angle",
                "Reflect": bool(out.get("reflect", False)),
            })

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


def validate_physics_dag(physics_data: Dict[str, Any]) -> Tuple[bool, List[str]]:
    """Verify a physics3.json document is strictly acyclic, unique-output, and structurally valid."""
    errors: List[str] = []
    settings = physics_data.get("PhysicsSettings") or []
    meta = physics_data.get("Meta") or {}

    if physics_data.get("Version") != 3:
        errors.append(f"Version must be 3, got {physics_data.get('Version')!r}")
    if meta.get("PhysicsSettingCount") != len(settings):
        errors.append("Meta.PhysicsSettingCount mismatch")
    if meta.get("TotalInputCount") != sum(len(s.get("Input") or []) for s in settings):
        errors.append("Meta.TotalInputCount mismatch")
    if meta.get("TotalOutputCount") != sum(len(s.get("Output") or []) for s in settings):
        errors.append("Meta.TotalOutputCount mismatch")
    if meta.get("VertexCount") != sum(len(s.get("Vertices") or []) for s in settings):
        errors.append("Meta.VertexCount mismatch")

    seen_outputs: Dict[str, str] = {}
    edges: Dict[str, set] = {}
    nodes: set = set()
    for s in settings:
        gid = str(s.get("Id", "?"))
        verts = s.get("Vertices") or []
        if len(verts) < 2:
            errors.append(f"{gid}: fewer than 2 vertices")
        elif verts[0].get("Radius") != 0:
            errors.append(f"{gid}: root vertex Radius must be 0")
        in_ids = [
            str((i.get("Source") or {}).get("Id", ""))
            for i in (s.get("Input") or [])
            if (i.get("Source") or {}).get("Target") == "Parameter"
        ]
        for o in s.get("Output") or []:
            v_idx = int(o.get("VertexIndex", -1))
            if not (1 <= v_idx < len(verts)):
                errors.append(f"{gid}: VertexIndex {v_idx} out of bounds (verts={len(verts)})")
            dest = o.get("Destination") or {}
            if dest.get("Target") == "Parameter" and dest.get("Id"):
                oid = str(dest["Id"])
                if oid in seen_outputs:
                    errors.append(f"Duplicate physics output parameter {oid} ({seen_outputs[oid]} & {gid})")
                seen_outputs[oid] = gid
                nodes.add(oid)
                for iid in in_ids:
                    if iid:
                        nodes.add(iid)
                        edges.setdefault(iid, set()).add(oid)

    # Kahn topological sort cycle detection
    indeg = {n: 0 for n in nodes}
    for src, dsts in edges.items():
        for d in dsts:
            indeg[d] = indeg.get(d, 0) + 1
    queue = [n for n, deg in indeg.items() if deg == 0]
    visited = 0
    while queue:
        cur = queue.pop()
        visited += 1
        for nxt in edges.get(cur, ()):
            indeg[nxt] -= 1
            if indeg[nxt] == 0:
                queue.append(nxt)
    if visited != len(nodes):
        errors.append("Parameter dependency cycle detected in PhysicsSettings")

    return len(errors) == 0, errors
