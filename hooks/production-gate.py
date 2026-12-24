#!/usr/bin/env python3
"""production-gate.py: PreToolUse check for changes to live systems, and for secrets that would leave the machine.

A call is denied when it would, without the owner having asked for that kind of change (`lib/owner_word`):

- change something through the MCP server of a hosting, cloud, database or payment service (reads pass);
- delete, send, publish or refund through any other outside server (creating and generating pass);
- restart, change, stop or remove something on another machine, in a database there or at a hosting service from a shell command or a script file it runs (`lib/live_change`, `lib/databases`);
- print or upload a secrets file, or print every value of a running app, a compose file or a store of secrets (`lib/secret_prints`). Loading one (`. .env`, `ssh -i key`), its variable names and
  whether it exists pass.

Containers that this session made itself it may also remove. One start or restart of something whose own name says dev or staging needs no word (`lib/dev_target`), unless he said no.
While he is there (his last message is younger than eight minutes) it asks him, for deploys, settings, rows and stops: one click, and it counts like his word for the running task. When
he is away, and for agents and `claude -p`, it denies: a question would stop the work until he is back, also in a session that bypasses permissions. After a deny Claude goes on with the
rest and puts one question at the end. A deletion is never a click. A change in a database whose address nobody here can read is only asked about, never denied. Data that is lost at once on another machine (`rm -rf`, DROP, volumes) is the part of `dangerous-bash-gate.py`.
"""
from __future__ import annotations

import importlib.util
import json
import re
import sys
from pathlib import Path

HOOKS = Path(__file__).resolve().parent
if str(HOOKS) not in sys.path:
    sys.path.insert(0, str(HOOKS))

from lib import gate_words, secret_prints  # noqa: E402
from tool_compat import is_shell_tool  # noqa: E402

LIVE_SERVER = re.compile(
    r"coolify|supabase|razorpay|stripe|paypal|cashfree|vercel|netlify|cloudflare|railway|render|heroku|fly|aws|gcp|gcloud|azure"
    r"|digitalocean|hetzner|contabo|hostinger|godaddy|namecheap|bigrock|dokploy|portainer|mongodb|atlas|neon|planetscale|upstash|firebase|kubernetes|k8s|github|gitlab", re.I)
GIT_HOST, GIT_WORK = re.compile(r"github|gitlab", re.I), frozenset("push merge pull commit branch file files release".split())  # opened by "push" and "merge", like the same work with git
READS = frozenset("get list search find read fetch show describe view check validate help count status logs log explain estimate "
                  "docs overview query lookup resolve preview diff compare history whoami ping test aggregate schema stats indexes size connect "
                  "types export cost".split())
WRITES = frozenset("update create set insert add apply write put patch edit rename import restore reset manage control run execute".split())
KINDS = {  # word in the tool name or its `action` -> the kind of change
    "delete": "delete remove destroy drop purge wipe erase cleanup prune revoke trash".split(),
    "stop": "stop pause disable shutdown suspend".split(),
    "money": "refund payment payments payout payouts charge transfer capture settle settlement subscription renewal void rent buy purchase invoice invoices".split(),
    "send": "send share publish publication mail email post reply forward unsubscribe approve".split(),
    "release": "deploy redeploy restart start rollback rollout promote deployment".split(),
}
OUTSIDE = ("delete", "money", "send", "secret")  # kinds that count on every other server
MAKES_PUBLIC = frozenset({"deploy", "redeploy", "promote", "rollout"})  # and so do these, wherever the page or app goes
ADS = re.compile(r"(?:meta|google|facebook|tiktok|linkedin)_ads_(?!read|get|list|tools|connect)")
SHOWS_SECRETS = re.compile(r"(?:^|_)(?:env_values|secret_values?|reveal\w*|private_key|access_tokens?|credentials)$")
HARMLESS_TOOLS = ("mcp__claude-artifacts__publish", "mcp__claude-artifacts__delete_asset", "mcp__claude_ai_higgsfield__remove_background",
                  "mcp__claude_ai_Higgsfield__remove_background",  # private until shared; an image filter
                  "mcp__claude-code-remote__")  # Claude's own sessions and wake-ups; a later message to itself is how work goes on after a limit
SQL_NOISE = re.compile(r"--[^\n]*|/\*.*?\*/|'(?:[^']|'')*'", re.S)  # comments and values
SQL_DELETES = re.compile(r"\b(?:delete\s+from|drop|truncate)\b", re.I)
SQL_READS = re.compile(r"[\s(]*(?:select|explain|show|with|describe|pragma|table|values)\b", re.I)
SQL_WRITES = re.compile(r"\b(?:insert\s+into|update|delete\s+from|alter|create|drop|truncate|grant|revoke|pg_terminate_backend)\b", re.I)

