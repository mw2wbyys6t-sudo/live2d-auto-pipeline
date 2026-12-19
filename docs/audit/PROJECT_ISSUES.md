# 项目问题清单

## 2026-12-19 分层与绑定缺陷修复进展（分支 `dev/20261219`）

- **已修复（待 Cubism Core / 宿主复验，B）**：`NeckBand` 被 `head_assembly_bottom()` 纳入长发骨骼（`Hair_Back` 等）导致 `boundary_y >= band_bottom_y` 全域冻结的问题已修复（实测 `demo_input.png` `NeckBand` 最大位移 `0.00 → 77.69 px`；纯净角色 `43.96 px`）；`SkirtHemSway` 已绑定 `skirt_hem_L/R`；`EyeBlink_L/R` 与 `LAYER_BONE_MAP` 补齐 `eye_pupil_*`/`eye_highlight_*`/`tear_*`（实测 41 网格 **`UNBOUND: []`**）；新增无缝循环 `dance` 动作。
- **已修复（A，浏览器渲染实证）**：`build_rig_spec()` 已按 `STANDARD_LAYER_ORDER` 规范排序 `draw_order`（修复此前字母序导致 `clothes_top` 盖手臂、`hair_back` 盖脸、`neck` 盖领口的严重渲染缺陷）；`composer.FACE_FEATURE_PARTS` 补齐 `eye_pupil_*`/`eye_highlight_*`/`eyelash_*` 消除左眼瞳孔白洞；`AmodalCompleter._prefer_interior_known()` 排除暗描边像素避免棕色/深蓝描边渗入遮挡区。
- **已修复（A，单测通过）**：`AUD-013` 在 `core/psd/creator.py` 补 `psd._background_color = None`，`psd-tools 1.28.0` 下 `core/psd/test_edited_psd.py` 精确通过（`topil()`/`composite()` 均为 `[0, 128, 255, 200]`）。
- **已修复（代码与单测 A，学习式补全仍 D）**：`AUD-004` 中 Laplace 调和填充已改标 `"laplace_harmonic"`（保留 `"diffusion"` 字典兼容），补齐 `last_completion_info` 真实边界色差指标（`boundary_rgb_mae`）与 `is_learned` 标记；`pix2gestalt` 仍为占位桩。
- **已修复（Python 重编译 A，前端/Go 1.26 构建与 Core 验收 B）**：新增 `live2d_builder/exporter/bindings_recompile.py`、`POST /api/rig-editor/recompile` 及前端 `RigEditorPanel`「重编译 `.moc3`」按钮（并修复 `AUD-012` 播放器零纹理静默成功）。实测 `character.bindings.json` 逆向编译 `.moc3` 与原产物同为 `313,408` 字节。
- **诚实限制（未掩盖）**：无 GPU / 无自研分层权重时，`semantic_hsv_fallback` 仍会在腿/臂旁残留极细棕色轮廓线；闭眼合成眼睑略浅、闭口立绘无绘制口腔内壁；Go `1.26` 测试、`web` `tsc`/构建与 Windows `live2d-py` 官方 Cubism Core 宿主导入仍待对应环境复验。
- **保留未改**：Go `POST /api/segment` 保持未登记自研模型硬阻断策略；`SemanticSegmenter("auto")` 已优先探测 `models/custom/` 槽位。

## 2026-12-19 合并与交互/漏洞修复

- 分支合并：本地工作分支 `trae/agent-xL2pzO` 与 `main` 均指向 `ece0fb2`，`git checkout main && git merge --ff-only trae/agent-xL2pzO` 返回 Already up to date；未推送远端。
- AUD-015 · P1 · PSD 合并预览透明通道丢失：psd-tools 1.18.0 的 `PSDImage.new` 默认 `_background_color` 会输出不透明黑底，且仅写私有 `_merged_alpha` 不再写入 `SAVING_MERGED_TRANSPARENCY`，导致 `psd.composite()` 返回 RGB、透明像素 alpha 变 255。已在 `core/psd/creator.py` 清空背景色并写入 Mtrn 标记（保留旧属性兼容）。Python `test_edited_psd.py` 2 passed；Go `TestExportEditedPSDRealRoundtrip` 通过真实 PSD 回读。
- INT-001 · P1 · 工作台顶部菜单下拉被裁剪：`MenuBar.tsx` header 的 `overflow-x-auto` 把绝对定位下拉裁成 0 可见高度，八个菜单无法点击。移除该溢出裁剪后浏览器实测菜单可见且 6 个文件菜单项均可命中执行。
- INT-002 · P2 · 全新工作台误报最近作品失败：后端无记录返回 404 属于正常空状态，前端 `getLatestGeneration` 却将其计入 `loadError`。现 404 返回 null，新增 TS 回归；浏览器实测错误横幅消失。
- INT-003 · P2 · 「去写提示词」无反应：按钮只调用未挂载的 `setInspector`。现宽屏直接聚焦 `#prompt-input`，窄屏先打开左抽屉再聚焦；浏览器实测焦点落在提示词文本框。
- INT-004 · P2 · 桌面视口「设定」「面板」为可见失效按钮：对应抽屉仅在窄屏显示。工具栏入口按断点隐藏（设定 `lg:hidden`、面板 `xl:hidden`、作品 `min-[1700px]:hidden`），浏览器实测不再可见。
- INT-005 · P1 · `/chat` hydration 失败：欢迎消息在渲染期生成 `new Date()`，服务端与客户端时间文本不一致产生 10 条 React error。欢迎消息改用空时间戳；新增聊天页回归；浏览器实测控制台 0 error/warning 且发送消息仍可用。
- INT-006 · P2 · `/health` 复制诊断无反馈：剪贴板 API 失败时静默。现回退临时 textarea + `execCommand('copy')`，仍失败则显示可见错误提示；类型检查与生产构建通过，最终提示分支待有剪贴板权限的浏览器复测。
- SEC-001 · P2 · 生产依赖 semver ReDoS（GHSA-rfgr-cjwv-66j6，7.8.5）：`web/package.json` overrides 升至 `^7.8.6` 并更新锁文件；官方 registry `npm audit --omit=dev` 生产依赖 0 漏洞。本环境 npm 镜像不支持 audit 端点；构建期 picomatch 命中 CVE-2026-112366 无上游修复，仍仅存在于 devDependencies。
- 验证记录：Go `go test ./...`、`go vet ./...` 退出 0；Python 业务回归 50 passed / 4 subtests；TS 单测 58/58、chat 页 8/8、`tsc --noEmit` 与 `npm run build` 退出 0；`git diff --check` 退出 0。环境自检页另显示面捕模型/ONNX Runtime 未安装、GPU 为 CPU，属本机依赖缺口，未伪装通过。

## 2026-12-14 自研卷发模型路线设计

- 自研实例拆分、学习式完整形状与纹理补全方案为 D，已形成研发设计，尚未实施、训练或验收。现有真实语义与复杂卷发整体仍为 C。路线图为 docs/plans/2026-12-14-自研卷发拆分与遮挡补全模型路线图.md，参数量和验收数值均为拟定目标。

## 2026-12-14 真实图片验收尝试

