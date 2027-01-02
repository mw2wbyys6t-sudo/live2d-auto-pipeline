# 0.12.3 补丁收尾与验收边界

基于 feat/spatial-floating-atelier 分支原有未提交工作和本机安装的 0.12.2。原工作树清单见本机 `../acceptance/work37/before-status.txt`。下文 R 表示 `../acceptance/work37`。本轮材料按三份委托原顺序编为 1、2、3，R/requirements.json 逐节登记 117 节及原文件摘要。私人输入、报告、录屏和打包目录保留在仓库外。

## 旧工程动作分离 · A 限定样本

2027-01-01，Windows x64。原工程为 `../acceptance/layers033/handrig/edited`。R/base/edited-backup 保留 171 个文件，摘要见 R/base/backup.json。仅在副本上复现。使用原 45 层 PNG、studio-bindings.json、相同 Nona 命名与 peel shift 16，调用安装版 Python 和 Cubism 运行库。R/ablation.py、R/rootrig.py 依次调用 studio_build_deploy.py build，选用 --layers 与 --check-motion。所有下列构建返回 0，质量状态另外从报告读取。

| 条件 | 分离帧 / 612 | 观察 |
| --- | ---: | --- |
| 0.12.2 全部编辑 | 111 | 最大离体像素总数 5126，舞步第 38 帧检测到 arm_lower_R |
| 取消全部编辑 | 0 | 排查变量，未用作交付 |
| 仅全身 1.5° | 111 | 故障可复现 |
| 仅部件编辑或鞋网格密度 | 0 | 各自单独运行 |
| 额外启用肩部补全、细碎片修复、两者合用 | 111 | 三组均不能修复 |
| 共享旋转父节点，含全部编辑 | 0 | 原始 1.5°，额外测 −8°、12° 也均为 0 |

旧实现把全身旋转烘进了每个网格的顶点，关节枢轴留在原位置。导出器在世界位移之下增加一个共享旋转，连同关节及没有绑定的图层一次旋转。局部笔触和控制点用逆旋转变回局部坐标，维持中立姿势的屏幕方向。带固定权重的非刚性全身编辑仍沿用局部路径。没有改源画、裁掉手臂或降低动作参数范围。

额外的 12° 案例暴露静止取景的 4 帧上缘裁切。先在宽视野按每 6 帧采样一次并纳入尾帧，共 105 个实际姿态，计算一个固定镜头，再重新载入模型，逐帧复测。三组均只平移镜头，保留原放大倍率。实测 556×720、60 Hz、透明度阈值 128、较大区域阈值 64 像素。R/deployed-rig.log 与 R/ablate/current{Release,Neg,Pos}/build 分别保留三次结果，1836 帧未见大块分离、触边、空帧或静止片段。此口径仍有微小孤立像素，不承诺任意镜头和动作无瑕疵。模型目录另存经校验的取景参数，桌宠按模型文件摘要判断是否采用。

R/record-old.py 和 R/encode-old.py 对旧版及修复版采用完全相同的相机、动作和每帧参数。R/Nona-review.mp4 是实际模型双栏录屏，H.264，无声，解码 612 帧，日志 R/encoded.log。该固定视角下旧版 110 帧达到分离阈值，修复后 0 帧，最大离体像素总数 5126 降至 30。与原始自适应取景相差 1 帧，透明度和像素量化会受亚像素位置影响。视觉上主要是手肘接缝，不能将整个离体区域面积理解为缺失面积。

单元测试 `python -B -m pytest -q live2d_builder/test_studio_bindings.py tests/unit/test_pet_session.py` 首先在本轮工作树通过 20 项。覆盖原工程、非中心枢轴、刚性旋转与局部关键形状、非刚性固定、相机与错误文件回退。真实桌宠行为另行记录。

## 2027-01-02 收尾范围

