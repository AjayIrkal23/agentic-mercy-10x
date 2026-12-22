"""spawn_ledger.py: which agent did what, and whether its work held up. After a failure the next agent for the same
thing runs on the stronger model (lib/model_mode.decide, column `retry`).

A failure is one of three facts, never a guess:
  - a verifier, reviewer or security agent says FAIL or BLOCK in its verdict about that work   stopped(payload)
  - the owner says "still same", "not fixed", "same error"                                     prompt(sid, text)
  - the repository's own check fails and its output names a file the agent wrote                check(sid, ok, output)
A pass clears it. Only the newest run for the same thing counts, so the agent after a retry starts normally again.
When it is not clear which work is meant, nothing is marked.

"The same thing": the same kind of agent, and the new brief names a file the earlier one wrote or shares most of the
words of its title. The mod has the same test in modelcaps.ts `failedBefore`; fixtures/model_cases.json holds the cases.

State: <state>/spawn-ledger/<sid>.json {"runs": [...newest last...], "asked": time of his last prompt}. Nothing here raises.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

from lib import model_mode as _mm
from lib import model_state as _ms
from lib import platform as _plat

KEEP, MAX_AGE_S, READ_MAX = 40, 12 * 3600, 20_000_000
JUDGES = {"verify", "review", "security"}
READERS = {"plan", "research", "audit", "explore"}
_NAMELESS = {"index", "page", "layout", "route", "routes", "types", "utils", "main", "config", "styles", "claude", "readme"}
_COMMON = set("""with from into that this then than them they have your also only task tasks part package phase lane round build
 make implement create update change changes fixes fixed finish final findings review verify check test tests issue issues small more
 backend frontend server client page pages code work agent opus sonnet haiku fable""".split())

# The verdict words of the judges' agent files, and those that real judges wrote (596 reports). "Incomplete" and "partly proven" are neither.
_WORDS = (r"(?:(?P<bad>fail(?:ed|s)?|block(?:ed)?|not passed|not ready|reject(?:ed)?|(?P<asks>(?:changes?|fix(?:es)?)[ -](?:are |is )?(?:needed|requested|required)))"
          r"|(?P<good>pass(?:ed|es)?|clear|approved?|ok|green|clean|ship))\b")
_LABELLED = r"\b(?:%s)\b[\"'*\s:,.–—-]{0,8}(?:is |verdict[\s:*]*)?[\"'*`]*" + _WORDS
_VERDICTS = (re.compile(r"\W*" + _WORDS + r"(?=\W*(?:$|[.:,;!(\n–—*-]|(?:with|on|for)\b))", re.I),  # the first word of the report
             re.compile(_LABELLED % "verdict", re.I), re.compile(_LABELLED % "status|overall|result", re.I))
_ONLY_MINOR = re.compile(r"\W*(?:only |just |\w+ ){0,2}(?:low|minor|nits?|cosmetic)\b", re.I)

# What he says when the last fix did not work. A defect that he names for the first time ("the export is not working") is none.
_COMPLAINT = re.compile(
    r"\b(?:(?<!is it )(?<!are you )(?<!are they )still(?! (?:running|working|going on|doing|in progress|waiting|pending|left|open|remaining|want|need|have to|to do|be |continue))"
    r"(?=(?: \w+){0,4}? (?:same|not|nothing|no|isn't|doesn't|didn't|can't|broken|fail\w*|wrong|there|show\w*|happ\w*|get\w*|com(?:es|ing)|see\w*|look\w*|exists?"
    r"|keeps?|late|slow|old|as|visible|weird|bad|\d[\w.]*)\b)"
    r"|(?<!say )(?<!saying )(?<!the )same (?:issue|problem|error|bug|thing) ?(?:again|as before|last time|still|only|bro|is|$|\n|[.,?])|same still\b"
    r"|(?:not|isn't|aren't) (?:yet )?(?:fixed|solved|resolved)|(?:it|this|that|which|fix|change)(?:'s| is)? (?:did not|didn't|does not|doesn't) (?:work|fix|solve|change)\w*"
    r"|you (?:did not|didn't|never|have not|haven't) (?:\w+ )?(?:add|appl|do|did|fix|chang|implement|remov|updat|mak|made|put|follow)\w*"
    r"|(?:2nd|3rd|second|third|\dth) time (?:i|am|i'm)\b|(?:told|asked|said) (?:\w+ ){0,3}(?:before|already|again|last time)"
    r"|again (?:its |it's |it )?(?:broken|failing|fails|same|coming|not)|(?:broke|broken|happening|failing|fails|failed|came|coming) again(?! and again))")
_NOT_WORKING = re.compile(r"^\W*(?:(?:no+|bro|but|ok|hey|again|sorry|see|and) )*(?:it|its|it's|this|that|still)?(?: is)? ?(?:not|isn't|doesn't) work(?:ing)?\b")


def _file(session_id: str) -> Path:
    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in str(session_id))
    return _ms.state_dir() / "spawn-ledger" / f"{safe}.json"


def _load(session_id: str) -> dict:
    return _ms.load(_file(session_id)) if session_id else {}


def _change(session_id: str, change) -> None:
    def step(d: dict) -> dict:
        d.setdefault("runs", [])
        change(d)
        d["runs"] = [r for r in d["runs"] if time.time() - r.get("ts", 0) < MAX_AGE_S][-KEEP:]
        return d

    _plat.locked_update(_file(session_id), step)


def names(path: str) -> list[str]:
    """What a brief may call this file: `folder/name.ext`, and `name.ext` when that is telling."""
    parts = [p for p in path.replace("\\", "/").split("/") if p]
    if not parts:
        return []
    return ["/".join(parts[-2:])] + ([parts[-1]] if parts[-1].split(".")[0].lower() not in _NAMELESS else [])


def _tokens(title: object) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", str(title or "").lower()))


def words(title: object) -> list[str]:
    """The telling words of a title, for finding the same thing again."""
    return sorted(w for w in _tokens(title) if len(w) > 3 and w[0].isalpha() and w not in _COMMON)


def _kind(role: str) -> str:
    return "impl" if role == "default" else role


def _mentions(text: str, files: list[str]) -> bool:
    """Whether the text names one of these files as a whole: `user.ts` is not in `superuser.ts` or `user.tsx`."""
    return any(f in text and re.search(r"(?<![\w.-])" + re.escape(f) + r"(?![\w-]|\.\w)", text, re.A) for f in files)


def _same_thing(run: dict, title: object, brief: object) -> bool:
    if _mentions(f"{title or ''}\n{brief or ''}".replace("\\", "/"), run.get("files") or []):
        return True
    telling = run.get("words") or []
    shared = len(_tokens(title).intersection(telling))
    return shared >= 2 and shared * 2 > len(telling)


def failed(session_id: str, role: str, title: object, brief: object) -> str | None:
    """Why the newest run of this kind for the same thing failed, or None."""
    for run in reversed(_load(session_id).get("runs") or []):
        if _kind(run.get("role", "")) == _kind(role) and _same_thing(run, title, brief):
            return (run.get("why") or "failed") if run.get("ok") is False else None
    return None


# --- facts -------------------------------------------------------------------------------------------------------- #
def _transcript(path: object) -> dict:
    """{"files", "model", "effort", "answer"}: what the agent changed with Edit or Write, what really answered it last, and the object it ended
    with in a workflow. The hook's own `model` and `effort` say what the agent was set up with; a mod may have sent something else."""
    files: list[str] = []
    last_line, last = b"{}", {}
    try:
        with open(str(path), "rb") as fh:
            if (skip := Path(str(path)).stat().st_size - READ_MAX) > 0:
                fh.seek(skip)
                fh.readline()  # the rest of a line
            for line in fh:
                if b'"type":"assistant"' not in line:
                    continue
                last_line = line
                if b'"file_path"' in line and (b'"name":"Edit"' in line or b'"name":"Write"' in line):
                    for block in (json.loads(line).get("message") or {}).get("content") or []:
                        if isinstance(block, dict) and block.get("name") in ("Edit", "Write"):
                            files += [n for n in names(str((block.get("input") or {}).get("file_path") or "")) if n not in files]
            last = json.loads(last_line)
    except (OSError, ValueError, AttributeError):
        pass
    end = last.get("message") or {}
    answer = next((b.get("input") for b in end.get("content") or [] if isinstance(b, dict) and b.get("name") == "StructuredOutput"), None)
    return {"files": files[-60:], "model": end.get("model"), "effort": last.get("effort"), "answer": answer}