- 真实语义理解 C，登记模型数量 0。对 docs/assets/demo_input.png 实际执行自研原型，因没有清单和权重退出1，未发生推理。不能将受控掩码测试当成语义验收。
- 复杂卷发拆分 C。当前参考画为长直发，不能代表复杂卷发。用固定颜色及矩形范围制作的人工代理掩码严重混入背景、领带与裙子，调用几何拆分仅验证掩码的分割和并集，不证明发束语义正确，更不代表真实模型输出。
- 真实纹理局部补画 C。已有样例图人工遮住发丝内126像素，Telea 回填的 RGB MAE 为42.29/255，最大通道误差109，可见像素保留。局部结果未达到可宣布隐藏纹理补全验收通过的依据，且不能代表原本被遮挡区域的真值。
- 样例图素材来源和用途许可未确认，仅用于本机检查，不作为授权训练集或对外发布素材。无完整人工分层真值、真实卷发案例和自研权重，三项整体均未验收通过。证据见 output/real-layer-acceptance-20261214，细节见执行日志。

## 2026-12-14 五步分层原型

- 整体 C。新增独立 tools/layering_prototype.py，串联自研模型原始分数或显式人工测试掩码、现有运动部件拆分、局部补全、网格参数绑定及离线动作检查。旧 API 与 Go 入口保持原调用，未强制接入实验 CLI。模型注册数量为 0，第一步真实语义理解未验证。
- AUD-004 局部 A。face/face_base 纳入现有邻域或封闭洞补全。普通图层最终 PNG 逐像素对照原画，来源侧车新增 altered_runs、复制/变化像素数、补画方法和拒绝原因及未认领前景数。RGBA 一致不能证明语义归属，变化像素包含软掩码及派生内容，不能全部当作隐藏纹理预测。
- 动作原型局部 A。复用现有 hair_sway 变形函数，新增离线三角形网格光栅化与 ParamHairSwing 绑定。静态重叠图层采用 source-over，不能调用仅适用于互斥分区的 composite_partition。受控 256×320 角色输出 6 层及 7 姿态，静态重组 MAE/max 均为 0，固定脸衣参考域极限漏底由 352/351px 降为 0。无参考域时漏底结论为 null。
- 已有 layer_008.png 另做 600×900 离线变形回读，仅作既有像素网格测试，临时以 hair_bangs 命名不代表真实语义识别。后发仍报告无法安全前后拆分。学习式形状/纹理补全未实现，本轮未输出或回读 PSD/MOC3，未验证 Cubism Core、VTube Studio 或视频级效果。
- 最终产物位于 output/five-step-prototype/verified，其他早期 completed 目录保留为历史实验，不作为最终验收依据。具体命令及范围见执行日志。

## 2026-12-14 质量门证据边界修复

- AUD-005 局部 A。复现并阻断 NaN/越界检测置信度、补画布尔标记或补画像素存在但 status 非 completed 时漏查证据、任意槽位通过 absent 豁免、仅 absent 无理由的隐藏槽位豁免。无效数值归一为缺失，避免 NaN 写进 JSON。保留有理由的眉毛和单侧手/腿不适用契约，不生成隐藏部件。
- 缺关键层、实际 alpha 为空、路径不可读原有质量阻断通过回归。layer_quality.check_required 修正空掩码仅凭名称算存在的问题。静态 alpha 缺少关节或源图前景时相关子项仍为 unknown，不扩大为必须提交所有动态证据的新要求。
- API 调用链核对为 _run_segment → build_manifest/assess_geometry → write_manifest → segment_image，返回和落盘 quality_ready 一致。API 允许候选层导出契约保持，未改 api_server.py。PSDCreator 在 API 回归中替代，PSD 和真实模型/宿主未验，整体 C。
- 上次 fastapi 缺失已用用户指定 uv 临时依赖命令解决，上轮 37 passed。本轮同命令 62 passed，score_layering 自检通过，详见执行日志。

## 2026-12-14 遮挡范围与拆分五官修复

- AUD-004 局部 A。普通 composer 路径统一将前排遮挡限制在后层 12px 邻域或后层封闭洞内，并排除源图 alpha 为零的像素。移除以整块前排面积占比决定补画范围的行为，避免远处不连通部件污染及整块扩大后被守卫跳过。保留膨胀比守卫与 Spine 专用后处理原有契约。
- 五官去残影局部 A。补齐眉毛、虹膜、瞳孔、高光、上下睫毛、嘴唇、牙齿、舌头及口鼻别名，登记遗漏的眼白和虹膜绘制顺序。眉毛与口鼻移至刘海之前，保持口腔、舌、牙、唇、嘴线顺序。14 种拆分名称逐项回读脸层 PNG，另检查全名称登记及顺序。
- 合成 PNG 范围验证通过，产物位于 `/tmp/layering-pixel-audit-final/`。真实立绘动态移开遮挡、PSD、MOC3 和宿主未验，整体仍为 C。12px 是局部几何推断宽度，无法恢复开放轮廓后的完整隐藏纹理。无 OpenCV 时封闭洞补画退化为原有膨胀能力。API 测试因缺少 fastapi 未收集，详见执行日志。

## 2026-12-14 分层案例对照增量

- AUD-004 局部 A。补画器与普通合成路径原将可见区域 alpha 改成 255，破坏发丝等半透明边缘。现保留可见源 RGBA 与软掩码，仅遮挡补画区域使用补画像素。合成输入 PNG 落盘回读通过，真实立绘、PSD 与动态宿主未验。
- AUD-004 整体仍为 C。学习式补画未接通，传统 Laplace 填色不能视为生成式纹理重建。未增加图层数量，未替换现有分层模型。
- 案例证据限于三个 B 站视频公开说明及 img2live2d-skill README/LICENSE。265 层案例说明明确为已完成示例，新立绘需图像编辑能力。视频画面未逐帧验证，用户上传图在当前挂载目录缺失。img2live2d 代码 MIT，角色素材单独许可，未复制外部代码、权重或角色素材。svg-live2d 许可未核实，未引入。

## 2026-12-13 桌面交付未决项

- 旧桌面端接受固定端口上任意 TCP 响应的问题已改为独立进程和身份探针。仅托管模式使用新认证。旧 localhost 存储未自动迁移。端口冲突会阻止启动。旧 WebView 的草稿、动画、记忆和偏好仍依赖本地存储，保存端口不能代替文件级恢复。
- Python、推理、ASR/TTS 和面捕尚无统一逐服务版本、取消、恢复和资源指标。尚需验证复杂子进程退出、桌宠与主窗口联动、跨屏、原生设备授权和文件管理。托盘更新改成用户手动发起，签名更新、数据恢复、版本回滚待验证。
- 用户指定的反馈收件人已设为默认，NEXT_PUBLIC_FEEDBACK_EMAIL 覆盖时须同时传给前端与 Rust。邮件客户端实测待补。自然少女声待授权音源或更高质量合成。未验收模型中心断点续传和许可证、全流程模型质量、离线安装和卸载。

## 2026-12-13 菜单与帮助中心增量

- 已修复：菜单栏 编辑 的撤销/重做原为置灰占位；现由 `lib/layer-history.ts` 提供真实历史，覆盖图层顺序、显隐与透明度，浏览器实测通过。像素编辑历史仍未接入。
- 已补齐：帮助菜单原仅三个外链；现进入 `/help` 帮助中心，含快速开始、工作区边界、快捷键、6 条 FAQ、故障排查与版本入口。
- 未解决：作品库存在一条后端 `latest` 指向的历史占位记录，显示为「未命名作品」且无缩略图；数据来自 8081 后端，不是前端映射错误。需要用户在资源中心删除或重新生成。
- 未解决：前端开发服务器当前代理到的后端只有 3 条作品，8080 有 11 条，属于本机多实例并存，配置未统一。

