#!/usr/bin/env bash
# ==============================================================================
# ai-launchers.sh - 运行时底座 (由 install.sh / 向导分发到 ~/.bashrc.d/)
# ==============================================================================
# 本文件提供所有生成式启动命令依赖的公共能力：
#   - 机密读取（只解析不 source，杜绝全局污染）
#   - 代理沙箱（子进程隔离，宿主零污染）
#   - 可执行文件探测（版本自愈）
#   - 状态看板与机密管理命令
# ==============================================================================

[ -n "${_AI_LAUNCHERS_RUNTIME_LOADED:-}" ] && return 0 2>/dev/null || true
_AI_LAUNCHERS_RUNTIME_LOADED=1

# --- 全局默认值 -------------------------------------------------------------
: "${AI_LAUNCHERS_PROXY:=http://127.0.0.1:65210}"
: "${AI_LAUNCHERS_NO_PROXY:=localhost,127.0.0.1,::1}"
: "${AI_LAUNCHERS_HOME:=$HOME/.config/ai-launchers}"
: "${AI_LAUNCHERS_SECURITY_FILE:=${AI_LAUNCHERS_HOME}/security.env}"
: "${AI_LAUNCHERS_BASHRC_D:=$HOME/.bashrc.d}"
: "${AI_LAUNCHERS_STATE_DIR:=$HOME/.local/share/ai-launchers}"

# --- 终端色彩 ---------------------------------------------------------------
if [ -t 1 ] || [ "${FORCE_COLOR:-0}" = "1" ]; then
    _AIL_R=$'\033[0m'; _AIL_B=$'\033[1m'; _AIL_RED=$'\033[31m'
    _AIL_G=$'\033[32m'; _AIL_Y=$'\033[33m'; _AIL_BL=$'\033[34m'
    _AIL_C=$'\033[36m'; _AIL_GR=$'\033[90m'
else
    _AIL_R=''; _AIL_B=''; _AIL_RED=''; _AIL_G=''; _AIL_Y=''; _AIL_BL=''; _AIL_C=''; _AIL_GR=''
fi

# ==============================================================================
# 机密读取
# ==============================================================================

# 定位机密文件：显式覆盖 > 标准目录 > 兼容旧路径
_ail_security_file() {
    local candidate
    for candidate in \
        "${AI_LAUNCHERS_SECURITY_FILE}" \
        "${AI_LAUNCHERS_HOME}/security.env" \
        "${AI_LAUNCHERS_BASHRC_D}/security.env" \
        "$HOME/.secrets.env"
    do
        [ -n "$candidate" ] && [ -r "$candidate" ] && { printf '%s\n' "$candidate"; return 0; }
    done
    return 1
}

