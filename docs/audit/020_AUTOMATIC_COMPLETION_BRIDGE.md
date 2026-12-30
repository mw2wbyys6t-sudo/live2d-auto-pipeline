# AUD-020 分层入口的自动补画策略与证据

## 增量改动

本轮修改限定为 `scripts/studio_segment_52.py` 与新增专项测试。保留既有分层、清单和运行时包输出，未修改模型权重、合成器、Rust 或 UI。

函数在原参数末尾增加 `completion="auto"`，支持 auto、lama、classical、sd15，原有位置参数调用继续有效。CLI 新增同名 `--completion` 选项，默认 auto。策略通过 `completion_strategy` 原样传入现有合成器，未知函数参数会在文件访问前拒绝。

显式模型异常向上传播。CLI 失败时返回 1 并输出 JSON 错误，未知 CLI 选项由 argparse 返回 2。测试确认显式 LaMa 和 SD15 失败时，不产生新的成功清单。

## 输出字段

`layers.json` 与 `summary.json` 均增加以下统计。

- `completion_strategy_requested` 记录请求的策略。
- `completion_method_counts` 汇总各层实际返回的方法名称，未尝试的方法不计入。
- `generated_part_count` 计入已完成且方法为 sd15_inpaint 的层，或明确标为 is_generative 的完成层。LaMa、经典填充和程序化几何图层不计入该生成式数量。
- `review_required` 表示存在补画、合成、拒绝、拆分受限或风险证据。这是信息标记，不阻止输出，也不代表已完成视觉验收。

每层保留全部 `completion_*` 字段、已补画像素数、合成和降级信息。完整证据字典存在时原样保留。为兼容当前合成器，平铺的内容评分、边界评分、洞面积、支撑评分、纹理评分及语义标记也会汇入 `completion_evidence`。缺失信息保持 null，不填入推测的质量分数。

## 验证范围

A 函数和 CLI 的参数转发、默认兼容、未知参数拒绝、元数据持久化、显式模型失败传播通过专项测试。实际 CPU 经典合成器也已运行，完成隐藏像素补画并验证方法、证据与 JSON 往返。

以下合并回归以退出码 0 完成，68/68 通过，运行 14.83 秒。其中桥接专项为 21 项，既有补画像素回归为 47 项。

    python -X utf8 -m pytest scripts/test_studio_segment_52_completion.py core/segment_engine/test_amodal_pixels.py -q -p no:cacheprovider --basetemp=../acceptance/pytest-completion-bridge-2

测试为日志、Numba 缓存和临时目录显式指定工作区内路径。首次运行遇到这些默认目录的 Windows 权限限制，改用既有环境覆盖参数后完成验证，未修改运行时依赖代码。

A 实际脚本 `--help` 以退出码 0 显示四个策略选项，实际非法选项调用以退出码 2 拒绝。两个 Python 文件均通过 py_compile，差异空白检查通过。

B SD15 和 LaMa 的真实图像生成、GPU 资源、生成质量与安装后流程由主代理另行验收。参数和异常用例中的学习式模型输出采用受控测试数据，不能视为真实生成质量验证。本轮没有下载模型或修改权重。

日志位于验收目录中的 `automatic-completion-bridge-final-tests.log`、`automatic-completion-cli-help.log` 与 `automatic-completion-cli-invalid.log`。完整交接记录为 `automatic_completion_bridge_result.md`。
