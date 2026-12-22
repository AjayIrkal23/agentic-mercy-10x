# `hooks/tools/`

Programs beside the hooks: started by the dispatcher in the background, by the doctor, or by systemd.

| File | Role |
|---|---|
| `link-doctor.py` | runs every link of `dispatch.config.json` once. The dispatcher skips a crashed link, so only this shows a dead hook |
| `state-cleanup.py` | removes old state at session start; `--table` prints what goes and when. A new file per session under `state/` needs a row there |
| `memwatch.py` | the memory guard, a systemd user service on Linux; elsewhere it says `unsupported` and ends. Its parts are `../lib/memwatch_*.py`; a new file it loads belongs in `CODE` of `installer/oomguard_unit.py`, or the service keeps running old code. Rehearse with `--once --dry-run --proc-root <fixture>`. [`../../docs/OOM-GUARD.md`](../../docs/OOM-GUARD.md) |
| `oomguard/` | templates of the systemd units |

None of them may hold up a session. Under `CLAUDE_HOOK_DOCTOR=1` they change nothing.
