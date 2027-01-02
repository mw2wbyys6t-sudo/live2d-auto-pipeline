# 像素 + 矢量融合分层对照实验与工作流接入审计

- 审计日期：2027-01-02（Asia/Shanghai）
- 执行环境：Linux x86_64 沙箱（2 核 CPU、3.9 GiB 内存、无 swap），Python 3.12.16（`/tmp/venv-research312`）
- 审计口径：严格遵循 `/workspace/AGENTS.md`（A/B/C/D 证据分级、真实产物回读、不伪造真值、像素铁律、第三方许可核查）。
- 并行协作边界：本次未执行任何 `git add` / `git commit` / `git checkout` / `git restore` 等 Git 写操作；未改动 `docs/audit/EXECUTION_LOG.md`（由其他负责人维护，本文件即本问题的执行证据记录）；未改动 `core/segment_engine/universal_layering.py`；其他并行子代理对 `.github/`、`api/`、`desktop/`、`native/`、`core/config.py` 等的未提交改动保持原样。

---

## 1. 结论摘要

1. **生产选型**：在 `core/cpp_core` 内 vendor **Clipper2 1.5.4（BSL-1.0）** 并自研 C++17 几何内核（`src/vector_geometry.cpp`），通过 **ABI v2** C-ABI 暴露 7 个矢量几何接口，Python 侧由 `core/segment_engine/hybrid_vector.py` 封装并提供纯 Python/OpenCV/SciPy 回退。`potracer`（GPLv2+）与 `vtracer`（MIT OR Apache-2.0）**仅作为研究对照**出现在 `scripts/benchmark_hybrid_layering.py` 的函数内惰性 import 中，且默认关闭，不进 `core/`、不进 `requirements*`、不进安装包。
2. **像素铁律成立**：矢量只负责边界清理、简化、偏移、拓扑关系、重叠仲裁与网格布点/三角形过滤；RGBA 一律由 `cutout_rgba` 从源图裁切（RGB 逐像素等于源图，alpha = `min(源 alpha, 软归属因子)`）。本次 25 组全后端对照运行与 PSD 回读均实测 **非补全源像素 RGBA 不一致数 = 0**。
3. **向后兼容成立**：`scripts/studio_segment_52.py` 默认不传 `--boundary-refine` 时 `boundary_refine={"mode":"pixel","applied":false}`，与显式 `--boundary-refine pixel` 在真实 `nona_input.png` 上跑出的 **37 个图层 PNG 逐像素完全一致（0 个差异文件）**，`layers.json` 图层条目完全一致，且不导出 PSD（除非显式 `--export-psd`）。
4. **几何质量与代价的诚实结论**：融合内核（`clipper`）在 4 个合成用例中的 **Chamfer 距离**全部优于像素基线与 Potrace/VTracer（0.910 / 0.676 / 1.003 / 0.930 px，基线为 2.804 / 2.222 / 3.454 / 2.441 px），**Hausdorff 距离**从 50.6–89.4 px 降到稳定 7.0–10.3 px，内部孔洞与闭合拓扑保持完整，并输出三次 Bézier SVG 轮廓与矢量约束网格。代价是 **边界精修耗时约为纯 OpenCV `approxPolyDP` / 像素基线的 10–15 倍**（256² 下约 59–105 ms vs 4–11 ms），且在 2–3 px 极细发丝场景下 IoU 与 `approxPolyDP` / Potrace 互有胜负（发丝召回 0.8531 vs Potrace 0.9382）。VTracer 在 `filter_speckle=32` 下会严重丢失细发丝（召回跌至 0.571，Chamfer 9.434 px）。
5. **不宣称的事项**：本环境无 Windows/MSVC 实机、无 `py-moc3`、无 Cubism Editor/Viewer 宿主；**未做同素材 banana3 实测，不宣称达到 banana3 水平**。

---

## 2. 架构与像素铁律契约

### 2.1 数据流（接入点在 `LayerComposer` 之前）

```text
输入图像 RGBA
   │
   ├─ UniversalLayerSegmenter(vlm_backend='local') / SelfSplitSegmenter
   │      └─ part_masks（原始部件 bool mask，可含重叠）──────────────┐
   │                                                                │
   │   boundary_refine == "pixel"（默认）: 不触碰 part_masks ────────┤
   │   boundary_refine == "opencv": approxPolyDP 简化 ───────────────┤
   │   boundary_refine == "clipper":                                 │
   │      refine_layer_masks_hybrid()                                │
   │        1) 矢量/形态学去毛刺（Round 闭合 + 微半径 Round 开运算+面积保护）
   │        2) Clipper2 布尔并集清理自交 + RDP 闭合保 Hausdorff 简化 │
   │        3) 前后绘制顺序仲裁（front 赢重叠）+ 未认领源前景最近归属填补
   │      输出互斥 bool masks + review/contours_hybrid.svg + 报告 ───┤
   │                                                                ▼
   └──────────────────────────────────────────────► LayerComposer（原有流程不变：
                                                     RGBA 裁源图、amodal Laplace 补全、
                                                     拆分/子层、物理/表情/VTube 导出）
                                                       │
                                                       ├─ <layer>.png（图层 RGBA）
                                                       ├─ layers.json / summary.json
                                                       └─ --export-psd 时：<stem>.psd
                                                          （core.psd.creator.PSDCreator，psd-tools 生成）
```

- **为什么放在 `LayerComposer` 之前**：`LayerComposer` 自带 amodal 遮挡补全（本机实测 `laplace_harmonic`）、肢段拆分、表情子层合成、物理/VTube 导出。若在其后对最终图层做精修，会破坏已补全的隐藏区域；在 `part_masks` 阶段做边界与重叠归属精修，既清理了输入分割毛刺，又完整保留原有补全与后处理链路。
- **像素铁律实现**（`core/segment_engine/hybrid_vector.py`）：
  - `soft_alpha_factor(mask, feather_px=0.8)`：基于有符号距离场（SDF）的对称线性羽化，值域 `[0, 1]`，`soft >= 0.5` 等价原 bool mask。
  - `cutout_rgba(image_rgba, mask_or_alpha)`：`out[..., :3] = src[..., :3]`（所有像素无条件复制源 RGB）；`out[..., 3] = min(src_alpha, round(soft*255))`（`src_alpha==0` 处输出 alpha 恒为 0；源内部 146 alpha 半透明薄纱不会被压平为 255，实测输出薄纱均值保持 `146.0`）。
- **重叠仲裁规则**：`LayerComposer._drop_growth_into_front` 与 `_restore_edges` 的既有语义是**后绘制的前层（front）赢重叠**（`STANDARD_LAYER_ORDER` 索引 0 最靠后/back，越大越靠前/front）。`refine_layer_masks_hybrid` 按 `layer_order`（back-to-front）依次覆写 `best_owner` 实现前层优先，再对原前景并集中未被任何部件覆盖的像素按最近 owner 距离填补，保证源前景联合覆盖无洞。报告字段 `overlap_rule = "back_to_front_order_front_wins_nearest_fill_unclaimed"`。
  - 对照实验为保证公平，5 个后端统一调用同一个 `_shared_arbitrate`（同样 front 赢重叠 + 最近归属填补），因此各后端 `overlap_pixels_final` 全为 0；`overlap_pixels_after_refine_before_arb` 只是仲裁前各 mask 的交叠量（像素基线不做去重叠，重叠来自输入 mask 自身）。

### 2.2 网格与形变审计

- `build_vector_constrained_mesh`：轮廓点按 `contour_spacing` 采样、内部按 `interior_spacing` 布点，Delaunay 三角化后用矢量环做 **EvenOdd 奇偶规则过滤**（优先 `pg_filter_mesh_triangles` 排除内孔三角形，回退用 OpenCV 点环包含），返回 `engine`（`cpp_clipper2` 或 `python_scipy_opencv`）。
- `audit_deformation_folds`：对每组网格施加 3 组极端 keyform（① MLS 大拉弯上半部手柄、② 顶部 +65° / 底部 -25° 非对称扭转、③ 强 S 波横向剪切 + 横向压缩），用 C++ `audit_mesh_batch`（不可用时 NumPy 面积符号回退）统计翻转数 `keyform_fold_count`，分母为 `3 * n_tris` 得 `fold_rate`。**注意不同后端轮廓顶点不同导致 `n_tris` 不同，跨方法比较应看 `fold_rate`**。

---

## 3. 第三方代码与模型许可核查

本项目不涉及新模型权重/训练数据（未引入任何模型）；以下核查针对代码库与运行时库，全部读取本机实际 METADATA / LICENSE 文件（读取日期 2027-01-02）：

