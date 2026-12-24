"""package_runners.py: npx and its like, and what a line in quotes runs.

    readings(command, opens)   1. the command as it stands  2. without the lines in quotes that run in a shell of their own, `npx -c 'a && b'`, `bash -c '…'`, and with the package
                               of `npx "prisma@^5" …` out of its quotes  3. one for each of those lines, behind what stands in front of its call
    of_a_package(step)         `pnpm dlx netlify-cli@17 deploy --prod` -> `netlify deploy --prod`

The `cd` and the variables of such a line end with it. With the line put in place of the call, `npx -c 'cd /tmp/x' && rm -rf build` became harmless, and a list of the words that change a
shell is never complete. So `dispatch.py` lets a gate judge each reading for itself, and the strictest answer counts: no line meets what stands behind its call, and since the first
reading is the command untouched, a further one can add a refusal and never take one away.
"""
from __future__ import annotations

import re
import shlex

from lib.shell_steps import VERSION

# closer than NODE_RUN, because `pnpm add vercel` starts nothing and `vercel` alone deploys. `run` is not here: it starts a script of package.json, which `run_files.py` reads
_OPTION = r"(?:(?:-p|--package|-w|--workspace|--prefix|-C|--dir|-F|--filter|--cwd)[ \t]+(?!-)[^\s;|&]+|-[^\s;|&]*)[ \t]+"
_RUNNER = rf"(?:(?:npx|bunx|pnpx)[ \t]+|(?:npm|pnpm|yarn|bun)[ \t]+(?:{_OPTION}){{0,6}}(?:workspace[ \t]+[^\s;|&]+[ \t]+)?(?:(?:exec|x|dlx)[ \t]+)?)(?:{_OPTION}){{0,6}}"
_BY_A_RUNNER = re.compile(rf"{_RUNNER}(?:@(?P<scope>[\w.-]+)/)?(?P<name>[\w.-]+){VERSION}(?=\s|$)")
_HOST_TOOLS = frozenset("vercel netlify wrangler firebase supabase eas railway heroku serverless sls cdk amplify sst convex surge shopify neonctl infisical ngrok localtunnel lt cloudflared vsce ovsx".split())
_QUOTED_PACKAGE = re.compile(rf"(?<![\w./-])({_RUNNER})(?<!-c[ \t])(?<!--call[ \t])(\\?[\"'])((?:@[\w.-]+/)?[\w.-]+)(?:@[^\"'\\\n]{{0,40}})?\2(?=[\s;|&)\"'\\]|$)")
_QUOTED = re.compile(r"\\.|'[^']*'|\"(?:[^\"\\]|\\.)*\"|(?<![^\s;&|()])#[^\n]*", re.S)
_ESCAPED = re.compile(r"\\([\"\\$`])")
_HEREDOC = re.compile(r"<<-?\s*([\"']?)(\w+)\1")
_CALLS = {name: re.compile(rx) for name, rx in {  # what stands in front of a line in quotes that is run
    "npx": rf"(?<![\w./-]){_RUNNER}(?:-c|--call|--shell-mode)(?:=|[ \t]+)$",
    "sh": r"(?<![\w.-])(?:/(?:usr/)?bin/)?(?:ba|z|da|k)?sh[ \t]+(?:-\w+[ \t]+){0,6}-\w*c[ \t]+$"}.items()}
_BEHIND_C = re.compile(r"(?:-\w{0,8}c|--call|--shell-mode)(?:=|[ \t]+)$")
_MOST, _LONG, _LOOK = 8, 20_000, 300  # readings of one command; longer than this it is read once more and not nine times; characters in front of a quote


def _without_heredocs(text: str) -> str:
    out, lines, i = [], text.split("\n"), 0
    while i < len(lines):
        head = _HEREDOC.search(lines[i])
        out.append(_HEREDOC.sub(" ", lines[i]) if head else lines[i])
        i += 1
        while head and i < len(lines):
            i += 1
            if lines[i - 1].strip() == head[2]:
                break
    return "\n".join(out)


def _opened(text: str, opens: list, depth: int) -> tuple[str, list[tuple[str, str]]]:
    """(the text with `true` for every line that runs in a shell of its own, [(a reading, that line)]). A reading is the text up to a call, with the line in place of that call: what
    stands behind it is not in it. After the first `_MOST` it is left empty, because the text in front would be copied for every call."""
    found, outside, at = [], [], 0
    for m in _QUOTED.finditer(text):
        if m[0][0] not in "\"'":
            continue
        line = m[0][1:-1] if m[0][0] == "'" else _ESCAPED.sub(r"\1", m[0][1:-1])
        looks_so = _BEHIND_C.search(text, max(0, m.start() - 24), m.start())
        call = next(filter(None, (rx.search(text, max(0, m.start() - _LOOK), m.start()) for rx in opens if looks_so)), None)
        deeper = _opened(line, opens, depth - 1)[1] if depth else []
        front = "".join(outside) + text[at:call.start() if call else m.start()] if (call or deeper) and len(found) < _MOST else ""
        for inner, own in [(line, line), *deeper] if call else deeper:  # `ssh web1 "npx -c '…'"` stays in the quotes that it stands in
            found.append(("" if len(found) >= _MOST or not inner else front + (inner if call else shlex.quote(inner)), own))
        if call:
            outside += [text[at:m.start()], "true"]
            at = m.end()
    return "".join(outside) + text[at:], found


def readings(command: str, opens: str) -> list[str]:
    """``opens``: "npx", or "npx|sh" for a gate that does not look into `bash -c` itself."""
    calls = [_CALLS[name] for name in opens.split("|")]
    if not ("'" in command or '"' in command) or not re.search(r"\b(?:npx|bunx|pnpx|npm|pnpm|yarn|bun)[ \t]" + (r"|sh[ \t]+-" if "sh" in opens else ""), command):
        return [command]
    plain = _without_heredocs(command)
    outside, inside = _opened(_QUOTED_PACKAGE.sub(r"\1\3", plain), calls, 2)
    most = _MOST if len(command) < _LONG else 0
    rest = "\n".join(line for _, line in inside[most:])
    return [*filter(None, dict.fromkeys([command, outside if outside != plain else "", *(reading for reading, _ in inside[:most]), rest]))]


def of_a_package(step: str) -> str:
    """For the tools of hosting services: their packages have other names than the programs in them."""
    m = _BY_A_RUNNER.match(step)
    name = re.sub(r"^aws-|-(?:cli|tools)$", "", m["scope"] if m["scope"] and m["name"] == "cli" else m["name"]) if m else ""
    return name + step[m.end():] if name in _HOST_TOOLS else step


__all__ = ["of_a_package", "readings"]
