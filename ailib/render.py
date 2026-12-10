"""启动脚本 / codex config.toml / opencode.json 渲染。

生成的每一个 .sh 都是**自包含**的：它只依赖运行时底座 `ai-launchers.sh`
提供的 `_ail_secret` / `_ail_run` / `_ail_resolve` 三个原语，其余全部内联。
这样即使单个文件被单独 source，也不会因为加载顺序而出错。
"""

from __future__ import annotations

import hashlib
import json
import os
import shlex
from typing import Any, Dict, List, Optional

from .catalog import Catalog, Target

MARKER = "# >>> AI-LAUNCHERS MANAGED FILE >>>"

HEADER = """{marker}
# command : {command}
# target  : {target_id}  ({title})
# tool    : {tool}
# version : {revision}
# 本文件由 ai-launchers 向导生成，请勿手工修改；重新运行向导即可覆盖。
"""


def _q(value: Any) -> str:
    return shlex.quote(str(value))


def revision_of(entry: Dict[str, Any], target: Optional[Target], tool: str) -> str:
    """由配置内容派生的稳定版本号。

    刻意不使用墙钟时间戳：那样每次生成都会产生字节差异，
    幂等更新会被误判成"内容变更"。
    """
    payload = json.dumps(
        {"entry": entry, "target": target.raw if target else None, "tool": tool},
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:12]


def _header(command: str, target: Target, tool: str, revision: str) -> str:
    return HEADER.format(
        marker=MARKER,
        command=command,
        target_id=target.id,
        title=target.title,
        tool=tool,
        revision=revision,
    )


def _model_ref(model: str, max_context: int) -> str:
    if model and max_context >= 1_000_000 and not model.endswith("[1m]"):
        return f"{model}[1m]"
    return model


#: 内联自举：即使函数被 export 到另一个 shell，或被 `bash -c` 直接调用，
#: 也能自行加载运行时底座，不依赖 .bashrc 的加载顺序。
BOOTSTRAP = [
    '    if ! declare -F _ail_secret >/dev/null 2>&1; then',
    '        _ail_dir="${AI_LAUNCHERS_BASHRC_D:-$HOME/.bashrc.d}"',
    '        [ -r "$_ail_dir/ai-launchers.sh" ] && . "$_ail_dir/ai-launchers.sh"',
    '    fi',
]


def _secret_block(secret: Optional[str], command: str) -> List[str]:
    """生成读取密钥 + 缺失时报错的代码。"""
    if not secret:
        return []
    return [
        f'    _k="$(_ail_secret {_q(secret)})"',
        '    if [ -z "$_k" ]; then',
        f'        printf \'[ERROR] 缺少密钥 %s，请先执行: ai-secret set %s\\n\' {_q(secret)} {_q(secret)} >&2',
        "        return 1",
        "    fi",
        "",
    ]


def _export(pairs: Dict[str, Any], indent: str = "        ") -> List[str]:
    return [f'{indent}export {k}={_q(v)}' for k, v in pairs.items() if v not in (None, "")]


def _toml_str(value: Any) -> str:
    """TOML 字符串必须显式加引号（shlex 的引号规则不适用于 TOML）。"""
    text = str(value)
    text = text.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{text}"'


# ==============================================================================
# Claude Code
# ==============================================================================

