"""A gate costs the same in the tenth hour of a session as in the first, and it overlooks no word of his for that."""
import json
import os
import random
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

HOOKS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HOOKS))
from lib import gate_state, owner_word, transcript_file, transcript_index, transcript_wait, turns  # noqa: E402
from lib.order_words import asks_him  # noqa: E402


@pytest.fixture(autouse=True)
def state(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_HOOK_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setattr(turns, "SMALL", -1)  # the index also for a file of a few lines
    monkeypatch.setattr(transcript_file, "SMALL", -1)


def claude(*blocks, end=False, **more):
    return {"type": "assistant", "message": {"role": "assistant", "content": list(blocks), "stop_reason": "end_turn" if end else "tool_use"}, **more}


def text(words):
    return {"type": "text", "text": words}


def his(words, **more):
    return {"type": "user", "origin": {"kind": "human"}, "promptId": "p1", "message": {"role": "user", "content": words}, **more}


def aside(words):
    return {"type": "attachment", "attachment": {"type": "queued_command", "origin": {"kind": "human"}, "prompt": words}}


def result(call, words="ok", error=False):
    return {"type": "user", "promptId": "p1", "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": call, "content": words, "is_error": error}]}}


CALL = {"type": "tool_use", "id": "toolu_1", "name": "Bash", "input": {"command": "ls"}}
ROWS = (  # every kind of row that a reader looks at, and those that it has to pass over
    lambda n: his(f"deploy it to production {n}"), lambda n: his([text(f"no, dont deploy {n}"), {"type": "image", "source": "x" * 90}]), lambda n: aside(f"also the footer {n}"),
    lambda n: aside([text(f"and the header {n}")]), lambda n: {**result("toolu_9"), "toolUseResult": {"answers": {f"Deploy {n}?": "Yes"}}},
    lambda n: his("[Request interrupted by user]"), lambda n: his([text("[Request interrupted by user for tool use]")]), lambda n: his(f"a skill body {n}", isMeta=True),
    lambda n: his(f"This session is being continued {n}", isCompactSummary=True), lambda n: his(f"<task-notification>{n}</task-notification>", origin={"kind": "task-notification"}),
    lambda n: his(f"brief of an agent {n}", isSidechain=True), lambda n: claude(text(f"I look at it {n}.")), lambda n: claude(text(f"It is built {n}."), end=True),
    lambda n: claude(text(f"It is built {n}. Shall I deploy it to production?"), end=True), lambda n: claude(text(""), end=True), lambda n: claude(CALL), lambda n: claude(CALL, text(f"Working {n}.")),
    lambda n: claude(text(f"words of an agent {n}?"), isSidechain=True, end=True), lambda n: result("toolu_1", "y" * 300), lambda n: {"type": "system", "content": '"assistant" "type":"user"'},
    lambda n: {"type": "api-request", "message": {"role": "user", "content": "said"}})


def line(row, n):
    return json.dumps({"timestamp": f"2026-01-01T{n // 3600 % 24:02}:{n // 60 % 60:02}:{n % 60:02}Z", **row}, separators=(",", ":")).encode() + b"\n"


@pytest.mark.parametrize("seed", range(int(os.environ.get("INDEX_SESSIONS", "60"))))
def test_the_index_answers_like_a_reading_of_the_whole_file(tmp_path, monkeypatch, seed):
    """While the session goes on, with a row that is half written, when the end is taken back and written anew, and when the file is longer than anybody reads.
    `INDEX_SESSIONS=5000` for a big run."""
    dice, path, lines, n = random.Random(seed), tmp_path / "s.jsonl", [], 0
    monkeypatch.setattr(transcript_index, "SLACK", dice.choice((0, 60, 2000)))
    if seed % 2 == 0:
        monkeypatch.setattr(turns, "MAX_BYTES", 5000)
        monkeypatch.setattr(transcript_file, "MAX_BYTES", 5000)
    for _ in range(14):
        if lines and dice.random() < 0.2:
            del lines[-dice.randint(1, len(lines)):]
        for _ in range(dice.choice((0, 1, 3, 25))):
            n += 1
            lines.append(line(dice.choice(ROWS)(n), n))
        half = line(his("half a row"), n)
        path.write_bytes(b"".join(lines) + (half[:dice.randint(1, len(half) - 1)] if dice.random() < 0.3 else b""))
        for limit, asks in ((1, None), (3, None), (80, asks_him)):
            assert turns.messages(path, limit, asks) == turns._messages(transcript_file.lines_back(path), limit, asks)
        assert turns.current_turn(path) == turns._turn(transcript_file.lines_back(path))


