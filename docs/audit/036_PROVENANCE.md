# 036 自动分层最终像素证据

2027-01-01，Windows x64，feat/spatial-floating-atelier。下述测试产物位于仓库同级目录 `../acceptance/art36/provenance/`。

## 问题与修复范围

合成器先写出 layer_provenance.json。自动分层随后增加面部与颈部阴影，重新分配部分手臂、袖口和衣物像素，并清除可见轮廓外的溢出。此前这些步骤没有刷新证据。结果是部分可见 PNG 的 Alpha 摘要与记录不符，已移除的层仍然存在于索引中，新加阴影没有对应记录。

在 core/segment_engine/composer.py 中保留合成阶段明确发生补画的扫描线区间及整层合成标记。scripts/studio_segment_52.py 在 _trim_visible_spill 完成后，使用即将写入 layers.json 的同一列表和实际前景 RGBA 调用 finalize_layer_provenance。未修改手臂、袖口或补画算法。未对用户手改的分层包重写证据。

- 原始合成阶段的 JSON 字节原样保留在 layer_provenance.composed.json。最终 layer_provenance.json 的 stage 为 studio_final，按 layers.json 顺序记录每一层，并指明原始记录文件。复跑不会用最终文件覆盖原始证据。
- 校验重复层名、文件名、存在性、PNG 格式、Alpha 通道和画布尺寸。出现不一致时失败，不发布半份最终报告。逐层记录文件、非透明面积、边界框、可见性、溢出裁剪量、完整 Alpha 与 RGBA 的 SHA-256。这里校验的是解码后的像素字节，不是 PNG 压缩文件字节。边界框右下角计入范围，空层用 [0,0,0,0] 和零像素数表示。
- copied_pixels 与 altered_pixels 按最终非透明像素和处理后的前景 RGBA 是否逐通道相等统计。前景指去背景与缩放之后送入合成器的图像，报告另存前景摘要。相同颜色不代表一定检测正确，也不能据此排除同色补画。
- source_pixels、fill_pixels 和 derived_pixels 对最终非透明区互斥计数。已知补画区由合成阶段的区间和最终保留范围确定，手臂重新分配后不沿用被替换的旧补画范围。手臂后方续画的发丝依据重建层与前景的差异另记。阴影覆盖层、整层合成和其他非补画改动归入派生区。每个区间表示 [行号, 起点, 不含的终点]。原图区可由 Alpha 大于零的像素减去补画与派生区求得。全局未覆盖数按实际可见、非零不透明度图层的并集重算。

## A　已验证

| 样本 | 最终层数 | 修复前 Alpha 不符 | 修复前缺失 | 修复前多余 | 修复后不符 | 仅刷新耗时 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| arm36/trial3，600 × 900 | 42 | 13 | 2 | 3 | 0 | 0.834 秒 |
| sleeve36/fresh2，368 × 528 | 40 | 11 | 2 | 1 | 0 | 0.322 秒 |

两个样本均恢复 face_shadow 和 neck_shadow 的记录。短袖样本移除旧 accessories、cuff_L 与 cuff_R 记录。宽袖样本移除旧 accessories 记录。这里移除的是过期记录，核验在独立副本中完成，未删除输入素材。短袖样本重新识别到 9935 个手臂后方续画像素，与该样本 repair.json 的 hidden_hair_pixels 一致。

在仓库根目录执行下列命令。临时目录与 LIVE2D_DATA_DIR 指向上述证据目录，使用离线、单线程设置。包内 Python 为 3.12，测试解释器为系统 Python 3.14。

```powershell
& ../acceptance/work36/final/python/python.exe -B -X utf8 ../acceptance/art36/provenance/check.py
python -B -m pytest -q core/segment_engine/test_final_provenance.py core/segment_engine/test_amodal_pixels.py
```

第一条退出 0，详见 check.log、arm/checks.json 和 sleeve/checks.json。独立回读 82 张 PNG，逐一检验图层索引、Alpha 与 RGBA 摘要、边界框、区间像素归属、互斥性、未覆盖计数及两次执行结果的一致性。两个样本分别仍有 1322 和 368 个前景像素未被可见层覆盖。这项修复提高的是证据准确性，未改变角色画面。

第二条退出 0，54 项通过，56.24 秒，详见 pytest1.log。新增用例包括颜色与原图相同的补画、重新归还的原图像素、只改颜色或透明度、隐藏和全透明度图层、真实溢出裁剪、空缺图层、非法文件名、重名、错误尺寸及 RGB 图误用。复核 work36/final/app 中上述两个生产文件，与当前工作树逐文件 SHA-256 一致。

## B　限制

两组独立副本来自升级前已完成分层的真实产物。旧报告不含新引入的明确补画区间，因此无法从旧文件还原所有同色补画来源。对于新结果，未提供明确操作掩膜且像素值恰好与输入相同的其他修订，仍无法仅靠最终图判定其语义来源。

额外的全新分层试跑使用 work34/dewhite.png。第一次因内存保护未启动，见 fresh.log。第二次按 1100 MiB 单进程上限启动，运行环境切换后 fresh2.log 仅保留到衣物层拆分，未留下完整 layers.json 或退出码。该次不计通过，不能将上述副本回读当作一次端到端新分层验收。