## 2026-12-13 并行集成后的剩余问题

- P3 C。缺自研分层权重登记。手工图层目录和侧车已落盘，当前作品会话切换新目录，跨刷新关联、选区转移、羽化、遮挡补全及 PSD 回读未完整验证。
- AUD-005 C。静态 PNG 几何检查已接入 quality_ready，缺源图轮廓时漏底子项未知。动态头颈裂缝仍待验证。下方为历史复现。
- P5/P6 C。手工绑定预览版本移除 Moc，需要重新编译后交付。ZIP 校验 PNG、MOC3 基本结构及动作引用，历史包回读通过，宿主仍待验。时间轴支持单独导出与模型 ZIP 内注册 Studio 动作组。
- P7–P11 C。已实现窗口顶部停靠、跟随和跳跃，脚部定位、桌面宿主及多屏未验。人格与记忆按角色本地保存，聊天页主动问候复用流式对话服务，真实生成待验。音频分析采用音量示意，未完成本地识别和真实模型逐帧同步。任务仅列最近 100 条生成，资源查询仅覆盖作品、模型和角色。

## 2026-12-19 Round 3 分层净化、紧凑变形器与真人关节修复（dev/20261219）

- **已修复并完成 Linux 实测与 Chromium 回读（A）**：
  - `semantic.py`：剥离贴近肢体的 2px 细描边归还 `arms`/`hands`/`legs`，消除裙侧/裙下悬空棕丝（`clothes_bottom` 下界 `1002 → 764`）。
  - `amodal.py`：`_prefer_interior_known` 腐蚀 1–2px 去除抗锯齿白/褐晕并过滤深色部件的极亮离群像素。
  - `composer.py` + `moc3_pipeline.py`：闭合微笑线合成合规 D 形 `mouth_cavity`（酒红腔体 + 象牙白上牙 + 珊瑚粉舌头，`rest_opacity=0.0`，`open=0` 满幅静止框、`0.08..1.0` 展开淡入）；闭眼睑改用纯肤色底 + 单条闭合睫毛弧（`_eye_deform` 对齐 0.62 锚点，消除双线空心椭圆）；修复 `with_body_follow` 漏传 `opacity=shape.opacity` 缺陷（此前侧倾时 `cheek`/`tear_*`/`mouth_cavity` 会闪现为 `1.0`）。
  - `moc3_pipeline.py`：`_tight_rest_rect` 替换 `_member_rect` 去除 `ParamBodyAngleZ` 弧线虚胖，全量变形器面积比降至 `1.17×–1.73×`（眉 `32× → 1.50×`、眼 `9.3× → 1.25×`、嘴 `10.6× → 1.49×`、肩 `10× → 1.25×`、头 `14.9× → 1.17×`）。
  - `pipeline.py` + `deformers.py` + `parameters.py` + `motion3.py`：按图层包围盒推导肩/肘/髋/膝/踝解剖学枢轴并防止 `sock_*` 覆盖 `Calf_*`；手臂放宽至 `±160°`、肘部 `±135°`（紧窄过渡带实现刚性 90° 内弯）、髋 `±90°`、膝 `±120°`；新增 `cheer`/`flex_90` 并升级 `wave`/`walk`/`dance`（9 组 / 108 曲线）。
  - 验证：`pytest` `67 passed, 4 subtests passed`、`score_layering --selftest` 9/9、PSD `41 层 / top_alpha_zero=True`、`bindings_recompile` `307,840 B`、Chromium `demo_v5_*` 无报错。
- **诚实剩余边界（B/C，未解决）**：
  - 无 GPU / 无 `models/custom` 或 `sam2_gd` / `pix2gestalt` 权重，复杂背景与叠层服饰仍受限于 `semantic_hsv_fallback`；短袖仍随 `clothes_top` 固定，±145° 高举时上臂根部与袖口存在轻微分缝。
  - `ParamMouthForm` 微笑弯弧在大张口时会轻微触及上牙上缘；`dance` 大幅抬腿暂未做裙摆动态碰撞避让。
  - 无 Go 1.26.0 工具链与 Windows `live2d-py`/Cubism Core 5.0.0/VTube Studio 环境，`runtime_ready=False`，正式宿主验收待 Windows 复测。

## 2026-12-19 Round 4 四肢关节断裂/分离根治与刚体前臂旋转（dev/20261219）

- **复现与根因（`diag_joints_v5.png`）**：
  1. `ParamBodyAngleZ` 此前直接烘焙在所有四肢网格顶点键形中，先于 `LegRotation_*` / `LegLowerRotation_*` / `ArmRotation_*` 执行；在 `BodyAngleZ=18°` 下小腿枢轴停在旧静止膝点，直接把 `calf_L` 从 `thigh_L` 撕开约 `100px`。
  2. 肩/肘/腕/髋/膝/踝切缝存在 `0px` 重叠（`+1px` 硬缝，`thigh` 与 `skirt_inner` 间距 `+15..20px`），运动必然裂口。
  3. `ArmRotation_*` 误挂根级且 `ShoulderLift_*` 使用 `lift_lean`，躯干倾摆位移在手臂旋转空间内被转偏导致脱肩。
  4. `STANDARD_LAYER_ORDER` 此前把 `arm_upper_*` 排在 `clothes_top` 前、把 `thigh_*` 排在 `clothes_bottom`/`skirt_inner` 前，抬腿与高举穿模。
  5. `ElbowBend_*` 为 3 键形线性插值的 `warp` 变形器（`[-135°, 0°, 135°]`），在 `±90°` 处线性弦长坍缩至约 `0.49×` 压扁前臂与手腕；`semantic.py` 细线归还顺序误将 `hand_R` 污染至 `y=528`；HSV `clothes_top` 含 `1056px` 右袖外悬浮纯白背景孤岛。
