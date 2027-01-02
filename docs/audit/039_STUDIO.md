# 039 · 以角色为单位的制作与验收

2027-01-02 开始。基线为 feat/spatial-floating-atelier 现有 0.12.3 工作树，包含进入本轮前的开发改动。未向外发布，本地工作证据位于工作树同级 acceptance/work39/。A 仅表示所述范围有产物或真实运行验证，B 表示实现待验证，C 表示部分实现或有缺口，D 表示未实现。

## 继承与基线

- 两份最新任务文本的 41 + 106 项章节索引在 requirements.json。两张新建角色和模型目标图用作设计对照。旧文档、旧验收、源文件索引见 prior-material.json、old-audits.json、source.json 与 before-status.txt。索引本身不代表已通过。
- 本机 Windows 10 19045，屏幕缩放 125%，RTX 2060 6 GB。旧验收目录已缺文件，重放无法启动服务。重新校验 0.12.3 安装分卷，在独立 stock123 目录安装。clean-baseline.log、clean-baseline/ready.png 记录主窗与子服务，退出码 0。原生基线 172 通过、6 跳过。
- 参考公皮五卷拼合校验及视频抽样见 media.json、overview.jpg。仅在本地分析用户材料。509 个参数和 131 组物理设置描述参考模型，不能用来计量软件产出。
- 旧项目保留作为只读对照。第一轮提取后的示例目录缺素材，使用 work37/Shot/Nona/project.json 完整 47 层备份代替，未修改原工程。

## 面板自增长 · C

旧版 SidePanel 对初值限宽，子内容仍把实际最小宽度传回持久状态。树行、按钮和边距参与下一帧最小宽度计算，累积挤占画布。使用独立布局边界、按工作区存储用户拖拽尺寸、让内容在内部滚动、按当前屏幕约束可用空间。查看菜单提供恢复默认布局。

- cargo test --manifest-path native/studio/Cargo.toml -j 3 --locked --offline，panels4.log 退出 0，174 通过、6 跳过。实测固定逻辑尺寸 100% / 125% / 150% / 200% 的 400 帧内容变化及双侧栏和底部面板空间边界。
- python -B runui.py panels-1280-760 panels-900-600，在镜像构建中以观测钩子替换联网更新并逐页截取原生帧。两个进程退出 0、各 10 张图。对比 old-*/layout.csv 与 panels-*/layout.csv，900 宽窗口绑定页左栏第 1 帧至第 35 帧由 276.6 → 303.8、返回后 333.4，改为保持 187.9。剩余横向区域从 74.7 增至 392.2。1280 宽保持 654。此项验证仅覆盖未拖动场景。小窗口仍有过宽控件和底栏遮挡，后续继续调整。


## 角色与制作隔离 · B，已有运行证据

- 旧版首页、生成服务、编辑视图分别持有当前名称和内容，缺少持久的本机角色标识。新建入口、项目库、四种起点、已有模型、复制、历史恢复和回收站共用 characters。每个角色持有独立目录、内容快照和生成记录。切换前检查在途工作，尝试保存，检查版本号和文件独占锁。删除只改回收站状态。
- 先前将服务侧记录直接设为生成对象会串入当前工作。现在将服务记录映射到本机角色，在本机切换后再关联。另存项目尝试将运行模型及其引用打包到项目目录。打开外部项目保存为独立工作副本。
- intake-1280-760 和 intake-900-600 两轮进程实测含空白、图片、旧 47 层项目、阻止在途切换、角色专属声音与面捕、重启，见各目录 layout.csv 和 verified-restart.txt。model-identity.log 为导入实际参考模型及其引用的隔离测试。role2.log 为调整导入逻辑后的原生测试，179 通过、7 跳过。该阶段还要验证实际生成、模型制作和跨文件夹恢复。

## 拆分与遮挡 · C

