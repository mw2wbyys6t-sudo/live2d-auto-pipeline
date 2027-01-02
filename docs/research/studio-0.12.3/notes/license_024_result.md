# 0.10.14 装配目录的私有素材与来源核查

2026-12-30，本机只读复核。范围为 12:42:05 刷新的 `acceptance/final-bundle`、`studio-main/desktop/studio-preview.iss` 和本地仓库记录。未联网、上传、运行模型、重新散列大模型或修改产品文件。本记录不提供法律意见或对外分发批准，也不代替安装后验收。

## 私有素材

**12:44 复核更新。** 主任务在首次核查后修正了许可界面并重新构建，以下 29,972 项清单与原生摘要 `450d4e05556b` 仅属于修正文案前的快照。12:43:21 新原生程序实测 SHA-256 为 `150af29cdce910fc49d0d6bf25389435780593737419f32122a3b56cf68f9d25`，与新构建记录一致，程序中已含明确说明 Windows 安装包提供 Cubism Core 的文本，未发现上述素材名。复核时 208 个应用文件及根 NOTICE 仍与仓库一致。新版重新装配进行中，最终清单、安装及全量哈希以主任务后续记录为准。

**本次检查未发现用户立绘、参考视频、公皮压缩分卷、参考角色模型或测试工程进入待安装目录。** 安装脚本递归纳入该目录，另外提供原生程序和仓库 LICENSE、NOTICE，未引用验收目录中的测试素材。Git 跟踪路径的已知素材名和敏感格式筛查也无匹配。

- 逐目录核对 29,973 个文件。除清单本身外，29,972 项路径和大小均与新版 `release-manifest.json` 一致，合计 5,845,497,199 字节，未发现重解析点。208 个 `app/` 文件逐字节匹配仓库源文件。
- `python/Lib` 内筛出的 141 个图像、音频、归档、模型及相关候选文件共 5,792,125 字节，逐个计算 SHA-256，全部与各自 wheel 的 RECORD 和发布清单一致。两个 ZIP 为 599 项的 CPython 标准库和 4 个 pygame 标志文件。Lucy、DeepSeek 同名路径属于 diffusers、transformers 的 Python 模块。未见用户的分卷或原视频。
- 检查应用源码和三份程序文件中的已知素材名、参考路径标记，未发现匹配。原生程序保留 Rust 编译时 Cargo、rustup 与生成的 glutin 绑定目录路径，存在构建环境路径披露风险，后续可在构建阶段映射路径。此筛查不涵盖任意改名或隐藏嵌入数据。

## 来源与限制

- `BUILD-INFO.json` 版本为 0.10.14，工作树含未提交修改。56 项原生源码记录与 `native-release-attestation-0.10.14.json` 一致，后者记录构建期间未改变。原生程序摘要前缀为 `450d4e05556b`，Go 引擎为 `bf74551bc57a`，与新版清单一致。装配器自身仍标记 `build_source_verified=false`。全量文件散列和安装后读回由主任务独立执行。
- 全部 41 个模型及配套文件的清单路径和摘要与 `scripts/release_policy.py` 及其加载的两个模型清单一致。动漫身体模型带 Apache-2.0 许可、声明和说明，SAM 2 带来源及许可，动漫头部模型带 MIT 声明，NOTICE 明示其训练数据许可信息不完整。SD 1.5 补画含 CreativeML OpenRAIL-M 文本、模型说明和安全检查器，使用限制仍须保留。模型来源记录不验证角色素材或训练数据的权利。
- 根 LICENSE、NOTICE 与仓库逐字节相同。仓库声明 AGPL-3.0 与商业授权双轨，NOTICE 另列第三方及弱 copyleft 组件。ISNet 动漫前景、YuNet、人脸任务和 478 点模型虽有配置或摘要，根 NOTICE 未逐项明确列出这些文件名。478 点模型另有许可文本。对外发布前仍需逐项复核权重与训练资料的来源、条件和声明，既往依赖审查记录不代表本版已获批准。
- **首次发现的许可说明矛盾已修正。** 随包 `live2d_py-0.8.1` 实际含 `live2d/v3/_common.dll`、`_v3cpp.pyd` 和 FrameworkShaders。根 NOTICE 说明 Python 包装层的 MIT 声明不覆盖专有 Cubism Core。主任务已修正 `native/studio/src/compliance.rs` 第 140–145 行并重新构建。仍需单独复核专有组件条件。文件存在无法证明官方模型编译、加载或兼容性。
- `bundle-024.log` 显示 20 项必需导入成功，提供 DirectML 和 CPU。可选 sherpa_onnx 缺失，Kokoro 与 OpenVoice 权重未内置。完整离线语音不可据此承诺。依赖授权信息还见 `core/license_bundle.py`、`docs/license-policy.md`、各包本地 LICENSE 与 NOTICE。
