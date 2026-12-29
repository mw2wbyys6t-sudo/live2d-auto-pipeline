# Pygmalion Studio 项目真实状态档案

## 侧转远眼收窄

侧转远眼收窄方向已按画布位置修正。组合姿势实测见 [九姿态对照](EYE_YAW_BENCHMARK.md)。单样例 B，整体视觉 C。

## 原生遮罩缓冲区与参考基线修正

CubismModelSession 默认使用 4 个遮罩缓冲区，保留显式指定数量，原生预览与专业参数扫描记录 mask_buffer_count。参考模型此前单缓冲时闭眼虹膜外露，相关旧视觉基线受渲染配置干扰。四缓冲下最小眼睛开度正面、左右极值的视线响应更新为 20/11/11，仍需复核。arc01 同项 0/0/0，整体视觉 C。未验证其他宿主与显存受限设备。

## 眨眼与视线联动检查

专业构建自动执行双眼开度与视线联动检查，结果见质量报告 dynamic_execution.parameter_scan.blink_gaze。缺少参数、无有效范围、空帧、最小开度仍响应、半开或默认开度无响应均提示复核。全画面变化无法判断虹膜是否越界，也不能跨角色按像素数排名。该检查已在样例与参考模型实测，整体视觉 C。

## 闭眼弧线连通性

闭眼弧线保持中央高度，在四档眼角抬升量中按相邻列连通性选择，保留透明缺口。蓝发样例右眼内角正面闭眼主线连通，仍有局部折角及外围杂点。单样例 B，整体视觉 C。

## 上睫毛归属与闭眼残线

样例上睫毛在眼白裁切线上方的连续墨色归回眼部，闭眼残线减少。右眼内角有小断点，侧转时上眼线有阶梯。眼部边界变化还影响头部网格，需复核跨姿态稳定性。单样例 B，整体视觉 C。

## 眼睑肤色衔接

合成闭眼图使用眼周肤色渐变，过滤透明、睫毛和虹膜残色后以脸颊中位色回填。蓝发样例眼睑色块减轻，眼角浅边和上方残线仍可见。单样例 B，整体视觉 C。

## 半眨眼虹膜形状

受同一眼白裁剪的双轴视线层在眨眼中段共用纵向补偿，缓解虹膜和高光被压扁。蓝发样例全睁和闭眼画面未变。侧转时眼睑肤色块、眼角浅色边缘仍在，单样例 B，整体视觉 C。

## 细闭口线的张嘴轮廓

细闭口线合成的口腔在张大时减小嘴角下移。蓝发样例中性全开网格嘴角与中央高度比 82% → 59%，九种闭口姿态原生帧未变。局部红色像素计数仍有回落，未验证真人语音同步或其他角色。单样例 B，整体视觉 C。

## 下颌描边的像素归属

蓝发样例原画中沿下颌明暗交替的 21 个像素改为跟随脸层，抬头时颈侧虚线变淡。两种分辨率各 183 帧下颌固定区未见 alpha<128，不涵盖侧倾、衣领及其他角色。下巴边缘仍有锯齿，脸、颈及上衣补绘保留复核标记。单样例 B，整体视觉 C。

## 抬头转向时的颈后重叠

人像后发沿衣领有支撑的边缘向颈后延伸，最多覆盖颈宽四分之一。蓝发示例 680×1020 抬头转向扫描 183 帧中，局部 alpha<128 的帧从 40 降到 2。X=29、30 且 Y=30 时各残留一个点，仍有发色接缝及颈部点状纹理。单样例 B，整体视觉 C。

## 下颌与颈侧遮挡

人像分支按可见颈宽限制上颈补绘，在脸和衣领后方延长同侧后发。蓝发示例 25 姿势固定下颌区域低透明度像素累计 38 → 5，X/Y 同为 +30° 时 1 → 3。静态分层合成未变。极限角度发色接缝、颈部点状纹理和衣领附近空隙仍需复核。单样例验证 B，整体视觉 C，不能据此认定达到参考模型质量。

## 后发内缘衔接

后发补绘沿发束纵向平滑，保留 1.5 至 4 像素接触带。强色相发束只沿用颜色相近的边缘采样。蓝发示例双侧后发补绘警告消失，内侧折角减轻，局部明暗接缝及原图标注线仍可见。680×1020 特定侧倾下肩旁已有空隙边缘有一像素透明变化。整体视觉 C。

## 长后发遮挡区纹理

长后发按可见粗细缩减外部补绘，沿倾斜方向连接上下都有发束支撑的遮挡区。传统补绘对长发按同一方向取样，降低衣物杂色。单个蓝发全身样本肩外侧模糊色带缩小，内缘折角、细小杂点和原图标注线仍在。两侧可见源像素及静态合成不变，原生渲染有局部差异。整体视觉 C，尚未证实其他画风和发型具有同等效果。

## 后发和侧后发纵向物理

后发主束和侧后发新增两条点头纵向摆链，左右侧束共用纵向参数，保留各自横摆。长发网格上方 28% 的控制点不加纵向位移，发梢位移限制为发高 3% 且不超过 12 个画布单位。示例只有右侧后发独立层。大幅侧倾仍露出肩外侧模糊补色和原图标注线，整体视觉 C。

## 前发小幅回摆

前发纵向摆链降低归零阈值并重新调整摆长、阻尼和输出幅度。七档往复、三档单次轻点头参与校准。另三档反向小幅点头独立验证，绝对峰时刻与参考前发纵向参数一致，末次超过峰值 5% 的时刻相差至多一帧。该指标仅描述单轴参数，后发、侧发和画面细节仍需改善。整体视觉 C。

## 前发回摆时序

前发点头回摆使用单段摆链。七档正弦输入下与参考主前发纵向参数的绝对峰时刻相差至多 1 帧。三档未参与调参的单次轻点头回摆仍短，不能从归一化曲线推断像素幅度或整体视觉达标。整体视觉 C。

## 前发纵向物理

前发增加 ParamHairPitch，发根固定，发梢纵向位移按深度平方增加，极值为发高的 4%。点头不再给前发、后发和侧发横摆链输入。左右刘海共用纵向链。参考模型与当前模型的峰值时刻仍不同，后发及侧发没有独立纵向链。整体视觉 C。

## 下眼缘分层

新分层流程把靠近眼睛下缘中段的浅色过渡和暗线从脸层移到眼白层。仅对布尔脸部掩码、有足够暖色皮肤样本且能拆分虹膜的眼睛启用。单例半闭眼残点减少，仍有浅色边缘及原图亮线。静态合成一致，Core 睁眼存在局部采样差异。整体视觉 C。

## 闭眼时隐藏眼球残影

有同侧独立眼睑、标准开合参数和 EyeBlink 绑定的眼部网格，在开合度 0 至 0.12 之间淡入。保留非退化的变形网格及眼球 XY 键形。单样本完全闭眼时未见视线变化透出，半闭眼仍有原始轮廓残留，整体视觉 C。

## 注视方向验收

生产验收检查已导出的 ParamEyeBallX、ParamEyeBallY 双轴网格各行各列的顶点均值移动方向。反转、停滞和缺帧阻断验收。无此类网格时不执行，不能证明眼部拆分完整。gridcheck 复用 gazeup 模型，整体视觉仍为 C，32 项待复核，2 项未运行。

## 纵向注视方向修正

新导出模型的 ParamEyeBallY 正值向上。gazeup 在 Core 与网页网格计算中方向一致，旧模型需要重新导出。双眼可见位移仍有差异，整体视觉 C。32 项待复核，真人重定向和桌宠未运行。

## 注视输入释放

指针释放 B。桌宠禁用跟踪时重复清除不会重新占用注视输入。生产与工作台预览共用主指针处理，离开、取消、触摸结束及失焦时清除。已验证播放器更新与混合器恢复基础偏航，真实窗口事件、浏览器渲染和桌宠宿主仍待验证。整体视觉 C。

## 注视回中和重复姿态校验

确定性重复帧校验 B。相同输入渲染漂移、默认姿态残留将记为失败。物理动作及真人输入不参与严格重复比较。网页控制器释放前输出一次全零并重置速度。真实鼠标事件、桌宠及真人重定向仍待验证。posecheck 沿用 smoothcap 模型，整体视觉 C。

## 膝部外轮廓

膝部重叠区 B，整体视觉 C。导出时按小腿上端宽度收圆有不透明小腿覆盖的大腿补绘边缘。分裂的切口或过长重叠不裁。单角色大角度屈膝外轮廓改善，内侧仍有短黑线，未验证多角色与真实动作捕捉。smoothcap 为待复核候选。

## 膝关节定位与重叠纹理

膝关节定位 B，整体视觉 C。轮廓和颜色同时支持时将切线移至膝盖阴影下方，其余保留中点。单角色左右枢轴 y 由 669 调至 659、658。导出时减弱膝部重复纹理，正向大角度的膝盖阴影保留改善，外侧折角和交叉遮挡仍需复核。kneefade 仍为候选，真人重定向、桌宠未运行。

## 细嘴线和鼻部边缘

细嘴线与鼻部静态保真 B，整体视觉 C。仅处理短边不超过 4 像素的嘴、鼻图层新增外扩区域，保持网格和原始墨线。细嘴线对应的隐藏合成口腔靠近唇线并收短下沿。单角色验证，最大开口仍略尖，口型连续性和不同画风待复核。lipcurve 为候选。

## 转头轴向与下巴轮廓

头部轴向 B，整体视觉 C。新导出模型的 ParamAngleX 驱动左右转头，ParamAngleY 正值抬头。标准 HeadRig 细分共享网格，脸中央比脸侧多移动。下巴墨线由颈部回归脸层。单个全身样本验证，既有模型需重新导出，曾交换输入轴的下游配置需核对。极端组合角的远眼、发丝交界和口型仍需人工复核。真人重定向、桌宠未运行。

