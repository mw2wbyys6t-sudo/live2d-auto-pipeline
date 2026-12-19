# 审计执行日志

## 2026-12-19 · Round 8 全栈运行实测、交互连通与缺陷修复（分支 `dev/20261219`）

- 触发需求：对软件进行真实构建、端到端工作流与浏览器交互测试，排查并修复发现的问题。
- 新增修复：
  1. **`web/package-lock.json`**：将 5 条 `https://registry.npmmirror.com/` 替换为 `https://registry.npmjs.org/`，解除 `npm ci` `EALLOWREMOTE` 阻断。
  2. **`web/components/workbench/MenuBar.tsx`**：将顶栏 `overflow-x-auto` 改为 `overflow-visible`（根除全部下拉菜单被 CSS 裁剪为 30px 高的缺陷），并将下拉菜单背景改为不透明 `bg-white`。
  3. **`web/components/workbench/Toolbar.tsx` / `DockRight.tsx` / `BottomBar.tsx` / `ArtworkEditor.tsx` / `GenerateStage.tsx` / `LayersStage.tsx` / `layer-edit-editor.tsx` / `animation-editor.tsx`**：
     - 将原本置灰/过期的工具栏与右栏按钮接到真实编辑器（`pygmalion:open-artwork-editor`、`pygmalion:open-layer-editor`、`pygmalion:open-rig-editor`、`pygmalion:focus-animation-editor`），动作播放改为确定性优先选择非 `idle` 动作组。
     - `BottomBar` 建模区支持展开/收起高度（`168px` ↔ `420px`）；`ArtworkEditor` 支持 `initialTool` 且保持 key 稳定避免切工具丢笔触；`ArtworkEditor`/`layer-edit-editor` 保存逻辑安全解析非 JSON 错误体并显示 disabled 原因；`animation-editor` 修复曲线缺失空指针与浅色主题下拉对比度。
  4. **`web/lib/live2d-player.ts` / `web/components/workbench/panels/ManualParams.tsx`**：`setParameters(..., holdSeconds <= 0)` 立即删除 `externalHold`；复位时传 `0`。
  5. **`core/segment_engine/layer_manifest.py`**：修复四肢链全部段均在场时仍误报「只拆出部分段」的告警缺陷（仅在 `len(present) < len(chain)` 时告警）。
  6. **`core/segment_engine/composer.py`**：在 `synthesize_limb_joint_caps` 之后如实记录 `joint["post_cap_overlap_px"]`（不篡改严格切缝 `status`）。
  7. **`core/segment_engine/test_segment_custom.py`**：新增 `test_manifest_complete_limb_chain_no_partial_warning`。
- 实测结果与退出码：
  - `bash run_all_tests.sh`（Linux x86_64，`.venv-verify/` Python 3.12.16，Node v22.23.5，Go `GOTOOLCHAIN=auto`）→ 退出码 **`0`**：
    - Python：**`79 passed, 4 subtests passed`** (4.61s)
    - Web 安全门：**`4/4 passed`**
    - Go：`live2d-api`、`live2d-api/config`、`live2d-api/handlers`、`live2d-api/services` **全部 `ok`**
  - `go build`（`api/`）→ 退出码 **`0`**。
  - `npx tsc --noEmit --incremental false && npm run build`（Next.js `16.4.6` Turbopack，20 静态页面）→ 退出码 **`0`**。
  - `core.workflow --input docs/assets/demo_input.png --live2d-export --json` → 退出码 **`0`**（复跑 `wf_e2e_v2`：`PARTIAL WARNINGS: []`，`arm_L`/`arm_R` `post_cap_overlap_px = 734 / 303`，`bindings_path` 存在，`9` 组动作，PSD `42` 层 `success=True`，`completion_info_count = 4`）。
  - Live Go API（`:8080`）+ FastAPI（`TestClient`）冒烟：`/api/health`、`/api/info`（`backend`/`capabilities`）、`/api/projects`、`POST /api/segment`（`kmeans` 200，`semantic` 缺自研模型硬阻断 422）、路径穿越拦截 400、`GET/POST /api/rig-editor` 与 `POST /api/rig-editor/recompile`（`274,624` B `.moc3`、`43` 网格、`27` 变形器、`46` 参数）均通过。
  - Playwright Chromium（`:3000` + `:8080`）：10 条页面路由全部 HTTP `200`；`menubar_file_dropdown_unclipped`、`export_dialog_open`、`animation_focus_and_track`、`layers_mode_controls`、`debug_real_inspect`、`live_model_loaded`、`overlay_and_motion_wave`、`toolbar_expands_rig_panel`、`rig_editor_loads_real_model`、`rig_editor_recompiles_moc3` 全部通过，**`CONSOLE ERRORS: 0`、`PAGE ERRORS: 0`、`FAILED REQUESTS: 0`**。
- 分级与未验证边界：`AUD-004`（`_inpaint_pix2gestalt` 权重推理未接入）、`AUD-006`（Python 降级后端缺 31 条 Go 专属 CRUD 路由）、以及 Windows `live2d-py` 官方 Cubism Core 5.0.0 运行时（`runtime_ready=False`）仍保持 **B/C/D**。

## 2026-12-19 · Round 7 集成进软件与核心/前后端已知重大缺陷修复（分支 `dev/20261219`）

- 触发需求：将 Round 1–6 实现的分层/绑定/动作/物理/重编译链路完整接入软件端，并排查修复 Go API、Python 核心、Web 播放器/编辑器、测试入口与 CI 中的已知重大问题。
- 核心改动（共 27 文件 + 审计文档，未提交）：
  1. **Go API / 桥接（P0 编译缺陷修复）**：
     - `api/handlers/handlers.go`：修复 `RegisterRigRoutes` 引用不存在字段 `h.cfg.Python.Executable` → `h.cfg.Python.PythonPath`（P0 无法编译）；在 `GetAPIInfo` 增加 `backend: "go"` 与 10 项 `capabilities` 矩阵。
     - `api/services/rig_editor.go`：补齐 `PYTHONIOENCODING=utf-8`、`PYTHONPATH`、`configurePythonProcess`/`killPythonProcess`（返回 `os.ErrProcessDone`），并将失败stderr收敛为单行 200 字符摘要。
     - `api/services/python_bridge.go`：`bridgeSegmentScript` 透传 `psd_error`/`quality_ready`/`manual_required`/`derived_parts`/`geometry_quality`；`CreatePSDPlan` 与 `ExportEditedPSD` 失败时调用 `removeEmptyDir`（移除未用 `files`）；`bridgeImportPSDScript` 计数并返回 `skipped_count`/`skipped_layers`；`runInlinePythonTimeout` 补齐 `LIVE2D_PROJECT_ROOT`/`LIVE2D_SETTINGS_FILE`/`HF_HOME`/`HUGGINGFACE_HUB_CACHE`/`TRANSFORMERS_CACHE`/`LIVE2D_MODELS_DIR`。
     - `api_server.py`：`get_api_info` 同步声明 `backend: "python"` 与同名 10 项 `capabilities`（均为 `False`，AUD-006）。
  2. **Python 核心 / 质量门 / 打包 / 启动最低版本**：
     - `core/segment_engine/layer_manifest.py`：`LayerEntry` 新增并透传 `completion_info`（AUD-004）。
     - `core/segment_engine/layer_quality.py`：`assess_geometry` 新增非 amodal 包含重叠与局部重叠检测、豁免 `synthesized_overlay_sources`、校核肘部 `_overlap_bbox_error`、空 `paths` 仍检查 `joint_overlap_evidence`，输出 `unverified_checks` 与非阻断 `diagnostic_checks`（AUD-005）。
     - `core/workflow.py`：单次运行复用 `timestamp`、透传 `bindings_path`/`motion_files` 至 `steps.rigging`、汇总 `amodal_completed_count`/`completion_info_count`。
     - `start.py` / `install.py`：统一 `PYTHON_MIN=(3,11)`、`NODE_MIN=(20,9)`、`GO_MIN=(1,26)`（AUD-009）。
     - `scripts/build_desktop_bundle.py`：`SMOKE_REQUIRED` 补入 `live2d_builder.exporter.bindings_recompile` 与 `py_moc3`。
  3. **Web 播放器 / 手工建模编辑器 / 工作台 UI**：
     - `web/lib/live2d-bindings.ts`：`blendScalar` 增加 `baseValue` 缺省回退、`sampleWarpGrid` 非法尺寸守卫并导出 `sampleWarpGridOutside`、`applyDeformerChain` 增加 `seen` 环检测。
     - `web/lib/live2d-physics.ts`：`PhysicsEngine.reset()` 清理 `previousInputs` 与 `currentInputs`。
     - `web/lib/live2d-player.ts`：引入 `WRAP_MODES.CLAMP`、更新 `DEFORMER_PARENT_FALLBACK` 至 `BodyRotationZ`/`HeadRotationZ`/`ArmRotation_*`/`ForearmRotation_*`/`LegRotation_*`/`LegLowerRotation_*`/`SkirtHemSway`、`loadBindingsModel` 全 `await` 后检查 `generation`、空 `Textures` 兜底显式抛错、越界 `spec.texture` 告警、`drawBindingsOverlay` 补齐 `rotation` 父链边、`clearParameterHolds` 重置物理、`startIdleMotion` 不再回退循环非 `idle` 动作、`loadRuntimeAssets` 支持绝对 URL 与按索引有序写入、`updateMotion` 切动作时缺失旧参数向默认值淡出、`physicsListeners` 与 `updateArtMeshes` 钳制参数与 `alpha` 至合法区间（AUD-012）。
     - `web/components/rig-editor-preview.tsx`：拆分清单/图集加载 effect 与 `params` 渲染 effect（根除每 500ms 轮询重拉图集的性能缺陷），三角裁剪外扩 `0.45px` 缓解白缝。
     - `web/components/rig-editor-panel.tsx`：切换模型源重置编辑状态、SVG 拖拽改用 `pointerdown`→`pointerup` 单步撤销快照、补齐 rotation 缺失键形守卫、新增 warp 关键形状选择器避免覆盖全部 `d.grids`。
     - `web/components/workbench/panels/ParamsPanel.tsx`（剥离 `?v=...` 匹配下拉）、`DebugPanel.tsx`（复位改用有限 hold `0` 避免 `Infinity` 永久锁死）、`ParameterSlider.tsx`（`range===0` 防 `step=0`）、`DockLeft.tsx`（更新过时建模说明）、`api-client.ts`/`workbench-context.tsx`/`LayersPanel.tsx`（接入并展示 `quality_ready`/`manual_required`/`derived_parts`/`geometry_quality`）。
  4. **统一测试入口与 CI（AUD-007）**：
     - `run_all_tests.sh` 接入 Python `pytest`、Web 测试与 Go 测试并杜绝 `--skip-go` 零测试假成功；`.github/workflows/ci.yml` 增加非 GPU `pytest` 与 `npm test`；`web/package.json` 增加 `test` 脚本；`web/lib/paint-editor.test.mjs` 缺少硬编码 PNG 时回退生成临时 128×128 fixture。
- 实测结果与退出码（Linux x86_64，`.venv-verify/` Python 3.12.16，Node v22.23.5，Go 1.24.3，Chromium 1255）：
  - `pytest`（含 `core/segment_engine/test_segment_custom.py` 新增 5 项回归）→ 退出码 `0`（**`78 passed, 4 subtests passed`** in 4.05s）。
  - `.venv-verify/bin/python -B tools/score_layering.py --selftest` → 退出码 `0`（**9/9 通过**）。
  - `.venv-verify/bin/python -B -m py_compile api_server.py core/workflow.py core/segment_engine/layer_manifest.py core/segment_engine/layer_quality.py start.py install.py scripts/build_desktop_bundle.py` → 退出码 `0`。
  - `gofmt -l api/handlers/handlers.go api/services/rig_editor.go api/services/python_bridge.go` → 退出码 `0`（无差异；`rig_editor.go` 末尾 `os.ErrProcessDone` 微调后复验）。
  - `bash -n run_all_tests.sh && bash run_all_tests.sh --skip-go` → 退出码 `0`（Python **`78 passed, 4 subtests passed`**，Web 安全门 **`4/4 passed`**，明确提示缺 `web/node_modules` 未跑 TS/UI 单测）。
  - Node `stripTypeScriptTypes` 语法校验 `live2d-bindings.ts` / `live2d-physics.ts` / `live2d-player.ts` → 全部 OK；独立运行时断言检查（`blendScalar` 稀疏回退、`sampleWarpGrid` 非法尺寸、`sampleWarpGridOutside` 导出、`applyDeformerChain` 环检测、`PhysicsEngine.reset` 清空 `previousInputs`/`currentInputs`）→ **`5/5 passed`**，退出码 `0`。
  - `CHROME_PATH=/opt/ms-playwright/chromium-1255/chrome-linux64/chrome node web/lib/paint-editor.test.mjs` → 退出码 `0`（**`{"pass":true,"input":[128,128],"output":[64,64],"checks":12}`**）。
  - Python `api_server.get_api_info()` → 退出码 `0`（`backend="python"`，10 项 `capabilities` 与 Go 键集一致且均为 `False`）。
  - `git diff --check` → 退出码 `0`（修正 `test_segment_custom.py` 末尾空行后复验）。
- 分级与未验证边界（诚实标注）：
  - **A**：`AUD-009`（版本常量一致且单测通过）、Python 核心契约/质量门/selftest、`paint-editor` Chromium 回读、`live2d-bindings`/`live2d-physics` 5 项 Node 运行时断言。
  - **B**：Go API（含 P0 `handlers.go` 编译修复，本机 Go `1.24.3` < `api/go.mod` `1.26.0`，未运行 `go build`/`go test`）、Web `tsc`/`next build` 与 Pixi/Workbench 实时全栈交互（本机缺 `web/node_modules`）、`AUD-005`/`AUD-007`/`AUD-010`/`AUD-012` 宿主端验收。
  - **C/D**：`AUD-006`（Python 降级后端仅声明能力矩阵，缺 31 条 Go 专属 CRUD 路由）、`AUD-004`（`_inpaint_pix2gestalt` 权重推理未接入）、Windows `live2d-py` 官方 Cubism Core 5.0.0 运行时（`runtime_ready=False`）。

## 2026-12-19 · Round 6 消除前臂中段多余假关节（分支 `dev/20261219`）

