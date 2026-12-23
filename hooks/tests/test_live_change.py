"""What a shell command changes on another machine: the kind of every form, and what is none. Nothing here is executed; the commands are read."""
import importlib.util
import sys
import time
from pathlib import Path

import pytest

HOOKS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HOOKS))
spec = importlib.util.spec_from_file_location("production_gate_under_test", HOOKS / "production-gate.py")
gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate)
from lib import gate_words  # noqa: E402

PG ="psql -h db.acme.example -U app -c "
API = "curl -s -H \"Authorization: Bearer $T\" https://cloud.acme.example/api/v1"


def kind(command, made=(), cwd="", tunnels=()):
    return gate.shell_finding(command, {"containers": made, "tunnels": tunnels}, str(cwd))[0]


@pytest.mark.parametrize("wanted, command", [(k, c) for k, commands in {
    "release": [
        "ssh h 'docker restart api'", "ssh h 'sudo systemctl restart nginx'", "ssh h 'pm2 reload api'", "ssh h 'cd /srv/app && git pull && docker compose up -d --build'", "ssh h sudo reboot",
        "rsync -az --delete dist/ h:/srv/www/", "kubectl apply -f k8s/", "helm upgrade app ./chart", "npx vercel --prod", "npm publish", "npm run deploy", "docker push reg/app:2",
        f"{API}/deploy?uuid=abc", f"{API}/applications/abc/restart", "ssh h 'docker compose down && docker compose up -d'", "ssh h 'pm2 stop api; npm ci; pm2 start api'",
        "ssh h 'docker stop -t 10 web; docker rm web; docker run -d --name web img:2'", "ssh h 'docker image prune -af'",
        # through variables, and by where a copy goes: the last word, below /tmp it is nobody's
        "A=$URL/api/v1; H='Authorization: x'; curl -s -X POST -H \"$H\" \"$A/applications/abc/restart\"", "D=/srv/www; rsync -a --delete dist/ \"h:$D/\"", "rsync -a --delete -e 'ssh -p 22' $(pwd)/ h:/srv/x/", "rsync -a --delete x/ h:/tmp/",
        "rsync -a --delete x/ h:/tmp/../srv/", "ssh h 'cd /srv/app && git remote set-url origin y'", "ssh h 'git clone x app; cd app; git checkout dev'", "ssh h 'git clone x ~/app && cd /srv/app && git checkout dev'",
        "ssh h 'git clone x ~/app && cd ~/app && git push origin main'", "ssh h 'git config --global user.name X'", "ssh h 'git config --unset user.name'",
        "python3 - <<'E'\nimport urllib.request\nbase = open('/x/coolify').read()\ndef call(method, path): ...\ncall('POST', '/services/abc/start')\nE"],
    "send": ["curl -s \"https://bot.acme.example/bot$T/sendMessage\" -d chat_id=1", "node scripts/send-reminders.js --all --live", "curl -X POST https://hooks.slack.com/services/a/b -d x"], "money": ["node scripts/refund-all.js --apply"],
    "change": [
        "ssh h 'sudo ufw allow 443'", "ssh h 'apt-get install -y nginx'", "ssh h \"sed -i 's/a/b/' /etc/nginx/nginx.conf\"", "ssh h 'echo A=1 >> /srv/app/.env'", "ssh h 'docker update --cpus 6 api'",
        "scp app.conf root@h:/etc/nginx/conf.d/", f"{API}/applications/abc -X PATCH -d '{{}}'", "terraform apply -auto-approve", "ssh h 'crontab /tmp/c'",
        "python3 - <<'E'\nimport requests\nrequests.patch(f'{COOLIFY}/api/v1/applications/abc', json={})\nE", "ssh h \"docker exec coolify-db psql -U coolify -c 'update server_settings set a=1'\""],
    "rows": [f"{PG}'update users set role=1 where id=2'", f"{PG}'insert into plans values (1)'", "ssh h \"docker exec db mongosh app --eval 'db.users.updateOne({a:1},{\\$set:{b:2}})'\"",
             "ssh h 'docker exec redis redis-cli set a 1'"],
    "push": ["gh pr merge 12 --squash", "gh release create v1.2 --notes x"],
    "stop": [
        "ssh h 'docker stop web'", "ssh h 'sudo -S -p \"\" systemctl stop app'", "ssh h 'timeout 20 docker compose down'", "printf '%s\\n' \"$P\" | ssh h 'sudo -S -p \"\" sh -c \"systemctl disable app\"'",
        "DOCKER_HOST=ssh://root@h docker stop web", "docker --context prod stop web", "ssh h 'for c in a b; do docker rm -f $c; done'", "kubectl scale deploy api --replicas=0", "ssh -p 22 -i k root@h docker stop web",
        f"{API}/applications/abc/stop", "ssh h 'pkill -f node'", "aws ec2 stop-instances --instance-ids i-1"],
    "delete": [
        f"{PG}'delete from users where id > 0'", f"{PG}'alter table users drop column email'", "ssh h \"docker exec db mongosh app --eval 'db.users.deleteOne({a:1})'\"", "ssh h 'mongorestore --drop /b'",
        "pg_restore -c -h db.acme.example -d app x.dump", "ssh h 'docker exec db dropdb -U a app'", f"{API}/applications/abc -X DELETE", "git push origin --delete dev", "git push origin :dev",
        "aws s3 rm s3://b/x --recursive", "ssh h 'rm /srv/app/data/app.sqlite'", "gh repo delete me/app --yes", "ssh h 'docker volume rm pg'", "git push --mirror backup",
        "kubectl delete deployment api -n prod", f"{PG}'delete from users where id=3' # no rollback possible", "ssh h 'docker exec api node dist/reindex.js --drop --all'"]}.items() for c in commands])
