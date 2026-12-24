"""secret_prints.py: would a command put the values of secrets into the conversation, where they are stored, or send them to another host? For production-gate.py.

    finding(command, load) -> ("secret", what), ("upload", what) for a copy with scp or rsync, or ("", "")

Loading a file (`. .env`), its variable names, a count, a hash, and a value that goes from `$( )` straight into another program pass. ``load`` gives dangerous-bash-gate.py, which reads heredocs.
"""
from __future__ import annotations

import re

SECRET = re.compile(r"(?<![\w-])\.env(?:\.[\w-]+)*(?![\w/-])|\.credentials\.json$|\.ssh/[\w.-]+$|(?<![\w-])id_(?:rsa|ed25519|ecdsa)$"
                    r"|\.pgpass$|\.netrc$|\.git-credentials$|\.aws/credentials$|\.config/gh/hosts\.yml$|\.pem$")
HARMLESS = re.compile(r"\.(?:example|sample|template|dist|test|vault|pub)$|\.ssh/(?:config|known_hosts)")
_NAMED = re.compile(r"\.env|credentials|\.ssh/|id_|\.pem|\.pgpass|\.netrc|gh/hosts")
PRINTERS = frozenset("cat bat less more head tail nl tac strings xxd od hexdump base64 sed sort paste column get-content gc type".split())
SENDERS = frozenset("curl wget http nc ncat scp rsync sftp rclone gh aws".split())
COPIES = frozenset("scp rsync sftp".split())
SEARCHERS = frozenset("grep egrep rg awk".split())
SECRETISH = re.compile(r"pass|secret|token|key|pwd|cred|(?:mongo|postgres|pg|redis|database|db|amqp|smtp)\w*_?(?:uri|url|dsn)|\s-v\b|\s['\"]?[.^]['\"]?\s", re.I)
KEY_OPTIONS = frozenset("-i --key --cert --cacert --netrc-file --env-file -e --exclude --include".split())
SKIP_WORDS = re.compile(r"sudo$|time$|nohup$|command$|env$|(?:\S*/)?mercy-run$|-\w$|\w+=")
# filters after which no value is left: names only, a count, a hash, a file
NO_VALUES = re.compile(r"\bcut\b[^|]*-f\s*1\b|\bwc\b|\b(?:sha|md5)\w*sum\b|\bgrep\s+-\w*[cqlo]\w*\b|\bsed\b[^|]*(?:=|\s-\w*i)|\bawk\b[^|]*\$1\b"
                       r"|(?<![0-9&])>\s*(?!&)\S|\bjq\b.*\bkeys\b")
# every variable of an app that runs, or a secret out of a store. In `$( )` it is used and not shown
_SHOWS_VALUES = re.compile(
    r"\b(?:docker|podman|kubectl|oc|ssh)\s[^|]{0,400}?\s(?:printenv|env)\s*(?=$|[|\"')]|2>)|(?<!\blen )\.Config\.Env\b(?![^|]{0,200}?\{\{\s*if\b)|\bkubectl\s[^|]{0,200}?\bget\s+secrets?[ /][^|]{0,200}?\s(?:-o|--output)\b"
    r"|\bdocker(?:-|\s+)compose\s(?![^|]{0,400}?\s(?:--quiet|-q|--services|--images|--volumes|--profiles|--hash|--no-env-resolution)\b)[^|]{0,300}?\bconfig\b"
    r"|\b(?:aws\s+secretsmanager\s+get-secret-value|gcloud\s+secrets\s+versions\s+access|vault\s+(?:kv\s+get|read)|op\s+(?:read|item\s+get)|az\s+keyvault\s+secret\s+show|gpg\s[^|]{0,100}?--export-secret)"
    r"|\bgh\s+auth\s+(?:token\s*(?=$|[\"')])|status\b[^|]{0,100}?\s(?:-t|--show-token)\b)|\bjq\s+(?:-\w+\s+){0,4}['\"]?\.?(?:mcpServers[^|'\"\s]*)?['\"]?\s+\S{0,200}\.claude\.json\b"
    r"|\b(?:cat|bat|less|more|head|tail|sed)\s[^|]{0,200}?\.claude\.json\b(?!\s*\|\s*(?:python|node|jq))"
    r"|\bgit\s[^|]{0,200}?\b(?:show|cat-file)\s[^|]{0,200}?:\S{0,200}?\.env(?!\S*(?:example|sample|template))(?:\.[\w-]+)*(?=[\s\"')]|$)"
    r"|(?:\bprint|\bconsole\.log|\bputs|\.write)\s*\(\s*(?:\w+\s*\(\s*)?(?:open|(?:[\w.()'\"]{1,40}\.)?readFileSync|(?:pathlib\.)?Path)\s*\(\s*\\?['\"][^'\"\n]{0,200}?\.env\b(?!\.(?:example|sample|template))")
