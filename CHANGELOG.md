# 更新日志

本项目遵循「语义化版本 + 诚实降级」原则：每个版本都明确标注**解决了什么致命问题**、**已知限制**、**如何回退**。

> **历史条目阅读说明（2026-12-15）**：下方旧版本条目里出现的 `sam2_gd.py`、`l2d_sam.py`、
> `tools/verify_sam2_gd.py`、`tools/tune_sam2_gd.py`、`capabilityPlans["sam2_gd"]`、
> `LIVE2D_AMODAL_ADAPTER` / `LIVE2D_PIX2GESTALT_CKPT` 等，都是**当时**的实况记录；
> 这些后端、工具与开关已按产品决定全部移除（见「v0.10.13 详情 · 2026-12-15」一节）。
> 历史条目保留原文不重写，只为让当时的测量数字与决策背景可追溯。

---

## [0.12.4] — 2027-01-02 — MOSS 默认生图、像素+矢量融合分层、单文件全签名安装包与自动更新验签

> **发布说明**
>
> | 项 | 值 |
> | --- | --- |
> | 标签 | `v0.12.4`（正式 tag 发布时由推送提交确定；版本号四处固定为 `0.12.4`，未 bump） |
> | 安装包 | `Pygmalion-Studio-0.12.4-x64.exe`（单文件 Inno Setup，无 `.bin` 分卷；字节数与 SHA-256 以 Release 实际生成的 `SHA256SUMS.txt` 为准，不预填未构建哈希） |
> | 发布说明 | `docs/release-notes/current.md`（由 `.github/workflows/ci.yml` 的 `release` job `body_path` 读取） |
>
> **一句话总览**：合并多条研发分支到 0.12.4，默认云端生图切到内置 MOSS（移除 Pollinations）并接入设置中心密钥保险库；落地像素+矢量融合分层与自研 C++17 内核；发布物收敛为无分卷的干净单文件安装包，配合 ISCC 编译期 SignTool 全签名（含卸载器/自复制体）与 Ed25519 单文件自动更新验签链路，全程 CI fail-closed。

### 主要更新

- **合并分支与版本对齐**：合并远端功能分支历史到 `main`，将 `native/studio/Cargo.toml`、`desktop/studio-preview.iss`（`AppVersion`）、`core/version.py`、`api/handlers/handlers.go` 四处版本统一对齐为 `0.12.4`（tag 必须严格匹配 `v0.12.4` 形式的三段正式版本号）。
- **MOSS 默认与移除 Pollinations**：代码彻底移除 Pollinations 提供器；默认云端模型为内置 MOSS（`moss-image-sft-1.0`），在设置中心 MOSS 区域支持掩码填写 API Key（加密保险库落盘、留空沿用原 key）、自定义接口地址（根域名或完整 `/v1/images/generations` 均可）与模型名；测试连接默认仅做本地配置检查不扣费，显式勾选付费真实生图测试才真实出图扣费。保留 ComfyUI / SD WebUI / Seedream / SenseNova / OpenAI 兼容端点。
- **像素+矢量融合分层与 C++17 内核**：语义初始掩膜经自研 C++17 + Clipper2（BSL-1.0）做边界清理、多边形简化、偏移/布尔拓扑与遮挡仲裁、Bézier 拟合与网格布点约束；RGB 纹理始终从原立绘按软 alpha 裁切，不用矢量色块覆盖。C++17 内核编译为 `pygmalion_core.dll` 随安装根目录分发（先签名再入包），缺失或设 `PYGMALION_CPP_CORE=0` 自动回退 Python/NumPy。
- **干净单文件 Inno Setup 安装包**：不启用 DiskSpanning，只产出 `Pygmalion-Studio-<版本>-x64.exe` 一个文件；保留 `AppId=PygmalionStudio`、`UsePrevious*=no`、`profile/` 用户数据隔离、旧预览注册表清理、`StudioWait` 等待旧进程退出与 `IsolatedCheck` 契约。
- **编译期全签名与 fail-closed CI**：
  - 新增 `scripts/windows/inno_sign.ps1` 作为 Inno Setup `SignTool` 包装器，配合 `.iss` 条件块（`/DStudioSign=1` 时启用 `SignTool=studio` 与 `SignedUninstaller=yes`）和 ISCC `--signtool=studio=...`，在编译期给安装器本体、临时自复制体和卸载器一并签名；密码与证书配置全部走环境变量，不进命令行。
  - `sign_artifacts.ps1` 支持 `L2D_SIGN_TIMESTAMP_URL` 环境变量兜底（未显式传 `-TimestampUrl` 时生效，默认仍为 `http://timestamp.digicert.com`）。
  - `ci.yml` 的 `windows-installer` job 在编译前执行 fail-closed 预检：Ed25519 公私钥 base64 格式与配对校验、Authenticode 签名配置三选一检查（及 PFX base64 可解码性）、tag 与四处版本一致性；任一不过立即退出 1。
  - CI 新增 MSVC x64 C++17 内核 CMake 构建、`test_cpp_core.exe` 原生测试与产物存在检查；`Sign native binaries` 覆盖 Go、面捕、工作台与 C++ DLL 四个二进制并逐个验 `Get-AuthenticodeSignature` 为 `Valid`。
  - 安装包改为 ISCC 编译期签名，移除原先编译后的“再次签名覆盖”步骤，替换为严格验证（`dist/installer` 恰好 1 个合规 `.exe` 且无 `.bin`，安装器与原生二进制签名状态全为 `Valid`）；artifact 名从误导性的 `nsis-installer` 更正为 `windows-installer`（上传与下载两处同步），`release` job 仍只向 GitHub Release 上传 `.exe`、`SHA256SUMS.txt`、`pygmalion-stable.json` 三个文件。
  - `python-checks` 增加 Linux C++17 内核构建与 C++ 测试二进制执行，pytest 列表加入 `core/cpp_core/test_cpp_core.py`、`tests/unit/test_studio_moss.py` 与 `tests/unit/test_signing_contract.py`。
- **更新清单与客户端单文件化**：
  - `scripts/windows/sign_update.py` 的 `collect` 改为只接受恰好一个精确命名的 `{prefix}.exe`（`1..=2_147_483_647` 字节、非软链普通文件），显式拒绝任何 `.bin`（含 `.BIN`）分片及目录内未知文件；payload / envelope / `SHA256SUMS.txt` 格式保持不变，兼容 `local_publisher.py` 调用。
  - `native/studio/src/updates.rs` 的 `signed_release` 改为仅接受 `files.len() == 1` 且 `name == format!("{prefix}.exe")`、尺寸 `1..=2_147_483_647`、64 位 hex SHA-256 的清单，错误文案去掉“分卷/分片”表述；测试同步改为单文件语义并覆盖拒绝 `.bin`、多余文件、路径穿越、篡改签名与字节不一致时临时目录清空。

### 已知限制（与本次发布一致）

- **eframe 仍为 0.33**：PR #85（eframe 0.38.1）分支历史已合并，但因破坏性 API 变更代码依赖仍为 `0.33`，0.38 迁移另立项。
- **未实测对照 banana3**：尚未使用同素材 Google banana3 产物做实测对照，不宣称达到 banana3 水平；融合分层实测数字以 `docs/audit/HYBRID_LAYERING_EXPERIMENT.md` 与 `docs/audit/EXECUTION_LOG.md` 为准。
- **Windows 宿主实机验证待补**：ISCC 实机编译期 SignTool 调用、真实证书 Authenticode 链验证、Windows 真机安装与客户端自动更新端到端需在 Windows CI / 实机环境验收；签名本身是否触发 SmartScreen 提示还与证书类型（OV 信誉积累 / EV 即时信誉）有关。
- 复杂服装、长后发、领口与极限姿势仍需人工复核；缺前景权重时如实降级 `semantic_hsv_fallback`。

### 安全说明

- 所有测试使用临时生成的 Ed25519 密钥与假字节样本，仓库不含任何真实 PFX、密码或 API Key；证书密码通过环境变量传递，不写入命令行参数。更新私钥只存于 GitHub Secrets，绝不提交到仓库。

---

## [v0.10.13] — 2026-12-29 — 统一原生工作台、真实帧面捕与分层质量门禁

> **发布信息**
>
> | 项 | 值 |
> | --- | --- |
> | 标签 | `v0.10.13`（指向 `21f3a7c`） |
> | 安装包 | `Pygmalion-Studio-0.10.13-x64.exe`（354,569,450 字节，SHA-256 `afaffa3cfba8c7191af30875aac08e7897a1e8f1521aa1248b9e8147f771f74f`） |
> | 下载 | https://github.com/mw2wbyys6t-sudo/live2d-auto-pipeline/releases/tag/v0.10.13 |
> | 发布说明 | `docs/release-notes/current.md`（由 `.github/workflows/tauri-build.yml` 的 `body_path` 固定读取） |
>
> **一句话总览**：桌面默认入口统一为 Rust 原生工作台，补齐摄像头 / 视频真实帧面捕与录制门禁，修复 5 条分层质量缺陷并完成 Windows 0.10.13 预览验收；旧 Web / Tauri 源码保留为兼容入口。

### 主要更新

- **统一原生工作台**：默认入口切到 Rust egui `pygmalion-studio`，集中创作与分层、绑定与网格、动画与曲线、实时面捕、桌宠中心、批量生产；Go 本地核心由原生宿主托管（回环端口、一次性令牌、健康身份校验、退出清理），旧 Web / Tauri 壳保留用于兼容与调试。
- **真实帧面捕与录制门禁**：Rust 工作台把 `source`、`camera_id`、`video_path`、`video_loop` 传到 Go `/api/tracking/start`；新增本地视频面捕脚本 `scripts/face_video_tracker.py`；删除无真实帧时的正弦模拟流，最新帧 1 秒 TTL，录制只在真实帧存在时可用，帧流中断立即停止并清空缓冲。
- **分层质量修复**：上下唇聚合为 `mouth` 消除必需部件误报；腮红清理孤立小噪点；浅色衣物不再误并入头发；眼白补底与同侧虹膜不再被判重复 / 重叠；新增鼻区约束避免刘海高光与颈侧发带拼成鼻子碎片。本地完整工作流示例复跑为 46 层、`defect_count=0`、几何质量 `passed`，PSD 正常写出并由 `psd-tools` 回读。
- **依赖补齐**：Python 环境已安装并验证 `live2d-py 0.8.1`（CubismNativeSDK 5-r.5）、`psd-tools 1.29.0` 与 `pygame-ce 2.5.9`；仓库依赖下限保持不变。
- **Windows 0.10.13 预览验收**：Cubism Editor FREE 5.3.02 导入 1024×1536 PSD 并保存 / 重开 CMO3 保留图层树；Steam VTube Studio 修正 idle motion 文件名解析后加载 MOC3/model3 显示姿态变化与眨眼；Python 396 项测试 + 4 子测试、Go 包测试通过；离线运行时 20 个必需 import 与 29,947 项资源清单通过；空目录安装后 29,949 个文件与清单逐字节一致（详见 `docs/audit/WINDOWS_013_ACCEPTANCE.md`）。
- **安装包清洁与数据隔离（发布复核修复）**：
  - 清理随包 `site-packages` 的第三方 docs/examples/testing/testdata、`.pyi` 类型存根、`.lib/.a` 静态库、`.h/.c/.pyx/.pxd` 源码与 console-script `.exe` 等非运行残留；保留许可证文本，并从 `app/` 移除仅构建期使用的 `requirements.desktop.txt`。
  - LaMa（约 199MB）、SCHP（约 66MB）、SAM2（约 71MB）三个可选大模型移出基础安装包，改由应用内 `/api/models/optional` 按需下载（断点续传、SHA-256 校验、许可确认）；未下载时局部补画 / 人像精拆 / 精细选区分别按既有降级或明确提示处理。
  - 新旧数据彻底隔离：新版本只使用 `%APPDATA%\PygmalionStudio\profile`、`文档\PygmalionStudio\profile\output` 与 `%LOCALAPPDATA%\Pygmalion Studio\profile`；不再读取 `Live2DMasterAgent` / `live2d-master-agent` 旧目录、旧 `vault.key`、旧 `.env`（工作目录 / Trae Skill / 用户主目录）或旧模型缓存。
  - 安装器改用独立 `AppId=PygmalionStudio`，关闭全部 `UsePrevious*` 继承；安装前清理旧程序目录内容并移除旧预览卸载登记，避免旧模型、旧字节码、旧配置混入新版本。
  - 修复可选模型设置页前后端契约：读取 `/api/models/optional` 的 `components`，下载/取消使用 `name`/`accepted_license`，进度正确换算。
- **发布流程修正**：从分支 `trae/agent-b579c0bcecef553a` 找回 `docs/release-notes/current.md` 作为唯一发版说明来源，`tauri-build.yml` 使用 `body_path` 并在本次构建计算 `SHA256SUMS.txt`；移除 `ci.yml` 中会生成自动说明并重复上传安装包的 release 作业。

### 已知限制（与本次发布一致）

- 缺少学习式前景权重时，默认 ISNet 会如实降级到 `semantic_hsv_fallback`（仅供预览，不满足 `rig_ready`）；52 槽位分层在无 GPU / 无权重审计中评级 C/B。
- 合成方块素材 75° 抬手时腋下仍有 48–54px 可见开口，挥手动作仅对可拆袖子的 AI 素材启用；长后发、领口与极限姿势需人工复核。
- Windows 验收只覆盖一个角色的 Cubism / VTube Studio 回读；摄像头标定、直播、10 角色批量中的 7 个质量阻断与 3 个待复核项仍未完成。
- 安装包未做代码签名，首次运行可能触发 SmartScreen。

### 如何回退

- 安装 `v0.10.12` 安装包覆盖即可；用户数据位于 `%APPDATA%\PygmalionStudio` 与 `文档\PygmalionStudio\output`，不随卸载删除。

---

### v0.10.13 详情 · 2026-12-29 原生面捕输入链路与真实帧录制门禁修复

### 修复

- **摄像头/视频输入参数真正生效**：Rust 面捕阶段把 `source`、`camera_id`、`video_path`、`video_loop` 传给 `POST /api/tracking/start`；Go 端校验设备号 0–32、视频路径存在且扩展名受支持，并将 `camera_id` 传入 `face_tracker` 协议。此前界面上的设备号与视频文件选项只改 UI 状态、从未到达后端。
- **本地视频文件面捕**：新增 `scripts/face_video_tracker.py`，严格本机运行 OpenCV 人脸检测（有 YuNet 模型时用 YuNet，否则肤色区域兜底），输出与 `face_tracker` 相同的 JSON Lines 协议（`started`/`frame`/`stopped`/`error`），支持 `video_loop` 与真实 FPS 节奏；无脸帧时不发任何帧，整个视频未检测到人脸时返回明确错误。脚本已加入桌面打包白名单。
- **禁止模拟流混入录制**：删除无真实帧时的正弦模拟参数生成；`/api/tracking/frame` 增加 1 秒 TTL 并在停止/子进程退出时清空最新帧，防止死帧被前端当成实时帧。录制按钮仅在存在真实帧时可用；录制中真实帧中断会立即停止并清空未烘焙缓冲，绝不把模拟数据写入 `.motion3.json`。
- 面捕追踪期间锁定输入源/设备号/视频路径切换；停止追踪会清理录制状态与缓冲；后端错误信息通过 `/api/tracking/status` 的 `last_error` 透传到界面。

### 测试

- `python3 -m pytest -q scripts/test_face_video_tracker.py` → 3 passed（真实检测帧输出、无脸不生成模拟帧、缺失文件报错）。
- `cargo test --locked --manifest-path native/studio/Cargo.toml` → 85 passed / 0 failed（新增输入参数构造、设备号范围、录制门禁与旧帧失效测试）。
- `go test -count=1 ./services ./handlers` → 通过（新增相机参数命令、视频 worker 参数、最新帧 TTL 与输入校验测试）。
- `python3 scripts/check_native_redlines.py` → 通过（42 Rust / 60 Go 文件，0 违规）。

---

### v0.10.13 详情 · 2026-12-27 统一 Rust 桌面工作台（M5）

### 合并与运行时

- 合入 `codex/studio-production-013` 与 `feat/native-studio-polish` 到 `feat/unified-rust-workbench`，保留旧 Web/Next.js 与 Tauri 壳源码作为兼容/调试入口。
- 修复原生工作台在 Rust 1.92 下 `if let` guard 的编译错误。
- 新增 `native/studio/src/runtime.rs`：默认启动随包 `live2d-api` 托管模式（回环端口保留/分配、stdin 一次性令牌、`PYGMALION_READY` 握手、`/__desktop/health` 身份/版本/PID 校验、退出进程树清理、Windows Job Object）；无打包核心时回退 `127.0.0.1:8080`。
- 新增 `native/studio/src/api.rs`：统一请求客户端、托管 Cookie/Origin 注入、外层响应解析与 PNG data URL 编解码；既有模块全部改走共享客户端。

### 工作台能力迁入

- 新增「批量生产」阶段：生产队列筛选/分页/提交、暂停/继续/取消/优先级/阶段重建、检查点、质量报告/问题/动作证据、产物下载、工作台副本打开与「保存精修并回流生产任务」。
- 创作/分层阶段新增 Go/Python AI 分层（`semantic_auto` / 人像精拆三档 / `semantic` / `kmeans`）与 `layer_manifest.json` 图层依据展示；保留本地 ONNX 与 52 槽位。
- 新增「AI 选区 / 局部补画」窗口：提示点、选框、局部 crop、蒙版刷选/擦除与多级撤销；`/api/layers/segment` 候选蒙版、`/api/layers/patch`（auto/LaMa/传统/SD 1.5 + 提示词/种子）候选确认后写入图层并支持撤销。
- 新增立绘透明/触边检查、绑定网格空网格/异常面扫描、模型 ZIP 校验导入、动画「转头微笑 / 舞步」性能片段与幅度调节、面捕中性校准偏置与重置；保留 9 方向参数面板。
- 推送前补充同步：绑定 2.5D 预览接入鼠标视线跟随（`gaze.rs`）；绑定检查器新增网格细分与删除内部顶点（`rig_tools.rs`）；Go 后端新增 `GET /api/tracking/frame`，实时面捕改为原生面捕帧轮询并在无帧时降级本地模拟流。
- `native/studio` 二进制名改为 `pygmalion-studio`；安装脚本默认壳与 CI 切换为原生工作台 + Inno Setup 6，输出 `dist/installer`。

### 验证与已知限制

- `cargo test --locked --manifest-path native/studio/Cargo.toml` → 54 passed / 0 failed。
- `cargo build --locked --manifest-path native/studio/Cargo.toml` → 0 warnings。
- `python3 scripts/check_native_redlines.py` → 33 Rust 文件、0 违规、4/4 同意门禁、0 生产 `.unwrap()`。
- Go 后端 `go build ./...`、`go test ./services`（含面捕帧仓库/生产队列/选区补画）与 `go test ./handlers -run TestTrackingEndpointsWithoutBinary` 通过。
- 未完成并如实保留：Windows 安装包实机安装/卸载、旧版自动更新升级、真实摄像头/视频硬件解码、Cubism Core/VTube Studio 宿主回读（M6）；浏览器 MediaPipe WASM「视频转动作」保留旧 Web 兼容入口。

### v0.10.13 详情 · 2026-12-15 分层后端收敛：移除 SAM/SAM2+GroundingDINO 与学习式补全

> **产品决定**：分层不再使用 SAM/SAM2+GroundingDINO，也不接 pix2gestalt；
> 只保留 KMeans + ISNet 前景 + 自有颜色/语义/边缘拆分，遮挡补全只走扩散/Telea/最近邻 + 内容评分。
> 本节只写已经跑过的实测与已经删掉的入口。

### 1. 移除的后端与工具

- 删除 `core/segment_engine/sam2_gd.py`、`core/segment_engine/l2d_sam.py`。
- `SemanticSegmenter` 现存后端：`auto`（固定解析为 `isnet`）/ `isnet` / `self_split` /
  `rembg` / `custom[:name]`。向 `sam2_gd`、`sam2_groundingdino`、`sam`、`l2d_sam`、
  `l2d_sam_iter2` 这些旧名字仍可传入，但会抛 `ValueError("…已移除…")` 并给出替代建议 ——
  旧配置必须**明确报错**，不能被静默当成颜色启发式跑完。
- 删除 `tools/verify_sam2_gd.py`、`tools/tune_sam2_gd.py`；
  `scripts/download_models.py --model sam` 一并移除（现只剩 `rembg` / `isnet` / `clip` / `all`）。
- Go 侧 `capabilityPlans` 与 `optionalRegistry` 的 SAM 项删除（`optionalRegistry` 现为空，
  下载器机制本身保留）；`core/capabilities.py` 的 `sam2_gd` 能力组删除，
  现有能力组为 `rembg` / `mediapipe` / `asr` / `tts` / `diffusion`。
- `ModelUnavailable` 从被删的 `sam2_gd.py` 迁到 `core/segment_engine/errors.py`，
  对外仍是同一个异常类（旧导入路径继续可用）。

### 2. 新增：自有部件拆分 `self_split`

`core/segment_engine/self_split.py`：灰度+饱和度双通道 Canny 边缘、前景内连通域、
YuNet/肤色几何先验（头/眼带/下巴/腰线/中轴）、肤色/发色/浅色/墨线颜色统计、
ISNet（或 alpha）前景掩码当画布。输出与 `segment()` 相同的「部件名 → 布尔掩码」，
并附 `report`（逐部件像素数/连通域数/判定依据、前景归属率、重叠率、耗时、峰值内存）。

**定位是显式可选，默认不启用**：`auto` 仍解析为 `isnet` —— 无权重时 `self_split` 的分层
比 `semantic_hsv_fallback` 少（见下表），默认链路不该往更差的方向切。

### 3. 遮挡补全：只保留非学习式路径

- 删除 pix2gestalt 适配接口与 `LIVE2D_AMODAL_ADAPTER` / `LIVE2D_PIX2GESTALT_CKPT` /
  `LIVE2D_AMODAL_LEARNED` 开关；补全只有扩散（Laplace 调和）、Telea、最近邻三条。
- 内容评分在 boundary / palette / support / texture 四轴之外新增 **edge**（结构延续：
  洞外圈有描线的地方洞里是否接得上），权重 0.35 / 0.25 / 0.15 / 0.10 / 0.15，
  同时写 `structure_not_continued` 标签。标定入口新增 `tools/calibrate_content_score.py`。

### 4. 实测对比（同一台机器，`docs/assets/demo_input.png` 600×900，CPU，Python 3.13）

| 后端 | 方法论 | 原始部件 | 导出场次 | 耗时 | 进程峰值 RSS | 有嘴 | 有眼 | 有手 |
|---|---|---|---|---|---|---|---|---|
| 旧 SAM2 hiera-small + GroundingDINO tiny（已移除） | 文本提示+框+SAM2 | 42 | 42 | 194s | 2600MB | 否 | 是 | 是 |
| isnet（默认） | ISNet 前景 + 颜色启发式 | — | 36 | 5.6s | 1327MB | 是 | 是 | 是 |
| self_split（显式，ISNet 当前景） | 边缘+连通域+几何+颜色 | 13 | 31 | 5.56s | 1350MB | 否 | 是 | 是 |
| self_split（无权重） | 同上，前景自估 | 12 | 20 | 3.57s | 565MB | 否 | 否 | 是 |
| KMeans k=12 | 颜色聚类 | — | 12 | 2.57s | 372MB | 否 | 否 | 否 |

`self_split` 的可见像素归属率 98.63%，13 个部件含脚/袜；但它缺嘴，且脸部连通域没有被描线
断开时不会再分五官 —— 这就是默认仍是 `isnet` 的原因。

