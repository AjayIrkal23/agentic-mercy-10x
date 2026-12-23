"""admin_tools.py: programs that manage a machine or an account, and which of their calls only read. For live_change.py.

    there(step, own)   a step on another machine -> (kind, what), ("", "") when it only reads
    account(step)      a step on this machine that works on a hosting account: `aws`, `gcloud`, `vercel`, `terraform`
    copies(step)       `scp` and `rsync` to another machine, by where they write
    put(command)       the files a command places on another machine; later they are the session's own
    without_new_clones(text)   the text without git's work in a folder that the same line has just cloned

A list of harmful calls knows only what somebody thought of: the first one missed 40 of 65 new commands (2026-12-22). So here the calls that read are listed, and any other
call of such a program is a change. A program that is not in the table is no finding, because pieces of awk, JSON and code look like steps too: over 11,000 of them in 30 days.
What a replay of that month showed to be harmless is free: a file copied into a container (gone with the next deploy), and removing a script or a log.
"""
from __future__ import annotations

import re
import shlex
from itertools import islice

from lib.shell_steps import PATH, bare, shown, steps

_TMP = r"[\"']?(?:/var)?/tmp/"
_REDIRECT = re.compile(r"\d*&?>>?\s*&?\S+|<\s*\S+")
_WRITTEN = re.compile(r"(?:(?<![0-9&<>=-])>\s*|\btee\s+(?:-a\s+)?)[\"']?(?!/dev/|(?:/var)?/tmp/)([/~][^\s\"';|&<>()]+)")
_OPTIONS = r"(?:--?[\w-]+(?:=\S+|\s+(?!-)[\w./:@,-]+)?\s+)*?"  # `-n prod --context x`: a value never starts with a dash, or the reading would try every split
_READS = {  # programs: what may follow without his word, in the words of their manuals
    "docker podman nerdctl": r"(?:-\S+\s+)*(?:ps|logs|inspect|images|stats|top|port|version|info|events|diff|history|search|run|create|build|pull|load|tag|save|export|exec|cp|login|wait|attach|manifest"
                             r"|compose\b[^\n]{0,300}?\s(?:ps|logs|config|images|top|ls|version|port|events|exec|run|pull|build|stats)"
                             r"|(?:container|image|volume|network|system|context|node|service|stack|secret|config|plugin|builder|buildx|trust|swarm)\s+(?:ls|list|ps|inspect|logs|stats|top|diff|port|history|df|info"
                             r"|events|show|services|tasks|du|create|pull|build|version|imagetools|ca))\b|-\S+\s*$",
    "docker-compose": r"[^\n]{0,300}?\b(?:ps|logs|config|images|top|ls|version|port|events|exec|run|pull|build)\b",
    "kubectl oc": _OPTIONS + r"(?:get|describe|logs|top|config|version|cluster-info|api-\w+|explain|diff|auth|wait|rollout\s+(?:status|history)|port-forward|events|exec|cp|options|kustomize)\b",
    "systemctl": r"(?:-\S+\s+)*(?:status|show\S*|cat|help|is-\S+|list-\S+|get-default)\b|(?:-\S+\s*)*$", "service": r"\S+\s+status\b|--status-all", "journalctl": r"(?![^\n]*--(?:rotate|vacuum|flush))",
    "pm2": r"(?:-\S+\s+)*(?:ls|l|list|status|jlist|prettylist|show|describe|desc|info|logs?|monit|env|id|pid|ping|report|get|conf|-v|--version)\b", "supervisorctl": r"(?:-\S+\s+)*(?:status|tail|avail|pid|version)\b",
    "nginx": r"(?![^\n]*(?<![\w-])-s\b)", "caddy": r"(?:version|validate|adapt|fmt|list-modules|environ|build-info)\b", "apachectl apache2ctl": r"(?:configtest|status|fullstatus|-[tSvVlLM])",
    "apt apt-get aptitude": r"(?:-\S+\s+)*(?:list|show|search|policy|depends|rdepends|changelog|update|check|download)\b|[^\n]*(?<![\w-])(?:-s|--simulate|--dry-run|--just-print|--version)(?=\s|$)",
    "dpkg": r"-[lLsSpcCI]\b|--(?:list|status|search|get-selections|print|version|compare|audit|contents|info|verify)",
    "snap": r"(?!(?:install|remove|refresh|revert|disable|enable|set|unset|connect|disconnect|start|stop|restart|switch)\b)",  # also a favourite name for a shell function
    "dnf yum zypper apk pacman flatpak brew rpm": r"(?:-\S+\s+)*(?:list|info|search|repolist|repoquery|check-update|history|provides|find|version|services|connections|changes|outdated|deps)\b|-[qQ]\w*\b|--version|-S[si]\b",
    "ufw": r"(?:--dry-run|status|show|version|app\s+(?:list|info))\b", "iptables ip6tables": r"(?:-t\s+\S+\s+)?(?:-[nvxw]+\s+)*-(?:\w*[LSC]\b|-list|V|-version)", "iptables-restore ip6tables-restore": r"--test\b",
    "nft": r"(?:-\S+\s+)*list\b|-v", "firewall-cmd": r"--(?:list|get|state|query|info|version)", "ip": r"(?![^\n]*(?<![\w-])(?:add|del|delete|set|flush|replace|change|append)\b)",
    "ifconfig": r"(?![^\n]*\s(?:up|down|add|del|netmask|mtu)\b)", "nmcli": r"(?![^\n]*\b(?:up|down|modify|mod|add|delete|del|connect|disconnect|reload|set|off|on|edit|import)\b)", "netplan": r"(?:get|status|info)\b",
    "tailscale": r"(?:status|ip|netcheck|ping|version|whois)\b", "wg wg-quick": r"show\w*\b", "tc": r"(?:-\S+\s+)*\w+\s+(?:show|ls|list)\b|-s\b",
    "hostnamectl timedatectl localectl": r"(?:(?:status|show\S*|list-\S+|timesync-status)\b|-\S+)", "loginctl": r"(?:list-|show-|\S+-status)", "resolvectl": r"(?:status|query|statistics)\b",
    "useradd adduser userdel deluser usermod groupadd groupdel groupmod gpasswd chpasswd chsh newusers umount swapoff lvremove lvresize lvextend lvreduce lvcreate lvconvert vgremove vgcreate vgextend vgreduce"
    " pvremove pvcreate pvresize resize2fs xfs_growfs mkswap mke2fs mkfs grub-install update-rc.d dpkg-reconfigure locale-gen a2ensite a2dissite a2enmod a2dismod": r"--(?:help|version)\b",
    "passwd": r"(?:-S|--status)\b", "chage": r"-l\b", "visudo": r"-c\b", "fdisk parted sgdisk gdisk": r"-l\b|--list|-p\b|[^\n]*\bprint\b", "wipefs": r"(?![^\n]*(?:-\w*a|--all))", "tune2fs": r"-l\b",
    "mount": r"(?:-l\b\s*)?(?:-t\s+\S+\s*)?$|--version", "swapon": r"(?:--show|-s\b|--summary)", "mdadm": r"--(?:detail|examine|query)|-[DEQ]\b", "zpool": r"(?:status|list|get|iostat|history|events)\b", "zfs": r"(?:list|get|diff|holds)\b",
    "cryptsetup": r"(?:status|luksDump|isLuks)\b", "fsck e2fsck": r"-[nN]\b", "losetup": r"-[al]\b|--list", "fstrim": r"(?:-n|--dry-run)\b", "sysctl": r"(?![^\n]*(?:=|(?<![\w-])-[wp]\b|--system|--load))",
    "modprobe insmod rmmod": r"(?:-n|--dry-run|--show)", "update-alternatives": r"--(?:display|list|query|get-selections)", "unattended-upgrade unattended-upgrades": r"[^\n]*--dry-run",
    "certbot": r"(?:certificates|plugins|show_account|--version)\b|[^\n]*--dry-run", "acme.sh": r"--(?:list|info|version)\b", "crontab": r"-l\b|-u\s+\S+\s+-l\b", "fail2ban-client": r"(?:-\S+\s+)*(?:status|get|ping|version)\b",
    "screen": r"-(?:ls|list|v)\b", "tmux": r"(?:ls|list-\S+|capture-pane|has-session|has|show\S*|display\S*|-V|info)\b", "fuser": r"(?![^\n]*(?<![\w-])-\w*k)", "rabbitmqctl": r"(?:list_\w+|status|cluster_status|environment|report)\b",
    "pg_ctl pg_ctlcluster": r"(?:[^\n]*\s)?status\b", "restic borg": r"(?:-\S+\s+)*(?:snapshots|check|stats|ls|cat|diff|find|backup|list|info|create)\b", "mc": r"(?:--?\S+\s+)*(?:ls|stat|du|cat|find|tree|head|diff|version|ping|alias\s+(?:ls|list)|admin\s+(?:info|trace|\w+\s+(?:ls|list|info)))\b",
}
# A Windows machine: its programs and the cmdlets of PowerShell. Here the calls that change something are listed, because `net` and `sc` are words of texts too
_WINDOWS = re.compile(
    r"(?P<stop>(?:Stop|Suspend|Disable)-(?:Service|Process|Computer|ScheduledTask|NetAdapter|VM|LocalUser|NetFirewallRule|Windows\w+)\b|net\s+stop\s|sc\s+(?:stop|delete|pause)\s|taskkill\s|shutdown\s+[/-][a-z]\b|schtasks\s+/(?:delete|end)\b"
    r"|wsl\s+--(?:shutdown|terminate|unregister)\b)|(?P<release>(?:Restart|Start)-(?:Service|Computer|ScheduledTask|VM)\b|net\s+start\s+\S|sc\s+start\s|schtasks\s+/run\b|iisreset\b)"
    r"|(?P<change>(?:Set|New|Remove|Add|Enable|Register|Unregister|Rename|Install|Uninstall|Clear|Reset|Format|Initialize)-(?:Service|Computer|ScheduledTask|Net\w+|Local\w+|Volume|Disk|Partition|SmbShare|EventLog|VM|Windows\w+|Package|Module|Mp\w+"
    r"|Appx\w+|ItemProperty|DnsClient\w*|AD\w+|Web\w+|IIS\w+|ExecutionPolicy|Acl)\b|reg\s+(?:add|delete|import|restore|load)\b|netsh\s[^\n]{0,200}?\s(?:add|set|delete|reset)\b|powercfg\s+[/-](?:change|x|setactive|hibernate|h|set\w+index|import|delete)\b"
    r"|bcdedit\s+/(?:set|delete|import|default|timeout)\b|(?:winget|choco|scoop)\s+(?:install|uninstall|upgrade|remove|update|import)\b|net\s+(?:user|localgroup|share)\s+\S+\s+\S|schtasks\s+/(?:create|change)\b|sc\s+(?:create|config)\s|icacls\s"
    r"|takeown\s|diskpart\b|msiexec\s)", re.I)