## 长发遮挡区补色

后发经典补绘对高对比长发按可见发丝近邻延色、轮廓距离加深。蓝发样本两侧补绘内容分数由 0.3565、0.3620 提升至 0.5303、0.5189。肩旁仍可见模糊和发尾钝边。静态合成一致，运行时有局部像素改变。lockshade 仍为待复核候选，整体视觉 C。

## 腰侧发丝归属

同一蓝发全身样本中，镜像长发分离后将全片紧邻发束的微小裙装碎片归回头发。侧倾时腰侧散点明显减少。仍有三块独立裙装碎片，后发补绘纹理扁平问题未解决。整体视觉 C，fringe 待复核。

## 长发侧倾补偿

整体视觉 C。长后发、侧发在标准头部层级下按自由垂长补偿侧倾，保留摆动轴。单角色验证发梢外甩减轻，仍能看到发尾补色块、腰侧残点及膝部折角。32 项基线抽查未替代人工验收，真人重定向及桌宠未运行。drape 仅为候选。

## 彩色虹膜和注视幅度

注视分层 B，整体视觉 C。高对比眼区优先识别紧凑彩色虹膜，缺少证据时回退亮度分割。根据同侧眼白宽度调整水平移动幅度，限制在原幅度的 1.55 倍内。单个蓝眼角色验证，灰眼、复杂高光和大角度遮挡仍需更多样本。32 项有自动证据待视觉复核，真人重定向与桌宠未运行。

## 眼角编辑与身体渲染稳定性

局部修改稳定性 B，整体视觉 C。裙摆优先按颈部和上衣确定中线。有边距且最大尺寸为 4 的倍数时按 4 像素单元为图集预留空间，保留原纹理尺寸。单样本身体区域对眼角调整的敏感性降低。其他素材可能增加图集占用，头部区域仍有预期和待复核差异。32 项待复核，真人重定向和桌宠未运行。

## 闭眼轮廓和眼角分层

闭眼轮廓 B，整体视觉 C。用主眼区拟合抗锯齿弧线，眼角邻接脸部的小块单独归属。单例左眼外侧肤色块消失，偏航时远侧眼仍有锯齿，原图亮线保留。静态分层合成不变，Core 静止帧仍有差异。32 项动作待复核，真人重定向和桌宠宿主未运行。

## 合成口腔与嘴角联动

口型联动 B，整体视觉 C。合成口腔随唇线弧度和宽度同步，开合 0.08 至 0.16 淡入。原画已张嘴的口腔保持原开合绑定，唇线弯曲上限适用于通用嘴部形变。单样本静止帧一致，仍有小尺寸唇线像素化、左右闭眼轮廓差异。32 项动作待复核，真人重定向和桌宠未运行。

## 弯肘重复描线与图集透明度

手臂切分 B。原画的短描线位于两个刚性分段共同区域时，优先在裸露臂长 5% 内寻找均匀的圆弧切分处。只移动切分与绑定位置，保留原图线条。图集零边距半透明像素修复有独立测试，当前示例有边距。整体视觉仍为 C。

## 上下臂圆弧衔接

肘部端点优化 B，整体视觉 C。宽度足够时优先搜索上下臂共用的圆形重叠，保留原接缝检测和不规则轮廓回退。单张全身立绘的抬臂和横臂方角已改善，仍有内侧短暗线。32 项待复核，真人重定向和桌宠未运行。

## 腰部补全和原图亮行复核

腰部补全 B，动态视觉 C。传统补全在有腰带和连续上衣边缘时延伸局部色彩。示例原图自身含浅色横线，保留原始可见像素后实测动作中仍可见。输入分析增加高亮行复核信息，可能包含正常设计线条，不作自动拒绝依据。32 项待复核，2 项未运行。

## 后发、袖口与前臂分层

分层 B，整体视觉 C。近似对称的正面角色可利用发色、轮廓和对侧已有后发证据纠正服装误分。只改可见像素归属。短前臂间隙要求上下两端均有同色手臂支持。已回读单张示例 PNG 和 PSD，尚未建立不同画风、侧脸和复杂袖型的泛化结论。

## 组合动作与物理响应复核

物理检测 B。组合动作加入头部和呼吸，按物理字典识别多语言组名，排除零权重关系并记录静止输出。阶跃首帧直接到位不能作为延迟证据。视觉质量 C。组合动作出现脸侧、腰侧残片与手臂遮挡异常，需追查分层归属和遮挡补全。真人重定向和桌宠宿主仍未运行。

## 九姿态眼口响应和侧转透视

B。专业模式现检查九姿态下的眼口响应。单样例双向侧转时眼部响应比例更接近目标，视觉自然度、跨角色和真实宿主仍待复核。私有基准已在隔离工作区读取，之前的待输入状态已解除。

## 2026-12-27 · 专业生产复测（接续 f262896）

- A 限单例产物。锁定版 ISNet 前景下恢复了被轮廓修正丢弃的两只手。PSD 与网格各 40 层。专业生产的质量状态由 blocked 变为 review_required，qualified=false。
- B 手部网格。局部采样加中心线取点消除了右手矩形兜底。左手仍覆盖 194 个透明像素。两侧均须继续验证极端腕姿和遮挡。
- B 参数。专业模式按照 Core 表测五档响应，46 个承诺参数均有可见变化。另 6 个可选参数没有独立图层，未计为已实现运动。
- C 视觉质量。学习式前景后仍用颜色规则划分部件。四层补图、闭口拆分和头部空间感待修，示例残留标注线。参考包尚未传入，参考对标和泛化结论待定。

## 2026-12-27 · 生产与参考对照第一轮（基线 271673b）

| 范围 | 等级和证据 | 下一项验收 |
|---|---|---|
| 生产阶段与运行时 | A 限 Linux 单角色。五阶段完成，40 层 PSD 回读，40 个网格，Core 一致性、待机曲线、物理回读通过 | Windows 独立安装、旧版升级、编辑器与直播宿主 |
| 分层、补画 | C。缺前景权重，退化到颜色规则，rig_ready=false。嘴部拆分受限，后发、颈、脸和上衣的推断区域待复核 | 用带标注的多角色样本对照，检查转头时遮挡与断裂 |
| 网格与权重 | B。单例覆盖、缺层、重复三角面、非流形边、退化面与权重检查通过 | 细线、边缘、补画区域以及运动极值下 UV、翻面与形变复核 |
| 参数、动作和物理 | B。52 项五档扫描中 46 项可见变化。32 项动作矩阵结果待人工复核，真人重定向及桌宠矩阵项未执行 | 核对未响应部件是否存在，检查真实输入、惯性、穿插和视觉自然度 |
| 桌宠 | B。Python 图层窗口在 Linux 虚拟显示实跑。Rust 桌面入口、透明窗、托盘和面捕待实机验证 | Windows 原生工作台导入并启动桌宠 |
| 装配 | B。应用源码子树通过审计。安装器、模型和随包 Python 的完整装配待复验 | 干净机器安装及清单核对 |
| 参考模型 | 待输入。传输限制使原包未进入工作区。参考模型各项指标均未知 | 分卷到齐后验证连续编号、总长度、ZIP 目录和逐文件 CRC，按可编辑工程或运行时资料分别建立档案 |

本轮沿用 work 分支。审计范围限上表，完整软件交互、批量成本及跨角色泛化仍待验证。

## 2026-12-20 全部远端分支合并入 main

- 合并 A（已推送 `origin/main`）：`dev/20261219`、`trae/agent-xL2pzO`、`trae/agent-gSzzrG`、`trae/agent-8b7501c4c028872a`、`trae/agent-TPnisX` 与两个 dependabot 分支均已合入 `main`；全部 `origin/*` 分支相对 `main` 领先提交为 0。详见 EXECUTION_LOG 2026-12-20。
- 回归 A/B：Go `go test ./...` 通过；Python 177 passed + 4 subtests，2 项失败因本机缺 `sklearn`，`fastapi`/`psd_tools` 缺失导致 2 个测试文件未收集，`web` 构建未跑（缺 `node_modules`）。

## 2026-12-19 合并与交互/漏洞修复增量

- 合并状态 A（限本地 Git）：`trae/agent-xL2pzO` 与 `main` 同指 `ece0fb2`，快进合并结果为 Already up to date；未推送。
- PSD 导出 A（限 psd-tools 1.18.0 回读）：AUD-015 修复后 Python/Go 真实 roundtrip 通过，透明合并预览 alpha 恢复；Photoshop/Cubism 宿主未复测。
- 工作台交互 A（限 1280px 浏览器实测）：菜单下拉可见可点、错误空态横幅消失、「去写提示词」聚焦、桌面失效抽屉按钮隐藏；见 PROJECT_ISSUES INT-001~004。
- 对话页 A（限浏览器实测）：欢迎消息时间戳不再造成 SSR/CSR 不一致，`/chat` 控制台 0 error/warning，离线兜底回复链路正常；见 INT-005。
- 生产依赖漏洞 B：semver 提升至 7.8.6 后官方 registry 生产 audit 0 漏洞；本环境镜像 audit 不可用，构建期 picomatch 仍待上游修复。
- 回归：Go 全量、go vet、Python 50 项、TS 58+8 项、类型检查、Next 构建均通过；完整记录见 EXECUTION_LOG 2026-12-19。

## 2026-12-15 眉毛多证据判定 + 4K 非等比锚点回退（优先于同日及此前条目）

