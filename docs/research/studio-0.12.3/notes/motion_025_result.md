# 0.10.15 原生动作补帧验证

代码已就绪。仅改动 studio-main/native/studio/src/motion.rs 与新增的 motion/smoothing.rs。未执行发布构建、安装、GUI 或网络操作。

## 使用与保护

在「动画与曲线」中载入 motion3 或完成本地视频重定向。左栏姿势校正下方提供「补帧」50、60 与「还原」。默认保持原动作。切换 50/60 时始终从本次原稿计算。保持播放状态、播放位置、速度、选中曲线、原始时长、循环、事件、淡入及姿势校正设置。工程快照和另存输出当前可编辑的动作与帧率、段数、点数。每次成功切换或还原都清空另存路径，避免误覆盖上一版本。

原始快照只在打开的这段动作内有效。载入其他动作、关闭工程后快照不再可用。补帧后若改过关键帧、曲线或循环等文档内容，切换与还原都会被拦截，保留编辑和目标路径。可显式点击「保留当前编辑并释放原始快照」。该按钮不改动任何当前关键帧。

算法采用非等距加权调和切线插值。拐点及停留段使用零切线，新增值限制在相邻原始关键帧范围内。原有时间和值按原 JSON 数值逐一复制。仅接受 motion3 的纯线性参数轨道，整段拒绝含贝塞尔、阶梯、反阶梯、重复轨道 ID 或非法时间的动作，保留原文件。只升帧，时长不超过 600 秒、最多 512 条轨道、30 万个点，沿用原生加载器 8 MiB 上限。补帧不恢复跟踪阶段没有采样到的细节，实际预览刷新率仍受硬件影响。

## 实测

从 studio-main 运行 cargo test --manifest-path native/studio/Cargo.toml --offline motion:: -- --nocapture。12/12 项通过，含新增 5 项。见 acceptance/motion-025-tests.log。第二次以环境变量 STUDIO_SMOOTH_TEST_INPUT 指向 acceptance/installed-flow-024/dance.motion3.json，STUDIO_SMOOTH_TEST_OUTPUT 指向新的空目录，执行同一命令，12/12 通过。见 acceptance/motion-025-real.log。实测顺序为原稿、50 fps、60 fps、还原。每次原生另存后均经原生加载器回读。

真人舞蹈跟踪数据时长 4.2 秒，10 fps，27 轨道，877 点。原文件 SHA-256 为 1856e269f06ae21789e0b172b51cfe5e8f60ad70e5a230a1afd7407f46ee1ac4。

| 目标 | 原始时间和值精确保留 | 总点数 | 与 Python 参考实现逐点最大绝对误差 |
|---|---:|---:|---:|
| 50 fps | 877/877 | 5697 | 0 |
| 60 fps | 877/877 | 6831 | 0 |

实测输出在 acceptance/motion-native-025/smooth-50.motion3.json、smooth-60.motion3.json 和 parity.json。Python 对照使用 scripts/studio_smooth_motion.py 的 resample，50 fps 对照还与已验证的 Samples-0.10.14/dance-smooth-50.motion3.json 直接比较一致。以上为原生编辑器数据、播放采样、保存回读与逐点对照测试，未作 GUI 交互或新的视频渲染验证。
