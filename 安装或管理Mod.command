#!/bin/zsh
set -euo pipefail
cd "$(dirname "$0")"

echo "=========================================="
echo " 转运军团 (Slotbound) 概率 Mod · macOS 适配版"
echo "=========================================="
echo "1) 安装 / 更新 Mod"
echo "2) 检查安装状态"
echo "3) 仅演练校验 (Dry-Run，不改动游戏文件)"
echo "4) 恢复原版"
echo "0) 退出"
echo ""
read "choice?请输入选项 [1/2/3/4/0]: "

case "$choice" in
  1)
    python3 ./slotbound_odds_patcher_mac.py
    ;;
  2)
    python3 ./slotbound_odds_patcher_mac.py --status
    ;;
  3)
    python3 ./slotbound_odds_patcher_mac.py --dry-run
    ;;
  4)
    python3 ./slotbound_odds_patcher_mac.py --restore
    ;;
  0)
    exit 0
    ;;
  *)
    echo "无效选项"
    exit 1
    ;;
esac

echo ""
read "dummy?按回车键关闭窗口..."
