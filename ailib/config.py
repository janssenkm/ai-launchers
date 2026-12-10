"""用户配置读写 (~/.config/ai-launchers/config.json)。

配置里 **不含任何密钥**，只有密钥的变量名，因此可以安全地提交到 dotfiles 仓库。
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional

DEFAULT_PROXY = "http://127.0.0.1:65210"
DEFAULT_NO_PROXY = "localhost,127.0.0.1,::1"

CONFIG_DIR = Path(os.environ.get("AI_LAUNCHERS_HOME", Path.home() / ".config" / "ai-launchers"))
CONFIG_PATH = CONFIG_DIR / "config.json"
SECURITY_PATH = CONFIG_DIR / "security.env"
CACHE_DIR = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "ai-launchers"

#: 宿主应用的全局配置（opencode / zcode 的 provider 整合到这里）
OPENCODE_CONFIG = Path(
    os.environ.get(
        "AI_LAUNCHERS_OPENCODE_CONFIG", Path.home() / ".config" / "opencode" / "opencode.json"
    )
)
ZCODE_PROVIDER_CONFIG = Path(
    os.environ.get(
        "AI_LAUNCHERS_ZCODE_CONFIG", Path.home() / ".zcode" / "v2" / "provider_config.json"
    )
)

DEFAULTS: Dict[str, Any] = {
    "version": 1,
    "proxy": DEFAULT_PROXY,
    "no_proxy": DEFAULT_NO_PROXY,
    # 自动跳过 CLI 权限确认（与大多数国内 Coding Plan 的用法一致；不想要就设为 false）
    "skip_permissions": True,
    # opencode 的密钥存放方式：
    #   literal = 明文写入 opencode.json（与该文件里既有 provider 一致，共享后台服务可用）
    #   env    = 用 {env:VAR} 占位，密钥不进配置文件；代价是每次调用需 --standalone 起独立服务
    "opencode_secret_mode": "literal",
    "targets": [],
}


def load_config(path: Optional[Path] = None) -> Dict[str, Any]:
    p = Path(path) if path else CONFIG_PATH
    cfg = dict(DEFAULTS)
    cfg["targets"] = []
    if p.is_file():
        try:
            with open(p, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            if isinstance(data, dict):
                cfg.update(data)
                cfg["targets"] = data.get("targets", []) or []
        except (OSError, ValueError):
            pass
    return cfg


def save_config(cfg: Dict[str, Any], path: Optional[Path] = None) -> Path:
    p = Path(path) if path else CONFIG_PATH
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".json.tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(cfg, fh, ensure_ascii=False, indent=2, sort_keys=False)
        fh.write("\n")
    os.replace(tmp, p)
    return p


def target_entries(cfg: Dict[str, Any]) -> List[Dict[str, Any]]:
    return cfg.get("targets", []) or []


def find_entry(cfg: Dict[str, Any], target_id: str, tool: str) -> Optional[Dict[str, Any]]:
    for e in target_entries(cfg):
        if e.get("target") == target_id and e.get("tool") == tool:
            return e
    return None
