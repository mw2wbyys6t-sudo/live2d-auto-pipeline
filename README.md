<div align="center">

<img src="docs/assets/branding/banner.png" alt="Pygmalion Studio Banner" width="100%">

<h1>Pygmalion Studio</h1>

<p><strong>一张人物插画 → 可分层 PSD、可驱动 2.5D 模型、动作与桌宠准备包的 AI 辅助 Live2D 生产管线</strong></p>

<p>
  <img src="https://img.shields.io/badge/version-0.12.4-blue" alt="version">
  <a href="https://github.com/mw2wbyys6t-sudo/live2d-auto-pipeline/actions/workflows/ci.yml"><img src="https://github.com/mw2wbyys6t-sudo/live2d-auto-pipeline/actions/workflows/ci.yml/badge.svg?branch=main" alt="CI"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-AGPL--3.0--only-blue" alt="license"></a>
  <img src="https://img.shields.io/badge/UI-Rust%20egui%200.33-orange" alt="egui">
  <img src="https://img.shields.io/badge/core-Python%203.12%20%2B%20Go%20%2B%20C%2B%2B17%20%2B%20Rust-lightgrey" alt="stack">
</p>

<p><strong>简体中文</strong> · <a href="README.en.md">English</a>（详细英文版） · <a href="CHANGELOG.md">更新日志</a></p>

<p>
  <a href="#1-项目是什么">项目定位</a> ·
  <a href="#2-核心功能与状态">核心功能</a> ·
  <a href="#3-真实成果与实测基线">成果实测</a> ·
  <a href="#4-核心算法与原理">算法原理</a> ·
  <a href="#5-自动化工作流与技术架构">工作流与架构</a> ·
  <a href="#6-使用指南">使用指南</a> ·
  <a href="#7-限制路线图与开源建设">限制与开源建设</a>
</p>

</div>

---

## 1. 项目是什么

Pygmalion Studio 解决的是一个很具体的痛点：**一张静态立绘要变成能动、能面捕、能上直播的 Live2D 模型，传统流程需要画师在 Photoshop 里拆几十到上百个部件并手工补全被遮挡区域，再由建模师在 Cubism Editor 里逐层布网格、摆变形器、调物理——熟练工也要花上数天到数周。**

本项目把这条链路做成 **AI 视觉模型 + 确定性几何算法 + 原生桌面工作台** 的一体化工具（版本 `0.12.4`）：自动识别五官、头发与身体部件，做语义分层与遮挡补全，生成三角形网格与变形器树，产出可预览、可面捕、可跳动作的 2.5D 模型，并导出 PSD 与桌宠准备包。

| 维度 | 传统 PS + Cubism 手工 | Pygmalion Studio |
|---|---|---|
| 起点与周期 | 拆图、补图、布网、绑骨全靠人工，周期长 | 单张立绘约 **10–14 秒**完成分层/建模/绑定初稿（本机实测，见 §3） |
| 核心工具形态 | 依赖商业闭源软件与大量手工经验 | **100% 纯原生桌面应用**（Rust `egui 0.33`，无 WebView/Tauri）+ Python/Go/C++ 算法内核 |
| 可编辑性 | 流程成熟但不可编程批处理 | 全流程开放脚本、JSON 数据契约与原生 GUI 双向协同 |
| 定位 | 专业商业成品精修 | **快速原型、独立开发者、虚拟主播与桌宠创作者的起跑线**，重度精度仍需人工收尾 |

- **适合谁**：想快速让一张立绘动起来做原型、做独立游戏/NPC 立绘、搭建个人虚拟主播或桌面宠物的开发者与创作者；需要批量处理立绘的团队。
- **不适合谁**：追求商业大作级零瑕疵、要求导出 `.cmo3` 直接在 Cubism 商业工程里完美交付、或完全不愿做任何人工微调的专业动画师。

### 三条交付路线与证据分级（请先读这里）

| 路线 | 交付物 | 当前真实状态 |
|---|---|---|
| **A · 原生 2.5D 模型（主路线）** | 自有网格/变形器/XPBD 物理模型、动作与表情参数、原生悬浮桌宠 | **已实现且经真实渲染验证（证据 A）**：本仓库离线渲染器与工作台实时驱动均可直接运行 |
| **B · PSD 分层交付** | 带分组/透明度/命名契约的分层 `.psd` + 原图合成校验 | **已实现（证据 A）**：可在 Photoshop 或 **Cubism Editor** 中导入继续精修；注意 **`.cmo3` 只能由 Cubism Editor 保存**，本工具不直写 `.cmo3` |
| **C · 实验性 `.moc3` 直编** | 由自研容器写入器直接生成的 `.moc3` | **实验功能（证据 C，默认关闭）**：容器结构检查通过，但本机无头环境未能完成官方 Core 播放验证，**不作为商业可用交付承诺** |

本文所有能力按 `AGENTS.md` 标记证据等级：**A**（已实现且对应范围有真实验证）· **B**（已实现，待完整验证）· **C**（部分实现或有已知缺口/实验性）· **D**（未实现，不虚构）。

## 2. 核心功能与状态

工作台共 6 个主标签（`Ctrl+,` 设置、`Ctrl+K` 命令面板）：**`1 创作与分层` · `2 绑定与网格` · `3 动画与曲线` · `4 实时面捕` · `5 桌宠中心` · `6 批量生产`**。

| 能力 | 实现情况（非简单“已支持”标签，写明真实边界） | 证据 |
|---|---|---|
| 素材生成（AI 生图） | 接入 OpenAI 兼容接口、MOSS（Seedream 系列）及本地 ComfyUI / SD WebUI；内置 Live2D 专用构图提示词约束与多候选立绘可分层性自动打分筛选（`--candidates N`） | A |
| 人物识别与部件检测 | ONNX Runtime 跑 `ISNet` 抠像、`YuNet` 人脸检测；可选 `anime-head` 动漫头检测、`face_landmark_478` 关键点、`SCHP` 人体语义解析（UI 强制确认许可证 + SHA-256 后下载）；SAM2 / anime-body 为可选外部权重 | A / B |
| 自动分层 | 规则 + 模型融合分层，输出语义命名图层 PNG 与 `layers.json`（含 `visible` / `opacity` / `z_index` / `completion_*` 元数据），支持 `auto` / `clipper` 边界模式 | A |
| 遮挡补全（Amodal） | 前景遮挡仲裁后对头发背层、颈部、关节等做几何延伸/对称补全；**补全区域只填被遮住的像素，不覆盖原图真实像素**；**`pix2gestalt` 深度补全为占位/历史桩（未接入）** | A（几何补全）/ D（`pix2gestalt`） |
| 自动布点与网格生成 | 离线 8 阶段精构建网格（轮廓采样 + 特征点 + Laplacian 松弛 + 红绿劈分 + 拓扑守卫）+ Rust 工作台实时自适应网格器 `build_adaptive_mesh` | A |
| 变形器与自动绑定 | 自动构建旋转 / 弯曲 / 曲面（FFD 16 控制点）/ 蒙皮变形器树与参数映射；实测样例生成 25 个变形器、51 个参数、11 组 physics3 设置 | A（原生 2.5D） |
| 动作与表情生成 | 内置 **28 个 `.exp3.json` 表情** 与 **9 个 `.motion3.json` 动作**（idle / wave / talk / look / nod 等**参数化预设关键帧模板**，非 AI 学习生成的全新舞蹈动作），支持时间轴曲线编辑与自定义导入 | A（预设驱动） |
| 面部捕捉 | 独立 Rust 进程 `native/face_tracker`：摄像头采集 + MediaPipe 478 关键点 → ARKit BlendShapes + One-Euro 滤波（平滑基准 `12 Hz`），IPC 传给主工作台 | B（代码与单测通过，摄像头实机需本机验收） |
| 语音与口型同步 | 本地 **Kokoro-82M v1.1 FP32 ONNX**（sherpa-onnx，Apache-2.0，零 PyTorch）50 个音色预设（46 中文 + 4 英文/双语）；**OpenVoice V2**（MIT）音色克隆强制要求所有权确认（`consent_confirmed=True` + UI 同意门控）；Edge-TTS 默认关闭联网同意 | A（算法）/ B（Kokoro 权重未随仓库分发，下载后可用） |
| 模型导出 | 分层 `.psd`（含回读校验）、`.model3.json` / `.moc3`（实验 C）/ `.motion3.json` / `.exp3.json` / `physics3.json` / `.vtube.json` 参数配置与 `studio-graph.json` | PSD 为 A；`.moc3` 为 C |
| 官方 Cubism Core 验证 | 通过 `live2d-py==0.8.1` 做独立探针检查（一致性、加载、动作、物理播放）；探针不可用/未通过时 fail-closed 写 `cubism_runtime_ready: false` 与 `cubism_blocker` | B（GL 探针在无头沙箱受环境阻塞） |
| 原生 2.5D 驱动与预览 | Rust 工作台实时软件光栅渲染网格 + 变形器 + XPBD 物理；支持无头 `--audit-25d` 与 `--render-motion` 批量验证并输出 JSON 报告 | A |
| 桌宠部署 | 两条路径：① 工作台 **`5 桌宠中心`** 原生透明置顶悬浮窗（推荐，直接驱动原生 2.5D 模型，支持拖动/置顶）；② 命令行 `core.workflow --deploy-desktop` 生成 `pet_packages/live2d_pet/`（含 `pet_config.json` 与 `pygame` 脚本 `run_pet.py`） | ① A；② C（② 是简化的 pygame 贴图桌宠包，非 Live2D 网格驱动，见 §6.4） |