def test_a_later_look_reads_only_what_was_added(tmp_path, monkeypatch):
    path, seen = tmp_path / "s.jsonl", []
    path.write_bytes(b"".join(line(row, i) for i, row in enumerate([his("deploy it"), *[result("toolu_1", "z" * 500)] * 400])))
    kind = turns._kind
    monkeypatch.setattr(turns, "_kind", lambda row: seen.append(row) or kind(row))
    assert turns.messages(path, 80, asks_him)[0].text == "deploy it" and len(seen) == 401
    with path.open("ab") as fh:
        fh.write(line(aside("no, not yet"), 500))
    assert [m.text for m in turns.messages(path, 80, asks_him)] == ["no, not yet", "deploy it"] and len(seen) == 402


def test_a_word_that_changed_in_its_place_is_read_as_it_is_now(tmp_path):
    path = tmp_path / "s.jsonl"
    old, new = line(his("yes, deploy it now"), 1), line(his("no, dont deploy it"), 1)
    assert len(old) == len(new)
    rest = b"".join(line(result("toolu_1", "z" * 900), i) for i in range(2, 30))
    path.write_bytes(old + rest)
    payload = {"transcript_path": str(path), "session_id": "s"}
    assert owner_word.asked(payload, "release")
    path.write_bytes(new + rest)
    owner_word._read.cache_clear()
    assert not owner_word.asked(payload, "release")


