# AUD-018 本地模型包的独立恢复与动作回放

## 本轮范围

- A 已为本地模型包新增 3 项回归测试。覆盖源文件不可用后的图层、分组、透明度、稳定 ID、网格关键形状、动作恢复，以及导出失败时保护既有文件。
- A 在真实 Nova 角色上完成两份模型包的命令行交付验证。每份包含 42 层、42 个可恢复网格、27 条动作轨道。第二份保留了后发网格编辑和三档头部 X 关键形状。
- A 独立 PSD 回读与 PNG 回读通过。两份包各自全部 42 层均与原始分层逐像素一致，PSD 的图层顺序、可见性与透明度也一致。
- A 将测试输入工程副本移至另一目录后，两份包均独立回放 42 帧。全部帧参数有限、存在真实画面变化、没有网格翻转与输出边缘裁切。
- A 在相同输入参数和相机下关闭关键形状做对照，42/42 帧画面不同，每帧变化 1102–1912 个 RGBA 像素。该对照也已进入自动化测试。
- B 本轮验证采用命令行与软件渲染。GUI 编辑流程、安装后宿主签收及官方 Cubism 运行时验收仍需分别完成。两份包均明确保留 `official_cubism_runtime_ready=false`。

## 自动化测试

新增文件为 `native/studio/src/model_pack_tests.rs`，仅在测试构建中通过 `model_pack.rs` 引入。

    cargo test --offline --locked --manifest-path native/studio/Cargo.toml -j 2 model_pack::tests -- --test-threads=1 --nocapture
    cargo test --offline --locked --manifest-path native/studio/Cargo.toml -j 2 -- --test-threads=1

新增 3/3 测试通过。完整回归为 108/108 通过，退出码 0，运行 2.43 秒。日志分别位于 `../acceptance/model-pack-tests-final.log` 与 `../acceptance/model-pack-full-tests.log`。新增的像素对照补入首项测试后，3/3 再次通过，耗时 1.10 秒。

首次回归中，测试直接将 Windows 常规路径与 canonicalize 返回的扩展路径比较，产生测试断言失败。修正为双方均使用规范路径后通过，未修改产品路径解析逻辑。

## 真实角色验证

输入角色来自已有本地 `../acceptance/segmentation-pro-gpu/Nova/layers.json`。动作来自 AUD-014 的真人短片提取结果 `../acceptance/dance/dance-live.motion3.json`，42 帧、10 FPS、4.2 秒、27 条参数轨道。

先在私有验收目录准备工程副本，再通过以下入口导出、读取模型包内工程并渲染。

    native/studio/target/debug/pygmalion-studio.exe --pack-project INPUT_PROJECT OUTPUT_PARENT
    native/studio/target/debug/pygmalion-studio.exe --render-project NATIVE_MODEL_JSON OUTPUT_FRAMES

实际交付目录位于 `../acceptance/native-pack-v1/packs/pygmalion_model_pack-0be4ab36-a682-486c-8c53-87c2b3e9223a` 与 `../acceptance/native-pack-v1/packs-edited/pygmalion_model_pack-ff62b49e-ab05-4cae-be19-6459697339f9`。

第二份包将 hair_back 的 180 个顶点统一向右编辑 2 像素，并对 ParamAngleX 的 -30、0、30 三档分别提供水平 -3、0、3 像素偏移。纹理 UV、原始 PNG 和其他图层均保持不变。

曾尝试把旧清单再次加载得到的新 ID 与第一份包的网格文档混用，程序明确返回“网格与当前图层 ID 不匹配”，退出码 1。随后使用第一份正式工程中已持久化的 ID 构造编辑工程并成功导出，退出码 0。这项失败作为一致性保护的负向结果保留。

导出完成后，仅把本轮创建的 `input` 副本移动为 `input_not_used`，未移动或删除用户原始素材。两份包和关闭关键形状的控制工程分别产生 `render-base`、`render-edited`、`render-geometry-only` 三组各 42 帧图片，每组 474×768 像素。三组均为同一 Nova 角色的对照实验，不能计为三个新角色。

| 对照 | 不同帧数量 | 每帧不同 RGBA 像素范围 | 参数和相机 |
| --- | --- | --- | --- |
| 原始包与编辑包 | 42/42 | 851–1730 | 完全一致 |
| 保留关键形状与关闭关键形状 | 42/42 | 1102–1912 | 完全一致 |

第二项仅更改控制工程的 keyforms 字段，其余网格、纹理、参数和相机相同，证明已保存的关键形状参与了纹理画面变形。各组仍沿用原分层中的接缝与错归属缺陷，本轮没有将动作自然度判为最终达标。

## 独立回读与复现文件

`../acceptance/native-pack-v1/verify_packages.py` 使用 Pillow 与 psd-tools 独立比较包内 PNG、PSD、层名、顺序、可见性和透明度，结果位于 `independent-pack-verification.json`。全部 84 层 PNG 和 84 层 PSD 回读均像素一致。

`../acceptance/dance/verify_motion_render.py` 逐帧核对 RGBA 尺寸、透明边界、非透明像素数、相邻帧变化和帧时间。`../acceptance/native-pack-v1/keyform-comparison.json` 记录控制实验每帧差异数与所用二进制 SHA-256。素材、模型包与本地报告未上传。

本轮运行二进制 SHA-256 为 `27f2375cb8d8c4ab5f671ed00cadd10d852122fd3e0ddf71f30ae136ddd8b493`。尝试重新生成同一路径的开发二进制时遇到 Windows 文件占用，Cargo 返回拒绝访问 5。本轮没有关闭已有 GUI 进程，后续真实命令行验证使用该正在使用的已有二进制，测试构建使用独立测试可执行文件。此处没有将这次失败标记为生产构建成功。