_STOPS = {"kill": r"-(?:0|l)\b", "pkill killall": r"-(?:0|l)\b|--(?:help|list)"}
_ON_CODE = {  # what a deploy does with the code of an app
    "git": r"(?:-[cC]\s+\S+\s+|--\S+\s+)*(?:status|log|diff|show|branch(?=\s*$|\s+-(?:a|r|v+|l|-\S+)\b)|rev-parse|remote(?=\s*$|\s+(?:-v|show|get-url))|fetch|ls-\w+|describe|blame"
           r"|config\s+(?:(?:--(?:global|system|local|worktree|bool|int|path|show-\w+|name-only|includes|null|type=\S+)|-z|(?:--(?:file|blob|default)[= ]|-f\s+)\S+)\s+)*(?:--get\S*|--list|-l|get|list|[\w.-]+(?=\s*$))"
           r"|stash\s+(?:list|show)|tag(?=\s*$|\s+-[ln]\b)|cat-file|rev-list|reflog|shortlog|grep|check-ignore|worktree\s+list|submodule\s+status|name-rev|merge-base|for-each-ref|archive|count-objects|clone|version|--version)\b",
    "npm pnpm yarn bun pip pip3 composer": r"(?:-\S+\s+)*(?:ls|list|ll|outdated|audit|view|info|show|why|explain|config|root|prefix|bin|whoami|ping|doctor|test|t|freeze|check|version|help"
                                           r"|run\s+\S*(?:test|lint|check)\S*)\b|(?:-v|-V|--version)\b",
    "helm": r"(?:-\S+\s+)*(?:list|ls|status|get|history|show|search|repo|template|lint|version|env|diff|pull|dependency|create|package)\b",
    "unzip": r"-[ltpvZ]\b|[^\n]*\s-d\s*" + _TMP, "tar": r"(?!-?\w*x|--extract|[^\n]*\s(?:-\w*x|--extract))|[^\n]*\s-C\s*" + _TMP}