![Pygmalion Studio 原生工作台实拍](docs/assets/screenshots/workbench.png)

> 截图说明：上图为本仓库原生工作台真实界面实拍（`docs/assets/screenshots/workbench.png`）。角色展示图中，**`atelier-courier`（信使角色）为仓库自绘原创矢量角色**，可自由随仓库分发；早期非原创立绘仅用于算法测试，见 §7.4 版权说明。

## 3. 真实成果与实测基线

以下全部数字来自当前 `main` 代码在本机（Linux x86_64，2 vCPU）的一次完整实测运行，原始产物在审计记录（`docs/audit/EXECUTION_LOG.md`）中留有路径与退出码。

### 3.1 原图 → 分层切片 → PSD 回读合成

![原图、12 个代表部件切片与 PSD 回读合成](docs/assets/readme/atelier_layering_showcase.png)

- **命令**：`studio_segment_52.py --mode auto --boundary-refine clipper --export-psd` 处理自绘角色 `atelier-courier.svg`（1,024×1,536），总耗时 **13.80 s**，产出 **53 层** PSD（3,439,218 B ≈ 3.28 MiB）。
- **可见性与像素回读**：`layers.json` 标记与 `psd-tools 1.29.0` 回读的 `is_visible()` **均为 47 层可见**；将 PSD 各层 `topil(apply_icc=False)` 贴回透明画布后与同名 PNG **53/53 逐字节一致**；PSD 合并图与原图可见区 RGB MAE 为 **0.119**。
- **遮挡与补全**：C++ Clipper2 精修参与 30 个几何部件中的 **28 个**（2 个 2 px / 6 px 极小碎片走 Python/OpenCV 回退，`engine: mixed`），精修本身耗时 `747.39 ms`；部件间重叠像素从 **349 px 降到 0 px**，未认领空隙补回 `891 px`。
- **不隐藏告警**：自动质检 `review_required: true`（肘部 `gap95` 提示、单侧臂/手结构与后单侧发提醒）——工具会主动标出需要人工看一眼的地方，而不是假装完美。

### 3.2 网格布点、自动绑定与原生 2.5D 动作

<table>
  <tr>
    <td width="55%"><img src="docs/assets/readme/atelier_mesh_overlay.png" alt="全模型与局部网格叠加"></td>
    <td width="45%"><img src="docs/assets/readme/atelier_talk_motion.gif" alt="talk 动作原生渲染动图"><br><sub>左图：网格与局部顶点放大；本图：`talk` 动作由 Rust 工作台引擎离线逐帧渲染（48 帧抽样循环）</sub></td>
  </tr>
</table>

- **离线精构建（`studio_build_deploy.py build`）**：输入同一张 PNG，**10.01 s** 完成建模绑定，产出 39 层（33 默认可见 + 6 隐藏背衬）/ **5,259 顶点 / 6,989 三角形**、25 变形器、51 参数、11 组 physics（24 输入 / 12 输出）、28 个 `exp3` 与 9 个 `motion3`（格式校验 `all_valid: true`）。
- **网格质量硬指标**：未覆盖像素 **0**、退化三角形 **0**、非流形边 **0**、UV 越界 **0**、最大长宽比 **12.16**（阈值 12.5）；10 px 位移露底测试 `peel_test` 露底率 **2.26%** 通过，重合成 PSNR 为 **26.56 dB**。
- **绑定自动纠错**：`dynamic_mesh_audit`（40 网格 / 349 形态 / 18 warps / 9 旋转链）扫描出 **5 个 `NeckBand` 变形翻转**，自动修复后 **翻转数 5 → 0**，`native_25d_ready: true`。
- **原生实时网格与物理压测（Rust `--audit-25d`）**：工作台实时网格器对 53 层生成 **4,472 顶点 / 6,984 三角形**（与离线精构建顶点数不同属正常，二者是不同优化器）；九向转头 + 特殊姿态共 **42 帧累计翻转三角形为 0**；512×512 CPU 软件光栅峰值 **6.21 ms/帧**（特殊姿态 6.13–8.39 ms）；9 条 XPBD 链连跑 **3,600 帧**（每 600 帧注入一次 `dt = 5 s` 突变步长）**NaN 节点为 0**。
- **5 个动作序列逐帧审计**：`idle`（240 帧）、`wave`（228 帧）、`talk`（240 帧）、`look`（192 帧）、`nod`（144 帧）经 `--render-motion` 渲染，**翻转三角形、触边帧、越出原图包围盒帧、脱离连通部件数全部为 0**。诚实补充：`wave` 约第 120 帧目视可见肘部局部错位缝隙（见 §7.1），因此不作为精美海报，但保留在审计产物中。

### 3.3 边界精修对照实验（C++ 开启，非降级回退）

![边界融合实验对比](docs/assets/readme/boundary_hybrid_benchmark.png)

基准脚本对 4 类合成用例（内孔毛刺、2–3 px 细丝、遮挡重叠、深凹星形）分别跑纯像素 / OpenCV / **C++ Clipper2** 三种边界后端，全程记录真实 `IoU(GT)` 与 Chamfer/Hausdorff 距离：

| 用例 | 纯像素 Chamfer (px) | OpenCV Chamfer (px) | C++ Clipper2 Chamfer (px) | 单部件边界耗时（pixel / opencv / clipper） |
|---|---|---|---|---|
| 内孔毛刺（`s2027`） | 2.804（Hausdorff 58.60） | 1.097（7.07） | **0.910**（7.00） | 2.54 / 1.94 / 34.08 ms |
| 2–3 px 细丝（`s2028`） | 2.222（70.01） | **0.656**（7.00） | 0.676（7.00） | 3.58 / 2.43 / 45.28 ms |
| 遮挡重叠（`s2029`） | 3.454（89.35） | 1.012（10.37） | **1.003**（10.27） | 6.12 / 4.55 / 61.65 ms |
| 深凹星形（`s2030`） | 2.441（50.61） | 0.982（7.00） | **0.930**（7.00） | 2.84 / 1.85 / 61.07 ms |

- **平均 Chamfer**：`2.730 → 0.937 → 0.880`（Clipper2 比纯像素平均降低 **67.7%**）；Hausdorff 从纯像素 `50.6–89.4 px` 压到 Clipper2 的 **`7.0–10.3 px`**。
- **代价也要说清**：极细丝召回率（thin recall）分别为 `0.860 / 0.865 / 0.853`（Clipper2 略低 0.007–0.012，因整数网格与孔洞裁剪会削掉最细的刺）；Clipper2 单部件边界计算耗时 `34–62 ms`，高于像素法的 `2.5–6.1 ms`，但相对整体 10 秒级建模流程占比很小。全部 15 组结果重叠像素为 **0**、不透明内部 RGB 误差为 **0.0**。
- **无真值不伪造真值**：真实立绘 `nona` 8 部件只做与输入的保持性对比——IoU(in) 为 `0.9867 / 0.9703 / 0.9687`，周长/输入比为 `0.9857 / 0.9965 / 0.9798`（Clipper2 周长净收缩约 **2.02%**，削掉毛刺冗余周长），源 alpha MAE 为 `2.59 / 2.52 / 2.52`。
- **许可隔离验证**：基准运行总耗时 2.42 s，Potrace 与 VTracer 均被跳过（`skipped`）且 `sys.modules` 中加载数为 **0**（二者许可/打包原因不进生产路径，见 §7.4）。

### 3.4 测试与性能可复现基线

| 项目 | 实测结果 | 证据 |
|---|---|---|
| C++17 内核自测 | `test_cpp_core` 输出 `ALL C++17 CORE TESTS PASSED (ABI v2, Release CHECK active)`，exit 0 | A |
| Python 非 GPU 单测（与 CI 一致的 15 目标清单） | **367 passed, 3 skipped, 12 subtests passed（18.12 s）**，exit 0（skip：Kokoro 权重未下载 2 项、Linux 非 Windows DPAPI 1 项） | A |
| Go 全量测试（`api/` 下 `go test ./...`） | 全部包 `ok`，exit 0（含打开 `LIVE2D_TEST_PYTHON` 的真实 Python 桥保险库与 MOSS 探针用例） | A |
| 红线与授权门禁（`scripts/check_native_redlines.py`） | exit 0（扫描 57 个 Rust + 60 个 Go 文件，5/5 默认 `false` 授权门控在位） | A |
| C++ 加速边界（诚实对比） | 内部松弛（5,320v / 10,610t / 60 轮）：C++ **40.2 ms** vs Python **78.3 ms**（约 1.95×，顶点坐标完全一致）；Delaunay 20,000 随机点：C++ **0.702 s** vs SciPy Qhull **0.056 s**（**自研 C++ Delaunay 当前比 Qhull 慢**，选它是为了自包含无 GPL/Qhull 外部依赖边界与 CCW 确定性，不虚报全面加速） | A |
| GitHub Actions 线上状态 | 非 tag 推送主分支 CI run `53328796782`：`Go API Build & Test`、`Python Checks (3.11/3.12)`、`Native Studio (Rust) Checks & Tests`、`Package Desktop Pet` **全部 success**；Windows 安装包与 Release 仅在打 `v*` tag 时构建 | A（远端回读） |

