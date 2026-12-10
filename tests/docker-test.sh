#!/usr/bin/env bash
# ==============================================================================
# tests/docker-test.sh - 在干净的容器里跑完整安装流程（非交互）
# ==============================================================================
set -euo pipefail

REPO_ROOT="$(cd -P -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
IMAGE="${AI_LAUNCHERS_TEST_IMAGE:-ai-launchers-test:local}"
WORKDIR=/work

# 预构建带 git/jq/curl 的测试镜像，避免每次都跑 apt
if ! docker image inspect "$IMAGE" >/dev/null 2>&1; then
    echo "==> 构建测试镜像: $IMAGE"
    docker build -q --network host -t "$IMAGE" - <<'DOCKERFILE' >/dev/null
FROM python:3.12-slim
RUN apt-get update -qq && apt-get install -y -qq git jq curl >/dev/null && rm -rf /var/lib/apt/lists/*
DOCKERFILE
fi
echo "==> 镜像: $IMAGE"

echo "==> 容器内执行安装与自检"
docker run --rm --network host -v "$REPO_ROOT:/work:ro" -w "$WORKDIR" "$IMAGE" bash -o pipefail -c '
set -e
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq git jq curl >/dev/null

export HOME=/root/ail-home
mkdir -p "$HOME/.config/ai-launchers"

echo "--- 环境 ---"
python3 -V; bash --version | head -1; git --version

echo
echo "--- 1) 播种配置（非交互安装的前置）---"
cat > "$HOME/.config/ai-launchers/config.json" <<JSON
{
  "version": 1,
  "proxy": "http://127.0.0.1:65210",
  "no_proxy": "localhost,127.0.0.1,::1",
  "skip_permissions": true,
  "opencode_secret_mode": "literal",
  "targets": [
    {"tool":"claude","target":"glm-sub-cn","command":"claude-glm-sub","index":0,"proxy":"direct","secret":"APIKEY_GLM_SUB","model":"glm-5.4","max_context":1000000,"auto_compact":512000},
    {"tool":"codex","target":"kimi-sub-cn","command":"codex-kimi-sub-cn","index":0,"proxy":"direct","secret":"APIKEY_KIMI_SUB_CN"},
    {"tool":"opencode","target":"stepfun-sub-cn","command":"opencode-stepfun-sub-cn","index":0,"proxy":"direct","secret":"APIKEY_STEPFUN_SUB_CN"},
    {"tool":"zcode","target":"glm-sub-cn","command":"zcode","index":0,"proxy":"proxy","secret":"APIKEY_GLM_SUB"}
  ]
}
JSON
printf "APIKEY_GLM_SUB=dummy\nAPIKEY_KIMI_SUB_CN=dummy\nAPIKEY_STEPFUN_SUB_CN=dummy\n" > "$HOME/.config/ai-launchers/security.env"
chmod 600 "$HOME/.config/ai-launchers/security.env"

echo
echo "--- 2) install.sh --apply（非交互安装）---"
timeout 180 ./install.sh --repo file:///work --apply

echo
echo "--- 3) 安装产物 ---"
echo "[repo]"; ls -1 "$HOME/.local/share/ai-launchers/repo"
echo "[bashrc.d]"; ls -1 "$HOME/.bashrc.d"
echo "[loader block]"; grep -c "AI-LAUNCHERS LOADER" "$HOME/.bashrc"

echo
echo "--- 4) 向导 list（前 6 行）---"
timeout 60 python3 "$HOME/.local/share/ai-launchers/repo/wizard.py" list | head -8

echo
echo "--- 5) opencode / zcode 整合结果 ---"
python3 - <<PY2
import json
d = json.load(open("$HOME/.config/opencode/opencode.json"))
p = d["providers"]["Stepfun-StepPlan(CN)"]
print("provider   :", p["name"])
print("baseURL    :", p["settings"]["baseURL"])
print("apiKey     :", p["settings"]["apiKey"])
assert p["settings"]["apiKey"] == "dummy", "literal 模式应写入密钥明文"
print("models     :", list(p["models"])[:3])
print("已排序     :", list(d["providers"]) == sorted(d["providers"], key=lambda s: (s.lower(), s)))
print("literal 模式: OK")
PY2
python3 - <<PY2
import json
d = json.load(open("$HOME/.zcode/v2/provider_config.json"))
rules = d["config"]["providerConfigRules"]["providerRules"]
r = rules[0]
print("providerId :", r["providerId"])
print("providerName:", r["providerName"])
print("baseUrl    :", r["config"]["api"]["baseUrl"])
print("apiType    :", r["config"]["api"]["type"])
print("models     :", r["config"]["personalModelIds"][:3])
print("modelRules :", len(d["config"]["modelConfigRules"]["providerModelRules"]))
PY2

echo
echo "--- 6) 幂等：再跑一次 apply 不应有文件变更 ---"
OUT="$(timeout 60 python3 "$HOME/.local/share/ai-launchers/repo/wizard.py" apply 2>&1)"
if echo "$OUT" | grep -qE "^[[:space:]]+[~+-] "; then
    echo "$OUT" | grep -E "^[[:space:]]+[~+-] "
    echo "!! 出现文件变更"
    exit 1
else
    echo "OK 无变更"
fi

echo
echo "--- 7) 装载与函数定义 ---"
bash -c ". $HOME/.bashrc; declare -F | grep -cE \"(claude-glm-sub|codex-kimi|opencode-stepfun|zcode)\""

echo
echo "--- 8) 生成脚本语法检查 ---"
for f in "$HOME/.bashrc.d"/*.sh; do bash -n "$f"; done
echo "OK"

echo
echo "--- 9) 自检脚本 ---"
rm -rf /tmp/repo && cp -R /work /tmp/repo && cd /tmp/repo && bash tests/smoke.sh | tail -3

echo
echo "--- 10) 卸载 ---"
timeout 60 python3 "$HOME/.local/share/ai-launchers/repo/wizard.py" uninstall
echo "[bashrc.d 残留]"; ls -1 "$HOME/.bashrc.d" 2>/dev/null || echo "(已清空)"
grep -c "AI-LAUNCHERS LOADER" "$HOME/.bashrc" || echo "OK 装载块已移除"
'

echo
echo "==> 容器测试通过"