_THERE = {name: (kind, re.compile(reads)) for kind, table in (("change", _READS), ("stop", _STOPS), ("release", _ON_CODE)) for names, reads in table.items() for name in names.split()}
_ON_FILES = {"mv": "change", "chmod": "change", "chown": "change", "chgrp": "change", "chattr": "change", "setfacl": "change", "rm": "delete", "unlink": "delete", "truncate": "delete", "shred": "delete"}
_SETS = r"\.(?:db|sqlite3?|rdb|aof|mdb|ibd|pem|key|crt|conf|cnf|service|timer|ini|toml)$"  # data and settings: writing over one is a change
_HOLDS = re.compile(_SETS + r"|\.(?:gz|tgz|bz2|xz|zst|zip|7z|tar|sql|dump|bak|bson|archive|pdf|docx?|xlsx?|csv|pptx?|jpe?g|png|webp|heic|gif|mp4|mov|mp3|wav|m4a|env(?:\.\w+)?|ya?ml)$"
                    r"|/(?:uploads?|media|storage|data|db|pgdata|volumes|backups?|ssl|certs)/|[*?]", re.I)
_SETS = re.compile(_SETS, re.I)
_SCRIPT = re.compile(r"(?:bash|sh|\.)?\s*(?:[\w.~$/-]{0,200}/)?[\w.-]*?(?:deploy|roll-?back|restart|install|update|upgrade|migrat|restore|reset|delete|remove|purge|clean-?up|start|stop)[\w.-]*\.(?:sh|bash)(?:\s|$)", re.I)

