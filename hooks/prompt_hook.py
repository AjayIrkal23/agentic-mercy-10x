#!/usr/bin/env python3
"""prompt_hook.py: runs once per prompt (UserPromptSubmit) and is silent on most of them.

It stores what the owner's words set: the model mode and the effort (`lib/model_intent.py`) and the turn profile
`state/<session>.turn.json`:

  {"ts", "critical": [kinds in this prompt], "task": {"id", "critical", "model"}, "attachments": n, "said": [...],
   "wake": {"at": how far the transcript was read, "texts": [hashes of prompts that Claude scheduled for itself]}}

`task` lives across follow-ups (`prompt_text.moves`): a prompt of a few words, or one that opens with "also", belongs to the
running task and can only add to it. A go-ahead, a status question, a paste without words of his own and machine text change
nothing. A wake-up or a /loop comes in like a prompt of his, but Claude wrote it, so it counts as machine text.

It prints at most three facts, each something the model cannot see: the model mode or the effort when it changed, a new critical
mark, a media service that waits for a login, a database server connected to this repository. It names no skills,
agents or tools, with one exception that the owner ordered (docs/DIRECTIVES.md): a prompt with work in it, so no go-ahead and no
question, gets the line that asks for `sequentialthinking`. `prompt_hook.config.json` can switch on one more, the agent hint
(`lib/agent_hint.py`).
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
from pathlib import Path

HOOKS = Path(__file__).resolve().parent
if str(HOOKS) not in sys.path:
    sys.path.insert(0, str(HOOKS))

from lib import prompt_text  # noqa: E402

MAX_FACTS = 3
THINK = "Work with more than one step starts with `sequentialthinking`: one call per step, saying what it settles."  # never "think it through": see that server
KIND_TEXT = {"production": "a change on production", "migration": "a data migration", "deletion": "a deletion",
             "payment": "money rules", "access": "login or permissions"}
LOOK_MAX = 512 << 20  # of a transcript, when a session goes on that has no profile yet (2 s from a cold disk)
SCHEDULERS = ("CronCreate", "ScheduleWakeup")
# Strings on purpose: `re` compiles them on first use, and machine text needs none.
_ASSET = (r"\b(?:generate|create|make|design|render|produce|animate|draw)\b(?: \S+){0,6}? (?:images?|photos?|pictures?|illustrations?|logos?"
          r"|thumbnails?|videos?|animations?|3d models?|music|voice ?overs?|sound effects?|clips?|films?|reels?)\b")
_SCHEMA = (r"\b(?:rls|row[- ]level security|(?:db|database|mongo(?:db)?|postgres|supabase|table|collection) (?:schema|index(?:es)?|polic(?:y|ies)"
           r"|columns?|fields?)|schema (?:of|for)|missing index(?:es)?|add (?:an )?index|index(?:es)? (?:on|for)|query plan|slow quer(?:y|ies)"
           r"|foreign keys?|aggregation pipeline|(?:which|what) (?:tables?|columns?|collections?|fields?))\b")
_DATABASES = r"(?i)supabase|mongo|postgres|mysql|clickhouse"


def _json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _quietly(fn, default=None):
    """The value of ``fn()``. One broken part must not cost the others."""
    try:
        return fn()
    except Exception:  # noqa: BLE001
        return default


# --- the turn profile ----------------------------------------------------------------------------------------------- #
def _profile_path(sid: str) -> Path:
    from lib import platform as plat
    return plat.state_dir() / ("".join(c if c.isalnum() or c in "-_" else "_" for c in sid)[:120] + ".turn.json")


def _load(path: Path) -> dict:
    old = _json(path)
    task, said, wake = old.get("task"), old.get("said"), old.get("wake")
    return {**old, "task": task if isinstance(task, dict) else {}, "said": said if isinstance(said, list) else [], "wake": wake if isinstance(wake, dict) else {}}


def _save(path: Path, profile: dict) -> None:
    """Replaced in one step, without waiting for the disk: a lost profile costs one repeated line."""
    from lib import platform as plat
    tmp = path.with_name(f"{path.name}.{os.getpid()}")
    try:
        tmp.write_text(json.dumps(profile), encoding="utf-8")
        plat.replace_file(tmp, path)
    except OSError:
        pass


def next_task(old: dict, new: bool, critical: list[str], model: str | None) -> dict:
    """The running task when this prompt belongs to it, else a new one. A task only gains critical kinds."""
    task = dict(old) if old.get("id") and not new else {"id": f"{time.time_ns() // 1000:x}"}
    return {**task, "critical": sorted({*(task.get("critical") or []), *critical}), "model": model}


# --- prompts that Claude scheduled --------------------------------------------------------------------------------------- #
def _hash(prompt: object) -> str:
    import hashlib
    return hashlib.sha256(" ".join(str(prompt or "").split()).encode("utf-8", "replace")).hexdigest()[:12]


def _wakeups(transcript: str, wake: dict) -> dict:
    """What `wake` holds after a look at the rows that the transcript gained since the last prompt."""
    import mmap
    texts = list(wake.get("texts") or [])
    with open(transcript, "rb") as fh, mmap.mmap(fh.fileno(), 0, access=mmap.ACCESS_READ) as rows:
        size, at = rows.rfind(b"\n") + 1, int(wake.get("at") or 0)  # a row that is being written counts next time
        start = max(at if at <= size else 0, size - LOOK_MAX)
        for tool in SCHEDULERS:
            named = b'"name":"%s"' % tool.encode()
            i = rows.find(named, start, size)
            while i >= 0:
                end = rows.find(b"\n", i)
                message = _quietly(lambda: json.loads(rows[rows.rfind(b"\n", 0, i) + 1:end])["message"]["content"], [])
                texts += [_hash((b.get("input") or {}).get("prompt")) for b in message if isinstance(b, dict) and b.get("name") == tool]
                i = rows.find(named, end, size)
    return {"at": size, "texts": list(dict.fromkeys(texts))[-300:]}


def _at_work(transcript: str) -> bool:
    """Claude has not finished its turn: the last thing it wrote, no longer than six hours ago, calls a tool. What he says then is about that work."""
    from lib import turns
    row = next((r for line in turns.lines_back(transcript) if b'"type":"assistant"' in line and not (r := json.loads(line)).get("isSidechain")), {})
    when = turns.to_aware(row.get("timestamp"))
    return (row.get("message") or {}).get("stop_reason") == "tool_use" and bool(when) and time.time() - when.timestamp() < 21_600


# --- servers ---------------------------------------------------------------------------------------------------------- #
def _needs_login() -> set[str]:
    from lib import platform as plat
    return set(_json(plat.claude_dir() / "mcp-needs-auth-cache.json"))


def _waiting_media(own: str) -> list[str]:
    asks = bool(re.search(_ASSET, own))
    if not asks and "higgsfield" not in own and "openart" not in own:
        return []
    waiting = " ".join(_needs_login()).lower()
    return [n for n in ("Higgsfield", "OpenArt") if n.lower() in waiting and (n.lower() in own or asks and n == "Higgsfield")]


def _databases(cwd: str) -> list[str]:
    from lib import repo_context
    folder = os.environ.get("CLAUDE_CONFIG_DIR")
    projects = _json((Path(folder) if folder else Path.home()) / ".claude.json").get("projects") or {}
    projects = {key.replace("\\", "/"): entry for key, entry in projects.items()}  # Windows writes both kinds of slash
    names, off = set(), _needs_login()
    for root in dict.fromkeys(str(x) for x in (repo_context.git_root(cwd), cwd) if x):  # projects are keyed by the launch folder
        entry = projects.get(root.replace("\\", "/")) or {}
        names |= set(entry.get("mcpServers") or {}) | set(_json(Path(root) / ".mcp.json").get("mcpServers") or {})
        off |= {*(entry.get("disabledMcpServers") or []), *(entry.get("disabledMcpjsonServers") or [])}
    return sorted(n for n in names - off if re.search(_DATABASES, n))


# --- what it says ------------------------------------------------------------------------------------------------------ #
def _hint(own: str, task: dict, images: int, follow_up: bool) -> str:
    if not _json(HOOKS / "prompt_hook.config.json").get("agent_hint"):
        return ""
    from lib import agent_hint
    return agent_hint.line(own, task, asked_only=all(asked for _, asked in prompt_text.clauses(own)), images=images, follow_up=follow_up)


def facts(payload: dict) -> list[str]:
    text = str(payload.get("prompt") or "")
    if not text.strip() or prompt_text.is_machine_text(text):
        return []
    sid, cwd = str(payload.get("session_id") or ""), str(payload.get("cwd") or "")
    dry = not sid or bool(os.environ.get("CLAUDE_HOOK_DOCTOR")) and not os.environ.get("CLAUDE_HOOK_STATE_DIR")
    path = _profile_path(sid)
    old = _load(path) if not dry else {"task": {}, "said": []}
    seen, transcript = old.get("wake") or {}, payload.get("transcript_path")
    wake = _quietly(lambda: _wakeups(str(transcript), seen), seen) if transcript and os.path.isfile(str(transcript)) else seen
    looked = not dry and wake != seen
    if wake.get("texts") and _hash(text) in wake["texts"]:
        if looked:
            _save(path, {**old, "wake": wake})
        return []
    from lib import critical_words, model_intent, transcript_wait
    if not dry:
        _quietly(lambda: transcript_wait.heard(payload))
    busy = bool(transcript) and _quietly(lambda: _at_work(str(transcript)), False)
    mode = _quietly(lambda: model_intent.active(sid, cwd) if dry else model_intent.note_prompt(sid, cwd, text, busy)) or {}
    own = prompt_text.plain(prompt_text.own_words(text))
    critical = _quietly(lambda: critical_words.find_in(own), [])
    step = _quietly(lambda: prompt_text.moves(text), "new")
    out, new, said = [], {}, list(old["said"])

    def once(key: str, line: str) -> None:
        if key not in said:
            said.append(key)
            out.append(line)

    if mode.get("changed"):
        out.append(model_intent.describe(mode))
        said.append("mode")
    elif mode.get("scope") in ("only", "project", "part", "ban"):  # set in an earlier session or for the whole repository
        once("mode", model_intent.describe(mode))
    if mode.get("effort"):
        out.append(model_intent.describe_effort(mode["effort"], mode.get("effort_until")))
    if mode.get("open"):  # he names a model or a level, and only the lead can tell what he means
        out.append(model_intent.describe_open(mode["open"], mode["force"]))
    if critical or step:
        files = payload.get("attachments")
        images = len(files) if isinstance(files, list) else len(re.findall(r"\[Image #\d+\]", text))
        task = next_task(old["task"], step == "new", critical, mode.get("model"))
        same = task["id"] == old["task"].get("id")
        added = [KIND_TEXT[k] for k in critical if not same or k not in (old["task"].get("critical") or [])]
        if added:
            out.append(f"This task is marked critical: {', '.join(added)}.")
        out.append(_quietly(lambda: _hint(own, task, images, same), ""))
        new = {"ts": round(time.time(), 3), "critical": critical, "task": task, "attachments": images}
    for name in _quietly(lambda: _waiting_media(own), []):
        once(f"login:{name}", f"{name} waits for a login by the owner, so its tools fail until then.")
    if re.search(_SCHEMA, own):
        for name in _quietly(lambda: _databases(cwd), []):
            once(f"db:{name}", f"The database server {name} is connected to this repository; its tools show the real schema.")
    if not dry and (new or looked or said != old["said"]):
        _save(path, {**old, **new, "said": list(dict.fromkeys(said)), "wake": wake})
    return [line for line in out if line][:MAX_FACTS] + ([THINK] if step else [])


def main() -> int:
    try:
        raw = sys.stdin.buffer.read().decode("utf-8", "replace") if hasattr(sys.stdin, "buffer") else sys.stdin.read()
        payload = json.loads(raw or "{}")
        lines = facts(payload) if isinstance(payload, dict) else []
    except Exception as exc:  # noqa: BLE001 - a prompt never waits for this hook
        print(f"prompt_hook: {type(exc).__name__}: {exc}", file=sys.stderr)
        lines = []
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": "\n".join(lines)}} if lines else {}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