- 改动范围 A（限本机静态核对 + 真实跑测）：`core/segment_engine/self_split.py` 的 `_carve_face_features`（眼白定眼顶、眉带重写、左右眉累加、成对性闸门）、新增 `_brow_candidate`、`_box_skin_coverage` / `_head_band_anchors` / `_validate_anchors`、`report["anchors"]`；`core/segment_engine/test_self_split.py` 12→17 项。未动 `moc3` 编译器、Cubism 官方 Core 验收链路、许可清单与发版流程。
- 眉毛 B（合成透明画布为真值口径，有/无 YuNet 两配置一致）：无刘海 180px / precision 1.0 / recall 0.562 / 质心误差 0.0px；刘海在眉上方 276px / precision 0.652 / recall 0.562 / 质心误差 2.1px；刘海压住眉 → 不输出眉毛层。demo 有刘海两配置都**不输出眉毛**（改动前 15~433px 刘海碎片，对人工眉框 precision 0、质心误差 11.6~14.8px）。修正此前「isnet 眉 36px 是缺陷」的判读：那 36px 落在两眉之间的中央发丝上，**不是可用真值**。
- 4K B（3840×2160，demo 放大，CPU）：等比画布改动前后逐项一致（15 部件 / 归属率 1.0 / legs 130537~131428 / 1.7~2.3s / 0.72~0.76GB）。非等比拉伸（600×900 → 16:9，压力用例）改动前 YuNet 框落发丝（face 12752px）、肤色框落躯干（脸高占角色 0.3106、`degraded=true`、neck 352416 / legs 436）；改动后两配置统一走头部 ROI 框 (1665,258,2175,521)：16 部件 / 归属率 0.9971 / 脸高占比 0.1293 / `degraded=false` / legs 360669 / face 60984 / 2.92~3.12s / 758~779MB，与同画布 oracle（legs 363673 / face 66754）量级一致。
- 回归 A：`pytest core/segment_engine core/custom_model live2d_builder core/psd scripts/test_build_desktop_bundle_prune.py scripts/test_check_desktop_web.py -q` → 107 passed + 4 subtests；`cd api && go test -count=1 ./...` 全 ok；`cd web && npx tsc --noEmit` 退出 0。
- 未验证：ISNet 真实权重本机不可得（isnet 列全为 `semantic_hsv_fallback` 掩码）；无真实 4K 立绘（4K 均为放大）；拉伸画布 `mouth` 仍偏大一个量级；重度刘海遮脸的真实画稿与 Windows/Cubism 宿主未跑。**本轮改动未提交、未推送。**

## 2026-12-15 分层架构收敛：SAM 系后端与学习式补全移除（优先于同日及此前条目）

- 产品决定：分层不再使用 SAM/SAM2+GroundingDINO，也不接 pix2gestalt；只保留 KMeans + ISNet 前景 + 自有颜色/语义/边缘拆分，遮挡补全只走扩散/Telea/最近邻 + 内容评分。
- 代码 A（限本机静态核对与 import）：删除 `core/segment_engine/sam2_gd.py`、`l2d_sam.py`、`tools/verify_sam2_gd.py`、`tools/tune_sam2_gd.py`；新增 `core/segment_engine/self_split.py`、`core/segment_engine/errors.py`（`ModelUnavailable` 迁入）、`tools/calibrate_content_score.py`。`SemanticSegmenter` 现存后端 `auto`(→`isnet`) / `isnet` / `self_split` / `rembg` / `custom[:name]`；传 `sam2_gd` / `sam2_groundingdino` / `sam` / `l2d_sam` / `l2d_sam_iter2` 抛 `ValueError("已移除")`。
- 入口清理 A（限仓库内检索）：`scripts/download_models.py --model sam` 移除；Go `capabilityPlans` 与 `optionalRegistry` 的 SAM 项删除（`optionalRegistry` 现为空，下载器机制保留）；`core/capabilities.py` 的 `sam2_gd` 能力组删除（现有 `rembg`/`mediapipe`/`asr`/`tts`/`diffusion`）；`LIVE2D_AMODAL_ADAPTER` / `LIVE2D_PIX2GESTALT_CKPT` / `LIVE2D_AMODAL_LEARNED` 删除。
- 遮挡补全 A（限方法存在与评分字段）：只剩 Laplace 扩散、Telea、最近邻三条；`content_evidence` 在 boundary/palette/support/texture 之外新增 `edge_score`（结构延续）与 `structure_not_continued` 标签。
- 实测对比 B（同一台机器，`docs/assets/demo_input.png` 600×900，CPU，Python 3.13，未做宿主/画质签核）：旧 SAM2 hiera-small + GroundingDINO tiny 42 部件/42 场次/194s/2600MB、无嘴；`isnet`（默认）36 场次/5.6s/1327MB、有眼嘴手；`self_split`（显式，ISNet 当前景）13 部件/31 场次/5.56s/1350MB、无嘴；`self_split` 无权重 12 部件/20 场次/3.57s/565MB、无眼无嘴；KMeans k=12 12 场次/2.57s/372MB。`self_split` 可见像素归属率 98.63%。
- 默认路径不变：`auto` 仍解析为 `isnet` —— 无权重时 `self_split` 只有 20 个导出层且缺眼缺嘴，少于 `semantic_hsv_fallback` 的 35 层（含眼/嘴），默认不往更差的方向切。
- 未验证：Windows/Cubism 宿主与 4K 画布未跑；`self_split` 在「脸部有描线/无描线」两类素材上的稳定性只有合成用例与单图统计；本节数字为单图，不代表多角色分布。已跑通的是本机全量回归（Python 93 passed + 4 subtests、Go `go test ./...`、`tsc --noEmit`、`next build`）与一次端到端工作流冒烟（默认 `auto`→`isnet`，`semantic_fg_gated_color` 34 层，PSD 与 52 层配置产出，分层仍因 eyebrow:L 缺件判为未 rig_ready——与本次改动无关的既有问题）。

## 2026-12-15 分层与网格绑定增量（六项未完成项推进）

- 网格 A-（限 12 层真实样例与合成用例）：AUD-018 KMeans 碎点与极端细长三角形已处理。同一输入同一脚本：三角形 106838→37163（-65.2%）、顶点 304741→50719（-83.4%）、最大长宽比 374.2→29.93、长宽比 >30 的三角形 21→0、可见像素未覆盖 0→0、透明区误覆盖 307489→304850px、分层合成图逐位不变。碎点归还开销约 0.05~0.2s/600×900（预热对照），耗时波动见日志。真实角色整模、Cubism 宿主变形仍未验。
- 网格 B（限合成与示例图层）：AUD-015 多连通域跨空隙桥接已修复，示例图层透明区误覆盖最多从 214409px 降到 3809px，最大长宽比 1190→6.96，可见像素未覆盖保持 0。
- 绑定 A（限权重函数）：AUD-016 非有限顶点全 0 权重已修复，向量化结果与旧实现等价；真实导出后的逐参数变形验收另计。
- 分层 B：AUD-017 后端 OOM 不再静默降级；K-means 大图峰值内存 -46%；AUD-019 内容评分边界分改为局部紧邻色差中位数并按 298 个有真值样本把告警阈值标定到 0.45（未补/噪声 110/110 拦下，可用样本误报 4.2%，明显错误漏报 25.3%，最近邻填充属已知盲区）。
- 真实权重 A（限本机实测）：ISNet anime ONNX（176MB，sha256 f15622d8…）真实推理 1.2s/1.1GB，端到端 `semantic_fg_gated_color` 36 层 6.6s；当时的 SAM2 hiera-small + GroundingDINO tiny（HF 镜像 835MB）CPU 单图 194s/2.6GB、42 部件、未检测部件如实告警（**该后端与权重已在同日按产品决定移除，删除后无法复现此读数**）。缺权重与权重损坏两条降级路径均实测，损坏时原因已改为"加载失败"而不是"未找到"。
- 遮挡重建 D（2026-12-15 收敛后重记）：pix2gestalt 适配接口与 `LIVE2D_AMODAL_ADAPTER` / `LIVE2D_PIX2GESTALT_CKPT` / `LIVE2D_AMODAL_LEARNED` 已删除，不再有学习式补全后端；现存扩散/Telea/最近邻三条 + 内容评分（boundary/palette/support/texture/edge 五项，含 `semantic_flags`）。原设计留作历史：pix2gestalt 官方权重为 CC-BY-NC-4.0（禁止商用），从未下载或接入。
- 宿主 A（限本机可跑范围）：Go `go test ./...` 全过（0.1~8.9s）；Web `tsc --noEmit` 通过、`next build` 与静态导出通过、security:audit 报 npm audit 无法确认 + 构建期 picomatch CVE；`check_desktop_web.py prepare` 通过；本机无 Rust/Windows/NSIS，Tauri 打包与 Windows 冒烟未跑，待验清单见 EXECUTION_LOG。
- 本次验证环境：Linux/Python 3.13.5 临时 venv，85 项 Python 测试通过；psd-tools 1.28.0 已从官方源装上，PSD 用例通过（`composite(force=True)` 口径修复）。详见 EXECUTION_LOG 同日条目。


## 2026-12-13 桌面宿主第一批改造

- P0 静态审计 B。desktop-urls.csv 为 57c0790 基线，599 文件，1530 处词法命中（2026-12-15 删除 4 行已删文件的命中：`core/segment_engine/l2d_sam.py`、`core/segment_engine/sam2_gd.py` ×2、`tools/verify_sam2_gd.py`，现 1526 行）。调用方与必需性含推断，非逐项动态验证。
- P1 A 限隔离构建和 Windows 调试宿主进入工作台。原有 Go embed 静态资源继续随核心分发。Rust 启动页改为 IPC 导航，去除固定 8080 入口。主工作台仍依赖内置 Go 回环服务，不需要 Next 服务。保留同源以兼容图像、动态路由和 WS，未来若要求 Go 故障时完整 UI 仍可用，需要迁移静态资源与 API 传输。
- P2 Go 托管认证和退出 A 限实测。Rust 仅启动自己的进程，首次随机端口保存于应用目录，后续复用以保留 WebView 存储来源。每次新会话，验证身份、协议、版本和 PID。Windows 作业管理、异常处置 B。Python 子任务等独立监管 C。
- P3–P4 B 部分功能。主窗口恢复、托盘保留桌宠、邮件编辑与复制。语音播放 A 限浏览器，原创电子音自然度 C。P5 构建检查 A 限静态导出、嵌入目录与脚本测试。P6 干净 Windows 安装未验。