# 读取单个机密值。优先环境变量，其次解析机密文件（绝不 source）。
_ail_secret() {
    local key="$1" file value
    [ -n "$key" ] || return 1

    value="${!key:-}"
    if [ -n "$value" ]; then
        printf '%s\n' "$value"
        return 0
    fi

    file="$(_ail_security_file)" || return 1
    value="$(awk -v k="$key" '
        $0 ~ "^[[:space:]]*"k"[[:space:]]*=" {
            line = $0
            sub(/^[[:space:]]*/, "", line)
            eq = index(line, "=")
            key = substr(line, 1, eq - 1)
            gsub(/[[:space:]]/, "", key)
            if (key != k) next
            val = substr(line, eq + 1)
            sub(/[[:space:]]+#.*$/, "", val)
            sub(/[[:space:]]+$/, "", val)
            gsub(/^["'\'']|["'\'']$/, "", val)
            if (val != "") { print val; exit }
        }
    ' "$file" 2>/dev/null)"

    [ -n "$value" ] || return 1
    printf '%s\n' "$value"
}

# 掩码显示
_ail_mask() {
    local raw="$1" len
    [ -z "$raw" ] && { printf '%s[未设置]%s\n' "$_AIL_GR" "$_AIL_R"; return 0; }
    len=${#raw}
    if [ "$len" -le 8 ]; then
        printf '%s********%s\n' "$_AIL_Y" "$_AIL_R"
    else
        printf '%s%s...%s%s %s(长度:%s)%s\n' "$_AIL_G" "${raw:0:4}" "${raw: -4}" "$_AIL_R" "$_AIL_GR" "$len" "$_AIL_R"
    fi
}

# ==============================================================================
# 代理沙箱
# ==============================================================================

_ail_apply_proxy() {
    local endpoint="${1:-$AI_LAUNCHERS_PROXY}" host port
    host="${endpoint#*://}"; host="${host%%:*}"
    port="${endpoint##*:}"; port="${port%%/*}"; port="${port:-65210}"
    [ -n "$host" ] || host="127.0.0.1"

    export http_proxy="$endpoint" https_proxy="$endpoint" all_proxy="$endpoint"
    export HTTP_PROXY="$endpoint" HTTPS_PROXY="$endpoint" ALL_PROXY="$endpoint"
    export no_proxy="$AI_LAUNCHERS_NO_PROXY" NO_PROXY="$AI_LAUNCHERS_NO_PROXY"
    export npm_config_proxy="$endpoint" npm_config_https_proxy="$endpoint"
    export CARGO_HTTP_PROXY="$endpoint"
    case " ${MAVEN_OPTS:-} " in
        *"-Dhttp.proxyHost="*) ;;
        *) export MAVEN_OPTS="-Dhttp.proxyHost=$host -Dhttp.proxyPort=$port${MAVEN_OPTS:+ $MAVEN_OPTS}" ;;
    esac
    case " ${GRADLE_OPTS:-} " in
        *"-Dhttp.proxyHost="*) ;;
        *) export GRADLE_OPTS="-Dhttp.proxyHost=$host -Dhttp.proxyPort=$port${GRADLE_OPTS:+ $GRADLE_OPTS}" ;;
    esac
}

_ail_clear_proxy() {
    unset http_proxy https_proxy all_proxy grpc_proxy
    unset HTTP_PROXY HTTPS_PROXY ALL_PROXY GRPC_PROXY
    unset no_proxy NO_PROXY
    unset npm_config_proxy npm_config_https_proxy
    unset CARGO_HTTP_PROXY
}

# 在当前(子)shell 中按路由执行命令。route: proxy | direct
_ail_run() {
    local route="${1:-direct}"; shift
    case "$route" in
        proxy)  _ail_apply_proxy "$AI_LAUNCHERS_PROXY" ;;
        direct) _ail_clear_proxy ;;
    esac
    exec "$@"
}

# ==============================================================================
# 可执行文件探测
# ==============================================================================

