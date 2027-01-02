# 038 研发分支归档核验

基线为 `feat/spatial-floating-atelier` 的 `a06ca3f`。在独立工作树创建 `codex/studio-0.12.3-research`，保留原分支工作区的未提交改动和旧实验暂存记录。[资料索引](../research/studio-0.12.3/README.md) 区分当前代码、历史补丁和样本证据。

- A 源码核对。原工作区有 64 个已跟踪文件变更及 102 个未跟踪文件。跳过 pytest 节点缓存，23 份审计记录放在资料提交内。其余 142 个源码、测试、配置和声明文件在提交前逐个与工作区副本核对 SHA-256，均一致，源码提交为 `a26d8f2`。
- A 历史代码复查。临时 Git 索引从 `784bc55` 开始，依次用 `git apply --cached` 应用两个补丁，命令均返回 0。第一阶段与 `a802758` 在审计目录以外相同。第二阶段相对基线共变更 123 个文件，与旧实验的已跟踪源码及 6 个新增源码文件逐项匹配。审计资料在本分支内单列，便于直接阅读。
- A 材料检查。保留 20 份阶段笔记、74 个实验文件、18 张工作台或项目内 Nona 样本图和 2 份筛选字段后的测量记录。图像已解码复查。历史脚本只做静态检查，未统一重跑。去除实验 Python 文件末尾的空白后，逐件核对语法树未变。
- A 限定回归。Windows x64、Python 3.14，设置本地可写的临时目录、`NUMBA_DISABLE_JIT=1`、`HF_HUB_OFFLINE=1` 和 `TRANSFORMERS_OFFLINE=1`。在归档工作树执行下列命令，耗时 11.69 秒，120 项通过，1 项未选，退出码 0。Moss 使用模拟响应。
- B 环境限制。首次运行遇到 Numba 缓存和临时目录权限问题，调整缓存与临时目录后复跑。Windows 用户数据保护用例在受限环境内未通过，本次未在沙箱外复验。桌面程序、模型、外部服务与安装升级的历史结果见 [037 记录](037_STUDIO.md)，本次归档未重新验收这些功能。

```sh
python -B -m pytest -q -p no:cacheprovider --tb=short \
  -k "not protect_result_for_this_windows_user" \
  live2d_builder/test_studio_bindings.py live2d_builder/mesh/test_dynamic_quality.py \
  live2d_builder/mesh/test_dance_seams.py core/segment_engine/test_motion_contacts.py \
  core/segment_engine/test_scene_foreground.py core/segment_engine/test_sleeve_ownership.py \
  core/segment_engine/test_arm_ownership.py tests/unit/test_lip_stroke.py \
  tests/unit/test_mouth_map.py tests/unit/test_pet_session.py \
  tests/unit/test_voice_timeline.py tests/unit/test_studio_moss.py
```
