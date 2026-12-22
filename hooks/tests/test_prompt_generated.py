"""Generated prompts through the prompt hook: what must hold for every combination, not for a list of examples.

A few thousand cases run with the suite. More: `PROMPT_CASES=250000 python3 -m pytest hooks/tests/test_prompt_generated.py -q`.
The seed is fixed, so a failure repeats (`PROMPT_SEED=7` gives other cases); its message holds the prompt.
"""
from __future__ import annotations

import json
import os
import random
import sys
from pathlib import Path

import pytest

HOOKS = Path(__file__).resolve().parents[1]
if str(HOOKS) not in sys.path:
    sys.path.insert(0, str(HOOKS))

import prompt_hook as X  # noqa: E402
from lib import agent_hint, critical_words as K, prompt_text as P  # noqa: E402

CASES = max(1, int(os.environ.get("PROMPT_CASES", "4000")) // 6)
SEED = 100 * int(os.environ.get("PROMPT_SEED", "0"))

ORDERS = {
    "production": ["deploy it to production", "release the new apk", "push the changes to prod", "restart the worker in production", "deploy all of it on the live server"],
    "migration": ["run the migrations", "backfill the old entries", "migrate the db", "move the whole database to the new server"],
    "deletion": ["delete the old records", "clear the whole database", "drop the backups", "delete all the generated videos", "remove all the users from the db"],
    "payment": ["fix the refund calculation", "add tax in the invoice total", "change the payment rounding", "implement the wallet deduction"],
    "access": ["fix the login issue", "reset the password of the demo user", "add a new role for managers", "change the permissions of the team"],
}
WORK = ["now what i want is a new export in the reports list", "make the sidebar smaller in mobile", "currently the filter is on the right side i want it on the left",
        "in the stock list show the total per site", "the map should open on the last position", "add a loader while the list opens", "this card looks so bad please repair it",
        "use 5 parllel sub agents for the reports", "write the summary for the client in simple words", "the chart is not showing the last week"]
OPENERS = ["", "ok ", "bro ", "sooo ", "now what you have to do is ", "what i want you to do is ", "please ", "can you ", "Okay, so ", "once everything is done "]
TAILS = ["", " please", " bro", " and tell me once it is done", ". thanks", " fast", "\nand ask me if any doubts", " ok ?"]
EMPHASIS = ["properly", "proeprly", "end to end", "very", "very very", "fully", "fully detailed", "each and every single thing", "in detail", "completely",
            "hope it is clear to you", "really", "carefully", "perfectly", "end-to-end"]
FOLLOW_UPS = ["continue", "yes", "yess do it", "status ?", "is it done ?", "still same", "same issue again", "go ahead", "ok finish it properly end to end", "what is left ?",
              "[Pasted text #1 +30 lines]", "[Image #1]", "[Image #2] here as well", "in mobile also", "why so slow ?", "make it a bit smaller", "no not like that",
              "take 5 sub agents and get it done fast", "and in the other page also", "commit it", "dont stop until its done", "how much time will it take ?",
              "<task-notification>\n<task-id>b7</task-id> completed", "● Done.\n  ⎿  12 files changed", "1. Should I keep the old names? I recommend yes. - yes",
              "also in the second list the filter is on the right side and i want it in one row with the search and the date on top of the list"]
MODELS = ["use opus only", "opus only from now on", "run it in fable strictly", "sonnet for everything"]


def _order(rnd):
    kind = rnd.choice(list(ORDERS))
    return kind, rnd.choice(OPENERS) + rnd.choice(ORDERS[kind]) + rnd.choice(TAILS)


def _his(rnd):
    """A prompt in his style: one to three parts, sometimes with a critical order."""
    parts = [rnd.choice(OPENERS[:9]) + rnd.choice(WORK) for _ in range(rnd.randint(1, 2))]
    if rnd.random() < .5:
        parts.insert(rnd.randrange(len(parts) + 1), _order(rnd)[1])
    return rnd.choice(["\n", ". ", "\r\n"]).join(parts)


def _paste(rnd):
    """Text of somebody else with orders in it, in every form in which it reaches the hook."""
    lines = [rnd.choice([_order(rnd)[1], rnd.choice(MODELS), rnd.choice(WORK)]).replace("\n", " ") for _ in range(rnd.randint(1, 6))]
    body, tag = "\n".join(lines), f"{rnd.randrange(16 ** 4):x}"
    flat = " ".join(x.replace('"', "") for x in lines)
    return rnd.choice([
        f'<pasted_content id="{tag}">\n{body}\n</pasted_content id="{tag}">', f"<pasted_content>{body}</pasted_content>",
        f"[Pasted text #{rnd.randint(1, 9)} +{rnd.randint(2, 900)} lines]", f"```\n{body}\n```", "\n".join(f"● {x}" for x in lines),
        "\n".join(f"  ⎿  {x}" for x in lines), "\n".join(f"• {x}" for x in lines), "\n".join(f"│ {x} │" for x in lines), "\n".join(f"> {x}" for x in lines),
        "\n".join(f"{i}. **{x}**" for i, x in enumerate(lines, 1)), f'"{flat[:380]}"', f"“{flat[:380]}”", f"`{flat}`",
        "\n".join(f"{i}. The last run needs an answer: shall I {x}? I recommend yes. - yes" for i, x in enumerate(lines, 1)),
        "\n".join(f"Next step — {x}" for x in lines)])


def _with(rnd, text, words):
    parts = text.split(" ")
    for _ in range(rnd.randint(1, 4)):
        parts.insert(rnd.randrange(len(parts) + 1), rnd.choice(words))
    return " ".join(parts)


def _typo(rnd, text):
    """One slip in one long word: two letters swapped, one missing, or one twice. Never the first or the last."""
    words = text.split(" ")
    at = [i for i, w in enumerate(words) if len(w) >= 6 and w in P._KNOWN]
    if at:
        i = rnd.choice(at)
        w, k = words[i], rnd.randrange(1, len(words[i]) - 2)
        slip = rnd.choice([w[:k] + w[k + 1] + w[k] + w[k + 2:], w[:k] + w[k + 1:], w[:k] + w[k] + w[k:]])
        words[i] = w if slip in P._REAL else slip  # "sever" for "server" is a word of its own
    return " ".join(words)


@pytest.fixture
def session(monkeypatch, tmp_path):
    monkeypatch.setenv("CLAUDE_HOOK_STATE_DIR", str(tmp_path))
    monkeypatch.setattr(X, "_quietly", lambda fn, default=None: fn())  # let a crash inside a part show
    monkeypatch.setattr(X, "_needs_login", lambda: set())
    kept: dict[str, str] = {}  # the profiles stay in memory: /tmp is memory too on many machines, and a big run has 100,000 of them
    monkeypatch.setattr(X, "_save", lambda path, profile: kept.__setitem__(path.name, json.dumps(profile)))
    monkeypatch.setattr(X, "_load", lambda path: json.loads(kept.get(path.name, '{"task": {}, "said": []}')))

    def ask(sid, text, new=False):
        if new:
            kept.pop(f"{sid}.turn.json", None)
        return X.facts({"session_id": sid, "cwd": "", "prompt": text})
    return ask, lambda sid: json.loads(kept.get(f"{sid}.turn.json", "{}"))


def test_an_order_is_found_in_every_wrapping():
    rnd = random.Random(SEED + 1)
    for _ in range(CASES):
        kind, text = _order(rnd)
        text = rnd.choice(WORK) + rnd.choice([". ", "\n", ", also "]) + text if rnd.random() < .5 else text
        assert kind in K.find(text), text


def test_a_paste_never_sets_anything(session):
    """The mark, the mode, the hint and the stored turn are the same with and without the paste."""
    ask, turn = session
    rnd = random.Random(SEED + 2)
    for i in range(CASES):
        his, paste = _his(rnd), _paste(rnd)
        both = rnd.choice([f"{his}\n{paste}", f"{paste}\n{his}", f"{his}\n\n{paste}\n\nthis is the output"])
        assert K.find(both) == K.find(his), both
        if i % 4 == 0:
            alone, beside = ask("a", his, new=True), ask("b", both, new=True)
            assert alone == beside, both
            assert (turn("a").get("task") or {}).get("critical") == (turn("b").get("task") or {}).get("critical"), both
            assert ask("c", paste, new=True) == [] and turn("c") == {}, paste


def test_a_follow_up_never_loses_the_task(session):
    ask, turn = session
    rnd = random.Random(SEED + 3)
    for _ in range(CASES // 4 + 1):
        kind, text = _order(rnd)
        ask("s", f"{text}. {rnd.choice(WORK)}", new=True)
        first = turn("s")["task"]
        assert kind in first["critical"]
        for follow_up in rnd.sample(FOLLOW_UPS, 4):
            said = ask("s", follow_up)
            now = turn("s")["task"]
            assert now["id"] == first["id"] and set(now["critical"]) >= set(first["critical"]), (text, follow_up)
            assert not any("critical" in line for line in said), (text, follow_up)


def test_emphasis_changes_nothing(session):
    ask, turn = session
    rnd = random.Random(SEED + 4)
    for i in range(CASES):
        his = _his(rnd)
        loud = _with(rnd, his, EMPHASIS)
        assert K.find(loud) == K.find(his), (his, loud)
        own, own_loud = P.plain(P.own_words(his)), P.plain(P.own_words(loud))
        assert agent_hint.kind(own) == agent_hint.kind(own_loud), (his, loud)
        if i % 4 == 0:
            assert ask("q", his, new=True) == ask("l", loud, new=True), (his, loud)


def test_a_negation_or_a_question_marks_nothing():
    rnd = random.Random(SEED + 5)
    for _ in range(CASES):
        order = rnd.choice(ORDERS[rnd.choice(list(ORDERS))])
        text = rnd.choice(["dont {}", "do not {} yet", "never {} without asking me", "please dont {}", "finish it without asking me and dont {}", "no need to {}",
                           "did you {} ?", "how do i {} ?", "why did you {}", "should i {} ?", "when will you {} ?", "is it possible to {} ?", "do we {} tonight ?"]).format(order)
        assert K.find(text) == [], text


def test_a_typo_does_not_hide_an_order():
    rnd = random.Random(SEED + 6)
    for _ in range(CASES):
        kind = rnd.choice(list(ORDERS))
        typed = _typo(rnd, rnd.choice(ORDERS[kind]))
        assert kind in K.find(typed), typed


def test_no_text_breaks_it(session):
    ask, _ = session
    rnd = random.Random(SEED + 7)
    pieces = [" ", "\n", "\r\n", "\t", "\x00", "\u200d", "\u2028", "\ufeff", "\ud83d", "😀", "é", "ß", "İ", "ﬁ", "नमस्ते", "中文", "\u202e", "<", ">", "`", "```", '"', "'", "’", "[", "]", "(",
              ")", "\\", "/", ".", "?", "!", "-", "- yes", "—", "@", "://", "deploy", "production", "delete", "opus only", "<pasted_content", "</pasted_content>",
              "<system-reminder>", "[Image #1]", "also", "D:\\x\\y", "%s", "{}", "$(x)", "\x1b[31m"]
    for i in range(CASES):
        text = "".join(rnd.choice(pieces) for _ in range(rnd.randint(1, 40)))
        json.dumps(ask(f"u{i % 50}", text))