### 5. 已知限制（与本节结论一致）

- 分层质量仍是最大短板：`self_split` 不做学习式推理，分不清同色同类的相邻服装。
- 默认 ISNet 路径的部件边界依赖颜色规则，遮挡与细碎部件仍会出错。
- 移除 SAM2 后没有「学习式分层」能力组，应用内也没有对应下载项。

### v0.10.13 详情 · 2026-12-12 审计首组修复

- PSD 桥接现在传播创建或回读失败，并要求输出路径对应非空文件。边界故障注入 5/5 通过，隔离 Go 模块缓存下全套测试通过。
- 训练 DataLoader 保留尾批，避免两样本切分后默认 batch=4 导致零步训练。CPU 回归验证一次优化器更新及参数变化。
- 训练标签在缩放前校验合法类别，拒绝 9、255 等越界值并报告文件，合法类别与左右翻转回归通过。
- ONNX 导出回读失败向 CLI 传播非零退出，ORT 试推理成功后才写入 model.json。失败注入确认新目录不产生成功清单，真实 ONNX/ORT 推理及业务入口标签一致性回归通过。
- PSD merged preview 启用透明 alpha。psd-tools 1.21.0 下半透明小样及两份真实 41 层 PSD 回读通过，私有 API 兼容性与 Photoshop/Cubism 宿主仍待测。
- 新增本地审计状态、问题、缺失能力、技术方案、路线与执行记录。当前仍有模型质量、真实宿主、接口对齐和完整回归缺口，详见 docs/audit。

## [v0.10.12] — 2026-12-13 — 正式版：桌面宿主托管

> **发布信息**
>
> | 项 | 值 |
> | --- | --- |
> | 标签 | `v0.10.12`（指向 `72d75e4`） |
> | 安装包 | `Pygmalion.Studio_0.10.12_x64-setup.exe`（300,618,479 字节） |
> | SHA-256 | `97fbceb02594f60f580c27841b6148d10045f7bcae5a9210447cafd6cbf89426` |
> | 下载 | https://github.com/mw2wbyys6t-sudo/live2d-auto-pipeline/releases/tag/v0.10.12 |
> | 构建 | CI run `49100772784` 成功：前端静态导出 → Go 内嵌 → 随包运行时装配 → NSIS |
>
> **一句话总览**：从 beta 到正式版没有再动创作链路，重点是把「装完能不能直接用、
> 服务是否受控、退出是否干净」补齐，并修掉一个会让安装包内 `scikit-learn` 导入失败
> 的装配缺陷。

### 1. 桌面宿主接管本地核心

- 安装版由原生宿主启动并监管核心：首次分配本机端口并持久化复用，每次启动生成一次性凭据建立会话。
- 服务就绪判断由「端口可连通」改为校验应用身份、协议版本与进程编号；核心异常时明确上报。
- 退出按进程树清理，避免残留；主窗口状态与托盘保留桌宠的偏好可持久化。

### 2. 工作台、帮助与语音

- 顶部菜单接入真实动作；新增图层编辑历史（顺序、显隐、透明度）与快捷键。
- 新增帮助中心六个区块与邮件反馈入口；语音页新增可离线播放的原创合成问候。

### 3. 装配缺陷修复

- `scripts/build_desktop_bundle.py` 的清理规则原按「文件名以 `_test` 结尾」判定测试文件，
  误删 `scipy/stats/_page_trend_test.py`，导致随包 `scikit-learn` 导入报
  `No module named 'scipy.stats._page_trend_test'`，桌面构建在冒烟阶段失败。
- 改为只按 `test_` 前缀剔除，并补 5 项隔离回归测试；`api/desktop_managed_test.go`
  在无内嵌工作台时改为验证「缺少资源必须拒绝启动」的守卫，兼容 CI。

### 4. 已知限制（与本次发布一致）

- 自动分层仍是最大短板，复杂角色与遮挡场景与成熟方案差距明显。
- 手工拆分、遮挡补全、关键帧与网格 / 变形器编辑尚未完整；内置语音自然度有限。
- 面捕摄像头实测、干净 Windows 全流程安装与离线验收仍未完成。

### 5. 如何回退

- 回退到 beta.3 安装包即可；用户数据位于 `%APPDATA%\PygmalionStudio` 与`文档\PygmalionStudio\output`，不随卸载删除。

## [v0.10.12-beta.3] — 2026-12-01 — 分层衔接、PSD 层序与占位图标记

> 本版仍是 `0.10.12` 的 beta，安装包装法与 beta.1/beta.2 相同；以下只写已经跑到
> 测试证据的改动，未验证的部分单列。
>
> **发布信息**
>
> | 项 | 值 |
> | --- | --- |
> | 标签 | `v0.10.12-beta.3`（annotated tag，指向 `c68218f`） |
> | 版本号 | 仍为 `0.10.12`，本次不升版本号，仅打 beta 标签 |
> | 提交范围 | `8d82884` → `c68218f`，共 4 个提交、21 个文件、+654 / −81 |
> | 安装包 | `Pygmalion.Studio_0.10.12_x64-setup.exe`（307,734,065 字节） |
> | SHA-256 | `261b7cf305030f606e013b68225b2b5af269d3b52c3a9d8b2def03e0a79a3394` |
> | 下载 | https://github.com/mw2wbyys6t-sudo/live2d-auto-pipeline/releases/tag/v0.10.12-beta.3 |
> | 发布 CI | tag run `46679054724` 全绿；Tauri 安装包 run `46679055081` 成功 |
>
> **一句话总览**：本版没有新增功能，全部是让已有链路「说真话」的修复——眼睛细分
> 能不能真的跑起来、PSD 画出来是不是和 manifest 一致、占位图有没有被当成真人立绘、
> 动作有没有少一帧、安全审计失败时会不会误报通过。

### 1. 眼部细分真正接上正常入口

上游语义分层产出的是 `irides_left` / `irides_right` / `eyelash_left` 这类长后缀名，
而细分逻辑只认 `irides_L` / `irides_R`。结果是从正常入口进来的眼睛**永远走不到**
瞳孔、高光、上下睫毛的拆分。现在左右侧判定统一复用 `_side_suffix`，长短后缀都能
命中；虹膜余量保留输入键名，避免打断下游 `irides_*` 绑定。

拆开之后还有两处连带依赖必须一起补：

- 闭眼图（`eyelid_*`）原本从 `irides_*` 里取「暗且各通道接近」的睫毛线像素；瞳孔被
  移走后 iris 只剩亮部，闭眼图会直接合成失败。现在 `EYELID_SOURCES` 把瞳孔/高光
  子层一起纳入眼球合成。
- `STANDARD_LAYER_ORDER` 里只登记了 `*_left/_right` 长名，而拆分产物是 `*_L/_R`。
  未登记的层会被排到最上层——瞳孔、高光、上下睫毛会盖住头发和衣服。现在两套后缀
  都登记。

### 2. 分层元数据不再被后端重组丢掉

`semantic.py` / `sam2_gd.py` / `l2d_sam.py` 三个后端在导出时手工重组字典（后两者已于
2026-12-15 按产品决定移除，本条为历史记录），遮挡补全
（`completed_pixels` / `completion_method` / `completion_confidence`）、拆分降级
（`split_warnings` / `split_limited`）、来源与置信度等字段被漏掉，质量证据到了 PSD
阶段已经不存在。现在导出字典以 `**info` 打底，公共字段保持原有覆盖优先级。

### 3. PSD 层序：分组按绘制顺序，并用合成像素验收

`core/psd/creator.py` 之前按「组顺序 + 组内顺序」落盘：同一语义组在绘制顺序里出现
两次时会生成两个同名组，但组的相对位置没有按 `draw_order` 重排，于是前后遮挡可能
与 manifest 不一致。现在创建完分组后按绘制顺序重新插入，空组仍留在末尾。

验证方式也改了：`validate_psd_roundtrip` 直接比对「实际组段 + 叶层顺序」，不再把
manifest 按组权重排序后比较（旧口径会掩盖跨组错位）。`core/workflow.py` 的层序契约
同样改为直接比较 PSD 叶层顺序与 `draw_order`。

新增的回归用例会用半透明图层做**实际合成像素**比对，覆盖：同组前后、跨组前后、
双向 `draw_order`、交错组（A→B→A）。

**已知限制**：PSD 树无法同时表达「任意交错绘制顺序」和「每个语义组只出现一次」。
同一语义组在绘制顺序里被打断时，会产生多个同名组；这是保留绘制顺序的代价。

### 4. 显式占位图不再冒充真实立绘

`--provider local_placeholder` 是自己选的离线兜底，但之前 Python 工作流只把 provider
名写进 `steps.generate`，Go API 也没有据此设置 `fallback`，前端「离线占位图 —— 这不是
AI 生成的人物」横幅因此不会出现。现在工作流在 metadata 标记时写入
`steps.generate.local_placeholder`，Go 响应把 `fallback` 与原因一起返回，并随历史记录
落盘。

### 5. 动作末帧对齐实际时长

`Motion3Builder.sample_times` 与分段采样的末帧取 `round(duration*fps)/fps`，在时长
不是帧长整数倍时会**提前结束**（例如 1.0s @ 30fps 得 1.0，而 1.02s 得 1.0）。现在
末帧显式对齐 `duration`，避免动作循环边界上少一帧。

### 6. 安全审计脚本失败即失败

`web/scripts/security-audit.mjs` 原先直接读 `report.metadata.vulnerabilities`，
`npm audit` 返回错误对象或缺字段时会抛类型错误或误判为通过。逻辑抽到
`security-audit-report.mjs` 的 `assessAuditReport`，缺元数据一律 fail closed，
并补了 4 条 Node 测试。

### 7. 完整改动清单

| 模块 | 文件 | 改了什么 |
| --- | --- | --- |
| 眼部细分 | `core/segment_engine/part_split.py` | `split_eye_details` 用 `_side_suffix` 匹配虹膜/睫毛键，兼容 `_left/_right`；虹膜余量写回原键名；睫毛拆出 `eyelash_upper_*` / `eyelash_lower_*` |
| 层序与眼睑 | `core/segment_engine/composer.py` | `EYELID_SOURCES` 纳入瞳孔/高光子层；`STANDARD_LAYER_ORDER` 补齐 `_L/_R` 后缀的虹膜、瞳孔、高光、睫毛层 |
| 分层元数据 | `core/segment_engine/semantic.py`（当时还含已于 2026-12-15 移除的 `sam2_gd.py`、`l2d_sam.py`） | 导出字典以 `**info` 打底，保留补全/降级/来源/置信度字段 |
| PSD 创建 | `core/psd/creator.py` | 校验 `draw_order` 唯一且完整；按连续组段创建分组，再按绘制顺序 `psd.insert(0, …)` 重排；空组保留在末尾 |
| PSD 回读 | `core/psd/validator.py` | 直接比对「组段 + 组内叶层顺序」，移除按组权重重排的旧口径；新增根层非组、嵌套组、组可见性、组成员检查 |
| 工作流契约 | `core/workflow.py` | 层序契约改为直接比较 PSD 叶层顺序与 `draw_order`，新增 `manifest_psd_draw_order_mismatch`；`steps.generate.local_placeholder` 透传 |
| API | `api/services/image_generator.go` | 占位图 provider 或标记命中时返回 `fallback` 与中文原因 |
| 动作 | `live2d_builder/motion/motion3.py` | 两处 `sample_times` 末帧显式对齐 `duration` |
| 安全审计 | `web/scripts/security-audit.mjs`、新增 `security-audit-report.mjs` | 抽出 `assessAuditReport`，错误/缺元数据时 fail closed |
| 测试 | `tests/unit/test_psd_creator.py` 等 7 个文件、`image_generator_partial_test.go`、`security-audit.test.mjs` | 见下节 |

### 8. 测试与验证证据

**本机全量回归**（Python 3.14）：

```
python -m pytest tests -q -p no:cacheprovider
1984 passed, 74 skipped, 2 warnings in 2070.07s (0:34:30)
```

两条 warning 均为单色图触发 KMeans 的 `ConvergenceWarning`，与本次改动无关。

**本次新增/收紧的定点用例**：

- `test_psd_creator.py`：8 个新增测试函数（参数化会展开为更多实例），全部做**实际
  合成像素**比对——同组正反双向、跨组双向、交错组 `A→B→A`、空组保留、重复
  `draw_order` 拒绝、合成遮挡。
- `test_psd_validator.py`：组段顺序、组内顺序、根层/嵌套组/可见性异常。
- `test_workflow_partial.py`：显式 `local_placeholder` 必须写进工作流步骤。
- `test_part_detail_split.py`：参数化覆盖 `L/R` 与 `left/right` 两套后缀。
- `test_segment_engine.py`：睫毛线测试改为按 `order` 合成整只眼睛后逐字节比对。
- `test_motion3.py`：非整帧时长（1.02s @ 30fps）末帧必须等于 `duration`。
- `security-audit.test.mjs`：正常报告、错误对象、缺统计、high/critical 命中 4 条。
- `image_generator_partial_test.go`：`TestBuildWorkflowResponseMarksLocalPlaceholder`。

**CI / 发布验证**：

| 检查 | 结果 |
| --- | --- |
| Python Tests 3.11 / 3.12 | success |
| Go API Build & Test | success |
| Next.js Build | success |
| Build Windows NSIS Installer | success |
| Create Release | success |
| Tauri 构建 | success |

### 9. 升级、回退与已知限制

**升级**：直接覆盖安装 beta.3 即可。本版没有数据格式或目录结构迁移，历史作品与
manifest 保持可读；beta.2 生成的作品不需要重新生成。

**回退**：安装 beta.2 或 `v0.10.12` 覆盖即可。已生成的 PSD 不会因回退损坏；但本次
修复前导出的 PSD 仍可能带着旧的层序问题，需要用 beta.3 重新导出才能得到正确遮挡。

**已知限制**（本版未成立，不做夸大）：

1. PSD 树无法同时表达「任意交错绘制顺序」和「每个语义组只出现一次」。同一语义组在
   绘制顺序里被打断时会生成多个同名组——这是保留绘制顺序的代价。
2. 本机 Go 模块缓存损坏（`golang.org/x/sys`、`golang.org/x/net` 缺生成文件），
   `go test ./services` 无法本地编译；新增 Go 用例的结论来自 CI，不是本机复现。
3. 本版没有重新生成真实角色 PSD 并目视验收；遮挡补画质量仍按既有结论保留，未重新评估。
4. 尚未在 Cubism Editor 中打开本版导出的 PSD 做人工检查。
5. `v0.10.12-beta.3` 的 Release 页面当前由 GitHub 自动生成说明，只列出了合并的 PR，
   **不包含本次直接提交到 main 的改动**；本文件即是对应的详细更新日志。

---

## [v0.10.12] — 2026-11-21 — 装一次就不用再手动升级

> 本节只写**已经当场实测成立**的事，以及**明确还没成立**的事。
>
> **主线**：桌面端接入 Tauri 官方 updater。启动后后台检查 GitHub Release 的
> `latest.json`，版本更高就下载、用内置公钥验签、安装并重启；任何失败只写 stderr，
> 不影响主程序启动。发版链路同时打通：推 tag → CI 构建 NSIS → 产出 `.nsis.zip` /
> `.sig` / `latest.json` 并挂到该 Release。
>
> **分层侧**：`ParamArmLA/LB/RA/RB` 以前只写在绑定表 `ROTATION_KEYFORM_PARAMS` 里，
> 没进标准参数表。绑定逻辑是「先查参数表再绑」，查不到就静默跳过 —— 于是手臂即使
> 拆成独立图层也永远不会被驱动。本版把四个参数声明进标准表，并补上了缺失的
> `ArmRotation_L/R` 变形器，**上臂现在真的能绕肩转动**。
>
> **CI**：修掉两处让构建必挂的问题（第 3 节）：`core/workflow.py` 缺 `Tuple` 导入，
> 3.11/3.12 在收集期就 NameError（本机 3.14 的惰性注解把它藏住了）；
> 装配运行时依赖的 onnxruntime GitHub zip 资产根本不存在（404），改用 NuGet 官方包。
>
> **已知限制（本版未成立）**：① **前臂**（`ParamArmLB/RB`）仍是死参数：它要求把
> 小臂/袖口/手从上臂变形器里拆出来另挂一条 rotation，而这正是「腕口被拉开」那条
> 事故的成因（见 `deformers.py` 的注释），属独立改动；② 本图没有左臂，因此
> `ParamArmLA` / `ParamShoulderL` 也是死的 —— 那是缺画，不是缺功能；
> ③ 分层质量门仍把 amodal 补全造成的层间覆盖记成 defect（判定口径之争，非本版引入）。
>
> **打包状态**：本版安装包由 CI 在 tag 构建时产出，本机未验证安装。

### 1. 桌面端：启动即检查更新

`desktop/src/lib.rs` 新增 `check_for_updates`，在 `setup` 末尾用
`tauri::async_runtime::spawn` 起一个后台任务：

1. 读 `plugins.updater.endpoints` 的 `latest.json`（`releases/latest/download/…`）；
2. 比版本，本地不低就直接返回；
3. 高则 `download_and_install` → `app.restart()`。

后台是真的后台：后端等待、窗口创建、启动页轮询都不受它影响；网络超时或验签失败
只打一行 `[updater] …`。签名公钥在 `desktop/tauri.conf.json` 的
`plugins.updater.pubkey`，私钥只存在于 GitHub secret 与本机 `~/.tauri/`，不入库。

### 2. 手臂：参数声明 + 缺失的转动变形器

`live2d_builder/blendshapes/parameters.py` 增加 `ParamArmLA/LB/RA/RB`
（±30，量纲 1 单位 = 1 度，与 `ParamAngleZ` 一致）。

只加参数还不够：`DEFAULT_ROTATION_DEFORMERS` 里当时只有 `HeadRotationZ`，手臂图层
全被 `ShoulderLift_*` 占用（`claimed` 先到先得），没有任何 rotation 去转它们。
本版新增 `ArmRotation_L/R`，做成**空成员的父级**（`under` 链转整棵子树），
`ShoulderLift_*` 挂到它下面 —— 手臂三层仍共用同一条抬落 warp（拆开必在腕口裂缝），
转动则在更上层整体带过去。这条「rotation 父 = warp」的边 2026-11-10 已用官方 Core
逐像素验收过（见 `moc3_pipeline._cross_type_edge`）。

实测（当时的 `sam2_gd` 后端，36 层，官方内核逐像素比对；该后端已于 2026-12-15 移除）：

```
bindings: ArmRotation_R rotation ['ParamArmRA']，ShoulderLift_R 的 parent = ArmRotation_R
model3:   手臂参数 [ParamShoulderL, ParamShoulderR, ParamArmLA, ParamArmLB, ParamArmRA, ParamArmRB]
死参数扫描: ParamArmRA 动了；ParamShoulderR 仍动（抬肩未被破坏）
            ParamArmLB/RB 仍死（前臂未接线，见已知限制①）
            ParamArmLA / ParamShoulderL 死是因为本图没有左臂
```

手臂图层不存在时 `ArmRotation_*` 不会创建（`requires_deformer`），不会留下
「有滑块、拨了没画面」的空转条目。

**腿部关节（本版新增）**：此前腿部图层不属于任何变形器，走路/屈膝在结构上就不可能。
现在补了两节链：`LegRotation_L/R`（髋，枢轴 `Leg_*`）→ `LegLowerRotation_L/R`
（膝，枢轴 `Calf_*`，`under` 髋）。参数为 `ParamLegLA/LB/RA/RB`（±30，1 单位 = 1 度）。
腿部图层不存在时四条 rotation 不创建（走 `rotation_skipped` 并带原因），半身像不会
多出空转滑块。

这里踩到了与手臂同一类、但是**另一层**的坑：参数进了标准表还不够，
`moc3_pipeline.ROTATION_KEYFORM_PARAMS` 里也必须有「枢轴 → 参数」的映射。
实测只加参数与变形器时，四条腿部 rotation 的 `axes` 全是空（静态）；补上映射后
`bindings.json` 才变成 `LegRotation_L → ParamLegLA` 等四条。

### 3. 两处必挂的构建修复

- `core/workflow.py` 的 `-> Tuple[int, int]` 少了 `Tuple` 导入。Python 3.14 默认惰性
  求值注解，所以本机全绿；CI 的 3.11/3.12 在 `class WorkflowEngine` 创建时求值，
  直接 `NameError`，连带 7 个测试文件收集失败（`CI/CD Pipeline` 红）。
- 装配安装包运行时要从 GitHub release 下 `onnxruntime-win-x64-1.31.0.zip` ——
  该资产不存在（实测 1.30.0/1.31.0 都是 404），`Tauri Desktop Build` 每次止步
  「Assemble desktop runtime bundle」。改从 NuGet `Microsoft.ML.OnnxRuntime/1.30.0`
  取 `runtimes/win-x64/native/onnxruntime.dll`，并更新 `scripts/windows/hashes.json`
  的 SHA256 锁定；`download_models.bat` 与 `download_deps.ps1` 的失效链接一并改掉。
  （`ort 2.0.0-rc.14` 的 `ORT_API_VERSION = 17`，最低只需要 ONNX Runtime 1.17。）

### 4. 发版流程

版本号唯一真源仍是 `core/version.py`，其余位置由 `tests/unit/test_release_version_single_source.py`
逐条对撞（本轮已同步 `api_server.py` / `api/handlers/handlers.go` / `web/package.json` /
`desktop/Cargo.toml` / `desktop/tauri.conf.json` / `desktop/Cargo.lock` / `install.py`）。

发版：`git tag v0.10.12 && git push origin v0.10.12`。只有 tag 构建会签名并生成
`latest.json`；普通 `main` 构建用 `--config` 关掉 `createUpdaterArtifacts`，
所以在没配签名私钥的仓库里也能出安装包。

### 5. FOSSA 扫描开关关闭（依赖治理改由仓库闸门承担）

FOSSA 的三个 status check 长期红叉，但根因是 **Free 计划 + 内置
`Standard Bundle Distribution` 策略**：内置模板对 AGPL 只会 Flag/Deny，而本项目
自身就是 AGPL-3.0，64 条 licensing 在仓库侧无法归零（详见
[license-policy.md](docs/license-policy.md) §1 / §5）。

本版的处理：
- 真实可修的部分已经修掉 —— `next` 升到 16.4.6，FOSSA 重扫确认 Security **9 → 2**
  （剩下两条 picomatch 无上游修复版本）；
- 负责人关闭了 licensing / security / quality 三个 **issue 扫描**开关，公共 API 实测
  三类计数均为 0，status check 不再报错；
- 依赖治理改为仓库内可复现闸门：`npm audit`、`python -m pip_audit -r requirements.txt`、
  `web/scripts/security-audit.mjs`、`scripts/check-license-bundle.sh` + `NOTICE`。

> 注意：扫描关闭只改变上报深度，不代表那 64/3/2 条被「修好」了。日后升级到可自定义
> 策略的计划后，重新打开扫描并按 [fossa-agpl3-review.md](docs/fossa-agpl3-review.md)
> 逐条处置即可恢复。

### 6. 动作库：加上挥手与走路

出厂动作此前只有 `idle / nod / look / talk`，全部只动头、躯干、眼、嘴 —— 这也是
「人物做不出复杂动作」的直接原因。本版补了两组：

| 组 | 循环 | 驱动 |
| --- | --- | --- |
| `wave` | 否（收尾回静止值） | `ParamArmRA` + `ParamShoulderR` + 头/身体微侧 + 一次眨眼 |
| `walk` | 是（首尾同值） | `ParamLegLA/RB` 髋反相摆动 + `ParamLegLB/RB` 膝盖 + 躯干起伏 + 手臂反向摆 |

