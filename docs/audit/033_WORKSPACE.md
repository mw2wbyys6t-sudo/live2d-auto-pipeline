# Pygmalion Studio 0.11.0 · 创想工作区与安装验收

> 后续版本请看 [0.11.1 补丁与交付记录](033_PATCH.md)。本页保留 0.11.0 的首次交付证据。

在 Windows 本机分支 `feat/spatial-floating-atelier` 增量开发，沿用原生 Rust 工作台、Go 服务和 Python 编译器。原工作树的 031 改动保留。以下路径从仓库根目录起算，带 `../` 的文件均为本机测试产物。没有执行上传、推送、打标签或发布。

## 从创作到模型

- A　启动后进入工作台待机状态。左侧依次为创想工作区、项目库、桌宠创作区、预览，设置固定在下方。顶部菜单提供文件、编辑、查看与帮助。隐藏批量入口，保留旧项目读取兼容性。
- A　生成素材与导入图片共享一个工作区。生成结果先预览，接受后询问是否分层。用户可重新拆分区域或按独立区域拆分。拆分保留像素、混合及调色设置，受 128 层与项目回读内存预算限制。导入 PNG、PSD 后也可以进入后续步骤。
- A　全身及单部件的旋转、弯曲、固定、九方向控制点和网格密度随项目保存。编译当前图层和导出带有 layers.json 的图层包时同时传递 studio-bindings.json。项目名称、图层标识和中文显示名称分开，重新命名、撤销会迁移对应设置。编辑使之前的交付状态失效。
- A　动画、预览和桌宠使用同一角色的当前状态。新增髋、膝独立参数，脚和靴口跟随同一条腿。手、袖口、整条手臂在相同画布位置共享变形。八拍动作含 18 条轨道，4 秒一循环，支持强度调节。
- A　桌宠自定义对话服务只向用户选择的地址发送获准的数据。非本机必须使用 HTTPS，独立客户端不跟随重定向，不使用本机工作台认证。密钥限当前进程，不写入项目，换地址后重新确认。回环测试验证首轮对话只发送一次。
- B　桌宠远程推理、生图计费服务、摄像头实测与跨电脑部署未在此次验收中调用。系统离线语音可用，扩展神经音色及克隆需额外模型。见 [素材助手](033_ART_WORKER.md)、[分层与手动绑定](033_LAYER_CONTACTS.md) 和 [交付模块验收](033_WINDOWS_DELIVERY.md)。

## 本机记录

Windows x64，Rust 1.98.1，系统 Python 3.14、随包 Python 3.12，内存约 16 GB。测试未开启摄像头，未将项目或角色发送到第三方服务。

| 检查 | 命令与输入 | 产物和结果 |
| --- | --- | --- |
| A 原生工作台 | `cargo test --manifest-path native/studio/Cargo.toml --locked --offline -- --include-ignored --nocapture` | 131 通过，0 跳过，退出 0。日志 `../acceptance/native033-all.log` |
| A 编译报告 | STUDIO_BUILD_REPORT 为 `../acceptance/normalized033.json`，仅将 fullD 报告的五个文件路径绝对化，以便在 Cargo 包目录回读 | 45 层回读、可交付状态、重新编辑后失效通过。未改动原始 fullD 报告 |
| A 预览动作 | STUDIO_LEGS 为 `../acceptance/layers033/fullD/layers/layers.json`，STUDIO_FRAMES 为 `../acceptance/stride33` | 5 个姿势及 120 帧动作未发现三角形翻转。用 imageio_ffmpeg 编码无声视频 `nona-dance.mp4`，OpenCV 成功解码 120 帧，30 fps。接缝质量需另行观察 |
| A 自动化 | `python -B -m pytest -q`，限制 OPENBLAS_NUM_THREADS、OMP_NUM_THREADS、MKL_NUM_THREADS、NUMEXPR_NUM_THREADS 为 1，使用隔离临时目录 | 首次并行任务内存紧张导致一个 OpenBLAS 子进程分配失败。限制线程后 532 通过，1 条 pygame 弃用警告，退出 0。日志 `../acceptance/regression33b.log` |
| A 原生界面 | 临时测试副本 `../review33/feat/native/studio` 注入页面切换及窗口截图，不改产品入口。深浅两主题分别运行各 18 页 | 退出 0。36 张 1920×1080 PNG 回读通过，分主题 18 张互不相同。评审页 `../review33/index.html` 通过 node --check |
| A 原生规则 | `python -B scripts/check_native_redlines.py`，`git diff --check` | 退出 0。Git 有行尾提示 |
| A 工程 | 测试副本的 `cargo test studio_delivery_fixture` 使用项目保存和恢复接口 | 退出 0。Nona、Demo、Mascot 回读 46、45、45 层，日志 `../acceptance/examples33.log`。示例放在 `../Pygmalion-Examples-0.11.0` |

