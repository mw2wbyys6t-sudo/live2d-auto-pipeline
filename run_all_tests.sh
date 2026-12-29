#!/usr/bin/env bash
# Pygmalion Studio - 纯原生全栈自动化测试套件
#   --skip-py      跳过 Python 测试
#   --skip-rust    跳过 Rust 原生桌面测试与合规红线检查
#   --skip-go      跳过 Go 无头计算引擎测试

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[1;34m'
NC='\033[0m'

SKIP_PY=false
SKIP_RUST=false
SKIP_GO=false
for arg in "$@"; do
  case $arg in
    --skip-py)     SKIP_PY=true ;;
    --skip-rust)   SKIP_RUST=true ;;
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
echo -e "${BLUE}     Pygmalion Studio - 纯原生全栈自动化测试套件${NC}"
echo -e "${BLUE}============================================================${NC}"
echo ""

# 1. Python 核心、绑定、语音与打包策略测试
if [ "$SKIP_PY" = false ]; then
  echo -e "${BLUE}Python 测试 (live2d_builder + core + llm_bridge/tts + scripts)${NC}"
  RAN_COUNT=$((RAN_COUNT + 1))
  if "$PY_BIN" -B -m pytest -q \
    live2d_builder/ \
    llm_bridge/tts/ \
    core/psd/test_edited_psd.py \
    core/custom_model/test_custom_model_contract.py \
    core/segment_engine/test_segment_custom.py \
    core/segment_engine/test_api_segment_gate.py \
    scripts/test_release_policy.py \
    scripts/test_build_desktop_bundle_prune.py; then
    RESULTS+=("Python单元: ✅")
  else
    RESULTS+=("Python单元: ❌")
    FAILED=1
  fi
fi

# 2. Rust 原生桌面工作台测试 + 纯原生红线门禁
if [ "$SKIP_RUST" = false ]; then
  echo ""
  echo -e "${BLUE}Rust 原生桌面测试与纯原生红线门禁 (native/studio)${NC}"
  RAN_COUNT=$((RAN_COUNT + 1))
  if "$PY_BIN" scripts/check_native_redlines.py \
    && cargo test --locked --manifest-path native/studio/Cargo.toml; then
    RESULTS+=("Rust原生与红线: ✅")
  else
    RESULTS+=("Rust原生与红线: ❌")
    FAILED=1
  fi
fi

# 3. Go 无头计算引擎测试
if [ "$SKIP_GO" = false ]; then
  echo ""
  echo -e "${BLUE}Go 无头计算引擎测试 (api/...)${NC}"
  RAN_COUNT=$((RAN_COUNT + 1))
  if (cd "$SCRIPT_DIR/api" && GOMEMLIMIT=4096MiB go test ./...); then
    RESULTS+=("Go无头引擎: ✅")
  else
    RESULTS+=("Go无头引擎: ❌")
    FAILED=1
  fi
fi

if [ "$RAN_COUNT" -eq 0 ]; then
  echo -e "${YELLOW}未运行任何测试套件${NC}" >&2
  exit 1
fi

echo ""
echo -e "${BLUE}============================================================${NC}"
echo -e "${BLUE}     测试结果汇总${NC}"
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
