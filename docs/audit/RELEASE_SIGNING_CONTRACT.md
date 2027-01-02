# 发布代码签名与自动更新验签契约（0.12.4）

> 读者：维护者、发布负责人、合并审计代理。  
> 适用范围：Windows 原生单文件安装包构建、Authenticode 代码签名、GitHub Release 附件、Ed25519 更新清单与 `native/studio` 客户端自动更新。  
> 证据分级遵循 `AGENTS.md`：A = 已实现且在对应范围真实验证；B = 已实现待完整验证；C = 部分实现或存在已知缺口；D = 尚未实现。静态阅读、单测、交叉类型检查与 Windows 实机/真实证书结果分开记录。

## 0. 证据状态总览（2027-01-02）

| 范围 | 等级 | 已有证据 | 尚未覆盖的验证 |
|---|---|---|---|
| `scripts/windows/sign_update.py` 单文件收集与 Ed25519 签名清单 | **A**（Linux/Python 范围） | 真实生成临时 Ed25519 密钥对执行 `sign()` / `collect()`，`cryptography` 验签通过；`local_publisher.py` 入口兼容测试通过；pytest 13 项通过 | 未在 Windows runner 实跑 CLI（脚本逻辑无平台分支，跨平台一致） |
| `native/studio/src/updates.rs` 单文件验签、拒绝 `.bin`/多文件/路径穿越、大小与 SHA-256 校验、临时目录回收 | **A**（Linux 单测 + MSVC 交叉类型检查含 `--tests`） | Linux `cargo test --locked --offline` 254 passed / 0 failed / 8 ignored（其中 `updates::tests` 3 passed / 1 ignored；较基线 251 多的 3 项为并行代理 A 在 `settings_center.rs` 新增的测试）；整 crate Windows `x86_64-pc-windows-msvc` `cargo check --locked --offline` exit 0；另用 `/tmp` 隔离 harness 对 `updates.rs` 单独跑 MSVC `cargo check --tests`（含 `#[cfg(test)]` Windows 分支）exit 0 | Windows 实机 `curl.exe` 下载与 `/StudioWait` 覆盖安装端到端未跑（属下条宿主验收） |
| `desktop/studio-preview.iss` 条件 `SignTool=studio` + `SignedUninstaller=yes` 与既有安装契约 | **B**（静态契约已验证，ISCC 实编待验） | 单元测试断言条件块、无 DiskSpanning、保留 `profile/`、桌面图标与 `IsolatedCheck` 契约 | 本 Linux 沙箱无 ISCC；未实跑 Inno Setup 编译与 `unins000.exe` 签名 |
| `scripts/windows/inno_sign.ps1`、`sign_artifacts.ps1`（含 `L2D_SIGN_TIMESTAMP_URL` 兜底） | **B**（脚本逻辑静态审查与括号/引号配对校验通过） | 静态测试断言 `Mode='required'`、环境变量传递、失败 `exit 1`；括号/引号配对检查通过；`$q`/`$f` 展开模拟得到正确 7 段 argv | 本机无 `pwsh`，未在 PowerShell 5.1/7 进程内实跑；真实证书签名与时间戳服务交互待 Windows runner |
| `.github/workflows/ci.yml` 预检内嵌 Python 逻辑与 YAML 结构 | **A**（预检 Python 逻辑实测）/ **B**（整条 GitHub Actions 流水线） | 从 `yaml.safe_load` 解析后的 `run` 中提取内嵌 Python 实跑：空环境 exit 1、密钥配对+签名配置+正确 tag exit 0、公私钥不匹配 exit 1、`v0.12.4-rc1` exit 1；YAML 合法、here-string 闭合行合规 | 未在 GitHub 托管 runner 上触发真实 `windows-latest` 构建或推送 tag（严格禁止打 tag / push） |
| Release 产物清单（3 文件）与客户端自动更新端到端 | **B**（发布端收集逻辑 A；端到端待 Windows 实机） | 模拟 3 文件输出与目录白名单测试通过；`release` job 3 文件断言与上传列表保持不变 | 真实 GitHub Release 上传与已安装客户端在线拉取更新未执行 |

