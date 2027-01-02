# Windows 安装器默认路径回退验证

## 改动

desktop/studio-preview.iss 使用 DefaultDirName={code:GetDefaultInstallDir}，不再直接展开 {localappdata}。安装器代码按以下顺序计算路径：

1. LOCALAPPDATA\Programs\Pygmalion Studio
2. USERPROFILE\AppData\Local\Programs\Pygmalion Studio
3. 受保护的 {tmp}\Pygmalion Studio
4. 最后使用相对目录 Pygmalion Studio，避免 ShellFolder 解析异常让安装器提前退出。

代码没有修改注册表，也没有写入安装目录。

## 无破坏测试

在当前 Windows 工作区运行了等价的纯函数回退测试。测试只使用内存字符串，没有创建目录、修改环境变量或写注册表。

~~~text
normal => C:\Users\test\AppData\Local\Programs\Pygmalion Studio
missing-local => C:\Users\Administrator\AppData\Local\Programs\Pygmalion Studio
missing-local-and-profile => C:\Temp\Pygmalion Studio
empty-all => Pygmalion Studio
~~~

每个场景都返回非空路径。当前机器没有 iscc.exe，所以未声称完成 Inno Setup 编译验收。安装脚本的语法和实际打包仍需在安装 Inno Setup 6 的环境运行：

~~~text
iscc.exe desktop\studio-preview.iss
~~~

当前主机的只读检查显示 User Shell Folders\Local AppData 为 C:\Users\Administrator\AppData\Local，传统 Shell Folders 键没有该值。安装器因此依赖环境变量和用户目录回退，不要求写入或修复这两个注册表键。