_ACCOUNT = re.compile(PATH + r"(aws|gcloud|gsutil|bq|az|azcopy|doctl|hcloud|cntb|oci|linode-cli|vultr-cli|scw|ibmcloud|aliyun|civo|upctl|openstack|vercel|netlify|heroku|railway|fly|flyctl|wrangler|firebase-tools|firebase|supabase"
                      r"|convex|render|koyeb|surge|dokku|caprover|kamal|okteto|serverless|sls|cdk|amplify|sst|pscale|neonctl|turso|atlas|argocd|eksctl|flux|nomad|vault|consul|terraform|tofu|pulumi|stripe|shopify|fastlane|doppler|infisical"
                      r"|cloudflared|s3cmd|s5cmd|b2|mc|rclone)(?:@\S+)?(?=\s|$)")
_LOCAL = re.compile(  # work of these programs on this machine
    r"supabase\s+(?:start|stop|init|link|gen|test|seed|db\s+(?:start|diff|dump|pull|lint|query|reset(?![^\n]*--(?:linked|db-url)))|migration\s+(?:new|up(?![^\n]*--(?:linked|db-url)))|functions\s+(?:serve|new))\b"
    r"|firebase\S*\s+(?:emulators:\S+|serve|init|use|setup\S*)|wrangler\s+(?:dev|init|types|pages\s+dev|[^\n]*--local|d1\s+(?:execute|migrations\s+apply)\b(?![^\n]*--remote)|d1\s+migrations\s+create)"
    r"|(?:terraform|tofu|pulumi)\s+(?:init|get|fmt|workspace\s+(?:new|select)|stack\s+(?:init|select)|config|preview|new)\b|netlify\s+(?:dev|build|link|init|functions:(?:create|serve|invoke))\b"
    r"|vercel\s+(?:dev|build|link|init|switch|telemetry|git)\b|stripe\s+(?:listen|trigger|samples|fixtures)\b|convex\s+(?:dev|codegen|data|docs)\b|az\s+account\s+set\b"
    r"|[\w-]+\s+(?:\S+\s+)?(?:auth|login|logout|configure|config\s+(?:set|get|list|use\S*|configurations)|completion)\b"
    r"|(?:aws\s+s3|rclone|mc|s3cmd)\s+(?:-\S+\s+)*(?:cp|copy|copyto|sync|get|mirror)\s+(?:-\S+\s+)*[\"']?(?:s3://\S+|[\w.-]+[:/]\S*)\s+(?:-\S+\s+)*[\"']?(?!s3://|[\w.-]+:)[\w.~/$-]")  # a download
_READ_WORDS = frozenset("get list ls describe show info status log logs tail view search inspect version help whoami pull diff plan validate output outputs open console watch download export print read head lookup query scan"
                        " estimate simulate test check preview explain wait events history top ps ports env vars domains usage account accounts regions sizes pricing cat stat du find tree size lsd lsf lsl lsjson md5sum hashsum about presign"
                        " graph providers state who filter batch dump doctor types listremotes".split())