## 2026-12-13 菜单与帮助中心增量（A/B 分级见本段）

- 帮助中心 A（静态内容 + 路由 + 浏览器渲染实测）：`/help` 六区块，含真实限制说明与可执行处理步骤。
- 菜单 B：文件/编辑/视图/图层/建模/动画/调试/帮助 八个菜单全部为真实动作；撤销/重做/保存走图层编辑历史与 `/api/layers` sidecar。
- 图层撤销 A（限图层顺序、显隐、透明度）：浏览器实测隐藏→撤销→重做状态正确；像素编辑不在该历史内。
- 快捷键 B：F1 实测跳转 `/help`；Ctrl+Z / Ctrl+Shift+Z 实测生效；Ctrl+S 未实测落盘（避免改动用户数据）。
- 生成链路 B：CLI 端到端 1024×1536、39 层、PSD 成功；历史「占位图」记录来自限流与子进程失败，非管线缺失。

## 2026-12-13 分层与陪伴最新增量（优先于历史快照）

- 分层 C。主工作流、Go 桥、Python API 传入可用的原图 alpha。静态严重缺陷阻断 quality_ready，缺轮廓时 silhouette 子项未知。未发现登记的自研分层权重，未验证语义精度。
- Live2D 包内容校验 B。检查 PNG、MOC3 基本结构及动作引用，阻止未编译预览交付。历史包回读通过，宿主待验。
- 桌宠 B。新增跟随鼠标、双击跳跃、Windows 窗口顶部停靠。AI 陪伴 B。聊天页人格按角色隔离，主动问候默认关闭，前台空闲五分钟或手动触发，记忆另行同意。真实推理与桌宠内联动待验。

## 2026-12-13 并行开发增量（优先于下方历史快照）

A 范围限于 PNG 编辑回读、项目手动版本保存回读、角色记忆本地增删恢复、分层失败阻断及合成 ZIP 引用检查。B 为完整修图工作区、调试、动画编辑和任务列表。C 为手工分层到 PSD、手工建模到 moc3、动作随包交付、桌面运行、AI 陪伴、语音联动和资源统一管理。P4 仍暂缓。详见同目录 EXECUTION_LOG 和 PROJECT_ISSUES。

## 2026-12-13 v0.4 / P1 实施中快照

用户已批准 v0.4，并授权 P1 多路并行实施。当前为阶段进展，整体方案与 P1 均未完成验收。本节依据主代理阶段回报整理，文档子任务未独立复跑。主代理复跑 `go test ./... -count=1` 退出码 0，共 6 个包。测试结束后的 permission 提示未计为测试失败。详细结果见 EXECUTION_LOG.md 同日 P1 条目。

| 范围 | 当前状态 | 已有证据与缺口 |
|---|---|---|
| P1 整体 | C | 导航首页 4 文件、项目页 2 文件、工作区 4 文件与辅助 4 新页已落地，context 与后端首轮已完成并集成，完整验收未完成。P1b 至 P11 尚未完成 |
| 已落地页面 | B | 主代理 `tsc --noEmit --incremental false` 退出码 0，最终 `NEXT_DIST_DIR=.next-p1-final npm run build` 退出码 0，19 个路由。复用 .next-p1-build 时的 pixi.js EPERM unlink 已通过新目录恢复，未归为代码失败。完整页面交互待验收 |
| 首页导航与能力说明的指定浏览器检查 | A，仅限所列检查范围 | 主代理报告八项导航、自研分层与自动绑定文字检查 PASS，无横向溢出。data-trae-ref 控制台警告仍需核对，不能推导完整用户流程通过 |
| 浏览器新建并打开项目 | A，仅限新建与打开 | 3001 端口新建“浏览器P1验收”并打开 `/studio?project=p_1797144059247365700_7c5aff7e2287`，工作区显示同名、同编号，检查 PASS |
| 项目管理其余流程 | B | 8081 端口真实 HTTP 创建、更新、回读项目 `p_1797143924279327700_c9bdf4e00908` 成功。`links` 各字段均为 `[]`，`stage` 为 `debug`，`profile` 已清空。完整交互待验收 |
| 工作区指定交互 | A，仅限复验项 | 首轮 CDP 超时后，Python 调用 Playwright 和无头 Edge 159 复验 PASS，退出码 0。动画与调试切换、导出对话框开关通过，仅有一个“开始导出”按钮，全程项目编号一致，刷新后恢复动画模式。主代理已回读截图 `docs/ui/pygmalion-studio-wireframes/p1-workspace-runtime.png`。未点击“开始导出” |
| 工作区其余交互 | B | 首轮创作、图层、建模三种模式检查 PASS，完整业务流程待验收。/studio 已按线框草稿布局改版，浏览器验收 B（2026-12-13，见 EXECUTION_LOG 对应节） |
| 四项审查问题修复 | B | 导出弹层“去预览”关闭、重复启动名称、资源模型跳转参数、旧作品错误反馈四项修复已落地并通过类型检查，交互回归未验收。真实导出仍未测试 |
| 生成完成后的项目关联 | B | 已显式调用 `updateProject(work_id)` 补关联，待真实生成验收 |
| 模式持久化与恢复 | B | 已接入 `setProjectStage` 串行写回和首次恢复。HTTP 回读项目 `p_1797144059247365700_7c5aff7e2287` 得到 `stage=animation`，刷新恢复动画模式已通过上述复验，其他模式恢复待逐项验证 |
| settings 基础设置快路径 | A，仅限 HTTP 验证范围 | `api/handlers/settings.go` 已支持 `include_runtime=false`，只读基础设置且不探测 provider，保留默认 GET/PUT 行为。主代理定向 settings 测试退出码 0。8082 真实 GET 返回 200/397 ms，`runtime_status_loaded=false`，`generation` 存在，`provider_status` 为空，未输出敏感设置值。首次连接失败发生于编译未就绪，随后成功 |
| settings 首屏接入 | B | 前端 `getSettings(timeout, includeRuntime=true)`，context 首屏传 false，变更后 tsc 再次退出码 0。此前首屏同步 provider 探测导致 5 秒超时，完整首屏交互待复验。`.next-p1-final` 构建通过发生于此次前端变更前，变更后生产构建待复跑 |
| 自研模型、绑定产物与真实宿主 | 本轮不升级既有等级 | 缺自研权重，本轮没有真实模型推理、自动绑定产物或宿主验收证据 |

本轮开始前已有大量未提交改动，runner、semantic、layers、PSD 等既有内容不计为本轮 P1 成果。%TEMP%/pygmalion-pre-p1.patch 保存时导航实施已经开始，仅可辅助参考，不能作为完整的实施前基线。本次阶段记录只编辑两份现有审计文档，未创建文档、提交、推送或外发文件。

## 2026-12-13 产品提示词增量

基础图层编辑和 PSD 交付已新增可验证闭环。Web 可显示真实 RGBA 缩略图、搜索、原位组合、单独查看与纯显示爆炸视图。编辑状态单独保存 sidecar，PSD 直接使用当前 RGBA 图层。真实样例 41 张 PNG 中为 39 个业务层与 2 张预览，1024×1536 PSD 回读通过顺序、显隐、透明度与原像素验收，详见 EXECUTION_LOG。后端该范围 A，Web 完整交互 B，CDP 输入超时使浏览器交互验收未完成。完整 Character Project、Tauri Pet Pack、学习式重建及宿主打开仍未完成。桌宠本轮只补现有 Python 窗口状态查询显示，未迁移运行时。

## 审计基线

本档案创建于 2026-12-12，初版对应全仓库取证阶段，当前已补入第一组修复与回归结果。所有状态以所列证据的验证范围为准，后续取证结果将补入本文件。

| 项目 | 实测结果 |
|---|---|
| 起始分支 | main |
| 起始提交 | 91757d78349f25a99227fa3b911f3e411d1b9a28 |
| 审计分支 | audit/project-evolution-20261212 |
| 工作区 | 起始已有 12 个已跟踪文件修改，以及分层模块、文档与实测产物等未跟踪内容 |
| GPU | NVIDIA GeForce RTX 2060 |
| 显存 | 6144 MiB |
| 驱动 | 610.91 |
| Go | go1.27.1 windows/amd64 |
| Node.js | v26.9.0 |

工作树内容与提交基线共同组成此次审计对象。既有未提交改动的责任归属单独记录，避免将本轮修复与此前改动混合统计。

## 功能状态定义

- A 已实现且有对应范围的真实验证证据。
- B 已实现，完整运行验证尚缺。
- C 部分实现，存在已知缺口或质量问题。
- D 尚未实现，接口、占位或规划需要后续开发。

代码阅读、测试命令执行、历史产物回读、当前真实宿主验证分别记账。只有真实宿主运行能够证明其特定宿主兼容性。

## 当前测试记录

| 检查 | 命令或方式 | 实际结果 |
|---|---|---|
| Go 全套测试首跑 | 在 api 执行 go test ./... | 依赖编译失败，x/net/idna 和 x/sys/windows 缺符号，config 包通过 |
| Go 模块缓存 | go mod verify | x/crypto v0.58.0 与 x/text v0.43.0 的解包目录被修改 |
| Go 隔离缓存复测 | TEMP 独立 GOMODCACHE 后执行 go test ./... | 退出码 0，main/config/handlers/services 通过，models/webui 无测试 |
| 前端原生 TS 直接运行 | node --test --experimental-strip-types，3 个 TS 文件和安全脚本 | 3 个 TS 文件因无后缀模块解析失败，安全脚本 4 项通过 |
| 前端 TS 编译后运行 | tsc --ignoreConfig --types node --module commonjs --target es2022 --esModuleInterop --skipLibCheck，输出到 TEMP，再 node --test | 24 项通过，0 失败，0 跳过 |
| 前端全项目类型检查 | node node_modules/typescript/bin/tsc --noEmit --incremental false | 退出码 0 |

