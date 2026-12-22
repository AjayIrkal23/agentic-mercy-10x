"""turn_evidence.py: what happened in a turn, read from the transcripts of the session and its agents.

`collect(rows)` takes the rows of `turns.tool_rows` in any order and returns

  written    file -> time of its last change by Write, Edit or a shell command
  checks     every test, type check, lint and semgrep run, with its result: True, False, or None when it is not known
  weakened   tests that existed before and hold fewer assertions, or more skips, after all edits of the turn

For a shell command Claude Code reports every file of the repository that changed meanwhile. Four of five of those were the work of another session
(measured on 14 days), so such a file counts only when the command names it or is one that rewrites files.
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Iterable, NamedTuple

CODE = re.compile(r"\.(?:[cm]?[jt]sx?|vue|svelte|astro|py|go|rs|java|kt|cs|php|rb|dart|swift|c|cc|cpp|h|sql|css|scss|less|html|sh|ps1)$", re.I)
_START = r"(?:^|[;&|(\n]|\b(?:npx|bunx|uvx|exec|dlx|run|-m|--)\s|[\w)/]\s)\s*(?:[\w./~-]*/)?"
KINDS = (  # the first kind that matches names the check
    ("test", re.compile(_START + r"(?:vitest|jest|pytest|unittest|mocha|ava|ctest|phpunit|rspec)(?![\w./-])|\b(?:npm|pnpm|yarn|bun|deno|cargo|go|dotnet|mvn|"
                                 r"make|gradlew?)\s+(?:run\s+|-s\s+|--\S+\s+)*test(?:[:\w-]*)\b|\bplaywright\s+test\b|\bnode\s+--test\b|\bplugin\s+test\b")),
    ("types", re.compile(_START + r"(?:tsc|vue-tsc|tsgo|pyright|mypy|ty\s+check)(?![\w./-])|\brun\s+(?:-\S+\s+)*(?:typecheck|type-check|check-types|types|tsc)\b"
                                  r"|\bgo\s+vet\b|\bcargo\s+check\b")),
    ("lint", re.compile(_START + r"(?:eslint|oxlint|biome|ruff|golangci-lint|stylelint)(?![\w./-])|\brun\s+(?:-\S+\s+)*lint\b")),
    ("security", re.compile(_START + r"semgrep\s+(?:scan|ci|--)")),
    ("build", re.compile(r"\brun\s+(?:-\S+\s+)*build\b|\b(?:vite|next|astro|nuxt|go|cargo|docker|gradlew?)\s+(?:\S+\s+)?(?:build|assemble\w*)\b")),
)
_NOT_RUN = re.compile(r"^\s*(?:grep|rg|cat|sed|ls|head|tail|echo|git|find|which|command\s+-v|npm\s+(?:view|ls|i|install|ci))\b")
_FAILED = {  # what the tools print; a piped command (`npx tsc | tail`) hides the exit code
    "test": re.compile(r"\b[1-9]\d* (?:tests? )?(?:failed|failing)\b|^\s*(?:FAIL|FAILED)\s+\S*[\w/.]+\.\w+|^\s*--- FAIL: |\bfail(?:ures)?[ =:]+[1-9]"
                       r"|\berrors=[1-9]|\b[1-9]\d* errors? in [\d.]+s\b|\[build failed\]", re.M),
    "types": re.compile(r"\berror TS\d+|\bFound [1-9]\d* errors?\b|^[1-9]\d* errors?,|: error:", re.M),
    "lint": re.compile(r"\([1-9]\d* errors?\b|\bFound [1-9]\d* errors?\b|\b[1-9]\d* issues?:"),
    "security": re.compile(r"\bBlocking\b"),
}
_EXIT = re.compile(r"\bELIFECYCLE\b|\bnpm (?:ERR!|error)|\bexit(?:ed)?(?: with)?(?: code)?[ =:]+[1-9]\d{0,2}\s*$", re.I | re.M)
_NOT_YET = re.compile(r"running in background|Command running|still running|moved to the background", re.I)
WRITES = frozenset({"Write", "Edit", "MultiEdit", "NotebookEdit"})
TEST_FILE = re.compile(r"(?:^|[/\\])(?:test_[^/\\]+\.py|[^/\\]+(?:_test\.(?:py|go)|\.(?:test|spec)\.\w+))$")
_REWRITES = re.compile(r"\bsed\s+-i|\bperl\s+-\w*i|\bopen\([^)\n]*['\"][wa]b?['\"]|\bwrite_text\(|\bwriteFile|\s--(?:fix|write)\b|\bcodemod\b")
_MOVES = re.compile(r"(?:^|[;&|(\n])\s*(?:sudo\s+)?(?:git\s+(?:-C\s+\S+\s+)?(?:rm|mv)|rm|mv|unlink|Remove-Item|Move-Item)\s([^;&|\n]*)")
_ASSERTION = re.compile(r"\bexpect\s*\(|\bassert\w*\b|\.should\b|\bt\.(?:Error|Fatal)f?\(|\brequire\.\w+\(")
_SKIP = re.compile(r"\b(?:it|test|describe)\.(?:skip|todo)\b|\bx(?:it|describe)\(|@pytest\.mark\.(?:skip|xfail)|\bt\.Skip\(|\bpytest\.skip\(")


class Check(NamedTuple):
    kind: str
    when: str
    ok: bool | None


@dataclass
class Evidence:
    written: dict[str, str] = field(default_factory=dict)
    checks: list[Check] = field(default_factory=list)
    weakened: list[str] = field(default_factory=list)

    def passed_after(self, when: str) -> set[str]:
        """The kinds that ran after that time and only passed."""
        later = [c for c in self.checks if c.when > when]
        return {c.kind for c in later if c.ok} - {c.kind for c in later if c.ok is False}


def kinds_of(command: str) -> list[str]:
    """The checks a command line runs; a line may run several."""
    bare = re.sub(r"<<-?\s*['\"]?(\w+)['\"]?.*?^\s*\1\s*$", " ", command[:20_000], flags=re.S | re.M)  # the search for an end is quadratic
    bare = re.sub(r"\"(?:\\.|[^\"\\])*\"|'[^']*'", " ", bare)
    steps = [s for s in re.split(r"&&|\|\||[;|\n]", bare) if s.strip() and not _NOT_RUN.match(s)]
    return [kind for kind, shape in KINDS if any(shape.search(s) for s in steps)]


def shows_failure(kind: str, output: str) -> bool:
    return bool(_FAILED[kind].search(output))


def verdict(kind: str, output: str, is_error: bool) -> bool | None:
    """True passed, False failed, None not known: an exit code alone may come from another step of the same command line."""
    if _NOT_YET.search(output[:400]):
        return None
    if shows_failure(kind, output):
        return False
    return None if is_error or _EXIT.search(output) else True


def _text(block: dict) -> str:
    content = block.get("content")
    if isinstance(content, list):
        content = "\n".join(str(b.get("text") or "") for b in content if isinstance(b, dict))
    return str(content or "")


def _strength(tool_input: dict) -> int:
    """How much an edit adds to the assertions of a file; a new skip takes one away."""
    edits = tool_input.get("edits") if isinstance(tool_input.get("edits"), list) else [tool_input]
    return sum(sign * (len(_ASSERTION.findall(text)) - len(_SKIP.findall(text)))
               for e in edits if isinstance(e, dict) and e.get("old_string")
               for sign, text in ((1, str(e.get("new_string") or "")), (-1, str(e["old_string"]))))


def _moved(command: str, path: str) -> bool:
    """A folder that the command deletes or moves holds this file: `rm -r src/old`, `mv src/old src/new`."""
    folders = [w.strip("'\"").replace("\\", "/").removeprefix("./").rstrip("/*") for args in _MOVES.findall(command) for w in args.split()]
    return any(f"/{f.lstrip('/')}/" in path.replace("\\", "/") for f in folders if len(f) > 1 and not f.startswith("-"))


def collect(rows: Iterable[dict]) -> Evidence:
    found, commands, results, scans, strength = Evidence(), {}, {}, [], Counter()
    for row in rows:
        when, result, message = str(row.get("timestamp") or ""), row.get("toolUseResult"), row.get("message")
        diff = result.get("bashEditDiff") if isinstance(result, dict) else None
        diff = diff if isinstance(diff, dict) else {}  # `files` holds five at most, the other lists hold all
        files = [str(f.get("filePath")) for f in diff.get("files") or []] + [str(p) for key in ("changedFiles", "createdFiles", "deletedFiles") for p in diff.get(key) or []]
        content = message.get("content") if isinstance(message, dict) else None
        for block in content if isinstance(content, list) else []:
            if not isinstance(block, dict):
                continue
            name, args = str(block.get("name") or ""), block.get("input") if isinstance(block.get("input"), dict) else {}
            path = str(args.get("file_path") or args.get("notebook_path") or "")
            if block.get("type") == "tool_result":
                output = _text(block)
                results[block.get("tool_use_id")] = (when, output if len(output) < 3500 else output[:400] + "\n" + output[-3000:], bool(block.get("is_error")), files)
            elif name in WRITES and path:
                found.written[path] = max(when, found.written.get(path, ""))
                if TEST_FILE.search(path):
                    strength[path] += _strength(args)
            elif name in ("Bash", "PowerShell"):
                commands[block.get("id")] = str(args.get("command") or "")
            elif name.endswith("semgrep_scan"):
                scans.append(Check("security", when, True))
    for call, (when, output, failed, files) in results.items():
        command = commands.get(call, "")
        for path in files:
            if re.split(r"[/\\]", path)[-1] in command or _REWRITES.search(command) or _moved(command, path):
                found.written[path] = max(when, found.written.get(path, ""))
        found.checks += [Check(kind, when, verdict(kind, output, failed)) for kind in kinds_of(command) if kind in _FAILED]
    found.checks += scans
    found.weakened = sorted(path for path, change in strength.items() if change < 0)
    return found


__all__ = ["Check", "Evidence", "collect", "kinds_of", "shows_failure", "verdict", "CODE"]
