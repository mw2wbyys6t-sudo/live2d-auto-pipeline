# 033 Windows 原生候选版与更新通道

> 本文记录早期资源包验证。最终安装包已注入更新公钥、重新签名并完成隔离安装。请以 [创想工作区与安装验收](033_WORKSPACE.md) 的修订版复验为准。

2027-01-01，Windows x64。代码基线 feat/spatial-floating-atelier @ a06ca3f，保留当前工作树的其他未提交修改。使用 Rust 原生工作台、Inno Setup、Go 1.26 系列和本地嵌入式 Python 3.12.10。以下证据相对于本机仓库的 `../acceptance/installer33/`，不包含用户内容或发布密钥。

## 安装和正式版更新

- A 编译与快捷方式文件。使用 `../validation-013/tools/inno/ISCC.exe`，通过 StudioBundle 和 StudioShell 参数指定小型临时资源与现有本机原生程序，编译 `desktop/studio-preview.iss` 返回 0。见 `iscc.log` 及 `fixture/` 内的 EXE 和第一个 BIN。该目录仅用于签名与脚本检查，不能作为发行包。正式安装默认选中桌面快捷方式，启动菜单和桌面均使用项目图标，隔离安装不登记图标。帮助菜单的修复逻辑已在临时目录真实创建两次 .lnk，重新打开核对目标程序及工作目录，未写入用户桌面。
- A 本地更新文件验收。`cargo test --manifest-path native/studio/Cargo.toml --offline --locked updates:: -- --include-ignored` 返回 0，共 5 项通过，见 `test.log`。STUDIO_SIGNED_FIXTURE 指向 fixture，STUDIO_FIXTURE_KEY 为一次性测试公钥。发布脚本对真实 Inno 安装器和分卷签名，Rust 逐项读取并校验。另有测试覆盖不同签名、越界路径、错误产品、预发布、旧版本、损坏分卷和大小错误。仅使用临时密钥，未生成生产密钥。
- B 实际用户安装、在线发布和跨版本升级待验证。本次未执行安装、推送、上传或发布。CARGO_PKG_VERSION、Go 服务标识、Python 版本与安装版本已同步至 0.11.0。安装器保留原 AppId 及已有安装目录，更新流程等待原工作台进程退出，失败日志位于本机应用数据目录下的 `stable-updates/last-install.log`。
- 正式版构建时用仓库变量 `PYGMALION_UPDATE_PUBLIC_KEY` 提供 32 字节 Ed25519 公钥的标准 Base64，并在原有 CI 发布任务的同名私有配置 `PYGMALION_UPDATE_PRIVATE_KEY` 中提供对应的 32 字节原始种子 Base64。私钥只进入签名步骤，不进入软件、代码或资源清单。本地测试版本未注入发布公钥，设置会如实显示通道停用。签名密钥不一致或缺失时，正式标签流程不发布。
- 按现有 v 标签流程，正式标签应为 `v0.11.0` 这样的三段数字。签名脚本要求标签与各模块版本一致，且只接收一个安装器及连续编号的全部 BIN。CI 将正式版清单、各分卷及 SHA256SUMS.txt 随原有发行任务发布，测试标签保留预发布标记。原先两个工作流同时上传同名 EXE，容易造成内容与签名不一致，故正式发行由原 ci.yml 任务统一执行，两条构建任务均保留分卷。
- 已配置发布公钥、由正式安装器写入稳定通道标记的 Windows 版本启动时检查更新，运行中每 24 小时再检查。用户可以在帮助菜单关闭自动下载、手动检查或取消待装版本。更新取自指定仓库 GitHub Releases 的 latest/download/pygmalion-stable.json，要求目标 Windows 可运行系统 curl.exe 并通过 HTTPS 访问该仓库的公开附件。只接受更新版本。应用退出前不覆盖本机文件。

## 运行时与语音

