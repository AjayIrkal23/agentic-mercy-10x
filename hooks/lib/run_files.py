"""run_files.py: the script files a command line runs, as text the gates can read like a heredoc.

`ssh h 'bash -s' < x.sh`, `scp x.sh h:/tmp/ && ssh h 'bash /tmp/x.sh'`, `bash x.sh`, `./x.sh`, `python3 x.py`, `psql -f x.sql`. In 30 days 130 commands sent a file into ssh, and
a gate that reads only the command line saw none of what they did. A file that the same command writes with a heredoc counts too. One level deep, files of
this machine only.

    text(command, cwd, known)            what stands in those files, each behind the program that runs it
    blocks(command, cwd, known)          the same, file by file, with the name of each
    placed(command, cwd)                 what stands in the script files a line leaves for a later one
    path(name, before, cwd, known)       where a file name on the line leads, after the `cd` steps before it
    without_edits(command, gate)         the line without the programs in it that only rewrite files here
"""
from __future__ import annotations

import ast
import json
import os
import re
import warnings
from itertools import chain, islice

from lib import shell_steps

MAX_BYTES = 256 * 1024
MAX_FILES, MAX_TRIES = 4, 20
END = "THE_FILE_ENDS"  # closes the text of a code file, so that a reader can tell it from a heredoc of the command
_CD = re.compile(r"(?:^|[;&|\n(])[ \t]*cd\s+[\"']?([^\s\"';&|()]+)")
_INTO = re.compile(r"(?<![<0-9])<\s*([\"']?)([^\s\"'<>&|;()]+)\1")  # `< file`, no heredoc and no `<(...)`
_COPIED = re.compile(r"(?:^|[;&|\n\"'])[ \t]*(?:scp|rsync|docker\s+cp)\s([^;&|\n]*)")
_FED = re.compile(r"(?<![\w./-])(?:(psql|mysql|mariadb|sqlcmd|mongosh?)\b[^\n;|&]{0,300}?\s(?:-f\s*|--file[= ]\s*|<(?!<)\s*)[\"']?([^\s\"'<>;|&]+)|(mongosh?)\b[^\n;|&]{0,300}?\s[\"']?([\w./~$-]+\.js)\b)")
_RUN = re.compile(r"(?:^|[;&|\n({])\s*(?:(?:then|do|else|if|elif|while|until|!|(?:npx|bunx|pnpx|(?:pnpm|yarn|bun)\s+(?:exec|dlx|x))(?:\s+-\S+)*)\s+)*"
                  r"(?:(?P<by>(?:[\w.~$/-]{0,200}/)?(?:bash|sh|zsh|dash|source|\.|python[\d.]*|node|bun|deno|tsx|ruby))\s+(?:-(?!c\b|e\b|m\b|n\b|-eval)\S+\s+|run\s+)*)?"  # `bash -n` only checks
                  r"(?P<q>[\"']?)(?P<file>[^\s\"'<>&|;()-][^\s\"'<>&|;()]*)(?P=q)(?=[\s;&|)]|$)")
_FAR = re.compile(r"(?<![\w./-])(?:ssh|sshpass|plink)(?![\w./-])")
_READS_IT = re.compile(r"(?<![\w.-])(?:(?:ba|z|da)?sh|python[\d.]*|node|psql|mysql|mariadb|mongosh?)\b")
_QUOTE = re.compile(r"[\"']")
_SHELL_FILE = re.compile(r"\.(?:sh|bash|zsh)$")
_CODE_FILE = re.compile(r"\.(?:py|m?js|cjs|m?ts|rb)$")
_RUN_THERE = ((_SHELL_FILE, "ssh there bash"), (_CODE_FILE, "ssh there node"), (re.compile(r"\.sql$"), "ssh there psql"))
_SHELLS, _INTERPRETERS = ("bash", "sh", "zsh", "dash"), re.compile(r"python|node|bun|deno|tsx|ruby")
# all that a program may load which only works on files and text; anything else, his own modules too, can reach a database
_PLAIN_PY = frozenset("__future__ argparse ast base64 bisect codecs collections copy csv dataclasses datetime decimal difflib enum fnmatch functools glob hashlib html io itertools json math operator os"
                      " pathlib pprint random re shutil stat string struct sys tempfile textwrap time tokenize tomllib typing unicodedata uuid warnings".split())
_PLAIN_JS = frozenset("assert crypto fs fs/promises os path url util".split())
_PY_STARTS = re.compile(r"(?:system|popen|exec\w*|spawn\w*|posix_spawn\w*|startfile|eval|__import__)$")
_JS_LOADS = re.compile(r"//[^\n]*|/\*.*?(?:\*/|\Z)|\b(?:require\(|import\(|import\b|from\b)\s*([\"'`])(?:node:)?([^\"'`\n]{1,200})\1"
                       r"|\"(?:[^\"\\\n]|\\.)*\"|'(?:[^'\\\n]|\\.)*'|`(?:[^`\\]|\\.)*`|(?P<open>[\"'`])", re.S)  # a comment, a module, a text that may hold anything, a quote without an end
