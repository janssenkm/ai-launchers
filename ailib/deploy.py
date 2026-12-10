"""幂等分发。

产物布局：
    ~/.bashrc.d/ai-launchers.sh          运行时底座（受管）
    ~/.bashrc.d/ai-launchers.list         生成的启动脚本清单（受管）
    ~/.bashrc.d/<command>.sh              生成的启动脚本（受管）
    ~/.config/opencode/providers/*.json   opencode provider 配置（受管）
    ~/.codex/ai/<slug>/config.toml        codex provider 配置（受管）
    ~/.bashrc                             装载块（受管，带标记）

受管文件全部带 MARKER 头，清理时只删除带标记的文件，绝不误伤用户自己的文件。
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from .render import MARKER

LOADER_START = "# >>> AI-LAUNCHERS LOADER >>>"
LOADER_END = "# <<< AI-LAUNCHERS LOADER <<<"

DEFAULT_BASHRC_D = Path.home() / ".bashrc.d"


def bashrc_d() -> Path:
    return Path(os.environ.get("AI_LAUNCHERS_BASHRC_D", DEFAULT_BASHRC_D))


def runtime_source(repo_root: Path) -> Path:
    return repo_root / "runtime" / "ai-launchers.sh"


# ==============================================================================
# 文件写入（幂等）
# ==============================================================================

def write_if_changed(path: Path, content: str, mode: int = 0o755) -> bool:
    """内容相同则不落盘。返回是否发生了变更。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_file():
        try:
            if path.read_text(encoding="utf-8") == content:
                if (path.stat().st_mode & 0o777) != mode:
                    os.chmod(path, mode)
                return False
        except OSError:
            pass
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(content, encoding="utf-8")
    os.chmod(tmp, mode)
    os.replace(tmp, path)
    return True


def is_managed(path: Path) -> bool:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            return fh.read(4096).startswith(MARKER)
    except OSError:
        return False


# ==============================================================================
# ~/.bashrc 装载块
# ==============================================================================

def _loader_body(target: Path) -> str:
    q = '"%s"' % str(target).replace('"', '\\"')
    return f"""{LOADER_START}
# 自动生成：ai-launchers 装载器，请勿在此标记区间内手工编辑
if [ -r {q}/ai-launchers.sh ]; then
    . {q}/ai-launchers.sh
    if [ -r {q}/ai-launchers.list ]; then
        while IFS= read -r _ail_f; do
            [ -n "$_ail_f" ] && [ -r {q}/$_ail_f ] && . {q}/$_ail_f
        done < {q}/ai-launchers.list
        unset _ail_f
    fi
fi
{LOADER_END}"""


def bashrc_path() -> Path:
    """~/.bashrc，可通过 AI_LAUNCHERS_BASHRC 覆盖（测试 / 非标准位置）。"""
    override = os.environ.get("AI_LAUNCHERS_BASHRC")
    if override:
        return Path(override)
    return Path.home() / ".bashrc"


def install_bashrc_hook(bashrc: Optional[Path] = None, target: Optional[Path] = None) -> Tuple[bool, str]:
    """幂等地把装载块写入 ~/.bashrc。返回 (是否变更, 说明)。"""
    bashrc = Path(bashrc) if bashrc else bashrc_path()
    target = Path(target) if target else bashrc_d()
    hook = _loader_body(target)

    if not bashrc.exists():
        bashrc.parent.mkdir(parents=True, exist_ok=True)
        bashrc.write_text("\n" + hook + "\n", encoding="utf-8")
        return True, f"已创建 {bashrc} 并写入装载块"

    text = bashrc.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    start = lines.index(LOADER_START) if LOADER_START in lines else -1
    end = lines.index(LOADER_END) if LOADER_END in lines else -1

    if start >= 0 and end > start:
        current = "\n".join(lines[start : end + 1])
        if current == hook:
            return False, "装载块已是最新"
        backup = bashrc.with_name(bashrc.name + f".bak.{_ts()}")
        shutil.copy2(bashrc, backup)
        new_lines = lines[:start] + hook.splitlines() + lines[end + 1 :]
        bashrc.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
        return True, f"装载块已更新（原文件备份: {backup}）"

    backup = bashrc.with_name(bashrc.name + f".bak.{_ts()}")
    shutil.copy2(bashrc, backup)
    with open(bashrc, "a", encoding="utf-8") as fh:
        fh.write("\n" + hook + "\n")
    return True, f"装载块已追加（备份: {backup}）"


