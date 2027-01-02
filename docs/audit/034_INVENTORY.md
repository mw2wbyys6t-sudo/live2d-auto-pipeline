# 034 项目材料、能力与复用审计

2027-01-01，Windows 本机，`feat/spatial-floating-atelier`，基于 `a06ca3f` 及原有未提交工作。以 0.11.1 为已交付基线。当前源码、历史记录、本轮专项测试分开登记。后续并行改动以各专项最后的测试记录为准。

## 1. 材料与阅读范围

### 源码、测试与研发文档

| 记录 | 覆盖和使用方式 |
|---|---|
| `../acceptance/work34/source-before.json` | 开发前索引，813 项、269350 行，包含路径、摘要、长度和定义位置。它不是整个磁盘或所有依赖的清单。 |
| `../acceptance/work34/inventory.json` 和 `inventory-summary.json` | 复核时全部 813 项仍存在，另纳入当时的新文件、编译依赖锁定文件、许可证等 26 项，共 839 项、279017 行。基线内 35 项哈希已变化，包含并行开发内容。行数包含第三方安装脚本、测试、生成数据和文档，不用作自研规模。 |
| `inventory-materials.json` | 102 份 Markdown 的 1709 个标题及含限制、风险或待验证内容的行号摘录。包括当时写入的 034_ART、034_PERFORMANCE。较晚新增的本报告、034_LAYERS 与 034_PET 在下方按证据另列。 |
| `inventory-matrix.json` | 396 个 Python 文件全部通过 AST 解析，2449 个顶层函数与类，保留导入关系和反向引用。59 个 Rust 工作台源文件中检出 10 条不同 Python 路径或模块引用，沿静态导入可追到 100 个文件。581 处 UI 调用文本含重复和辅助控件，不能换算为功能数。 |
| `inventory-bridges.json` | 对 Go 的非测试源二次扫描，命中 31 个 Python 模块或同名文本，保存文件及行号。脚本内联导入、命令参数及动态模块会影响结果，需按下方关键路径核实。 |
| 测试和产物 | 156 项标记为测试相关文件，包含不同语言和测试目录中的数据，不能当作通过数量。历史结果在 `docs/audit/evidence/`，当期实际结果分布在 `../acceptance/{art34,layers034,pet34,work34}/`。PSNR、露底、宿主响应、编辑回读、部署和签名各自独立。 |

可在仓库根目录用随包 Python 3.12.10 运行 `../acceptance/patch33/verified/python/python.exe -u -B ../acceptance/work34/inventory-snapshot.py` 与 `../acceptance/patch33/verified/python/python.exe -u -B ../acceptance/work34/inventory-bridges.py`。本次执行退出 0，首项输出见 `inventory-run.log`，第二项同时通过标准输入执行相同逻辑。快照基于当时的工作树，重跑会更新本机索引，文件数可变。实际执行使用离线模式，OpenBLAS、OpenMP、MKL、NumExpr 及 OpenCV 各限制为 1 线程。未修改远端或清理历史档案。

**证据边界**　全量程序读取、静态调用分析和重点人工核查分别计数。索引不覆盖所有大二进制文件、外部宿主、每个素材的逐帧人工评价或每一条条件分支的真实启动。静态无引用、测试目录有文件、技术文档写过、某个工具成功启动，均不能独自证明一项功能已上线或失效。

### 较早决策及当前采用情况

