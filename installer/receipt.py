"""receipt.py: what the installer put on this machine, so that an update or an uninstall touches nothing else.

``state/install-receipt.json``: ``{"items": {"<kind>:<id>": {...}}}``. Kinds: ``tool`` (paths on PATH), ``mcp`` (hash of the
registered entry), ``plugin``, ``marketplace``, ``block`` (a marked block in a shell file), ``unit`` (systemd / launchd file),
``line`` (one setting in a file outside ~/.claude), ``files`` (hashes of a copy without git), ``commit`` (a version of the package
that was put into ~/.claude through git), ``backup``, ``linger``, ``place`` (the tools folder, when the user named one), ``link`` and
``folder`` (files and folders of theirs that were links before). ``removed``
and ``came-from`` are about the past. ``found: true`` marks what was there before us: we may update it, never remove it.
Pure standard library; a failed write never stops an install.
"""
from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path
from typing import Callable

_HOOKS = Path(__file__).resolve().parents[1] / "hooks"
if str(_HOOKS) not in sys.path:
    sys.path.insert(0, str(_HOOKS))
from lib import platform as plat  # noqa: E402


def path() -> Path:
    return plat.state_dir() / "install-receipt.json"


def items() -> dict[str, dict]:
    try:
        data = json.loads(path().read_text(encoding="utf-8"))
        return data["items"] if isinstance(data.get("items"), dict) else {}
    except (OSError, ValueError, AttributeError, KeyError):
        return {}


def _change(change: Callable[[dict], object]) -> None:
    """Hooks of open sessions write here too (the memory guard's service), so the file is read again under a lock each time. A row that
    got lost would be left behind by the uninstaller."""
    def apply(data: dict) -> dict:
        rows = data["items"] if isinstance(data.get("items"), dict) else {}
        change(rows)
        return {"items": rows}
    plat.locked_update(path(), apply)


def add(kind: str, name: str, **facts) -> None:
    now = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    _change(lambda rows: rows.update({f"{kind}:{name}": {**rows.get(f"{kind}:{name}", {}), **facts, "at": now}}))


def know(kind: str, name: str, **facts) -> None:
    """``add`` for what is ours by its own marker and may be older than this list (version 5 kept none); written once."""
    if get(kind, name) is None:
        add(kind, name, **facts)


def drop(kind: str, name: str) -> None:
    if get(kind, name) is not None:
        _change(lambda rows: rows.pop(f"{kind}:{name}", None))


def get(kind: str, name: str) -> dict | None:
    return items().get(f"{kind}:{name}")


def of(kind: str) -> dict[str, dict]:
    return {k.split(":", 1)[1]: v for k, v in items().items() if k.startswith(kind + ":")}


def from_v5() -> bool:
    """This machine ran a version without receipts; what that version installed counts as ours."""
    return get("came-from", "v5") is not None


def taken_away(kind: str, name: str) -> bool:
    """We removed it once. If it is there again, the user put it there, and it stays."""
    return get("removed", f"{kind} {name}") is not None


def version_of(tool: str) -> str:
    return str((get("tool", tool) or {}).get("folder") or "")