## 安装验收

以下记录位于 `../acceptance/installer33`。早期资源组装数据见 033_WINDOWS_DELIVERY.md。之后增加了手动绑定编译模块，执行 `python -B scripts/stage_native_candidate.py --dest ../acceptance/installer33/final --refresh-app` 更新 4 个应用文件。原生编译以本机更新公钥运行 `cargo build -j 2 --release --offline --locked --manifest-path native/studio/Cargo.toml`，退出 0，见 build-final.log。ISCC 使用 `/DLocalFastBuild=1` 对本机离线安装包使用直接存储，常规发布仍使用原压缩设置。

- A　iscc-final.log 记录完整封装，退出 0。一个 EXE 加三个 BIN。安装器运行 `/StudioTest=1 /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /DIR=.../isolated`，退出 0。测试目录不会写入用户快捷方式、卸载注册项和自动更新标志。见 install-test.log。
- A　`python -B test-installed.py files` 逐项校验 29,965 个资源（4,522,103,763 字节），0 个不符，并核对原生 EXE。见 proof-files.log。实际安装的工作台用 --open-psd 打开测试工程，窗口响应且正常退出，见 launch-proof.log。
- A　`python -B test-installed.py native` 用安装后的 EXE 对三组现有图层分别执行 --audit-25d，回读每组 42 张 PNG，三角形翻转为 0，3,600 步物理测试非有限节点为 0。命令行导出目标须为已有目录。创建测试目录后执行 --psd 和 --import-psd，512 × 768、45 层往返成功，退出 0。见 proof-native.log。
- A　系统语音在沙盒账户下首次调用失败，在正常 Windows 账户下用随包 Python 再执行 studio_voice.py synthesize，退出 0。系统中文音色输出 7.047 秒、22,050 Hz、155,388 个样本且无削波，口型 212 帧。见 readback/voice-user.log、hello.wav、hello.json。没有播放或录音。
- A　`python -B test-installed.py build` 和 `python -B test-installed.py portraits` 从安装目录内部运行 studio_build_deploy.py build，未使用仓库 Python 依赖。源图分别为 docs/assets/demos/nona_input.png、docs/assets/demo_input.png、native/studio/assets/mascot.png。还对手动编辑的 45 层工程重编。均退出 0，见 proof-build.log、proof-portraits.log 和 readback 子目录内的 build_deploy_report.json。

| 第一轮安装环境 | 自动层数 | 最差露底率，水平 ±16 px | 运行库、动作与贴图 | 全身驱动链 |
| --- | ---: | ---: | --- | --- |
| Nona | 46 | 6.04% | 通过 | 通过，3,178 个顶点都有权重 |
| Demo | 45 | 1.45% | 通过 | 通过，3,925 个顶点都有权重 |
| Mascot | 45 | 2.60% | 通过 | 未通过，外伸左臂、手部与披风混淆 |

层数由实际可识别部件决定。对带背景图，露底率和重组数值只反映相对于自动抠图的结果，不代表人工标注准确率。全身链验证仅确认数据驱动关系，不能排除大角度接缝。原生预览与导出运行库的中间插值可能不同。

## 更新发布

本机打包已使用本地初次创建的 Ed25519 更新身份。安装版从指定仓库 GitHub Releases 读取签名清单，默认自动下载验证通过的新版本，退出应用后安装。仅在正常安装生成的稳定通道标志存在时启用，直接运行测试副本不启用。帮助菜单可以检查、取消更新和修复桌面图标。