_WRITES = {  # the words that say how much is lost
    "send": frozenset({"send"}),  # `aws ses send-email`
    "delete": frozenset("delete destroy remove rm rb purge terminate drop prune uninstall wipe unpublish deregister empty del deletefile rmdir rmdirs move".split()),
    "stop": frozenset("stop suspend shutdown disable deallocate pause halt down kill".split()),
    "release": frozenset("deploy promote rollback publish redeploy restart reboot up release push submit apply".split()),
    "change": frozenset("create update set unset put add modify change attach detach associate authorize enable scale resize rename transfer edit patch replace import upload cp sync copy copyto mirror rotate reset rebuild revoke grant alias"
                        " assign invoke start resume allow deny register restore archive taint untaint power poweroff buy purchase link bisync mb mv execute route cleanup".split())}  # `run` is a product of one of them; an unknown word is a change anyway
_COPIES, _REMOTE_PATH = re.compile(r"(?:\S*/)?(?:scp|rsync)\s"), re.compile(r"(?:rsync://[^/\s]+|(?![A-Z]:[\\/])[^/\s:]+:{1,2})(.*)")
_COPY_VALUES = frozenset("-i -P -e -F -o -l -S -J -c -f -T --rsh --exclude --include --filter --exclude-from --include-from --files-from --bwlimit --port --timeout --chmod --chown --link-dest --backup-dir --log-file --rsync-path --max-size --min-size"
                         " --temp-dir --partial-dir --suffix".split())
_SETTINGS_THERE = re.compile(r"^/etc/|^/data/coolify/|compose[\w.-]*\.ya?ml$|(?:Caddyfile|authorized_keys)$")
_CLONE = re.compile(r"\bgit\s+clone\s+([^\n;&|]{1,600}?)\s*(?:2>&1\s*|2>\s?/dev/null\s*)?&&")
_CLONE_VALUES = frozenset("-b --branch -o --origin -c --config --depth --reference -j --jobs --filter --template -u --upload-pack".split())
_AND = re.compile(r"\s*((?:[^\n;&|]|2>&1)+?)\s*(&&|(?=[\n;&|]|$))")
_OPENS_A_DOOR = re.compile(PATH + r"(?:ngrok\s+(?:http|tcp|tls|start)|cloudflared\s+tunnel\s+(?:--url|run)|(?:localtunnel|lt)\s+--port|tailscale\s+(?:funnel|serve))\b")


def there(step: str, own: set) -> tuple[str, str]:
    """``own``: the files this session put on other machines; it may change and remove them again."""
    def free(path: str) -> bool:
        path = path.strip("\"'")
        return bool(re.match(_TMP, path)) or path in own or "$" in path and "/" not in path or "/" not in path and any(p.endswith("/" + path) for p in own)

    what = shown(step)
    program, _, args = step.partition(" ")
    program, args = program.rsplit("/", 1)[-1].lower(), _REDIRECT.sub(" ", args).strip()
    for m in _WRITTEN.finditer(step):
        if _SETS.search(m[1]) and not free(m[1]):
            return "change", f"a change of `{m[1][:60]}`"
    if windows := _WINDOWS.match(re.sub(r"^(\w+)\.exe\b", r"\1", step, flags=re.I)):
        return windows.lastgroup, what
    if program in ("sed", "perl", "ruby", "yq") and re.search(r"(?<![\w-])-\w*i|--in-?place", args):  # edits the file it names last
        return ("", "") if free(args.split()[-1]) else ("change", what)
    if program in _ON_FILES:
        if program == "rm" and re.search(r"(?<![\w-])-\w*[rR]|--recursive", args):
            return "", ""  # a folder is dangerous-bash-gate.py's part
        paths = [w for w in args.split() if not w.startswith("-")][1 if program.startswith("ch") else 0:]
        lost = [p for p in paths if not free(p) and (_ON_FILES[program] == "change" or program == "shred" or _HOLDS.search(p))]
        return (_ON_FILES[program], what) if lost else ("", "")
    kind, reads = _THERE.get(program.partition(".")[0] if program.startswith("mkfs") else program) or ("", None)
    if kind and re.match(r"[\w./~$\"'@-]", args) and not reads.match(args):  # `nginx` alone and `docker (` are words of a text
        return ("", "") if program in ("pkill", "killall") and any(p.rsplit("/", 1)[-1] in args for p in own) else (kind, what)
    return ("release", what) if not kind and _SCRIPT.match(step) else ("", "")