本轮按用户最新要求冻结新功能。沿用原工程和 0.12.2 发行方式，补丁版本号在 Rust、Python、Go、Inno Setup 同步。原先规划的 0.13 专项没有整体验收。以下文件名均相对于 R，实测角色、私有记录和安装包留在仓库外。

### 分层、绑定与动作

- A 限定案例。按部件高度计算肘部重叠下限，仍要求横向重叠。脸底擦除五官时确保浅色眼白不会被浅发保护逻辑保留。部件分区为空时回退并记录原因。
- A 限定案例。Atlas 的右侧青色碎片全部来自遮挡补画。现在按生成像素的连通区域与可见源像素的接触关系清理，保护可见像素。补画面积与行程记录按剩余透明度重新计算。补画全部被拒绝时不再显示完成。输入和输出证据见 `figures/atlas-mix5`、`figures/atlas-mix6`、`atlas-motion-debug`。同一立绘、相同 612 帧下，出现大块分离的帧从 242 降为 0，最大离体像素总数从 141 降为 1。此项只证明该故障在这些动作中消失。
- C 无人干预的全身制作。R/cohort.py 分别运行 mix6 Atlas Courier 和 mix7 Mender，各自返回 0。三者均能使用 Cubism 运行库。Atlas 39 层、2958 顶点，驱动链齐全，±10 像素揭层最大空洞率 12.27%，超过 12% 限制。Courier 31 层、Mender 29 层，分别为 16.38%、9.64%，均缺双侧上臂、前臂和手的独立驱动。两者各复核 384 帧，仍需人工检查。R/native123-model.log 中 Atlas 自动交付断言失败，R/native123-nona.log 中旧实验绑定的 Nona 也被拦截，均保留原检查条件。
- A 单个安装版全流程。R/upgrade123 的随包解释器和应用执行 `scripts/studio_build_deploy.py build --input docs/assets/demos/nona_input.png --out R/installed123-Nona --name Nona --check-motion`，路径转绝对，退出 0。47 层、3155 顶点、覆盖率 99.98%、重组 36.41 dB、揭层最大 2.02%。全身驱动检查通过，41 个模型引用均存在。实机 612 帧，无大块分离和触边，仍有最多 28 个离体像素。仅验证开合细线，未证明闭嘴原画中不可见的唇齿舌结构准确。R/installed123-Nona.log、R/installed123-Nona/build_deploy_report.json。

### 安装与回归

- 首次运行树缺少 70 项，弃用该树作为交付来源。校验旧版四个安装文件后，使用 `/StudioTest=1` 在 R/upgrade123 解包 0.12.2。核对 29976 项文件零差异。按清单复用其中的依赖，补入已固定摘要的姿态模型。用 `scripts/stage_native_candidate.py` 生成 R/package123，24 项必装导入通过，DirectML 和 CPU 可用，缺少可选 sherpa_onnx。R/baseline-install-122.log、R/check123-before.log、R/stage123.log。
- 旧输出路径不能覆盖，改用 R/rust123 单任务离线 release 构建。Go 按 CI 使用 nomsgpack，从本地依赖归档解到独立缓存，编译时核对 go.sum。首次并行磁盘检查期间 Go 有一条队列超时，原测试未修改，`go -C api test -count=1 -tags nomsgpack -p 1 ./...` 复跑通过 4 包，models 无测试。R/go123-final.log。
- R/sweep123c.log 的 192 项 Python 回归全部通过，覆盖补画、图层来源、旧图层顺序、绑定、模型构建、语音和交付契约。Moss 仅用测试响应及 Windows 数据保护验证，没有付费请求。R/native123-final.log 原生测试 172 项通过，6 项需要外部样本单跑。R/native123-final-model.log 在安装版 Nona 上通过四项，覆盖查看绑定、五组跨步、120 帧舞步、交付状态与重开图层。R/pet123.log 验证真实桌宠进程启动、托盘、重连、纹理更新、隐藏、恢复、正常停止。额外签名测试见最后一节。
- 首次隔离安装回读 29987 项零差异。39 层 Atlas PSD 导回后逐层核对名称、顺序、可见性、透明度及有色像素，均一致。R/check123-after.log 的 42 张姿势没有翻面或非有限节点。首次 R/gui123/ready.png 发现系统浅色事件改变控件，深色画布上标题变黑。最后只修正原生主题选择，保留已校验的运行时和 Python 代码，新增深浅主题反向系统事件回归。R/desktop123-final.log 仍有 6 条未使用代码警告。