- **已修复并完成 Linux 实测与 Chromium 逐帧回读（A，宿主仍 B）**：
  - `deformers.py` + `moc3_pipeline.py`：引入根级 `BodyRotationZ` 接管 `ParamBodyAngleZ`（`TRUNK_MAX_CHAIN_DEPTH=6`），`LegRotation_*` 挂 `BodyRotationZ`、`ArmRotation_*` 挂 `BodySway`、`ShoulderLift_*` 改为纯 `lift`；消除所有四肢网格上的 `ParamBodyAngleZ` 顶点烘焙（`.moc3` `307,840 B → 184,384 B`）。
  - `composer.py` + `pipeline.py`：调整 `STANDARD_LAYER_ORDER`（`arm_upper_* < clothes_top < arm_lower_*`、`thigh_* < skirt_inner`）；新增 `synthesize_limb_joint_caps`（仅写目标层 `alpha==0`，保留现有不透明像素，含 `skirt_hem_L/R` 与 `waistband` 覆盖及亮肤色采样），实测所有四肢接缝重叠 `586–2430 px` 且全部四肢 `empty_rows=0`；`_anatomical_joint_positions` 在重叠圆球时将肘/膝枢轴锚定在下节顶缘（球心）。
  - `deformers.py` + `moc3_pipeline.py`：将 `ForearmRotation_L/R` 晋升入 `DEFAULT_ROTATION_DEFORMERS` 替代压扁手腕的 `ElbowBend` warp（带 `hard_enabled` 或上下臂重叠 `≥6px` 门禁，旧 `0px` 输入安全退回 `ShoulderLift_*`）。
  - `semantic.py`：交换细描边归还顺序为 `(legs, arms, hands)`（`hand_R y` 收敛至 `[674, 715]`）；剔除 `clothes_top` 中与主衣体断开的 `<5%` 纯白背景孤岛（`1056px`）。
  - 验证：`pytest` 退出 `0`（**71 passed, 4 subtests passed**）、`score_layering --selftest` 9/9、`git diff --check` 退出 `0`；`clean_demo_v7` PSD `8,170,370 B`（`41` 层 / `top_alpha_zero=True`）、`bindings_recompile` `184,384 B` 与原 `.moc3` 一致；Chromium `diag_joints_v7.png` / `demo_v7_contact_sheet.png` / `diag_zoom_v7.png` 零报错，极端组合姿态（`BodyZ 18° + Hip 35°/-20° + Knee ±75° + Arm ±110°/±90°`）红点枢轴全部锁定关节中心、无断骨/白缺口/手腕压扁。
- **诚实剩余边界（B/C）**：短袖仍随 `clothes_top` 刚性移动（未独立拆分 `sleeve_L/R`）；无 Go `1.26.0` 与 Windows `live2d-py` Cubism Core 5.0.0 宿主环境，`runtime_ready=False`。

## 2026-12-19 Round 5 整体自然度调优（待机/动作曲线/口内贴合/次级物理，dev/20261219）

- **复现与根因（`diag_filmstrip_v7.png` / `diag_faces_v7.png`）**：
  1. `_IDLE_AMPLITUDE_PREFIXES` 漏配 `ParamArm*`/`ParamLeg*`/`ParamShoulder*`/`ParamMouthOpenY`，放宽关节行程后回退 `0.20` 导致待机狂甩手臂 `±32°`、踢腿 `±24°`。
  2. `walk`/`cheer`/`dance` 仍沿用小行程时期的归一化比例（`walk` 出现 `±40°` 交叉劈叉、`cheer` 出现 O 型菱形屈膝、`dance` `BodyZ ±13°` 且踢腿离地），且 `_frame_value` 为生硬折线插值。
  3. 合成 `mouth_cavity` 锚点过低且含重复上缘描线，配合 `MOUTH_OPEN_STRETCH=0.25` 导致张嘴时闭合嘴线切进上牙。
  4. 预览页此前仅用固定 `Math.sin` 摆动发束/裙摆，且 `setPose` 未重置上一帧参数。
- **已修复并完成 Linux 实测与 Chromium 胶片条/特写回读（A，宿主仍 B）**：
  - `motion3.py`：显式收窄待机（`ArmLA/RA 0.022`、`ArmLB/RB 0.015`、`Leg* 0.008`、`MouthOpenY 0.0`），`_frame_value` 升级三次 `smoothstep` 缓入缓出，重标定 `nod`/`look`/`talk`/`wave`/`walk`/`cheer`/`flex_90`/`dance` 为正面视角自然幅度（`walk` 髋 `[-6.28°, +6.28°]`、膝 `±7.66°`、平行轻步；`cheer` 平行微晃无 O 型腿；`dance` 重心稳固 `BodyZ ±6.8°`）。
  - `composer.py` + `moc3_pipeline.py`：`mouth_cavity` 上沿贴合闭合微笑弧（`my0+1`）并移除重复上缘描线、`MOUTH_OPEN_STRETCH` `0.25 → 0.08`、`MOUTH_FORM_BOW` `0.8 → 1.15`。
  - `live2d_demo_preview.html`：升级为按头/躯干角速度驱动的二阶弹簧阻尼次级物理（发束、裙摆、下摆、躯干滞后回弹），并修复 `setPose` 默认重置。
  - 验证：`pytest` 退出 `0`（**72 passed, 4 subtests passed**）、`score_layering --selftest` 9/9、`git diff --check` 退出 `0`；`clean_demo_v8`（`9` 组 / `130` 曲线，`.moc3` `184,384 B` == 重编译 `184,384 B`，PSD `8,170,446 B` / `top_alpha_zero=True`）；Chromium `diag_filmstrip_v8.png`、`diag_faces_v8.png` 零报错。
- **诚实剩余边界（B/C）**：极限 `AngleX=-25° + AngleZ=-8°` 时左肩领口与后发交界仍存在轻微蓝色阶梯；`Big Open (1.0)` 大微笑时嘴角两处小弯点略高于齿列外角；短袖仍随 `clothes_top` 刚性移动；无 Go `1.26.0` 与 Windows `live2d-py` Cubism Core 5.0.0 宿主环境，`runtime_ready=False`。

## 2026-12-19 Round 6 消除前臂中段多余假关节（肘部切缝与枢轴精准对齐，dev/20261219）

- **复现与根因（`diag_arm_ruler.png` / `diag_arm_bend_v8.png`）**：
  - `split_limb_segments` 此前按裸露手臂高度 `50%` 切分，忽略了短袖盖住的上臂肩头，导致真实肘部（`y ≈ 495–505`）保持僵直，而切缝与 `ForearmRotation_*` 枢轴下移约 `56–65px` 至 **`y = 560`**（前臂中段），形成“肘部不动、前臂中段多出一个可弯曲假关节”。
  - `_anatomical_joint_positions` 此前按整个斜向小臂包围盒中心计算肘/膝 `x` 坐标，使 `ForearmRotation_R` 偏移至 `x=277`（偏离皮肤中心约 `22px`）。
- **已修复并完成 Linux 实测与 Chromium 复核（A，宿主仍 B）**：
  - `core/segment_engine/part_split.py`：在存在 `clothes_top` 且肩头高于裸露手臂上缘时，按 `shoulder_y = ct_top + 0.22 * ct_h` 到腕底的 `0.46` 比例定位真实肘部（校验连贯与面积下限，缺衣层回退中点）。
  - `live2d_builder/pipeline.py`：新增 `_band_center_x`，按接缝带 alpha 像素中位数定肘/膝枢轴 `x`。
  - 实测（`clean_demo_v9`）：`ForearmRotation_R` 由 `[277.0, 560.0]` → **`[299.0, 495.0]`**、`ForearmRotation_L` 由 `[554.0, 560.0]` → **`[531.0, 494.0]`**（精确命中画师肘红晕）；`arm_upper <-> arm_lower` 重叠 `838 / 812 px`、`clothes_top <-> arm_upper` 重叠 `977 / 978 px`；`.moc3` `184,448 B` == 重编译 `184,448 B`，PSD `8,172,130 B`（`41` 层 / `top_alpha_zero=True`）；Chromium `diag_arm_bend_v9.png` / `diag_arm_joints_v9.png` 零报错，前臂恢复完整刚直，仅在真实肘点弯折。
  - 验证：`pytest` 退出 `0`（**`73 passed, 4 subtests passed`**，新增 `test_elbow_split_uses_clothes_top_shoulder_and_seam_band_pivot_x`）、`score_layering --selftest` **9/9**、`git diff --check` 退出 `0`。
