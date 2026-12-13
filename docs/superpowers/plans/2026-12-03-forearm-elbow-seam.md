# 前臂肘关节与接缝闸门 Implementation Plan

> 执行结果（2026-12-04）：Task 1–7 已完成，最终 `tests/unit` 为 2054 passed / 3 skipped。
> 真实样例硬切旋转未通过后，交付路径改为 `ElbowBend_*` 平滑 warp；官方 Core 受控渲染通过，
> 真实 36 层样例静止一致、参数驱动和肩链回归通过，美术观感仍待签核。未提交。

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 让 `ParamArmLB/RB` 只在肘部接缝通过几何与官方 Core 验收时驱动小臂、袖口和手，并把现有挥手改成有预备、过冲和错峰的肩肘动作。

**Architecture:** 在切分阶段测量肘点并搜索最小重叠带，接缝证据存入 manifest 顶层 `joints`。导出时把记录传给骨骼和 DeformerHierarchy：通过的一侧创建 `ForearmRotation_*`，未通过或旧产物回退到整条肩臂 warp。恢复 40c3cac 的子孙并集尺度规则，最后用官方 Cubism Core 和真实样例复核。

**Tech Stack:** Python 3.11+、NumPy、OpenCV、Pillow、pytest、live2d-py / Cubism Core、OpenGL 像素探针。

**Spec:** `docs/staging/specs/2026-12-03-forearm-elbow-seam.md`

**提交约束:** 不自动执行 `git commit`、`git push`、发布或上传。每个任务完成后只报告改动与测试证据，由用户决定是否提交。

---

## File map

- Create `core/segment_engine/joint_seam.py`：肘点、旋转、距离/裂缝指标、最小重叠搜索、稳定化后复核。
- Modify `core/segment_engine/part_split.py`：`split_limb_segments` 可选接收 `joint_records`，生成通过/拒绝记录。
- Modify `core/segment_engine/composer.py`：保存拆分前手臂源掩码，稳定化后复核，给层信息写 `joint_id` 与内部完整 `joint` 记录。
- Modify `core/segment_engine/layer_manifest.py`：schema 1.2、`joints` 顶层字段、层 `joint_id`。
- Modify `core/segment_engine/layer_quality.py`：重叠白名单及 RGBA 一致性复核。
- Modify `core/workflow.py`：质量评分传入图层目录，使像素一致性检查可执行。
- Modify `live2d_builder/layer_loader.py`、`live2d_builder/pipeline.py`：读取并透传 joints。
- Modify `live2d_builder/bones/deformers.py`：肘点覆盖、按侧启用/回退、恢复前臂结构。
- Modify `live2d_builder/exporter/moc3_pipeline.py`：恢复 `lift/lift_lean` 子孙并集尺度。
- Modify `api/services/python_bridge.go`、`api/services/stage_progress.go`、`api_server.py`：三条导出路径传 `joints`。
- Modify `live2d_builder/motion/motion3.py`：扩展 `wave`。
- Tests: `test_joint_seam.py`、`test_part_refinement.py`、`test_layer_manifest.py`、`test_layer_quality.py`、`test_layer_loader.py`、`test_deformer_hierarchy_rotation.py`、`test_bone_weights.py`、`test_moc3_deformers.py`、`test_motion3.py`、新增 `tests/integration/test_forearm_elbow_acceptance.py`。

---

### Task 1: 独立接缝几何模块

**Files:**
- Create: `core/segment_engine/joint_seam.py`
- Create: `tests/unit/test_joint_seam.py`

- [ ] **Step 1: 写失败测试**