两组都带 `requires` 守卫：依赖的关节参数**没有真键形**时整组不产出。这样半身像
不会得到一份「名字叫 walk、画面只有躯干在晃」的假动作 —— 与 `motion3.py` 文件头
「参数缺失的组直接跳过」的原则一致。

实测（当时的 `sam2_gd` 后端，36 层，同一张立绘；该后端已于 2026-12-15 移除）导出目录从 4 个动作变成 6 个：
`idle / look / nod / talk / walk / wave`；死参数扫描从「46 个里动 24 个」变成
**「46 个里动 30 个」**，新增可动的正是 `ParamEyeLOpen/ROpen`（探针修正后）
与 `ParamLegLA/LB/RA/RB`（髋/膝绑定）。仍不动的 16 个全部是「本图没有那份画」：
眉毛 6、独立发束 4、兽耳/尾巴 2、左臂 3、右前臂 1（见已知限制①）。

### 7. 死参数探针的误判

`tools/probe_dead_parameters.py` 以前一律把参数推到 `max`。`ParamEyeLOpen` 是
min 0 / max 1 / default 1，推到 max 等于没动 —— 于是眼睑开合被报成死参数。
现在取**离静止值最远**的那个极值，键形退化成单点（min==max==default）时跳过而不是
判死。`tests/unit/test_probe_dead_parameters.py` 锁住这四种情形。

---

## [v0.10.11] — 2026-11-02 — 自研渲染：导出的模型在浏览器里真的动

> 本节只写**已经当场实测成立**的事，以及**明确还没成立**的事。
>
> **这一版解决的主线**：v0.10.10 导出的模型在浏览器里其实不动（预览是一张会平移的贴图）。
> 现在导出附带 `bindings.json`，自研播放器按真实键形/变形器逐顶点形变，并在此之上
> 修掉了 10 处「动起来以后形象走样」的缺陷（第 11~17、19、20 节）。
>
> **同时清掉了首次使用会看到的假内容**（第 18、19 节）：`/api/models` 与
> `/api/expressions` 两份硬编码示例清单已删除；离线占位图退出默认生成路径；
> 随包 `app/` 改为先删后拷（旧构建残留不再进安装包）。
>
> **已知限制（本版未成立）**：① 转头（`ParamAngleZ`）时头作为一个整体绕颈关节转，
> 而颈/领口属躯干场 —— 下颌与领口之间仍会开约 35px 的缝，消掉它需要按高度分级衰减
> （第 20 节末）；② 物理是自研近似，不宣称与官方内核逐位一致。
>
> **本轮结案的两条**：原记的「复杂运动漏底相对静止多 12.8%，y≈1056..1076 那条带子
> 占 57%，尚未归因」—— 带子**不是层间错动**（配对距离变化 0.0016px，第 21 节把度量
> 口径也改了）；原记的「头部不随 `ParamBodyAngle*` 走」—— 头、眼球、淡入层现在与躯干
> 同场，`ParamBodyAngleZ = 10` 下 125 个层对 / 61 962 对顶点的最大开口 **0.0021px**
> （修复前 83.0px，第 20 节）。
>
> **打包状态**：**v0.10.11 安装包已于 2026-11-03 本地构建完成** ——
> `desktop/target/release/bundle/nsis/Pygmalion Studio_0.10.11_x64-setup.exe`，
> 334,483,938 B（318.99 MiB），SHA256 `d8cd9add3db47a37b7c636c5feca60f961dbd230456141b8c10bd133da0647fe`。
> 随包 `BUILD-INFO.json` 记 `git_commit=48ecf39ca923`、`git_dirty=false`，包内 `app/`
> 的 `__pycache__`/`.pyc` 实测 0/0。**装机尚未执行**（覆盖本机应用需另行确认）。

### 1. 预览不再是一张会平移的贴图

工作台预览此前只有整体移动与缩放：moc3 里编好的网格键形和 warp 变形器，在浏览器里一条都没用上。
现在导出会附带 `bindings.json`（参数 → 网格/变形器 → 键形），前端 `Live2DPlayer` 按它做**逐顶点**
形变。实测（singer 分层，浏览器内取帧对比）：`ParamEyeLOpen` 1.0 → 0.2 时睁眼/闭眼两帧在头部
包围盒内相差 615 个像素 —— 是真形变，不是位移。

### 2. 出厂 idle：幅度按语义分组，组间相位错开

- 每条曲线只走键形区间的一部分（头 ±0.18、呼吸 0.60、泪 0.05…）。此前是扫满键形
  两端 —— 头 ±30°、眼睛每 2 秒全闭一次，像抽搐。
- 眼睑开合**不走正弦**：`ParamEyeLOpen` / `ParamEyeROpen` 改成离散眨眼 —— 每个 6 秒循环
  两次，每次 0.10 s 闭合 + 0.03 s 保持 + 0.21 s 睁开。谐波压低幅度会变成「一直在眯眼」，
  读起来像人眼的是闭-保持-睁。实测出厂动作文件：181 个采样点里 161 帧完全睁开、
  2 帧完全闭合、2 次眨眼事件，首末值都是静止值 1.0（可无缝循环）。
- 静止值取**参数声明的默认值**（`ParamEyeLOpen` 默认 1.0），而不是「离 0 最近的键」；
  后者会把眼睛钉在 0.0~0.2（永远半闭）。
- 同一条波形的判据是「左右折叠 + 保留轴向」，不再是「前缀相同」：此前
  `ParamAngleX` / `Y` / `Z` 拿到逐位相同的曲线，头只在同一个平面里来回摆，读起来
  像抽搐。实测（2026-11-01，工作台预览 singer）三轴现在 min/max/首值各不相同，
  左右眼、左右眉、左右泪仍共用（`ParamEyeLOpen` 与 `ParamEyeROpen` 逐字节一致）。
- 官方内核验收（`drivers/live2d_runtime/moc3_motion_probe.py`，90 帧逐帧对账）：
  23 条曲线**全部有位移**，逐帧最大误差 < 2.5e-6，`mismatched: []`；重建出的
  `model3.json` / `moc3` / `physics3.json` / `bindings.json` / `meshes.json` 与
  出厂包逐字节相同，只有动作文件按新分组变化。

### 3. 两个文件格式硬坑（已钉进代码与测试）

- motion3.json 必须带缩进写：紧凑单行会被内核直接拒绝（`Load extra motion failed`）。
- 数值**不得**出现指数记号：`5.3e-05` 会让内核报 `Json parse error @line` 并整份拒收。
  缩窄幅度后首次出现小于 1e-4 的值，这条坑才第一次暴露；现在序列化时统一展开成十进制。

### 4. 修复：PSD 导入的 `NNN_` 图层前缀让整套绑定静默失效

PSD 导入把图层写成 `000_<name>.png`，而绑定（变形器目标、网格键形、参数带）全按语义名精确
比对。实测同一批 34 张分层：无前缀 = 11 个 warp 变形器 / 27 个可驱动参数；加前缀 = 0 个 / 6 个
—— 而构建与官方内核验收**都照样报通过**，用户拿到的是「不闭嘴、不眨眼、不呼吸」的模型。
现在 `layer_loader` 统一剥掉画序前缀（撞名时**保留原名**，绝不把两层合并），
`DeformerHierarchy` 与骨骼查找共用同一套归一化。

### 5. 动作播放器与物理：接上了，但不宣称等价

- 播放器读 `model3.json` 的 `Motions` / `Expressions`，按 `FadeInTime` / `FadeOutTime` 混合，
  待机默认开启，可关。
- 物理（`physics3.json`）是**自研近似**：链的输入/输出、方向与幅度取自物理文件，但官方求解器
  是闭源的，两者不会逐位一致 —— 这里不声称一致。

### 6. 修复：静止姿态读的是错误的字段名，呼吸从 0 起播

Cubism 的 `Parameters[].Value` 才是静止姿态，前端却读 `Default`。字段名对不上就整列退回标准表，
于是模型声明的 `ParamBreath: 0.5` 从未生效：待机淡入的头半秒胸口从 0 抬到 0.5，关掉待机时更是
一直停在吸气姿态。现在载入后按声明直接覆写当前值与目标值（实测工作台里 `ParamBreath` 静止读数为
0.5，动作首帧 0.5015）。

### 7. 修复：重新导出后点「重载」拿到的还是旧动作

`/output` 静态文件曾带 `Cache-Control: public, max-age=3600`，而产物目录是就地覆盖的：
实测重建 `singer_idle_00.motion3.json` 后，页面 `重载` 仍播着旧动作（三轴仍逐位相同）。
现在改为 `no-cache`，每次带 `If-Modified-Since` 复验：文件没变回 304，变了回 200 与新内容。

### 8. 修复：眨眼被播放器的低通抹平，表情叠在动作上只剩一成

播放器每帧把参数朝目标值做 0.15/frame 的低通，对慢速待机没问题，但快速动作被抹平：
实测动作文件里眼睑已经眨眼到 0.0，浏览器里 `ParamEyeLOpen` 最低只到 **0.3345** —— 画面上
只是眼皮抖一下。现在动作驱动的参数由动作直接写值（淡入仍按权重缓入，不会开局跳变），
低通只留给「目标值 → 当前值」的其余路径。实测最低值 0.0，关掉再开动作都能复现。

直接落值会带来另一个问题：表情每帧叠在目标值上、再等低通收敛，被动作直接覆盖后只剩 15%。
因此**当前表情覆盖的参数**仍走低通合成路径。实测（工作台预览 singer，`angry` 表情 + 待机
同时开）：`ParamBrowLY` 目标值 = 表情生效前的 0.054 + 表情增量 -0.8 = -0.7457，当前值收敛到
-0.7457（满额，不是 15%）；清掉表情后低通权重归 0，眨眼立刻恢复（最低值回到 0）。

### 9. 修复：「当前帧」导出的是一张全透明 PNG

预览的「当前帧」按钮直接读画布：`canvas.toDataURL()`。Pixi 建应用时没开
`preserveDrawingBuffer`，WebGL 在合成后就把缓冲清空了 —— 实测同一时刻，画面上
165×444、11 238 个不透明像素，导出的 PNG **0 个不透明像素**（4.3 KB 空图），而
按钮还照样下载，看起来像「保存成功了」。现在导出前由播放器显式渲染一帧再读像素
（`Live2DPlayer.captureFrame()`），实测导出图 11 338 个不透明像素（58.9 KB）。

### 10. 修复：待机开着时，面捕 / 麦克风写进去的值下一帧就被动作抹掉

「面捕」「麦克风」把参数写进目标值，而 idle 动作**每帧都会把同一批目标值覆盖成
动作自己的采样**。实测（工作台预览 singer，待机开启）：每帧写入
`ParamAngleX = 25`（面捕就是这么写的），读数最大只到 **4.505** —— 正好是 idle
自己的行程，界面上等于没反应；嘴唇同理。

现在 `setParameters()` 写过的参数会被记为「外部输入」，在 0.25 秒内动作不覆盖它
（摄像头 30 fps、麦克风按 rAF，都不保证每帧都写；窗口让空帧沿用外部值，输入一停
又自动交还给动作）。实测同一段写入：`ParamAngleX` 最高 24.998；停写 10 帧仍停在
25，随后回到 idle 区间（5.39 → 3.51）；按 30 fps 写 `ParamMouthOpenY = 0.9`
时读数到 0.9。

### 11. 修复：动起来以后人物形象走样（两处，都不是「画风问题」）

**a. 躯干侧摆把整个人转得脚底打滑。** `ParamBodyAngleZ` 绕 Body 枢轴转动整条下半身，
枢轴到鞋有 600px 力臂。它此前跟其他身体轴共用 0.20 的 idle 幅度，实测 ±2° 时
12 帧里鞋的质心左右甩 **41.1px**（占身高 1.9%），脸的质心只动 6.6px —— 观感是
脚在原地滑步。现在单独收窄到 0.05（±0.5°），同一测量落到 **10px** 量级，且仍
严格小于 `ParamBodyAngleX` 的幅度（`tests/unit/test_motion3.py`）。

**b. 每个部件的网格沿轮廓被蚀掉约 1px，相邻部件之间漏出背景。** 轮廓顶点落在最外侧
像素的**中心**，GPU 按像素中心判定三角形归属，于是最外那一行/列永远画不到；再用
掩码质心过滤三角形，紧贴边界的三角形整片被丢。实测（singer 分层 1024×1536、
按 GPU 口径离线逐个三角形复算导出模型的静止画面）衣服上摆/腰带（477 行）、腰带/裙摆（506 行）、
裙摆/裙边（833 行）**整行**丢失，其余部件沿轮廓各少一圈：全画面丢失
**49 879 / 470 723 像素（10.60%）**。静止时是几条细亮缝，动起来部件一错位就时隐时现。

三处协同修复：图层沿轮廓外扩 1px（`live2d_builder/mesh/edge_bleed.py`，取邻域最大
alpha，渐变层不会被填成硬边）；三角化质心判定用向外放 1px 的掩码
（`MeshGenerator.FILTER_PAD_PX`）；`approxPolyDP` 的弦高误差从 12px 收到 1px
（`CONTOUR_EPSILON_PX`，此前矩形轮廓会被斜切成四边形、整列墨水落到网格外）。
同一测量：丢失降到 **4 945 像素（1.05%）**，上述三行分别只剩 19 / 12 / 7 像素；
剪影按外扩量整体大 1px（13 791 像素的外圈，约等于所有部件的轮廓周长），这是外扩
的定义本身带来的，不是位移。重建后的 moc3 / model3 / physics 仍通过官方 Cubism
Core 验收（11 个变形器编译、`runtime_ready`、动作与物理逐帧对账一致）。

浏览器内 34 层实跑（同一张立绘，静止 / 头左转 / 头右转 / 躯干侧摆四姿态，统计
「被前景包住、但颜色等于背景」的像素）：旧模型静止 9 388，躯干侧摆时涨到
**11 241（+20%）**；修复后四个姿态稳定在 **2 272 ~ 2 330**，剩下的都是原画里本来
就透出来的发丝缝隙。

### 12. 修复：转头时五官相对脸滑动（头部的每块网格各用各的尺度）

`head_angle_keyforms` 的弧位移与透视深度此前按**这块网格自己的包围盒**算：245px 的
脸和 10px 的嘴各得一套 `shift` 与 `depth`。同一个 `ParamAngleY = 30`，两块网格走的
根本不是同一个变换。实测（singer 分层导出件，把一套头部变换最小二乘拟合到全部头部
网格后再看残差）：旧产物全局 **8.47px**，`mouth` 33.26 RMS / 40.10 最大、
`nose` 15.92 / 21.15 —— 嘴相对脸滑出 1/10 个头的宽度。

现在整颗头共用一个尺度：`head_assembly_span()` 把全部随头动的网格并起来取 (宽, 高)
（`build_rig_spec` 只算一次，传给每个头部网格）。同一测量：全局 **RMS 0.000px**
（p95 0.001、max 0.001）；拟合出的 `shift_x = 13.72 = 343 × 0.04`、
`depth = 1372 = 343 × 4`，343px 正是并集宽度 —— 证明确实用的是同一个尺度。

浏览器内实跑（同一个播放器、同一套参数写入，各部件质心相对脸质心的位移，模型单位）：

| 姿态 | 嘴 旧 → 新 | 鼻 旧 → 新 |
| --- | --- | --- |
| `ParamAngleY = +30` | 25.47 → **5.64** | 14.32 → **5.98** |
| `ParamAngleY = -30` | 33.83 → **2.98** | 24.29 → **3.99** |
| `ParamAngleX = +30` | 22.36 → **1.02** | 1.39 → **0.26** |
| `ParamAngleX = -30` | 22.35 → **1.02** | 1.40 → **0.26** |

侧转（`ParamAngleZ = 30`）两个模型的读数逐位相同，嘴 / 鼻 / 眉与 30° 刚体旋转的理论
值吻合到 0.01px —— 这条路径没有被改动。左右眉另有 `BrowMove_L/R` 变形器叠加，残差
从 ≤19.7px 降到 ≤7.5px。

**同一处修复的第二段：眼白与虹膜此前完全不随头转。** 一块网格只能挂一条键形带 ——
眼球已占用双眼球键形（`ParamEyeBallX/Y`），`eye_track_keyforms` 命中后
`head_angle_keyforms` 对这一层直接跳过；一块网格也只能挂一个变形器，而眼球挂在
`EyeBlink_L/R` 上。于是头部任何姿势下眼球的位移都是 **0px**：`ParamAngleY = 30` 时
脸在同一点移 12.02px、上眼睑移 15.10px，眼睛在眼眶里向后滑；侧转时更明显 —— 整颗
头转了 38.90px，眼球原地不动，眼睛里外里外错位一大截。变形器父子链这条路走不通：
导出件里 11 个变形器的 `parent` 全是空串，`build_deformers` 没有把它传给编译器。

现在 `EyeBlink_L/R` 换成 `eye_head` profile：眨眼（`ParamEyeLOpen/R`）与头部三轴合成
一条 **4 轴、54 键** 的变形器带，用的头部变换与键形完全同源（同一个 `head_span`、
同一个枢轴、权重 1.0）；头部信息不全时退回只眨眼，不会把眨眼一起丢掉。控制网格
从 2×2 点加密到 4×4 —— 实测 1 格时透视项被双线性近似掉 0.35px，3 格降到 0.07px，
再加密（5 格）无改善，所以停在 3 格。

「眼球相对同一位置的脸」的位移差（导出件按运行时顺序复算：键形混合 → 变形器链）：

| 姿态 | 眼白 旧 → 新 | 虹膜 旧 → 新 |
| --- | --- | --- |
| `ParamAngleY = +30` | 12.04 → **0.07** | 12.20 → **0.04** |
| `ParamAngleY = -30` | 7.46 → **0.07** | 8.07 → **0.04** |
| `ParamAngleX = +30` | 5.01 → **0.15** | 4.54 → **0.10** |
| `ParamAngleZ = +30` | 38.90 → **0.00** | 39.89 → **0.00** |

浏览器内实跑（同一张导出件、同一个播放器、同一套参数写入）：`ParamAngleY = 30` 时
上眼睑 15.10px、眼白 **14.79px**、虹膜 **14.93px**（修复前两者是 0px）；眨眼仍把
眼白纵向压到 49px → 3.9px（右眼 3.8px）；眼球跟踪（`ParamEyeBallX = 1`）虹膜仍走
6.00px，与修复前逐位相同；眨眼与转头同时施加时眼白保持收拢（纵向 4.46px），两者
没有互相抹平。同一播放器里按「每个顶点取最近 24 个脸部顶点拟合仿射」再测相对脸的
滑动：眼白 / 虹膜 / 上眼睑在 `ParamAngleX/Y = ±30` 下都 **≤0.25px**、`ParamAngleZ`
下 **0.00px**（此前眼球是 12~40px 的整段滑移）。

代价：`singer.moc3` 445 632 → 460 160 字节（+3.3%），变形器仍是 11 个，
`runtime_ready` / `official_core_consistent` / `motion_verified` / `physics_verified`
全部通过。

### 13. 修复：`npm run dev` 下后端把项目根解析到仓库上一级

`DefaultConfig` 用 `filepath.Join("..", "..")` 推算项目根，前提是 cwd 在 `api/config`；
而开发形态下 `go run .` 与 `./live2d-api` 都从 `api/` 启动，算出来的根是**仓库的上一级**。
`go run` 的 exe 又在临时构建目录里，退回 exe 候选同样找不到，于是保持错误结果：

- `/api/diagnostics` 报 `output_dir` / `log_dir` 指向了仓库**上一级**目录（本地绝对路径）；
- 工作台所有 `/output/*` 请求 404（预览加载不出任何模型）；
- Python 子进程 `No module named 'core'`（GPU 探测、图像上游查询全失败）。

现在项目根的候选里先放 cwd 及其至多三层祖先，再退回 exe 位置与容器约定路径。
实测同一启动方式下 `output_dir` 回到仓库 `output/`，`singer.model3.json` 从 404 变 200，
页面 34 个 artMesh / 11 个变形器正常装配。新增 `api/config/dev_root_test.go`：
用临时目录摆出 `<root>/core/workflow.py` + `<root>/api/` 再 `t.Chdir`，断言 `scripts_dir`
与 `output.base_dir`；把新增的祖先遍历注释掉后该测试失败（实测 `scripts_dir` 退回
`<root>` 的父目录），恢复后通过。

### 14. 修复：腮红与泪痕在任何头部姿势下原地不动

扫完全部头部姿势后发现：`ParamAngleX/Y/Z = ±30` 下 `cheek` / `tear_left` / `tear_right`
的位移是 **0px**（同一姿势脸移 13.15px、嘴 31.68px）。腮红和泪痕留在原地，脸转开就
露出一块浮在半空的淡色 —— 静止时它们不透明度为 0 看不出来，一开 `ParamCheek` /
`ParamTears` 就穿帮。

原因不在头部变换：这三层用的是**不透明度**键形（`ParamCheek` 0→1、`ParamTears`
0→1），网格的键形带被它占满，`head_angle_keyforms` 在这一层被 `continue` 跳过；
一块网格又只能挂一个变形器，而它们没有任何变形器。头部三轴无论怎么转都到不了。

现在新增 `head` profile：一条只含头部三轴（`ParamAngleX/Y/Z`）的 warp，头部变换与
键形同源（同一个 `head_span`、同一个枢轴），挂成 `CheekFollow` / `TearFollow`
（4×4 控制点、父级 `Face`）。头部信息不全（缺 Head 关节 / `head_span` / 角度参数）
时**不假装能跟**：该层退回静态网格，跳过理由进构建日志与 `build_meta.json` 的
`deformers_uncompiled`。

浏览器内实跑（同一张导出件、同一个播放器；按**每个顶点**取最近 24 个脸部顶点拟合
仿射后看残差，模型单位）：

| 姿态 | `cheek` 位移 旧 → 新 | 残差 新（max） | `tear_left` 新（max） | `tear_right` 新（max） |
| --- | --- | --- | --- | --- |
| `ParamAngleY = +30` | 0 → **10.74px** | 0.284 | 0.264 | 0.215 |
| `ParamAngleX = +30` | 0 → **1.18px** | 0.251 | 0.257 | 0.309 |
| `ParamAngleZ = +30` | 0 → **25.60px** | 0.001 | 0.001 | 0.001 |

同一次测量里键形驱动的 `nose` 是 0.263、`mouth` 0.202 —— 变形器版的腮红/泪痕
落在同一水平，即**没有额外的滑动**。不透明度键形没有被挤掉：`ParamCheek = 1` 时
cheek alpha = 1（静止 0），`ParamTears = 1` 时左右泪 alpha 都是 1；与 `ParamAngleY = 30`
同时施加时 alpha 仍为 1、位移仍是 10.74px，两者互不覆盖。

控制网格试过 8 列（腮红横跨 175px）：残差 max 0.211 / rms 0.151，4×4 是 max 0.285 /
rms 0.120，差别在测量噪声内，所以留在 4×4。（此前用「整块取一个仿射」量到 2.5px，
那是度量本身的仿射近似误差 —— 同一个度量在键形网格上也会给出同量级的数，已改用
逐顶点拟合。）

代价：`singer.moc3` 460 160 → 467 584 字节（+1.6%），变形器 11 → 13 个，
`runtime_ready` / `official_core_consistent` / `motion_verified` / `physics_verified`
全部通过、`moc3_dropped: []`。

### 15. 修复：肩抬起时腕口裂开、头顶的配件错位（都在 `deformers.py`）

