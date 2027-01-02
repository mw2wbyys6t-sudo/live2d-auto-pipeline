# 原生补画证据保存

## 问题与状态

原生工作台之前只读取图层像素、名称、分组、可见性和透明度。Python 生成的逐层补画方法、测量值和汇总信息经过原生导入、工程保存或模型包导出后会丢失。

当前状态为 A，已实现并通过原生文件回读测试。真实学习模型输出的图像质量、界面呈现和最终安装版本属于后续整体验证范围。

## 增量实现

在已有 Layer 和 Segmentation 中各增加一个 Evidence 映射。图层证据跟随稳定 ID，兼容现有复制、重排、重命名和撤销快照。原有合并接口和渲染流程保持现有结构。

清单继续使用已有顶层与逐层 JSON 字段形式。导入和导出均过滤白名单。文档保留 parsing、standard_profile、补画策略、实际方法计数、生成部件计数和复核标记。逐层保留 completion_*、completed、completed_pixels、filled_pixels、filled_count、synthesized、status、provenance、split_limited、split_warnings 和 review_required。

未知元数据无法覆盖实际 ID、名称、文件名、可见性、透明度或分组。实际图层文件继续使用相对 PNG 文件名。导出前也会拒绝空 ID、过长 ID 和重复 ID。

## 编辑后的含义

- 导入测量值标记为 source_pixels，汇总标记为 source_manifest。
- 真正改变像素的替换操作会标记 source_pixels_changed 和复核需求。原始测量值继续作为历史来源保存。
- 没有改变像素的替换和尺寸无效的替换保留原有证据。
- 新图层标记 added 和 unassessed_pixels，保持没有 AI 成功声明的状态。
- 合并图层使用新 ID、derived 状态和 source_layers 范围，同时保存直接来源 ID 和平面的来源证据列表。连续合并仍保留原始测量值和中间派生来源。
- 增删或复制图层会在汇总中标记 layer_set_changed。像素编辑和派生会标记 source_pixels_changed。原有生成数量和方法计数仍属于 source_manifest 的历史来源。

不在编辑后重新计算质量分数。外部清单中测量值的真实性仍需要对应模型与图像验证。

## 有界元数据

深度上限为 12，每个映射最多 8192 个 JSON 节点。字符串最多 16384 字节，数组最多 2048 项，对象最多 256 项，元数据字段最多 128 个。逐层证据最多 64 KiB，汇总最多 256 KiB，完整清单延续 1 MiB 上限。

超限导入和导出会失败，临时输出不会成为成功工程。合并来源列表超出限制时返回 None，当前图层保持原状。旧文件缺少证据时维持原有默认行为。

## 实际验证

2026-12-30 在本地 Windows、Rust 原生测试环境执行。使用已安装依赖，全部命令采用离线锁定模式。

13 项 inference 测试全部通过，包含新增的 10 项证据测试和已有 3 项像素、顺序、透明度与合并回归。另有 5 项 PSD 回归和 1 项修图目标识别回归通过，共 19 项。

文件回读测试实际写入两张 40×60 RGBA PNG 和清单，执行原生导入、重命名、重排、可见性与透明度修改、导出和重开、工程保存和打开、原生模型包导出。删除原始输入目录后再打开包内工程，检查稳定 ID、逐像素 RGBA、分组和补画证据。

其他测试覆盖像素修改、无变化替换、错误尺寸、连续合并、来源列表、新图层、增删复制、缺少 ID 的旧文件、保留字段覆盖尝试、错误和重复 ID、有界 JSON、失败后的输出清理。

最终验证命令可在仓库根目录运行。

~~~powershell
cargo test --offline --locked --manifest-path native/studio/Cargo.toml -j 2 inference:: -- --nocapture
cargo test --offline --locked --manifest-path native/studio/Cargo.toml -j 2 psd:: -- --nocapture
cargo test --offline --locked --manifest-path native/studio/Cargo.toml -j 2 repair_follows_layer_identity_and_rejects_stale_pixels -- --nocapture
~~~

退出码均为 0。最终 inference 运行 13 项通过，执行耗时 0.58 秒。开发过程中修正过一处测试断言的 Rust 所有权编译错误，最终重新编译和验证通过。

私有执行日志位于外层 acceptance/native-completion-evidence-final-tests.log、native-completion-psd-regression.log、native-completion-retouch-regression.log。完整交接结果为 acceptance/native_completion_evidence_result.md。

本任务没有运行 GUI、下载或修改模型、改动 Python、渲染循环、网格或安装包。清单中的 AI 证据使用受控测试值。真实 GPU 输出的视觉质量、最终完整原生测试、构建和安装验收由主任务继续执行。独立 PSD 文件内尚未增加 AI 证据嵌入。