| 组件 | 版本 / 版本标识 | 来源与作者 | 实际许可证据 | 用途与限制 | 本机实测 / 体积 | 是否进生产分发 |
|---|---|---|---|---|---|---|
| **Clipper2** | tag `Clipper2_1.5.4`，commit `ef88ee97c0e759792e43a2b2d8072def6c9244e8`（1.5.4） | https://github.com/AngusJohnson/Clipper2 ，Angus Johnson | 上游 `LICENSE.txt`：**Boost Software License 1.0（BSL-1.0）**，Copyright Angus Johnson 2010-2025。允许商用/闭源/修改，源码副本需保留版权与许可声明（纯机器码目标代码按 BSL-1.0 条款免除附带全文义务，本包仍随 `NOTICE` 署名） | C++ 多边形布尔（union/inter/diff/xor）、Round/Miter/Square/Bevel 偏移、自交清理、PointInPolygon | vendor 目录 268 KiB（7 个头文件 + 3 个 `.cpp` + `LICENSE.txt`，文件 mtime `2027-01-02 22:25:38 +0800`）；编入 `libpygmalion_core.so`（Linux Release 301,016 B）；CMake 开启 `-O3 -Wall -Wextra -Wpedantic` 与 MSVC `/MT`、`/W4` | **是**（原样 vendor 编译进 `pygmalion_core` 动态库，单一原生二进制部署） |
| **potracer**（导入名 `potrace`） | 0.0.4 | https://github.com/tatarize/potrace ，Tatarize（Peter Selinger Potrace 1.16 纯 Python 移植） | METADATA `License: GPLv2+`；wheel 内 `dist-info/LICENSE` 为 **GPL-2.0 Version 2** 全文（GPL-2.0-or-later） | 仅研究对照：多边形轮廓追踪（`Bitmap` 构造内部 `np.invert`，传前景 mask 必须传 `np.logical_not(m)`；输出为像素角点坐标系，减 0.5 对齐像素中心后 IoU 最佳；`turdsize=32`、`alphamax=1.0`、`opticurve=True`、`opttolerance=0.2`） | 实测可用；纯 Python 实现，256² 单件边界耗时约 57–133 ms | **否**：GPLv2+ 与商业/闭源分发面冲突；纯 Python 性能与额外包部署亦不占优；只在本机研究脚本中惰性 import |
| **vtracer** | 1.1.0 | `Chris Tsang <tyt2y7@gmail.com>`，https://github.com/visioncortex/vtracer/ ，http://www.visioncortex.org/vtracer | METADATA `License: MIT OR Apache-2.0`（注意：**wheel 内未附独立 LICENSE 文件**，仅 METADATA 声明；如实记录） | 仅研究对照：Rust 整图光栅描摹器，bw/spline 模式（需喂黑墨 `(0,0,0,255)` / 白底 `(255,255,255,255)` 不透明 RGBA，`filter_speckle=32`），解析输出 `<path>` 的 SVG 命令并采样成环 | 实测可用，速度较快（20–84 ms）但细发丝断裂严重（thin recall 0.571） | **否（生产不用）**：许可本身宽松（MIT/Apache-2.0 双许可，非 GPL），不进生产的原因是①定位为整图描摹而非部件级边界精修，不提供归属拓扑/布尔仲裁/C-ABI 一体化；②对细长发丝/小碎部件敏感；③引入额外原生扩展wheel而现有 `pygmalion_core` 单库已覆盖需求 |
| **CGAL** | 未引入 | https://www.cgal.org | CGAL 多数模块为 GPL/LGPL 或商业双许可混合（几何核部分 GPL/商业双许可） | 曾评估用于布尔/偏移/网格，最终**不引入** | 未下载、未安装（0 本机资源占用） | **否**：重型模板头文件库、许可证模块混杂、显著增大 CMake 构建时间与 Windows 打包体积；所需布尔/偏移/RDP/拓扑已由 268 KiB BSL-1.0 Clipper2 + 自研 C++17 完整覆盖 |

登记与分发一致性：
- `core/cpp_core/third_party/clipper2/` 内保留上游 `LICENSE.txt`；根目录 `NOTICE` 追加 Clipper2 版本/commit/URL/版权与 **BSL-1.0 全文**；`docs/audit/THIRD_PARTY_LICENSES.md` 第 35 行新增对应条目（含 BSL-1.0 机器码目标代码条款说明）。
- `scripts/build_desktop_bundle.py` 核查结果（静态阅读 + 测试验证）：
  - `APP_DIRS` 含 `core`，因此 `core/segment_engine/hybrid_vector.py` 会随源码树进入 `app/`；
  - `release_copy_ignore` 对 `("core", "cpp_core")` 显式排除 `src`、`include`、`third_party`、`tests`、`build`、`__pycache__`，故 **Clipper2 C++ 源码不会被打进 `app/`**（避免触发 release_policy 的源码/开发文件拒绝规则），Windows 安装包只带预编译 `pygmalion_core.dll`；
  - `copy_license_bundle` 强制要求 `LICENSE` 与 `NOTICE` 同时存在，因此 `NOTICE` 中新增的 Clipper2 BSL-1.0 署名会随安装包分发；
  - `APP_FILES` 含 `scripts/studio_segment_52.py` 但**不含** `scripts/benchmark_hybrid_layering.py`，故研究后端 import 代码不进安装包。
- 静态红线自检（命令与结果见第 7 节）：
  - `core/**` 与 `scripts/studio_segment_52.py` 中 `^\s*(import|from)\s+(potrace|potracer|vtracer)` 匹配数为 **0**；
  - `requirements*.txt` 中 `potrace` / `potracer` / `vtracer` 匹配数为 **0**；
  - benchmark 中 5 处 `potrace` / `vtracer` import 全部位于函数体内（缩进 4 或 8 空格），并由 `_probe_research_backends(include)` / `research_available` 门控，`include` 仅在 `--include-research-backends` 传入时为 True。

---

## 4. 新增 C-ABI（ABI v2）与 Python API

### 4.1 C-ABI 精确签名（`core/cpp_core/include/pygmalion_core.h`，`PG_CORE_ABI_VERSION = 2u`）

全部函数 `extern "C"`、`__declspec(dllexport)`（Windows）/ `visibility("default")`（Linux）；内部全部 `try/catch` 捕获异常并返回负错误码，**不跨 ABI 边界抛异常**。

统一错误码：`-1` 空指针/非法参数；`-2` 环长非正或环长总和与点数不一致；`-3` 坐标非有限或 `|坐标| > 1e9`；`-4` 输出容量不足（`pg_polygons_boolean` / `pg_polygons_offset` 支持查询模式返回所需总顶点数）；`-99` 未预期异常。

```c
/* 1. 闭合环去重 + TrimCollinear + 保 Hausdorff 闭合 RDP 简化；返回 >=3 顶点数或负错误码 */
PG_API int32_t pg_polygon_simplify(
    const double* pts, int32_t n_pts, double epsilon,
    double* out_pts, int32_t max_out);

/* 2. ClipperD 多边形布尔；op: 0 union / 1 inter / 2 diff / 3 xor；
 * fill_rule: 0 NonZero / 1 EvenOdd / 2 Positive / 3 Negative；precision: 0..8（本层用 3）；
 * 查询模式 out_xy=NULL 或 out_ring_lengths=NULL；成功返回输出环数（>=0） */
PG_API int32_t pg_polygons_boolean(
    const double* xy_a, const int32_t* ring_lengths_a, int32_t n_rings_a,
    const double* xy_b, const int32_t* ring_lengths_b, int32_t n_rings_b,
    int32_t op, int32_t fill_rule, int32_t precision,
    double* out_xy, int32_t max_out_verts,
    int32_t* out_ring_lengths, int32_t max_out_rings, int32_t* out_total_verts);

/* 3. Clipper2 InflatePaths 偏移；join_type: 0 Round / 1 Miter / 2 Square / 3 Bevel；
 * 返回环数或负错误码 */
PG_API int32_t pg_polygons_offset(
    const double* xy, const int32_t* ring_lengths, int32_t n_rings,
    double delta, int32_t join_type, double miter_limit, int32_t fill_rule,
    double* out_xy, int32_t max_out_verts,
    int32_t* out_ring_lengths, int32_t max_out_rings, int32_t* out_total_verts);

/* 4. 多部件拓扑矩阵；relation: 0 分离 / 1 i 包含 j / 2 i 在 j 内 / 3 重叠 / 4 邻接(<=contact_tol) / 5 自身；
 * 返回 0 成功或负错误码 */
PG_API int32_t pg_polygon_topology(
    const double* xy, const int32_t* ring_lengths, int32_t total_rings,
    const int32_t* part_ring_offsets, int32_t n_parts,
    double area_eps, double contact_tol,
    double* out_areas, double* out_inter_area,
    double* out_overlap_ratio, int32_t* out_relation);

/* 5. Schneider (Graphics Gems 1990) 三次 Bézier 拟合：最小二乘 + Newton-Raphson 重参数化 +
 * 真实点到曲线最大距离校验；闭合环在 pts[0] 接缝保持 C1 连续；每段 8 double (P0x,P0y,C1x,C1y,C2x,C2y,P3x,P3y)；
 * 相邻段 P0 == 前段 P3 精确相等；返回段数或负错误码 */
PG_API int32_t pg_fit_bezier(
    const double* pts, int32_t n_pts, int32_t is_closed,
    double max_error, int32_t max_iterations,
    double* out_beziers, int32_t max_segments);

/* 6. Clipper2 PointInPolygon；fill_rule: 0 NonZero（按环有向面积符号定绕向） / 1 EvenOdd；
 * 边界点算 inside（out_inside=1）；返回 0 成功或负错误码 */
PG_API int32_t pg_points_in_rings(
    const double* pts, int32_t n_pts,
    const double* poly_xy, const int32_t* ring_lengths, int32_t n_rings,
    int32_t fill_rule, uint8_t* out_inside);

/* 7. Live2D 网格三角形过滤（固定 EvenOdd 使内孔排除与绕向无关）；
 * mode: 0 质心在环内即保留 / 1 质心且 3 顶点均在环内才保留；不重排三角形；
 * 返回保留三角形数（>=0）或负错误码 */
PG_API int32_t pg_filter_mesh_triangles(
    const double* verts, int32_t n_verts,
    const int32_t* tris, int32_t n_tris,
    const double* poly_xy, const int32_t* ring_lengths, int32_t n_rings,
    int32_t mode, uint8_t* out_keep);
```

Python ctypes 封装位于 `core/cpp_core/bridge.py`（`bridge._ABI_VERSION = 2`），导出 `core/cpp_core/__init__.py`：
`polygon_simplify, polygons_boolean, polygons_union, polygons_offset, polygon_topology, fit_bezier, points_in_rings, filter_mesh_triangles`。
当动态库缺失、ABI 版本不符、`PYGMALION_CPP_CORE=0` 或 C 返回负值时，Python 封装返回 `None`，上层 `hybrid_vector` 自动走 OpenCV/SciPy 回退。

