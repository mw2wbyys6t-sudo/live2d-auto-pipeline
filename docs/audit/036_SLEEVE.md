# 036 宽袖、袖口与手掌归属

**A，限定已测输入。** Explorer 使用原始单图自动重建，实录中手掌、袖口与大块袖子不再随错误部件漂移。相同两段动作文件、相同渲染配置下，612 帧中主体外像素总面积超过 10 的帧从 544 降至 0。四份其他自动分层输入经过本模块后逐文件一致。

**C，仍需复核。** 173 帧仍有少量独立像素，单帧最多 8 个。最高的五帧可见于腿部和衣摆边缘，属于 1 像素宽的小片。本项只处理具有可靠双侧轮廓和腕部收窄的下垂宽袖。交叉手臂、不同高度的双手、手套、含道具或缺少轮廓证据的衣装继续沿用原分层。单张实图加合成用例不足以量化跨风格召回率。没有开展外部宿主及安装器验收。

## 诊断与约束

旧版自动输出在 `../acceptance/work35/reach-check/explorer-compiled`。原左手层只含 104 个实心像素，手掌主体、袖子、袖口及裙边混入饰品层。另一上臂还带有领口和衣服，活动时胸口随肢体偏移。修订直接使用原始图与自动阶段产生的部件，未读手工修订素材，也没有通过减少动作幅度、删帧或修改运动文件降低散片计数。

`core/segment_engine/sleeve_ownership.py` 的 `repair(output_dir, rgba, composed)` 仅在新图自动拆分阶段运行。入口在 `scripts/studio_segment_52.py`，位于既有短袖检查与阴影生成之后、生成图层清单之前。已有手调图层的 `--layers` 重建不经过此入口。该模块不访问网络、额外权重、角色 ID、模板图或原图路径。

1. 要求双侧上臂、前臂、手和衣物存在。至少一只手与前臂确实断开，同时一个饰品连通区邻接这两个部件。排除高度错位、触边、手掌或肩膀不可信的输入。
2. 沿每一行从两个外侧向内追踪轮廓。检查双侧走势、手腕收窄、袖布与皮肤色差、手与脸的颜色关系以及旧部件支持。仅限同时满足这些条件的形状，另一侧可为被残底填满的夹缝提供宽度证据。
3. 使用同一份原始 RGBA 重建上下臂与手，肘部使用向边缘收窄的弧形重叠，手腕和肩部保留原布料。胸前误入上臂的像素、服装边上被分离的小块归还相应衣物。白底只清理与对侧透明开口相符的高亮低色差区域。产生独立碎片的袖口内缘按邻接关系归入手臂。
4. 只有本轮生成的 `accessories.png` 所有有效像素都找到新归属时才移除该文件和清单条目。路径为当前自动输出目录下的固定名称，跳过符号链接。无关胸针、其他图片以及缺证据的手臂保持原样。未接收任意文件名或路径。
5. `layers.json` 和 `summary.json` 的 `ownership.sleeves` 记录判断结果、像素数和肘部重叠。此样例从饰品层回收 995 个袖手像素、103 个裙边像素，另有 1124 个衣料像素回到躯干。左右肘部重叠分别为 359、374 像素。袖口、两手、上下臂、上衣各自都只有一个连通区。原外裙层另有小块，内裙连续，未将所有衣物合并为单张图。

## 执行与产物

以下相对路径以 `studio-main` 为基准。记 `R=../acceptance/sleeve36`，`W=../acceptance/work35`。Windows，`W/installed2/python/python.exe` 为随包 Python 3.12.10，使用工作树 Python 模块与 `W/installed2/models` 的本机既有权重。`LIVE2D_DATA_DIR` 指向 `R/data`，`LIVE2D_MODELS_DIR` 和 `LIVE2D_DATA_DIR` 均使用绝对路径。限制 OMP、OpenBLAS、MKL、NumExpr、OpenCV 线程环境变量为 1，`CUDA_VISIBLE_DEVICES=-1`、`HF_HUB_OFFLINE=1`、`NUMBA_DISABLE_JIT=1`。实际模型渲染用原生隐藏 OpenGL 窗口。没有上传素材或改写旧版。

```powershell
$root = (Resolve-Path ../acceptance/sleeve36).Path
$w = (Resolve-Path ../acceptance/work35).Path
$py = "$w/installed2/python/python.exe"
& $py -B -u scripts/studio_build_deploy.py build --input "$w/../work34/dewhite.png" --out "$root/final" --name Explorer --peel-shift 16
& $py -B -u "$root/record-portraits.py" finallive "$root/final/model/Explorer.model3.json"
& $py -B "$root/check.py" final
& $py -B "$root/measure.py"
& $py -B "$root/guard.py"
```

