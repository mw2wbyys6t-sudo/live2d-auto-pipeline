# AUD-016 模型指纹扫描与生产队列响应

## 问题与增量修改

安装包模型目录经环境变量继承后，生产队列会在状态锁内递归计算模型指纹。数 GB 权重的首次读取阻塞任务查询、暂停及取消。使用模拟阶段的测试也继承了真实模型目录，造成八秒测试期限内无法完成，失败后还可能遗留工作线程。

- 保留 Python 配置和环境模型目录的搜索语义。没有 ScriptsDir 时，LIVE2D_MODELS_DIR 和 LIVE2D_CUSTOM_MODELS 仍然参与指纹计算。
- 模型与检查点校验使用任务私有快照，在状态锁外运行。提交前再次核对任务版本和状态，丢弃已暂停、取消或被修改的旧快照。
- 模型摘要缓存使用独立互斥锁。递归扫描和分块哈希检查取消上下文。暂停与关闭可以停止正在运行的校验。
- 补充 PT、PTH、TASK、TFLite、BIN、CKPT 和 merges.txt 文件的指纹。既有 ONNX、JSON 和 safetensors 保持覆盖。
- 修正运行中调整优先级使任务长期停留在 running 的问题。调度选项继续不参与内容指纹。
- 使用模拟阶段的回归测试显式隔离环境模型目录和用户默认目录。八秒期限保持原值，真实目录的性能验收独立执行。

## 验证范围

A 已实现且有本机验证。Windows、Go 1.27.1，使用项目既有的 Go 模块缓存和原始 api/go.mod、api/go.sum。无临时替换模块，无 Windows 常量补丁，无网络下载。

在 api 目录运行以下命令，退出码均为 0。

    go test -count=1 -v -run '^TestProduction' ./services
    go test -count=1 -v ./...
    go test -count=15 -run '^TestProduction(ControlDuringModelScan|RejectsModelChange|PauseCancels)' ./services
    go vet ./services

专项测试通过 18 项，用时 1.639 秒。全量测试通过 361 个顶层用例，handlers 用时 8.712 秒，services 用时 19.793 秒。20 个顶层用例跳过，原因包括本机未配置外部宿主、真实 Python 或私有 PSD 输入、Windows 不支持 POSIX 模拟脚本，以及符号链接创建需要系统权限。通过数量不包含跳过项。三个并发操作用例各重复 15 次通过，用时 2.624 秒。

测试覆盖分层前模型校验期间查询和暂停、恢复后继续、运行中替换 PT 模型导致拒绝提交、运行中调优先级、环境模型目录没有脚本根时的指纹变化，以及新增模型格式。旧检查点失效、源代码修改、已完成产物保留和重启恢复回归继续通过。

## 真实模型目录测量

本机验收输入使用现有 final-bundle/models，共 41 个文件、4,584,863,628 字节。运行器只写入可回读的小型阶段产物，用于独立测量队列与模型指纹开销，不执行 AI 推理。

首次任务完成五个检查点用时 14.7018 秒。期间查询 1,377 次，单次 Get 最大用时 1.0056 毫秒。第二个任务命中摘要缓存，完成五个检查点用时 72.3427 毫秒，七次查询的最大用时 0.9705 毫秒。两个任务均达到 review_required。该状态仍要求人工质量验收。

本机日志位于验收目录的 go-production-fix.log、go-all-production-fix.log、go-production-repeated.log、go-production-vet.log 与 go-real-scan.log。独立测量脚本为 go-real-scan_test.go。它们属于本机证据，不随安装包分发。

## 尚未覆盖的范围

本轮验证只覆盖队列和本地 Go 回归。模型目录测量不代表真实 AI 阶段的效果或耗时。CGO 未启用，未运行 Go race detector。Cubism、VTube Studio、长舞蹈或安装后视觉质量仍需各自验收。
