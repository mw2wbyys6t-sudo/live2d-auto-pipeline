# Pygmalion Studio v0.12.4

这一版将多条研发分支的能力合并到 `main` 并统一到 **`0.12.4`**：默认云端生图切换为内置 **MOSS**（彻底移除 Pollinations）、落地**像素 + 矢量几何融合分层**与自研 **C++17 内核**、把 Windows 桌面交付物收敛为**干净的单文件 Inno Setup 安装包**，并打通**编译期 Authenticode 全签名 + Ed25519 更新清单验签的单文件自动更新链路**。

## 本次更新

### 1. MOSS 默认生图与设置中心密钥保险库（Pollinations 已移除）

- **Pollinations 提供器已从代码中彻底移除**，不再作为默认或兜底云端生图来源。
- 内置默认云端模型为 **MOSS**（模型 `moss-image-sft-1.0`，端点 `https://api.moss.cn/v1/images/generations`）。
- 在原生工作台 **设置中心（Settings）的 MOSS 区域**即可直接管理自己的密钥与参数：
  - API Key 掩码输入、本地加密保险库落盘，留空保存时沿用保险库已有 key；
  - 接口地址既支持填 `https://api.moss.cn` 根地址，也支持填完整 `.../v1/images/generations` 端点；支持自定义模型名；
  - **测试连接默认只做本地配置检查、不扣费**；只有主动勾选“付费真实生图测试（约 4 积分）”才会真实调用生图并消耗积分。
- 本地 ComfyUI / SD WebUI 以及 `core/image_gen/registry.py` 中登记的 Seedream（火山引擎 ARK）、SenseNova、OpenAI 兼容端点继续保留可用。

### 2. 像素 + 矢量融合分层与自研 C++17 内核

- **分层与矢量几何协同**：语义/前景初始部件掩膜 → 自研 **C++17 内核 + Clipper2**（BSL-1.0）做边界清理、多边形简化、偏移/布尔拓扑与遮挡仲裁、Bézier 曲线拟合与自适应布点约束。
- **原画纹理零替换**：导出图层的 RGB 颜色与纹理始终从原始立绘按软 alpha 裁切，不用矢量色块覆盖原画细节；保持与 `studio_segment_52.py` mode 的兼容。
- **自研 C++17 加速内核（`core/cpp_core/`）**：提供网格内部松弛、网格折叠/质量审计等原生 C-ABI 接口，Windows 安装包内置已签名的 `pygmalion_core.dll`（放在安装根目录）。它是**可选加速器**：文件缺失、ABI 不符或设置 `PYGMALION_CPP_CORE=0` 时自动回退 Python/NumPy 实现。
- **诚实说明实验结论边界**：具体实测指标与许可证选型见 `docs/audit/HYBRID_LAYERING_EXPERIMENT.md` 与 `docs/audit/EXECUTION_LOG.md`。**目前尚未使用同素材的 Google banana3 产物做实测对照，因此不宣称达到 banana3 水平。**

### 3. 干净的单文件安装包（Inno Setup，无 `.bin` 分卷）

- 安装包为**唯一一个** `Pygmalion-Studio-<版本>-x64.exe`，启用 `Compression=lzma2/fast` 单文件输出，**不使用 DiskSpanning，也不生成任何 `.bin` 分卷文件**。
- 默认安装到 `%LOCALAPPDATA%\Programs\Pygmalion Studio`（当前用户权限即可）。安装器保持独立 `AppId=PygmalionStudio`、全部 `UsePrevious*=no`，覆盖安装清理旧程序残留但**保留用户 `profile/` 数据目录**，并清理旧预览版 `PygmalionStudioLocalPreview_is1` 注册表项。
- 基础包含嵌入式 Python 3.12、Go 无头计算引擎、Rust 原生工作台（egui 0.33）、C++17 内核、ONNX Runtime 与 ISNet 动漫前景等基础权重；LaMa / SCHP / SAM2 等大模型仍由应用内「设置 → 可选模型」按需下载。

### 4. Authenticode 全链签名与编译期 SignTool（fail-closed）

- **前置 fail-closed 预检**：推送 `vMAJOR.MINOR.PATCH` 正式 tag 触发 `ci.yml` 后，编译开始前先检查：
  - tag 与 Cargo.toml、`.iss` `AppVersion`、`core/version.py`、`api/handlers/handlers.go` 四处版本完全一致；
  - 更新公钥/私钥（`PYGMALION_UPDATE_PUBLIC_KEY` / `PYGMALION_UPDATE_PRIVATE_KEY`）格式合法且**公私钥配对**；
  - Authenticode 签名配置至少一项就绪（`L2D_SIGN_COMMAND` / `L2D_SIGN_PFX_BASE64` / `L2D_SIGN_THUMBPRINT`）。任一缺失立即失败，不产出未签名发布包。
