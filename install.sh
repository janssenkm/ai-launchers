#!/usr/bin/env bash
# ==============================================================================
# install.sh - ai-launchers 安装器 (Linux / macOS)
# ==============================================================================
# 用法：
#   # 从 GitHub 一键安装
#   curl -fsSL https://raw.githubusercontent.com/<owner>/ai-launchers/main/install.sh | bash
#
#   # 或从本地克隆安装
#   git clone https://github.com/<owner>/ai-launchers.git
#   cd ai-launchers && ./install.sh
#
# 选项：
#   --repo <url>   指定仓库地址（配合管道安装）
#   --dir <path>   指定安装目录（默认 ~/.local/share/ai-launchers/repo）
#   --apply        安装后按已保存配置非交互分发（不进入向导）
#   --uninstall    移除生成的命令与 ~/.bashrc 装载块
#   -h|--help      显示帮助
# ==============================================================================
set -euo pipefail

REPO_URL="${AI_LAUNCHERS_REPO_URL:-https://github.com/janssenkm/ai-launchers.git}"
INSTALL_DIR="${AI_LAUNCHERS_REPO:-$HOME/.local/share/ai-launchers/repo}"
BASHRC_D="${AI_LAUNCHERS_BASHRC_D:-$HOME/.bashrc.d}"
MODE="install"
FROM_PIPE=0

RED='\033[31m'; GREEN='\033[32m'; YELLOW='\033[33m'; BLUE='\033[34m'; CYAN='\033[36m'; BOLD='\033[1m'; RESET='\033[0m'
if [ ! -t 1 ]; then RED=''; GREEN=''; YELLOW=''; BLUE=''; CYAN=''; BOLD=''; RESET=''; fi

log()  { printf "${BLUE}[INFO]${RESET} %s\n" "$*"; }
ok()   { printf "${GREEN}[ OK ]${RESET} %s\n" "$*"; }
warn() { printf "${YELLOW}[WARN]${RESET} %s\n" "$*" >&2; }
die()  { printf "${RED}[FAIL]${RESET} %s\n" "$*" >&2; exit 1; }

usage() {
    sed -n '2,22p' "$0" | sed 's/^# \{0,1\}//'
}

# --- 解析参数 ---------------------------------------------------------------
while [ $# -gt 0 ]; do
    case "$1" in
        --repo)      REPO_URL="$2"; shift 2 ;;
        --dir)       INSTALL_DIR="$2"; shift 2 ;;
        --apply)     MODE="apply"; shift ;;
        --uninstall) MODE="uninstall"; shift ;;
        -h|--help)   usage; exit 0 ;;
        *) die "未知参数: $1" ;;
    esac
done

# --- 定位源码 ---------------------------------------------------------------
SELF_DIR="$(cd -P -- "$(dirname -- "${BASH_SOURCE[0]}")" >/dev/null 2>&1 && pwd)"
if [ -f "$SELF_DIR/wizard.py" ] && [ -d "$SELF_DIR/catalog" ]; then
    SRC_DIR="$SELF_DIR"
elif [ -n "${AI_LAUNCHERS_SOURCE_DIR:-}" ] && [ -f "${AI_LAUNCHERS_SOURCE_DIR}/wizard.py" ]; then
    SRC_DIR="$AI_LAUNCHERS_SOURCE_DIR"
else
    FROM_PIPE=1
    SRC_DIR=""
fi

# --- 依赖检查 ---------------------------------------------------------------
command -v git    >/dev/null 2>&1 || die "缺少 git，请先安装 git。"
command -v python3 >/dev/null 2>&1 || die "缺少 python3，请先安装 Python 3.8+。"
PY_OK="$(python3 -c 'import sys; print(1 if sys.version_info >= (3, 8) else 0)')"
[ "$PY_OK" = "1" ] || die "python3 版本过低（需要 3.8+）。"

if [ "$MODE" = "uninstall" ]; then
    log "卸载 ai-launchers ..."
    if [ -f "$INSTALL_DIR/wizard.py" ]; then
        python3 "$INSTALL_DIR/wizard.py" uninstall || true
    else
        warn "未找到安装目录: $INSTALL_DIR"
    fi
    ok "卸载完成（机密文件与配置已保留）"
    exit 0
fi

# --- 取得源码 ---------------------------------------------------------------
if [ -n "$SRC_DIR" ]; then
    log "使用本地源码: $SRC_DIR"
    TMP_STAGE=""
else
    log "从仓库获取源码: $REPO_URL"
    TMP_STAGE="$(mktemp -d)"
    trap 'rm -rf "$TMP_STAGE"' EXIT
    git clone --depth 1 "$REPO_URL" "$TMP_STAGE/repo" || die "克隆仓库失败: $REPO_URL"
    SRC_DIR="$TMP_STAGE/repo"
fi

# --- 安装到目标目录 ---------------------------------------------------------
log "安装目录: $INSTALL_DIR"
mkdir -p "$INSTALL_DIR"
for item in wizard.py ailib catalog runtime security.env.example README.md; do
    if [ -e "$SRC_DIR/$item" ]; then
        cp -R "$SRC_DIR/$item" "$INSTALL_DIR/"
    fi
done
ok "源码已安装到 $INSTALL_DIR"

# --- 准备分发目录 -----------------------------------------------------------
mkdir -p "$BASHRC_D"
ok "分发目录就绪: $BASHRC_D"

# --- 加载 ~/.bashrc 装载块（幂等） ------------------------------------------
python3 "$INSTALL_DIR/wizard.py" apply >/dev/null 2>&1 || true

# --- 进入向导 ---------------------------------------------------------------
echo
printf "${BOLD}${CYAN}=========================================================${RESET}\n"
printf "${BOLD}${CYAN}  ai-launchers 安装完成${RESET}\n"
printf "${BOLD}${CYAN}=========================================================${RESET}\n"
echo

if [ "$MODE" = "apply" ]; then
    python3 "$INSTALL_DIR/wizard.py" apply
else
    python3 "$INSTALL_DIR/wizard.py"
fi

echo
ok "全部完成。执行 ${BOLD}source ~/.bashrc${RESET} 让当前终端立即生效。"