- 触发问题：用户指出手臂多出一个本不应该可活动的关节。经标尺与放大图（`diag_arm_ruler.png`、`diag_arm_bend_v8.png`）定位：短袖遮住上臂肩头后，`split_limb_segments` 按裸露高度 `50%` 硬切导致切缝与 `ForearmRotation_*` 落到 **`y = 560`**（前臂中段），而真实肘部位于 `y ≈ 495–505`；同时斜向小臂包围盒均值把 `ForearmRotation_R` 横向拉偏至 `x=277`。
- 核心改动：`core/segment_engine/part_split.py`（`split_limb_segments` 结合 `clothes_top` 肩线 `ct_top + 0.22 * ct_h` 按 `0.46` 比例定位真实肘部并保底回退）、`live2d_builder/pipeline.py`（`_band_center_x` 按接缝带 alpha 像素中位数定肘/膝枢轴 `x`）、`live2d_builder/test_layering_rigging_fixes.py`（新增 `test_elbow_split_uses_clothes_top_shoulder_and_seam_band_pivot_x`）、以及预览页 `live2d_demo_preview.html`（同步修正滑块标签 `ForearmRotation_L/R`）。
- 实测结果（`clean_demo_v9`）：
  - 枢轴位置：`ForearmRotation_R` `[277.0, 560.0] → [299.0, 495.0]`、`ForearmRotation_L` `[554.0, 560.0] → [531.0, 494.0]`；`arm_upper <-> arm_lower` 重叠 `838 / 812 px`，`clothes_top <-> arm_upper` 重叠 `977 / 978 px`。
  - 产物：`.moc3` **`184,448 B`**（重编译 `184,448 B`），PSD **`8,172,130 B`**（`41` 层 / `top_alpha_zero=True`）。
  - 浏览器（Playwright Chromium）：`diag_arm_bend_v9.png`、`diag_arm_joints_v9.png`，**`CONSOLE/PAGE ERRORS: []`**；红点精确落在袖口与肘红晕处，前臂保持刚直无多余弯折。
  - 自动化回归：`.venv-verify/bin/python -B -m pytest -q live2d_builder/ core/psd/test_edited_psd.py core/custom_model/test_custom_model_contract.py core/segment_engine/test_segment_custom.py core/segment_engine/test_api_segment_gate.py scripts/test_build_desktop_bundle_prune.py scripts/test_check_desktop_web.py && .venv-verify/bin/python -B tools/score_layering.py --selftest && git diff --check` → 退出码 **`0`**（**`73 passed, 4 subtests passed`**，selftest **9/9**）。
- 演示 GIF 归档：`docs/assets/live2d_demo_v9_full.gif`（`360×494`、`362` 帧、`80 ms/帧`、`~29.0 s`、无限循环、`6,109,813 B`，SHA-256 `6334ca7c55f1501d9b728298a63f599b5bf09d4676ccedbda151b73f9e1c8534`），录制自 `clean_demo_v9` 实时预览（9 组动作含平滑过渡与二阶弹簧阻尼物理）。
- 边界说明：短袖仍随 `clothes_top` 刚性移动；无 Go `1.26.0` 与 Windows `live2d-py` 官方 Cubism Core 5.0.0（`runtime_ready=False`）。

## 2026-12-19 · Round 5 整体自然度调优（分支 `dev/20261219`）

- 触发问题：用户反馈整体表现仍不够自然。通过渲染 `diag_filmstrip_v7.png`（7 组动作 × 5 帧）与 `diag_faces_v7.png`（8 种面部表情）复现出 4 处根因：`idle` 未配置 `ParamArm*`/`ParamLeg*` 导致回退 `0.20` 狂甩手臂与踢腿、`walk`/`cheer`/`dance` 交叉劈叉与 O 型屈膝及折线生硬、`mouth_cavity` 上沿与闭合嘴线双线重叠压齿、预览页缺少角速度驱动物理滞后。
- 核心改动：`live2d_builder/motion/motion3.py`（补齐待机小幅度配置、`smoothstep` 缓入缓出、重标定全部 8 组关键帧动作）、`core/segment_engine/composer.py`（`mouth_cavity` 贴合微笑上唇并去重复上缘描线）、`live2d_builder/exporter/moc3_pipeline.py`（`MOUTH_OPEN_STRETCH=0.08`、`MOUTH_FORM_BOW=1.15`）、`live2d_builder/test_layering_rigging_fixes.py`（新增 `test_natural_motion_idle_easing_and_grounded_proportions`）、以及演示页 `live2d_demo_preview.html`（二阶弹簧阻尼次级物理 + `setPose` 默认重置）。
- 实测结果（`clean_demo_v8`）：
  - `idle` 实测区间：`ParamArmLA/RA [-2.11°, +3.52°]`、`ParamArmLB/RB [-1.77°, +2.03°]`、`ParamLegLA/RA [-0.72°, +0.72°]`、`ParamLegLB/RB [-0.96°, +0.95°]`、`ParamMouthOpenY [0.0, 0.0]`、`ParamBodyAngleZ [-0.80°, +0.78°]`。
  - `walk` 实测区间：`ParamLegLA [-6.28°, +6.28°]`、`ParamLegRA [-5.39°, +5.39°]`、`ParamLegLB/RB [-7.66°, +7.66°]`、`ParamBodyAngleZ [-2.19°, +2.19°]`。
  - 产物：`9` 组 / `130` 曲线，`.moc3` **`184,384 B`**（重编译 `184,384 B`），PSD **`8,170,446 B`**（`41` 层 / `top_alpha_zero=True`）。
  - 浏览器（Playwright Chromium）：`diag_filmstrip_v8.png`、`diag_faces_v8.png`，**`CONSOLE/PAGE ERRORS: []`**；`idle`/`walk`/`wave`/`cheer`/`flex_90`/`dance`/`talk` 自然柔和、站姿稳固。
  - 自动化回归：`.venv-verify/bin/python -B -m pytest -q live2d_builder/ core/psd/test_edited_psd.py core/custom_model/test_custom_model_contract.py core/segment_engine/test_segment_custom.py core/segment_engine/test_api_segment_gate.py scripts/test_build_desktop_bundle_prune.py scripts/test_check_desktop_web.py && .venv-verify/bin/python -B tools/score_layering.py --selftest && git diff --check` → 退出码 **`0`**（**`72 passed, 4 subtests passed`**，selftest **9/9**）。
- 边界说明：极限 `AngleX=-25°` 下左肩领口/后发交界有轻微蓝色阶梯；无 Go `1.26.0` 与 Windows `live2d-py` 官方 Cubism Core 5.0.0（`runtime_ready=False`）。

## 2026-12-19 · Round 4 四肢关节断裂/分离根治与刚体前臂旋转（分支 `dev/20261219`）

- 触发问题：用户反馈运动过程中腿部与手臂关节损坏甚至直接分离。经 `diag_joints_v5.png` 量化复现并确认 5 处根因：`ParamBodyAngleZ` 预先烘进四肢网格顶点导致枢轴与顶点错位 ~100px、切缝 `0px` 硬切无重叠垫片、`ArmRotation_*` 误挂根级配合 `lift_lean`、`STANDARD_LAYER_ORDER` 上臂/大腿遮挡关系颠倒、`ElbowBend` 3 键形线性插值在 `±90°` 弦长坍缩压扁手腕（外加 `hand_R` 描边污染及 `clothes_top` `1056px` 悬浮纯白背景孤岛）。
- 核心改动：`live2d_builder/bones/deformers.py`、`live2d_builder/exporter/moc3_pipeline.py`（新增根级 `BodyRotationZ`、`TRUNK_MAX_CHAIN_DEPTH=6`、`ShoulderLift_*` 改纯 `lift`、晋升 `ForearmRotation_L/R` 并设 `≥6px` 重叠门禁）、`core/segment_engine/composer.py`（重排 `STANDARD_LAYER_ORDER`、新增 `synthesize_limb_joint_caps` 含 `skirt_hem_L/R` 与 `waistband` 覆盖及亮肤色采样）、`core/segment_engine/semantic.py`（细线顺序改 `(legs, arms, hands)`、剔除 `clothes_top` 小型纯白背景孤岛）、`live2d_builder/pipeline.py`（重叠圆球下肘/膝枢轴锚定球心）、`live2d_builder/test_layering_rigging_fixes.py`（更新 `draw_order` 断言并新增 4 项 Round 4 回归）。
- 实测产物与验收（`clean_demo_v7`）：
  - 分层重叠与连续性：`clothes_top<->arm_upper_L/R = 689/701 px`、`arm_upper<->arm_lower = 723/702 px`、`arm_lower<->cuff = 586/587 px`、`skirt_inner<->thigh_L/R = 2000/2430 px`、`thigh<->calf = 1576/1515 px`、`calf<->sock = 823/821 px`；`clothes_top`/`thigh_L/R`/`calf_L/R`/`arm_upper_L/R` 全部 **`empty_rows=0`**；`clothes_top` 悬浮 `1056px` 白孤岛已清除；与 `v5` 静止合成前景 RGB 一致率 `99.37%`（差异仅来源于剔除的白孤岛）。
  - 模型与重编译：`.moc3` **`184,384 B`**（`v5` `307,840 B`），`42` 网格 / `26` 变形器 / `9` 组动作 / `108` 曲线，全部四肢网格 `axes=None`；`bindings_recompile` 输出 `184,384 B`（`success=True`）；PSD **`8,170,370 B`**，`41` 层，`top_alpha_zero=True`。
  - 浏览器验收（Playwright Chromium）：`live2d_demo_preview.html`（`775,236 B`）渲染 `diag_joints_v7.png`、`demo_v7_contact_sheet.png`、`diag_zoom_v7.png`，**`CONSOLE/PAGE ERRORS: []`**；`Dance`/`Cheer`/`Flex 90`/`Wave`/`Extreme Combined` 全部零断骨、零白楔缺口、零手腕压扁。
  - 自动化回归：`.venv-verify/bin/python -B -m pytest -q live2d_builder/ core/psd/test_edited_psd.py core/custom_model/test_custom_model_contract.py core/segment_engine/test_segment_custom.py core/segment_engine/test_api_segment_gate.py scripts/test_build_desktop_bundle_prune.py scripts/test_check_desktop_web.py && .venv-verify/bin/python -B tools/score_layering.py --selftest && git diff --check` → 退出码 **`0`**（**`71 passed, 4 subtests passed`**，selftest **9/9**）。
- 边界说明：无 GPU / 无 `models/custom` 权重 / 无 Go `1.26.0` / 无 Windows `live2d-py` 官方 Cubism Core 5.0.0（`runtime_ready=False`），宿主验收待 Windows 复测。

## 2026-12-19 · 分层与绑定核心缺陷修复（分支 `dev/20261219`）

- 环境：Linux x86_64、Python 3.12.16（隔离虚拟环境 `.venv-verify`：`numpy 2.5.5`、`opencv-python-headless 5.1.0`、`scipy`、`scikit-learn`、`psd-tools 1.28.0`、`pytest 9.2.0`、`fastapi`、`httpx`）、预装 Go `1.24.3`（因 `api/go.mod` 要求 `1.26.0`，本机仅完成 `gofmt` 检查，未执行 Go 编译/单测；Windows `live2d-py` 官方 Cubism Core 不可用）。
- **头颈接缝 `NeckBand` 根因修复（`live2d_builder/exporter/moc3_pipeline.py`）**：
  - 根因复现：`docs/assets/demo_input.png` 经 `SemanticSegmenter(model_type="isnet")` 分层（35 层）并建骨后，`face` 模型 y 为 `[-351.0, -258.0]`，`neck` 为 `[-269.0, -224.0]`，而 `hair_back` 为 `[-311.0, +27.0]`。旧 `head_assembly_bottom()` 将长发骨骼纳入计算，导致 `boundary_y >= band_bottom_y`、`NeckBand` 全域权重归零（27 张键形网格最大位移 **`0.00 px`**，而 `HeadRig` 为 **`61.60 px`**）。
  - 修复：`head_assembly_bottom()` 默认排除头发骨骼（`exclude_hair=True`，无核心头骨时回退完整集合）；`neck_band_weight()` 纵向改为两端一阶导为 0 的升余弦衰减；`build_deformers()` 中若 `boundary_y >= band_bottom_y` 则钳制回 `neck` 上缘。
  - 实测前后对比（同批 35 层重跑）：`NeckBand` 最大位移 **`0.00 px → 77.69 px`**。
- **裙摆未绑定修复与 `dance` 动作补齐**：
  - `live2d_builder/bones/deformers.py`：`SkirtHemSway` 补充 `skirt_hem_L`、`skirt_hem_R` 与 `target_keywords=SKIRT_HEM_KEYWORDS`，消除了 `['skirt_hem_L']` 未挂变形器告警（编译变形器 `22 → 23`，挂接网格 `35 → 36`）。
  - `live2d_builder/motion/motion3.py`：新增无缝循环 `dance` 动作；同样例导出动作由 `6` 组增至 `7` 组 / `74` 条曲线（`idle`、`nod`、`look`、`talk`、`wave`、`walk`、`dance`）。
- **AUD-004 遮挡补全诚实标注与边界色差指标（`core/segment_engine/amodal.py`、`composer.py`）**：
  - 大洞 Laplace 调和填充由误导性 `"diffusion"` 改为 `"laplace_harmonic"`（保留 `COMPLETION_CONFIDENCE["diffusion"]` 兼容旧读取）；新增 `last_completion_info`（`method`、`method_prior`、`is_learned`、`filled_pixels`、`visible_pixels`、`boundary_rgb_mae`、`quality_note`），并在 `composer.py` 随层透传 `completion_info`。
- **无损合成校验与自研模型槽位（`core/qa/layer_reconstruction.py`、`core/segment_engine/semantic.py`）**：
  - `verify_reconstruction()` 新增 `fg_mae`、`fg_max_error`、`exact_match`；`SemanticSegmenter._resolve_backend("auto")` 优先探测 `models/custom/` 中已登记的 `segmentation` 自研模型；保留 Go `POST /api/segment` 2026-12-13 硬阻断策略不变。
- **手工绑定编辑重编译 `.moc3`（`live2d_builder/exporter/bindings_recompile.py`、`api/services/rig_editor.go`、`api/handlers/rig_editor.go`、`api/handlers/handlers.go`）**：
  - 新增 `bindings.json`（v1）→ `RigSpec` → `compile_static_rig()` 二进制 `.moc3` 逆向重编译模块与 `POST /api/rig-editor/recompile` 路由（使用 `exec.CommandContext` 传 argv，无字符串拼接；缺 `live2d-py` 时如实输出 `runtime_ready: false` 与具体 `blocker`）。
  - 实测：`fixed_run/model/character.bindings.json` 重编译生成 `character_recompiled.moc3`，大小 **`238,144` 字节**，与原 `character.moc3`（`238,144` 字节）完全一致，头 `MOC3`，含 `36` 网格 / `23` 变形器 / `46` 参数。
