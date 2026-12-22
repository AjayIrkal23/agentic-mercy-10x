#!/usr/bin/env python3
"""statusline.py — Claude Code status line: one line from the statusLine JSON on stdin.

    ◆ Opus 5.6 (medium) ultra │ agents: opus only │ ▰▰▰▰▱▱▱▱▱▱ 42% 168k │ $1.36 │ 5h 31% ↻18:40 │ ⎇ main +1 ~1 ?1 ↑1 │ ⏱ 12m │ +120 −34

``agents:`` shows what the owner set for the agents, a model mode, a model he does not want, or an effort (state/model-modes/sessions/<sid>.json,
lib/model_state). ``effort.level`` is what he picked for the session itself, so this is also where a level that he picks after his words shows first.
Behind the model stands the level that goes out: with the mercy mod his words count for the main session too, and Claude Code does not report that.
The bar is the way to the next compaction: since 2.1.336 Claude Code reports the percentage of the auto-compact window, not of
the model's window, so the tokens stand beside it. ``cache miss`` appears for an hour after Claude Code had to send the
conversation again uncached, with the cause it names. The weekly window shows from 50 %, or always as ``7d 42% ↻Tue`` when there is no 5-hour block
(verified Ultra accounts have only the weekly limit). Stdlib only, Python >= 3.10, any OS. Segments hide when their data is missing; bad input
prints ``◆ Claude`` and exits 0. Env: NO_COLOR, COLUMNS (drops segments right-to-left),
CLAUDE_STATUSLINE_CACHE_DIR (git cache, 5 s per directory; default $XDG_RUNTIME_DIR / temp).

OOM guard (docs/OOM-GUARD.md): ``mem 11G sw99% wf4`` from state/mem-pressure.json (droppable, hidden
when stale), a plan-tier suffix (``ultra``) and ``↓`` while the usage guard is active. Every 10 s it
writes state/session-bridge/<sid>.json and refreshes ``seen`` in state/live-sessions/<sid>.json.
The heartbeat replaces the whole ledger dict atomically instead of taking hooks/lib's locked_update:
importing hooks/lib would cost import time on every refresh, and the only other ledger writer is
hooks/session-ledger.py at session start/end (its SessionEnd delete wins either way). State dir:
CLAUDE_HOOK_STATE_DIR, else CLAUDE_CONFIG_DIR/state, else ~/.claude/state.
"""

from __future__ import annotations

import json
import os
import stat
import sys
import time
import zlib

SEP = " │ "
GIT_TTL = 5.0
GIT_STALE = 60.0  # a timed-out git may fall back on the last good summary for this long, no longer
GIT_TIMEOUT = 1.5 if os.name == "nt" else 0.5  # Windows git on NTFS is 3-5x slower
GIT_ARGV = ["git", "--no-optional-locks", "status", "--porcelain=v2", "--branch", "--ignore-submodules=dirty"]  # a module constant: a test seam
GREEN, YELLOW, RED, CYAN, PURPLE, DIM = 78, 220, 203, 117, 141, 245
MEM_STALE = 30.0  # state/mem-pressure.json older than this hides the memory segment
BRIDGE_EVERY = 10.0  # session bridge + ledger heartbeat refresh period


def _num(x):
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if v == v and abs(v) != float("inf") else None


def _get(d, *path):
    for k in path:
        d = d.get(k) if isinstance(d, dict) else None
    return d


def _text(x, limit=24):
    """Only what can be printed: whoever wrote the opened repository chose the names of its branches and agents, and an escape sequence steers the terminal."""
    return "".join(ch for ch in x if ch.isprintable()).strip()[:limit] or None if isinstance(x, str) else None


def _painter(on: bool):
    return (lambda code, s: f"\x1b[38;5;{code}m{s}\x1b[0m") if on else (lambda code, s: s)


def _level(pct: float) -> int:
    return GREEN if pct < 50 else YELLOW if pct < 80 else RED


