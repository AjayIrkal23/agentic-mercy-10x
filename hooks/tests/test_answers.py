"""He answers several points at once, and an order reaches only what it names."""
import json
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib import owner_word  # noqa: E402
from lib.answers import pairs  # noqa: E402
from lib.order_scope import covers, targets  # noqa: E402

START = datetime(2026, 1, 1, tzinfo=timezone.utc)
TWO = "Two things need you:\n1. Deploy the API to production?\n2. Delete the old bucket `shop-old` on the server?"
THREE = "Three things are open:\n\n1. **Restart the worker** on production, takes 5 seconds.\n2. Drop the old index `sku_1` on products in the production database.\n3. Update the 12 records in the production database."
BUCKET, DEPLOY = "aws s3 rb s3://shop-old --force", "ssh h 'cd /srv/shop && docker compose up -d'"
WORKER, INDEX, ROWS = "ssh h 'docker restart shop-worker-1'", "mongosh \"$U\" --eval 'db.products.dropIndex(\"sku_1\")'", "mongosh \"$U\" --eval 'db.orders.updateMany({a:1},{$set:{b:2}})'"


@pytest.fixture(autouse=True)
def state(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_HOOK_STATE_DIR", str(tmp_path / "state"))


def asked(tmp_path, kind, command, *rows):
    out = []
    for i, row in enumerate(rows):
        row = ({"type": "user", "origin": {"kind": "human"}, "message": {"role": "user", "content": row}} if isinstance(row, str)
               else {"type": "assistant", "message": {"content": [{"type": "text", "text": row[0]}]}})
        out.append(json.dumps({"timestamp": (START + timedelta(minutes=i)).isoformat().replace("+00:00", "Z"), **row}, separators=(",", ":")))
    path = tmp_path / "t.jsonl"
    path.write_text("\n".join(out) + "\n", encoding="utf-8")
    return owner_word.asked({"transcript_path": str(path), "session_id": command, "tool_name": "Bash", "tool_input": {"command": command}}, kind)


@pytest.mark.parametrize("said, wanted", [
    ("1 yes 2 no", {1: "yes", 2: "no"}), ("1. Yess\n2. no", {1: "yes", 2: "no"}), ("1) ok 2) not now", {1: "yes", 2: "no"}), ("yes to 1, no to 2", {1: "yes", 2: "no"}), ("2 no rest yes", {1: "yes", 2: "no"}),
    ("1 and 2 yes", {1: "yes", 2: "yes"}), ("only 1", {1: "yes", 2: "no"}), ("1 yes", {1: "yes"}), ("1. explain more 2. yes", {2: "yes"})])
def test_which_point_he_answered_with_what(said, wanted):
    points = {1: "Deploy the API", 2: "Delete the old bucket"}
    got = {n: ("yes" if his.lower().startswith(("y", "ok")) else "no") for his, item in pairs(said, TWO)[0] for n, begin in points.items() if his and item.startswith(begin)}
    assert got == wanted  # a point that he left open has the answer ""


@pytest.mark.parametrize("said", ["the page has 2 tables and 3 filters", "add 1 more column", "version 2 is better", "make it 2 px", "deploy it at 5"])
def test_a_number_in_a_sentence_answers_nothing(said):
    assert pairs(said, TWO) == ([], said)


@pytest.mark.parametrize("said, deploys, deletes", [("1 yes 2 no", True, False), ("1 no 2 yes", False, True), ("both yes", True, True), ("1. Yess\n2. Explain more", True, False), ("2 no rest yes", True, False), ("no", False, False)])
def test_yes_to_one_point_is_no_word_for_the_other(tmp_path, said, deploys, deletes):
    """"1 yes 2 no" opened nothing, and an older "clean up the storage" stayed open for what he had just refused."""
    talk = ["clean up the storage on the server", (TWO,), said]
    assert asked(tmp_path, "release", DEPLOY, *talk) is deploys and asked(tmp_path, "delete", BUCKET, *talk) is deletes


def test_a_line_of_claude_sent_back_with_his_answer_behind_it(tmp_path):
    said = ("1. Restart the worker on production, takes 5 seconds. - yess\n2. Drop the old index `sku_1` on products in the production database. - no\n"
            "3. Update the 12 records in the production database. - do it")
    talk = ["the queue is stuck", (THREE,), said]
    assert asked(tmp_path, "release", WORKER, *talk) and not asked(tmp_path, "delete", INDEX, *talk) and asked(tmp_path, "rows", ROWS, *talk)


def test_a_no_to_another_point_does_not_close_what_he_agreed_to(tmp_path):
    """Three offers sent back with an answer each: the load of a dump into the archive belongs to the second, and the word "root" stands in the third."""
    said = ("Nightly update at 05:00: turn it off? I recommend yes. - yess\nOld shopdb (dead since May, 40 collections loading Mongo): dump it to the backups folder, then drop it? I recommend yes. - yess\n"
            "Passwords: two agents printed the Mongo root and Redis passwords into their own logs. Rotate them? Low risk, your call. - noo")
    talk = ["how is the server", ("Three things need you.",), said]
    assert asked(tmp_path, "rows", "ssh h 'docker exec -i mongo mongorestore --archive=/backups/shopdb.gz --nsTo=\"archive.*\"'", *talk)
    assert not asked(tmp_path, "rows", "ssh h 'docker exec redis redis-cli config set requirepass x; echo rotate root passwords'", *talk)


def test_yes_to_a_look_is_no_word_for_what_stands_beside_the_question(tmp_path):
    said = "Mail credit: the account is nearly empty. May I check, read only, whether production uses the same one? If it does, the worker could stop there. - yess"
    assert not any(asked(tmp_path, kind, f"ssh h 'docker {verb} shop-worker-1'", "how is it", ("One thing is open.",), said) for kind, verb in (("stop", "stop"), ("release", "restart"), ("delete", "rm")))


BEHIND = "• Code host: the new version is not there yet. I do that only when you say \"push\". Push and release the new one\nthe other machines later forget them for now"


@pytest.mark.parametrize("later", [(), ("do all of thesee",), ("do all of thesee", "now, only not at 5:30")])
def test_an_order_behind_a_line_of_claude_is_his(tmp_path, later):
    """Claude ends its sentences with a full stop, he does not. The whole line went away as Claude's, so the start of the tests for a release was refused."""
    talk = [("Version 6 is ready here.",), BEHIND, *later]
    assert asked(tmp_path, "release", "gh workflow run ci.yml --ref main -R me/pkg", *talk) and asked(tmp_path, "push", "gh release create v6.0.0 --notes x", *talk)
    assert not asked(tmp_path, "delete", "gh release delete v5 --yes", *talk)


@pytest.mark.parametrize("line", ["• The deploy to production is open. I do that on your word.", "• Deploy the API to production", "- Worker: fixed on dev. Say when it may be deployed.", "| API | not deployed. Deploy it? |"])
def test_a_line_of_claude_that_he_only_sends_back_orders_nothing(tmp_path, line):
    assert not asked(tmp_path, "release", DEPLOY, ("Here is the state.",), f"{line}\nwhat does this mean")


def test_do_it_like_that_at_a_point_is_an_order(tmp_path):
    said = "Core split: user path on vCPUs 0-5, background work and Coolify on 6-7. - wont that make other things slow, better keep no split at all pls do it like that"
    assert asked(tmp_path, "change", "ssh h 'docker update --cpuset-cpus 0-7 shop-api'", "check the load", ("Done, one thing is open.",), said)


def test_two_points_of_one_kind_are_told_apart_by_their_names(tmp_path):
    both = "1. Delete the bucket `shop-old`?\n2. Delete the bucket `shop-media`?"
    talk = ["what can go", (both,), "1 yes 2 no"]
    assert asked(tmp_path, "delete", BUCKET, *talk) and not asked(tmp_path, "delete", "aws s3 rb s3://shop-media --force", *talk)


@pytest.mark.parametrize("words, command, covered", [
    ("restart the worker", WORKER, True), ("restart the worker", "ssh h 'docker restart shop-mongo-1'", False), ("restart the worker", "ssh h 'docker restart shop-api-1'", False), ("restart the api on the server", "ssh h 'docker restart shop-api-1'", True),
    ("restart the shop worker", "ssh h 'docker restart shop-mongo-1'", False), ("restart everything", "ssh h 'docker restart shop-mongo-1 shop-api-1'", True), ("restart the db", "ssh h 'docker restart shop-mongo-1'", True),
    ("the site is down restart it", "ssh h 'docker restart shop-api-1 shop-web-1'", True), ("restart it", "ssh h 'docker restart web'", True), ("deploy it", "ssh h 'docker compose up -d'", True), ("deploy it", "ssh h 'systemctl restart mongod'", False),
    ("restart the backend", "ssh h 'pm2 restart api'", True), ("restart the backend", "kubectl -n shop rollout restart deployment/worker", False), ("restart the redis container", "ssh h 'docker restart shop-redis'", True),
    ("delete the codex branches", "git push origin --delete codex/a codex/b", True), ("delete all the codex branches", "git push origin --delete codex/a release/1.4", False), ("delete the merged branches", "git push origin --delete feat/a fix/b", True),
    ("delete the old container web-old", "ssh h 'docker rm -f web-old web-cache'", False), ("delete the old container", "ssh h 'docker rm -f web-old'", True), ("delete the old containers on the server", "ssh h 'docker rm -f web-old mongo-old'", False),
    ("yes delete. 96 rows in the collection `notifications` are double. Delete them?", "mongosh \"$U\" --eval 'db.users.deleteMany({x:1})'", False),
    ("yes delete. 96 rows in the collection `notifications` are double. Delete them?", "mongosh \"$U\" --eval 'db.notifications.deleteMany({x:1})'", True),
    ("delete the test company from the db", "mongosh \"$U\" --eval 'db.companies.deleteOne({x:1}); db.users.deleteMany({x:1})'", True), ("run the backfill", ROWS, True), ("restart the worker", "ssh h 'uptime'", True)])
def test_an_order_reaches_only_what_it_names(words, command, covered):
    assert covers(words, command) is covered


def test_the_names_on_a_line():
    assert targets("ssh h 'docker compose -p shop restart api worker && systemctl stop nginx.service'") == ["api", "worker", "nginx"]
    assert targets("kubectl --context prod -n shop delete pod api-7f9 --force; docker volume rm shop_pgdata") == ["api-7f9", "shop_pgdata"]
    assert targets("ssh h \"docker restart $(docker ps -q)\"") == [] and targets("git push origin :old/x") == ["old/x"]
    assert targets("docker update --cpuset-cpus 6-7 --memory=2g --restart unless-stopped shop-api; docker stop -t 10 web; docker rm -f -v old") == ["shop-api", "web", "old"]


@pytest.mark.parametrize("text", ["docker restart a ", "db.a.deleteMany( ", "1 yes 2 no ", "git push origin --delete ", "`a-b` ", "a- ", "docker compose -f a ", "- "])
def test_the_time_grows_with_the_text_and_no_faster(text):
    def seconds(times):
        flood, began = text * times, time.perf_counter()
        covers(flood, flood)
        pairs(flood, TWO + "\n" + flood)
        return time.perf_counter() - began
    assert seconds(1200) < 9 * seconds(300) + 0.3  # four times the text; sixteen would be a square
