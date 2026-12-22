#!/usr/bin/env python3
"""prompt_replay.py: what would the prompt hook have said to this machine's real prompts?

  python3 scripts/prompt_replay.py                        all prompts of history.jsonl and the transcripts, in order
  python3 scripts/prompt_replay.py --labels rows.jsonl    also score the critical mark and the agent hint on labelled rows
  python3 scripts/prompt_replay.py --hint                 with the agent hint switched on

Prints counts and times only, never a prompt. The hook runs in this process with a temporary state folder, so nothing of
the live setup changes. Exits 1 when the hook raised or answered machine text.

A labelled row is a JSON object with `prompt`, and optionally `criticality` ("high" is the positive class), `kind`, and
`subagents` (job names, the first one starts).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "hooks"))

FACTS = (("critical", "This task is marked critical"), ("login", " waits for a login "), ("database", "The database server "),
         ("hint", "This looks like "))
# job names in the labels -> the agents
JOBS = {"ui-designer": "frontend-uiux-designer", "debug": "debug-detective", "audit": "audit-specialist", "research": "researcher",
        "spec": "planning-director", "plan": "planning-director", "reviewer": "santa-reviewer", "verify": "qa-verifier",
        "backend-implementor": "backend-implementor-specialist", "frontend-implementor": "frontend-implementor-specialist",
        "general-implementor": "implementation-engineer"}


def _rows(path: Path):
    try:
        with path.open(encoding="utf-8", errors="replace") as fh:
            for line in fh:
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if isinstance(row, dict):
                    yield row
    except OSError:
        return


def _text(content) -> str:
    if isinstance(content, str):
        return content
    blocks = [b for b in content or [] if isinstance(b, dict)] if isinstance(content, list) else []
    return "" if any(b.get("type") == "tool_result" for b in blocks) else "\n".join(str(b.get("text") or "") for b in blocks if b.get("type") == "text")


def _stamp(value) -> float:
    if isinstance(value, (int, float)):
        return value / 1000
    try:
        from lib.turns import to_aware
        return to_aware(value).timestamp()
    except Exception:  # noqa: BLE001
        return 0.0


def collect(claude: Path) -> tuple[list[dict], list[str]]:
    """(his prompts in order, machine-written prompts). A prompt that both sources hold is kept once."""
    found: dict[tuple[str, str], dict] = {}
    machine: list[str] = []

    def keep(session, ts, cwd, text):
        if session and text.strip():
            found.setdefault((str(session), " ".join(text.split())[:300]), {"session": str(session), "ts": ts, "cwd": str(cwd or ""), "text": text})

    for path in sorted(claude.glob("projects/*/*.jsonl")):
        for row in _rows(path):
            origin = (row.get("origin") or {}).get("kind") if isinstance(row.get("origin"), dict) else None
            note = row.get("attachment") if isinstance(row.get("attachment"), dict) else {}
            if row.get("type") == "user" and not row.get("isMeta") and not row.get("isSidechain") and origin:
                text = _text((row.get("message") or {}).get("content"))
                if origin == "human":
                    keep(row.get("sessionId"), _stamp(row.get("timestamp")), row.get("cwd"), text)
                elif text:
                    machine.append(text)
            elif note.get("type") == "queued_command" and (note.get("origin") or {}).get("kind") == "human":
                keep(row.get("sessionId"), _stamp(row.get("timestamp")), row.get("cwd"), _text(note.get("prompt")))
    for row in _rows(claude / "history.jsonl"):
        keep(row.get("sessionId") or f"day-{int(_stamp(row.get('timestamp')) // 86400)}-{row.get('project')}", _stamp(row.get("timestamp")),
             row.get("project"), str(row.get("display") or ""))
    return sorted(found.values(), key=lambda p: (p["session"], p["ts"])), machine


def _which(line: str) -> str:
    return next((name for name, mark in FACTS if mark in line), "mode")


def _percentile(values: list[float], q: float) -> float:
    return round(sorted(values)[min(len(values) - 1, int(len(values) * q))], 2) if values else 0.0


def _hook(hint: bool):
    import prompt_hook
    prompt_hook._quietly = lambda fn, default=None: fn()  # a replay wants to see what the hook would swallow
    real = prompt_hook._json
    prompt_hook._json = lambda path: {"agent_hint": hint} if path.name == "prompt_hook.config.json" else real(path)
    return prompt_hook


def replay(prompts: list[dict], machine: list[str], hint: bool) -> dict:
    hook = _hook(hint)
    spoke, lines, errors, ms = 0, Counter(), Counter(), []
    for p in prompts:
        payload = {"session_id": p["session"], "cwd": p["cwd"], "prompt": p["text"], "hook_event_name": "UserPromptSubmit"}
        t0 = time.perf_counter()
        try:
            said = [line for line in hook.facts(payload) if line != hook.THINK]  # that line is no fact: every prompt with work in it gets it
        except Exception as exc:  # noqa: BLE001
            errors[type(exc).__name__] += 1
            said = []
        ms.append((time.perf_counter() - t0) * 1000)
        spoke += bool(said)
        lines.update(_which(x) for x in said)
    answered = sum(bool(hook.facts({"session_id": "machine", "cwd": "", "prompt": m})) for m in machine)
    return {"prompts": len(prompts), "sessions": len({p["session"] for p in prompts}), "spoke": spoke,
            "spoke_share": round(spoke / max(1, len(prompts)), 4), "lines": dict(lines.most_common()), "errors": dict(errors),
            "machine_prompts": len(machine), "machine_answered": answered,
            "ms_in_process": {"p50": _percentile(ms, .5), "p95": _percentile(ms, .95), "max": _percentile(ms, 1)}}


def _score(pairs: list[tuple[bool, bool]]) -> dict:
    said, true, both = sum(a for a, _ in pairs), sum(b for _, b in pairs), sum(a and b for a, b in pairs)
    return {"rows": len(pairs), "flagged": said, "positive": true, "precision": round(both / said, 3) if said else None,
            "recall": round(both / true, 3) if true else None}


def score(rows: list[dict]) -> dict:
    from lib import agent_hint, critical_words, prompt_text
    critical, named, reach = [], [], {agent for agent, *_ in agent_hint._KINDS.values()}
    per: dict[str, Counter] = defaultdict(Counter)
    for row in rows:
        text = str(row.get("prompt") or "")
        if "criticality" in row:
            critical.append((bool(critical_words.find(text)), row["criticality"] == "high"))
        if "subagents" in row:
            jobs = [JOBS.get(j, j) for j in row["subagents"] or []]
            if jobs and row.get("kind") in ("ops", "media"):
                jobs.insert(0, {"ops": "release-engineer", "media": "media-producer"}[row["kind"]])
            own = prompt_text.plain(prompt_text.own_words(text))
            kind = agent_hint.kind(own, all(q for _, q in prompt_text.clauses(own)), len(re.findall(r"\[image", text, re.I)))
            agent = agent_hint._KINDS[kind][0] if kind else ""
            named.append((bool(agent), bool(jobs) and jobs[0] in reach, bool(agent) and agent == (jobs or [""])[0], agent in jobs))
            if agent:
                per[agent]["said"] += 1
                per[agent]["right"] += agent in jobs
    said = [n for n in named if n[0]]
    hint = {"rows": len(named), "said": len(said), "first_agent_right": round(sum(n[2] for n in said) / len(said), 3) if said else None,
            "an_agent_right": round(sum(n[3] for n in said) / len(said), 3) if said else None,
            "recall": round(sum(n[2] for n in said) / max(1, sum(n[1] for n in named)), 3), "per_agent": {k: dict(v) for k, v in per.items()}}
    return {"critical": _score(critical), "agent_hint": hint}


def process_times(runs: int) -> dict:
    """The whole cost of one prompt, Python start included."""
    hook = [sys.executable, str(ROOT / "hooks" / "prompt_hook.py")]
    cases = {"python_alone": ([sys.executable, "-c", "pass"], ""), "machine": (hook, "<task-notification> done"), "short": (hook, "continue"),
             "long": (hook, "please check the export page again and tell me why " * 120)}
    ms: dict[str, list[float]] = defaultdict(list)
    for i in range(runs):  # one of each per round, so that a busy moment hits all of them
        for name, (cmd, text) in cases.items():
            t0 = time.perf_counter()
            subprocess.run(cmd, input=json.dumps({"session_id": f"t{i}", "cwd": "", "prompt": text}), text=True, capture_output=True, check=False)
            ms[name].append((time.perf_counter() - t0) * 1000)
    return {name: {"p50": _percentile(v, .5), "p95": _percentile(v, .95)} for name, v in ms.items()}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--claude-dir", type=Path, default=Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude"))
    ap.add_argument("--labels", type=Path)
    ap.add_argument("--hint", action="store_true")
    ap.add_argument("--runs", type=int, default=20, help="process starts per timing row, 0 to skip")
    args = ap.parse_args()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        os.environ["CLAUDE_HOOK_STATE_DIR"] = os.environ["CLAUDE_HOOK_TELEMETRY_DIR"] = tmp
        report = replay(*collect(args.claude_dir), args.hint)
        if args.labels:
            report["labels"] = score(list(_rows(args.labels)))
        if args.runs:
            report["ms_process"] = process_times(args.runs)
    print(json.dumps(report, indent=2))
    return 1 if report["errors"] or report["machine_answered"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