def _meta(transcript: object) -> dict:
    return _ms.load(Path(str(transcript or "?")).with_suffix(".meta.json"))


def _first_prompt(transcript: object) -> str:
    try:
        with open(str(transcript), encoding="utf-8", errors="replace") as fh:
            content = (json.loads(fh.readline()).get("message") or {}).get("content")
        return content if isinstance(content, str) else json.dumps(content)
    except (OSError, ValueError, AttributeError):
        return ""


def verdict(text: object) -> bool | None:
    """True for a pass, False for a fail; None when the report states neither, or asks for nothing but small changes."""
    said = str(text or "")
    m = _VERDICTS[0].match(said[:200]) or _VERDICTS[1].search(said) or _VERDICTS[2].search(said)
    if not m or (m["asks"] and _ONLY_MINOR.match(said, m.end())):
        return None
    return bool(m["good"])


def stopped(payload: dict) -> dict:
    """SubagentStop: remember this run, or apply a judge's verdict to the work it judged. Returns the run."""
    sid, transcript = str(payload.get("session_id") or ""), payload.get("agent_transcript_path")
    meta, seen = _meta(transcript), _transcript(transcript)
    role = _mm.role_of(_mm.load_policy(), payload.get("agent_type"))
    run = {"id": str(payload.get("agent_id") or ""), "role": role, "title": str(meta.get("description") or "")[:120],
           "model": seen["model"] or payload.get("model"), "effort": seen["effort"] or (payload.get("effort") or {}).get("level"),
           "tool_use_id": meta.get("toolUseId"), "ts": time.time(), "ok": None}
    if not sid or role in READERS:
        return run
    if role in JUDGES:
        ok, brief = verdict(payload.get("last_assistant_message")), _first_prompt(transcript)
        if isinstance(answer := seen["answer"], dict):  # in a workflow the event holds no message
            ok = answer["pass"] if isinstance(answer.get("pass"), bool) else verdict(answer.get("verdict") or answer.get("status"))
            if ok is False:  # one judge looks at the work of many: only what its failures name
                brief = json.dumps(answer.get("failures") or answer)
        if ok is None:
            return run

        def judge(d: dict) -> None:
            open_runs = [r for r in d["runs"] if r.get("role") not in JUDGES]
            hit = [r for r in open_runs if _same_thing(r, run["title"], brief)]
            if not hit and len([r for r in open_runs if r.get("ok") is None]) == 1:
                hit = [r for r in open_runs if r.get("ok") is None]
            _mark(hit, ok, "judge", f"the {role} agent said it does not pass")

        _change(sid, judge)
        return run
    keep = {**run, "words": words(run["title"]), "files": seen["files"]}
    _change(sid, lambda d: d.update(runs=[r for r in d["runs"] if r.get("id") != keep["id"]] + [keep]))
    return run


