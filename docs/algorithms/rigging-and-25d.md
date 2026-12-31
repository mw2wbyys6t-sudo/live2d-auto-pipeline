# 自动绑定、变形器、2.5D 立体投影与物理驱动原理

> 对应核心源码：[`live2d_builder/pipeline.py`](../../live2d_builder/pipeline.py)、[`live2d_builder/mesh/generator.py`](../../live2d_builder/mesh/generator.py)、[`live2d_builder/exporter/moc3_pipeline.py`](../../live2d_builder/exporter/moc3_pipeline.py)、[`live2d_builder/physics/config.py`](../../live2d_builder/physics/config.py)、[`native/studio/src/live_preview.rs`](../../native/studio/src/live_preview.rs)、[`native/studio/src/physics_engine.rs`](../../native/studio/src/physics_engine.rs)

## 1. 清晰区分：内部骨骼权重 vs Live2D 官方变形器结构

Live2D 运行时（`.moc3`）并不直接执行传统 3D 骨骼蒙皮，而是消费 **ArtMesh 逐顶点键形（Keyforms）**、**Warp Deformer（网格变形器）** 与 **Rotation Deformer（旋转变形器）**。本项目的自动绑定桥梁工作流如下：

1. **解剖枢轴定位（`Live2DBuilder._anatomical_joint_positions`）**：从实际分割图层 Alpha 边界而非简单质心定位 `Head`、`Neck`、`Chest`、`Waist`、`Skirt`（钉在裙腰顶边下 8%）、`Eye_L/R`、`Mouth`、`Nose` 及四肢关节枢轴。
2. **部位差异化权重（`MeshGenerator.constrain_weights`）**：每个网格仅受所属骨与父骨影响，按部件类型采用 4 种解析规则 + 4 轮三角邻接反距扩散平滑：
   - `owned_rigid`：眼、虹膜、眉、嘴、耳、手、领等刚性件，主骨权重恒为 $1$；
   - `proximal_ring`：四肢弯曲段在距关节 $31\%$ 长度内用 Hermite 平滑函数 $s(t)=3t^2-2t^3$ 过渡：$w_0 = 0.52 + 0.48\,s(t)$；
   - `neck_hinge`：颈部底缘固定在躯干、顶缘平滑过渡到头：$w_0 = 0.20 + 0.80\,s(t)$；
   - `root_tip`：头发、裙摆、尾巴沿根到梢衰减：$w_0 = 0.12 + 0.88\,s(t)$。
3. **父子变形器树烘焙（`moc3_pipeline.py`）**：将权重与解剖变换烘焙为规范化的 **parent-first** Live2D 变形器层级，并分别写入 `.moc3`（以 Nona 为例，共编译 **32 个变形器：22 Warp + 10 Rotation**）：

```text
RootTravel
 └─ BodyRotationZ (ParamBodyAngleZ)
     └─ BodySway (ParamBodyAngleX/Y, ParamBreath)
         ├─ NeckBand (ParamAngleX/Y/Z)
         ├─ HeadRotationZ (ParamAngleZ)
         │   └─ HeadRig (ParamAngleX × ParamAngleY)
         │       ├─ HairFrontSwing_L/R, HairBackSwing, HairSideSwing_R
         │       ├─ EyeBlink_L/R, BrowMove_L/R, MouthOpen, MouthCavity
         ├─ ShoulderLift_L/R → ArmRotation_L/R → ForearmRotation_L/R
         ├─ SkirtSway, SkirtHemSway
         └─ LegRotation_L/R → LegLowerRotation_L/R
```

## 2. 头部 2.5D 立体转头投影公式

[`moc3_pipeline.py::_head_transform`](../../live2d_builder/exporter/moc3_pipeline.py) 严格遵循 Live2D Cubism 轴向约定（`ParamAngleX` 控制左右转头，`ParamAngleY > 0` 抬头，画布 $y$ 轴向下），对相对枢轴 $(p_x, p_y)$ 的位移 $(d_x, d_y) = (x - p_x, y - p_y)$ 施加透视缩放、弧线平移与绕 $Z$ 轴旋转：

$$z = -(d_x \sin\theta_x - d_y \sin\theta_y), \qquad p = 1 + \frac{z}{D}$$

$$t_x = p_x + d_x\,(0.55 + 0.45\cos\theta_x)\,p + S_x \sin\theta_x, \qquad t_y = p_y + d_y\,(0.65 + 0.35\cos\theta_y)\,p - S_y \sin\theta_y$$

最终再施加侧倾旋转 $\theta_z$ 与顶点头部总成权重 $w$ 线性混合（`v' = v + w (R_z(t - p) + p - v)`），并叠加远侧眼横转透视收窄（已通过 [`tests/unit/test_head_projection.py`](../../tests/unit/test_head_projection.py) 校验）。

## 3. 双物理系统（离线 60fps `physics3.json` + 实时 XPBD）

- **离线导出（[`live2d_builder/physics/config.py`](../../live2d_builder/physics/config.py)）**：输出 60 FPS 多段渐缩摆链 `physics3.json`，将前发/后发/侧发的横向摆动（`ParamHairSwing*`）与纵向俯仰回摆（`ParamHairPitch` / `ParamHairPitchBack` / `ParamHairPitchSide`）解耦，并自动避免 motion 曲线与物理输出双写冲突。
- **实时工作台（[`native/studio/src/physics_engine.rs`](../../native/studio/src/physics_engine.rs)）**：内置自研 XPBD（Extended Position-Based Dynamics）求解器，以距离约束、弯曲刚度与面部椭圆碰撞体实时驱动发束、裙摆与饰品次级运动；在 Nona 上运行 9 条物理链 × 3,600 帧压力测试实现 **0 NaN / 0 发散**。
- **多输入源参数混合（[`native/studio/src/param_mixer.rs`](../../native/studio/src/param_mixer.rs)）**：鼠标视线、面捕、口型同步（RMS + A/I/U/E/O）、表情预设与呼吸眨眼采用优先级 + 加法混合，互不覆盖。
