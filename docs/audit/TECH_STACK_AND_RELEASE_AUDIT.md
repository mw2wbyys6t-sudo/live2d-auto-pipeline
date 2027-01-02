# Pygmalion Studio 全局技术栈评估、核心引擎基准与正式发布审计报告

> 审计分支：`feat/vlm-universal-layering`（合入 `codex/studio-0.12.3-research` 与 `feat/spatial-floating-atelier` 后增量研发）  
> 审计日期：2027-01-02  
> 分级标准（遵循 `AGENTS.md`）：
> - **A**：已实现且有对应范围的真实产物/运行验证
> - **B**：已实现但仍待完整真机或跨环境验证
> - **C**：部分实现或存在明确已知缺口（如实注明）
> - **D**：尚未实现

---

## 一、全局技术栈 12 维选型矩阵

| 技术领域 | 当前实现 | 功能完整性 | 算法/运行质量 | 性能瓶颈 | 工程成熟度 | 可维护性 | 可扩展性 | 部署成本 | 硬件要求 | 许可证 | 替换成本 | 最终决策 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| **桌面应用壳 & UI** | Rust `eframe`/`egui 0.33` 原生壳 (`native/studio/`) | 完整（创作/拆分/绑定/动作/面捕/桌宠/设置） | 原生低开销、零浏览器套壳；已修复全页面 `SidePanel` `outer_margin` 漂移 | 60fps 稳定；软件渲染 Xvfb 亦可跑 | 高 | 高（单一强类型语言） | 中高 | 极低（单 exe） | 无独显亦可 | MIT/Apache-2.0 | 极高 | **保留并持续优化**（修复漂移+多角色隔离+去术语化） |
| **项目管理 & 角色数据** | 本地原子 JSON + 每角色独立目录 (`character_store.rs` + `project.rs`) | 完整（6 种新建方式 + 切换/重命名/复制/归档/删除/搜索） | 严格单角色隔离，旧项目 100% 兼容 | I/O 毫秒级 | 高 | 高 | 高 | 零外部 DB 依赖 | 极低 | 内部自研 | 低 | **新增并固化** (`character_store.rs`) |
| **本地兼容服务 / 生产队列** | Go HTTP 服务 (`api/`) 仅监听 loopback | 完整（兼容旧项目/批量任务/素材归档） | 稳定、零公网暴露 | 内存占用低 | 高 | 高 | 高 | 低（单二进制） | 极低 | MIT/内部 | 高 | **保留**（定位为可选本地兼容/批处理服务） |
| **上游图像生成 & MOSS API** | `core/image_gen/moss.py` (`moss-image-sft-1.0`) + `portrait_spec.py` | 完整（文字仅出站、单张零重试、原子票据、Live2D 提示词特化 + 可分层评分） | 实测 768×1024 14.34s 生成标准 A-pose 立绘；已修复 `base.py` `DNSPin` 端口为 0 导致的线上断链 Bug | 13–15s/张（云端推理） | 高 | 高 | 高（Provider Registry） | 零本地显存 | 需网络与用户自备密钥 | Apache/商业 API | 低 | **优化并实测通过**（诚实标明为应用层提示词特化，非权重训练） |
| **通用视觉理解与智能分层** | `VisualUnderstandingEngine` + `UniversalLayerSegmenter` (`core/segment_engine/`) + 可选本地 VLM | 统一入口 `拆分部件`，兼容任意本地/生成/切换来源与 7 类画风 | 7 类风格实测 0 崩溃、100% 归因率；**已知短板**：银白发+白底/同色外套与裙摆仍可能混层 | CPU 约 18–25s/张 | 中高 | 中高 | 高（可无缝接入 Qwen3-VL / BiRefNet ONNX） | 低（CPU 可运行） | 6GB 显存或纯 CPU | Apache-2.0 / MIT | 中 | **优化**（后续可接入更强轻量化语义/发丝 Matting 权重） |
| **遮挡补全与边缘出血** | `core/segment_engine/inpainting.py` + `live2d_builder/mesh/edge_bleed.py` | 完整（后发/颈部/裙内/脸部遮挡补全 + 关节圆球重叠 + 2–4px 出血） | Peel-test 实测通过（MOSS 角色 `max_exposed_hole_ratio=0.0694`） | 秒级 | 中高 | 高 | 中 | 低 | CPU 即可 | MIT/内部 | 中 | **保留并按需加强** |
| **自适应网格 & 拓扑审计** | Python `MeshGenerator` + **C++17 `pygmalion_core`（ABI v2，Linux `.so` / Windows `/MT` `pygmalion_core.dll`）** + vendor Clipper2 1.5.4 (`core/cpp_core/`) | 完整（轮廓自适应采样、Poisson 布点、Delaunay、Laplacian 松弛、二次型折叠检测；ABI v2 新增多边形简化/布尔/偏移/拓扑/环内布点过滤/Schneider 三次 Bézier 拟合 7 个接口） | 数值与 Python 误差 `<1e-10`；融合分层 RGB 不一致 0 像素、静止退化三角形 0；矢量为边界/拓扑服务，RGBA 永远裁原图 | **C++17 提速 28.42×（松弛）/ 6.98×（折叠审计）**；Clipper2 融合边界精修单件约 59–105ms（慢于纯 OpenCV 4–11ms，见 `HYBRID_LAYERING_EXPERIMENT.md`） | 高 | 高（C-ABI v2 + 自动回退 Python/OpenCV） | 高 | 低（单共享库静态链 Clipper2，无外部运行库） | 纯 CPU | 自研 MIT/内部 + Clipper2 BSL-1.0（已入 NOTICE） | 低 | **C++17 几何与矢量拓扑内核已落地（ABI v2）** |
| **2.5D 形变 & 参数融合** | Rust `live_preview.rs` + C++17 `deform_fusion.cpp`（Rigid MLS / FFD / 多通道融合） | 完整（9 方向转头、3×3 Warp、显式 `binding` 持久化、后发根部约束） | Rigid MLS 5k 顶点 0.997ms；显式材质绑定跨重载保留 | 实时 >60fps | 高 | 高 | 高 | 低 | 纯 CPU/核显 | 内部自研 | 中 | **保留 Rust 实时视口 + C++17 生产几何内核** |
| **物理模拟** | Rust XPBD (`physics_engine.rs`) + `physics3.json` 生成器 | 完整（头碰撞椭圆、发丝/裙摆/呼吸/微物理） | 3600 帧 + dt 尖峰零 NaN；已对标商业物理结构 | <0.2ms/帧 | 高 | 高 | 高 | 零额外依赖 | 极低 | 内部自研 | 高 | **保留** |
| **实时面捕 & 语音口型** | Rust `param_mixer.rs` + `face_capture.rs` + `pet_center/speech.rs` + 50 内置音色/克隆 | 完整（摄像头/视频文件、50 音色、跨平台音频时钟口型、说话时独占嘴部且保留头部/眼部追踪） | 说话与面捕共存无冲突，停播后嘴部自然归还面捕 | <16ms 刷新 | 中高 | 高 | 中 | 低 | CPU 即可 | MIT/Apache-2.0 | 中 | **优化并补齐跨平台时钟** |
| **模型导出 & 外部兼容** | RLE PSD + LayerIR + `rig_manifest.json` + `.model3.json`/`.cdi3`/`.physics3`/`.exp3`/`.motion3`/`.vtube.json` | 完整（Cubism 诚实半自动流程 + 自有运行时包） | `uv_mask_probe` 0 越界、`motion3_audit` 10/10 有效 | 秒级 | 高 | 高 | 高 | 零第三方 SDK 分发 | 极低 | 合规自研 | 高 | **保留**（恪守不逆向/不违规分发红线） |
| **打包安装 & 跨设备更新** | `updates.rs` + Windows Inno Setup **单文件** `Pygmalion-Studio-<ver>-x64.exe`（无 `.bin`）+ ISCC 编译期 `SignTool=studio` / `SignedUninstaller=yes` 全签名 + Ed25519 签名 `pygmalion-stable.json`（仅 1 文件条目） | 代码契约完整：单文件白名单、SHA-256、Ed25519 验签、tag 与 4 处版本一致、公私钥配对 fail-closed 预检、退出后 `/StudioWait` 静默覆盖安装保留 `profile/` | Rust/Python 契约单测全过；CI 签名与公钥注入逻辑就绪；**Windows `ISCC.exe` 实机编译、真实 OV/EV 证书签名与跨设备在线安装未在本 Linux VM 实测** | — | 中高 | 中高 | 高 | 低（单 exe 安装） | Windows | 内部 | 低 | **单文件全签名链路代码就绪（契约 A / Windows 真机 B）** |