**明确未做事项**：未执行任何 `git add/commit/tag/push`；未创建任何 tag；未触发任何远程 workflow；仓库内未写入任何真实 PFX、密码、token 或真实 Ed25519 私钥（所有测试密钥均在内存或临时目录临时生成，测试结束自动清理）。

---

## 1. 版本与产物命名契约

### 1.1 四处版本一致性

`sign_update.version_from_tag(tag)` 强制 `tag` 匹配正则 `^v(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)$`，并校验 `version = tag[1:]` 同时满足：

1. `native/studio/Cargo.toml` 的 `package.version == version`（TOML 解析）
2. `desktop/studio-preview.iss` 中存在整行 `AppVersion={version}`
3. `core/version.py` 中存在整行 `__version__ = "{version}"`
4. `api/handlers/handlers.go` 中存在整行 `const Version = "v{version}-go"`

当前四处版本均为 `0.12.4`（本次未 bump）。预发布（`-rc1`）、前导零（`v000.1.2`）或与源码不符的 tag（`v99.9.9`）一律拒绝。

### 1.2 单文件安装包命名与大小

- 前缀：`prefix = "Pygmalion-Studio-{version}-x64"`
- 唯一允许的载荷文件：`{prefix}.exe`
- 单文件大小上限：`MAX_FILE = 2_147_483_647`（2 GiB - 1 字节），下限 `1` 字节；必须是非符号链接的普通文件。
- SHA-256：64 位小写十六进制字符串（`updates.rs` 校验 `len == 64 && all(is_ascii_hexdigit)`，大小写不敏感比较摘要值；发布端统一输出小写）。

---

## 2. 发布端文件契约（`sign_update.py`）

### 2.1 `collect(directory, version)` 目录准入规则

在 `directory` 必须是已存在目录的前提下，列出 `directory.iterdir()` 全部条目：

1. **拒绝任何 `.bin` 分片**：任意条目 `p.suffix.lower() == ".bin"`（含 `.BIN`）→ 立即 `ValueError`。
2. **目录白名单**：除 `{prefix}.exe`、`SHA256SUMS.txt`、`pygmalion-stable.json` 外，不允许任何其他文件/目录（容忍重复执行 `sign()` 覆盖重签，拒绝混入杂项或多余安装包）→ 违反 `ValueError`。
3. **恰好一个精确命名 `.exe`**：`.exe` 后缀条目数量必须为 1，且文件名精确等于 `{prefix}.exe`（大小写不匹配如 `.EXE` 也被拒绝）→ 否则 `ValueError`。
4. 校验文件非软链、为普通文件、大小在 `1..=2_147_483_647` 内，流式计算 SHA-256，返回单元素列表：
   `[{"name": "{prefix}.exe", "size": <int>, "sha256": "<64 hex>"}]`。

### 2.2 密钥与签名格式（`sign()` 保持不变）

- 输入 `seed`（私钥）与 `public`（公钥）均为 base64 字符串（`.strip()` 后 `b64decode(..., validate=True)`）。
- `Ed25519PrivateKey.from_private_bytes(seed_bytes)` 派生的公钥原始 32 字节必须与 `public` 解码字节完全一致，否则 `ValueError("Wrong release signing key")`。
- `files` 由 `collect` 生成后构造 payload：

  ```json
  {"product":"Pygmalion Studio/windows-x64/stable/v1","version":"<version>","files":[{"name":"...","size":123,"sha256":"..."}]}
  ```

  序列化方式：`json.dumps(..., separators=(",", ":"), sort_keys=True).encode("ascii")`（紧凑、键排序、纯 ASCII）。
- 私钥对 payload 原始字节做 Ed25519 签名，并立即用公钥 `verify()` 自验一次。
- 写出文件（UTF-8/ASCII）：
  - `SHA256SUMS.txt`：`<sha256>  <filename>\n`（两个空格分隔，恰好一行）。
  - `pygmalion-stable.json`：`{"payload": "<base64(payload_bytes)>", "signature": "<base64(sig64bytes)>"}`（外层仅 `payload`、`signature` 两键）。

