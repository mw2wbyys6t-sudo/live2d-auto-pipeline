@echo off
REM ======================================================================
REM Pygmalion Studio - Windows 纯原生桌面安装包一键构建
REM
REM 架构约束：零 Node.js / 零 Web 前端 / 零 Tauri WebView。
REM 产物：
REM   api\live2d-api.exe                                  无头本地 Go 计算引擎
REM   native\face_tracker\target\release\face_tracker.exe 原生面捕引擎
REM   native\studio\target\release\pygmalion-studio.exe   纯原生 Rust 桌面工作台
REM   dist\installer\Pygmalion-Studio-*-x64.exe           Inno Setup 6 安装包
REM ======================================================================
setlocal enabledelayedexpansion
cd /d "%~dp0.."

echo [1/5] 校验纯原生合规红线...
python scripts\check_native_redlines.py
if errorlevel 1 exit /b 1

echo [2/5] 编译无头本地 Go 计算引擎 (api\live2d-api.exe)...
pushd api
go build -trimpath -tags nomsgpack -ldflags "-s -w -H windowsgui" -o live2d-api.exe .
if errorlevel 1 (popd & echo Go 编译失败 & exit /b 1)
popd

echo [3/5] 编译原生 Rust 面捕与纯原生桌面工作台...
pushd native\face_tracker
cargo build --release
if errorlevel 1 (popd & echo face_tracker 编译失败 & exit /b 1)
popd

cargo build --release --locked --manifest-path native\studio\Cargo.toml
if errorlevel 1 (echo pygmalion-studio 编译失败 & exit /b 1)

echo [4/5] 装配纯原生运行时包 (desktop\bundle)...
python scripts\build_desktop_bundle.py --dest desktop\bundle --go-exe api\live2d-api.exe --face-tracker-exe native\face_tracker\target\release\face_tracker.exe
if errorlevel 1 exit /b 1

echo [5/5] 编译 Inno Setup 6 安装包 (desktop\studio-preview.iss)...
set "ISCC=C:\Program Files (x86)\Inno Setup 6\ISCC.exe"
if exist "%ISCC%" (
  "%ISCC%" desktop\studio-preview.iss
  if errorlevel 1 exit /b 1
  echo ✅ 完成：安装包已输出至 dist\installer\
) else (
  echo ⚠ 未找到 Inno Setup 6 (%ISCC%)，已跳过打包；可执行文件位于 native\studio\target\release\pygmalion-studio.exe
)
endlocal
