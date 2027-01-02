# 当前发布版模型包独立回读完成

## 结论与验证范围

2026-12-30 使用当前发布版命令行完成三种真实角色的模型包往返测试。9 次 CLI 调用全部退出 0，共生成打包前后 252 张静音 PNG，比较 126 对帧。所有帧对的 RGBA 像素差为 0。121 个图层的源 PNG、包内 PNG 和独立 PSD 读回均逐像素一致。

当前结论仅覆盖发布版 CLI 的模型包恢复、逐层像素和元数据保存。自然复杂舞蹈质量继续保持 C。GUI、安装后启动、官方 Cubism 编译和运行时加载仍需要相应验收。

本轮没有改动产品代码、真实来源素材、动作文件、模型权重、装配目录或安装包。没有运行 GUI、网络、GPU 推理、音频或完整测试套件。

## 精确程序与动作

执行程序为 studio-main/native/studio/target/release/pygmalion-studio.exe，版本由主任务构建为 0.10.13。

程序 SHA256 为 7ac70704a820422a5a05a112160233bd50ea20994e2f79b97fcbd00ebf7f3908。每次 CLI 调用前均核对该值，测试结束及最终独立连通性检查时再次核对，保持一致。主任务可以据此核对安装后程序。

动作文件为 acceptance/dance/dance-live.motion3.json，SHA256 为 1856e269f06ae21789e0b172b51cfe5e8f60ad70e5a230a1afd7407f46ee1ac4。保持原有 4.2 秒、10 fps、27 条轨道和 42 个参数采样，没有缩小动作角度、替换动作或跳过帧。

全部参数帧规范化 SHA256 为 8a70bbe6a531481473d71a908df0f95ceafe23558fb310a7c71ef5944cc65577，与既有真人舞蹈基线一致。

## 输入选择

- Nova 使用 acceptance/automatic-diffusion-020/Nova-materials，共 46 层。
- Lucy 使用 acceptance/automatic-diffusion-020/Lucy-auto-waist，共 38 层。
- Kenney-female 使用 acceptance/boundary-015/verified/Kenney-female，共 37 层。该清单与 release-runtime/Kenney-female 的 SHA256 相同。较早的 boundary 根目录和 final 版本只有 32 层，本轮选择已验证的 37 层输入。

三个源清单原本没有稳定 ID，因此仅在隔离 seed 副本中分配确定性 UUID。原始清单保持不变。随后严格比较 seed 与模型包图层、网格的 ID 和顺序。每个源清单及其全部 121 个图层 PNG 均在测试前后核对 SHA256，保持一致，完整清单记录在 preflight.json 和各角色 input-hashes.json。

| 角色 | 源清单 SHA256 |
|---|---|
| Nova | 99c911ca7a12d46a571410d98016c13fbab7236a1cd69acad30821301bf22974 |
| Lucy | 2bb8962256d05dd6b809956eb43003123c9281350c780d53b5f73a462767fedf |
| Kenney-female | c14ac7ec16fb1ace423305f7b60702a6fb37b3b509c70d4b227966a4f9b7c8b3 |

## 真实执行流程

每组先复制输入至本轮独立 seed 目录，生成自包含 project.json，保留原有舞蹈轨道及物理配置。先执行 --render-project，再执行 --pack-project。独立读取包内工程、图层清单、native_mesh.json 与 PSD，核对相对路径、ID、图层顺序、分组、可见性、透明度和像素。

随后只将本轮对应 seed 目录重命名为 seed-retired。原 project.json 路径确实不存在后，再通过包内 native_model.json 执行 --render-project。保留原始来源素材，没有移动或删除用户素材。

打包前后固定相机范围和输出尺寸一致，每个参数帧的请求值、解析值一致。各组都得到 42 帧、41 次变化，未抽帧。逐帧最大通道差、平均绝对误差和不同像素数全部为 0。各组均报告零翻转三角形和零输出边缘 alpha 像素。

| 角色 | 图层与 PSD 层数 | 网格顶点 | 三角形 | 帧对 | RGBA 不同像素 |
|---|---:|---:|---:|---:|---:|
| Nova | 46 | 55085 | 105132 | 42 | 0 |
| Lucy | 38 | 44713 | 85506 | 42 | 0 |
| Kenney-female | 37 | 51334 | 98628 | 42 | 0 |

