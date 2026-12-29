# 桌面版（Desktop）

> 把 Pygmalion Studio 变成**电脑里的软件**：双击安装包，桌面窗口里就是完整工作台。
> 不需要 Node 开发服务器、不需要自装 Python、不需要端口代理。

## 形态与架构

```
┌──────────────────── Pygmalion Studio.exe（Tauri 壳）────────────────────┐
│  Rust + WebView2：拉起 Go 后端、等待健康检查、退出时回收子进程               │
└───────────────────────────────┬────────────────────────────────────────────┘
                                │ spawn，等待 127.0.0.1:8080 就绪
                                ▼
┌──────────────────── $RESOURCE/live2d-api.exe（Go 后端）────────────────────┐
│  ├─ 内嵌 Web 工作台（go:embed ← Next.js 静态导出，同源服务）                │
│  ├─ API（生成 / 分层 / 导入 / 导出 / 桌宠 / 面捕 WebSocket）                │
│  ├─ Python 桥 → $RESOURCE/python/pythonw.exe 执行 $RESOURCE/app/core/*      │
│  └─ 原生面捕桥 → $RESOURCE/face_tracker.exe（onnxruntime.dll + YuNet）      │
└────────────────────────────────────────────────────────────────────────────┘
```

安装后的资源目录（`{res}` = Tauri `resource_dir`）：

```
{install}\Pygmalion Studio.exe
{res}\live2d-api.exe
{res}\face_tracker.exe
{res}\onnxruntime.dll
{res}\models\face_detection_yunet_2023mar.onnx
{res}\models\face_landmarker.task
{res}\python\               嵌入式 CPython 3.12 + 离线 site-packages
{res}\app\                  core/ drivers/ live2d_builder/ llm_bridge/ prompts/ templates/
```

布局标记是 `{res}\app\core\workflow.py`：Go 端 `config.ApplyDesktopLayout` 命中后
自动把解释器、源码树、用户数据目录解析到位（详见 ADR-007）。

用户数据**严格不写安装目录**：

```
%APPDATA%\PygmalionStudio\profile\              config / logs / hf-cache / characters
%USERPROFILE%\Documents\PygmalionStudio\profile\output\
```

## 构建

```bat
scripts\build_tauri_release.bat
```

或在 GitHub Actions 手动触发 `tauri-build.yml`（windows-latest，产物
`tauri-nsis-installer`）。脚本流程：

1. `NEXT_STATIC_EXPORT=1 next build` → 复制到 `api/webui/dist`（`go:embed` 源）
2. `go build -tags nomsgpack -H windowsgui -o live2d-api.exe`（内嵌 UI）
   > `-tags nomsgpack` 裁掉 gin 内置的 msgpack 编解码器（`ugorji/go/codec`）。
   > 本项目零 msgpack 使用（Go 与前端都查过），但它会连带拉进 `net/rpc` /
   > `encoding/gob` / `encoding/base32`，且编译期内存占用很大。所有构建入口
   > 都已统一带该标签，`tests/unit/test_go_build_tags.py` 锁住这个契约 ——
   > 若将来真的要用 msgpack，会先在该测试失败，而不是在运行时静默拒绝请求。
