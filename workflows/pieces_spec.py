"""`pieces.py spec`: the run folder of the workflow `spec`, and how far an earlier run in it came.

The agent that writes the document saves the object it returns after each step: brief.json (the ways are compared), draft.json (the document is
written), round-<n>.json (the points of round n are answered). Read back here, they let the same folder go on where it stopped."""
from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path

from pieces_common import run_dir, write

UNCLEAR = "-comprehension-"  # what a fresh reader did not understand cannot be contested; the next reader finds it again


def place(root: Path, name: str | None) -> Path | None:
    p = Path(name).expanduser() if name else None
    return p if p is None or p.is_absolute() else root / p


def saved(path: Path, broken: list[str]) -> dict:
    """The object an agent saved, {} without one. A code fence around it does no harm."""
    try:
        text = path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return {}
    try:
        data = json.loads(re.sub(r"^```\w*\s*|\s*```$", "", text))
    except ValueError:
        data = None
    if not isinstance(data, dict):
        broken.append(path.name)
        return {}
    return data


def document_of(run: Path, root: Path) -> Path | None:
    """The document this run folder is about: given to `spec` (document.txt), written by it (draft.json), or the PLAN.md of `migrate`.
    `build` asks too, with the folder of its packages file."""
    try:
        name = (run / "document.txt").read_text(encoding="utf-8").strip()
    except OSError:
        name = str(saved(run / "draft.json", []).get("document") or "")
    return next((p for p in (place(root, name), run / "PLAN.md") if p and p.is_file()), None)


def contested(steps: list[dict]) -> list[dict]:
    """The points the author holds to be wrong, with the evidence. Those of the last step no reader has judged yet."""
    out: dict[str, dict] = {}
    for i, step in enumerate(steps, 1):
        for p in step.get("answers") or []:
            if not isinstance(p, dict) or not p.get("id"):
                continue
            key = str(p["id"])
            out.pop(key, None)
            if p.get("answer") == "contested" and UNCLEAR not in key:
                out[key] = {"id": key, "point": str(p.get("point") or "")[:400], "evidence": str(p.get("why") or "")[:600], "settled": i < len(steps)}
    return list(out.values())


def spec(a) -> dict:
    root = Path(a.root).expanduser().resolve()
    run, given = run_dir(a.run, "spec"), place(root, a.document)
    if given and not given.is_file():
        raise ValueError(f"the document {given} does not exist")
    if given:
        write(run / "document.txt", f"{given}\n")
    written = document_of(run, root)
    broken: list[str] = []
    brief, draft = saved(run / "brief.json", broken), saved(run / "draft.json", broken)
    numbers = sorted(int(f.stem.split("-")[1]) for f in run.glob("round-*.json") if f.stem.split("-")[1].isdigit())
    rounds = [saved(run / f"round-{n}.json", broken) for n in numbers]
    steps = [s for s in (draft, *rounds) if s]
    packages = next((p for p in (run / "PACKAGES.json", written and written.parent / "PACKAGES.json") if p and p.is_file()), None)
    held = contested([r for r in rounds if r])
    decisions = next((s["open"] for s in reversed(steps) if isinstance(s.get("open"), list)), [])
    return {"run": run.as_posix(), "root": root.as_posix(), "document": written.as_posix() if written else "",
            "file": (place(root, a.file) or root / f"plan-{dt.date.today().isoformat()}-<slug>.md").as_posix(),
            "stage": "document" if written else "idea" if brief and (run / "brief.md").is_file() else "start", "begun": (run / "elephant.md").is_file(),
            "rounds": numbers[-1] if numbers else 0, "count": len(held) + len(decisions), "contested": held, "open": decisions,
            # 0 means unknown, also after a file nobody can read: the workflow then lets the planner report on the document again
            "slices": 0 if broken else next((s["slices"] for s in reversed(steps) if isinstance(s.get("slices"), int)), 0),
            "packages": packages.as_posix() if packages else "",
            "behind": bool(numbers and packages and written and packages.stat().st_mtime < written.stat().st_mtime)}
