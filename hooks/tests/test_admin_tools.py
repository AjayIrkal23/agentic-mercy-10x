"""Programs that manage a machine, an account or a database: what only reads is free, every other call needs his word. Two lists that were written before the first run
of the rule taught it: of the first, 40 of 65 changes went through (2026-12-22). Nothing here is executed; the commands are read."""
import importlib.util
import re
import sys
import time
from pathlib import Path

import pytest

HOOKS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HOOKS))
spec = importlib.util.spec_from_file_location("production_gate_for_tools", HOOKS / "production-gate.py")
gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate)
from lib import admin_tools, databases, live_change  # noqa: E402

ATLAS, PG = "mongosh \"mongodb+srv://u:p@c0.acme.example/app\"", "psql \"postgres://u:p@db.acme.example:5432/app\" -c "
MY = "mysql -h db.acme.example -e "


def kind(command, own=None, cwd="/nowhere"):
    return gate.shell_finding(command, own, str(cwd))[0]


def there(*steps):
    return [f"ssh h \"{step}\"" for step in steps]


@pytest.mark.parametrize("command", there(
    "docker network disconnect bridge web", "docker rename web web-old", "docker plugin disable x", "docker compose -p app scale worker=0", "docker swarm leave --force", "docker exec minio mc rb --force local/photos",
    "sudo netplan apply", "sudo sysctl -w vm.swappiness=10", "sudo certbot delete --cert-name app.example.com", "sudo swapoff -a", "sudo parted /dev/sda rm 3", "sudo lvremove -f vg0/data", "sudo mkfs.ext4 /dev/sdb1", "sudo dpkg -r nginx",
    "k3s kubectl -n prod delete pod web-0", "sudo fuser -k 3000/tcp", "sudo ip link set eth0 down", "sudo hostnamectl set-hostname new", "sudo timedatectl set-timezone UTC", "sudo ln -sf /usr/share/zoneinfo/UTC /etc/localtime",
    "screen -S worker -X quit", "tmux kill-session -t api", "kill -9 1234", "sudo pkill -9 gunicorn", "sudo /etc/init.d/mysql stop", "sudo pg_ctlcluster 16 main stop", "sudo userdel -r olddev", "sudo ufw --force reset",
    "sudo fail2ban-client set sshd unbanip 1.2.3.4", "sudo crontab -u app /tmp/cron", "echo '0 3 * * * /root/b.sh' | crontab -", "sudo journalctl --vacuum-time=1d", "mv /srv/app /srv/app.old", "sudo mv /etc/nginx/sites-enabled/app /root/",
    "chown -R root /srv", "rm /srv/app/uploads/a.pdf", "rm /srv/dump.sql.gz", ": > /srv/app/data.db", "cd /srv/app && git stash && git checkout v1.2", "cd /srv/app && npm install lodash", "sed -i 's/3000/3001/' /srv/app/config.js",
    "bash /srv/app/scripts/deploy.sh production", "cat >> /srv/app/.env <<< 'X=1'", "python3 -c \\\"open('/srv/app/.env','a').write('X=1')\\\"", "cd /srv/traefik && yq -i '.a = 1' dynamic.yml",
    # the tools and the shell of the app that runs there: a second list, written later, found these open (2026-12-23)
    "cd /srv/django && source .venv/bin/activate && python manage.py migrate orders 0042", "docker exec api npx prisma migrate deploy", "cd /srv/shop && bundle exec rails db:migrate",
    "python manage.py shell -c 'Order.objects.filter(state=0).update(state=3)'", "bin/rails runner 'User.where(x: 1).destroy_all()'",
    # a Windows machine
    "powershell -NoProfile -Command 'Get-Process node | Stop-Process -Force'", "powershell Restart-Service W3SVC", "schtasks /Delete /TN nightly-sync /F", "net stop W3SVC", "taskkill /IM node.exe /F", "reg.exe add HKLM\\\\X /v a /d 1",
    "winget install Git.Git", "powercfg /change standby-timeout-ac 30") + [
    # databases there
    f"{ATLAS} --eval 'db.getCollection(\"users\").deleteMany({{ role: \"x\" }})'", f"{ATLAS} --eval 'db.users.aggregate([{{ $match: {{}} }}, {{ $out: \"users\" }}])'", f"{ATLAS} --eval 'db.adminCommand({{ dropDatabase: 1 }})'",
    f"{ATLAS} --eval 'db.dropUser(\"app\")'", f"{ATLAS} --eval 'db.createCollection(\"x\", {{ capped: true }})'", f"{ATLAS} < cleanup.js", f"{ATLAS} cleanup.js", "mongorestore --uri=\"mongodb+srv://u:p@c0.acme.example/app\" --archive=b.gz",
    f"{PG}\"ALTER SEQUENCE users_id_seq RESTART\"", f"{PG}\"SELECT pg_terminate_backend(pid) FROM pg_stat_activity\"", f"{PG}\"UPDATE users u SET name='x' FROM plans p WHERE u.id=p.id\"", f"{PG}\"REFRESH MATERIALIZED VIEW m\"",
    "psql \"host=db.acme.example user=app\" -c \"update plans set price=1\"", "psql -h db.acme.example app -f migrate.sql", "pg_dump app | psql \"postgres://u:p@db.acme.example/app\"", "createdb -h db.acme.example app2",
    f"{MY}\"INSERT IGNORE INTO t VALUES (1)\"", f"{MY}\"RENAME TABLE a TO b\"", f"{MY}\"DELETE t1 FROM t1 JOIN t2 ON t1.id=t2.id\"", "mysql -h db.acme.example app < dump.sql", "cqlsh db.acme.example -e \"TRUNCATE ks.t\"",
    "redis-cli -h cache.acme.example EVAL \"return redis.call('del','x')\" 0", "redis-cli -h cache.acme.example SETEX k 10 v", "ssh h \"cat dump.sql | docker exec -i pg psql -U app app\"", "ssh h \"docker exec redis redis-cli CONFIG REWRITE\"",
    "node -e \"const {Client}=require('pg'); const c=new Client('postgres://u:p@db.acme.example/app'); c.query('UPDATE users SET a=1')\"",
    # accounts at hosting services
    "gh repo archive me/app --yes", "gh secret set API_KEY --body x", "gh api -X PUT repos/me/app/branches/main/protection -f a=b", "gh api graphql -f query='mutation { deleteRef(input: {}) { id } }'", "gh pr close 12 --delete-branch",
    "aws s3 cp dump.sql s3://public-bucket/ --acl public-read", "aws iam create-access-key --user-name x", "aws route53 change-resource-record-sets --hosted-zone-id Z", "gcloud run deploy api --image x", "gsutil iam ch allUsers:objectViewer gs://b",
    "doctl compute droplet-action power-cycle 123", "hcloud server poweroff web", "vercel env add SECRET production", "vercel", "netlify env:set KEY v", "heroku ps:scale web=0 -a app", "npx firebase-tools firestore:delete --all-collections",
    "terraform state rm aws_instance.x", "wrangler r2 object delete b/k", "b2 delete-bucket x", "an-unknown-verb && doctl apps frobnicate 1", "kubectl --context prod scale statefulset mongo --replicas 0",
    "ngrok http 3000", "npx cloudflared tunnel --url http://localhost:5173", "cloudflared tunnel route dns shop admin.example.com", "aws ses send-email --from a@acme.example",
    # what goes out to everybody, and the other host of code
    "docker buildx build --platform linux/amd64 -t r.example/shop/api:latest --push .", "python3 -m build && python3 -m twine upload dist/*", "poetry publish --build", "glab mr merge 17 --yes", "glab variable set X y", "gem push a.gem",
    "NODE_ENV=production node -r dotenv/config dist/jobs/payout-weekly.js --confirm", "npx tsx src/jobs/daily-report.ts --to all --send", "npx eas-cli update --branch production --message x", "npx eas-cli build -p android --auto-submit",
    # mails, payments and rows through a library or the API of the database, typed on the line
    "node -e \"require('nodemailer').createTransport(process.env.SMTP_URL).sendMail({to:'client@acme.example'})\"", "node -e \"const s=require('stripe')(process.env.STRIPE_SECRET_KEY);s.refunds.create({payment_intent:'pi_1'})\"",
    "curl -s -X PATCH \"https://x.supabase.co/rest/v1/tenants?slug=eq.a\" -H \"apikey: $K\" -d '{\"plan\":\"pro\"}'", "curl -X PUT https://x.supabase.co/auth/v1/admin/users/1 -d '{}'", "psql \"$SUPABASE_DB_URL\" -f supabase/migrations/1.sql",
    "python3 - <<'E'\nimport os, requests\ns = requests.Session()\nfor verb in ('patch', 'post'):\n    s.request(verb.upper(), os.environ['PROD_COOLIFY_URL'] + '/api/v1/applications/x')\nE", "ssh-copy-id root@web1",
    # the same in other clothes
    "docker context use prod && docker stop web", "r() { ssh h \"$@\"; }; r docker stop web", "SSH='ssh -i k root@h'; $SSH docker stop web", "mongorestore --drop --uri \"$MONGO_URL\" dump/", "scp docker-compose.yml h:/srv/app/docker-compose.yml"])
