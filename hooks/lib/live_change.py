"""live_change.py: what a shell command changes on another machine, in a database there, or at a hosting service. For production-gate.py.

    finding(command, files, gate, own, cwd) -> (kind, what)
    note(own, command)                      -> what the session has made for itself on other machines, to be kept for the next call

kind is a level of `owner_word.py` ("release", "change", "rows", "stop", "delete", "push"), "money", or "" for what only reads, a dry run and a transaction that is
rolled back. ``files`` are the script files the command runs, as text (`run_files.py`). ``gate`` is dangerous-bash-gate.py: it knows what a line runs behind ssh
(quotes, heredocs, variables), and data that is lost at once (`rm -rf`, DROP, volumes) is its own part. ``own`` holds the containers this session made, which it
may remove again, and its tunnels: a port of this machine that leads to another one.

Steps are read as `shell_steps.py` describes, so a word in a text is no command. What this machine runs for itself, its containers and test databases, is none.
"""
from __future__ import annotations

import re

from lib import admin_tools, databases, dev_target, http_calls, run_files
from lib.package_runners import of_a_package
from lib.shell_steps import PATH, pieces, shown, steps, to_the_verb

_COMPOSE = r"docker(?:\s+|-)compose\b[^\n]{0,300}?\s"
_SERVICE = r"(?:node|npm|nginx|apache2?|httpd|caddy|traefik|mongod?|postgres|mysqld?|redis\S*|dockerd|containerd|java|php\S*|sshd|pm2|coolify\S*)"
_RUNS = r"(?:node|bun|deno|tsx|ts-node|python[\d.]*|ruby|php)\s+(?:(?:-r|--require|--import|--loader|--env-file|-W|-X)\s+(?!-)\S+\s+|-\S+\s+)*"  # up to the name of the script
_ON_A_SERVER = (  # a step on another machine
    ("stop", r"systemctl\s+(?:-\S+\s+)*(?:stop|disable|mask|kill|poweroff|halt|suspend|hibernate|isolate)\b|service\s+\S+\s+stop\b|docker\s+(?:container\s+)?(?:stop|rm|kill|pause)\b"
             r"|docker\s+(?:service|stack|swarm|node)\s+(?:rm|remove|leave)\b|docker\s+service\s+scale\s+\S+=0\b|" + _COMPOSE + r"(?:down|stop|rm|kill|pause)\b|pm2\s+(?:delete|stop|kill)\b"
             r"|/etc/init\.d/\S+\s+stop\b|supervisorctl\s+(?:stop|shutdown)\b|nginx\s+-s\s+(?:stop|quit)\b|(?:shutdown|poweroff|halt)(?![\w.-])|crontab\s+-r\b|kubectl\s+(?:delete\s+pods?/?|drain|cordon)\b|kubectl\s+scale\b[^\n]*=0\b"
             r"|(?:pkill|killall)\s(?:-\S+\s+)*[\"']?" + _SERVICE + r"\b"),
    ("delete", r"docker\s+volume\s+(?:rm|remove|prune)\b|kubectl\s+delete\b|dropdb\b|mysqladmin\b[^\n]*\sdrop\b|mongo(?:restore|import)\b(?![^\n]*--dryRun)[^\n]*--drop\b|pg_restore\b[^\n]*\s(?:-\w*c\w*|--clean)(?=\s)"
               r"|" + _RUNS + r"[\w./~$-]+\.(?:[cm]?[jt]s|py|rb|php)\b(?![^\n]*--dry)[^\n]*\s--(?:drop|delete|purge|wipe|truncate|reset|remove)(?:-\w+)*(?=\s|$)"),
    ("change", r"docker\s+update\b|(?:apt|apt-get|dnf|yum|snap|apk)\s+(?![^\n]*(?<=\s)(?:-s|--simulate|--dry-run|--just-print)(?=\s|$))(?:-\S+\s+)*(?:install|remove|purge|autoremove|upgrade|full-upgrade|dist-upgrade|refresh)\b|ufw\s+(?!status|show|--dry)\w"
               r"|ip6?tables\s+(?:-t\s+\S+\s+)?-[AIDFXPR]\b|nft\s+(?:add|delete|flush|insert)\b|(?:useradd|adduser|userdel|deluser|usermod|passwd|chpasswd)\b|crontab\s+(?!-l\b|-u\s+\S+\s+-l\b)\S"
               r"|kubectl\s+(?:patch|set|replace|edit)\b"),
    ("rows", r"mongo(?:restore|import)\b(?![^\n]*(?:--dryRun|--version|--help))|pg_restore\b(?![^\n]*\s(?:-(?:l|f|V)|--(?:list|file|version|help))(?:[\s=]|$))"
             r"|" + _RUNS + r"[\w./~$-]*(?:backfill|migrat|seed|import|restor|repair|convert|renam|merg|updat|fix)[\w-]*\.(?:[cm]?[jt]s|py|rb|php)\b[^\n]*\s--(?:apply|execute|commit|write|confirm|yes|force|live)\b"),
    ("release", r"systemctl\s+(?:-\S+\s+)*(?:start|enable|restart|try-restart|reload|reload-or-restart|daemon-reload|reboot)\b|(?:service\s+|/etc/init\.d/)\S+\s+(?:start|restart|reload)\b|docker\s+(?:container\s+)?(?:start|restart|unpause)\b|" + _COMPOSE + r"(?:start|restart|up)\b"
                r"|docker\s+(?:service\s+(?:update|create)|stack\s+deploy)\b|docker\s+(?:system|container|image|network|builder)\s+prune\b|docker\s+(?:rmi|image\s+rm|network\s+rm)\b"
                r"|pm2\s+(?:start|restart|reload|startOrRestart|gracefulReload|save)\b|supervisorctl\s+(?:start|restart|reload|reread|update)\b|nginx\s+-s\s+reload\b|reboot(?![\w.-])|(?:tel)?init\s+[06]\b|kubectl\s+(?:apply|rollout\s+(?:restart|undo))\b"),
)
_A_SCRIPT = _RUNS + r"[\w./~$-]*?"  # `node scripts/send-reminders.js --all --live`
_FOR_REAL = r"[\w-]*\.(?:[cm]?[jt]s|py|rb|php)\b(?![^\n]*--(?:dry|preview|test))[^\n]*\s--(?:all|live|send|confirm|apply|execute|yes|prod\w*|now|real)(?=[\s=]|$)"
_AT_A_HOST = (  # a step on this machine that changes a service elsewhere
    ("delete", r"aws\s[^\n]*\s(?:delete|terminate|purge|deregister)-[\w-]+|aws\s+s3\s+(?:rm|rb|mv)\b|(?:gcloud|az|doctl|hcloud|cntb|oci|linode-cli)\b[^\n]*[\s-](?:delete|destroy|remove|cancel|purge)\b"
               r"|rclone\s+(?:purge|delete|deletefile|rmdirs?|sync|move)\b|mc\s+(?:rm|rb)\b|mc\s+mirror\b[^\n]*--(?:remove|overwrite)\b|s3cmd\s+(?:del|rb)\b|(?:terraform|tofu|pulumi)\s+destroy\b|helm\s+(?:uninstall|delete)\b"
               r"|kubectl\s+delete\b|(?:fly|flyctl|heroku)\s[^\n]*(?:destroy|pg:reset)|vercel\s+(?:rm|remove|env\s+rm|domains\s+rm)\b|wrangler\s+(?:delete|\S+\s+(?:\S+\s+)?delete)\b|railway\s+(?:down|delete)\b"
               r"|firebase\s+\S*(?::delete|:disable)\b|supabase\s+(?:projects\s+delete|db\s+reset\b[^\n]*--(?:linked|db-url))\b|(?:gh|glab)\s+(?:repo|release|secret|variable|run|gist|cache|ssh-key|gpg-key|label|environment|schedule)\s+(?:delete|delete-asset|remove)\b|(?:gh|glab)\s+api\s[^\n]*\bDELETE\b|gh\s+pr\s+close\b[^\n]*(?:--delete-branch|\s-d\b)"
               r"|npm\s+unpublish\b|git\s+push\b[^\n]*\s(?:--delete|-d|--mirror|--prune|:[\w/.-]+)(?=\s|$)"),
    ("stop", r"aws\s[^\n]*\s(?:stop|reboot|disable)-[\w-]+|(?:gcloud|az|doctl|hcloud|cntb)\s[^\n]*\s(?:stop|reset|restart|reboot|shutdown|power-off|deallocate)\b|kubectl\s+(?:drain|cordon)\b|kubectl\s+scale\b[^\n]*=0\b"
             r"|coolify\s[^\n]*\sstop\b"),
    ("change", r"(?:terraform|tofu)\s+apply\b|pulumi\s+up\b|ssh-copy-id\s|ansible(?:-playbook)?\s(?![^\n]*--(?:check|syntax-check|list)\b)|kubectl\s+(?:patch|set|replace|edit)\b|(?:fly|flyctl)\s+(?:scale|secrets\s+(?:set|unset))\b"
               r"|wrangler\s+(?:secret\s+put|d1\s+execute\b[^\n]*--remote)\b|supabase\s+(?:db\s+push|secrets\s+set)\b|(?:gh|glab)\s+(?:repo\s+(?:archive|unarchive|rename|edit|transfer|deploy-key\s+add)|(?:secret|variable)\s+(?:set|update)|workflow\s+(?:disable|enable)|run\s+cancel|(?:ssh|gpg)-key\s+add|ruleset\s+\w*(?:create|edit))\b"
               r"|(?:gh|glab)\s+api\s(?![^\n]*(?:\bgraphql\b|(?:-X|--method)[= ]?\s*GET\b))[^\n]*(?:(?:-X|--method)[= ]?\s*(?:PUT|PATCH|POST)\b|\s(?:-f|-F|--field|--raw-field|--input)[= ])"),
    ("release", r"helm\s+(?:upgrade|install|rollback)\b|kubectl\s+(?:apply|rollout\s+(?:restart|undo))\b|(?:fly|flyctl)\s+deploy\b|vercel\b(?!\s+(?:-\S+\s+)*(?:ls|list|inspect|logs?|env|domains|whoami|pull|build)\b)[^\n]*\s(?:--prod\b|deploy\b|promote\b|rollback\b)|netlify\s+deploy\b[^\n]*--prod\b"
                r"|wrangler\s+(?:deploy|publish)\b|railway\s+up\b|firebase\s+deploy\b|supabase\s+functions\s+deploy\b|eas(?:-cli)?\s+(?:submit|update(?!:(?:list|view|insights|configure))|channel:(?!list|view)|build\b[^\n]*\s--auto-submit)|gh\s+(?:workflow\s+run|run\s+rerun)\b|glab\s+(?:ci|pipeline)\s+(?:run|retry|trigger)\b|aws\s+s3\s+sync\b[^\n]*--delete\b"
                r"|(?:npm|pnpm|yarn|bun|cargo|poetry|uv|flit|hatch|vsce|ovsx|(?:\./)?gradlew?)\s+publish\b(?![^\n]*--dry-run)|(?:npm|pnpm|yarn|bun)\s+(?:run\s+)?(?:deploy|release)(?::\S+)?(?=\s|$)|(?:python[\d.]*\s+-m\s+)?twine\s+upload\b"
                r"|(?:docker|podman)\s+(?:(?:image|compose|manifest)\s+)?push\b|docker\s+(?:buildx\s+)?(?:build|bake)\b[^\n]*\s--push\b|gem\s+push\b|dotnet\s+nuget\s+push\b|mvn\s[^\n]*\bdeploy\b"
                r"|coolify\s+(?:deploy|app|service|database)\s[^\n]*\b(?:deploy|start|restart|uuid)\b"),
    ("push", r"(?:gh|glab)\s+(?:(?:pr|mr)\s+merge|release\s+(?:create|upload|edit))\b"),
    ("money", r"stripe\s+\S+\s+(?:create|update|capture|cancel)\b|" + _A_SCRIPT + r"(?:refund|payout|charge|payroll|settle)" + _FOR_REAL),
    ("send", _A_SCRIPT + r"(?:send|notif|remind|broadcast|newsletter|mailing|campaign|whatsapp|sms|invite)" + _FOR_REAL
             + "|" + _RUNS + r"[\w./~$-]+\.(?:[cm]?[jt]s|py|rb|php)\b(?![^\n]*--(?:dry|preview|test))[^\n]*\s--(?:send|notify)(?:-(?:all|now|e?mails?))?(?=[\s=]|$)"),  # `daily-report.ts --to all --send`
)
_SERVER_RX, _HOST_RX = ([(kind, re.compile(PATH + r"(?:" + rx + ")", re.I)) for kind, rx in table] for table in (_ON_A_SERVER, _AT_A_HOST))
_WORST = ("delete", "stop", "rows", "money", "send", "change", "release", "push")  # what is hardest to undo decides which word of his it takes

