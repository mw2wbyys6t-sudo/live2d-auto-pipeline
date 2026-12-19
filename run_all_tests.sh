#!/usr/bin/env bash
# Pygmalion Studio - 一键运行所有测试
#   --skip-py      跳过 Python 非 GPU 测试
#   --skip-web     跳过 Web 测试
#   --skip-go      跳过 Go 测试

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[1;34m'
NC='\033[0m'

SKIP_PY=false
SKIP_WEB=false
SKIP_GO=false
for arg in "$@"; do
  case $arg in
    --skip-py)     SKIP_PY=true ;;
    --skip-web)    SKIP_WEB=true ;;
    --skip-go)     SKIP_GO=true ;;
    --no-services|--skip-e2e) ;;
    *) printf '未知参数: %s\n' "$arg" >&2; exit 2 ;;
  esac
done

RESULTS=()
RAN_COUNT=0
FAILED=0

PY_BIN="python3"
if [ -x "$SCRIPT_DIR/.venv-verify/bin/python" ]; then
  PY_BIN="$SCRIPT_DIR/.venv-verify/bin/python"
fi

echo -e "${BLUE}============================================================${NC}"
echo -e "${BLUE}     🧪 Pygmalion Studio - 自动化测试套件${NC}"
echo -e "${BLUE}============================================================${NC}"
echo ""

# 1. Python 核心与绑定单测（无需 GPU / 外部模型权重）
if [ "$SKIP_PY" = false ]; then
  echo -e "${BLUE}Python 测试 (live2d_builder + core + scripts)${NC}"
  RAN_COUNT=$((RAN_COUNT + 1))
  if "$PY_BIN" -B -m pytest -q \
    live2d_builder/ \
    core/psd/test_edited_psd.py \
    core/custom_model/test_custom_model_contract.py \
    core/segment_engine/test_segment_custom.py \
    core/segment_engine/test_api_segment_gate.py \
    scripts/test_build_desktop_bundle_prune.py \
    scripts/test_check_desktop_web.py; then
    RESULTS+=("Python单元: ✅")
  else
    RESULTS+=("Python单元: ❌")
    FAILED=1
  fi
fi

# 2. Web 测试
if [ "$SKIP_WEB" = false ]; then
  echo ""
  echo -e "${BLUE}Web 测试 (web/)${NC}"
  RAN_COUNT=$((RAN_COUNT + 1))
  if [ -d "$SCRIPT_DIR/web/node_modules" ]; then
    if (cd "$SCRIPT_DIR/web" && npm test); then
      RESULTS+=("Web测试: ✅")
    else
      RESULTS+=("Web测试: ❌")
      FAILED=1
    fi
  else
    if node --test "$SCRIPT_DIR/web/scripts/security-audit.test.mjs"; then
      RESULTS+=("Web安全门测试: ✅（缺少 web/node_modules，TS/UI 单测未运行）")
    else
      RESULTS+=("Web安全门测试: ❌")
      FAILED=1
    fi
  fi
fi

# 3. Go 单元测试
if [ "$SKIP_GO" = false ]; then
  echo ""
  echo -e "${BLUE}Go 测试 (api/...)${NC}"
  RAN_COUNT=$((RAN_COUNT + 1))
  if (cd "$SCRIPT_DIR/api" && GOMEMLIMIT=4096MiB go test ./...); then
    RESULTS+=("Go单元: ✅")
  else
    RESULTS+=("Go单元: ❌")
    FAILED=1
  fi
fi

if [ "$RAN_COUNT" -eq 0 ]; then
  echo -e "${YELLOW}未运行任何测试套件${NC}" >&2
  exit 1
fi

echo ""
echo -e "${BLUE}============================================================${NC}"
echo -e "${BLUE}     📊 测试结果汇总${NC}"
echo -e "${BLUE}============================================================${NC}"
for r in "${RESULTS[@]}"; do
  echo -e "  $r"
done
echo ""

if [ "$FAILED" -ne 0 ]; then
  echo -e "${RED}❌ 有测试失败${NC}"
  exit 1
fi
echo -e "${GREEN}🎉 已运行测试全部通过！${NC}"
exit 0