_JS_STARTS = re.compile(r"\b(?:require|import|fetch|eval|exec\w*|spawn\w*|Function|WebSocket)\s*\(")
_CALLED = re.compile(r"(?:^|[;&|\n({])[ \t]*(?:(?:then|do|else)\s+)?(?P<by>npm|pnpm|yarn|bun|make)\s+(?P<options>(?:(?:(?:--prefix|--dir|--cwd|-C)[= ]\S+|-\S+)\s+)*)(?:run(?:-script)?\s+(?:-\S+\s+)*)?(?P<name>[\w:.-]+)")
_FOLDER, _WITH_AN_INSTALL = re.compile(r"(?:--prefix|--dir|--cwd|-C)[= ](\S+)"), ("preinstall", "install", "postinstall", "prepare")
_RECIPE = re.compile(r"^([\w.-]+)\s*:(?!=)[^\n]*\n((?:\t[^\n]*\n?|\n)+)", re.M)
_PRINTED, _TEXTS = re.compile(r"(?:^|[;&|\n({])[ \t]*(?:printf|echo)[ \t]+([^\n>]{1,4000})>>?\s*[\"']?([^\s\"'<>|;&]+)"), re.compile(r"'[^']*'|\"(?:[^\"\\]|\\.)*\"")
_HEREDOC, _TARGET = re.compile(r"<<-?\s*[\"']?(\w+)"), re.compile(r"(?:(?<![0-9&])>|\btee\s)\s*[\"']?([^\s\"'<>|;&]+)")


def _filled(word: str, known: dict) -> str:
    return os.path.expanduser(re.sub(r"\$\{?(\w+)\}?", lambda m: known.get(m[1], m[0]), word))


def path(name: str, before: str, cwd: str, known: dict | None = None) -> str:
    """"" when a variable in it is not known."""
    found = _filled(name, known or {})
    for step in [m[1] for m in _CD.finditer(before)][-5:][::-1]:
        found = os.path.join(_filled(step, known or {}), found)
    return "" if "$" in found else os.path.join(cwd or ".", found)


def _written(command: str) -> dict:
    """{name: text} for the files that heredocs of the same command write; they are not on the disk yet."""
    out, lines, i = {}, command.split("\n") if "<<" in command else [], 0
    while i < len(lines):
        head, start = _HEREDOC.search(lines[i]), i + 1
        i += 1
        if head:
            while i < len(lines) and lines[i].strip() != head[1]:
                i += 1
            target = _TARGET.search(lines[start - 1])
            if target:
                out[target[1]] = "\n".join(lines[start:i])
            i += 1
    out.update({m[2]: "\n".join(q[1:-1] for q in _TEXTS.findall(m[1])) for m in _PRINTED.finditer(command) if ">" in command})
    return out


def _by_name(command: str, cwd: str, known: dict):
    """(how it is called, text) for the scripts of a package.json and the targets of a Makefile, whose name does not say what they do: `npm run setup`, `make check`. Two levels deep."""
    todo = [(command, cwd)]
    for line, folder in todo:  # grows while it runs
        for m in islice(_CALLED.finditer(shell_steps.bare(line)), MAX_FILES):
            where = path((_FOLDER.search(m["options"] or "") or " .")[1], line[:m.start()], folder, known)
            if m["by"] == "make":
                bodies = dict(_RECIPE.findall(_read("Makefile", "", where, {}, {}))) if where else {}
            else:
                try:
                    bodies = json.loads(_read("package.json", "", where, {}, {}) or "{}").get("scripts") if where else {}
                except (ValueError, AttributeError):
                    bodies = {}
            called = m["name"] if isinstance(bodies, dict) else ""
            for name in (f"pre{called}", called, f"post{called}") if called and called in bodies else _WITH_AN_INSTALL if called in ("i", "ci", "install") else ():
                body = bodies.get(name)
                if isinstance(body, str) and body.strip():
                    body = re.sub(r"(?m)^\t?[@-]*", "", body)
                    todo += [(body, where)] if len(todo) < 4 and line is command else []
                    yield f"{m['by']} {name}", body


