# 审计执行日志

## 2027-01-03 · README 去术语化改写（用户指令：“再删去大量的专业名词，删去冗杂的部分”）

- **任务与范围**：在上一轮精简（566 行 / 61,976 B）基础上继续按用户要求降低阅读门槛，只改 `README.md`（中文主文档）与 `docs/audit/` 台账，未改任何源码、CI、图片资产。基线为 `main` `4444efe`。
- **改写幅度**：**566 行 / 61,976 B → 388 行 / 28,256 B**（行数再减 **31.4%**，字节再减 **54.4%**；相对最初 1,110 行 / 119,010 B 累计减少 **65% 行数、76% 字节**）。
- **具体做法（可核查）**：
  1. **术语白话化**：`Amodal 补全` → “把被挡住的部位补出来”；`XPBD` → “头发衣摆的摆动计算”；`C-ABI v2 / 16 个导出函数` 函数清单表 → 一句“对外 16 个函数（9 个管网格、7 个管边界）”；`Laplacian 松弛 / 红绿劈分 / 拓扑` → “让点分布均匀的平滑 / 不产生破洞的细分”；`枢轴` → “头部中心点”；`fail-closed` → “没通过就明确标记为半成品”；`warn-only` → “只提示不拦截”。最终 `grep` 检查 `拓扑|枢轴|Amodal|fail-closed|XPBD|Laplacian|Delaunay|BlendShapes|FFD` 在正文中 **0 命中**（仅保留 Clipper2 / ONNX / ISNet 等作为“第三方组件名”在折叠区与许可表中出现，属必要专名）。
  2. **删除冗杂内容**：整块删除 §3.3 融合基准的逐用例 4×3 距离明细与召回率小数（改为“平均偏差 2.730 → 0.937 → 0.880、最大偏差 50–89 px → 7–10 px”两条结论 + 一句代价说明）；删除 §3.4 的 C++ vs Qhull 逐项耗时、Delaunay 对比、`FF-1` 依赖计数等工程内务细节；删除 §5.1 的 `layers.json` / `studio-graph.json` 字段清单与 Go 子进程通信细节；删除 §5.2 技术栈表中的版本号与构建开关；删除 §7.4 第三方许可表中的 8 行细颗粒条目（合并为 7 类）；删除全文 12 块 LaTeX 公式与 30 处行内公式，改为文字描述 + 折叠区保留 1 处阈值说明。
  3. **emoji 标记替换**：完成度原用 ✅/🟡/⚠️/❌，在部分终端与无彩色字体环境显示为方框，且不符合“文件中不加表情符号”的规范，统一改为纯文字 **已完成 / 待验证 / 实验 / 未做**（`grep -E '[\u2705\u26A0\u274C]'` 为 0 命中）。
  4. **保留项**：全部真实实测数字（13.8 s / 53 层 / 3.28 MB / 10.01 s / 5,259 点 6,989 面 / 0 翻面 / 6.2 ms 每帧 / 3,600 帧无失效 / 367 通过 3 跳过 / 366,720 B 实验 `.moc3` 等）、三条交付路线与完成度分级、四张核心实拍配图、逐字实跑过的 4 组命令（含 `mkdir -p` 与随机子目录说明）、桌宠两条路径的真实差别、五条默认关闭的隐私开关、许可与素材版权声明。
- **验证证据**：
  - 链接/锚点/图片/表格（`github-slugger` + 文件存在性 + 未转义竖线计数）：`badLocal=[]`、`badAnchor=[]`、`badImg=[]`、`badTables=[]`，行尾空格 0，无占位符残留。
  - GitHub 官方认证接口 `gh api -X POST markdown`（`mode=gfm`）渲染整份文件：**10 张表格**（`<table role="table">`）、**10 张图片**、**1 个 Mermaid 块**、数学组件 0、剥离代码块后正文残留 `$` 为 **0**。
  - Chrome headless 实测：Mermaid 客户端渲染 **1/1** 成功生成 `<svg>`；截图 `/tmp/shot_simple_top.png`、`/tmp/shot_simple_mid.png` 目视确认中文、表格、流程图排版正常，状态标记为文字而非方框。

## 2027-01-03 · 主分支 README 全面精简（用户最新指令）

- **任务与范围**：用户要求“现在将主分支的README的内容进行全面精简下”。只精简主分支中文主文档 `README.md`，`README.en.md` 保留为详细英文版（两文顶部已有双向链接，中文主 README 语言栏注明 `English（详细英文版）`），不改动任何业务源码与 CI。基线为 `main` `1be958c`。
- **精简幅度**：由 **1,110 行 / 119,010 B** 精简至 **566 行 / 61,976 B**（行数减少 **49.0%**，字节减少 **47.9%**）。保留：定位对比表与三条交付路线 A/B/C 及 A/B/C/D 证据分级；13 项核心功能矩阵（含证据等级与真实限制）；工作台实拍、`atelier_layering_showcase.png`、`atelier_mesh_overlay.png`、`atelier_talk_motion.gif`、`boundary_hybrid_benchmark.png` 核心实测配图（其余已入库配图保留在 `docs/assets/readme/` 不删，精简正文不再堆叠）；核心实测指标、融合边界基准、测试/CI 全绿基线；2 张 Mermaid（算法总链、端到端工作流与部署闸门）；7 个精选算法小节（12 块公式 + 30 行内公式，突出自研边界并明确区分成熟组件）；数据契约、5 层架构与 5 个默认 `false` 门控；三条下载路径、逐字实测可跑的 4 组命令、MOSS 免费/付费区分、FAQ、客观限制/路线图/贡献/许可声明。
- **线上 CI 与渲染闭环确认**：run `53328796782`（`5e910f4`）已整体 **success**（含 `Go API Build & Test` 修复项、`Python Checks (3.11/3.12)`、`Native Studio (Rust) Checks & Tests` 与 `Package Desktop Pet` 1m44s 全部 success；tag-only job 预期 skipped）。远端 `main` 首页 HTML 实测为 17 个 `js-display-math`、85 个 `js-inline-math`、`0` 个残留裸 `$`。
- **精简过程中新增的真实运行发现（已据此修正 README 表述，未改源码）**：
  1. **实验 `.moc3` 字节数**：磁盘实测 `Atelier.moc3` 为 **366,720 B**（`Atelier.model3.json` 为 16,819 B；草稿阶段曾出现 167,840 的误记，未写入仓库）。构建时 `cubism_runtime_ready: false` 的 `cubism_blocker` 原文是 `官方内核拒绝: 检查环境不可用: 未安装 live2d-py（执行: pip install live2d-py）`（环境缺探针，fail-closed 正确工作）。
  2. **§6.2 命令逐字实测**（venv `/tmp/venv-readme` + `PYTHONPATH=/workspace`，输出到 `/tmp/readme_cmd_verify`，日志 `/tmp/readme_cmd_verify/s*.log`）：① `studio_segment_52.py --image ... --output ... --mode auto --boundary-refine clipper --export-psd` exit 0（产物为 `atelier-courier.psd`、`layers.json`、`summary.json` 等，**不存在 `composite.png`**，用 `psd_tools.PSDImage.open(...).composite().save(...)` 生成输入 PNG 验证 exit 0）；② `studio_build_deploy.py build` exit 0（动作文件名形如 `Atelier_talk_00.motion3.json`）；③ Rust `--import-psd FILE OUT` **在 `OUT` 父目录不存在时 exit 1**（`No such file or directory at path ".../pygmalion-XXXX"`），先 `mkdir -p OUT` 后 exit 0，且输出落在 `pygmalion-XXXX` 随机子目录，后续 `--audit-25d` 与 `--render-motion` 用 `find` 定位 `layers.json` 后均 exit 0。
  3. **命令行桌宠包的真实性质**：`python -m core.workflow --input ... --deploy-desktop --output ...` 实测 exit 0，产物在 `<output>/pet_packages/live2d_pet/`。读 `pet_config.json` 与 `run_pet.py` 确认：它是 **pygame 贴图层桌宠脚本**（左键换表情、拖动移动、右键/ESC 退出），本次 `pet_config.json` 的 `layer_groups` 仅有 `body_static` 1 个纹理层（`generated_character.texture_00.png`），日志打印 `Loaded 1 layers, groups: ['body_static']`，动画靠整体摇摆/呼吸参数模拟，**不是驱动 `.moc3` 的网格模型桌宠**。`artifact_type="preparation_bundle"` 与 `deployment_blockers` 来自 `core/workflow.py:51` 的 `derive_deployment_status()`（判据为 `moc3.runtime_ready`、`rig_ready`、PSD 写出与层序问题），由 Python 工作流结果字典携带而非 CLI 末尾输出 JSON。README §2、§6.2、§6.4 已全部改为这一精确口径（原生悬浮桌宠标 A 推荐，CLI pygame 简化桌宠标 C）。
- **精简版验证证据**：
  - GitHub 官方认证接口 `gh api -X POST markdown` 渲染最终 `README.md`：`js-display-math` **12/12** 与源 TeX 多重集一致，`js-inline-math` **30/30** 一致，`highlight-source-mermaid` **2**，剥离 `code/pre/math-renderer` 后正文残留 `$` 为 **0**。中间曾因 `（$` 紧邻全角标点出现 7 个行内公式未识别（残留 14 个 `$`），已通过插入自然中文词隔开并逐一复验归零。GitHub 返回的 `<math-renderer>` 内部 TeX 经 KaTeX `throwOnError: true` + `strict` 统计：**0 错误、0 警告**。
  - 链接/锚点/表格/图片校验（`github-slugger` + 文件存在性 + 未转义竖线计数）：`badLocal=[]`、`badAnchor=[]`、`badImg=[]`、`badTables=[]`，行尾空格 0，`APPEND_HERE` 无残留。
  - Chrome headless（`/root/.cache/puppeteer/chrome/linux-160.0.8195.19/...`）加载本地 GitHub HTML + KaTeX 预览：Mermaid 客户端 `mermaid.min.js` 将 **2/2** `pre.mermaid` 渲染为 `<svg>`；截图 `/tmp/shot_condensed_top.png`、`/tmp/shot_condensed_s4.png` 目视检查通过。

## 2027-01-03（补充）· 线上 GitHub 真实数学解析器核验与兼容修复 + CI `go-build` 线上转绿确认

- **上一轮提交与推送实况**：首次 SEM 提交时收到用户「提交代码」指令，平台侧已自动将当时暂存内容提交为 `5e910f48344956550596ab17ced2a84fe63ef26f`（`feat: update workspace`，作者 `mw2wbyys6t-sudo`）至平台分支 `trae/agent-Iv3tTX` 并推送到远端同名分支（平台自动行为，非本 agent 推送）。本 agent 随后将本地 `main` 快进至该提交并执行普通非 force `git push origin main:main`（`7d99fd4..5e910f4`），未 force、未动其他远端分支。
- **线上文件可达性（A）**：`raw.githubusercontent.com` 上 `README.md`（119,010 B）、`README.en.md`（122,738 B）及 `docs/assets/readme/` 下 5 个配图文件全部 HTTP 200 且字节数与本地完全一致。
- **线上 CI 结果（回读 run `53328796782`）**：`Go API Build & Test` **success**（`requests cryptography` 修复线上生效）、`Python Checks (3.11)` **success**、`Python Checks (3.12)` **success**、`Native Studio (Rust) Checks & Tests` **success**；`Build Windows Pure-Native Installer` 与 `Create Release` 按规则在非 tag 推送下 `skipped`（预期行为）。初次回读时 `Package Desktop Pet` 仍在运行（运行前先等待 Python checks 完成，前置依赖安装耗时较长），其最终结果在本次修复提交后一并回读。
- **线上 GitHub 渲染深度核验发现的真实问题（本机 KaTeX 无法暴露）**：
  - 通过 GitHub 官方服务端渲染接口 `POST https://api.github.com/markdown`（`mode=gfm`）渲染整份 README，发现 GitHub 使用前端 `<math-renderer class="js-display-math">` / `js-inline-math` 组件而非服务端 `<math>`：
    1. 列表项内 **缩进单行 `$$...$$`** 有 6 个被当成 `js-inline-math` 而非 display math，且同段残留 `$$` 干扰后续 `$` 配对；
    2. `<math-renderer>` 内部文本经过 CommonMark 内联转义处理，导致 **`\,`→`,`、`\!`→`!`（误变阶乘）、`\%`→`%`（误变 TeX 注释）**，若直接渲染会改变公式含义；
    3. 部分行内 `$` 紧邻全角标点 `（`/`、`/`：`/`：` 或含多处 `_{` 下划线时触发 CommonMark `_` 斜体优先配对（产生 `<em>` 标签）。
  - **兼容修复（仅改 `README.md`、`README.en.md` 数学表达写法，不改任何 TeX 数学语义）**：块公式统一移至列 0 独立成行且前后空行（列表后续编号由 GitHub 自动输出 `<ol start="N">` 保持连续）；TeX 子脚本 `_` 在 Markdown 源码写作 `\_`（经 CommonMark 还原为 `<math-renderer>` 内的纯 `_`），杜绝斜体抢配对；`\,`→`\thinspace`（并在后接字母时补空格终止宏名）、`\!`→`\negthinspace`；纯比例 `22% / 78%`、`20% / 50% / 80%` 改为普通文本；原 `\text{mouth\_form}` 与 `\text{max\_deflection}` 改用干净数学记号 `$m_{\text{form}}$`、`$d_{\max}$` 并在正文注明对应代码字段名；紧邻全角标点的 `$` 前用自然中文词语+空格隔开。
- **修复后双文件端到端复验（A，基于 GitHub 官方认证 API `gh api -X POST markdown` + KaTeX 严格模式）**：
  - `README.md`：`js-display-math` **17/17** 且与源公式多重集完全一致，`js-inline-math` **85/85** 且多重集完全一致，`highlight-source-mermaid` 块 **4/4**；正文（排除 `<pre>`/`<code>`/`<math-renderer>`）**0 个残留裸 `$`**；对 GitHub 返回的 `<math-renderer>` 内部 TeX 跑 KaTeX `throwOnError: true` + `strict` 回调统计：**0 错误、0 警告**。
  - `README.en.md`：`js-display-math` **17/17** 多重集一致，`js-inline-math` **83/83** 多重集一致，`highlight-source-mermaid` **4/4**，正文 0 残留 `$`，KaTeX 严格校验 **0 错误、0 警告**。
  - 相对链接、图片、锚点（`github-slugger`）、表格列数、行尾空格复查：两份文件 `badLocal/badAnchor/badImg/badTables` 全为 `[]`、`trailingWsCount=0`。
  - 未认证 `/markdown` 接口在测试中出现一次 IP 频率限制（`API rate limit exceeded`），改用已认证 `gh api` 后两文件均 HTTP 200 完整渲染，不影响结果。

## 2027-01-03 · 主分支 README/README.en 全面重写、真实产物实验验收与 CI `go-build` 缺依赖修复

### 1. 范围、基线与环境

- **基线**：分支 `main`，改动前 HEAD `7d99fd41ba11fb7486a637289820abfef5e85cab`（与 `origin/main` 一致），版本 `0.12.4`（`native/studio/Cargo.toml` 与 `python -m core.workflow --version` 一致）。
- **改动边界**：仅修改 `README.md`（中文主文档全量重写，1,099 行）、`README.en.md`（英文完整对应版全量重写，1,107 行）、`.github/workflows/ci.yml`（`go-build` 的 `Install Python deps probed by the Go health check` 步骤补装 `requests cryptography`，未削弱任何测试或门禁）、新增 `docs/assets/readme/` 下 5 个真实实验配图文件，以及本审计台账两份文件。**未改动任何算法/运行时业务源码、未改动 `requirements.txt`、未打 tag、未发 Release。**
- **本机环境**：Linux x86_64 容器（2 vCPU、内存约 3.9 GB、无 swap、无 GPU、无 X11/Xvfb、无 libEGL），Python 3.12.16（`/tmp/venv-readme`），NumPy 2.5.3 / SciPy 1.18.0 / OpenCV 4.13.0 / Pillow 13.1.0 / `psd-tools 1.29.0` / `psd-tools 1.18.0`（交叉核对）/ `live2d-py==0.8.1`（CubismNativeSDK 5-r.5）/ `pygame 2.6.1` / `py-moc3`。部分镜像（火山 PyPI 镜像）`psd-tools` 仅同步到 1.18.0、`resvg-py` 仅到 0.2.4，装包统一显式加 `-i https://pypi.org/simple`，未改 `requirements.txt` 下限。
- **编译产物**：C++17 内核 `/workspace/core/cpp_core/build/libpygmalion_core.so`（Release，C-ABI v2）；Rust 原生工作台 `/workspace/native/studio/target/release/pygmalion-studio`（`CARGO_BUILD_JOBS=2 cargo build --locked --release --manifest-path native/studio/Cargo.toml`，exit 0，17 个既有 warning、0 error，用时 4m34s）。Rust `cargo test` 本机未重跑测试 profile（本轮未改 Rust 源码；线上 `CI/CD Pipeline` run `53316525594` 的 `Native Studio (Rust) Checks & Tests` 为 success，区分记录）。

### 2. 真实命令、退出码、数量与产物路径

| 验证项 | 命令 / 输入（工作目录 `/workspace`） | 退出码 | 实测结果与日志 / 产物位置 |
|---|---|---|---|
| 52 槽位 SVG 分层 + Clipper2 + PSD | `PYTHONPATH=. python scripts/studio_segment_52.py --image docs/assets/demos/atelier-courier.svg --output /tmp/atelier_readme/clipper_svg --mode auto --boundary-refine clipper --export-psd` | 0 | 53 层（`summary.json` 口径 `hidden_part_count=5`，PSD `is_visible()` 与 `layers.json visible` 均为 47 可见）；总耗时 13.80 s，边界精修 747.39 ms（28/30 `cpp_clipper2`、2 个 2px/6px 碎片回退 OpenCV，`engine: mixed`）；重叠 `349 px → 0 px`，未认领填补 891 px；`review_required: true`（肘部 gap95、单侧臂/手、后单侧发）。产物 `/tmp/atelier_readme/clipper_svg/atelier-courier.psd`（3,439,218 B）与 `layers.json` |
| PSD 逐层像素回读 | Python `psd-tools 1.29.0` 与 `1.18.0` 用 `l.topil(apply_icc=False).convert('RGBA')` 按 `bbox` 贴到全透明画布逐层比对 | 0 | 两个版本下均 **53/53 层与导出 PNG 逐字节相等（maxdiff=0）**，名称顺序 53/53 匹配；`composite()` 默认 ICC/背景差异已查明为 API 默认参数而非写入器缺陷，写入器未改 |
| 一体化模型构建 | `PYTHONPATH=. python scripts/studio_build_deploy.py build --input /tmp/atelier_readme/atelier_input.png --out /tmp/atelier_readme/build_full --name Atelier --check-motion --quiet` | 0 | `elapsed_seconds: 10.01`；39 层（33 可见 + 6 隐藏）/ 39 网格 / 5,259 顶点 / 6,989 三角形；未覆盖像素 0、退化三角形 0、非流形边 0、最大长宽比 12.16（阈值 12.5）；25 变形器、51 参数、11 组 `physics3`（24 入/12 出）、28 `exp3`、9 `motion3`（`all_valid: true`）；`peel_test` 10px 露底率 2.26%、`recompose_psnr_db: 26.56`、`layer_qa.contract_passed: true`；`dynamic_mesh_audit` `flipped_before: 5 → flipped_after: 0`（自动修 5 处 `NeckBand` warp），`passed: true`；`native_25d_ready: true`、`validation_valid: true`。产物 `/tmp/atelier_readme/build_full/`（`build_deploy_report.json`、`model/`、`studio-graph.json`） |
| 原生 2.5D 无头导入与 2.5D 审计 | `pygmalion-studio --import-psd .../atelier-courier.psd /tmp/atelier_readme/native_doc`；`--audit-25d /tmp/atelier_readme/native_doc/pygmalion-JOMcs4/layers.json /tmp/atelier_readme/audit25d` | 0 | `--import-psd` 写出 `layers.json` 与 53 张 PNG；`build_adaptive_mesh` 实时网格生成 **4,472 顶点 / 6,984 三角形**（与离线 5,259/6,989 属不同优化器），静息翻转 0，42 帧累计翻转 **0**，512×512 CPU 光栅峰值 **6.21 ms/帧**（各姿态 6.13–8.39 ms）；9 条 XPBD 链 3,600 帧（每 600 帧注入 `dt=5s`）**NaN 0**，最大 front_sway 0.121。报告 `/tmp/atelier_readme/audit25d/audit_25d_report.json` |
| 原生 `--render-motion` 回放 | 对 `/tmp/atelier_readme/build_full/model/motions/` 下 `idle/wave/talk/look/nod` 5 个 `.motion3.json` 执行 `--render-motion` | 0 | `idle` 240 帧（3727 ms）、`wave` 228 帧（3630 ms）、`talk` 240 帧（3721 ms）、`look` 192 帧、`nod` 144 帧全部 `total_inverted_triangles: 0`、`frames_touching_edge: 0`、`frames_with_mesh_outside_source: 0`；连通域（3×3 close，≥60px）0 脱离部件。**目视发现**：`wave` 约第 120 帧（~2.0 s）肘部局部错位缝隙 → 记入 README 客观限制 C 级，不作精美展示图。产物 `/tmp/atelier_readme/motion_{idle,wave,talk,look,nod}/` |
| 融合边界基准（C++ 激活） | `PYTHONPATH=. python scripts/benchmark_hybrid_layering.py --output /tmp/hybrid_readme_cpp` | 0 | `environment.cpp_core_available: true`，总耗时 2.42 s，15 组合 `ok`，Potrace/VTracer `skipped` 且 `sys.modules` 0 加载。平均 Chamfer `pixel 2.730 / opencv 0.937 / clipper 0.880 px`（-67.7%）；Hausdorff 范围 `50.6–89.4` → `7.0–10.3 px`；非补全源像素 RGB 不一致 0、实心内部 RGB MAE 0.0、最终重叠像素 0。tradeoff：2–3px 细丝召回 `0.86017 / 0.86473 / 0.85311`，单件精修 `2.54–6.12 / 1.85–4.55 / 34.08–61.65 ms`。注意早期 `/tmp/hybrid_readme_verify` 是 C++ 未编译时的 Python 回退 run，README **未采用**，只用 `/tmp/hybrid_readme_cpp` |
| 官方 Core 一致性探针 | 安装 `live2d-py==0.8.1` 后调用 `verify_moc3_consistency` 对 `/tmp/atelier_readme/build_full/model/Atelier.moc3` | 0 | `ok: True`（文件 366,720 B），记录 `/tmp/atelier_readme/cubism_verify.json` |
| 官方 Core GL/播放探针 | `verify_moc3_load` / `verify_motion_playback` / `verify_physics_playback` 分别在 `SDL_VIDEODRIVER=default/offscreen/dummy` | 非 0（环境阻塞） | 分别返回 `windows not available` / `Could not load EGL library` / `OpenGL support is either not configured...`。判为**环境缺 OpenGL 窗口阻塞（待验证）**，既不算通过也不误判模型损坏。记录 `/tmp/atelier_readme/cubism_probes_{default,offscreen,dummy}.json`。安装教训：`live2d-py` 1.1.1 无 `live2d.v3` 会触发假阴性，已按 ADR-007 钉死 `0.8.1` |
| 命令行桌宠工作流 | `PYTHONPATH=. python -m core.workflow "苍穹邮差测试" --input /tmp/atelier_readme/atelier_input.png --output /tmp/pet_readme_verify --deploy-desktop --json` | 0 | 产出 `/tmp/pet_readme_verify/pet_packages/live2d_pet/`（文件名 **`pet_config.json`**，非 `pet.json`，另有 `run_pet.py/.bat/.sh`、`layers/`）及 44 层 `character.psd`；JSON 如实返回 `artifact_type: "preparation_bundle"`、`deployment_ready: false`、`runtime_verified: false`、`deployment_blockers: ["motion 未被官方内核播放: error: Could not load EGL library", "分层未达到 rig_ready（eyebrow:L、eyebrow:R）"]`。日志 `/tmp/pet_workflow_run.log` |
| C++ 松弛加速比与 Delaunay 对照 | 独立子进程 `PYGMALION_CPP_CORE=1/0` 调 `MeshGenerator._relax_interior`（5,320v/10,610t/60 轮）；20,000 随机点 Delaunay | 0 | 松弛 C++ **40.2 ms** vs Python **78.3 ms**（约 1.95×，采样坐标完全一致）；Delaunay C++ `pg_delaunay_triangulate` **0.702 s** vs SciPy Qhull **0.056 s**（SciPy 更快，README 如实写出不虚报加速） |
| C++17 自测 | `./core/cpp_core/build/test_cpp_core` | 0 | `ALL C++17 CORE TESTS PASSED (ABI v2, Release CHECK active)` |
| CI 原样 15 目标非 GPU pytest | 按 `ci.yml` 列表执行 `/tmp/venv-readme/bin/python -B -m pytest -q ...` | 0 | **367 passed, 3 skipped, 12 subtests passed（18.12 s）**；skip 原因为未下载 Kokoro（2 项）与 Linux 无 Windows DPAPI（1 项）。`psd-tools 1.29` 下有非阻断 `DeprecationWarning: PSDImage._record is deprecated`（`core/psd/creator.py:214`）。日志 `/tmp/pytest_ci_suite.log` |
| CI 红灯根因复现与修复验证 | `ci.yml` `go-build` 线上 run `53316525594` 报 `ModuleNotFoundError: No module named 'requests'`；本地按 CI 条件（不设 `LIVE2D_TEST_ROOT`，仅 `GOTOOLCHAIN=auto LIVE2D_TEST_PYTHON=/tmp/venv-readme/bin/python`）执行 `cd api && go test ./...` | 0 | 根因：`TestMossVaultSaveAndFreeProbeEndToEnd` 真实 Python 子进程需 `requests`（`core.image_gen.base`）与 `cryptography`（Fernet 保险库），而 `ci.yml` 只 pip 装了 `Pillow numpy`。修复：`.github/workflows/ci.yml` 该行改为 `python -m pip install --upgrade pip Pillow numpy requests cryptography`。修复后本机全量 `go test ./...` 全包 `ok`（`services` 5.170 s）。日志 `/tmp/go_test_ci_repro.log` |
| 纯原生合规红线门禁 | `python3 scripts/check_native_redlines.py` | 0 | `RED-LINE CHECK PASSED: 57 Rust files & 60 Go files scanned ... 5/5 consent gates verified, 0 production .unwrap() in 15 guarded native modules` |

### 3. README 配图生成与版权核验

- 新增文件（位于 `docs/assets/readme/`，均为原创或合成数据真实渲染，无第三方角色 IP）：
  - `atelier_layering_showcase.png`（486,657 B，自绘原创 SVG「苍穹邮差」输入 → 12 代表部件浅灰棋盘格切片 → PSD 回读指标）；
  - `atelier_mesh_overlay.png`（753,486 B，原图 vs 青色三角网格叠加 + `face`/`clothes_bottom` 局部顶点放大 + 质量指标）；
  - `boundary_hybrid_benchmark.png`（543,954 B，4 个合成用例 GT 绿轮廓 vs 3 后端蓝轮廓叠合 + Chamfer 条形图；生成时直接调 `benchmark_hybrid_layering` 的 `_run_backend_on_part` 与 `_shared_arbitrate` 重算，12 格 IoU 与 `/tmp/hybrid_readme_cpp/results.json` 误差 `< 2e-4`）；
  - `atelier_rig_poses.png`（457,248 B，原生 `--audit-25d` 真实渲染帧排版成 3×3 九向转头 + 3×2 表情口型大图与指标胶囊）；
  - `atelier_talk_motion.gif`（1,399,193 B，320×480，48 帧 80ms 无限循环，取自原生 `--render-motion talk` 真实帧，统一 256 色全局调色板防闪烁；第 0 帧睁眼闭嘴与第 24 帧眯眼张嘴目视确认）。
- 生成脚本与迭代补丁仅留在 `/tmp`（`/tmp/make_readme_static_figures.py`、`/tmp/make_rust_figures.py`、`/tmp/patch_static.py`、`/tmp/patch_polish.py`），**不入库**以保持最小 diff。生成后经 `Read` 工具目视审查并修正了浅灰棋盘格对比度、正方形放大裁切、指标格式化、标题重叠与卡片留白等问题。
- 旧图 `nona_live_motion.gif` 仅作历史展示标注；早期 Q 版角色的 `cubism-5.3.png` 与 `vtube-studio.png` 有可见接缝/眼眶瑕疵，放入 `<details>` 并明确标注“历史溯源、非当前画质承诺”。

### 4. README 文档与 GitHub 渲染校验（A，本机可执行范围）

- **链接 / 锚点 / 图片 / 表格 / 空白**（Node `/tmp/mdcheck/verify_both.mjs`：`marked` 同款围栏解析 + `github-slugger`）：
  - `README.md` 与 `README.en.md` 均为：`badLocal: []`（所有相对文件链接存在）、`badAnchor: []`（顶部 HTML `<a href="#...">`、内文 Markdown 链接与跨文件锚点经 `github-slugger` 全命中）、`badImg: []`、`badTables: []`（所有表格列数一致）、`trailingWsCount: 0`、无 `APPEND_HERE` 残留、`$$` 成对且块前后留空行。
- **数学公式 KaTeX 严格模式校验**（修正列表内缩进 ```` ``` ```` 围栏识别后重跑）：
  - `README.md`：17 个块级 + 84 个行内，`leftover $ = 0`，KaTeX `throwOnError: true` **0 错误**。
  - `README.en.md`：17 个块级 + 82 个行内，`leftover $ = 0`，KaTeX **0 错误**（82 vs 84 差异来自英文用 "closer than $0.25s$" 替代中文 "$< 0.25s$"、以及 `dt`/`sym` 用 code span 表达等措辞差异，非漏检）。
  - 表格内数学一律用 `\lvert`/`\rVert` 避免竖线切分表格列；`mouth_form` 公式按 `param_mixer.rs:514-515` 原文校正为元音着色软提示；周长比 `0.9798` 明确表述为净收缩 2.02% 削毛刺冗余周长而非“更接近 1”。
- **Mermaid v11 真实渲染**（headless Chrome + `/tmp/mdcheck/node_modules/mermaid/dist/mermaid.min.js`，解构 `const r = await mermaid.render(id, code)` 取 `r.svg`）：
  - 中文 4 张与英文 4 张全部 `ok: true`（英文 SVG 长度 8252–15913）；架构图已去掉重复的 `PY --> CPP` 未标边与错误的 `PYB -> CPP` 假设，`C-ABI v2` 调用标在 Python 侧。
- **GitHub 风格页面截图目视验收**（`marked` + 官方 `github-markdown-css` + `katex` CSS/JS + Mermaid 在 Chrome 中真实渲染并 `--screenshot`，`<base href="file:///workspace/">` 解析本地图片）：
  - 中英文 Hero/对比表/徽章（外链实测 HTTP 200：`ci.yml` 徽章、`tauri-build.yml`、Releases、shields.io 均 200）、§3.1–3.3 分层/网格/GIF/九向转头图、§3.4 基准图与表格、§4.0–4.6 全部公式与 Mermaid、§5.1 数据流图均截图目视检查通过，无破图、无裸公式、表格对齐、SVG 文字不溢出。预览 HTML 与截图均存于 `/tmp/mdcheck/`，未写入仓库。
- **GitHub 线上渲染的最终说明**：本地已用 GitHub CSS + KaTeX + Mermaid v11 等价链路验证通过；线上 `github.com` 页面 HTML 渲染将在推送 `main` 后用远端原始文件与提交状态复核（GitHub 页面内嵌 React 渲染无法在无登录沙箱直接 DOM 断言的部分如实保留说明）。

## 2027-01-02 · 全分支合并归一 main、MOSS 自定义密钥、像素+矢量融合分层与签名自动更新链路

### 1. 分支合并与远端清理（A，远端 git 实测）

- **合并结果**：`main` 最终合并基线 HEAD 为 `e593a45ae1aaefd76e6f9687eef51b920f0dc073`（`origin/main` 同步）。本轮完成了 4 个本地/远端功能分支与 8 个开放 PR（#81–#88）的归一合并，清理了此前 25 + 2 + 4 个已合入的远端分支；合并后 `git ls-remote --heads origin` 只剩 `refs/heads/main`，`gh pr list --state open` 返回 `[]`。
- **最后 4 个远端分支的处理**：`softprops/action-gh-release-3.1.0`、`web/next-16.5.2`、`opencv-python-gte-5.1.0.95`、`trae/agent-GUChYm` 采用 `git merge -s ours`（提交 `e593a45`）**并入祖先但保留 main 正确文件树**。原因如实记录：
  - `softprops/action-gh-release-3.1.0`：main 上 pin 的 action SHA 已对应更高版本 `v3.1.1`；
  - `web/next-16.5.2`：修改 `web/`，违反当前「纯原生桌面、零本地 Web UI」红线；
  - `opencv-python-gte-5.1.0.95`：依赖降级，main 已是更高约束；
  - `trae/agent-GUChYm`：旧 README 备份分支，直接合并会覆盖新文档。
  - 这 4 个分支的原提交均已作为 `origin/main` 的祖先永久保留在 GitHub 提交图中；本地另有双备份 `.git/pre-merge-backup-20270102/`（git bundle）与本地引用 `refs/backup/post-merge-20270102/<branch>`，**备份 bundle 与 `refs/backup/*` 一律不推送 GitHub**。本地保留 `integration/unify-20270102`、`trae/agent-h2YLRR` 分支未动。
- **打包契约前置修复（提交 `6e7ae8b`，已推送 A）**：修复 `scripts/build_desktop_bundle.py` 重复 `--pose-landmarker` 参数导致 `--help` 退出码 1 的问题；`scripts/release_policy.py` 去除重复 `pose_landmarker.task` 键并把 `pygmalion_core.dll` 纳入 `ROOT_FILES`；装配脚本新增 `--cpp-core-dll` 与 `copy_cpp_core_dll`（校验 `MZ` PE 头、拒绝 symlink、复制到 bundle 根目录并复核 SHA-256 不变）；`release_copy_ignore` 裁剪 `core/cpp_core` 的 C++ 源码/头文件/`CMakeLists.txt`/`build`/`tests`（保留 `bridge.py`/`__init__.py`），修复真实源码树装配后 `audit_release` 报 4 个 `application data resource` 失败的问题。

### 2. MOSS 默认与自定义 API Key（A，本机 Python/Go/Rust 全链路 mock 与隔离保险库实测）

- **实现范围**：`core/settings_ops.py`（`KEY_ENV`/`VAULT_PROVIDER` 增 `moss`）、`core/config.py`（`MOSS_API_KEY` 映射到加密保险库条目 `"moss"`，重启新进程 `_load_encrypted_keys` 自动解密加载）、`core/image_gen/moss.py`（`resolve_token` 优先级：显式 `token` > 环境变量 `MOSS_API_KEY` > 保险库 `_get_secret("MOSS_API_KEY")`；`resolve_endpoint`/`resolve_model` 支持自定义接口与模型，留空回退 `https://api.moss.cn/v1/images/generations` 与 `moss-image-sft-1.0`）、`core/image_gen/probe.py`（`probe(..., confirm_paid=False)` 默认只做本地配置检查，返回 `paid=False, charged_credits=0`、零网络请求；`confirm_paid=True` 才按 512×512 真实出图扣约 4 积分）、Go `api/config/settings.go`、`api/services/{settings_service.go,python_bridge.go}`、`api/handlers/settings.go` 与 Rust `native/studio/src/settings_center.rs`（`MOSS API Key（内置默认生图）`、`MOSS 接口地址（可选，留空用官方默认）`、`MOSS 模型（可选，默认 moss-image-sft-1.0）`，`.password(!self.show_keys)` 默认掩码，按钮 `测试 MOSS（免费检查）` 与勾选框 `付费真实生图测试（约消耗 4 积分）`）。
- **安全边界**：Key 走 `core/secure_storage.py` 加密保险库落盘，不写 `settings.json`、不进日志、错误信息脱敏（`test_transport_errors_are_redacted_and_redirects_off` 验证 `Authorization: Bearer <token>` 只发给校验后的 endpoint 且禁重定向 `allow_redirects=False`、`trust_env=False`）；留空不覆盖已有 key；自定义 `base_url` 拒绝 userinfo/反斜杠/query/fragment，公网强制 `https`（仅 loopback 允许 `http`）。
- **Pollinations 清零核验（A）**：`grep -ri pollinations core/ api/ native/ .env.example` 全部 `rc=1`（0 命中），`core/image_gen/pollinations.py` 不存在。

### 3. 像素+矢量融合分层（C++17 + Clipper2，C-ABI v2）与真实产物回读（分层/PSD/mesh 本机范围 A，Cubism 宿主 C）

- **实现范围**：vendor Clipper2 `1.5.4`（commit 前缀 `ef88ee97`，BSL-1.0，附上游 `LICENSE.txt` 原文，`NOTICE` 与 `docs/audit/THIRD_PARTY_LICENSES.md` 登记署名与全文）到 `core/cpp_core/third_party/clipper2`；`core/cpp_core/src/vector_geometry.cpp` 与头文件新增 7 个 C-ABI（`pg_polygon_simplify`、`pg_polygons_boolean`、`pg_polygons_offset`、`pg_polygon_topology`、`pg_fit_bezier`、`pg_points_in_rings`、`pg_filter_mesh_triangles`），ABI 升级为 `2u`；CMake 使用 MSVC `/MT` 静态 CRT。Python 侧 `core/segment_engine/hybrid_vector.py` 只依赖 `numpy`/`cv2`/stdlib/`core.logger` 并提供 C++ 不可用时的回退；`scripts/studio_segment_52.py` 新增可选参数 `--boundary-refine {pixel,pixel_only,opencv,opencv_approx,clipper,clipper_hybrid}` 与 `--export-psd`（默认 `pixel` 与旧版 37 个 PNG 逐像素 0 差异，B 实测记录于 `HYBRID_LAYERING_EXPERIMENT.md`）。
- **核心红线（A）**：矢量仅用于边界清理、拓扑/遮挡仲裁、Bézier 拟合与网格约束；RGBA 永远从原图裁切，25 组对照运行 `layer_rgb_mismatch_px_on_alpha_gt0 = 0`、`rgb_mae_interior_solid = 0.0`、`degenerate_rest_count = 0`（已主代理直接读取 `/tmp/hybrid_bench_results/results.json` 复核一致）。
- **实验与产物位置**：
  - 实验报告：`docs/audit/HYBRID_LAYERING_EXPERIMENT.md`；benchmark 脚本：`scripts/benchmark_hybrid_layering.py`（仅 `--include-research-backends` 时在函数内惰性 import `potrace`/`vtracer`；该脚本不进 `APP_FILES`）。
  - 原始数据：`/tmp/hybrid_bench_results/results.json`、`summary_tables.md`、`metrics.csv`；真实角色产物 `/tmp/hybrid_nona_clipper/nona_input.psd`、`/tmp/hybrid_nona_default/nona_input.psd`；PSD 回读与 mesh 记录 `/tmp/nona_psd_mesh_audit.json`。
  - 主代理复核 `/tmp/nona_psd_mesh_audit.json`（`psd-tools` 回读）：画布 `512×768`、`len_psd=37`、`non_empty_layers=37`、可见 32/隐藏 5（`cheek, eyelid_left, eyelid_right, tear_left, tear_right`）与 manifest 一致、`psd_names_match_manifest=true`、`exact_psd_layer_eq_png_count=37`、`source_pixel_rgba_mismatch_psd=0`、`prov_copied_pixels_field_sum=91540`、白底合成 MAE `clipper=0.042`（`pixel=0.0623`）、端到端耗时 `pixel=5.438s` → `clipper=6.456s`。7 个代表层 Live2D mesh 全部非空（`face` 53v/83t、`hair_front` 49v/79t、`hair_back` 268v/442t、`clothes_top` 148v/215t、`sock_L` 103v/157t、`boot_L` 18v/23t、`arm_upper_L` 33v/40t）。
  - **诚实 tradeoff（C）**：2–3px 极细发丝场景 hybrid 召回 0.8531 略低于 OpenCV `approxPolyDP` 0.8647 与 Potrace 0.9382；边界精修耗时约 59–105 ms（合成单件）/ 468.8 ms（真实 nona 多部件），高于纯 OpenCV 的 4–11 ms / 131–145 ms。VTracer 细发丝召回跌至 0.571、真实 nona `IoU(in)` 0.6936 且有 5,643 px 未认领填补。
- **许可证与隔离核验（A）**：`potracer 0.0.4` METADATA `License: GPLv2+`（wheel 内 LICENSE 为 GPL-2.0 全文，许可表达式 `GPL-2.0-or-later`，纠正此前猜测的 GPLv3）；`vtracer 1.1.0` METADATA 为 `MIT OR Apache-2.0`（wheel 内无独立 LICENSE 文件，已如实记录）。脚本扫描确认 `core/**/*.py`（排除 `third_party`）与 `scripts/studio_segment_52.py` 中 `import/from potrace|potracer|vtracer` 命中 **0**，所有 `requirements*.txt` 中相关包命中 **0**。

### 4. 软件签名 + 单文件安装包 + 自动更新链路（契约与逻辑 Linux A，Windows 真机签名/安装/在线更新 B）

- **安装包与清单单文件契约（A）**：`scripts/windows/sign_update.py`（拒绝 `.bin`、要求目录恰好为 `Pygmalion-Studio-<ver>-x64.exe`、`SHA256SUMS.txt`、`pygmalion-stable.json` 三个文件，强制 tag 与 4 处版本一致）与 `native/studio/src/updates.rs`（`files.len() == 1`、精确文件名、大小 `1..=2147483647`、64 位 hex SHA-256、Ed25519 验签、`version > current`）双侧同步；`desktop/studio-preview.iss` 无 DiskSpanning、保留 `AppId=PygmalionStudio`、不触碰 `profile/`、支持 `/StudioWait=<pid>`。
- **全签名闭环（代码 A / Windows 实机 B）**：`desktop/studio-preview.iss` 条件宏 `StudioSign` 开启 `SignTool=studio` 与 `SignedUninstaller=yes`；`scripts/windows/inno_sign.ps1`（纯 ASCII）从继承环境变量读取 `L2D_SIGN_*` 调 `sign_artifacts.ps1 -Mode required`（证书与密码不进命令行）；CI 在装配前签 `live2d-api.exe`、`face_tracker.exe`、`pygmalion-studio.exe`、`pygmalion_core.dll`，编译后用 `Get-AuthenticodeSignature` 断言安装器与 4 个二进制共 5 个文件 `Status -eq 'Valid'` 且 `dist/installer` 恰好 1 个 exe；`release` job 只上传 3 个文件。
- **fail-closed 预检（代码与本地脚本场景测试 A，CI tag 触发 B）**：`.github/workflows/ci.yml` 的 `windows-installer` job 编译前先校验 `PYGMALION_UPDATE_PUBLIC_KEY`（base64 32B）、`PYGMALION_UPDATE_PRIVATE_KEY`（有效且派生公钥与变量相等）、代码签名三选一配置（`L2D_SIGN_COMMAND`/`L2D_SIGN_PFX_BASE64`/`L2D_SIGN_THUMBPRINT` 至少一项非空且 PFX base64 可解码）以及 `version_from_tag`；任一缺失立即 exit 1。Rust `cargo build --release --locked` 注入 `PYGMALION_UPDATE_PUBLIC_KEY`（`option_env!`）。
- **未验证边界（如实标 B / D，不宣称已验收）**：本机为 Linux 容器（无 `pwsh`、无 `ISCC.exe`、无真实 OV/EV 代码签名证书），**未执行 Windows Inno Setup 实机编译、PowerShell 真实 Authenticode 签名、Windows 真机安装与 `/StudioWait` 在线自动升级**；未打任何 tag、未发布任何 GitHub Release。Live2D `.moc3` 重编译与 Cubism Editor/ Core 宿主联调未在本环境执行（C）。桌面 Go/Rust UI 暂未透传 `--boundary-refine`（C，当前走 CLI/API）。

### 5. 本轮主代理亲自执行的最新验证命令与结果（2027-01-02，Linux x86_64，2 vCPU）

| 验证项 | 命令（工作目录 `/workspace`，特殊环境另注） | 退出码 | 实测结果与日志位置 |
|---|---|---|---|
| 纯原生红线门禁 | `python3 scripts/check_native_redlines.py` | 0 | `RED-LINE CHECK PASSED: 57 Rust files & 60 Go files ... 0 production .unwrap()`（`/tmp/verify_redlines.log`） |
| C++17 ABI v2 构建与测试 | `cmake -S core/cpp_core -B core/cpp_core/build -DCMAKE_BUILD_TYPE=Release && cmake --build core/cpp_core/build --parallel 2 && ./core/cpp_core/build/test_cpp_core` | 0 / 0 / 0 | `ALL C++17 CORE TESTS PASSED (ABI v2, Release CHECK active)`（`/tmp/verify_cpp_test.log`） |
| Python 全量单测与发布契约 | `PYTHONPATH=. /tmp/venv-research312/bin/python -m pytest -q tests/unit/ core/cpp_core/test_cpp_core.py scripts/test_native_delivery.py scripts/test_release_policy.py scripts/test_build_desktop_bundle_prune.py scripts/test_release_versions.py` | 0 | **282 passed, 9 skipped, 12 subtests passed**（跳过均为环境缺 torch/pygame/soundfile、已编译二进制或 Windows DPAPI；日志 `/tmp/verify_pytest_all.log`） |
| Go 静态检查与全量测试 | `cd api && GOROOT=/tmp/go1.26.12 PATH=/tmp/go1.26.12/bin:$PATH GOTOOLCHAIN=local go vet ./...` 及 `LIVE2D_TEST_PYTHON=/tmp/venv-research312/bin/python go test ./... -count=1`（Go 1.26.12） | 0 / 0 | `ok live2d-api (0.247s) / config (0.056s) / handlers (4.155s) / services (11.412s)`（`/tmp/verify_go_test.log`） |
| Rust Linux 单测 | `CARGO_BUILD_JOBS=1 RUSTFLAGS="-C linker=clang -C link-arg=-fuse-ld=lld -C debuginfo=0" cargo test --locked --offline --manifest-path native/studio/Cargo.toml` | 0 | **254 passed, 0 failed, 8 ignored**（`/tmp/verify_rust_linux.log`） |
| Windows MSVC 交叉 check | `CC_x86_64_pc_windows_msvc=clang-cl CXX_x86_64_pc_windows_msvc=clang-cl AR_x86_64_pc_windows_msvc=llvm-lib CFLAGS_x86_64_pc_windows_msvc="--target=x86_64-pc-windows-msvc -I/tmp/win-shim/include -Wno-everything" RUSTFLAGS="-C linker=clang-cl -C debuginfo=0" cargo check --target x86_64-pc-windows-msvc --locked --offline --manifest-path native/studio/Cargo.toml` | 0 | Finished `dev` profile（17 个既有 warning，0 error；`/tmp/verify_rust_msvc.log`）。**不等于 Windows 真机运行** |
| CI 与敏感信息一致性 | Python `yaml.safe_load` 解析 `ci.yml` 并比对 `${{ secrets.* }}`/`${{ vars.* }}` 集合与 README 表格；grep `pollinations`、研究库 import、硬编码 `sk-` 密钥 | 0 | YAML 解析通过（6 个 job）；5 Secrets + 2 Variables 与 README **100% 一致**；生产目录与 `.env.example` Pollinations 0 命中；改动源码 0 硬编码密钥 |

### 6. 本轮 A/B/C/D 汇总

| 功能项 | 等级 | 说明 |
|---|---|---|
| 全部分支/PR 归一合并、远端只留 `main`、开放 PR 清零 | A | 远端 `git ls-remote` 与 `gh pr list` 实测 |
| 打包参数冲突、DLL 随包与源码树审计清理 | A | 提交 `6e7ae8b`；真实源码树装配 + `audit_release` 单测通过 |
| MOSS 自定义 API Key 加密保险库、自定义 base_url/model、免费/付费测试隔离 | A | Python 子进程重读保险库、Go 测试、Rust 测试全过（mock，未真实扣费） |
| 生产零 Pollinations | A | grep 0 命中，`pollinations.py` 不存在 |
| 融合分层内核（ABI v2）与 `studio_segment_52` 兼容、原图 RGB 0 偏差 | A | C++ 原生测试 + 单测 + 25 组实验指标复核 |
| 分层 PSD 导出与 `psd-tools` 回读、Live2D mesh 生成 | A（文件层）/ C（宿主层） | 37/37 层逐字节相等、源像素 0 偏差、mesh 非空；未在 Photoshop/Cubism Editor 人工验收 |
| Clipper2 许可与署名 | A | BSL-1.0 原文 vendor、`LICENSE.txt` 与 `NOTICE` 齐备 |
| 单文件清单 Ed25519 签名/验签、fail-closed CI 预检、ISCC SignTool 接线代码 | A（代码/脚本）/ B（Windows CI 实跑） | 单测与本地预检场景通过；尚未在 GitHub Actions tag 环境真实触发 |
| Windows 安装包真实签名（本体/自复制体/卸载器）与客户端在线自动更新真机闭环 | B | 代码就绪、MSVC 交叉 check 通过；未在本 Linux 环境跑 ISCC/证书签名/真机安装 |
| eframe 0.38 升级 | D（保留 0.33.3） | PR #85 仅合并历史祖先（`a0d3637`），依赖仍锁 `0.33.3` |
| 同素材对标 Google banana3 | D（未验证） | 无同素材 banana3 真实产物，不宣称达标 |
| 桌面 Go/Rust 面板透传 `--boundary-refine` | C | 当前 CLI 与 `run_segment_52` API 可用，UI 开关未接 |


## 2027-01-02 · 移除 Pollinations 并默认内置 MOSS、通用分层 v3 精修、多角色项目库卡片视图及中/英/日三语界面

- **四项需求落实情况**：
  1. **移除 Pollinations → 默认内置 MOSS（`A` 已验证）**：删除 `core/image_gen/pollinations.py`；在 `core/image_gen/moss.py` 新增复用单次严格传输通道的 `MossProvider`（不自动重试、保留 `send_prompt` 与积分确认门控）；更新 `core/image_gen/{registry,router,prompt_lang,local_placeholder}.py`、`core/{workflow,cli}.py`、`api_server.py`、`install.py`、Go 侧 `api/{config/settings.go,services/image_generator.go,services/settings_service.go,services/settings_service_test.go,handlers/diagnostics_test.go}` 及 `api/README.md` / `docs/{QUICKSTART,FAQ,LIMITATIONS,ARCHITECTURE}.md`；当前默认云端优先级为 `comfyui > sd_webui > moss > seedream > sensenova > openai`。
  2. **分层质量精修 v3（`B` 明显改善，诚实标注与生成式 banana3 仍有差距）**：在 `core/segment_engine/universal_layering.py` 新增 `_refine_part_boundaries` 边界精修阶段（低对比度银发刘海与脸部皮肤剥离、同色系上衣与百褶裙腰线收缩+水平边缘+LAB 对比切分、发梢与手臂层剥离、领口渗入颈部清理）。MOSS 768×1024 实测对比：41 层（原 38），`refined_bangs_from_face: 2297px`、`split_skirt_at_y361: 28721px`、`removed_hair_tips_from_arms: 16054px`、`cleaned_collar_from_neck: 176px`；`skirt_inner` 从 `0 px` → **`17,074 px`**，`clothes_bottom` 从 `1,323 px` → **`8,261 px`**，`hair_back` 从 `52,091 px` → **`83,958 px`**，肘部接缝 rejected 警告归零，总耗时从 `24.27 s` 降至 **`14.95 s`**；**诚实差距**：纯本地启发式分割尚未达到多模态生成式模型（banana3）级别的无痕遮挡补全，`clothes_bottom` 与手臂边缘仍残留少量细线/发丝边，后续需引入专项动漫部件分割与遮挡补全模型权重。
  3. **多角色管理与项目库卡片化（`A` 已验证）**：在 `native/studio/src/character_store.rs` 新增 `CreationSource::label_lang` 与 `thumbnail_path`；将 `ui_home.rs::library` 升级为双列自适应卡片网格，展示真实角色缩略图（空白角色显示首字头像）、活跃/已归档/已建模型统计与徽章、来源与层数、搜索筛选、原地重命名/复制/归档/删除/打开切换及 `＋ 新建角色` 主入口；Xvfb 实机回读 3 角色（`星野（MOSS）`、`夜璃（哥特）`、`白露（草稿）`）。
  4. **中 / 英 / 日三语界面（`A` 框架与主界面已验证，深层子面板逐步补齐）**：扩展 `native/studio/src/i18n.rs` 为 `Lang::{Zh, En, Ja}`（含 `ALL` / `label` / `pick3` / `from_system_locale` 及单测）；在顶栏右侧新增一键切换器 `中 | EN | 日`（即时切换并持久化）；完成待机首页、左侧导航栏、顶栏菜单、工作区阶段标签（1–6）、新建角色弹窗、项目库卡片视图及预览栏三语化；经 Linux Noto Sans CJK 实机截图验证日文假名与汉字清晰无乱码。
- **真实命令与结果**：
  - `rg -n -i "pollinations" core/ api/ native/ scripts/ tests/ install.py api_server.py` → 代码侧 0 残留。
  - `go test ./config/... ./services/... ./handlers/...`（`api/`）→ 通过（`diagnostics_test.go` 已按 2 个需密钥上游更新）。
  - `PYTHONPATH=. .venv-verify/bin/python -m pytest tests/unit/test_studio_moss.py tests/unit/test_portrait_spec.py -q` → `40 passed, 1 skipped`。
  - `PYTHONPATH=. .venv-verify/bin/python -m pytest core/segment_engine/ -q` → `292 passed`。
  - `cargo test --manifest-path native/studio/Cargo.toml --locked` → `175 passed; 0 failed; 5 ignored`。
  - `cargo build --manifest-path native/studio/Cargo.toml --release --locked` → 退出码 `0`（已修 `1.5_f32` 与 `#[allow(dead_code)]` 两条警告）。
  - `python3 scripts/check_native_redlines.py` → PASSED；仓库密钥扫描 `SECRET_SCAN_CLEAN`。
  - 实机截图产物：`moss_refined_v3_layering_sheet.png`、`final_zh_main.png`、`final_zh_library.png`、`final_en_main.png`、`final_en_library.png`、`final_ja_main.png`、`final_ja_library.png`。

## 2027-01-02 · 全局缺陷专项攻坚、C++17 核心引擎落地、MOSS 实测与全页面零漂移验收（分支 `feat/vlm-universal-layering`）

- **核心工程改动（全部兼容旧项目与旧 `studio-bindings.json`）**：
  1. **多角色全生命周期与强隔离（`native/studio/src/character_store.rs` / `main.rs` / `ui_home.rs`）**：新增首等角色管理体系（6 种新建来源：文字创作/本地图片/素材库/复制已有角色/空白角色/导入模型包）、每角色独立目录 `<workspace>/characters/<id>/` 原子索引与快照保存、全局 `＋ 新建角色` 入口（待机页、顶栏、文件菜单、角色切换胶囊、`Ctrl+N`）与角色库 CRUD（切换/重命名/复制/归档/删除/搜索）。
  2. **根治全局侧边栏自动漂移占屏 Bug（`native/studio/src/theme.rs` + 全工作区 13 个 `SidePanel` 及底部时间轴）**：定位并根除 `egui 0.33` 可调宽面板叠加非零 `outer_margin` 导致的逐帧宽度正反馈扩张；引入 `side_panel_frame()`（`Margin::ZERO`）、`side_panel_bounds()`（强制保护中央画布 ≥40% / ≥340px）、`reset_panel_layout()`（`恢复默认布局`）以及右侧 `ScrollArea` 宽度钳制，并新增 120 帧多分辨率单测与 Xvfb 150 帧实测零漂移校验。
  3. **统一 `拆分部件` 单入口与全局去“AI”/去术语化（`ui_workspace.rs` / `pet_center.rs` / `command_palette.rs` / `main.rs`）**：主工作区统一为 `1 创作角色 / 2 拆分部件 / 3 制作模型 / 4 调整动作 / 5 表情跟随 / 6 输出`、`角色语音 / 角色对话`、`精细选区 / 局部补画`；移除左侧栏原始算法选择下拉框。
  4. **MOSS 真实联调修复与 Live2D 提示词特化（`core/image_gen/base.py` / `portrait_spec.py` / `tests/unit/test_portrait_spec.py`）**：定位并修复 `base.py::_pinned_getaddrinfo` 返回 `port=0` 与 `SOCK_DGRAM/SOCK_RAW` 导致所有真实出站 HTTPS 连接报 `[Errno 93]` 失败的线上严重 Bug；新增应用层 Live2D 立绘提示词特化与客观可分层质量评分器（诚实标明为提示词特化，非模型微调训练）。
  5. **跨平台 TTS 音频时钟口型同步与面捕融合（`pet_center/speech.rs` / `pet_center.rs` / `param_mixer.rs`）**：为非 Windows 宿主补齐单调音频时钟驱动 RMS/Viseme 步进，并新增说话独占嘴部同时保留面捕头部/眼部追踪且停播后平滑交还的回归测试。
  6. **C++17 核心几何与形变引擎（`core/cpp_core/` + `live2d_builder/mesh/{generator,dynamic_quality}.py`）**：基于 38 层真实热点剖析构建 `libpygmalion_core.so`（`CMake + g++ 13.3.0 -O3 -std=c++17`，C-ABI v1）实现 `pg_relax_interior`、`pg_audit_mesh_batch`、`pg_resample_contour_adaptive`、`pg_poisson_disk_sample`、`pg_delaunay_triangulate`、`pg_mls_rigid_deform`、`pg_eval_ffd_grid`、`pg_fuse_params`，经 `core/cpp_core/bridge.py` 接入生产热路径且支持 `PYGMALION_CPP_CORE=0` 无缝回退 Python。
  7. **历史编辑工程显式材质绑定持久化（`live_preview.rs` / `live_preview/sculpt.rs`）**：在 `Adjustment` 增加经 `PartGroup::from_binding_name` 严格校验的可选 `binding` 字段，重开工程优先应用显式材质绑定（缺省时保留旧名称推断），拦截非法绑定名并补充回归测试。
- **真实命令与实测证据（Linux x86_64，无秘密落盘）**：
  - `cargo test --manifest-path native/studio/Cargo.toml --locked` → 退出码 **`0`**（**`174 passed; 0 failed; 5 ignored`**，含 `multiple_characters_stay_strictly_isolated_across_crud`、`side_panels_do_not_drift_over_120_frames_or_resizes`、`speech_owns_mouth_while_face_capture_keeps_head_and_eyes_then_restores`、`explicit_material_binding_persists_across_reopen_and_rejects_unknown`）。
  - `cargo build --manifest-path native/studio/Cargo.toml --locked --release` → 退出码 **`0`**（**0 warnings**，56.71s）。
  - `cmake -S core/cpp_core -B core/cpp_core/build -DCMAKE_BUILD_TYPE=Release && cmake --build core/cpp_core/build -j4 && ./core/cpp_core/build/test_cpp_core` → 退出码 **`0`**（0 警告，`ALL C++17 CORE TESTS PASSED (ABI v1, Release CHECK active)`）。
  - `PYTHONPATH=. .venv-verify/bin/python -m pytest core/segment_engine/ core/cpp_core/ live2d_builder/ tests/unit/test_studio_moss.py tests/unit/test_portrait_spec.py -q` → 退出码 **`0`**（**`462 passed, 1 skipped in 34.67s`**）。
  - `python3 scripts/check_native_redlines.py` → 退出码 **`0`**（50 Rust / 60 Go 文件、0 禁令、5/5 隐私门控、0 生产 `.unwrap()`）；仓库密钥扫描 `SECRET_SCAN_CLEAN`。
  - **C++17 vs Python 实测基准（38 层 MOSS 角色）**：`_relax_interior` `1,863.23 ms → 65.55 ms`（**28.42×**，误差 `<1e-10`）；38 层 `generate_combined_mesh` 总耗时 `6,959.05 ms → 5,144.88 ms`（**1.35×**）；`dynamic_quality._folds`（2,450 面×27 形态×54 边）`21.86 ms → 3.13 ms`（**6.98×**）；Rigid MLS 5,000 顶点×16 手柄 **`0.997 ms`**。
  - **MOSS `moss-image-sft-1.0` 单次真实生图与端到端建模实测**：仅内存环境变量传密钥，768×1024 单张生成耗时 **14.34s**（4 积分，0 重试），`layerability=0.842`；经 `studio_segment_52.py --mode universal`（23.86s，38 层，归因 1.0）→ `studio_build_deploy.py build`（37 ArtMesh、5,220 顶点、7,062 三角面、0 未覆盖像素、25 处颈部折叠修复后 `flipped_after=0`、22 变形器、55 参数、28 表情、10/10 有效 `motion3`、0 UV 越界）；肉眼回读分件图如实记录银白发白底/同色上下装存在局部混层短板（评 B）。
  - **Xvfb 实机 GUI 验收**：打开 MOSS 38 层原生 RLE PSD（`1,581,384 bytes`），实测 150 帧后左右侧边栏像素变化均值均为 **`0.0`**（`zero_runaway_verified: true`），逐张回读 `upgraded_01_home_new_char.png` ~ `upgraded_08_pet_voice.png`（待机首页、新建角色 6 入口弹窗、拆分部件、制作模型、调整动作、表情跟随、桌宠创作区）。
- **关联文档**：完整 12 维技术栈矩阵、算法参考数据库与 11 项诚实发布门控表见 `docs/audit/TECH_STACK_AND_RELEASE_AUDIT.md`。

## 2027-01-02 · 多模态图像理解优先 → 跨画风通用分层引擎（分支 `feat/vlm-universal-layering`，基于 `codex/studio-0.12.3-research` 与 `feat/spatial-floating-atelier`）

- **分支与基线核验**：验证 `feat/spatial-floating-atelier` (`a06ca3f`) 为 `origin/codex/studio-0.12.3-research` (`c36911f`) 的直接祖先（Fast-Forward 确认），自 `origin/codex/studio-0.12.3-research` 切出新分支 `feat/vlm-universal-layering`，完整保留两分支全部代码与文档资产。
- **核心新增与改动（100% 兼容旧 `layers.json` / `character_graph.json` / `studio_segment_52.py` 调用契约）**：
  1. **多模态视觉理解引擎（`core/segment_engine/visual_understanding.py`）**：建立「先理解图像 → 生成结构化 `understanding.json` 蓝图 → 再指导分层」的双后端架构：
     - **可选多模态 VLM 视觉推理后端**（`ollama` 本地 loopback `qwen2.5vl`/`qwen3-vl`/`llava` 或显式配置的 OpenAI 兼容视觉接口；支持 `[0..1]` 与 Qwen-VL `[0..1000]` 归一化坐标解析、越界/非 JSON 防护、严格无硬编码非 loopback 外网地址）；
     - **零权重多线索视觉分析器（`local_multicue_v1`，本机 CPU 确定性运行）**：涵盖艺术风格识别（`cel_anime`/`painterly`/`watercolor`/`semi_realistic`/`sketch_monochrome`/`chibi`/`mixed_illustration` + 亮度归一化双边残差与线稿密度）、光照色偏白平衡、通用前景分割（`source_alpha` → `border_flood` → 针对复杂/渐变/厚涂油画背景的 LAB 边框 GMM + 显著性 + OpenCV GrabCut `grabcut_multicue`）、构图与头身比判定（`portrait_headshot`/`bust_upper`/`half_body`/`chibi_full_body`/`full_body`）、自适应 CIE-Lab 肤色/发色原型学习（覆盖深肤色、奇幻肤色与强色偏光照）以及非人/突出特征检测（`animal_ears` 冠部双峰、`tail` 臀部以下侧向突出）。
  2. **理解驱动通用分层器（`core/segment_engine/universal_layering.py`）**：按 `VisualUnderstanding` 自动路由风格自适应双边预处理、LAB+灰度边缘障碍带、软边无描线区域 K-Means 子拆分、VLM 框重叠加权与自适应 LAB 五官抠切，并在输出前强制执行构图一致性（半身/大头照绝不幻觉腿脚）、特殊部件提取（`animal_ears`）与 100% 前景归属自检。
  3. **统一 CLI 桥接（`scripts/studio_segment_52.py`）**：默认启用 `--mode universal`（保留 `--mode legacy` 兼容），新增 `--vlm-backend {auto,local,ollama,openai_compat}`、`--vlm-model`、`--vlm-url`，同步输出 `understanding.json` 并在 `layers.json` 与 `summary.json` 中记录 `understanding` 摘要与来源证据。
- **真实命令、多风格实测与回读证据（Linux x86_64 CPU-only，无 GPU，无本地 VLM 权重）**：
  - `.venv-verify/bin/python -m pytest core/segment_engine/test_visual_understanding.py -v` → 退出码 **`0`**（**`5 passed in 5.01s`**，覆盖 VLM 蓝图解析、半身像零腿脚幻觉、深肤色+复杂背景 GrabCut+厚涂噪点、VLM 注入引导分层与真实 demo schema）。
  - `.venv-verify/bin/python -m pytest core/segment_engine/ -q --tb=short` → 退出码 **`0`**（**`292 passed in 27.66s`**，旧有 287 项 + 新增 5 项全绿）。
  - `python3 scripts/check_native_redlines.py` → 退出码 **`0`**（49 Rust / 60 Go 文件，0 违规，5/5 隐私门禁完整，0 生产 `.unwrap()`）。
  - **7 种不同画风与构图端到端分层实测并人工逐行回读拼接图**（`vlm_universal_7styles_contact_sheet.png`，全部产出完整 PNG 图层 + `understanding.json` + `layers.json` + `character_graph.json` + `physics3.json` + 16 项 `Exp3` + `.vtube.json`，归属率全为 **`1.0`**）：
    - `1_cel_nona`（赛璐璐全身透明底）：`fg=source_alpha`，`framing=full_body`，38 层，7.39s；
    - `2_chibi_q`（Q 版全身）：32 层，16.53s（注：双鞋较宽且未留宽中心缝时仍被判为 `bust_upper`，待后续对 Q 版下身细化）；
    - `3_male_jacket`（男性夹克全身）：38 层，11.63s，无误报 `tail`；
    - `4_gothic_dress`（哥特复杂礼服全身）：46 层，14.12s；
    - `5_fantasy_asym`（不对称奇幻猫耳+尾巴）：49 层，准确检出 `['animal_ears', 'tail']`，21.85s；
    - `6_watercolor_bust`（水彩柔边半身像+粉蓝水彩晕染背景）：干净剥离晕染背景，准确识别 `framing=bust_upper`（0 腿脚幻觉），30 层，23.17s；
    - `7_impasto_darkskin_catgirl`（厚涂油画深肤色猫耳+白尾+深青油画背景）：准确触发 `fg=grabcut_multicue` 完整剥离深青油画背景，识别 `art_style=painterly`、`skin_type=deep_dark`、`lighting=low_key`、`special=['tail']`，走 `painterly_region_graph` 产出 39 层，12.76s。
- **诚实分级（A / B / C）**：
  - **A（已实现且本机实测验收）**：`local_multicue_v1` 视觉理解引擎（复杂油画/水彩背景 GrabCut 抠图、自适应深肤色/光照 LAB 建模、半身构图防腿脚幻觉、猫耳/尾巴检测）、理解驱动通用分层器、`understanding.json` 契约、292 项单测与 7 风格端到端实测回读。
  - **B（已实现接口与注入单测，待本机拉取真实 VLM 权重后联调实测）**：Ollama 本地视觉大模型（`qwen2.5vl` / `qwen3-vl` / `llava`）及 OpenAI 兼容视觉端点在线推理联调（当前 devbox 无 GPU 且未下载 VLM 权重，已通过注入 VLM JSON 蓝图完成端到端链路单测验证）。
  - **C（存在已知精度边界，已如实记录）**：无 VLM 权重时，纯启发式对极宽鞋距 Q 版（`2_chibi_q`）的 `chibi_full_body` vs `bust_upper` 边界与高细节动漫 vs `painterly` 阈值仍有少量边界漂移；接入真实多模态 VLM（如本地 `qwen2.5vl:7b` / `qwen3-vl`）后可直接由 VLM 语义覆盖这些边界。

## 2026-12-31 · 亮雾炭「无界悬浮画室（Spatial Floating Atelier）」与 PS / Cubism 5.3 / Spine 全功能交互汇入（分支 `main`，待审核未提交）

- **用户需求与批准方向**：摒弃旧框架布局，基于批准的 5 屏原创「无界悬浮画室」方案调亮 1.5 档至亮雾炭（`#1C212A`/`#262C38`/`#2D3442` 悬浮烟熏玻璃岛 + 柔光舞台灯 + 薄荷青 `#5EEAD4` + 香槟金 `#F5B971`），同步支持日间白瓷浅色画室（`#EEF2F7`），并将 Photoshop（PS）、Live2D Cubism 5.3 与 Spine 的完整创作与交互能力真实接入原生 Rust Studio 引擎。
- **核心代码改动（全部保持旧 `layers.json`/`project.json` `#[serde(default)]` 向后兼容）**：
  1. **视觉体系与悬浮顶栏（`theme.rs` / `ui_workspace.rs` / `main.rs` / `ui_home.rs`）**：亮雾炭/白瓷双主题、`floating_island_frame()`、`floating_pill_frame()`、`gold_btn()`、`draw_prism_logo()`、`draw_atelier_stage_bg()`（柔光摄影棚背幕+地平线+微点阵）、`1280×720` 与 `1920×1080` 自适应平衡三胶囊顶栏、以及主窗口背景层 `LayerId::background()` 无缝底色填充（严格保留 `clear_color=TRANSPARENT` 以维持系统桌面透明浮窗桌宠）。
  2. **Photoshop（PS）图层引擎与单层精修（`inference.rs` / `psd.rs` / `paint.rs` / `main.rs` / `ui_workspace.rs`）**：实现 5 种 W3C 混合模式（`Normal`/`Multiply`/`Screen`/`Overlay`/`Add`）、剪贴蒙版（`clipping_mask`）、图层锁定（`locked`）、DrawOrder 偏移、HSV 换色 + 5 套 DIY 快捷色票、Cubism 5.3 乘算色/屏幕色；RLE PSD 导出真实写入 Photoshop 4 字节混合键（`norm`/`mul `/`scrn`/`over`/`lddg`）与剪贴标记字节，导入支持非 Normal 混合模式；新增真实紧裁 26×26 部件缩略图、`揭层验缝` 与 `2.5D 拆解` 视图滑块；`paint.rs` 补齐吸管（`Eyedropper`）、BFS 魔棒（`MagicWand` + 容差 + 清除选区）、柔边笔刷硬度与 `Alpha 锁` 并支持单层直接进入精修与 Ctrl+Z 撤销。
  3. **Live2D Cubism 5.3 与 Spine 绑定交互（`live_preview.rs` / `rig.rs`）**：新增交互式 3D 玻璃「九轴姿态球（3D Pose Trackball Sphere）」、触感化 3×3 关键形态矩阵（含已精修金框高亮）、Cubism 5.3 变形笼对称反射（`左→右镜像` / `右→左镜像`）与「四角形状合成（`synthesize_corners`）」、自适应网格密度切换（`轻量`/`标准`/`高精细`）、Spine 菱形锥体骨骼树 + 画布可拖拽双骨手臂 `IK-L`/`IK-R` 实时解析解算（`solve_two_bone_arm_ik`）、洋葱皮中性态重影（`show_onion_skin`）与 XPBD 阵风脉冲（`trigger_physics_gust`）。
  4. **Spine/Cubism 曲线时间轴、面捕画中画与声音音波球（`motion.rs` / `face_capture.rs` / `pet_center.rs` / `production.rs`）**：`motion.rs` 实现可直接在画布拖拽关键帧菱形的贝塞尔曲线图（显示三次贝塞尔切线臂）、多轨道 `≡ 摄影表（Dope-Sheet）` 切换、段缓动一键互转（`线性`/`★ 缓入缓出`/`阶梯` + 自动同步 `.motion3.json` SDK 计数）、2.5D 角色洋葱皮开关及右侧「实时面捕画中画」卡片，并修复 `motion-left` 在加载轨道后无上限扩张的布局缺陷；`pet_center.rs` 新增响应唇形振幅的 3D 环形「语音能量音波球」；清除全项目 Linux CJK 缺字方框（`□`）。
- **真实命令与实测证据（Linux x86_64，无外网）**：
  - `python3 scripts/check_native_redlines.py` → 退出码 **`0`**（44 Rust / 60 Go 文件，0 禁令、5/5 隐私授权门禁、15 个 P0 守卫模块 0 生产 `.unwrap()`）。
  - `(cd native/studio && cargo test --locked)` → 退出码 **`0`**（**`95 passed; 0 failed`**，新增 `ps_blend_modes_clipping_mask_and_hsv_recolor_work`、`alpha_lock_eyedropper_and_magic_wand_work`、`cubism_warp_mirror_and_corner_synthesis_are_exact`、`spine_two_bone_arm_ik_reaches_reachable_target`、`converts_segments_between_linear_bezier_and_stepped_validly` 5 项核心测试，0 告警）。
  - `(cd native/studio && cargo build --locked --release)` → 退出码 **`0`**（**0 warnings**，耗时 `35.98 s`）。
  - `./native/studio/target/release/pygmalion-studio --audit-25d scratch/nona_run/sem_layers/layers.json scratch/audit_v5_atelier_nona` → 退出码 **`0`**（Nona 43 语义层 / `3,747` 顶点 / `5,880` 三角面，全 42 帧姿态翻转三角 **`0`**，9 条 XPBD 链 3,600 帧 NaN **`0`**，512px 软栅最大帧时 **`7.37 ms`**）。
  - **Xvfb 双分辨率实机 GUI 验收与逐张人工回读**（`scratch/capture_v5_atelier_gui.py`，输入 Nona 43 层 PSD `pygmalion-5HUKai.psd`，三轮迭代抓图回读）：`1280×720`（创作分层+PS检查器、2.5D 深度拆解、绑定网格+变形笼+双骨 IK+姿态球、贝塞尔曲线+切线臂+面捕画中画、多轨道摄影表 Dope-Sheet、桌宠中心+3D 语音音波球、日间白瓷浅色画室）与 `1920×1080`（创作分层、绑定全叠加态）共计 9 张实机截图全部回读通过，0 缺字、0 重叠、0 裁切（产物：`v5_live_1_create_layers_720p.png` ~ `v5_live_9_rig_1080p.png` 与画廊 `pygmalion_v5_atelier_live_delivery.md`）。
- **诚实分级（A / B）**：
  - **A（已实现且本机实测验收）**：亮雾炭/日间白瓷悬浮画室全模块 UI、PS 混合模式/剪贴蒙版/HSV/乘算屏幕色/RLE PSD 写出/单层画笔吸管魔棒 Alpha 锁、Cubism 5.3 姿态球/3×3 变形笼镜像与四角合成/网格密度/洋葱皮、Spine 菱形骨骼/双骨手臂 IK/贝塞尔曲线与多轨道摄影表、桌宠 3D 音波球与双分辨率实机验收。
  - **B（已实现待宿主机验收）**：Windows DWM / macOS Quartz 合成器透明桌面浮窗逐像素透明抠底、真实物理摄像头高帧率面捕以及官方 Cubism Core（`live2d-py`）宿主端 `.moc3` 逐像素回放。

## 2026-12-30 · 全自动 Live2D 生产闭环、原生透明桌面浮窗桌宠、专业深灰主题与算法/质检升级（分支 `main`，待审核未提交）

- **核心交付范围（对应用户「从素材到可部署运行的 Live2D 模型全自动生成」最低要求与桌宠直出桌面需求）**：
  1. **全自动端到端构建与质检 CLI（`scripts/studio_build_deploy.py` + `scripts/test_studio_build_deploy.py`）**：串联立绘 Pre-Flight 适格性预检 → 52 槽位语义分层与隐藏件补全 → LayerIR 契约与揭层（`+10px`）验缝 → `Live2DBuilder` 自适应网格/变形器/60fps 物理/表情/动作/`.moc3`/`.model3.json`/`.vtube.json` 编译 → `.motion3.json` SDK 严格计数校验与 UV/纹理探针 → Viewer 级模型差异比对（`diff`）。
  2. **原生 Rust 管线桥接（`native/studio/src/pipeline_bridge.rs`）**：提供即时纯 Rust Pre-Flight / LayerIR+揭层（`+10px`）验缝、异步流式 6 阶段构建进度、修改脏状态追踪与编译后自动同步至绑定器、桌宠中心与导出弹窗，已纳入 `scripts/check_native_redlines.py` 0 生产 `.unwrap()` 守卫。
  3. **原生系统桌面透明无边框浮窗桌宠（`native/studio/src/floating_pet.rs` + `main.rs` `clear_color=TRANSPARENT`）**：基于 `eframe 0.33` 次级 `ViewportBuilder`（`decorations(false)`、`transparent(true)`、`always_on_top`、`mouse_passthrough`、`OuterPosition`）直接将角色部署至系统桌面，支持 60 FPS 自由漫步、边缘折返、拖拽抛落重力缓冲、双击跳跃、摸头互动、边缘探头、气泡字幕与右键快捷菜单；零 Electron / WebView 依赖，无需预装 `live2d-py` 即可直出，并与 Windows `native_window.py` 宿主双轨并存。
  4. **专业中性深灰工作台与全流程入口（`theme.rs` / `ui_workspace.rs` / `rig.rs` / `pet_center.rs`）**：升级深色主题为中性工作台炭灰（`#14151B`/`#1D2029`/`#242834` 与中性棋盘格），避免蓝紫色偏影响立绘选色；模式 1 增加 Pre-Flight 卡、LayerIR/揭层验缝卡与「`⚡ 全自动生成模型`」一键闭环；模式 2 增加 6 组变形器与部件层级树、`±0.5`（`±15°`）中间态质检快选及一键编译 CTA；模式 5 增加运行时验收/模型 Diff 卡与「`🚀 直出系统桌面`」主按钮；顶栏与导出弹窗均提供一键编译与直出桌面入口。
  5. **运动引擎与 SDK 契约升级（`param_mixer.rs` / `motion.rs` / `live_preview.rs`）**：按 Cubism 官方 12 步评估顺序重构 `ParamMixer::resolve`，新增 `MixBlend::{Replace, Add, Setup}` 轨道混合模式与「动作眼部曲线与自动眨眼严格互斥」；`motion.rs` 导出自动回写精确 `CurveCount / TotalSegmentCount / TotalPointCount / UserDataCount / TotalUserDataSize`；`live_preview.rs` 补齐三段式手臂手腕末梢联动旋转。
- **真实命令与实测证据（Linux x86_64，无外网）**：
  - `python3 scripts/check_native_redlines.py` → 退出码 **`0`**（44 Rust / 60 Go 文件，0 禁令、0 本地 Web/Tauri 残留、5/5 授权门禁、15 个 P0 模块 0 生产 `.unwrap()`）。
  - `(cd native/studio && cargo test --locked)` → 退出码 **`0`**（**`90 passed; 0 failed`**，含新增 `pipeline_bridge` 2 项、`floating_pet` 2 项、`param_mixer` 2 项、`motion` 1 项共 +7 项单测）。
  - `(cd native/studio && cargo build --locked --release)` → 退出码 **`0`**（**0 warnings**）。
  - `(cd api && go test -count=1 ./...)` → 退出码 **`0`**（`live2d-api` / `config` / `handlers` / `services` 全绿）。
  - `.venv-verify/bin/python -B -m pytest -q -p no:cacheprovider scripts/test_studio_build_deploy.py drivers/live2d_runtime core live2d_builder tests` → 退出码 **`0`**（**`485 passed, 2 skipped`**）。
  - **Nona 单张 PNG 全自动端到端实跑**（`scripts/studio_build_deploy.py build --input docs/assets/demos/nona_input.png --out /tmp/nona_final_e2e --name Nona --quiet`）：退出码 **`0`**，总耗时 **`19.23 s`**；Pre-Flight `PASS`（正脸对称 `97.2%`）；LayerIR `PASS`（`40` 层、`8` 隐藏件、覆盖率 `99.99%`、重组 PSNR `31.55 dB`、揭层 `+10px` 露洞 `5.8%`）；网格/绑定编译产出 **`40` 网格 / `4,073` 顶点 / `5,609` 三角（0 漏盖 / 0 退化 / 0 非流形边） / `24` 变形器 / `49` 参数 / `28` 表情 / `12` 物理链 / `Nona.moc3`（`248,512 B`） / `Nona.model3.json` / `Nona.vtube.json` / `9/9` 动作 SDK 计数全通过 / `uv_mask_probe.passed=True` / `validation_valid=True` / `native_25d_ready=True`**；`diff` 自检 `identical=true`。
  - **Nona 2.5D 实时审计与 RLE PSD 回读**（`pygmalion-studio --audit-25d` / `--psd`）：退出码 **`0`**；40 层（`3,206` 顶点 / `4,888` 三角）全 42 姿态 **0 翻转三角**，512px CPU 软栅最大帧时 `9.08 ms`，9 条 XPBD 链 3,600 帧 **0 NaN**；RLE PSD `1.8 MB` 实机回读正常。
  - **Xvfb 实机 GUI 截屏与逐张人工回读**：在 `1280×720` 与 `1920×1080` 分别验证模式 1、模式 2、模式 3、模式 5、原生透明无边框浮窗桌宠次级视口弹出与导出弹窗，排版清晰无截断/溢出（截屏产物：`v3_live_1_create_layers_720p.png` ~ `v3_live_8_rig_deformer_1080p.png`）。
- **诚实分级与待宿主验证项（A / B）**：
  - **A（已实现且本机实测验收）**：单张立绘 → 52 槽分层 → LayerIR/揭层验缝 → 自动网格/变形器/物理/`.moc3`/`.model3.json`/`.vtube.json` 全自动编译、2.5D 9 方向零翻转渲染、Cubism 12 步混合/SDK 动作计数、中性深灰 UI 与原生浮窗桌宠 Linux Xvfb 弹出。
  - **B（已实现待宿主机完整验收）**：`Nona.moc3` 在官方 Cubism Core（`live2d-py`）逐像素验收（本机未装 `live2d-py`，`cubism_runtime_ready=false` 如实上报）；Windows DWM / macOS Quartz 合成器下透明浮窗桌宠 `alpha=0` 逐像素抠底与多屏 DPI 实机回归（已补齐 `eframe::App::clear_color = TRANSPARENT`，待 Windows 真机最终目检）。

## 2026-12-29 · README 重构、核心技术原理可视化与 Nona 端到端实拍案例（分支 `main`，待审核未提交）

- **背景与目标**：按用户在 `main`（`784bc55`）上重构开源首页并控制整体篇幅精炼的要求，使用用户提供的 **Nona** 立绘实跑当前完整自动化管线，将真实产物、技术原理图与精简版中英文 README 落盘至工作区，待用户审阅后再提交。
- **Nona 端到端真实运行记录（Linux x86_64 纯 CPU、无外网）**：
  - **输入提取**：从用户上传的 Cubism 视口图提取并清理棋盘格背景生成 `docs/assets/demos/nona_input.png`（`512×768 RGBA`，前景占比 `25.2%`）。
  - **生产语义分层 + 遮挡补全（`SemanticSegmenter(model_type="isnet")` → `semantic_alpha_gated_color` + `LayerComposer`）**：产出 **43 层**（含自动合成 `eyelid_left/right`、`mouth_cavity`、`cheek`、`tear_left/right`、`skirt_inner` 等），静止重组 `composite_preview.png` 回读一致。
  - **工作台 52 槽位桥（`scripts/studio_segment_52.py` → `self_split_52`）**：退出码 `0`，耗时 **`6.11 s`**，YuNet 检出人脸，产出 **40 层**（20 目录组、68 参数、8 隐藏件、19 物理组 60fps、16 Exp3、9 动作）。
  - **网格、绑定与 `.moc3` 编译（`Live2DBuilder`）**：43 个 ArtMesh 总计 **2,915 顶点 / 4,049 三角形**，漏盖像素 **`0`**、退化 **`0`**、非流形边 **`0`**、最大长宽比 `11.47`（`< 12.5`）；编译 **32 个变形器**（22 Warp + 10 Rotation）、28 表情、10 动作（145 曲线）及 `Nona.moc3`（`232,128 B`）；因本机未装 `live2d-py`，`Cubism=False` 如实报错未假绿。
  - **纯原生 Rust 2.5D & PSD（`pygmalion-studio --audit-25d` / `--psd`）**：退出码 `0`；RLE PSD `1.9 MB`；43 层（3,747 顶点 / 5,880 三角）在 42 帧全姿态实测 **0 翻转三角**、CPU 软栅最大帧时 **`7.13 ms`**、9 条 XPBD 链 3,600 帧 **0 NaN**；并于 Xvfb `1280×720` 实机打开 Nona 43 层 PSD 截得 `docs/assets/screenshots/workbench.png`。
- **新增/更新的文档与视觉资产（全部经 `view_file` 人工回读核验）**：
  - 文档：`README.md`（精简至 226 行，彻底移除过期 `web/` 与 Tauri 说明）、`README.en.md`（192 行同步英文版）、`docs/algorithms/intelligent-layering.md`、`docs/algorithms/mesh-generation.md`、`docs/algorithms/rigging-and-25d.md`。
  - 真实产物图与原理图：`docs/assets/branding/banner.png`、`docs/assets/demos/nona_input.png`、`docs/assets/demos/nona_e2e_pipeline.png`、`docs/assets/demos/nona_live_motion.gif`（`448 KB`，24 帧）、`docs/assets/algorithms/nona_layering_amodal.png`、`docs/assets/algorithms/nona_mesh_parts.png`、`docs/assets/diagrams/architecture_pipeline.svg`、`docs/assets/screenshots/workbench.png`。
- **工程验收**：
  - 5 篇文档共计 **75 处**本地图片与相对链接校验：缺失 **`0`**。
  - `python3 scripts/check_native_redlines.py` → 退出码 **`0`**；`git diff --check` → 退出码 **`0`**。
- **诚实边界（A/B）**：Nona 实跑、全部图表回读与链接/红线检查达 **A**；`Nona.moc3` 的官方 Cubism Core 逐像素加载验收（需 `live2d-py`）及 Windows 真机安装保持 **B（待宿主机验收）**，并已在 README 如实说明 Nona 齐耳短发在 `±28°` 极端转头+仰俯组合下的局部水平接缝。

## 2026-12-29 · 全分支全面盘点、冲突消解与合并至 `main`（`origin/main@be93773` + `feat/native-studio-ux-ia@b189da4`）

- **全部分支审查结论（本地 5 个 + 远端 19 个分支逐一核对）**：
  - **核心双主线合并**：将远端 `origin/main`（`be93773`，`271673b` 之后新增 42 项高精度分层/绑定/远眼透视/物理/图集修复）与 `feat/native-studio-ux-ia`（`b189da4`，严格包含 `feat/a-grade-core-breakthrough` 与旧本地 `main` 的 3 个提交 + 纯原生架构/双主题/动画启动页/命令面板/UX-IA 全面优化）以 `--no-ff` 合并至本地 `main`。
  - **已包含/已合并无需重复合并（16 个远端/本地分支）**：`origin/codex/native-studio-migration`、`origin/codex/studio-production-013`、`feat/native-studio-polish`（本地与远端）、`origin/dev/20261219`、`origin/feat/generation-task-recovery`、`origin/trae/agent-{8b7501c4c028872a,TPnisX,b579c0bcecef553a,gSzzrG,xL2pzO}`、`origin/dependabot/{actions/setup-node-7.2.0,actions/setup-python-7.1.0}` 均为 `origin/main` 祖先；`origin/trae/agent-GUChYm`（`5bb3b81`）的 51 行 `README.md` 增量与 `origin/dependabot/{softprops/action-gh-release-3.1.0,web/next-16.5.2,pip/opencv-python-gte-5.1.0.95}` 内容均已在 `origin/main` 中落地。
  - **已过时实验分支刻意不合入（1 个本地分支）**：本地 `dev/20261219`（`52123c3`，落后 `origin/main` 427 个提交）曾将 `ParamAngleX/Z` 改为非标准 `[-90, 90]` 并修改已移除的 `web/lib/live2d-params.ts`，与 `origin/main` 校准的 Cubism 标准 `[-30, 30]` 与远眼透视基线冲突，保留为历史参考未合入。
- **冲突消解与耦合修复明细（8 个内容冲突 + 6 个 `web/` 纯原生清理 + 3 处跨分支耦合修复）**：
  1. `live2d_builder/exporter/moc3_pipeline.py`：保留 `origin/main` 经 `test_head_projection.py` 与九姿态基准验证的 Cubism 轴向符号及透视缩放公式（`HEAD_SHIFT_X/Y/HEAD_DEPTH_SPANS` 与 `z = -(dx*sin_x - dy*sin_y)`）。
  2. `core/segment_engine/composer.py`：保留 `feat/native-studio-ux-ia` 的全身模式颈部/下巴/衣领运动补全与 `origin/main` 的人像颈部/下颌约束守卫；闭眼合成保留 `origin/main` 经 `test_eyelid_arc.py` 验证的 `_lid_skin` 与 `_closed_lash_coverage(local_solid)`。
  3. `core/segment_engine/part_split.py`：保留 `origin/main` 经 `test_iris_colour.py` 验证的 `_chromatic_iris` 彩色虹膜与暗睫毛分离逻辑。
  4. `live2d_builder/mesh/generator.py` & `live2d_builder/mesh/test_mesh_quality.py`：合并保留 9 点关节环、脸部五官特征环、颈领铰链带与 `origin/main` 的手掌/小手长轴中线布点，并保留两边全部网格单测。
  5. `live2d_builder/physics/config.py` & `core/segment_engine/standard_hierarchy.py`：合并保留 `origin/main` 独立的纵向回摆链（`HairPitch` / `HairPitchBack` / `HairPitchSide`），修复合并引入的变量名回归 `has_generic_front -> generic_front_layers`，并在 `standard.cdi3.json` 参数目录补齐 `ParamHairSwingFrontL/R` 与 `ParamHairPitch/Side/Back` 声明。
  6. `scripts/release_policy.py` & `scripts/test_build_desktop_bundle_prune.py`：合并保留 `origin/main` 的 `APP_RESOURCES` 白名单与 `feat/native-studio-ux-ia` 的 `FORBIDDEN_WEB_SUFFIXES` + 更严格开发者路径正则；更新 `copy_app_tree` 测试夹具使用合规的 `prompts/qa.md` 与 `templates/export_rules.md`。
  7. `web/` 清理：按纯原生架构决定移除合并带入的 4 处修改/删除冲突文件与 2 个新增 `web/lib/use-pointer-gaze*.ts` 文件。
  8. `docs/audit/EXECUTION_LOG.md`：完整保留双方所有审计记录，无条目丢失。
- **合并后全栈实测验证（全部退出码 `0`）**：
  - `python3 scripts/check_native_redlines.py` → 退出码 **`0`**（42 Rust / 60 Go 文件，0 禁令/非回环 URL/本地 Web/Tauri 残留，5/5 授权门禁，13 个 P0 守卫模块 0 生产 `.unwrap()`）。
  - `cargo test --locked --manifest-path native/studio/Cargo.toml` → 退出码 **`0`**（**`83 passed; 0 failed`**，0 warning）。
  - `cargo build --locked --release --manifest-path native/studio/Cargo.toml` → 退出码 **`0`**（`39.33s`，0 warning）。
  - `(cd api && go test -count=1 ./...)` → 退出码 **`0`**（`live2d-api`、`config`、`handlers`、`services` 4 个测试包全绿）。
  - `.venv-verify/bin/python -B -m pytest -q -p no:cacheprovider drivers/live2d_runtime core live2d_builder scripts tests` → 退出码 **`0`**（**`522 passed, 2 skipped`**；2 项跳过：`test_hair_roll.py:70` 需 Node 23+、`test_pet_runner.py:7` 缺 `pygame`）。
- **证据等级与状态**：**A**（全栈 Rust/Go/Python 编译、单元测试与红线门禁实测全通过）；本地 `main` 已完成无损快进合并提交，待用户确认后推送至 `origin/main`（及按需清理已合并的旧分支）。

## 侧转远眼收窄

yaw02 使用 ISNet CPU 全量构建和四缓冲原生验证，输出九姿态统计及模型差异包。512 项测试和 4 子测试通过。正面左右响应比仍为 1.00，横转极值近眼与远眼比为 2.18、2.21。详见 [九姿态对照](EYE_YAW_BENCHMARK.md) 与 [研究方法](RESEARCH_METHODS.md)。

## 原生遮罩缓冲区与参考基线修正

Linux DISPLAY=:0，live2d-py 0.8.1，400×600。私有 studio-check/eye-region.py 与 eye-buffers.py 在用户参考模型上实测 1、2、3、4、6、8 个遮罩缓冲区，正面最小眼开度下视线响应依次 362、19、18、20、20、18。单缓冲时可见虹膜越过闭眼线，多缓冲明显缓解。选择 4 为保守默认，未证明最优。maskcompare.py 单缓冲与四缓冲各 18 帧，参考全画面每帧约 2.6 万像素通道变化 ≥8，候选 arc01 同阈值 0。mask4-gate.py 各 45 帧，见 reference-mask4-gate.json 和 candidate-mask4-gate.json。run_matrix(scan_parameters=True) 从 arc01 包回读，review_required，mask_buffer_count=4。audit-playback.py 解码 30 段 1110 帧，两次静态回读一致，退出 0。pytest drivers/live2d_runtime core live2d_builder scripts tests 退出 0，510 项和 4 子测试通过。见 mask4-playback.log、mask4-tests.log、mask-budget-comparison.png。

## 眨眼与视线联动检查

Linux DISPLAY=:0，400×600 原生运行时。studio-check/eye-gate.py 对参考和 arc01 分别渲染横转三档、双眼开度从最小到默认三档、中央与四个对角视线，共各 45 帧。按五帧任一通道极差 ≥8 统计像素。最小开度正面和两侧参考 362/226/226，样例 0/0/0。仅作复核。volatile-build.py blinkgate 以 docs/assets/demo_input.png 和 ISNet CPU 专业构建，退出 0，blinkgate.json 与 candidate-eye-gate.json 逐字节一致，结果无新增复核项，原补绘与分层问题保留。临时包 unzip -tq 和 audit-playback.py 通过，30 段 1110 帧，两次静态回读相同。未持久化重复模型。pytest drivers/live2d_runtime core live2d_builder scripts tests 退出 0，508 项和 4 子测试通过。见 blinkgate.log、blinkgate-tests.log、reference-eye-gate.json。

## 闭眼弧线连通性

Linux DISPLAY=:0，ISNet CPU，docs/assets/demo_input.png。私有 studio-check/arc-run.sh 在临时内存中构建 arc01，退出 0。43 PNG、PSD 41 像素层回读，静态合成与 iris02 相同。完整包与精简 ZIP 校验通过，持久保留 arc01-model.zip 的运行模型与质量报告，未保留本次分层和动作录像。audit-playback.py 解码 30 段 1110 帧，两次静态回读相同，32 项待复核，真人和桌宠未运行。arc-sweep.py 从 lash02 和 arc01 包加载各 90 帧，680×1020，三个横转角、六档眼睛开度及五种视线，闭眼视线无响应。正面闭眼 [159:167,350:390] RGB 均值<128 的主睫毛由两段接成一段，周边仍有杂点。全睁正面变化 16 像素，横转 -30/+30 变化 129/123 像素。pytest drivers/live2d_runtime core live2d_builder scripts tests 退出 0，507 项及 4 子测试通过。详见 arc01-tests.log、arc01-audit.log、arc-sweep.log 和 arc01-pair.png。

## 上睫毛归属与闭眼残线

Linux DISPLAY=:0，ISNet CPU，docs/assets/demo_input.png。私有 studio-check/lash-run.sh 在 /dev/shm 构建 lash02，退出 0。完整 ZIP 校验后仅持久保存 lash02-model.zip，去除 actions 录像及动作目录，保留模型、分层和质量报告。lash-source.py 对比 lidtone02，左 13 右 29 原画像素从脸层转至眼白，颜色相同，静态合成一致。lash02-pair.png 的放大闭眼图上方 y=12:35、x=103:169 和 306:372，RGB 均值小于 112 的像素分别 28 → 10、187 → 13。lash01 与 lash02 六档样例画面相同，短弧过滤的效果只在合成测试中验证。lash-sweep.py 从两个 ZIP 回读各 90 帧，闭眼切换视线无响应。680×1020 正面全睁差异 192 像素，横转 ±30° 时约 3.3 万像素有通道差异，HeadRig 网格坐标随眼部重算。lid-audit.py 相对 iris02 原生静止帧 246 像素变化，43 PNG 和 PSD 41 像素层回读。audit-playback.py 解码 30 段 1110 帧，两次静态回读一致，32 项待复核，真人及桌宠未运行。pytest drivers/live2d_runtime core live2d_builder scripts tests 506 项和 4 子测试通过。详见 lash02-tests.log、lash02-audit.log、lash-sweep.log。

## 眼睑肤色衔接

Linux DISPLAY=:0，ISNet CPU，docs/assets/demo_input.png。临时内存目录无法跨命令回读，私有 studio-check/lid-build.py lidtone02 在同一会话内完成全流程、校验并复制候选 ZIP 与质量报告，退出 0。保留日志 lidtone02.log、lidtone-pair.png。lid-boundary.py 以 iris02 的脸层及眼部素材重新合成，双眼 alpha 不变，3×3 腐蚀边界上脸层不透明且旧眼睑 R>200、脸 R>220 B<230 的位置，RGB 平均绝对差左 119 点 7.43 → 2.57，右 113 点 8.30 → 1.77。lid-audit.py 校验 43 PNG、PSD 41 像素层，静态合成一致，400×600 原生静止帧 50 像素变化，最大通道差 3。pytest drivers/live2d_runtime core live2d_builder scripts tests 退出 0，504 项及 4 子测试通过，见 lidtone01-tests.log。audit-playback.py 与 unzip -tq 通过，30 段 1110 帧及两次静态回读通过自动检查，32 项待复核，真人及桌宠未运行。

## 半眨眼虹膜形状

Linux DISPLAY=:0，ISNet CPU，docs/assets/demo_input.png。私有 studio-check/reference-blink.py 离屏观察参考模型 400×700 双眼开度 0 至 1 的五档画面，仅定性对照。rig-only-face.py iris01 和 production.py iris02 的 blink-current.py 六档图像一致，后者全流程退出 0。iris-sweep.py 测 smile03 与 iris02 各 90 帧，680×1020，横转 ±30° 和 0°，六档开度，中心和四个对角视线。开度 0、1 逐像素一致，闭眼视线响应为零。正面开度 .5 视线变化超过 8 的像素 362 → 400，眼部横带 [130,195) 外未检测到响应，不能排除眼角局部瑕疵。见 iris-sweep.log、iris-pair.png 和 iris-yaw.png。pytest drivers/live2d_runtime core live2d_builder scripts tests 退出 0，503 项及 4 子测试通过，见 iris02-tests.log。iris-audit.py iris02 校验 43 PNG、PSD 41 像素层，静态合成与原生静止帧一致。audit-playback.py iris02/validation 和 unzip -tq iris02/delivery/Character-candidate.zip 退出 0，30 段 1110 帧和两次静态回读自动检查通过，32 项待复核，真人和桌宠未运行。

## 细闭口线的张嘴轮廓

Linux DISPLAY=:0，ISNet CPU，docs/assets/demo_input.png。私有 studio-check/rig-only-face.py 复用 fringe02 图层，smile01 微笑偏尖，smile02 采用四次项。production.py smile03 全量运行退出 0。face-study.py 九格与 smile02 一致，见 smile03-face.png 和 smile03-compare.png。smile-sweep.py fringe02 smile03 每版 680×1020，表情和宽度各三档，开度 0 至 1 步长 .05，共 189 帧，九个闭口帧逐像素一致。中性最大开度网格边缘/中央高度 12.07/14.79 → 7.65/12.92。局部 R-G>60 且 alpha>128 计数相邻帧最大回落 3 → 4，不能据此确认连续语音平滑性。见 smile-sweep.log。pytest drivers/live2d_runtime core live2d_builder scripts tests 退出 0，502 项和 4 子测试通过，见 smile03-tests.log。smile-audit.py smile03 校验 43 PNG、PSD 41 像素层，静态合成和原生静止帧一致。audit-playback.py smile03/validation 及 unzip -tq smile03/delivery/Character-candidate.zip 退出 0，30 段 1110 帧和两次静态回读通过自动检查。32 项待复核，真人及桌宠未运行。

## 下颌描边的像素归属

Linux DISPLAY=:0，ISNet CPU，docs/assets/demo_input.png。私有 studio-check/production.py fringe02 和 pytest drivers/live2d_runtime core live2d_builder scripts tests 退出 0，493 项和 4 子测试通过，见 fringe02.log、fringe02-tests.log。fringe01 因依赖可选 jaw 信息未生效。fringe-check.py neck07 fringe02 核对原颈层 x=288..311 每列首像素与下方三行处 RGB 平均绝对差 19.125 → 1.5。21 像素随脸层移动，脸和颈的 4598、501 个来源像素 RGB 与输入一致，静态合成相同。fringe-audit.py fringe02 校验 43 PNG、PSD 41 像素层，原生静止帧变化 68 像素，最大通道差 89。jaw-sweep.py 和 jaw-small.py 沿用上节扫描范围，680×1020 和 400×600 各 183 帧固定区 alpha<128 累计 2 → 0 和 0 → 0。jaw-grid.py 25 姿势 1 → 0。见 fringe02-sweep.log、fringe02-small.log、fringe-compare.png。audit-playback.py fringe02/validation 与 unzip -tq fringe02/delivery/Character-candidate.zip 退出 0，30 段 1110 帧及两次静态回读通过自动检查。32 项待复核，真人与桌宠未运行。

## 抬头转向时的颈后重叠

Linux DISPLAY=:0，ISNet CPU，docs/assets/demo_input.png，私有 studio-check/production.py neck07 与 pytest drivers/live2d_runtime core live2d_builder scripts tests 退出 0，492 通过另 4 子测试，见 neck07.log、neck07-tests.log。jaw-sweep.py 与 jaw-small.py 比较 neck06 和 neck07，Y=30、25、20，X=-30 至 30 步长 1，680×1020 [198:223,288:383] 和 400×600 [116:131,169:225] 累计 alpha<128 像素分别 65 → 2、12 → 0。见 neck07-sweep.log、jaw-small.log、jaw-detail.png。jaw-grid.py 旧 25 姿势 5 → 1。jaw-next.py neck07 校验 43 PNG，PSD 41 像素层，静态合成与颈部和双侧后发源像素相同，原生静止帧变化 10 像素，最大通道差 5。audit-playback.py neck07/validation 和 unzip -tq neck07/delivery/Character-candidate.zip 退出 0，30 段 1110 帧，两次静态回读一致。32 项待复核，真人和桌宠未运行。

## 下颌与颈侧遮挡

Linux DISPLAY=:0，ISNet CPU，docs/assets/demo_input.png。私有 studio-check 下 production.py neck06 退出 0，日志 neck06.log。neck02 只收窄颈部时露底增多，neck03 后发向上延长仍露底，neck04 延长上衣遮住脸部，neck05 只在脸下延长后发仍有缝。neck06 同时在衣领下保留重叠。jaw-grid.py flowtone neck06 原生 680×1020，XY 各 -30 至 30 步进 15，取 [198:223,288:383] alpha<128，累计 38 → 5，双 +30 时 1 → 3。详见 jaw-grid.log 和 jaw-comparison.png。颈部补绘 1368 → 923，颈部和双侧后发源像素 522、8648、8676 全部相同。jaw-audit.py neck06 校验 43 PNG 和 PSD 41 像素层，静态合成相同，400×600 原生静止帧 163 像素变化，通道最大差 39。pytest drivers/live2d_runtime core live2d_builder scripts tests 退出 0，491 通过另 4 子测试，见 neck06-tests.log。audit-playback.py neck06/validation 和 unzip -tq neck06/delivery/Character-candidate.zip 退出 0，30 段 1110 帧，两次静态回读一致。32 项待复核，真人和桌宠未运行。已按授权清理十个旧实验目录。

## 后发内缘衔接

Linux Xvfb，ISNet CPU，私有 production.py 依次构建 contourhair、flowhair、flowguard、flowtone。flowhair 过度收缩较粗发束，原有测试失败，恢复按粗细保留重叠区。flowguard 两侧补绘评分较高但中性杂点增多，采用 flowtone。inspect-contour.py 比较 taper05 和 flowtone，在 284 至 323 行双侧单像素宽横截面数从 9/33 降至 1/0，补绘内容分数 0.7680/0.7125 至 0.8069/0.7864。flow-metrics.py 验证后发源像素与静态合成不变。43 PNG 校验，PSD 41 像素层。tone-report.py 对照原生 400×600 静止帧，991 像素变化，平均绝对通道差 0.00517，最大 114。见 studio-check/hair-flow-comparison.png。tone-check.py 和 edgealpha.py 在侧倾 +25 度、纵向 0.20 至 0.30 相对 0 时，680×1020 的肩区有一像素从 alpha>240 到 <15，属于 221 像素的八连通透明区。400×600 和 540×810 未检出。pytest drivers/live2d_runtime core live2d_builder scripts tests 通过 489 项和 4 子测试。 audit-playback.py flowtone/validation 解码 30 段 1110 帧，另两项静态回读一致，ZIP 校验通过。32 项待复核，真人和桌宠未运行。

## 长后发遮挡区纹理

Linux Xvfb，LIVE2D_MODELS_DIR 指向工作区已有权重，ISNet CPU，python -B ../studio-check/production.py taper01 至 taper05。第一版过细且 3 个短层测试失败，恢复短层原处理。第二版沿主方向连接发束，第三版沿发束插值，第四版端点连续取样，第五版对色相集中的发束抑制灰线。taper-metrics.py taper05 对比 edge03，源像素及合成差异 0，补绘像素从 7251/7257 至 3503/3522。taper-color.py 测得补绘内容分数 0.5303/0.5189 至 0.7680/0.7125。行 230 至 294 补绘区 RGB 均值大于 100 且通道极差小于 35 的像素从第四版 256/266 至第五版 13/33。taper-frames.py taper05 在 680×1020 侧倾 0、±25 度、纵向 ±1 与 ±0.25 的组合中，中央肩区未见 alpha 从 >240 到 <15，回中差异 0。见 studio-check/shoulder-compare.png。相较 lockcap 的 400×600 静止帧变化 4182 像素，平均绝对通道差 0.02467，最大 33。43 PNG 校验，PSD 41 像素层。pytest drivers/live2d_runtime core live2d_builder scripts tests 通过 486 项和 4 子测试。 audit-playback.py taper05/validation 解码 30 段 1110 帧，另两项静态回读一致，ZIP 校验通过。右侧后发仍标记补绘复核，32 项待复核，真人及桌宠未运行。

## 后发和侧后发纵向物理

Linux Xvfb。私有 hair-build.py locks 后对长发网格外延控制点增加位移上限，重新运行 hair-build.py lockcap。两版 physics3.json 相同。locktrace.py edge03/locks-rig 在 60 Hz 一秒正弦点头，前、后、侧纵向参数峰峰值为 0.5670、0.4413、0.5048，三条横摆为零，停止 180 帧后回中。lockcap 参数扫描确认三条纵向参数均有可见响应。lock-frames.py 在 680×1020 侧倾 0、±25 度并组合俯仰与横摆，纵向参数 ±1、±0.25 相对 0，中央肩部区域 x=[265,415)、y=[220,280) 无 alpha 从 >240 变成 <15 的像素，顶部 130 行至多 3 像素变化，回中差异 0。见 studio-check/lock-extremes.png，肩外侧模糊仍明显。cmp 与 gentle 版 rest.png 相同。 pytest drivers/live2d_runtime core live2d_builder scripts tests 通过 480 项和 4 子测试，含网页求解器五档测试。audit-playback.py edge03/lockcap-validation 解码 30 段 1110 帧，另两项静态回读一致。ZIP 校验通过。32 项待复核，真人及桌宠未运行。

## 前发小幅回摆

Linux Xvfb，60 Hz。私有 low.cjs 在网页物理求解器上调整前发摆链，归一化位置上界从 90 降至 6，横向归零阈值从 0.09 降至 0.006。hair-build.py gentle 后使用 NativePreview 对照参考。tempo.py 七档正弦和 pulsenod.py 三档单次动作参与调参，峰值时刻和最后超出绝对峰 5% 的时刻误差均不超过 1 帧。单次 48/72/96 帧动作结束后的末次超阈帧偏移由 34/15/29 变为 50/46/44，参考 49/46/43。独立 holdnod.py 负半幅 sin⁴ 输入 39/63/87 帧，参考与新版绝对峰均为 31/44/56，末次超阈帧偏移旧版 83/10/36、新版 48/41/21、参考 48/41/20。见 studio-check/gentle-response.png。与 settle 版 cmp 比较 moc3 和 rest.png 一致。pytest drivers/live2d_runtime core live2d_builder scripts tests 通过 478 项及 4 子测试，包含 Node 24 五档物理测试。未测 WebGL。 audit-playback.py edge03/gentle-validation 解码 30 段 1110 帧，另两项静态回读一致，ZIP 校验通过。32 项待复核，真人和桌宠未运行。

## 前发回摆时序

Linux Xvfb，私有 nod.py、tempo.py 与 pulsenod.py 通过 NativePreview 读取 60 Hz 物理参数。前 120 帧暖机，结束后采样 180 帧。nod、tempo 两版在 90 和 105 帧周期有回摆过长问题，均未采用。hair-build.py settle 采用七档校准结果。周期 30/45/60/75/90/105/120 帧，参考 FrontHairY1 绝对峰帧为 20/46/30/33/10/10/10，新 ParamHairPitch 为 20/46/30/34/10/10/11。停止输入后最后超过自身绝对峰 5% 的帧偏移，参考 46/42/55/55/55/54/54，新版 42/41/53/55/54/53/38。独立单次 0.75 倍正弦平方输入 48/72/96 帧，参数相关系数由 0.805/0.818/0.825 变为 0.974/0.954/0.926，末次超阈参考 49/46/43，新版 34/15/29。见 studio-check/hair-response.png。与 pitch 版 cmp 比较 moc3 和 rest.png 一致。pytest drivers/live2d_runtime core live2d_builder scripts tests 通过 478 项及 4 子测试，含 Node 24 加载网页物理求解器测试两个周期。未测 WebGL。 audit-playback.py edge03/settle-validation 解码 30 段 1110 帧，另两项静态回读一致，ZIP 校验通过，32 项待复核，真人和桌宠未运行。

## 前发纵向物理

Linux Xvfb。私有 hairtrace.py 在 60 Hz 对各轴分别输入 1 秒正弦再停 3 秒。参考模型单独点头前后发主横摆峰峰值 0，前发纵向峰峰值 0.5595，绝对峰第 30 帧。edge03 旧模型前后及右侧发横摆峰峰值 0.6882、0.6922、0.7454。python -B ../studio-check/hair-build.py pitch 后三项为 0，前发纵向 0.6882，绝对峰第 7 帧，末帧残差 0。不同模型参数尺度不直接对标。左右转头、侧倾横摆峰峰值不变。Node pitch-web.cjs 计算纵向 0.688225，未运行 WebGL。pitch-frames.py 在 680×1020 输入 ±0.34 变化 11566、11707 像素，回中零差异，cmp 两版 rest.png 一致。pytest drivers/live2d_runtime core live2d_builder scripts tests 通过 477 项及 4 子测试。audit-playback.py edge03/pitch-validation 解码 30 段 1110 帧，两项静态回读一致，ZIP 校验通过。32 项待复核，真人和桌宠未运行。

## 下眼缘分层

Linux Xvfb，demo_input.png。edge01 缺少权重路径，HSV 回退未用于对照。设置 LIVE2D_MODELS_DIR=/workspace/studio-check/weights 后 python -B ../studio-check/production.py edge02 和 edge03 使用 ISNet CPU。edge02 眼角杂点明显，edge03 保留两侧各 14% 眼角，仅处理下方约 30%。edgemetric.py edge03 对比 kneefade，脸层减少 24 个源像素，合成预览逐像素一致。与 lidverified 相比 Core 400×600 静止帧变化 111 像素，平均绝对通道差 0.00597。edge-pixels.py 在 680×1020 取 y=[171,176)，x=[305,319) 和 [360,374)，半闭及全闭每像素 RGB 均值的标准差由 9.28/7.32 至 6.30/6.45，仅作局部残点指标。edge-poses.py edge03 验证双眼闭合偏航 0、±30 度视线切换零差异，单闭仅另一侧变化，回中差异 0。pytest drivers/live2d_runtime core live2d_builder scripts tests 通过 475 项及 4 子测试。 audit-playback.py edge03/validation 解码 30 段 1110 帧，另两项静态回读一致。ZIP 校验通过，32 项待复核，真人及桌宠未运行。

## 闭眼时隐藏眼球残影

Linux Xvfb。私有 blinkprobe.py 680×1020 原生回放，注视从 (0,0) 到 (1,-1)，完全闭眼时眼区变化像素 gazeup 和仅变形器透明度试验 lidfade 均为 45，弃用后者。python -B ../studio-check/cap-build.py lidmesh 改用网格透明度，变化为 0，全开保持 502。lid-poses.py lidmesh 比较相反对角注视，双眼闭合偏航 0、±30 度变化均为 0，左右单闭变化分别为 (0,305)、(287,0)，回中差异 0。Node lid-web.cjs 模拟纹理及裁剪，开合 0、0.06、0.12、1 对应六个网格透明度 0、0.5、1、1，未验证 WebGL。pytest drivers/live2d_runtime core live2d_builder scripts tests 通过 473 项及 4 子测试。 lid-check.py lidverified 重新执行含多层注视方向检查的验收，ZIP 校验和方向检查通过。audit-playback.py kneefade/lidverified-validation 解码 30 段 1110 帧，两项静态回读一致。32 项待复核，真人和桌宠未运行。

## 注视方向验收

Linux Xvfb。对 gazeup-eye0 的局部纹理用 OpenCV TM_CCOEFF_NORMED 在 10 至 13 号三倍放大图内匹配，水平位移均约 7 像素，垂直位移相差约 1 像素，保留当前幅度。gaze_directions 对 smoothcap 四个网格全部报错，gazeup 全部通过。pytest drivers/live2d_runtime core live2d_builder scripts tests 通过 471 项及 4 子测试。python -B ../studio-check/grid-check.py gridcheck 后 audit-playback.py kneefade/gridcheck-validation 解码 30 段 1110 帧，两项静态回读一致。ZipFile.testzip 通过，包内 quality-report.json 确认四项方向通过，原 model/ 文件逐字节一致。未验证真人和桌宠。

## 纵向注视方向修正

Linux Xvfb 下 python -B ../studio-check/cap-build.py gazeup，41 网格、28 表情。私有 smoothcap 与 gazeup 两版 compare-native.py、web-pose.cjs 和 pose-errors.py 各对照 14 个姿态。按宽 600 高 900 换算，Y=1 时 Core 双眼差分重心纵向从 +0.74/+0.43 变为 -1.18/-0.72，网页网格位移 -1.50/-1.60。网页模拟纹理和裁剪，未验证浏览器 WebGL。cmp 静态 rest.png 一致。pytest drivers/live2d_runtime core live2d_builder scripts tests 通过 465 项和 4 子测试。audit-playback.py kneefade/gazeup-validation 解码 30 段共 1110 帧，另两项静态回读一致。交付完成后 unzip -tq 通过。

## 注视输入释放

Linux Node 24，按 package-lock.json 的 SHA512 核验并补齐本地 @mediapipe/tasks-vision 0.10.22-rc.20250304，未改依赖声明。修复前每 40ms 重复 clear 导致混合器基础偏航 -12 被 0 覆盖。修复后 web 下 bash ../../studio-check/gaze-test.sh 编译并执行 gaze-controller、parameter-mixer、use-pointer-gaze 三组测试，16 项通过。node_modules/.bin/tsc --noEmit --incremental false 及 npm test 退出 0，后者 4 项通过。私有 player-check.cjs 与仓库播放器测试用模拟 400×600 画布及指针坐标，120 帧后偏航 11.5148，离开后再跑 480 帧并重复清除，恢复 -12。未初始化 WebGL 或调用桌宠窗口。

## 注视回中和重复姿态校验

Linux Xvfb，python -B ../studio-check/pose-check.py posecheck 复用 smoothcap 模型，校验及交付完成，ZIP 校验通过。pose-report.py 汇总 27 项非物理脚本回放，150 次默认姿态和 77 次相同输入比较无失败。audit-playback.py kneefade/posecheck-validation 解码 30 段 1110 帧，另两项静止回读一致。pytest drivers/live2d_runtime core live2d_builder scripts tests 记录 463 项和 4 子测试通过。web 下 tsc 严格编译 gaze-controller 和测试后 node --test 通过 5 项。Node 24 控制器按 60 Hz 注视 (1,-1) 两秒后清除，studio-check/pose-path.json 经 pose-core.py 送入 Core 6.0.1，共 346 帧，400×600 相对中性最多 34512 像素改变，末帧 0，见 pose-core.log。未经过网页输入混合器或操作系统鼠标事件。

## 膝部外轮廓

Linux Xvfb，沿用 kneefade 的 demo_input 分层。python -B ../studio-check/cap-build.py smoothcap 退出 0，ZIP 校验通过。audit-playback.py kneefade/smoothcap-validation 解码 30 段 1110 帧，另两项静止回读一致。首版 capround 与加保护后的 smoothcap 图集 SHA256 相同。对比 kneefade，bindings.json 字节相同，图集仅 380 个 alpha 改变，400×600 静止图 131 个像素变化，通道最大差 9。私有 studio-check/cap-sweep.py 显式归零另一腿，官方 Core 680×1020 每侧 -80 至 80 度步长 10。kneefade/cap-isolated.json 与 cap-isolated.png 为独立扫描，旧 cap-sweep.png 的右腿受左腿残留输入干扰，不用于结论。双侧中心半径 19 像素内 34 个姿态的最小 alpha 均为 255。pytest drivers/live2d_runtime core live2d_builder scripts tests 记录 461 项及 4 子测试通过，见 smoothcap-tests.log。

## 膝关节定位与重叠纹理

Linux Xvfb，ISNet CPU，docs/assets/demo_input.png。python -B ../studio-check/production.py kneefade 生成全部阶段，环境重连后根据 delivery/stage-result.json 与 ZIP SHA256 核实，原进程退出码未取回。43 PNG 校验，PSD 41 像素层，合成预览与 facepivot 相同。400×600 Core 静止图与 lipcurve 有 1777 像素变化，平均绝对通道差 0.01886。audit-playback.py kneefade/validation 解码 30 段 1110 帧，另两次静态回读相等，ZIP 校验通过。pytest drivers/live2d_runtime core live2d_builder scripts tests 记录 459 项及 4 子测试通过，见 studio-check/kneefade-tests.log。

私有 studio-check/knee-core.py 与 knee-right.py 检查双侧 ±80、±45 和 0 度。kneeline 切中阴影，patella 双侧不一致，kneecap 外扩首行残线，kneefade 改用连续段采色及首行重叠处理。knee-pink.py 在 680×1020 左膝区域 [359,398)×[704,750) 以 R>210 且 R-G>42 计数，五姿势从 341/350/350/350/223 到 331/350/350/339/286。极值保留改善，部分角度减少，不能当作解剖正确率。kneefade-compare.png 对比 limbs 第 0、9、18、27 帧。

## 细嘴线和鼻部边缘

Linux Xvfb，复用 demo_input 的 facepivot 分层，python -B ../studio-check/lip-build.py lipcurve 退出 0，ZIP 校验通过。softlip 仅减弱外扩，张口时出现间隙。lipjoin 上移合成口腔，lipcurve 收短下沿。图集 RGB 相同，110 个 alpha 改变，绑定网格相同，仅 MouthCavity 变形器不同。lip-view.py 以官方 Core 680×1020 比较六个姿态。lip-audit.py 对比 Lanczos 缩放原图与 400×600 静止渲染，嘴部 [193,207)×[114,122) 通道 MAE 18.61→5.97，鼻部 [196,204)×[102,111) 12.13→4.41。私有证据 studio-check/facepivot/lip-audit.json、lip-shapes.png、lipcurve.png。audit-playback.py facepivot/lipcurve-validation 解码 30 段 1110 帧，两次静态回读一致。pytest drivers/live2d_runtime core live2d_builder scripts tests 退出 0，452 项及 4 子测试通过。

## 转头轴向与下巴轮廓

Linux Xvfb，ISNet CPU，docs/assets/demo_input.png，python -B ../studio-check/production.py facepivot 退出 0，ZIP 校验通过。audit-playback.py facepivot/validation 解码 30 段 1110 帧，另两项静止回读一致。combined-turn.py 抽查 15 帧与 jawarc 一致，仍待复核。试验 yawdepth 纠正头部轴向并在共享头部场中增加脸部曲面位移，chinfield 收窄下巴填充，jawarc 迁回下巴线，facepivot 增加形状守卫。verify-turn.py 验证 43 张 PNG、PSD 41 像素层，颈部向脸层迁移 58 个源像素，合成预览与 lockshade 逐像素一致。400×600 Core 静止图 448 像素有变化，平均绝对通道差 0.01174。

私有 studio-check/turn-view.py facepivot 调用 Cubism Core 6.0.1，680×1020 取五姿态。turn-metrics.py 以各自中性口部为模板。X ±30 从旧版垂直 -3/+11 变成水平 -14/+15，Y ±30 从旧版水平 -6/+6 变成垂直 +15/-12，正交方向偏移均为 0。jawarc 与 facepivot 五姿态截图字节一致。pytest drivers/live2d_runtime core live2d_builder scripts tests 退出 0，449 项和 4 子测试通过。

## 长发遮挡区补色

Linux Xvfb，ISNet CPU，docs/assets/demo_input.png。python -B ../studio-check/production.py lockshade 退出 0，ZIP 校验通过。audit-playback.py lockshade/validation 解码 30 段 1110 帧，两项静止回读相等。对比 fringe，两侧后发补绘 7251 和 7256 像素，边界 RGB MAE 从 38.183、47.131 降至 25.756、31.975。43 PNG 校验、PSD 回读 41 像素层，源发丝和 alpha 不变，静态合成逐像素相同。Core 静止渲染 1562 像素变化，全图通道平均绝对差 0.01694。私有证据 studio-check/strand-eval.py、compare-lock.py、lock-compare.png。pytest drivers/live2d_runtime core live2d_builder scripts tests 返回 0，443 项和 4 子测试通过。

试跑复用历史 contour 名称导致 contour.log 被重定向覆盖，阶段不可变检查拒绝运行。原五份 stage-result.json 存在，历史交付 ZIP 与记录 SHA256 一致。另存 contour-stage-summary.log，原控制台输出未恢复。私有脚本改为拒绝已存在目录。

## 腰侧发丝归属

Linux Xvfb、ISNet CPU、docs/assets/demo_input.png。python -B ../studio-check/production.py fringe 退出 0，ZIP 校验通过，audit-playback.py fringe/validation 解码 30 段 1110 帧，另两项静止回读相等。早期 outline 仅回收 2 像素，改为检查整个碎片与镜像发束邻接后回收 85 像素。studio-check/fragments.py、check-fringe.py 对比 iris2，裙装主连通域 2095 像素逐点相同，独立碎片 32→3，130→49 像素。43 PNG 校验、PSD 41 像素层回读。合成预览新增 5 个与源图同色的像素。400×600 Core 静止图与 drape 有 785 像素不同，通道差超过 20 的 87 像素局限左腰。head_roll 第 9、14 帧区域 [104,127)×[270,305) 非背景像素 100→4。私有对照 studio-check/fringe-compare.png。pytest drivers/live2d_runtime core live2d_builder scripts tests 退出 0，441 项和 4 子测试通过。

## 长发侧倾补偿

Linux Xvfb，复用 demo_input 的 iris2 分层。首次 gravity 方向反了，弃用。python -B ../studio-check/gaze-build.py drape 退出 0。对照 focus，400×600 head_roll 第 9、14、22、27 帧，y∈[182,288) 与背景灰度差大于 20 的轮廓右界从 350 到 310，左界从 49 到 88。静止 PNG 相同，仅四项含侧倾动作的抽样图改变。audit-playback.py iris2/drape-validation 解码 30 段 1110 帧，另两项静态回读相等。pytest drivers/live2d_runtime core live2d_builder scripts tests 退出 0，440 项和 4 子测试通过。私有证据在 studio-check/drape*.log、drape-compare.png 与 iris2/focus-validation/review.md。

## 彩色虹膜和注视幅度

Linux Xvfb、ISNet CPU、docs/assets/demo_input.png。python -B ../studio-check/production.py iris2 后用 gaze-build.py focus 重建绑定与验证，均退出 0。43 个 PNG 校验，PSD 回读 41 个像素层，分层静态合成与 atlas4 SHA256 一致。studio-check/focus.py 使用 680×1020 Core，三行五列注视点，focus.png 每对上旧下新。focus-check.log 正中高度左右极值间，眼区上五行最大通道变化超过 20 的像素从 44/41 降为 11/19，蓝色像素质心水平位移从 4.61/4.66 到 5.04/4.93。口径仅适用于该蓝眼样本。audit-playback.py iris2/focus-validation 核对 30 段共 1110 帧及两项静止帧回读，ZIP 通过 unzip -t。python -B -m pytest -q -p no:cacheprovider drivers/live2d_runtime core live2d_builder scripts tests 退出 0，439 passed、4 subtests。日志 focus.log、focus-tests.log、focus-playback.log。

## 眼角编辑与身体渲染稳定性

Linux Xvfb / CPU ISNet / Cubism Core，docs/assets/demo_input.png。python -B ../studio-check/production.py atlas4、atlas-control.py、atlas-ab.py 退出 0。对照只关闭眼角碎片转移。旧组 eyelid 与 lid-clean 的裙摆切分列为 299 和 298，新组 atlas-control 与 atlas4 均为 300。画面下方 70% 的 RGB 差异像素，400×600 静止、闭眼、侧倾从 8711、8711、8658 降至 0、0、2，剩余最大通道差 1。680×1020 三组均降至 0。静止帧全画面仍有 1914 和 351 个差异像素。两项改动共同验证，未分离各自贡献。新两组图集均为 2048×512，合成预览与 lid-clean 一致。每组 43 PNG 校验、PSD 41 像素层回读。atlas4 候选 ZIP 通过 unzip -t。python -B -m pytest -q -p no:cacheprovider drivers/live2d_runtime core live2d_builder scripts tests 退出 0，433 passed、4 subtests。日志见 studio-check/atlas4.log、atlas-ab.log、atlas-final-tests.log。

## 闭眼轮廓和眼角分层

Linux Xvfb / CPU ISNet / Cubism Core，docs/assets/demo_input.png。python -B ../studio-check/production.py lid-clean 退出 0，ZIP 通过 unzip -t。收紧碎片位置后 layers-only.py lid-verify 再生成的 43 个 PNG 逐字节一致。PSD 回读 41 个像素层。studio-check/eyes-clean.py 对比 crease3/lip2-rig 与 lid-clean/rig，680×1020 下三种偏航各五种睁闭组合。eye-clean.png 每对上下为旧、新。eyelid-check.log 中不透明睫毛深色像素（通道均值<128）左右从 80/47 变为 65/58。图层合成预览 SHA256 不变，400×600 Core 静止帧仍有 11485 个像素不同，全图 RGB MAE 0.152，39 个像素最大通道差超过 50。python -B -m pytest -q -p no:cacheprovider drivers/live2d_runtime core live2d_builder scripts tests 退出 0，430 passed、4 subtests。日志 lid-clean.log、lid-final-tests.log。

## 合成口腔与嘴角联动

Linux Xvfb / Cubism Core，复用 crease3/layers。python -B ../studio-check/lip-build.py lip2 退出 0，候选 ZIP 通过 unzip -t。工作区 studio-check/lip-test.py 用 680×1020 回放 18 组开合、口型、宽度和侧转组合。crease3/mouth-compare.png 对照原始 rig 和 lip2-rig，开合 0.04 时 110×90 面部区域对闭口帧的变化从 200 降至 23 像素，未见提前闪现的牙齿。合成口腔由单轴 3 格变为三轴 27 格。lip2-validation/actions/rest.png 与原静止帧 SHA256 一致。参数扫描 52 项中 47 项可见，口型参数正极值响应从 47 降至 33 像素，仍需检查表情辨识度。python -B -m pytest -q -p no:cacheprovider drivers/live2d_runtime core live2d_builder scripts tests 退出 0，427 passed、4 subtests，见 lip-tests.log、lip2.log、lip2-native.log。

## 弯肘重复描线与图集透明度

Linux / Xvfb，ISNet CPU，docs/assets/demo_input.png。私有工作区 studio-check/arm-trial.py 对副本分层替换，短描线随前臂纹理变化。python -B ../studio-check/production.py crease3 使用局部均匀区域候选，保留原有角度与连通性检查。对比 elbow 和 crease3，两侧切分行从 363 改为 370、372。两层共同不透明、半径为接触宽度 41% 的区域中，与各通道中位数最大偏差超过 45 的像素从 8、7 降至 0、0。这是局部观测，不代表全画面无暗线。crease3-check.log 记录 43 PNG 校验、41 个 PSD 像素层回读、±120 度 25 档前臂掩码关节核心覆盖率均为 100%。合成预览 SHA256 一致。独立修正无边距图集重复乘 alpha，通过 0、2 像素边距测试。python -B -m pytest -q -p no:cacheprovider drivers/live2d_runtime core live2d_builder scripts tests 退出 0，422 passed、4 subtests，见 crease3-tests.log。全流程退出 0，候选 ZIP 通过 unzip -t。crease3-compare.png 对照 Core 第 9、18 帧，重复描线减少，肘内轮廓仍可见，移动切分后手臂轨迹略变。32 项待复核，真人重定向与桌宠未运行。

## 上下臂圆弧衔接

Linux Xvfb，CPU ISNet，docs/assets/demo_input.png。python -B ../studio-check/production.py elbow 退出 0，41 网格、28 表情，候选 ZIP 通过 unzip -t。工作区 studio-check/elbow-check.py 比较 waist-median 和 elbow，43 PNG 校验，PSD 回读 41 层，静态合成 SHA256 一致。双侧旋转中心不变。以接触宽度的 38% 为核心半径，前臂掩码按 10 度间隔在 ±120 度间旋转，25 档最低中心覆盖率由左右 66.3%、66.5% 均提升至 100%。此值只衡量局部掩码。elbow-compare.png 对比 Core 第 9 和 18 帧，方角改善，弯肘仍有短暗线。python -B -m pytest -q -p no:cacheprovider drivers/live2d_runtime core live2d_builder scripts tests 退出 0，419 passed、4 subtests。证据 elbow.log、elbow-check.log、elbow-tests.log。

## 腰部补全和原图亮行复核

Linux Xvfb，CPU ISNet，docs/assets/demo_input.png。python -B ../studio-check/production.py waist-median 退出 0，候选 ZIP 校验通过。工作区 studio-check/waist-metrics.py 和 waist-metrics.log 对比 contour、单行延伸 waist 和五行中位色 waist-median。43 PNG、PSD 41 像素层回读，合成预览 SHA256 不变，仅调整上衣补全区 1608 像素，alpha 不变。x=[240,360)、y=[407,417) 补全色与原图裙面 RGB MAE 分别为 142.39、28.44、7.22。此参考仅用于量化露底色差，无法证明隐藏纹理正确。组合动作 9 张 PNG 每帧只有 4 到 26 像素改变，腰线仍可见。单独重跑 run_stage(analysis)，waist-median/source-review/stage-result.json 标出 y=405、150 等原图亮行。python -B -m pytest -q -p no:cacheprovider drivers/live2d_runtime core live2d_builder scripts tests 退出 0，417 passed、4 subtests，见 source-review-tests.log。

## 后发、袖口与前臂分层

Linux / Xvfb，CPU ISNet 前景、颜色分区。docs/assets/demo_input.png，600×900。LIVE2D_MODELS_DIR 指向本机权重目录。python -B ../studio-check/production.py contour，前序消融目录 paired、arm-gap、collar、strands、sleeve。python ../studio-check/compare-contour.py 退出 0，43 PNG 校验，PSD 回读 41 个像素层。对比 wrist，arm_lower_R 源掩码从两个连通域变为一个，上衣补全面积从 4012 降到 2992 像素。合成预览旧版 alpha>240 转为完全透明的像素为 0，新版 alpha>240 的 119127 个像素相对输入 RGB 平均绝对误差为 0。此统计不覆盖半透明边缘和动态变形。python -B -m pytest -q -p no:cacheprovider drivers/live2d_runtime core live2d_builder scripts tests 退出 0，414 passed、4 subtests。日志在工作区 studio-check/contour-tests.log、compare-contour.log 和 contour.log。

contour 全流程退出 0，41 网格，28 表情，候选 ZIP 通过 unzip -t。contour/validation/actions/body_with_physics/contact.jpg 抽查 0.600 秒未再见脸侧横向突起，腰侧大块残片缩小，仍有白边、腰线横缝和 1.200 秒肘部折角。37 帧的 9 项物理输出均变化。32 项待复核，真人重定向、桌宠未运行，未通过生产验收。

## 组合动作与物理响应复核

Linux / Xvfb，复用 wrist/layers。python -B ../studio-check/rebuild.py physics-gate 退出 0，构建 40 网格、28 表情，验证与打包均 review_required。wrist/physics-gate-validation/quality-report.json 记录 32 项待复核、2 项未运行。body_with_physics 共 37 帧，8 项输出均有响应，自动检查无失败，但 actions/body_with_physics/contact.jpg 在 0.600 秒出现脸侧横向突出、腰侧残片，1.200 秒前臂异常，人工抽查不通过。python -B -m pytest -q -p no:cacheprovider drivers/live2d_runtime core live2d_builder scripts tests 退出 0，409 passed，4 subtests。日志位于工作区 studio-check/physics-{gate,tests}.log。

## 九姿态眼口响应和侧转透视

Linux Xvfb，400×600，Core 冻结时钟。按左右眼实际网格位置为远侧眼叠加横转收缩。复用 wrist/layers，python -B ../studio-check/rebuild.py eye-depth 生成模型并完成专业验证和候选打包，状态 review_required。静止帧 SHA-256 与 medial 版本一致。六个侧转组合的左右眼开合响应面积比均更接近私有基准。专业模式将响应低于正脸四分之一、缺少控制和默认姿态漂移列为复核项，阈值为工程初值。证据 wrist/eye-depth-validation/actions/parameter-scan.json。python -B -m pytest -q -p no:cacheprovider 退出 0，374 passed、4 subtests。

## 2026-12-27 · ISNet、手部与专业模式对照

- 沿用前轮 Linux、Xvfb、Python 3.12 与隔离 Core 环境。项目既有 rembg v0.0.0 的 isnet-anime.onnx 校验符合 scripts/release_policy.py，使用 LIVE2D_MODELS_DIR 指向仓库外目录，ONNX Runtime CPUExecutionProvider。仅本地复测，未新增分发文件。
- 输入 docs/assets/demo_input.png。按 professional 运行 python -B -m core.production.pipeline 分阶段请求。基线 studio-check/isnet 有 37 层、双手缺失。跟踪 refine_body 前后，原始手候选 1004 像素被衣服、手臂与腿占用。仅在同侧轮廓未找到手，且有唯一连通末端、腕部接触与越过前臂的证据时恢复。studio-check/wrist 有 40 层，PSD 回读通过，rig_ready=true，quality_ready=false。
- 复用 wrist/layers，比较 rig 与 medial-rig 的 Character.meshes.json。左手 21 顶点 25 面变为 87 顶点 124 面，右手 6 顶点 4 面变为 88 顶点 111 面。MeshGenerator.coverage_mask 与采样掩码比较，左右漏盖均为 0，额外覆盖透明像素左 191→194、右 447→118。手部 UV 越界、退化面、无效权重均为 0。证据 wrist/hand-topology.png。
- 同一进程连续绑定、验证曾退出 139。验证改用独立解释器，原生异常写入阻断报告。python -B ../studio-check/rebuild.py medial 退出 0。绑定、验证、交付墙钟分别 13.78、51.40、1.44 秒，父进程 CPU 计时不含子进程。medial-validation/actions/parameter-scan.json 实测 52 参数 260 帧，46 项有响应，未兑现声明 0。其余为四个分束发摆、兽耳和尾巴。动作矩阵 32 项待人工复核、2 项未执行。medial-delivery 候选 ZIP 共 618 项，含 30 段 WebM，CRC 回读通过。PetRunner 读取 36 个预览层，X11 实跑 126 帧、10 种像素结果。
- python -B -m pytest -q -p no:cacheprovider 退出 0，372 passed、4 subtests。含原生进程失败阻断、缺失声明、腕部误判与低纹理小手测试。

## 2026-12-27 · 主线 271673b 后的生产回归

- Linux x86_64、Python 3.12、OpenCV 5.1、pygame 2.6.1、隔离 live2d-py 0.8.1、Xvfb。使用独立 LIVE2D_DATA_DIR。以 docs/assets/demo_input.png（600×900）为输入，按队列契约逐阶段运行 python -B -m core.production.pipeline <阶段请求.json>。五阶段退出 0。分析、分层、绑定、验证、候选打包各耗时 0.25、7.71、12.76、41.01、1.19 秒。任务输出 verified/ 下各 stage-result.json 可核对哈希和耗时。
- P0。旧版启动 PetRunner 在 set_mode 前 convert_alpha，36 张导出 PNG 读入 0 张并回退占位。改为先读图后转换、优先读取 layers/、排除图集、缺图报错、区分屏幕与窗口坐标、按局部透明边界缩放眼口。python -m core.cli pet --layers-dir <rig> 可指定产物。直接运行 PetRunner 加载 36 层，X11 600×900 实测 127 帧、10 种像素结果，退出 0。
- P0。motion 探针复现加载时退出 139，调整 SDK 导入顺序后运行通过。长 JSON 末尾与 Native 日志相连使解析失败，改为整行写入并刷新，复测待机和物理均成功。混合所有阶段到同一 Python 进程曾在原生验证崩溃，正式回归采用每阶段独立进程。未验证混合进程稳定性。
- P0。应用源码目录过去允许任意 ZIP、环境文件和未知配置进入清单。收紧资源类型及路径并拒绝源链接。copy_app_tree + audit_release(require_models=False) 检查 191 个应用文件通过。完整安装包待验。
- P3。原质量报告可将缺失统计误判为通过。build_meta.json 新增逐层 mesh_quality，生产门禁按清单比对网格集合、拓扑、覆盖和权重，缺失测量阻断。旧产物缺少该证据时需重建绑定。最终 validation/quality-report.json 仍为 blocked，唯一失败检查为 required_parts。30 段 WebM 经帧数回读，头部九宫格仍有明显标注线残留及转头空间感不足。
- P1。python tools/probe_dead_parameters.py --model <model3.json> --runtime-scan <新私有目录> 退出 0。读取 Core 的 41 部件、41 Drawable、52 参数，冻结时钟逐参数渲染 260 帧并写入 runtime.json 和 52 张响应图。四个左右前发及侧发参数、耳摆、尾摆未出现像素变化。仅测项目自产样例。两次构建 MOC3 的 SHA-256 均为 e1636c8a644251b8ddda3ea387e609ea97d1f7587caf8003ec719fe7366b283f。
- python -B -m pytest -q -p no:cacheprovider 退出 0，364 passed、4 subtests。实测产物在任务工作区 studio-check/verified、studio-check/scan、studio-check/pet.png。参考素材和本地报告留在仓库外。

## 2026-12-29 · 软件功能布局、信息架构与交互体验全面优化（命令面板、上下文交互、渐进披露、全快捷键与多分辨率实机验证，分支 `main`）

- **背景与目标**：围绕真实用户的任务效率、入口清晰度、跨模块衔接、新手门槛与专业上限，对纯原生工作台 `native/studio`（首页 + 6 大核心模式 + 顶栏/状态栏 + 设置中心）进行全链路信息架构、操作流与交互体验重构；保留所有已有有效功能，改动保持在 `main` 本地工作区未提交、未推送。
- **核心改动清单（11 个 Rust 源码文件 + 1 个红线检查脚本）**：
  1. **全局命令面板（`native/studio/src/command_palette.rs`，新增，纳入 `scripts/check_native_redlines.py` 第 13 个 P0 零 `.unwrap()` 模块）**：
     - 实现 `Ctrl+K` 召唤的全局命令面板，内置 34 项真实可执行业务命令（`PaletteAction`），支持中/英/拼音多词模糊与子序列匹配（`score_match`）、最近使用优先加权、`↑↓`/`Enter`/`Esc` 全键盘导航与主题化遮罩弹窗，附 3 项单元测试。
  2. **全局快捷键引擎、输入焦点修复、跨模式撤销重做与 OS 拖放导入（`native/studio/src/main.rs`）**：
     - 补齐 `Ctrl+K`、`Ctrl+1..6`、`Ctrl+O`、`Ctrl+E`、`Ctrl+,`、`Ctrl+S`、`Ctrl+0`、`Ctrl+[`、`Ctrl+]`、`Ctrl+\`、`Ctrl+Z`、`Ctrl+Shift+Z`/`Ctrl+Y`、`Space`（模式 3 播放/暂停）、`I`（模式 3 录关键帧）。
     - 修复 `egui` 实机验证中发现的真实焦点缺陷：点击任意按钮/菜单后 `ctx.wants_keyboard_input()` 仍返回 `true` 导致全局快捷键被静默吞掉；改用 `egui::text_edit::TextEditState::load(ctx, id).is_some()` 精准区分文本输入态，确保全部全局快捷键实时生效且不干扰打字。
     - 新增上下文感知 `can_undo_active`/`can_redo_active`/`perform_undo`/`perform_redo`（自动路由至当前模式的历史栈），实现 `toggle_solo_layer`（独显并自动快照/恢复可见性）、`toggle_focus_mode`、`has_unsaved_edits` 脏状态追踪（保存或重置后清除），以及全局拖放路由 `handle_file_drops`（`.psd`/立绘/`.motion3.json`/`.model3.json`/`.zip`/`.iki`/`project.json`/`layers.json`/视频文件）。
     - 补充 4 类原生文件选择路由（`PathAction::MotionFile` / `MotionVideo` / `FaceVideo` / `BatchAddImage`）。
  3. **顶栏、状态栏、模式 1 与首页重构（`ui_workspace.rs`、`ui_home.rs`、`theme.rs`、`settings_center.rs`）**：
     - 顶栏集成跨模式撤销/重做（悬停显示步数）、`⌘` 命令面板入口、`基础/专家` 渐进披露开关（持久化至 `settings.json`），将旧版 `"打开项目库"` 明确重命名为 `"旧版远程项目快照（兼容）"`，并实现 `< 1160px` 紧凑响应式模式（`960×640` 零裁切）。
     - 状态栏新增可点击的 `● 未保存` 琥珀色提醒胶囊与 `左栏`/`右栏`/`专注` 常驻切换胶囊（与 `Ctrl+[`/`]`/`\` 同步）。
     - 模式 1 新增 `全部`/`仅可见`/`隐藏件` 筛选、8 项图层右键上下文菜单（独显 Solo、显隐、上下移、复制、向下合并、AI 局部补画、带 `Ctrl+Z` 提示的删除）、Solo 还原横幅、`Ctrl+滚轮` 缩放；清理右侧冗余重复的撤销/导出按钮，代之以「画布概览」与「下一步与交付」衔接卡。
     - 首页 6 阶段流程条改为可点击直达对应模式，统一主库入口为 `作品与角色库`，增加 `⌘ 命令面板 (Ctrl+K)` 与拖放提示。
     - `theme::badge()` 补充 `TextWrapMode::Extend` 彻底修复短徽章在换行流中拆成两行；同步更新帮助中心快捷键表与实际绑定 1:1 对齐。
  4. **模式 2–6 渐进披露与跨模式衔接（`rig.rs`、`motion.rs`、`face_capture.rs`、`pet_center.rs`、`production.rs`）**：
     - 模式 2：本地 2.5D 实时绑定就绪卡（含顶点/三角/翻转实时指标与直达动画/桌宠入口）置顶，外部 Cubism 导入与右侧对比预览默认折叠，支持滚轮缩放，修短 720p 视口 HUD 后缀为 `"拖拽/滚轮"` 消除 2 字裁切。
     - 模式 3：新增动画/视频 `浏览…` 按钮、空态一键示例/导入引导、参数快照点击直达轨道、视频重定向与外部预览默认折叠，打通 `Space`/`I`。
     - 模式 4：统一 `segmented_tab` 源切换、视频文件 `浏览…`、3 档 One-Euro 平滑预设（`流畅直播`/`均衡默认`/`高响应`）+ 高级参数折叠、绿色 `本地 2.5D 角色已联动` 徽章与 3 步空闲上手引导条。
     - 模式 5：右栏切换升级为 `segmented_tab`，新增 4 个高频试听短语胶囊与 `Ctrl+Enter` 立即合成，折叠语音克隆与模型包长表单以在 `720p` 首屏完整呈现 50 音色与合成按钮，并在导出旁提供 `选模型包…` 快捷入口。
     - 模式 6：新增 `+ 加入当前立绘` 跨模式直传按钮、`+ 浏览添加…`、3 档分段质量档位与默认折叠的「高级调度与预算上限」。
- **实测命令、退出码与真实产物验收**：
  - `python3 scripts/check_native_redlines.py` → 退出码 **`0`**（42 Rust / 60 Go 文件，0 禁令/非回环 URL/本地 Web/Tauri 残留，5/5 授权门禁，13 个 P0 守卫模块 0 生产 `.unwrap()`）。
  - `cargo test --locked --manifest-path native/studio/Cargo.toml` → 退出码 **`0`**（**`83 passed; 0 failed`**，0 warning）。
  - `cargo build --locked --release --manifest-path native/studio/Cargo.toml` → 退出码 **`0`**（0 warning，产出 `native/studio/target/release/pygmalion-studio`）。
  - `git diff --check` → 退出码 **`0`**。
  - Xvfb 多分辨率实机交互回读（`.venv-verify/bin/python scratch/verify_ux_ia.py`，经 XTest `xdotool` 真实键鼠操作捕获 15 张 PNG 并全部经 `view_file` 人工视觉复核，零崩溃、零裁切）：
    - `1280×720`：`ux_01_home_720p.png`、`ux_02_cmd_palette_720p.png`（`Ctrl+K` 搜索 `"focus"`）、`ux_03_mode1_overview_720p.png`、`ux_04_mode1_context_menu_720p.png`（右键 8 项菜单）、`ux_05_mode1_solo_unsaved_720p.png`（Solo 隔离 + `● 未保存` + 顶栏撤销激活）、`ux_06_mode1_focus_mode_720p.png`（`Ctrl+\` 专注模式）、`ux_07_mode2_rig_720p.png`（`Ctrl+Z` 恢复后 `Ctrl+2` 本地 2.5D 置顶且 HUD 零裁切）、`ux_08_mode3_motion_space_720p.png`（`Ctrl+3` + `Space` 实时播放）、`ux_09_mode4_face_720p.png`、`ux_10_mode5_pet_720p.png`、`ux_11_mode6_batch_720p.png`、`ux_12_settings_shortcut_720p.png`（`Ctrl+,`）。
    - `1920×1080`：`ux_13_mode1_1080p.png`、`ux_14_mode2_rig_1080p.png`。
    - `960×640`：`ux_15_mode1_960x640_compact.png`（顶栏自动短名压缩，全部控件完整可点）。
  - 优化报告交付件：`ux_ia_optimization_report.md`（位于本次会话产物目录）。
- **证据等级与诚实边界**：
  - **A**（信息架构重构、34 命令全局面板、焦点修复后的全套快捷键、图层筛选/右键菜单/Solo/专注模式/脏状态、模式 1–6 渐进披露与跨模式衔接、83 项单测、Release 构建、红线守卫与 3 种分辨率 15 张实机交互截图人工回读）：全部通过。
  - **B**（操作系统桌面拖拽文件进窗口的真实投递与 Windows 原生 `rfd` 文件选择弹窗）：代码路径与扩展名路由已实现并编译通过，但无头 Xvfb 无法模拟宿主机桌面拖放与 Windows 原生对话框，待 Windows/桌面宿主机实机验收。
  - **C**（关闭主窗口时的未保存二次确认弹窗、定时自动保存恢复与自定义快捷键编辑器）：本轮已具备 `● 未保存` 状态指示与一键快照保存，但关闭拦截弹窗与定时恢复留待下一迭代补齐。

## 2026-12-28 · 全新品牌主视觉启动加载页（纯原生 `splash.rs` 替换旧版 Tauri `desktop/launch/` 与占位 Spinner，分支 `main`）

- **背景与目标**：先从 `HEAD:desktop/dist/index.html` 与 `HEAD:desktop/launch/` 真实还原并向用户展示原版启动加载页（正常态/失败态），随后按用户要求基于项目看板娘风格生成全新 `16:9` 主视觉，用纯原生 Rust/egui 实现惊艳的新版启动页替换旧方案。改动保留在 `main` 本地工作区未提交、未推送。
- **核心改动**：
  1. **生成并优化品牌主视觉（`native/studio/assets/splash.jpg`，新增）**：参考 `native/studio/assets/mascot.png` 生成 `1344×756` 高质量 JPEG（`158 KB`，左上角 RGB `(20, 18, 39)` 与深靛蓝画布 `(19, 18, 40)` 无缝衔接，右侧展现同源角色与悬浮 Live2D 三角网格/贝塞尔控制点，左侧留白供原生字标与进度条排版，零文字零水印）。
  2. **纯原生动画启动页模块（`native/studio/src/splash.rs`，新增，纳入 `check_native_redlines.py` 12 个 P0 零 `.unwrap()` 模块）**：
     - 双主题适配：深色全屏无缝暗角融合（40 阶三次缓降暗角，无条带），浅色采用珍珠薰衣草背景 + 柔光圆角展卡。
     - 动效与遥测：呼吸微缩放、旋转 Live2D 轨道弧、22 颗确定性闪烁光粒、青→紫→粉三色渐变扫光进度条与发光头火花、4 项启动里程碑状态点（`界面引擎` / `角色素材` / `2.5D 核心` / `本地侧车或离线模式`）、`0.46s` 三次缓出淡入首页、`0.65s` 后支持点击或 `Esc`/`Enter`/`Space` 跳过。
     - 失败恢复 UI：玫瑰红警示状态 + 第 4 个状态点转红，直接展示真实错误并支持 `重试启动核心` 与 `离线进入工作台`。
     - 新增 3 项单测（内嵌图片解码、状态机流转、失败重试/跳过恢复）。
  3. **接入启动入口（`native/studio/src/runtime.rs`、`native/studio/src/main.rs`）**：新增 `Runtime::is_pending()`；替换 `main.rs` 原先简陋的 `ui.spinner(); "正在加载工作台素材…"` 占位页，并支持 `--preview-splash`、`--preview-splash-error`、`--no-splash` 参数。
- **实测命令、退出码与真实产物验收**：
  - `python3 scripts/check_native_redlines.py` → 退出码 **`0`**（41 Rust / 60 Go 文件，0 禁令/非回环 URL/本地 Web/Tauri 残留，5/5 授权门禁，12 P0 模块 0 生产 `.unwrap()`）。
  - `cargo test --locked --manifest-path native/studio/Cargo.toml` → 退出码 **`0`**（**`80 passed; 0 failed`**，0 warning）。
  - `cargo build --locked --release --manifest-path native/studio/Cargo.toml` → 退出码 **`0`**（`34.24s`，0 warning）。
  - `git diff --check` → 退出码 **`0`**。
  - Xvfb `1280×720` 实机回读（`view_file` 人工视觉验收）：`new_splash_loading.png`（深色）、`new_splash_light.png`（浅色）、`new_splash_error.png`（失败态红点与双恢复按钮）、`new_splash_live_transition.gif`（18 帧无参启动过渡动画）、`new_splash_landed_home.png`（无缝落入首页）。
- **证据等级与诚实边界**：
  - **A**（生成主视觉、纯原生渲染、双主题切换、错误恢复、0 警告测试/Release 构建与 Xvfb 截图/GIF 回读）：全部通过。
  - **B**（Windows 宿主机真机 GPU 60fps 帧率及真实 Go 侧车冷启动耗时下的进度衔接）：待 Windows 实机验收。

## 2026-12-28 · 纯原生工作台 UI 精修与双主题重设计（深靛蓝精修 + 珍珠薰衣草浅色主题、全页面布局缺陷修复与 21 张实机截图验收，分支 `main`）

- **用户决策与目标**：保留现行深靛蓝品牌基调并全面提升专业创作工作台质感，同步修复已知布局/渲染缺陷、统一控件与弹窗视觉语言、压缩 Mode 1 左侧栏首屏层级、澄清 Mode 2 纯本地 2.5D 状态文案、完整打通高对比度浅色模式。改动保留在 `main` 工作区未提交、未推送。
- **核心改动清单（`native/studio/src/`）**：
  1. **双主题令牌引擎与控件系统（`theme.rs` + 19 个模块 355 处令牌迁移 + 29 处硬编码深色字面量清零）**：
     - 将 20 项固定深色常量升级为线程安全 `AtomicU8` 驱动的语义函数（`Dark` 深靛蓝 `#131228` / `Light` 珍珠薰衣草 `#EEEBF5`），补齐 `top_bar_bg`/`status_bar_bg`/`viewport_bg`/`status_ok_bg`/`status_warn_bg`/`badge_coral_bg`/`badge_cyan_bg`/`grid_line`/`grid_axis`。
     - 将基础控件圆角统一为 `CornerRadius::same(4)`，修复 `14×14` 复选框坍缩为圆形的问题。
     - 新增 `primary_btn(label, enabled)` / `outline_btn(label, enabled)`（禁用态渲染中性灰板，彻底消除粉灰发暗按钮），覆盖 `ui_home.rs`、`ui_workspace.rs`、`rig.rs`、`motion.rs`、`face_capture.rs`、`pet_center.rs`、`companion_chat.rs`、`production.rs`、`library_hub.rs`、`settings_center.rs`、`retouch.rs`、`main.rs`。
     - 新增 `modal_window_frame()` 与 `draw_modal_scrim(ctx)`（`interactable(false)` 防止点击遮罩反压弹窗层级）及 `segmented_tab`（底部珊瑚红指示线），统一接入全部 8 处 `egui::Window::new(...)`；并修复 `generation.rs`/`retouch.rs` 未打开时误绘全局遮罩的缺陷。
  2. **功能布局与页面缺陷修复**：
     - **首页（`ui_home.rs`）**：深色保留无缝渐变遮罩融合吉祥物，浅色将吉祥物立绘收拢为右侧圆角深靛蓝展卡避免黑白拼接生硬；适配状态条/最近记录缺失行底色。
     - **顶栏与状态栏（`ui_workspace.rs`）**：顶栏当前模式增加珊瑚红底部指示条，「导出」改为弹窗开关并支持 `Esc` 关闭；状态栏修正 `时间轴/日志 ▲/▼` 箭头方向，并将 `Go :8080 离线` 状态胶囊改为可点击直达「设置 → 系统体检」。
     - **模式 1「创作与分层」（`ui_workspace.rs`）**：压缩素材卡片并默认折叠 `AI 分层引擎选项`，收紧图层树行高与间距，`1280×720` 首屏可见图层由 4 层提升至 **14 层**；浮动工具栏收拢为单行。
     - **模式 2「绑定与网格」（`rig.rs`）**：当 `live_preview.has_layers()` 时展示绿色「已就绪 · 纯本地 2.5D 实时绑定」状态卡，明确区分本地实时网格与可选外部 `.model3.json`。
     - **模式 3「动画与曲线」（`motion.rs`）**：收窄左右侧栏至 `232px`/`252px`，播放控制条收拢为单行，移除关键帧表 `min_col_width(100.0)` 并改为紧凑列与 `定位`/`删` 按钮，彻底消除 `1280×720` 右侧裁切。
     - **模式 4「实时面捕」（`face_capture.rs`）**：隐私授权文案精简为「仅本地处理，不上传不落日志」，消除末字孤行换行。
     - **模式 5「桌宠中心」（`pet_center.rs`）**：字幕气泡改用 `painter.layout` 自动换行并按实际文字尺寸动态计算胶囊宽高，彻底修复文字溢出边框；「打包独立桌宠包 (pet.json)」改为描边按钮。
     - **模式 6「批量生产」（`production.rs`）**：修复队列请求非 `pending` 时仍常驻旋转的 spinner；空态升级为 `ui.columns(5)` 居中五阶段流程卡，零溢出。
- **实测命令、退出码与真实产物验收**：
  - `python3 scripts/check_native_redlines.py` → 退出码 **`0`**（40 Rust / 60 Go 文件，0 禁令/非回环 URL/本地 Web/Tauri 残留，5/5 授权门禁，11 P0 模块 0 生产 `.unwrap()`）。
  - `cargo test --locked --manifest-path native/studio/Cargo.toml` → 退出码 **`0`**（**`77 passed; 0 failed`**，0 warning）。
  - `cargo build --locked --release --manifest-path native/studio/Cargo.toml` → 退出码 **`0`**（`33.13s`，0 warning）。
  - `git diff --check` → 退出码 **`0`**。
  - Xvfb `1280×720` 双主题实机截图回读（`capture_full_tour.py` 14 张深色 + 补截 7 张无遮挡浅色，全部经 `view_file` 人工复核）：
    - 深色：`tour_00_home.png`、`tour_01_create_layers.png`（14 层可见）、`tour_02_rig_live25d.png`、`tour_02b_rig_overlays.png`、`tour_03_motion_curves.png`（单行播控 + 关键帧表完整）、`tour_04_face_capture.png`、`tour_05_pet_voices.png`（动态换行气泡 + 3 个克隆音色回读）、`tour_05b_pet_chat.png`、`tour_06_production.png`（5 阶段居中 + 无假转圈）、`tour_07_export_modal.png`、`tour_08a_settings_engine.png`、`tour_08b_settings_models.png`、`tour_08c_settings_diagnostics.png`、`tour_08d_settings_compliance.png`。
    - 浅色：`tour_light_00_home.png`、`tour_light_01_create_layers.png`、`tour_light_02_rig_live25d.png`、`tour_light_03_motion_curves.png`、`tour_light_05_pet_voices.png`、`tour_light_06_production.png`、`tour_light_08d_settings_compliance.png`。
- **证据等级与诚实边界**：
  - **A**（双主题令牌引擎、控件/弹窗视觉一致性、布局缺陷修复、0 警告测试/Release 构建与 `1280×720` 21 张实机截图人工复核）：全部通过。
  - **B**（Windows 实机 DPI 缩放、真实鼠标拖动/快捷键与高刷屏手感）：待 Windows 宿主机验收。

## 2026-12-28 · 纯原生桌面架构重构（彻底移除 Web 前端与 Tauri WebView、功能 100% 迁移至 Rust 原生工作台、无头 Go 计算侧车与全链路合规门禁，分支 `main`）

- **用户决策与架构目标**：
  - 用户明确要求：**彻底删除所有 Web 前端与旧 Tauri WebView 壳，将其具备的全部真实功能迁移至 Rust 原生工作台 `native/studio`（`pygmalion-studio`），确保正式使用过程中绝不以本地 Web 页面形式存在、绝不打开浏览器，并实现完整合法合规**。
  - 改动保持在 `main` 本地工作区未提交/未推送状态，等待用户审阅后再决定提交与推送。
- **核心代码与架构改动**：
  1. **Web 前端与旧 Tauri 壳功能 100% 迁移至 Rust 原生工作台（`native/studio/src/` + `scripts/studio_video_retarget.py`）**：
     - 新增 `native/studio/src/window_state.rs`（主窗口尺寸/位置多屏边界安全持久化 `main-window-state.json`、`keep-pet.json` 持久化、Windows `EnumWindows`/`DwmGetWindowAttribute` 前台窗口顶沿查询、独立桌宠包打包 `build_pet_package` 及防路径穿越守卫，3 项单测，0 `.unwrap()`）；
     - 新增 `native/studio/src/library_hub.rs`（顶部「项目 → 作品 / 角色 / 回收站中心」弹窗，完整承载 4 大能力：作品与模型库 `GET/PATCH /api/generations`、回收站/恢复/安全清理预览/确认永久删除 `/trash` `/restore` `/purge-plan` `DELETE ?confirm=true`、角色库 CRUD + 三视图参考图 + 特征向量重算 `/api/characters*`、远程项目维护 `/api/projects/:id`，2 项单测，0 `.unwrap()`）；
     - 新增 `native/studio/src/companion_chat.rs`（模式 5 桌宠中心右侧栏升级为 `语音 · 50 音色 & 克隆` | `AI 伴侣对话` 双标签页，支持 `POST /api/chat/stream` SSE 流式回复 + `/api/chat` 回退 + 中断取消、8 种情绪切换与自动识别联动 `live_preview.set_expression`、人设提示词与 20 条本地持久化记忆 `workspace/chat/<id>.json`、可选 5 分钟主动打招呼、以及一键离线 Kokoro/克隆音色朗读驱动 30fps 口型，2 项单测，0 `.unwrap()`）；
     - 新增 `native/studio/src/settings_center.rs`（统一 7 标签设置弹窗：`引擎与密钥` 本地加密密钥保险库与 4 引擎连通测试、`模型与组件` 可选重模型许可门禁下载/取消与能力组安装/清理缓存、`系统体检` `/api/diagnostics` 结构化检查清单与剪贴板复制、`合规与隐私` 纯原生零本地 Web 声明、`帮助与快捷键` FAQ 与反馈、`音频驱动`、`本机 API 调试`，1 项单测，0 `.unwrap()`）；
     - 新增 `scripts/studio_video_retarget.py`（纯离线 Python/OpenCV 本地视频→`.motion3.json` 动作重定向 CLI，取代已删除的浏览器 MediaPipe WASM 方案），并接入 `native/studio/src/motion.rs`（含新增轨道按钮与离线视频生成 `.motion3.json` 卡片）及 `native/studio/src/face_capture.rs`（支持 30fps 实时录制并烘焙为 `.motion3.json` 载入动画工作台）；
     - 同步修复与增强：`rig.rs` 大小写不敏感拦截 `Connection refused` 原始报错；`pet_center.rs` 优化 720p 音色列表高度使主合成按钮首屏可见，并接入多实例上限（最高 8 实例）、置顶/鼠标穿透参数（同步落地于 `drivers/desktop_pet/native_window.py` `WS_EX_TRANSPARENT` / `PYGMALION_PET_TOPMOST`）与「打包独立桌宠包 (pet.json)」；`diagnostics.rs` 修复 `面捕与对话` → `面捕与语音` 分组名；`ui_workspace.rs` 导出弹窗补齐侧车 `/export/live2d` 与 `/export/psd` 触发。
  2. **Go 后端彻底转为纯无头本地 JSON 计算侧车（`api/`）**：
     - 删除 `api/webui/`（`embed.go` + `dist/`）与 `api/next_prefix_test.go`；
     - 改写 `api/main.go`：移除 `webui` 导入、`-desktop-managed` 内嵌 `studio.html` 强依赖、`http.FileServer`/`serveHTML`/`rootHeal`/`stripNextPrefix` 与 Web 横幅；未知路径统一走 `r.NoRoute` 返回 JSON 404（绝不返回 `text/html`）；将 `Content-Security-Policy` 收紧为 `default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'`、`Permissions-Policy` 收紧为 `camera=(), microphone=(), geolocation=()`；
     - 更新 `api/config/config.go`（默认 `AllowedOrigins` 移除 `:3000`）、`api/desktop_managed_test.go`（端到端验证无头启动、`/api/info` 200 JSON、`/studio` 404 JSON 零 HTML）与 `api/p4_csp_permissions_test.go`（无头严格 CSP/Permissions-Policy 回归测试）。
  3. **彻底清理 Web 前端、旧 Tauri 壳与启动/打包/CI/许可合规链**：
     - 彻底删除：`web/`、`desktop/{Cargo.toml,Cargo.lock,build.rs,tauri.conf.json,installer-hooks.nsh,src/,capabilities/,dist/,launch/,bin/}`、`scripts/{check_desktop_web.py,test_check_desktop_web.py,version-assets.mjs,build_tauri_release.*,run_tauri_dev.*,test_dance_video.py,render_pose.py}`、`Studio-local.cmd`（保留 `desktop/studio-preview.iss`、`desktop/icons/`、`desktop/bundle/.gitkeep`）；
     - 重写为纯原生：`start.py`（零浏览器打开、零 Node/Next）、`install.py` / `install.sh`、`run_all_tests.sh`、`scripts/build_desktop.{sh,bat}`、`scripts/generate_icon.py`、`scripts/check_desktop_env.ps1`、`scripts/fossa_license_inventory.py`（指向 `native/studio/Cargo.lock`）、`.github/dependabot.yml`、`.github/workflows/{ci,tauri-build}.yml`；
     - 发布策略与永久合规门禁：`scripts/build_desktop_bundle.py` 与 `scripts/release_policy.py` 纳入 `scripts/studio_video_retarget.py` 并在 `audit_release` 中 fail-closed 拦截根与 `app/` 下的 `.html`/`.htm`/`web`/`webui`/`_next`/`tauri` 产物（同步更新单测 `scripts/test_release_policy.py`、`scripts/test_build_desktop_bundle_prune.py`、`core/segment_engine/test_segment_custom.py`）；`NOTICE` 移除已删除的 npm/Next/React/Pixi/MediaPipe-WASM 条目并完整登记 Rust（`eframe`/`egui`/`image`/`psd`/`ort`/`ureq`/`serde`/`rfd`/`tray-icon`/`windows-sys`）与 Go（`gin`/`gzip`/标准库）署名；`scripts/check_native_redlines.py` 扩展至 11 个 P0 模块 0 生产 `.unwrap()` 并永久强制校验零本地 Web/Tauri 路径与零 Go `text/html`。
- **实测命令、退出码与真实产物验收（Linux x86_64，Go 1.26，Rust 1.100，Python 3.12 `.venv-verify`）**：
  - `python3 scripts/check_native_redlines.py && bash scripts/check-license-bundle.sh .` → 退出码 **`0`**（扫描 `40` 个 Rust 源文件与 `60` 个 Go 源文件，0 禁令二进制/模式/非回环 URL，0 本地 Web/Tauri 残留，`5/5` 显式授权门禁通过，`11` 个受保护原生模块 `0` 处生产 `.unwrap()`，**FF-15 `LICENSE`/`NOTICE` 逐字节一致**）。
  - `cargo test --locked --manifest-path native/studio/Cargo.toml` → 退出码 **`0`**（**`77 passed; 0 failed`**，`0` compiler warning）；`cargo build --locked --release --manifest-path native/studio/Cargo.toml` → 退出码 **`0`**（`36.80s`，`0` warning）。
  - `cd api && go vet ./... && go test ./...` → 退出码 **`0`**（`live2d-api` / `config` / `handlers` / `services` 全绿，含真实无头子进程 `TestDesktopManagedProcess`）；`go build -trimpath -tags nomsgpack -o <scratch>/live2d-api-headless .` → 退出码 **`0`**（二进制体积由 `52.3 MB` 降至 **`24.8 MB`**，零内嵌 Web 资源）。
  - `.venv-verify/bin/python -B -m pytest -q core/segment_engine/ live2d_builder/ llm_bridge/tts/ scripts/test_release_policy.py scripts/test_build_desktop_bundle_prune.py --ignore=core/segment_engine/test_kmeans_memory.py` → 退出码 **`0`**（**`294 passed`** in `47.73s`）。
  - **离线视频重定向 + 真实编译产物 `live2d-api-headless` 无头端到端验收**（`.venv-verify/bin/python <scratch>/e2e_headless_pure_native.py`，退出码 **`0`**）：
    - `scripts/studio_video_retarget.py` 处理真实合成 `.mp4`（`18,209 B`）→ 回读 `12,265 B` 合法 `.motion3.json`（`Version=3`，`9` 条参数曲线含 `ParamAngleX/Y/Z`、`ParamMouthOpenY`、`ParamEyeLOpen/ROpen`、`ParamBodyAngleX`、`ParamBreath`、`ParamHairFront`，`Duration=1.9333s`）；
    - `live2d-api-headless -desktop-managed` 经 stdin 64 位十六进制令牌启动成功，`/__desktop/health` 返回 `200`，`/` 返回 `200 application/json` 与严格 `CSP: default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'`，`/studio` `/voice` `/index.html` `/_next/static/app.js` `/characters` 全部返回 **`404 application/json`（0 `text/html`）**，`/api/voice/list` 返回 **`50` 个内置音色**，`/api/settings` `/api/diagnostics` `/api/generations` `/api/characters` `/api/capabilities` 均返回 `200 JSON`，关闭 stdin 后退出码 `0` 且日志零令牌泄露。
  - **纯原生 `1280×720` Xvfb 实机截图回读**（`.venv-verify/bin/python <scratch>/capture_pure_native_ui.py`，退出码 **`0`**，逐张通过 `view_file` 人工视觉复核）：
    - `pure_native_1_rig.png`（模式 2 绑定：原始 `Connection refused` 报错已消除，2.5D 实时角色 `3766V/5778T/Inv 0 · 0.5ms`）；
    - `pure_native_2_motion_retarget.png`（模式 3 动画：新增离线视频动作重定向卡片）；
    - `pure_native_3_pet_voices_720p.png`（模式 5 桌宠语音：720p 首屏完整展示主合成按钮、`打包独立桌宠包 (pet.json)` 与双标签切换）；
    - `pure_native_4_pet_chat_tab.png`（模式 5 AI 伴侣对话：SSE 流式对话、情绪切换、人设与本地记忆面板）；
    - `pure_native_5_settings_7tabs.png` & `pure_native_6_settings_compliance.png`（7 标签统一设置弹窗：加密密钥保险库 + 纯原生零本地 Web FAQ 与快捷键）；
    - `pure_native_7_library_hub.png`（作品/角色/远程项目/回收站 4 标签管理中心弹窗）。
  - `git diff --check` → 退出码 **`0`**。
- **证据等级与诚实边界**：
  - **A**（纯原生桌面端功能迁移、无头 Go 计算引擎、零本地 Web/Tauri 静态与运行时门禁、离线视频重定向、FF-15 许可/NOTICE 完整性、`1280×720` 纯原生实机 UI 视觉回读）：全部自动化测试与真实产物回读通过。
  - **B**（Windows 宿主机 `Inno Setup 6` 安装包打包、Windows `EnumWindows`/`DwmGetWindowAttribute` 顶沿吸附与 `WS_EX_TRANSPARENT` 鼠标穿透实机交互）：本环境为 Linux 无头容器，需在 Windows 宿主机或 GitHub Actions `windows-latest` 流水线实测最终确认。

## 2026-12-28 · `main` 主形态统一对齐（Rust 原生主壳 + Go API + Next.js Web 语音台 + 桌面打包与能力白名单，分支 `main`）

- **用户决策与分支收口**：
  - 用户明确确认：**以 `main` 分支统一形态为主**——保留 `origin/main` 的默认桌面壳架构（`native/studio` `pygmalion-studio.exe` + Inno Setup 6 安装包 + `live2d-api.exe` 内嵌 `web/out`），并将全部 v4–v8 能力（本地离线 Kokoro v1.1 TTS、50 种内置分类音色、OpenVoice V2 零样本声音克隆/融合、30fps AEIOU 口型、52 槽位分层桥接脚本）同步贯穿至 Go API、Next.js Web UI 与桌面打包/发布策略清单。
  - 已将本地 `main` 干净快进至 `origin/main`（`271673b`）并快进合并 `feat/a-grade-core-breakthrough`（`b5ff876`，领先 `origin/main` 3 个本地提交，**未推送**）；当前主形态统一改动留作 `main` 工作区未提交变更，等待用户审阅后再决定提交/推送。
- **核心改动清单（`main` 未提交）**：
  1. **Go 后端语音合成/克隆/融合服务与路由**：
     - 新增 `api/services/voice_service.go`（`VoiceService`：调用 `scripts/studio_voice.py` 子进程并复用 `configurePythonProcess`/`killPythonProcess`，严格校验音色 ID/文件名/符号链接，缺省授权时 fail-closed 返回 `ErrVoiceConsentMissing`，与 Rust 原生壳共享 `workspace/voices` 声纹目录）。
     - 新增 `api/handlers/voice.go` 与 `api/handlers/voice_test.go`（注册 `GET /api/voice/status`、`GET /api/voice/list`、`POST /api/voice/synthesize`、`POST /api/voice/clone` [25 MB 限制 + `RIFF..WAVE` 魔数校验 + 即时清理临时 WAV]、`POST /api/voice/blend`、`DELETE /api/voice/profiles/:id`、`GET /api/voice/audio/:file`），并挂载至 `api/main.go` 与 `api/handlers/handlers.go`。
  2. **Next.js Web 语音合成与克隆工作台**：
     - 更新 `web/lib/api-client.ts`（新增 7 个强类型语音 API 方法与类型定义）与 `web/pages/voice.tsx`（升级为完整 50 音色 7 分类筛选 + 实时搜索 + 语速/音色迁移强度调节 + 合成试听/下载 + 零样本克隆授权门禁表单 + 双声线融合 + 30fps AEIOU 口型与本地麦克风/音频分析）。
  3. **桌面打包、能力组、发布策略、Rust 兼容目录与许可署名对齐**：
     - `requirements.desktop.txt`：新增 `sherpa-onnx>=2.0.0`（Apache-2.0，经 `importlib.metadata` 实测仅依赖 `sherpa-onnx-core`，不引入 `onnxruntime`，与 Windows `onnxruntime-directml` 零冲突）。
     - `core/capabilities.py`、`api/services/capability_manager.go`、`api/services/capability_install_steps_test.go`：保留原 `tts`（`edge-tts`）兼容，新增 `tts_local`（`sherpa-onnx>=2.0.0`，单步安装不触发 DirectML 冲突）。
     - `scripts/build_desktop_bundle.py` 与 `scripts/release_policy.py`：在 `APP_FILES` 中统一纳入 `scripts/studio_voice.py`、`scripts/studio_segment_52.py`、`scripts/download_models.py`、`scripts/windows/hashes.json`，修复 `copy_app_tree` 为嵌套脚本路径自动创建父目录，在 `audit_release` 中精确白名单放行且 fail-closed 拦截未授权 `app/scripts/*` 文件，并在 `SMOKE_OPTIONAL` 中登记 `sherpa_onnx`；新增 `scripts/test_build_desktop_bundle_prune.py` 与 `scripts/test_release_policy.py` 回归测试。
     - `NOTICE`：登记随包组件 `sherpa-onnx`（Apache-2.0）及按需下载权重 `kokoro-multi-lang-v1_1`（Apache-2.0）与 `OpenVoice V2 ONNX`（MIT）。
     - `native/studio/src/compatibility.rs`：将 6 项新增 `/voice/*` 路由（含 `POST /voice/clone` 字段名 `file`）同步登记至原生兼容操作台。
     - `.github/workflows/ci.yml` 与 `.github/workflows/tauri-build.yml`：CI `python-checks` 补齐 `llm_bridge/tts/test_voice_clone_and_tts.py` 与 `scripts/test_release_policy.py`；桌面构建路径过滤补齐 `scripts/studio_*.py`、`scripts/download_models.py`、`scripts/release_policy.py`、`scripts/windows/hashes.json`。
- **实测命令、退出码与跨栈真实产物验收（Linux x86_64，Go 1.26，Node 22 / Next.js 16.5.2，Rust 1.100，Python 3.12 `.venv-verify`）**：
  - `cd web && npm test && npx tsc --noEmit && NEXT_STATIC_EXPORT=1 npm run build && cd .. && bash scripts/check-license-bundle.sh web/public web/out` → 退出码 **`0`**（4/4 Web 测试通过，TypeScript `0` 错，21/21 静态页面含 `/voice` 导出成功，**FF-15 `LICENSE`/`NOTICE` 逐字节校验通过**）。
  - `cd api && go vet ./... && go test ./... && go build -trimpath -tags nomsgpack -o <scratch>/live2d-api-test .` → 退出码 **`0`**（`live2d-api` / `config` / `handlers` / `services` 全绿，二进制编译成功）。
  - `python3 scripts/check_native_redlines.py && cargo test --locked --manifest-path native/studio/Cargo.toml --quiet` → 退出码 **`0`**（36 Rust 文件，5/5 门禁，0 生产 `.unwrap()`；**`69 passed; 0 failed`**）。
  - `.venv-verify/bin/python -B -m pytest -q core/segment_engine/ live2d_builder/ llm_bridge/tts/ scripts/test_release_policy.py scripts/test_build_desktop_bundle_prune.py scripts/test_check_desktop_web.py --ignore=core/segment_engine/test_kmeans_memory.py` → 退出码 **`0`**（**`301 passed, 4 subtests passed`** in 57.82s）。
  - **真实编译产物 `live2d-api-test` 实时 HTTP 端到端语音闭环验收**（`.venv-verify/bin/python -B <scratch>/e2e_voice_api.py`，退出码 **`0`**，真实绑定 `127.0.0.1:18879` 并在结束后清理进程）：
    - `GET /api/voice/status` → HTTP `200`，`builtin_count=50`，`tts_available=true`，`clone_available=true`；
    - `GET /api/voice/list` & `?category=loli` → HTTP `200`，`50` 内置音色 / `7` 分组 / `8` 萝莉音色；
    - `GET /api/capabilities` → HTTP `200`，`tts_local`（`sherpa_onnx=true`, `installed=true`）正常回报；
    - `POST /api/voice/synthesize`（`loli_soft`）+ `GET /api/voice/audio/...` → HTTP `200`，回读 PCM-16 WAV `297,536 B` / `6.198 s`，中位基频 **`363.64 Hz`**，削波 **`0`**，`186` 帧 30fps 口型；
    - `POST /api/voice/clone`（未授权）→ HTTP **`403`**（fail-closed 拦阻）；
    - `POST /api/voice/clone`（已授权 + 跨性别 `zh_female_gentle`→男声参考样本）+ `POST /api/voice/synthesize`（`clone:e2e_cloned_male`）→ HTTP `200`，声纹余弦相似度 **`0.4976 → 0.8426`**（**`+0.3450`**），中位基频 **`141.35 Hz`**，削波 **`0`**，`194` 帧 30fps 口型；
    - `POST /api/voice/blend`（50/50 融合）→ HTTP `200`；`DELETE /api/voice/profiles/:id` → HTTP `200`（`3/3 deleted`）。
  - `git diff --check` → 退出码 **`0`**。
- **证据等级与诚实边界**：
  - **A**（跨栈 Go API / Next.js Web 语音台 / Rust 原生壳兼容目录 / 桌面打包脚本与发布策略单测 / 实时 HTTP WAV 合成与 OpenVoice V2 克隆融合闭环）：全部自动化测试与真实 HTTP 回读通过。
  - **B**（Windows Inno Setup 6 安装包真实构建与宿主机安装验收）：本环境为 Linux 无头容器，无法直接运行 `ISCC.exe` / Windows 嵌入式 Python `win_amd64` 轮子装配；已通过隔离单测、发布策略校验与 `tauri-build.yml` 路径同步，待在 Windows CI（`windows-latest`）或本机 Windows 宿主机实测确认。

## 2026-12-28 · v8 内置 50 种常见离线神经音色库（萝莉/少女/御姐/正太/大叔/播音/英文）与工作台分类检索升级（分支 `feat/a-grade-core-breakthrough`）

- 触发需求：用户要求先内置 50 种常见音色（“目前需要先内置50种常见的音色出来，比如说萝莉音等”）。严格遵循真实声学实测原则，**先对本地 `kokoro-multi-lang-v1_1` 全部 103 个真实神经音色（`sid 0..102`）逐一跑出基频 F0（`99.8–313.7 Hz`）与频谱质心（`766–2607 Hz`）建档**（`scratch/kokoro_103_profile.json`），再精准编排 50 种常见音色，保证 **46/46 个中文音色全部采用互不重复的真实独立神经 `speaker_id`**，并保留全部 10 个旧音色 ID 兼容。本轮改动与 v6/v7 一并保持**未提交、未推送**。
- 主要代码改动（未提交、未推送）：
  1. **声学音色塑形与角色音效模块（`llm_bridge/tts/voice_fx.py`，新增）**：
     - 实现零第三方依赖（NumPy + SciPy）的相位声码器时域伸缩 + 多相重采样 [`shift_pitch_and_formant`](llm_bridge/tts/voice_fx.py)（在保持语速不变的前提下同步平移基频与声道共振峰，打造自然不发尖的萝莉/正太/Q版团子/低沉魔王音色）；
     - 实现 4 种干净角色音效 [`apply_voice_fx`](llm_bridge/tts/voice_fx.py)（`whisper` 轻语气声、`cyber` 赛博 AI、`radio` 复古广播、`ethereal` 空灵混响），全路径有限值与防削波保护。
  2. **50 种分类内置音色库（`llm_bridge/tts/local_tts.py`、`llm_bridge/tts/voice_studio.py`、`llm_bridge/tts/__init__.py`、`scripts/studio_voice.py`）**：
     - 7 大创作分组共 **50 种音色**：`loli` 萝莉萌系（8：软萌萝莉/傲娇萝莉/奶声甜萝莉/慵懒猫系萝莉/元气小萝莉/小恶魔萝莉/精灵萌宠/Q版团子）、`girl` 少女偶像（10）、`yujie` 御姐熟女（8）、`boy` 少年正太（6）、`male` 青年大叔（8）、`special` 播音特色（6）、`en` 英文双语（4）；
     - `scripts/studio_voice.py list-voices` 新增 `--category` 过滤并输出分组统计；克隆流程对基底音色自动关闭预设 FX（`apply_preset_shaping=False`）确保 OpenVoice V2 声纹纯净。
  3. **Rust 原生工作台 50 音色分类检索面板（`native/studio/src/voice_presets.rs` 新增、`native/studio/src/pet_center.rs`、`native/studio/src/main.rs`、`scripts/check_native_redlines.py`）**：
     - 新增零 `.unwrap()` 的 `voice_presets.rs`（与 Python 50 音色库 1:1 精确镜像，纳入 `check_native_redlines.py` P0 守卫与 Python/Rust 一致性单测）；
     - 模式 5「桌宠中心」右侧栏升级为**当前音色摘要条 + 7 分类标签（`全部 50` / `萝莉萌系` / `少女偶像` / `御姐熟女` / `少年正太` / `青年大叔` / `播音特色` / `英文双语` + `★ 已克隆`）+ 实时关键词搜索框 + 带标签/基频与悬停简介的可滚动音色列表**。
  4. **新增单测**：`llm_bridge/tts/test_voice_clone_and_tts.py`（50 音色完整性与 46/46 唯一中文 speaker、Python↔Rust 1:1 校验、`voice_fx` ±2 半音基频与 4 音效检验、真模型萝莉→御姐→正太→魔王基频阶梯校验）；`native/studio/src/voice_presets.rs`（50 音色唯一性与分类/搜索过滤测试）。
- 实测命令、退出码与真实声学/界面产物回读（Linux x86_64，`.venv-verify/` Python 3.12.16，CPU）：
  - `python3 scripts/check_native_redlines.py` → 退出码 **`0`**（36 个 Rust 文件，0 违例，`5/5` 门禁通过，`0` 生产 `.unwrap()` 于 7 个 P0 模块）。
  - `cargo test --locked --manifest-path native/studio/Cargo.toml` → 退出码 **`0`**（**`69 passed; 0 failed`**）；Release 编译 `0` warning。
  - `.venv-verify/bin/python -B -m pytest -q core/segment_engine/ live2d_builder/ llm_bridge/tts/ scripts/test_release_policy.py --ignore=core/segment_engine/test_kmeans_memory.py` → 退出码 **`0`**（**`275 passed`**，含 11/11 语音单测与真模型测试）。
  - **50/50 全量真实 WAV 合成与逐个回读验证**（`.venv-verify/bin/python scratch/run_50_voices_bench.py`，退出码 **`0`**，总耗时 `86.1s`，报告 `scratch/voice_50_bench/report_50_voices.json`，视觉回读总图 `v8_50_voices_catalog_audit.png`，精选可试听 WAV `v8_loli_soft.wav`、`v8_loli_tsundere.wav`、`v8_yujie_queen.wav`、`v8_boy_shota.wav`、`v8_male_ceo.wav`、`v8_spec_cyber_ai.wav`）：
    - `50/50` PCM-16 WAV 回读全部有限值、**`0` 削波样本**、**`0` NaN/Inf**；
    - 实测各分类中位基频呈清晰阶梯分布：`萝莉萌系 (8)` **`326.6 Hz`** (`307.7–358.2 Hz`) > `少女偶像 (10)` **`261.6 Hz`** (`226.4–311.7 Hz`) > `御姐熟女 (8)` **`210.6 Hz`** (`189.0–233.0 Hz`) > `少年正太 (6)` **`166.7 Hz`** (`160.5–186.8 Hz`) > `青年大叔 (8)` **`134.8 Hz`** (`110.6–177.8 Hz`)，`播音特色 (6)` `110.9–262.3 Hz`，`英文双语 (4)` `162.2–240.0 Hz`。
  - **Xvfb `1280×720` Release GUI 实测**（`.venv-verify/bin/python scratch/run_v8_50voices_gui_audit.py`，退出码 **`0`**，视觉回读 `v8_gui_50_voices_studio.png` 与 `v8_gui_50_voices_loli_tab.png`）：分类标签、搜索框、当前选中 `软萌萝莉 (336Hz)`、可滚动 50 音色列表及 3 个已克隆音色均完整渲染，0 崩溃、0 遮挡 ✅。
- 证据等级与诚实边界：
  - **A**（50 种内置离线音色全量 WAV 合成、声学基频分层、零削波回读、Python↔Rust 1:1 镜像与 Xvfb 分类检索界面）：50/50 WAV 真实回读通过、`v8_50_voices_catalog_audit.png` 与 `v8_gui_50_voices_studio.png` 视觉回读通过、`69` Rust + `275` Python 单测全绿。
  - **B**（主观人耳试听与 Windows 外放调优）：本容器无物理声卡，需用户在 Windows 宿主机实际试听 6 份示范 WAV 及工作台内 50 音色后按个人偏好微调个别音色的默认语速或半音偏移。

## 2026-12-28 · v7 本地离线神经语音合成（Kokoro v1.1）与零样本声音克隆（OpenVoice V2 ONNX）全链路落地（分支 `feat/a-grade-core-breakthrough`）

- 触发需求：用户要求制作语音合成与声音克隆能力（“可以实现语音的克隆及自己合成出语音出来”），要求全本地、无外部 API、商业许可洁净、非静音占位、打通 Python 推理与 Rust 原生工作台 `pygmalion-studio` 并驱动 2.5D Live2D 实时口型。本轮改动与 v6 改动一并保持**未提交、未推送**。
- 模型与运行时许可、来源、哈希与资源实测登记（遵循 `AGENTS.md`；全部模型权重存放于 `.gitignore` 忽略目录 `assets/models/`，零权重入库）：
  1. **推理运行时**：`sherpa-onnx==2.0.4`（**Apache-2.0**）+ `onnxruntime==1.32.0`（**MIT**）+ `scipy==1.18.1`（BSD-3）+ `numpy==2.5.5`（BSD-3）；**零 PyTorch 依赖**。
  2. **本地基础神经语音（TTS）**：`kokoro-multi-lang-v1_1`（FP32 ONNX，源自 `hexgrad/Kokoro-82M-v1.1-zh` / `k2-fsa/sherpa-onnx` 发布包 `kokoro-multi-lang-v1_1.tar.bz2`，许可：**Apache-2.0**，允许商用与再分发，无非商用限制；显式排除存在 STFT 0/0 NaN 缺陷的 `kokoro-int8`）：
     - 本地路径：`assets/models/tts/kokoro-multi-lang-v1_1/`（已核对包内 `LICENSE` 为 Apache-2.0）；
     - 归档 SHA256（锁定于 `scripts/windows/hashes.json`）：`6875844c082121da6e448dcb1e7f22f579042589e48611907a7d4913e88bed62`；
     - `model.onnx`：`311 MiB`，SHA256 `99db0bc8fd0c5033d249fe922db16768b71b4a6b26cfd93d206fbf66c76efb5f`；`voices.bin`：`52 MiB`（`103` 个中/英音色，`24,000 Hz`）。
  3. **零样本声音克隆**：`OpenVoice V2 ONNX`（源自 `Miyauel/openvoice-v2-onnx`，精确转换自 `myshell-ai/OpenVoiceV2@f36e7ed`，许可：**MIT**，已核对本地 `LICENSE` `Copyright (c) 2024 MyShell.ai`，允许商用与再分发；显式拒绝 `k2-fsa/ZipVoice` Emilia 权重因其为 `CC-BY-NC-4.0` 非商用）：
     - 本地路径：`assets/models/voice_clone/openvoice_v2/`；
     - `tone_encoder.onnx`：`3.2 MiB`（`3,258,308 B`），SHA256 `48792fdb95ee11599bdf4d3651373a049f2663ee53596027527ffcc6ba3e030f`；
     - `tone_converter.onnx`：`123 MiB`（`128,054,712 B`），SHA256 `8d03607f8657844f42fed754a2b1488313acf3a33af071ce2413c53f79bf5f6f`（`22,050 Hz`，256 维声纹嵌入）；
     - 资源实测（CPU `CPUExecutionProvider`）：参考音频声纹提取 `576–605 ms`，6.6s 中文句合成 `6.13 s`（基础）/ `8.46–10.40 s`（含跨性别零样本克隆与相似度复核），无需独显即可离线运行，有 CUDA 时自动优先 `CUDAExecutionProvider`。
  4. **可选轻量中文回退**：在 `scripts/download_models.py` 与 `scripts/windows/hashes.json` 中一并登记 `--model tts-piper`（`vits-piper-zh_CN-xiao_ya-medium`，**MIT**），所有下载均经 `_download_checked()` 强 SHA256 校验与 `tarfile.extractall(..., filter="data")` 安全解包。
- 主要代码改动（未提交、未推送）：
  1. **Python 语音合成、克隆与真音频口型引擎（`llm_bridge/tts/`、`scripts/studio_voice.py`、`drivers/audio/studio.py`）**：
     - `llm_bridge/tts/lip_sync.py`（新增）：`load_wav_mono`（8/16/24/32-bit PCM & float WAV + 多相重采样，无 ffmpeg 依赖）、`save_wav_pcm16`（原子写出 + NaN/空波形拦截）、`trim_silence`、`estimate_median_f0_hz`、`extract_audio_metrics`、`extract_lip_sync_timeline`（30fps 真实 RMS `mouth_open` + 5 个严格互斥 F1/F2 共振峰频带唯一映射 `A/I/U/E/O`）。
     - `llm_bridge/tts/voice_clone.py`（新增）：`validate_voice_id`（防路径穿越与 Windows 保留名）、`compute_linear_spectrogram`（对齐 OpenVoice V2 反射填充 384 + 周期 Hann 窗 STFT）、`embedding_cosine_similarity`、`OpenVoiceV2Cloner`（纯 ONNX Runtime 动态张量绑定 + 长音频分段平均声纹）、`VoiceProfileStore`（**fail-closed 合法授权门禁 `consent_confirmed=True`**、原子保存 `profile.json` + `embedding.npy`、`enroll_from_wav`、`blend_profiles`、`delete_profile`）。
     - `llm_bridge/tts/local_tts.py`（新增）：`LocalNeuralTTSProvider(TTSProvider)`，内置 10 项经基频实测验证的 Kokoro v1.1 中/英音色预设（`zh_female_gentle/clear/bright`、`zh_neutral_alto`、`zh_male_warm/clear/deep`、`en_female_maple/sol/vale`）与 `sid:<0..102>` 直选、`suggest_base_voice_for_f0` 自动匹配基频基底音色。
     - `llm_bridge/tts/voice_studio.py`（新增）+ `llm_bridge/tts/__init__.py`（更新）：统一门面 `VoiceStudioService`，串联基础合成、零样本音色克隆、双音色融合、删除、声纹余弦相似度复核与 30fps 口型 JSON 导出。
     - `scripts/studio_voice.py`（新增）：单行 JSON-over-stdout 统一桥接 CLI（`status` / `list-voices` / `clone` / `blend` / `delete` / `synthesize` + 可选 `--play`）。
     - `drivers/audio/studio.py`（更新）：`tts` 模式改为默认优先本地离线 `LocalNeuralTTSProvider`，未安装时再回退 `EdgeTTSProvider`。
     - `llm_bridge/tts/test_voice_clone_and_tts.py`（新增）：9 项单测与真模型端到端集成测试（涵盖 WAV 读写重采样、F0 测准、全部 A/I/U/E/O+静音共振峰辨识、ID 安全校验、fail-closed 授权拦截、双音色融合、真模型中英合成与跨性别零样本克隆相似度跃升校验、CLI 子进程测试）。
  2. **Rust 原生工作台集成与红线门禁（`native/studio/src/`、`scripts/check_native_redlines.py`）**：
     - `compliance.rs`：新增 `#[serde(default)]` 与 `voice_cloning_ownership_consent: bool`（默认 `false` fail-closed，兼容旧版 `settings.json`），新增 Kokoro/OpenVoice V2/sherpa-onnx 许可卡片与显式声音克隆授权勾选框。
     - `workspace_store.rs`：`WorkspaceLayout::open` 新增 `voices` 目录并暴露 `voices_dir()`。
     - `param_mixer.rs` + `main.rs`：`LipSyncInput` 新增连续五元音权重 `vowels: Option<[f32; 5]>`，实现真实音频共振峰平滑驱动 `vowel_a/i/u/e/o` 与 `mouth_open`，兼容原有单音素路径。
     - `pet_center.rs`：扩展 `TtsEngine::{LocalNeural, VoiceClone, LocalPiper, LocalVoicevox, EdgeTtsOnline}`（`PersistedRoster` 保持 `#[serde(default)]` 兼容旧名单）；升级 `LipSyncPlayer` 支持 30fps 真实音频 `AudioLipSyncTimeline` 帧播放；在模式 5 右侧栏新增可滚动的**本地神经语音合成**与**零样本声音克隆（OpenVoice V2 · MIT）**工作台（非阻塞后台线程调用 `scripts/studio_voice.py`、受 `consent.voice_cloning_ownership_consent` 强门控、支持参考 `.wav` 声纹提取、克隆音色切换/删除、双音色融合、实时声学指标展示与 2.5D 角色同步张嘴）；生产代码 `0` 处 `.unwrap()`。
     - `scripts/check_native_redlines.py`：升级至 `5/5` 显式隐私/授权门禁校验（纳入 `pet_center.rs` 的 `voice_cloning_ownership_consent`）。
- 实测命令、退出码与真实声学/界面产物回读（Linux x86_64，`.venv-verify/` Python 3.12.16，CPU）：
  - `python3 scripts/check_native_redlines.py` → 退出码 **`0`**（35 个 Rust 文件，0 违例，**`5/5` 门禁通过**，`0` 生产 `.unwrap()`）。
  - `cargo test --locked --manifest-path native/studio/Cargo.toml` → 退出码 **`0`**（**`68 passed; 0 failed`**）。
  - `cargo build --locked --release --manifest-path native/studio/Cargo.toml` → 退出码 **`0`**（0 warning）。
  - `.venv-verify/bin/python -B -m pytest -q core/segment_engine/ live2d_builder/ llm_bridge/tts/ scripts/test_release_policy.py --ignore=core/segment_engine/test_kmeans_memory.py` → 退出码 **`0`**（**`273 passed`**，含 9/9 语音合成与克隆测试）。
  - `git diff --check` → 退出码 **`0`**。
  - 真模型神经合成 + 跨性别零样本声音克隆 + 双音色融合基准（`.venv-verify/bin/python scratch/run_voice_bench.py`，退出码 **`0`**，报告 `scratch/voice_bench/voice_bench_report.json`，频谱/波形/口型视觉回读图 `v7_voice_clone_acoustic_audit.png`，可播放 WAV 产物 `v7_demo_zh_female.wav`、`v7_demo_zh_male.wav`、`v7_demo_en_female.wav`、`v7_demo_cloned_to_male.wav`、`v7_demo_cloned_blended.wav`）：
    - 未传 `--consent-confirmed` 克隆请求：被 fail-closed 拦截（退出码 `1`，JSON 错误明示授权要求）✅；
    - 跨性别克隆（女声基底 `zh_female_gentle` `233.01 Hz` → 深沉男声参考 `ref_male` `139.53 Hz`）：256 维声纹余弦相似度 **`0.5036 → 0.8717`（`+0.3681`）**，中位基频 F0 迁移至 **`140.45 Hz`**（与目标参考仅差 `0.92 Hz`），`6.653s`、`-17.25 dBFS`、`0` 削波、`200` 帧 30fps AEIOU 口型 ✅；
    - 反向跨性别克隆（男声基底 `zh_male_warm` → 元气女声参考 `ref_female` `266.67 Hz`）：声纹相似度 **`0.3965 → 0.8019`（`+0.4054`）**，F0 迁移至 **`272.22 Hz`**，`6.339s`、`-17.20 dBFS`、`0` 削波 ✅；
    - 50/50 双音色融合（`demo_ref_male + demo_ref_female`）：F0 **`198.65 Hz`**（精确居中），与融合目标声纹相似度 **`0.7344`**，`6.780s`、`-18.81 dBFS`、`0` 削波 ✅；
    - `7/7` 份合成与克隆 PCM-16 WAV 回读通过（全部有限值、`0` NaN、`0` 削波样本、`-16.15` 至 `-21.37 dBFS`）。
  - Xvfb `1280×720` Release GUI 实测（`.venv-verify/bin/python scratch/run_v7_voice_gui_audit.py`，退出码 **`0`**，视觉回读 `v7_gui_voice_clone_studio.png` 与 `v7_gui_voice_clone_scrolled.png`）：
    - 在模式 5「桌宠中心」点击 `合成语音并驱动口型`，Rust 后台线程成功调用 `scripts/studio_voice.py` 生成真实 WAV（`speech_1798426249545.wav`）与 30fps 口型 JSON（`speech_1798426249545_lipsync.json`），状态栏实时显示 `Kokoro 本地神经语音 完成：7.90s · -26.1dBFS · F0 229Hz`，绿色 `音频共振峰` 徽标点亮，2.5D 角色同步张嘴说话（`Mouth 39%–42%`）同时眼球跟随鼠标，右侧克隆工作台完整列出 3 个已保存克隆音色且未勾选授权时克隆按钮保持禁用，`0` 崩溃、`0` 布局遮挡 ✅。
- 证据等级与诚实残余缺口：
  - **A**（本地神经 TTS 合成、OpenVoice V2 零样本声音克隆/融合、fail-closed 授权门禁、30fps 真实音频 AEIOU 共振峰口型与 Rust 工作台端到端集成）：7/7 WAV 回读零削波、双方向跨性别声纹余弦相似度 `+0.368/+0.405` 实测跃升、`v7_voice_clone_acoustic_audit.png` 频谱/口型回读通过、`v7_gui_voice_clone_studio.png` Xvfb 实机按钮触发合成并驱动 2.5D 角色张嘴通过、`68` Rust + `273` Python 单测全绿、`5/5` 门禁通过。
  - **B**（宿主机物理扬声器外放与真实人声麦克风录音克隆）：当前运行环境为 Linux 无头容器（无声卡/麦克风硬件），`scripts/studio_voice.py --play` 已如实降级提示无扬声器并保留 WAV 文件；Windows 真机 `winsound` 外放听感与真实真人录音样本的零样本克隆主观音质仍需在 Windows 宿主实机听测验收。

## 2026-12-28 · v6 彩色虹膜与闭眼实体化、兽尾/纯色开衫拆分、全身颈/眼白补全与 Rust 2.5D 立体转头深化（分支 `feat/a-grade-core-breakthrough`）

- 触发需求：在 commit `3e0a336` 基础上继续自主推进核心视觉质量突破。首先直接回读 5 角色 v5 Rust 2.5D 实时渲染拼接图（`scratch/v5_live25d_inspect.png`），定位并根治了 4 项单测无法暴露的真实视觉缺陷：
  1. `demo_catgirl`/`male_jacket`/`gothic_collar`/`fantasy_asym` 眨眼时彩色虹膜仍透出（根因：`self_split.py` 仅按白/墨线抓眼，彩色动漫虹膜被遗留在 `face` 或渗入 `hair_back`、`composer.py` 闭眼图未填内部空洞、`eyewhite_*` 眼白底图补全仅在 `portrait=True` 时运行）；
  2. `chibi_q` 转头/低头时 `hair_back` 滑出两只绿色“幽灵眼”与下巴颈影黑缝（根因：绿虹膜与下巴暖色阴影被兜底规则归入 `hair_back`，且全身模式未启运动感知型颈部下巴/衣领后伸补全）；
  3. `chibi_q` 纯色薄荷绿开衫袖管并入 `clothes_top`，`fantasy_asym` 白色狐尾留在 `accessories` 未触发 `Tail` 骨与尾部物理；
  4. Rust 2.5D 转头（±28°）立体景深偏保守、张嘴以中点拉伸上侵人中。
- 主要代码改动（未提交、未推送）：
  1. **完整彩色虹膜/眼白拆分 + 兽尾提升 + 纯色开衫切袖（`core/segment_engine/self_split.py`、`core/segment_engine/part_split.py`）**：
     - `self_split.py`：将 `"tail"` 注册进 `STANDARD_PARTS`；`_Geometry.in_eye_socket_core` + `_assign_part` 在 `nose`/`hair` 之前直接捕获眼窝核心内彩色动漫虹膜，并增设下颌/颈中轴防渗入 `hair_back` 护栏；`_carve_face_features` 回收 `hair_back` 中孤立眼窝虹膜块、闭合眼轮廓内部空洞并同步从 `hair_back` 扣除；新增 `_carve_uniform_sleeves`（纯色宽开衫沿肩-腋凹口切出双袖）与 `_promote_protruding_tail`（边缘合并后将大型远外侧兽尾提升为独立 `tail` 层、回收孤立下巴颈影至 `neck`）。
     - `part_split.py`：`split_eye_parts` 升级为**亮度 + 低饱和度**联合拆分（明亮高饱和度天蓝/翠绿/浅紫虹膜完整留在 `irides_*`，避免被亮度阈值切裂进 `eyewhite_*`）。
  2. **全身运动感知型遮挡补全与实体闭眼（`core/segment_engine/composer.py`）**：
     - 全身模式启用 `neck` 向上伸入下巴后方（`0.24*fh`）与向下伸入衣领后方（`0.08*fh`）的遮挡补全；
     - 全身模式放开 `eyewhite_*` 的 `_sclera_base` 眼白底图补全（眼动时虹膜后方不再漏肤色）；
     - `_synthesize_eyelid` 闭合眼部掩码内部空洞并外扩 1px（裁剪于脸部有效区），补充浅色睫毛兜底，保证闭眼图 100% 实体覆盖整颗眼球。
  3. **Rust 2.5D 立体转头深化、清晰闭眼与上唇锚定张嘴（`native/studio/src/live_preview.rs`）**：
     - `deform_vertex_25d` 深化 `C^∞` 高斯颅骨景深（`rz 0.40→0.54`、`yaw 0.65→0.78`、`pitch 0.55→0.66`、`focal 4.2→3.55`），新增 `HeadBase` 3/4 颊轮廓内收与下颌转向微雕（严格保正定 Jacobian），提升前发/侧发视差层级；
     - 嘴部张开锚定上唇上缘向下展开（不侵占人中）；同步 GPU 与离屏光栅的闭眼/口内渐隐区间（`open<=0.18` 睁眼完全淡出，闭眼睑平滑全不透明）。
  4. **新增单测**：`core/segment_engine/test_standard_hierarchy.py`（+2：彩色虹膜捕获与饱和度拆分 + 兽尾归类与纯色开衫切袖）。
- 实测命令、退出码与 5 角色全链路验证（Linux x86_64，`.venv-verify/` Python 3.12.16，CPU）：
  - `python3 scripts/check_native_redlines.py` → 退出码 **`0`**（35 Rust 文件，0 违例，4/4 门禁）。
  - `cargo test --locked --manifest-path native/studio/Cargo.toml` → 退出码 **`0`**（**`65 passed; 0 failed`**）。
  - `cargo build --locked --release --manifest-path native/studio/Cargo.toml` → 退出码 **`0`**（0 warning）。
  - `.venv-verify/bin/python -B -m pytest -q core/segment_engine/ live2d_builder/ scripts/test_release_policy.py --ignore=core/segment_engine/test_kmeans_memory.py` → 退出码 **`0`**（**`264 passed`** in 15.19s）。
  - `git diff --check` → 退出码 **`0`**。
  - 5 角色 v6 全链路实测（`.venv-verify/bin/python scratch/run_v6_full_bench.py`，退出码 **`0`**，完整指标 `scratch/audit_25d_v7_eye_3d/v6_metrics.json`，已逐张视觉回读 `v6_live25d_showcase.png`、`v6_seg_head_contact_sheet.png`、`v6_seg_body_audit.png`、`v6_mesh_rig_showcase.png` 并生成 5 角色动图 `v6_5char_live25d.gif`）：
    - `demo_catgirl`：`46L`，左眼 `(w:915, i:645, lid:1086)`（对比 v5 `lid:501` 翻倍并 100% 实心闭眼），Python `5178v/6845t` (`maxAR=12.28`, `sliv=0`, `uncov=0`, `off=0`, `legX=False`, `unb=0`)；Rust `3707v/5686t`、`inv_42f=0`、`xpbd_nan=0`、`mae=6.69`、`PSD=5,165 KB` ✅。
    - `male_jacket`：`39L`，左眼 `(w:274, i:157, lid:399)`，Python `4815v/6652t` (`maxAR=12.50`, `sliv=0`, `uncov=0`, `off=0`, `legX=False`, `unb=0`)；Rust `3117v/4724t`、`inv_42f=0`、`xpbd_nan=0`、`mae=5.65`、`PSD=4,604 KB` ✅。
    - `gothic_collar`：`45L`，左眼 `(w:1128, i:773, lid:1411)`（对比 v5 `lid:256` 提升 5.5×，紫虹膜完全闭眼不透色），Python `6602v/9652t` (`maxAR=11.32`, `sliv=0`, `uncov=0`, `off=0`, `legX=False`, `unb=0`)；Rust `3568v/5392t`、`inv_42f=0`、`xpbd_nan=0`、`mae=7.63`、`PSD=5,355 KB` ✅。
    - `chibi_q`：`45L`，左眼 `(w:4220, i:2243, lid:4809)`，**`Back Hair` 幽灵绿眼与下巴颈影 100% 清除**，**纯薄荷绿开衫双袖完整切出且双肘分离（`arms=6`）**，Python `7067v/9156t` (`maxAR=12.36`, `sliv=0`, `uncov=0`, `off=0`, `legX=False`, `unb=0`)；Rust `3796v/5762t`、`inv_42f=0`、`xpbd_nan=0`、`mae=7.57`、`PSD=5,489 KB` ✅。
    - `fantasy_asym`：`43L`，**`tail=True/True`（独立 `tail` 层 + `Tail` 骨骼 + `TailSwing` 变形器 + `physics3.json` 第 16 组尾物理 + Rust `PartGroup::Tail` XPBD 摇尾全部自动打通）**，左眼 `(w:1354, i:944, lid:1619)`，Python `8268v/11358t` (`maxAR=11.77`, `sliv=0`, `uncov=0`, `off=0`, `legX=False`, `unb=0`)；Rust `3319v/4914t`、`inv_42f=0`、`xpbd_nan=0`、`mae=10.97`、`PSD=5,231 KB` ✅。
- 证据等级与诚实残余缺口：
  - **A**（5 角色 2.5D 立体转头、全量 5/5 实体闭眼、眼白底图补全、颈部下巴后伸补全、兽尾全链路打通、自适应网格/骨骼/变形器/XPBD 稳定零翻转）：210/210 帧零翻转三角、18,000 帧零 XPBD NaN、264 Python + 65 Rust 单测全绿、5/5 PSD 双向回读通过。
  - **B**（全身与头部分层 v6）：5 类跨画风角色均完成端到端视觉回读，待扩充真实外部画师立绘大批量留出集实测。
  - **C**（诚实记录的残余缺口）：① `chibi_q` 在极限低头（`turn_dn_c`）时下巴描线下方仍有一条轻微深色领口交界影（来自原画领口深色描线）；② `gothic_collar` 袖口蕾丝碎边落在 `accessories`；③ 导出包（RLE PSD / `physics3.json` / `Exp3` / `Animation` / `.vtube.json`）、Windows 透明穿透桌宠、物理摄像头 30/60fps 实测延迟与本地 TTS 语音出声仍需 Windows 真机宿主验收。

## 2026-12-27 · v5 全身分层纠偏、自适应网格自动布点与骨骼/变形器/权重修复（分支 `feat/a-grade-core-breakthrough`）

- 触发需求：用户要求重点解决剩余的**全身/头部分层问题**与**网格绑定、自动布点、骨骼枢轴、变形器覆盖与蒙皮权重问题**。本轮改动与前轮商业导出器改动一并保持**未提交、未推送**，零引入参考模型任何像素/贴图/专有资产。
- 实测前视觉诊断发现的根因（基线留档 `scratch/diag_seg_mesh_rig/`）：
  1. `demo_catgirl` 垂过腰线的外侧裸露小臂落入 `legs/thigh_L/R`，导致髋关节钉在手肘；`chibi_q` 双马尾高光丝与额顶刘海高光渗入 `face`/`neck`，使 `Head` 枢轴飙到眼线以上（`y=252`）；`fantasy_asym` 白色狐尾误入 `legwear`、左狼耳尖误入 `arm_R` 使 `ArmBack_R` 飞到耳尖（`y=157`）。
  2. `BoneHierarchy._proportion_positions` 采用原点中心坐标系（`Neck=(0,60)`、`Tail=(0,200)`）且左右符号与图像坐标相反，导致未实测骨骼飞离画布、无尾巴角色挂出悬空 `Tail` 骨、纯裤装角色（`male_jacket`）左右腿骨 X 形交叉；`face_shadow`、`neck_shadow`、`hair_side_L/R` 存在漏绑或左右绑反。
  3. Python `MeshGenerator` 凸包过滤对凹口空空气跨接三角过宽（`maxAR 18.3–19.5`），面部/关节/发丝特征自动布点稀疏；Rust `live_preview.rs` 使用可分离均匀网格且 `clothes_bottom` 未归入 `SkirtCloth`，高曲率薄层（`gothic_collar`）边缘贴合后出现 2 处翻转三角。
- 主要代码改动（未提交）：
  1. **全身与头部分层纠偏（`core/segment_engine/self_split.py`）**：
     - `_Geometry` 引入头身比自适应腰线 `waist_frac = clip(0.30 + (head_ratio - 0.14) * 1.25, 0.28, 0.43)` 与解剖腿带半宽 `leg_zone_half_w`；
     - `_assign_part` 收紧 `face`/`neck` 横向边界（`0.62*face_w` / `0.48*face_w`）并强制 `neck` 起点 `>= eye_y`、`cy >= mouth_y`，将额顶与外侧浅暖高光归回 `hair_front`/`hair_back`；在头区拦截兽耳/发饰/刘海暗部（避免进入 `arms`/`clothes_top`）；腰线以下腿带外侧的垂臂/长袖归入 `arms`/`hands`；`legwear` 限定 `cy >= waist_y + 0.34*lower_h` 且 `lat <= 1.05*leg_zone_half_w`（挡掉白色狐尾）；
     - `_carve_face_features` 增加逐列 `has_chin_below` 下巴边界保护，降低 V 脸下巴描线误切为 `lip_lower`。
  2. **骨骼枢轴、映射与变形器完整覆盖（`live2d_builder/bones/deformers.py`、`live2d_builder/pipeline.py`）**：
     - `deformers.py`：将 `Tail` 骨骼归组从 `"body"` 改为 `"tail"`（无尾角色自动裁剪）；补齐 `face_shadow → Face`、`hair_front_left/right → Hair_Front`、`hair_side_l/r → Hair_Side_L/R` 映射；`get_bone_positions` 全部未实测骨骼改在图像坐标系派生并令未实测 `Leg_L/R`、`Calf_L/R` 沿同侧 `Waist → Foot_L/R` 插值（杜绝 `(0,60)`/`(0,200)` 离画布枢轴与左右腿交叉）；`DEFAULT_WARP_DEFORMERS` 将 `face_shadow`/`neck_shadow`/`hair_side_L/R` 分别接入 `HeadRig`/`NeckBand`/`HairSideSwing_L/R`。
     - `pipeline.py`：`_anatomical_joint_positions` 实测输出 `Neck`/`Head`（叠加 `face_box` 下缘防拉偏保护）、`Chest`/`Waist`/`Body`/`Skirt`（钉腰线而非裙底）、`Eye_L/R`/`Mouth`/`Nose` 与纵向有序下肢枢轴。
  3. **Python 自适应网格与自动布点升级（`live2d_builder/mesh/generator.py`）**：
     - 收紧 `SLIVER_AR = 12.5`、`SLIVER_MIN_EDGE = 6.0`；`_build_delaunay` + `_triangle_opaque_ratio` 剔除凹口长边空气桥（`opaque_ratio < 0.30`）同时保持 `0` 漏覆盖像素；`_subdivide_boundary` 新增曲率感知局部加密（`cos_theta < 0.74` 处 `0.58×` 步长）；
     - `_feature_seeds` 实现 8 点关节扇环、面部眼/嘴/鼻与颌颊内缩轮廓环、颈领横向带、3 轨发束/裙摆流向中心线；`_tiny_feature_mesh` 升级为 5×3 轮廓贴合弧形面片；`constrain_weights` 新增 `neck_hinge` 平滑过渡与 4 轮网格邻接反距离拉普拉斯平滑。
  4. **Rust 原生工作台自适应网格与解剖权重（`native/studio/src/live_preview.rs`）**：
     - `clothes_bottom`/`bottomwear` 映射至 `PartGroup::SkirtCloth`；
     - 以 `build_adaptive_mesh` 替换固定规则网格：剔除空单元、压缩顶点、轮廓外缘带 `1.5px` 安全余量贴合、2 轮带相对面积下限守卫（`>= orig_areas * 0.55`、`pull <= 0.45`）的拉普拉斯松弛；
     - 以基于 `FaceMetrics` 关节枢轴的 `anatomical_skin_weight` 替换线性高度热力权重。
  5. **新增单测**：`live2d_builder/mesh/test_mesh_quality.py`（+2：凹口零空气桥 + 面部/弧形细特征自动布点）、`live2d_builder/bones/test_bone_weights.py`（+2：v4 层全绑定/零离画布枢轴/`neck_hinge` + 纯裤装未实测腿骨不交叉）、`native/studio/src/live_preview.rs`（+2：自适应压缩贴合零翻转 + 解剖权重衰减）。
- 实测命令、退出码与 5 角色全链路验证（Linux x86_64，`.venv-verify/` Python 3.12.16，CPU）：
  - `python3 scripts/check_native_redlines.py` → 退出码 **`0`**（35 个 Rust 文件，0 违例，4/4 授权门禁通过）。
  - `cargo test --locked --manifest-path native/studio/Cargo.toml` → 退出码 **`0`**（**`65 passed; 0 failed`**）。
  - `cargo build --locked --release --manifest-path native/studio/Cargo.toml` → 退出码 **`0`**（0 warning）。
  - `.venv-verify/bin/python -B -m pytest -q core/segment_engine/ live2d_builder/ scripts/test_release_policy.py --ignore=core/segment_engine/test_kmeans_memory.py` → 退出码 **`0`**（**`262 passed`** in 17.42s）。
  - `git diff --check` → 退出码 **`0`**。
  - 5 角色全链路回归（`.venv-verify/bin/python scratch/run_v5_seg_mesh_bench.py`，退出码 **`0`**，完整指标 `scratch/audit_25d_v6_seg_mesh/v5_metrics.json`，视觉图已回读 `v5_mesh_rig_showcase.png`、`v5_seg_body_audit.png`、`v5_seg_head_contact_sheet.png`）：
    - `demo_catgirl`：`42L` (`yunet`)，双臂按肘拆分（`arm_upper/lower_L/R + hand_L/R`），Python 网格 `4974v/6536t`（`maxAR=12.28`、`slivers=0`、`uncov=0`、`deg=0`、`nm=0`、`seeds=124/131/155`），`bad_weights=0`、`off_canvas=[]`、`leg_crossed=False`、`unbound=[]`、`Tail=False`；Rust `3339v/5124t`、`inv_42f=0`、`xpbd_nan=0`、`rest_mae_fg_255=6.64`、`PSD=4,849 KB` 回读通过。
    - `male_jacket`：`38L` (`yunet`)，双臂按肘拆分，未实测 `Leg/Calf` 沿双腿平行插值无交叉（`leg_crossed=False`），Python `4746v/6479t`（`maxAR=12.50`、`sliv=0`、`uncov=0`、`seeds=81/93/146`），`bad_weights=0`、`off_canvas=[]`、`unbound=[]`；Rust `3070v/4640t`、`inv_42f=0`、`xpbd_nan=0`、`rest_mae_fg_255=5.62`、`PSD=4,522 KB` 回读通过。
    - `gothic_collar`：`45L` (`yunet`)，双臂按肘拆分、裙身与上衣分离，Python `6068v/8926t`（`maxAR=11.32`、`sliv=0`、`uncov=0`、`seeds=115/165/139`），`bad_weights=0`、`off_canvas=[]`、`unbound=[]`；Rust `3593v/5400t`、**`inv_42f 2 → 0`**、`xpbd_nan=0`、`rest_mae_fg_255=7.63`、`PSD=5,344 KB` 回读通过。
    - `chibi_q`：`44L` (`skin_heuristic`)，额顶刘海高光与双马尾高光不再渗入 `face`/`neck`，**`Head` 枢轴由 `[436,252]` 回归真实颈部 `[446,497]`（`Neck=[446,527]`）**，绿开衫无头部杂块，Python `7490v/9189t`（`maxAR=12.05`、`sliv=0`、`uncov=0`、`seeds=108/147/256`），`bad_weights=0`、`off_canvas=[]`、`unbound=[]`；Rust `3793v/5698t`、`inv_42f=0`、`xpbd_nan=0`、`rest_mae_fg_255=7.67`、`PSD=5,399 KB` 回读通过。
    - `fantasy_asym`：`40L` (`yunet`)，金色肩甲脱离 `face`、白狐尾脱离 `legs`、狼耳尖脱离 `arm_R`（**`ArmBack_R` 由耳尖 `[301,157]` 回归真实肩关节 `[296,373]`**），Python `7438v/10260t`（`maxAR=12.20`、`sliv=0`、`uncov=0`、`seeds=79/201/98`），`bad_weights=0`、`off_canvas=[]`、`unbound=[]`；Rust `2841v/4140t`、`inv_42f=0`、`xpbd_nan=0`、`rest_mae_fg_255=10.85`、`PSD=5,056 KB` 回读通过。
- 证据等级与诚实残余缺口：
  - **A**（自适应网格、自动布点、骨骼枢轴、变形器绑定、权重约束与 Rust 2.5D 拓扑稳定性）：5 角色 209 层实现 `0` 狭长三角（`maxAR <= 12.50`）、`0` 漏覆盖像素、`0` 退化/非流形边、`0` 离画布/交叉骨骼、`0` 漏绑变形器、`0` 异常权重，Rust 5×42 = **210 帧零翻转三角**与 18,000 帧零 XPBD NaN，`262/262` Python + `65/65` Rust 单测全绿，`5/5` RLE PSD 双向回读通过。
  - **B**（全身与头部分层 v5）：5 角色头/发/躯干/四肢/下装主结构纠偏已通过 `v5_seg_body_audit.png`、`v5_seg_head_contact_sheet.png` 与 `v5_mesh_rig_showcase.png` 视觉回读验收，待扩展更多真实外部画师立绘留出评测。
  - **C**（诚实记录的残余缺口）：① `chibi_q` 纯色薄荷绿开衫无袖笼暗线，袖管仍保留在 `clothes_top`，且 `hair_back` 残留少量绿眼/颈影碎块；② `fantasy_asym` 白色狐尾已从 `legs` 剥离但目前归在 `accessories` 而非专用 `tail` 层（同色披风/铠甲纯颜色难以无神经网络区分）；③ `gothic_collar` 淡闭嘴线 `lip_lower` 仍略触下巴阴影、袖口蕾丝碎边归入 `accessories`；④ RLE PSD 及商业导出包尚未在 Windows 真机 Cubism 5.3 / VTube Studio 宿主中实机加载验证。

## 2026-12-27 · 商业导出器升级（60fps `physics3` / 16 项 `Exp3` / 60fps `Animation`）与 v4 分层精度突破（分支 `feat/a-grade-core-breakthrough`）

- 触发需求：用户要求升级两个商业导出器（`physics3.json`、`Exp3` + `Animation`），并实现分层语义精度突破（解决 v3 遗留的浅肤色脸颊误划为眼、蜜桃粉发色并入脸部与 Q 版嘴唇偏移问题）。全程遵守红线：**零**复制或引入参考模型的任何贴图、像素或专有资产；本轮改动**未提交、未推送**。
- 模型与许可登记（遵循 `AGENTS.md`）：
  - 下载并校验本地人脸检测权重 `assets/models/face/face_detection_yunet_2023mar.onnx`（命令 `.venv-verify/bin/python scripts/download_models.py --model face`，退出码 **`0`**）；
  - 来源：OpenCV Zoo（`opencv_zoo/models/face_detection_yunet`），版本 `2023mar`，许可：**Apache-2.0**（允许商用与再分发，遵循 NOTICE 声明），用途限制：仅用于本地 2D 人脸锚点定位，不上传任何画面；
  - 体积与哈希：`232,589 B`（`227 KiB`），SHA256 `8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4`（与 `scripts/windows/hashes.json` 锁定值完全一致）；
  - 仓库隔离：`assets/models/` 保持 `.gitignore` 忽略，`git status -s` 不追踪任何权重；CPU 实测单图检测 + 全链路分层耗时 `15.46–37.62s`（5 角色 `832×1248`）。
- 主要改动（11 个修改文件 + 1 个新增测试文件，均未提交）：
  1. **分层语义精度突破（`core/segment_engine/face_detect.py`、`core/segment_engine/self_split.py`）**：
     - `face_detect.py`：两阶段 YuNet 检测（`0.40 → 0.22` 白底前景复检 + `_plausible_yunet_landmarks` 几何门控）；`detect_face_skin` 新增 `_exclude_warm_crown_hair`，纯 CV 无权重回退模式也能将蜜桃粉/浅金发冠与淡肤色分离。
     - `self_split.py`：`_Geometry` 自适应学习每个角色的发冠原型 `hair_rgb` 与下半脸核心肤色 `skin_rgb`，新增 `matches_crown_hair`、`near_eye_anchor` 与收紧的 `in_central_mouth_zone`；`_assign_part` 修复瓷白肤色满足 `_is_light` 时整张脸被划入 `eyes_*` 的根因（`comp.light and not comp.skin and geo.near_eye_anchor(comp)`），并在色距更近发冠时覆盖误判肤色；`_carve_face_features` 加入 `cool_sclera` 冷白眼白证据、限定多连通域眼部抓取在 `socket_band` 内防止眉毛粘连、对动漫偏短人中将嘴部搜索中心上移 `0.06*gap` 并按 `0.46*(mouth_y - eye_y)` 设鼻尖上界与下巴下界保护，消除颈影误吞与淡微笑线漏检。
  2. **60fps 商业 `physics3.json` 导出器升级（`live2d_builder/physics/config.py`、`live2d_builder/pipeline.py`）**：
     - 扩展 `hair_side_L/R` 侧发识别词；新增 `_tapered_chain`（发根→发梢渐缩 `Radius`/`Delay`）与 `_layer_height_scale`（按实测图层像素高度自适应弹性参数）；
     - 新增 `build_face_micro_physics`（左右眼高光/眼睑微物理、脸颊弹性、胸口微物理）、`build_controller_driven_physics`（`AngleX/Y/Z → ParamAngleX/Y/Z` 控制驱动链路）、`build_commercial_profile`（完整 60fps 无环物理配置）与 `validate_physics_dag`（Kahn 拓扑排序无环检验 + 输出唯一性 + `VertexIndex`/`Meta` 校验）；保留旧 `length/damping/stiffness/mass` 兼容路径（`Live2DBuilder` 保持 `controller_driven=False`）。
  3. **商业 `Exp3` 与 60fps `Animation` 导出器 + `vtube.json` 接线（`live2d_builder/blendshapes/expressions.py`、`live2d_builder/motion/motion3.py`、`live2d_builder/exporter/vtube_json.py`、`live2d_builder/exporter/moc3_pipeline.py`、`core/segment_engine/standard_hierarchy.py`、`scripts/studio_segment_52.py`）**：
     - `expressions.py`：新增 `EXPRESSION_MUTEX_GROUPS` 互斥分组、16 项原子可开关表情 `ATOMIC_EXPRESSION_SWITCHES`、`build_atomic_pack` 与 `export_commercial_pack`（写出 `Exp3/*.exp3.json` + `Exp3/manifest.json`，`FadeInTime=0.25`，绝对眼/腮红/泪光开关使用 `Overwrite` 并显式归零互斥特效，兼容原有 28 项 `STANDARD_EXPRESSIONS`）。
     - `motion3.py`：新增 `AngleX/Y/Z` 控制驱动振幅、10.0s 循环 `tracking_lost`（脱捕）预设、三次 smoothstep 眨眼曲线、60fps `export_commercial_animation_pack`（`Animation/IDLE.motion3.json`、`TrackingLost.motion3.json` 等 10 个片段 + `manifest.json`，无科学计数法且不与物理输出参数冲突）与 `validate_motion3_document`。
     - `vtube_json.py` / `moc3_pipeline.py` / `standard_hierarchy.py` / `studio_segment_52.py`：新增 16 项 VTube Studio 表情热键生成器 `build_vts_expression_hotkeys`、`tracking_lost_animation` 接线、`Motion3Builder(fps=60.0)` 升级，并由 `write_commercial_runtime_pack` 随单张立绘自动产出 `standard.physics3.json`、`Exp3/`、`Animation/` 与 `<stem>.vtube.json`。
  4. **新增回归测试**：`live2d_builder/test_commercial_exporters.py`（4 项）、`core/segment_engine/test_standard_hierarchy.py`（+2 项瓷白肤色与蜜桃粉发色回归）。
- 实测命令、退出码与产物验证（Linux x86_64，`.venv-verify/` Python 3.12.16，CPU）：
  - `python3 scripts/check_native_redlines.py` → 退出码 **`0`**（扫描 `35` 个 Rust 文件，0 违例，4/4 授权门禁通过）。
  - `cargo test --locked --manifest-path native/studio/Cargo.toml` → 退出码 **`0`**（**`63 passed; 0 failed`**）。
  - `.venv-verify/bin/python -B -m pytest -q core/segment_engine/ live2d_builder/ scripts/test_release_policy.py --ignore=core/segment_engine/test_kmeans_memory.py` → 退出码 **`0`**（**`258 passed`** in 14.55s）。
  - `git diff --check` → 退出码 **`0`**。
  - 5 角色全链路实测（`scripts/studio_segment_52.py` → `validate_physics_dag` & `ModelValidator.validate_physics3` → `ModelValidator.validate_expressions` → `validate_motion3_document` → `pygmalion-studio --audit-25d` + `--psd` → `psd_tools` 回读），全部退出码 **`0`**，产物位于 `scratch/v4_precision_breakthrough/` 与 `scratch/audit_25d_v5_precision/v4_metrics.json`，视觉对比接触表已回读 `v4_precision_contact_sheet.png`：
    - `demo_catgirl`：`yunet`，`40L/18G`，`face=16,497 px`，`eyewhite=343/444 px`，`mouth=20 px (x=[0.504,0.514], y=[0.204,0.207])`，`hair_front=17,848 px + side=2,000/1,653 px`，`phys=15g/47v @60fps`，`Exp3=16`，`Anim=10 @60fps`，`inv_42f=0`，`xpbd_nan=0`，`rest_mae_fg_255=6.72`（层合成 MAE `1.41`），`PSD=4,692 KB` 回读通过；v3 `+28°` 颈侧小暗三角已消除。
    - `male_jacket`：`yunet`，`41L/20G`，`face=9,819 px`，`eyewhite=241/419 px`，`lip=80/2 px (x=[0.492,0.499])`，`hair_front=10,088 px`，`phys=15g/46v`，`Exp3=16`，`Anim=10`，`inv_42f=0`，`xpbd_nan=0`，`rest_mae_fg_255=5.89`（层合成 `1.13`），`PSD=4,760 KB` 回读通过。
    - `gothic_collar`：`yunet`，`46L/22G`，**`face 1,103 → 12,543 px`**，**`eyewhite 6,708 脸颊误吞 → 177/151 px`**，`lip=122/369 px`，`hair_front=14,365 px + side_L=534 px`，`phys=15g/46v`，`Exp3=16`，`Anim=10`，`inv_42f=0`，`xpbd_nan=0`，`rest_mae_fg_255=7.76`（层合成 `1.10`），`PSD=5,404 KB` 回读通过。
    - `chibi_q`：`skin_heuristic`，`43L/21G`，**`hair_front 0 → 51,183 px`**，**`eyewhite 发夹误判 → 2,891/2,408 px` 对称绿眼**，**`mouth 6,773 脸颊误吞 → 27 px` 居中微笑 (`x=[0.506,0.522]`)**，`phys=15g/47v`，`Exp3=16`，`Anim=10`，`inv_42f=0`，`xpbd_nan=0`，`rest_mae_fg_255=7.73`（层合成 `1.52`），`PSD=5,369 KB` 回读通过。
    - `fantasy_asym`：`yunet`，`38L/19G`，**`face 3,493 → 16,162 px`**，**`eyewhite 7.3k/3.4k 误吞 → 1,049/727 px`**，`mouth=160 px (x=[0.470,0.508])`，`hair_front_left=4,566 px + hair_front_right=5,762 px`（合计 `10,328 px` 银发刘海），`phys=14g/42v`，`Exp3=16`，`Anim=10`，`inv_42f=0`，`xpbd_nan=0`，`rest_mae_fg_255=11.07`（层合成 `1.11`），`PSD=4,922 KB` 回读通过。
- 证据等级与诚实缺口：
  - **A**（商业导出器与离线闭环）：60fps 无环 `physics3.json`（含 `Controller → Physics → Driven`、渐缩链、五官微物理与 DAG 校验）、16 项互斥 `Exp3/*.exp3.json` + VTS 热键映射、60fps `Animation/*.motion3.json`（含 10s `TrackingLost` 与 smoothstep 眨眼）、258/258 Python 单测、63/63 Rust 单测、210 帧零翻转三角与 5/5 PSD 双向回读。
  - **B**（v4 多角色语义分层大幅突破）：5/5 角色实现双眼对称分离、嘴部居中检出、前发/侧发分离与瓷白肤色/蜜桃粉发色修复，已通过 `v4_precision_contact_sheet.png` 逐格视觉验收；待补充真实外部画师立绘（非生成测试图）的更大规模留出评测。
  - **C**（诚实记录的残余 CPU 启发式细节与待宿主验证项）：① `gothic_collar` 淡闭嘴线极弱，`lip_lower` 仍触及下巴描线；② `chibi_q` 两侧双马尾最亮高光丝色值接近颊肤色，少量高光丝仍留在 `face` 层；③ `fantasy_asym` 右肩金色肩甲局部近似肤色并入 `face`、嘴缘略触下巴线；④ 生成的 `standard.physics3.json`、`Exp3/`、`Animation/`、`.vtube.json` 与 RLE PSD 尚未在 Windows 真机 Cubism 5.3 / VTube Studio 宿主中实机加载验证（本环境为 Linux 无头容器）。

## 2026-12-27 · 商业 Live2D 标准层级结构分层升级（净室 Schema v3，分支 `feat/a-grade-core-breakthrough`）

- 触发需求：对齐用户提供的商业 Live2D/VTube Studio 模型公开 JSON 层级规范（仅学习公开目录树/分组/命名约定，**零**复制或引入任何参考贴图、水印、资产）。
- 主要改动（未提交/未推送）：
  1. **`core/segment_engine/standard_hierarchy.py`（新增）**：
     - 定义 21 个标准参数组 `STANDARD_PARAMETER_GROUPS` 与 46 个真实绑定核心参数 `STANDARD_CORE_PARAMETERS`（无死参数占位）；
     - `classify_hierarchy_node` 将图层映射至 `头/后发`、`头/前发`、`头/侧发`、`头/五官/左眼|右眼|眉毛|嘴|鼻子|脸红|表情特效`、`头/脸/脸底|阴影`、`身体/脖子/颈底|阴影`、`身体/领子`、`身体/上身`、`身体/手臂`、`身体/裙子`、`身体/腿`、`身体/尾巴` 标准目录树；
     - `sanitize_eye_midline`：强制左右眼鼻梁中轴隔离（本轮实测发现上游 `SelfSplitSegmenter` 输出复数键 `eyes_left`/`eyes_right`，已补齐 `eyes_` 前缀、改用双眼**外眼角中点**避免单眼溢出拉偏中轴，并将裁剪像素归还 `face`）；
     - `sanitize_mouth_bounds`：限制嘴唇宽度 `<= 0.42 * face_w`，溢出像素归还 `face`；
     - `extract_standard_sublayers`：从宽幅 `hair_front` 分离 `hair_side_L`/`hair_side_R`，基于原图真实像素提取 `face_shadow`（刘海阴影）与 `neck_shadow`（下颌颈影）叠加层；
     - `write_standard_metadata` 写出 `hierarchy.json` 与 `standard.cdi3.json`（Version 3）。
  2. **`core/segment_engine/composer.py`**：在 `STANDARD_LAYER_ORDER` 注册 `neck_shadow`、`face_shadow`、`hair_side_L/R`、`hair_side_left/right`。
  3. **`scripts/studio_segment_52.py`**：串联上述净化/子层提取（阴影层作为独立 alpha 叠加层紧随 `face`/`neck`，确保底层皮肤完整不破洞），回填 `group_path`/`parent_part`/`display_name_cn`/`part_id` 至 `layers.json` 并输出 `hierarchy.json` / `standard.cdi3.json`。
  4. **`core/segment_engine/test_standard_hierarchy.py`（新增）**：5 项单测（含复数 `eyes_left`/`eyes_right` 中轴隔离回归）。
- 实测结果与退出码（Linux x86_64，`.venv-verify/` Python 3.12.16，CPU）：
  - `.venv-verify/bin/python -B -m pytest -q core/segment_engine/ live2d_builder/ scripts/test_release_policy.py --ignore=core/segment_engine/test_kmeans_memory.py` → 退出码 **`0`**（**`252 passed`** in 14.60s）。
  - 5 角色 `scripts/studio_segment_52.py` → `scratch/v3_std_hierarchy/` 全部退出码 **`0`**：
    - `demo_catgirl`：`39` 层 / `19` 目录组 / `21` 参数组，`hair_side=7,847 px`，`face_shadow=307 px`，`eye_clip=0`。
    - `male_jacket`：`44` 层 / `21` 目录组 / `21` 参数组，`face_shadow=447 px`，`neck_shadow=117 px`，`eye_clip=26 px`。
    - `gothic_collar`：`38` 层 / `21` 目录组 / `21` 参数组，`hair_side_L=664 px`，`face_shadow=145 px`，`neck_shadow=352 px`，`eye_clip=2,388 px`（`eyewhite_right` 左界 `0.444 → 0.500`）。
    - `chibi_q`：`40` 层 / `17` 目录组 / `21` 参数组，`face_shadow=341 px`，`mouth_clip=6,773 px`。
    - `fantasy_asym`：`38` 层 / `19` 目录组 / `21` 参数组，`hair_side_L=1,208 px`，`face_shadow=256 px`，`neck_shadow=1,027 px`，`eye_clip=2,438 px`（`eyewhite_left` 右界 `0.556 → 0.500`，`eyewhite_right` 左界 `0.489 → 0.500`）。
  - Rust `pygmalion-studio --audit-25d` + `--psd` 回读（5 角色 × 42 帧 = 210 帧，退出码 **`0`**）：
    - 全部 **0 翻转三角**（`inv_42f=0`）、**0 XPBD NaN**（3,600 帧）、**5/5 RLE PSD `psd_tools` 双向回读通过**（38–44 层，`4.6–5.1 MB`）；
    - `rest_mae_fg_255`：`demo_catgirl=6.62`、`male_jacket=5.95`、`gothic_collar=7.84`、`chibi_q=7.60`、`fantasy_asym=11.38`。
  - 视觉对比表回读：`v3_std_hierarchy_contact_sheet.png`。
- 证据等级与诚实缺口：
  - **A**（结构与工程闭环）：`hierarchy.json` / `standard.cdi3.json`（21 参数组 / 46 核心参数）规范输出、鼻梁中轴硬隔离、阴影叠加层与侧发独立拆分、252/252 Python 单测、210 帧零翻转三角、5/5 PSD 回读。
  - **C**（CPU 启发式语义精度缺口）：`gothic_collar` / `fantasy_asym` 上游 `SelfSplitSegmenter` 仍将眼部蒙版外扩至部分脸颊皮肤；`chibi_q` Q 版嘴唇蒙版仍落在脸颊两侧（`x=[0.374, 0.624]`）；`demo_catgirl` 在 `+28°` 极限转头时颈侧偶现小块暗三角。达到商业手绘 PSD 级（如 148 部件含眼镜/换装/尾巴开关）需在 GPU 环境接入真实神经网络语义分割/Matting 权重及画师多素材复核。

## 2026-12-23 · 5 模式统一工作台布局落地（对齐效果图与 6 项产品决策，分支 `feat/native-studio-polish`）

- 用户决策落地：
  1. **模式合并（5 模式 `Ctrl+1..5`）**：将原「制作 + 图层」合并为 `1 创作与分层`（`draw_create_layers_stage`），画布顶部浮条同时集成缩放/棋盘/「手绘精修」/「自动分层」/「导入外部模型」，右侧检查器折叠内置「AI 立绘生成」与「导出与交付」；
  2. **可折叠底部时间轴抽屉**：`motion.rs::draw_timeline_drawer` 支持在任意非动画模式（如 `1 创作与分层`、`2 绑定与网格`）下从底栏「时间轴 ▲」或绑定工具栏「时间轴」一键拉起/收起，支持离线「载入示范动作」与波形拖动；
  3. **面捕 ↔ 桌宠联动**：`face_capture.rs` 新增「允许面捕参数实时联动桌宠」开关与当前模型显示，`pet_center.rs` 实时显示「面捕已联动」徽章及快捷跳转；
  4. **统一「设置」与「导出交付」弹窗**：顶栏收敛为极简 44px 单行（左：Logo + `项目` + `撤销/重做`；中：5 模式分段切换；右：`导出` + `启动桌宠` + `中/EN` + `深色/浅色` + `设置`），原 66 项旧版兼容 API、服务诊断、语音驱动与许可隐私红线全部收拢至 `设置` 4 标签弹窗；
  5. **外部模型包导入与完整模型包导出**：新增 `PathAction::ImportModelPack`（导入 `.model3.json`/`.iki`/`.zip` 并同步至绑定/动画/面捕/桌宠）与 `PathAction::ExportModelPack`（一键导出 `RLE PSD + LayerIR + rig_manifest + PNG 图层包` 供导入 Cubism 5.3 等外部软件）；
  6. **实机截图复核并修复**：首轮 `v5_1280_*.png` 发现 `▾`/`↶`/`↷` 在系统字体中缺字形，已改为 `项目`/`撤销`/`重做`。
- 实测与退出码：
  - `python3 scripts/check_native_redlines.py` → 退出码 **`0`**；
  - `cargo test --locked --manifest-path native/studio/Cargo.toml` → 退出码 **`0`**（**`21 passed; 0 failed`**，0 warning）；
  - `cargo build --locked --release --manifest-path native/studio/Cargo.toml` → 退出码 **`0`**（**0 warning**）；
  - `git diff --check` → 退出码 **`0`**；
  - Xvfb `1280×720` 实机截图：`v5_1280_create_layers.png`、`v5_1280_rig_with_timeline.png`、`v5_1280_settings_modal.png`、`v5_1280_export_modal.png`。

## 2026-12-23 · P0 垂直切片与红线隔离（`native/studio`，分支 `feat/native-studio-polish`）

- 范围与决策：用户确认暂缓 `F:\杂物\rea-work`，继续在当前分支基于 Rust 原生壳 `native/studio` 推进并处理红线。本轮未提交/未推送。
- 主要改动：
  1. **新增 6 个 P0 模块**（全部零生产 `.unwrap()`）：`compliance.rs`（许可/红线面板、4 项 fail-closed 授权开关、无画面/无 PII 日志抽屉）、`i18n.rs`（中/英切换）、`workspace_store.rs`（`projects/<id>`/`models/<id>`/`pets/<id>`/`cache`、原子 JSON 写入、ID 穿越/Windows 保留名校验）、`layer_ir.rs`（对齐 `layers52.py` 的 52 槽位 `LayerIR v1` schema/校验器 + 诚实半自动 Cubism `rig_manifest.json` 导出）、`face_capture.rs`（`5 面捕` 分屏、隐私门禁、`OneEuroFilter`）、`pet_center.rs`（`6 桌宠` 多实例配额、10 态预览、本地优先 TTS 门禁）。
  2. **红线与现有面板接线**：`rig.rs` 默认隐藏/隔离 `.moc3` 重编译按钮并标注半自动 PSD 清单；`runtime_tools.rs`/`diagnostics.rs` 将麦克风与 `Edge-TTS`（`LGPL-3.0`/需联网）接入 `ConsentState` 门禁；`main.rs`/`ui_workspace.rs`/`ui_home.rs`/`theme.rs` 接线 6 模式 IA（`Ctrl+1..6`，`诊断` 保持 `Ctrl+7`）、深/浅主题开关、底部日志抽屉、「导出 LayerIR + 绑定清单」按钮与配置持久化。
  3. **静态守卫**：新增 `scripts/check_native_redlines.py`（非 `provemark_guard`，诚实独立命名）。
- 实测结果与退出码（Linux x86_64，`rustc 1.100.0`、`cargo 1.100.0`、Xvfb + Mesa 软件 OpenGL）：
  - `python3 scripts/check_native_redlines.py` → 退出码 **`0`**（扫描 `24` 个 Rust 文件，0 禁止二进制/模式/非回环 URL，4/4 授权门禁在位，6 个新模块 0 处生产 `.unwrap()`）。
  - `cargo test --locked --manifest-path native/studio/Cargo.toml` → 退出码 **`0`**（**`21 passed; 0 failed`**，0 warning，0.02s）。
  - `cargo build --locked --release --manifest-path native/studio/Cargo.toml` → 退出码 **`0`**（**0 warning**）。
  - `git diff --check` → 退出码 **`0`**。
  - Xvfb `1280×720` 与 `1920×1080` 实机验收：
    - 截图：`p0_1280x720_layers.png`、`p0_1280x720_face.png`、`p0_1280x720_pet.png`、`p0_1280x720_pet_with_click.png`、`p0_1280x720_compliance.png`、`p0_1280x720_en.png`、`p0_1920x1080_layers.png`；
    - 实机点击「导出 LayerIR + 绑定清单」写出并回读 `layer_ir.json`（`5,590 B`，`schema=1`，`12 层`，`52槽匹配 12`，`隐藏件待确认 4`，`pixel_checksum_fnv64` 非空）与 `rig_manifest.json`（`3,325 B`，含 `127.0.0.1:22033` API 限制说明）；
    - `p0_1920x1080_layers.png` 复核 `settings.json` 跨重启持久化（日志抽屉自动保持展开）。
- 分级与已知缺口：
  - **A**：红线静态守卫、Rust 单测（21/21）、发布版构建（0 warning）、`LayerIR`/`rig_manifest` 落盘回读、`1280×720` 与 `1920×1080` 单行顶栏与 6 模式骨架实机渲染。
  - **B/C**：顶栏旧中文菜单与 `theme::card_frame` 浅色配色尚未全量跟随 `EN` / `Light`；实时摄像头/视频解码与真实 52 槽位模型（P1/P4）、`.iki` 运行时（P2）、Windows 多宠物透明宿主与本地 Piper/VOICEVOX（P3）尚未接入；`live2d-auto-pipeline` 主仓库仍为 `AGPL-3.0-only`。

## 2026-12-23 · Round 11 原生工作台全嵌入式专业工作室升级与实机交互修复（分支 `feat/native-studio-polish`）

- 触发需求：将 `native/studio` 升级为看起来专业且核心功能均可正常交互的工作台。
- 主要改动（未提交/未推送，延续 `feat/native-studio-polish`）：
  1. **嵌入式三栏工作台**：
     - `rig.rs`：由弹窗升级为 `draw_embedded` 三栏网格绑定工作室；自动请求 `GET /api/generations/models`，实测发现 Go 服务将编译快照 `/output/rig-editor/...` 排在最前且拒绝将其作为 `model_url` 打开，遂过滤编译快照仅保留可编辑原始模型；显示 `state.version` 与 `state.model_url`，修复 `select()` 空切片下溢与 3 处借用冲突，清除 `dead_code` 警告。
     - `motion.rs`：由弹窗升级为 `draw_embedded` 三栏动画曲线工作室；新增内置 4.0s / 4 轨道示范动作与 `built_in_demo_motion_passes_validation` 单测、160 采样波形曲线图（含珊瑚粉播放指针）、全宽时间轴进度条、全宽对齐关键帧列表（`定位`/`插入`/`删除`）、左栏 `N 帧` 轨道数与右栏实时参数快照。
     - `diagnostics.rs`（新增）：`draw_embedded` 三栏调试与语音工作室，自动探测 `/api/health` 并提供 6 项一键实时 JSON 诊断按钮，右侧全宽对齐面捕/对话/设置/可选组件快捷入口。
  2. **跨面板交互与视觉缺陷修复**：
     - `generation.rs`：分离字段标签，画幅预设改为等宽三按钮 + 右上 `W×H` 读数；
     - `legacy_projects.rs`：打开时自动拉取 Go `:8080` 项目列表、结构化角标卡片，并使用 `anchor(CENTER_CENTER)` 居中弹窗避免遮挡顶栏；
     - `paint.rs`：棋盘背景、套索高亮与工具提示栏；
     - `compatibility.rs`：HTTP 方法徽章与等宽响应区；
     - `runtime_tools.rs`：修复「麦克风音量 / 口型开度」进度条文字重叠与「启动 Cubism 预览 / 启动 Whisper 转写」中英文间距，输入框全宽对齐；
     - `inference.rs`：`PSD_IMPORT_BUDGET` 提升至 `512 MiB`；
     - `main.rs` & `ui_workspace.rs`：路由 `Ctrl+Z/Y` 至当前 `Layers`/`Rig` 阶段，新增「复制图层」「删除图层」与 `create_preview()`（`1 创作` 阶段无原图时显示完整合成图而非单个选中图层）。
- 实测结果与退出码（Linux x86_64，`rustc 1.100.0`、`cargo 1.100.0`、Xvfb + Mesa 软件 OpenGL、本机 Go `:8080` 实服务）：
  - `cargo test --locked --manifest-path native/studio/Cargo.toml` → 退出码 **`0`**（**`13 passed; 0 failed`**，0 warning，0.01s）。
  - `cargo build --locked --release --manifest-path native/studio/Cargo.toml` → 退出码 **`0`**（**0 warning**，产物体积 **`17,417,760 B` / `16.61 MiB`**）。
  - `git diff --check` → 退出码 **`0`**。
  - 发布版性能实测：`--import-psd` 12 层 `1024×1536` RLE PSD → 退出码 **`0`**，耗时 **`0.536s`**。
  - Xvfb 多轮交互截图验收（`native_v2_home.png`、`native_v3_projects.png`、`native_v3_create_composite.png`、`native_v3_layers_copied.png`、`native_v4_rig_loaded.png`、`native_v4_motion_playing.png`、`native_v4_debug_info.png`）：
    - 项目库弹窗居中并自动显示 `E2E Test Project`（`creation`）；
    - 图层页选中 `上衣_Top` 点击「复制图层」生成 `上衣_Top_副本`，`12 → 13` 层且 `撤销 (1)` 可用；
    - 创作页正确显示合成图预览与 `W×H` 三联画幅按钮；
    - 建模页修复快照误选后成功读取 `rigged_1797677539`（版本 `01797677881807402449`，**`43 网格 / 27 变形器 / 46 参数`**）并渲染网格线框与顶点句柄；
    - 动画页离线启动示范动作播放至 `1.264s / 4.000s`，波形曲线、全宽进度条、全宽关键帧表与右侧实时参数快照均对齐正常；
    - 调试页自动探测 `/api/health` 并成功切换点击「后端能力信息」返回 `HTTP 200 OK` JSON，进度条与右侧按钮无重叠/错位。
- 分级与未验证边界：
  - **A**：Rust 单测（13/13，0 warning）、发布版构建与 `--import-psd` 实测、Linux Xvfb 全五阶段及弹窗实机交互截图验证。
  - **B/C**：手绘编辑弹窗本轮未在无原生文件对话框环境下重开立绘复拍；绑定画布暂缺背景轮廓与「聚焦选中网格」；Windows `gnullvm` 构建、官方 Cubism Core 实机渲染、Windows 透明桌宠/托盘交互、真权重 ONNX 分层与原生安装器仍待目标机验收。

## 2026-12-23 · 原生工作台 `native/studio` 设计优化与核心修复（分支 `feat/native-studio-polish`）

- 分支关系：此前已将 Round 9（仅脖子转头 ±90°）提交至本地 `dev/20261219`（`52123c3`）；本轮基于 `origin/codex/native-studio-migration`（`de82670`）切出 `feat/native-studio-polish`（未提交/未推送）。
- 主要改动：
  1. **`native/studio/src/psd.rs` & `inference.rs`**：
     - 升级 PSD 导出为无损 **PackBits RLE 压缩（`compression = 1`）**，使用受检 `u64` 算术与 `MAX_PSD_LAYERS` 上限保护（消除超大画布 `u32` 溢出风险）；
     - 修复 `8BIMluni` 奇数字长 UTF-16 中文层名未做 4 字节块内对齐导致的读取偏移缺陷；
     - 修复原 `psd.rs`（`iter().rev()`）与 `inference.rs::import_psd`（`psd-0.3.5` 已 `reverse()` 后未还原）双重反转导致的与 Adobe PSD / Photoshop / `psd-tools` 层序颠倒问题，现双方严格遵循 bottom-to-top 规范；
     - 新增 `packbits_roundtrips_repeats_literals_and_mixed_rows` 与 `rle_psd_roundtrips_unicode_names_opacity_and_visibility` 两项单测。
  2. **`native/studio/src/motion.rs`、`rig.rs`、`compatibility.rs`**：
     - 清除 `motion.rs` 全部 14 处生产 `.unwrap()`、`rig.rs:507` 与 `compatibility.rs:315` 剩余生产 `.unwrap()`；
     - `motion.rs` 新增线性/阶跃段关键帧插入（保持原插值形状）与非端点删除控制，补充 2 项回归单测。
  3. **模块化拆分与视觉/工作流重构**（`theme.rs`、`desktop_probe.rs`、`ui_home.rs`、`ui_workspace.rs`、`main.rs`）：
     - 将 `1,415` 行单文件 `main.rs` 拆分为设计令牌/组件（`theme.rs`，`BG_CANVAS` 精确匹配 `mascot.png` `[19, 18, 40]` 消除背景色差矩形）、非阻塞本地环境探测（`desktop_probe.rs`，TCP 回环检测 `127.0.0.1:{port}` 与 `ORT` 文件检查）、无接缝看板娘首页（`ui_home.rs`，左渐暗遮罩、主次操作分组、带类型标签与缺失提示的最近列表、真实环境状态条）与工作台视图（`ui_workspace.rs`，五阶段步骤条完成态、可关闭错误横幅、行内显隐切换、全显/全隐、透明角标、导出交付卡片、旧版 66 项兼容 API 收拢至「高级」/折叠区、居中空画布引导卡）。
     - `main.rs` 补充 `Ctrl+1..5` / `Ctrl+Z` / `Ctrl+Shift+Z` / `Ctrl+Y` / `Ctrl+S` / `Ctrl+0` 快捷键，撤销/重做时保留合法选中项并在 `busy` 时显式保护 `Arc<Segmentation>`。
  4. **文档**：更新 `docs/NATIVE_STUDIO.md` 与 `docs/NATIVE_MIGRATION.md`。
- 实测结果与退出码（Linux x86_64，`rustc 1.100.0`、`cargo 1.100.0`、`.venv-verify/` Python 3.12.16、`psd-tools`、Xvfb + Mesa 软件 OpenGL）：
  - 基线 `cargo test --locked --manifest-path native/studio/Cargo.toml` → 退出码 `0`（`8 passed; 0 failed`）。
  - 改动后 `cargo test --locked --manifest-path native/studio/Cargo.toml` → 退出码 **`0`**（**`12 passed; 0 failed`**，**`0` warning**，0.01s）。
  - `cargo build --locked --manifest-path native/studio/Cargo.toml` → 退出码 **`0`**（2.51s，0 warning）。
  - 真实 12 层 `1024×1536` PSD 往返验证（含奇数字长中文层名、`visible=false`、`opacity=180`）：`--psd` 输出 **`2,347,270 B`**（原始未压缩估算 `81,788,928 B`，**体积缩小 34.8 倍 / 占比 2.87%**）；Python `psd-tools` 与原生 `--import-psd` 双向校验图层顺序、中文名、显隐、透明度全部一致，逐像素 **`max_err = 0`**，退出码 **`0`**。
  - Xvfb 实机截图验收：对比基线 `native_before_home.png`，核验改造后 `native_after_home.png`（无接缝立绘、实测 `ORT 未配置` 与 `兼容服务 :8080 在线`）、`native_after_create_empty.png`（居中引导卡）、`native_after_layers_loaded.png`（`512×768 · 12 层` 实载行内显隐、`71%` 透明角标、属性面板与 RLE PSD 导出按钮）。
- 分级与未验证边界：
  - **A**：Rust 单测（12/12，0 warning）、RLE PSD 与 `psd-tools` 双向无损与层序验证、Linux Xvfb 首页/创作空态/12 层工作台 UI 渲染验收。
  - **B/C**：原生直读 `character.psd`（42 层 `1024×1536`）超 `128 MiB` 内存预算被拒绝属预期保护（需走兼容服务）；Windows `gnullvm` 构建、官方 Cubism Core 实机渲染、Windows 透明桌宠/托盘交互、真权重 ONNX 分层质量及原生安装器打包尚未在目标机验证。

## 2026-12-20 · 修复 main CI：`.moc3` 重编译在最小 Python 环境缺 cv2

- 失败证据：GitHub Actions run `50511120595`（以及 `50511106930`）的 `Go API Build & Test / Go test` 失败，`api/services/rig_editor_test.go:122` 报 `ModuleNotFoundError: No module named 'cv2'`；失败用例为 `TestRigEditorRecompileEndToEnd`。
- 根因：`python -m live2d_builder.exporter.bindings_recompile` 会先执行包 `live2d_builder/__init__.py` 的急切导入，链路为 `pipeline → mesh.generator → cv2`；CI 的 Go 作业只安装 `Pillow numpy`，因此与 `.moc3` 重编译无关的 OpenCV 成了硬依赖。
- 修复：`live2d_builder/__init__.py` 改为 PEP 562 惰性导出（`__getattr__` + 模块映射），`from live2d_builder import X` 的公开接口保持不变，导入 `bindings_recompile` 不再加载 OpenCV。
- 验证（Linux，Python 3.14.8，Go 1.25.1）：
  - 在 `sys.meta_path` 显式拦截 `cv2` 后 `import live2d_builder.exporter.bindings_recompile` 成功，且 `cv2` 不在 `sys.modules`。
  - `cd api && LIVE2D_TEST_PYTHON=python3 go test ./services -run TestRigEditorRecompileEndToEnd -v` → PASS，退出 0。
  - `python3 -m pytest -q live2d_builder core/segment_engine/test_amodal_evidence.py core/segment_engine/test_amodal_pixels.py` → 69 passed，退出 0。
- 关联：CircleCI `.circleci/config.yml` 的 `go-checks` 同样只给探针 venv 安装 `Pillow numpy`，本修复同时覆盖该流水线；未在本机连接 CircleCI（无 CLI/令牌）。

## 2026-12-20 · 全远端分支同步合并至 main

- 触发需求：把远端各分支内容同步合并到 `main`。
- 已推送 `origin/main`。合并范围（合并前均非 `main` 祖先，合并后 `git rev-list --count origin/main..origin/<branch>` 全部为 0）：`dev/20261219`（快进 3 提交）、`trae/agent-xL2pzO`、`trae/agent-gSzzrG`、`trae/agent-8b7501c4c028872a`、`trae/agent-TPnisX`、`dependabot/.../setup-node-7.2.0`、`dependabot/.../setup-python-7.1.0`；`feat/generation-task-recovery`、`trae/agent-b579c0bcecef553a` 合并前已是 `main` 祖先。
- 冲突处理（`dev/20261219` 为基线，逐分支 `--no-ff` 合并）：
  - `core/psd/creator.py`：保留 xL2pzO 的 `_background_color` 保护 + `SAVING_MERGED_TRANSPARENCY` 标记与 dev 的兼容注释。
  - `web/components/workbench/MenuBar.tsx`：保留 dev 的 `overflow-visible`。
  - `core/segment_engine/amodal.py`：合并 dev 的 `_prefer_interior_known`/`_boundary_rgb_mae`/`last_completion_info`/`laplace_harmonic` 与 8b75 的 `content_evidence`/`last_evidence`，按 8b75 产品决定移除 pix2gestalt 学习后端；保留 gSzzrG 的可见像素 alpha 保真。
  - `core/segment_engine/composer.py` / `layer_manifest.py`：同时保留 `completion_info` 与内容证据字段（`completion_content_score` 等）、`FACE_FEATURE_PARTS` 并集与 `face/face_base` 补全登记。
  - `core/segment_engine/semantic.py`：保留已移除 SAM/SAM2 后端的显式报错与 `auto` 优先探测 `models/custom`，无自定义模型时回落 `isnet`；删除 `sam2_gd`/旧 SAM 探针。
  - `core/segment_engine/test_amodal_pixels.py`：方法名期望同步为 `laplace_harmonic`；`test_api_segment_gate.py` 保留 dev 质量门禁与 8b75 退役后端两组用例。
  - `trae/agent-TPnisX`：README/LIMITATIONS 以当前 `main` 为准（其内容已被后续文档吸收），不引入旧文案回退。
  - 审计文档：`EXECUTION_LOG.md`、`PROJECT_ISSUES.md`、`PROJECT_CURRENT_STATE.md` 保留双方条目。
- 验证（Linux，Python 3.14.8，Go 1.25.1，Node 24.1.0；仓库无 `.venv`/`web/node_modules`）：
  - `cd api && go test ./...` → 退出 0（`live2d-api`、`config`、`handlers`、`services` 全部 ok）。
  - `python3 -m pytest -q core tests live2d_builder scripts/test_build_desktop_bundle_prune.py scripts/test_check_desktop_web.py --ignore=core/segment_engine/test_api_segment_gate.py --ignore=core/psd/test_edited_psd.py` → 退出 1，177 passed + 4 subtests，2 failed：`core/segment_engine/test_kmeans_memory.py` 两项因本机缺 `sklearn`（`SKLearnKMeans` 未定义），与本次合并无关。
  - 排除的 2 个测试文件因本机缺 `fastapi` / `psd_tools` 无法收集；`web` 的 `tsc`/`next build` 未运行（缺 `node_modules`）；Cubism/VTube Studio 宿主未复验。
  - 证据等级：Git 合并与已执行测试为 A（限本机）；被排除/缺依赖的验证项为 B/C（待对应环境补跑）。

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

## 2026-12-15 · YuNet 真实关键点接入对比 + 4K 部件语义退化归因与修复

| 项目 | 结果 |
|---|---|
| 环境 | 同上一条（Linux、Python 3.13.5、`/tmp/venv-l2d`、CPU-only，无 Windows/Cubism 宿主）。新增 YuNet 权重：`scripts/download_models.py --model face` 下载到 `assets/models/face/`（`*.onnx` + `assets/models/` 已在 `.gitignore`，不入库） |
| YuNet 许可与来源 | OpenCV Zoo `face_detection_yunet_2023mar.onnx`（仓库既有登记 `docs/project_understanding.md` 记为 Apache-2.0，桌面打包 `scripts/build_desktop_bundle.py` 本来就下载并校验它）。下载后 sha256 = `8f2383e4dd3c…52fa4`，与 `scripts/windows/hashes.json` 的 `yunet-onnx` **固定值一致**；未改动许可清单 |
| 改动：下载入口 | `scripts/download_models.py` 新增 `--model face`：从 OpenCV Zoo 取权重、按 `hashes.json` 校验、哈希不符直接删文件；`face_detect.default_search_dirs` 增加 `assets/models`、`assets/models/face`，否则用仓库脚本下完权重仍然走肤色兜底 |
| YuNet vs 肤色启发式（600×900 demo，部件完整性以 isnet 掩码为同一口径） | YuNet 脸框 (263,95,341,201)、眼带 y=136.8、间距 35.6；肤色启发式 (257,109,342,194)、y=142.2、间距 36.5。眼：YuNet 180/227px、覆盖 isnet 0.373/0.370、精度 0.689/0.599、质心误差 5.3/5.9px；肤色 204/203px、覆盖 0.425/0.391、精度 0.691/0.709、误差 4.2/5.0px。嘴：两者完全相同（18px、覆盖 1.0、精度 0.889、误差 0.1px）。归属率两者都 0.9933、15 部件（肤色）/14 部件（YuNet） |
| 结论（YuNet） | 在这张动漫立绘上 YuNet 的真实 5 点关键点**没有**带来更好的五官补切：眼覆盖低 5~6 个百分点、质心误差高 1px 左右，原因是 YuNet 是真人脸模型，会把眼间距估小（35.6 vs 画面实际约 57）。YuNet 的价值在**定位鲁棒性**（肤色检测失败时仍能给出框）与 4K 下的稳定性，而不是这张图上的像素级精度。默认顺序（YuNet 优先、肤色兜底）保持不变 |
| 改动：眉部合理性约束 | 眉带抓到的连通块若大于同侧眼掩码的 1.2 倍，判为刘海/发丝并丢弃（YuNet 锚点下抓到 433px 刘海，isnet 眉毛只有 36px）。结果：YuNet 下不再输出眉毛层（14 部件），肤色下保留 239px 眉片（与 isnet 眉质心差 4.4px、像素重叠 0） |
| 4K 归因（关键更正） | 上一轮记录的「4K 退化：neck 352392px / legs 436px」**不是 4K 本身导致的**：那次输入是把 600×900 直接拉伸到 3840×2160（横向 6.4×、纵向 2.4×，画幅比例从 2:3 变 16:9），角色被人为压扁拉宽，肤色块把头发与脸连成一片，脸框涨到角色高度的 31%，按脸高推的颈/腰线全部错位。等比放置的 4K 画布（角色 1440×2160 居中）实测正常：16 部件、归属率 0.9913、legs 142925 / face 26613 / neck 不存在异常放大 |
| 改动：尺度归一化定位 | `_detect_anchors_scaled`：最长边 > `GEOMETRY_MAX_SIDE`(1536) 时，把图与前景缩到该尺度做 YuNet/肤色定位，再把框与 5 点按比例还原（report 的 `face_source` 标 `*_scaled`）。4K 等比画布与 600×900 行为一致，检测成本也从全画幅降到 1/6.25 |
| 改动：YuNet 假框校验 | `face_detect._plausible_against_fg`：脸高 < 角色高度 6%，或框内前景覆盖 < 0.5，就认为把背景纹理/发饰当成了脸，退回肤色启发式（4K 拉伸画布上 YuNet 会给出 155×189 的假框） |
| 改动：几何健康度上报 | report 新增 `geometry = {body_height, face_height_ratio, degraded}`；`face_height_ratio > 0.28` 时 `degraded=True`，提示上层改用 ISNet 前景或传 alpha，而不是静默输出错层 |
| 4K 实测（分段计时，进程峰值 RSS） | 3840×2160 等比画布：YuNet 锚点 16 部件 / 归属率 0.9913 / legs 142925 / face 26613 / 2.83s / 890MB；肤色锚点 16 部件 / 0.9913 / 2.64s / 1074MB。3840×2160 拉伸（压力用例）：YuNet 17 部件 / legs 407819 / neck 8063 / face 12752 / 2.65s / 1147MB；肤色 16 部件 / neck 352416 / legs 436 / `degraded=True` / 2.66s / 1180MB |
| 测试 | `test_self_split.py` 9→12 项（几何退化标记、正常角色不误标、锚点尺度还原与关键点坐标）；`pytest core/segment_engine core/custom_model live2d_builder core/psd scripts/test_*` 全绿；`go test -count=1 ./...` 全 ok；`web && npx tsc --noEmit` 退出 0 |
| 未验证 / 残留 | ① 眉毛提取在本样例上仍不可靠（isnet 的眉只有 36px，两套锚点给出的眉片质心差 4~24px）；② 只有一张动漫立绘可对照，"YuNet 不优于肤色启发式"只在 600×900 的这张图上成立，真人照片/其他画风未测；③ 4K 只测了等比与拉伸两种合成画布，无真实 4K 立绘；④ Windows/Cubism 宿主仍未跑 |

## 2026-12-15 · 自有方案收尾（五官补切 / 前景归属率 / 评分梯度维度 / 4K 压测）

| 项目 | 结果 |
|---|---|
| 环境 | Linux 容器，Python 3.13.5，`/tmp/venv-l2d`；numpy 2.5.3、opencv-python-headless 4.13.0、scikit-learn、pytest、onnxruntime 1.26.0、psd-tools 1.28.0；Go 1.26.0、Node 22；CPU-only，无 Windows/Cubism 宿主。前景权重用本机 `/tmp/l2d_models/rembg/isnet-anime.onnx`（不在仓库内）；本机 **没有** YuNet 权重，人脸定位实际走 `skin_heuristic`，报告里如实标注 |
| 基线（改动前，600×900 `docs/assets/demo_input.png`） | 无权重 self_split：12 部件 / 20 层 / 3.57s / 565MB / 归属率 73.53% / 无眼无嘴；self_split+ISNet 前景：13 部件 / 31 层 / 5.56s / 1350MB / 98.63% / 有眼无嘴；isnet 默认：16 部件 / 36 层 / 2.17s / 1299MB |
| 改动 1：五官补切 | `self_split._carve_face_features`：以脸核心肤色为参照，在锚点推出的椭圆/矩形区域里挑「色差 > 38 或明度低于肤色 22」的像素，按左右/器官归位后从 `face`/`nose` 扣掉（两宿主均可让位，因为脸内小连通域常被并进 nose）。优先级「嘴 > 眉 > 眼」去重，避免眼角重叠；证据不足（低于 24/10/6 px）宁可不切，不把皮肤切进眼睛 |
| 改动 1 实测 | 无权重：12→15 部件（新增 `eyes_left`/`eyes_right`/`eyebrows`/`mouth`）、归属率 73.53%→**99.33%**、导出层 20→33、3.57s→3.71s、565MB→470MB；带 ISNet 前景：13→15 部件（新增 `eyebrows`/`mouth`）、归属率 98.63%→**99.69%**、33 层、5.04s、1346MB。逐部件像素：眼 204/229、眉 239、嘴 18（无权重）/ 眼 309/356、眉 424、嘴 18（含前景）；对照 isnet 的 眼 381/321、眉 43、嘴 16。重叠 0px |
| 改动 2：无学习式前景归属率 | `_drop_background_islands`：按连通域只保留角色本体与同量级碎片（≥最大连通域 25%，或 ≥3% 且离主体 ≤ 对角线 2%），其余（标注文字、浮标、背景格子）丢弃；过滤后不足候选一半时放弃过滤，避免线稿图被清空。`foreground_note` 记录背景色、候选/保留像素、丢弃孤岛数 |
| 改动 2 实测 | demo 图：候选前景 122288px → 94310px（丢弃 448 个孤岛，保留 0 个碎片），归属率 73.53%→**99.33%**；与 ISNet 前景对照 precision 0.738→**0.951**、IoU 0.594→0.720、recall 0.748（ISNet 的软边/发丝本来就比硬阈值宽）。背景格子/文字不再被任何部件认领 |
| 改动 3：内容评分梯度/阴影维度 | `amodal.content_evidence` 新增 `gradient_score`：以洞外近邻环（洞跨度 1/4，≥4px）的灰度高频中位数为参照，环高频 6→14 线性门控、补画高频/环高频 < 1.0 按比例扣分；并作为**必要条件**给总分封顶（六轴加权平均会把 0.06 的细节分投成 0.78）。`detail_hf_ring/detail_hf_fill/detail_gate`、`shadow_trend_ring/shadow_trend_fill` 写入证据；低于 0.5 打 `detail_flattened` 标签 |
| 改动 3 标定（`tools/calibrate_content_score.py`，156 样本，阈值 0.65） | 误报 0/92（保持 0，未提高）；漏报 12→**8**（20.3%→**13.6%**）。同集 0.55：23→19，0.60：18→16。可用样本 `gradient_score` 最低 0.81、中位 1.00；错误样本最低 0.03；`detail_flattened` 共 13 条，全部是错误样本 |
| 改动 3 指标边界（数据） | ① 层 10 洞 18：洞外亮度线性趋势 7.26，洞内**真值**趋势 0.05、错误补画 0.73~1.43 —— 任何「延续洞外趋势」的判据都会把真值判错、把错误判对，因此 `shadow_trend_*` 只记录不评分；② 层 3 最近邻填充 `hf_ratio` 0.85（它把笔画碎片一起复制了），与可用样本最低 0.03 区间重叠，属局部指标的真实边界。这两类共 8 条漏报无法在不提高误报的前提下消除 |
| 改动 4：4K 压测（3840×2160，demo 放大） | KMeans k=12：12 层 / 11.54s / 851MB；isnet：25 层 / 43.56s / 2982MB；self_split：25 层 / 46.29s / 2170MB / `degradation=model_unavailable`；4 层网格（face/arms/legs/hair_front）：2854/2075/7/6088 三角形、0.94s、908MB |
| 改动 4 发现并修复 | 旧实现在 4K 上被 **OOM kill（exit 137）**：`_Comp` 每个连通域持有一张整幅布尔掩码（8.3MB × 449 ≈ 3.7GB）。改为「标签图 + bbox 切片 + bincount 统计」，碎点合并走标签 LUT（`remap`），`_collect_parts` 按 bbox 从标签图取块。600×900 上结果逐项一致（部件像素、归属率、重叠率全同），拆分 1.05s→**0.19s**、峰值 514MB→470MB；4K 从 OOM 变为 46.29s/2170MB 通过 |
| 附带修正 | `self_split` 的 `face_source` 原来无条件写 `"yunet"`，即使 YuNet 未命中、退到肤色启发式也这么报；现在按 `anchors.source` 如实输出（本机 demo 显示 `skin_heuristic`） |
| 测试 | `core/segment_engine/test_self_split.py` 5→9 项（背景文字孤岛不入前景、无描线时补切五官、无证据不凭空生成五官、1500×2200 大画布）；`test_amodal_evidence.py` 8→10 项（线稿环境被抹平由梯度维度拦下、平涂区不误伤）。主回归 `pytest core/segment_engine core/custom_model live2d_builder core/psd scripts/test_build_desktop_bundle_prune.py scripts/test_check_desktop_web.py -q` → 99 passed + 4 subtests，退出码 0；`api && go test -count=1 ./...` 全 ok；`web && npx tsc --noEmit` 退出码 0 |
| 未验证 / 残留 | ① Windows/Cubism 宿主未跑；② 本机无 YuNet 权重，补切用的锚点是肤色启发式估计（约 10px 误差），包内带 YuNet 时的精度未测；③ 4K 输入是 demo 图放大，真实 4K 立绘未测，且 4K 下部件语义明显退化（neck 352392px vs legs 436px），几何先验按图幅比例推导在大画布上不稳；④ 内容评分仍有 8 条漏报属指标边界（如上） |

## 2026-12-15 · 分层与网格绑定模块增量（分层后端 / 网格三角化 / 蒙皮权重）

| 项目 | 结果 |
|---|---|
| 环境 | Linux 容器，Python 3.13.5，临时 venv；numpy 2.5.3、opencv-python-headless 4.13.0、scikit-learn、pytest；未使用 GPU、未下载模型权重。psd-tools 镜像最高 1.18.0，低于仓库要求的 >=1.26.0，故本次不把 PSD 用例计入结论 |
| 基线 | `python -m pytest core/segment_engine core/custom_model -q` → 31 passed，退出码 0 |
| 网格多连通域 | 复现：两块 60×60 掩码，修复前轮廓被当成一条折线，空隙里插出 4 个假顶点，Delaunay 产生 12 条跨空隙三角形；透明区被覆盖 10912px，最大长宽比 48.4。修复后同输入：透明区覆盖 0px、最大长宽比 0.92、三角形 91→50、可见像素未覆盖仍为 0。真实样例 `docs/assets/layer_000.png`：透明区误覆盖 171425→64695px、最大长宽比 21529→16.61、耗时 2.05s→1.19s；`layer_008.png` 214409→3809px、1190→6.96、0.72s→0.31s。三例 uncovered 均为 0 |
| 网格光栅化 | 共享画布逐三角形 fillPoly 与旧「子画布+OR」逐像素一致（回归用例对拍 40 顶点/60 三角形）。注意多轮廓一次 fillPoly 为 even-odd，会抵消重叠，已写入实现注释。`layer_000.png` 9780 三角形覆盖检测 0.133s→0.055s |
| 真实产物端到端 | `docs/assets/demo_input.png` 经 KMeansLayerer k=12 生成 12 张真实分层 PNG（600×900），再逐层跑 `generate_combined_mesh`。旧实现：透明区误覆盖 2867833px、244604 三角形、最大长宽比 15604.77、30.61s；新实现：307489px、106838 三角形、374.2、8.88s；两组可见像素未覆盖均为 0。12 层 KMeans 结果经 `build_manifest` 成功写出，rig_ready/quality_ready 均为 false（颜色聚类按既有规则不可绑定，符合预期） |
| 蒙皮权重 | 非有限顶点（NaN/Inf）修复前得到全 0 权重行（和=0）；修复后退回 assigned=1，所有行和为 1。向量化结果与旧逐顶点实现最大差 2.2e-16；5000 顶点 0.0084s→0.0017s |
| K-means 大图内存 | 3.9MP（1500×2600）合成 RGBA，k=12：`tracemalloc` 峰值 171.7MB→93.0MB（-46%），层数同为 12，耗时 7.85s→7.68s。标签与旧「全量 float64 一次 predict」逐位一致（300k 像素回归） |
| 分层降级路径 | 后端推理 `MemoryError` 现在按 0.5/0.25 降采样重试并把掩码放大回原尺寸；重试成功记录 `oom_retry` 与比例，全部失败抛 `MemoryError` 而不再静默退 HSV。缺权重/推理异常/无掩码/分类失败分别记录 `model_unavailable`/`backend_error`/`no_masks`/`classify_error`，`layer()` 返回值新增 `degradation` 字段 |
| 遮挡补全证据 | `AmodalCompleter` 新增 `last_evidence`：洞面积、边界连续性、调色板一致性、内容评分；`COMPLETION_CONFIDENCE` 方法先验语义保持不变。Composer 写 `completion_content_score`/`completion_boundary_score`/`completion_hole_pixels`，清单新增对应字段并对 <0.35 的内容评分写警告（未改 quality_ready 口径）。合成器实测 hair_back 被 face 遮挡时 `completed=True` 且内容评分为有限值 |
| 新增测试 | `live2d_builder/mesh/test_mesh_quality.py`（5）、`live2d_builder/bones/test_bone_weights.py`（4）、`core/segment_engine/test_kmeans_memory.py`（4）、`core/segment_engine/test_semantic_degradation.py`（7）、`core/segment_engine/test_amodal_evidence.py`（5） |
| 命令与退出码 | `python -m pytest core/segment_engine core/custom_model live2d_builder scripts/test_build_desktop_bundle_prune.py scripts/test_check_desktop_web.py -q` → 73 passed、4 subtests passed，退出码 0。`python3 -m py_compile` 六个改动文件退出码 0 |
| 未纳入结论 | 完整 `core` 套件中 `core/psd/test_edited_psd.py` 因本机 psd-tools 1.18.0 与仓库要求 >=1.26.0 不匹配而失败（merged alpha 私有 API 行为差异），与本次改动无关。未跑 Go、TS、桌面宿主、真实 ONNX/SAM2 推理与 Cubism 宿主验收 |
| 未完成 | 学习式遮挡重建（pix2gestalt 权重与推理）、复杂遮挡样本级评估、真实角色图的网格/绑定端到端验收、`_build_delaunay` 少量极端细长三角形的质量上限 |

## 2026-12-15 · 上一轮六项未完成项推进（网格碎片化 / 真实权重 / 遮挡重建 / 评分标定 / Go·TS·桌面 / psd-tools）

| 项目 | 结果 |
|---|---|
| 环境 | Linux 容器，Python 3.13.5，临时 venv `/tmp/venv-l2d`；numpy 2.5.3、opencv-python-headless 4.13.0、scipy 1.18.0、scikit-learn、pytest、onnxruntime 1.26.0、torch 2.15.0+cpu、torchvision 0.29.2+cpu、transformers 5.24.1、psd-tools 1.28.0；Go 1.26.0、Node 22.23.4。无 GPU、无 Rust 工具链、无 Windows 宿主 |
| 基线 | 改动前（`git archive HEAD` 到 `/tmp/before_repo`）同一输入同一脚本：12 层 KMeans，106838 三角形、304741 顶点、最大长宽比 374.2、未覆盖 0px、透明区误覆盖 307489px、分层 2.63s、网格 11.29s |
| 网格碎片化根因 | KMeans 逐像素颜色聚类在抗锯齿/描线边缘切出大量 1~3px 孤立块：600×900 样例里一层 5944px 就有 2963 个连通块（1914 个只有 1 像素）。每个碎点像素都要一个三顶点微片，106838 个三角形里约 9.8 万个来自这里；最大长宽比 374~2829 来自 1px 细线的针状三角形（实测 154px 长、0.01px 高） |
| 网格碎片化修复 | `core/segment_engine/kmeans.py` 新增 `_reassign_specks`：把每个簇内部面积 < max(8px, 0.004% 画面) 的连通块归还给最近的其它簇像素（欧氏距离变换取最近锚点）。只改图层归属、不改像素颜色，导出时颜色直接取自源图，所以**合成图逐位不变**（max diff 0、0 个像素变化），层数不变（12），连通块总数 8 千余→790。`live2d_builder/mesh/generator.py`：缺口补片改为按连通块（凸包扇形 / 大块局部 Delaunay / 1~2px 才逐像素微片），新增针状三角形剔除（高度 < 0.5px）与红绿细分（长宽比 > 30 且最长边 > 8px，共享边同时劈开、覆盖并集不变），最后压掉未引用顶点 |
| 网格碎片化实测 | 同一 `docs/assets/demo_input.png` → KMeans k=12 → 逐层 `generate_combined_mesh`：三角形 106838→37163（-65.2%）、顶点 304741→50719（-83.4%）、最大长宽比 374.2→29.93、长宽比 > 30 的三角形 21→0、未覆盖像素 0→0、透明区误覆盖 307489→304850px（-0.9%）。耗时：冷启动首次运行波动大（分层 2.6~6.5s、网格 8.6~12.2s），同进程预热对照同输入 `layer()` 含碎点归还 2.49~2.74s、不含 2.47~2.55s，即碎点归还本身约 0.05~0.2s；网格总耗时与改动前同量级（11.3 vs 8.6~12.2s），未做逐段剖析，不作为性能结论。长宽比 p99 2.39→6.02：尾部来自碎点簇的凸包扇形，仍远低于 30 阈值 |
| 网格新增测试 | `live2d_builder/mesh/test_mesh_quality.py` 新增 3 项：1px 200px 细线（覆盖 100% 且最大长宽比 ≤ 30）、孤立 16×16 块用扇形补（≤16 个三角形，逐像素补片会是 256 个）、原有分离岛用例保持通过；`core/segment_engine/test_kmeans_despeckle.py` 新增 2 项：碎点只改归属不丢层、分层合成图与源图逐位一致 |
| 真实权重（ISNet） | 获取命令：`pip install onnxruntime && curl -L --fail -o <models>/rembg/isnet-anime.onnx https://github.com/danielgatis/rembg/releases/download/v0.0.0/isnet-anime.onnx`，`<models>` 用 `LIVE2D_MODELS_DIR` 指向其上一级（该目录需含 `rembg/isnet-anime.onnx`）。权重 176069933 字节，sha256 `f15622d853e8260172812b657053460e20806f04b9e05147d49af7bed31a6e99`，存放在 `/tmp/l2d_models/rembg/`（未入库，`*.onnx` 已在 .gitignore）。`onnxruntime 1.26.0` 可用，`isnet_onnx.find_model()` 命中，`OnnxForegroundModel.predict` 在 600×900 上 1.16~1.21s、峰值 RSS 1114MB、输入 1024×1024、provider CPUExecutionProvider |
| ISNet 质量 | 把 12 层合成到白底（真值只有"人物 vs 背景"可言，源图本身全不透明）后推理：前景 119812px（22% 画面）、四角 80×80 掩码占比全为 0、bbox y 34..882 / x 159..450；叠图人工回读确认覆盖头发、脸、制服、裙、腿、鞋，未误包含文字与背景 |
| 真实权重（端到端） | `SemanticSegmenter(device="cpu", model_type="isnet").layer(demo_input.png)` → method=`semantic_fg_gated_color`、36 层、6.6s、峰值 RSS 1134MB、`degradation=None`；hair_back/neck/clothes_top 走遮挡补全（`amodal_completed=True`） |
| 降级路径实测 | 模型目录为空 → method=`semantic_hsv_fallback`、35 层、4.1s、278MB、`degradation={"kind":"model_unavailable",...,"detail":"未找到本地 ONNX 前景权重，anime_segmentation 包也不可用"}`；权重截断（1MB）→ ONNX `INVALID_PROTOBUF`，同样降级。**本轮修复**：权重存在但加载失败时 `degradation.detail` 以前误报"未找到权重"，现在写"本地权重 … 加载失败（原因，截断 160 字）"，回归 `test_corrupt_weight_reports_load_failure_not_missing` |
| 真实权重（SAM2 + GroundingDINO） | 依赖安装：`pip install --index-url https://download.pytorch.org/whl/cpu "torch>=2.4" "torchvision>=0.19"` + `pip install "transformers>=4.30"`（volces 镜像的 `torch` 会拉整套 CUDA 依赖并在 `nvidia-cusolver` 200MB 处超时，CPU wheel 源可用）；权重经 `HF_ENDPOINT=https://hf-mirror.com` 下载 `IDEA-Research/grounding-dino-tiny` 与 `facebook/sam2-hiera-small`（HF 缓存 835MB）。`Sam2GroundingDinoSegmenter(device="cpu").load()` 104.9s、RSS 1028MB；`layer(demo_input.png)` → method=`sam2_groundingdino`、42 个部件、194.3s、峰值 RSS 2589MB，来源分布：detector（face/hair_front/clothes_bottom/nose/accessories）、derived_geometry（眼白/虹膜/眉/四肢/袜/靴）、amodal_completion（hair_back 87433px、neck、clothes_top）、synthesized（眼睑/泪/腮红/口内）、roi_redetect（mouth）。未检测到的 mouth 如实打 warning（"1 part(s) had no detection and were NOT emitted"）后由 ROI 补检，未伪造检测结果 |

| 遮挡重建 | `AmodalCompleter` 现在有确定性的学习式接入点：`set_learned_backend(adapter)` 注入，或 `LIVE2D_AMODAL_ADAPTER=pkg.module:factory`（工厂 `factory(device, checkpoint)`）+ `LIVE2D_PIX2GESTALT_CKPT` 权重路径；`LIVE2D_AMODAL_LEARNED=off` 或构造参数 `learned_backend="off"` 关闭。任何不可用/推理失败/返回 None 都返回 `None` 落回扩散或 Telea，并把原因写进 `last_evidence["learned_backend"] = {configured, used, reason}`（`disabled_by_config`、`adapter_not_configured`、`checkpoint_missing:<path>`、`adapter_import_failed`、`inference_failed` 等）。回归 4 项（注入生效、推理抛错降级带原因、开关关闭、权重缺失） |
| 遮挡重建权重阻塞 | pix2gestalt 官方权重 `cvlab/pix2gestalt-weights`（HF，文件 `epoch=000005.ckpt`）许可证为 **CC-BY-NC-4.0（禁止商用）**，且不在本仓库许可清单内；按边界要求不下载、不入库、不改许可清单。可复现获取命令（仅在许可允许时执行）：`HF_ENDPOINT=https://hf-mirror.com huggingface-cli download cvlab/pix2gestalt-weights epoch=000005.ckpt --local-dir <dir>`，随后 `LIVE2D_AMODAL_ADAPTER=<适配器>:<工厂> LIVE2D_PIX2GESTALT_CKPT=<dir>/epoch=000005.ckpt`。适配器需由使用方在许可范围内实现并注入 |
| 内容评分标定 | 298 个样本：12 张真实图层（最大连通块内挖 28/64px 方洞）× 6 种补画 + 三类合成图（平涂/双色/渐变）× 2 种洞大小 × 6 种补画；真值已知。判定：洞内 MAE ≤ 24 记"可用"、> 48 记"错"。**先修指标**：原边界分是"洞内圈均值 vs 洞外圈均值"，渐变/两色交界处连真值补画都只有 0.798；改为每个洞边像素与其 3×3 紧邻可见像素比色差并取中位数后，真值补画 0.860、Telea 0.853、未补 0.155、随机噪声 0.165。阈值取 0.45（Youden 最优点，0.45/0.50 并列）：未补 54/54 与噪声 56/56 全部判低分；可用样本 118 个误报 5 个（4.2%）；明显错误 150 个漏报 38 个（25.3%），其中 25 个是最邻近填充——局部连续但语义错，纯局部指标识别不了（已写进警告文案的已知边界）。剔除最近邻后：错误 125 个漏报 13（10.4%）、可用 96 个误报 5（5.2%）。旧阈值 0.35 同样本漏报 73/150，明显更差。常数落在 `layer_manifest.CONTENT_SCORE_WARN_THRESHOLD`，回归 `test_content_score_threshold_is_calibrated` |
| Go | `cd api && go test ./...` → `ok live2d-api 0.138s`、`config 0.095s`、`handlers 2.322s`、`services 8.923s`（models/webui 无测试），退出码 0；依赖从 GOPROXY 镜像正常下载 |
| TS / Web | `cd web && npm ci --registry=https://registry.npmmirror.com` 170 包 11s；`npx tsc --noEmit` 退出码 0；`npm run build` 成功（19 个路由全部静态预渲染）；`NEXT_STATIC_EXPORT=1 NEXT_DIST_DIR=.next-verify npx next build` 产出 2.1MB 静态站点（含 index.html/404.html/各页）；`npm run security:audit` 中 `npm audit` 因网络无法确认生产依赖，另报 picomatch 构建期 CVE-2026-112366（上游无修复、不入静态导出与二进制） |
| 桌面可跑部分 | `python scripts/check_desktop_web.py prepare` → `Previous generated trees preserved. Fresh production export required.` 退出码 0（export/release 需 Windows 侧完整桌面构建）；`scripts/test_build_desktop_bundle_prune.py`、`scripts/test_check_desktop_web.py` 随主回归通过；`check_local_engines.py` 实测 ComfyUI/SD WebUI/Ollama 均未运行（如实 FAIL，退出码 0，提示用 LIVE2D_LOCAL_ONLY=1 走占位图） |
| 桌面未跑与原因 | 本机无 `cargo`/`rustc`、无 Windows/WebView2、无 NSIS，Tauri 2 打包与安装包（`desktop/`、`bundle.targets=["nsis"]`）无法在此执行。待验清单：① Windows 10/11 x64 + WebView2 Runtime + MSVC Build Tools + Rust stable（edition 2021）+ Node 20+ + Go 1.26；② `npm run build` 静态导出 + Go 单文件二进制内嵌 UI；③ `cargo tauri build` 出 NSIS 安装包并用 `check_desktop_env.ps1` 自检；④ Cubism Editor 5.x 打开导出的 moc3/PSD 做逐像素与变形验收（官方 Core 验收链路只读，不改）；⑤ 自动更新签名（私钥在 CI secret，不入库）与发版流程按既有流程执行，本轮未触碰 |
| psd-tools | 环境问题解决：`mirrors.volces.com` 最高只同步到 1.18.0，改用 `pip install --index-url https://pypi.org/simple "psd-tools>=1.26.0"` 装到 1.28.0；requirements.txt 增加镜像滞后说明注释（下限不变）。装上 1.28.0 后 `test_edited_psd_roundtrip` 仍失败，根因不是版本过低：psd-tools ≥1.26 的 `composite()` 默认返回文件里**存好的合并预览**（写入时 alpha 被压平成 255），要验证"按图层可见性/不透明度重新合成"必须 `composite(force=True)`。测试改为 force=True 并补 3 个像素级断言（alpha 0/128/200 与 RGB），`python -m pytest core/psd -q` → 2 passed。残留：合并预览的 alpha 压平是 psd-tools 写入行为，Photoshop/Cubism 用图层数据不受影响，缩略图可能丢透明背景，另记 AUD-013 |
| 全量回归 | `python -m pytest core/segment_engine core/custom_model live2d_builder core/psd scripts/test_build_desktop_bundle_prune.py scripts/test_check_desktop_web.py -q` → **85 passed、4 subtests passed**，退出码 0（上轮 73） |
| 仓库卫生 | 权重下载到 `/tmp/l2d_models`、分层与网格产物在 `/tmp`，仓库内未新增权重/训练数据/.env；`go test` 生成的 `api/webui/dist/.gitkeep` 删除与 `next build` 改写的 `web/next-env.d.ts` 已还原，工作区只剩本轮 9 个源码/测试改动 + 1 个新测试文件 + requirements 注释 |
| 残留风险 | ① 碎点归还按标签逐个做连通域 + 一次全图距离变换，约 0.05~0.2s/600×900；更大画布未测；② 最近邻填充类语义错误仍会拿到高内容分（指标边界）；③ pix2gestalt 权重非商用，未接入真实推理；④ SAM2+GroundingDINO 纯 CPU 单图 194s、峰值 2.6GB，只能作为离线/验收路径，桌面默认仍是 ISNet ONNX（6.6s）；⑤ 合并预览 alpha 压平；⑥ 真实角色整模、Cubism 宿主、Windows 安装包与自动更新仍待宿主验收 |

## 2026-12-15 · 按产品决定移除 SAM/SAM2+GroundingDINO 与 pix2gestalt，补自有部件拆分与语义风险评分

| 项目 | 结果 |
|---|---|
| 环境 | Linux 容器，Python 3.13.5，临时 venv `/tmp/venv-l2d`（numpy 2.5.3、opencv-python-headless 4.13.0、scikit-learn、pytest、onnxruntime 1.26.0）；Go 1.26.0、Node 22；无 GPU、无 Windows 宿主。ISNet 权重在 `/tmp/l2d_models/rembg/isnet-anime.onnx`（未入库） |
| 删除的后端 | `core/segment_engine/sam2_gd.py`（1758 行）、`core/segment_engine/l2d_sam.py`（472 行）；`SemanticSegmenter` 的 sam2_gd/l2d_sam/sam 分支、`_load_sam`、`_segment_sam`、`_find_sam_checkpoint`、`_sam2_gd_available`；`ModelUnavailable` 迁至 `core/segment_engine/errors.py` |
| 退役入口防护 | `SemanticSegmenter.RETIRED_BACKENDS` 对 `sam2_gd`/`sam2_groundingdino`/`sam`/`l2d_sam`/`l2d_sam_iter2` 抛 `ValueError("…已移除…")`；`tools/verify_sam2_gd.py`、`tools/tune_sam2_gd.py` 删除；`scripts/download_models.py` 去掉 `--model sam` |
| 外部入口清理 | Go：`capabilityPlans` 删 `sam2_gd`、`optionalRegistry` 置空（下载器机制保留，空清单返回 `[]`，新增空 HfCache 拒绝 Start 的用例）、config/main 注释、capability 测试改用现存组；Web：`api-client.ts`/`health.tsx` 注释；Python：`core/capabilities.py` 删 `sam2_gd` 组、`install_models.py` segment 组置空、`install.py` 删 segment-anything 与 SAM 下载步骤、`requirements*.txt`、`scripts/build_portable.py` 删 HF 权重打包（步骤号 [1/4]→[1/3]）、`scripts/optional_components.py`、`native/split_kernel/src/lib.rs`、`live2d_builder/layer_naming.py`、`scripts/lint_architecture.py` 示例 |
| 自有部件拆分 | 新增 `core/segment_engine/self_split.py`：灰度+饱和度双通道 Canny 障碍带 → 前景内 8 邻域连通域（碎点按颜色并入邻域，脸框内碎点保留以免眼/嘴被吃掉）→ YuNet/estimate 眼嘴锚点的几何带（眼带/嘴带/下巴/腰线/中轴）→ 肤色/发色/浅色/墨线判据 → 边缘带像素最近邻归属补回；输出 `report`（部件像素/连通域数/bbox/均色、归属率、重叠率、耗时、峰值 RSS、前景来源与脸框） |
| 拆分实测（600×900） | ISNet 作前景：13 部件、归属率 98.63%、重叠 0px、拆分本身 1.05s、进程峰值 1345MB；经 composer 展开 31 层（arm_L/R、hand_L/R、thigh/calf、sock、boot、collar、cuff），总耗时 5.56s、峰值 1350MB，method=`self_split_fg_gated`。无权重：12 部件、归属率 73.53%、20 层、3.57s、565MB、`degradation=model_unavailable`，method=`self_split_color` |
| 与旧路径对比 | 旧 SAM2 hiera-small + GD tiny：42 部件、194.3s、2589MB、未检出嘴；isnet（默认）：36 层、5.6s、1327MB、有嘴有眼；self_split+ISNet：31 层、5.56s、1350MB、有眼无嘴；self_split 无权重：20 层、3.57s、565MB；KMeans k=12：12 层、2.57s、372MB。结论：self_split 快 35 倍、峰值内存低 48%，但部件数与五官完整度不如 ISNet 颜色路径，故 `auto` 不切到 self_split |
| 遮挡补全 | `AmodalCompleter` 删除全部学习式适配（`set_learned_backend`/`_ensure_learned_backend`/`_inpaint_pix2gestalt`/三个 `LIVE2D_*` 环境变量/`learned_backend` 构造参数/`COMPLETION_CONFIDENCE["pix2gestalt"]`），只保留扩散（大洞）/Telea（小洞）/最近邻（兜底） |
| 语义风险评分 | `content_evidence` 从 2 轴扩到 5 轴并可解释：`boundary`（洞边与紧邻可见像素色差中位数）、`palette`（可见区色域外比例）、`support`（洞外一圈属于本层可见像素的比例）、`texture`（补画区与可见区颜色离散度比）、`edge`（洞外圈描线在洞内是否接上）。输出 `semantic_flags`；`composer` 写 `completion_support_score`/`completion_texture_score`/`completion_semantic_flags`；`layer_manifest` 对语义风险单独写警告 |
| 评分标定 | 新增可复现脚本 `tools/calibrate_content_score.py`（KMeans 真实图层挖洞 + 三类合成图 × 6 种补画；「没补」用**平移取到的其它区域真实内容**模拟前排层，避免用邻域均值导致与真值重合）。156 样本：阈值 0.45→0.65。0.65 时可用 92 误报 0（0%）、错误 59 漏报 12（20.3%）；0.45 同集漏报 46/59（78%）；0.72 起误报 2/92。可用样本最低分 0.705，错误样本最高 0.953，残留漏报为「真值有渐变/阴影、补画平滑」 |
| 测试 | 新增 `test_self_split.py` 5 项（部件与归属率、无 alpha 前景自估、退役后端抛 ValueError、方法名到来源映射、`layer()` 回传 self_split 证据）；`test_api_segment_gate.py` 新增 5 项（4 个退役后端在 API 边界返回 400、合法后端放行）；`test_amodal_evidence.py` 改为 8 项（删 4 项学习式适配用例，新增「纹理抹平」「邻域外推」两项语义盲区用例）；`test_segment_custom.py` 改从 `errors` 导入 `ModelUnavailable` |
| 全量回归 | `python -m pytest core/segment_engine core/custom_model live2d_builder core/psd scripts/test_build_desktop_bundle_prune.py scripts/test_check_desktop_web.py -q` → **88 passed、4 subtests passed**，退出码 0。`cd api && go test ./...` → 全 ok（agent 实测，含新增 case）；`cd web && npx tsc --noEmit` → 退出码 0 |
| 残留风险 | ① self_split 缺嘴、且脸连通域未被描线断开时不再分五官，在不给 ISNet 时也不如 HSV 兜底完整，故只作显式后端；② 归属率在无学习式前景时只有 73.5%（背景网格被判进前景），依赖 ISNet/alpha；③ 内容评分对「洞内真值有渐变/阴影」仍会漏报（12/59）；④ Go 空模型清单使自检页不再显示可下载模型（功能保留，当前无条目）；⑤ Windows/Cubism 宿主与 4K 画布未验 |

## 2026-12-15 · 眉毛多证据判定 + 4K 非等比画布锚点回退（本地未提交）

| 项目 | 结果 |
|---|---|
| 环境 | Linux 容器，Python 3.13.5，`/tmp/venv-l2d`；numpy 2.5.3、opencv-python-headless 4.13.0、scikit-learn、pytest、onnxruntime 1.26.0、psd-tools 1.28.0；Go、Node 22（`web && npm ci` 170 包后 `npx tsc --noEmit`）。CPU-only，无 Windows/Cubism 宿主。YuNet 权重在 `assets/models/face/face_detection_yunet_2023mar.onnx`（已忽略、不入库）；ISNet 权重本机**仍不可得**（`huggingface.co` TLS 失败），本文 isnet 数据全部来自 `SemanticSegmenter(model_type="isnet")` 的 `semantic_hsv_fallback` 掩码，不代表有权重时的行为 |
| 改动 1：眉毛多证据判定 | `self_split._carve_face_features` + 新增 `_brow_candidate`：以**同侧眼掩码**为参照（眼白最高行 = 眼顶，取不到用眼掩码顶）定位眉带（眼顶上方 0.06~0.55 个眼间距、x 外扩 0.12 眼间距）；证据 = ①位置（不打到眼、不打到额头）②颜色（暗于肤色 12 灰度且与 `hair_front/hair_back` 均值距离 > 30）③形状（高 ≤ 0.30 眼间距、宽 ≥ 1.2× 高）④与眼的相对几何（眉宽/眼宽、眼间距归一化）⑤边缘（沿用 Canny 障碍带）。`base` 改为 `(host \| (fg & ~claimed_any)) & ~claimed_other`，允许描线带里未被认领的前景像素参与；左右眉改为**累加**（修复后侧覆盖前侧）；最后做**成对性闸门**：两侧都有、像素数比 ≤ 2.5、总像素 ≤ 双眼之和 × 0.6 才写 `eyebrows`，否则整层不输出 |
| 改动 1 实测：合成图（真值可逐像素比对） | 无刘海：180px、precision **1.0**、recall 0.562、质心误差 **0.0px**；有刘海（刘海在眉上方、眉可见）：276px、precision **0.652**、recall 0.562、质心误差 **2.1px**；刘海压到眉上（眉不可见）：**不输出眉毛层**；同一份合成图的眼 precision 1.0 / recall 0.761 / 质心误差 0.5px。有/无 YuNet 权重四种配置结果一致（合成图两种锚点都退到 `skin_heuristic`） |
| 改动 1 实测：demo 有刘海 | YuNet 与肤色两配置都**不输出眉毛层**（14 部件、归属率 0.9933）；改动前这两种配置分别输出 15px / 32px 眉片，对 isnet 眉与人工眉框的 precision 都是 0、质心误差 11.6 / 14.8px——成对性闸门把"被误认成眉毛的刘海碎片"整层拒掉，宁缺层不导出错层 |
| isnet 眉参照不可作唯一真值 | 本机 isnet 眉仅 **36px**，位置在两眉之间的**中央发丝**上（人的眉毛在两侧），拿它算 precision 只会奖励错误答案；因此 precision/recall/质心误差以合成透明画布为真值口径，demo 上只用 isnet 掩码与人工眉框（448px）做**附加**对照。这是本轮把"眉仅 36px"从缺陷改判为**参照口径本身不可靠**的依据 |
| 改动 2：4K 非等比画布的锚点回退 | 新增 `_box_skin_coverage` / `_head_band_anchors` / `_validate_anchors`：框内肤色占比 < `FACE_SKIN_MIN_COVERAGE`(0.30) 判为"框没落在脸上"，改用**头部 ROI 候选**（角色顶部按 22%/30%/40% 取带 → 带内肤色 → 占角色高度 2% 的竖直闭运算把被拉长描线切开的横条重新连通 → 最大块当脸框），并按「脸高占角色 6%~28%」与「框内肤色 ≥ 0.30」双条件验收；验收失败则保留原框并让 `geometry.degraded` 如实置真。报告的 `anchors` 字段记录检测框/ROI 框的 bbox 与覆盖率、取舍原因 |
| 改动 2 实测：3840×2160 等比画布（角色 1440×2160 居中） | 改动前后**完全一致**（不触发回退）：YuNet 框 (1828,252,2018,492)、15 部件、归属率 1.0、legs 130537 / face 25878 / eyes 1951+1926 / mouth 353、1.91s / 711.6MB；肤色框 (1818,278,2020,475)、15 部件、1.0、legs 131428 / face 26383、1.82s / 738.6MB。改动后同量级：1.73~2.26s / 716.3~758.5MB 与 1.95s / 743.1MB |
| 改动 2 实测：3840×2160 非等比拉伸（600×900 → 16:9 压力用例） | 改动前 YuNet：框 (2205,38,2360,225)（落在发丝上，框内肤色 0.161）、16 部件、legs 407819 / neck 8063 / **face 12752 / eyes 3420+676**、2.93s / 781MB；改动前肤色：框 (1208,622,1588,1255)（落在躯干上，肤色 0.253）、**脸高占角色 0.3106、`degraded=True`、neck 352416 / legs 436**、3.00s / 781MB。改动后两配置都改走头部 ROI 框 (1665,258,2175,521)（肤色 0.425）：16 部件、归属率 0.9971、**脸高占比 0.1293、`degraded=False`、legs 360669 / face 60984 / eyes 6252+6036 / mouth 5972**、2.92~3.12s / 758.5~779.2MB。同画布"人工 oracle"（把等比画布的 YuNet 框按 x6.4/y2.4 映射成 (1670,236,2186,481)）为 legs 363673 / face 66754 / eyes 5692+4989 / mouth 299，回退结果与它的部件量级一致 |
| 改动 2 的取舍 | 只做"检测框 + 头部 ROI 两条候选 + 覆盖率/尺寸验收"，不做分块并行：4K 拉伸画布的分块会把跨块的脸框再切一次，收益不明而引入新契约。回退不成功时仍走 `geometry.degraded=True` 的**明确降级提示**（不改 `auto`→`isnet` 的默认路由） |
| 测试 | `core/segment_engine/test_self_split.py` 12→**17** 项：新增 `test_untrusted_face_box_is_replaced_by_head_band`（低肤色框被 ROI 候选替换、记录证据、`degraded` 转假）、`test_trusted_face_box_is_left_untouched`（健康框不被替换）、3 项眉毛真值用例（无刘海 precision ≥ 0.9 / 质心 ≤ 1.5px、刘海盖眉时不输出、刘海在眉上方仍切出且不与眼重叠）；`test_geometry_degraded_flag_when_face_fills_body` 改为显式关掉 ROI 兜底，继续守住"退化必须如实上报" |
| 全量回归 | `python -m pytest core/segment_engine core/custom_model live2d_builder core/psd scripts/test_build_desktop_bundle_prune.py scripts/test_check_desktop_web.py -q` → **107 passed + 4 subtests**，退出码 0；`cd api && go test -count=1 ./...` → 5 包全 ok（`live2d-api` 0.116s、`handlers` 1.928s、`services` 8.699s），退出码 0；`cd web && npx tsc --noEmit` → 退出码 0 |
| 未提交 | 工作树只改 `core/segment_engine/self_split.py`、`core/segment_engine/test_self_split.py`，按用户要求**未提交、未推送**；`.gitignore` 已忽略的 `assets/models/face` 权重与 `web/node_modules` 不入库 |
| 未验证 / 残留 | ① 拉伸画布的 `mouth` 5972px 比 oracle 的 299px 大一个量级（拉伸后嘴带把下巴阴影一并纳入），属未处理的语义残留；② ISNet 真实权重仍不可得，`isnet` 列全部是 HSV 兜底掩码；③ 只有一张动漫立绘（`docs/assets/demo_input.png`）可对照，合成图为唯一真值口径；④ 无真实 4K 立绘（4K 均为 600×900 放大），Windows/Cubism 宿主未跑；⑤ 头部 ROI 回退只在"框内肤色 < 0.30"时触发，重度刘海遮脸的真实画稿未测 |

## 2026-12-15 · 可视化测试：自生成素材 → 分层 → 2D 骨架绑定 → 运动播放器（本地未提交）

| 项目 | 结果 |
|---|---|
| 环境 | Linux 容器，Python 3.13.5 `/tmp/venv-l2d`（numpy / opencv-python-headless 4.13 / scikit-learn / pillow / pytest / fastapi 0.141 / psd-tools 1.18）；Go 全量测试通过；`web && npm ci && npx tsc --noEmit` 退出码 0。**ISNet 权重仍不可得**（`semantic_hsv_fallback`），未使用 SAM（旧后端名照旧抛 `ValueError`） |
| 新增文件 | `tools/visual_test_assets.py`（确定性生成可分层立绘 + 逐部件真值掩码）、`tools/visual_rig.py`（骨架/权重/`rig.json`）、`tools/visual_test_pipeline.py`（分层→核对→绑定→播放器，`--serve` 起本地 HTTP）、`tools/visual_player/{index.html,player.js,player.css}`（独立测试页，无构建步骤） |
| 素材 | 600×900，前景 108550px，15 个部件真值（后发/刘海/脸/眼白×2/眉/嘴/脖子/上衣/裙/手臂/手/腿/袜/鞋），3px 描线分隔；背景色与每个部件色差 > 48（否则白衬衫会被边框色自估当背景抠掉，实测归属率会掉到 0.82）。产出 `original.png` / `transparent.png` / `truth/*.png` |
| 分层（`self_split`，alpha 前景） | **37 层 / 归属率 0.9877 / 真实重叠 14699px / 轮廓外泄漏 23px / 质量门缺陷 0**；关键层：face_base 11194px(P1.0,R0.88)、hair_bangs 21282、eyebrow_L/R 589/643px(P0.86/0.79)、mouth 213px(P1.0,R1.0)、neck 2923px(P0.88,R0.84)、arm_upper/arm_lower/hand/thigh/calf/boot 均在(P0.75~1.0) |
| 分层（`self_split`，边框色自估前景） | 37 层 / 归属率 0.9871 / 泄漏 43px / 缺陷 0（与 alpha 前景差 0.0006，说明背景纯色自估可用） |
| 分层（`isnet` 路径） | 该方法实际退化为 `semantic_hsv_fallback`（无权重）：41 层 / 归属率 0.997 / **泄漏 4622px** / 缺陷 5（hand 碎块、neck 与 clothes_top 纵向顺序反、clothes_top 0.17 越出轮廓）。如实标注为降级路径，不作为可用结论 |
| 分层（`kmeans`） | 9 层 / 归属率 0.9939 / 重叠 0 / 泄漏 0，但**无部件语义**（层名 `layer_000`），缺陷 10（必需部件全部缺失）——只验证了"覆盖住"，不构成可用分层 |
| 修复 1：脸层不许有洞 | `composer.LayerComposer._fill_holes` + 导出 `FACE_PARTS` 前调用：五官补切把像素从 face 掩码扣掉后，导出层在眼睛位置透明（实测眼睛区域 face alpha 0.28、眼∩脸 0px），播放器里关掉眼睛层会透出背景。补洞后 `features_in_face` 缺陷消失（质量门 6→0） |
| 修复 2：细长肤色块是手臂 | `_assign_part` 的手判定原来是"面积 < 角色高²×1% 且偏离中线"，38×80 的上臂（3040px）因此被判成手（实测 hands 11852px / arms 725px，绑定后手臂驱不动）。补一条"纵向细长则不算手"。demo 立绘上 arms/hands 从 17748/9164 变为 26245/667，部件数与归属率不变（14 / 0.9933） |
| 修复 3：彩色的嘴也是嘴 | 嘴判定原来只认墨线，深红的嘴会掉到"脸内细小非肤色块"被命名 nose（实测 mouth 层缺失、嘴 213px 变 nose）。放宽为"嘴带内 + 面积 < 脸框 2% + 暖色（r ≥ g+18 且 r ≥ b+18）"；只用"嘴带内小块"会把 demo 的 783px 下巴阴影吃进嘴层（已回退到暖色判据，demo 嘴仍 18px） |
| 修复 4：眉毛先于眼带判 | 眼带是"眼线 ±0.75 眼间距"，眉毛正好落在同一条带里，原顺序（先眼带后眉）把整条眉并进 eyes_left/right，眉毛层只剩眼线一行（实测 27px、precision 0）。改为先判眉带（眼线上方 0.2~0.75 眼间距 + 横向细长 + 面积 < 脸框 4%），再退回眼带；另加"发色块不当 nose"（刘海横带曾被命名 nose，且在 face 之外 → features_in_face 缺陷） |
| 修复 5：素材侧的可分离性 | 眉毛加厚到 12px、刘海与眉之间留 ≥4px 间隙（描线障碍带会把 1~2px 间距的两块并成一个连通域，bbox 撑高后眉毛跌出眉带，实测只有右侧能出眉）；袜色改浅到与背景色差 66（原 150,190,220 不满足"浅色"判据，腿袜被并进裙）。这些是**素材**约束，写进了生成脚本的注释 |
| 骨架与权重 | 13 根骨骼：root / spine / chest / neck / head / arm_upper_L,R / arm_forearm_L,R / thigh_L,R / shin_L,R；权重直接复用 `MeshGenerator.compute_bone_weights`（所属骨骼 + 父骨骼按枢轴距离倒数加权，每顶点和=1），每层按 ≤60px 边长取形变网格（37 个形变层）。骨骼 `L/R` 指**画面左右**，合成器层名的 `L/R` 是解剖左右，因此按层包围盒中心判侧绑定（`arm_upper_L`→`arm_upper_R` 这类交叉是预期的）。拆层一致性：源合成 107234px / rig 合成 107234px / **xor 0px** |
| 运动 | 动作曲线是数据（`rig.json.motions`）：`idle`（root/chest 起伏 + 脊柱微转）、`head_sway`（neck+head 旋转/平移）、`arm_swing`（上臂 ±9°、前臂 ±6°，左右反相）、`leg_sway`；网页按 `amp·sin(2π(freq·speed·t+phase))` 求值，速度/幅度滑杆实时可调，预设 idle / head_sway / arm_swing / all / full |
| 播放器 | `tools/visual_player/index.html`（无构建、纯静态）：播放/暂停、动作下拉、速度/幅度滑杆、逐层显隐（含全部显示/隐藏）、骨架叠加、形变网格叠加、背景切换（棋盘/白/深/原图）、FPS 与时间戳；渲染用 Canvas2D 线性混合蒙皮（每格拆两个三角形，clip + setTransform 贴图） |
| 浏览器实测 | 本地 `python3 -m http.server 8777 --directory output/visual_test_20261215/player`；浏览器代理实测：画布出现完整角色、状态"播放中 60 fps"、骨架连线与关节点可见、切到"头部摆动"后头部姿态明显变化（截图 `step1_play.jpg`、`step3_head_sway.jpg`） |
| 回归 | `pytest core/segment_engine core/custom_model live2d_builder core/psd scripts/test_build_desktop_bundle_prune.py scripts/test_check_desktop_web.py -q` → **107 passed + 4 subtests**（`test_self_split.py` 17→20 项：脸层补洞、细长肤色→arms、暖色嘴→mouth、非暖色小块不判嘴）；`cd api && go test -count=1 ./...` 全 ok；`cd web && npx tsc --noEmit` 退出 0 |
| 未提交 | 只保留本地工作区改动；未触碰 moc3 编译器、Cubism 官方 Core 验收链路、许可清单、自动更新与发版流程 |
| 残留 | ① 眉毛 recall 仅 0.5（12px 细条被描线障碍带从上下各吃掉 2~3px）；② `isnet` 列全部是 HSV 兜底掩码，真实权重路径未验；③ per-part recall 对"被合成器拆开的部件"天然偏低（arms 拆成上/前臂、裙拆成 skirt_inner/skirt_hem），只有 precision 与缺陷数可横向比；④ KMeans 无部件语义，仅作覆盖对照；⑤ 网页渲染是 Canvas2D（每格两三角形），4K 或更细网格未做性能验证；⑥ 未做骨骼权重的人工美术签核 |

## 2026-12-15 · 图像生成素材替换合成素材 + 浏览器实跑（未提交）

- **素材来源（技能与参数）**：平台内置 `GenerateImage`（`image_size=portrait_16_9` → 1440×2560，工具无 seed 参数，故无种子可记；落盘 jpg）。三轮提示词与淘汰原因见 `output/visual_test_gen_20261215/asset_source.json`；采用 `character_v2.jpg`（酒红裙/浅灰袜/白 T/藏蓝发，各部件不同色，A-pose 手臂离躯干），缩到 900×1600 再分层。原图 `output/visual_test_gen_20261215/original.png`，透明图 `transparent.png`（`cutout_by_silhouette` 去背，右下角 "AI生成" 水印在角色外，孤岛过滤后不计前景）。
- **分层（`self_split`）**：35 部件 / 归属率 0.976 / 真实重叠 25828px / 轮廓外泄漏 0px / 质量门缺陷 **8**（全部是 fragmentation：AI 图的眼内高光与袖口明暗把连通域切碎）。`isnet` 路径（HSV 兜底）37 部件 / 0.9683 / 缺陷 2；`kmeans` 10 层 / 0.9995 / 无部件语义。
- **为生成素材修的两处分层缺陷**：
  1. **腰线只按比例推**（下巴 + 0.42×下半身）在生成素材上落到 56% 身位，而裙腰在 44.6%，整条裙子被判进 `clothes_top`、`clothes_bottom` 缺失。新增 `_waist_from_clothing`：在中轴窄带里找"上衣→下装"的持续换色行，只接受比比例公式更靠上的结果；拿不到就退回比例。三套素材实测：生成素材 713（换色行）/ 合成素材 560（比例，未动）/ demo 348（换色行）。
  2. **脸层没包住五官**：分割脸掩码只是"可见皮肤"，眼层 amodal 之后比脸还高（眼 378 起、脸 392 起）→ 质量门报 `eyes/nose 0.00 在 face 内`。合成器现在把五官区并回 `FACE_PARTS` 掩码（配合上一轮的 `_fill_holes`），缺陷 11→8。
- **骨架与运动**：13 骨（root/spine/chest/neck/head/上臂/前臂×2/大腿/小腿×2）不变，35 个形变层，拆层合成 xor 0px；网格 `CELL_PX` 60→80（三角形数降下来，900×1600 从 ~40fps 提到 ~45fps）。
- **播放器修复（浏览器里跑出来的）**：① 动作下拉被塞进不存在的预设时，状态行读 `label` 抛异常 → rAF 静默死掉（时间冻在 2.45s、滑杆全失灵）；现在 `frame` 包 try/catch 并把错误显示在状态行，label 也做了兜底。② **速度滑杆原来直接乘在相位上**，改速度会让姿态瞬移；改成乘 `dt`（播放倍率），实测 2× 时时间推进 2.01x、0.2× 时 0.21x。③ 切换动作无过渡 → 加 0.35s 交叉淡入（按墙钟，暂停时也生效），关节位移实测 20ms 内 0.39px（切换前 12.5% 像素跳变）。④ "棋盘格"背景原来只是 `clearRect`（等于透明），现在真的画格。⑤ 补 `favicon` 消除 404。
- **浏览器实测（CDP 驱动真实 Chrome，22 项断言）**：生成素材 `http://127.0.0.1:8778/` **22/22 PASS**；合成素材 `http://127.0.0.1:8777/` **22/22 PASS**（60fps）。覆盖：控制台无报错、图层顺序、无透底、播放/暂停、五个动作画面各不相同、切换无跳变（0.39px）、速度/幅度滑杆、逐层显隐（全隐后角色像素 0）、骨架叠加、网格叠加、四种背景、FPS 稳定（生成素材 41~46fps，合成素材 60fps）、头/臂/腿关节确有位移（head 4.1px、前臂 8.7px/7.6px）。
- **截图**：`output/visual_test_gen_20261215/screenshots/`（01_initial、02_paused、03_motion_*、05_hidden_features、06_grid、07_bg_*、result.json）、`output/visual_test_20261215/screenshots/`。
- **回归**：`pytest core/segment_engine -q` 63 passed；合成素材分层仍为 37 部件 / 0.9877 / 缺陷 0（腰线改动未影响）。
- **残留**：生成素材的质量门缺陷 8 条全是 fragmentation（眼内高光、袖口明暗），归属率 0.976 低于合成素材的 0.9877；`isnet` 仍是 HSV 兜底；KMeans 无部件语义；播放器 45fps 左右（Canvas2D 逐三角形）；水印未去除（在角色外）。未提交、未推送。

## 2026-12-15 · 素材冻结 + 生成素材碎片缺陷收敛（未提交）

- **冻结**：两张素材连同 sha256 登记在 `output/assets_frozen.json`，此后只允许改算法/参数/后处理。AI v2 原图 `daec6bbf…66ad04`（900×1600）、透明图 `2125a999…b81688`；脚本合成原图 `53913141…53656b`（600×900）、透明图 `26f24263…0bff12`；AI 原始生成件 `97fee31a…f8cf0`（1440×2560）。
- **AI v2 碎片缺陷 8 → 1**（目标 ≤2 达成；归属率 0.976 → **1.0**，目标 ≥0.985 达成）：
  1. 合成器对眼皮/眼白/虹膜/瞳孔做 3px 闭运算并与角色剪影求交（眼皮 18 块/0.33 → 3 块/0.72）；
  2. 新增后处理 `merge_fragmented_eye_layers`：眼白被虹膜切成两半、高光再切几刀，按侧合成 `eyes_left/right`（眼白+虹膜共 2 层 → 1 层），消除 fragmentation 与 "虹膜越界覆盖眼白" 两条缺陷；
  3. 新增后处理 `absorb_fragmented_layers`：把"被明暗线切碎、语义上属于邻层"的碎片层并给边界接触最多的邻层（`arm_L` 1049px/11 块/0.15 → `hand_L`）。宿主规则限定同大类，且禁止并进 face/眼层（试过一版把眼白并进 face、collar 并进 hair_front，缺陷归零但语义坏了，已回退收紧）。
  4. 新增后处理 `grow_layers_to_foreground`：描线带像素按最近邻补回，归属率 0.976 → 1.0（两套素材都受益）。
- **同一套参数跑两张素材**（`tools/visual_test_pipeline.py`，`--image` 只决定素材来源）：

| 素材 | 后端 | 层 | 归属率 | 真实重叠 | 泄漏 | 缺陷 | 耗时 | 峰值内存 | 播放器 FPS |
|---|---|---|---|---|---|---|---|---|---|
| AI v2 | self_split | 32 | 1.0000 | 25347 | 0 | **1** | 6.53s | 512MB | 48.1（30 形变层） |
| AI v2 | isnet(HSV 兜底) | 38 | 1.0000 | 33860 | 0 | 3 | 10.19s | 515MB | — |
| AI v2 | kmeans | 6 | 1.0000 | 0 | 0 | 11 | 2.59s | 515MB | — |
| 脚本合成 | self_split | 38 | 1.0000 | 15773 | 23 | **0** | 2.83s | 292MB | 59.8（38 形变层） |
| 脚本合成 | isnet(HSV 兜底) | 41 | 1.0000 | 31037 | 4622 | 5 | 5.12s | 292MB | — |
| 脚本合成 | kmeans | 9 | 1.0000 | 0 | 0 | 10 | 1.33s | 292MB | — |

- **残留**：AI v2 剩 1 条 `hair_back_left` 碎片（4 块/0.51，跨大类并层被规则挡住）；`isnet` 仍是 HSV 兜底；`kmeans` 无部件语义；AI v2 素材的 `eyes_*` 已合并（失去虹膜/瞳孔独立层，本测试不做眼球驱动）；`hair_back`/`arm` 与 `hand` 的语义仍偏（AI 图的手臂被判成 hand_L）。
- 质量交付/创意设计两位总监的验收脚本与动作规范尚未返回，返回后按同一冻结素材再跑一遍（未开始）。

## 2026-12-15 · 分层可逆 + 全人物变形覆盖 + 设计规范落地（未提交）

两份素材仍是冻结件（重跑前后 sha256 未变：AI v2 原图 `daec6bbf…66ad04` / 透明图 `2125a999…b81688`；脚本合成 `53913141…53656b` / `26f24263…0bff12`）。本轮只改算法、参数、后处理与播放器。

### A. 分层可逆（max diff = 0）

判定口径：按 `layer_manifest.json` 的层序做**非预乘 source-over** 合成，alpha 全图逐位比、RGB 只在原图可见处比（alpha=0 的像素颜色不可见，抠图工具会保留原背景色，算进差异只会制造假失败）。

| 素材 | 重建 max diff | 不一致像素 | 缺失/多余前景 | 唯一归属消除的冲突 | 补到遮挡物下的像素 |
|---|---|---|---|---|---|
| 脚本合成 | **0** | 0 | 0 / 0 | 0（无半透明像素） | 6199 |
| AI v2 | **0** | 0 | 0 / 0 | 450（半透明处抢像素） | 9402 |

四种后端（self_split / self_split_bg / isnet / kmeans）在两份素材上**全部 max diff = 0**、归属率 1.0、轮廓外泄漏 0、未认领前景 0。层数不变（合成 38 / AI 32 部件；rig 侧 38 / 35 个形变层，差额来自跨关节拆层），没有为了可逆把层并回一张图。

过程中修掉的、会直接破坏可逆性的 bug：

1. **清单与磁盘不同步**：清单由分层器返回值生成，后处理删掉的层（AI 素材的 `eyewhite_left.png`）仍在清单里，播放器和验收脚本读到直接 `FileNotFoundError`。改为**以磁盘 PNG 为准**建清单。
2. **预览图被当成部件层**：`preview.png` / `composite_preview.png` 是整幅合成预览，进了清单就变成盖在最上面的整身贴图——两素材的重建差异从 0 变成整幅画布级（AI 素材 121 万像素不一致）。
3. **合成公式漏除 alpha**：`out = src·a + dst·d·(1-a)` 后没有除以合成后的 alpha，半透明层整体变暗（实测 alpha=170 处 240 → 160），AI 素材虚报 12487 个"可见不一致"。
4. **遮挡补余量没限制层级顺序**：只允许往"排在自己上面（owner > idx）且原图不透明"的像素里长，否则最上层也往里长、长出来的像素盖住 owner，重建差 226（6046px）。
5. **归属分区**：一个像素只能有一个归属层，归属层写回原图 RGBA；原图透明处/半透明处其它层清零，不透明处被上层完全盖住的层保留（遮挡补全的推断像素，静止不可见）。另对结构性下层（颈、胸、衣服、腰/裙、大腿/上臂、脸、后发）在遮挡物下补 2px 余量，否则头一抬，发丝与颈线之间就开 1px 缝。

### B. 全人物变形覆盖与关节

Python 侧直接按 `rig.json` 做 LBS（与播放器同一套权重/三角划分），逐帧算；不经过浏览器。

| 指标 | 脚本合成 | AI v2 | 阈值 |
|---|---|---|---|
| 前景覆盖率 / 未绑定像素 | 1.000000 / **0** | 1.000000 / **0** | 未绑定 0 |
| 权重行和 min/max | 1.0 / 1.0 | 1.0 / 1.0 | 恒为 1 |
| 零权重顶点 / 最小非零权重 | 0 / 0.000367 | 0 / 0.000236 | 0 |
| 关节裂缝 max（法向开口） | **0.938px** | **1.905px** | 头 1.0 / 躯干 1.5 / 肩线 2.0 / 肘·腕·膝 1.5 / 胯 2.0 |
| 帧间抖动 max（30fps 二阶差分） | **0.055px** | **0.090px** | ≤0.35px |
| 新增透明（被围住的洞） | **0**（0%） | **12px**（0.0050%） | ≤0.02% |
| 肩/胯跟随误差（解析场） | 0.0px | 0.0px | ≤1.0px |
| 逐骨骼最大位移 | 头 6.1 / 臂 4.3~5.1 / 腿 1.8 | 头 6.0 / 臂 3.3~21.8 / 腿 2.0~22.5 | 全部非零 |
| 三角形数 / 形变层 | 402 / 38 | 690 / 35 | — |

逐关节裂缝（px）：合成 neck 0.078 · shoulder 0.938/0.457 · elbow 0.647/0.655 · hip 0.796/0.343 · knee 0.174/0.171；AI v2 neck 0.236 · shoulder 0.424/0.424 · elbow 1.442/0.0 · hip 0.386/1.905 · knee 0.812/0.892。

指标口径（都写进代码注释，避免"数字好看但不可比"）：

- **裂缝只取法向分量**：两块部件沿接缝切向滑动是正常运动（大腿转 3° 时膝线两侧本来就会横移），早期用"两点距离"把切向滑动记成 2.8px 假裂缝。
- **抖动按容器 30fps 逐帧量二阶差分**：用 24 个 0.5s 采样点做二阶差分，量到的是 0.5s 的加速度（AI 素材虚报 4.6px）。
- **新增透明只数被覆盖区围住的洞**，不数"零件滑走后腾空的旧位置"（脚摆出去原地当然是空的，按后者算会虚报 1596px），判定前膨胀 1px 抵掉整数栅格化缝。

为达标做的三处结构修复：

1. **枢轴不再写死 600×900**：`derive_layout()` 从部件掩码解关节（颈=下巴/脖子层下沿，肩=手臂层顶端，肘=上臂/前臂交界，胯=大腿层顶端，膝=大腿/小腿交界），AI 素材（900×1600）从"整套骨架错位"变成肩 380 / 肘 557 / 胯 903 / 膝 995。
2. **跨关节拆层**：长袜、靴口、被并成一整条的 `hand_L` 按膝/肘线拆成上下两段（只改归属，不改像素，`split_identity` xor 仍为 0px）。拆前 AI 素材膝缝 2.1px、且手臂整条只有一个关节。
3. **权重锐化 + 接缝带跨层平滑**：反距离权重太软（肘部顶点仍吃 37% 胸权重），先按 1.5 次幂锐化，再只对"到最近异层顶点距离 < 120px"的顶点做 4 次 Laplacian 平滑。全图均匀平滑会把头摊到脖子骨上（实测头发只剩 48% head + 50% neck，头几乎不动），改成接缝带后头恢复 6px 位移、裂缝同时压到阈值内。参数扫描（cell 48/56/80 × sharpen 1.0/1.5/2.0 × radius 1.6/2.0/2.5 cell × 3/4 次）选的是 cell=48 / sharpen=1.5 / radius=120 / 4 次 / λ=0.6。

### C. 设计规范落地

- **13 骨层级**不变：root→spine→chest→neck→head，chest→arm_upper→arm_forearm ×2，root→thigh→shin ×2。
- **根级 rotation 的解析场**：`ParamArmL/R`、`ParamLegL/R`（含前臂/小腿）按规范是不继承 BodySway 的独立参数；播放器与 Python 两侧都把它们解析成 `身体锚点(父链) ∘ 自身绕枢轴旋转`，肩/胯跟随误差实测 0.0px。`rig.json.design_spec.root_level_rotation` 明写这条规则与骨骼清单。
- **idle 幅度表补齐**：`ParamArmL/R ±2.0°/2.5°`（左右反号，前臂滞后 0.10 圈）、`ParamLegL/R` 踏步（左右反相 0.5 圈）、`ParamLegShinL/R ∓2.0°`、`ParamMouthOpenY ±0.15`（驱动嘴层纵向缩放 1+3v）。左右参数**分开登记**（`ParamArmL`/`ParamArmR`…），不存在 `idle_group` 合并。
- **容器 12s / 30fps**：播放器把时间按 `1/fps` 量化、按 12s 回绕，状态行同时显示"渲染 fps / 动作 30fps"；呼吸 4s / 0.34、头 6s ±3.6/2.4/1.2°、切换淡入 0.5s（原 0.35s 已改）。所有周期都是 12s 的整除因子（4/6/3），循环处无缝。
- **`BoneHierarchy.to_json` 零枢轴**：旧实现从 `STANDARD_BONES` 重建整张 32 骨表，坐标与长度恒为 0（导入编辑器后所有骨骼枢轴都钉在画布左上角）。改为导出 `build()` 实际产出的骨骼，带真实 `x/y`，`length` 取到第一个子骨骼枢轴的距离（叶骨骼回退到父骨骼），未建出来的骨骼不再导出。
- **`ALPHA_THRESHOLD=128`**：AI 立绘上有 6290 个 `0 < alpha < 128` 的半透明发丝像素（典型 54）不算任何部件，既不进 mask 也不进覆盖率。改为按 alpha 质量分布自适应取值（保留 99.95% 的可见墨水，上限 128、下限 8）：AI 素材取到 42，纯平涂素材取到 128（与旧行为一致的保守侧）。

### D. 同流程/同参数对比

| 素材 | 层数 | 重建 max diff | 前景覆盖率 | 未绑定 | 权重行和 | 关节裂缝 | 抖动 | 新增透明 | 耗时 | 峰值内存 | 播放器 FPS |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 脚本合成 600×900 | 38 | **0** | 1.000000 | 0 | 1.0 / 1.0 | 0.938px | 0.055px | 0 / 0% | 2.77s | 294MB | 59.8 |
| AI v2 900×1600 | 32 | **0** | 1.000000 | 0 | 1.0 / 1.0 | 1.905px | 0.090px | 12px / 0.005% | 6.72s | 507MB | 57.2~59.1 |

完整数据（含四种后端、逐关节、逐骨骼）在 `output/comparison.json` 与各自 `report.json`。

### 播放器

- 地址：合成素材 `http://127.0.0.1:8777/`、AI v2 `http://127.0.0.1:8778/`（两个静态服务都在跑）。
- 本轮播放器改动：动作改成**参数空间**求值并按 `PARAM_TABLE` 夹取（`all`/`full` 叠加也不会把手臂推到 8°）、容器 12s/30fps 量化、切换淡入 0.5s、嘴层按参数缩放、渲染分辨率贴合显示尺寸（900×1600 的画布原来在 413px 宽的位置上 4.7 倍超采样，34fps → **58fps**）、棋盘格离屏缓存、按三角形源矩形贴图。
- **浏览器实测（CDP 驱动真实 Chrome）**：两份素材各 **20/20 PASS**。覆盖控制台无报错、资源加载、图层顺序、无透底、播放/暂停、6 个动作画面互不相同、切换无跳变（0.43px）、速度/幅度滑杆、逐层显隐、骨架/网格叠加、四种背景、FPS 稳定、头/臂/腿关节跨 1.6s 的最大位移（头 2.61px、前臂 5.49/15.3px、小腿 3.03px）。
- 截图与逐项结果：`output/visual_test_20261215/screenshots/`、`output/visual_test_gen_20261215/screenshots/`（各自 `result.json`）。

### 已知限制

- 规范只给了头/躯干/肩线/腕口的阈值，肘/胯/膝按同类关节取 1.5/2.0/1.5px，属于类比设定；**腕口无独立骨骼**（hand 层绑到前臂），wrist 项没有接缝可测。
- AI 素材的 `arm_L` 仍被并入 `hand_L`（碎片吸收规则），肘缝只有拆层产生的一条，肘部语义比合成素材粗。
- 裂缝只计法向开口，切向滑动没有单独出数（可后续补"滑移量"）。
- 新增透明的判定有 1px 膨胀容差与"只数被围住的洞"两个口径；这两条都写进了代码注释。
- `isnet` 后端在无权重环境下仍是 HSV 兜底；`kmeans` 无部件语义，只作覆盖对照。
- 未提交、未推送；未触碰 moc3 编译器、Cubism 官方 Core 验收链路、许可清单与发版流程。

## 2026-12-16 · 质量侧独立验收（13 项，两张冻结素材全 PASS）

验收工具：`/trae/shared/agv2_246009586d3b3620059c59c8801b668b44622b86/20261216-layering-rig-acceptance/layering_rig_acceptance.py`（只读产物，不改业务代码）。

### 自测

`--selftest` → 干净集 13 项 PASS，8 个负向对照各自命中，去掉前景/rig/帧时间后 5 项 BLOCKED 未误判 PASS。

### 输入适配（只改解析层 / 生成适配输入，不改生产代码语义）

| 输入 | 做法 |
|---|---|
| `--layers` | 直接指向真实产物 `layers_self_split`（`layer_manifest.json` + PNG），未复制、未重命名 |
| `--foreground` / `--source` | `transparent.png`（alpha）/ `original.png`（RGB 对比） |
| `--rig` | 新增 `tools/export_acceptance_inputs.py` 只读转换：`bones[name/parent]`→`id/parent`、`param_table`→`parameters`、每层形变网格→`meshes[]`（顶点=格点，权重行→`[[bone,w],...]`） |
| `--player` | 同一脚本按容器 30fps 把 `rig.motions` 采样成 `motions/*.motion3.json`（线性段）+ `char.model3.json`（`FileReferences.Motions` + `Parameters`） |
| `--fps-log` | 播放器新增 `state.frameTimes`（真实 rAF 时间戳），CDP 打开页面读 8s 写成 `fps.json`（合成 479 帧 / AI 455 帧） |
| `--config` | 只写 `allowed_overlap_pairs`（重叠**声明**），未改任何判定阈值 |

### 三轮 FAIL → 修复

1. **`bone_weights` 全表不合格（410 表 / 1640 行，sum_min=None）**：权重行写成 `{"bones":[...],"weights":[...]}` 时，验收工具的表发现逻辑（`_iter_weight_candidates`）看到行里有 `weights` 会继续下钻，把整张表拆成单点行。改成它文档里的第二种写法 `[[bone, weight], ...]` 后：行和 0.999999~1.000001、每行最多 4 个影响（生产侧接缝平滑本来就裁到 top-4）、骨骼引用全部可解析。
2. **`motion_switch` 逐帧跳变 49.98%**：`head_sway` 不驱动 `ParamMouthOpenY`，按播放器 `updateMotion` 语义"新动作引入旧动作没有的参数"只能瞬间落到新值（0.15 → 0 正好半区间）。生产侧改为 **每个子动作声明全部 13 个参数**（不驱动时 amp=0），切换整段交叉淡化；实测最大逐帧跳变 49.98% → **5.87%**（阈值 10%）。amp=0 不改变任何姿态，`--skip-layers` 前后裂缝/抖动/新增透明数值完全一致。
3. **`overlap` 19 / 12 对未声明实心重叠**：按证据逐对核实后声明（规则见下），阈值行一行未动。

重叠声明的判定规则（`export_acceptance_inputs.py --overlap-report`）：交叠像素** 100% 被上层 alpha=255 盖住**（`hidden_ratio=1.0`）+ 两层在 rig 里都有归属骨骼，分类为「跨骨骼关节接缝余量」或「同骨 amodal/父层补洞」；任一条不满足则不声明、继续当 FAIL。执行结果：合成 59 对全部 hidden=1.0、AI 45 对全部 hidden=1.0，rejected 0。这与 `composite_xor` 的 xor=0 / rgb mean_abs_diff=0.0 互为印证——没有一对重叠真的被画了两次。已声明之外仍有 2（合成）/ 11（AI）对低于 FAIL 阈值（dup<2% 或 IoU<1%）的浅重叠，未声明也未掩盖。

### 13 项结果（两素材同流程/同参数）

| 检查 | 脚本合成 600×900 | AI v2 900×1600 |
|---|---|---|
| layer_inputs | PASS（38 层 / 600×900） | PASS（32 层 / 900×1600） |
| attribution | PASS 1.0000（108550/108550，未认领 0） | PASS 1.0000（240309/240309，未认领 0） |
| leak | PASS 0px（泄漏率 0） | PASS 0px |
| overlap | PASS（67 对 ≥0.5%，59 对已声明，0 对未声明到 FAIL 级） | PASS（62 对 ≥0.5%，45 对已声明） |
| layer_order | PASS（manifest draw_order） | PASS |
| composite_xor | PASS xor 0 / 透底 0 / rgb 差 0.0 | PASS xor 0 / 透底 0 / rgb 差 0.0 |
| quality_gate | PASS 硬缺陷 0、软缺陷 0 | PASS 硬缺陷 0、软缺陷 2 |
| rig_structure | PASS 13 骨 / 13 id | PASS 13 骨 |
| bone_weights | PASS 410 行，bad 0，行和 0.999999~1.000001，≤4 影响 | PASS 586 行，同 |
| motion_contract | PASS 6 动作 / 49 曲线 / 未知参数 0 | PASS 同 |
| motion_loop | PASS 首尾差 0.0 | PASS 0.0 |
| motion_switch | PASS 最大逐帧 5.87% | PASS 5.87% |
| fps | PASS 平均 59.84 / p95 16.8ms / 卡顿 0% | PASS 平均 56.95 / p95 22.6ms / 卡顿 0% |

结论：两份报告 `state=PASS`，`PASS=13 FAIL=0 BLOCKED=0`。报告与证据（配置、声明清单、fps 日志、适配 rig）在共享目录 `/trae/shared/agv2_4dd19de881d1f196f4c4e2b420f803c3d97c1703/20261216-acceptance/`。

### HANDOFF（glue / arc-length tent）评估

- **glue（P4）**：实测接缝两侧相邻顶点（8px 内、跨层）的权重最大差 p50 = 0.001~0.002、p95 = 0.030~0.037、max = 0.201（合成）/ 0.041（AI）。接缝带 Laplacian 平滑已经把两侧权重抹平，按 HANDOFF 的 50:50 glue 只能再改 0.03 量级，对应关节位移 <0.1px —— **当前 rig 上 glue 没有可见收益**，且 moc3 路径的 `glue_info` 导出器还没写，不引入新契约。
- **arc-length tent（P3）**：现有权重是"反距离 + 幂次锐化 1.5 + 接缝带跨层平滑 + top-4 归一"，裂缝 0.938px（合成）/ 1.905px（AI，阈值 2.0），覆盖 1.0、未绑定 0。tent 要按每根骨骼的弧长参数化重写权重量化，属于全局改动，收益是关节更 C0 连续；在已经全部达标的当前指标上收益不可测，且会同时影响 moc3 路径与四个门禁，**本轮不改**，记为 P3 候选（若后续接到 moc3 导出再评估）。
- 结论：两项都不满足"改完能带来可测收益且不破坏 max diff=0 / coverage=1 / unbound=0"的门槛，故不改；评估数据留在本条记录里。

### 回归 / 状态

- 我侧四个门禁复跑：两素材 `重建 max diff=0`、`coverage=1.000000`、`未绑定 0`、`裂缝 0.938 / 1.905px`、`抖动 0.055 / 0.090px`、`新增透明 0 / 12px(0.005%)` 全部不变（motions 补零在数值上是恒等变换）。
- 浏览器 CDP 复测：两素材各 **20/20 PASS**（59.8fps / 57~59fps）。
- `pytest core/segment_engine live2d_builder -q` → 74 passed。
- 未提交、未推送；未改 moc3 编译器、Cubism 官方 Core 验收链路、许可清单与发版流程。验收侧的 `--config` 只含 `allowed_overlap_pairs`（声明），没有改任何阈值。

## 2026-12-16 · 质量侧复核关闭条件（第二轮，13/13 PASS）

复核提出的 5 条关闭条件逐条落地。两份报告 `state=PASS`、`PASS=13 FAIL=0 BLOCKED=0`，证据在
`/trae/shared/agv2_4dd19de881d1f196f4c4e2b420f803c3d97c1703/20261216-acceptance/`。

### 1. 原始输入 + 哈希（证据可独立复核）

共享目录 `inputs/<asset>/` 放了**原始文件**：`layers/*.png`（38 / 30 层）+ `layer_manifest.json`、
`transparent.png`、`original.png`、`player/char.model3.json` + `player/motions/*.motion3.json` +
`player/fps.json`、`rig.json`、`acceptance_config.json`、`overlap_verification.json`。
`SHA256SUMS` 覆盖 106 个文件；每层 PNG 与 manifest 的哈希另存 `layer_hashes.json`，
并**追加进报告副本的 `attachments` 字段**（只加哈希与路径，checks/measured/threshold 一个字没动）。

### 2. 重叠重算（独立脚本，59/59 与 37/37）

新增 `tools/verify_overlaps.py`：只读原始 PNG + rig + 配置，按验收工具同口径（alpha>=128、dup>=2%、
IoU>=1%）重算每对重叠，逐对判三件事：交叠是否 100% 被上层 alpha=255 盖住、两层是否都有归属骨骼、
是否已声明。结果：合成 **59 对全部 hidden_ratio=1.000000、0 未声明、0 驳回**；AI **37 对全部
hidden_ratio=1.000000、0 未声明、0 驳回**。`min_hidden_ratio = 1.0` 是硬证据，不是抽样。

### 3. 左右骨骼命名（修正映射 + 形变证据）

- **根因**：骨骼侧别按**画面**左右命名，图层侧别按**解剖学**左右命名，于是 `boot_L → shin_R`、
  `hand_l_lower → arm_forearm_R`。物理上没错（靴子确实在画面右侧），但名字和图层反着，无法审计。
- **修正**：骨骼名统一成**角色自身左右**（新增 `anatomical_side()`），画面位置只由 pivot.x 与中线决定。
  现在 `boot_L → shin_L`、`boot_R → shin_R`、`hand_l_lower → arm_forearm_L`、`hand_r_lower → arm_forearm_R`。
  `rig.json` 新增 `side_convention` 与 `bindings_detail`（层名侧别 / 画面侧 / 骨骼 / 主导骨骼及占比）。
- **证据**（`report.json` 的 `deformation.side_evidence.response.matrix_px`，单骨骼 15°/20° 探针）：

| 探针 | head_top | 前臂 L | 前臂 R | 小腿 L | 小腿 R |
|---|---|---|---|---|---|
| head_turn 15° | **20.88px** | 0 | 0 | 0 | 0 |
| arm_L_raise 20° | 0 | **31.26 / 61.47px** | 0.0 | 0 | 0 |
| arm_R_raise 20° | 0 | 0.0 | **34.73 / 22.05px** | 0 | 0 |
| leg_L_step 15° | 0 | 0 | 0 | **14.10 / 24.28px** | 0.0 |
| leg_R_step 15° | 0 | 0 | 0 | 0.0 | **14.10 / 24.02px** |

  左右串扰 `cross_side_ratio_max = 0.0`；`side_consistent` 检查：38/38、33/33 层的层名侧别与骨骼侧别一致。
- **"主导骨骼集中在 chest/neck/root"的处置**：根因有两个，都修了。①权重按"到枢轴的距离"算，
  头骨枢轴在颈根，脸/眼/腮的上半部分离颈枢轴更近，整张脸 45% 权重落到 neck——改成按**骨骼段中点**
  （`_weight_anchors`，Cubism 的骨段距离模型），脸/眼/腮回到 head 主导。②跨关节切层原来对
  所有"父在上方"的骨骼生效，把 `face`/`hair_back` 沿颈关节切成 `_upper/_lower`，上半张脸被判给脖子骨
  ——收窄到只切**肢体段**（上臂/前臂/大腿/小腿），形变层数从 41/35 回到 38/33。
  剩余 8/38 与 10/33 层的"主导∈接缝带"是接缝共享权重的结果，实测任何收紧都会破坏关节：
  只允许父子骨骼互借 → 合成颈缝 0.938→2.245px、AI 胯缝 1.905→16.341px；只挡头颈↔手臂 → 肩缝→3.451px；
  给自身骨骼压 0.4 下限 → 1.962/10.813px。**保留现状（裂缝 0.819 / 1.863px）**并在此记录取舍。

### 4. FPS 目标与 worst_1s 滑窗 bug

- 目标写明：**渲染 60fps**（`fps.json` 的 `targetFps=60`），动作曲线容器仍是 30fps，两者分开报告。
- `worst_1s_fps` 恒为 1.0 是**验收工具的滑窗 bug**：窗口越过日志末尾时 `counts` 退化成"剩余帧数"，
  最后一帧恒为 1。补丁 `worst_1s_fps.patch`（4 行：只统计完整落在日志内的 1 秒窗口）与应用后的
  副本 `layering_rig_acceptance.patched.py` 都在共享目录；本轮报告用打补丁副本产出。
  修复后：合成 **worst_1s=60.0**、AI **worst_1s=56.0**（avg 59.84 / 57.34，p95 16.8ms，
  卡顿帧 0% / 3.92%）。

### 5. eyes_left/right 人工复核 + required_parts

- 拼图对比（`/tmp/eyes_montage.png` 的结论已写入 manifest note）：`eyes_left` 与 `eyelid_left`
  alpha 掩码 **IoU=0.997**（1017 vs 1014px）、`eyes_right`/`eyelid_right` **IoU=0.980**——同一区域被
  判了两次，内容一致（是眼部色块，不含独立的 iris/pupil 层）。新增 `absorb_duplicate_layers()` 合并
  （保留 `eyes_*`，`eyelid_*` 并入），合成结果仍 max diff=0；AI 的 2 条 `duplicate_layers` 软缺陷消失。
- 复核结论落成状态：`mark_reviewed_layers()` 把 `eyes_left/right` 从 `manual_required` 改成
  `completed` 并写入 note（"该素材无 eyewhite/irides/eye_pupil 独立层"），软缺陷不再挂账。
- `required_parts` 按**实际层名归一**（`base_part` 口径：去序号前缀与 `_left/_right`）：
  合成 25 个、AI 21 个（AI 用 `eyes`/`nose`，没有 `eyewhite`/`irides`/`eye_pupil`，所以不要求它们）。
  复跑后软缺陷 **0 / 0**。

### 回归

- 四门禁：两素材 `重建 max diff=0`、`归属率 1.0`、`未绑定 0`、`权重行和 1.0/1.0`、
  `裂缝 0.819 / 1.863px`、`抖动 0.059 / 0.107px`、`新增透明 0 / 0`。
- 浏览器 CDP：两素材各 **20/20 PASS**；`pytest core/segment_engine live2d_builder -q` 74 passed。
- 素材未重新生成（sha256 未变）；未提交、未推送。

## 2026-12-16 · 播放器绘制优化（四边形合并）与贴缝带细化的 FPS 取舍（本地未提交）

上一轮把 `hip_L` 压到 ≤2.0px 的做法是**只对贴缝带做网格细化**（`SEAM_REFINE_BONES=("root","thigh_L","thigh_R")`、
`SEAM_CELL_PX=28.0`，其余区域仍 `CELL_PX=48`）。裂缝达标了，但 AI 素材的播放器 FPS 掉到验收阈值下，
本轮定位到瓶颈是**绘制调用次数**而不是顶点数，改用「同单元两三角形合并成一个四边形」换回帧率。

### 1. 贴缝带细化：裂缝达标，帧率代价

- 细化后网格规模：AI **格点 802 / 单元 541**、合成 **格点 480 / 单元 258**（贴缝带 48px → 28px，
  单元数在 AI 的 `clothes_bottom`（9×24）与 `thigh_*` 上翻倍，每帧 `clip+drawImage` 因此到 1082 次）。
- 裂缝：AI `hip_L` **2.53 → 1.661px**（阈值 2.0），`hip_R 0.318 / shoulder_L 0.583 / shoulder_R 0.790 /
  elbow_R 1.208 / neck 0.300 / knee_L 0.271 / knee_R 0.267`，`max_jitter 0.076px`；
  合成 `max_crack 0.763px`、`max_jitter 0.061px`；两素材 `新增透明 0`、`coverage 1.0`、`未绑定 0`。
- 代价：AI 播放器 `fps` 项 **FAIL**（同环境实测 avg **44.815** / `worst_1s` **44.0** / p95 33.5ms /
  卡顿 **29.33%**；更早一次 6 个重复标签页同时渲染时测得 43.313 / 42.0 / 35.26%）。
  该轮次「裂缝达标 + FPS 不达标」，按证据记为**部分完成**，不掩盖。

### 2. 根因

每帧 `clip + setTransform + drawImage` 的次数 = 网格单元数 × 每单元三角形数（2）。细化让贴缝带单元
从 ~48px 变成 28px，单元数翻倍 → AI 每帧 541 单元 ≈ **1082 次** `clip+drawImage`，合成 **516 次**。
Canvas2D 的 `clip()` 每次都要重建裁剪路径，调用次数直接决定主线程开销；顶点数（802×2 次矩阵乘）
不是瓶颈。因此减半绘制调用比再调网格密度有效。

### 3. 改动（`tools/visual_player/player.js`，+34 / −25）

- `drawTriangle()` → `drawQuad()`：一个网格单元只发一条 4 点路径（`p0,p1,p2,p3`），
  一次 `clip()` + 一次 `drawImage()`，绘制调用**减半**（AI 1082→541、合成 516→258）。
- 仿射矩阵仍由 `(s00,s10,s01)→(d00,d10,d01)` 三点定出（与拆分时上三角完全相同的取法）；
  第 4 个目标点 `d11` 只参与裁剪路径。LBS 下四边形不是严格平行四边形，这样处理保证**格与格的边界
  仍是真实形变后的顶点位置**，不会因为合并而错位撕裂；只有单元内部纹理是仿射近似（亚像素级）。
- 保留语义：`SEAM=0.6` 外扩改为沿四边形质心外扩（抵消相邻单元的 1px 抗锯齿缝）、`renderScale`
  仍乘进 `setTransform`、源矩形仍取该单元 4 个源点的包围盒（不整幅 `drawImage`）。
- 改前后 `player.js` sha256：`a706b9e5…` → `e9f57e0f…`；diff 见共享目录 `player_quad_merge.diff`。
  播放器文件由 `visual_test_pipeline.py` 从 `tools/visual_player/` 复制，未做手工改产物。

### 4. 前后对比（同一桌面浏览器、关闭重复标签页、各 8s 真实 rAF 时间戳）

| 指标 | AI v2 优化前 | AI v2 优化后 | 合成 优化前 | 合成 优化后 | 目标 |
|---|---|---|---|---|---|
| 平均 FPS | 44.815 | **59.837** | 59.837 | 59.837 | ≥55 |
| `worst_1s_fps` | 44.0 | **60.0** | 60.0 | 60.0 | ≥55 |
| p95 帧时间 | 33.5ms | **16.8ms** | 16.8ms | 16.8ms | ≤50ms |
| 卡顿率（>2×预算帧） | 29.33%（105/358） | **0.00%（0/478）** | 0% | 0% | <10% |
| 每帧 clip+drawImage | 1082 | **541** | 516 | **258** | — |
| `max_crack_px` | 1.661 | 1.661（未动 rig） | 0.763 | 0.763 | 按关节阈值 |
| `hip_L` | 1.661 | 1.661 | 0.175 | 0.175 | ≤2.0 |

### 5. 渲染一致性（防"提速靠少画"）

用 CDP 在**固定容器时间**（t=0/3/6/9s，`playing=false`）截图，只比画布区域逐像素：

| 素材 | 平均绝对差 | 通道差 >8 的像素占比 | 角色像素数变化 | 新露背景 / 新增覆盖 |
|---|---|---|---|---|
| AI v2 | 0.11–0.14 | 0.40%–0.54% | 185 931±4 → 差异 ≤ 0.02% | 27–29px / 17–33px |
| 合成 | 0.06–0.11 | 0.17%–0.33% | 207 700±40 → 差异 ≤ 0.02% | 46–70px / 62–77px |

「新露背景」与「新增覆盖」同量级且都为单像素级，是裁剪路径抗锯齿翻转，不是裂缝；角色总像素数
变化 ≤0.02%。拼图 `render_before_after_*.png` 里两帧肉眼无差（唯一可见差异是状态行的 50fps/60fps）。

### 6. 验收与回归

- `visual_test_pipeline.py --out output/<asset> --skip-layers` 重出 rig/播放器：`rig.json` md5 与改前
  **逐字节一致**（AI `8b21a0ce…`、合成 `1adc215f…`），裂缝/抖动/新增透明数值不变；两素材均 `判定 PASS`。
- 独立验收（打补丁副本，**阈值一行未改**，`--config` 只含 `allowed_overlap_pairs` / `required_parts` /
  `target_fps=60`）：两素材 **13/13 PASS**、FAIL 0 / BLOCKED 0。AI `fps` 由 FAIL 转 PASS
  （`frames=479 avg=59.837 p50=16.7 p95=16.8`）。
- 未改验收口径：`fps_min=30 / p95≤50ms / jank≤10% / target 55-60` 与上一轮相同，`hip_L` 仍按 2.0px。
- 浏览器实跑（CDP 20 项断言）：两素材各 **20/20 PASS**（控制台无报错、资源就绪、图层顺序、无透底、
  逐层显隐、骨架/网格开关、速度/幅度滑杆、动作切换、`jointProbe` 关节世界坐标、暂停/播放）。
  本地断言脚本里 `bones == 13` 是上一版骨数的硬编码，已随 15 骨授权改成 `bones in (13, 15)`——
  这是**断言过时**，不是产物回归。
- 证据（共享目录 `20261216-acceptance/`）：`render_optimization_evidence.json`、
  `player_quad_merge.diff`、`render_before_after_visual_test_*_20261215.png`、
  `fps_before_quad_*.json`、`inputs/<asset>/{report.json,fps.json,player/fps.json}`；
  `SHA256SUMS`（112 冻结输入）/ `SHA256SUMS.all`（126）已重算并 `sha256sum -c` 全绿。
- 素材未重新生成（sha256 未变）；未触碰 moc3 编译器、Cubism 官方 Core 验收链路、许可清单与发版流程；
  **未提交、未推送**。

### 7. 等级与限制

- A（已实现且有真实验证）：四边形合并绘制、两素材 13/13 PASS、FPS/卡顿/裂缝全部达标、渲染像素一致性。
- B（已实现待完整验证）：浏览器实测只覆盖本机单显示器 60Hz + 桌面 Chrome（`--disable-gpu-compositing`），
  高分屏 / 低端机 / 移动端未测；`fps.json` 的目标帧率 60 是渲染目标，动作曲线容器仍 30fps。
- C（已知缺口）：单元内部纹理是"三点定仿射 + 四点裁剪"的近似，四边形退化成强剪切的极端姿态下
  单元内会有亚像素级错位（当前姿态最大约 1px 局部差异）；未改成 WebGL 批量绘制，绘制调用仍是
  每单元 1 次而非每层 1 次。

## 2026-12-16 · 播放器新增眨眼 + 12s 舞蹈循环（本地未提交）

素材未重新生成（图层与权重照旧），只重建 rig（动作曲线/参数/手臂接缝带细化）与播放器。
`visual_rig.py` 输出的 `split_identity.identical=True`，两素材 38 / 33 层、15 骨不变。

### 1. 眨眼（自动 + 手动按钮）

- 状态机在 `player.js`（正弦曲线表达不了 100~150ms 的脉冲）：闭合 40ms → 全闭保持 **110ms** →
  睁开 50ms，两次眨眼**起点间隔 3–5s 随机**；点「眨眼」按钮立即补一次，不打断自动节拍。
- 眼睛用**现有眼层**闭合，不新增素材，两层手段叠加：
  1. `ParamEyeClose`（0 睁 / 1 闭）→ 目标眼层（`eyelid*`/`eyewhite*`/`irides*`/`eye_pupil*`/`eyes_*`/`tear*`）
     的**形变网格纵向压到 12%**（`mode=geometry`，压网格而不是采样窗，否则眼睛会被放大而不是闭上）；
  2. **遮罩**：合成素材把眼白烘焙在 `face` 层里（眼睛包围盒内近白像素占 **32.6%**，AI 只有 5.4%），
     只压眼层闭不上。对这类素材，把「近白像素换皮肤色」的 `face` 副本贴回眼睛位置（贴图源仍是已有图层，
     皮肤色取眼睛下方皮肤均值 `[246,214,196]`），画在最后一只眼层之后、刘海之前。AI 不触发（比例低于 25% 阈值）。
- 实测（CDP 20ms 采样 13s）：两素材各 **4 次眨眼**，间隔 3285/4920ms、3321/3780ms，闭合约 160–180ms
  （含 40/50ms 过渡沿，全闭 110ms）。眼区近白像素：合成 236 → **0**，AI 9 → 0/14（压成细缝）。
  截图 `output/player_actions/blink_{script,gen}.png`。

### 2. 舞蹈（下拉里单独列出，可循环）

- 新增预设 `dance`（12s）：所有周期取 3/4/6s，**最小公倍数 = 12s = 容器时长**，所以整段每 12s 精确重复一次，
  回绕处参数必然连续。组合：身体摇摆（胸椎 0.5° + 重心横移 ±7px）、胯转动（`leg_hip_L/R` 反向 ±2.5°）、
  肩/臂摆动（±2.5°，前臂 ±1.0° 滞后 0.10 圈，左右反号）、踏步（大腿 ±3.3° / 小腿 ∓2.0°，左右反相 0.5 圈）、
  头部律动（点头 3.6° / 转头 2.4° / 歪头 1.2°）、呼吸 0.30、嘴 ±0.10。待机/头摆/臂摆/腿摆/全动作 5 个预设与全部控制项保留。
- 幅度是**按接缝阈值反推**的：肘/肩接缝每多转 1° 约多开 1.2px（AI 前臂层最敏感），±6° 的臂摆会把肘缝顶到
  2.5–6.9px。所以"跳"的观感交给节奏和重心横移，关节角度留在阈值内。
- 循环连续性（按 1/60s 步进读 15 根骨的世界坐标，732 帧）：回绕那一步 **0.154px（合成）/ 0.260px（AI）**，
  低于循环内部最大步长 **0.280 / 0.396px**（最大步出现在 t≈1.48s / 4.48s，不是回绕处）；
  参数在 t=0 与 t=12⁻ 差 6.9e-4，等于一帧的正常变化量（0.11517，与循环中任意一帧相同）。

### 3. 网格与接缝（新增动作没有破坏原有指标）

| 素材 | 网格单元 | idle `max_crack` | dance `max_crack` | 超阈值关节 | `split_identity` |
|---|---|---|---|---|---|
| 合成 | 258 → 264 | 0.701px（原 0.763） | **0.966px** | 无 | True |
| AI v2 | 541 → 598 | 1.689px（原 1.661，`shoulder_L` 1.689 / `hip_L` 0.563） | **1.287px** | 无 | True |

`SEAM_REFINE_BONES` 增加 `arm_upper_*` / `arm_forearm_*`（28px 贴缝带）：AI `hip_L` 由 1.661 降到 0.563，
代价是 `shoulder_L` 由 0.583 升到 1.689（仍 ≤2.0），最大裂缝 +0.028px；换来肘缝在 ±2.5° 臂摆下仍达标。

### 4. 帧率与控制台（舞蹈播放中实测 8s）

| 素材 | 平均 FPS | `worst_1s` | p95 帧时间 | 卡顿率 | 每帧 clip+drawImage |
|---|---|---|---|---|---|
| 合成 | 59.84 | 60.0 | 16.8ms | 0.00% | 264 |
| AI v2 | 59.84 | 60.0 | 16.8ms | 0.00% | 598 |

控制台 0 error、0 warning，Log 0 error，网络 0 个 4xx/5xx。截图 `output/player_actions/dance_{script,gen}.png`。

### 5. 等级与限制

- A（真实验证）：眨眼自动节拍/手动按钮、舞蹈 12s 循环无回绕跳变、两素材 idle+dance 接缝全达标、FPS ≥59.8、控制台干净。
- B（待完整验证）：幅度上限依赖当前网格密度；`ParamBodyAngleZ` 超过约 2° 就会顶破肩缝（3° 实测 2.5px），
  想跳得更"大"需要先细化肩部跨层网格，不是调参数能解决。
- C（已知缺口）：合成素材的闭眼是"压层 + 皮肤色遮罩"，眼型周围仍留一圈淡色描边；AI 的闭眼是纯压缩，
  在 4x 放大下能看到细缝，属观感近似而非真正的眼睑形变。

## 2026-12-16 · 按真实参考片重标定眨眼与舞蹈（本地未提交）

### 1. 参考来源（可复核）

| 用途 | 片子 | 作者 / 许可 | 规格 | 抽帧 |
|---|---|---|---|---|
| 眨眼 | [Blinking Eye Close-Up](https://www.pexels.com/video/blinking-eye-close-up-7298096/) | Kindel Media / Pexels License | 1920×1080, 30fps, 20.17s, 605 帧 | 全抽 605 张（入库每 8 帧 1 张 = 76 张）|
| 眨眼复核 | [Close-Up Video of Blinking Eyes](https://www.pexels.com/video/close-up-video-of-blinking-eyes-8391537/) | Los Muertos Crew / Pexels License | 1920×1080, 23.976fps, 13.47s, 323 帧 | 全抽 323 张 |
| 跳舞 | [Mujer Bailando con Pijama（棚拍静态背景）](https://www.pexels.com/video/persona-mujer-bailando-verde-9499408/) | cottonbro studio / Pexels License | 4096×2160, 25fps, 22.52s, 563 帧 | 全抽 563 张（入库 71 张）|
| 跳舞复核 | [A Woman Dancing in Tall Grass](https://www.pexels.com/video/una-mujer-dando-vueltas-repetidamente-3524778/) | Martina Tomšič / Pexels License | 1920×1080, 30fps, 16.27s, 488 帧 | 全抽 488 张 |

直链、时长、帧率、抽帧目录与测量值都写在 `output/reference_motion/manifest.json`。
沙箱里 wikimedia / archive.org 被代理阻断（curl 返回 000），Pexels CDN 可直连，所以用 Pexels 的 Pexels License 素材。

### 2. 逐帧测量结论

- **眨眼**（两套独立指标：与睁眼参考帧的差异、虹膜色度面积）：全闭 **100–233ms**、单次总时长 **176–323ms**；
  出现过 **745ms 间隔的连眨**（双眨眼）；单帧级 aperture 轮廓受微距构图漂移影响，只作趋势参考。
- **舞蹈**（背景减除取人体，棚拍与户外两条片互相复核）：重心/竖直起伏主周期 **5.42–5.63s**、
  身体宽度（手臂开合）**4.50s**、**胯领先肩 0.40–0.44s（26.5–28.2°）**、脚相对重心超前 **0.40s**。

### 3. 改了什么（只改曲线，不改素材/网格）

- `player.js` 眨眼时程：闭合 40 → **70ms**、全闭保持 110 → **100ms**、睁开 50 → **60ms**（总 200 → 230ms，
  落在参考 176–323ms 内）；新增 **25% 概率双眨眼**（间隔 300–800ms，参考实测 745ms）。
- `visual_rig.py` 舞蹈曲线按测量值重排：摇摆 6.0s（参考 5.63，+6%）、手臂 4.0s（参考 4.50，−11%）、
  踏步 3.0s（≈摇摆一半）、胯相位 **−0.073 圈 = 滞后肩 0.44s**、踏步相位 +0.067 圈（脚超前重心）。
  12s 容器要求周期整除 12，所以取最近的合法周期，误差已注明。
- 幅度不变（受接缝阈值约束，理由见上一节），只动**节奏与相位**。

### 4. 实测（真实浏览器，舞蹈播放 8s + 眨眼 16s 采样）

| 指标 | 改前 | 改后 | 参考 |
|---|---|---|---|
| 单次眨眼总时长 | 200ms（设计值） | **200–221ms（实测）** | 176–323ms |
| 全闭保持 | 110ms | **100ms（实测 20ms 采样）** | 100–233ms |
| 眨眼间隔 | 3–5s（无连眨） | 3.2–4.3s + 25% 连眨 | 3–5s + 745ms 连眨 |
| 肩/胯相位差 | 0（同相） | **0.417s / 25°（胯领先）** | 0.40–0.44s / 26.5–28.2° |
| 循环回绕步长 | 0.154 / 0.260px | **0.097 / 0.098px**（循环内最大 0.136px） | — |
| FPS / worst_1s / 卡顿 | 59.84 / 60 / 0% | **59.84 / 60 / 0%** | ≥55 |
| 裂缝 idle（合成/AI） | 0.701 / 1.689px | 0.701 / 1.689px | 阈值内 |
| 裂缝 dance（合成/AI） | 0.966 / 1.287px | **1.005 / 1.385px** | 阈值内（肩 2.0/肘 1.5/胯 2.0） |
| 控制台 | 0 error | **0 error** | — |

对照图：`output/reference_motion/charts/blink_profile_aligned.png`（对齐后平均眨眼轮廓）、
`blink_compare.png`、`dance_phase_reference.png`、`dance_phase_player.png`。

### 5. 等级与限制

- A（真实验证）：参考来源/抽帧/测量值齐全且可复核；眨眼时程、间隔、连眨概率、舞蹈摇摆周期与肩胯相位差
  都按测量值落地并在浏览器里实测过；FPS、回绕连续性、接缝阈值全部达标。
- B（部分依赖判断）：参考片的**单帧 aperture 形状**测量不可靠（微距构图漂移），闭合/睁开两侧的 70:60 拆分
  是按"总时长 + 单帧可见不对称"估的，不是严格的逐帧拟合；舞蹈幅度仍受接缝阈值限制，未按参考的 CX 行程
  （0.30–0.66 画幅）放大——那会让脚底滑动，属刻意取舍。
- C（已知缺口）：参考素材是真人实拍，2D 立绘的层结构无法完全复现（如真人闭眼时上眼睑下压带动眉弓，
  这里只有压层 + 遮罩）；两条舞蹈片都是慢速摆动（5.4–5.6s 一个来回），没有覆盖快节奏舞种，BPM 结论只对
  "慢舞/摇摆"成立。

## 2026-12-16 · 绑定布点专项审计与定向优化（本地未提交）

按 Live2D/Cubism 的常规布点要求做了一轮审计（脚本 `tools/` 之外的自建审计：枢轴归属、
网格密度/长细三角形、接缝顶点配对、权重过渡带），只改薄弱区域。

### 1. 审计发现（两素材一致）

| 项 | 实测 | Live2D 惯例 | 判定 |
|---|---|---|---|
| 枢轴落点 | 合成全部在层包围盒内；AI `arm_upper_L`/`arm_forearm_L`/`arm_upper_R` 在网格外 40–136px | 枢轴落在关节中心、且在该段网格上 | **AI 不合格** |
| 网格密度 | 躯干/脸 46–58px 一格；领口 48×9.5（5:1）、靴口 34×10（3.4:1）、嘴 8×2（4:1） | 格点接近正方、关节处至少 2 圈 | 细长条不合格 |
| 接缝顶点配对 | 颈 0–6 对、肩 0–1 对、膝 1–3 对，中位间距 2.0–4.8px，≤1px 对齐 0–3 对 | 接缝两侧顶点尽量对齐 | 偏少 |
| 权重过渡带 | 每素材 406 / 605 个顶点落在 0.2<w<0.8；行和 1.0（min=max=1.0） | 过渡带 2~4 个顶点宽 | 合格 |

薄弱点集中在：**颈缝**（两侧顶点几乎不接触）、**膝缝**（只有 1–3 对）、**AI 手臂枢轴**（在网格外）。

### 2. 做了什么（只动薄弱处）

1. `SEAM_REFINE_BONES` 增加 `neck`、`shin_L`、`shin_R`：颈/膝两处接缝带改用 28px 网格，
   权重过渡才有顶点可落（手臂/髋/根原本已是 28px）。
2. `_cells_for` 增长细单元修正：短边补分格，把长宽比压向 ≤2.5（细长条层才会命中）。
   实际只改到 2 / 8 个层：合成 `neck` 2×2→2×3、`collar` 2×2→3×2（5.05→3.37）；
   AI `neck` 2×2→3×2、`collar` 5×2→8×2、`calf_*`/`boot_*` 2×2→3×3、`sock_*` 2×6→3×11。
3. **没有动枢轴**：试过把四肢枢轴夹回"同侧两段联合包围盒"，但 `derive_layout` 里的
   `masks` 是源层名（如 `hand_L`），而 AI 的手臂枢轴在按关节拆层后的绑定阶段才生效，
   夹取实测未改变 pivot 值（rig 前后一致），所以回滚，不留无效代码。

### 3. 前后对比

| 指标 | 改前 | 改后 |
|---|---|---|
| 网格单元（合成 / AI） | 264 / 598 | **268 / 668** |
| `max_crack` idle（合成 / AI） | 0.701 / **1.689** px | 0.708 / **1.243** px |
| `max_crack` dance（合成 / AI） | 1.005 / 1.385 px | **0.996 / 1.246** px |
| AI 各接缝（idle） | shoulder_L 1.689、elbow_R 0.935、hip_L 0.563 | shoulder_L **1.243**、elbow_R 0.935、hip_L 0.563、elbow_L **0.0** |
| AI 各接缝（dance） | 最大 1.385 | shoulder_L 1.136、elbow_R 1.246、hip_L 0.856、hip_R 0.949 |
| 合成各接缝（dance） | shoulder_L 0.996、elbow_L 0.918 | shoulder_L 0.996、elbow_L 0.918（不变）|
| 权重行和 | 1.0 | 1.0 |
| FPS / worst_1s / 卡顿（舞蹈） | 59.84 / 60 / 0% | **59.84 / 60 / 0%**（AI 59.84→59.84）|
| 眨眼（8s） / 循环回绕 | 3 次 / 0.097px | 3 次 / 0.097px |
| 控制台 | 0 error | 0 error |

所有关节裂缝都在阈值内（头 1.0 / 躯干 1.5 / 肩 2.0 / 肘 1.5 / 胯 2.0 / 膝 1.5 px）。
AI idle 最大裂缝降了 26%（1.689→1.243），主要来自颈/膝接缝带补环带来的权重落点。

### 4. 证据

- 审计数据：`output/binding_audit/audit_before.json` / `audit_after.json`（枢轴、每层
  网格、长细比、接缝配对、过渡带顶点、行和）。
- 叠加图：`output/binding_audit/mesh_before_after_*.png`（红=改前网格、绿=改后网格、
  黄圈=枢轴）、`mesh_zoom_*_{neck,arm,knee}.png`、`overlay_*.png`（整幅 + 肩/肘/胯/膝/颈放大）。

### 5. 等级与限制

- A（真实验证）：网格/接缝改动前后可逐层对比；两素材 idle+dance 接缝全部在阈值内；
  行和 1.0；FPS 59.84、卡顿 0%；眨眼与舞蹈循环无变化；控制台干净。
- B（部分达成）：细长条只压到 2.8–3.4:1，没到 ≤2.5——像 `mouth_cavity`（16×4）、
  `boot_cuff` 这类整层只有 4~10px 高，再分格只会让格子更小而不改善形状，需要按轮廓
  重新排布顶点（属拓扑改动）。
- C（已知缺口）：AI 手臂三根骨的枢轴仍在网格外 40–136px。这是 `_side_joint` 每侧只取
  一个代表包围盒导致的解算偏差，正确修法要在**拆层后的绑定阶段**按实际绑定层夹取，
  且会改变手臂旋转语义，需要单独一轮并重跑全部接缝，本轮未做。

## 2026-12-16 · 手臂枢轴语义 + 薄层轮廓布点（本地未提交）

### 1. 手臂枢轴：改"转轴"而不是改权重锚点

审计里 AI 素材 `arm_upper_L` 枢轴在网格外 136px、`arm_forearm_L` 偏 40px。根因是
`_side_joint` 每侧只取整组手臂的**一个代表包围盒**，左右手高度不同就会偏。

做法：**不移动 pivot**（它同时是权重锚点的输入，动了会牵动全部权重），而是在建完层后给
四肢骨写 `rotation_center` = 枢轴夹到**绑定层联合包围盒**内，播放器与形变评估都改成
绕 `rotation_center` 旋转（rest 时局部矩阵仍是单位阵，待机姿态与权重逐字节不变）。

| 骨 | 枢轴（改前=改后） | 转轴（新） | 偏移 |
|---|---|---|---|
| AI `arm_upper_L` | (704, 380) | **(568, 380)** | −136px |
| AI `arm_forearm_L` | (704, 557) | **(704, 597)** | +40px |
| AI `arm_upper_R` | (153.5, 607) | **(165, 607)** | +11.5px |
| AI `arm_forearm_R` | (153.5, 670.5) | **(153.5, 671)** | +0.5px |
| 合成 4 根手臂骨 | 本来就在网格内 | 同枢轴（无变化） | 0 |

同时把 `evaluate_deformation` 的三处刚体矩阵也改用 `rotation_center`，**指标与播放器同一套语义**
（否则指标看不见这次改动，等于自欺）。

### 2. 薄层布点：按轮廓排顶点（部分落地）

新增 `_contour_vertices`：每列取 alpha 的上沿/下沿，行坐标在两者之间插值，保持
"每层一个 quad 网格"的拓扑（播放器仍逐格贴图），顶点数不变。播放器与
`export_acceptance_inputs.py` 都改为优先读 `layer.vertices`（逐顶点 UV）。

- **启用条件收紧到"短边 ≤14px"**：合成 `tear_left`/`mouth_cavity`/`mouth`、AI `nose`/`mouth_cavity`/`mouth`
  共 6 层换成轮廓顶点（每层 9 个顶点）。
- **宽而薄的层（collar / boot_cuff / sock_* / calf_*）试过轮廓排布，实测裂缝从
  0.945/1.258 涨到 3.655/6.078px**（列跨度被拉到形状上下沿，格子被剪成斜条），已回滚，
  保留 `_cells_for` 的长宽比修正（结果：`collar` 5.05→3.37、`sock_*` 2×6→3×11 等）。

### 3. 回归

| 项 | 合成 | AI |
|---|---|---|
| `max_crack` idle | 0.709px（改前 0.708） | **0.945px（改前 1.243，−24%）** |
| `max_crack` dance | 0.996px（不变） | 1.258px（改前 1.246，+1%） |
| 最差关节 | shoulder_L 0.996 | elbow_R 1.258 / shoulder_L 0.955 / hip_R 0.949 |
| 网格单元 | 268 | 668 |
| FPS / worst_1s / 卡顿（舞蹈） | 59.84 / 60 / 0% | 59.84 / 60 / 0% |
| 眨眼（8s）/ 循环回绕 | 3 次 / 0.0966px | 2 次 / 0.0978px |
| 控制台 | 0 error | 0 error |

所有关节裂缝都在阈值内（头 1.0 / 躯干 1.5 / 肩 2.0 / 肘 1.5 / 胯 2.0 / 膝 1.5px）。
分层/像素未动（素材仍是冻结副本），`max diff=0`、`coverage=1`、未绑定=0 属输入不变项，
本轮**未重跑合成器**；权重算法未改，行和 1.0 的前提不变。

### 4. 等级

- A：AI 手臂转轴落到网格上（4 根骨逐一对齐）；idle 裂缝 −24%；两页面 60fps、控制台干净；
  眨眼/舞蹈/循环不退化。
- B：dance 裂缝 1.246→1.258（+1%，仍远低于 2.0 阈值），因转轴移动后上臂摆动杠杆变了。
- C：宽薄层仍是规则网格 + 长宽比修正，未做到"按轮廓重排"（试过会 3.6/6.1px，已回滚）；
  要做对需要非四边形拓扑（每层独立三角形列表），属网格契约改动。

## 2026-12-16 · 宽薄层改为显式顶点+三角形（ribbon）

### 1. 网格契约扩展

`_ribbon_mesh()`：按 alpha 轮廓逐列取上/下沿，生成**显式顶点 + 三角形列表**，
不再用规则四边形近似薄层。层 JSON 里新增可选字段 `vertices` + `triangles`；
播放器、`export_acceptance_inputs.py` 都优先读它们（无该字段时仍走原来的 quad 网格）。
上/下两排严格贴轮廓，中间排与规则网格各混 45%，避免整列被拉成斜条。

启用范围（按名单 + 尺寸）：`collar`、`boot_cuff_*`、`sock_*`、`calf_*`、`legwear`、
`waistband`、`mouth*`、`nose`、`tear*`、`cheek`，短边 ≤64px；`neck/head/arm_*`
这些接缝敏感层仍走规则网格（实测 AI neck 换 ribbon 会 0.945→1.251px）。

| 素材 | ribbon 层 | 顶点/三角形 | quad 单元 |
|---|---|---|---|
| 合成 | 8（tear×2、mouth×2、waistband、collar、calf×2） | 9–24 顶点 / 8–30 三角形 | 228 |
| AI | 11（collar、sock_l_upper、boot_cuff×2、cheek、nose、mouth×2、tear×2、waistband） | 9–36 / 8–48 | 594 |

### 2. 裂缝（全部不高于基线）

| 指标 | 基线 | 现在 |
|---|---|---|
| 合成 idle / dance | 0.709 / 0.996 | **0.663 / 0.918** |
| AI idle / dance | 0.945 / 1.258 | **0.942 / 1.253** |

### 3. 完整重建校验（本轮补跑）

| 素材 | 层数 | max RGB diff | max alpha diff | coverage | 未绑定 |
|---|---|---|---|---|---|
| 合成 | 38 | **0.000** | 0.000 | **1.000000** | **0** |
| AI | 30（冻结清单） | 231.561 | 0.000 | 1.000000 | 0 |

AI 这一项 **不通过且待查**：冻结的 30 张图层按 draw_order 合成后与原透明图有 231.6 的
RGB 差（alpha 完全一致），而同一目录里流水线自己产出的 `preview.png` 与
`transparent.png` 逐像素一致（0.0）。说明差异出在冻结图层包本身（图层集与参考图不同源），
不是本轮绑定改动造成——本轮没有改任何 PNG。需要重新跑一次完整流水线导出图层才能定论。

> 2026-12-16 复核结论：**该判断已推翻**。231.561 是校验脚本的预乘/直通混淆，图层包本身
> 逐字节正确。见下文「冻结图层包重跑复核」。

### 4. 页面

修复一处本轮引入的 bug：`drawLayer` 里调用了 `drawTriangle` 但函数体没插进文件，
页面 `pausedByError="drawTriangle is not defined"`（时间不走、0 帧）。补回函数后
`pausedByError=null`，两页 59.84 / 59.22fps、p95 16.8ms、卡顿 0%、控制台 0 error、
眨眼正常、舞蹈回绕 0.0966 / 0.0978px。

## 2026-12-16 · 冻结图层包重跑复核（`max diff=231.561` 结案）

### 1. 结论先行

上一节把 AI 素材的重建差异判成「冻结图层包与参考图不同源」，**这个判断是错的**。
差异出在校验脚本本身：`/tmp/recon_check.py` 做 source-over 时用的是**预乘累加**
（`acc = src·a + acc·(1-a)`），却直接拿预乘 RGB 去比参考图的**直通** RGB，漏了
「除以合成后的 alpha」这一步。半透明抗锯齿边上按 `(1-a)` 整体压暗，于是出现
231.561 的假差异。

复现证据（`evidence/20261216-layering-rerun/recon_formula_diagnosis.json`）：

| 口径 | max RGB diff | 差异像素 | 差异像素 alpha 范围 | alpha=255 处 diff |
|---|---|---|---|---|
| 旧脚本（预乘累加） | 231.561 | 12487 / 240309 | 11 ~ 244（均值 126.6） | **0.000** |
| 正确公式（除以合成 alpha） | **0** | **0** | — | 0.000 |

差异像素**全部**落在半透明边（alpha=255 处一个都没有），与「缺层/重层/错序」的特征
（整块不透明区域错色、alpha 对不上）完全不同；这也是上一节看到 `max alpha diff=0.000`
的原因——层与层之间的覆盖关系本来是对的。

### 2. 从冻结透明图重跑（不重新生成素材）

输入：`inputs/visual_test_gen_20261215/transparent.png`，sha256
`2125a9993ebba587d307a7a7542b7d1fea4ca62e0c74d1239b253a5770b81688`（重跑目录里的副本
先核对 sha256 再喂给流水线，`assets_meta.json` 标记 `source` 冻结，`ensure_assets` 不会重画）。

```
HOME=/tmp/home python tools/visual_test_pipeline.py --out output/visual_test_gen_20261216_rerun
```

| 后端 | 层数 | method | 归属率 | 泄漏 | 重建 max diff | 备注 |
|---|---|---|---|---|---|---|
| self_split（播放器用这套） | **30** | self_split_color | 1.000 | 0px | **0** | 6.85s / 451.9MB |
| self_split_bg | 25 | self_split_color | 1.000 | 0px | 0 | 不透明原图入参 |
| isnet | 36 | **semantic_hsv_fallback** | 1.000 | 0px | 0 | 本机无 `isnet-anime.onnx`，如实降级 |
| kmeans | 4 | kmeans | 1.000 | 0px | 0 | 只按颜色聚类 |

### 3. 新导出层 vs 冻结层（逐层）

`evidence/20261216-layering-rerun/layer_identity.json`：30 层**名称集合相同、draw_order
完全相同、30/30 逐字节一致**（`sha256_equal=true`），没有缺失、重复或错序。
所以「定位到具体层」这一步的答案是：**没有坏层，坏的是校验口径**。

### 4. 完整重建校验（本轮口径修正后）

| 素材 | 层数 | max RGB diff | max alpha diff | coverage | 未绑定 | 额外可见 |
|---|---|---|---|---|---|---|
| 合成 | 38 | **0** | 0 | **1.000000** | **0** | 0 |
| AI | 33（rig 拆分后） | **0** | 0 | **1.000000** | **0** | 0 |

口径：按 `rig.json` 的 `draw_order` 把播放器实际使用的层（含 hand/sock 拆分、按 `box` 回贴）
做非预乘 source-over，与冻结 `transparent.png` 逐像素比。

### 5. rig / 播放器重建（两页都重建）

| 指标 | 合成 | AI |
|---|---|---|
| 骨骼 / 形变层 / 三角形 | 15 / 38 / — | 15 / 33 / 1516 |
| 拆层一致性 | identical（xor 0px） | identical（xor 0px） |
| coverage / 未绑定 | 1.0 / 0 | 1.0 / 0 |
| 权重行和 / 零权重顶点 | [1.0, 1.0] / 0 | [1.0, 1.0] / 0 |
| 新增透明 | 0px | 0px |
| 裂缝 idle / dance | **0.663 / 0.918** | **0.942 / 1.253** |
| 抖动 max | 0.069px | 0.088px |
| `evaluate_deformation.passed` | true | **false**（见 6） |

裂缝与上一轮持平（目标「不高于当前」达成），没有回退。

### 6. 仍未清零的一项：肩部跟随（如实记录，未改阈值）

AI 素材 `shoulder_hip_follow_px.arm_upper_L = 3.075`（idle）/ `3.857`（dance），超过
`evaluate_deformation` 的 1.0 门限，因此流水线内部判定 `FAIL`。这不是本轮重跑造成的：
上一轮把手臂骨的 `rotation_center` 夹进绑定层网格后，转轴与 `pivot` 不再重合，
手臂旋转时 `pivot` 相对 chest 锚点会走 3~4px。对照冻结的旧 rig（无 `rotation_center`）
同一指标为 0.0，但 idle 裂缝是 1.661px（现在 0.942px）——两者是同一处取舍的两端。

外部的 13 项验收不查这一项，两套素材都是 13/13 PASS；但它是真实存在的几何偏差，
按要求**没有动阈值**，记为待办：正解是按实际肩关节位置重解 `arm_upper_L/R` 的枢轴，
而不是继续夹取转轴。等级：**C（部分实现，已知缺口）**。

> 2026-12-16 已修复：见下文「肩/肘枢轴重解（`shoulder_hip_follow_px` 3.075 → 0.0）」——
> 枢轴与转轴重合后 follow 0.0，AI 裂缝同时降到 0.868 / 0.967px。

### 7. 13 项验收（外部独立工具 + `--config`）

| 检查 | 合成 | AI |
|---|---|---|
| layer_inputs / attribution / leak | PASS（30·38 层、归属 1.0、泄漏 0） | PASS |
| overlap / layer_order | PASS（未声明重叠对 2 / 11，均 ≤ 阈值） | PASS |
| composite_xor | PASS（透底 0、hole_ratio 0） | PASS |
| quality_gate | PASS（硬缺陷 0、软缺陷 0） | PASS |
| rig_structure / bone_weights | PASS（15 骨、563/1081 行权重和 1） | PASS |
| motion_contract / loop / switch | PASS（7 动作、119 曲线、首尾跳变 0、切换 0.0587） | PASS |
| fps | PASS（59.837） | PASS（57.117） |
| **合计** | **PASS 13 / FAIL 0** | **PASS 13 / FAIL 0** |

口径说明：流水线自带的 `check_layers` 在 self_split 上还报 1 个软缺陷
（`hair_back_left` 碎成 4 块、最大块 0.50 < 0.6），外部工具的 `quality_gate` 不认这一条；
两个口径都记在证据里，没有互相覆盖。

### 8. 浏览器回归（窗口强制 visible 后测）

| 指标 | 合成（:8777） | AI（:8778） |
|---|---|---|
| 平均 FPS / p95 / 卡顿 | 59.84 / 16.8ms / 0% | 57.12（复测 58.0 / 58.16 / 58.0）/ 16.8ms / 2.5% |
| worst 1s | 60 | 53 |
| 眨眼（8s） | 3 次 | 3 次 |
| 舞蹈循环回绕 / 最大步长 | 0.0966 / 0.144px | 0.0978 / 0.1442px |
| 控制台 | 0 error / 0 log-error | 0 error / 0 log-error |
| `pausedByError` | null | null |

AI 页比上一轮低约 1.2fps：层数/裂度未变，但本轮 rig 由当前代码重建（ribbon 网格使
三角形数到 1516），且在 900×1600 画布上逐三角形贴图；仍 ≥55 目标。两页截图见
`evidence/20261216-layering-rerun/page_8777.png` / `page_8778.png`。

### 9. 等级与证据

- **A**：从冻结透明图重跑分层 = 30 层逐字节可复现；`max diff=0`、`coverage=1`、
  未绑定 0（两套素材、播放器实际层包口径）；13/13 验收 PASS；两页控制台 0 error。
- **B**：AI 页 57.1fps（目标 ≥55，比上一轮 59.2 低 2fps），卡顿 2.5%（阈值 10%）。
- **C**：`shoulder_hip_follow_px.arm_upper_L=3.075/3.857` 超内部 1.0 门限（旧取舍的代价）。
- 证据目录：`docs/audit/evidence/20261216-layering-rerun/`（`layer_identity.json`、
  `recon_players.json`、`recon_formula_diagnosis.json`、`rig_rebuild.json`、
  `acceptance_ai.json`、`acceptance_syn.json`、`browser_regression.json`、
  `pipeline_rerun.log`、两张页面截图）。
- 未提交、未推送。

## 2026-12-16 · 肩/肘枢轴重解（`shoulder_hip_follow_px` 3.075 → 0.0）

### 1. 根因

`derive_layout` 每侧只取**一个**代表层包围盒定肩点；AI 素材左臂上举、右臂平伸，
两侧手臂层的高度/朝向完全不同，肩点就偏出网格 136px（`arm_upper_L` 枢轴
`[704, 380]`，而它的绑定网格在 `x 536~568`）。上一轮不移动枢轴、只把
`rotation_center` 夹进网格，于是**枢轴与转轴分离**：手臂一转，枢轴点绕转轴画弧，
相对 chest 锚点的距离变化 3.075（idle）/3.857（dance）px。

### 2. 改法（`tools/visual_rig.py`，三处）

1. `solve_arm_joints()`：按像素几何重解，**枢轴与转轴写成同一个点**。
   - 肩 = 该侧手臂链（上臂 + 前臂全部绑定层）掩码里**离胸枢轴最近**的那片像素中心。
     用"离胸枢轴最近"而不是"离躯干掩码最近"：手臂画在身体上时整段都与躯干重叠
     （实测合成素材接触区 2560px），取最近点中心会把肩点沿手臂拉低 88px。
   - 肘 = 前臂层掩码里**离上臂掩码最近**的那片像素中心；两段间距 >40px 视为没接上
     （AI 上臂只剩断续残段），不动肘。
   - 门控：枢轴离手臂网格 ≤12px 就不动（合成素材 3.0/2.0px，走 `kept`）。
2. `_limb_split_frame()`：跨关节的整块手臂层改成**沿主轴中位点、垂直于走向**切。
   旧的水平切在平举/斜伸的手臂上是顺长度切（AI 右臂被切成上下两片），接缝沿整条
   手臂延伸，肘缝实测 1.651px。腿仍按水平线切（竖直的腿两者等价，少一片回归面）。
3. `_recompute_layer_weights()`：枢轴改完按新锚点重算每层权重（与 `_layer_entry`
   同一套反距离 + 幂次锐化）。

### 3. 枢轴前后

| 骨骼 | 前 | 后（= rotation_center） | 依据 |
|---|---|---|---|
| AI `arm_upper_L` | [704.0, 380.0] | **[533.71, 651.29]** | 手臂链离胸枢轴 103.6px 的最近端 |
| AI `arm_forearm_L` | [704.0, 557.0] | **[714.9, 681.7]** | 前臂贴上臂处（间距 1.0px） |
| AI `arm_upper_R` | [153.5, 607.0] | **[293.57, 639.21]** | 手臂链离胸枢轴 159.4px 的最近端 |
| AI `arm_forearm_R` | [153.5, 670.5] | **[174.87, 685.56]** | 前臂贴上臂处（间距 1.0px） |
| 合成 上臂/前臂 | 原值 | **不动（kept）** | 枢轴离网格 3.0/2.0px，本来就对 |

### 4. 指标

| 指标 | 前 | 后 |
|---|---|---|
| `shoulder_hip_follow_px.arm_upper_L`（idle） | **3.075** | **0.0** |
| 同上（dance） | **3.857** | **0.0** |
| AI 裂缝 idle | 0.942 | **0.868**（目标 ≤0.942） |
| AI 裂缝 dance | 1.253 | **0.967**（目标 ≤1.253） |
| AI 肘缝 idle / dance | 0.939 / 1.253 | **0.125 / 0.139** |
| 合成 裂缝 idle / dance | 0.663 / 0.918 | **0.663 / 0.918**（代码路径未触发） |
| `evaluate_deformation.passed`（两素材 idle/dance） | AI false | **全部 true** |

拆层一致性 `split_identity.identical=true`（xor 0px）、coverage 1.0、未绑定 0、
权重行和 [1.0, 1.0]、零权重顶点 0、新增透明 0px、抖动 ≤0.073px 均保持。

### 5. 回归

| 指标 | 合成 :8777 | AI :8778 |
|---|---|---|
| max RGB / alpha diff、coverage、未绑定 | 0 / 0、1.000000、0 | 0 / 0、1.000000、0 |
| 13 项验收 | **PASS 13 / FAIL 0** | **PASS 13 / FAIL 0** |
| FPS / p95 / 卡顿 | 59.84 / 16.8ms / 0% | 57.69 / 16.8ms / 2.2% |
| 眨眼 8s / 循环回绕 | 3 / 0.0966px | 4 / 0.0978px |
| 控制台 | 0 error | 0 error |

证据：`docs/audit/evidence/20261216-arm-pivot/`（`shoulder_pivot.json`、
`rig_rebuild.json`、`recon_players.json`、`acceptance_ai.json`、`acceptance_syn.json`、
`browser_regression.json`、两张页面截图）。

### 6. 等级

- **A**：跟随误差 0.0（≤1.0）、AI idle/dance 裂缝 0.868/0.967（均低于原值）、
  13 项验收 PASS、两页 FPS ≥55、控制台 0 error，均有本轮实测证据。
- **B**：AI 页 57.69fps 比上一轮 59.84 低 2fps（画布 900×1600、33 层逐三角形贴图），
  卡顿 2.2%，均在阈值内。
- 未改任何阈值、未提交、未推送。

## 2026-12-16 · AI v2 十秒竖屏视频（1080×1920 / 30fps / H.264）

用 `output/visual_test_gen_20261215` 的 AI v2 立绘与 15 骨 rig 出 10.00s 竖屏视频：
0–2s 待机、2–4s 挥手、4–10s 跳舞，全程按固定时刻眨眼（含一次连眨）。本轮没有重新
生成任何素材，`rig.json`、分层、权重、13 项验收判定集都没改。

### 1. 播放器新增 `?video=1` 录制模式

`tools/visual_player/player.js`：隐藏 UI、画布固定 1080×1920（模型 900×1600 等比
0.96 缩放居中，四周留 29–30px 安全边）、**不走 rAF**，暴露
`window.__video.renderFrame(i)` 按帧号求值；背景换成浅色三段渐变。时间与眨眼都只依赖
帧号：`0-2s idle`、`4s` 起按容器的 `switch_fade_s` 在参数层交叉淡入 `dance`；眨眼时刻
表 0.55 / 2.30 / 2.78 / 5.10 / 7.20 / 9.15s（2.30/2.78 为 0.47s 间隔的连眨），闭合曲线
沿用 70/100/60ms 三段。同一帧号重复渲染逐像素一致（无 `Math.random()`、无
`performance.now()`）。

挥手是**视频专用骨骼通道叠加**，不动参数表里 `ParamArmL` 的 ±6° 夹取（否则会改到既有
动作与验收）：上臂绕肩 −74°（2.00–2.35s 余弦缓入、2.35–3.55s 保持、3.55–3.95s 原路
放下），前臂绕肘 ±16°、周期 0.48s，摆动窗口 1.2s = **2.5 个周期**，手腕随前臂层一起
摆，头随挥手侧偏 2°。注：这版 rig 的 `arm_upper_L` 枢轴 x=533 > 中线，是画面右侧手臂。

### 2. 逐帧渲染与编码

新增 `tools/render_video.py`：起独立无头 Chrome（`/opt/google/chrome/chrome
--headless=new`，独立 profile，不抢桌面 9222）→ CDP 禁缓存加载 `?video=1` → 逐帧
`renderFrame(i)` 后取 `canvas.toDataURL('image/png')` 写盘（不经窗口截图，不受窗口
大小/缩放影响）→ ffmpeg `libx264 -preset slow -crf 16 -pix_fmt yuv420p -profile:v high
-movflags +faststart`。`--webm` 再跑一遍透明帧编 VP9（`yuva420p`，`-auto-alt-ref 0`）。

产物（`output/video/`）：

| 文件 | 大小 | SHA-256 | 说明 |
| --- | --- | --- | --- |
| `pygmalion_ai_v2_10s_1080x1920.mp4` | 2,410,217 B | `10c5ebaf…afb1b7` | H.264 High / yuv420p / 300 帧 / 10.000s / moov 偏移 40 |
| `…_alpha.webm` | 4,281,895 B | `279296fd…ecf31c` | VP9 `alpha_mode=1`，300 帧透明 |
| `…_contact_sheet.png` | 485,403 B | `f671b8ff…6752bb` | 12 帧联系表（4×3） |

### 3. 验收（本轮实测）

- 帧：Chrome 内 300 张源帧 md5 全不同、相邻重复 0；解码 MP4 回读 300 帧，与各自源帧
  平均差 1.205（yuv420 色度抽样所致），抽 6 帧交叉比对均与自己那张最接近 → 无丢帧、
  无错帧、无重复帧。
- 时长/格式：`ffprobe` 300 帧、10.000s、1080×1920、yuv420p、`moov` 在 `mdat` 前。
- 眨眼：6 次，时长 233/200/233/200/200/233ms，起始 0.567/2.333/2.800/5.133/7.233/
  9.167s（2.333→2.800 为连眨）。
- 挥手：2.35–3.55s 共 40 帧，上臂 −75.09～−76.00°（60–80° 区间内），前臂 −18.33～
  +15.34°（相对待机基线 ±16°，2.5 个周期，周期 0.48s）。
- 跳舞：4–10s 前景质心横移 16.44px；逐帧运动能量是待机段的 2 倍（`motion_energy.json`）。
- 出画：透明帧 alpha 包围盒逐帧统计，余量 左 30 / 右 29 / 上 338 / 下 195px。
- 控制台：视频页与两个直播间 0 error、0 log error。
- 形变（重跑核对）：AI idle 0.868px、dance 0.967px，coverage 1.0、未绑定 0 —— 与上一
  轮完全一致。挥手是**新增姿态、不在 13 项验收判定集内**：肩缝 14.61px、肘缝 10.58px，
  但 `new_transparent=0`（没有透背景的洞），截图里袖口仍盖住肩部；这是 74° 抬臂下 LBS
  的固有限制，要压进 2px 得重绑袖口/衬衫侧边权重（会动到既有验收），本轮未做。
- 两页非录制模式回归：FPS 59.84（合成）/ 56.84（AI），p95 16.8 / 33.3ms，回绕步长
  0.098px，控制台 0 报错。

### 4. 顺手修掉的渲染缺陷（两页共用，非录制模式同样生效）

1. **四边形 3 点仿射盖不满第 4 个角**：LBS 把格子拉成梯形后，`(s00,s10,s01)` 定出的
   仿射映射不到 `d11`，那块拿不到纹理，1080 下表现为手臂上一串 1px 白缝、头发上楔形
   缺口。改为按格子对角线中点偏差判断，歪斜的格子退回两个三角形各画一次。
2. **裁剪外扩单位错**：从"0.6 模型像素"改成"1 设备像素"（`seamGrow()`），否则
   `renderScale=1.2` 时缝宽会被放大成可见细线。
3. **眨眼在这套素材上闭不上**：`ParamEyeClose.patch=false`，眼白/虹膜/睫毛全烘焙在
   `face` 层，原来"压缩 `eyes_*` 眼层"只是把几块高光压扁，1080 下是一层玻璃眼。改为
   派生一张"闭眼脸层"（逐列从刘海下沿起把眼睛擦成脸层自己的皮肤色、保留发丝），按
   闭合度从眼睛上沿往下盖，并用眼框里采到的墨色画眼睑弧线。合成素材走 `patch=true`
   的原遮罩分支，未受影响。

### 5. 已知限制

- 眨眼时刘海发梢处偶有 2–3px 皮肤小斑（发丝与眼睛同在 `face` 层，擦除边界不可能完全
  贴着发丝走），只出现在每次眨眼的前 1–2 帧。
- 录制模式的 0.96 缩进按"模型画布 900×1600 → 1080×1920"算安全边，换别的画布比例要
  重新算。
- 跳舞段用的是 rig 既有 `dance` 预设（横移 ±7px、躯干 0.5°、腿 ±3.3°、臂 ±2.5°）；
  想要更大动作需要改动作曲线并重跑验收。

### 6. 等级

- **A**：`?video=1` 固定时间线、300 帧逐帧渲染、H.264/yuv420p/faststart、透明 WebM、
  逐帧回读无丢/重帧、眨眼 6 次（含连眨）、挥手 74° + 前臂 2.5 周期、人物不出画、
  控制台 0 error，均有本轮实测数据与截图。
- **B**：挥手姿态肩缝 14.61px 超出 2px 门限（新增姿态，见上）；眨眼发梢小斑。
- 未改阈值、未提交、未推送。

证据：`docs/audit/evidence/20261216-video/`（`render_report.json`、`verify.json`、
`bounds.json`、`motion_energy.json`、`deformation_ai_idle.json`、`deformation_ai_dance.json`、
`deformation_wave_peak.json`、`strip_blink.png`、`strip_wave.png`、`strip_dance.png`、
`keyframe_idle/wave/dance.png`）。

## 2026-12-17 · 眨眼重做（真眼睑闭合 + 自然时序）与十秒视频重渲染

### 1. 素材与环境恢复（先说清前提）

本轮开始时 `output/`（gitignore）已被清空，AI v2 立绘、30 张分层 PNG 和旧 MP4 全部丢失。
从共享盘验收输入冻结副本恢复，未重新生成任何角色素材：

- `original.png` sha256 `daec6bbf…66ad04`、`transparent.png` `2125a999…b81688`，
  与 2026-12-16 验收记录一致；复制到 `output/visual_test_gen_20261215/` 并手写
  `assets_meta.json`（`source` 指向共享盘 original.png，canvas [900,1600]）。
- `tools/visual_test_pipeline.py --out output/visual_test_gen_20261215` 重建 15 骨 / 30 层 /
  player，流水线自检 **crack idle 0.868px**，与 2026-12-16 基线逐位相同。
- 合成素材同流程产出 `output/visual_test_20261215`（600×900，`ParamEyeClose.patch=true`）。
- 两个 player 目录手动同步 `tools/visual_player/player.{js,css}` + `index.html`
  （之前合成目录的 player.js 比 AI 目录旧 1 个版本，本轮已对齐）。

### 2. 真正的眼睑闭合（`player.js`）

旧实现有两条互不相干的路径：AI 素材靠 `ParamEyeClose.scale=-0.88 mode=geometry` 压眼层
再擦除，闭眼只剩一条细缝；合成素材用皮肤色块遮罩，闭眼后残留眼线与描边。本轮改成
**同一套"眼睑补丁"**，素材只在"掩膜怎么来"上分流：

1. `eyeClusters()`（L647）：把 `ParamEyeClose.layers` 的眼层框按 x 分左右两簇取并集，
   **跳过 `/^tear/`**（泪阜在下、眼白在上，混进来会把补丁定位到眼睛下方）。
2. `eyeComposite()`（L684）：face + 眼层画进 pad 画布，得到逐像素的眼区合成图。
3. `apertureMask()`（L720）：
   - AI（`patch=false`）：用结构先验——眼睛在眼框下半部（`yFrom = 0.42h`），取与皮肤
     曼哈顿距离 >45 的像素；再 5×5 闭运算补眼白/虹膜之间的深色缝、取最大连通块、外扩
     1px。**不**按"偏蓝深色=发丝"排除（虹膜本身就是藏蓝，排掉会留空心眼圈）。
   - 合成（`patch=true`）：逐列自下而上取**最低一段**眼白/虹膜，上下吃紧邻睫毛；
     本轮补一步"沿非皮肤像素做 8 邻域连通扩张"，把墨线描边连同抗锯齿并进掩膜。
     合成素材**跳过** 5×5 闭运算——腐蚀会把 1~2px 描边整条削掉（这正是"眼周淡描边"
     的来源）。
4. 填充色：逐列取掩膜外最近的"上方皮肤"和"下方皮肤"按纵向距离插值（单一肤色会在
   渐变脸上留可见方块，最近邻会被上方浅色带跑）。
5. `rasterEyelid()`（L1129）：`closed = t0 + span·(0.70 − 0.04·sin(πx/w))`，
   `lidY = t0+(closed−t0)c`、`botY = b0−(b0−closed)c`，`alpha = min(1, cover+0.5)`；
   上睑阴影 0.24、下睑 0.12；睫毛带厚 `max(1, 0.13·span)`、随 c 加深。
6. `drawEyelids()`（L1234）：在**最后一只眼层之后、刘海/眉毛之前**画（锚点
   `eyePatchAnchor()` L599），四边形外扩 1px 吃掉边缘抗锯齿。

本轮修掉的伪影（均为实测定位，不是猜测）：泪层混入眼簇 → 补丁落到眼下方；外扩 2px →
眉毛整条被盖；掩膜裁到 pad 边 → 眼角 1px 竖黑边；"整片挖掉 hair 层" → 全挖时左眼掩膜
消失（已撤回）；BFS 填色 → 补丁比周围亮 15 单位（改上下插值）；合成闭运算腐蚀 →
描边残留。

### 3. 时序（L164）

`BLINK = { closeMs: 85, holdMs: 70, openMs: 135 }`（合计 **290ms**，落在 230–300ms），
三段都用 `easeInOut()`（正弦缓入缓出，两端斜率为 0，非分段线性）；间隔 3–5s 随机、
25% 概率补一次 0.3–0.8s 连眨；`blinkClosure()`（实时）与 `videoBlink()`（录制，固定时刻表）
共用同一条曲线。

### 4. 验收读数

| 指标 | AI v2 | 合成 |
|---|---|---|
| 全闭帧眼白近白像素（内缩 2px，冷白口径） | **0 / 0** | **0 / 0** |
| 全闭帧虹膜像素（随眨眼变化区内） | 1 / 0（1px 眼线） | **0 / 0** |
| 全闭帧暖白像素（额头皮肤高光，与睁眼帧逐字节相同） | 2 / 3 | 0 / 0 |
| 眼矩形外变化像素 / 最大色差 | **0 / 0** | **0 / 0** |
| 半闭帧仍有眼白（冷白） | 35 / 66 | 445 / 433 |
| 裂缝 idle / dance | **0.868 / 0.967**（重测，等于基准） | 0.663 / 0.918（代码路径未触发） |
| 13 项验收 | **PASS 13 / FAIL 0**（fps 50.34，p95 33.4ms） | **PASS 13 / FAIL 0**（fps 60.00，p95 16.8ms） |
| 实时页 8s 平均 FPS / 控制台 | 56.83 / 0 error | 60.00 / 0 error |

5 帧条带（睁→半闭→全闭→半闭→睁）与改造前同位置帧的对比见
`blink_compare.png` / `blink_strip.png`；合成素材见 `blink_strip_syn.png`。
13 项验收用质量侧独立工具 `layering_rig_acceptance.patched.py` + 两套素材各自的
`acceptance_config.json`，输入由 `tools/export_acceptance_inputs.py` 从本轮 rig 只读导出；
fps 用真实浏览器 rAF 帧时间（`fps.json`）。

### 5. 十秒视频重渲染

同一条 0–2s 待机+眨眼 / 2–4s 挥手 / 4–10s 跳舞时间线，用最终代码重出：

- MP4：h264 High / 1080×1920 / yuv420p / 30-1 / **300 帧 / 10.000s / 2,407,471 B**，
  `moov` 偏移 36（faststart）；300 个源帧 md5 **唯一 300、相邻重复 0**。
- WebM：vp9 / yuva420p / 300 帧 / 10.000s / 4,276,061 B。
- 眨眼 6 次：0.567、2.333、2.800、5.133、7.233、9.167s，closure 峰值 1，
  含 2.333→2.800 的连眨。
- 联系表 `output/video/pygmalion_ai_v2_10s_1080x1920_contact_sheet.png`。

复现：

```
/tmp/venv-l2d/bin/python tools/render_video.py \
  --report docs/audit/evidence/20261217-eyelid/render_report.json --webm
```

### 6. 已知限制

- AI 全闭帧未内缩的整个眼矩形里仍有 `iris_px=313`，逐点定位是矩形左边缘的**发丝**
  （藏蓝 (32,49,93)），不是眼白/虹膜；内缩 2px 后剩 91，其中 90 个同样是不随眨眼
  变化的发丝，真正随补丁被遮住的只有 1px 眼线。统计口径已按"是否随眨眼变化"分开。
- 合成素材半闭帧下眼睑边缘有 1px 浅灰过渡（补丁边缘 0.5 alpha 与下眼线混合），全闭时为 0。
- 合成素材全闭帧仍能看到眉毛（`eyebrow_R` 下缘压在眼顶）和刘海发丝：它们是画在补丁
  之上的独立层，符合"不改动眉毛和头发"的要求，但观感上是一条线与一道发丝。
- AI 闭眼补丁上沿比下颌略浅（上下插值是逐列线性，额头本来更亮）。

### 7. 等级

- **A**：眼睑补丁派生、时序、掩膜双路径、伪影清理、5 帧条带、闭眼读数、两套 13/13、
  裂缝 0.868/0.967、视频 300 帧规格，均有本轮实测证据。
- **B**：合成半闭帧下睑边缘 1px 浅灰过渡；AI 补丁上沿明度略高于下颌（观感项，未达缺陷）。
- 未改阈值、未动 `rig.json`/分层/权重/13 项判定集、未重新生成素材；未提交、未推送。

证据：`docs/audit/evidence/20261217-eyelid/`（`render_report.json`、`verify.json`、
`verify_syn.json`、`acceptance_ai.json`、`acceptance_syn.json`、`crack_idle.json`、
`crack_dance.json`、`realtime.json`、`blink_compare.png`、`blink_strip.png`、
`blink_strip_syn.png`）。

## 2026-12-18 · 挥手与转头（尺子修正 + 肘部权重带 + 转头动作 + 十秒视频）

### 0. 先修尺子：旧读数 14.61px 里大部分是假的

两个真 bug 在 `SeamRuler`（`tools/visual_rig.py`），**同一套旧 rig** 重测即可复现：

1. **三角形插值权重写反**：`u<v` 分支把 i2/i3 的权重取成 `(v-u, u)`，应为 `(u, v-u)`。
   75° 抬臂时肘部实测 "8px 开缝"全部来自这个假读数。
2. **接缝取层只看"最上层"**：手臂盖住衬衫时两侧都按手臂网格插值，肩缝恒为 0；
   改为**按骨骼各取自己那一层**（`bone_pixel_layer`），并给 seam 记 `parent_bone`/`child_bone`。

修正后同一份基线 rig（`/tmp/base`，旧代码）L75° 肩缝 **14.27→4.23px**、肘缝 **9.57→1.92px**。
也就是说"目标 ≤2px"在真实几何上等价于"从 4.23 继续往下压"，而不是从 14.61 往下压。

### 1. 碎片剥离（肩缝 14.27px 的另一个成因）

`hand_l_upper` 层里混了 **7 块发丝碎片**（68–125px，x≈533–561、y 380–718），
抬臂时整片跟着手臂飞走。新增 `split_stray_components`：离主体 ≥0.8 格、面积 <8%
的碎片从肢体层剥出，贴头发（head 掩码膨胀 12px）的归 `head`、否则归最近层骨骼；
碎片**不单独成层**而是并回同骨骼宿主层，取像素用 `transparent.png` 合成图
（原先误用循环里被覆盖的 `image` 变量，导致 PNG 全透明、xor 321px）。
结果：`hand_l_upper` box 从 `[524,380,723,721]` 收到 `[599,597,723,700]`，
拆层一致性 **xor 0px**。

### 2. 肘部矫正权重带（`CORRECTION_BAND_PX = 44`）

接缝两侧共用一个几何权重场，带内 `t = 0.5 + sign·d/band` 线性混合，缝上各半、带外不碰。
**肩窝刻意不做权重带**：把手臂近缝段拌到胸/肩骨上，45°/75° 条带能直接看到上臂波浪边
（实测把肩缝压到 0.6–1.5px 的同时上臂变成橡皮管），已在 docstring 记录原因。

### 3. 挥手前后对比（`probe_arm_pose.py`，同一把尺子）

| 姿态（L 侧） | 肩缝 前→后 | 肘缝 前→后 | 腋下开口 前→后 | 腋下拉伸 前→后 |
| --- | --- | --- | --- | --- |
| 0° | 0 → 0 | 0 → 0 | 0 → 0 | 0 → 0 |
| 45° | 3.139 → **2.236** | 0.671 → **0.0** | 0.870 → 1.232 | 1.619 → **1.288** |
| 45°（前臂 +16°） | 3.139 → 2.658 | 0.656 → 2.611 | 0.936 → 1.154 | 2.282 → 1.432 |
| 75° | 4.228 → **4.396** | 1.921 → **0.0** | 2.092 → 2.102 | 2.950 → **2.117** |
| 75°（前臂 +16°） | 4.228 → 4.727 | 2.011 → **1.235** | 2.557 → 2.328 | 3.740 → 2.449 |
| 75°（前臂 −16°） | 4.228 → 4.152 | 1.783 → **0.721** | 1.459 → 1.756 | 2.130 → 1.763 |

R 侧 75°：肩缝 2.646 → 2.696、肘缝 0.0 → 0.0。
条带：`wave_pose_strip_ai.png`（行=前后，列=0/45/75°，两行钉在同一模型窗口）。

### 4. 转头（`turn_left` / `turn_right` 的 2D 近似）

2D 里整头横移 22°≈30px 会把颈缝直接撕开（实测 30px 级），所以改用
**绕颈点滚转 0.30°/deg + 五官横向偏移 0.80px/deg**：

- 头部偏航 ±22°（要求 20–25°），颈部反向 35%、胸部跟随 10%，头骨补回净滚转；
- 发层滞后 0.10s（按 `yaw(t-lag)-yaw(t)` 折算成像素平移）、眼层领先 2 帧；
- 回正末尾各补一次眨眼（视频时间线 5.40s / 6.67s）。

读数（`turn_pose_ai.json`，左右各一遍）：

| 偏航 | 颈缝 | 胸缝 | 五官脱脸 | 发际覆盖 | 内部空洞 |
| --- | --- | --- | --- | --- | --- |
| −22° | **0.075px** | 0.0 | **0px** | 0.808（与静止一致，Δ0） | **0px** |
| 0° | 0.0 | 0.0 | 0px | 0.808 | 0px |
| +22° | **0.116px** | 0.0 | **0px** | 0.808 | **0px** |

合成素材（600×900）颈缝 0.312/0.309px、脱脸 0、空洞 511/495px——空洞在**静止帧就有 518px**，
是该素材自身的透明缝隙，不随转头变化（如实记录，不计入本轮回归）。

### 5. 十秒视频（`?video=1`）

`segments = blink[0,1.5] / wave[1.5,4] / turn[4,6.5] / dance[6.5,10]`，300 帧。
逐帧读数（`video_render_report.json`）：挥手段上臂 **|76°|**、前臂 **|18.2°|**、
2.5 个摆动周期；转头段偏航 **−22…+22°**；眨眼覆盖四个分段，回正两次各眨一次。

- MP4：h264 High(L5.0) / 1080×1920 / yuv420p / 30-1 / 300 帧 / **10.000s / 2,260,058B**，
  300 个源帧 md5 **唯一 300、相邻重复 0**，控制台 **0 error**。
- 透明 WebM：vp9 / yuva420p / 300 帧 / 3,987,652B。

### 6. 渲染层修正：前臂上的 1px 透白竖线

拼格子时 `drawImage` 只画 `floor/ceil` 收出的源矩形，格边界落在设备像素中间
（如 783.44），两侧各只有约 56% 覆盖 → alpha≈202 的浅色竖线（x=783/819/868 三列
贯穿上百行）。把裁剪多边形沿质心径向放大时**边界中点只扩到 grow·cosθ**，
SEAM 从 1 加到 20 都不变。修正：`cellSourceRect()` 给源矩形四周各留 1px，
`offsetPolygon()` 改成按**边法向斜接外扩**。修完这三列 alpha 回到 255。

### 7. 回归结果

- 13 项验收：AI **13/13 PASS**、合成 **13/13 PASS**（`acceptance_ai.json` / `acceptance_synth.json`）。
- FPS：AI **59.22**（p95 16.70ms）、合成 **59.84**，控制台 0 error。
- idle 裂缝（同一套评估代码）：基线 max **0.573**（shoulder_L）→ 现在 max **0.987**（shoulder_L），
  仍在阈值 2.0 内；neck 0.123→0.054 变好，elbow_L 0.05→0.433、elbow_R 0.063→0.272
  是肘部权重带的代价。胯/膝逐位不变。
- 拆层一致性 xor **0px**、新增透明 **0px**、权重行和 [1.0,1.0]、零权重顶点 0。

### 8. 未达标与已知缺口（不掩盖）

- **肩缝 ≤2px 未达成**：L75° 4.396px、R75° 2.696px；45° 已到 2.236/1.699。
  本素材的衬衫是**一整层**（袖子和躯干同一网格），要让袖口跟着手臂走就得把袖口那一圈
  顶点拌到手臂骨；实测带 46px 时缝 11.4px、带 132px 时缝 3.5px 但衬衫被拽出明显鼓包
  （条带可直接看到）。真正的解法是把袖子拆成独立层绑到手臂，属分层改动，本轮未做。
- **手臂在 45°/75° 有轻微波浪**：这是"袖口跟着手臂"那部分权重在衬衫上造成的剪切，
  与肩缝读数是一对矛盾；本轮选了"缝不高于基线"的一侧（+0.17px），没有选"手臂更直、
  缝 27px"的一侧（该配置已实测并回退）。
- 合成素材 75° 肩缝 14.196 → 50.27px（同一把尺子）。它的手臂几乎整条藏在头发后面，
  袖口带/碎片剥离改变了接缝采样像素对；**未做修复**，如实登记为 C 级缺口。
- idle 肩缝比基线高 0.414px（0.573→0.987），未回退到基线水平。

### 9. 等级

- **A**：尺子两处修正（同一 rig 可复现 14.27→4.23）、碎片剥离（xor 0）、肘部权重带
  （肘缝 1.921→0）、转头三个指标（颈缝 ≤0.12px、脱脸 0、空洞 0，左右各一遍）、
  十秒时间线与视频规格、渲染层 1px 竖线修复、两套 13/13、FPS ≥55、0 error。
- **C**：肩缝 ≤2px（4.396/2.696）、手臂轻微波浪、合成素材 75° 肩缝 50.27px、
  idle 肩缝 +0.414px。
- **D**：袖子独立成层（唯一能让肩缝真正 ≤2px 的改法），未做。

### 10. 复现

```
/tmp/venv-l2d/bin/python tools/visual_test_pipeline.py --out output/visual_test_gen_20261215 --skip-layers
/tmp/venv-l2d/bin/python tools/probe_arm_pose.py --player-dir output/visual_test_gen_20261215/player \
    --angles 0,45,75 --swing 16 --sides L,R --out <json>
/tmp/venv-l2d/bin/python tools/probe_turn_pose.py --player-dir output/visual_test_gen_20261215/player --out <json>
/tmp/venv-l2d/bin/python tools/pose_strip.py --mode wave --before /tmp/base/output/visual_test_gen_20261215/player \
    --after output/visual_test_gen_20261215/player --side L --anchor 600.18,638.24 --cut 240 --out <png>
/tmp/venv-l2d/bin/python tools/render_video.py --report docs/audit/evidence/20261218-wave-turn/video_render_report.json --webm
```

证据：`docs/audit/evidence/20261218-wave-turn/`（`arm_pose_before_ai*.json`、`arm_pose_after_ai.json`、
`arm_pose_before_synth*.json`、`arm_pose_after_synth.json`、`turn_pose_ai.json`、`turn_pose_synth.json`、
`wave_pose_strip_ai.png`、`turn_pose_strip_ai.png`、`turn_pose_strip_synth.png`、
`acceptance_ai.json`、`acceptance_synth.json`、`video_render_report.json`）。未提交、未推送。

## 2026-12-19 · 袖子拆层：挥手肩缝 ≤2px、肘缝 ≤1.5px、腋下拉伸 ≤2px

目标：把 AI 立绘的袖子从衬衫/躯干同层拆成独立层，绑到 `arm_upper_L/R`（复用既有
15 骨，**未新增**肩辅助骨）；合成素材 75° 肩缝 50.27px 先判性质再决定修/启用范围。

### 1. 拆层与清单（30→32 层，拆层合成 max diff 0）

`tools/visual_rig.py` 新增 `detect_shirt_sleeves` / `split_shirt_sleeves`，在
`visual_test_pipeline.py` 的 `build_rig` 之前执行，仅对**没有独立手臂层**的素材
（AI 立绘：`clothes_top` 同时画了躯干+两只短袖）启用；合成素材有 `arm_upper_*`/
`arm_lower_*` 独立层，检测直接跳过（`applied=False, reason=素材已有独立手臂层`）。

- 袖窿切割：由手臂皮肤主连通域 PCA 主轴 ∩ 腋下透明缺口顶点求解剖肩点；袖山外轮廓
  拐点 `Q_top` 到腋下透明缺口顶点 `Q_armpit` 连线切分（只做像素分区，RGB/alpha 逐位不变）。
  - L（画面右）：`Q_top=(562,550)`、`Q_armpit=(539,646)`，袖面积 6145px
  - R（画面左）：`Q_top=(333,552)`、`Q_armpit=(361,644)`，袖面积 6534px
  - 躯干保留 36796px；两只袖子互斥、并集 = 原 `clothes_top` 掩码
- 清单 `layers_self_split/layer_manifest.json`：`layers/draw_order` 30→32，在
  `clothes_top` 后插入 `clothes_top_L` / `clothes_top_R`（z=70，`provenance=split_from_clothes_top`，
  `role=sleeve`，附 `sleeve_geometry`）；`clothes_top` 更新 bbox `[333,528,562,728]`、
  pixel_count 36796，加 `split_children/split_note`；顶层新增
  `layer_changes={operation, before:30, after:32, added:[clothes_top_L, clothes_top_R], updated:[clothes_top]}`；
  `layer_provenance.json` / `layer_guide.json` 同步补条目（`layer_count` 更新）。
- 验证：拆分前后全部图层按层序 source-over 合成逐通道对比 **max diff 0、变化像素 0**；
  rig 侧 `split_identity xor 0px`（240309→240309）；rig 形变层 35→37。

### 2. 绑定与渲染修正

- **肩枢轴**：旧枢轴在可见手臂根部（袖口处）`(600.18,638.24)/(293.57,639.21)`；绕它
  转袖子会把袖窿甩开 ~80px。改为解剖肩点（手臂主轴 ∩ 竖直 x=Q_armpit.x）：
  `arm_upper_L=(539.0,610.32)`、`arm_upper_R=(361.0,611.89)`（`pivot_source=sleeve_armhole_arm_axis`）；
  `solve_arm_joints` 排除袖子层（否则袖子掩码会把肩点拉进衣服），解完再覆盖解剖肩点。
- **袖子网格**：顶点网格沿袖窿切线对齐（`cols=12/13, rows=2`，列距 8px，第一列正好落
  在缝上 s=0），`vertices` 为斜交平行四边形；Python `SeamRuler` 增加 `custom_grid`
  分支（三角形定位+重心插值位移），仅对袖子层生效，其它层读数与旧版一致。
- **袖子权重**：`w_arm(p)=smoothstep(s/40)`（s 为到袖窿切线的有符号距离）。缝上一列
  (s=0) 直接取**躯干层在投影点的权重**（截断到最大 3 根骨骼并重归一化，叠上手臂后
  单顶点影响数 ≤4 以满足验收），再渐变到 `arm_upper_{side}`。只取 chest 会在 idle
  呼吸/转头下留 2.1px 假缝；截断到 3 根后 idle 缝为 0.545px（<2px、PASS）。
- **躯干/其它非手臂层**：`apply_sleeve_rigging` 把所有非手臂层里跨层平滑借来的手臂
  权重清零并归一化（实测 `hair_back` 0.168、`clothes_bottom` 0.297、`frag_chest` 0.283
  会被 75° 抬臂拽出红块/拉歪头发；清零后裙摆红块消失、头发稳定）。
- **肘部权重场**：`apply_correction_bands` 从"到最近接触像素的无符号距离 + 按层加符号"
  改为**两层共享的沿臂轴线性场** `w_fore(p)=clamp(0.5+s/band,0,1)`（s=(p-elbow)·u_肩→肘，
  band=44×缩放）。线性函数在任意网格插值都精确，缝两侧相邻像素权重严格一致；整条
  上臂只跟上臂、前臂只跟前臂（带外夹到 0/1）。AI 肘缝 45°±16° 由 2.509/2.248 降到
  0.880/0.927；合成素材 R 肘缝 21.9→0.9~2.29。
- **权重行和**：`_quant` 按 6 位小数量化并用最大项配平到 1.000000（验收输入导出会再
  round 一次，长小数行曾出现 0.999999/1.000001 → `bone_weights` FAIL）；修后行和
  [1.0,1.0]、单顶点影响数 ≤4、`bone_weights` PASS。
- **播放器修复**（`tools/visual_player/player.js`）：
  - `cellSourceRect` 取全部 4 个角点（原只取前 3 个；斜交袖格第 4 个角被截掉，格边
    出现 1–2px 透明缝/灰线，实测 SEAM 加到 4 仍剩 207 个缺 α 像素）；
  - `drawLayer` 四个角各自取源坐标 `us/vs[k]`（斜交网格不能用 (u0,v0)-(u1,v1) 矩形
    对应，否则静止姿态就把袖子贴歪、袖口露灰楔）；
  - `capabilities.wave`：rig.json 增加能力声明 `{sleeve_split, wave, wave_note}`，
    AI 素材 `wave=true`，合成素材 `wave=false`；`videoChannels` 仅在
    `rig.capabilities.wave !== false` 时启用挥手段。
  - 下一步的挥手 75° 峰值帧（视频第 80 帧）与两侧条带已目视核对：袖口跟手臂、无白洞/灰块。

### 3. 挥手 0°/45°/75° 前后对比（`probe_arm_pose.py`，L=画面右出手臂）

| 姿态 | 肩缝 前→后 (px) | 肘缝 前→后 (px) | 腋下拉伸 前→后 (px) |
| --- | --- | --- | --- |
| 0° | 0 → 0 | 0 → 0 | 0 → 0 |
| L 45° | 2.405 → **0.526** | 0 → 0（前臂 ±16°：2.509/2.248 → **0.880/0.927**） | 1.261 → **0.545** |
| L 75° | 4.779 → **0.709** | 0 → 0（前臂 ±16°：0.905/1.081 → **0.643/0.582**） | 2.065 → **0.807** |
| R 45° | 1.698 → **0.515** | 0 → 0（±16°：1.274/1.310 → **0.543/0.767**） | 1.706 → **0.530** |
| R 75° | 2.695 → **0.703** | 0 → 0（±16°：0.682/0.275 → **0.235/0.626**） | 2.714 → **0.787** |

全部组合（含前臂 +16°/−16°）：肩缝 max **0.709**、肘缝 max **0.927**、腋下拉伸
max **0.807** → 三项均达标。条带：`wave_pose_strip_ai.png`（L 侧，前后 × 0/45/75）、
`wave_pose_strip_ai_R.png`（R 侧）。

### 4. 合成素材 75° 肩缝 50.27px：判定与处置

- **性质：真实可见开口，不是尺子采样问题。** 75° 透明渲染扫描（模型 x 330..440、y 375..545）
  逐行量到躯干与旋转后手臂之间存在背景/后发透明缺口，最大 **41.09px**（模型 y≈395 处，
  另在 y≈435–450 约 34px）；与尺子 50.27px 同量级。
- **根因**：合成素材是方块人偶，`clothes_top` 是纯躯干矩形，手臂本来就是独立矩形层
  （`arm_upper_l/arm_lower_l`），没有袖子可拆；绕肩点刚体旋转 75° 后手臂离开躯干侧缘，
  腋下楔形自然张开。50.27（现在 53.0）是该开口，不是连续表面被撕开。
- **尝试过的修法**：给躯干靠臂区域加手臂权重带（B=55px，8×10 网格重采样）后尺子肩缝
  50.27→**7.3px**，但渲染出白色躯干被拉成巨大三角翼（`synth_torso_blend_prototype.png` 原型目视），
  形变不可接受，**已回退**，未写入 rig。
- **本轮改进**：新肘部共享场让合成素材手臂变刚体（肘缝 21.9→0.9~2.29），条带可见手臂
  不再橡皮管弯折；肩部开口仍在（48–54px 区间）。
- **结论/明确启用范围**：wave 只对 AI 素材启用。已落到数据与代码：rig.json
  `capabilities={sleeve_split:true,wave:true}`（AI）vs `{false,false}`（合成），
  `player.js` 的 `videoChannels` 按 `capabilities.wave` 门控；`--side L` 条带见
  `wave_pose_strip_synth.png`。合成素材其余 13 项验收仍为 PASS。

### 5. 回头与视频回归

- 转头（`turn_pose_ai.json`）：偏航 −22/0/+22 → 颈缝 **0.075/0/0.106px**（≤1）、胸缝 0、
  脱脸 0、发际覆盖 0.808（Δ0）、内部空洞 0；合成素材颈缝 0.312/0/0.309px（其内部空洞
  518→511/495px 是静止帧已有的透明缝，仍如实记录）。
- 10s 视频重渲染（`docs/audit/evidence/20261219-sleeve-wave/video_render_report.json`）：
  时间线 blink 0–1.5s / wave 1.5–4s / turn 4–6.5s / dance 6.5–10s；逐帧读数：挥手
  上臂 **|76.0°|**、前臂 **|18.2°|**、**2.5 个周期**；转头偏航 **−22…+22°**；眨眼覆盖
  四段，回正两次各眨一次。
  - MP4：h264 / 1080×1920 / **300 帧 / 10.000s / 2,297,135B**，300 帧 md5 唯一、相邻
    重复 0；透明 WebM：vp9 / 300 帧 / 4,075,190B；控制台 **0 error / 0 log error**。
- idle 形变评估：裂缝 max **0.545px**（肩，PASS，阈值 2.0；上一版 0.356px，增量来自
  袖缝上一列只保留 top-3 躯干权重，为满足验收 max_influences≤4）、抖动 max 0.023px、
  新增透明 0px、权重行和 [1.0,1.0]、零权重顶点 0、拆层 XOR 0px。
- 13 项验收（patched acceptance）：AI **13/13 PASS**（FPS **57.738**，p95 16.8ms，
  0 error）；合成 **13/13 PASS**（FPS **60.003**）。FPS 均 ≥55。
- 合成素材 FPS 60.0、AI FPS 57.74（袖子网格 36 格+逐顶点源坐标带来 ~1.5fps 成本，仍
  高于 55 门限）。

### 6. 等级

- **A**：袖子拆层+清单变更（30→32 层、max diff 0、xor 0）；解剖肩点+共享梯度袖子
  权重+肘部共享线性场；AI 挥手三项全部达标（肩 0.709 / 肘 0.927 / 腋下 0.807）；躯干
  与其它层手臂残留清零；播放器三处渲染修正；10s 视频重渲染；两套 13/13 PASS、FPS≥55、
  0 error；合成素材 50.27 性质判定有像素级证据并写入能力门控。
- **B**：合成素材肘缝部分组合（R 45°−16° 2.291px）略高于 1.5px（非本次目标素材，不影响
  AI 结论，如实记录）。
- **C**：合成素材 75° 肩部开口 48–54px 仍存在（真实可见、无袖可拆；躯干权重带原型 7.3px
  但形变不可接受已回退）；idle 肩缝 0.356→0.545px（仍 PASS）。
- **D**：为合成素材合成"腋下补片/gusset"或重画带袖素材（未做，本轮以能力门控 wave 仅 AI）。

### 7. 复现

```
/tmp/venv-l2d/bin/python tools/visual_test_pipeline.py --out output/visual_test_gen_20261215 --skip-layers
/tmp/venv-l2d/bin/python tools/visual_test_pipeline.py --out output/visual_test_20261215 --skip-layers
/tmp/venv-l2d/bin/python tools/probe_arm_pose.py --player-dir output/visual_test_gen_20261215/player \
    --angles 0,45,75 --swing 16 --sides L,R --out docs/audit/evidence/20261219-sleeve-wave/arm_pose_after_ai.json
/tmp/venv-l2d/bin/python tools/pose_strip.py --mode wave --before /tmp/base_prev/output/visual_test_gen_20261215/player \
    --after output/visual_test_gen_20261215/player --side L --anchor 560,600 --cut 260 \
    --out docs/audit/evidence/20261219-sleeve-wave/wave_pose_strip_ai.png
/tmp/venv-l2d/bin/python tools/render_video.py --player-dir output/visual_test_gen_20261215/player \
    --report docs/audit/evidence/20261219-sleeve-wave/video_render_report.json --webm
```

证据目录：`docs/audit/evidence/20261219-sleeve-wave/`（arm_pose_before/after_ai|synth.json、
turn_pose_ai|synth.json、wave_pose_strip_ai(_R).png、wave_pose_strip_synth.png、
fps_ai|synth.json、acceptance_ai|synth.json、video_render_report.json）。未提交、未推送。

## 2026-12-23 · Pygmalion Studio 效果图对齐打磨（v6，未提交）

- **分支**：`feat/native-studio-polish`（基于 `origin/codex/native-studio-migration` @ `de82670`）
- **改动文件**：
  - `native/studio/src/ui_workspace.rs`：`1 创作与分层` 左侧图层树升级为 4 组可折叠 52 槽位分组树（头部与头发 / 面部与五官 / 身体与服装 / 其他与自定义），附带 `隐藏件` 标签与不透明度显示；修复顶栏 `项目` / `撤销` / `重做` 缺失字形。
  - `native/studio/src/rig.rs` + `native/studio/src/runtime_tools.rs` + `native/studio/src/theme.rs`：`2 绑定与网格` 右侧检查器新增可点击/拖拽的 **9 方向 Angle X/Y 参数面板**（`-30°..+30°` 并通过 `Tools::set_angle_xy` 同步至预览参数），视口工具栏新增 `网格线框` / `变形器` 开关与 `ACCENT_CYAN` 品牌色。
  - `native/studio/src/face_capture.rs`：`4 实时面捕` 中央分屏新增薄荷绿 `LOCAL ONLY · ZERO UPLOAD` 隐私锁徽章、FPS/延迟状态条、`A/I/U/E/O` 口型音素胶囊，以及开启联动后的底部 **10 态桌宠状态机联动条**（`idle..speak`）。
- **真实验证**：
  - `python3 scripts/check_native_redlines.py` → exit `0`（24 Rust files scanned, 0 forbidden binaries/patterns/non-loopback URLs, 4/4 consent gates verified, 0 production `.unwrap()` in 6 new P0 modules）。
  - `cargo test --locked --manifest-path native/studio/Cargo.toml` → exit `0`（`21 passed; 0 failed`，0 warnings）。
  - `cargo build --locked --release --manifest-path native/studio/Cargo.toml` → exit `0`（0 warnings）。
  - `git diff --check` → exit `0`。
  - Xvfb 1280×720 实机回读截图（`--open-psd demo_rle_native.psd`）：`v6_1280_create_layers.png`、`v6_1280_rig_9dir_timeline.png`、`v6_1280_face_pet_split.png` 均已回读确认无裁切、无缺字、布局与 3 张获批效果图一致。
- **当前等级**：UI/工作台结构与红线隔离（**A**）；实时摄像头/ONNX 面捕推理与透明穿透桌宠窗口（**D/C**，按阶段留待 P3/P4，界面已诚实标注待接入并保留门禁）。

## 2026-12-23 · P1（52 槽位自动分层闭环）+ P3（桌宠持久化、10 态交互舞台与口型同步）同步推进（未提交）

- **分支**：`feat/native-studio-polish`（基于 `origin/codex/native-studio-migration` @ `de82670`）
- **P1 改动（单张立绘 → 52 槽位分层 → RLE PSD 真实闭环）**：
  - 新增 `scripts/studio_segment_52.py`：本地桥接 `core/segment_engine/self_split.py`（`SelfSplitSegmenter`）+ `LayerComposer`（`orphan_assign=True`、`reorder_layers` 底→顶层序、`cutout_by_silhouette` 不透明背景自动去背、`REST_INVISIBLE_PARTS` + `eyelid_*` + `mouth_cavity` 默认隐藏），输出 `layers.json` + 各层 RGBA PNG + `summary.json`。
  - `native/studio/src/inference.rs`：将 `Segmentation::reopen` 内存预算对齐至 `PSD_IMPORT_BUDGET`（512 MiB），新增 `Segmentation::segment_52_python` 调用本机 52 槽位分层。
  - `native/studio/src/runtime_tools.rs`、`main.rs`、`ui_workspace.rs`：自动优先探测 `.venv-verify/bin/python` / `.venv/bin/python`；解锁 `自动分层 (52槽位)` 按钮（有 ONNX+ORT 走 ONNX，否则自动走本机 52 槽位分层）。
- **P3 改动（桌宠中心持久化 + 实时 10 态舞台 + 音素口型同步 + 宿主联动）**：
  - `native/studio/src/pet_center.rs`：
    - 桌宠名单原子持久化至 `workspace/pets/roster.json`（含 `model_path`、`state`、`topmost`、`click_through`、`tts_engine`、`volume`、`muted`、`show_subtitle`、`voice_name`），支持增删实例与并发配额拦截。
    - 新增交互式 **实时桌宠舞台**（支持拖拽 `drag` → 松手重力下落 `fall` → 落地 `idle`、点击抚摸 `stroke`、置顶/穿透状态标记、桌面字幕气泡）。
    - 新增 **音素口型同步引擎 (`LipSyncPlayer`)**：将朗读文本映射为 `A/I/U/E/O` 音素序列与平滑 `MouthOpen` 曲线；Edge-TTS 严格受 `consent.allow_network_tts` 门禁保护，本地无 Piper/VOICEVOX 二进制时诚实降级为静音字幕 + 口型同步预览。
  - `native/studio/src/runtime_tools.rs`：暴露 `launch_pet_for` / `stop_pet` / `is_pet_running` 供桌宠中心联动原生宿主进程。
- **真实产物与量化验证**：
  - `python3 scripts/check_native_redlines.py` → exit `0`（24 Rust files scanned, 0 forbidden binaries/patterns/non-loopback URLs, 4/4 consent gates verified, 0 production `.unwrap()` in 6 new P0 modules）。
  - `cargo test --locked --manifest-path native/studio/Cargo.toml` → exit `0`（**24 passed; 0 failed**，0 warnings；含 P3 新增 3 个单测：`pet_roster_persists_atomically_and_reloads`、`lip_sync_maps_text_to_visemes_and_mouth_envelope`、`drag_release_transitions_to_fall_and_lands_idle`）。
  - `cargo build --locked --release --manifest-path native/studio/Cargo.toml` → exit `0`（0 warnings）。
  - P1 真实端到端输入：`clean_live2d_demo_char_1797653846531.jpg`（`832×1248`）→ `scripts/studio_segment_52.py` 耗时 `12.865s`，产出 **38 层 RGBA PNG**（孤儿像素 `4897px → 剩余 0px`，100% 归属；命中 6 个隐藏件 `hair_back` / `hair_back_right` / `tear_left` / `tear_right` / `mouth_cavity` / `skirt_inner`）→ `pygmalion-native-studio --psd` 导出 **4.5 MB RLE PSD** → `--open-psd` 实机回读截图 `p1_p3_1280_seg52_psd.png` 验证脸/发/衣/裙合成与层序正确。
  - P3 实机截图回读：`p1_p3_1280_pet_center.png` 验证激活实例、字幕气泡、音素胶囊高亮与 `MouthOpen 72%` 实时驱动。
- **诚实评级与已知残留**：
  - P1 单张立绘 52 槽位自动分层 → RLE PSD 闭环：**B**（已在 832×1248 真实立绘上完成 38 层闭环与 PSD 回读；残留：大腿关节圆球补全略超出百褶裙下摆外缘，且尚未在 52 槽位合成/留出基准集上跑完量化 mIoU）。
  - P3 桌宠持久化、配额、10 态状态机舞台与离线口型同步：**A**（Linux 实机与 3 项单测通过）；Windows DWM 透明穿透/置顶/坐前台窗口上沿宿主与本地 Piper/VOICEVOX 音频二进制实播：**B/D**（代码与门禁已接入，待 Windows 目标机与本地 TTS 二进制实测）。

## 2026-12-23 P1 修复 + P2 2.5D 九轴实时预览 + P4 面捕参数驱动同步推进

- **改动文件**：
  - `scripts/studio_segment_52.py`：新增 `_trim_visible_spill` 自顶向下遮挡裁剪，清除原图轮廓外未被上层遮挡的关节补全外溢像素（保留被上层遮挡的隐藏补全）。
  - `native/studio/src/live_preview.rs`（新增）：纯 Rust 2.5D 网格形变与物理预览引擎（`LivePreview`、`Live2DParams`、`HairPhysics`、`deform_vertex`），支持 `AngleX/Y/Z` 九轴视差与曲面透视、`BodyAngleX/Z`、`Breath`、自动眨眼、眼球视线、`MouthOpen` 口型与前/后发弹簧摆物理，及可选网格线框/变形器控制框叠加。
  - `native/studio/src/rig.rs`：将 `LivePreview` 接入「2 绑定与网格」中央画布与右侧 9 方向参数面板，支持「演示」自动九轴循环、画布拖拽转头、Angle Z 与 MouthOpen 滑杆联动。
  - `native/studio/src/face_capture.rs` & `native/studio/src/main.rs`：将 `OneEuroFilter` 接入本地追踪循环（无摄像头硬件时明确降级为本地模拟流、零上传），右侧分屏实时渲染 2.5D 模型与参数进度条。
- **验证命令与结果**：
  - 52 槽位分层回测：`.venv-verify/bin/python scripts/studio_segment_52.py --image clean_live2d_demo_char_1797653846531.jpg --output .../scratch/p1_seg52_v2` → `exit=0`，38 层，耗时 `12.528s`，裁剪外溢 `4855 px`（裙摆两侧腿部关节外溢已消除）。
  - 红线检查：`python3 scripts/check_native_redlines.py` → `exit=0`（25 个 Rust 文件，4/4 同意门禁，0 生产 `.unwrap()`）。
  - 单元测试：`cargo test --locked --manifest-path native/studio/Cargo.toml` → `27 passed, 0 failed`（含 `neutral_pose_is_identity`、`angle_x_parallax_separates_front_and_back_hair`、`hair_physics_converges_after_impulse`）。
  - Release 构建：`cargo build --locked --release --manifest-path native/studio/Cargo.toml` → `exit=0`，0 warnings。
  - 真实 Xvfb 1280×720 录制与回读：导出 PSD `pygmalion-XDSCHi.psd` 并 `--open-psd` 打开，录制 24 帧九轴实时预览 GIF `p2_live_9axis_rig.gif` 及静态截图 `p2_1280_rig_live2d.png`、`p4_1280_face_live2d.png`。
- **证据等级**：
  - P1 分层外溢修复：**A**（已实测 38 层 + 4855px 外溢裁剪 + PSD 回读）。
  - P2 2.5D 九轴实时预览：**A**（本地纯 Rust 网格形变 + 物理 + 24 帧 Xvfb 实录；Cubism `.moc3` 仍诚实保持半自动 PSD+清单路线）。
  - P4 面捕参数驱动：**B**（One-Euro 本地平滑驱动与右侧实时 2.5D 预览已实测；真实摄像头/视频文件硬件解码待有设备环境接入）。

## 2026-12-27 统一 Rust 桌面工作台（M5）

- **分支与合并**：`feat/unified-rust-workbench` 从 `main` 创建；先快进合入 `origin/codex/studio-production-013`（`a85a603`），再无冲突合入 `origin/feat/native-studio-polish`（`6ab6cc3`，合并提交 `3554e28`）。旧 Web/Next.js 与 Tauri 壳源码保留。
- **改动文件**：
  - `native/studio/src/runtime.rs`、`api.rs`（新增）：Go 核心监管、端口/令牌/健康校验、统一认证客户端与 PNG data URL。
  - `native/studio/src/production.rs`、`remote_layers.rs`、`retouch.rs`、`checks.rs`（新增）：批量生产、AI 分层/依据、精细选区/局部补画、立绘/绑定检查。
  - `native/studio/src/main.rs`、`ui_workspace.rs`、`inference.rs`、`rig.rs`、`motion.rs`、`face_capture.rs`、`legacy_projects.rs`、`compatibility.rs`、`diagnostics.rs`、`generation.rs`：阶段/入口/检查/性能片段/校准/模型导入接入。
  - `desktop/studio-preview.iss`、`scripts/build_tauri_release.bat/.sh`、`scripts/build_desktop_bundle.py`、`.github/workflows/ci.yml`、`.github/workflows/tauri-build.yml`：默认壳切换为 `native/studio` 产出的 `pygmalion-studio.exe` + Inno Setup 6。
  - 文档：`README.md`、`docs/tech-spec.md`、`docs/NATIVE_STUDIO.md`、`docs/NATIVE_MIGRATION.md`、`docs/ROADMAP.md`、`CHANGELOG.md`、`docs/decisions/2026-12-27-unified-rust-workbench.md`。
- **验证命令与结果**：
  - `cargo test --locked --manifest-path native/studio/Cargo.toml` → exit `0`，**47 passed; 0 failed**。
  - `cargo build --locked --manifest-path native/studio/Cargo.toml` → exit `0`，0 warnings；产物 `native/studio/target/debug/pygmalion-studio`。
  - `cargo build --locked --release --manifest-path native/studio/Cargo.toml` → exit `0`（首次全量 5m59s，末次复跑 46.75s）；产物 `native/studio/target/release/pygmalion-studio`（`17,945,144 B`）。
  - `python3 scripts/check_native_redlines.py` → exit `0`，31 Rust files，0 forbidden patterns，4/4 consent gates，0 production `.unwrap()`。
  - `cd api && go build -trimpath -tags nomsgpack ./...` → exit `0`。
  - `cd api && go test ./services -run 'TestProduction(RealArtifactsAndRestart|ValidationRejectsUnsafeOptionsAndInput|FailedWorkCostsAndBoundedRetry|PauseCancelsOnlyCurrentStageAndPreservesCosts|RecoverInterruptedDoesNotInventMeasuredCost)|TestPromptedSegment|TestPatch' -count=1` → `ok live2d-api/services`。
  - Python 读取 `ci.yml` / `tauri-build.yml` 校验 YAML 语法通过；安装脚本/工作流静态确认默认引用 `native/studio/target/release/pygmalion-studio.exe` 与 `dist/installer`。
- **证据等级**：
  - 原生工作台模块、统一运行时/认证、AI 分层/选区/补画、批量生产、检查/性能片段/校准：**B**（Linux 编译、单测、mock HTTP 与静态检查通过；真实模型权重、GUI 实机与 Windows 宿主未在本环境跑）。
  - 默认安装包切换：**C**（脚本/工作流/安装脚本已切换并通过静态检查；Windows 实机安装/卸载与旧版更新升级待 M6）。
  - MediaPipe WASM 视频转动作：保留旧 Web 兼容入口，原生实现待 M6 评估模型/权重。

## 2026-12-27 推送前补齐同步（视线 / 绑定网格工具 / 原生面捕帧）

- **改动文件**：
  - `native/studio/src/gaze.rs`（新增）+ `live_preview.rs` + `rig.rs`：指针驱动眼/头/身体临界阻尼视线跟随与离开回正。
  - `native/studio/src/rig_tools.rs`（新增）+ `rig.rs`：网格顶点细分（同步 UV/关键形/权重）与内部顶点单环删除（拒绝关键形翻转）。
  - `api/services/native_bridge.go`、`api/handlers/handlers.go`、`api/main.go`、`api/handlers/tracking_test.go`、`api/services/native_bridge_frame_sink_test.go`：新增最新面捕帧缓存与 `GET /api/tracking/frame`。
  - `native/studio/src/face_capture.rs` + `main.rs`：启动 `/api/tracking/start`、后台轮询 `/api/tracking/frame` 并映射 `live2d_params` 到 2.5D 参数；无帧 1 秒后降级本地模拟流。
- **验证**：
  - `cargo test --locked --manifest-path native/studio/Cargo.toml` → **54 passed; 0 failed**。
  - `cargo build --locked --manifest-path native/studio/Cargo.toml` → exit 0，0 warnings。
  - `python3 scripts/check_native_redlines.py` → 33 Rust files，0 违规，4/4 consent gates。
  - `cd api && go build -trimpath -tags nomsgpack ./...` → exit 0；`go test ./services -run 'TestReadLoopForwardsFramesOnlyWhenFaceDetected|TestLatestFrameStoresNewestAndClearsOnStop|TestFrameSinkUnsubscribe|TestProduction' -count=1` → ok；`go test ./handlers -run TestTrackingEndpointsWithoutBinary -count=1` → ok。
  - `cargo build --locked --release --manifest-path native/studio/Cargo.toml` → exit 0（52.83s）；产物 `native/studio/target/release/pygmalion-studio`（`18,039,200 B`）。
- **边界**：真实摄像头帧驱动链路已接通，但无摄像头硬件环境未实机采集；MediaPipe WASM 视频转动作仍需旧 Web 兼容入口或 M6 批准原生姿态模型。

## 2026-12-23 P2 九轴转头球面投影优化（v2）

- **改动文件**：
  - `native/studio/src/live_preview.rs`：引入人脸尺度几何锚点 `FaceMetrics`（基于 `face` 图层实测宽高与中心），将原画布比例平移改为人脸球面 3D 投影；新增远侧眼/远侧脸颊非对称透视收窄（far-side foreshortening）、发根/头顶锚定（仅发尾参与弹簧摆）、后发受控反视差与 `12×14` 高密头部网格。
  - `native/studio/src/rig.rs`：默认关闭网格线框与变形器叠加框（仍可在顶栏随时开启），保证默认预览无遮挡。
- **验证命令与结果**：
  - `python3 scripts/check_native_redlines.py` → `exit=0`。
  - `cargo test --locked --manifest-path native/studio/Cargo.toml` → `27 passed, 0 failed`（新增 `angle_x_parallax_and_asymmetric_foreshortening` 验证远侧透视收窄与前后发视差）。
  - `cargo build --locked --release --manifest-path native/studio/Cargo.toml` → `exit=0`，0 warnings。
  - Xvfb 1280×720 录制 28 帧全景 GIF `p2_v2_live_9axis_rig.gif`、头部近景特写 GIF `p2_v2_head_closeup.gif` 与静态帧 `p2_v2_1280_rig_live2d.png`，在 `Angle(+27°, +17°, +6°)` 下五官/刘海/脸型整体贴合无撕裂。

## 2026-12-27 A 级核心技术突破与多角色泛化深度审计（分支 `feat/a-grade-core-breakthrough`）

- **目标与范围**：在最新 `origin/main`（`271673b`）基础上，完成全项目静态+实机深度审计、P0/P1 阻断缺陷修复、统一角色语义图与多角色分层优化、自适应网格升级、C∞ 高斯 3D 椭球无翻转立体转头、独立 XPBD 物理引擎、多输入参数混合器、时间轴/桌宠 2.5D 实时舞台打通及 5 角色跨画风实测。
- **核心改动清单**：
  - **P0/P1 稳定性与跨平台编译修复**：
    - `native/studio/src/runtime_tools.rs`：删除重复 `#[cfg(windows)] stop_pet`（修复 Windows CI `E0592`）；修复 `set_angle_xy` 分隔符 `,`→`\n`；增加 Windows 安装包 `{exe_dir}/app` 与 `{exe_dir}/python/python.exe` 回退及 `CREATE_NO_WINDOW`。
    - `native/studio/src/rig_tools.rs`：修复 `refine()` 在 `K > 1` 邻接三角形上的重心索引复用缺陷（改为独立递增索引与逐三角形平均蒙皮权重）并补充回归单测 `refine_multi_triangle_assigns_distinct_indices_and_weights`。
    - `native/studio/src/retouch.rs`：消除 60Hz 主线程整图 PNG+base64 编码卡顿；补齐 `revision += 1` 预览刷新与迭代补画保留逻辑。
    - `native/studio/src/main.rs`、`inference.rs`、`layer_ir.rs`、`rig.rs`、`motion.rs`、`compatibility.rs`、`gaze.rs`：修复导入 PSD 后 `run_image_check` 读空画布、`match_slot` 精确/最长匹配、`mod_time` UTF-8 字符切片、覆盖保存 `.motion3.json`、ZIP 128 MiB 上限、双目内聚对称偏移、兼容面板 `/rig-editor/recompile` 与 `/tracking/start` fail-closed 门禁；`.github/workflows/ci.yml` 增加 `native-studio-checks` 任务。
    - `live2d_builder/exporter/moc3_pipeline.py`、`blendshapes/expressions.py`、`physics/config.py`、`mesh/generator.py`：修复 `_head_transform` / `_torso_lean` 90° X/Y 轴颠倒与 `ensure_front_facing` 逐三角形 CCW 绕序；修复闭眼表情 `"Add"`→`"Overwrite"`；修复物理摆长 `Radius` 与 `VertexIndex` 链映射；升级 `_tiny_feature_mesh` 为 4×3 曲面网格并切换 `_contour_polylines` 为 `RETR_CCOMP`（孔洞感知）。
    - `core/segment_engine/face_detect.py`、`scripts/release_policy.py`：清理个人开发机路径残留与正则表达式净化。
  - **统一角色语义图与分层补图突破**：
    - `core/segment_engine/character_graph.py`（新增）：生成 `character_graph.json` 统一语义图（规范锚点、`standard`/`chibi`/`bust` 比例自适应、部件 `depth_z`/`pivot`/`clip_mask`/`physics_chain`/`provenance`）。
    - `core/segment_engine/neural.py`、`self_split.py`、`scripts/studio_segment_52.py`：色相无关高饱和虹膜种子（支持暖琥珀/红棕眼）、保留单侧可见眉与细微二次元嘴兜底、`_remove_enclosed_bg_pockets` 封闭背景白洞清理、边缘反白边去晕染、前发分离兜底并输出 `character_graph.json`。
  - **2.5D 立体引擎、XPBD 独立物理与多输入混合**：
    - `native/studio/src/physics_engine.rs`（新增）：固定子步 XPBD 引擎（9 条解剖链：前发、左右侧发、左右后发、左右耳、裙摆、尾巴；距离约束、弹性恢复、头部防穿透椭圆碰撞体、dt 突变与 NaN 保护）。
    - `native/studio/src/param_mixer.rs`（新增）：24+ 标准参数 `RigParams` 与多源混合器 `ParamMixer`（Manual / Timeline / FaceCapture / Gaze / 8 种 ExpressionPreset / LipSync AEIOU / Procedural Breath & Blink 并行组合互不覆盖）。
    - `native/studio/src/live_preview.rs`（重写）：基于实测部位锚点的自适应余弦加密+透明块剔除网格、Rest-Normalized C∞ 高斯 3D 椭球投影、下颌锚定俯仰、长后发渐隐防撕裂、单调无翻转眨眼+隐藏眼睑置顶绘制+泪滴层分离、C¹ 微分同胚眼白内虹膜限位、可拖拽 3×3 Warp 变形器（9 方向关键形插值）、5 项专业叠加层（网格与翻转告警/3×3变形器/骨骼权重热力图/XPBD物理链与碰撞体/深度图）与确定性离屏光栅审计器。
    - `native/studio/src/rig.rs`、`motion.rs`、`face_capture.rs`、`pet_center.rs`、`main.rs`：接入 9 自由度/表情预设/XPBD 参数调节面板、动画曲线实时 2.5D 角色视口、面捕真帧 One-Euro 平滑+`Drop` 清理、桌宠真 2.5D 交互舞台（鼠标实时眼神跟随+拖拽/下落/抚摸/音素口型同步，修复 `walk`/`jump` 计时与重复 ID）及 `--audit-25d <LAYERS_JSON> <OUT_DIR>` CLI。
- **验证命令与实测结果**：
  - `python3 scripts/check_native_redlines.py` → exit `0`（35 Rust files，0 forbidden patterns，4/4 consent gates，0 production `.unwrap()`）。
  - `cargo test --locked --manifest-path native/studio/Cargo.toml` → exit `0`，**63 passed; 0 failed**，0 warnings。
  - `cargo build --locked --release --manifest-path native/studio/Cargo.toml` → exit `0`，0 warnings；产物 `native/studio/target/release/pygmalion-studio`。
  - `.venv-verify/bin/python -B -m pytest -q core/segment_engine/ live2d_builder/ scripts/test_release_policy.py --ignore=core/segment_engine/test_kmeans_memory.py` → exit `0`，**247 passed**（14.86s）。
  - 5 角色跨画风分层与 `--audit-25d` + `--psd` 回读实测（输入：猫耳标准立绘、男性机能夹克短发、哥特高领长发蕾丝、2.5头身 Q 版双马尾、白狼兽耳非对称披风）：
    - 封闭白洞清理像素：`demo_catgirl` 3,964 px、`male_jacket` 3,488 px、`gothic_collar` 9,145 px、`chibi_q` 2,739 px、`fantasy_asym` 2,369 px；`chibi_q` 自动识别为 `chibi` 比例；5/5 输出 `character_graph.json`。
    - 2.5D 动态几何与物理（每角色 42 帧：静止 + 9 方向 + 8 表情/眼动/眨眼/口型 + 24 帧连续转头动画，共 210 帧；外加 3,600 帧含 5.0s dt 尖峰 XPBD 压力测试）：
      - `demo_catgirl`：36 层 / 3638V / 3880T / **42 帧总翻转三角 0** / 前景重建 MAE 6.57 / XPBD NaN 0 / PSD 4,379 KB 回读 OK。
      - `male_jacket`：42 层 / 4193V / 5278T / **42 帧总翻转三角 0** / 前景重建 MAE 5.94 / XPBD NaN 0 / PSD 4,832 KB 回读 OK。
      - `gothic_collar`：33 层 / 3505V / 4080T / **42 帧总翻转三角 0** / 前景重建 MAE 7.87 / XPBD NaN 0 / PSD 4,465 KB 回读 OK。
      - `chibi_q`：39 层 / 4305V / 4642T / **42 帧总翻转三角 0** / 前景重建 MAE 7.69 / XPBD NaN 0 / PSD 5,030 KB 回读 OK。
      - `fantasy_asym`：34 层 / 3512V / 3882T / **42 帧总翻转三角 0** / 前景重建 MAE 11.39 / XPBD NaN 0 / PSD 4,721 KB 回读 OK。
  - Xvfb `1280×720` 真机工作台实测：以导出的 36 层 RLE PSD 启动 `pygmalion-studio --open-psd`，依次切换并截图/录屏验证 `1 创作与分层`、`2 绑定与网格`（实时 0.4ms、3638V/3886T/Inv 0、5 项叠加层与 14 帧 GIF）、`3 动画与曲线`（曲线驱动 2.5D 角色同步转头）、`4 实时面捕`（本地零上传门禁+参数条）、`5 桌宠中心`（真实 2.5D 角色+鼠标视线跟随+口型字幕），全程 0 崩溃、0 布局重叠。
- **诚实证据分级与硬件阻塞边界**：
  - 核心 2.5D 立体变形器 / 9 方向转头 / XPBD 独立物理 / 多输入混合 / PSD 导出回读 / 5 阶段工作台联动：**A**（Linux 本地单测、5 角色 210 帧离线光栅审计、PSD 回读与 Xvfb 1280×720 真机实拍闭环通过）。
  - 52 槽位语义分层（无深度学习权重环境下）：**C/B**（5 角色白洞/去晕染/语义图显著提升且通过目视检验，但本机无 GPU/ISNet/SAM2 权重，个别角色在纯规则回退下仍有双目连通或细小配饰并入情况，需部署已批准 ONNX 权重实测）。
  - Windows 安装包实机安装卸载、Windows 透明穿透桌宠宿主、Cubism 5.3 / VTube Studio 实机导入、物理摄像头帧采集与 Piper/VOICEVOX 音频出声：**B/D（受当前无 Windows/无 GPU/无摄像头/无 TTS 二进制沙盒环境阻塞，明确标记待宿主实机验收，不虚报达标）**。

## 2026-12-29 补齐 live2d-py / psd-tools 依赖并修复分层质量缺陷

- **依赖**：`pip install --index-url https://pypi.org/simple` 安装 `live2d-py 0.8.1`（`live2d.v3` 可用，CubismNativeSDK 5-r.5）、`psd-tools 1.29.0`、`pygame-ce 2.5.9`（用于官方内核 motion 播放校验）。
- **分层修复（`core/segment_engine/`）**：
  - `layer_quality.py`：`canonical_index` 聚合 `lip_upper + lip_lower` 为规范 `mouth`（消除 mouth 必需部件误报）；新增 `_is_sclera_base_pair`，眼白补底包含同侧虹膜/瞳孔/高光不再判 duplicate/overlap。
  - `self_split.py`：浅色偏蓝衣物不再按发色并入 `hair_back`；暖色嘴规则排除肤色块；嘴部搜索轴/下界收紧，嘴掩码单连通；新增 `in_nose_zone`，鼻子只允许来自中轴鼻锚点附近，刘海高光/颈侧发带不再被标成 nose 碎片。
  - `composer.py`：腮红合成仅保留有效连通块（>= 最大块 8%），去掉 1~3px 噪点碎片。
  - 新增/补充单测：`test_self_split.py`（浅色衣物、鼻区约束）、`test_layer_quality_design.py`（口部聚合、眼白设计关系）。
- **验证证据**：
  - 完整工作流命令：`PYTHONPATH=/workspace python3 core/workflow.py --input output/workflow_demo/character_demo.png --output output/workflow_demo/full_v3 --segmentation-backend self_split --json` → `exit 0`，结果 `output/workflow_demo/full_v3_result.json`。
  - 分层质量：`quality.ok=true`、`defect_count=0`、`part_count=46`、`missing_parts=["nose","legs","accessories"]`、`explained_fraction=0.9903`；`character.psd` 成功写出（`fallback=false`，46 层，12.4MB），psd-tools 1.29.0 回读 `(1024,1536)` / 58 图层节点。
  - `layer_manifest.json`：`geometry_quality.status=passed`（pixel_input/duplicate_layers/fragmentation/joint_overlap_evidence/silhouette 全通过），`missing_required=[]`，`preview_ready=true`。
  - 回归测试：`pytest core/segment_engine/test_self_split.py test_layer_quality_design.py test_visible_refinement.py test_standard_hierarchy.py test_segment_custom.py test_amodal_pixels.py test_amodal_evidence.py` → 127 passed；`pytest live2d_builder/test_layering_rigging_fixes.py` → 26 passed。
- **如实未达成边界**：`source=semantic_hsv_fallback`（未找到前景分割模型，按既有诚实契约不可 `rig_ready`），故 `rig_ready=false`、`quality_ready=false`；官方内核 motion 播放受本机缺 `libEGL` 阻塞（`Could not load EGL library`），`runtime_verified=false`、`deployment_ready=false`，需带 EGL/Xvfb 的宿主环境复验；未为门禁伪造来源或成功状态。

## 2026-12-29 v0.10.13 正式版发布

- **发布目标与提交**：将分支工作与发布说明、版本号 `0.10.13` 同步到 `main`，打标签 `v0.10.13`（annotated tag `661657a`，指向提交 `44756af`）并创建 GitHub Release：https://github.com/mw2wbyys6t-sudo/live2d-auto-pipeline/releases/tag/v0.10.13 。
- **版本与发布说明**：`core/version.py`、`native/studio/Cargo.toml` / `Cargo.lock`、`api/handlers/handlers.go`、`api_server.py`、`desktop/studio-preview.iss`、`install.py`、`docs/tech-spec.md` 统一到 `0.10.13`；`CHANGELOG.md` 增补 `[v0.10.13]`；`docs/release-notes/current.md` 作为 Release 正文唯一来源，发布后用 GitHub API 回读正文与仓库文件逐字一致（1,224 字符，仅 CRLF/LF 差异）。
- **README 与开发过程证据**：README 中流程 / 分层 / 绑定 / 架构原理图存放于 `docs/assets/diagrams/`，效果对比与验收数字取自分支合并进 `main` 的 `docs/audit/EXECUTION_LOG.md`、`docs/audit/WINDOWS_013_ACCEPTANCE.md` 与 `docs/audit/evidence/`（`20261216-layering-rerun`、`20261217-eyelid`、`20261218-wave-turn`、`20261219-sleeve-wave`），未凭空编造结果；发布前保留并合并了远端对 README 的编辑。
- **发布链路修复（实际阻塞与修复）**：
  - `scripts/release_policy.py` 中 `SAM2_RESOURCE_HASHES["provenance.json"]` 旧值 `c580e8…` 与仓库内 `d26f6b…` 不一致，导致 `build_desktop_bundle.py` 在 Windows 装配阶段报 `Runtime resource missing or digest mismatch: provenance.json`（main 历史构建 run `52472033307` 失败）；已更新为 `d26f6b4dc56c97ad46b2c7b9fc76f69edef61776ddb787183047db07cd174f48` 并新增一致性单测 `test_checked_in_sam2_resources_match_release_policy`，`pytest scripts/test_release_policy.py scripts/test_build_desktop_bundle_prune.py` → 42 passed。
  - `desktop/studio-preview.iss` 原有 `DiskSpanning=yes` 导致 Inno Setup 产出 3,149,322 字节 stub + 667MB `.bin`，而旧 workflow 只上传 `*.exe`，首次 v0.10.13 Release 附件缺少 `.bin` 不可用；已删除 `DiskSpanning` 生成单文件 exe，并将上传 / 校验改为覆盖 `dist/installer/*`，删除旧 Release 后重新打 tag 构建。
  - 发布 workflow 改为从分支 `trae/agent-b579c0bcecef553a` 找回的机制：`tauri-build.yml` 用 `body_path: docs/release-notes/current.md` 固定正文、按实际产物生成 `SHA256SUMS.txt`，移除 `ci.yml` 中会生成自动说明并重复上传安装包的 release 作业。
- **真实产物验收**：GitHub Release 附件回读包含 `Pygmalion-Studio-0.10.13-x64.exe`（**669,821,367 字节**，PE32 安装器）与 `SHA256SUMS.txt`（100 字节，哈希 `800803552d466ac13dbd01dcc1686a572553ce7f5b4b731d318721d4a8361d97` 与正文一致）；`gh release view` 回读 `isDraft=false`、`isPrerelease=false`。
- **CI 结果**：tag `v0.10.13` 触发的 `Native Desktop Build` run `52543835991`（9 分 36 秒级，安装包编译 / 校验 / 上传成功）、`CI/CD Pipeline` run `52543836063`（Python 3.11/3.12、Go、Native Studio 全通过）、`Windows Installer Acceptance` run `52543836057` 均 `success`。
- **本地回归**：`cargo test --locked --manifest-path native/studio/Cargo.toml` → 85 passed；`PYTHONPATH=/workspace pytest core/segment_engine/test_self_split.py core/segment_engine/test_layer_quality_design.py scripts/test_face_video_tracker.py core/psd -q` → 31 passed；`cd api && go test ./handlers ./services` → 通过；`python3 scripts/check_native_redlines.py` → 通过（42 Rust / 60 Go 文件，0 违规）。

## 2026-12-29 v0.10.13 清洁安装包复核与重发

- **触发问题（用户指出安装包不干净）**：检查此前 Release（669,821,367 字节）的随包文件清单发现：`site-packages` 含 385 个上游 docs/examples/testing 文件（pygame docs 226 + examples 87）、1,618 个 `.pyi`、200 个 `.lib/.a` 静态库、187 个 `.h/.c/.pyx/.pxd`、2 个 `_sounddevice_data/.github` 文件；`app/` 还含仅构建期使用的 `requirements.desktop.txt`；`models/` 含 506MB 权重，其中 LaMa 198.4MB、SCHP 65.1MB、SAM2 约 71MB 为可选模型；安装器还保留 `AppId=PygmalionStudioLocalPreview` 与重复 LICENSE/NOTICE 源项；旧版本数据目录/`.env`/旧缓存仍会被旧逻辑扫描。
- **清理与瘦身（提交 `21f3a7c`）**：
  - `scripts/build_desktop_bundle.py`：扩展 `RELEASE_EXCLUDED_DIRS` / 站点包专用后缀规则，清掉第三方 docs/examples/testing/testdata/示例/`.github`、`.pyi`、`.pyx/.pxd`、`.lib/.a`、`.h/.c/.cpp`、`.md/.rst` 与 console-script `.exe`；保留许可证文本（如 `pygame/docs/generated/LGPL.txt`）；从 `APP_FILES` 移除 `requirements.desktop.txt`。
  - 默认跳过 LaMa/SCHP/SAM2 拷贝，仅保留 `--include-optional-models` 开发/离线开关；`scripts/release_policy.py` 将三者移入 `OPTIONAL_MODEL_HASHES`（基础包仅强制 YuNet、face_landmarker.task、ISNet 三个模型）。
  - Go 可选模型目录新增 `lama`、`schp`、`sam2` 三项（固定 URL、字节数、SHA256、许可与说明），`/api/models/optional` 返回 `label/installed/status`；Python 子进程的 `LIVE2D_MODELS_DIR` 追加 `profile/hf-cache`、`hf-cache/lama`、`hf-cache/schp`；修复 native 设置页读取 `components` 与 `name/accepted_license` 请求契约，进度统一换算。
  - 新数据隔离：Go/Python/Rust 统一使用全新 `profile` 子树（`%APPDATA%\PygmalionStudio\profile`、`文档\PygmalionStudio\profile\output`、`%LOCALAPPDATA%\Pygmalion Studio\profile`）；不再读取 `Live2DMasterAgent`/`live2d-master-agent`、旧 `vault.key`、旧项目 `/ .env.encrypted`、工作目录/用户主目录/Trae Skill `.env`、`~/.rembg` / `~/.u2net` / 旧模型缓存与 `production_fingerprint` 的 home 模型目录。
  - 安装器：`AppId=PygmalionStudio`、全部 `UsePrevious*=no`、移除重复根 LICENSE/NOTICE 源项，新增 `[InstallDelete]` 清理旧 `{app}` 程序内容（含旧 `models/`）与 `[Registry]` 清理旧预览卸载登记。
- **新构建验证（tag `v0.10.13` 重新指向 `21f3a7c`，`Native Desktop Build` run `52549522073` / job `162587896428`）**：
  - 构建日志：`prune` 清掉 **2,448** 项测试/开发残留；`[audit] 7322 resources verified`；`models` 仅 3 个基础模型；0 个 `__pycache__`/`.pyc`；0 个 `.pyi/.lib/.a/.h/.c/.pyx/.pxd/.exe`（站点包）；0 个 `.github`；唯一保留的 docs 文件为 `pygame/docs/generated/LGPL.txt`（许可证）；`requirements.desktop.txt` 不在包内。
  - Release 附件回读：`Pygmalion-Studio-0.10.13-x64.exe` **354,569,450 字节**（较原 669,821,367 字节减少约 315MB），`SHA256SUMS.txt` 哈希 `afaffa3cfba8c7191af30875aac08e7897a1e8f1521aa1248b9e8147f771f74f` 与构建日志 `Get-FileHash` 一致；PE32 头正常；Release 正文与 `docs/release-notes/current.md` 逐字一致。
  - 本地回归：`pytest scripts/test_build_desktop_bundle_prune.py scripts/test_release_policy.py core/test_app_paths_clean_profile.py core/segment_engine/test_self_split.py core/segment_engine/test_semantic_degradation.py scripts/test_face_video_tracker.py -q` → 85 passed；`cd api && go test ./...` → 全部通过（config/handlers/services 等）；`cargo test --locked --manifest-path native/studio/Cargo.toml` → 85 passed；`python3 scripts/check_native_redlines.py` → 通过（42 Rust / 60 Go 文件，0 违规）。

## 2027-01-02 合并 feat/spatial-floating-atelier（merge 2 到集成分支 integration/unify-20270102）

- **环境与基线**：Linux x86_64（cgroup 4 GiB 内存、2 核、无 swap），rustc 1.92.0 / cargo（`CARGO_BUILD_JOBS=1 RUSTFLAGS="-C linker=clang -C link-arg=-fuse-ld=lld -C debuginfo=0"`），Go 1.25.1，Python 3.12.16（`/tmp/venv-research312`）。集成分支前一合并提交 `a802758`（0.10.18），merge 2 的 `MERGE_HEAD=0acd1642`。
- **合并范围与冲突处置（B：代码与单测/回归已验证，Windows 实机与安装包未在本机执行）**：
  - 保留 0.10.18 的分层证据保护（`Segmentation.evidence`、稳定层 ID、`checked_evidence` 导出/重开校验、模型包 `model_pack` 与 `performance_export` CLI 契约）、原生 2.5D/物理/`pose_fit` 恢复与固定画幅 `--render-project` 相机；合入 spatial 的 SVG 源导入与矢量轮廓追踪、`LayerGroup`/`BlendMode`/色彩调整/剥皮合成、图层层叠离屏透明度、紧凑瓦片存储（`LayerPixels::Mask/Rgba`）+ 画布外像素保留、`characters` 角色档案与草稿恢复 `Recovery`、MediaPipe+YuNet 视频/摄像头追踪与 `detection_confidence`。
  - `scripts/studio_segment_52.py` 在同一 `run_segment_52`/`_build_layers` 融合 0.10.18 原子发布/眉毛关节恢复与 spatial SVG/矢量扫描/归属/运动补全；`core/version.py` 为 `0.12.4`；干净单文件安装包白名单与可选大模型默认不随包规则保持。
  - 交叉语义统一（两侧单测共同驱动）：`eye_blink::prepare` 前置到建层前，在 9 个输入层的临时全画幅副本上清理残眼并回写至图层贴图（不改原图）；手臂 `deform_vertex_25d` 改为纯位置连续肩肘场（跨上臂/前臂/手同画布点严格一致，保留 `pose_fit` 与位移）；`lateral_elbow` 共享接缝置于 `bind_limbs` 之后；`Settings` 仅在没有独立 `motion` 时严格校验 `motion_document`，兼容 `characters/store` 最小动作快照往返。
- **真实命令与结果（退出码均为 0）**：
  - `CARGO_BUILD_JOBS=1 RUSTFLAGS="-C linker=clang -C link-arg=-fuse-ld=lld -C debuginfo=0" cargo test --manifest-path native/studio/Cargo.toml --no-fail-fast`：247 passed, 0 failed, 8 ignored（ignored 均为需真实签名安装包的分片更新测试）。日志 `/tmp/cargo_test_merge2_b.log`（临时）。
  - `python3 scripts/check_native_redlines.py`：PASSED（57 Rust / 60 Go 文件，0 违规，15 个受控模块生产代码 0 `.unwrap()`，5/5 consent 门禁）。
  - `cd api && go vet ./... && go test ./...`：live2d-api、config、handlers、services 全部 `ok`。
  - `/tmp/venv-research312/bin/python -m pytest`：`scripts/test_release_policy.py scripts/test_release_versions.py scripts/test_face_video_tracker.py scripts/test_studio_segment_52_completion.py scripts/test_native_delivery.py` → 69 passed；spatial 分层子模块 6 个测试文件 → 50 passed；`test_amodal_pixels.py` → 47 passed；`test_build_desktop_bundle_prune.py test_self_split.py` → 40 passed。
- **未验证范围（C/待验证）**：尚未在 Windows 真机编译/运行 `pygmalion-studio.exe`、未生成真实安装包与 PSD/模型宿主回读；`updates.rs` 与 `sign_update.py` 的分片 `.bin` 逻辑仍待后续统一为单文件契约；MOSS 自定义 API Key 加密链与像素+矢量融合 C++ 扩展在后续任务落地。

## 2027-01-02 合并 feat/vlm-universal-layering（merge 3 到集成分支 integration/unify-20270102）

- **环境与基线**：同 merge 2（Linux x86_64，cgroup 4 GiB、2 核、无 swap，Python 3.12.16 `/tmp/venv-research312`，cmake 3.28.3 / g++ C++17）。merge 3 的 `MERGE_HEAD=33af69cc54e6be5abc18c640bbf1102fbdc14547`，共同祖先 `a06ca3f`。拓扑分析确认：vlm 链为 `a06ca3f -> a26d8f2(0.12.3快照) -> c36911f(研究文档归档) -> 33af69c(MOSS/通用分层/角色卡/多语言)`；`c36911f` 仅改文档/README，`33af69c` 未触碰约 38 个冲突文件，对其余文件以已验证的 HEAD（`0acd164` + merge 2 融合）为底叠加 `33af69c` 净增量。
- **合并与统一决策（B：代码与单测/回归已验证，Windows 实机与打包未在本机执行）**：
  - 默认图像生成保持 MOSS：`core/image_gen/pollinations.py` 删除不恢复，`moss.py` 采用含 `MossProvider` 的完整版本，`registry.py`/`router.py`/`api_server.py`/`api/config/settings.go`/`api/services/image_generator.go`/`settings_service.go` 全部指向 MOSS；全局代码扫描 `pollinations`（py/go/rs/toml/txt/iss）为 0 匹配。保留 `base.py` 的 `DNSPin` 端口/family/type 过滤修复。
  - 统一角色持久化为单一入口 `characters::Book`（`characters.rs` + `characters/{models,store,ui}.rs`，含租约隔离、自动保存 tick、退出保存守卫、草稿联动），删除 `33af69c` 另起的并行存储 `native/studio/src/character_store.rs`（未声明模块）；保留 `Ctrl+N` 新建角色快捷键（映射到 `Book.new_dialog()`）与顶栏/侧边栏 ZH/EN/JA 切换器及 `lang.pick3` 标签。
  - 分层路线合一：`scripts/studio_segment_52.py` 新增 `universal` 模式（`--mode universal` 及 `--vlm-backend/--vlm-model/--vlm-url`，`--mode legacy` 映射 `auto`，默认 `auto` 兼容全部旧调用）。`universal` 先用 `UniversalLayerSegmenter` 生成画风理解 `understanding.json` 与初始部件掩码，随后进入与主链路相同的 `fuse`、`_ensure_hair_front_split`、`recover_truncated_clothing`、`vector_scan.combine`（SVG/矢量轮廓约束）、标准子层拆分、`LayerComposer`、手臂/袖片归属修复、`motion_support` 补全与 `finalize_layer_provenance`、原子发布；`engine/model` 标记 `universal_vlm_52`，RGBA 始终取自原图裁切而非矢量填色。接入 `live2d_builder/mesh/dynamic_quality.py` 的 C++ `audit_mesh_batch` 加速路径（不可用时回退 NumPy），以及 `PartGroup::from_binding_name` 与 `sculpt.rs` 显式材质绑定持久化、非 Windows 口型播放时钟修复。
  - 修复分支自带 `visual_understanding.py` 两处真实缺陷：(1) 底边服装被纳入背景原型 kmeans 导致半身像肩膀被 `grabCut` 误判为背景（改为仅上/左/右三边拟合背景原型）；(2) OpenCV 全局 RNG 使 `kmeans`/`grabCut` 结果依赖测试执行顺序，且脸颊采样硬过滤 `fg` 导致深肤色漏采后采到少量银发像素（每次随机调用前固定 `cv2.setRNGSeed(20270101)`，脸颊内部窗口按亮度去墨线/高光取中位数，收紧 `fantasy_colored` 色度阈值避免冷白高光误判）。
  - 补齐 `composer.py` 补全审计账本：`supported_garment_fill` 预剔除的孤立像素数原只写入 `domain_evidence`，现与 `_remove_isolated_completion` 移除数合并记入 `completion_info["isolated_components_removed_px"]`（含全部剔除未执行补全的情形），并修正 `test_studio_figure_review.py` 与 `0.12.4` 契约不一致的旧桩参数与 `no_local_weights` 文案。
- **真实命令与结果**：
  - C++ 内核：`cmake -S core/cpp_core -B /tmp/cpp_core_build -DCMAKE_BUILD_TYPE=Release` 与 `cmake --build /tmp/cpp_core_build -j2` 退出码 0；`/tmp/cpp_core_build/test_cpp_core` 输出 `ALL C++17 CORE TESTS PASSED (ABI v1, Release CHECK active)` 退出码 0；`PYGMALION_CPP_CORE_LIB=/tmp/cpp_core_build/libpygmalion_core.so` 下 `pytest core/cpp_core/test_cpp_core.py` → 6 passed（退出码 0）。未在仓库内留下编译二进制（`build/` 本就在 `.gitignore`）。
  - Rust：`CARGO_BUILD_JOBS=1 RUSTFLAGS="-C linker=clang -C link-arg=-fuse-ld=lld -C debuginfo=0" cargo test --manifest-path native/studio/Cargo.toml` → 251 passed, 0 failed, 8 ignored（退出码 0，日志 `/tmp/cargo_test_merge3.log`）；同参数 `cargo check --locked` → 退出码 0（日志 `/tmp/cargo_locked_m3.log`）。
  - 红线：`python3 scripts/check_native_redlines.py` → 退出码 0（57 Rust / 60 Go，0 违规，5/5 consent 门禁，15 个受控模块 0 `.unwrap()`）。
  - Go：`cd api && go vet ./... && go test ./...` → 全部 `ok`（退出码 0）。
  - Python（venv 3.12.16）：`tests/unit/` 及发布策略/打包瘦身/分层契约/部署/版本/C++ 桥/视觉理解/前景 16 组目标宽口径回归 → **269 passed, 9 skipped**（跳过项均为可选 `torch/pygame/soundfile` 未装、Windows DPAPI 或需真实主程序二进制，退出码 0，日志 `/tmp/pytest_merge3_wide.log`）；单独 `tests/unit/test_studio_figure_review.py` 22 passed；`core/segment_engine/test_visual_understanding.py` 5 passed 且重复执行一致。
  - 真实 `universal` 端到端产物：`PYGMALION_CPP_CORE_LIB=/tmp/cpp_core_build/libpygmalion_core.so /tmp/venv-research312/bin/python scripts/studio_segment_52.py --image docs/assets/demos/nona_input.png --output /tmp/seg_universal_nona --mode universal --vlm-backend local` → 退出码 0；`engine/model=universal_vlm_52`，37 个图层 PNG、`layers.json`、`summary.json`、`understanding.json`、`character_graph.json`、商业包及 `layer_provenance.json` 全部产出，`foreground.vector` 报告 102 个路径区域、导出 36 个部件 SVG 轮廓路径（`/tmp/seg_universal_nona` 为临时验收目录，不入库）。
- **未验证与边界（C）**：尚未做 Windows 实机编译/安装/签名验证；`universal` 默认 `auto` 未改动以免破坏既有 `auto` 用户与测试预期，UI 是否将 `universal` 设为显式可选入口在后续工作流接入项核对；未与 Google banana3 做同素材对照，不宣称分层效果已达到 banana3。

