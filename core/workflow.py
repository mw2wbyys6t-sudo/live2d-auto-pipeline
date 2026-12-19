#!/usr/bin/env python3
"""
Pygmalion Studio - Unified Workflow Engine (v0.10.0)

Full pipeline: Text-to-Image -> QA -> Optimize -> Layer -> PSD -> 52-layer mapping -> Pet

P0-3 FIX: Uses KMeansLayerer (v0.6) as default layerer.
P1-2 FIX: Cleans up temporary files on failure.
P1-4 FIX: Uses configurable timeout from config.
DEF-003: Seedream/ARK provider integrated.
DEF-004: 52-layer standard mapping with parameter/physics config.
DEF-007: Unified logging throughout.
v0.10.0:  Character consistency system, semantic segmentation, Live2D export.
"""

import os
import sys
import time
import shutil
import tempfile
from pathlib import Path
from typing import Optional, Dict, Any, Callable, List, Union, Tuple

from PIL import Image, ImageFilter
import numpy as np

from core.version import __version__, FULL_VERSION_STRING
from core.config import config
from core.logger import get_logger
from core.image_gen.router import ProviderRouter, get_router
from core.image_gen.registry import provider_choices
from core.segment_engine.kmeans import KMeansLayerer
from core.segment_engine.semantic import SemanticLayerer
from core.segment_engine.composer import LayerComposer
from core.segment_engine.layers52 import Layer52Generator
from core.segment_engine.part_identifier import PartIdentifier
from core.psd.creator import PSDCreator
from core.psd.validator import (
    PSDValidator,
    check_layer_order,
    read_psd_layer_order,
)
from drivers.desktop_pet.animator import DesktopPetAnimator
from core.qa.engine import QAEngine
from core.security import sanitize_prompt, validate_image_path
from core.image_gen.prompt_lang import detect_lang

log = get_logger("workflow")


