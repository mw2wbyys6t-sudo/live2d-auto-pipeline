# AUD-019 PSD 图像资源与 Cubism 导入排查

## 证据与当前状态

- A 已在 PSD 写入器中加入一个 28 字节的标准 ResolutionInfo 资源块，资源 ID 为 1005。现有图层记录、Unicode 名称、分组、像素通道与合成预览编码保持原实现。
- A 新的 0.10.13 release 二进制构建成功，构建耗时 1 分 20 秒，输出副本采用独立文件名，未关闭任何 GUI 进程。
- A 正式写入器生成的 Nova PSD 与只插入资源块的诊断文件逐字节相同。相较失败样本仅增加 28 字节，全部原图层与合成图尾段逐字节一致。
- A 新增 2 项 PSD 回归，现有 PSD 专项共 5 项通过。包含资源段边界、负坐标画布外 RGBA、透明 RGB、Unicode 补充字符、嵌套分组、可见性、透明度与两次往返。
- A 最后一次完整 Rust 回归为 110/110 通过，退出码 0，运行 2.60 秒。此前一轮出现既有 API 测试的 Windows 10053 偶发失败，日志保留。
- B 新文件的 Cubism 5.3.02 FREE 实际导入结果等待主代理复测。本轮没有操作 GUI，解析器通过未被标记为宿主导入通过。

## 失败定位

主代理实际导入旧文件后，Cubism 保持空白。日志记录 Read Header 为 26 字节、Read ColorModeData 为 4 字节，随后在 0x00000026 报签名错误。

旧文件的 RGB Color Mode Data 长度位于偏移 26，值为零。Image Resources 长度位于偏移 30，值也为零。下一段 Layer and Mask Information 从偏移 34 开始。错误偏移 0x26 即十进制 38，与在偏移 34 读取四字节签名后的游标位置吻合。这是基于文件结构与日志的诊断，未读取或反编译 Cubism 可执行代码。

Adobe PSD 规范允许图像资源段长度为零，并定义以 8BIM 开头的图像资源块，1005 对应 ResolutionInfo。本轮选择加入通用分辨率元数据以改善宿主互操作，旧文件的空段本身符合该规范。[Adobe Photoshop File Formats Specification](https://www.adobe.com/devnet-apps/photoshop/fileformatashtml/)

## 最小改动

写入器为新导出文件提供 72 DPI 分辨率，使用 16.16 定点数，横纵分辨率单位为像素每英寸，显示尺寸单位为英寸。72 DPI 是本轮选用的默认元数据，不改变像素尺寸或图层坐标。现有工程没有保存原始 PSD 的 DPI 或 ICC 配置，本轮没有引入这两项工程字段。

资源块由 4 字节签名、2 字节 ID、2 字节空 Pascal 名称、4 字节数据长度及 16 字节分辨率数据组成。资源段长度由 0 改为 28，原偏移 34 开始的所有字节顺移至偏移 62。

正式 Nova 文件从 1,500,368 字节变为 1,500,396 字节。SHA-256 为 `9b6e8b763b6aa5c7b04a82081900cd871e946ab912ad83a3c23f614d20cfedb3`。psd-tools 独立回读确认 42 个像素图层的名称、边界、透明度、可见性与 RGBA 字节一致，保留 43 条组记录。

还从用户提供的五个 ZIP 分卷中流式读取了原始作者 PSD 的头部与图像资源段，未提取整份作者文件。该 PSD 具有 3184 字节资源段，包含 16 字节 ResolutionInfo 与 3144 字节 ICC 资源。其分辨率为 350 DPI。此比较只说明来源文件的资源结构，其 Cubism 导入结果未在本轮独立验证。

## 可交付文件

正式写入器生成、供宿主复测的文件为

    D:/codex1/2026-12-25/new-chat-4/acceptance/psd-host/Nova-writer-resolution.psd

独立命名的 release 二进制为

    D:/codex1/2026-12-25/new-chat-4/acceptance/psd-host/pygmalion-studio-psd-resource.exe

二进制 SHA-256 为 `d4cfa8ad24a3556cd69d7dc3dd5e20bfeb84f61946b68c002c8fe803d5e2beeb`。相同目录中的 `writer-verification.json`、`resolution-only-probe.json` 与 `user-psd-resource-comparison.json` 保留比对结果。复现脚本亦在该私有目录内，未上传任何角色素材。

## 命令与日志

    cargo build --release --offline --locked --manifest-path native/studio/Cargo.toml -j 2
    cargo test --offline --locked --manifest-path native/studio/Cargo.toml -j 2 -- --test-threads=1
    pygmalion-studio-psd-resource.exe --psd LAYERS_JSON OUTPUT_FOLDER

完整回归最终日志为 `../acceptance/psd-host/full-regression-retry.log`。其上一轮日志 `full-regression-final.log` 中，PSD 五项全部通过，既有 `api::tests::middleware_injects_cookie_and_origin_for_matching_origin_only` 返回本机连接中止 10053，导致该轮整体为 109 通过、1 失败。本轮未修改 API 代码。发布构建和正式导出日志分别为 `psd-resource-release.log` 与 `writer-export.log`。
