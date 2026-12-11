; ---------------------------------------------------------------------------
; Pygmalion Studio - Tauri NSIS 安装/卸载钩子
;
; 背景（实测）：NSIS 升级只覆盖同名文件、不清理旧内容。v0.10.11 运行时写在
; 安装目录里的 app\logs\live2d.log（含开发机路径与用户提示词）一路残留进
; v0.10.12-beta.3 的安装目录；源码里已删除的模块、运行时生成的 __pycache__
; 同理永远留在用户机器上。
;
; app\ 是纯生成物（见 scripts/build_desktop_bundle.py 的 copy_app_tree：
; 先删后拷），用户数据一律在 %APPDATA%（见 core/app_paths.py），因此安装前
; 整体清空 app\ 与装配脚本语义一致，不会动到任何用户数据。
; ---------------------------------------------------------------------------

!macro NSIS_HOOK_PREINSTALL
  RMDir /r "$INSTDIR\app"
!macroend

!macro NSIS_HOOK_PREUNINSTALL
  ; 卸载器只删自己装过的文件；旧版本残留的日志/字节码不在清单里，
  ; 不补这一刀卸载后安装目录会留下垃圾。
  RMDir /r "$INSTDIR\app"
!macroend
