# 0.10.15 本地画师遮罩辅助工程

所有生成文件保留在 `acceptance/guided-025/`。使用用户提供的 PSD 和本轮单图 CPU 输出，仅供本地核对。本次没有修改产品源码、安装器、旧版本试验或输入素材。

## 入口

- 可以再次交给 Studio 的项目为 `guided-025/native-input/project.json`，图层目录和口型元数据位于同级 `layers/`，相对路径可随项目一起复制。
- 已验证的可编辑包入口为 `guided-025/Packages/pygmalion_model_pack-a0c48bac-612b-41e8-8b94-36e77e161681/native_model.json`。请保留整个目录，包括 `pygmalion-project-mFHiKh/project.json`、原生网格与 PNG。包内 `pygmalion-zemESb.psd` 可用于独立编辑。官方 Cubism 就绪标记为 false。
- 并排检查图为 `guided-025/ownership.png`、`guided-025/changes.png` 和 `guided-025/readback.png`。回读渲染的 240 帧无声 PNG 在 `guided-025/restored-025/`。

## 遮罩与工程

基于 `segmentation-025/reference-cpu` 的 46 层。复用之前核对过的用户分卷，重新从内存读取同一 PSD 的可见通道，核对文件摘要和节点树。保留新版手、袖口和领口中与画师材料相符的像素。两侧手分别已有 1055 和 1064 个对应正确的材料点，袖口已有 1318 和 1304 个。纠正遗漏与误分，保留新版原生的上臂、小臂划分，包括 1946 个与画师袖片边界不同的肘部像素。在手上方排列袖口，在领口上方排列前发。

独立增加鲸尾、双耳和背后左右飘带，分别使用 Tail、EarL/EarR、SkirtCloth 原生绑定。背后组的 23 个后颈像素按实际位置保留在领口。最终 51 层，其中 45 个默认可见。修订了 23925 个可比较前景像素的归属。在记录有遮挡的区域使用可见边缘颜色作有限延展，共 55969 层像素，重叠位置可重复计数。没有提取或导出原画师隐藏 RGB。原始 5 层 LaMa 补图的指标属于修订前自动结果，保留对应来源。以同一辅助遮罩复核，手部、袖部、耳和尾的归属与所用参考一致，领口交并比 0.99244。这是按同一画师材料编辑后的符合度，不能用来估算其他立绘的自动精度。

静态合成图的 Alpha 和全部可见像素 RGBA 与输入一致。完全透明处 748 个像素的不可见 RGB 被清零。针对原生软件逐通道双线性采样，单独在服饰、头发等层外缘填入 1 像素最近邻颜色，保持 Alpha 为 0。原生工程保存回读验证了该处理能保留。第一帧裙面抽查横带，横坐标 164 到 207，行 323 和 336 的平均 RGB 从 203.80、214.45 改为 244.36、251.94，与相邻行接近。同一动作加边前后 240 帧的 Alpha 完全相同。此项是项目内像素修订，未改变软件渲染器。

## 可复核结果

使用 `studio-main/native/studio/target/release/pygmalion-studio.exe`，SHA-256 为 829a973be11d2cb42c2b8b1b5f7eb0783392fe37b0dcf59a796607cf5a2508fc。调用 --render-project、--pack-project，再以 native_model.json 调用 --render-project，均退出 0。不是安装目录验收。

- `verify.py` 验证了 51 层原生 PNG 像素、ID、路径、状态和编辑来源。psd_tools 独立读取 51 层 PSD，名称、顺序、还原偏移后的 Alpha 和可见 RGBA 均一致。口腔沿用未修改的隐藏合成层，jaw_v1 在原生网格中生成了 8 个 ParamMouthOpenY 关键形态。
- 保留 `motion-study-024/native-input/project.json` 的 16 通道 4 秒动作，60 fps，画布 499 × 1024，渲染 374 × 768。打包前后 240 帧逐帧文件摘要一致。首帧 56766 个顶点、108480 个三角形、9 条物理链。共 239 次画面变化，无未映射参数、翻转三角形、触边帧或超出源画布网格。
- 相同图层与动作，仅去掉 jaw_v1 标记作对照，240 帧中 88 帧发生变化，共 14442 个像素样本，全部位于口部的 [178,178,202,199) 范围。实际张口明显收窄，是否符合角色风格仍需人工审阅。
- 在中性轮廓内缩 7 像素的固定区域统计 Alpha 小于 128 的平均像素。0.10.15 纯自动版与本修订版对比，肩颈 220.537 降至 78.521，腰部 76.533 降至 3.004，裙部 313.046 降至 265.746。对照前一版 0.10.14 遮罩辅助成果，腰部与裙部持平，肩颈均值从 78.500 略升至 78.521，全图闭合透明区均值从 748.504 略升至 749.054。双耳、发梢、衣服边缘仍有细缝，透明区域含正常运动负空间。本次没有覆盖大幅舞蹈。

`guide025.py` 与 `build.py` 生成私有项目，`controls.py` 生成纯自动及无口型拟合对照。命令行、版本摘要、stdout、stderr、耗时和退出码见 `cli.jsonl`。详细可读证据在 `metrics.json`、`gaps.json`、`controlled.json`、`verified.json` 及 `restored-025/motion_render_report.json`。其中 guided-v1 与最终 guided-v2 仅相差零 Alpha 的颜色延展，`controlled.py` 逐帧确认 Alpha 一致，故 gaps 的 guided-v1 统计也适用最终版。
