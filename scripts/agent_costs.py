#!/usr/bin/env python3
"""agent_costs.py: which model really answered, per day and agent type, and what that work is worth at list price.

    python3 scripts/agent_costs.py [--days 7] [--json]

Reads Claude Code's own transcripts and changes nothing. A response is written to the transcript more than once, so each one
counts once, by its message id. On a subscription the dollars are a measure of use, not a bill. A model without a price
is named at the end instead of counting as free. Prompts and paths are never printed.
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

# Dollars per million tokens: input, output, cache read, cache write for 5 minutes, cache write for 1 hour.
# From Anthropic's pricing page, read on 2026-12-22. The longest matching name wins.
PRICES = {
    "claude-fable-5-2": (8, 40, .20, 10, 16), "claude-fable-5": (10, 50, 1, 12.5, 20), "claude-fable-5-1": (10, 50, .25, 12.5, 20),
    "claude-opus-5-6": (4, 20, .20, 5, 8), "claude-opus-5-5": (4, 20, .20, 5, 8), "claude-opus-5": (5, 25, .50, 6.25, 10),
    "claude-opus-4": (5, 25, .50, 6.25, 10),
    "claude-sonnet-5-6": (2, 10, .10, 2.5, 4), "claude-sonnet-5-5": (2, 10, .10, 2.5, 4), "claude-sonnet-5": (2, 10, .20, 2.5, 4),
    "claude-sonnet-4": (3, 15, .30, 3.75, 6),
    "claude-haiku-5-5": (.10, .50, .01, .125, .20), "claude-haiku-4-5": (1, 5, .10, 1.25, 2),
}
LONG_PROMPT = {"claude-haiku-5-5": (100_000, 5)}  # above this many prompt tokens a request costs this many times more
FIELDS = ("responses", "input", "cache_read", "cache_write", "output", "usd")


def cost(model: str, usage: dict) -> tuple[dict, bool]:
    """(tokens and dollars of one response, whether the model has a price)."""
    hour = (usage.get("cache_creation") or {}).get("ephemeral_1h_input_tokens") or 0
    written, read = usage.get("cache_creation_input_tokens") or 0, usage.get("cache_read_input_tokens") or 0
    fresh, out = usage.get("input_tokens") or 0, usage.get("output_tokens") or 0
    name = max((n for n in PRICES if model.startswith(n)), key=len, default="")
    usd = 0.0
    if name:
        p = PRICES[name]
        usd = (fresh * p[0] + out * p[1] + read * p[2] + (written - hour) * p[3] + hour * p[4]) / 1e6
        limit, times = LONG_PROMPT.get(name, (0, 1))
        usd *= times if limit and fresh + read + written > limit else 1
    return dict(zip(FIELDS, (1, fresh, read, written, out, usd))), bool(name)


def _agent(path: Path, row: dict) -> str:
    if "subagents" not in path.parts:
        return "main session"
    return row.get("attributionAgent") or "unnamed agent"


def collect(root: Path, since: float) -> tuple[dict, set]:
    """{(day, agent, model, effort): totals}, and the models without a price."""
    totals: dict = collections.defaultdict(lambda: dict.fromkeys(FIELDS, 0))
    seen: set = set()
    unknown: set = set()
    for path in root.rglob("*.jsonl"):
        try:
            if path.stat().st_mtime < since:
                continue
            lines = path.open(encoding="utf-8", errors="replace")
        except OSError:
            continue
        with lines:
            for line in lines:
                if '"type":"assistant"' not in line:
                    continue
                try:
                    row = json.loads(line)
                    message = row["message"]
                    at = datetime.fromisoformat(row["timestamp"].replace("Z", "+00:00"))
                    usage, model, key = message["usage"], message["model"], message["id"]
                except (ValueError, KeyError, TypeError, AttributeError):
                    continue
                if key in seen or at.timestamp() < since or model == "<synthetic>":
                    continue
                seen.add(key)
                one, priced = cost(model, usage)
                if not priced:
                    unknown.add(model)
                group = totals[(at.astimezone().strftime("%Y-%m-%d"), _agent(path, row), model, str(row.get("effort") or "-"))]
                for field in FIELDS:
                    group[field] += one[field]
    return dict(totals), unknown


def report(totals: dict, unknown: set) -> str:
    out = [f"{'day':10}  {'agent':32} {'model':20} {'effort':7} {'answers':>8} {'output':>9} {'list price':>11}"]
    for (day, agent, model, effort), t in sorted(totals.items(), key=lambda kv: (kv[0][0], -kv[1]["usd"])):
        out.append(f"{day:10}  {agent[:32]:32} {model.removeprefix('claude-')[:20]:20} {effort:7} {t['responses']:8,} {t['output'] / 1000:8,.0f}k ${t['usd']:10,.2f}")
    share: dict = collections.Counter()
    for (_, agent, model, _), t in totals.items():
        if agent != "main session":
            share[model.split("-")[1] if "-" in model else model] += t["usd"]
    whole = sum(share.values())
    if whole:
        out.append("agents by model: " + ", ".join(f"{m} {100 * v / whole:.0f}%" for m, v in share.most_common()))
    if unknown:
        out.append("no price known, counted as 0: " + ", ".join(sorted(unknown)))
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Which model answered, per day and agent type, at list price.")
    ap.add_argument("--days", type=float, default=7)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    base = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    totals, unknown = collect(base / "projects", time.time() - args.days * 86400)
    if args.json:
        rows = [dict(zip(("day", "agent", "model", "effort"), k)) | v for k, v in sorted(totals.items())]
        print(json.dumps({"rows": rows, "no_price": sorted(unknown)}))
    else:
        print(report(totals, unknown) if totals else "No answers in this period.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