```python
import numpy as np
from core.segment_engine.joint_seam import elbow_pivot, evaluate_elbow, plan_elbow_overlap


def _arm(width=80, top=20, cut=90, bottom=160):
    mask = np.zeros((200, 200), dtype=bool)
    for y in range(top, bottom):
        inset = abs(y - 90) // 12
        mask[y, 60 + inset:140 - inset] = True
    return mask


def test_pivot_is_the_contact_center_not_the_lower_centroid():
    arm = _arm()
    upper, lower = arm.copy(), arm.copy()
    upper[90:] = False
    lower[:90] = False
    _upper, _lower, record = plan_elbow_overlap(
        "arm_R", arm, upper, lower, cut_y=90)
    assert record["pivot"][1] == 90.0
    assert 90 <= record["pivot"][0] <= 110
    assert record["contact_width_px"] >= 4


def test_overlap_is_the_minimum_that_preserves_rest_union():
    arm = _arm()
    upper, lower = arm.copy(), arm.copy()
    upper[90:] = False
    lower[:90] = False
    _upper, _lower, record = plan_elbow_overlap(
        "arm_R", arm, upper, lower, cut_y=90)
    assert record["overlap_px"] % 2 == 0
    assert record["status"] in {"passed", "rejected"}
    if record["status"] == "passed":
        assert record["overlap_bbox"] is not None


def test_rejected_seam_never_reports_pass_without_all_angles():
    arm = _arm()
    upper, lower = arm.copy(), arm.copy()
    upper[90:] = False
    lower[:90] = False
    record = evaluate_elbow("arm_R", upper, lower, (100.0, 90.0), arm, overlap_px=0)
    assert set(record["per_angle"]) == {-30, -20, -10, 0, 10, 20, 30}
    assert record["status"] in {"passed", "rejected"}
    assert "reason_code" in record or record["status"] == "passed"
```

- [ ] **Step 2: 运行并确认失败**

Run: `python -m pytest tests/unit/test_joint_seam.py -q -p no:cacheprovider`
Expected: collection `ImportError: cannot import name 'elbow_pivot'`。

- [ ] **Step 3: 实现几何模块**

`elbow_pivot(mask, cut_y)` 统计 `cut_y-2..cut_y+2` 行的不同前景横坐标；宽度 `<4` 返回 `None`，否则返回 `(median(xs), float(cut_y))` 和宽度。

`evaluate_elbow()` 使用 `cv2.warpAffine` 绕枢轴旋转小臂与接口掩码。距离场由 `cv2.distanceTransform((~upper).astype(np.uint8), cv2.DIST_L2, 5)` 计算；取旋转后小臂最上沿 3 行接口像素的距离。`gap95` 为 95 分位，`gap_max` 为最大值。`interface_contact` 用 `cv2.dilate(upper, 3×3)` 与旋转接口的交集判定。`crack_px` 在以枢轴为中心、边长 `2×contact_width` 的 ROI 内计算 `source_mask & ~(upper | rotated_lower)`。

任一角度不满足 `gap95<=1.5`、`gap_max<=3.0`、`interface_contact`、`crack_px<=max(8, 0.001*source_mask.sum())`，记录 `rejected` 和首个失败原因；全部通过才为 `passed`。`per_angle` 保存每个角度的四项读数。

`plan_elbow_overlap(joint_id, source_mask, upper, lower, cut_y, pivot=None, contact_width=None)` 从 `δ=0` 到 `min(0.25*lower_height, 0.75*contact_width)`，步长 2；每次复制一份 upper，并把原 arm 的 `cut_y:cut_y+δ` 行加入其中，选择最小通过值。函数返回 `(upper, lower, record)`，不修改调用方传入的两个掩码。`pivot` / `contact_width` 未提供时由 `elbow_pivot()` 计算；无法计算时返回原掩码与 `status="rejected"`、`reason_code="elbow_pivot_unavailable"` 的记录。记录包含：

```python
{
    "schema_version": 1,
    "joint_id": "arm_R",
    "source": "arm_R",
    "side": "R",
    "upper_layer": "arm_upper_R",
    "lower_layer": "arm_lower_R",
    "pivot": [float(x), float(y)],
    "cut_y": 90,
    "contact_width_px": width,
    "overlap_px": delta,
    "overlap_bbox": [x0, y0, x1, y1] or None,
    "status": "passed" or "rejected",
    "reason_code": None or "seam_angle_failed",
    "angles_tested": [-30, -20, -10, 0, 10, 20, 30],
    "per_angle": {...},
    "method": "source_mask_rotation_scan",
}
```

- [ ] **Step 4: 运行测试**

Run: `python -m pytest tests/unit/test_joint_seam.py -q -p no:cacheprovider`
Expected: `3 passed`。

---

### Task 2: 接入切分、稳定化复核与 manifest

