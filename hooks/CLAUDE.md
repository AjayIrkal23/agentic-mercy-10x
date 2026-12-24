# `hooks/`

What runs around Claude's work: checks before a call, facts after it, the finish check, and the start of background jobs. How an event becomes an
answer, and how to add a link: [`README.md`](README.md).

| File | What it is for |
|---|---|
| `dispatch.py`, `dispatch.config.json` | one process per event; it runs the links of that list inside itself |
| `dangerous-bash-gate.py`, `gate_win.py` | commands that destroy something or start a server or a watcher; the Windows spellings |
| `production-gate.py` | changes to live services and other machines; secrets that would be printed or sent |
| `settings-protection-gate.py` | files that grant permissions or wire these hooks |
| `write-gate.py` | secrets files, live keys, lint configs |
| `shell-write-gate.py` | a source file written through the shell, once per agent: rules with `paths:`, folder notes and the checks after an edit come only with Read, Edit and Write |
| `commit-gate.py`, `commit_docs_check.py` | commits by agents, a push to a live branch without his word, any push or commit after his "dont push" or "dont commit", secrets and missing docs in a commit; reading git commands in any shell |
| `search-gate.py` | a symbol searched as text in a completely indexed repository, once per agent |
| `hookify-gate.py` | a repository's own rules, `.claude/hookify.*.local.md` |
| `prompt_hook.py`, `prompt_hook.config.json` | each prompt: model mode, critical mark, running task (`state/<session>.turn.json`); at most three facts |
| `finish-check.py`, `run_contained.py` | Stop: the project's own checks, and the open items of the task list |
| `opus-guard.py`, `workflow-model-guard.py`, `model-policy.json` | model and effort of every subagent: [`../docs/MODEL-ROUTING.md`](../docs/MODEL-ROUTING.md) |
| `subagent-context.py`, `ui-quality-autorun.py` | what a new agent is told; one measurement of the pages an agent built |
| `after-write.py`, `memory-note.py`, `tool-failure-hint.py` | facts after a write, before heavy work at critical memory, after a failed call |
| `session-start.py`, `session-breadcrumb.py` | the facts of a new session; where the last one ended |
| `session-ledger.py`, `stop-failure-log.py` | which sessions are alive, and a word to him and to Claude when one conversation is open twice; a stop on a usage limit with its reset time |
| `index-lifecycle.py`, `jcodemunch_launcher.py`, `graphify_launcher.py` | what changed for the indexes; the start of two servers |
| `plan-tier-detect.py` | the plan of this login |
| `memwatch-ensure.py`, `memwatch.config.json` | starts the memory guard; its thresholds |
| `skills-sources.json`, `skills-provenance.json` | third-party skills: source, licence, our changes; the hashes, written by `scripts/vendor_skill.py` |

## Traps

- No text that Claude loads (a hook line, a rule, an agent, a tool description, a schema field) asks for reasoning or thoughts to be written
  out: the API's `reasoning_extraction` safeguard ends the answer. Ask for the result, the evidence or a short explanation.
- A link shares its process with the others: a signal handler, a changed folder or a module variable meets the next link. Nothing stops a link that hangs
  except the timeout of the whole event.
- A crashed link is logged and skipped, so a dead hook looks like a silent one. `tools/link-doctor.py` shows the difference.
- `stop` and `stop-checks` run at the same moment in two processes. Each keeps its own state file.
- `PowerShell` and `Monitor` are shell tools like `Bash` (`tool_compat.py`), and a path can hold `\`.
- The patterns of `dangerous-bash-gate.py` and `lib/live_change.py` are linear: a check that takes too long is a check that is off. A new pattern goes into
  `tests/test_gate_redos.py` and `tests/test_gate_equivalence.py`, or into `tests/test_live_change.py`, and real commands are replayed for false alarms, the usual failure.
- `permissionDecision: "ask"` puts a question on the screen and the session waits for it, also when it bypasses permissions; a headless run refuses it. Work that runs
  while he is away hangs on it until he is back. So ask only while he is there (`turns.is_there`), and otherwise deny with a reason and a way to open it. `lib/owner_word.py` has
  both, and remembers his click for the running task (`answer`, `ask`, `clicked`): 48 refusals in five days stood in the middle of work that he had ordered.
- A gate that fails closed denies on every exception, so feed it odd input: an empty step, half a quote, a NUL, a folder where a file should be.
- `command_re` sees the text of a command, not where its words lead; `near_config` adds that look (`dispatch.py`). The look runs in the dispatcher itself, where
  an exception refuses every shell call. The settings gate then resolves what no word names: patterns, `find … -delete`, names that the line sets itself or gets through a
  pipe (`lib/reached.py`). A tool of a server that writes a file by a path of its own (`filePath`) goes into `tools` of `settings-protection-write`.
- A gate may get one command several times (`opens`, `_views` in `dispatch.py`), and `as_written` in the payload marks the further readings. What it keeps for a session, a second look or what
  the session has made, belongs to the command as written, or he is refused twice for one thing.
- A program that starts another one, as `sudo` or the package's `mercy-run`, is named in `_CARRIERS` of `lib/shell_steps.py`. Code that reads raw words has a list
  of its own: `_WRAPPERS` and `_WRAP_SKIP` in the danger gate, `_WRAPPERS` in the settings gate, `_BEFORE` in `lib/shell_writes.py`, `SKIP_WORDS` in
  `lib/secret_prints.py`, `HEAVY` in `memory-note.py`, and `WRAPPERS` of the mod (`mods/mercy/hooks/lib/shell.ts`).
- A command of the user's project starts only through `lib/turn_env.sh`. Test runners that crash leave workers without a parent: one Vitest worker took
  100 MB more every second, and four of them froze a PC.
- `index-lifecycle.py` only notes events. `lib/index_build.py` compares each index with the disk, so a lost event costs nothing. State and coverage are in
  `.state/index/<repository>.json`; delete that file to start over.
- `jcodemunch_launcher.py` replaces seven functions inside the server, two of them in `lib/nearest_config.py`; one is the server's only way to git, so that a folder
  without git is read off the disk. After an upgrade of jcodemunch run it with `--check`, which names what does not fit. A server starts in his open project,
  which somebody else may have written, so nothing is started with `python -m` or `-c` there without `-I` or `PYTHONSAFEPATH`.
- A hook runs in that project too, and many programs read settings from the folder they start in. git starts programs that the repository names, so it goes through
  `lib/safe_git.py`. A background process starts in this folder and without the project's variables (`platform.spawn_worker`). Everything else gets `cwd` or its own
  settings file. Repositories that hold a marker program for each case: `tests/test_safe_git.py`, `tests/test_background_start.py`.

Children: [`lib/`](lib/CLAUDE.md) · [`tools/`](tools/CLAUDE.md) · [`tests/`](tests/CLAUDE.md)
