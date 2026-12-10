#!/usr/bin/env bash
# ==============================================================================
# tests/smoke.sh - ai-launchers 自检脚本
# ==============================================================================
# 在一个临时的 HOME 里跑完整流程：生成 -> 分发 -> 加载 -> 调用 -> 校验隔离。
# 不会触碰真实密钥、真实 ~/.bashrc 或真实 ~/.bashrc.d。
# ==============================================================================
set -euo pipefail

REPO_ROOT="$(cd -P -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

FAILS=0
pass() { printf '  \033[32m[PASS]\033[0m %s\n' "$*"; }
fail() { printf '  \033[31m[FAIL]\033[0m %s\n' "$*"; FAILS=$((FAILS + 1)); }

export HOME="$TMP/home"
export AI_LAUNCHERS_HOME="$HOME/.config/ai-launchers"
export AI_LAUNCHERS_BASHRC_D="$HOME/.bashrc.d"
# 宿主应用的全局配置也指向临时目录，避免测试污染真实配置
export AI_LAUNCHERS_OPENCODE_CONFIG="$HOME/.config/opencode/opencode.json"
export AI_LAUNCHERS_ZCODE_CONFIG="$HOME/.zcode/v2/provider_config.json"
mkdir -p "$HOME"

echo "==> 1. Python 语法"
if python3 - <<'PY'
import ast, glob, sys, os
root = os.environ.get("REPO_ROOT", ".")
files = glob.glob(os.path.join(root, "ailib", "*.py")) + [os.path.join(root, "wizard.py")]
for f in files:
    ast.parse(open(f, encoding="utf-8").read(), f)
print(len(files), "files")
PY
then pass "所有 Python 文件语法正确"; else fail "Python 语法错误"; fi

echo "==> 2. Bash 语法"
if bash -n "$REPO_ROOT/runtime/ai-launchers.sh" && bash -n "$REPO_ROOT/install.sh"; then
    pass "运行时底座与安装器语法正确"
else
    fail "Bash 语法错误"
fi

echo "==> 3. 生成与分发"
mkdir -p "$AI_LAUNCHERS_HOME"
# 密钥文件必须在生成之前就位（opencode 整合会把密钥写进宿主配置）
cat > "$AI_LAUNCHERS_HOME/security.env" <<'EOF'
APIKEY_GLM_SUB="dummy-glm-key-000111"
APIKEY_KIMI_SUB_CN="dummy-kimi-key-000222"
APIKEY_STEPFUN_SUB_CN="dummy-step-key-000333"
EOF
chmod 600 "$AI_LAUNCHERS_HOME/security.env"
cat > "$AI_LAUNCHERS_HOME/config.json" <<'JSON'
{
  "version": 1, "proxy": "http://127.0.0.1:65210",
  "no_proxy": "localhost,127.0.0.1,::1",
  "skip_permissions": true, "opencode_secret_mode": "literal",
  "targets": [
    {"tool":"claude","target":"glm-sub-cn","command":"claude-glm-sub","index":0,"proxy":"direct","secret":"APIKEY_GLM_SUB","model":"glm-5.4","max_context":1000000,"auto_compact":512000},
    {"tool":"claude","target":"glm-sub-cn","command":"claude-glm-sub-1","index":1,"proxy":"direct","secret":"APIKEY_GLM_SUB_1"},
    {"tool":"claude","target":"kimi-sub-cn","command":"claude-kimi-sub-cn","index":0,"proxy":"proxy","secret":"APIKEY_KIMI_SUB_CN"},
    {"tool":"codex","target":"kimi-sub-cn","command":"codex-kimi-sub-cn","index":0,"proxy":"direct","secret":"APIKEY_KIMI_SUB_CN"},
    {"tool":"agy","target":"arkc-sub-cn","command":"agy-arkc-sub","index":0,"proxy":"direct","secret":"APIKEY_ARKC_SUB"},
    {"tool":"opencode","target":"stepfun-sub-cn","command":"opencode-stepfun-sub-cn","index":0,"proxy":"direct","secret":"APIKEY_STEPFUN_SUB_CN"},
    {"tool":"zcode","target":"glm-sub-cn","command":"zcode","index":0,"proxy":"proxy","secret":"APIKEY_GLM_SUB"}
  ]
}
JSON

if python3 "$REPO_ROOT/wizard.py" apply >/dev/null 2>&1; then
    pass "分发成功"
else
    fail "分发失败"
    exit 1
fi

for f in "$AI_LAUNCHERS_BASHRC_D"/*.sh; do
    if bash -n "$f" 2>/dev/null; then pass "语法 $(basename "$f")"; else fail "语法错误 $(basename "$f")"; fi
done

echo "==> 4. 生成的 TOML 合法性"
if python3 - <<'PY'
import glob, tomllib, sys
files = glob.glob("/tmp/**/.codex/ai/*/config.toml", recursive=True)
home = __import__("os").environ["HOME"]
files = glob.glob(home + "/.codex/ai/*/config.toml")
for p in files:
    with open(p, "rb") as fh:
        tomllib.load(fh)
print(len(files))
PY
then pass "Codex config.toml 可被 TOML 解析"; else fail "TOML 非法"; fi