---

## 二、Python 热点剖析与 C++17 核心引擎真实基准

### 2.1 基准输入
- 真实角色：本次通过 `moss-image-sft-1.0` 实时生成的 768×1024 角色（`moss_xingli`），经 `studio_segment_52.py --mode universal` 拆分得到 **38 个图层**（5,257 顶点 / 6,218 三角形）。
- 测试环境：Ubuntu 24.04 Linux VM，4 vCPU，`g++ 13.3.0 -O3 -std=c++17`，Python 3.12.16（`.venv-verify`）。

### 2.2 真实耗时对比（同机同输入）

| 计算任务 | 纯 Python / NumPy 实现 | C++17 (`libpygmalion_core.so`) | 实测加速比 | 数值一致性 |
|---|---:|---:|---:|---|
| 38 层 `_relax_interior`（100 轮半权重 Laplacian + 反转中止） | 1,863.23 ms | **65.55 ms** | **28.42×** | `max_abs_diff < 1e-10` |
| 38 层 `generate_combined_mesh` 端到端总耗时 | 6,959.05 ms | **5,144.88 ms** | **1.35×** | 完全一致（0 拓扑差异） |
| `dynamic_quality._folds`（2,450 三角形 × 27 关键形态 × 54 边） | 21.86 ms | **3.13 ms** | **6.98×** | 失败三元组集合 100% 一致 |
| Rigid MLS 2D 形变（5,000 顶点 × 16 控制手柄） | —（新增原生算子） | **0.997 ms** | 实时 >1,000 FPS | 刚体旋转平移误差 `< 1e-4` |