def test_every_form_has_its_kind(wanted, command):
    assert kind(command) == wanted


@pytest.mark.parametrize("command", [
    # reads, dry runs and what is rolled back
    "ssh h 'docker ps; docker logs --tail 50 web; systemctl status app; df -h; crontab -l; ufw status'", "ssh h 'apt-get -s upgrade; apt list --upgradable; apt-get upgrade --dry-run'", "ssh h 'grep -rn \"docker stop\\|docker rm\" /srv'", "ssh h 'sudo -S -p \"\" journalctl -u app -n 50'",
    f"{PG}'select * from users where deleted_at is null'", f"{PG}'begin; delete from users; rollback;'", "ssh h 'mongodump --archive | gzip' > b.gz", "ssh h 'mongorestore --dryRun /b'",
    "ssh h 'git config --global user.name'", "ssh h 'git config --global --get-all user.name 2>/dev/null'", "ssh h 'git clone -q -b main /tmp/a.bundle ~/app && cd ~/app && git remote set-url origin https://x.example/y && git log -1'",
    "rsync -a --delete bot/ h:/tmp/bot-next/", "T=/tmp/bot; rsync -a --delete bot/ \"h:$T/\"", "scp -q root@h:/etc/nginx/nginx.conf /tmp/x/", "rsync -a --delete h:/srv/www/ ./www/", "rsync -a --delete evals/ ${TO:-./out}/", "kubectl apply -f k8s/ --dry-run=client -o name",
    "kubectl --context kind-shop apply -f k8s/", "helm upgrade a ./c --kube-context kind-shop", "vercel ls shop --prod", "node scripts/send-reminders.js --all --dry-run", "ssh h 'docker exec api node dist/reindex.js --drop --dry-run'",
    f"{API}/applications", "kubectl get pods -A", "helm list", "rsync -azn --delete dist/ h:/srv/www/", "npm publish --dry-run", "gh pr view 12", "aws s3 ls s3://b", "terraform plan", "ansible-playbook site.yml --check",
    # this machine and its test databases
    "docker stop web", "docker compose down -v", "systemctl --user restart app", "curl -X DELETE http://localhost:3000/api/users/1", "psql \"$DATABASE_URL\" -c 'delete from users where id=1'",
    "mongorestore --drop /tmp/b", "redis-cli set a 1", "npx prisma migrate reset --force", "docker exec db psql -c 'update t set a=1'", "sudo apt install jq",
    # words in a text
    "git commit -m 'docker stop web on ssh h; systemctl restart'", "echo \"ssh h 'docker stop web'\" >> notes.md", "grep -rn 'kubectl delete' docs", "cat > d.md <<'E'\nssh h 'docker stop web'\nE",
    # `sys.path.insert(0, ..)` was read as an insert, six times in fifteen days; and a search for a statement is none
    "python3 - <<'E'\nimport sys\nsys.path.insert(0, '/x')\nimport pymongo\nprint(pymongo.MongoClient('mongodb+srv://u:p@c0.acme.example/app').app.users.count_documents({}))\nE",
    "grep -n \"psql -h db.acme.example -c 'delete from users where id=1'\" docs/x.md | cut -c1-60", "grep -rn 'psql \"$DATABASE_URL\" -c \"delete from users\"' docs", "rg -n \"mongosh.*deleteMany\" server | head",
    "git push origin feature", "git push -u origin dev", "curl -X POST https://api.acme.example/orders -d a=1"])