def _read(name: str, before: str, cwd: str, known: dict, written: dict) -> str:
    if name in written:
        return written[name]
    where = path(name, before, cwd, known)
    try:
        if not where or not os.path.isfile(where) or os.path.getsize(where) > MAX_BYTES:
            return ""
        with open(where, encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except (OSError, ValueError):
        return ""


def _names(command: str):
    """(program, file, where it stands on the line) of every script file that is run."""
    command = shell_steps.bare(command)
    if _FAR.search(command):
        for line in re.finditer(r"[^\n]+", command):  # the file goes into the program of its own line
            far = _FAR.search(line[0])
            if far and "<" in line[0]:
                reader, quote = (rx.search(line[0], far.end()) for rx in (_READS_IT, _QUOTE))
                for m in _INTO.finditer(line[0], far.end()):
                    if reader and reader.start() < m.start() or not quote or quote.start() > m.start():  # not `ssh h 'cat > x' < file`
                        yield "ssh there bash", m[2], line.start() + m.start()
        for copied in islice(_COPIED.finditer(command), MAX_TRIES):  # copied first, then run there under the same name
            for word in copied[1].split()[:MAX_TRIES]:
                name = word.strip("\"'")
                base = name.rsplit("/", 1)[-1]
                program = next((by for rx, by in _RUN_THERE if rx.search(base)), "")
                if program and ":" not in name and command.find(base, copied.end()) > 0:
                    yield program, name, copied.start()
    for m in _FED.finditer(command):
        yield m[1] or m[3], m[2] or m[4], m.start()
    for m in _RUN.finditer(command):
        by = (m["by"] or "").rsplit("/", 1)[-1]
        if _CODE_FILE.search(m["file"]) and _INTERPRETERS.match(by):
            yield by, m["file"], m.start() + 1
        elif _SHELL_FILE.search(m["file"]) or by in _SHELLS:
            yield "", m["file"], m.start() + 1  # like lines typed here


def placed(command: str, cwd: str = "") -> dict:
    """{name: text} for the script files a command writes with a heredoc or copies elsewhere: a later command may run them there, where nobody here can read them."""
    out = {name.rsplit("/", 1)[-1]: body for name, body in _written(command).items()}
    for copied in islice(_COPIED.finditer(command), MAX_TRIES):
        for word in copied[1].split()[:MAX_TRIES]:
            base = word.strip("\"'").rsplit("/", 1)[-1]
            if ":" not in word and base not in out and any(rx.search(base) for rx, _ in _RUN_THERE):
                out[base] = _read(word.strip("\"'"), command[:copied.start()], cwd, {}, {})
    return {name: body for name, body in out.items() if body and any(rx.search(name) for rx, _ in _RUN_THERE)}


def blocks(command: str, cwd: str = "", known: dict | None = None) -> dict[str, str]:
    """{what stands in the file, behind the program that runs it: the file as the line names it}"""
    if len(command) > MAX_BYTES or not re.search(r"<|\.(?:sh|bash|zsh|py|m?js|cjs|m?ts|rb|sql)\b|\b(?:ba|z|da)?sh\s|\s-f\s*\S|\b(?:npm|pnpm|yarn|bun|make)\s", command):
        return {}
    written, out = _written(command), {}
    by_name = [("", name, name, body) for name, body in _by_name(command, cwd, known or {})]
    files = ((program, name, name.rsplit("/", 1)[-1], _read(name, command[:at], cwd, known or {}, written).rstrip()) for program, name, at in islice(_names(command), MAX_TRIES))
    for program, name, head, body in chain(by_name, files):  # the head says which file could be read
        if body:
            out.setdefault(f"\n{program} <<'{END}'\n# {head}\n{body}\n{END}\n" if program else f"\n# {head}\n{body}\n", name)
        if len(out) == MAX_FILES:
            break
    return out


def text(command: str, cwd: str = "", known: dict | None = None) -> str:
    return "".join(blocks(command, cwd, known))


def _stays_here(program: str, code: str) -> bool:
    """It can reach no database, no other machine and no other program. What cannot be read counts as one that can."""
    if len(code) > MAX_BYTES // 4:
        return False
    if not program.startswith("python"):
        for m in _JS_LOADS.finditer(code):
            if m["open"] or m[2] and m[2] not in _PLAIN_JS:
                return False
        return not _JS_STARTS.search(_JS_LOADS.sub(" ", code))
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            nodes = [*ast.walk(ast.parse(code))]
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return False
    loads = [a.name for n in nodes if isinstance(n, ast.Import) for a in n.names] + [n.module or "" for n in nodes if isinstance(n, ast.ImportFrom)]
    names = [n.attr if isinstance(n, ast.Attribute) else n.id for n in nodes if isinstance(n, (ast.Attribute, ast.Name))]
    return {name.split(".")[0] for name in loads} <= _PLAIN_PY and not any(map(_PY_STARTS.match, names))


def without_edits(command: str, gate) -> str:
    """The line without the programs in it that only work on files here: `python3 - <<'E'` that rewrites a source file may hold any statement as a text.
    One that writes a script which the same line runs stays."""
    ran = {name.rsplit("/", 1)[-1] for _, name, _ in islice(_names(gate._strip_heredocs(command)), MAX_TRIES)}
    for head, body in gate._heredoc_bodies(command):
        program = re.search(r"(?<![\w./-])(python[\d.]*|node|bun|tsx)(?:\s|$)", gate._strip_quoted(head))
        if program and not _FAR.search(head) and not any(name in body for name in ran) and _stays_here(program[1], body):
            command = command.replace(body, "")
    return command


__all__ = ["END", "blocks", "text", "path", "placed", "without_edits"]
