# Live2D 自动分层、紧凑绑定与真人动作工程方法论

> 本文沉淀自 `live2d-auto-pipeline`（Pygmalion Studio）在 `dev/20261219` 分支多轮排障、重构、量化审计与浏览器逐帧回读中的真实工程结论。目标是将"单图自动拆件 → 绑定导出 → 复杂真人动作"从一次性修补转化为可复用、可量化、可回归的标准工程流程。

## 1. 五条核心工程铁律

1. **静止帧逐像素守恒与运动帧零脏线必须分开验收**：静止合成 `MAE = 0.0` 只证明拼得回去，不证明动起来干净。任何拆分改动都必须同时回读极端姿态帧（闭眼、大张口、高举、90°弯肘、大幅倾身踢腿）。
2. **诚实降级与证据分级（A / B / C / D）**：
   - `A`：代码已实现且有对应范围真实产物/运行验证；
   - `B`：已实现待完整/宿主验证；
   - `C`：部分实现或存在已知边界；
   - `D`：尚未实现。
   - 模型权重存在 ≠ 推理可用；确定性填充（如 `laplace_harmonic` / `telea`）≠ 学习式语义重建（如 `pix2gestalt`）；Linux 浏览器预览通过 ≠ Windows Cubism Core / VTube Studio 验收通过。
3. **单一数据源与显式坐标系契约**：
   - 图层与 `bindings.json` 采用图像坐标（左上原点、`y` 向下）；`moc3` 模型坐标采用画布中心原点、`y` 向下（`to_model_xy`）。
   - 绘制顺序必须显式按 `STANDARD_LAYER_ORDER` 排列，禁止由字典序或文件枚举顺序隐式决定。
   - 变形器父链按 parent-first 拓扑规范化；跨组件共享规则（归属、合法 `under` 边、透明度键形）只保留一份实现。
4. **最小紧致覆盖（Tight Deformer）+ 解剖学关节点（Anatomical Pivot）**：局部变形器应紧贴所属部件静止包围盒，旋转枢轴必须落在真实关节（肩、肘、髋、膝、踝），禁止使用被次级层覆盖的质心或含全身旋转弧的膨胀框。
5. **可逆闭环与失败显式传播**：维持 `PNG → PSD → bindings.json → .moc3` 可编辑、可逆向重编译；缺依赖、零纹理、越界键形或核验失败必须显式报错或记入 `blocker` / `degraded`，禁止返回虚假成功。

---

## 2. 阶段一：分层拆件与边缘净化（Layering & Cleanup）

### 2.1 部件保护与豁免契约
- 极小五官层（`eye_pupil_*`、`eye_highlight_*`、`eyelash_*`、`nose`、`mouth`）必须在面积下限（`MIN_LAYER_AREA_RATIO`）、碎点剔除（`_despeckle`）与闭运算（`MASK_CLOSE_RADIUS`）中显式豁免，防止瞳孔被误删成眼白破洞或睫毛粘连。
- 派生层命名（如 `skirt_hem_L/R`、`hair_back_right`）必须同步注册进对应的变形器 `targets` 和 `LAYER_BONE_MAP`，否则会出现"图层存在但动作不动"。

### 2.2 描边归属与悬浮细丝清除
- 常见缺陷：启发式公式 `clothes = non_skin & ~hair & ~features` 会把贴在大腿、手臂外侧的 2px 深色描边误划进 `clothes_bottom` / `clothes_top`，运动时产生随裙子或上衣甩动的悬浮黑/棕丝。
- 标准修法（像素守恒，零丢像素）：
  1. 用形态学开运算（如 `7×7` 椭圆核）区分衣物厚核心 `core` 与细描边 `thin = mask & ~core`；
  2. 将脱离 `core` 邻域（如 `5×5` 膨胀外）且落在肢体 `9×9` 膨胀带内的 `thin` 无损归还对应肢体（`legs` / `hands` / `arms`）；
  3. 对 `clothes_bottom`，核心底缘以下不可能再出现裙体主布料，低于 `core_bottom + 4px` 的细线直接移交 `legs`。
