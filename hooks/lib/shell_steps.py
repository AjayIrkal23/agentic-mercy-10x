"""shell_steps.py: the steps of a command line, each from the program it starts: `sudo -S -p "" timeout 30 docker exec -i db psql -c ...` -> `psql -c ...`.

    segments(text)          what stands between `&&`, `;`, `|` and the like; what stands in `$( )` is a line of its own
    steps(text)             the same, each from its program on, also inside a container
    to_the_verb(step)       without the options between a program and its verb: `kubectl -n shop delete x`
    shown(step)             the step for a question to him
    bare(text)              the text with everything in front of a program blanked, every character in its place. Shell words stay (`then`, `do`), and containers too
    pieces(text)            the steps of the line itself, with quotes and brackets whole; `pipelines` keeps `a | b` together
    statement_ends(text)    where a statement of the line itself is over

What can stand in front of a program is known here and nowhere else. Each gate had its own list, so `timeout 60 git push origin main` and `sudo -A mkfs.ext4 x` passed.

A step is then looked at from its beginning, so a word in a text is no command and the time grows with the text. Keep it that way in whoever uses this:
`match` on a step, never `search` with an open repetition.
"""
from __future__ import annotations

import re
from itertools import islice
from typing import Iterator

PATH = r"(?:[\w.~$/-]{0,200}/)?(?:(?:npx|bunx|pnpx)\s+(?:-\S+\s+)*)?"  # what may stand before the name of a program
# in front of a tool of a Node project, for a pattern that names the tool and its verb: `npm exec --yes --`, `pnpm --filter api exec`, `yarn workspace api`; and behind its name
NODE_RUN, VERSION = r"(?:(?:npx|bunx|pnpx|npm|pnpm|yarn|bun)[ \t]+(?:[^\s;|&]+[ \t]+){0,6}?)?", r"(?:@[^\s;|&]{1,40})?(?:[ \t]+--)?"
SHELL_WORDS = frozenset("then do else elif if while until ! {".split())
_SPLIT = re.compile(r"(&&|\|\||[;|\n]|(?<!>)&(?!>)|\$\(|`)")
_INNER = re.compile(r"\$\(([^()`]*)\)|`([^`]*)`")
_WORD = re.compile(r"(?:\"(?:[^\"\\]|\\.)*\"|'[^']*'|\\.|[^\s\"'\\])+|\S")
_ASSIGNS = re.compile(r"[A-Za-z_]\w*\+?=")
_CARRIERS = {  # a program that starts another one: its options whose value is the next word
    "sudo": "-u -g -p -C -T -R -D -h -U --user --group --prompt", "doas": "-u -C", "env": "-u -C --unset --chdir", "exec": "-a", "nice": "-n --adjustment", "ionice": "-c -n",
    "timeout": "-k -s --kill-after --signal", "flock": "-w -E --timeout --wait --conflict-exit-code", "stdbuf": "-i -o -e", "xargs": "-n -P -I -L -d -a -E -s",
    "systemd-run": "-p -u --property --unit --slice", **dict.fromkeys("command builtin nohup setsid unbuffer time mercy-run".split(), "")}  # `mercy-run`: bin/ of this package
_OWN_WORDS = {"timeout": 1, "flock": 1}  # `timeout 30`, `flock /run/x.lock`
_BEHIND_DASHES = frozenset("dotenv dotenvx doppler infisical op aws-vault chamber teller".split())  # `dotenv -e .env.production -- prisma migrate deploy`
_RUNNERS, _RUNNER_VALUES = {"bundle": "exec", **dict.fromkeys("poetry uv pipenv pdm hatch rye".split(), "run")}, frozenset("--with --python -p --project --directory --group --extra --env-file".split())  # `uv run python x.py`
_IN_CONTAINERS = frozenset("docker docker-compose podman nerdctl".split())
_CONTAINER_VALUES = frozenset("-e -u -w --env --user --workdir --env-file -f -p --file --project-name --profile -H --host -c --context --index".split())
MOST_WORDS = 80  # in front of one program


def _past_options(words: list[str], at: int, values, own: int = 0) -> int:
    while at < len(words) and (own or words[at].startswith("-")):
        option = words[at].startswith("-") and words[at] != "--"
        own -= not option
        at += 2 if option and words[at] in values else 1
    return at


def _past_exec(words: list[str], at: int) -> int:
    """Behind `docker exec -i db`, `docker compose -f x exec db`; 0 for any other call."""
    at = _past_options(words, at + 1, _CONTAINER_VALUES)
    if words[at:at + 1] == ["compose"]:
        at = _past_options(words, at + 1, _CONTAINER_VALUES)
    return _past_options(words, at + 1, _CONTAINER_VALUES) + 1 if words[at:at + 1] == ["exec"] else 0