### 4.2 Python API 与 `studio_segment_52.py` 接入参数

`core/segment_engine/hybrid_vector.py` 公开接口（实测 `inspect.signature`）：

- `normalize_boundary_method(method: str) -> str`：规范名 `pixel` / `opencv` / `clipper`，兼容别名 `pixel_only`、`opencv_approx`、`opencv_approx_polydp`、`clipper_hybrid`、`hybrid_clipper_cpp`。
- `soft_alpha_factor(clean_mask, feather_px=0.8)`
- `cutout_rgba(image_rgba, mask_or_alpha)`
- `refine_mask_hybrid(mask, *, method='clipper', simplify_epsilon=1.0, offset_px=None, min_area_px=8.0, feather_px=0.8, protect_offset=False, close_px=None)`
  - 去毛刺默认策略（迭代后定型）：Round 闭合半径 `close_px = clip(0.014*sqrt(area), 1.4, 2.0)`，小半径 Round 开运算 `offset_px = 0.7`；若开运算导致面积保持率 `< 70%` 则跳过开运算并记录 `offset_skipped_thin=True`（保护细发丝）；小面积部件（`< protect_small_area` 面积保护或 `area` 较小时见 `refine_layer_masks_hybrid`）由上层传 `offset_px=0, close_px=0`。显式 `protect_offset=True` 同时关闭开/闭运算；`offset_px` 与 `close_px` 独立可控。
  - 返回 `{"mask": bool, "soft": float32[0,1], "rings": [...], "meta": {...}}`，`rings` 按 `abs(有向面积)` 从大到小排序（最大环为外轮廓，便于外部取主轮廓）。
- `polygon_topology(parts_rings, *, area_eps=1.0, contact_tol=1.5)`：优先 C++（含 `relation` 邻接/包含码与精确交面积），回退 `python_opencv`（面积/重叠/包含近似，不区分邻接码——实测 `PYGMALION_CPP_CORE=0` 下邻接样本关系码为重叠而非 `RELATION_ADJACENT`，属已知回退能力差异）。
- `refine_layer_masks_hybrid(image_rgba, masks, *, method='clipper', simplify_epsilon=1.0, offset_px=None, min_area_px=8.0, feather_px=0.8, arbitrate=True, layer_order=None, protect_small_area=1200, return_soft=False)`：默认返回互斥 bool mask 字典；`return_soft=True` 返回 uint8 软 alpha（仍由 `cutout_rgba` 裁源图）。
- `fit_bezier_segments(poly, *, max_error=1.0, is_closed=True, max_iterations=4)`、`beziers_to_svg_path(...)`、`rings_to_svg_d(...)`、`mask_to_svg_d(...)`、`parts_to_svg(...)`（输出 `fill-rule="evenodd"` 三次 Bézier `<path>` SVG）。
- `build_vector_constrained_mesh(...)`、`mls_rigid_deform_safe(...)`、`audit_deformation_folds(...)`。

`scripts/studio_segment_52.py`：
- `run_segment_52(..., boundary_refine=None, export_psd: bool = False, psd_path=None)`：
  - `boundary_refine=None`（默认）时完全跳过精修，`summary["boundary_refine"] = {"mode": "pixel", "applied": False}`；传入 `pixel` 显式关闭；`opencv` / `clipper` 在 `LayerComposer` 前精修 `part_masks`。
  - `clipper` 模式额外写 `<output>/review/contours_hybrid.svg` 与 `summary["boundary_refine"]`（含 `engine`、`parts`、`overlap_pixels_before`、`contested_pixels_resolved`、`unclaimed_filled_px`、`topology_overlapping_pairs`、`per_part` 面积/顶点数与 `elapsed_ms`）。
  - `export_psd=True` 时调用 `core.psd.creator.PSDCreator().create_psd(...)` 按 `layers.json` 顺序及 `visible` / `opacity` 导出 `<output>/<stem>.psd`（或指定 `psd_path`），`summary["psd_path"]` 记录路径、`summary["psd_export"]` 记录结果。未开启时 `summary` 不含 `"psd_path"`。
- CLI 新增 `--boundary-refine {pixel,pixel_only,opencv,opencv_approx,clipper,clipper_hybrid}`（default `None`）与 `--export-psd`。**仅在用户显式传参时**向 `run_segment_52` 转发 `boundary_refine` / `export_psd` kwargs，以保持既有测试 `test_cli_forwards_requested_strategy` 对 kwargs 严格相等断言的兼容性。

---

## 5. 实验环境与可复现命令

### 5.1 本机资源实测

| 项目 | 实测值 |
|---|---|
| OS / Kernel | `Linux all-in-one-104-vci-8q9gp 5.15.120.byteatom-ck.21-sign #1 SMP Thu Nov 26 10:02:13 UTC 2026 x86_64`；glibc `2.39` |
| CPU | Intel(R) Xeon(R) Platinum 8260 CPU @ 2.40GHz，逻辑 CPU 2（1 socket × 1 core × 2 threads），KVM 虚拟化，支持 AVX2/AVX512 |
| 内存 | 总计 `3.9 GiB`，Swap `0B`（运行前 used 约 2.8 GiB，available 约 1.1 GiB；所有大任务串行执行避免 OOM） |
| 编译器 / 构建 | `g++ (Ubuntu 13.3.0-6ubuntu2~24.04.2) 13.3.0`；`cmake version 3.28.3`；构建类型 `Release`（原生断言由项目内 `CHECK` 保持激活） |
| Python / 数值库 | Python `3.12.16`（GCC 13.3.0 编译），NumPy `2.6.0`，OpenCV `5.1.0`（opencv-python-headless `5.1.0.95`），SciPy `1.18.1`，Pillow，psd-tools `1.29.0`（MIT） |
| 研究库（仅 venv 中用于对照） | potracer `0.0.4`，vtracer `1.1.0`；venv 内无 `yaml`、无 `py-moc3` |
| 原生库 | `core/cpp_core/build/libpygmalion_core.so`（301,016 B）；另做独立干净构建 `/tmp/cpp_core_ci_build/` 验证可复现性 |

### 5.2 完整执行命令、退出码与产物位置（全部为真实运行结果）

所有实验产物、日志与构建缓存均写入 `/tmp`，仓库内不留实验 PNG/PSD/JSON。下列命令工作目录均为 `/workspace`。