- **验收标准**：`clothes_bottom` 下界不得延伸至小腿/膝盖，目视单层 PNG 无细长悬挂线。

### 2.3 遮挡补全（Amodal Completion）边界去污
- 确定性填充必须只以本层可见像素 `vis & ~occ` 为边界条件；**原图在遮挡区内显示的是前排层颜色，严禁作为已知色**。
- 种子净化（[`_prefer_interior_known`](../core/segment_engine/amodal.py)）：
  1. 对 `known` 向内腐蚀 1–2px（仅在保留足够比例内陆像素时启用），剔除遮挡交界处的抗锯齿白/褐杂边；
  2. 过滤低亮度描边墨线（如 `luma < 95`），避免黑棕轮廓线向内部扩散；
  3. 对自身中位亮度偏低（`< 185`）的彩色/深色部件（如蓝色后发），排除明显高光离群边（`luma > min(240, med + 65)`），防止白衬衫/白底向后发渗出白晕。
- 结构化留痕：每层补全必须记录 `method`（如 `laplace_harmonic` 而非含糊的 `diffusion`）、`method_prior`、`is_learned`、`filled_pixels`、`visible_pixels` 与接缝 `boundary_rgb_mae`。

### 2.4 静止隐藏表情层与合规口眼合成
- **静止可见 vs 静止隐藏分层**：`cheek`、`tear_left/right` 以及由闭合微笑线合成的 `mouth_cavity` 必须标记 `rest_opacity=0.0`，通过不透明度键形在参数驱动时淡入，不得破坏静止帧与原画的一致性。
- **闭眼睑合成规范**：
  - 不可从脸层直接拷贝眼区像素（去五官抹补常留下浅蓝/灰残影且 `alpha=255`）。
  - 正确做法：采样眼睛下方脸颊真实肤色铺底 + 顶部轻微眼窝阴影 + **单一**闭合微笑睫毛弧线（不再叠加顶部旧上睫毛，避免与收拢后的眼球形成双线空心椭圆）。
  - 配合 `_eye_deform` 将压缩锚点对齐到闭眼睫毛弧高度（如 `0.62` 眼高），使上眼皮自然落合至单弧线上。
- **张嘴口内层规范**：
  - 原画已张口：腐蚀 1–2px 提取内侧区域并向暖色偏移，`rest_opacity=1.0`。
  - 原画为闭合微笑线（细线腐蚀面积不足）：**禁止**将 2–4px 墨线纵向拉伸 `2.5×` 成灰条。应合成 D 形/杏仁形标准口内层（暖酒红内壁 + 上排象牙白牙齿弧带 + 下缘珊瑚粉舌头与轻高光 + 柔和唇边），锚定在嘴线中下部（如 `(my0 + my1) / 2`）使闭合嘴线自然充当上唇沿；同时将 `MOUTH_OPEN_STRETCH` 压低至 `~0.25`，由 `mouth_cavity` 承担开口视觉内容。

---

## 3. 阶段二：绘制秩序、紧凑变形器与键形契约（Deformers & Keyforms）

### 3.1 显式 DrawOrder 排序
- 在 [`build_rig_spec`](../live2d_builder/exporter/moc3_pipeline.py) 分配 `draw_order` 前，必须按 `LayerComposer.STANDARD_LAYER_ORDER` 显式排序（细分过渡层如 `clothes_top_neck` 紧贴 `clothes_top` 之前），杜绝字母序导致的"后发盖脸、上衣盖手、脖子盖领子"。

### 3.2 紧凑变形器准则（Tight Deformer）
- **根因诊断**：若用 `_all_rect(members)`（包含全部 `keyform_shapes`）构造 warp 静止矩形，腰部枢轴烘焙的 `ParamBodyAngleZ` 弧线会被扫进面部、眼眉、嘴、手臂等局部变形器，造成 **4×–32× 面积虚胖**。
- **标准修法**：[`_tight_rest_rect`](../live2d_builder/exporter/moc3_pipeline.py) 仅取成员及合法子孙的**静止顶点包围盒**并留极小边距（容器变形器 `4%`，局部变形器 `6%`）。
- **参考验收阈值（面积比 = 变形器静止框面积 / 覆盖成员静止并集包围盒面积）**：