def derive_deployment_status(
    rigging: Optional[Dict[str, Any]],
    layer_order_issues: Optional[List[Dict[str, Any]]] = None,
    layer_readiness: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """从 rigging 阶段结果推导部署结论（单一真相源）。

    只认 ``moc3.runtime_ready`` —— 那是官方 Cubism Core 的实测验收结论。
    「磁盘上有 .moc3」不算就绪：内核会在一致性 / motion 回放 / physics 回放
    任一处拒绝，而被拒绝的产物文件仍然躺在磁盘上。

    层序错位（FF-2）同样计入阻塞：内核接受只说明「能加载」，不说明「图层
    前后关系是对的」。层序错了，模型能用但画面层级是错的。

    Args:
        rigging: ``result["steps"]["rigging"]``，需带 ``moc3`` 摘要。
        layer_order_issues: ``check_layer_order`` 的返回；``None`` 表示未测量。
        layer_readiness: 分层清单的 readiness 摘要，键为 ``rig_ready`` /
            ``quality_ready`` / ``missing_required`` / ``manual_required`` /
            ``psd_success`` / ``psd_error``。``None`` 表示未测量（不据此判）。
            ``rig_ready=False``（缺件或必需部件需人工复核）与
            ``psd_success=False``（未交付真实 PSD）都会阻塞：内核接受一个
            层数不全的 moc3 不说明它可交付。

    Returns:
        ``runtime_verified`` / ``deployment_ready`` / ``artifact_type`` /
        ``deployment_blockers`` / ``rig_ready`` / ``quality_ready``。未就绪时
        blocker 逐字取自实测原因，不再是那句与内核结论无关的静态文案。
    """
    moc3 = (rigging or {}).get("moc3") or {}
    core_ready = bool(moc3.get("runtime_ready"))
    readiness = layer_readiness or {}

    blockers: List[str] = []
    if not core_ready:
        blockers.append(
            moc3.get("moc3_blocker")
            or "未产生 moc3 验收结论：构建未走到官方 Cubism Core 验收"
        )
    for issue in (layer_order_issues or []):
        blockers.append(
            issue.get("message") or f"层序错位: {issue.get('layer')}")
    if readiness.get("rig_ready") is False:
        blocked_parts = (readiness.get("missing_required")
                         or readiness.get("manual_required") or [])
        detail = f"（{'、'.join(map(str, blocked_parts))}）" if blocked_parts else ""
        blockers.append(f"分层未达到 rig_ready{detail}")
    if readiness.get("psd_success") is False:
        blockers.append(
            "PSD 未成功写出：" + (readiness.get("psd_error") or "原因未知"))

    ready = core_ready and not blockers
    return {
        "runtime_verified": ready,
        "deployment_ready": ready,
        "artifact_type": "deployable_model" if ready else "preparation_bundle",
        "deployment_blockers": blockers,
        # readiness 单独暴露：让调用方能区分「能部署」与「高质量」。
        "rig_ready": readiness.get("rig_ready"),
        "quality_ready": readiness.get("quality_ready"),
    }


#: 语义识别给出的「无法判定」标记。落到层名上等于没有语义。
_UNKNOWN_PART_NAMES = frozenset({"unknown", "unclassified", "未分类", ""})


def _rigging_layer_key(info: Dict[str, Any]) -> str:
    """绑定用的层键：优先语义部件名。

    绑定（骨骼绑定 / 变形器 / 参数键形）完全按**层名**解析：
    ``live2d_builder`` 的 ``LAYER_BONE_MAP`` 认 ``hair_back`` / ``eye_left``，
    ``DeformerHierarchy`` 的 targets 认 ``hair_front`` / ``eyeball_l``。

    语义分层路径的层名本来就是这些名字，所以绑定本来就是对的；
    但 **K-means 回退路径**的层名是 ``layer_000`` 这类通用序号名 ——
    语义识别算出来的部件名（``part_name_en``）没被回写到正式绑定输入，
    于是头发不绑 Hair_Back、眼睛不绑 Eye_L，参数键形整片失效，
    骨骼解析只能退到默认值或几何猜测。

    这里只做一件事：把**已识别出的语义部件名**用作层键；识别不出时保持
    原名（质心推断仍可兜底），绝不凭空编造名字。
    """
    name = str(info.get("name") or "").strip()
    semantic = str(info.get("part_name_en") or "").strip()
    if semantic and semantic.lower() not in _UNKNOWN_PART_NAMES:
        return semantic
    return name


class WorkflowEngine:
    """JSON-state-machine-based workflow engine.

    Pipeline states:
    1. idle -> generating -> qa_check -> optimizing -> layering -> psd_export -> mapping -> done
    Each state transition is logged and state is serializable.

    v0.10.0 additions:
    - character_consistency: lock generation to a CharacterCard
    - use_semantic_segmentation: use SemanticLayerer with KMeans fallback
    - export_live2d: invoke Live2DBuilder for model3 export
    """

    STATES = ["idle", "generating", "qa_check", "optimizing", "layering",
              "rigging", "psd_export", "mapping", "live2d_export", "pet_deploy", "done", "error"]

    def __init__(
        self,
        output_dir: Optional[str] = None,
        k_clusters: int = 12,
        provider: Optional[str] = None,
        width: int = 1024,
        height: int = 1024,
        character_consistency: Any = None,
        use_semantic_segmentation: bool = True,
        segmentation_backend: str = "auto",
        export_live2d: bool = False,
        image_model: str = "",
        lora: str = "",
        candidates: int = 1,
        normalize_canvas: bool = True,
        canvas_height: int = 0,
        spine_postprocess: bool = False,
        skeleton_evidence: Optional[Dict] = None,
        orphan_assign: bool = False,
        underlay: bool = False,
    ):
        """Initialize the workflow engine.

        Args:
            output_dir: Directory for output artifacts.
            k_clusters: Number of K-means clusters for fallback layering.
            provider: Image generation provider name.
            width: Output image width.
            height: Output image height.
            character_consistency: A CharacterCard instance or character_id
                string. If provided, the character's style prompt and
                negative prompt are merged into generation and the result
                is optionally saved back to the character.
            use_semantic_segmentation: If True, use SemanticLayerer
                (falls back to KMeans if model unavailable).
            export_live2d: If True, run Live2DBuilder to produce a
                model3.json scaffold.
        """
        self.output_dir = Path(output_dir or config.output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.k_clusters = k_clusters
        # "auto"/空字符串表示由 ProviderRouter 按优先级自动选择
        self.provider_name = None if provider in (None, "", "auto") else provider
        # 本地引擎的底模 / LoRA：留空即由 provider 自己决定（环境变量或自动挑选）。
        # 这两个值最终会出现在生成记录里，多模型并存时才解释得清"这张图谁画的"。
        self.image_model = (image_model or "").strip()
        self.lora = (lora or "").strip()
        # 多候选择优：1 = 关闭（默认）。上限 4，避免一次点击把免费额度刷光。
        self.candidates = max(1, min(int(candidates or 1), 4))
        # 生成后是否把图规范成「居中留边、目标画幅」的立绘画布。
        self.normalize_canvas = bool(normalize_canvas)
        self.width = width
        self.height = height
        # 4K 画布：>0 时把规范化后的立绘等比放大到该高度（宽度按原画幅比例推算）。
        # 生成侧受上游免费通道限制只有约 0.6MP，分层/PSD/moc3 的精细度取决于画布，
        # 所以这里用高质量重采样把画布抬到目标高度，而不是改请求尺寸。
        self.canvas_height = max(0, int(canvas_height or 0))
        self.spine_postprocess = bool(spine_postprocess)
        self.skeleton_evidence = skeleton_evidence
        # 分层「剩余像素归属」开关：把没有层认领的可见像素并入宿主层，默认关闭。
        self.orphan_assign = bool(orphan_assign)
        # 「通用垫底层」开关：在所有部件之下加一层整身底图，默认关闭。
        self.underlay = bool(underlay)
        self.use_semantic_segmentation = use_semantic_segmentation
        #: 传给 SemanticLayerer 的 model_type（"auto" / "isnet" / "self_split"
        #: / "rembg" / "custom"）。点名自定义模型时缺权重会抛 ModelUnavailable，
        #: workflow 以 error 收尾，而不是悄悄换算法。
        self.segmentation_backend = segmentation_backend or "auto"
        self.export_live2d = export_live2d

        # Character consistency (lazy loaded)
        self._character_card = None
        self._character_manager = None
        if character_consistency is not None:
            self._init_character_consistency(character_consistency)

        # Initialize components
        self.router = get_router(config)
        self.qa_engine = QAEngine()
        self.kmeans_layerer = KMeansLayerer(k_clusters=k_clusters)
        self.semantic_layerer = SemanticLayerer(
            model_type=self.segmentation_backend)
        self.layer_composer = LayerComposer()
        self.layer52_gen = Layer52Generator()
        self.psd_creator = PSDCreator()
        self.part_identifier = PartIdentifier()

        # Workflow state
        self.state = "idle"
        self._temp_files = []  # P1-2: track temp files for cleanup
        self._progress_cb: Optional[Callable[[str, str, float], None]] = None

    # ------------------------------------------------------------------
    # Character consistency helpers
    # ------------------------------------------------------------------

    def _init_character_consistency(self, character_consistency: Any) -> None:
        """Resolve a CharacterCard or character_id into self._character_card."""
        from core.character.card import CharacterCard
        from core.character.manager import CharacterManager

        if isinstance(character_consistency, CharacterCard):
            self._character_card = character_consistency
            return

        if isinstance(character_consistency, str):
            # character_id string - lazy load on first run
            self._character_manager = CharacterManager()
            try:
                self._character_card = self._character_manager.load_character(character_consistency)
                log.info(f"Character consistency loaded: {self._character_card.name}")
            except FileNotFoundError:
                log.warning(f"Character not found: {character_consistency}, creating new")
                self._character_card = self._character_manager.create_character(
                    name=character_consistency
                )

    @property
    def character_card(self) -> Any:
        """Return the current CharacterCard, or None."""
        return self._character_card

    def set_progress_callback(self, cb: Callable[[str, str, float], None]) -> None:
        """Set progress callback: cb(state, message, percent_0_100)."""
        self._progress_cb = cb

    def _target_canvas_size(self) -> Tuple[int, int]:
        """规范化画布的目标尺寸 ``(width, height)``。

        默认沿用生成尺寸；指定 ``canvas_height`` 时按该高度等比放大，
        宽度由生成宽高比推算 —— 画幅比例保持与生成一致，只提升分辨率。
        """
        if self.canvas_height <= 0:
            return self.width, self.height
        aspect = self.width / max(1, self.height)
        return max(1, int(round(self.canvas_height * aspect))), self.canvas_height

    def _set_state(self, new_state: str, message: str = "", percent: float = 0) -> None:
        self.state = new_state
        try:
            log.step(self.STATES.index(new_state) + 1, len(self.STATES), message)
        except (ValueError, AttributeError):
            log.info(f"[{new_state}] {message}")
        if self._progress_cb:
            self._progress_cb(new_state, message, percent)

    def _track_temp(self, filepath: str) -> None:
        """P1-2: Track a temporary file for cleanup."""
        self._temp_files.append(filepath)

    def _check_layer_order(
        self,
        rig_result: Optional[Dict[str, Any]],
        psd_result: Optional[Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        """FF-2：核对权威表 / PSD 实际层序 / moc3 渲染层序三者是否 1:1 一致。

        三份来源的下标基数不同（权威表 65 项，产物只含实际产出的层），
        所以比较的是投影后的**相对顺序**，判据在 ``check_layer_order`` 里。

        任一份不可得时传 ``None`` 跳过比对 —— 不把「测不到」当成「通过」，
        也不据此把整个产物判失败（可选依赖缺失不该误报错层）。
        """
        render_order: Optional[List[str]] = None
        meshes = (rig_result or {}).get("meshes")
        if isinstance(meshes, dict) and meshes:
            # 字典插入顺序就是 moc3 的 draw_order（build() 里按喂入顺序枚举）。
            render_order = list(meshes.keys())

        issues = check_layer_order(
            LayerComposer.STANDARD_LAYER_ORDER,
            psd_order=None,
            render_order=render_order,
        )

        psd_path = (psd_result or {}).get("psd_path") or ""
        if psd_path and Path(psd_path).is_file():
            manifest_path = Path(psd_path).parent / "layer_manifest.json"
            try:
                import json
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                layer_rank = {
                    name: index for index, name
                    in enumerate(LayerComposer.STANDARD_LAYER_ORDER)
                }
                manifest_layers = {layer["id"]: layer for layer in manifest.get("layers", [])}
                manifest_order = manifest.get(
                    "draw_order", [layer["id"] for layer in manifest.get("layers", [])])
                psd_standard = [
                    name for name in manifest_order
                    if name in layer_rank and name in manifest_layers
                ]
                psd_order = read_psd_layer_order(psd_path) or None
                issues.extend(check_layer_order(psd_standard, psd_order=psd_order))
                if psd_order is not None and psd_order != manifest_order:
                    issues.append({
                        "code": "manifest_psd_draw_order_mismatch",
                        "layer": "",
                        "expected": list(manifest_order),
                        "actual": psd_order,
                        "message": "PSD 实际叶图层顺序与 manifest draw_order 不一致",
                    })
            except (OSError, ValueError, KeyError, TypeError) as exc:
                log.warning(f"PSD 层序契约读取失败: {exc}")
        return issues

    def _cleanup_temp(self) -> None:
        """P1-2: Remove temporary files after workflow completion or failure."""
        for fpath in self._temp_files:
            try:
                if os.path.exists(fpath):
                    os.remove(fpath)
                    log.debug(f"Cleaned temp file: {fpath}")
            except OSError as e:
                log.debug(f"Failed to clean temp file {fpath}: {e}")
        self._temp_files.clear()

    # ------------------------------------------------------------------
    # Main pipeline
    # ------------------------------------------------------------------

    #: Live2D canvas limits. Mirrors the literals in
    #: ``core/qa/engine.py:_check_canvas_size`` (E001 below 1000, W001 outside
    #: 2000-4000); they are local to that method, so they are restated here
    #: rather than reaching into a private helper.
    MIN_CANVAS_HEIGHT = 1000
    #: Deliberately NOT ``OPTIMAL``: measured, growing the canvas *degrades*
    #: segmentation, because ISNet runs at its own 1024 input and the colour/
    #: edge split gains nothing from extra pixels. Same images, layering defects:
    #: demo_input 900px=9, 1000px=10, 2000px=11; character_1790515599
    #: 512px=15, 2000px=23. So we clear the E001 error and stop there, and let
    #: W001 (not in the 2000-4000 "optimal" band) stay reported.
    UPSCALE_TARGET_HEIGHT = 1000
    #: Beyond this, "upscaling" invents detail instead of resampling.
    MAX_UPSCALE_FACTOR = 4.0

    #: 分层退化闸门：画面里根本没有角色时，分层器会退化到颜色启发式并抠出
    #: 几十像素的碎片。实测（2026-10-29）：上游返回风景图时最大部件 45px /
    #: 1000×1000 = 0.0045%；正常人物图最大部件 16.2%。三个数量级的差距让
    #: 阈值不敏感，取 1%。
    #:
    #: 这条闸门只拦「整幅画面几乎没有被任何部件覆盖」这一种退化，**不能**证明
    #: 画里有角色：一张被涂成一整块的背景同样能过。判"有没有人"需要人脸/部件
    #: 证据（见 core/segment_engine/face_detect.py），那是另一件事。
    MIN_PART_COVERAGE = 0.01

    def _assert_layering_usable(self, layer_result, image_size) -> None:
        """分层没有产出可用角色部件时立即失败，不要让空模型往下走。

        这条闸门存在的理由：链路上游（图像生成）与下游（PSD/rigging/导出）都只看
        「请求成功、文件存在」，于是一张与提示词无关的风景图照样能产出一件
        「成功」的作品，用户在左栏点开才发现是空的。

        与 ``layer_quality.verdict``（自述为 "Pass/fail for the workflow gate"）的
        分工：那道门看的是「部件是否把角色剪影解释够」（``explained_fraction`` ≥ 0.70），
        而它需要一张前景剪影。实测（2026-10-29）生成图是无 alpha 的 RGB PNG，
        ``foreground_of()`` 两个样本都取不到剪影 → ``explained_fraction`` 为 None →
        那道门按设计**不参与判定**，只剩 defect_count（软门槛，刻意不致命）。
        所以这里补的是它够不到的那段：没有剪影可量时，用「最大部件占画布比例」
        兜住「整幅画几乎什么都没被分层」这一种退化。
        """
        layers = (layer_result or {}).get("layers") or []
        width, height = image_size
        area = max(1, int(width) * int(height))
        counts = [int(layer.get("pixel_count") or 0) for layer in layers]
        largest = max(counts) if counts else 0
        coverage = largest / area

        if coverage >= self.MIN_PART_COVERAGE:
            return
        raise RuntimeError(
            f"分层没有产出可用的角色部件：最大部件只覆盖画面 {coverage:.4%}"
            f"（阈值 {self.MIN_PART_COVERAGE:.0%}），共 {len(layers)} 个部件。"
            "上游很可能没有按提示词画出人物（例如返回了风景或抽象图）—— "
            "请换一句更明确的人物描述重试，或在设置里改用已配置的图像服务。"
        )

    def _ensure_min_height(self, image):
        """Scale a too-short input up to the Live2D canvas minimum, and say so.

        Returns ``(image, record)``; ``record`` is ``None`` when nothing was
        changed. The record exists because silently resizing someone's artwork
        is exactly the kind of thing this pipeline must not do — and because
        the upscale is a *gate* fix only: measured on docs/assets/demo_input.png
        it took QA from 54 to 95 while layering defects went 9 -> 10 -> 11 at
        900 / 1000 / 2000 px.
        """
        w, h = image.size
        if h >= self.MIN_CANVAS_HEIGHT:
            return image, None
        target = self.UPSCALE_TARGET_HEIGHT
        if target / h > self.MAX_UPSCALE_FACTOR:
            log.warning(
                f"输入只有 {h}px 高，补到 {target}px 需 {target / h:.1f} 倍，"
                f"超过 {self.MAX_UPSCALE_FACTOR} 倍上限就是凭空造细节；"
                "不做插值，E001 保持上报")
            return image, {
                "from": [w, h], "to": [w, h], "method": "none",
                "reason": "E001 height below Live2D minimum",
                "note": f"需放大 {target / h:.1f} 倍，超过上限 "
                        f"{self.MAX_UPSCALE_FACTOR}，拒绝插值补救",
            }
        new_w = max(1, round(w * target / h))
        log.warning(
            f"输入 {w}x{h} 低于 Live2D 最低高度 {self.MIN_CANVAS_HEIGHT}px，"
            f"等比放大到 {new_w}x{target}（LANCZOS 插值，只为过画布门槛，"
            f"不新增细节、也不改善分层）")
        return image.resize((new_w, target), Image.LANCZOS), {
            "from": [w, h],
            "to": [new_w, target],
            "method": "LANCZOS",
            "reason": "E001 height below Live2D minimum",
            "note": "只为满足画布门槛的插值放大，不增加画面细节，也不改善分层质量",
        }

    def _step_layering(self, optimized_img, result: Dict, timestamp: int):
        """分层一步。K-means 只作最后兜底：只要语义分层产出了图层（即使退化为
        HSV 颜色回落，它仍带部位名），就保留它用于 PSD —— 换成 K-means 的
        layer_000..NNN 会让 PSD 在 PS/GIMP 里失去可编辑语义。

        点名要的后端（如 ``custom``）没产出部件时，降级会写进
        ``result['steps']['layering']``：调用方不能把 K-means 的结果读成自己
        选的那条链路。这是本仓库「禁止虚假成功」的一部分。
        """
        if not self.use_semantic_segmentation:
            self._set_state("layering", f"K-means layering (k={self.k_clusters})", 60)
            layers_output = str(self.output_dir / f"layers_{timestamp}")
            layer_result = self.kmeans_layerer.layer(
                optimized_img, output_dir=layers_output)
            self._assert_layering_usable(layer_result, optimized_img.size)
            self._postprocess_layer_pngs(layer_result, layers_output)
            return (layer_result.get("output_dir", layers_output), layer_result)

        self._set_state("layering", "Semantic segmentation (ISNet / 自有拆分)", 60)
        layers_output = str(self.output_dir / f"layers_{timestamp}")
        layer_result = self.semantic_layerer.layer(
            optimized_img, output_dir=layers_output,
            **({"spine_postprocess": True} if self.spine_postprocess else {}),
            **({"skeleton_evidence": self.skeleton_evidence}
               if self.spine_postprocess and self.skeleton_evidence is not None else {}),
            **({"orphan_assign": True} if self.orphan_assign else {}),
            **({"underlay": True} if self.underlay else {}))
        if not layer_result.get("layers"):
            requested = self.semantic_layerer.model_type
            if requested not in ("auto", "kmeans"):
                result["steps"]["layering"] = {
                    "requested_backend": requested,
                    "used_backend": "kmeans",
                    "degraded": True,
                    "reason": layer_result.get("error")
                              or f"{requested} 没有产出任何可用部件",
                    "missing_parts": layer_result.get("missing_parts") or [],
                }
                log.warning(f"分层后端 {requested} 未产出部件，已降级为 K-means"
                            f"（记录在 steps.layering.degraded）")
            else:
                log.info("Semantic segmentation produced no layers; "
                         "falling back to K-means")
            layers_output = str(self.output_dir / f"layers_{timestamp}_kmeans")
            layer_result = self.kmeans_layerer.layer(
                optimized_img, output_dir=layers_output)
        elif layer_result.get("method") in (
            "semantic_hsv_fallback", "semantic_fg_gated_color"
        ):
            log.warning("Semantic segmentation degraded to color heuristics "
                        f"({layer_result.get('method')}); keeping named layers")
        self._assert_layering_usable(layer_result, optimized_img.size)
        self._postprocess_layer_pngs(layer_result, layers_output)
        return (layer_result.get("output_dir", layers_output), layer_result)

    def _postprocess_layer_pngs(self, layer_result: Dict, layers_output: str) -> None:
        if not self.spine_postprocess:
            return
        import hashlib
        import json
        from core.utils.image_utils import rgb_edge_padding

        out = Path(layer_result.get("output_dir") or layers_output)
        provenance_path = out / "layer_provenance.json"
        provenance = (json.loads(provenance_path.read_text(encoding="utf-8"))
                      if provenance_path.is_file() else {"layers": {}})
        configuration = {"enabled": True, "rgb_padding": 6,
                         "texture_alpha_mode": "straight"}
        for info in layer_result.get("layers") or []:
            path = Path(info["path"])
            with Image.open(path) as image:
                rgba = image.convert("RGBA")
                png_info = image.info.copy()
            padded = rgb_edge_padding(rgba, 6)
            from PIL.PngImagePlugin import PngInfo
            text = PngInfo()
            for key, value in png_info.items():
                if isinstance(value, str):
                    text.add_text(key, value)
            padded.save(path, pnginfo=text,
                        **{key: png_info[key] for key in ("icc_profile", "dpi")
                           if key in png_info})
            info["rgb_padding"] = 6
            proof = provenance.setdefault("layers", {}).setdefault(info["name"], {})
            proof["rgb_padding"] = 6
            proof["alpha_checksum"] = hashlib.sha256(
                np.asarray(padded)[..., 3].tobytes()).hexdigest()
            if info.get("spine_postprocess"):
                proof["spine_postprocess"] = info["spine_postprocess"]
        layer_result["postprocess"] = configuration
        provenance["postprocess"] = configuration
        provenance_path.write_text(json.dumps(provenance, ensure_ascii=False, indent=2),
                                   encoding="utf-8")
        guide_path = out / "layer_guide.json"
        if guide_path.is_file():
            guide = json.loads(guide_path.read_text(encoding="utf-8"))
            guide["postprocess"] = configuration
            guide_path.write_text(json.dumps(guide, ensure_ascii=False, indent=2),
                                  encoding="utf-8")

    @staticmethod
    def _joints_from_layer_result(layer_result: Dict[str, Any]) -> Dict[str, Any]:
        """Collect full joint records before layer_manifest.json is written.

        Composer returns each arm's ``joint`` inside its layer info; adapters
        normally spread that info into the exported layer dict, while some
        callers may keep it under ``layer["info"]``.  Accept both layouts and
        dedupe the same record attached to upper and lower layers.
        """
        joints: Dict[str, Any] = {}
        for layer in (layer_result or {}).get("layers") or []:
            if not isinstance(layer, dict):
                continue
            infos = [layer]
            nested_info = layer.get("info")
            if isinstance(nested_info, dict):
                infos.append(nested_info)
            for info in infos:
                joint = info.get("joint")
                if not isinstance(joint, dict):
                    continue
                joint_id = str(
                    joint.get("joint_id") or info.get("joint_id") or ""
                ).strip()
                if joint_id and joint_id not in joints:
                    joints[joint_id] = joint
        return joints

    def _record_layering_step(self, result: Dict, layers_output: str,
                              layer_result: Dict,
                              image: Optional[Image.Image] = None) -> Dict[str, Any]:
        """Merge the layering step into ``result['steps']['layering']``.

        A plain assignment here used to wipe the ``degraded`` / ``requested_backend``
        / ``reason`` record that :meth:`_step_layering` writes when a named backend
        produced nothing — the pipeline then reported a clean run while quietly
        having switched algorithm. The unit tests missed it because they call
        ``_step_layering`` directly and never reach this line.

        Also scores the emitted layers (:mod:`core.segment_engine.layer_quality`)
        so "the step ran" and "the parts are actually separated" are two separate
        facts in the result.
        """
        step = dict(result["steps"].get("layering") or {})
        step.update({
            "output_dir": layers_output,
            "layer_count": layer_result["layer_count"],
            "preview": layer_result.get("preview_path"),
            "composite_preview": layer_result.get("composite_preview"),
            "method": layer_result.get("method", "kmeans"),
        })
        step["quality"] = self._score_layering_quality(
            layers_output, image,
            joints=self._joints_from_layer_result(layer_result),
        )
        if image is not None:
            from core.qa.layer_reconstruction import verify_reconstruction
            layer_arrays = {}
            for path in Path(layers_output).glob("*.png"):
                try:
                    layer_arrays[path.stem] = np.asarray(Image.open(path).convert("RGBA"))
                except Exception as exc:
                    log.warning(f"无法读取分层图用于重建验证 {path}: {exc}")
            try:
                step["reconstruction"] = verify_reconstruction(
                    layer_arrays, np.asarray(image.convert("RGBA")))
            except Exception as exc:
                step["reconstruction"] = {"error": str(exc)}
        result["steps"]["layering"] = step
        return step

    def _export_layers(self, layers_output: str, layer_result: Dict[str, Any],
                       image: Image.Image) -> Dict[str, Any]:
        """先写 manifest，再以它为契约生成分组 PSD。

        manifest 是 PSD 分组/坐标/顺序与 readiness 的唯一契约：先落盘再交给
        ``PSDCreator``（写出后由 validator 重新读取对账）。顺序反过来，PSD 只会
        留下平铺层名，组结构与来源证据在结果里无从追溯。
        """
        from core.segment_engine.layer_manifest import (
            build_manifest,
            source_for_method,
            write_manifest,
        )

        from core.segment_engine.layer_quality import foreground_of

        source = source_for_method(layer_result.get("method", "kmeans"))
        manifest = build_manifest(
            layer_result.get("layers") or [],
            foreground=foreground_of(image),
            source=source,
            canvas=(image.width, image.height),
            warnings=layer_result.get("warnings"),
            eyebrow_evidence=layer_result.get("eyebrow_evidence"),
            slot_absence_evidence=layer_result.get("slot_absence_evidence"),
        )
        manifest_path = write_manifest(layers_output, manifest)
        if layer_result.get("postprocess"):
            import json
            path = Path(manifest_path)
            data = json.loads(path.read_text(encoding="utf-8"))
            data["postprocess"] = dict(layer_result["postprocess"])
            path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        step = {
            "path": manifest_path,
            "schema_version": manifest.schema_version,
            "source": manifest.source,
            "canvas": dict(manifest.canvas),
            "rig_ready": manifest.rig_ready,
            "quality_ready": manifest.quality_ready,
            "preview_ready": manifest.preview_ready,
            "missing_required": list(manifest.missing_required),
            "manual_required": list(manifest.manual_required),
            "not_applicable": list(manifest.not_applicable),
            "derived_parts": list(manifest.derived_parts),
            "warnings": list(manifest.warnings),
            "amodal_completed_count": sum(1 for entry in manifest.layers if entry.amodal_completed),
            "completion_info_count": sum(1 for entry in manifest.layers if entry.completion_info is not None),
        }
        if not manifest.rig_ready:
            log.warning(
                "分层未达到 rig_ready（缺件/需人工复核）: "
                + (", ".join(manifest.missing_required) or "见 manifest warnings")
            )

        psd_result = self.psd_creator.create_psd(
            layers_output,
            str(Path(layers_output) / "character.psd"),
            manifest_path=manifest_path,
        )
        return {"manifest": step, "psd": psd_result}

    def _score_layering_quality(self, layers_output: str,
                                image: Optional[Image.Image],
                                joints: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Internal-consistency score of the layers just written.

        Never fatal: a missing directory or a mask-set the checks disagree with
        must not take the run down, but a failed gate is recorded and logged —
        the run may not read as a clean success while parts are scrambled.
        """
        from core.segment_engine import layer_quality as lq

        try:
            layers_path = Path(layers_output)
            masks = lq.load_masks(layers_path)
            if not masks:
                return {"ok": False, "error": f"没有可度量的图层 PNG: {layers_output}",
                        "reasons": ["分层目录里没有部件 PNG"]}
            # 首次评分发生在 manifest 写出之前：优先使用本次内存记录；
            # 只有调用方未提供任何关节时，才回退到磁盘上的旧 manifest。
            if not joints:
                joints = lq.load_joints(layers_path)
            scored = lq.score_masks(
                masks, lq.REQUIRED_PARTS,
                lq.foreground_of(image) if image else None,
                joints=joints, layers_dir=layers_path,
            )
        except Exception as exc:  # pragma: no cover - fs / optional cv2 boundary
            log.warning(f"分层质量度量未完成: {exc}")
            return {"ok": False, "error": str(exc)}

        verdict = lq.verdict(scored)
        quality = {
            "ok": verdict["ok"],
            "reasons": verdict["reasons"],
            "defect_count": scored["defect_count"],
            "defects": scored["defects"],
            "part_count": scored["part_count"],
            "missing_parts": scored["missing_parts"],
            "explained_fraction": scored["explained_fraction"],
            # 未被任何部件认领的区域（面积/占比/bbox）。只作证据：人工复核时
            # 直接照着 bbox 去原图找「丢了哪一块」，不改闸门口径。
            "unexplained_regions": scored.get("unexplained_regions"),
        }
        if not verdict["ok"]:
            log.warning(f"分层质量未达门槛（{scored['defect_count']} 条缺陷）："
                        + "；".join(verdict["reasons"]))
        return quality

    def _local_engine_options(self) -> Dict[str, Any]:
        """按 provider 过滤 `model` / `lora`。

        为什么按 provider 过滤而不是无条件透传：`model` 在不同上游语义不同
        （本地引擎是底模文件名，pollinations 是模型档位，云端付费端点则是
        设置页里固定的模型名）。这里只放行两类：

        * 本地引擎：``model`` + ``lora``；
        * pollinations：仅 ``model``（flux / turbo / kontext），且必须是
          安全字符，避免把用户输入原样拼进上游 URL。
        """
        options: Dict[str, Any] = {}
        local = {"comfyui", "sd_webui"}
        if self.provider_name in local:
            if self.image_model:
                options["model"] = self.image_model
            if self.lora:
                options["lora"] = self.lora
            return options
        if self.provider_name == "pollinations" and self.image_model:
            import re

            if re.fullmatch(r"[A-Za-z0-9._-]{1,40}", self.image_model):
                options["model"] = self.image_model
        return options

    def run(
        self,
        prompt: str = "",
        input_image: Optional[str] = None,
        deploy_desktop: bool = False,
        auto_fallback: bool = True,
        generate_52_config: bool = True,
        negative_prompt: Optional[str] = None,
        seed: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Run the complete Live2D creation pipeline.

        Args:
            prompt: Text description for image generation (if no input_image)
            input_image: Path to existing character image (skip generation)
            deploy_desktop: Whether to create desktop pet package
            auto_fallback: Auto-fallback between providers/libraries
            generate_52_config: Generate 52-layer standard config files
            negative_prompt: Negative prompt for generation
            seed: Random seed for reproducibility

        Returns:
            Result dict with paths and status info
        """
        result: Dict[str, Any] = {"version": __version__, "success": False, "steps": {}}
        temp_generated = None

        # Validate inputs before the pipeline try/except
        if not input_image and not prompt:
            raise RuntimeError("Either prompt or input_image must be provided")
        if input_image:
            valid, reason = validate_image_path(input_image)
            if not valid:
                raise RuntimeError(f"Invalid input image: {reason}")

        # Merge character consistency prompts. 后缀语言跟随用户提示词：中文用户
        # 不该在自己的提示词后面看到 "twintail hair" 这类英文枚举。
        effective_prompt = prompt
        effective_negative = negative_prompt or ""
        if self._character_card:
            card_lang = detect_lang(prompt) if prompt else "en"
            separator = "，" if card_lang == "zh" else ", "
            style_suffix = self._character_card.generate_style_prompt(lang=card_lang)
            if effective_prompt:
                effective_prompt = f"{effective_prompt}{separator}{style_suffix}"
            else:
                effective_prompt = style_suffix
            char_neg = self._character_card.generate_negative_prompt(lang=card_lang)
            if effective_negative:
                effective_negative = f"{effective_negative}{separator}{char_neg}"
            else:
                effective_negative = char_neg
            log.info(f"Character consistency applied: {self._character_card.name}")

        try:
            log.section(f"Pygmalion Studio v{__version__}")

            timestamp = int(time.time())
            # === Step 1: Generate or load image ===
            if input_image:
                self._set_state("generating", f"Loading input image: {input_image}", 5)
                character_path = input_image
                log.info(f"Using provided image: {input_image}")
            else:
                self._set_state("generating", f"Generating character: {effective_prompt[:60]}...", 5)
                safe_prompt = sanitize_prompt(effective_prompt)
                # NOTE: 生成图是最终交付物（用户可能要用），不要当临时文件清理。
                options = self._local_engine_options()
                best = None  # (score, gen_result, path)
                candidate_records = []
                for index in range(self.candidates):
                    suffix = f"_{index}" if self.candidates > 1 else ""
                    gen_output = str(self.output_dir / f"character_{timestamp}{suffix}.png")
                    candidate_seed = None if seed is None else seed + index
                    gen_result = self.router.generate(
                        prompt=safe_prompt,
                        output_path=gen_output,
                        width=self.width,
                        height=self.height,
                        provider=self.provider_name,
                        negative_prompt=effective_negative or None,
                        seed=candidate_seed,
                        auto_fallback=auto_fallback,
                        **options,
                    )
                    score = 1.0
                    if self.candidates > 1:
                        from core.image_gen.selection import score_candidate

                        score = score_candidate(Image.open(gen_result.image_path))
                        candidate_records.append({
                            "path": gen_result.image_path,
                            "score": round(float(score), 4),
                            "seed": candidate_seed,
                        })
                        log.info(f"Candidate {index + 1}/{self.candidates}: score={score:.3f}")
                    if best is None or score > best[0]:
                        best = (score, gen_result, gen_result.image_path)

                _, gen_result, character_path = best
                temp_generated = character_path
                generate_step = {
                    "provider": gen_result.provider,
                    "model": gen_result.model,
                    "path": character_path,
                    "elapsed": gen_result.elapsed_seconds,
                    "candidates": self.candidates,
                }
                if gen_result.metadata and gen_result.metadata.get("local_placeholder"):
                    generate_step["local_placeholder"] = True
                # 上游可能偷偷降尺寸（免密通道约 0.6MP 上限）。记下**真实**
                # 像素，响应与界面才不会再拿请求尺寸冒充产物尺寸。
                if gen_result.width and gen_result.height:
                    generate_step["width"] = gen_result.width
                    generate_step["height"] = gen_result.height
                    if gen_result.width < self.width or gen_result.height < self.height:
                        generate_step["size_downgraded"] = True
                        log.warning(
                            f"上游降尺寸：请求 {self.width}×{self.height}，"
                            f"实际 {gen_result.width}×{gen_result.height}；"
                            "后续分层/锐化基于这张小图，画面细节会受限"
                        )
                if candidate_records:
                    generate_step["candidate_scores"] = candidate_records
                result["steps"]["generate"] = generate_step
                # 「实际发送给模型的提示词」只认 provider 记录的那串（含风格标签）；
                # 用户原文、合并角色一致性后的文本也一并留下，便于在界面里对照。
                prompt_meta = gen_result.metadata or {}
                result["prompt"] = {
                    "user": prompt,
                    "effective": effective_prompt,
                    "sent": gen_result.prompt,
                    "negative": effective_negative or None,
                    "provider": gen_result.provider,
                    "lang": prompt_meta.get("prompt_lang")
                    or detect_lang(safe_prompt),
                    "mismatch": bool(prompt_meta.get("prompt_mismatch", False)),
                }
                log.success(f"Image generated: {character_path}")
                # 立绘一落盘就记账：后续分层/绑定失败时，这份路径要能带出去，
                # 否则调用方只能把已经画好的真图丢掉、换成占位图。
                result["character_image"] = character_path

            # Load the character image
            character_img = Image.open(character_path).convert('RGBA')

            # === Step 1b: 入口尺寸规范化（大图不拒绝，等比缩到安全上限）===
            # 8K/超大画布直通分层/图集会 OOM/超时；这里统一收口，保比例保 alpha。
            from core.image_policy import normalize_image
            character_img, norm_record = normalize_image(character_img)
            if norm_record["resized"]:
                result["steps"]["normalize"] = norm_record
                log.info(
                    f"图片过大已自动缩放: {norm_record['original_size']} → "
                    f"{norm_record['final_size']} (scale={norm_record['scale']})"
                )

            # === Step 2a: clear the Live2D minimum height before judging it ===
            character_img, upscale_record = self._ensure_min_height(character_img)
            if upscale_record:
                result["steps"]["upscale"] = upscale_record
            log.info(f"Image size: {character_img.size}")

            # === Step 2: Quality assessment ===
            self._set_state("qa_check", "Running quality assessment", 25)
            qa_result = self.qa_engine.assess_image(character_img)
            result["steps"]["qa"] = {
                "score": qa_result.score,
                "valid": qa_result.valid,
                "issues": [i.to_dict() for i in qa_result.issues],
            }
            log.info(f"Quality score: {qa_result.score}/100 (valid={qa_result.valid})")
            for issue in qa_result.issues:
                if issue.severity.value == "error":
                    log.warning(f"  [ERROR] {issue.message}")
                elif issue.severity.value == "warning":
                    log.warning(f"  [WARN]  {issue.message}")

            # === Step 3: Image optimization ===
            self._set_state("optimizing", "Optimizing image (background removal, enhancement)", 45)
            optimized_img = self._optimize_image(character_img)
            # 立绘规范化：取最大前景 → 居中留边 → 缩放到目标画幅 → 轻锐化。
            # 分层/绑定都假设「角色完整居中」，这一步把生成模型的随机构图收口。
            if self.normalize_canvas:
                from core.utils.image_utils import normalize_character_canvas

                # 目标画布：默认按生成尺寸；指定 --canvas-height 时按该高度等比放大。
                target_w, target_h = self._target_canvas_size()
                source_size = [optimized_img.width, optimized_img.height]
                optimized_img = normalize_character_canvas(
                    optimized_img, target_w, target_h
                )
                result["steps"]["normalize_canvas"] = {
                    "size": [optimized_img.width, optimized_img.height],
                    "upscaled_from": source_size,
                    "target_height": target_h if self.canvas_height > 0 else 0,
                }
                log.info(
                    f"Character canvas normalized: {optimized_img.width}×{optimized_img.height}"
                )
            # Save optimized version (output artifact, not temp)
            optimized_path = str(self.output_dir / f"optimized_{timestamp}.png")
            optimized_img.save(optimized_path)
            result["steps"]["optimize"] = {"path": optimized_path}
            log.info("Image optimized: background removed, canvas normalized")

            # === Step 4: Layer separation ===
            layers_output, layer_result = self._step_layering(
                optimized_img, result, timestamp)

            # Identify parts
            layers_with_parts = self.part_identifier.identify_layers(
                layer_result["layers"], optimized_img.height, optimized_img.width
            )
            layering_step = self._record_layering_step(
                result, layers_output, layer_result, optimized_img)
            log.success(f"Layering complete: {layer_result['layer_count']} layers "
                        f"({layer_result.get('method', 'kmeans')})")

            # === Step 4b: Automatic rigging + Live2D model3 export ===
            # RiggingPipeline internally runs Live2DBuilder.build() which calls
            # Model3Exporter.export(), producing a complete model3.json bundle.
            # The separate Step 6b live2d_export in earlier versions redundantly
            # called Model3Exporter a second time with wrong args (raw layers
            # instead of builder_result), producing an empty model. Removed in v0.10.1.
            should_rig = generate_52_config or self.export_live2d
            rig_result: Optional[Dict[str, Any]] = None
            if should_rig:
                self._set_state("rigging", "Automatic rigging & Live2D export", 70)
                from collections import OrderedDict
                from live2d_builder.pipeline import RiggingPipeline
                layers_for_rig = OrderedDict()
                layer_opacity: Dict[str, float] = {}
                for info in layer_result["layers"]:
                    path = info["path"]
                    name = _rigging_layer_key(info)
                    if not name:
                        name = Path(path).stem
                    # 重名保护：同一个语义部件可能对应多个层（K-means 里两簇头发）。
                    # 直接用同一个键会静默覆盖、丢掉先来的层。加序号前缀即可 ——
                    # live2d_builder 的 _normalise 会剥掉前导数字前缀
                    # （"2_hair" -> "hair"），语义不丢，这也正是图层 PNG 现有的
                    # 命名约定（000_hair_back.png）。
                    if name in layers_for_rig:
                        suffix = 2
                        while f"{suffix}_{name}" in layers_for_rig:
                            suffix += 1
                        name = f"{suffix}_{name}"
                    try:
                        layers_for_rig[name] = Image.open(path).convert("RGBA")
                    except Exception as exc:
                        log.warning(f"Skipping unreadable layer '{name}': {exc}")
                        continue
                    opacity = float(info.get("rest_opacity", 1.0))
                    if opacity < 1.0:
                        layer_opacity[name] = opacity
                rig_output = str(self.output_dir / f"rigged_{timestamp}")
                rig_result = RiggingPipeline().run(
                    layers_for_rig,
                    output_dir=rig_output,
                    character_name=(self._character_card.name if self._character_card
                                    else "generated_character"),
                    layer_opacity=layer_opacity,
                    joints=self._joints_from_layer_result(layer_result),
                    spine_postprocess=self.spine_postprocess,
                )
                moc3_summary = rig_result.get("moc3") or {}
                motion_files: List[str] = []
                model3_path = rig_result.get("model3_json")
                if model3_path and Path(model3_path).is_file():
                    try:
                        import json
                        model3_data = json.loads(Path(model3_path).read_text(encoding="utf-8"))
                        for group_items in ((model3_data.get("FileReferences") or {}).get("Motions") or {}).values():
                            for item in (group_items or []):
                                if isinstance(item, dict) and item.get("File"):
                                    motion_files.append(str(item["File"]))
                    except (OSError, ValueError):
                        pass
                result["steps"]["rigging"] = {
                    "output_dir": rig_output,
                    "model3_json": model3_path,
                    "bindings_path": moc3_summary.get("bindings"),
                    "motion_files": motion_files,
                    "textures": rig_result.get("textures", []),
                    "texture": (rig_result.get("textures") or [""])[0] if rig_result.get("textures") else "",
                    "physics": rig_result.get("physics"),
                    "expressions": rig_result.get("expressions", []),
                    "validation": rig_result.get("validation", {}).get("valid", False),
                    "compatibility": {
                        k: v.get("compatible") for k, v in rig_result.get("compatibility", {}).items()
                    },
                    "compatibility_status": {
                        k: v.get("status", "unknown")
                        for k, v in rig_result.get("compatibility", {}).items()
                    },
                    # moc3 验收结论必须透传：早先这里复制了 8 个字段却独独丢掉 moc3，
                    # 导致本层拿不到内核结论，只能在收尾处硬编码一句假 blocker。
                    "moc3": moc3_summary,
                    "runtime_ready": bool(moc3_summary.get("runtime_ready")),
                }
                if (rig_result.get("moc3") or {}).get("runtime_ready"):
                    log.success(f"Rigging complete: {rig_result.get('model3_json', 'N/A')}")
                else:
                    block = (rig_result.get("moc3") or {}).get("moc3_blocker") or "未产生 moc3 验收结论"
                    log.error(f"Rigging 完成但不可部署: {block}")

            # === Step 5: Layer manifest + PSD export ===
            self._set_state("psd_export", "Creating PSD file", 75)
            # manifest 先行：它是 PSD 分组/坐标/顺序与 readiness 的唯一契约。
            export_step = self._export_layers(
                layers_output, layer_result, optimized_img)
            manifest_step = export_step["manifest"]
            psd_result = export_step["psd"]
            result["steps"]["manifest"] = manifest_step
            result["steps"]["psd"] = psd_result
            if not psd_result.get("success"):
                if psd_result.get("fallback"):
                    # v0.10.3: PSD fallback（psd-tools 缺失时只产出 PNG 包）不是
                    # 致命错误 —— 图片已生成、分层已完成，不该因为一个可选依赖
                    # 没装上就前功尽弃。但它也**不是**可交付 PSD：readiness 会带着
                    # psd_success=False 阻塞部署结论，绝不静默降级冒充 PSD。
                    log.warning(
                        "PSD 以降级模式产出（仅 PNG 包，缺少 .psd）。如需完整 PSD，"
                        "请安装 psd-tools：pip install psd-tools"
                    )
                    result.setdefault("warnings", []).append(
                        "PSD 降级模式：缺少 psd-tools，仅产出 PNG 包"
                    )
                else:
                    raise RuntimeError(psd_result.get("error") or "PSD export failed")
            elif not Path(psd_result.get("psd_path", "")).is_file():
                raise RuntimeError("PSD export did not produce a file")
            log.success(f"PSD created: {psd_result.get('psd_path', 'N/A')}")

            # === Step 5b: FF-2 层序一致性（架构文档承诺的测量钩子）===
            # 三份权威必须 1:1 一致：STANDARD_LAYER_ORDER（权威表）、PSD 实际层序、
            # moc3 渲染层序。任何一处错位都意味着「用户看到的 PS 图层顺序」与
            # 「模型实际绘制顺序」不同 —— 产物能用，但图层次序是错的。
            order_issues = self._check_layer_order(rig_result, psd_result)
            result["steps"]["layer_order"] = {
                "issues": order_issues,
                "issue_count": len(order_issues),
            }
            if order_issues:
                for issue in order_issues:
                    log.warning(f"层序错位: {issue.get('message')}")
            else:
                log.success("层序一致性检查通过（FF-2）")

            # === Step 6: 52-layer mapping (DEF-004) ===
            if generate_52_config:
                self._set_state("mapping", "Generating 52-layer standard config", 85)
                mapping = self.layer52_gen.map_layers_to_standard(layers_with_parts)
                if self.spine_postprocess:
                    actual_order = [info["name"] for info in layer_result["layers"]]
                    actual_ranks = {
                        str(Path(info["path"]).resolve()): index
                        for index, info in enumerate(layer_result["layers"])
                    }
                    mapping["draw_order_source"] = "layer_composer"
                    mapping["actual_draw_order"] = actual_order
                    for item in mapping["mappings"]:
                        item["template_draw_order"] = item["draw_order"]
                        if item["mapped"]:
                            item["draw_order"] = actual_ranks[
                                str(Path(item["source_file"]).resolve())]
                configs = self.layer52_gen.generate_config_files(
                    mapping, layers_output, character_name=(
                        self._character_card.name if self._character_card
                        else "generated_character"
                    )
                )
                result["steps"]["layer52"] = {
                    "mapping": configs.get("layer_mapping"),
                    "parameters": configs.get("parameters"),
                    "physics": configs.get("physics"),
                    "guide": configs.get("guide"),
                    "mapped_count": mapping["mapped_layers"],
                    "missing_required": len(mapping["missing_required"]),
                }
                log.info(f"52-layer config: {mapping['mapped_layers']}/52 mapped")

            # Step 6b (redundant live2d_export) removed in v0.10.1:
            # RiggingPipeline already exports a complete, valid model3 bundle.

            # === Step 7: Desktop pet (optional) ===
            if deploy_desktop:
                self._set_state("pet_deploy", "Creating desktop pet package", 95)
                pet_result = self._create_pet(rig_output if rig_result else layers_output)
                result["steps"]["pet"] = pet_result
                if not pet_result.get("success"):
                    raise RuntimeError(pet_result.get("error") or "Desktop deployment failed")

            # === Step 8: Save/update character card ===
            if self._character_card and self._character_manager:
                try:
                    self._character_card.front_view_path = character_path
                    self._character_manager.save_character(self._character_card)
                    result["character_id"] = self._character_card.character_id
                    log.info(f"Character card updated: {self._character_card.character_id}")
                except Exception as e:
                    log.warning(f"Failed to update character card: {e}")

            self._set_state("done", "Workflow complete!", 100)
            # 部署结论必须由内核实测推导，不能硬编码：
            # 早先这里恒为 False + 一句静态文案，于是「内核接受」与「内核拒绝」
            # 得到同一个答案，信息量为零（真正的原因被丢在 steps.rigging.moc3 外面）。
            result["success"] = True
            result.update(derive_deployment_status(
                (result.get("steps") or {}).get("rigging"),
                ((result.get("steps") or {}).get("layer_order") or {}).get("issues"),
                {
                    "rig_ready": manifest_step["rig_ready"],
                    "quality_ready": manifest_step["quality_ready"],
                    "missing_required": manifest_step["missing_required"],
                    "manual_required": manifest_step["manual_required"],
                    # PNG 包降级（无真实 .psd）同样让 P0 交付不成立。
                    "psd_success": bool(psd_result.get("success")),
                    "psd_error": psd_result.get("error")
                                 or psd_result.get("fallback_reason") or "",
                },
            ))
            result["character_image"] = character_path
            result["layers_dir"] = layers_output
            result["output_dir"] = str(self.output_dir)

        except Exception as e:
            failed_state = self.state
            self._set_state("error", f"Error: {e}", 0)
            log.error(f"Workflow failed: {e}", exc_info=True)
            result["success"] = False
            result["error"] = str(e)
            result["error_state"] = failed_state
            # 部分成功契约：只要立绘已经生成，就把路径留在结果里并显式标记
            # partial。Go 侧据此返回「真图 + 未完成原因」，而不是回退占位图。
            produced = str(result.get("character_image") or "")
            if produced and os.path.isfile(produced):
                result["partial"] = True
            else:
                result.pop("character_image", None)
            # 机器可读的失败原因：像「没配图像引擎」这种用户能自己解决的，
            # 必须带着原文递到人面前，不能被上游折叠成「服务暂不可用」。
            code = getattr(e, "code", "")
            if code:
                result["error_code"] = code
        finally:
            # P1-2: Clean up temporary files (but keep final outputs)
            self._cleanup_temp()

        log.section("Workflow Summary")
        if result["success"]:
            log.success(f"Pipeline complete! Output: {result.get('layers_dir', '')}")
        else:
            log.error(f"Pipeline failed at state '{result.get('error_state', '?')}': {result.get('error', '')}")

        return result

    def _optimize_image(self, img: Image.Image) -> Image.Image:
        """为分层准备输入图：只做背景移除，**不改画面像素**。

        这里曾经还做「对比度 ×1.3 + 锐化 ×1.8 + 64 色量化」。那是给颜色聚类
        准备的，但对现在的颜色启发式分层是净损失，实测（`demo_input.png`）：

        ==================  ========  ==========================================
        输入                缺陷数    现象
        ==================  ========  ==========================================
        仅抠图                 2      face bbox (289,111)-(377,216)，位置正确
        +对比度/锐化           7      face 涨成 (231,144)-(435,420)：白衬衫被抬过
                                     肤色阈值并进脸里，下巴线掉到胸口，脖子层
                                     落在大腿上；锐化的边缘毛刺把部件切碎
        +量化 64 色            3      比锐化好，但仍不如原始像素
        ==================  ========  ==========================================

        对比度会把"接近肤色的白色衣物"推进肤色阈值，量化会让同一块布料断成
        两三种颜色——两者都在制造分层缺陷，而不是改善它。保留原像素也让导出的
        图层更贴近原画。
        """
        result = img.copy()

        # Background removal
        #
        # 这一段曾经是「逐像素比较到四角中位色的距离」：深色网格墙的明暗渐变
        # 与砖缝让距离大量越界，实测优化图仍有 37.7% 的像素被判成前景——背景
        # 墙、网格线、压在画面上的白色标注文字全在里面。分层随后把背景算成
        # 头发、把文字算成上衣，质量门报 7 条缺陷。
        # 现在统一走「连通剪影」估计（函数内部失败时返回整幅图，不会交出空掩码）。
        if result.mode == 'RGBA':
            from core.utils.image_utils import cutout_by_silhouette

            result = cutout_by_silhouette(result)

        return result

    def _create_pet(self, layers_dir: str) -> Dict:
        """Create desktop pet package."""
        try:
            animator = DesktopPetAnimator(layers_dir)
            animator.load_layers()
            pet_output = str(Path(layers_dir).parent / "pet_packages")
            return animator.create_pet_package(pet_output)
        except Exception as e:
            log.warning(f"Pet creation failed (non-fatal): {e}")
            return {"success": False, "error": str(e)}


# Convenience function
def run_workflow(
    prompt: str = "",
    input_image: Optional[str] = None,
    output_dir: Optional[str] = None,
    deploy_desktop: bool = False,
    k_clusters: int = 12,
    provider: Optional[str] = None,
    character_id: Optional[str] = None,
    use_semantic: bool = True,
    segmentation_backend: str = "auto",
    export_live2d: bool = False,
    **kwargs
) -> Dict:
    """Run the Live2D workflow with default settings.

    Args:
        prompt: Character description prompt.
        input_image: Path to input image (skip generation).
        output_dir: Output directory.
        deploy_desktop: Create desktop pet package.
        k_clusters: K-means cluster count.
        provider: Image provider name.
        character_id: Character ID for consistency (loads or creates).
        use_semantic: Use semantic segmentation (True) or K-means (False).
        segmentation_backend: Semantic backend (``"auto"`` / ``"isnet"`` /
            ``"self_split"`` / ``"rembg"`` / ``"custom[:name]"``). Missing custom
            weights raise ``ModelUnavailable`` — the run fails instead of quietly
            switching algorithm.
        export_live2d: Export Live2D model3 scaffold.
        **kwargs: Additional arguments passed to WorkflowEngine.run().

    Returns:
        Result dict from the workflow.
    """
    engine = WorkflowEngine(
        output_dir=output_dir,
        k_clusters=k_clusters,
        provider=provider,
        character_consistency=character_id,
        use_semantic_segmentation=use_semantic,
        segmentation_backend=segmentation_backend,
        export_live2d=export_live2d,
    )
    return engine.run(
        prompt=prompt,
        input_image=input_image,
        deploy_desktop=deploy_desktop,
        **kwargs,
    )


if __name__ == "__main__":
    import json as _json
    import argparse
    parser = argparse.ArgumentParser(description=f"Pygmalion Studio v{__version__}")
    parser.add_argument("prompt", nargs="?", default="", help="Character description")
    parser.add_argument("--input", "-i", help="Input image path (skip generation)")
    parser.add_argument("--output", "-o", help="Output directory")
    parser.add_argument("--deploy-desktop", action="store_true", help="Create desktop pet")
    parser.add_argument("--k", type=int, default=12, help="K-means clusters (default: 12)")
    parser.add_argument("--provider",
                        choices=provider_choices(),
                        default="auto", help="Image provider")
    parser.add_argument("--width", type=int, default=1024)
    parser.add_argument("--height", type=int, default=1536)
    # 多候选择优（默认 1 = 关闭）。上限在 WorkflowEngine 内钳制为 4。
    parser.add_argument("--candidates", type=int, default=1,
                        help="Generate N candidates and pick the best (1 disables)")
    parser.add_argument("--no-normalize-canvas", dest="normalize_canvas",
                        action="store_false", default=True,
                        help="Disable character canvas normalization")
    # 本地引擎的底模 / LoRA。留空 = 由 provider 自己决定（环境变量或自动挑选）。
    # Go 侧把这两个字段透传进来，界面才能"选模型"。
    parser.add_argument("--model", default="",
                        help="Local engine model file (comfyui checkpoint / sd_webui model)")
    parser.add_argument("--lora", default="",
                        help="Local engine LoRA file (character consistency)")
    parser.add_argument("--version", "-V", action="version", version=FULL_VERSION_STRING)
    # v0.10.0 new options
    parser.add_argument("--character-id", help="Character ID for consistency (loads or creates)")
    parser.add_argument("--semantic", dest="semantic", action="store_true", default=True,
                        help="Use semantic segmentation (default)")
    parser.add_argument("--no-semantic", dest="semantic", action="store_false",
                        help="Disable semantic segmentation, use K-means")
    parser.add_argument("--live2d-export", action="store_true",
                        help="Export Live2D model3 scaffold after rigging")
    parser.add_argument("--spine-postprocess", action="store_true",
                        help="Enable local occlusion completion and 6px RGB edge padding")
    # v0.10.1 new options for API integration
    parser.add_argument("--seed", type=int, default=None, help="Random seed for reproducibility")
    parser.add_argument("--negative-prompt", "-n", default=None, help="Negative prompt")
    parser.add_argument("--json", action="store_true", help="Output result as JSON to stdout")
    # 4K 画布：把规范化后的立绘等比放大到指定高度（0 = 保持生成尺寸）。
    # 用于导出高精度分层/PSD/moc3；默认关闭，避免无谓的耗时与内存。
    parser.add_argument("--canvas-height", type=int, default=0, dest="canvas_height",
                        help="Upscale the normalized canvas to this pixel height (0 = off, "
                             "e.g. 4096 for a 4K portrait)")
    # 分割后端：默认 auto（ISNet 权重在就用 ISNet + 颜色启发式，不在就用自有的
    # self_split）。点名 custom 模型时权重缺失会直接报错，不会悄悄换回颜色
    # 启发式（那会让"我装了模型"变成一句空话）。
    parser.add_argument("--segmentation-backend", default=None,
                        dest="segmentation_backend",
                        help="Semantic backend: auto/isnet/self_split/rembg/custom[:name].")
    args = parser.parse_args()

    if not args.prompt and not args.input:
        parser.print_help()
        sys.exit(1)

    wf = WorkflowEngine(
        output_dir=args.output,
        k_clusters=args.k,
        provider=None if args.provider == "auto" else args.provider,
        width=args.width,
        height=args.height,
        character_consistency=args.character_id,
        use_semantic_segmentation=args.semantic,
        export_live2d=args.live2d_export,
        image_model=args.model or "",
        lora=args.lora or "",
        candidates=args.candidates,
        normalize_canvas=args.normalize_canvas,
        canvas_height=args.canvas_height,
        segmentation_backend=args.segmentation_backend,
        spine_postprocess=args.spine_postprocess,
    )
    result = wf.run(
        prompt=args.prompt,
        input_image=args.input,
        deploy_desktop=args.deploy_desktop,
        negative_prompt=args.negative_prompt,
        seed=args.seed,
    )
    if args.json:
        print(_json.dumps(result, ensure_ascii=False, indent=2))
    sys.exit(0 if result["success"] else 1)
