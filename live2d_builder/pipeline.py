#!/usr/bin/env python3
"""End-to-end Live2D model building pipeline.

Orchestrates mesh generation, UV layout, bone hierarchy, deformers,
parameters, expressions, physics, texture atlas baking, model3.json
export, and validation.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from PIL import Image

from core.logger import get_logger
from core.segment_engine.composer import LayerComposer
from live2d_builder.mesh.edge_bleed import EDGE_BLEED_PX, bleed_layers, soften_feature_margin, prepare_knee_overlap
from live2d_builder.mesh.edge_bleed import (
    garment_attachment, prepare_shoulder_overlap, reattach_sleeve_slivers,
)
from live2d_builder.mesh.generator import MeshGenerator
from live2d_builder.mesh.uv_unwrapper import UVUnwrapper
from live2d_builder.bones.deformers import (
    BoneHierarchy,
    DeformerHierarchy,
    resolve_elbow_joints,
)
from live2d_builder.blendshapes.parameters import ParameterSet, STANDARD_PARAMETERS
from live2d_builder.blendshapes.expressions import ExpressionBuilder
from live2d_builder.layer_naming import (
    ACCESSORY_KEYWORDS,
    ANIMAL_EAR_KEYWORDS,
    HAIR_KEYWORDS,
    TAIL_KEYWORDS,
    matches_keywords,
)
from live2d_builder.physics.config import PhysicsBuilder, is_skirt_layer
from live2d_builder.exporter.model3_exporter import Model3Exporter
from live2d_builder.exporter.texture_atlas import content_box
from live2d_builder.validator.model_validator import ModelValidator

log = get_logger("rigging.pipeline")


class Live2DBuilder:
    """Full Live2D Cubism 4 model build pipeline.

    Usage::

        builder = Live2DBuilder(output_dir="./out", character_name="hero")
        result = builder.build(layers=my_layer_dict)
        # result["model3_json"] -> path to model3.json

    The pipeline performs these steps in order:
    1. Generate meshes per layer (Delaunay triangulation)
    2. Layout UVs (texture atlas packing)
    3. Build bone hierarchy (32-bone skeleton)
    4. Set up warp/rotation deformers
    5. Define parameter set (28 standard + custom parameters)
    6. Generate 28 expressions
    7. Build physics configuration
    8. Export model3.json + companion files (含贴图图集与 moc3 编译)
    9. Validate the output
    """

    TOTAL_STEPS = 9

    def __init__(
        self,
        output_dir: str,
        character_name: str = "character",
        atlas_size: int = 2048,
        mesh_spacing: int = 20,
        spine_postprocess: bool = False,
        mesh_full_coverage: bool = True,
    ) -> None:
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.character_name = character_name
        self.atlas_size = atlas_size
        self.spine_postprocess = bool(spine_postprocess)

        # Sub-components
        # full_coverage：补齐质心过滤漏掉的可见像素（默认开；传 False 回到旧行为）。
        self.mesh_full_coverage = bool(mesh_full_coverage)
        self.mesh_gen = MeshGenerator(internal_spacing=mesh_spacing, contour_spacing=12,
                                      full_coverage=self.mesh_full_coverage)
        self.uv_unwrapper = UVUnwrapper(atlas_size=atlas_size, padding=2, algorithm="skyline")
        self.bones = BoneHierarchy()
        self.deformers = DeformerHierarchy()
        self.params = ParameterSet()
        self.expressions = ExpressionBuilder()
        self.physics = PhysicsBuilder(fps=60)
        self.exporter = Model3Exporter(max_atlas_size=atlas_size,
                                       rgb_padding=6 if self.spine_postprocess else 0)
        self.validator = ModelValidator()
        self._garment_accessory = False

        # Build state (populated during build())
        self._meshes: Dict[str, Dict] = {}
        # 每层「可见但不在任何三角形里」的像素数（0 = 网格完全盖住图层）。
        self._mesh_uncovered: Dict[str, int] = {}
        # moc3 验收结论（compile_export_moc3 的原始返回）。打包闸门读它，
        # 避免「内核拒绝的产物照样进 zip」。
        self._moc3_result: Dict[str, Any] = {}
        self._bone_positions: Dict[str, Any] = {}
        self._joints: Dict[str, Dict[str, Any]] = {}
        self._elbow_states: Dict[str, Dict[str, Any]] = {}
        self._joint_positions: Dict[str, Tuple[float, float]] = {}
        self._centroids: Dict[str, Tuple[float, float]] = {}
        self._uv_data: Dict[str, Dict] = {}
        self._bone_tree: Dict[str, Any] = {}
        self._deformer_tree: Dict[str, Any] = {}
        self._physics3: Dict[str, Any] = {}

    #: 图集上限。4K 立绘的单个部件可达 2731×4096：优先用 4096 图集（去掉
    #: padding 刚好装下），只有部件本身超过 4096 才升到 8192。
    MAX_ATLAS_SIZE = 8192
    #: 优先档：4K 画布（高 4096）的整块部件正好装下，且每页仅 64MB。
    PREFERRED_ATLAS_SIZE = 4096

    def _ensure_atlas_capacity(self, layers: Dict[str, Image.Image]) -> None:
        """按最大部件的尺寸把图集抬到足够的 2 的幂（只升不降）。

        4096 是优先档：4K 画布（高 4096）的整块部件正好卡在上限。若加上
        padding 后越界，先尝试把 padding 降到 0 保住 4096，而不是直接跳到
        8192 —— 8192 图集每页占 256MB，页数一多就把内存吃穿（实测 14 页
        约 3.7GB）。只有部件本身超过 4096 才继续升到 8192。
        """
        if not layers:
            return
        raw = max(max(im.width, im.height) for im in layers.values())
        padding = int(getattr(self.uv_unwrapper, "padding", 2))
        needed = max(self.atlas_size, min(
            self.MAX_ATLAS_SIZE, 1 << (raw + padding - 1).bit_length()))
        if needed > self.PREFERRED_ATLAS_SIZE and raw <= self.PREFERRED_ATLAS_SIZE and padding:
            # 去掉 padding 就能装进 4096：优先省内存，不升到 8192
            padding = 0
            needed = max(self.atlas_size, 1 << (raw - 1).bit_length())
        if needed <= self.atlas_size and padding == int(
            getattr(self.uv_unwrapper, "padding", 2)
        ):
            return
        log.info(
            f"Atlas size raised {self.atlas_size} → {needed} "
            f"(largest part {raw}px, padding {padding})"
        )
        self.atlas_size = needed
        self.uv_unwrapper = UVUnwrapper(
            atlas_size=needed, padding=padding, algorithm="skyline"
        )
        self.exporter = Model3Exporter(max_atlas_size=needed,
                                       rgb_padding=6 if self.spine_postprocess else 0)

    # ------------------------------------------------------------------
    # Main entry point

    def build(
        self,
        layers: Dict[str, Image.Image],
        part_masks: Optional[Dict[str, np.ndarray]] = None,
        layer_opacity: Optional[Dict[str, float]] = None,
        joints: Optional[Dict[str, Dict]] = None,
        postprocess: Optional[Dict[str, Any]] = None,
        layer_order: Optional[List[str]] = None,
        studio_bindings=None,
    ) -> Dict[str, Any]:
        """Run the full build pipeline.

        Args:
            layers:     Ordered dict of ``{layer_name: PIL.Image}`` in RGBA.
            part_masks: Optional dict of ``{layer_name: np.ndarray}`` binary
                        masks for parts (used to refine mesh boundaries).
            layer_opacity: 静止姿态下每层的不透明度。腮红/眼泪这类"淡入"表情层
                        为 0（静止不可见，由参数键形抬到 1）；缺省视为全部 1.0。
                        导出端据此从浏览器预览里剔除静止不可见的层。
            joints:     schema 1.2 manifest 的顶层关节记录（arm_L/arm_R）。
                        原始记录交给变形器做证据校验，通过的肘点同时覆盖骨骼
                        与蒙皮权重；None / 旧清单为空，保持原有肩臂绑定。

        Returns:
            dict with paths to all generated files and intermediate data.
        """
        t0 = time.time()
        if layer_order is not None:
            if len(layer_order) != len(layers) or len(set(layer_order)) != len(layer_order) or set(layer_order) != set(layers):
                raise ValueError("Explicit layer order must contain every input layer exactly once")
            layers = {name: layers[name] for name in layer_order}
        if postprocess is not None:
            self.spine_postprocess = postprocess.get("enabled") is True
            self.exporter._atlas.rgb_padding = 6 if self.spine_postprocess else 0
        log.section(f"Building Live2D model: {self.character_name}")
        # 同一实例可能被重复用于导出。所有逐次构建状态必须先清空，尤其
        # 不能让上一次 passed joints 的肘点、骨骼树或变形器残留到本次。
        self._meshes = {}
        self._uv_data = {}
        self._bone_positions = {}
        self._bone_tree = {}
        self._deformer_tree = {}
        self._centroids = {}
        self._physics3 = {}
        self._moc3_result = {}
        self._layer_opacity = {}
        self._mesh_skipped = []
        self._mesh_uncovered = {}
        self._joints = {}
        self._elbow_states = {}
        self._joint_positions = {}
        # 每层沿轮廓外扩 1px：网格轮廓落在最外侧像素中心，不吃这一圈的话每个
        # 部件沿轮廓少画约 1px，相邻部件之间漏出背景 —— 实测躯干 477/506/833
        # 三行整行丢失，静止就是一条细亮缝，动画里随部件位移时隐时现。
        if (layer_opacity and layer_opacity.get("mouth_cavity", 1.) <= .01
                and {"mouth", "face", "mouth_cavity"} <= layers.keys()
                and not {"lip_upper", "lip_lower", "teeth", "tongue", "mouth_inner"} & layers.keys()):
            # Existing automatic projects may lack half a broken smile.
            # Re-anchor in memory only. Do not rewrite editable textures.
            from core.lip_stroke import recover_smile
            rescued = recover_smile(layers)
            if rescued:
                layers = {**layers, **rescued}
        marks = {key: layers[key] for key in ("mouth", "nose") if key in layers}
        slivers = {}
        if not studio_bindings:
            layers, slivers = reattach_sleeve_slivers(layers, layer_opacity)
        layers = bleed_layers(layers, EDGE_BLEED_PX)
        if self.spine_postprocess:
            from core.utils.image_utils import rgb_edge_padding
            layers = {name: rgb_edge_padding(image, 6) for name, image in layers.items()}
        # 大画布（4K 立绘）下单个部件就可能超过默认 2048 图集上限，
        # 直接在打包阶段抛 "exceeds max atlas size" 会让整条导出链失败。
        self._ensure_atlas_capacity(layers)
        # 静止不可见的层（腮红/眼泪）在网格阶段要走"铺满 bbox 的规则网格"，
        # 见 _generate_meshes 的说明。
        self._layer_opacity: Dict[str, float] = {
            str(k): float(v) for k, v in (layer_opacity or {}).items()
        }
        # 损坏的 joints 类型不能中断旧作品导出；共享解析器负责冲突与侧别校验。
        self._joints = dict(joints) if isinstance(joints, dict) else {}
        self._elbow_states = resolve_elbow_joints(
            self._joints, available_layers=layers.keys())
        self._joint_positions = self._anatomical_joint_positions(layers)
        self._joint_positions.update({
            f"ForearmBack_{side}": state["pivot"]
            for side, state in self._elbow_states.items()
            if state["enabled"] and state["pivot"] is not None
        })

        # A backed sleeve must be drawn behind the shirt. Do not change
        # user-edited vertices or infer over a deliberately translucent shirt.
        order = list(layer_order) if layer_order is not None else list(layers)
        shoulder_caps = {}
        if (not studio_bindings and "clothes_top" in layers and "clothes_top" in order
                and self._layer_opacity.get("clothes_top", 1.) >= 1.):
            for side in ("L", "R"):
                name, bone = f"arm_upper_{side}", f"ArmBack_{side}"
                if (name not in layers or name not in order or bone not in self._joint_positions
                        or order.index(name) > order.index("clothes_top")):
                    continue
                orig = layers[name]
                layers[name], centre = prepare_shoulder_overlap(
                    orig, layers["clothes_top"], self._joint_positions[bone])
                if layers[name] is not orig:
                    self._joint_positions[bone] = centre
                    shoulder_caps[name] = centre

        # Step 1: Meshes
        log.step(1, self.TOTAL_STEPS, "Generating meshes")
        self._mesh_skipped: List[str] = []
        self._meshes = (self._generate_meshes(layers, studio_bindings.scales)
                        if studio_bindings else self._generate_meshes(layers))

        # Step 2: UV layout
        log.step(2, self.TOTAL_STEPS, "Laying out UVs")
        self._uv_data = self._layout_uvs(
            self._meshes,
            {},
            {name: content_box(img) for name, img in layers.items()},
        )

        # Step 3: Bones
        log.step(3, self.TOTAL_STEPS, "Building bone hierarchy")
        centroids = self._compute_centroids(layers)
        self._centroids = centroids
        self._bone_tree = self._build_bones(layers, centroids)

        # Step 3b: Skinning weights
        # 必须在骨骼与网格都就绪之后、导出之前：没有蒙皮权重，moc3 里
        # KEYS / KEYFORM_BINDINGS 恒为 0，参数键形无从烘焙，模型"能画不动"。
        log.step(3, self.TOTAL_STEPS, "Assigning bone weights")
        self._assign_bone_weights()

        # Step 4: Deformers
        log.step(4, self.TOTAL_STEPS, "Setting up deformers")
        self._deformer_tree = self._setup_deformers(self._bone_tree, self._meshes, list(layers.keys()))
        deformers = self._deformer_tree.get("by_name", {})
        swing = deformers.get("AccessorySwing")
        self._garment_accessory = False
        if (swing and swing.get("targets") == ["accessories"] and "SkirtSway" in deformers
                and "clothes_bottom" in layers and "accessories" in layers):
            pinned = garment_attachment(layers["accessories"], layers["clothes_bottom"])
            if pinned is not None:
                swing.update(under="SkirtSway", parent="Skirt", pinned_fraction=pinned)
                self._garment_accessory = True

        # Step 5: Parameters
        log.step(5, self.TOTAL_STEPS, "Configuring parameters")
        param_defs = self._setup_parameters()
        if "scarf_drape" in self._meshes and "ScarfSwing" in deformers:
            deformers["ScarfSwing"]["pinned_fraction"] = .16
            pid = "ParamScarfSwing"
            if pid not in param_defs["defaults"]:
                param_defs["defaults"][pid] = 0.
                param_defs["cubism_params"].append(
                    {"Id":pid, "Value":0., "Min":-15., "Max":15.})
                param_defs["count"] += 1
        if {"thigh_L", "thigh_R", "calf_L", "calf_R"} <= set(self._meshes):
            for pid in ("ParamMoveX", "ParamMoveY"):
                if pid not in param_defs["defaults"]:
                    param_defs["defaults"][pid] = 0.
                    param_defs["cubism_params"].append(
                        {"Id":pid, "Value":0., "Min":-1., "Max":1.})
                    param_defs["count"] += 1
        for part, proximal, distal in (("Arm","arm_upper","arm_lower"),("Leg","thigh","calf")):
            for side in ("L","R"):
                pid = f"Param{part}{side}Depth"
                if (f"{proximal}_{side}" in self._meshes and f"{distal}_{side}" in self._meshes
                        and pid not in param_defs["defaults"]):
                    param_defs["defaults"][pid] = 0.
                    param_defs["cubism_params"].append({"Id":pid,"Value":0.,"Min":0.,"Max":1.})
                    param_defs["count"] += 1
        log.info(f"Parameters: {param_defs['count']} defined")

        # Step 6: Expressions
        log.step(6, self.TOTAL_STEPS, "Generating expressions")
        expr_list = self._generate_expressions()
        log.info(f"Expressions: {len(expr_list)} generated")

        # Step 7: Physics
        log.step(7, self.TOTAL_STEPS, "Building physics")
        self._physics3 = self._generate_physics(layers)

        # Step 8: Export
        for side in ("L", "R"):
            thigh, calf = f"thigh_{side}", f"calf_{side}"
            if thigh in layers and calf in layers:
                layers[thigh], layers[calf] = prepare_knee_overlap(
                    layers[thigh], layers[calf])
        for key, source in marks.items():
            layers[key] = soften_feature_margin(source, layers[key])
        log.step(8, self.TOTAL_STEPS, "Exporting model3.json")
        builder_result = {
            "layers": layers,
            "meshes": self._meshes,
            "uv_data": self._uv_data,
            "bone_tree": self._bone_tree,
            "bone_positions": self._bone_positions,
            "deformer_tree": self._deformer_tree,
            "parameters": param_defs,
            "expressions": expr_list,
            "physics3": self._physics3,
            "layer_opacity": dict(layer_opacity or {}),
            "joints": self._joints,
            "layer_order": list(layer_order) if layer_order is not None else None,
        }
        export_result = self.exporter.export(
            builder_result=builder_result,
            output_dir=str(self.output_dir),
            character_name=self.character_name,
            # motion 不在这里生成：导出期只有编译前的可驱动集合，看不见 warp
            # 变形器的参数带（实测 singer 包 27 个可驱动参数只排了 1 条曲线）。
            # 现在由第 8b 步 compile_export_moc3 按权威集合生成，且生成在
            # motion 验收之前 —— 验收对象等于交付物。
        )

        # Step 8b: Compile real moc3 and gate it on official Core acceptance
        log.step(8, self.TOTAL_STEPS, "Compiling moc3")
        from live2d_builder.exporter.moc3_pipeline import (
            compile_export_moc3,
            resolve_membership,
            summarize_for_meta,
        )
        if studio_bindings:
            builder_result["studio_bindings"] = studio_bindings
        moc3_result = compile_export_moc3(
            builder_result=builder_result,
            atlas_uvs=export_result.get("atlas_uvs", {}),
            output_dir=str(self.output_dir),
            character_name=self.character_name,
        )
        self._moc3_result = moc3_result
        if not moc3_result["moc3_written"]:
            log.error(f"moc3 编译失败: {moc3_result['blocker']}")
        elif not moc3_result.get("runtime_ready"):
            # moc3_written 只说明字节落盘了；runtime_ready 才是官方 Cubism Core 的
            # 验收结论。以下四种情形 moc3_written 都为 True，但只有最后一种是成功：
            # 内核一致性失败 / motion 不播 / physics 不通过 / 存在未编译变形器。
            # 早先这里只看 moc3_written，于是 blocker 被静默丢弃，随后无条件打
            # 「Built ...」——「被内核拒绝的产物 + 日志全是 OK」正是这样产生的。
            log.error(
                f"moc3 未通过官方内核验收: {moc3_result.get('blocker') or '未知原因'}")
        elif moc3_result["dropped"]:
            log.warning(f"moc3 已写出但存在未编译特性: {moc3_result['dropped']}")

        # Step 9: Validate
        log.step(9, self.TOTAL_STEPS, "Validating model")
        validation = self.validator.validate_all(str(self.output_dir))
        compatibility = self.validator.check_cubism_compatibility(str(self.output_dir))

        elapsed = time.time() - t0
        log.section("Build complete")
        cn = self.character_name
        nm = len(self._meshes)
        ne = len(expr_list)
        vv = validation["valid"]
        if moc3_result.get("runtime_ready"):
            log.success(f"Built '{cn}' in {elapsed:.1f}s — meshes: {nm}, expressions: {ne}, valid: {vv}")
        else:
            # 「禁止虚假成功」（stage_events.py 的诚实性规则）：未通过内核验收不得打
            # success 行，否则日志里只剩 OK，故障现场无从追查。
            log.error(
                f"Built '{cn}' 但不可部署 —— meshes: {nm}, expressions: {ne}, "
                f"valid: {vv}; blocker: {moc3_result.get('blocker') or '未知原因'}")

        # parameter_count 以**产出的 model3.json** 为准：param_defs 只是调用方
        # 声明的参数（实测 4），绑定阶段会按标准参数表补齐（实测 34）。两边不
        # 一致时验收页会显示「4 个参数」，而模型里明明有 34 个。
        exported_param_count = 0
        try:
            with open(export_result["model3_json"], encoding="utf-8") as fh:
                exported_param_count = len(json.load(fh).get("Parameters") or [])
        except (OSError, TypeError, ValueError) as exc:
            log.warning(f"读取 model3.json 参数数量失败，退回声明数: {exc}")

        # 有网格却没挂任何变形器的层：拨参数时它不随周围部件一起动。归属以 moc3
        # 装配用的同一份 resolve_membership 为准，不留第二套规则。
        bound_layers = resolve_membership(
            list((self._deformer_tree or {}).get("deformers") or []),
            self._meshes.keys())
        unbound_layers = sorted(n for n in self._meshes if n not in bound_layers)
        if unbound_layers:
            log.warning(f"以下图层有网格但未挂任何变形器：{unbound_layers}")

        # Save a build metadata file
        meta = {
            "character_name": self.character_name,
            "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "elapsed_seconds": round(elapsed, 2),
            "layer_count": len(layers),
            "mesh_count": len(self._meshes),
            # 有层却没有网格 = 成品缺一块 + model3.json 的 Parts 悬空引用。
            # 以前只有 debug 行，验收页看不出来。
            "mesh_skipped_layers": list(getattr(self, "_mesh_skipped", [])),
            # 可见但不在网格内的像素（-1 = 未检查）；>0 的层在成片上是透明斑点。
            "mesh_uncovered_pixels": {
                name: n for name, n in sorted(self._mesh_uncovered.items()) if n != 0
            },
            "mesh_quality": {name: mesh["quality"] for name, mesh in self._meshes.items()},
            "dynamic_mesh_audit": moc3_result.get("dynamic_mesh_audit"),
            "shoulder_caps": shoulder_caps,
            "reattached_sleeve_pixels": slivers,
            "accessory_follows_garment": self._garment_accessory,
            "unbound_mesh_layers": unbound_layers,
            "expression_count": len(expr_list),
            "parameter_count": exported_param_count or len(param_defs),
            "validation_valid": validation["valid"],
            "validation_errors": validation["errors"],
            "runtime_ready": bool(moc3_result.get("runtime_ready")),
            # 布尔值单独保留给旧消费者；status/notes 说明 false 的真实含义
            # （not_applicable / unverified / unsupported），避免和 runtime_ready
            # 被误读成互相矛盾。
            "compatibility": {
                k: v["compatible"] for k, v in compatibility.items()
            },
            "compatibility_status": {
                k: v.get("status", "unknown") for k, v in compatibility.items()
            },
            "compatibility_notes": {
                k: list(v.get("notes") or []) for k, v in compatibility.items()
            },
            "output_dir": str(self.output_dir),
            "model3_json": export_result["model3_json"],
            "moc3": summarize_for_meta(moc3_result),
        }
        if self.spine_postprocess:
            meta["postprocess"] = {"enabled": True, "rgb_padding": 6,
                                   "texture_alpha_mode": "straight"}
        meta_path = self.output_dir / "build_meta.json"
        meta_path.write_text(
            json.dumps(meta, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

        # Save mesh guide (backward compatible with old pipeline)
        mesh_guide = self._write_mesh_guide()

        return {
            **export_result,
            "meshes": self._meshes,
            "uv_data": self._uv_data,
            "bone_tree": self._bone_tree,
            "deformers": self._deformer_tree,
            "parameters": param_defs,
            "expressions": expr_list,
            "physics3": self._physics3,
            "validation": validation,
            "compatibility": compatibility,
            "moc3": summarize_for_meta(moc3_result),
            "joints": self._joints,
            "mesh_guide": str(mesh_guide),
            "build_meta": str(meta_path),
            "elapsed_seconds": round(elapsed, 2),
        }

    # ------------------------------------------------------------------
    # Pipeline stages
    # ------------------------------------------------------------------

    def _generate_meshes(self, layers: Dict[str, Image.Image], density_scales=None) -> Dict[str, Dict]:
        """Generate a Delaunay mesh per non-empty layer.

        Uses the combined contour+grid mesh for best quality on organic
        character shapes.

        例外：**静止不可见**的淡入层（腮红/眼泪，``layer_opacity == 0``）用覆盖
        整个 alpha 包围盒的规则网格。它们的形状就是一整片柔和渐变，轮廓采样会把
        渐变外圈当成噪声丢掉——实测腮红层 618 px 却连网格都没生成、眼泪层
        28x11 的渐变只被 10x5 的小块覆盖。
        """
        meshes: Dict[str, Dict] = {}
        # 被跳过的层必须留痕：它们会从 meshes.json / moc3 里消失，但贴图与
        # model3.json 的 Parts 仍会引用它（实测 skirt_hem_L 24→23 层、悬空引用，
        # 而日志只有 debug 行）。这里改成 warning + 进 build_meta。
        skipped: List[str] = []
        for name, layer in layers.items():
            if not isinstance(layer, Image.Image):
                log.warning(f"Skipping non-image layer: {name}")
                skipped.append(f"{name}(非图像图层)")
                continue
            try:
                scale = (density_scales or {}).get(name, 1.)
                if self._layer_opacity.get(name, 1.0) <= 0.0:
                    mesh = self._patch_mesh(layer, scale)
                else:
                    # Densify expressive features at their native pixel scale.
                    fine = name.lower().startswith(("eye", "iris", "irides", "mouth", "lip", "brow"))
                    step = self.mesh_gen.internal_spacing
                    edge = self.mesh_gen.contour_spacing
                    # Small palms otherwise collapse into the six-vertex box
                    # fallback. Sample their outline and wrist at local scale.
                    hand = name.lower().startswith(("hand_", "palm_"))
                    bounds = layer.getbbox() if fine or hand else None
                    if bounds:
                        left, top, right, bottom = bounds
                        divisions = 7 if hand else 10
                        step = min(step, max(3, max(right - left, bottom - top) // divisions))
                        edge = min(edge, max(2, step//2))
                    if scale != 1.:
                        step = max(2, round(step / scale))
                        edge = max(1, round(edge / scale))
                    mesh = self.mesh_gen.generate_combined_mesh(
                        layer,
                        grid_spacing=step,
                        contour_spacing=edge,
                        layer_name=name,
                        joints=self._joint_positions,
                    )
                if len(mesh["vertices"]) < 3 or len(mesh["indices"]) == 0:
                    # 轮廓网格失败（细长/极薄/低对比的层常见）时退回铺满 alpha
                    # 包围盒的规则网格 —— 比整层消失好：后者会在成品上留一个洞，
                    # 而且模型与贴图清单对不上。
                    fallback = self._patch_mesh(layer, scale)
                    if len(fallback["vertices"]) >= 3 and len(fallback["indices"]) > 0:
                        mesh = fallback
                        log.warning(
                            f"图层 '{name}' 的轮廓网格退化，已退回包围盒规则网格")
                if len(mesh["vertices"]) >= 3 and len(mesh["indices"]) > 0:
                    meshes[name] = mesh
                    nv = len(mesh["vertices"])
                    nt = len(mesh["indices"])
                    uncovered = self._count_uncovered(name, layer, mesh)
                    self._mesh_uncovered[name] = uncovered
                    mesh["quality"] = MeshGenerator.topology_report(mesh, uncovered)
                    log.debug(
                        f"Mesh '{name}': {nv} verts, {nt} tris, uncovered: {uncovered}")
                else:
                    log.warning(f"图层 '{name}' 没有可用网格，已跳过（成片上会缺这一层）")
                    skipped.append(f"{name}(无可生成网格)")
            except Exception as exc:
                log.error(f"Failed to generate mesh for '{name}': {exc}")
                skipped.append(f"{name}({exc})")

        self._mesh_skipped = skipped
        log.info(f"Generated meshes for {len(meshes)}/{len(layers)} layers")
        if skipped:
            log.warning(f"以下图层未生成网格：{skipped}")
        return meshes

    def _count_uncovered(self, name: str, layer: Image.Image, mesh: Dict) -> int:
        """可见像素里不在任何三角形内的数量；全覆盖关闭时不检查（记 -1）。"""
        if not self.mesh_full_coverage:
            return -1
        try:
            uncovered = int(self.mesh_gen.uncovered_count(mesh, layer))
        except Exception as exc:
            log.warning(f"图层 '{name}' 的网格覆盖检查失败（不影响导出）: {exc}")
            return -1
        if uncovered > 0:
            log.warning(
                f"图层 '{name}' 仍有 {uncovered} 个可见像素不在网格内（成片上是透明斑点）")
        return uncovered

    #: 淡入层网格的密度（列数 x 行数）。它们只是柔和渐变，不需要跟着轮廓走；
    #: 网格必须**铺满** alpha 包围盒，否则渐变外圈不会被画出来。
    PATCH_GRID_COLS = 4
    PATCH_GRID_ROWS = 3

    def _patch_mesh(self, layer: Image.Image, scale: float = 1.) -> Dict:
        """覆盖 alpha 包围盒的规则网格（不做轮廓裁剪，也不做 mask 剔除）。"""
        arr = np.array(layer.convert("RGBA"))
        alpha = arr[..., 3]
        h, w = alpha.shape
        ys, xs = np.nonzero(alpha > 0)
        if len(xs) == 0:
            return {"vertices": [], "vertices_norm": [], "indices": [],
                    "width": w, "height": h}
        x0, x1 = float(xs.min()), float(xs.max()) + 1.0
        y0, y1 = float(ys.min()), float(ys.max()) + 1.0
        cols, rows = round(self.PATCH_GRID_COLS * scale), round(self.PATCH_GRID_ROWS * scale)

        vertices: List[List[float]] = []
        for r in range(rows + 1):
            for c in range(cols + 1):
                vertices.append([
                    x0 + (x1 - x0) * c / cols,
                    y0 + (y1 - y0) * r / rows,
                ])
        indices: List[List[int]] = []
        stride = cols + 1
        for r in range(rows):
            for c in range(cols):
                i0 = r * stride + c
                i1, i2 = i0 + 1, i0 + stride
                i3 = i2 + 1
                indices.append([i0, i1, i3])
                indices.append([i0, i3, i2])
        return {
            "vertices": vertices,
            "vertices_norm": [[x / w, y / h] for x, y in vertices],
            "indices": indices,
            "width": w,
            "height": h,
        }

    def _layout_uvs(
        self,
        meshes: Dict[str, Dict],
        atlas: Dict[str, Any],
        content_boxes: Optional[Dict[str, Tuple[int, int, int, int]]] = None,
    ) -> Dict[str, Dict]:
        """Pack meshes into the texture atlas and compute UV coordinates."""
        if not meshes:
            return {}
        result = self.uv_unwrapper.pack_meshes(meshes, content_boxes=content_boxes)
        layout = self.uv_unwrapper.get_atlas_layout()
        npages = layout["counts"]["pages"]
        util = layout["counts"]["utilisation"] * 100
        log.info(f"UV layout: {npages} page(s), utilisation {util:.1f}%")
        return result["uvs"]

    @staticmethod
    def _bbox_of(image: Image.Image) -> Optional[Tuple[float, float, float, float]]:
        arr = np.asarray(image.convert("RGBA"))
        ys, xs = np.nonzero(arr[..., 3] > 16)
        if xs.size == 0:
            return None
        return float(xs.min()), float(ys.min()), float(xs.max()), float(ys.max())

    @classmethod
    def _anatomical_joint_positions(
        cls,
        layers: Dict[str, Image.Image],
    ) -> Dict[str, Tuple[float, float]]:
        """Derive anatomical limb joint pivots from layer alpha bboxes.

        Replaces layer-centroid fallbacks (which put shoulders mid-bicep, hips
        mid-thigh, and knees at the ankle when sock_* overwrote Calf_*).
        Manifest-verified elbow pivots are merged *after* this call so explicit
        evidence always wins.
        """
        boxes: Dict[str, Tuple[float, float, float, float]] = {}
        for name, img in layers.items():
            box = cls._bbox_of(img)
            if box is not None:
                boxes[name] = box

        def _first(*names: str) -> Optional[Tuple[float, float, float, float]]:
            for n in names:
                if n in boxes:
                    return boxes[n]
            return None

        mid_box = _first("clothes_top", "torso", "face", "neck")
        if mid_box is not None:
            mid_x = (mid_box[0] + mid_box[2]) / 2.0
        elif boxes:
            mid_x = (
                min(b[0] for b in boxes.values()) + max(b[2] for b in boxes.values())
            ) / 2.0
        else:
            return {}

        def _band_center_x(names: Tuple[str, ...], y_center: float, half_h: int = 8) -> Optional[float]:
            for nm in names:
                img = layers.get(nm)
                if img is None:
                    continue
                arr = np.asarray(img.convert("RGBA"))
                h = arr.shape[0]
                r0 = max(0, int(round(y_center)) - half_h)
                r1 = min(h, int(round(y_center)) + half_h + 1)
                if r1 <= r0:
                    continue
                _ys, xs = np.nonzero(arr[r0:r1, :, 3] > 16)
                if xs.size > 0:
                    return float(np.median(xs))
            return None

        out: Dict[str, Tuple[float, float]] = {}

        # 头部 / 颈部 / 腰部 / 裙腰枢轴：按真实解剖交界（而非质心/裙边底缘）定位。
        face_box = _first("face", "face_base")
        neck_box = _first("neck")
        torso_box = _first("clothes_top", "torso", "body")
        skirt_box = _first("clothes_bottom", "skirt", "skirt_body", "bottomwear")
        if neck_box is not None:
            nx0, ny0, nx1, ny1 = neck_box
            if face_box is not None:
                fx0, fy0, fx1, fy1 = face_box
                ny0 = max(ny0, fy0 + 0.78 * max(1.0, fy1 - fy0))
                if ny1 <= ny0:
                    ny1 = ny0 + 0.16 * max(1.0, fy1 - fy0)
            ncx = (nx0 + nx1) / 2.0
            out["Neck"] = (ncx, ny0 + 0.72 * max(1.0, ny1 - ny0))
            out["Head"] = (ncx, ny0 + 0.25 * max(1.0, ny1 - ny0))
        elif face_box is not None:
            fx0, fy0, fx1, fy1 = face_box
            fcx = (fx0 + fx1) / 2.0
            fh = max(1.0, fy1 - fy0)
            out["Head"] = (fcx, fy1 + 0.04 * fh)
            neck_y = (
                (fy1 + torso_box[1]) / 2.0
                if torso_box is not None and torso_box[1] > fy1
                else fy1 + 0.16 * fh
            )
            out["Neck"] = (fcx, neck_y)

        if torso_box is not None:
            tx0, ty0, tx1, ty1 = torso_box
            out["Chest"] = ((tx0 + tx1) / 2.0, ty0 + 0.42 * max(1.0, ty1 - ty0))
            out["Waist"] = ((tx0 + tx1) / 2.0, ty1)
            out["Body"] = ((tx0 + tx1) / 2.0, ty1)
        if skirt_box is not None:
            sk0, sy0, sk1, sy1 = skirt_box
            # 裙摆枢轴钉在腰线（顶边下 8%），绝不落到脚踝/裙边质心
            out["Skirt"] = ((sk0 + sk1) / 2.0, sy0 + 0.08 * max(1.0, sy1 - sy0))
            if "Waist" not in out:
                out["Waist"] = ((sk0 + sk1) / 2.0, sy0)
                out["Body"] = ((sk0 + sk1) / 2.0, sy0)

        # 五官锚点枢轴：让 face 网格自动围绕双眼、鼻、嘴布设解剖特征环
        for bone_key, candidates in (
            ("Eye_L", ("eyewhite_left", "eye_white_L", "eyelid_left", "eyes_left")),
            ("Eye_R", ("eyewhite_right", "eye_white_R", "eyelid_right", "eyes_right")),
            ("Mouth", ("mouth", "lip_upper", "lip_lower", "mouth_cavity")),
            ("Nose", ("nose",)),
        ):
            fbox = _first(*candidates)
            if fbox is not None:
                out[bone_key] = ((fbox[0] + fbox[2]) / 2.0, (fbox[1] + fbox[3]) / 2.0)

        for side in ("L", "R"):
            upper_arm = _first(f"arm_upper_{side}", f"arm_{side}")
            lower_arm = _first(f"arm_lower_{side}", f"forearm_{side}")
            if upper_arm is not None:
                x0, y0, x1, y1 = upper_arm
                aw = max(1.0, x1 - x0)
                ah = max(1.0, y1 - y0)
                cx = (x0 + x1) / 2.0
                # Inner shoulder edge closest to torso midline, centered in shoulder ball
                sx = (x0 + 0.30 * aw) if cx >= mid_x else (x1 - 0.30 * aw)
                sy = y0 + 0.14 * ah
                out[f"ArmBack_{side}"] = (sx, sy)

            if upper_arm is not None and lower_arm is not None:
                ux0, _uy0, ux1, uy1 = upper_arm
                lx0, ly0, lx1, _ly1 = lower_arm
                # When arm_upper carries a semicircular elbow ball overlapping arm_lower,
                # arm_lower's top edge is the exact ball center; otherwise take seam midpoint.
                ey = ly0 if (uy1 - ly0) > 4.0 else (uy1 + ly0) / 2.0
                ex = _band_center_x((f"arm_lower_{side}", f"forearm_{side}"), ey, 6)
                if ex is None:
                    ex = ((ux0 + ux1) / 2.0 + (lx0 + lx1) / 2.0) / 2.0
                # A lateral sleeve shares a vertical strip across the
                # elbow. The upper edge is not the center of that joint.
                if (min(uy1, _ly1) - max(_uy0, ly0) > .65 * max(uy1-_uy0, _ly1-ly0)
                        and f"arm_upper_{side}" in layers and f"arm_lower_{side}" in layers):
                    u, l = (np.asarray(layers[f"arm_{part}_{side}"].getchannel("A")) > 127
                            for part in ("upper", "lower"))
                    ys, xs = np.nonzero(u & l)
                    if len(xs) > 40 and np.ptp(ys) > 2 * max(1, np.ptp(xs)):
                        ex, ey = float(np.median(xs)), float(np.median(ys))
                        out[f"ArmBack_{side}"] = (sx, y0 + .35 * ah)
                # An already bent arm may have its wrist above the elbow.
                # This also works when reopening bare PNGs without joint metadata.
                if all(f"{part}_{side}" in layers for part in ("arm_upper","arm_lower","hand")):
                    from core.segment_engine.joint_seam import raised_elbow
                    contact = raised_elbow(*(np.asarray(layers[f"{part}_{side}"].getchannel("A"))>127
                                             for part in ("arm_upper","arm_lower","hand")))
                    if contact is not None:
                        (ex,ey),_ = contact
                out[f"ForearmBack_{side}"] = (ex, ey)
            elif lower_arm is not None:
                lx0, ly0, lx1, ly1 = lower_arm
                out[f"ForearmBack_{side}"] = ((lx0 + lx1) / 2.0, ly0 + 0.08 * (ly1 - ly0))

            thigh = _first(f"thigh_{side}", f"leg_upper_{side}", f"leg_{side}")
            calf = _first(f"calf_{side}", f"leg_lower_{side}")
            sock = _first(f"sock_{side}", f"stocking_{side}", f"boot_{side}", f"shoes_{side}", f"foot_{side}")
            if thigh is not None:
                tx0, ty0, tx1, ty1 = thigh
                # Hip socket tucked inside upper thigh/hip extension under the skirt
                hip_y = ty0 + 0.12 * max(1.0, ty1 - ty0)
                if "waist" in layers:
                    # A trouser cut has no long skirt hiding its top edge.
                    hip_y = ty0 + 0.035 * max(1., ty1 - ty0)
                out[f"Leg_{side}"] = ((tx0 + tx1) / 2.0, hip_y)

            if thigh is not None and calf is not None:
                tx0, _ty0, tx1, ty1 = thigh
                cx0, cy0, cx1, _cy1 = calf
                # When thigh carries a knee ball overlapping calf, calf's top edge is the ball center.
                ky = cy0 if (ty1 - cy0) > 4.0 else (ty1 + cy0) / 2.0
                kx = _band_center_x((f"calf_{side}", f"leg_lower_{side}"), ky, 8)
                if kx is None:
                    kx = ((tx0 + tx1) / 2.0 + (cx0 + cx1) / 2.0) / 2.0
                if f"Leg_{side}" in out and ky < out[f"Leg_{side}"][1] + 4.0:
                    ky = max(out[f"Leg_{side}"][1] + 4.0, (ty1 + cy0) / 2.0)
                out[f"Calf_{side}"] = (kx, ky)
            elif calf is not None:
                cx0, cy0, cx1, cy1 = calf
                out[f"Calf_{side}"] = ((cx0 + cx1) / 2.0, cy0 + 0.08 * max(1.0, cy1 - cy0))

            ankle_y_floor = max(
                out[f"Calf_{side}"][1] + 4.0 if f"Calf_{side}" in out else 0.0,
                out[f"Leg_{side}"][1] + 8.0 if f"Leg_{side}" in out else 0.0,
            )
            if calf is not None:
                cx0, _cy0, cx1, cy1 = calf
                out[f"Foot_{side}"] = ((cx0 + cx1) / 2.0, max(cy1, ankle_y_floor))
            elif sock is not None:
                sx0, sy0, sx1, sy1 = sock
                fy = sy0 + 0.10 * max(1.0, sy1 - sy0)
                if fy < ankle_y_floor:
                    fy = max(sy1 - 0.10 * max(1.0, sy1 - sy0), ankle_y_floor)
                out[f"Foot_{side}"] = ((sx0 + sx1) / 2.0, fy)
            elif thigh is not None:
                tx0, _ty0, tx1, ty1 = thigh
                out[f"Foot_{side}"] = ((tx0 + tx1) / 2.0, max(ty1, ankle_y_floor))

        return out

    @staticmethod
    def _elbow_joint_positions(
        joints: Optional[Dict[str, Dict[str, Any]]],
        available_layers: Optional[object] = None,
    ) -> Dict[str, Tuple[float, float]]:
        """从共享证据解析结果生成前臂骨骼覆盖。"""
        states = resolve_elbow_joints(
            joints, available_layers=available_layers)
        return {
            f"ForearmBack_{side}": state["pivot"]
            for side, state in states.items()
            if state["enabled"] and state["pivot"] is not None
        }

    def _build_bones(
        self,
        layers: Dict[str, Image.Image],
        centroids: Dict[str, Tuple[float, float]],
    ) -> Dict[str, Any]:
        """Build the 32-bone hierarchy adapting to available layer groups."""
        return self.bones.build(
            list(layers.keys()),
            centroids=centroids,
            joint_positions=self._joint_positions,
        )

    def _assign_bone_weights(self) -> None:
        """Attach per-vertex skinning weights to every generated mesh.

        Fail-open: any problem (missing bone tree, degenerate mesh) leaves
        the mesh without weights rather than aborting the build, so the
        exported model3.json remains loadable.
        """
        try:
            if not self._meshes or not self._bone_tree:
                return
            # 与 _build_bones 同一套质心和显式肘点；两处不能各算一份，
            # 否则骨骼树的旋转中心与蒙皮权重使用的枢轴会错开。
            bone_positions = self.bones.get_bone_positions(
                self._centroids or {},
                joint_positions=self._joint_positions,
            )
            # 留给导出阶段用：骨骼枢轴是烘焙参数旋转键形所必需的
            self._bone_positions = bone_positions
            assignments = self._bone_tree.get("layer_assignments", {})
            weighted = 0
            for name, mesh in self._meshes.items():
                try:
                    # 兜底必须与 BoneHierarchy.build 的默认一致：以前这里写 "Head"、
                    # build 里写 "Face"，两处不同，未命中的层到底跟谁走取决于
                    # 走到哪个分支。两者现在统一到 DEFAULT_BONE（躯干）。
                    assigned = assignments.get(name) or BoneHierarchy.DEFAULT_BONE
                    parent = BoneHierarchy.STANDARD_BONES.get(assigned, {}).get("parent")
                    mesh["weights"] = self.mesh_gen.compute_bone_weights(
                        mesh, bone_positions, assigned, parent
                    )
                    mesh["weights"] = MeshGenerator.constrain_weights(
                        mesh, mesh["weights"], name, bone_positions)
                    rows = np.asarray(mesh["weights"]["weights"], dtype=float)
                    expected = (len(mesh["vertices"]), len(mesh["weights"]["bone_names"]))
                    if rows.shape != expected or not rows.size:
                        mesh["quality"]["invalid_weights"] = len(mesh["vertices"])
                    else:
                        invalid = (~np.isfinite(rows).all(1) | (rows<0).any(1) |
                                   (abs(rows.sum(1)-1.) > 1e-5))
                        mesh.setdefault("quality", {})["invalid_weights"] = int(invalid.sum())
                    if mesh["weights"].get("bone_names"):
                        weighted += 1
                except Exception as exc:
                    log.debug(f"Skinning weights skipped for '{name}': {exc}")
            if weighted:
                log.info(f"蒙皮权重已分配: {weighted}/{len(self._meshes)} 个网格，"
                         f"骨骼枢轴 {len(bone_positions)} 个")
        except Exception as exc:
            log.warning(f"Bone weight assignment failed (non-fatal): {exc}")

    def _setup_deformers(
        self,
        bone_tree: Dict[str, Any],
        meshes: Dict[str, Dict],
        layer_names: List[str],
    ) -> Dict[str, Any]:
        """Create warp/rotation deformers for hair, body, and eyes."""
        return self.deformers.build(
            bone_tree,
            meshes,
            layer_names=layer_names,
            joints=self._joints,
        )

    def _setup_parameters(self) -> Dict[str, Any]:
        """Return the standard parameter set (28 Cubism4 params + 2 custom)."""
        defaults = self.params.get_default_values()
        cubism_params = self.params.export_cubism_params()
        blendshapes = self.params.get_blendshapes()
        return {
            "defaults": defaults,
            "cubism_params": cubism_params,
            "blendshapes": blendshapes,
            "count": len(self.params),
        }

    def _generate_expressions(self) -> List[Dict[str, Any]]:
        """Generate all 28 standard expressions."""
        return self.expressions.build_all()

    def _generate_physics(self, layers: Dict[str, Image.Image]) -> Dict[str, Any]:
        """Build 60fps tapered physics3.json configuration for hair, body, breath, etc."""
        hair_layers = [n for n in layers if matches_keywords(n, HAIR_KEYWORDS)]
        skirt_layers = [n for n in layers if is_skirt_layer(n)]
        accessory_layers = [n for n in layers if matches_keywords(n, ACCESSORY_KEYWORDS)]
        has_ears = any(matches_keywords(n, ANIMAL_EAR_KEYWORDS) for n in layers)
        has_tail = any(matches_keywords(n, TAIL_KEYWORDS) for n in layers)

        layer_heights: Dict[str, float] = {}
        for name, img in layers.items():
            if isinstance(img, Image.Image):
                box = self._bbox_of(img)
                if box is not None:
                    layer_heights[name] = max(1.0, float(box[3] - box[1]))

        self.physics.reset()
        if hair_layers:
            self.physics.build_hair_physics(hair_layers, layer_heights=layer_heights)
        self.physics.build_body_physics()
        self.physics.build_breathing_physics()
        if skirt_layers:
            self.physics.build_skirt_physics(skirt_layers, layer_heights=layer_heights)
        if accessory_layers:
            if self._garment_accessory:
                self.physics.build_accessory_physics(accessory_layers, garment=True)
            else:
                self.physics.build_accessory_physics(accessory_layers)
        if "scarf_drape" in layers:
            self.physics.build_accessory_physics(["scarf_drape"], scarf=True)
        self.physics.build_ear_tail_physics(has_ears, has_tail)

        return self.physics.to_physics3_json()

    # ------------------------------------------------------------------
    # Packaging
    # ------------------------------------------------------------------

    def export_cubism_package(self) -> str:
        """Create a zip package with all model files and the import guide.

        Returns:
            Absolute path to the created .zip file.

        Raises:
            RuntimeError: 构建产物未通过官方 Cubism Core 验收。被内核拒绝的模型
                不许进包 —— 否则用户拿到的 zip 里装着一个运行时加载不了的 moc3。
        """
        if not (self._moc3_result or {}).get("runtime_ready"):
            blocker = (self._moc3_result or {}).get("blocker") or "构建尚未产生通过验收的 moc3"
            raise RuntimeError(f"拒绝打包未通过官方内核验收的产物: {blocker}")
        return self.exporter.package_model(
            output_dir=str(self.output_dir),
            character_name=self.character_name,
        )

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _compute_centroids(
        layers: Dict[str, Image.Image],
    ) -> Dict[str, Tuple[float, float]]:
        """Compute alpha-weighted centroids for each layer."""
        centroids: Dict[str, Tuple[float, float]] = {}
        for name, img in layers.items():
            # 垫底层是整身，质心落在人物正中。质心会被用来定骨骼枢轴，算进去
            # 会把躯干骨骼的支点挪到全身中心，现有层的绑定全跟着变。
            if name == LayerComposer.UNDERLAY_LAYER:
                continue
            if img.mode != "RGBA":
                img = img.convert("RGBA")
            arr = np.array(img)
            alpha = arr[:, :, 3]
            mask = alpha > 128
            if mask.sum() == 0:
                continue
            ys, xs = np.where(mask)
            centroids[name] = (float(xs.mean()), float(ys.mean()))
        return centroids

    def _write_mesh_guide(self) -> Path:
        """Write a per-layer mesh metadata JSON guide."""
        guide_path = self.output_dir / "mesh_guide.json"
        meta = {
            name: {
                "vertex_count": int(len(mesh["vertices"])),
                "triangle_count": int(len(mesh["indices"])),
                "width": int(mesh.get("width", 0)),
                "height": int(mesh.get("height", 0)),
            }
            for name, mesh in self._meshes.items()
        }
        guide_path.write_text(
            json.dumps(meta, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return guide_path


# ======================================================================
# Backward-compatible alias (matches the original API)
# ======================================================================

class RiggingPipeline:
    """Compatibility wrapper around :class:`Live2DBuilder`.

    Keeps the old ``run(layers, output_dir, character_name)`` interface
    so existing callers don't break.
    """

    def __init__(self) -> None:
        self.mesh_generator = MeshGenerator()
        self.deformer_hierarchy = DeformerHierarchy()
        self.parameters = ParameterSet()

    def run(
        self,
        layers: Dict[str, Image.Image],
        output_dir: str,
        character_name: str = "character",
        layer_opacity: Optional[Dict[str, float]] = None,
        joints: Optional[Dict[str, Dict]] = None,
        spine_postprocess: bool = False,
    ) -> Dict[str, Any]:
        """Run the rigging pipeline (backward-compatible entry point)."""
        builder = Live2DBuilder(
            output_dir=output_dir,
            character_name=character_name,
            spine_postprocess=spine_postprocess,
        )
        result = builder.build(
            layers, layer_opacity=layer_opacity, joints=joints)
        return result