_PART = r"[^\s\"'<>|;&]{0,200}"
_SETTINGS = (rf"[\"']?(?:/etc/|/data/coolify/|/usr/local/s?bin/|/var/spool/cron|(?!/tmp/){_PART}/\.env(?:\.\w+)*(?=[\s\"';]|$)|(?!/tmp/){_PART}(?:docker-)?compose[\w.-]*\.ya?ml|{_PART}(?:Caddyfile|authorized_keys))")
_WRITES_SETTINGS = (re.compile(r"(?<![0-9&])>>?\s*" + _SETTINGS), re.compile(  # a redirect anywhere; a program at the start: `cp` and `ln` write their last argument, the others any
    PATH + rf"(?:(?:tee|sed(?=[^\n]*\s-\w*i)|rm|mv|truncate|unlink)\s(?:[^\n]*?\s)?{_SETTINGS}|(?:cp|ln|install)\s[^\n]*\s{_SETTINGS}[^\s]*$)"))

_INTERPRETER = re.compile(r"(?<![\w./-])(?:python[\d.]*|node|bun|deno|ruby|php|tsx)(?:\s|$)")
_TYPED_CODE = re.compile(_INTERPRETER.pattern + r"[^\n;|&'\"]{0,200}?(?:-e|-c|-p|-r|--eval|\beval)\s+(\"(?:[^\"\\]|\\.)*\"|'[^']*')")
_REDIRECT = re.compile(r"\d*&?>>?\s*\S+|<\s*\S+")
_CODE_WRITES = re.compile(r"\bopen\(\s*\\*[\"'](?=[^\"']{1,200}\\*[\"']\s*,\s*\\*[\"'][wax])([^\s\"'\\]+)|\b(?:writeFile|appendFile|unlink|rename)(?:Sync)?\(\s*\\*[\"']([^\s\"'\\]+)")
_KEPT_FILE = re.compile(r"(?!/tmp/).*(?:/\.env(?:\.\w+)*|\.(?:db|sqlite3?|conf|cnf|ya?ml|pem|key|service|ini|toml))$")
_CLUSTER = re.compile(PATH + r"(?:kubectl|oc|helm)\s")  # started here, they work on the machines of a cluster
_ONLY_TRIES = re.compile(r"\s--dry-run(?:=(?:client|server|true))?(?=\s|$)")
_ON_THIS_DESK = re.compile(_ONLY_TRIES.pattern + r"|\s--(?:kube-)?context[= ](?:kind-|k3d-|minikube|docker-desktop|rancher-desktop|orbstack|colima)")
_SSH_VALUE = re.compile(r"-[a-zA-Z]*[bcDEeFIiJLlmOopQRSWw]$")  # ssh options whose value is the next word
_MADE = re.compile(r"\bdocker\s+(?:run|create)\s[^;&|]{0,2000}?--name[ =]([\w.-]+)")
_GOES = re.compile(r"\bdocker\s+(?:container\s+)?(?:stop|rm|kill|rename)\s+((?:[\w.$-]+\s*){1,40})")
_TUNNEL = re.compile(r"\bssh\s[^\n;|]{0,300}?-\w*L\s*[\"']?(?:[\w.*]{1,40}:)?(\d{2,5}):")