---

## 3. 客户端自动更新契约（`native/studio/src/updates.rs`）

### 3.1 通道启用条件

同时满足才启用 stable 更新（`state()`）：

1. `installed_dir()` 非空：当前进程 `current_exe()` 所在目录下存在 `studio-stable.ini` 文件（由 `.iss` `[INI]` 写入，仅非 `IsolatedCheck` 模式），且仅 Windows 启用（`cfg!(windows)`）。
2. 编译期 `option_env!("PYGMALION_UPDATE_PUBLIC_KEY")` 存在，trim 后 base64 解码为**恰好 32 字节**。
3. 更新根目录 `<settings_dir>/stable-updates` 为绝对路径。

`auto`（每 24 小时自动下载）还取决于用户是否关闭（`<root>/disabled` 文件存在即关闭自动下载，但手动点“检查并下载更新”按钮仍可用——按钮仅要求 `c.key.is_some()`）。

### 3.2 清单验证（`signed_release`）

- 信封文件最大 `LIMIT = 128 * 1024` 字节。
- `Envelope`：`#[serde(deny_unknown_fields)]`，字段 `payload: String`、`signature: String`（base64）。
- 先用内置公钥对解码后的 `payload` 做 Ed25519 验签（`ring` 的 `signature::ED25519`），**先验签再解析内容**。
- `Release`：`#[serde(deny_unknown_fields)]`，字段仅 `product`、`version`、`files`；`Asset` 字段仅 `name`、`size`（u64）、`sha256`。
- 校验规则：
  - `data.product == "Pygmalion Studio/windows-x64/stable/v1"` 且 `data.files.len() == 1` → 否则 `"不支持的发布类型或安装文件数量有误"`。
  - `data.version` 为规范三段版本号（拒绝前导零、后缀预发布、非数字）。
  - `asset.name == format!("Pygmalion-Studio-{}-x64.exe", data.version)`。
  - `asset.size` 在 `1..=2_147_483_647`。
  - `asset.sha256` 长度为 64 且全为 ASCII hex。
  - 失败返回 `"安装文件名或校验信息有误"`。

### 3.3 下载、校验、拉起安装

- 拉取清单 URL：`https://github.com/mw2wbyys6t-sudo/live2d-auto-pipeline/releases/latest/download/pygmalion-stable.json`。
- 使用系统 `System32\curl.exe`，参数含 `-q --fail --silent --location --proto =https --proto-redir =https --max-redirs 5 --retry 1 --connect-timeout 15 --speed-limit 512 --speed-time 60 --max-filesize <limit>`；隐藏控制台窗口（`0x08000000`），循环检测取消标志与文件超限。
- 在 `<settings_dir>/stable-updates/candidate-*`（`tempfile` 管理，出错 Drop 自动清理整个目录）下暂存。
- `version(&data.version)? <= version(VERSION)?` 时返回 `Ok(None)`，**不下载任何安装文件**。
- 仅请求 `https://github.com/mw2wbyys6t-sudo/live2d-auto-pipeline/releases/download/v{version}/{prefix}.exe` 一次（测试闭包对任何其他 URL 直接 `panic!` 验证绝不请求 `.bin`）。
- `verify()` 以只读方式打开文件（Windows 上 `share_mode(1)` 仅 `FILE_SHARE_READ`），核对字节数与 SHA-256，不符即返回错误并触发临时目录清理；通过后持有 1 个文件句柄（`_handles.len() == 1`）直到交接完成，防止文件被替换。
- 下载完成后提示“`<version>` 已就绪，正常退出后安装”；`install_pending()` 在正常退出流程拉起安装器：
  - 参数：`/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /NOCLOSEAPPLICATIONS /StudioWait=<pid> /DIR=<install_dir> /LOG=<root>/last-install.log`
  - `.iss` 的 `InitializeSetup` 用 `OpenProcess($00100000, False, Pid)` + `WaitForSingleObject(..., 90000)` 最多等待旧进程 90 秒退出后再继续。