def test_reads_own_machines_and_texts_are_none(command):
    found, fact = gate.shell_finding(command, {}, "")
    assert found == "" or gate_words.UNKNOWN in fact  # `$DATABASE_URL`: he is asked while he is there, nobody else


@pytest.mark.parametrize("wanted, command", [
    ("release", "Invoke-RestMethod -Method Post -Uri https://cloud.acme.example/api/v1/deploy?uuid=1 -Headers $h"), ("delete", "irm https://api.acme.example/users/3 -Method Delete"),
    ("change", "Invoke-WebRequest -Uri https://cloud.acme.example/api/v1/applications/1 -Method PATCH -Body $b"), ("release", "& ssh h docker restart api"), ("secret", "Get-Content .env"),
    ("", "Invoke-RestMethod https://api.github.com/repos/x/y"), ("", "Invoke-RestMethod -Method Post -Uri http://localhost:3000/api/items -Body $b"), ("", "Get-Content src\\app.ts")])
def test_the_same_from_powershell(wanted, command):
    assert kind(command) == wanted


@pytest.mark.parametrize("sent, wanted", [("print(db.users.countDocuments({}))", ""), ("db.users.updateMany({a: 1}, {$set: {b: 2}})", "rows"), ("db.users.drop()", "delete")])
def test_a_script_that_is_sent_in_is_read(tmp_path, sent, wanted):
    """Ten of his reads in five days were stopped as "a file with statements"."""
    (tmp_path / "x.js").write_text(sent + "\n", encoding="utf-8")
    shell = "docker exec -i $M sh -c 'mongosh \\\"$URI\\\" --quiet --file /dev/stdin'"
    assert kind(f"ssh h \"{shell}\" < {tmp_path / 'x.js'}") == kind(f"cat {tmp_path / 'x.js'} | ssh h \"{shell}\"") == wanted
    assert kind(f"ssh h \"{shell}\" <<'E'\n{sent}\nE") == wanted
    assert kind(f"ssh h \"{shell}\" < /tmp/nobody-knows.js") == "rows" and kind("ssh h 'docker exec $M mongosh \"\" < /dev/null'") == ""