前端 TS 直接执行失败来自运行入口选择。编译后通过说明当前 24 项逻辑测试可运行，同时暴露仓库缺少统一测试入口的问题。Go 隔离缓存结果需要进一步区分环境故障和源码缺陷。

## 证据维护方式

| 工程要求 | 证据来源 | 更新触发 | 失败处理 |
|---|---|---|---|
| 调用链真实性 | UI、Handler、Service、Workflow、输出文件的对应源码位置 | 接口或流程改动 | 缺环节时状态降为 C 或 D |
| 产物质量 | 固定输入、PNG/PSD/moc3 实测及质量摘要 | 算法或导出改动 | 保留失败产物与命令，阻止宣告质量通过 |
| 回归 | Go、前端、Python 与宿主验证日志 | 每组改动 | 区分环境错误、测试错误和产品错误 |
| 模型可用性 | 官方模型卡、权重标识、许可、本机实测 | 模型版本或运行环境变化 | 未实测项标为 B 或外部条件限制 |
| 数据来源 | 样本来源、许可、标注与数据版本 | 新增或替换样本 | 来源未知样本不纳入可分发数据集 |

证据与本次审计文档保存在本地。审计记录在每组改动后更新，历史测试仅证明对应提交与环境。模型、数据与宿主验证缺口的复核触发条件记录在问题清单和路线图中。

## 本轮补充取证范围

2026-12-12 初始取证阶段补充源码、主要目录和历史产物回读。A 级以当时能够读取的历史日志、报告或实物为依据，限定到记录的输入、时间和运行入口。初始取证未重新训练、启动重型 GPU 任务或执行安装。后续第一组修复已由主线程实测，Go 隔离缓存全套退出 0，前端编译后 24 项和安全 4 项通过，类型检查退出 0。AUD-001 TEMP 边界注入复跑 5/5，AUD-008-A CPU 实际 steps=1、parameters_changed=True，分层评分 selftest 复跑 9/9。AUD-008-B/C 的回归与真实 ONNX/ORT 结果见下方当前修复记录。

起始已有 12 个已跟踪文件变动属于原审计基线。初始取证时工作树还出现 start.py 等变动，回读时 api/services/python_bridge_inject_test.go 和 api/services/python_bridge_test.go 也出现新增变动。因此“12 个”仅为起始快照，差异归属按实际修改记录核对。初始目录取证子任务仅编辑本文件，后续主线程与训练子任务已修改 PSD bridge、训练及导出实现，本次文档整理另涉及审计文档、根规则、CHANGELOG 和忽略配置。

### 主要目录树

以下目录名称经本轮只读枚举核验。树覆盖主要业务模块、构建配置、工具和产物目录，node_modules、target、缓存与海量产物只保留目录级。树根为 F:\前沿虚拟偶像，叶项用大括号合并同级模块。

```text
F:\前沿虚拟偶像
├── api/                         Go HTTP 服务及 Python/native 桥接
│   ├── main.go                  Gin 路由、静态产物及嵌入前端服务
│   ├── config/                  路径、桌面布局和运行参数
│   ├── handlers/                生成、分层、导出、上传、诊断和面捕端点及测试
│   ├── services/                image_generator、python_bridge、native_bridge
│   │                            generation_tasks、websocket_hub、chat_service 等
│   ├── models/                  请求响应与业务数据结构
│   ├── webui/                   前端嵌入资源
│   └── {go.mod,go.sum,*_test.go}
├── web/                         Next.js 工作台
│   ├── pages/                   index、generate、layers、live2d、preview、export
│   │                            settings、health、chat、models、studio、characters/
│   ├── components/              workbench/、launch/、ModelCanvas、LayerCanvas 等
│   ├── lib/                     api-client、workbench-context、preview-runtime
│   │                            live2d-player、live2d-motion、live2d-physics
│   │                            native-tracker、任务恢复及契约测试
│   ├── {styles,types,public,scripts}/
│   ├── {package.json,package-lock.json,tsconfig.json,next.config.js}
│   └── {out,.next,.next-qa,.next-qa-build,.next-verify,node_modules}/
├── desktop/                     Tauri 桌面壳与打包资源
│   ├── src/{lib.rs,main.rs}
│   ├── {Cargo.toml,Cargo.lock,tauri.conf.json,build.rs,installer-hooks.nsh}
│   └── {capabilities,icons,launch,bin,bundle,dist,gen,target}/
├── core/                        Python 图像到角色工作流
│   ├── workflow.py
│   ├── image_gen/               provider 路由及图像引擎
│   ├── segment_engine/          semantic、self_split、amodal、composer、errors
│   │                            layer_manifest、layer_quality、underlay、orphan_pixels 等
│   ├── {psd,qa,character,custom_model,utils}/
│   └── app_paths、capabilities、gpu_probe、native_kernel、settings、安全及日志模块
├── live2d_builder/              自动绑定与模型构建
│   ├── {mesh,bones,blendshapes,motion,physics,exporter,validator}/
│   └── {pipeline.py,layer_loader.py,layer_naming.py,readiness.py,rig_layout.py,stage_events.py}
├── drivers/                     本机运行与外部工具适配
│   └── {face_tracker,live2d_runtime,desktop_pet,audio,cubism_editor}/
├── native/                      原生实现
│   ├── face_tracker/            Rust 摄像头与 ONNX 推理
│   ├── face_tracker_cpp/        C++ 面捕实现、构建脚本和第三方依赖目录
│   └── split_kernel/            Rust cdylib/rlib 确定性数组热点
├── llm_bridge/
│   ├── providers/               local、OpenAI、Anthropic 和 router
│   ├── {asr,tts,emotion}/
│   └── chat_session.py
├── training/                    TinyUNet 数据、训练和 ONNX 导出
│   └── {dataset,labels,model,train,eval,export,bench,degrade,synth,smoke_test}.py
├── scripts/                     构建、安装验收、诊断、许可和重复运行工具
│   ├── windows/
│   └── build_desktop*、build_tauri_release*、build_desktop_bundle.py
│       build_portable.py、repeat_verify.py、smoke_e2e.py、desktop_e2e_test.py
│       lint_architecture.py、check_local_engines.py、fossa_license_*.py 等
├── tools/                       模型构建和像素/形变取证工具
│   ├── archive/
│   └── rig_acceptance.py、rig_visual_gate.py、score_layering.py
│       calibrate_content_score.py、verify_deformer_export_pixels.py、verify_keyform_evidence.py
│       deform_stress_gate.py、moc3_probe_kit.py、probe_*.py 等
├── deploy/installer/desktop.iss  Inno Setup 安装定义
├── .github/
│   ├── workflows/{ci.yml,tauri-build.yml,acceptance-windows.yml,fossa.yml}
│   └── dependabot.yml
├── models/{face,rembg}/          本地面捕及前景模型目录
├── templates/                   cubism_params.md、export_rules.md、psd_structure.md
├── prompts/                     image_generation.md、naming.md、physics.md
│                                qa.md、rigging.md、split.md
├── assets/{characters,icon}/
├── docs/                        audit、designs、plans、staging、superpowers、ui 等
├── {output,Work,实测产物,logs,.uploads,.screenshots}/
├── {dist,.cache,.go-cache,.pytest_cache,__pycache__}/
├── {start.py,api_server.py,install.py,install_models.py,local_image_generator.py}
└── {requirements.txt,requirements.desktop.txt,run_all_tests.sh,NOTICE,LICENSE}
```

目录存在仅支持结构与职责定位。models 目录存在不证明每个模型加载成功，构建目录存在不证明安装包或宿主验收完成。templates、prompts 是规则文本与提示词资产，其内容需要由具体加载入口和实跑记录证明生效范围。

### 技术栈及运行边界

| 层次 | 声明或实现 | 证据位置 | 当前验证边界 |
|---|---|---|---|
| 浏览器工作台 | Next.js ^16.4.6、React ^18.3.1、TypeScript ^7.0.2、Tailwind ^3.4.3、PixiJS ^7.4.0 | F:\前沿虚拟偶像\web\package.json，第 15–29 行 | 依赖声明值，安装解析版本需以 lock 与实际依赖核对。24 契约加 4 安全测试、类型检查结果见测试记录 |
| Go API | go.mod 要求 Go 1.26.0，Gin v1.12.0、gzip v1.2.6 | F:\前沿虚拟偶像\api\go.mod，第 1–8 行 | 基线实测 Go 1.27.1。已退出 0，main/config/handlers/services 通过 |
| Python 图像处理 | Pillow、NumPy、OpenCV、SciPy、scikit-learn、psd-tools | F:\前沿虚拟偶像\requirements.txt，第 36–46、61–72 行 | requirements 表示依赖约束，不能直接作为本机全部版本证据 |
| 可选 Python HTTP 服务 | FastAPI、Uvicorn | F:\前沿虚拟偶像\requirements.txt，第 49–52 行 | api_server.py 是并行实现，Go 生成主链直接启动工作流子进程 |
| 深度学习 | torch/torchvision、transformers、diffusers 等按需安装；**分层不再有学习式后端**（SAM2/GD、SemanticSam 适配已于 2026-12-15 删除） | F:\前沿虚拟偶像\requirements.txt，第 108–120 行（现为注释块）；core\segment_engine\semantic.py 的 `RETIRED_BACKENDS` | 基础清单不含 torch 组；旧后端名抛 `ValueError("已移除")` |
| ONNX | Windows 基础依赖采用 onnxruntime-directml，其他平台采用 onnxruntime | F:\前沿虚拟偶像\requirements.txt，第 64–72 行 | 训练导出 CPU 回读另有异常处理问题 |
| 模型验证 | 自研 moc3 写出，py-moc3 参考交叉校验，live2d-py==0.8.1 用于官方 Core 隔离验收 | F:\前沿虚拟偶像\requirements.txt，第 98–106 行 | Core 一致性、回放和像素验证各有独立入口 |
| 桌面壳 | Rust 2021、Tauri 2、tauri-plugin-updater 2、serde | F:\前沿虚拟偶像\desktop\Cargo.toml，第 1–25 行 | 本轮只读核对实现与资源布局 |
| 原生组件 | Rust nokhwa + ort 面捕、C++ 面捕、Rust split_kernel cdylib | F:\前沿虚拟偶像\native\face_tracker\Cargo.toml，第 14–23 行；native\split_kernel\Cargo.toml，第 9–16 行 | 构建和摄像头端到端结果需分别验证 |
| 语音及对话 | Ollama/OpenAI/Anthropic 路由、Whisper、Edge TTS、情绪参数 | F:\前沿虚拟偶像\llm_bridge\providers\router.py，第 84 行起；asr\whisper_local.py，第 19–31 行；tts\edge_tts.py，第 19–28 行 | 对话、语音、口型接线按入口不同 |
| 打包与 CI | Tauri/NSIS、Inno Setup、GitHub Actions | F:\前沿虚拟偶像\desktop\installer-hooks.nsh；deploy\installer\desktop.iss；.github\workflows\acceptance-windows.yml，第 1–6 行 | 工作流配置存在，发布成功和真机 GUI 验收需运行证据 |

