<div align="center">

<img src="docs/assets/branding/banner.png" alt="Pygmalion Studio" width="100%">

<h1>Pygmalion Studio</h1>

<p><strong>一张人物画 → 能动起来的模型 / 能继续精修的 PSD / 桌面宠物</strong></p>

<p>
  <img src="https://img.shields.io/badge/version-0.12.4-blue" alt="version">
  <a href="https://github.com/mw2wbyys6t-sudo/live2d-auto-pipeline/actions/workflows/ci.yml"><img src="https://github.com/mw2wbyys6t-sudo/live2d-auto-pipeline/actions/workflows/ci.yml/badge.svg?branch=main" alt="CI"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-AGPL--3.0--only-blue" alt="license"></a>
  <img src="https://img.shields.io/badge/platform-Windows-lightgrey" alt="platform">
</p>

<p><strong>简体中文</strong> · <a href="README.en.md">English</a>（详细英文版） · <a href="CHANGELOG.md">更新日志</a></p>

<p>
  <a href="#1-这个项目是什么">项目是什么</a> ·
  <a href="#2-能做什么">能做什么</a> ·
  <a href="#3-真实效果">真实效果</a> ·
  <a href="#4-它是怎么做到的">原理</a> ·
  <a href="#5-一张图到成品">流程</a> ·
  <a href="#6-怎么用">怎么用</a> ·
  <a href="#7-不足计划与开源说明">不足与计划</a>
</p>

</div>

---

## 1. 这个项目是什么

一句话：**把你画好的一张人物立绘，自动拆好图层、补好被挡住的地方、加上能动的骨架，最后变成桌面上能动的小人。**

平时这件事很费人：画师要在 Photoshop 里把人物拆成几十上百块，还要手动补出被遮住的部分；建模师再在 Live2D Cubism 里一块块铺网格、摆控制器、调物理，熟练工也要几天到几周。本项目把其中重复的部分交给程序，**一张图十来秒就能出第一版**。

| | 传统做法（PS + Cubism 手工） | Pygmalion Studio |
|---|---|---|
| 出一版能动的东西要多久 | 拆图、补图、铺网格、绑骨骼全靠手工，通常按天算 | 一张立绘约 **10–14 秒**出分层、网格、绑定的第一版（实测） |
| 需要多专业 | 要熟练的 Live2D 建模经验 | 打开软件点几下就能跑，也支持命令行批处理 |
| 哪里可能有问题 | 靠人眼自己找 | 程序会主动提示“这几个地方建议你看一眼” |
| 最合适的用途 | 商业级成品精修 | 做原型、独立游戏角色、虚拟主播、桌面宠物 |

**适合谁**：画了图但不会 Live2D 建模的人；要批量处理很多立绘的个人或小团队；想先看到“动起来是什么样”再决定要不要精修的人。

**不适合谁**：要求一步到位做成商业级作品、完全不想动手微调的专业动画师——这类需求建议导出 PSD 后进 Live2D Cubism 精修。

### 三条路，各自走到哪一步（重要）

| 你想要的东西 | 现在到什么程度 |
|---|---|
| 能动的模型（本程序自己的格式） | **已完成**：可以直接用，实时预览、面捕、放动作、桌面悬浮都行 |
| 分层 PSD（拿去做 PS / Cubism 继续精修） | **已完成**：一张图实测出 53 层，逐层回读与原图逐字节一致 |
| 直接生成 Live2D 官方 `.moc3` 文件 | **实验**：默认关闭。文件能写出来，但本机还没通过官方播放验证，**别当商业成品用** |

全文用四个词说明完成度：

- **已完成**：做出来了，并且有实测数据
- **待验证**：做出来了，但还没在真机上跑通全流程
- **实验**：能用，但有已知缺口，不建议直接拿去用
- **未做**：还没有这功能

## 2. 能做什么

工作台一共 6 个页签：`1 创作与分层`、`2 绑定与网格`、`3 动画与曲线`、`4 实时面捕`、`5 桌宠中心`、`6 批量生产`。