<details>
<summary>点击展开：复现上述测试与建模的命令</summary>

```bash
# 1. C++17 内核（与 CI 相同）
cmake -S core/cpp_core -B core/cpp_core/build -DCMAKE_BUILD_TYPE=Release
cmake --build core/cpp_core/build --parallel 2
./core/cpp_core/build/test_cpp_core

# 2. CI 原样非 GPU Python 测试清单（逐字来自 .github/workflows/ci.yml）
python -B -m pytest -q \
  live2d_builder/ \
  core/psd/test_edited_psd.py \
  core/custom_model/test_custom_model_contract.py \
  core/segment_engine/test_segment_custom.py \
  core/segment_engine/test_api_segment_gate.py \
  core/cpp_core/test_cpp_core.py \
  llm_bridge/tts/test_voice_clone_and_tts.py \
  tests/unit/test_system_voice_delivery.py \
  tests/unit/test_studio_moss.py \
  tests/unit/test_moss_custom_key.py \
  tests/unit/test_hybrid_vector.py \
  tests/unit/test_signing_contract.py \
  scripts/test_native_delivery.py \
  scripts/test_release_policy.py \
  scripts/test_build_desktop_bundle_prune.py

# 3. Go 全量测试（真实 Python 探针路径需解释器具备 Pillow/numpy/requests/cryptography）
(cd api && GOTOOLCHAIN=auto LIVE2D_TEST_PYTHON=$(command -v python3) go test ./...)

# 4. 原生红线门禁
python3 scripts/check_native_redlines.py
```

