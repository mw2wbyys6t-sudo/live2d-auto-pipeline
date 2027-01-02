<p align="center">
  <img src="docs/assets/branding/banner.png" alt="Pygmalion Studio — From Image to Living Character" width="100%">
</p>

<h3 align="center">From Image to Living Character · 从一张静态立绘，到可实时驱动的 2.5D / Live2D 数字角色</h3>

> **0.12.3 研发分支**　[源码、研究报告和实测图](docs/research/studio-0.12.3/README.md) · [验收记录与已知限制](docs/audit/037_STUDIO.md)

<p align="center">
  <a href="docs/research/studio-0.12.3/README.md"><img src="https://img.shields.io/badge/source-0.12.3-ff5a8a?style=flat-square" alt="version"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-AGPL--3.0-42e3d4?style=flat-square" alt="license"></a>
  <img src="https://img.shields.io/badge/Desktop-Rust%20%2F%20egui%20Pure--Native-a78bfa?style=flat-square" alt="rust">
  <img src="https://img.shields.io/badge/Core-Python%203.12%20%2B%20Go%201.26-38bdf8?style=flat-square" alt="stack">
</p>

<p align="center">
  <strong>简体中文</strong> · <a href="README.en.md">English</a> ·
  <a href="#nona-端到端实拍案例">Nona 实拍案例</a> ·
  <a href="#核心技术原理">技术原理</a> ·
  <a href="#系统架构与自研边界">系统架构</a> ·
  <a href="#快速开始">快速开始</a>
</p>

---

## 为什么做 Pygmalion Studio？

传统 Live2D 角色从立绘到上线需经历 **人工拆件 → 补画遮挡 → 逐层布点建网格 → 变形器与九轴关键形态绑定 → 物理与动作配置**，单角色通常耗时数天至数周；而常见的 AI 工具往往只解决“生图”或“粗粒度抠图”，无法直接进入绑定与驱动环节。

**Pygmalion Studio** 是一套面向二次元角色的**纯原生桌面自动化 Live2D 生产工作台**，将 **AI 语义分层、运动感知遮挡补全、自适应自动布点网格、解剖绑定与物理、实时 2.5D 预览、语音/桌宠驱动与 `.moc3`/PSD 交付** 整合在同一软件闭环中：

| 对比维度 | 传统纯手工制作 | 单一 AI 生图 / 抠图工具 | **Pygmalion Studio** |
|---|---|---|---|
| 输入到可动模型 | 需 PS + Cubism 全手工，周期长 | 仅出平图或散图，无网格与绑定 | 单张立绘/提示词自动完成分层 → 补全 → 网格 → 绑定 → 预览/导出 |
| 网格与权重 | 逐层手点轮廓与内部点 | 不涉及 | 自研部位感知 Delaunay 自动布点（0 漏像素）+ 4 类解剖约束权重 |
| 运行与交互形态 | 依赖第三方宿主软件 | 无运行时 | 纯原生 Rust 2.5D 实时驱动（60fps XPBD 物理 + 50 离线音色 + 桌宠）+ `.moc3`/PSD 导出 |

---

## Nona 端到端实拍案例

以下所有图片与数据均由当前 `main` 分支代码在 **无外网、纯 CPU（Linux x86_64）** 环境下对 **Nona**（`512×768 RGBA`）真实运行产出，非概念合成图：

<p align="center">
  <img src="docs/assets/demos/nona_e2e_pipeline.png" alt="Nona 端到端全自动生产链路实拍" width="100%">
</p>

<table align="center">
  <tr>
    <td align="center" width="32%">
      <img src="docs/assets/demos/nona_live_motion.gif" alt="Nona Rust 2.5D 实时驱动动图" width="240"><br>
      <sub><b>Rust 实时 2.5D 驱动实拍</b>（24 帧循环 · 0 翻转三角）</sub>
    </td>
    <td width="68%" valign="top">
      <b>Nona 真实流水线验收指标（单次全自动执行）</b>
      <table>
        <tr><th>阶段 / 指标</th><th>实测结果</th><th>核心模块</th></tr>
        <tr><td>语义分层与补全</td><td><b>43 层</b>（含闭眼/口腔/腮红等隐藏合成层）</td><td><code>SemanticSegmenter</code> + <code>LayerComposer</code></td></tr>
        <tr><td>本地 52 槽位拆分</td><td><b>6.11 s</b> · 40 层 · YuNet 检出人脸 · 68 参数</td><td><code>scripts/studio_segment_52.py</code></td></tr>
        <tr><td>自适应自动布点</td><td><b>2,915 顶点 / 4,049 三角</b> · 漏盖 <b>0 px</b> · 退化 <b>0</b></td><td><code>MeshGenerator.generate_combined_mesh</code></td></tr>
        <tr><td>绑定与 <code>.moc3</code> 编译</td><td><b>32 变形器</b>（22 Warp + 10 Rot）· <code>Nona.moc3</code> <b>227 KB</b></td><td><code>Live2DBuilder</code> + <code>moc3_pipeline.py</code></td></tr>
        <tr><td>实时 2.5D &amp; 物理</td><td>CPU 软栅 <b>7.13 ms/帧</b> · 42 帧 <b>0 翻转</b> · 9 条 XPBD 链</td><td><code>native/studio/src/live_preview.rs</code></td></tr>
        <tr><td>交付包产物</td><td>RLE 分层 PSD（<b>1.9 MB</b>）· 28 表情 · 10 动作 · VTS 配置</td><td><code>psd.rs</code> · <code>vtube_json.py</code></td></tr>
      </table>
    </td>
  </tr>
