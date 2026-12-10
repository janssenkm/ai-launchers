"""向导交互。

只用标准库实现，保证在任何装了 python3 的机器上都能跑（不依赖 pip / curses）。
多选采用"编号 + 逗号分隔"的输入方式，SSH / 非 TTY 环境同样可用。
"""

from __future__ import annotations

import os
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

_COLOR = sys.stdout.isatty() and os.environ.get("NO_COLOR") is None


def _c(code: str, text: str) -> str:
    return f"\033[{code}m{text}\033[0m" if _COLOR else text


def bold(t: str) -> str:
    return _c("1", t)


def cyan(t: str) -> str:
    return _c("36", t)


def green(t: str) -> str:
    return _c("32", t)


def yellow(t: str) -> str:
    return _c("33", t)


def red(t: str) -> str:
    return _c("31", t)


def gray(t: str) -> str:
    return _c("90", t)


def header(title: str) -> None:
    print()
    print(bold(cyan("=" * 68)))
    print(bold(cyan(f"  {title}")))
    print(bold(cyan("=" * 68)))


def rule(text: str = "") -> None:
    if text:
        print(gray(f"-- {text} " + "-" * max(0, 64 - len(text))))
    else:
        print(gray("-" * 68))


def prompt(text: str, default: str = "") -> str:
    suffix = f" [{default}]" if default else ""
    try:
        value = input(f"{text}{suffix}: ").strip()
    except EOFError:
        return default
    return value or default


def confirm(text: str, default: bool = True) -> bool:
    hint = "Y/n" if default else "y/N"
    value = prompt(f"{text} ({hint})")
    if not value:
        return default
    return value.lower() in ("y", "yes", "是", "1", "true")


def multiselect(
    title: str,
    options: Sequence[Tuple[Any, str]],
    defaults: Optional[Sequence[Any]] = None,
    allow_empty: bool = False,
    hint: str = "输入编号，多个用逗号分隔；a=全选；n=不选；直接回车=使用默认值",
) -> List[Any]:
    """打印带编号的选项列表，返回选中的值列表。

    options: [(value, label), ...]
    """
    if not options:
        return []
    default_set = set(defaults or [])

    print()
    print(bold(f"{title}"))
    for i, (_value, label) in enumerate(options, start=1):
        mark = green("[x]") if _value in default_set else "   "
        print(f"  {mark} {i:>2}. {label}")

    while True:
        raw = prompt(hint)
        if not raw:
            chosen = [v for v in default_set if any(o[0] == v for o in options)]
            if chosen or allow_empty:
                return _ordered(chosen, options)
            print(yellow("  请至少选择一项。"))
            continue
        low = raw.lower()
        if low in ("a", "all"):
            return [o[0] for o in options]
        if low in ("n", "none", "-"):
            if allow_empty:
                return []
            print(yellow("  这里不允许为空。"))
            continue
        picked: List[Any] = []
        bad = False
        for token in raw.replace("，", ",").split(","):
            token = token.strip()
            if not token:
                continue
            if not token.isdigit():
                print(red(f"  无法识别的编号: {token}"))
                bad = True
                break
            idx = int(token)
            if not (1 <= idx <= len(options)):
                print(red(f"  编号超出范围: {idx}"))
                bad = True
                break
            value = options[idx - 1][0]
            if value not in picked:
                picked.append(value)
        if bad:
            continue
        return _ordered(picked, options)


def _ordered(picked: List[Any], options: Sequence[Tuple[Any, str]]) -> List[Any]:
    order = {o[0]: i for i, o in enumerate(options)}
    return sorted(picked, key=lambda v: order.get(v, 0))


def ask_secret(key: str, current: str = "") -> str:
    """交互式读取密钥（不回显）。"""
    import getpass

    suffix = f" (当前 {current[:4]}...{current[-4:]})" if current else ""
    try:
        value = getpass.getpass(f"请输入 {key} 的值{suffix}: ")
    except (EOFError, KeyboardInterrupt):
        print()
        return current
    return value.strip() or current


def table(rows: Sequence[Sequence[Any]], headers: Sequence[str]) -> None:
    if not rows:
        return
    widths = [len(h) for h in headers]
    for r in rows:
        for i, cell in enumerate(r):
            widths[i] = max(widths[i], len(str(cell)))
    fmt = "  " + "  ".join("{:<" + str(w) + "}" for w in widths)
    print(bold(fmt.format(*headers)))
    print(gray("  " + "  ".join("-" * w for w in widths)))
    for r in rows:
        print(fmt.format(*[str(c) for c in r]))