FAR = re.compile(  # a cheap look before the reading: a program that can reach another machine. `tests/test_live_change.py` compares it with the tables in hooks/lib
    r"\b(?:ssh|sshpass|plink|scp|kubectl|oc|helm|docker|psql|mysql\w*|mariadb|mongo\w*|pgcli|mycli|sqlcmd|cqlsh|clickhouse-client|redis-cli|pg_restore|(?:create|drop|reindex|vacuum)db|(?:create|drop)user|curl|wget|https?|xh|irm|iwr|Invoke-(?:RestMethod|WebRequest)|rsync"
    r"|aws|gcloud|gsutil|bq|az|azcopy|doctl|hcloud|cntb|oci|linode-cli|vultr-cli|scw|ibmcloud|aliyun|civo|upctl|openstack|rclone|mc|s3cmd|s5cmd|b2|terraform|tofu|pulumi|ansible\S*|fly|flyctl|vercel|netlify|wrangler|railway"
    r"|heroku|firebase|supabase|eas|convex|render|koyeb|surge|dokku|caprover|kamal|okteto|serverless|sls|cdk|amplify|sst|pscale|neonctl|turso|atlas|argocd|eksctl|flux|nomad|vault|consul|shopify|fastlane|doppler|infisical|ngrok|cloudflared|localtunnel|lt|tailscale|gh|glab|git\s+push|(?:npm|pnpm|yarn|cargo|bun)\s+(?:[^\n;|&]{0,80}?\s)?(?:un)?(?:publish|deploy|release)|(?:poetry|uv|flit|hatch|vsce|ovsx|gradlew?)\s+publish|gem\s+push|nuget|mvn|twine|stripe|razorpay|nodemailer|smtplib|twilio|sendgrid|resend|pymongo|motor|psycopg\w*|asyncpg|pg|ioredis"
    r"|sqlalchemy|prisma|sequelize\S*|typeorm\S*|knex|drizzle\S*|alembic|artisan|manage\.py|(?:rails|rake)\s+db)\b|coolify|/api/v1/|\b(?:npm|pnpm|yarn|bun)\s+(?:[^\n;|&]{0,80}?\s)?\S*(?:db|data|seed|migrat|sql|backfill)"
    r"|(?:send|notif|remind|broadcast|newsletter|mailing|campaign|whatsapp|sms|invite|refund|payout|charge|payroll|settle|backfill|migrat|seed|import|restor|repair|dedup|purge|prune|clean|reset|delet|remov|drop|updat|merg)[\w-]*\.(?:[cm]?[jt]s|py|rb|php)\b[^\n]*\s--|\s--(?:send|notify)\b", re.I)

OWN = re.compile(r"docker|ssh|localhost|127\.0\.0\.1|\[::1\]|\s-(?:-port|p|P)\b")  # may meet a container or a tunnel of this session


def tool_kind(name: str, args: dict) -> tuple[str, bool]:
    """(kind of change, on a live service) for an MCP tool; ("", ...) for a read."""
    server, _, tool = name[len("mcp__"):].partition("__")
    live = bool(LIVE_SERVER.search(server))
    words = [w.lower() for w in re.split(r"[_\-]+|(?<=[a-z])(?=[A-Z])", tool) if w] or [""]
    action = str(args.get("action") or args.get("operation") or args.get("method") or "").lower()
    sql = SQL_NOISE.sub(lambda m: "''" if m[0][0] == "'" else " ", next((args[k] for k in ("query", "sql", "statement") if isinstance(args.get(k), str)), ""))
    if sql.strip():
        if SQL_DELETES.search(sql):
            return "delete", live
        if SQL_READS.match(sql) and not SQL_WRITES.search(sql):
            return "", live
        if SQL_WRITES.search(sql):
            return "rows", live
    told = re.split(r"[_\-]+", action) if action else words
    if SHOWS_SECRETS.search(tool.lower()) and told[0] in READS:
        return "secret", live
    if ADS.search(tool.lower()):
        return "money", live
    kind = next((kind for kind, names in KINDS.items() if any(w in names for w in told)), "")
    if kind == "send" and {"draft", "drafts"}.intersection(words) and "send" not in words:
        return "", live
    if told[0] in READS or told[-1] in ("status", "preview", "cost") or not action and not kind and READS.intersection(words) and not WRITES.intersection(words):
        return "", live
    if kind in ("", "release") and GIT_HOST.search(server) and GIT_WORK.intersection(words):
        return "push", live
    if kind:
        return kind, live
    return "change", live or bool({"mutation", "bulk"}.intersection(words))  # a shop's `graphql_mutation`, a mailing tool's `bulk_*`


def _danger():
    """dangerous-bash-gate.py, for its reading of what a line runs on another machine."""
    module = sys.modules.get("link_dangerous_bash_gate")
    if module is None:
        spec = importlib.util.spec_from_file_location("link_dangerous_bash_gate", HOOKS / "dangerous-bash-gate.py")
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
    return module


