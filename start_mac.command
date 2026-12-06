#!/bin/bash
set -e

cd "$(dirname "$0")"

if ! command -v python3 >/dev/null 2>&1; then
  echo "没有找到 Python 3。请先安装 Python 3 后再运行。"
  echo "可以访问 https://www.python.org/downloads/ 下载。"
  read -r -p "按回车退出..."
  exit 1
fi

echo "正在启动 BOSS 岗位筛选投递工具..."
echo "控制台地址：http://127.0.0.1:8765"
echo ""
echo "如果页面没有自动打开，请手动复制上面的地址到浏览器。"
echo "停止工具：回到这个窗口按 Control + C。"
echo ""

python3 -m boss_autopilot.main web --port 8765