**a. 肩部升降只抬了上臂，袖口与手留在原地。** 手臂、袖口、手是三层独立图层；`ShoulderLift_L/R`
的目标里只有 `arm_L/R`（以及本图集里不存在的 `sleeve_L/R`），袖口与手没有挂上任何变形器。实测
（singer 导出件，物理关掉、`ParamShoulderL = 1`）：`arm_L` 抬 38.40px，`cuff_L` / `hand_L` 位移
**0px**；`ParamShoulderR = 1` 时 `arm_R` 抬 56.88px，`cuff_R` / `hand_R` 0px —— 整条小臂被拉走，
腕口裂开一道随参数变化的缝。现在袖口与手挂在**同一条**变形器上（同一条变形器共用同一个网格
范围，逐顶点位移完全相同）。同一测量：`ParamShoulderL = 1` 时 arm / cuff / hand 都是
**[0, −47.76]**，`ParamShoulderR = 1` 时是 **[0, −64.80]**，`ParamShoulderL = −1` 时都是
**[0, +47.76]**。幅度比修复前大（L 38.40 → 47.76，R 56.88 → 64.80）是因为尺度取成员并集的
包围盒：袖口与手在腕部以下，并集更高；12% 的抬升比例没有改。L/R 幅度差（47.76 vs 64.80）
来自左右手臂成员的高度的差异，是既有的不对称，本轮不动。

出厂 idle 的呼吸只驱动到 `ParamBreath` 0.33~0.80 → `ParamShoulderL/R` 0.069~−0.124，
即抬落约 5~6px；修复前这 5~6px 的抬落里，袖口和手是一动不动的那一部分。

**a 的代价（实测）**：手臂图层本身含腕垂的纱料，抬起时它整块跟着走，原来压在纱下的背景
会露出来。把舞台渲染到透明画布、数「被前景完全包住的透明像素」（半分辨率，静止 1729）：
`ParamShoulderL = 0.1 / 0.3 / 1.0` 时是 1813 / 2456 / 4232，`ParamShoulderR = 1.0` 时
3719 —— idle 幅度下只多 84px，看不出来；拖到满幅是「抬臂后臂下露背景」，需要躯干侧有
补面才能消掉，本轮不做。

**b. `accessories` 写死成 `Torso`，头顶的发片跟着躯干走。** 分层器把认不出的零件都塞进
`accessories`，它是一个**通用桶**（可能是头饰、耳饰、项链、手链），写死骨骼必然会在某些
图集上错。singer 里这一层是头顶 y 15..58 的一撮头发：`ParamBodyAngleZ = 10` 时它移
**78.19px**（`ParamBodyAngleZ = 6` 时 47px），而同一张图上的脸与头发 0px —— 头顶浮着一块
错位的补丁。现在这层交给位置推断（`_infer_from_centroid`）：质心落在头段就归头部总成，
落在胸腰段就归躯干。同一测量：`ParamBodyAngleZ = 6 / 10` 下 accessories **0px**。

写死移除后暴露一个副作用：它此前撑高了 `Torso` 的关节点。`get_bone_positions` 用「归到某骨骼
名下的图层质心」当关节，图层表里 `accessories` 排在最后，于是 `Torso` 的关节被顶到了头顶
(500.28, 40.40)，头发顶点按距离被大量分到 `Torso` 的权重上 —— 这就是修复前 `ParamAngleZ = 30`
时 `hair_front` 只走 11.81px 的原因（脸 13.15px，两者对不上同一个旋转）。

**位置推断的顶段因此必须判 `Hair_Top` 而不是 `Head`。** 中途一次改法是「顶段 → `Head`」，
结果 `Head` 是头部转动的枢轴、被头顶图层质心顶到头皮：`ParamAngleZ = 30` 时脸被甩出
**61.90px**（枢轴正确时 15.56px），整颗头绕头皮画圈。`Hair_Top` 与 `Head` 同属头部总成
（键形带、权重完全一致），但不参与枢轴测量。回归测试：
`test_top_layer_does_not_drag_the_head_pivot_to_the_scalp`。

浏览器内实跑（同一张导出件、同一播放器，物理关掉逐姿态喂参数）：`ParamAngleZ = 30` 时
accessories 移 [74.55, 20.75]、`hair_front` [56.90, −1.20]、脸 [15.56, 7.87]、`hair_back`
[4.10, −71.64] —— 把脸的最小二乘仿射拟合出来再逐顶点看其余各层，accessories / 头发 / 五官 /
腮红 / 泪痕的残差**全为 0.00px**，拟合矩阵各层都是 [0.866, −0.5; 0.5, 0.866]，即整颗头
共用同一个 30° 刚体旋转。`ParamAngleY/X = 30` 的残差仍是 1~6px 的透视项（`hair_back` 最大
16.39px，处于离脸最远的后发），属既有近似，本轮不动。

**仍不成立的一处（测得，未修）**：`ParamBodyAngleZ` 只动脖子与躯干，头不跟（`= 10` 时脖子
32.16px、脸 0）。出厂 idle 里这个参数只有 ±0.5，折算 ≤1.6px，画面读不出来；要修得让头部
总成再挂一条身体轴，本轮没有证据支持先动它。（`ParamBodyAngleX/Y` 那条已经修掉了，
见下一节。）

### 16. 修复：躯干倾摆只动衣服，手臂与脖子留在原地

`ParamBodyAngleX/Y`（身体前后/左右倾）与 `ParamBodySway`、`ParamBreath` 都压在
`BodySway` 这一条变形器上，而它的成员只有 `clothes_top` / `waistband` / `collar` 三层。
于是实测（singer 导出件，`ParamBodyAngleY = 10`）：领子横移 **26.03px**、上身衣服
**14.67px**（这两个数不同只是因为它们的墨迹在不同高度上，形变本身沿高度线性），
而**脖子、手臂、袖口、手全是 0px** —— 衣服整件从脖子上滑走，肩窝处袖线与手臂断开。
根因是形变量按「该变形器成员范围的宽度 × 该点离胯部的深度」算，每条变形器各用自己的
范围，两块网格之间从来对不上。

三处一起改：

- **脖子挂进 `BodySway`**：领口画在脖子上，两者必须在同一条变形器上。脖子的
  `ParamBodyAngleZ` 键形带不受影响（键形带与变形器是两层）。
- **新增 `lift_lean` profile**：肩部那条变形器（手臂 + 袖口 + 手）同时接住躯干的四个
  倾摆轴，抬落仍按它自己的成员高度算（幅度不变：`ParamShoulderL = 1` 还是 [0, −47.76]）。
  身体轴参数不全时**退回只抬肩**，不会把抬肩一起变成静态。
- **倾摆改用共享尺度**：`_body_lean_rect()` 把所有会随躯干倾摆的变形器的成员并起来算
  (宽, 高, 胯部 y)，`torso` 与 `lift_lean` 共用 —— 与第 12 节 `head_span` 同一个道理。
  倾摆沿 y 线性，2 行控制网格能精确表示，所以手臂那条更粗的网格不会失真。

自证（同一张导出件、同一播放器，物理关掉，`ParamBodyAngleY = 10`）：10 块身体网格
（脖子 / 领子 / 上身衣服 / 腰带 / 左右手臂 / 左右袖口 / 左右手）共 **3 073 个顶点**，
把横向位移对 y 做一元线性拟合，得到**同一条** `dx = 2.431 − 0.0542·y`，
残差 **rms 0.41px、max 1.11px**（修复前这 10 块里有 7 块是恒 0，同一条拟合的残差是
20~33px 的整段滑移）。各层质心位移因此不同（领子 33.54、上身衣服 25.39、脖子 27.36、
手臂 21.77/20.99、袖口 12.39/4.22）只因为它们的墨迹本来就在不同高度上 —— 深度是按高度算的。

漏底计数（把舞台渲染到透明画布、数被前景完全包住的透明像素；两轮各以本轮静止值为基准）：
修复前 `ParamBodyAngleY = ±10` 相对静止 **+739 / +901**，修复后 **−78 / −91** ——
倾摆不再制造新的洞，反而因为手臂与衣服一起走而盖住了原先滑开露出的背景。

代价：`singer.moc3` 481 792 → **516 352** 字节（+7.2%，两条肩部变形器从 3 键变 243 键），
变形器仍是 13 个、`deformers_uncompiled: []`、`deformers_static: []`、`moc3_dropped: []`，
`runtime_ready` / `official_core_consistent` / `motion_verified` / `physics_verified` 全过。
顺带把 `_member_rect` 与循环里内联的静止范围计算合并成 `_rest_rect` / `_all_rect` 两个出口，
共享尺度与变形器网格从此取自同一份定义。

### 17. 复杂运动实测：把整条腰裂开的缝修掉，并把「形象有没有被破坏」变成可复用的度量

按「动起来以后形象不能走样」这条要求，对导出件做了一轮**逐帧**实测。度量三件东西：

1. **逐网格三角形**：8 817 个三角形逐个比静止形与形变后的有向面积与边长 ——
   翻面（面积符号改变）＝画穿，压扁（<5%）＝挤没，边长拉伸比＝扯开。
2. **夹缝**：把舞台渲到透明画布，逐列 / 逐行扫描「两侧都是不透明、中间是背景」的段。
3. **参数确实在动**：每一轮都回读 9~10 个参数的 min/max，否则整轮测试是空的。

第 3 条当场抓出自己的坑：探针脚本给 `externalHold` 写了 `1e9`，等于永久钉住参数，
第一次跑的「待机 600 帧」其实**一个参数都没动**（min==max 全为 0）。度量本身还踩过两个坑：
`extract.canvas(stage)` 的包围盒随姿态变，绝对像素数不可比（改成固定 512×768 直接读画布）；
「被前景完全包住的空洞」会漏掉两端通到体外的**贯通缝**（所以才加逐列 / 逐行扫描）。

**实测结论**（singer 导出件，1024×1536）：

| 场景 | 翻面 | 压扁 | 夹缝相对静止 |
| --- | --- | --- | --- |
| 56 个单参数极值 | 0 | 0 | — |
| 11 个人手组合姿态（头+身+肩+嘴+眼同时） | 0 | 0 | — |
| 出厂待机 600 帧（动作 + 物理开，9 个参数实测在动） | 0 | 0 | **+197（+0.9%）** |
| 28 参数多频正弦驱动 600 帧（60% 幅度） | 0 | 0 | +3 073（+12.8%） |
| 同上，100% 幅度 × 3 频 | 1（1 px² 的发丝碎片） | 0 | +6 341（+27%） |

单参数极值里剩下的拉伸都是设计内的：张嘴时口内纵向 5.0×（`MOUTH_CAVITY_STRETCH`）、
闭眼时眼球压到 0.077×（`EYE_CLOSED_SCALE`）、`ParamMouthSize = −1` 横向 0.65×。
把面积 <1 px² 的亚像素碎片排除之前，`ParamBodyAngleZ = ±10` 会报 6~13 个「翻面」——
逐条查下来它们的静止面积是 0.005~0.058 px²（网格里的退化窄条），不是画穿。

**修掉的那一处**：`ParamBreath = 1` 时**整条腰线裂开一道贯通背景的缝**。图上直接可见：
腰带所在的那一带每行背景像素从基线 ~270 跳到 **380 / 552 / 555 / 562 / 557**（连续 5 行、
横贯画幅）。根因是分层器切出来的衣服三段是**零重叠的硬接**
（`clothes_top` 202..476 / `waistband` 477..505 / `clothes_bottom` 506..833），
而第 16 节的共享尺度把「深度 0 的锚点」取在**成员并集的下缘** —— 手臂垂到腰以下，
并集底被拖到大腿，于是腰带下缘带着 47% 的位移从裙摆上滑开。
现在锚点只按躯干本体（`torso` profile）的成员取，腰线那一行位移为 0，缝不再开
（同一带实测回到 270..317）。回归测试
`test_lean_is_pinned_at_the_waist_not_at_the_lowest_member`：把锚点改回并集下缘即变红。

**仍未成立**：躯干倾摆时头部与头发不参与（它们只吃 `ParamAngle*`），所以 60%~100%
幅度的复杂运动下夹缝仍比静止多 13%~27%，位置散在领口 / 肩 / 腿袜交界。

**2026-11-02 归因更正 —— 上一条结论作废，它来自度量脚本自己的 bug。**
上一条记的「腿与袜反向滑开 132.9px，所以身体各层没共用同一旋转场」**不成立**。
探针里写错一行：`dxb = A.positions[bj] - r1[bj]`（拿 A 层的形变位置去减 B 层的静止位置，
而 `bj` 还是 B 层的下标），应为 `B.positions[bj]`。它凭空造出了一个"符号相反"。
当时那句「同一旋转场下相距 25px 的两点只差 θ×25≈2px、权重缩放也翻不了符号」的推理是对的，
错在把坏数据当成了证据 —— 结论先于自洽的数据落了地。

**离线反解给出的事实**：直接从导出件 `bindings.json` 把每个身体网格
`ParamBodyAngleZ = +10` 的键形顶点反解成刚体变换（`d = M·v − q` 最小二乘、`p = M⁻¹q`），
12 个身体网格（`leg_L/R`、`sock_L/R`、`clothes_bottom`、`skirt_hem`、`waistband`、
`clothes_top`、`collar`、`neck`、`arm_L`、`hand_L`）解出的全部是
**θ = 10.000°、中心 (521.9, 491.4)、残差 rms 0.000、缩放 1.0000** ——
导出件的身体旋转场本来就是刚体一致的。

所以那条漏底带（立绘 y≈1056..1076）**回到「未归因」**。已排除：① 各层枢轴不一致（刚证伪）；
② 皮肤权重造成的逐层滞后（rms 0.000 表示没有滞后）。下一步按运行时的真实顺序
（键形混合 → 变形器链）离线复算，判断究竟是 `BodySway` 倾摆把躯干从腿裙的刚体场里摘了出去，
还是扫描线切到了袜子自身的透明花边。

**2026-11-03 归因完成 —— 复算做完了，那条带子不是层间错动；真开口在头/身交界。**
新增 `tools/bindings_gap_probe.py`（`4fec9c52`）按运行时真实顺序离线重放
（变形器键形 → 网格键形 → 顶点穿变形器链），并内置两条不过即退出的自检：
默认参数重放必须回到静止（实测最大 0.0005px，来自 JSON 定点舍入）、
同一刚体场的层对距离变化必须为 0。

**先纠正度量口径本身**：上一轮（以及更早那次假证据）量的是「两层各自位移之差」，
而同一个刚体场里位移之差天生等于 `2·sin(θ/2)·间距` —— θ=10°、间距 25px 就是 4.36px，
看着就像"腿和袜在错动"。缝开没开只能看**配对距离的变化**，同一场下它恒为 0。

实测（singer 导出件，静止相距 ≤25px 的跨层顶点对，123 个层对 / 24 176 对）：

| 姿态 | 带内 y 1056..1076 的距离变化 | 全画幅最大开口 |
| --- | --- | --- |
| `ParamBodyAngleZ = 10` | leg↔sock **0.0016px**、leg↔leg 0.0011px | `hair_front ↔ accessories` **83.0px** |
| 15 参数复杂姿态（头+身+肩+嘴+眼+泪+发） | 同上，仍 ~0.0016px | `mouth_cavity ↔ clothes_top` **137.8px** |
| `ParamBodyAngleZ = 6 / 1.8`（待机幅度） | — | 头顶那条 **49.8 / 14.9px**（与角度成正比） |

**根因是两张驱动表互斥**：`head_angle_keyforms` 只给头组（脸 / 发 / 眼 / 眉 / 嘴 / 鼻 / 泪）
挂 `ParamAngle*`，而 `moc3_pipeline.py` 的 `ROTATION_KEYFORM_PARAMS` 里
`ParamBodyAngleZ` 的 `groups={"body"}`，头组不在其中。Body 枢轴实测在立绘
**(455.2, 1038.8)**（髋部），所以 10° 侧倾时颈顶要横移约 150px，而头纹丝不动 ——
领口与脸之间撕开 57px。每个身体网格解出的刚体都是 `θ=10.000°`、同一中心、
非刚体残差 ≤0.001px，所以**躯干内部一条缝都没有**，缝只在头/身交界。

`accessories`（这层实为头顶 15..57px 的一撮头发）是同一处的第二个证据：它挂在身体场上，
所以和头发分开 83px。按质心归骨的修复已在 `802952af`（2026-11-01）落地，
但 `singer_demo` 是 2026-11-01 00:00:19 生成的，没吃到 —— **重新导出即可消掉头顶这一条**，
而头/颈交界那 57px 需要真正的接线决定（头组要不要跟躯干转）。


### 18. 删掉首次使用就会看到的两份"假内容"（内置示例清单 + 离线占位图）

**a. `/api/models` 与 `/api/expressions` 连同硬编码清单一起删除。**
前者返回 8 个 Stable Diffusion 模型名（Anything V3/V5、Counterfeit、MeinaMix…），
本地生成器根本不消费模型选择；后者返回 10 条与当前加载模型无关的表情。
PRD 的 D-13 / Q-04 当初选的是「保留但标注内置示例」，实测这个决定没有解决问题：
新用户看到的仍是一份选不动的清单，只是旁边多了一句"这是假的"。
删掉后能力没有损失 —— 引擎可用性由 `GET /api/providers`（`ProviderRouter` 实测探测，
配了 Key 就变 true）提供，真表情由前端从产物自带的 exp3 读
（`web/lib/preview-runtime.tsx` 本来就是"产物优先、内置表只兜底"）。
顺带移除 `services.ImageGenerator.GetAvailableModels` 与 `models.ExpressionInfo` 两个死代码出口。

**b. 离线占位图退出默认生成路径。**
`local_placeholder` 画的是几何图形，此前排在 `ProviderRouter.PRIORITY` 末位当"最终兜底"，
代价是：**没配任何图像服务的新用户第一次点生成，会拿到一张假立绘**，
界面只能再贴一条「离线占位图 —— 这不是 AI 生成的人物」的横幅（P1-a 加的诚实标注）。
现在默认顺序里没有它：一个引擎都没配时如实失败，并说清该做什么 ——

- Python：`GenerationError` 新增机器可读的 `code`（`no_image_engine`），
  `core/workflow.py` 把它带进 `error_code`；
- Go：`services.ErrNoImageEngine` 哨兵 + handler 映射成 **400 + 可操作文案**
  （「请在『设置』里配置 Seedream / SenseNova / OpenAI 兼容端点的密钥，或在本机启动
  ComfyUI / SD WebUI」），WS 与 HTTP 两条通道同一句；
- 安全约定不变：其它错误仍然折叠成「服务暂不可用」，上游原文（可能含内部 URL/路径）
  不外泄 —— 新增 `TestOtherGenerateErrorsStayGeneric` 钉住这条。

「占位图」的前端标注**保留**：显式 `--provider local_placeholder` 仍然可用（离线冒烟、
CI 跑通主链路），那种产物仍必须自报身份。

**行为变化（要说清）**：没配图像引擎时，图形界面第一次生成现在会**直接失败**并给出配置指引，
而不是画一张假图让流程继续走。要跑离线链路请显式指定引擎。

测试口径：`test_router_priority_excludes_the_offline_placeholder`（不在默认顺序、但仍注册）、
`test_router_priority_keeps_placeholder_for_explicit_use`（显式选择仍出图且如实标注）、
`test_router_fails_with_actionable_message_when_no_engine_exists`（报错含"设置/ComfyUI"、
**且失败时不留假图**）、`test_local_only_never_calls_cloud`（本地模式下云端仍不被调用，
本机引擎没起来就失败）。两条 Go 测试覆盖新映射的正反两面。
（注：想对 `userFacingGenerateError` 做变异验证时被安全策略拦下，因此"红"是由
正反两条测试共同保证的，不是靠人为改坏代码演示出来的。）

### 19. 打包与历史：不把开发期残留留给用户

**a. `copy_app_tree` 只合并不清空 → 旧构建的文件会一路留在包里。**
`shutil.copytree(..., dirs_exist_ok=True)` 不删除目标里多出来的文件，所以：源码中
已删除/改名的模块会继续随包分发；本机跑过一次内核留下的 `__pycache__` 也照抄进包
（`ignore_patterns` 只挡住"新复制的"，挡不住"上次留下的"）。实测本机
`desktop/bundle/app` 里就有 **19 个 `__pycache__` 目录**。
现在 `app/` 先整体删除再复制 —— 它的内容全部来自 `APP_DIRS`/`APP_FILES`，是纯生成物。
新增 `tests/unit/test_desktop_bundle_clean_copy.py` 两条断言（残留源码文件 / 残留字节码），
先跑红再修绿。

**a′. 上一条只对了一半：装配过程自己会把字节码写进 `app/`。**
`smoke_test` 用**随包解释器** import 的正是 `app/` 里的源码树（`core.version`、
`live2d_builder.pipeline`），解释器顺手就把 `__pycache__` 落在包里 —— 先删后拷
只挡住了"上次留下的"，挡不住"这次生成的"。实测 v0.10.11 首次重新装配后
`bundle/app` 仍有 **10 个 `__pycache__` / 34 个 `.pyc`**。两处收口：冒烟改为
`python -B` + `PYTHONDONTWRITEBYTECODE=1`，并在冒烟之后调 `prune_bytecode` 兜底；
它**刻意只清 `app/`**，`python/Lib/site-packages` 里 wheel 自带的字节码属于上游发布物，
不在这一条修复范围内。第三条单测钉住这个边界（app 清空、site-packages 不动）。
重跑装配实测：`bundle/app` 的 `__pycache__`/`.pyc` 计数 **0/0**，9 项必装全部可导入，
`ort_providers` 仍是 `['DmlExecutionProvider', 'CPUExecutionProvider']`。

（这一轮还踩到一次只有真装配才会暴露的低级错：上一条给 `smoke_test` 加了
`os.environ`，而 `build_desktop_bundle.py` 从来没 `import os` —— 第 5 步直接
`NameError` 退出。单测只覆盖 `prune_bytecode`，冒烟那段没有任何自动化能替它跑，
所以「跑完一次装配」本身就是这一笔的验收，见 `48ecf39c`。）

顺带确认过、**不是**问题的两件事：安装包资源只含 `desktop/bundle/`（`tauri.conf.json`
的 `resources: {"bundle/": ""}`），仓库里 60MB 的 `output/`、`Work/` 测试产物既不进 git
也不进包；CI 每次会 `Remove-Item api/webui/dist` 后从 `web/out` 重新拷，所以本地那个
旧页面集的 `dist/` 只是本机残留，不会随包。已安装应用的 `%APPDATA%\Live2DMasterAgent\characters`
也是空的。

**b. 作品历史与"当前作品"不再列出指向已删产物的死条目。**
`ListGenerations` 过去不校验文件是否还在，清过 `output/` 之后左栏会排着一列
缩略图 404、点也点不开的旧作品 —— 界面看起来像"坏掉的旧软件"而不是新软件。
现在按 `image_path` 实测存在性过滤。
同一类问题在首加载路径上还有一份：`GetLatestGeneration` 直接信任
`latest_generation.json`，记录里的图片被删之后仍把它当"当前作品"返回。
现在记录里非空的 `image_path` / `model3_json` 必须真实存在才可信，否则回退去
扫描盘上真实存在的产物（什么都没有时报「尚未有任何生成记录或可用的 Live2D 模型」，
是诚实的空状态而不是坏掉的作品）。
新增 4 条 Go 测试：历史只剩活记录 / 文件都在时一条都不能少 / 最近生成会回退 /
以及 e2e 侧 `test_sample_lists_are_gone` 钉住旧端点不会回来。

