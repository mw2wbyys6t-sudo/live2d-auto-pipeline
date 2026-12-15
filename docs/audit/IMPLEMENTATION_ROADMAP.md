# 实施路线图

基线为 `91757d78349f25a99227fa3b911f3e411d1b9a28`，分支为 `audit/project-evolution-20261212`。AUD-001、AUD-008-A/B/C 已修复并完成对应回归，整体阶段仍待验收。每项先调查入口与失败样本，增量修改后记录输入、环境、命令、退出码及真实产物。

## 第一阶段 · 修复现有能力（P0/P1）

| 任务 ID | 优先级 | 代码修改范围 | 工作 | 依赖 | 验收 |
|---|---|---|---|---|---|
| AUD-001 | P0 | api/services/python_bridge.go、api/handlers/handlers.go | PSD 错误传播已修复 | Creator 契约 | success/path/file/size 注入 5/5，真实回读与宿主分别验收 |
| AUD-002、CAP-001 | P1 | web/lib/workbench-context.tsx、web/lib/api-client.ts、api/models/、api/handlers/handlers.go、api/services/python_bridge.go | 2026-12-13 当前 RGBA 图层保存与真实 PSD 下载已实施 | 完整组合编辑与版本冲突仍缺 | 后端回读 A，Web 交互 B，待宿主与浏览器完整验收 |
| AUD-004 | P1 | core/segment_engine/amodal.py、composer.py、layer_manifest.py | 实际方法与置信度语义 | 固定补全输入 | Laplace/Telea/降级可追踪，可见像素保持 |
| AUD-013 | P1 | core/psd/creator.py、core/psd/validator.py | merged alpha 已修复，库回读通过，私有 API 版本与宿主待验收 | 同角色两份产物与修复前后指标 | 41层精确，merged RGBA MAE0.0034/0.0083，宿主待测 |
| AUD-005、CAP-003 | P1 | core/segment_engine/layer_quality.py、layer_manifest.py、core/workflow.py | 几何评分接入交付 | 固定缺陷与合法接缝集 | 断缝、漏底、异常重叠有定位与阻断 |
| AUD-008-A/B/C、CAP-007 | P1 | training/train.py、dataset.py、export.py、core/custom_model/runner.py | 训练与导出边界已修复 | CPU 小数据、ONNX/ORT | 更新参数、拒绝非法标签、失败非零且不发布清单。单输入业务 mask 一致性四组已通过，训练质量待测 |
| AUD-007 | P2，阶段支撑 | run_all_tests.sh、web/package.json、.github/workflows/ci.yml | 统一基础回归入口 | 现有三语言测试 | 数量及失败码可见，任一失败阻断 |

阶段验收要求当前作品 PSD、几何门禁和训练成功语义可核查。回归覆盖失败重试、旧作品、隐藏/空层、最小批次、非法类别/翻转、ORT 损坏及缺依赖、分层评分。当前 Go 隔离缓存退出 0，TS 24/24、安全 4/4、tsc 退出 0，统一入口仍待建设。

## 第二阶段 · 补全缺失功能

| 任务 ID | 优先级 | 代码修改范围 | 工作 | 依赖 | 验收 |
|---|---|---|---|---|---|
| AUD-003 | P2 | web/lib/workbench-context.tsx、api/services/websocket_hub.go、api/handlers/handlers.go | 导出 task_id 过滤 | 稳定事件契约 | 并发、迟到帧、重连不串进度 |
| AUD-006、CAP-006 | P2 | api_server.py、web/lib/api-client.ts、既有持久化模块 | Python 工作台兼容 | 存储格式与支持矩阵 | 两后端相同作品/设置/恢复用例 |
| AUD-011 | P2 | web/lib/workbench-context.tsx、web/lib/api-client.ts | 按执行范围收敛步骤 | 阶段计划及产物字段 | 仅生图、分层、完整导出及恢复准确 |
| CAP-004 | P2 | llm_bridge/providers/、api/services/chat_service.go、既有任务入口 | Qwen 结构化规划 | task_id、schema、能力声明 | 参数校验、恢复、计划产物关联 |
| CAP-005 | P2 | llm_bridge/、core/qa/、web 工作台质量展示 | 视觉审查闭环 | 视觉模型、图像契约、几何证据 | 实际图片输入、区域定位与复核记录 |

