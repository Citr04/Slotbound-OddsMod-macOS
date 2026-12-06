#!/bin/zsh
set -euo pipefail
cd "$(dirname "$0")"

_detect_lang() {
  local l="${SLOTBOUND_LANG:-${LC_ALL:-${LANG:-}}}"
  if [[ -z "$l" ]]; then
    l="$(defaults read -g AppleLocale 2>/dev/null || true)"
  fi
  if [[ "${l:l}" == zh* ]]; then
    echo "zh"
  else
    echo "en"
  fi
}

UI_LANG="$(_detect_lang)"

if [[ "$UI_LANG" == "zh" ]]; then
  echo "=========================================="
  echo " 转运军团 (Slotbound) 概率 Mod · macOS 原生版"
  echo "=========================================="
  echo "1) 安装 / 更新 Mod"
  echo "2) 检查安装状态"
  echo "3) 仅演练校验 (Dry-Run，不改动游戏文件)"
  echo "4) 恢复原版"
  echo "0) 退出"
  echo ""
  read "choice?请输入选项 [1/2/3/4/0]: "
else
  echo "=========================================="
  echo " Slotbound Odds Mod · macOS Native"
  echo "=========================================="
  echo "1) Install / Update Mod"
  echo "2) Check Status"
  echo "3) Dry-Run Verify (no game files modified)"
  echo "4) Restore Original"
  echo "0) Exit"
  echo ""
  read "choice?Enter choice [1/2/3/4/0]: "
fi

case "$choice" in
  1)
    python3 ./slotbound_odds_patcher_mac.py --lang "$UI_LANG"
    ;;
  2)
    python3 ./slotbound_odds_patcher_mac.py --lang "$UI_LANG" --status
    ;;
  3)
    python3 ./slotbound_odds_patcher_mac.py --lang "$UI_LANG" --dry-run
    ;;
  4)
    python3 ./slotbound_odds_patcher_mac.py --lang "$UI_LANG" --restore
    ;;
  0)
    exit 0
    ;;
  *)
    if [[ "$UI_LANG" == "zh" ]]; then
      echo "无效选项"
    else
      echo "Invalid choice"
    fi
    exit 1
    ;;
esac

echo ""
if [[ "$UI_LANG" == "zh" ]]; then
  read "dummy?按回车键关闭窗口..."
else
  read "dummy?Press Enter to close..."
fi
