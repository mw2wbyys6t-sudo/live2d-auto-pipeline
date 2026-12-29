<p align="center">
  <img src="assets/icon/logo_512.png" width="120" alt="Pygmalion Studio">
</p>

<h1 align="center">Pygmalion Studio</h1>

<p align="center">
  <strong>一句话，生成一个会动的 Live2D 角色。</strong><br>
  描述角色 → AI 立绘 → 自动分层 → Live2D 模型 → 导出<br>
  <em>One sentence in, one animated Live2D character out.</em>
</p>

<p align="center">
  <a href="https://github.com/mw2wbyys6t-sudo/live2d-auto-pipeline/releases"><img src="https://img.shields.io/badge/version-0.10.13-ff69b4?style=flat-square" alt="version"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-AGPL--3.0-blue?style=flat-square" alt="license"></a>
  <img src="https://img.shields.io/badge/platform-Windows-0078D4?style=flat-square" alt="platform">
  <img src="https://img.shields.io/badge/Python-3.11+-blue?style=flat-square" alt="python">
  <img src="https://img.shields.io/badge/Go-1.26+-00ADD8?style=flat-square" alt="go">
</p>

<p align="center">
  简体中文（当前） · <a href="#english-version"><strong>English</strong></a> · <a href="#japanese-version"><strong>日本語</strong></a>
</p>

---

## 这是什么

用一句中文描述你想要的角色，它会自动完成：

**生成立绘 → 自动分层 → 绑定骨骼 → 编译 moc3 → 导出模型**

导出的模型可以直接导入 **Live2D Cubism** 或 **VTube Studio**。桌面安装包自带完整运行时，装完即用，无需配置 Python 环境。

## 演示

<p align="center">
  <img src="docs/assets/live2d_demo_v9_full.gif" alt="Pygmalion Studio 完整流程演示：一句话生成可驱动的 Live2D 模型" width="320">
</p>

这段动图来自流水线的真实产物，不是后期合成的宣传片：输入一句角色描述后，系统自动完成 **立绘生成 → 部件分层 → 网格 / 骨骼绑定 → moc3 编译 → 模型打包**。演示循环播放九组自动生成的动作（待机呼吸、点头、环顾、说话、挥手、欢呼、90° 弯肘与跳舞），眨眼、呼吸和摆动来自自动生成的参数、物理与动作配置，导出的模型可直接导入 Live2D Cubism 或 VTube Studio。

> 动图约 5.9 MB，首次打开需要少量加载时间；下方工作台截图展示操作界面。

![工作台界面](docs/assets/screenshots/workbench.png)

## 开发历程

2026 年 9 月从零起步。先跑通自研 moc3 导出与桌面安装包，v0.10.11 起导出的模型在浏览器里真正动起来；v0.10.12 起桌面端由原生宿主接管，自动启动并监管本地核心、校验服务身份、退出时清理子进程，安装后不再需要手动开服务。v0.10.13 起默认入口统一为 Rust 原生工作台，补齐摄像头 / 视频真实帧面捕与录制门禁，修复分层质量缺陷，并完成 Windows 0.10.13 预览验收（Cubism Editor 5.3.02 导入 PSD/CMO3、Steam VTube Studio 播放 MOC3、离线运行时与空目录安装文件逐字节核对，详见 [WINDOWS_013_ACCEPTANCE.md](docs/audit/WINDOWS_013_ACCEPTANCE.md)）。

> 详见 [CHANGELOG.md](CHANGELOG.md)。

## 快速开始

