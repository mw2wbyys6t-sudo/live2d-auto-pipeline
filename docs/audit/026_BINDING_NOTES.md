# 上衣衬底与头饰的通用绑定

2026-12-30 · Windows x64 · Python 3.14.7 · 源码与既有网格复测。下文证据名以仓库根目录同级的 `../acceptance/` 为起点，仅限本机使用。

## 现象和改动

在上一次 47 层工作台回流中，`007-rig/build_meta.json` 将 `clothes_top_lining` 和 `headwear` 列为未绑定。原绑定文档中两块网格都仅随 RootTravel 移动。后来 49 层副本对它们改名，因此没有覆盖原始命名的故障。历史结果分别见 `batch-025r-m40_zubf/manual-result.json` 与 `guided-result.json`。

[骨骼和变形器映射](../../live2d_builder/bones/deformers.py)现在保留输入名称。上衣衬底与上衣共用 Torso 和 BodySway，衬底不能覆盖由上衣确定的躯干枢轴。固定头饰沿用 Hair_Top 骨骼，挂到与脸相同的 HeadRig，并通过 HeadRotationZ 继承头部旋转。飘带和前发保持原摆动路径。编号与驼峰拼写沿用现有名称归一化规则。

## 验证范围

- A。执行 `python -B -m pytest -q -p no:cacheprovider live2d_builder/bones/test_bone_weights.py --basetemp=../acceptance/binding-026-pytest-1`，退出 0，8 项通过。新增用例覆盖图层顺序、编号与驼峰名、躯干枢轴、继承链、重复变形及编译器和绑定文档的一致性。见 `binding-026-tests.log`。
- A。执行 `python -B -u ../acceptance/binding_026_replay.py`，退出 0。复用原 47 层回流的 `006-layers` 图像、`007-rig` 网格及参数，按顶点均值估计质心，重建图集、骨架、衬底与头饰及两处对照权重、变形器、绑定文档和内存中的 MOC3。47 层未绑定数由 2 降到 0，原有其他 45 层的上级变形器未变。颈胸过渡分片后 48 块网格，编译结果 295,424 字节。47 个原始网格的编译父索引与绑定文档逐项一致。见 `binding-026-replay.json`。
- B。此复测未运行整图推理、摄像头或外部宿主。重编译时未改写历史候选包；既有的物理、缺部件和视觉质量检查仍需独立验证。
