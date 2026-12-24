"""dev_target.py: does this command start or restart one thing whose own name says dev or staging, and nothing else? Then it needs no word of the owner: his order
speaks of production, and dev is his daily routine (decided 2026-12-22). For production-gate.py.

Only the complete forms below pass; everything else waits for his word. The first version asked whether something in the command says dev, and it let 15 of 54
commands through that worked on something else: `docker compose -p shop -f docker-compose.dev.yml up -d` replaces the containers of `shop` on a shared server. So the
name has to stand in the container, the compose project, the process, the unit or the app. A file, a path, a host, a branch, a variable or an id is no name here.
"""
from __future__ import annotations

import re

_DEV = frozenset({"dev", "staging"})  # "development" is also what a builder of houses does
_NAME = re.compile(r"[A-Za-z0-9][\w-]*")  # no dot: `pm2 restart ecosystem.dev.config.js` restarts every app in that file, `dev-sda2.swap` is a disk
_PLAIN = re.compile(r"[\w./~@:=,-]+(?: [\w./~@:=,-]+)*")  # one step: no quote, variable, wildcard, second command or line break
_QUIET = re.compile(r" (?:\d?>&\d|[\d&]?>>? ?/dev/null)$")
_CD = re.compile(r"cd [\w./~-]+ && ")
_SSH = re.compile(r"ssh ((?:-[qTtn] |-[ip] ?[\w./~-]+ |-o ?(?:BatchMode|ConnectTimeout|StrictHostKeyChecking|IdentitiesOnly|LogLevel|ServerAlive\w+|PubkeyAuthentication|UserKnownHostsFile)=[\w./-]+ )*)[\w.@][\w.@-]* (?=\S)")
_WHERE = re.compile(r"\s(?:--(?:stage|env|environment|project|app|branch|channel|target)[= ]|-[Pase] )[\"']?([^\s\"']+)")
_ON_THIS_DESK = re.compile(
    r"cdk\s+synth\w*\b|sst\s+(?:dev|build|shell)\b|(?:serverless|sls)\s+(?:offline|package|invoke\s+local)\b|amplify\s+(?:mock|sandbox)\b|shopify\s+(?:app|theme|hydrogen)\s+(?:dev|build|codegen|package|preview)\b"
    r"|firebase\s+(?:functions:shell|apps:sdkconfig|hosting:channel:deploy)\b|convex\s+(?:dashboard|run)\b|railway\s+(?:link|shell)\b|wrangler\s+(?:build|versions\s+upload)\b|heroku\s+config\s*$"
    r"|netlify\s+deploy\b(?![^\n]*\s-p\b)|[^\n]*\s--dry-?run(?=\s|$)(?!\s+false)")  # `netlify deploy` is a draft without `--prod`
# what no tool of these takes to a service: its help, and the database or the worker on this machine
_NOWHERE = re.compile(r"[^\n]*\s(?:--help|-h|--version)\s*(?:\d?[<>][^\n]*)?$|(?:supabase|wrangler|eas)\s[^\n]*\s--local(?=\s|$)(?!\s+false)")
_OTHER = re.compile(r"(?<![a-z])(?:prod|production|prd|live|main|master|all)(?![a-z])", re.I)
_DOMAIN = re.compile(r"\.(?:com|in|ai|org|net|io|app|dev|co|cloud|site|online|tech|store|shop|info|biz|xyz|me|us|uk|eu|de|ae)(?![\w-]|\.\w)", re.I)  # a customer's address


def _says_dev(names: list[str]) -> bool:
    return bool(names) and all(_NAME.fullmatch(name) and _DEV.intersection(re.split(r"[-_]", name.lower())) for name in names)


def _quiet(line: str) -> str:
    """Without `2>&1` and `2>/dev/null` at the end."""
    for _ in range(3):
        line = _QUIET.sub("", line)
    return line


def _on_the_machine(words: list[str]) -> bool:
    if words[:1] == ["sudo"]:
        words = words[2:] if words[1:2] == ["-n"] else words[1:]
    if words[:2] == ["docker", "container"]:
        words = ["docker", *words[2:]]
    if words[:2] in (["docker", "restart"], ["docker", "start"]):
        return _says_dev(words[4:] if words[2:3] in (["-t"], ["--time"]) and words[3:4] and words[3].isdigit() else words[2:])
    if words[:2] == ["docker", "compose"] or words[:1] == ["docker-compose"]:
        rest = words[2:] if words[0] == "docker" else words[1:]
        project, rest = (rest[1:2], rest[2:]) if rest[:1] in (["-p"], ["--project-name"]) else ([rest[0].partition("=")[2]], rest[1:]) if rest and rest[0].startswith("--project-name=") else ([], [])
        flags = [w for w in rest[1:] if w.startswith("-")]
        return _says_dev(project) and (rest[:1] == ["restart"] and not flags or rest[:1] == ["up"] and {"-d", "--detach"}.intersection(flags) and (
            {"-d", "--detach", "--build", "--no-deps", "--force-recreate", "--wait"}.issuperset(flags)))
    if words[:2] in (["pm2", "restart"], ["pm2", "reload"]):
        return _says_dev(words[2:-1] if words[-1] == "--update-env" else words[2:])
    if words[:2] == ["systemctl", "--user"]:
        words = ["systemctl", *words[2:]]
    return words[:2] in (["systemctl", "restart"], ["systemctl", "start"]) and _says_dev([w.removesuffix(".service") for w in words[2:]])


def _at_a_host(words: list[str]) -> bool:
    program, rest = words[0], words[1:]
    if program in ("fly", "flyctl"):
        if rest[:2] == ["apps", "restart"]:
            return len(rest) == 3 and _says_dev(rest[2:])
        rest = [w for w in rest if w not in ("--remote-only", "--now", "--detach")]
        return rest[:1] == ["deploy"] and len(rest) == 3 and rest[1] in ("-a", "--app") and _says_dev(rest[2:])
    if program == "heroku":
        return len(rest) == 3 and rest[0] in ("restart", "ps:restart", "dyno:restart") and rest[1] in ("-a", "--app") and _says_dev(rest[2:])
    return program == "firebase" and len(rest) == 3 and rest[0] == "deploy" and rest[1] in ("-P", "--project") and _says_dev(rest[2:])


def only_dev(command: str) -> bool:
    line = _quiet(command.strip())
    if len(line) > 2000 or _OTHER.search(line) or _DOMAIN.search(line):
        return False
    far = _SSH.match(line)
    inner = line[far.end():] if far else line
    if far and inner[0] in "\"'":
        if len(inner) < 2 or inner[-1] != inner[0] or inner.count(inner[0]) != 2:
            return False
        inner = _quiet(inner[1:-1].strip())
    folder = _CD.match(inner)
    inner = inner[folder.end():] if folder else inner
    return bool(_PLAIN.fullmatch(inner)) and (_on_the_machine if far else _at_a_host)(inner.split())


def stays_free(step: str, kind: str) -> bool:
    """For a tool that a package runner or a line in quotes starts, `pnpm wrangler deploy`, without the runner: it works on this machine, or it is a preview, or a deploy whose option
    names dev. The gate did not see these before, so they never had a question. The same call without a runner, or behind `npx`, always had one and keeps it."""
    if _NOWHERE.match(step):
        return True
    if _OTHER.search(step) or kind not in ("release", "change"):
        return False
    names = _WHERE.findall(step)
    return bool(_ON_THIS_DESK.match(step)) or kind == "release" and bool(names) and all(name == "preview" or _says_dev([name]) for name in names)


__all__ = ["only_dev", "stays_free"]
