# AUD-017 角色舞蹈的离线逐帧渲染

## 状态与边界

- A 在当前 Windows 工作树实测。新增 `--render-motion` 入口，从实际分层 PNG 和可编辑 `.motion3.json` 生成透明 PNG 序列与逐帧审计 JSON。该入口调用工作台现有参数混合器、网格变形和 XPBD 物理。
- A 在三个既有本地角色上完成短片实测。Nova、Lucy、Kenney-female 各渲染 42 帧，独立回读总计 126 帧。每个角色均有 42 个不同的 RGBA 帧，41 次有效画面变化。
- A 输出采用全片固定视口。先遍历动作求保守网格包围框，再统一取景，保持方形像素。三个角色的全部帧均未接触输出边缘，网格翻转计数均为零。
- A 新增 5 项单元测试，覆盖半开时间区间、采样上限、透明边界、未知参数、重复参数、旧输出保护，以及两次实际纹理渲染的像素一致性。
- C 动作视觉质量仍有缺口。自动分层中的手部离散碎片、错归属和部分关节接缝会在驱动时放大。当前视频骨骼角度和角色原画静止姿态之间仍缺少完整的角色级校准。本轮数值通过无法证明自然动作已达到参考视频水平。
- B 当前范围验证的是软件渲染入口。安装包、Cubism 和 VTube Studio 的真实宿主签收需单独记录。

## 实现约束

入口最多处理 600 秒、1–240 FPS 的动作。离线验证每次最多保存 240 帧，超出时在整个时间范围均匀取样，报告明确写入 `subsampled`、`source_frame_count` 和 `source_frame`。这项上限用于有界验证，不能据此声称长片逐帧完整导出。

输出长边最多 768 像素，不放大低分辨率素材。关闭自动示范动作与待机呼吸眨眼，保留动作输入及真实物理响应。两遍渲染复用已保存的参数和物理状态，避免取景测量改变最终动作。原有 `render_software_frame` 默认视口保持不变。

目标目录必须不存在或为空。渲染前和发布前均检查，失败不覆盖已有文件。临时目录与结果位于同一父目录，全部图片和报告成功后才发布。

报告保留输入参数、解析后的完整参数、图层绑定、网格数量、翻转数量、物理链数量、实际透明像素边界、画面变化像素数、超出原始画布的网格范围及单帧耗时。所有产物均无音频，不访问网络。

## 可复核命令

在仓库根目录执行以下命令，三种角色分别替换图层路径和独立输出目录。

    cargo build --offline --locked --manifest-path native/studio/Cargo.toml -j 2
    native/studio/target/debug/pygmalion-studio.exe --render-motion ../acceptance/segmentation-pro-gpu/Nova/layers.json ../acceptance/dance/dance-live.motion3.json ../acceptance/dance/render-psd1
    native/studio/target/debug/pygmalion-studio.exe --render-motion ../acceptance/segmentation-pro-gpu/Lucy/layers.json ../acceptance/dance/dance-live.motion3.json ../acceptance/dance/render-Lucy-v1
    native/studio/target/debug/pygmalion-studio.exe --render-motion ../acceptance/segmentation-pro-gpu/Kenney-female/layers.json ../acceptance/dance/dance-live.motion3.json ../acceptance/dance/render-Kenney-v1
    cargo test --offline --locked --manifest-path native/studio/Cargo.toml -j 2 performance_export::tests -- --nocapture

上述构建、三次渲染和新增 5 项测试均以退出码 0 完成。舞蹈输入与来源的提取验证见 AUD-014。输入为本地 4.2 秒、10 FPS 的真人舞蹈短片所提取的 27 条参数轨道，人体有效观测为 42/42 帧，面部为 38/42 帧。

| 角色 | 实际分层数 | 输出尺寸 | 三角形范围 | 活跃物理链 | 最大软件渲染耗时 |
| --- | --- | --- | --- | --- | --- |
| Nova | 42 | 474×768 | 5452–5786 | 9 | 39.16 ms |
| Lucy | 41 | 504×768 | 5240–5622 | 9 | 46.42 ms |
| Kenney-female | 37 | 220×282 | 5074–5326 | 9 | 19.14 ms |

以上耗时仅对应本次开发构建的软件渲染部分，包含加载与 PNG 编码的总时长分别约为 15.15 秒、16.62 秒和 2.82 秒，不构成实时帧率承诺。三个输出目录下均有 `motion_render_report.json` 及 `frame_0000.png` 至 `frame_0041.png`。

独立 Pillow 与 NumPy 回读确认各帧实际 RGBA 模式、尺寸、透明边界、非透明像素计数、相邻帧不同像素数、有限参数值与帧时间均与 JSON 一致。原始输入和角色图仅位于本地验收目录，未加入 Git。

## 视觉产物与未通过项目

本地 `../acceptance/dance/three-style-dance-v1-silent.mp4` 为三种角色并列播放的 960×800、10 FPS、42 帧无声预览。OpenCV 完整解码 42 帧，MP4 容器 handler 回读仅有 `vide`。该视频由实际渲染 PNG 合成，未加入音乐或原片音轨。系统 FFmpeg 的 WinGet 链接指向缺失文件，本轮使用已有 OpenCV 编码能力生成该预览。

三张联系表分别位于验收目录中的 `render-psd1_contact.png`、`render-Lucy-v1_contact.png` 和 `render-Kenney-v1_contact.png`。人工检查能看到抬臂、屈肘、腿部姿态、髋部移动、头部与表情变化，同时可见接缝、错位碎片和局部遮挡问题。

以 Nova 为例，当前 hand_L 的 alpha 中存在位于上臂区域的离散组件。整体按手部绑定会使这些组件跟随手部移动。此类输入归属问题仍需在分层或组件绑定中处理。当前数值审计没有将接缝自然度转化为可靠自动评分，不应仅凭零翻转和零裁切签收最终视觉质量。

## 完整回归的独立结果

首次完整命令 `cargo test --offline --locked --manifest-path native/studio/Cargo.toml -j 2 -- --test-threads=1` 得到 99 通过、1 失败，退出码 101。失败项为既有的 `api::tests::middleware_injects_cookie_and_origin_for_matching_origin_only`，Windows 返回本机连接中止 10053。日志位于 `../acceptance/dance/performance-full-test.log`。随后单独重跑该项得到 1/1 通过，退出码 0。本轮没有修改 API 代码，该项仍存在一次偶发失败记录。

第二轮在接入工程包导出入口后发现输出检查顺序回归，保护性测试失败，原文件保持完整。已在两个公共导出入口补齐预检查，保留发布前复查。第二轮日志为 `../acceptance/dance/performance-full-test-retry.log`。

修复后同一完整命令得到 100/100 通过，退出码 0，运行 1.46 秒。最终日志为 `../acceptance/dance/performance-full-test-final.log`。此结果仅对应当前源码与本机测试范围。