_LOADS, _ALL_OF_IT = re.compile(r"(?:^|[;&\n]\s*)(?:\.|source)\s+[^\s;&|]*\.env\b"), re.compile(r"\s*(?:env|printenv|export\s+-p|declare\s+-x)\s*(?=$|\||2>)")  # `. .env; env | sort`
_ONE_OF_THEM = re.compile(r"\|\s*(?:e?grep|rg|awk)\s")
# Coolify writes the value of every variable into these
_HOSTED, _PRINTS = re.compile(r"/data/coolify/(?:databases|applications|services)/[^\s\"';|&]+\.ya?ml"), re.compile(r"(?<![\w./-])(?:cat|bat|less|more|head|tail|nl|sed|strings)\s")
_STEPS = re.compile(r"&&|\|\||;|\n")


def _values(command: str) -> str:
    """The first call that prints all values of something, with no filter behind it."""
    loaded = _LOADS.search(command)
    if not loaded and not _SHOWS_VALUES.search(command):
        return ""
    for line in _STEPS.split(re.sub(r"\$\([^()]*\)|`[^`\n]*`", " ", command)):
        shows = _SHOWS_VALUES.search(line) or loaded and _ALL_OF_IT.match(line)
        if shows and not NO_VALUES.search(line[shows.end():]) and not (_ONE_OF_THEM.search(line, shows.end()) and not SECRETISH.search(line[shows.end():])):
            return " ".join(shows[0].split())[:90]
    return ""


def finding(command: str, load) -> tuple[str, str]:
    if "<<" in command:  # the body of a heredoc is a text, unless a shell reads it
        gate = load()
        for head, body in gate._heredoc_bodies(command):
            if not gate._HEREDOC_EXEC_RE.search(gate._strip_quoted(head)):
                command = command.replace(body, "")
    for line in command.split("\n") if "/data/coolify/" in command else ():
        if (file := _HOSTED.search(line)) and (printer := _PRINTS.search(line[:file.start()])) and not NO_VALUES.search(re.sub(r"<[\w ]*>", "", line[printer.start():file.end()] + re.split(r";|&&", line[file.end():])[0])):
            return "secret", f"the contents of `{file[0][:120]}`"
    if shown := _values(command):
        return "secret", f"every value that `{shown}` prints"
    for line in _STEPS.split(command):
        if not _NAMED.search(line):
            continue
        first, _, rest = line.partition("|")
        words = re.sub(r"[\"'()<>]", " ", first).split()
        while words and SKIP_WORDS.match(words[0]):
            words = words[1:]
        if len(words) > 2 and words[0] in ("ssh", "sshpass"):  # `ssh h 'cat /srv/.env'`: what runs there prints here
            at = next((i for i, w in enumerate(words) if w.rsplit("/", 1)[-1] in PRINTERS), len(words))
            words = words[at:]
        files = [w.rpartition("@")[2] if w.startswith("@") or "=@" in w else w for prev, w in zip(words, words[1:])
                 if prev.rstrip("=") not in KEY_OPTIONS and w.partition("=")[0] not in KEY_OPTIONS]
        files = [w for w in files if SECRET.search(w) and not HARMLESS.search(w)]
        if not files:
            continue
        program = re.split(r"[/\\]", words[0])[-1].lower().removesuffix(".exe")
        if program in SENDERS and not re.match(r"(?![A-Za-z]:[\\/])[^/\\]*:", files[0]):  # `scp host:/x/.env .` fetches
            return "upload" if program in COPIES else "secret", f"an upload of `{files[0][:120]}`"
        prints = program in PRINTERS or (program in SEARCHERS and not rest and SECRETISH.search(first))
        if prints and not NO_VALUES.search(line):
            return "secret", f"the contents of `{files[0][:120]}`"
    return "", ""


__all__ = ["finding"]
