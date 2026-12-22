"""plugins.py: the Claude Code plugins of the package, each marketplace held at a commit somebody read.

A marketplace is added as ``owner/repo#<commit>`` (Claude Code 2.1.324 or later), so a new machine gets the reviewed code
and not whatever was pushed today. Claude Code ignores a marketplace, and with it its plugins, when it is registered from
another source than settings.json names; so the settings are rendered first, and one that differs is added again. An installed
plugin whose recorded commit differs from the pin is installed again; its data folder stays. What the user switched off,
removed or took from a marketplace of their own under the same name stays that way, and a plugin that no longer belongs to
the package goes only when an earlier version of ours installed it. Pure standard library.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
for _p in (str(_HERE), str(_HERE.parent / "hooks")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from lib import platform as plat  # noqa: E402
import claude_code  # noqa: E402
import places  # noqa: E402
import receipt  # noqa: E402


def wanted(manifest: dict) -> list[dict]:
    """The plugins for this machine: a language server's plugin only where its language is."""
    return [p for p in manifest["plugins"]["install"] if not p.get("only_if") or places.which(p["only_if"])]


def _source(m: dict) -> dict:
    return {"source": "github", "repo": m["repo"], **({"ref": m["commit"]} if m.get("commit") else {})}


def settings_keys(manifest: dict) -> dict:
    """What settings.json says about plugins (``render`` asks here, so the list exists once)."""
    markets = {m["id"]: {"source": _source(m), "autoUpdate": False} for m in manifest["plugins"]["marketplaces"] if m.get("commit")}
    return {"enabledPlugins": {p["id"]: p.get("enabled", True) for p in wanted(manifest)}, "extraKnownMarketplaces": markets}


def managed(manifest: dict) -> list[tuple[dict, dict]]:
    """(plugin, its marketplace) that are ours to look after: not those from a source the user declared under the same name."""
    said = _json("settings.json").get("extraKnownMarketplaces") or {}
    markets = {m["id"]: m for m in manifest["plugins"]["marketplaces"] if (said.get(m["id"]) or {}).get("source") in (None, _source(m))}
    return [(p, markets[mid]) for p in wanted(manifest) if (mid := p["id"].split("@")[1]) in markets]


def _claude(*args: str, timeout: int = 300) -> subprocess.CompletedProcess:
    exe = claude_code.real()
    return plat.run([exe, "plugin", *args], timeout=timeout, stdin_devnull=True) if exe else subprocess.CompletedProcess(args, 127, "", "")


def listed() -> dict[str, dict] | None:
    """``claude plugin list --json`` by id (it also names plugins that do not load); None when it cannot be read."""
    try:
        rows = json.loads(_claude("list", "--json", timeout=60).stdout or "null")
        return {p["id"]: p for p in rows}
    except (ValueError, TypeError, KeyError):
        return None


def _json(name: str) -> dict:
    try:
        data = json.loads((plat.claude_dir() / name).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def installed_commit(plugin: str) -> str:
    rows = (_json("plugins/installed_plugins.json").get("plugins") or {}).get(plugin) or [{}]
    return str(rows[0].get("gitCommitSha") or "")


def _registered(m: dict, known: dict) -> bool:
    here = (known.get(m["id"]) or {}).get("source") or {}
    return m["id"] in known and (not m.get("commit") or {k: here.get(k) for k in _source(m)} == _source(m))


def _tail(cp) -> str:
    return ((cp.stderr or cp.stdout or "").strip().splitlines() or [f"rc={cp.returncode}"])[-1][:140]


def ensure(manifest: dict, *, dry_run: bool = False) -> list[tuple[str, str]]:
    have = listed() if claude_code.real() else None
    if have is None:
        return [("plugins", "WOULD-INSTALL" if dry_run else "WARN(claude plugin list gave no answer)")]
    known, rows, ours = _json("plugins/known_marketplaces.json"), [], managed(manifest)
    stale = {p["id"] for p, m in ours if p["id"] in have and m.get("commit") and installed_commit(p["id"]) not in ("", m["commit"])}
    needed = {m["id"]: m for p, m in ours if p["id"] in have or not receipt.get("plugin", p["id"])}  # not what the user removed
    for m in needed.values():
        if _registered(m, known) and not any(p.split("@")[1] == m["id"] for p in stale):
            continue
        source = m["repo"] + (f"#{m['commit']}" if m.get("commit") else "")
        if dry_run:
            rows.append((m["id"], f"WOULD-ADD {source[:60]}"))
            continue
        cp = _claude("marketplace", "add", source)
        if cp.returncode == 0:
            receipt.add("marketplace", m["id"], commit=m.get("commit", ""))
        rows.append((m["id"], "ADDED" if cp.returncode == 0 else f"WARN({_tail(cp)})"))
    for pid, on in [(p["id"], p.get("enabled", True)) for p, _ in ours]:
        if pid in have and pid not in stale:
            if not dry_run and not receipt.get("plugin", pid):
                receipt.add("plugin", pid, found=not receipt.from_v5())
            continue
        if pid not in have and receipt.get("plugin", pid):
            rows.append((pid, "SKIP(you removed it)"))
            continue
        if dry_run:
            rows.append((pid, "WOULD-UPDATE" if pid in stale else "WOULD-INSTALL"))
            continue
        if pid in stale:  # the same version number with other code: `update` would not see it
            receipt.drop("plugin", pid)
            _claude("uninstall", pid, "--scope", "user", "--keep-data")
        cp = _claude("install", pid, "--scope", "user")
        if cp.returncode == 0 and not have.get(pid, {"enabled": on}).get("enabled"):  # an install always switches it on
            cp = _claude("disable", pid, "--scope", "user")
        if cp.returncode == 0:
            receipt.add("plugin", pid)
        rows.append((pid, ("UPDATED" if pid in stale else "INSTALLED") if cp.returncode == 0 else f"WARN({_tail(cp)})"))
    rows = rows or [("plugins", f"PRESENT ({len(ours)})")]
    return rows + retire(manifest, have, known, dry_run=dry_run)


def _by_us(kind: str, name: str) -> bool:
    """Ours by receipt, or this machine ran version 5, which installed its whole list."""
    return bool(receipt.get(kind, name)) or (receipt.from_v5() and not receipt.taken_away(kind, name))


def retire(manifest: dict, have: dict, known: dict, *, dry_run: bool) -> list[tuple[str, str]]:
    rows = []
    for pid in manifest["retired"]["plugins"]:
        if pid not in have or not _by_us("plugin", pid):
            continue
        cp = None if dry_run else _claude("uninstall", pid, "--scope", "user", "--keep-data")
        if cp is not None and cp.returncode == 0:
            receipt.drop("plugin", pid)
            receipt.add("removed", f"plugin {pid}")
        rows.append((pid, "WOULD-REMOVE" if cp is None else "REMOVED (its data stays)" if cp.returncode == 0 else f"WARN({_tail(cp)})"))
    left = {str(p).split("@")[1] for p in (listed() or have if not dry_run else have)} if rows else set()
    for mid in manifest["retired"]["marketplaces"]:
        if mid not in known or not _by_us("marketplace", mid) or (mid in left and not dry_run):
            continue  # a marketplace the user also takes other plugins from stays
        cp = None if dry_run else _claude("marketplace", "remove", mid)
        if cp is not None and cp.returncode == 0:
            receipt.drop("marketplace", mid)
            receipt.add("removed", f"marketplace {mid}")
        rows.append((mid, "WOULD-REMOVE" if cp is None else "REMOVED" if cp.returncode == 0 else f"WARN({_tail(cp)})"))
    return rows