- `retire_installed` 下次启动回收旧 `candidate-*` 目录时也先验签其中的 `pygmalion-stable.json`，且只清理清单声明的文件，不盲删目录内任意内容。

---

## 4. Inno Setup 编译期签名调用链与原理

### 4.1 为什么需要编译期 SignTool

若只在 ISCC 编译完成后用 signtool 给外层 `.exe` 签一次名：

- Setup 启动时释放到临时目录的**临时自复制 Setup 文件**未被签名（外层签名只覆盖外层文件 PE 结构，内嵌运行时释放副本未被单独签）；
- 卸载器 **`unins000.exe`** 是安装时才生成的独立 PE 文件，外层签名无法覆盖它。

这两者在 Windows SmartScreen 或启用 Defender ASR（阻止未签名可执行文件运行等规则）时会被拦截。

### 4.2 官方机制如何组合

1. `desktop/studio-preview.iss` `[Setup]` 条件块（不传 `/DStudioSign` 时完全不生效，本地无证书构建不受影响）：
   ```iss
   #ifdef StudioSign
   SignTool=studio
   SignedUninstaller=yes
   #endif
   ```
   - `SignTool=studio` 引用名为 `studio` 的 SignTool；ISCC 会在编译流程中用它签名 Setup 本体与临时自复制文件。
   - `SignedUninstaller=yes` 要求签名卸载器；Inno Setup 自动让卸载器使用外挂 `unins???.msg` 消息文件，避免卸载器自身体内嵌签名后解压结构失效。
2. CI 调用 ISCC（`shell: pwsh`，PowerShell 7）：
   - `$helper = (Resolve-Path "scripts/windows/inno_sign.ps1").Path`
   - `$tool = 'studio=powershell.exe -NoProfile -ExecutionPolicy Bypass -File $q' + $helper + '$q $f'`
   - `& $iscc @("/DStudioBundle=$bundle", "/DStudioShell=$shell", "/DStudioSign=1", "--signtool=$tool", "desktop/studio-preview.iss")`
3. ISCC 展开序列规则（官方约定）：
   - `$q` → 一个双引号字符 `"`；
   - `$f` → **已经带双引号**的待签文件完整路径（因此模板中写 ` $f` 即可，**绝不能写成 `"$f"` 或 `$q$f$q`**，否则会出现双重引号）；
   - `$$` → 字面 `$`。
   展开后实际执行的命令行形如（已用 Python 模拟展开与 argv 切分验证）：
   ```text
   powershell.exe -NoProfile -ExecutionPolicy Bypass -File "C:\...\inno_sign.ps1" "C:\...\unins000.exe"
   ```
   即使路径含空格，argv 也稳定切分为 7 项：`['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', helper_path, target_path]`。
4. `inno_sign.ps1` 执行链：
   - 参数 `[string]$FilePath`（Position 0 必填）；`Test-Path -LiteralPath $FilePath -PathType Leaf` 不存在则 `exit 1`。
   - 固定 `Mode = 'required'`，从继承环境变量读取 `L2D_SIGN_COMMAND`、`L2D_SIGN_PFX_BASE64`、`L2D_SIGN_PFX_PASSWORD`、`L2D_SIGN_THUMBPRINT`、`L2D_SIGN_TIMESTAMP_URL`，组装 splat `@params` 后调用同目录 `sign_artifacts.ps1`。
   - **敏感值不进入命令行**：ISCC 子进程命令行只有脚本路径与待签文件路径；PFX 密码、PFX base64 或云签名 Token 若包含在 `L2D_SIGN_COMMAND` 里也只经环境变量传入，不暴露在 ISCC 日志或 `powershell.exe` 进程命令行中（注：若用户自定义 `L2D_SIGN_COMMAND` 内部自己拼参数到其调用子进程，则取决于该云工具 CLI 的调用方式，本层不额外落盘明文）。
   - `sign_artifacts.ps1` 在 `Mode=required` 下：无匹配文件 / 无签名器 / 找不到 `signtool.exe` / 签名退出码非零 / 无 `SignerCertificate` / `Get-AuthenticodeSignature` 的 `Status` 非 `'Valid'`，均返回 `exit 1`。临时 PFX 使用 GUID 文件名（支持并发不冲突），用完删除；找不到 `signtool.exe` 的提前退出分支也补充了临时 PFX 清理。
   - `inno_sign.ps1` 检测 `$LASTEXITCODE -ne 0` 或捕获异常 → `exit 1`；否则 `exit 0`。ISCC 检测签名命令非零退出会立即中止编译（fail-closed）。
