# Pygmalion Studio 项目现状

2026-12-30。工作树 `codex/studio-lifecycle` 的 HEAD 为 784bc55。本地 main 与本次获取的 origin/main 均为 ceea034。装配包含开发工作树增量和主分支视频面捕相关代码，保留既有未提交成果。未推送或公开分发。

## 可以直接检查的成果

- [0.10.18 本机复验](028_RELEASE_01018.md)。四张原图共 178 层，五个工程 1,050 帧逐帧核验。修复交叉袖口关节证据、远景眼睛和面捕结束清理。独立 SD 1.5 测试仍失败。见 [安装目录](../../dist/installer/0.10.18/) 和 [样例索引](../../../acceptance/Samples-0.10.17/查看效果.html)。

- [0.10.16 本机版本与验收](027_RELEASE_01016.md)。专业批量生产已接入精细分层和条件衬底，闭眼和双眉按真实图像做了校正，绑定和物理修改应用到默认流程。四图实跑得到 37、50、39、47 层。Nova 待人工复核，其他三图仍缺关键部件。见 [Windows 安装目录](../../dist/installer/0.10.16/) 和 [本机样例](../../../acceptance/Samples-0.10.16/)。

- [49 层模型复测与操作入口](026_RELEASE_01015.md)。画师 PSD 辅助定位双眉，四个部件逐项驱动，副本校准物理后打包再导入。预览 ZIP、PSD 和 19 秒回放均保留在本机。该副本的调整没有写入默认批量配置。

- [修订安装包与报告](026_RELEASE_01015.md)。0.10.15 在既有 Windows 工作台内新增分卷入口、运动防露缝模式、八形态口型拟合和时间轴补帧。独立的旧分层清单也可通过配套程序生成新副本。
- [角色参考](REFERENCE_MODEL_ANALYSIS.md) 和 [视频参考](REFERENCE_VIDEO_ANALYSIS.md)。区分画师创作素材、原有 Core 模型、扁平立绘自动结果和 PSD 辅助结果。
- [同帧对照](REFERENCE_EFFECT_COMPARISON.md)、[实验](ALGORITHM_EXPERIMENTS.md) 和 [性能](PERFORMANCE_BENCHMARK.md)。相同轨道下比较实际像素，保留静态良好但动作仍有缺口的案例。
- [操作入口](PRODUCT_EXPERIENCE_REPORT.md)、[核心代码](CORE_TECHNOLOGY_MAP.md) 与 [自主实现](SELF_DEVELOPED_ALGORITHMS.md)。没有更换现有工程框架。
- [外部资料](EXTERNAL_RESOURCE_CATALOG.md)、[技术研究](TECH_RESEARCH_REPORT.md) 与 [工具对照](COMPETITOR_ANALYSIS.md)。
- [质量方法](LIVE2D_QUALITY_BENCHMARK.md)、[差距](QUALITY_GAP_ANALYSIS.md)、[发布准备情况](RELEASE_READINESS_REPORT.md)、[依赖](DEPENDENCY_AUDIT.md) 和 [第三方许可](THIRD_PARTY_LICENSES.md)。

## 证据范围

A 为已在所述输入、程序和输出上复核，B 为已实现但仍缺完整验收，C 为存在明确缺口，D 为未实现，UNVERIFIED 为当前没有足够证据。历史 [436 项台账](023_REQUIREMENTS_STATUS.md) 保留原评审时点的计数。此次只更新有可复现实验的具体范围，未把多项局部通过换算成产品完成百分比。

为避免混淆，安装器和示例分开。相对路径 `../acceptance` 以仓库根目录为起点，记录用户私人模型和测量数据，仅限本机。R 表示修订装配，安装程序外显版本仍为 0.10.15。
