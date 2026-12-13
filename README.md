<p align="center">
  <img src="assets/icon/logo_512.png" width="120" alt="Pygmalion Studio">
</p>

<h1 align="center">Pygmalion Studio</h1>

<p align="center">
  <strong>一句话，生成一个会动的 Live2D 角色。</strong><br>
  <em>One sentence in, one animated Live2D character out.</em><br>
  描述角色 → AI 立绘 → 自动分层 → Live2D 模型 → 导出<br>
  <em>Describe a character → AI illustration → auto layering → Live2D model → export</em>
</p>

<p align="center">
  <a href="https://github.com/mw2wbyys6t-sudo/live2d-auto-pipeline/releases"><img src="https://img.shields.io/badge/version-0.10.12-ff69b4?style=flat-square" alt="version"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-AGPL--3.0-blue?style=flat-square" alt="license"></a>
  <img src="https://img.shields.io/badge/platform-Windows-0078D4?style=flat-square" alt="platform">
  <img src="https://img.shields.io/badge/Python-3.11+-blue?style=flat-square" alt="python">
  <img src="https://img.shields.io/badge/Go-1.26+-00ADD8?style=flat-square" alt="go">
</p>

<p align="center">
  <a href="#中文">简体中文</a> · <a href="#english">English</a>
</p>

---

<h2 id="中文">中文</h2>

### 这是什么

用一句中文描述你想要的角色，它会自动完成：

**生成立绘 → 自动分层 → 绑定骨骼 → 编译 moc3 → 导出模型**

导出的模型可以直接导入 **Live2D Cubism** 或 **VTube Studio**。桌面安装包自带完整运行时，装完即用，无需配置 Python 环境。

![工作台界面](docs/assets/screenshots/workbench.png)

### 开发历程

2026 年 9 月从零起步，先后跑通自研 moc3 导出与桌面安装包，v0.10.11 起导出的模型在浏览器里真正动起来。

> 详见 [CHANGELOG.md](CHANGELOG.md)。

### 快速开始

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

### 处理流水线

| 阶段 | 做什么 | 主要实现 |
|---|---|---|
| 1. 生成 | 提示词生成角色立绘，可多候选择优 | `core/image_gen/` |
| 2. 分层 | 把立绘拆成可驱动的部件图层，并做质量门禁 | `core/segment_engine/` |
| 3. 绑定 | 生成网格、骨骼、变形器与物理参数 | `live2d_builder/` |
| 4. 交付 | 编译 moc3、生成 PSD、打包模型与预览 | `live2d_builder/exporter/`、`core/psd/` |

分层后端可以替换：K-means 不依赖额外权重，立即可用；ISNet / SAM 语义分层需要模型权重，缺失时自动降级而不是中断整个流程。

### 运行架构

```text
Pygmalion Studio.exe（Tauri / Rust 宿主）
├── 前端界面：Next.js 静态导出 → 内嵌进 Go 服务，同源加载
├── 本地核心：live2d-api（仅监听回环地址）
│   ├── 业务接口：项目、图层、任务、导出
│   └── Python 运行时 + 模型：生成、分层、PSD、moc3
└── 桌面能力：窗口状态、系统托盘、桌宠窗口
```

开发时前端与后端分开跑（Next dev + Go）；正式安装包把前端资源打进核心，用户不需要 Node.js，也不需要手动启动任何服务。

### 核心功能

- **AI 生图**：默认免费 Pollinations，也可配置 Seedream / 商汤 / OpenAI 兼容接口
- **自动分层**：K-means 快速分层，或 SAM + ISNet 语义分层
- **真实 Live2D 导出**：自研 moc3 编译器，输出 `.moc3` + 贴图 + `model3.json`
- **单页工作台**：生成、分层、预览、导出在同一页完成
- **模型库**：作品命名、分类、筛选，一个作品可保存多个模型
- **本地优先**：断网也能走本地兜底

### 当前状态

