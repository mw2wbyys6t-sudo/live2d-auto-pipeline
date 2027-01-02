# 0.10.15 分卷模型导入复核

已在 `native/studio/src/legacy_projects.rs` 接入普通 ZIP 与任意选中 .zip.001 至 .zip.999 分卷，`command_palette.rs` 增加中英文检索。原有工程恢复和 PSD 导入逻辑保留。主任务负责文件选择及拖放路由。

## 内核和安全验证

2026-12-30，Windows 本机，未改动仓库其他产品文件、旧安装包或原始模型分卷。只扫描所选文件同一目录的同名数字后缀分卷。按编号排序并校验连续性，拒绝零号、编号溢出、重复、缺卷、空文件、目录、链接、Windows 重解析点及合计超限输入。后台使用匿名临时文件按限额流式合并，检查 ZIP 结尾和注释长度，拒绝传统多磁盘格式。分卷按 `model.zip` 发送至既有本机接口，不在用户原目录创建文件。

运行 `cargo test --offline --locked --manifest-path native/studio/Cargo.toml -j 2 zip -- --test-threads=1`，首轮 7 项通过，补充最长 ZIP 注释与 Windows 打开时的重解析点保护后 8 项通过，1 项私有素材诊断默认忽略。最终日志为 `archive-025-tests-final.log`。更早一次编译恰逢并行开发中的 motion/smoothing.rs 尚未创建，初次失败日志保留在 `archive-025-initial-check.log`。

运行 `cargo test --offline --locked --manifest-path native/studio/Cargo.toml -j 2 -- --test-threads=1` 当时工作树 155 项通过，2 项本地素材诊断默认忽略。完整记录见 `archive-025-native-full.log`。分卷实测随后通过独立调用显式运行。两份所属源码的 `git diff --check` 通过。

后端核查确认 Go 请求体上限为 129 MiB，ZIP 上限为 128 MiB。Python 最多读取 2048 项、展开总量最多 512 MiB，普通运行资源单个最大 64 MiB，PSD、PSB、CMO3、CAN3、VBridger 等创作文件只索引、不解压至运行副本。成功导入时 Go 保留原始 source.zip，并将作品记录标记为需要复核。

## 真实分卷和本机 API

0.10.15 原生测试程序调用实际 `import_model_zip`，通过仅监听 127.0.0.1 的托管会话连接隔离安装的 0.10.14 Go、Python 和 Core。服务进程使用单独的新临时用户数据、文档、缓存与输出目录，受随机会话认证保护，并核对健康接口返回的进程编号。未调用用户正在使用的服务，未开启 GUI，未向外部上传。

用户五个原始分卷合计 127,049,462 字节，按编号合并的 SHA-256 为 `30be9f3b7ff2049681276ffb49c123f246e9fb00bee39ebd34fcc02ce176d74c`。独立检查了以下四次真实导入。

| 选择 | 耗时 | 新建历史记录累计 | 导入后原包摘要 |
|---|---:|---:|---|
| .003 | 3.286 秒 | 1 | 一致 |
| .001 | 2.717 秒 | 2 | 一致 |
| .005 | 2.904 秒 | 3 | 一致 |
| 普通 ZIP | 2.489 秒 | 4 | 一致 |

四次均退出 0。每次独立读回 52 项 ZIP 目录、1 个模型的 MOC3、5 张纹理、23 个表情和 8 个动作引用，确认相关文件存在，131,737,107 字节 PSD 和 18,664 字节 VBridger 仅存在于原包，未写入运行副本。Core 一致性检查为 true，仍保留 `review_required=true`、`runtime_ready=false`、`qualified=false`。服务正常退出，临时私有文件已清理。五个源文件的大小、修改时间和合并摘要与测试前一致。

结果见 `archive-025-api-final.log`。可重复的独立验收脚本为 `archive_025_check.py`，已再运行一轮四种选择，结果见 `archive-025-rerun-script.log`。在仓库根目录使用 `python -B ../acceptance/archive_025_check.py --install <隔离安装根目录> --parts <用户授权的分卷目录> --test-bin <本次编译的原生测试程序>`，脚本只接受本次五卷样例的预期尺寸和完整摘要。新安装版完成后可对该后端重复同一验证。

本次 A 范围仅为指定分卷及普通 ZIP 的读取、实际本机接口导入、Core 一致性和导入记录回读。GUI 选择和拖放、新版安装后运行、实际视觉表现及官方工程编译均需各自验收。传统 .z01 跨磁盘 ZIP、RAR 与加密压缩包不在本功能范围内。
