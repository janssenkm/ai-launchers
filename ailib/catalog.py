"""Provider 目录装载、筛选与命令名推导。"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

REPO_ROOT = Path(__file__).resolve().parent.parent
CATALOG_PATH = REPO_ROOT / "catalog" / "providers.json"

#: 工具规格。variants=True 表示支持按 provider 生成多条命令。
TOOL_SPECS: Dict[str, Dict[str, Any]] = {
    "claude": {
        "label": "Claude Code",
        "prefix": "claude",
        "binary": "claude",
        "variants": True,
        "note": "Anthropic 兼容端点；provider 之间共享会话与配置目录，仅环境变量隔离。",
    },
    "codex": {
        "label": "OpenAI Codex",
        "prefix": "codex",
        "binary": "codex",
        "variants": True,
        "note": "wire_api 只支持 responses；每个 provider 使用独立 CODEX_HOME 隔离凭据与会话。",
    },
    "agy": {
        "label": "Antigravity CLI",
        "prefix": "agy",
        "binary": "antigravity",
        "variants": True,
        "note": "按 --app_data_dir + XDG_CONFIG_HOME 隔离账号态与插件密钥。",
    },
    "opencode": {
        "label": "OpenCode",
        "prefix": "opencode",
        "binary": "opencode",
        "variants": True,
        "note": "按 OPENCODE_CONFIG 隔离 provider 配置；会话数据库默认共享以避免磁盘膨胀。",
    },
    "zcode": {
        "label": "ZCode",
        "prefix": "zcode",
        "binary": "zcode",
        "variants": False,
        "note": "单实例客户端，无需按 provider 隔离。",
    },
}

#: 每个工具在目录里对应的键
TOOL_KEY = {
    "claude": "claude",
    "codex": "codex",
    "agy": "agy",
    "opencode": "opencode",
    "zcode": None,
}


def _model_ref(model: str, max_context: int) -> str:
    """Claude Code 用 `model[1m]` 声明百万上下文窗口。"""
    if model and max_context >= 1_000_000 and not model.endswith("[1m]"):
        return f"{model}[1m]"
    return model


@dataclass(frozen=True)
class Target:
    """一条 provider 目录记录。"""

    raw: Dict[str, Any]

    @property
    def id(self) -> str:
        return self.raw["id"]

    @property
    def provider(self) -> str:
        return self.raw["provider"]

    @property
    def plan(self) -> str:
        return self.raw["plan"]

    @property
    def region(self) -> str:
        return self.raw["region"]

    @property
    def provider_name(self) -> str:
        """显示名称，例如 GLM-CodingPlan(CN)。用于 opencode / zcode 配置与排序。"""
        return self.raw["provider_name"]

    @property
    def provider_code(self) -> str:
        """代码名称，例如 glm。用于生成命令名 claude-{provider_code}-...。"""
        return self.raw["provider"]

    @property
    def title(self) -> str:
        """provider_name 的兼容别名。"""
        return self.raw["provider_name"]

    @property
    def secret(self) -> Optional[str]:
        return self.raw.get("secret")

    @property
    def proxy_default(self) -> str:
        return self.raw.get("proxy_default", "direct")

    @property
    def models(self) -> List[Dict[str, Any]]:
        return self.raw.get("models", []) or []

    def tool_block(self, tool: str) -> Optional[Dict[str, Any]]:
        key = TOOL_KEY.get(tool)
        if not key:
            return None
        return self.raw.get(key)

    def supports(self, tool: str) -> bool:
        if tool == "zcode":
            return True
        return bool(self.tool_block(tool))


class Catalog:
    def __init__(self, data: Dict[str, Any]):
        self.data = data
        self.targets = [Target(t) for t in data.get("targets", [])]
        self._by_id = {t.id: t for t in self.targets}
        regions: Dict[str, set] = {}
        for t in self.targets:
            regions.setdefault(t.provider, set()).add(t.region)
        self.provider_regions = regions

    # -- 装载 ----------------------------------------------------------------
    @classmethod
    def load(cls, path: Optional[Path] = None) -> "Catalog":
        p = Path(path) if path else CATALOG_PATH
        with open(p, "r", encoding="utf-8") as fh:
            return cls(json.load(fh))

    # -- 查询 ----------------------------------------------------------------
    def get(self, target_id: str) -> Optional[Target]:
        return self._by_id.get(target_id)

    def providers(self) -> List[str]:
        seen: List[str] = []
        for t in self.targets:
            if t.provider not in seen:
                seen.append(t.provider)
        return seen

    def by_provider(self, provider: str) -> List[Target]:
        return [t for t in self.targets if t.provider == provider]

    def for_tool(self, tool: str) -> List[Target]:
        return [t for t in self.targets if t.supports(tool)]

    def region_suffix_needed(self, provider: str) -> bool:
        """厂商只有一个区域时省略 cn/global 后缀，多于一个则显式带上。"""
        return len(self.provider_regions.get(provider, set())) > 1

    # -- 命令名 --------------------------------------------------------------
    def command_name(self, tool: str, target: Target, index: int = 0) -> str:
        spec = TOOL_SPECS[tool]
        parts = [spec["prefix"], target.provider]
        if tool != "zcode":
            parts.append(target.plan)
            if self.region_suffix_needed(target.provider):
                parts.append(target.region)
        if index > 0:
            parts.append(str(index))
        return "-".join(parts)

    def command_slug(self, tool: str, target: Target) -> str:
        """文件系统安全的短名（用于 CODEX_HOME / opencode 配置文件名）。"""
        return f"{tool}-{target.provider}-{target.plan}-{target.region}"


def load_catalog(path: Optional[Path] = None) -> Catalog:
    return Catalog.load(path)