def _state_dir() -> str:
    env = os.environ.get("CLAUDE_HOOK_STATE_DIR")
    if env:
        return env
    return os.path.join(os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude"), "state")


def _load_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


_TIER = {"pro": "pro", "max5": "max", "ultra": "ultra", "api": "api"}  # Anthropic's plan names


def seg_model(d, c):
    """The level is the one that goes out: after his words the mercy mod sends another one than Claude Code reports here."""
    name = _text(_get(d, "model", "display_name"), 40) or "Claude"
    eff, said = _text(_get(d, "effort", "level"), 12), _get(d, "_his", "said")
    if eff and said and os.environ.get("MERCY_MODEL_ROUTER") == d.get("session_id"):  # the mod is at work in this session
        eff = said if said != "usual" else "normal" if eff == "max" else eff
    bits = [f"◆ {name}" + (f" ({eff})" if eff else "")]
    tier = _load_json(os.path.join(_state_dir(), "plan-tier.json"))
    short = _TIER.get(tier.get("tier")) if isinstance(tier, dict) else None
    if short:
        bits.append(short)
    guard = _load_json(os.path.join(_state_dir(), "usage-guard.json"))
    if isinstance(guard, dict) and guard.get("active") is True:
        bits.append("↓")
    return c(CYAN, " ".join(bits)), True


def _safe(sid: str) -> str:
    return "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in sid)


def _hooks() -> str:
    """The hooks folder, importable from now on."""
    hooks = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "hooks")
    if hooks not in sys.path:
        sys.path.insert(0, hooks)
    return hooks


def _said_effort(sid, his, d, own):
    """The effort that his words ask for. When the session has another level than when he spoke, he has picked one since:
    lib/model_state (imported only then) ends the words for the hooks and the mod too."""
    if not his or not own:
        return _get(his, "level")
    name = str(_get(d, "model", "id") or "").lower()
    model = next((m for m in ("haiku", "sonnet", "opus", "fable") if m in name), "")
    if his.get("own") == f"{model}/{own}":
        return his.get("level")
    _hooks()
    from lib import model_state  # noqa: PLC0415
    return model_state.own_effort(sid, model, own)


def _plan_end(what: str) -> str:
    """` → opus` when he named a model that his plan does not reach."""
    if "fable" not in what:
        return ""
    tiers = _get(_load_json(os.path.join(_hooks(), "model-policy.json")), "tiers")
    block = _get(tiers, _get(_load_json(os.path.join(_state_dir(), "plan-tier.json")), "tier"))
    end = _get(_get(tiers, block) if isinstance(block, str) else block, "ceiling")
    return f" → {end}" if end and end != "fable" else ""


def _his(d) -> dict:
    """What he set, as lib/model_state stored it."""
    sid = _text(d.get("session_id"), 80)
    his = _load_json(os.path.join(_state_dir(), "model-modes", "sessions", f"{_safe(sid)}.json")) if sid else None
    return {"mode": _get(his, "active"), "said": _said_effort(sid, _get(his, "effort"), d, _text(_get(d, "effort", "level"), 12)), "least": _text(_get(his, "pin_effort")),
            "levels": _get(his, "levels", "of")}


def seg_agents(d, c):
    """What he set for the agents: `opus only`, `opus (project)`, `sonnet` for this task, `fable plan, opus rest`, `no haiku`, `max effort`, `max review`."""
    mode = _get(d, "_his", "mode")
    level = _get(d, "_his", "said") or ("max" if _get(d, "effort", "level") == "max" else _get(d, "_his", "least"))
    if not isinstance(mode, dict) or not _text(mode.get("model")) or mode.get("parts") == {}:
        what = ""
    elif isinstance(mode.get("parts"), dict):
        what = ", ".join(f"{m} {'rest' if r == '*' else r}" for r, m in mode["parts"].items())
    elif isinstance(mode.get("among"), list):
        what = " or ".join(map(str, mode["among"]))
    else:
        what = mode["model"] + {"only": " only", "project": " (project)"}.get(mode.get("scope"), "")
    no = [f"no {b['model']}" + (" (rest)" if b.get("but") else "" if "*" in b["roles"] else f" ({', '.join(b['roles'])})") for b in _get(mode, "no") or []]
    parts = [f"{x} {'rest' if who == '*' else who}" for who, x in (_get(d, "_his", "levels") or {}).items()]
    shown = ", ".join(filter(None, (what and what + _plan_end(what), *no, level and f"{level} effort", *parts)))
    return (c(YELLOW, f"agents: {shown}"[:60]), True) if shown else None