签名工具 `scripts/windows/local_publisher.py` 使用 Windows 当前用户的数据保护功能将私钥保存在仓库外的 `%LOCALAPPDATA%\PygmalionStudio-Publisher\stable-v1.dpapi`。私钥没有写入安装包、报告或仓库。请保护当前 Windows 用户配置，不要用另一把新密钥替换已安装用户信任的身份。此更新签名不代替 Windows Authenticode 代码签名。

同机后续构建须在同一 Windows 用户下先设置 `$env:PYGMALION_UPDATE_PUBLIC_KEY = python -B scripts/windows/local_publisher.py public`，再编译原生程序、打包并完成代码签名。给最终安装文件生成更新清单时执行 `python -B scripts/windows/local_publisher.py sign --dir <只有本次安装文件的目录> --tag v<正式版本号>`。新版本号必须高于当前版本，且项目各处版本一致。正式发布需把 EXE、所有 BIN、pygmalion-stable.json 和 SHA256SUMS.txt 放在同一正式版本下，仓库附件须允许客户端访问。本机仅验证签名及所有安装文件的实际回读和防篡改逻辑。没有上传文件、修改托管平台密钥、进行线上升级或签发 Windows 证书。


## 0.11.0 侧伸手臂修订版复验

同一候选版本在本地重新打包，未向外发布。原始测试目录 isolated 与首轮报告仅用于对照。请以本节和 verified 目录为准。

- A　从识别到预览。根据远端独立手掌、肤色、肩部高度和衣袖轮廓恢复侧伸手臂。编译和预览通过上下臂重叠区域中位数定位侧向肘轴。测试用例 `raised_arm_uses_shared_vertical_seam` 通过。三份原图均从安装目录下随包解释器执行 build 后回读，动作、贴图、模型运行库、绑定链和顶点权重检查通过。
- A　重新运行 `--refresh-app` 同步 3 个 Python 文件，原生 release 版本重新编译并注入同一公钥。build-reach.log、iscc-reach.log、install-reach.log 均退出 0。更新清单重新签名，安装器有三个分卷。第二次隔离安装位置为 `../acceptance/installer33/verified`。从该目录真实打开 PSD，窗口响应，正常退出 0，见 final-launch-proof.log。
- A　`python -B verify-final.py files` 再次回读 29,965 个资源，合计 4,522,110,306 字节，零不符。原生 EXE 与 release 文件哈希相同。见 final-files.log。
- A　`python -B verify-final.py native` 与 `python -B verify-final.py portraits build` 返回 0。三组各 42 帧均回读，无翻转、无非有限物理节点。45 层 PSD 往返保持画布及层数。手动编辑版 3,193 个编译顶点全部有权重。日志 final-native.log、final-portraits-build.log，模型、图层和原始报告见 reach-check。
- A　`../acceptance/native033-final.log` 包含实际更新清单与全部分卷验证，132 通过，0 忽略。Python 同上限线程执行，`../acceptance/regression33c.log` 为 533 通过，1 条弃用警告。Go 首轮因测试环境指定工作目录覆盖临时项目的输出位置，3 项请求返回 404。移除输出路径覆盖后运行 `go test -count=1 -p 1 -tags nomsgpack ./handlers` 返回 0，见 go-final.log。原生规则和差异空白检查通过。
- A　三份独立工程在软件内重新载入。Nona、Demo、Mascot-Reach 对应的 46、45、45 张 PNG 解码后像素分别与安装输出逐张相同。模型引用的 41、41、40 个文件均存在。见 `../acceptance/examples33-reach.log`。评审页在本地脚本测试中通过 36 张截图路径、主题、评价保存恢复及取消的检查，见 `../acceptance/review033.log`。

| 角色 | 层数 | 编译后有效权重 | 变形器 | 最差露底率，水平 ±16 px | 静态重合度 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Nona | 46 | 3,178 / 3,178 | 30 | 6.04% | 35.72 dB |
| Demo | 45 | 3,925 / 3,925 | 32 | 1.45% | 35.48 dB |
| Mascot | 45 | 5,294 / 5,294 | 32 | 2.60% | 40.78 dB |

C　伸出的左手和披带已分开。Mascot 另一侧的暗色袖子和粉色飘带仍可见误分。检查图 `reach-check/arms.png`。存在完整的驱动关系并不能证明各关节的像素归属准确。大角度动作需要人工复查。