以上命令退出码均为 0。录制脚本要求输出目录事先不存在。再次复现需给新一轮独立目录以保留旧证据。原始候选输入 `../acceptance/work34/dewhite.png` 是 368 × 528 的 PNG。构建耗时约 62.55 秒，见 `R/final.log`、`R/final/build_deploy_report.json`。模型和清单在 `R/final/model`、`R/final/layers`。

| 验证项 | 结果 |
|---|---|
| 图层与源网格 | 40 层，40 网格，1768 顶点，2342 三角形，未覆盖像素 0 |
| 编译后绑定 | 1786 / 1786 带权，28 变形器，55 参数，全身绑定通过 |
| 动态检查 | 139 个初始翻面修复后为 0，检查 353 个形式、664 条边，未出现静止退化 |
| 运行与揭层 | 原生实录 612 帧，±16 px 最差空洞率前后同为 9.07%，通过 |
| 静止合图 | 原始可见 35373，新图 35005，未新增轮廓外像素，覆盖 98.96% |
| 与源图色差 | 共同前景中 102 个像素至少一个 RGB 通道差值超过 10，重叠合图 PSNR 从 42.28 降至 19.94 dB |

合图与原图的差异必须和动作指标一起阅读。前景夹缝主动去除了 368 个原本不透明的像素，逐像素回读确认其 RGB 三通道均高于 220。PSNR 计入了这些不再存在的亮色区域。该清理仅在相对侧轮廓同时支持夹缝时使用，未以修改源图或替换参考掩码抬高指标。回读证据见 `R/rest.json`、`R/rest.png` 和 `R/panels-final.png`。

## 同动作原生回放

原版录制 `W/Explorer` 与新录制 `R/finallive`，每组均包括 `data.json` 和 `frames.bin`。原生 Cubism 加载后关闭自动眨眼和呼吸，画面 556 × 720，60 Hz 更新，依次播放两遍舞蹈与一遍挥手，共 192 + 192 + 228 帧。按 Alpha ≥ 128 取二值轮廓，OpenCV 八连通分组。最大区为主体，其他区面积总和为该帧的散片面积。单帧总面积和最大单片两种统计都保留。

| 指标 | 旧自动版 | 本轮自动版 |
|---|---:|---:|
| 任意散片帧 | 571 | 173 |
| 散片总面积 >10 像素的帧 | 544 | 0 |
| 散片总面积 >50 像素的帧 | 544 | 0 |
| 一帧内合计最多像素 | 1946 | 8 |
| 最大单片像素 | 1432 | 6 |
| 触碰窗口边沿的帧 | 0 | 0 |
| 右臂参数绝对峰值 | 134.399994 | 134.399994 |

`R/final-stats.json` 逐文件比对，两组动作在旧版和本轮的 SHA-256 完全相同。舞蹈为 `8b869e821a27fd8998f0a94f232b42c8a48540ee9aef1091d3d5ebac0102b5fa`，挥手为 `4ee1113d676ddf2c4d52418bb1d039940387849bfc5a8e345c58bf9d833319f4`。见 `R/final-compare.png`、`R/finallive.log`。最初重分配试验 `trial` 的单帧最大散片总面积为 49，首次单图自动构建 `fresh` 为 34，窄边重新归属后 `fresh2` 和清理空层后的 `final` 均为 8。

## 非目标回归

`R/guard.py` 在另外四组旧自动层副本上独立调用该模块。Demo 45 层、Mascot 46 层、Nona 46 层、Ranger 29 层均未触发修复，166 张 PNG 与基线逐字节一致。见 `R/guard.json`。这只核对宽袖模块，其他模块的变更需另行验收。

```powershell
python -B -m pytest -p no:cacheprovider -q core/segment_engine/test_sleeve_ownership.py core/segment_engine/test_scene_foreground.py core/segment_engine/test_motion_contacts.py core/segment_engine/test_semantic_degradation.py core/segment_engine/test_standard_hierarchy.py scripts/test_studio_layer_contract.py
```

本机 Python 3.14.7。初次测试在收集阶段因依赖的 Numba 缓存目录不可用中止。禁用 JIT、使用独立临时目录后，52 项通过，退出码 0，见 `R/test.log`。其中新增八项用独立几何图检查两个比例的袖子、双侧露肤、抬手、未断开腕饰、自然透明夹缝、缺少部件、完整归还后的空层清理和非当前文件保护。
