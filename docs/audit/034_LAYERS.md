# 034 分层与补画实测

2027-01-01，Windows，`feat/spatial-floating-atelier`，起点 `a06ca3f` 上的 0.11.1 工作树。未重置旧工作树、修改旧安装目录、上传素材或新增权重。以下均以仓库根目录为相对路径起点。实测根目录 `R = ../acceptance/layers034/`。这部分证据覆盖图层 PNG、元数据和局部运动试验。模型编译、宿主和安装包另行验收。

## 问题与改动

1. **深色渐变背景粘在角色上。** `scripts/studio_segment_52.py::_ensure_transparent_foreground` 在原有剪影和内部孔洞处理之后调用 `core/segment_engine/motion_contacts.py::clean_dark_backdrop`。只接受近乎纯不透明、暗色且边框波动小的输入。用四角相连、相邻通道差不超过 3、相对边框中位数漂移不超过 42 的区域收紧轮廓。额外移除量需在原前景面积的 1.5% 至 35% 内。围在轮廓内的深色和已有明显透明度的输入不走这个修正。颜色阈值是此次工程取值。依据见 [OpenCV 的浮动范围与仅写掩码选项](https://docs.opencv.org/4.13.0/d7/d1b/group__imgproc__misc.html)。
2. **右侧靴筒混入饰物、尾巴和小腿。** `standard_hierarchy.extract_standard_sublayers` 在原四肢恢复后调用 `repair_lower_contacts`。以两条独立的下肢连通区、现有鞋和腿像素、成对且持续的轮廓扩宽为条件。先模拟短距离横移，确认两侧都会暴露错误归属，才将靴筒归入鞋。只有完整局限于单个靴筒内的尾状误检可回收。交叉腿、并脚长裙、单脚与不明确的扩宽不强拆。连通区使用 [OpenCV 连通域统计](https://docs.opencv.org/4.13.0/d3/dc0/group__imgproc__shape.html)。
3. **裙摆带着大腿一起动。** 沿两条可见腿向上追踪脸部肤色、阴影和连续轮廓，遇到窄腿带时按两端完整宽度跨越。只有两侧都得到相近的皮肤起点，才转移衣摆里的腿部像素。两条大腿各行两端均有邻近不透明裙料时，以原衣料内侧色插值生成隐藏的 `skirt_side`，在大腿之前绘制。复用已有裙部变形器键，原有层间相对顺序保持。像素来源在 `layer_provenance.json` 记录为 `bilateral_fabric_interpolation`。已有同名层、缺少一侧布料，或人像与 Spine 专用后处理路径不自动创建这层。
4. **靴口、斜袖接缝。** `composer.py` 在小腿和靴口相接且已有足够遮挡时，只在不透明靴口下镜像延长小腿纹理，保留原小腿像素。斜袖恢复在 `part_split.py` 兼容清理背景后由饰物承接原尾状条带的情形，要求实际手掌像素有足够比例接近面部色，仍需肩部到手腕的双边缘证据。部件应预留被遮面积的依据见 [Live2D 素材分离说明](https://docs.live2d.com/en/cubism-editor-manual/divide-the-material/) 与 [原画处理教程](https://docs.live2d.com/en/cubism-editor-tutorials/psd/)。
5. **后发和领口补画发黑。** `core/segment_engine/neural.py::generate` 原来在放缩前将缺口置黑，图像双线性插值与掩码采样不一致，导致有效上下文边缘混入黑色。现在先缩放已由本层构建的底色，在模型实际输入分辨率最后置零。保留原有细缝保护、原像素锁定及候选评分。随包 LaMa ONNX 实测纯色输入 191.25 时，遮罩中心预测约 188，确认输出按 0 至 255 解读。独立对照见 `R/lama.log`。LaMa 是既有第三方模型，本轮改动是采样、像素归属、接缝和局部检测逻辑。

## 同环境对照

每项的左值为本轮修改前重新生成的基线，右值为改后回读。Nona、Demo、Mascot 在最后补入裙衬后再跑一次。其余四组均缺少成对大腿，未满足裙衬入口。不同取样环境下旧报告中的 PSNR 有小幅差别，故未把旧报告数字混入本表。

| 输入 | 层数 | 重组 PSNR，dB | 通用最大露底率 | 头部移开后露出的近黑像素 |
|---|---:|---:|---:|---:|
| Nona 蓝绿色短发 | 46 → 46 | 35.49 → 35.97 | 6.04% → 6.04% | 1774 → 2，共 3126 |
| Demo 蓝色长发与白领 | 45 → 45 | 35.30 → 35.23 | 1.45% → 1.45% | 2342 → 1，共 4312 |
| Mascot 非对称靴与斜袖 | 45 → 46 | 41.38 → 40.06 | 2.60% → 3.06% | 21 / 4402 → 0 / 4473 |
| 用户 PSD 内嵌合并图 | 40 → 40 | 42.96 → 42.08 | 8.00% → 8.00% | 2301 → 0，共 3831 |
| 同素材旧自动重组图 | 41 → 41 | 45.76 → 45.08 | 5.18% → 5.18% | 2485 → 0，共 4001 |
| Aviator | 35 → 35 | 34.90 → 33.60 | 5.74% → 5.74% | 804 → 5，共 1564 |
| Ranger 场景裁切反例 | 23 → 23 | 31.74 → 30.01 | 18.02% → 18.02%，未过 | 1111 → 0，共 1983 |

- A　七组数据来自六个独立角色，两组私有图来自同一原稿。每组实际运行分层并回读清单。上表露底使用 `run_layer_qa(..., 16)` 的两向最坏值。输入带背景时覆盖率使用估计轮廓，不能用高覆盖率证明前景抠图正确。近黑指标来自 `R/diagnose.py`，将面部、五官、虹膜及前侧发分组平移 ±16 px，统计在局部裁图内从原先被遮盖到任一方向可见的后发及颈部像素，取 RGB 通道均值小于 34 的数量。此指标诊断黑边，原黑色墨线也可能被统计。它不代表真实头转角、语义准确率或完整宿主动作。
- A　Mascot 实际清除暗色背景 60,150 px，靴部归还 21,419 px，裙摆归还腿部 10,555 px。语义层模拟 ±16 px，预计会留在原位的候选靴区边缘从 10,814 降到 0。独立读取最终 PNG，分别横移腿、袜、靴整组 ±28 px，在下方靴区取原轮廓已让出、却仍有非腿部像素且没有被新腿部覆盖的位置并集，得到 **4270 → 0**。左右靴口新增小腿遮挡重叠分别为 357、360 px。见 `R/boot-ghost.png`，上旧下新，从左至右为静态、留下的非腿层、左移、右移。
- A　新裙衬 7457 px。保持新分层不变，对比隐藏与显示裙衬，在腿组右移 14 px、下移 5 px 的局部裁图中，原先被让出的 3119 px 里额外覆盖 1832 px。另有 1287 px 位于原轮廓失去覆盖的范围，其中含正常腿外轮廓位移。旧版部分大腿粘在裙子上，不能以旧版零空洞推断腿部可动。见 `R/hem-drift.png`。插值无法恢复原画从未展示的缝线。
- C　多组静态 PSNR 回落，Mascot 通用露底率增加 0.46 个百分点。长发在极端侧移时仍能看到平涂、残留眼边和领口断线。Demo 原画带有横线。Ranger 原图不透明，边框最大通道差第 90 百分位为 111，剪影同时触及左右边界 44 和 81 行，脸中心约在画幅宽度的 12%，绿色场景仍被并入前景。此图不适合作为自动全身建模成功案例。建议先裁出完整人物或提供透明底。复杂私有原稿不等同于逐层复刻，未用私有作者分层作模型训练、软件内置素材或公开示例。

## 可重现的本机记录

- 输入为 `docs/assets/demos/nona_input.png`、`docs/assets/demo_input.png`、`native/studio/assets/mascot.png`、`../acceptance/patch33/{ranger,aviator}.png`、`R/merged-input.png` 与 `../acceptance/reference-024-psd/automatic-rest.png`。五个分卷的 SHA-256 与 `../acceptance/reference-024-psd/source.json` 一致。只读内嵌四通道合并预览，缩到 499 × 1024，PNG SHA-256 为 `c6c7c1196fa88e5727e0f5dd594a3119a88a11657850b009340c859a32e6aa9a`。
- 真实分层使用 0.11.1 随包 Python 3.12.10 导入仓库源码。设置 `LIVE2D_MODELS_DIR=../acceptance/patch33/verified/models`、`LIVE2D_DATA_DIR=../acceptance/layers034/data`、`HF_HUB_OFFLINE=1`、`CUDA_VISIBLE_DEVICES=-1`，OpenBLAS、OpenMP、MKL、NumExpr 和 OpenCV 各限制为 1 线程，ONNX 运行时沿用软件内置会话设置。并行开发期间运行，不作速度对比。
- `R/rebuild.py` 记录本轮执行的等价脚本，保存分层前剪影与中间掩码用于审计。执行 `../acceptance/patch33/verified/python/python.exe -u -B ../acceptance/layers034/rebuild.py recheck mascot nona demo merged private aviator ranger` 可在新目录复跑。基线与各轮输出见 `R/before/`、`R/trial1/`、`R/after/`、`R/final/`、`R/lined/` 和同名日志，另有 `merged-baseline.log`，均退出 0。首次检查发现尾部标签仍残留靴筒，因此追加修正后再验收。最终三张图读取 `lined`，其余四张读取 `after`。执行 `../acceptance/patch33/verified/python/python.exe -u -B ../acceptance/layers034/diagnose.py` 退出 0，结果见 `R/comparison.json`、`R/diagnose.log`、`R/*-reveal.png`。审计目录含额外中间 PNG，编译只应读取清单列出的层。
- Python 3.14.7 运行 `python -B -m pytest -p no:cacheprovider -q core/segment_engine/test_motion_contacts.py core/segment_engine/test_neural.py core/segment_engine/test_limb_caps.py core/segment_engine/test_studio_contacts.py core/segment_engine/test_standard_hierarchy.py core/segment_engine/test_garment_midline.py core/segment_engine/test_elbow_caps.py core/segment_engine/test_amodal_pixels.py scripts/test_studio_layer_contract.py`，临时目录独立。初跑 84 过、3 失败，随包权重令旧测试的自动模式选中 LaMa。将验证三种传统算法的参数化用例明确设为 `strategy="classical"`，保留像素与方法断言。新增覆盖上下文黑边、封闭阴影、轮廓正反例、腿带、靴口和裙衬的局部回归。重跑 **87 通过**，退出 0。详见 `R/contacts-final.log` 和 `R/contacts-pass.log`。

## 补充　小脸双眼修正回归

A　使用同一随包解释器、单线程 OpenCV 和离线环境执行 `../acceptance/patch33/verified/python/python.exe -u -B ../acceptance/layers034/head-band-compare.py`，退出 0。两次调用 `SelfSplitSegmenter.segment`，仅在测试进程的基线调用临时绕过 `_recover_small_eye_pair`。沿用上述七组分层前剪影，六组使用 YuNet，Aviator 走肤色回退，均未进入新规则。Mascot、Nona、Demo 分别 17、15、16 个原始掩码，七组合计 105 个，逐层名称与逐像素完全一致。

另用同一小脸素材的 clean、explorer、clean15、explorer2 四个版本验证触发条件，均走 `head_band`，原尺寸两版从缺少双眼层变为左右 102、82 px。放大两版的错误颊部选区移回眼部，见 `R/head-band-crops.png`，从左到右依次为输入、旧掩码和新掩码。四版有部分睫毛边缘未纳入。十一组前景并集均保持不变，详见 `R/head-band-compare.json` 和同名日志。此次只核对原始分层，不由此推断编译后眨眼效果。
