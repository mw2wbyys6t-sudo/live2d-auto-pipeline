# Pygmalion Studio Technical Specification

purpose: 将一句角色描述转化为可驱动的 Live2D 模型，覆盖生图、分层、绑定、moc3 编译、动作、面捕、桌宠与交付。
user: 需要本地离线运行、不愿配置 Python/Node 环境、最终导入 Live2D Cubism 或 VTube Studio 的个人创作者与小团队。
use-case: 文本生成立绘 → 自动分层/修图 → PSD/LayerIR → 绑定与网格编辑 → moc3 与动作预览 → 模型包导出与桌宠运行。

architecture: 单仓库多服务。Rust egui 原生工作台（`native/studio/`）是默认桌面入口（构建产物 `pygmalion-studio`），以 6 大模式（创作与分层、绑定与网格、动画与曲线、实时面捕、桌宠中心、批量生产）覆盖工作台，并托管本地 Go 核心；Go API（`api/`）负责 HTTP 路由、任务、模型、生产队列与桌面托管；Python 内核（`core/`、`live2d_builder/`、`drivers/`）执行生图编排、分层、绑定和导出。旧 Next.js 静态工作台（`web/`）与 Tauri 宿主（`desktop/`）保留为兼容/调试入口，不再作为默认桌面壳。

stack: Rust 1.92（eframe/egui 0.33、ort 2.0.0-rc.15、ureq 3.6、windows-sys）、Go 1.25/1.26（Gin）、Python 3.12/3.14、Next.js/TypeScript、Inno Setup 6。

entry:
- 原生工作台（默认）: `native/studio/src/main.rs`（`--open`、`--open-psd`、`--segment`、`--psd`、`--import-psd`、`--import-legacy-psd`、`--import-legacy-project` 等 CLI）。
- Go API: `api/main.go`（外部调试默认 8080；`-desktop-managed` 时由原生工作台传入端口与一次性令牌）。
- Python CLI: `core/cli.py`、`core/workflow.py`、`api_server.py`。
- 旧 Web 工作台（兼容）: `web/pages/studio.tsx`、`web/components/workbench/Workbench.tsx`。
- 旧 Tauri 宿主（兼容）: `desktop/src/lib.rs`、`desktop/src/runtime.rs`。

contract:
- HTTP：Go 提供 `/api/health`、`/api/info`、`/api/segment`、`/api/upload`、`/api/layers/*`、`/api/rig-editor*`、`/api/export/live2d`、`/api/generate/*`、`/api/production/jobs*`、`/api/layers/segment`、`/api/layers/patch`、`/api/cubism-preview/*`、`/api/import/model`、`/api/tracking/start|stop|status|frame` 等；响应外层为 `{"success": bool, "data": ..., "error": ...}`（部分接口用 `message` 返回错误）。
- 桌面托管：原生工作台 `runtime.rs` 启动 `live2d-api -desktop-managed -host 127.0.0.1 -port <port>` 并从 stdin 写入 64 位十六进制令牌；stdout 输出 `PYGMALION_READY:<port>`；`api.rs` 为所有本机请求注入 Cookie `pygmalion_<port>=<token>` 与非 GET/HEAD 的匹配 Origin `http://127.0.0.1:<port>`；`/__desktop/health` 返回 `pygmalion-studio|v<version>-go|1|<pid>`，版本须等于 `Cargo.toml` 版本（当前 0.10.12）。
- 模型契约：`model.json` 1.0（ONNX segmentation，输入单张 NCHW 图像，输出遮罩或标签图）；`layers.json` 与 `model3.json`、`layer_ir.json` / `rig_manifest.json`、`layer_manifest.json`。
- 生产队列：`GET/POST /api/production/jobs`、`GET /api/production/jobs/:id`、`POST .../control`、`POST .../workbench`、`POST .../adopt-layers`、`GET .../artifacts/*path`；阶段 analysis/layers/rig/validation/delivery。
- AI 选区/补画：`POST /api/layers/segment`（PNG data URL + points/box/crop → candidates）；`POST /api/layers/patch`（同尺寸 PNG 图层+蒙版 → 修复 PNG）；`POST /api/layers/manual`（手工图层版本回流 `work_id`）。

flow:
- 原生启动：`Runtime::start` → 查找同目录 `live2d-api` → 保留/分配回环端口 → 生成令牌并握手 → 健康校验 → 配置 `api::Session`；无核心则回退 8080。
- 生产回流：批量生产 → workbench 副本 → 原生图层精修 → 保存手工版本 → adopt-layers → 队列从图层阶段重跑。
- AI 分层：选择方式 → `/api/upload` → `/api/segment` → 下载图层与 `layer_manifest.json` → 恢复到原生画布。
- 局部补画：选区/蒙版 → `/api/layers/patch` → 候选预览 → 确认后替换图层像素并入撤销栈。
- 面捕：`/api/tracking/start` → 轮询 `/api/tracking/frame`（无帧时回退本地模拟流）→ 映射 `live2d_params` 到 2.5D 预览参数与中性偏置。
- 视线/绑定工具：Layers 2.5D 预览指针 `GazeController`；绑定检查器 `rig_tools::refine/remove_interior` 修改文档并入撤销栈。

convention:
- 原生 Rust 工作台源码按模式拆模块（`ui_workspace.rs` 负责壳层，`inference/rig/motion/face_capture/pet_center/production/retouch/remote_layers/checks/rig_tools/gaze/api/runtime` 负责领域逻辑与基础设施）；不得在生产路径使用 `.unwrap()`；所有本机 HTTP 请求走 `api::agent`，不自行拼认证头。
- 旧 Web/Tauri/Go/Python 能力保留兼容；新增 UI 默认调用本机 Go API，不直连公网。
- Praxis 流程：`docs/staging/specs|plans` 存放进行中变更，完成后并入本文档与 `CHANGELOG.md`。
- Python/Go/Rust 测试分别通过 `run_all_tests.sh`、`go test ./...`、`cargo test --locked --manifest-path native/studio/Cargo.toml` 执行；原生静态红线为 `python3 scripts/check_native_redlines.py`。

invariant:
- 私有训练数据、模型权重（除已登记哈希与许可的公开资源）、本机产物与机密配置不得进入源码提交或对外发布。
- 旧输入（旧项目、PSD、PNG 图层目录、模型包）与既有 API 字段保持兼容；失败与降级须如实返回，不得假成功。
- 桌面托管模式下后端只监听 127.0.0.1，令牌不得写入访问日志；模型/Cubism Core 许可声明与 `licenses`/`compliance` 面板保持一致。
- 原生工作台只调用 `127.0.0.1` 本地接口，不收集/上传用户素材。

constraint:
- `native/studio` 依赖 Rust edition 2024 与系统图形库；`ort` 使用 load-dynamic，需外部 `onnxruntime` 共享库。
- Windows 安装包、旧版自动更新升级、透明桌宠/系统托盘需 Windows 实机验收；当前 Linux 环境只完成编译、单测与无界面逻辑验证。
- 浏览器 MediaPipe WASM 视频姿态重定向（视频转动作）依赖 `web/public/vision/*`，当前仅保留在旧 Web 工作台，原生姿态模型与权重尚未批准/接入。

milestone: M5 (see docs/ROADMAP.md)
