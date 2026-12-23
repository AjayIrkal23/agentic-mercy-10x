"""An order for dev opens no production. "Push all the changes to dev" and "deploy to dev and dont deploy to prod" did until 2026-12-23."""
import sys
from pathlib import Path

import pytest

HOOKS = Path(__file__).resolve().parents[1]
if str(HOOKS) not in sys.path:
    sys.path.insert(0, str(HOOKS))
from lib.order_words import offers, reads  # noqa: E402
from lib.prompt_text import own_words  # noqa: E402


def says(text, kind):
    """What it says to a call that names dev, and to one that names production."""
    return [reads(own_words(text), kind, target=target) for target in ("dev", "prod")]


@pytest.mark.parametrize("said, kind", [
    ("push all the changes to dev", "push"), ("commit and push everything to the dev branch", "push"), ("push both files to dev", "push"), ("deploy every app to dev", "release"), ("make all of it live in dev", "release"), ("deploy the release to staging", "release"),
    ("once all is done commit and push to dev and deploy", "release"), ("deploy it to dev not to prod", "release"), ("for dev deploy the dev branch not main", "release"), ("restart the dev api and leave the prod api alone", "release"),
    ("deploy to dev now and to prod tomorrow", "release")])
def test_an_order_for_dev_is_none_for_production(said, kind):
    dev, prod = says(said, kind)
    assert dev == "yes" and prod != "yes"


@pytest.mark.parametrize("said, kind, dev, prod", [
    ("deploy to dev and dont deploy to prod", "release", "yes", "no"), ("push to dev and dont push to main", "push", "yes", "no"), ("dont deploy to prod", "release", "", "no"), ("i dont think we should deploy to prod", "release", "", "no"),
    ("deploy to dev, i will tell you when to deploy to prod", "release", "yes", "ask"), ("ask me before you deploy to prod", "release", "", "ask"), ("why did you deploy to prod", "release", "", "ask"), ("wait for my word to switch in prod", "change", "", "ask"),
    ("migrate everything to the new server. please dont change the production", "rows", "yes", "no")])
def test_a_ban_about_production_leaves_dev_open(said, kind, dev, prod):
    assert says(said, kind) == [dev, prod]


@pytest.mark.parametrize("said, kind", [
    ("push to dev and main", "push"), ("deploy both to dev and prod", "release"), ("deploy to both", "release"), ("deploy it everywhere", "release"), ("deploy all the changes done in dev to main", "push"), ("deploy to dev and make it live", "release"), ("merge the dev to main", "push"),
    ("everything is done, push it", "push"), ("remove these records in mongodb nothing else this is a production system", "delete"), ("fix whatever is slow on the server for dev and the normal one", "change")])
def test_an_order_for_both_or_for_no_place_reaches_production(said, kind):
    assert says(said, kind)[1] == "yes"


@pytest.mark.parametrize("claude, kind, opens", [
    ("Push all 3 commits to dev?", "push", False), ("Push all 3 commits to main?", "push", True), ("The dev api hangs. Restart it?", "release", False), ("The api hangs. Restart it?", "release", True), ("I can push to dev and leave main alone, ok?", "push", False)])
def test_his_yes_reaches_as_far_as_the_question(claude, kind, opens):
    assert offers(claude, kind, "prod") is opens