5. 编译后 CI `Verify signed installer and packaged binaries (fail-closed)` 步骤（**不再重复签名覆盖**，避免破坏卸载器/内嵌布局）：
   - 从 `native/studio/Cargo.toml` 读版本，断言 `dist/installer` 下恰好 1 个文件、无 `.bin`、文件名为 `Pygmalion-Studio-<version>-x64.exe`。
   - 用 `Get-AuthenticodeSignature` 断言以下 5 个文件 `SignerCertificate` 非空且 `Status -eq 'Valid'`（否则 `throw` 使 pwsh 退出非零）：
     安装器 `.exe`、工作台 `pygmalion-studio.exe`、`desktop/bundle/live2d-api.exe`、`desktop/bundle/face_tracker.exe`、`desktop/bundle/pygmalion_core.dll`。

---

## 5. CI（`.github/workflows/ci.yml`）改动与 fail-closed 门禁

### 5.1 `python-checks` job（ubuntu-latest，Python 3.11 / 3.12）

- `Install system dependencies` 增加 `cmake build-essential`。
- 新增 `Build C++17 core engine` 步骤：
  `cmake -S core/cpp_core -B core/cpp_core/build` → `cmake --build core/cpp_core/build --parallel 2` → `./core/cpp_core/build/test_cpp_core`。
  产出 `core/cpp_core/build/libpygmalion_core.so`，使 `core/cpp_core/test_cpp_core.py` 的 `cpp_core.available()` 断言在 CI 中真实加载原生库而非跳过/回退。
- `Run non-GPU Python unit tests` 的 `pytest -q` 列表新增：
  `core/cpp_core/test_cpp_core.py`、`tests/unit/test_studio_moss.py`、`tests/unit/test_signing_contract.py`（保留原有全部条目，含 `scripts/test_native_delivery.py`）。未添加尚不确定存在的融合测试路径，避免 CI 因文件不存在直接报错。

### 5.2 `windows-installer` job（windows-latest，仅 `refs/tags/v*` 触发）

步骤顺序（关键部分）：

1. Checkout → Go 1.26 → Rust stable → Python 3.12
2. `Pure-Native Zero-Web Compliance Gate`
3. **`Preflight signing keys and release version (fail-closed)`**（在 Go/Rust/Bundle 等长耗时任务之前）：
   - 安装 `cryptography>=44,<52`（`python -m pip install` 失败即退出非零）；
   - 运行纯标准库 + `cryptography` 的预检脚本（纯 ASCII 输出，打印 `::error::...` 后用 `sys.exit(1)` 失败）：
     - `PYGMALION_UPDATE_PUBLIC_KEY`（Variable）非空、`base64.b64decode(validate=True)` 成功且解码长度 == 32；
     - `PYGMALION_UPDATE_PRIVATE_KEY`（Secret）非空、可构造 `Ed25519PrivateKey`、其派生公钥 == 上述公钥；
     - `L2D_SIGN_COMMAND`（Secret）、`L2D_SIGN_PFX_BASE64`（Secret）、`L2D_SIGN_THUMBPRINT`（Secret）至少一个非空白；若 `L2D_SIGN_PFX_BASE64` 非空则必须 base64 解码成功且解码非空字节；
     - `version_from_tag(os.environ["GITHUB_REF_NAME"])` 通过（tag 与四处版本一致）。