@pytest.mark.parametrize("wanted, command", [
    ("", "ssh h 'docker exec $P sh -c \"pg_dump --version; pg_restore --version; df -h /backups\"'"), ("", "ssh h 'pg_restore --list /backups/a.dump | head'"), ("rows", "ssh h 'pg_restore -d app /backups/a.dump'"),
    ("", "ssh h 'docker exec api node dist/scripts/backfill-photo.js'"), ("rows", "ssh h 'docker exec api node dist/scripts/backfill-photo.js --apply'"),
    ("rows", "ssh h 'chmod -R go-rwx /srv/a; docker exec api node dist/scripts/rename-migrate.js --apply'"),  # the reason names the worst of a line, for he says yes to that
    ("change", "ssh h 'docker exec m mongosh --eval \"db.adminCommand({setParameter: 1, x: 2})\"'")])
def test_what_only_reads_a_dry_run_and_a_data_script(wanted, command):
    assert kind(command) == wanted


def test_a_script_that_edits_a_source_file_is_no_call_of_a_database(tmp_path):
    """His sessions edit like that all day, and the project's `.env` names a database on another machine."""
    (tmp_path / ".env").write_text(FAR_ENV.format(pw="x"), encoding="utf-8")
    text = "import mongoose from 'mongoose'; await User.updateOne({a: 1}, {$set: {b: 2}}); db.dropDatabase()"
    edit = f"python3 - <<'E'\nimport re\nfrom pathlib import Path\np = Path('a.test.ts')\nbody = p.open(encoding='utf-8').read()\np.write_text(re.sub('x', \"\"\"{text}\n{text}\"\"\", body), encoding='utf-8')\nE"
    in_node = f"node - <<'E'\nconst fs = require('node:fs'); // don't touch the rest\nfs.writeFileSync('a.ts', `{text}\n{text}`);\nE"
    assert kind(edit, cwd=tmp_path) == kind(in_node, cwd=tmp_path) == kind(f"{edit}\nnpx vitest run a.test.ts", cwd=tmp_path) == ""
    assert kind(f"{edit}\nnpx prisma migrate reset", cwd=tmp_path) == "delete"
    assert kind(f"{edit.replace('a.test.ts', 'a.ts')}\nnpx tsx a.ts", cwd=tmp_path) == "delete"  # it runs what it has written


@pytest.mark.parametrize("script", [
    "python3 - <<'E'\nimport os\nfrom pymongo import MongoClient\nMongoClient(os.environ['MONGO_URI']).app.users.delete_many({})\nE",
    "python3 - <<'E'\nimport os\nfrom app.db import connect\nconnect(os.environ['MONGO_URI']).users.delete_many({})\nE",  # a module of his own
    "python3 - <<'E'\nimport os\nos.system('mongosh \"$MONGO_URI\" --eval \"db.users.deleteMany({})\"')\nE",
    "python3 - <<'E'\nthis is no python(\nmongosh \"$MONGO_URI\" --eval 'db.users.deleteMany({})'\nE",
    "node - <<'E'\nconst a = 1; const { users } = require('./db/mongo');\nusers.deleteMany({}).then(console.log);\nE",
    "node - <<'E'\nconst m = await import(process.env.DRIVER || 'mongodb');\nawait m.users.deleteMany({});\nE"])
def test_a_script_that_can_reach_a_database_is_judged(tmp_path, script):
    (tmp_path / ".env").write_text(FAR_ENV.format(pw="x"), encoding="utf-8")
    assert kind(script, cwd=tmp_path) == "delete"


@pytest.mark.parametrize("wanted, command", [
    ("", "ssh h 'docker exec -i db sh -c \"psql -U a -c \\\"SET default_transaction_read_only = on\\\" -f -\"'"), ("", "ssh h 'PGOPTIONS=\"-c default_transaction_read_only=on\" psql -U a -f -'"),
    ("rows", "ssh h 'docker exec -i db sh -c \"psql -U a -f -\"'"), ("delete", "ssh h 'psql -c \"SET default_transaction_read_only = on\" -c \"select 1\"; psql -c \"drop table a\"'"),
    ("delete", "ssh h 'psql -c \"SET default_transaction_read_only = on\" -c \"SET default_transaction_read_only = off\" -c \"drop table a\"'")])
def test_a_session_that_the_server_keeps_from_writing(wanted, command):
    assert kind(command) == wanted