echo "==> 4b. opencode / zcode provider 整合"
if [ -f "$AI_LAUNCHERS_OPENCODE_CONFIG" ] && grep -q "Stepfun-StepPlan(CN)" "$AI_LAUNCHERS_OPENCODE_CONFIG"; then
    pass "opencode 配置已整合 provider"
else
    fail "opencode provider 未整合"
fi
if [ -f "$AI_LAUNCHERS_ZCODE_CONFIG" ] && grep -q "ai-launchers-glm-sub-cn" "$AI_LAUNCHERS_ZCODE_CONFIG"; then
    pass "zcode 配置已整合 provider"
else
    fail "zcode provider 未整合"
fi
if grep -q 'dummy-step-key-000333' "$AI_LAUNCHERS_OPENCODE_CONFIG"; then
    pass "opencode 密钥按 literal 模式写入宿主配置"
else
    fail "opencode 密钥未按 literal 模式写入"
fi
# 原有 provider 不应被删除
python3 - "$AI_LAUNCHERS_OPENCODE_CONFIG" <<'PY2'
import json, sys
d = json.load(open(sys.argv[1]))
assert "Stepfun-StepPlan(CN)" in d.get("providers", {}), "provider 缺失"
print("provider ok")
PY2

echo "==> 5. 幂等性（再跑一次不应有变更）"
OUT="$(python3 "$REPO_ROOT/wizard.py" apply 2>&1)"
if echo "$OUT" | grep -qE '^\s+[~+-] '; then
    fail "第二次运行产生了文件变更"
    echo "$OUT" | grep -E '^\s+[~+-] '
else
    pass "第二次运行无变更"
fi

echo "==> 6. 装载块与函数定义"
bash -c '
  . "$HOME/.bashrc"
  declare -F claude-glm-sub >/dev/null || exit 1
  declare -F claude-glm-sub-1 >/dev/null || exit 1
  declare -F codex-kimi-sub-cn >/dev/null || exit 1
  declare -F agy-arkc-sub >/dev/null || exit 1
  declare -F opencode-stepfun-sub-cn >/dev/null || exit 1
  declare -F zcode >/dev/null || exit 1
  declare -F ai-status >/dev/null || exit 1
  declare -F ai-secret >/dev/null || exit 1
' && pass "所有命令与辅助函数已定义" || fail "函数未全部定义"

echo "==> 7. 密钥隔离与路由"
mkdir -p "$TMP/fakebin"
cat > "$TMP/fakebin/claude" <<'EOF'
#!/usr/bin/env bash
env | grep -E '^(ANTHROPIC_|http_proxy|https_proxy|HTTP_PROXY)' | sort
EOF
chmod +x "$TMP/fakebin/claude"
OUT="$(PATH="$TMP/fakebin:$PATH" bash -c '. "$HOME/.bashrc"; claude-glm-sub --version' 2>&1)"
if echo "$OUT" | grep -q 'ANTHROPIC_BASE_URL=https://open.bigmodel.cn/api/anthropic'; then
    pass "端点注入正确"
else
    fail "端点注入错误: $OUT"
fi
if echo "$OUT" | grep -q 'ANTHROPIC_AUTH_TOKEN=dummy-glm-key-000111'; then
    pass "密钥注入正确"
else
    fail "密钥注入错误"
fi
if echo "$OUT" | grep -qE '^(http_proxy|https_proxy)='; then
    fail "direct 路由不应注入代理变量"
else
    pass "direct 路由未注入代理变量"
fi
if echo "$OUT" | grep -q 'ANTHROPIC_MODEL=glm-5.4\[1m\]'; then
    pass "模型名带 [1m] 后缀"
else
    fail "模型名后缀错误: $OUT"
fi

echo "==> 8. 缺失密钥时报错"
# agy-arkc-sub 的密钥没有写进 security.env，应当明确报缺失
OUT="$(PATH="$TMP/fakebin:$PATH" bash -c '. "$HOME/.bashrc"; agy-arkc-sub --version' 2>&1 || true)"
if echo "$OUT" | grep -q 'APIKEY_ARKC_SUB'; then
    pass "缺失密钥时给出明确提示"
else
    fail "缺失密钥提示不明显: $OUT"
fi

echo "==> 9. 宿主环境零污染"
OUT="$(PATH="$TMP/fakebin:$PATH" bash -c '
  . "$HOME/.bashrc"
  before="$ANTHROPIC_BASE_URL"
  claude-glm-sub --version >/dev/null 2>&1
  [ "$before" = "$ANTHROPIC_BASE_URL" ]' 2>&1 && echo yes || echo no)"
[ "$OUT" = "yes" ] && pass "启动后宿主环境未变" || fail "宿主环境被污染"

echo "==> 10. 卸载清理"
python3 "$REPO_ROOT/wizard.py" uninstall >/dev/null 2>&1
if [ -f "$AI_LAUNCHERS_BASHRC_D/claude-glm-sub.sh" ]; then
    fail "卸载后仍残留启动脚本"
else
    pass "卸载后启动脚本已清除"
fi
if grep -q "AI-LAUNCHERS LOADER" "$HOME/.bashrc" 2>/dev/null; then
    fail "卸载后 ~/.bashrc 仍有装载块"
else
    pass "卸载后装载块已移除"
fi

echo
if [ "$FAILS" -eq 0 ]; then
    printf '\033[32m全部通过\033[0m\n'
else
    printf '\033[31m%s 项失败\033[0m\n' "$FAILS"
    exit 1
fi
