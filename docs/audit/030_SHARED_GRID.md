# 分层、网格与绑定的一致性验收

2026-12-31，Windows x64，Python 3.14，CPU。基于 0.10.18 增量开发，沿用原模型和依赖许可。本次新增的是共享采样、跨端解码、对侧膝位辅助和动态面积约束，没有训练新基础模型。

## A 实测

|角色工程预览图|图层与网格|顶点|未绑定|漏覆盖|退化三角形|
|---|---:|---:|---:|---:|---:|
|Kenney|27|3804|0|0|0|
|Nova|40|5718|0|0|0|
|Lucy|35|5586|0|0|0|
|长裙角色|36|4549|0|0|0|

四张输入均为 Samples-0.10.17/Projects 下的 preview.png。专业模式要求 anime_body_52 成功。先在 run030 生成图层，随后对这些 PNG 重新运行修正后的 attach，最终清单位于 aligned030。原生编辑器和实际导出的 Character.meshes.json 对 138 个部件逐项比对，三角索引一致，顶点差小于 0.001 像素。检查的是网格清单，不代表编译后的每一帧相同。四份 build_meta 都报告 official_core_consistent、runtime_ready、validation_valid 为真。无非法权重、UV 越界或非流形边。20 个组合姿态的原生软件渲染在面积修正后没有翻面。实图逐层控制点试移验证了位置响应。模型缺失时另测 Kenney 的自动回退，记录了 22 个像素的归属传播。

初版在眨眼去噪后缩小眼白纹理域，导致网格不一致。改为取原始和处理后范围的并集。首次完整导出因边缘外扩导致共享网格全被退回。现在网格在同一像素外扩域采样，源图不改动。最终数据不使用首次导出目录 rig030。

### 复核命令与证据

在 studio-main 运行，输出相对 ../acceptance。以下最终命令退出码为 0。

- python -B scripts/studio_segment_52.py --mode professional --image INPUT --output OUTPUT，LIVE2D_MODELS_DIR 指向 research-models
- python -B ../acceptance/align030.py 和 python -B ../acceptance/deliver030.py，证据见 align030.log、deliver030.log 和 deliver030/01 至 04
- cargo test --manifest-path native/studio/Cargo.toml --offline --locked，174 通过，4 忽略。设置 STUDIO_LAYER_SAMPLES 为 aligned030 绝对路径，追加 verify_generated_characters -- --ignored --nocapture，专项 1 通过。详见 native-030-full.log 和 characters030.log
- cargo build --manifest-path native/studio/Cargo.toml --release --offline --locked，详见 native-030-build.log
- python -B -m pytest -q，729 通过，1 条 pygame 弃用警告。另测 drivers/live2d_runtime，37 通过。详见 python-030final-full.log 和 python-030final-full-runtime.log
- git diff --check

## B 与 C 仍需复核

长裙右腿的可见区域收窄，保留整腿连续弯曲。覆盖检查无法判定每个发丝或衣物的语义准确性。尚未验证高清原稿、持续跳舞时的接缝和外部播放器长时表现。原生控制网编辑烘入工程顶点和关键形态，批量导出使用共享初始网格和原有 Cubism 变形器链，未实现编辑后双向同步。兼容模式、外部 ONNX 入口仍保留。未重制安装包。
