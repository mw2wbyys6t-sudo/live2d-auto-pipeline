#!/usr/bin/env bash
# ======================================================================
# Pygmalion Studio - 纯原生桌面版一键构建（Linux/macOS）
#
# 架构约束：零 Node.js / 零 Web 前端 / 零 WebView。
# 产物：
#   api/live2d-api[.exe]                                无头本地 Go 计算引擎
#   native/studio/target/release/pygmalion-studio[.exe] 纯原生 Rust 桌面工作台
#   native/face_tracker/target/release/face_tracker*    原生面捕引擎
#
# 用法：
#   ./scripts/build_desktop.sh                # 默认构建本机原生版
#   ./scripts/build_desktop.sh --target windows  # 交叉编译 Windows 无头 Go 引擎
# ======================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$ROOT"

TARGET="native"
while [[ $# -gt 0 ]]; do
  case "$1" in
    --target) TARGET="$2"; shift 2 ;;
    -h|--help)
      grep '^#' "$0" | sed 's/^# \{0,1\}//'
      exit 0 ;;
    *) echo "未知参数: $1"; exit 2 ;;
  esac
done

echo "[1/3] 校验纯原生合规红线（零本地 Web / 零 Tauri WebView）..."
python3 scripts/check_native_redlines.py

echo "[2/3] 编译无头本地 Go 计算引擎 (api/live2d-api)..."
pushd api >/dev/null
if [[ "$TARGET" == "windows" ]]; then
  GOOS=windows GOARCH=amd64 go build -trimpath -tags nomsgpack -ldflags "-s -w -H windowsgui" -o live2d-api.exe .
  ls -lh live2d-api.exe
else
  go build -trimpath -tags nomsgpack -ldflags "-s -w" -o live2d-api .
  ls -lh live2d-api
fi
popd >/dev/null

echo "[3/3] 编译纯原生 Rust 桌面工作台 (native/studio)..."
if [[ "$TARGET" == "windows" ]]; then
  echo "  提示：Windows 原生桌面工作台与 Inno Setup 安装包请在 Windows 宿主机运行 scripts\\build_desktop.bat"
else
  cargo build --locked --release --manifest-path native/studio/Cargo.toml
  ls -lh native/studio/target/release/pygmalion-studio
fi

echo ""
echo "✅ 纯原生桌面构建完成（零 Web 前端 / 零浏览器壳）。"