| 序号 | 命令（`PYTHONPATH=.` 或环境变量已注明） | 退出码 | 耗时 | 结果数量 / 摘要 | 日志与产物位置 |
|---|---|---|---|---|---|
| E1 | TDD RED：在实现 `vector_geometry.cpp` 前将新测试链入 CMake 并 `cmake --build` | 非 0（链接失败，符合预期 RED） | — | 链接报 `undefined reference to pg_fit_bezier / pg_polygons_offset / ...` | `/tmp/hybrid_cmake_red.log` |
| E2 | `cmake -S core/cpp_core -B core/cpp_core/build -DCMAKE_BUILD_TYPE=Release && cmake --build core/cpp_core/build -j2`（GREEN） | 0 | — | 生成 `libpygmalion_core.so` 与 `test_cpp_core` | `/tmp/hybrid_cmake_cfg.log`、`/tmp/hybrid_cmake_build.log` |
| E3 | 独立干净目录复现：`cmake -S core/cpp_core -B /tmp/cpp_core_ci_build -DCMAKE_BUILD_TYPE=Release && cmake --build /tmp/cpp_core_ci_build -j2 && /tmp/cpp_core_ci_build/test_cpp_core` | **0** | 秒级（增量源码全量编译） | 原生输出：`ALL C++17 CORE TESTS PASSED (ABI v2, Release CHECK active)` | `/tmp/cpp_ci_cfg.log`、`/tmp/cpp_ci_build.log`、`/tmp/cpp_ci_test.log` |
| E4 | `./core/cpp_core/build/test_cpp_core` | **0** | <1s | 同上，`ALL C++17 CORE TESTS PASSED` | `/tmp/cpp_native_test.log` |
| E5 | `PYTHONPATH=. /tmp/venv-research312/bin/python scripts/benchmark_hybrid_layering.py --output /tmp/hybrid_bench_results --include-research-backends` | **0** | 脚本总耗时 `7.406 s`（汇总表四舍五入 `7.41 s`） | 5 用例 × 5 后端 = 25 组：**ok=25, skipped=0, error=0**；结束时 `sys.modules` 含 `["potrace","vtracer"]` | 日志 `/tmp/hybrid_bench_full.log`；产物 `/tmp/hybrid_bench_results/{results.json,summary_tables.md,metrics.csv,previews/*.png(25张)}` |
| E6 | 默认模式（不传 `--include-research-backends`）：`PYTHONPATH=. /tmp/venv-research312/bin/python scripts/benchmark_hybrid_layering.py --output /tmp/hybrid_bench_default_no_research` | **0** | 脚本总耗时 `4.334 s` | 5 用例 × 5 后端 = 25 组：**ok=15, skipped=10, error=0**；`research_modules_loaded_at_end == []`；跳过原因 `disabled: --include-research-backends not passed (default False)` | 日志 `/tmp/hybrid_bench_default.log`；产物 `/tmp/hybrid_bench_default_no_research/` |
| E6b | 交叉核验 E5 与 E6 的三个非研究后端全部**非耗时指标**（IoU/Chamfer/Hausdorff/alpha/fold/overlap 等） | 0 | — | **完全一致（True）**；证明研究后端开关不影响生产后端数值结果 | 核验脚本 stdout（第 5.2 节上方记录） |
| E7 | `PYTHONPATH=. /tmp/venv-research312/bin/python scripts/studio_segment_52.py --image docs/assets/demos/nona_input.png --output /tmp/hybrid_nona_pixel --mode universal --vlm-backend local --boundary-refine pixel` | **0** | 子进程墙钟 `6.366 s`；`summary.elapsed_sec = 5.443` | 37 图层；`boundary_refine={"mode":"pixel","applied":false}` | 日志 `/tmp/hybrid_nona_pixel.log`；产物 `/tmp/hybrid_nona_pixel/` |
| E8 | 同上但不传 `--boundary-refine`，加 `--export-psd`，输出 `/tmp/hybrid_nona_default` | **0** | 子进程墙钟 `8.080 s`；`summary.elapsed_sec = 5.447` | 37 图层；`boundary_refine={"mode":"pixel","applied":false}`；生成 `nona_input.psd` | 日志 `/tmp/hybrid_nona_default.log`；产物 `/tmp/hybrid_nona_default/` |
| E7b | 比较 E7 与 E8 的 `layers.json` 与全部图层 PNG | 0 | — | `layers.json` 图层条目列表 `==` 为 True；37 个图层 PNG 中**不同文件数 = 0**（像素级完全一致） | Python 比对输出 |
| E9 | `PYTHONPATH=. /tmp/venv-research312/bin/python scripts/studio_segment_52.py --image docs/assets/demos/nona_input.png --output /tmp/hybrid_nona_clipper --mode universal --vlm-backend local --boundary-refine clipper --export-psd` | **0** | 子进程墙钟 `9.073 s`；`summary.elapsed_sec = 6.456`（其中 `boundary_refine.elapsed_ms = 631.962`） | 37 图层；`engine = cpp_clipper2`；生成 `nona_input.psd`（3,041,430 B）与 `review/contours_hybrid.svg` | 日志 `/tmp/hybrid_nona_clipper.log`；产物 `/tmp/hybrid_nona_clipper/` |
| E10 | PSD / provenance / RGB / SVG / Live2D MeshGenerator 回读脚本：`PYTHONPATH=. /tmp/venv-research312/bin/python /tmp/nona_psd_mesh_audit.py` | **0** | 秒级 | 37/37 PSD 层与 PNG 逐字节相等；非补全源像素 RGBA 不一致数 0；详见第 6.4 节 | 脚本 `/tmp/nona_psd_mesh_audit.py`；报告 `/tmp/nona_psd_mesh_audit.json`；日志 `/tmp/nona_psd_mesh_audit.log` |
| E11 | `PYTHONPATH=. /tmp/venv-research312/bin/python -m pytest -q live2d_builder/mesh live2d_builder/test_clipping.py live2d_builder/bones/test_bone_weights.py` | **0** | `1.51 s` | **34 passed** | `/tmp/pytest_live2d.log` |
| E12 | `PYTHONPATH=. /tmp/venv-research312/bin/python -m pytest -q core/cpp_core/test_cpp_core.py tests/unit/test_hybrid_vector.py scripts/test_build_desktop_bundle_prune.py scripts/test_studio_segment_52_completion.py`（在测试文件加 `skipif` 后复跑） | **0** | `3.05 s` | **65 passed**, 1 warning（`core/psd/creator.py:214 DeprecationWarning: PSDImage._record is deprecated; use PSDImage.low_level`，既有代码产生，与本次精修无关） | `/tmp/pytest_final_all.log`（首次同组合亦 65 passed / 3.24s，见 `/tmp/pytest_core_hybrid.log`） |
| E13 | `PYGMALION_CPP_CORE=0 PYTHONPATH=. /tmp/venv-research312/bin/python -m pytest -q tests/unit/test_hybrid_vector.py` | **0** | `1.75 s` | **5 passed, 3 skipped**（3 个显式断言原生 C++ 引擎/拓扑的用例通过 `@requires_native_cpp` 在显式禁用 C++ 时跳过；含完整 `test_fallback_without_cpp_library_still_works` 回退测试通过） | `/tmp/pytest_hv_off.log`；默认开启 C++ 时同文件 `8 passed`（`/tmp/pytest_hv_on.log`） |

---

## 6. 真实实验指标与产物回读

### 6.1 合成与真实图对照实验设置（统一公平条件）

所有后端共用：
- `feather_px = 0.8`（SDF 软归属羽化）、`simplify_epsilon = 1.2 px`（矢量简化 epsilon；`pixel` 基线不做矢量简化，保留原始像素边界）、`min_area_px = 32.0`（同步用作 Potrace `turdsize=32` 与 VTracer `filter_speckle=32`，公平去碎岛）。
- 裁切统一 `hv.cutout_rgba` + `hv.soft_alpha_factor`，多部件统一 `_shared_arbitrate`（front 赢重叠 + 未认领源前景最近填补）。
- 合成参考真值 = **加噪/加毛刺之前**构建的无噪干净几何 mask（遮挡多部件用例为无重叠可见归属划分），源 alpha = 干净羽化 alpha（`alpha_clean`）叠加内部 146 alpha 半透明薄纱。
- 指标定义：
  - `IoU(GT)`：各部件与干净真值 IoU 的宏平均；`Chamfer(GT)` / `Hausdorff(GT)`：基于 `cv2.RETR_LIST, CHAIN_APPROX_NONE` 全部内外轮廓像素点双向 `cKDTree` 距离（Chamfer 为双向均值之半，Hausdorff 为双向最大值），各部件取均值。
  - `IoU(in)`（`consistency_iou_vs_input_mean`）：与输入分割 mask 的一致性，**不是精度真值**。
  - `Thin recall`：干净真值中窄结构（细发梢/细肢干腐蚀核）被预测 mask 覆盖的比例。
  - `AlphaMAE(clean)` / `AlphaMAE(src)`：合成 `alpha_clean`（纯实心无薄纱时与 `src` 相同）或源 alpha 与合成图层 alpha 的全画布 MAE（0–255）。
  - `RGB MAE(in)`（`rgb_mae_interior_solid`）：腐蚀 4px 内部实心且源 alpha=255、合成 alpha=255 像素上的 RGB MAE（检验是否重绘颜色）。
  - `solid_interior_alpha_coverage`：上述内部实心区域中输出 alpha 达到满覆盖的比例（衡量几何覆盖保持，不受重绘颜色混淆）。
  - 额外核验指标（存于 `results.json`，全部 25 组实测）：`layer_rgb_mismatch_px_on_alpha_gt0`（每个切图图层中 alpha>0 像素 RGB 与源图不同的像素总数）= **0**；`degenerate_rest_count`（静止网格退化三角形数）= **0**。

### 6.2 合成用例完整指标表（数据取自 `/tmp/hybrid_bench_results/results.json` 22:53:57 运行）

#### Case 1 `synth_holes_burrs_s2027`（seed=2027：双内孔有机轮廓 + 44 处毛刺/凹口 + 18 个碎岛 + 146 alpha 半透明薄纱）

| 后端 | IoU(GT) | IoU(in) | Chamfer px ↓ | Hausdorff px ↓ | Area/In | Perim/In | Thin recall | AlphaMAE(clean) | RGB MAE(in) | 实心区 alpha 覆盖 | 翻转数 | Fold rate | n_tris | 边界 ms | 裁切仲裁 ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `pixel_baseline` | 0.9681 | 0.9864 | 2.804 | 58.600 | 0.9951 | 0.8224 | 0.8971 | 3.19 | 0.0000 | 0.9975 | 46 | 0.0918 | 167 | 6.8 | 28.9 |
| `opencv_approx_polydp` | 0.9612 | 0.9701 | 1.097 | 7.071 | 0.9786 | 0.8504 | 0.8020 | 3.86 | 0.0000 | 0.9943 | 54 | 0.1000 | 180 | 4.2 | 16.6 |
| **`hybrid_clipper_cpp`** | **0.9693** | 0.9650 | **0.910** | **7.000** | 0.9901 | **0.7223** | 0.8436 | 3.06 | 0.0000 | **0.9988** | 45 | 0.0955 | 157 | 58.6 | 16.9 |
| `research_potrace` | 0.9629 | 0.9666 | 1.106 | 7.071 | 1.0009 | 0.8337 | 0.8930 | 2.83 | 0.0000 | 0.9975 | 47 | 0.0906 | 173 | 57.1 | 17.0 |
| `research_vtracer` | 0.9533 | 0.9482 | 1.289 | 7.810 | 1.0098 | 0.7677 | 0.8668 | 2.55 | 0.0000 | 0.9986 | 44 | 0.0848 | 173 | 32.3 | 17.4 |

- 亮点：hybrid 的 IoU(GT) 最高（0.9693），Chamfer 最小（0.910 px，比 pixel 基线降低 67.5%），Hausdorff 从 58.6 降至 7.0，周长比 0.7223 最光滑，内部实心 alpha 覆盖 0.9988 最高，且保留了双内孔。
- 薄纱保护：内部半透明区输出 alpha 均值 / 源 alpha 均值在全部 5 个后端均为 `[146.0, 146.0]`（未被矢量填充压平为 255）。

#### Case 2 `synth_thin_strands_s2028`（seed=2028：4 条宽 2~3px 弯曲渐细发梢/细长肢体 + 头部主体 + 独立圆点饰品）

| 后端 | IoU(GT) | IoU(in) | Chamfer px ↓ | Hausdorff px ↓ | Area/In | Perim/In | Thin recall | AlphaMAE(clean) | RGB MAE(in) | 实心区 alpha 覆盖 | 翻转数 | Fold rate | n_tris | 边界 ms | 裁切仲裁 ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `pixel_baseline` | 0.9243 | 0.9610 | 2.222 | 70.007 | 0.9670 | 0.8074 | 0.8602 | 4.86 | 0.0000 | 0.9990 | 44 | 0.1183 | 124 | 7.6 | 20.0 |
| `opencv_approx_polydp` | **0.9293** | 0.9279 | **0.656** | **7.000** | 0.9627 | 0.8055 | 0.8647 | 4.58 | 0.0000 | 0.9980 | 47 | 0.1187 | 132 | 5.1 | 16.7 |
| **`hybrid_clipper_cpp`** | 0.9240 | 0.9232 | **0.676** | **7.000** | 0.9644 | **0.7598** | 0.8531 | 4.59 | 0.0000 | **0.9993** | 48 | 0.1280 | 125 | 78.8 | 17.1 |
| `research_potrace` | 0.9141 | 0.9103 | 0.814 | 7.071 | 1.0176 | 0.7914 | **0.9382** | 3.59 | 0.0000 | 0.9997 | 50 | 0.1217 | 137 | 73.3 | 17.1 |
| `research_vtracer` | 0.8294 | 0.8087 | 9.434 | 70.406 | 0.9171 | 0.4251 | 0.5710 | 6.33 | 0.0000 | 0.9941 | 34 | 0.1156 | 98 | 20.6 | 15.1 |