def seg_cache(d, c):
    """`cache miss tools changed` while the last miss is under an hour old."""
    at, cause = _num(_get(d, "prompt_cache", "last_miss_at")), _get(d, "prompt_cache", "last_miss_cause", "causes")
    if at is None or time.time() - at > 3600:
        return None
    named = _text(cause[0], 30) if isinstance(cause, list) and cause else None
    return c(YELLOW, "cache miss" + (f" {named.replace('_', ' ')}" if named else "")), False


def seg_mem(d, c):
    """OOM guard: `mem 11G sw99% wf4` from state/mem-pressure.json (hidden when stale or missing) and
    this launch's caps (state/launch-caps/<ppid>.json, written by bin/claude)."""
    st = _load_json(os.path.join(_state_dir(), "mem-pressure.json"))
    if not isinstance(st, dict) or st.get("unsupported"):
        return None
    ts, avail = _num(st.get("ts")), _num(st.get("mem_available_mb"))
    if ts is None or avail is None or time.time() - ts > MEM_STALE:
        return None
    sw = _num(st.get("swap_free_pct"))
    txt = f"mem {avail / 1024:.0f}G" + (f" sw{100 - sw:.0f}%" if sw is not None else "")
    caps = _load_json(os.path.join(_state_dir(), "launch-caps", f"{os.getppid()}.json"))
    wf = _num(caps.get("workflow_agents")) if isinstance(caps, dict) else None
    if wf:
        txt += f" wf{int(wf)}"
    return c({"crit": RED, "warn": YELLOW}.get(st.get("level"), GREEN), txt), False