- **原生二进制先签后打包**：`live2d-api.exe`、`face_tracker.exe`、`pygmalion-studio.exe`、`pygmalion_core.dll` 在装入 bundle 前完成 Authenticode 签名并验证 `Status == Valid`。
- **Inno Setup 编译期 SignTool 签名**：通过 `SignTool=studio` 与 `SignedUninstaller=yes` 配合 `scripts/windows/inno_sign.ps1`，在 ISCC 编译时给**安装器本体、Setup 临时自复制文件与卸载器 `unins000.exe`** 一并签名（避免临时自复制体和卸载器未签名触发 SmartScreen / Defender ASR 拦截）。证书与密码只走环境变量，不拼入命令行；任何签名或验签失败都会使 ISCC 编译直接失败。编译后只做严格验签复核，不再二次覆盖签名。

### 5. Ed25519 签名更新清单与单文件客户端自动更新

- **Release 只挂 3 个文件**：
  1. `Pygmalion-Studio-<版本>-x64.exe`（已做 Authenticode 签名）
  2. `SHA256SUMS.txt`（安装包 SHA-256 校验值）
  3. `pygmalion-stable.json`（Ed25519 签名的更新清单信封，记录 product、version 与唯一安装包的 `name/size/sha256`）
- **客户端验签与更新行为**（`native/studio/src/updates.rs`）：
  - 仅当客户端是**安装版**（安装目录存在 `studio-stable.ini`）且编译时内置了有效的 32 字节 `PYGMALION_UPDATE_PUBLIC_KEY` 时启用 stable 通道；
  - 每 24 小时自动检查或手动点击“检查并下载更新”，从 GitHub Releases 拉取 `pygmalion-stable.json` 先做 **Ed25519 验签**；版本只升不降；
  - 清单中**只接受唯一一个精确命名的 `.exe`**，拒绝 `.bin` 分片、多余文件和路径穿越；下载后核对文件大小与 SHA-256，任何不符立即清理临时目录；
  - 下载就绪后提示“正常退出后安装”，退出软件时启动安装器并通过 `/StudioWait=<pid>` 等待旧进程退出后再覆盖，**不清除 `profile/` 用户数据**。

---

## 下载与校验

本 Release 页面应包含且仅包含以下 3 个文件（具体字节数与 SHA-256 以本次 Release 实际生成的 `SHA256SUMS.txt` 为准）：

- `Pygmalion-Studio-0.12.4-x64.exe`
- `SHA256SUMS.txt`
- `pygmalion-stable.json`

在 Windows PowerShell 中核对安装包哈希（与 `SHA256SUMS.txt` 第一列比对）：

```powershell
Get-FileHash .\Pygmalion-Studio-0.12.4-x64.exe -Algorithm SHA256
Get-AuthenticodeSignature .\Pygmalion-Studio-0.12.4-x64.exe | Format-List Status, SignerCertificate
```

> 从早期未签名预览版升级：若旧版目录或配置不兼容，建议先备份个人作品与 `profile/` 中的重要文件，再安装正式签名版。首次在设置中心配置自己的 MOSS API Key 后再使用云端生图。

## 已知限制（如实说明）

- **eframe / egui 版本仍为 0.33**：PR #85（eframe 0.38.1）的分支历史已合并保留，但因破坏性 API 变更，代码依赖仍为 `0.33`；0.38 迁移将另立项适配与验收。
- **未做 banana3 同素材实测对照**：像素+矢量融合分层的量化收益以实验报告实测表为准，尚未与 Google banana3 做同素材基准对比，不宣称达到其水平。
- **分层与绑定仍需人工把关的场景**：缺少学习式前景权重时会如实降级到仅供预览的 `semantic_hsv_fallback`；复杂服装、长后发遮挡、多层领口与极限抬手姿势仍可能出现局部缺口，建议在导出后于 Cubism Editor 中复核精修。
- **硬件/宿主相关项**：摄像头长时间直播标定、多画风批量稳定性、Windows 透明桌宠与本地语音实播效果因设备而异，仍需在目标机器上实测。

## 许可证

- 自有代码：**GNU Affero General Public License v3.0 only（AGPL-3.0-only）**。对外提供修改版网络服务时须履行 **AGPL-3.0 §13** 的源码提供义务。
- 安装包内随附 `LICENSE`（AGPL-3.0 全文）与 `NOTICE`（第三方组件与模型权重署名、来源与许可）。
- 特别说明：
  - **Clipper2** 采用 **BSL-1.0（Boost Software License 1.0）**；
  - 随包 Python 包 `live2d-py` 内附带的 **Live2D Cubism Core 二进制归 Live2D Inc. 所有，属专有许可**（受 Live2D Cubism SDK Release License 约束），`live2d-py` 的 MIT 许可不覆盖 Cubism Core，详见 `NOTICE` 第一节。
