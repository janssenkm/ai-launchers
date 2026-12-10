"""把 provider 整合进宿主应用的现有配置文件。

opencode 与 zcode **不做目录隔离**——它们各自只有一份全局配置，
按 provider 拆目录反而会让用户失去宿主里已有的 provider 与登录态。
这里的做法是：把我们的 provider 以幂等方式合并进宿主配置，
只增改我们自己的条目，绝不删除用户的其它条目。

安全约束：
    * 合并前先备份（带时间戳）
    * 写入后权限收敛为 0600
    * 只操作我们自己的 provider 条目
"""

from __future__ import annotations

import json
import os
import shutil
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .catalog import Target


def _backup(path: Path) -> Optional[Path]:
    if not path.is_file():
        return None
    stamp = time.strftime("%Y%m%d_%H%M%S")
    dest = path.with_name(f"{path.name}.bak.{stamp}")
    shutil.copy2(path, dest)
    return dest


def _write_json(path: Path, data: Dict[str, Any], mode: int = 0o600) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    os.chmod(tmp, mode)
    os.replace(tmp, path)
    os.chmod(path, mode)


def _load(path: Path) -> Dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


# ==============================================================================
# OpenCode
# ==============================================================================

def opencode_provider_name(entry: Dict[str, Any], target: Target) -> str:
    """opencode 里的 provider 显示名。

    同一个 provider 配多把 Key 时（claude-glm-sub / claude-glm-sub-1），
    用序号区分，保证键唯一。
    """
    index = int(entry.get("index", 0) or 0)
    return target.provider_name if index == 0 else f"{target.provider_name}-{index}"


#: opencode 输出 token 上限的安全值（超过会被部分网关拒绝，如 GLM 上限 131072）
OPENCODE_OUTPUT_CAP = 65536


