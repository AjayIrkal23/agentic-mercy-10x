"""task_score.py: does this brief change something that is expensive to get wrong?

critical(role, title, brief, rules, task) -> the words that say so, or None. `task`: the critical kinds of his running task
(hooks/prompt_hook.py), which count for the roles that judge the whole task. `rules` is `critical` in model-policy.json: the
regular expressions are data, so that the mod (mods/mercy/hooks/lib/modelcaps.ts `criticalWords`) reads the same ones and
gives the same answer. Change both functions together; hooks/tests/fixtures/model_cases.json holds the shared cases.

The title of a task says what it changes. The body mostly lists rules that always hold ("every query filters by
tenant"), so only its opening lines and the source files it names count. Measured on 400 real worker briefs
(2026-12-22): words anywhere in the body were wrong three times out of four, titles were right four times out of five.

Pure and fast: no file, no import of another hook module.
"""
from __future__ import annotations

import re

_FLAGS = re.I | re.A  # ASCII classes, the same as JavaScript without the `u` flag


def _ascii(text: object) -> str:
    """Printable ASCII and new lines only, so that Python and JavaScript see the same characters."""
    return re.sub(r"[^\x21-\x7e\n]+", " ", text if isinstance(text, str) else "")


def critical(role: str, title: object, brief: object, rules: dict, task: object = None) -> str | None:
    words = _own(role, title, brief, rules)
    return words or (f"his task: {', '.join(map(str, task))}" if isinstance(task, list) and task and role in rules["judges_task"] else None)


def _own(role: str, title: object, brief: object, rules: dict) -> str | None:
    def hit(name: str, text: str) -> "re.Match[str] | None":
        return re.search(rules[name], text, _FLAGS)

    head = re.sub(r"^\s*\[\w+\]\s*", "", _ascii(title))
    body = _ascii(brief)
    reads = role in rules["readers"]  # a reviewer of critical work changes nothing itself
    if not reads and hit("no_change", head):
        return None
    if m := hit("always", head):
        return m.group(0).strip()
    if not reads and hit("surface", head):
        return None
    if m := hit("subject", head):
        return m.group(0).strip()
    told = "\n".join(" ".join(w for w in line.split(" ") if "/" not in w and "\\" not in w)
                     for line in re.sub(r"```[\s\S]*?(?:```|$)", " ", body[:4000]).split("\n"))
    for line in re.split(r"[.!?;:\n]+", told[:rules["opening"]]):
        if (reads or hit("verb", line)) and not hit("skip", line) and (m := hit("always", line)):
            return m.group(0).strip()
    files = {w for w in re.split(r"[\s`\"'(),;|<>]+", body[:60000])
             if len(w) < 300 and hit("file", w) and not hit("ignore_file", w)}
    named = sorted(f for f in files if hit("critical_file", f))
    return named[0] if len(named) >= 2 and len(named) * 2 >= len(files) else None


__all__ = ["critical"]