阶段验收覆盖正常入口编辑导出、中断恢复、并发与规划追踪。回归覆盖旧数据缺字段、持久化、取消恢复、非法计划、坏图及超时。当前 qwen2.5:3b 仅有聊天使用事实。

## 第三阶段 · 技术升级

| 任务 ID | 优先级 | 代码修改范围 | 工作 | 依赖 | 验收 |
|---|---|---|---|---|---|
| AUD-004、CAP-002 | P1 | core/segment_engine/amodal.py、composer.py | 非学习式补全（Laplace/Telea/最近邻）与内容评分五轴已就位；**学习式补全后端按产品决定不做**，pix2gestalt 适配已删除 | 固定补全输入 | 可见像素保持、方法与可疑点可追踪；学习式重建不作为交付项 |
| CAP-002/004/005 | P2 | core/segment_engine/layer_manifest.py、composer.py、llm_bridge/、tools/score_layering.py | 重建契约与单变量实验 | 掩码、遮挡图、授权样本 | 坐标/alpha 一致，可见保持，隐藏区逐类评价 |
| CAP-002/004/005 | P2 | core/gpu_probe.py、模型适配与既有工具脚本 | 6GB/8GB 资源验证 | 设备登记、单图适配 | 分设备峰值、速度、失败、释放与固定集成功率 |
| 原生 split_kernel | P2 | core/native_kernel.py、native/split_kernel/ | 热点对拍 | 固定输入与既有 native 接口 | 同输入逐字节一致，业务无回归 |

实验细节见 TECHNICAL_EVOLUTION_PLAN.md，候选许可、兼容与质量收益需实测。回归覆盖无权重、OOM、超时、无效输出、可见像素、PSD/绑定/Core 参数帧及前两阶段范围。6GB 尚未验证，8GB 为部分候选官方特定配置参考。

## 第四阶段 · 产品化

| 任务 ID | 优先级 | 代码修改范围 | 工作 | 依赖 | 验收 |
|---|---|---|---|---|---|
| AUD-009、CAP-008 | P2 | start.py、install.py、依赖版本清单 | 有效工具链准入 | go.mod、Python 清单、Next engines | 边界一致，低版本准确失败 |
| AUD-010、CAP-009 | P2 | desktop/src/lib.rs、api/handlers/handlers.go | 应用健康身份 | 服务标识与协议 | 无关 TCP、旧协议、未初始化准确区分 |
| AUD-012 | P2 | web/lib/live2d-player.ts、web/components/ModelCanvas.tsx | 零纹理失败与部分降级 | 资源计数及加载契约 | 全404失败、缺层提示准确 |
| 安装与下载验收 | P1 | scripts/windows/verify_desktop_install.ps1、desktop/installer-hooks.nsh、下载调用链 | 固定包实测 | 包哈希、前三阶段交付记录 | 安装启动升级卸载及真实文件下载留证 |
| 历史 u 及真实宿主 | P1 | 既有 tools 验证入口、docs/audit/ | 补齐 old_u 与当前包宿主验证 | 对应输入、日志、同哈希包 | new_u/new_b 可追踪，后续真实终态及宿主动态画面 |
| CI、许可与发布 | P1 | .github/workflows/、scripts/check-license-bundle.sh、NOTICE | 回归与分发治理 | 测试入口、固定模型版本 | job 可追踪，许可载体完整，敏感文件外发前询问 |

阶段验收包含 GUI、摄像头、桌宠、下载和 Photoshop/Cubism/VTube Studio 对应包。回归覆盖端口、超时、离线、下载失败、安装恢复、坏资源及全套基础业务。历史截图仅证明对应版本。

## 持续记录

修改前调查上述候选文件的当前入口，范围按实际调用链收敛。EXECUTION_LOG.md 记录差异归属、命令、环境、退出码、数量和产物，问题按 PROJECT_ISSUES.md 验收逐条核对。环境与产品故障分别归因，新结果持续回填，整体未完成项保留。