**c. 本机开发期产物已清**：`output/` 从 25 项 / ~60MB 降到 4 项 / 16MB（只留
`singer_demo` 分层源与 `singer_head` 实测夹具，重建脚本依赖它们），
删掉 3 个过期导出目录、2 个上传测试 PNG 与一批时间戳一次性产物；
`desktop/bundle/app` 的 19 个 `__pycache__` 一并清掉。
重启服务后实测：`/api/generations` `count=0`，`/api/generations/models` 只剩
`singer_demo` / `singer_head` 两个模型。

（排查中踩到一次假警报：`/api/generations/models` 用管道喂给 Python 时报
`Invalid \escape`，实际服务端 JSON 是合法的 Windows 绝对路径 —— 是 GBK 控制台
把 UTF-8 路径读坏了，加 `PYTHONIOENCODING=utf-8` 即正常。）

### 20. 修复：躯干侧倾把头、眼、淡入层留在原地（头身交界撕开 83px）

第 17 节末尾那条「未归因」的带子已经结案（不是层间错动，配对距离变化 0.0016px）。
真正被量出来的缺陷在**头/身交界**：`ROTATION_KEYFORM_PARAMS` 里
`ParamBodyAngleZ` 的 `groups={"body"}`，而头组只吃 `ParamAngle*` —— 躯干绕髋部
枢轴 (455.2, 1038.8) 转 10° 时，颈顶横移约 150px，脸和头发原地不动。

修法：把 `ParamBodyAngleZ` 作为**最外层轴并进既有键形带**（新函数
`moc3_pipeline.with_body_follow`）。展平序里最后一个轴的步长 = 前面各轴键数之积，
所以原带整体保持顺序、每个身体键复制一份，身体角为 0 的那一档直接复用原形状。
枢轴沿用躯干网格那一个 —— 两个场只有共用枢轴与角度才真的重合。

**并进的是三条带，不只是头部带**：一个网格只能挂一条带，只补头部带的话眼皮跟着
躯干走、眼球却留在原地，实测 10° 侧倾时眼球相对眼皮滑 **64.5px**，比修之前更糟。
所以淡入带（腮红/泪痕）、眼球带（眼白/虹膜）、头部带三类都过一遍这个并进。

实测（`tools/bindings_gap_probe.py`，静止相距 ≤25px 的跨层顶点对）：

| 姿态 | 修复前最大开口 | 修复后最大开口 |
| --- | --- | --- |
| `ParamBodyAngleZ = 10` | **83.0px**（头顶配件 ↔ 前发） | **0.0021px**（125 层对 / 61 962 对的最大值） |
| 15 参数复杂姿态 | 137.8px | 129.5px，但**换到了头自身转角那一侧**（见下） |
| `ParamAngleZ = 20`（对照） | 41.2px 眼球↔眼皮、40.1px 脸↔颈、40.0px 脸↔领口 | 眼球↔眼皮**归零**；35.0px 脸↔领口、32.5px 脸↔颈 |

产物侧代价：头组网格键形 27 → 81、眼球 9 → 27、泪痕 4 → 12；
`singer` 的 `bindings.json` 589 KB → 1.59 MB、`moc3` → 871 KB。官方内核实测
**一致性 ok、加载 ok、28 参数**（键形带变宽不会触发当年那个 draw_order 越界崩溃，
根因已在第 17 节的注里修掉）。

**仍未成立**：转头（`ParamAngleZ`）时头作为一个整体绕颈关节转，而颈/领口属躯干场 ——
这一处的 35px 相对运动是**关节运动本身**，不是装配缺陷，但它同样会在下颌与领口之间
开一条缝。要消掉它需要的是分级（旋转角按高度从头顶的 0 过渡到髋部的满值），
也就是第 17 节列过的第三种做法，本轮没做。

**两层独立验证（2026-11-04 补）**：

1. **求值对拍**：把 `web/lib/live2d-bindings.ts` 的纯函数（`keyformTerms` /
   `blendFlat` / `applyDeformerChain`）在 Node 里按 `updateArtMeshes` 的顺序跑一遍
   15 参数复杂姿态，与离线探针逐顶点比 —— 33 个网格 / 6 604 个顶点最大差
   **1.29e-4px**（float32 与 float64 的舍入差）。这条同时钉住了导出端展平序与
   播放器轴序是同一套约定。对拍里先暴露的是**镜像脚本自己的错**：把没减过半画布的
   `rest` 传给了链求值，581px 的假分歧全落在带变形器的网格上。
2. **官方内核渲染 A/B**：同一套重导脚本、同一批分层源，只把跟随并进关掉
   （`BODY_FOLLOW_PARAM` 指向一个不存在的参数，走代码里真实的"未声明"分支），
   两份产物各用 live2d-py 离屏渲染 `ParamBodyAngleZ = 10`。静止基线完全相同
   （不透明 120 804px、行缝 27 608 / 列缝 26 949），所以差异只来自这一笔修复：
   两图的**轮廓差异 6 762px 全部落在 y 0..150（头部）**，y 150 以下一个像素都不差 ——
   正是"头跟着躯干走、身体不变"的预期形状。像素夹缝口径下相对静止的行缝增幅
   **+600px → +373px**；列缝 +3334 → +3186px 基本没动，因为整条剪影旋转本身就会改变
   扫描线切到的空段，这个指标在满幅下分不清"应该动"与"撕开"，几何口径（83.0px →
   0.0021px）才是直接证据。

代价（同一 A/B 量出来的，不是估算）：`moc3` 510 KB → 872 KB（+71%）、
`bindings.json` 959 KB → 1.62 MB（+69%）、重导用时 27.52s → 27.97s（+1.6%）。

### 21. 度量口径的纠正：位移差 ≠ 开口

同一节里改掉的第二件事：`tools/bindings_gap_probe.py` 一开始量的是「两层各自位移
之差」，而同一个刚体场里这个量天生等于 `2·sin(θ/2)·间距` —— θ=10°、间距 25px 就是
4.36px，看起来正是「腿和袜在错动」。改成**配对距离的变化**后，同一场下恒为 0，
上一轮那个 132.9px 的假证据是怎么来的也当场复现了。探针内置两条不过即退出的自检：
默认参数重放必须回到静止（实测 0.0007px，来自 JSON 定点舍入）、
同场层对的距离变化必须为 0。视图缩放按 `_fitLayers` 的公式算，不再手算 CSS→立绘比例。

---

## [v0.10.10] — 2026-10-28 — 代号「GPU Aware」（**2026-10-29 已发布**：tag `v0.10.10` + GitHub Release；安装包已构建并通过产物级验收）

> **许可证变更（ADR-001 Rev.5）**：本版起由 Apache-2.0 切换为 **AGPL-3.0 + 商业授权双轨**。
> 更改原因：防止在作者不知情的情况下被私自商业化；项目完整度越来越高，作者保留开发著作权。
> 作者非常欢迎二次开发与商业化 —— **Fork 或保持开源的二次开发/商业化均无需告知**；
> **下载源码到本地、不开源且商业化的，必须告知作者并取得单独商业授权**（GitHub Issues 通道）。
> 历史版本不追溯。

> **本次发布前修掉的问题**：
> 1. **CI 的 Python 测试在无音频环境全量收集失败** —— `sounddevice` 在没有
>    PortAudio 后端时抛的是 `PortAudioError`（继承 `Exception`，不是 `OSError`），
>    原导入守卫没接住，导致「只是没装麦克风依赖」却把整条导入链打挂。
>    现按可选依赖本意兜住全部失败形态（[drivers/audio/capture.py](drivers/audio/capture.py)）。
> 2. **`/api/generate` 成功却回报 `data.success=false`** —— 本地生成器路径漏赋值
>    `Success`，前端按该字段判断，会把成功的生成显示成失败。已修并补回归测试。
> 3. **CLI 无法显式选择本地生图引擎** —— `core/cli.py generate --provider` 的可选值
>    与 ProviderRouter 不一致（缺 comfyui / sd_webui / openai / local_placeholder）。
> 4. **自有 crate 被依赖许可策略判成「禁止」** —— 项目自身改为 AGPL-3.0 后，
>    `fossa_license_inventory.py` 把它自己的两个 crate 判进了 DENY 档。
>    现在第一方组件单列，不适用依赖三档（依赖侧策略不因此放宽）。