def _output_limit(model: Dict[str, Any]) -> int:
    ctx = int(model.get("context") or 0)
    explicit = int(model.get("output") or 0)
    if explicit:
        return explicit
    return min(ctx // 4, OPENCODE_OUTPUT_CAP) if ctx else 32768


def opencode_provider_fragment(
    entry: Dict[str, Any],
    target: Target,
    secret: Optional[str],
    api_key: Optional[str] = None,
    secret_mode: str = "literal",
) -> Tuple[str, Dict[str, Any]]:
    """构造 opencode 的 provider 条目。返回 (provider 键, 条目)。

    secret_mode:
        literal -> 明文写入 api_key（与该配置文件里既有的 provider 一致）
        env    -> 写 {env:VAR} 占位，密钥由启动脚本在运行时注入
    """
    cfg = target.tool_block("opencode") or {}
    name = opencode_provider_name(entry, target)

    models: Dict[str, Any] = {}
    for m in target.models:
        mid = m["id"]
        ctx = int(m.get("context") or 0)
        models[mid] = {
            "modelID": mid,
            "name": mid,
            "limit": {"context": ctx, "output": _output_limit(m)},
            "capabilities": {"tools": True, "input": ["text"], "output": ["text"]},
        }

    provider: Dict[str, Any] = {
        "name": name,
        "package": cfg.get("package", "@opencode/ai/providers/anthropic-compatible"),
        "settings": {"baseURL": cfg.get("base_url")},
    }
    if secret_mode == "env" and secret:
        provider["settings"]["apiKey"] = "{env:" + secret + "}"
    elif api_key:
        provider["settings"]["apiKey"] = api_key
    elif secret:
        provider["settings"]["apiKey"] = "{env:" + secret + "}"
    if models:
        provider["models"] = models
    return name, provider


def merge_opencode(
    path: Path,
    fragments: List[Tuple[str, Dict[str, Any]]],
) -> Tuple[bool, str]:
    """把 provider 合并进 opencode 的全局配置。返回 (是否变更, 说明)。"""
    data = _load(path)
    providers = data.get("providers")
    if not isinstance(providers, dict):
        providers = {}

    changed = False
    for name, provider in fragments:
        # 同名条目视为重复：直接替换，不留第二份
        if providers.get(name) != provider:
            providers[name] = provider
            changed = True

    # 按名字排序
    ordered = {k: providers[k] for k in sorted(providers, key=lambda s: (s.lower(), s))}
    if list(ordered) != list(providers):
        changed = True
    providers = ordered

    if not changed:
        return False, f"opencode 配置无需变更: {path}"

    data["providers"] = providers
    data.setdefault("$schema", "https://opencode.ai/config.json")
    backup = _backup(path)
    _write_json(path, data, 0o600)
    msg = f"已整合 {len(fragments)} 个 provider 到 {path}"
    if backup:
        msg += f"（原文件备份: {backup}）"
    return True, msg


# ==============================================================================
# ZCode
# ==============================================================================

ZCODE_API_TYPES = {
    "anthropic": "anthropic-messages",
    "openai": "openai-responses",
}


def zcode_provider_fragment(
    entry: Dict[str, Any],
    target: Target,
    api_key: Optional[str],
) -> Tuple[str, Dict[str, Any], List[Dict[str, Any]]]:
    """构造 ZCode 的 provider 规则。返回 (providerId, providerRule, modelRules)。"""
    cfg = target.tool_block("claude") or target.tool_block("opencode") or {}
    base_url = cfg.get("base_url") or (target.tool_block("opencode") or {}).get("base_url")
    api_type = ZCODE_API_TYPES["anthropic"]

    model_ids: List[str] = []
    for m in target.models:
        mid = m["id"]
        if mid not in model_ids:
            model_ids.append(mid)

    provider_id = f"ai-launchers-{target.provider}-{target.plan}-{target.region}"
    rule: Dict[str, Any] = {
        "providerId": provider_id,
        "providerName": target.provider_name,
        "config": {
            "group": "standard-personal",
            "access": {"type": "api-key", "apiKey": api_key or ""},
            "api": {"type": api_type, "baseUrl": base_url},
            "personalModelIds": model_ids,
            "modelOrder": list(model_ids),
        },
    }

    model_rules: List[Dict[str, Any]] = []
    for m in target.models:
        ctx = int(m.get("context") or 0)
        model_rules.append(
            {
                "modelId": m["id"],
                "providerId": provider_id,
                "config": {
                    "enabled": True,
                    "properties": {
                        "contextWindow": ctx,
                        "inputFormat": {"supportsImage": False, "supportsVideo": False},
                    },
                    "optionSpecs": {"maxOutputTokens": {"max": ctx // 4 if ctx else 32768}},
                },
            }
        )
    return provider_id, rule, model_rules


def merge_zcode(
    path: Path,
    fragments: List[Tuple[str, Dict[str, Any], List[Dict[str, Any]]]],
) -> Tuple[bool, str]:
    """把 provider 规则合并进 ZCode 的 provider_config.json。"""
    data = _load(path)
    config = data.get("config")
    if not isinstance(config, dict):
        config = {}

    pcr = config.get("providerConfigRules")
    if not isinstance(pcr, dict):
        pcr = {}
    rules = pcr.get("providerRules")
    if not isinstance(rules, list):
        rules = []

    mcr = config.get("modelConfigRules")
    if not isinstance(mcr, dict):
        mcr = {}
    model_rules = mcr.get("providerModelRules")
    if not isinstance(model_rules, list):
        model_rules = []

    order = config.get("providerOrder")
    if not isinstance(order, list):
        order = []

    changed = False
    for provider_id, rule, rules_for_provider in fragments:
        idx = next((i for i, r in enumerate(rules) if isinstance(r, dict) and r.get("providerId") == provider_id), -1)
        if idx < 0:
            rules.append(rule)
            changed = True
        elif rules[idx] != rule:
            rules[idx] = rule
            changed = True
        else:
            for r in rules_for_provider:
                if not any(
                    isinstance(ex, dict)
                    and ex.get("modelId") == r["modelId"]
                    and ex.get("providerId") == r["providerId"]
                    for ex in model_rules
                ):
                    model_rules.append(r)
                    changed = True

        if provider_id not in order:
            order.append(provider_id)
            changed = True

    # providerOrder 按显示名排序
    names = {r.get("providerId"): r.get("providerName", "") for r in rules if isinstance(r, dict)}
    ordered_order = sorted(order, key=lambda pid: (str(names.get(pid, pid)).lower(), pid))
    if ordered_order != order:
        order = ordered_order
        changed = True

    if not changed:
        return False, f"ZCode 配置无需变更: {path}"

    pcr["providerRules"] = rules
    mcr["providerModelRules"] = model_rules
    mcr.setdefault("manualProviderModelRules", [])
    config["providerConfigRules"] = pcr
    config["modelConfigRules"] = mcr
    config["providerOrder"] = order
    data["config"] = config
    data.setdefault("schemaVersion", 1)

    backup = _backup(path)
    _write_json(path, data, 0o600)
    msg = f"已整合 {len(fragments)} 个 provider 到 {path}"
    if backup:
        msg += f"（原文件备份: {backup}）"
    return True, msg