# 从候选中挑选语义化版本最高的文件
_ail_pick_latest() {
    local mode="$1" sed_expr="$2"; shift 2
    local cand resolved unique=() seen="|" v rated=() best
    for cand in "$@"; do
        [ -f "$cand" ] && [ -x "$cand" ] || continue
        resolved="$(readlink -f "$cand" 2>/dev/null || printf '%s' "$cand")"
        [ -f "$resolved" ] && [ -x "$resolved" ] || continue
        case "$seen" in *"|${resolved}|"*) continue ;; esac
        seen="${seen}${resolved}|"
        unique+=("$resolved")
    done
    [ ${#unique[@]} -eq 0 ] && return 1
    if [ ${#unique[@]} -eq 1 ]; then printf '%s\n' "${unique[0]}"; return 0; fi

    for cand in "${unique[@]}"; do
        if [ "$mode" = "filename" ]; then
            v="$(basename "$cand" | sed -n "$sed_expr")"
        else
            v="$("$cand" --version 2>/dev/null | grep -m1 -oE '[0-9]+\.[0-9]+\.[0-9]+(-[[:alnum:].-]+)?' | sed -n '1p')"
        fi
        [ -n "$v" ] && rated+=("${v/-/\~} $cand")
    done
    [ ${#rated[@]} -eq 0 ] && { printf '%s\n' "${unique[0]}"; return 0; }
    best="$(printf '%s\n' "${rated[@]}" | LC_ALL=C sort -s -rV -k1,1 | sed -n '1s/^[^ ]* //p')"
    [ -n "$best" ] && printf '%s\n' "$best"
}

# 按工具名探测运行包
_ail_resolve() {
    local tool="$1" home
    home="${XDG_DATA_HOME:-$HOME/.local/share}"
    case "$tool" in
        claude)
            _ail_pick_latest version "" \
                "$home/claude/versions/"* "$HOME/.local/share/claude/versions/"* \
                "$HOME/.local/bin/claude" "/usr/local/bin/claude" "/usr/bin/claude" \
                "$(command -v claude 2>/dev/null || true)"
            ;;
        codex)
            local scope cand
            for scope in "$HOME/.codex" "$HOME/.codex/plus" "$HOME/.codex/team" "$HOME/.codex/ai/"*; do
                [ -d "$scope" ] || continue
                cand+=("$scope/packages/standalone/current/bin/codex" "$scope/packages/standalone/releases/"*/bin/codex)
                cand+=("$scope/packages/app-server-daemon/current/bin/codex" "$scope/packages/app-server-daemon/releases/"*/bin/codex)
            done
            cand+=("$HOME/.local/bin/codex" "/usr/local/bin/codex" "/usr/bin/codex" "$(command -v codex 2>/dev/null || true)")
            _ail_pick_latest version "" "${cand[@]}"
            ;;
        agy|antigravity)
            _ail_pick_latest version "" \
                "$HOME/.local/opt/antigravity-cli/antigravity" \
                "$HOME/.local/opt/antigravity-cli/agy" \
                "$HOME/.local/bin/antigravity" "/usr/local/bin/antigravity" \
                "$(command -v antigravity 2>/dev/null || true)"
            ;;
        opencode)
            for cand in "$HOME/.opencode/bin/opencode" "$HOME/.local/bin/opencode" "/usr/local/bin/opencode" "$(command -v opencode 2>/dev/null || true)"; do
                [ -x "$cand" ] && { printf '%s\n' "$cand"; return 0; }
            done
            return 1
            ;;
        zcode)
            local arch
            case "$(uname -m)" in x86_64|amd64) arch=x64 ;; arm64|aarch64) arch=arm64 ;; *) return 1 ;; esac
            _ail_pick_latest filename 's/^ZCode-\(.*\)-linux-\(x64\|arm64\)\.AppImage$/\1/p' \
                "$HOME/.local/opt/ZCode/versions/ZCode-"*-linux-"$arch".AppImage \
                "$HOME/.local/opt/ZCode/zcode.AppImage"
            ;;
        *) return 1 ;;
    esac
}

# ==============================================================================
# 自愈加载：任何生成式命令被直接调用（未经过 .bashrc）时补载运行时
# ==============================================================================
_ail_bootstrap() {
    declare -F _ail_secret >/dev/null 2>&1 && return 0
    [ -r "$AI_LAUNCHERS_BASHRC_D/ai-launchers.sh" ] && . "$AI_LAUNCHERS_BASHRC_D/ai-launchers.sh"
    return 0
}