**Files:**
- Modify: `core/segment_engine/part_split.py:1209-1241`
- Modify: `core/segment_engine/composer.py:394-424,528-578`
- Modify: `core/segment_engine/layer_manifest.py:31,462-570,586-690`
- Modify: `tests/unit/test_part_refinement.py:135-148`
- Modify: `tests/unit/test_layer_manifest.py`

- [ ] **Step 1: 修改守恒测试并新增 manifest 测试**

把 `test_arm_is_split_at_the_elbow` 中“交集必须为空”改为：

```python
overlap = masks["arm_upper_L"] & masks["arm_lower_L"]
assert int((masks["arm_upper_L"] | masks["arm_lower_L"]).sum()) == int(arm.sum())
assert int(overlap.sum()) == 0, "默认矩形手臂应在 δ=0 通过，不应无故重叠"
```

新增测试：`split_limb_segments({"arm_L": arm}, joint_records=records)` 后，`records["arm_L"]["pivot"]` 存在；`build_manifest()` 收到带 `joint` 的两层后，`manifest.to_dict()["joints"]["arm_L"]["status"] == "passed"`，且层字典只有 `joint_id`、没有完整 `joint`。另写一条旧 layers 无 `joint` 的用例，断言 `manifest.joints == {}`、层 `joint_id is None`。

- [ ] **Step 2: 运行测试确认失败**

Run: `python -m pytest tests/unit/test_part_refinement.py::test_arm_is_split_at_the_elbow tests/unit/test_layer_manifest.py -q -p no:cacheprovider`
Expected: `TypeError: split_limb_segments() got an unexpected keyword argument 'joint_records'`。

- [ ] **Step 3: 保持旧调用兼容地生成记录**

```python
def split_limb_segments(part_masks, joint_records=None):
    ...
    if split is None:
        result[key] = mask
        continue
    upper, lower = split
    pivot_info = elbow_pivot(mask, cut_y=top + height // 2)
    if pivot_info is None:
        result[key] = mask
        continue
    pivot, contact_width = pivot_info
    upper, lower, record = plan_elbow_overlap(
        key, mask, upper, lower, cut_y, pivot, contact_width)
    result[f"arm_upper_{side}"] = upper
    result[f"arm_lower_{side}"] = lower
    if joint_records is not None:
        joint_records[key] = record
```

`refine_part_masks(..., joint_records=None)` 把该参数继续传给 `split_limb_segments`；现有调用不传时行为不变。

- [ ] **Step 4: 稳定化后复核并写入层信息**

在 composer 调 `refine_part_masks` 前保存：

```python
arm_source_masks = {
    key: value.copy() for key, value in part_masks.items()
    if key in {"arm_L", "arm_R"}
}
joint_records: Dict[str, Dict] = {}
part_masks, refine_warnings = refine_part_masks(
    part_masks, img_arr, joint_records=joint_records)
```

`_stabilize_masks` 后，对每条记录确认 upper/lower 仍存在；任一缺失就把状态改为 `rejected`、原因 `layer_removed_by_stabilization`。否则用最终两掩码和对应 `arm_source_masks[source]` 重新调用 `evaluate_elbow`，更新 `per_angle/status` 与 `overlap_bbox`。

构造每层 info 时：

```python
joint = next((record for record in joint_records.values()
              if part in {record["upper_layer"], record["lower_layer"]}), None)
if joint is not None:
    info["joint_id"] = joint["joint_id"]
    info["joint"] = joint
```

- [ ] **Step 5: 扩展 manifest**

`SCHEMA_VERSION = "1.2"`。`LayerEntry` 增加 `joint_id: Optional[str] = None`，`to_dict()` 输出它。`LayerManifest` 增加：

```python
joints: Dict[str, Dict[str, Any]] = field(default_factory=dict)
```

`to_dict()` 输出 `"joints": {key: dict(value) for key, value in self.joints.items()}` 和 `"joint_seam": {"passed": [...], "rejected": [...], "unknown": [...]}`。`build_manifest` 在逐层循环前收集 `raw.get("joint")`，以 `joint_id` 为键；层条目只接收 `joint_id=layer.get("joint_id")`。

