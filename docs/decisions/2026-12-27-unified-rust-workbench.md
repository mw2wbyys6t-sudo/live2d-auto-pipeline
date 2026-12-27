# 2026-12-27 统一 Rust 桌面工作台

context: `codex/studio-production-013` 提供最新后端与 Web 工作台能力（生产队列、AI 人像分层、局部补画、绑定/动作验证、模型 ZIP 导入）；`feat/native-studio-polish` 提供 Rust egui 原生工作台（5 模式、PSD/LayerIR、2.5D 预览、合规面板）。两者均基于 `main` 且模拟合并无冲突。

choice:
- 合并两分支到 `feat/unified-rust-workbench`，以 `native/studio` 作为默认桌面入口并改二进制品为 `pygmalion-studio`；旧 Web/Tauri 壳保留为兼容/调试入口。
- 原生工作台自行监管打包的 `live2d-api`（随机回环端口、stdin 令牌、`/__desktop/health` 身份/版本/PID 校验、进程树清理），所有请求经共享 `api.rs` 注入托管 Cookie/Origin。
- 迁移服务端能力到原生 UI：批量生产队列与回流、AI 分层方式与图层依据、AI 精细选区/局部补画、立绘/绑定检查、模型 ZIP 导入、动画性能片段、面捕校准；不重写 Go/Python 接口契约。
- 浏览器 MediaPipe WASM「视频转动作」不伪造原生实现，保留旧 Web 兼容入口，原生姿态模型/权重留待 M6 批准。

ruled-out:
- 保留 Tauri + Next.js WebView 作为默认桌面壳（与“Rust 成为唯一工作台”目标冲突）。
- 在原生端复制一套 Go 生产队列/分层逻辑（重复实现与漂移风险，复用本机 API 即可）。
- 把浏览器 WASM 姿态估计直接塞进 Rust（缺少已批准的模型/权重与宿主验收环境，无法诚实宣称完成）。
- 删除旧 Web/Tauri 源码（破坏回退与调试路径，超出本轮范围）。
