# 0.10.15 单图衣领与腕口分层验证

**A 限定样本已实测，C 跨画风质量仍需复核。** 本轮仅修改 core/segment_engine/part_split.py 接线，添加 garment_edges.py、test_garment_edges.py。无 PSD 读取、素材名称、固定坐标或模板注入到产品推理。请确保发布清单包含新模块。

- 手部以已有左右腕部提示、面部肤色和手臂末端的连通区域为起点。估计前臂倾斜方向，沿局部轴投影寻找深色衣料上的横向亮边，重新分配前臂、袖口和指尖。抬手、对比度不足、手套和不可靠边界保留原流程。原有折臂分支未改。
- 衣领沿颈部已有锚点向下查找连通、跨中心、双侧对称的较深领结。排除整片深色上衣、门襟、单侧或孤立图案。仅在衣物掩码内恢复封闭亮面和中心饰物。

## 实测

`segmentation-025/capture.py` 使用 installed-0.10.14 的 Python 与模型、当前仓库源码离线专业 CPU 实测用户提供的 499×1024 扁平图和 Nova、Kenney-female、Lucy 四图。两线程，日志 capture.log，退出 0。replay.py 对同一批真实模型输出执行安装版和当前版的衣物步骤。后面三图所有结果逐像素一致，比较限于此步骤。replay.json 记录改动像素数。

`segmentation-025/actual.py reference` 在相同安装环境中实跑完整专业 AUTO，退出 0，86.047 秒，46 层、40 可见、5 层 LaMa。日志 actual.log，结果 reference-cpu。随后独立 measure.py 使用画师 Alpha 代理比对新旧版本最终 PNG 图层，不参与推理。比较方法和不确定性见 reference_024_result.md。

|画师代理区域|原 IoU|新版 IoU|
|---|---:|---:|
|双手|0.50107|0.96450|
|袖及臂|0.85254|0.93673|
|领口|0.17325|0.84579|
|上衣|0.70585|0.79571|
|静态轮廓|0.99924|0.99942|

画面左手参考像素从 113/1059 到 1055/1059，右手从 1062/1065 到 1064/1065。仍有 73 个袖部参考像素归入手层。领口从 531/3018 到 2693/3018。头发 IoU 从 0.90731 到 0.90727 略降，尾巴和耳仍未分出。头发、裙摆和复杂动作未在本轮修改。以上是一张调试图的前后对比，不能推出一般准确率。详细输出为 comparison.json、measure.log 和 edited.png，后者显示衣物步骤局部图。

测试日志 pytest-c.log 对应 core/segment_engine 下 test_garment_edges、test_garment_midline、test_folded_arm、test_anime_body_boundaries、test_limb_caps、test_segment_custom、test_standard_hierarchy、test_garment_completion 八组 pytest，88 项通过，退出 0。此前默认 TEMP 权限影响 9 项夹具，改为工作区新建 --basetemp 目录后全部通过。未改安装器和打包文件，未提交。