- [ ] **Step 6: 运行相关测试**

Run: `python -m pytest tests/unit/test_joint_seam.py tests/unit/test_part_refinement.py tests/unit/test_layer_manifest.py -q -p no:cacheprovider`
Expected: 全部通过，无既有守恒断言失败。

---

### Task 3: 质量门承认有证据的肘接重叠

**Files:**
- Modify: `core/segment_engine/layer_quality.py:320-342,473-529`
- Modify: `core/workflow.py:600-617`
- Modify: `tests/unit/test_layer_quality.py`

- [ ] **Step 1: 写白名单与无效证据测试**

构造 `arm_upper_R` / `arm_lower_R` 高 IoU 掩码，并分别测试：

1. `joints["arm_R"]["status"]="passed"`，交集位于 `overlap_bbox` 内且两层 RGBA 在交集处逐值相同：`check_overlap` 不报这一对。
2. 没有 joints：仍报普通重叠。
3. 有 passed 记录但交集越出 `overlap_bbox`，或交集像素 RGB/alpha 不一致：仍报缺陷，并在 `joint_overlap_evidence` 中给出原因。

- [ ] **Step 2: 实现**

将 `check_overlap(masks, joints=None)` 的默认行为保持不变。对 `arm_upper_<side>` 与 `arm_lower_<side>` 这一对，查找 `joint_id=arm_<side>`；只有 `status=="passed"` 且实际交集落在 `overlap_bbox` 内才跳过 IoU 告警。

新增：

```python
def joint_overlap_evidence(layers_dir: Path, joints: Dict[str, dict]) -> List[str]:
    """比较交集区域的两层 RGBA；无法读取图片或像素不同即返回原因。"""
```

`score()` 从 `layer_manifest.json` 读 `joints`，并把 `layers_dir` 传给 `score_masks`。`score_masks(..., joints=None, layers_dir=None)` 对 `pairwise_overlap` 使用 `functools.partial(check_overlap, joints=joints)`；证据错误放入 `defects["joint_overlap_evidence"]`。`workflow._score_layering_quality` 同样传入 `joints` 和 `layers_dir`，禁止只凭白名单忽略真实像素冲突。

- [ ] **Step 3: 运行**

Run: `python -m pytest tests/unit/test_layer_quality.py tests/unit/test_workflow_partial.py -q -p no:cacheprovider`
Expected: 全部通过。

---

### Task 4: 肘点覆盖、动态目标匹配与肩链尺度

**Files:**
- Modify: `live2d_builder/bones/deformers.py:317-380,552-591,942-1054`
- Modify: `live2d_builder/exporter/moc3_pipeline.py:1735-1775`
- Modify: `tests/unit/test_deformer_hierarchy_rotation.py`
- Modify: `tests/unit/test_bone_weights.py`
- Modify: `tests/unit/test_moc3_deformers.py`

- [ ] **Step 1: 写失败测试**

新增/修改断言：

```python
def test_elbow_pivot_overrides_lower_arm_centroid():
    positions = BoneHierarchy().get_bone_positions(
        {"arm_lower_R": (999.0, 999.0)},
        joint_positions={"ForearmBack_R": (400.5, 319.8)},
    )
    assert positions["ForearmBack_R"] == (400.5, 319.8)


def test_rejected_joint_returns_lower_cuff_and_hand_to_shoulder():
    out = _build(
        ["arm_upper_R", "arm_lower_R", "cuff_R", "hand_R"],
        joints={"arm_R": {"status": "rejected", "pivot": [1, 2]}},
    )
    by_name = {d["name"]: d for d in out["deformers"]}
    assert "ForearmRotation_R" not in by_name
    assert set(by_name["ShoulderLift_R"]["targets"]) == {
        "arm_upper_R", "arm_lower_R", "cuff_R", "hand_R"}


def test_passed_joint_reserves_only_that_sides_forearm_targets():
    out = _build(
        ["arm_upper_L", "arm_lower_L", "cuff_L", "hand_L",
         "arm_upper_R", "arm_lower_R", "cuff_R", "hand_R"],
        joints={"arm_R": {"status": "passed", "pivot": [400.5, 319.8]}},
    )
    by_name = {d["name"]: d for d in out["deformers"]}
    assert set(by_name["ShoulderLift_R"]["targets"]) == {"arm_upper_R"}
    assert {"arm_lower_R", "cuff_R", "hand_R"} <= set(
        by_name["ForearmRotation_R"]["targets"])
    assert "ForearmRotation_L" not in by_name
    assert "arm_lower_L" in by_name["ShoulderLift_L"]["targets"]
```

