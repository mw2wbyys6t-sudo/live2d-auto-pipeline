# 全身融合与两级控制网验收

2026-12-31，Windows x64，Python 3.14，CPU，原生 Studio 0.10.18 本地增量构建。保留旧模式和项目格式。

## A 已实测

单图 auto 与批量 professional 共享 SelfSplit 和 Anime Body 融合、眉毛和关节恢复、细分及补画步骤。符合上衣和腰带条件时增加衬底，批量适配器复用已校验的结果。auto 在模型不可用时仍可降级，professional 要求 AI 成功。第一次测试缺少权重，第二次并行测试触发提交内存保护，均未将降级样本计为 AI 成功。改用本地 research-models 权重串行运行。

输入来自 Samples-0.10.17/Projects 的 preview.png，非原始高清立绘。第一张使用 auto，其余三张使用 professional。图层可见 alpha 并集对源 alpha > 8 的漏空像素分别为 0、0、0、0。该指标不判断像素属于哪个部件。

|样本|图层|原生网格|逐层试移成功|顶点|
|---|---:|---:|---:|---:|
|Kenney|26|26|26|32725|
|Nova|40|40|40|45811|
|Lucy|35|35|35|40331|
|参考立绘|36|36|36|35510|

每层按三角形扫描纹理像素中心，检查 alpha > 0 全覆盖。额外合成测试检查全身拖动、部件隔离、纹理坐标、关键形态、翻面拦截及软件渲染像素变化。控制网以画布坐标计算，松开时双线性分配位移，写入网格及所有关键形态。原有面部九点和实时骨骼驱动保留。

下列命令最终退出码均为 0。证据位于工程外 ../acceptance 下的 python-029c-full*.log、native-029-*.log、characters029.log、run029retry 和 coverage029.png。

- python -B scripts/studio_segment_52.py --image INPUT --output OUTPUT --mode auto 或 professional
- python -B -m pytest -q，726 通过，1 条 pygame 弃用警告。早期并行测试发生进程超时，串行复测通过。
- python -B -m pytest -q drivers/live2d_runtime，37 通过
- cargo test --manifest-path native/studio/Cargo.toml --offline --locked，172 通过，4 忽略
- 设置 STUDIO_LAYER_SAMPLES 为 run029retry 的绝对路径，追加 verify_generated_characters -- --ignored --nocapture，专项 1 通过
- cargo build --manifest-path native/studio/Cargo.toml --release --offline --locked

## B 已实现，待交互验收

绑定面板提供全身和当前部件控制网。未实测鼠标交互及安装包。批量构建复用骨骼归属并为遗漏的前景网格增加旋转父级，记录 fallback_binding_layers。未做本轮完整 Cubism 导出回放。

## C 限制

Kenney 与长裙参考图右腿仍为 leg_R。覆盖、控制点响应均不能证明每个关节已经独立拆分或极端动作合格。批量导出和原生编辑器仍使用各自的三角化及驱动实现。外部 ONNX 和兼容模式仍为独立可选入口。