def test_what_is_not_known_to_read_needs_his_word(command):
    assert kind(command)


@pytest.mark.parametrize("command", there(
    "docker inspect web --format '{{.State.Status}}'", "docker stats --no-stream; free -m; uptime", "docker compose -f /srv/app/docker-compose.yml ps --format json", "docker cp /tmp/probe.js web:/app/", "docker run --rm alpine ls",
    "sudo nginx -T | grep server_name", "systemctl list-units --type=service --state=running", "crontab -l; sudo crontab -u app -l", "sudo iptables -L -n -v; sudo iptables -t nat -S; sudo ufw status verbose", "ip a; ip route; ss -ltnp",
    "sudo sysctl vm.swappiness; sudo lvs; lsblk; mount; swapon --show", "git -C /srv/app log -1 --format=%H && git -C /srv/app status --short", "pm2 jlist | jq '.[].name'", "sudo certbot certificates", "timedatectl; hostnamectl; hostname",
    "kubectl get pods -A; kubectl -n prod describe deploy api", "apt list --upgradable | wc -l", "journalctl -u app --since '10 min ago' | grep -i 'stop\\|restart'", "cd /srv/app && node -v && npm ls express", "kill -0 1234; pgrep -f node",
    "rm -f /tmp/x.json /root/probe.js; chmod +x /tmp/x.sh; mv /tmp/a /tmp/b", "tar tzf /srv/b.tgz | head; tar czf /tmp/l.tgz /var/log/nginx", "docker exec redis redis-cli -a x --no-auth-warning CONFIG GET maxmemory", "sed -n '1,20p' /etc/nginx/nginx.conf",
    "docker exec mongo mongosh app --quiet --eval 'db.users.countDocuments({deleted: true})'", "docker exec db pg_dump -U app app | gzip", "python manage.py showmigrations", "python manage.py shell -c 'print(Order.objects.count())'",
    "npx prisma migrate status", "powershell -Command 'Get-Service W3SVC; Get-ScheduledTask | Select-Object -First 3'", "schtasks /Query /TN nightly-sync", "net view; reg query HKLM\\\\X", "yq '.a' /srv/traefik/dynamic.yml") + [
    f"{ATLAS} --eval 'db.users.aggregate([{{ $group: {{ _id: \"$role\", n: {{ $sum: 1 }} }} }}])'", f"{ATLAS} --eval 'db.runCommand({{ dbStats: 1 }})'", f"{PG}\"select table_name from information_schema.tables where table_name like '%update%'\"",
    f"{PG}\"EXPLAIN ANALYZE SELECT * FROM users\"", "pg_dump \"postgres://u:p@db.acme.example/app\" > dump.sql", "redis-cli -h cache.acme.example --scan --pattern 'x*' | head", "aws s3 cp s3://b/dump.sql .", "aws logs tail /aws/lambda/x --since 1h",
    "aws ec2 describe-instances", "gcloud run services list; gcloud logging read \"severity>=ERROR\"", "vercel ls; vercel logs x.example; vercel env ls", "gh api repos/me/app/commits/main --jq .sha", "gh pr checks 12; gh run view 3 --log-failed",
    "gh pr create --title Fix --body 'restart the worker and delete the old container'", "npx supabase start; npx supabase gen types typescript --local", "terraform fmt -check && terraform validate", "helm template ./chart", "kubectl config use-context dev",
    "npx eas-cli update:list --branch production", "node -e \"require('nodemailer').createTransport({jsonTransport:true}).sendMail({to:'a'})\"", "grep -rn '.sendMail(' server/src | head; node -v",
    "curl -s \"https://x.supabase.co/rest/v1/tenants?select=plan\" -H \"apikey: $K\"", "curl -s -X POST https://x.supabase.co/auth/v1/token?grant_type=password -d '{}'",
    "cloudflared tunnel list; cloudflared tunnel info shop", "docker buildx build -t api:try --load .", "glab mr list; glab ci status", "uv build && twine check dist/*",
    "stripe listen --forward-to localhost:3000", "git -c gpg.format=ssh -c user.signingkey=k tag -s v1 -m x", "cat <<'E' > notes.md\nssh h \"docker rename a b\"\nE"])
