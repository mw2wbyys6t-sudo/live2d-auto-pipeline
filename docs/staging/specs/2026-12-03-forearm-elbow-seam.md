# 前臂肘关节、接缝闸门与自然挥手

> 归档说明（2026-12-15）：本文中涉及 SAM/SAM2+GroundingDINO、l2d_sam_iter2、pix2gestalt 的方案已按产品决定废弃，分层与遮挡补全改走 KMeans + ISNet/自有颜色与边缘拆分、扩散/Telea 补画；本文保留为当时决策记录。

date: 2026-12-03
status: 已批准（2026-12-03），实施计划见 docs/superpowers/plans/2026-12-03-forearm-elbow-seam.md
milestone: M4（见 docs/ROADMAP.md）
supersedes_note: docs/LIMITATIONS.md 中「前臂仍是死参数」的描述在 main 上仍成立；feat/forearm-elbow 的 40c3cac 是未合入的历史实现，不是已交付能力。

## 目标

让 `ParamArmLB/RB` 在通过接缝验证的模型上真正驱动小臂、袖口和手；挥手具备预备、过冲、错峰和递减摆动。不能以「参数已绑定」代替画面验收，也不能为了接通参数重新制造腕口分离或肘部裂缝。

## 2026-12-04 修订：改用平滑肘部 warp

真实 36 层样例在硬切旋转扫描中全部失败，且重新分层仍为零交集。用户批准停止把 `ForearmRotation_*` 作为交付路径，改为 `ArmRotation_* → ShoulderLift_* → ElbowBend_*`：

- `ElbowBend_*` 直接拥有小臂、袖口和手，使用局部多行 warp 让肘点固定、末端渐进位移；不再创建独立前臂 rotation。
- `ParamArmLB/RB` 驱动同一 warp。七角度硬切 gap 扫描只保留为诊断，不再作为启用 warp 的必要条件；肘点可由 joint 记录或上下臂 alpha 边界确定。
- 无法确定肘点或层归属冲突时回退整条肩臂。静止一致、末端同链、无新增贯通裂缝、肩肘组合与真实样例 Core 渲染仍是硬验收。
- 非均匀父 warp 的 rotation 原点修复只有在现有 rotation 回归通过时才保留；不解决动态父 warp 下“子旋转再经父 warp”的预旋转等价问题。
- 真实样例通过后才扩展 wave；否则只保留原肩臂动作。

以下原文中关于 `ForearmRotation_*` 和“passed 才启用”的条目保留为历史决策与诊断契约，不再作为最终实现要求。

## 范围

in_scope:
- 恢复并修正 40c3cac 的前臂 rotation 结构，不合并 `feat/forearm-elbow` 整条分支。
- 肘部锚点、重叠带、角度扫描、manifest/导出证据传递与失败回退。
- 官方 Cubism Core 定向像素验收与真实 36 层样例复核。
- `wave` 动作的肩肘时间结构和身体配重。

out_of_scope:
- 腕关节、手指、整条手臂的自动网格重拓扑。
- 平滑肘部 warp 作为并行实现；仅当本规格的真实验证失败后另行设计。
- 音频口型、眼球微跳、作品管理和 l2d 检测证据断链。
- 修改参考模型、上传用户素材、提交或发布。

## 决定

### contract: 关节数据

`split_limb_segments` 为每一侧生成一条 `joint` 记录，随 `compose()` 的层信息进入 `LayerEntry`，写入 `layer_manifest.json`，并由 `load_export_inputs()` 带入导出流程。

```json
{
  "source": "arm_R",
  "pivot": [400.5, 319.8],
  "cut_y": 319,
  "contact_width_px": 46,
  "overlap_px": 8,
  "overlap_bbox": [378, 312, 424, 327],
  "status": "passed",
  "angles_tested": [-30, -20, -10, 0, 10, 20, 30],
  "gap95_px": 0.0,
  "gap_max_px": 1.2,
  "crack_px": 0,
  "method": "source_mask_rotation_scan"
}
```

字段约束：
- `pivot` 是源图像坐标，不是模型坐标、归一化坐标或小臂质心。
- `status` 枚举为 `passed` / `rejected` / `unknown`。
- `rejected` 必须有 `reason_code` 与可读原因；未测量的旧产物为 `unknown`，不得按通过处理。
- manifest 顶层增加 `joints`（按源部件 id 索引的完整记录）与 `joint_seam` 摘要；`arm_upper_*` / `arm_lower_*` 层条目只存 `joint_id`，避免同一证据复制多份。`schema_version` 从 1.1 升到 1.2。读取方必须兼容缺字段的 1.1。
- `overlap_bbox` 是上下臂实际交集的包围盒。质量门直接用它核对重叠位置，无需额外保存一张 overlap mask。
- 构建输出另写 `elbow_seam.json`，保存最终采用的肘点、重叠宽度、逐角度读数和回退原因。

