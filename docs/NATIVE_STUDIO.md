# Pygmalion Studio 原生工作台

原生工作台使用 egui、winit 和 OpenGL 在系统窗口中绘制界面。导入的图片和权重由同一 Rust 进程读取，后台线程通过 ONNX Runtime CPU 执行分层，同时托管随包分发的 Go/Python 本机核心。2026-12-27 起 `native/studio` 是统一后的默认桌面工作台入口（构建产物名 `pygmalion-studio`），旧 Web/Next.js 工作台与 Tauri 壳保留为兼容/调试入口。

## 统一原生工作台（2026-12-27）

- **合并基线**：`feat/unified-rust-workbench` 合入 `origin/codex/studio-production-013` 与 `origin/feat/native-studio-polish`；修复 Rust 1.92 对 `if let` guard 的编译错误。
- **运行时监管**：`runtime.rs` 在存在同目录 `live2d-api(.exe)` 时以 `-desktop-managed -host 127.0.0.1 -port <reserved>` 启动本机核心，stdin 传入 64 位十六进制令牌，等待 `PYGMALION_READY:<port>` 并校验 `/__desktop/health` 的 `pygmalion-studio|v<version>-go|1|<pid>`；退出时按进程树清理（Windows Job Object）。找不到核心时回退 `127.0.0.1:8080` 调试模式。
- **认证客户端**：`api.rs` 为所有本机请求统一注入托管 Cookie（`pygmalion_<port>=<token>`）与非 GET/HEAD 的匹配 Origin，并提供外层响应解析、PNG data URL 编解码。
- **批量生产阶段**：顶部新增「批量生产」模式，接入 `/api/production/jobs` 列表/筛选/分页、本地图片上传与提交、暂停/继续/取消/优先级/阶段重建、检查点、质量报告/问题/动作证据、产物下载、工作台副本打开与「保存精修并回流生产任务」。
- **AI 分层与依据**：创作/分层阶段新增 Go/Python 分层方式（`semantic_auto`、人像精拆三档、`semantic`、`kmeans`），上传 → `/api/segment` → 下载图层恢复原生画布；存在 `layer_manifest.json` 时在图层属性旁展示来源/支持度/补画方式/需复核项。本地 ONNX 与 52 槽位入口保留。
- **AI 选区/局部补画**：图层属性提供「AI 选区 / 局部补画」窗口：正/负提示点、选框、局部精修 crop、蒙版刷选/擦除与多级撤销，调用 `/api/layers/segment` 展示候选蒙版与预测 IoU，支持替换/提取原图新层/原图填充；局部补画调用 `/api/layers/patch`（auto/LaMa/classical/SD 1.5、提示词、种子），候选经确认后写入图层并进入撤销栈。
- **检查与工具**：新增立绘尺寸/透明通道/触边检查、绑定网格/关键形空网格与翻转/退化三角形扫描、模型 ZIP 导入（`/api/import/model`）、动画「转头微笑 / 舞步」性能片段与幅度调节、面捕中性校准偏置记录/重置；绑定阶段 9 方向参数面板保留。
- **推送前补充同步（2026-12-27）**：新增鼠标视线跟随（`gaze.rs`，绑定 2.5D 预览指针驱动眼/头/身体并在离开后回正）；绑定检查器新增「细分选中顶点 / 删除内部顶点」（`rig_tools.rs`，同步 UV/关键形/权重并拒绝翻转关键形）；Go 后端新增 `GET /api/tracking/frame` 保留最新原生面捕帧（1 秒 TTL 失效），实时面捕阶段改为调用 `/api/tracking/start` + 轮询该接口映射 `live2d_params` 到 2.5D 参数；无真实帧时仅等待并禁止录制，不生成任何模拟数据。2026-12-29 补丁进一步打通摄像头设备号与本地视频文件输入（`scripts/face_video_tracker.py` 本地 OpenCV 视频检测，支持循环播放与未检出人脸显式报错）。
- **打包**：`native/studio` 二进制名改为 `pygmalion-studio`；`desktop/studio-preview.iss` 默认壳指向 `native/studio/target/release/pygmalion-studio.exe`，安装包输出 `dist/installer`；构建脚本与 CI 默认构建原生工作台并使用 Inno Setup 6 打包，旧 `desktop/` Tauri 壳源码保留。
- **验证**：Linux `cargo test --locked --manifest-path native/studio/Cargo.toml` → 54 passed / 0 failed；`python3 scripts/check_native_redlines.py` → 33 Rust 文件、0 违规；Go 后端 `go build ./...`、`go test ./services`（含 `TestLatestFrameStoresNewestAndClearsOnStop`）与 `go test ./handlers -run TestTrackingEndpointsWithoutBinary` 通过。Windows 安装包实机安装/卸载、旧版自动更新升级、真实摄像头硬件帧验收、Cubism Core/VTube Studio 宿主回读与 MediaPipe WASM「视频转动作」原生实现列在 M6/兼容入口，尚未宣称完成。