- 诚实 tradeoff：在 2–3 px 极细发丝上，`opencv_approx_polydp` 的 IoU(GT)（0.9293）与 Chamfer（0.656）略优于 hybrid（0.9240 / 0.676），Potrace 的细发丝召回最高（0.9382 vs hybrid 0.8531、pixel 0.8602）。hybrid 的优势是 Hausdorff 稳定在 7.0、周长比最低（0.7598，抖动毛刺最少）与内部覆盖最完整（0.9993）。
- VTracer 在 `filter_speckle=32` 下严重损伤细发丝：thin recall 仅 0.5710，Chamfer 9.434 px，周长比掉到 0.4251（轮廓周长近乎腰斩）。

#### Case 3 `synth_occlusion_overlap_s2029`（seed=2029：后层头发 / 中层躯干 / 前层手臂三部件遮挡重叠 + 毛刺 + 条纹纹理）

输入归属 mask 本身存在 **9,835 px** 重叠。所有后端精修后、统一仲裁前重叠分别为：pixel 9,814、opencv 9,763、hybrid 9,886、Potrace 10,101、VTracer 10,317 px；经同一 front-wins 仲裁后 **全部降为 0**，未认领填补像素分别为 149 / 100 / 92 / 1 / 8 px（hybrid 仅填补 92 px 即恢复完整可见划分）。

| 后端 | IoU(GT) | IoU(in) | Chamfer px ↓ | Hausdorff px ↓ | Area/In | Perim/In | Thin recall | AlphaMAE(clean) | RGB MAE(in) | 实心区 alpha 覆盖 | 翻转数 | Fold rate | n_tris | 边界 ms | 裁切仲裁 ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `pixel_baseline` | 0.9296 | 0.7204 | 3.454 | 89.353 | 0.7360 | 0.9811 | 0.9167 | 2.90 | 0.0000 | 0.9357 | 65 | 0.0824 | 263 | 11.5 | 48.8 |
| `opencv_approx_polydp` | 0.9220 | 0.7150 | 1.012 | 10.365 | 0.7288 | 1.0471 | 0.9205 | 2.94 | 0.0000 | 0.9319 | 97 | 0.1258 | 257 | 9.4 | 47.1 |
| **`hybrid_clipper_cpp`** | 0.9234 | 0.7060 | **1.003** | **10.268** | 0.7368 | **0.9627** | 0.9366 | 2.53 | 0.0000 | 0.9397 | 96 | 0.1322 | 242 | 104.8 | 46.4 |
| `research_potrace` | 0.9076 | 0.6901 | 1.246 | 10.721 | 0.7569 | 1.0122 | 0.9450 | 2.28 | 0.0000 | 0.9395 | 86 | 0.1204 | 238 | 96.2 | 47.3 |
| `research_vtracer` | 0.8868 | 0.6698 | 1.430 | 11.089 | 0.7722 | 0.9519 | 0.9603 | 1.79 | 0.0000 | 0.9422 | 95 | 0.1213 | 261 | 65.8 | 49.7 |

- 说明：此用例真值是无重叠可见归属划分，而输入 mask 含 9,835 px 重叠，因此 `IoU(in)`（~0.71）与 `Area/In`（~0.73）偏低是**去除重叠回归可见真值**的正常表现；pixel 基线因保留输入 mask 重叠并由仲裁按 back 侧填补/保留，偶然 IoU(GT)=0.9296 略高于 hybrid 0.9234，但其 Chamfer（3.454 vs 1.003）和 Hausdorff（89.35 vs 10.27）明显更差（锯齿毛刺远多）。`veil_alpha_mean_out_vs_src` 在本用例为 `[144.65, 146.0]`（因边界归属变化导致薄纱区平均 alpha 微降 1.35/255，非重绘）。

#### Case 4 `synth_star_concave_s2030`（seed=2030：7 瓣深凹星形（凹深 ~32px）+ 中心孔洞 + 48 处锯齿 + 碎岛）

| 后端 | IoU(GT) | IoU(in) | Chamfer px ↓ | Hausdorff px ↓ | Area/In | Perim/In | Thin recall | AlphaMAE(clean) | RGB MAE(in) | 实心区 alpha 覆盖 | 翻转数 | Fold rate | n_tris | 边界 ms | 裁切仲裁 ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `pixel_baseline` | **0.9317** | 0.9708 | 2.441 | 50.606 | 0.9896 | 0.8327 | **0.9185** | 4.47 | 0.0000 | 0.9892 | 46 | 0.0811 | 189 | 6.3 | 18.8 |
| `opencv_approx_polydp` | 0.9201 | 0.9422 | 0.982 | **7.000** | 0.9708 | 0.8391 | 0.8721 | 4.83 | 0.0000 | 0.9828 | 54 | 0.0952 | 189 | 4.1 | 16.5 |
| **`hybrid_clipper_cpp`** | 0.9270 | 0.9314 | **0.930** | **7.000** | 0.9840 | **0.7701** | 0.8823 | 4.27 | 0.0000 | **0.9934** | 51 | 0.0950 | 179 | 100.7 | 16.7 |
| `research_potrace` | 0.9205 | 0.9237 | 1.031 | 7.071 | 1.0169 | 0.7975 | 0.9352 | 3.55 | 0.0000 | 0.9943 | 52 | 0.0932 | 186 | 133.2 | 28.5 |
| `research_vtracer` | 0.8885 | 0.8797 | 1.369 | 8.000 | 1.0627 | 0.7609 | 0.9384 | 2.66 | 0.0000 | 0.9987 | 52 | 0.1014 | 171 | 84.2 | 39.6 |

- 深凹口是矢量精修的强项：hybrid Chamfer 最低（0.930）、Hausdorff 7.0、周长比平滑且接近真值（0.7701），IoU(GT)（0.9270）高于 opencv（0.9201）与 Potrace（0.9205），仅略低于不做边界平滑的 pixel（0.9317，pixel 沿用了输入噪声场的部分凸起形状）。

### 6.3 真实角色 `nona_input.png` 部件级对照（无人工干净真值，不伪造 IoU/Chamfer）

分割器：`UniversalLayerSegmenter(vlm_backend='local')`（`local_multicue_v1`，本地多线索，不访问 Ollama/网络；本轮耗时 `738.0 ms`；`framing=full_body`，`foreground_method=source_alpha`）。共 13 个候选部件，按面积与 `>=300px` 选前 8 个（back-to-front）：`hair_back` (9,530px)、`face` (2,759px)、`hair_front` (3,284px)、`arms` (4,677px)、`clothes_top` (15,084px)、`legwear` (41,640px)、`footwear` (5,846px)、`clothes_bottom` (2,908px)。输入 mask 在通用理解层已互斥（`input_overlap_pixels = 0`）。

| 后端 | IoU(GT) | IoU(in) | Chamfer/Hausdorff(GT) | Area/In | Perim/In | AlphaMAE(src) | RGB MAE(in) | 图层 RGB 不一致像素 | 精修后仲裁前重叠 px | 仲裁后重叠 px | 未认领填补 px | 轮廓联合覆盖率 | 翻转数 | Fold rate | n_tris | 边界 ms | 裁切仲裁 ms |
|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `pixel_baseline` | — | 0.9867 | — | 1.0026 | 0.9857 | 2.59 | 0.0000 | 0 | 0 | 0 | 609 | 1.0000 | 306 | 0.1250 | 816 | 131.5 | 574.7 |
| `opencv_approx_polydp` | — | 0.9703 | — | 1.0107 | 0.9965 | 2.52 | 0.0000 | 0 | 168 | 0 | 762 | 1.0000 | 309 | 0.1256 | 820 | 145.3 | 508.9 |
| **`hybrid_clipper_cpp`** | — | 0.9687 | — | 1.0091 | **0.9798** | 2.52 | 0.0000 | 0 | 194 | 0 | 1,021 | 1.0000 | 314 | 0.1270 | 824 | 468.8 | 506.4 |
| `research_potrace` | — | 0.9422 | — | 1.0381 | 0.9789 | 2.33 | 0.0000 | 0 | 1,446 | 0 | 225 | 1.0000 | 315 | 0.1262 | 832 | 481.4 | 507.2 |
| `research_vtracer` | — | 0.6936 | — | 0.9778 | 0.8166 | 2.23 | 0.0000 | 0 | 1,237 | 0 | 5,643 | 1.0000 | 278 | 0.1254 | 739 | 451.5 | 497.7 |

