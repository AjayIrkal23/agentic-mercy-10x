"""mcps.py: the MCP servers of the package in Claude Code's own store (user scope, ``~/.claude.json``).

``manifest.json`` ``mcp_servers`` holds each server as the entry Claude Code should have. An entry that differs is replaced
only when it is ours: its hash stands in the receipt, or (machines of version 5, which had none) it matches ``ours``, the exact
form that version registered. An entry the user changed or made stays and is reported. Servers under ``retired`` go the same
way. Everything is written through ``claude mcp``, with the JSON on standard input, so no key shows up in a process
list. Inside a Claude Code session, which the daily run is, the program refuses that: there an entry without a key goes as an
argument, and one that holds a key stays as it is until a run from a normal terminal. The refusal protects the user, so it is
not got around. Environment values never reach a message. Pure standard library.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
for _p in (str(_HERE), str(_HERE.parent / "hooks")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from lib import platform as plat  # noqa: E402
import claude_code  # noqa: E402
import deps  # noqa: E402
import detect  # noqa: E402
import excalidraw_setup  # noqa: E402
import node_js  # noqa: E402
import places  # noqa: E402
import receipt  # noqa: E402

# what may not stand on a command line, which everybody on the machine can read while it runs
_SECRET = re.compile(r"(?i)key|token|secret|passw|bearer|auth|credential|://[^/\s]*@|\?")
NEEDS_TERMINAL = "WARN(cannot be passed on from inside Claude Code, as with a key: run the installer in a normal terminal)"


def config_file() -> Path:
    """Claude Code's global file: beside another config folder, else ``~/.claude.json``."""
    cfg = os.environ.get("CLAUDE_CONFIG_DIR")
    if cfg and Path(cfg).resolve() != (Path.home() / ".claude").resolve():
        return Path(cfg) / ".claude.json"
    return Path.home() / ".claude.json"


def live() -> dict[str, dict]:
    try:
        servers = json.loads(config_file().read_text(encoding="utf-8")).get("mcpServers")
        return servers if isinstance(servers, dict) else {}
    except (OSError, ValueError, AttributeError):
        return {}


def text_of(entry: dict) -> str:
    """What the entry runs, and the names of its variables (never their values)."""
    parts = [entry.get("command"), *(entry.get("args") or []), entry.get("url")]
    return " ".join([str(p) for p in parts if p] + [f"env:{k}" for k in sorted(entry.get("env") or {})])


def _hash(entry: dict) -> str:
    return hashlib.sha256(json.dumps(entry, sort_keys=True).encode()).hexdigest()[:16]


def is_ours(name: str, entry: dict, pattern: str) -> bool:
    """By its hash in the receipt. Without a row there the form decides, but only on a machine of version 5, which wrote no receipt, or when the entry leads
    into our own folders: the address of context7 is the same for everybody, and a stranger's entry with their key was taken for ours."""
    if known := receipt.get("mcp", name):
        return known.get("hash") == _hash(entry)
    runs = text_of(entry)
    inside = any(d in runs.replace("\\", "/") for d in ((plat.claude_dir() / "hooks").as_posix(), places.tools_dir().as_posix()))
    return (inside or receipt.from_v5()) and bool(re.search(pattern, runs))


def tokens() -> dict[str, str]:
    env = detect.detect()
    return {"PYTHON": env.python, "NODE": node_js.path(), "NPM": (deps.npm_folder() / "node_modules").as_posix(),
            "CLAUDE_DIR": plat.claude_dir().as_posix(), "OLLAMA_URL": plat.ollama_url()}


def fill(value, subs: dict):
    if isinstance(value, dict):
        return {k: fill(v, subs) for k, v in value.items()}
    if isinstance(value, list):
        return [fill(v, subs) for v in value]
    if not isinstance(value, str):
        return value
    if m := re.fullmatch(r"\{BIN:([\w.-]+)\}", value):  # an absolute path: an app started from the desktop has a short PATH
        return places.which(m.group(1)) or m.group(1)
    for k, v in subs.items():
        value = value.replace("{" + k + "}", v)
    return value


