"""oomguard_config.py: what the user changed about the memory guard, `~/.claude/oomguard.local.json` (not in git).

Read by hooks/tools/memwatch.py, installer/oomguard_setup.py, the doctor and scripts/restore_sessions.py. A missing file, a broken one or a value of the
wrong type gives the default. `memory_high` in the same file is read by `bin/claude` and `bin/claude-tmux` themselves.
"""
from __future__ import annotations

import json
from pathlib import Path

from lib import platform as plat

_SHED_MODES = ("own-builders", "none", "known-heavy")  # the first one is the default
_KILL_KEYS = ("enabled", "stage_holdoff_s", "emergency_mb", "idle_min")


def path() -> Path:
    return plat.claude_dir() / "oomguard.local.json"


def load(p: Path | str | None = None) -> dict:
    try:
        data = json.loads(Path(p or path()).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def restore_enabled(p=None) -> bool:
    return load(p).get("restore_enabled") is not False


def linger_wanted(p=None) -> bool:
    """Whether the installer may call `loginctl enable-linger`."""
    return load(p).get("linger") is not False


def shed_mode(p=None) -> str:
    mode = load(p).get("shed_mode")
    return mode if mode in _SHED_MODES else _SHED_MODES[0]


def kill_policy(p=None) -> dict:
    said = load(p).get("kill_policy")
    said = {k: v for k, v in said.items() if k in _KILL_KEYS} if isinstance(said, dict) else {}
    return {**said, "enabled": said.get("enabled") is not False}


def _names(p, key: str) -> list[str]:
    value = load(p).get(key)
    return [str(x).strip() for x in value if str(x).strip()] if isinstance(value, list) else []


def protected_extra(p=None) -> list[str]:
    return _names(p, "protected_extra")


def victims_extra(p=None) -> list[str]:
    return _names(p, "victims_extra")


def tiers_override(p=None) -> dict:
    """The numbers under `tiers.warn` and `tiers.crit`, in MB."""
    tiers = load(p).get("tiers")
    tiers = tiers if isinstance(tiers, dict) else {}
    return {level: {k: int(v) for k, v in tiers[level].items() if isinstance(v, (int, float)) and not isinstance(v, bool)}
            for level in ("warn", "crit") if isinstance(tiers.get(level), dict)}


def mem_total_mb() -> int:
    """All memory of this machine; 0 when the system does not say."""
    return int((plat.mem_probe() or {}).get("mem_total_mb") or 0)


__all__ = ["path", "load", "restore_enabled", "linger_wanted", "shed_mode", "kill_policy", "protected_extra", "victims_extra", "tiers_override", "mem_total_mb"]
