#!/usr/bin/env python3
"""ai-launchers 向导。

用法：
    python3 wizard.py                 进入交互式向导
    python3 wizard.py list            列出目录中所有可用的 provider 组合
    python3 wizard.py apply           按现有配置重新生成并分发（非交互）
    python3 wizard.py status          查看当前分发状态
    python3 wizard.py models list     列出各 provider 的模型清单
    python3 wizard.py models refresh  联机刷新模型清单
    python3 wizard.py uninstall       移除全部生成的命令（保留机密文件）
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))

from ailib import catalog as cat  # noqa: E402
from ailib import config as cfgmod  # noqa: E402
from ailib import deploy as dep  # noqa: E402
from ailib import models as modelsmod  # noqa: E402
from ailib import render as rend  # noqa: E402
from ailib import secrets as secmod  # noqa: E402
from ailib import ui  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent


def _now() -> str:
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


# ==============================================================================
# 交互向导
# ==============================================================================

def _target_options(catalog: cat.Catalog, tool: str) -> List[Tuple[str, str]]:
    options: List[Tuple[str, str]] = []
    current_provider = None
    for t in _candidate_targets(catalog, tool):
        if t.provider != current_provider:
            current_provider = t.provider
            options.append((f"__group__{t.provider}", f"── {t.provider_label}（{t.raw.get('vendor_label','')}）"))
        flags = []
        block = t.tool_block(tool) if tool != "zcode" else (t.tool_block("claude") or t.tool_block("opencode"))
        if block and block.get("verified") is False:
            flags.append("兼容性未验证")
        options.append((t.id, f"{t.title:<30} [{t.plan}/{t.region}]  {t.raw.get('vendor_label','')} {' '.join(flags)}"))
    return options


def _candidate_targets(catalog: cat.Catalog, tool: str) -> List[cat.Target]:
    """zcode 不做隔离，只接受有 Anthropic 兼容端点的 provider。"""
    if tool != "zcode":
        return catalog.for_tool(tool)
    seen: Dict[str, cat.Target] = {}
    for t in catalog.for_tool("claude") + catalog.for_tool("opencode"):
        seen.setdefault(t.id, t)
    return [seen[k] for k in sorted(seen)]


def _select_targets(catalog: cat.Catalog, tool: str, existing: List[str]) -> List[str]:
    options = _target_options(catalog, tool)
    selectable = [o for o in options if not o[0].startswith("__group__")]
    while True:
        picked = ui.multiselect(
            f"为 {ui.bold(ui.cyan(cat.TOOL_SPECS[tool]['label']))} 选择要配置的 provider 组合（可多选）",
            options,
            defaults=existing,
            hint="输入编号，多个用逗号分隔；a=全选；n=不选；回车=保留当前选择",
        )
        # 过滤掉分组标题
        picked = [p for p in picked if not str(p).startswith("__group__")]
        if picked or ui.confirm("该工具不生成任何命令，确认吗？", default=False):
            return picked


def _configure_models(catalog: cat.Catalog, target: cat.Target, tool: str, entry: Dict[str, Any]) -> None:
    """让用户挑默认模型。"""
    block = target.tool_block(tool) or {}
    if not block:
        return
    cache = modelsmod.load_cache()
    all_models = modelsmod.effective_models(target, cache)
    if not all_models:
        return
    options = [(m["id"], f"{m['id']:<32} ctx={m.get('context', 0)}") for m in all_models]
    current = entry.get("model") or block.get("model")
    defaults = [current] if current else []
    picked = ui.multiselect(
        f"{target.title} 的默认模型",
        options,
        defaults=defaults,
        hint="输入编号选择（单选）；回车=保持当前",
    )
    if picked:
        entry["model"] = picked[0]
        # 上下文随之更新
        for m in all_models:
            if m["id"] == picked[0]:
                if m.get("context"):
                    entry.setdefault("max_context", int(m["context"]))
                break


def _configure_variants(catalog: cat.Catalog, target: cat.Target, tool: str, count: int) -> List[int]:
    """同一 provider + 同一 API 可以配多把 Key，命令名加顺序号。"""
    if count <= 1:
        return [0]
    raw = ui.prompt(f"为 {target.title} 配置几把不同的 API Key？", str(count))
    try:
        n = max(1, min(int(raw), 10))
    except ValueError:
        n = count
    return list(range(n))


def _secret_name(target: cat.Target, index: int) -> Optional[str]:
    if not target.secret:
        return None
    return target.secret if index == 0 else f"{target.secret}_{index}"


def run_wizard(catalog: cat.Catalog) -> int:
    cfg = cfgmod.load_config()
    existing_entries = cfgmod.target_entries(cfg)

    ui.header("ai-launchers 配置向导")
    print(ui.gray(f"目录版本 {catalog.data.get('updated')}   代理 {cfg['proxy']}"))
    print()

    tool_defaults = sorted({e["tool"] for e in existing_entries})
    tools = ui.multiselect(
        "① 选择要使用的 CLI 工具（可多选）",
        [(t, f"{cat.TOOL_SPECS[t]['label']:<18} {cat.TOOL_SPECS[t]['note']}") for t in cat.TOOL_SPECS],
        defaults=tool_defaults,
        hint="输入编号，多个用逗号分隔；a=全选；回车=保留当前",
    )
    if not tools:
        print(ui.yellow("未选择任何工具，退出。"))
        return 0

    # 全局设置
    print()
    proxy_choice = ui.prompt(
        f"② 默认网络路由（1=沿用目录默认 2=全部直连 3=全部走代理）当前={cfg['proxy']}",
        "1",
    )
    global_route: Optional[str] = None
    if proxy_choice == "2":
        global_route = "direct"
    elif proxy_choice == "3":
        global_route = "proxy"

    skip_permissions = ui.confirm(
        "③ 启动时自动跳过 CLI 权限确认（--dangerously-skip-permissions）", default=bool(cfg["skip_permissions"])
    )
    cfg["skip_permissions"] = skip_permissions

    new_entries: List[Dict[str, Any]] = []
    secret_updates: Dict[str, str] = {}

    for tool in tools:
        spec = cat.TOOL_SPECS[tool]
        ui.rule(f"{spec['label']}")
        current_ids = [e["target"] for e in existing_entries if e["tool"] == tool]
        chosen = _select_targets(catalog, tool, current_ids)
        if not chosen:
            continue

        if tool == "zcode":
            # ZCode 不做隔离：把选中的 provider 整合进它的全局配置，
            # 启动命令始终是裸的 zcode（provider 在 GUI 里选）。
            for target_id in chosen:
                target = catalog.get(target_id)
                if target is None:
                    continue
                new_entries.append(
                    {
                        "tool": "zcode",
                        "target": target_id,
                        "command": "zcode",
                        "index": 0,
                        "proxy": global_route or target.proxy_default,
                        "secret": target.secret,
                    }
                )
            continue

        for target_id in chosen:
            target = catalog.get(target_id)
            if target is None:
                continue
            block = target.tool_block(tool) or {}

            entry: Dict[str, Any] = {
                "tool": tool,
                "target": target_id,
                "command": catalog.command_name(tool, target, 0),
                "index": 0,
                "proxy": global_route or target.proxy_default,
                "secret": target.secret,
            }
            if block.get("model"):
                entry["model"] = block["model"]

            # 同一 provider + 同一 API 的多把 Key
            variants = _configure_variants(catalog, target, tool, 1)
            if len(variants) > 1:
                entry.pop("model", None)
                entries_for_target: List[Dict[str, Any]] = []
                for idx in variants:
                    e = dict(entry)
                    e["index"] = idx
                    e["command"] = catalog.command_name(tool, target, idx)
                    e["secret"] = _secret_name(target, idx)
                    entries_for_target.append(e)
                new_entries.extend(entries_for_target)
            else:
                new_entries.append(entry)

    # 密钥
    print()
    known = secmod.read_security()
    missing = [e for e in new_entries if e.get("secret") and not known.get(e["secret"])]
    if missing:
        print(ui.yellow(f"以下命令缺少密钥："))
        for e in missing:
            print(f"    {e['command']:<32} -> {e['secret']}")
        if ui.confirm("现在逐个录入密钥吗？", default=True):
            for e in missing:
                value = ui.ask_secret(e["secret"], known.get(e["secret"], ""))
                if value:
                    secret_updates[e["secret"]] = value
        else:
            print(ui.gray("稍后可用 `ai-secret set <KEY>` 补齐。"))

    # 模型微调
    if ui.confirm("现在逐个确认默认模型吗？", default=False):
        for e in new_entries:
            target = catalog.get(e["target"])
            if target is None:
                continue
            _configure_models(catalog, target, e["tool"], e)

    cfg["targets"] = new_entries

    ui.header("生成前确认")
    rows = []
    for e in new_entries:
        t = catalog.get(e["target"])
        rows.append(
            [
                e["command"],
                e["tool"],
                t.title if t else e["target"],
                e.get("proxy", "-"),
                e.get("secret") or "设备授权/无需密钥",
                e.get("model", "-"),
            ]
        )
    ui.table(rows, ["命令", "工具", "Provider", "路由", "密钥变量", "默认模型"])

    if not ui.confirm("确认写入并分发？", default=True):
        print(ui.yellow("已取消。"))
        return 0

    if secret_updates:
        path = secmod.write_security(secret_updates)
        print(ui.green(f"[OK] 密钥已写入 {path} (0600)"))

    result = apply_config(catalog, cfg)
    return result


# ==============================================================================
# 分发
# ==============================================================================

def build_files(catalog: cat.Catalog, cfg: Dict[str, Any], platform: str = "bash") -> Dict[str, str]:
    files: Dict[str, str] = {}
    # 密钥用 {env:} 占位时，opencode 必须起独立实例（共享后台服务拿不到环境变量）
    standalone_oc = str(cfg.get("opencode_secret_mode", "literal")) == "env"
    for entry in cfgmod.target_entries(cfg):
        try:
            if platform == "powershell":
                from ailib import render_ps

                files.update(
                    render_ps.render_entry_ps(
                        entry,
                        catalog,
                        skip_permissions=bool(cfg.get("skip_permissions", True)),
                    )
                )
            else:
                files.update(
                    rend.render_entry(
                        entry,
                        catalog,
                        skip_permissions=bool(cfg.get("skip_permissions", True)),
                        opencode_standalone=standalone_oc,
                    )
                )
        except KeyError as exc:
            print(ui.yellow(f"跳过未知条目: {exc}"))

    # 裸 opencode 入口：注入全部已整合 provider 的密钥
    oc_entries = [e for e in cfgmod.target_entries(cfg) if e.get("tool") == "opencode"]
    if oc_entries:
        targets = {e["target"]: catalog.get(e["target"]) for e in oc_entries}
        targets = {k: v for k, v in targets.items() if v is not None}
        files["opencode.sh"] = rend.render_opencode_bare(
            oc_entries, targets, rend.revision_of(oc_entries, None, "opencode"),
            standalone=standalone_oc,
        )
    return files


def current_platform() -> str:
    return "powershell" if os.name == "nt" else "bash"


def apply_config(catalog: cat.Catalog, cfg: Dict[str, Any], repo_root: Optional[Path] = None) -> int:
    repo_root = repo_root or REPO_ROOT
    platform = current_platform()
    cfgmod.save_config(cfg)
    files = build_files(catalog, cfg, platform)

    if platform == "powershell":
        deployer = dep.PowerShellDeployer(repo_root)
        result = deployer.apply(files)
        changed, message = dep.install_powershell_profile()
        print(ui.green(f"[OK] {message}"))
    else:
        deployer = dep.Deployer(repo_root)
        result = deployer.apply(files)
        changed, message = dep.install_bashrc_hook()
        print(ui.green(f"[OK] {message}"))

    print()
    print(ui.green(f"[OK] 已生成 {len(files)} 个文件"))
    for path in result["created"]:
        print(ui.green(f"  + {path}"))
    for path in result["changed"]:
        print(ui.yellow(f"  ~ {path}"))
    for path in result["removed"]:
        print(ui.gray(f"  - {path} (已不再需要)"))

    # opencode / zcode 不做隔离：把 provider 整合进宿主应用的全局配置
    for line in apply_merges(catalog, cfg):
        print(line)

    print(ui.gray(f"配置: {cfgmod.CONFIG_PATH}"))
    print()
    print(ui.bold("下一步："))
    if platform == "powershell":
        print(ui.gray("  . $PROFILE             # 让当前会话立即生效"))
        print(ui.gray("  ai-launchers-status    # 查看状态看板"))
        print(ui.gray("  ai-launchers-secret set <KEY>  # 补录密钥"))
    else:
        print(ui.gray("  source ~/.bashrc        # 让当前终端立即生效"))
        print(ui.gray("  ai-status              # 查看状态看板"))
        print(ui.gray("  ai-secret set <KEY>    # 补录密钥"))
    return 0


def apply_merges(catalog: cat.Catalog, cfg: Dict[str, Any]) -> List[str]:
    """把 opencode / zcode 的 provider 整合进宿主的全局配置。"""
    from ailib import merge

    secrets = secmod.read_security()
    secret_mode = str(cfg.get("opencode_secret_mode", "literal"))
    oc_fragments = []
    zc_fragments = []
    for entry in cfgmod.target_entries(cfg):
        tool = entry["tool"]
        target = catalog.get(entry["target"])
        if target is None:
            continue
        secret = entry.get("secret") or target.secret
        if tool == "opencode":
            oc_fragments.append(
                merge.opencode_provider_fragment(
                    entry,
                    target,
                    secret,
                    api_key=secrets.get(secret) if secret else None,
                    secret_mode=secret_mode,
                )
            )
        elif tool == "zcode":
            api_key = secrets.get(secret) if secret else None
            zc_fragments.append(merge.zcode_provider_fragment(entry, target, api_key))

    lines: List[str] = []
    if oc_fragments:
        changed, msg = merge.merge_opencode(cfgmod.OPENCODE_CONFIG, oc_fragments)
        lines.append(ui.green(f"[OK] {msg}") if changed else ui.gray(f"[--] {msg}"))
    if zc_fragments:
        changed, msg = merge.merge_zcode(cfgmod.ZCODE_PROVIDER_CONFIG, zc_fragments)
        lines.append(ui.green(f"[OK] {msg}") if changed else ui.gray(f"[--] {msg}"))
        if changed:
            lines.append(
                ui.yellow(
                    "     注意：ZCode 的配置格式不支持环境变量插值，密钥以明文写入该文件（已设为 0600）。"
                )
            )
    return lines


# ==============================================================================
# 子命令
# ==============================================================================

def cmd_list(catalog: cat.Catalog, args) -> int:
    ui.header("可用 provider 组合")
    rows = []
    for t in catalog.targets:
        tools = []
        first_tool = None
        for tool in cat.TOOL_SPECS:
            if tool == "zcode":
                continue
            if t.supports(tool):
                block = t.tool_block(tool) or {}
                flag = "" if block.get("verified") is not False else "⚠"
                tools.append(f"{tool}{flag}")
                if first_tool is None:
                    first_tool = tool
        cmd = catalog.command_name(first_tool, t, 0) if first_tool else "-"
        rows.append(
            [
                cmd,
                t.title,
                f"{t.plan}/{t.region}",
                t.proxy_default,
                t.secret or "无",
                ",".join(tools) or "-",
            ]
        )
    ui.table(rows, ["示例命令", "标题", "形态", "默认路由", "密钥变量", "支持的工具"])
    print()
    print(ui.gray("⚠ = 该工具的支持未经厂商文档确认"))
    return 0


def cmd_status(catalog: cat.Catalog, args) -> int:
    cfg = cfgmod.load_config()
    ui.header("当前状态")
    known = secmod.read_security()
    rows = []
    for e in cfgmod.target_entries(cfg):
        t = catalog.get(e["target"])
        secret = e.get("secret")
        status = "无需密钥" if not secret else ("已配置" if known.get(secret) else ui.red("缺失"))
        rows.append(
            [
                e.get("command", "-"),
                e["tool"],
                t.title if t else e["target"],
                e.get("proxy", "-"),
                secret or "-",
                status,
            ]
        )
    if rows:
        ui.table(rows, ["命令", "工具", "Provider", "路由", "密钥变量", "密钥状态"])
    else:
        print(ui.yellow("尚未配置任何命令，运行 `python3 wizard.py` 开始配置。"))
    print()
    print(ui.gray(f"配置文件: {cfgmod.CONFIG_PATH}"))
    print(ui.gray(f"机密文件: {cfgmod.SECURITY_PATH}"))
    print(ui.gray(f"分发目录: {dep.bashrc_d()}"))
    return 0


def cmd_models(catalog: cat.Catalog, args) -> int:
    if args.action == "refresh":
        cfg = cfgmod.load_config()
        proxy = cfg.get("proxy", "") if cfg.get("proxy") else ""
        ui.header("联机刷新模型清单")
        ids = args.targets or None
        modelsmod.refresh(catalog, ids, proxy=proxy)
        return 0

    cache = modelsmod.load_cache()
    ui.header("模型清单")
    for t in catalog.targets:
        models = modelsmod.effective_models(t, cache)
        if not models:
            continue
        live = bool((cache.get(t.id) or {}).get("fetched_at"))
        tag = ui.green(" [已联机刷新]") if live else ui.gray(" [静态基线]")
        print()
        print(ui.bold(f"{t.title}") + tag)
        for m in models:
            note = f"  {ui.gray(m['note'])}" if m.get("note") else ""
            print(f"    {m['id']:<34} ctx={m.get('context', 0):<10}{note}")
    return 0


def cmd_apply(catalog: cat.Catalog, args) -> int:
    cfg = cfgmod.load_config()
    if not cfgmod.target_entries(cfg):
        print(ui.yellow("没有已保存的配置，先运行 `python3 wizard.py` 或 `python3 wizard.py apply --config <file>`。"))
        return 1
    return apply_config(catalog, cfg)


def cmd_uninstall(catalog: cat.Catalog, args) -> int:
    if current_platform() == "powershell":
        deployer = dep.PowerShellDeployer(REPO_ROOT)
    else:
        deployer = dep.Deployer(REPO_ROOT)
    removed = deployer.uninstall()
    if current_platform() != "powershell":
        dep.remove_bashrc_hook()
    print(ui.green(f"[OK] 已移除 {len(removed)} 个生成文件与 ~/.bashrc 装载块"))
    print(ui.gray("机密文件与配置文件已保留："))
    print(ui.gray(f"  {cfgmod.SECURITY_PATH}"))
    print(ui.gray(f"  {cfgmod.CONFIG_PATH}"))
    return 0


# ==============================================================================
# 入口
# ==============================================================================

def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="wizard.py",
        description="ai-launchers 配置向导",
    )
    sub = parser.add_subparsers(dest="command")

    sub.add_parser("list", help="列出所有可用的 provider 组合")
    sub.add_parser("apply", help="按已保存的配置重新生成并分发")
    sub.add_parser("status", help="查看当前配置与分发状态")
    sub.add_parser("uninstall", help="移除生成的命令")

    p_models = sub.add_parser("models", help="模型清单管理")
    p_models.add_argument("action", choices=["list", "refresh"], nargs="?", default="list")
    p_models.add_argument("--target", action="append", dest="targets", help="只刷新指定 target id（可重复）")

    args = parser.parse_args(argv)
    catalog = cat.load_catalog()

    if args.command is None:
        return run_wizard(catalog)
    if args.command == "list":
        return cmd_list(catalog, args)
    if args.command == "apply":
        return cmd_apply(catalog, args)
    if args.command == "status":
        return cmd_status(catalog, args)
    if args.command == "uninstall":
        return cmd_uninstall(catalog, args)
    if args.command == "models":
        return cmd_models(catalog, args)
    parser.print_help()
    return 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print()
        print(ui.yellow("已取消。"))
        sys.exit(130)
