@echo off
setlocal
cd /d "%~dp0"
set "LIVE2D_PROJECT_ROOT=%CD%"
set "LIVE2D_DATA_DIR=%CD%\local-data"
set "LIVE2D_DOCS_DIR=%CD%\local-projects"
set "NUMBA_CACHE_DIR=%CD%\local-data\numba"
if not exist "live2d-api.exe" (
 echo Build live2d-api.exe first. See docs/audit/STUDIO.md
 pause
 exit /b 1
)
echo Open http://127.0.0.1:18736/studio after startup. Close this console to stop.
"live2d-api.exe" -host 127.0.0.1 -port 18736
pause