def _going(command: str) -> set:
    return {name for m in _GOES.finditer(command) for name in m[1].split() if not name.startswith("-")}


def really_made(own: dict, command: str, went_well) -> dict:
    """``own`` without the containers of this command whose `docker run` had failed: where the name is taken, `docker rm -f web` would remove somebody else's."""
    calls = own.get("calls") or {}
    lost = {name for name in _going(command) & set(own.get("containers") or ()) if not any(went_well(*call) for call in calls.get(name, ()))}
    return {**own, "containers": [name for name in own.get("containers") or () if name not in lost]}


def note(own: dict, command: str, cwd: str = "", call: tuple = ("", "")) -> dict:
    """What the session has made elsewhere, after this command. ``call``: its id and that of the agent, for `really_made`."""
    scripts = {**(own.get("scripts") or {}), **{name: databases.of_script(body) for name, body in run_files.placed(command, cwd).items()}}
    made, others, now = set(own.get("containers") or ()), set(own.get("others") or ()), set(_MADE.findall(command))
    others |= _going(command) - made  # it was there before: what takes its place is not the session's own
    all_made = sorted(made | now - others)[-200:]
    calls = {name: [*((own.get("calls") or {}).get(name) or ()), *([list(call)] if name in now else ())][-5:] for name in all_made}
    return {"containers": all_made, "others": sorted(others)[-200:], "calls": calls, "scripts": dict([*scripts.items()][-200:]),
            "tunnels": sorted({*(own.get("tunnels") or ()), *_TUNNEL.findall(command)})[-20:], "files": list(dict.fromkeys([*(own.get("files") or ()), *sorted(admin_tools.put(command))]))[-300:]}


