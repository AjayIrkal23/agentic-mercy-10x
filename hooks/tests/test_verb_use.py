"""An order is the verb he gives to Claude: not one in a complaint, in the name of a feature, or one that somebody else does. He types without commas."""
import importlib.util
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib.order_words import offers, reads  # noqa: E402
from lib.prompt_text import own_words  # noqa: E402

LEVELS = ("release", "change", "rows", "stop", "delete")


def opens(said, context="", **more):
    return [kind for kind in LEVELS if reads(own_words(said), kind, context, **more) == "yes"]


@pytest.mark.parametrize("said", [
    "delete user option is not coming in production", "remove button in the users table is not working in production", "delete is not working for admin in prod", "in production the delete account page shows error",
    "delete order gives 403 on prod", "clear filter not working in the logs table on prod", "add delete option for the records in live", "remove the delete button from prod", "getting error on delete in the live app",
    "client cannot delete the old records in live app", "users cant delete their account", "when i delete a user on prod his orders stay", "user should be able to delete his account", "allow admin to remove users",
    "the client wants to delete old records himself", "i am not able to delete the old records in prod", "managers can delete the rows of their site", "we delete the old records every night on the server", "it deletes the wrong rows in the db",
    "remove the readme from the repo", "remove console logs from the backend", "remove the banner from production", "remove the unused files from the project", "remove the logo from the live portal", "delete the unused imports"])
def test_a_complaint_a_feature_and_somebody_elses_act_delete_nothing(said):
    assert "delete" not in opens(said) and "stop" not in opens(said)


@pytest.mark.parametrize("said", [
    "todays release has a bug in the cart total find it", "deploy failed again same error", "send otp is failing on prod", "reload is needed to see the new data fix it", "the server card should show restart time", "after deploy the page is blank",
    "release notes are wrong", "publish button is not working on live", "i deploy it myself", "client is asking when we deploy", "migrate to react 19", "migrate the app to expo 54", "enable dark mode in settings", "stop loading all records at once",
    "restart whatever is failed", "restart the session", "restart all sub agents", "restart the timer when the modal opens", "restart the emulator", "restart the mcp server"])
def test_a_report_or_work_on_the_code_releases_nothing(said):
    assert opens(said) == []


@pytest.mark.parametrize("said", [
    "i cant connect to mongo from my pc to the server", "cannot connect to db from server", "check docker compose prod file is correct or not", "add a licence file to the repo", "add rohan as reviewer in the repo", "fix the readme of github",
    "update readme in the repo", "users cannot update their profile on production", "the env update is not coming on the server", "create a branch for the export"])
def test_what_does_not_work_and_work_on_files_change_no_settings(said):
    assert opens(said) == []


@pytest.mark.parametrize("said", [
    "restart the api", "restart backend", "pls restart the frontend", "restart the worker", "the dev api is stuck restart it", "backend is stuck restart it", "api is not working restart it", "restart api not responding", "api is down on prod restart it fast",
    "server is not responding pls restart", "restart the queue", "restart all containers"])
def test_restart_the_api_is_the_plainest_order(said):
    assert "release" in opens(said)


@pytest.mark.parametrize("said", [
    "delete the old container on the server", "the old container on the server delete it", "the old backups on the server are not needed delete them", "from the github repo delete all the bot branches", "delete lane 4 9am to 10am yesterdays data",
    "delete old logs server is full", "delete the 96 duplicate rows in prod", "first delete the old rows in the db", "i want to delete the old database", "you have to delete the old volume", "disk is full on the server delete the old images",
    "it is not working on the server delete the container and make it new", "for this user delete all the records in the db", "remove the file from the server", "dont forget to delete the old bucket", "in the db remove the test users", "please remove these 3 users from the db"])
def test_an_order_to_delete_still_opens(said):
    assert "delete" in opens(said)


@pytest.mark.parametrize("said", [
    "login not working in prod fix and deploy it", "fix the login after that deploy", "push it to prod", "once done deploy to prod", "now you can deploy", "the page is blank on live fix it and deploy", "deploy the latest", "migrate deploy and then push it",
    "make it live", "comit push and make everything live", "deploy backend", "i want you to deploy this to production"])
def test_an_order_to_deploy_still_opens(said):
    assert "release" in opens(said)


@pytest.mark.parametrize("said, push, release", [
    ("comit and push", True, False), ("push it to github", True, False), ("push to git main", True, False), ("push it to prod", True, True), ("push to dev", True, True), ("merge the feature branch", True, False),
    ("push to git and deploy", True, True), ("in this repo push every fix direct to main dont ask me each time", True, False), ("raise a pr and merge it to main", True, False), ("push it live", True, True)])
def test_a_push_is_a_deploy_only_when_he_names_a_system(said, push, release):
    assert (reads(own_words(said), "push") == "yes", reads(own_words(said), "release") == "yes") == (push, release)


@pytest.mark.parametrize("said, opened", [("commit and push", True), ("raise a pr and merge it", True), ("deploy it", True), ("delete the old branch", False), ("restart the api", False)])
def test_a_merge_at_the_code_host_opens_with_the_words_for_a_push(said, opened):
    spec = importlib.util.spec_from_file_location("production_gate_merges", Path(__file__).resolve().parents[1] / "production-gate.py")
    gate = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gate)
    kinds = {gate.reason("Bash", {"command": "gh pr merge 12 --squash"})[0], gate.reason("mcp__github__merge_pull_request", {"pull_number": 12})[0], gate.reason("mcp__github__push_files", {"branch": "main"})[0]}
    assert kinds == {"push"} and (reads(own_words(said), "push") == "yes") is opened


