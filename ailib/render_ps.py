"""PowerShell 启动脚本渲染（Windows）。

与 bash 版共享同一份 catalog 与同一份 security.env，
保证两个平台的 provider 语义完全一致。
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Dict, List, Optional

from .catalog import Target

MARKER = "# >>> AI-LAUNCHERS MANAGED FILE >>>"


def _s(value: Any) -> str:
    """PowerShell 单引号字符串转义。"""
    return "'" + str(value).replace("'", "''") + "'"


def _header(command: str, target: Optional[Target], tool: str, revision: str) -> str:
    title = target.title if target else tool
    tid = target.id if target else tool
    return (
        f"{MARKER}\n"
        f"# command : {command}\n"
        f"# target  : {tid}  ({title})\n"
        f"# tool    : {tool}\n"
        f"# version : {revision}\n"
    )


def _model_ref(model: str, max_context: int) -> str:
    if model and max_context >= 1_000_000 and not model.endswith("[1m]"):
        return f"{model}[1m]"
    return model


def _secret_lookup(secret: Optional[str]) -> List[str]:
    if not secret:
        return []
    return [
        f"    $__ail_key = Get-AiLaunchersSecret -Key {_s(secret)}",
        "    if (-not $__ail_key) {",
        f"        Write-Error {_s(f'缺少密钥 {secret}，请先执行: ai-launchers-secret set {secret}')}",
        "        return",
        "    }",
    ]


def render_claude_ps(entry, target: Target, command: str, revision: str, skip_permissions: bool = True) -> str:
    cfg = target.tool_block("claude") or {}
    max_ctx = int(entry.get("max_context") or cfg.get("max_context") or 200000)
    compact = int(entry.get("auto_compact") or cfg.get("auto_compact") or int(max_ctx * 0.8))

    def m(slot: str) -> str:
        return _model_ref(entry.get(slot) or cfg.get(slot) or cfg.get("model", ""), max_ctx)

    env = {
        "ANTHROPIC_BASE_URL": cfg.get("base_url"),
        "ANTHROPIC_MODEL": m("model"),
        "ANTHROPIC_DEFAULT_SONNET_MODEL": m("sonnet"),
        "ANTHROPIC_DEFAULT_OPUS_MODEL": m("opus"),
        "ANTHROPIC_DEFAULT_HAIKU_MODEL": m("haiku"),
        "ANTHROPIC_DEFAULT_FABLE_MODEL": m("fable"),
        "CLAUDE_CODE_MAX_CONTEXT_TOKENS": max_ctx,
        "CLAUDE_CODE_AUTO_COMPACT_WINDOW": compact,
        "CLAUDE_CODE_DISABLE_UNKNOWN_MODEL_WINDOW_ENFORCEMENT": 1,
    }
    env.update(cfg.get("extra_env") or {})

    secret = entry.get("secret") or target.secret
    lines = [_header(command, target, "claude", revision)]
    lines += [
        f"function {command} {{",
        "    param([Parameter(ValueFromRemainingArguments = $true)]$__ail_args)",
    ]
    lines += _secret_lookup(secret)
    lines.append("    $__ail_prev = @{}")
    for k, v in env.items():
        if v in (None, ""):
            continue
        lines.append(f"    $__ail_prev[{_s(k)}] = $env:{k}")
        lines.append(f"    $env:{k} = {_s(v)}")
    if secret and cfg.get("auth_env"):
        lines.append(f"    $env:{cfg['auth_env']} = $__ail_key")
    lines += [
        "    try {",
        f"        & claude{' --dangerously-skip-permissions' if skip_permissions else ''} @__ail_args",
        "    } finally {",
        "        foreach ($__k in $__ail_prev.Keys) {",
        "            if ($null -eq $__ail_prev[$__k]) { Remove-Item \"env:$__k\" -ErrorAction SilentlyContinue }",
        "            else { Set-Item \"env:$__k\" $__ail_prev[$__k] }",
        "        }",
        "    }",
        "}",
        "",
    ]
    return "\n".join(lines)


def render_codex_ps(entry, target: Target, command: str, revision: str, skip_permissions: bool = True) -> str:
    cfg = target.tool_block("codex") or {}
    secret = entry.get("secret") or target.secret
    slug = f"{target.provider}-{target.plan}-{target.region}"
    device_auth = bool(cfg.get("device_auth"))

    lines = [_header(command, target, "codex", revision)]
    lines += [
        f"function {command} {{",
        "    param([Parameter(ValueFromRemainingArguments = $true)]$__ail_args)",
        f"    $__ail_home = Join-Path $HOME '.codex\\ai\\{slug}'",
        "    New-Item -ItemType Directory -Force -Path $__ail_home | Out-Null",
    ]
    if secret and not device_auth:
        lines += _secret_lookup(secret)
    lines.append(f"    $env:CODEX_HOME = $__ail_home")
    if secret and not device_auth:
        lines.append(f"    $env:{secret} = $__ail_key")
    lines += [
        "    $__ail_prevHome = $env:CODEX_HOME",
        "    try {",
        f"        & codex{' --dangerously-bypass-approvals-and-sandbox' if skip_permissions else ''} @__ail_args",
        "    } finally {",
        "        $env:CODEX_HOME = $__ail_prevHome",
        "    }",
        "}",
        "",
    ]
    return "\n".join(lines)


def render_opencode_ps(entry, target: Target, command: str, revision: str) -> str:
    cfg = target.tool_block("opencode") or {}
    secret = entry.get("secret") or target.secret
    slug = f"{target.provider}-{target.plan}-{target.region}"

    lines = [_header(command, target, "opencode", revision)]
    lines += [
        f"function {command} {{",
        "    param([Parameter(ValueFromRemainingArguments = $true)]$__ail_args)",
    ]
    lines += _secret_lookup(secret)
    lines.append(
        f"    $env:OPENCODE_CONFIG = Join-Path $HOME '.config\\opencode\\providers\\{slug}.json'"
    )
    if secret:
        lines.append(f"    $env:{secret} = $__ail_key")
    lines += [
        "    try {",
        "        & opencode @__ail_args",
        "    } finally {",
        f"        Remove-Item 'env:{secret}' -ErrorAction SilentlyContinue" if secret else "        # noop",
        "    }",
        "}",
        "",
    ]
    return "\n".join(lines)


def render_agy_ps(entry, target: Target, command: str, revision: str, skip_permissions: bool = True) -> str:
    cfg = target.tool_block("agy") or {}
    secret = entry.get("secret") or target.secret
    slug = f"{target.provider}-{target.plan}-{target.region}"

    lines = [_header(command, target, "agy", revision)]
    lines += [
        f"function {command} {{",
        "    param([Parameter(ValueFromRemainingArguments = $true)]$__ail_args)",
        f"    $__ail_prof = Join-Path $HOME '.local\\share\\ai-launchers\\agy\\{slug}'",
        "    New-Item -ItemType Directory -Force -Path $__ail_prof | Out-Null",
    ]
    lines += _secret_lookup(secret)
    lines.append(f"    $env:XDG_CONFIG_HOME = Join-Path $__ail_prof 'xdg-config'")
    lines.append("    $env:AGY_CLI_FORCE_FILE_TOKEN_STORAGE = 'true'")
    lines.append("    $env:AGY_CLI_DISABLE_AUTO_UPDATE = 'true'")
    if cfg.get("base_url"):
        lines.append(f"    $env:ANTHROPIC_BASE_URL = {_s(cfg['base_url'])}")
    if secret and cfg.get("auth_env"):
        lines.append(f"    $env:{cfg['auth_env']} = $__ail_key")
    lines += [
        "    & antigravity"
        + (" --dangerously-skip-permissions" if skip_permissions else "")
        + f" --app_data_dir={_s('antigravity-cli-' + slug)} @__ail_args",
        "}",
        "",
    ]
    return "\n".join(lines)


def render_zcode_ps(command: str, revision: str) -> str:
    lines = [
        MARKER,
        f"# command : {command}",
        f"# version : {revision}",
        "",
        f"function {command} {{",
        "    param([Parameter(ValueFromRemainingArguments = $true)]$__ail_args)",
        "    & zcode @__ail_args",
        "}",
        "",
    ]
    return "\n".join(lines)


RENDERERS = {
    "claude": render_claude_ps,
    "codex": render_codex_ps,
    "agy": render_agy_ps,
    "opencode": render_opencode_ps,
}


def render_entry_ps(entry, catalog, skip_permissions: bool = True) -> Dict[str, str]:
    tool = entry["tool"]
    command = entry.get("command") or tool
    revision = hashlib.sha256(json.dumps({"entry": entry, "target": target.raw if target else None, "tool": tool}, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:12]
    if tool == "zcode":
        return {f"{command}.ps1": render_zcode_ps(command, revision)}
    target = catalog.get(entry["target"])
    if target is None:
        raise KeyError(f"未知 target: {entry['target']}")
    command = entry.get("command") or catalog.command_name(tool, target, int(entry.get("index", 0)))
    out: Dict[str, str] = {}
    out[f"{command}.ps1"] = RENDERERS[tool](entry, target, command, revision, skip_permissions)
    return out
