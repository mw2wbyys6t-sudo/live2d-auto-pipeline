@echo off
REM Build C++ face tracker with MSVC BuildTools.
REM Usage: build.bat   (output: build\face_tracker.exe)
setlocal

set "VCVARS=C:\Program Files (x86)\Microsoft Visual Studio\18\BuildTools\VC\Auxiliary\Build\vcvars64.bat"
if exist "%VCVARS%" goto :vcvars_ok
echo [error] vcvars64.bat not found: "%VCVARS%"
exit /b 1
:vcvars_ok
call "%VCVARS%" >nul
cd /d "%~dp0"
if not exist build mkdir build
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0download_deps.ps1" -Offline
if errorlevel 1 goto :deps_fail

cl /nologo /std:c++17 /O2 /EHsc /utf-8 /W3 /MT /D_CRT_SECURE_NO_WARNINGS ^
   /I third_party /I src ^
   src\main.cpp src\camera.cpp src\ort.cpp src\models.cpp src\mapping.cpp ^
   /Fe:build\face_tracker.exe /Fo:build\ ^
   /link /SUBSYSTEM:CONSOLE mfplat.lib mfuuid.lib mfreadwrite.lib mf.lib ole32.lib user32.lib shell32.lib
if errorlevel 1 goto :build_fail

goto :done
:deps_fail
echo [error] Missing or incompatible dependency. Run download_deps.ps1 first.
exit /b 1
:build_fail
echo [error] build failed
exit /b 1
:done
echo [ok] build\face_tracker.exe
endlocal