| 变形器类型 | 推荐目标区间 | `dev/20261219` 实测（v3 → v4/v5） |
|---|---|---|
| 容器（`HeadRig` / `BodySway`） | `≤ 1.30×` | `14.91× → 1.17×` / `7.82× → 1.17×` |
| 局部表情（`EyeBlink_*` / `BrowMove_*` / `Mouth*`） | `≤ 1.60×` | 眉 `32× → 1.50×`、眼 `9.3× → 1.25×`、嘴 `10.6× → 1.49×` |
| 摆链/肩臂（`ShoulderLift_*` / `Hair*` / `Skirt*`） | `≤ 1.40×` | 肩 `10× → 1.25×`、裙边 `4.36× → 1.25×` |
| 肘部对齐（`ElbowBend_*`） | `≤ 1.80×`（因需均匀网格行精准命中肘点） | `2.69× → 1.73× / 1.60×` |

### 3.3 静止参照框（`grids[0]`）与透明度跨轴不变量
- **隐藏缩放层参照框铁律**：Cubism Core 与 `bindings_export.py` 均取 `grids[0]`（默认值槽位）作为 `(s, t) ∈ [0, 1]²` 归一化参照框。若合成 `mouth_cavity` 在 `open=0` 时直接缩成 `0.08×`（`1.5px`），会破坏参照框并裁掉 90% 网格。正确做法是：
  - `open = 0.0`：`scale_y = 1.0`（满幅静止框），同时 `opacity = 0.0` 隐藏；
  - `open = 0.08`：`scale_y = 0.18`（刚微张露出上牙），`opacity` 在 `0.0→0.12` 区间淡入至 `1.0`；
  - `open = 1.0`：`scale_y = 1.0`（全开腔体/上牙/舌头）。
- **多轴组合必须透传 `opacity`**：任何为既有键形带追加外层轴的函数（如 [`with_body_follow`](../live2d_builder/exporter/moc3_pipeline.py)），在复制 `KeyformShape` 时必须显式传入 `opacity=shape.opacity`，否则默认 `1.0` 会让腮红、眼泪、口内层在身体侧倾时全部闪现。

### 3.4 越界外推与前端渲染一致性
- 官方 Cubism Core 5.0.0 对落在父级 warp 网格之外的子顶点执行**边界格线性外推**。任何自研/预览播放器（`web/lib/live2d-bindings.ts` 或演示 HTML）都必须线性外推 `(u, v)`，**严禁**将 `u, v` 硬夹取到 `[0, 1]`，否则大角度转头/倾身时会出现直线裁切墙。
- Canvas2D 逐三角形仿射贴图渲染时，将裁剪三角形沿重心外扩约 `0.45px` 可消除抗锯齿发丝白缝。

---

## 4. 阶段三：解剖学枢轴与真人级关节运动（Articulation & Motion）

### 4.1 骨骼枢轴优先级（严禁质心覆盖）
按从高到低的唯一优先级确定旋转枢轴：
1. **显式证据**：manifest / 关节点检测器验证通过的关节点（如 `ForearmBack_*` 肘接缝）；
2. **解剖学包围盒推导**（[`Live2DBuilder._anatomical_joint_positions`](../live2d_builder/pipeline.py)）：
   - 肩 `ArmBack_*`：上臂包围盒**靠近躯干中轴线的内侧上缘**（`x_inner ± 25% w`，`y0 + 12% h`）；
   - 肘 `ForearmBack_*`：若短袖遮盖肩头（`clothes_top` 顶缘高于裸露手臂上缘），切缝不得按裸露高度 50% 硬切（会下移至前臂中段形成假关节），而应按 `shoulder_y = ct_top + 0.22 * ct_h` 到腕底的 `0.46` 比例定位真实肘部；水平 `x` 必须取接缝带 alpha 像素中位数，禁止用斜向小臂整框均值。
   - 髋 `Leg_*`：大腿上沿中心（`y0 + 8% h`，含髋垫片时 `12%`）；
   - 膝 `Calf_*`：大腿下沿与小腿上沿的接缝中点（重叠圆球时锚定小腿顶缘，水平 `x` 取接缝带中位数）；
   - 踝 `Foot_*`：小腿下沿中心（缺小腿时取袜/鞋上沿 `10%` 处）。
