# Slotbound Odds Mod · macOS Native / 转运军团概率 Mod · macOS 原生版

[中文](#中文) · [English](#english)

---

<a id="中文"></a>
## 中文

面向 Steam **macOS 原生版《转运军团》（`Slotbound.app`）** 的社区适配版，内置右上角鼠标面板入口（基于 [TokioKaze/-Slotbound-OddsMod-](https://github.com/TokioKaze/-Slotbound-OddsMod-)）。

> 仅用于本地单人游玩；本仓库不含任何游戏文件、日志或存档。

### 快速使用

1. **完全退出**《转运军团》。
2. 从 [Releases](https://github.com/Citr04/Slotbound-OddsMod-macOS/releases) 下载最新版压缩包并**完整解压**，按你的电脑环境任选一个入口双击，输入 **`1`** 回车完成安装（会自动备份原版并重签名）：
   - **无 Python 环境的普通用户（Apple Silicon Mac 推荐）**：双击 **`SlotboundMod_Install_Standalone`**（免 Python 独立执行包；首次运行若提示“无法验证开发者”，请到「系统设置 → 隐私与安全性」点击 **仍要打开** 放行一次）。
   - **已安装 Python 环境的用户（或 Intel Mac）**：双击 **`SlotboundMod_Install.command`**。
3. 从 Steam 正常启动游戏，点击右上角 **「概率设置」**（或按 `F8` / `F7`）调整概率并保存。

- **恢复原版**：关闭游戏后重新运行脚本选 **`4`**，或在 Steam 右键游戏 → 属性 → 已安装文件 → **验证游戏文件的完整性**。
- **游戏更新后**：Steam 更新会自动覆盖补丁；若新版结构变化，脚本会校验报错退出，不会损坏游戏。

---

### 命令行用法

需要 Python 3.10+ 与系统自带 `codesign`；加解密优先使用 `cryptography`，未安装时自动调用 OpenSSL 3（如 Homebrew `openssl@3`）。

```zsh
python3 slotbound_odds_patcher_mac.py --status   # 检查安装状态（只读）
python3 slotbound_odds_patcher_mac.py --dry-run  # 演练解包/打包/校验（不改动游戏）
python3 slotbound_odds_patcher_mac.py            # 安装 / 更新 Mod
python3 slotbound_odds_patcher_mac.py --restore  # 恢复原版
```

### 适配说明

- **实测环境**：macOS（Apple Silicon）、Steam 原生版 `Slotbound v1.0.4`。
- **macOS 原生打包**：解析 Universal Mach-O（`x86_64` + `arm64`）与 `SBMAC006` / `SBIDX006` 格式，同步更新双架构 `pinned_idx_hash`，原版备份存于 `Slotbound.app` 外部（`.SlotboundOddsMod-backup/`），并仅对顶层 `Slotbound.app` 执行 ad-hoc 重签名（不使用 `--deep`，不改动 `Contents/Frameworks/`）。
- **Mod 本体适配**：支持中英文自动切换（游戏内面板与按钮跟随游戏语言，终端菜单与 CLI 跟随系统语言，也可用 `--lang zh|en` 指定）；补充 macOS `_NSGetExecutablePath` 目录定位（`.ini` / `.log` 位于 `Slotbound.app` 同级目录）、macOS 系统 CJK 字体回退，并修复未展开面板时右上角按钮及左上角启动提示条遮挡游戏自绘指针的问题。

### 文件说明

| 文件 | 说明 |
| --- | --- |
| `SlotboundMod_Install_Standalone` | **免 Python 独立执行包**（Apple Silicon `arm64`，无开发环境用户双击即用） |
| `SlotboundMod_Install.command` | 交互式终端菜单（给已有 Python 环境用户或 Intel Mac 使用） |
| `slotbound_odds_patcher_mac.py` | macOS 原生版打包、安装、校验与恢复脚本 |
| `SlotboundOddsMod.lua` | 鼠标面板版 Mod 本体（含 macOS 适配与指针图层修复） |
| `SlotboundOddsMod.ini` | 默认配置（首次安装沿用原版概率） |
| `LICENSE` | MIT 许可协议 |

### 致谢与许可

- 上游原版 Mod 与安装器设计：**TokioKaze**（[TokioKaze/-Slotbound-OddsMod-](https://github.com/TokioKaze/-Slotbound-OddsMod-)，MIT License）
- 鼠标面板交互基于社区分享的「鼠标面板版」`SlotboundOddsMod.lua` 进一步做 macOS 适配与指针遮挡修复。
- 本项目的 macOS 适配分析、打包脚本编写与问题排查由 **Gemini（AI）** 协助完成。
- 本仓库沿用 [MIT License](LICENSE)。

---

<a id="english"></a>
## English

Community **macOS native** adaptation for the Steam macOS version of **Slotbound** (`Slotbound.app`), including a top-right mouse-toggle UI button (based on [TokioKaze/-Slotbound-OddsMod-](https://github.com/TokioKaze/-Slotbound-OddsMod-)).

> For local single-player use only. This repository contains **no game files, logs, or save data**.

### Quick Start

1. **Quit** Slotbound completely.
2. Download and unzip the latest package from [Releases](https://github.com/Citr04/Slotbound-OddsMod-macOS/releases), double-click the launcher matching your setup, and enter **`1`** to install (automatically backs up original files and re-signs `Slotbound.app`):
   - **No Python installed (recommended for Apple Silicon Mac)**: Double-click **`SlotboundMod_Install_Standalone`** (standalone binary, no Python needed; if macOS Gatekeeper warns about an unverified developer on first launch, allow it once in **System Settings → Privacy & Security → Open Anyway**).
   - **Python already installed (or Intel Mac)**: Double-click **`SlotboundMod_Install.command`**.
3. Launch Slotbound from Steam as usual, then click the top-right **Odds Settings** button (or press `F8` / `F7`) to adjust odds and save.

- **Restore original**: Quit the game and run the script with option **`4`**, or in Steam right-click Slotbound → Properties → Installed Files → **Verify integrity of game files**.
- **After game updates**: Steam updates overwrite patched files automatically. If a new version changes the package layout, the patcher aborts during verification without modifying game files.

---

### CLI Usage

Requires Python 3.10+ and macOS built-in `codesign`. Uses Python `cryptography` if installed, or automatically falls back to OpenSSL 3 (`libcrypto.3.dylib`, e.g., Homebrew `openssl@3`).

```zsh
python3 slotbound_odds_patcher_mac.py --status   # Check current status (read-only)
python3 slotbound_odds_patcher_mac.py --dry-run  # Full unpack/patch/repack/verify without touching game files
python3 slotbound_odds_patcher_mac.py            # Install / update mod
python3 slotbound_odds_patcher_mac.py --restore  # Restore original files
# Optional: append --lang en or --lang zh to force CLI language
```

### Technical Notes

- **Verified on**: macOS (Apple Silicon), Steam native `Slotbound v1.0.4`.
- **macOS Native Patcher**: Parses the Universal Mach-O binary (`x86_64` + `arm64`) and `SBMAC006` / `SBIDX006` archive format, updates the pinned index SHA-256 (`pinned_idx_hash`) in both architecture slices, stores original backups outside `Slotbound.app` (`.SlotboundOddsMod-backup/`), and performs top-level ad-hoc re-signing (`codesign --force --sign -`, without `--deep`) so `Contents/Frameworks/` runtime integrity checks remain intact.
- **Mod Runtime Fixes**: Auto-switches between English and Chinese (in-game panels & button follow the game's UI language; Terminal menu & CLI follow macOS system locale, overridable via `--lang en|zh`); adds macOS `_NSGetExecutablePath` base-directory resolution (keeps `.ini` and `.log` next to `Slotbound.app`), macOS system CJK font fallbacks, and fixes cursor z-order overlap when hovering over the top-right toggle button or startup toast banner while panels are closed.

### Files

| File | Purpose |
| --- | --- |
| `SlotboundMod_Install_Standalone` | **Standalone executable (no Python required)** for Apple Silicon (`arm64`) Macs |
| `SlotboundMod_Install.command` | Double-clickable Terminal menu (for users with Python or Intel Macs) |
| `slotbound_odds_patcher_mac.py` | macOS native unpacker, patcher, verifier, and restore CLI |
| `SlotboundOddsMod.lua` | Mouse-panel mod script with macOS & cursor-layering fixes |
| `SlotboundOddsMod.ini` | Default config (vanilla odds by default) |
| `LICENSE` | MIT License |

### Credits & License

- Upstream mod & patcher design: **TokioKaze** ([TokioKaze/-Slotbound-OddsMod-](https://github.com/TokioKaze/-Slotbound-OddsMod-), MIT License)
- Mouse-panel UI builds on the community-shared mouse-panel variant of `SlotboundOddsMod.lua`, adapted for macOS with cursor-overlap fixes.
- macOS reverse-engineering analysis, patcher implementation, and troubleshooting were assisted by **Gemini (AI)**.
- Licensed under the [MIT License](LICENSE).