def copies(step: str) -> tuple[str, str]:
    """`scp x h:/etc/y`, `rsync --delete dist/ h:/srv/www/`: what counts is where it is written, the last word. A folder below /tmp there is nobody's."""
    if not _COPIES.match(step := bare(step).strip()):
        return "", ""
    try:
        words = shlex.split(_REDIRECT.sub(" ", step))
    except ValueError:
        words = step.split()
    options = [w for w in words[1:] if w.startswith("-")]
    paths = [w for before, w in zip(words, words[1:]) if not w.startswith("-") and before not in _COPY_VALUES]
    to = _REMOTE_PATH.match(re.sub(r"\$\{\w+:?[-=?+][^}]*\}?", "x", paths[-1])) if len(paths) > 1 else None  # `${TO:-./out}` names no host
    if not to or any(re.fullmatch(r"--dry-run|-[a-zA-Z]*n[a-zA-Z]*", w) for w in options if words[0].endswith("rsync")):
        return "", ""
    what = shown(step)
    if _SETTINGS_THERE.search(to[1]):
        return "change", what
    temporary = re.match(r"/(?:var/)?tmp/[\w.-]", to[1]) and ".." not in to[1]
    return ("release", what) if any(w.startswith("--del") for w in options) and not temporary else ("", "")


def without_new_clones(text: str) -> str:
    """`git clone x app && cd app && git remote set-url ..`: that folder was not there a moment ago, or the line ends at the clone. Only behind `&&`, and no push."""
    for m in islice(_CLONE.finditer(text), 8):
        words = m[1].split()
        names = [w for before, w in zip(["", *words], words) if not w.startswith("-") and before not in _CLONE_VALUES]
        folder, at, inside = names[1] if len(names) == 2 else names[0].rstrip("/").rsplit("/", 1)[-1].removesuffix(".git") if len(names) == 1 else "", m.end(), False
        while folder and (step := _AND.match(text, at)):
            words = step[1].split()
            inside = words[1:] == [folder] if words[:1] == ["cd"] else inside
            if words[:1] == ["git"] and "push" not in words and (inside or words[1:3] == ["-C", folder]):
                text = text[:step.start(1)] + "true".ljust(len(step[1])) + text[step.end(1):]
            at = step.end()
            if not step[2]:
                break
    return text


def put(command: str, now: bool = False) -> set:
    """The files a command copies to or writes on another machine: `docker cp probe.js web:/app/`, `scp x.sh h:/root/`, `> /root/x.json`. ``now``: for this command itself,
    where writing over a setting or a database does not make it the session's own."""
    found = set()
    for step in steps(re.sub(r"[\"'\\]", " ", command)):
        copies = re.search(r"(?:^|\s)(?:docker\s+cp|scp|rsync)\s", step)
        words = [w for w in step[copies.end():].split() if not w.startswith("-")] if copies else []
        if len(words) > 1 and ":" in words[-1]:
            to = words[-1].partition(":")[2].rstrip("/")
            found |= {to, *(f"{to}/{w.rstrip('/').rsplit('/', 1)[-1]}" for w in words[:-1])}
        found.update(m[1] for m in _WRITTEN.finditer(step) if not (now and _SETS.search(m[1])))
    return found - {""}


def account(step: str) -> tuple[str, str]:
    what = shown(step)
    if _OPENS_A_DOOR.match(step):
        return "release", f"{what}, which makes a program of this machine public"
    cli = _ACCOUNT.match(step)
    if not cli or _LOCAL.match(step[cli.start(1):]):
        return "", ""
    words = [w.lower().rsplit(":", 1)[-1] for w in _REDIRECT.sub(" ", step[cli.end():]).split() if not w.startswith(("-", "$", '"', "'"))][:6]
    if not words:  # `vercel` alone deploys, `aws` alone prints its help
        return ("release", what) if cli[1] == "vercel" and not re.search(r"\s--?(?:h|help|v|version)\b", step) else ("", "")
    verbs = {part for w in words for part in (w, w.partition("-")[0])}
    for kind, names in _WRITES.items():
        if verbs & names:
            return kind, f"{what} at a hosting service"
    return ("", "") if verbs & _READ_WORDS else ("change", f"{what} at a hosting service")


__all__ = ["there", "account", "copies", "put", "without_new_clones"]
