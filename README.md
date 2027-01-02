<p align="center">
  <img src="docs/assets/branding/banner.png" alt="Pygmalion Studio — From Image to Living Character" width="100%">
</p>

<h1 align="center">Pygmalion Studio</h1>
<h3 align="center">一句话生成会动的 Live2D 角色 · 从一张静态立绘到可实时驱动的数字角色</h3>

<p align="center">
  <img src="https://img.shields.io/badge/version-0.12.4-ff5a8a?style=flat-square" alt="version 0.12.4">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-AGPL--3.0--only-42e3d4?style=flat-square" alt="license AGPL-3.0-only"></a>
  <img src="https://img.shields.io/badge/Desktop-Rust%20%2F%20egui%200.33%20Pure--Native-a78bfa?style=flat-square" alt="Rust egui 0.33">
  <img src="https://img.shields.io/badge/Core-Python%203.12%20%2B%20Go%201.26%20%2B%20C%2B%2B17-38bdf8?style=flat-square" alt="Python Go C++17">
  <img src="https://img.shields.io/badge/Platform-Windows%2010%20%2F%2011%20x64-0078D4?style=flat-square" alt="Windows x64">
</p>

> **当前版本：`0.12.4`**（仓库内 Rust 工作台、安装脚本、Python 与 Go 本地接口版本号保持四处一致）。  
> 发版说明见 [`docs/release-notes/current.md`](docs/release-notes/current.md)，逐条变更记录见 [`CHANGELOG.md`](CHANGELOG.md)。

