# Pygmalion Studio 原生工作台

原生工作台使用 egui、winit 和 OpenGL 在系统窗口中绘制界面。导入的图片和权重由同一 Rust 进程读取，后台线程通过 ONNX Runtime CPU 执行分层。界面接收任务结果、选择图层并导出 PNG。目前使用独立入口 `native/studio`，现有安装包发布流程仍指向旧工作台。

## 运行

准备 Rust 1.92+、ONNX Runtime 1.31+ 的共享库，以及一份分层模型清单和权重。在仓库根目录运行：

```sh
cargo run --locked --manifest-path native/studio/Cargo.toml
```

1. 打开 PNG、JPEG 或 WebP 立绘，并选择分层模型的 `model.json`。
2. 在左栏「ONNX Runtime」选择运行时库。也可以提前设置 `ORT_DYLIB_PATH`，或者把标准文件名的共享库放在程序同目录。切换已加载的运行时库需要重启应用。
3. 点击「开始分层」，在左栏选择部件查看对应图层。
4. 点击「导出 PNG」，选择已有目录。每次导出生成新的子目录，包含透明 PNG 和标注画布尺寸、部件名、文件名的 `layers.json`。

Windows 和 macOS 使用系统文件对话框。Linux 工作台提供路径输入框，可在缺少系统文件选择服务的桌面环境中使用。中文界面使用系统的微软雅黑、Noto Sans CJK 或苹方字体。

命令行适合对实际模型和样例做回归，和界面调用相同的 Rust 推理与导出函数：

```sh
cargo run --locked --manifest-path native/studio/Cargo.toml -- \
  --segment input.png models/custom/example/model.json /path/to/libonnxruntime.so /path/to/output
```

「打开已保存图层」可读取此前导出的 `layers.json` 并恢复图层顺序与像素。打开结果后可导出 PNG 或分层 PSD。PSD 保存部件名和透明图层。

「文件 → 导入 PNG 图层目录」按文件名顺序读取同尺寸 PNG。右栏可调整选中层的显隐、不透明度与层序，并撤销或重做。PNG 层组将属性保存在 layers.json，PSD 将属性写入图层记录。

## 支持的模型契约

采用既有 `model.json` 1.0 分层契约。模型输入为单张 float32 NCHW 图像，支持灰度、RGB、BGR 和清单中的归一化参数。输出支持 float32 多通道遮罩，也支持由整数或 float32 张量表示的单通道标签图。多输出模型应指定 `output.name`。应用按坐标将遮罩还原到原画布，保留立绘原有透明度。

验证使用仓库外生成的 Identity 和 ArgMax ONNX 测试图。它们用于确认张量和像素处理，人物部件识别质量需使用实际训练权重测量。运行时绑定 `ort` 的许可证为 MIT 或 Apache-2.0。ONNX Runtime 由部署环境提供，测试使用 MIT 版 ONNX Runtime 1.32.0。

## 迁移边界

旧版逐项功能和目标 UI 分布见 [功能迁移清单](NATIVE_MIGRATION.md)。

| 阶段 | 替换内容 | 验收 |
|---|---|---|
| 原生分层 | 原生窗口、图片导入、分层模型推理、图层预览与透明 PNG 导出 | 测试模型的每张 PNG 回读匹配；原生窗口操作与错误反馈；真实训练权重单独验收 |
| 本地项目与任务 | 将作品、持久化任务、设置和图层编辑迁入 Rust；提供旧项目导入 | 原数据只读导入，新项目独立写入；中断、重启和重复导入都能恢复 |
| Live2D 交付 | 迁移分层合成、PSD、绑定、moc3、动作预览与打包 | 按原尺寸和层序回读 PSD，在 Cubism Core 和 VTube Studio 中验收样例 |
| 生图与发布 | 根据批准的模型格式、权重和 GPU 需求接入 Rust 生图及面捕，制作 Windows 原生安装包 | 在全新 Windows 环境安装、离线启动、执行全链路并验证卸载 |

## 验收范围

Linux 原生工作台通过 8 项 Rust 测试。Windows x64 使用
`cargo check --locked --offline --target x86_64-pc-windows-gnullvm`
验证了包括托盘在内的代码。官方 Cubism Core 实机渲染与 Windows 托盘交互仍需目标机器点验。

建模的绑定编辑器可以在网格画布拖拽顶点，并为单轴参数保存关键形状。
动画时间轴向 Cubism 预览发送参数，桌宠使用独立 Windows 驱动。
桌宠播放成功时，关闭工作台可以隐藏到系统托盘。托盘可恢复工作台、停止桌宠或退出应用。