### invariant: 肘点

初切位置仍为手臂包围盒高度中点 `c`。肘点取 `c ± 2` 行内接触段像素横坐标的中位数，纵坐标为 `c`。

`contact_width_px` 是 `c ± 2` 行内至少有一个前景像素的不同横坐标数量，不是前景像素总数。接触段无像素、宽度小于 4px 或无法确定横坐标时，不拆手臂，记录 `elbow_pivot_unavailable`。

`BoneHierarchy.get_bone_positions()` 增加显式 `joint_positions` 覆盖。`ForearmBack_L/R` 必须使用该肘点；不得再被 `arm_lower_*` 或 `hand_*` 的质心覆盖。其他骨骼仍走原有「实测质心 → 结构补全 → 比例兜底」路径。

### invariant: 最小重叠与静止守恒

初切后若角度扫描失败，允许给上臂增加向小臂方向延伸的重叠带 `δ`：

- `δ ∈ {0, 2, 4, …, δ_max}`；
- `δ_max = min(0.25 × 小臂高度, 0.75 × 肘部接触宽度)`，向下取偶数；
- 选择能通过全部角度的最小 `δ`；
- 重叠像素只能来自原手臂 RGBA，不得跨部件取色、不得补画。

拆分守恒从「严格不相交」改为：

```text
arm_upper ∪ arm_lower == 原 arm 掩码
arm_upper ∩ arm_lower ⊆ 该侧已声明的 joint_overlap 区域
```

同一重叠区域在两层中的原图像素必须逐值相同。静止合成必须与未拆分的原手臂逐像素一致。除该白名单外，其他部件仍不得重叠。

`layer_quality.check_overlap` 读取 `joint_overlap` 白名单。已声明且位于肘接区的重叠不记为普通部件重叠；无白名单、超出区域或像素不一致的重叠仍按原规则报告。

### test: 几何接缝扫描

对 `θ = -30, -20, -10, 0, 10, 20, 30`，将小臂掩码绕 `P` 做最近邻旋转，上臂不动。接口取小臂最上面 3 行像素；旋转后测量接口像素到上臂掩码的距离及局部裂缝。

通过条件（全部角度必须同时满足）：

```text
gap95_px <= 1.5
gap_max_px <= 3.0
interface_contact == true
crack_px <= max(8, 0.001 × 原手臂面积)
```

`interface_contact` 要求旋转后的小臂最上沿与上臂掩码之间仍存在 8 邻接接触；不要求整条手臂只有一个连通域，因为袖口和装饰碎片本来可能分散。

`crack_px` 是肘接候选区域内、原图被手臂覆盖而旋转组合后变为透明的新增裂缝面积。候选区域限定为以 `P` 为中心、尺寸为 `2 × 接触宽度` 的局部矩形，不得把手臂轮廓外的正常透明背景计入。

阈值均按源图像像素解释。4K、1024px 预览和缩略图之间必须先按各自缩放比换算，不能直接比较屏幕像素。

任一端点失败即该侧不开放肘关节。记录 `max_observed_safe_angle` 仅供诊断，不启用部分角度范围，不通过缩小参数 Max 隐藏问题。

### failure_modes: 回退

出现以下任一情况时，不创建该侧 `ForearmRotation_*`：
- 没有合法肘点；
- 重叠达到上限仍未通过；
- 没有 `joint=passed` 的导出证据；
- 旧 manifest / 导入 PSD / 手工 PNG 无法证明接缝安全；
- 导出时缺少上臂或小臂，或二者无法建立同一侧归属。袖口和手是可选末端层；存在时必须进入同一肘链，不存在不应单独阻断肘关节。

回退结构：
- 上臂、小臂、袖口、手都归 `ShoulderLift_*`，与拆分前一致；
- `ArmRotation_*` 继续转整条肩臂链；
- `ParamArmLB/RB` 不进入 `DrivableParameters`，并在 `rotation_skipped` 记录 `missing_elbow_joint_evidence`、`seam_rejected` 或具体缺件原因；
- 不得留下「参数已声明、画面不动」的假驱动。

目标匹配必须按侧分别计算：肘关节先声明并取走通过闸门的小臂/袖口/手；未通过时这些名字仍可被肩臂 warp 匹配。不能仅靠固定的声明顺序让它们永久被跳过。

