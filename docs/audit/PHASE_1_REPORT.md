# 第一阶段进展报告

日期为 2026-12-12，范围为当前审计工作树。阶段整体尚未完成。

## 已完成范围

- AUD-001 已修复。PSD bridge 要求 success、显式路径、文件存在且非空。主线程复跑 `python -B "$env:TEMP\audit_psd_bridge.py"`，边界注入 5/5。
- AUD-008-A 已修复，drop_last=False。主线程复跑 `python -B "$env:TEMP\audit_training_small.py"`，真实 CPU steps=1、parameters_changed=True。
- AUD-008-B 已修复，原 PNG L 标签缩放前拒绝 >=NUM_CLASSES，合法类别、翻转、9/255 拒绝与缩放前验证通过。当前没有 ignore 标签契约。
- AUD-008-C 已修复，ORT import/session/run 异常传播，CLI 失败退出 1。ORT 试推理成功后才写 model.json，失败保留原 sentinel。主线程复跑 TEMP/audit008_regression.py 三组边界回归通过，随后补齐业务 run 一致性，最终四组通过，真实 ONNX 写出与 ORT 推理通过，git diff --check 退出 0。
- 主线程最终复跑 Go 隔离缓存全套退出 0，前端三文件编译后 24/24、安全 4/4，无跳过，tsc --noEmit --incremental false 退出 0。
- 业务入口单输入 CPU 契约一致性已有证据。TEMP 回归用 load_manifest 与 core.custom_model.runner.run 真实加载导出 ONNX，固定随机 32×32 图逐类 bool mask 与 PyTorch ArgmaxExport 完全一致，四组通过。完整训练数据质量、mIoU 与真实角色图质量待测。
- 训练 self-test CPU `(2,9,64,64)` 前反向再次通过，失败不产生 model.json 的新增断言通过。
- 分层评分 `python -B tools/score_layering.py --selftest` 复跑 9/9。
- `python -B -m training.smoke_test` 退出 0，合成数据训练、导出与业务回读连通。两轮训练 val_mIoU=0.0352，输出仅 clothes_top，该短训练结果尚无可用的部件识别质量。

## PSD 当前实测边界

两份真实 PSD 各为 1024×1536、41 层，共享一个角色输入。层名、层序、逐层 RGBA/alpha 回读精确。AUD-013 已通过 `psd._merged_alpha = True` 修复保存预览透明度，psd-tools 1.21.0 下两层半透明小样 RGBA MAE=0，真实两份 saved merged preview 对 manifest 合成 RGBA MAE=0.003410657/0.008328756，alpha MAE=0.00014114。修复前证据保留在 `实测产物/20261212-audit/before`，最新结果见 `psd_audit_metrics.json`。此修复使用私有 API，其他版本兼容性和 Photoshop/Cubism 宿主待验收。

官方 Core 已复验两套模型的一致性、加载、idle 60 帧和 physics 90 帧，均通过。每套中性及 ParamAngleX ±30 三姿态渲染成功，像素摘要随参数变化，见 `rig_runtime_audit.json`。主线程读取 +30 PNG 时观察到头颈横向条带裂缝或重叠，视觉质量未通过。

## 文档与目录

已校正 CURRENT_STATE、EXECUTION_LOG 的历史取证与当前修复时态，更新问题、能力清单和路线图。根 AGENTS.md 承载长期研发规则。training 下 datasets、annotations、experiments、evaluation、checkpoints、reports 六个实际目录已创建，复用根 .gitignore 忽略私有内容。CHANGELOG 未发布段新增标签校验与 ONNX 验证两项。

## 剩余事项

AUD-002 至 AUD-007、AUD-009 至 AUD-011 及新增播放器问题待实施，统一基础回归入口和工具链准入仍未完成。真实安装、下载、摄像头、Photoshop/Cubism/VTube Studio 当前包宿主验证、几何质量、custom_model 完整业务闭环、old_u 及后续产物、学习重建与 Qwen 规划视觉仍待证据。测试通过范围按单项保留，主线程后续新结果继续回填。