def test_a_script_that_is_told_to_change_nothing(tmp_path):
    (tmp_path / ".env").write_text(FAR_ENV.format(pw="x"), encoding="utf-8")
    (tmp_path / "x.js").write_text("const mongoose = require('mongoose');\nawait User.deleteMany({});\n", encoding="utf-8")
    run = "ssh h 'docker exec -i -e APPLY={} api node -' < " + str(tmp_path / "x.js")
    assert kind(run.format("no"), cwd=tmp_path) == "" and kind(run.format("yes"), cwd=tmp_path) == "delete"
    assert kind(run.format("no") + "; npx prisma migrate reset", cwd=tmp_path) == "delete" and kind("ssh h 'APPLY=no mongosh --eval \"db.users.drop()\"'") == "delete"


@pytest.mark.parametrize("command", ["ssh a ssh b docker restart api", "ssh a 'ssh b docker restart api'", "ssh -p 22 root@a ssh -i k root@b sudo systemctl restart nginx"])
def test_a_second_ssh_hides_nothing(command):
    assert kind(command) == "release"


def test_a_session_may_remove_the_containers_it_made(tmp_path):
    assert kind("ssh h 'docker rm -f probe-1 probe-2'", made=["probe-1", "probe-2"]) == ""
    assert kind("ssh h 'docker rm -f probe-1 web'", made=["probe-1"]) == "stop"


def test_a_script_file_is_read_like_the_line_that_runs_it(tmp_path):
    (tmp_path / "go.sh").write_text("#!/bin/bash\n# don't panic\ncd /srv/app\ndocker compose down\n", encoding="utf-8")
    (tmp_path / "far.sh").write_text("ssh h 'docker stop web'\n", encoding="utf-8")
    (tmp_path / "look.sh").write_text("docker ps\n", encoding="utf-8")
    for command in ("ssh h 'bash -s' < go.sh", "ssh h < go.sh", "scp go.sh h:/tmp/ && ssh h 'bash /tmp/go.sh'", "bash far.sh", "./far.sh --now", "cat > x.sh <<'E'\ndocker stop web\nE\nssh h bash -s < x.sh"):
        assert kind(command, cwd=tmp_path) == "stop", command
    for command in ("bash go.sh", "ssh h 'bash -s' < look.sh", "ssh h 'cat > /tmp/go.sh' < go.sh", "cat go.sh", "bash missing.sh", "cd / && bash far.sh"):
        assert kind(command, cwd=tmp_path) == "", command


# --- where a database is ------------------------------------------------------------------------------------------- #
@pytest.fixture
def project(tmp_path, monkeypatch):
    """A folder whose `.env` is what the test says, and a data script that writes through a module of the project."""
    for name in ("DATABASE_URL", "MONGO_URI", "DB_HOST"):
        monkeypatch.delenv(name, raising=False)

    def make(env, folder="server"):
        home = tmp_path / "app"
        (home / folder / "scripts").mkdir(parents=True, exist_ok=True)
        (home / folder / ".env").write_text(env, encoding="utf-8")
        script = "import mongoose from 'mongoose'\nimport { stampAll } from '../src/stamp'\nconst write = process.argv.includes('--apply')\nawait mongoose.connect(config.mongoUri)\nawait stampAll({ write })\n"
        for name, text in (("backfill-stamps.ts", script), ("audit-stamps.ts", script), ("fix.js", script.replace("stampAll({ write })", "Stamp.updateMany({}, { $set: { a: 1 } })").replace("includes('--apply')", "length > 9")),
                           ("own.ts", "import { MongoMemoryServer } from 'mongodb-memory-server'\nimport mongoose from 'mongoose'\nawait Stamp.deleteMany({})\n")):
            (home / folder / "scripts" / name).write_text(text, encoding="utf-8")
        return home
    return make


