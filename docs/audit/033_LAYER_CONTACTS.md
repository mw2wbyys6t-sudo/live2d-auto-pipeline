# 033 分层接缝和全身绑定实测

2027-01-01，本机时间。分支 `feat/spatial-floating-atelier`，工作树基于 `a06ca3f`。保留此前的图层回读、手工编辑、打包与交付改动。这里只记录本轮分层、补全、双向检查及绑定回读，使用现有本地 SelfSplit 和 LayerComposer，没有新增模型权重。

## A 已实测

- 处理后发从眼角侵入眼睛、领结被识别成脖子、下巴补色越界等问题。轮廓和颜色证据不足时跳过重分配。后发遮挡余量限制在接触到的前景不透明区域。
- 两侧外轮廓及鞋间空隙持续可见时，从相近颜色的衣服中找回手臂、手和腿。继续沿用已有的肘膝切分及关节重叠。右前臂、靴口、颈饰、眼泪等名称按部件归类。
- 本轮只收集本次合成实际生成的 PNG。Python 逐层在有效区域内合成，降低暂存开销。Python 和原生桥接都检查左右位移，并保留旧版右移数据字段。左移单侧露缝用例能检出 25% 露底，右移为 0%。
- 读取导出的绑定文件，按 14 个标准名字检查从头、上身到左右上臂、前臂、手、大腿、小腿、靴的变形器链，检查参数、关键形状是否有变化、权重数量及归一化。半身像和自定义部件的缺项只作诊断。

## 对照及读图

同一算法读取本轮修改前的实际 PNG 和修改后的结果。前发、侧发、刘海及袖子同时水平移动，露底率为移动前这些区域中，移后缺乏其它层支撑且不再被移动层覆盖的比例。PSNR 在参考前景范围内比较 RGB，数值越大说明静态合成越接近参考。它不能衡量关节运动质量。

| 输入与画布 | 图层数 | PSNR dB | 左移 16 px 露底 | 右移 16 px 露底 | 参考前景覆盖率 |
|---|---:|---:|---:|---:|---:|
| Nona 512×768 | 38 → 45 | 31.08 → 36.14 | 8.00% → 3.15% | 10.17% → 6.07% | 99.99% → 99.98% |
| Demo 600×900 | 44 → 44 | 29.35 → 38.77 | 6.51% → 1.26% | 9.29% → 1.39% | 99.90% → 99.90% |
| Mascot 1536×1024 | 42 → 43 | 28.89 → 39.86 | 5.75% → 3.57% | 6.74% → 4.95% | 100% → 100% |

Nona 直接使用原图透明通道，另外两张原图带背景，用同一输入的自动抠图作估计参考。后两张实际占全画布的面积分别为 23.85% 和 14.52%。覆盖率仅衡量分层前后是否丢失可见区域，不能当作抠图准确率。按 `layers.json` 的顺序、可见性和透明度合成并目视核对，三张图片的颈部矩形色块均消失。Nona 找回 125 个眼部、286 个颈部、18,929 个腿部以及 6,153 个手臂相关像素。

## 回放路径和证据

以下路径相对仓库根目录。实测 Windows、Python 3.14.7、CPU。环境变量 `OPENBLAS_NUM_THREADS=1`、`OMP_NUM_THREADS=1`、`NUMBA_DISABLE_JIT=1`、`HF_HUB_OFFLINE=1`、`PYTHONUTF8=1`，`LIVE2D_DATA_DIR` 指向本机 `../acceptance/data`。下文的输出根目录为 `../acceptance/layers033`，产物保留在本机。