| 能力 | 状态 |
|---|---|
| 生成 → 分层 → 导出 | 可用 |
| Live2D moc3 导出 | 可用（已通过官方 Cubism Core 逐像素验收） |
| 桌面安装包 | 可用（自带运行时） |
| 语义分层 | 需下载模型权重，否则自动退回 K-means |
| 面部捕捉 | 程序与模型齐备，摄像头实测待验证 |
| LLM 对话 / 语音 | 需自备 API Key |

### 导入验证

导出的模型包已在两个真实宿主中导入成功：

| Live2D Cubism 5.3 | VTube Studio |
|---|---|
| ![Live2D Cubism 5.3 导入截图](docs/assets/screenshots/cubism-5.3.png) | ![VTube Studio 导入截图](docs/assets/screenshots/vtube-studio.png) |

### 相关开源生态与改进

这个项目建立在 Live2D 与 AI 图像开源生态之上。和同类方案相比，主要改进：

| 相关项目 | 许可 | 借鉴 / 改进 |
|---|---|---|
| live2d-py | MIT（Python 包装层）<br>Cubism Core 为 Live2D 专有 | 用官方 Cubism Core 做逐像素验收；moc3 由本项目自行编译，不依赖 Cubism Editor 导出。随包内置的 Core 二进制不属于 MIT 范围，须遵守 Live2D Cubism SDK Release License |
| pixi-live2d-display | MIT | 借鉴浏览器端 Live2D 播放方式；本项目播放器直接读 `bindings.json` 做逐顶点形变，减少对官方 SDK 的依赖 |
| See-through / l2d_sam_iter2 | Apache-2.0 | 借鉴部位解析思路，作为可选分层后端；模型缺失时自动降级，不阻塞主链路 |
| SAM 2 / GroundingDINO | Apache-2.0 | 作为语义分层后端；在其上补了 19 类部位到 52 层的映射、遮挡补全与质量评分 |
| MediaPipe | Apache-2.0 | 借鉴面捕关键点方案；桌面版改用 Rust + YuNet / ONNX，用户无需安装 Python 或 MediaPipe |
| rembg / ISNet | MIT / 见模型页 | 用于抠图与前景剪影；改为权重直连，避免与 DirectML 版 onnxruntime 冲突 |
| ComfyUI / Stable Diffusion WebUI | GPL-3.0 / AGPL-3.0 | 仅作为可选本地生图后端，通过 HTTP 调用，不做代码链接 |

> 随包分发的第三方组件以 MIT / Apache-2.0 / BSD 为主，也包含弱 copyleft 与带例外的 GNU 运行时：
> `pygame` / `edge-tts`（LGPL，以 import 方式使用）、`scipy` 随附的 libgfortran
> （GPL-3.0-or-later WITH GCC-exception-3.1）与 libquadmath（LGPL-2.1-or-later）。
> `live2d-py` 的 Python 包装层是 MIT，但其内置的 **Live2D Cubism Core 是 Live2D Inc. 的专有软件**，
> 随包分发须遵守 Live2D Cubism SDK Release License。GPL-2.0-only / SSPL / BUSL 等强 copyleft
> 组件不进入安装包。逐项依据与署名见 [docs/license-policy.md](docs/license-policy.md) 与根目录 `NOTICE`。

### 已知限制

- 自动绑定是「可用的起点」，还不能替代专业 Live2D 技术师的精修
- 免费出图服务为中等质量，商业级立绘建议配 Seedream；中文提示词效果通常弱于英文
- 安装包体积较大（内置 Python 运行时与模型）
- 安装包未签名，首次运行会触发 SmartScreen 提示
- 项目仍在快速迭代，接口与数据结构可能变化

#### 正在改进

- **分层**：复杂立绘下仍会出现部件边界粗糙、相邻部件误并（如裙摆并入后发）、大图内存占用偏高；当前可先用 K-means 分层或手动调整图层顺序规避
- **贴图边缘**：部分宿主里模型边缘会出现白色毛边 / 裂纹（VTube Studio 截图可见），正在处理边缘外扩与透明边缘
- **转头过渡**：下颌与领口之间仍有约 35px 的缝隙
- **物理**：浏览器物理为自研近似，尚未与官方内核逐位一致
- **面部捕捉**：程序与模型齐备，尚未接摄像头实测

### 目录结构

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

### 数据与配置