`_build` 测试 helper 增加可选 `joints`，传给 `DeformerHierarchy.build(..., joints=joints)`。

- [ ] **Step 2: 运行确认失败**

Run: `python -m pytest tests/unit/test_deformer_hierarchy_rotation.py tests/unit/test_bone_weights.py -q -p no:cacheprovider`
Expected: `TypeError` 或缺少 `joint_positions` / `joints` 参数。

- [ ] **Step 3: 实现肘点覆盖**

`BoneHierarchy.build(..., joint_positions=None)` 与 `get_bone_positions(centroids, joint_positions=None)` 在普通质心和结构补全之后执行：

```python
for bone, point in (joint_positions or {}).items():
    if bone in positions and len(point) == 2:
        positions[bone] = (float(point[0]), float(point[1]))
```

`Live2DBuilder._assign_bone_weights` 后续也必须传同一份 `joint_positions`，保证骨骼树和导出绑定使用同一肘点。

- [ ] **Step 4: 恢复并按证据启用前臂变形器**

加入 40c3cac 的 `FOREARM_ROTATION_L/R` 定义，`pivot_bone="ForearmBack_*"`、`under="ShoulderLift_*"`。ShoulderLift targets 扩展为：

```python
["arm_upper_R", "upper_arm_R", "arm_R", "upper_arm_back_right",
 "sleeve_R", "arm_lower_R", "forearm_R", "cuff_R", "hand_R"]
```

每侧 elbow 目标为 `arm_lower_* / forearm_* / cuff_* / hand_*`。在 warp 匹配前计算该侧 `elbow_enabled`：仅当 joints 中存在 `arm_<side>`、`status=="passed"` 且 pivot 合法时为 true。启用时，ShoulderLift 的 `_matched_targets` 排除该侧 elbow 名字；未启用时不排除，由肩 warp 全部认领。随后 rotation 循环只创建启用的 forearm spec，其他情况写入 `rotation_skipped`，原因分别为 `missing_elbow_joint_evidence` 或 `seam_rejected`。

- [ ] **Step 5: 恢复尺度规则**

在 `build_deformers` 中保留：

```python
covering = rect_covering_descendants(name, members_by_name, parents)
rect = _member_rect(covering)
mesh_rect = (_rest_rect(covering)
             if str(entry.get("profile") or "") in {"lift", "lift_lean"}
             else _rest_rect(members))
```

补一条现有风格的数值测试：同一肩臂样例在肘链启用与回退两种结构下，`ShoulderLift_*` 的 rest 与肩部分键形尺度一致；HeadRig 的 `mesh_rect` 仍只取直接成员。

- [ ] **Step 6: 运行**

Run: `python -m pytest tests/unit/test_deformer_hierarchy_rotation.py tests/unit/test_bone_weights.py tests/unit/test_moc3_deformers.py -q -p no:cacheprovider`
Expected: 全部通过，`rotation_skipped` 对缺证据一侧有明确原因。

---

### Task 5: 三条生产导出路径透传 joints

**Files:**
- Modify: `live2d_builder/layer_loader.py:42-155,188-222`
- Modify: `live2d_builder/pipeline.py:140-225,473-524`
- Modify: `api/services/python_bridge.go:963-984`
- Modify: `api/services/stage_progress.go:488-516`
- Modify: `api_server.py:1999-2015`
- Modify: `tests/unit/test_layer_loader.py`
- Modify: `tests/unit/test_artifact_regressions.py`

- [ ] **Step 1: 写 loader 测试**

在临时目录写 schema 1.2 manifest，包含：

```python
"joints": {"arm_R": {"status": "passed", "pivot": [400.5, 319.8]}}
```

断言 `load_export_inputs(...).joints["arm_R"]["status"] == "passed"`。删除 `joints` 后再读，断言 `inputs.joints == {}`，而不是报错。

