# AUD-014 本地舞蹈视频到可编辑动作

验证范围是当前 Windows 工作树的离线 CPU 入口。该审计不上传视频、权重或角色图，也不输出音频。

## 状态

- A 已实现且有本地短片验证。scripts/studio_video_retarget.py 通过 MediaPipe Tasks 的 PoseLandmarker 与 FaceLandmarker（CPU delegate）提取人体、四肢、髋部位移、头部姿态和表情，再写入标准 .motion3.json。视频总帧数会均匀采样，无法静默截断开头或覆盖输入文件。
- A 已实现且有单元测试验证。native/studio/src/param_mixer.rs 接受 ParamLegLA/RA/LB/RB、ParamMoveX/Y 和 ParamCheekPuff，旧快照字段使用默认值。动作参数范围与标准动作曲线保持一致。
- B 已实现待完整宿主验证。live_preview.rs 对上下肢使用测量到的髋、膝、踝、肩、肘锚点做两骨骼 FK。画布宽高比在旋转前校正，腿部、脚部和袖口图层拥有独立分类。骨架叠加层显示变形后的关节。
- B 已实现待宿主验证。时间轴关键帧表和曲线图支持拖动修改、插入和删除。Bezier 插入使用 de Casteljau 分割，删除时合并为近似 Bezier，轨道插值菜单可在线性、Bezier、阶跃和反阶跃间切换。保存时重算点数元数据。

## 可复核命令与结果

使用内置 Python 运行时 ..\validation-013\full-bundle\python\python.exe，MediaPipe 0.10.31，OpenCV 5.1.0，CUDA_VISIBLE_DEVICES=-1，OMP_NUM_THREADS=1，LIVE2D_MODELS_DIR=..\acceptance\dance\models。模型文件仅从已有本地验证包复制为 pose_landmarker.task 和 face_landmarker.task，没有提交模型。

PowerShell 命令

    $env:LIVE2D_MODELS_DIR=(Resolve-Path ..\acceptance\dance\models).Path
    & ..\validation-013\full-bundle\python\python.exe scripts/studio_video_retarget.py --video ..\..\..\2026-12-24\live2d-live2d-ai-l-ive2d\work\dance-live.mp4 --out ..\acceptance\dance\dance-live-recheck.motion3.json

退出码为 0。dance-live.mp4 是 600×338、10 FPS、42 帧的本地短片，人体 42/42 帧，面部 38/42 帧，得到 27 条轨道、877 个压缩关键帧，时长 4.2 秒。 参数实际范围包括头部 X -23.67..15.10°、头部 Y -10.28..11.32°、左臂 -11.98..47.04°、右臂 -126.43..37.33°、左腿 -9.76..90°、右腿 -12.13..90°、髋部 MoveX -0.09..0.14、MoveY -0.02..0.69。human-test.mp4 得到人体 38/38 帧，面部 0/38 帧，保留 16 条身体轨道并明确报告“微表情不可用”。pose-probe.mp4 没有连续人物，退出码为 1，未写动作文件。

Rust 曲线单元测试命令如下。

    cargo test --manifest-path native/studio/Cargo.toml --offline motion::tests -- --test-threads=1

退出码为 0，5/5 测试通过。cargo check --manifest-path native/studio/Cargo.toml --offline 以退出码 0 完成。retouch.rs API 同步后，全量 cargo test --manifest-path native/studio/Cargo.toml --offline -- --test-threads=1 以退出码 0 完成，95/95 测试通过。该结果仍不等于安装包、Cubism 或 VTube Studio 宿主验收。

## 已知局限

Face Landmarker 对极小脸、侧脸和遮挡可能返回缺失帧，脚本会把短缺口插值、长缺口渐隐到中性，并在报告中保留计数。舞蹈视频只有 42 帧，无法代表长发、宽裙、极端转身或完整舞蹈编排。未在 Cubism、VTube Studio 或真实 PSD 角色宿主完成本轮人工视觉签收。当前模型文件来自本地验证包，重新分发前需按模型许可证核对来源和用途。