# 把宿主的 ~/.config 下除目标子目录外的项软链回 XDG_CONFIG_HOME，
# 保证 rclone / gh / chrome 等工具在隔离配置目录后仍可正常工作。
_ail_sync_xdg_config() {
    local xdg_dir="$1" host_cfg="$HOME/.config" item name dest
    [ -d "$xdg_dir" ] || mkdir -p "$xdg_dir" || return 1
    [ -d "$host_cfg" ] || return 0
    for item in "$host_cfg"/*; do
        name="$(basename "$item")"
        dest="${xdg_dir}/${name}"
        [ -e "$dest" ] && continue
        ln -sfn "$item" "$dest" 2>/dev/null || true
    done
    return 0
}

# ==============================================================================
# OpenCode 跨版本兼容
# ==============================================================================
# opencode 的 --model 在不同版本里位置不同：
#   新版本：全局 flag      -> opencode --model provider/model
#   v2.4.x：run 子命令 flag -> opencode run --model provider/model
# 这里做一次探测，两种都能用。

_ail_opencode_global_model() {
    local bin="$1"
    command "$bin" --help 2>/dev/null |
        sed -n '/GLOBAL FLAGS/,/SUBCOMMANDS/p' |
        grep -q -- '--model'
}

_ail_opencode_subcommand() {
    case "${1:-}" in
        run|serve|auth|models|session|mcp|agent|agents|upgrade|update|uninstall|\
        debug|stats|api|acp|plugin|service|mini|completion|command|web|tui|export) return 0 ;;
    esac
    return 1
}

# 用法: _ail_opencode_run <proxy|direct> <bin> <model> <standalone 0|1> [args...]
# standalone=1 时强制起独立实例（密钥靠环境变量注入时必需：
# opencode 的共享后台服务进程拿不到 CLI 的环境变量）。
_ail_opencode_run() {
    local route="$1" bin="$2" model="$3" standalone="${4:-0}"
    shift 4 2>/dev/null || shift $#

    local -a sa=()
    [ "$standalone" = "1" ] && sa=(--standalone)

    if _ail_opencode_subcommand "${1:-}"; then
        if [ -n "$model" ]; then
            _ail_run "$route" "$bin" "$1" "${sa[@]}" --model "$model" "${@:2}"
        else
            _ail_run "$route" "$bin" "$1" "${sa[@]}" "${@:2}"
        fi
        return
    fi

    if [ -z "$model" ]; then
        _ail_run "$route" "$bin" "${sa[@]}" "$@"
    elif _ail_opencode_global_model "$bin"; then
        _ail_run "$route" "$bin" "${sa[@]}" --model "$model" "$@"
    else
        _ail_run "$route" "$bin" "${sa[@]}" run --model "$model" "$@"
    fi
}

# ==============================================================================
# 用户命令
# ==============================================================================

# ai-secret list | set <KEY> | rm <KEY>
ai-secret() {
    _ail_bootstrap
    local action="${1:-list}" key="${2:-}" file tmp
    file="$(_ail_security_file 2>/dev/null || printf '%s' "${AI_LAUNCHERS_HOME}/security.env")"

    case "$action" in
        list)
            printf '%s机密文件: %s%s\n' "$_AIL_B" "$file" "$_AIL_R"
            if [ -r "$file" ]; then
                awk -F= '/^[[:space:]]*[A-Za-z_][A-Za-z0-9_]*[[:space:]]*=/ {
                    k=$1; gsub(/[[:space:]]/,"",k); v=substr($0, index($0,"=")+1);
                    gsub(/[[:space:]]/,"",v); gsub(/^["'\'']|["'\'']$/,"",v);
                    if (v != "" && v !~ /^(your_|xxxx|sk-xxxx)/) {
                        m = (length(v) > 8) ? substr(v,1,4) "... " substr(v,length(v)-3) : "********";
                        printf "  %-34s %s (长度:%s)\n", k, m, length(v)
                    }
                }' "$file"
            fi
            ;;
        set)
            [ -n "$key" ] || { printf '%s用法: ai-secret set <KEY>%s\n' "$_AIL_RED" "$_AIL_R" >&2; return 1; }
            mkdir -p "$(dirname "$file")"
            [ -f "$file" ] || { : > "$file"; chmod 600 "$file"; }
            printf '请输入 %s 的密钥值 (输入内容不回显): ' "$key"
            local value
            IFS= read -r -s value
            printf '\n'
            [ -n "$value" ] || { printf '%s已取消%s\n' "$_AIL_Y" "$_AIL_R"; return 1; }
            tmp="$(mktemp "${file}.XXXXXX")" || return 1
            chmod 600 "$tmp"
            awk -v k="$key" -v v="$value" '
                BEGIN { done = 0 }
                {
                    line=$0; t=line; gsub(/[[:space:]]/,"",t)
                    eq=index(t,"="); kk=substr(t,1,eq-1)
                    if (kk==k) { print k"=\""v"\""; done=1; next }
                    print
                }
                END { if (!done) print k"=\""v"\"" }
            ' "$file" > "$tmp" && mv -f "$tmp" "$file" || { rm -f "$tmp"; return 1; }
            chmod 600 "$file"
            printf '%s已写入 %s%s\n' "$_AIL_G" "$key" "$_AIL_R"
            ;;
        rm)
            [ -n "$key" ] || return 1
            [ -f "$file" ] || return 0
            tmp="$(mktemp "${file}.XXXXXX")" || return 1
            chmod 600 "$tmp"
            awk -v k="$key" '{ t=$0; gsub(/[[:space:]]/,"",t); eq=index(t,"="); if (substr(t,1,eq-1)==k) next; print }' "$file" > "$tmp" \
                && mv -f "$tmp" "$file" || { rm -f "$tmp"; return 1; }
            printf '%s已移除 %s%s\n' "$_AIL_G" "$key" "$_AIL_R"
            ;;
        *)
            printf '用法: ai-secret [list|set <KEY>|rm <KEY>]\n'
            ;;
    esac
}

# ai-status 状态看板
ai-status() {
    _ail_bootstrap
    printf '%s================================================================%s\n' "$_AIL_B$_AIL_C" "$_AIL_R"
    printf '%s  ai-launchers 状态看板%s\n' "$_AIL_B$_AIL_C" "$_AIL_R"
    printf '%s================================================================%s\n' "$_AIL_B$_AIL_C" "$_AIL_R"

    printf '%s运行时目录: %s%s\n' "$_AIL_B" "$AI_LAUNCHERS_BASHRC_D" "$_AIL_R"
    printf '%s机密文件  : %s%s\n' "$_AIL_B" "$(_ail_security_file 2>/dev/null || echo '未创建')" "$_AIL_R"
    printf '%s默认代理  : %s%s\n' "$_AIL_B" "$AI_LAUNCHERS_PROXY" "$_AIL_R"

    printf '\n%s[已安装的 CLI 运行时]%s\n' "$_AIL_B" "$_AIL_R"
    local tool bin
    for tool in claude codex agy opencode zcode; do
        bin="$(_ail_resolve "$tool" 2>/dev/null || true)"
        if [ -n "$bin" ]; then
            printf '  %-10s %s%s%s  (%s)\n' "$tool" "$_AIL_G" "已就绪" "$_AIL_R" "$bin"
        else
            printf '  %-10s %s未检测到%s\n' "$tool" "$_AIL_Y" "$_AIL_R"
        fi
    done

    printf '\n%s[已生成的启动命令]%s\n' "$_AIL_B" "$_AIL_R"
    local list="$AI_LAUNCHERS_BASHRC_D/ai-launchers.list"
    if [ -r "$list" ]; then
        while IFS= read -r f; do
            [ -n "$f" ] || continue
            printf '  %-40s %s\n' "${f%.sh}" "$f"
        done < "$list"
    else
        printf '  %s尚未生成任何命令 (运行 wizard.py)%s\n' "$_AIL_GR" "$_AIL_R"
    fi
}

# ai-models [刷新]  列出/刷新模型清单
ai-models() {
    _ail_bootstrap
    local repo="${AI_LAUNCHERS_REPO:-$AI_LAUNCHERS_HOME/repo}"
    if [ ! -f "$repo/wizard.py" ]; then
        printf '%s未找到仓库副本: %s%s\n' "$_AIL_RED" "$repo" "$_AIL_R" >&2
        return 1
    fi
    if [ "${1:-}" = "刷新" ] || [ "${1:-}" = "refresh" ]; then
        exec python3 "$repo/wizard.py" models refresh
    fi
    exec python3 "$repo/wizard.py" models list
}
