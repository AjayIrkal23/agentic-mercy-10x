"""lib/critical_words.py: an order that is hard to undo is marked, a mention is not. Examples are paraphrased."""
from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest

HOOKS = Path(__file__).resolve().parents[1]
if str(HOOKS) not in sys.path:
    sys.path.insert(0, str(HOOKS))

from lib import critical_words as K  # noqa: E402

ORDERS = [
    ("once everything is done deploy it in prodution end to end properly", ["production"]),
    ("push all the changes together in dev and prod", ["production"]),
    ("on prod just restart the worker", ["production"]),
    ("dont wait for the slow build only push the newest fixes to production", ["production"]),
    ("now go live", ["production"]),
    ("fix the filter drawer and release it", ["production"]),
    ("apply the migrations and push to git main", ["migration"]),
    ("make sure to run whatever migrations are missing", ["migration"]),
    ("please fix it and backfill the old entries", ["migration"]),
    ("they gave us 30 mins downtime, move all the data from the old server to the new vps", ["migration"]),
    ("clear the whole database i will upload it again", ["deletion"]),
    ("what you have to do is remove all the zones from the db", ["deletion"]),
    ("delete all the old ai generated videos they take a lot of space", ["deletion"]),
    ("can you delete the old containers ?", ["deletion"]),
    ("stop the old one and remve it from mongo", ["deletion"]),
    ("the refund goes twice, fix the refund calculation", ["payment"]),
    ("i want to add gst in invoice generation", ["payment"]),
    ("fix the login issue with capital letters", ["access"]),
    ("users get the old account when they sign in with otp. please fix it", ["access"]),
    ("add an admin login for the new manager", ["access"]),
    ("reset the password of the demo user", ["access"]),
    ("migrate the db and deploy it to production", ["production", "migration"]),
]

NOT_ORDERS = [
    "the production site is slow today",                       # a mention
    "is it deployed to production ?", "did you run the migrations", "why was the table deleted",
    "how do i deploy this to production ?",                    # questions
    "dont deploy to production", "do everything in dev, never touch prod", "commit it without running the migrations",
    "make the change but dont delete the old records",         # negations
    "users can delete their own draft", "when the admin deletes a row show a toast",
    "it should ask before it deletes the entry",               # a feature he describes
    "make the login page more attractive", "the payment card looks so bad fix the colours",
    "change the text of the delete button",                    # a look
    "remove this section", "remove the image from the hero", "remove the two columns from this table",
    "hope everything is clear, use the same card as the home page",
    "make sure the invoice pdf opens", "deploy it to dev", "push to git", "run the tests",
    "read the data from production and compare it with dev",
    "add a loader in the export page", "yes do it", "continue", "status ?", "",
]


@pytest.mark.parametrize("prompt, kinds", ORDERS)
def test_an_order_is_marked(prompt, kinds):
    assert K.find(prompt) == kinds


@pytest.mark.parametrize("prompt", NOT_ORDERS)
def test_a_mention_a_question_a_negation_a_feature_and_a_look_are_not(prompt):
    assert K.find(prompt) == []


def test_the_order_is_found_deep_inside_a_long_dictated_prompt():
    talk = "Okay, so currently the reports page shows the entries in a list and the client wants to see the totals as well. "
    prompt = talk * 90 + "Also, when all of it works, please deploy it to production. " + talk * 90
    assert len(prompt) > 15_000 and K.find(prompt) == ["production"]


def test_one_message_with_several_tasks_gets_every_kind():
    assert K.find("1. make the sidebar smaller\n2. delete the duplicate records in the db\n3. why is the map blank\n"
                  "4. change the role permissions for managers\n5. release the new apk") == ["production", "deletion", "access"]


@pytest.mark.parametrize("flood", ["fix the " * 40_000, "delete " * 40_000, "do it on prod " * 20_000 + "?", "a" * 300_000, "remove all " * 30_000])
def test_a_flood_costs_no_more_than_its_length(flood):
    plain = ("check the page " * (len(flood) // 15 + 1))[:len(flood)]
    K.find(plain)
    t0 = time.perf_counter()
    K.find(plain)
    t1 = time.perf_counter()
    K.find(flood)
    assert time.perf_counter() - t1 < 15 * (t1 - t0) + 0.5