- **回归验证（第一轮）**：
  - `.venv-verify/bin/python -B -m pytest -q live2d_builder/test_layering_rigging_fixes.py core/custom_model/test_custom_model_contract.py core/segment_engine/test_segment_custom.py core/segment_engine/test_api_segment_gate.py scripts/test_build_desktop_bundle_prune.py scripts/test_check_desktop_web.py` → 退出码 `0`（**56 passed, 4 subtests passed**）。
  - `.venv-verify/bin/python -B tools/score_layering.py --selftest` → 退出码 `0`（**9/9 通过**）。
  - `gofmt -l api/services/rig_editor.go api/handlers/rig_editor.go api/handlers/handlers.go` → 退出码 `0`（无格式差异）。
- **第二轮彻底修复与浏览器实测验收（同分支 `dev/20261219`）**：
  - **AUD-013 修复（`core/psd/creator.py`）**：`psd-tools 1.28.0` 下 `PSDImage.new()` 默认 `_background_color=0.0`，导致 `_update_preview()` 把预览 alpha 压平为 `255`。在 `psd._merged_alpha = True` 后增加 `psd._background_color = None`，`core/psd/test_edited_psd.py` 恢复通过（`topil()` 与 `composite()` 均精确返回 `[0, 128, 255, 200]`）。
  - **左眼瞳孔白洞修复（`core/segment_engine/composer.py`）**：将 `eye_pupil_L/R`、`eye_pupil_left/right`、`eye_highlight_*`、`eyelash_*` 加入 `FACE_FEATURE_PARTS`，避免低于 `MIN_LAYER_AREA_RATIO`（`0.05%`）被误删导致虹膜挖洞。
  - **眼部/泪痕绑定补齐（`live2d_builder/bones/deformers.py`）**：`LAYER_BONE_MAP` 补齐 `tear_left/right → Eye_L/R`、`eye_pupil_*`/`eye_highlight_* → Eyeball_L/R`；`EyeBlink_L/R` 纳入 `eye_pupil_*`、`eye_highlight_*`、`eyelash_*`。clean 角色实测 **`UNBOUND: []`（41/41 网格全挂接，24 变形器）**。
  - **核心渲染层序缺陷修复（`live2d_builder/exporter/moc3_pipeline.py`）**：发现 `build_rig_spec()` 直接按输入字典顺序（目录加载时为字母序）赋 `draw_order`，导致 `clothes_top` 盖手臂、`hair_back` 盖脸、`neck` 盖领口。现改为在 `enumerate` 前按 `LayerComposer.STANDARD_LAYER_ORDER` 规范排序（`clothes_top_neck` 紧贴 `clothes_top` 前），实测顺序 `hair_back(0) < face(2) < eyelid_left(4) < eyewhite_left(6) < irides_left(8) < eye_pupil_L(10) < hair_front(13) < mouth(17) < neck(18) < clothes_top(20) < collar(22) < arm_upper_L(25) < arm_lower_L(26) < hand_L(29) < clothes_bottom(32)`。
  - **补全描边渗色修复（`core/segment_engine/amodal.py`）**：新增 `_prefer_interior_known()`，在足够内部像素存在时剔除暗色描边（`luma < 95`）作为扩散/Telea 边界条件，避免棕色/深蓝描边渗入衬衫与皮肤。
  - **前端播放器与一键重编译 UI（`web/lib/live2d-player.ts`、`web/lib/rig-editor.ts`、`web/components/rig-editor-panel.tsx`）**：修复 `AUD-012`（`PreviewLayers`/图集加载 0 层时明确抛错，部分失败记录日志）；新增 `rigEditorRecompile()` 与「重编译 `.moc3`」按钮及诚实验收状态展示；补充 `api/services/rig_editor_test.go::TestRigEditorRecompileEndToEnd`。
  - **回归验证（第二轮）**：全量 Python `pytest`（含 `core/psd/test_edited_psd.py` 与新增回归）→ 退出码 `0`（**62 passed, 4 subtests passed**）；`tools/score_layering.py --selftest` → **9/9 通过**；`gofmt` 无差异。
  - **浏览器实测演示（Playwright Chromium）**：生成无文字标注纯净立绘（`clean_live2d_demo_char` `832×1248`），实跑全管线产出 `40` 层、`41` 网格、`24` 变形器、`7` 组动作 / `77` 条曲线、`28` 表情、`7.77 MB` PSD（`success=True`）、`313,408` 字节 `.moc3` 与同尺寸重编译 `.moc3`；前景区域与原图 RGB 逐像素一致率 **`99.74%`（`MAE=0.069`）**，全部非隐藏层合成与 `composite_preview.png` **`MAE=0.00`**。构建自包含交互 HTML `live2d_demo_preview.html`（`936,682` 字节）并在无头 Chromium 核验 `Rest` / `Blink` / `AngleX +30° (NeckBand)` / `Wave` / `Dance` / `Talk` 六姿态与重建对比页，**`CONSOLE/PAGE ERRORS: []`**。
  - **视觉诚实边界**：① `semantic_hsv_fallback` 仍会在腿/臂旁残留极细棕色轮廓丝线（需自研权重或 `sam2_gd` 根治）；② 闭眼合成眼睑色略浅、闭口原画缺少口腔内壁绘制；③ 本机缺少 Go `1.26.0`、`web/node_modules` 与 Windows `live2d-py` 官方 Cubism Core 图形会话，故 Go 单测、`tsc`/Next 构建与官方宿主导入仍保持 **B/C**。

## 2026-12-14 · Icarus 命名与框架选型

- 用户将自研模型定名 Icarus，并指定基于本地环境训练、定位为小参数多模态模型。路线图补充 3.5 节：训练框架拟定 PyTorch、生产推理沿用 ONNX Runtime，多模态界定为视觉多输入模态融合（RGB、透明度、实例与遮挡条件、方向场）。备选 TensorFlow/Keras、JAX、PaddlePaddle 未采用并记录原因。
- 本轮为设计决策登记，未安装依赖、未改训练或推理代码、未实测训练。当前容器缺 torch 且无 GPU，目标本地机器的硬件（GPU 型号、显存、系统）尚待用户确认或实测，批量与精度配置据此再锁定。文档变更经 `git diff --check` 校验通过。

## 2026-12-14 · 自研卷发模型路线设计

- 本轮起始 `git status --short` 无输出。只读核对训练代码、现有模型清单和运行器，历史训练及 ONNX 结果属于历史证据，本轮未训练、导出、下载权重或执行真实模型推理。
- `free -h` 退出 0，显示内存总量 3.8 GiB、可用约 3.0 GiB；GPU 查询没有返回设备信息。结果仅代表当前环境。形成 docs/plans/2026-12-14-自研卷发拆分与遮挡补全模型路线图.md，包含数据、训练、评估和兼容性方案。新模型与训练数据未产出，能力状态 D，完整分层能力仍 C。

## 2026-12-14 · 真实图片验收尝试

- 起始 git status 干净，用户提供参考画与现有 docs/assets/demo_input.png 目视一致，文件级一致未确认。输入为 600×900 RGB，包含背景、文字和引导线；现有 layer_004/008 为部分 RGBA 产物，语义与完整标注真值未经确认。本轮未外传或上传素材。
- `python tools/layering_prototype.py --source docs/assets/demo_input.png --output /tmp/real-semantic-acceptance-20261214` 退出1，FileNotFoundError: No custom segmentation model manifest/weights found。模型发现数量0，真实自研推理未执行。未替换已指定的自研模型策略。
- `PYTHONPATH=/workspace python /tmp/real_layer_acceptance.py` 退出0。脚本以固定ROI与HSV范围对参考图构造人工代理掩码，87014像素；后发几何函数分成38759与48255像素，合并零缺失、零重叠，警告只分开一侧。strand_proxy_overlay.png 显示代理混入背景、领带、裙子，故分割数量与零缺失仅证明代理集合的几何运算，不能证明真实发束语义或复杂卷发能力。
- 同脚本在原图可见发丝局部人为遮挡126像素，716像素作为可见支持，AmodalCompleter 使用 telea，回读可见 RGBA 完全一致，遮挡区RGB MAE=42.29365079365079/255、最大通道误差109。由 texture_comparison.png 可见发丝线条及明暗仍失真。该试验有原图局部真值，但并非天然遮挡的隐藏区域，更不证明复杂纹理通用能力。
- Linux Python 3.14.8/OpenCV 5.0.0，生成6张PNG及 report.json，全部PNG通过Pillow回读。输出在 output/real-layer-acceptance-20261214，复现脚本为 /tmp/real_layer_acceptance.py。未写 PSD/MOC3、未验宿主。当前参考画是长直发而非复杂卷发；无自研权重、真实人工部件真值或可确认许可的完整数据集。整体三项为C，真实模型和复杂卷发验收待具备相应输入与权重。

## 2026-12-14 · 五步分层原型执行

- 起始 git status 干净，未覆盖用户既有修改。本轮保留 API 配置，不下载模型、不提交、不上传。Linux Python 3.14.8、NumPy 2.5.3、OpenCV 5.0.0、Pillow 12.2.0。新增两个独立 CLI 及对应测试，增量修改 runner、composer 及其已有测试，更新本审计记录。
- 像素来源新增测试先因缺 pixel_evidence 失败，脸部测试先因 completed=False 失败，随后通过。运动探针 12 项初始失败，主入口测试先失败后实现。审查发现复用了互斥分区合成导致重叠混色，增加真实重叠断言复现 (105,90,115) 与预期 (30,60,140) 不同，改为 PIL source-over 后通过。未改变原 composite_partition 的旧用途。
- 命令 `uv run --no-project --with fastapi --with httpx --with python-multipart --with pytest --with numpy --with opencv-python-headless --with pillow --with scipy python -m pytest -q core/segment_engine core/custom_model/test_custom_model_contract.py --basetemp=/tmp/five-step-regression` 退出 0，84 passed。`python -m pytest tests/unit -q` 退出 0，23 passed。先前误带不存在 tests/unit/test_deform_stress_gate.py 的命令退出 4、未执行测试，已更正，不能计作通过。
- `python tools/deform_stress_gate.py` 退出 0，现有6类动作共13样本 safe_ranges 通过，限合成网格。`python tools/score_layering.py --selftest` 退出 0。模型 discover(resolve_roots()) 返回0，真实推理无证据，模型契约测试用替代 session，不能证明权重质量。
- 临时输入脚本 /tmp/make_layer_prototype_fixture.py 生成自主绘制 256×320 透明受控角色、bool masks.npz 及 stationary_support.png。/tmp/build_prototype_baseline.py 关闭 AMODAL_PARTS 生成对照。最终执行 `python tools/layering_prototype.py --source output/five-step-prototype/source.png --masks output/five-step-prototype/masks.npz --output output/five-step-prototype/verified --expected-support output/five-step-prototype/stationary_support.png` 退出0。6层、7姿态，网格/参数/逐姿态坐标及溯源见 verified/prototype.json、verified/layers/layer_provenance.json、verified/motion/motion.json。
- 对照执行 `python tools/layer_motion_probe.py --source output/five-step-prototype/source.png --layers output/five-step-prototype/uncompleted/layers --output output/five-step-prototype/uncompleted/motion --expected-support output/five-step-prototype/stationary_support.png` 退出0。-30/-20/-10/0/10/20/30 的漏底352/250/127/0/121/249/351；最终补全相同姿态全部0。两组静态重组MAE/max均0、未认领前景0，仅固定脸衣参考域，不是动态外轮廓真值。未启用underlay或orphan兜底。
- 仓库 docs/assets/layer_008.png 复制为 existing_layer.png，测试目录手工命名 hair_bangs，仅用于验证已有透明PNG的变形，不证明该图层语义。motion探针CLI退出0，600×900动画7帧。最终受控PNG、GIF全部逐帧/图回读，comparison.png为对比交付图。早期 completed 目录的混色版本保留，不计入最终结果。重复写非空 completed 目录曾按保护逻辑退出1，随后新建 verified 重新执行。
- 最终合并验证在上述 uv 临时环境执行 `python -m pytest -q core/segment_engine core/custom_model/test_custom_model_contract.py tests/unit --basetemp=/tmp/five-step-final`，退出0，107 passed in 3.19s。`git diff --check` 退出0。
- 局部状态A限PNG来源、受控邻域补全及离线网格动作。整体C，真实模型、学习式补画、复杂卷发拆分、PSD/MOC3、真实Core和宿主仍待实现或验收。没有新增第三方模型、代码或素材，未改变许可登记。

## 2026-12-14 · 分层质量门证据回归

- 保留上轮 composer.py、test_amodal_pixels.py 和两份审计文档的未提交修改。本轮增量仅 layer_manifest.py、layer_quality.py、现有 test_api_segment_gate.py 及两份审计文档。未提交、未改依赖清单和 API 配置。
- 上次缺 fastapi 已通过临时依赖解决。用户提供的上轮结果为 37 passed，使用 `uv run --no-project --with fastapi --with httpx --with python-multipart --with pytest --with numpy --with opencv-python-headless --with pillow --with scipy python -m pytest -q core/segment_engine --tb=short`。该阻塞已解除，历史失败记录保留作时间线。
- 使用 128×128 实际 PNG 组成 16 个必需槽位，模型置信度 0.9，局部矩形互不重叠。新增缺嘴、空 PNG、不可读路径、missing 状态、NaN、越界置信度、补画无方法证据、非法 mouth 豁免和裸 absent 等故障注入。首次同命令退出 1，44 通过、9 失败，其中 5 项为实际放行缺陷，4 项为测试把成功 dict 返回误当 Response，已修正测试读取。
- 最小修复将检测与补画置信度约束为 [0,1]，非有限值归为缺失。补画证据检查同时识别 status、amodal_completed、completed_pixels。status missing 不参与质量放行。N/A 限于现有眉毛与手/腿槽位并须保留非空 reason。check_required 忽略全零掩码。未将缺少前景或关节证据的 unknown 子项升级为全局失败。
- 25 项新增回归含 4 项直接调用 segment_image，替代模型推理、composer 和 PSD 写出，实际生成 PNG 并落盘/回读 manifest，验证 API 的 quality_ready 与清单一致。有理由的隐藏手和眉毛仍能放行，合法 telea 补画仍能放行。严格 JSON 序列化验证无 NaN。
- 本轮最终完整执行上述同一 uv 命令退出 0，62 passed in 1.04s。`python tools/score_layering.py --selftest` 退出 0，全部通过。`git diff --check` 退出 0。API 回归 PNG/manifest 位于 `/tmp/pytest-of-root/` 本次测试子目录。
- 验证范围 A 为质量标志、PNG alpha、证据字段及 Python API 到落盘清单的一致性。无真实模型推理、PSD 写出、Go/前端 HTTP 宿主联调或动态接缝验收。证据 reason 的真实性仍依赖上游分层器，未新增证据格式。整体分层交付 C。