def render_claude(
    entry: Dict[str, Any],
    target: Target,
    command: str,
    revision: str,
    skip_permissions: bool = True,
) -> str:
    cfg = target.tool_block("claude") or {}
    max_ctx = int(entry.get("max_context") or cfg.get("max_context") or 200000)
    compact = int(entry.get("auto_compact") or cfg.get("auto_compact") or int(max_ctx * 0.8))

    def m(slot: str) -> str:
        return _model_ref(entry.get(slot) or cfg.get(slot) or cfg.get("model", ""), max_ctx)

    env: Dict[str, Any] = {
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

    auth_env = cfg.get("auth_env")
    lines: List[str] = [_header(command, target, "claude", revision)]
    lines += [
        "#!/usr/bin/env bash",
        "",
        f"{command}() {{",
        *BOOTSTRAP,
    ]
    lines += _secret_block(entry.get("secret") or target.secret, command)
    lines += [
        "    (",
        "        unset ANTHROPIC_AUTH_TOKEN ANTHROPIC_API_KEY ANTHROPIC_BASE_URL",
    ]
    lines += _export(env)
    if auth_env and entry.get("secret") or target.secret:
        lines.append(f'        export {auth_env}="$_k"')
    lines += [
        '        _bin="$(_ail_resolve claude)"',
        '        if [ -z "$_bin" ]; then',
        '            printf \'[ERROR] 未找到 claude 运行包，请先安装 Claude Code\\n\' >&2',
        "            exit 127",
        "        fi",
    ]
    extra = " --dangerously-skip-permissions" if skip_permissions else ""
    lines.append(f'        _ail_run {_q(entry.get("proxy", target.proxy_default))} "$_bin"{extra} "$@"')
    lines += ["    )", "}", ""]
    return "\n".join(lines)


# ==============================================================================
# Codex CLI
# ==============================================================================

def render_codex(
    entry: Dict[str, Any],
    target: Target,
    command: str,
    revision: str,
    skip_permissions: bool = True,
) -> str:
    cfg = target.tool_block("codex") or {}
    secret = entry.get("secret") or target.secret
    slug = f"{target.provider}-{target.plan}-{target.region}"
    device_auth = bool(cfg.get("device_auth"))

    lines: List[str] = [_header(command, target, "codex", revision)]
    home_expr = cfg.get("home") or '$HOME/.codex/ai/%s' % slug
    lines += [
        "#!/usr/bin/env bash",
        "",
        f"{command}() {{",
        *BOOTSTRAP,
        f'    _home="{home_expr}"',
        '    mkdir -p "$_home"',
    ]
    if secret and not device_auth:
        lines += _secret_block(secret, command)
    lines += [
        "    (",
        '        export CODEX_HOME="$_home"',
    ]
    if secret and not device_auth:
        lines.append(f'        export {secret}="$_k"')
    lines += [
        '        _bin="$(_ail_resolve codex)"',
        '        if [ -z "$_bin" ]; then',
        '            printf \'[ERROR] 未找到 codex 运行包，请先安装 Codex CLI\\n\' >&2',
        "            exit 127",
        "        fi",
    ]
    extra = " --dangerously-bypass-approvals-and-sandbox" if skip_permissions else ""
    route = entry.get("proxy", target.proxy_default)
    if device_auth:
        # 设备授权没有 API Key，模型只能通过命令行指定；
        # 同时不写 config.toml，避免覆盖用户已有工作区里的 MCP / 项目信任配置。
        model = entry.get("model") or cfg.get("model")
        if model:
            extra += f" --model {_q(model)}"
        lines += [
            '        if [ ! -f "$_home/auth.json" ]; then',
            '            printf \'[提示] 首次使用需要设备授权登录，正在执行: codex login --device-auth\\n\' >&2',
            '            _ail_run %s "$_bin" login --device-auth' % _q(route),
            "        fi",
        ]
    lines.append(f'        _ail_run {_q(route)} "$_bin"{extra} "$@"')
    lines += ["    )", "}", ""]
    return "\n".join(lines)


def _expand_home(path: str) -> str:
    """把 $HOME / ~ 展开成真实路径。"""
    real = os.path.expanduser("~")
    if path.startswith("$HOME"):
        path = real + path[len("$HOME") :]
    return os.path.expanduser(path)


def codex_home_path(entry: Dict[str, Any], target: Target) -> str:
    """CODEX_HOME 的绝对路径（config.toml 里不能写 $HOME）。"""
    cfg = target.tool_block("codex") or {}
    home = cfg.get("home")
    if not home:
        slug = f"{target.provider}-{target.plan}-{target.region}"
        home = f"$HOME/.codex/ai/{slug}"
    return _expand_home(home)


def render_codex_models_json(entry: Dict[str, Any], target: Target) -> str:
    """生成 Codex 的模型目录 (model_catalog_json)。

    Codex 只认识自家模型目录里的 slug；第三方模型不在目录里时，
    会退回 fallback 元数据（上下文窗口、输出上限都是猜的）。
    这里为 provider 的模型补一份目录，让 Codex 拿到正确的窗口信息。
    """
    slug = f"{target.provider}-{target.plan}-{target.region}"
    models = []
    for m in target.models:
        ctx = int(m.get("context") or 0)
        if ctx <= 0:
            continue
        models.append(
            {
                "slug": m["id"],
                "display_name": m["id"],
                "description": f"{target.provider_name} {m['id']}",
                "default_reasoning_level": "medium",
                "supported_reasoning_levels": [
                    {"effort": "low", "description": "Low"},
                    {"effort": "medium", "description": "Medium"},
                    {"effort": "high", "description": "High"},
                ],
                "shell_type": "unified_exec",
                "visibility": "list",
                "supported_in_api": True,
                "priority": 1,
                "context_window": ctx,
                "max_context_window": ctx,
                "effective_context_window_percent": 95,
                "max_output_tokens": min(ctx // 4, 131072),
                "input_modalities": ["text"],
                "support_verbosity": True,
                "default_verbosity": "low",
                "truncation_policy": {"mode": "tokens", "limit": 10000},
                "apply_patch_tool_type": "freeform",
                "web_search_tool_type": "text_and_image",
                "tool_mode": "code_mode_only",
                "default_reasoning_summary": "none",
                "use_responses_lite": False,
                "supports_reasoning_effort_updates": True,
                "supports_search_tool": False,
                "supports_experimental_context": False,
                "supports_image_detail_original": False,
                "node_repl_auto_review_required": False,
                "node_repl_disabled": True,
                "multi_agent_reasoning_effort": "high",
                "multi_agent_version": "v2",
                "include_skills_usage_instructions": False,
                "include_plugin_usage_instructions": False,
                "include_apps_usage_instructions": False,
                "availability_nux": None,
                "upgrade": None,
                "available_access_programs": {
                    "cyber": ["standard"],
                    "daybreak_availability": "unavailable_for_model",
                },
                "additional_speed_tiers": [],
                "service_tiers": [],
                "comp_hash": "",
                "experimental_supported_tools": [],
                "base_instructions": (
                    "You are a coding agent. Follow the user instructions and use the "
                    "available tools to complete the task."
                ),
            }
        )
    return json.dumps({"models": models}, ensure_ascii=False, indent=2) + "\n"


def render_codex_toml(entry: Dict[str, Any], target: Target) -> str:
    """生成 ~/.codex/ai/<slug>/config.toml。"""
    cfg = target.tool_block("codex") or {}
    secret = entry.get("secret") or target.secret
    slug = f"{target.provider}-{target.plan}-{target.region}"
    model = entry.get("model") or cfg.get("model")
    window = int(entry.get("max_context") or cfg.get("model_context_window") or 200000)

    lines = [
        "# 由 ai-launchers 向导生成，请勿手工修改。",
        f"# target: {target.id} ({target.title})",
        "",
    ]
    if model:
        lines.append(f"model = {_toml_str(model)}")
    lines.append("model_reasoning_effort = \"medium\"")
    if window:
        lines.append(f"model_context_window = {window}")
    catalog_path = f"{codex_home_path(entry, target)}/models.json"
    lines.append(f"model_catalog_json = {_toml_str(catalog_path)}")
    base_url = cfg.get("base_url")
    if base_url and secret:
        lines.append(f"model_provider = {_toml_str(slug)}")
        lines.append("")
        lines.append(f"[model_providers.{slug}]")
        lines.append(f"name = {_toml_str(target.title)}")
        lines.append(f"base_url = {_toml_str(base_url)}")
        lines.append(f"env_key = {_toml_str(secret)}")
        lines.append(f"wire_api = {_toml_str(cfg.get('wire_api', 'responses'))}")
        if cfg.get("requires_openai_auth"):
            lines.append("requires_openai_auth = true")
        else:
            lines.append("requires_openai_auth = false")
    lines.append("")
    return "\n".join(lines)


# ==============================================================================
# Antigravity CLI (agy)
# ==============================================================================

def render_agy(
    entry: Dict[str, Any],
    target: Target,
    command: str,
    revision: str,
    skip_permissions: bool = True,
) -> str:
    cfg = target.tool_block("agy") or {}
    secret = entry.get("secret") or target.secret
    slug = f"{target.provider}-{target.plan}-{target.region}"

    lines: List[str] = [_header(command, target, "agy", revision)]
    lines += [
        "#!/usr/bin/env bash",
        "",
        f"{command}() {{",
        *BOOTSTRAP,
        '    _prof="$HOME/.local/share/ai-launchers/agy/%s"' % slug,
        '    mkdir -p "$_prof"',
    ]
    if secret:
        lines += _secret_block(secret, command)
    lines += [
        "    (",
        '        export XDG_CONFIG_HOME="$_prof/xdg-config"',
        "        export AGY_CLI_FORCE_FILE_TOKEN_STORAGE=true",
        "        export AGY_CLI_DISABLE_AUTO_UPDATE=true",
    ]
    if cfg.get("base_url"):
        lines.append(f'        export ANTHROPIC_BASE_URL={_q(cfg["base_url"])}')
    if secret and cfg.get("auth_env"):
        lines.append(f'        export {cfg["auth_env"]}="$_k"')
    lines += [
        '        _ail_sync_xdg_config "$XDG_CONFIG_HOME"',
        '        _bin="$(_ail_resolve agy)"',
        '        if [ -z "$_bin" ]; then',
        '            printf \'[ERROR] 未找到 antigravity 运行包\\n\' >&2',
        "            exit 127",
        "        fi",
    ]
    extra = " --dangerously-skip-permissions" if skip_permissions else ""
    lines.append(
        f'        _ail_run {_q(entry.get("proxy", target.proxy_default))} "$_bin"{extra} '
        f'--app_data_dir={_q("antigravity-cli-" + slug)} "$@"'
    )
    lines += ["    )", "}", ""]
    return "\n".join(lines)


# ==============================================================================
# OpenCode
# ==============================================================================

def render_opencode(
    entry: Dict[str, Any],
    target: Target,
    command: str,
    revision: str,
    skip_permissions: bool = True,
    standalone: bool = False,
) -> str:
    """OpenCode 不做目录隔离：provider 整合进宿主的全局配置，命令只负责选定模型。"""
    secret = entry.get("secret") or target.secret
    # 必须与 merge.opencode_provider_name 保持一致：同一 provider 配多把 Key 时用序号区分
    index = int(entry.get("index", 0) or 0)
    provider_name = target.provider_name if index == 0 else f"{target.provider_name}-{index}"
    model = entry.get("model") or (target.models[0]["id"] if target.models else None)

    lines: List[str] = [_header(command, target, "opencode", revision)]
    lines += [
        "#!/usr/bin/env bash",
        "",
        f"{command}() {{",
        *BOOTSTRAP,
    ]
    lines += _secret_block(secret, command)
    lines += [
        "    (",
    ]
    if secret:
        lines.append(f'        export {secret}="$_k"')
    lines += [
        '        _bin="$(_ail_resolve opencode)"',
        '        if [ -z "$_bin" ]; then',
        '            printf \'[ERROR] 未找到 opencode 运行包\\n\' >&2',
        "            exit 127",
        "        fi",
    ]
    model_ref = f"{provider_name}/{model}" if model else ""
    # 密钥用 {env:} 占位时，共享后台服务拿不到环境变量，必须起独立实例
    lines.append(
        f'        _ail_opencode_run {_q(entry.get("proxy", target.proxy_default))} "$_bin" '
        f'{_q(model_ref)} {"1" if standalone else "0"} "$@"'
    )
    lines += ["    )", "}", ""]
    return "\n".join(lines)


def render_opencode_bare(
    entries: List[Dict[str, Any]],
    targets: Dict[str, Target],
    revision: str,
    standalone: bool = False,
) -> str:
    """裸 opencode 入口：把本项目所有 provider 的密钥注入环境后启动。

    opencode 的 provider 配置用 `{env:VAR}` 占位，密钥在运行时注入。
    裸入口一次性注入全部 provider 的密钥，使得在 opencode TUI 里也能
    直接切换到任何已整合的 provider。
    """
    lines = [
        MARKER,
        "# command : opencode",
        "# target  : (裸入口，注入全部已整合 provider 的密钥)",
        f"# version : {revision}",
        "",
        "#!/usr/bin/env bash",
        "",
        "opencode() {",
        *BOOTSTRAP,
    ]
    for entry in entries:
        target = targets.get(entry["target"])
        if target is None:
            continue
        secret = entry.get("secret") or target.secret
        if not secret:
            continue
        lines.append(f'    _k="$(_ail_secret {_q(secret)})"')
        lines.append('    if [ -n "$_k" ]; then')
        lines.append(f'        export {secret}="$_k"')
        lines.append("    fi")
    lines += [
        '    _bin="$(_ail_resolve opencode)"',
        '    if [ -z "$_bin" ]; then',
        '        printf \'[ERROR] 未找到 opencode 运行包\\n\' >&2',
        "        return 1",
        "    fi",
        f'    _ail_opencode_run proxy "$_bin" "" {"1" if standalone else "0"} "$@"',
        "}",
        "",
    ]
    return "\n".join(lines)


# ==============================================================================
# ZCode
# ==============================================================================

def render_zcode(command: str, revision: str) -> str:
    lines = [
        MARKER,
        f"# command : {command}",
        "# target  : zcode (单实例客户端)",
        f"# version : {revision}",
        "",
        "#!/usr/bin/env bash",
        "",
        f"{command}() {{",
        *BOOTSTRAP,
        '    _bin="$(_ail_resolve zcode)"',
        '    if [ -z "$_bin" ]; then',
        '        printf \'[ERROR] 未找到 ZCode AppImage 运行包\\n\' >&2',
        "        return 1",
        "    fi",
        '    _ail_run proxy "$_bin" "$@"',
        "}",
        "",
    ]
    return "\n".join(lines)


# ==============================================================================
# 分发
# ==============================================================================

RENDERERS = {
    "claude": render_claude,
    "codex": render_codex,
    "agy": render_agy,
    "opencode": render_opencode,
}


def render_entry(
    entry: Dict[str, Any],
    catalog: Catalog,
    revision: Optional[str] = None,
    skip_permissions: bool = True,
    opencode_standalone: bool = False,
) -> Dict[str, str]:
    """返回 {相对路径: 内容}，包含启动脚本与附属配置文件。

    opencode / zcode 的 provider 不落在这里——它们由 merge 模块整合进
    宿主应用的全局配置（这两个工具不做目录隔离）。
    """
    tool = entry["tool"]
    command = entry.get("command") or tool

    # zcode 是单实例客户端，不需要 provider 目录条目。
    # 多个 provider 条目共用同一个 zcode 命令，因此版本号固定，避免互相覆盖。
    if tool == "zcode":
        return {f"{command}.sh": render_zcode(command, "zcode")}

    target = catalog.get(entry["target"])
    if target is None:
        raise KeyError(f"未知 target: {entry['target']}")
    command = entry.get("command") or catalog.command_name(tool, target, int(entry.get("index", 0)))
    revision = revision or revision_of(entry, target, tool)

    out: Dict[str, str] = {}
    renderer = RENDERERS[tool]
    if tool == "opencode":
        out[f"{command}.sh"] = renderer(
            entry, target, command, revision, skip_permissions, standalone=opencode_standalone
        )
    else:
        out[f"{command}.sh"] = renderer(entry, target, command, revision, skip_permissions)

    if tool == "codex":
        slug = f"{target.provider}-{target.plan}-{target.region}"
        codex_cfg = target.tool_block("codex") or {}
        if codex_cfg.get("device_auth"):
            # 复用已有工作区且走设备授权：不写任何配置文件，避免覆盖用户已有配置
            return out
        custom = codex_cfg.get("home")
        if custom:
            # 复用已有工作区（如设备授权订阅）：配置直接写到那个目录
            base = _expand_home(custom)
            prefix = base.replace(os.path.expanduser("~"), "~", 1)
        else:
            prefix = f"codex/{slug}"
        out[f"{prefix}/config.toml"] = render_codex_toml(entry, target)
        out[f"{prefix}/models.json"] = render_codex_models_json(entry, target)
    return out
