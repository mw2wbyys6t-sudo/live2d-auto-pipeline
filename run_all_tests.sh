#!/usr/bin/env bash
# Pygmalion Studio - 一键运行所有测试
#   --skip-go      跳过 Go 测试

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

# 颜色
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[1;34m'
NC='\033[0m'

SKIP_GO=false
for arg in "$@"; do
  case $arg in
    --skip-go)     SKIP_GO=true ;;
    --no-services|--skip-e2e|--skip-py) ;;
    *) printf '未知参数: %s\n' "$arg" >&2; exit 2 ;;
  esac
done

RESULTS=()

echo -e "${BLUE}============================================================${NC}"
echo -e "${BLUE}     🧪 Pygmalion Studio - 自动化测试套件${NC}"
echo -e "${BLUE}============================================================${NC}"
echo ""

# 1. Go 单元测试
if [ "$SKIP_GO" = false ]; then
  echo ""
  echo -e "${BLUE}Go 测试 (api/...)${NC}"
  cd api
  if GOMEMLIMIT=4096MiB go test ./... 2>&1 | tail -20; then
    RESULTS+=("Go单元: ✅")
  else
    RESULTS+=("Go单元: ❌")
  fi
  cd ..
fi

if [ "$SKIP_GO" = true ]; then
  echo -e "${YELLOW}未运行测试（已指定 --skip-go）${NC}"
  exit 0
fi

# 总结
echo ""
echo -e "${BLUE}============================================================${NC}"
echo -e "${BLUE}     📊 测试结果汇总${NC}"
echo -e "${BLUE}============================================================${NC}"
for r in "${RESULTS[@]}"; do
  echo -e "  $r"
done
echo ""

# 判断是否有失败
if printf '%s\n' "${RESULTS[@]}" | grep -q "❌"; then
  echo -e "${RED}❌ 有测试失败${NC}"
  exit 1
else
  echo -e "${GREEN}🎉 所有测试通过！${NC}"
  exit 0
fi