4. Build Go `live2d-api.exe` → Build Rust `face_tracker` → Build Rust `pygmalion-studio`（带 `PYGMALION_UPDATE_PUBLIC_KEY` env 编译期注入）
5. `Build C++17 core engine (MSVC x64)`（`shell: pwsh`）：
   `cmake -S core/cpp_core -B core/cpp_core/build -A x64`、`cmake --build core/cpp_core/build --config Release --parallel 2`、执行 `test_cpp_core.exe`（检查 `$LASTEXITCODE`），并断言 `pygmalion_core.dll` 存在。
6. `Sign native binaries (required for release)`：`Path` 包含上述 3 个 exe + `core/cpp_core/build/Release/pygmalion_core.dll`，`Mode=required`；env 注入全部 `L2D_SIGN_*`（时间戳 URL 来自 `vars.L2D_SIGN_TIMESTAMP_URL`）。
7. `Assemble desktop runtime bundle`：`build_desktop_bundle.py` 命令显式追加 `--cpp-core-dll core/cpp_core/build/Release/pygmalion_core.dll`（其余参数不变），之后保留 FF-15 license bundle check。
8. `Install Inno Setup`（choco）→ `Build native studio installer (Inno Setup, signed at compile time)`（带 `L2D_SIGN_*` env、`/DStudioSign=1` 与 `--signtool=$tool`）。
9. `Verify signed installer and packaged binaries (fail-closed)`（见 §4.2 第 5 点，替代旧的二次签名步骤）。
10. `Upload native studio installer`：`actions/upload-artifact` `name: windows-installer`（原误导性名称 `nsis-installer` 已在上传和下载两处同步改掉），`path: dist/installer/*`，`if-no-files-found: error`。

### 5.3 `release` job 保持不变的核心约束

- `needs: [python-checks, go-build, native-studio-checks, windows-installer]`，`if: startsWith(github.ref, 'refs/tags/v')`，`permissions: contents: write`。
- 下载 artifact `windows-installer` 到 `dist/installer`（与上传名字一致）。
- 运行 `python scripts/windows/sign_update.py --tag "$GITHUB_REF_NAME" --dir dist/installer`（env 为 `vars.PYGMALION_UPDATE_PUBLIC_KEY` 与 `secrets.PYGMALION_UPDATE_PRIVATE_KEY`）。
- 保留“恰好 3 个文件、恰好 1 个 `.exe`、含 `pygmalion-stable.json` 和 `SHA256SUMS.txt`”的断言。
- 使用 `softprops/action-gh-release@4b16ca36ffa01f3b44351ceb81325d21f48602d5 # v3.1.1`，`body_path: docs/release-notes/current.md`，`fail_on_unmatched_files: true`，只上传 `dist/installer/*.exe`、`dist/installer/SHA256SUMS.txt`、`dist/installer/pygmalion-stable.json`。
- `tauri-build.yml` 未改动：它只监听 `main` 分支与 `workflow_dispatch`（注释明确 tag 发布由 `ci.yml` 独占），不会与 tag 发布抢上传附件。

---

## 6. GitHub Secrets 与 Variables 精确对照表

在 GitHub 仓库 **Settings → Secrets and variables → Actions** 配置。下表名称与 `.github/workflows/ci.yml` 中实际引用的 `${{ secrets.* }}`、`${{ vars.* }}` 集合**完全一致**（已由脚本自动提取集合比对）：

### Secrets（`secrets.<名称>`，共 5 个）

| 名称 | 是否必填 | 含义与格式 | 使用位置 |
|---|---|---|---|
| `PYGMALION_UPDATE_PRIVATE_KEY` | 是（tag 发布） | Ed25519 原始 32 字节私钥 seed 的 base64；必须与公钥配对 | `windows-installer` 预检、`release` job `sign_update.py` |
| `L2D_SIGN_PFX_BASE64` | 三选一 | Authenticode PFX 证书文件 base64（OV/EV） | 预检、`Sign native binaries`、`Build native studio installer`（经 `inno_sign.ps1`） |
| `L2D_SIGN_PFX_PASSWORD` | 用 PFX 时必填 | PFX 密码（仅环境变量传递） | `Sign native binaries`、`Build native studio installer` |
| `L2D_SIGN_THUMBPRINT` | 三选一 | runner 证书存储中的代码签名证书 SHA-1 指纹 | 预检、`Sign native binaries`、`Build native studio installer` |
| `L2D_SIGN_COMMAND` | 三选一 | 自定义签名命令模板，`{file}` 为路径占位符（适配 Azure Trusted Signing / SSL.com / KeyLocker 等） | 预检、`Sign native binaries`、`Build native studio installer` |

