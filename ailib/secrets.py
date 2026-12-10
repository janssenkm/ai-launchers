"""机密文件 (security.env) 读写。

格式与 shell 兼容：
    KEY="value"
写入时强制 0600 权限；读取时只做解析，绝不 source 整个文件。
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Dict, List, Optional

from .config import SECURITY_PATH

_KEY_RE = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$")


def _unquote(value: str) -> str:
    value = value.strip()
    value = re.sub(r"\s+#.*$", "", value).strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        value = value[1:-1]
    return value


def read_security(path: Optional[Path] = None) -> Dict[str, str]:
    p = Path(path) if path else SECURITY_PATH
    out: Dict[str, str] = {}
    if not p.is_file():
        return out
    for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
        m = _KEY_RE.match(line)
        if m:
            out[m.group(1)] = _unquote(m.group(2))
    return out


def write_security(values: Dict[str, str], path: Optional[Path] = None, append: bool = True) -> Path:
    p = Path(path) if path else SECURITY_PATH
    p.parent.mkdir(parents=True, exist_ok=True)
    existing = read_security(p) if append else {}
    merged = dict(existing)
    merged.update({k: v for k, v in values.items() if v})
    lines = [
        "# ==============================================================================",
        "# security.env - ai-launchers 机密文件 (禁止提交到任何 Git 仓库)",
        "# ==============================================================================",
        "# 由 `ai-secret set <KEY>` 或向导写入，权限强制 0600。",
        "",
    ]
    for key in sorted(merged):
        if merged[key]:
            lines.append(f'{key}="{merged[key]}"')
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.chmod(p, 0o600)
    return p


def mask(value: str) -> str:
    if not value:
        return "[未设置]"
    if len(value) <= 8:
        return "********"
    return f"{value[:4]}...{value[-4:]} (长度:{len(value)})"


def known_keys() -> List[str]:
    return sorted(read_security().keys())
