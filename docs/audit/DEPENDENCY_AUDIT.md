# Windows 离线依赖复核

2026-12-30 · 0.10.15 修订装配（内部代号 025r）· Windows x64。版本号与初次装配相同，按清单摘要区分。本文只核对这份装配树的依赖、来源和一次补画调用。安装后读回、界面操作、漏洞排查及外部发布审批各需独立证据。许可与未闭环事项见[第三方清单](THIRD_PARTY_LICENSES.md)。

## 本次实物

- **A · 清单与内容。** `release-manifest.json` 的 SHA-256 为 `c807909c1257f2e2d2708ebbac4cd5a885c6fcd7b8dbf94badb998cfe48210b4`。独立全量读回 29,974 项、5,845,601,056 字节，退出码 0。清单自身另算。复查目录未见重解析点，210 个 `app/` 文件和根 LICENSE、NOTICE 与仓库逐字节一致。41 个模型及配套文件与[打包策略](../../scripts/release_policy.py)摘要一致，包含说明、配置和许可。
- **A · 原生来源。** [构建器](../../scripts/build_desktop_bundle.py)记录基线 `784bc55` 且工作树有修改。`BUILD-INFO.json` 的 58 项原生源码记录与独立构建记录一致，原生程序 SHA-256 前缀 `dc81a05b9791`，Go 服务 `41dce135ace8`。装配器自身的 `build_source_verified=false` 保持原值。Python 文件、Go、跟踪器和外部二进制的来源需分别验证。
- **A · 素材筛查。** 按图像、音视频、压缩包、字体与模型扩展名筛到 141 个 `python/Lib` 文件，总计 5,792,125 字节，逐个匹配 wheel RECORD 和清单中的 SHA-256。两份 ZIP 为 CPython 标准库与 pygame 标志。未见用户立绘、视频、分卷或测试工程进入这份装配。筛查范围不含任意改名和任意嵌入数据。

## 版本证据

| 层 | 实测或锁定版本 | 核对范围 |
|---|---|---|
| Rust 工作台 | eframe / egui 0.33.3，image 0.25.10，ort 2.0.0-rc.15，ureq 3.6.0 | [Cargo.lock](../../native/studio/Cargo.lock) 含 324 条 package 记录，包含项目、开发和跨平台依赖。实际启用项看 [Cargo.toml](../../native/studio/Cargo.toml) |
| Go 本地服务 | Go 1.27.1，gin 1.12.0，gzip 1.2.6 | `go version -m` 从实际二进制读到 20 项 dep，另查 [go.mod](../../api/go.mod) |
| 跟踪与推理 | 根目录 ONNX Runtime DLL 1.30.0，Python onnxruntime-directml 1.24.4，MediaPipe 0.10.31 | 两条加载路径独立。根 DLL 读 PE 版本，Python 读 METADATA。装配冒烟列出 DML、CPU，单个任务用哪个设备看实际日志 |
| Python | 嵌入式 CPython 3.12.10，NumPy 2.5.5，SciPy 1.18.1，Pillow 13.0.0，OpenCV headless 5.1.0.95，psd-tools 1.28.0，live2d-py 0.8.1，py-moc3 0.1.0 | `site-packages` 54 份顶层分发元数据。装配冒烟 20 项必装导入通过。可选 sherpa-onnx 缺失，Kokoro、OpenVoice 权重未内置 |
| 扩散补画 | torch 2.14.1，torchvision 0.29.1，diffusers 0.43.0，transformers 5.19.0，accelerate 1.16.0，safetensors 0.8.0 | `diffusion-packages` 51 份顶层分发元数据，另有 12 份嵌套记录。两套环境有重名包，数量不能直接相加作为独立依赖数 |

**A · 修订后接口回归。** 隔离用户目录，启动随包服务及 Python，固定服饰图层、901 像素圆形留出区、seed 19、单候选、无上下文，按[桌面请求](../../native/studio/src/retouch.rs)发送 `POST /api/layers/patch`，`compact=true`。HTTP 200，3,507 字节，严格解析到布尔值 `colour_matched=true` 与 `safety_checked=true`。[补画结果](../../core/segment_engine/local_patch.py)还原 901 个不透明像素，选区外 RGBA 变化 0，区内 RGB 平均绝对误差 3.83/255。CPU 请求耗时 326.953 秒，与打包并行，未超过[接口](../../api/services/patch_layer.go)的 14 分钟预算。**C · 细节质量。** 同一结果仍有 `texture_flattened`，145 个像素待复核。这个样例不能代表其他衣料、头发或批处理吞吐量。

## 复查方式

从仓库根目录执行以下只读命令，`$bundle` 指向本次装配根目录。已安装实例可能另含卸载器，按清单逐项读回。

```powershell
Get-FileHash -Algorithm SHA256 -LiteralPath "$bundle/release-manifest.json"
go version -m "$bundle/live2d-api.exe"
(Get-Item -LiteralPath "$bundle/onnxruntime.dll").VersionInfo.FileVersion
foreach ($lib in 'site-packages','diffusion-packages') {
    Get-ChildItem -LiteralPath "$bundle/python/Lib/$lib" -Directory -Filter '*.dist-info' |
        Select-Object -ExpandProperty Name
}
```

本地证据保留在仓库外的验收目录。`bundle-025r.log` 记录装配，`stage-025r-independent.json` 记录全量哈希。`python -B -u ../acceptance/textile_api_025r.py --install ../acceptance/final-bundle` 退出码 0，`textile-api-025r-final-bundle-131be9i2/report.json` 记录请求和读回。测试素材、响应图、会话数据不随文档发布。
