#!/usr/bin/env python3
"""What a session and each kind of agent carry before they do anything, read from Claude Code's transcripts.

    context_cost.py [--days 7] [--json]

The first reply of a transcript reports the tokens of its first request: system prompt, tools, CLAUDE.md files, skill list
and hook text together. That is the number that matters; file sizes alone missed nine tenths of it (2026-12-22). Prints
counts only, never prompt text.
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "hooks"))


def _claude_dir() -> Path:
    try:
        from lib import platform as plat
        return plat.claude_dir()
    except Exception:  # noqa: BLE001 - run from a bare copy
        return Path("~/.claude").expanduser()


def first_request(path: Path) -> "tuple[int, str] | None":
    """(tokens, model) of the first request in one transcript."""
    try:
        with path.open(encoding="utf-8", errors="replace") as f:
            for line in f:
                if '"assistant"' not in line or '"usage"' not in line:
                    continue
                msg = json.loads(line).get("message") or {}
                u = msg.get("usage") or {}
                total = sum(int(u.get(k) or 0) for k in
                            ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
                if total and msg.get("model") != "<synthetic>":
                    return total, str(msg.get("model") or "?")
    except (OSError, ValueError):
        pass
    return None


def agent_type(path: Path) -> str:
    try:
        return str(json.loads(path.with_suffix("").with_suffix(".meta.json").read_text(encoding="utf-8")).get("agentType")
                   or "general-purpose")
    except (OSError, ValueError):
        return "?"


def collect(projects: Path, days: float) -> dict:
    """{"session <project>" | "agent <type>": [tokens, ...]}"""
    cut, out = time.time() - days * 86400, defaultdict(list)
    for p in projects.rglob("*.jsonl"):
        try:
            if p.stat().st_mtime < cut:
                continue
        except OSError:
            continue
        hit = first_request(p)
        if hit is None:
            continue
        key = f"agent {agent_type(p)}" if "subagents" in p.parts else f"session {p.parent.name.split('-')[-1] or p.parent.name}"
        out[key].append(hit[0])
    return out


def always_on(root: Path) -> int:
    """Characters of the instruction files of this package that load in every session."""
    total = 0
    for p in [root / "CLAUDE.md", *sorted((root / "rules").glob("*.md"))]:
        try:
            text = p.read_text(encoding="utf-8")
        except OSError:
            continue
        head = text.split("\n---", 1)[0] if text.startswith("---\n") else ""
        total += 0 if "\npaths:" in head else len(text)
    return total


def main(argv: "list[str] | None" = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--days", type=float, default=7)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--projects", type=Path, default=None)
    a = ap.parse_args(argv)
    rows = {k: {"runs": len(v), "median": int(statistics.median(v)), "max": max(v)}
            for k, v in collect(a.projects or _claude_dir() / "projects", a.days).items()}
    if a.json:
        print(json.dumps({"always_on_chars": always_on(ROOT), "first_request_tokens": rows}))
        return 0
    print(f"always-on instruction files of the package: {always_on(ROOT):,} characters")
    print(f"tokens of the first request, last {a.days:g} days")
    for k, r in sorted(rows.items(), key=lambda kv: (kv[0].split()[0], -kv[1]["runs"])):
        print(f"  {k:<44} runs {r['runs']:>5}   median {r['median']:>9,}   max {r['max']:>9,}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
