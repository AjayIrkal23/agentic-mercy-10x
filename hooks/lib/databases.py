"""databases.py: does a command change data in a database of another machine?

`psql "$DATABASE_URL"`, `prisma migrate reset` and a script that connects with `process.env` do not say where they go; the `.env` of the project does. Only the
name of a variable, the kind of database and the host leave the part that reads it, never a user or a password.

    elsewhere(folders, files)                      {variable: (kind, host)} for every address that is not this machine's
    statement(text)                                (kind, what) of the first statement in ``text`` that changes rows, keys or tables
    loads(text, known)                             the same for a dump or a file with statements that goes into a database
    findings(command, files, gate, cwd, tunnels)   [(kind, what)] for a command, and for the script files it runs (`run_files.py`)

A data script that wants `--apply` is a dry run without it. Databases of this machine, a compose service and an address nobody can explain are no finding; the total
losses there are the part of dangerous-bash-gate.py.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

from lib import run_files
from lib.shell_steps import PATH, segments, steps

ENV_FILES = (".env", ".env.local", ".env.test", ".env.test.local", ".env.development")  # what a test setup or a development tool loads
_PLACES = ("", "server", "backend", "api", "apps/server", "apps/api", "packages/db")
_ADDRESS = re.compile(r"^[ \t]*(?:export[ \t]+)?(\w+)[ \t]*=[ \t]*[\"']?(mongodb|postgres(?:ql)?|mysql|mariadb|rediss?|amqps?|mssql|sqlserver)(?:\+\w+)?://(?:[^@/\s\"']*@)?([^\s/:\"'?,]+)", re.I | re.M)
_HOST_NAME = re.compile(r"^[ \t]*(?:export[ \t]+)?((?:DB|DATABASE|PG|POSTGRES|MYSQL|MONGO|REDIS)_?HOST(?:NAME)?)[ \t]*=[ \t]*[\"']?([\w.-]+)", re.M)
_ENV_NAMED = re.compile(r"(?<![\w-])((?:[\w.~$/-]{0,200}/)?\.env(?!\.(?:example|sample|template))(?:\.[\w-]+){0,4})(?![\w/-])")

# The verbs of SQL and the write methods of the mongo shell are closed lists in their manuals, so these want to be complete.
_THING = (r"(?:table|database|schema|index|view|role|user|group|trigger|function|procedure|routine|aggregate|column|constraint|type|domain|policy|materialized|extension|sequence|system|rule|event|default|owned|publication|subscription"
          r"|statistics|tablespace|server|foreign|language|operator|collation|unique|unlogged|temporary|temp|global|if|or)")
_DELETE = re.compile(
    rf"\bdelete\s+(?:(?:low_priority|quick|ignore)\s+)*(?:[\w.`*]+(?:\s*,\s*[\w.`*]+)*\s+)?from\s|\bdrop\s+{_THING}\b|\btruncate\s+(?!-)|\bdiscard\s+all\b"
    r"|\.(?:delete_?(?:One|Many)|find_?One_?And_?Delete|drop_?(?:Database|Index|Indexes|Collection|User|Role|AllUsers|AllRoles|SearchIndex)?|remove(?=\s*\(\s*\\?\{))\s*\(\s*(?=[\w{)\"'\\\[])|->(?:forceD|d)elete\s*\("
    r"|\b(?:run|admin)Command\s*\(\s*\\?\{\s*[\"'\\]*(?:drop|delete)", re.I)
_WRITE = re.compile(
    rf"\b(?:insert|replace|merge)\s+(?:(?:ignore|low_priority|high_priority|delayed|overwrite)\s+)*into\s|\brename\s+(?:table|user)\s|\bupdate\s+(?:only\s+)?[\w.\"`\[\]\\]+(?:\s+(?:as\s+)?\w+)?\s+set\s|\b(?:alter|create)\s+{_THING}\b|\b(?:grant|revoke)\s+[\w ,]{{1,80}}\s(?:on|to|from)\b"
    r"|\b(?:reindex|cluster|vacuum|analyze|optimize|repair)\s+(?:\(|full\b|table\b|database\b|system\b|verbose\b)|\bcomment\s+on\s|\bcopy\s+[\w.\"]+\s*(?:\([^)]{0,500}\)\s*)?from\b|\bload\s+data\b|\brefresh\s+materialized\b|\breassign\s+owned\b"
    r"|\bset\s+(?:global|persist)\b|\bdo\s+\$\w*\$|\bcall\s+[\w.]+\s*\(|\b(?:pg_(?:terminate_backend|cancel_backend|reload_conf|rotate_logfile|switch_wal|promote|drop_\w+|create_\w+)|setval|lo_unlink|dblink_exec)\s*\("
    r"|\.(?:insert_?(?:One|Many)?|update_?(?:One|Many|User|Role|SearchIndex)|replace_?One|bulk_?Write|find_?One_?And_?(?:Update|Replace)|find_?And_?Modify|create_?(?:Index(?:es)?|SearchIndex(?:es)?|User|Role|Collection|View)"
    r"|renameCollection|reIndex|(?:un)?hideIndex|convertToCapped|(?:grant|revoke)\w+|changeUserPassword|shutdownServer|fsyncLock|killOp|setProfilingLevel)\s*\(|\b(?:sh|rs)\.(?!status|conf|printS\w+|help|hello|isMaster)\w+\s*\("
    r"|[\"'{,\s]\$(?:out|merge)\b[\"'\\]*\s*:|\b(?:run|admin)Command\s*\(\s*\\?\{\s*[\"'\\]*(?!drop|delete|ping|serverStatus|buildInfo|list\w+|\w+Stats|currentOp|hello|is[Mm]aster|replSetGet\w+|get\w+|explain|count|find|aggregate|distinct"
    r"|connectionStatus|\w+Info|getLog|top|getCmdLineOpts|features|profile|validate)\w+|->(?:save|update|insert|forceFill|sync|attach|detach)\s*\(|::(?:create|updateOrCreate|insert)\s*\(", re.I)
_MODEL = re.compile(r"\.(?:save\s*\(\s*(?:\{|\))|(?:create|upsert|createMany|syncIndexes)\s*\(\s*[\[{)])")  # in code with a driver: `doc.save()`, `User.create({`
_REDIS = re.compile(PATH + r"redis-cli((?:\s+(?:-[hpansiurdDtX]\s+(?!-)\S+|--(?:user|pass|cacert|cert|key|sni|pattern|count|rdb)\s+\S+|-(?![hpansiurdDtX]\s|-(?:user|pass|cacert|cert|key|sni|pattern|count|rdb)\s)\S+))*)\s+([A-Za-z]\w*)(?:\s+(\w+))?")
_REDIS_READS = frozenset("get mget keys scan ttl pttl info dbsize type exists hget hmget hgetall hkeys hvals hlen hscan hexists hstrlen lrange llen lindex smembers scard sismember sscan srandmember zrange zrangebyscore zrevrange zcard zscore zcount"
                         " zscan zrank xinfo xrange xrevrange xlen xpending xread strlen getrange bitcount object monitor ping echo time role lastsave command pubsub dump hello select auth randomkey touch geopos geodist".split())
_REDIS_ASKS = frozenset("get list info len whoami cat getuser nodes slots stats doctor usage latest history masters master slaves replicas help id getname encoding freq idletime no".split())  # `config get`, `client list`
_REDIS_LOSES = frozenset("del unlink flushall flushdb shutdown eval evalsha fcall getdel hdel srem zrem ltrim xtrim xdel lpop rpop spop".split())
_CLIENT = r"(?:psql|pgcli|mysql|mycli|mariadb|mongosh?|sqlcmd|cqlsh|clickhouse-client)"
# statements that stand in a file or come out of a pipe
_FROM_A_FILE = re.compile(rf"\b{_CLIENT}\b[^\n;|&]{{0,300}}?\s(?:-f\s*|--file[= ]\s*|<(?!<)\s*)[\"']?([^\s\"'<>;|&]+)|\bmongosh?\b[^\n;|&]{{0,300}}?\s[\"']?([\w./~-]+\.js)\b")
_FROM_A_PIPE = re.compile(rf"\b(?:cat\s+(?!<<|-\s)([^\s\"'<>;|&]+)|pg_dump|mysqldump|zcat|gunzip|gzip\s+-\w*d|xzcat|curl|wget)[^\n;&|]{{0,300}}(?:\|[^\n;&|]{{0,200}}?)?\|\s*[^\n;|&]{{0,200}}?\b{_CLIENT}\b")
_LOADS = re.compile(PATH + r"(?:mongorestore|mongoimport|pg_restore|createdb|createuser|dropuser|dropdb|mysqladmin|mysqlimport|reindexdb|vacuumdb)\b(?![^\n]*(?:--dryRun|--version|--help|--list\b|--file\b|\s(?:status|ping|processlist|variables)\b|\s-(?:l|f|V)(?:\s|$)))", re.I)
_READ_ONLY = re.compile(r"\bdefault_transaction_read_only\s*=\s*[\"'\\]*(?:on|true|1)\b|\bclickhouse-client\b[^\n;|]*--readonly[= ]\s*1\b", re.I)
_WRITES_AGAIN = re.compile(r"read_only\s*(?:=|to)\s*[\"'\\]*(?:off|false|0)\b|\bread\s+write\b", re.I)
_SENT_IN = re.compile(r"(?<![<\w&])<(?![<(&])\s*[\"']?([^\s\"'<>;|&()]+)|\bcat\s+([^\s\"'<>;|&()-][^\s\"'<>;|&()]*)\s*\|")
_A_SETTING = re.compile(r"\bset(?:Parameter|DefaultRWConcern|ProfilingLevel|FeatureCompatibilityVersion)\b|\bset\s+(?:global|persist)\b|coolify", re.I)
_ROLLED_BACK, _COMMITS = (re.compile(rf"(?:^|[;\"'])[ \t]*{word}[ \t]*(?:;|[\"']|$)", re.I | re.M) for word in ("rollback", "commit"))  # as a statement, not in a comment

DRIVER = re.compile(r"\bmongoose\b|\bMongoClient\b|\bpymongo\b|\bpsycopg|\brequire\(\\?['\"]pg\\?['\"]\)|\bfrom\s+['\"]pg['\"]|\bprisma\b|\bcreateConnection\(|\bartisan\s+tinker\b|\bredis-cli\b")
_CONNECTS = re.compile(
    r"\b(?:psql|pgcli|mysql\w*|mycli|mariadb|sqlcmd|cqlsh|clickhouse-client|mongo\w*|redis-cli|MongoClient|pymongo|motor|psycopg\w*|asyncpg|prisma|sequelize\S*|typeorm\S*|knex|drizzle\S*|alembic|artisan|manage\.py|sqlalchemy|pg|ioredis"
    r"|pg_restore|(?:create|drop|reindex|vacuum)db|(?:create|drop)user)\b|(?:rails|rake)\s+db:|(?:npm|pnpm|yarn|bun)\s+(?:run\s+)?\S*(?:db|data|seed|migrat|sql|backfill)", re.I)
_PROGRAM = re.compile(r"(?<![\w./-])(?:psql|pgcli|mysql\w*|mycli|mariadb|sqlcmd|cqlsh|clickhouse-client|mongo(?:sh|restore|import|dump|export)?|redis-cli|pg_restore|(?:create|drop|reindex|vacuum)db|(?:create|drop)user)(?![\w./-])", re.I)
_HOST_OPTION = re.compile(r"\s(?:-h\s*|--host[= ]\s*|-S\s+(?=\S*\.))['\"]?([^\s'\"]+)|\bhost=([\w.-]+)|(?<=cqlsh)\s+([\w-]+(?:\.[\w-]+)+)|(?<=mongosh)\s+[\"']?([\w-]+(?:\.[\w-]+)+(?=[:/]))")
_VARIABLE = re.compile(r"(?:\$\{?|\benv(?:iron)?(?:\.get|\.|\[|\(|\s)[\s(\[\"'\\]*|\bgetenv\([\s\"'\\]*)([A-Za-z_]\w*)")
_AN_ADDRESS = re.compile(r"(?=\w*(?:DB|DATA|PG|POSTGRES|SQL|MONGO|REDIS))\w*(?:UR[LI]|DSN|HOST|CONN\w*)$")
_OF_THE_TEST = re.compile(r"MongoMemoryServer|MongoMemoryReplSet|mongodb-memory-server|testcontainers|pg-mem|ioredis-mock")  # brings its own database
_INTERPRETER = re.compile(r"(?<![\w./-])(?:python[\d.]*|node|bun|deno|ruby|php|tsx)(?:\s|$)")

_TOOLS = [(kind, re.compile(PATH + r"(?:" + rx + ")", re.I)) for kind, rx in (  # programs that take the address from the `.env`
    ("delete", r"prisma\s+(?:migrate\s+reset|db\s+push\b[^\n]*--(?:force-reset|accept-data-loss))\b|sequelize(?:-cli)?\s+db:(?:drop|\S*undo\S*)|typeorm\S*\s[^\n]*(?:schema:drop|migration:revert)\b"
               r"|knex\s+migrate:(?:rollback|down)\b|drizzle-kit\s+(?:push\b[^\n]*--force|drop)\b|(?:rails|rake)\s+db:(?:drop|reset|rollback|truncate_all|schema:load|migrate:reset)\b"
               r"|python[\d.]*\s+\S*manage\.py\s+(?:flush|reset_db)\b|alembic\s+downgrade\b|php\s+artisan\s+(?:migrate:(?:fresh|reset|refresh|rollback)|db:wipe)\b"
               r"|(?:npm|pnpm|yarn|bun)\s+(?:run\s+)?(?=\S*(?:db|data|seed|migrat|mongo|sql))\S*(?:reset|fresh|drop|wipe|truncate|rollback|undo|clear)"),
    ("change", r"prisma\s+migrate\s+deploy\b|sequelize(?:-cli)?\s+db:migrate\b|typeorm\S*\s[^\n]*(?:migration:run|schema:sync)\b|knex\s+migrate:(?:latest|up)\b|drizzle-kit\s+(?:push|migrate)\b"
               r"|(?:rails|rake)\s+db:migrate\b|python[\d.]*\s+\S*manage\.py\s+migrate\b|alembic\s+upgrade\b|php\s+artisan\s+migrate\b|(?:npm|pnpm|yarn|bun)\s+(?:run\s+)?\S*migrat"),
    ("rows", r"prisma\s+(?:migrate\s+dev|db\s+(?:push|seed|execute))\b|sequelize(?:-cli)?\s+db:seed|knex\s+seed:run\b|(?:rails|rake)\s+db:seed\b|python[\d.]*\s+\S*manage\.py\s+loaddata\b"
             r"|php\s+artisan\s+db:seed\b|(?:npm|pnpm|yarn|bun)\s+(?:run\s+)?\S*(?:seed|backfill)"))]
_CODE_FILE = re.compile(r"[\w.$~/-]{1,200}\.(?:[cm]?[jt]s|py|rb)(?![\w.])")
# `backfill-x.ts --apply`: often the statements stand in a module that it imports, so its name has to say what it does
_TAKES_AWAY, _CHANGES = (re.compile(rf"(?:^|[-_./])(?:{names})(?:[-_.]|$)", re.I) for names in (
    r"dedup\w*|prune|purge|clean\w*|reset|delete\w*|remove\w*|drop\w*|wipe|truncate", r"backfill\w*|migrat\w*|seed\w*|import\w*|restore|repair|convert|apply|renam\w*|merge|update\w*"))
_APPLY = re.compile(r"--(?:apply|execute|commit|write|confirm|yes|force|live|no-dry-?run)\b|\b(?:APPLY|EXECUTE|CONFIRM|COMMIT|WRITE)=(?:1|true|yes)\b|\bDRY_?RUN=(?:0|false|no)\b")
_DRY = re.compile(r"--dry-?run\b|\bDRY_?RUN=(?:1|true|yes)\b|\b(?:APPLY|EXECUTE|CONFIRM|COMMIT|WRITE)=(?:0|false|no)\b", re.I)
_KNOWS_APPLY = re.compile(r"[\"'`]--(?:apply|execute|commit|write|confirm|yes)\b|\b(?:env|environ|getenv)\b[.\[(\"'get ]{0,8}(?:APPLY|EXECUTE|CONFIRM|COMMIT)\b")


def is_here(host: str) -> bool:
    """This machine, or a one-word name: a service of a local compose file. `/var/run/postgresql` is a socket."""
    return "." not in host or host.startswith(("127.", "0.0.0.0", "/", "host.docker.")) or host.endswith((".localhost", ".test"))


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")[:200_000] if path.is_file() else ""
    except OSError:
        return ""


def _addresses(folders, files, environment: bool) -> dict[str, tuple[str, str]]:
    texts = [f"{k}={v}" for k, v in os.environ.items() if "://" in v] if environment else []
    found = "\n".join(texts + [_read(Path(folder) / name) for folder in dict.fromkeys(folders) for name in files])
    pairs = [(name, ("host", host)) for name, host in _HOST_NAME.findall(found)] + [(name, (kind.lower(), host)) for name, kind, host in _ADDRESS.findall(found)]
    return dict(sorted(pairs, key=lambda pair: not is_here(pair[1][1])))  # the same name twice: the one that leads away counts


def elsewhere(folders, files=ENV_FILES, environment: bool = True) -> dict[str, tuple[str, str]]:
    return {name: at for name, at in _addresses(folders, files, environment).items() if not is_here(at[1])}


def _of_command(text: str, cwd: str) -> dict[str, tuple[str, str]]:
    """The addresses in the `.env` files this line names, else in the usual ones where it runs."""
    named = [Path(p) for m in list(_ENV_NAMED.finditer(text))[:8] if (p := run_files.path(m[1], text[:m.start()], cwd)) and os.path.isfile(p)]
    if named:
        return _addresses([p.parent for p in named], {p.name for p in named}, False)
    here = run_files.path(".", text, cwd) or cwd or "."
    return _addresses([Path(here) / place for place in _PLACES], (".env", ".env.local", ".env.development"), True)


def by_tunnel(text: str, tunnels) -> bool:
    """It uses a port of this machine that leads to another one (`ssh -L`)."""
    return any(re.search(rf"(?:localhost|127\.0\.0\.1|\[::1\]):{port}\b|\s(?:--port|-p|-P)[= ]?{port}\b", text) for port in tunnels)


def _leads_away(text: str, gate, cwd: str, tunnels) -> bool:
    """The database this line works in is another machine's: by the address on the line, by a tunnel, or by what the `.env` says about the variable."""
    if by_tunnel(text, tunnels):
        return True
    hosts = gate._DB_URL_HOST.findall(text) + [next(filter(None, m.groups())) for s in segments(text) if (p := _PROGRAM.search(s)) for m in _HOST_OPTION.finditer(s, p.end())]
    if any("." in h and "$" not in h and not is_here(h) for h in hosts):
        return True
    if _OF_THE_TEST.search(text):
        return False
    known = _of_command(text, cwd)
    away = {name: at for name, at in known.items() if not is_here(at[1]) and not re.search(rf"\b{name}=", text)}
    named = set(_VARIABLE.findall(text))
    if named.intersection(away):
        return True
    if named.intersection(known) or hosts and all("$" not in h for h in hosts):
        return False
    if any(map(_AN_ADDRESS.match, named)):  # a variable that no `.env` explains: only what loses everything counts, or a name that says where it leads
        return bool(re.search(r"\s--(?:drop|clean)\b", text) or gate._db_elsewhere(text) and re.search(r"prod|live|staging|remote", text, re.I))
    if _PROGRAM.search(text) and not DRIVER.search(text):
        return False  # `psql app`: a client without an address works here
    kinds = {"mongo": ("mongodb",), "redis": ("redis", "rediss")}
    wanted = next((kinds[word] for word in kinds if word in text.lower()), ("postgres", "postgresql", "mysql", "mariadb", "mssql", "sqlserver", "host"))
    return any(kind in wanted for kind, _ in away.values())