> **本版目标**：让「正式使用」真的能跑 GPU —— 不是加开关，而是把探测、选卡、
> 随包运行时和装配期校验串成一条能被实测证伪的链路。同版本还并入了第二条主线：
> 把软件形态真正做成「工作台」，并让中文提示词端到端可用（详见下）。
>
> **状态诚实说明**：以下所有数字都是本机（RTX 2060；随包口径按 cp312 wheel 核对）
> 当场跑出来的。产物级验收曾在本机完成（2026-10-28）：
> `Pygmalion Studio_0.10.10_x64-setup.exe` 337,552,975 B（321.92 MiB），
> SHA256 `2ee9210fe69aa4801b342e3d3387cb5b239b528c84f77061356b67aa31280d9a`；
> 静默安装（currentUser，落盘 936MB）→ 启动 → `/api/gpu` 返回
> `recommendation.device=dml`、`runtime.onnxruntime_providers` 含 `DmlExecutionProvider`，
> `/api/diagnostics` 九项全 true、`python_path` 指向安装目录内 `python\pythonw.exe`，
> 前端页以 Pygmalion Studio 品牌提供 → 静默卸载后安装目录、卸载表项与开始菜单
> 快捷方式均清空。
>
> **上面那串哈希已经对不上本机文件了**：版本号没变，2026-10-31 重新出包时
> 同名产物被覆盖（`desktop/target/release/bundle/nsis/` 只按 版本号+架构 命名）。
> 已发布到 GitHub Release 的那份仍在远端，本机这份不是它。
> 新包：338,975,666 B（323.27 MiB），
> SHA256 `fb74ab3ea9b27998b8e0c463df557627dcf21a7afd68848e2fb696c7f83bf5c3`。
> **它随后又被同版本号重打的一次覆盖**（P3 那批之后）：现存在的是
> 338,990,412 B（323.29 MiB），SHA256
> `718da184960950463f8676ab0819a5a81613441eb7d4b98d5286d4d67e40c2a8`，
> `BUILD-INFO.git_commit = c67efc69b992`（`v0.10.10-7-gc67efc69`，工作树干净）。
> 两次覆盖同一个文件 —— 这就是上面说的「同版本重打必然冲掉记录」，
> 现在靠 `git_commit` 字段才能分清是哪一代；**下一个包必须换版本号**。
>
> **「尚未进入任何安装包」这句提醒已作废**（两处都错）：实测本机已安装的
> v0.10.10（`BUILD-INFO.created_utc 2026-10-29T13:08:20Z`）**就是**含工作台的构建
> —— 内嵌 UI 标题为「Pygmalion Studio · 工作台」、`/api/generations/latest` 已回传
> `prompt_sent`；它与当时的仓库 HEAD 只差 `1a900133` 改的两个文件。
> 定代次要靠文件哈希，不能靠版本号或日期推断。
>
> **本包的验收状态**：进包的 `live2d-api.exe` 与构建产物 SHA256 一致（`9640add2…`）。
> 产物级验收已在本机完成（2026-10-31，覆盖安装到 `F:\Pygmalion Studio`）：
> 静默安装 → `/api/health` `python_ok=true` → `/api/diagnostics` 九项全 true →
> CSP 响应头含 `worker-src 'self' blob:` → 工作台预览真实立绘模型
> **137 FPS、网格几何就绪、三角面 1,088、图层 34 / 参数 28**（同一模型在
> 10-29 那份包里是 0 FPS / 网格几何缺失）→ 触发一次 Python 分层，日志写进
> `%APPDATA%\Live2DMasterAgent\logs\`，安装目录内 `app\logs\` 未被写入。
>
> **出包与装机踩到的两个坑（都记下来）**：
> ① 版本号没变，同名产物被覆盖 —— 上面 2026-10-28 那串哈希在本机已无对应文件
> （远端 GitHub Release 那份仍在）。同版本重复出包必须换目录或改版本号。
> ② Tauri NSIS 的卸载键名是 **`Pygmalion Studio`**（产品名），不是 `com.pygmalion.studio`
> （标识符）；两次安装共用同一个键，所以「装到旁边验证」会覆盖原安装的
> `InstallLocation`，卸载时又把共享键连同开始菜单快捷方式一起删掉。
> 并且 `/D=` 参数含空格时，PowerShell 里写成 `'\"/D=…\"'` 会传入字面反斜杠，
> NSIS 收到畸形参数后**退出码仍是 0 但什么都没装** —— 必须让引号由
> PowerShell 自己加（`'/D=F:\Pygmalion Studio'`），并且**装完要回读目标文件
> 的时间戳/大小来确认**，不能只看退出码。

### ✨ 新增

- **前端接上 GPU 状态**：首页状态卡的 GPU 行改为读 `GET /api/gpu`
  （`web/lib/api-client.ts::getGpuStatus`）；探测失败时保持 `undefined` → UI 显示
  「未探测」，不再用 `false` 冒充「没有 GPU」。品牌与版本也各自收到唯一出口：
  `web/lib/brand.ts` + `next.config.js` 注入 `NEXT_PUBLIC_APP_VERSION`
  （此前 `index.tsx` / `Sidebar.tsx` / `api-client.ts` 三处写死 `v0.10.9`，
  升版本时页脚会停在旧版本 —— 现已由测试禁止前端出现写死的版本号字面量）。
- **产品改名：Live2D Master Agent → Pygmalion Studio**（决策与影响见
  [ADR-008](docs/architecture/adrs/ADR-008-product-rename.md)）。随品牌一起改的是
  真正有影响的身份，不是只换个标题：

  | 位置 | 旧 | 新 |
  |---|---|---|
  | Tauri `productName` / 窗口标题 | Live2D Master Agent | Pygmalion Studio |
  | Tauri `identifier` | com.pygmalion.live2d-master-agent | com.pygmalion.studio |
  | Cargo 包名 / 二进制名（决定 CI 产物路径） | live2d-master-agent(.exe) | pygmalion-studio(.exe) |
  | Rust lib 名 + `main.rs` 调用 | live2d_master_agent_lib | pygmalion_studio_lib |
  | NSIS `MyAppName` / `MyAppExeName` / 产物名 | Live2DMasterAgent | PygmalionStudio |
  | 数据根（Windows） | `%APPDATA%\Live2DMasterAgent` | `%APPDATA%\PygmalionStudio` |
  | 产物根 | `Documents\Live2DMasterAgent\output` | `Documents\PygmalionStudio\output` |
  | 密钥库目录 | `%APPDATA%\live2d-master-agent\vault.key` | `%APPDATA%\PygmalionStudio\vault.key` |

  **老用户数据不丢**是这次改名的硬约束，实现方式是「新目录优先，旧目录只要存在就
  继续沿用」：`core/app_paths.py` 与 `api/config/desktop.go` 各有一份同规则的解析器，
  两边都由测试钉住（含 `.live2d-master-agent` 与 kebab/紧凑两种历史名、以及旧的
  `.env` 技能目录仍作为回退路径被搜索）。**刻意不改**的两处：保险库旧版密钥派生输入
  `APP_IDENTIFIER`（改了就解不开老密文）与 Go 后端二进制名 `live2d-api`（内部标识，
  不是品牌，改它只会打断 `desktop/src/lib.rs` 的启动查找链）。
- **GPU 探测单真源 `core/gpu_probe.py`**：WMI 枚举适配器 + 归一化厂商 + 本进程实际的
  onnxruntime provider / torch CUDA 能力 + 推荐设备（`cuda` > `dml` > `cpu`）。
  硬件采集与判定分离，判定逻辑用注入的假数据测，无 GPU 的 CI 也能复现。
- **`GET /api/gpu`（Go 与 Python 降级后端同构）** 与自检页新增 `gpu` 一行；
  Go 侧 `InvalidateGPUProbe()` 保证「装完运行时立刻重探」，不吃 30s 旧结论。
- **分层自动上卡**：`SemanticLayerer(device="auto")`（生产两处调用点的默认值）现在按
  `CUDA > DirectML > CPU` 选 provider；建会话失败会退回 CPU 继续用学出来的掩码，
  不再一路掉到 HSV 颜色启发式（画质断崖）。
- **软件形态改为单页三栏工作台**：「生成 / 分层 / 预览 / 导出」四个独立页面合并为
  一屏 —— 左栏作品列表、中间阶段画布、右栏操作台（提示词/图层/参数/导出），阶段与
  面板联动，当前作品与产物在四阶段间共享，不再跳页丢状态。旧路由（`/generate`、
  `/layers`、`/preview`、`/export`、`/live2d`）带阶段参数重定向进工作台；草稿与
  `latest_generation.json` + `generations_history.json` 双路恢复，刷新后续上原作品。
  窄窗口（<1280px）作品栏降级为抽屉，避免画布被挤成竖排文字。
- **中文提示词成为一等公民**：提示词按 Unicode 码点计数与截断（不再切在汉字中间）、
  输入法组词中的 `Ctrl+Enter` 不误触（实测：组词 0 次请求、非组词 1 次）、六组中文
  标签库与四个整句模板，并显示「上次实际发送 + 语言 + 上游不匹配指引」；客户端自造
  的英文报错（`Request timed out` / `Generation failed: …` 等）全部中文化。

### 🔴 修复

- **Windows 基础包的运行时冲突**（实测证据决定本版方案）：`onnxruntime` 与
  `onnxruntime-directml` 是不同发行名、同一个 `onnxruntime/` 模块目录，**后装的覆盖前装的**，
  pip 全程不报错。实测在 DirectML 之上装 CPU 版 1.31.0 后，`DmlExecutionProvider` 直接消失。
  因此：Windows 走 `onnxruntime-directml>=1.24.4`，其余平台走 `onnxruntime>=1.31.0`，
  并把钉着 CPU 版 `onnxruntime` 的 **`rembg` 移出基础包**（它本来就是按需能力组，
  `capabilityPlans["rembg"]` 早已接线；冒烟清单里的 `rembg` 也一并撤下 —— 全新
  bundle 必然缺它，留着只会每次装配刷一条无意义 `[warn]`）。
- **按需装 rembg 不再吃掉 GPU**（Windows）：`rembg[cpu]` 钉着 CPU 版
  `onnxruntime`，与基础包带的 `onnxruntime-directml` 共用同一个 `onnxruntime/` 目录，
  实测装完 `DmlExecutionProvider` 静默消失、分层悄悄退回 CPU。能力安装器改为
  **两步**：装 rembg，再 `--force-reinstall --no-deps` 恢复 DirectML 运行时
  （`api/services/capability_manager.go::installSteps`，任一步失败即整组失败并留输出）。
  恢复用的发行名由测试钉在 `requirements.desktop.txt` 的 win32 条目上，防止只改一边。
- **装配期硬闸门**：`scripts/build_desktop_bundle.py` 冒烟步骤改为**实测随包解释器的 provider**，
  缺 `DmlExecutionProvider` 直接 fail 并点名「rembg 把 CPU 版装回来了」这类根因；
  结果写入 `BUILD-INFO.json` 的 `ort_providers`（记录实测值，不记录声明值）。
- **装配按宿主机解释器串味**（本机 Python 3.14 上实测暴露）：脚本此前只在**非 Windows 宿主**
  才传 `--platform/--python-version/--abi`，Windows 宿主直接按宿主机挑轮子 —— 不改就会把
  cp314 的 numpy/scipy 灌进包内嵌入式 3.12 运行时，装完 import 即崩。另一层是 pip 的
  `--python-version` **只**约束 wheel 标签、不接管环境标记（标记仍按宿主机求值，见
  `pip/_internal/req/req_install.py`），于是 `python_version < "3.14"` 在 3.14 机器上判反，
  把 `pygame-ce` 装进本该带 `pygame` 的包，而冒烟照样绿（两者都提供 `pygame` 模块）。
  现在轮子标签恒定钉在 `cp312 / win_amd64`，标记由 `flatten_requirements()` 按同一口径
  自行求值，真正喂给 pip 的是 `.cache/desktop-bundle/requirements.resolved.txt`；
  wheel 缓存指纹同时纳入**解析结果**，口径一变旧缓存必作废（CI 的 `restore-keys` 前缀匹配
  正是「清单没改、恢复出旧 wheel」的现场）。钉死后的实跑（宿主 Python 3.14）：53 个轮子
  全部是 `win_amd64` 或纯 Python，ABI 只有 `cp312-cp312` 与 `cp37/310/311-abi3`、**没有
  cp314**；清单里的 `pygame` 也确实解析成 `pygame 2.6.1`，`pygame-ce` 一个都没有。
- **改名漏掉 WebView 壳**：`desktop/dist/index.html` 的 `<title>` 还写着旧产品名。它是
  **入库且随安装包分发**的文件（Tauri 窗口标题取的就是它），而改名一致性测试把「目录名叫
  `dist`」整个跳过，于是这类文件一直隐身。已改标题、把该文件纳入逐项核对，并把扫描范围
  收窄成只排除真正的生成物（`web/out/`、`api/webui/dist/`）。
- **日志轮转永久失效**：`get_logger()` 每个名字都新建一个 `RotatingFileHandler`，全都指向
  同一份 `logs/live2d.log`。Windows 上另一句柄占着文件时重命名抛 `WinError 32`，于是轮转
  永远失败：日志停在 10MB 不再滚动，触发轮转的那条记录被 logging 丢弃，只剩 stderr 噪音
  （分层与生成都会同时命中多个命名 logger，所以这不是边缘场景）。实测（随包 CPython
  3.12.10，两个命名 logger + 10MB 旧日志）：修复前 `live2d.log.1` 不出现、文件停在
  10,485,761 B；修复后轮转成功、新文件 188 B。现在文件句柄按绝对路径进程内共享。
  回归测试刻意用「预填 10MB」而不是小阈值：CPython 3.14 起空文件不触发轮转
  （gh-116263），写小阈值会让用例在修复前也「通过」。
- **ISNet 权重镜像两条都是 404**：`ISNET_ANIME_URLS` 里挂着的
  `huggingface.co/skytnt/anime-seg/.../isnet-anime.onnx` 与 `hf-mirror.com` 同名地址
  全都不存在（该仓库只有 `isnetis.onnx`，文件名与哈希都对不上），所谓「两条镜像兜底」
  实际只剩 GitHub 一条。2026-10-28 实测：GitHub 直连 **~25 kB/s**（176MB 要两小时），
  `hf-mirror` 404。现改为经 `gh-proxy.com` 反代同一个 release 资产（实测 7–19 MB/s，
  落地 SHA256 与锁定表一致），并删掉死链 —— 反代若返回别的内容，`verify_hash` 会拦下。
- **`onnxruntime-dll` 的 SHA256 回填路径是空的**：锁定表约定「空字符串 = 首次构建实测记录、
  复核后回填」，脚本结尾也确实会打印这行的实测值 —— 但 DLL 从 zip 解出来后是直接拷进包的，
  **从来没有被测过哈希**，于是那行提示永远打印空串，锁定表里这一格永远填不上。现在解压后
  先校验再拷贝（键 `onnxruntime-dll`），并把**来源 zip 一起纳入缓存清理**：只删解压产物
  的话，下次会从同一个坏 zip 再解一遍。守卫用的是集合对撞 —— 结尾提示清单里的键必须与
  `verify_hash` 实测点完全一致、且与 `hashes.json` 的键同集合，缺一边即失败。
  实测值已回填为 `0c42dc4e…`，重跑装配即为强制校验（`[hash] onnxruntime-dll OK`）。
- **`ci.yml` 的下限与清单漂移**（上一批改了 `requirements.txt` 却没同步 CI）：
  `websockets 17.2→17.3`、`psd-tools 1.24.0→1.26.0`、`rich 13.0.0→15.0.0`、
  `onnxruntime 1.14.0→1.31.0`。新增测试逐条对撞 —— CI 声称「按下限安装」就得真是下限。
- **`desktop/Cargo.lock` 停在 `0.10.8`**（清单已是 `0.10.9`）：这让 `cargo build --locked`
  直接失败。已对齐，并加锁文件断言防复发。
- **Windows GBK 控制台崩溃**：`api_server.py` 启动横幅与安全警告、`scripts/lint_architecture.py`
  的 ✓/✗ 输出，此前在非 UTF-8 代码页会 `UnicodeEncodeError` 中断导入/运行。
  改为局部安全输出（不在 import 期改调用方的全局 stream 策略），并补 PASS/FAIL 两条子进程回归。
- **一键安装器在中文 Windows 上直接崩退**（本轮实测发现，`install.py`）：脚本满屏 emoji
  （🔍 🎭 ✓ 🎉）在默认 cp936 控制台触发 `UnicodeEncodeError`，用户**还没开始安装就 exit 1**。
  修法同上：只在 `__main__` 入口把 stdout/stderr 降级为 `errors="replace"`，
  不改变 import 方的全局策略。回归用例 `tests/unit/test_installer_console_encoding.py`
  用子进程 + `PYTHONIOENCODING=gbk` 跑 `--dry-run` 与 `--check` 两条路径
  （并保留一条 UTF-8 用例，防止把正常终端输出搞成乱码）；移除兜底后两条 GBK 用例确定性变红。
- **导出漏写 `PreviewLayers`，网页预览是叠图集重影**：`_export_preview_layers()` 早就把
  整幅画布的分层 PNG 落盘了，但返回的清单从未写进 `model3.json` —— 播放器只能退回
  「把图集切片铺满画布」，一个角色叠成 4 份错位重影。补上后同一模型从 4 层重影变成
  11 层正确合成，参数表也从标准 13 项变成模型自带的 28 项。
- **层序以权威表为唯一真源，旧分层目录导出即自愈**：`STANDARD_LAYER_ORDER` 在 2026-10-21
  从 18 项扩到 65 项并改了 `face` 语义，而导出链照抄分层目录的 `draw_index`，于是旧作品
  永远过不了 FF-2 下载闸门（实测 `issue_count=10`、zip 下载 409，用户没有任何补救入口）。
  现在导出按权威表归一化：同一旧目录重导 `issue_count 10→0`、zip `409→200`
  （993 KB / 53 条目 / `testzip()` 无损坏），且重排前后静止合成图**逐像素零差异**
  （改的只是部件运动时的遮挡关系）。纠正事实通过 `layer_order.normalized` 落进
  `build_meta.json` 与导出结果，使「本来就合规」与「被纠正过」可区分，不静默改用户顺序。
- **作品 id 与历史去重键用错了字段**：角色工作流的 `output_dir` 就是产物根目录
  （所有作品共用），拿它当键会让第二件作品直接覆盖第一件 —— 实测历史文件里只剩一条。
  Go 的 `historyEntryKey` 与前端 `workFromRecord/workFromResult` 一并改用分层目录作身份。
- **后端离线时连接指示器谎报 Online**：`healthCheck` 用 `res.status > 0` 判可达，
  而 dev 代理在后端不在时会用 500 纯文本冒充响应。改为只认 503 + JSON（降级但活着）。
- **模型加载失败静默留一张空白画布**：`ModelCanvas` 的 `.catch(() => undefined)` 吞掉一切，
  用户只看到「什么都没有」。现在把原因经 `onError` 显示在预览区；同时 `destroy()` 不再清空
  `frameCallbacks`（`loadModel` 内部会调它，导致 `onFrame` 在首次加载后永久失效、帧率恒 0）。
- **React 严格模式下预览永久空白**：Pixi 渲染器销毁后复用同一个 `<canvas>`，第二个渲染器
  拿到失效上下文（报 `checkMaxIfStatementsInShader(0)`）。画布改由播放器自建自毁。
- **下载被闸门拒绝后仍显示「导出完成」**：zip 拉取失败时把该次导出改判为失败并带原因。
- **dev 代理 30s 超时把生成掐成假 500**：一次完整生成实测 39.75s，后端返回 200，
  浏览器却收到代理的 500「生成请求失败」。`experimental.proxyTimeout` 提到 10 分钟。
- **品牌字面量检查配合 `NEXT_DIST_DIR` 会误报**：排除名单写死 `.next`，构建输出改到
  `.next-dev` 后编译产物里的品牌字面量被当成「第二处来源」。改为排除所有点目录，
  并做变异检查（往组件里注入字面量确实会失败）。
- **打包版预览一张图都渲不出来（CSP 掐死 blob worker）**：内嵌 UI 的 CSP 只写了
  `script-src`，没写 `worker-src`；浏览器按 `script-src` 回退判定 worker，而 `script-src`
  里没有 `blob:`，于是 Pixi 渲染器创建的 blob worker 被拦 —— 预览阶段 `0 FPS`、三角面 0、
  「网格几何 缺失」，`model3.json` 拿到 200 之后再没有 `.moc3` 请求。dev 与 standalone
  走 Next 不发这个头，所以此前所有浏览器实跑都测不到。补 `worker-src 'self' blob:`，
  `script-src` 保持不含 `blob:`（否则等于允许任意 blob 页面脚本）。回归测试改为**按指令
  解析** CSP：原来那句「CSP 含 `blob:`」是拿整条头做子串匹配，`media-src` 里本来就有
  `blob:`，所以 worker 被拦时它照样绿。三个变异（删 `worker-src`、把 `blob:` 挪进
  `script-src`、`worker-src *`）全部判红；构建内嵌 UI 的二进制后实测 `网格几何 就绪`、
  三角面 1,088、图层 34，角色完整渲染。
- **离线占位图冒充一次成功生成**：`GenerateWithCharacter` 在工作流失败时回退
  本地生成器，但只把真实错误写进 stderr，然后返回 `success=true` —— 实测
  （2026-10-30 安装包）免密上游 402 时用户看到的是一次正常成功 + 一张几何占位图，
  界面上连「非 AI 生成」都没出现，刷新左栏后连那条 stderr 也看不到了。现在
  `fallback` / `fallback_reason` 是一等公民字段，随响应与 `latest_generation.json`
  一起落盘，工作台生成页顶部显示琥珀色横幅、左栏条目挂「占位图」徽章。
  顺带修掉占位图水印的中文：PIL 默认字体没有 CJK 字形，实测画出来是一排豆腐块
  —— 这块水印存在的唯一理由就是「绝不冒充 AI 生成结果」，中文下它反而最难读。
  现在按系统字体候选解析（实测落 `msyh.ttc`），找不到中文字体时**不写**中文提示词
  而不是画豆腐块。
- **分层空心仍被导出报成功**：一张纯色无结构图分层出 5 个色块，
  `layer_manifest.json` 写着 `preview_ready=false`、缺 12 个必要部件、警告
  「缺少必要部件，无法进入预览/分层检查」，`/api/export/live2d` 却返回
  `runtime_ready=true` 并产出 moc3。导出侧此前完全没读分层清单自己的结论。
  **闸门线画在「一个必需部件都没认出来」（0/5），不是 `preview_ready=false`**：
  实测本机 14 个真实分层目录里 10 个 `preview_ready=false`（生产默认的 `semantic`
  路径只缺一个 `mouth` 也算），拿它当硬闸门会把用户已经做好的作品全部拦死；
  而 0/5 是另一种性质 —— 不是「部件不完美」，是「根本没认出这是人」。
  空集边界不依赖任何拍脑袋的阈值。清单缺失（用户导入的 PSD/PNG）不判定：
  那 5 个部件 id 不约束用户的命名。部件结论同时写进 `build_meta.json` 的
  `parts` 块，`runtime_ready=true` 不再是无条件声明。
  实测：纯色图 → 422 + 中文原因（列出缺哪些部件、为什么、下一步做什么，
  并按分层来源区分「颜色聚类本来就不认部位」与「上游没画出人」）；
  用户真实的 34 层与「只缺 mouth」的 16 层目录 → 仍 200 + `runtime_ready=true`。
  两条导出路径（导出桥、阶段事件桥）都加闸门，并做源码级契约测试
  （变异实测：只断言 `inputs.parts_hollow` 出现过会被 `build_meta` 里的同名字段
  蒙过，必须断言 `if inputs.parts_hollow:` 这一行；`is_hollow` 改成按数量比较
  也会被表外 id 骗过，两条都有对应用例）。
- **导出后左栏把同一件作品显示成两条，预览/导出被标成已完成**：
  `RecordLatestExport` 只写 `latest_generation.json`，从不回写
  `generations_history.json`。前端按 `[layers_dir, model3_json, output_dir,
  image_path]` 算作品 id，于是同一次生成的两份记录算出两个 id —— 实测
  `/api/generations` 返回 6 条、左栏显示「7 件作品」，两条同名、一条带
  「模型」徽章一条不带；带徽章那份的 model3 其实属于**上一个**作品，
  阶段条因此把预览/导出画成绿勾，而分层那一格还写着「0 层」。
  现在导出按 `image_path`/`layers_dir` 这些**不会因导出而变**的字段找回历史条目
  并就地更新；找不到对应条目时什么都不做（宁可少更新也不造第二条）。
- **日志与 API Key 密文写进安装目录，自检页还指着不存在的路径**：
  `LIVE2D_PROJECT_ROOT` 被同时当两件事用 —— `core/config.py` 拿它找 `.env`
  （确实需要项目根），`core/logger.py` 与 `core/secure_storage.py` 拿它决定
  往哪写（需要**用户可写**目录）。桌面版里前者就是安装目录：实测日志落在
  `F:\Pygmalion Studio\app\logs\live2d.log`，而自检页写死
  `%APPDATA%\PygmalionStudio\logs`（本机根本不存在），用户照提示找不到日志、
  反馈时也带不上证据；装在 Program Files 下还会直接写不进去，卸载连诊断证据
  一起删。现在 Go 启动时进程级注入 `LIVE2D_DATA_DIR`（8 个 Python 调用点
  逐个拼接迟早漏一处），Python 侧新增 `writable_data_root()` 优先读它；
  **没有该变量时完全沿用旧行为**，开发者日志仍留在仓库里。密文按
  「复制到新位置、旧文件保留」搬迁，复制失败就继续在旧位置读写 ——
  绝不让已配置的 Key 凭空消失。自检页改为显示后端上报的 `log_dir`，
  「复制诊断信息」也把日志/产物路径带进剪贴板。
- **上传文件的中文名被抹成下划线**：`sanitizeUploadName` 只放行 ASCII 字母数字，
  实测用户历史文件全是 `upload_1792410534611_________.png`，回看认不出是哪张图。
  清洗的目的是不让文件名参与路径构造，不是把非 ASCII 当危险字符 —— 改为放行
  任意文字的字母与数字，分隔符/点/控制字符照旧折叠。顺带修掉按**字节**裁 64
  的截断：会把汉字切成半个 UTF-8 序列（与提示词按字节截断同一类缺陷），
  改成按码点裁并断言结果仍是合法 UTF-8。
- **产物级验收脚本对当前安装包判假红**：`verify_desktop_install.ps1` 只认
  `live2d-master-agent.exe`，改名后的壳是 `pygmalion-studio.exe`，于是
  `RESULT: FAIL` 且 `-Launch` 永远走不到。安装目录改为优先读卸载表的
  `InstallLocation`（本机装在 `F:\`，任何 `%LOCALAPPDATA%`/`%ProgramFiles%`
  猜测都找不到），并剥掉 NSIS 写进去的引号 —— 这条是实跑发现的：
  注册表值形如 `"F:\Pygmalion Studio"`，带着引号 `Test-Path` 直接失败。

### 🧹 装机实测发现的次级问题（同一轮内一并修掉）

- **打包版每次启动打一句自相矛盾的告警**：`[config] 警告：未在任何候选目录找到
  Python 工程` 与 `/api/diagnostics` 里 `scripts_dir` 报 OK 同时出现 —— 项目根
  发现逻辑的候选表里有 `runtime/` 却没有桌面布局的 `app/`，而它跑在
  `ApplyDesktopLayout` 之前。用户读到这句会以为装坏了。补候选；变异确认
  （去掉这行，误报立刻回来）。
- **安装包没有源码溯源**：`BUILD-INFO.json` 只有 `created_utc` 与体积。实测为了
  判断已装的那份 v0.10.10 到底是哪一代，只能拿包内每个 `.py` 与仓库 HEAD 逐个
  比哈希才反推出来 —— 版本号在同版本重复出包时根本不动，日期也定不了代次。
  现在写入 `git_commit` / `git_describe` / `git_dirty`（脏 = 产物含未提交改动，
  不能假定它等于那个 commit）；取不到 git 时留空并打印警告，不让构建失败。
- **自检页「全绿」却出不了图**：副标题承诺「全部通过即可正常生成与导出」，
  但它不检查图像上游。实测装机版九项全绿、页面写着「环境就绪，可以开始生成」，
  而唯一可用的 pollinations 每次 402，用户最后拿到的是一张几何占位图。
  新增 `image_provider` 一行：只有免密通道时判**不通过**并给出配置指引，
  查询失败也判不通过 —— 诊断页不能把"查不到"说成"没问题"。
- **绿勾配着失败文案**：YuNet / ONNX 两行通过时 Detail 仍写
  「缺失时回退肤色检测（精度更低）」，读起来像报错。改为按状态给话术。
- **角色库整页英文、浏览器标签页空标题**：实测装机版 `/characters` 显示
  "Manage your character roster…"，`<title>` 为空。文案全部中文化。
  顺带查出根因：`Layout` 的 `title` 只渲染成页内 `<h2>`，从不碰文档标题，
  只有 `Workbench` 自己用 `next/head` 设过 —— 所以**环境自检 / 角色库 /
  AI 对话三页的标签页都是空的**。改在 `Layout` 里统一补，实测四页预渲染
  标题为「Pygmalion Studio · 工作台 / 环境自检 / 角色库 / AI 对话」。
- **`/api/scripts` 描述写死 "v0.10.2"**（产品已是 v0.10.10）：纯展示文案里
  不该嵌版本号。注意 `core/workflow.py` 的 `source` 字段 `"workflow_v0.10.2"`
  是线上契约，`test_release_version_single_source.py` 明确把它排除在版本单源
  判据之外 —— 那个不动。
- **全链路脚本在 GBK 控制台上打印失败清单时自己崩掉**：`print("  ✗", ...)` 抛
  `UnicodeEncodeError`，汇总连同所有失败项一起丢失 —— 报告失败的那条路径本身
  不该有第二条失败路径。改为 stdout `errors="replace"`，并把标记换成 ASCII
  （`✗` 在 GBK 下即使不崩也会被替换成 `?`，丢掉行首标记）。

### 📐 实测（同一 ISNet 权重、同一张 600×900 立绘、逐次取最小值）

**用户等的这一步（整条分层）——`SemanticLayerer.segment()` 生产路径，两次运行：**

| 运行时 | provider 实测 | 分层 mean 耗时 | 16 层逐层像素 |
|---|---|---|---|
| 现状（基础包 CPU 版 onnxruntime 1.30） | `CPUExecutionProvider` | **1923 ms** | 基准（合计 118,298 px） |
| 装上 DirectML 后 · 强制 CPU | `CPUExecutionProvider` | **1640 ms** | 基准 |
| 装上 DirectML 后 · `device="auto"` | `DmlExecutionProvider` + CPU | **383 ms** | **与强制 CPU 完全一致**（逐层最大差 0，合计 118,298 px） |

即端到端 **≈4.3× / 5.2×**（两次运行），加速比小于单算子的 7× 是因为剩下的
~300 ms 花在 CPU 侧预处理与颜色/部位启发式上 —— 那部分不吃 GPU。

**单算子对照（同一模型、同一输入）**：前景推理 CPU 1149 ms → DirectML 163 ms
（≈7.0×），两条路径前景掩码 **IoU 1.0000、差异像素 0**。也就是说提速没有拿结果换速度。

**基线为什么重要**：现状那一行是**当前发布出去的包**的真实表现 —— 卡在那里，
但 `device="auto"` 与 `cpu` 的差异只有 1.04×（噪声），因为它根本没有 GPU provider。

### 🧪 验证口径（本轮已跑）

- Python 单元 `772 → 778 passed`（新增 GPU 探测、依赖策略、版本单真源三组）；
  集成 `112 passed / 48 skipped`；Go `go test ./...` 全绿（含真实解释器端到端）。
- 关键判定都做了**变异验证**：去掉缓存身份校验、去掉 TTL、去掉 CPU 兜底、
  让「有卡但只能跑 CPU」冒充绿色 —— 对应测试都确定性变红，随后恢复源码。

### ⚠️ 已知限制

- DirectML 版本线只到 **1.24.4**（CPU 线是 1.31.x），Windows 下限因此低于其余平台；
  它是另一个发行名，不代表「落后于 CPU 版」。
- 非 Windows 仍走 CPU 版 onnxruntime（DirectML 只发 Windows wheel）；
  NVIDIA 想用 CUDA 需自行装 `onnxruntime-gpu`，与本版默认路径互斥。
- 硬件枚举依赖 WMI，非 Windows 返回空适配器；`AdapterRAM` 上限 4 GiB（6/12 GiB 的卡
  也会被报成 ~4.29e9），驱动不上报时为 `null` —— 该字段是 WMI 口径，不是真实显存。
- **本版没做**：面捕（Rust 原生 + CPU `onnxruntime.dll`）仍不上 GPU；LLM/TTS 走云 API；
  扩散生图仍是可选组。GPU 收益目前只落在分层这一步。
- 依赖变更后**尚未重新出包验证**：Windows 装包机器上是否真的拿到 DML，
  要等下一次 `build_desktop_bundle.py` 实跑（闸门已就位，失败会点名根因）。
- FOSSA 三项检查仍需维护者授权逐项复核（未闭环，见 docs/LIMITATIONS.md §9）。

### ↩️ 如何回退

- 单台机器要强制 CPU：调用侧传 `device="cpu"`（显式请求不会被自动选卡抢回去）。
- 需要 rembg 后端：`pip install "rembg[cpu]"` —— 代价是它会覆盖 DirectML，
  自检页 `gpu` 行会如实变成「运行时只有 CPU provider」。

---

## [v0.10.9] — 2026-10-24 — 代号「Dependency Truth」

> **本版目标**：把 FOSSA 三项告警（Security Analysis / License Compliance / Dependency
> Quality）从「第三方后台报的数」变成**仓库侧可核实、可复现的状态**。所有版本下限的取舍都
> 逐条查过权威源（OSV.dev / PyPI / Go module proxy / crates.io），不做无依据的越级抬升。
>
> **发布范围**：仅覆盖**工作流层面与代码部分** —— 依赖治理、性能优化、存量 bug 修复、
> CI 与许可闸门。不含新增功能模块。

### 🔴 修复（会直接坑到用户）

- **Next.js 未授权 RCE（CVE 级，CRITICAL）**：锁定的 `next@16.4.0` 命中 3 条 2026-10-22
  公布的公告 —— `GHSA-673q-mjm6-r5xr`（`use cache` 函数返回 typed array 时的未授权远程代码执行，
  CVSS v4 `VC:H/VI:H/VA:H/SC:H/SI:H`）、`GHSA-2464-fhr4-w9xw`（Image Optimization 未授权 RCE）、
  `GHSA-p3m5-59mp-jv5r`（App Router + Server Actions 拒绝服务）。**全部在 16.4.1 修复**
  （16.4.1 / 16.4.2 经 OSV.dev 复核均为 0 条）。已升到 `next@16.4.1`，锁文件同步更新
  （含 `libc` 字段，保留 glibc/musl 区分，避免 musl 系统误装 glibc 二进制）。
- **Python 依赖下限的 CVE 面**：Pillow 12.3.0 命中 **39 条**（堆溢出 / 越界读 / 解码炸弹 DoS）、
  cryptography 42.0.0 命中 **15 条**、python-multipart 0.0.18 命中 **14 条**、
  rembg 2.0.0 命中 **7 条**、requests 2.32.3 命中 **4 条**、torch 2.0.0 命中 **28 条**、
  transformers 4.30.0 命中 **50 条**。下限全部抬到修复版本（逐条见 `requirements.txt` 注释）。
- **`transformers` 下限声明的是一个代码跑不起来的版本**：清单写 `transformers>=4.30.0`，
  而当时的 `core/segment_engine/sam2_gd.py` 明确按 **transformers 5.17.0** 验证
  （`Sam2Model` / `GroundingDino` 走 `getattr(transformers, cls_name)`，4.x 里根本没有这些类）。
  下限抬到 `>=5.17.0` 后既消掉 50 条 CVE，也让声明与代码实际要求一致。
  **2026-12-15 起该模块与整组 torch/transformers 已从基础清单移除**，本条保留为当时的依据记录。

### 🟡 支撑版本下限（已声明但从未被任何 CI 验证）

- `requirements.txt` 声明的下限此前**在 CI 里零验证** —— 三处 `pip install` 全是不带约束的
  `latest`。现在 CI 按**声明的下限**安装（`"Pillow>=13.0.0"` 这种形式），下限是否仍可满足/
  仍可安装，第一次被 CI 真正证明一次。
- `install.py` 的兜底安装列表仍写着 `Pillow>=10.0.0` / `numpy>=1.24.0` / `urllib3>=2.2.2` 等旧值，
  与清单直接冲突（单独装会拉到带 CVE 的版本）；已对齐。其 `PYTHON_MIN` 原本是 `(3, 9)`，
  与清单实际要求完全脱节（3.9 走到装依赖那步必然失败）。
- **Go 侧 48 条 advisory 清零到 1 条**：`golang.org/x/crypto` / `net` / `sys` / `text` 与
  `quic-go` 升到修复版本。x/net 的三条都是 **HTTP/2 服务端 DoS**（Trailer 内存放大 /
  畸形帧头转发 / 大量流耗 CPU），本服务支持 `LIVE2D_API_HOST=0.0.0.0` 暴露到局域网，值得修。
  为此把 Go 工具链下限从 1.25 抬到 **1.26**（x/crypto 0.56+ / x/net 0.60+ 要求 go>=1.26），
  CI 三个工作流的 `setup-go` 同步升级。
- **Rust 侧**：两个 `Cargo.lock` 全量 `cargo update`（`ort` 2.0.0-rc.14 → rc.15、
  `webpki-root-certs` 1.0.9 → 1.0.10 等）。

### 🟡 支持版本收敛（两条，都是「保不住就别假装」）

- **放弃 Python 3.10**：Python 3.10 已于 **2026-10-01** 结束官方安全支持；而 Pillow 13.0.0 /
  rembg 2.0.86 / scikit-learn 1.9 官方均要求 `>=3.11` —— 保留 3.10 就只能钉在带 CVE 的版本上。
  改动的连带面：README 徽章、`install.py` 的 `PYTHON_MIN`、CI 矩阵（3.10 / 3.11 / 3.12 → 3.11 / 3.12）。
  顺带修掉一个**存量硬伤**：`requirements.txt` 声明的 `numpy>=2.5.4` 要求 py>=3.12，
  `scikit-learn>=1.9.1` 要求 py>=3.11 —— 也就是说**这份清单在 py3.10/3.11 上本来就装不上**，
  README 宣称的「Python 3.10+」早已名不副实。
- **Go 最低版本 1.21 → 1.26**（同上，为修 x/net 的 HTTP/2 DoS）。

### 🟢 许可证与合规（FF-15 首次真正落地）

- **剩余的 64 条 License Compliance issue 不是合规风险，是策略未配置** —— 逐条实算
  716 个依赖后确认：**694 允许 / 22 需审阅（弱 copyleft）/ 0 禁止 / 0 未声明**（移除 torch 组后）。
  **没有任何强 copyleft 或非商业条款依赖**，那 64 条只是「不在 FOSSA 默认允许清单里」。
  新增 `scripts/fossa_license_inventory.py`：枚举 PyPI / npm / crates.io / Go 四个生态的
  依赖树，逐个取 SPDX 标识（数据源是 PyPI JSON、锁文件自带许可、crates.io API、
  deps.dev —— 都是权威源，不是扫描器的结论），按 Apache-2.0 分发场景分三档，
  直接产出「策略该允许什么」的清单。
- **`.fossa.yml` 的 `telemetry.scope` 写成了布尔值**：FOSSA CLI 解析配置时直接报
  `parsing ConfigTelemetryScope failed, expected String, but encountered Boolean` ——
  **整个扫描跑不起来**（用官方 CLI 3.20.7 实测复现）。已改为 `scope: "off"`。
- **新增 `.github/workflows/fossa.yml`**：FOSSA 扫描 CI job。**无 `FOSSA_API_KEY` 时自动跳过**
  而非失败 —— 本仓库是公开仓库，外部贡献者的 fork PR 拿不到组织 secret，
  直接跑会把所有外部 PR 标红（那是"没权限"不是"有问题"）。
  同时该 job 无条件跑离线许可清单并上传 artifact，让「策略该允许什么」在仓库侧可复现、可评审。
- **新增 `docs/license-policy.md`**：FOSSA API Key 的创建步骤（后台手动、只显示一次、
  必须选 Push Only 而非 Full API Token —— 后者会把组织读写权限暴露给所有能提 PR 的人）、
  后台三档规则的完整填写清单、以及「仓库侧能改什么 / 不能改什么」的对照表。
- **一个必须知道的 FOSSA 限制**：项目已存在后，改 `.fossa.yml` 的 `policy:` 字段
  **不会生效**（官方明确："changing the `policy:` field ... will *not* change the policy"）。
  切换策略必须在**项目后台** Settings → Issues Policies 里做 —— 这是纯后台操作，
  仓库侧无法替代。
- **FF-15 此前是纸面承诺**：`docs/architecture/index.md` 写着「Release 打包前钩子：
  `scripts/check-license-bundle.sh`（待补）」，而该脚本**从不存在**。现已实现：
  校验产出物内的许可全文是否与仓库根 `LICENSE` **逐字节一致**（根目录若有 `NOTICE` 一并校验），
  不合规即**退出码 1 阻断发布**。
- **产出物真的带上许可了**：此前导出的模型包、安装包、Web 构建包**都不含任何许可声明** ——
  用户把模型包再分发出去时没有许可文本。现在：
  - 新增 `core/license_bundle.py` 作为**唯一真源**，Python 降级服务与 Go 导出桥共用；
  - 导出模型包写入 `LICENSE`（`tests/unit/test_license_bundle.py` 锁住）；
  - `web/package.json` 加 `prebuild` 钩子，从仓库根复制许可进 `web/public/`（不提交副本，避免漂移）；
  - `scripts/build_desktop_bundle.py` 把许可写进 `desktop/bundle/` 根（安装后的 `$RESOURCE` 根）；
  - `deploy/installer/desktop.iss` 的 `[Files]` 安装许可全文；
  - CI 加 FF-15 校验（PR 级查 `web/public`，发布级查 `web/out` + `desktop/bundle` + `api/webui/dist`）。
- **两个 crate 补 SPDX 标识**：`desktop/Cargo.toml` 与 `native/face_tracker/Cargo.toml` 此前
  **没有 license 字段**（`cargo metadata` 里是 `null`），crates.io 与许可扫描都拿不到本 crate
  的许可信息 —— 已补 `license = "Apache-2.0"`。
- **文档残留修正**：`docs/index.html` 的徽章仍写着「Open Source MIT」（ADR-001 自 2026-09-22
  起已是 Rev.4 / Apache-2.0）→ 改为 Apache-2.0。

### 📦 安装包体积：把误打进去的 torch 组移出（约 −500MB）

- **`requirements.desktop.txt` 把 torch 组全量打进了安装包，与项目自己的设计契约矛盾。**
  `core/capabilities.py` 的模块文档明确写着「基础包只带零前提主链路所需的轻依赖；
  SAM2/torch、rembg、mediapipe…等重能力**不进包**，由应用内按需下载」，
  `api/services/capability_manager.go` 的 `capabilityPlans` 也已实现 `sam2_gd`
  组的一键 pip 安装（该组已于 2026-12-15 移除；本条为历史记录）—— 但清单里同时写着 `torch>=2.14.1`、`torchvision`、
  `transformers`、`segment-anything`、`huggingface-hub`，等于**两条路都走了一遍**。
- **而且装了也用不上**：`core/segment_engine/semantic.py::_resolve_backend` 的 `auto`
  要满足「`HAS_TORCH` **且**找到 SAM 权重」才选 `sam`，而装配脚本只内置 ISNet 权重
  （`models/rembg/isnet-anime.onnx`），桌面端的 `auto` **恒走 `isnet`**。
  实测在无 torch 环境下 `_resolve_backend("auto") == "isnet"`，与有 torch 时行为一致。
  **2026-12-15 起 `auto` 固定解析为 `isnet`**（SAM 系后端已移除），历史分支描述仅作记录。
- **代价**：torch 的 win_amd64 wheel 约 119MB（PyPI 实测），解压进 site-packages
  约 400–500MB —— 占 1.4GB 安装包的三分之一左右，换不到任何默认功能。
- **处置**：把这 5 个包移出 `requirements.desktop.txt`（清单 29 → 24 条），
  改为应用内「能力」页按需下载（2026-12-15 起能力页只列
  `rembg` / `mediapipe` / `asr` / `tts` / `diffusion`，torch 组已无对应下载项）。
  **桌面端默认链路零变化**（本来就是 isnet）。
  同步修正三处互相打架的文档，并把 e2e 验收从「要求 torch 存在」改成
  「断言 torch **不**在包内」（`TORCH_ABSENT_OK`）—— 有它反而说明装配回退了。

### 🔍 Rust 依赖多版本：查清了，结论是不收敛

- `desktop/Cargo.lock` 有 **20 个包存在多版本并存**（`syn` 三个大版本
  1.0.109 / 2.0.119 / 3.0.9、`base64` 三个、`schemars` 三个、`toml_edit` 三个等）。
  用 `cargo tree -d` 反查后确认：**这些几乎全部来自 Tauri 的传递依赖**，
  版本分裂由上游 `Cargo.toml` 的 `^x` 约束决定，仓库侧没有杠杆 ——
  例如 `toml_edit` 的三个版本分别被 `proc-macro-crate` 的 1.3.1 / 2.0.2 / 3.5.0
  锁定，而这三个又分别被 `glib-macros` / `gtk3-macros` / `num_enum_derive` 要求。
- **其中一大半在 Windows 构建里根本不参与编译**：全量锁文件 407 个包，
  指定 `--target x86_64-pc-windows-msvc` 后只剩 **280 个**，
  且 GTK 系（`glib` / `gtk` / `cairo` / `webkit2gtk` / `soup3`）为 **0 处**。
  Linux / macOS / Android 专属依赖共 127 个，占全量的 31%。
- **结论**：不做 `cargo update -p` 强行统一。proc-macro 生态按大版本分裂是常态，
  强行拉平会直接破坏上游编译；真要减少体积，正确方向是升级 Tauri 大版本，
  成本与风险都远高于收益。

### ⚙️ Go 构建精简：裁掉 gin 内置的 msgpack 编解码器

- **所有产出 Go 二进制的构建入口统一加 `-tags nomsgpack`**（CI 两个 workflow +
  `build_desktop.{bat,sh}` + `build_tauri_release.{bat,sh}` + `run_tauri_dev.{bat,sh}`
  + `api/start.sh` + README 的手抄命令）。
- **为什么**：gin 的 `binding` 默认内置 msgpack，会连带拉进 `ugorji/go/codec`、
  `net/rpc`、`encoding/gob`、`encoding/base32`（依赖树 327 → 323 个包）。
  本项目**零 msgpack 使用**，Go 代码与前端都查过。该包编译期内存占用尤其大 ——
  在本仓库的构建环境里编译它时，`go build` 直接被 **OOM kill**（`signal: killed`），
  加上该标签后构建成功（产物 15.4MB，`go tool nm` 里 `ugorji` 符号数为 **0**）。
- **契约测试 `tests/unit/test_go_build_tags.py`（11 条）**锁住两件事：
  ① Go 源码与前端不得出现 msgpack —— 否则源码看起来"支持 msgpack"，而带标签的
  构建会在运行时拒绝，属于最难查的一类不一致；② 每个产出二进制的 `go build`
  必须带该标签 —— 漏一处就会让开发构建与发布构建的编解码能力分叉。
  已做反向验证：临时去掉 `api/start.sh` 的标签，测试立即失败并精确报出行号。

### 🔍 前端依赖审计：没有可删的

- `web/package.json` 的 5 个 `dependencies` + 7 个 `devDependencies` 全部必要。
  静态扫描会把 `react-dom` / `@types/*` / `autoprefixer` / `postcss` /
  `typescript` 误判成"未使用"（它们不经 `import` 使用：类型走 `tsconfig`、
  PostCSS 插件走 `postcss.config.js` 的 `plugins` 字段、`tsc --noEmit` 走 CI 步骤），
  逐个核实后保留。`npm` 侧 219 个包仅 2 个存在多版本（`glob-parent` / `picomatch`，
  均为 dev 传递依赖），无优化空间。

### ⚡ 运行时性能：健康检查从「每次 fork 3 个 Python」改成缓存 + 单次探测

实测报告见 [`docs/performance-report-2026-10-23.md`](docs/performance-report-2026-10-23.md)。三处改动全部有前后对比：

- **`/api/health` 原来每次请求拉起 3 个 Python 子进程**（`python --version` +
  `import PIL` + `import numpy`），单次 1.53 s、**零缓存**。而前端连接指示器与
  桌面壳会按秒级轮询它 —— 32 并发下实测 **200 次请求只成功 9 次，耗时 115 s，RPS=2**。
  改为：**合并成 1 次 exec**（一个内联脚本同时拿版本与缺失依赖）+ **30 s TTL 缓存**。
  结果：`/api/health` 命中缓存 **0.0004 s**，并发 200 次 **200/200 成功、1.53 s、RPS=130**
  （吞吐 **65×**，耗时 **75×**）。缓存可用 `?force=1` 绕过；诊断页永远强制实时。
  合并后仍能逐项报出缺失依赖，且**输出无法解析时退回「退出码 0 即可用」**，
  与合并前判据一致（否则会把健康状态平白判成 503）。
- **分层质量评分从 2.27 s 降到约 1.0 s**（`core/segment_engine/layer_quality.py`）：
  两两配对检查里 `ma.sum()/mb.sum()` 原本**每对都算一次**，35 层就是约 1190 次
  60 万像素的全数组归约 —— 改为每层预计算一次（35 次）。新增
  `_iou_from_counts(inter, sa, sb)`，用恒等式 `|A∪B| = |A|+|B|−|A∩B|` 替代
  `(a|b).sum()`，把「调用方已经算过 inter、却还要再扫两遍全图」的浪费去掉。
  实测 `check_duplicates` 0.834 s → 0.189 s、`check_overlap` 0.705 s → 0.159 s（各 4.4×）。
  **正确性**：旧版 vs 新版对同一输入端到端对比，`steps.layering.quality`
  **逐字段完全一致**（`defect_count 0→0`、`explained_fraction 0.9898→0.9898`）。
- **`generate_occlusion_map` 去掉 O(n²) 次全图扫描**（`core/segment_engine/composer.py`）：
  它是 35 层两两遮拦检测（595 对），原实现对**每一对**都调 `_bbox_overlap`，
  而它内部是 `np.where(mask)` —— 一次 66 万像素的全画布扫描，合计约 **1190 次**。
  包围盒只与掩码本身有关，改为每层预计算一次（35 次），循环里只比 4 个整数。
  实测 `compose` **2.822 s → 1.563 s**（1.8×），`generate_occlusion_map` 跌出热点列表。
  **正确性用最强口径验证**：旧版 vs 新版各跑一次完整管线，对比 **130 个产物的 SHA256** ——
  所有 PNG / moc3 / texture / `exp3.json` / `motion3.json` **逐字节一致**，
  仅 4 个元数据文件不同且差异全是时间戳与输出目录路径。
- **PNG 压缩级别（6→1）经评估后否决**：初版报告估「可省 1.4 s」，但拆开 88 次
  `Image.save` 后发现 **98% 是交付物**（层图 / 纹理 / 优化图），可安全降级的中间预览
  只占 2.3%（0.069 s，降级仅省 0.032 s）。函数名 `_export_preview_layers` 有误导性 ——
  它写的就是用户拿去 PS 编辑的 `layers/*.png`。全局降级会让每张层图体积 +20%，
  代价大于收益，故**不做**，转而优化了上面的 `generate_occlusion_map`。
- **`synthesize_face_geometry` 复用眼睛层合成结果**（`core/segment_engine/composer.py::_eye_solid`）：
  同一侧眼睛在一次合成里被算 **3 遍** —— `_synthesize_tear` 调一次 `_eye_anchor`、
  `_synthesize_cheek` 又调一次、`_synthesize_eyelid` 自己再合成一遍，每遍都是
  66 万像素的浮点 alpha 合成。改为按 `tuple(sources)` 缓存（**不能按 index**：
  两个调用方传的层顺序相反，见下条）：`synthesize_face_geometry` **0.932 → 0.791 s**，
  `_synthesize_tear` **0.303 → 0.165 s**。产物逐字节一致（130 个产物 SHA256 对比）。
- **记录一处既存不一致（未修）**：`_eye_anchor` 用原始 `EYELID_SOURCES` 顺序
  （`irides → eyewhite → eyes`，虹膜在底层），`_synthesize_eyelid` 用 `_draw_order`
  排序后（`eyes → eyewhite → irides`，虹膜在顶层）—— 两者合成的其实是**不同的图**；
  且 `eye_left`/`eye_right` 不在 `STANDARD_LAYER_ORDER` 里。修它会改变产物像素，
  属产品决策，故本轮只记录（见性能报告 §0.1）。
- **生成管线端到端 11.92 s → 9.41 s**（中位，3 次，累计 −21%）。
- **Go 侧补上 pprof（默认关闭，双重闸门）**：必须 `LIVE2D_PPROF=1` **且**监听回环
  才挂载；设了变量却监听 `0.0.0.0` 只打警告不挂载。此前 `grep pprof api/` 无结果，
  只能测 RSS。现在可拿到堆分解：`HeapAlloc` 仅 2.29 MB，`Sys` 12.7 MB 里
  GC 元数据 1.97 MB —— **坐实 Go 内存基本全是 runtime 固定开销，无优化空间**。

### 🐛 顺手修掉的存量 bug

- **`scripts/fossa_license_inventory.py` 在 CI 上会崩**（本轮引入、CI 首次暴露）：
  crates.io 限流时 `resp.read()` 抛 `http.client.IncompleteRead`，它继承
  `HTTPException` 而**不是** `OSError`，而 `_get_json` 的 except 只列了
  `URLError/TimeoutError/ValueError/OSError` —— 异常逃出线程池，整个
  「依赖许可清单」步骤 exit 1。本地网络稳定时完全测不出来。
  已把 `http.client.HTTPException` 归入「可重试」分支，并补 3 条单测
  （IncompleteRead / RemoteDisconnected / 正常解析）。

- **`drivers/audio/capture.py` 的可选依赖保护写窄了**：`except ImportError` 没能兜住
  `sounddevice` 在「装了但系统缺 PortAudio」时抛的 **OSError**（它载入即 `dlopen libportaudio`）。
  这个 OSError 会逃出导入链，把**整条导入链打挂** —— 表现为「只是没装麦克风依赖，
  结果所有测试都收集失败」。已改为 `except (ImportError, OSError)`。
  （`sounddevice` 0.4.6 与 0.5.6 行为相同，是存量问题，与本次版本抬升无关。）

- **wheel 陈旧缓存让安装包装配直接中断**（本轮引入、CI 首次暴露）：`actions/cache` 用
  `restore-keys` 前缀匹配，`requirements.desktop.txt` 改了仍会把**旧版本**的 wheel 目录恢复出来；
  而 `download_wheels()` 只要看到 `*.whl` 就判定「复用」，跳过重新下载 —— 随后
  `pip install --no-index --find-links` 在离线目录里找不到抬高后的下限，装配以
  `ERROR: Could not find a version that satisfies the requirement Pillow>=13.0.0
  (from versions: 12.3.0)` 失败（run 40107364798）。已改为在 wheel 目录写入
  `.requirements.sha256` 指纹标记，指纹不一致就丢弃旧 wheel 重新下载。
  已用真实 PyPI 对 `win_amd64/cp312` 做全量解析预检，76 个包全部可解。

- **`npx next build` 绕过了 `prebuild`，产出物漏掉许可全文**（本轮引入、CI 首次暴露）：
  许可复制挂在 `web/package.json` 的 `prebuild`（`scripts/copy-license.mjs`），
  而 `tauri-build.yml` / `ci.yml` 的桌面静态导出步骤、`build_tauri_release.sh`、
  `run_tauri_dev.sh` 四处写的是 `npx next build` —— **npm 生命周期钩子不会执行**，
  于是 `web/out` 与内嵌的 `api/webui/dist` 里没有 `LICENSE`，FF-15 发布闸门
  「2 项不合规，阻断发布」（run 40108785626）。四处已统一改为 `npm run build`。

- **四段式版本号 `0.10.8.1` 违反 Cargo / Tauri 的 semver 约束**（本轮引入）：
  `desktop/Cargo.toml` 写成 `version = "0.10.8.1"` 后，任何 cargo 操作直接失败 ——
  `error: unexpected character '.' after patch version number`。
  这意味着**该版本号下安装包永远编不出来**。已收敛为严格三段式 `0.10.9`
  （0.10.8 的补丁版），Python / Web / Go / 桌面 / CI 标签全部统一，无版本漂移。

- **验收闸门把「产品其实通过」判成了失败**（本轮引入、CI 首次暴露，两处叠加）：
  1. `verify_desktop_install.ps1` 的必装清单仍要求
     `python\Lib\site-packages\torch`，而本版已按 `core/capabilities.py` 的契约把
     torch 移出安装包、改为应用内按需下载 —— 于是正确状态被判 `[FAIL]`（run 40117632817）。
     已从必装清单移除，torch 检查改为三态：导入成功 `OK`；目录存在但导入失败 `WARN`
     （真问题）；目录不存在 `INFO: not bundled (on-demand capability, by design)`。
  2. 脚本没有显式 `exit`，而内部有多个**本就该失败**的探测（`import torch`、
     `Get-Process` 找不到进程）把 `$LASTEXITCODE` 留成非 0；GitHub Actions 的 pwsh
     包装器以它为步骤退出码 → 报告写着 `RESULT: PASS`、步骤却是 `exit 1`（run 40118523128）。
     已让脚本按自身结论显式 `exit`，workflow 步骤也改为显式取脚本退出码，
     不再依赖隐式继承。

  修完后对**已发布产物**复跑：`RESULT: PASS`，0 失败 0 警告（run 40119429913）。
  这个 bug 的危险性在于方向 —— 它会让「产品没问题」的版本被闸门拦下，
  反过来削弱大家对闸门的信任。

### 📊 治理结果（OSV.dev 全量复扫，口径对齐 FOSSA）

| 生态 | 治理前 | 治理后 |
|---|---|---|
| PyPI | 157 条 | **0 条** |
| Go | 48 条 | 1 条 |
| npm | 5 条 | 1 条 |
| crates.io | 6 条 | 4 条 |
| **合计** | **129 条** | **6 条** |

剩余 6 条**全部没有修复版本**，逐条原因见 `docs/LIMITATIONS.md` §10。

### 🧾 发布凭据（release receipt）

| 项 | 值 |
|---|---|
| 版本 / 标签 | `v0.10.9` |
| 源码修订 | `e620762` |
| 安装包产物 | `Live2D.Master.Agent_0.10.9_x64-setup.exe` — **359,250,342 B（342.63 MiB）** |
| 构建运行 | [CI/CD Pipeline on v0.10.9 · run 40115248808](https://github.com/mw2wbyys6t-sudo/live2d-auto-pipeline/actions/runs/40115248808) |
| 产物级验收 | `RESULT: PASS`，**0 失败 0 警告** —— [run 40119429913](https://github.com/mw2wbyys6t-sudo/live2d-auto-pipeline/actions/runs/40119429913)：SHA256 校验通过、静默安装退出码 0、16 项随包文件齐全、`/api/health` python_ok=true、诊断 8 项全 OK；安装后占用 947.5 MB |
| SHA256 | `1b371d525aca630e854d8e91cd0801c7237095fbca9fc6590b5083e4106c3d47`（由 `Windows Installer Acceptance` 在已发布产物上实测，已回填为验收闸门的默认校验值） |
| 回滚目标 | 卸载后重装上一版 `v0.10.8`；用户数据在 `%APPDATA%` 与「文档」保留，卸载不清空 |

> **本版不臆造产物哈希。** 体积是 Release 附件的真实字节数；上一版 v0.10.8 实测
> 461.62 MiB（sha256 `0186257…71b5`），本版 **342.63 MiB**，净减 **119 MiB（−26%）**。
>
> 注意：此前各处宣传的「−500 MB」指的是 **torch 组本身的体积**，不是安装包的净减少量 ——
> 同期 rembg 传递依赖（scikit-image / numba / llvmlite 等）把一部分节省抵消掉了。
> 这里按实测净变化如实修正。

## [v0.10.8] — 2026-10-17 — 代号「Honest Desktop」

> **本版目标**：让安装包"装完真的能用"，并把"看起来能用、实际没有"的东西清掉。

### 🔴 修复（会直接坑到用户）

- **安装包不再缺运行时**：Tauri NSIS 改为自带嵌入式 CPython 3.12 + 全量离线依赖（**92 个包**，site-packages 约 **1.4 GB**）+ `app/` 源码树 + `live2d-api.exe` / `face_tracker.exe` / `onnxruntime.dll` / YuNet / `face_landmarker.task`。装配由 `scripts/build_desktop_bundle.py` 完成，下载物 SHA256 锁定，构建期冒烟 9/9 必装模块。
- **「后端未找到」根因修复**：`resources` 从数组 `["bin/*"]`（会落进 `$RESOURCE\bin\`）改为 map `{"bundle/": ""}`（扁平），并扩展 `find_go_binary` 的候选路径。
- **导出页 PSD 100% 失败**：前端改为合并外层 envelope 的 `success`（内层 `data` 本就没有该字段）。
- **角色保存/删除假成功**：去掉 `.catch()` 伪造对象与静默吞错，失败保留原状态并报错。
- **See-through 假成功**：接口从不抠图却返回 `200 + success:true`，改为 **501** + 可读原因。
- **LLM 兜底假回复**：新增 `fallback:true` 标记，并在文案前显示「离线兜底回复」。
- **Python 面捕假运行**：启动后校验 `is_running()`，失败返回 **503**。
- **PSD 降级下载 404**：`psd_path` 不再返回目录，改给 `package_dir` + `fallback_reason`。
- **连接状态「Offline」误报**：连接指示器原先按 `/api/health` 的 `res.ok` 判定，
  而该端点在后端可达、仅缺少**可选** Python 依赖（PIL/numpy）时返回 **503**，
  导致「弱依赖缺失」被误报成整体离线。现改为**收到任何 HTTP 响应即视为后端可达**
  （仅网络不可达才判 `Offline`）；缺依赖详情仍由 `/health` 环境自检页与 `/api/status` 呈现。
  （`web/lib/api-client.ts` 的 `healthCheck()`）

### 🟡 移除（无效控件，改了也不影响结果）

- 生成页：Provider / 风格 / Steps / CFG。
- 导出页：Include physics / expressions / motions、Compression。
- Live2D 页：静态模型结构树、Physics 面板、Wireframe 开关。

### 🟢 如实标注

- `/api/info` 的 `features` 改为按实际探测生成，并新增 `notes`。
- `/api/models`、`/api/expressions` 明确标注「内置示例列表」。
- 仪表盘延迟改为真实测量；GPU 显示「未探测」。

### 📦 安装包变化

- 体积从 ~8 MB 变为 **461.62 MiB（484,048,467 字节）**（自包含运行时，正常）。
- SHA256：`01862574322e45410ecad57587bcdce7413e968387b267fe1fdf8a4d605b71b5`
- **旧 v0.10.7 的 8 MB 包不可用**（缺 Python 运行时 / 源码树 / 模型），该资产已从 Release 撤下并在发布说明中加了警示；请先卸载旧版再装本版。

### 🧪 安装后自检（本版新增）

- `scripts/windows/verify_desktop_install.ps1`：检查 17 项关键文件、随包解释器与核心依赖、`/api/health` 与 `/api/diagnostics`、残留进程，输出 `PASS / PASS with warnings / FAIL`。
- 新增 `/api/diagnostics` 端点，逐项返回运行时状态（解释器路径、依赖可用性、模型、输出目录）。

### ✅ 实机安装验收（2026-10-17）

在 GitHub `windows-latest` 上对**发布资产本身**做了真实安装验收（[run #39046077810](https://github.com/mw2wbyys6t-sudo/live2d-auto-pipeline/actions/runs/39046077810)），结果 **`RESULT: PASS`**：

| 检查 | 实测结果 |
|---|---|
| 产物哈希 | `321,047,178` 字节，sha256 与发布值一致 |
| 静默安装 | 安装器退出码 `0`，落在 `%LOCALAPPDATA%\Live2D Master Agent` |
| 文件完整性 | **17 项全部存在**（含 `live2d-api.exe` / `live2d-master-agent.exe` / `python\` / `app\` / `models\`） |
| 随包解释器 | Python `3.12.10`；7 个核心模块可导入；`mediapipe 0.10.31`；`torch 2.14.1+cpu`；`sitecustomize` 生效 |
| 后端 | `live2d-api.exe` 启动后 `/api/health` 返回 `python_ok=true` |
| 诊断 | 8 项 `check:*` 全 ok（后端 / 解释器 / 脚本目录 / 产物目录可写 / 面捕程序 / YuNet 模型 / ONNX Runtime / 仅回环监听） |
| 退出 | 停止后无 `live2d-api` / `face_tracker` 残留 |

> 期间发现并修复了一个**验收脚本自身的 bug**：脚本按 productName 找 `Live2D Master Agent.exe`，而 Tauri 产物实际是 Cargo 包名 `live2d-master-agent.exe`，导致首轮误报 FAIL。现已兼容两种命名。

### ⚠️ 仍需人工确认（自动化覆盖不到）

- GUI 逐项操作：生成 → 分层 → 导出 → 预览 → 桌宠。
- 摄像头权限与面捕实际驱动效果（已确认程序 / 模型 / 运行库齐备，但未接摄像头跑过）。
- 桌宠窗口的多窗口 / 置顶行为。
- **安装包未签名**，首次运行会触发 SmartScreen 告警。签名管线已就绪（`scripts/windows/sign_artifacts.ps1`），默认 `L2D_SIGN_MODE=off` 不生效。

### ↩️ 回退

- 卸载后重装本版即可；用户产物在 `%APPDATA%\Live2DMasterAgent` 与「文档\Live2DMasterAgent」，卸载不清空。

### 🧾 发布证据（release receipt）

| 项 | 值 |
|---|---|
| 版本 / 标签 | `v0.10.8`（annotated tag `02592f3` → 提交 `69b27d1`） |
| 源码修订 | `69b27d1` — `chore(release): v0.10.8 - Honest Desktop`，发布线 `main`（trunk） |
| 构建运行 | [CI/CD Pipeline #39033114624](https://github.com/mw2wbyys6t-sudo/live2d-auto-pipeline/actions/runs/39033114624)（tag 触发；`windows-installer` 仅 tag 构建） |
| 构建环境 | `windows-latest`；Node 20 / Go 1.25 / Rust stable / Python 3.12.10 |
| 必须通过的检查 | Python Tests 3.10 / 3.11 / 3.12（3.12 实测 **504 passed / 96 skipped**）、Go build + test、Next.js build + TS check、装配冒烟（**必装 9 项全部可导入**） |
| 依赖解析 | `requirements.desktop.txt`（29 个直接依赖）→ win_amd64 / cp312，实装 **92 个包**，site-packages **1.4 GB** |
| 装配产物体积 | python 1.4 GB + app 1.9 MB + models 171.7 MB = **1.76 GB**（未压缩） |
| 钉住且强制校验 | `python-embed` `4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3`<br>`yunet-onnx` `8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4`<br>`face-landmarker-task` `64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff`<br>（来源 `scripts/windows/hashes.json`，不匹配即构建失败） |
| 已实测但未强制 | `onnxruntime-dll` `0c42dc4e278f0968fdf9ebf1b1e54a74c657a9942e70803e453c91993451cf4c`（17,253,176 字节）——`hashes.json` 该项为空，且脚本当前未对该文件调用 `verify_hash`；**回填哈希并补上校验调用**后才转为强制 |
| 产物 | `Live2D.Master.Agent_0.10.8_x64-setup.exe` — **461.62 MiB / 484,048,467 字节** |
| 产物校验 | `sha256:01862574322e45410ecad57587bcdce7413e968387b267fe1fdf8a4d605b71b5` |
| 下载可达性 | Release 直链匿名请求 `HTTP 200`，`content-length: 484048467`（已实测） |
| 实机验收 | 新资产 [run #39605949729](https://github.com/mw2wbyys6t-sudo/live2d-auto-pipeline/actions/runs/39605949729)（提交 `ce20820`）：`RESULT: PASS`——`484,048,467` 字节、sha256 与发布值一致、安装器退出码 `0`、`/api/health` `python_ok=true`、17 项自检通过。上一版资产为 [run #39046077810](https://github.com/mw2wbyys6t-sudo/live2d-auto-pipeline/actions/runs/39046077810)，同样 PASS |
| 资产替换 | 2026-10-21 用 CI run [#39580133583](https://github.com/mw2wbyys6t-sudo/live2d-auto-pipeline/actions/runs/39580133583)（提交 `d7c46e0`）的产物替换了 Release 资产，加入腮红/眼泪网格键形不透明度驱动修复；文件名与下载 URL 不变 |
| 替代关系 | 取代 `v0.10.7`；其 8 MB 坏资产已删除，发布说明顶部加了警示 |
| 回滚目标 | 卸载后重装**同一产物**（v0.10.8）；用户数据在 `%APPDATA%` 与「文档」保留，卸载不清空 |
| 例外 | 未签名（SmartScreen 告警）；无自动更新；无 MSIX / Store 分发 |
| 复核方式 | `(Get-FileHash "<安装包>" -Algorithm SHA256).Hash` 与上方 `sha256` 比对 |

---

## [v0.10.7] — 2026-10-16 — 代号「Dependency Governance」

> **本版目标**：仓库侧依赖治理 + 发布流程修复。抬高 Python/npm 依赖下限以消除已知 CVE 面、降低 FOSSA 安全/质量告警；修复「Release 有 tag 无资产」的发布回归；并清零全栈版本号残留漂移。

### 🔵 修复与维护

#### 依赖治理（安全 / 质量）
- `requirements.txt` 依赖下限抬高（对齐 dependabot 已通过 CI 的目标）：Pillow 10.0.0→12.3.0、numpy 1.24.0→2.5.4、urllib3 2.2.2→2.8.0、aiohttp 3.10.11→3.14.5、edge-tts 6.1.0→7.2.8。
- 全仓确认无 numpy 2.x 已移除 API 依赖（`np.float_`/`np.NaN`/`np.object_` 等零命中）。
- 修正 `requirements.txt` 中关于 live2d-py 的过时说明：PyPI 已提供 cp311-abi3 预编译 wheel，基础包钉 `==0.8.1`（1.0.0 移除 `live2d.v3`，与验收链不兼容）。
- `web/package.json`：lucide-react 1.53.0→1.55.0、@types/node 26.6.4→26.6.5。

#### 发布流程修复
- **问题**：v0.10.6 的 GitHub Release 资产为空（`assets: []`）——`release` job 只发布 `dist/*`，而该 workflow 从不生成 `dist/*`。
- **修复**：新增 tag 触发的 Windows NSIS 构建 job，并把安装包上传到对应 Release。

#### 版本号统一
- 残留漂移清零：`web/components/Sidebar.tsx`（v0.10.5）、`web/pages/index.tsx`（v0.10.5）、`web/lib/api-client.ts`（fallback v0.10.5）、`install.py`（v0.10.0）、`deploy/installer/desktop.iss`（0.10.2）、`requirements.txt` 头部横幅（v0.10.2）全部对齐到 **0.10.7**。

### 已知限制
- FOSSA 的三项检查（Dependency Quality / License Compliance / Security Analysis）为第三方 SaaS 状态，需在 FOSSA 后台按策略/忽略规则收敛；本版仅做仓库侧治理以降低报道数。
- 桌面安装包当前仅含 Go 后端 + 内嵌 Web UI + Rust 面捕二进制；Python 运行时随包分发属 P0 打包计划（见 `docs/project_understanding.md`）。
- README 曾宣称的单文件 `Live2DMasterAgent.exe` / `-portable.zip` 实际并无脚本产出，本版已按真实产物修正说明。

---

## [v0.10.6] — 2026-10-15 — 代号「Desktop First」

> **本版目标**：解决 CI 构建失败并统一全栈版本号。dependabot 提出的 pixi.js v7→v8 大版本升级因 API 不兼容（v8 移除 PlaneGeometry、重构 Geometry Buffer/Texture API）导致 Next.js TypeScript 检查失败，本版关闭该 PR 并在 dependabot 配置中忽略 pixi.js major 升级，确保发布管线畅通。

### 🔵 修复与维护

#### CI 构建失败修复
- **问题**：dependabot PR #18 将 `pixi.js` 从 7.4.3 升级到 8.22.0，`web/lib/live2d-player.ts` 使用的 v7 API（`PlaneGeometry`、`geometry.getBuffer('aVertexPosition')`、`tex.baseTexture.resource` 等）在 v8 中全部变更，TypeScript 检查失败。
- **修复**：关闭 PR #18，在 `.github/dependabot.yml` 中为 `pixi.js` 增加 `version-update:semver-major` 忽略规则，避免反复提出破坏性大版本 PR。pixi.js v8 迁移留待后续专门迭代。

#### 版本号统一
- 此前各端版本号不一致（Python 0.10.3 / Go 0.10.5 / Web 0.10.5 / Desktop 0.10.3），本版全部对齐到 **0.10.6**：
  - `core/version.py`：`0.10.3` → `0.10.6`
  - `api/handlers/handlers.go`：`v0.10.5-go` → `v0.10.6-go`
  - `api_server.py`：`v0.10.3-py` → `v0.10.6-py`
  - `web/package.json` / `web/package-lock.json`：`0.10.5` → `0.10.6`
  - `desktop/Cargo.toml` / `desktop/tauri.conf.json`：`0.10.3` → `0.10.6`

### 已知限制

- pixi.js 仍为 v7，v8 迁移（含 WebGPU 支持）需单独排期
- macOS / Linux 桌面打包脚本仍以 Windows 为主

---

## [v0.10.5] — 2026-10-11 — 代号「Desktop First」

> **本版目标**：全面转向桌面应用为唯一分发形态。移除 Docker 和独立 Web 部署模式，保留 Next.js 前端用于桌面内嵌和开发调试。核心动机：AI 推理需要直接利用本地 GPU/CPU，容器化部署无法高效访问硬件加速。

### 🔴 架构变更（BREAKING）

#### 移除 Docker 部署
- **删除** `Dockerfile`（三阶段构建：Go API + Next.js Web + Python 运行时）
- **删除** `docker-compose.yml`（All-in-one 服务编排，含独立前端服务 :3000）
- **删除** `.dockerignore`
- **删除** `deploy/docker/entrypoint.sh`（含独立启动 Next.js `next start -p 3000` 逻辑）
- **CI 移除** `docker-build` job 及 `release` 的 `needs` 依赖

#### 移除 Web 托管配置
- **删除** `web/public/_headers`（Cloudflare Pages / Netlify 专用安全头；桌面版由 Go 同源服务统一注入安全头）

### 🔵 保留与调整

#### 保留 Next.js 前端源码
- `web/` 目录完整保留——桌面版仍需 Next.js 静态导出（`output: 'export'`）嵌入 Go 二进制
- `next.config.js` 保留双模式：`NEXT_STATIC_EXPORT=1`（桌面构建）vs 默认 standalone + rewrites（开发调试）

#### 文档更新
- `README.md`：桌面应用提为推荐方式，Docker 章节移除，独立 Web 启动降级为「开发模式」
- `docs/DEPLOY.md`：重写为桌面安装指南为主，补充源码构建桌面应用的完整流程
- `docs/QUICKSTART.md`：安装章节改为桌面应用优先
- `docs/ARCHITECTURE.md`：技术栈表中部署方案更新为「桌面应用 (Go embed)」

### 已知限制

- 开发模式仍需手动启动两个终端（Python 后端 + Next.js 开发服务器）
- macOS / Linux 桌面打包脚本尚未完善（当前主要支持 Windows Inno Setup 安装包）

---

## [v0.10.4] — 2026-10-11 — 代号「Hardened Shell」

> **本版目标**：系统性安全加固——堵住 5 类审计发现的安全缺陷，覆盖前端面捕、文件导出、静态产物服务、SSRF 防护和批量导入内存安全。

### 🔴 安全修复（SECURITY）

#### S1. 桌面端面捕恢复 — CSP 放行 MediaPipe + Permissions-Policy 允许 camera（审计 A）
- **问题**：CSP `connect-src` 缺少 MediaPipe CDN 回退源（`cdn.jsdelivr.net` / `storage.googleapis.com`），导致桌面端摄像头面捕在 CDN 回退路径下被浏览器阻断；Permissions-Policy 设为 `camera=()` 直接全局禁用摄像头 API。
- **修复**：
  - [api/main.go](api/main.go) 提取命名安全头中间件 `securityHeadersMiddleware()`，CSP `connect-src` 放行 `cdn.jsdelivr.net` + `storage.googleapis.com`，`media-src` 增加 `blob:`
  - Permissions-Policy 从 `camera=()` 修正为 `camera=(self)`
  - [web/public/_headers](web/public/_headers) 同步更新，覆盖非嵌入式部署场景
- **测试**：[api/p4_csp_permissions_test.go](api/p4_csp_permissions_test.go) 验证 CSP 包含所需源、Permissions-Policy 允许 `self` 摄像头

#### S2. zip 导出不再跟随符号链接 — 修复 symlink 泄露 + fd 累积（审计 C）
- **问题**：`export_zip.go` 使用 `os.Open` 跟随符号链接，攻击者可在打包目录中放置指向敏感文件的 symlink 导致越权读取；`defer f.Close()` 在 `filepath.Walk` 回调中累积文件描述符，大批量打包时可能耗尽 fd。
- **修复**：
  - 增加 `!info.Mode().IsRegular()` 检查，跳过 symlink / 设备 / 管道等非普通文件
  - 将 `defer f.Close()` 替换为 `io.Copy` 后显式关闭，消除 fd 累积
  - 增加 `io.Copy` 字节数与 `info.Size()` 一致性校验
- **测试**：[api/handlers/p4_zip_symlink_test.go](api/handlers/p4_zip_symlink_test.go) 构造指向外部秘密文件的 symlink，验证产物不含 symlink 及泄露内容

#### S3. /output/ 目录列举禁用（审计 D）
- **问题**：`ServeOutput` 直接调用 `http.ServeFile`，当请求路径指向目录时返回 HTML 目录列举，泄露所有生成产物文件名。
- **修复**：[api/handlers/handlers.go](api/handlers/handlers.go) ServeOutput 增加 `info.IsDir()` 检查，目录请求统一返回 404 JSON。
- **测试**：[api/handlers/p4_output_dir_test.go](api/handlers/p4_output_dir_test.go) 验证目录请求返回非 200、普通文件仍正常下载

#### S4. SSRF DNS Rebinding TOCTOU 收口（审计 B）
- **问题**：图片下载链路虽然做了 URL 校验（协议、IP 黑白名单），但校验与实际 HTTP 请求之间存在 TOCTOU（Time-of-Check-Time-of-Use）窗口：攻击者可在校验通过后、请求发起前通过 DNS rebinding 将域名解析切换到内网 IP。
- **修复**：
  - [core/image_gen/base.py](core/image_gen/base.py) 引入 threading-local DNS 钉扎机制
  - `CheckedURL` 校验时缓存 `addr_infos`，`checked_image_download` 下载时通过 `DNSPin` 上下文管理器锁定解析结果，确保下载阶段使用的 IP 与校验阶段完全一致
- **测试**：[tests/unit/test_checked_download.py](tests/unit/test_checked_download.py) 新增 5 个 DNS 钉扎回归用例（21/21 通过）

#### S5. PNG 批量导入内存放大修复 — 两遍扫描（审计 E）
- **问题**：批量导入时一次性对所有上传文件执行 `image.Decode`（完整像素解码），200 张 4K PNG 会同时占用约 10GB 内存。
- **修复**：
  - [api/services/imaging.go](api/services/imaging.go) 提取 `checkImageConfig` 函数，封装 header-only 尺寸校验逻辑
  - [api/services/upload_service.go](api/services/upload_service.go) 改为两遍策略：
    - **Pass 1**：逐文件 `checkImageConfig`（仅读 header）→ 收集最大画布尺寸 + 元数据
    - **Pass 2**：逐文件 `Decode` → `NormalizeToCanvas` → 写入 → 立即释放
  - 峰值内存从「N 张同时解码」降至「1 张解码 + N 个 header」
- **测试**：[api/services/p4_png_twopass_test.go](api/services/p4_png_twopass_test.go) 导入 3 张不同尺寸 PNG，验证全部归一化到最大画布

### 🔵 工程改进

- **安全头集中管理**：Go 后端安全头从匿名中间件提取为命名函数 `securityHeadersMiddleware()`，便于测试和维护
- **TDD 覆盖**：全部 5 项修复均通过红绿流程交付，回归测试覆盖 symlink 泄露、DNS rebinding、目录列举、CSP 头、内存安全等场景

### 验证状态

| 检查项 | 结果 |
|--------|------|
| `go build ./...` | ✅ 通过 |
| `go test -race -count=1 ./...` | ✅ 全包通过 |
| `go vet ./...` | ✅ 无告警 |
| `pytest test_checked_download.py` | ✅ 21/21 |
| `npx tsc --noEmit` | ✅ 仅预存 preview.tsx 噪音 |

### 已知限制

- CSP 仍保留 `'unsafe-inline'` 和 `'unsafe-eval'`——前者用于内联样式，后者用于前端动态加载。后续版本可通过 nonce 收紧。
- DNS 钉扎仅覆盖 `checked_image_download` 路径；若新增其他出站 HTTP 调用，需同样接入 `DNSPin`。

---

## [v0.10.3] — 2026-10-08 — 代号「Sandbox-Ready」

> **本版目标**：解决阻碍「下载双击就能在本地沙箱跑通完整生成流程」的最致命问题，为本地开发与首次运行做好万全准备。

### 🔴 致命问题修复（FATAL）

#### F1. 离线兜底生图正式接入主流程
- **问题**：此前「完全离线」根本跑不通——主工作流走的是 ProviderRouter，最终兜底的 Pollinations 需要联网。项目里有一个真正的离线生成器 `local_image_generator.py`，但它只被 Go 旧路径调用，主流程根本不走它。
- **修复**：新增 `LocalPlaceholderProvider`（[core/image_gen/local_placeholder.py](core/image_gen/local_placeholder.py)），注册为路由优先级最末位。所有云端 provider 不可用时（无 Key / 断网），自动产出确定性占位立绘（渐变背景 + 角色剪影 + 提示词水印），并如实标注 `local_placeholder=True`。
- **影响**：「输入文本 → 生成 → 分层 → 导出 → 预览」主链路在**完全离线**条件下也能走通。

#### F2. PSD 缺少 psd-tools 时不再让整个流程前功尽弃
- **问题**：图片已生成、分层已完成，但因为可选依赖 `psd-tools` 没装上，整个 workflow 抛 `RuntimeError`，所有产物白做。
- **修复**：PSD fallback 从「致命错误」降级为「带警告的降级」（[core/workflow.py:533](core/workflow.py#L533)）。缺少 psd-tools 时产出 PNG 包 + 警告，后续 Live2D 导出继续走通。

#### F3. 双击 exe 时项目根定位更健壮
- **问题**：候选目录列表只有容器约定路径（`/workspace /app /repo /project`），在普通 Windows 用户电脑上不存在。
- **修复**：追加 `exe 同级 runtime/ 子目录`作为候选（便携版常见布局）；全部找不到时如实记录警告，不静默继续（[api/config/config.go:178](api/config/config.go#L178)）。

### 🟠 严重问题修复（CRITICAL）

#### C4. /api/health 不再永远返回 200
- **问题**：健康检查永远 OK，前端误判后端可用，点「生成」立刻崩——「先成功后失败」比直接报错更令人困惑。
- **修复**：HealthCheck 启动后跑一次 Python 解释器探针，不可用时返回 503 + 中文说明（[api/handlers/handlers.go:60](api/handlers/handlers.go#L60)）。

#### C5. 端口冲突不再直接 log.Fatalf 崩溃
- **问题**：小白双击两次 exe，第二次撞端口，原实现直接 `log.Fatalf` 退出且无任何可读提示。
- **修复**：绑定前用 `net.Listen` 探测端口，被占时给出中文友好提示（关闭已运行实例 / 换端口）（[api/main.go:143](api/main.go#L143)）。

#### C6. Python 后端默认端口对齐到 8080
- **问题**：Python 后端默认监听 8000，但前端 Next.js 代理目标是 8080。降级模式启动后所有请求 404。
- **修复**：`api_server.py` 默认端口改为 8080，与 Go 后端及前端代理目标一致。

### 🔵 工程改进

- **版本号集中化**：Go 后端新增 `Version` 常量（`v0.10.3-go`），消除散落多处的硬编码版本字符串。
- **未接入配置诚实标注**：SDWebUI / TTS / Redis / MediaPipe 四个仅预留的配置项添加注释，避免用户误以为修改它们会生效。

### 已知限制

- 离线占位图是**确定性剪影**，不是真实 AI 生成结果——它会如实标注 `LOCAL-PLACEHOLDER`。配置 API Key 或联网后可获得真实立绘。
- HSV 兜底分层质量近似 K-means，产出部位可能嘴眼歪斜。建议安装 SAM 模型以获得最佳效果。

---

## [v0.10.2] — 2026-09-29 — 代号「Offline & Desktop Pack」

- 离线兜底生成器 + PSD 图层名识别 + 桌面打包工具链 + 相关项目调研

## [v0.10.1] — 自研 moc3 导出管线

- 官方 Cubism 参数驱动 + 官方内核逐像素验收

## [v0.10.0] — 角色一致性 + 语义分割 + Live2D 导出

- Character consistency system, semantic segmentation, Live2D export.