| 原材料 | 主要结论及本轮核对 |
|---|---|
| [项目架构](../architecture/index.md)、`docs/architecture/adrs/ADR-001…008`、[桌面统一决策](../decisions/2026-12-27-unified-rust-workbench.md) | 早期有 Python、Go、Web、桌宠等多种入口。当前以 `native/studio/src/main.rs` 的 Rust 工作台为准。Go 服务承担按需任务，Python 可以由 Rust 直接启动。旧文档将原生视频提取列为待办，现有 `motion.rs` 已调用本地脚本，但仍无完整人体骨架反演证据。 |
| [分层方法](../LIVE2D_LAYERING_RIGGING_METHODOLOGY.md)、`docs/algorithms/`、[研究记录](RESEARCH_METHODS.md)、`docs/staging/specs/`、`docs/superpowers/specs/` | 复用层顺序、遮挡补画、图集、肘部接缝及参考动作的经验。前景、部件归属、补画像素、静态重组和驱动露底需分别测量。本轮对实际运动中的残留靴部和后发色带增加了局部检查。 |
| [复杂卷发路线图](../plans/2026-12-14-自研卷发拆分与遮挡补全模型路线图.md)、`training/`、`models/` | 路线图中 Icarus 被明确标为设计阶段。仓库有数据集、合成、训练、评估和导出工具。尚无把该路线图视为已训练、可商用、已随包上线的依据。SAM2 配置及许可文件亦不能证明默认分层正在调用该模型。 |
| [项目状态](PROJECT_CURRENT_STATE.md)、[遗留能力](UNIMPLEMENTED_FEATURES.md)、[问题清单](PROJECT_ISSUES.md)、[长期日志](EXECUTION_LOG.md) | 旧条目保留日期。例如当时 PSD 交付尚需验证，后来已在特定工程回读层数和尺寸。复杂混合模式、第三方编辑器和多设备问题仍需要各自测试。 |
| [导出风险](../reviews/2026-09-20-moc3-export-risk-review.md)、[原生运行限制](../native-runtime.md)、[眼睛九姿态](EYE_YAW_BENCHMARK.md) | MOC3 写出、加载、真实绘制、动作和物理响应是不同环节。历史眼部对比依赖 400 × 600 和四遮罩缓冲区，不能与单遮罩记录直接比较。 |
| [工作台 031](031_ATELIER_WORKFLOW.md)、[0.11.0](033_WORKSPACE.md)、[0.11.1](033_PATCH.md)、[安装记录](033_WINDOWS_DELIVERY.md) | 031 用较早 Nona 生成 38 层。033 用不同算法生成 46 层，并报告旧安装和编译验证。历史 0.11.1 隔离安装回读 29965 个文件，不能据此给新包验收。旧版 [current.md](../release-notes/current.md) 标为 0.10.12，不用它判断最新版本。 |
| [出图](034_ART.md)、[分层](034_LAYERS.md)、[动作面捕](034_PERFORMANCE.md)、[桌宠及动态网格](034_PET.md) | 这些是本轮分项实测。低内存生图失败、绿色场景背景残留、摄像头待验证、未实际登录验证等限制保留在结果中。 |

### 用户参考与许可边界

- 本轮两份附件要求延续产品体验、真实工作流、技术复用与交付证据。工作区图采用品牌入口、中央角色画布和分步编辑的方向。最初三张图依次用于布点与参数曲线、摄像头与角色对照、图层与编辑器关系。画面内按钮、账号、性能数值和其他产品名都不代表本项目能力。
- `../acceptance/work34/reference.json` 记录用户视频 60 fps、11004 帧、183.4 秒和 SHA-256，`clip.jpg` 用于抽帧参考。视频用于核对外观、表演节奏和界面关系，不足以给出源模型参数曲线。此处未进行每帧人工比对，未复刻参考音轨。
- 用户提供的 5 个 ZIP 分卷哈希与 `../acceptance/reference-024-psd/source.json` 匹配，旧记录核验 52 个归档项。运行模型引用 MOC、贴图、物理和显示信息，另有 8 段动作的时长与曲线条数。本机原稿结构记录 `structure.json` 中 PSD 为 3749 × 7697、118 个组、636 个叶层，其中全局可见 418 个、剪贴叶层 71 个，包含多种混合模式。该数据用于判断差距，不能把目标硬编码为固定层数。
- 本轮只读该 PSD 的内嵌合并预览，得到 499 × 1024 的输入；与历史自动重组图分别分层。40 层的重建与 636 叶的原稿并不等价。私有图、原模型、视频、产物与索引均留在本机。分卷可读不构成转授权，未用于训练或打包。
- [许可约定](../license-policy.md)、`LICENSE`、`NOTICE`、`models/*LICENSE*`、`core/license_bundle.py`、`scripts/release_policy.py` 是核对范围。自研部分主要为部件归属、启发式几何、联动、约束修复、编排及诊断。图像和语言模型、运行内核、推理库和原画各有独立许可与用途边界。权重可用、代码可分发和素材可再发布需分别确认。

