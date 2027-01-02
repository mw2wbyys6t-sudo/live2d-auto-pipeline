#!/usr/bin/env python3
"""
Pygmalion Studio - Layer Composition & Ordering

Given per-part boolean masks and the original image, this module extracts
transparent RGBA layers, applies amodal completion for occluded regions,
saves each layer as a PNG, reorders them to the standard Live2D draw order,
emits layer metadata JSON, and builds an occlusion map.
"""

from __future__ import annotations

import hashlib
import json
import tempfile
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
from PIL import Image

from core.logger import get_logger
from core.segment_engine import face_detect
from core.segment_engine.amodal import AmodalCompleter, lock_columns
from core.segment_engine.part_split import (
    DEGRADATION_CODES,
    attach_depths,
    overlap_sleeve_texture,
    recover_diagonal_sleeves,
    recover_reaching_sleeves,
    refine_part_masks,
    split_depth_parts,
    split_eye_parts,
    split_garment_details,
    split_hair_parts,
    split_limb_parts,
)
from core.segment_engine.underlay import UNDERLAY_LAYER

log = get_logger("segment.composer")


def _pixel_runs(mask: np.ndarray) -> list:
    """Encode row spans as [y, inclusive left, exclusive right]."""
    rows, edges = np.nonzero(np.diff(mask, axis=1, prepend=False, append=False))
    return np.column_stack((rows[::2], edges[::2], edges[1::2])).tolist()