def _in_front(words: list[str], containers: bool) -> tuple[int, list[tuple[int, int]], bool]:
    """(the place of the program, the words in front of it that are no shell words, does a shell read the word behind `-c`)"""
    at, front = 0, []
    while at < len(words):
        word, start = words[at], at
        name = word.strip("\"'").rsplit("/", 1)[-1].lstrip("\\").lower()  # `"$HOME/.claude/bin/mercy-run" git push`
        if word in SHELL_WORDS:
            at += 1
            continue
        if _ASSIGNS.match(word) or name in ("k3s", "microk8s") and words[at + 1:at + 2] == ["kubectl"] or name in ("npx", "bunx", "pnpx") and words[at + 1:at + 2] and words[at + 1] in _BEHIND_DASHES:
            at += 1
        elif name in _CARRIERS and words[at + 1:at + 2] not in (["-v"], ["-V"]):  # `command -v git` only asks
            at = _past_options(words, at + 1, _CARRIERS[name].split(), _OWN_WORDS.get(name, 0))
            if name == "flock" and words[at - 1:at] == ["-c"]:  # `flock x.lock -c 'git push'`
                return at - 1, [*front, (start, at - 1)], True
            while name == "env" and at < len(words) and words[at].startswith("$"):  # `env $(cat .env | xargs) node x.js`
                at += 1
        elif (name in _BEHIND_DASHES or containers and name in ("kubectl", "oc") and "exec" in words[at:at + 12]) and "--" in words[at:]:
            at = words.index("--", at) + 1
        elif containers and name in _IN_CONTAINERS and (behind := _past_exec(words, at)):
            at = behind
        elif words[at + 1:at + 2] == [_RUNNERS.get(name)]:
            at = _past_options(words, at + 2, _RUNNER_VALUES)
        elif containers and name.removesuffix(".exe") in ("powershell", "pwsh", "cmd"):  # only here: the danger gate looks for these words itself
            at = _past_options(words, at + 1, ("-ExecutionPolicy", "-ep", "-File", "-Version", "-WindowStyle"), name.startswith("cmd"))
        else:
            break
        front.append((start, at))
    return at, front, False


def _program(step: str, containers: bool) -> tuple[int, list[tuple[int, int]], bool]:
    """The same with places in the text; the first is its length when no program is left."""
    begins = len(step) - len(step.lstrip(" \t({"))
    if step[begins - 1:begins + 1] == "{ ":
        begins -= 1
    found = [*islice(_WORD.finditer(step, begins), MOST_WORDS)]
    at, front, shell = _in_front([m[0] for m in found], containers)
    return found[at].start() if at < len(found) else len(step), [(found[a].start(), found[min(b, len(found)) - 1].end()) for a, b in front], shell


def segments(text: str) -> list[str]:
    inside: list[str] = []
    for _ in range(5):  # `$(a $(b))`, from the inside
        text, found = _INNER.subn(lambda m: inside.append(m[1] or m[2] or "") or "$_", text)
        if not found:
            break
    return [part for line in (text, *inside) for part in _SPLIT.split(line)[::2]]


def steps(text: str) -> Iterator[str]:
    for step in segments(text):
        at, _, shell = _program(step, True)
        if step[at:].strip():
            yield ("sh " if shell else "") + step[at:].strip()


_KUBE = "-n --namespace --context --kubeconfig --cluster --user -s --server --token --as --request-timeout"
_BEFORE_THE_VERB = {name: frozenset(values.split()) for name, values in {  # programs that take options in front of the verb: the ones whose value is the next word
    "kubectl": _KUBE, "oc": _KUBE, "helm": "-n --namespace --kube-context --kubeconfig", "terraform": "", "tofu": "", "pulumi": "-C --cwd -s --stack", "gh": "-R --repo", "vercel": "-t --token -S --scope -A --local-config --cwd",
    "fly": "-a --app -t --access-token", "flyctl": "-a --app -t --access-token", "wrangler": "-c --config -e --env --cwd", "supabase": "--workdir --profile", "firebase": "-P --project --token --account",
    "npm": "--prefix -w --workspace", "pnpm": "-C --dir -F --filter", "yarn": "--cwd", "bun": "--cwd"}.items()}
_PROGRAM_AND, _AN_OPTION, _ITS_VALUE = re.compile(PATH + r"([\w-]+)\s+"), re.compile(r"(--?[\w-]+)(=\S*)?\s+"), re.compile(r"\S+\s+")