3. **主层质心兜底**：`BoneHierarchy.get_bone_positions` 必须保护主层骨骼，**禁止** `sock_*`、`stocking_*`、`boot_*`、`shoes_*`、`foot_*`、`cuff_*`、`hand_*`、`palm_*` 等次级层质心覆盖 `Calf_*`/`ForearmBack_*`/`ArmBack_*`/`Leg_*`（本轮实测曾因此把膝枢轴错置到脚踝 `y=1118`）。

### 4.2 真人活动范围与旋转符号契约
以 `1 参数单位 = 1°` 为标准量纲，屏幕坐标 `y` 向下时顺时针为 `+`、逆时针为 `-`：

| 参数 | 范围 | 语义（角色自身 L = 画面右侧，R = 画面左侧） |
|---|---|---|
| `ParamArmRA` / `ParamArmLA` | `[-160, 160]` | R 臂外抬/高举过头为 `+`；L 臂外抬/高举过头为 `-` |
| `ParamArmRB` / `ParamArmLB` | `[-135, 135]` | 水平抬臂（±90°）时向上内弯 90°：R 为 `+90`，L 为 `-90` |
| `ParamLegRA` / `ParamLegLA` | `[-90, 90]` | 髋部抬腿/摆步 |
| `ParamLegRB` / `ParamLegLB` | `[-120, 120]` | 膝部深度屈伸 |
| `ParamBodyAngleX/Y` | `[-15, 15]` | 躯干俯仰与侧移 |
| `ParamBodyAngleZ` | `[-20, 20]` | 躯干侧倾摇摆 |

### 4.3 根级侧倾、关节圆球垫片与刚体前臂旋转
- **严禁将 `ParamBodyAngleZ` 预先烘进四肢网格顶点**：所有肢体旋转变形器必须位于根级 `BodyRotationZ` 之下（`BodyRotationZ → BodySway → ArmRotation_* → ShoulderLift_* → ForearmRotation_*` 与 `BodyRotationZ → LegRotation_* → LegLowerRotation_*`，`TRUNK_MAX_CHAIN_DEPTH = 6`）。否则身体侧倾 `18°` 时，子旋转枢轴仍停在旧静止点，会直接把小腿/前臂从父肢体撕开上百像素。
- **肩/肘/髋/膝/腕/踝圆球重叠垫片（[`synthesize_limb_joint_caps`](../core/segment_engine/composer.py)）**：只写入**靠后（下方）**肢体节原本 `alpha == 0` 的像素（不破坏静止帧），并配合 `STANDARD_LAYER_ORDER`（`arm_upper_* < clothes_top < arm_lower_*`、`thigh_* < skirt_inner/clothes_bottom/skirt_hem_*`），使髋部延伸完整跨越裙边且全部四肢 `empty_rows = 0`。
- **用刚体 `ForearmRotation_L/R` 取代 3 键形 `ElbowBend` warp**：3 键形线性插值 `[-135°, 0°, 135°]` 在 `±90°` 处线性弦长坍缩至约 `0.49×` 并压扁手腕；在具备肘部圆球重叠（`≥6px`）或通过硬缝复核时，优先启用精确三角旋转的 `ForearmRotation_L/R`（缺重叠旧输入自动退回 `ShoulderLift_*`）。备用路径 `_elbow_bend_deform` 仍保留紧窄过渡带（`max(8.0, forearm_span * 0.14)`）与 `_elbow_aligned_rect`。
- **脱离衣体的纯白背景孤岛净化**：HSV 兜底需剔除 `clothes_top` 中与主衣体不相连、面积 `<5%` 且中位 RGB `≥225` 的背景孤岛，防止高举或摇摆时从袖旁甩出白色翼片。