- 读图与解释：
  - hybrid 保持与输入分割的一致性（IoU(in)=0.9687，与 opencv 0.9703 接近），周长比 0.9798（更平滑，pixel 为 0.9857，Potrace 0.9789），面积比 1.0091，源前景轮廓联合覆盖率为 **1.0000**（无丢洞），源 alpha MAE 2.52（与 opencv 相同，优于 pixel 的 2.59）。
  - VTracer 与 Potrace 在真实部件上产生大量跨界外扩：VTracer `IoU(in)` 跌至 0.6936，周长比 0.8166，未认领填补高达 5,643 px（大量原轮廓未被矢量多边形覆盖）。Potrace 的 `IoU(in)` 也只有 0.9422、精修后重叠 1,446 px。
  - hybrid 在 8 个 512×768 大图部件上的边界耗时为 468.8 ms（多次独立运行区间约 469–616 ms，2 核共享沙箱有抖动），与 Potrace（481 ms）相近，高于纯像素/approxPolyDP（131–145 ms）。
  - 形变翻转率各后端接近（0.125–0.127），说明在本实验统一 Delaunay 布点（内部间距 20、轮廓间距 10）下，边界来源差异对极端 MLS/S 波形变翻转的影响很小（翻转主要来自极端形变本身而非网格边界）。

### 6.4 真实 `studio_segment_52.py` 端到端 PSD 生成与回读（`psd-tools`）

三组真实运行目录：`/tmp/hybrid_nona_default`（不传 `--boundary-refine`，`--export-psd`）、`/tmp/hybrid_nona_pixel`（显式 `--boundary-refine pixel`）、`/tmp/hybrid_nona_clipper`（`--boundary-refine clipper --export-psd`）。

#### PSD 回读核对（用 `PSDImage.open(summary["psd_path"])` 实测）

| 核对项 | default（不传参） | clipper（融合版） |
|---|---|---|
| PSD 文件路径 | `/tmp/hybrid_nona_default/nona_input.psd` | `/tmp/hybrid_nona_clipper/nona_input.psd` |
| 画布尺寸 | 512 × 768，channels=4 | 512 × 768，channels=4 |
| `summary.layer_count` / `layers.json` 长度 / `len(psd)` | **37 / 37 / 37**（三者一致） | **37 / 37 / 37**（三者一致） |
| PSD 图层名称顺序与 `layers.json` 一致 | True（首层 `hair_back` 在 PSD 栈底 = back，末层 `hand_R` 在前，与绘制顺序一致） | True（同一顺序） |
| 非空图层数（alpha>0 像素 > 0） | **37 / 37**（最小层非零像素 2，最大 23,918；全透明空层 = **0**） | **37 / 37**（最小 3，最大 23,443；全透明空层 = **0**） |
| `visible` 图层数 / 隐藏层 | 32 可见；5 隐藏：`cheek, eyelid_left, eyelid_right, tear_left, tear_right`（`layers.json` 与 PSD `layer.visible` 一致，隐藏层自身像素仍完整保留） | 同左（32 可见 / 5 隐藏，同一批隐藏层） |
| PSD 层 RGBA 与对应图层 PNG 逐字节相等 | **37 / 37**（最大像素差 0） | **37 / 37**（最大像素差 0） |
| `layer_provenance.composed.json` alpha SHA-256 校验匹配 | 记录 36 层全部匹配（36/36，PNG 与 PSD 均匹配；`face_shadow` 为 provenance 快照之后生成的阴影子层，故不在该快照的 36 层中，非丢层） | 同左（36/36 全匹配） |
| 非补全源像素（`alpha>0` 且不在 `altered_runs` 内，与 `copied_pixels` 精确相等） | 共 **91,278 px**，PNG 与 PSD 回读的 **RGBA 不一致像素均为 0** | 共 **91,540 px**，PNG 与 PSD 回读的 **RGBA 不一致像素均为 0** |
| `psd.composite()` 白底合成 vs 源图白底合成 MAE（0–255） | **0.0623** | **0.0420**（更低，说明精修后隐藏补全区域外溢更少） |
| 图层 PNG 文件缺失或 0 字节 | 0 个 | 0 个 |
| `review/contours_hybrid.svg` | 不存在（pixel 默认跳过融合精修，符合设计） | 存在，18,041 B，XML 解析有效，含 **13 个 `<path>`**（对应 13 个精修部件） |
| `review/contours.svg`（原有轮廓产物） | 存在 | 存在 |
| `summary.psd_export` | `{"success": true, "psd_path": ".../nona_input.psd", "fallback": false, "layer_count": 37}` | 同结构，`success=true, fallback=false, layer_count=37` |

> 审计纠错记录（体现边执行边审查）：第一次编写 PSD 回读脚本时误把 `layer.numpy()` 的 **float32 `[0,1]` 数组**直接赋给 `uint8` 画布（小数被截断为 0），一度造成 4 个半透明子层假阳性显示为“空层”；且把 `LayerComposer` 故意做 Laplace 遮挡补全的像素拿来要求“RGB 必须等于源图 RGB”，忽略了 `layer_provenance.composed.json` 已经精确记录了 `altered_runs`（补全改动像素）与 `copied_pixels`（逐像素复制源图像素）。修正后使用项目自带的 `altered_runs` 与 `alpha_checksum` 契约独立核验，得到上表严格真实的 **37/37 非空、0 源像素 RGBA 偏差**结论。同时手写的逐层 alpha-over 合成在隐藏补全层上会产生 29.17 的误差，改用 `psd-tools` 自带 `psd.composite()` 后白底 MAE 仅 0.042–0.062，证明 PSD 图层栈顺序完全正确。

#### `clipper` 精修前后 `studio_segment_52` 内部统计与导出图层差异

- `summary["boundary_refine"]`（clipper）：13 个部件，`engine="cpp_clipper2"`，`topology_engine="cpp_clipper2"`，精修前输入 mask 重叠 **219 px** → 仲裁解决 **219 px** → 最终 `topology_overlapping_pairs = 0`（包含对 0、重叠对 0）；未认领源前景填补 **853 px**；耗时 **631.962 ms**。
- 部件面积保持（精修前 → 精修后）：`hair_back` 9,532→9,506，`hair_front` 3,283→3,312，`face` 2,759→2,781，`clothes_top` 15,084→15,090，`arms` 4,677→4,618，`legwear` 41,641→41,462，`footwear` 5,846→5,819，`clothes_bottom` 2,908→2,890；小部件 `hands` (346→340, offset=0, close=0)、`eyes_right` (260→262)、`eyes_left` (175→169)、`eyebrows` (120→112) 自动关闭 offset 保护小特征。
- 与默认 pixel 基线的最终发布图层 PNG alpha 对比：37 个图层名称完全一致（无新增/丢失层）；37 层平均发布 alpha IoU = **0.93208**，alpha 对称差累计 **2,066 px**（相对总图层像素约 2.1%）。变化最大的层：`hair_back`（IoU 0.9774，差 541 px，面积 23,918→23,443，毛刺被收敛）、`arm_lower_R`（IoU 0.7634，差 283 px，面积 929→1,180，因上游边界精修消除了与 `arm_upper_R` 的局部串扰并触发了更合理的肘部拆分/补全）、`clothes_top`（IoU 0.9909，差 153 px）。

#### Live2D 分层 → Mesh 链路验证

使用 `live2d_builder.mesh.generator.MeshGenerator().generate(Image.open(png).convert("RGBA"))`（返回 `dict`，含 `vertices` 与 `indices` 三元组列表）直接读取 `clipper` 导出的图层 PNG：

| 图层 PNG | 顶点数 | 三角形数 | 耗时 ms | 非空有效 |
|---|---:|---:|---:|---|
| `face.png` | 53 | 83 | 11.0 | 是 |
| `hair_front.png` | 49 | 79 | 10.3 | 是 |
| `hair_back.png` | 268 | 442 | 27.4 | 是 |
| `clothes_top.png` | 148 | 215 | 18.2 | 是 |
| `sock_L.png` | 103 | 157 | 14.7 | 是 |
| `boot_L.png` | 18 | 23 | 7.2 | 是 |
| `arm_upper_L.png` | 33 | 40 | 8.4 | 是 |

同时 `live2d_builder/mesh` + `test_clipping.py` + `test_bone_weights.py` 共 **34 项测试全部通过**。

### 6.5 PNG 预览人工视觉回读（工具逐张读取确认）

读取了 `/tmp/hybrid_bench_results/previews/` 下 4 张预览（预览中绿色 = 干净真值/参考轮廓，红色 = 预测矢量轮廓，底图为源图）：
1. `synth_holes_burrs_s2027_hybrid_clipper_cpp.png`：红色预测轮廓紧贴绿色真值外缘，两个内孔完整保留且孔缘平滑；仅极个别窄毛刺根端有细小绿色残余，未见大岛残留或孔洞丢失。
2. `synth_thin_strands_s2028_hybrid_clipper_cpp.png`：4 条弯曲细发梢均保持连续不断裂，红色轮廓与绿色真值大体重合；右上角圆形小饰品完整保留。
3. `synth_thin_strands_s2028_research_vtracer.png`（对照）：细发梢外侧明显露出宽绿色边带（预测轮廓向内收缩、发丝变窄变细），与数值 thin recall 从 hybrid 的 0.8531 跌至 0.5710 一致，目视确认 VTracer 细发丝退化。
4. `real_nona_local_multicue_hybrid_clipper_cpp.png`：红色轮廓贴合角色头发外轮廓、脸部发际边界、袖口与手套边缘、裙摆与腿部外轮廓；VTracer 在其他对照图上的轮廓扩张/缺失在本图 hybrid 上未见。

---

## 7. 静态红线与 Git 归属自检

执行方式：用 Python 读取 `/workspace/scripts/release_policy.py` 的 `ABSOLUTE_DEVELOPER_PATH` 与 `SECRET` 正则，外加额外正则检查，不打印环境变量、不执行 `ps aux`。

