# 双侧可见眉线恢复及眼部合成验证

2026-12-30 · Windows x64 · Python 3.14.7 · CPU · 仅本机资料。下列证据路径从 `../acceptance/` 起算。

## 按条件启用

`scripts/studio_segment_52.py` 仅在 `professional` 与 `professional_lined` 调用 [可见眉线恢复](../../core/segment_engine/brow_recovery.py)。一般模式、快速模式和既有眉层保留原流程。输入必须为同尺寸硬遮罩，具备脸和双眼，既有合并眉区至多 3 个像素且无独立眉层。检测按双眼位置与间距定位两侧搜索区，检查上下皮肤、原色反差、细长形状、两侧高度与颜色。若一侧缺少依据、发现多条候选、连到眼主体或被其他部件覆盖，返回原输入。不会从一侧镜像另一侧，也不会补造刘海下方的眉毛。

通过时，按现有角色坐标将图像左、右分别交给 `eyebrow_R`、`eyebrow_L`。从脸、脸部阴影及眼部遮罩扣除已分配像素，将孤立眼部小块周边的皮肤还给脸。合成器阻止眼白和虹膜闭运算侵入眉区，保留脸底透明度，并依据眉线上下同列原有皮肤补脸。检测框、来源像素数、插值数量与需复核说明写入 `layers.json` 和 `summary.json` 的 `parsing.brow_recovery`。检测失败时不写成功记录。

## A · 已验证范围

- 退出 0。执行 `python -B -m pytest -q -p no:cacheprovider core/segment_engine/test_brow_recovery.py core/segment_engine/test_iris_colour.py core/segment_engine/test_eyelid_arc.py`，26 项通过。见 `brow-026-tests.log`。
- 退出 0。执行 `python -B -m pytest -p no:cacheprovider -q live2d_builder/test_layering_rigging_fixes.py -k "blink or eyelid or eye_ or head_assembly or boot_cuff"`，旧有眼皮、眨眼和绑定回归选中 6 项均通过，其余 20 项未在此命令执行。见 `brow-026-legacy-tests.log`。
- 退出 0。执行 `python -B -u ../acceptance/brow_026_replay.py Nova Lucy Kenney-female reference`。复用 `segmentation-025/*.raw.npz` 中的原图与本机推理所得细分遮罩，另取对应旧导出阴影。固定推理入口，重新执行相同脚本内的拆眼、合成、经典补画、层级与 PNG 写出，对照组仅关闭眉线恢复。参考 PSD 预览使用防露缝模式，其他三图使用精细模式。见 `brow-026-replay.log`、`brow-026-0ijqwvxa/`。
- 退出 0。执行 `python -B -u ../acceptance/brow_026_check.py`，回读 PNG 和清单。见 `brow-026-audit.json` 与 `brow-026-review.png`。局部 RGB 平均绝对误差按清单合成相对原始 RGBA 的眼眉矩形计算，各通道范围 0 至 255。矩形坐标在 JSON 中。

| 立绘 | 导出层数前后 | 可见眉像素 | 局部 RGB 平均绝对误差前后 | 眉区中性合成相对原画最大 RGB 差 |
| --- | --- | --- | --- | --- |
| 参考 PSD 预览 | 47 → 47 | 未拆 | 1.016 → 1.016 | 全部 47 层与对照相同 |
| Nova | 46 → 48 | 89 | 1.735 → 1.445 | 2 |
| Lucy | 38 → 39 | 290 | 1.933 → 0.858 | 0 |
| Kenney-female | 37 → 37 | 159 | 4.875 → 4.140 | 0 |

三组共 538 个眉像素，输出眉 PNG 原色和透明度逐像素一致。眉区与已导出的眼白、虹膜、瞳孔及闭眼图没有非透明像素交集。脸底同位置保留原始透明度，颜色均已替换。Nova 有 1 个眉像素沿用一般脸底补色，其余 537 个使用上下皮肤采样。Nova 的原图半透明像素叠加后，中性合成透明度最大差为 2。

## A · 隐藏闭眼图

在已确认眉对的精细模式下，合成闭眼图时单独处理透明度 250 至 254 的眼像素。保留共享眼部锚点和一般模式的原判据。眼皮颜色取同图面部皮肤中位色，允许在原皮肤遮罩内校正眼周两像素内的异色残留，闭眼图在静止状态隐藏。覆盖面积和数量写入 `parsing.brow_recovery.hidden_lids`。

对比前一次眉层已拆、尚未校正闭眼的同输入输出 `brow-026-7vsf3242/`。执行上述检查后，仅三组共六张隐藏眼皮图发生变化。四组睁眼合成 PNG 完全一致。静态切换对比见 `brow-026-blink-review.png`。

- Nova 双眼覆盖从 125、133 增至 489、480 个像素。额外 711 个近不透明像素均仅反映在闭眼图。
- Kenney-female 眼皮由偏白的 RGB(235, 214, 204) 改用角色本身的 RGB(191, 121, 88)。
- Lucy 双眼周边分别校正 74、83 个皮肤像素，闭眼图仍可见少量浅色边缘。

## B / C · 限制

- B。回放复用已捕获的真实推理结果。未重新运行大模型、安装包或外部宿主，也没有验证实时眉参数变形。
- C。眉层只含有证据的可见部分。刘海遮挡、缺少双侧证据、极浅眉、较大倾斜、细小或复杂妆容仍需人工核对。眼眉局部指标不代表整幅立绘质量。