## 2026-12-14 · 局部遮挡和拆分五官像素验收

- 已读取根 AGENTS.md，开始时 `git status --short` 无输出。原有源 RGBA/软掩码保真实现保留，未改 API、依赖或模型，未提交。修改仅 composer.py、现有 test_amodal_pixels.py 和本轮两个审计文档。
- 先添加合成复现，`python -m pytest core/segment_engine/test_amodal_pixels.py -q` 退出 1，4 通过、17 失败。证据日志位于 `/var/log/tool/command-execution/894503fa36612d08327457bebfb3bc43/output.log`。失败包含贴边透明源变实心、重叠扩散到远处、深封闭洞中心未补及拆分五官残影。
- composer 补画候选改为前排掩码与后层局部邻域/封闭洞及源 alpha 正值区域交集。对 160×200 合成图验证零交集、8px/12px 重叠，独立远处部件不产生 alpha。120×120 环形后层保留 50×50 深洞的合理补画。PNG 落盘回读相当于直接查看移开前排后的后层，验证可见 RGBA 不变、红色前排不混入蓝色补画、透明源保持零 alpha。
- 64×64 脸部合成图逐项验证 14 个拆分五官名称，回读移开五官后的 face PNG，深色残影被肤色替换且 alpha 不变。名称全集与绘制顺序检查同时覆盖眼白、虹膜、瞳孔、高光、嘴部子层及刘海覆盖眉毛。
- Linux Python 3.14.8。`python -m pytest core/segment_engine -q` 收集缺少 fastapi，退出 2。随后 `python -m pytest core/segment_engine -q --ignore=core/segment_engine/test_api_segment_gate.py --basetemp=/tmp/layering-pixel-audit-final` 退出 0，33 通过，其中像素及顺序测试 23 项。PNG 与 metadata 保存在该临时目录的测试子目录。
- `python tools/score_layering.py --selftest` 退出 0，全部自检通过。首次 diff 检查发现测试末尾多空行，已修正。真实新图推理、PSD、MOC3 与宿主未执行。普通补画仍为传统填色，开放轮廓仅补局部 12px，整体质量保持 C。

## 2026-12-14 · 案例对照与补画可见像素保真

- 基线 3be08b4，起始 git status 干净。Linux，Python 3.14.8，NumPy 2.5.3，OpenCV 5.0.0，Pillow 12.2.0。未调整 API 配置或接入新服务。
- 新增 core/segment_engine/test_amodal_pixels.py，32×32 合成输入区分蓝色可见部件、红色遮挡物与透明背景。Telea、Laplace、simple_fill 各写出并回读 PNG，验证可见 RGBA 不变、补画不混入遮挡物红色、范围外 alpha 为零。另验证 composer 实际保存的 hair_back PNG 保留源 alpha 与软掩码。
- 修复前 `python -m pytest -q core/segment_engine/test_amodal_pixels.py --tb=short` 退出 1，4 项均因可见 alpha 255 与预期 96 不符失败。修复后 `python -m pytest -q core/segment_engine/test_amodal_pixels.py core/segment_engine/test_segment_custom.py --tb=short --basetemp=/tmp/layer-pixel-acceptance` 退出 0，14 通过。临时 PNG 位于该 basetemp 各测试子目录。
- `python tools/score_layering.py --selftest` 退出 0，干净集、7 个故障注入及拆分命名正向检查通过。包含 test_api_segment_gate.py 的组合测试在收集阶段缺少 fastapi，退出 2，未计为通过。
- 范围 A 为补画可见像素保真的合成 PNG 回读。完整分层仍为 C，未运行真实新图语义推理、PSD 回读、MOC3 编译或 VTube Studio/Cubism 宿主。上传图片路径不存在，视频仅获取公开说明与仓库 README/LICENSE，未宣称完整观看或复现案例。

## 2026-12-13 · v0.10.12 正式版发布

- 发布 `v0.10.12`，标签指向 `72d75e4`，安装包 `Pygmalion.Studio_0.10.12_x64-setup.exe` 300,618,479 字节，SHA-256 `97fbceb0…89426`，已上传 `SHA256SUMS.txt`，`/releases/latest` 回读为 v0.10.12。
- 构建来源：GitHub Actions run `49100772784` 成功，依次完成静态导出、Go 内嵌、随包运行时装配、FF-15 许可闸门与 NSIS 打包；产物经 `gh run download` 取回并本地计算校验值。
- 过程中修复装配缺陷：`build_desktop_bundle.py` 误删 `scipy/stats/_page_trend_test.py` 导致随包 sklearn 导入失败；改为仅按 `test_` 前缀剔除，新增 5 项回归测试并接入 CircleCI。`desktop_managed_test.go` 在无内嵌工作台时验证拒绝启动守卫，CI Go 任务恢复全绿（run `49100772869` 通过）。
- 未验证：安装包未做代码签名；未在干净 Windows 机器执行安装、离线与全流程验收；CircleCI 远端未接入状态回报，本机无 CLI 与令牌，运行状态未知；「AI security scan」因 LLM 月度配额耗尽失败，非代码问题。
- 安全：仓库密钥扫描告警指向 `docs/ui/workbench-wireframe/workbench-wireframe.html` 内 Excalidraw 官方公开演示配置，非本项目凭据，未轮换；处置由用户在其 GitHub 后台完成。

## 2026-12-13 · 桌面架构首批验收

Windows PowerShell 5，起始工作树干净，57c0790。P0 清单 desktop-urls.csv 包含开发 30、正式 UI 8、内部 API 240、本机模型 26、外部 1080、浏览器导航 146。含测试和依赖元数据，排除 124 文档和 23 非代码项。开发 start.py 启动 Next 和 Go，生产由 scripts/build_tauri_release.bat 导出静态页面、版本化、Go embed，build_desktop_bundle.py 装配 Python，Tauri NSIS 打包。原 Rust 通过端口判活，启动页和桌宠直接打开固定本机地址。

- P1–P2。desktop/launch 通过 npm ci 和 npm run build 重建 dist/index.html。web 原目录静态导出 EPERM 退出 1，隔离副本 %TEMP%/pyg-native-1213/web 下 npm ci 后 NEXT_STATIC_EXPORT=1 npm run build 退出 0，20 页。node scripts/version-assets.mjs 处理 76 个文本资源。修正生产常量、内联 SVG 误报后 python -B scripts/check_desktop_web.py release --root %TEMP%/pyg-native-1213 --go-exe %TEMP%/pyg-native-1213/live2d-api.exe 退出 0，81 文件，build vGKCUlkIFSqLVSJu0diKz。python -B scripts/test_check_desktop_web.py 退出 0，12 项通过。
- api/main.go、desktop_managed.go 及测试，隔离 Go 缓存 go test ./... -count=1 退出 0（子任务回报）。desktop/src/lib.rs、runtime.rs、window_state.rs、pet.rs、capabilities/default.json 和 Cargo 配置，cargo test --lib --offline --quiet 7 项通过，cargo build --offline --quiet 退出 0。
- P3–P4。Windows Start-Process 启动 %TEMP%/pyg-native-1213/pygmalion-studio.exe，隔离 WebView profile，UIAutomationClient 读到工作台标题、八个菜单和全局导航，CloseMainWindow 和 WaitForExit 均 True，同目录核心残留 0，命令退出 0。未实测桌宠常驻和外部邮件客户端。web/pages/help.tsx、MenuBar.tsx 反馈分支 6 项隔离断言通过。voice.tsx 与 public/audio/original-greeting.wav，24 kHz 单声道 3.69 秒 177484 字节，独立 Chrome 播放、停止和 533 帧分析通过，合成音清晰度有限。
- P5–P6。build_desktop.bat、build_tauri_release.bat、build_desktop_bundle.py 接入 check_desktop_web.py。上述测试针对隔离核心与调试宿主。未生成新 NSIS 安装包，未验证完整 Python 环境和离线全流程。未发现可用 Get-VM、WindowsSandbox.exe、VBoxManage 或 vmrun.exe。

- 后续用户指定公开收件邮箱，前端与 Rust 默认值同步。web 下 npx --no-install tsc --noEmit --incremental false 和 desktop 下 cargo test --lib --offline --quiet 均退出 0，7 项通过。隔离副本再次构建复现 PixiJS EPERM，保留旧缓存并更名后静态导出退出 0，回读 help.html 收件人匹配。此前宿主测试早于邮箱变更。嵌入 CPython 3.12.10、YuNet、ISNet 文件 SHA256 与 scripts/windows/hashes.json 一致，仅说明文件一致，未验随包推理。

## 2026-12-13 · 菜单、帮助中心与图层撤销增量

- 新增 `web/pages/help.tsx`（/help，六个锚点区块：快速开始、工作区说明、快捷键、常见问题、故障排查、关于）。新增 `web/lib/layer-history.ts` 与 6 项单测。workbench-context 接入图层编辑历史，MenuBar 八个菜单改为真实动作，Workbench 增加 F1 / Ctrl+Z / Ctrl+Shift+Z / Ctrl+S。
- web 下 `npx --no-install tsc --noEmit --incremental false` 退出 0；`node --test .ci-tests` 57 通过（含新增 6 项）；`NEXT_DIST_DIR=.next-help-check npm run build` 退出 0，产物含 `/help`。
- Playwright 独立 Edge，viewport 1800×1000，`localhost:3001/studio`：作品库搜索 3→2；图层模式加载 23 行；图层搜索 23→3；隐藏一层后 `编辑→撤销图层改动` 生效（划线数 1→0），`Ctrl+Shift+Z` 重做生效（0→1）；`F1` 跳到 `/help`。`/help` 六个区块各 1 个，快捷键 4 行、FAQ 6 条、入口 10 个。
- 端到端生成复现（`python -m core.workflow "anime girl, mint short hair, white background, full body" --output %TEMP%\l2d-repro`）退出 0，1024×1536、39 层、PSD 创建成功，证明占位图来自上游限流/子进程失败而非管线不可用。Pollinations 直连 `https://image.pollinations.ai/prompt/...` 返回 200、14261 字节。
- 环境观测：3001 前端当前代理到的后端仅 3 条真实作品，8080 有 11 条历史（其中 7 条为占位图记录）。未改动任何后端进程与数据。

## 2026-12-13 · 分层、交付及桌宠陪伴并行增量

- Windows PowerShell 5，nvidia-smi 报 RTX 2060 6144 MiB，可用 5955 MiB，驱动 610.91。ORT 1.24.4 仅列 DML/CPU，未启动训练。
- `python -m pytest -q core/segment_engine/test_segment_custom.py core/segment_engine/test_api_segment_gate.py` 14 通过，`python -m py_compile core/workflow.py` 退出 0。分支只读检查 output/visual_acceptance_ice_blue_20261201/layers 的 24 层静态 PNG 通过，未覆盖动态裂缝。
- api 目录使用 .go-cache/edited-psd-modcache，`go test ./services ./handlers -count=1 -run 'Segment|ExportLive2DDownload|ModelArchive'` 两包退出 0。分支运行 `go test ./handlers -count=1` 通过。实测产物/Task1.1-后处理验收/real-material-final-output/workflow/rigged_1796995203 历史包 80 文件，1605576 字节，基础回读通过，未验宿主。
- desktop 下 `cargo test --lib pet::tests --offline` 2 通过，含 Windows 窗口枚举。web 下 `node --test lib/chat-page.test.mjs .debug-tests/pet/pet-runtime.test.js` 13 通过，`npx --no-install tsc --noEmit --incremental false` 退出 0。Playwright 独立 Edge 访问 localhost:3001/chat，在 Persona 验证默认关、开启可用、关闭禁用，退出 0，未发送 AI 请求。

## 2026-12-13 · 并行编辑器和工作区集成

- 最新增量 `NEXT_DIST_DIR=.next-studio-check-1213c npm run build`、`npx tsc --noEmit --incremental false --pretty false` 和 `go test ./... -run 'TestStudio|TestExportLive2DDownload|TestGenerationTaskRecent' -count=1` 均退出 0。合成 ZIP 回读 Studio、Idle 两个动作组及新增动作原文，源清单未改。desktop 下 `cargo check` 和 `cargo test --lib pet::tests -- --nocapture` 退出 0，1 个打包资源测试通过，前端桌宠测试 2 项通过。独立桌宠布局调整后 tsc 退出 0，Edge 打开 /pet?runtime=1，导航节点 0，背景 rgba(0, 0, 0, 0)。桌面透明窗口与跨屏行为未实测。Go 全量测试已启动，未取得最终结果，以上仅按针对性回归计。

Windows，基线 91757d7，保留既有未提交修改。以下均为本地验证。

- Python 3.14.7，`python -m pytest -q core/segment_engine/test_api_segment_gate.py core/custom_model/test_custom_model_contract.py core/segment_engine/test_segment_custom.py --tb=short` 退出 0，25 通过。16×16 合成图分别验证未登记、异常、空和全零掩码返回 422。默认 models/custom 未发现分层模型。前轮 Go 接口实测 semantic 缺模型 422，kmeans 200，项目导入和分页 HTTP 10/10。
- api 目录，GOMODCACHE 使用仓库 .go-cache/edited-psd-modcache，`go test ./... -run 'TestStudioRoutes|TestGenerationTaskRecent|TestExportLive2DDownload|TestRigEditor|TestPaintEditor|TestManualLayerVersionRoundTrip' -count=1` 退出 0。临时 HTTP 服务检查任务、图层、建模、无项目修图四路，分别 200/400/400/404。首次将缺项目误期望为 400，已纠正。ZIP 测试使用合成资源，仅验引用和下载状态。
- web 目录，Node 26.9，`npx tsc --noEmit --incremental false --pretty false` 退出 0。`NEXT_DIST_DIR=.next-studio-check-1213b npm run build` 退出 0，Next 16.4.6 生成 19 页，提示 React 18 支持将废弃。此构建早于资源筛选增量。
- `node lib/paint-editor.test.mjs` 退出 0，Chrome 实测 627×940 PNG 的 12 项编辑和回读，见 output/paint-editor-acceptance/result.json 与 manual.png。图层测试回读两张 2×2 PNG 和编辑记录，原图保留。建模测试读写 37 网格和 23 变形器，见 output/rig-editor/a80c93a912e6ed0125d302ae/01797153384196531000/，仅预览。独立 Node 测试图层 2、建模 3、动画和播放器 11、调试 4 项通过，动作回读 2 曲线 5 段 9 点。
- Playwright 独立 Edge，localhost:3001。动画页等候网络空闲超时，改查可见控件，动画、调试、语音、任务、资源五路 200，资源无匹配提示 3 处。角色记忆新增、刷新回读、删除再刷新通过。16kHz 单声道 1.5 秒正弦 WAV 采样 292 帧，平均计算 0.19ms，未验证真实模型口型同步。