FAR_ENV = "MONGO_URI=\"mongodb+srv://app:{pw}@cluster0.acme.example/app\"\nDATABASE_URL=postgresql://app:{pw}@db.acme.example:5432/app\nDB_HOST=db.acme.example\n"
NEAR_ENV = "MONGO_URI=mongodb://127.0.0.1:27017/app\nDATABASE_URL=postgres://postgres:postgres@localhost:5432/app\nREDIS_URL=redis://redis:6379\n"
IN_THE_PROJECT = {
    "psql \"$DATABASE_URL\" -c 'update users set role=1 where id=3'": "rows", "psql \"$DATABASE_URL\" -c 'delete from users where id=3'": "delete", "psql -h $DB_HOST -c 'insert into t values (1)'": "rows",
    "cd server && npx prisma migrate reset --force": "delete", "npx prisma migrate deploy": "change", "npm run db:reset": "delete", "npm run seed": "rows", "python manage.py flush --no-input": "delete", "npx knex migrate:latest": "change",
    "node -e \"mongoose.connect(process.env.MONGO_URI).then(() => User.deleteMany({}))\"": "delete", "set -a; . server/.env; set +a; mongosh \"$MONGO_URI\" --eval 'db.users.updateMany({}, {$set: {a: 1}})'": "rows",
    "python3 - <<'E'\nimport os, pymongo\npymongo.MongoClient(os.environ['MONGO_URI'])['app'].users.insert_one({})\nE": "rows",
    "mongodump --uri mongodb://localhost/app --archive | mongorestore --uri \"$MONGO_URI\" --archive": "rows", "psql \"$DATABASE_URL\" -f server/x.sql": "rows",
    "cd server && npx tsx scripts/backfill-stamps.ts --apply": "rows", "cd server && node scripts/fix.js": "rows", "cd server && npx tsx scripts/backfill-stamps.ts --dry-run && npx tsx scripts/backfill-stamps.ts --apply": "rows"}


def certain(command, cwd="/nowhere"):
    """The kind, or "" when the gate only says that it does not know whose database that is."""
    found, fact = gate.shell_finding(command, {}, str(cwd))
    return "" if gate_words.UNKNOWN in fact else found


@pytest.mark.parametrize("command", IN_THE_PROJECT)
def test_the_env_file_says_whose_database_it_is(project, command):
    assert kind(command, cwd=project(FAR_ENV)) == IN_THE_PROJECT[command]
    assert certain(command, project(NEAR_ENV)) == certain(command) == ""


@pytest.mark.parametrize("command", [
    "psql \"$DATABASE_URL\" -c 'select * from users'", "npx prisma generate", "npm test", "npm run build", "cd server && npx tsx scripts/audit-stamps.ts", "node -e \"mongoose.connect(process.env.MONGO_URI).then(() => User.find({}))\"",
    "cd server && npx tsx scripts/backfill-stamps.ts", "cd server && npx tsx scripts/backfill-stamps.ts --dry-run",  # a dry run is what one wants to see before
    "DATABASE_URL=postgres://a:b@localhost/x npx prisma migrate reset --force", "psql app -c 'update t set a=1'", "cd server && npx tsx scripts/own.ts", "cat server/.env.example",
    "cat > server/src/a.test.ts <<'E'\nawait User.insertMany([{}])\nE\ncd server && npx vitest run src/a.test.ts"])
def test_reads_dry_runs_and_databases_of_the_test_itself_stay_free(project, command):
    assert kind(command, cwd=project(FAR_ENV)) == ""