| 自检项 | 范围与结果 |
|---|---|
| `release_policy.ABSOLUTE_DEVELOPER_PATH` | 7 个新增/修改 `.py` 文件全部 **False**（0 命中） |
| `release_policy.SECRET` | 上述 7 文件全部 **False**（0 命中） |
| 额外绝对路径与密钥子串 | 额外正则 `(/tmp\|/home/\|/workspace\|[c-zC-Z]:[\\/][Uu]sers)` 与 `sk-` 在上述 7 文件中均为 **0 命中**（实验路径只通过 CLI 参数或 `/tmp` 脚本传入） |
| 生产代码导入研究库 | `core/**/*.py` 与 `scripts/studio_segment_52.py` 中 `^\s*(import\|from)\s+(potrace\|potracer\|vtracer)` 命中 **0 处** |
| benchmark 惰性 import | `scripts/benchmark_hybrid_layering.py` 5 处 import（行 293、295 缩进 8；行 325 缩进 4；行 805、812 缩进 8）全部在函数内，受 `--include-research-backends` 保护 |
| 依赖声明 | 所有 `requirements*.txt` 与（若存在的）`pyproject.toml` 中无 `potrace`/`potracer`/`vtracer`（`pyproject.toml` 不存在） |
| 运行期隔离实证 | 默认模式（E6）运行结束后 `research_modules_loaded_at_end == []`，25 组中研究后端 10 组全部 `skipped` 且退出码 0；生产后端非耗时指标与开启研究后端时完全一致 |
| 原生符号与库存在性 | `core/cpp_core/build/` 被 `.gitignore` 第 13 行 `build/` 忽略（`git check-ignore -v` 验证命中），不会误提交编译产物 |
| `git status --short`（只读） | 本人名下变更：`M NOTICE`、`M core/cpp_core/CMakeLists.txt`、`M core/cpp_core/__init__.py`、`M core/cpp_core/bridge.py`、`M core/cpp_core/include/pygmalion_core.h`、`M core/cpp_core/test_cpp_core.py`、`M core/cpp_core/tests/test_cpp_core.cpp`、`M docs/audit/THIRD_PARTY_LICENSES.md`、`M scripts/studio_segment_52.py`，以及未跟踪新文件 `?? core/cpp_core/src/vector_geometry.cpp`、`?? core/cpp_core/third_party/`、`?? core/segment_engine/hybrid_vector.py`、`?? scripts/benchmark_hybrid_layering.py`、`?? tests/unit/test_hybrid_vector.py` 和本文件 `docs/audit/HYBRID_LAYERING_EXPERIMENT.md`。仓库中**无**未忽略的 `.psd` 或实验 `.png/.json` 产物 |
| 禁改/归属保护核验 | `git status --short -- docs/audit/EXECUTION_LOG.md core/segment_engine/universal_layering.py` 输出为空（`EXECUTION_LOG.md` mtime 保持 `21:53`，早于本任务，`universal_layering.py` 未修改）；全程未执行任何 Git 写命令。工作区其他 `M`/`??` 项（如 `api/`、`.github/`、`core/config.py`、`core/image_gen/*`、`tests/unit/test_signing_contract.py` 等）均为并行子代理所有，未触碰 |

---

## 8. 调优与迭代审查记录（已发现并修复的真实问题）

开发过程中坚持边实现边对照实验与回读，共发现并修复以下问题（均已反映在当前代码与上述最终数据中）：

1. **开运算蚀断 2–3px 细发丝（自审发现）**：
   - 初版 `refine_mask_hybrid` 默认形态学开运算半径偏大，在细发丝合成用例中把宽度 2–3px 的发梢中段蚀断，thin recall 与面积保持下降。
   - 修复：改为 **Round 闭合为主（`close_px = clip(0.014*sqrt(area), 1.4, 2.0)`）+ 0.7px 小半径 Round 微开运算**，并加 **70% 面积保持保护**（开运算后面积低于原面积 70% 即放弃该步并记 `offset_skipped_thin=True`）。修复后细发丝用例 hybrid thin recall 回升至 0.8531，发丝 4 条全部连续（见 6.5 预览回读）。
2. **`offset_px` 与 `close_px` 参数耦合 bug（单测审查发现）**：
   - 初版 `offset_px=0` 会同时关闭 `close_px` 闭合，导致 `studio_segment_52` 小部件保护逻辑连闭合去缺口一起关掉。
   - 修复：解耦 `offset_px`（控制开运算）与 `close_px`（控制闭合），仅显式 `protect_offset=True` 同时关闭两者；小部件（如 `hands`、`eyes_*`、`eyebrows`）由上层显式传 `offset_px=0, close_px=0` 并如实记入 `per_part` 元数据。
3. **重叠仲裁按 SDF 深度会让后层抢前层像素（语义对照发现）**：
   - 初版重叠像素按 SDF 深度归属，导致深层 `hair_back` / `legwear` 的内部像素在与前层 `arms` 重叠时赢过前层，与 `LayerComposer` 的 front-wins 绘制顺序冲突（表现在预览中前层边缘被后层挖掉）。
   - 修复：改为与 `LayerComposer._drop_growth_into_front` 一致的 **back-to-front 顺序 front 赢重叠**，未认领像素再按最近 owner 填补；同时修复了 `per_part[name]` 在 fallback 分支赋值前未初始化导致的潜在 `KeyError`。修复后报告 `topology_overlapping_pairs=0`，真实 PSD 白底合成 MAE 0.0420（低于基线 0.0623）。
4. **RGB 指标口径澄清（审查 benchmark 输出发现）**：
   - 初看 `rgb_mae_all_pixels`（全画布合成 RGB 与未合成源 RGB 的 MAE，实测约 167）容易误读为“矢量重绘了颜色”。核查代码后确认该值来自正常 Porter-Duff alpha-over 合成（半透明叠加使合成 RGB 不等于未合成源 RGB），并非图层重绘。因此将表格列 `RGB MAE(in)` 明确定义为内部实心满 alpha 像素 RGB MAE（恒 0.0000），并新增 `layer_rgb_mismatch_px_on_alpha_gt0`（25 组实测全 0）与 `solid_interior_alpha_coverage` 两个无歧义指标。
5. **禁用 C++ 时测试语义明确化**：
   - 实测 `PYGMALION_CPP_CORE=0` 直接跑 `test_hybrid_vector.py` 原文件有 3 个用例失败——这 3 个用例本身硬断言 `engine == "cpp_clipper2"` / 邻接关系码 / `cpp_audit_mesh_batch`，属于“显式要求原生内核”的测试，并非回退逻辑报错（其余 5 个含完整 Python 回退测试均通过，回退 `engine` 正确落到 `python_opencv_fallback` / `python_scipy_opencv`）。
   - 处理：给这 3 个用例加 `@requires_native_cpp`（仅当环境变量显式设为 `"0"` 时 `skip`），默认 CI（C++ 开启）仍 8/8 严格断言 C++ 路径，显式 `PYGMALION_CPP_CORE=0` 时 `5 passed, 3 skipped` 验证纯 Python 回退路径。同时如实记录 Python 拓扑回退不区分 `RELATION_ADJACENT` 邻接码。

---

## 9. 各后端优劣与生产选型理由

| 维度 | 像素基线 (`pixel`) | OpenCV `approxPolyDP` (`opencv`) | **Clipper2 融合 (`clipper`)（生产选用）** | Potrace (`potracer` 研究) | VTracer (`vtracer` 研究) |
|---|---|---|---|---|---|
| 边界毛刺/锯齿平滑（Chamfer / Hausdorff） | 最差：保留输入噪声场锯齿，Hausdorff 50.6–89.4 px（细长离群点） | 很好：合成 Chamfer 0.656–1.097，Hausdorff 7.0–10.4 | **最好/并列最好**：合成 Chamfer 0.676–1.003（4 例中 3 例最优），Hausdorff 7.0–10.3，周长比最平滑 | 较好：Chamfer 0.814–1.246，Hausdorff 7.07–10.72 | 深凹/孔洞尚可，但细发丝崩坏使薄发丝 Chamfer 9.43 |
| 孔洞/自交/深凹拓扑 | 像素孔洞在，但无多边形布尔概念 | approxPolyDP 独立简化内外环，复杂变形后无严格布尔拓扑保证 | **严格**：Clipper2 布尔并集清理自交、EvenOdd/NonZero 孔洞与内外环表达、精确拓扑关系矩阵（含邻接/包含） | 多边形 trace 支持孔洞，但只产多边形链，无部件间布尔/拓扑仲裁 API | 面向整图 spline 描摹，无部件间拓扑契约 |
| 极细发丝保持 | 较好（thin recall 0.860） | 较好（0.865） | 中上（0.853，4 条发丝不断裂、圆饰品保留；低于 Potrace 的 0.938 与 approxPolyDP 的 0.865，如实承认） | **最高**（0.938） | **差**（0.571，细发丝严重内缩断裂） |
| 多部件重叠与归属 | 输入重叠原样保留 | 输入重叠原样保留 | **原生支持**：`front` 赢重叠 + 最近填补，输出互斥归属；拓扑重叠对为 0 | 自身不做仲裁（需外部统一仲裁，本实验给其外加了公平仲裁后仍外扩 1,446 px 重叠） | 自身不做仲裁，且外扩最严重（真实图 1,237 px 重叠、5,643 px 未认领填补） |
| 矢量曲线 / SVG / 网格集成 | 无矢量曲线（仅像素边缘） | 折线多边形 | **完整链路**：C++ Schneider 三次 Bézier（闭合 C1 连续）+ `fill-rule=evenodd` SVG + 环内布点 EvenOdd 三角形过滤 + C++ 形变翻转审计 | 自身输出三次 Bézier（由 Potrace 曲线转 SVG 再采样），但无 C-ABI 与网格/拓扑集成 | 输出 SVG path 字符串（需自行解析），无部件归属与网格约束 |
| 运行耗时（边界阶段） | 最快之一（合成 6–12 ms；真实 8 部件 131 ms） | 最快（合成 4–5 ms；真实 145 ms） | 较慢（合成 59–105 ms；真实 8 部件 469–616 ms；`studio_segment_52` 13 部件端到端增量约 +1.0 s） | 较慢（纯 Python 实现，合成 57–133 ms） | 快（合成 20–84 ms） |
| 部署与许可 | 零新增依赖 | OpenCV 已在依赖中 | **单库部署**：编入既有 `pygmalion_core`（Linux `.so` 或 Windows `/MT` `.dll`），不依赖外部原生运行时；Clipper2 BSL-1.0 许可干净、署名已入 `NOTICE` | **GPLv2+ 红线**：进入 `core/` 或安装包会引入 GPL 传染风险，且纯 Python 性能不优于 C++ Clipper2 | MIT OR Apache-2.0 许可可用，但引入额外 Rust 原生 wheel、非单库部署，且对发丝效果差 |
| 结论 | 保留为默认与回退基线（零行为变更） | 保留为可选 `--boundary-refine opencv` 快速档 | **默认推荐的可选增强档 `--boundary-refine clipper`**：以约 0.6–1.0 s 的离线分层耗时换取显著更干净的轮廓、严格拓扑/重叠归属、SVG 矢量轮廓与矢量约束网格 | 仅 `--include-research-backends` 研究对照，不进生产 | 仅研究对照，不进生产 |