> 三选一指 `L2D_SIGN_COMMAND`、`L2D_SIGN_PFX_BASE64`、`L2D_SIGN_THUMBPRINT` 至少配置一个（否则预检失败）。若多个同时设置，`sign_artifacts.ps1` 优先级为 `SignCommand` > `Pfx` > `Thumbprint`。

### Variables（`vars.<名称>`，共 2 个）

| 名称 | 是否必填 | 含义与格式 | 使用位置 |
|---|---|---|---|
| `PYGMALION_UPDATE_PUBLIC_KEY` | 是（tag 发布） | Ed25519 原始 32 字节公钥的 base64 | `Build Pure-Native Studio Workbench`（编译期注入）、预检、`release` job `sign_update.py` |
| `L2D_SIGN_TIMESTAMP_URL` | 可选 | RFC 3161 时间戳服务器 URL；未配置/空串时默认 `http://timestamp.digicert.com` | `Sign native binaries`、`Build native studio installer`（env 传给 `sign_artifacts.ps1`） |

> `L2D_SIGN_MODE` 在 `ci.yml` 中硬编码为 workflow step env `required`，不作为 GitHub Secret/Variable 暴露，也不出现在上述引用集合中。时间戳 URL 不是机密，因此放 Variables 而非 Secrets。

---

## 7. 本地实测验证记录（Linux 沙箱）

环境：Linux（Debian/Ubuntu 容器，2 核），系统 `python3` = 3.14.11（cryptography 51.0.1，PyYAML 可用），虚拟环境 `/tmp/venv-research312/bin/python`（pytest 可用，无 PyYAML）；Rust toolchain 本地缓存离线构建；本机**无 `pwsh`、无 ISCC**。

