"""db_address.py: whose database does a command work in? For databases.py.

`psql "$DATABASE_URL"`, `prisma migrate reset` and a script that connects with `process.env` do not say where they go; the `.env` of the project does. Only the name of a
variable, the kind of database and the host leave the part that reads it, never a user or a password. What no file explains is judged by its name: `$PROD_MONGO_URI` leads away.

    elsewhere(folders, files)                {variable: (kind, host)} for every address that is not this machine's
    leads_away(text, gate, cwd, tunnels)     the database this line works in is another machine's
    without_ours(command, gate)              the line without the steps that name a database of this machine: `mongodump .. | mongorestore --uri mongodb://localhost`
    by_tunnel(text, tunnels)                 it uses a port of this machine that leads to another one
"""
from __future__ import annotations

import os
import re
from pathlib import Path

from lib import run_files
from lib.gate_words import UNKNOWN
from lib.shell_steps import pieces, segments

ENV_FILES = (".env", ".env.local", ".env.test", ".env.test.local", ".env.development")  # what a test setup or a development tool loads
_PLACES = ("", "server", "backend", "api", "apps/server", "apps/api", "packages/db")
_ADDRESS = re.compile(r"^[ \t]*(?:export[ \t]+)?(\w+)[ \t]*=[ \t]*[\"']?(mongodb|postgres(?:ql)?|mysql|mariadb|rediss?|amqps?|mssql|sqlserver)(?:\+\w+)?://(?:[^@/\s\"']*@)?([^\s/:\"'?,]+)", re.I | re.M)
_HOST_NAME = re.compile(r"^[ \t]*(?:export[ \t]+)?((?:DB|DATABASE|PG|POSTGRES|MYSQL|MONGO|REDIS)_?HOST(?:NAME)?)[ \t]*=[ \t]*[\"']?([\w.-]+)", re.M)
_ENV_NAMED = re.compile(r"(?<![\w-])((?:[\w.~$/-]{0,200}/)?\.env(?!\.(?:example|sample|template))(?:\.[\w-]+){0,4})(?![\w/-])")
PROGRAM = re.compile(r"(?<![\w./-])(?:psql|pgcli|mysql\w*|mycli|mariadb|sqlcmd|cqlsh|clickhouse-client|mongo(?:sh|restore|import|dump|export)?|redis-cli|pg_restore|(?:create|drop|reindex|vacuum)db|(?:create|drop)user)(?![\w./-])", re.I)
DRIVER = re.compile(r"\bmongoose\b|\bMongoClient\b|\bpymongo\b|\bpsycopg|\brequire\(\\?['\"]pg\\?['\"]\)|\bfrom\s+['\"]pg['\"]|\bprisma\b|\bcreateConnection\(|\bartisan\s+tinker\b|\bredis-cli\b")
_HOST_OPTION = re.compile(r"\s(?:-h\s*|--host[= ]\s*|-S\s+(?=\S*\.))['\"]?([^\s'\"]+)|\bhost=([\w.-]+)|(?<=cqlsh)\s+([\w-]+(?:\.[\w-]+)+)|(?<=mongosh)\s+[\"']?([\w-]+(?:\.[\w-]+)+(?=[:/]))")
_VARIABLE = re.compile(r"(?:\$\{?|\benv(?:iron)?(?:\.get|\.|\[|\(|\s)[\s(\[\"'\\]*|\bgetenv\([\s\"'\\]*)([A-Za-z_]\w*)")
_AN_ADDRESS = re.compile(r"(?=\w*(?:DB|DATA|PG|POSTGRES|SQL|MONGO|REDIS))\w*(?:UR[LI]|DSN|HOST|CONN\w*)$")
_SAYS_AWAY = re.compile(r"(?:^|[_.-])(?:prod|prd|production|live|staging|stg|remote|supabase|neon|atlas|rds)(?=[_.-]|$)", re.I)  # the last ones: databases of a hosting service
_SAYS_OURS = re.compile(r"(?:^|_)(?:TEST(?!IMON|AMENT)\w*|LOCAL\w*|DEV|DEVELOPMENT|CI|SHADOW|MEMORY)(?=_|$)", re.I)
_OF_THE_TEST = re.compile(r"MongoMemoryServer|MongoMemoryReplSet|mongodb-memory-server|testcontainers|pg-mem|ioredis-mock")  # brings its own database
_SQL = ("postgres", "postgresql", "mysql", "mariadb", "mssql", "sqlserver", "host")
_KINDS = (("mongo", ("mongodb",)), ("redis", ("redis", "rediss")), ("prisma|sequelize|typeorm|knex|drizzle|alembic|sql|psycopg|asyncpg|\\bpg\\b|artisan|manage\\.py|(?:rails|rake) db", _SQL))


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