## 2. 能力、入口和复用矩阵

A 表示该行列出的具体用例已有测试或实物，B 表示找到实现但真实环境尚待验证，C 表示存在可复现的限制或仅覆盖部分路径，D 表示本轮未实现该目标。状态只覆盖列出的范围。工作台路径简称 `UI/` 对应 `native/studio/src/`。末列列出可继续复用的能力、减少人工步骤的方式及验收方法，属于后续验证建议的部分不能计入已完成项。

| 能力及入口 | 现有实现与数据 | 状态与限制 | 复用价值、交互方式与验收 |
|---|---|---|---|
| 启动、创想、项目库、桌宠、预览、设置 | `UI/main.rs, ui_home.rs, atelier.rs, ui_workspace.rs, settings_center.rs` | B　入口与主题已落地，窗口尺寸与状态切换以实际截图为准 | 用同一当前项目指示器，跨页验收项目名、背景和返回位置。 |
| 新建、重开、旧项目 | `UI/project.rs, legacy_projects.rs, recent.rs, workspace_store.rs` | B　旧路径和素材移动仍需迁移回读 | 用统一资源标识复用最近打开、图层和桌宠来源。验收保存、重开、原路径失效及恢复。 |
| 创想区生成、候选和历史 | `UI/generation.rs, generation/*` → `core/image_gen/studio_art.py` | C　内置生成、回环服务、自定义接口有不同依赖和授权。低内存设备失败记录见 034_ART | 保留候选和失败原因，接受后送入同一图层流程，验证取消、超时、旧结果保留和关闭后重开。 |
| 参考图、遮罩改图 | `generation/reference.rs`、`studio_edit.py`、`sd15_inpaint.py` | C　检测不稳时需手框，服装区域可能带入头发和背景 | 图层透明度作为遮罩。验收未选区域原像素、局部边缘、用户授权和失败回退。 |
| PNG、PSD 导入及交付 | `UI/psd.rs, layer_ir.rs`、`core/psd/`、`api/services/manual_layers.go` | C　早期样本已重开，复杂混合、剪贴组和部分第三方宿主待验 | 统一层 ID、位置、显隐、透明度。回读层数、次序、色彩、画布、蒙版及编辑痕迹。 |
| 普通立绘自动分层 | `inference.rs` → `studio_segment_52.py` → `self_split.py`、`standard_hierarchy.py`、`composer.py` | A　七组图真实重跑。C　Ranger 场景混入，非全身图与交错遮挡可能错分 | 复用输入边界提示和局部揭层检测。验收将左右腿、头发移开，核对粘连与空洞，见 034_LAYERS。 |
| 人像和局部细分 | `remote_layers.rs`、Go `python_bridge.go` → `portrait.py, semantic.py, neural.py, visible_refinement.py` | B　与普通自拆分走不同入口，须检查本地引擎、权重和回退 | 两路可共用来源掩码、置信说明和校正历史。用同一输入逐层比较覆盖、动作及失败提示。 |
| 选区修补和自动补画 | `retouch.rs`、`prompted.py, local_patch.py, amodal.py, neural.py` | A　实测后发和领口黑块下降。C　缺失细线和原始纹理不能保证还原 | 将可见、推断和手修像素分开。对比遮挡后颜色、边缘、撤销及重开。 |
| 网格和局部编辑 | `rig.rs, rig_tools.rs`、`mesh/generator.py, pixel_grid.py, uv_unwrapper.py` | B　细化和删除内点处理 UV、关键形和权重。稀疏层仍需单独目检 | 可从问题三角形定位顶点。验收编辑后索引、面积、UV、权重和撤销。 |
| 绑定、九方向和变形器 | `live_preview/sculpt.rs` → `studio-bindings.json` → `studio_build_deploy.py`、`bones/deformers.py` | A　033 已验证定向手改模型。C　输入无真实四肢时不应声明全身覆盖 | 默认无修改沿用自动方案。重开后比较手动层、全身层、参数取值和编译关键形。 |
| 动态网格反馈 | `live2d_builder/mesh/dynamic_quality.py` 在 `moc3_pipeline.py` 写出前运行 | A　034_PET 中两组编译回读。C　局部格边检查不能覆盖多轴任意组合 | 复用失败层与参数定位，只修正可安全调整的形式，保护手改数据。验收中间插值反转、权重和运动响应。 |
| 预览、检查及物理 | `live_preview.rs, physics_engine.rs, physics3.rs, checks.rs, param_mixer.rs` | B　工作台预览、引擎原生渲染和第三方宿主各有边界 | 共用相同输入参数序列，核对正侧脸、遮罩、摆动衰减、三角翻转、帧耗时。 |
| 动画、曲线、逐帧和恢复 | `motion.rs`、文档快照、播放时钟 | A　034_PERFORMANCE 的测试及布局。B　长动作和跨工程恢复待更广验证 | 复用编辑版本号实现恢复，验收拖动、暂停、逐帧和异常快照不覆盖当前作品。 |
| 视频提取 | `motion.rs` → `studio_video_retarget.py` | C　默认最多 900 帧，160 × 120 采样，颜色、运动中心与帧差梯度估算曲线 | 复用曲线输出与动作质量检查，单独对照多人、遮挡与镜头移动。D　尚无该路径任意真人舞蹈逐关节重建的证据。 |
| 实时面捕和口型 | `face_capture.rs, gaze.rs`、`native/face_tracker*`、`drivers/face_tracker/` | B　参数过滤和丢帧处理有测试。摄像头和实时声画时延待验 | 复用参数混合器供预览、录制和模型驱动。校准后检查左右眨眼、丢帧、暂停与资源释放。 |
| 导出和运行包 | `pipeline_bridge.rs` → `studio_build_deploy.py` → `live2d_builder/exporter/` | A　已有指定样本编译和运行回读。C　不代表任意宿主、编辑器工程或任意原图可用 | 复用单一绑定规格生成绑定数据与 MOC3。校验模型、资源引用、动作、物理、加载及真实帧变化。 |
| 现成模型导入与预览 | `api/services/cubism_import.go`、`drivers/live2d_runtime/import_package.py, preview_worker.py` | B　依赖包结构、资源和本机运行内核 | 与项目库和桌宠共享模型来源。验收路径变动、错误包、贴图缺失和实际加载。 |
| 五阶段队列与批量 | `UI/production.rs`、`api/services/production_queue.go` → `core/production/pipeline.py::run_stage` | C　有分析、分层、绑定、验证、交付阶段；033 曾隐藏批量入口，不能据文件断言当前默认前台开放 | 复用预算、暂停和中断状态。需区分单图入口与批量任务，验证恢复、过期结果和人工复核。 |
| 桌宠创建、独立运行与托盘 | `pet_center.rs, pet_center/session.rs` → `drivers/desktop_pet/launch.py, pet_session.py` | A　原生窗口、重连、隐藏暂停和停止，见 034_PET。B　登录、多屏与长时间运行待验 | 用模型路径和会话状态区分加载、部署、运行。验收重复实例、托盘恢复及关闭工作台后继续运行。 |
| 交互、对话和语音 | `companion_chat/*`、`pet_center.rs`、`studio_voice.py`、`drivers/audio/studio.py`、`llm_bridge/` | C　本地动作反馈、对话服务、语音合成与识别不是同一能力。音色、服务及设备依赖分开核验 | 复用口型时间数据和角色会话。验收断网、静音、切换角色时记忆隔离以及录音权限。 |
| 设置、可选模型与合规 | `settings_center.rs, compliance.rs, diagnostics.rs`、`capability_manager.go, optional_runtime.py, gpu_probe.py` | B　可导入、探针成功和真实模型可推理分级记录 | 将失败原因带到触发操作处，验收缺权重、显存不足、凭据未配置与恢复路径。 |
| 快捷方式与更新 | `UI/updates.rs`、`scripts/windows/`、Inno 配置、`scripts/build_desktop_bundle.py` | A　033 历史本机签名及安装样本。B　本次新包、公开源、异机升级需要独立实测 | 验收干净安装、快捷方式目标、有效签名、损坏包拒绝、旧工程保留和更新后冷启动。 |

