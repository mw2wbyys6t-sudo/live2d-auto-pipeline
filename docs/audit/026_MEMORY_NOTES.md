# Windows 图像任务的内存与并发保护

2026-12-30。测试机 Windows x64，i7-10750H，16 GB 级物理内存。依据[上次的资源耗尽事件与回归记录](PERFORMANCE_BENCHMARK.md)做增量修改。两个 Python 进程发生的访问冲突缺少堆栈，无法据此确认其根因。

## 入口和策略

- [推理守卫](../../core/segment_engine/inference_guard.py)使用当前 Windows 登录会话的命名互斥锁。即使两个程序的临时目录、数据路径不同，也能共享一个执行位置。进程异常退出后由 Windows 收回句柄。没有依赖残留锁文件的超时推断。其他平台的调度维持原样。
- [原生单图桥](../../scripts/studio_segment_52.py)在生成临时分层前申请执行位置。[批量工作台](../../core/production/pipeline.py)的 layers 阶段覆盖手工及自动两条路径。原有语义分层、局部修复、提示分割和直接调用 SD 1.5 的入口也会申请。批量最多等待 90 秒，交互入口最多等待 2 秒。超时返回可重试的错误。嵌套的同一线程复用外层执行位置。
- 从单纯导入模块改为按设备需要加载 Torch。等待时不提前加载该运行时。进入执行位置后，Windows 子进程限制 OpenCV、OpenMP、MKL 和 OpenBLAS，保留已有的单线程设置。已加载的 BLAS 在存在随包 threadpoolctl 时由它限制。任务结束或抛异常恢复环境及 OpenCV、BLAS 配置。专业部件、扩散推理及对应 ONNX 会话的 CPU 线程上限为 2。未更改系统设置或引入必装依赖。
- 读取 Windows GlobalMemoryStatusEx 的可用提交量。一般任务要求至少 1 GiB。专业部件网络加载前要求可用量至少为检查点文件体积加 1 GiB。CPU 首次载入 SD 1.5 时按清单的半精度张量体积乘二，加 1 GiB 余量，约 6.1 GiB。复用缓存时不再附加整份权重。GPU 保留原有低提交量下的卸载策略。内存值获取失败时仍有互斥保护。

## 已核验范围 A

从仓库根目录执行 `python -B -m pytest -q -p no:cacheprovider`，指定 `core/segment_engine/` 下的 `test_inference_guard.py`、`test_sd15_inpaint.py`、`test_local_patch.py`、`test_automatic_diffusion.py`、`test_semantic_degradation.py`、`test_neural.py`、`test_anime_body_boundaries.py`、`test_prompted.py` 和 `scripts/test_studio_segment_52_completion.py`。退出 0，97 项通过，12.00 秒。使用独立临时目录，保留记录 `../acceptance/memory-026-focused-final.log`。测试覆盖子进程争用、持锁进程意外退出、低提交量拒绝写入、CPU 权重预检、同线程嵌套和异常后的配置恢复。`git diff --check -- core/segment_engine scripts/studio_segment_52.py` 退出 0。

再以原 0.10.15r 安装副本的内置解释器运行本次工作树源码。使用独立锁名、临时目录和空模型目录，经 runpy 执行 `scripts/studio_segment_52.py --image <Kenney-Female person.png> --output <隔离目录> --max-side 256 --mode fast --completion classical`。原图 192 × 256，日志、输入摘要、JSON 和输出文件见 `../acceptance/memory-026-cli-ks5x2sh6/`。

| 条件 | 退出码 | 观察 |
|---|---:|---|
| 父进程实际持有同名锁 | 1 | 返回任务占用提示，旧分层清单内容未变，没有载入 Torch |
| 通过测试进程注入仅余 205 MiB 的检测值 | 1 | 返回可用提交量及所需量，旧清单未变，没有人为耗尽机器内存 |
| 解除占用并恢复系统内存读取 | 0 | 同一输入输出 14 层和 14 个对应 PNG，原图 SHA-256 不变 |

## 尚需验证的范围 B 和 C

预检只反映采样时可用的提交量，没有向系统预留内存。其他软件、原生视频渲染和未接入守卫的任务仍可能在推理期间使用大量内存。本轮轻量测试未载入真实扩散或专业部件权重，也不能证明多小时并发压力下没有访问冲突。需要在新装配中依次复核专业推理、SD 1.5 冷启动及批量与交互任务重叠时的拒绝提示。