def remove_bashrc_hook(bashrc: Optional[Path] = None) -> bool:
    bashrc = Path(bashrc) if bashrc else bashrc_path()
    if not bashrc.exists():
        return False
    lines = bashrc.read_text(encoding="utf-8", errors="replace").splitlines()
    if LOADER_START not in lines or LOADER_END not in lines:
        return False
    start = lines.index(LOADER_START)
    end = lines.index(LOADER_END)
    backup = bashrc.with_name(bashrc.name + f".bak.{_ts()}")
    shutil.copy2(bashrc, backup)
    new_lines = lines[:start] + lines[end + 1 :]
    bashrc.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
    return True


def _ts() -> str:
    import datetime

    return datetime.datetime.now().strftime("%Y%m%d_%H%M%S")


# ==============================================================================
# 分发
# ==============================================================================

class Deployer:
    def __init__(self, repo_root: Path, bashrc_dir: Optional[Path] = None, home: Optional[Path] = None):
        self.repo_root = Path(repo_root)
        self.bashrc_dir = Path(bashrc_dir) if bashrc_dir else bashrc_d()
        self.home = Path(home) if home else Path.home()
        self.list_path = self.bashrc_dir / "ai-launchers.list"
        self.runtime_path = self.bashrc_dir / "ai-launchers.sh"

    # -- 读取上一次生成清单 --------------------------------------------------
    def previous_files(self) -> List[str]:
        if not self.list_path.is_file():
            return []
        return [
            line.strip()
            for line in self.list_path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]

    # -- 主流程 --------------------------------------------------------------
    def apply(self, files: Dict[str, str]) -> Dict[str, List[str]]:
        """files: {相对路径: 内容}。相对路径形如 `<cmd>.sh` 或 `codex/<slug>/config.toml`。"""
        changed: List[str] = []
        created: List[str] = []
        removed: List[str] = []

        self.bashrc_dir.mkdir(parents=True, exist_ok=True)

        # 运行时底座
        src = runtime_source(self.repo_root)
        runtime_text = src.read_text(encoding="utf-8")
        runtime_existed = self.runtime_path.exists()
        if write_if_changed(self.runtime_path, runtime_text, 0o755):
            (changed if runtime_existed else created).append(self.runtime_path.name)

        launcher_names: List[str] = []
        for rel, content in sorted(files.items()):
            if rel.startswith("~/"):
                # 绝对目标（例如复用已有 CODEX_HOME）
                dest = self.home / rel[2:]
            elif rel.startswith("codex/"):
                dest = self.home / ".codex" / "ai" / rel[len("codex/") :]
            elif rel.startswith("opencode/"):
                dest = self.home / ".config" / "opencode" / "providers" / rel[len("opencode/") :]
            else:
                dest = self.bashrc_dir / rel
                launcher_names.append(rel)
            existed = dest.exists()
            if write_if_changed(dest, content, 0o755 if rel.endswith(".sh") else 0o600):
                (changed if existed else created).append(str(dest))

        # 清理上一轮生成、这一轮不再需要的启动脚本
        current = set(launcher_names)
        for old in self.previous_files():
            if old in current:
                continue
            path = self.bashrc_dir / old
            if path.is_file() and is_managed(path):
                path.unlink()
                removed.append(str(path))

        # 清单
        write_if_changed(self.list_path, "\n".join(sorted(current)) + "\n", 0o644)

        return {"created": created, "changed": changed, "removed": removed}

    def uninstall(self) -> List[str]:
        removed: List[str] = []
        for name in self.previous_files():
            path = self.bashrc_dir / name
            if path.is_file() and is_managed(path):
                path.unlink()
                removed.append(str(path))
        if self.list_path.is_file():
            self.list_path.unlink()
            removed.append(str(self.list_path))
        if self.runtime_path.is_file() and is_managed_runtime(self.runtime_path):
            self.runtime_path.unlink()
            removed.append(str(self.runtime_path))
        return removed


def is_managed_runtime(path: Path) -> bool:
    try:
        head = path.read_text(encoding="utf-8", errors="replace")[:4096]
    except OSError:
        return False
    return "ai-launchers.sh" in head and "_AI_LAUNCHERS_RUNTIME_LOADED" in head


# ==============================================================================
# PowerShell (Windows)
# ==============================================================================

PS_LOADER_START = "# >>> AI-LAUNCHERS LOADER >>>"
PS_LOADER_END = "# <<< AI-LAUNCHERS LOADER <<<"