| 内容 | 位置 |
|---|---|
| 配置、日志、角色数据 | `%APPDATA%\PygmalionStudio` |
| 生成产物 | `文档\PygmalionStudio\output` |
| 程序本体（只读） | 安装目录下的 `app`、`python`、`models` |

需要便携或测试时，可用环境变量 `LIVE2D_DATA_DIR`、`LIVE2D_DOCS_DIR` 覆盖上述目录。

### 从源码运行

前置：Node.js 20+、Go 1.26+、Rust stable、Python 3.12、tauri-cli。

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

### 开发与测试

```bash
# 前端：类型检查与生产构建
cd web && npx tsc --noEmit && npm run build

# Go 服务与接口测试
cd api && go test ./...

# Python 主流程回归
python -m pytest

# 桌面壳
cd desktop && cargo test --lib
```

仓库同时提供 GitHub Actions 与 CircleCI 配置，覆盖 Python / Go / TypeScript 三条回归链路，以及桌面安装包构建。

### 常见问题

| 现象 | 处理 |
|---|---|
| 首次启动被 SmartScreen 拦截 | 「更多信息 → 仍要运行」，安装包暂未做代码签名 |
| 提示端口被占用 | 多为已有一个实例在运行，检查托盘图标后重启 |
| 提示缺少核心组件 | 安装目录不完整，重新运行安装包 |
| 免费生图失败或很慢 | 免费服务有限流，换用其他引擎或稍后重试 |
| 分层结果不理想 | 语义分层缺少权重时会退回 K-means，可在设置中配置本地模型 |
| 想快速找到操作说明 | 工作台内按 `F1` 打开帮助中心 |

### 文档

| 文档 | 内容 |
|---|---|
| [QUICKSTART](docs/QUICKSTART.md) | 最快上手 |
| [USER_GUIDE](docs/USER_GUIDE.md) | 工作台使用说明 |
| [ARCHITECTURE](docs/ARCHITECTURE.md) | 模块与数据流 |
| [LIMITATIONS](docs/LIMITATIONS.md) | 已知局限与规避 |
| [CHANGELOG](CHANGELOG.md) | 版本变更 |

### 参与贡献

- 提问或报缺陷时，请附上系统版本、复现步骤与相关日志（`%APPDATA%\PygmalionStudio\logs`）
- 提交代码前请先跑通上面「开发与测试」中的检查
- 请勿提交模型权重、训练数据、密钥或个人素材；这类内容由应用内按需下载
- 提交即表示同意以 AGPL-3.0 分发该部分代码

### 致谢

这个项目能跑起来，靠的不是我一个人。

- 感谢 **live2d-py**、**pixi-live2d-display**、**See-through**、**SAM 2**、**GroundingDINO**、**MediaPipe**、**rembg / ISNet** 等开源项目与模型作者，你们的工作构成了这个项目的地基。
- 感谢 **ComfyUI**、**Stable Diffusion WebUI** 与各类生图模型社区，为本地生图提供了可选路径。
- 感谢所有提交 issue、帮忙试装安装包、反馈模型效果的朋友；每一条反馈最后都变成了版本记录里的一行。
- 也感谢每一个愿意用一句话描述自己角色的人 —— 这是这个项目存在的理由。

> 反馈渠道：软件内「帮助 → 邮件反馈」，或在本仓库提交 issue。

### 许可证

本项目采用 **AGPL-3.0 + 商业授权** 双轨：

- 个人 / 开源使用：遵循 [AGPL-3.0](LICENSE)
- 商业闭源分发：需单独获得商业授权

第三方依赖以宽松许可为主，另有 LGPL 与带 GCC 例外的 GNU 运行时；`live2d-py` 内置的
Live2D Cubism Core 为 Live2D Inc. 专有软件。逐项许可、载体与分发义务见
[docs/license-policy.md](docs/license-policy.md) 与根目录 `NOTICE`。

---

<h2 id="english">English</h2>

### What It Is

Describe the character you want in one sentence; the pipeline runs the rest:

**Illustration → automatic layering → rigging → moc3 compilation → model export**