- 旧入口把拆分后端暴露为并列选择。现在由 part_split 选择，优先已配置的本地能力并检查结果，使用统一处理脚本，失败才尝试本机服务。结果核对角色和当前版本。输入先处理方向、色彩和透明度。界面收敛到「拆分部件」，重做前保留编辑版本。
- 实验假设是局部轮廓位移会露出后方未画区域。motion_support 限制在前景遮盖区内，用局部可见颜色补足支撑，原图外部不填。并非生成式模型。support02.log 记录静态对照 6 张复合图零像素差异，Atlas 最大揭层空洞比 0.1227 → 0.0811，Courier 0.1638 → 0.0901，Mender 0.0964 不变。该数值不能说明语义准确率。
- 失败样本 Violet 原先在去背景时丢头。scene_foreground 对照人像预测与外轮廓对上方结构进行局部恢复。Violet-fit.jpg、cohort/scene01/Violet-parts.jpg 复核头部恢复，24 → 37 层，原图顶部仍贴边。pinputs3.log 的输入与遮挡专项 25 通过。
- new_art.py 以相同的内置推理环境运行四次独立文生图，产出 independent 目录的 Reed、Hearth、Sapphire、Dawn。记录首轮选择需要参考图的模式被拒绝，改用从零生成。cohort39.py 通过嵌入式解释器、模型及当前脚本重做十张图，明细逐例写入 cohort/support-full/summary.json。


## 迁移、重开和校验口径 · A（本机内部制作任务）

- python -B runui.py chain-1280-760 chain-1280-760，分别退出 0。观测构建以当前代码、stock123 解释器、模型和本地服务运行。从本机生成的 Dawn 图片建立第一个角色，切换空白角色并加载 Nona 原画，真实后台拆分时拒绝切换。47 部件导出为 802664 字节的 PSD，编辑器回读部件数和尺寸一致。制作模型得到 3141 顶点，报告未覆盖像素 0，动作检测 612 帧。移动另存目录后从工作台重新打开，创建新身份。重启逐一打开三个角色，检查前两个模型路径分别位于各自项目、另一个角色保留原画。真实截图和检查输出见 chain-1280-760。
- 回放发现重开后还原指标变化。旧实现混入不可见层作为对照。现以拆分前的可见人物作为复检基准，放在图层包的 review/portrait.png，检查目录和尺寸，标注原图透明度或估计轮廓。无参考只显示接缝。角色结构图的初次拆分依据按部件保留。python -B runui.py qaFlow-1280-760 qaFlow-1280-760 再测，两次退出 0；before.json 和 after.json 逐字节一致，SHA-256 为 2f85309a1554cc0a8c8761c5635995457e3e230461024d1672cd0727d0bf6e6a。角色目录保留原件，独立编辑器兼容性另计。
- close1.log、qacheck-rs.log 两轮原生测试各 181 通过、7 跳过。透明原图拒绝替换，空工程和便携模型测试，阻止相对引用越界。qacheck.log 分层、质量、输入和制作专项 19 通过。增加退出保存失败保护及托盘显窗逻辑，异常交互仍待验证。
- 十角色 cohort/support-full 各退出 0，27 至 47 层，Cubism 运行检查返回可加载。Atlas、Nona、Mascot 的全身动作检查通过（各 612 帧）。Courier、Mender 各检测 384 帧，缺少动作片段，另外五个 612 帧样本存在模型分离或贴边。四个内置模型生成样本以 stock-extra 对照，不能将可加载等同于验收通过。


## 040 · 0.12.4 本地预览版，矢量与原分层融合

2027-01-02，沿用 feat/spatial-floating-atelier 的工作树。按用户最新要求停止 holdout.py、run_batch.py contacts1 及两条对应子进程，仅保留已有样本。未启动新的批量推理、付费图像请求或发布。证据目录沿用仓库同级 acceptance/work39。

### 实现和边界

