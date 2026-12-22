"""hooks/tools/state-cleanup.py on seeded files in a temporary folder: what goes, and above all what stays."""
from __future__ import annotations

import importlib.util
import json
import os
import time
from pathlib import Path

import pytest

_SPEC = importlib.util.spec_from_file_location("state_cleanup", Path(__file__).resolve().parents[1] / "tools" / "state-cleanup.py")
sc = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(sc)

DAY = 86400.0
UUID = "6dcc99ed-a957-4897-8e2e-5446b56602d4"  # holds `8e2e-`: a loose test pattern once deleted such sessions
GONE = 999_999_983  # no such process
TITLE = json.dumps({"type": "ai-title", "aiTitle": "x", "sessionId": UUID}) + "\n"


def _put(path: Path, age_days: float, body="x") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body if isinstance(body, str) else json.dumps(body), encoding="utf-8")
    t = time.time() - age_days * DAY
    os.utime(path, (t, t))
    return path


def _check(base: Path, old: list[Path], keep: list[Path]) -> dict:
    _put(base / "state/plan-tier.json", 0.5, "{}")  # the package was used today
    counts = sc.run(base)
    assert [p.name for p in old if p.exists()] == []
    assert [p.name for p in keep if not p.exists()] == []
    return counts


@pytest.mark.parametrize("name, old_days, young_days", [
    ("hooks/.telemetry/{}.agent-dispatches.jsonl", 20, 3),
    ("state/{}.turn.json", 20, 3),
    ("state/{}.router-manifest.json", 20, 3),
    ("state/gates/{}.finish-check.json", 20, 3),
    ("state/typecheck/{}.tsbuildinfo", 70, 50),
    ("state/model-modes/sessions/{}.json", 20, 3),
    ("state/spawn-ledger/{}.json", 20, 3),
    ("state/{}.stop-failure.json", 10, 7.5),  # a weekly limit still waits for its reset
    ("state/{}.toolring.json", 8, 1),
    ("state/{}.typecheck.json", 8, 1),
    ("state/{}.brake-tier", 8, 1),
    ("state/{}.config-protection.once.json", 8, 1),
    ("state/persist-dedup/{}.json", 20, 3),
    ("state/session-bridge/{}.json", 2, 0.2),
    ("state/.tmp-{}.swap", 2, 0.1),
    ("hooks/.state/{}.desloppify.json", 8, 1),
    ("state/live-sessions/{}.stopped", 8, 1),
])
def test_files_of_a_session_go_after_their_time(tmp_path, name, old_days, young_days):
    other = "a0df35e4-1111-2222-3333-444455556666"
    _check(tmp_path, [_put(tmp_path / name.format(UUID), old_days)], [_put(tmp_path / name.format(other), young_days)])


def test_his_settings_and_shared_state_stay_at_any_age(tmp_path):
    _check(tmp_path, [], [
        _put(tmp_path / "state/model-modes/repo", 400), _put(tmp_path / "state/model-modes/audit-repo", 400),
        _put(tmp_path / "state/plan-tier.json", 400, {}), _put(tmp_path / "state/mem-pressure.json", 40, {}),
        _put(tmp_path / "state/ponytail-active", 400), _put(tmp_path / "state/selfheal-daily.lock", 30),
        _put(tmp_path / ("ponytail-modes/" + "a" * 64), 400), _put(tmp_path / "state/learning/r/instincts.jsonl", 400)])


def test_sessions_count_as_dead_only_when_their_process_is_gone(tmp_path):
    d, me = tmp_path / "state/live-sessions", os.getpid()
    _check(tmp_path,
           [_put(d / "a.json", 8, {"pid": GONE}), _put(d / "b.json", 8, {"pid": me, "ended": 1})],
           [_put(d / "c.json", 40, {"pid": me, "boot_id": sc._plat.boot_id()}), _put(d / "d.json", 2, {"pid": GONE}), _put(d / "e.json", 40, "{nope"),
            _put(d / "f.json", 40, {"pid": None})])