</table>

---

## 自动化生产链路与真实状态

```mermaid
flowchart LR
  A["提示词 / 立绘导入<br/>(半自动/可选)"] --> B["前景门控与语义分层<br/>(全自动)"]
  B --> C["遮挡推断与 Amodal 补全<br/>(全自动+膨胀守卫)"]
  C --> D["自适应自动布点与松弛<br/>(全自动·0漏盖)"]
  D --> E["解剖枢轴·权重·32变形器<br/>(全自动)"]
  E --> F["60fps物理·表情·动作<br/>(全自动)"]
  F --> G["Rust 2.5D 预览 / PSD / moc3<br/>(全自动导出·精修可选)"]
```

| 链路环节 | 自动化程度 | 实现状态 | 说明（如实标注边界） |
|---|---|---|---|
| 立绘导入 / AI 生图 | 全自动 / 可选 | **可用** | 支持本地 PNG/PSD 拖放导入；云端生图需自备 Key，断网自动回退 |
| 智能分层与遮挡补全 | 全自动（可手工精修） | **可用** | ISNet 前景门控（缺权重诚实降级并记账）或零依赖 `self_split` 52 槽位 |
| 自适应自动布点与权重 | 全自动 | **可用** | 6 类解剖部位差异布点 + 像素级 0 漏盖闭环 + 4 类约束权重 |
| 自研 `.moc3` &amp; PSD 导出 | 全自动 | **可用** | 产出 `.moc3` / `.model3.json` / 60fps `physics3` / RLE PSD（`.cmo3` 需由 PSD 导入 Cubism 创建） |
| 实时 2.5D / 语音 / 桌宠 | 全自动运行 | **可用** | 纯原生 Rust 2.5D 引擎 + XPBD 物理 + 50 离线音色 &amp; 声音克隆 + 独立桌宠包 |
| 摄像头实时面捕 / Windows 实机 | 本地 ONNX 管线就绪 | **待实机验证** | 算法与 UI 完整且通过单测；真机摄像头与 Windows 全新环境安装待宿主机验收 |

---

## 核心技术原理

> 首页仅展示核心原理图与关键公式；完整推导、源码行号与对比实验见 [`docs/algorithms/`](docs/algorithms/)。

### 1. 智能角色分层与运动感知遮挡补全

针对传统矩形切层无法独立驱动的问题，系统结合 **前景剪影门控（ISNet / 源图透明通道）+ 结构/边缘连通域分析（`SelfSplit`）+ 彩色虹膜精分（`_chromatic_iris`）+ 运动感知 Amodal 补全**，并在半透明边缘（$8 < \alpha < 245$）执行前景反混色消除白边：

$$L_i(x,y) = \bigl(I_{\text{fg}}(x,y),\; M_i(x,y)\bigr), \qquad \hat{C}_{\text{fg}} = \operatorname{clip}\!\left(\frac{C_{\text{obs}} - (1 - a)C_{\text{bg}}}{\max(a,\,0.22)},\,0,\,255\right)$$

<p align="center">
  <img src="docs/assets/algorithms/nona_layering_amodal.png" alt="Nona 真实部件拆分与遮挡补全实拍" width="100%">
</p>

- **动态隐藏件自动合成**：自动在眼球下方合成融合局部肤色的闭眼层（`_lid_skin` + 抗锯齿 `_closed_lash_coverage`）、对闭合微笑线合成 `rest_opacity=0` 的 D 形口腔/齿/舌层，以及肘/膝圆弧端盖防弯曲漏缝。
- 深入阅读：[**智能分层与遮挡补全完整原理 →**](docs/algorithms/intelligent-layering.md)

