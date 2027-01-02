# 批量生产的专业分层与手工回流

2026-12-30，Windows x64，Python 3.14.7。证据路径以仓库同级 `../acceptance/` 为根目录。这里单独列出 Python 适配、旧输出回放与回归证据。安装版、真实模型推理和宿主验证需分别核对。

## 处理路径

- [生产阶段入口](../../core/production/pipeline.py)在专业档分析时按 EXIF 校正方向，保留原文件及其摘要。自动任务工作画布长边最多 1,536 像素，不放大小图。检查点保留校正方向后的源尺寸、工作尺寸、长边上限、缩放标志及手工副本标志。快速与标准档保持原分层算法和原图尺寸。
- 专业档自动分层使用 [Studio 单图入口](../../scripts/studio_segment_52.py) 的 professional 模式与自动补画。若未加载预期的动漫人体模型，写入 layer_failure.json 并结束当前尝试。此时没有成功检查点。分层和手工回流在同一进程锁下执行，等待上限 90 秒。
- [专业适配](../../core/production/studio_layers.py)先核对画布和部件数。存在可见的上衣及腰带时，用[服装衬底算法](../../scripts/studio_cloth_lining.py)处理这一份分层结果。几何条件不符、色样不足或缺少独立服装部件时保留基础精细图层，记录原因和 lining_applied=false。只有通过静态合成一致性检查的衬底才能进入后续处理。
- layers.json 保留单图原始部件记录，layer_manifest.json 保留生产阶段所需的顺序、可见性、部件证据、补画方法与复核提示。layer_guide.json 和 layer_edits.json 供工作台使用。关闭的图层仍可保留可编辑不透明度，绑定静止姿态中对画面的贡献为零。上游识别出的合成部件与补画像素保留对应来源。只有合成器记录了原图像素的直接分区才可补记为混合算法派生，不补造逐层检测分数。
- 手工回流优先保留编辑列表的完整绘制顺序。重建旧手工任务时，分析阶段核验副本首层实际 PNG 尺寸，只接受原有完整画布或对应的专业工作画布。回流阶段对所有图层逐个核对，不缩放手工像素。手工版本按 manual_edit 记录，保留旧来源字段，要求重新验收。自动补画计数仅属于自动版本。
- [工作台任务调度](../../api/services/production_queue.go)和[检查点指纹](../../api/services/production_fingerprint.go)共同决定手工输入是否影响分析阶段。分别核对脚本依赖、旧快照和工作尺寸后才能复用旧检查点。

## 已核对的证据

| 范围 | 结果 | 可复核位置 |
|---|---|---|
| A 生产模块回归 | `python -B -m pytest -q --basetemp=<独立目录> core/production` 退出 0。55 项通过，其中本轮新增 8 项。测试使用可控分层输入，真实生成并读回 PSD。验证了缺模型、降级结果、错误文件名和不透明度、缺腰带、两次手工回流、原尺寸兼容及传给绑定器的顺序与透明度 | [专项测试](../../core/production/test_studio_layers.py)、`batch-bridge-026/test-81f1875b501647328ffedac7a1412e0a.log` |
| A 角色缓存回放 | 以 499 × 1024 参考合成图及 `installed-reference-025r-auto/reference` 的真实 46 层缓存为输入。通过 Python 直接调用 `professional_layers`，仅用缓存替换 run_segment_52 推理函数，重新运行衬底算法和 PSD 导出。退出 0。47 张 PNG 与 PSD 各层独立读回，逐层 RGBA、顺序、可见性和不透明度均与 `lined-025r-installed/reference` 一致，6 层默认隐藏 | `batch-bridge-026/reference-f747c09875cb458bb79e124495a63f4a.log`、`batch-bridge-026/layers-512ryqd3/character.psd`，SHA-256 前缀 07f6a7f20b23 |
| C 缓存输入质量 | 补画计数为 LaMa 5 个部件和 1 个服装衬底。该份旧结果缺左右独立眉毛，未擅自标记为不适用。阴影的来源证据不完整，保留人工复核提示。旧部件字典对上衣衬底和脸部阴影的命名仍有告警。此处的 47 层仅为旧单图结果的回放，当前版本新增模型能力要通过新推理核对 | `batch-bridge-026/layers-512ryqd3/layer_manifest.json`、`layer_provenance.json` |
| B 宿主和批量使用 | 需要使用实际安装目录，从新的专业任务开始生成，再打开工作台、提交手工修改、检查绑定和动作。以上测试不能单独证明窗口交互、未测画风或物理表现已达标 | 以本轮安装和真实输入验收记录为准 |

首次测试中，测试夹具把已有几何派生规则的腰带当成无来源部件。修正夹具为显式的 manual_required 后复测通过，保留 `batch-bridge-026/test-955d713235b844009811ef244a0cca30.log` 供核对。