@pytest.mark.parametrize("said", [
    "fix it in the live db", "change it in the db", "correct the totals in the production database", "update the price in mongo", "5 users have wrong role in production, correct it", "correct the role of these 5 users in production",
    "the count is wrong in the live database, correct it", "update the 5 users in production", "make these 5 users supervisors on production", "some entries are missing in production since yesterday, add them"])
def test_work_on_live_data_is_a_word_for_its_rows_and_none_for_a_deploy(said):
    assert opens(said) == ["rows"]


@pytest.mark.parametrize("said, kind", [
    ("in production there is a reminder list in that add all these 20 messages", "rows"), ("then push and make changes in supabase", "rows"), ("find all duplicates in the gate counts on the target pc and delete their count and data", "delete"),
    ("create a new git repo here", "change"), ("make the old portal down so that nobody can use it", "stop"), ("push the fix to anna pc as well", "release"), ("push and sync in anna's pc", "release"), ("remove the production app from coolify", "delete"), ("delete the old production database", "delete")])
def test_orders_that_were_nearly_lost(said, kind):
    assert kind in opens(said)


def test_a_program_that_is_in_no_list_is_restarted_by_its_name():
    """Claude asks "Restart `sms-relay` on the server?", he says yes, and the gate asked him once more."""
    assert offers("Restart `sms-relay` on the server? Nothing gets lost meanwhile.", "release") and offers("Restart `mail-sync` on production now?", "release")
    assert "release" in opens("restart sms-relay on the server") and opens("restart the auto-refresh on the page") == [] and opens("restart sms-relay") == []


def test_what_is_going_on_is_no_order():
    """"Pods are restarting again and again" opened a restart in production."""
    news = ["pods are restarting again and again see why", "i am deploying right away", "i am shutting down the server", "after this merging is done check the page", "the app is stopping by itself on the server"]
    orders = ["start deploying the two apps", "keep deploying the rest", "now the deploying do it", "do the merging and deploying"]
    assert [t for t in news if opens(t)] == [] and [t for t in orders if "release" not in opens(t)] == []
    assert reads(own_words("see if the reminder mail template is fine"), "send") == "" and reads(own_words("mail it to the client"), "send") == "yes"


def test_to_be_deleted_says_which_ones_or_orders_it():
    which = ["show me the users to be deleted", "list the rows to be removed from the database", "mark the entries to be deleted in the table", "i need the list of tables to be dropped", "tell me what has to be deleted in the db"]
    orders = ["the old rows are to be deleted", "the old volume has to be deleted", "i want the old volume to be deleted", "old containers to be removed from the server", "the old database should be deleted"]
    assert [t for t in which if "delete" in opens(t)] == [] and [t for t in orders if "delete" not in opens(t)] == []


@pytest.mark.parametrize("said", ["remove the production launch teaser", "create a page for this repo", "push it to my pc", "when i type in laptop model it saves the first letter fix it", "set up my full pc for development", "remove supabase from the config", "delete the count from the header"])
def test_what_only_stands_beside_a_live_word_deletes_nothing(said):
    assert not {"delete", "stop", "rows", "release"} & set(opens(said))


@pytest.mark.parametrize("said", ["update the users page on production", "the user card looks bad in production, fix it", "make the orders table look better on live", "the count badge is wrong in production, fix it"])
def test_a_page_that_shows_data_is_no_data(said):
    assert "rows" not in opens(said)


@pytest.mark.parametrize("said", ["limit the memory of the mongo container", "set the env of the db server", "change the port of the database container", "increase the postgres memory on the server"])
def test_the_settings_of_a_database_server_are_settings(said):
    assert "change" in opens(said)


@pytest.mark.parametrize("said", ["the reset mail is not coming in prod", "it is not working in production", "nothing shows on production", "the logo is not there on prod"])
def test_what_does_not_work_in_production_is_no_ban_on_production(said):
    assert reads(own_words(said), "release", target="prod") == ""


@pytest.mark.parametrize("said", ["dont touch prod", "nothing in production until i say", "not in prod", "no production", "leave production as it is", "never deploy to prod"])
def test_a_ban_stays_a_ban(said):
    assert reads(own_words(said), "release", target="prod") == "no"


@pytest.mark.parametrize("said, kinds", [("restart the api", ["release"]), ("take the app down for 5 min", ["release", "stop"]), ("remove the port from the firewall on the server", ["change", "delete"]),
                                         ("deploy it to production", ["release", "change"]), ("delete the 12 test records in the db", ["rows", "stop", "delete"])])
def test_a_word_opens_what_belongs_to_it_and_no_more(said, kinds):
    """"Restart the worker" once opened the firewall."""
    assert set(kinds) <= set(opens(said)) and ("change" in opens(said)) == ("change" in kinds)


@pytest.mark.parametrize("word", ["delete user is not working ", "client cannot delete ", "restart api ", "when i delete ", "not coming in prod ", "stop ", "a "])
def test_the_time_grows_with_the_text_and_no_faster(word):
    def seconds(length):
        own, began = own_words(word * (length // len(word))), time.perf_counter()
        for kind in LEVELS:
            reads(own, kind, target="prod")
        return time.perf_counter() - began
    assert seconds(60_000) < 9 * seconds(15_000) + 0.3  # four times the text; sixteen would be a square