一键分层与建模的真实命令见 [§6.2](#62-源码环境与快速上手)。

</details>

### 3.5 实验 `.moc3`、官方 Core 与历史宿主画面的边界

- **fail-closed 而非嘴硬**：`studio_build_deploy.py build` 产出的实验 `.moc3`（本次实测 **366,720 B**）在构建时因环境**未安装 `live2d-py`**，`build_deploy_report.json` 如实返回 `cubism_runtime_ready: false` 与 `cubism_blocker`（指明未安装探针依赖），`native_25d_ready` 则为 `true`。
- **补装钉死版本 `live2d-py==0.8.1` 后**（SDK 5-r.5，Core `06.00.0001`；注意 `live2d-py 1.x` 没有 `live2d.v3` 模块，会报导入错误）：`verify_moc3_consistency` 一致性检查返回 **`ok: true`（exit 0）**；但加载、动作、物理三个 GL 窗口探针（`verify_moc3_load` / `verify_motion_playback` / `verify_physics_playback`）在本无头沙箱分别因 `windows not available`、`Could not load EGL library`、`OpenGL support... dummy` 失败退出（exit 1）。**结论：官方宿主里的真实运动渲染在本机属于“环境阻塞、待验证”，未通过即不标 A。**
- **早期第三方宿主截图说明**：仓库中 `docs/assets/screenshots/cubism-5.3.png` 与 `vtube-studio.png` 是早期 Q 版角色导入 Cubism / VTube Studio 的历史存档，画面存在部件接缝与眼眶贴合瑕疵（默认折叠保存于历史资产，不在首页冒充当前成果）。`pix2gestalt` 深度补全与 banana3 同素材对照（D 级）同样如实记为未完成。

## 4. 核心算法与原理

本项目真正的工程壁垒不在“调用了哪个大模型”，而在于：**把概率性视觉分割的输出，转化为满足拓扑、覆盖与形变约束的确定性几何资产**。核心原则是分割与补全做“粗提案”，几何内核与物理/形变守卫做“终审裁判”；凡校验不过宁可回退或标记人工复核，也不静默交付坏网格。

```mermaid
flowchart LR
    IN["输入立绘 PNG / SVG"] --> SEG["ONNX 视觉提案<br/>抠像 / 人脸 / 人体解析 / 部件分割"]
    SEG --> OWN["遮挡归属仲裁<br/>RGB 一致性 + 面积守卫"]
    OWN --> COMP["Amodal 几何补全<br/>关节延伸 / 背层生成"]
    COMP --> BND["Clipper2 整数网格边界精修<br/>布尔并交 / 偏移 / 去重叠"]
    BND --> MESH["8 阶段自适应网格<br/>Laplacian 松弛 + 红绿劈分"]
    MESH --> RIG["变形器树 + 蒙皮权重绑定<br/>4 权重表 + 2.5D 头部枢轴"]
    RIG --> ANIM["参数混合 + 唇形同步 + XPBD<br/>原生 2.5D 预览 / 动作渲染"]
    ANIM --> OUT["分层 PSD / 模型与动作导出<br/>原生悬浮桌宠 / 桌宠准备包"]
```

### 4.1 图层契约、去白边与互斥覆盖

每个部件 $i$ 由 RGBA 纹理与掩码共同定义，且任意像素上至多属于一个可见层（**互斥覆盖约束**），从根上避免半透明叠色与 z-fighting：

$$L\_{i}(x,y) = (C\_{i}(x,y), M\_{i}(x,y)), \qquad \sum\_{k} M\_{k}^{\mathrm{vis}}(x,y) \le 1$$

插画常有白底羽化边，直接贴透明通道会在转头时露出一圈白边。系统在半透明边缘（`8 < α < 245`）按 alpha 反解前景色（令 $a = \alpha / 255$），并从分母设下限 `0.22` 抑制低 alpha 区域的噪点放大：

$$\hat{C}\_{\mathrm{fg}}(x,y) = \operatorname{clamp}\left(\frac{C\_{\mathrm{obs}}(x,y) - (1-a)C\_{\mathrm{bg}}(x,y)}{\max(a, 0.22)}, 0, 255\right)$$

- **遮挡仲裁**：对候选重叠区，不直接取“后画的盖住先画的”，而是比较像素颜色与上下层预测的 RGB 一致性（支持分层模型 `core/segment_engine/` 中的 `hybrid_vector` 融合逻辑），被判定属于前景的像素从下层掩码中扣除。
- **Amodal 几何补全**：只为被遮挡或镜像对称的位置生成补全层（如 `hair_back` 后发背衬、`neck` 颈部、`mouth_cavity` 口腔底色），并将补全层置于前景层之后；形变位移时露出的仍是同角色的补全像素，而非透明洞。未被任何层认领的空隙像素由最近邻背景/邻层填充回收（§3.1 实测回收 `891 px`）。

### 4.2 自研融合边界内核：整数网格 Clipper2（C-ABI v2）

这是本项目投入最深的自研几何组件之一（`core/cpp_core/`，C++17 动态库 `libpygmalion_core.so`，共 **16 个 C ABI 导出函数**，内置 **Clipper2 1.5.4**（BSL-1.0 许可））：

| 函数组（共 16 个导出） | 作用 |
|---|---|
| 网格与形变（9 个）：`pg_relax_interior`、`pg_audit_meshes`、`pg_poisson_sample`、`pg_fuse_params`、`pg_delaunay_triangulate` 等 | 内部顶点松弛、折叠/长宽比审计、泊松盘采样、参数融合、自包含 Delaunay |
| 矢量与边界（7 个）：`pg_vector_union`、`pg_vector_difference`、`pg_vector_intersection`、`pg_vector_offset`、`pg_vector_simplify`、`pg_vector_fit_beziers` 等 | 基于 Clipper2 整数坐标布尔运算、正负偏移、Douglas-Peucker 简化与 Schneider Bézier 拟合 |

为什么强调**整数网格**：浮点多边形连续布尔运算在自相交或极细毛刺处极易产生非流形碎片，而 Clipper2 把坐标映射到整数网格做精确布尔与偏移，再从代数几何上保证结果拓扑闭合。

**三层边界融合裁决**（`core/segment_engine/hybrid_vector.py`）：像素掩码提供拓扑与覆盖真值底线，OpenCV 提供亚像素连通域清理，Clipper2 负责光顺毛刺与去除重叠。最终仅当矢量边界满足 **① 与原掩码 IoU 不低于守卫阈值 ② 面积收缩/膨胀不超过上限 ③ 重采样后点数与闭合性合法** 才采纳 C++ 结果；任一项失败或部件过小时自动回退 `python_opencv_fallback`——这正是 §3.1 中 30 个部件里有 2 个极小碎片走回退的原因。重叠区域仲裁保证输出两两互斥（§3.3 实测最终重叠恒为 0）。

### 4.3 八阶段网格生成与受守卫的松弛

离线精构建 `MeshGenerator`（`live2d_builder/`）把每个二维部件变成可变形三角网格，流程为 8 个紧凑阶段：

1. **轮廓与内点采样**：按曲率自适应加密轮廓顶点（`pg_poisson_sample` / 内部特征采样），结合五官/关节锚点注入关键点；
2. **连通性/三角剖分**：Delaunay 初始化三角网并剔除外包络外三角形；
3. **边界面片策略**：小面积部件（面积 $\le 400\text{ px}$）直接铺 **5×3 弧片面片**（15 顶点 / 16 三角形），以极低开销获得平滑弧面；
4. **半权重 Laplacian 松弛**（最多 100 轮，核心循环用 `pg_relax_interior` C++ 加速）。第 $k$ 轮内部顶点更新为：

$$p\_{i}^{(k+1)} = p\_{i}^{(k)} + w \left( \frac{1}{\lvert \mathcal{N}(i) \rvert} \sum\_{j \in \mathcal{N}(i)} p\_{j}^{(k)} - p\_{i}^{(k)} \right), \quad w = 0.5$$

松弛不是无条件平均！每次更新必须通过**双重守卫**才整批接受：① 新坐标仍在 `inside_mask`（允许 `FILTER_PAD_PX` 外扩容差）内；② 关联所有三角形的**有向面积符号不变且绝对值大于 $\varepsilon$**（不翻转、不塌缩），边界顶点全程钉死。

5. **红绿同步劈分（Red-Green Refinement）**：对长宽比超限且边长足够大的三角形做不破坏共形拓扑的劈分（不产生 T 形缝悬挂节点）。长宽比定义如下（记 $L\_{\max}$ 为最长边，字母 $A$ 为面积，等边三角形 $\mathrm{AR}=1$）：

$$\mathrm{AR} = \frac{L\_{\max}^{2}}{4\sqrt{3}A}$$

6. **退化剔除与微面片回填**：以归一化最小高 $h = 2A / L\_{\max} < 0.5\text{ px}$ 识别针状三角形并替换；
7. **四轮完全覆盖修正（`complete_coverage`）**：确保掩码内部像素无洞；
8. **解剖权重与 `topology_report`**：输出每网格质量报告（顶点/三角形数、未覆盖像素、非流形边、最大长宽比、UV 越界等）。

Rust 实时路径 `build_adaptive_mesh` 则面向毫秒级交互：筛活跃格元 → 用只出现一次的边识别边界 → 按 `1.5 px` 外边距并带面积不少于原面积 `55%` 的守卫吸附轮廓 → 2 轮权重 `0.35` 松弛，所以它与离线精构建的顶点规模（4,472 vs 5,259）各自服务于不同目标。

### 4.4 变形器树与自研 2.5D 头部投影

绑定不靠“一张 PNG 硬扭”，而是构建四层级变形器树（JSON 结构互通于 Python 导出器与 Rust `param_mixer.rs`）：

| 变形器类型 | 数学/几何机制 | 典型绑定对象 |
|---|---|---|
| 旋转变形器（Rotation） | 绕固定枢轴 $p\_{0}$ 旋转角度 $\theta$，子节点继承父级变换矩阵 | 头部整体、手臂、眼球整体方向 |
| 弯曲变形器（Bend） | 沿骨架线段分段插值弯曲量，两端顶点钉住根部 | 后发、侧发、衣摆、袖口 |
| 曲面变形器（Warp / FFD） | $4 \times 4 = 16$ 控制点自由变形（FFD），网格顶点按参数坐标做 Bernstein 基函数加权 | 脸颊、嘴部、躯干呼吸、裙摆 |
| 蒙皮权重插值 | 多个父变形器按权重混合局部顶点偏移，权重非负且按总权重归一 | 跨部件过渡区（颈-肩、肘部） |

**自研 2.5D 头部透视近似**（工作台 `2.5D` 预览的核心）：不用昂贵的全 3D 重建模，而是对脸/发/五官部件施加带透视的二维投影变换。设头枢轴 $c = (c\_{x}, c\_{y})$，相对位移 $(dx, dy) = v - c$，偏航 $\theta\_{x}$、俯仰 $\theta\_{y}$，视深常数 $D$，侧向收窄系数 $S\_{x}, S\_{y}$：

$$z = -(dx \sin\theta\_{x} - dy \sin\theta\_{y}), \qquad p = 1 + \frac{z}{D}$$

$$t\_{x} = c\_{x} + dx(0.55 + 0.45\cos\theta\_{x})p + S\_{x}\sin\theta\_{x}, \quad t\_{y} = c\_{y} + dy(0.65 + 0.35\cos\theta\_{y})p - S\_{y}\sin\theta\_{y}$$

$$q = (t\_{x}, t\_{y}), \qquad v' = v + w\left(R\_{z}(\theta\_{z})(q - c) + c - v\right)$$

其中 $w$ 是该顶点受头部影响的总权重（发梢离头枢轴越远权重越小，由部件组归属衰减），矩阵 $R\_{z}(\theta\_{z})$ 叠加侧滚（歪头）二维旋转。转头时远侧眼睛还会额外做透视收窄，模拟侧脸眼眶变窄的观感——这也是为什么九向转头测试中远侧眼睛不会“平移飘出去”（§3.2 的 42 帧翻转三角形为 0 即来源于此与变形器限幅的共同作用）。

### 4.5 参数所有权、元音软着色与唇形时间线

**语音活跃所有权插值**（C++ `pg_fuse_params` 与 Rust `param_mixer.rs` 共用规则）：直播中动作时间轴、摄像头面捕、TTS 语音和呼吸物理会同时写嘴部参数，直接相加会超出参数范围，取 `max` 又会导致“说话停顿时面捕或微笑预设把嘴顶开闭不上”。解法是引入**语音活跃权重** $w \in [0,1]$，在面捕/表情开口值与语音目标张口值之间做所有权插值：

$$\text{open}\_{\mathrm{next}} = \text{open}\_{\mathrm{cur}} + (\text{jaw}\_{\mathrm{tts}} - \text{open}\_{\mathrm{cur}}) \cdot w$$

当 TTS 活跃（权重 $w \to 1$）且音频静音（目标张口趋近 0）时，嘴部被**强制拉向 0 闭合**；不说话时权重 $w \to 0$，控制权平滑交还面捕与表情。

**元音软着色**（`param_mixer.rs` 中公式，非 OpenVoice 声纹处理）：代码注释明确写着 *"soft cues, not phoneme labels"*——5 个元音权重同样按 `slot += (target - slot) * w` 阻尼插值，嘴型参数 `mouth_form` 按下面的软公式更新（记 $m\_{\mathrm{form}}$ 为 `mouth_form` 输出值，着色目标 $c\_{\mathrm{vowel}}$，`i, e, u, o` 为归一化共振峰频带软权重）：

$$c\_{\mathrm{vowel}} = \operatorname{clamp}(0.72 i + 0.5 e - 0.7 u - 0.54 o, -1, 1)$$

$$m\_{\mathrm{form}} \leftarrow m\_{\mathrm{form}} \cdot (1 - 0.34 \cdot w \cdot \text{jaw}) + c\_{\mathrm{vowel}} \cdot w$$

**唇形时间线提取**（`llm_bridge/tts/lip_sync.py` `extract_lip_sync_timeline`）：

- **绝对采样索引切帧**：第 $k$ 帧按 $\lfloor k \cdot f\_{s} / \text{fps} \rfloor$ 直接从原始 PCM 采样数组切窗，不按浮点秒累加，消除每秒数毫秒累积漂移；
- **交流有效值 RMS**：记 $r = \sqrt{\max(\mathbb{E}[x^2] - (\mathbb{E}[x])^2, 0)}$，减掉均值平方以抑制麦克风直流偏移；参考能量取窗序列 **92 分位数 P92**（抗爆音离群值）并设下限；
- **非线性映射与快慢不对称包络**：指数 `0.72` 提升轻声灵敏度并截断到 1；**attack 14 ms、release 32 ms** 模拟下颌张开快、闭合稍缓的生理特征；
- **声学共振峰分带**：把频谱能量映射到 `i / e / u / o` 4 个归一化软频带权重（第 5 个由上述阻尼与补全关系体现），与张口度一起喂给上面的 `mouth_form` 公式，让不同元音不只是“张嘴大小不同”，口型宽度与圆唇形态也不同。

### 4.6 XPBD 物理、面捕滤波与立绘可分层性打分

- **XPBD 约束物理**（`physics_engine.rs`）：头发、衣摆、饰品等运动链采用扩展位置动力学（XPBD），每根链固定子步长积分（默认 `1/240 s` 子步与每帧多轮迭代），距离约束满足：

$$C = \lVert p\_{i+1} - p\_{i} \rVert - L\_{\mathrm{rest}}, \qquad \Delta\lambda = \frac{-C}{w\_{i} + w\_{i+1} + \tilde{\alpha}}$$

其中 $\tilde{\alpha} = \alpha / \Delta t^{2}$ 为柔度项，允许头发表现不同软硬刚度；配合节点最大偏移随链位置递增的包络（限幅系数随 $i/(n-1)$ 增长，代码参数 `max_deflection`），保证发根几乎不动、发尾自由摆动，且在 `dt = 5 s` 极端卡顿注入下不产生 NaN（§3.2 的 3,600 帧实测）。

- **面部捕捉平滑**：`native/face_tracker` 将 MediaPipe 478 个关键点转成 ARKit BlendShapes 后过 One-Euro 滤波（基准截止频率 `12 Hz`，低速去抖、高速降延迟），再映射到工作台参数槽位并受 §4.5 的语音所有权规则约束。
- **生成图可分层性打分（`evaluate_live2d_layerability`）**：AI 生图漂亮不等于好拆。系统在生图提示词里注入“双臂微张与躯干留隙、前中后发层次不遮五官、领口边界清晰、纯色背景”等约束，并对生成结果按 5 项加权打分筛选候选（下式权重为 `w_bg` 背景纯净度、`w_face` 面部完整无遮挡、`w_head` 头部占比、`w_margin` 边距安全，末项为对称性辅助项 `sym`）：

$$S = w\_{\mathrm{bg}} + w\_{\mathrm{face}} + w\_{\mathrm{head}} + w\_{\mathrm{margin}} + 0.14 \cdot \min\left(1, \frac{\mathrm{sym}}{0.78}\right)$$

### 4.7 哪些是自研创新，哪些是成熟组件（边界说清）

- **自研部分**：语义部件命名与 z 序契约 + 互斥覆盖仲裁；Clipper2 之上的三层矢量/像素边界融合与回退裁决；带掩码与防翻转双守卫的松弛网格器与红绿劈分流程；四权重变形器树与上述带枢轴透视收窄的 2.5D 投影公式；语音所有权插值与软元音 `mouth_form` 着色公式；防翻转动态网格审计；以及把 Cubism 验证做成 fail-closed 探针闸门的工程契约。
- **成熟组件/标准模型（不冒充自研）**：Clipper2（BSL-1.0 布尔几何库）、Clipper 之上的 Schneider Bézier 拟合思想、ONNX Runtime、ISNet / YuNet / MediaPipe / SCHP 等视觉模型（各自许可与来源登记见 `docs/audit/THIRD_PARTY_LICENSES.md`）、Kokoro TTS 与 OpenVoice（只负责语音合成与克隆，唇形时间线映射为本项目算法）、Kokoro/sherpa-onnx 推理运行时。
- **明确未实现的“前沿论文级”能力**：不宣称端到端神经 A-modal 补全已落地（`pix2gestalt` 为 D 级占位），不宣称 AI 自动生成了非预设库之外的全新复杂舞蹈动作，不宣称 `.moc3` 已能替代 Cubism Editor 导出商业成品。

## 5. 自动化工作流与技术架构

### 5.1 一张图到可驱动模型的端到端数据流

各阶段通过**落盘文件 + JSON 数据契约**协同，而不是内存黑盒硬耦合——这意味着你可以从任意中间环节接手：只跑分层导出 PSD 给画师，或跳过生图直接导入自己已有的 PSD（Rust `--import-psd`），或只拿模型 JSON 去做原生 2.5D 驱动。

```mermaid
flowchart TB
    SRC["输入：1 张立绘 PNG / SVG<br/>或 AI 生成图 / 已有分层 PSD"]
    SEG["阶段 1：抠像 + 人物/部件识别<br/>语义分层 + Amodal 补全 + 边界精修"]
    LJ["数据契约 A：layers.json + 图层 PNG + PSD<br/>名称 / 可见性 / z_index / 补全标记"]
    SG["阶段 2：绑定图分析 studio-graph.json<br/>landmarks 枢轴 / overlaps 冲突 / review.missing"]
    MESH["阶段 3：网格生成 + 变形器树 + 自动绑定<br/>动态翻转审计 / 露底测试 / 质量门禁"]
    MJ["数据契约 B：模型 JSON / .moc3（实验）<br/>model3.json + motion3 + exp3 + physics3"]
    BR{"部署与宿主闸门<br/>fail-closed"}
    NAT["原生 2.5D 引擎<br/>工作台实时驱动 / 悬浮桌宠"]
    CUB["官方 Cubism 探针<br/>live2d-py==0.8.1 一致性/播放检查"]
    PET["桌宠准备包 pet_packages/live2d_pet<br/>pet_config.json（未全绿前标 preparation_bundle）"]
    OUT["PSD 人工精修路线<br/>Photoshop / Cubism Editor（.cmo3 由 Editor 保存）"]

    SRC --> SEG --> LJ --> SG --> MESH --> MJ --> BR
    MJ --> NAT
    MJ --> OUT
    BR -->|"native_25d_ready == true"| NAT
    BR -->|"live2d-py 可用且探针通过<br/>否则 cubism_runtime_ready=false 并给 blocker"| CUB
    BR --> PET
```

**关键数据契约细节**：

- **`layers.json` 与 PNG**：每行记录 `name`、`file`、`visible`、`opacity`、`z_index` 与 `completion_*` 来源标记；图层数量随分割模式与角色结构动态变化（同一角色本次实跑：分层脚本默认参数 53 层、一体化 `build` 39 层、`--deploy-desktop` 44 层，**层数不同不是丢层，而是不同入口的粒度与隐藏背衬策略不同**）。
- **`studio-graph.json`**：记录推断出的解剖枢轴（如 `face_center`、双眼、嘴、`neck_pivot` 及其来源置信）、部件重叠列表 `overlaps`（实测 58 条，如两个后发层重叠 `8,752 px`）、绑定部件表 `parts` 与 `review.missing`（缺失但建议存在的部件，如单侧手臂时给出 5 项提示）——**自动绑定会显式告诉你哪里缺素材**。
- **进程通信**：Rust 工作台通过回环 HTTP（强制 `127.0.0.1`）+ Bearer Token 调用本地 Go 桥接进程 `live2d-api`（编译参数 `-tags nomsgpack -desktopManaged`），Go 再以**子进程**方式调用内嵌 Python 解释器执行 `core/` 算法脚本，解析其 stdout/落盘 JSON 返回。Python 崩溃不会拖垮 Rust GUI 主进程。

### 5.2 技术栈分层与关键取舍

| 层 | 目录 | 技术与版本 | 为什么这样选 |
|---|---|---|---|
| 桌面工作台 | `native/studio/` | **Rust** + `eframe` / `egui` **`0.33`**（Cargo.lock 锁在 `0.33.3`）、`ort 2.0.0-rc.15` | 直接内存访问网格与纹理像素、CPU 实时软件光栅、无 JS/WebView 序列化损耗；单个原生 exe 分发 |
| 面捕独立进程 | `native/face_tracker/` | Rust + 摄像头与 MediaPipe 关键点推理接口 | 把摄像头驱动与模型 FFI 崩溃风险隔离在子进程里，本地 IPC 只传参数流 |
| 本地计算桥 | `api/` | **Go 1.26** + Gin（`-tags nomsgpack` 裁掉未使用的 msgpack 编解码器） | 静态单文件编译、超时/并发控制好；`-H windowsgui` 使 Windows 后台运行不弹黑框 |
| 视觉算法与绑定导出 | `core/`、`live2d_builder/`、`scripts/`、`llm_bridge/` | **Python 3.12**（CI 测 3.11/3.12；`requirements.txt` 声明安全下限）+ NumPy / SciPy / OpenCV / `psd-tools` / ONNX Runtime | 复用成熟 CV/ONNX 数值生态；**内嵌进 Windows 安装包**，最终用户不需要自己装 Python |
| 几何内核 | `core/cpp_core/` | **C++17 + CMake + Clipper2 1.5.4**，C-ABI v2（16 个导出函数） | C ABI 解耦编译器，Python（ctypes）与工作台都能调；布尔运算与内层循环低延迟 |

- **100% 纯原生桌面，无 Tauri 残留**：`scripts/check_native_redlines.py` 在 CI 阻断本地 Web UI 回流。两点诚实的仓库历史说明：① 工作流文件名 `.github/workflows/tauri-build.yml` 是历史遗留名字，其内容早已是 **纯原生 Rust + Go + Inno Setup** Windows 安装包构建；② Dependabot 曾提 `eframe 0.38` 升级 PR，但实际只合入了祖先提交 `a0d3637`，`Cargo.toml` 当前仍是 `0.33`（0.33 → 0.38 有破坏性 API 变更，列入路线图专项迁移）。
- **许可证载体门禁与第三方隔离**：CI 含 `scripts/fossa_license_carrier_check.py` 复核扫描器对 `numpy`/`scipy`/`pillow` 的已知误报 ID（确保这些误报 ID 不对应运行时携带的 GPL/LGPL 文本载体）。项目对 Potrace（`potracer` 实测为 **GPL-2.0-or-later**）与 VTracer 只做研究隔离，不进生产构建与默认路径；PyMuPDF 等 AGPL 敏感组件亦不进入原生桌面默认分发闭包（详见 `docs/audit/THIRD_PARTY_LICENSES.md` 与 `docs/license-policy.md`）。FOSSA 免费计划历史上曾对部分规则给出 Flagged/Denied 记录，项目如实保留记录而不宣称“FOSSA 零告警”。

### 5.3 安全、隐私与默认关闭的授权门控

所有敏感硬件与网络能力**默认关闭，显式同意才开启**（`native/studio/src/compliance.rs` 的 `ConsentState` 五个开关默认全为 `false`，由单元测试与红线脚本双重锁定）：

1. `camera_local_consent`：摄像头面捕默认关闭；
2. `mic_local_consent`：麦克风采集默认关闭；
3. `voice_cloning_ownership_consent`：声音克隆默认关闭（UI 确认 + Python `consent_confirmed=True` 双门控）；
4. `allow_network_tts`：联网 Edge-TTS 默认关闭，防止文本/语音内容静默出本机；
5. `allow_experimental_moc3`：实验性 `.moc3` 重构建按钮默认隐藏。

此外：API Key 经 `cryptography` Fernet 对称加密写入 `.env.encrypted`（密钥文件路径由 `LIVE2D_VAULT_KEY_FILE` 单独管理），`settings.json` 只存 `base_url`、`model` 等非敏感字段；Go 测试 `TestMossVaultSaveAndFreeProbeEndToEnd` 明确断言 Key 不出现在 `settings.json` 和密文文件中、探针响应不回显 Key；桌面托管模式下 Go 强制只监听 `127.0.0.1` 并校验 `Origin` / `Sec-Fetch-Site` / Bearer Token，公网自定义 MOSS `base_url` 强制 `https://` 并拒绝 `userinfo`；本地 SVG 解析用 `defusedxml` 禁掉 DTD、外部实体与脚本。

## 6. 使用指南

### 6.1 下载与安装（Windows 用户首选）

| 获取方式 | 地址与内容 | 注意与适用人群 |
|---|---|---|
| **方式 1：CI 最新完整安装包（推荐跟进 `main`）** | GitHub `Actions` → `Native Desktop Build` → 最新成功运行 → Artifacts 下载 **`native-studio-installer`**（约 **362 MB** 完整 Inno 安装包，内嵌 Python/Go/模型与运行时） | 文件保留期 **30 天**，下载需登录 GitHub；安装到 `%LOCALAPPDATA%\Programs\Pygmalion Studio`（免管理员），升级不删 `profile/` 数据目录。**认准安装包，不要下成 `native-standalone-exe`（约 9.5 MB 的只是外壳 exe，脱离 bundle 运行时不能单独运行）** |
| **方式 2：GitHub Releases 正式包** | [Releases](https://github.com/mw2wbyys6t-sudo/live2d-auto-pipeline/releases) 当前最新公开版为 **`v0.10.13`**（`Pygmalion-Studio-0.10.13-x64.exe` 与 `SHA256SUMS.txt`） | 版本较旧（早于 `0.12.4` 的签名更新链），适合只求稳定旧版体验的用户；新版能力以 `main` 或方式 1 为准 |
| **方式 3：Windows 源码自行打包** | 本机装有 Rust stable、Go 1.26、Python 3.12、Inno Setup 6，按下方 `<details>` 执行与 CI 一致的命令 | 开发者/二次打包者使用，可自行配置代码签名 |

> **自动更新现在能不能直接用？** 更新链本身已实现（Ed25519 签名验证、强制单文件全量包、原子替换与失败回滚，契约见 `docs/audit/RELEASE_SIGNING_CONTRACT.md`），但**生效有三个硬前提**：① 仓库配置了签名密钥/证书变量（`L2D_SIGN_MODE` 非 `off` 及对应 PFX 或自定义签名命令）；② 构建发布时注入验签公钥；③ 用包含签名更新逻辑的代码打出新 `v*` tag 并在 Release 中上传 `pygmalion-stable.json` 与完整包。当前公开 `v0.10.13` 早于这条链，因此**不能指望从 `v0.10.13` 自动升级到 `main`**；无有效签名时客户端 fail-closed 拒绝安装，不会退化成静默替换。

<details>
<summary>展开：Windows 本机构建纯原生安装包（与 CI 一致的步骤）</summary>

在仓库根目录用 PowerShell 执行（前置需安装 Rust、Go、Python 3.12 与 Inno Setup）：

```powershell
# 1. 红线门禁 + 编译 Go 本地桥与 Rust 面捕、工作台
python scripts/check_native_redlines.py
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Push-Location api
go build -trimpath -tags nomsgpack -ldflags "-s -w -H windowsgui" -o live2d-api.exe .
if ($LASTEXITCODE -ne 0) { Pop-Location; exit $LASTEXITCODE }
Pop-Location
cargo build --release --locked --manifest-path native/face_tracker/Cargo.toml
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
cargo build --release --locked --manifest-path native/studio/Cargo.toml
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

# 2. 组装内嵌 Python/Go 运行时 bundle（桌面运行时依赖见 requirements.desktop.txt）
python scripts/build_desktop_bundle.py --dest "$env:TEMP\l2d" --go-exe api/live2d-api.exe --face-tracker-exe native/face_tracker/target/release/face_tracker.exe
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
if (Test-Path desktop/bundle) { Remove-Item -Recurse -Force desktop/bundle }
Move-Item "$env:TEMP\l2d" desktop/bundle

# 3. Inno Setup 编译安装包（输出在 dist/installer/）
& "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" "/DStudioBundle=$((Resolve-Path 'desktop/bundle').Path)" "/DStudioShell=$((Resolve-Path 'native/studio/target/release/pygmalion-studio.exe').Path)" desktop/studio-preview.iss
exit $LASTEXITCODE
```

</details>

### 6.2 源码环境与快速上手

- **依赖要求**：Python **3.11/3.12**（推荐 3.12；`requirements.txt` 中 Pillow 13 等下限要求 Python ≥ 3.11，且要求 `psd-tools>=1.26.0`）、CMake + C++17 编译器、Rust stable、Go 1.26（`api/` 下可设 `GOTOOLCHAIN=auto` 自动获取）。
- **镜像避坑提示**：部分第三方 PyPI 镜像的 `psd-tools` 或 `resvg-py` 版本滞后，若遇到版本装不上，请用官方源安装：`pip install -i https://pypi.org/simple -r requirements.txt`（`requirements.txt` 本身版本下限声明是正确且经 CI 验证的）。
- **可选 Cubism 探针**：仅在需要跑官方 Core 探针时安装 **`live2d-py==0.8.1`**（注意必须钉 `0.8.x`，`1.x` 无 `live2d.v3`；Python < 3.14 配 `pygame`，≥ 3.14 配 `pygame-ce`），它附带 Live2D 专有 Cubism Core 运行库，**只作本机验证/预览，不进入项目再分发安装包**。

下面这 4 组命令已在 `main` 的干净输出目录下逐字实跑过（全部退出码 0）：

```bash
# 前置：激活已装好 requirements.txt 依赖的 Python 环境，并确保 C++ 内核已编译（见 §3.4）

# ① 单图分层 + C++ 边界精修 + 导出 PSD（--image 换成你的立绘；本例用仓库自绘矢量角色）
python scripts/studio_segment_52.py \
  --image docs/assets/demos/atelier-courier.svg \
  --output ./out/clipper_svg --mode auto --boundary-refine clipper --export-psd

# 用导出的 PSD 合成一张整图 PNG（psd-tools 标准 API），作为下一步建模输入
mkdir -p ./out
python -c "from psd_tools import PSDImage; PSDImage.open('./out/clipper_svg/atelier-courier.psd').composite().save('./out/input.png')"

# ② 一体化模型构建：分层 + 网格 + 变形器绑定 + 动作/表情/物理 + 结构校验
python scripts/studio_build_deploy.py build \
  --input ./out/input.png \
  --out ./out/build_full --name Atelier --check-motion --quiet

# ③ 原生 Rust 工作台无头验证（先 cargo build --release --locked --manifest-path native/studio/Cargo.toml）
# 注意：--import-psd 要求输出父目录已存在，故先 mkdir -p
mkdir -p ./out/native_doc
./native/studio/target/release/pygmalion-studio --import-psd ./out/clipper_svg/atelier-courier.psd ./out/native_doc
LAY=$(find ./out/native_doc -name layers.json | head -n 1)
./native/studio/target/release/pygmalion-studio --audit-25d "$LAY" ./out/audit25d
./native/studio/target/release/pygmalion-studio --render-motion "$LAY" \
  ./out/build_full/model/motions/Atelier_talk_00.motion3.json ./out/motion_talk

# ④ 命令行桌宠包生成（输入用 PNG；约 10–20 秒，纯 CPU 路径已实跑 exit 0）
python -m core.workflow --input ./out/input.png --deploy-desktop --output ./out/pet_workflow
```

**各命令的真实产物位置**：

- **① 产物在 `./out/clipper_svg/`**：`atelier-courier.psd`（文件名跟随输入主名）、`layers.json`、`character_graph.json`、`summary.json` 与各层 PNG（图层 PNG 分散在同目录下，并非单独放进一个 `layers/` 子目录）。
- **② 产物在 `./out/build_full/`**：报告 `build_deploy_report.json`，模型目录 `model/` 内含 `Atelier.moc3`（实验性）、`Atelier.model3.json`、`Atelier.meshes.json`、`Atelier.physics3.json`、`expressions/` 与 `motions/`（动作文件名形如 `Atelier_talk_00.motion3.json`、`Atelier_wave_00.motion3.json`）。
- **③ `--import-psd` 会在 `./out/native_doc/` 下新建一个 `pygmalion-XXXXXX` 随机子目录**存放 `layers.json`（命令 stdout 最后一行也会打印该目录路径），所以上面用 `find` 取出真实 `layers.json` 路径再喂给 `--audit-25d` 和 `--render-motion`；渲染出的 PNG 帧与 `motion_render_report.json` 在 `./out/motion_talk/`。
- **④ 产物在 `./out/pet_workflow/pet_packages/live2d_pet/`**：含 `pet_config.json`、`run_pet.py`（另有 `.bat`/`.sh` 启动器）、`README.txt` 和 `layers/`。它是**简化的 pygame 桌宠**：本地环境装了 `pygame` 即可在该目录运行 `python run_pet.py`（左键点击换表情、拖动移动、右键或 ESC 退出），动画来自 `pet_config.json` 里的整体摇摆、呼吸与眨眼参数。

### 6.3 MOSS 生图配置（免费测试与付费出图区分）

1. **填 Key 进保险库**：在桌面工作台 `设置（Ctrl+,）` 或 MOSS 面板输入 API Key（保存在本地 `.env.encrypted` 加密保险库，不写明文到 `settings.json`；**切勿把 Key 提交进代码仓库或公开聊天**）。
2. **免费探针测试（不扣生图次数）**：MOSS 免费探针仅检查接口连通与鉴权（Go `settings_moss_test.go` 会真实拉起 Python 桥测试；本地 Python 环境需 `Pillow numpy requests cryptography`）。
3. **真实出图测试（消耗额度）**：点击生图会触发额度消耗，工作台会弹出确认提示并区分“免费探针通过”与“真实图像生成成功”；若付费 Key 权限不足或额度耗尽，工具如实报错并支持回退到本地/其它已配置的图像后端或导入已有图片。基础内置轻量模型权重以 `MODEL_HASHES` 做 SHA-256 锁定；可选模型经 UI `/api/models/optional` 强制确认许可与哈希下载；TTS 等额外模型用 `python scripts/download_models.py --model {rembg,isnet,face,clip,tts,tts-piper,voice-clone,all}` 下载到 `assets/models/`（TTS 位于 `assets/models/tts/`，带 Zip Slip 路径穿越防护）。

### 6.4 面捕、语音克隆与两种桌宠形态

- **面捕**：连接摄像头后先在工作台授权相机访问（对应 `camera_local_consent`），独立 `face_tracker` 进程输出 BlendShapes 驱动五官与头部；若环境没有摄像头或权限被拒，工作台给明确状态提示而不伪造数据流。
- **语音与口型**：使用本地 Kokoro 前需先下载 Kokoro ONNX 权重到 `assets/models/tts/`（CI 未下载该权重，因此相关单测显示 `skipped` 属预期）；使用 OpenVoice 克隆他人或自己的声音前必须确认声音所有权，未经同意不得克隆他人声纹。
- **两种桌宠**：
  - **A · 原生悬浮桌宠（推荐，做真正的可动模型桌宠选它）**：工作台「`5 桌宠中心`」把当前加载的模型以透明置顶无边框窗口悬浮在桌面，支持拖拽、置顶与待机动作，直接驱动路线 A 的原生 2.5D 网格、变形器与物理。
  - **B · 命令行 pygame 桌宠包（简化预览性质，证据 C）**：`--deploy-desktop` 输出的 `run_pet.py` 是 **pygame 贴图播放器**，不是 Live2D 网格驱动。本次对合成立绘实测生成的 `pet_config.json` 里 `layer_groups` 只有 `body_static` 一个组合成层（日志同样打印 `Loaded 1 layers, groups: ['body_static']`），动作靠整体摆动与呼吸参数模拟，没有按头发/四肢分层摆动；此外 `core/workflow.py` 的 `derive_deployment_status()` 因模型未通过官方 Cubism Core 播放验收（`moc3.runtime_ready` 不为 true）与 `rig_ready` 未全过，会给出 `deployment_ready: false`、`artifact_type: "preparation_bundle"` 及 `deployment_blockers` 列表。**请把它当作轻量贴图桌宠原型预览，真正的 Live2D 级桌宠请用方式 A。**

### 6.5 常见问题（FAQ）

1. **普通用户需要自己装 Python、Visual Studio 或 Live2D Cubism 吗？**
   用安装包：**不需要装 Python**（安装包内嵌运行时）；不装 Cubism 也能使用全部路线 A 原生功能。只有当你要走路线 B 精修 `.cmo3` 时，才需要自行安装官方 **Live2D Cubism Editor**（商业软件，本项目不含其授权）。
2. **AI 生成一张图就能直接变成完美可动的 Live2D 吗？**
   能直接驱动的是**路线 A 原生 2.5D 模型与桌宠**（10 秒级出可动初稿）；要达到商业直播级精度，仍需检查工作台给出的 `review_required` / `review.missing` 提示（肘部、单侧肢体、后发遮挡等），必要时在「`2 绑定与网格`」或 Cubism Editor 中微调。
3. **为什么同一个角色一会儿 53 层、一会儿 39 层、一会儿 44 层？**
   不是随机丢层。`studio_segment_52.py` 默认分层粒度、一体化 `studio_build_deploy.py build` 的默认可见+隐藏背衬合并策略、`--deploy-desktop` 的预设配置对隐藏部件与细分部件的拆分规则不同。运行时请以各自 `layers.json` 与实际 PSD 图层数为准。
4. **做出来的模型在 Cubism Viewer 或 VTube Studio 里一定能完美播放吗？**
   不能保证，要区分路线：`.psd` 导入 Cubism Editor 是标准工作流；实验 `.moc3` 目前只是 C 级实验产物，本机尚无头环境未通过官方 GL 播放探针验证。仓库里早期 Q 版角色导入 Cubism / VTube Studio 的历史截图确实有接缝与眼眶瑕疵，我们不拿它们冒充当前效果。
5. **导入 PSD 到 Cubism Editor 后，为什么有些地方有接缝或张嘴穿帮？**
   常见三类原因：补全层在极端角度露出的补全像素纹理与前景过渡生硬（本工具露底率 `peel_test` 阈值只约束 10 px 局部位移，不代表 45° 极限转头零露底）、`neck_pivot` 等枢轴自动估计偏离角色解剖点、或原图本身双臂紧贴躯干缺少分离像素。工具会在 `review` 字段提前标出高风险项，建议在 Cubism 中局部调整枢轴与变形器。
6. **为什么我装 `live2d-py` 后提示 `No module named 'live2d.v3'` 或语音测试 skipped？**
   前者是因为 pip 默认装到了 `live2d-py 1.x`，请改 `pip install live2d-py==0.8.1`；后者是因为 Kokoro TTS 权重未随仓库分发，运行 `python scripts/download_models.py --model tts` 下载后再测即可。

## 7. 限制、路线图与开源建设

### 7.1 当前客观限制（不粉饰）

- **精细结构与极限形变仍需人工把关**：极度复杂的卷发丝、多层蕾丝、不对称披风、手持道具或紧贴躯干的配饰容易在自动分层中粘连或漏拆；`wave` 动作实测在约第 120 帧可见肘部局部错位缝隙，说明部分预设动作在非标准臂长比例角色上还需绑定微调。
- **遮挡补全以几何补全为主**：后发背衬、颈部、关节延伸与镜像补全是确定性几何方法，不是扩散模型级语义重绘；大面积未知区域（如被身体挡住整条前臂外侧花纹）补出来的是结构底色而非原画细节。`pix2gestalt` 神经补全尚未接入（D 级）。
- **`.moc3` 直编为实验功能（C）**：容器可写、一致性探针可通过，但默认关闭（`allow_experimental_moc3 = false`），本机未完成官方 Core 运动播放验证，历史宿主导入存在瑕疵案例；商业交付请走 PSD → Cubism Editor（`.cmo3` 由 Editor 保存）。
- **面捕、TTS 与 GL 宿主的实机验收依赖本机环境**：面捕代码与单测通过但需真实摄像头现场验收（B）；Kokoro 需自行下载权重；无头/无 EGL 的 Linux 服务器无法跑官方 GL 窗口探针。
- **物理与碰撞是约束求解而非布料仿真**：XPBD 链与参数物理能保证数值稳定与大部分自然摆动，但没有完整的三维布料-身体碰撞网格检测，极端甩头或叠加多轨道曲线时仍可能穿模。
- **性能与显存边界**：10–14 秒建模基线对应 1,024×1,536 级立绘与 CPU 几何路径；若启用本地 AI 生图（SD1.5 等）或 SAM2 等大模型，需要额外下载数 GB 权重与相应显存/内存（沙箱或轻薄本建议用 MOSS 云端生图 + 本地轻量分层，或调低输入分辨率）。基础 ONNX 视觉模型在纯 CPU 可跑。
- **代码健康度存量项**：Python 架构方向检查 `scripts/lint_architecture.py`（FF-1）目前仍记录 **8 处历史反向依赖**，CI 中明确以 warn-only（`|| true`）运行而不阻断 PR，列入路线图清理而非隐瞒。

### 7.2 路线图（Roadmap）

| 阶段 | 目标 | 当前状态 |
|---|---|---|
| 近期（稳定性） | 肘部/单侧手臂绑定与 `wave` 等大动作局部缝隙治理；枢轴 `neck_pivot` 置信提示与交互修正 | 进行中（已有 `review` 提示与审计基线） |
| 近期（质量闭环） | 在有显示/ EGL 的 Windows 与 Linux 实机上完成实验 `.moc3` 的 Cubism Viewer / 官方 Core 播放验收，达标后才讨论摘掉实验标签 | 计划（需真实宿主与签名环境） |
| 中期（桌面体验） | `eframe` 从 `0.33` 专项迁移到 `0.38`（破坏性 API 适配与回归测试）；Windows 代码签名证书配置后发布接入完整签名链的新 tag 与 `pygmalion-stable.json` | 计划（未打新 tag，未发新 Release） |
| 中期（代码治理） | 清零 FF-1 的 8 处历史反向依赖并移除 CI 中 lint 的 `\|\| true` warn-only 降级；逐步整理历史过渡期文档与当前纯原生架构的表述差异 | 计划（CI 当前为 warn-only baseline） |
| 长期（补全与动作） | 评估许可兼容（非 GPL 传染）的开源遮挡补全模型替换占位接口；扩展更多参数化动作模板与曲线过渡平滑 | 调研中（未承诺商用落地时间） |

**明确不做的**：不伪造或分发 Live2D Inc. 的商业 `.cmo3` 导出器；不把未通过官方 Core 播放验证的 `.moc3` 标为生产就绪；不把 WebView/Tauri 重新引入桌面端。

### 7.3 贡献指南（Contributing）

欢迎提交 Issue、算法基准对比、绑定质量改进或文档修正。为保证改动可审查，请遵守：

1. **先读现有契约与审计**：动手前阅读 [AGENTS.md](AGENTS.md) 与 `docs/audit/` 相关条目；功能完成度请按 **A / B / C / D** 证据分级描述，并在 `docs/audit/EXECUTION_LOG.md` 记录复现命令、环境、退出码与产物路径。
2. **提交前本地跑通门禁**（不要靠删测试或弱化断言过关）：

   ```bash
   # 纯原生与 5 项授权门控红线（必须通过）
   python3 scripts/check_native_redlines.py

   # 核心 Python 测试（本地跑全量 CI 清单见 §3.4 <details>）
   python -B -m pytest -q live2d_builder/ core/psd/test_edited_psd.py core/cpp_core/test_cpp_core.py

   # Go 测试（若打开真实 Python 探针用例，解释器需装 Pillow numpy requests cryptography）
   (cd api && go test ./...)

   # Rust 原生工作台测试（CI 必跑项）
   cargo test --locked --manifest-path native/studio/Cargo.toml
   ```

3. **架构与红线**：
   - 不得引入本地 Web 前端/内嵌 WebView/Tauri 回桌面主进程（`scripts/check_native_redlines.py` 会拦截）；
   - **许可证红线**：新增依赖或模型前核对其代码、权重、数据与运行时四项许可；GPL 强传染组件（如 Potrace）不得混入核心闭源友好分发路径（AGPL 项目本身规则与误报复核见 `docs/license-policy.md` 及 `scripts/fossa_license_carrier_check.py`）；
   - **安全与隐私红线**：绝不提交 `.env.encrypted`、API Key、PFX 证书、Ed25519 私钥或本地签名配置；用户上传的私密立绘与未经明确许可的第三方立绘不要放进仓库展示图；涉及摄像头/麦克风/克隆/联网的新功能必须默认 `false` 并过同意门控；
   - **文档同步**：若改动用户可见行为或核心参数，请同步更新本 `README.md` 与 `README.en.md` 对应描述（若只改其中一份，请在 PR 描述中注明另一份的待同步差异，保持诚实）。
4. **提交规范**：使用语义清晰的中文或英文 Commit Message（如 `fix(mesh): ...` / `docs: ...`），一个 PR 聚焦一件事，附前后对比图或基准数字（有失败/降级如实写明）。

### 7.4 许可证、第三方声明与深入阅读

- **项目许可证**：本项目以 [**AGPL-3.0-only**](LICENSE) 授权（包含第 13 条网络交互条款义务：如果你修改后通过网络向用户提供服务，需向这些网络用户提供对应源代码）。同时维护者保留商业双轨授权背景与策略说明，见 [docs/license-policy.md](docs/license-policy.md) 与 [NOTICE](NOTICE)。
- **第三方组件与运行时声明（摘要）**：

| 组件/模型 | 许可（核对口径） | 在项目中的角色与边界 |
|---|---|---|
| `eframe` / `egui` `0.33.3` | MIT OR Apache-2.0 | 桌面 GUI 框架（纯原生窗口） |
| Clipper2 `1.5.4` | BSL-1.0（Boost Software License） | C++ 内核整数几何布尔与偏移（允许闭源/商业友好链接的宽松许可） |
| OpenCV / NumPy / SciPy / Pillow / `psd-tools` | Apache-2.0 / BSD-3-Clause / MIT 系等宽松许可 | 图像与 PSD 处理；CI 有许可证载体误报复核脚本 |
| Kokoro-82M（v1.1 ONNX）/ sherpa-onnx | Apache-2.0 | 本地语音合成（权重需用户下载，不预置在 git 仓库） |
| OpenVoice V2 | MIT | 声音克隆（MIT 代码许可；克隆真人声音仍须取得当事人授权） |
| `live2d-py` `0.8.1` 包装层 vs **Cubism Core** | 包装层 MIT；**Live2D Cubism Core 为 Live2D Inc. 专有许可（Proprietary）** | 探针包装与专有 Core 必须区分：`live2d-py` 开源不代表 Cubism Core 开源或可任意再分发；原生桌面安装包**不捆绑** Cubism Core |
| MediaPipe / ISNet / YuNet / SCHP 等模型与代码 | 各模型代码与权重许可不一（UI 强制展示并确认 `accepted_license` + SHA-256） | 模型文件存在不等于许可已授予所有用途；商业使用请查阅对应模型页许可与 `docs/audit/THIRD_PARTY_LICENSES.md` |
| Potrace（`potracer`）/ VTracer | `potracer` 实测 **GPL-2.0-or-later** | 仅作研究隔离与对照，**不进生产路径、默认构建不加载** |

- **Live2D 商标与版权说明**：Live2D、Cubism 是 Live2D Inc. 的商标。本项目是独立的第三方工具，与 Live2D Inc. 无隶属或官方背书关系；使用官方 Cubism Editor / SDK / Core 时请遵守 Live2D 官方许可协议。
- **示例素材版权**：`docs/assets/demos/atelier-courier.svg`（信使角色）为本仓库自绘原创矢量素材，可随仓库 AGPL 条款自由使用与二次创作；`README` 与文档中少量早期非原创立绘（如 `nona` 测试素材）仅用于算法对比与技术测试展示，**不代表授予你用于商业角色的权利**，请在你自己的项目中使用自己拥有版权或已获授权的立绘。

**深入阅读**：

- 算法专题长文：[智能分层](docs/algorithms/intelligent-layering.md) · [网格生成](docs/algorithms/mesh-generation.md) · [绑定与 2.5D](docs/algorithms/rigging-and-25d.md)
- 实验与审计记录：[混合边界实验报告](docs/audit/HYBRID_LAYERING_EXPERIMENT.md) · [第三方许可清单](docs/audit/THIRD_PARTY_LICENSES.md) · [执行日志](docs/audit/EXECUTION_LOG.md) · [签名更新契约](docs/audit/RELEASE_SIGNING_CONTRACT.md)
- 英文详细文档：[README.en.md](README.en.md)（保留完整的算法推导、参数细节与扩展说明，供英文读者深入阅读）

<div align="center">
<p><strong>Pygmalion Studio</strong> — 把第一张立绘交给算法，把最后的灵魂留给你。</p>
</div>