## 运行

准备 Rust 1.92+、ONNX Runtime 1.31+ 的共享库，以及一份分层模型清单和权重。在仓库根目录运行：

```sh
cargo run --locked --manifest-path native/studio/Cargo.toml
```

1. 打开 PNG、JPEG 或 WebP 立绘，并选择分层模型的 `model.json`。
2. 在左栏「ONNX Runtime」选择运行时库。也可以提前设置 `ORT_DYLIB_PATH`，或者把标准文件名的共享库放在程序同目录。切换已加载的运行时库需要重启应用。
3. 点击「开始分层」，在左栏选择部件查看对应图层。
4. 点击「导出 PNG」，选择已有目录。每次导出生成新的子目录，包含透明 PNG 和标注画布尺寸、部件名、文件名的 `layers.json`。

Windows 和 macOS 使用系统文件对话框。Linux 工作台提供路径输入框，可在缺少系统文件选择服务的桌面环境中使用。中文界面使用系统的微软雅黑、Noto Sans CJK 或苹方字体。

命令行适合对实际模型和样例做回归，和界面调用相同的 Rust 推理与导出函数：

```sh
cargo run --locked --manifest-path native/studio/Cargo.toml -- \
  --segment input.png models/custom/example/model.json /path/to/libonnxruntime.so /path/to/output
```

「打开已保存图层」可读取此前导出的 `layers.json` 并恢复图层顺序与像素。打开结果后可导出 PNG 或分层 PSD。PSD 保存部件名和透明图层。

「文件 → 导入 PNG 图层目录」按文件名顺序读取同尺寸 PNG。右栏可调整选中层的显隐、不透明度与层序，并撤销或重做。PNG 层组将属性保存在 layers.json，PSD 将属性写入图层记录。

## 支持的模型契约

采用既有 `model.json` 1.0 分层契约。模型输入为单张 float32 NCHW 图像，支持灰度、RGB、BGR 和清单中的归一化参数。输出支持 float32 多通道遮罩，也支持由整数或 float32 张量表示的单通道标签图。多输出模型应指定 `output.name`。应用按坐标将遮罩还原到原画布，保留立绘原有透明度。

验证使用仓库外生成的 Identity 和 ArgMax ONNX 测试图。它们用于确认张量和像素处理，人物部件识别质量需使用实际训练权重测量。运行时绑定 `ort` 的许可证为 MIT 或 Apache-2.0。ONNX Runtime 由部署环境提供，测试使用 MIT 版 ONNX Runtime 1.32.0。

## 迁移边界

旧版逐项功能和目标 UI 分布见 [功能迁移清单](NATIVE_MIGRATION.md)。

| 阶段 | 替换内容 | 验收 |
|---|---|---|
| 原生分层 | 原生窗口、图片导入、分层模型推理、图层预览与透明 PNG 导出 | 测试模型的每张 PNG 回读匹配；原生窗口操作与错误反馈；真实训练权重单独验收 |
| 本地项目与任务 | 将作品、持久化任务、设置和图层编辑迁入 Rust；提供旧项目导入 | 原数据只读导入，新项目独立写入；中断、重启和重复导入都能恢复 |
| Live2D 交付 | 迁移分层合成、PSD、绑定、moc3、动作预览与打包 | 按原尺寸和层序回读 PSD，在 Cubism Core 和 VTube Studio 中验收样例 |
| 生图与发布 | 根据批准的模型格式、权重和 GPU 需求接入 Rust 生图及面捕，制作 Windows 原生安装包 | 在全新 Windows 环境安装、离线启动、执行全链路并验证卸载 |