- **诚实剩余边界（B/C）**：`live2d_demo_preview.html` 滑块标签已同步修正为 `ForearmRotation_L/R`；短袖仍随 `clothes_top` 刚性移动；无 Go `1.26.0` 与 Windows `live2d-py` Cubism Core 5.0.0（`runtime_ready=False`）。




## 审计范围与证据

审计日期为 2026-12-12，分支为 `audit/project-evolution-20261212`，提交基线为 `91757d78349f25a99227fa3b911f3e411d1b9a28`。行号对应本轮读取的工作树，包含既有未提交改动。

证据等级 S 表示本轮静态源码核验，T 表示主线程提供的测试或环境实测记录，H 表示历史执行记录。复现步骤的执行状态逐项记录。AUD-001 已完成边界故障注入与修复，AUD-008-A/B/C 已完成修复及对应回归，其余问题待实施。测试通过范围详见 EXECUTION_LOG.md。

## 问题汇总

| ID | 模块 | 问题 | 严重性 | 真实影响 | 证据 | 解决方案 |
|---|---|---|---|---|---|---|
| AUD-001 | PSD bridge | 创建失败转成功，已修复 | P0 | 虚假路径或空文件成功响应 | S/T，TEMP 5/5 | success/path/file/size 校验 |
| AUD-002 | PSD 导出下载 | 旧链路当前图层未贯通，下载 JSON | P1 | 编辑状态丢失、文件类型错误 | 2026-12-13 Go 测试及 PSD 回读，Web 类型/构建通过，CDP 输入阻塞 | 基础 RGBA 编辑导出已实施，后端回读 A，Web B |
| AUD-003 | 导出任务 | 全局进度串任务，已实施隔离 | P2 | 当前导出进度失真 | S/T，Go 与 TS 回归通过 | client_task_id 请求/事件关联，端到端 B |
| AUD-004 | 遮挡补全 | 学习加载占位、固定置信度 | P1 | 隐藏纹理缺少真实重建证据 | S，amodal | 实际方法公开、模型接入与评估 |
| AUD-005 | 质量门 | 几何缺陷未联动就绪 | P1 | 有缺陷样本可能标为就绪 | S，layer_manifest | 独立几何评估接交付 |
| AUD-006 | Python API | 作品设置恢复契约缺失 | P2 | 切换后端工作台能力不齐 | S，路由枚举 | 补齐持久化与能力契约 |
| AUD-007 | 回归入口 | Python/TS 未统一接入 | P2 | 常规回归遗漏业务 | S/T，CI/脚本 | 三语言入口与数量失败码 |
| AUD-008-A | 训练 | 少样本零批次，已修复 | P1 | 未更新模型仍总结完成 | S/T，CPU step=1 | 保留尾批 |
| AUD-008-B | 数据集 | 越界标签 clip，已修复 | P1 | 非法标签污染监督 | S/T，合法/非法/翻转 | 缩放前验证类别 |
| AUD-008-C | ONNX | 回读失败成功退出，已修复 | P1 | 未验收模型发布成功清单 | S/T，四组及真实 ORT | 传播失败，成功后写清单 |
| AUD-009 | 安装启动 | 最低版本失配 | P2 | 接受工具链后续构建失败 | S，start/install/go.mod | 有效版本来源与边界回归 |
| AUD-010 | 桌面 | 仅 TCP 判定就绪 | P2 | 无关服务触发就绪 | S，desktop lib.rs | 身份/协议健康探针 |
| AUD-011 | 工作台状态 | 部分结果全部标 done，已实施修复 | P2 | 未执行阶段显示完成 | S/T，产物与占位图回归通过 | 按产物与已完成事件收敛，完整交互 B |
| AUD-012 | 播放器 | 全纹理失败仍返回 | P2 | 空画布无明确加载失败 | S，loadModel3 | 零层失败、部分降级提示 |
| AUD-013 | PSD 合成 | composite alpha 合成差异，已修复并待宿主验收 | P1 | 回读merged图曾出现不透明alpha，背景比较易误判 | T，最新psd_audit_metrics.json | 强制merged alpha后复测逐层及merged透明度 |
| AUD-014 | custom_model 接入层 | 单通道预处理广播越界、masks 通道索引静默、空部件静默放行，已修复 | P1 | 自定义分层模型契约失真或被 K-means 静默降级 | S/T，合成输入 14 项回归通过 | C=1 归一化裁通道、masks 清单校验+越界报错、过滤后空结果抛 ModelUnavailable |

## AUD-001 · P0 · PSD 创建失败被转换为成功

- 文件与函数为 `api/services/python_bridge.go:295` 的 `CreatePSDPlan`、`api/handlers/handlers.go:1658` 的 `ExportPSD`、`core/psd/creator.py:33` 的 `PSDCreator.create_psd`。
- 证据为 bridge 第 327–336 行创建默认路径并读取 `psd_result.get("psd_path", psd_path)`，第 367–373 行直接返回响应。Creator 第 127–134 行在依赖不可用时生成 PNG 包并设置 `success=False`。Handler 第 1676 行对无 Go error 的返回固定发送成功。
- 复现方案为在隔离环境使 PSD 写入失败或令 psd-tools 不可用，通过 `/api/export/psd` 请求一张合法主图，核对 HTTP 响应与磁盘文件。
- 预期为只有可打开的 PSD 已落盘才报告 PSD 成功，PNG 降级包应返回真实类型和原因。当前代码丢弃 Python `success`，缺少 `psd_path` 时使用预设路径，可出现成功响应指向不存在文件。
- 根因为跨语言结果契约只提取路径和图层数量，业务失败没有进入 Go error 分支。
- 修复为贯通 `success/error/fallback`，校验产物存在性和类型，失败时清除 PSD 成功路径，Handler 按错误分类响应。
- 验收为正常 PSD 可回读，缺依赖、写失败、空目录均无法返回 PSD 成功，降级包可辨识且路径真实。
- 修复状态为已实现。桥接现在对 Creator 失败抛出错误，并要求返回路径对应非空文件。注入失败、缺路径字段、成功但无文件、成功但空文件、成功且有文件 5 种边界结果全部符合预期。Go 隔离缓存全套测试通过。故障注入使用替代 Creator 验证协议，真实 Photoshop/Cubism 宿主仍待验收。
- 证据等级为 S、T。

## AUD-002 · P1 · PSD 导出重做聚类并下载方案 JSON

2026-12-13 增量已修复基础 RGBA 导出链。`startExport` 携带当前图层完整顺序、显隐、透明度和真实画布，`ExportEditedPSD` 直接写出 PSD。新增 PUT /api/layers 保存 sidecar，GET 恢复编辑状态。Go 服务/Handler 测试及 Python PSD 回读通过，Web 类型检查与生产构建通过。浏览器 CDP 输入超时，真实页面下载交互和 Photoshop/Cubism 尚待验证。以下为原始问题记录，图层改名与像素编辑仍不在本次实现范围。