def _of_command(text: str, cwd: str) -> tuple[dict[str, tuple[str, str]], bool]:
    """(the addresses in the `.env` files this line names, else in the usual ones where it runs; does it name one by a name like `.env.production` that cannot be read here)"""
    files = [(m[1], run_files.path(m[1], text[:m.start()], cwd)) for m in list(_ENV_NAMED.finditer(text))[:8]]
    named = [Path(path) for _, path in files if path and os.path.isfile(path)]
    if named:
        return _addresses([p.parent for p in named], {p.name for p in named}, False), False
    here = run_files.path(".", text, cwd) or cwd or "."
    return _addresses([Path(here) / place for place in _PLACES], (".env", ".env.local", ".env.development"), True), any(_SAYS_AWAY.search(name) for name, _ in files)


def by_tunnel(text: str, tunnels) -> bool:
    """It uses a port of this machine that leads to another one (`ssh -L`)."""
    return any(re.search(rf"(?:localhost|127\.0\.0\.1|\[::1\]):{port}\b|\s(?:--port|-p|-P)[= ]?{port}\b", text) for port in tunnels)


def _hosts(text: str, gate) -> list[str]:
    return gate._DB_URL_HOST.findall(text) + [next(filter(None, m.groups())) for s in segments(text) if (p := PROGRAM.search(s)) for m in _HOST_OPTION.finditer(s, p.end())]


def without_ours(command: str, gate, tunnels=()) -> str:
    def ours(step: str) -> bool:
        if not PROGRAM.search(gate._strip_quoted(step)) or by_tunnel(step, tunnels):
            return False
        hosts, names = _hosts(step, gate), [name for name in _VARIABLE.findall(step) if _AN_ADDRESS.match(name)]
        return bool(hosts or names) and all("$" not in h and is_here(h) for h in hosts) and all(map(_SAYS_OURS.search, names))
    parts = pieces(command) if "<<" not in command else []
    return "\n".join(step for step in parts if not ours(step)) if any(map(ours, parts)) else command


def leads_away(text: str, gate, cwd: str, tunnels=()) -> bool | str:
    """By the address on the line, by a tunnel, by what the `.env` says about the variable, or by the name of the variable or the file. `UNKNOWN` when nobody here can tell."""
    hosts = _hosts(text, gate)
    if by_tunnel(text, tunnels) or any("." in h and "$" not in h and not is_here(h) for h in hosts):
        return True
    if _OF_THE_TEST.search(text):
        return False
    known, by_file = _of_command(text, cwd)
    away = {name: at for name, at in known.items() if not is_here(at[1]) and not re.search(rf"\b{name}=", text)}
    named = set(_VARIABLE.findall(text)) | {name for name in known if _ENV_NAMED.search(text) and re.search(rf"\b{name}\b", text)}  # `$(grep ^MONGO_URI .env.production | cut -d= -f2-)`
    if named.intersection(away) or any(_AN_ADDRESS.match(name) and _SAYS_AWAY.search(name) for name in named.difference(known)):
        return True
    if named.intersection(known) or hosts and all("$" not in h for h in hosts):
        return False
    if any(map(_AN_ADDRESS.match, named)):  # a variable that nothing explains: he is asked while he is there, and what loses everything counts as live
        return True if re.search(r"\s--(?:drop|clean)\b", text) else "" if any(re.search(rf"\b{name}=", text) or _SAYS_OURS.search(name) for name in named if _AN_ADDRESS.match(name)) else UNKNOWN
    if by_file:
        return True
    if PROGRAM.search(text) and not DRIVER.search(text):
        return False  # `psql app`: a client without an address works here
    wanted = next((kinds for word, kinds in _KINDS if re.search(word, text, re.I)), ())
    return any(not wanted or kind in wanted for kind, _ in away.values())


__all__ = ["DRIVER", "ENV_FILES", "PROGRAM", "UNKNOWN", "by_tunnel", "elsewhere", "is_here", "leads_away", "without_ours"]