| 验证命令 | 退出码 | 结果摘要 | 日志位置 |
|---|---|---|---|
| `PYTHONPATH=. /tmp/venv-research312/bin/python -m pytest -q scripts/test_native_delivery.py tests/unit/test_signing_contract.py` | 0 | 13 passed, 12 subtests passed | stdout（本次执行记录） |
| `PYTHONPATH=. python3 scripts/test_release_versions.py` | 0 | 脚本执行退出码 0 | stdout |
| `PYTHONPATH=. /tmp/venv-research312/bin/python -m pytest -q scripts/test_release_versions.py` | 0 | 1 passed（实际执行断言函数，核对 Go/安装器/Cargo 版本） | stdout |
| `python3 -c "from scripts.windows.sign_update import version_from_tag; print(version_from_tag('v0.12.4'))"` | 0 | 输出 `0.12.4`（覆盖四处版本核对，含 `core/version.py` 与 `handlers.go`） | stdout |
| `cmake -S core/cpp_core -B core/cpp_core/build && cmake --build core/cpp_core/build --parallel 2 && ./core/cpp_core/build/test_cpp_core` | 0 | `ALL C++17 CORE TESTS PASSED (ABI v1, Release CHECK active)` | stdout |
| `PYTHONPATH=. /tmp/venv-research312/bin/python -m pytest -q core/cpp_core/test_cpp_core.py tests/unit/test_studio_moss.py` | 0 | 48 passed, 1 skipped（skip 为 Windows DPAPI 专属测试，Linux 预期跳过） | stdout |
| `CARGO_BUILD_JOBS=1 RUSTFLAGS="-C linker=clang -C link-arg=-fuse-ld=lld -C debuginfo=0" cargo test --locked --offline --manifest-path native/studio/Cargo.toml` | 0 | 最新一次 254 passed; 0 failed; 8 ignored（此前本模块改完时基线量为 251 passed / 0 failed / 8 ignored；并行代理 A 后续在 `settings_center.rs` 新增 3 项测试后为 254；`updates::tests` 自身始终 3 过 1 ignored，且 4 个测试名均已改为单文件命名） | `/tmp/final_linux_cargo2.log`（早前 251 版本见 `/tmp/rust_linux_test.log`） |
| `CARGO_BUILD_JOBS=1 CC_x86_64_pc_windows_msvc=clang-cl CXX_x86_64_pc_windows_msvc=clang-cl AR_x86_64_pc_windows_msvc=llvm-lib CFLAGS_x86_64_pc_windows_msvc="--target=x86_64-pc-windows-msvc -I/tmp/win-shim/include -Wno-everything" RUSTFLAGS="-C linker=clang-cl -C debuginfo=0" cargo check --target x86_64-pc-windows-msvc --locked --offline --manifest-path native/studio/Cargo.toml` | 0 | `Finished dev profile`，0 errors（验证整 crate 含 `updates.rs` 的 `#[cfg(windows)]` 代码路径交叉类型检查通过。如实记录：并行代理 A 编辑 `settings_center.rs` 中途曾短暂报 `moss_*` 字段缺失导致该命令 exit 101，代理 A 写完后重试恢复 exit 0；期间另在 `/tmp/updates_win_check` 隔离 harness 对 `updates.rs` 单文件带 `--tests` 做 MSVC `cargo check` 也为 exit 0） | `/tmp/retry_msvc_check.log`、`/tmp/updates_isolated_msvc.log`（早前通过记录 `/tmp/rust_msvc_check.log`） |
| `python3 scripts/check_native_redlines.py` | 0 | `RED-LINE CHECK PASSED`（57 Rust + 60 Go 文件扫描，0 违禁模式） | stdout |
| `python3` + `yaml.safe_load` 解析 `.github/workflows/ci.yml` 并比对 `secrets.*` / `vars.*` 正则提取集合 | 0 | YAML 合法；Secrets = 5 个、Variables = 2 个，与 §6 完全一致；pwsh here-string 闭合行全部合规 | stdout |

### 本机无法验证、须在 Windows 环境确认的事项

1. **ISCC 实机编译与 SignTool 实调**：ISCC 对 `--signtool=studio=...` 长参数解析、`SignTool=studio` 与 `SignedUninstaller=yes` 联动、生成 `unins000.exe` + 外挂 `unins000.msg` 并对临时自复制体签名。
2. **PowerShell 实跑**：`inno_sign.ps1` 在 Windows PowerShell 5.1 子进程（CI 中 `powershell.exe`）与 `sign_artifacts.ps1` 在 pwsh 7 中的真实执行、`Get-AuthenticodeSignature` 真实链校验与吊销/时间戳检查。
3. **真实 OV/EV 证书与 SmartScreen 信誉**：OV 证书初期仍可能积累下载信誉才消除 SmartScreen 拦截（EV 通常即时信誉），需真实证书实测。
4. **Windows 安装与在线自动更新端到端**：`/StudioWait` 等待退出、覆盖安装保留 `profile/`、`studio-stable.ini` 触发通道、真实 GitHub Releases 拉取 `pygmalion-stable.json` 验签并升级。

---

## 8. 给主代理合并时的核对提示

- `README.md` 与 `docs/release-notes/current.md` 引用了 `docs/audit/HYBRID_LAYERING_EXPERIMENT.md`（由融合分层实验负责方产出），`README.md` 的「分层与对照实验结论（实测）」小节已预留定性结论与报告链接，请在该实验报告生成后将真实关键实测数字补入 README 对应小节。
- `README.md` 的 MOSS 区域字段（掩码 key、留空保持、根域名/完整端点归一、测试连接默认免费、勾选付费测试约 4 积分）按任务约定的设计描述撰写；代理 A 完成 `settings_center.rs` 后请最后核对其 UI 文案与字段名是否与 README 一致。
- `CHANGELOG.md` 只在顶部新增了 `## [0.12.4]` 小节，未改动任何历史条目；安装包字节数/SHA-256 未预填假值，留待真实 Release 产物生成。