### 2. 自适应网格自动布点与拓扑治理

[`MeshGenerator.generate_combined_mesh`](live2d_builder/mesh/generator.py) 为不同解剖部件执行差异化布点，再经 **六边形错排内部晶格（行距 $s\sqrt{3}/2$）→ Delaunay 剖分 → 跨连通域与大凹口过滤（填充率 $\ge 0.30$）→ 100 轮半权重 Laplacian 松弛 → 4 轮像素全覆盖补片与红绿细长劈分（$\text{AR} > 12.5$）** 保证 **0 漏像素、0 退化面、0 非流形边**：

$$\cos\theta = \frac{\mathbf{v}_1 \cdot \mathbf{v}_2}{\|\mathbf{v}_1\|\|\mathbf{v}_2\|} < 0.74 \;\Rightarrow\; s' = 0.58\,s, \qquad \text{AR} = \frac{L_{\max}^2}{4\sqrt{3}\,A} \le 12.5$$

<p align="center">
  <img src="docs/assets/algorithms/nona_mesh_parts.png" alt="Nona 6 类典型部件真实自适应网格特写" width="100%">
</p>

- **小特征兜底**：$\le 400\text{ px}$ 的虹膜、微笑嘴线与眉毛自动走 **5×3 贴合弧形面片**（15 顶点 / 16 三角），弯曲自然且不被切碎。
- **双网格协同**：离线导出用 Python 精确 Delaunay，工作台实时 60fps 预览用 Rust [`build_adaptive_mesh`](native/studio/src/live_preview.rs)（活跃格元压缩 + 1.5px 安全边距轮廓吸附 + 55% 面积守卫防翻转）。
- 深入阅读：[**自适应网格自动布点完整原理 →**](docs/algorithms/mesh-generation.md)

### 3. 自动绑定、2.5D 立体投影与物理驱动

系统从分割 Alpha 边界精确定位解剖关节枢轴，按部件生成 4 类约束权重（`owned_rigid` / `proximal_ring` / `neck_hinge` / `root_tip`），再烘焙为规范化的 **parent-first 变形器树（Nona 实测 32 个变形器）**。头部转动严格对齐 Cubism 轴向（`ParamAngleX` 偏航、`ParamAngleY > 0` 抬头）：

$$z = -(d_x \sin\theta_x - d_y \sin\theta_y),\quad p = 1 + \frac{z}{D},\quad t_x = p_x + d_x(0.55 + 0.45\cos\theta_x)p + S_x\sin\theta_x$$

- 离线导出 **60 FPS** 渐缩摆链 `physics3.json`（横摆 `ParamHairSwing*` 与纵向回摆 `ParamHairPitch*` 解耦）；工作台内置自研 **XPBD 物理引擎**（Nona 9 链 × 3,600 帧实测 0 NaN）与多输入源参数混合器（鼠标视线 + 面捕 + 口型 + 表情同步不互抢）。
- 深入阅读：[**自动绑定、变形器、2.5D 投影与物理原理 →**](docs/algorithms/rigging-and-25d.md)

---

## 系统架构与自研边界

<p align="center">
  <img src="docs/assets/diagrams/architecture_pipeline.svg" alt="Pygmalion Studio 系统架构与自研边界图" width="100%">
</p>

| 模块归属 | 代表组件与实现 | 许可说明 |
|---|---|---|
| **自研核心算法** | `SelfSplit` 分层、`LayerComposer` 遮挡补全、`MeshGenerator` 自动布点、`moc3` 编译器、Rust 2.5D 引擎与 XPBD 物理、`ParamMixer` | 本项目原创（AGPL-3.0） |
| **自研工程架构** | 纯原生 Rust/egui 6 模式工作台（含 `Ctrl+K` 命令面板、双主题、原生 RLE PSD）、Go 无头回环任务侧车、合规红线门禁 | 本项目原创（AGPL-3.0） |
| **第三方开源/按需模型** | `ISNet`（抠图前景）、`YuNet`（人脸检测）、`Kokoro / OpenVoice V2`（离线语音与克隆）、`egui` / `OpenCV` / `SciPy` | MIT / Apache-2.0 / BSD 等，详见 [license-policy.md](docs/license-policy.md) 与 [NOTICE](NOTICE) |
| **可选官方内核验收** | `live2d-py`（仅用于 `.moc3` 逐像素合规验收，内置 Live2D Cubism Core 属 Live2D Inc. 专有许可） | 不内置分发专有二进制；缺失时如实标为未验收 |

---

## 纯原生工作台与真实宿主兼容性