- A 恢复和装配。在隔离的 Go 缓存中使用已有依赖归档按 go.sum 重建 `go build -trimpath -tags nomsgpack -ldflags "-s -w -H windowsgui" -o <证据目录>/live2d-api.exe .`，返回 0，见 `go-rebuild.log`。对启动后仅监听回环的 Go 引擎发出授权健康检查，返回 200，v0.11.0-go 与实际 PID 一致。关闭标准输入后退出 0，见 `go-health.log`。
- A 基础运行时。stage-026 中有 80 个 Python 文件、7 个模型相关文件缺失，按原清单在本机找到同哈希副本，先核对大小和完整 SHA-256。仅收录当前发行策略许可的模型，未引入私测 anime-body 权重或未准入姿态权重。首轮实际补用 85 项；其他文件由原运行时读取并校验。只对只读模型使用同卷硬链接，未修改原包。首次 `runtime/` 目录 29,963 个文件，22 项必要模块导入通过，DirectML 和 CPU 可用，见 `stage.log`。未安装可选 sherpa_onnx。
- A Windows 离线语音。初始调用报缺少 sherpa_onnx。新增 Windows 已安装音色路径，仅当内置预设缺少可用神经语音引擎时启用。语音克隆仍须原有授权和模型，错误不会用系统发声覆盖。用 `final/python/python.exe -B final/app/scripts/studio_voice.py --voices-dir voices synthesize --text "欢迎来到创想工作区，接下来我们一起完成角色。" --output final-hello.wav --lip-sync-out final-mouth.json` 运行并回读，退出 0。实际后端 windows_speech，22050 Hz 单声道 16 位 PCM、125851 样本、5.708 秒、无削波，30 fps 下共 172 帧，128 帧开口超过 0.1，时间戳与音频时长匹配。未播放音频。见 `voice-final.log` 和 `final-cross.log`。本机验证使用已装中文系统音色，缺少对应语言音色的电脑会收到错误提示。
- A `python -B -m pytest -q -p no:cacheprovider tests/unit/test_system_voice_delivery.py scripts/test_native_delivery.py scripts/test_build_desktop_bundle_prune.py` 返回 0，18 项通过，见 `tests-combined.log`。原生约束扫描返回 0。
- A 将 LIVE2D_DATA_DIR、TMP 和 TEMP 指向隔离证据目录，在同一组测试中加入 `scripts/test_release_policy.py` 和 `llm_bridge/tts/test_voice_clone_and_tts.py`。共 56 项通过，2 项因缺少本地 Kokoro 和 OpenVoice 权重跳过，详见 `tests-expanded.log`。此计数包含上述 18 项，未验证神经音色或克隆模型质量。

## 本地最终资源包

从仓库根目录执行以下命令，均返回 0。第一条要求新建目标目录。第二条用于在原生程序编译期间校正应用文件，复核发布清单并将变动同步到尚未封装的候选目录。开始编译安装包后不要再刷新该目录。

```powershell
python -B scripts/stage_native_candidate.py --seed ../acceptance/stage-026 --dest ../acceptance/installer33/final --go-exe ../acceptance/installer33/live2d-api.exe --repair-map ../acceptance/installer33/recovered.json
python -B scripts/stage_native_candidate.py --dest ../acceptance/installer33/final --refresh-app
```

清单共 29,964 项，合计 4,522,094,355 字节。29,716 个 Python 运行时文件、36 个模型相关文件、206 个应用文件、6 个根目录文件。发布清单本身和另外传给 ISCC 的原生工作台 EXE 未计入。刷新只替换了 Python 版本标识。随后回读所有 206 个应用文件和 Go 引擎，对照源文件以及发布清单 SHA-256 均一致。最终资源包用随包解释器通过了 22 项必需导入测试，DirectML 与 CPU 均可用。见 `final-stage.log`、`refresh-final.log`、`final-readback.log`。此项验收仅覆盖资源装配与文件一致性，实际安装另行验收。