Exported models can be imported directly into **Live2D Cubism** or **VTube Studio**. The desktop installer bundles the full runtime, so it works right after installation with no Python setup.

![Workbench](docs/assets/screenshots/workbench.png)

### Project History

Started from scratch in September 2026. The custom moc3 exporter and the desktop installer came first; since v0.10.11 exported models actually animate in the browser.

> See [CHANGELOG.md](CHANGELOG.md).

### Quick Start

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

### Pipeline

| Stage | What happens | Main code |
|---|---|---|
| 1. Generate | Turn a prompt into character illustrations, with optional multi-candidate selection | `core/image_gen/` |
| 2. Layer | Split the illustration into riggable parts, then apply a quality gate | `core/segment_engine/` |
| 3. Rig | Build meshes, bones, deformers and physics parameters | `live2d_builder/` |
| 4. Deliver | Compile moc3, produce PSD, pack the model and preview | `live2d_builder/exporter/`, `core/psd/` |

Layering backends are interchangeable: K-means needs no extra weights, while ISNet / SAM semantic layering requires model weights and degrades gracefully when they are missing.

### Runtime Architecture

```text
Pygmalion Studio.exe (Tauri / Rust host)
├── UI: Next.js static export embedded in the Go service, served same-origin
├── Local core: live2d-api (loopback only)
│   ├── Business API: projects, layers, tasks, export
│   └── Python runtime + models: generation, layering, PSD, moc3
└── Desktop: window state, system tray, pet windows
```

During development the frontend and backend run separately (Next dev + Go). The release installer embeds the frontend into the core, so users need neither Node.js nor any manually started service.

### Core Features

- **AI image generation**: free Pollinations by default; Seedream / SenseTime / OpenAI-compatible endpoints are configurable
- **Automatic layering**: fast K-means layering, or SAM + ISNet semantic layering
- **Real Live2D export**: custom moc3 compiler producing `.moc3` + textures + `model3.json`
- **Single-page workbench**: generate, layer, preview and export in one place
- **Model library**: naming, categories and filtering; one work can hold several models
- **Local first**: offline fallbacks still work without a network

### Current Status

| Capability | Status |
|---|---|
| Generate → layer → export | Available |
| Live2D moc3 export | Available (pixel-level acceptance against official Cubism Core) |
| Desktop installer | Available (bundled runtime) |
| Semantic layering | Requires model weights; falls back to K-means otherwise |
| Face capture | Code and models in place; camera verification pending |
| LLM chat / voice | Bring your own API key |

### Host Import Verification

Exported model packages have been imported successfully into two real hosts:

| Live2D Cubism 5.3 | VTube Studio |
|---|---|
| ![Cubism 5.3 import](docs/assets/screenshots/cubism-5.3.png) | ![VTube Studio import](docs/assets/screenshots/vtube-studio.png) |

### Related Open Source and Improvements

This project builds on the Live2D and AI image open-source ecosystem. Compared with similar approaches:

| Project | License | Borrowed / Improved |
|---|---|---|
| live2d-py | MIT (Python wrapper)<br>Cubism Core is proprietary | Official Cubism Core used for pixel-level acceptance; moc3 is compiled by this project instead of exported from Cubism Editor. The bundled Core binary is outside MIT and requires the Live2D Cubism SDK Release License |
| pixi-live2d-display | MIT | Browser-side Live2D playback approach; this project's player reads `bindings.json` and deforms vertices directly, reducing reliance on the official SDK |
| See-through / l2d_sam_iter2 | Apache-2.0 | Part-parsing ideas used as an optional layering backend; degrades automatically when weights are missing |
| SAM 2 / GroundingDINO | Apache-2.0 | Semantic layering backend, extended with a 19-class to 52-layer mapping, occlusion fill and quality scoring |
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

### Known Limitations

- Auto-rigging is a usable starting point, not a replacement for a professional Live2D rigger
- The free generation service produces medium quality; use Seedream for commercial-grade artwork. Chinese prompts usually perform worse than English ones
- The installer is large (bundled Python runtime and models)
- The installer is not code-signed, so the first launch triggers SmartScreen
- The project iterates quickly; interfaces and data structures may change

