# 第三方组件与模型许可核对

2026-12-30 · Windows 0.10.15 修订装配（025r）。实物范围及摘要见[依赖复核](DEPENDENCY_AUDIT.md)。本文索引随包声明和上游资料，外部分发许可仍待确认。项目自身见 [LICENSE](../../LICENSE)、[NOTICE](../../NOTICE) 及[原生包声明](../../native/studio/Cargo.toml)。第三方组件分别适用各自条款，项目授权不自动覆盖模型、素材和专有运行库。

## 发布前优先核对

1. **Live2D。** `live2d-py 0.8.1` 的包元数据标注 MIT，适用范围需区分 [Python 包装层](https://github.com/Arkueid/live2d-py)与专有 Cubism Core。装配中实际存在 `live2d/v3/_common.dll`、`_v3cpp.pyd` 和 FrameworkShaders。[官方发布说明](https://www.live2d.com/en/sdk/license/)将 VTuber 直播跟踪软件列为可扩展应用，[可扩展应用条款](https://www.live2d.com/en/sdk/license/expandable/)说明个人和小型企业亦须在发布前通过审核并签订专门协议。应将外部模型导入、面捕、桌宠、批量建模的组合用途提交确认，逐项核对[专有软件协议](https://www.live2d.com/eula/live2d-proprietary-software-license-agreement_en.html)、Core 来源、再分发和项目开源条款的兼容性。尚未取得本产品对应的批准证据。
2. **生成模型。** [SD 1.5 Inpainting 镜像模型卡](https://huggingface.co/stable-diffusion-v1-5/stable-diffusion-inpainting)及[固定清单](../../core/segment_engine/sd15_manifest.json)指向 CreativeML OpenRAIL-M。随包 `models/sd15-inpaint/LICENSE.html` 第 4、5 条及附件 A 涉及许可副本、变更说明、保留署名、下游协议传递使用限制和告知。应复核实际分发协议和用户告知流程。保留模型安全检查器及[上游许可](https://huggingface.co/spaces/CompVis/stable-diffusion-license)。
3. **二进制与对应源码。** 逐版本归档许可证、声明、修改记录和对应源码获取方式，核实适用的重链接或替换要求、专有 DLL 的分发条件，以及项目 AGPL 条款下的交付方式。现有 NOTICE 汇总仍有遗漏。核对实际交付文件，不依据旧版扫描状态判断本版。

## 41 个模型及配套文件

下表按 `models/` 相对目录计数。摘要锁定见[发布策略](../../scripts/release_policy.py)。上游许可标签、训练数据来源、输入素材权利和产出用途分别审查。

| 文件或目录 | 数量 | 随附证据和待核事项 |
|---|---:|---|
| `anime-body/` | 4 | [See-through 权重](https://huggingface.co/24yearsold/l2d_sam_iter2/tree/0b0608310fb7a89e32ecd7397147a249540cf1e7)的 LICENSE、NOTICE、README 标明 Apache-2.0，保留 SAM-HQ 和 SAM 来源声明 |
| `anime-head.*`、对应 LICENSE | 3 | [Anime Face Segmentation](https://github.com/siyeong0/Anime-Face-Segmentation) MIT，含本地 ONNX 转换记录。上游训练数据组成和授权信息不充分 |
| `sam2/` | 9 | [Meta SAM 2](https://github.com/facebookresearch/sam2) 与 [ONNX 转换](https://huggingface.co/onnx-community/sam2.1-hiera-tiny-ONNX)，随附 Apache-2.0、provenance.json 和配置 |
| `sd15-inpaint/` | 17 | 固定修订 `8a4288a7`，含模型卡、许可和安全检查器。适用限制见上文 |
| `schp.onnx`、`lama.onnx` | 2 | [SCHP-LIP](https://huggingface.co/pirocheto/schp-lip-20) 模型卡标注 MIT，[LaMa ONNX](https://huggingface.co/sapienkit/LaMa-ONNX) 标注 Apache-2.0。根 NOTICE 有说明，另查 LIP、Places2 及转换链 |
| `pose_landmarker.task`、`face_landmarker.task` | 2 | 根 NOTICE 记录 [BlazePose GHUM](https://storage.googleapis.com/mediapipe-assets/Model%20Card%20BlazePose%20GHUM%203D.pdf) Lite 与 Apache-2.0。[Face Landmarker](https://developers.google.com/edge/mediapipe/solutions/vision/face_landmarker) 的具体模型包条款另核 |
| `face_landmark_478.onnx`、对应 LICENSE | 2 | [转换来源](https://github.com/yakhyo/mediapipe-face-mesh-onnx)附 Apache-2.0 文本，[跟踪器下载清单](../../native/face_tracker_cpp/download_deps.ps1)固定两项哈希。需补根声明 |
| `face_detection_yunet_2023mar.onnx` | 1 | [OpenCV Zoo YuNet](https://github.com/opencv/opencv_zoo/blob/main/models/face_detection_yunet/LICENSE) 为 MIT，© 2020 Shiqi Yu。需核对安装包中的对应署名和许可全文 |
| `rembg/isnet-anime.onnx` | 1 | [装配脚本](../../scripts/build_desktop_bundle.py)锁定 [rembg 发布资产](https://github.com/danielgatis/rembg/releases/tag/v0.0.0)。该权重的许可链和训练集使用条件待核 |

## 运行时与工具链

| 组件 | 本版证据及复核点 |
|---|---|
| Python 与数值库 | `python/LICENSE.txt`，NumPy、SciPy、Pillow、psd-tools、py-moc3 的 `*.dist-info` 及附属许可。保留各自捆绑库的通知及例外条款 |
| 推理与补画 | [ONNX Runtime](https://github.com/microsoft/onnxruntime) 随 Python 包含 LICENSE 和 ThirdPartyNotices。另核根 DLL 与 DirectML.dll。torch、torchvision 及 Hugging Face 库见 `python/Lib/diffusion-packages` 各包元数据及子许可 |
| 视听与语音 | [pygame](https://github.com/pygame/pygame) 元数据标注 LGPL，[edge-tts](https://github.com/rany2/edge-tts) 标注 LGPL-3.0-only AND MIT。FFmpeg 与 libsndfile 的 LGPL 文本分别见 `cv2/LICENSE-3RD-PARTY.txt`、`_soundfile_data/COPYING`。线上语音服务使用条件另核 |
| 原生及服务 | [Rust 锁文件](../../native/studio/Cargo.lock)、[Go 模块](../../api/go.mod)配合根 NOTICE 复核。另查 [nlohmann/json](https://github.com/nlohmann/json/blob/v3.11.3/LICENSE.MIT)、[stb_image](https://github.com/nothings/stb/blob/master/stb_image.h) 及 MSVC 链接产物的通知 |
| Clipper2 1.5.4 | [Clipper2](https://github.com/AngusJohnson/Clipper2) tag `Clipper2_1.5.4`（commit `ef88ee97c0e759792e43a2b2d8072def6c9244e8`），Copyright Angus Johnson 2010-2025，BSL-1.0（允许商用/闭源/修改，需保留版权与许可声明）。仅 C++ `Clipper2Lib` 必需头文件与 3 个 `.cpp` 原样 vendor 在 `core/cpp_core/third_party/clipper2/`（附上游 `LICENSE.txt`），静态链接进 `pygmalion_core` 动态库；根 `NOTICE` 已附完整 BSL-1.0 正文。构建期源码目录由 `release_copy_ignore` 排除，不复制进 `app/`；Windows 下 `pygmalion_core.dll` 为纯机器码目标代码（BSL-1.0 对机器可执行目标代码免除附带许可文本条款，根 `NOTICE` 仍随包提供署名） |

抽查 117 份 METADATA（含重复和嵌套分发记录），flatbuffers、onnxruntime-directml、pygame、tokenizers 的同级 `.dist-info` 内未找到文件名含 LICENSE、COPYING 或 NOTICE 的文本。ONNX Runtime 在模块目录另有正文，其他三项需核对包内其他位置与随附义务。此索引不替代许可全文或逐个传递依赖的审查。