## 验收范围与架构（2026-12-23 · `feat/native-studio-polish`）

- **模块结构**：`main.rs` 精简为 CLI 入口与状态调度，界面与设计系统拆分为 `theme.rs`（匹配 `mascot.png` `[19, 18, 40]` 背景令牌与 CJK 字体探测）、`desktop_probe.rs`（非阻塞本地 `ORT` 与 `127.0.0.1:{port}` 探测）、`ui_home.rs`（无接缝看板娘首页）与 `ui_workspace.rs`（五阶段步骤条、可关闭错误横幅、行内显隐图层面板、折叠旧 API 兼容菜单与空画布引导卡）。
- **核心健壮性与 PSD 规范修复**：
  - `psd.rs`：改为无损 PackBits RLE（`compression = 1`）与受检 `u64` 算术，修复 `8BIMluni` 4 字节对齐（奇数字长 UTF-16 中文层名）与原导出/导入图层上下序颠倒问题（与 Adobe PSD、`psd-tools` 及 `inference.rs::composite()` 严格一致）。实测 12 层 `1024×1536` PSD 由原始约 `81,788,928 B` 压缩至 **`2,347,270 B`（缩小 34.8 倍）**，`psd-tools` 与原生 Rust 双向回读均 `max_err = 0`。
  - `motion.rs`：清除全部 14 处生产 `.unwrap()`，新增线性/阶跃段关键帧插入与删除；`rig.rs`、`compatibility.rs` 清除剩余生产 `.unwrap()`。
  - 原生直读 PSD 已将解码内存预算提升至 `512 MiB`（`PSD_IMPORT_BUDGET`）；含图层组的 PSD 仍走「导入分组 PSD（兼容服务）」或 `--import-legacy-psd`。
  - **Round 11 全嵌入式三栏工作台**（`feat/native-studio-polish`）：
    - `rig.rs`：改为嵌入式三栏网格绑定工作室（自动请求 Go `/api/generations/models`，过滤 `/output/rig-editor/` 编译快照仅展示原始可编辑模型，支持网格搜索、顶点拖拽、单轴关键形状、变形器父链、撤销/重做、`model_url` 展示与 `.moc3` 重编译；修复空切片 `select()` 下溢）。
    - `motion.rs`：改为嵌入式三栏动画曲线工作室（内置 4.0s / 4 轨道示范动作，可零文件离线启动；新增 160 采样波形曲线图、全宽播放进度条、关键帧表格 `定位`/`插入`/`删除`、左栏 `N 帧` 角标、右栏实时参数快照与 Cubism 预览联动）。
    - `diagnostics.rs`（新增）：嵌入式三栏调试与语音工作室（实时 `ORT` 与 `:8080` 探测状态、自动探测 `/api/health` 与 6 项一键 JSON 诊断、修正后的麦克风音量/口型进度条与 Whisper/TTS 驱动区、右栏全宽对齐的面捕/对话/设置/组件快捷入口）。
    - `generation.rs` / `legacy_projects.rs` / `paint.rs` / `compatibility.rs` / `runtime_tools.rs` / `ui_workspace.rs`：优化画幅预设与 `W×H` 读数、项目库自动加载与居中弹窗、手绘棋盘背景与套索高亮、HTTP 方法徽章与等宽响应视图、图层「复制图层」/「删除图层」、`Create` 阶段合成图预览及中英文按钮间距。
