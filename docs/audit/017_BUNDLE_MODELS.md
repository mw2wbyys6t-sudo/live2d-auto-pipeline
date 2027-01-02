# AUD-017 分层和舞蹈模型的发布装配

## 已修复内容

- pose_landmarker.task 已列为发布必需资源，默认装配现在从仓库模型、离线缓存或固定上游地址取得文件，逐文件校验 SHA-256。显式 --pose-landmarker 输入继续支持，错误输入不会删除源文件或既有目标。
- 动漫分层模型的 checkpoint-18000.pt、LICENSE、NOTICE、README.md 作为完整组校验。组内任意一项缺失都阻止发布，即使调用方关闭了基础模型的必需项检查。
- 仅加入 anime-body、未加入 SD 1.5 的构建同样安装并检查完整 PyTorch 运行时。MediaPipe Tasks 是基础舞蹈入口的必需依赖，冒烟检查会验证导入。
- 保留 torch/_inductor/test_operators.py。其名称以 test_ 开头，但属于导入 torch 所需的运行时模块。复制与后续清理使用相同保留规则，普通测试模块仍然清理。
- 根 NOTICE 增补 Pose Landmarker、动漫分层模型、完整离线 Python 运行时与补画模型的来源说明。装配帮助说明更新为现有原生工作台和 Inno Setup 入口。

这些修改复用现有目录、命令行参数和发布清单。它们没有改变模型推理算法或工程数据结构。

## 本机验证

A 已实现且有对应范围验证。以下回归以退出码 0 完成，50 项通过。

    python -m pytest scripts/test_release_policy.py scripts/test_build_desktop_bundle_prune.py -q

覆盖模型目录完整性、单项遗漏、已损坏输入保留、离线缓存默认姿态模型装配、显式姿态模型覆盖、PyTorch 必需模块保留及仅含 anime-body 的完整冒烟命令生成。

使用本机已有模型对姿态模型复制结果及 anime-body 四个上游文件逐项 SHA-256 回读，退出码为 0。动漫权重文件大小为 1,294,766,917 字节，姿态任务文件为 5,777,746 字节。测试没有下载模型，没有运行图像推理。

随包 CPython 的真实导入冒烟使用现有 final-bundle/python，检查 20 项必需模块。模块全部可导入，ONNX Runtime 返回 DmlExecutionProvider 和 CPUExecutionProvider。可选 sherpa_onnx 缺失，冒烟保留该警告。该验证只覆盖本机随包运行时，不代表新安装包已完成安装验收。

本机日志为验收目录的 pytest-bundle-fixes.log、bundle-real-model-fix.log 和 bundle-smoke-fix.log。临时姿态模型副本位于 pose-package-test，不进入版本库或发布包。

## 来源与边界

姿态资源采用 Google 官方示例的 Lite、float16、版本 1 地址，发布清单固定其 SHA-256。BlazePose GHUM 模型卡列出 Lite、Full、Heavy 的 Apache-2.0 许可。模型来源和上游模型卡链接随根 NOTICE 分发。

动漫模型来源与摘要以 core/segment_engine/anime_body_manifest.json 为准，其上游许可和声明原样随四文件组分发。分发许可仍需同时保留运行时元数据内各依赖的第三方声明。

B 新安装包重装与外部宿主视觉验收仍属于后续发布步骤。当前结果不证明细分层质量、舞蹈自然程度、生成式补画质量或外部宿主兼容性。更新的源码和 NOTICE 必须重新装配进交付包，旧包不会自动获得修复。