[English summary](#english-summary)

---

## 一、这是什么？（给第一次接触的你）

传统做一个 Live2D 角色，需要美术或建模师在 Photoshop 里手工拆分几十个部件、补画被遮住的区域、导入 Live2D Cubism 逐层布三角网格、绑骨骼与变形器，往往要几天到几周。

**Pygmalion Studio** 把这条链路压缩到一个 **Windows 纯原生桌面工作台**里：

1. **输入一句话（或导入一张立绘）** → 默认调用内置 **MOSS** 云端生图模型生成角色立绘，也可以接本地 ComfyUI / SD WebUI 或其他兼容接口。
2. **自动分层与补全** → 识别头发、五官、服装、四肢等部件，拆分遮挡并做运动感知补全。
3. **像素 + 矢量几何融合治理** → 自研 C++17 内核与 Clipper2 清理边界、简化多边形、做遮挡拓扑仲裁、拟合 Bézier 曲线并约束布点网格。
4. **自动网格与绑定** → 自动生成三角网格、关节枢轴、权重、变形器树与物理摆链。
5. **实时 2.5D 预览与导出** → 在 Rust 原生窗口里预览物理/表情/面捕效果，导出分层 PSD 与 Live2D `.moc3` / `model3.json` / 物理与动作文件（也可打包独立桌宠）。

> **诚实边界**：它不是“一键吊打专业建模师”的魔法。复杂服装、长后发遮挡、极限抬手姿势、领口与手指细节仍需人工复核或在 Cubism Editor 中精修。详细原理可继续阅读 [`docs/algorithms/`](docs/algorithms/) 下的分层、网格与绑定文档。

---

## 二、三分钟上手（普通用户）

1. **下载安装包**  
   打开 [GitHub Releases](https://github.com/mw2wbyys6t-sudo/live2d-auto-pipeline/releases)，下载正式 tag 对应的单文件安装包：
   `Pygmalion-Studio-<版本>-x64.exe`（例如 `Pygmalion-Studio-0.12.4-x64.exe`）。
   - **没有 `.bin` 分卷文件**，不需要解压，双击这一个 `.exe` 就能安装。
   - 正式 tag 构建会通过 CI 强制做 Authenticode 代码签名（安装包本体、运行时卸载器、临时自复制文件全部签名）。
   - 下载页同时提供 `SHA256SUMS.txt` 和 Ed25519 签名的更新清单 `pygmalion-stable.json`，每个 Release 只挂这 3 个文件。
   - 校验下载完整性（Windows PowerShell）：
     ```powershell
     Get-FileHash .\Pygmalion-Studio-0.12.4-x64.exe -Algorithm SHA256
     # 与 SHA256SUMS.txt 中的哈希对比一致即可
     ```

2. **安装**  
   默认安装到 `%LOCALAPPDATA%\Programs\Pygmalion Studio`（当前用户目录，不需要管理员权限）。  
   用户数据（配置、密钥保险库、项目、模型缓存）保存在独立的 `profile` 数据目录；覆盖安装或自动更新只更新程序文件，**不会删除你的 `profile/`**。

3. **配置 MOSS 密钥并开始生成**  
   - 打开设置窗口（两种方式任选）：点首页工具栏的 **`设置`** 按钮（会自动切到 **引擎与密钥** 子标签），或按快捷键 **`Ctrl + ,`**（若子标签不在引擎页，手动点 **`引擎与密钥`**）。
   - 在 **`生图引擎与密钥保险库（本地加密落盘）`** 卡片里找到 **`MOSS API Key（内置默认生图）`** 输入框，粘贴你自己的 MOSS 密钥（默认掩码显示，勾选 **`明文显示密钥`** 可核对；**留空表示沿用保险库里已有的 key**），点 **`保存 MOSS 配置与 Key`** 或 **`保存全部设置`** 后加密落盘到本机保险库。
   - 如有自定义接口地址或模型需求，可在 **`MOSS 接口地址（可选，留空用官方默认）`** 与 **`MOSS 模型（可选，默认 moss-image-sft-1.0）`** 选填（接口填 `https://api.moss.cn` 或完整 `https://api.moss.cn/v1/images/generations` 都可以）。
   - **测试连接默认只做本地配置检查、不发起扣费生图**：点 **`测试 MOSS（免费检查）`** 即可（返回 `charged_credits: 0`）；只有主动勾选 **`付费真实生图测试（约消耗 4 积分）`** 后（按钮变为 **`测试 MOSS（付费出图）`**），才会真实出图并消耗积分。
   - 回到创作页输入一句角色描述（例如“蓝发猫耳少女，白色背景，正面立绘”），依次执行 **生成 → 分层 → 预览 → 导出**。

---

## 三、当前架构与技术栈（真实代码现状）

本项目已完成 **100% 纯原生桌面架构**：**没有本地 Web UI、没有 WebView、没有 Tauri 桌面壳**。仓库内置的合规门禁 `scripts/check_native_redlines.py` 会扫描 Rust 源码与 Go 无头服务，禁止出现本地 Web 页面或 WebView 调用。

| 层 | 技术栈与版本 | 职责 |
|---|---|---|
| **桌面工作台（唯一桌面入口）** | Rust + **egui / eframe 0.33**（`native/studio/`） | 创作与分层、绑定与网格、动画曲线、面捕、设置中心（加密保险库）、桌宠中心、2.5D 实时预览（自研 XPBD 物理）、自动更新验签与拉起安装器 |
| **本地计算与桥接服务** | **Go >= 1.26**（`api/`，`-tags nomsgpack -H windowsgui`） | 本地无头计算与回环 HTTP 桥接服务，由 Rust 宿主自动拉起/监管，校验身份与端口，退出时清理子进程；**不对外提供网页** |
| **分层 / 识别 / 图像生成运行时** | **Python 3.12**（安装包内置嵌入式解释器 `python/`） | ISNet 前景分割、语义/52 槽位分层、遮挡补全、Bézier/网格与 PSD/moc3 导出、MOSS 及各上游图像生成适配 |
| **自研 C++17 几何/网格内核** | C++17 + CMake + Clipper2（`core/cpp_core/`，动态库随安装包根目录分发） | 网格内部松弛、网格质量审计/折叠检测、多边形布尔与偏移拓扑等高性能几何加速；通过 ctypes C-ABI 桥接（`core/cpp_core/bridge.py`）调用。**可选加速：DLL 缺失或 ABI 不符、或设 `PYGMALION_CPP_CORE=0` 时自动回退 Python/NumPy 实现，不会直接崩溃** |

### 关于 eframe 0.38 升级（诚实说明）

Dependabot 的 eframe 0.38.1 升级 PR（#85）已将其分支历史合入 `main`（提交 `a0d3637`），但因 **0.33 → 0.38 存在破坏性 API 变更**，代码依赖已保留为 **eframe / egui `0.33`**（见 `native/studio/Cargo.toml`）。迁移到 eframe 0.38 需要单独做 API 适配与回归验收，**当前并未运行在 0.38 上**。

---

## 四、图像生成上游与 MOSS 默认引擎

`core/image_gen/registry.py` 的 `PROVIDER_SPECS` 是上游枚举的唯一来源，当前包含：

| 上游标识 | 显示名 | 是否需要 Key | 说明 |
|---|---|---|---|
| `comfyui` | ComfyUI（本地） | 否 | 连接本机 ComfyUI 服务 |
| `sd_webui` | SD WebUI（本地） | 否 | 连接本机 Stable Diffusion WebUI |
| `moss` | **MOSS（内置默认云端）** | 是（`MOSS_API_KEY` 或设置中心保险库） | 默认模型 `moss-image-sft-1.0`，接口 `https://api.moss.cn/v1/images/generations` |
| `seedream` | Seedream / 火山引擎 ARK | 是（`ARK_API_KEY`） | 云端备选上游 |
| `sensenova` | SenseNova（商汤日日新） | 是（`SENSENOVA_API_KEY`） | 云端备选上游 |
| `openai` | OpenAI 兼容端点 | 是（`OPENAI_API_KEY`） | 自定义兼容接口与模型名 |
| `local_placeholder` | 本地占位图（离线） | 否 | 仅供离线兜底测试，不进正常自动优先级 |

> **Pollinations 已彻底移除**：代码库中不再存在 Pollinations 提供器，默认云端生图就是 **MOSS**。

### MOSS 使用细节

- **密钥保存**：在原生工作台点首页 **`设置`**（或按 **`Ctrl + ,`**）→ **`引擎与密钥`** 子标签 → **`生图引擎与密钥保险库（本地加密落盘）`** 卡片的 **`MOSS API Key（内置默认生图）`** 填写，密钥用本机加密保险库落盘，不会写进公开配置或日志；留空保存时保持原密钥不变。也可通过环境变量 `MOSS_API_KEY` 配置（另：生成面板独立的 Windows 凭据管理器“记住密钥”链也保留兼容）。
- **接口地址归一**：MOSS 地址栏填根域名（`https://api.moss.cn`）或完整生成端点（`https://api.moss.cn/v1/images/generations`）都会归一到正确端点；模型默认 `moss-image-sft-1.0`。
- **费用保护**：MOSS 按尺寸计积分（例如 1024×1024 以内约 4 积分，更大尺寸约 6 积分，以 `core/image_gen/moss.py` 的 `quote()` 为准）。界面会显示积分估算并要求确认后才真实提交生图；“测试连接”默认只做本地配置校验，不扣费，显式勾选付费真实生图测试才会真实调用。

---

## 五、像素 + 矢量融合分层原理与对照实验结论

### 融合分层流水线

分层不再只靠像素颜色阈值硬切，而是把 **像素分割的语义覆盖** 与 **矢量几何的干净拓扑** 结合起来：

1. **初始部件 Mask**：ISNet 动漫前景 / 源图 Alpha 门控 + 语义分层（`scripts/studio_segment_52.py` 等，保持 mode 兼容）产出各部件的像素级初始掩膜。
2. **C++17 + Clipper2 矢量几何治理**：在自研 C++17 内核与 Clipper2（`core/cpp_core/third_party/clipper2`，BSL-1.0 许可）上执行边界清理、多边形简化、安全偏移与布尔拓扑运算、遮挡关系仲裁，减少锯齿缺口、自交多边形与碎片孤岛。
3. **Bézier 拟合与网格布点约束**：将清理后的轮廓拟合为平滑 Bézier 曲线段，并用曲率与特征约束指导自适应三角网格布点与松弛，保证形变时边缘平滑、不撕裂。
4. **RGB 纹理永远取自原立绘**：所有导出图层的 RGB 颜色与纹理**始终从原始立绘按软 alpha 裁切得到**，绝不用矢量纯色块覆盖原画细节；矢量与多边形结果只负责“轮廓、拓扑与网格几何”。半透明边缘做前景反混色去白边，遮挡空缺区域走 Amodal 补全与膨胀守卫。

### 分层与对照实验结论（实测）

- 实验方法与对照设计、数据集、许可证选型与逐项实测指标见：
  - [`docs/audit/HYBRID_LAYERING_EXPERIMENT.md`](docs/audit/HYBRID_LAYERING_EXPERIMENT.md)
  - [`docs/audit/EXECUTION_LOG.md`](docs/audit/EXECUTION_LOG.md)
### 实测数字（Linux 2 vCPU，Python 3.12.16 + OpenCV 5.1.0 + NumPy 2.6.0，C++ ABI v2 Release）

| 对照项 | `pixel` 像素基线（默认，旧行为不变） | `opencv` 快速多边形近似 | **`clipper` 像素+Clipper2 融合** | 仅研究隔离对照（不进生产） |
|---|---|---|---|---|
| 4 个合成噪声用例 Chamfer 均值（px，越小越好） | 2.804 / 2.222 / 3.454 / 2.441（均值 2.730） | 1.097 / 0.656 / 1.012 / 0.982（均值 0.937） | **0.910 / 0.676 / 1.003 / 0.930（均值 0.880）** | Potrace：1.106 / 0.814 / 1.246 / 1.031；VTracer：1.289 / **9.434**（断发丝） / 1.430 / 1.369 |
| 4 个合成用例 Hausdorff 距离（px） | 50.6 ~ 89.4（离群毛刺/碎岛远点） | 7.0 ~ 10.4 | **7.0 ~ 10.3** | — |
| 图层 RGB 保真（非补全源像素） | RGB 不一致 **0** px、实心内部 RGB MAE **0.0** | RGB 不一致 **0** px | **RGB 不一致 0 px、实心内部 RGB MAE 0.0**（25 组运行全部成立） | 同左（研究对照组同样只裁原图） |
| 最终层间重叠像素 | 0 | 0 | **0** | — |
| 2~3px 极细发丝召回（诚实 tradeoff） | 0.860 | **0.865** | 0.853（IoU(GT) 0.9240 vs OpenCV 0.9293，略低） | Potrace 0.938（但 GPLv2+）；VTracer `filter_speckle=32` **跌至 0.571** |
| 边界精修耗时（合成单部件） | 6.3 ~ 11.5 ms | 4.1 ~ 9.4 ms | 58.6 ~ 104.8 ms（多部件真实 nona 为 468.8 ms） | Potrace 57.1 ~ 133.2 ms |
| 真实立绘 `nona_input.png`（512×768，37 层） | 与输入 mask 一致性 0.9867、周长比 0.9857、源 alpha MAE 2.59、白底合成 MAE 0.0623、端到端 **5.44 s** | 一致性 0.9703、周长比 0.9965 | 一致性 0.9687、周长比 **0.9798**（更平滑）、源 alpha MAE **2.52**、未认领填补 1021 px（VTracer 达 5643 px 且一致性仅 0.6936）；白底合成 MAE **0.0420**、端到端 **6.46 s** | — |

- **真实 PSD 与 Live2D 网格回读（A）**：`clipper` 模式导出 `nona_input.psd`（画布 512×768、4 通道），用 `psd-tools` 回读：37/37 层非空、名称与 `layers.json` 完全一致、32 可见/5 隐藏一致、PSD 层像素与导出 PNG **37/37 逐字节相等**、91,540 个非补全 `copied` 源像素 RGBA 与源图不一致数为 **0**；从分层结果构建 Live2D 三角网格，7 个代表层全部非空（如 `hair_back` 268 顶点/442 三角形）。**未在 Adobe Photoshop 人工打开，也未在本环境用 Cubism Core/Editor 重编译 `.moc3` 宿主联调**（如实标 C/待验证）。
- **默认与兼容**：`studio_segment_52.py` 默认不传 `--boundary-refine` 时保持旧行为（实测与改动前 37 个 PNG 逐像素 0 差异）；推荐显式加 `--boundary-refine clipper --export-psd` 开启融合精修与 PSD 导出，也可选 `opencv` 快速档。C++ 内核或 Clipper2 不可用时可回退 Python/OpenCV 路径。桌面 Go/Rust 设置面板暂未暴露该开关（当前通过 `studio_segment_52.py` CLI 与 `run_segment_52(..., boundary_refine=...)` API 使用）。
- **第三方几何库选型与许可证结论**：
  - **Clipper2 `1.5.4`（BSL-1.0）**：已 vendor 到 `core/cpp_core/third_party/clipper2`（附上游 `LICENSE.txt` 原文并在 `NOTICE` 登记署名与许可全文），纯 C++17、静态链接进 `pygmalion_core.dll`（MSVC `/MT` 静态 CRT），许可宽松、无额外运行时依赖。
  - **Potrace 不进生产**：实测 Python 包 `potracer 0.0.4`（导入名 `potrace`）元数据许可为 **GPL-2.0-or-later（GPLv2+）**（不是此前猜测的 GPLv3），带强 copyleft 义务（项目本体为 AGPL-3.0-only，避免把 GPL-2.0 代码混入核心与安装包引发许可组合与商业授权边界争议），且实测它是纯 Python 移植，速度并不优于 C++ Clipper2；只在 `/tmp` 研究 venv 隔离运行，`--include-research-backends` 显式传入时才惰性 import。生产代码、`requirements.txt` 与安装包 **0 引用**。
  - **VTracer 不进生产**：虽声明 `MIT OR Apache-2.0`，但默认参数对极细发丝有断丝/内缩风险（上表发丝召回 0.571、真实 nona 部件一致性 0.6936），且面向整图描摹、缺少部件级遮挡拓扑契约，仅作研究对照。
  - **CGAL 不引入**：模板与重依赖链过重，其混合许可证与几何核选择增加分发复杂度，用 Clipper2 + 自研 C++17 布尔/拓扑/偏移即可覆盖当前需求。
- **关于 Google banana3**：**本项目尚未使用同一素材的 Google banana3 产物做同基准实测对照，因此不宣称达到或超越 banana3 水平（证据等级 D / 未验证）。** 后续若开展对照实验，会在实验文档中公开素材、提示词、指标与原始产物后再下结论。

---

## 六、安装包、模型与自动更新策略

### 安装包内容与模型策略

- **干净的单文件 Inno Setup 安装包**：`Pygmalion-Studio-<版本>-x64.exe`，无 DiskSpanning、无 `.bin` 分片。
- **基础包内置**：嵌入式 Python 3.12 运行时、Go 无头计算引擎 `live2d-api.exe`、面捕 `face_tracker.exe`、Rust 原生工作台 `pygmalion-studio.exe`、已签名的 C++ 内核 `pygmalion_core.dll`、ONNX Runtime、ISNet 动漫前景权重、人脸关键点/姿态基础权重、随包 `LICENSE` 与 `NOTICE`。
- **按需下载的大模型**：LaMa（局部补画）、SCHP（人像解析）、SAM2 等大模型放在应用内「设置 → 可选模型」按需下载（带许可确认、SHA-256 校验与断点续传），未下载时对应功能按既有降级策略处理或明确提示，不静默造假。
- **数据隔离**：所有 `UsePrevious*` 均设为 `no`；安装器使用独立 `AppId=PygmalionStudio`，覆盖安装清理旧程序残留，但不触碰用户 `profile/` 数据目录；同时提供 `PygmalionStudioLocalPreview_is1` 旧预览注册表项清理。

### 代码签名与自动更新（工程级说明）

#### 1. 发布触发与全链路签名

推送正式版本 tag（格式严格为 `vMAJOR.MINOR.PATCH`，例如 `v0.12.4`，不接受 `-rc1` 预发布或前导零）时，`.github/workflows/ci.yml` 在 `windows-latest` 上自动构建并发布：

1. **前置 fail-closed 门禁**（编译开始前执行）：
   - 校验 tag 与四处版本号完全一致（`native/studio/Cargo.toml`、`desktop/studio-preview.iss` 的 `AppVersion`、`core/version.py`、`api/handlers/handlers.go` 的 `const Version = "v{version}-go"`）。
   - 校验 `PYGMALION_UPDATE_PUBLIC_KEY`（Variable）base64 解码恰好 32 字节，`PYGMALION_UPDATE_PRIVATE_KEY`（Secret）能构造有效 Ed25519 私钥，且**私钥派生公钥与配置公钥完全一致**。
   - 校验 Authenticode 签名配置三选一已就绪（`L2D_SIGN_COMMAND` / `L2D_SIGN_PFX_BASE64` / `L2D_SIGN_THUMBPRINT` 至少一项非空，且若提供 `L2D_SIGN_PFX_BASE64` 必须能 base64 解码）。
   - **缺任何一项立即 `exit 1` 失败退出**，不会等到编译完 20 分钟后或发布阶段才报错，也绝不会静默发布未签名包。
2. **构建与二进制签名**：编译 Go 引擎、Rust `face_tracker`、Rust 工作台（编译期注入 `PYGMALION_UPDATE_PUBLIC_KEY`）与 C++17 `pygmalion_core.dll`（并运行 `test_cpp_core.exe` 原生测试），随后用 `scripts/windows/sign_artifacts.ps1`（`Mode=required`）对 4 个二进制文件签名并逐个用 `Get-AuthenticodeSignature` 校验 `Status == 'Valid'`。C++ DLL **在装进 bundle 之前签名**，装配仅做字节复制，SHA-256 一致性检查不受影响。
3. **Inno Setup 编译期 SignTool 签名（本体 + 自复制体 + 卸载器）**：
   - 只在编译后用 signtool 签一次外层安装包，**不会**给 Setup 启动时释放的临时自复制文件和卸载器 `unins000.exe` 签名，容易被 SmartScreen 或 Defender ASR 规则拦截。
   - 本项目在 `desktop/studio-preview.iss` 中通过条件宏启用官方机制：
     ```iss
     #ifdef StudioSign
     SignTool=studio
     SignedUninstaller=yes
     #endif
     ```
     CI 调用 ISCC 时传入 `/DStudioSign=1` 和 `--signtool=studio=powershell.exe -NoProfile -ExecutionPolicy Bypass -File $q<inno_sign.ps1 绝对路径>$q $f`。
   - ISCC 在编译期把 `$q` 展开为双引号、`$f` 展开为**已经带双引号**的待签文件路径，对每个待签文件（Setup 本体、临时自复制体、卸载器）调用 `scripts/windows/inno_sign.ps1`。
   - `inno_sign.ps1` 强制以 `Mode='required'` 调用同目录 `sign_artifacts.ps1`，**证书、密码、Token 全部从继承的环境变量读取，绝不拼到命令行参数里**（避免在进程列表或 ISCC 日志里泄露 PFX 密码）。卸载器签名由 Inno Setup 自动改用外挂 `unins???.msg` 消息文件机制保证签名有效。任何一次签名或 `Get-AuthenticodeSignature` 验证失败都会返回非零退出码，让 **ISCC 直接编译失败**（fail-closed）。
   - 本地开发者不带证书直接编译 `.iss` 时，只要不传 `/DStudioSign=1`，`SignTool` 块不会生效，不会报“SignTool studio 未定义”。
4. **编译后严格验证（不再二次覆盖签名）**：ISCC 完成后检查 `dist/installer/` 下**有且仅有 1 个 `.exe`** 且名为 `Pygmalion-Studio-<版本>-x64.exe`（无 `.bin`），并用 `Get-AuthenticodeSignature` 复核安装器本体、工作台 exe 与 bundle 内三个原生二进制 `Status` 全为 `Valid`。随后以 artifact `windows-installer` 传给 `release` job。
5. **Ed25519 更新清单与最终 3 文件发布**：`release` job 下载该单文件后运行 `scripts/windows/sign_update.py`：
   - 再次核对 tag 与四处版本一致、目录中除安装包外无其他未知文件且**严禁出现 `.bin` 分片**，计算安装包大小与 SHA-256；
   - 生成 `SHA256SUMS.txt`，并用 `PYGMALION_UPDATE_PRIVATE_KEY` 对紧凑 JSON payload `{"product":"Pygmalion Studio/windows-x64/stable/v1","version":"<版本>","files":[{"name","size","sha256"}]}` 做 Ed25519 签名，写出信封 `pygmalion-stable.json`（`{"payload": "<base64>", "signature": "<base64>"}`）。
   - 经“恰好 3 个文件、恰好 1 个 `.exe`”断言后，由 `softprops/action-gh-release` 上传且**只上传**：
     `Pygmalion-Studio-<版本>-x64.exe`、`SHA256SUMS.txt`、`pygmalion-stable.json`。

#### 2. GitHub Secrets 与 Variables 配置清单

以下名称与 `.github/workflows/ci.yml` 中的 `${{ secrets.* }}` 和 `${{ vars.* }}` **一字不差**（在 GitHub 仓库 **Settings → Secrets and variables → Actions** 页面配置）：

| 名称 | 存放位置 | 是否必填 | 作用说明 |
|---|---|---|---|
| `PYGMALION_UPDATE_PUBLIC_KEY` | **Variables** | tag 发布必填 | Ed25519 公钥的 base64（解码后必须正好 32 字节）。编译期注入 `pygmalion-studio.exe`，用于离线验证更新清单签名。公钥不是机密，放 Variables 便于核对。 |
| `PYGMALION_UPDATE_PRIVATE_KEY` | **Secrets** | tag 发布必填 | Ed25519 私钥原始 32 字节 seed 的 base64。`release` job 用它给 `pygmalion-stable.json` 的 payload 签名；必须与上面的公钥配对（预检会校验配对关系）。**绝不提交到仓库。** |
| `L2D_SIGN_PFX_BASE64` | **Secrets** | 代码签名三选一 | 代码签名证书 PFX 文件的 base64 编码（OV/EV Authenticode 证书）。与 `L2D_SIGN_COMMAND`、`L2D_SIGN_THUMBPRINT` 至少配一项。 |
| `L2D_SIGN_PFX_PASSWORD` | **Secrets** | 使用 PFX 时必填 | PFX 证书密码。仅通过环境变量传给 `sign_artifacts.ps1` / `inno_sign.ps1`，不进入命令行参数。 |
| `L2D_SIGN_THUMBPRINT` | **Secrets** | 代码签名三选一 | 已导入 runner 证书存储（Cert:\CurrentUser\My 或 LocalMachine）的签名证书指纹（SHA-1 Thumbprint），用于替代 PFX 文件方式。 |
| `L2D_SIGN_COMMAND` | **Secrets** | 代码签名三选一 | 自定义签名命令模板，用 `{file}` 代表待签文件路径（脚本会自动替换为带引号的完整路径）。适配 Azure Trusted Signing / Artifact Signing、SSL.com CodeSignTool、DigiCert KeyLocker（smctl）等云服务签名工具。若同时设置，优先级高于 PFX / Thumbprint。 |
| `L2D_SIGN_TIMESTAMP_URL` | **Variables** | 可选 | RFC 3161 时间戳服务器地址（如 `http://timestamp.digicert.com`）。不配置或留空时默认使用 `http://timestamp.digicert.com`。作用：给签名附加可信时间戳，**代码签名证书到期后，此前已签名的安装包和自动更新包仍被 Windows 认可为有效签名**。 |

> **如何生成一对 Ed25519 更新密钥（在本机执行一次即可，切勿把私钥发给任何人）：**
> ```bash
> python3 - <<'EOF'
> import base64
> from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
> key = Ed25519PrivateKey.generate()
> print("PYGMALION_UPDATE_PUBLIC_KEY (填入 Variables):", base64.b64encode(key.public_key().public_bytes_raw()).decode())
> print("PYGMALION_UPDATE_PRIVATE_KEY (填入 Secrets):", base64.b64encode(key.private_bytes_raw()).decode())
> EOF
> ```
> **注意**：更新通道公钥是**编译期写进安装包**的。一旦已发布带该公钥的正式版，后续版本必须沿用同一对密钥签名更新清单，否则旧客户端会验签失败；如需轮换公钥，必须发一个显式全量安装的过渡版本并在发布说明中提示用户手动下载安装。

#### 3. 客户端自动更新链路（单文件 + 验签 + 退出安装）

- **启用条件**：只有同时满足以下条件的客户端才启用 stable 更新通道：
  1. 运行的是**已安装版本**：程序所在目录存在安装器写入的 `studio-stable.ini`（便携/开发直接 `cargo run` 不触发联网检查）；
  2. 编译时通过环境变量注入了合法的 `PYGMALION_UPDATE_PUBLIC_KEY`（base64 解码为 32 字节）。
- **检查时机**：默认每 24 小时自动检查一次，也可在设置/更新控件中手动点击 **“检查并下载更新”**（或勾选/取消“自动下载正式版，退出后安装”关闭自动下载）。也可点击“取消本次更新”放弃已就绪包。
- **下载与验签顺序**（`native/studio/src/updates.rs`）：
  1. 使用系统 `curl.exe`（禁用配置文件、限制只允许 `https` 协议与重定向、限制最大文件尺寸与超时）从 GitHub `releases/latest/download/pygmalion-stable.json` 拉取签名清单到专用临时目录 `candidate-*`。
  2. 用编译期内置公钥做 **Ed25519 验签**，验签不过直接丢弃；再严格反序列化（拒绝多余字段）：`product` 必须为 `Pygmalion Studio/windows-x64/stable/v1`，`version` 必须是规范三段正式版本号（拒绝前导零和预发布号）。
  3. **版本只升不降**：清单版本 `<=` 当前版本时直接判定“当前已是最新正式版”，不下载任何安装文件。
  4. **单文件白名单**：`files` 必须**恰好 1 项**，文件名必须精确等于 `Pygmalion-Studio-<清单版本>-x64.exe`；**拒绝一切 `.bin` 分片、多余文件、`../` 路径穿越或大小写变体文件名**；大小必须在 `1..=2147483647` 字节，SHA-256 必须是 64 位十六进制。
  5. 只向 GitHub Releases 固定路径下载这唯一一个 `.exe`，下载后打开文件句柄并核对**字节大小 + SHA-256**，不一致立即删除整个临时目录。
- **安装时机（不打扰当前操作）**：下载并校验完成后界面提示“已就绪，正常退出后安装”。当你**正常退出软件**时，客户端拉起已验签的安装器，传入：
  `/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /NOCLOSEAPPLICATIONS /StudioWait=<当前进程PID> /DIR=<安装目录> /LOG=<日志路径>`。
  安装器里的 Pascal 脚本通过 `OpenProcess` + `WaitForSingleObject` 等待旧进程真正退出后才覆盖文件；覆盖安装不会删除 `profile/` 用户数据。已安装完成的旧候选临时目录会在下次启动时按已验签清单安全回收。

---

## 七、开发者本地构建与测试

### 环境要求

- **Windows 10/11 x64**（构建 Windows 安装包与 Inno Setup；Linux 可编译 Rust 工作台跑单测、运行 Python/Go 测试与 C++ 内核测试）
- **Rust stable**（`rustup`；`native/studio/Cargo.toml` 使用 `--locked` 构建）
- **Go >= 1.26**（`api/go.mod`）
- **Python 3.12**（仓库支持 3.11 / 3.12 跑测试，随包分发 3.12 嵌入式运行时；需含 `tomllib`，3.11+ 自带）
- **CMake >= 3.16 与 C++17 编译器**（Windows MSVC 或 Linux GCC/Clang；用于 `core/cpp_core`）
- **Inno Setup 6**（仅构建安装包需要；本地开发不传 `/DStudioSign` 可不配代码签名证书）

### 常用构建与测试命令

```bash
# 1. 合规红线检查（禁止本地 Web / WebView / 危险 eval 等）
python3 scripts/check_native_redlines.py

# 2. Python 单测（先编译 C++ 内核以便 cpp_core 测试真实加载 .so）
cmake -S core/cpp_core -B core/cpp_core/build && cmake --build core/cpp_core/build --parallel 2
PYTHONPATH=. python3 -m pytest -q \
  scripts/test_native_delivery.py \
  tests/unit/test_signing_contract.py \
  core/cpp_core/test_cpp_core.py \
  tests/unit/test_studio_moss.py

# 3. Rust 原生工作台测试
cargo test --locked --manifest-path native/studio/Cargo.toml

# 4. Go 无头接口测试
(cd api && go vet ./... && go test ./...)

# 5. 本地开发直接运行 Rust 工作台
cargo run --release --locked --manifest-path native/studio/Cargo.toml

# 6. 本地命令行 52 槽位分层与 PSD 导出示例
python scripts/studio_segment_52.py --image docs/assets/demos/nona_input.png --output out/nona_seg
./native/studio/target/release/pygmalion-studio --psd out/nona_seg/layers.json out/nona_psd

# 7. 本地构建 Windows 安装包（无证书本地包；不带 /DStudioSign 即不启用 SignTool）
cmake -S core/cpp_core -B core/cpp_core/build -A x64
cmake --build core/cpp_core/build --config Release
# 先按 scripts/build_desktop_bundle.py --help 准备运行时 bundle，再编译 .iss：
# ISCC.exe /DStudioBundle=... /DStudioShell=... desktop/studio-preview.iss
```

### 安全与仓库纪律（重要）

- **绝不提交敏感文件**：真实 MOSS/OpenAI/ARK API Key、代码签名 PFX、PFX 密码、Ed25519 私钥一律只放本机保险库或 GitHub Secrets，不要写进代码、`.env`（注意忽略规则）、测试或截图。仓库中的签名与更新测试全部使用临时生成的密钥。
- **绝不提交编译二进制到 git**：`*.exe`、`*.dll`、`*.so` 与构建目录已被 `.gitignore` 忽略；发布产物只通过 GitHub Actions 的 Release 页分发。
- **私有训练数据、标注、实验产物与本地报告**：遵循现有 `.gitignore` 忽略配置；对外公开或上传 GitHub 前必须确认不含隐私、版权受限素材或密钥。
- 仓库历史、并行研发约定与证据分级（A/B/C/D）见 `AGENTS.md` 与 `docs/audit/`。

---

## 八、真实宿主兼容性与已知限制

| 产物格式 | 支持情况 | 真实说明 |
|---|---|---|
| **RLE 分层 `.psd` + `layers.json`** | 自动生成 | 原生 Rust 编码与 Python 均支持；可导入 Live2D Cubism Editor 做画师精修 |
| **自研 `.moc3` + `.model3.json` + `physics3` + `Exp3` + `motion3` + `.vtube.json`** | 自动编译 | 历史版本已在 Cubism Editor 5.3 与 Steam VTube Studio 实机导入验证；不伪造 `.cmo3` 专有工程格式 |
| **独立桌宠包（`pet.json`）与 LayerIR** | 自动打包 | 纯原生 2.5D 运行时驱动；Windows 透明穿透与本地语音实播效果因设备而异 |

<details>
<summary>查看历史导出模型在 Live2D Cubism 5.3 与 VTube Studio 中的实机导入截图</summary>
<br>

| Live2D Cubism 5.3 | VTube Studio |
|---|---|
| ![Live2D Cubism 5.3](docs/assets/screenshots/cubism-5.3.png) | ![VTube Studio](docs/assets/screenshots/vtube-studio.png) |

</details>

<p align="center">
  <img src="docs/assets/screenshots/workbench.png" alt="Pygmalion Studio 纯原生 Rust 工作台实机截图" width="100%">
</p>

**当前已知限制（如实说明）**：
- 缺少学习式前景权重或特定分割模型未就绪时，部分分层路径会如实降级为 `semantic_hsv_fallback`（仅供预览，不标为 `rig_ready`）或提示下载模型。
- 复杂服装、长后发、多层领口、极限抬手角度仍可能出现局部缺口或粘连，需要人工复核。
- 摄像头标定、真实摄像头长时间直播、多画风批量稳定性仍需更多真机样本回归；单角色历史 Cubism/VTube 导入验证不代表所有画风都已验收。
- 像素笔刷逐笔撤销等细粒度编辑能力尚未接入；LLM 对话与部分语音克隆能力需用户自备对应 API Key 或模型文件。

---

## 九、许可证与第三方组件

- **本软件自有代码许可证：`AGPL-3.0-only`**（见 [`LICENSE`](LICENSE) 与 `native/studio/Cargo.toml` 的 SPDX 标识）。  
  **§13 网络服务条款提示**：如果你修改本软件并通过网络向用户提供交互服务，必须向这些网络用户完整提供你修改后版本的对应源代码。  
  （仓库 [`docs/license-policy.md`](docs/license-policy.md) 与 ADR-001 另记录了项目早期的商业授权双轨政策背景；第三方依赖许可以各组件原始条款为准。）
- **第三方组件署名与许可全文**：
  - 随安装包分发的 [`NOTICE`](NOTICE) 与 [`docs/audit/THIRD_PARTY_LICENSES.md`](docs/audit/THIRD_PARTY_LICENSES.md)，以及嵌入式 Python 各包的 `*.dist-info/licenses/`。
  - **Clipper2**（`core/cpp_core/third_party/clipper2/`，Angus Johnson）：采用 **Boost Software License 1.0（BSL-1.0）**，宽松开源许可，与本项目兼容，其 `LICENSE.txt` 随源码保留并在 `NOTICE` 中署名。
  - **Live2D Cubism Core（专有许可，特别注意）**：随包 Python 运行时中的 `live2d-py` 包内带有 Live2D Cubism Core 二进制（如 `live2d/v3/` 下的核心库）。`live2d-py` 包装层是 MIT 许可，**但 Cubism Core 本身归 Live2D Inc. 所有，受 Live2D Cubism SDK Release License 与 Live2D Software License Agreement 约束**，不是开源软件。个人与小规模事业者通常可免费发布，扩大规模或特定商业用途需另行向 Live2D 取得授权（官方条款：https://www.live2d.com/en/sdk/license/ ）。本仓库 `native/studio` 自身不分发专有二进制，相关合规门禁会拦截专有内核误入原生目录。
  - 第三方模型权重（ISNet anime-seg Apache-2.0、MediaPipe Pose Apache-2.0、SCHP MIT、LaMa Apache-2.0、SAM 2.1 Apache-2.0、Anime-Face-Segmentation MIT 等）的许可与来源链接详见 `NOTICE`；模型生成图片的权利归素材本身权利人与使用者约定，使用前请自行确认素材授权。

---

## English summary

**Pygmalion Studio** (v0.12.4) is a pure-native Windows desktop workbench for turning a single illustration or text prompt into a rigged, live-drivable Live2D character — no local Web UI, WebView, or Tauri shell.

- **Stack**: Rust + egui/eframe **0.33** native workbench (the 0.38 upgrade PR history is merged, but code remains on 0.33 due to breaking API changes; migration is a separate task), headless **Go >= 1.26** loopback compute/HTTP bridge, embedded **Python 3.12** segmentation/generation runtime, and an optional self-built **C++17 + Clipper2** geometry/mesh kernel (falls back to Python/NumPy when absent).
- **Image generation**: Built-in default cloud provider is **MOSS** (`moss-image-sft-1.0`); **Pollinations has been completely removed**. Configure your MOSS API key in **Settings Center → MOSS** (masked, stored in an encrypted local vault, leave blank to keep existing; custom endpoint/model supported; connection test is local-only and free unless you explicitly opt into a paid real-image test). Local ComfyUI / SD WebUI and other providers in `core/image_gen/registry.py` are also supported.
- **Layering**: Semantic masks are refined with C++17/Clipper2 boundary cleanup, boolean/offset topology, occlusion arbitration and Bézier fitting, while **RGB texture is always cropped from the original illustration with soft alpha** (never replaced by flat vector colors). **No head-to-head benchmark against Google banana3 on identical assets has been run**, so no parity with banana3 is claimed. See `docs/audit/HYBRID_LAYERING_EXPERIMENT.md`.
- **Release & updates**: Tag pushes (`vX.Y.Z`) trigger `.github/workflows/ci.yml` on `windows-latest` with fail-closed preflight checks (tag/version match across four files, Ed25519 keypair match, Authenticode signer configured). Inno Setup's `SignTool` + `SignedUninstaller=yes` signs the setup executable, temporary self-copy and uninstaller at compile time via `scripts/windows/inno_sign.ps1` (secrets passed via environment variables only). Each GitHub Release publishes **only 3 files**: `Pygmalion-Studio-<version>-x64.exe`, `SHA256SUMS.txt`, and Ed25519-signed `pygmalion-stable.json`. Installed clients with an embedded public key verify the signature, accept **only one exact-name `.exe`** (`.bin` slices rejected), verify size and SHA-256, and run the installer on normal app exit (`/StudioWait=<pid>`), preserving `profile/` data.
- **License**: `AGPL-3.0-only` (including §13 network-use source obligations). Third-party notices in `NOTICE` and `docs/audit/THIRD_PARTY_LICENSES.md` (Clipper2 BSL-1.0; Live2D Cubism Core binaries bundled via `live2d-py` remain proprietary to Live2D Inc. under the Live2D SDK licenses).
