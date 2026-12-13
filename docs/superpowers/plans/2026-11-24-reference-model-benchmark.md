# 参考模型全链路基准实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 对本地“大肥鱼”参考模型与项目当前样例建立可复现的结构审计和共同运行探针，产出可追溯的差距报告。

**Architecture:** 基准工具只读解析两套现有模型文件，将静态结构事实、绑定/局部响应探针结果、在线教程灵感、限制与差异写入临时目录中的 JSON/Markdown 报告。参数效应先验证绑定证据或受控局部响应和负对照；证据不足标记 BLOCKED，不改模型或 rigging 算法。

**Tech Stack:** Python 3.14、项目既有 Live2D runtime/probe、JSON、pytest；报告保存在 `%TEMP%\live2d_reference_benchmark`，不纳入仓库。

---

## 文件职责

- `F:\前沿虚拟偶像\drivers\live2d_runtime\moc3_motion_probe.py`：既有动作探针；只在确有缺少的可复用能力时做最小扩展，避免修改现有行为。
- `F:\前沿虚拟偶像\tools\rig_acceptance.py`：既有模型 L0-L3 验收器；用于项目样例的技术门槛复核，不作为视觉质量总分。
- `F:\前沿虚拟偶像\tests\unit\` 与 `tests\integration\`：新增测试只覆盖基准脚本新增的确定性解析/输出契约或已改探针行为。
- `F:\前沿虚拟偶像\scripts\reference_model_benchmark.py`：若现有工具无法组合静态证据，创建单一只读协调脚本；输出结构化审计 JSON，不复制模型资产。
- `%TEMP%\live2d_reference_benchmark\benchmark.json`、`benchmark.md`、`evidence\`：本机结果与截图/探针日志，不写入参考模型路径，不提交。
- 在线资料清单：报告中记录 Live2D 官方教程及少量可核验创作者视频链接；仅提炼方法，不下载其模型/素材。

## Task 1: 核对工作区和运行环境

**Files:** 无

- [ ] **Step 1: 记录分支、未提交变更及参考/样例路径**

Run: `git status --short; git branch --show-current; Test-Path 'F:\DeepSeek免费公皮\DeepSeek\大肥鱼.model3.json'; Test-Path 'F:\前沿虚拟偶像\output\moc3v2_baseline\rigged_1794726996\generated_character.model3.json'`

Expected: 保留当前未提交改动；两个 model3 路径均存在；不得 stash/reset/checkout 或覆盖用户修改。

- [ ] **Step 2: 记录 Python、SDK 与验收工具依赖版本**

Run: `python --version; python -c "import live2d, pygame; print('live2d', getattr(live2d, '__version__', 'unknown')); print('pygame', pygame.version.ver)"`

Expected: 保存实际版本；依赖不可导入时只记录阻塞原因，不安装或改动全局环境。

## Task 2: 采集静态结构事实

**Files:**
- Read: `F:\DeepSeek免费公皮\DeepSeek\大肥鱼.model3.json`
- Read: `F:\DeepSeek免费公皮\DeepSeek\大肥鱼.cdi3.json`
- Read: `F:\DeepSeek免费公皮\DeepSeek\大肥鱼.physics3.json`
- Read: `F:\DeepSeek免费公皮\DeepSeek\大肥鱼.vtube.json`
- Read: `F:\DeepSeek免费公皮\DeepSeek\Animation\*.motion3.json`
- Read: `F:\DeepSeek免费公皮\DeepSeek\Exp3\*.exp3.json`
- Read: `F:\前沿虚拟偶像\output\moc3v2_baseline\rigged_1794726996\generated_character.model3.json`
- Read: `F:\前沿虚拟偶像\output\moc3v2_baseline\rigged_1794726996\generated_character.bindings.json`
- Read: 项目样例 physics、idle motion、build metadata、PSD/mesh metadata（若存在）

- [ ] **Step 1: 运行只读 JSON 盘点**

Run a Python one-off from the repository root that parses both model manifests and all referenced JSON files. Record references and missing files; unique parameter counts and ranges; action/expression counts and curve target coverage; physics setting/input/output counts and target IDs; tracking source-to-target mappings; project bindings mesh/vertex/triangle/UV/page counts. For each metric, include source path and JSON field. Do not copy any reference asset.

Expected: 对模型清单的所有可解析 JSON 资源形成来源索引；非 JSON proprietary resources 记录为不可静态解析，不猜测。

- [ ] **Step 4: 核对静态盘点交叉一致性**

Run: compare manifest references against filesystem existence and compare each reported count against a second independent count derived directly from the parsed arrays.

Expected: 不一致项记录为 FAIL/疑点，不静默修正；参考模型与项目模型分别记录，不混并同名参数。

- [ ] **Step 5: 收集在线视频技法参考**

至少记录官方身体动作/变形器教程、官方脸部 XY 教程，以及一项可核验的创作者头部 XYZ 或身体 XYZ 动画视频。优先选择直接展示 Live2D 模型运动过程的教程/展示画面，提炼多角度转头、部件视差、身体重心、发片/衣物物理和动作过渡观察点。对每项保存标题、发布者、原始链接、访问日期和可观察技法；无法核验的片段标注不可验证，不下载视频或模型资产。

Expected: 视频作为设计灵感和评估维度，绝不作为样例效果的量化证明。

## Task 3: 运行时能力与共同探针

**Files:**
- Read: `F:\前沿虚拟偶像\drivers\live2d_runtime\native.py`
- Read: `F:\前沿虚拟偶像\drivers\live2d_runtime\moc3_motion_probe.py`
- Read: `F:\前沿虚拟偶像\tests\integration\test_moc3_motion_acceptance.py`
- Output: `%TEMP%\live2d_reference_benchmark\evidence\`

- [ ] **Step 1: 先单独尝试参考模型只读加载**

Run existing runtime load/verify entry point against `F:\DeepSeek免费公皮\DeepSeek\大肥鱼.model3.json`, with all generated outputs directed to `%TEMP%\live2d_reference_benchmark\evidence\reference`.

Expected: 仅当加载成功且未向模型目录写文件时继续运行参考探针；若被 runtime/core 版本、配置或路径阻塞，记录完整错误并将运行探针标为 BLOCKED。

- [ ] **Step 2: 对项目样例复跑结构门槛**

Run: `python -m tools.rig_acceptance --manifest "F:\前沿虚拟偶像\output\moc3v2_baseline\rigged_1794726996\generated_character.model3.json" --levels L0,L1,L2 --out "$env:TEMP\live2d_reference_benchmark\evidence\project_l0_l2.json"`

Expected: 保存各级结果；其状态不得替代后续运动探针或视觉审阅结论。

- [ ] **Step 3: 构造可信的共有参数采样**

在每个模型上，先检查候选参数到 keyform、deformer 或 drawable 顶点/opacity 的绑定。运行时如不暴露关联，可对候选参数和默认姿态渲染，并至少包含静止/无关参数负对照；变化必须出现在与候选部位相符的局部区域，不能只用整图像素散列或 SDK 参数读回证明有效。没有可审计绑定或受控局部响应时，该参数标为 BLOCKED，不继续宣称运动效果有效。仅对两模型语义映射可信且都通过此门槛的参数，使用各自范围归一化采样 `-1, 0, +1` 并比较；其余记为 NOT_COMPARABLE。

Expected: 探针结果包含绑定证据或受控区域响应证据、默认/候选和负对照截图、参数读回、实际模型局部状态及错误；不得只以整图变化作为通过条件。不修改 model3/physics/motion；不向参考模型目录写出任何结果。

- [ ] **Step 4: 运行固定时长 idle 探针**

Run each supported idle motion for 6 seconds at the same runtime step rate supported by the probe. Save parameter traces, completion/loop state and representative frames in the evidence directory. If the reference runtime motion schema cannot be loaded by the existing probe, record BLOCKED rather than rewriting the reference motion.

Expected: 输出可追溯的原始轨迹和探针元数据；不同曲线周期/语义差异保留为限制，不以曲线长度直接评分。

## Task 4: 形成与复核差距报告

**Files:**
- Create: `%TEMP%\live2d_reference_benchmark\benchmark.json`
- Create: `%TEMP%\live2d_reference_benchmark\benchmark.md`

- [ ] **Step 1: 汇总事实、探针、限制和差距优先级**

JSON keys: `schema_version`, `created_at`, `environment`, `models`, `static_audit`, `runtime_probes`, `gaps`, `limitations`. Each observation includes `status`, `source`, `field_or_command`, `value`, and `notes`. Gap items include `impact`, `evidence_confidence`, and `next_action`; no aggregate quality score.

Include `inspiration_sources` entries with `title`, `publisher`, `url`, `accessed_at`, `transferable_observation`, and `evidence_limit`.

Expected: 所有重要数字都能回溯到源路径/字段或命令输出；无法比较的项目使用 BLOCKED/NOT_COMPARABLE。

- [ ] **Step 2: 复核验收条件与文件保护**

Run: parse `benchmark.json`; assert required top-level keys/status vocabulary and all source paths exist or carry a documented unavailable reason; inspect `git status --short` and verify reference files’ modification timestamps remain unchanged.

Expected: 基准报告完整；项目和参考模型无被本轮意外修改；主工作区原有更改仍在。

- [ ] **Step 3: 对比结论交付**

Summarize measured evidence, blockers, and highest-priority deficiencies. Do not begin rigging implementation in this benchmark plan; present the first proposed improvement slice for user confirmation.

Expected: 用户可基于报告确认下一阶段改造目标。