3. `cargo build --release`（原生面捕）
4. `python scripts\build_desktop_bundle.py` 装配 `desktop\bundle\`
5. `cargo tauri build --bundles nsis`

安装包产物：`desktop\target\release\bundle\nsis\*.exe`

### 装配脚本做了什么

`scripts/build_desktop_bundle.py` 负责「安装包自带运行时」：

- 下载并 SHA256 校验嵌入式 Python 3.12.10 / YuNet / onnxruntime / face_landmarker
  （锁定表：`scripts/windows/hashes.json`）
- `pip download --only-binary=:all:` 拉 win_amd64 + cp312 轮子，再
  `pip install --no-index --target` 离线装进 `python/Lib/site-packages`
  （清单：`requirements.desktop.txt`；**torch 组刻意不在清单内**，见下方「已知边界」）
- 修 `python312._pth`（放开 `import site`）并写 `sitecustomize.py`
- 拷源码树与原生二进制，生成 `BUILD-INFO.json`，最后用随包解释器做导入冒烟
- 解析口径恒定钉在**随包解释器**（`cp312 / win_amd64`）：轮子标签靠 `--python-version`
  /`--abi`/`--platform`，而环境标记 pip 不按目标解释器求值，所以由
  `flatten_requirements()` 自己按同一口径算完，交给 pip 的是
  `.cache/desktop-bundle/requirements.resolved.txt`（`python_version < "3.14"`
  这类分支才不会在 3.14 的装配机上选成 `pygame-ce`）

> 装配本身已不依赖宿主机：在非 Windows 宿主上也能解析出与 Windows 一致的依赖集合。
> 但**出正式包仍要在 Windows 上跑** —— 第 5 步冒烟要用随包的 win_amd64 解释器真跑，
> 而 `DmlExecutionProvider` 这道 GPU 闸门就是冒烟的一部分；非 Windows 宿主会跳过它。

## 运行要求与首次启动

1. **无需预装 Python**：安装包自带解释器与全部依赖。
2. 端口默认 8080；`-port` / `-host` 可改（桌面壳默认显式绑回环）。
3. 首次启动自动创建 `%APPDATA%` 与文档输出目录；创建失败不阻断启动。

> 安装完成后的完整验收步骤见 [`tests/e2e/checklist.md`](../tests/e2e/checklist.md)
> （含可直接复制的 PowerShell 自检命令、`/api/diagnostics` 判据与失败排查表）。

## 与开发模式的关系

| | 开发模式 | 桌面安装版 |
|---|---|---|
| 前端 | `npm run dev`（:3000，rewrites 代理） | 静态导出内嵌进 Go 二进制（同源） |
| 后端 | `go run ./api`（:8080） | 随包 `live2d-api.exe` |
| Python | 机器上的 `python` + `pip install -r requirements.txt` | 随包嵌入式解释器 + 离线依赖 |

## 面捕的两条路径

- **原生面捕（桌面默认）**：Go 拉起 `face_tracker.exe`，YuNet ONNX +
  `onnxruntime.dll`，逐帧经 WebSocket 推送，可直接驱动桌宠。
- **Python 面捕**：`drivers/face_tracker/mediapipe_tracker.py` 服务 Python 桌宠。
  mediapipe **0.10.30 起官方删除了经典 `mp.solutions`**，因此该模块做了双路适配：
  有 `solutions` 时走经典 `FaceMesh`，否则切 **Tasks `FaceLandmarker`**
  （模型 `{res}\models\face_landmarker.task`）。任一路不可用时按原逻辑优雅降级。

## GPU 加速（v0.10.10 起）

- **自动选卡**：分层的前景模型（ISNet，走 onnxruntime）按
  `CUDAExecutionProvider > DmlExecutionProvider > CPUExecutionProvider` 选 provider；
  入口是 `SemanticLayerer(device="auto")`，生产两处调用点都用默认值，无需用户配置。
- **Windows 随包即带 GPU 运行时**：`requirements.desktop.txt` 在 Windows 上装
  `onnxruntime-directml`（自带 `DmlExecutionProvider`，N/A/I 卡通用，不需要 CUDA 工具链），
  其余平台装 CPU 版 `onnxruntime`。两者**共用 `onnxruntime/` 目录且会互相覆盖**，
  所以钉着 CPU 版的 `rembg` 已移出基础包（改为应用内按需下载，且安装器会在装完
  rembg 之后**强制重装 DirectML 运行时** —— 否则装一次 rembg 就静默失去 GPU）。
- **实测收益（用户等的这一步）**：600×900 立绘的**整条分层** `SemanticLayerer.segment()`
  从 mean **1923 ms**（当前发布包只有 CPU provider）降到 **383 ms**（`device="auto"` 自动选卡），
  约 **4.3×**；同一次 A/B 的 16 层逐层像素**完全一致**（合计 118,298 px，最大差 0）。
  单算子前景推理是 1149 ms → 163 ms（≈7.0×，掩码 IoU 1.0000）；端到端倍数较低是因为
  剩余 ~300 ms 花在 CPU 侧预处理与部位启发式上，不吃 GPU。
- **看哪里**：自检页 `GPU 与推理运行时` 一行、`GET /api/gpu`；首页状态卡的 GPU 行
  也已接上 `/api/gpu`（探测失败时保持「未探测」，不用 `false` 冒充「没有 GPU」）。
  品牌名在前端的唯一出口是 `web/lib/brand.ts`，界面版本由 `next.config.js` 从
  `web/package.json` 构建期注入 —— 不再写死在组件里。
  「有卡但运行时只有 CPU provider」会被明确标为不通过并写出卡型与原因 ——
  这类情况在 v0.10.10 之前是完全静默的。
- **失败与回退**：GPU provider 在列表里 ≠ 建得起会话（无 DX12、驱动异常、GPU 被独占）。
  建会话失败会自动退回 CPU 继续用学出来的掩码，**不会**掉到 HSV 颜色启发式；
  要主动只用 CPU（省电 / 腾显存），调用侧传 `device="cpu"`。
- **不在本版范围**：面捕（Rust 原生 + CPU `onnxruntime.dll`）仍走 CPU；
  LLM/TTS 走云 API；扩散生图仍是可选能力组。

## 已知边界

- 内嵌 UI 是**构建时刻**的快照；改前端后必须重新构建安装包。
- **torch 组不随包分发**（torch / torchvision / transformers / segment-anything /
  huggingface-hub）。三条依据：① `core/capabilities.py` 的设计契约本就写明重能力
  不进包、按需下载，`api/services/capability_manager.go` 已实现一键安装；
  ② 分层只走 `isnet_onnx` 直连随包的 ISNet 权重，torch 在默认链路上完全不参与
  （`_resolve_backend("auto")` 固定解析为 `isnet`，代码里已没有「有 torch 且有权重才选 sam」
  的分支）；③ 这组解压后约 400–500MB，占原 1.4GB 安装包的三分之一。
  能力页现有组只有 `rembg` / `mediapipe` / `asr` / `tts` / `diffusion` ——
  SAM2/GroundingDINO 后端与对应的下载项、`optionalRegistry` 条目都已按产品决定删除。
- Python 依赖走 `numpy 2.x` 线：`mediapipe` 必须 `>=0.10.30,<0.10.32` ——
  更低版本强制 `numpy<2`，与 scipy / scikit-learn / rembg 的 numpy 2 ABI 轮子冲突；
  `0.10.32+` 又会引入 `opencv-contrib-python` 与 `opencv-python-headless` 争抢 `cv2`。
- 安装包当前不签代码证书（SmartScreen 告警属预期）。

## 已废弃的构建路径

- `scripts\build_desktop.bat` / `.sh`：单文件 Go exe（不含 Python 运行时）
- `deploy\installer\desktop.iss` + `scripts\build_portable.py`：Inno + 作者机 CUDA venv

自 ADR-007 起不再维护，保留源码仅作历史参考。

## HF_HOME 决策（已采纳方案 B）

打包后的权重缓存位于 `%APPDATA%\PygmalionStudio\profile\hf-cache`，而 `transformers`
默认读用户目录。决策：Go 侧 `python_bridge` 在 `exec.CommandContext` 时注入：

```
HF_HOME={hf_cache}
HUGGINGFACE_HUB_CACHE={hf_cache}
TRANSFORMERS_CACHE={hf_cache}/hub
```

只影响本程序的 Python 子进程，不污染用户全局环境；开发模式（`HfCache` 为空）不注入。

## 路线图

1. ~~嵌入 Python 运行时~~ —— 已随安装包落地（ADR-007）。
2. **自动更新**：`/api/info` 已提供版本，差一个更新器。
3. **重型能力按需下载**：rembg、ASR、TTS、扩散等按需能力继续走应用内下载器；
   SAM2/重型学习式分层后端已从产品中移除，不再提供对应下载项。
