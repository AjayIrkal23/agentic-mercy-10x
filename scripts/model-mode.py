#!/usr/bin/env python3
"""model-mode.py: shows what decides the subagent models in this repository, or changes its pin.

    model-mode.py                              the pin, open sessions with a mode, the plan, the usage guard
    model-mode.py opus | sonnet | haiku | fable [effort]
                                               pin this repository (the same as saying "use opus for this project"); with
                                               low | medium | high | xhigh | max behind it, its agents think at least that hard
    model-mode.py clear                        remove the pin
    model-mode.py own <session> <model> <level>     for the mercy mod: the session itself now runs at this level (lib/model_state,
                                               own_effort); prints the effort his words still ask for, or nothing

The owner sets modes with his words in a prompt (hooks/lib/model_intent.py); this is for looking and for repairs.
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hooks"))
from lib import model_mode, model_state  # noqa: E402


def status(cwd: str) -> list[str]:
    from lib import model_intent, plan_tier, usage_guard
    tier = plan_tier.read()
    guard = usage_guard.state()
    least, usual = model_state.pin_effort(cwd), model_mode.least_effort(model_mode.load_policy(), tier["tier"])
    rows = [f"repository    {model_state.repo_key(cwd)}", f"pin           {model_state.pinned(cwd) or 'none'}" + (f", at least {least} effort" if least else ""),
            f"plan          {tier['tier']} (up to {plan_tier.ceiling(tier['tier'])}{f', every agent at {usual} effort' if usual else ''})"]
    until = f" until {time.strftime('%a %H:%M', time.localtime(guard['resets_at']))}" if guard["resets_at"] else ""
    used = f"{guard['pct']:.0f} % of the {str(guard['window'] or 'current').replace('_', ' ')} window used" if guard["pct"] is not None else "no reading"
    rows.append(f"usage guard   {'on' + until if guard['active'] else 'off'} ({used})")
    for f in sorted((model_state.state_dir() / "model-modes" / "sessions").glob("*.json"), key=lambda p: -p.stat().st_mtime)[:5]:
        his = model_state.load(f)
        level = (his.get("effort") or {}).get("level")
        said = [model_intent.describe(his.get("active")), f"{level.capitalize()} effort." if level else ""]
        if any(said):
            rows.append(f"session {f.stem[:8]}  {' '.join(filter(None, said))}")
    return rows


def main(argv: list[str]) -> int:
    word, cwd = (argv[0].lower() if argv else "status"), os.getcwd()
    if word == "own" and len(argv) == 4:
        print(model_state.own_effort(*argv[1:]) or "")
        return 0
    if word in model_mode.MODES and len(argv) <= 2 or word == "clear" and len(argv) == 1:
        level = argv[1].lower() if len(argv) == 2 else ""
        if level and level not in model_state.EFFORTS:
            print(f"model-mode: {level} is no effort ({', '.join(model_state.EFFORTS)})", file=sys.stderr)
            return 2
        if not model_state.set_pin(cwd, None if word == "clear" else word, level):
            print("model-mode: the pin could not be written", file=sys.stderr)
            return 1
    elif word not in ("status", "show"):
        print(__doc__)
        return 2
    print("\n".join(status(cwd)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
