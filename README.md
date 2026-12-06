# 转运军团（Slotbound）概率 Mod · macOS 原生版

面向 Steam **macOS 原生版《转运军团》（`Slotbound.app`）** 的社区适配版，内置右上角鼠标面板入口（基于 [TokioKaze/-Slotbound-OddsMod-](https://github.com/TokioKaze/-Slotbound-OddsMod-)）。

> 仅用于本地单人游玩；本仓库不含任何游戏文件、日志或存档。

## 快速使用

1. **完全退出**《转运军团》。
2. 下载本仓库后，双击 `安装或管理Mod.command`，输入 **`1`** 回车完成安装（会自动备份原版并重签名）。
3. 从 Steam 正常启动游戏，点击右上角 **「概率设置」**（或按 `F8` / `F7`）调整概率并保存。

- **恢复原版**：关闭游戏后重新运行脚本选 **`4`**，或在 Steam 右键游戏 → 属性 → 已安装文件 → **验证游戏文件的完整性**。
- **游戏更新后**：Steam 更新会自动覆盖补丁；若新版结构变化，脚本会校验报错退出，不会损坏游戏。

---

## 命令行用法

需要 Python 3.10+ 与系统自带 `codesign`；加解密优先使用 `cryptography`，未安装时自动调用 OpenSSL 3（如 Homebrew `openssl@3`）。

```zsh
python3 slotbound_odds_patcher_mac.py --status   # 检查安装状态（只读）
python3 slotbound_odds_patcher_mac.py --dry-run  # 演练解包/打包/校验（不改动游戏）
python3 slotbound_odds_patcher_mac.py            # 安装 / 更新 Mod
python3 slotbound_odds_patcher_mac.py --restore  # 恢复原版
```

## 适配说明

- **实测环境**：macOS（Apple Silicon）、Steam 原生版 `Slotbound v1.0.4`。
- **macOS 原生打包**：解析 Universal Mach-O（`x86_64` + `arm64`）与 `SBMAC006` / `SBIDX006` 格式，同步更新双架构 `pinned_idx_hash`，原版备份存于 `Slotbound.app` 外部（`.SlotboundOddsMod-backup/`），并仅对顶层 `Slotbound.app` 执行 ad-hoc 重签名（不使用 `--deep`，不改动 `Contents/Frameworks/`）。
- **Mod 本体适配**：补充 macOS `_NSGetExecutablePath` 目录定位（`.ini` / `.log` 位于 `Slotbound.app` 同级目录）、macOS 系统 CJK 字体回退，并修复未展开面板时右上角按钮及左上角启动提示条遮挡游戏自绘指针的问题。

## 文件说明

| 文件 | 说明 |
| --- | --- |
| `安装或管理Mod.command` | 双击启动的交互式终端菜单 |
| `slotbound_odds_patcher_mac.py` | macOS 原生版打包、安装、校验与恢复脚本 |
| `SlotboundOddsMod.lua` | 鼠标面板版 Mod 本体（含 macOS 适配与指针图层修复） |
| `SlotboundOddsMod.ini` | 默认配置（首次安装沿用原版概率） |
| `LICENSE` | MIT 许可协议 |

## 致谢与许可

- 上游原版 Mod 与安装器设计：**TokioKaze**（[TokioKaze/-Slotbound-OddsMod-](https://github.com/TokioKaze/-Slotbound-OddsMod-)，MIT License）
- 鼠标面板交互基于社区分享的「鼠标面板版」`SlotboundOddsMod.lua` 进一步做 macOS 适配与指针遮挡修复。
- 本项目的 macOS 适配分析、打包脚本编写与问题排查由 **Gemini（AI）** 协助完成。
- 本仓库沿用 [MIT License](LICENSE)。