## 2026-12-13 · 工作区按线框草稿改版

用户指令（原话）：“工作区改掉，完全改成以那个草稿一样格式的”。实施由工作区子代理完成，主代理修正两处并验证。下表的命令与结果取自主代理本轮回报，记录子任务只读取并编辑 EXECUTION_LOG.md 与 PROJECT_CURRENT_STATE.md，没有独立复跑这些检查。

### 改动

| 范围 | 内容 |
|---|---|
| 新建 web/components/workbench/ | `MenuBar.tsx`、`SideNav.tsx`、`Toolbar.tsx`、`StatusBar.tsx`、`DockLeft.tsx`、`DockRight.tsx`、`BottomBar.tsx`、`panels/PromptSetup.tsx`、`panels/LayerList.tsx`、`panels/ManualParams.tsx` |
| `Workbench.tsx` | 重写为草稿网格：188px 侧栏 × 30px 菜单 / 36px 工具栏 / 1fr 主体 / 26px 状态栏，左 dock 200px、右 dock 236px，窄屏降级为单列 |
| 三个既有面板 | `panels/PromptPanel.tsx`、`panels/LayersPanel.tsx`、`panels/ParamsPanel.tsx` 抽出可复用区段并加开关 |
| 主代理修正 | `MenuBar` 品牌 “Pygmalion Studio Studio” 重复改为 `APP_NAME`；`Toolbar` 中间工具组改为独立横向滚动，保证模式标签与右端“设定/作品/面板/导出”在 1280px 宽度下不被裁切 |

### 保留行为

- mode 状态机与 `setProjectStage` 串行写回、按 `currentProject.stage` 首次恢复。
- `?mode`、`?stage`、`?tab`、`?work`、`?new` 的读取消费与清理。
- 导出 dialog 仍是唯一“开始导出”按钮。
- 五模式诚实提示文案、错误重试条、`WorkpieceRail` 抽屉入口。

### 边界

- 未实现工具（画笔、套索、手工拆分、遮挡补全、关键帧、时间轴编辑、网格/变形器编辑等）按草稿列出但置灰 disabled 并带说明。
- 调试检查清单含“未测”项。
- 状态栏没有显卡数值来源，本轮不显示显卡数值。
- `?tab` 仅保留 dock 分组锚点，未做滚动定位。
- 菜单栏任务计数是指向 /tasks 的链接，不是真实数字。
- “帮助”菜单置灰。
- `StageBar.tsx` 与 `Inspector.tsx` 已无 Workbench 引用，本轮保留未删。

### 验证

环境为 Windows PowerShell 5、无头 Edge 159、视口 1280×832，dev 3001 连后端 8081。

| 验证 | 命令或方式 | 结果 |
|---|---|---|
| 类型检查 | `npx tsc --noEmit --incremental false`（web） | 修正前后各一次，退出码均 0 |
| 生产构建（修正前） | `NEXT_DIST_DIR=.next-p2-ws npm run build` | 退出码 0，19 个路由 |
| 生产构建（修正后） | `NEXT_DIST_DIR=.next-p2-ws2 npm run build` | 退出码 0，19 个路由 |
| 后端进程 | 8081 此前运行的是 settings 快路径落地前的旧二进制，页面出现“默认设置读取失败（请求超时）”红字 | 主代理结束旧进程并以当前代码重启 `go run . -host 127.0.0.1 -port 8081`，真实 HTTP `GET /api/settings?include_runtime=false` 返回 200、86 ms、`runtime_status_loaded=false`。该红字归因于旧进程未含快路径，不归为代码回归 |
| 浏览器验收脚本 | `python %TEMP%\pyg_ws_check.py`（Playwright 调用无头 Edge 159） | 退出码 0，24 项检查全部 PASS，覆盖菜单栏、8 项导航、侧栏 188px 列、五模式标签、状态栏项目名（浏览器P1验收）、无设置超时红字、五模式切换与各模式区域内容、导出按钮位置与未裁切、导出对话框唯一“开始导出”按钮与可关闭、无横向溢出、无控制台错误 |
| 截图产物 | `docs/ui/pygmalion-studio-wireframes/` 下 `p2-ws-角色创作.png`、`p2-ws-图层.png`、`p2-ws-建模.png`、`p2-ws-动画.png`、`p2-ws-调试.png`、`p2-ws-export.png` | 主代理回读了创作、图层、建模、动画、调试 5 张，布局与草稿一致；export 截图未回读，对话框行为以脚本断言为准 |

### 等级与限制

工作区草稿布局改版为 B：已实现，浏览器验收通过仅限上表所列交互，A 范围限于所列 24 项检查。P1 整体仍为 C。本次改版不改变分层、绑定、导出、宿主等能力等级。本轮未运行真实生成、分层、导出，未提交、推送或外发文件。

## 2026-12-13 · v0.4 获批后的 P1 并行实施阶段进展

用户已批准 v0.4，并授权多路并行实施 P1。本节记录实施中的阶段快照，整体方案和 P1 均未完成验收。以下代码落地、构建与浏览器结果由主代理提供，本次审计记录子任务只读取并编辑 EXECUTION_LOG.md 与 PROJECT_CURRENT_STATE.md，没有独立重跑这些检查。

| 实施范围 | 阶段进展与边界 |
|---|---|
| 导航与首页 | 4 个文件已落地，首页浏览器检查范围见下表 |
| 项目页 | 2 个文件已落地，浏览器新建并打开项目通过，其余交互待验证 |
| 工作区 | 4 个文件已落地，首轮检查覆盖创作、图层、建模，复验覆盖动画与调试切换、导出弹层和刷新恢复 |
| 辅助页面 | 4 个新页面已落地，逐页交互与接口验收待补 |
| context 与后端 | 首轮实现均已完成并集成，完整业务验收尚缺 |

验证输入为本轮 P1 工作树，环境为 Windows PowerShell 5 与现有 Next.js Web 工程。以下结果均来自主代理阶段回报，工作区截图位置见复验记录，完整命令日志待补。

| 检查 | 命令或方式 | 阶段结果 |
|---|---|---|
| TypeScript | 主代理执行 `tsc --noEmit --incremental false` | 集成及四项审查问题修复落地后退出码 0 |
| 首轮生产构建 | 在 web 设置 NEXT_DIST_DIR=.next-p1-build 后执行 npm run build | 退出码 0，生成 19 个路由 |
| 最终生产构建 | 在 web 设置 NEXT_DIST_DIR=.next-p1-final 后执行 npm run build | 退出码 0，生成 19 个路由，产物目录为 web/.next-p1-final。此前复用 .next-p1-build 重跑时遇到 pixi.js 的 EPERM unlink，已通过新目录恢复，记录为构建目录文件权限问题，不归为代码失败 |
| 首页浏览器 | 主代理浏览器检查八项导航、自研分层与自动绑定文字及横向溢出 | 报告 PASS，未见横向溢出。控制台存在 data-trae-ref 警告，原因与影响待核对 |
| 项目 HTTP | 8081 端口创建、更新并回读项目 `p_1797143924279327700_c9bdf4e00908` | 三步均成功。回读时 `links` 对象各字段均为 `[]`，`stage` 为 `debug`，`profile` 已清空 |
| 浏览器新建并打开项目 | 3001 端口新建“浏览器P1验收”并打开 `/studio?project=p_1797144059247365700_7c5aff7e2287` | PASS，工作区显示的项目名与编号均与新建结果一致。该项 A 级范围仅限新建并打开项目 |
| 工作区浏览器首轮 | 检查五种模式及导出弹层 | 创作、图层、建模三种模式 PASS。动画、调试和导出弹层检查因 CDP 超时中断 |
| 工作区浏览器复验 | Python 调用 Playwright 和无头 Edge 159，退出码 0 | PASS（A 仅限所列交互）。动画与调试模式切换、导出对话框打开与关闭均通过，仅有一个“开始导出”按钮，全程项目编号一致，刷新后恢复动画模式。未点击“开始导出”。主代理已回读截图 `docs/ui/pygmalion-studio-wireframes/p1-workspace-runtime.png` |
| Go 全量复跑 | 主代理在 api 执行 `go test ./... -count=1` | 退出码 0，共 6 个包，services 用时 71.352 秒，handlers 用时 42.845 秒。测试结束后出现的 permission 提示未计为测试失败 |

静态检查发现的四项问题已修复落地并通过类型检查，交互回归尚未验收。这四项为导出弹层点击“去预览”后未关闭、重复启动时忽略名称、资源页跳转模型时未携带参数、旧作品处理错误未向用户反馈。真实导出仍未测试。

生成完成事件已显式调用 `updateProject(work_id)` 补充作品关联，待真实生成验收。工作区模式已接入 `setProjectStage` 串行写回和首次恢复。HTTP 回读项目 `p_1797144059247365700_7c5aff7e2287` 已得到 `stage=animation`，浏览器复验确认刷新后恢复动画模式，其他模式的刷新恢复未逐项验收。

默认设置同步 provider 探测曾导致首屏 5 秒超时，现已落地 `include_runtime=false` 快路径。`api/handlers/settings.go` 的该 GET 分支只读基础设置，不探测 provider，默认 GET 与 PUT 行为保留。前端 `getSettings(timeout, includeRuntime=true)` 保持默认兼容，context 首屏传 false。

主代理在 api 执行 `go test ./handlers -run 'TestGetSettings|TestSettings' -count=1`，退出码 0。新启动的 8082 服务真实 HTTP `GET /api/settings?include_runtime=false` 返回 200，用时 397 ms，`runtime_status_loaded=false`，`generation` 存在，`provider_status` 为空，未输出敏感设置值。首次连接失败发生在编译尚未就绪时，随后请求成功，不归为应用错误。快路径 HTTP 范围为 A，首屏完整交互仍待复验。

上述 `.next-p1-final` 生产构建通过发生在 settings 前端变更之前。该变更后主代理再次执行 `tsc --noEmit --incremental false`，退出码 0，尚无变更后的生产构建复跑证据。

归属与限制如下。

- 本轮开始前工作树已有大量未提交内容，runner、semantic、layers、PSD 等既有改动不归入本轮 P1 实施统计。临时差异快照位于 %TEMP%/pygmalion-pre-p1.patch，保存时导航实施已经开始，只能辅助参考，不能视为完整的 P1 开始前基线。
- P1 整体状态为 C，首轮集成已完成，仍有完整业务验收缺口。P1b 至 P11 尚未完成，本轮进展不代表这些阶段已交付。已落地但未完成交互验收的页面按 B 记录。首页已报告的浏览器通过只覆盖表中检查项，不推导其他页面或完整用户流程通过。
- 自研权重仍缺失，真实自研模型推理、自动绑定产物与真实宿主均未在本轮验收。页面文字与构建成功不改变模型及宿主能力等级。
- 本轮未提交、推送或外发文件。审计子任务未创建文档。

## 2026-12-13 · 方案 v0.4：自研统一分层模型与自动绑定

输入是用户的补充：“目前里面的统一分层模型是我自我研制的，需要在自动分层那边得到体现，同时这个模型还能够做到自动绑定”。v0.3 把 P4 统一分层模型整体标为暂缓，范围收缩过头，本版更正。本轮仍只修改规划文档和草图，未修改业务代码，未提交、推送或外发任何文件。

- 方案由 v0.3 改为 v0.4。暂缓的只剩再训练、数据集和评测，P4 改名为“模型再训练与评测”。P3 写明自动分层使用自研的统一分层模型，沿用现有的自定义模型接入方式，并把“在未参与训练的真实角色上完成一次分层”列入完成标准。P5 写明自动绑定及其质量现状。现状表增加“自研统一分层模型”和“自动绑定”两行。里程碑 M1 的路径、第 1、5、10 节、风险表和启动清单同步修改。新增待定夺事项 D12（“模型能够自动绑定”指现有链路还是另有模型或权重）和 D13（清单和权重的位置）。
- 草图由 v3 改为 v4，仍是 13 页。首页介绍和能力状态表体现自研模型与自动绑定。s04 右侧增加“自动分层”分组，工具栏增加“自动分层”按钮。s05 右侧增加“自动绑定”分组。工作区工具栏里的“自动建模”改名为“自动绑定”。s12 的“分层（SAM2-GD）”改为“自动分层（统一分层模型）”，“生成表情”任务换成“自动绑定”，进行中 3、失败 1 不变。s13 本地引擎显示“统一分层模型（自研分层引擎）”。

本轮核对的事实（只读，没有运行分层或绑定）：

| 核对项 | 结果 |
|---|---|
| 自定义分层模型的接入方式 | `core/segment_engine/semantic.py` 的 `_resolve_custom_manifest` 和 `_segment_custom`；`core/custom_model/manifest.py` 的 `discover` 与 `resolve_roots`（查找顺序：环境变量 `LIVE2D_CUSTOM_MODELS`、`<base_dir>/models/custom`、相对目录 `models/custom`）；`core/custom_model/runner.py` |
| 本机是否装有该模型的清单和权重 | 没有。仓库目录全盘查找（含隐藏和被忽略的文件，排除 node_modules、.git、.next）：`model.json` 0 个；ONNX 3 个，都在 `models/face` 和 `models/rembg` 下。`models/` 下只有 `face` 和 `rembg`。环境变量 `LIVE2D_CUSTOM_MODELS` 未设置 |
| 自动绑定的实现位置 | `live2d_builder/` 的构建与导出模块、`core/segment_engine/layers52.py`。等级和限制以 PROJECT_CURRENT_STATE 为准，本轮没有重新运行 |

