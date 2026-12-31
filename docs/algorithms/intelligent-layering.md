# 智能角色分层与运动感知遮挡补全原理

> 对应核心源码：[`core/segment_engine/semantic.py`](../../core/segment_engine/semantic.py)、[`core/segment_engine/self_split.py`](../../core/segment_engine/self_split.py)、[`core/segment_engine/part_split.py`](../../core/segment_engine/part_split.py)、[`core/segment_engine/visible_refinement.py`](../../core/segment_engine/visible_refinement.py)、[`core/segment_engine/composer.py`](../../core/segment_engine/composer.py)、[`scripts/studio_segment_52.py`](../../scripts/studio_segment_52.py)

![Nona 真实部件拆分与遮挡补全实拍](../assets/algorithms/nona_layering_amodal.png)

## 1. 双路径分层架构

Pygmalion Studio 针对不同运行场景提供两条可追溯的分层链路，所有降级均如实写入结果元数据的 `method` 与 `degradation` 字段，绝不静默伪造：

```mermaid
flowchart LR
  IN["输入立绘 PNG/RGBA"] --> P0["前景与背景袋清理<br/>(alpha剪影 / ISNet ONNX)"]
  P0 --> PA["路径A · 生产语义管线<br/>SemanticSegmenter"]
  P0 --> PB["路径B · 工作台本地52槽位<br/>SelfSplitSegmenter"]
  PA --> PA2["full_body + SCHP + head_parse<br/>+ visible_refinement"]
  PB --> PB2["Canny边缘壁垒 + 连通域<br/>+ YuNet人脸校验 + 五官/袖/尾补切"]
  PA2 --> PS["part_split 彩色虹膜精分<br/>+ 52槽位标准层级映射"]
  PB2 --> PS
  PS --> AM["LayerComposer<br/>运动感知 Amodal 遮挡补全"]
  AM --> SY["动态隐藏层合成<br/>(闭眼/口腔/腮红/关节端盖)"]
  SY --> OUT["Z-Order 排序 + 外溢裁剪<br/>→ PNG / PSD / layers.json"]
```

## 2. 数学表达与核心算法

### 2.1 图层提取与边缘反混色

设原始图像为 $I \in \mathbb{R}^{H \times W \times 3}$，第 $i$ 个部件软掩码为 $M_i(x,y) \in [0,1]$，独立图层像素与标准 Alpha 混合重建满足：

$$L_i(x,y) = \bigl(I_{\text{fg}}(x,y),\; M_i(x,y)\bigr), \qquad C_{\text{out}} = \alpha C_{\text{fg}} + (1 - \alpha) C_{\text{bg}}$$

在存在半透明抗锯齿边缘（$8 < \alpha < 245$）且已知背景主色 $C_{\text{bg}}$ 时，[`_remove_enclosed_bg_pockets`](../../scripts/studio_segment_52.py) 对边缘像素做前景反混色以消除白边：

$$\hat{C}_{\text{fg}} = \operatorname{clip}\!\left(\frac{C_{\text{obs}} - (1 - a)\,C_{\text{bg}}}{\max(a,\; 0.22)},\; 0,\; 255\right), \quad a = \frac{\alpha}{255}$$

### 2.2 彩色虹膜与暗睫毛分离（`_chromatic_iris`）

动漫角色的浅蓝/紫色虹膜往往亮度高于暗色上睫毛，仅按亮度阈值拆分会把睫毛误并入虹膜或把亮色虹膜切给眼白。[`part_split.py`](../../core/segment_engine/part_split.py) 优先利用像素色度特征 `_chromatic_iris(mask, rgb)` 分离高饱和度虹膜及眼内高光，仅在灰阶无色差样本上回退至双百分位亮度阈值 $(P_{20} + P_{80})/2$。

### 2.3 运动感知型遮挡补全与膨胀比守卫

为了避免角色转头、低头、眨眼、弯肘时出现黑缝，[`LayerComposer.compose`](../../core/segment_engine/composer.py) 针对被上层遮挡的隐藏区执行局部补全：

- **面部与颈部**：脸部底肤补全被五官与前发遮挡的区域；颈部在人像模式下按 `_limit_neck_fill` / `_limit_chin_fill` 限幅，全身模式下向上伸入下巴后方（约 24% 脸高）并向下微伸入衣领后方（约 8% 脸高）。
- **长后发与四肢关节**：后发在颈侧/肩后沿发束主方向连续采色并抑制灰线；上下臂肘部与腿部膝盖通过 `synthesize_limb_joint_caps` 合成圆弧端盖，避免 ±120° 弯曲露方角。
- **动态隐藏层自动合成**：
  - 闭眼层 `_synthesize_eyelid`：用 `_lid_skin` 高斯融合眼周局部肤色梯度，再以 `_closed_lash_coverage` 绘制抗锯齿闭合睫毛弧线，置于眼球下方。
  - 口腔层 `_synthesize_mouth_cavity`：对闭合微笑线自动合成 D 形暖红口腔 + 上排齿列 + 舌头，标记 `rest_opacity = 0.0`（静止隐藏、张嘴淡入）。
- **膨胀比守卫与外溢裁剪**：补全超过 `AMODAL_MAX_EXPANSION` 上限时拒绝盲补并标记复核；最终按 Z 序从顶层向下执行 `_trim_visible_spill` 裁除落在原图剪影外的可见外溢。

## 3. Nona 实测数据与已知限制

- **输入**：`docs/assets/demos/nona_input.png`（`512×768 RGBA`）
- **生产路径（`SemanticSegmenter(model_type="isnet")` → `semantic_alpha_gated_color`）**：产出 **43 层**（含 `eyelid_left/right`、`mouth_cavity`、`cheek`、`tear_left/right`、`skirt_inner` 等隐藏与衍生层），静止重组回读 `composite_preview.png` 保持与原图一致。
- **本地工作台路径（`studio_segment_52.py` → `self_split_52`）**：CPU 耗时 **6.11 s**，YuNet 检出人脸，产出 **40 层**（20 商业目录组、68 参数、8 隐藏件）。
- **当前已知限制**：
  1. 类似 Nona 的齐耳短发在 `±28°` 极端转头+仰俯组合下，前发与后发之间仍可见水平切缝。
  2. 复杂颈饰（如紧贴下巴的橙色蝴蝶结）在无权重 `self_split` 下可能与颈部区域串色，建议优先使用透明前景门控或工作台手动修补。
  3. 当前补全以局部纹理延伸与颜色插值为主，单张立绘无法可靠推断大面积背侧复杂花纹（需人工复核或提供参考图）。