- 文件与函数为 `web/lib/workbench-context.tsx:1308` 的 `startExport` 和 `api/services/python_bridge.go:295` 的 `CreatePSDPlan`。
- 证据为前端第 1382–1400 行仅调用 `exportPSDPlan(work.imagePath)`，下载名为 `_psd-plan.json`，URL 为 JSON data URL。Bridge 第 324–325 行重新运行 `KMeansLayerer(k_clusters=12)`。
- 复现方案为调整当前作品图层名称、层序或像素后选择 PSD 导出，比较下载类型以及 PSD 中的图层与当前工作台图层。
- 预期为导出当前编辑状态的真实 PSD。当前主下载项为 JSON，服务端重新从主图聚类，当前分层目录和编辑状态没有传入该调用链。返回 `psd_path` 时另存路径不能证明主下载项正确。
- 根因为分层规划接口被当作当前作品 PSD 导出接口使用。
- 修复为明确规划与导出契约，导出接收当前层目录、manifest 和编辑版本，复用 Creator 已有 manifest/层序参数，下载真实 PSD。
- 验收为改名、调序、隐藏与像素修改在导出回读中保持一致，主下载文件后缀和内容均为 PSD，失败行为满足 AUD-001。
- 证据等级为 S。

## AUD-003 · P2 · 导出进度接收其他任务事件

2026-12-13 已贯通可选 client_task_id、StageTracker、WS task_id 与前端过滤，同一导出结束保持原 ID。非法 ID 返回 400，旧请求可省略。Go handlers/services、TS 任务隔离回归及生产构建通过。重连持久化未实现，双任务真实浏览器验收待完成，完整链路 B。以下保留原缺陷证据。

- 文件与函数为 `web/lib/workbench-context.tsx:1347` 的 `startExport` WebSocket 回调。
- 证据为第 1353–1358 行只检查 `type` 和 `progress`，未解析或比对任务 ID。
- 复现方案为同时运行两个产生 progress 的任务，向导出连接发送另一任务进度，观察当前导出条。
- 预期为只更新当前导出任务。当前任意符合结构的广播均可更新 processing 状态的导出进度。
- 根因为导出请求、本地 job ID 与后端事件没有共同关联键。
- 修复为请求、事件、重连查询贯通后端 task_id，并过滤过期任务事件。
- 验收为双任务交错、旧事件迟到、WS 重连均不会串进度。
- 证据等级为 S。

## AUD-004 · P1 · 学习式遮挡重建缺失且置信度未校准

2026-12-19 Round 7 更新（C）：`core/segment_engine/layer_manifest.py` 已补齐 `LayerEntry.completion_info` 并在 `build_manifest()` / `to_dict()` 透传（含 `boundary_rgb_mae`、`is_learned`、`filled_pixels`、`quality_note`），`core/workflow.py` 记录 `amodal_completed_count` 与 `completion_info_count`（`test_manifest_preserves_completion_info` 通过）。`_inpaint_pix2gestalt` 学习式权重推理仍未接入（D）。

- 文件与函数为 `core/segment_engine/amodal.py:93` 的 `AmodalCompleter.complete`、第 190 行 `_diffusion_fill`、第 255 行 `_inpaint_pix2gestalt`。
- 证据为第 274–283 行默认模型为空且加载仅占位，第 166–171 行选择 Laplace 或 Telea，第 197–200 行明确 Laplace 邻域均值算法，第 59–65 行为固定方法置信度。
- 复现方案为准备有明确遮挡区和本层可见区的固定输入，调用补全并记录 last_method、manifest 方法与结果，再检查纹理和边界。
- 预期为学习模型可加载、有真实权重和推理记录，内容质量有样本级校验。当前默认路径为经典填充，`diffusion` 对应 Laplace 调和填充，置信度来自方法表，完整学习式语义重建尚缺。
- 根因为 learned hook 没有模型实现和权重接入，方法先验被作为置信度使用。
- 修复为公开实际方法、将方法先验与内容评分分开，补齐模型加载、资源检查、降级信息和固定样本评估。
- 验收为无权重时明确降级，有权重时记录实际模型与版本，可见像素保持，遮挡结果逐层回读并记录失败样本。
- 证据等级为 S，未在本轮运行学习模型。

## AUD-005 · P1 · quality_ready 缺少几何缺陷门禁

2026-12-19 Round 7 复核与增强（B）：旧记录已过期——`build_manifest()` 实际已调用 `assess_geometry()` 并将 `quality_ready` 绑定到 `geometry_quality["status"] == "passed"`。本轮进一步加固 `core/segment_engine/layer_quality.py:assess_geometry`：新增非 amodal 包含重叠（`dup > DUP_CONTAINMENT && iou > IOU_MAX`）与局部重叠（`iou > IOU_MAX`）检测、补齐 `synthesized_overlay_sources` 豁免、对肘部通过记录校验 `_overlap_bbox_error`、当 `paths` 为空仍回查原始层目录执行 `joint_overlap_evidence`、并输出 `unverified_checks` 与非阻断 `diagnostic_checks`（`features_in_face`/`vertical_order`）；同步在 Go 桥（`api/services/python_bridge.go`）与前端（`api-client.ts`/`workbench-context.tsx`/`LayersPanel.tsx`）透传与展示 `quality_ready`、`manual_required`、`derived_parts`、`geometry_quality`。合成单测通过，真实角色动态接缝与官方 Core 复验仍待执行。以下保留原始记录。

- 文件与函数为 `core/segment_engine/layer_manifest.py:627` 的 `build_manifest`。相关评分实现位于 `core/segment_engine/layer_quality.py`，含 `check_duplicates` 和 `check_overlap`。
- 证据为第 849 行计算 rig_ready，第 903–908 行以 rig_ready、manual_required、补全证据和 dishonest_evidence 计算 quality_ready。该表达式没有引用几何缺陷评分。
- 复现方案为构造必需部件齐备且来源证据完整、同时存在重叠或断缝的图层，分别计算 manifest 和几何评分。
- 预期为视觉交付门禁能反映已确认几何缺陷。当前 quality_ready 主要表达部件与证据条件满足，不能据此认定视觉合格。
- 根因为证据完整性闸门与几何质量评分尚未接通。
- 修复为保留证据字段语义，增加版本化几何评估结果与独立视觉判定，按缺陷级别联动交付状态。
- 验收为来源完整但有断缝、异常重叠、漏底的样本留下明确缺陷和阻断原因，合法接缝重叠保留通过证据。
- 本轮直接 Core 渲染补证为 `实测产物/20261212-audit/new_u/runtime_ParamAngleX_plus30.png`。与中性图比较，+30 时头颈可见横向条带裂缝或重叠，参数确实驱动画面，当前视觉质量未通过。对应模型仍报告 quality_ready=true，进一步支持门禁缺口。几何根因需结合原始层与顶点数据定位。
- 证据等级为 S、T。

## AUD-006 · P2 · Python 后端缺少工作台持久化与恢复契约

2026-12-19 Round 7 更新（C）：已在 `api/handlers/handlers.go:GetAPIInfo` 与 `api_server.py:get_api_info` 同步声明 `backend`（`go`/`python`）与同名 10 项 `capabilities` 矩阵（Python 端已验证全 `false`），让客户端可诚实区分后端能力；31 条 Go 专属 CRUD/编辑路由仍未在 Python 降级服务实现。以下保留原始记录。