def only_reads(text: str) -> bool:
    """One client, and its session is set to read only."""
    return bool(_READ_ONLY.search(text)) and not _WRITES_AGAIN.search(text) and len(_PROGRAM.findall(text)) == 1


def statement(text: str) -> tuple[str, str]:
    """Nothing for a transaction that is rolled back, and where the server itself refuses to write. What Coolify keeps in its own database is a setting of it."""
    if _ROLLED_BACK.search(text) and not _COMMITS.search(text) or only_reads(text):
        return "", ""
    keys = [(m[0], m[2].lower()) for m in map(_REDIS.match, steps(text)) if m and m[2].lower() not in _REDIS_READS and (m[3] or "").lower() not in _REDIS_ASKS] if "redis-cli" in text else []
    lost = next((step for step, command in keys if command in _REDIS_LOSES), "")
    hit = _DELETE.search(text)
    kind = "delete" if hit or lost else "change" if _A_SETTING.search(text) else "rows"
    hit = hit or _WRITE.search(text)
    what = hit.group() if hit else lost or keys and keys[0][0]
    return (kind, f"`{what.strip(' .({')[:60]}` in a database on another machine") if what else ("", "")


def of_script(code: str) -> str:
    """The level of a script file that a later command may run, "" when it only reads."""
    return _in_code(code)[0]


