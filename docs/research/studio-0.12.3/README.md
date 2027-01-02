# Pygmalion Studio 0.12.3 研发归档

本分支从 `feat/spatial-floating-atelier` 的 `a06ca3f` 建立。最新应用源码在仓库根目录。旧版技术方案保存在 [history](history) 目录，便于单独复查。这里没有发布安装程序。

## 当前实现

| 方向 | 源码入口 | 实测与限制 |
| --- | --- | --- |
| 原生工作台、素材生成和局部编辑 | [界面](../../../native/studio/src/ui_workspace.rs) · [生成服务](../../../core/image_gen) | [生成与编辑](../../audit/036_ART.md) |
| 部件拆分、遮挡补画、前景 | [分层引擎](../../../core/segment_engine) · [制作入口](../../../scripts/studio_segment_52.py) | [袖口](../../audit/036_SLEEVE.md) · [来源核对](../../audit/036_PROVENANCE.md) |
| 全身与部件绑定、网格、物理 | [绑定](../../../live2d_builder/studio_bindings.py) · [网格](../../../live2d_builder/mesh) · [物理](../../../live2d_builder/physics) | [舞步与接缝](../../audit/035_DANCE.md) · [手臂](../../audit/036_ARM.md) |
| 动作、预览、桌宠、口型 | [原生预览](../../../native/studio/src/live_preview) · [桌宠](../../../drivers/desktop_pet) · [语音](../../../llm_bridge/tts) | [口型与语音](../../audit/037_VOICE.md) |
| 构建、安装与更新 | [构建](../../../scripts/build_desktop_bundle.py) · [安装脚本](../../../desktop/studio-preview.iss) · [更新](../../../native/studio/src/updates.rs) | [0.12.3 验收记录](../../audit/037_STUDIO.md) |

[完整审计目录](../../audit) 包含各期的算法实验、交付记录和失败案例。[专题笔记](notes) 保留了 20 份补画、舞蹈、PSD、分层和运行库验证记录。每份记录针对其当时的版本，文中本地工作目录、模型、日志或录屏路径只用于追溯。

## 实测图与数据

[首页](images/home.png) · [素材工作区](images/create.jpg) · [全部图片](images) · [Nona 输入图](../../assets/demos/nona_input.png)

### 分层与头部

[初始分层](images/segmentation-base.png) · [语义分层](images/segmentation-semantic.png) · [实验版](images/segmentation-v1.png) · [头部分区](images/head-analysis.png) · [031 阶段转头对照](images/031-hair-compare.png)

![Nona 部件实验图](images/segmentation-detail.png)

[分层测量](measurements/layer-cohorts.json) 按实验批次保留缺失部件、网格翻面、重组质量和揭层空洞率等字段。未采集的字段保留为空或缺省。Atlas 的 mix6 揭层最大空洞率为 12.27%。Courier 和 Mender 仍缺少独立的双侧手臂与手部驱动。

### 动作与口型

[全身旋转实验](images/motion-rotation.png) · [姿态矩阵](images/pose-matrix.jpg) · [原生舞步](images/native-steps.png) · [原始口线](images/mouth-source.png)

![口型控制实测](images/mouth-probe.png)

同一取景下的前后对照见第 [38](images/frame-038.png)、[56](images/frame-056.png)、[103](images/frame-103.png)、[301](images/frame-301.png)、[479](images/frame-479.png) 帧。[动作消融记录](measurements/motion-ablation.json) 另列各组测量。仅全身旋转的 body 组有 111 帧超过分离阈值。共享旋转后的 currentRelease、currentNeg、currentPos 三组各检查 612 帧，均无大块分离。小块孤立像素仍存在。统计适用于该案例和验收阈值。

## 如何复查旧算法

[实验脚本](experiments) 按原始批次组织，包含局部验证工具、诊断脚本和工程回读测试。部分脚本依赖特定版本、模型、图层工程和原目录结构，会向实验目录写文件。请使用独立工作目录和已获授权的样本。当前产品测试位于根目录的 core、live2d_builder、scripts、tests 和 native 下。

两份补丁只保存历史代码，相关审计文档已单独放入 [审计目录](../../audit)。第一份对应 014 至 028 阶段，与先前分支的 `a802758` 对应。第二份补入 029 至 030 的全身网格、变形保护和相关测试。以下命令适用于含基线历史的完整克隆，在仓库根目录用 Git Bash 执行，另行检出旧版代码。

```sh
git worktree add --detach ../studio-history 784bc554f4956ff1f4d6eb5871308098638e70a4
here="$PWD/docs/research/studio-0.12.3/history"
git -C ../studio-history apply --index "$here/014-028.patch"
git -C ../studio-history apply --index "$here/029-030.patch"
```

还原说明见 [归档核验记录](../../audit/038_SOURCE_ARCHIVE.md)。私有样本、第三方模型包、权重、密钥、个人配置和软件安装文件均未随这批材料分发。
