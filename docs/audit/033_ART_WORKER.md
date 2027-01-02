# 033 创想工作区素材助手

2027-01-01，Windows x64，原生工作台 feat/spatial-floating-atelier。以下证据路径均以仓库同级目录 ../acceptance/art33 为起点。

## 实现

- 默认从内置离线生成开始。也可指定本机服务、自定义图片 API，或继续使用原先的生成任务服务。四种方式独立选择，失败时不自动换服务。
- 角色预设结合用户输入的发型、服装和画风形成生成描述。关联项目角色后显示名称，支持取消关联。旧服务任务传递角色编号，本机与自定义方式不上传项目或角色编号。不能仅凭名称还原同一人的视觉特征。
- 右栏保留最近四个临时结果，可查看描述、继续修改和选择图片上画布。采用之前不替换当前编辑内容。退出后不保留密钥与未采用候选。取消任务可结束本地子进程，不能撤销第三方已接收的付费请求。
- 自定义接口支持后缀 /images/generations 的 JSON 协议，支持 base64 或经项目下载校验的 HTTPS 图片。本机接口支持回环地址的 /sdapi/v1/txt2img。自定义接口需逐次确认发送描述，凭据通过标准输入管道传递，地址变化即清除密钥。拒绝跟随请求重定向，不向图像下载地址转发请求头里的凭据。
- 内置模式复用已登记的补画模型，空白底、整幅遮罩，保留模型原有安全检查。内存较少的 Windows CPU 环境采用只读映射。内置模型任务最长等待三小时，接口为二十分钟，有已用时显示。只打开经仓库清单逐文件校验的权重，严格检查每个参数的名称、形状、数据边界，不从网络加载代码或权重。

## 测试与证据

| 状态 | 检查 | 命令或输入 | 结果 |
| --- | --- | --- | --- |
| A | 请求和图片回读 | Python 3.14，python -B -m pytest -q tests/unit/test_studio_art.py | 退出 0，11 项通过，pytest.log |
| A | 原生状态和凭据 | cargo test --manifest-path native/studio/Cargo.toml --locked --offline generation::tests | 退出 0，3 项通过，rust.log |
| A | 预装环境与本机回环模拟接口 | installer33/final/python/python.exe -B -X utf8 installer33/final/app/core/image_gen/studio_art.py 目标.png，标准输入来自 test_studio_art.py 的示例请求 | 两种协议均退出 0，输入中文，已读回 257 × 320 透明 PNG，见 final-api/proof.json、local.png、api.png |
| B | 真实外部生图服务 | 未传输用户密钥或素材，未进行计费调用 | 各服务的具体模型、鉴权及收费待用户配置验证 |

## 本机专用加速入口

本机 ../Pygmalion-GPU.cmd 启动同一份 ../acceptance/installer33/verified/pygmalion-studio.exe。只给生图指定 ../acceptance/art33/gpu-python/python.exe。独立解释器使用本机 Python 3.14 的库和 ../validation-013/cuda-runtime，未修改系统设置、已安装文件、生产代码或其他工具的解释器。

B 本机驱动探测通过。用独立解释器运行 driver.py，退出 0，识别 RTX 2060、驱动接口 13030、torch 2.14.1+cu130、diffusers 0.43.0，见 driver.log。用同一解释器和已安装的 studio_art.py 运行回环测试，两种协议均退出 0，图片见 gpu-api/。首次显卡运算探测前可提交内存仅 1868 MiB，保留 1400 MiB 后触发预检保护，未进行并发模型推理。

C 后续在系统可提交 2524 MiB 时，以独立进程限制 1124 MiB 做了轻量显存探测。torch 成功建立上下文和 256 × 256 张量，矩阵乘法未通过，见 probe3.log。只证明设备可识别，不证明 GPU 已能出图。

C 0.11.0 内置离线验收在 Windows 低内存模式下以 CPU 推理。从 01:42:54 到 03:01:17 持续约 78 分钟，峰值私有内存 1332162560 字节，最后采样工作集 1059999744 字节、累计 CPU 用时 9752 秒，见 track.log。该速度不适合即时预览。为释放资源验证 0.11.1 按模块临时上转单精度的优化，通过原测试会话主动取消 0.11.0 进程，退出码 1，未生成 PNG，不计为出图成功。新版结果独立验收。

