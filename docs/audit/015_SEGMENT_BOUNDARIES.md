# 分层边界增量修复与真实回归

本轮于 2026-12-30 在现有项目上修改分层后处理，没有重构应用、替换数据契约或下载新模型。保留了其他代理的未提交改动。

## 改动范围

- `anime_body.py` 沿用已有神经分层模型与推理入口。新增低对比度靴口判断，要求双腿的材质变化、靴筒加宽和后续颜色持续性共同成立，并在小范围内跟踪弯曲靴口。
- 手部提取独立检查肤色的色度、末端位置与连通形状。白袖高光和上臂裸肤留在手臂，抬起的手指与掌部可在粗分层漏检手部提示时恢复。
- 对有抬手、横向袖子连接和充分颜色差异证据的交叉手臂，恢复被衣身误占的袖子像素，并保留横向小臂对肘部所在侧的归属。镜像输入具有相同约束。
- `part_split.py` 以脖颈接触区域定位衣领，可选原图颜色参数保持旧调用方式兼容。裸露胸口和稀疏项链不再被提升为衣领。抬手或交叉手臂时，停止从手臂包围盒底部硬切伪袖口。
- `composer.py` 仅在原有衣物细分调用中传入已有图像数组。
- `orphan_pixels.py` 为已通过接触与整体颜色相容性守卫的候选增加有限色差权重，距离仍保留完整惩罚。原层像素保持不变，新增归属互斥。

## 自动测试

命令在项目根目录执行，日志和临时文件放在可写的本机验收目录。

```powershell
$env:LIVE2D_DATA_DIR=(Resolve-Path ../acceptance/data).Path
$env:NUMBA_DISABLE_JIT='1'
$env:NUMBA_DISABLE_CACHING='1'
python -m pytest -q core/segment_engine/test_anime_body_boundaries.py core/segment_engine/test_garment_midline.py core/segment_engine/test_amodal_pixels.py core/segment_engine/test_self_split.py core/segment_engine/test_elbow_caps.py core/segment_engine/test_knee_cut.py core/segment_engine/test_standard_hierarchy.py core/segment_engine/test_visible_refinement.py core/segment_engine/test_semantic_degradation.py --basetemp ../acceptance/tmp/boundary-015-tests5
```

退出码为 0，共 131 项通过。覆盖低对比靴口、明度阴影反例、镜像交叉手臂、粗提示缺失的抬手、白袖误检、裸露胸口、稀疏项链、袖口安全回退、像素守恒及有限色差归属。4 个修改模块的 Python 编译检查通过。

## 真实流程

最终有效产物位于本机 `../acceptance/boundary-015/verified`。Lucy 的最后一次衣领安全修复保存在 `Lucy-final`，索引 `full-report.json` 已更新指向该版本。早期 `final` 和 `release-runtime` 目录保留诊断证据，不作为最终质量结果。

使用现有完整版模型目录、真实 anime-body 神经推理、CUDA 以及 YuNet。输入均为此前已授权本机使用的三张角色图，原图、缓存、图层图像和私有报告没有复制到发布目录。

| 样本 | 最终文件夹 | 图层数 | 原图可见像素 | 导出图层并集缺失像素 | 单次完整流程秒数 |
| --- | --- | --- | --- | --- | --- |
| Nova | `verified/Nova` | 46 | 171120 | 0 | 58.004 |
| Lucy | `verified/Lucy-final` | 38 | 217820 | 0 | 54.983 |
| Kenney female | `verified/Kenney-female` | 37 | 17887 | 0 | 16.801 |

三例均实际导出并回读 PNG、图层清单、层级、物理、表情及动作配置。融合后的掩码并集严格等于原图可见前景，衣物派生前后并集一致。孤儿像素最终剩余数均为 0。上述缺失指标衡量 alpha 覆盖，不能用作全部语义正确或补画美观的证明。

局部读回还显示以下改善。

- Nova 靴子区域的指定 ROI 中，原先没有独立靴层，现在靴与靴口层覆盖 13254 个原画像素，RGB 均与原画一致。该 ROI 总可见像素为 13267，剩余边缘像素保留在其他层。
- Lucy 横向袖子指定 ROI 中，小臂层覆盖由 1134 个像素增至 3922 个，RGB 与原画一致的像素由 328 个增至 3922 个。ROI 总可见像素为 4030，其余像素仍由其他层覆盖。
- Lucy 抬手指定 ROI 的 2910 个可见像素全部进入完整手层，RGB 与原画一致。旧结果中这些像素没有进入手层。

本机证据包含 `verified/full-report.json`、`verified/full.log`、`verified/Lucy-final.log`、`pixel-readback.json`、`roi-readback.log`、`pytest-final.log` 及三个最终目录内的 `review-layers.jpg`。

## 验证等级与已知边界

- A 级限于上述三张真实角色图的实际模型运行、导出回读与所述 ROI 改善。
- B 级为已有实现尚待更广输入验证的低对比靴口、抬手与交叉袖子规则。它们按可测的颜色、轮廓和连通证据触发，证据不足时保留原掩码。
- C 级仍包括任意复杂交叉姿态的通用语义推断、完全遮挡部位的正确生成、任意复杂长发的逐束切分与大幅动作下的最终美术质量。本轮没有宣称这些问题全部解决。
- 当前程序日志中的局部神经细分与闭口细分降级继续如实保留。此回归没有替代官方 Cubism 宿主、PSD 往返或安装包的独立验收。

本轮仅复用已有模型，许可登记与权重清单继续由原模型接入记录管理。未经完整标注集评估，不将这三例结果扩展为通用准确率或量产质量保证。