PS_LOADER_BODY = """{start}
# 自动生成：ai-launchers 装载器，请勿在此标记区间内手工编辑
$__ail_dir = Join-Path $HOME '.config\\ai-launchers\\launchers'
if (Test-Path (Join-Path $__ail_dir 'ai-launchers.ps1')) {{
    . (Join-Path $__ail_dir 'ai-launchers.ps1')
    Get-ChildItem -Path (Join-Path $__ail_dir '*.ps1') -ErrorAction SilentlyContinue |
        Where-Object {{ $_.Name -ne 'ai-launchers.ps1' }} |
        ForEach-Object {{ . $_.FullName }}
}}
{end}"""


def install_powershell_profile(profile: Optional[Path] = None) -> Tuple[bool, str]:
    """幂等地把装载块写入 PowerShell profile。"""
    profile = Path(profile) if profile else _default_ps_profile()
    hook = PS_LOADER_BODY.format(start=PS_LOADER_START, end=PS_LOADER_END)
    profile.parent.mkdir(parents=True, exist_ok=True)

    if not profile.exists():
        profile.write_text(hook + "\n", encoding="utf-8")
        return True, f"已创建 {profile} 并写入装载块"

    text = profile.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    start = lines.index(PS_LOADER_START) if PS_LOADER_START in lines else -1
    end = lines.index(PS_LOADER_END) if PS_LOADER_END in lines else -1

    if start >= 0 and end > start:
        if "\n".join(lines[start : end + 1]) == hook:
            return False, "装载块已是最新"
        backup = profile.with_name(profile.name + f".bak.{_ts()}")
        shutil.copy2(profile, backup)
        new_lines = lines[:start] + hook.splitlines() + lines[end + 1 :]
        profile.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
        return True, f"装载块已更新（备份: {backup}）"

    backup = profile.with_name(profile.name + f".bak.{_ts()}")
    shutil.copy2(profile, backup)
    with open(profile, "a", encoding="utf-8") as fh:
        fh.write("\n" + hook + "\n")
    return True, f"装载块已追加（备份: {backup}）"


def _default_ps_profile() -> Path:
    import os

    docs = Path(os.environ.get("USERPROFILE", str(Path.home()))) / "Documents" / "PowerShell"
    return docs / "Microsoft.PowerShell_profile.ps1"


class PowerShellDeployer:
    """Windows 侧分发：写入 %USERPROFILE%\\.config\\ai-launchers\\launchers\\"""

    def __init__(self, repo_root: Path, home: Optional[Path] = None):
        self.repo_root = Path(repo_root)
        self.home = Path(home) if home else Path.home()
        self.launcher_dir = self.home / ".config" / "ai-launchers" / "launchers"
        self.list_path = self.launcher_dir / "ai-launchers.list"
        self.runtime_path = self.launcher_dir / "ai-launchers.ps1"

    def previous_files(self) -> List[str]:
        if not self.list_path.is_file():
            return []
        return [l.strip() for l in self.list_path.read_text(encoding="utf-8").splitlines() if l.strip()]

    def apply(self, files: Dict[str, str]) -> Dict[str, List[str]]:
        changed: List[str] = []
        created: List[str] = []
        removed: List[str] = []

        self.launcher_dir.mkdir(parents=True, exist_ok=True)

        src = self.repo_root / "runtime" / "ai-launchers.ps1"
        if src.is_file():
            runtime_existed = self.runtime_path.exists()
            if write_if_changed(self.runtime_path, src.read_text(encoding="utf-8"), 0o644):
                (changed if runtime_existed else created).append(str(self.runtime_path))

        names: List[str] = []
        for rel, content in sorted(files.items()):
            if rel.startswith("~/"):
                dest = self.home / rel[2:]
            elif rel.startswith("codex/") or rel.startswith("opencode/"):
                if rel.startswith("codex/"):
                    dest = self.home / ".codex" / "ai" / rel[len("codex/") :]
                else:
                    dest = self.home / ".config" / "opencode" / "providers" / rel[len("opencode/") :]
            else:
                dest = self.launcher_dir / rel
                names.append(rel)
            existed = dest.exists()
            if write_if_changed(dest, content, 0o644):
                (changed if existed else created).append(str(dest))

        current = set(names)
        for old in self.previous_files():
            if old in current:
                continue
            path = self.launcher_dir / old
            if path.is_file() and is_managed(path):
                path.unlink()
                removed.append(str(path))

        write_if_changed(self.list_path, "\n".join(sorted(current)) + "\n", 0o644)
        return {"created": created, "changed": changed, "removed": removed}

    def uninstall(self) -> List[str]:
        removed: List[str] = []
        for name in self.previous_files():
            path = self.launcher_dir / name
            if path.is_file() and is_managed(path):
                path.unlink()
                removed.append(str(path))
        for p in (self.list_path, self.runtime_path):
            if p.is_file():
                p.unlink()
                removed.append(str(p))
        return removed