def test_what_only_reads_is_free(command):
    assert kind(command) == ""


def test_a_question_about_a_tool_says_which_thing_and_shows_no_value():
    env = {"action": "update", "resource": "application", "uuid": "k3v9qpl2m8x0r7tznw5dcy4a", "data": {"key": "SMTP_PORT", "value": "465"}}
    said = gate.reason("mcp__coolify-prod__manage_env", env)[1]
    assert "(action update, application, SMTP_PORT)" in said and "465" not in said and "k3v9" not in said
    assert "sk1" not in gate.reason("mcp__stripe__create_refund", {"key": "sk1" + "aB3" * 8, "name": "Refund 7"})[1]


def test_what_a_session_put_there_it_may_take_away_again(tmp_path):
    own = live_change.note({}, "scp worker.pem h:/root/ && ssh h 'docker cp /tmp/state.db web:/app/state.db'")
    assert {"/root/worker.pem", "/app/state.db"} <= set(own["files"])
    for command in ("ssh h 'rm -f /root/worker.pem'", "ssh h 'docker exec web rm -f /app/state.db'", "ssh h 'chmod 600 /root/worker.pem'"):
        assert kind(command, own) == "" and kind(command), command
    assert kind("ssh h 'rm -f /root/other.pem'", own) == "delete"


