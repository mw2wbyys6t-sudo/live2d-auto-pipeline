<p align="center">
  <img src="docs/assets/branding/banner.png" alt="Pygmalion Studio — From Image to Living Character" width="100%">
</p>

<h1 align="center">Pygmalion Studio</h1>
<h3 align="center">一张立绘进，会动的角色出：开源、纯原生的 Live2D 自动化生产与实时驱动工作台</h3>

<p align="center">
  <img src="https://img.shields.io/badge/version-0.12.4-ff5a8a?style=flat-square" alt="version 0.12.4">
  <a href="https://github.com/mw2wbyys6t-sudo/live2d-auto-pipeline/actions/workflows/ci.yml"><img src="https://github.com/mw2wbyys6t-sudo/live2d-auto-pipeline/actions/workflows/ci.yml/badge.svg?branch=main" alt="CI/CD Pipeline"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-AGPL--3.0--only-42e3d4?style=flat-square" alt="license AGPL-3.0-only"></a>
  <img src="https://img.shields.io/badge/Desktop-Rust%20%2F%20egui%200.33%20Pure--Native-a78bfa?style=flat-square" alt="Rust egui 0.33 Pure-Native">
  <img src="https://img.shields.io/badge/Core-Python%203.12%20%2B%20Go%201.26%20%2B%20C%2B%2B17-38bdf8?style=flat-square" alt="Python 3.12 + Go 1.26 + C++17">
  <img src="https://img.shields.io/badge/Release%20Platform-Windows%2010%20%2F%2011%20x64-0078D4?style=flat-square" alt="Windows 10/11 x64">
</p>

<p align="center">
  <strong>简体中文</strong> · <a href="README.en.md">English</a>
  <br>
  <a href="#1-一屏看懂-pygmalion-studio">项目定位</a> ·
  <a href="#2-核心功能与完成度">核心功能</a> ·
  <a href="#3-成果展示与可复现实验">真实成果</a> ·
  <a href="#4-核心算法与技术原理">算法原理</a> ·
  <a href="#5-自动化工作流与数据流转">自动化工作流</a> ·
  <a href="#6-技术架构与设计取舍">技术架构</a> ·
  <a href="#7-使用指南安装上手导出与桌宠">使用指南</a> ·
  <a href="#8-当前客观限制路线图与开源建设">路线图与贡献</a> ·
  <a href="#9-许可证与第三方声明">许可声明</a>
</p>

---

## 1. 一屏看懂 Pygmalion Studio

**Pygmalion Studio 是什么？**
它是一个开源的 **Live2D 角色自动化生产与本地驱动工作台**：输入一段角色描述、一张 PNG/JPG 立绘或矢量 SVG，自动完成 **图像生成 → 部件识别与语义分层 → 遮挡区域补全 → 矢量边界治理 → 自适应三角网格 → 蒙皮权重与变形器绑定 → 表情/动作/物理配置 → 实时 2.5D 驱动与桌宠部署**，同时导出分层 PSD 供 Live2D Cubism Editor 精修。

**它解决什么问题？**
传统 Live2D 建模需要在 Photoshop 里手工拆分几十个部件、补画被遮挡的皮肤与衣料、导入 Cubism 逐点布网格、摆变形器与调物理，熟练建模师也要花数天到数周；而普通 AI 生图或抠图工具只产出一张平面图或粗前景，**不能直接动**。Pygmalion Studio 把“从平面立绘到可驱动模型”之间最繁琐的结构化工作变成可一键运行、可复核、可继续精修的流水线。

**10 秒对照：它与传统软件和 AI 工具有什么不同？**

| 对比维度 | 传统 PS + Cubism 手工建模 | 普通 AI 生图 / 抠图工具 | **Pygmalion Studio** |
|---|---|---|---|
| 核心产出 | 分层 PSD + `.cmo3` + `.moc3` | 平面立绘 PNG 或单张前景图 | 分层 PSD + 原生 2.5D 模型包（含网格/绑定/物理/动作/表情） |
| 遮挡补全 | 美术手工补画头发后侧、躯干、关节 | 无部件级补全或整图重绘 | 运动感知 Amodal 补全 + 眼睑/口腔合成 + 膨胀与连通守卫 |
| 网格与绑定 | 手工逐点布点、摆 Warp/Rotation | 不支持 | 8 阶段自适应布点、4 类解剖权重规则、自动 Warp+Rotation 变形器树 |
| 立即可用性 | 必须在 Cubism Editor 中手动完成 | 不能作为模型驱动 | **原生 Rust 2.5D 引擎内直接驱动**，支持悬浮桌宠、表情、物理与口型 |
| 官方 Cubism 工作流 | 原生官方链路 | 不支持 | PSD + `layers.json` 导入 Cubism Editor 精修保存 `.cmo3`；另附**默认关闭**的实验性 `.moc3` 容器直编 |
| 运行架构与隐私 | 商业桌面软件 | 多为网页在线服务 | **100% 纯原生桌面（无 WebView / Tauri / 本地网页）**，密钥本地加密，摄像头/麦克风/联网语音默认关闭 |
| 开源与许可 | 闭源商业授权 | 闭源服务 | **AGPL-3.0-only** 开源，自研 C++17 几何内核 + Clipper2（BSL-1.0）可自由审查 |

**适合谁使用？**
- **零基础创作者与主播**：想把自己的角色图快速变成能动、能换表情、能对口型、能放在桌面陪伴的角色，不想先学三个月建模软件。
- **独立游戏 / 虚拟主播开发者**：需要批量生成角色原型、桌宠、NPC 立绘动画，或快速产出可交给建模师精修的初版 PSD 与绑定。
- **图形算法研究者与开源贡献者**：关注遮挡补全、矢量-像素融合拓扑治理、自适应网格与 2.5D 形变投影，希望有可复现基准和清晰 C++ ABI 边界的研究底座。