0.11.0 从仓库根目录运行下列命令，设置 HF_HUB_OFFLINE=1、TRANSFORMERS_OFFLINE=1、MKL_NUM_THREADS=2、OPENBLAS_NUM_THREADS=1、OMP_NUM_THREADS=2 和 LIVE2D_MODELS_DIR 指向 installer33/runtime/models 的绝对路径。

```powershell
'{"engine":"builtin","prompt":"adult woman forest ranger, dark blue hair, green long coat, leather boots, brown belt, original character","negative_prompt":"multiple people","width":320,"height":480,"seed":145}' | & ../acceptance/installer33/runtime/python/python.exe -B -X utf8 core/image_gen/studio_art.py ../acceptance/art33/ranger.png > ../acceptance/art33/run.json 2> ../acceptance/art33/run.log
```

## 资源和限制

沿用 core/segment_engine/sd15_manifest.json，stable-diffusion-v1-5/stable-diffusion-inpainting 版本 8a4288a76071f7280aedbdb3253bdb9e9d5d84bb，模型许可 CreativeML OpenRAIL-M。随包模型卡说明训练与 LAION 数据有关，未获取或重新分发训练集。使用和分发需遵守随附 LICENSE.html 的使用限制，保留归属与许可。未新增预训练模型。运行时使用 Python 3.12.10、diffusers 0.43.0 与 transformers 5.19.0（Apache 2.0）、torch 2.14.1（发行包内含多项第三方许可，详见 dist-info）。旧 final-bundle 和 stage-026 经检查有缺件，不能直接作为安装依据。补全核验后采用 installer33 组装的运行时。上次验证会话被中断，mem.py 的过程输出不作为验收依据。

## 0.11.1 离线实测

证据在同一仓库外的 `../acceptance/patch33`。本次用已有随包依赖和模型复测，没有新增任何权重。Windows x64，i7-10750H，内存约 16 GB，CPU 版 torch 2.14.1，AVX2。原有内存紧张时的只读映射保持半精度。本版仅在低内存 CPU 推理范围内把当前卷积、线性层、批量矩阵乘法和注意力运算临时转为单精度，再按原类型返回。权重文件保持原样，沿用原有安全检查。普通内存路径、显卡和自定义服务不使用此优化。

- A　同机小规模试验，timing.py 使用 2 线程和固定输入，320 输入与输出通道、24 × 16 卷积从 1.4386 秒减至 0.041 秒。这是单次算子观测，不能推算整张图片的加速倍数。随包解释器运行 cpu-proof.py，四种算子均通过容差检查、上下文退出后结果一致，详见 cpu-proof.log。
- A　随包解释器实际运行 `final/python/python.exe -B -X utf8 final/app/core/image_gen/studio_art.py 输出.png`，标准输入见 art-input.json、aviator-input.json、knight-input.json。HF_HUB_OFFLINE 与 TRANSFORMERS_OFFLINE 均为 1。未发送描述到互联网。前两次退出 0，320 × 480，16 步，随机编号 145 和 233。ranger.png 用时 155.59 秒，aviator.png 为 179.47 秒。返回值 run.json 和 aviator.json 均报告安全检查完成。第三次编号 368 返回 1，安全检查拒绝，未写图。没有关闭检查，也没有把失败计为成功。飞行员一次长描述中有模型文本长度警告，描述过长时末尾细节可能丢失。
- C　两张图均非完整全身。运行 `python -B -u ../acceptance/patch33/from-art.py ranger aviator` 在 0.11.0 升级到 0.11.1 的隔离副本中回读并编译，退出 0。分别为 23 层及 35 层，运行库就绪，网格问题为空，顶点权重 1258/1258、2566/2566。两者全身绑定均为 false，前者缺乏一侧手臂及双腿，后者缺手掌与腿部。见 from-art.log 与 reach-check 里的报告。不可用这些图证明能自动生成完整全身皮套。建议在采用结果前核对构图，选用头顶、双手和脚底都在画布内的立绘。