def test_an_index_of_an_older_version_does_not_count(tmp_path, monkeypatch):
    path = tmp_path / "s.jsonl"
    path.write_bytes(line(his("deploy it"), 1))
    monkeypatch.setattr(turns, "_kind", lambda row: "")
    assert turns.messages(path) == []
    monkeypatch.undo()
    monkeypatch.setenv("CLAUDE_HOOK_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setattr(turns, "SMALL", -1)
    monkeypatch.setattr(turns, "_code", lambda: "the next version")
    assert turns.messages(path)[0].text == "deploy it"


def test_the_result_of_an_old_call_is_searched_once(tmp_path, monkeypatch):
    path = tmp_path / "s.jsonl"
    path.write_bytes(line(claude(CALL), 1))
    payload = {"transcript_path": str(path)}
    assert not turns.went_well(payload, "toolu_1") and not turns.was_run(path, "toolu_1")  # no result yet: that is asked again
    path.write_bytes(line(claude(CALL), 1) + line(result("toolu_1"), 2) + line(result("toolu_2", "the name is already in use"), 3) + line(result("toolu_3", "hook error: no", True), 4))
    answers = [(turns.went_well(payload, call), turns.was_run(path, call)) for call in ("toolu_1", "toolu_2", "toolu_3")]
    monkeypatch.setattr(transcript_file, "lines_back", lambda _path: pytest.fail("read again"))
    assert answers == [(True, True), (False, True), (False, False)] == [(turns.went_well(payload, call), turns.was_run(path, call)) for call in ("toolu_1", "toolu_2", "toolu_3")]


@pytest.fixture
def late(monkeypatch):
    """A clock that writes the next rows into the transcript on its third tick, as Claude Code does a moment after the hook has started."""
    clock = SimpleNamespace(naps=[], path=None, rows=b"")

    def sleep(seconds):
        clock.naps.append(seconds)
        if len(clock.naps) == 3 and clock.rows:
            with clock.path.open("ab") as fh:
                fh.write(clock.rows)
    monkeypatch.setattr(transcript_wait, "time", SimpleNamespace(sleep=sleep, monotonic=lambda: sum(clock.naps)))
    return clock


def judged(path, prompt="p1", call="toolu_judged", **more):
    return {"transcript_path": str(path), "session_id": "s", "prompt_id": prompt, "tool_use_id": call, "tool_name": "Bash", "tool_input": {"command": "x"}, **more}


def test_a_gate_does_not_wait_for_the_call_that_it_judges(tmp_path, late):
    """Its row comes only after the hook has ended, so every deploy, push and commit stood still for two seconds."""
    path = tmp_path / "s.jsonl"
    path.write_bytes(line(his("deploy it"), 1) + line(result("toolu_1", "z" * 3_000_000), 2))  # a picture came after his words
    assert owner_word.asked(judged(path), "release") and late.naps == []


def test_a_gate_waits_for_the_prompt_that_started_the_turn(tmp_path, late):
    late.path = path = tmp_path / "s.jsonl"
    path.write_bytes(line(his("deploy it"), 1) + line(claude(text("Live."), end=True), 2))
    late.rows = line(his("dont deploy it yet", promptId="p2"), 3)
    assert owner_word.refused(judged(path, "p2"), "release") and len(late.naps) == 3


def test_a_gate_waits_for_what_he_said_while_claude_was_at_work(tmp_path, late):
    late.path = path = tmp_path / "s.jsonl"
    path.write_bytes(line(his("deploy it"), 1) + line(claude(CALL), 2))
    transcript_wait.heard(judged(path, prompt="p1") | {"prompt": "no,  dont deploy it yet"})
    late.rows = line(aside("no, dont deploy it yet"), 3)
    assert owner_word.refused(judged(path), "release") and len(late.naps) == 3
    assert owner_word.refused(judged(path, call="toolu_next"), "release") and len(late.naps) == 3  # it is there: the next call goes on at once


def test_an_aside_that_he_took_back_holds_nothing_up_for_long(tmp_path, late):
    path = tmp_path / "s.jsonl"
    path.write_bytes(line(his("deploy it"), 1) + line(claude(CALL), 2))
    transcript_wait.heard(judged(path) | {"prompt": "wait"})
    for i in range(6):
        transcript_wait._came.cache_clear()
        assert owner_word.asked(judged(path, call=f"toolu_{i}"), "release")
    assert sum(late.naps) < (transcript_wait.TRIES + 0.5) * transcript_wait.LATE_S


def test_the_prompt_hook_tells_an_aside_from_a_new_prompt(tmp_path):
    import prompt_hook
    path = tmp_path / "s.jsonl"
    path.write_bytes(line(his("build the page"), 1) + line(claude(CALL), 2))
    said = {"session_id": "s", "transcript_path": str(path), "cwd": str(tmp_path)}
    prompt_hook.facts({**said, "prompt": "now the footer", "prompt_id": "p2"})
    assert not gate_state.load("s", "heard").get("aside")
    prompt_hook.facts({**said, "prompt": "not in blue", "prompt_id": "p1"})
    assert gate_state.load("s", "heard")["aside"]
    prompt_hook.facts({**said, "prompt": "now the header", "prompt_id": "p3"})
    assert not gate_state.load("s", "heard")["aside"]
    prompt_hook.facts({**said, "prompt": "no, wait", "prompt_id": "p3"})  # at once, before a row of that turn is written
    assert gate_state.load("s", "heard")["aside"]


def test_the_index_holds_no_word_of_his(tmp_path):
    path = tmp_path / "s.jsonl"
    path.write_bytes(line(his("the password is hunter2"), 1))
    assert turns.messages(path)[0].text and "hunter2" not in gate_state.path("s", "rows").read_text(encoding="utf-8")
    assert transcript_index.TAIL