def _key(srv: dict, have: dict | None) -> str:
    """The API key of a hosted server: from this process, else from the entry that is there now."""
    var = srv.get("bearer")
    if not var:
        return ""
    old = str(((have or {}).get("headers") or {}).get("Authorization") or "").removeprefix("Bearer ")
    return os.environ.get(var) or ((have or {}).get("env") or {}).get(var) or old


def desired(srv: dict, have: dict | None, subs: dict | None = None) -> dict:
    entry = fill(srv["entry"], subs or tokens())
    entry.setdefault("type", "stdio")
    entry["alwaysLoad"] = bool(srv.get("alwaysLoad"))
    if key := _key(srv, have):
        entry["headers"] = {**entry.get("headers", {}), "Authorization": f"Bearer {key}"}
    if have and entry["type"] == "stdio" and have.get("env"):  # what the user added to a server of ours stays
        entry["env"] = {**{k: v for k, v in have["env"].items() if k not in srv.get("drop_env", [])}, **entry.get("env", {})}
    return entry


def same(have: dict, want: dict) -> bool:
    keys = ("command", "args", "url", "headers", "env", "alwaysLoad")
    return all((have.get(k) or None) == (want.get(k) or None) for k in keys)


def in_session() -> bool:
    """Claude Code marks what it starts, hooks too, and then takes no server on standard input (seen with 2.1.358)."""
    return bool(os.environ.get("CLAUDECODE") or os.environ.get("CLAUDE_CODE_CHILD_SESSION"))


def _open(entry: dict, ours: dict) -> bool:
    """Nothing in ``entry`` that other users of the machine may not read. ``ours``: what the package ships, which is public."""
    env, shipped = entry.get("env") or {}, ours.get("env") or {}
    if {k for k, v in entry.items() if v} - {"type", "command", "args", "url", "env", "alwaysLoad"} or set(env) - set(shipped):
        return False  # a header, or a variable the user added
    known = [*(ours.get("args") or []), ours.get("url")]  # a file's path is no key, although a user's name in it may read like one
    words = [w for w in [*(entry.get("args") or []), entry.get("url")] if w and w not in known and not os.path.isabs(str(w))]
    return not any(_SECRET.search(str(w)) for w in [*words, *(f"{k}={v}" for k, v in env.items() if shipped[k] != v)])


def _can_add(name: str, entry: dict, ours: dict) -> bool:
    """In a session only the command line is left: not for a key, and not where cmd.exe would garble the JSON (Windows)."""
    if not in_session():
        return True
    return _open(entry, ours) and plat.passes_cmd_exe([claude_code.real() or "claude", "mcp", "add-json", name, json.dumps(entry)])


def _claude(*args: str, stdin: str = "") -> int:
    exe = claude_code.real()
    if not exe:
        return 127
    if not stdin:  # `plat.run` quotes an argument for a command script of Windows
        return plat.run([exe, "mcp", *args], timeout=60, stdin_devnull=True).returncode
    try:
        return subprocess.run([exe, "mcp", *args], input=stdin, capture_output=True, encoding="utf-8", errors="replace",
                              timeout=60, check=False, **plat.no_window_kwargs()).returncode
    except (OSError, subprocess.SubprocessError):
        return 1


def _add(name: str, entry: dict) -> bool:
    """The caller has asked ``_can_add``."""
    text = json.dumps(entry)
    last, stdin = (text, "") if in_session() else ("-", text)
    if _claude("add-json", "--scope", "user", name, last, stdin=stdin) != 0:
        return False
    receipt.add("mcp", name, hash=_hash(live().get(name) or entry))
    return True


def _replace(name: str, new: dict, old: dict, ours: dict, *, dry_run: bool) -> str:
    if not (_can_add(name, new, ours) and _can_add(name, old, ours)):
        return NEEDS_TERMINAL  # never remove what cannot be added again: the new entry, or the old one when that is refused
    if dry_run:
        return "WOULD-UPDATE"
    if _claude("remove", "--scope", "user", name) != 0:
        return "WARN(could not remove the old entry; unchanged)"
    receipt.drop("mcp", name)  # so that a server lost in between comes back with the next run
    if _add(name, new):
        return "UPDATED (from the next session on)"
    return "WARN(not accepted; the old entry is back)" if _add(name, old) else "FAIL(unregistered; the next run adds it)"


