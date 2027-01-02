# 自适应网格自动布点与拓扑治理原理

> 对应核心源码：[`live2d_builder/mesh/generator.py`](../../live2d_builder/mesh/generator.py)（Python 离线导出管线）、[`native/studio/src/live_preview.rs`](../../native/studio/src/live_preview.rs)（Rust 实时 2.5D 预览管线）

![Nona 6 类典型部件真实自适应网格特写](../assets/algorithms/nona_mesh_parts.png)

## 1. 离线导出管线：8 阶段自适应 Delaunay 布点（`MeshGenerator`）

设单个图层的网格拓扑为 $G = (V, E, F)$。为同时满足 **0 漏盖可见像素**、**高曲率与关节区可自然弯曲** 与 **无退化/针状/跨空隙桥接三角形**，[`MeshGenerator.generate_combined_mesh`](../../live2d_builder/mesh/generator.py) 执行以下 8 阶段闭环：

```mermaid
flowchart LR
  S1["① Alpha 软边掩码<br/>alpha > 8"] --> S2["② 曲率轮廓布点<br/>eps=1px · 转角>42°加密0.58×"]
  S2 --> S3["③ 部位解剖种子<br/>脸环/关节9点/三轨/铰链带"]
  S3 --> S4["④ 六边形错排内点<br/>step·√3/2 · 余量0.25·step"]
  S4 --> S5["⑤ Delaunay + 拓扑过滤<br/>禁跨连通域 · 凹口填充率≥0.30"]
  S5 --> S6["⑥ ≤400px 5×3弧片<br/>或 100轮半权重Laplacian"]
  S6 --> S7["⑦ 像素全覆盖闭环<br/>4轮补点+补片+剔针+红绿劈分"]
  S7 --> S8["⑧ 解剖约束权重<br/>& topology_report 验收"]
```

### 1.1 关键数学公式与判定准则

1. **高曲率轮廓加密（`_subdivide_boundary`）**：
   对连通域多边形相邻边向量 $\mathbf{v}_1, \mathbf{v}_2$ 计算夹角余弦：
   $$\cos\theta = \frac{\mathbf{v}_1 \cdot \mathbf{v}_2}{\|\mathbf{v}_1\|\,\|\mathbf{v}_2\|} < 0.74 \;\;(\theta \gtrsim 42^\circ)$$
   命中尖角（耳尖、眼角、下巴、领尖、指尖）时，相邻段布点步长自动收紧为 $\max(4.0,\; 0.58 \cdot s_{\text{contour}})$。

2. **部位感知解剖种子（`_feature_seeds`）**：
   - **脸部（`density=0.56`）**：围绕 `Eye_L`、`Eye_R`、`Mouth`、`Nose` 枢轴生成 6 点椭圆锚环；沿下颌/脸颊在距轮廓 $0.22\sim 0.36\,d_{\max}$ 处生成内缩轮廓环。
   - **四肢（`density=0.70`）**：围绕肩/肘/腕或髋/膝/踝枢轴布设 9 点辐射扇环（中心 + 4 正交 + 4 对角）。
   - **发束/裙摆/手掌（`density=0.70`）**：沿长轴距离变换脊线布设中轴，宽度 $\ge 2.2\,s$ 时额外布设 22% / 78% 左右双轨。
   - **颈/领（`density=0.70`）**：在高度 20%、50%、80% 处各布设 3 点水平铰链带。
   - **纹理角点补充**：调用 `cv2.goodFeaturesToTrack(qualityLevel=0.035)` 补充线稿与阴影高对比角点。

3. **六边形错排内部晶格**：
   奇行横向偏移 $s/2$、行距 $s\sqrt{3}/2$，使 Delaunay 剖分天然趋近等边三角形；同时通过距离变换要求距轮廓 $\ge 0.25\,s$，并避让已有特征点 $0.76\,s$。

4. **三角形长宽比与红绿细分治理（`complete_coverage`）**：
   对任意三角形（面积 $A$，最长边 $L_{\max}$），定义归一化长宽比（等边三角形 $= 1$）：
   $$\text{AR} = \frac{L_{\max}^2}{4\sqrt{3}\,A}, \qquad h = \frac{2A}{L_{\max}}$$
   - 高度 $h < 0.5\text{ px}$ 的针状面直接剔除，由单像素微片（外接圆半径 $0.8\text{ px}$）补回覆盖；
   - $\text{AR} > 12.5$ 且 $L_{\max} > 6.0\text{ px}$ 的细长三角形沿最长边对共享边两侧同步做红绿细分，保持覆盖逐像素不变且不引入 T 形接缝。

5. **小部件 5×3 弧形面片兜底（`_tiny_feature_mesh`）**：
   对像素数 $\le 400$ 的细小五官（虹膜、微笑嘴线、眉毛），按 5 列采样真实像素上下界 $[y_{\text{top}}(x), y_{\text{bot}}(x)]$ 并留 $1.5\text{ px}$ 抗锯齿出血，生成 15 顶点 / 16 三角形的弯弧面片，避免通用 Delaunay 切碎小图层。

## 2. Rust 原生工作台实时 2.5D 网格（`build_adaptive_mesh`）

工作台实时预览（模式 2/3/4/5）需要在毫秒级响应图层变更并保证 60fps 变形零翻转，[`live_preview.rs::build_adaptive_mesh`](../../native/studio/src/live_preview.rs) 采用四步轻量算法：

1. **活跃格元筛选**：通过 `adaptive_stops` 生成非均匀格点，仅保留扫描窗（含 $\pm 2\text{ px}$）内存在 $\alpha > 3$ 的格元；
2. **活跃顶点压缩**：剔除透明角落的幽灵顶点并统计边计数，`edge_count == 1` 识别为外边界；
3. **轮廓吸附（Silhouette Snap）**：将纯透明外边界顶点向最近不透明边缘轻拉（保留 $1.5\text{ px}$ 外边距），且每步校验全部关联三角形有向面积不低于原面积的 **55%**；
4. **面积守卫松弛**：边界钉死，内部顶点执行 2 轮权重 $0.35$ 的 Laplacian 平滑，同样受 55% 面积下限保护。

## 3. Nona 实测统计

| 引擎 | 网格层数 | 总顶点数 | 总三角形数 | 漏盖像素 | 退化/翻转 | 备注 |
|---|---:|---:|---:|---:|---:|---|
| Python `MeshGenerator` | 43 | 2,915 | 4,049 | **0** | **0** 退化 / **0** 非流形 | 最大长宽比 `11.47` (`< 12.5`) |
| Rust `build_adaptive_mesh` | 43 | 3,747 | 5,880 | — | **0** 翻转（42 帧全姿态实测） | 纯 CPU 软栅 `7.13 ms/帧` |