def seg_context(d, c):
    pct = _num(_get(d, "context_window", "used_percentage"))
    if pct is None:
        return None
    cells = max(0, min(10, int(pct // 10)))
    tokens = _num(_get(d, "context_window", "total_input_tokens"))
    held = "" if not tokens else f" {tokens / 1e6:.1f}M" if tokens >= 999_500 else f" {tokens / 1000:.0f}k"
    return c(_level(pct), "▰" * cells + "▱" * (10 - cells) + f" {pct:.0f}%{held}"), True


def seg_cost(d, c):
    usd = _num(_get(d, "cost", "total_cost_usd"))
    return (c(DIM, f"${usd:.2f}"), True) if usd and usd >= 0.005 else None


def _hhmm(stamp, fmt="%H:%M"):
    """resets_at as local HH:MM; accepts epoch seconds (or ms) and ISO-8601 strings."""
    try:
        v = _num(stamp)
        if v is None and isinstance(stamp, str):
            from datetime import datetime
            v = datetime.fromisoformat(stamp.strip().replace("Z", "+00:00")).timestamp()
        return None if v is None else time.strftime(fmt, time.localtime(v / 1000 if v > 1e11 else v))
    except (ValueError, OverflowError, OSError):
        return None


def _weekday(stamp):
    """The weekly reset as a local weekday (``Tue``): the 7-day window resets days away."""
    return _hhmm(stamp, "%a")


def seg_limits(d, c):
    parts = []
    five = _num(_get(d, "rate_limits", "five_hour", "used_percentage"))
    if five is not None:
        when = _hhmm(_get(d, "rate_limits", "five_hour", "resets_at"))
        parts.append(c(_level(five), f"5h {five:.0f}%" + (f" ↻{when}" if when else "")))
    week = _num(_get(d, "rate_limits", "seven_day", "used_percentage"))
    if week is not None and (week >= 50 or five is None):  # verified Ultra: the weekly window is the only one
        when = _weekday(_get(d, "rate_limits", "seven_day", "resets_at")) if five is None else None
        parts.append(c(_level(week), f"7d {week:.0f}%" + (f" ↻{when}" if when else "")))
    return (" ".join(parts), False) if parts else None


def _cache_dir() -> str:
    base = os.environ.get("CLAUDE_STATUSLINE_CACHE_DIR")
    if base:
        return base
    run = os.environ.get("XDG_RUNTIME_DIR")
    if run:
        return os.path.join(run, "claude-statusline")
    who = os.getuid() if hasattr(os, "getuid") else os.environ.get("USERNAME", "user")
    tmp = os.environ.get("TMPDIR") or os.environ.get("TEMP") or os.environ.get("TMP")
    if not (tmp and os.path.isdir(tmp)):  # unset, or a dead drive: tempfile's writable fallback, imported only here
        import tempfile
        tmp = tempfile.gettempdir()
    return os.path.join(tmp, f"claude-statusline-{who}")


def _his_alone(folder: str) -> bool:
    """In a shared temporary folder anybody can make our folder first, to plant a text or to lead a write to another file."""
    if os.name == "nt" or os.environ.get("CLAUDE_STATUSLINE_CACHE_DIR"):  # his own temporary folder, or one he chose
        return True
    try:
        os.makedirs(folder, mode=0o700, exist_ok=True)
        st = os.lstat(folder)
    except OSError:
        return False
    return stat.S_ISDIR(st.st_mode) and st.st_uid == os.getuid() and not st.st_mode & 0o077


def _cache_path(cwd: str) -> str:
    k = cwd.encode("utf-8", "replace")  # crc32+adler32: no hashlib (its OpenSSL DLL costs ~10 ms on Windows)
    return os.path.join(_cache_dir(), f"{zlib.crc32(k):08x}{zlib.adler32(k):08x}.json")


def _parse_git(out: str):
    g = {"b": None, "ahead": 0, "behind": 0, "staged": 0, "mod": 0, "new": 0}
    oid = ""
    for line in out.splitlines():
        if line.startswith("# branch.oid "):
            oid = line[13:]
        elif line.startswith("# branch.head "):
            g["b"] = _text(line[14:], 250)
        elif line.startswith("# branch.ab "):
            a, b = line[12:].split()
            g["ahead"], g["behind"] = int(a[1:]), int(b[1:])
        elif line[:2] in ("1 ", "2 "):
            x, y = line[2], line[3]
            g["staged"] += x != "."
            g["mod"] += y != "."
        elif line.startswith("u "):
            g["mod"] += 1
        elif line.startswith("? "):
            g["new"] += 1
    if g["b"] == "(detached)":
        g["b"] = oid[:7]
    return g if g["b"] else None


def _kill_tree(p) -> None:
    """End git AND whatever it spawned (a fsmonitor hook, the `cmd\\git.exe` launcher's real git): a
    survivor holding the stdout pipe would make the next read wait for it (A3v2-01)."""
    import subprocess
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True, timeout=5,
                           creationflags=0x08000000)  # CREATE_NO_WINDOW
        else:
            import signal
            os.killpg(p.pid, signal.SIGKILL)  # git runs in its own session
    except Exception:  # noqa: BLE001 - already gone, no taskkill: p.kill() below still ends git itself
        pass
    try:
        p.kill()
    except OSError:
        pass


def _git_status(cwd: str):
    """git's porcelain summary, or None; raises TimeoutExpired after GIT_TIMEOUT with the whole tree
    killed. Not `subprocess.run(timeout=)`: on a timeout it kills only git, then waits for the pipe."""
    import subprocess
    try:
        # the one small module of the hooks that is loaded here: a repository can name programs that git starts, and this runs every few seconds
        sys.path.append(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "hooks"))
        from lib import safe_git
        p = subprocess.Popen(GIT_ARGV, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace",
                             env={**safe_git.env(cwd), "LC_ALL": "C"},
                             **({} if os.name == "nt" else {"start_new_session": True}))
    except Exception:  # noqa: BLE001 - no git, bad dir: the segment just hides
        return None
    try:
        out, _ = p.communicate(timeout=GIT_TIMEOUT)
        return _parse_git(out) if p.returncode == 0 else None
    except subprocess.TimeoutExpired:
        _kill_tree(p)
        try:
            p.communicate(timeout=1)  # the tree is dead, so the pipe is closed; never wait on a survivor
        except Exception:  # noqa: BLE001
            pass
        raise
    except Exception:  # noqa: BLE001 - unparsable output
        return None


def _store(path: str, entry: dict) -> None:
    tmp = f"{path}.{os.getpid()}"
    try:
        os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            json.dump(entry, f)
        os.replace(tmp, path)  # Windows: PermissionError while another process reads the file
    except OSError:
        try:
            os.remove(tmp)
        except OSError:
            pass


def git_info(cwd: str):
    """Cached (5 s, per directory) git summary dict, or None when not a repo. A git timeout keeps the
    last good summary instead of caching a miss, but only for GIT_STALE seconds (past that a frozen
    branch / dirty count would mislead), and re-stamps the entry so the 5 s TTL applies and the next
    refreshes do not each wait out GIT_TIMEOUT. `ok` = when the summary was last really obtained."""
    path, last, ok, now = _cache_path(cwd), None, 0.0, time.time()
    if not _his_alone(os.path.dirname(path)):  # no cache then
        try:
            return _git_status(cwd)
        except Exception:  # noqa: BLE001 - subprocess.TimeoutExpired
            return None
    try:
        with open(path, encoding="utf-8") as f:
            hit = json.load(f)
        last, ok = hit["g"], float(hit.get("ok", hit["t"]))
        if 0 <= now - hit["t"] < GIT_TTL:
            return last if now - ok < GIT_STALE else None
    except (OSError, ValueError, KeyError, TypeError):
        pass
    try:
        g = _git_status(cwd)
    except Exception:  # noqa: BLE001 - subprocess.TimeoutExpired
        _store(path, {"t": time.time(), "ok": ok, "g": last})
        return last if now - ok < GIT_STALE else None
    _store(path, {"t": time.time(), "g": g})
    return g


def seg_git(d, c):
    cwd = (_text(_get(d, "workspace", "current_dir"), 4096) or _text(d.get("cwd"), 4096)
           or _text(_get(d, "workspace", "project_dir"), 4096) or os.getcwd())
    g = git_info(cwd)
    if not g:
        return None
    bits = [f"⎇ {g['b']}"]
    for key, mark in (("staged", "+"), ("mod", "~"), ("new", "?"), ("ahead", "↑"), ("behind", "↓")):
        if g[key]:
            bits.append(f"{mark}{g[key]}")
    return c(PURPLE, " ".join(bits)), True


def seg_duration(d, c):
    ms = _num(_get(d, "cost", "total_duration_ms"))
    if not ms or ms < 1000:
        return None
    s = int(ms // 1000)
    txt = f"{s}s" if s < 60 else f"{s // 60}m" if s < 3600 else f"{s // 3600}h{s % 3600 // 60:02d}m"
    return c(DIM, f"⏱ {txt}"), False


def seg_lines(d, c):
    add = int(_num(_get(d, "cost", "total_lines_added")) or 0)
    rem = int(_num(_get(d, "cost", "total_lines_removed")) or 0)
    if not add and not rem:
        return None
    return f"{c(GREEN, f'+{add}')} {c(RED, f'−{rem}')}", False


def seg_mode(d, c):
    mode, name = _text(_get(d, "vim", "mode"), 12), _text(_get(d, "agent", "name"), 20)
    bits = ([f"vim {mode[0].upper()}"] if mode else []) + ([f"@{name}"] if name else [])
    return (c(DIM, " ".join(bits)), False) if bits else None


SEGMENTS = (seg_model, seg_agents, seg_context, seg_cost, seg_cache, seg_mem, seg_limits, seg_git, seg_duration, seg_lines, seg_mode)


def _bridge(d) -> None:
    """Every BRIDGE_EVERY s: state/session-bridge/<sid>.json (context, cost, five-hour and weekly numbers for
    the usage guard and context monitor) and a `seen` heartbeat in state/live-sessions/<sid>.json when that ledger
    entry exists, then lets lib/usage_guard flip state/usage-guard.json on this reading. Never raises."""
    sid = _text(d.get("session_id"), 80)
    if not sid:
        return
    safe, base = _safe(sid), _state_dir()
    path = os.path.join(base, "session-bridge", f"{safe}.json")
    try:
        if time.time() - os.stat(path).st_mtime < BRIDGE_EVERY:
            return
    except OSError:
        pass
    guard = login = None
    try:  # imported only on a bridge write (every BRIDGE_EVERY s)
        _hooks()
        from lib import usage_guard as guard  # noqa: PLC0415
        login = guard.login()
        old = _load_json(path)
        # a session open across an account switch keeps showing the old account's numbers until its next
        # answer: same weekly reset = same reading, so it keeps the login it was read under
        if isinstance(old, dict) and old.get("login") and old.get("seven_day_resets_at") is not None \
                and old["seven_day_resets_at"] == _get(d, "rate_limits", "seven_day", "resets_at"):
            login = old["login"]
    except Exception:  # noqa: BLE001 - the line never depends on the guard
        pass
    _store(path, {"login": login, "context_pct": _num(_get(d, "context_window", "used_percentage")),
                  "cost_usd": _num(_get(d, "cost", "total_cost_usd")),
                  "five_hour_pct": _num(_get(d, "rate_limits", "five_hour", "used_percentage")),
                  "five_hour_resets_at": _get(d, "rate_limits", "five_hour", "resets_at"),
                  "seven_day_pct": _num(_get(d, "rate_limits", "seven_day", "used_percentage")),
                  "seven_day_resets_at": _get(d, "rate_limits", "seven_day", "resets_at"),
                  "effort": _text(_get(d, "effort", "level"), 12), "ts": time.time()})
    ledger = os.path.join(base, "live-sessions", f"{safe}.json")
    cur = _load_json(ledger)
    if isinstance(cur, dict):
        cur["seen"] = time.time()
        _store(ledger, cur)
    try:  # flip state/usage-guard.json now, so the `↓` follows this very reading (only on a bridge write)
        guard.state()
    except Exception:  # noqa: BLE001 - the line never depends on the guard
        pass


def _width(s: str) -> int:
    out, skip = 0, False
    for ch in s:
        if ch == "\x1b":
            skip = True
        elif skip:
            skip = ch != "m"
        else:
            out += 1
    return out


def render(d: dict, color: bool, columns: int | None) -> str:
    c = _painter(color)
    try:
        d = {**d, "_his": _his(d)}
    except Exception:  # noqa: BLE001 - then the line shows what Claude Code reports
        pass
    segs = []
    for fn in SEGMENTS:
        try:
            r = fn(d, c)
        except Exception:  # noqa: BLE001 - one bad field must not blank the line
            r = None
        if r:
            segs.append(list(r))
    while columns and sum(_width(t) for t, _ in segs) + len(SEP) * (len(segs) - 1) > columns:
        drop = next((i for i in range(len(segs) - 1, -1, -1) if not segs[i][1]), None)
        if drop is None:
            break
        del segs[drop]
    return c(DIM, SEP).join(t for t, _ in segs)


def main() -> int:
    try:
        getattr(sys.stdout, "reconfigure", lambda **_: None)(  # Windows: cp1252 chokes on ▰, text mode writes \r\n
            encoding="utf-8", errors="replace", newline="\n")  # a lone surrogate prints `?`, never a traceback
        try:
            d = json.loads(sys.stdin.buffer.read().decode("utf-8-sig", "replace"))  # PowerShell pipes add a BOM
        except ValueError:
            d = {}
        cols = os.environ.get("COLUMNS", "")
        if isinstance(d, dict):
            try:
                _bridge(d)  # before render: the usage-guard arrow reads what the bridge just evaluated
            except Exception:  # noqa: BLE001 - the bridge never blanks the line
                pass
        line = render(d if isinstance(d, dict) else {}, not os.environ.get("NO_COLOR"),
                      int(cols) if cols.isdigit() else None)
    except Exception:  # noqa: BLE001
        line = ""
    sys.stdout.write((line or "◆ Claude") + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
