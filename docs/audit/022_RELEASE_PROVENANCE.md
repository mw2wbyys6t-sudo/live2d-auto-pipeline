# 原生源码来源与增量运行时装配

本轮在现有装配脚本上增量修改，范围限于 `scripts/build_desktop_bundle.py` 和新增的来源记录测试。保留其他代理已有的模型、队列、分层、补画和原生端修改，没有重构项目。

## 来源记录

`BUILD-INFO.json` 新增 `native_source`，逐文件记录 `native/studio/src/**/*.rs`、`native/studio/Cargo.toml`、`native/studio/Cargo.lock` 与 `desktop/studio-preview.iss` 的实际字节 SHA256。相对路径排序后，将路径与摘要映射序列化为紧凑 JSON，再计算汇总摘要。记录同时包含文件数量和从本次读取的 Cargo.toml 字节解析出的预期版本。

选定源码缺失、版本无法解析或所选路径包含链接时，来源记录生成失败。工作区的模型、缓存、target、验收素材及其他无关文件不进入该映射。已有 Git 字段保留，Git 不可用时仍可得到独立的原生源码记录。

`native_shell` 单独记录实际随包 `pygmalion-studio.exe` 的摘要和体积。脚本没有编译该程序，因此始终保留 `build_source_verified` 为 false。当前源码版本与某个程序文件同时存在，不能证明后者来自前者。

## 回归证据

在 Windows 上运行原有装配清理、发布清单和新增来源记录测试，共 60 项通过，退出码为 0。日志位于本机 `../acceptance/packaging-provenance-tests-final.log`。

新增测试覆盖实际字节摘要、排序与根目录独立性、源码内容变更、文件路径变更、换行符差异、无关私有素材排除、链接拒绝、无版本输入拒绝、Git 兼容字段以及独立程序摘要。最初一轮有 58 项通过和 1 项失败，原因是测试预期忽略了 Windows 写文件时的换行转换。测试改为核对实际落盘字节，并新增换行符差异测试。首次失败日志继续保留于 `packaging-provenance-tests.log`。

## 增量装配

使用已有 `../acceptance/final-bundle`，复用 Python 和已固定摘要的模型，不下载或安装新依赖。装配前核对实际输出目录及直接子目录没有链接，核对无头引擎摘要，再替换装配目录中的引擎。命令如下。

```powershell
python scripts/build_desktop_bundle.py --skip-python --skip-wheels --skip-native --skip-download --dest ../acceptance/final-bundle --cache-dir ../acceptance/bundle-cache-provenance --go-exe ../acceptance/live2d-api-queue-fix.exe
```

实际执行退出码为 0，日志为 `../acceptance/packaging-provenance-stage.log`。随包 CPython 3.12.10 的 20 项必需模块全部可导入，检测到 `DmlExecutionProvider` 与 `CPUExecutionProvider`。可选模块 sherpa_onnx 缺失，原样保留警告，没有将其描述为已安装。

发布清单实际核验 29,970 个资源、41 个模型目录内的获准文件，清单资源总字节数为 5,845,021,861。该总字节数不含清单自身。模型原始字节和运行时依赖继续复用，刷新了应用源码与 LICENSE、NOTICE。必要的 `torch/_inductor/test_operators.py` 仍存在，实际读取体积为 890 字节。

独立标准库读回工具为 `../acceptance/verify_packaging_provenance.py`，实际输出为 `packaging-provenance-readback.json` 和同名 `.log`。它重新计算源码记录的汇总摘要，并重新读取 210 个应用及关键根文件的摘要，与新发布清单一致。实际 Go 引擎摘要为 `3a13eb35786aac28757861e4e126b51c300d6d131e2d3a4dfd33763c2fcb3915`。随包 NOTICE 与当前源码 NOTICE 的摘要一致。

本次记录含 52 个原生源码文件，预期版本为 0.10.13，汇总摘要为 `0d0d44ebb6ee5a492d617240f8dc0a979d00cc0dd33b740d8d412f6b6f4a71fa`。随包原生程序尚未替换，其实际摘要为 `5361dd28a8439717244b69ab7dbf6101634578b71633ecf64c90eaf2a781b262`，体积为 15,872,512 字节，仍标记为构建来源未验证。

独立读回时，其他代理已继续修改 `live_preview.rs`、`main.rs`、`project.rs`、`ui_workspace.rs`，以及 Python `composer.py` 和 `studio_segment_52.py`。这些差异被列入读回报告。因此该目录是通过所述校验的一次中间装配快照，最终源码、最终程序和安装包仍须重新装配与验收。装配前后 BUILD-INFO 与清单副本保留在本机 `packaging-provenance-stage-*-before.json` 和 `*-after.json`。

## 验证边界

来源记录和回归测试可作为所述范围的 A 级证据。运行时导入只验证模块可用性，角色制作、生成质量、舞蹈自然程度及界面交互需要各自的实际验收。本轮没有构建安装包，没有替换最终原生程序，没有操作 GUI，也没有进行提交或对外上传。其他代理仍在修改源码，最终构建后须再次刷新应用源码、来源记录与发布清单。