未确认：仓库中没有找到“分层模型自身输出绑定结果”的代码或权重；自研模型与 `core/custom_model` 契约的对应关系是按代码做的判断。这两点列为 D12、D13，等待用户回答。

环境：Windows PowerShell 5，无头 Edge 截图。

| 验证 | 结果 |
|---|---|
| Grep 检查方案中的“P4 暂缓”“重新自动建模” | 无匹配 |
| Grep 检查 wireframes.html 中的“SAM2”“自动建模”“自动搭建”“自动拆分” | 无匹配 |
| 截图：`msedge --headless=new --window-size=1280,832 --virtual-time-budget=3000 --screenshot`，循环 s01 至 s13 | 13 次退出码均为 0；13 个 PNG 均为 1280×832 |
| 回读改动过的页面 | s01、s04、s05、s07、s08、s12、s13 共 7 页已回读：新分组和按钮显示正常，没有溢出；任务中心进行中 3、失败 1 |
| 未回读的页面 | s02、s03、s06、s09、s10、s11 的内容本轮没有改动，只重新生成了截图，没有重新目检 |
| `git status --short` | 三个路径均为未跟踪状态，没有提交 |

## 2026-12-13 · 方案 v0.3：模型与训练暂不纳入

输入是用户的决定：“模型与训练这次暂不添加进来”。本轮仍只修改规划文档和草图，未修改业务代码，未提交、推送或外发任何文件。

- 方案由 v0.2 改为 v0.3。导航由 9 项减为 8 项，去掉“模型与训练”。资源中心不再包含训练数据。P4 统一分层模型标为暂缓。D5、D8 改为暂不需要定夺，编号保持不变，其余待定夺事项仍是 D1 至 D4、D6、D7、D9 至 D11。风险表和下一轮启动清单里的相关表述同步修改。
- 草图由 14 页减为 13 页。删除“模型与训练”页，原 s12 至 s14 顺延为 s11 至 s13。资源中心去掉“训练数据”筛选项，对应的示例卡片换成“眨眼（动作）”。任务中心的训练示例任务换成“生成表情”，进行中 3、失败 1 的数量保持一致。

环境：Windows PowerShell 5，无头 Edge 截图。

| 验证 | 结果 |
|---|---|
| Grep 检查 wireframes.html 中的“训练”和“s14” | 无匹配。页面编号为 s01 至 s13，共 13 个 |
| 无头 Edge 截图，参数同下一条记录，NN 取 01 至 13 | 13 次，退出码均为 0 |
| 用 System.Drawing 读取目录内 PNG | 13 个，s01 至 s13，均为 1280×832，修改时间均为 2026-12-13 13:53 |
| 逐页回读 s01 至 s13 | 导航均为 8 项，高亮与当前页面一致。资源中心为 8 张示例卡片，没有训练数据。任务中心的数量前后一致。布局完整，状态栏可见 |
| 旧的 s14.png | 已删除，移入回收站 |

限制同下一条记录：草图是线框，页面里的数值是示例；VTube Studio 加载沿用历史记录，本轮没有重新实测。现有训练代码和模型库页面没有改动，功能等级仍以 PROJECT_CURRENT_STATE.md 为准。

产物位置：docs/plans/2026-12-13-pygmalion-studio-development-plan.md（v0.3）；docs/ui/pygmalion-studio-wireframes/ 下的 wireframes.html 与 s01 至 s13 的 PNG。

## 2026-12-13 · 方案 v0.2 与草图重做

本节取代下一条记录（“开发方案定夺稿与界面草图”）里的 v0.1 方案和 12 页草图，同名文件已被覆盖。本轮只修改规划文档和草图，未修改业务代码，未提交、推送或外发任何文件。

输入是用户对 v0.1 的六条意见（首页换成别的内容且不与其他部分冲突；支持手工调试和拆分；产品不局限于做桌宠；支持导出 Live2D 模型包并导入 VTube Studio 等软件；更偏向专业软件；功能不要太分散或割裂），以及两项回答：首页放项目介绍；页面组织取折中。

- 方案改为 v0.2。定位改为专业的 Live2D 角色制作软件，桌宠是产出之一，共列四种产出。新增第 5 节手工编辑与调试、第 6 节导出与外部软件加载。导航由 12 个独立页面改为 9 项，角色创作、图层、建模、动画、调试并入同一个工作区。P1 后插入 P1b 桌宠最小验证，P5 后插入 P5b 模型包导出，P6 后插入 P6b 调试模式。待定夺事项由 10 项调整为 D1 至 D11。
- 草图由 12 页重做为 14 页：首页、我的项目、工作区的五个模式、导出对话框、桌宠、语音、模型与训练、资源中心、任务中心、设置。页面框架按专业软件布局：菜单栏、工具栏、左侧导航、中间画布、右侧属性面板、底部面板、状态栏。

环境：Windows PowerShell 5，无头 Edge 截图。

| 验证 | 结果 |
|---|---|
| Start-Process msedge.exe -Wait，参数 --headless=new --disable-gpu --hide-scrollbars --no-first-run --user-data-dir=临时目录 --window-size=1280,832 --virtual-time-budget=3000 --screenshot=<sNN.png>，地址为 wireframes.html?only=sNN，NN 取 01 至 14 | 调整前、调整后各一轮，共 28 次，退出码均为 0 |
| 用 System.Drawing 读取目录内 PNG | 14 个，s01 至 s14，均为 1280×832，修改时间均为 2026-12-13 13:41 |
| 调整前回读 s01、s03、s06、s08 | 发现四处问题：导航圆点像复选框；分组内标签被拉伸；动作列表时长文字偏挤；角色创作页的参考图占位块没有文字。修正样式后重新截图 |
| 调整后回读全部 14 页（s04、s07、s09、s14 一批，其余十页一批） | 布局完整，状态栏可见，导航高亮与当前页面一致，未见文字被裁切或面板错位 |
| git status --short -- docs/plans docs/ui/pygmalion-studio-wireframes docs/audit/EXECUTION_LOG.md | 三项均为未跟踪文件；分支 audit/project-evolution-20261212，HEAD 91757d7 |

限制：

- 草图是布局线框，不是视觉稿。页面里的项目名、进度、耗时等是编写时填入的示例，能力状态取自现有审计记录，本轮没有逐项重新实测。
- VTube Studio 加载的依据是历史记录 实测产物/Task1.1-后处理验收/runtime-closure.md。本轮没有重新导入，参数驱动仍未验证。
- 手工编辑、调试模式和模型包导出目前只是计划。功能等级仍以 PROJECT_CURRENT_STATE.md 为准，不因方案成稿而升级。
- 草图只做了截图回读，没有做点击交互验收。浏览器自动化输入的阻塞没有变化。

产物位置：docs/plans/2026-12-13-pygmalion-studio-development-plan.md（v0.2）；docs/ui/pygmalion-studio-wireframes/ 下的 wireframes.html 与 s01 至 s14 的 PNG。

## 2026-12-13 · 开发方案定夺稿与界面草图

本轮只做规划与草图，未修改业务代码，未提交、推送或外发任何文件。输入为用户上传的《Pygmalion Studio：完整产品开发方案》V1.0 与工作树现状。

- 读取方案 PART 2、3、9.6 至 12、16 至 18 的要点，对照现有页面、路由与桌面壳，写成开发方案定夺稿：导航与现有页面的映射、角色项目最小数据约定提案、P0 至 P11 分阶段计划（含插入的桌宠最小验证）、里程碑验收场景、10 项待定夺事项。
- 绘制 12 页线框草图（自包含 HTML），用无头 Edge 逐页输出 PNG。角色内容以斜线占位块表示，未实测的数值标注“未测”或“待验证”。

| 验证 | 结果 |
|---|---|
| Start-Process msedge，参数 --headless=new --screenshot，逐页访问 ?only=sNN，窗口 1280×832 | 12 次退出码均为 0，12 个 PNG 均生成 |
| 调整前回读 s01、s04、s07、s11 | 发现底部状态栏被裁切、卡片内标签被拉伸 |
| 调整后复渲染，回读 s05、s08、s12 | 布局正常，状态栏可见 |

限制：草图是布局线框，不是最终视觉稿。s02、s03、s06、s09、s10 未回读；s01、s04、s07、s11 只在调整前回读。方案中的数据约定与页面归并都是建议，待用户定夺后生效。

产物位置：docs/plans/2026-12-13-pygmalion-studio-development-plan.md；docs/ui/pygmalion-studio-wireframes/ 下的 wireframes.html 与 s01 至 s12 的 PNG。

## 2026-12-13 · 导出任务隔离与完成状态

本轮选择修复 AUD-003 与 AUD-011，沿用已有工作台，不修改模型编译器或替换技术栈。RTX 2060 实测显存 6144 MiB、驱动 610.91。未安装与本轮无关的 NVIDIA 服务，未上传素材或源码。

- 导出请求携带 client_task_id，Go 校验后用于 StageTracker 与 WebSocket 消息，响应返回关联 ID。旧客户端省略 ID 时保持服务端生成行为。
- 前端同一次导出从启动到结束保留同一个 ID，只处理对应任务的有限数值进度，忽略其他任务、无 ID 和倒退事件。进度在 HTTP 请求结束前最多显示 99。
- 生成结束按 image、layers、PSD、model3 字段确认相应阶段。质量检查和优化仅保留已有完成事件，未执行阶段不自动标 done。部分产物与占位图显示单独说明。
- 本轮没有实现导出任务持久化或 WebSocket 断线重连。字段存在仅用于 UI 产物状态，不代表文件可读取或模型通过宿主验收。

验证环境为 Windows PowerShell 5、Next.js 16.4.6，Go 使用 GOMODCACHE=F:\前沿虚拟偶像\.go-cache\edited-psd-modcache。

| 命令 | 结果 |
|---|---|
| npx tsc --noEmit --pretty false --incremental false | 退出 0 |
| npx tsc --ignoreConfig lib/workbench-layers.test.ts --outDir "$env:TEMP\pygmalion-task-tests" --module Node16 --target ES2022 --moduleResolution Node16 --types node --jsx react-jsx --esModuleInterop --skipLibCheck，随后 node --test 编译文件 | 退出 0，6 passed，0 skipped |
| go test ./handlers ./services -count=1 | 退出 0，两包通过 |
| NEXT_DIST_DIR=.next-task-isolation npm run build | 退出 0，15 页面 |
| git diff --check | 退出 0 |

独立 TS 测试初次遇到 TS5112，调整后遇到已删除 node10 解析选项与显式 Node/JSX 类型缺失，最终使用表中命令通过，未安装新依赖。Go 命令退出 0 后工具附带文件权限及脚本检查提示，没有把这些提示当作额外验证通过。浏览器输入仍沿用上一轮阻塞记录，本轮未声称完成双任务浏览器或真实导出 WebSocket 端到端验收。两项修复在单元/接口范围验证，完整用户链路状态为 B。

## 2026-12-13 · 附件产品提示词首批落地

在已有 dirty 工作树增量实施，未提交、推送或外发源码，保留其他分层、训练、moc3 改动。首批复用 Workpiece 与现有 RGBA 资产。

- 图层面板增加真实 PNG 棋盘缩略图、搜索、坐标、单层下载。舞台增加当前组合、原图、单独查看、缩放滚动和纯显示爆炸视图。
- PUT /api/layers 保存 layer_edits.json，GET 恢复后到前顺序、显隐和 0..1 透明度。原图不改写，Windows 连续覆盖保存已验证。
- PSD 导出携带当前目录与编辑数组，Go 校验目录、唯一完整名称和画布，Python 直接写 RGBA。前端下载真实 PSD。
- 索引通过 DecodeConfig 读取真实 PNG 画布，前端使用真实尺寸。bbox 遵循现有 inclusive 最大坐标并优先使用 size。
- 桌宠界面轮询现有 Python 桌宠状态，运行中禁用重复启动。没有新增 Tauri 桌宠窗口、停止接口或 Pet Pack。

### 验证命令与结果

环境为 Windows、Python 3.14.7、psd-tools 1.21.0、Next.js 16.4.6。Go 使用独立 GOMODCACHE。

| 验证 | 结果 |
|---|---|
| npx tsc --noEmit --pretty false --incremental false | 退出码 0 |
| 独立 tsc 编译 web/lib/workbench-layers.test.ts 后 node --test | 退出码 0，2 passed |
| NEXT_DIST_DIR=.next-layers-20261213 npm run build，最终代码另以 .next-layers-final 复跑 | 均退出码 0，15 个页面。旧目录 EPERM 后改用新目录，外部临时目录被 Next 拒绝 |
| go test ./services ./handlers -count=1 | 退出码 0 |
| python -m pytest core/psd/test_edited_psd.py -q --basetemp output/edited_psd_readback_test | 退出码 0，2 passed |
| EDITED_PSD_FIXTURE 设置为 output/sam2gd_run2/layers_1794830551 后定向 Go 画布、连续保存、真实 Handler 测试 | 退出码 0，内部 Python 回读 0 |

真实验收复制原目录后运行两次 PUT、GET 和 PSD Handler。输入 41 张 PNG，含 39 个 guide 图层与 2 张预览。PSD 为 output/edited_psd_acceptance/psd_edited_979765501/character.psd，报告为 output/edited_psd_acceptance/report.json。画布与合成尺寸均为 1024×1536，反转 39 层、隐藏 accessories、boot_cuff_R 透明度 0.4 回读为 102，RGBA 原像素及源文件哈希均保持。PSD SHA-256 为 6b4649068f2e167b57f23fc653c5ec2d6e28802740ff2e5f61afef7e25298575。

### 状态与限制

后端基础编辑 PSD 回读范围 A。Web 类型与构建通过，完整交互 B。浏览器可打开 3000 与独立生产 3002 工作台并识别 11 件作品，点击作品列表时 CDP Input.dispatchMouseEvent / Page.captureScreenshot 超时。恢复并重试仍失败，缩略图、单独查看和浏览器下载未通过真实交互验收。开发页面另有 HMR isrManifest 警告及设置读取超时，独立生产页面仍有输入超时，因果未确认。

导出要求同目录 name.png，未传 manifest 组合与裁剪原点元数据。普通混合、层序、显隐、透明度为本次范围。Photoshop/Cubism、完整 Character Project、Tauri Pet Pack、人格记忆与学习式重建仍待实现或验证。未调用 CodeRabbit 外发源码，未新增 CircleCI 或替换既有 GitHub Actions。