def _behind_ssh(step: str) -> str:
    """`ssh -p 22 root@h systemctl stop x`, without quotes: what runs there, also behind a second `ssh`."""
    for _ in range(4):
        if not step.startswith(("ssh ", "sshpass ", "plink ")):
            break
        words = step.split()
        if words[0] == "sshpass":
            words = words[words.index("ssh"):] if "ssh" in words else []
        i = 1
        while i < len(words) and words[i].startswith("-"):
            i += 2 if _SSH_VALUE.match(words[i]) else 1
        step = next(steps(" ".join(words[i + 1:])), "")
    return step


def _named(step: str) -> tuple[str, str, list[str]]:
    """(program, verb, names) of a step that starts or stops something: `docker stop -t 10 web` -> ("docker", "stop", ["web"])."""
    words = _REDIRECT.sub(" ", step).split() or [""]
    program, rest = words[0].rsplit("/", 1)[-1].lower(), words[1:]
    if program == "docker-compose" or program == "docker" and rest[:1] == ["compose"]:
        return "compose", next((w for w in rest if w in ("up", "start", "restart", "down", "stop", "rm", "kill")), ""), ["*"]
    while rest and (rest[0].startswith("-") or rest[0] == "container"):
        rest = rest[1:]
    if program == "service":
        rest = rest[1:2] + rest[:1]
    if program not in ("docker", "pm2", "systemctl", "service") or not rest:
        return program, "", []
    if program == "docker" and rest[0] in ("run", "create"):
        named = [w.partition("=")[2] or after for w, after in zip(rest, [*rest[1:], ""]) if w.partition("=")[0] == "--name"]
        return program, rest[0], named[:1]
    return program, rest[0].lower(), [w for before, w in zip(rest, rest[1:]) if not w.startswith("-") and before not in ("-t", "--time", "-s", "--signal")]