1. 依次将 `docs/assets/demo_input.png`、`native/studio/assets/mascot.png`、`docs/assets/demos/nona_input.png` 传给 `scripts.studio_segment_52.run_segment_52(src, out)`。对 `before` 和 `afterE` 下的 `demo`、`mascot`、`nona` 分别调用 `scripts.studio_build_deploy.run_layer_qa(out, src, 16)`。六次回读和三次新分层退出码 0。详见 `afterE.log`，各组 `qaE.json`、`summary.json`、`layers.json`，对照图 `portrait-comparison.png` 和 `nona-limbs.png`。较早的 Mascot 整图浮点合成曾分配内存失败，改用局部合成后复测成功。
2. `python -B scripts/studio_build_deploy.py build --input docs/assets/demos/nona_input.png --out ../acceptance/layers033/fullD --name Nona --peel-shift 16` 退出码 0。见 `fullD.log`、`fullD/build_deploy_report.json`、`fullD/model/build_meta.json`、`fullD/model/Nona.moc3`。45 张实际图层，39 张静态可见，45 个源网格，3,111 个顶点、4,278 个三角形，未覆盖像素、退化三角形、非流形边均为 0。24 个设计变形器。编译产物读取到 46 条网格链、29 个变形器，3,179 个顶点的权重全部通过，标准 14 项均有可用驱动。249,280 字节的 moc3 报告中 Core 一致性、动作、物理检查和 runtime_ready 均为真。早期 fullC 的首次运行时检查曾失败，独立复读及 fullD 成功，原因未证实。fullD 保留原样，之后修正了图层目录归类与空层统计并在 afterE 重跑分层。
3. `python -B -m pytest -q core/segment_engine/test_standard_hierarchy.py core/segment_engine/test_studio_contacts.py scripts/test_studio_build_deploy.py scripts/test_studio_layer_contract.py live2d_builder/test_layering_rigging_fixes.py`，另以输出目录下独立临时目录作为 `--basetemp`。48 项通过，退出码 0，见 `tests.log`。
4. 令 `STUDIO_BUILD_REPORT` 指向 `fullD/build_deploy_report.json` 的绝对路径，从仓库根运行 `native/studio/target/debug/deps/pygmalion_studio-544fd07faae11c63.exe --include-ignored pipeline_bridge`。6 项通过，退出码 0，见 `rust-fullD.log`。包含原生程序重新读入 45 层和编辑后撤销旧交付状态。

## C 仍有限制

- Nona 两侧肘关节在稳定化复核中有 `gap95` 警告，关节处仍有平涂的遮挡余量。绑定链接完整不保证极端屈肘时不露缝。
- Demo 仍带部分原图标注线和文字，Mascot 邻近衣服处仍有少量紫色背景。Demo 未完整拆出左右大小腿和左前臂，Mascot 手臂仍是左右整臂。不可把 Nona 全身绑定结论外推至其它姿势。
- 本次没有在 VTube Studio 宿主中验证极限动作，也没有验证真人舞蹈、生成式补画或 PSD 往返。只在本机回读了上述分层、模型和原生桥接产物。

## 033 追加验证 · 手动绑定进入 Python 编译

2027-01-01，同一环境。A 已验证从图层目录编译到绑定表和 moc3。读取 `--layers` 指定目录的 `studio-bindings.json`。只有立绘输入时不读取遗留编辑。全身和局部都基于静止位置叠加偏移，局部密度覆盖全身配置。图集采样位置仍来自原图，左上角为原点，向下为正。转头关键形的 X 轴先变化，沿用已存在的表情、不透明度及眼动轴。自动拆出的领口继承上衣编辑。检测到关键形三角翻转时拒绝编译。

复制 `fullD/layers` 到输出根目录的 `handrig/{neutral,edited,posed}/layers`，保留各组输入编辑文件。对每组调用 `scripts.studio_build_deploy.run_build_deploy(output_dir=out, character_name="Nona", input_image=Path("docs/assets/demos/nona_input.png"), layers_dir=out/"layers", peel_shift_px=16)`。三组运行退出码均为 0。读回结果位于 `handrig/audit.json`，过程见 `handrig.log` 和 `handrig-pose.log`。

- neutral 写入默认编辑值，编译模型和 fullD 的 SHA-256 相同。
- edited 全身旋转 1.5°、上衣旋转 1°、左靴弯曲并提高密度，脸部有两个不同方向的控制点编辑。左靴从 45 增至 59 点，脸部生成九个关键形，右转时首点横坐标由 300.914 变为 302.552。
- posed 编辑全身九向控制点并加密左眼睑，编译后的 46 个网格均附加了转头关键形。三组的全身链、Core 一致性、物理和动作检查均通过。各组 45 个 PNG 内容相同，网格绘制顺序保持不变。

`python -B -m pytest -q live2d_builder/test_studio_bindings.py live2d_builder/mesh/test_mesh_quality.py scripts/test_studio_build_deploy.py scripts/test_studio_layer_contract.py live2d_builder/test_layering_rigging_fixes.py` 使用独立临时目录，53 项通过，退出码 0，见 `handrig-tests.log`。

C 部分验证。模型编译时先写入网格形状，再执行父级变形器。原生预览在运动结果上叠加编辑，转头中间帧还使用平滑插值，运行库的插值和变形顺序可能不同。未验证两者每帧像素完全一致。覆盖和接缝检查针对输入图层，无法代替编辑后的动作目检。