### invariant: 肩链和其他部件不回归

恢复 40c3cac 的两条尺度规则：
- `ShoulderLift_*` 的 warp 静止矩形与 `lift/lift_lean` 形变量按子孙并集计算；
- HeadRig、BodySway 等其他 profile 仍按直接成员计算。

`arm_upper_*`、`upper_arm_*`、`arm_*`、`upper_arm_back_*`、`sleeve_*` 均须能命中上臂。`cuff_*`、`hand_*`、`arm_lower_*`、`forearm_*` 均须能命中肘链或其回退父级。

### test: 官方 Cubism Core 验收

新增合成手臂 fixture，覆盖左右侧、锥度手臂、袖口和手；再对现有 36 层 `sam2_gd` 真实样例导出验证。默认 CI 可跳过 OpenGL 像素测试，本机必须显式设置 `LIVE2D_TEST_PIXELS=1` 运行并单独报告。

每个通过闸门的一侧至少采样 `-30 / -15 / 0 / 15 / 30`，并测试肩肘组合。逐部件透明度渲染用于隔离上臂、小臂、袖口和手，整图用于检查实际遮挡。

断言：
1. `ParamArmLB/RB` 改变小臂和手区域，且不是只有参数读回变化。
2. 袖口、手与小臂在同一肘链中运动，相对位置不被肩链撕开。
3. 渲染结果换算回源像素后满足同一 `gap95/gap_max/crack` 阈值。
4. 参数复位误差满足现有 `restore_error <= max(10, changed // 20)`。
5. `ParamArmRA`、`ParamShoulderR` 仍改变画面，肩肘组合无突变。
6. HeadRig、NeckBand、HairBackSwing、MouthOpen、EyeBlink 等无关变形器的静止 rest/grids 不变。
7. 每个采样姿态输出截图；报告区分结构通过、像素通过和人工目视结论。

真实样例若未通过 Core 接缝验收，本规格的 B 方案不合并、不发布，不降低阈值；保留 `elbow_seam.json` 与截图作为改做平滑肘部 warp 的依据。

### contract: 自然挥手

`wave` 继续只使用真实可驱动参数：
- 约 0.10s 反向预备；
- 约 0.45s 肩部抬起，随后 5–8% 过冲；
- 屈肘峰值比肩部峰值晚约 0.12s；
- 三次摆肘幅度递减，末端先停，肩部最后回位；
- 头部/身体给 10–20% 的反向配重，但不抢手臂主体；
- 非循环动作末帧全部回到默认值。

`ParamArmRB` 不可用时省略肘轨，保留原肩臂 wave；不得为缺失参数生成空曲线。动作测试读取生成的 motion3，断言关键帧时间关系、末帧回位和缺参跳过。

### test: 实施顺序

1. 先写失败测试：肘点不是质心、重叠白名单、守恒例外、扫描阈值、旧 manifest 拒绝、回退时小臂回到肩 warp。
2. 恢复 40c3cac 的结构代码，按上述契约补齐动态回退与数据传递。
3. 跑 `tests/unit/test_part_refinement.py`、`test_layer_manifest.py`、`test_layer_quality.py`、`test_deformer_hierarchy_rotation.py`、`test_moc3_deformers.py`、`test_moc3_pipeline.py`。
4. 跑 Core 定向集成测试和真实样例，先确认静止，再确认单轴与组合姿态。
5. 实现 wave 时间结构及动作测试，运行 `test_motion3.py` 和相关导出测试。
6. 最后运行全量 Python 单元测试；Go/前端无改动时不扩大验证范围。

## Working notes

- 40c3cac 已验证参数绑定和无关变形器数值不变，但没有验证肘点是否位于真实肘部，也没有验证极端角度的裂缝。
- 当前 `get_bone_positions()` 会用 `arm_lower` 质心覆盖 `ForearmBack_*`；现有旧产物中的右肘枢轴看起来位于小臂中部，不能直接视为肘关节。
- 现有 `test_arm_is_split_at_the_elbow` 明确断言上下臂不相交；引入重叠后必须改为“只允许声明过的重叠”，不能简单删除守恒测试。
- 现有质量门会把层间重叠记为缺陷；若不接入白名单，接缝修复会让 `quality_ready` 进一步恶化。
- 真实样例路径：`Work/hand-test/out2/layers_1795247787` 与 `output/rigged_1795247787`。引用旧产物只作诊断，不覆盖原目录；新验收输出写入独立临时/验收目录。