- 文件与入口为 `api_server.py` 的 FastAPI 路由，参照 `api/main.go:321` 的 `/generate/tasks/:id`、第 354–364 行作品 generations 路由和第 372–374 行 settings 路由。
- 证据为定向枚举 Python 的全部 `@app` 路由，可见 `/api/generations/latest`，未见与 Go 相同的作品列表增改回收、设置读写和生成任务查询路由。
- 复现方案为用 Python 服务启动工作台，逐一调用作品列表、设置保存、刷新后的任务恢复入口，核对响应和页面状态。
- 预期为工作台支持的后端具有相同业务契约或明确能力声明。当前 Python 端仅覆盖部分生成和导出入口。
- 根因为两套服务入口独立演进，缺少契约一致性测试。
- 修复为明确支持边界，补齐共享存储与恢复接口或让客户端按能力声明显示可用入口。
- 验收为前端正常入口可执行作品增改、设置读写、断线恢复，未支持能力返回明确可处理状态。
- 证据等级为 S，路由缺失来自完整装饰器扫描，UI 行为待动态核验。

## AUD-007 · P2 · 回归入口遗漏 Python 业务与 TS 单测

2026-12-19 Round 7 更新（B）：`run_all_tests.sh` 已接入 Python 非 GPU `pytest`、Web 测试（有 `node_modules` 跑 `npm test`，无则明确降级跑 `security-audit.test.mjs` 并标注未跑 TS/UI 单测）及 Go `go test ./...`，且无套件执行时退出非零；`.github/workflows/ci.yml` 的 `python-checks` 与 `frontend-build` 已接入 `pytest` 与 `npm test`；`web/package.json` 已添加 `test` 脚本；`web/lib/paint-editor.test.mjs` 在缺少硬编码样例 PNG 时自动生成临时 128×128 fixture（本机 Chromium 实测 12/12 通过）。本机缺 `web/node_modules` 与 Go `1.26.0`，TS 全量单测、Go 测试与远端 CI 待运行。以下保留原始记录。

- 文件与入口为 `.github/workflows/ci.yml` 的 python-checks/frontend-build job、`run_all_tests.sh`、`web/package.json` scripts。
- 证据为 CI 第 18–95 行只见 Python 安装、许可与架构检查，第 189–195 行运行类型检查和构建。`run_all_tests.sh:33–49` 只执行 Go，`--skip-go` 后无测试退出成功。package.json 第 7–14 行缺少统一单测入口。
- 复现方案为分别检查 CI 命令和运行本地总测试入口，记录实际收集到的 Python、TS、Go 测试数量。
- 预期为核心业务回归均进入稳定入口。当前常规 CI 缺 Python 业务与 TS 单测步骤，本地总入口仅覆盖 Go。
- 根因为测试命令与测试文件没有集中接入。
- 修复为接入无模型基础回归、可选资源集成测试、TS 编译后单测和非零测试数量校验，保留各套失败码。
- 验收为三类回归均报告数量，注入任一失败可阻断对应任务，跳过项明确列出。
- 证据等级为 S，并有主线程提供的 TS 24 项与安全 4 项通过记录 T。

## AUD-008 · P1 · 训练和导出可信性缺陷

### AUD-008-A · 小数据可能零训练

- 文件与函数为 `training/train.py:83` 的 `main`，第 124 行 `drop_last=True`。
- 复现方案为使用两个有效配对样本和默认 batch=4 运行一轮，记录 optimizer.step 次数。
- 预期为至少完成一个训练批次或启动时明确拒绝。当前切分后训练样本少于 batch 时 loader 为空，仍执行调度、验证和总结。
- 根因为尾批丢弃且缺少有效 batch 校验。
- 修复为支持尾批并校验训练步数，保证最小批次与网络兼容，零步训练不得报告完成。
- 验收为最小数据配置产生实际梯度更新，非法配置明确失败。
- 修复状态为已实现，DataLoader 保留尾批。两样本切分后训练集 1 样本、batch=4 的回归实际运行 1 次 optimizer.step，并验证网络参数发生变化。验证张量用于训练机制测试，未用于模型质量结论。
- 证据等级为 S、T。

### AUD-008-B · 越界标签静默污染

- 文件与函数为 `training/dataset.py:73` 的 `LayeringDataset.__getitem__`，第 85 行 `np.clip`。
- 复现方案为写入含大于类别上限的像素值的 mask，读取样本并比对标签。
- 预期为拒绝非法标签，或按明确 ignore 契约处理。当前越界值被压成最后一类后进入训练。
- 根因为把连续数值裁剪用于离散类别验证。
- 修复为验证标签集合并报告文件与非法值，显式支持约定的 ignore 值。
- 验收为合法标签保持原值，非法标签不会变成有效监督，左右增强仍正确。
- 修复状态为已实现。缩放前检查原始 PNG L 标签，拒绝大于等于 NUM_CLASSES 的值并报告路径及非法值，移除 clip。当前数据契约没有 ignore 标签，255 按非法类别拒绝。主线程复跑 TEMP/audit008_regression.py，合法类别、翻转、9 与 255 非法值及缩放前检查通过。
- 证据等级为 S、T。

### AUD-008-C · ONNX 回读失败仍退出成功

- 文件与函数为 `training/export.py:31` 的 `main`，第 97–109 行。
- 复现方案为在成功写出模型后令 onnxruntime 回读或推理失败，记录退出码与成功输出。
- 预期为导出验证失败返回非零并说明产物未验收。当前捕获异常后只打印 WARN，继续输出 OK 并返回 0。
- 根因为回读验证被视为可忽略提示。
- 修复为区分导出与验证状态，回读失败传播非零，验证输出 shape、类型、类别范围和推理一致性。
- 验收为损坏模型、缺少回读依赖、错误输出契约均无法报告已验收导出，正常产物可被 custom_model 加载。
- 修复状态为已实现。ORT import/session/run 异常向 CLI 传播，失败退出 1。model.json 写入延后到 ORT 试推理成功之后，注入失败保留原 sentinel 清单。主线程最终运行 TEMP/audit008_regression.py 四组通过，真实 ONNX 写出与 ORT 推理通过，业务 load_manifest + runner.run 对固定随机32×32图逐类bool mask与PyTorch ArgmaxExport完全一致。git diff --check 退出 0。完整训练数据质量、mIoU及真实角色图质量待测。
- 证据等级为 S、T。

## AUD-009 · P2 · 启动安装最低版本与实际依赖不一致

2026-12-19 Round 7 已修复（A）：`start.py` 与 `install.py` 最低版本常量及文档注释已统一为 `PYTHON_MIN=(3,11)`、`NODE_MIN=(20,9)`、`GO_MIN=(1,26)`，对齐 `requirements.txt`、`web/package-lock.json`（`next@16.4.6`）与 `api/go.mod`（`go 1.26.0`），并新增 `core/segment_engine/test_segment_custom.py::test_runtime_min_versions_match_manifests` 通过。以下保留原始记录。

