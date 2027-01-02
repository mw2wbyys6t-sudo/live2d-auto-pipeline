# 031 工作台流程验收

2026-12-31，Windows x64，Python 3.14，Rust 原生工作台 0.10.12。基线 feat/spatial-floating-atelier @ a06ca3f。保留原有未跟踪 v/。本轮未推送、未打安装包。证据根目录为 ../acceptance/，使用本地资源，HF_HUB_OFFLINE=1、TRANSFORMERS_OFFLINE=1、NUMBA_DISABLE_JIT=1。

## 验证范围

- A 单图构建和原生回读。第一次 Nona 构建未通过运行时物理响应检查，见 atelier031-nona。调整物理配置并接入原生 physics3 求解器复测。atelier031-final/build_deploy_report.json 记录 38 层、38 网格、3956 顶点、5439 三角形、23 变形器、49 参数、28 表情。模型在 model/Nona.model3.json 和 model/Nona.moc3。Core 一致性、运行时就绪、UV 和动作检查通过。原生测试重新读入 38 层。
- A 原生预览数值稳定性。atelier031-cheek/audit_25d_report.json 的 42 帧无翻转三角形，3600 帧 XPBD 无 NaN 节点。回读 rest.png 和三组转头 PNG。compare.png 上排为原预览，下排加入发根联动与脸侧后发补色。补色仅用于缓存，不写入导出模型。与仅有发根联动的 atelier031-hair/rest.png 相比，正面 RGB 最大通道差 11，2 个像素差值超过 10。
- B 工作台交互。分层检测与构建共用位移设置，隔离各轮输出，拒绝过期结果。绑定页可定位真实网格与质量问题。动画页按实际关键帧跳转。面捕校验输入时效，录制十轨。桌宠按模型管理，阻止失败构建自动部署。批量页去重并验证输入。未逐项点击桌面界面，未实测摄像头、桌宠宿主、PSD 往返与批量服务。
- C 视觉质量。16 px 位移露底率 10.17%，重组 31.08 dB。极端转头仍有耳侧纹理重复、领口色块和局部接缝。单样本结果不能外推到复杂长发或舞蹈。
- D 视频逐帧面捕。视频目前转交动画页进行运动估计。

## 执行记录

以下命令在仓库根目录执行，退出码均为 0。原生程序 BIN 为 native/studio/target/release/pygmalion-studio.exe。

|命令|结果或日志|
|---|---|
|python -B scripts/studio_build_deploy.py build --input docs/assets/demos/nona_input.png --out ../acceptance/atelier031-final --name Nona --peel-shift 16|final031.log|
|python -B -m pytest -q --basetemp=$base|python-031final-full.log，498 通过，1 条警告|
|python -B -m pytest -q drivers/live2d_runtime --basetemp="$base-runtime"|python-031final-full-runtime.log，34 通过|
|cargo test --manifest-path native/studio/Cargo.toml --locked --offline|native031.log，110 通过，1 项需指定真实报告|
|设置 STUDIO_BUILD_REPORT 为上述报告绝对路径，再在上一命令追加 generated_report_and_layers -- --ignored|read031.log，1 通过|
|cargo build --manifest-path native/studio/Cargo.toml --release --locked --offline|build031.log|
|BIN --audit-25d ../acceptance/atelier031-final/layers/layers.json ../acceptance/atelier031-cheek|原生离屏渲染，独立于 Cubism 宿主|
|python -B scripts/check_native_redlines.py 与 git diff --check|通过|

Python 回归在最后两项原生头发预览修改之前完成。最后版本重新执行 Rust 测试、报告回读、Release 编译及预览验证。