1. 打开 [Releases](https://github.com/mw2wbyys6t-sudo/live2d-auto-pipeline/releases)，下载 `Pygmalion.Studio_0.10.13_x64-setup.exe`
2. 安装后从开始菜单启动
3. 输入一句角色描述，依次完成 **生成 → 分层 → 预览 → 导出**

> 默认安装目录：`%LOCALAPPDATA%\Pygmalion Studio`。旧版名为 `Live2D Master Agent`，升级前请先卸载旧版。
>
> 安装包未签名，首次运行遇到 SmartScreen 提示时选择「更多信息 → 仍要运行」。

命令行体验：

```bash
pip install -r requirements.txt
python -m core.cli generate "蓝发猫耳少女，白色背景，日系赛璐璐风格"
```

## 处理流水线

| 阶段 | 做什么 | 主要实现 |
|---|---|---|
| 1. 生成 | 提示词生成角色立绘，可多候选择优 | `core/image_gen/` |
| 2. 分层 | 把立绘拆成可驱动的部件图层，并做质量门禁 | `core/segment_engine/` |
| 3. 绑定 | 生成网格、骨骼、变形器与物理参数 | `live2d_builder/` |
| 4. 交付 | 编译 moc3、生成 PSD、打包模型与预览 | `live2d_builder/exporter/`、`core/psd/` |

分层后端可以替换：K-means 不依赖额外权重，立即可用；默认的 ISNet 前景 + 颜色启发式需要 ISNet 权重，缺失时降级为颜色启发式（`semantic_hsv_fallback`）而不是中断整个流程；另有仓库自有的 `self_split`（Canny 边缘 + 连通域 + YuNet 几何先验 + 颜色 + 前景掩码）可在显式点名时使用。SAM/SAM2+GroundingDINO 后端已按产品决定移除，传入旧名字会直接得到 `ValueError`，不会被静默换成别的算法。

### 全流程原理图

![全自动工作流总览](docs/assets/diagrams/workflow_overview.svg)

一句话输入后并不是直接“变出模型”，而是经过五个可检查的环节：**生图/预处理 → 自动分层 → 质量门禁 → 自动绑定 → 编译交付**。每个环节都会把结论写入磁盘或结构化 JSON，最后由工作台和发布流程决定是否放行；任何一步失败都会返回明确的阻塞原因，不把“看起来成功”当成交付成功。

### 自动化是怎么实现的

1. **任务入口**：前端调用 `POST /api/generate/character`，Go 服务按客户端任务 ID 做幂等登记，把任务快照写入磁盘；状态按 `queued → running → succeeded / failed` 推进，服务重启会把未完成任务标记为「已中断」，不会假装成功。
2. **流程编排**：Go 侧以 `--json` 模式启动 `core/workflow.py`，由它在单个任务内串起生图、QA、优化、分层、PSD、52 层映射、自动绑定、moc3 编译与校验，每一步的结论都写入结构化 JSON。
3. **降级与门禁**：生图、分层后端都有回退路径（例如 ISNet 权重缺失时退到颜色启发式），但交付结论只认实测证据——`rig_ready`、`quality_ready`、`psd_success` 与官方 Cubism Core 的 `runtime_ready` 任一不达标都会返回具体阻塞原因，而不是「假成功」。
4. **桌面与 CI 自动化**：桌面宿主启动时自动拉起本地核心并校验服务身份，退出时清理进程树；GitHub Actions / CircleCI 自动执行 Python、Go、TypeScript 回归和桌面安装包构建。

> **已经落地的验收记录**（来自仓库审计与 Windows 验收文档，不是口头承诺）：
> - Windows 0.10.13 预览包在空目录静默安装后，29,949 个文件与 `release-manifest.json` / 输入壳逐字节一致；桌面窗口能启动已安装 API。
> - Cubism Editor FREE 5.3.02 可导入 1024×1536 PSD 并保存、重开后保留角色与图层树；Steam VTube Studio 在修正 idle motion 文件名解析后成功加载 MOC3 / model3 并显示姿态变化与眨眼。
> - 该轮记录 Python 测试 396 项 + 4 个子测试通过、Go 包测试通过；离线运行时 20 个必需 import 与 29,947 项资源清单检查通过。
> - 同一份验收也如实记录：10 角色批量处理得到 7 个质量阻断、3 个待复核；摄像头标定与直播未在该轮验收。

## 分层是怎么自动完成的

![自动分层原理图](docs/assets/diagrams/layering_principle.svg)

通俗地说，分层就是“先沿着描线把画面切成一块块，再根据位置和颜色猜它是头发、脸、眼睛还是衣服，最后检查有没有切错”：

1. **找边界**：用 alpha 通道、边框底色或 ISNet 得到角色前景；再用灰度 + 饱和度双通道 Canny 描线作为分割边界，把相邻部件断开。
2. **找锚点**：识别脸框、眼睛、鼻嘴、中轴、下巴与腰线，给每个连通块提供“它在脸内、头上、身体还是四肢”的几何依据。
3. **认部位**：按肤色、发色、浅色衣物、墨线、暖色嘴分开判断；同时限制鼻区和嘴区，避免刘海高光、颈侧发带被误认成五官。
4. **对齐槽位**：把结果映射到 52 个标准槽位（头/发、面部、身体、服装等），补齐左右侧别与前后层序。
5. **遮挡补全与辅助层**：被挡住的区域用 Laplace / Telea 等确定性方法补画；再按规则生成腮红、眼睑、泪痕等辅助层。
6. **质量门禁**：检查必需部件是否齐全、五官是否落在脸内、是否碎片化、是否重复/越界、层序与前景解释率是否合理；通过才交给下一步绑定与导出。

目前可以显式选择的后端有：`self_split`（描线 + 连通域 + 几何锚点 + 颜色规则，不依赖大模型权重）、`isnet`（有前景权重时剪影更干净）、`kmeans`（最轻量的颜色聚类预览）。没有学习式前景权重时，结果会如实标成 `semantic_hsv_fallback`，只用于预览，不会伪装成 `rig_ready`。

![分层、骨架与动作同屏联调截图](docs/audit/evidence/20261216-layering-rerun/page_8778.png)

上图是 2026-12-16 开发过程的真实验收截图（来自 `docs/audit/evidence/20261216-layering-rerun/`）：左侧是合成后的角色、骨架和播放控制，右侧是图层列表与每层绑定的骨骼链。对应的验收 JSON 记录为：可见像素归属率 1.0、轮廓外泄漏 0、拆层/合成 XOR 0、质量门缺陷 0，13/13 项检查 PASS。2026-12-19 的袖子拆层更新后（`docs/audit/evidence/20261219-sleeve-wave/acceptance_ai.json`）记录为 32 层、900×1600 画布、同样 13/13 PASS。

v0.10.13 还修复了 5 条分层的质量误报/缺陷：上下唇聚合为 `mouth`、腮红清除孤立小噪点、浅色衣物不再误并入头发、眼白补底与同侧虹膜不再被判重复/重叠、加鼻区约束避免把刘海高光和发带拼成鼻子碎片。本地完整工作流复跑（`docs/audit/EXECUTION_LOG.md` 2026-12-29 条）得到 46 层、`defect_count=0`、几何质量 `passed`，PSD 正常导出并用 `psd-tools` 回读。

## 自动布点与网格化绑定是怎么做的

![自动布点与网格化绑定原理图](docs/assets/diagrams/rigging_principle.svg)

图层本身只是一张图片，不会自己动。自动绑定分四步：**读取部位名 → 沿轮廓自动布点并三角化 → 生成骨骼/变形器并给顶点分配权重 → 编译动作、物理与 moc3**。转头、眨眼、说话或摆动时，引擎移动的是网格顶点，三角形会把贴图一起带着变形，所以看起来像角色在动。

开发分支留下的真实效果对比（都来自 `docs/audit/evidence/` 的实测产物）：

| 挥手 0° / 45° / 75° 前后对比 | 转头 -22° / 0° / +22° | 眨眼序列 |
|---|---|---|
| ![挥手前后对比](docs/audit/evidence/20261219-sleeve-wave/wave_pose_strip_ai.png) | ![转头对比](docs/audit/evidence/20261218-wave-turn/turn_pose_strip_ai.png) | ![眨眼序列](docs/audit/evidence/20261217-eyelid/blink_strip.png) |

- **挥手**（`20261219-sleeve-wave/arm_pose_after_ai.json`）：袖子拆层并修正肩/肘权重后，肩缝最大 **0.709px**、肘缝最大 **0.927px**、腋下拉伸最大 **0.807px**，各项达标；上图为修改前（上排）与修改后（下排）的 0°/45°/75° 对比。
- **转头**（`20261218-wave-turn/turn_pose_ai.json`）：偏航 -22°/0°/+22° 时颈缝为 **0.075 / 0 / 0.106px**、胸缝 0、眼睛脱出脸部 0、内部空洞 0。
- **眨眼**：重做为真实眼睑闭合序列；验收记录见 `20261217-eyelid/verify.json` 与 `realtime.json`。
- 2026-12-27 的分支审计还记录了：5 个角色 × 42 帧（静止 / 9 方向 / 表情 / 连续转头）总翻转三角 0、PSD 回读 5/5、63 项 Rust 单测与 247 项 Python 回归通过（见 `docs/audit/EXECUTION_LOG.md` 对应条目）。

如实保留的边界：合成方块素材在 75° 抬手时腋下仍有 48–54px 的可见开口（没有真实袖子可拆），挥手动作只对可拆袖子的 AI 素材启用；长后发、领口与极限姿势仍需人工复核，自动绑定是“可用的起点”，不冒充专业精修成品。

## 实时面捕与录制门禁

实时面捕支持摄像头和本地视频两条本地输入链路：Rust 工作台把 `source`、`camera_id`、`video_path`、`video_loop` 传给 Go 的 `POST /api/tracking/start`；视频由 `scripts/face_video_tracker.py` 在本机用 OpenCV（有 YuNet 权重用 YuNet，否则肤色区域兜底）输出与 `face_tracker` 相同的 JSON Lines 协议。没有真实帧时不再生成正弦模拟流；最新帧只有 1 秒有效期，录制按钮仅在存在真实帧时可用，录制中帧流中断会立刻停止并清空缓冲，避免把模拟数据写进动作文件。

2026-12-29 的验证记录：`scripts/test_face_video_tracker.py` 3 项通过、`cargo test --locked --manifest-path native/studio/Cargo.toml` 85 项通过、Go 服务/接口测试通过，本机用视频文件跑通服务端到端面捕并收到真实 `live2d_params` 帧；红线检查 42 个 Rust 文件 / 60 个 Go 文件 0 违规。当前环境没有真实摄像头硬件，摄像头实机采集仍需在带设备的宿主上复验。

## 运行架构

```text
Pygmalion Studio.exe（Rust egui 原生工作台，默认桌面入口）
├── 原生界面：创作与分层 / 绑定 / 动画 / 面捕 / 桌宠 / 批量生产（egui + OpenGL）
├── 本机核心：live2d-api（仅监听回环地址，由原生工作台托管）
│   ├── 业务接口：项目、图层、生产队列、AI 选区/补画、模型导入、导出
│   └── Python 运行时 + 模型：生成、分层、PSD、moc3
└── 兼容入口：旧 Next.js Web 工作台与 Tauri 壳保留源码，用于调试与回退
```

原生工作台在启动时自动拉起随包分发的 `live2d-api`：首次分配回环端口并持久化复用，通过 stdin 传入一次性令牌，校验 `/__desktop/health` 的身份、版本与 PID，退出时按进程树清理核心与子进程；找不到打包核心时回退到 `127.0.0.1:8080` 调试模式。旧 Web 工作台保留为兼容/调试入口，不再作为默认桌面工作台。

![原生桌面工作台与自动化架构](docs/assets/diagrams/native_architecture.svg)

## 核心功能

- **AI 生图**：默认免费 Pollinations，也可配置 Seedream / 商汤 / OpenAI 兼容接口
- **自动分层**：K-means 快速分层，或 ISNet 前景 + 颜色启发式的语义分层（可选自有 `self_split` 部件拆分），并经过质量门禁后才交付
- **自动布点绑定**：为图层生成三角网格、UV、骨骼 / 变形器、顶点权重、物理链与动作曲线
- **真实 Live2D 导出**：自研 moc3 编译器，输出 `.moc3` + 贴图 + `model3.json`
- **Rust 原生工作台**：创作与分层、绑定与网格、动画与曲线、实时面捕、桌宠中心、批量生产集中在一个桌面程序里
- **模型库**：作品命名、分类、筛选，一个作品可保存多个模型
- **本地优先**：断网也能走本地兜底

## 当前状态

| 能力 | 状态 |
|---|---|
| 生成 → 分层 → 导出 | 可用 |
| Rust 原生工作台 | 可用（默认桌面入口；旧 Web / Tauri 壳保留兼容） |
| Live2D moc3 导出 | 可用（已通过官方 Cubism Core 逐像素验收） |
| 桌面安装包 | 可用（自带运行时，装完即用） |
| 桌面宿主托管 | 可用（自动启停核心、身份与版本校验、退出清理） |
| 自动分层与质量门禁 | 多后端可选；无学习式前景权重时如实降级为 `semantic_hsv_fallback`（仅供预览）；2026-12-29 示例复跑 46 层、缺陷 0 |
| 自动布点与绑定 | 可用（可视化验收 13/13 PASS；复杂服装仍需人工精修） |
| 实时面捕 | 摄像头 / 本地视频输入与真实帧录制门禁已接通；本地视频端到端验证通过，摄像头实机采集待带设备环境复验 |
| 图层编辑与撤销 | 可用（图层顺序、显隐、透明度；像素笔刷历史未接入） |
| 批量生产 / 桌宠中心 | 已集成进原生工作台（本地界面、队列与逻辑测试通过；Windows 透明穿透与本地语音实播待宿主复验） |
| 帮助中心 / 邮件反馈 | 可用（工作台内 `F1` 打开） |
| 语义分层 | 需 ISNet 权重，缺失时降级为颜色启发式；K-means 无需权重 |
| 内置语音示例 | 可离线播放（程序合成的原创音频，自然度有限） |
| LLM 对话 / 语音 | 需自备 API Key |

## 导入验证

导出的模型包已在两个真实宿主中导入成功：

| Live2D Cubism 5.3 | VTube Studio |
|---|---|
| ![Live2D Cubism 5.3 导入截图](docs/assets/screenshots/cubism-5.3.png) | ![VTube Studio 导入截图](docs/assets/screenshots/vtube-studio.png) |

> Windows 0.10.13 预览验收记录（[WINDOWS_013_ACCEPTANCE.md](docs/audit/WINDOWS_013_ACCEPTANCE.md)）：Cubism Editor FREE 5.3.02 在标准模式半分辨率预览下导入 1024×1536 PSD，能看到独立的手、袖口、前臂、裙摆和靴子图层；保存为 CMO3 后重开，角色与图层树保留。Steam VTube Studio 首次导入时曾报缺少 idle motion，重建干净模型目录并更新 `vtube.json` 后，宿主按文件名解析到动作，加载后姿态与眨眼正常。该验收只覆盖一个角色，不等于所有画风都已验证。

## 相关开源生态与改进

这个项目建立在 Live2D 与 AI 图像开源生态之上。和同类方案相比，主要改进：

| 相关项目 | 许可 | 借鉴 / 改进 |
|---|---|---|
| live2d-py | MIT（Python 包装层）<br>Cubism Core 为 Live2D 专有 | 用官方 Cubism Core 做逐像素验收；moc3 由本项目自行编译，不依赖 Cubism Editor 导出。随包内置的 Core 二进制不属于 MIT 范围，须遵守 Live2D Cubism SDK Release License |
| pixi-live2d-display | MIT | 借鉴浏览器端 Live2D 播放方式；本项目播放器直接读 `bindings.json` 做逐顶点形变，减少对官方 SDK 的依赖 |
| See-through | Apache-2.0 | 借鉴其「按部位名解析图层」的思路；`l2d_sam_iter2` 后端已于 2026-12-15 按产品决定移除，不再调用也不分发其权重 |
| SAM 2 / GroundingDINO | Apache-2.0 | 曾作为语义分层后端，2026-12-15 按产品决定移除（代码与权重都不再随包、不再调用）；当时在其上做的 19 类部位到 52 层映射、遮挡补全与质量评分等自有部分保留 |
| MediaPipe | Apache-2.0 | 借鉴面捕关键点方案；桌面版改用 Rust + YuNet / ONNX，用户无需安装 Python 或 MediaPipe |
| rembg / ISNet | MIT / 见模型页 | 用于抠图与前景剪影；改为权重直连，避免与 DirectML 版 onnxruntime 冲突 |
| ComfyUI / Stable Diffusion WebUI | GPL-3.0 / AGPL-3.0 | 仅作为可选本地生图后端，通过 HTTP 调用，不做代码链接 |

> 随包分发的第三方组件以 MIT / Apache-2.0 / BSD 为主，也包含弱 copyleft 与带例外的 GNU 运行时：
> `pygame` / `edge-tts`（LGPL，以 import 方式使用）、`scipy` 随附的 libgfortran
> （GPL-3.0-or-later WITH GCC-exception-3.1）与 libquadmath（LGPL-2.1-or-later）。
> `live2d-py` 的 Python 包装层是 MIT，但其内置的 **Live2D Cubism Core 是 Live2D Inc. 的专有软件**，
> 随包分发须遵守 Live2D Cubism SDK Release License。GPL-2.0-only / SSPL / BUSL 等强 copyleft
> 组件不进入安装包。逐项依据与署名见 [docs/license-policy.md](docs/license-policy.md) 与根目录 `NOTICE`。

## 已知限制

- **自动分层仍是当前最大短板**：没有学习式前景权重时，默认 ISNet 会如实降级到 `semantic_hsv_fallback`（仅预览，不满足 `rig_ready`）；分支审计中 52 槽位语义分层在无 GPU / 无权重环境下评级为 C/B，复杂角色、遮挡与细碎部件仍明显弱于成熟商业方案
- 自动绑定是“可用的起点”，还不能替代专业 Live2D 技术师的精修；长后发、领口、极限姿势仍需人工复核
- 合成方块素材在 75° 抬手时腋下仍有 48–54px 可见开口；挥手动作仅对可拆袖子的 AI 素材启用
- 手工拆分、关键帧与网格 / 变形器编辑尚未完整
- 内置语音是程序合成的原创示例，清晰度与自然度有限，不能当作角色配音成品
- 免费出图服务为中等质量，商业级立绘建议配 Seedream；中文提示词效果通常弱于英文
- 浏览器物理为自研近似，尚未与官方内核逐位一致
- 实时面捕的摄像头 / 视频参数链路与真实帧门禁已接通，本地视频端到端验证通过；真实摄像头硬件采集与标定仍需在带设备环境复验
- 安装包体积较大（内置 Python 运行时与模型），且未签名，首次运行会触发 SmartScreen 提示
- Windows 0.10.13 预览验收已完成空目录安装文件逐字节核对、Cubism / VTube Studio 单角色回读与离线运行时检查；摄像头标定、直播、10 角色批量中 7 个质量阻断与 3 个待复核项仍需后续处理
- 项目仍在快速迭代，接口与数据结构可能变化

### 正在改进

- **分层**：复杂立绘下仍会出现部件边界粗糙、相邻部件误并、大图内存占用偏高；2026-12-29 已修复 5 条质量误报/缺陷并清除示例中的鼻子碎片，后续继续提升复杂服装与遮挡场景
- **贴图边缘**：部分宿主里模型边缘会出现白色毛边 / 裂纹（VTube Studio 截图可见），正在处理边缘外扩与透明边缘
- **绑定**：合成素材 75° 肩部开口 48–54px 仍存在（无真实袖子可拆，试过躯干权重带但形变不可接受已回退）；后续评估腋下补片或重画素材
- **物理**：浏览器物理为自研近似，尚未与官方内核逐位一致
- **面部捕捉**：摄像头 / 视频链路和录制门禁已完成，真实摄像头硬件采集待复验
- **宿主复验**：Windows 透明桌宠、本地 TTS 实播、更多画风与多角色宿主回读仍在推进

## 目录结构

```text
api/               Go HTTP 服务：项目、图层、任务、导出、面捕桥接
web/               Next.js 工作台（静态导出后内嵌进 api）
desktop/           Tauri 桌面壳：窗口、托盘、桌宠、运行时管理
core/              Python 主流程：生图、分层、PSD、质量检查
live2d_builder/    网格、骨骼、变形器、物理与 moc3 导出
drivers/           面捕、桌面桌宠、音频等本机适配
native/            Rust / C++ 原生实现（面捕、加速内核）
llm_bridge/        LLM 对话、ASR、TTS 适配
training/          自研分层模型的数据、训练与导出
scripts/           构建、打包、诊断与许可检查脚本
tools/             验收与取证工具（模型、像素、评分）
models/            本地模型权重目录（不含在版本库）
docs/              架构、快速开始、许可、审计记录与验收证据
  assets/diagrams/ 流程 / 分层 / 绑定 / 架构原理图
  audit/evidence/  各开发分支留下的实测 JSON、截图与效果条带
```

## 数据与配置

| 内容 | 位置 |
|---|---|
| 配置、日志、角色数据 | `%APPDATA%\PygmalionStudio` |
| 生成产物 | `文档\PygmalionStudio\output` |
| 程序本体（只读） | 安装目录下的 `app`、`python`、`models` |

需要便携或测试时，可用环境变量 `LIVE2D_DATA_DIR`、`LIVE2D_DOCS_DIR` 覆盖上述目录。

## 从源码运行

前置：Node.js 20+、Go 1.26+、Rust stable、Python 3.12、Inno Setup 6（Windows 打包）。

```bash
# 命令行体验
pip install -r requirements.txt
python -m core.cli

# 仅前端开发
cd web && npm ci && npm run dev

# Windows 一键构建桌面安装包
scripts\build_tauri_release.bat
```

详细步骤见 [docs/QUICKSTART.md](docs/QUICKSTART.md) 与 [docs/DESKTOP.md](docs/DESKTOP.md)。

## 开发与测试

```bash
# 前端：类型检查与生产构建
cd web && npx tsc --noEmit && npm run build

# Go 服务与接口测试
cd api && go test ./...

# Python 主流程回归
python -m pytest

# 统一原生桌面工作台
cargo test --locked --manifest-path native/studio/Cargo.toml
python3 scripts/check_native_redlines.py

# 旧 Tauri 壳（兼容/回退）
cd desktop && cargo test --lib
```

仓库同时提供 GitHub Actions 与 CircleCI 配置，覆盖 Python / Go / TypeScript 三条回归链路，以及桌面安装包构建。

## 开发过程与验收证据

本 README 中的流程说明、效果图和数字都不是凭空生成的，而是从开发分支合并进 `main` 的审计记录与实测产物中整理而来：

| 证据 | 内容 |
|---|---|
| [docs/audit/EXECUTION_LOG.md](docs/audit/EXECUTION_LOG.md) | 分阶段开发记录：分层净化、绑定布点、肩肘枢轴、眨眼、挥手/转头、袖子拆层、统一原生工作台、面捕门禁等 |
| [docs/audit/WINDOWS_013_ACCEPTANCE.md](docs/audit/WINDOWS_013_ACCEPTANCE.md) | Windows 0.10.13 预览验收：Cubism Editor 5.3.02、Steam VTube Studio、396 项 Python 测试 + 4 子测试、29,949 文件逐字节核对、离线运行时与 CPU 局部补画记录 |
| [docs/audit/evidence/20261216-layering-rerun/](docs/audit/evidence/20261216-layering-rerun/) | 分层重跑验收：`acceptance_ai.json`（13/13 PASS、归属率 1.0、泄漏 0、XOR 0）与可视化截图 |
| [docs/audit/evidence/20261217-eyelid/](docs/audit/evidence/20261217-eyelid/) | 眨眼重做：真实眼睑闭合序列、验证 JSON 与实时页面 FPS |
| [docs/audit/evidence/20261218-wave-turn/](docs/audit/evidence/20261218-wave-turn/) | 挥手与转头：姿态前后对比 JSON 与条带图 |
| [docs/audit/evidence/20261219-sleeve-wave/](docs/audit/evidence/20261219-sleeve-wave/) | 袖子拆层最终验收：32 层、13/13 PASS、肩缝/肘缝/腋下达标、10 秒视频报告 |
| [docs/assets/diagrams/](docs/assets/diagrams/) | 本文使用的四张原理示意图（SVG，可对比源码核对标注） |

这些结果主要来自 `codex/studio-production-013`、`feat/native-studio-polish`、`feat/a-grade-core-breakthrough`、`dev/20261219` 等开发分支，均已合并保留在 `main`；本版新增的分层质量修复与依赖验证记录在 `EXECUTION_LOG.md` 的 2026-12-29 条目。

## 常见问题

| 现象 | 处理 |
|---|---|
| 首次启动被 SmartScreen 拦截 | 「更多信息 → 仍要运行」，安装包暂未做代码签名 |
| 提示端口被占用 | 多为已有一个实例在运行，检查托盘图标后重启 |
| 提示缺少核心组件 | 安装目录不完整，重新运行安装包 |
| 免费生图失败或很慢 | 免费服务有限流，换用其他引擎或稍后重试 |
| 分层结果不理想 | 缺 ISNet 权重时会降级为颜色启发式（`semantic_hsv_fallback`）；可在设置中配置本地模型，或显式改用 `self_split` / `kmeans` |
| 想快速找到操作说明 | 工作台内按 `F1` 打开帮助中心 |

## 文档

| 文档 | 内容 |
|---|---|
| [QUICKSTART](docs/QUICKSTART.md) | 最快上手 |
| [USER_GUIDE](docs/USER_GUIDE.md) | 工作台使用说明 |
| [ARCHITECTURE](docs/ARCHITECTURE.md) | 模块与数据流 |
| [LIMITATIONS](docs/LIMITATIONS.md) | 已知局限与规避 |
| [EXECUTION_LOG](docs/audit/EXECUTION_LOG.md) | 分阶段开发记录与实测证据 |
| [WINDOWS_013_ACCEPTANCE](docs/audit/WINDOWS_013_ACCEPTANCE.md) | Windows 0.10.13 预览验收记录 |
| [CHANGELOG](CHANGELOG.md) | 版本变更 |

## 参与贡献

- 提问或报缺陷时，请附上系统版本、复现步骤与相关日志（`%APPDATA%\PygmalionStudio\logs`）
- 提交代码前请先跑通上面「开发与测试」中的检查
- 请勿提交模型权重、训练数据、密钥或个人素材；这类内容由应用内按需下载
- 提交即表示同意以 AGPL-3.0 分发该部分代码

## 致谢

这个项目能跑起来，靠的不是我一个人。

- 感谢 **live2d-py**、**pixi-live2d-display**、**See-through**、**MediaPipe**、**rembg / ISNet** 等开源项目与模型作者，你们的工作构成了这个项目的地基。
- 感谢 **ComfyUI**、**Stable Diffusion WebUI** 与各类生图模型社区，为本地生图提供了可选路径。
- 感谢所有提交 issue、帮忙试装安装包、反馈模型效果的朋友；每一条反馈最后都变成了版本记录里的一行。
- 也感谢每一个愿意用一句话描述自己角色的人 —— 这是这个项目存在的理由。

> 反馈渠道：软件内「帮助 → 邮件反馈」，或在本仓库提交 issue。

## 许可证

本项目采用 **AGPL-3.0 + 商业授权** 双轨：

- 个人 / 开源使用：遵循 [AGPL-3.0](LICENSE)
- 商业闭源分发：需单独获得商业授权

第三方依赖以宽松许可为主，另有 LGPL 与带 GCC 例外的 GNU 运行时；`live2d-py` 内置的
Live2D Cubism Core 为 Live2D Inc. 专有软件。逐项许可、载体与分发义务见
[docs/license-policy.md](docs/license-policy.md) 与根目录 `NOTICE`。

---

<a id="english-version"></a>

<details>
<summary><strong>English</strong> — click to expand / 点击展开英文版</summary>

## What It Is

Describe the character you want in one sentence; the pipeline runs the rest:

**Illustration → automatic layering → rigging → moc3 compilation → model export**

Exported models can be imported directly into **Live2D Cubism** or **VTube Studio**. The desktop installer bundles the full runtime, so it works right after installation with no Python setup.

## Demo

<p align="center">
  <img src="docs/assets/live2d_demo_v9_full.gif" alt="Pygmalion Studio end-to-end demo: one sentence to a rigged Live2D model" width="320">
</p>

This animation is real pipeline output, not a composited promo: after one character description, the system runs **illustration generation → part layering → mesh / bone rigging → moc3 compilation → model packaging**. The clip loops through nine generated motions (idle breathing, nod, look, talk, wave, cheer, 90° elbow flex and dance); blinking, breathing and sway come from the generated parameters, physics and motion configuration, and the exported model loads directly into Live2D Cubism or VTube Studio.

> The GIF is about 5.9 MB, so the first load takes a moment; the workbench screenshot below shows the UI.

![Workbench](docs/assets/screenshots/workbench.png)

## Project History

Started from scratch in September 2026. The custom moc3 exporter and the desktop installer came first; since v0.10.11 exported models actually animate in the browser. From v0.10.12 the desktop build is supervised by a native host that starts and monitors the local core, verifies service identity and cleans up child processes on exit, so no service has to be started by hand. From v0.10.13 the default entry is the unified Rust native workbench, camera/video face capture uses real frames with a recording gate, five layering quality defects were fixed, and a Windows 0.10.13 preview acceptance was recorded (Cubism Editor 5.3.02 PSD/CMO3 import, Steam VTube Studio MOC3 playback, offline runtime and byte-for-byte clean-directory install check — see [WINDOWS_013_ACCEPTANCE.md](docs/audit/WINDOWS_013_ACCEPTANCE.md)).

> See [CHANGELOG.md](CHANGELOG.md).

## Quick Start

1. Open [Releases](https://github.com/mw2wbyys6t-sudo/live2d-auto-pipeline/releases) and download `Pygmalion.Studio_0.10.13_x64-setup.exe`
2. Install, then launch from the Start menu
3. Type one character description and go through **Generate → Layer → Preview → Export**

> Default install location: `%LOCALAPPDATA%\Pygmalion Studio`. The previous product name was `Live2D Master Agent`; uninstall the old version before upgrading.
>
> The installer is not code-signed. On the SmartScreen prompt, choose "More info → Run anyway".

Command line:

```bash
pip install -r requirements.txt
python -m core.cli generate "blue-haired catgirl, white background, anime cel shading"
```

## Pipeline

| Stage | What happens | Main code |
|---|---|---|
| 1. Generate | Turn a prompt into character illustrations, with optional multi-candidate selection | `core/image_gen/` |
| 2. Layer | Split the illustration into riggable parts, then apply a quality gate | `core/segment_engine/` |
| 3. Rig | Build meshes, bones, deformers and physics parameters | `live2d_builder/` |
| 4. Deliver | Compile moc3, produce PSD, pack the model and preview | `live2d_builder/exporter/`, `core/psd/` |

Layering backends are interchangeable: K-means needs no extra weights; the default ISNet foreground + colour heuristics needs the ISNet weights and degrades to colour heuristics (`semantic_hsv_fallback`) instead of stopping the pipeline when they are missing; the repo-owned `self_split` (Canny edges + connected components + YuNet geometric priors + colour + foreground mask) is available when explicitly selected. The SAM/SAM2+GroundingDINO backends were removed by product decision — passing an old name raises `ValueError` instead of silently switching to another algorithm.

### Workflow and principle diagrams

![End-to-end workflow overview](docs/assets/diagrams/workflow_overview.svg)

One prompt goes through five checkable stages: **generate/preprocess → automatic layering → quality gate → auto-rigging → compile & deliver**. Each stage writes structured results to disk; failures return a concrete blocker instead of a false success.

**Automatic layering** ([detailed Chinese notes with evidence links above](#分层是怎么自动完成的)) finds the foreground and ink edges, detects face/body anchors, classifies connected regions by material and position (skin, hair, light clothing, ink, warm mouth), maps them to 52 standard slots, fills occluded areas, then runs a quality gate. If no learned foreground weights are available, the result is honestly marked `semantic_hsv_fallback` (preview only, not `rig_ready`).

![Layering principle](docs/assets/diagrams/layering_principle.svg)

**Auto-rigging** ([detailed Chinese notes above](#自动布点与网格化绑定是怎么做的)) builds a triangulated mesh with UVs, bones/deformers, vertex weights, physics chains and motion curves; moving vertices deforms the texture triangles. Measured results from the development branches (`docs/audit/evidence/`): 13/13 visual acceptance checks PASS, wave shoulder seam max 0.709px / elbow seam max 0.927px on the AI asset, head turn neck gap ≤0.106px with 0 eyes outside the face and 0 interior holes.

![Rigging principle](docs/assets/diagrams/rigging_principle.svg)

| Wave 0° / 45° / 75° before vs after | Head turn -22° / 0° / +22° | Blink sequence |
|---|---|---|
| ![Wave comparison](docs/audit/evidence/20261219-sleeve-wave/wave_pose_strip_ai.png) | ![Turn comparison](docs/audit/evidence/20261218-wave-turn/turn_pose_strip_ai.png) | ![Blink sequence](docs/audit/evidence/20261217-eyelid/blink_strip.png) |

Honest limits: the synthetic block character still has a 48–54px visible armpit opening at 75° raising (no real sleeve to split); wave is enabled only for the AI asset with split sleeves, and long hair, collars and extreme poses still need manual review.

### How the automation works

1. **Task entry**: the UI calls `POST /api/generate/character`; the Go service registers an idempotent task by client task ID and persists a snapshot to disk. State moves through `queued → running → succeeded / failed`, and unfinished tasks are marked "interrupted" after a service restart instead of being reported as successful.
2. **Orchestration**: the Go side launches `core/workflow.py` in `--json` mode. It chains generation, QA, optimisation, layering, PSD, 52-layer mapping, auto-rigging, moc3 compilation and validation inside one task, writing each step's result into a structured JSON document.
3. **Fallbacks and gates**: generation and layering backends have fallback paths (for example ISNet degrades to colour heuristics when weights are missing), but delivery only accepts measured evidence — any failure of `rig_ready`, `quality_ready`, `psd_success` or the official Cubism Core `runtime_ready` returns a concrete blocker instead of a false success.
4. **Desktop and CI automation**: the desktop host starts the local core on launch, verifies service identity and cleans up the process tree on exit; GitHub Actions / CircleCI run Python, Go and TypeScript regressions plus the desktop installer build.

> **Recorded acceptance (from repository audit docs, not claims):** the Windows 0.10.13 preview package installed silently into an empty directory matched all 29,949 files byte-for-byte against the manifests; Cubism Editor FREE 5.3.02 imported the 1024×1536 PSD and persisted a reopened CMO3; Steam VTube Studio played the MOC3/model3 after the idle-motion filename resolution fix; the Python suite recorded 396 tests plus 4 subtests and Go packages passed; the offline runtime passed 20 required imports and a 29,947-resource inventory check. The same record notes a 10-character batch with 7 quality blocks and 3 awaiting review; camera calibration and live broadcasting were not exercised.

## Runtime Architecture

```text
Pygmalion Studio.exe (Rust egui native workbench, default desktop entry)
├── Native UI: Create & Layers / Rig / Motion / Face Track / Pet Center / Production (egui + OpenGL)
├── Local core: live2d-api (loopback only, supervised by the native workbench)
│   ├── Business API: projects, layers, production queue, AI select/inpaint, model import, export
│   └── Python runtime + models: generation, layering, PSD, moc3
└── Compatibility: legacy Next.js web workbench and Tauri shell sources retained for debugging and fallback
```

The native workbench launches the bundled `live2d-api` on startup: it reserves and reuses a loopback port, passes a one-time token via stdin, verifies the identity, version and PID at `/__desktop/health`, and cleans up the core and its child processes on exit. When no bundled core is present it falls back to a `127.0.0.1:8080` debug session. The legacy web workbench is kept for compatibility and debugging, not as the default entry.

## Core Features

- **AI image generation**: free Pollinations by default; Seedream / SenseTime / OpenAI-compatible endpoints are configurable
- **Automatic layering**: fast K-means layering, or ISNet foreground + colour-heuristic semantic layering (with the repo-owned `self_split` splitter as an option)
- **Real Live2D export**: custom moc3 compiler producing `.moc3` + textures + `model3.json`
- **Single-page workbench**: generate, layer, preview and export in one place
- **Model library**: naming, categories and filtering; one work can hold several models
- **Local first**: offline fallbacks still work without a network

## Current Status

| Capability | Status |
|---|---|
| Generate → layer → export | Available |
| Live2D moc3 export | Available (pixel-level acceptance against official Cubism Core) |
| Desktop installer | Available (bundled runtime, ready after install) |
| Desktop host supervision | Available (auto start/stop, identity and version checks, exit cleanup) |
| Native Rust workbench | Available (default desktop entry; legacy web/Tauri retained for compatibility) |
| Automatic layering + quality gate | Multiple backends; without learned foreground weights it honestly degrades to `semantic_hsv_fallback` (preview only); a local v0.10.13 workflow rerun gave 46 layers and 0 defects |
| Auto mesh & rigging | Available (13/13 visual acceptance checks PASS; complex clothing still needs manual polish) |
| Face capture | Camera/video input and real-frame recording gate wired; local video end-to-end verified; physical camera capture needs hardware retest |
| Layer editing and undo | Available (order, visibility, opacity; pixel brush history not wired yet) |
| Batch production / pet centre | Integrated into the native workbench (local UI, queue and logic tests pass; Windows click-through and local TTS playback need host retest) |
| Help centre / email feedback | Available (press `F1` in the workbench) |
| Semantic layering | Needs the ISNet weights; downgrades to colour heuristics when missing. K-means needs no weights |
| Built-in voice sample | Plays offline (original synthesised audio, limited naturalness) |
| LLM chat / voice | Bring your own API key |

## Host Import Verification

Exported model packages have been imported successfully into two real hosts:

| Live2D Cubism 5.3 | VTube Studio |
|---|---|
| ![Cubism 5.3 import](docs/assets/screenshots/cubism-5.3.png) | ![VTube Studio import](docs/assets/screenshots/vtube-studio.png) |

> Windows 0.10.13 preview acceptance ([WINDOWS_013_ACCEPTANCE.md](docs/audit/WINDOWS_013_ACCEPTANCE.md)): Cubism Editor FREE 5.3.02 imported the 1024×1536 PSD with separate hand/cuff/forearm/skirt/boot layers and persisted a reopened CMO3. Steam VTube Studio initially reported a missing idle motion, then loaded the motion by filename after a clean model folder and regenerated `vtube.json`, showing changing posture and blinking. This covered one character only and does not certify every art style.

## Related Open Source and Improvements

This project builds on the Live2D and AI image open-source ecosystem. Compared with similar approaches:

| Project | License | Borrowed / Improved |
|---|---|---|
| live2d-py | MIT (Python wrapper)<br>Cubism Core is proprietary | Official Cubism Core used for pixel-level acceptance; moc3 is compiled by this project instead of exported from Cubism Editor. The bundled Core binary is outside MIT and requires the Live2D Cubism SDK Release License |
| pixi-live2d-display | MIT | Browser-side Live2D playback approach; this project's player reads `bindings.json` and deforms vertices directly, reducing reliance on the official SDK |
| See-through | Apache-2.0 | Part-parsing ideas (naming layers after body parts); the `l2d_sam_iter2` backend was removed by product decision on 2026-12-15 — neither called nor shipped |
| SAM 2 / GroundingDINO | Apache-2.0 | Former semantic layering backend, removed by product decision on 2026-12-15 (code and weights no longer called or shipped); the repo-owned 19-class to 52-layer mapping, occlusion fill and quality scoring remain |
| MediaPipe | Apache-2.0 | Face-tracking landmark approach; the desktop build uses Rust + YuNet / ONNX so users need no Python or MediaPipe |
| rembg / ISNet | MIT / see model page | Matting and foreground silhouette; weights are loaded directly to avoid conflicts with the DirectML onnxruntime |
| ComfyUI / Stable Diffusion WebUI | GPL-3.0 / AGPL-3.0 | Optional local generation backends called over HTTP, with no code linking |

> Third-party components shipped with the installer are mostly MIT / Apache-2.0 / BSD, plus weak copyleft
> and GNU runtimes with exceptions: `pygame` / `edge-tts` (LGPL, used via import), libgfortran bundled with
> `scipy` (GPL-3.0-or-later WITH GCC-exception-3.1) and libquadmath (LGPL-2.1-or-later).
> The `live2d-py` Python wrapper is MIT, but the **Live2D Cubism Core** inside it is proprietary software of
> Live2D Inc. and distribution must follow the Live2D Cubism SDK Release License. Strong copyleft components
> such as GPL-2.0-only / SSPL / BUSL are excluded from the installer. Per-item evidence and attribution are in
> [docs/license-policy.md](docs/license-policy.md) and the root `NOTICE`.

## Known Limitations

- **Automatic layering is still the weakest link**: without learned foreground weights the default ISNet path honestly degrades to `semantic_hsv_fallback` (preview only, not `rig_ready`); the branch audit rates 52-slot semantic layering C/B in a no-GPU/no-weight environment, and complex characters, occlusion and small parts remain far behind mature commercial solutions
- Auto-rigging is a usable starting point, not a replacement for a professional Live2D rigger; long hair, collars and extreme poses still need manual review
- The synthetic block character keeps a 48–54px visible armpit opening at 75° raising; wave is enabled only for the AI asset with split sleeves
- Manual splitting, keyframes and mesh / deformer editing are not complete yet
- The built-in voice is an original synthesised sample; its clarity and naturalness are limited and it is not production voice acting
- The free generation service produces medium quality; use Seedream for commercial-grade artwork. Chinese prompts usually perform worse than English ones
- Browser physics is an in-house approximation, not yet bit-identical to the official runtime
- Camera/video face-capture parameters and the real-frame gate are wired, and local video end-to-end verification passed; physical camera capture and calibration still need device verification
- The installer is large (bundled Python runtime and models) and not code-signed, so the first launch triggers SmartScreen
- Windows 0.10.13 preview acceptance covered clean-directory install byte checks, one-character Cubism/VTube readback and offline runtime checks; camera calibration, live broadcasting and the 10-character batch's 7 quality blocks / 3 pending reviews remain open
- The project iterates quickly; interfaces and data structures may change

### Work in Progress

- **Layering**: complex illustrations still show rough part boundaries, merged neighbours and high memory use on large images; v0.10.13 fixed five quality false positives/defects and removed stray nose fragments, with further work ongoing for complex clothes and occlusion
- **Texture edges**: some hosts show white fringing / seams on model edges (visible in the VTube Studio screenshot); edge dilation and transparent borders are being addressed
- **Rigging**: the 48–54px shoulder opening on the synthetic asset at 75° remains (a torso-weight prototype was rejected for unacceptable deformation); gusset synthesis or redrawn assets are under evaluation
- **Physics**: browser physics is an in-house approximation, not yet bit-identical to the official runtime
- **Face capture**: camera/video pipeline and recording gate are done; physical camera capture needs hardware retest
- **Host checks**: Windows click-through pet, local TTS playback and more art styles / multi-character host readback are still in progress

## Repository Layout

```text
api/               Go HTTP service: projects, layers, tasks, export, face-capture bridge
web/               Next.js workbench (static export embedded into api)
desktop/           Tauri shell: windows, tray, pet, runtime management
core/              Python pipeline: generation, layering, PSD, quality checks
live2d_builder/    Meshes, bones, deformers, physics and moc3 export
drivers/           Local adapters: face capture, desktop pet, audio
native/            Rust / C++ native implementations (face capture, hot loops)
llm_bridge/        LLM chat, ASR and TTS adapters
training/          Data, training and export for the in-house layering model
scripts/           Build, packaging, diagnostics and license checks
tools/             Acceptance and evidence tooling (models, pixels, scoring)
models/            Local model weights (not tracked in the repository)
docs/              Architecture, quick start, license policy, audit records and acceptance evidence
  assets/diagrams/ Principle diagrams for workflow / layering / rigging / architecture
  audit/evidence/  Measured JSON, screenshots and pose strips left by development branches
```

## Development Process and Evidence

The workflow descriptions, diagrams and numbers in this README are compiled from audit records and measured artifacts merged into `main` from development branches, not invented:

- [docs/audit/EXECUTION_LOG.md](docs/audit/EXECUTION_LOG.md) — staged development log (layering cleanup, mesh placement, shoulder/elbow pivots, blinking, wave/turn, sleeve split, unified native workbench, face-capture gate, v0.10.13 layering fixes)
- [docs/audit/WINDOWS_013_ACCEPTANCE.md](docs/audit/WINDOWS_013_ACCEPTANCE.md) — Windows 0.10.13 preview acceptance
- [docs/audit/evidence/](docs/audit/evidence/) — acceptance JSON and real effect strips from `codex/studio-production-013`, `feat/native-studio-polish`, `feat/a-grade-core-breakthrough`, `dev/20261219`

## Data and Configuration

| Content | Location |
|---|---|
| Config, logs, character data | `%APPDATA%\PygmalionStudio` |
| Generated artifacts | `Documents\PygmalionStudio\output` |
| Read-only program files | `app`, `python`, `models` under the install directory |

For portable or test setups, override these roots with the `LIVE2D_DATA_DIR` and `LIVE2D_DOCS_DIR` environment variables.

## Run From Source

Prerequisites: Node.js 20+, Go 1.26+, Rust stable, Python 3.12, Inno Setup 6 (Windows packaging).

```bash
# Command line
pip install -r requirements.txt
python -m core.cli

# Frontend-only development
cd web && npm ci && npm run dev

# One-command Windows desktop installer build
scripts\build_tauri_release.bat
```

Details: [docs/QUICKSTART.md](docs/QUICKSTART.md) and [docs/DESKTOP.md](docs/DESKTOP.md).

## Development and Testing

```bash
# Frontend: type check and production build
cd web && npx tsc --noEmit && npm run build

# Go service and API tests
cd api && go test ./...

# Python pipeline regression
python -m pytest

# Unified native desktop workbench
cargo test --locked --manifest-path native/studio/Cargo.toml
python3 scripts/check_native_redlines.py

# Legacy Tauri shell (compatibility/fallback)
cd desktop && cargo test --lib
```

The repository ships both GitHub Actions and CircleCI configurations covering Python, Go and TypeScript regressions, plus the desktop installer build.

## Troubleshooting

| Symptom | What to do |
|---|---|
| SmartScreen blocks the first launch | Choose "More info → Run anyway"; the installer is not code-signed yet |
| The port is reported as occupied | Usually an existing instance is running; check the tray icon and restart |
| The core component is missing | The install directory is incomplete; run the installer again |
| Free generation fails or is slow | The free service is rate limited; switch engine or retry later |
| Layering quality is poor | Semantic layering falls back to K-means without weights; configure local models in settings |
| Need usage help quickly | Press `F1` inside the workbench to open the help centre |

## Documentation

| Document | Content |
|---|---|
| [QUICKSTART](docs/QUICKSTART.md) | Fastest path to a first result |
| [USER_GUIDE](docs/USER_GUIDE.md) | Workbench usage |
| [ARCHITECTURE](docs/ARCHITECTURE.md) | Modules and data flow |
| [LIMITATIONS](docs/LIMITATIONS.md) | Known limits and workarounds |
| [CHANGELOG](CHANGELOG.md) | Version history |

## Contributing

- When filing an issue, include OS version, reproduction steps and relevant logs (`%APPDATA%\PygmalionStudio\logs`)
- Run the checks in "Development and Testing" before opening a pull request
- Do not commit model weights, training data, secrets or personal assets; those are downloaded on demand inside the app
- Contributions are distributed under AGPL-3.0

## Acknowledgements

This project does not run on one person alone.

- Thanks to **live2d-py**, **pixi-live2d-display**, **See-through**, **MediaPipe**, **rembg / ISNet** and the model authors behind them — your work is the foundation of this project.
- Thanks to **ComfyUI**, **Stable Diffusion WebUI** and the generation-model communities for providing optional local paths.
- Thanks to everyone who filed issues, test-installed the package or reported model quality; every piece of feedback ended up as a line in the version history.
- And thanks to everyone willing to describe their own character in a single sentence — that is the reason this project exists.

> Feedback: use "Help → Email feedback" inside the app, or open an issue in this repository.

## License

This project is dual-licensed: **AGPL-3.0 plus a commercial license**.

- Personal / open-source use: follow [AGPL-3.0](LICENSE)
- Commercial closed-source distribution: a separate commercial license is required

Third-party dependencies are mostly permissive, with LGPL and GNU runtimes under exceptions; the
Live2D Cubism Core bundled in `live2d-py` is proprietary software of Live2D Inc. Per-item licenses,
carriers and distribution obligations are documented in
[docs/license-policy.md](docs/license-policy.md) and the root `NOTICE`.

</details>

---

<a id="japanese-version"></a>

<details>
<summary><strong>日本語</strong> — クリックで展開</summary>

## これは何か

キャラクターを一文で説明すると、あとは自動で進みます：

**イラスト生成 → 自動レイヤー分割 → リギング → moc3 コンパイル → モデル書き出し**

書き出したモデルは **Live2D Cubism** や **VTube Studio** にそのまま読み込めます。デスクトップ版インストーラーは実行環境を同梱しているため、インストール直後から使え、Python の設定は不要です。

## デモ

<p align="center">
  <img src="docs/assets/live2d_demo_v9_full.gif" alt="Pygmalion Studio 全工程デモ：一文から可動 Live2D モデルまで" width="320">
</p>

このアニメーションはパイプラインの実出力であり、合成したプロモーション映像ではありません。キャラクターの説明を一文入力すると、**立ち絵生成 → パーツ分割 → メッシュ / ボーンリギング → moc3 コンパイル → モデル梱包** が自動で進みます。デモは自動作成された 9 種類のモーション（待機呼吸、うなずき、見回し、会話、手振り、歓声、90° の肘曲げ、ダンス）を順に再生し、まばたき・呼吸・揺れは自動生成されたパラメータ・物理・モーション設定によるものです。書き出したモデルは Live2D Cubism や VTube Studio にそのまま読み込めます。

> GIF は約 5.9 MB のため、初回表示に少し時間がかかります。下の作業台スクリーンショットは操作画面です。

![作業台](docs/assets/screenshots/workbench.png)

## 開発の歩み

2026 年 9 月にゼロから開始。自作 moc3 エクスポーターとデスクトップ版インストーラーを先に仕上げ、v0.10.11 から書き出したモデルがブラウザ上で実際に動くようになりました。v0.10.12 からはデスクトップ版をネイティブホストが管理し、ローカルコアの自動起動と監視、サービス同一性の検証、終了時の子プロセス整理を行うため、手動でのサービス起動は不要です。v0.10.13 からは既定の入口を Rust ネイティブ作業台に統一し、カメラ / 動画の実フレーム顔キャプチャと録画ゲート、5 件のレイヤー品質欠陥修正を行い、Windows 0.10.13 プレビュー検収（Cubism Editor 5.3.02 の PSD/CMO3 読み込み、Steam VTube Studio の MOC3 再生、オフラインランタイムと空ディレクトリへのインストール全ファイル突合）を記録しました（[WINDOWS_013_ACCEPTANCE.md](docs/audit/WINDOWS_013_ACCEPTANCE.md)）。

> 詳細は [CHANGELOG.md](CHANGELOG.md) を参照してください。

## クイックスタート

1. [Releases](https://github.com/mw2wbyys6t-sudo/live2d-auto-pipeline/releases) を開き `Pygmalion.Studio_0.10.13_x64-setup.exe` をダウンロード
2. インストール後、スタートメニューから起動
3. キャラクターの説明を入力し、**生成 → レイヤー → プレビュー → 書き出し** の順に進める

> 既定のインストール先：`%LOCALAPPDATA%\Pygmalion Studio`。旧製品名は `Live2D Master Agent` です。アップグレード前に旧版をアンインストールしてください。
>
> インストーラーはコード署名されていません。初回起動時の SmartScreen では「詳細情報 → 実行」を選択してください。

コマンドラインでの実行：

```bash
pip install -r requirements.txt
python -m core.cli generate "青髪の猫耳少女、白背景、アニメ調セルシェーディング"
```

## 処理パイプライン

| 段階 | 内容 | 主な実装 |
|---|---|---|
| 1. 生成 | プロンプトからキャラクターの立ち絵を生成（複数候補の選択可） | `core/image_gen/` |
| 2. レイヤー分割 | 立ち絵を可動パーツに分割し、品質ゲートを適用 | `core/segment_engine/` |
| 3. リギング | メッシュ、ボーン、デフォーマ、物理パラメータを生成 | `live2d_builder/` |
| 4. 納品 | moc3 のコンパイル、PSD 生成、モデルとプレビューの梱包 | `live2d_builder/exporter/`、`core/psd/` |

レイヤー分割のバックエンドは差し替え可能です。K-means は追加の重みが不要ですぐ使えます。既定の ISNet 前景 + 色ヒューリスティックは ISNet の重みが必要で、無い場合は全体を止めずに色ヒューリスティック（`semantic_hsv_fallback`）へ縮退します。リポジトリ自前の `self_split`（Canny エッジ + 連結成分 + YuNet 幾何プライア + 色 + 前景マスク）は明示的に指定した場合のみ使います。SAM/SAM2+GroundingDINO バックエンドは製品判断で削除済みで、旧名を渡すと `ValueError` になります。

### 全体フローと原理図

![全自動ワークフロー概要](docs/assets/diagrams/workflow_overview.svg)

一言入力から **生成/前処理 → 自動レイヤー分割 → 品質ゲート → 自動リギング → コンパイル/納品** の 5 段階を経ます。各段階は構造化された結果をディスクへ書き、失敗時は具体的なブロッカーを返して「成功に見える失敗」を作りません。

![レイヤー分割の原理](docs/assets/diagrams/layering_principle.svg)

**レイヤー分割**は前景と描線エッジを求め、顔・身体のアンカーを検出し、肌・髪・明るい服・墨線・暖色の口などを材質と位置で分類して 52 標準スロットへ対応付け、遮蔽部を補完した後に品質ゲートを通します。学習式前景の重みが無い場合は `semantic_hsv_fallback` と正直に記録し、プレビュー専用で `rig_ready` にはしません。

![自動リギングの原理](docs/assets/diagrams/rigging_principle.svg)

**自動リギング**は UV 付き三角メッシュ、ボーン/デフォーマ、頂点ウェイト、物理チェーン、モーションカーブを生成し、頂点移動でテクスチャ三角形を変形します。開発ブランチの実測証拠（`docs/audit/evidence/`）では、ビジュアル検収 13/13 PASS、AI 素材の手振り肩縫い最大 0.709px・肘縫い最大 0.927px、首振り頸縫い ≤0.106px・顔外へ出た目 0・内部空洞 0 を記録しています。

| 手振り 0° / 45° / 75° 前後比較 | 首振り -22° / 0° / +22° | まばたきシーケンス |
|---|---|---|
| ![手振り比較](docs/audit/evidence/20261219-sleeve-wave/wave_pose_strip_ai.png) | ![首振り比較](docs/audit/evidence/20261218-wave-turn/turn_pose_strip_ai.png) | ![まばたき](docs/audit/evidence/20261217-eyelid/blink_strip.png) |

正直な限界：合成ブロック素材は 75° 挙手時に脇下へ 48–54px の開口が残ります（分割できる袖が無いため）。手振りは袖を分割できる AI 素材のみ有効で、長い後ろ髪・襟・極端なポーズは今後の人手確認が必要です。

### 自動化の仕組み

1. **タスク入口**：UI が `POST /api/generate/character` を呼び、Go サービスがクライアントのタスク ID で冪等に登録してスナップショットをディスクへ保存します。状態は `queued → running → succeeded / failed` と進み、サービス再起動時に未完了タスクは「中断」として扱われ、成功扱いにはなりません。
2. **工程の編成**：Go 側が `core/workflow.py` を `--json` モードで起動し、1 タスク内で画像生成、QA、最適化、レイヤー分割、PSD、52 レイヤー対応付け、自動リギング、moc3 コンパイルと検証を順に実行し、各段階の結論を構造化 JSON に書き出します。
3. **縮退とゲート**：生成・分割バックエンドにはフォールバック経路があります（例：ISNet の重みが無ければ色ヒューリスティックへ）。ただし納品判断は実測証拠のみを採用し、`rig_ready`、`quality_ready`、`psd_success`、公式 Cubism Core の `runtime_ready` のいずれかが不足すれば具体的なブロッカーを返し、偽の成功にはしません。
4. **デスクトップと CI の自動化**：デスクトップホストは起動時にローカルコアを自動起動して同一性を検証し、終了時にプロセスツリーを整理します。GitHub Actions / CircleCI は Python、Go、TypeScript の回帰とデスクトップ版インストーラーのビルドを自動実行します。

> **記録済みの検収結果（監査文書の実測値）：** Windows 0.10.13 プレビュー版を空ディレクトリへサイレントインストールした際、29,949 ファイルがマニフェストとバイト単位で一致しました。Cubism Editor FREE 5.3.02 は 1024×1536 PSD を読み込み、保存し直した CMO3 を開き直してもキャラクターとレイヤーツリーを保持しました。Steam VTube Studio は idle motion のファイル名解決修正後に MOC3/model3 を再生し、姿勢変化とまばたきを確認しました。Python テスト 396 件 + サブテスト 4 件、Go パッケージテスト、オフラインランタイムの必須 import 20 件と 29,947 リソース一覧検査も通過しています。同じ記録には、10 キャラクター一括で品質ブロック 7 件・要確認 3 件、カメラキャリブレーションとライブ配信は未検証という事実も残しています。

## 実行アーキテクチャ

```text
Pygmalion Studio.exe（Rust egui ネイティブ作業台、既定のデスクトップ入口）
├── ネイティブ UI：創作とレイヤー / リグ / モーション / 顔追跡 / マスコット / バッチ生産（egui + OpenGL）
├── ローカルコア：live2d-api（ループバックのみ、ネイティブ作業台が管理）
│   ├── 業務 API：プロジェクト、レイヤー、生産キュー、AI 選択/補画、モデル取り込み、書き出し
│   └── Python ランタイム + モデル：生成、レイヤー分割、PSD、moc3
└── 互換入口：旧 Next.js Web 作業台と Tauri シェルのソースはデバッグ・フォールバック用に保持
```

ネイティブ作業台は起動時に同梱の `live2d-api` を自動起動します。ループバックポートを初回に確保して再利用し、標準入力でワンタイムトークンを渡し、`/__desktop/health` で同一性・バージョン・PID を検証し、終了時にはコアと子プロセスをプロセスツリーごと整理します。同梱コアが無い場合は `127.0.0.1:8080` のデバッグモードへフォールバックします。旧 Web 作業台は互換・デバッグ用に保持し、既定の入口ではありません。

## 主な機能

- **AI 画像生成**：既定は無料の Pollinations。Seedream / SenseTime / OpenAI 互換 API も設定可能
- **自動レイヤー分割**：高速な K-means、または ISNet 前景 + 色ヒューリスティックのセマンティック分割（自前の `self_split` も選択可）
- **本物の Live2D 書き出し**：自作 moc3 コンパイラで `.moc3` + テクスチャ + `model3.json` を出力
- **シングルページ作業台**：生成・レイヤー・プレビュー・書き出しを 1 画面で完結
- **モデルライブラリ**：作品の命名、分類、絞り込み。1 作品に複数モデルを保存可能
- **ローカル優先**：ネットワークが無くてもローカル側で継続

## 現在の状態

| 機能 | 状態 |
|---|---|
| 生成 → レイヤー → 書き出し | 利用可能 |
| Live2D moc3 書き出し | 利用可能（公式 Cubism Core によるピクセル単位の検証済み） |
| デスクトップ版インストーラー | 利用可能（ランタイム同梱、インストール直後から利用可） |
| デスクトップホスト管理 | 利用可能（コアの自動起動と停止、同一性とバージョンの検証、終了時の整理） |
| Rust ネイティブ作業台 | 利用可能（既定のデスクトップ入口。旧 Web / Tauri は互換用に保持） |
| 自動レイヤー分割 + 品質ゲート | 複数バックエンド；学習式前景の重みが無い場合は `semantic_hsv_fallback` として正直に縮退（プレビュー専用）；v0.10.13 のローカル再実行は 46 層・欠陥 0 |
| 自動メッシュ・リギング | 利用可能（ビジュアル検収 13/13 PASS；複雑な服は手動調整が必要） |
| 顔キャプチャ | カメラ/動画入力と実フレーム録画ゲートを接続；ローカル動画の端末間検証は通過、実カメラ取得は実機再検証が必要 |
| レイヤー編集と取り消し | 利用可能（順序、表示、不透明度。ピクセルブラシの履歴は未接続） |
| バッチ生産 / マスコット中心 | ネイティブ作業台へ統合済み（ローカル UI・キュー・ロジックテストは通過；Windows のクリック透過とローカル TTS 実再生はホスト再検証が必要） |
| ヘルプセンター / メールフィードバック | 利用可能（作業台で `F1`） |
| セマンティック分割 | ISNet の重みが必要。無い場合は色ヒューリスティックへ縮退。K-means は重み不要 |
| 内蔵音声サンプル | オフライン再生可（プログラム合成のオリジナル音声、自然さは限定的） |
| LLM 対話 / 音声 | API キーを自身で用意 |

## インポート検証

書き出したモデルパッケージは、2 つの実在ホストへの読み込みに成功しています：

| Live2D Cubism 5.3 | VTube Studio |
|---|---|
| ![Cubism 5.3 読み込み](docs/assets/screenshots/cubism-5.3.png) | ![VTube Studio 読み込み](docs/assets/screenshots/vtube-studio.png) |

> Windows 0.10.13 プレビュー検収（[WINDOWS_013_ACCEPTANCE.md](docs/audit/WINDOWS_013_ACCEPTANCE.md)）：Cubism Editor FREE 5.3.02 は独立した手・袖口・前腕・スカート・ブーツ層を含む 1024×1536 PSD を読み込み、保存後に CMO3 を開き直してもキャラクターとレイヤーツリーを保持しました。Steam VTube Studio は初回に idle motion 不足を報告しましたが、クリーンなモデルフォルダと再生成した `vtube.json` でファイル名からモーションを解決し、姿勢の変化とまばたきを表示しました。この検収は 1 キャラクターのみで、すべての画風を保証するものではありません。

## 関連するオープンソースと改良

本プロジェクトは Live2D と AI 画像のオープンソース生態系の上に成り立っています。類似手法と比べた主な改良点：

| プロジェクト | ライセンス | 参考 / 改良 |
|---|---|---|
| live2d-py | MIT（Python ラッパー）<br>Cubism Core は Live2D の専有 | 公式 Cubism Core でピクセル単位の検証を実施。moc3 は Cubism Editor を使わず本プロジェクトでコンパイル。同梱の Core バイナリは MIT の対象外で、Live2D Cubism SDK Release License に従う必要があります |
| pixi-live2d-display | MIT | ブラウザ側の Live2D 再生方法を参考。本プロジェクトのプレイヤーは `bindings.json` を直接読み頂点ごとに変形するため、公式 SDK への依存を減らしています |
| See-through | Apache-2.0 | パーツ名でレイヤーを解析する考え方を参考。`l2d_sam_iter2` バックエンドは 2026-12-15 の製品判断で削除済み（呼び出しも重みの同梱もなし） |
| SAM 2 / GroundingDINO | Apache-2.0 | かつてのセマンティック分割バックエンド。2026-12-15 の製品判断で削除（コードと重みは呼び出しも同梱もなし）。19 分類から 52 レイヤーへの対応付け、遮蔽補完、品質スコアなど自前部分は維持 |
| MediaPipe | Apache-2.0 | 顔ランドマーク方式を参考。デスクトップ版は Rust + YuNet / ONNX に置き換え、Python や MediaPipe の導入が不要 |
| rembg / ISNet | MIT / モデルページ参照 | 切り抜きと前景シルエットに使用。重みを直接読み込み、DirectML 版 onnxruntime との競合を回避 |
| ComfyUI / Stable Diffusion WebUI | GPL-3.0 / AGPL-3.0 | 任意のローカル生成バックエンドとして HTTP 経由で呼び出し、コードリンクはしません |

> 同梱する第三者コンポーネントは MIT / Apache-2.0 / BSD が中心で、弱いコピーレフトや例外付き GNU ランタイムも含みます：
> `pygame` / `edge-tts`（LGPL、import で利用）、`scipy` 同梱の libgfortran
> （GPL-3.0-or-later WITH GCC-exception-3.1）と libquadmath（LGPL-2.1-or-later）。
> `live2d-py` の Python ラッパーは MIT ですが、内部の **Live2D Cubism Core は Live2D Inc. の専有ソフトウェア** であり、
> 同梱配布は Live2D Cubism SDK Release License に従う必要があります。GPL-2.0-only / SSPL / BUSL などの
> 強いコピーレフトはインストーラーに含めません。項目ごとの根拠と表示は
> [docs/license-policy.md](docs/license-policy.md) とルートの `NOTICE` を参照してください。

## 既知の制限

- **自動レイヤー分割が現在の最大の弱点**：学習式前景の重みが無い場合、既定の ISNet は `semantic_hsv_fallback`（プレビュー専用、`rig_ready` ではない）へ正直に縮退します。分岐監査では 52 スロット意味分割の評価は GPU / 重み無し環境で C/B で、複雑なキャラクター・遮蔽・細かいパーツは成熟した商用ソリューションに大きく及びません
- 自動リギングは「使える出発点」であり、プロの Live2D 技術者による調整の代替にはなりません。長い後ろ髪、襟、極端なポーズは人手確認が必要です
- 合成ブロック素材は 75° 挙手時に脇下へ 48–54px の可視開口が残ります。手振りは袖を分割できる AI 素材のみ有効です
- 手動分割、キーフレーム、メッシュ / デフォーマ編集はまだ不完全です
- 内蔵音声はプログラム合成のオリジナル例で、明瞭さと自然さは限定的であり、キャラクターの収録音声の代替にはなりません
- 無料の画像生成は中程度の品質です。商用レベルの立ち絵には Seedream の利用を推奨します。中国語プロンプトは英語より効果が弱い傾向があります
- ブラウザ側の物理は自作の近似で、公式ランタイムとビット単位では一致していません
- カメラ/動画の顔キャプチャ入力と実フレーム録画ゲートは接続済みで、ローカル動画の端末間検証は通過しましたが、実カメラの取得とキャリブレーションは実機検証が必要です
- インストーラーはサイズが大きめ（Python ランタイムとモデルを同梱）で、コード署名も無いため初回起動時に SmartScreen が表示されます
- Windows 0.10.13 プレビュー検収は空ディレクトリへのインストール突合、Cubism / VTube Studio の 1 キャラクター回読、オフラインランタイム検査を実施しましたが、カメラキャリブレーション、ライブ配信、10 キャラクター一括の品質ブロック 7 件 / 要確認 3 件は未解決です
- 開発は活発に続いており、インターフェースやデータ構造が変わる可能性があります

### 改善中

- **レイヤー分割**：複雑な立ち絵ではパーツ境界の粗さ、隣接パーツの誤結合、大きな画像でのメモリ使用量の増加が残ります。v0.10.13 で 5 件の品質誤報/欠陥を修正しサンプルの鼻断片も除去しましたが、複雑な服と遮蔽への改善を継続します
- **テクスチャ端**：一部のホストでモデル端に白い縁取り / 亀裂が出ます（VTube Studio のスクリーンショットで確認可能）。端の拡張と透明境界を対応中です
- **リギング**：合成素材の 75° 肩開口 48–54px が残ります（分割できる袖が無く、胴体ウェイト帯は変形が不自然なため回退済み）。脇下補片の合成または素材再描画を検討中です
- **物理**：ブラウザ側の物理は自作の近似で、公式ランタイムとビット単位では一致していません
- **顔キャプチャ**：カメラ / 動画パイプラインと録画ゲートは完成しましたが、実カメラ取得は実機再検証が必要です
- **ホスト再検証**：Windows のクリック透過マスコット、ローカル TTS 実再生、より多くの画風と複数キャラクターのホスト回読を進行中です

## ディレクトリ構成

```text
api/               Go HTTP サービス：プロジェクト、レイヤー、タスク、書き出し、顔キャプチャ連携
web/               Next.js 作業台（静的書き出し後 api に同梱）
desktop/           Tauri デスクトップシェル：ウィンドウ、トレイ、マスコット、ランタイム管理
core/              Python 主経路：画像生成、レイヤー分割、PSD、品質チェック
live2d_builder/    メッシュ、ボーン、デフォーマ、物理、moc3 書き出し
drivers/           顔キャプチャ、デスクトップマスコット、音声などのローカル接続
native/            Rust / C++ のネイティブ実装（顔キャプチャ、高速処理）
llm_bridge/        LLM 対話、ASR、TTS の接続
training/          自作レイヤー分割モデルのデータ、学習、書き出し
scripts/           ビルド、パッケージング、診断、ライセンス検査
tools/             検収と証跡のツール（モデル、ピクセル、スコア）
models/            ローカルモデルの重み（リポジトリには含めません）
docs/              アーキテクチャ、クイックスタート、ライセンス、監査記録と検収証跡
  assets/diagrams/ フロー / レイヤー / リギング / アーキテクチャの原理図
  audit/evidence/  開発分岐が残した実測 JSON、スクリーンショット、ポーズ条帯
```

## 開発過程と検収証跡

この README のフロー説明・図・数値は、開発分岐から `main` に取り込まれた監査記録と実測成果物を整理したもので、架空のものではありません：

- [docs/audit/EXECUTION_LOG.md](docs/audit/EXECUTION_LOG.md) — 段階的な開発記録（レイヤー浄化、メッシュ配置、肩/肘ピボット、まばたき、手振り/首振り、袖分割、ネイティブ作業台統一、顔キャプチャゲート、v0.10.13 レイヤー修正）
- [docs/audit/WINDOWS_013_ACCEPTANCE.md](docs/audit/WINDOWS_013_ACCEPTANCE.md) — Windows 0.10.13 プレビュー検収
- [docs/audit/evidence/](docs/audit/evidence/) — `codex/studio-production-013`、`feat/native-studio-polish`、`feat/a-grade-core-breakthrough`、`dev/20261219` の検収 JSON と実際の効果条帯

## データと設定

| 内容 | 場所 |
|---|---|
| 設定、ログ、キャラクターデータ | `%APPDATA%\PygmalionStudio` |
| 生成物 | `ドキュメント\PygmalionStudio\output` |
| プログラム本体（読み取り専用） | インストール先の `app`、`python`、`models` |

ポータブル用途やテストでは、環境変数 `LIVE2D_DATA_DIR` と `LIVE2D_DOCS_DIR` で上記の場所を上書きできます。

## ソースから実行

前提：Node.js 20+、Go 1.26+、Rust stable、Python 3.12、Inno Setup 6（Windows パッケージング）。

```bash
# コマンドライン
pip install -r requirements.txt
python -m core.cli

# フロントエンドのみ開発
cd web && npm ci && npm run dev

# Windows でデスクトップ版インストーラーを一括ビルド
scripts\build_tauri_release.bat
```

詳細は [docs/QUICKSTART.md](docs/QUICKSTART.md) と [docs/DESKTOP.md](docs/DESKTOP.md) を参照してください。

## 開発とテスト

```bash
# フロントエンド：型チェックと本番ビルド
cd web && npx tsc --noEmit && npm run build

# Go サービスと API のテスト
cd api && go test ./...

# Python 主経路の回帰
python -m pytest

# 統一ネイティブデスクトップ作業台
cargo test --locked --manifest-path native/studio/Cargo.toml
python3 scripts/check_native_redlines.py

# 旧 Tauri シェル（互換・フォールバック）
cd desktop && cargo test --lib
```

リポジトリには GitHub Actions と CircleCI の設定があり、Python / Go / TypeScript の回帰とデスクトップ版インストーラーのビルドをカバーしています。

## よくある問題

| 症状 | 対処 |
|---|---|
| 初回起動が SmartScreen で止まる | 「詳細情報 → 実行」を選択。インストーラーは未署名です |
| ポートが使用中と表示される | 既に別のインスタンスが動作している場合がほとんどです。トレイアイコンを確認して再起動してください |
| コアコンポーネントが無いと表示される | インストール先が不完全です。インストーラーを再実行してください |
| 無料の画像生成が失敗する、または遅い | 無料サービスはレート制限があります。別のエンジンに切り替えるか時間を置いて再試行してください |
| レイヤー分割の結果が良くない | セマンティック分割は重みが無いと K-means に戻ります。設定でローカルモデルを指定してください |
| 操作説明をすぐ見たい | 作業台で `F1` を押すとヘルプセンターが開きます |

## ドキュメント

| ドキュメント | 内容 |
|---|---|
| [QUICKSTART](docs/QUICKSTART.md) | 最短で最初の結果まで |
| [USER_GUIDE](docs/USER_GUIDE.md) | 作業台の使い方 |
| [ARCHITECTURE](docs/ARCHITECTURE.md) | モジュールとデータフロー |
| [LIMITATIONS](docs/LIMITATIONS.md) | 既知の制限と回避策 |
| [EXECUTION_LOG](docs/audit/EXECUTION_LOG.md) | 段階的な開発記録と実測証跡 |
| [WINDOWS_013_ACCEPTANCE](docs/audit/WINDOWS_013_ACCEPTANCE.md) | Windows 0.10.13 プレビュー検収記録 |
| [CHANGELOG](CHANGELOG.md) | バージョン履歴 |

## コントリビュート

- issue を立てるときは、OS のバージョン、再現手順、関連ログ（`%APPDATA%\PygmalionStudio\logs`）を添えてください
- プルリクエストの前に「開発とテスト」のチェックを通してください
- モデルの重み、学習データ、秘密情報、個人素材はコミットしないでください。これらはアプリ内で必要時にダウンロードします
- コントリビュートは AGPL-3.0 で配布されます

## 謝辞

このプロジェクトは一人で動いているわけではありません。

- **live2d-py**、**pixi-live2d-display**、**See-through**、**MediaPipe**、**rembg / ISNet** など、オープンソースプロジェクトとモデル作者の皆様に感謝します。あなた方の成果がこのプロジェクトの土台です。
- **ComfyUI**、**Stable Diffusion WebUI**、各種生成モデルコミュニティに感謝します。ローカル生成の選択肢を提供してくれています。
- issue を立ててくださった方、インストーラーの試用に協力してくださった方、モデルの品質を報告してくださった方に感謝します。フィードバックはすべてバージョン履歴の一行になりました。
- そして、自分のキャラクターを一文で説明してくれるすべての方に感謝します。それがこのプロジェクトの存在理由です。

> フィードバック：アプリ内の「ヘルプ → メールでフィードバック」、または本リポジトリの issue をご利用ください。

## ライセンス

本プロジェクトは **AGPL-3.0 + 商用ライセンス** のデュアルライセンスです。

- 個人 / オープンソース利用：[AGPL-3.0](LICENSE) に従ってください
- 商用のクローズドソース配布：別途商用ライセンスが必要です

第三者依存は主に寛容なライセンスで、ほかに LGPL と GCC 例外付き GNU ランタイムを含みます。`live2d-py` に同梱される
Live2D Cubism Core は Live2D Inc. の専有ソフトウェアです。項目ごとのライセンス、搭載物、配布義務は
[docs/license-policy.md](docs/license-policy.md) とルートの `NOTICE` に記載しています。

</details>