### 模块关系

图中实线表示本轮核验到的调用或资源关系，虚线表示独立验证、可选连接或尚待端到端确认的范围。

```mermaid
flowchart TB
    Desktop["desktop / Tauri 2"] --> Go["api / Go Gin"]
    UI["web / React Next.js 工作台"] --> Go
    Go --> Tasks["generation_tasks / WebSocket / 历史记录"]
    Go --> Gen["ImageGenerator / workflow 子进程"]
    Go --> Bridge["PythonBridge / 分层与独立导出"]
    Gen --> WF["core.workflow / WorkflowEngine"]
    Bridge --> Seg["core.segment_engine"]
    Bridge --> Builder["Live2DBuilder"]
    WF --> Providers["core.image_gen / 图像 provider"]
    WF --> QA["core.qa / 图像优化"]
    WF --> Seg
    Seg --> Split["isnet / self_split / rembg / custom（无可下载学习式分层后端）"]
    Seg --> Amodal["amodal / Laplace、Telea、simple_fill"]
    WF --> Builder
    Builder --> Rig["mesh / bones / motion / physics"]
    Rig --> Export["moc3 / model3 / bindings / atlas"]
    WF --> PSD["PSDCreator / manifest / 往返回读"]
    Export -.-> CoreVerify["官方 Core 一致性与回放验证"]
    Export -.-> Pixel["tools / 像素与视觉验收"]
    PSD --> Files["PNG / PSD / moc3 产物"]
    Export --> Files
    Files --> Static["Go 静态文件与下载闸门"]
    Static --> Preview["PixiJS bindings 优先预览"]
    Go --> Native["native_bridge / 面捕进程"]
    Native -.-> Preview
    Go --> Chat["Go chat_service"]
    PyAPI["api_server.py 可选 Python HTTP 服务"] --> LLM["llm_bridge / ChatSession"]
    Training["training / TinyUNet / ONNX"] -.-> Custom["core.custom_model"]
    Scripts["scripts / deploy / .github"] -.-> Desktop
```

浏览器播放器优先从 model3 的 `FileReferences.Bindings` 加载网格，失败后退回 PreviewLayers，最后使用 atlas 纹理。该入口采用 PixiJS 预览。官方 Core 的历史验证在 Python/native 隔离链中执行。证据为 F:\前沿虚拟偶像\web\lib\live2d-player.ts，第 369–465 行。

### UI 到产物和预览的数据流

```mermaid
sequenceDiagram
    participant UI as web 工作台
    participant Go as Go Handler / Service
    participant Py as Python workflow 或内联构建
    participant Disk as 本地产物目录
    participant View as ModelCanvas / PixiJS
    UI->>Go: POST /api/generate/character + client_task_id
    Go->>Disk: generation_tasks 保存 queued 状态
    Go->>Py: workflow.py --json --live2d-export
    Py->>Py: 生成或读图、QA、分层、补全、绑定
    Py->>Disk: PNG、manifest、model3、moc3、bindings、PSD
    Py-->>Go: JSON 结果与分步骤状态
    Go-->>UI: HTTP 结果、任务快照、WebSocket 进度
    UI->>Go: GET /api/generate/tasks/:id 恢复状态
    opt 独立模型导出
        UI->>Go: POST /api/export/live2d + layers_dir
        Go->>Py: PythonBridge 内联 Live2DBuilder.build
        Py->>Disk: moc3、model3、纹理、build_meta
    end
    opt 独立 PSD 规划导出
        UI->>Go: POST /api/export/psd + image_path
        Go->>Py: CreatePSDPlan / KMeansLayerer / PSDCreator
        Py->>Disk: 分层 PNG 与 PSD
    end
    UI->>View: model3Url
    View->>Go: GET model3 / bindings / PNG / motion / physics
    Go-->>View: 静态产物
    View->>View: bindings 网格渲染或预览纹理回退
```

| 调用阶段 | 核验入口与行号 | 事实与分支 |
|---|---|---|
| UI 发起生成 | F:\前沿虚拟偶像\web\lib\workbench-context.tsx，第 794 行；web\lib\api-client.ts，第 396–442 行 | `generateStream()` 发同步 HTTP 请求，进度与任务恢复单独处理 |
| Go 路由 | F:\前沿虚拟偶像\api\main.go，第 318–325、345–367 行 | generate/character、任务查询、导出、WS、分层及上传均有路由 |
| 任务身份与持久化 | F:\前沿虚拟偶像\api\handlers\handlers.go，第 245–341 行 | 校验 client_task_id，落盘 queued，已完成任务可重放，然后调用 ImageGenerator |
| Go 启动 Python | F:\前沿虚拟偶像\api\services\image_generator.go，第 228–338 行 | 传 `--json --live2d-export`、provider/model/LoRA 等参数，设置工作目录和 Python 环境，读取 CombinedOutput |
| Python 核心工作流 | F:\前沿虚拟偶像\core\workflow.py，第 937–1174 行 | QA、优化、分层、绑定、manifest、PSD、层序与部署状态形成结果 |
| 独立 Live2D 导出 | F:\前沿虚拟偶像\web\lib\workbench-context.tsx，第 1402–1418 行；api\services\python_bridge.go，第 911、983–1013 行 | UI 传 layers_dir，Go 内联 Python 调用 Live2DBuilder.build，并记录层序元数据 |
| 独立 PSD 导出 | F:\前沿虚拟偶像\api\handlers\handlers.go，第 1658–1676 行；api\services\python_bridge.go，第 295–337 行 | CreatePSDPlan 直接用 KMeansLayerer，再调用 PSDCreator。后端不自动复用已有语义分层 |
| 结果回到作品状态 | F:\前沿虚拟偶像\web\lib\api-client.ts，第 496 行起；web\lib\workbench-context.tsx，第 1411–1418 行 | 映射 model3 路径为 URL，并保留 runtime_ready 和 blocker |
| 静态文件与预览 | F:\前沿虚拟偶像\api\main.go，第 395 行起；web\components\ModelCanvas.tsx，第 95–116 行；web\lib\live2d-player.ts，第 369–465 行 | ModelCanvas 创建播放器，读取 model3、bindings 和纹理。浏览器显示需与 Core 验收分别记账 |

## 功能状态与证据范围

表内行号对应初始取证工作树，后续源码修改可能使行号移动。“下一步”列为初始取证时待补项，当前已完成修复与验证以本文件当前补记及 EXECUTION_LOG.md 为准。