- [ ] **Step 2: 扩展数据结构**

`ExportLayerInputs` 增加 `joints: Dict[str, dict] = field(default_factory=dict)`；`read_parts_readiness` 透传 `data.get("joints")`，`load_export_inputs` 写入 `joints=dict((readiness or {}).get("joints") or {})`。

`Live2DBuilder.build(..., joints=None)` 保存 `self._joints = dict(joints or {})`，并从 passed 记录构造：

```python
joint_positions = {
    f"ForearmBack_{side}": tuple(record["pivot"])
    for side, record in self._joints.items()
    if record.get("status") == "passed"
}
```

实际键由 `joint_id` 的 `arm_L/arm_R` 得出。`_build_bones`、`_assign_bone_weights` 和 `_setup_deformers` 均使用这份数据；构建结果加入 `"joints": self._joints`。

- [ ] **Step 3: 修改三个调用点**

两处 Go 内嵌 Python 与 `api_server._load_layers_for_export` 都把 `inputs.joints` 带回：

```python
result = builder.build(
    layers, layer_opacity=inputs.layer_opacity, joints=inputs.joints)
```

Python 降级 helper `_load_layers_for_export()` 固定返回 `(layers, opacity, joints)` 三元组；`_build_live2d_model()` 增加可选关键字 `joints=None` 并传给 `builder.build`。同步修改 `api_server.py` 的实际调用点与 `tests/integration/test_moc3_product_invariant.py:84-87` 的解包。`tests/unit/test_artifact_regressions.py` 直接调用 `_build_live2d_model` 时无需传 joints，保持默认回退路径。

- [ ] **Step 4: 运行**

Run: `python -m pytest tests/unit/test_layer_loader.py tests/unit/test_artifact_regressions.py tests/integration/test_moc3_product_invariant.py -q -p no:cacheprovider`
Expected: 单元测试通过；需要真实歌手素材的集成用例按既有条件 skip，不得伪报通过。`gofmt -w api/services/python_bridge.go api/services/stage_progress.go` 后 `git diff --check` 无输出。

---

### Task 6: 官方 Core 验收与真实样例门禁

**Files:**
- Create: `tests/integration/test_forearm_elbow_acceptance.py`
- Modify: `docs/LIMITATIONS.md:107-112`（仅在真实验证通过后更新状态）

- [ ] **Step 1: 合成包测试**

构造 1024×1024 的 RGBA 手臂：上臂、小臂、袖口、手四个命名层，肘点 `(512, 512)`，并生成包含 `arm_R` passed joint 的 `builder_result`。复用 `tests/integration/test_moc3_parts_acceptance.py` 的 rotation 编译模式与 `test_pipeline_moc3_export.py` 的 `_export` / `render_probe` 路径。

测试标记：

```python
requires_pixels = pytest.mark.skipif(
    os.environ.get("LIVE2D_TEST_PIXELS") != "1",
    reason="需要 OpenGL：设 LIVE2D_TEST_PIXELS=1 开启真实渲染验收")
```

测试 `ParamArmRB=-30/0/30`：三次 `render_probe` 均成功，min/max 的像素哈希不同，`alpha_bbox` 均非空；`ParamArmRA` 与 `ParamShoulderR` 仍有效。截图写入 `tmp_path / "elbow-*.png"`。

- [ ] **Step 2: 运行 Core 测试**

Run (PowerShell):

```powershell
$env:LIVE2D_TEST_PIXELS="1"
python -m pytest tests/integration/test_forearm_elbow_acceptance.py -q -p no:cacheprovider
```

Expected: 合成包用例通过且未 skip。若 Cubism Core 崩溃、参数不动或截图缺失，停止后续合并，不通过放宽阈值修复。

- [ ] **Step 3: 真实 36 层样例复核**

复制 `Work/hand-test/out2/layers_1795247787` 到独立验收目录，不覆盖原产物。用最终代码重新执行手臂分段与 manifest 生成；如果直接复用旧 PNG，则先用 `evaluate_elbow` 对现有 `arm_upper_R/arm_lower_R` 做审计，并将结果作为新的 `joints` 传给 builder，不能伪造旧 manifest 的 passed 证据。