### 4.4 动作编排、缓入缓出与物理隔离
- 凡已由 `physics3.json` 接管的摆链参数（头发、裙摆、肩部弹性等）不重复写入 `motion3` 关键帧，防止双写打架；预览播放器必须使用按角速度驱动的二阶弹簧阻尼物理产生滞后回弹，不得用僵硬的固定正弦波冒充物理。
- **放宽关节行程后必须同步收窄待机与正面动作比例**：`_IDLE_AMPLITUDE_PREFIXES` 必须显式限定四肢（`ArmLA/RA ≈ 0.022`、`ArmLB/RB ≈ 0.015`、`Leg* ≈ 0.008`、`MouthOpenY = 0.0`），严禁回退默认 `0.20` 导致待机甩臂踢腿；正面视角 `walk`/`cheer`/`dance` 的髋/膝角度须收窄至平行自然步幅（`walk` `±6°–8°`、`cheer` `±3°–5°`），避免交叉劈叉与 O 型屈膝。
- **缓入缓出插值**：`_frame_value` 使用三次 `smoothstep`（`u²(3 - 2u)`）采样至 30fps 线性 `Segments`，既消除极值速度突变又严格保持在 `[v0, v1]` 内不越界。
- 所有循环动作（`idle`/`talk`/`walk`/`cheer`/`flex_90`/`dance`）必须严格满足 `track[0] == (0.0, v)` 且 `track[-1] == (1.0, v)`。
- 动作曲线一律基于模型实际可驱动键形区间生成，禁止越界外推。

---

## 5. 阶段四：六层验收闭环与常见故障速查

### 5.1 六层独立回读矩阵

| 层级 | 验收方法 | 本轮关键红线 |
|---|---|---|
| L1 静态图层 PNG | `verify_reconstruction` + 关键部件单层目视 | 静止非隐藏层合成 `MAE = 0.0`；无悬浮棕丝/白晕/蓝眼残影；四肢 `empty_rows = 0` |
| L2 PSD 工程文件 | `psd-tools` 回读尺寸、层数、逐层 RGBA 与 `topil()` 透明度 | `layers` 与清单一致；`top_alpha_zero == True` |
| L3 `bindings.json` 绑定 | 结构体检脚本 | `UNBOUND == []`；变形器面积比 ≤ 1.8×；隐藏层跨轴 opacity 全 `0.0`；四肢网格无 `ParamBodyAngleZ` 烘焙 |
| L4 `.moc3` 重编译 | `bindings_recompile` 逆向编译 | 文件头 `b"MOC3"`、字节数与网格/变形器数一致 |
| L5 浏览器多姿态 | Playwright 暂停 `rAF` 逐姿态截图 + 人工目视 | 0 控制台/页面报错；联系表覆盖静止/闭眼/大张口/高举/90°弯肘/跳舞/极限组合倾身踢腿 |
| L6 宿主运行时 | Windows `live2d-py` / Cubism Core 5.0.0 / VTS | 必须独立复测；缺宿主环境时如实标 `runtime_ready=False` |

### 5.2 历史高频缺陷速查表（排障 Checklist）