def _mark(runs: list[dict], ok: bool, by: str, why: str) -> None:
    for r in runs:
        if not (ok and r.get("by") == "owner"):  # green tests do not overrule him; a new run does
            r.update(ok=ok, by=by, why="" if ok else why)


def complaint(own_words: str) -> bool:
    """He says that the last fix did not work. Takes prompt_text.own_words(text)."""
    head = own_words[:400]
    return bool(_COMPLAINT.search(head) or (_NOT_WORKING.match(head) and len(own_words.split()) <= 10))


def prompt(session_id: str, own_words: str, goes_on: bool) -> None:
    """His message. A complaint marks what agents finished since the last message that moved the work on; `goes_on` is a
    go-ahead or a status question, which moves nothing."""
    if not _file(session_id).is_file():
        return

    def heard(d: dict) -> None:
        bad = complaint(own_words)
        if bad:
            _mark([r for r in d["runs"] if r.get("ts", 0) > (d.get("asked") or 0)], False, "owner", "he says it is not fixed")
        if bad or not goes_on:
            d["asked"] = time.time()

    _change(session_id, heard)


def check(session_id: str, ok: bool, output: str = "") -> None:
    """The repository's own check ran. A failure counts for the runs whose files its output names, a pass for all."""
    if not _file(session_id).is_file():
        return
    text = output[-200_000:].replace("\\", "/")

    def ran(d: dict) -> None:
        hit = [r for r in d["runs"] if (r.get("ok") is False if ok else _mentions(text, r.get("files") or []))]
        _mark(hit, ok, "check", "the repository's check fails in its files")

    _change(session_id, ran)


__all__ = ["check", "complaint", "failed", "names", "prompt", "stopped", "verdict", "words"]
