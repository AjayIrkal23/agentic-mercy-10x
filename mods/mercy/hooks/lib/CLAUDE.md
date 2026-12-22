# `lib/`

Pure functions without `$`, tested without an engine. Only `runtime.ts` holds state (`rt`, one copy per process).

| File | What it decides |
|---|---|
| `runtime.ts` | options, `rt`, timers, health of the features, `ui()` |
| `modelcaps.ts` | the routing rules, same table of cases as `hooks/lib/model_mode.py`, `task_score.py` and `spawn_ledger.py` |
| `effort.ts` | levels of effort, and which one a workflow script names for an agent |
| `standing.ts` | what his words set for the session, out of the file that `hooks/lib/model_state.py` keeps |
| `placed.ts` | what is known of an agent that was started, and whether somebody named the level of its request |
| `brain.ts`, `storekeys.ts` | what is kept per repository, and when old entries of `$.store` go |
| `ledger.ts` | what happened in this session |
| `resume.ts` | when a stopped turn may go on, and what Claude Code says about its own wait (Python twin for sessions that crashed: `hooks/lib/limit_resume.py`) |
| `commands.ts`, `toolkinds.ts` | what a shell command does |
| `shell.ts`, `scan.ts`, `winshell.ts` | words, segments, Windows launchers |
| `evidence.ts` | whose exit status a command returns: `npm test \| tail` proves nothing, and exit code 1 of a `pgrep` at the end is no failure |
| `tools.ts`, `os.ts`, `paths.ts`, `hostconfig.ts` | shell tools, the one OS switch, paths, interpreter from the rendered settings |
| `gitenv.ts` | the variables for every start of git, so that it runs no program that the open repository names; same rule as `hooks/lib/safe_git.py` |
| `secrets.ts` | whether a text holds a key or a password: no note and no known command may, because later sessions show them |
| `specs.ts` | names and texts of tools and commands, the `spawnText` replacement |
| `filetools.ts` | Claude Code's advice to edit files in the shell out of its mode notice, and the rule for files into the shell tool's text |
| `standup.ts` | the daily standup and the cards |
| `deck.ts`, `probes.ts` | parsers for git, CI and the memory state; sound and quiet rules |
| `views.ts`, `deckviews.ts`, `snap.ts`, `format.ts` | rows and texts; the features only draw them |
| `winalerts.ts` | sound and notification commands per OS |

`modelcaps.ts` and `effort.ts` import nothing but types: `hooks/tests/test_model_cases.py` loads them in plain Node, which does not find a file without its ending.