| 症状 | 根因 | 标准修法 |
|---|---|---|
| 上衣盖住手臂、后发盖住脸 | 网格按字母序分配 `draw_order` | 显式按 `STANDARD_LAYER_ORDER` 排序 |
| 眨眼出现白洞或瞳孔悬浮 | 瞳孔面积过小被 `_stabilize_masks` 误删 | 加入 `FACE_FEATURE_PARTS` 并挂入 `EyeBlink_*` |
| 眨眼眼皮发蓝或呈双线空心椭圆 | 从脸层拷贝残影像素 / 保留了顶部旧睫毛 | 脸颊纯肤色铺底 + 单闭合弧，对齐 `0.62` 锚点 |
| 张嘴拉出一条灰竖带 | 把 3px 闭口微笑线纵向拉伸 `2.5×` | 合成 D 形口内层（牙+舌），`MOUTH_OPEN_STRETCH=0.25` |
| `MouthCavity` 变形器塌缩成 `1.5px` | `open=0` 网格缩成 `0.08×`，污染 `grids[0]` 参照框 | `open=0` 保持 `1.0×`+`opacity=0`，`0.08..1.0` 展开 |
| 侧倾时腮红/眼泪/口内突然闪现 | `with_body_follow` 漏传 `opacity=shape.opacity` | 复制键形时透传 `opacity` |
| 裙边/下摆运动时甩出黑棕细线 | 启发式衣服掩码吞入肢体 2px 描边 | 形态学开运算剥离并按 `(legs, arms, hands)` 无损归还 |
| 后发/衬衫补全区出现白晕/褐翼 | 边界抗锯齿像素与暗墨线充当扩散种子 | 种子内缩 1–2px + 过滤暗线与极亮离群像素 |
| 变形器框比部位大 10×–32× | `_all_rect` 扫入腰轴旋转弧 | 改为 `_tight_rest_rect`（静止包围盒 + 4%–6% 边距） |
| 屈膝时从脚踝开始弯折 | `sock_*` 质心覆盖了 `Calf_*` | `_anatomical_joint_positions` 推导 + 次级层保护 |
| 跳舞大幅倾头时脸被竖直切掉 | 播放器 `sampleWarpGrid` 把越界 `(u,v)` 夹到 `[0,1]` | 改为边界格线性外推（对齐 Cubism Core 5.0.0） |
| 倾身踢腿时小腿/前臂从关节撕脱分离 | `ParamBodyAngleZ` 烘进四肢网格顶点 + `0px` 硬缝 + `lift_lean` 偏转 | 根级 `BodyRotationZ` 接管侧倾、纯 `lift`、关节圆球垫片、`arm_upper < clothes_top`、`thigh < skirt` |
| 90° 弯肘时前臂缩短压扁、手腕扭曲 | `ElbowBend` 为 3 键形线性插值 `warp`（90° 弦长 `0.49×`） | 配合肘球重叠启用刚体 `ForearmRotation_L/R` |
| 踢腿时裙摆下出现水平透明狭缝 | `hip_cap` 裁剪掩码漏掉 `skirt_hem_L/R` / `waistband` | 将派生裙边并入 `skirt_mask` 并核验 `empty_rows = 0` |
| 高举手臂时袖外甩出白色尖翅 | HSV `clothes_top` 吞入发丝间纯白背景孤岛 | 剔除断开主衣体、面积 `<5%` 且中位 RGB `≥225` 的孤岛 |

---

## 6. 通向"与真人完全一致的复杂动作"的演进路线

要超越单图启发式极限（解决目前白底 `semantic_hsv_fallback` 下短袖未跟随手臂、大微笑上唇轻擦上牙、大幅抬腿未推开裙摆等问题），建议按以下优先级演进：

1. **P1 · 服饰-肢体联动拆分**：将短袖/长袖从 `clothes_top` 拆分为 `sleeve_L/R` 随 `ArmRotation_*` 运动，并在上臂根部补画圆弧肩球（cap），消除 ±145° 高举时的袖口分缝。
2. **P1 · 语义分割与遮挡补全权重接入**：在满足代码/权重/数据许可前提下接入 `models/custom/` 或 `sam2_gd` / `pix2gestalt`，替代纯白底 HSV 启发式以支持复杂背景和多层服饰。
3. **P2 · 唇形与裙摆碰撞联动**：按 `ParamMouthOpenY` 动态衰减 `ParamMouthForm` 下弯幅值防止上唇擦牙；根据 `ParamLegLA/RA` 驱动前/侧裙片跟随外推，避免踢腿穿模。
4. **P2 · 完整宿主与 CI 门禁固化**：在具备 Go 1.26 与 Windows Cubism Core 5.0.0 / `live2d-py` 的环境固化 L2–L6 自动门禁（含 `test_layering_rigging_fixes.py` 与 Go `TestRigEditorRecompileEndToEnd`）。
5. **P3 · 骨架驱动与 FK/IK 扩展**：面向舞蹈/复杂肢体动作，引入 2D/3D 姿态重定向（如骨骼角度 → Live2D 参数映射）与关节软限位/阻尼。