## 3. 未充分利用的技术及跨模块协同

1. **减少“代码在，入口看不见”的误判。** Python 导入图未找到上游的 `portrait.py`、`core/capabilities.py`、`core/settings_ops.py`、`core/image_gen/probe.py`、`bindings_recompile.py` 和 `stage_events.py` 分别能在 Go 的 `python_bridge.go`、`capability_manager.go`、`rig_editor.go`、`stage_progress.go` 找到桥接。相反，`pet_session.py` 的 Rust 字符串主要用于存在性检查，真实启动文件是 `launch.py`。提到文件名不能证明其被直接执行。
2. **区分专业工具和缺失的用户能力。** 115 个静态候选带有主入口，未检出普通 Python 上游和原生直接命令。该数含开发、安装、审计、历史及第三方工具。`scripts/layer_checker.py`、`physics_helper.py`、`parameter_designer_enhanced.py`、`tools/probe_turn_pose.py`、`tools/probe_arm_pose.py` 可以复核单一缺陷；`scripts/windows/sign_update.py` 属于发布链，不应变成编辑器按钮。优先把能定位到图层的诊断结果交给现有检查面板，而非展示全部脚本。
3. **未确认接通的实验。** `core/comfyui_integration.py`、`core/image_gen/advanced_generation_pipeline.py`、`live2d_builder/exporter/atlas_consistency.py` 在上述静态检查中未发现直接的生产上游。第三项已有 UV、贴图矩形和回采的检测思路，适合对照实际编译输出验证。前两项涉及额外运行依赖，不能只凭源码中出现 LoRA 或 ControlNet 就宣称安装版已具备训练、姿态控制或工作流兼容能力。
4. **反馈应落到实际问题层。** 导入前先检查明显背景和裁切。拆层时保留可见像素和推断区域。短幅度试动发现靴部滞留时修正语义归属，发现领口黑块时检查补图输入。编译时按网格和变形器局部检查，对手改项保留诊断。部署后用实际帧和模型路径回读。三者检测的失败不同，不能用单个评分替代。
5. **优先投资可复核的不足。** Ranger 证明画面结构错误可以绕过单纯的数值稳定性检查。私有 PSD 对照反映复杂发束、图层混合及被遮区域仍存在显著差距。视频默认采样范围不足以支持完整长舞蹈。推荐依次验收输入复核、问题位置局部重跑、修正后相同姿态重测、参数曲线与原生帧同步。未验证项不计为本次交付成果。

## 4. 判读本轮结果

用户路径是从工作台选择创想，生成或导入角色，确认素材，检查并修整图层，编辑绑定和姿态，制作动作，检查后输出模型，再由项目库、预览或桌宠使用指定模型。工作流中的图层源、绑定、模型和运行实例具有不同生命周期。替换立绘后须重算依赖的图层和绑定，编辑层后须重新确认导出有效性，模型载入后仍需验证实际运行。历史安装记录、测试截图和本次单图产物都不能单独作为正式发布结论。