> 当前 `main` 分支已完成 **100% 纯原生桌面架构重构**（已彻底移除旧 Web 前端与 Tauri WebView，运行期零浏览器）。下方为 Nona 的 43 层 PSD 在纯原生工作台中的实机界面，以及早期导出包在第三方宿主中的导入验证：

<p align="center">
  <img src="docs/assets/screenshots/workbench.png" alt="Pygmalion Studio 纯原生 Rust 工作台加载 Nona 43 层实机截图" width="100%">
</p>

| 产物格式 | 支持情况 | 真实说明 |
|---|---|---|
| **RLE 分层 `.psd` + `layers.json`** | 全自动生成 | 原生 Rust 编码与 Python 均支持；可直接导入 Live2D Cubism 做画师精修 |
| **自研 `.moc3` + `.model3.json` + `physics3` + `Exp3` + `motion3` + `.vtube.json`** | 全自动编译 | 已在 Cubism 5.3 与 VTube Studio 实机导入验证；不伪造 `.cmo3` 专有工程格式 |
| **独立桌宠包 (`pet.json`) &amp; LayerIR** | 全自动打包 | 纯原生 2.5D 运行时直接驱动，支持 50 种内置离线音色、声音克隆与口型同步 |

<details>
<summary>查看历史导出模型在 Live2D Cubism 5.3 与 VTube Studio 中的实机导入截图</summary>
<br>

| Live2D Cubism 5.3 | VTube Studio |
|---|---|
| ![Live2D Cubism 5.3](docs/assets/screenshots/cubism-5.3.png) | ![VTube Studio](docs/assets/screenshots/vtube-studio.png) |

</details>

---

## 快速开始

### 1. 运行纯原生桌面工作台（推荐）

前置环境：Rust stable、Go 1.26+、Python 3.12+。

```bash
# 安装 Python 算法核心依赖
pip install -r requirements.txt

# 编译并启动纯原生 Rust/egui 工作台（支持 Ctrl+K 命令面板、拖放导入图片/PSD）
cargo run --release --manifest-path native/studio/Cargo.toml

# 也可直接无界面命令行测试 Nona 52 槽位分层或 RLE PSD 导出
python scripts/studio_segment_52.py --image docs/assets/demos/nona_input.png --output out/nona_seg
./native/studio/target/release/pygmalion-studio --psd out/nona_seg/layers.json out/nona_psd
```

### 2. 开发与回归测试

```bash
# 1. 红线与纯原生合规门禁（42 Rust / 60 Go / 13 P0 零 unwrap）
python3 scripts/check_native_redlines.py

# 2. Rust 原生工作台单元测试（83 项）
cargo test --locked --manifest-path native/studio/Cargo.toml

# 3. Go 无头计算侧车测试
cd api && go test -count=1 ./...

# 4. Python 分层、网格、绑定与导出回归（522 项）
python -m pytest -q drivers/live2d_runtime core live2d_builder scripts tests
```

---

## 当前已知限制与路线图

我们坚持以真实产物而非宣传口号衡量进度，当前明确存在以下待持续突破的边界：

- **复杂发型的极端视角接缝**：如 Nona 实测所示，齐耳短发在 `±28°` 极端转头+仰俯组合时前/后发交界仍存在局部水平接缝。
- **自动分层与商业画师的差距**：复杂多层配饰、紧贴下巴的领结或强遮挡长发仍需在工作台模式 1 配合图层右键菜单与局部补画精修。
- **平台与外设真机验收**：Linux Xvfb 与全栈自动化测试已通过；Windows 全新环境安装包、摄像头真机面捕与高刷屏交互手感待宿主机实测。
- **近期迭代**：关闭主窗口未保存二次确认弹窗、定时自动保存恢复、多视角一致性补全与更低成本的批量队列调度。

---

## 详细文档 · 参与贡献 · 致谢

- **算法与架构文档**：[智能分层与补全](docs/algorithms/intelligent-layering.md) · [自适应网格布点](docs/algorithms/mesh-generation.md) · [自动绑定与 2.5D/物理](docs/algorithms/rigging-and-25d.md) · [系统架构](docs/ARCHITECTURE.md) · [快速上手](docs/QUICKSTART.md) · [合规与许可说明](docs/license-policy.md) · [审计执行日志](docs/audit/EXECUTION_LOG.md)
- **参与贡献**：提交 PR 前请跑通上方 4 项回归命令，切勿提交模型权重、私有素材或密钥；提交即同意以 **AGPL-3.0** 分发贡献代码。
- **致谢**：感谢 `egui`、`OpenCV`、`SciPy`、`ISNet`、`YuNet`、`Kokoro`、`OpenVoice V2`、`live2d-py` 等开源社区与每一位反馈模型效果的创作者。
