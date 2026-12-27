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
  <a href="https://github.com/mw2wbyys6t-sudo/live2d-auto-pipeline/releases"><img src="https://img.shields.io/badge/version-0.10.12-ff69b4?style=flat-square" alt="version"></a>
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

2026 年 9 月从零起步。先跑通自研 moc3 导出与桌面安装包，v0.10.11 起导出的模型在浏览器里真正动起来；v0.10.12 起桌面端由原生宿主接管，自动启动并监管本地核心、校验服务身份、退出时清理子进程，安装后不再需要手动开服务。

> 详见 [CHANGELOG.md](CHANGELOG.md)。

## 快速开始

1. 打开 [Releases](https://github.com/mw2wbyys6t-sudo/live2d-auto-pipeline/releases)，下载 `Pygmalion.Studio_0.10.12_x64-setup.exe`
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

### 自动化是怎么实现的

1. **任务入口**：前端调用 `POST /api/generate/character`，Go 服务按客户端任务 ID 做幂等登记，把任务快照写入磁盘；状态按 `queued → running → succeeded / failed` 推进，服务重启会把未完成任务标记为「已中断」，不会假装成功。
2. **流程编排**：Go 侧以 `--json` 模式启动 `core/workflow.py`，由它在单个任务内串起生图、QA、优化、分层、PSD、52 层映射、自动绑定、moc3 编译与校验，每一步的结论都写入结构化 JSON。
3. **降级与门禁**：生图、分层后端都有回退路径（例如 ISNet 权重缺失时退到颜色启发式），但交付结论只认实测证据——`rig_ready`、`quality_ready`、`psd_success` 与官方 Cubism Core 的 `runtime_ready` 任一不达标都会返回具体阻塞原因，而不是「假成功」。
4. **桌面与 CI 自动化**：桌面宿主启动时自动拉起本地核心并校验服务身份，退出时清理进程树；GitHub Actions / CircleCI 自动执行 Python、Go、TypeScript 回归和桌面安装包构建。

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

## 核心功能

- **AI 生图**：默认免费 Pollinations，也可配置 Seedream / 商汤 / OpenAI 兼容接口
- **自动分层**：K-means 快速分层，或 ISNet 前景 + 颜色启发式的语义分层（可选自有 `self_split` 部件拆分）
- **真实 Live2D 导出**：自研 moc3 编译器，输出 `.moc3` + 贴图 + `model3.json`
- **单页工作台**：生成、分层、预览、导出在同一页完成
- **模型库**：作品命名、分类、筛选，一个作品可保存多个模型
- **本地优先**：断网也能走本地兜底

## 当前状态

| 能力 | 状态 |
|---|---|
| 生成 → 分层 → 导出 | 可用 |
| Live2D moc3 导出 | 可用（已通过官方 Cubism Core 逐像素验收） |
| 桌面安装包 | 可用（自带运行时，装完即用） |
| 桌面宿主托管 | 可用（自动启停核心、身份与版本校验、退出清理） |
| 图层编辑与撤销 | 可用（图层顺序、显隐、透明度；像素笔刷历史未接入） |
| 帮助中心 / 邮件反馈 | 可用（工作台内 `F1` 打开） |
| 语义分层 | 需 ISNet 权重，缺失时降级为颜色启发式；K-means 无需权重 |
| 内置语音示例 | 可离线播放（程序合成的原创音频，自然度有限） |
| 面部捕捉 | 程序与模型齐备，摄像头实测待验证 |
| LLM 对话 / 语音 | 需自备 API Key |

## 导入验证

导出的模型包已在两个真实宿主中导入成功：

| Live2D Cubism 5.3 | VTube Studio |
|---|---|
| ![Live2D Cubism 5.3 导入截图](docs/assets/screenshots/cubism-5.3.png) | ![VTube Studio 导入截图](docs/assets/screenshots/vtube-studio.png) |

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

- **自动分层仍是当前最大短板**：复杂角色、遮挡与细碎部件的效果与成熟商业方案差距明显，后续会逐步改进
- 自动绑定是「可用的起点」，还不能替代专业 Live2D 技术师的精修
- 手工拆分、遮挡补全、关键帧与网格 / 变形器编辑尚未完整
- 内置语音是程序合成的原创示例，清晰度与自然度有限，不能当作角色配音成品
- 免费出图服务为中等质量，商业级立绘建议配 Seedream；中文提示词效果通常弱于英文
- 浏览器物理为自研近似，尚未与官方内核逐位一致
- 面部捕捉程序与模型齐备，摄像头实测仍待验证
- 安装包体积较大（内置 Python 运行时与模型），且未签名，首次运行会触发 SmartScreen 提示
- 尚未在全新 Windows 环境完成完整安装、离线与全流程验收
- 项目仍在快速迭代，接口与数据结构可能变化

### 正在改进

- **分层**：复杂立绘下仍会出现部件边界粗糙、相邻部件误并（如裙摆并入后发）、大图内存占用偏高；当前可先用 K-means 分层或手动调整图层顺序规避
- **贴图边缘**：部分宿主里模型边缘会出现白色毛边 / 裂纹（VTube Studio 截图可见），正在处理边缘外扩与透明边缘
- **转头过渡**：下颌与领口之间仍有约 35px 的缝隙
- **物理**：浏览器物理为自研近似，尚未与官方内核逐位一致
- **面部捕捉**：程序与模型齐备，尚未接摄像头实测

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
docs/              架构、快速开始、许可与审计记录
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

Started from scratch in September 2026. The custom moc3 exporter and the desktop installer came first; since v0.10.11 exported models actually animate in the browser. From v0.10.12 the desktop build is supervised by a native host that starts and monitors the local core, verifies service identity and cleans up child processes on exit, so no service has to be started by hand.

> See [CHANGELOG.md](CHANGELOG.md).

## Quick Start

1. Open [Releases](https://github.com/mw2wbyys6t-sudo/live2d-auto-pipeline/releases) and download `Pygmalion.Studio_0.10.12_x64-setup.exe`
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

### How the automation works

1. **Task entry**: the UI calls `POST /api/generate/character`; the Go service registers an idempotent task by client task ID and persists a snapshot to disk. State moves through `queued → running → succeeded / failed`, and unfinished tasks are marked "interrupted" after a service restart instead of being reported as successful.
2. **Orchestration**: the Go side launches `core/workflow.py` in `--json` mode. It chains generation, QA, optimisation, layering, PSD, 52-layer mapping, auto-rigging, moc3 compilation and validation inside one task, writing each step's result into a structured JSON document.
3. **Fallbacks and gates**: generation and layering backends have fallback paths (for example ISNet degrades to colour heuristics when weights are missing), but delivery only accepts measured evidence — any failure of `rig_ready`, `quality_ready`, `psd_success` or the official Cubism Core `runtime_ready` returns a concrete blocker instead of a false success.
4. **Desktop and CI automation**: the desktop host starts the local core on launch, verifies service identity and cleans up the process tree on exit; GitHub Actions / CircleCI run Python, Go and TypeScript regressions plus the desktop installer build.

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
| Layer editing and undo | Available (order, visibility, opacity; pixel brush history not wired yet) |
| Help centre / email feedback | Available (press `F1` in the workbench) |
| Semantic layering | Needs the ISNet weights; downgrades to colour heuristics when missing. K-means needs no weights |
| Built-in voice sample | Plays offline (original synthesised audio, limited naturalness) |
| Face capture | Code and models in place; camera verification pending |
| LLM chat / voice | Bring your own API key |

## Host Import Verification

Exported model packages have been imported successfully into two real hosts:

| Live2D Cubism 5.3 | VTube Studio |
|---|---|
| ![Cubism 5.3 import](docs/assets/screenshots/cubism-5.3.png) | ![VTube Studio import](docs/assets/screenshots/vtube-studio.png) |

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

- **Automatic layering is still the weakest link**: complex characters, occlusion and small parts remain far behind mature commercial solutions, and will be improved step by step
- Auto-rigging is a usable starting point, not a replacement for a professional Live2D rigger
- Manual splitting, occlusion fill, keyframes and mesh / deformer editing are not complete yet
- The built-in voice is an original synthesised sample; its clarity and naturalness are limited and it is not production voice acting
- The free generation service produces medium quality; use Seedream for commercial-grade artwork. Chinese prompts usually perform worse than English ones
- Browser physics is an in-house approximation, not yet bit-identical to the official runtime
- Face capture code and models are ready; camera verification is still pending
- The installer is large (bundled Python runtime and models) and not code-signed, so the first launch triggers SmartScreen
- A full install, offline and end-to-end acceptance run on a clean Windows machine is still outstanding
- The project iterates quickly; interfaces and data structures may change

### Work in Progress

- **Layering**: complex illustrations still show rough part boundaries, merged neighbours (e.g. skirt merged into back hair) and high memory use on large images; K-means layering or manual layer ordering works around it
- **Texture edges**: some hosts show white fringing / seams on model edges (visible in the VTube Studio screenshot); edge dilation and transparent borders are being addressed
- **Head-turn transition**: roughly a 35 px gap remains between jaw and collar
- **Physics**: browser physics is an in-house approximation, not yet bit-identical to the official runtime
- **Face capture**: code and models are ready, camera verification is still pending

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
docs/              Architecture, quick start, license policy and audit records
```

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

2026 年 9 月にゼロから開始。自作 moc3 エクスポーターとデスクトップ版インストーラーを先に仕上げ、v0.10.11 から書き出したモデルがブラウザ上で実際に動くようになりました。v0.10.12 からはデスクトップ版をネイティブホストが管理し、ローカルコアの自動起動と監視、サービス同一性の検証、終了時の子プロセス整理を行うため、手動でのサービス起動は不要です。

> 詳細は [CHANGELOG.md](CHANGELOG.md) を参照してください。

## クイックスタート

1. [Releases](https://github.com/mw2wbyys6t-sudo/live2d-auto-pipeline/releases) を開き `Pygmalion.Studio_0.10.12_x64-setup.exe` をダウンロード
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

### 自動化の仕組み

1. **タスク入口**：UI が `POST /api/generate/character` を呼び、Go サービスがクライアントのタスク ID で冪等に登録してスナップショットをディスクへ保存します。状態は `queued → running → succeeded / failed` と進み、サービス再起動時に未完了タスクは「中断」として扱われ、成功扱いにはなりません。
2. **工程の編成**：Go 側が `core/workflow.py` を `--json` モードで起動し、1 タスク内で画像生成、QA、最適化、レイヤー分割、PSD、52 レイヤー対応付け、自動リギング、moc3 コンパイルと検証を順に実行し、各段階の結論を構造化 JSON に書き出します。
3. **縮退とゲート**：生成・分割バックエンドにはフォールバック経路があります（例：ISNet の重みが無ければ色ヒューリスティックへ）。ただし納品判断は実測証拠のみを採用し、`rig_ready`、`quality_ready`、`psd_success`、公式 Cubism Core の `runtime_ready` のいずれかが不足すれば具体的なブロッカーを返し、偽の成功にはしません。
4. **デスクトップと CI の自動化**：デスクトップホストは起動時にローカルコアを自動起動して同一性を検証し、終了時にプロセスツリーを整理します。GitHub Actions / CircleCI は Python、Go、TypeScript の回帰とデスクトップ版インストーラーのビルドを自動実行します。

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
| レイヤー編集と取り消し | 利用可能（順序、表示、不透明度。ピクセルブラシの履歴は未接続） |
| ヘルプセンター / メールフィードバック | 利用可能（作業台で `F1`） |
| セマンティック分割 | ISNet の重みが必要。無い場合は色ヒューリスティックへ縮退。K-means は重み不要 |
| 内蔵音声サンプル | オフライン再生可（プログラム合成のオリジナル音声、自然さは限定的） |
| 顔キャプチャ | プログラムとモデルは揃っているが、カメラでの実機検証は未完了 |
| LLM 対話 / 音声 | API キーを自身で用意 |

## インポート検証

書き出したモデルパッケージは、2 つの実在ホストへの読み込みに成功しています：

| Live2D Cubism 5.3 | VTube Studio |
|---|---|
| ![Cubism 5.3 読み込み](docs/assets/screenshots/cubism-5.3.png) | ![VTube Studio 読み込み](docs/assets/screenshots/vtube-studio.png) |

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

- **自動レイヤー分割が現在の最大の弱点**：複雑なキャラクター、遮蔽、細かいパーツの仕上がりは成熟した商用ソリューションに大きく及ばず、今後段階的に改善します
- 自動リギングは「使える出発点」であり、プロの Live2D 技術者による調整の代替にはなりません
- 手動分割、遮蔽補完、キーフレーム、メッシュ / デフォーマ編集はまだ不完全です
- 内蔵音声はプログラム合成のオリジナル例で、明瞭さと自然さは限定的であり、キャラクターの収録音声の代替にはなりません
- 無料の画像生成は中程度の品質です。商用レベルの立ち絵には Seedream の利用を推奨します。中国語プロンプトは英語より効果が弱い傾向があります
- ブラウザ側の物理は自作の近似で、公式ランタイムとビット単位では一致していません
- 顔キャプチャはプログラムとモデルが揃っていますが、カメラでの実機検証は未実施です
- インストーラーはサイズが大きめ（Python ランタイムとモデルを同梱）で、コード署名も無いため初回起動時に SmartScreen が表示されます
- クリーンな Windows 環境での完全なインストール、オフライン、全工程の検収は未完了です
- 開発は活発に続いており、インターフェースやデータ構造が変わる可能性があります

### 改善中

- **レイヤー分割**：複雑な立ち絵ではパーツ境界の粗さ、隣接パーツの誤結合（スカートが後ろ髪に統合される等）、大きな画像でのメモリ使用量の増加が残ります。現状は K-means か手動のレイヤー順変更で回避できます
- **テクスチャ端**：一部のホストでモデル端に白い縁取り / 亀裂が出ます（VTube Studio のスクリーンショットで確認可能）。端の拡張と透明境界を対応中です
- **首振りの遷移**：あごと襟の間に約 35px の隙間が残ります
- **物理**：ブラウザ側の物理は自作の近似で、公式ランタイムとビット単位では一致していません
- **顔キャプチャ**：プログラムとモデルは揃っていますが、カメラでの実機検証は未実施です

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
docs/              アーキテクチャ、クイックスタート、ライセンス、監査記録
```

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