- 文件与入口为 `start.py:35–37`、`install.py:30–32` 的最低版本常量及版本检查，`api/go.mod:3`，`web/node_modules/next/package.json:137–138`。
- 证据为 start 接受 Python 3.9、Node 18、Go 1.21，install 接受 Python 3.11、Node 18、Go 1.21。Go 模块要求 1.26.0，本地 Next 包要求 Node >=20.9.0。
- 复现方案为给版本检查传入边界版本，并在隔离安装环境对比实际依赖约束。
- 预期为安装和启动提前一致检查有效下限。当前可接受后续构建或依赖安装无法满足的版本。
- 根因为工具链常量未随依赖清单同步。
- 修复为建立可维护的版本来源并对检查器增加边界回归。
- 验收为最低有效版本可运行，低一个边界版本启动即给出准确要求，start/install 保持一致。
- 证据等级为 S，本地依赖包元数据仅证明当前已安装 Next 的要求。

## AUD-010 · P2 · Tauri 仅凭 TCP 端口判定后端就绪

2026-12-19 Round 7 复核（B）：旧记录已过期。`desktop/src/runtime.rs`（第 64–81、184–227 行）已实现带 Bearer 令牌的 HTTP `GET /__desktop/health` 探针并校验服务标识/版本/PID（`pygmalion-studio|v{CARGO_PKG_VERSION}-go|1|{pid}`）；仍待干净 Windows 宿主端到端验证。以下保留原始记录。

- 文件与函数为 `desktop/src/lib.rs:81` 的 `is_backend_online` 和第 163 行 `wait_for_backend`。
- 证据为第 82 行和第 169–170 行只检查 `TcpStream::connect`。
- 复现方案为先用无关 TCP 服务占用后端端口，再启动桌面端并检查 backend-ready 事件和页面请求。
- 预期为应用确认服务身份、协议和可用状态后放行。当前端口可连接即可判为在线或就绪。
- 根因为传输层连通性被用作应用层身份和健康检查。
- 修复为请求受限时 HTTP 健康探针，校验服务标识与协议版本，展示占用或不兼容原因。
- 验收为无关服务、旧协议、未完成初始化的服务均不能触发就绪，正常服务可按时进入工作台。
- 证据等级为 S。

## AUD-011 · P2 · 部分生成结果将全部步骤标记完成

2026-12-13 已用 settleGenerationSteps 替换无条件完成。主图、分层、PSD、模型各按返回字段确认，缺失产物不标完成，QA/优化保留已确认事件。部分结果及占位图分别显示原因。TS 回归和构建通过，实际浏览器交互待验证，完整链路 B。这里验证的是阶段展示，未把路径存在等同宿主验收。以下为原始缺陷记录。

- 文件与函数为 `web/lib/workbench-context.tsx:254` 的 `finishSteps`、第 452 行 `completeGeneration`。
- 证据为第 474 行无条件执行 `finishSteps(prev.steps, 'done')`，第 256 行将每步设为 done/100。
- 复现方案为返回仅有主图、缺少分层和模型的合法部分结果，检查工作台步骤列表。
- 预期为按产物和后端阶段区分完成、跳过、待执行与失败。当前完成回调统一标记全部步骤完成。
- 根因为请求结束状态与各业务阶段完成状态共用一个布尔式收尾。
- 修复为按结果产物、阶段事件与执行计划收敛步骤状态，保留未执行阶段。
- 验收为仅生图、生成加分层、完整导出和断线恢复均显示真实执行范围。
- 证据等级为 S。

## AUD-012 · P2 · 播放器纹理全部失败仍结束加载

2026-12-19 Round 7 更新（B）：`web/lib/live2d-player.ts` 已对空 `FileReferences.Textures` 兜底分支显式抛错、在 `loadBindingsModel` 每个 `await` 后校验 `generation`、设置 `WRAP_MODES.CLAMP`、越界 `spec.texture` 告警，并在 `drawBindingsOverlay` 中补齐 rotation 父链连线及新版旋转/裙摆变形器回退表；本机缺 `web/node_modules`，`tsc`/`next build` 与实时 WebGL 播放器验收仍待执行。以下保留原始记录。

- 源码证据为 web/lib/live2d-player.ts 的 loadModel3，第 415–445 行逐层捕获 PreviewLayers 加载异常，循环结束仍 _fitLayers 并 return，第 448–467 行 atlas 分支同样捕获全部异常后返回。
- 当前行为由静态核验确认，零成功纹理时没有可用层数量的失败判断，运行复现待执行。
- 复现为提供合法 model3.json，PreviewLayers 中所有 Texture 指向 404，Bindings 留空，观察初始化结果与空画布。
- 修复方向为记录实际可渲染层数，零层时传播明确失败，部分缺层展示降级信息并保留失败资源。
- 验收为全 404 返回加载失败，部分失败准确提示缺层，完整资源正常渲染。
- 证据等级为 S。

## AUD-013 · P1 · PSD merged alpha 回读差异（已修复，宿主待验收）

- 变更位于 `core/psd/creator.py:182`，`psd._merged_alpha = True`，启用 merged alpha 并触发正确 recomposite。
- 两份 1024×1536、41层产物同属一个角色输入。逐层层序及 RGBA/alpha 精确。最新 `psd_audit_metrics.json` 中 saved merged preview 对 manifest RGBA MAE 为 0.003410657/0.008328756，alpha MAE 为 0.00014114。
- force recomposite 的 RGB 差异应结合 alpha 与背景比较。逐层 RGBA 精确与合成图透明度各自单独验收，不以 RGB 单通道结果宣告透明合成通过。
- 两层半透明小样 RGBA MAE=0。Photoshop/Cubism 宿主回读尚待验证。
- psd-tools 1.21.0 的 `_merged_alpha` 为私有 API，存在版本兼容风险。
- 人工回滚仅反向 `core/psd/creator.py` 中新增的这一行，并复跑 PSD roundtrip；反向后会恢复原 merged alpha 行为，本轮未执行回滚。
- 状态为已实现，库回读验证通过，宿主待测。证据等级 S、T。

## AUD-014 · P1 · 自定义分层模型接入层三个契约缺陷（已修复，真实权重待验收）

- 缺陷 1 位于 `core/custom_model/runner.py` 的 `preprocess`：清单 input C=1 时 `[H,W,1]` 与长度 3 的 mean/std 归一化广播成 `[H,W,3]`，产出 `[1,3,H,W]` 张量，违反清单声明的 NCHW 契约；合成输入修复前实测 shape=(1,3,8,8)。
- 缺陷 2 位于 `core/custom_model/manifest.py` 的 `validate_manifest` 与 runner 的 masks 分支：kind=masks 的 labels 完全未校验（非数字/负数/空映射静默通过），runner 对越界通道 `continue` 静默丢部件；修复为清单层校验非负整数通道索引与非空值，运行期越界（清单无法预知模型通道数）抛 ValueError。
- 缺陷 3 位于 `core/segment_engine/semantic.py` 的 `_segment_custom`：空检查在未知部件过滤之前，全部部件名不在 STANDARD_PARTS 时返回 `{}` 且不报错，workflow 静默降级 K-means；修复为过滤后为空抛 ModelUnavailable。缺权重/推理失败的回退策略本轮未改动。
- 未触碰 `api/` Go 桥与既有未提交改动归属。
- 验收为 `python -m pytest core/custom_model/test_custom_model_contract.py core/segment_engine/test_segment_custom.py -v` 14 项通过（含 C=3、BGR、多通道 masks、label_map 混合过滤回归），`python -m pytest core -q` 全量 16 通过，退出码 0。真实 ONNX 权重与宿主端到端仍待验证。
- 状态为已实现待完整验证（B）。证据等级 S、T。
