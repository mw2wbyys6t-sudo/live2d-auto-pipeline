# 035 复杂场景前景、半身误分与全身验收

**A，限定实测样本。** Ranger 原图与其外套局部重绘版的成品图层去掉了右侧林地，恢复被旧抠图吞掉的躯干。两次构建均保留了下边与左边裁切提示，编译后仍标记为需要复核的半身素材。四份正常立绘回归未新增裁切提示。

**C，仍有边界。** 两个场景样本偏移 ±16 px 时仍会露出空洞。原画已裁掉的肢体没有恢复，无法据此认定全身绑定完整。没有单独进行外部宿主、PSD、视频或安装器验收。两张 Ranger 图共用构图，不能视作两个独立场景。

## 实现与来源

- 原入口 `scripts/studio_segment_52.py` 仍返回抠图与背景清理计数。新增可选的证据字典。以往透明输入、简单背景与暗色去边流程继续使用。前景在原分辨率选择，之后按原有流程缩放和拆层。
- 新增 `core/segment_engine/scene_foreground.py`。超过 98% 像素近乎不透明、短边至少 64 px 且边界色差第 90 百分位超过 48，才尝试本地前景模型。候选与旧轮廓 IoU 超过 0.92 时保留原结果。其余情况交叉检查面积、主连通区、相互覆盖、同一原图对轮廓的梯度支持和单位面积边界长度。采用模型时只向轮廓内侧羽化。没有本地模型、加载失败或证据不足时回退并提示复核。未新增联网请求。
- 对选中模型且仅有一整段宽衣料接触下边的半身图，检查下装占比、误分小块的内部邻接与长度，连续长条还需满足全长贴合、下边占比和颜色相近。将满足条件的误分像素还给衣摆，不复制像素。保留外伸状尾巴等反例。参数中没有样本名或固定区域坐标。
- 检查每条画布边的连续接触长度，超过或等于 5 px 且占该边至少 4.5% 时记录对应边。前景选择与裁切判定相互独立。两张图均已回读确认 `layers.json`、`summary.json` 和 `build_deploy_report.json` 中 `foreground` 完全一致，包括布尔值 `review_required=true`、`clipped_edges=["bottom","left"]` 与中文 `reason`。编译报告中的 `binding_audit.source_review_required=true` 且 `full_body=false`。实际调用构建器验证了这一传递过程，尚未独立验证手动编辑后的 UI 重开。
- `core/segment_engine/isnet_onnx.py` 新增仅本次调用启用的单线程选项，CPU 推理且关闭 CPU 内存池，其他调用保持默认。实测本地 1024×1024 推理约 4.1–4.5 秒一张，受并发和机器影响。另用现有 SCHP 离线检查服饰，类别混合且有未归类区，未将第二路推理加入线上流程。最初的诊断脚本重复传递会话参数，修正诊断调用后 `schp-replay.py` 成功。
- 安装目录 `models/rembg/isnet-anime.onnx`，176069933 字节。0.11.1 和 0.12.0 隔离安装目录文件与 [SkyTNT 上游权重](https://huggingface.co/skytnt/anime-seg/blob/main/isnetis.onnx)、`scripts/release_policy.py` 的 SHA-256 一致，为 `f15622d853e8260172812b657053460e20806f04b9e05147d49af7bed31a6e99`。[rembg 加载实现](https://github.com/danielgatis/rembg/blob/main/rembg/sessions/dis_anime.py) 对应的[分发文件](https://github.com/danielgatis/rembg/releases/download/v0.0.0/isnet-anime.onnx) MD5 与本机一致。按 [模型卡](https://huggingface.co/skytnt/anime-seg) 的 Apache-2.0 声明在 `NOTICE` 增补条目，保留旧条目。该声明仅用于说明模型来源与许可，不能推定输入图、上游训练数据、运行时均采用同一许可。本次只调用已有 ONNX Runtime，未下载或修改权重。

## 复现

以下相对路径以 `studio-main` 为基准，令 `R=../acceptance/foreground35`。素材和局部裁图仅留本机。Windows，随包 Python 3.12.10，`LIVE2D_MODELS_DIR` 指向 `../acceptance/patch33/verified/models`，`LIVE2D_DATA_DIR` 指向 `R/data`，离线 CPU，`HF_HUB_OFFLINE=1`，`CUDA_VISIBLE_DEVICES=-1`，OMP、OpenBLAS、MKL、NumExpr、OpenCV 线程环境变量取 1。回归比较脚本中另限制了推理会话线程，正式两条 build 直接调用应用入口。

```powershell
../acceptance/patch33/verified/python/python.exe -u -B scripts/studio_build_deploy.py build --input ../acceptance/patch33/ranger.png --out ../acceptance/foreground35/ranger-build --name Ranger --peel-shift 10
../acceptance/patch33/verified/python/python.exe -u -B scripts/studio_build_deploy.py build --input ../acceptance/art34/patch.png --out ../acceptance/foreground35/patch-build --name RangerPatch --peel-shift 10
python -B -m pytest -p no:cacheprovider -q core/segment_engine/test_scene_foreground.py core/segment_engine/test_motion_contacts.py core/segment_engine/test_semantic_degradation.py core/segment_engine/test_standard_hierarchy.py scripts/test_studio_layer_contract.py
```

两条 build 退出码均为 0，约 83.0 秒、72.5 秒。分别查阅 `R/ranger-build` 和 `R/patch-build` 下的 `build_deploy_report.json`、`layers/layers.json` 及 `layers/summary.json`。pytest 用本机 Python 3.14.7，44 项通过，退出码 0，见 `R/test-scene.log`。新增测试含不可信候选、缺模型、推理失败、透明输入、简单底色、触边噪点、半身衣料和独立尾部。

## 可见图层与绑定回读

`R/comparison.py` 回读 034 的 `../acceptance/layers034/after/ranger` 与 `../acceptance/art34/patch-compiled/layers`，对应上述两组新输出，退出码 0。见 `R/comparison.png` 和 `R/comparison.json`。对照图从左到右依次为原图、旧版叠层、新版前景、新版叠层。按实际清单的顺序、可见性和透明度合图。320×480 图片上人工选取明确的纯背景区 x≥125 与外套内区 x∈[19,77)、y∈[225,465)，统计 Alpha>8 的像素。这些坐标仅供回读，不能用区域计数代替整图有标注的精度评估。

| 核验项 | Ranger 原图 | Ranger 局部重绘 |
|---|---:|---:|
| 右侧纯背景误留，旧 → 新 | 15649 → 0 | 15696 → 0 |
| 外套内区可见，满值 13920 | 346 → 13920 | 93 → 13920 |
| 全画布可见 | 25749 → 32079 | 25454 → 32589 |
| 选中轮廓后归回衣料的像素 | 2672 | 2673 |
| ±10 px 最差揭层空洞率 | 12.52% → 11.90%，通过 | 12.21% → 11.91%，通过 |
| ±16 px 最差揭层空洞率 | 18.02% → 17.27%，未通过 | 17.54% → 17.26%，未通过 |
| 当前输出图层数 | 29 | 26 |
| 源网格顶点 / 三角形 | 1404 / 1852 | 1102 / 1429 |
| 编译模型带权顶点 / 总顶点 | 1492 / 1492 | 1168 / 1168 |
| 编译变形器 | 21 | 19 |
| 动态网格审计翻面，修复前 → 后 | 17 → 0 | 116 → 0 |

两份构建报告均返回 `cubism_runtime_ready=true`，编译后动态网格审计通过。裁切提示和缺少完整四肢的限制仍然有效。Ranger 的左臂关节缺少有效重叠。图层名称中均未遗留因衣料误分产生的尾巴、靴袜和手掌。偏移测试按单项阈值判定，较小偏移通过不能替代大动作验收。

## 多输入回归边界

`R/before.py` 和 `R/after.py` 在修改前后分别采集抠图及原始语义遮罩，均退出 0。见同名 JSON 及子目录的 `cutout.png`、`masks.npz`。除上述两图，Aviator 也选中本地模型，前景从 67559 恢复到 83973 像素，检脸改由 YuNet 命中，仍提示下边裁切。四交付样例、未补边的 Explorer 和本地 PSD 合成预览共六份输入的抠图哈希与逐类原始遮罩完全一致。

`R/release-compare.py` 用 0.12.0 隔离版 `../acceptance/work34/installed2/python/python.exe` 和同目录树的 `models` 调用工作树的 `run_segment_52`，退出 0。旧基准为 `../acceptance/work34/clean-fixed` 及 `../acceptance/work34/reach-check` 下的 `complete`、`demo-compiled`、`mascot-compiled`，新图层在 `R/verified`。见 `R/release-compare.json` 和 `R/stack-compare.json`。

| 样例 | 前后图层数 | 单层 RGBA 变化数 | 叠层后有颜色差异的前景像素 | 叠层 Alpha 差异 |
|---|---:|---:|---:|---:|
| Clean | 41 | 0 | 0 / 35373 | 0 |
| Nona | 46 | 5 | 66 / 89043 | 0 |
| Demo | 45 | 5 | 41 / 129390 | 0 |
| Mascot | 46 | 6 | 38 / 169593 | 0 |

四图均保持图层名称、可见轮廓和无复核提示。178 个输出中 16 个图层与基准的 RGBA 哈希不同，集中于后发、颈部、脸、上衣与眼皮。此项包含同期合成与补图代码，无法将差异归于某个特定修改。可见合图的局部色差仍需与极限转头效果分开验收。