def _on_a_server(far: str, made: set, files: set) -> tuple[str, str]:
    there = [to_the_verb(step) for step in map(_behind_ssh, steps(far)) if not (_CLUSTER.match(step) and _ONLY_TRIES.search(step))]
    comes_back, found, beside = set(), {}, {}  # what the same line starts again: replacing it is a release and no stop. ``beside``: `tar` and `git pull`, told only when nothing else is left
    for step in filter(None, there):
        program, verb, names = _named(step)
        if verb in ("up", "start", "restart", "run", "create", "reload", "startorrestart"):
            comes_back.update((program, name) for name in [*names, *(["all"] if program == "pm2" else [])])
    for step in filter(None, there):
        for kind, rx in _SERVER_RX:
            hit = rx.match(step)
            if hit:
                if kind == "stop":
                    program, _, names = _named(step)
                    if program == "docker" and names and made.issuperset(names):
                        break  # its own container
                    kind = "release" if names and comes_back.issuperset((program, name) for name in names) else kind
                found.setdefault(kind, shown(step))
                break
        else:
            hit = _WRITES_SETTINGS[0].search(step) or _WRITES_SETTINGS[1].match(step)
            if hit:
                found.setdefault("change", "a change of `" + (hit.group().split()[-1] + re.match(r"[\w./~$-]*", step[hit.end():])[0]).strip("\"'>")[:60] + "`")
            else:
                beside.setdefault(*admin_tools.there(step, files))
    kind = next((k for k in _WORST if k in found or k in beside), "")
    return (kind, f"{found.get(kind) or beside[kind]} on another machine") if kind else ("", "")


def _at_a_host(step: str) -> list[tuple[str, str]]:
    return [(kind, shown(step)) for kind, rx in _HOST_RX if rx.match(step)] or [f for f in [admin_tools.account(step)] if f[0]]