---

## 10. A/B/C/D 证据等级评估（依 AGENTS.md）

分级标准：A = 已实现且有对应范围真实验证；B = 已实现待完整验证；C = 部分实现或存在已知缺口；D = 尚未实现。

| 能力项 | 等级 | 对应范围真实验证证据（静态阅读 / 测试 / 历史产物 / 真实宿主分开说明） | 已知缺口或未验证范围 |
|---|---|---|---|
| Linux C++17 矢量几何内核（简化/布尔/偏移/拓扑/Bézier/点包含/网格过滤）+ C-ABI v2 | **A** | 真实编译：CMake Release 干净目录 `/tmp/cpp_core_ci_build` 构建 exit 0；原生 `test_cpp_core` 与仓库内 `test_cpp_core` 均输出 `ALL C++17 CORE TESTS PASSED (ABI v2, Release CHECK active)`（exit 0）；`core/cpp_core/test_cpp_core.py` + `tests/unit/test_hybrid_vector.py` 通过（含 ABI 不符/负值/禁用库返回 `None` 测试）。TDD RED（`/tmp/hybrid_cmake_red.log` undefined reference）→ GREEN 链路完整 | 无（在 Linux x86_64 + g++13 范围内） |
| Python `hybrid_vector`（精修、软 alpha、源图裁切、front-wins 仲裁、SVG/Bézier、矢量约束网格、MLS 形变与翻转审计）及 C++ 缺失回退 | **A** | `tests/unit/test_hybrid_vector.py` 8 passed（C++ 开）；`PYGMALION_CPP_CORE=0` 下 5 passed / 3 skipped（完整 Python 回退用例覆盖边界简化、Bézier 端点闭合、拓扑、网格、形变与 MLS 平移解析解）；25 组实验实测 RGB 源像素不一致为 0 | Python 拓扑回退（`python_opencv`）只算面积/包含/重叠近似，不计算 `RELATION_ADJACENT` 邻接码（C++ 路径支持） |
| `studio_segment_52.py` 接入（`boundary_refine` / `export_psd` CLI 与 API）及向后兼容 | **A** | `scripts/test_studio_segment_52_completion.py` 与 `tests/unit/test_hybrid_vector.py` 相关测试全过（组合 65 passed）；真实 `nona_input.png` 三档 CLI 运行全部 exit 0；默认不传参 vs 显式 `pixel` 的 37 个图层 PNG **0 差异**、`layers.json` 完全一致且不生成 PSD | 本等级仅覆盖 `studio_segment_52.py` CLI / `run_segment_52` 入口；未改动桌面 Go/Rust UI 是否透传该开关（如需 UI 开关需主代理另行接入） |
| 分层结果导出真实 PSD 并经 `psd-tools` 回读验收 | **A** | 真实 `nona_input.psd`（512×768）经 `PSDImage.open` 回读：`len(psd)=37`、`layers.json`=37、`summary.layer_count`=37；37/37 非空、0 空层、32 可见 / 5 隐藏一致；PSD 层与图层 PNG **37/37 逐字节相等**；provenance `copied` 像素 91,540 个 RGBA 不一致为 **0**；`psd.composite()` 白底 MAE 0.0420 | 本机用 `psd-tools` 回读验证；未在 Adobe Photoshop 桌面软件中人工打开（无该宿主） |
| 融合图层 → Live2D 网格生成与网格/蒙版/骨骼权重单元测试 | **A**（仅限 mesh 构建与既有单测范围） | 7 个导出图层 PNG 经 `MeshGenerator().generate` 生成非空三角网格（23–442 三角形/层）；`live2d_builder/mesh` + `test_clipping.py` + `test_bone_weights.py` **34 passed**（exit 0） | 见下一行 moc3 宿主边界 |
| Live2D 完整 `.moc3` 导出与 Cubism Editor / Viewer 真实宿主联调 | **C** | 静态确认本机 venv **无 `py-moc3`**、系统无 Cubism Editor / Viewer；本次未运行 moc3 编译与宿主加载，如实标 C（部分链路验证到图层/mesh/物理 JSON/单元测试，宿主链路未验证）。`studio_segment_52.py` 已产出 `standard.cdi3.json`、`standard.physics3.json`、`Exp3/*.exp3.json`、`Animation/*.motion3.json`、`nona_input.vtube.json` 等（文件存在已列目录），但未做 moc3 编译与宿主加载 | **未验证 moc3 二进制产物与 Cubism 宿主实际显示/物理/蒙版效果**；不能在宿主侧宣称达标 |
| Windows MSVC `/MT` 实机 `pygmalion_core.dll` 构建、签名与运行 | **B** | 代码与构建配置已按跨平台编写并静态核对：`pygmalion_core.h` 含 `_WIN32` `__declspec(dllexport/dllimport)` 分支；`CMakeLists.txt` 在 `MSVC` 分支设置 `MSVC_RUNTIME_LIBRARY MultiThreaded...`（`/MT`）与 `/O2 /W4`；C-ABI 无异常跨边界；`bridge.py` 支持 `.dll` 加载。`scripts/test_build_desktop_bundle_prune.py` 打包裁剪测试通过 | **本机为 Linux，无 Windows/MSVC 环境，未实际编译出 `.dll`、未做 Authenticode 签名或 Windows 机器加载实测**，故标 B |
| banana3 同素材对标 | **D（未做同素材 banana3 实测）** | 本任务未获取 banana3 同素材输入与其分层输出，未做任何同素材并排对照实验。**明确声明：未做同素材 banana3 实测，不宣称达标、不宣称超越 banana3。** | 需要用户提供 banana3 在同素材上的输出（或明确评测协议与素材）后，按同一套 IoU/边界/源像素保真/PSD 结构指标补测 |

---

## 11. 已知限制与后续建议（给主代理）

1. **性能**：`clipper` 边界精修在 2 核沙箱上对 8–13 个部件约 0.47–0.63 s（端到端 `studio_segment_52` 总耗时从 `5.44 s` 增至 `6.46 s`，增加约 1.0 s）。作为离线分层可选项完全可接受；默认仍是 `pixel`，不影响任何既有调用与测试时延。若未来要实时化，可将单部件内部的“提取轮廓→闭合→开运算→再提取”流程改为纯矢量直接闭合/开运算减少一次栅格化往返。
2. **极细发丝 recall**：Potrace 的细线描摹召回（0.938）在合成细发丝场景高于当前 hybrid（0.853）。因许可与部署原因不引入 Potrace；后续如需在不改像素的前提下提高发丝保留，可在 hybrid 内增加“窄 SDF 脊线骨架区豁免开运算”保护（当前 70% 面积保护已保证不断裂，但发丝边缘仍有约 1px 内收）。
3. **回退差异**：无 `pygmalion_core` 动态库时，`hybrid_vector` 自动回退 OpenCV/SciPy（已测试通过），功能可用但拓扑矩阵不含 `RELATION_ADJACENT` 邻接分类，网格引擎标为 `python_scipy_opencv`。
4. **建议主代理纳入 CI 的命令**（Linux，仓库根执行）：

```bash
# 1) C++17 原生库与原生测试（含 Clipper2 vendor 源码编译，无需外部下载）
cmake -S core/cpp_core -B core/cpp_core/build -DCMAKE_BUILD_TYPE=Release
cmake --build core/cpp_core/build -j2
./core/cpp_core/build/test_cpp_core

# 2) Python C-ABI、融合矢量与打包/CLI 兼容测试
PYTHONPATH=. python -m pytest -q \
  core/cpp_core/test_cpp_core.py \
  tests/unit/test_hybrid_vector.py \
  scripts/test_build_desktop_bundle_prune.py \
  scripts/test_studio_segment_52_completion.py

# 3) 显式禁用 C++ 的纯 Python 回退测试
PYGMALION_CPP_CORE=0 PYTHONPATH=. python -m pytest -q tests/unit/test_hybrid_vector.py

# 4) Live2D 网格/蒙版/骨骼权重回归
PYTHONPATH=. python -m pytest -q \
  live2d_builder/mesh live2d_builder/test_clipping.py live2d_builder/bones/test_bone_weights.py
```

5. **研究对照复现**（仅在独立研究 venv 安装 `potracer` 与 `vtracer` 后，显式加 `--include-research-backends` 才会加载二者；生产 CI 不应安装这两个研究库）：

```bash
# 生产安全默认模式（不 import potrace/vtracer；对应后端记 skipped，退出码 0）
PYTHONPATH=. python scripts/benchmark_hybrid_layering.py --output /tmp/hybrid_bench_ci_default

# 完整研究对照模式（需 potracer==0.0.4、vtracer==1.1.0）
PYTHONPATH=. python scripts/benchmark_hybrid_layering.py --output /tmp/hybrid_bench_full --include-research-backends
```
