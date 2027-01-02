# 外部技术资料目录

2026-12-30。以下为本次增量研究实际访问的原始资料。网页服务出现 502 后直接核对官方站点，九个地址正常返回。网址、标题、跳转和内容定位保存在本机 `../acceptance/external-025.json`。没有引入站外角色、权重或音频。

| 资料 | 用途和本次关注点 |
|---|---|
| [Live2D 自动布点](https://docs.live2d.com/en/cubism-editor-manual/mesh-edit/) | 自动网格之后保留人工拓扑编辑和局部密度复核 |
| [Live2D 物理](https://docs.live2d.com/en/cubism-editor-manual/physics-operation/) | 区分施加的输入与实际输出，核对覆盖和滞后 |
| [Live2D 嵌入式数据导出](https://docs.live2d.com/en/cubism-editor-manual/export-moc3-motion3-files/) | 将官方数据导出、原生工程和宿主实播分列验收 |
| [Spine 顶点权重](https://en.esotericsoftware.com/spine-weights) | 对照绑定和细调过程，检查肘部相邻材质共同运动 |
| [VTube Studio API](https://github.com/DenchiSoft/VTubeStudio) | 核对参数输入、表情及模型物理状态的边界，未用此文档代替宿主实测 |
| [MediaPipe 人体](https://developers.google.com/edge/mediapipe/solutions/vision/pose_landmarker) | 带时间戳的人体关键点，作为动作提取输入 |
| [MediaPipe 面部](https://developers.google.com/edge/mediapipe/solutions/vision/face_landmarker) | 面部检测和表情信息，面部缺帧与身体缺帧分开记录 |
| [LaMa 原项目](https://github.com/advimman/lama) | 学习式图像补全与本机推理路径的关系，模型来源与权利另查 |
| [SciPy 保形分段三次插值](https://docs.scipy.org/doc/scipy/reference/generated/scipy.interpolate.PchipInterpolator.html) | 单调区间不超出端点范围，原始关键帧必须保留 |

历史链接失效、未读取的网页和无法实测的宿主不列为成功证据。本轮另一次尝试的 warpdeformer 页面返回 404，未用于判断。后续更新时先核对原链接、产品版本和许可，再用相同输入运行一次旧版和一次候选版，保留两个版本的图像和失败日志。没有开启无人值守的联网或上传任务。