def finding(command: str, files: str, gate, own: dict | None = None, cwd: str = "", opened: bool = False) -> tuple[str, str]:
    """``opened``: a further reading of a command (`dispatch._views`), so nothing in it was read before."""
    command, files = (part.replace("\\\n", " ").replace("\\|", " ") for part in (command, files))  # a pipe with a backslash belongs to a pattern
    text, found, own = command + files, [], own or {}
    made, tunnels = set(own.get("containers") or ()), {*(own.get("tunnels") or ()), *_TUNNEL.findall(text)}
    placed = {*(own.get("files") or ()), *admin_tools.put(text, now=True)}
    sent = databases.sent(command, cwd)
    scripts = {**sent, **(own.get("scripts") or {}), **{name: databases.of_script(body) for name, body in run_files.placed(command, cwd).items()}, **{name: "" for name in re.findall(r"^# (\S+)$", files, re.M)}}
    if re.search(r"\b(?:ssh|sshpass|kubectl|plink)\b", text):
        far, raw = gate._carried(text, gate._REMOTE_RE)
        found += [_on_a_server(admin_tools.without_new_clones(far), made, placed), databases.of_the_app([*map(_behind_ssh, steps(far))], raw)]
        if (gate._DB_RE.search(far) or databases.DRIVER.search(raw)) and not databases.says_dry(far):
            found += [databases.statement(raw), databases.loads(far, scripts, command)]
            found += [(kind, f"`{name[:60]}`, a file with statements for a database on another machine") for name, kind in sent.items() if gate._DB_RE.search(far)]
        found += [http_calls.in_shell(step, True) for step in steps(http_calls.filled(raw)) if http_calls.HTTP.search(step[:200] + " ")]
        found += [("change", f"code that writes `{file[:60]}` on another machine") for m in _CODE_WRITES.finditer(raw) if _KEPT_FILE.match(file := m[1] or m[2])]
    bare, typed = gate._strip_quoted(text), gate._strip_heredocs(text)
    if re.search(r"DOCKER_HOST=(?:ssh|tcp)|\bdocker\s+(?:-H|--host|--context|-c)\b|\bdocker\s+context\s+use\s+(?!default\b|desktop)", bare):  # the same docker commands, sent to another machine
        found.append(_on_a_server(re.sub(r"\bdocker\s+(?:(?:-H|--host|--context|-c)[= ]\s*\S+\s+)+", "docker ", bare), made, placed))
    here = [to_the_verb(step) for step in steps(bare) if not (_CLUSTER.match(step) and _ON_THIS_DESK.search(step))]
    found.append(_on_a_server("\n".join(step for step in here if _CLUSTER.match(step)), made, placed))
    found += databases.findings(command, files, gate, cwd, tunnels, scripts)
    if re.search(r"\bgh\s+api\s+graphql\b", bare) and re.search(r"\bmutation\b", typed):
        found.append(("change", "a mutation through the API of GitHub"))
    for step in here:
        plain, behind = _at_a_host(step), to_the_verb(of_a_package(step))  # `npx vercel --prod` is read as it stands, `pnpm dlx netlify-cli deploy --prod` by what it starts
        found += [f for f in plain + (_at_a_host(behind) if behind != step else []) if plain and not opened or not dev_target.stays_free(behind, f[0])]
    if "scp" in bare or "rsync" in bare:
        found += [admin_tools.copies(step) for step in pieces(http_calls.filled(typed))]
    lines = re.split(r"&&|\|\||;|\n", http_calls.filled(typed)) if http_calls.HTTP.search(typed) else ()
    found += [http_calls.in_shell(line, databases.by_tunnel(line, tunnels)) for line in lines if http_calls.HTTP.search(line) and not re.match(r"\s*(?:grep|rg|echo|printf|git|sed|cat|awk)\b", line)]
    if _INTERPRETER.search(bare):
        sent_in = [(head, body) for head, body in gate._heredoc_bodies(text) if _INTERPRETER.search(gate._strip_quoted(head))]
        found += http_calls.in_code("\n".join([*gate._quoted_bodies(typed), *(body for _, body in sent_in)]), text)
        found.append(http_calls.by_library("\n".join([*_TYPED_CODE.findall(gate._strip_heredocs(command)), *(body for head, body in sent_in if run_files.END not in head)])))  # not a file: any server holds a `sendMail(`
    return next((f for unsure in (False, True) for kind in _WORST for f in found if f[0] == kind and (databases.UNKNOWN in f[1]) is unsure), ("", ""))  # what is certain comes first


__all__ = ["finding", "note", "really_made"]