## AUD-013 最终复验

psd-tools 1.21.0 下新增 `psd._merged_alpha = True`，两层半透明小样 RGBA MAE=0。真实两份 41 层 PSD 逐层回读精确，保存预览对 manifest RGBA MAE=0.003410657/0.008328756，alpha MAE=0.00014114。修复前证据保留在 `实测产物/20261212-audit/before`。私有 API 版本兼容性与 Photoshop/Cubism 宿主待测。人工回滚只反向新增行并复跑，回滚会恢复缺陷。

## 2026-12-12 · 基线与记录口径

| 项目 | 已确认记录 |
|---|---|
| 工作区 | F:\前沿虚拟偶像 |
| 起始分支 | main，来源为主线程审计记录 |
| 当前分支 | audit/project-evolution-20261212，本轮读取确认 |
| 提交基线 | 91757d78349f25a99227fa3b911f3e411d1b9a28，本轮读取确认 |
| 起始跟踪文件修改 | 主线程起始盘点为 12 个 |
| 本轮读取的跟踪文件修改 | git status --short 显示 13 个，包含 start.py。此为不同读取时点的快照，新增差异归属待主线程核对 |
| GPU | NVIDIA GeForce RTX 2060，主线程实测 |
| 显存与驱动 | 6144 MiB，610.91，主线程实测 |
| 本轮文件写入范围 | docs/audit/PROJECT_ISSUES.md、UNIMPLEMENTED_FEATURES.md、IMPLEMENTATION_ROADMAP.md、EXECUTION_LOG.md |

本轮文档执行读取了工作树中的实际源文件，行号对应读取时内容。主线程的测试与硬件结果单独标注来源，缺陷复现方案尚待执行。

## 已完成 · 定向源码核验

| 核验事项 | 已读证据与结果 |
|---|---|
| PSD 错误传播 | python_bridge.go 的 CreatePSDPlan 第 295–373 行忽略 PSDCreator success 并保留默认路径。handlers.go 第 1676 行固定成功响应，函数入口为第 1658 行 |
| PSD 输入与下载 | workbench-context.tsx 第 1382–1400 行只传主图并构造方案 JSON 下载。bridge 第 324–325 行重新 KMeans |
| 导出事件关联 | workbench-context.tsx 第 1353–1358 行只过滤事件类型和数值，未比对 task_id |
| 遮挡补全 | amodal.py 第 255–291 行 pix2gestalt 加载占位，第 190–237 行为 Laplace 调和填充，第 59–65 行为固定方法置信度 |
| 质量闸门 | layer_manifest.py 第 849 行为 rig_ready，第 903–908 行定义 quality_ready，未接入几何评分。layer_quality.py 已有重叠与重复检查 |
| Python 服务契约 | 枚举 api_server.py 的全部 @app 路由，与 Go generations/settings/tasks 路由比较，确认缺少相应作品管理、设置与任务恢复契约 |
| 测试入口 | CI Python job 缺业务测试步骤，前端 job 仅类型检查和构建等检查，总测试脚本实际只运行 Go |
| 训练可信性 | train.py:124 drop_last=True，dataset.py:85 裁剪标签，export.py:104–109 回读失败后继续成功退出 |
| 最低版本 | start.py 接受 Python 3.9、Node 18、Go 1.21，install.py 接受 Python 3.11、Node 18、Go 1.21。go.mod 要求 1.26.0，当前 Next 包要求 Node >=20.9.0 |
| 桌面就绪 | desktop/src/lib.rs 的 is_backend_online 与 wait_for_backend 只检查 TCP 连接 |
| 部分完成状态 | workbench-context.tsx 的 completeGeneration 第 474 行统一结束全部步骤 |
| Qwen 能力边界 | Go Ollama 消息结构仅 role/content，默认模型配置为 llama3.1。主线程提供的当前使用情况为 Ollama qwen2.5:3b 聊天，结构化规划与视觉闭环尚缺 |

初始核验形成 AUD-001 至 AUD-011，训练问题拆为 AUD-008-A、AUD-008-B、AUD-008-C。当前 AUD-001 与 AUD-008-A/B/C 已实现修复并有对应回归，其余保留待实施状态。

## 主线程已完成 · 测试与环境取证

| 检查 | 执行方式 | 已知结果 | 后续状态 |
|---|---|---|---|
| 前端 TS 直接运行 | node --test --experimental-strip-types | 3 个 TS 文件因无后缀模块解析失败，安全脚本 4 项通过 | 已识别入口问题 |
| 前端 TS 编译后单测 | tsc 以 CommonJS、ES2022 编译到 TEMP，再 node --test | 24 项通过，0 失败，0 跳过 | 该范围已通过，统一入口待建设 |
| 前端安全脚本 | 主线程前端安全用例 | 4 项通过 | 该范围已通过 |
| 全项目类型检查 | node node_modules/typescript/bin/tsc --noEmit --incremental false | 退出码 0 | 该范围已通过 |
| Go 全套首跑 | api 下 go test ./... | x/net/idna、x/sys/windows 依赖编译缺符号，config 包通过 | 需区分环境与源码原因 |
| Go 缓存完整性 | go mod verify | x/crypto v0.58.0 与 x/text v0.43.0 解包目录被修改 | 原缓存可信性存在问题 |
| Go 隔离缓存复测 | TEMP 独立 GOMODCACHE 后执行 go test ./... | 退出 0，main/config/handlers/services 通过，models/webui 无测试 | 已通过该范围 |

前端“编译后”指将 TS 测试编译为 JavaScript 后运行。此次记录未将其扩展为生产构建或端到端验证。以上命令与结果由主线程提供，本轮文档执行未重新运行这些测试。

## 历史验证 · 上一轮 u 序列

| 项目 | 已有证据 | 结论与剩余事项 |
|---|---|---|
| new_u | 已有完成记录，来源为主线程上下文 | 已完成范围需沿用原日志和产物关联 |
| new_b | 已有完成记录，来源为主线程上下文 | 已完成范围需沿用原日志和产物关联 |
| old_u | 仅到 START | 待完成，不能记为成功、失败或完整执行 |
| old_u 后续项 | 当前未提供执行证据 | 待核对计划、日志与产物，待完成 |

初始历史表的日志定位已补齐，见本节末尾的绝对路径及 PROJECT_CURRENT_STATE.md 历史产物状态。new_u/new_b 已完成，old_u 及其后续仍待补证。

## 已完成 · 文档交付

- PROJECT_ISSUES.md 记录问题优先级、源码函数与行号、待执行复现、预期与当前行为、根因、修复、验收及证据等级。
- UNIMPLEMENTED_FEATURES.md 按九个字段逐项描述缺失能力，列明当前聊天能力、规划与视觉缺口。
- IMPLEMENTATION_ROADMAP.md 组织四阶段依赖、交付门禁与回归范围。
- EXECUTION_LOG.md 区分本轮静态核验、主线程实测和历史执行记录。

## 2026-12-12 · 第一组修复与回归

| 修改 | 结果 |
|---|---|
| `api/services/python_bridge.go` 的 `CreatePSDPlan` | Creator 返回 `success=false`、缺少路径、路径不存在或空文件时抛出错误。成功路径必须存在且非空。未改变真实 PSD 创建器及前端契约。 |
| PSD bridge 边界故障注入 | TEMP 脚本覆盖失败、失败缺键、成功无文件、成功空文件、成功有效文件 5/5 通过。注入的是替代 Creator，证明跨语言边界条件，不等同 Photoshop/Cubism 宿主验收。 |
| `training/train.py` DataLoader | `drop_last=False`，避免小数据集零批次。两样本切分后真实 CPU 前向、反向和 optimizer.step 1/1，参数发生变化。 |
| 分层评分 selftest | 9/9 场景通过。 |
| 训练 self-test | CPU logits `(2, 9, 64, 64)`，前向/反向通过。 |
| Go 回归 | 隔离 `GOMODCACHE` 下 `go test ./...` 全部通过：live2d-api、config、handlers、services，models/webui 无测试。原缓存损坏不影响隔离缓存结果。 |
| Git 状态 | 未提交、未推送。已有未提交文件与本轮修改共同存在。 |

## 2026-12-12 · 最终复跑与文档同步

以下结果由主线程提供，文档子任务未重复运行模型测试。

| 入口 | 最终结果 |
|---|---|
| `python -B "$env:TEMP\audit_psd_bridge.py"` | 5/5，success/path/file/size 边界通过 |
| `python -B "$env:TEMP\audit_training_small.py"` | 真实 CPU steps=1、parameters_changed=True |
| `python -B tools/score_layering.py --selftest` | 9/9 |
| TEMP/audit008_regression.py | 四组最终通过，含业务 run 逐类 mask 一致性，合法类别/翻转/9与255拒绝/缩放前验证，ORT 异常传播，CLI 失败 exit 1，保留 sentinel，新增失败不产生 model.json 断言通过 |
| 真实 ONNX/ORT | 导出与推理通过，model.json 在 ORT 成功后发布。后续 TEMP 回归四组通过，load_manifest + core.custom_model.runner.run 真实加载 ONNX，固定随机32×32图逐类bool mask与PyTorch ArgmaxExport完全一致。完整训练数据质量、mIoU、真实角色图质量仍待测 |
| 训练完整冒烟 | `python -B -m training.smoke_test` 退出 0，6 张合成图、CPU 2 epoch、真实 ONNX 导出、manifest 加载及业务掩码推理完成。val_mIoU=0.0352，输出仅 clothes_top，该测试证明调用链连通，训练质量不达可用标准。 |
| 训练 self-test | CPU logits `(2, 9, 64, 64)`，前向/反向再次通过 |
| Go 隔离缓存全套 | 主线程再次复跑退出 0 |
| TS 编译后与安全 | 三文件 24/24，安全 4/4，无跳过 |
| `tsc --noEmit --incremental false` | 最终退出 0 |
| 官方 Core 既有模型复验 | new_u/new_b 一致性、加载、idle 60 帧、physics 90 帧均通过。每组 31 条 idle 曲线变化，25 条物理链满足移动、滞后和回稳。两组各中性及 ParamAngleX ±30 三姿态渲染成功，像素摘要随姿态变化。原始结果见 `实测产物/20261212-audit/rig_runtime_audit.json`。主线程回读 +30 PNG 时观察到头颈条带裂缝或重叠，视觉质量仍未通过。 |
| `git diff --check` | 主线程退出 0 |

PSD 子任务初次实测两份 1024×1536、41 层，真实生成与 psd-tools 回读层名、层序、RGBA/alpha 逐层精确，roundtrip 通过。产物为 `F:\前沿虚拟偶像\实测产物\20261212-audit\{new_u,new_b}\character.psd`，根指标为 `F:\前沿虚拟偶像\实测产物\20261212-audit\psd_audit_metrics.json`。与已有 preview 的原 RGBA MAE 为 43.9/43.8。后续主线程确认 composite alpha 全 opaque、背景 RGB 黑，白底对 manifest RGB MAE 约175，登记 AUD-013 P1 待修复。逐层 RGBA 精确与合成透明度分别验收。两份产物共享同一角色输入，库合成/缓存及宿主根因待核对。

文档整理更新 CURRENT_STATE、PROJECT_ISSUES、EXECUTION_LOG、UNIMPLEMENTED_FEATURES、IMPLEMENTATION_ROADMAP 与阶段报告，CHANGELOG 未发布段新增两项。新增根 AGENTS.md，创建 training 六目录并在根 .gitignore 忽略私有内容。路线按第一阶段修复现有能力(P0/P1)、第二阶段补全缺失功能、第三阶段技术升级、第四阶段产品化迁移，保留任务依赖和验收。新增 AUD-012 仅有播放器源码证据，运行复现待执行。安装与真实下载问题沿用 AUD-009/010、AUD-002 的证据边界。

## 变更、风险与回滚记录

修改日期、分支和提交基线沿用顶部记录。以下源码改动由主线程与训练子任务实施，文档子任务负责同步。回滚仅作为人工恢复说明，本轮未执行回滚。

| 修改文件 | 问题 ID / 目的 | 已知风险 | 人工回滚方式 |
|---|---|---|---|
| api/services/python_bridge.go | AUD-001，success/path/file/size 检查 | 旧调用若依赖虚假路径成功会收到错误，真实宿主另验 | 先逐 hunk 核对并发差异，仅反向本轮契约检查，会重新暴露虚假成功缺陷 |
| training/train.py | AUD-008-A，drop_last=False | 真实数据训练质量仍待测 | 仅人工反向本轮 DataLoader hunk。将 False 改回 True 是反向补丁示例，会恢复少样本零步缺陷 |
| training/dataset.py | AUD-008-B，缩放前拒绝非法标签 | 既有含255数据会失败，当前无ignore契约 | 仅反向标签检查与clip替换 hunk，会恢复非法标签污染 |
| training/export.py | AUD-008-C，ORT失败传播、成功后写清单 | 导出失败仍可能留下未验收 ONNX，完整产物事务待后续评估 | 人工反向异常处理和清单写入时点 hunk，会恢复成功误报风险 |
| .gitignore | 六目录私有数据隔离 | 已跟踪文件不受ignore影响，空目录不进入Git | 仅反向新增六条 training 规则，保留其它忽略项与目录数据，恢复后需防私有数据入库 |
| AGENTS.md | 长期研发规则 | 规则需随证据与用户约束维护 | 人工审阅后只撤销本轮规则内容，保留并发补充 |
| docs/audit/PROJECT_CURRENT_STATE.md、PROJECT_ISSUES.md | 状态、AUD-001/008/012/013 | 后续源码与指标变化需同步 | 按新增证据条目逐段反向，保留并发测试回填 |
| docs/audit/EXECUTION_LOG.md、PHASE_1_REPORT.md | 命令、阶段边界与风险 | 主线程新结果需持续补齐 | 逐段撤销本轮记录，保留原日志和并发条目 |
| docs/audit/IMPLEMENTATION_ROADMAP.md、UNIMPLEMENTED_FEATURES.md | 四阶段、范围、算法/技术/硬件/难度 | 候选范围与难度为工程计划，需实施时调查 | 人工反向本轮表格改动，保留已完成事实 |
| AUD-013 / core/psd/creator.py | P1 merged alpha 回读差异修复，新增 `psd._merged_alpha = True` 一行 | psd-tools 1.21.0 私有 API 兼容风险；Photoshop/Cubism 宿主仍待测 | 人工仅反向该新增行并重新跑 PSD roundtrip。反向会恢复旧行为，本轮未回滚 |
| training 六个实际目录 | 数据/标注/实验/评价/权重/报告 | 目录可能被并发任务填入私有内容 | 回滚前逐目录检查，仅人工处理确认为空的本轮目录，保留所有数据 |