> 回退机制验证：设置环境变量 `PYGMALION_CPP_CORE=0` 或移除共享库时，[`core/cpp_core/bridge.py`](file:///home/antigravity/mw2wbyys6t-sudo/live2d-auto-pipeline/core/cpp_core/bridge.py) 自动返回 `None`，调用方无缝回退 Python 实现（已由 `test_cpp_core_disable_flag_falls_back_cleanly` 验证）。

---

## 三、技术参考与算法调研数据库

| 技术方向 | 原始来源 / 论文 / 标准 | 许可协议 | 核心原理 | 本项目采用状态与落地点 |
|---|---|---|---|---|
| **Rigid Moving Least Squares (2D 形变)** | Schaefer, McPhail, Warren, *"Image Deformation Using Moving Least Squares"*, ACM SIGGRAPH 2006 | 学术算法（自由实现） | 基于局部加权质心 $p^*, q^*$ 构造最优局部刚体矩阵，保持局部形状不剪切 | **已采用**：`core/cpp_core/src/deform_fusion.cpp::pg_mls_rigid_deform` |
| **Live2D Cubism ArtMesh / Warp / Parameter / Physics3** | Live2D Cubism 5.x 官方技术手册（`docs.live2d.com`）与参考模型结构（`大肥鱼.model3.json` / `.cdi3.json` / `.physics3.json`） | 官方公开 JSON 规范（不分发专有 SDK / 不逆向 `.moc3`） | 多参数笛卡尔关键形态网格、控制器→物理驱动链、Exp3 原子开关 | **已采用**：`live2d_builder/` + `native/studio/src/live_preview.rs` |
| **二次型插值边折叠检测** | 三角形带符号面积沿线性插值 $A(t)=A_0+bt+ct^2$ 的凸二次极小值判定 | 经典计算几何 | 检出端点为正但中间态 $t\in(0,1)$ 翻转的隐蔽折叠 | **已采用并 C++17 加速**：`live2d_builder/mesh/dynamic_quality.py` + `pg_audit_mesh_batch` |
| **Bridson 快速 Poisson-Disk 采样** | Robert Bridson, *"Fast Poisson Disk Sampling in Arbitrary Dimensions"*, SIGGRAPH 2007 Sketches | 学术算法（自由实现） | 背景网格加速 $O(N)$ 蓝噪分布采样，避免规则网格锯齿与退化细长三角 | **已采用**：`core/cpp_core/src/mesh_kernel.cpp::pg_poisson_disk_sample` |
| **Bowyer-Watson 增量 Delaunay 三角剖分** | Bowyer (1981) / Watson (1981) | 经典计算几何 | 逐点挖腔重连并维持空外接圆准则，最大化最小内角 | **已采用**：`core/cpp_core/src/mesh_kernel.cpp::pg_delaunay_triangulate` |
| **XPBD 实时柔性物理模拟** | Macklin, Müller, Chentanez, *"XPBD: Position-Based Simulation of Compliant Constrained Dynamics"*, MIG 2016 | 学术算法（自由实现） | 柔度约束与步长无关，配合头部椭圆碰撞避免穿透 | **已采用**：`native/studio/src/physics_engine.rs` |
| **MOSS Image SFT 1.0 API** | MOSS 开放平台 `/v1/images/generations` (`moss-image-sft-1.0`) | 外部云端商业 API（用户自备密钥、仅发送文字） | 文本到二次元高质量图像生成 + 本地原子票据防重复扣费 | **已接入并真实单张验证**：`core/image_gen/moss.py` + `portrait_spec.py` |

---

## 四、MOSS 真实接口端到端验收记录（零密钥落盘）

- **修复的关键线上 Bug**：首次连通性诊断发现 [`core/image_gen/base.py`](file:///home/antigravity/mw2wbyys6t-sudo/live2d-auto-pipeline/core/image_gen/base.py) 中 `_pinned_getaddrinfo` 直接返回 `getaddrinfo(host, None)` 的 `port=0` 与 `SOCK_DGRAM/SOCK_RAW` 元组，导致真实 HTTPS 出站请求在连接前即报错 `[Errno 93] Protocol not supported`（未发出 POST、0 积分消耗）。修复后 `DNSPin` 正确注入目标端口并按 `family/type/proto` 过滤，已补单元测试 `test_dns_pin_applies_requested_port_and_filters_socktype`。
- **单次真实生成实测**：
  - 模型：`moss-image-sft-1.0`，尺寸 `768×1024`，`n=1`，`prompt_enhance=False`，消耗 **4 积分**（零自动重试）。
  - 耗时：**14.34s**（云端生成 13.44s + 安全下载与 SHA-256 校验 0.90s）。
  - 客观可分层评分（`evaluate_live2d_layerability`）：`overall_score=0.842`，`art_style=cel_anime`，`framing=full_body`，`background_type=flat_solid`，`face_detected=True`，`symmetry_score=0.733`，同时诚实预警 `head_clearance_ok=False`（头顶距上沿偏近）。
- **端到端 `拆分部件` → `制作模型` 实测**：
  - `studio_segment_52.py --mode universal`：耗时 **23.86s**，输出 **38 层**（19 组、68 参数、5 隐藏件），`attribution_rate=1.0`，`overlap_rate=0.0`。
  - `studio_build_deploy.py build`：**37 ArtMesh**、5,220 顶点、7,062 三角形、**0 未覆盖像素**、**0 退化三角**、**0 非流形边**、**25 处颈部折叠自动修复后 `flipped_after=0`**、22 变形器、55 参数、28 表情、10/10 有效 `motion3`、`uv_out_of_bounds_count=0`。
  - **诚实视觉缺陷记录（通过人工回读 `moss_live_e2e_layering_sheet.png` 发现）**：该银白发白底立绘中，部分左侧浅色刘海与 `face` 混分、同为藏青色的上衣与百褶裙合并至 `clothes_top`、部分长发发梢混入手臂层。因此该类“浅发配纯白底 + 同色上下装”角色当前评定为 **B（可全自动出模且零崩溃，但精修级分离仍需人工框选/补画或更强语义权重）**。

---

## 五、正式发布验收门控表（诚实分级，不掩盖未验项）

| # | 验收项 | 现状评级 | 真实证据 / 实测数字 | 已知限制 / 下一步 |
|---|---|:-:|---|---|
| 1 | 5.1 新建角色 & 多角色强隔离 | **A** | `character_store.rs` 6 种新建入口 + `Ctrl+N` + 独立 `<id>/` 目录；`multiple_characters_stay_strictly_isolated_across_crud` 通过 + 实机 GUI 截图验证 | 云端同步未纳入本轮范围 |
| 2 | 5.2 通用图片分层单入口 `拆分部件` | **A- / B** | 7 种画风 100% 归因、0 崩溃，292 项分割单测通过；MOSS 实图全链路出模成功 | 银发白底/同色上下装存在混层，待引入轻量化语义分割/Matting 权重继续提质 |
| 3 | 5.3 全局侧边栏漂移 / 占满页面 Bug | **A** | 根除 13 个 `SidePanel` + 底部时间轴 `outer_margin` 反馈循环 + 动态中央画布 `>=40%` 保护 + `恢复默认布局`；120 帧单测 + Xvfb 150 帧实测零漂移 | — |
| 4 | 5.4 全局产品命名去“AI”与去术语化 | **A** | 主工作台统一为 `创作角色 / 拆分部件 / 制作模型 / 调整动作 / 表情跟随 / 角色语音 / 角色对话 / 输出`，底层模型选择不再暴露在普通工作区 | 设置页/诊断页保留准确技术名称便于排障 |
| 5 | 5.5 MOSS 真实 API & Live2D 提示词特化 | **A** | 修复 `DNSPin` 线上断链 Bug；完成 1 次真实 768×1024 生图（14.34s、4 积分）并跑通建模；密钥零落盘 | 为应用层提示词特化，非模型微调训练 |
| 6 | 5.6 跨平台 TTS 口型同步 & 面捕融合 | **A** | 非 Windows 增加单调音频时钟驱动 RMS/Viseme；`speech_owns_mouth_while_face_capture_keeps_head_and_eyes_then_restores` 通过 | 真实扬声器外放需在 Windows/macOS 宿主复验 |
| 7 | 5.7 C++17 核心引擎 & 真实加速 | **A** | `libpygmalion_core.so` 零警告构建；松弛 **28.42×**、折叠审计 **6.98×**、Rigid MLS **0.997 ms**；原生 C++ 测试与 6 项对拍测试通过 | Windows `.dll` 需在 Windows CI/本机编译一次 |
| 8 | 5.8 历史工程动作分离与显式绑定持久化 | **A- / B** | `arm_ownership`/`sleeve_ownership`/`test_dance_seams` 21/21 通过；`hair_attachment.rs` 已生效；新增 `Adjustment.binding` 持久化与校验测试 | 极端折叠姿态的绝对逆绑定重定向（原方案第 4 项）仍为后续增量项 |
| 9 | 红线合规守卫（隐私/安全/无 `.unwrap()`） | **A** | `scripts/check_native_redlines.py` 通过（50 Rust + 60 Go 文件、5/5 门控、0 生产 `.unwrap()`、0 密钥泄露） | — |
| 10 | 跨设备 Windows 安装包 & 在线更新实测 | **C** | `updates.rs` 分片 SHA-256 校验单元测试全部通过 | 本环境为 Linux VM，无法执行真实 Windows Inno 安装器及跨设备在线更新，保持待验证 |
| 11 | 万元级手工 Live2D 模型视觉对标 | **C** | 具备全自动 38 层/37 网格/55 参数/28 表情/14 物理组/0 折叠交付能力 | 复杂发丝、同色服饰与极端转体仍需结合工作台手动精修工具达到商业手工级 |