def test_a_script_that_was_seen_to_read_may_run_there_later(tmp_path):
    (tmp_path / "count.js").write_text("printjson(db.users.countDocuments({}))\n", encoding="utf-8")
    (tmp_path / "wipe.js").write_text("db.users.deleteMany({})\n", encoding="utf-8")
    own = live_change.note({}, "scp count.js wipe.js h:/tmp/", str(tmp_path))
    run = "ssh h 'docker exec -i mongo mongosh --quiet < /tmp/%s'"
    assert [kind(run % name, own) for name in ("count.js", "wipe.js", "unknown.js")] == ["", "delete", "rows"]


def test_the_first_look_knows_every_program_of_the_tables():
    names = re.search(r"\((aws\|[^)]*)\)\(\?:@", admin_tools._ACCOUNT.pattern)[1].split("|") + "psql pgcli mysqldump mariadb sqlcmd cqlsh mongosh mongorestore redis-cli pg_restore createdb dropuser".split()
    assert all(databases.PROGRAM.search(name) for name in names[-12:]) and [name for name in names if not gate.FAR.search(f"npx {name} x")] == []


@pytest.mark.parametrize("flood", ["docker -a ", "kubectl -n ", "kubectl -a b ", "iptables -n ", "apt -y ", "tar -a ", "rm a ", "sed -n ", "aws a ", "aws s3 cp -a ", "mongosh a ", "cat a | ", "delete a, ", "grant a, ", "redis-cli -h ", "> /a ", "insert ignore "])
def test_the_time_grows_with_the_text(flood):
    def cost(text):
        began = time.perf_counter()
        kind(text)
        return time.perf_counter() - began
    harmless = cost("ssh h 'echo hello world' " * 3000)
    for start in ("ssh h '", ""):
        assert cost(start + flood * (68_000 // len(flood))) < harmless * 20 + 1