def _switched_off(name: str, have: dict | None, pattern: str, *, dry_run: bool) -> list[tuple[str, str]]:
    """The entry we registered goes with the switch, and comes back with it: without the row in the receipt it does not count as removed."""
    if not have or (receipt.get("mcp", name) or {"found": True}).get("found") or not is_ours(name, have, pattern):
        return []
    if dry_run:
        return [(name, "WOULD-REMOVE (the whiteboard is switched off)")]
    if _claude("remove", "--scope", "user", name) != 0:
        return [(name, "WARN(could not remove it)")]
    receipt.drop("mcp", name)
    return [(name, "REMOVED (the whiteboard is switched off)")]


def ensure(*, dry_run: bool = False) -> list[tuple[str, str]]:
    manifest, servers, subs = deps.load_manifest(), live(), tokens()
    rows: list[tuple[str, str]] = []
    if not dry_run and any("entry" in row for row in receipt.of("removed").values()):  # 6.0 wrote it down with the user's keys; nothing ever read it
        receipt._change(lambda items: [row.pop("entry", None) for key, row in items.items() if key.startswith("removed:")])
    if not claude_code.real() and not dry_run:
        return [("mcp", "SKIP(no claude program)")]
    for srv in manifest["mcp_servers"]:
        name, have = srv["name"], servers.get(srv["name"])
        if places.os_name() not in srv.get("systems", ["linux", "darwin", "windows"]):
            continue
        if srv.get("needs") and not places.which(srv["needs"]) and not dry_run:
            rows.append((name, f"SKIP({srv['needs']} is not installed)"))
            continue
        if name == "excalidraw" and (why := excalidraw_setup.blocked()):  # the whiteboard's own rows say why
            rows += _switched_off(name, have, srv["ours"], dry_run=dry_run) if why == "off" else []
            continue
        want, ours = desired(srv, have, subs), fill(srv["entry"], subs)
        if have is None and receipt.get("mcp", name):
            rows.append((name, "SKIP(you removed it)"))
        elif have is None and not _can_add(name, want, ours):  # also dry: the doctor must not fail what no run in a session can do
            rows.append((name, NEEDS_TERMINAL))
        elif have is None:
            rows.append((name, "WOULD-ADD" if dry_run else "ADDED" if _add(name, want) else "WARN(claude mcp add failed)"))
        elif same(have, want):
            if not dry_run and not receipt.get("mcp", name):
                receipt.add("mcp", name, hash=_hash(have), found=not receipt.from_v5())
            rows.append((name, "PRESENT"))
        elif not is_ours(name, have, srv["ours"]):
            rows.append((name, "KEPT (you changed this entry)" if receipt.get("mcp", name) else "KEPT (yours)"))
        else:
            rows.append((name, _replace(name, want, have, ours, dry_run=dry_run)))
    return rows + retire(manifest, servers, dry_run=dry_run)


def retire(manifest: dict, servers: dict, *, dry_run: bool) -> list[tuple[str, str]]:
    rows = []
    for old in manifest["retired"]["mcp"]:
        name, have = old["name"], servers.get(old["name"])
        # removed once, so theirs now; but a row again means an older installer of ours added it, on the way back (`self_update`)
        theirs = receipt.taken_away("mcp", name) and not receipt.get("mcp", name)
        if have is None or theirs or not is_ours(name, have, old["ours"]):
            continue
        if dry_run:
            rows.append((name, f"WOULD-REMOVE ({old['why']})"))
        elif _claude("remove", "--scope", "user", name) == 0:
            receipt.drop("mcp", name)
            receipt.add("removed", f"mcp {name}", why=old["why"])  # never the entry: the user's keys can be in it
            rows.append((name, f"REMOVED ({old['why']})"))
        else:
            rows.append((name, "WARN(could not remove it)"))
    return rows