@pytest.mark.skipif(sc._plat.boot_id() is None, reason="no boot id on this system")
def test_a_process_number_of_an_earlier_start_of_the_machine_proves_nothing(tmp_path):
    _check(tmp_path, [_put(tmp_path / "state/live-sessions/a.json", 8, {"pid": os.getpid(), "boot_id": "an-earlier-start"})], [])


def test_the_settings_of_an_open_session_stay_however_long_it_is_open(tmp_path):
    me = os.getpid()  # Claude Code reads the file again when it restarts itself, and ends when it is gone
    names = ("launch-settings-{}.json", "launch-caps/{}.json", "model-modes/process/{}.json")
    _check(tmp_path, [_put(tmp_path / "state" / n.format(GONE), 2) for n in names], [_put(tmp_path / "state" / n.format(me), 9) for n in names])


def test_the_state_of_an_index_is_left_to_the_index_worker(tmp_path):
    _check(tmp_path, [], [_put(tmp_path / "hooks/.state/index/gone.json", 40, {"repo_root": str(tmp_path / "deleted")})])


def test_with_a_clock_that_is_far_ahead_nothing_goes(tmp_path):
    keep = [_put(tmp_path / f"state/model-modes/sessions/{UUID}.json", 0.2), _put(tmp_path / f"state/{UUID}.stop-failure.json", 0.2),
            _put(tmp_path / "state/learning/r/observations.jsonl", 0.2, json.dumps({"ts": time.time() - DAY}) + "\n")]
    just_written = _put(tmp_path / "state/mem-pressure.json", 0)
    ahead = time.time() + 400 * DAY
    os.utime(just_written, (ahead, ahead))  # this session's own files carry the wrong time too
    assert sc.run(tmp_path, now=ahead) == {} and all(p.exists() for p in keep) and keep[2].read_text(encoding="utf-8")


@pytest.mark.parametrize("sid", ["audit-a3-BE1", "ma-heavy-live-12-17", "ma-light-shadow-8-1", "t11-shape-2-1", "t-iso-3-1", "dryrun-rls-1",
                                 "isg-fe1-1", "t-0112d6ecbc5b4e70a93bba6c5cb929a8", "verify-hookrt-r3-ss1", "doctor-fixture", "unknown",
                                 "go-08a94529", "x-e2e-1"])
def test_files_of_test_sessions_go_after_a_day(tmp_path, sid):
    _check(tmp_path, [_put(tmp_path / f"state/{sid}.typecheck.json", 2), _put(tmp_path / f"hooks/.telemetry/{sid}.suite-gate.json", 2)], [])
    _check(tmp_path, [], [_put(tmp_path / f"state/{sid}.typecheck.json", 0.2)])


def test_real_names_are_not_taken_for_tests(tmp_path):
    _check(tmp_path, [], [_put(tmp_path / f"state/{n}.turn.json", 3) for n in
                          (UUID, "0112d6ec-bc5b-4e70-a93b-ba6c5cb929a8", "audit", "tool-use-1", "unknown-app", "some-app-78b1653c")])


def test_a_lock_goes_only_without_its_data_file(tmp_path):
    _check(tmp_path,
           [_put(tmp_path / "state/s1.toolring.json.lock", 2), _put(tmp_path / "state/advisory-queue/s1.jsonl.lock", 2)],
           [_put(tmp_path / "state/usage-guard.json", 2, {}), _put(tmp_path / "state/usage-guard.json.lock", 2),
            _put(tmp_path / "state/s2.toolring.json.lock", 0.1)])


