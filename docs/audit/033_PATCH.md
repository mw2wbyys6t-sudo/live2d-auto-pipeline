# Pygmalion Studio 0.11.1 · 离线出图与手臂分层

本机 Windows 10 x64，2027-01-01，分支 `feat/spatial-floating-atelier`。保留原有未提交工作，未推送代码、上传安装包或发布远端版本。沿用 [0.11.0 工作区、更新及安装流程](033_WORKSPACE.md)。日志以下均相对仓库同级的 `../acceptance/patch33`。应用、模型和本地报告位于仓库外。

## 交付范围

- A　最终安装在 `../Pygmalion-Studio-0.11.1`。完整离线版，一个 EXE 和三个 BIN 放在同一目录。应用正常安装后才有正式更新通道标志，隔离测试不改用户桌面、卸载项或日常安装。正常安装默认勾选桌面图标，历史安装保留选择，可从帮助菜单补建。
- A　离线 CPU 实际生成两张素材，分别耗时 155.59 和 179.47 秒。两张都能分层、绑定、编译和在运行库回读，分别得到 23、35 层，因原图截断没有完整肢体链。第三次安全检查拦截，未输出。细节见 [素材助手实测](033_ART_WORKER.md)，日志 from-art.log。未证明能稳定生成全身角色。显卡运行、真实外部生图、收费对话和摄像头未验收。
- A　两条手臂走不同的轮廓恢复。斜袖用肩腕连线及两侧边缘连续性收回袖纹理，沿袖口恢复手掌，肘部采用原图纹理重合。无足够证据时不替换原来结果。见 [掩码实验与适用条件](033_LAYER_CONTACTS.md)。Mascot 右手图层边界从 (905,262)–(1059,649) 收窄至 (905,475)–(954,529)，无原先悬空飘带，手臂拆成上臂、前臂、袖口和手掌，见 sleeve-compare.png。
- C　横向移动 ±16 像素时，三份原图中最大露底比例为 6.04%。静态重合度以重组画面为准，带背景样本使用估算前景。不能把这些数据当语义准确率或动作质量。Mascot 暗色背景仍有残留，迈大步时存在裙摆和靴子重影，见 elbows.png。极端弯肘和长发、领口仍需人工校正。

## 回读结果

| 输入 | 图层 | 有权重顶点 / 编译顶点 | 编译变形器 | 最大露底 | 静态重组 PSNR |
| --- | ---: | ---: | ---: | ---: | ---: |
| docs/assets/demos/nona_input.png | 46 | 3178 / 3178 | 30 | 6.04% | 35.72 dB |
| docs/assets/demo_input.png | 45 | 3925 / 3925 | 32 | 1.45% | 35.48 dB |
| native/studio/assets/mascot.png | 45 | 4957 / 4957 | 32 | 2.60% | 41.38 dB |
| 手动修改的 Nona 图层包 | 45 | 3193 / 3193 | 29 | 6.07% | 无对照 |

- A　隔离升级副本运行 `python -B verify.py files portraits build native`，退出 0。三张原图及手动档的全身链、贴图、动作、运行库及编译均通过。每张原图 42 帧无翻转，3,600 步物理测试未出现非有限节点。512 × 768 画布、46 层 PSD 导出再导入保持层数与尺寸。证据 verify-files.log、compare.log 和 reach-check。
- A　临时评审副本用 `cargo test studio_delivery_fixture` 通过工程接口保存并重新打开三个独立工程。运行 examples.py 校验 136 张图层解码像素逐张一致，三套模型每套 42 个文件引用项目均可找到，计数含重复引用。示例在 `../Pygmalion-Examples-0.11.1`，见 examples.log、examples-verify.log。原生五个姿势和一段 120 帧八拍动作未发生三角翻转。使用随环境 imageio_ffmpeg 将 Mascot 预览裁去留白并编码为无声 MP4，OpenCV 对 Mascot 与之前 Nona 的示范均解码 120 帧，30 fps，见 video-check.json。界面评审入口 `../review33/index.html` 保存上一版同布局的 36 张截图，截图中的版本号为 0.11.0。

## 构建与安装

- A　Go 离线 `go test -mod=readonly -p 1 -tags nomsgpack -parallel 1 -count 1 ./handlers` 及实际 200 版本响应均通过，见 go-health.log、go-handlers.log。注入已登记的更新公钥，原生执行 `cargo build -j 1 --release --offline --locked --manifest-path native/studio/Cargo.toml` 返回 0，见 build.log。
- A　使用 stage_native_candidate.py 从 ../installer33/final 的校验清单重新装配，随包 Python 3.12 必需的 22 个模块通过，sherpa_onnx 可选扩展缺失，见 stage.log。系统离线语音验收见 0.11.0 报告。ISCC 使用 LocalFastBuild。先隔离安装 0.11.0，再用 0.11.1 候选包运行静默升级参数，指定原目录、StudioWait 等待本机短进程退出，并用 StudioTest 隔离，均退出 0，日志 install-0.11.0.log、install-0.11.1.log。没有用此测试替代远端下载测试。
- A　发现 Python 内部数字元组未随主版本字符串更新，改为从字符串推导。通过 --refresh-app 重新审计和打包，最终版使用与 0.11.0 相同的本地 Windows 用户签名身份签署更新清单，见 refresh-version.log、iscc-final.log、fresh-install-0.11.1.log。全新隔离安装退出 0。`python -B verify-release.py` 扫描所有 29,965 个文件共 4,522,119,058 字节，无不一致。与升级测试副本对比，资源清单只变更 app/core/version.py，主程序哈希相同。已验证 Python 版本数字与字符串，复跑 Mascot 全部 45 张图层与升级副本像素相同，见 verify-release.log。用最终程序 --open-psd 打开旧测试 PSD，窗口响应，正常退出 0，见 app-test.log。
- B　更新清单使用 Ed25519，和 Windows Authenticode 不同。本机没有 Windows 代码签名证书。新版本需使用同一签名身份、递增版本号和可访问的正式 GitHub Release。未执行线上升级，未修改 GitHub 配置，发布方法见 [0.11.0 更新发布说明](033_WORKSPACE.md#更新发布)。

## 回归记录

- A　Python 3.14 首轮默认日志目录无写入权限，第二轮 Numba 缓存目录不可写。将 LIVE2D_DATA_DIR、NUMBA_CACHE_DIR 和临时目录设置在工作区，OMP、MKL、OpenBLAS、NumExpr 限制为单线程后 `python -B -m pytest -q` 返回 0，537 通过，1 条 pygame 弃用警告，见 pytest-3.log、最终版本复测 pytest-4.log。测试数据与旧项目保留。
- A　原生测试首次错误复用了带评审用例的构建缓存，且回环测试服务器仅单次读取 POST 会偶发过早关闭连接。修正测试服务器读取完整请求体，显式从生产源码重编。`cargo test -j 1 --config 'profile.test.package.pygmalion-native-studio.debug=false' --manifest-path native/studio/Cargo.toml --locked --offline -- --test-threads=2 --include-ignored --nocapture` 以本次 Mascot 的编译报告、图层和最终签名安装目录为输入，132 通过，0 忽略，含真实分卷校验，见 native-production.log。首次日志 native.log 保留。测试服务器改动仅在测试编译启用。原生规则和 git diff --check 均通过。
