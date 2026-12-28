#!/usr/bin/env bash
# macOS / Linux 一键环境检查 + 安装（优先预编译 wheel）
set -euo pipefail

PYTHON="${PYTHON:-python3}"
if ! command -v "$PYTHON" >/dev/null 2>&1; then
  echo "未找到 python3，请先安装 Python 3.12+"; exit 1
fi

"$PYTHON" - <<'PY'
import struct, sys
if sys.version_info < (3, 12):
    print(f"Python 版本过低：{sys.version.split()[0]}，需要 3.12+")
    raise SystemExit(1)
if struct.calcsize("P") * 8 != 64:
    print("检测到 32 位 Python，请安装 64 位版本")
    raise SystemExit(1)
PY

"$PYTHON" -m venv .venv
./.venv/bin/python -m pip install --upgrade pip
./.venv/bin/python -m pip install -r requirements.txt --prefer-binary

if ! ./.venv/bin/python -c "import fastapi, uvicorn, yaml, pydantic, cryptography" 2>/dev/null; then
  echo "安装失败：当前 Python 可能缺少预编译 wheel。"
  echo "可强制只用 wheel 以获得清晰错误："
  echo "  ./.venv/bin/python -m pip install -r requirements.txt --only-binary=:all:"
  exit 1
fi

echo "依赖自检通过。启动："
echo "  source .venv/bin/activate"
echo "  python -m game"
# 注：部分内容可能由AI生成