@pytest.mark.parametrize("command, wanted", [
    ("DATABASE_URL=\"$PROD_DATABASE_URL\" npx prisma migrate deploy", "change"), ("mongosh \"$LIVE_MONGO_URI\" --eval 'db.a.updateOne({}, {$set: {b: 1}})'", "rows"), ("npx dotenv -e .env.production -- npx prisma db push --accept-data-loss", "delete"),
    ("env $(grep -v '^#' .env.production | xargs) npx tsx src/scripts/backfill-stamps.ts --apply", "rows"), ("python3 - <<'E'\nimport os\nfrom pymongo import MongoClient\nMongoClient(os.environ['PROD_MONGO_URI'])['a'].b.update_one({}, {})\nE", "rows"),
    ("mongoexport --uri \"$DEV_MONGO_URI\" -c s -o /tmp/s && mongoimport --uri \"$PROD_MONGO_URI\" -c s --file /tmp/s", "rows"), ("mongoimport --host db.acme.example -d app -c s --file /tmp/s.json", "rows"), ("pg_restore --file out.sql app.dump", ""),
    # a name that says nothing, one of the tests, and the step that works here
    ("psql \"$DATABASE_URL\" -c 'update t set a=1'", ""), ("TEST_DATABASE_URL=\"$TEST_DATABASE_URL\" npx prisma migrate reset --force", ""), ("mongodump --uri \"$PROD_MONGO_URI\" --archive | mongorestore --uri mongodb://localhost/copy --archive", ""),
    ("env $(cat .env.production | xargs) npx tsx src/scripts/audit-stamps.ts", "")])
def test_a_variable_or_a_file_whose_name_says_production_leads_away(command, wanted):
    """Nobody can read `$PROD_MONGO_URI` here, but its name says where it goes."""
    assert certain(command) == wanted


def test_a_tunnel_leads_to_another_machine():
    drop = "mongosh 'mongodb://localhost:27018/app' --eval 'db.users.deleteOne({a: 1})'"
    assert kind(drop) == "" and kind(drop, tunnels=["27018"]) == "delete" and kind(drop, tunnels=["2701"]) == ""
    assert kind("ssh -f -N -L 27018:127.0.0.1:27017 h && " + drop) == "delete"
    assert kind("curl -X DELETE http://localhost:8001/api/users/1", tunnels=["8001"]) == "delete" and kind("psql -p 5433 -c 'update t set a=1'", tunnels=["5433"]) == "rows"
    kept = gate.importlib.import_module("lib.live_change").note({"tunnels": ["1111"]}, "ssh -i k -fNL 127.0.0.1:5433:db:5432 root@h")
    assert kept["tunnels"] == ["1111", "5433"]


@pytest.mark.parametrize("flood", ["ssh h 'docker stop ", "sudo -u a ", "docker compose ", "xargs -n 1 ", "curl -X ", "update a set ", "a=b ", "ssh h < x ", "requests.post(", "&& ", "mongo('", "/api/v1/deploy ", "' \" ",
                                   "prisma $DATABASE_URL ", "a/", "mongo a/.env/", "npm run seed", "mongoose .remove (", "node a.ts ", "pg \n", "ssh -L ", "mongo env.", "psql --apply ",
                                   "node -r a ", "ssh h 'netsh a ", "ssh h 'uv run ", "ssh h 'manage.py shell ", "docker exec a env ", "kubectl get secret ", ".Config.Env ", "$(env) ", "mvn a ", "docker build a "])
def test_the_time_grows_with_the_text(flood, tmp_path):
    def cost(text):
        began = time.perf_counter()
        kind(text, cwd=tmp_path)
        return time.perf_counter() - began
    harmless = cost("echo hello world " * 4000)
    assert cost(flood * (68_000 // len(flood))) < harmless * 20 + 1


@pytest.mark.parametrize("flood", ["'\\", "\"\\", "`\\", "/*", "`${'", "\n", "import a from \"", "require(", "// x\n"])
def test_the_time_grows_with_the_text_of_a_small_program(flood, tmp_path):
    def cost(text):
        began = time.perf_counter()
        for program in ("node", "python3"):
            kind(f"{program} - <<'E'\n{text}\nE\nnpx prisma migrate deploy", cwd=tmp_path)
        return time.perf_counter() - began
    harmless = cost("let a = 1;\n" * 5000)
    assert cost(flood * (55_000 // len(flood))) < harmless * 20 + 1