| 能做什么 | 大白话说明 | 完成度 |
|---|---|---|
| 生成素材 | 接 AI 生图服务（OpenAI 接口、MOSS、本地 ComfyUI / SD WebUI），并会自动加“方便拆层”的构图要求、一次多出几张再挑最好拆的那张 | 已完成 |
| 认出人物和部位 | 自动抠出人物、找到人脸，再把头发、脸、衣服、四肢分开 | 已完成 |
| 自动分层 | 输出按部位命名的图层，可以直接丢进 Photoshop 或 Cubism 继续改 | 已完成 |
| 补出被挡住的部位 | 头发背面、脖子、关节这些原图被遮住的地方补出来，**只补被挡的部分，不覆盖原画** | 已完成 |
| 自动铺网格 | 给每个部件铺一层三角网格，点分布均匀、不重叠、不翻面 | 已完成 |
| 自动绑定 | 建好旋转、弯曲、曲面三类控制器和骨骼，转头、抬手、眨眼可以直接用 | 已完成 |
| 动作与表情 | 内置 28 个表情、9 个动作（待机 / 挥手 / 说话 / 看 / 点头等）——**是预设模板，不是 AI 现编新舞蹈** | 已完成 |
| 面部捕捉 | 摄像头带动五官和头部 | 待验证（代码和测试通过，还需真实摄像头验收） |
| 语音与口型 | 本地合成语音并自动对口型，内置 50 个音色；也支持音色克隆（必须本人授权） | 合成已完成 / 克隆待验证 |
| 导出 | 分层 PSD、模型文件、动作、表情、物理配置 | PSD 与模型已完成，`.moc3` 实验 |
| 桌面宠物 | ① 工作台里的原生悬浮宠物：真模型在桌面上动，可拖动、可置顶 ② 命令行版：一个简易贴图宠物 | ① 已完成 ② 实验 |

![工作台界面](docs/assets/screenshots/workbench.png)