def sent(command: str, cwd: str) -> dict[str, str]:
    """{name: level} of the files that a line sends into a program: `mongosh .. < x.js`, `cat x.sql | ssh h psql`."""
    found = {}
    for m in [*_SENT_IN.finditer(command)][:8]:
        path = run_files.path("".join(filter(None, m.groups())), command[:m.start()], cwd)
        if path and os.path.isfile(path):
            found[path.rsplit("/", 1)[-1]] = of_script(_read(Path(path)))
    return found


def _sent_in(command: str, known: dict) -> str:
    """The level of what the line feeds into `--file /dev/stdin`. The text of a heredoc is judged as text of the line."""
    names = ["".join(m).rsplit("/", 1)[-1] for m in _SENT_IN.findall(command)]
    return "" if "<<" in command else next(filter(None, (known.get(n, "" if n == "null" else "rows") for n in names)), "" if names else "rows")


def loads(text: str, known: dict, command: str = "") -> tuple[str, str]:
    """A dump or a file with statements goes into a database. ``known``: {name of a script file: its level}; what nobody here has seen counts as a change.
    ``command``: the whole line, for what it sends in."""
    if only_reads(command or text):
        return "", ""
    for step in steps(text):
        if _LOADS.match(step):
            return ("delete" if re.search(r"\s--(?:drop|clean)\b|\s-\w*c\b(?!\s*\w+\s+-)|dropdb|dropuser|\sdrop\b", step) and not step.startswith("mongoimport") else "rows"), f"`{step[:60]}` in a database on another machine"
    for m in [*_FROM_A_FILE.finditer(text), *_FROM_A_PIPE.finditer(text)]:
        name = next(filter(None, m.groups()), "").rsplit("/", 1)[-1]
        kind = "" if name == "null" else _sent_in(command or text, known) if name in ("stdin", "-", "0") else known.get(name, "rows")
        if kind:
            return kind, f"`{' '.join(m.group().split())[:80]}`, a file with statements for a database on another machine"
    return "", ""