#### Work in Progress

- **Layering**: complex illustrations still show rough part boundaries, merged neighbours (e.g. skirt merged into back hair) and high memory use on large images; K-means layering or manual layer ordering works around it
- **Texture edges**: some hosts show white fringing / seams on model edges (visible in the VTube Studio screenshot); edge dilation and transparent borders are being addressed
- **Head-turn transition**: roughly a 35 px gap remains between jaw and collar
- **Physics**: browser physics is an in-house approximation, not yet bit-identical to the official runtime
- **Face capture**: code and models are ready, camera verification is still pending

### Repository Layout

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

### Data and Configuration

| Content | Location |
|---|---|
| Config, logs, character data | `%APPDATA%\PygmalionStudio` |
| Generated artifacts | `Documents\PygmalionStudio\output` |
| Read-only program files | `app`, `python`, `models` under the install directory |

For portable or test setups, override these roots with the `LIVE2D_DATA_DIR` and `LIVE2D_DOCS_DIR` environment variables.

### Run From Source

Prerequisites: Node.js 20+, Go 1.26+, Rust stable, Python 3.12, tauri-cli.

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

### Development and Testing

```bash
# Frontend: type check and production build
cd web && npx tsc --noEmit && npm run build

# Go service and API tests
cd api && go test ./...

# Python pipeline regression
python -m pytest

# Desktop shell
cd desktop && cargo test --lib
```

The repository ships both GitHub Actions and CircleCI configurations covering Python, Go and TypeScript regressions, plus the desktop installer build.

### Troubleshooting

| Symptom | What to do |
|---|---|
| SmartScreen blocks the first launch | Choose "More info → Run anyway"; the installer is not code-signed yet |
| The port is reported as occupied | Usually an existing instance is running; check the tray icon and restart |
| The core component is missing | The install directory is incomplete; run the installer again |
| Free generation fails or is slow | The free service is rate limited; switch engine or retry later |
| Layering quality is poor | Semantic layering falls back to K-means without weights; configure local models in settings |
| Need usage help quickly | Press `F1` inside the workbench to open the help centre |

### Documentation

| Document | Content |
|---|---|
| [QUICKSTART](docs/QUICKSTART.md) | Fastest path to a first result |
| [USER_GUIDE](docs/USER_GUIDE.md) | Workbench usage |
| [ARCHITECTURE](docs/ARCHITECTURE.md) | Modules and data flow |
| [LIMITATIONS](docs/LIMITATIONS.md) | Known limits and workarounds |
| [CHANGELOG](CHANGELOG.md) | Version history |

### Contributing

- When filing an issue, include OS version, reproduction steps and relevant logs (`%APPDATA%\PygmalionStudio\logs`)
- Run the checks in "Development and Testing" before opening a pull request
- Do not commit model weights, training data, secrets or personal assets; those are downloaded on demand inside the app
- Contributions are distributed under AGPL-3.0

### Acknowledgements

This project does not run on one person alone.

- Thanks to **live2d-py**, **pixi-live2d-display**, **See-through**, **SAM 2**, **GroundingDINO**, **MediaPipe**, **rembg / ISNet** and the model authors behind them — your work is the foundation of this project.
- Thanks to **ComfyUI**, **Stable Diffusion WebUI** and the generation-model communities for providing optional local paths.
- Thanks to everyone who filed issues, test-installed the package or reported model quality; every piece of feedback ended up as a line in the version history.
- And thanks to everyone willing to describe their own character in a single sentence — that is the reason this project exists.

> Feedback: use "Help → Email feedback" inside the app, or open an issue in this repository.

### License

This project is dual-licensed: **AGPL-3.0 plus a commercial license**.

- Personal / open-source use: follow [AGPL-3.0](LICENSE)
- Commercial closed-source distribution: a separate commercial license is required

Third-party dependencies are mostly permissive, with LGPL and GNU runtimes under exceptions; the
Live2D Cubism Core bundled in `live2d-py` is proprietary software of Live2D Inc. Per-item licenses,
carriers and distribution obligations are documented in
[docs/license-policy.md](docs/license-policy.md) and the root `NOTICE`.
