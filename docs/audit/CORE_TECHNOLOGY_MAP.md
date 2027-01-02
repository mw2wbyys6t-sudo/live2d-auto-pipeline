# 0.10.15 主要数据流与故障定位

代码链接相对仓库内本文件。按入口定位修改，沿用现有原生工作台、Go 计算服务和 Python 模块。

| 环节 | 入口和责任 | 检查输出与失败信号 |
|---|---|---|
| 导入立绘和已拆分图 | [工作台](../../native/studio/src/main.rs) 识别路径，[分层桥](../../native/studio/src/inference.rs) 启动本地解释器或读取清单 | 图层 ID、尺寸、证据字段和相对文件名。尺寸或目录越界时中止 |
| 原有模型分卷 | [模型导入](../../native/studio/src/legacy_projects.rs) 顺序拼接，[本地服务](../../api/services/cubism_import.go) 处理原包，[运行时副本](../../drivers/live2d_runtime/import_package.py) 核对引用 | 对照合并摘要、资源数和 Core 结果。导入与实际渲染分开 |
| 拆分 | [专业分层](../../scripts/studio_segment_52.py) 调用语义分析、[部件拆分](../../core/segment_engine/part_split.py)、[衣物边界](../../core/segment_engine/garment_edges.py) | 像素归属、袖口接触、首轮补图和需复核标识 |
| 可动边缘 | [衣物及后发补全](../../scripts/studio_cloth_lining.py) 在层级和角色关系生成前处理 | 新衬底和隐藏发束只在合成回读一致时输出。缺独立腰带显式提示 |
| 生成式选区 | [本地补画请求](../../api/services/patch_layer.go) 调用 [候选评估](../../core/segment_engine/local_patch.py) 和 [扩散推理](../../core/segment_engine/sd15_inpaint.py) | 评估原始和调色候选，安全门、选区外校验和 JSON 传输均需要通过 |
| 自动绑定 | [原生绘制](../../native/studio/src/live_preview.rs)、[口型几何](../../native/studio/src/live_preview/mouth_fit.rs) 及 [绑定编辑器](../../native/studio/src/rig.rs) | 三角形方向、纹理坐标、驱动分组和八个张嘴形态。旧文档优先 |
| 动作 | [真人视频提取](../../scripts/studio_video_retarget.py) 到 [动画编辑器](../../native/studio/src/motion.rs) 与 [补帧](../../native/studio/src/motion/smoothing.rs) | 动作文件、可编辑曲线、原点保留、相机范围、实际变化帧和隔离通道 |
| 工程交付 | [工程读写](../../native/studio/src/project.rs)、[原生包](../../native/studio/src/model_pack.rs)、[PSD](../../native/studio/src/psd.rs) | 移走种子目录再读回，核对文件、可见像素、透明度、动作和逐帧摘要 |
| 打包 | [装配脚本](../../scripts/build_desktop_bundle.py)、[发布清单](../../scripts/release_policy.py)、[安装器](../../desktop/studio-preview.iss) | 版本、源码摘要、模型白名单、安装前后逐文件摘要与受管核心握手 |

依赖和许可另见 [依赖审计](DEPENDENCY_AUDIT.md) 和 [第三方许可](THIRD_PARTY_LICENSES.md)。