### 最终安装包和示例

Windows x64，2027-01-02。发行程序使用 `cargo build -j 1 --release --offline --locked --manifest-path native/studio/Cargo.toml`，目标目录 R/rust123。Inno Setup 6 使用 desktop/studio-preview.iss、LocalFastBuild、StudioBundle 指向 R/package123、StudioShell 指向新编译的程序。R/iscc123-final.log 编译退出 0。使用原本机身份签署更新清单，原生 `publisher_manifest_and_all_inno_slices_are_compatible` 对最终四个文件验签核对通过，见 R/check123-final-signature.log。交付目录 0.12.3（本地文件 `../../../Pygmalion-Studio-0.12.3/`） 的四个文件合计 4,558,176,463 字节，移动后按 SHA256SUMS.txt（本地文件 `../../../Pygmalion-Studio-0.12.3/SHA256SUMS.txt`） 再核对一致。首轮主题修正前的内部构建移到 R/installer123-pretheme，不用于交付。

- A 安装和保留验证。R/finalbaseline123.log、R/finalinstall123.log。用旧安装包和最终包依次向 R/finalupgrade123 执行 `/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /SP- /StudioTest=1`，明确指定隔离安装目录和独立配置目录，均成功，无需重启。R/verify123.py after --final 核对 29,987 项、4,528,243,523 字节和额外主程序、图标、内置更新公钥。主程序 SHA-256 为 `67f11f89d083a6eb8cd27a636c476b6d98ba9527cb6b2737959a6380b956f4fa`。旧工程、PSD、模型与设置共 164 个文件，升级后及回读后都与升级前相同。重导旧 PSD 字节一致，39 层导回，42 个姿态零翻面，3600 步无非有限节点。证据 R/finalprofile123-before.json、R/finalcheck123.log。隔离配置下以 R/host.py 启动实际安装程序，确认标题和菜单恢复浅色文字、Go 引擎已启动，主程序退出 0。证据 R/finalgui123/ready.png、R/finalgui123.log。
- A 本地示例。在 R/check-project 的原生源码副本中追加 R/project123-test.rs 作为独立测试，用应用的保存、打开逻辑核对 Atlas 工程缩放、最近项目、设置，以及 Nona 工程（本地文件 `../../../Pygmalion-Examples-0.12.3/Nona/project.json`） 的 47 个图层与 18 条轨道。见 R/project123-after.log。工程 PNG 与随包程序导出的分层逐像素相同。最终程序通过 `--psd` 和 `--import-psd` 导出与导入 Nona.psd（本地文件 `../../../Pygmalion-Examples-0.12.3/Nona/Nona.psd`），47 层名称顺序、可见性、不透明度、Alpha 与非透明区域颜色一致。见 R/psd123.log。动作预览（本地文件 `../../../Pygmalion-Examples-0.12.3/Nona-0.12.3.mp4`） 来自原生预览的 120 张逐帧图，H.264、384×576、30 帧每秒，静音，解码 120 帧。它和 Cubism 运行库的 612 帧检查采用不同渲染路径。
- B/C 交付边界。仅本机隔离安装，未写入日常安装目录，未在另一台设备或公开发布服务执行更新。快捷方式测试使用临时目录。签名覆盖更新清单，未验证 Windows Authenticode。此次没有上传软件、发布远端版本、调用付费生图或继续扩大研发范围。复杂头发、领口和极端动作仍需人工复核。