def to_the_verb(step: str) -> str:
    """`kubectl --context prod -n shop delete x` -> `kubectl delete x`. `vercel --prod` has no verb and stays, and so does a call that only tries."""
    program = _PROGRAM_AND.match(step)
    values = _BEFORE_THE_VERB.get(program[1]) if program else None
    if values is None:
        return step
    at = program.end()
    while option := _AN_OPTION.match(step, at):
        at = option.end()
        value = _ITS_VALUE.match(step, at) if option[1] in values and not option[2] else None
        at = value.end() if value else at
    return step if step[at:at + 1] in ("", "-") or "--dry-run" in step[program.end():at] else step[:program.end()] + step[at:]


def shown(step: str) -> str:
    """A step as a question shows it to him: its first words, and dots for what stood in quotes."""
    words = " ".join(re.sub(r"\s\d?>(?:&\d|\s?/dev/null)", " ", step).split()).replace('""', '"…"').replace("''", "'…'").replace("$_", "$(…)")
    return f"`{words[:77]}…`" if len(words) > 78 else f"`{words}`"


def bare(text: str) -> str:
    parts = _SPLIT.split(text)
    for i in range(0, len(parts), 2):
        step = parts[i]
        at, front, shell = _program(step, False)
        if at < len(step):  # `A=b` alone is a statement
            for start, end in front:
                step = f"{step[:start]}{' ' * (end - start)}{step[end:]}"
            parts[i] = f"{step[:front[-1][1] - 2]}sh{step[front[-1][1]:]}" if shell else step
    return "".join(parts)


_QUOTED = re.compile(r"\\.|'[^']*'|\"(?:[^\"\\]|\\.)*\"|`[^`]*`|(?<![^\s;&|()])#[^\n]*|[()'\"`]", re.S)
_SEPARATOR = re.compile(r"&&|\|\||[;\n|&]")
_GOES_ON = ("&&", "||", "|")
_OPENS, _CLOSES = frozenset("if while until for select case".split()), frozenset("fi done esac".split())
_IN_FRONT = frozenset("then do else elif ! time {".split())


def _flat(text: str) -> str:
    """The line with quotes, brackets and comments blanked out, every character in its place; "" when a quote or a bracket does not close."""
    out, depth, at = [], 0, 0
    for m in _QUOTED.finditer(text):
        word = m.group()
        out.append("x" * (m.start() - at) if depth else text[at:m.start()])
        depth += (word == "(") - (word == ")")
        if depth < 0 or word in ("'", '"', "`") or word[0] == '"' and word.count("(") != word.count(")"):  # `"$(echo "a; b")"`
            return ""
        out.append((" " if word[0] == "#" and not depth else "x") * len(word))
        at = m.end()
    return "" if depth else "".join(out) + text[at:]


def pieces(text: str) -> list[str]:
    """The steps of the line itself, each with its quotes and brackets whole. The whole text when it cannot be read for certain."""
    flat, out, at = _flat(text), [], 0
    for m in _SEPARATOR.finditer(flat):
        out.append(text[at:m.start()])
        at = m.end()
    return [*out, text[at:]]


def pipelines(text: str) -> list[str]:
    """The same, but what is joined by `|` stays together."""
    out, at = [], 0
    for m in _SEPARATOR.finditer(_flat(text)):
        if m.group() != "|":
            out.append(text[at:m.start()])
            at = m.end()
    return [*out, text[at:]]


def statement_ends(text: str) -> set[int]:
    """The `;` and line ends at which a statement of the line itself is over: not in quotes, brackets, `if`, loops, `{ }` or a function, and not right behind `&&`, `||` or
    `|`. What stands behind such a place runs whatever came before it. Nothing when the line cannot be read for certain."""
    ends, depth, at, last = set(), 0, 0, ""
    flat = _flat(text)
    for m in _SEPARATOR.finditer(flat):
        words, at = flat[at:m.start()].split(), m.end()
        depth += words.count("{") - words.count("}")
        first = next((w for w in words if w not in _IN_FRONT), "")
        depth += (first in _OPENS) - (first in _CLOSES)
        if depth < 0:
            return set()
        if not words and last in _GOES_ON:
            continue  # `a && # why` and the command on the next line
        last = m.group()
        if last in ";\n" and not depth:
            ends.add(m.start())
    return ends


__all__ = ["PATH", "NODE_RUN", "VERSION", "SHELL_WORDS", "segments", "steps", "to_the_verb", "shown", "bare", "pieces", "pipelines", "statement_ends"]
