#!/usr/bin/env bash
set -euo pipefail

# Pygmalion Studio - unified native workbench release build
# 默认桌面壳为 native/studio 的 pygmalion-studio；旧 Tauri/Web 壳保留兼容。
# Windows 安装包请使用 scripts/build_tauri_release.bat（Inno Setup 6）。
cd "$(dirname "$0")/.."

echo "=========================================="
echo " Live2D Master Agent - Release Build"
echo "=========================================="
echo

# ---- Prerequisites ----
echo "[0/6] Checking prerequisites..."
command -v cargo >/dev/null || { echo "[X] cargo not found"; exit 1; }
command -v node  >/dev/null || { echo "[X] node not found";  exit 1; }
command -v go    >/dev/null || { echo "[X] go not found";    exit 1; }

if [ ! -d "web/node_modules" ]; then
    echo "[!] Installing frontend deps..."
    (cd web && npm install)
fi
echo "[OK] Prerequisites satisfied"
echo

# ---- Step 1: Frontend ----
echo "[1/6] Building frontend static export..."
(cd web && NEXT_STATIC_EXPORT=1 npm run build)
echo "[OK] web/out/"
echo

# ---- Step 2: Version assets ----
echo "[2/6] Versioning asset URLs..."
node scripts/version-assets.mjs web/out
echo "[OK]"
echo

# ---- Step 3: Copy to embed dir ----
echo "[3/6] Copying to api/webui/dist ..."
rm -rf api/webui/dist
mkdir -p api/webui/dist
cp -r web/out/* api/webui/dist/
echo "[OK]"
echo

# ---- Step 4: Go binary ----
echo "[4/6] Building Go binary (with embedded frontend)..."
(cd api && go build -trimpath -tags nomsgpack -ldflags "-s -w" -o live2d-api .)
echo "[OK] api/live2d-api"
echo

# ---- Step 5: Assemble bundled desktop runtime ----
echo "[5/6] Building native face_tracker + assembling bundled runtime..."
(cd native/face_tracker && cargo build --release)
# 装配安装包内置运行时（嵌入式 Python + 全量依赖 + 源码树 + exe/dll/YuNet）
python3 scripts/build_desktop_bundle.py \
    --go-exe api/live2d-api \
    --face-tracker-exe native/face_tracker/target/release/face_tracker
echo "[OK] desktop/bundle/"
echo

# ---- Step 6: Native studio ----
echo "[6/6] cargo build --release --manifest-path native/studio/Cargo.toml ..."
cargo build --release --locked --manifest-path native/studio/Cargo.toml

echo
echo "=========================================="
echo " Native workbench build complete!"
echo "=========================================="
echo
echo "  Binary: native/studio/target/release/pygmalion-studio"
echo "  Windows installer: run scripts/build_tauri_release.bat (Inno Setup 6)"
echo "=========================================="