def _in_code(code: str) -> tuple[str, str]:
    kind, what = statement(code)
    model = _MODEL.search(code) if not kind and DRIVER.search(code) else None
    return ("rows", f"`{model.group()[:40].strip(' .({')}` in a database on another machine") if model else (kind, what)


def _is_dry(run: str, code: str = "") -> bool:
    return not _APPLY.search(run) and bool(_DRY.search(run) or _KNOWS_APPLY.search(code))


def says_dry(run: str) -> bool:
    """A program of his own is told to change nothing: `APPLY=no node -`, `node x.js --dry-run`. A client of a database knows no such word."""
    return not _APPLY.search(run) and bool(_DRY.search(run) and _INTERPRETER.search(run)) and not _PROGRAM.search(run)


def findings(command: str, files: str, gate, cwd: str = "", tunnels=(), scripts: dict | None = None) -> list[tuple[str, str]]:
    if not _CONNECTS.search(command + files) and not gate._DB_URL_HOST.search(command + files):
        return []
    command = run_files.without_edits(command, gate)
    text = command + files
    if not _leads_away(text, gate, cwd, tunnels):
        return []
    bare = gate._strip_quoted(command)
    if says_dry(command) and len(segments(bare)) == 1:
        return []
    docs = [(gate._strip_quoted(head), head, body) for head, body in gate._heredoc_bodies(text)]
    from_files = "\n".join(body for head, raw, body in docs if run_files.END in raw and _INTERPRETER.search(head))
    lines = [body for head, _, body in docs if gate._HEREDOC_EXEC_RE.search(head)] + gate._quoted_bodies(gate._strip_heredocs(text)) + [gate._strip_quoted(text)]
    code = [body for head, raw, body in docs if run_files.END not in raw and _INTERPRETER.search(head)] + (gate._quoted_bodies(gate._strip_heredocs(command)) if _INTERPRETER.search(bare) else [])
    out = [statement("\n".join(lines)), _in_code("\n".join(code)), loads(bare, scripts or {}, command)]
    for run in (s for s in segments(bare) if from_files and _CODE_FILE.search(s) and not _is_dry(s, from_files)):
        name = _CODE_FILE.search(run)[0].rsplit("/", 1)[-1]
        by_name = "delete" if _TAKES_AWAY.search(name) else "rows" if _CHANGES.search(name) else ""
        out.append(_in_code(from_files))
        if by_name and DRIVER.search(from_files):
            out.append((by_name, f"`{name[:80]}` on a database of another machine"))
    out += [(kind, f"`{' '.join(run.split())[:80]}` in the database of another machine that the `.env` names")
            for run in segments(bare) if not _is_dry(run) for step in steps(run) for kind, rx in _TOOLS if rx.match(step)]
    return [found for found in out if found[0]]


__all__ = ["DRIVER", "ENV_FILES", "by_tunnel", "elsewhere", "findings", "is_here", "loads", "of_script", "says_dry", "sent", "statement"]
