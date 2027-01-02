# 制作和播放工具对照

这份对照回答工具能否接续同一项制作工作。依据为官方说明及本地样例，未对商业软件进行统一硬件上的性能排名。

| 用户操作 | 可核查的外部基准 | 本次 Studio 行为与差距 |
|---|---|---|
| 自动布点后改肘部 | [Cubism 自动网格](https://docs.live2d.com/en/cubism-editor-manual/mesh-edit/)与 [Spine 权重工具](https://en.esotericsoftware.com/spine-weights)分别提供网格生成和顶点影响调整的参照 | 原生工程保存网格、纹理坐标、驱动分组和关键形态。当前 47 层工程能够回读，抬手后仍有肘部拉伸。尚未验证与 Spine 的逐顶点权重往返 |
| 转头时让挂饰自然跟随 | [Cubism 物理](https://docs.live2d.com/en/cubism-editor-manual/physics-operation/) | 可观察输入和解算值。原公皮在 180 帧中的恒定曲线与有效运动已区分，所有物理链的等效性仍缺证据 |
| 把模型交给主播 | [Cubism 运行资料](https://docs.live2d.com/en/cubism-editor-manual/export-moc3-motion3-files/)及 [VTube Studio API](https://github.com/DenchiSoft/VTubeStudio) | 已用本地 Core 离屏播放现成模型。新创作物以原生工程及分层 PSD 交付。没有验证新编译模型已在 VTube Studio 内完成追踪 |
| 从一张图形成可修改角色 | 比较单张图层归属、隐藏区和实动结果 | 本次单图自动得到 46 层，动作防露缝版 47 层。另有画师 PSD 辅助的 51 层版本。手腕和领口得到改善，尾耳独立性和隐藏结构离画师分层还有差距 |

评审顺序为图层可编辑、实际驱动、边缘稳定、宿主兼容和合法发布。前一个环节通过不能代替后一个环节。