def _publish_evidence(path: Path, payload: bytes) -> None:
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
    try:
        temp.write_bytes(payload)
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def finalize_layer_provenance(output_dir: Path, entries: list, source: np.ndarray,
                              ownership: dict, trimmed: dict, *, motion_fills=None, vector_fills=None) -> None:
    """Reconcile Studio's final, full-canvas PNGs after ownership and spill repair.

    Equality to the input and known synthesis are distinct: a flat-colour fill
    can match a source pixel exactly, and a shadow can change only its alpha.
    Keep the unmodified composition ledger separately for forensic comparisons.
    """
    root = Path(output_dir)
    live = root / "layer_provenance.json"
    original = root / "layer_provenance.composed.json"
    raw = live.read_bytes()
    baseline = json.loads(raw)
    if baseline.get("stage") == "studio_final":
        raw = original.read_bytes()
        baseline = json.loads(raw)
    old = baseline["layers"]
    height, width = source.shape[:2]
    records = {}
    claimed = np.zeros((height, width), dtype=bool)
    arms = ownership.get("arms") or {}
    sleeves = ownership.get("sleeves") or {}
    for entry in entries:
        name, filename = entry["name"], entry["file"]
        path = root / filename
        if (name in records or Path(filename).name != filename or filename != f"{name}.png"
                or path.is_symlink() or not path.is_file()):
            raise ValueError(f"分层清单存在重名或缺失的图片：{name}")
        with Image.open(path) as image:
            if image.size != (width, height) or image.format != "PNG" or "A" not in image.getbands():
                raise ValueError(f"图层尺寸、格式或透明通道异常：{name}")
            rgba = image.convert("RGBA")
            bounds = rgba.getchannel("A").getbbox()
            pixels = np.asarray(rgba)
        previous = old.get(name, {})
        prior = previous.get("pixel_evidence", {})
        occupied = pixels[..., 3] > 0
        visible = bool(entry.get("visible", True) and entry.get("opacity", 255) > 0)
        if visible:
            claimed |= occupied
        bbox = [0, 0, 0, 0]
        if bounds:
            x0, y0, x1, y1 = bounds
            bbox = [x0, y0, x1 - 1, y1 - 1]  # composer bboxes are inclusive
        changed = np.zeros_like(occupied)
        if bounds:
            roi = np.s_[y0:y1, x0:x1]
            changed[roi] = occupied[roi] & np.any(pixels[roi] != source[roi], axis=2)
        exact = occupied & ~changed
        shadow = name in {"face_shadow", "neck_shadow"}
        rebuilt = (
            (arms.get("applied") and name in arms.get("changed", ())
             and name.startswith(("hair_back", "arm_", "hand_")))
            or (sleeves.get("applied") and name.startswith(("arm_", "hand_", "cuff_")))
        )
        # Preserve even colour-identical inpainted pixels. Restored source
        # pixels that replaced a previously altered fill no longer belong to it.
        fill = np.zeros_like(occupied)
        if not rebuilt and not shadow:
            for y, left, right in prior.get("completion_runs", ()):
                fill[y, left:right] = True
            fill &= occupied
            if fill.any():
                for y, left, right in prior.get("altered_runs", ()):
                    fill[y, left:right] &= changed[y, left:right]
        if rebuilt and name.startswith("hair_back"):
            fill |= changed  # hidden hair continued beneath the repaired arm
        # Keep new occlusion paint distinct from original pixels even if the
        # selected donor had the same colour as the covered foreground.
        support_runs = (motion_fills or {}).get(name, ())
        for y, left, right in support_runs:
            fill[y, left:right] |= occupied[y, left:right]
        # SVG paths are authored occluded colour. They supersede any
        # earlier inpaint here, and must not be counted as a generated fill.
        original_runs = (vector_fills or {}).get(name, ())
        for y, left, right in original_runs:
            fill[y, left:right] = False
        synthetic = bool(previous.get("synthetic_layer")) and not rebuilt
        derived = occupied & ~fill & (changed | shadow | synthetic)
        total = int(occupied.sum())
        evidence = {
            "copied_pixels": int(exact.sum()),
            "altered_pixels": int(changed.sum()),
            "altered_runs": _pixel_runs(changed),
            "source_pixels": int((occupied & ~fill & ~derived).sum()),
            "fill_pixels": int(fill.sum()),
            "completion_runs": _pixel_runs(fill),
            "derived_pixels": int(derived.sum()),
            "derived_runs": _pixel_runs(derived),
            "vector_source_runs": original_runs,
            "motion_support_runs": support_runs,
            "motion_support_method": "interior_color_continuation" if support_runs else None,
            "completion_method": ("angular_support" if support_runs and not prior.get("completion_method") else
                                  "arm_hair_underpaint" if rebuilt and fill.any() else
                                  prior.get("completion_method") if fill.any() or synthetic else None),
            "completion_rejected": prior.get("completion_rejected", "") if not rebuilt else "",
            "meaning": "RGBA equality to source; copied does not prove semantic ownership",
        }
        records[name] = {
            "file": filename, "origin": [0, 0], "bbox": bbox, "pixel_count": total,
            "visible": visible, "trimmed_pixels": int(trimmed.get(name, 0)),
            "synthesized": bool(synthetic or fill.any()),
            "synthetic_layer": synthetic, "shadow_overlay": shadow,
            "alpha_checksum": hashlib.sha256(pixels[..., 3].tobytes()).hexdigest(),
            "rgba_checksum": hashlib.sha256(pixels).hexdigest(),
            "pixel_evidence": evidence,
        }
    foreground = source[..., 3] > 0
    report = {
        "stage": "studio_final", "canvas": [width, height],
        "composed_evidence": original.name,
        "source_rgba_checksum": hashlib.sha256(np.ascontiguousarray(source)).hexdigest(),
        "source_definition": "foreground RGBA after cutout and resize, before composition",
        "regions": ("Alpha>0 partitions into known fill, derived (including shadow overlays), "
                    "and remaining exact source pixels. Runs use [y,x0,x1), bboxes inclusive."),
        "layers": records,
        "pixel_evidence": {
            "source_foreground_pixels": int(foreground.sum()),
            "unclaimed_source_pixels": int((foreground & ~claimed).sum()),
        },
    }
    _publish_evidence(original, raw)
    _publish_evidence(live, json.dumps(report, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


class LayerComposer:
    """Compose per-part masks into ordered, exported Live2D layers.

    The standard draw order (back-to-front) follows conventional Live2D
    Cubism rigging: scalp/hair behind, then face features, clothing, then
    foreground hair and effects.
    """

    #: 通用垫底层的层名（见 :mod:`underlay`）。
    UNDERLAY_LAYER = UNDERLAY_LAYER

    STANDARD_LAYER_ORDER: List[str] = [
        # --- 19 类部位命名（历史兼容） ---
        # 这些名字来自已移除的 See-through 部位解析后端；旧产物/外部 PSD 里仍可能
        # 出现，所以顺序表继续登记，跟本表原有的语义名字并存。
        # 不列进来的名字会被 reorder_layers 按字母序追加到最后（=画在所有层之上），
        # 遮挡关系也会反过来，所以每个 19 类名都必须在正确位置显式出现。
        #
        # 第 0 位是垫底层（见 underlay.py）：整身底图，必须画在所有层之下。
        # 它若不在这里显式列出，就会被排到最后 = 盖住整个人物。
        UNDERLAY_LAYER,
        "wings",
        "tail",
        "scalp",
        "hair",          # 19 类只给一整块头发，按后发处理（见 layers52 的 primary=1）
        "hair_back",
        # 后发左右两束（split_hair_parts 自适应拆出）：与后发同层，必须显式列名，
        # 否则会按字母序落到最前 = 画在脸和衣服之上。
        # 每侧再分出的第三束（split_hair_side_strands 的 `_inner`/`_outer`）排在
        # 父束**之前**：父束登记在 AMODAL_PARTS 里，补画会把它前面的同族层填满；
        # 排在后面就会被父束的补画覆盖，拆了也白拆。
        "hair_back_left_inner", "hair_back_left_outer",
        "hair_back_right_inner", "hair_back_right_outer",
        "hair_back_left", "hair_back_right",
        "hair_mid",
        # 刘海（hair_front / hair_bangs）**不在这里**：见下方眼睑之后的位置。
        # 原因：脸层在刘海位置是镂空的（分出来的脸只有可见皮肤），所以"刘海"原本
        # 是靠脸的洞透出来的。闭眼图一旦给那些洞填色，刘海就被涂成皮肤（实测
        # 1206 px）。把刘海排到脸/闭眼图之后，它直接盖在上面，与 `preview.png` 的
        # 逐像素误差反而更小（MAE 1.5767 → 1.5695）。
        # 脸底层必须在**五官之前**（列表越靠后 = 画得越靠前）。
        #
        # 历史顺序把 face_base 排在 eyebrows/eyes 之后：那时 face 层里复制了眼睛
        # 像素，谁在前都看不出来。脸层被清成纯皮肤后（见 FACE_PARTS），顺序立刻
        # 显形——实测眼睛被脸盖成几块碎片。
        "neck",
        "neck_shadow",
        # Neck completion extends beneath the jaw. Keeping it behind both face
        # aliases prevents inferred skin from covering the chin at rest and
        # during head rotation. Explicit caller-supplied orders remain valid.
        "face_base",
        "face",
        "face_shadow",
        # 19 类的耳朵（52 层里排在脸之后、五官之前）
        "ears",
        # 腮红：合成层，画在脸皮上、五官之下。静止时**不可见**（不透明度 0），
        # 由 ParamCheek 淡入 —— 见 REST_INVISIBLE_PARTS。
        "cheek",
        # 闭眼图：合成层（见 synthesize_face_geometry）。必须排在眼球**之前**
        # （列表越靠后 = 画得越靠前）—— 闭眼图是"眼皮落下后露出来的那张脸"，
        # 画在眼球下面，眼球向上收拢时才露出来。
        "eyelid_left", "eyelid_right",
        # 五官：真实分层器产出的名字（eyewhite_* / irides_* / eyebrow_*）都要列上，
        # 否则它们会落到"未列出→按字母序追加到最后"，被画到头发和衣服之上。
        "eyes", "eyes_left", "eyes_right",
        "eye_left", "eye_right",
        "eye_white_L", "eye_white_R", "eye_white_left", "eye_white_right",
        "eyewhite_left", "eyewhite_right",
        "eye_iris_L", "eye_iris_R", "eye_iris_left", "eye_iris_right",
        # split_eye_details 输出的是 L/R 后缀，两套命名都要登记：
        # 未登记的层会排到最后，被画到头发和衣服之上。
        "irides_left", "irides_right", "irides_center",
        "irides_L", "irides_R",
        # P1 眼细节（split_eye_details）：瞳孔在虹膜之前/同层，高光压在最上层。
        "eye_pupil_left", "eye_pupil_right",
        "eye_pupil_L", "eye_pupil_R",
        "eye_highlight_left", "eye_highlight_right",
        "eye_highlight_L", "eye_highlight_R",
        "eyelash_left", "eyelash_right",
        "eyelash_L", "eyelash_R",
        # 上下睫毛（split_eye_details）：上睫毛在上、下睫毛贴下眼睑。
        "eyelash_upper_left", "eyelash_upper_right",
        "eyelash_upper_L", "eyelash_upper_R",
        "eyelash_lower_left", "eyelash_lower_right",
        "eyelash_lower_L", "eyelash_lower_R",
        # 眼泪：合成层，画在眼睛之上。静止时**不可见**（不透明度 0），
        # 由 ParamTears × ParamTearsL/R 淡入。
        "tear_left", "tear_right",
        # 眉毛和口鼻与眼睛同属脸部，刘海、眼镜和头饰随后覆盖。
        "eyebrows", "eyebrow_L", "eyebrow_R",
        "nose", "nose_mouth",
        "mouth_cavity",
        "tongue", "teeth", "lip_lower", "lip_upper",
        "mouth",
        # 19 类的眼镜：压在眼睛之上、刘海之下。
        "eyewear",
        # 侧发（鬓角）与刘海：侧发排在刘海之下，便于转头视差与独立物理摆动。
        "hair_side_L", "hair_side_R", "hair_side_left", "hair_side_right",
        "hair_front_left", "hair_front_right",
        "hair_bangs_left", "hair_bangs_right",
        "hair_front", "hair_bangs",
        # 19 类的头饰：帽子压在头发之上。
        "headwear",
        # 上臂排在衣服/短袖之下：抬臂 ±160° 时圆弧肩球藏在袖口后，不出现平切缝或压住袖面。
        "arms",
        "arm_L",
        "arm_R",
        "arm_upper_L",
        "arm_upper_R",
        "clothes_top",
        # 19 类的上衣：与 clothes_top 同层，二者不同时出现（后端二选一）
        "topwear",
        "clothes_inner",
        "waistband",
        "waist",
        "collar",
        # 19 类的颈饰：围巾/领带压在领口之上
        "neckwear",
        "brooch",
        "sleeve_L",
        "sleeve_R",
        "tucked_sleeve_L", "tucked_sleeve_R",
        "scarf_drape",
        # 裙侧被大腿遮住的里布必须在腿后面。原有前片与裙边仍在腿前。
        "skirt_side",
        # 腿部与袜/靴排在裙子之后：踢腿/屈膝时大腿根部藏于裙下，避免大腿压穿裙面。
        "legs",
        "leg_L",
        "leg_R",
        "thigh_L", "calf_L",
        "thigh_R", "calf_R",
        "legwear",
        "sock_L",
        "sock_R",
        # 19 类的鞋
        "footwear",
        "boot_L",
        "boot_R",
        "boot_cuff_L",
        "boot_cuff_R",
        # 裙内层（split_skirt_inner）：在内衬位置、被裙子外轮廓挡住，与裙子同族。
        "skirt_inner",
        "skirt",
        "skirt_back",
        "bottomwear_back",
        "clothes_bottom",
        "skirt_front",
        "bottomwear_front",
        "skirt_hem_L",
        "skirt_hem_R",
        "skirt_hem",
        # 19 类的下装：保留兼容
        "bottomwear",
        # 小臂/袖口/手排在上衣之上：内弯 90° 时自然叠在胸前，同时盖住上臂圆弧肘球。
        "arm_lower_L",
        "arm_lower_R",
        "cuff_L",
        "cuff_R",
        "hands",
        "hand_L",
        "hand_R",
        "held_item_L", "held_item_R",
        "folded_hand_L", "folded_hand_R",
        # 19 类的手套/袖套：压在手臂与手之上
        "handwear",
        # 19 类的耳饰：与配饰同层
        "earwear",
        "accessories",
        "tail_ears",
        "effects",
        # 19 类的道具：最前排
        "objects",
    ]

    # Mask names that should receive amodal completion (regions typically
    # occluded by other parts in front of them).
    #:
    #: 19 类部位名同样要在这里登记，否则后面被压住的身体/衣服不会补画，
    #: 一做呼吸/摆臂就会从层缝里露出背景。前排层（handwear/footwear 等）不登记，
    #: 它们是被别的层遮挡的对象、不是需要补画的底层。
    AMODAL_PARTS = {
        "hair_back", "hair_back_left", "hair_back_right", "hair_mid",
        "clothes_top", "clothes_inner", "neck", "face", "face_base",
        # 19 类命名（历史兼容）
        "hair", "topwear", "bottomwear", "legwear", "neckwear",
    }

    #: 脸底层。它必须是**干净皮肤**——下面的五官由各自的网格驱动（眨眼、说话），
    #: 脸层里若留着同样的五官像素，那些参数就会"改了但看不出来"。
    #: 实测：`face.png` 在 (308,155) 的像素与 `irides_left.png` 完全相同，
    #: 于是 ParamEyeLOpen=0 时眼睛确实被压扁了，脸层又把瞳孔原样露出来。
    FACE_PARTS = ("face", "face_base")
    #: 眼内细节层的前缀与闭运算半径：这些层常被高光/睫毛/明暗线切成十几块，
    #: 导出前做闭运算把缝封住（半径 3 = 7×7 椭圆核，实测眼皮 18 块 → 3 块）。
    EYE_DETAIL_PARTS = ("eyelid", "eyewhite", "eye_white", "eye_iris", "eye_pupil",
                        "irides", "eye")
    EYE_DETAIL_CLOSE = 3
    #: 头发同理：发丝明暗把一块头发切成几块（实测 hair_back_left 5 块/0.52 →
    #: 闭 5px 后 2 块/1.00）。头发是大块，闭运算不会吃掉结构。
    HAIR_DETAIL_CLOSE = 0
    #: 画在脸上的五官层。导出脸底层时这些区域的像素要被肤色补掉。
    #:
    #: 19 类命名的 ``eyes`` 也要列上：该后端（已移除）实测在同一张立绘上
    #: ``face ∩ eyes`` = 539px（占眼睛的 32%），不擦掉的话眨眼时脸上会留着一副
    #: 没被压扁的眼睛。
    FACE_FEATURE_PARTS = (
        "eyes", "eyes_left", "eyes_right", "eyebrows", "nose", "mouth",
        # split_limb_parts 会把 19 类的 ``eyes`` 按中线改成 ``eye_white_L/R``；
        # 若随后眼白/瞳孔拆分失败，导出的就是这两个带大写后缀的名字。
        "eye_white_L", "eye_white_R",
        "eyewhite_left", "eyewhite_right", "irides_left", "irides_right", "irides_center",
        "eyelash_left", "eyelash_right", "eyelash_L", "eyelash_R",
        "eyelash_upper_L", "eyelash_upper_R", "eyelash_lower_L", "eyelash_lower_R",
        "eyelash_upper_left", "eyelash_upper_right", "eyelash_lower_left", "eyelash_lower_right",
        "eye_left", "eye_right",
        "eye_iris_left", "eye_iris_right", "eye_iris_L", "eye_iris_R", "irides_L", "irides_R",
        "eye_white_left", "eye_white_right",
        "eyebrow_L", "eyebrow_R",
        # 瞳孔与高光天然面积远小于 0.05% 画布，且已从虹膜中扣除；丢弃会在眼球中心打出白洞。
        "eye_pupil_L", "eye_pupil_R", "eye_pupil_left", "eye_pupil_right",
        "eye_highlight_L", "eye_highlight_R", "eye_highlight_left", "eye_highlight_right",
        "nose_mouth", "lip_upper", "lip_lower", "teeth", "tongue",
    )

    RIG_REQUIRED_PARTS = frozenset({
        "hand_L", "hand_R", "eyebrow_L", "eyebrow_R",
    })

    #: 补掉五官时向外扩的像素数：五官边缘有 1~2px 抗锯齿，不扩会留一圈深色描边，
    #: 眨眼/闭嘴时那一圈会露出来，看起来像"眼睛还在"。
    FEATURE_ERASE_MARGIN = 2

    #: 可见面积低于画布这个比例的层直接丢弃。实测残留过 74px 的 skirt_hem：
    #: 它既看不见，又白占一次 draw call 和一套永远空转的绑定。
    MIN_LAYER_AREA_RATIO = 0.0005

    #: 掩码闭运算半径（像素）。SAM 会把同一条缎带/薄纱切成相距 1~2px 的碎片，
    #: 闭运算把它们接回来；半径不能再大，否则会把不相干的元素粘在一起。
    MASK_CLOSE_RADIUS = 1

    #: 非五官层的孤立碎片下限（占该层总面积的比例与绝对像素取大者）。
    DUST_AREA_RATIO = 0.02
    DUST_MIN_PX = 24

    #: 擦五官时"墨线"的亮度上限：睫毛/眼线/眉线都比它暗。
    FEATURE_ERASE_INK_LUM = 110

    #: 擦五官时保留"亮且低饱和"的像素（发丝）。脸层是**实心脸形**，被后排头发
    #: 盖住的地方存的是发色；把它当五官擦掉会 inpaint 成肤色，在刘海上涂出一块
    #: 白斑（实测眼定位修好后眉毛掩码压到刘海，脸层出现 385px 白斑）。
    #: 只保留「非皮肤 + 亮度够 + 饱和度低」三种条件同时成立的像素：虹膜是亮
    #: 但高饱和（实测 0.58），睫毛/眼线是暗的，两者照常擦掉。
    FEATURE_ERASE_HAIR_SAT = 0.20

    #: 部件拆分常沿绘画边界切成零交集硬接。补画必须先认出「紧贴在后排层前面的
    #: 前排层」，否则遮挡检测要求输入已经重叠，AmodalCompleter 永远不会触发。
    #: 12px 覆盖常见抗锯齿/描边宽度，又不足以把相隔一整段肢体的层误判成遮挡。
    OCCLUSION_HARD_CUT_MARGIN = 12

    #: 遮挡补画的膨胀比上限：待补像素 / 本层可见像素。
    #:
    #: 遮挡区目前取「前排层的整块掩码」，对贴身的小部件会失控：实测脖子上方
    #: 只有 583px 可见，却因为整件上衣都被算成遮挡区而补到 38,611px（66 倍），
    #: 呼吸一动就会从领口露出一大块假脖子。超过这个倍数说明「遮挡区」其实是
    #: 别的大部件，不是本层被压住的部分——此时保留原层，宁可有缝也不造假层。
    AMODAL_MAX_EXPANSION = 20.0

    #: 旧版擦边重叠阈值，保留属性兼容性。补画范围现在统一受局部边界和封闭洞约束。
    GRAZING_OVERLAP_RATIO = 0.02

    #: 合成上眼睑：层名 -> 可以作为"眼睛可见区域"的候选层（按优先级）。
    #:
    #: 立绘里没有眼皮画稿，闭眼只能把眼球压扁——眼睛变成一坨被压扁的色块。这里合成
    #: 一张「闭眼图」：眼睛轮廓内填皮肤 + 原画自己的**上睫毛线**。
    #:
    #: 为什么不用"眼皮带下移"：带子要从眼睛上方取像素，而眼睛正上方整片是头发，
    #: 脸层在那儿存的是**发色**（不是皮肤）——照抄下来闭眼时眼睛上会留一条蓝带
    #: （实测左眼 40px 宽）。所以改成"闭眼图"：形状与颜色都在眼睛**内部**取，
    #: 绝不借用眼睛外的像素。
    EYELID_SOURCES = (
        # 眼球细节拆分后，瞳孔/高光被移出 irides_*，闭眼图的睫毛线证据仍要取自
        # 同一整只眼睛，否则 iris 只剩亮部，「暗且各通道接近」的睫毛判据全部落空，
        # 闭眼图会直接合成失败。
        ("eyelid_left",
         ("irides_left", "eyewhite_left", "eyes_left", "eye_left",
          "eye_pupil_left", "eye_pupil_L", "eye_highlight_left", "eye_highlight_L")),
        ("eyelid_right",
         ("irides_right", "eyewhite_right", "eyes_right", "eye_right",
          "eye_pupil_right", "eye_pupil_R", "eye_highlight_right", "eye_highlight_R")),
    )
    #: 睫毛线：眼球层里"暗且各通道接近"的像素（描边/睫毛），虹膜是蓝的会被排除。
    EYELID_LASH_LUM = 110
    EYELID_LASH_SPREAD = 30

    #: 腮红层：脸的颊部，由脸层原像素向暖粉偏。
    CHEEK_LAYER = "cheek"
    #: 腮红相对眼睛尺寸的几何。
    #:
    #: 必须**向外**偏：动漫脸两只眼睛本来就靠得近，若把椭圆正对眼睛中心放、
    #: 半径又开到一整个眼宽，两块会连成一条横跨鼻梁的硬边色带（实测 86x30 的
    #: 一条带子）。所以中心外移、半径收小，左右两块各自成团。
    # 颊部是独立的淡入层。半径与峰值需要同时保证小尺寸立绘在官方
    # Cubism 像素验收里有足够的可见变化，同时保持边缘柔和。
    CHEEK_RADIUS_X = 0.72
    CHEEK_RADIUS_Y = 0.50
    CHEEK_OUTWARD = 0.45
    CHEEK_CENTER_DY = 0.55
    #: 腮红最大不透明度（0..255）。半透明才像腮红，实心会像贴了两块色块。
    CHEEK_ALPHA = 150
    #: 腮红颜色 = 肤色 + 这个偏移（R 抬、G/B 压 -> 暖粉）。
    CHEEK_TINT = (18, -16, -12)

    #: 眼泪层：左右各一，画在眼睛下缘。静止时**不可见**，由 ParamTears × 左右淡入。
    #:
    #: 只做"下眼睑蓄泪"这一条薄新月：泪珠之类的圆点在小画布上会被网格采样成
    #: 方块（实测），反而比没有更难看。
    TEAR_SIDES = (("tear_left", 0), ("tear_right", 1))
    TEAR_RADIUS_X = 0.40
    TEAR_RADIUS_Y = 0.20
    TEAR_CENTER_DY = 0.02
    TEAR_ALPHA = 150
    TEAR_RGB = (196, 226, 255)

    #: 静止时**不可见**的合成层（靠不透明度键形淡入）。
    #:
    #: 这三层与闭眼图不同：闭眼图静止时被眼球完全挡住，而腮红/眼泪静止时必须靠
    #: **不透明度 0** 隐去。所以合成预览要跳过它们（否则静止画面凭空多出腮红），
    #: 质量门也不能把它们当成"越界扩张"（它们静止时根本不画）。
    REST_INVISIBLE_PARTS = (CHEEK_LAYER, "tear_left", "tear_right")

    #: 口内层：从嘴线层取形状与色调，合成"口腔内侧"。
    MOUTH_CAVITY_SOURCES = ("mouth", "mouth_outer", "mouth_line")
    MOUTH_CAVITY_NAME = "mouth_cavity"
    #: 口内色 = 嘴线色向暖红偏移的比例（嘴线通常是近黑的墨线）。
    MOUTH_CAVITY_WARMTH = 0.45

    @classmethod
    def synthesized_overlay_sources(cls) -> Dict[str, Tuple[str, ...]]:
        """合成层 → 它**取自**哪些层。

        闭眼图与口内都是拿源层的**同一块面积**造出来的（闭眼图 = 眼睛那块面积填
        皮肤 + 原画上睫毛；口内 = 嘴线那块面积填暖色），所以它们必然与源层
        100% 重叠。质量门按"谁盖住谁"判缺陷，不认识这条关系就会把设计报成越界
        扩张（实测 4 条：eyelid_* 各盖住 eyewhite_* 与 irides_*）。
        """
        out: Dict[str, Tuple[str, ...]] = {
            name: tuple(sources) for name, sources in cls.EYELID_SOURCES
        }
        out[cls.MOUTH_CAVITY_NAME] = tuple(cls.MOUTH_CAVITY_SOURCES)
        return out

    def __init__(self, device: str = "auto") -> None:
        """Initialize the composer.

        Args:
            device: Compute device forwarded to :class:`AmodalCompleter`.
        """
        self.amodal = AmodalCompleter(device=device)

    # ------------------------------------------------------------------ public

    @staticmethod
    def _restore_edges(masks, rgba, report):
        """Recover discarded source pixels only within a local part neighbourhood."""
        import cv2
        alpha = rgba[..., 3]
        if not masks or (alpha <= 8).mean() < .10:
            return
        owner = np.zeros(alpha.shape, np.int32)
        names = list(masks)
        for idx, key in enumerate(names, 1):
            owner[masks[key] & (alpha > 10)] = idx
        missing = (owner == 0) & (alpha > 10)
        if not missing.any() or not owner.any():
            return
        distance, labels = cv2.distanceTransformWithLabels(
            (owner==0).astype('uint8'), cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)
        lookup = np.zeros(int(labels.max())+1, np.int32)
        lookup[labels[owner>0]] = owner[owner>0]
        near = missing & (distance <= max(3, min(18, round(min(alpha.shape)*.014))))
        # Preserve detached ornaments supported by the actual transparent
        # source, but never pull in unrelated distant background components.
        remaining = missing & ~near
        if remaining.any():
            n, cc, stats, _ = cv2.connectedComponentsWithStats(remaining.astype("uint8"))
            for comp in range(1, n):
                x, y, w, h, count = stats[comp]
                if count < 4 or count > .004*owner.size:
                    continue
                r = np.s_[y:y+h, x:x+w]
                component = cc[r] == comp
                if distance[r][component].max() < .06 * min(alpha.shape):
                    near[r] |= component
        target = lookup[labels[near]]
        ys, xs = np.nonzero(near)
        for idx in np.unique(target):
            if idx:
                sel = target==idx
                masks[names[idx-1]][ys[sel],xs[sel]] = True
        report['local_recovery'] = {'assigned':int((target>0).sum()),
            'unassigned_above_10':int((missing & ~near & (alpha>10)).sum())}

    @staticmethod
    def _sclera_base(layer, mask, detail):
        """Continue visible sclera under the gaze disc, using only sclera colour."""
        import cv2
        if not mask.any() or not detail.any():
            return layer
        yy,xx = np.nonzero(mask|detail)
        box=np.s_[yy.min():yy.max()+1,xx.min():xx.max()+1]
        visible=mask[box]
        patch=layer[box]
        valid=visible & (patch[...,3]>200)
        if valid.sum()<8:
            return layer
        lum=patch[...,:3].mean(2)
        white=valid & (lum>=np.percentile(lum[valid],45))
        if np.median(lum[white])<135:
            return layer
        unknown=(~white).astype('uint8')
        filled=cv2.inpaint(np.ascontiguousarray(patch[...,:3]),unknown,3,cv2.INPAINT_TELEA)
        over=detail[box] & ~visible
        patch[over,:3]=filled[over]
        patch[over,3]=255
        return layer

    def compose(
        self,
        part_masks: Dict[str, np.ndarray],
        original_image: Image.Image,
        output_dir: str,
        depth_map: Optional[np.ndarray] = None,
        spine_postprocess: bool = False,
        skeleton_evidence: Optional[Dict] = None,
        orphan_assign: bool = False,
        underlay: bool = False,
        portrait_info: Optional[Dict] = None,
        portrait_raster=None,
        completion_strategy: str = "auto",
        recovered_brows: Optional[Dict] = None,
    ) -> Dict[str, Dict]:
        """Extract, complete, and save per-part RGBA layers.

        Args:
            part_masks: Mapping of part name -> boolean mask ``(H, W)``.
            original_image: Source character image (RGBA or convertible).
            output_dir: Directory in which to write ``<part>.png`` files.
            orphan_assign: If True, assign visible source pixels owned by no
                layer to a host layer (see :mod:`orphan_pixels`). Default off.
            underlay: If True, add a full-body underlay layer beneath every
                part (see :mod:`underlay`). Default off.
            recovered_brows: Optional evidence from recover_brow_masks. The
                face pass records interpolation counts in this report.

        Returns:
            Dict keyed by part name with metadata:
            ``path``, ``bbox``, ``size``, ``pixel_count``, ``mean_color``,
            ``occluded_by``, ``completed``.
        """
        if completion_strategy not in {"auto", "lama", "classical", "sd15", "sd15_materials"}:
            raise ValueError(f"Unknown completion strategy: {completion_strategy}")
        out = Path(output_dir)
        out.mkdir(parents=True, exist_ok=True)

        if original_image.mode != "RGBA":
            original_image = original_image.convert("RGBA")
        img_arr = np.array(original_image)
        h, w = img_arr.shape[:2]

        source_names = {str(name) for name in part_masks}
        brow_pair = None
        if recovered_brows and {"face", "eyebrow_L", "eyebrow_R"} <= source_names:
            brow_pair = part_masks["eyebrow_L"] | part_masks["eyebrow_R"]
            brow_skin = part_masks["face"].copy()
        completion_runs = {}
        spine_domains = {name: np.asarray(mask, dtype=bool).copy()
                         for name, mask in part_masks.items()} if spine_postprocess else None
        soft_masks = {
            str(name): np.asarray(mask)
            for name, mask in part_masks.items()
            if np.asarray(mask).dtype != np.bool_
            and np.asarray(mask).dtype.kind == "f"
        }
        part_masks, split_warnings = split_limb_parts(part_masks, (w, h))
        detail = (portrait_info or {}).get("detail", "high")
        reaching = set()
        diagonal = set()
        if detail != "basic" and not spine_postprocess:
            prior = part_masks
            part_masks = recover_reaching_sleeves(part_masks, img_arr)
            reaching = {side for side in ("L", "R")
                        if f"arm_{side}" in prior and f"arm_{side}" not in part_masks}
            part_masks, diagonal = recover_diagonal_sleeves(part_masks, img_arr)
        eye_warnings, hair_warnings = [], []
        if detail != "basic":
            part_masks, eye_warnings = split_eye_parts(part_masks, img_arr)
        part_masks, hair_warnings = split_hair_parts(part_masks)
        if (portrait_info or {}).get("garment") == "trousers" and "clothes_bottom" in part_masks:
            # Rigid hip panel follows the waist. Leg panels remain independent.
            part_masks["waist"] = part_masks.get("waist", False) | part_masks.pop("clothes_bottom")
        derived_parts = []
        if detail == "high":
            part_masks, derived_parts = split_garment_details(part_masks, (w, h), img_arr)
        # 几何细化（刘海分束 / 后侧发再分束 / 手臂分段 / 裙内层）必须排在
        # split_garment_details 之后：裙摆、腰带、袖口已经切走，剩余面积才是
        # 细化阈值的真实分母。深度前后拆分仍排在最后，作用于细化后的外层。
        # 手臂源掩码必须在肘部初切前留档：稳定化会闭运算/去碎块，复核裂缝
        # 时只能对照原始手臂，不能把稳定化新长出来的像素当成原画证据。
        arm_source_masks = {
            key: np.asarray(part_masks[key], dtype=bool).copy()
            for key in ("arm_L", "arm_R")
            if key in part_masks
        }
        joint_records: Dict[str, Dict] = {}
        refine_warnings = []
        if detail != "basic":
            part_masks, refine_warnings = refine_part_masks(
                part_masks, img_arr, joint_records=joint_records, detail=detail)
            for side in diagonal:
                overlap_sleeve_texture(part_masks, side, arm_source_masks.get(f"arm_{side}"),
                                       img_arr[:, :, 3])
        depth_warnings: List[str] = []
        if depth_map is not None:
            part_masks, depth_warnings = split_depth_parts(part_masks, depth_map)
        # 拆分之后统一收拾一遍：接回被切碎的缎带、丢掉看不见的碎层。
        # 必须放在所有 split_* 之后 —— 碎片是拆分本身产生的。
        spine_originals = None
        if spine_postprocess:
            spine_originals = {
                name: np.asarray(mask, dtype=bool).copy()
                for name, mask in part_masks.items()
                if np.asarray(mask).shape == (h, w)
            }
        part_masks = self._stabilize_masks(part_masks, (h, w))
        if not spine_postprocess:
            from .joint_seam import raised_elbow
            for side in ("L","R"):
                key = "arm_"+side
                upper, lower = "arm_upper_"+side, "arm_lower_"+side
                if key in joint_records or upper not in part_masks or lower not in part_masks:
                    continue
                a, b = part_masks[upper], part_masks[lower]
                contact = raised_elbow(a,b,part_masks.get("hand_"+side))
                if contact is None:
                    continue
                (cx,cy), radius = contact
                yy, xx = np.ogrid[:h,:w]
                # Keep the real elbow texture under the lower arm. The
                # vertical capsule routine would put a ball on the wrist.
                cap = ((xx-cx)**2+(yy-cy)**2 <= radius**2) & (img_arr[...,3]==255)
                arm_source_masks[key] = a | b
                part_masks[upper] = a | (b & cap)
                part_masks[lower] = b | (a & cap)
                reaching.add(side)
                joint_records[key] = {"pivot":[cx,cy], "upper_layer":upper,
                                      "lower_layer":lower, "overlap_px":radius}
        self._review_elbow_joints(part_masks, joint_records, arm_source_masks)
        spine_fills = {}
        spine_evidence = {}
        if spine_postprocess:
            from core.segment_engine.spine_postprocess import postprocess_masks
            from core.segment_engine.layer_quality import foreground_of

            part_masks, spine_fills, spine_evidence = postprocess_masks(
                part_masks, self.STANDARD_LAYER_ORDER, self.AMODAL_PARTS,
                originals=spine_originals, joint_records=joint_records,
                skeleton_evidence=skeleton_evidence,
                domain_masks=spine_domains,
                foreground=foreground_of(original_image),
            )
        orphan_report: Optional[Dict] = None
        if orphan_assign:
            from core.segment_engine.orphan_pixels import assign_orphan_pixels

            part_masks, soft_masks, orphan_report = assign_orphan_pixels(
                part_masks, img_arr, self.STANDARD_LAYER_ORDER, soft_masks)
            try:
                (out / "orphan_pixels.json").write_text(
                    json.dumps(orphan_report, ensure_ascii=False, indent=2),
                    encoding="utf-8")
            except OSError as exc:
                log.warning(f"orphan_pixels.json 未写出：{exc}")
        joints_by_layer = {
            layer_name: record
            for record in joint_records.values()
            for layer_name in (record.get("upper_layer"), record.get("lower_layer"))
            if layer_name
        }
        all_split_notes = (split_warnings + eye_warnings + hair_warnings
                           + refine_warnings + depth_warnings)
        for message in all_split_notes:
            log.warning(message)
        # 拆分降级证据：把「不能按语义安全拆分」的原因按部件归集，随层写进
        # manifest。此前这些事实只落在日志里，清单看不到，等于把受限推断
        # 伪装成正常检测（见 staging spec 2026-11-19 INV-A1/A2）。
        split_degraded: Dict[str, List[str]] = {}
        for note in all_split_notes:
            code = getattr(note, "code", None)
            part = getattr(note, "part", None)
            if code in DEGRADATION_CODES and part:
                split_degraded.setdefault(str(part), []).append(str(note))
        if derived_parts:
            log.info(f"Derived garment layers: {derived_parts}")

        portrait = bool(portrait_info) and not spine_postprocess
        if portrait:
            self._restore_edges(part_masks, img_arr, portrait_info)
            if ({"face", "neck"} <= part_masks.keys()
                    and not {"face", "neck"}.intersection(soft_masks)):
                self._attach_jaw_fringe(part_masks, img_arr)
            for eye in ("eyewhite_left", "eyewhite_right"):
                if ({"face", eye} <= part_masks.keys()
                        and not {"face", eye}.intersection(soft_masks)):
                    self._attach_upper_lash(part_masks, img_arr, eye)
            (out/"masks").mkdir(exist_ok=True)
        occlusion_map = self.generate_occlusion_map(part_masks)

        # 脸底层要"掏掉"的五官区域（见 FACE_PARTS 的说明）。先并起来再统一补。
        face_features = np.zeros((h, w), dtype=bool)
        for name in self.FACE_FEATURE_PARTS:
            m = part_masks.get(name)
            if m is not None:
                face_features |= np.asarray(m, dtype=bool)
        actual_features = face_features.copy()
        if face_features.any() and self.FEATURE_ERASE_MARGIN > 0 and not portrait:
            face_features = self._dilate(face_features, self.FEATURE_ERASE_MARGIN)
        # 脸层必须**包住**五官：分割给出的脸掩码只是"可见皮肤"，描线/箔发压住的那几行
        # 不在里面，于是五官层（amodal 之后还会往被遮方向长）跑到了脸外面
        # （实测图像生成素材：眼层 bbox 从 378 起、脸从 392 起 → 质量门报
        # eyes 0.00 落在 face 内）。把五官区并回脸掩码，配合下面的 _fill_holes 一起
        # 兑现"脸层是完整皮肤底"的约定。
        if face_features.any():
            for _name in self.FACE_PARTS:
                if _name in part_masks:
                    part_masks[_name] = np.asarray(part_masks[_name], dtype=bool) | face_features

        # 眼内细节层（眼皮/眼白/虹膜/瞳孔）会被高光、睫毛与明暗线切成十几块，
        # 质量门按 fragmentation 记缺陷（实测生成素材：眼皮 18 块、最大块 0.33）。
        # 闭运算把 ≤3px 的缝封住，再与**原始**角色剪影求交，避免长出轮廓。
        silhouette = np.zeros((h, w), dtype=bool)
        for _m in part_masks.values():
            silhouette |= np.asarray(_m, dtype=bool)
        for _name in list(part_masks):
            head = _name.split("_")[0]
            if portrait and head in self.EYE_DETAIL_PARTS:
                continue
            if head in self.EYE_DETAIL_PARTS:
                radius = self.EYE_DETAIL_CLOSE
            elif head in ("hair", "bangs") and self.HAIR_DETAIL_CLOSE > 0:
                radius = self.HAIR_DETAIL_CLOSE
            else:
                continue
            part_masks[_name] = self._close(
                np.asarray(part_masks[_name], dtype=bool), radius) & silhouette
            if brow_pair is not None and head in self.EYE_DETAIL_PARTS:
                part_masks[_name] &= ~brow_pair

        layers: Dict[str, Dict] = {}
        for part, mask in part_masks.items():
            mask = np.asarray(mask, dtype=bool)
            if mask.shape != (h, w):
                log.warning(f"Skipping part '{part}': mask shape {mask.shape} != image {(h, w)}")
                continue
            raw_mask = mask.copy()
            if part in self.FACE_PARTS:
                # 脸层不许有洞：五官补切扣掉的像素在导出前补回来（见 _fill_holes）。
                mask = self._fill_holes(mask)
                if portrait:
                    raw_mask &= ~actual_features
                    mask &= ~actual_features
                    for front in ("hair_front","hair_front_left","hair_front_right","hair_bangs"):
                        if front in part_masks:
                            mask &= ~part_masks[front]
                    raw_mask &= mask
            if not mask.any():
                log.debug(f"Skipping empty part '{part}'")
                continue

            # Determine occluded pixels for this part: pixels that belong to
            # a part drawn in front of this one.
            occluded_by = occlusion_map.get(part, {}).get("occluded_by", [])
            occluded_mask = np.zeros((h, w), dtype=bool)
            garment_unsupported_px = 0
            adjacent_region = self._dilate(mask, self.OCCLUSION_HARD_CUT_MARGIN)
            # 封闭洞可以深于贴边补画宽度，外部连通区域只能补到边界附近。
            enclosed = np.zeros_like(mask)
            try:
                import cv2

                exterior = np.pad((~mask).astype(np.uint8), 1, constant_values=1)
                cv2.floodFill(exterior, None, (0, 0), 2)
                enclosed = exterior[1:-1, 1:-1] == 1
            except ImportError:  # pragma: no cover
                pass
            completion_domain = (adjacent_region | enclosed) & (img_arr[..., 3] > 0)
            for other in occluded_by:
                if other in part_masks:
                    front = np.asarray(part_masks[other], dtype=bool)
                    occluded_mask |= front & completion_domain
            occluded_mask &= ~mask
            domain_evidence = None
            if part in {"clothes_top", "topwear"}:
                from .garment_completion import crossing_limb_fill
                crossing_limbs = np.zeros_like(mask)
                for name, limb_mask in part_masks.items():
                    if name.startswith(("arm_", "hand_")) or name in {"hands", "handwear"}:
                        crossing_limbs |= np.asarray(limb_mask, dtype=bool)
                limb_fill, domain_evidence = crossing_limb_fill(mask, crossing_limbs, img_arr[..., 3])
                occluded_mask |= limb_fill
            if not portrait and not spine_postprocess and part in ("face", "clothes_top"):
                from .figure_contacts import support_for
                added = support_for(part, mask, part_masks, img_arr[..., 3]) & ~occluded_mask
                if added.any():
                    occluded_mask |= added
                    occluded_by = list(dict.fromkeys([*occluded_by,
                        *(k for k, other in part_masks.items() if (other & added).any())]))
            if part in ("hair_back", "hair_back_left", "hair_back_right"):
                occluded_mask = self._limit_lock_fill(mask, occluded_mask, enclosed)
                if not portrait and not spine_postprocess and "face" in part_masks:
                    occluded_mask = self._rear_hair_overlap(
                        mask, occluded_mask, part_masks, img_arr[..., 3])
                if portrait and {"neck", "face", "clothes_top"} <= part_masks.keys():
                    occluded_mask = self._jaw_collar_overlap(
                        mask, occluded_mask, part_masks["neck"], part_masks["face"],
                        part_masks["clothes_top"])
            if portrait:
                occluded_mask &= img_arr[...,3] >= 250
                if part == 'neck' and 'face' in part_masks and portrait_info.get("jaw"):
                    jaw=portrait_info['jaw']
                    left,right,_=jaw['extent']
                    yy,xx=np.ogrid[:h,:w]
                    extended=(xx>=left)&(xx<=right)&(yy>=jaw['chin'][1]-.42*jaw['scale'])
                    occluded_mask |= extended & part_masks['face'] & (img_arr[...,3]>=250) & ~mask
                    occluded_by = list(dict.fromkeys([*occluded_by,'face']))
                if part in self.FACE_PARTS:
                    occluded_mask |= actual_features & (img_arr[...,3]>=250)
                    occluded_by=list(dict.fromkeys([*occluded_by,*(p for p in self.FACE_FEATURE_PARTS if p in part_masks)]))
            elif part == "neck" and "face" in part_masks and mask.any():
                # 运动感知型颈部遮挡补全：在全身立绘模式下同样把颈部向上伸入下巴后方、
                # 向下微伸入衣领后方，避免低头/抬头/±28°转头时下巴与衣领之间裂出黑缝。
                f_ys, f_xs = np.nonzero(part_masks["face"])
                n_ys, n_xs = np.nonzero(mask)
                if f_xs.size and n_xs.size:
                    fx0, fx1 = int(f_xs.min()), int(f_xs.max())
                    fy0, fy1 = int(f_ys.min()), int(f_ys.max())
                    fw = max(1, fx1 - fx0 + 1)
                    fh = max(1, fy1 - fy0 + 1)
                    nx0, nx1 = int(n_xs.min()), int(n_xs.max())
                    ny0, ny1 = int(n_ys.min()), int(n_ys.max())
                    band_x0 = max(nx0, fx0 + int(fw * 0.16))
                    band_x1 = min(nx1, fx1 - int(fw * 0.16))
                    if band_x1 <= band_x0 + 4:
                        band_x0, band_x1 = nx0, nx1
                    yy, xx = np.ogrid[:h, :w]
                    in_col = (xx >= band_x0) & (xx <= band_x1)
                    chin_under = in_col & (yy >= max(0, fy1 - int(fh * 0.24))) & (yy <= ny0 + 2)
                    # Opaque hair beside a chin is *behind* the neck. Treating
                    # all opaque pixels here as occluders paints rectangular
                    # skin or collar patches over the visible rear strands.
                    chin_fill = chin_under & part_masks["face"] & (img_arr[..., 3] >= 250) & ~mask
                    collar_mask = np.zeros((h, w), dtype=bool)
                    for ck in ("clothes_top", "collar"):
                        if ck in part_masks:
                            collar_mask |= part_masks[ck]
                    collar_under = in_col & (yy >= ny1 - 2) & (yy <= min(h - 1, ny1 + int(fh * 0.08))) & collar_mask & ~mask
                    neck_ext = chin_fill | collar_under
                    if neck_ext.any():
                        occluded_mask |= neck_ext
                        occluded_by = list(dict.fromkeys([*occluded_by, "face"]))
            if part == "neck" and "face" in part_masks:
                occluded_mask = self._limit_neck_fill(mask, occluded_mask, part_masks["face"])
            if part in self.FACE_PARTS and "neck" in part_masks:
                occluded_mask = self._limit_chin_fill(mask, occluded_mask, part_masks["neck"])
            if spine_postprocess:
                occluded_mask = spine_fills[part]
                occluded_by = list(dict.fromkeys(
                    list(occluded_by) + spine_evidence[part]["occluders"]))
            elif domain_evidence is not None and occluded_mask.any():
                from .garment_completion import supported_garment_fill
                supported = supported_garment_fill(mask, occluded_mask, img_arr[..., 3])
                domain_evidence["unsupported_pixels_excluded"] = int((occluded_mask & ~supported).sum())
                garment_unsupported_px = domain_evidence["unsupported_pixels_excluded"]
                occluded_mask = supported

            # 膨胀比守卫：见 AMODAL_MAX_EXPANSION 的说明。
            visible_px = int(mask.sum())
            completion_rejected = ""
            # 守卫只对**真的会补画**的层有意义。之前它对所有层生效，于是从不补画
            # 的层（口内、袖口…）也会被判成「补画不可信」→ 标成 manual_required
            # → 这些层被算进清单的缺件里，必需部件清单凭空多出几项，而这些层的
            # 像素其实全部来自原画、没有任何推断内容。
            attempts_completion = part in self.AMODAL_PARTS
            if spine_postprocess:
                attempts_completion = bool(occluded_mask.any())
            if (attempts_completion and visible_px
                    and int(occluded_mask.sum()) > self.AMODAL_MAX_EXPANSION * visible_px):
                log.warning(
                    f"'{part}' 的遮挡区 {int(occluded_mask.sum())}px 是可见区 "
                    f"{visible_px}px 的 "
                    f"{int(occluded_mask.sum()) / visible_px:.0f} 倍，判定为误把整个"
                    f"前排部件当成遮挡区，跳过补画（保留原层）"
                )
                completion_rejected = (
                    f"遮挡区 {int(occluded_mask.sum())}px 超过可见区 "
                    f"{self.AMODAL_MAX_EXPANSION:g} 倍，补画不可信")
                occluded_mask = np.zeros((h, w), dtype=bool)

            part_strategy = completion_strategy
            if completion_strategy == "sd15_materials":
                part_strategy = "sd15" if part.startswith(("hair", "clothes", "topwear", "bottomwear", "legwear", "neckwear")) else "auto"
            completed = False
            completed_pixels = 0
            completion_method: Optional[str] = None
            completion_info: Optional[Dict[str, Any]] = None
            completion_evidence: Optional[Dict] = None
            if attempts_completion and occluded_mask.any():
                try:
                    completed_layer = self.amodal.complete(
                        original_image,
                        visible_mask=mask,
                        occluded_mask=occluded_mask,
                        **({"strategy": part_strategy}
                           if part_strategy != "auto" else {}),
                        **({"waistband": part_masks["waistband"]}
                           if part == "clothes_top" and "waistband" in part_masks
                           and type(self.amodal) is AmodalCompleter else {}),
                        **({"part": (part if part_strategy == "sd15" else "hair_back")}
                           if type(self.amodal) is AmodalCompleter
                           and (part_strategy == "sd15" or part in
                                ("hair_back", "hair_back_left", "hair_back_right"))
                           else {"part": "face"} if (portrait or (type(self.amodal) is AmodalCompleter
                               and ("tucked_sleeve_R" in part_masks or "folded_hand_R" in part_masks
                                    or "folded_hand_L" in part_masks))) and part in self.FACE_PARTS else {}),
                    )
                    completed_arr = np.array(completed_layer)
                    layer_arr = self._extract_layer(img_arr, soft_masks.get(part, mask))
                    union = mask | occluded_mask
                    layer_arr[occluded_mask] = completed_arr[occluded_mask]
                    completed = True
                    completed_pixels = int((union & ~mask).sum())
                    completion_method = getattr(self.amodal, "last_method", None) or "unknown"
                    raw_info = getattr(self.amodal, "last_completion_info", None)
                    completion_info = dict(raw_info) if isinstance(raw_info, dict) else None
                    completion_evidence = getattr(self.amodal, "last_evidence", None)
                except Exception as exc:
                    if part_strategy in {"sd15", "lama"}:
                        raise RuntimeError(f"{part} 自动补画失败，未生成完整分层结果: {exc}") from exc
                    log.warning(f"Amodal completion failed for '{part}': {exc}")
                    completion_rejected = f"amodal 补画失败: {exc}"
                    layer_arr = self._extract_layer(img_arr, mask)
            else:
                layer_arr = self._extract_layer(img_arr, soft_masks.get(part, mask))

            # 生成式补画必须从真实可见区域长出来。少数 inpaint 结果会在
            # 遮挡区内凭空生成一个与可见主体完全断开的颜色块，静态图中很难
            # 发现，经过姿态变形后会变成明显的漂浮碎片。这里只清理补画的
            # 连通块，不触碰原画像素，并把清理面积记录到完成证据中。
            isolated_completion_px = 0
            if completed and not portrait and not spine_postprocess:
                layer_arr, isolated_completion_px = self._remove_isolated_completion(
                    layer_arr, mask, occluded_mask)
                # Keep the ledger in sync with the alpha that will reach the mesh.
                occluded_mask = occluded_mask & ~mask & (layer_arr[..., 3] > 0)
                completed_pixels = int(occluded_mask.sum())
                completed = completed_pixels > 0
                if not completed:
                    completion_rejected = "未保留与原画相连的有效补画像素"
                    completion_method = None
                    completion_evidence = None
            # supported_garment_fill pre-filtered unsupported islands before
            # completion; combine both counts so provenance never loses pixels
            # that were proposed and then rejected.
            removed_islands_px = int(isolated_completion_px + garment_unsupported_px)
            if removed_islands_px and not spine_postprocess:
                if completion_info is None:
                    completion_info = {}
                completion_info["isolated_components_removed_px"] = removed_islands_px

            if spine_postprocess:
                locked = self._extract_layer(img_arr, soft_masks.get(part, mask))
                layer_arr[mask] = locked[mask]
                layer_arr[~(mask | occluded_mask)] = 0
            if completed and not portrait and not spine_postprocess:
                completion_runs[part] = _pixel_runs(occluded_mask)

            if part.startswith("eyewhite_"):
                side = part.split("_")[-1]
                detail = np.zeros_like(mask)
                for k in ("irides_" + side, "eye_pupil_" + side[0].upper(), "eye_highlight_" + side[0].upper()):
                    if k in part_masks:
                        detail |= part_masks[k]
                layer_arr = self._sclera_base(layer_arr, mask, detail & (img_arr[..., 3] >= 200))
            if portrait:
                Image.fromarray(raw_mask & (img_arr[...,3]>0)).save(out/'masks'/f'{part}.source.png')
                Image.fromarray(occluded_mask if completed else np.zeros_like(mask)).save(out/'masks'/f'{part}.fill.png')
            if part in self.FACE_PARTS and face_features.any() and not (portrait and completed):
                # Eye whites/iris and mouth strokes are always removed from
                # the base face.  They are bright and low-saturation, which
                # is also the heuristic used to preserve pale hair strands.
                # Without an explicit force mask that heuristic leaves a
                # faint copy of the eyes in the face layer after a blink.
                force_features = np.zeros((h, w), dtype=bool)
                for feature_name, feature_mask in part_masks.items():
                    key = str(feature_name).lower()
                    if (key.startswith(("eye", "eyelid", "eyewhite", "irides", "iris",
                                       "mouth", "lip", "teeth", "tongue", "nose"))):
                        force_features |= np.asarray(feature_mask, dtype=bool)
                layer_arr = self._erase_features(
                    layer_arr, mask, face_features, force_mask=force_features)
                if part == "face" and brow_pair is not None:
                    from .brow_recovery import restore_brow_base
                    restore_brow_base(layer_arr, img_arr, brow_skin, brow_pair,
                                      recovered_brows, self.FEATURE_ERASE_MARGIN)

            if spine_postprocess:
                layer_arr[mask] = locked[mask]

            path = out / f"{part}.png"
            Image.fromarray(layer_arr, "RGBA").save(path)

            pixels = layer_arr[..., 3] > 0
            ys, xs = np.where(pixels)
            bbox = (int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())) if len(xs) else (0, 0, 0, 0)
            if pixels.any():
                mean_color = tuple(int(c) for c in layer_arr[pixels][:, :3].mean(axis=0))
            else:
                mean_color = (0, 0, 0)

            layers[part] = {
                "name": part,
                "path": str(path),
                "bbox": bbox,
                "size": (int(bbox[2] - bbox[0] + 1), int(bbox[3] - bbox[1] + 1)),
                "pixel_count": int(pixels.sum()),
                "mean_color": mean_color,
                "occluded_by": list(occluded_by),
                "completed": completed,
                # 补全证据：面积可核对；失败/被守卫拦下时该层必须人工复核。
                "completed_pixels": completed_pixels,
                "completion_rejected": completion_rejected,
                # 补画方法与基线可信度：让「这块是推断出来的」可核对、可排序。
                # 方法与置信度成对出现，缺失即契约违规（见 spec INV-A3）。
                "completion_method": completion_method,
                "completion_confidence": (
                    self.amodal.COMPLETION_CONFIDENCE.get(completion_method, 0.0)
                    if completion_method else None
                ),
                **({"completion_info": completion_info} if completion_info is not None else {}),
                "completion_strategy": part_strategy,
                **({"completion_domain_evidence": domain_evidence} if domain_evidence is not None else {}),
                **({"completion_evidence": completion_evidence} if completion_evidence is not None else {}),
                # 内容证据与上面的方法先验分开：先验是「这个方法一般多可信」，
                # 这里记录「这一块补得怎么样」（边界连续性 + 调色板一致性）。
                "completion_content_score": (
                    completion_evidence.get("content_score")
                    if completion_evidence else None
                ),
                "completion_boundary_score": (
                    completion_evidence.get("boundary_score")
                    if completion_evidence else None
                ),
                "completion_hole_pixels": (
                    int(completion_evidence.get("hole_pixels", 0))
                    if completion_evidence else None
                ),
                # 语义风险证据：邻域支撑（洞四周是不是本层像素）与纹理保持
                # （补画有没有把纹理抹成平板）——这两项专门覆盖「局部连续但
                # 语义错误」的补画；semantic_flags 是机器可读的失分原因。
                "completion_support_score": (
                    completion_evidence.get("support_score")
                    if completion_evidence else None
                ),
                "completion_texture_score": (
                    completion_evidence.get("texture_score")
                    if completion_evidence else None
                ),
                "completion_semantic_flags": (
                    list(completion_evidence.get("semantic_flags") or [])
                    if completion_evidence else []
                ),
                # 拆分降级证据：部件无法按语义安全拆分时，原因原文随层写出。
                "split_warnings": list(split_degraded.get(part, [])),
                "split_limited": bool(split_degraded.get(part)),
                "status": ("completed" if completed
                           else "manual_required" if completion_rejected else None),
                "provenance": ("amodal_completion" if completed
                               else "amodal_untrusted" if completion_rejected else None),
            }
            # 剩余像素归属的证据：并入该层的孤儿像素数（开关关闭时不存在）。
            assigned_px = (orphan_report or {}).get("per_layer", {}).get(part)
            if assigned_px:
                layers[part]["orphan_assigned_px"] = int(assigned_px)
            if spine_postprocess:
                proof = dict(spine_evidence[part])
                proof["planned_pixels"] = proof["inferred_pixels"]
                proof["inferred_pixels"] = completed_pixels
                proof["inferred_runs"] = []
                if completion_rejected:
                    proof["degradation"] = "completion_failed_or_rejected"
                    if part == "neck":
                        proof["clavicle_extension_verified"] = False
                        if "target_validation" in proof:
                            proof["target_validation"]["connected_target_reached"] = False
                if completed:
                    for y in np.flatnonzero(occluded_mask.any(axis=1)):
                        xs = np.flatnonzero(occluded_mask[y])
                        groups = np.split(xs, np.flatnonzero(np.diff(xs) > 1) + 1)
                        proof["inferred_runs"].extend(
                            [int(y), int(group[0]), int(group[-1]) + 1]
                            for group in groups)
                layers[part]["spine_postprocess"] = proof
            joint = joints_by_layer.get(part)
            if joint is not None:
                # 层条目只带 id 与内部完整记录；build_manifest 会把完整记录
                # 收到顶层 joints，避免上下两层各复制一份逐角度诊断。
                layers[part]["joint_id"] = joint.get("joint_id")
                layers[part]["joint"] = joint
                if joint.get("folded_material"):
                    layers[part]["split_warnings"].append("折臂按腕部接触和材质边界拆分，需复核被遮挡的上臂")
                    layers[part]["review_required"] = True
                    layers[part]["provenance"] = "folded_cuff_material_edge"
            log.debug(
                f"  layer {part:14s} pixels={layers[part]['pixel_count']:>7d} "
                f"bbox={bbox} completed={completed}"
            )

        # Rescue a disconnected second stroke before mouth measurements and
        # before writing the final provenance. Never fabricate visible lip art.
        if "mouth" in layers and "face" in layers and not any(
                n in layers for n in ("mouth_cavity", "lip_upper", "lip_lower",
                                      "teeth", "tongue", "mouth_inner")):
            from core.lip_stroke import recover_smile
            available = {}
            for name in ("mouth", "face", "eyewhite_left", "eyewhite_right",
                         "eye_pupil_L", "eye_pupil_R", "eyes_left", "eyes_right"):
                if name in layers and (source := self._layer_array(layers, name)) is not None:
                    available[name] = Image.fromarray(source)
            recovered = recover_smile(available)
            if recovered:
                for name, image in recovered.items():
                    updated = np.asarray(image)
                    self._write_updated_layer(layers, name, updated)
                    if getattr(self, "_array_cache", None) is not None:
                        self._array_cache[layers[name]["path"]] = updated
                log.info("从脸部原图取回独立嘴角笔画，已修复下方肤色")
        self._complete_occluded_irises(layers, img_arr, h, w)

        if brow_pair is not None:
            synthesized = self.synthesize_face_geometry(
                layers, h, w, out, brow_context=(brow_skin, recovered_brows))
        else:
            synthesized = self.synthesize_face_geometry(layers, h, w, out)
        if synthesized:
            log.info(f"合成表情图层（眼睑/口内）：{synthesized}")

        if not portrait and not spine_postprocess and {"thigh_L", "thigh_R"} <= layers.keys():
            from .motion_contacts import make_skirt_lining

            lining = make_skirt_lining(part_masks, img_arr)
            if lining is not None:
                info = self._store_layer(layers, out, "skirt_side", lining)
                info.update(occluded_by=["thigh_L", "thigh_R"], completed=True,
                            completion_method="bilateral_fabric_interpolation",
                            completed_pixels=info["pixel_count"], provenance="synthesized")
                synthesized.append("skirt_side")

        # A flat synthetic cap can borrow the colour of a nearby ribbon.
        # The recovered sleeves already use source fabric at the seam.
        reaching.update(diagonal)
        cap_layers = ({k: v for k, v in layers.items()
                       if not (k.startswith(("arm_upper_", "arm_lower_")) and k[-1] in reaching)}
                      if reaching else layers)
        capped = self.synthesize_limb_joint_caps(cap_layers, h, w, out)
        if capped:
            log.info(f"已补全四肢关节圆球重叠：{capped}")
            seen_joints = set()
            for info in layers.values():
                joint = info.get("joint")
                if not isinstance(joint, dict):
                    continue
                jid = joint.get("joint_id")
                if jid in seen_joints:
                    continue
                seen_joints.add(jid)
                upper_arr = self._layer_array(layers, str(joint.get("upper_layer") or ""))
                lower_arr = self._layer_array(layers, str(joint.get("lower_layer") or ""))
                if upper_arr is not None and lower_arr is not None and upper_arr.shape[:2] == lower_arr.shape[:2]:
                    joint["post_cap_overlap_px"] = int(
                        ((upper_arr[..., 3] > 0) & (lower_arr[..., 3] > 0)).sum()
                    )

        # 垫底层放在部件循环和合成层之后：它不是被检测/拆出来的部件，不走
        # 遮挡补画；但要在来源记账之前登记，才会被标成 derived 并留下校验和。
        if portrait:
            self._finish_portrait_joints(layers,img_arr,portrait_info)
        if underlay:
            self._add_underlay(layers, original_image, out)

        # 来源记账：拆分/合成出来的层不能冒充检测结果。检测层由调用方（自定义
        # 分层模型的 parts_report）补 provenance/confidence；这里只负责把「相对输入新增」
        # 的层标成 derived，并给每层留下可追溯的 source_mask。
        for part, info in layers.items():
            info.setdefault("source_mask", part)
            if part in source_names and part not in synthesized:
                continue
            info.setdefault(
                "provenance",
                "synthesized" if part in synthesized else "derived_geometry",
            )
            info.setdefault("status", "derived")
            info.setdefault("derived", True)

        if depth_map is not None:
            attach_depths(layers, part_masks, depth_map)

        provenance = {name: {
            "bbox": list(info["bbox"]),
            "origin": [0, 0],
            "synthetic_layer": bool(name in synthesized or info.get("synthesized")),
            "synthesized": bool(info.get("synthesized") or info.get("completed")),
            "alpha_checksum": hashlib.sha256(
                np.asarray(Image.open(info["path"]).convert("RGBA"))[:, :, 3].tobytes()
            ).hexdigest(),
        } for name, info in layers.items()}
        claimed = np.zeros((h, w), dtype=bool)
        for name, info in layers.items():
            material = (info.get("joint") or {}).get("folded_material")
            if material:
                provenance[name]["folded_material"] = material
            with Image.open(info["path"]) as image:
                final = np.asarray(image.convert("RGBA"))
            occupied = final[..., 3] > 0
            altered = occupied & np.any(final != img_arr, axis=2)
            if portrait:
                src=out/'masks'/f'{name}.source.png'
                fill=out/'masks'/f'{name}.fill.png'
                if name not in part_masks or not src.exists() or name in synthesized:
                    Image.fromarray(np.zeros_like(occupied)).save(src)
                    Image.fromarray(np.zeros_like(occupied)).save(fill)
                with Image.open(src) as saved:
                    source_mask=np.asarray(saved,dtype=bool)
                with Image.open(fill) as saved:
                    inferred=np.asarray(saved,dtype=bool)
                extra=occupied & ~inferred & (~source_mask | altered)
                # A pixel replaced by a joint underlay is no longer copied
                # from the source. The three ownership masks are disjoint.
                source_mask = source_mask & occupied & ~inferred & ~extra
                Image.fromarray(source_mask).save(src)
                from .neural import source_evidence
                evidence = source_evidence(name,source_mask,portrait_info,portrait_raster)
                if evidence:
                    info["segmentation_evidence"] = evidence
                    provenance[name]["segmentation_evidence"] = evidence
                    info["confidence"] = evidence["mean_support"]
                    if evidence["supported_pixels"] and not info.get("provenance"):
                        info["provenance"] = ("traced_contour" if evidence.get("scope")=="jaw_and_skin"
                                              else "schp_guided_geometry")
                        info["status"] = "derived"
                        info["derived"] = True
                    if (evidence["support_fraction"] < .25 or
                            evidence.get("landmark_box_coverage", 1) < .35):
                        info["status"] = "manual_required"
                        info.setdefault("split_warnings",[]).append("上级语义区域与图层重合不足，请检查边界和归属")
                Image.fromarray(extra).save(out/'masks'/f'{name}.derived.png')
                info['masks']={'source':f'masks/{name}.source.png','fill':f'masks/{name}.fill.png',
                               'derived':f'masks/{name}.derived.png','derived_pixels':int(extra.sum()),
                               'fill_pixels':int(inferred.sum()),'source_pixels':int(source_mask.sum())}
                provenance[name]['masks']=info['masks']
            runs = []
            for y in np.flatnonzero(altered.any(axis=1)):
                xs = np.flatnonzero(altered[y])
                groups = np.split(xs, np.flatnonzero(np.diff(xs) > 1) + 1)
                runs.extend([int(y), int(group[0]), int(group[-1]) + 1]
                            for group in groups)
            provenance[name]["pixel_evidence"] = {
                "copied_pixels": int((occupied & ~altered).sum()),
                "altered_pixels": int(altered.sum()),
                "altered_runs": runs,
                "completion_runs": completion_runs.get(name, []),
                "completion_method": info.get("completion_method"),
                "completion_rejected": info.get("completion_rejected", ""),
                "meaning": "RGBA equality to source; copied does not prove semantic ownership",
            }
            if name not in self.REST_INVISIBLE_PARTS:
                claimed |= occupied
        if spine_postprocess:
            for name, info in layers.items():
                if "spine_postprocess" in info:
                    provenance[name]["spine_postprocess"] = info["spine_postprocess"]
        (out / "layer_provenance.json").write_text(
            json.dumps({"layers": provenance, "pixel_evidence": {
                "source_foreground_pixels": int((img_arr[..., 3] > 0).sum()),
                "unclaimed_source_pixels": int(((img_arr[..., 3] > 0) & ~claimed).sum()),
            }}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

        log.success(f"Composed {len(layers)} layers into {out}")
        return layers

    def _add_underlay(
        self,
        layers: Dict[str, Dict],
        source: Image.Image,
        dest: Path,
    ) -> None:
        """生成通用垫底层，并按合成层的方式落盘登记（见 :mod:`underlay`）。"""
        # 局部导入与脊柱后处理同理，避免包初始化环。
        from core.segment_engine.layer_quality import foreground_of
        from core.segment_engine.underlay import build_underlay

        built = build_underlay(np.array(source), foreground_of(source))
        if built is None:
            log.warning("源图没有透明轮廓，无法生成垫底层：已跳过（underlay）")
            return
        rgba, stats = built
        info = self._store_layer(layers, dest, self.UNDERLAY_LAYER, rgba)
        # 像素全部取自原图，没有任何补画，不算合成层。
        info["synthesized"] = False
        info["underlay"] = True
        info["underlay_stats"] = stats
        log.info(f"垫底层 {self.UNDERLAY_LAYER}：不透明像素 {stats['solid_pixels']} px")

    @staticmethod
    def _sample_strip_skin_rgb(arr: np.ndarray, y0: int, y1: int) -> Optional[np.ndarray]:
        """Sample interior limb color from rows [y0, y1), excluding dark ink outlines."""
        h = arr.shape[0]
        r0 = max(0, min(h, int(y0)))
        r1 = max(r0, min(h, int(y1)))
        if r1 <= r0:
            return None
        band = arr[r0:r1]
        alpha = band[..., 3] >= 128
        if not alpha.any():
            return None
        rgb = band[alpha, :3].astype(np.float32)
        luma = 0.299 * rgb[:, 0] + 0.587 * rgb[:, 1] + 0.114 * rgb[:, 2]
        bright = rgb[luma >= 135.0]
        if bright.shape[0] >= max(8, rgb.shape[0] // 4):
            pool = bright
        else:
            interior = rgb[luma >= 95.0]
            pool = interior if interior.shape[0] >= max(8, rgb.shape[0] // 5) else rgb
        return np.median(pool, axis=0).astype(np.uint8)

    @staticmethod
    def _seam_band_span(mask: np.ndarray, y_center: int, half_h: int = 8) -> Optional[Tuple[float, float]]:
        h = mask.shape[0]
        r0 = max(0, y_center - half_h)
        r1 = min(h, y_center + half_h + 1)
        if r1 <= r0:
            return None
        _ys, xs = np.nonzero(mask[r0:r1])
        if xs.size == 0:
            return None
        return float(np.percentile(xs, 3)), float(np.percentile(xs, 97))

    @staticmethod
    def _write_updated_layer(layers: Dict[str, Dict], name: str, arr: np.ndarray) -> None:
        info = layers.get(name)
        if not isinstance(info, dict):
            return
        path = info.get("path")
        if path:
            Image.fromarray(arr, "RGBA").save(path)
        vis = arr[..., 3] > 0
        if vis.any():
            ys, xs = np.nonzero(vis)
            bbox = (int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max()))
            info["bbox"] = bbox
            info["size"] = (bbox[2] - bbox[0] + 1, bbox[3] - bbox[1] + 1)
            info["pixel_count"] = int(vis.sum())
            info["mean_color"] = tuple(int(c) for c in arr[vis, :3].mean(axis=0))

    def _finish_portrait_joints(self, layers, rgba, report):
        """Seat hip sockets under trousers and lock shared elbow pixels.

        Only pixels already behind an opaque limb are allowed. The overlap
        uses real garment/skin texels, so rest compositing remains identical.
        """
        waist = self._layer_array(layers, "waist")
        if waist is not None:
            waist = waist.copy()
        updates = {}
        for side in ("L", "R"):
            upper,lower = f"arm_upper_{side}", f"arm_lower_{side}"
            a,b = self._layer_array(layers,upper),self._layer_array(layers,lower)
            if a is not None and b is not None:
                overlap = (a[...,3]>0)&(b[...,3]>0)
                different = overlap & np.any(a!=b,axis=2)
                if different.any():
                    # Keep a single visible owner on antialiased contours.
                    a,b=a.copy(),b.copy()
                    near = different & (rgba[...,3]==255)
                    a[near]=b[near]=rgba[near]
                    a[different & ~near]=0
                    for name,arr in ((upper,a),(lower,b)):
                        self._write_updated_layer(layers,name,arr)
                    updates[upper]={"matched_elbow":int(near.sum()),
                                    "single_owner":int((different&~near).sum())}
                    joint = layers[upper].get("joint")
                    if joint:
                        joint["post_cap_overlap_px"]=int(((a[...,3]>0)&(b[...,3]>0)).sum())
            if waist is None:
                continue
            thigh = self._layer_array(layers,f"thigh_{side}")
            if thigh is None:
                continue
            mask = thigh[...,3]>128
            rows = np.flatnonzero(mask.sum(1)>max(4,mask.sum(1).max()*.32))
            if len(rows)<12:
                continue
            y = int(rows[0])
            xs = np.where(mask[y:y+min(10,len(rows))])[1]
            x0,x1 = int(xs.min()),int(xs.max())
            radius = max(4,(x1-x0)*.5)
            x = (x0+x1)*.5
            if not (waist[max(0,y-12):y+2,x0:x1+1,3]>0).any():
                continue
            yy,xx=np.ogrid[:mask.shape[0],:mask.shape[1]]
            patch=(((xx-x)/(radius*1.08))**2+((yy-y)/(radius*1.05))**2<=1)
            patch &= (waist[...,3]==0)&(thigh[...,3]==255)&(rgba[...,3]==255)
            waist[patch]=rgba[patch]
            updates[f"hip_{side}"]={"underlap_pixels":int(patch.sum()),"seam":[round(x),y]}
        if waist is not None and any(k.startswith('hip_') for k in updates):
            self._write_updated_layer(layers,'waist',waist)
        if updates:
            report["joint_repairs"]=updates

    def synthesize_limb_joint_caps(
        self,
        layers: Dict[str, Dict],
        h: int,
        w: int,
        out: Optional[Path] = None,
    ) -> List[str]:
        """为肩/肘/腕/髋/膝/踝补画静止不可见的圆弧关节球重叠垫片。

        所有垫片**只写入目标层原本 ``alpha == 0`` 的像素**，且一律画在
        ``STANDARD_LAYER_ORDER`` 中**更靠后（下方）**的那一节肢体上：
        * 肩球画在 ``arm_upper_*``（藏在 ``clothes_top`` 短袖下，并裁剪到 ``clothes_top`` 掩码内）；
        * 肘球画在 ``arm_upper_*``（圆心在肘缝，半径覆盖前臂半宽，藏在 ``arm_lower_*`` 下）；
        * 腕垫画在 ``arm_lower_*``（藏在 ``cuff_*`` / ``hand_*`` 下）；
        * 髋延伸画在 ``thigh_*``（藏在 ``skirt_inner`` / ``clothes_bottom`` / ``skirt_hem_*`` 下，裁剪到裙掩码内）；
        * 膝球画在 ``thigh_*``（圆心在膝缝，半径覆盖小腿半宽，藏在 ``calf_*`` 下）；
        * 踝垫画在 ``calf_*``（藏在 ``sock_*`` 下）。

        因此**静止帧逐像素不变**，同时在 ±160° 抬臂、±135° 弯肘、±90° 踢腿、±120° 屈膝时
        消除硬切 0px 重叠造成的三角裂口与关节断裂。
        """
        updated: List[str] = []
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)

        def _load(name: str) -> Optional[np.ndarray]:
            arr = self._layer_array(layers, name)
            return arr.copy() if arr is not None else None

        def _paint_disk(arr: np.ndarray, cx: float, cy: float, radius: float,
                        color: np.ndarray, clip: Optional[np.ndarray] = None) -> int:
            if radius <= 1.0:
                return 0
            x0 = max(0, int(np.floor(cx - radius - 1)))
            x1 = min(w, int(np.ceil(cx + radius + 2)))
            y0 = max(0, int(np.floor(cy - radius - 1)))
            y1 = min(h, int(np.ceil(cy + radius + 2)))
            if x1 <= x0 or y1 <= y0:
                return 0
            d = np.hypot(xx[y0:y1, x0:x1] - cx, yy[y0:y1, x0:x1] - cy)
            region = arr[y0:y1, x0:x1]
            paint = (d <= radius) & (region[..., 3] == 0)
            if clip is not None:
                paint &= clip[y0:y1, x0:x1]
            if not paint.any():
                return 0
            # Soft 1.2px AA outer edge
            edge_a = np.clip((radius + 0.6 - d) / 1.2, 0.0, 1.0)
            region[paint, :3] = color
            region[paint, 3] = np.clip(edge_a[paint] * 255.0, 180, 255).astype(np.uint8)
            return int(paint.sum())

        def _paint_capsule(arr: np.ndarray, x0: float, x1: float, y_top: float, y_bot: float,
                           color: np.ndarray, clip: Optional[np.ndarray] = None) -> int:
            cx = (x0 + x1) / 2.0
            rx = max(4.0, (x1 - x0) / 2.0)
            bx0 = max(0, int(np.floor(cx - rx - 1)))
            bx1 = min(w, int(np.ceil(cx + rx + 2)))
            by0 = max(0, int(np.floor(y_top - 1)))
            by1 = min(h, int(np.ceil(y_bot + 2)))
            if bx1 <= bx0 or by1 <= by0:
                return 0
            ly = yy[by0:by1, bx0:bx1]
            lx = xx[by0:by1, bx0:bx1]
            # Rounded cap at top, straight sides down to y_bot
            cap_cy = y_top + min(rx, max(1.0, (y_bot - y_top) * 0.5))
            in_body = (ly >= cap_cy) & (ly <= y_bot) & (np.abs(lx - cx) <= rx)
            in_top = (ly < cap_cy) & (((lx - cx) / rx) ** 2 + ((ly - cap_cy) / max(1.0, cap_cy - y_top)) ** 2 <= 1.0)
            region = arr[by0:by1, bx0:bx1]
            paint = (in_body | in_top) & (region[..., 3] == 0)
            if clip is not None:
                paint &= clip[by0:by1, bx0:bx1]
            if not paint.any():
                return 0
            region[paint, :3] = color
            region[paint, 3] = 255
            return int(paint.sum())

        clothes_top = _load("clothes_top")
        shirt_mask = (clothes_top[..., 3] > 16) if clothes_top is not None else None
        skirt_mask = np.zeros((h, w), dtype=bool)
        for sk in (
            "skirt_inner", "clothes_bottom", "skirt", "skirt_front",
            "skirt_back", "bottomwear", "skirt_hem_L", "skirt_hem_R", "waistband",
        ):
            sk_arr = self._layer_array(layers, sk)
            if sk_arr is not None:
                skirt_mask |= (sk_arr[..., 3] > 16)
        has_skirt = bool(skirt_mask.any())

        for side in ("L", "R"):
            # ---- Arm: shoulder cap + elbow ball on arm_upper, wrist overlap on arm_lower ----
            u_name, l_name = f"arm_upper_{side}", f"arm_lower_{side}"
            u_arr, l_arr = _load(u_name), _load(l_name)
            c_arr = _load(f"cuff_{side}")
            h_arr = _load(f"hand_{side}")
            if u_arr is not None:
                u_mask = u_arr[..., 3] > 16
                if u_mask.any():
                    u_ys, u_xs = np.nonzero(u_mask)
                    uy0, uy1 = int(u_ys.min()), int(u_ys.max())
                    changed = 0
                    # 1) Shoulder ball tucked strictly inside clothes_top (sleeve)
                    if shirt_mask is not None:
                        top_span = self._seam_band_span(u_mask, uy0 + 6, 8)
                        s_col = self._sample_strip_skin_rgb(u_arr, uy0 + 6, uy0 + 28)
                        if top_span is not None and s_col is not None:
                            tx0, tx1 = top_span
                            tcx = (tx0 + tx1) / 2.0
                            r = float(np.clip((tx1 - tx0) * 0.50 + 2.0, 14.0, 28.0))
                            changed += _paint_disk(u_arr, tcx, uy0 + 4.0, r, s_col, clip=shirt_mask)
                    # 2) Elbow ball centered at upper/lower seam (full disk hidden behind arm_lower at rest)
                    # A verified elbow overlap already contains real pixels.
                    # Do not paint a second synthetic disk over its seam.
                    seam = layers[u_name].get("joint") or layers.get(l_name, {}).get("joint") or {}
                    # The top edge of a raised forearm is its wrist. The
                    # measured shared elbow disk already exists at the bend.
                    if (l_arr is not None and seam.get("status") != "passed"
                            and not seam.get("folded_material")):
                        l_mask = l_arr[..., 3] > 16
                        if l_mask.any():
                            l_ys, _ = np.nonzero(l_mask)
                            ly0 = int(l_ys.min())
                            ey = int(round((uy1 + ly0) / 2.0))
                            u_span = self._seam_band_span(u_mask, uy1 - 4, 8)
                            l_span = self._seam_band_span(l_mask, ly0 + 4, 8)
                            e_col = self._sample_strip_skin_rgb(u_arr, uy1 - 14, uy1 + 1)
                            if u_span and l_span and e_col is not None:
                                ex = ((u_span[0] + u_span[1]) / 2.0 + (l_span[0] + l_span[1]) / 2.0) / 2.0
                                ew = max(u_span[1] - u_span[0], l_span[1] - l_span[0])
                                r = float(np.clip(ew * 0.50 + 2.0, 12.0, 30.0))
                                # Lower semicircle clipped to nothing (acts as round joint during ±135° bend)
                                # and is fully covered at rest by arm_lower drawn in front.
                                changed += _paint_disk(u_arr, ex, float(ey), r, e_col)
                    if changed > 0:
                        self._write_updated_layer(layers, u_name, u_arr)
                        updated.append(u_name)

            if l_arr is not None:
                l_mask = l_arr[..., 3] > 16
                wrist_clip = np.zeros((h, w), dtype=bool)
                if c_arr is not None:
                    wrist_clip |= (c_arr[..., 3] > 16)
                if h_arr is not None:
                    wrist_clip |= (h_arr[..., 3] > 16)
                if l_mask.any() and wrist_clip.any():
                    l_ys, _ = np.nonzero(l_mask)
                    ly1 = int(l_ys.max())
                    w_span = self._seam_band_span(l_mask, ly1 - 4, 8)
                    w_col = self._sample_strip_skin_rgb(l_arr, ly1 - 14, ly1 + 1)
                    if w_span and w_col is not None:
                        px = _paint_capsule(l_arr, w_span[0], w_span[1], float(ly1 - 2), float(ly1 + 16), w_col, clip=wrist_clip)
                        if px > 0:
                            self._write_updated_layer(layers, l_name, l_arr)
                            updated.append(l_name)

            # ---- Leg: hip extension + knee ball on thigh, ankle overlap on calf ----
            th_name, ca_name = f"thigh_{side}", f"calf_{side}"
            th_arr, ca_arr = _load(th_name), _load(ca_name)
            sk_arr = _load(f"sock_{side}")
            if th_arr is not None:
                th_mask = th_arr[..., 3] > 16
                if th_mask.any():
                    th_ys, _ = np.nonzero(th_mask)
                    ty0, ty1 = int(th_ys.min()), int(th_ys.max())
                    changed = 0
                    # 1) Hip extension tucked strictly under skirt (zero rest change, no gap during ±90° kick)
                    if has_skirt:
                        h_span = self._seam_band_span(th_mask, ty0 + 12, 12)
                        h_col = self._sample_strip_skin_rgb(th_arr, ty0 + 10, ty0 + 36)
                        if h_span and h_col is not None:
                            changed += _paint_capsule(
                                th_arr, h_span[0], h_span[1], float(max(0, ty0 - 52)), float(ty0 + 14),
                                h_col, clip=skirt_mask,
                            )
                    # 2) Knee ball centered at thigh/calf seam (full disk hidden behind calf at rest)
                    if ca_arr is not None:
                        ca_mask = ca_arr[..., 3] > 16
                        if ca_mask.any():
                            ca_ys, _ = np.nonzero(ca_mask)
                            cy0 = int(ca_ys.min())
                            ky = int(round((ty1 + cy0) / 2.0))
                            t_span = self._seam_band_span(th_mask, ty1 - 6, 10)
                            c_span = self._seam_band_span(ca_mask, cy0 + 6, 10)
                            k_col = self._sample_strip_skin_rgb(th_arr, ty1 - 18, ty1 + 1)
                            if t_span and c_span and k_col is not None:
                                kx = ((t_span[0] + t_span[1]) / 2.0 + (c_span[0] + c_span[1]) / 2.0) / 2.0
                                kw = max(t_span[1] - t_span[0], c_span[1] - c_span[0])
                                r = float(np.clip(kw * 0.50 + 2.0, 16.0, 36.0))
                                # A cap may only extend into pixels already owned
                                # by the calf. Preserve its actual texture and AA
                                # instead of adding a flat disk to the silhouette.
                                support = ca_arr
                                if 1 < cy0 - ty1 <= 4:
                                    # Repair only a narrow missing cut row between
                                    # touching limb columns, using the calf texels.
                                    support = ca_arr.copy()
                                    columns = th_mask[ty1] & ca_mask[cy0]
                                    for row in range(ty1 + 1, cy0):
                                        support[row, columns] = ca_arr[cy0, columns]
                                knee_clip = support[..., 3] > 16
                                empty = th_arr[..., 3] == 0
                                changed += _paint_disk(th_arr, kx, float(ky), r, k_col, clip=knee_clip)
                                introduced = empty & (th_arr[..., 3] > 0)
                                th_arr[introduced] = support[introduced]
                    if changed > 0:
                        self._write_updated_layer(layers, th_name, th_arr)
                        updated.append(th_name)

            if ca_arr is not None and sk_arr is None and f"boot_cuff_{side}" in layers:
                from .motion_contacts import overlap_boot_cuff

                if overlap_boot_cuff(ca_arr, _load(f"boot_cuff_{side}")):
                    self._write_updated_layer(layers, ca_name, ca_arr)
                    updated.append(ca_name)
            if ca_arr is not None and sk_arr is not None:
                ca_mask = ca_arr[..., 3] > 16
                sock_mask = sk_arr[..., 3] > 16
                if ca_mask.any() and sock_mask.any():
                    ca_ys, _ = np.nonzero(ca_mask)
                    cy1 = int(ca_ys.max())
                    a_span = self._seam_band_span(ca_mask, cy1 - 6, 10)
                    a_col = self._sample_strip_skin_rgb(ca_arr, cy1 - 16, cy1 + 1)
                    if a_span and a_col is not None:
                        px = _paint_capsule(
                            ca_arr, a_span[0], a_span[1], float(cy1 - 2), float(cy1 + 18),
                            a_col, clip=sock_mask,
                        )
                        if px > 0:
                            self._write_updated_layer(layers, ca_name, ca_arr)
                            updated.append(ca_name)

        return updated

    def synthesize_face_geometry(
        self,
        layers: Dict[str, Dict],
        h: int,
        w: int,
        out: Optional[Path] = None,
        *,
        brow_context=None,
    ) -> List[str]:
        """合成「闭眼图」「口内」「腮红」「眼泪」四类层，返回新增的层名。

        立绘里没有这些画稿：眼睛是睁开的、嘴是闭着的、没有腮红和眼泪。缺了它们，
        眨眼只能把眼球压扁，张嘴只能把墨线撑粗，`ParamCheek` / `ParamTears*` 更是
        改了也毫无反应。

        两种截然不同的"静止不可见"策略：
        * **被挡住**：闭眼图与口内靠更靠前的图层遮住（静止逐像素不变）。
        * **不透明度 0**：腮红与眼泪静止时是透明的（``rest_opacity=0``），由参数
          键形在运行时淡入。它们不参与"静止逐像素不变"的证明，而是靠
          ``REST_INVISIBLE_PARTS`` 与预览端跳过。

        合成失败（缺脸层/缺眼睛层/层为空）一律**不产出**，不交半层。
        """
        made: List[str] = []
        if not layers:
            return made
        dest = Path(out) if out is not None else Path(
            next(iter(layers.values()))["path"]).parent
        self._array_cache: Dict[str, Optional[np.ndarray]] = {}
        # 眼睛层合成缓存（见 _eye_solid）：同一侧眼睛在一次合成里被三个
        # 调用方各合成一遍，缓存后只算一次。生命周期与 _array_cache 一致。
        self._eye_cache: Dict[tuple, tuple] = {}
        try:
            return self._synthesize_layers(layers, h, w, dest, made, brow_context)
        finally:
            self._array_cache = None
            self._eye_cache = None

    def _synthesize_layers(self, layers: Dict[str, Dict], h: int, w: int,
                           dest: Path, made: List[str], brow_context=None) -> List[str]:
        for name, sources in self.EYELID_SOURCES:
            if name in layers:
                continue
            present = self._draw_order([s for s in sources if s in layers])
            if not present:
                continue
            lid = self._synthesize_eyelid(name, present, layers, h, w, brow_context)
            if lid is None:
                log.debug(f"跳过眼睑合成 '{name}': 眼睛层不可用")
                continue
            # A corrected lid can cover near-opaque eye pixels and the skin
            # margin. The professional bridge hides the entire lid at rest.
            self._store_layer(layers, dest, name, lid,
                              rest_opacity=0.0 if brow_context is not None else 1.0)
            made.append(name)

        if self.MOUTH_CAVITY_NAME not in layers:
            present = self._draw_order(
                [s for s in self.MOUTH_CAVITY_SOURCES if s in layers])
            if present:
                cavity = self._synthesize_mouth_cavity(layers, present, h, w)
                if cavity is not None:
                    cavity_rest = float(getattr(self, "_last_cavity_rest_opacity", 0.0))
                    self._store_layer(layers, dest, self.MOUTH_CAVITY_NAME, cavity,
                                      rest_opacity=cavity_rest)
                    made.append(self.MOUTH_CAVITY_NAME)

        # ---- 静止时不可见的两类表情层（靠不透明度键形淡入）----
        # 它们**不**参与"静止逐像素不变"的证明：静止时由不透明度 0 隐去，
        # 所以 `rest_opacity=0` 必须一路带到合成预览与导出端。
        if self.CHEEK_LAYER not in layers:
            cheek = self._synthesize_cheek(layers, h, w)
            if cheek is not None:
                self._store_layer(layers, dest, self.CHEEK_LAYER, cheek,
                                  rest_opacity=0.0)
                made.append(self.CHEEK_LAYER)

        for name, index in self.TEAR_SIDES:
            if name in layers:
                continue
            tear = self._synthesize_tear(layers, h, w, index)
            if tear is not None:
                self._store_layer(layers, dest, name, tear, rest_opacity=0.0)
                made.append(name)
        return made

    def _eye_solid(self, layers: Dict[str, Dict], h: int, w: int,
                   sources) -> tuple:
        """按给定层名列表合成该侧眼睛层，返回 ``(eye, solid)``，**带缓存**。

        为什么要缓存：同一次 ``synthesize_face_geometry`` 里，同一侧眼睛会被合成
        三遍 —— ``_synthesize_tear`` 调一次 ``_eye_anchor``、``_synthesize_cheek``
        又调一次，``_synthesize_eyelid`` 自己再合成一遍。每次都是 66 万像素的
        浮点 alpha 合成，实测三次合计约 0.2 s。

        缓存键取 ``tuple(sources)`` 而不是 index：**不同调用方传的顺序不同** ——
        ``_eye_anchor`` 用 ``EYELID_SOURCES`` 的原始顺序，``_synthesize_eyelid``
        用 ``_draw_order`` 排序后的顺序，两者是**相反**的（原始是
        ``irides → eyewhite → eyes``，排序后是 ``eyes → eyewhite → irides``）。
        alpha 叠加顺序会改变结果，所以只能各缓存各的，不能混用。

        ``eye`` 与 ``solid`` 在调用方都是只读（唯一一处 ``eye[...]`` 取值），
        共享安全。
        """
        key = tuple(sources)
        cache = getattr(self, "_eye_cache", None)
        if cache is not None and key in cache:
            return cache[key]

        eye = self._alpha_over(
            [self._layer_array(layers, n) for n in sources], h, w)
        solid = None if eye is None else (eye[..., 3] == 255)
        result = (eye, solid)
        if cache is not None:
            cache[key] = result
        return result

    def _eye_anchor(self, layers: Dict[str, Dict], h: int, w: int,
                    index: int) -> Optional[tuple]:
        """该侧眼睛**不透明**像素的包围盒 ``(x0, y0, x1, y1)``；没有眼睛层则 None。"""
        _name, sources = self.EYELID_SOURCES[index]
        eye, solid = self._eye_solid(layers, h, w, sources)
        if eye is None or solid is None or not solid.any():
            return None
        ys, xs = np.nonzero(solid)
        return (int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max()))

    def _skin_array(self, layers: Dict[str, Dict]) -> Optional[np.ndarray]:
        face = self._layer_array(layers, "face")
        if face is None:
            face = self._layer_array(layers, "face_base")
        return face

    @staticmethod
    def _radial_alpha(h: int, w: int, cx: float, cy: float,
                      rx: float, ry: float, peak: float) -> np.ndarray:
        """椭圆径向衰减的 alpha（0..peak），边缘平滑到 0。"""
        if rx <= 0 or ry <= 0:
            return np.zeros((h, w), dtype=np.float64)
        ys = np.arange(h, dtype=np.float64)[:, None]
        xs = np.arange(w, dtype=np.float64)[None, :]
        norm = ((xs - cx) / rx) ** 2 + ((ys - cy) / ry) ** 2
        falloff = np.clip(1.0 - norm, 0.0, 1.0) ** 1.5
        return falloff * float(peak)

    def _synthesize_cheek(self, layers: Dict[str, Dict], h: int,
                          w: int) -> Optional[np.ndarray]:
        """合成腮红层：颊部两块椭圆，颜色取自脸层肤色向暖粉偏。

        静止时**不可见**（``rest_opacity=0``，由 ``ParamCheek`` 淡入），所以它不需要
        像闭眼图那样"藏在别的层后面"——但也不能是凭空画的色块：颜色来自脸层
        自己的像素，只做色偏，这样与皮肤的明暗关系保持一致。
        """
        face = self._skin_array(layers)
        if face is None:
            return None
        anchors = [(i, a) for i, a in
                   ((i, self._eye_anchor(layers, h, w, i))
                    for i in range(len(self.EYELID_SOURCES))) if a]
        if not anchors:
            return None

        skin = self._skin_color_below(face, max(a[3] for _i, a in anchors))
        if skin is None:
            return None
        tint = np.asarray(self.CHEEK_TINT, dtype=np.int16)
        colour = np.clip(skin.astype(np.int16) + tint, 0, 255).astype(np.uint8)

        alpha = np.zeros((h, w), dtype=np.float64)
        for index, (x0, y0, x1, y1) in anchors:
            eye_w = max(1.0, float(x1 - x0))
            eye_h = max(1.0, float(y1 - y0))
            # 向外偏（左眼往左、右眼往右），两团不连成一条横带
            sign = -1.0 if index == 0 else 1.0
            if len(anchors) == 1:
                sign = 0.0
            alpha = np.maximum(alpha, self._radial_alpha(
                h, w,
                cx=(x0 + x1) / 2.0 + sign * self.CHEEK_OUTWARD * eye_w,
                cy=y1 + self.CHEEK_CENTER_DY * eye_h,
                rx=self.CHEEK_RADIUS_X * eye_w,
                ry=self.CHEEK_RADIUS_Y * eye_h,
                peak=self.CHEEK_ALPHA))

        # 只画在脸的**实际皮肤**上：脸层在刘海/五官处是镂空的，越界会糊到头发上。
        on_face = face[..., 3] > 0
        alpha = np.where(on_face, alpha, 0.0)
        if not (alpha > 0).any():
            return None

        # 两颊椭圆被脸层五官/描线镂空后可能掉出 1~3px 的小岛；它们与主腮红
        # 不连通，却会把质量门的「碎片化」判成 5~6 块。只保留与最大腮红块
        # 面积可比的有效连通块（>= 最大块 8%），去掉径向衰减尾部噪点。
        import cv2
        alpha_u8 = np.clip(alpha, 0, 255).astype(np.uint8)
        count, labels, stats, _ = cv2.connectedComponentsWithStats(
            (alpha_u8 > 0).astype(np.uint8), connectivity=8
        )
        if count > 2:
            areas = stats[1:, cv2.CC_STAT_AREA]
            largest = int(areas.max()) if areas.size else 0
            min_area = max(16, int(round(largest * 0.08)))
            keep = np.zeros(count, dtype=bool)
            for idx in range(1, count):
                if int(stats[idx, cv2.CC_STAT_AREA]) >= min_area:
                    keep[idx] = True
            alpha_u8 = np.where(keep[labels], alpha_u8, 0).astype(np.uint8)
            if not (alpha_u8 > 0).any():
                return None

        cheek = np.zeros((h, w, 4), dtype=np.uint8)
        cheek[..., :3] = colour
        cheek[..., 3] = alpha_u8
        return cheek

    def _synthesize_tear(self, layers: Dict[str, Dict], h: int, w: int,
                         index: int) -> Optional[np.ndarray]:
        """合成单侧眼泪层：眼睛下缘的一小片高光，外加一颗泪珠。

        静止时**不可见**（``rest_opacity=0``，由 ``ParamTears × ParamTearsL/R``
        淡入）。画在眼睛**之上**（见 ``STANDARD_LAYER_ORDER``），所以只覆盖下眼睑
        附近，不去遮瞳孔。
        """
        anchor = self._eye_anchor(layers, h, w, index)
        if anchor is None:
            return None
        face = self._skin_array(layers)
        x0, y0, x1, y1 = anchor
        eye_w = max(1.0, float(x1 - x0))
        eye_h = max(1.0, float(y1 - y0))
        cx = (x0 + x1) / 2.0
        cy = y1 + self.TEAR_CENTER_DY * eye_h

        alpha = self._radial_alpha(
            h, w, cx=cx, cy=cy,
            rx=self.TEAR_RADIUS_X * eye_w,
            ry=self.TEAR_RADIUS_Y * eye_h,
            peak=self.TEAR_ALPHA)

        if face is not None:
            # 眼泪可以压在眼球上，但不能糊到脸外的头发/背景上
            visible = face[..., 3] > 0
            eye_own = self._alpha_over(
                [self._layer_array(layers, n)
                 for n in self.EYELID_SOURCES[index][1]], h, w)
            if eye_own is not None:
                visible = visible | (eye_own[..., 3] > 0)
            alpha = np.where(visible, alpha, 0.0)
        if not (alpha > 0).any():
            return None

        tear = np.zeros((h, w, 4), dtype=np.uint8)
        tear[..., :3] = np.asarray(self.TEAR_RGB, dtype=np.uint8)
        tear[..., 3] = np.clip(alpha, 0, 255).astype(np.uint8)
        return tear

    @staticmethod
    def _closed_lash_coverage(solid):
        """Fit one antialiased arc without following holes or detached ink."""
        main = solid
        try:
            import cv2
        except ImportError:
            pass
        else:
            count, labels, stats, _ = cv2.connectedComponentsWithStats(solid.astype(np.uint8))
            if count > 2:
                largest = 1 + int(stats[1:, cv2.CC_STAT_AREA].argmax())
                if stats[largest, cv2.CC_STAT_AREA] >= .7 * solid.sum():
                    main = labels == largest
        ys, xs = np.nonzero(main)
        if not len(xs):
            return np.zeros(solid.shape, float)
        height = float(np.ptp(ys) + 1)
        cy = ys.min() + .62 * (height - 1)
        cx = (xs.min() + xs.max()) * .5
        y, x = np.ogrid[:solid.shape[0], :solid.shape[1]]
        t = (x - cx) / max(1., np.ptp(xs) * .5)
        arc = cy - .16 * height * t**2
        thickness = np.clip(height / 6, 1.6, 4.) * (1 - .35 * t**2)
        # Keep the centre fixed. A small extra lift near the tips can
        # route the stroke around holes without inventing opaque pixels.
        best = -1
        for lift in (0., .03, .06, .09):
            curve = arc - lift * height * np.abs(t)
            candidate = main * np.clip(.5 + thickness * .5 - np.abs(y - curve), 0., 1.)
            ink = candidate >= .6
            # Count adjacent columns joined horizontally or diagonally.
            links = ((ink[:, 1:] & ink[:, :-1]).any(axis=0)
                     | (ink[1:, 1:] & ink[:-1, :-1]).any(axis=0)
                     | (ink[:-1, 1:] & ink[1:, :-1]).any(axis=0))
            score = np.count_nonzero(links)
            if score > best:
                coverage, best = candidate, score
            if best == np.ptp(xs):
                break
        # Holes in a connected eye mask can isolate a few lash-tip pixels.
        # Drop only short outer runs without painting over the holes.
        span = np.ptp(xs) + 1
        runs = np.flatnonzero(np.diff(np.r_[False, coverage.max(axis=0) > .25, False]))
        for left, right in runs.reshape(-1, 2):
            if right - left <= .1 * span and abs((left + right - 1) / 2 - cx) > .3 * span:
                coverage[:, left:right] = 0.
        return coverage

    def _synthesize_eyelid(self, name: str, sources: List[str],
                           layers: Dict[str, Dict], h: int,
                           w: int, brow_context=None) -> Optional[np.ndarray]:
        """合成「闭眼图」，画在眼球**下面**（见 ``STANDARD_LAYER_ORDER``）。

        眼球收拢至眼高 62% 附近，露出下方的合成眼睑。肤色取自眼周，
        不可靠的区域回退到脸颊中位色。
        睫毛色取自眼区上半部的深色像素。仅在原眼区完全不透明的位置
        补画，睁眼时由原图覆盖。精细模式确认眉对后，闭眼层在静止时隐藏，
        可覆盖近不透明眼区及已知皮肤边缘。分离的小块不参与主弧线拟合。
        """
        eye, solid = self._eye_solid(layers, h, w, sources)
        if brow_context is not None and eye is not None:
            # Keep the shared cache and eye anchors unchanged. A resampled
            # opaque eye can have alpha 253 across most of the iris.
            solid = eye[..., 3] >= 250
        if eye is None or solid is None or not solid.any():
            return None

        face = self._layer_array(layers, "face")
        if face is None:
            face = self._layer_array(layers, "face_base")
        if face is None:
            return None

        ys, xs = np.nonzero(solid)
        y0, y1 = int(ys.min()), int(ys.max())
        x0, x1 = int(xs.min()), int(xs.max())

        # 上睫毛线：眼球层里暗、且各通道接近的像素。只取眼睛**上半部** ——
        # 下半部的深色是下睫毛/眼眶线，闭眼时不该留在原位。
        rgb = eye[..., :3].astype(np.int16)
        lum = rgb.mean(axis=2)
        spread = rgb.max(axis=2) - rgb.min(axis=2)
        dark = solid & (lum < self.EYELID_LASH_LUM) & (spread < self.EYELID_LASH_SPREAD)
        upper = np.zeros_like(dark)
        upper[y0:(y0 + y1) // 2 + 1, :] = True
        lash = dark & upper
        if not lash.any():
            # 浅色/彩色睫毛兜底：只要眼上半部存在明显比眼白暗的像素即可合成闭眼睫毛线
            upper_px = eye[y0:(y0 + y1) // 2 + 1, x0:x1 + 1]
            upper_solid = solid[y0:(y0 + y1) // 2 + 1, x0:x1 + 1]
            if not upper_solid.any():
                return None
            u_lum = upper_px[..., :3].mean(axis=2)
            thr = float(np.percentile(u_lum[upper_solid], 25))
            lash = np.zeros_like(dark)
            lash[y0:(y0 + y1) // 2 + 1, x0:x1 + 1] = upper_solid & (u_lum <= min(130.0, thr + 6.0))
            if not lash.any():
                return None

        # Match the local underpainting without copying iris residue or lash ink.
        skin = (np.asarray(brow_context[1]["skin_rgb"], dtype=np.uint8)
                if brow_context is not None else self._skin_color_below(face, y1))
        if skin is None:
            return None
        body = self._lid_skin(face[y0:y1 + 1, x0:x1 + 1], skin)
        local_solid = solid[y0:y1 + 1, x0:x1 + 1]

        lid = np.zeros((h, w, 4), dtype=np.uint8)
        region = lid[y0:y1 + 1, x0:x1 + 1]
        region[..., :3] = np.clip(body, 0, 255).astype(np.uint8)
        region[..., 3] = np.where(local_solid, 255, 0)

        # 闭眼时只留一条干净柔和的闭合睫毛弧线（不再叠加顶部旧睫毛，避免出现双线空心椭圆）
        local_lash = lash[y0:y1 + 1, x0:x1 + 1]
        lash_color = (
            np.median(eye[y0:y1 + 1, x0:x1 + 1][local_lash, :3], axis=0).astype(np.uint8)
            if local_lash.any()
            else np.array([45, 34, 38], dtype=np.uint8)
        )
        coverage = self._closed_lash_coverage(local_solid)
        rgb = region[..., :3]
        rgb[:] = np.rint(rgb + (lash_color.astype(float) - rgb) * coverage[..., None])
        if brow_context is not None:
            from .brow_recovery import clean_lid_margin
            skin_mask, report = brow_context
            report.setdefault("hidden_lids", {})[name] = clean_lid_margin(
                lid, face, skin_mask, skin, solid, eye[..., 3])
        return lid

    @staticmethod
    def _lid_skin(patch, skin):
        """Blend local skin shading into the cheek tone across the lid."""
        from PIL import ImageFilter

        rgb = patch[..., :3]
        delta = np.max(np.abs(rgb.astype(np.int16) - skin), axis=2)
        trusted = (patch[..., 3] == 255) & (delta <= 24)
        clean = np.where(trusted[..., None], rgb, skin)
        radius = max(1., min(patch.shape[:2]) * .10)
        return np.asarray(Image.fromarray(clean).filter(ImageFilter.GaussianBlur(radius)))

    def _skin_color_below(self, face: Optional[np.ndarray], eye_bottom: int
                           ) -> Optional[np.ndarray]:
        """眼睛下方脸颊的肤色中位数（闭眼图里补脸层破洞用）。"""
        if face is None:
            return None
        below = face[eye_bottom + 1:, :, :3]
        alpha = face[eye_bottom + 1:, :, 3]
        keep = alpha == 255
        if not keep.any():
            return None
        rgb = below[keep].astype(np.int16)
        lum = rgb.mean(axis=1)
        spread = rgb.max(axis=1) - rgb.min(axis=1)
        skinish = (lum >= 140) & (spread <= 90)
        pool = rgb[skinish] if skinish.any() else rgb
        return np.median(pool, axis=0).astype(np.uint8)

    def _synthesize_mouth_cavity(self, layers: Dict[str, Dict],
                                 sources: List[str], h: int,
                                 w: int) -> Optional[np.ndarray]:
        """按嘴唇位置生成合规口内层（深暖腔体 + 上排牙齿 + 舌头）。

        * 若原画是**已张开的嘴**，取内缩区域并标 ``rest_opacity=1.0``，静止帧逐像素不变。
        * 若原画是**闭合微笑线**（腐蚀不出足够内部），按嘴线宽度与上沿合成一个标准的
          D 形/杏仁形张嘴口内层（暖深红内壁、上沿象牙白齿列、下沿珊瑚粉舌头、柔和唇边），
          并标 ``rest_opacity=0.0`` —— 静止时完全隐藏、张嘴参数抬升时淡入并纵向展开，
          避免把 3px 细黑线直接拉成灰色竖条。
        """
        self._last_cavity_rest_opacity = 0.0
        mouth = self._alpha_over([self._layer_array(layers, n) for n in sources], h, w)
        if mouth is None:
            return None
        mask = mouth[..., 3] >= 128
        area = int(mask.sum())
        if area < 12:
            return None
        interior = self._erode_mask(mask, 2)
        if interior.sum() < max(8, int(area * 0.12)):
            interior = self._erode_mask(mask, 1)
        ink_y,ink_x=np.where(mask)
        line_shape = np.ptp(ink_y)+1 < .24*(np.ptp(ink_x)+1)
        if not line_shape and interior.sum() >= max(8, int(area * 0.08)):
            line = np.median(mouth[mask][:, :3], axis=0).astype(np.float32)
            # 墨线多为近黑：往暖红抬，得到"口腔内侧"而不是第二条黑线。
            warm = np.array([140.0, 56.0, 56.0], dtype=np.float32)
            ratio = min(1.0, max(0.0, float(self.MOUTH_CAVITY_WARMTH)))
            colour = np.clip(line * (1.0 - ratio) + warm * ratio, 0, 255).astype(np.uint8)
            cavity = np.zeros((h, w, 4), dtype=np.uint8)
            cavity[interior, :3] = colour
            cavity[interior, 3] = 255
            self._last_cavity_rest_opacity = 1.0
            return cavity

        # 闭合细线 -> 合成标准张嘴口内层（静止隐藏，随 ParamMouthOpenY 展开与淡入）
        ys, xs = np.nonzero(mask)
        mx0, mx1 = int(xs.min()), int(xs.max())
        my0, my1 = int(ys.min()), int(ys.max())
        mw = max(1, mx1 - mx0 + 1)
        cx = (mx0 + mx1) / 2.0
        cw = max(16, int(round(mw * 0.90)))
        ch = max(14, int(round(mw * 0.66)))
        # 紧贴微笑上唇弧底缘：避免闭合嘴线切进牙齿中部
        cy_top = max(0, my0 + 1)
        x0 = max(0, int(round(cx - cw / 2.0)))
        x1 = min(w, int(round(cx + cw / 2.0)) + 1)
        y0 = max(0, cy_top)
        y1 = min(h, cy_top + ch)
        if x1 <= x0 + 4 or y1 <= y0 + 4:
            return None

        yy, xx = np.mgrid[y0:y1, x0:x1].astype(np.float32)
        rx = max(1.0, (x1 - x0) / 2.0)
        ry = max(1.0, float(y1 - y0))
        nx = (xx - cx) / rx
        ny = (yy - y0) / ry  # 0 = 上唇沿, 1 = 下巴侧下缘
        # D 形上微弧下饱满轮廓，贴合上唇微笑线
        half_width_at_y = np.where(
            ny < 0.24,
            0.90 + 0.10 * (ny / 0.24),
            np.sqrt(np.clip(1.0 - ((ny - 0.24) / 0.76) ** 2, 0.0, 1.0)),
        )
        top_edge = 0.06 * (1.0 - np.clip(nx * nx, 0.0, 1.0))
        dist_out = np.maximum(np.abs(nx) - half_width_at_y, top_edge - ny)
        inside = (ny >= top_edge) & (ny <= 1.0) & (np.abs(nx) <= half_width_at_y)
        if not inside.any():
            return None

        region = np.zeros((y1 - y0, x1 - x0, 4), dtype=np.uint8)
        # 内壁暖深酒红 -> 底部略亮一点增加纵深
        wall_r = np.clip(102.0 + 22.0 * ny, 0, 255)
        wall_g = np.clip(30.0 + 12.0 * ny, 0, 255)
        wall_b = np.clip(42.0 + 14.0 * ny, 0, 255)
        region[..., 0] = wall_r.astype(np.uint8)
        region[..., 1] = wall_g.astype(np.uint8)
        region[..., 2] = wall_b.astype(np.uint8)

        # 上排牙齿：上唇之下简洁柔弧的象牙白齿列（留出上唇间距避免双黑线压齿）
        teeth = inside & (ny >= top_edge + 0.06) & (ny <= top_edge + 0.24 - 0.03 * (nx * nx)) & (np.abs(nx) <= 0.74)
        region[teeth, 0] = 247
        region[teeth, 1] = 243
        region[teeth, 2] = 241

        # 舌头：下沿柔和向上拱起的珊瑚粉椭圆形（带顶部轻柔高光）
        tongue_norm = (nx / 0.70) ** 2 + ((ny - 1.00) / 0.44) ** 2
        tongue = inside & (tongue_norm <= 1.0)
        tongue_hi = tongue & (tongue_norm >= 0.42) & (ny <= 0.80)
        region[tongue, 0] = 232
        region[tongue, 1] = 122
        region[tongue, 2] = 132
        region[tongue_hi, 0] = 242
        region[tongue_hi, 1] = 152
        region[tongue_hi, 2] = 158

        # 侧/下缘柔和唇边描线（上沿交给原嘴线承担，避免双线发粗）
        rim = inside & ((np.abs(nx) >= half_width_at_y - 0.09) | (ny >= 0.91))
        region[rim, 0] = 148
        region[rim, 1] = 66
        region[rim, 2] = 72

        # 边缘 1px 抗锯齿透明度
        aa = np.clip((0.02 - dist_out) / 0.08, 0.0, 1.0)
        region[..., 3] = np.where(inside, np.clip(aa * 255.0, 210, 255), 0).astype(np.uint8)

        cavity = np.zeros((h, w, 4), dtype=np.uint8)
        cavity[y0:y1, x0:x1] = region
        self._last_cavity_rest_opacity = 0.0
        return cavity

    @staticmethod
    def _erode_mask(mask: np.ndarray, radius: int = 1) -> np.ndarray:
        """按 4 邻域做二值腐蚀（纯 numpy，避免为了 1px 内缩引入 opencv 依赖）。"""
        out = mask.astype(bool)
        for _ in range(max(0, int(radius))):
            nxt = out.copy()
            nxt[1:, :] &= out[:-1, :]
            nxt[:-1, :] &= out[1:, :]
            nxt[:, 1:] &= out[:, :-1]
            nxt[:, :-1] &= out[:, 1:]
            out = nxt
        return out

    def _draw_order(self, names: List[str]) -> List[str]:
        """按 ``STANDARD_LAYER_ORDER`` 排序（越靠后 = 越靠前）。"""
        rank = {n: i for i, n in enumerate(self.STANDARD_LAYER_ORDER)}
        return sorted(names, key=lambda n: rank.get(n, len(rank)))

    def _alpha_over(self, stack, h: int, w: int) -> Optional[np.ndarray]:
        """按绘制顺序把若干层叠成一张（None 项跳过）。

        首选 Rust 内核（native/split_kernel，与本函数 float64 公式逐字节
        对拍，见 tests/unit/test_native_kernel.py）；DLL 缺失或关闭时
        走下面的原实现，行为完全一致。
        """
        from core import native_kernel

        native = native_kernel.alpha_over(stack, h, w)
        if native is not None:
            return native
        arrays = [a for a in stack if a is not None]
        if not arrays:
            return None
        canvas = np.zeros((h, w, 4), dtype=np.float64)
        for src in arrays:
            alpha = src[..., 3:4].astype(np.float64) / 255.0
            canvas[..., :3] = src[..., :3] * alpha + canvas[..., :3] * (1.0 - alpha)
            canvas[..., 3:4] = alpha * 255.0 + canvas[..., 3:4] * (1.0 - alpha)
        return np.clip(canvas, 0, 255).astype(np.uint8)

    def _layer_array(self, layers: Dict[str, Dict], key: str) -> Optional[np.ndarray]:
        info = layers.get(key)
        if not isinstance(info, dict):
            return None
        path = info.get("path")
        if not path:
            return None
        cache = getattr(self, "_array_cache", None)
        if cache is not None and path in cache:
            return cache[path]
        arr = self._load_png(path)
        if cache is not None:
            cache[path] = arr
        return arr

    @staticmethod
    def _load_png(path) -> Optional[np.ndarray]:
        if not path or not Path(path).is_file():
            return None
        return np.array(Image.open(path).convert("RGBA"))

    #: 虹膜「核心」高宽比低于此值，说明被刘海/睫毛遮掉了一大半。
    #: 注意用的是原图高饱和像素的 bbox，而不是图层 bbox：图层 bbox 里混着
    #: 睫毛/眼线，宽高等于整个眼窝（实测 64×61），拿它当虹膜尺寸会把补全
    #: 画成一整块盖住眼睛和刘海的大圆盘。
    IRIS_MIN_ASPECT = 0.55
    #: 核心像素的判定下限：饱和度与亮度。都取"虹膜本体"而不是睫毛/皮肤。
    IRIS_CORE_SAT = 0.30
    IRIS_CORE_BRIGHT = 80
    #: 一侧至少要有这么多核心像素才认为它给出了可信的虹膜尺寸；
    #: 不足则不补（宁可有缝，也不要凭 10 个像素造一块假虹膜）。
    IRIS_MIN_CORE_PIXELS = 40

    def _complete_occluded_irises(self, layers: Dict[str, Dict], img_arr: np.ndarray,
                                  h: int, w: int) -> None:
        """被遮挡的虹膜按「对侧虹膜尺寸 + 虹膜饱和色」补成完整椭圆。

        现场：刘海压住右眼，``irides_right`` 只剩 50×15 的一条，左眼是
        64×61。Live2D 里虹膜应在刘海层之下完整存在，缺一块会让眨眼/闭眼时
        右侧出现空洞。

        几何只信**原图里的高饱和虹膜像素**：一侧被遮住时，未遮挡的对侧给出
        真实虹膜尺寸，本侧可见的那条给出水平中心与底边（虹膜坐在下眼睑上）。
        补出来的椭圆因此落在真实虹膜大小内，不会盖到眼白/刘海。
        """
        sides = ("left", "right")
        for side in sides:
            if not isinstance(layers.get(f"irides_{side}"), dict):
                return  # 缺一侧就不补：没有参照比例，补出来只会更假

        boxes = {s: tuple(layers[f"irides_{s}"]["bbox"]) for s in sides}
        cores = {s: self._iris_core(img_arr, boxes[s]) for s in sides}
        if any(core is None for core in cores.values()):
            # 原图里认不出虹膜配色（灰瞳/强滤镜/坐标错位）时不补：
            # 没有可信参照，补出来的只会是凭空一块色块。
            log.debug(
                "跳过虹膜补全：虹膜核心像素不足 "
                f"{sorted(s for s, c in cores.items() if c is None)}"
            )
            return

        ref_side = max(sides, key=lambda s: cores[s]["bbox"][3] - cores[s]["bbox"][1])
        ref = cores[ref_side]["bbox"]
        ref_w = ref[2] - ref[0] + 1
        ref_h = ref[3] - ref[1] + 1
        iris_colour = np.median(
            np.concatenate([c["pixels"] for c in cores.values()]), axis=0
        ).astype(np.uint8)

        yy, xx = np.mgrid[0:h, 0:w]
        for side in sides:
            own = cores[side]["bbox"]
            own_w, own_h = own[2] - own[0] + 1, own[3] - own[1] + 1
            if own_h / max(1, own_w) >= self.IRIS_MIN_ASPECT:
                continue  # 这一侧本来就完整
            if own_h >= ref_h * 0.6:
                # 缺口不够大就不补。**透视**是这里的现实风险：3/4 侧脸时远侧
                # 眼睛本来就比近侧小（实测右眼 508×199~536×219 vs 左眼
                # 437×174~500×236），按对侧尺寸"补全"会把它放大成一只假眼。
                continue

            info = layers[f"irides_{side}"]
            radius_x = ref_w / 2.0
            radius_y = ref_h / 2.0
            cx = (own[0] + own[2]) / 2.0
            cy = own[3] - radius_y  # 底边对齐可见核心底边（坐在下眼睑上）
            ellipse = ((xx - cx) / max(radius_x, 1.0)) ** 2 + (
                (yy - cy) / max(radius_y, 1.0)
            ) ** 2 <= 1.0

            arr = np.array(Image.open(info["path"]).convert("RGBA"))
            visible = arr[..., 3] > 0
            # Runtime has no eyelid stencil for these inferred pixels. Extend
            # only behind a confirmed opaque foreground hair occluder.
            occluded = np.zeros_like(visible)
            for key, item in layers.items():
                if key.startswith(("hair_front", "hair_bangs")) and item.get("path"):
                    with Image.open(item["path"]) as hair:
                        occluded |= np.asarray(hair.convert("RGBA"))[..., 3] >= 250
            fill = ellipse & ~visible & occluded
            if int(fill.sum()) < 20:
                continue
            arr[fill, :3] = iris_colour
            arr[fill, 3] = 255
            Image.fromarray(arr, "RGBA").save(info["path"])

            pixels = arr[..., 3] > 0
            ys, xs = np.where(pixels)
            info["bbox"] = (int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max()))
            info["size"] = (
                int(info["bbox"][2] - info["bbox"][0] + 1),
                int(info["bbox"][3] - info["bbox"][1] + 1),
            )
            info["pixel_count"] = int(pixels.sum())
            info["mean_color"] = tuple(
                int(c) for c in arr[pixels][:, :3].mean(axis=0)
            )
            log.info(
                f"虹膜补全：irides_{side} 可见 {own_w}×{own_h} → 补齐 "
                f"{int(fill.sum())} 像素（{info['size'][0]}×{info['size'][1]}）"
            )

    def _iris_core(self, img_arr: np.ndarray, box: tuple) -> Optional[dict]:
        """在原图的一只眼眶里取出「高饱和虹膜像素」的 bbox 与像素池。

        返回 ``{"bbox": (x0, y0, x1, y1), "pixels": (N, 3) float32}``；
        像素太少（低于 ``IRIS_MIN_CORE_PIXELS``）时返回 ``None``，表示这一侧
        没有可信的虹膜参照。
        """
        rgb = np.asarray(img_arr)
        if rgb.ndim != 3 or rgb.shape[2] < 3:
            return None
        rgb = rgb[..., :3]
        height, width = rgb.shape[:2]
        x0, y0, x1, y1 = (int(v) for v in box)
        x0, x1 = max(0, min(x0, width - 1)), max(0, min(x1, width - 1))
        y0, y1 = max(0, min(y0, height - 1)), max(0, min(y1, height - 1))
        patch = rgb[y0 : y1 + 1, x0 : x1 + 1].reshape(-1, 3).astype(np.float32)
        if patch.size == 0:
            return None

        hi = patch.max(axis=1)
        lo = patch.min(axis=1)
        sat = (hi - lo) / np.clip(hi, 1.0, None)
        keep = (sat >= self.IRIS_CORE_SAT) & (hi >= self.IRIS_CORE_BRIGHT)
        if int(keep.sum()) < self.IRIS_MIN_CORE_PIXELS:
            return None

        local_h, local_w = y1 - y0 + 1, x1 - x0 + 1
        mask = keep.reshape(local_h, local_w)
        ys, xs = np.where(mask)
        bbox = (
            x0 + int(xs.min()), y0 + int(ys.min()),
            x0 + int(xs.max()), y0 + int(ys.max()),
        )
        return {"bbox": bbox, "pixels": patch[keep]}

    def _store_layer(self, layers: Dict[str, Dict], dest: Path, name: str,
                     layer_arr: np.ndarray, rest_opacity: float = 1.0) -> Dict:
        """落盘一张合成层并登记与普通层同构的元数据。

        ``rest_opacity`` 是**静止姿态下的不透明度**：腮红/眼泪这类"淡入"表情层
        静止时为 0（不可见），由参数键形在运行时抬到 1。
        """
        dest = Path(dest)
        dest.mkdir(parents=True, exist_ok=True)
        path = dest / f"{name}.png"
        Image.fromarray(layer_arr, "RGBA").save(path)
        pixels = layer_arr[..., 3] > 0
        if pixels.any():
            ys, xs = np.nonzero(pixels)
            bbox = (int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max()))
            mean_color = tuple(int(c) for c in layer_arr[pixels][:, :3].mean(axis=0))
        else:
            bbox = (0, 0, 0, 0)
            mean_color = (0, 0, 0)
        layers[name] = {
            "name": name,
            "path": str(path),
            "bbox": bbox,
            "size": (int(bbox[2] - bbox[0] + 1), int(bbox[3] - bbox[1] + 1)),
            "pixel_count": int(pixels.sum()),
            "mean_color": mean_color,
            "occluded_by": [],
            "completed": False,
            "synthesized": True,
            "rest_opacity": float(rest_opacity),
        }
        log.debug(f"  layer {name:14s} pixels={layers[name]['pixel_count']:>7d} "
                  f"bbox={bbox} synthesized=True rest_opacity={rest_opacity}")
        return layers[name]

    def reorder_layers(
        self,
        layers: Dict[str, Dict],
        target_order: Optional[List[str]] = None,
    ) -> Dict[str, Dict]:
        """Return an ordered dict of layers keyed by the target draw order.

        Layers whose names do not appear in ``target_order`` are appended at
        the end in alphabetical order so no layer is lost.

        Args:
            layers: Dict of part name -> layer metadata.
            target_order: Desired order. Defaults to ``STANDARD_LAYER_ORDER``.

        Returns:
            New dict with keys ordered back-to-front.
        """
        from collections import OrderedDict

        order = list(target_order) if target_order is not None else list(self.STANDARD_LAYER_ORDER)
        ordered: "OrderedDict[str, Dict]" = OrderedDict()
        seen = set()
        for name in order:
            if name in layers:
                ordered[name] = layers[name]
                seen.add(name)
        for name in sorted(k for k in layers if k not in seen):
            ordered[name] = layers[name]
        return ordered

    def generate_layer_json(
        self,
        layers: Dict[str, Dict],
        output_path: str,
    ) -> str:
        """Serialize layer metadata to JSON.

        Args:
            layers: Dict of part name -> metadata (as from :meth:`compose`).
            output_path: Destination JSON path.

        Returns:
            Absolute path of the written JSON file.
        """
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        ordered = self.reorder_layers(layers)
        payload = {
            "standard_order": self.STANDARD_LAYER_ORDER,
            "layer_count": len(ordered),
            "layers": [
                {
                    "name": info["name"],
                    "draw_index": idx,
                    "path": info["path"],
                    "bbox": list(info["bbox"]),
                    "size": list(info["size"]),
                    "pixel_count": info["pixel_count"],
                    "mean_color": list(info["mean_color"]),
                    "occluded_by": info.get("occluded_by", []),
                    "amodal_completed": bool(info.get("completed", False)),
                    "rest_opacity": float(info.get("rest_opacity", 1.0)),
                }
                for idx, info in enumerate(ordered.values())
            ],
        }
        with out.open("w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        log.info(f"Wrote layer JSON -> {out}")
        return str(out.resolve())

    def generate_occlusion_map(
        self,
        part_masks: Dict[str, np.ndarray],
    ) -> Dict[str, Dict[str, List[str]]]:
        """For each layer, list layers it occludes and that occlude it.

        A layer ``B`` is considered to occlude layer ``A`` when ``B`` is
        drawn after ``A`` (appears later in :attr:`STANDARD_LAYER_ORDER`) and
        their masks intersect.

        Args:
            part_masks: part name -> boolean mask.

        Returns:
            ``{part: {"occludes": [...], "occluded_by": [...]}}``
        """
        order = self.STANDARD_LAYER_ORDER
        # Assign draw indices. Unknown parts sort after known ones alphabetically.
        names = list(part_masks.keys())
        known = [n for n in order if n in part_masks]
        unknown = sorted(n for n in names if n not in order)
        draw_seq = known + unknown

        # Pre-bool all masks
        masks = {n: np.asarray(part_masks[n], dtype=bool) for n in names}

        # 每层的「非空」与「包围盒」只算一次。
        #
        # 原实现在两两循环里对每一对都调 _bbox_overlap，而它内部是
        # np.where(mask) —— 一次全画布（本例 667×1000 ≈ 66 万像素）扫描。
        # 35 层共 ~595 对、每对 2 次，等于 ~1190 次全图扫描；而包围盒
        # 与层内容无关、只跟掩码本身有关，算 35 次就够了。
        # 实测这一项占了 occlusion map 生成时间的大头（1.10s）。
        nonempty: Dict[str, bool] = {}
        bboxes: Dict[str, Tuple[int, int, int, int]] = {}
        probe_masks: Dict[str, np.ndarray] = {}
        probe_bboxes: Dict[str, Tuple[int, int, int, int]] = {}
        for n in names:
            ys, xs = np.nonzero(masks[n])
            nonempty[n] = len(xs) > 0
            if nonempty[n]:
                bboxes[n] = (int(xs.min()), int(ys.min()),
                             int(xs.max()), int(ys.max()))
            else:
                bboxes[n] = (0, 0, 0, 0)
            # 只有会被有意补大的后排部件才做扩边；前排层保持原掩码，避免把
            # 「相邻」扩大成「大面积互相遮挡」。
            probe_masks[n] = (self._dilate(masks[n], self.OCCLUSION_HARD_CUT_MARGIN)
                              if n in self.AMODAL_PARTS and nonempty[n]
                              else masks[n])
            ys, xs = np.nonzero(probe_masks[n])
            probe_bboxes[n] = ((int(xs.min()), int(ys.min()),
                               int(xs.max()), int(ys.max()))
                               if len(xs) else (0, 0, 0, 0))

        result: Dict[str, Dict[str, List[str]]] = {}
        for name in names:
            result[name] = {"occludes": [], "occluded_by": []}

        for i, a in enumerate(draw_seq):
            if not nonempty[a]:
                continue
            ma = masks[a]
            ax0, ay0, ax1, ay1 = probe_bboxes[a]
            for b in draw_seq[i + 1:]:
                if not nonempty[b]:
                    continue
                bx0, by0, bx1, by1 = bboxes[b]
                # Fast pre-check via precomputed bounding boxes
                if ax0 > bx1 or bx0 > ax1 or ay0 > by1 or by0 > ay1:
                    continue
                mb = masks[b]
                # 真实交集是传统判据；amodal 层的扩边交集专门接住硬切边界。
                if np.any(ma & mb) or np.any(probe_masks[a] & mb):
                    # b is drawn in front of a -> b occludes a
                    result[a]["occluded_by"].append(b)
                    result[b]["occludes"].append(a)
        return result

    # --------------------------------------------------------------- helpers

    @staticmethod
    def _extract_layer(img_arr: np.ndarray, mask: np.ndarray) -> np.ndarray:
        """Return an RGBA layer, accepting boolean or normalized soft alpha masks."""
        weights = np.asarray(mask)
        out = np.zeros(img_arr.shape, dtype=np.uint8)
        if weights.dtype == np.bool_:
            out[weights] = img_arr[weights]
            return out
        if weights.shape != img_arr.shape[:2]:
            raise ValueError("mask shape must match image")
        scale = 255.0 if weights.size and float(np.nanmax(weights)) <= 1.0 else 1.0
        alpha = np.clip(np.rint(weights.astype(np.float64) * scale), 0, 255).astype(np.uint8)
        out[..., :3] = img_arr[..., :3]
        out[..., 3] = np.minimum(img_arr[..., 3], alpha)
        return out

    @staticmethod
    def partition_alpha(img_arr: np.ndarray, first: np.ndarray,
                        second: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
        first_alpha = np.clip(np.rint(np.asarray(first, dtype=np.float64) * 255), 0, 255).astype(np.uint8)
        second_alpha = 255 - first_alpha
        outputs = []
        for alpha in (first_alpha, second_alpha):
            layer = np.zeros_like(img_arr, dtype=np.uint8)
            layer[..., :3] = img_arr[..., :3]
            layer[..., 3] = alpha
            outputs.append(layer)
        return outputs[0], outputs[1]

    @staticmethod
    def composite_partition(layers: Tuple[np.ndarray, ...]) -> np.ndarray:
        if not layers:
            raise ValueError("layers must not be empty")
        rgba = np.zeros_like(layers[0], dtype=np.float64)
        for layer in layers:
            alpha = layer[..., 3:4].astype(np.float64) / 255.0
            previous_alpha = rgba[..., 3:4] / 255.0
            combined_alpha = alpha + previous_alpha
            numerator = (layer[..., :3] * alpha
                         + rgba[..., :3] * previous_alpha)
            rgba[..., :3] = np.divide(
                numerator, combined_alpha,
                out=np.zeros_like(numerator), where=combined_alpha > 0,
            )
            rgba[..., 3:4] = combined_alpha * 255
        return np.clip(np.rint(rgba), 0, 255).astype(np.uint8)

    @staticmethod
    def _limit_lock_fill(mask, fill, enclosed):
        """Keep a narrow overlap along long locks without inflating isolated tips."""
        ys, xs = np.nonzero(mask)
        if xs.size < 256 or np.ptp(ys) < 80 or np.ptp(ys) < 1.6 * (np.ptp(xs) + 1):
            return fill
        try:
            import cv2
        except ImportError:
            return fill
        left, top, width, height = cv2.boundingRect((mask | fill).astype(np.uint8))
        box = np.s_[top:top+height, left:left+width]
        visible = mask[box].astype(np.uint8)
        thickness = cv2.distanceTransform(np.pad(visible, 1), cv2.DIST_L2, 5)[1:-1, 1:-1]
        radius = int(np.clip(round(height / 30), 4, 28))
        local = cv2.dilate(thickness, cv2.getStructuringElement(
            cv2.MORPH_ELLIPSE, (2 * radius + 1, 2 * radius + 1)))
        distance = cv2.distanceTransform(1 - visible, cv2.DIST_L2, 5)
        result = fill.copy()
        # Reconnect an interrupted strand only where visible hair supports both ends.
        # Align rows to the overall lean before closing vertical gaps.
        cols = lock_columns(visible)
        rows = np.arange(height)[:, None]
        aligned = np.zeros((height, int(cols.max()) + 1), np.uint8)
        aligned[rows, cols] = visible
        kernel = np.ones((2 * (height // 6) + 1, 1), np.uint8)
        bridge = cv2.morphologyEx(aligned, cv2.MORPH_CLOSE, kernel,
                                  borderType=cv2.BORDER_CONSTANT, borderValue=0)[rows, cols]
        # Reject isolated projection lines and round short steps in the inferred
        # contour. Keep the original contact strip and never cross the occluder.
        bridge = cv2.morphologyEx(bridge, cv2.MORPH_OPEN, np.ones((1, 3), np.uint8))
        support = (bridge > 0) | (distance <= np.clip(local * .6, 1.5, radius * .6))
        support &= (visible > 0) | fill[box]
        smooth = cv2.GaussianBlur(support.astype(np.float32), (0, 0),
                                  sigmaX=radius / 4, sigmaY=radius * .85,
                                  borderType=cv2.BORDER_CONSTANT)
        overlap = np.clip(local * .5, 1.5, 4.)
        result[box] &= enclosed[box] | (distance <= overlap) | (smooth >= .58)
        return result

    @staticmethod
    def _attach_upper_lash(masks, rgba, eye):
        """Move contiguous upper ink clipped by a flat eye crop with the blink."""
        white, face = masks[eye], masks["face"]
        rows, cols = np.nonzero(white)
        if not rows.size:
            return
        top = rows.min()
        height = rows.max() - top + 1
        width = cols.max() - cols.min() + 1
        if height < 6 or width < 10 or top == 0:
            return
        xs = np.arange(cols.min(), cols.max() + 1)
        depth = min(top, max(1, round(height * .12)))
        ys = top - np.arange(depth + 1)
        patch = rgba[ys[:, None], xs]
        rgb = patch[..., :3]
        ink = ((rgb.mean(axis=2) < 155) & (np.ptp(rgb, axis=2) < 55)
               & (patch[..., 3] >= 250))
        active = ink[0] & white[top, xs]
        for y, dark in zip(ys[1:], ink[1:]):
            active &= dark & face[y, xs]
            runs = np.flatnonzero(np.diff(np.r_[False, active, False]))
            for left, right in runs.reshape(-1, 2):
                if right - left < max(4, width // 5):
                    active[left:right] = False
            if not active.any():
                break
            if y == top - 1:
                masks[eye], masks["face"] = white.copy(), face.copy()
            masks[eye][y, xs[active]] = True
            masks["face"][y, xs[active]] = False

    @staticmethod
    def _attach_jaw_fringe(masks, rgba):
        """Keep alternating resampling halos on the moving ink edge."""
        neck, face = masks["neck"], masks["face"]
        xs = np.flatnonzero(neck.any(axis=0))
        if xs.size < 8:
            return
        ys = neck[:, xs].argmax(axis=0)
        valid = (ys > 0) & (ys + 4 < neck.shape[0])
        xs, ys = xs[valid], ys[valid]
        offsets = np.arange(-1, 5)
        rows = ys[:, None] + offsets
        rgb = rgba[rows, xs[:, None], :3].astype(float)
        light = rgb.mean(axis=2)
        interior = light[:, 3:]
        base = interior.mean(axis=1)
        supported = (face[ys-1, xs] & neck[rows[:, 1:], xs[:, None]].all(axis=1)
                     & (rgba[rows, xs[:, None], 3] >= 250).all(axis=1)
                     & (np.ptp(interior, axis=1) <= 10) & (light[:, 0] < base - 45))
        delta = light[:, 1] - base
        ringing = supported & (np.abs(delta) >= 12) & ((light[:, 2] - base) * delta < 0)
        adjacent = (np.diff(xs) == 1) & (np.abs(np.diff(ys)) <= 1)
        pairs = adjacent & ringing[1:] & ringing[:-1] & (delta[1:] * delta[:-1] < 0)
        if pairs.sum() < 3:
            return
        move = supported & (np.abs(delta) >= 8)
        masks["face"], masks["neck"] = face.copy(), neck.copy()
        masks["face"][ys[move], xs[move]] = True
        masks["neck"][ys[move], xs[move]] = False

    @staticmethod
    def _rear_hair_overlap(mask, fill, parts, alpha):
        """Support cheek turns and bang shifts with a hidden rear-hair margin.

        Only grow from substantial locks touching the same head. Intersect
        with fully opaque front layers so the neutral silhouette is unchanged.
        Scale to the face, not to a fixed number of canvas pixels.
        """
        import cv2

        face = parts["face"]
        rows, cols = np.nonzero(face)
        if cols.size < 150:
            return fill
        w = int(np.ptp(cols)) + 1
        h = int(np.ptp(rows)) + 1
        reach = min(round(.38 * w), round(.36 * h))
        if reach < 6 or w > 2.5 * h:
            return fill
        y0 = max(0, int(rows.min()) - round(.6 * h))
        y1 = int(rows.max()) + 1
        x0 = max(0, int(cols.min()) - reach)
        x1 = int(cols.max()) + reach + 1
        box = np.s_[y0:y1, x0:x1]
        local = mask[box]
        if local.sum() < max(50, .03 * w * h):
            return fill
        target = face[box].copy()
        for name, front in parts.items():
            if name.startswith(("hair_front", "hair_side", "hair_bangs")):
                target |= front[box]
        target &= (alpha[box] == 255) & ~local
        # Tiny dust or detached specks cannot seed a full hair patch.
        radius = max(1, min(5, round(reach / 15)))
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2*radius+1, 2*radius+1))
        source = cv2.morphologyEx(local.astype(np.uint8), cv2.MORPH_OPEN, kernel)
        if not source.any():
            return fill
        distance = cv2.distanceTransform(1 - source, cv2.DIST_L2, 5)
        # Propagate only into connected targets in contact with this strand.
        valid = target & (distance <= reach)
        _, ids = cv2.connectedComponents(valid.astype(np.uint8), connectivity=8)
        seeds = np.unique(ids[valid & (distance <= max(3, 2*radius))])
        if not seeds.size:
            return fill
        result = fill.copy()
        result[box] |= np.isin(ids, seeds)
        # A substantial front cap can sit farther from a rear lock than the
        # local cheek margin. Continue the same connected rear lock along
        # the crown, below opaque foreground pixels only. Keep a narrow free
        # outer edge so the actual silhouette can still move in both directions.
        if "hair_front" in parts:
            from .figure_fusion import crown_support
            result |= crown_support(parts, mask, result, alpha, w, h)
        return result

    @staticmethod
    def _jaw_collar_overlap(mask, fill, neck, face, collar):
        """Extend rear hair above collar edges up behind the jaw to cover pitch-induced gaps."""
        rows, cols = np.nonzero(neck)
        jaw = np.flatnonzero(face.any(axis=1))
        if not rows.size or not jaw.size:
            return fill
        height = jaw[-1] - jaw[0] + 1
        if abs(rows.min() - jaw[-1]) > .15 * height:
            return fill
        pad = max(1, round(.09 * height))
        start = max(0, rows.min() - pad)
        end = min(len(mask), rows.min() + pad)
        x = np.arange(mask.shape[1])
        sides = ((x >= cols.min() - 3*pad) & (x <= cols.max() + 3*pad)
                 & ((x < cols.min()) | (x > cols.max())))
        near = mask[start:end].any(axis=0)
        if not near.any():
            return fill
        center = (cols.min() + cols.max()) / 2
        left = np.flatnonzero(near).mean() < center
        sides &= (x < center) if left else (x > center)
        # The hair and neck move independently. Tuck the supported edge
        # under the neck so subpixel filtering cannot open a vertical seam.
        inset = min(max(1, pad // 3), (cols.max() - cols.min() + 1) // 4)
        edge = cols.min() if left else cols.max()
        distance = (x - edge) if left else (edge - x)
        strip = (distance >= 0) & (distance < inset)
        result = fill.copy()
        for y in range(start, end):
            support = collar[y:y+pad+1].any(axis=0)
            result[y] |= support & sides & (face[y] | collar[y]) & ~mask[y]
            if (support & sides & (distance == -1)).any():
                result[y] |= strip & (face[y] | neck[y] | collar[y]) & ~mask[y]
        return result

    @staticmethod
    def _limit_neck_fill(neck, fill, face):
        """Keep upper neck infill under the jaw without widening it into hair."""
        rows, cols = np.nonzero(neck)
        jaw = np.flatnonzero(face.any(axis=1))
        if not rows.size or not jaw.size:
            return fill
        top, bottom = rows.min(), rows.max()
        if abs(top - jaw[-1]) > .15 * (jaw[-1] - jaw[0] + 1):
            return fill
        result = fill.copy()
        stop = (top + bottom) // 2 + 1
        result[:stop, :cols.min()] = False
        result[:stop, cols.max()+1:] = False
        return result

    @staticmethod
    def _limit_chin_fill(face, fill, neck):
        """Do not extend a visible chin sideways into the hair at neck height."""
        rows = np.flatnonzero(face.any(axis=1))
        collar = np.flatnonzero(neck.any(axis=1))
        if not rows.size or not collar.size:
            return fill
        height = rows[-1] - rows[0] + 1
        if abs(collar[0] - rows[-1]) > .15 * height:
            return fill
        result = fill.copy()
        start = max(rows[0], rows[-1] - int(.12 * height))
        for y in range(start, rows[-1] + 1):
            cols = np.flatnonzero(face[y])
            if cols.size:
                result[y, :cols[0]] = False
                result[y, cols[-1]+1:] = False
        result[rows[-1]+1:] = False
        return result

    @staticmethod
    def _fill_holes(mask: np.ndarray) -> np.ndarray:
        """填掉掩码内部的洞（保留外轮廓的凹陷）。

        脸层必须**整块覆盖**五官位置：``self_split`` 的五官补切会把眼/眉/嘴从
        face 掩码里扣出去，于是导出后的 ``face.png`` 在这些位置是透明的——
        在播放器里关掉眼睛层就直接透出背景（实测自生成素材：眼睛区域 face
        alpha 只有 0.28、眼∩脸 = 0px）。文档里"脸层不挖洞"的约定必须在这里
        兑现，而不是靠调用方记得不要扣像素。
        """
        try:
            import cv2  # type: ignore
        except ImportError:  # pragma: no cover
            return mask
        binary = mask.astype(np.uint8)
        contours, _ = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if not contours:
            return mask
        filled = np.zeros_like(binary)
        cv2.drawContours(filled, contours, -1, 1, thickness=cv2.FILLED)
        return filled.astype(bool)

    @staticmethod
    def _dilate(mask: np.ndarray, radius: int) -> np.ndarray:
        """布尔掩码膨胀 ``radius`` 像素（无 cv2 时退化为原样返回）。"""
        try:
            import cv2  # type: ignore
        except ImportError:  # pragma: no cover
            return mask
        size = max(1, int(radius) * 2 + 1)
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (size, size))
        return cv2.dilate(mask.astype(np.uint8), kernel).astype(bool)

    @staticmethod
    def _close(mask: np.ndarray, radius: int) -> np.ndarray:
        """闭运算：先膨胀后腐蚀，把 ≤2px 的缝接起来而不改变外轮廓大小。"""
        try:
            import cv2  # type: ignore
        except ImportError:  # pragma: no cover
            return mask
        size = max(1, int(radius) * 2 + 1)
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (size, size))
        closed = cv2.morphologyEx(mask.astype(np.uint8), cv2.MORPH_CLOSE, kernel)
        return closed.astype(bool)

    @staticmethod
    def _drop_dust(mask: np.ndarray, min_px: int) -> np.ndarray:
        """丢掉面积小于 ``min_px`` 的孤立连通块。"""
        try:
            import cv2  # type: ignore
        except ImportError:  # pragma: no cover
            return mask
        num, labels, stats, _ = cv2.connectedComponentsWithStats(
            mask.astype(np.uint8), connectivity=8)
        keep = np.zeros(mask.shape, dtype=bool)
        for idx in range(1, num):
            if stats[idx, cv2.CC_STAT_AREA] >= min_px:
                keep |= labels == idx
        return keep

    @classmethod
    def _remove_isolated_completion(
        cls,
        layer_arr: np.ndarray,
        visible_mask: np.ndarray,
        completion_mask: np.ndarray,
    ) -> Tuple[np.ndarray, int]:
        """Remove generated alpha islands disconnected from the visible mask.

        Amodal completion is allowed to extend behind an occluder, but every
        generated region needs a one-pixel contact with the observed part. A
        disconnected generated component has no source-grounded attachment and
        becomes a floating shard after mesh deformation. Original visible
        pixels are left untouched. The return value is the number of generated
        pixels removed for provenance and QA reporting.
        """
        if not np.any(completion_mask):
            return layer_arr, 0
        try:
            import cv2  # type: ignore
        except ImportError:  # pragma: no cover
            return layer_arr, 0
        alpha = np.asarray(layer_arr)[..., 3] > 0
        visible = np.asarray(visible_mask, dtype=bool) & alpha
        generated = np.asarray(completion_mask, dtype=bool) & alpha & ~visible
        if not generated.any():
            return layer_arr, 0
        # A one-pixel support band tolerates antialiased seams while still
        # rejecting a visibly detached 2px+ island.
        support = cls._dilate(visible, 1)
        count, labels = cv2.connectedComponents(generated.astype(np.uint8), connectivity=8)
        # One lookup per pixel even for highly fragmented, high-resolution masks.
        keep = np.zeros(count, dtype=bool)
        keep[labels[support]] = True
        keep[0] = True
        remove = ~keep[labels]
        removed = int(remove.sum())
        if removed:
            layer_arr = np.asarray(layer_arr).copy()
            layer_arr[remove] = 0
        return layer_arr, removed

    def _review_elbow_joints(
        self,
        part_masks: Dict[str, np.ndarray],
        joint_records: Dict[str, Dict],
        arm_source_masks: Dict[str, np.ndarray],
    ) -> None:
        """稳定化后复核肘关节；任一子层被删除/清空都撤销接缝证据。

        复核直接更新 ``joint_records`` 中的原字典，使后续按层建立的索引和
        manifest 收集共享同一份最终状态。几何扫描只读取最终两掩码和拆分前
        原始手臂，不修改它们。
        """
        if not joint_records:
            return
        # 局部导入与 part_split 的延迟导入同理，避免包初始化环。
        from core.segment_engine.joint_seam import evaluate_elbow

        diagnostic_keys = ("delta_max_px", "last_attempt", "overlap_exhausted", "folded_material")
        for source_name, record in joint_records.items():
            upper_name = record.get("upper_layer")
            lower_name = record.get("lower_layer")
            upper = part_masks.get(upper_name)
            lower = part_masks.get(lower_name)
            if (upper is None or lower is None
                    or not np.asarray(upper, dtype=bool).any()
                    or not np.asarray(lower, dtype=bool).any()):
                if record.get("reason_code"):
                    record["pre_stabilization_reason_code"] = record["reason_code"]
                record["status"] = "rejected"
                record["reason_code"] = "layer_removed_by_stabilization"
                record["reason"] = (
                    "稳定化后上臂或小臂层缺失/为空，不能创建肘关节")
                record["overlap_bbox"] = None
                log.warning(f"肘关节 {source_name}: {record['reason']}")
                continue

            pivot = record.get("pivot")
            source = arm_source_masks.get(source_name)
            if pivot is None or source is None:
                # 正常切分不会走到这里；缺少复核上下文时绝不能保留 passed。
                record["status"] = "rejected"
                record["reason_code"] = "elbow_review_context_missing"
                record["reason"] = "缺少原始手臂掩码或合法肘点，无法复核接缝"
                continue

            previous_diagnostics = {
                key: record[key] for key in diagnostic_keys if key in record
            }
            overlap_px = int(record.get("overlap_px") or 0)
            if record.get("folded_material"):
                from core.segment_engine.folded_arm import evaluate_folded_elbow
                reviewed = evaluate_folded_elbow(
                    source_name, upper, lower, source, record["folded_material"])
            else:
                reviewed = evaluate_elbow(
                    source_name, upper, lower, pivot, source,
                    overlap_px=overlap_px,
                )
            reviewed.update(previous_diagnostics)
            record.clear()
            record.update(reviewed)
            if record["status"] != "passed":
                log.warning(
                    f"肘关节 {source_name} 稳定化复核未通过: "
                    f"{record.get('first_failure_reason') or record.get('reason_code')}"
                )

    def _stabilize_masks(
        self,
        masks: Dict[str, np.ndarray],
        size: Tuple[int, int],
    ) -> Dict[str, np.ndarray]:
        """接合碎片、剔除碎层与看不见的层。

        两个实测问题都出在这一步之前：
        * SAM 把一条缎带切成多块（相距 1~2px），导出后像被撕开；
        * ``split_garment_details`` 会留下 74px 的 ``skirt_hem`` 这种空壳层。

        五官层豁免：鼻子只有十几个像素、睫毛是细线，任何"最小面积"规则都会
        把它们误杀，闭运算也会把睫毛粘成一坨。
        """
        h, w = size
        area_floor = int(self.MIN_LAYER_AREA_RATIO * h * w)
        # 进入缝合/剪枝之前的原始掩码：用来区分「原画本来就有重叠」和「本步骤
        # 新长出来的重叠」（见 _drop_growth_into_front 的说明）。
        originals: Dict[str, np.ndarray] = {
            name: np.asarray(mask, dtype=bool).copy()
            for name, mask in masks.items()
            if np.asarray(mask).shape == (h, w)
        }
        kept: Dict[str, np.ndarray] = {}
        dropped: List[str] = []
        bridged: List[str] = []
        skirt_parts = {
            "clothes_bottom", "skirt", "skirt_body", "skirt_front",
            "skirt_back", "bottomwear", "bottomwear_front", "bottomwear_back",
            "skirt_inner", "skirt_hem", "skirt_hem_L", "skirt_hem_R",
            "waistband",
        }
        skirt_original: Dict[str, np.ndarray] = {}
        for name, mask in masks.items():
            if name in skirt_parts:
                source = np.asarray(mask, dtype=bool)
                if source.shape == (h, w):
                    skirt_original[name] = source.copy()
        for part, mask in masks.items():
            m = np.asarray(mask, dtype=bool)
            if m.shape != (h, w) or not m.any():
                dropped.append(part)
                continue
            if part in self.FACE_FEATURE_PARTS or part in self.RIG_REQUIRED_PARTS:
                kept[part] = m
                continue
            if part in skirt_parts:
                if int(m.sum()) < area_floor:
                    dropped.append(part)
                    continue
                kept[part] = m
                continue
            if self.MASK_CLOSE_RADIUS > 0:
                closed = self._close(m, self.MASK_CLOSE_RADIUS)
                if int(closed.sum()) > int(m.sum()):
                    bridged.append(part)
                m = closed
            total = int(m.sum())
            if total <= 0:
                dropped.append(part)
                continue
            m = self._drop_dust(m, max(self.DUST_MIN_PX, int(self.DUST_AREA_RATIO * total)))
            if int(m.sum()) < area_floor:
                dropped.append(part)
                continue
            kept[part] = m
        if skirt_original:
            original_union = np.logical_or.reduce(list(skirt_original.values()))
            kept_skirt = [mask for name, mask in kept.items() if name in skirt_parts]
            source_union = np.logical_or.reduce(kept_skirt) if kept_skirt else np.zeros((h, w), dtype=bool)
            missing = original_union & ~source_union
            if missing.any():
                for part in ("clothes_bottom", "skirt", "skirt_body", "skirt_front", "bottomwear"):
                    source = skirt_original.get(part)
                    if part in kept and source is not None:
                        kept[part] |= source & missing
                        break
        if bridged:
            log.info(f"Bridged split fragments: {sorted(bridged)}")
        if dropped:
            log.info(f"Dropped empty/negligible layers (<{area_floor}px): {sorted(dropped)}")
        return self._drop_growth_into_front(kept, originals, (h, w))

    def _drop_growth_into_front(
        self,
        kept: Dict[str, np.ndarray],
        originals: Dict[str, np.ndarray],
        size: Tuple[int, int],
    ) -> Dict[str, np.ndarray]:
        """缝合/闭运算不得把后排层长进它前面的层。

        闭运算会把细缝桥接起来，副作用是让后排层向外长 1~2px。若这几像素原本
        属于**画在它前面**的层，就凭空造出了一处重叠；而遮挡图把重叠解读成
        「后面的层被整块前排挡住」，于是脖子被判定遮挡区 76 倍、补画被守卫
        拦下，最终在清单里记成缺件（实测真实立绘：缝合前 neck 838px 与上衣
        零重叠，缝合后 960px、重叠 152px）。

        这里只退回**本步骤新长出来的**像素：原画本来就存在的重叠保留原样，
        因为那是「谁在谁后面」的真实证据（后发被脸压住正是靠它触发补画）。
        """
        h, w = size
        order = self.STANDARD_LAYER_ORDER
        known = [n for n in order if n in kept]
        unknown = sorted(n for n in kept if n not in order)
        draw_seq = known + unknown

        front_owned = np.zeros((h, w), dtype=bool)
        result: Dict[str, np.ndarray] = {}
        for name in reversed(draw_seq):
            current = np.asarray(kept[name], dtype=bool)
            original = originals.get(name)
            if original is not None:
                grown = current & ~original
                if grown.any() and front_owned.any():
                    current = current & ~(grown & front_owned)
                front_owned |= original
            else:
                front_owned |= current
            if current.any():
                result[name] = current
        result = {name: result[name] for name in kept if name in result}
        return result

    @staticmethod
    def _erase_features(layer_arr: np.ndarray, mask: np.ndarray,
                        feature_mask: np.ndarray,
                        force_mask: Optional[np.ndarray] = None) -> np.ndarray:
        """把脸层里被五官盖住的像素换成周围肤色（alpha 不变）。

        为什么不直接把五官区域挖成透明：眨眼/闭嘴时会把脸上的洞露出来，透出背景。
        这里用「脸层自身可见像素」作为唯一已知区域做 inpaint，填充色因此只会来自
        额头/脸颊的皮肤，不会把头发或背景的颜色渗进来。

        只擦「皮肤 / 深色墨线 / 高饱和虹膜」，**亮而低饱和的发丝原样保留**：
        脸层是实心脸形，刘海被画在脸层后面时，那一块存的就是发色；不加这条
        约束会把刘海 inpaint 成肤色，在额头上涂出一块白斑。
        """
        holes = np.asarray(mask, dtype=bool) & np.asarray(feature_mask, dtype=bool)
        forced = np.zeros_like(holes)
        if force_mask is not None:
            forced = np.asarray(mask, dtype=bool) & np.asarray(force_mask, dtype=bool)
            holes |= forced
        if not holes.any():
            return layer_arr
        rgb = layer_arr[..., :3]
        lum = (0.299 * rgb[..., 0] + 0.587 * rgb[..., 1]
               + 0.114 * rgb[..., 2]).astype(np.float32)
        hi = rgb.max(axis=2).astype(np.float32)
        lo = rgb.min(axis=2).astype(np.float32)
        sat = (hi - lo) / np.clip(hi, 1.0, None)
        hair_like = (
            (lum >= LayerComposer.FEATURE_ERASE_INK_LUM)
            & (sat < LayerComposer.FEATURE_ERASE_HAIR_SAT)
            & ~face_detect.skin_mask(rgb)
        )
        # Forced semantic features win over the pale-hair exception.  This is
        # deliberately applied only inside the face mask, so it cannot erase
        # an independent fringe layer.
        holes &= (~hair_like | forced)
        if not holes.any():
            return layer_arr
        known = np.asarray(mask, dtype=bool) & ~holes
        if not known.any():
            return layer_arr
        try:
            import cv2  # type: ignore
        except ImportError:  # pragma: no cover
            fill = np.median(layer_arr[known][:, :3], axis=0).astype(np.uint8)
            layer_arr[holes, :3] = fill
            return layer_arr

        ys, xs = np.nonzero(mask)
        pad = 8
        h, w = mask.shape
        y0, y1 = max(0, int(ys.min()) - pad), min(h, int(ys.max()) + pad + 1)
        x0, x1 = max(0, int(xs.min()) - pad), min(w, int(xs.max()) + pad + 1)
        sub_src = np.ascontiguousarray(layer_arr[y0:y1, x0:x1, :3])
        # 「脸层可见像素」之外的区域也标成待补：否则 inpaint 会把画布上的黑色当已知色
        unknown = (~known[y0:y1, x0:x1]).astype(np.uint8) * 255
        bgr = cv2.cvtColor(sub_src, cv2.COLOR_RGB2BGR)
        filled = cv2.cvtColor(
            cv2.inpaint(bgr, unknown, 5, cv2.INPAINT_TELEA), cv2.COLOR_BGR2RGB)
        sub_holes = holes[y0:y1, x0:x1]
        view = layer_arr[y0:y1, x0:x1]
        view[sub_holes, :3] = filled[sub_holes]
        return layer_arr

    @staticmethod
    def _bbox_overlap(a: np.ndarray, b: np.ndarray) -> bool:
        """Return True if boolean masks *might* overlap (cheap bbox test)."""
        def bbox(m: np.ndarray):
            ys, xs = np.where(m)
            if len(xs) == 0:
                return (0, 0, 0, 0)
            return (int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max()))
        ax0, ay0, ax1, ay1 = bbox(a)
        bx0, by0, bx1, by1 = bbox(b)
        if ax0 > bx1 or bx0 > ax1 or ay0 > by1 or by0 > ay1:
            return False
        return True
