#!/bin/sh
# macOS：双击这个文件即可启动（第一次可能提示「无法打开，因为来自身份不明的开发者」，
# 右键 → 打开 → 再点「打开」就行）。
cd "$(dirname "$0")" || exit 1

if ! command -v python3 >/dev/null 2>&1; then
  echo
  echo "  这台电脑还没有 Python 3。"
  echo "  终端里执行一次：xcode-select --install"
  echo "  装完再双击这个文件。"
  echo
  read -r _
  exit 1
fi

exec python3 scripts/launch.py "$@"