**它不适合谁？** 追求“完全不人工看一眼就达到一线商业 Live2D 模型精度”的用户会失望。复杂服饰层次、夸张大透视、极限抬手、极细发丝与手肘接缝仍需人工复核或在 Cubism Editor 精修。本项目在 README 和代码里都坚持这一点（见 [当前客观限制](#81-当前客观限制诚实清单)）。

### 三条交付路线与证据分级（请先读这 30 秒）

为避免任何误解，本项目把交付能力分成三条边界清晰的路线：

| 路线 | 交付物 | 成熟度 | 说明 |
|---|---|---|---|
| **A. 分层 PSD 精修路线**（主推官方工作流） | RLE 分层 `.psd` + `layers.json` + `cdi3.json` | **A（已真实验证）** | PSD 逐层与导出 PNG 像素完全一致；导入 Cubism Editor 精修并由 Editor 保存官方 `.cmo3` / 导出模型。**本项目不生成 `.cmo3`。** |
| **B. 原生 2.5D 直驱路线**（免 Cubism 运行时） | 分层模型包 + Rust `LivePreview` 2.5D 引擎 + XPBD 物理 + 悬浮桌宠 | **A（渲染与物理实测通过）** | 纯自研 CPU 软件光栅与参数求解器，在本机直接驱动转头、眨眼、表情、口型与发丝物理，不依赖 Cubism Core。 |
| **C. 实验性 `.moc3` 直编路线** | 自研容器编译器生成的 `.moc3` / `model3.json` | **C（实验性，默认关闭）** | 可生成合法容器并通过官方 Cubism Core 一致性检查，但**不是官方导出器**。UI 中默认隐藏（`allow_experimental_moc3=false`），GL 渲染/播放验收需单独环境验证。 |

> **本文证据分级（遵循仓库 `AGENTS.md`）**：
> **A**＝已实现且有对应范围真实验证；**B**＝已实现待完整验证；**C**＝部分实现或存在已知缺口；**D**＝尚未实现。
> 证据等级针对括号内注明的具体范围，不把“代码存在”写成“官方宿主已签核”。README 中所有标注“本轮实测”的数字均在当前 `main`（版本 `0.12.4`）Linux 2 vCPU 无 GPU 环境实跑获得。

## 2. 核心功能与完成度

下表列出当前 `main` 实际存在的功能模块、调用入口与真实证据状态。**层数、变形器数、网格顶点数均随素材和参数动态变化，不是固定常数。**

| 能力 | 当前实现与代码入口 | 证据 | 前提与诚实边界 |
|---|---|---|---|
| **素材生成（文生立绘 / 图生立绘）** | `core/image_gen/router.py` 多上游路由 + `core/image_gen/portrait_spec.py` Live2D 提示词模板与立绘可分层性打分；默认云端上游 **MOSS**（`moss-image-sft-1.0`），支持 ComfyUI / SD WebUI / Seedream / SenseNova / OpenAI 兼容端点 | **A**（MOSS 配置/密钥/免费探针链路实测通过；云端出图计费取决于用户密钥） | 付费上游需要对应 API Key；`auto_fallback` 失败自动换下一个上游；`LIVE2D_LOCAL_ONLY` 可限制纯本地；`local_placeholder` 仅为离线测试兜底。Pollinations 已彻底移除。 |
| **人物识别与前景门控** | 基础包内置 **ISNet 动漫前景** ONNX（`isnet-anime.onnx`）、**YuNet** 人脸检测、`pose_landmarker.task`、`face_landmarker.task`；`VisualUnderstandingEngine` 输出人体比例、构图类型、五官锚点、遮挡与裁边标志 | **A**（立绘理解、`landmarks` 锚点与 `layer_qa` 已实测） | 本地无权重 52 槽位入口（`SelfSplitSegmenter`）还会用 Canny 边缘壁垒 + 连通域 + 五官补切；非标准 Q 版/兽设/多角色构图准确率会下降。 |
| **自动分层** | 双路径：① 生产 `SemanticSegmenter(model_type="isnet")` + `LayerComposer`；② 本地无权重 52 槽位 `SelfSplitSegmenter`（`scripts/studio_segment_52.py`）；另支持直接吃矢量 SVG（`core/segment_engine/svg_source.py`，按图层名映射语义槽位） | **A**（SVG 分层 53 层、构建管线 39 层均实跑通过） | 输出层数动态（实测 37、39、53 等），不是恒定“52/43”。模式可选 `auto / fast / standard / professional / professional_lined / universal`。 |
| **遮挡补全（Amodal）** | `LayerComposer` 运动感知补全：关节圆端盖 `synthesize_limb_joint_caps`、闭眼眼睑 `_synthesize_eyelid`、口腔 `_synthesize_mouth_cavity`（`rest_opacity=0`）；可选 LaMa / SD1.5 Inpainting 大模型补全 | **A**（规则/经典与眼睑口腔合成已验证；补全隐藏层可见于 PSD 与 `layers.json`） | **LaMa、SD1.5 权重不内置**，需在可选模型中确认许可下载；`pix2gestalt` 学习式补全为占位/历史桩，不作为可用大模型宣传。 |
| **像素 + 矢量融合边界精修** | 自研 C++17 内核（`core/cpp_core`）集成 **Clipper2 1.5.4**：去重与 RDP 多边形简化、安全偏移、布尔并/交/差、遮挡重叠仲裁、`EvenOdd` 内孔三角形过滤、Schneider 三次 Bézier 拟合 | **A**（`cpp_clipper2` 实跑、合成基准与 53 层边界仲裁实测通过） | CLI 参数 `--boundary-refine {pixel,pixel_only,opencv,opencv_approx,clipper,clipper_hybrid}`，**不传默认 `pixel` 保持旧行为**。当前桌面 Go/Rust 设置面板未单独暴露此开关，走 CLI 或 Python API `run_segment_52(..., boundary_refine=...)`。 |
| **自动布点与网格生成** | `live2d_builder/mesh/generator.py` 8 阶段管线：曲率轮廓布点、解剖特征种子、六边形错排晶格、Delaunay 三角化、禁跨连通域过滤、半权重 Laplacian 松弛、4 轮覆盖率补点、长宽比红绿劈分 | **A**（39 网格 5,259 顶点 / 6,989 三角形、0 未覆盖像素实测通过） | 网格密度由部件尺寸与 `max_side` / 图集大小等参数控制；极小碎片走简化面片。 |
| **变形器与自动绑定** | parent-first **Warp + Rotation 变形器树**（RootTravel → BodyRotationZ / BodySway → NeckBand / HeadRig / 发束 Swing / EyeBlink / Brow / Mouth / Shoulder-Arm / Skirt / Leg）；4 类解剖权重规则 + 4 轮邻接平滑 | **A**（构建实测 25 个变形器、51 个参数；动态形变审计 `passed=true`） | 前臂交付路径以局部 warp（`ElbowBend` → `ParamArmLB/RB`）为主；**大幅度抬臂在肘部仍可能出现局部接缝错位**（`wave` 实测可见，属 C 级边界）。变形器数随素材变化（本轮 25，旧样例曾 32）。 |
| **动作与表情生成** | 28 个标准 `.exp3.json` 表情 + 9 个内置 `.motion3.json` 动作（`idle, look, nod, talk, wave, walk, cheer, dance, tracking_lost`），按参数轴关键帧程序合成 | **A**（`motion3_audit` 9/9 有效；Rust 原生渲染 708 帧动作序列 0 翻转三角形） | **不是 AI 学习生成动作**，是预设关键帧曲线模板只驱动该角色有键形/轴响应的参数。可在工作台「3 动画与曲线」继续编辑关键帧。 |
| **物理模拟** | 离线 60fps `.physics3.json`（发摆横纵解耦、裙摆、呼吸等，`PhysicsBuilder` 生成）；运行时 **Rust XPBD** 粒子约束求解器（`physics_engine.rs`）+ C++ 参数融合 | **A**（9 链 × 3,600 帧含 dt 尖峰冲击测试 0 NaN） | 物理链挂载依赖语义部件识别结果；`studio-graph.json` 中明确标注未确认的物理链仅为语义建议。 |
| **面部捕捉（摄像头面捕）** | 独立 Rust 原生进程 `native/face_tracker`（编译为 `face_tracker.exe`）：MediaPipe **468 + 10 虹膜 = 478 关键点 → 52 个 ARKit BlendShape → Live2D 参数**映射，One-Euro 滤波防抖 + 5 点降级方案；工作台「4 实时面捕」 | **B**（映射、滤波、IPC 代码与单测在库，合规门控测试通过；本机未做真人长直播硬件联调） | **摄像头默认关闭**，需显式打开 `camera_local_consent` 授权。面捕精度受光照、摄像头帧率与画风影响。 |
| **语音 TTS 与口型同步** | 离线 **50 个神经音色预设**（7 大类，Kokoro-82M v1.1 FP32 ONNX + `sherpa-onnx` 运行，**零 PyTorch**，回退 Piper）；`llm_bridge/tts/lip_sync.py` 帧精确 RMS + 5 频带元音口型时间线；Rust `param_mixer.rs` 语音嘴部所有权仲裁 | **A**（口型算法公式与单测通过；TTS 链路单测覆盖） / **B**（本机未下载 Kokoro 权重，真声合成效果未本轮试听） | **离线 TTS 权重不随基础安装包内置**，须执行 `python scripts/download_models.py --model tts`（或 `tts-piper`）下载到 `assets/models/tts/`。另支持 VOICEVOX 与联网 Edge-TTS（联网语音默认关闭 `allow_network_tts=false`）。 |
| **音色克隆** | **OpenVoice V2 ONNX**（`tone_encoder.onnx` + `tone_converter.onnx`，ONNX Runtime 本地推理，MIT，零 PyTorch） | **B**（代码与合约测试在库；本机未下载克隆权重实测转换） | 需 `python scripts/download_models.py --model voice-clone` 下载权重；**必须勾选音色权属授权**（UI `voice_cloning_ownership_consent` 默认 false 且 API `consent_confirmed=True` 双重校验），参考音频不上传。请只克隆本人或已获书面授权的音色。 |
| **模型导出** | 分层 RLE `.psd`（Python `psd-tools` 与 Rust `psd.rs` 双实现）、`model3.json`、`physics3.json`、`cdi3.json`、`exp3`、`motion3`、`.vtube.json`（VTube Studio 热键/参数映射文件）、自研 `.moc3`（实验性） | **A**（PSD 53/53 层逐字节核验通过；`model3` / `physics3` / `vtube` / `exp3` / `motion3` 构建生成与校验通过） / **C**（`.moc3` 直编实验性） | **正式 Cubism 工程请在 Cubism Editor 中打开 PSD 后保存 `.cmo3`**。不承诺一键导出即通过官方宿主最终上架验收。 |
| **桌宠部署** | ① 工作台内原生悬浮桌宠窗口（`native/studio/src/floating_pet.rs`，「5 桌宠中心」，自研 2.5D 直驱）；② `core.workflow --deploy-desktop` 预组装包（`pet_packages/live2d_pet/` 下生成 `pet_config.json`、`run_pet.py` / `.bat` / `.sh` 与图层文件） | **A**（原生悬浮窗代码与 CI 打包 job 通过；命令行打包 exit 0 实测） / **C**（外部宿主直接运行的完整验收受 OS 与官方内核限制） | 悬浮窗支持无边框透明、置顶、点击穿透切换、拖拽、重力下落/软着陆、双击跳跃、摸头与气泡对话。外部包在 `rig_ready` 或官方动作播放未通过时会如实输出 `artifact_type: "preparation_bundle"`、`deployment_ready: false` 与 `deployment_blockers`（本轮实测即如此，见 [7.6](#76-桌宠部署两种形态)）。 |

### 原生工作台：六个主标签覆盖完整生命周期

当前桌面端只有一个入口：**Rust eframe/egui 0.33 原生窗口**（`pygmalion-studio.exe`）。没有浏览器页面、没有内嵌 WebView、没有 Tauri 壳。

<p align="center">
  <img src="docs/assets/screenshots/workbench.png" alt="Pygmalion Studio Rust egui 原生工作台实拍" width="100%">
</p>

<p align="center"><sub>Rust egui 原生工作台「1 创作与分层」实拍。截图环境中本地 Go 服务与部分模型未挂载，底部状态栏如实显示「Go :8080 离线 / ORT 缺失」——不摆拍虚假在线状态。</sub></p>

| 界面入口 | 真实职责 | 你能做什么 |
|---|---|---|
| **`1 创作与分层`** | 素材生成与分层编辑 | 输入提示词生成角色（或导入图片/SVG/PSD），查看图层树、显隐与 z 序、触发生成/分层与导出 PSD |
| **`2 绑定与网格`** | 网格、枢轴与变形器 | 调整网格密度、预览三角剖分、检查变形器树与绑定覆盖、微调整体结构 |
| **`3 动画与曲线`** | 关键帧与参数曲线 | 编辑参数关键帧时间轴、加载动作、调曲线插值并预览动作 |
| **`4 实时面捕`** | 摄像头面捕与校准 | 授权摄像头后连接 `face_tracker.exe`，调 One-Euro 滤波参数，映射到实时 2.5D 角色 |
| **`5 桌宠中心`** | 悬浮桌宠与互动 | 开启桌面悬浮角色，配置置顶/穿透/物理互动与陪伴行为 |
| **`6 批量生产`** | 多候选与批处理队列 | 一次生成多个候选立绘并批量跑分层构建流水线 |
| 顶部 **`项目`** / **`设置`**（`Ctrl+,`）/ 命令面板（`Ctrl+K`） | 项目管理与系统设置 | 中英日三语切换、双主题、模型下载与许可确认、密钥保险库、合规授权开关、签名更新检查 |

## 3. 成果展示与可复现实验

本节所有新配图均由当前 `main` 代码在本机实跑生成，并选用**项目自绘原创 SVG 角色「苍穹邮差」**（源文件 [`docs/assets/demos/atelier-courier.svg`](docs/assets/demos/atelier-courier.svg)）与纯程序合成测试几何，避免第三方角色版权风险。仓库另收录一张非本轮生成的展示图 [`nona_live_motion.gif`](docs/assets/demos/nona_live_motion.gif) 一并展示。

### 3.1 分层与 PSD 交付实测（证据 A）

输入项目自带的 `atelier-courier.svg`（512×768 RGBA），运行带 C++ Clipper2 边界治理的 52 槽位分层并导出 PSD：

```bash
PYTHONPATH=. python scripts/studio_segment_52.py \
  --image docs/assets/demos/atelier-courier.svg \
  --output ./out/clipper_svg \
  --mode auto --boundary-refine clipper --export-psd
```

**本轮实测结果（退出码 0，总耗时 13.80 s）：**

| 指标 | 实测值 | 含义 |
|---|---|---|
| 图层数 / 默认可见 | **53 层 / 47 层可见** | 含 `mouth_cavity`、眼睑细分等默认隐藏或按需显隐层（`summary.json` 的 `hidden_part_count` 字段口径为 5，PSD `is_visible()` 与 `layers.json` 的 `visible` 字段一致均为 47 可见） |
| 边界精修引擎 | `cpp_clipper2`（28/30 几何部件走 C++） | 其余 2 个极小碎片（2px 手部残片、6px 手臂残片）走 Python OpenCV 回退，如实记录为 `engine: mixed` |
| 重叠仲裁 | `349 px → 0 px`（100% 解决） | 初始重叠像素全部消解；另填补未被任何部件认领的透明缺口 `891 px` |
| 边界精修耗时 | `747.39 ms` | 含多边形布尔、偏移与拓扑关系计算 |
| **PSD 逐像素核验** | **53/53 层与导出 PNG 完全一致（maxdiff = 0）** | 使用符合 `requirements.txt` 的 `psd-tools 1.29.0`，以 `topil(apply_icc=False)` 按图层 `bbox` 还原比对；图层名称与顺序 53/53 匹配 |
| 合成还原度 | 合并预览与原图可见区 RGB MAE = **0.119** | RGB 始终裁自原图软 alpha，未被矢量色块覆盖 |
| 其他导出文件 | `atelier-courier.psd`（3.28 MB）+ `layers.json` + `hierarchy.json` + `character_graph.json` + `cdi3` / `physics3` / `vtube.json` | 可直接导入 Cubism Editor 作为分层初稿 |

> **诚实提示（不藏警告）**：本次运行 `review_required: true`。日志明确给出提示：本地无权重 `self_split` 启发式在**肘部 `gap95` 间隙复核、单侧臂/手检测、后单侧发分束**上触发了人工复核标志。它能给出可用的部件拆分初稿，但不声称复杂遮挡 100% 免审。

<p align="center">
  <img src="docs/assets/readme/atelier_layering_showcase.png" alt="苍穹邮差自动分层与 PSD 回读实测" width="100%">
</p>

查看 12 个代表部件的完整视觉卡片：[`docs/assets/demos/atelier-courier-layers.png`](docs/assets/demos/atelier-courier-layers.png)。

### 3.2 自动网格布点与质量审计（证据 A）

使用面向模型构建的一体化入口（内部走网格友好的分层与补切管线，与上面纯分层导 PSD 入口层数不同）：

```bash
python scripts/studio_build_deploy.py preflight --help   # 可先做建模前适用性预检
PYTHONPATH=. python scripts/studio_build_deploy.py build \
  --input ./atelier_input.png \
  --out ./out/build_full \
  --name Atelier --check-motion --quiet
```

**本轮实测结果（退出码 0，`build_deploy_report.json` 记录端到端耗时 10.01 s）：**

| 阶段 / 检查项 | 实测值 | 验收标准与结论 |
|---|---|---|
| 分层 / 网格数 | **39 层 / 39 个三角网格** | 33 默认可见 + 6 隐藏层（`hair_back`、`hair_back_right`、`neck`、`neck_shadow`、`mouth_cavity`、`skirt_inner`） |
| 网格规模 | **5,259 顶点 / 6,989 三角形** | 裙摆 `clothes_bottom` 为 885 顶点 / 1,129 三角形；脸部 `face` 为 305 顶点 / 424 三角形 |
| 拓扑与覆盖 | 未覆盖像素 **0**、退化三角形 **0**、非流形边 **0** | `mesh_issues: []` |
| 三角形形状质量 | 最大长宽比 `12.16`（红线阈值 `12.5`），无针状碎片残留 | `peel_test` 位移 10px 后最大露底率 `2.26%`（通过），`layer_qa.contract_passed: true`，`recompose_psnr_db: 26.56 dB` |
| 变形器 / 参数 / 物理 | **25 个变形器、51 个参数、11 组 `physics3` 设置**（24 输入 / 12 输出） | `validation_valid: true`、`native_25d_ready: true` |
| 动态网格翻转审计 | 检查 40 网格 / 349 形态 / 18 warps / 9 旋转链 | **`flipped_before: 5 → flipped_after: 0`**：自动修正了 5 处 `NeckBand` warp 关键形翻转，最终 `degenerate_rest: 0`、`passed: true` |
| 动作与贴图验收 | 9 个 `motion3` 全部通过 `motion3_audit`（`all_valid: true`）；28 个 `exp3` 导出 | 纹理图集 `uv_mask_probe`：越界 UV 数 **0** |

<p align="center">
  <img src="docs/assets/readme/atelier_mesh_overlay.png" alt="苍穹邮差真实三角网格叠加与局部放大" width="100%">
</p>

### 3.3 原生 2.5D 实时驱动与动作实测（证据 A）

不用 Cubism Core、不用 OpenGL 窗口，直接用 Rust 工作台内置的 `LivePreview` 软件光栅引擎对上面导出的 PSD 做无头验收与动作渲染：

```bash
# 构建原生工作台（Linux/macOS 亦可编译 CLI 审计入口）
cargo build --release --locked --manifest-path native/studio/Cargo.toml
BIN=./native/studio/target/release/pygmalion-studio   # Windows 为 pygmalion-studio.exe

# 1) 把导出的 PSD 导入原生 Segmentation 文档（写出 layers.json + 53 张图层 PNG）
"$BIN" --import-psd ./out/clipper_svg/atelier-courier.psd ./out/native_doc

# 2) 2.5D 审计：静息 + 九向转头 + 8 组表情/口型 + 24 帧动态序列 + 3,600 帧 XPBD 压力测试
"$BIN" --audit-25d ./out/native_doc/<导出目录>/layers.json ./out/audit25d

# 3) 用真实导出的 motion3.json 驱动原生 2.5D 引擎渲染逐帧
"$BIN" --render-motion ./out/native_doc/<导出目录>/layers.json \
  ./out/build_full/model/motions/Atelier_talk_00.motion3.json ./out/motion_talk
```

**本轮实测数据（全部退出码 0）：**

- **`--audit-25d`**：53 个图层由原生实时网格器 `build_adaptive_mesh` 生成 **4,472 顶点 / 6,984 三角形**（注：原生实时网格与离线 `MeshGenerator` 参数不同，数值存在合理差异）。
- **形变稳定性**：静息翻转三角形 `0`，九向转头 + 表情/口型 + 24 帧序列共 **42 帧累计翻转三角形 `0`**；512×512 纯 CPU 软件光栅峰值耗时 **6.21 ms/帧**（各姿态约 6.13–8.39 ms/帧）。
- **XPBD 物理压力测试**：9 条物理链连续跑 **3,600 帧**（每 600 帧注入一次 `dt=5.0s` 尖峰），**NaN 节点数 `0`**。
- **`--render-motion` 真实动作回放**：`idle`（240 帧）、`wave`（228 帧）、`talk`（240 帧）全部渲染成功，`total_inverted_triangles: 0`、`frames_touching_edge: 0`、`frames_with_mesh_outside_source: 0`，几乎每帧画面像素均发生变化（`239/239`、`227/227`、`239/239` 帧转移非静止）。下方左侧 GIF 即取自其中 `talk` 的真实渲染帧。

<table align="center">
  <tr>
    <td align="center" width="38%">
      <img src="docs/assets/readme/atelier_talk_motion.gif" alt="原生 Rust 2.5D 驱动 talk 动作真实渲染 GIF" width="256"><br>
      <sub><b>本轮实渲：苍穹邮差 talk 动作</b><br>Rust LivePreview · 48 帧循环 · 0 翻转三角形</sub>
    </td>
    <td align="center" width="32%">
      <img src="docs/assets/demos/nona_live_motion.gif" alt="Nona 原生 2.5D 展示动图" width="230"><br>
      <sub><b>仓库历史展示：Nona 2.5D 动图</b><br>24 帧循环（历史资产，仅作展示）</sub>
    </td>
    <td valign="top" width="30%">
      <b>参数混合能驱动什么？</b><br><br>
      • 头部 <code>AngleX/Y/Z</code> 透视转头与眼球视差<br>
      • 眼睑开合、虹膜/瞳孔独立位移<br>
      • 眉毛、嘴部开合与 <code>MouthForm</code> 形变<br>
      • 身体摇摆、肩膀与手臂局部抬动<br>
      • 发束、裙摆 XPBD 物理摆动<br><br>
      <sub>坦白边界：大幅度抬臂（如 <code>wave</code> 峰值）在肘部仍可见局部接缝错位，已在下方限制章节如实说明。</sub>
    </td>
  </tr>
</table>

<p align="center">
  <img src="docs/assets/readme/atelier_rig_poses.png" alt="原生 Rust 2.5D 九向转头与表情口型实测" width="100%">
</p>

### 3.4 像素 + 矢量融合边界对照实验（证据 A，含真实 trade-off）

分层轮廓干净与否，直接决定网格形变后会不会出锯齿、裂口或拉丝。我们在当前 `main` 上重跑了 [`scripts/benchmark_hybrid_layering.py`](scripts/benchmark_hybrid_layering.py)，确认 **C++ 内核真实启用（`cpp_core_available: true`）**、**Potrace / VTracer 研究后端未传入且 `sys.modules` 中 0 加载**，总耗时 2.42 s，15 个生产组合全部 `ok`。

```bash
# 复现命令（需先构建 C++ 内核，见 7.2；默认不启用研究后端）
PYTHONPATH=. python scripts/benchmark_hybrid_layering.py --output ./out/hybrid_bench
```

<p align="center">
  <img src="docs/assets/readme/boundary_hybrid_benchmark.png" alt="像素+矢量融合边界对照实验结果与真值轮廓叠合" width="100%">
</p>

**4 个已知干净真值（GT）的合成测试用例实测（越小越好的 Chamfer / Hausdorff 单位均为 px）：**

| 合成用例（固定 seed） | 指标 | `pixel` 像素基线（默认） | `opencv` 多边形近似 | **`clipper` C++ Clipper2 融合** |
|---|---|---|---|---|
| 双内孔 + 44 处窄毛刺 + 18 碎岛（s2027） | Chamfer / Hausdorff | 2.804 / 58.60 | 1.097 / 7.07 | **0.910 / 7.00** |
| 4 条 2–3px 弯曲渐细发丝/细肢（s2028） | Chamfer / Hausdorff | 2.222 / 70.01 | **0.656** / 7.00 | 0.676 / **7.00** |
| 后层发/躯干/前层臂三部件遮挡重叠（s2029） | Chamfer / Hausdorff | 3.454 / 89.35 | 1.012 / 10.37 | **1.003 / 10.27** |
| 7 瓣深凹星形 + 48 处锯齿（s2030） | Chamfer / Hausdorff | 2.441 / 50.61 | 0.982 / 7.00 | **0.930 / 7.00** |
| **4 用例均值** | **平均 Chamfer** | **2.730** | **0.937** | **0.880（较 pixel 降低 67.7%）** |

- **质量不变量**：15 组运行中，非补全源像素的 RGB 不一致数**全部为 0**，实心内部 RGB MAE **全部为 0.0**，仲裁后的层间最终重叠像素**全部为 0**。离群毛刺（Hausdorff 50–89px）被几何拓扑清理压到了 7.0–10.3px。
- **必须坦诚的代价（trade-off）**：
  - **2–3px 极细发丝召回**并非融合档最高：`pixel 0.86017` / `opencv 0.86473` / `clipper 0.85311`（IoU(GT) 也是 OpenCV 略高：0.9293 vs 0.9240）。矢量平滑与闭运算在让轮廓变干净的同时，会轻微收窄最细的丝。
  - **耗时增加**：单部件边界精修耗时 `pixel 2.54–6.12 ms`、`opencv 1.85–4.55 ms`、`clipper 34.08–61.65 ms`。对速度敏感可用 `opencv` 档，默认不传参则完全保持旧 `pixel` 行为。
- **真实立绘对照（无人工 GT，不伪造真值精度）**：仓库基准中的真实立绘 8 部件对照里，三者与输入分割掩码的一致性 IoU(in) 为 `pixel 0.9867 / opencv 0.9703 / clipper 0.9687`；但 `clipper` 更彻底地削除了毛刺带来的冗余周长（输出周长 / 输入周长 = `0.9798`，即净收缩约 2.02%；`pixel` 为 `0.9857`，收缩约 1.43%），且源 alpha MAE 更低（`2.52` vs `2.59`），源 RGB 不一致同为 0 px。
- **第三方描摹库为什么不进生产？**
  - **Potrace**：实测其 Python 移植包 `potracer` 元数据许可为 **GPL-2.0-or-later**（强 copyleft），与项目的许可证组合及商业双轨边界存在冲突，且为纯 Python 实现速度不占优——**仅允许在隔离环境加 `--include-research-backends` 做研究对照**，生产代码、`requirements.txt`、安装包 **0 引用**。
  - **VTracer**：虽声明 `MIT OR Apache-2.0`，但面向整图描摹、缺少部件级遮挡拓扑契约，历史基准中默认 `filter_speckle` 使细发丝召回跌至约 0.571，故同样仅作研究对照。
  - **CGAL**：模板与重依赖链过重、许可证组合复杂，当前需求已由 **Clipper2（BSL-1.0）+ 自研 C++17** 覆盖，不引入。
- **关于外部生图模型（如 Google banana3）对照**：本项目尚未在相同输入素材与统一协议下取得可公开复现的对照产物，因此**不宣称达到或超越 banana3（证据 D / 未验证）**。实验方法与历史研究隔离记录见 [`docs/audit/HYBRID_LAYERING_EXPERIMENT.md`](docs/audit/HYBRID_LAYERING_EXPERIMENT.md)。

### 3.5 性能与测试可复现基线（本机实测）

**测试环境**：Linux x86_64 容器（2 vCPU，内存约 3.9 GB，无 GPU，无 swap），Python 3.12.16，NumPy 2.5.3，OpenCV 4.13.0，C++17 Release（C-ABI v2）。

| 项目 | 输入 / 规模 | 本轮实测结果 | 说明 |
|---|---|---|---|
| 纯分层 + C++ 融合精修 + PSD | 512×768 SVG，53 层 | **13.80 s**（精修本身 0.75 s） | `studio_segment_52.py --boundary-refine clipper --export-psd`，exit 0 |
| 一键分层→网格→绑定→物理→动作→导出 | 512×768 PNG | **10.01 s** | `studio_build_deploy.py build`，exit 0 |
| 原生 2.5D 软件光栅渲染 | 53 图层 / 4,472 顶点 / 512×512 输出 | **峰值 6.21 ms/帧** | `--audit-25d` 纯 CPU 绘制 42 姿态统计峰值 |
| 原生动作回放渲染 | 228–240 帧 / 512×768 RGBA PNG 落盘 | **约 3.63–3.73 s/段**（含逐帧 PNG 写盘与 JSON 报告） | `--render-motion` exit 0 |
| **网格内部松弛（C++ vs Python 回退）** | 5,320 顶点 / 10,610 三角形 / 60 轮 | C++ **40.2 ms** vs Python **78.3 ms**（约 **1.95×**，采样坐标逐位一致） | 通过切换 `PYGMALION_CPP_CORE=1/0` 在独立子进程测 `MeshGenerator._relax_interior` 真实双路径 |
| 大批量 Delaunay 三角化 | 20,000 随机点 | C++ `pg_delaunay_triangulate` **0.702 s** vs SciPy Qhull **0.056 s** | **如实记录：纯批量三角化 SciPy Qhull 更快**；自研 C++ 接口的价值是零 SciPy 硬依赖、CCW 确定性输出与统一 ctypes ABI，不虚报加速 |
| C++17 内核自测 | `core/cpp_core/build/test_cpp_core` | **ALL C++17 CORE TESTS PASSED (ABI v2, Release CHECK active)**，exit 0 | 覆盖几何布尔、松弛、审计、MLS、FFD 等导出函数 |
| Python 非 GPU 测试（CI 原样清单） | CI 的 15 个测试目标（`live2d_builder/` 等） | **367 passed, 3 skipped, 12 subtests passed（18.12 s），exit 0** | 3 项 skip 均为显式环境前提：未下载 Kokoro / OpenVoice 本地模型（2 项）、Windows DPAPI 在 Linux 跳过（1 项） |
| Go 全量测试（CI 同等条件） | `cd api && LIVE2D_TEST_PYTHON=... go test ./...` | **全部 `ok`（`services` 5.17 s），exit 0** | 修复 `ci.yml` 缺失 `requests cryptography` 后按 CI 同等环境变量验证通过 |
| 纯原生合规红线门禁 | `python3 scripts/check_native_redlines.py` | **exit 0**：57 个 Rust 文件、60 个 Go 文件扫描，0 本地 Web/WebView/非回环违规，5/5 授权门控通过 | CI 阻断门禁 |

<details>
<summary>展开查看本机测试与 C++ 加速比复现命令</summary>

```bash
# 1. C++17 内核构建与自测
cmake -S core/cpp_core -B core/cpp_core/build -DCMAKE_BUILD_TYPE=Release
cmake --build core/cpp_core/build --parallel 2
./core/cpp_core/build/test_cpp_core

# 2. CI 原样的 Python 非 GPU 测试集（依赖安装见 7.2）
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

# 3. Go 测试（设置真实 Python 解释器以开启桥接端到端用例）
cd api && GOTOOLCHAIN=auto LIVE2D_TEST_PYTHON="$(command -v python3)" go test ./...

# 4. 纯原生红线与授权默认关闭门禁
python3 scripts/check_native_redlines.py
```

</details>

### 3.6 实验性 `.moc3` 与第三方宿主兼容的真实边界

这一节是阅读本项目时最容易被误解的地方，单独讲透：

1. **`.moc3` 直编是自研实验编译器，不是官方导出器。** 代码位于 `live2d_builder/exporter/moc3_*.py`（容器与段结构 V3_03 / moc3 v5 布局）。它**默认在 UI 隐藏**（`ConsentState.allow_experimental_moc3 = false`），界面原文明确写明“已知非官方导出，仅本地调试”、“严禁将其标称为官方一键导出”。**它不生成、也不能生成官方工程 `.cmo3`**（`.cmo3` 必须由 Live2D Cubism Editor 创建并保存）。
2. **本轮对 `Atelier.moc3` 的官方 Cubism Core 实测结果（证据 A / B 分开记录）：**
   - **一致性检查通过（A）**：安装项目钉死的 `live2d-py==0.8.1`（wheel 内 CubismNativeSDK `5-r.5`）后，调用仓库验收函数 `verify_moc3_consistency("Atelier.moc3")` 返回 **`ok: True`、退出码 `0`**，文件大小 `366,720` 字节。
   - **GL 渲染类验收在本无头沙箱受阻（环境阻塞，不记为模型通过，也不误判为模型损坏）**：`verify_moc3_load`、`verify_motion_playback`、`verify_physics_playback` 需要 `pygame` 创建 OpenGL 上下文。本 Linux 容器无 X11 服务且缺 EGL 库，三种 SDL 驱动下真实返回：`windows not available` / `Could not load EGL library` / `OpenGL support is either not configured...`。因此这三项在当前环境标 **待验证**，在有桌面的 Windows 或配置好 EGL/Xvfb 的环境可继续复跑。
3. **为什么要钉死 `live2d-py==0.8.1`？** `requirements.desktop.txt` 明确按 ADR-007 钉死 `0.8.1`，因为 `live2d-py` **1.0.0+ 移除了 `live2d.v3` 模块**。如果随手执行不带版本的 `pip install live2d-py`（装到 1.1.x），项目里的 `import live2d.v3` 会失败，并被包装函数统一捕获后返回“未安装 live2d-py”的假阴性提示。
4. **项目的可部署闸门是 fail-closed 的**：构建结束时只有 `lint_document`、官方内核一致性（`verify_moc3_consistency`）与动作真实播放校验（`verify_motion_playback`）全部通过，才会写 `cubism_runtime_ready=true`。本轮构建因当时环境未满足全部官方内核条件，报告如实写了 `cubism_runtime_ready: false` 及具体 `cubism_blocker`——同时原生自研 2.5D 路线 `native_25d_ready: true` 不受影响。
5. **CI 默认不安装官方 Cubism Core 运行时**：因此 CI 全绿代表结构 lint、原生 2.5D、契约、几何与安全门禁通过，**不代表每个模型都已在 Cubism Editor 或 VTube Studio 里逐像素验收通过**。`docs/LIMITATIONS.md` 中提及的独立 `moc3-acceptance` workflow 在当前 `.github/workflows/` 中已不存在，请以现有 CI 文件为准。

<details>
<summary>查看早期第三方宿主加载历史截图（仅供溯源，非当前画质签核）</summary>

下面两张图片是**早期另一个灰发粉裙 Q 版角色**在 `Live2D Cubism Viewer (for OW) 5.3.02` 与 `VTube Studio` 中的历史加载截图（不是 Nona，也不是本页的苍穹邮差）。可以证明自研 `.moc3` 曾被第三方 Cubism 宿主识别加载，但画面中**肉眼可见贴图接缝与眼眶/灰白区域瑕疵**，因此仅作为历史兼容性与缺陷演进记录保留，**不代表当前版本质量承诺**。

<table>
  <tr>
    <td align="center" width="50%"><img src="docs/assets/screenshots/cubism-5.3.png" alt="历史 Cubism 5.3 加载截图（有瑕疵）"><br><sub>历史：Cubism Viewer 5.3.02 加载早期实验 .moc3（可见接缝与破损）</sub></td>
    <td align="center" width="50%"><img src="docs/assets/screenshots/vtube-studio.png" alt="历史 VTube Studio 加载截图（有瑕疵）"><br><sub>历史：VTube Studio 加载早期实验 .moc3（非当前模型效果）</sub></td>
  </tr>
</table>

</details>

## 4. 核心算法与技术原理

### 4.0 开发者 1 分钟速览：核心创新点在哪里

如果把本项目的技术贡献浓缩成五条，它们是：

1. **像素负责纹理保真，矢量负责几何拓扑的双层契约**：所有图层 RGB 永远从原图软 alpha 裁切（非补全源像素 RGB 不一致恒为 0）；C++ Clipper2 只用来决定**轮廓归属、布尔关系与网格边界**，不拿矢量色块污染原画。
2. **运动感知的非对称 Amodal 补全**：补全目标不是“还原整张图看起来怎样”，而是“部件运动时不能露洞”。因此只对运动展开方向做受控膨胀、做连通性守卫，并显式合成`静息不可见（rest_opacity=0）`的闭眼眼睑与口腔腔体。
3. **解剖结构先验注入的 8 阶段网格生成**：不是均匀撒点，而是把脸部椭圆环、四肢关节扇环、发束中轴脊线、颈领三点铰链带与曲率尖角约束写进布点种子，再用半权重 Laplacian 与长宽比红绿劈分在不产生 T 形缝的前提下保证形变质量。
4. **多源参数冲突的所有权仲裁（而非简单相加或取 max）**：动作时间轴、面部捕捉、TTS 语音、物理与手动滑条同时写同一个参数时（尤其是嘴部），用显式通道所有权插值，避免“面捕闭嘴参数被说话预设顶住闭不上嘴”的经典 bug。
5. **模型和运行时的双重解耦**：离线 Python/C++ 生产链路生成的几何与绑定契约，既能导出分层 PSD 进 Cubism Editor，也能直接被自研 Rust 2.5D + XPBD 引擎实时驱动；C++ 内核缺失或 ABI 不符时自动回退 Python/OpenCV，不崩溃。

```mermaid
flowchart LR
    A["输入：提示词 / PNG / JPG / SVG"] --> B["生图路由与可分层性评分<br/>ImageGenRouter + layerability"]
    B --> C["前景门控与语义分层<br/>ISNet ONNX / SelfSplit 52-slot"]
    C --> D["遮挡补全与边缘治理<br/>Amodal + 眼睑/口腔合成 + Clipper2 仲裁"]
    D --> E["自适应三角网格<br/>曲率轮廓 + 解剖种子 + Laplacian + AR 劈分"]
    E --> F["蒙皮与变形器树<br/>4 类解剖权重 + Warp/Rotation 树"]
    F --> G["动作 / 表情 / 物理 / 口型<br/>28 exp3 · 9 motion3 · physics3 · lip_sync"]
    G --> H{"部署与验收闸门"}
    H -->|"主推官方精修"| I["分层 PSD + layers.json<br/>导入 Cubism Editor"]
    H -->|"免外部运行时"| J["原生 Rust 2.5D + XPBD<br/>实时预览与悬浮桌宠"]
    H -->|"实验性默认关闭"| K["自研 .moc3 容器<br/>需单独 Core 验收"]
```

### 4.1 图层表征、遮挡补全与半透明边缘去混色

**① 图层的数据契约**
每个语义部件 $i$ 由 RGBA 纹理与二维掩码共同表示：

$$L\_i(x,y) = \bigl(C\_i(x,y),\thinspace M\_i(x,y)\bigr), \qquad C\_i(x,y) = I\_{\text{src}}(x,y)\ \text{（非补全可见区直接取原图）}$$

经过遮挡归属仲裁后，可见区域的掩码满足**互斥覆盖**约束 $\sum\_i M\_i^{\text{vis}}(x,y) \le 1$，而补全层（隐藏背衬、关节延伸）在 z 序上位于前景层之后，保证形变位移时露出的仍是同角色的补全像素，而不是透明洞。

**② 半透明边缘去白边（反混色）**
插画导出与抠图边缘常混有羽化白底像素（alpha 值满足 $8 < \alpha < 245$ 的像素）。若直接当成不透明色叠加，动起来会出现一圈白边。系统按 alpha 通道反解前景色（`a = α / 255`）：

$$\hat{C}\_{fg}(x,y) = \operatorname{clip}\negthinspace\left(\frac{C\_{\text{obs}}(x,y) - (1-a)\thinspace C\_{\text{bg}}(x,y)}{\max(a,\thinspace0.22)},\ 0,\ 255\right)$$

分母下限 `0.22` 防止在接近全透明的像素处放大噪声。图层 `RGB` 从原图按**软 alpha** 裁切，而离散的几何布尔运算只处理二值掩码 $M\_i$。

**③ 虹膜与睫毛的色度分离**
暗色虹膜与黑色睫毛在亮度阈值下经常连成一团。`_chromatic_iris` 优先利用**色度（色相/饱和度对比）**区分蓝/绿/棕虹膜与低饱和深色睫毛；当饱和度不足时再回退到灰阶 Otsu 类阈值 $(P\_{20}+P\_{80})/2$ 策略，保证眼球转动时睫毛不被虹膜带着跑。

**④ 运动感知的 Amodal 补全与三道守卫**
被遮挡区域（如刘海下的额头、前臂后方的衣料、张口时的口腔内部）按后端补全：基础档走经典纹理/扩散填充与显式几何合成（关节圆端盖、眼睑弧度插值、口腔暗腔 `_synthesize_mouth_cavity`，静息不透明度置 `0.0`）；下载可选权重后可走 LaMa 或 SD1.5 Inpainting。任何补全像素入包前必须通过三道守卫：
1. **膨胀比守卫**：单部件补全扩张面积不能超过 `AMODAL_MAX_EXPANSION` 上限，防止把小碎片吹成大片色块；
2. **外溢裁剪（`_trim_visible_spill`）**：补全像素若溢出到前景可见区并污染其他部件，按邻域前景裁回；
3. **连通性守卫**：补全区域必须与该部件**原始可见区域连通**，孤立漂在画布角落的补全块会被拒绝（防止“断手漂在空中”）。

### 4.2 像素 + 矢量融合：Clipper2 拓扑治理与 C++17 内核

像素掩码的毛刺本质是高频边界噪声。直接跑 `cv2.approxPolyDP` 会把凹角削平、把内孔吃掉；而只做像素形态学膨胀/腐蚀又会糊掉窄缝隙。`--boundary-refine clipper` 的做法是：

1. **掩码 → 多边形环**：提取外轮廓与内孔环（`evenodd` 填充规则），通过 ClipperD 整数化网格（精度 0–8 档）消除浮点自交与退化接触。
2. **C-ABI v2 矢量几何管线**（`core/cpp_core/include/pygmalion_core.h`）：
   - `pg_polygon_simplify`：去重 + `TrimCollinear` + 闭合曲线 Douglas-Peucker（RDP）简化；
   - `pg_polygons_boolean` / `pg_polygons_offset`：部件间布尔差清除重叠归属、安全外扩闭合窄缝（支持 Round / Miter / Square / Bevel 连接样式）；
   - `pg_polygon_topology`：精确计算面积、交集面积与关系码（相离 / 包含 / 被包含 / 部分重叠 / 邻接 / 自交），指导分层遮挡仲裁；
   - `pg_fit_bezier`：基于 **Schneider 算法**（最小二乘切线约束拟合 + Newton-Raphson 参数重参数化，并校验真实点到曲线距离），闭合轮廓保持 **C1 连续**；
   - `pg_filter_mesh_triangles`：按 `EvenOdd` 规则剔除落入**内孔**的三角形（`mode=0` 质心在内即保留；`mode=1` 更严格，质心加三顶点全在内才保留），保证带孔发圈/袖口网格不填死内孔。

**C-ABI v2 全部 16 个导出函数总览**（`core/cpp_core/`，Windows 为 MSVC `/MT` 静态 CRT 的 `pygmalion_core.dll`，Linux 为 `libpygmalion_core.so`）：

| 分组 | 导出函数 | 算法与职责 |
|---|---|---|
| 网格与形变（9 个） | `pg_abi_version` | 返回 ABI 主版本（当前为 2），不匹配则拒绝加载并回退 Python |
| | `pg_relax_interior` | 半权重 Laplacian 内部松弛，钉死 `fixed_mask` 边界并限制在 `inside_mask` 内 |
| | `pg_audit_mesh_batch` | 批量计算多关键形下的有向面积与长宽比折叠审计，输出 `PgAuditSummary` 与失败面列表 |
| | `pg_resample_contour_adaptive` | 曲率自适应轮廓重采样（尖角密、平直疏） |
| | `pg_poisson_disk_sample` | 确定性 Bridson Poisson-disk 最小间距布点 |
| | `pg_delaunay_triangulate` | Bowyer-Watson 增量 Delaunay，输出逆时针（CCW）三角形索引 |
| | `pg_mls_rigid_deform` | Schaefer et al.（SIGGRAPH 2006）**刚性移动最小二乘（Rigid MLS）** 形变，带 `alpha` 衰减参数 |
| | `pg_eval_ffd_grid` | 自由形变（FFD）Warp 控制格双线性插值求值 |
| | `pg_fuse_params` | 多通道参数融合与 `is_mouth_mask` 嘴部所有权处理 |
| 矢量几何（7 个，ABI v2 新增） | `pg_polygon_simplify` | 去重 + 共线清理 + 闭合 RDP 简化 |
| | `pg_polygons_boolean` | 交 / 并 / 差 / 异或四种布尔运算，4 种填充规则，支持仅计数查询模式 |
| | `pg_polygons_offset` | 正向/负向偏移（圆角/斜接/方角/切角） |
| | `pg_polygon_topology` | 面积、交集面积、重叠比与 6 类拓扑关系码 |
| | `pg_fit_bezier` | Schneider 切线约束最小二乘 + Newton-Raphson 重参数化 Bézier 拟合 |
| | `pg_points_in_rings` | 多点对多环包含关系判定 |
| | `pg_filter_mesh_triangles` | 排除内孔的三角形过滤 |

工程细节：Clipper2 **1.5.4**（**BSL-1.0** 许可）vendor 在 `core/cpp_core/third_party/clipper2/`，完整 `LICENSE.txt` 与 `NOTICE` 署名已随库附带；所有 C++ 异常在 extern `"C"` 边界内捕获（错误码 `-1/-2/-3/-4/-99` 区分参数/空指针/内存/标准异常/未知异常），不跨 FFI 抛异常；当动态库缺失、`pg_abi_version()` 不符或设置 `PYGMALION_CPP_CORE=0` 时，`core/cpp_core/bridge.py` 返回 `None`，上层业务函数无缝回退到 Python/NumPy/OpenCV 实现。

### 4.3 八阶段自适应三角网格与半权重松弛

离线模型构建核心在 `live2d_builder/mesh/generator.py` 的 `generate_combined_mesh`。设基础网格间距参数为 $s$，完整 8 个阶段为：

1. **有效掩码提取**：取软 alpha $\alpha > 8$ 作为该部件几何覆盖区。
2. **曲率轮廓布点**：沿轮廓计算相邻边夹角 $\theta$；当 $\cos\theta < 0.74$（即尖角 $\theta \gtrsim 42^\circ$）时，步长收紧为 $\max(4.0,\ 0.58\thinspace s)$，保证尖角耳尖、发梢和衣领折角不被弦切。
3. **解剖特征种子注入**（这是与通用三角剖分最大的不同）：
   - **脸部**：按脸部椭圆放 **6 点环**特征锚点，密度系数 `0.56`；
   - **四肢关节**：在肩/肘/髋/膝枢轴周围铺 **9 点扇环**种子，让关节旋转处三角形绕枢轴自然扇形展开；
   - **发束 / 裙摆 / 手掌中轴**：提取中轴**脊线**种子；部件宽度 $\ge 2.2s$ 时加 22% / 78% 宽度位置的双侧轨道点，防止横向拉伸时中间塌陷；
   - **颈 / 领口铰链带**：在 20% / 50% / 80% 高度放三点铰链带；
   - **纹理特征点**：用 OpenCV `goodFeaturesToTrack`（`qualityLevel=0.035`）补充纹理强对比点，让图案边角随网格走。
4. **六边形错排晶格填充**：内部按行距 $\frac{\sqrt{3}}{2}s$ 交错铺六方晶格点，剔除离外轮廓距离 $< 0.25s$ 或离已布特征种子距离 $< 0.76s$ 的点，避免过近重复顶点。
5. **三角化与合法性过滤**：Delaunay 剖分后，剔除跨不连通区域的桥接三角形（连通域检查）及凹口外填充率不足的虚假桥接面（填充率阈值 `0.30`），并用 `pg_filter_mesh_triangles` 保护内孔。
6. **特殊面片与半权重 Laplacian 松弛**：
   - 面积 $\le 400\text{ px}$ 的小部件直接采用 **5×3 弧片面片**（15 顶点 / 16 三角形），以极低开销获得平滑弧面；
   - 其余网格跑最多 100 轮**半权重 Laplacian 松弛**（`pg_relax_interior`）。第 $k$ 轮内部顶点更新公式为：

$$p\_i^{(k+1)} = p\_i^{(k)} + w \left( \frac{1}{\lvert \mathcal{N}(i) \rvert} \sum\_{j \in \mathcal{N}(i)} p\_j^{(k)} - p\_i^{(k)} \right), \quad w = 0.5$$

只有同时满足 ① 落在掩码 `inside_mask` 内（允许 `FILTER_PAD_PX` 微小外扩）② 所有关联三角形的**有向面积符号不变**且绝对值 $> \varepsilon$（不翻转、不塌缩）时才接受整批更新，边界点全程钉死不动。
7. **四轮完全覆盖修正（`complete_coverage`）**：
   - 针状退化三角形用**归一化最小高** $h = 2A / L\_{\max} < 0.5\text{ px}$ 识别并剔除，补入微面片；
   - 对**长宽比**超限且边长足够大的三角形做**红绿同步劈分（Red-Green Refinement）**，不产生破坏共形拓扑的悬挂节点（T 形缝）。定义长宽比为：

$$\mathrm{AR} = \frac{L\_{\max}^2}{4\sqrt{3}\thinspace A}$$

其中 $L\_{\max}$ 为最长边，字母 $A$ 为三角形面积（等边三角形时 $\mathrm{AR}=1$）。本实现触发阈值为 $\mathrm{AR} > 12.5$ 且 $L\_{\max} > 6\text{ px}$（本轮实测最大 `12.16`）。
8. **解剖权重与 `topology_report`**：生成权重并输出每网格质量报告（顶点数、三角形数、未覆盖像素、非流形边、最大长宽比、UV 越界等）。

> **另一条实时路径**：Rust 工作台实时预览中的 `build_adaptive_mesh`（`native/studio/src/live_preview.rs`）追求毫秒级重建：筛活跃格元（alpha 值 $\alpha > 3$）→ 用出现次数为 1 的边（`edge_count == 1`）识别网格边界 → 向外吸附轮廓（`1.5 px` 外边距，带面积不少于原面积 `55%` 的安全守卫）→ 2 轮权重 `0.35` 松弛。这解释了为什么实时预览的顶点数（4,472）与离线精构建（5,259）略有不同——**两者是面向不同场景的独立优化器，不互相冒充**。

### 4.4 解剖学蒙皮、变形器树与 2.5D 头部投影

**① 4 类解剖权重规则（基于 Hermite 平滑基）**
顶点相对骨骼枢轴的归一化轴向坐标 $t \in [0,1]$ 先映射为三次 Hermite 平滑曲线 $s(t) = 3t^2 - 2t^3$（端点零导数，避免关节折角），再按部位选择规则生成主权重 $w\_0$，最后做 **4 轮网格邻接扩散平滑**消除权重跳变：

| 规则名称 | 适用部位 | 主权重曲线 / 公式 | 设计目的 |
|---|---|---|---|
| `owned_rigid` | 刚性小件（眼珠、发饰扣件等） | 主骨权重恒为 `1` | 保持小物件刚性轮廓，不被周围网格拉变形 |
| `proximal_ring` | 肩关节、肘关节近端环 | $w\_0 = 0.52 + 0.48\thinspace s(t)$（距关节约 31% 过渡环内生效） | 关节起始段就有足够权重带动皮肤旋转，避免“脱节空转” |
| `neck_hinge` | 颈部 / 头部铰链 | $w\_0 = 0.20 + 0.80\thinspace s(t)$ | 颈部上方逐渐跟随头部、下方柔和锚定躯干 |
| `root_tip` | 发梢、裙摆、末端构件 | $w\_0 = 0.12 + 0.88\thinspace s(t)$ | 根部稳、末端灵，符合摆链振幅随长度递增的物理直觉 |

**② parent-first Warp + Rotation 变形器树**
变形器按**父先子后（parent-first）**求值：先算父级旋转和平移带动子级局部坐标系，再叠加子级自身的 Warp 网格形变，与 Live2D 标准绑定语义对齐。典型结构（具体节点随部件存在性动态增减，本轮构建为 **25 个变形器**）：

```mermaid
flowchart TD
    R["RootTravel"] --> BZ["BodyRotationZ"] --> BS["BodySway"]
    BS --> NB["NeckBand"]
    NB --> HZ["HeadRotationZ / HeadRig"]
    HZ --> HF["前中后发束 Swing"]
    HZ --> EB["EyeBlink L / R"]
    HZ --> BR["Brow L / R"]
    HZ --> MT["Mouth 开合与 Form"]
    BS --> SL["Shoulder / UpperArm L,R"]
    SL --> EL["局部 ElbowBend warp 绑定 ParamArmLB/RB"]
    BS --> SK["Skirt / 裙摆摆动"]
    BS --> LG["Leg L / R"]
```

> 前臂技术说明：代码仓库中仍保留旧版硬拆 `ForearmRotation` 相关实验代码，但它**未通过肘部接缝扫描，不作为交付路径**；正式导出走 `ElbowBend_L/R` 局部 warp 驱动 `ParamArmLB` / `ParamArmRB`。这就是为什么 README 不把前臂旋转描述成“已解决的大角度抬臂方案”。

**③ 自研 2.5D 头部投影（`_head_transform`）**
为了让 2D 立绘转头时产生近大远小的体积感而不是平面贴纸平移，头部变形器把二维偏移 $(dx, dy)$ 经视差深度 $z$ 与透视缩放 $p$ 投影（设绕水平轴转角 $\theta\_x$、俯仰角 $\theta\_y$、面内旋转角 $\theta\_z$、焦距尺度 $D$、透视位移尺度 $S\_x, S\_y$，权重 $w$ 为该顶点受头部绑定影响的蒙皮权重）：

$$z = -(dx \sin\theta\_x - dy \sin\theta\_y), \qquad p = 1 + \frac{z}{D}$$

$$t\_x = c\_x + dx\thinspace(0.55 + 0.45\cos\theta\_x)\thinspace p + S\_x\sin\theta\_x$$

$$t\_y = c\_y + dy\thinspace(0.65 + 0.35\cos\theta\_y)\thinspace p - S\_y\sin\theta\_y$$

$$q = (t\_x,\ t\_y), \qquad v' = v + w\bigl(R\_z(\theta\_z)(q - c) + c - v\bigr)$$

其中 $c = (c\_x, c\_y)$ 为头部枢轴坐标， $p$ 为上式的透视缩放因子， $R\_z(\theta\_z)$ 为二维旋转矩阵， $v$ 为顶点原始坐标， $v'$ 为蒙皮权重 $w$ 混合后的最终位置。转头时还会对**远侧眼睛施加透视收窄**，模拟侧脸眼眶变窄的 2.5D 观感（单元测试见 `tests/unit/test_head_projection.py`）。

### 4.5 多通道参数融合、嘴部所有权与唇形同步公式

**① 嘴部所有权：用插值仲裁替代 `max`（自研融合重点）**
一个角色在直播时往往同时有：关键帧动作（timeline）、摄像头面捕（face）、TTS 说话口型（speech）和呼吸物理（physics）在写参数。普通求和或取 `max` 会导致两类事故：一是数值超界，二是“说话音频出现闭嘴停顿时，面捕或微笑预设的开口值把嘴顶开，闭不上嘴”。

项目的解法是 C++ `pg_fuse_params` 与 Rust `param_mixer.rs` 共用的**语音活跃所有权插值**：设当前嘴部开口为 $\text{open}\_{\text{cur}}$，语音时间线目标张口为 $\text{jaw}\_{\text{tts}}$，语音活跃权重为 $w \in [0,1]$，则：

$$\text{open}\_{\text{next}} = \text{open}\_{\text{cur}} + (\text{jaw}\_{\text{tts}} - \text{open}\_{\text{cur}})\cdot w$$

当 TTS 活跃（权重 $w \to 1$）且音频静音（目标张口 $\text{jaw}\_{\text{tts}} \to 0$）时，嘴部被**拉向 0 真正闭合**；不说话时 $w \to 0$，交还控制权给面捕与表情。5 个元音权重同样按 `slot += (target - slot) * w` 插值，嘴型参数 `mouth_form` 则按 `param_mixer.rs` 中的软元音着色公式更新（记 $m\_{\text{form}}$ 为 `mouth_form` 输出值，着色目标 $c\_{\text{vowel}}$ 由共振峰频带软权重 `i, e, u, o` 计算）：

$$c\_{\text{vowel}} = \operatorname{clamp}(0.72\thinspace i + 0.5\thinspace e - 0.7\thinspace u - 0.54\thinspace o, \ -1, \ 1)$$

$$m\_{\text{form}} \leftarrow m\_{\text{form}}\cdot(1 - 0.34\cdot w \cdot \text{jaw}) + c\_{\text{vowel}}\cdot w$$

源码注释明确说明：“频谱元音是软提示，不是音素标签（soft cues, not phoneme labels）”——因此不会把一句连续语音硬切成五个离散口型，闭嘴停顿时的 `mouth_form` 也能随 $w\cdot\text{jaw}$ 项自然回落。

**② 从语音波形到唇形时间线（`lip_sync.py` `extract_lip_sync_timeline`）**
为了不依赖重型端到端深度学习音素模型、在本地零延迟工作，唇形提取分四步：

1. **绝对采样索引切帧（零累计漂移）**：第 $k$ 帧的采样边界为 $e\_k = \left\lfloor \frac{k \cdot f\_s}{\text{fps}} \right\rfloor$，直接对原始 PCM 采样数组切窗，避免按浮点秒累加造成的每秒数毫秒漂移。
2. **交流分量 RMS 能量**：窗内信号 $x$ 的交流有效值为

$$r = \sqrt{\max\bigl(\mathbb{E}[x^2] - (\mathbb{E}[x])^2,\ 0\bigr)}$$

减掉均值平方可抑制录音直流偏移。参考能量取窗序列的 **92 分位数**（抗爆音 outliers）并设参考能量下限 $r\_{\text{ref}} = \max(0.004,\ P\_{92}(r))$，噪声底 $n\_0 = \max(0.001,\ 0.06 \cdot r\_{\text{ref}})$。
3. **非线性张口映射**（指数 `0.72` 提升轻声辅音的开口灵敏度，同时截断在 1）：

$$u\_k = \min\negthinspace\left(1,\ \left(\max\negthinspace\left(0,\ \frac{r\_k - n\_0}{r\_{\text{ref}} - n\_0}\right)\right)^{0.72}\right)$$

4. **非对称一阶包络平滑**（模拟下颌张开快、闭合稍缓的生理特性：attack `14 ms`、release `32 ms`）：

$$\alpha\_{\text{atk}} = 1 - e^{-\frac{1}{0.014\cdot\text{fps}}}, \qquad \alpha\_{\text{rel}} = 1 - e^{-\frac{1}{0.032\cdot\text{fps}}}$$

当 $u\_k > y\_{k-1}$ 用 $\alpha\_{\text{atk}}$，否则用 $\alpha\_{\text{rel}}$ 更新 $y\_k = y\_{k-1} + \alpha (u\_k - y\_{k-1})$。

同时通过短时傅里叶幅度谱在 **5 个互不重叠的 F1/F2 共振峰频带**统计能量分布，输出软元音权重映射到 `ParamMouthForm` / 元音参数：

| 频带（Hz） | 180–430 | 430–650 | 650–1050 | 1050–1750 | 1750–3200 |
|---|---|---|---|---|---|
| 侧重元音倾向 | O / U 低频腔体共鸣 | A 主共振区过渡 | E / A 中频共振 | I / E 高频前腔 | I 齿龈高频特征 |

（各频带能量经归一化为互不排他的软权重，而非硬判五个离散音素——因此元音切换时嘴型是连续过渡的。）

### 4.6 XPBD 物理求解与面部捕捉映射

**① XPBD 位置级约束求解（`native/studio/src/physics_engine.rs`）**
发束、侧发、裙摆和配饰采用扩展位置动力学（XPBD）质点弹簧链。与传统显式弹簧在不同帧率下发散不同，XPBD 把材料刚度写进拉格朗日乘子。设时间步长为 $h$，拉伸柔度（compliance）默认 $\alpha\_{\text{stretch}} = 0.0002$，无量纲柔度 $\tilde{\alpha} = \frac{\alpha\_{\text{stretch}}}{\max(h^2,\ 10^{-8})}$。每个子步内执行 2 次 Gauss-Seidel 约束投影，对相邻质点 $i, i+1$（质量 $m\_i$，逆质量 $w\_i = 1/m\_i$，静止长度 $L\_{\text{rest}}$）：

$$C = \lVert p\_{i+1} - p\_i \rVert - L\_{\text{rest}}, \qquad n = \frac{p\_{i+1} - p\_i}{\lVert p\_{i+1} - p\_i \rVert}$$

$$\Delta\lambda = \frac{-C}{w\_i + w\_{i+1} + \tilde{\alpha}}, \qquad p\_i \leftarrow p\_i - w\_i\thinspace\Delta\lambda\thinspace n, \quad p\_{i+1} \leftarrow p\_{i+1} + w\_{i+1}\thinspace\Delta\lambda\thinspace n$$

工程加固（全部在源码中开启）：
- **速度阻尼与限速**：单步最大位移/速度增量钳制在 `2.5`，防止甩头瞬移把发丝甩断；
- **渐增最大偏转包络**：记 $d\_{\max}$ 为代码参数 `max_deflection`，链上第 $i$ 个节点（共 $n$ 个节点）的最大允许偏移被限制在 $d\_{\max}\cdot\max\negthinspace\left(\frac{i}{n-1}, \thinspace 0.25\right)$ 内，发根几乎不动、发尾可自由摆；
- **头部椭圆碰撞体**：发丝链节点与头部椭圆碰撞体做推离检测，避免头转动时头发穿进脸里；
- **dt 尖峰保护**：切后台或卡顿时的大 $\Delta t$ 不直接代入积分（本轮 `dt=5s` 注入测试验证 3,600 帧 0 NaN）。

**② 面部捕捉管线（`native/face_tracker` Rust 原生进程）**
- **关键点与 BlendShape**：MediaPipe Face Landmarker 输出 468 个面部关键点 + 10 个虹膜点（共 **478 点**），在 `blendshapes.rs` 中由几何比值（眼裂高宽比、嘴角间距/张口比、眉尖-眼距、头部姿态估计）算出 **52 个 ARKit 标准 BlendShape 系数**。
- **映射到 Live2D 参数**：`blendshapes_to_live2d` 将 BlendShape 组合映射为 `ParamAngleX/Y/Z`、`ParamEyeLOpen`/`ParamEyeROpen`、`ParamEyeBallX`/`ParamEyeBallY`、`ParamMouthOpenY`/`ParamMouthForm`、`ParamBrowLY`/`ParamBrowRY` 等；当关键点置信度不足时退化为 **5 点简化映射**。
- **One-Euro 滤波防抖**：针对面捕抖动与延迟的经典矛盾，滤波截止频率随信号速度自适应提升 $f\_c = f\_{\min} + \beta \lvert \dot{\hat{x}} \rvert$：静止时低截止频率滤掉微抖，快速转头时高截止频率减少滞后。UI 提供平滑参数调节。面捕进程由工作台监管，**摄像头默认不开启**（`camera_local_consent=false`）。

### 4.7 面向 Live2D 的立绘可分层性评分（连接生图与分层的关键设计）

普通文生图模型经常生成“歪头侧脸、头发糊住眼睛、脚底被画布裁掉、背景复杂渐变”的漂亮插画——人类爱看，但**没法干净分层**。为此 `core/image_gen/portrait_spec.py` 做了两件事：

1. **提示词解剖约束注入（`build_live2d_moss_prompt`）**：在角色描述后自动追加 Live2D 专用构图约束——正面平视视角、指定全身/半身/胸像构图、**双臂微张与躯干留隙**（方便拆手臂）、前/中/后发层次分明且不遮五官、领口/颈部/袖口边界清晰、纯色背景、单角色且无文字水印。配合 `--candidates N` 还能一次生成多张候选。
2. **客观可分层性打分（`evaluate_live2d_layerability`）**：对生成图或导入图自动计算 5 项加权分：

$$S = w\_{\text{bg}} + w\_{\text{face}} + w\_{\text{head}} + w\_{\text{margin}} + 0.14\cdot\min\negthinspace\left(1,\ \frac{\mathrm{sym}}{0.78}\right)$$

| 分量 | 满分 | 判定条件与取值（严格对应源码分支） |
|---|---|---|
| 背景干净度 $w\_{\text{bg}}$ | 0.28 | 背景类型为透明或纯色：得 `0.28`；否则前景置信度 $\ge 0.72$：得 `0.18`；更复杂背景：得 `0.08` |
| 人脸可识别度 $w\_{\text{face}}$ | 0.24 | 面部锚点置信度 $\ge 0.65$：得 `0.24`；否则得 `0.10` |
| 头顶留白 $w\_{\text{head}}$（硬门槛） | 0.20 | 头顶边距 `top_margin ≥ 0.025` 且上边缘未裁切（`head_ok=True`）：得 `0.20`；否则得 `0.05` |
| 左右边距 $w\_{\text{margin}}$ | 0.14 | 左右边距均 $\ge 0.02$（转头/摆臂不穿帮的安全余量）：得 `0.14`；否则得 `0.06` |
| 轮廓对称度项 | 0.14 | 以面部中垂线 `mid_x` 左右镜像的前景 IoU 对称度 $\mathrm{sym}$（`half ≤ 16px` 时取 0.5），对称越好越接近正面立绘 |

最终判定 **`passed = (S ≥ 0.68 and head_ok)`**——注意 `head_ok` 是**双重硬门槛**：哪怕总分超过 0.68，只要头顶被裁切或贴边也一律不通过，并给出具体改进建议（例如“头顶距画布上沿过近，建议增加顶部留白”）。`scripts/studio_build_deploy.py preflight` 即暴露了前置适用性检查入口。

## 5. 自动化工作流与数据流转

### 5.1 从一张立绘到可驱动模型的完整生产链

下图中的每个方框都是真实存在的代码阶段，连线上标注的是**在磁盘与进程间传递的真实数据契约**（不是抽象口号）：

```mermaid
flowchart TD
    P["角色文字描述<br/>prompt"] -->|可选 调用生图 API| G["ImageGenRouter<br/>comfyui / sd_webui / moss / seedream / ..."]
    U["已有图片 PNG / JPG<br/>或矢量 SVG"] --> V["立绘归一化与可分层性评分<br/>normalize_canvas + layerability"]
    G --> V
    V -->|"候选立绘 RGBA<br/>（多候选择优）"| S["语义分层入口<br/>ISNet / SelfSplit / SVG 槽位映射"]
    S -->|"各部件二值/软掩码<br/>part_masks + 语义锚点"| L["LayerComposer + Amodal<br/>补全 · 眼睑/口腔合成 · 关节端盖"]
    L --> R["边界精修与矢量仲裁<br/>boundary_refine: pixel / opencv / clipper"]
    R -->|"layers/*.png + layers.json<br/>互斥归属掩码 + z_index"| M["MeshGenerator<br/>8 阶段网格 + 松弛 + AR 劈分"]
    M -->|"Atelier.meshes.json<br/>顶点/三角形/UV/初始权重"| B["RigBuilder + 变形器树<br/>枢轴 + 蒙皮权重 + Warp/Rotation"]
    B -->|"骨骼绑定 + 键形参数轴"| X["表情 / 动作 / 物理构建器<br/>28 exp3 · 9 motion3 · physics3"]
    B --> Q["Readiness 验收闸门<br/>lint + 覆盖/剥离测试 + 动态翻转审计<br/>可选官方 Cubism Core verify_*"]
    X --> Q
    R --> PSD["导出 RLE .psd + layers.json<br/>进入 Cubism Editor 精修"]
    Q -->|"native_25d_ready = true"| N["原生 Rust 2.5D 实时驱动<br/>工作台预览 / 悬浮桌宠"]
    Q -->|"官方内核验收全部通过<br/>cubism_runtime_ready = true"| C["标记可部署模型目录<br/>未通过则写 cubism_blocker"]
    Q -->|"实验性开关开启且手动触发"| MC["实验性 .moc3 + model3.json<br/>不标称官方导出"]
```

### 5.2 各环节如何协同：数据契约、状态传递与失败处理

**① 进程与模块之间如何传数据**
- **Rust 工作台（唯一 UI 进程）** ↔ **Go 本地回环桥接服务（`api/`）**：Go 进程编译为无头二进制 `live2d-api.exe`（`-tags nomsgpack -H windowsgui`），被 Rust 宿主自动拉起并监管。Rust 通过 `http://127.0.0.1:<port>` 调用 REST 接口；当带 `-desktopManaged` 启动时，Go 强制绑定回环地址并校验 `Origin`、`Sec-Fetch-Site` 与 Bearer token（`api/desktop_managed.go`），外部网页不能偷调你的本地接口。
- **Go ↔ Python 算法运行时**：Go 通过 `python_bridge` 把参数写入临时 JSON（如探针的 `params.json`），以子进程方式调用嵌入式 Python 3.12（安装包内 `python/` 目录），解析 stdout 的 JSON 结果，支持超时回收。重型推理直接在 Python 内通过 ONNX Runtime 加载 `.onnx` 权重完成。
- **Python ↔ C++17 几何内核**：Python 通过 `ctypes` 把 NumPy 连续数组（`float64` 坐标、`int32` 索引、`uint8` 掩码）的指针传给 `pygmalion_core` 的 C-ABI 函数，结果写入预分配缓冲区返回，不经过慢速逐点 Python 循环。

**② 核心中间文件各存什么**
- **`layers.json`（分层契约文件）**：记录画布尺寸、模型标识、图层数组（名称 `name`、相对文件路径 `file`、默认可见性 `visible`、不透明度 `opacity`、`z_index`、`group_path`、补全方法与置信度 `completion_*`、`review_required` 标志）。Rust 原生工作台与 Python 构建器都围绕它交换图层信息。
- **`character_graph.json` 与 `studio-graph.json`（角色结构图）**：记录从像素与分割结果推断出的**跨部件结构关系**：
  - `landmarks`：`face_center`、双眼中心 `eye_l_center` / `eye_r_center`、`mouth_center`、`neck_pivot` 等锚点及来源（来自图层实测还是估计）；
  - `overlaps`：相邻 RGBA 层在源叠放顺序下的重叠像素对（例如本轮 `hair_back` 与 `hair_back_right` 重叠 `8752 px`）——绑定权重与遮挡顺序直接参考它；
  - `parts`：每层的 `bbox`、`z_index`、`category`、`side`、`opacity`；
  - `review`：`missing`（如未检测到的 `hand_L` 等槽位）与 `flags`（需人工复核项），把“不确定”显式传给下游而不是悄悄瞎绑。
- **纹理图集 `texture_00.png` 与 `Atelier.model3.json`**：把所有部件纹理打包到同一图集并建立 UV 映射（`uv_mask_probe` 验证 UV 不越界），同时声明表情文件组、动作文件组（`Motions` 中的 `idle`、`talk` 等分组名）、物理文件 `physics3.json` 与参数语义映射 `cdi3.json`。

**③ 自动化到底体现在哪里（以及哪里不假装自动）**
1. **失败自动换路与兜底**：`ImageGenRouter` 默认按 `comfyui > sd_webui > moss > seedream > sensenova > openai` 顺序尝试（存在性过滤后），失败后清理临时文件自动切换下一个（`auto_fallback`）；C++ 几何内核不可用自动回退 Python；边缘颜色分割不准时切换色度/灰阶分支。
2. **几何与拓扑自检闭环**：网格生成后立刻做覆盖率统计、剥离位移测试（`peel_test`）与**跨姿态动态翻转审计**（`dynamic_mesh_audit` 本轮把 5 个初始翻转自动修到 0），不是把坏网格丢给用户。
3. **诚实拒绝优于假装成功（Fail-Closed）**：本轮构建时，官方内核环境未配齐，流水线没有把模型标成“可部署到 Cubism 宿主”，而是在 `build_deploy_report.json` 里如实写入：
   - `native_25d_ready: true`（自研原生 2.5D 路线通过）
   - `cubism_runtime_ready: false`
   - `cubism_blocker: "官方内核拒绝: 检查环境不可用: ..."`（指明具体阻塞原因）

### 5.3 分层模式、补全后端与可选模型

**① 模式与后端速查（`scripts/studio_segment_52.py` 实测 `--help` 参数）**

| 参数 | 合法取值 | 怎么选 |
|---|---|---|
| `--mode` | `auto`（默认） / `fast` / `standard` / `professional` / `professional_lined` / `universal`（`legacy` 归一为 `auto`） | `auto` 按构图自动选择；纯线条或赛璐璐平涂可试 `professional_lined` |
| `--completion` | `auto`（默认） / `lama` / `classical` / `sd15` / `sd15_materials` | `lama` / `sd15*` 需要先在可选模型中下载对应权重；`classical` 纯本地无权重 |
| `--boundary-refine` | 默认 `pixel`；可选 `pixel_only` / `opencv` / `opencv_approx` / `clipper` / `clipper_hybrid` | 想要干净平滑轮廓和 PSD 边界选 `clipper`（需 C++ 库，缺失自动回退）；追求极速保留默认 |
| `--vlm-backend` | `auto` / `local`（默认本地多线索理解） / `ollama` / `openai_compat` | 接本地 Ollama 视觉模型时用 `--vlm-url` / `--vlm-model` 指定；`--vlm-backend local` 不依赖任何外部模型 |

**② 模型权重的三种获取方式（最容易混淆，单独列清楚）**

| 获取渠道 | 包含哪些权重 | 许可与安全机制 | 存放位置 |
|---|---|---|---|
| **基础安装包已内置**（SHA-256 锁定在 `MODEL_HASHES`） | ISNet 动漫前景 `isnet-anime.onnx`、人脸检测 `face_detection_yunet_2023mar.onnx`、姿态 `pose_landmarker.task`、人脸关键点 `face_landmarker.task`；另含 Python 3.12 嵌入式运行时、Go 桥接服务、Rust 工作台与面捕程序、C++ 内核与 ONNX Runtime | 开箱即用，无需联网下载基础权重 | 安装目录内运行时与模型目录 |
| **工作台「设置 → 可选模型」按需下载** | `schp.onnx`（人体解析）、`lama.onnx`（补画）、SAM2 量化模型组、`anime-head.onnx`、`face_landmark_478.onnx`、SD1.5 Inpainting（`sd15_manifest.json`）、anime-body | API `/api/models/optional` **强制校验 `accepted_license` 匹配**才允许下载，下载后核对 SHA-256，SAM2 包附 `LICENSE-SAM2.txt` | 由应用模型目录统一管理 |
| **`scripts/download_models.py` 命令行下载** | `--model` 取值：`rembg, isnet, face, clip, tts, tts-piper, voice-clone, all`。**离线神经 TTS（Kokoro / Piper）与音色克隆（OpenVoice V2）走这里**，不在工作台“可选模型”按钮里 | 下载压缩包时做路径穿越（Zip Slip）防护，Kokoro / OpenVoice 分片带 SHA-256 校验 | `assets/models/` 下（例如 TTS 在 `assets/models/tts/`，人脸权重在 `assets/models/face/`） |

**③ 离线 TTS 权重与音色一览**
- **Kokoro-82M v1.1**（`kokoro-multi-lang-v1_1` FP32 ONNX，Apache-2.0）+ `sherpa-onnx`（Apache-2.0）为默认离线神经后端；下载命令 `python scripts/download_models.py --model tts`。
- 内置 **50 个离线音色预设**（7 大类别，46 个中文音色与 4 个英文/双语音色），通过 46 个不同 Kokoro speaker ID 加可选相位声码器音高/共振峰微调实现差异化；若只需轻量中文朗读可下 Piper（MIT）：`python scripts/download_models.py --model tts-piper`。
- 音色克隆模型下载：`python scripts/download_models.py --model voice-clone`（OpenVoice V2，MIT，ONNX 本地推理）。

## 6. 技术架构与设计取舍

### 6.1 系统分层与模块调用关系

本项目已演进为 **100% 纯原生桌面架构**：**没有本地 Web UI、没有 WebView、没有 Tauri**。仓库中的 `scripts/check_native_redlines.py` 是 CI 阻断门禁，专门扫描 Rust 与 Go 源码，防止有人把网页壳偷偷加回来。

```mermaid
flowchart TB
    subgraph UI["桌面宿主层：Rust + eframe / egui 0.33（native/studio）"]
        W["6 大主标签工作台<br/>图层树 / 网格 / 曲线 / 设置 / 批量"]
        LP["LivePreview 2.5D 引擎<br/>自适应网格 + 变形器 + 软件光栅"]
        XP["XPBD 物理 + 参数融合器<br/>physics_engine.rs / param_mixer.rs"]
        PET["悬浮桌宠窗口 floating_pet.rs<br/>透明置顶 / 穿透 / 拖拽 / 互动"]
        FT["面捕客户端 face_capture.rs<br/>拉起并监管 face_tracker.exe"]
        SEC["密钥保险库 / 授权门控 / 更新验签<br/>compliance.rs / updates.rs"]
    end

    subgraph TRACK["独立面捕子进程：native/face_tracker（Rust）"]
        MP["MediaPipe 关键点 → 478 点<br/>→ 52 ARKit BlendShape + One-Euro"]
    end

    subgraph BRIDGE["本地计算桥接层：Go（api/）"]
        HTTP["无头回环 HTTP 服务<br/>-tags nomsgpack -desktopManaged"]
        PYB["PythonBridge 子进程调度<br/>超时 / 参数 JSON / 结果解析"]
        VAULT["本地加密密钥读写桥<br/>settings.json 不落明文"]
    end

    subgraph CORE["算法与几何内核层"]
        PY["Python 3.12 运行时<br/>分层 / 补全 / 网格 / 变形器 / PSD / TTS 唇形"]
        ORT["ONNX Runtime<br/>ISNet / YuNet / Kokoro / OpenVoice / 可选模型"]
        CPP["自研 C++17 pygmalion_core<br/>C-ABI v2（16 个导出函数）+ Clipper2 1.5.4"]
        EXP["Moc3 / PSD / Motion / Exp3 / Physics3 导出器"]
    end

    CLOUD["外部生图上游（可选）<br/>ComfyUI · SD WebUI · MOSS · Seedream · OpenAI 兼容"]

    W --> LP --> XP
    W --> PET
    FT --> TRACK
    W -->|"回环 HTTP + Bearer token<br/>仅 127.0.0.1"| HTTP
    HTTP --> PYB --> PY
    HTTP --> VAULT
    PY --> ORT
    PY --> EXP
    PY -->|"HTTPS（失败自动回退或拦截）"| CLOUD
    PY -->|"ctypes C-ABI v2"| CPP
    EXP --> LP
```

### 6.2 各层技术栈与“为什么选它”

| 层级 | 目录 | 技术栈（真实版本约束） | 核心职责 | 关键技术选择的价值 |
|---|---|---|---|---|
| 桌面工作台 | `native/studio/` | Rust（edition 2024）+ **eframe / egui `0.33`**（Cargo.lock 锁定 0.33.3）、`ort 2.0.0-rc.15` | 六个主标签、2.5D 实时渲染、XPBD 物理、悬浮桌宠、设置保险库、子进程生命周期与签名更新 | 直接操作内存中的网格与纹理像素，不需要在 Web/JS 与原生层之间序列化图像；零浏览器运行时兼容问题，单安装包自包含 |
| 面捕子进程 | `native/face_tracker/` | Rust + 摄像头采集 + MediaPipe 模型推理接口 | 隔离摄像头与面部关键点计算，崩溃不影响主工作台 | 独立进程隔离硬件驱动与 FFI 崩溃风险；通过本地 IPC 流式推送 BlendShape |
| 本地桥接与编排 | `api/` | **Go**（`go.mod` 声明 `go 1.26.10`）、Gin（`-tags nomsgpack` 裁掉未用 msgpack 编解码器） | 无头回环 REST 接口、任务编排、调用 Python 子进程、配置与密钥桥接 | Go 静态编译单文件、并发调度与超时控制好；`-H windowsgui` 避免 Windows 弹出黑框控制台 |
| 视觉算法与绑定 | `core/`、`live2d_builder/`、`scripts/`、`llm_bridge/` | **Python 3.12**（测试矩阵 3.11 / 3.12；`requirements.txt` 声明 `>=` 安全下限）+ NumPy / SciPy / OpenCV / `psd-tools` / ONNX Runtime | 生图适配器、语义分层与补全、8 阶段网格、变形器与 2.5D 投影、motion/exp3/physics 导出、PSD 与唇形算法 | 直接复用成熟的 CV/ONNX 数值生态；安装包内置嵌入式 Python，**普通用户不需要自己装 Python 环境** |
| 几何与形变内核 | `core/cpp_core/` | **C++17 + CMake + Clipper2 1.5.4**（BSL-1.0），C-ABI v2 动态库 | 松弛、折叠审计、Poisson 布点、MLS/FFD、布尔/偏移/Bézier 拟合与参数融合 | Clipper2 整数化布尔运算抗自交、C++ 内层循环低延迟；通过 C-ABI 解耦编译器，Python/Rust 都能调 |
| 第三方官方运行时（可选） | `drivers/live2d_runtime/` | `live2d-py==0.8.1` + `pygame`（Python<3.14）/ `pygame-ce`（Python≥3.14） | **仅用于验收与预览校验**：官方 Core 一致性、参数加载、动作与物理播放检查 | 把“官方内核验没验过”做成独立可插拔探针；默认 CI 不安装它，避免专有许可二进制进入默认构建产物 |

> **关于 eframe 版本的诚实说明**：仓库 `native/studio/Cargo.toml` 当前仍依赖 `eframe = "0.33"`（实际锁定 `0.33.3`）。Dependabot 的 eframe 0.38 升级 PR #85 只把历史祖先提交 `a0d3637` 合入了 `main`，因 0.33 → 0.38 存在破坏性 API 变更，依赖本身并未升级。迁移到 0.38 需要单独适配与回归验收（见路线图）。
>
> **关于 `.github/workflows/tauri-build.yml` 文件名**：这个工作流文件沿用了历史文件名，但其 `name` 是 `Native Desktop Build`，内容早已改为**纯原生 Rust + Go + Inno Setup Windows 安装包构建**，与 Tauri 无关。

### 6.3 安全、隐私与默认拒绝（Fail-Closed Consent）

桌面工具会接触你的摄像头、麦克风、声音样本与 API Key。项目在代码层把“默认关闭、显式授权”做成了硬约束（`native/studio/src/compliance.rs`）：

| 授权开关（`ConsentState`） | 默认值 | 保护对象 |
|---|---|---|
| `camera_local_consent` | **`false`** | 摄像头面捕开启前必须用户显式同意 |
| `mic_local_consent` | **`false`** | 麦克风采集前必须显式同意 |
| `voice_cloning_ownership_consent` | **`false`** | 音色克隆前必须确认音色权属（且 Python 侧要求 `consent_confirmed=True`） |
| `allow_network_tts` | **`false`** | 联网 Edge-TTS 默认禁用，避免文字语音内容外发 |
| `allow_experimental_moc3` | **`false`** | 实验性 `.moc3` 重编译按钮默认隐藏 |

单测 `consent_defaults_fail_closed` 专门验证上述默认值不能被意外改成 `true`（红线脚本也会检查 5/5 授权门控存在）。

其他安全措施：
- **密钥加密落盘**：API Key 写入本机 `.env.encrypted`（Fernet 对称加密，`cryptography` 库；密钥文件路径由 `LIVE2D_VAULT_KEY_FILE` 独立管理，无弱明文回退）。`settings.json` 只保存 `base_url`、`model` 等非敏感配置——Go 测试 `TestMossVaultSaveAndFreeProbeEndToEnd` 明确断言 `settings.json` 和加密文件里都不能出现 Key 明文，且探针返回值不回显 Key。
- **回环与 SSRF 防护**：桌面托管模式下 Go 只监听 `127.0.0.1` 并校验 `Origin` / `Sec-Fetch-Site` / Bearer token；MOSS 自定义 `base_url` 对公网地址强制 `https://` 并拒绝 URL 中夹带 `userinfo`（`user:pass@`）；SVG 本地解析使用 `defusedxml` 禁用 DTD/外部实体、禁脚本与外部 URL 引用。
- **分层卸载残留**：安装器 `AppId` 独立、默认安装到 `%LOCALAPPDATA%\Programs\Pygmalion Studio`（无需管理员权限），覆盖安装与更新只替换程序文件，**不删除用户的 `profile/` 数据目录**。

## 7. 使用指南（安装、上手、导出与桌宠）

### 7.1 下载与安装（三条路径，版本新旧如实说明）

先说明一个容易困惑的现状：**仓库代码版本已经是 `0.12.4`（纯原生新架构），而 GitHub Releases 页面上目前最新公开安装包仍是 `v0.10.13`**（发布于 2026-12-29）。自动更新所要求的签名清单 `pygmalion-stable.json` 是后来才加入发版链路的，`v0.10.13` Release 里还没有它。因此请按需求选择：

| 路径 | 你能拿到的版本 | 适合人群 | 注意事项 |
|---|---|---|---|
| **路径 1：Releases 正式安装包** | `v0.10.13`（早于当前 `main`） | 想先装一个现成 `.exe` 体验的老版本用户 | 功能与界面以 0.10.13 为准，**不包含本文大部分 0.12.x 纯原生新特性**；不会自动升级到后续未发 tag 的版本 |
| **路径 2：当前 `main` 的 CI 构建产物**（想体验最新纯原生 Windows 版推荐） | 最新 `main` 提交对应的 `0.12.4` | 想马上用上当前 README 描述的纯原生工作台 | 需要登录 GitHub 下载 Actions Artifact；30 天保留期；未配置正式证书签名时可能触发 SmartScreen |
| **路径 3：从源码自己编译打包** | 完全受控的最新源码 | 开发者 / 想审阅后自行构建的用户 | 需要 Windows + MSVC/CMake/Go/Rust/Python，步骤见下方 |

**路径 1：Releases 下载与校验**
1. 打开 [GitHub Releases](https://github.com/mw2wbyys6t-sudo/live2d-auto-pipeline/releases)，选择 `v0.10.13`。
2. 下载 `Pygmalion-Studio-0.10.13-x64.exe` 与 `SHA256SUMS.txt`（这两个是该 Release 真实存在的全部资产文件）。
3. 用 Windows PowerShell 核对文件哈希一致后再双击安装：
   ```powershell
   Get-FileHash .\Pygmalion-Studio-0.10.13-x64.exe -Algorithm SHA256
   # 与 SHA256SUMS.txt 中的值对比
   ```
4. 默认安装到 `%LOCALAPPDATA%\Programs\Pygmalion Studio`（当前用户目录，不需要管理员权限）。

**路径 2：下载当前 `main` 的原生安装包 CI Artifact**
1. 打开仓库的 [Native Desktop Build 工作流](https://github.com/mw2wbyys6t-sudo/live2d-auto-pipeline/actions/workflows/tauri-build.yml)（文件名历史遗留 `tauri`，实际是纯原生构建）。
2. 找一条 `main` 分支且状态为绿色勾的最新运行记录点进去。
3. 在页面底部 `Artifacts` 区域下载 **`native-studio-installer`**（本轮核实约 362 MB，含完整运行时、模型与 Inno Setup 安装包）。解压 zip 后运行里面的 `.exe` 安装。
4. **不要单独下载 `native-standalone-exe` 去普通使用**：它只是 `pygmalion-studio.exe` 外壳（约 9.5 MB），不含内置 Python 运行时、Go 服务和 C++/ONNX DLL，脱离完整 bundle 无法独立运行完整流水线。
5. 未签名构建在 Windows 弹出 SmartScreen 蓝色提示时，确认来源是你自己仓库的可信 CI 后，点「更多信息」→「仍要运行」。

**路径 3：在 Windows 上从源码构建安装包**
准备工具：Visual Studio 2022（含“使用 C++ 的桌面开发”与 MSVC x64）+ CMake、Go（≥1.26，`go.mod` 要求 `1.26.10`）、Rust stable（`rustup`，支持 edition 2024）、Python 3.12、Inno Setup 6。以下命令与 CI 中的构建步骤一致（PowerShell 执行，在仓库根目录）：

```powershell
# 0) 合规与签名校验前置（本地构建无证书会自动跳过签名）
python scripts/check_native_redlines.py

# 1) 构建 C++17 几何内核（MSVC x64 Release）
cmake -S core/cpp_core -B core/cpp_core/build -A x64
cmake --build core/cpp_core/build --config Release --parallel 2
& core/cpp_core/build/Release/test_cpp_core.exe

# 2) 构建 Go 无头计算服务与 Rust 面捕/工作台
Push-Location api
go build -trimpath -tags nomsgpack -ldflags "-s -w -H windowsgui" -o live2d-api.exe .
Pop-Location
cargo build --release --manifest-path native/face_tracker/Cargo.toml
cargo build --release --locked --manifest-path native/studio/Cargo.toml

# 3) 组装嵌入式 Python 3.12 与模型桌面运行时 bundle（需要联网下载嵌入式运行时与依赖）
$env:PYTHONUTF8 = '1'
python scripts/build_desktop_bundle.py --dest "$env:TEMP\l2d_bundle" `
  --go-exe api/live2d-api.exe `
  --face-tracker-exe native/face_tracker/target/release/face_tracker.exe
if (Test-Path desktop/bundle) { Remove-Item -Recurse -Force desktop/bundle }
Move-Item "$env:TEMP\l2d_bundle" desktop/bundle

# 4) 用 Git Bash 运行许可载体检查脚本后编译 Inno Setup 安装包
bash scripts/check-license-bundle.sh desktop/bundle
$bundle = (Resolve-Path "desktop/bundle").Path
$shell = (Resolve-Path "native/studio/target/release/pygmalion-studio.exe").Path
& "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" "/DStudioBundle=$bundle" "/DStudioShell=$shell" "desktop/studio-preview.iss"
# 产物在 dist/installer/ 目录下
```

**关于自动更新的前提（不画饼）**：代码内的自动更新走「Authenticode 代码签名 + Ed25519 签名清单 `pygmalion-stable.json` 验签」双保险，只有在仓库配置好 `PYGMALION_UPDATE_PUBLIC_KEY`（Variable）、`PYGMALION_UPDATE_PRIVATE_KEY`（Secret）与 `L2D_SIGN_*` 代码签名凭据后，**推送与四处版本号一致的正式 tag** 才会产出带签名清单的 Release 并打通端到端自动更新。在那之前请用上面的手动安装方式升级；升级不会删除你的 `profile/` 目录。

### 7.2 源码开发环境（运行算法与跑测试）

| 依赖 | 建议版本 | 用途与说明 |
|---|---|---|
| Python | **3.12**（CI 同时测 3.11 / 3.12） | 算法运行时。`requirements.txt` 用 `>=` 声明安全下限 |
| Go | ≥ 1.26（自动 toolchain `GOTOOLCHAIN=auto`） | 编译 `api/` 回环桥接服务；不带 `-tags nomsgpack` 也能本地调试，正式构建建议带上以省内存 |
| Rust | stable（支持 edition 2024，`Cargo.lock` 已锁定） | 编译 `native/studio` 与 `native/face_tracker` |
| CMake + C++17 编译器 | CMake ≥ 3.16；Windows 用 MSVC 2022，Linux 用 `build-essential` | 构建 `pygmalion_core`（可选加速，但强烈建议装上以复现本文几何数据） |
| 系统库（仅 Linux 跑 Rust 界面时需要） | `libxcb-render0-dev libxcb-shape0-dev libxcb-xfixes0-dev libxkbcommon-dev libssl-dev libgl1` | 本文的无头 CLI（`--audit-25d` 等）不需要显示器 |

**安装 Python 依赖（重要镜像提示）**：部分国内镜像同步滞后（例如火山镜像曾只同步到 `psd-tools 1.18.0`、缺 `resvg-py 0.6.0`），而 `requirements.txt` 要求 `psd-tools>=1.26.0`。如果遇到找不到版本，请显式加官方 PyPI 源：

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    Linux/macOS: source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -i https://pypi.org/simple -r requirements.txt

# 如需运行官方内核验收探针（可选，仅桌面环境），再安装桌面钉死版本：
python -m pip install -i https://pypi.org/simple "live2d-py==0.8.1" "pygame>=2.5.0; python_version < '3.14'"
# 注意：live2d-py 1.x 移除了 live2d.v3，千万不要装 1.x。

# 构建 C++17 几何加速内核
cmake -S core/cpp_core -B core/cpp_core/build -DCMAKE_BUILD_TYPE=Release
cmake --build core/cpp_core/build --parallel 2
./core/cpp_core/build/test_cpp_core   # Windows 路径为 ./core/cpp_core/build/Release/test_cpp_core.exe
```

Linux 下若用系统包管理器安装 `onnxruntime` / 桌面运行时依赖遇到问题，可参考 CI `.github/workflows/ci.yml` 中列出的 apt 包与 pip 列表（CI 已实测通过）。

### 7.3 配置图像引擎与 MOSS 密钥

**支持的上游与优先级**：`core/image_gen/router.py` 默认识别顺序为 `comfyui`（本地 ComfyUI）> `sd_webui`（本地 WebUI）> **`moss`（内置默认云端）** > `seedream`（火山 ARK，`ARK_API_KEY`）> `sensenova`（商汤，`SENSENOVA_API_KEY`）> `openai`（兼容端点，`OPENAI_API_KEY`）。`local_placeholder` 仅用于离线测试兜底，不进正常自动优先级。设环境变量 `LIVE2D_LOCAL_ONLY=1` 可限制为纯本地模式。

**在原生工作台里保存你自己的 MOSS Key（推荐）：**
1. 打开工作台，点击首页工具栏 **`设置`**（或按 **`Ctrl + ,`**）打开设置窗口，选择 **`引擎与密钥`** 子标签。
2. 在 **`生图引擎与密钥保险库（本地加密落盘）`** 卡片找到 **`MOSS API Key（内置默认生图）`** 输入框，粘贴你的密钥。输入框默认密码掩码（勾选 `明文显示密钥` 可核对），**留空保存表示沿用保险库原密钥不覆盖**。
3. 如有自建中转或指定模型，可选填 **`MOSS 接口地址（可选，留空用官方默认）`**（填 `https://api.moss.cn` 或完整的 `https://api.moss.cn/v1/images/generations` 均可，自动归一）与 **`MOSS 模型（可选，默认 moss-image-sft-1.0）`**。公网接口强制要求 `https://`。
4. 点击 **`保存 MOSS 配置与 Key`**（或 `保存全部设置`）加密写入本机保险库。
5. **免费测试 vs 付费出图（防误扣费）**：
   - 点 **`测试 MOSS（免费检查）`** 默认只做本地配置检查、**0 积分消耗**（返回 `charged_credits: 0`），即使密钥有效也不会发起真实生图。
   - 只有主动勾选 **`付费真实生图测试（约消耗 4 积分）`** 后，按钮才会变成 `测试 MOSS（付费出图）` 并真正调用生图接口（具体积分以 `core/image_gen/moss.py` 的 `quote()` 和尺寸为准）。
6. 也可以通过环境变量 `MOSS_API_KEY` 注入（便于服务器或 CLI 批处理），不要写进代码或提交到仓库。

### 7.4 快速上手：五条已实测或逐字核对过的命令

下面的命令都使用仓库自带素材，**第 1–4 条完全不需要任何云端 API Key**：

**① 一键分层 + Clipper2 精修 + 导出分层 PSD（零 Key，立即可跑）**
```bash
PYTHONPATH=. python scripts/studio_segment_52.py \
  --image docs/assets/demos/atelier-courier.svg \
  --output ./out/quickstart_layers \
  --mode auto --boundary-refine clipper --export-psd
# 换成你自己的立绘：把 --image 换成你的 PNG/JPG/WebP 路径即可
```
产物在 `./out/quickstart_layers/`：`layers/*.png`、`.psd`、`layers.json`、`hierarchy.json` 等。

**② 一键构建完整模型包（网格/变形器/物理/动作/表情/验收报告，零 Key）**
```bash
# 先用项目自带 SVG 渲出一张测试立绘（也可直接用你自己的 PNG）
python -c "from core.segment_engine.svg_source import Artwork; Artwork.read('docs/assets/demos/atelier-courier.svg').render().save('/tmp/atelier_input.png')"

PYTHONPATH=. python scripts/studio_build_deploy.py build \
  --input /tmp/atelier_input.png \
  --out ./out/quickstart_model \
  --name MyCharacter --check-motion --quiet
```
产物在 `./out/quickstart_model/model/`：贴图图集、`model3.json`、`physics3.json`、`.vtube.json`、28 个 `expressions/*.exp3.json`、9 个 `motions/*.motion3.json`，以及 **`MyCharacter_CUBISM_IMPORT_GUIDE.md`（自动生成的 Cubism 导入指引）**。根目录下的 `build_deploy_report.json` 汇总了所有质量指标与部署阻塞原因。如果你已有现成的分层目录，可以用 `--layers <目录>` 跳过重新分层。

**③ 导入 PSD 并在原生 Rust 2.5D 引擎中做审计与动作渲染（零 Key）**
先编译工作台 `cargo build --release --locked --manifest-path native/studio/Cargo.toml`，然后执行 [3.3 节](#33-原生-25d-实时驱动与动作实测证据-a) 中的 `--import-psd` / `--audit-25d` / `--render-motion` 三条命令即可。

**④ 运行独立桌宠包生成工作流（零 Key，使用已有 PNG 图片）**
```bash
PYTHONPATH=. python -m core.workflow "苍穹邮差测试" \
  --input /tmp/atelier_input.png \
  --output ./out/pet_workflow \
  --deploy-desktop --json
```
**本轮实跑结果（退出码 0，请留意输出的三个字段）**：
- 产物落盘：在 `./out/pet_workflow/pet_packages/live2d_pet/` 生成 `pet_config.json`、`run_pet.py`、`run_pet.bat`、`run_pet.sh` 和 `layers/`；同时产出了完整的中间分层目录与 44 层 `character.psd`。
- **诚实验收字段**：JSON 报告同时给出 `artifact_type: "preparation_bundle"`、`deployment_ready: false`、`runtime_verified: false`，并在 `deployment_blockers` 中列出未通过项（本机实测为：`motion 未被官方内核播放: error: Could not load EGL library` 与 `分层未达到 rig_ready（eyebrow:L、eyebrow:R）`）。
- **这意味着什么**：CLI `--deploy-desktop` 当前生成的是**桌宠预组装包**——骨架、脚本和图层已经打好，但外部宿主完整运行前仍要求分层达到 `rig_ready` 且官方内核动作播放验收通过。它**不会**在条件不满足时骗你说“可直接部署”。如果你只想马上在桌面上养一只会动、能互动的角色，推荐直接使用工作台「`5 桌宠中心`」里的**原生悬浮桌宠**（见 [7.6](#76-桌宠部署两种形态)），它走的是自研 2.5D 引擎，不依赖外部 Cubism 宿主。
- CI 中的 `package-pet` job 也会在 `main` 分支自动运行桌宠包生成并上传 `desktop-pet-package` Artifact。若要从文字提示词生成再打包，去掉 `--input` 并配好生图 Key：`python -m core.workflow "蓝发猫耳少女，白色背景，正面立绘" --provider moss --output ./out/pet --deploy-desktop`。

**⑤ 导入官方 Live2D Cubism Editor 精修（正式商用模型推荐路径）**
1. 在 Cubism Editor 中通过「文件 → 导入 PSD」（不同 Editor 版本菜单措辞略有差异，也可直接把 `.psd` 拖入画布）打开第 ① 步或工作台导出的 `.psd`。
2. 参考模型目录里自动生成的 `<角色名>_CUBISM_IMPORT_GUIDE.md` 和 `cdi3.json` / `layers.json` 检查部件命名、父级分组与标准参数 ID。
3. 在 Editor 内精修发丝与关节网格、调整变形器与物理摆链，最后由 **Cubism Editor** 保存 `.cmo3` 工程并导出官方 `.moc3`。
4. 授权提示：Live2D Cubism Editor 的免费版与 PRO 版对导入层数、网格数量与部分高级功能有不同许可限制，超限时 Editor 会给出提示，请以 Live2D 官方最新许可条款为准。

### 7.5 面部捕捉、语音口型与音色克隆的使用前提

**① 面部捕捉（工作台「4 实时面捕」）**
- 基础包已包含 `face_tracker.exe`（Windows 安装包内）与内置人脸/姿态基础权重。
- 首次开启会请求显式授权（`camera_local_consent`），未授权时程序不会悄悄打开摄像头。
- 进入「4 实时面捕」后点击启动面捕，映射状态会显示连接帧率与参数曲线；画面突然丢失时可用 `tracking_lost` 参数组驱动角色回到安全的静息姿态。
- **诚实边界**：源码与单元测试已覆盖关键点映射、滤波和合规门控，但真人多画风角色、弱光环境与数小时连续直播的稳定性未在本机做完硬件联调（证据 B），正式开播前请自己试播校准。

**② 离线神经 TTS 与语音口型同步**
1. **先下载模型权重（必做，否则离线音色没声音）**：
   ```bash
   # 默认推荐：Kokoro-82M v1.1 多语种 FP32 ONNX（约百 MB 级压缩包，下载到 assets/models/tts/）
   python scripts/download_models.py --model tts

   # 可选轻量中文 Piper 后端
   python scripts/download_models.py --model tts-piper
   ```
2. 在工作台音色/语音面板选择 50 个内置预设之一输入文本合成语音，或把外部音频（WAV 等）交给口型时间线提取器。
3. 口型驱动链路：`extract_lip_sync_timeline` 生成逐帧 `mouth_open` 与 5 元音权重 → 写入语音通道 → 运行时融合器按 `w` 权重接管嘴部所有权（见 [4.5](#45-多通道参数融合嘴部所有权与唇形同步公式)），因此支持嘴型随语音开合、停顿时闭合，也能在普通模型上用 `ParamMouthOpenY` + `ParamMouthForm` 驱动。
4. 想联网使用 Edge-TTS 的用户，必须先在合规设置里手动打开 `allow_network_tts`（默认 `false`）；也可配置本地 VOICEVOX 服务。注意 `edge-tts` 的许可与线上服务条款需自行确认（见 [`docs/audit/THIRD_PARTY_LICENSES.md`](docs/audit/THIRD_PARTY_LICENSES.md)）。

**③ 音色克隆（OpenVoice V2 ONNX）**
```bash
python scripts/download_models.py --model voice-clone
```
下载完成后，在音色克隆面板提供一段清晰、单人声、无背景音乐的参考音频（建议数秒到十几秒干净人声），**勾选权属确认**（确认这是你本人的声音或已取得声音所有者明确授权）再执行转换。克隆在本地 ONNX Runtime 完成，参考音频不上传到外部服务。未勾选授权时后端会拒绝执行（fail-closed）。

### 7.6 桌宠部署（两种形态）

| 形态 | 入口 | 技术底座 | 当前成熟度与边界 |
|---|---|---|---|
| **① 原生内嵌悬浮桌宠**（想马上用推荐这条） | 原生工作台 **`5 桌宠中心`**（`native/studio/src/floating_pet.rs`） | Rust 自研 `LivePreview` 2.5D 渲染 + XPBD 物理，作为独立置顶透明窗口浮在桌面上 | **A（原生实现）**：无边框透明（`decorations(false)` / `transparent(true)`）、窗口置顶切换、鼠标点击穿透开关、拖拽移动、重力下落与软着陆、双击抛物跳跃、摸头互动与气泡对话。不依赖 Cubism Core，不需要外部桌宠软件 |
| **② 独立桌宠包 / 跨宿主桌宠包** | `python -m core.workflow ... --deploy-desktop` 或 `POST /api/deploy/desktop` | 生成 `pet_config.json` + `run_pet` 启动脚本 + 图层文件（外部宿主链涉及 `live2d-py` / 桌面运行时） | **C（部分实现，有前提）**：在官方内核动作播放未通过、缺 GL/EGL 环境或分层 `rig_ready=false` 时，产物明确标注 `preparation_bundle` 且 `deployment_ready=false`；完整宿主运行需要对应系统支持、`live2d-py==0.8.1`、可创建 OpenGL 窗口并通过官方内核验收的模型目录 |

### 7.7 常见问题 FAQ（按踩坑概率排序）

**Q1：为什么 README 写版本 `0.12.4`，我去 Releases 下载却只有 `0.10.13`？**
因为 `0.12.x` 的纯原生单文件全签名发版链是新落地的，还需要维护者配齐代码签名证书与 Ed25519 更新密钥后打正式 tag 才会产出新的 Release。想立刻用 `0.12.4` 纯原生版，请按 [7.1 路径 2](#71-下载与安装三条路径版本新旧如实说明) 下载 `Native Desktop Build` 的 `native-studio-installer` CI Artifact 或自行源码打包。

**Q2：为什么装了 `live2d-py` 还是提示“未安装 live2d-py（执行: pip install live2d-py）”？**
因为你大概率装成了 `live2d-py 1.0.0+`（比如 `1.1.1`），它移除了 `live2d.v3`，导致项目里的 `import live2d.v3` 抛错，被验收脚本统一捕获后打印成“未安装”。请先 `pip uninstall live2d-py`，再执行 `pip install "live2d-py==0.8.1"`。

**Q3：离线 TTS 怎么没声音 / 测试里 TTS 用例被 skip？**
离线神经音色模型**不随基础安装包内置**。执行 `python scripts/download_models.py --model tts` 把 Kokoro ONNX 下载到 `assets/models/tts/` 后再试。本轮我们在未下载该权重的干净环境下跑 CI 测试集时，`test_voice_clone_and_tts.py` 中的 2 个用例就是按设计主动 `skip`（输出原因 `Local Kokoro model not installed`），不是代码崩溃。

**Q4：为什么有时候分出 39 层，有时候是 43、53 或别的数字？“52 槽位”到底是什么意思？**
`52` / `52 槽位` 指的是**语义槽位命名体系的上限与映射规范**，不是“每张图必须产出 52 个图层”。实际层数取决于：① 素材里有没有那些部件（比如没有披风就不会生披风层）；② `--mode` 切分精细度；③ 补切与合并策略（发丝单侧检测、四肢独立/合并）；④ 补全与闭眼/口腔等合成层是否生成。本轮实测同一张原创 SVG 在纯分层导 PSD 入口出 **53 层**，在一体化模型构建入口出 **39 层**，都属正常。

**Q5：导出的模型能直接在 VTube Studio 用吗？能给我 `.cmo3` 吗？**
- 我们导出 `.vtube.json`（VTS 参数与热键映射配置）以及 `model3.json` / `exp3` / `motion3` / `physics3` 模型文件组。
- **但是**：`.cmo3` 是 Live2D Cubism Editor 的专有工程格式，**Pygmalion 不生成 `.cmo3`**；直编的 `.moc3` 是实验性容器，虽然本轮通过了官方 Core 一致性检查，但官方内核动作播放/像素验收仍需你在具备 OpenGL 桌面与 `live2d-py==0.8.1` 的环境里验证通过（`cubism_runtime_ready=true`）后才建议正式挂进 VTube Studio 使用。
- 最稳的官方工作流：把导出的 **PSD** 导入 Cubism Editor，精修保存 `.cmo3` 并由 Editor 导出模型，再加载到 VTube Studio。仓库里早期的 VTS 截图有接缝瑕疵，不代表精修后或当前原生渲染的效果。

**Q6：分层后模型图上看不到衣服里衬、抬手撕开、肘部有缝怎么办？**
这正是 [当前客观限制](#81-当前客观限制诚实清单) 中列出的典型问题：本地无权重 `self_split` 对部分姿态会报 `review_required`；大幅度抬臂的肘部接缝在原生网格下仍有形变误差。处理方法：① 尽量给正面双臂微张、袖身留隙的立绘（可参考 4.7 的提示词规范）；② 在「1 创作与分层」手动检查部件显隐与遮挡关系，必要时修图后重跑；③ 导出 PSD 到 Cubism Editor 手工补画缺失内衬、调整前臂网格分割与蒙皮权重。

**Q7：我的 API Key、摄像头画面、参考音频会上传到你们服务器吗？**
本项目没有自建中继服务器：生图请求只发给你自己配置的图像上游（如 MOSS 官方接口或你本机的 ComfyUI），Key 用本机 Fernet 保险库加密存储、不写明文配置也不进日志；摄像头面捕、离线 TTS 与音色克隆全部在本地进程内运行，除非你主动开启 `allow_network_tts` 使用 Edge-TTS。仓库开源在 GitHub，所有网络调用代码都可以直接审计（另见 `check_native_redlines.py` 对非回环 URL 的红线扫描）。

**Q8：Windows 安装时提示 SmartScreen 或报毒怎么办？**
在配置正式 EV/OV 代码签名证书之前，CI Artifact 或自己本地编译的未签名 exe 很容易触发 SmartScreen。请只使用来自你自己信任的仓库 CI 或自己电脑编译的安装包，核对哈希后选择「仍要运行」。正式 tag Release 链已强制要求 Authenticode 签名预检通过才会出包。

## 8. 当前客观限制、路线图与开源建设

### 8.1 当前客观限制（诚实清单）

我们宁可把短板写在这里，也不希望你装了以后才发现踩雷：

1. **`.moc3` 直编是实验性功能，且默认关闭（C）**
   - 生成的是自研容器而非 Cubism Editor 官方导出文件；不生成 `.cmo3`。
   - 本轮实测它通过了官方 Core 一致性检查，但在无 OpenGL 窗口的环境中无法完成官方内核动作/物理播放与像素验收。默认 CI 也不安装 Cubism Core，所以“CI 全绿 ≠ 官方宿主验收全绿”。
   - 对外正式交付请以 **PSD 导入 Cubism Editor 精修** 或 **原生 2.5D 路线** 为准。
2. **大幅度抬臂的肘部接缝仍有形变缺陷（C）**
   - 本轮用 `--render-motion` 实测 `wave` 动作峰值帧（约第 2.0 s）时，肘部弯曲处出现局部错位缝隙；`studio-graph.json` 的 `review.missing` 也可能报告未稳定识别出细分上下臂槽位。
   - 交付路径已从前臂硬拆改为局部 `ElbowBend` warp（`ParamArmLB/RB`）缓解，但极限角度仍需人工在 PSD/Cubism 层面处理。小角度日常动作、转头、眨眼、表情、口型和物理表现稳定（见 3.3 零翻转实测）。
3. **本地无权重分层在复杂姿态下需要人工复核（C）**
   - 默认不下载可选权重时，`self_split` 依赖边缘、颜色与连通域启发式。本轮 SVG 分层即给出 `review_required: true`（肘部 `gap95`、单侧臂/手、后发分束提示）；`--deploy-desktop` 工作流在同一张 Q 版立绘上还报告了眉毛槽位 `rig_ready` 未达标（`missing_required` 偏高）。
   - 复杂多层大袖、交叉抱臂遮挡、披风缠绕、非正面大透视角度目前无法做到零人工干预。
4. **学习式补全与高级分割依赖可选模型，且有版权/许可前提（B/C）**
   - LaMa、SD1.5 Inpainting、SCHP、SAM2 等权重不在基础包内，需用户在 UI 中阅读并接受各自许可后下载；不同模型权重的使用范围（含商业用途限制）以各自上游许可为准。
   - `pix2gestalt` 学习式补全在仓库中是占位/历史桩代码，**不是可用的生产大模型补全**。
5. **动作与表情是“程序合成模板”，不是生成式 AI 动作模型（A 能力边界明确）**
   - 当前 28 个 `exp3` 表情与 9 个 `motion3` 动作由关键帧曲线模板生成。它不会根据一段视频或一段文字描述自动编排全新的舞蹈动作。
6. **面捕、音色克隆与外部模型对比的验证范围有限（B / D）**
   - 面捕与音色克隆具备完整代码链路、单测与授权门控，但真人长时面捕、跨画风面捕主观精度、克隆音色自然度尚未在本机完成全量硬件/主观实验（B）。
   - 未做同素材 Google banana3 对照实测，不宣称达到或超越其效果（D）。
7. **融合边界治理在极细丝与速度上有取舍（A 已量化）**
   - `clipper` 档把平均 Chamfer 从 `2.730 px` 降到 `0.880 px`，但 2–3px 极细发丝召回略低于 `opencv`（`0.853` vs `0.865`），且边界精修耗时从毫秒级升到几十毫秒级。
8. **工程治理与发版上的未完成项（如实登记）**
   - GUI 框架仍为 `eframe 0.33.3`，未迁移至 0.38。
   - 静态架构依赖方向检查 FF-1 仍有 8 处历史反向依赖基线未清零，CI 中按设计为 **warn-only（产报告不阻断）**，详见 `scripts/lint_architecture.py` 顶部清单。
   - FOSSA 免费计划不会自动批准 AGPL 项目用于某些分发包类型，后台存在已记录的历史 Flagged/Denied 条目，项目按 `docs/license-policy.md` 做人工复核与载体门禁，**不宣称 FOSSA 许可策略扫描“零问题全绿”**。
   - GitHub 最新公开 Release 仍为 `v0.10.13`（无 `pygmalion-stable.json`）；自动更新的代码与签名合约已落地并通过单元测试，但**端到端真机自动升级尚未在正式签名 tag Release 上完成验证（B）**。

### 8.2 项目路线图（不设虚假日期，按完成判据推进）

| 优先级 | 方向 | 当前状态 | 标记为完成的验收判据 |
|---|---|---|---|
| **P0** | 发布首个 `0.12.x` 纯原生全签名正式 Release，打通端到端自动更新 | 代码与签名合约已实现，CI 预检 fail-closed 已就绪（**B**） | 维护者配齐 `PYGMALION_UPDATE_*` 与 `L2D_SIGN_*` 密钥后打出一致版本 tag，从上一正式版安装包一键验签升级成功且 `profile/` 无损 |
| **P0** | 前臂与肘部大角度形变接缝治理 | 局部 warp 交付路径已落地，仍有可见接缝缺陷（**C**） | `wave` / 抬臂压力序列在接缝扫描与原生渲染截图中通过既定空洞/错位阈值，并补充可复现回归样例 |
| **P1** | 官方 Cubism 宿主验收环境自动化与文档纠偏 | 本 README 已按代码现状重写；旧 `docs/ARCHITECTURE.md`、`docs/FAQ.md`、`docs/LIMITATIONS.md`、`docs/ROADMAP.md` 等仍残留部分早期 WebView/浏览器 MediaPipe 时代文字（**C**） | 清理或重写残留旧文档，消除与纯原生 `main` 的口径冲突；提供桌面端一键运行 `live2d-py==0.8.1` 全套 Core 验收的引导 |
| **P1** | 可选模型与本地 TTS 的一体化引导、分层人工复核助手 | 已有下载接口与 CLI（**B**） | 新用户首次使用 TTS / LaMa 时在界面一键跳转到对应许可确认与下载进度页，无需手敲命令 |
| **P2** | 几何感知补全与遮挡拓扑研究升级 | `pix2gestalt` 为占位桩；当前 Amodal 为规则/经典 + 可选 LaMa/SD1.5（**C / D**） | 真实实现自训练或许可清晰的学习式遮挡补全，并用公开基准与人工盲评对比基线后再宣传 |
| **P2** | 动作风格扩展与外部动捕导入 | 当前 9 组关键帧模板（**A**）；文本/视频生成动作未实现（**D**） | 支持导入标准骨骼动画数据并映射到参数轴（先有真实导入链路，再谈生成式动作） |
| **P2** | eframe 0.38 迁移评估与 FF-1 反向依赖清零 | eframe 0.33.3（**A**）；0.38 未迁移（**D**）；FF-1 8 处基线 warn-only（**C**） | 单独分支完成 0.38 API 适配并通过 `cargo test --locked` 与界面回归；FF-1 移除 `\|\| true` 恢复 PR 阻断 |

### 8.3 贡献指南（欢迎第一次提 PR 的你）

这个项目跨 **Rust + Go + Python + C++** 四种语言栈，哪怕你只熟悉其中一种，也可以从文档纠错、测试用例、算法改进或 UI 微调切入。

**① 标准流程**
1. Fork 本仓库并创建你的特性分支（不要直接往 `main` 推大改）。
2. 动手前先读 [`AGENTS.md`](AGENTS.md) 与相关 `docs/algorithms/` 设计文档，明确改动边界与数据契约。
3. 提交 **最小可归因的修改**：一个 PR 集中解决一个问题，不顺手大规模格式化无关文件。
4. 向 `main` 提交 Pull Request，PR 描述里写清：**改了什么、为什么改、证据等级（A/B/C/D）、跑了哪些验证命令及结果、已知未验证部分**。
5. CI 全绿后由维护者审查合并。

**② 提交 PR 前建议本地跑过的检查（与 CI 对齐）**
- **纯原生红线门禁（必过）**：`python3 scripts/check_native_redlines.py`
- **C++ 内核（改了几何时必过）**：`cmake --build core/cpp_core/build --parallel 2 && ./core/cpp_core/build/test_cpp_core`（Windows 为 `Release/test_cpp_core.exe`）
- **Python 测试**：至少跑与你改动相关的测试文件；全量参考 [3.5 节折叠块](#35-性能与测试可复现基线本机实测) 中的 CI 原样 15 项清单。
- **Go 桥接（改了 `api/` 必过）**：
  ```bash
  cd api
  go vet ./...
  GOTOOLCHAIN=auto LIVE2D_TEST_PYTHON="$(command -v python3)" go test -tags nomsgpack ./...
  ```
  > 注意 CI `go-build` 环境已安装 `Pillow numpy requests cryptography` 供真实 Python 桥用例使用；你本地用 `LIVE2D_TEST_PYTHON` 指向的解释器也要装这几个包，否则会像修复前一样报 `ModuleNotFoundError`。
- **Rust 工作台与面捕（改了 `native/` 必过）**：`cargo test --locked --manifest-path native/studio/Cargo.toml`（及 `native/face_tracker` 测试，若有）。桌面环境还可运行 `pygmalion-studio --audit-25d` 做 2.5D 无头验收。
- **许可证载体门禁**：运行 `python scripts/fossa_license_carrier_check.py --fail-on runtime`（精确参数与预期项见 `.github/workflows/ci.yml` 第 99–103 行）。

**③ 项目硬性约定（维护者会据此审查）**
- **诚实标注证据**：改动后请同步更新 `docs/audit/EXECUTION_LOG.md`（记录日期、命令、环境、退出码、数量与产物路径）和 `docs/audit/PROJECT_ISSUES.md` 中相关条目状态。测试通过、静态阅读与真实宿主验证要分开写，禁止把 mock 测试当成宿主验收。
- **绝不提交敏感信息与私货**：
  - 禁止提交 API Key、`.env`、加密保险库私钥、PFX 证书、`L2D_SIGN_*`、Ed25519 私钥或个人数据；
  - 禁止把模型权重二进制直接提交进 git（遵循现有 `.gitignore`，走可选模型下载机制）；
  - 借鉴第三方开源项目前**先看许可证**，把来源、版本与许可写入 `NOTICE` 或 `docs/audit/THIRD_PARTY_LICENSES.md`（例如 GPL-2.0 的 Potrace 只能研究隔离，不能混进生产包）；
  - 新展示图请确认角色素材版权可公开，不确定时优先用项目自绘原创素材（如「苍穹邮差」SVG）或合成测试图。
- **双语文档同步**：修改了功能、参数或安装方式时，请同时更新 [`README.md`](README.md) 与 [`README.en.md`](README.en.md)，保持两节编号与事实一致。
- **架构红线**：不向桌面端引入 WebView / Tauri / 本地 HTML 页面；不引入 Pollinations；涉及摄像头、麦克风、音色克隆、联网语音的功能必须保持默认关闭的显式授权门控。

## 9. 许可证与第三方声明

### 项目自身许可证：AGPL-3.0-only

本项目源码采用 **GNU Affero General Public License v3.0 only（`AGPL-3.0-only`）** 开源，全文见 [`LICENSE`](LICENSE)（`native/studio/Cargo.toml` 中许可证字段同样声明为 `AGPL-3.0-only`）。

这意味着：
- 你可以自由使用、研究、修改和再分发本项目代码，也可以用于商业场景下的内部生产；
- 但如果你修改本项目并通过**网络向用户提供交互服务**（例如搭一个在线“上传立绘自动生成 Live2D”的网站），AGPL **第 13 条**要求你向这些网络用户提供对应修改版源代码的获取方式；
- 闭源商业分发或希望不附带 AGPL 网络开源义务的商业集成，政策背景见仓库的 [`docs/license-policy.md`](docs/license-policy.md)（其中记录了 ADR-001 Rev.5 的“AGPL-3.0 + 商业授权双轨”政策背景）。如需商业授权合作，请通过 GitHub 仓库所有者渠道联系取得书面协议；在未签署书面商业授权前，默认适用 AGPL-3.0-only。

### 代码、运行时与第三方组件许可

代码许可、模型权重许可与商标许可**是三件独立的事**。下表列出关键组件；完整依赖许可核对、误判排除与许可证载体检查详见 [`docs/audit/THIRD_PARTY_LICENSES.md`](docs/audit/THIRD_PARTY_LICENSES.md) 与随安装包分发的 [`NOTICE`](NOTICE)：

| 组件 | 版本 / 来源 | 许可证（已核对口径） | 在本项目中的角色与分发说明 |
|---|---|---|---|
| eframe / egui | `0.33`（锁定 `0.33.3`） | `MIT OR Apache-2.0`（已核对 Cargo.toml `license` 字段） | 原生工作台 UI 框架 |
| Clipper2 | **1.5.4**（vendor 于 `core/cpp_core/third_party/clipper2`） | **BSL-1.0** | 多边形布尔、偏移与拓扑治理；上游 `LICENSE.txt` 原文与署名已保留在库及 `NOTICE` 中，静态链接进 C++ 内核 |
| OpenCV / NumPy / SciPy / Pillow | 见 `requirements.txt` 安全下限 | 各自宽松开源许可（Apache-2.0 / BSD / MIT-CMU 等） | 图像处理与数值计算；SciPy 中存在 LGPL 误判项，项目用载体检查脚本证明对应运行时文件中无该许可证载体 |
| ONNX Runtime | `>=1.31.1`（Linux/macOS）/ `onnxruntime-directml`（Windows） | MIT（另含捆绑第三方代码许可文件） | 本地加载 ISNet / YuNet / Kokoro / OpenVoice 等 `.onnx` 权重 |
| Kokoro-82M v1.1 与 sherpa-onnx | `kokoro-multi-lang-v1_1` FP32 ONNX | Apache-2.0 | 离线神经 TTS（可选下载，不内置权重） |
| Piper（回退后端） | `vits-piper-zh_CN-xiao_ya-medium` 等 | MIT（具体声音模型以发布页条款为准） | 轻量离线 TTS 备选 |
| OpenVoice V2 ONNX | `tone_encoder.onnx` + `tone_converter.onnx` | MIT | 本地音色克隆（可选下载；使用者需自行取得音色权属授权） |
| ISNet / MediaPipe / LaMa / SAM2 / SCHP | 基础包内置部分 + 应用内可选模型 | 基础包与可选模型各自登记（ISNet、MediaPipe、SAM2 为 Apache-2.0，SCHP 为 MIT 等） | 具体每个权重文件的来源 URL、哈希与许可文本以应用下载弹窗确认文本、`NOTICE` 和 `THIRD_PARTY_LICENSES.md` 为准；SAM2 包随附 `LICENSE-SAM2.txt` |
| pygame / pygame-ce 与 edge-tts | 仅桌面宿主验收探针 / 可选联网 TTS | `pygame` 元数据标注 LGPL；`edge-tts` 元数据标注 `LGPL-3.0-only AND MIT`（据 `THIRD_PARTY_LICENSES.md` 核对记录） | 主工作台界面**不依赖 pygame**；pygame 仅在官方内核 OpenGL 探针中用于建立离屏窗口。线上 TTS 还需遵守服务商条款 |
| 研究隔离对照（**不进生产**） | `potracer 0.0.4`（Potrace 移植）、VTracer | Potrace 移植为 **GPL-2.0-or-later**；VTracer 为 `MIT OR Apache-2.0` | 仅允许 `--include-research-backends` 在隔离环境对比；`requirements*.txt`、生产代码与安装包 **0 引用** |

### Live2D / Cubism 专有许可与商标边界（重要）

- 本项目与 Live2D Inc. 没有隶属或官方背书关系。“Live2D”及“Cubism”是 Live2D Inc. 的注册商标或商标，此处仅用于说明兼容工作流。
- **`live2d-py` 的包装代码采用 MIT，但其 wheel 内捆绑的 Live2D Cubism Core 归 Live2D Inc. 所有，适用 Live2D 专有 SDK 许可协议**。当你执行 `pip install live2d-py==0.8.1` 时，你同时接受上游分发者附带的 Cubism Core 许可条款（包括但不限于运行、分发与商业使用限制）。
- **本仓库源码、C++ 内核与原生 Rust 工作台（`native/studio`）不捆绑、不分发 Cubism Core 专有二进制**：原生工作台的 2.5D 驱动（网格、变形器、XPBD 物理、软件光栅与桌宠）是自研实现。官方 Cubism Core 只在你单独安装 `live2d-py` 后用于模型验收探针。
- 使用官方 Cubism Editor 制作或导出的 `.cmo3` / `.moc3` 模型用于商业发布时，还需遵守 Live2D 官方对编辑器与 Cubism SDK 的发布许可规定（如 Publish License 等），请自行查阅 Live2D 官网最新条款。

### 角色样例与 README 配图版权说明

- 仓库 `docs/assets/` 中部分既有展示图（如 Nona 系列展示图与早期样例图）来自项目历史测试样例，其中 `demo_input.png` 等样例素材的**对外二次分发许可尚未完全确认**。这些图片放在仓库里用于展示软件运行效果，**不代表授权你把它们拿去做商业模型、转售素材包或二次公开分发**。
- README 本轮新增在 [`docs/assets/readme/`](docs/assets/readme/) 下的分层、网格、九向转头、表情口型与 GIF 配图，均由项目自绘原创矢量角色「苍穹邮差」（`docs/assets/demos/atelier-courier.svg`）经本仓库当前代码真实生成，或由 `scripts/benchmark_hybrid_layering.py` 的程序合成测试几何生成，无第三方角色形象版权负担。
- 欢迎在社区分享你自己用 Pygmalion Studio 制作的原创角色效果（记得注明哪些是你自己拥有版权的角色素材）。

---

### 深入阅读与项目档案

**算法专题文档（与当前算法实现对应）：**
- [`docs/algorithms/intelligent-layering.md`](docs/algorithms/intelligent-layering.md) — 智能分层、前景门控与 Amodal 遮挡补全
- [`docs/algorithms/mesh-generation.md`](docs/algorithms/mesh-generation.md) — 自适应网格生成与质量约束
- [`docs/algorithms/rigging-and-25d.md`](docs/algorithms/rigging-and-25d.md) — 变形器、解剖绑定与 2.5D 投影
- [`docs/audit/HYBRID_LAYERING_EXPERIMENT.md`](docs/audit/HYBRID_LAYERING_EXPERIMENT.md) — 像素 + 矢量融合分层实验设计与研究隔离记录

**发布、签名与工程审计记录：**
- [`CHANGELOG.md`](CHANGELOG.md) · [`docs/release-notes/current.md`](docs/release-notes/current.md) — 版本变更与当前发版说明
- [`docs/audit/EXECUTION_LOG.md`](docs/audit/EXECUTION_LOG.md) · [`docs/audit/PROJECT_ISSUES.md`](docs/audit/PROJECT_ISSUES.md) — 真实命令执行证据台账与问题状态清单
- [`docs/audit/RELEASE_SIGNING_CONTRACT.md`](docs/audit/RELEASE_SIGNING_CONTRACT.md) · [`docs/audit/THIRD_PARTY_LICENSES.md`](docs/audit/THIRD_PARTY_LICENSES.md) — 发版签名契约与第三方许可台账
- [`AGENTS.md`](AGENTS.md) — 仓库长期研发与证据分级规则

> **文档阅读小提示**：`docs/` 目录下部分历史文档（如 `ARCHITECTURE.md`、`FAQ.md`、`ROADMAP.md`、`LIMITATIONS.md`、`NATIVE_STUDIO.md`）成文于早期浏览器/MediaPipe/WebView 架构向纯原生迁移的过渡期，个别段落仍保留旧接口或已调整工作流的描述。当你发现它们与本 README 冲突时，**以本 README 及当前源码、`AGENTS.md`、`CHANGELOG.md` 为准**（统一清理这些旧文档已列入上方路线图 P1）。

---

<p align="center">
  如果你喜欢这个项目，欢迎点一个 <b>Star</b>、提一个 <b>Issue</b> 或分享你的第一个角色。<br>
  用数学与代码，让平面角色活起来。
</p>