PSD 使用 psd-tools 独立解析，将每层原始矩形按 left/top 放回透明完整画布，再与包内 PNG 比较。121 层均核对了像素、顺序、分组、可见性和透明度。AI 补画证据保存在模型包的图层 JSON 中。独立 PSD 文件没有增加 AI 证据嵌入。

## 真实 SD15 补画来源保存

Nova 的 hair_back、hair_back_right、clothes_top 三层均保留实际 sd15_inpaint 方法、完成状态、填充数量、完整 completion_info 与 completion_evidence，以及复核标记。

三层完成像素数依次为 625、337、4415。模型 revision 为 8a4288a76071f7280aedbdb3253bdb9e9d5d84bb，原始 generation.safety_checked=true、seed=19、device=cuda、选择区外不变标记和方法先验未校准标记均保留。测试只回读此前真实 GPU 产物，本轮没有再次运行模型。

Nova 汇总仍为 sd15_materials、生成部件数 3、sd15_inpaint 方法数 3、lama_onnx 方法数 2。Lucy 的 auto、生成数 0、LaMa 与传统填充方法记录保持原值。parsing、standard_profile 和全部已提供白名单证据字段与源 JSON 逐字段相等，没有将传统填充计为 SD15 生成。

## 完整连通性诊断与外观缺口

复用 acceptance/validate_dance_seams.py 的既有检查器，检查全部打包前后 252 张 PNG。使用 alpha 至少 64、八邻域连通、面积至少 20 像素的区域定义。完整逐帧区域面积、分离面积、PNG SHA256、参数摘要和边缘读回均保存。

| 角色 | 多区域帧数 | 平均分离面积占比 |
|---|---:|---:|
| Nova | 0 / 42 | 0% |
| Lucy | 37 / 42 | 1.75773% |
| Kenney-female | 30 / 42 | 0.17659% |

同一角色打包前后连通性数据完全一致。本轮 Lucy 使用新的 auto-waist 输入，因此其数值与较早的 Lucy-final 输入存在差别，不据此单独认定算法或自然度提升。饰品、原图裁剪、遮挡和缺失素材也会影响连通区域。

实际查看 Nova 与 Lucy 联系图。Lucy 在帧 0、8、16 等仍可见手部或前臂脱离，在部分姿态腰部及衣物衔接仍有明显缺口，源图足部也不完整。零像素往返差、零翻转和零输出边缘仅证明当前原生内容可恢复，现有缺陷也会被完整恢复。自然复杂舞蹈、材质归属、遮挡补全与极端姿态继续需要优化。

三组均保持 official_cubism_runtime_ready=false。

## 本机墙钟耗时

| 角色 | 首次渲染命令 | 打包命令 | 包内重开渲染命令 |
|---|---:|---:|---:|
| Nova | 2.174 秒 | 34.809 秒 | 26.115 秒 |
| Lucy | 2.485 秒 | 32.047 秒 | 22.701 秒 |
| Kenney-female | 1.372 秒 | 32.820 秒 | 25.071 秒 |

这些数值包含命令加载、数据准备和输出写入。本轮仍存在大型原生网格保存与重开耗时，未按即时打开验收。

## 产物和复现

新增脚本为 acceptance/native_flow_023.py，仅属于本地验收工具。主流程日志为 acceptance/native-flow-023.log，连通性日志为 acceptance/native-flow-023-components.log，退出码均为 0。脚本 py_compile 通过。

从仓库根目录可运行以下命令。默认完整执行会创建新的独立尝试目录，保持既有结果。已有产物的全帧独立检查可使用 --components-only。

~~~powershell
python -X utf8 ../acceptance/native_flow_023.py
python -X utf8 ../acceptance/native_flow_023.py --components-only
~~~

总报告为 acceptance/native-flow-023/report.json，连通性完整报告为 acceptance/native-flow-023/component-readback.json，精确输入摘要为 acceptance/native-flow-023/preflight.json。每个角色目录中还包含 before.log、pack.log、after.log、readback-report.json、模型包、42 张 before PNG、42 张 after PNG 和已退役的隔离 seed。

联系图为 acceptance/native-flow-023/Nova-contact.png、Lucy-contact.png 与 Kenney-female-contact.png。它们均由真实输出帧生成，没有新增音轨。

主任务继续负责最终装配、安装包、安装后程序 SHA256 匹配和实际安装行为。此结果不将当前产品标记为全部完成。
