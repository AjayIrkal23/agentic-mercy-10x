"""unwrap.py: the words of one shell step from the program that it runs on: `A=b sudo -u x timeout 30 git push` -> `git push`.

For readers that work on words (`commit_docs_check.py`). Those that work on text have the same list in `shell_steps.py`.
"""
from __future__ import annotations

import ntpath
import re

_ASSIGNS = re.compile(r"[A-Za-z_]\w*\+?=")
_TAKES_A_VALUE = {  # what stands in front of a program: its options whose value is the next word
    "env": "-u -C --unset --chdir", "sudo": "-u -g -p -C -T -R -D -h -U --user --group --prompt", "doas": "-u -C", "exec": "-a", "nice": "-n --adjustment", "ionice": "-c -n",
    "timeout": "-k -s --kill-after --signal", "flock": "-w -E --timeout --wait --conflict-exit-code", "stdbuf": "-i -o -e", "xargs": "-n -P -I -L -d -a -E -s",
    "systemd-run": "-p -u --property --unit --slice", **dict.fromkeys("command nohup setsid time then do else if elif while until !".split(), "")}
_OWN_WORDS = {"timeout": 1, "flock": 1}  # `timeout 30`, `flock /run/x.lock`


def unwrapped(words: list[str]) -> list[str]:
    at = 0
    while at < len(words):
        head = ntpath.basename(words[at]).lower()
        if _ASSIGNS.match(words[at]):
            at += 1
            continue
        if head not in _TAKES_A_VALUE:
            break
        values, own, at = _TAKES_A_VALUE[head].split(), _OWN_WORDS.get(head, 0), at + 1
        while at < len(words) and (own or words[at].startswith("-")):
            if words[at] == "-c" and head == "flock" and not own:  # `flock x.lock -c 'git push'`: a shell runs it
                return ["sh", *words[at:]]
            option = words[at].startswith("-")
            own -= not option
            at += 2 if option and words[at] in values else 1
    return words[at:]


__all__ = ["unwrapped"]