> 界面里的角色 `atelier-courier` 是本仓库自己画的原创矢量图，可以随仓库自由使用。早期用过的一些非原创测试图只放在文档里做算法对比，见 [第 7.4 节](#74-许可证与素材版权)。

## 3. 真实效果

下面的数字都是当前代码在本机实跑出来的，不是估算；原始记录在 [执行日志](docs/audit/EXECUTION_LOG.md) 里。

### 3.1 一张图变成 53 层，再验证拼回去和原图一样

![原图、分层切片与拼回对比](docs/assets/readme/atelier_layering_showcase.png)

- 处理一张 1024×1536 的立绘，**13.8 秒**出 **53 层** PSD（约 3.28 MB）。
- 把 PSD 每层单独读回图片、贴回原来位置，与程序输出的图层图片**53 层逐字节一致**；拼回去和原图的颜色误差为 **0.119**（肉眼看不出来）。
- 原来是层和层之间有 **349 个像素互相压着**，处理完变成 **0**；顺带把 891 个没被任何层认领的空隙补回来了。
- 程序会主动报告“建议人工看一眼”的地方（比如手肘处、只有一侧手臂、后发只有单边），不会假装完美。

### 3.2 铺网格、绑骨骼、放动作

<table>
  <tr>
    <td width="55%"><img src="docs/assets/readme/atelier_mesh_overlay.png" alt="网格与局部放大"></td>
    <td width="45%"><img src="docs/assets/readme/atelier_talk_motion.gif" alt="说话动作"><br><sub>左边：整张图的网格 + 局部顶点放大；本图：程序自己渲染的“说话”动作</sub></td>
  </tr>
</table>

- 同一张图，**10 秒**完成建模绑定：39 个图层、**5,259 个网格点 / 6,989 个三角面**、25 个控制器、51 个参数、28 个表情、9 个动作。
- 网格质量：没盖住的像素 **0**、退化的三角面 **0**、重叠边 **0**、长宽比最大 12.16（上限 12.5）。
- 拉扯测试：把网格推 10 像素后，露底比例只有 **2.26%**。
- 转头测试：实拍 42 帧转九个头方向，**翻面的三角面 0 个**；渲染速度约 **6.2 毫秒/帧**。
- 物理摆动：9 条头发/衣摆链连续跑 3,600 帧，中间还故意制造卡顿，**没有出现数值崩坏**。
- 5 个动作（待机、挥手、说话、看、点头）逐帧检查，全部**没有翻面、没有跑出画面**。诚实补充：挥手动作约第 120 帧手肘处能看到一点错位缝隙，所以我们没把它当成宣传图。

### 3.3 边缘处理三种方法对比

![边缘处理对比实验](docs/assets/readme/boundary_hybrid_benchmark.png)

同样 4 组难处理的形状（带毛刺、细丝、重叠、深凹），分别用三种方法处理并和标准答案比对，数值越小越贴合：

| 测试形状 | 只用像素 | OpenCV | **本项目的 C++ 内核** |
|---|---|---|---|
| 带内孔毛刺 | 2.804 | 1.097 | **0.910** |
| 2–3 像素细丝 | 2.222 | **0.656** | 0.676 |
| 互相重叠 | 3.454 | 1.012 | **1.003** |
| 深凹星形 | 2.441 | 0.982 | **0.930** |
| **平均偏差** | 2.730 | 0.937 | **0.880（比只用像素好 67.7%）** |

- 最大偏差从“像素法”的 50–89 像素，压到 **7–10 像素**。
- 代价也说清楚：细丝保留率三种方法是 `0.860 / 0.865 / 0.853`，C++ 方案略低一点点（会把最细的刺削掉）；单个部件的边缘计算耗时 C++ 是 34–62 毫秒，比像素法的 2.5–6 毫秒慢，但相对整体十来秒的流程可以忽略。

### 3.4 代码质量与测试

| 检查项 | 结果 |
|---|---|
| Python 单元测试（与线上 CI 同一份清单） | **367 个通过、3 个跳过**，用时 18 秒 |
| Go 部分测试 | 全部通过 |
| C++ 内核自测 | 全部通过 |
| 原生桌面端测试（Rust） | 全部通过（线上 CI 跑） |
| 项目自设的“红线”检查（不许塞回网页界面、敏感开关必须默认关闭） | 通过 |
| GitHub Actions 线上结果 | 全部绿色 |

> 有 3 个测试被跳过是正常的：2 个需要先手动下载语音模型，1 个只在 Windows 上才有意义。

## 4. 它是怎么做到的

不讲术语，只说思路。整套东西可以理解成三道关：

**第一道：认出“这是什么”。** 先让视觉模型把人物从背景里抠出来，再分区：哪是头发（前/后）、哪是脸、哪是眼睛、哪是衣服、哪是手脚。这一步是“猜”，允许不完美。

**第二道：把缺的地方补齐。** 原图里被身体挡住的后发、脖子、关节，程序按对称和延伸把颜色补出来，并且放在前景层的后面——这样一动，露出来的是补好的皮肤和头发，而不是透明窟窿。

**第三道：让它真的能规矩地动。** 这是本项目花力气最多的地方：补出来的每一块都要变成一张规整的三角网，点要均匀、面不能翻、不能留空；然后给每块配上“转头、抬手、呼吸”这类控制器。**只要有一项检查不过，程序宁可退回简单方案或者提示人工处理，也不会把坏的成品悄悄交给你。**

```mermaid
flowchart LR
    A["一张立绘"] --> B["认出人物和各个部位"]
    B --> C["把被挡住的部位补出来"]
    C --> D["整理边缘、去掉互相压着的部分"]
    D --> E["铺网格、建控制器"]
    E --> F["绑骨骼、加头发衣摆的摆动"]
    F --> G["能动起来：预览 / 面捕 / 放动作"]
    G --> H["导出 PSD / 模型 / 桌面宠物"]
```

几个能直观看懂的关键设计：

- **为什么网格不会翻面**：每次把网格点往均匀方向挪一点，都要先检查“挪完这片三角面还是不是正面朝上、面积还没缩成 0”，不满足就整批不接受。
- **为什么转头不穿帮**：不做昂贵的三维建模，而是给脸和头发做“带透视的二维位移”——头往左转，远的那侧眼睛会自然变窄，而不是整块平移出去。
- **为什么说话时嘴能被正确关上**：动作、面捕、语音、呼吸会同时想控制嘴。程序给“正在说话”设一个权重，说话时按语音走（停顿时真的闭嘴），不说话时再把控制权交回面捕和表情。
- **为什么生成的图不一定好拆**：生图时就把“双手要离开身体、头发别挡五官、背景要纯色”写进要求，出图后再按 5 项指标打分，挑最容易拆的那张。

<details>
<summary><strong>想深入看算法细节（点开，含公式与实现位置）</strong></summary>

- **分层不重叠**：每个部件同时用“颜色图 + 归属区域”表示，并保证同一像素最多属于一个可见层，从根上避免叠色和对闪。实现见 `core/segment_engine/`。
- **去白边（反混色）**：插画边缘常有白底羽化，程序按透明度反推真实前景色，并把分母下限设为 `0.22` 防止噪声被放大。
- **边缘精修内核**：C++17 动态库 `core/cpp_core/`（内置 Clipper2 1.5.4，BSL-1.0 许可），对外 16 个函数：9 个负责网格与参数、7 个负责矢量边界。用整数网格做布尔运算，避免浮点在细毛刺处产生破碎多边形。三层裁决为“像素掩码定底线 → OpenCV 清理 → C++ 光顺”，任一项不达标就回退（实测 30 个部件里有 2 个极小碎片走了回退）。
- **八阶段网格**：轮廓采样 → 三角剖分 → 小件弧面片 → 半权重平滑（最多 100 轮）→ 长宽比超限的三角面做不产生破洞、不产生悬挂点的细分 → 剔除针状退化面 → 四轮补齐覆盖 → 输出质量报告。
- **长宽比定义**：三角形最长边的平方除以 4√3 倍面积，等边三角形为 1，本项目触发阈值为 12.5。
- **2.5D 头部投影**：以头部中心点为准，按左右、上下转角算出近大远小的缩放与侧向收窄，再叠加歪头旋转，最后按权重把顶点移过去。
- **口型**：以 14 ms 张开、32 ms 闭合的非对称包络跟随音量，元音用软权重着色（代码注释原文 *"soft cues, not phoneme labels"*，即“软提示，不是音素标签”），不会把一句话硬切成五个口型。
- **哪些是自研、哪些是现成**：自研的是分层归属规则、三层边缘裁决、带防翻面守卫的网格流程、控制器与 2.5D 投影、语音控制权混合、以及“验证不过就明确报错”的部署闸门；直接用成熟组件的是 Clipper2、ONNX Runtime、ISNet / YuNet / MediaPipe / SCHP 等视觉模型、Kokoro 语音与 OpenVoice。许可登记见 [第三方许可清单](docs/audit/THIRD_PARTY_LICENSES.md)。
- 更长的推导见 [智能分层](docs/algorithms/intelligent-layering.md)、[网格生成](docs/algorithms/mesh-generation.md)、[绑定与 2.5D](docs/algorithms/rigging-and-25d.md)。

</details>

## 5. 一张图到成品

### 5.1 中间会生成哪些文件

每一步都会把结果存成文件（图层图片 + 一个说明清单），而不是黑盒一口气跑完。好处是**你可以在任意一步接手**：只想让画师拿 PSD 去改，就只跑第一步；已经有自己的 PSD，就直接导入。

- **第一步产出**：一堆按部位命名的图层图片，加一个 `layers.json` 清单（记录每层叫什么、是否显示、谁在前面、哪块是补出来的）。
- **第二步产出**：一份“骨架说明” `studio-graph.json`，记录头顶、眼睛、嘴、脖子的位置，以及哪些部件互相压着、哪些部件缺失（比如只有一只手，它会明确告诉你少了另一只）。
- **第三步产出**：模型文件、动作、表情、物理配置。
- **最后一步**：判断能不能直接用——**没通过官方验证就明确标记为“半成品”，不会含糊其辞。**

> 同一个角色在不同入口显示 53 层 / 39 层 / 44 层是正常的：入口不同，对“隐藏背面层”和“再细分”的策略不同，不是丢层。

### 5.2 程序由哪几块组成

| 部分 | 用什么写的 | 负责什么 |
|---|---|---|
| 你看到的界面 | Rust（自带窗口，不套浏览器） | 6 个页签的操作、实时预览、桌面宠物 |
| 摄像头面捕 | Rust（独立小进程） | 采集画面、算五官动作；单独进程，崩了不影响主界面 |
| 中间调度 | Go（单个可执行文件） | 在本地转发请求、启动和守护 Python 任务、管理密钥 |
| 画图与算法 | Python | 抠图、分层、补全、网格、绑定、导出、口型 |
| 几何内核 | C++17 | 网格计算与边缘修整的“快车道” |

为什么不套浏览器：所有画面直接在本地窗口里画，省掉一层转换，打包成一个安装程序就能用；软件启动前也会自动检查有没有人偷偷把网页界面塞回来。

**隐私相关的默认值**：摄像头、麦克风、声音克隆、联网语音、实验性 `.moc3` 五个开关**默认全部关闭**，需要你自己打开。API Key 存在本地加密文件里，不会写进普通配置文件。

## 6. 怎么用

### 6.1 下载安装（Windows）

| 方式 | 拿什么 | 注意 |
|---|---|---|
| **推荐：最新安装包** | 打开仓库的 `Actions` → `Native Desktop Build` → 最新一次成功记录 → 下载 **`native-studio-installer`**（约 362 MB，装完自带运行环境） | 文件只保留 30 天，下载要登录 GitHub。**别错下成 `native-standalone-exe`**（约 9.5 MB，那只是外壳，单独跑不起来） |
| 正式发布版 | [Releases](https://github.com/mw2wbyys6t-sudo/live2d-auto-pipeline/releases) 里最新的 `v0.10.13` | 版本比较旧，图省事可以先用它；要看新功能请用上面那个 |
| 自己打包 | 本机装好 Rust、Go、Python 3.12、Inno Setup 6，按下面的折叠步骤执行 | 给开发者用，可以自己配签名 |

安装包会装到当前用户目录，不需要管理员权限，升级也不会删你的 `profile/` 数据。

> **能自动更新吗？** 更新功能本身已经做好（带签名校验，签名不对就不装），但现在还缺三样东西：仓库里配置好签名证书、发布时带上公钥、以及用新版本打一个标签并上传更新清单。所以**现在还不能从 `v0.10.13` 自动升到新版**，需要手动下载安装包。

<details>
<summary>展开：在 Windows 上自己打包（与线上自动构建一致）</summary>

```powershell
# 1. 红线检查 + 编译三端程序
python scripts/check_native_redlines.py
Push-Location api
go build -trimpath -tags nomsgpack -ldflags "-s -w -H windowsgui" -o live2d-api.exe .
Pop-Location
cargo build --release --locked --manifest-path native/face_tracker/Cargo.toml
cargo build --release --locked --manifest-path native/studio/Cargo.toml

# 2. 组装自带的 Python/Go 运行环境
python scripts/build_desktop_bundle.py --dest "$env:TEMP\l2d" --go-exe api/live2d-api.exe --face-tracker-exe native/face_tracker/target/release/face_tracker.exe
if (Test-Path desktop/bundle) { Remove-Item -Recurse -Force desktop/bundle }
Move-Item "$env:TEMP\l2d" desktop/bundle

# 3. 生成安装包（结果在 dist/installer/）
& "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" "/DStudioBundle=$((Resolve-Path 'desktop/bundle').Path)" "/DStudioShell=$((Resolve-Path 'native/studio/target/release/pygmalion-studio.exe').Path)" desktop/studio-preview.iss
```

</details>

### 6.2 上手四步（用命令行）

**先准备**：Python 3.11 或 3.12、CMake 与 C++ 编译器、Rust、Go 1.26。

```bash
# 装依赖（用官方源，第三方镜像的版本常常太旧）
pip install -i https://pypi.org/simple -r requirements.txt

# 编译 C++ 内核
cmake -S core/cpp_core -B core/cpp_core/build -DCMAKE_BUILD_TYPE=Release
cmake --build core/cpp_core/build --parallel 2
```

下面四步在干净目录里逐条实跑过，全部成功：

```bash
# ① 拆分图层并导出 PSD（把 --image 换成你自己的图）
python scripts/studio_segment_52.py --image docs/assets/demos/atelier-courier.svg \
  --output ./out/clipper_svg --mode auto --boundary-refine clipper --export-psd

# 把 PSD 合成一张整图，作为下一步的输入
mkdir -p ./out
python -c "from psd_tools import PSDImage; PSDImage.open('./out/clipper_svg/atelier-courier.psd').composite().save('./out/input.png')"

# ② 一键建模：分层 + 网格 + 绑定 + 动作表情
python scripts/studio_build_deploy.py build --input ./out/input.png \
  --out ./out/build_full --name Atelier --check-motion --quiet

# ③ 用原生工作台做无窗口验证（先 cargo build --release --locked --manifest-path native/studio/Cargo.toml）
mkdir -p ./out/native_doc          # 注意：这步必须先建目录，否则会报错
./native/studio/target/release/pygmalion-studio --import-psd ./out/clipper_svg/atelier-courier.psd ./out/native_doc
LAY=$(find ./out/native_doc -name layers.json | head -n 1)
./native/studio/target/release/pygmalion-studio --audit-25d "$LAY" ./out/audit25d
./native/studio/target/release/pygmalion-studio --render-motion "$LAY" \
  ./out/build_full/model/motions/Atelier_talk_00.motion3.json ./out/motion_talk

# ④ 生成桌面宠物包
python -m core.workflow --input ./out/input.png --deploy-desktop --output ./out/pet_workflow
```

**产出在哪里**：

- ① `./out/clipper_svg/`：`atelier-courier.psd`、`layers.json`、各层图片。
- ② `./out/build_full/model/`：模型文件、`expressions/`、`motions/`（动作文件名形如 `Atelier_talk_00.motion3.json`）。
- ③ `--import-psd` 会新建一个 `pygmalion-XXXX` 随机子目录放 `layers.json`，所以上面用 `find` 取路径；渲染的帧在 `./out/motion_talk/`。
- ④ `./out/pet_workflow/pet_packages/live2d_pet/`：`pet_config.json` + `run_pet.py`。**这是一个简易贴图宠物**（装了 `pygame` 就能跑，点一下换表情、拖动换位置），动画是整体摇摆和呼吸，不是真正的分部件 Live2D 模型——想要真模型宠物请用工作台里的「`5 桌宠中心`」。

### 6.3 填 AI 生图的 Key

1. 在软件 `设置（Ctrl+,）` 里填 Key，会存到本地加密文件里（不会写进普通配置，也**不要贴到代码仓库或公开聊天**）。
2. 先点“免费测试”：只验证能不能连上、Key 对不对，不消耗出图次数。
3. 再点真实出图：会消耗额度，软件会弹窗确认，并且清楚区分“免费测试通过”和“真的画出来了”。如果额度不够或 Key 没权限，会直接报错，并可以改用本地引擎或导入自己的图。

### 6.4 面捕、语音与两种桌面宠物

- **面捕**：先在软件里授权摄像头（默认关闭），然后由独立的采集进程驱动五官；没摄像头或权限被拒时会明确提示，不会假装有数据。
- **语音**：本地语音需要先下载音色模型（`python scripts/download_models.py --model tts`）；克隆别人声音前必须确认授权，不允许未经同意克隆他人声纹。
- **桌面宠物两种形态**：
  - **工作台原生宠物（推荐）**：真模型悬浮在桌面，透明背景、可以拖动、可以置顶，会做待机小动作。
  - **命令行贴图宠物**：就是上面第 ④ 步的结果，整张图一起晃，适合快速看效果，不是真骨骼动画。

### 6.5 常见问题

1. **我需要自己装 Python 或者买 Live2D Cubism 吗？**
   用安装包就不用装 Python；不买 Cubism 也能用全部“能动的模型”功能。只有你想导出 `.cmo3` 去 Cubism 里精修，才需要自己装官方 Cubism Editor（商业软件，本项目不含授权）。
2. **AI 画一张图就能直接变成完美的 Live2D 吗？**
   能直接动起来，但只到“初稿”水平。要上直播或商用，请按软件提示的位置（手肘、单侧肢体、后发遮挡等）微调。
3. **为什么层数一会儿 53、一会儿 39、一会儿 44？**
   不同入口对隐藏背面层和细分的处理策略不同，不是丢层。以实际导出的 PSD 为准。
4. **做出来的模型在 Cubism 或 VTube Studio 里一定能完美播放吗？**
   不能保证。PSD 导入 Cubism 是标准流程；直接生成的 `.moc3` 还是实验功能，本机没通过官方播放验证。文档里早期 Q 版角色的导入截图确实有接缝瑕疵，我们不拿它冒充现在的效果。
5. **装完 `live2d-py` 提示找不到 `live2d.v3`？**
   pip 默认装成了 1.x，改 `pip install live2d-py==0.8.1`。

## 7. 不足、计划与开源说明

### 7.1 目前做不到 / 做不好的

- **复杂结构还是要人来收尾**：很卷的发丝、多层蕾丝、不对称披风、手持道具、紧贴身体的配饰容易粘在一起或漏拆。挥手动作在约第 120 帧手肘处有一道错位缝。
- **补全只是“补形状”，不是重画**：被挡住的大面积花纹，补出来的是底色结构，不是原画细节。
- **`.moc3` 别当成品用**：能写出来、结构检查能过，但没通过官方播放验证，默认关闭。
- **面捕和语音要看你的机器**：面捕需要真实摄像头验收；语音模型要自己下载；没有显卡/显示环境的服务器跑不了官方播放检查。
- **物理是“摆动”，不是布料仿真**：极端甩头或叠很多动作时仍可能穿模。
- **配置要求**：十来秒的出稿速度对应 1024×1536 左右的原图和纯 CPU 计算；如果要用本地大模型生图，需要额外下载几个 GB 并占用显存，薄本建议用云端生图。
- **代码里还有历史遗留**：架构检查目前记录 8 处旧的反向依赖，暂设成“只提示不拦截”，已列入清理计划。

### 7.2 接下来要做的

| 计划 | 状态 |
|---|---|
| 修手肘错位、单侧手臂、脖子位置估计不准这些具体问题 | 进行中 |
| 在有显示环境的机器上真正跑通 `.moc3` 官方播放验证，通过才摘掉“实验”标签 | 待做 |
| 界面框架升级到新版本；配好签名证书后发布能自动更新的正式版 | 待做 |
| 清掉 8 处历史遗留依赖，把“只提示”改回“不通过就拦” | 待做 |
| 找许可兼容的开源补全模型，替换现在的占位接口 | 调研中 |

**明确不做的**：不提供盗版的 Live2D 商业导出器；不把没验证过的东西说成能商用；不把网页界面重新塞回桌面端。

### 7.3 参与贡献

欢迎提 Issue、补充对比测试、改文档。提交前请：

1. 先看 [AGENTS.md](AGENTS.md) 的规则，功能完成度按“已完成 / 待验证 / 实验 / 未做”如实写，并在 [执行日志](docs/audit/EXECUTION_LOG.md) 记录怎么复现。
2. 本地跑通这几项（不要靠删测试过关）：

   ```bash
   python3 scripts/check_native_redlines.py                                  # 红线检查
   python -B -m pytest -q live2d_builder/ core/cpp_core/test_cpp_core.py     # 核心测试
   (cd api && go test ./...)                                                 # Go 测试
   cargo test --locked --manifest-path native/studio/Cargo.toml              # 桌面端测试
   ```

3. 额外三条硬要求：**不许把网页界面塞回桌面端**；**新增依赖或模型先核对许可**；**绝不提交密钥、证书、私钥，也不要把别人的私人插画传上来**。

### 7.4 许可证与素材版权

- **项目许可**：[AGPL-3.0-only](LICENSE)。简单说：你可以自由使用和修改，但如果你改完拿去做成在线服务给别人用，需要把源码也提供给他们。商业授权相关信息见 [许可策略](docs/license-policy.md) 与 [NOTICE](NOTICE)。
- **主要第三方组件**（完整清单见 [第三方许可清单](docs/audit/THIRD_PARTY_LICENSES.md)）：

| 组件 | 许可 | 用途 |
|---|---|---|
| 界面框架（Rust `eframe` / `egui`） | MIT / Apache-2.0 | 桌面窗口 |
| 几何库 Clipper2 | BSL-1.0（宽松） | 边缘修整 |
| OpenCV / NumPy / SciPy / Pillow / psd-tools | 宽松许可（Apache / BSD / MIT 系） | 图像与 PSD 处理 |
| Kokoro 语音模型、sherpa-onnx | Apache-2.0 | 本地语音合成 |
| OpenVoice V2 | MIT | 声音克隆（用真人声音仍需本人授权） |
| `live2d-py` 包装 / **Cubism Core** | 包装是 MIT；**Core 是 Live2D 公司专有许可** | 只用于本机验证；安装包里**不捆绑** Core |
| ISNet / YuNet / MediaPipe / SCHP 等视觉模型 | 各自许可不同 | 下载前软件会要求你确认许可 |
| Potrace / VTracer | Potrace 为 GPL-2.0-or-later | 仅作研究对比，**不进正式版本** |

- **商标**：Live2D、Cubism 是 Live2D 公司的商标。本项目是第三方独立工具，与其没有隶属或背书关系。
- **素材版权**：`docs/assets/demos/atelier-courier.svg` 是本仓库自绘的原创角色，可随仓库自由使用；文档里少量早期测试图（如 `nona`）只用于算法对比，**不代表你可以拿去做商业角色**，请用自己拥有版权的图。

<div align="center">
<p><strong>Pygmalion Studio</strong> — 把第一张画交给程序，把最后的细节留给你。</p>
</div>
