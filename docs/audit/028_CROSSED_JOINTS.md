# 交叉袖口、举手归属和折肘重叠

2026-12-30 · Windows x64 · Python 3.14.7 · CPU 单线程局部回放。验收文件路径均以仓库同级 `../acceptance/` 为起点，私有素材和验收图片留在本机。

## 问题和改动

历史 `batch-026b-stage-026b-oeen2at3/job-2.json` 同时报出 `arm:R` 与 `hand:L`。前者已有上下两张 PNG，清单标记需要人工复核，静态重叠率约 0.28，超过 0.25 检查值。后者仅见横臂袖口，源图左手掌受遮挡。

[交叉袖口检测](../../core/segment_engine/crossed_joints.py)在已有左右臂、举手及躯干硬遮罩上检查腕部接触、深浅两侧材料、肘部边缘和袖口缝线。只有满足双边轮廓、遮罩连通性及原有折臂材质检查时才转移可见像素，支持镜像。无法判定时返回原输入。举手矩形误收的暗色肩袖部分归回手臂，横臂末端的白色腕片独立为 `cuff_L` 或镜像侧。报告保留 `unverified_hand` 和 `review_required`。

[折臂切分](../../core/segment_engine/part_split.py)对单侧举手且另一侧腕片同时接触两臂的情况，保留上衣补画范围与肘部连接所需的原前景像素，去除从直臂分割重复带入的上臂材质。材质检查不通过时回退至原前景。维持原质量阈值和人工复核标记。

## A · 遮罩、静态合成和局部接缝

- 退出 0。执行 `python -B -m pytest -p no:cacheprovider -q core/segment_engine/test_crossed_joints.py core/segment_engine/test_folded_arm.py core/segment_engine/test_garment_edges.py core/segment_engine/test_garment_completion.py`，44 项通过，见 `crossed-027/tests.log`。
- 退出 0。执行 `python -B -u ../acceptance/crossed-027-replay.py`。以 `capture-brow-026-Lucy-1536/captured.npz`、`segmentation-025/Lucy.raw.npz` 为源，固定已捕获推理遮罩，复用工作区 `_build_layers` 精细模式与经典补画。对照组只关闭新交叉袖口检测。结果见 `crossed-027/replay-9mp7u_wn/report.json` 和 `crossed-027/run.log`。执行 `python -B ../acceptance/crossed-027-review.py`，退出 0，输出 `crossed-027/comparison.png`。
- 两种分辨率下，拆分前后原遮罩并集完全一致。新袖口 PNG 中归属该层的原像素 RGBA 逐一相符。原手臂区域内源透明度大于 8 的像素合成后均仍大于 8。右肘局部重叠圆盘在 0° 及正负 10°、20°、30°、60°、90°、135° 共 13 个角度的旋转接缝检测未发现裂缝。Nova、Kenney-female 和参考 PSD 预览的旧遮罩均未触发。

| Lucy 长边 | 原层数 → 新层数 | 举手归回上臂像素 | 可见腕片像素 | 右臂 PNG 重叠率前后 | 手臂区域 RGB 平均绝对误差前后 |
| --- | --- | --- | --- | --- | --- |
| 1536 | 38 → 39 | 690 | 1905 | 0.28215 → 0.21093 | 0.7752 → 0.7665 |
| 1024 | 37 → 38 | 278 | 869 | 0.22140 → 0.18005 | 0.7141 → 0.7136 |

此表采用原始精细模式，不含历史生产包的上衣衬底。PNG 重叠率以两层透明度大于 8 的像素交并比计算。与对照相比，两档静态合成的手臂范围内分别有 108 和 14 个像素变化，保留小面积遮挡重叠。

## C · 左手来源核查

执行 `python -B ../acceptance/crossed-027-source-check.py`，退出 0。检查本地授权素材 `../validation-013/licensed-art/lucy.zip`，作者 Viktor Hahn，许可证据为包内 `license.txt` 所附 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。仅作局部裁切、矢量栅格化和标注。见 `crossed-027/source-check.png`、`crossed-027/source-check.json`。

`Lucy.png` 与归档内 `lucy01.png` 的 RGBA 一致。六个姿势变体未提供能独立还原左手指形的图。Krita 原工程 `lucy.kra` 内的 Hand 组对应举起的右手。检查 `kate/layers/layer103.shapelayer/content.svg`，`shape01` 只有白色腕片，未见完整手掌或手指轮廓。按 SVG 画布 1.5 倍栅格化并取透明度大于 127 的轮廓，腕片 7722 像素中有 3715 像素与遮挡它的右前臂 `shape11` 相交。该比例仅用于核对源路径，未将其注入分层结果，也未把腕片当作手掌。

## B · 待独立核验

本次验证复用真实遮罩，未重新执行大模型或外部宿主。局部折肘检测不涵盖全身运动、遮挡后方材质、手指动作或最终交付质量。当前样本仍需人工复核隐藏左手与衣物接触区。