导出到 `output/forearm_seam_acceptance_20261203/`，保存 `elbow_seam.json`、`build_meta.json`、bindings 和 `-30/-15/0/15/30` 截图。核对：

- `ForearmRotation_R -> ParamArmRB`；
- 肩肘组合无腕口分离；
- 渲染换算回源像素后满足同一接缝阈值；
- 无关变形器 rest/grids 与基线一致。

若真实样例失败：记录失败角度、指标和截图，不更新 LIMITATIONS 为“已支持”，不合并该方案；回到设计评审决定是否改做平滑肘部 warp。

---

### Task 7: 自然挥手与全量回归

**Files:**
- Modify: `live2d_builder/motion/motion3.py:108-127`
- Modify: `tests/unit/test_motion3.py`

- [ ] **Step 1: 写动作时间测试**

从 `build_action_set({"ParamArmRA": [0, 30], "ParamArmRB": [0, 30], ...})["wave"]` 解析 `ParamArmRA` 与 `ParamArmRB` 曲线，断言：

- 肩部在约 `0.10s` 有反向预备，在约 `0.45s` 到达第一个峰值；
- 肘部首个峰值时间晚于肩部约 `0.12s`；
- 后续三个肘部摆幅递减；
- 最后一个关键帧所有参数回到归一化 `0.5`；
- 只提供 `ParamArmRA`、不提供 `ParamArmRB` 时仍生成 wave，且曲线中没有 `ParamArmRB`。

- [ ] **Step 2: 更新 wave 关键帧**

保留 `"requires": ["ParamArmRA"]`，时长改为约 4.2s。肩轨使用：

`_ACTION_SPECS` 的时间键是 **0..1 的时长占比**，不是秒。时长为 4.2s 时，肩轨使用：

```python
"ParamArmRA": [
    (0.000, 0.50), (0.024, 0.42), (0.107, 0.95), (0.126, 0.89),
    (0.162, 0.94), (0.607, 0.90), (0.845, 0.50), (1.000, 0.50),
]
```

其中 `0.024≈0.10s`、`0.107≈0.45s`、`0.126≈0.53s`、`0.162≈0.68s`、`0.607≈2.55s`、`0.845≈3.55s`。肘轨峰值比 `0.107` 晚约 `0.029`（≈0.12s），三次摆动峰值依次降低，例如归一化值 `0.82/0.72/0.62`，并在肩部回位前先回到 `0.5`。`ParamAngleZ/X` 与 `ParamBodyAngleX` 保留小幅反向配重。不要新增腕部或手指参数。

- [ ] **Step 3: 运行动作与导出回归**

Run:

```powershell
python -m pytest tests/unit/test_motion3.py tests/unit/test_deformer_hierarchy_rotation.py tests/unit/test_moc3_pipeline.py -q -p no:cacheprovider
```

Expected: 全部通过。

- [ ] **Step 4: 全量验证**

Run: `python -m pytest tests/unit -q -p no:cacheprovider`
Expected: 无新增失败；记录 passed/skipped 数量。随后运行 `python -m pytest tests/integration/test_moc3_parts_acceptance.py tests/integration/test_pipeline_moc3_export.py -q -p no:cacheprovider`，未开启 `LIVE2D_TEST_PIXELS` 时允许环境性 skip，但必须在报告中区分 skip 与通过。

检查 `git diff --check` 与 `git status --short`。最终报告按“几何单元测试 / 官方 Core / 真实样例目视 / 全量回归”分别列出证据；不提交、不推送、不发布。

---

## Self-review notes

- spec 的肘点、最小重叠、稳定化复核、manifest 1.2、质量门白名单、旧产物拒绝、动态回退、肩链尺度、三条导出路径、Core 验收、wave 与全量回归均有对应任务。
- 不把 `ParamArmLB/RB` 写入 `requires`，因此没有肘参数的模型仍保留肩臂 wave；`build_keyframed` 继续自动跳过缺失曲线。
- 不把“旧 manifest 无 joints”解释成失败或通过：它是 `unknown`，仅禁止创建新的肘关节，不阻断原有肩臂导出。
- 不在本计划中执行 git commit；提交由用户明确发起。