| 功能 | 级别 | 证据文件与行号 | 已证实范围及问题 | 下一步 |
|---|---|---|---|---|
| 图像生成及 provider 路由 | B | F:\前沿虚拟偶像\core\image_gen\router.py，第 38 行起；api\services\image_generator.go，第 50–94、228–338 行 | 接入和错误路径存在，local_placeholder 需显式选择。所查完整产物主要由已有图片进入 | 固定 provider、模型、输入和种子，留真实生成响应及图片 |
| 生成任务恢复 | B，契约测试已通过 | F:\前沿虚拟偶像\api\handlers\handlers.go，第 245–309 行；web\lib\api-client-generation.test.ts，第 44–75 行 | 任务落盘、重放、前端查询契约有实现。前端 24 项测试结果不能覆盖 Python 全流程 | 完成 Go 隔离缓存复测与进程重启恢复实测 |
| SAM2/GroundingDINO 语义分层 | D（2026-12-15 按产品决定移除） | 原 `core\segment_engine\sam2_gd.py` 与 `tools\verify_sam2_gd.py` 均已删除；历史 CPU 加载记录与 39 层输出留在 `实测产物\20261211-全链路复跑\链路运行日志.log` | 代码与权重都不再随仓库；旧后端名抛 `ValueError("已移除")` | 若重启该方向需重新引入并重新取证，不作默认路径 |
| See-through 的 SemanticSam | D（原后端 `l2d_sam.py` 已删除） | 原 `core\segment_engine\l2d_sam.py` 第 168–215 行（文件已删除，行号仅供历史定位） | 曾调用 SemanticSam、init_model_from_pretrained 和 inference，始终缺归属该后端的完整实跑报告 | 仅保留「按部位名解析图层」的设计参考，不恢复为后端 |
| See-through 完整生成与深度管线 | C（未接入，且不再作为分层方案） | C:\Users\Administrator\.cache\live2d\see-through\see-through-main\README.md，第 122 行起 | 上游完整管线涉及 LayerDiff/Marigold；原适配只接部位解析，该适配已删除 | 若作为独立研究项，需重新明确入口、依赖、显存与许可 |
| pix2gestalt 学习式补全 | D（产品决定不接，适配已删除） | 原 `core/segment_engine/amodal.py` 的 `set_learned_backend`；docs/audit/EXECUTION_LOG.md 2026-12-15 条目 | 适配接口与 `LIVE2D_AMODAL_ADAPTER` / `LIVE2D_PIX2GESTALT_CKPT` / `LIVE2D_AMODAL_LEARNED` 已删除，现存只有扩散/Telea/最近邻 + 内容评分。官方权重 `cvlab/pix2gestalt-weights` 为 CC-BY-NC-4.0，从未下载 | 作为独立研究项时另立许可与证据要求，不进默认链路 |
| Laplace 算法执行及补全降级实现 | A 限 Laplace 记录，其他分支 B | F:\前沿虚拟偶像\core\segment_engine\amodal.py，第 144–239 行；C:\Users\Administrator\AppData\Local\Temp\seam_fringe2\verify\u\new_u\layers_1797052015\layer_manifest.json，第 169 行 | manifest 记录 diffusion，代码实际为 Laplace 调和填充，方法置信度是固定基线 | 保存洞区掩码、方法、面积和前后对照 |
| 补全视觉质量 | C | F:\前沿虚拟偶像\core\segment_engine\amodal.py，第 56–63、190–239 行；实测产物\20261211-全链路复跑\运行时验收证据\ParamAngleX-max.png，PNG 无行号 | 固定方法置信度未度量内容正确性。现存 PNG 可见头颈与发丝缺口、边缘低细节块和腿部异色区域，成因仍需逐层归因 | 对照原图、分层 PNG 和极端姿态定位补全与绑定贡献 |
| Qwen 对话 | B | F:\前沿虚拟偶像\llm_bridge\providers\router.py，第 84 行起 | 本地 Ollama 默认 qwen2.5:3b，缺对应实测对话产物 | 固定模型版本并记录多轮流式对话 |
| Qwen 图像补全接入 | C | F:\前沿虚拟偶像\core\segment_engine\amodal.py，第 144–291 行；llm_bridge\providers\router.py，第 84 行起 | 所查补全主链没有专用 Qwen 图像补全调用，对话 provider 不能证明图像能力接通 | 独立确认图像编辑后端与补全 API，再接主链 |
| QA 与分层质量门 | C | F:\前沿虚拟偶像\core\workflow.py，第 700 行起；core\segment_engine\layer_quality.py，第 61 行起；layer_manifest.py，第 903–908 行 | 分层失败评分以 warning 留存。quality_ready 主要检查 rig_ready、人工复核和补全证据完整性 | 统一视觉判据与导出阻塞规则，保存失败原因 |
| PSD 写出及真实程序回读 | A，当前样例限定 | core/psd/creator.py:182；实测产物\20261212-audit\psd_audit_metrics.json | 修复设置 merged alpha 后，new_u/new_b 各 41 层逐层 RGBA 精确，saved merged preview 对 manifest RGBA MAE=0.00341/0.00833、alpha MAE=0.000141。psd-tools force recomposite RGB差异按 alpha/背景比较解释。Photoshop/Cubism 宿主仍待测，psd-tools 1.21.0 私有 API 有兼容风险 | Photoshop/Cubism 回读及不同版本兼容验证 |
| moc3 官方 Core 一致性与回放 | A，指定两组样例限定 | 实测产物\20261212-audit\rig_runtime_audit.json | 两组 consistency/load true，idle 60 帧与 physics 90 帧通过；AngleX ±30 渲染摘要有变化。+30 头颈横向裂缝/重叠，视觉门未通过 | 修复并复验头颈接缝及完整姿态质量 |
| moc3 参数逐像素验证 | A，12 月 11 日样例限定 | F:\前沿虚拟偶像\实测产物\20261211-全链路复跑\运行时验收报告.json，第 6 行起及 376–418 行；运行时验收证据\ParamAngleX-max.png | 46 项检查中 41 通过、5 未通过，顶层 runtime_verified=true。A 只覆盖已通过项及其样例 | 明确不适用规则，修复汇总口径并复核失败项 |
| seam_fringe2 新包像素验收 | B | C:\Users\Administrator\AppData\Local\Temp\seam_fringe2\verify\u\verify_log.txt，第 1–7 行；new_u、new_b 的 build_meta.json | 两组工作流完成，未找到对应逐像素报告，不能沿用其他包的报告 | 对本批包生成逐参数证据并绑定文件哈希 |
| 浏览器 bindings 预览 | B | F:\前沿虚拟偶像\web\lib\live2d-player.ts，第 369–465 行；web\components\ModelCanvas.tsx，第 95–116 行 | 有 bindings 网格渲染与 PreviewLayers 回退。契约和类型检查通过，画面与官方 Core 一致性未证实 | 同包同参数对比浏览器与 Core 画面 |
| 原生面捕及动画参数 | B | F:\前沿虚拟偶像\drivers\face_tracker\native_tracker.py，第 9、105 行起；api\main.go，第 348–351 行；api_server.py，第 2471 行起 | JSON Lines 进程、参数映射与消费入口存在。摄像头到动画实测证据不足 | 留帧率、延迟、断线恢复和同帧画面 |
| 桌宠面捕与部署 | B/C | F:\前沿虚拟偶像\drivers\desktop_pet\pet.py，第 169 行起；api\main.go，第 326–327 行 | 桌宠面捕使用 MediaPipe 路径，与原生 API 路径不同。窗口与宿主验证待补 | 分别验证桌宠启动、透明窗口和追踪 |
| LLM 情绪与语音组件 | B | F:\前沿虚拟偶像\llm_bridge\chat_session.py，第 201 行起；emotion\analyzer.py，第 189 行起；asr\whisper_local.py，第 19–31 行；tts\edge_tts.py，第 19–28 行 | LLM 流式、情绪、可选 ASR/TTS 已实现，缺端到端语音证据 | 保存输入录音、识别文本、TTS 音频与参数序列 |
| API 语音口型闭环 | C | F:\前沿虚拟偶像\api_server.py，第 2296 行起；api\services\chat_service.go，第 81 行起 | Python 普通聊天入口仅注入 LLM，ASR/TTS/动画回调未接齐，Go 另有对话实现 | 按入口接齐音频、时间轴和口型驱动 |
| TinyUNet 训练与 ONNX 导出 | A，边界回归限定 | training/train.py、training/dataset.py、training/export.py；TEMP/audit_training_small.py、TEMP/audit008_regression.py | 尾批真实 CPU 更新 1 次且参数变化，缩放前非法标签拒绝，ORT 失败退出非零且延后发布清单，真实 ONNX/ORT 推理通过 | 单输入 CPU 业务契约已验证，完整训练数据质量、mIoU 与真实角色图质量待测 |
| 自定义模型完整闭环 | B | F:\前沿虚拟偶像\training\smoke_test.py，第 1 行起；tools\custom_model_tool.py | 合成、训练、导出、回读入口存在，缺本轮可读完整运行记录 | 执行轻量固定样本闭环并记录证据 |
| 桌面安装与自动更新 | B | F:\前沿虚拟偶像\desktop\src\lib.rs，第 85–120 行；desktop\Cargo.toml，第 19–25 行；.github\workflows\acceptance-windows.yml，第 1–6 行 | Go 后端定位、桌面壳、更新插件与安装验收配置存在。当前完整 GUI、摄像头和桌宠真机结果待补 | 固定安装包哈希执行启动及宿主验证 |
| 原生 split_kernel | B | F:\前沿虚拟偶像\native\split_kernel\Cargo.toml，第 9–16 行；core\native_kernel.py | ctypes/cdylib 方向存在，目录与构建目标可见，完整对拍结果待补 | 保存 Python 与 Rust 同输入逐字节对照 |
| CI 与许可扫描 | B | F:\前沿虚拟偶像\.github\workflows\ci.yml，第 18–95 行；.github\workflows\fossa.yml | 配置和许可载体复核存在。架构 lint 当前 warn-only，配置不能直接证明最近 CI 成功 | 关联具体提交、job 日志与结果 |

## 历史产物完成状态

### seam_fringe2 的 u 目录

| 组别 | 日志范围 | 本轮可读实物 | 结论 |
|---|---|---|---|
| new_u | C:\Users\Administrator\AppData\Local\Temp\seam_fringe2\verify\u\verify_log.txt，第 1–3 行 | 135 文件，1 PSD、1 moc3、84 PNG，41 层 | DONE rc=0，wall_s=485.4，该组工作流完成 |
| new_b | 同一日志第 4–6 行 | 136 文件，1 PSD、1 moc3、84 PNG，41 层 | DONE rc=0，wall_s=394.8，该组工作流完成 |
| old_u | 同一日志第 7 行 | 仅 optimized PNG，分层目录为空，无 PSD、moc3 | START 后无 DONE，未完成 |
| 其余预想组合 | 未见完成日志 | 本轮没有对应完成证据 | 保留待验证状态 |

new_u 构建目录为 C:\Users\Administrator\AppData\Local\Temp\seam_fringe2\verify\u\new_u\rigged_1797052015，new_b 为同根下 new_b\rigged_1797052499。moc3 大小分别为 671680、678464 字节。两份 build_meta 记录 runtime_ready、Core 一致性、motion 与 physics 回放通过，VTube Studio 为 unverified。两个新图组有 manifest quality_ready=true，其含义受前述质量门规则限定。

### 已读取的 PNG 证据