- A（单张受控实样）原生导入 SVG，项目保存规范化路径和 PNG 预览，手工图层的再次编译不走自动拆分。新增 core/segment_engine/svg_source.py。依赖 resvg-py 0.6.0（MIT，cp310-abi3-win_amd64）及 defusedxml 0.7.1（PSF 2.0）。两种安装依赖清单均已登记。仅本机渲染，限制 4 MiB、12,000 个 XML 节点、48 层嵌套，禁 DTD、外部引用、脚本和内嵌图像。文字、滤镜与复杂复用需先转路径。路径绘制批次超预算会明确提示，保留合成画面的轮廓分析。
- A（同一实样）vector_scan 在前景内结合自有边缘分割、可用的本机语义模型、颜色闭合区域、保洞多边形和按绘制顺序解析的分组。实名几何可在完全遮挡的部位恢复原始颜色，单独计入 vector_source_runs。补全后仍输出原项目使用的 PNG、层序、来源、角色结构和检查基准。review/contours.svg 是部件边界检查图，不代表原画矢量化后纹理无损。
- B 单图、批量任务、semantic_auto 回环服务和制作脚本共用 run_segment_52。已注册 ONNX 掩码通过单通道索引图参与投票。显式选择自定义引擎、手工改层以及旧版独立后端保留。批量路径把规范化 SVG 放进本地 PNG 的 iTXt 块，重新渲染与画面完全一致才采纳。未对这些入口逐个做端到端复测。
- A（单个工程）选中部件的局部调整在后台计算，只允许应用到相同文档和同一版本。用连通色块分离和沿上层不透明区域的延伸两种方式生成临时结果，合成不等则拒绝应用。复用既有撤销、图层更新和另存。局部颜色延伸不属于生成式重绘。
- C 屈肘和长袖。早先 contacts1 数据中 Hearth 手腕高于肘部，Dawn 袖口 321 行至手腕 407 行的布料来自被误判的配饰。改用波前中心线偏折和腕部接触判断，左右手约束靠实际连接区域，手持物随前臂刚性驱动。未复测这两张的动态结果，旧版报告不能证明新版改善。

### 单次验收与构建

- Windows 10 x64，嵌入式 Python 3.12 和随包权重。在 acceptance/work39 设置 PYGMALION_ROOT=vector-bundle/app、PYGMALION_PYTHON=vector-bundle/python/python.exe、LIVE2D_MODELS_DIR=vector-bundle/models、PYGMALION_VECTOR_OUTPUT=vector-check 为绝对路径。命令 cargo test --offline --locked --manifest-path ../../studio-main/native/studio/Cargo.toml -j 3 vector_portrait_round_trip -- --ignored --nocapture，退出 0，1 通过，189 未运行，78.63 秒。见 vector-accept.log、vector-check/split.json、vector-result.json。
- docs/assets/demos/atelier-courier.svg 为本轮绘制的原创实样。512 × 768，16 组、50 个图形，27 个绘制批次，79 个闭合色块。第一次拆分 53 层，47 层初始可见，从遮挡路径恢复 60,168 个分层像素，多个图层可覆盖同一坐标。8 位 alpha 大于 8 为前景，静止合成对比输入没有缺失或溢出的前景像素，RGBA 全画布 PSNR 43.637 dB。该指标不能衡量语义正确率和动作质量。
- 同次运行中用脸部延伸 2,701 像素，颜色种子选在边缘，仅分出 1 像素。两次局部变更后静止合成逐像素不变。另存、重开和 PSD 回读均为修改后的 54 层。Pygmalion-Examples-0.12.4 单独保留未经局部编辑的 53 层工程、原生导出的 PSD、原件及部件展示图。展示图使用原始部件裁切，没有修饰像素。
- B 读回后发现眼白被再次提取虹膜以及半透明边缘重复计数。已在 part_split.py、vector_scan.py 中保护独立眼部件并按最终归属统计，验收用的种子改到腰扣内部。按用户要求不再重跑。本节 53 层数据为这两项修正前的实样。
- 最初共享 Go 缓存缺少自动生成的源码。改用独立 GOMODCACHE 并保留 go.sum 约束。go build -mod=readonly -trimpath -tags nomsgpack -ldflags "-s -w -H windowsgui" 成功。cargo build --locked --offline --release --manifest-path native/studio/Cargo.toml -j 3 成功，8 条原有未使用代码警告。见 api124.log、rust124.log。
- stage_native_candidate.prepare/assemble 校验 29,755 项旧运行资源，新增两项离线依赖。26 项必需模块可加载，DirectML 和 CPU 提供程序可用。可选 sherpa_onnx 不在运行环境。release-manifest.json 记录 30,021 项资源。refresh_app 在打包前同步两项修正，233 个 app 文件均与清单散列一致。见 vector-stage.log、vector-refresh.log。
- A（构建）Inno Setup 通过 /DLocalFastBuild 与独立目录构建，退出 0。Pygmalion-Studio-0.12.4 含一个 EXE 和三个 BIN 共 4,563,218,560 字节以及 SHA256SUMS.txt。安装程序产品版本为 0.12.4。B（安装）未执行新版安装、升级、完整动作或跨设备验收，未更改用户现有安装。
