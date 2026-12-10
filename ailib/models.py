"""联机模型清单刷新。

各厂商的模型清单接口形态不完全一致，这里统一做宽松解析：
    - OpenAI 风格:  {"data": [{"id": "..."}]}
    - 阿里/GLM 风格: {"data": [{"id": "...", "name": "..."}]}
    - Anthropic 风格: {"data": [{"id": "..."}]}
    - 部分网关: {"models": ["id", ...]} 或 {"models": [{"id": ...}]}
刷新结果写入 ~/.cache/ai-launchers/models-cache.json，不污染仓库内的 catalog。
"""

from __future__ import annotations

import json
import os
import ssl
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .catalog import Catalog, Target
from .config import CACHE_DIR
from .secrets import read_security

CACHE_PATH = CACHE_DIR / "models-cache.json"
TIMEOUT = 12


def load_cache(path: Optional[Path] = None) -> Dict[str, Any]:
    p = Path(path) if path else CACHE_PATH
    if not p.is_file():
        return {}
    try:
        with open(p, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_cache(data: Dict[str, Any], path: Optional[Path] = None) -> Path:
    p = Path(path) if path else CACHE_PATH
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".json.tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    os.replace(tmp, p)
    return p


def _auth_headers(url: str, key: Optional[str], auth_style: str) -> Dict[str, str]:
    headers = {"Accept": "application/json", "User-Agent": "ai-launchers/1.0"}
    if not key:
        return headers
    if auth_style == "x-api-key":
        headers["x-api-key"] = key
    elif auth_style == "both":
        headers["x-api-key"] = key
        headers["Authorization"] = f"Bearer {key}"
    else:
        headers["Authorization"] = f"Bearer {key}"
    return headers


def _parse_models(payload: Any) -> List[Dict[str, Any]]:
    items: List[Any] = []
    if isinstance(payload, dict):
        for key in ("data", "models", "model_list", "result"):
            value = payload.get(key)
            if isinstance(value, list):
                items = value
                break
            if isinstance(value, dict) and isinstance(value.get("data"), list):
                items = value["data"]
                break
    elif isinstance(payload, list):
        items = payload

    out: List[Dict[str, Any]] = []
    for item in items:
        if isinstance(item, str):
            out.append({"id": item})
        elif isinstance(item, dict):
            mid = item.get("id") or item.get("model") or item.get("name") or item.get("model_id")
            if mid:
                entry = {"id": str(mid)}
                ctx = item.get("context_length") or item.get("context_window") or item.get("max_context")
                if isinstance(ctx, int):
                    entry["context"] = ctx
                out.append(entry)
    # 去重并保持顺序
    seen = set()
    uniq = []
    for m in out:
        if m["id"] in seen:
            continue
        seen.add(m["id"])
        uniq.append(m)
    return uniq


def fetch_target(
    target: Target,
    key: Optional[str],
    timeout: int = TIMEOUT,
    proxy: str = "",
) -> Tuple[bool, List[Dict[str, Any]], str]:
    """抓取单个 target 的模型清单。

    返回 (ok, models, message)
    """
    endpoint = target.raw.get("models_endpoint") or {}
    url = endpoint.get("url")
    if not url:
        return False, [], "该 provider 未登记模型清单接口"

    headers = _auth_headers(url, key, endpoint.get("auth_style", "bearer"))
    req = urllib.request.Request(url, headers=headers, method="GET")

    handlers: List[Any] = []
    if proxy:
        handlers.append(urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
    else:
        handlers.append(urllib.request.ProxyHandler({}))
    ctx = ssl.create_default_context()
    opener = urllib.request.build_opener(*handlers)
    try:
        with opener.open(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        return False, [], f"HTTP {exc.code}"
    except urllib.error.URLError as exc:
        return False, [], f"网络不可达: {exc.reason}"
    except Exception as exc:  # noqa: BLE001 - 网络层异常种类繁多
        return False, [], f"{type(exc).__name__}: {exc}"

    try:
        payload = json.loads(body)
    except ValueError:
        return False, [], "返回内容不是 JSON"

    models = _parse_models(payload)
    if not models:
        return False, [], "未能解析出模型列表"
    return True, models, f"{len(models)} 个模型"


def refresh(
    catalog: Catalog,
    target_ids: Optional[List[str]] = None,
    proxy: str = "",
    timeout: int = TIMEOUT,
    verbose: bool = True,
) -> Dict[str, Any]:
    """刷新模型清单并写入缓存。返回缓存字典。"""
    secrets = read_security()
    cache = load_cache()
    targets = [t for t in catalog.targets if target_ids is None or t.id in target_ids]

    ok_count = 0
    for t in targets:
        endpoint = t.raw.get("models_endpoint") or {}
        key = None
        auth_env = endpoint.get("auth_env")
        if auth_env:
            key = secrets.get(auth_env)
        good, models, msg = fetch_target(t, key, timeout=timeout, proxy=proxy)
        if good:
            ok_count += 1
            cache[t.id] = {"models": models, "fetched_at": _now(), "source": endpoint.get("url")}
            if verbose:
                print(green(f"  [OK]   {t.id:<26} {msg}"))
        else:
            if verbose:
                print(yellow(f"  [跳过] {t.id:<26} {msg}"))
            # 保留旧缓存，避免网络抖动导致模型清单丢失
    save_cache(cache)
    if verbose:
        print(gray(f"\n成功 {ok_count}/{len(targets)}；缓存: {CACHE_PATH}"))
    return cache


def _now() -> str:
    import datetime

    return datetime.datetime.now().isoformat(timespec="seconds")


def effective_models(target: Target, cache: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """静态基线 + 联机缓存合并后的模型清单。"""
    cache = cache if cache is not None else load_cache()
    entry = cache.get(target.id) or {}
    live = entry.get("models") or []
    by_id = {m["id"]: dict(m) for m in target.models}
    for m in live:
        base = by_id.get(m["id"], {})
        merged = dict(base)
        merged.update({k: v for k, v in m.items() if v is not None})
        by_id[m["id"]] = merged
    # 静态清单在前（顺序稳定），联机新增的追加在后
    ordered = [dict(m) for m in target.models]
    seen = {m["id"] for m in ordered}
    for m in live:
        if m["id"] not in seen:
            ordered.append(dict(m))
            seen.add(m["id"])
    return ordered