回滚前保存当前差异并识别旧修改、并发修改与本轮 hunk。禁止使用 git reset 等硬覆盖方式替代人工反向补丁。每个反向补丁都应重新运行相关回归并更新问题状态。

## 待执行

| 项目 | 当前状态 |
|---|---|
| AUD-001、AUD-008-A/B/C | 已修复并完成对应边界回归，真实宿主及业务完整闭环保留独立验收 |
| AUD-002 至 AUD-007、AUD-009 至 AUD-011 | 待实施 |
| 安装、下载、播放器补充问题 | 见 PROJECT_ISSUES.md，源码证据与运行验证逐项记录 |
| 几何质量与真实产物回读 | 两份 PSD 已逐层回读，Core 三姿态已渲染。+30 头颈存在可见条带裂缝或重叠，几何质量未通过，关联 AUD-005。 |
| Go 隔离缓存最终结果 | 已退出 0 |
| old_u 及后续验证 | 待完成与补证 |
| 学习重建、Qwen 规划与视觉接入 | 待方案实施与本机验证 |

首次文档整理写入四份审计记录，随后主线程修复 AUD-001 与 AUD-008-A，并补入本节实测。未提交或推送。历史验证日志路径为 `C:\Users\Administrator\AppData\Local\Temp\seam_fringe2\verify\u\verify_log.txt`，new_u/new_b 为已完成范围，old_u 后续仍缺结果。文档使用源代码与运行记录。

## 2026-12-13 · AUD-014 自定义分层模型接入层三缺陷修复（子代理执行）

| 项目 | 结果 |
|---|---|
| 环境 | Python 3.14.7、pytest 9.1.1、numpy 2.5.5，Windows，仓库根目录运行，未安装新依赖 |
| 复现方式 | 合成 ndarray/PIL 输入直接调用 preprocess/postprocess_segmentation/validate_manifest/_segment_custom（monkeypatch），未加载任何 ONNX 权重 |
| 缺陷核实 | 三项全部属实。修复前实测：C=1 清单 preprocess 输出 shape=(1,3,8,8)；masks labels {'abc':'face'} 通过 validate_manifest；labels {'5':'ghost'} 越界被静默 continue；_segment_custom 全未知部件名返回 {} 不报错 |
| 改动文件 | core/custom_model/runner.py（preprocess C=1 mean/std 裁至 1 通道；masks 越界/负索引抛 ValueError）、core/custom_model/manifest.py（validate_manifest 新增 masks labels 校验）、core/segment_engine/semantic.py（_segment_custom 过滤后空结果抛 ModelUnavailable） |
| 新增测试 | core/custom_model/test_custom_model_contract.py（10 项）、core/segment_engine/test_segment_custom.py（4 项），布局沿用 core/psd/test_edited_psd.py 的 pytest 就近风格 |
| 命令与退出码 | python -m pytest core/custom_model/test_custom_model_contract.py core/segment_engine/test_segment_custom.py -v → 14 passed，退出码 0；python -m pytest core -q → 16 passed，退出码 0 |
| 保留归属 | runner.py 的 git 状态仅为行尾差异，semantic.py 既有未提交 diff（orphan_assign/underlay 透传）未触碰；api/ Go 桥与缺权重/推理失败回退策略未改动 |
| 待验证 | 真实权重端到端（本机无权重）、宿主 workflow 失败传播表现 |

## 2026-12-19 · Round 3 分层净化、紧凑变形器、合规口内层与真人活动范围（分支 dev/20261219）

| 项目 | 结果 |
|---|---|
| 环境 | Linux x86_64、`.venv-verify/` Python 3.12.16（pytest 9.2.0、numpy 2.5.5、opencv-python-headless 5.1.0、psd-tools 1.28.0）、系统 Playwright + Chromium；无 GPU、`live2d-py`、Cubism Core、`models/custom` 权重或 Go 1.26.0（容器为 1.24.3） |
| 改动文件 | `core/segment_engine/semantic.py`（形态学剥离贴近肢体的 2px 细描边归还 `arms`/`hands`/`legs`，消除裙侧/裙下悬空棕丝）、`core/segment_engine/amodal.py`（`_prefer_interior_known` 向内腐蚀 1–2px 去除抗锯齿白/褐晕并过滤深色部件的极亮离群种子）、`core/segment_engine/composer.py`（`_synthesize_eyelid` 纯肤色底 + 单条闭合睫毛弧线；`_synthesize_mouth_cavity` 闭合微笑线合成 D 形暖酒红腔体 + 象牙白上牙 + 珊瑚粉舌头 + 柔和唇边，`rest_opacity=0.0`）、`live2d_builder/blendshapes/parameters.py`（`ParamBodyAngleX/Y` ±15°、`ParamBodyAngleZ` ±20°、`ParamArmLA/RA` ±160°、`ParamArmLB/RB` ±135°、`ParamLegLA/RA` ±90°、`ParamLegLB/RB` ±120°）、`live2d_builder/bones/deformers.py`（`get_bone_positions` 保护主骨骼不被 `sock_*`/`boot_*`/`cuff_*`/`hand_*` 等次级层质心覆盖，修复膝枢轴误落脚踝）、`live2d_builder/pipeline.py`（新增 `_anatomical_joint_positions` 按图层包围盒推导肩/肘/髋/膝/踝解剖学枢轴，仍由 manifest 显式肘点优先覆盖）、`live2d_builder/exporter/moc3_pipeline.py`（新增 `_tight_rest_rect` 消除 `ParamBodyAngleZ` 弧线造成的 4×–32× 虚胖；`MOUTH_OPEN_STRETCH=0.25`；`_eye_deform` 锚定 0.62 高度与闭合睫毛弧对齐；`_mouth_cavity_deform` + `_profile_grids` 在 `open=0` 保留满幅静止框、`0.08..1.0` 展开；`_opacity_keyforms` 支持 `mouth_cavity` `(0.0,0.12,1.0)->(0.0,1.0,1.0)` 淡入；**修复 `with_body_follow` 漏传 `opacity=shape.opacity` 导致侧倾时腮红/眼泪/口内闪现**；`ELBOW_BEND_MAX_DEGREES=135.0` 并收窄 `_elbow_bend_deform` 过渡带为 `max(8.0, span*0.14)` 支持刚性 90° 内弯）、`live2d_builder/motion/motion3.py`（升级 `wave`/`walk`/`dance`，新增循环 `cheer`/`flex_90`）、`live2d_builder/test_layering_rigging_fixes.py`（新增 5 项 Round 3 回归测试） |
| 测试命令与退出码 | `.venv-verify/bin/python -B -m pytest -q live2d_builder/ core/psd/test_edited_psd.py core/custom_model/test_custom_model_contract.py core/segment_engine/test_segment_custom.py core/segment_engine/test_api_segment_gate.py scripts/test_build_desktop_bundle_prune.py scripts/test_check_desktop_web.py` → 退出 0，`67 passed, 4 subtests passed`；`.venv-verify/bin/python -B tools/score_layering.py --selftest` → 退出 0，9/9 通过 |
| 实跑产物（`clean_demo_v5`，输入 `clean_live2d_demo_char_1797653846531.jpg`，832×1248） | 41 层（含 `mouth_cavity`、`eyelid_left/right`、`cheek`、`tear_left/right`），`arm_L` 肘缝 `passed`（`overlap=10px`），`clothes_bottom` 范围由 `y=530..1002` 收敛至 `y=531..764`；`model3.json` / `physics3.json` / 28 表情校验通过；42 网格 / 25 变形器（18 warp + 7 rotation）/ `UNBOUND=[]`；9 组真实动作 / 108 条曲线（`idle`/`nod`/`look`/`talk`/`wave`/`walk`/`cheer`/`flex_90`/`dance`）；PSD `character.psd` `8,182,846 B`、`layers=41`、`top_alpha_zero=True`；`bindings_recompile` 产出 `307,840 B` `.moc3`（`success=True`，`runtime_ready=False`，因缺 `live2d-py`） |
| 变形器收紧实测（v3 → v4/v5，相对成员+合法子孙静止包围盒面积比） | `BrowMove_L`: `31.26× → 1.50×`；`BrowMove_R`: `32.52× → 1.49×`；`HeadRig`: `14.91× → 1.17×`；`MouthOpen`: `10.60× → 1.49×`；`MouthCavity`: 满幅静止框 `29.1×19.04`（`1.25×` 级）；`ShoulderLift_L/R`: `10.00×/10.30× → 1.25×/1.25×`；`EyeBlink_L/R`: `9.21×/9.38× → 1.25×/1.25×`；`BodySway`: `7.82× → 1.17×`；`SkirtHemSway`: `4.36× → 1.25×`；`ElbowBend_L/R`: `2.69× → 1.73×/1.60×` |
| 解剖学关节点实测 | `ArmRotation_L=[517.0, 457.7]`、`ArmRotation_R=[315.0, 456.5]`、`LegRotation_L=[469.0, 759.8]`、`LegLowerRotation_L=[467.5, 883.5]`（原脚踝 `1118.3`）、`LegRotation_R=[361.0, 755.0]`、`LegLowerRotation_R=[363.0, 880.5]` |
| 浏览器实时演示回读 | `live2d_demo_preview.html`（`1,004,180 B`，修复 demo `sampleWarpGrid` 越界夹取为与 Cubism Core 5.0.0 一致的线性外推，消除 `dance` 竖直裁切墙）；Playwright Chromium 截图 `demo_v5_contact_sheet.png`、`demo_v5_full_ui.png`、`demo_v5_face_def_zoom.png`，`CONSOLE/PAGE ERRORS: []`。人工目视确认：单弧闭眼、D 形口内（腔体/上牙/舌头）、`cheer` ±144° 高举、`flex_90` 90° 刚性内弯、`dance` 屈膝且无裁切墙、无裙边悬空棕丝、紧致变形器与红点枢轴准确 |
| 证据等级与剩余边界 | 代码与 Linux 产物/浏览器回读为 A；完整宿主（Windows `live2d-py`/Cubism Core 5.0.0/VTube Studio）、Go 1.26 测试与复杂服饰自研权重仍为 B/C（未验证）：白底 `semantic_hsv_fallback` 下短袖仍随 `clothes_top` 固定，±145° 高举时上臂与袖口略有分离；`ParamMouthForm` 微笑弧在大张口时会轻微擦到上牙上缘；`dance` 大幅抬腿未做裙摆动态碰撞避让 |

## 2026-12-19 · 分支合并、交互缺陷与依赖漏洞修复（主线程执行）

| 项目 | 结果 |
|---|---|
| Git 合并 | 基线 `ece0fb2`；`git checkout main && git merge --ff-only trae/agent-xL2pzO` → Already up to date。`git fetch --all --prune` 后远端仅 `origin/main`，与本地一致；未提交、未推送。 |
| 环境 | Linux、Python 3.14.8、Node 24.1.0、Go 1.25.1、psd-tools 1.18.0。安装 web 依赖（npm ci）及最小 Python 依赖后启动 Go :8080 与 Next dev :3000。 |
| 初始失败 | Go `TestExportEditedPSDRealRoundtrip` 与 Python `test_edited_psd_roundtrip` 失败：`composite()` 返回 RGB / alpha 255。定位为 psd-tools 1.18 新行为：`new()` 的 `_background_color` 输出不透明底，且不再识别私有 `_merged_alpha`。 |
| AUD-015 修复与验收 | `core/psd/creator.py` 清空 `_background_color` 并写入 `SAVING_MERGED_TRANSPARENCY` 空标记，保留旧属性。`python3 -m pytest -q core/psd/test_edited_psd.py` → 2 passed，退出 0；`go test ./services -run TestExportEditedPSDRealRoundtrip` → PASS，退出 0。 |
| INT-001~004 浏览器实测 | Playwright 浏览器 1280×633 实测：修复前菜单下拉被 header 裁剪、404 触发错误横幅、「去写提示词」焦点不变、「设定/面板」可见无效果；修复后菜单可见且文件菜单 6 项可点击、错误横幅消失、焦点落到 `#prompt-input`、抽屉按钮隐藏。 |
| INT-005 修复与验收 | `web/pages/chat.tsx` 欢迎消息 `timestamp` 改为 `''`；修复前控制台 10 条 hydration error，修复后 0 error/warning，发送消息 `POST /api/chat/stream` 200 并显示离线兜底回复；`node --test lib/chat-page.test.mjs` → 8 passed，退出 0。 |
| INT-006 实施 | `web/pages/health.tsx` 剪贴板失败回退 textarea + execCommand，并显示可见失败提示；未在具备剪贴板权限的浏览器复测新提示分支。 |
| SEC-001 修复与验收 | `web/package.json` 新增 overrides `semver: ^7.8.6`，`npm install` 后 `npm ls semver --omit=dev` → 7.8.6；`npm audit --omit=dev --json --registry=https://registry.npmjs.org` → 0 vulnerabilities，退出 0。默认镜像 npm audit 返回 404 NOT_IMPLEMENTED，属镜像能力限制；dev 期 picomatch 告警保留。 |
| 全量回归命令与退出码 | `go test ./...` → 0（4 包 ok）；`go vet ./...` → 0；Python 6 个业务测试文件 → 50 passed, 4 subtests，退出 0；TS 编译后 `node --test .ci-tests/lib/*.test.js` → 58 passed，退出 0；`npx tsc --noEmit` → 0；`npm run build` → 0；`git diff --check` → 0。 |
| 浏览器巡检边界 | `/` `/characters` `/models` `/settings` `/help` `/tasks` `/resources` `/voice` `/pet` `/chat` `/health` 已巡检；未点击真实出图/连接测试、大模型下载与外部邮件，避免副作用。麦克风、浏览器剪贴板权限、Tauri 宿主接口属环境限制。 |
| 工作树归属 | 修改文件：`core/psd/creator.py`、`web/components/workbench/{MenuBar,Toolbar,Workbench,stages/GenerateStage}.tsx`、`web/lib/{api-client,api-client-generation.test}.ts`、`web/lib/chat-page.test.mjs`、`web/pages/{chat,health}.tsx`、`web/package{,-lock}.json`、`docs/audit/*`。`web/next-env.d.ts` 的 dev 生成改动已还原。 |