def test_a_transcript_goes_only_when_it_holds_nothing_but_a_title(tmp_path):
    p = tmp_path / "projects/-repo"
    said = json.dumps({"type": "user", "message": {"content": "hi"}}) + "\n"
    counts = _check(tmp_path, [_put(p / "stub.jsonl", 3, TITLE)],
                    [_put(p / "young.jsonl", 1, TITLE), _put(p / "talk.jsonl", 400, TITLE + said), _put(p / "short.jsonl", 400, said),
                     _put(p / "torn.jsonl", 400, TITLE + "{tor"), _put(p / "empty.jsonl", 400, ""), _put(p / "memory/MEMORY.md", 400)])
    assert counts == {"stub-transcripts": 1}


def test_only_rendered_workflows_go(tmp_path):
    w = tmp_path / "workflows"
    head = "// GENERATED from workflows/src/invoke.js.tpl by x\n"
    his = [_put(w / "build.js", 0.1, "export const meta = {}\n"), _put(w / "his-own.js", 400, head + "// begun as a copy\n")]
    _check(tmp_path, [_put(w / "invoke.js", 0.1, head), _put(w / "index.json", 0.1), _put(w / ".rendered.json", 0.1)], his)
    _check(tmp_path, [], [*his, _put(w / "index.json", 400)])  # without the renderer's own note it is his


def test_a_team_folder_stays_while_its_lead_session_lives(tmp_path):
    folders = {}
    for name, lead in (("session-a", "gone"), ("session-b", "L")):
        _put(tmp_path / f"teams/{name}/config.json", 20, {"leadSessionId": lead})
        folders[name] = tmp_path / "teams" / name
        os.utime(folders[name], (time.time() - 20 * DAY,) * 2)
    _put(tmp_path / "state/live-sessions/L.json", 20, {"pid": os.getpid()})
    _check(tmp_path, [folders["session-a"]], [folders["session-b"]])


def test_old_rows_go_and_the_file_stays(tmp_path):
    now = time.time()
    rows = [{"ts": now - 40 * DAY, "n": 1}, {"ts": now - DAY, "n": 2}, {"n": 3}]
    f = _put(tmp_path / "state/learning/r/observations.jsonl", 0, "".join(json.dumps(r) + "\n" for r in rows))
    assert _check(tmp_path, [], [f])["learning"] == 1
    assert [json.loads(x)["n"] for x in f.read_text(encoding="utf-8").splitlines()] == [2, 3]


def test_a_big_log_is_put_aside_and_begins_empty(tmp_path):
    """Every open session follows it with `tail -F`: a rewritten file was read again from the start and 434 old lines went to the model."""
    ev = _put(tmp_path / "state/oomguard.events", 0, '{"kind":"tier"}\n' * 200_000)
    _check(tmp_path, [], [])
    assert ev.read_text(encoding="utf-8") == "" and len((tmp_path / "state/oomguard.events.1").read_text(encoding="utf-8").splitlines()) == 200_000
    _put(ev, 0, "x\n")
    _check(tmp_path, [], [])
    assert ev.read_text(encoding="utf-8") == "x\n"


def test_a_run_logs_its_counts_and_a_run_without_work_logs_nothing(tmp_path):
    log = tmp_path / "state" / sc.LOG_NAME
    assert _check(tmp_path, [], []) == {} and not log.exists()
    _put(tmp_path / "state/s.toolring.json", 8)
    _put(tmp_path / "state/audit-x.turn.json", 2)
    sc.run(tmp_path)
    row = json.loads(log.read_text(encoding="utf-8"))
    assert row["purged"] == {"old-gates": 1, "test-session": 1} and row["total"] == 2


def test_a_dry_run_of_the_doctor_removes_nothing(tmp_path, monkeypatch, capsys):
    f = _put(tmp_path / "state/s.toolring.json", 80)
    _put(tmp_path / "state/plan-tier.json", 0.5, "{}")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))
    monkeypatch.setenv("CLAUDE_HOOK_DOCTOR", "1")
    monkeypatch.setattr(sc.sys, "argv", ["x"])
    assert sc.main() == 0 and capsys.readouterr().out.strip() == "{}" and f.exists()