- **验证状态**：
  - Linux `cargo test --locked --manifest-path native/studio/Cargo.toml`：**13 passed; 0 failed**，**0 warning**（0.01s）。
  - Linux `cargo build --locked --release --manifest-path native/studio/Cargo.toml`：退出码 `0`，**0 warning**，产物体积 **`17,417,760 B`（16.61 MiB）**；发布版 `--import-psd` 实测 12 层 `1024×1536` RLE PSD 耗时 **`0.536s`**。
  - Xvfb + 软件 OpenGL + Go `:8080` 实机交互截图核验全部 5 个工作区与弹窗（`native_v2_home.png`、`native_v3_projects.png`、`native_v3_create_composite.png`、`native_v3_layers_copied.png`、`native_v4_rig_loaded.png`、`native_v4_motion_playing.png`、`native_v4_debug_info.png`）：验证 `E2E Test Project` 自动加载、图层复制 `12 → 13`、绑定真实模型 `rigged_1797677539`（`43 网格 / 27 变形器 / 46 参数` / 版本 `01797677881807402449`）、示范动作波形播放（`1.264s / 4.000s`）及诊断从 `/api/health` 切换至 `/api/info`（`HTTP 200 OK`）。
  - 待后续/目标机验收（B/C）：手绘编辑器弹窗尚未在无原生文件对话框 Linux 实机以 `--open` 打开真实立绘复拍；绑定视图可后续补充「聚焦选中网格」与背景半透明轮廓；Windows `x86_64-pc-windows-gnullvm` 编译检查、官方 Cubism Core 实机渲染、Windows 透明桌宠与系统托盘交互、真实 ONNX 分层权重及独立原生安装器尚待验收。

## P0 垂直切片与红线隔离（2026-12-23 · `feat/native-studio-polish`）

- **新增模块**：
  - `compliance.rs`：软件许可与红线隔离面板（`AGPL-3.0-only` 主许可、Cubism Core 未随包分发声明、实验性 `.moc3` 默认隔离、`Edge-TTS` `LGPL-3.0`/联网授权声明、MIT/Apache 边界）、4 项 fail-closed 授权开关及去控制字符/无画面/无 PII 的底部运行日志抽屉。
  - `workspace_store.rs`：统一 `projects/<id>` / `models/<id>` / `pets/<id>` / `cache` 目录与原子 JSON 持久化（`NamedTempFile` + `sync_all` + `persist`）、严格 ASCII ID 白名单校验（拦截路径穿越与 Windows 保留名）。
  - `layer_ir.rs`：对齐 `core/segment_engine/layers52.py` 的 52 槽位清单、`LayerIR v1` schema/校验器（隐藏件标记 `unknown` / `confidence: 0.0`、`pixel_checksum_fnv64`、`bindable`、越界/重复校验）与诚实半自动 Cubism 5.3 `rig_manifest.json` 导出（明确注明 `127.0.0.1:22033` 插件 API 无法创建变形器/关键形态）。
  - `face_capture.rs`（`5 面捕`）：左右分屏（`源画面 | 参数映射`）、本地隐私授权门禁、`OneEuroFilter` 滤波（含单测，留待 P4 接入真实追踪帧）与无 GPU/无摄像头降级提示。
  - `pet_center.rs`（`6 桌宠`）：多桌宠实例列表、并发配额与 CPU 目标设置、10 态状态机预览（`idle..alarm`）、本地优先 TTS（`Piper`/`VOICEVOX`/`Edge-TTS` 联网门禁）与元音口型徽章。
  - `i18n.rs` 与 `theme.rs::ThemeMode`：中/英切换与深/浅主题开关（已持久化至 `settings.json`；顶栏旧菜单与 `card_frame` 浅色配色尚待 P1 统一收口）。
- **静态红线检查与实测**：
  - `python3 scripts/check_native_redlines.py`：退出码 `0`（扫描 24 个 Rust 文件，0 禁止二进制/模式/非回环 URL，4/4 授权门禁在位，6 个新增 P0 模块 0 处生产 `.unwrap()`）。注：本脚本为仓库内原生端静态守卫，不等价于外部 `provemark_guard`。
  - `cargo test --locked --manifest-path native/studio/Cargo.toml`：**21 passed; 0 failed**（0 warning，0.02s）。
  - `cargo build --locked --release --manifest-path native/studio/Cargo.toml`：退出码 `0`（**0 warning**）。
  - Xvfb `1280×720` 与 `1920×1080` 实机验收并导出真实产物：`layer_ir.json`（`5,590 B`，`schema=1`，`12 层`，`52槽匹配 12`，`隐藏件待确认 4`）与 `rig_manifest.json`（`3,325 B`，含 `cubism_api_note`）。

建模的绑定编辑器可以在网格画布拖拽顶点，并为单轴参数保存关键形状。
动画时间轴向 Cubism 预览发送参数，桌宠使用独立 Windows 驱动。
桌宠播放成功时，关闭工作台可以隐藏到系统托盘。托盘可恢复工作台、停止桌宠或退出应用。