## 033 追加验证 · 侧伸袖口

2027-01-01。A 已验证带随包人脸模型时的 Mascot。首先在 `../acceptance/installer33/isolated/app` 用随包 Python 3.12.10 读取原始输入，确认手部的最大连通区域为 3,318 像素，另有多条与手分离的粉色装饰。结合肩部高度、肤色、侧向距离、腕部向身体内侧的连续宽度识别伸出的手。肘部保留原有纹理作为重叠区，单独计算侧伸时的肘轴位置。

以该安装副本的 `python/python.exe` 执行仓库版本的 `scripts/studio_build_deploy.py build --input native/studio/assets/mascot.png --out ../acceptance/layers033/side-ReachC --name ReachC --peel-shift 16`，路径转为绝对路径，`LIVE2D_MODELS_DIR` 指向该副本的 `models`，退出码 0。相对 `../acceptance/installer33/readback/mascot-compiled`，手部包围盒从 (1164,226)–(1339,551) 缩至 (1243,232)–(1339,319)，上臂、前臂、手分别可动。45 个网格，无网格问题，标准全身驱动检查、运行库检查均通过。静态重合从 40.91 变为 40.77 dB。结果见 `side-ReachC.log`、`side-ReachC/build_deploy_report.json`、`side-ReachC.png`。安装目录未经修改。Python 回归执行 `python -B -m pytest -q core/segment_engine/test_standard_hierarchy.py core/segment_engine/test_studio_contacts.py live2d_builder/test_studio_bindings.py live2d_builder/test_layering_rigging_fixes.py`，50 项通过，退出码 0，详见 `side-tests.log`。

C 仍有少量手指边缘、披带及暗色背景归属错误。未带随包人脸模型的 ReachA 仅修复伸出的一侧，对侧仍缺完整肘部。未验证极限角度的肘部视觉接缝。

## 033 追加验证 · 斜向长袖、手指和披带

2027-01-01。先检查安装版 `../acceptance/installer33/reach-check/arms.png`。右侧驱动链虽然存在，右手仍混入披带，实际前臂被分给其它部件。补充了按像素检查的量化证据，单看绑定链无法判断部件语义正确性。

### A 已完成局部验证

仅当手部分成多个色块、候选手与脸部色调相近、腕部邻接错误的尾部掩码且手指下方还有长条假臂时，尝试沿肩腕方向追踪袖子两侧墨线。边缘不足、肤色不符或原手部干净时保留旧结果。较暗的手指需与掌部连通。肘部优先保留原袖纹理，只在同一原始袖子内向完全不透明的前臂区域扩展上臂，避免套用纯色补帽。

- 实验阶段以安装副本的 Python 3.12.10 和 `isolated/models` 从 `native/studio/assets/mascot.png` 提取原始掩码。用内存替换的候选函数调 `run_build_deploy` 退出码 0，结果在 `side-Diagonal`。当时使用了通用纯色补帽，右肘出现粉色半圆，PSNR 降至 38.52 dB。禁用该补帽后单独调用 `LayerComposer.compose`，退出码 0。见 `slant-comparison.png` 与 `slant-clean.png`。右手的包围盒由 (905,262)–(1059,649) 收回到 (905,475)–(954,529)，前臂与袖口重新落在真实衣袖纹理上。
- 合入后用同一随包解释器回读 `side-limb.npz` 和 `side-cutout.png`，限制 OpenCV 单线程。依次调用 `recover_reaching_sleeves`、`recover_diagonal_sleeves`、`split_garment_details`、`split_limb_segments` 和 `overlap_sleeve_texture`，退出码 0。仅修正 R 侧，袖子 14,589 像素，手 1,392 像素，肘部不透明纹理重合从 0 到 641 像素。
- `python -B -m pytest -q core/segment_engine/test_studio_contacts.py core/segment_engine/test_standard_hierarchy.py` 限制计算线程为 1，使用独立临时目录。18 项通过，退出码 0，见 `diag-tests.log`。覆盖正例、三类不修改反例、像素守恒、输入不变、半透明边缘及缝隙不扩展。

### B 待统一验收

以上比较图来自实验阶段。合入后的版本增加了原袖纹理重合。局部初切时关节检查仍提示拒绝，局部重合面积不能代替多角度实测。整包端到端编译和运行时运动验证由版本验收另行记录。