本轮重新读取 F:\前沿虚拟偶像\实测产物\20261211-全链路复跑\运行时验收证据\ParamAngleX-max.png。该文件对应历史逐像素报告的参数端点截图，可见头颈和发丝缺口、边缘低细节区域及腿部异色块。PNG 的存在和参数像素变化支持对应截图已生成，视觉缺陷的算法归因需要原图、分层图及绑定数据联合核验。该截图不属于 seam_fringe2 两个新包的验证证据。

12 月 11 日报告的五个未通过参数为 ParamHairSwingFrontL、ParamHairSwingFrontR、ParamAccessorySwing、ParamEarSwing、ParamTailSwing，均记录 driven=false、changed_pixels=0、passed=false。报告第 376–418 行未给出这些条目的不适用理由。

## 质量门与确定问题

| 问题 | 可定位事实 | 验证或复现入口 | 影响与处理方向 |
|---|---|---|---|
| 分层评分与就绪口径分离 | F:\前沿虚拟偶像\core\segment_engine\layer_manifest.py，第 903–908 行未纳入缺陷数与姿态像素判据；core\workflow.py，第 51–110 行单独返回 quality_ready | 读取 F:\前沿虚拟偶像\实测产物\20261211-全链路复跑\链路运行结果.json，第 1311 行起，可见 deployment_ready=true、quality_ready=false | 部署标记需要结合视觉质量与实际 blocker 解读 |
| 少样本零训练批次 | 历史缺陷为 drop_last=True 丢弃尾批 | 已改 drop_last=False，TEMP/audit_training_small.py 真实 CPU steps=1、parameters_changed=True | AUD-008-A 已修复，训练质量独立验收 |
| ONNX 回读失败返回成功 | 历史缺陷为吞异常后 return 0 | ORT import/session/run 异常传播，CLI 注入失败 exit 1，model.json 延后到推理成功才写 | AUD-008-C 已修复，真实 ONNX/ORT 回归通过 |
| 标签越界静默截断 | 历史缺陷为 np.clip | 缩放前拒绝 >=NUM_CLASSES，9/255 失败及合法/翻转回归通过，无 ignore 契约 | AUD-008-B 已修复 |
| PSD 独立接口忽略创建成功字段 | 历史缺陷为 bridge 忽略 success 并保留默认路径 | 当前要求 success、显式路径、文件存在且非空，TEMP/audit_psd_bridge.py 复跑 5/5 | AUD-001 已修复，真实宿主验收待补 |
| “全部测试”覆盖不足 | run_all_tests.sh 只执行 Go 范围，skip-go 直接结束 | `bash F:/前沿虚拟偶像/run_all_tests.sh --skip-go` | 需明确各语言和真实宿主测试覆盖，不以脚本名称推断全部通过 |

以下命令仅重现旧版 drop_last=True 的零批次数学条件。当前实现已保留尾批，真实 CPU 更新回归已通过。

```powershell
Set-Location 'F:\前沿虚拟偶像'
python -B -c "from training.train import split_indices; from torch.utils.data import DataLoader; a,b=split_indices(2,.15,0); print('train=',len(a),'val=',len(b),'batches=',len(DataLoader(a,batch_size=4,drop_last=True)))"
```

### 现有验证入口

| 范围 | 入口 | 执行及证据边界 |
|---|---|---|
| Go | F:\前沿虚拟偶像\api 下 `go test ./...` | 首跑和缓存故障见原测试记录，隔离缓存复测退出 0 |
| 前端 | web\lib\api-client-generation.test.ts、generation-task-recovery.test.ts、live2d-motion.test.ts；web\scripts\security-audit.test.mjs | 已记录 24 契约加 4 安全通过。web\package.json 第 7–13 行缺统一 test 脚本 |
| 类型检查 | `node node_modules/typescript/bin/tsc --noEmit --incremental false` | 原测试记录退出 0 |
| 分层算法 | `python -B tools/score_layering.py --selftest` | 在 F:\前沿虚拟偶像 执行，轻量自测 |
| 真实分层（ISNet / self_split） | `python -B tools/score_layering.py --selftest`；`SemanticSegmenter(model_type="self_split")` | 前者是评分器负对照；后者需在真实立绘上跑并保留 report（逐部件像素/连通域/前景归属率） |
| rig 取证 | `python -B tools/rig_acceptance.py --manifest <model3.json> --out <报告路径>` | 生成渲染与验收证据，本轮未执行 |
| 变形导出像素 | `python -B tools/verify_deformer_export_pixels.py realistic` | 会重建测试输出目录，本轮未执行 |
| 训练轻量自测 | `python -B -m training.train --self-test --device cpu --size 64 --base 8` | 主线程再次执行通过，CPU logits `(2,9,64,64)` 前向/反向通过，覆盖训练机制 |
| 自定义模型冒烟 | `python -B -m training.smoke_test` | 本轮退出 0，6 张合成图、CPU 两轮训练、ONNX 与业务回读完成。val_mIoU=0.0352，仅输出 clothes_top，模型质量待改进 |
| 反复服务验证 | F:\前沿虚拟偶像\scripts\repeat_verify.py，第 42 行起 | LIVE2D_SMOKE=1，placeholder 模式证据范围需单独记录 |
| 安装包验收 | F:\前沿虚拟偶像\scripts\windows\verify_desktop_install.ps1；.github\workflows\acceptance-windows.yml，第 1–6 行 | 安装及后端探活之外，GUI、摄像头和桌宠行为仍需真机结果 |

## 模型和运行时许可证据

| 对象 | 本轮读取或定位的载体 | 可确认范围与缺口 |
|---|---|---|
| 项目源码 | F:\前沿虚拟偶像\NOTICE，第 4 行起；desktop\Cargo.toml，第 9 行；native\face_tracker\Cargo.toml，第 8 行 | 项目声明 AGPL-3.0，各第三方组件仍按其原许可核对 |
| See-through 源码 | C:\Users\Administrator\.cache\live2d\see-through\see-through-main\LICENSE，第 1 行起 | Apache-2.0 许可文本存在 |
| SemanticSam checkpoint（已不随仓库使用） | C:\Users\Administrator\.cache\live2d\models\l2d_sam_iter2\checkpoint-18000.pt（原 `core/segment_engine/l2d_sam.py` 已删除） | 权重曾在本地缓存，官方模型卡为 Apache-2.0（见 TECHNICAL_EVOLUTION_PLAN.md 官方来源）。后端已于 2026-12-15 移除，仓库不再分发或调用该权重 |
| SAM2/GD（已移除） | 本地模型缓存（原 `core\segment_engine\sam2_gd.py` 已删除） | 曾有历史运行证据；后端与权重均已退出仓库，分发前无需再核该权重条款，恢复使用时须重新取证 |
| Qwen | F:\前沿虚拟偶像\llm_bridge\providers\router.py，第 84 行起 | 只有默认模型名 qwen2.5:3b 接入事实，未核验本机模型实物及对应模型卡 |
| 面捕模型 | F:\前沿虚拟偶像\models\face | YuNet 和 478 点 ONNX 文件存在，未见该目录随附许可载体 |
| Cubism Core | F:\前沿虚拟偶像\NOTICE；requirements.txt，第 98–106 行 | Core 为 Live2D 专有组件，live2d-py 包装层许可与 Core 原始条款分别适用 |
| 许可治理 | F:\前沿虚拟偶像\docs\license-policy.md；scripts\check-license-bundle.sh；scripts\fossa_license_inventory.py | 有许可规则和扫描入口，模型授权结论仍需逐个载体与版本确认 |

本地证据没有对外上传。历史产物的存在、调用链实现、单项测试通过、官方 Core 验收和目标宿主兼容性分别保留其验证范围。

## 当前修复及最终复跑补记

AUD-001 与 AUD-008-A/B/C 已实现修复。PSD bridge 的 success、显式路径、文件存在及非空边界 TEMP 注入复跑 5/5。小数据 CPU 真实 steps=1、parameters_changed=True。标签在缩放前拒绝 >=NUM_CLASSES，合法类别与翻转、9/255 非法值回归通过，当前无 ignore 契约。ORT import/session/run 异常传播，CLI 注入失败 exit 1，保留 sentinel，失败不产生 model.json，清单延后到 ORT 推理成功后写入。TEMP/audit008_regression.py 最终四组通过，真实 ONNX/ORT 导出推理及 load_manifest + runner.run 业务单输入 CPU mask 与 PyTorch ArgmaxExport 完全一致，完整训练数据质量、mIoU及真实角色图质量待测，训练 self-test CPU `(2,9,64,64)` 前反向再次通过。

主线程最终复跑 Go 隔离缓存全套退出 0，TS 三文件编译后 24/24、安全 4/4，无跳过，tsc --noEmit --incremental false 退出 0，分层评分 selftest 9/9。git diff --check 退出 0。这些结果覆盖对应测试入口。

PSD AUD-013 已修复于 core/psd/creator.py:182，设置 `psd._merged_alpha = True`。两套同一角色输入的 41 层产物逐层 RGBA 精确，force recomposite 后 saved merged preview 与 manifest RGBA MAE=0.003410657/0.008328756，alpha MAE=0.00014114。此前 psd-tools composite 读取的 alpha 差异由 recomposite 模式处理，不以 RGB 单通道相等代替透明合成验收。psd-tools 1.21.0 私有 API 兼容风险待关注，Photoshop/Cubism 宿主透明合成仍待实测。

官方 Core 对两组既有模型直接复验，一致性与加载、idle 60 帧及 physics 90 帧均通过。中性与 AngleX ±30 姿态渲染成功且摘要不同。+30 PNG 可见头颈横向条带裂缝或重叠，视觉门未通过，不能以帧回放通过推导视觉通过。结果见 `实测产物/20261212-audit/rig_runtime_audit.json`。

training 下 datasets、annotations、experiments、evaluation、checkpoints、reports 六个实际目录已创建，根 .gitignore 忽略其私有内容。根 AGENTS.md 记录长期研发要求。AUD-012 播放器零纹理失败判断有源码证据，动态复现待执行。