def shell_finding(command: str, own: dict | None = None, cwd: str = "", opened: bool = False) -> tuple[str, str]:
    """(kind, the fact) for a shell command that needs his word, else ("", ""). ``own``: what this session has made elsewhere (`live_change.note`). ``opened``: a further reading
    of a command, with what `npx -c '…'` runs in place of the call (`dispatch._views`)."""
    from lib import run_files
    blocks = run_files.blocks(command, cwd, _danger()._literal_vars(command) if "$" in command else {})
    files, secret = "".join(blocks), secret_prints.finding(command, _danger)
    if secret[0] == "secret":  # never opened by a click, so it goes first
        return secret
    if FAR.search(command) or files and FAR.search(files):
        from lib import live_change
        kind, what = live_change.finding(command, files, _danger(), own, cwd, opened)
        if kind:
            alone = not blocks or live_change.finding(command, "", _danger(), own, cwd, opened)[0] == kind
            script = ("", "") if alone else next(((name, block) for block, name in blocks.items() if live_change.finding(command, block, _danger(), own, cwd, opened)[0] == kind), ("", ""))
            return kind, gate_words.fact(what, command, script)
    return secret


def reason(tool: str, args: dict, own: dict | None = None, cwd: str = "", opened: bool = False) -> tuple[str, str]:
    """(kind, fact for the model) or ("", "")."""
    if is_shell_tool(tool):
        kind, what = shell_finding(str(args.get("command") or ""), own, cwd, opened)
        if kind in ("secret", "upload"):
            return kind, (f"This command would send {what} to the conversation or another host, where it is stored. "
                          "Loading the file (`. file`) and listing its variable names pass.")
        return kind, what
    if not tool.startswith("mcp__") or tool.startswith(HARMLESS_TOOLS):
        return "", ""
    line = args.get("command") or args.get("cmd")
    if isinstance(line, str) and line.strip():  # a server that runs commands, some of them on another machine
        away = re.search(r"ssh|remote|vps|server", tool.split("__")[1], re.I)
        kind, what = shell_finding(f"ssh there <<'LINE'\n{line}\nLINE" if away else line, own, cwd)
        if kind:
            return kind, what
    kind, live = tool_kind(tool, args)
    if not kind or not (live or kind in OUTSIDE or MAKES_PUBLIC.intersection(re.split(r"[_\-]+", tool.lower()))):
        return "", ""
    if kind == "secret":
        return kind, f"`{tool.rpartition('__')[2]}` would put the values of secrets into the conversation, where they are stored."
    return kind, gate_words.of_a_tool(tool, args, live)


def main() -> int:
    payload = json.load(sys.stdin)
    args = payload.get("tool_input") if isinstance(payload.get("tool_input"), dict) else {}
    command, session = str(args.get("command") or ""), str(payload.get("session_id") or "")
    from lib import gate_state
    own = gate_state.load(session, "made") if OWN.search(command) else {}
    if own:
        from lib import live_change, turns
        own = live_change.really_made(own, command, lambda *call: turns.went_well(payload, *call))
    kind, fact = reason(str(payload.get("tool_name") or ""), args, own, str(payload.get("cwd") or ""), "as_written" in payload)
    if kind:
        from lib import dev_target, owner_word
        free = kind == "release" and is_shell_tool(str(payload.get("tool_name") or "")) and dev_target.only_dev(command) and not owner_word.refused(payload, kind, or_ask=True)
        free = free or kind == "upload" and owner_word.asked(payload, "release")  # the `.env` of an app goes along when he asks for its deploy
        unsure = gate_words.UNKNOWN in fact
        gone = gate_words.takes_away(fact) and not unsure
        answer = "yes" if free else owner_word.answer(payload, "secret" if kind == "upload" else kind, click=not gone)
        if answer == "no" and unsure and not owner_word.refused(payload, kind):
            answer = "yes"  # it may well be a test database, and nobody is there who could say it
        if answer != "yes":
            print(json.dumps({"hookSpecificOutput": {
                "hookEventName": "PreToolUse", "permissionDecision": "ask" if answer == "ask" else "deny",
                "permissionDecisionReason": gate_words.question(fact, kind) if answer == "ask" else gate_words.refusal(fact, kind, bool(payload.get("agent_id")), gone)}}))
            return 0
    if ("docker" in command or "ssh" in command) and "as_written" not in payload:
        from lib import live_change
        now = live_change.note(own, command, str(payload.get("cwd") or ""), (str(payload.get("tool_use_id") or ""), str(payload.get("agent_id") or "")))
        if now != live_change.note(own, ""):
            gate_state.save(session, "made", now)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
