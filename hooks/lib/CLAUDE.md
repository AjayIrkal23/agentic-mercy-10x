# `hooks/lib/`

What several hooks need. Standard library only, no work at import time.

| Module | What it knows |
|---|---|
| `platform.py` | everything that differs between systems: folders, processes, file writes, locks, memory, notifications |
| `repo_context.py`, `code_files.py` | the repository of a path; what counts as code, and which folders are never indexed |
| `safe_git.py` | how our own code starts git: none of the programs that a repository's own settings name |
| `turns.py`, `transcript_file.py`, `transcript_index.py`, `transcript_wait.py` | the owner's messages and the current turn, from the transcript; its rows from the end and what came of a call; where his words stand in it, so that only what is new is read; until his newest word is written |
| `typed_text.py`, `prompt_text.py` | what he typed and what he only pasted; his own words in normal spelling, without quotes and lines of Claude |
| `live_words.py`, `verb_use.py`, `bans.py`, `on_hold.py`, `places.py`, `order_verbs.py`, `order_words.py`, `answers.py`, `order_scope.py`, `owner_word.py`, `git_bans.py` | is a sentence about something that runs or keeps data, or about a page; is its verb an order, or part of a complaint, a doubt or a feature's name; is it forbidden; is it on hold, for another day, or waiting for his ok; does it mean dev or production; the verbs of each kind of change; what it orders; "1 yes 2 no" point by point; does the order reach what the call works on; did he order this kind of change for the running task, with his words or a click; "dont push" and "dont commit" where no word is needed else. Together they open the gates |
| `live_change.py`, `admin_tools.py`, `databases.py`, `db_address.py`, `http_calls.py`, `dev_target.py`, `push_target.py`, `run_files.py`, `shell_steps.py`, `gate_words.py` | what a command changes elsewhere, and which level it is; programs that manage a machine or an account, and which of their calls only read; what a command changes in a database there; where that database is, by the project's `.env`; what a request changes at a hosting service, or tells people; whether every target of a deploy is named dev; which branch a push lands on; the script files a line runs; the steps of a line, each from its program on (`A=b sudo timeout 30 git push`), and where a statement is over; what the gate says to him and to the model |
| `package_runners.py` | the readings of a command that runs a line in quotes (`npx -c '…'`, `bash -c '…'`, `npx "prisma@^5"`), for `opens` in the list of links; which hosting tool a package runner starts |
| `secret_prints.py`, `own_files.py` | would a command show the values of secrets, or send them away; what an agent made itself, which it may delete without a second look |
| `reached.py` | what a step reaches without naming it: the files of a pattern, the values of a loop or a variable, what a pipe or `$( )` hands over, what `find … -delete` takes out of the configuration folder, the folder behind `-t`, and the words beside a redirect |
| `shell_writes.py`, `scripted_writes.py` | the files that a shell command names itself as the ones it writes, read as its shell reads it; the same for a Python or JavaScript program in it |
| `critical_words.py`, `agent_hint.py` | an order that is hard to undo; the optional agent line, off by default |
| `model_*.py`, `task_score.py`, `workflow_script.py` | model and effort: the rule (`model_mode.py`), what is stored (`model_state.py`, `model_pin.py`), when it is over (`model_ends.py`) and its way into the session id that comes after `/clear` (`model_carry.py`); his words in one form (`model_words.py`), their clauses and which of them are known (`model_clauses.py`), and the orders in them that cannot be misread (`model_orders.py`), noted per prompt (`model_intent.py`); what the lead hears (`model_lines.py`); critical briefs, workflow scripts |
| `spawn_ledger.py`, `plan_tier.py`, `usage_guard.py` | whose work failed; the plan of this login; is a rate window nearly used up |
| `turn_evidence.py`, `turn_checks.py`, `turn_types.py`, `turn_links.py`, `turn_env.py`, `task_items.py` | finish check: what the turn changed and ran; the project's own checks; the type check, with the callers of a changed package; who uses a changed file, which tests belong to it, who else is changing files; the room, tools and containment; the open items of a task |
| `gate_state.py`, `breadcrumb.py`, `hook_telemetry.py` | small files per session; the line about the last session; the log |
| `twin_session.py` | one conversation open in two processes: is the first one still that program, where it is open, and what the second one is told |
| `hookify_rules.py`, `secret_text.py`, `scrub.py` | rules of a repository, untrusted input with hard limits; what a live key looks like, the one list of shapes; keys out of a log, by the same list |
| `coverage.py`, `shards.py`, `mcp_ids.py` | what the indexes hold and how far they reach; which files count and how a large repository is cut; the repository of a path |
| `index_build.py`, `index_run.py`, `index_symbols.py`, `index_docs.py`, `index_summaries.py`, `tool_env.py` | the background worker; how an engine is started, capped and ended; its steps; the Python inside an installed tool |
| `codesearch.py`, `importers.py`, `import_paths.py`, `package_map.py`, `dox.py` | search without an index; what leads to a file; what an import path can mean; which package depends on which; folder notes that are too long |
| `nearest_config.py` | makes the jcodemunch server follow the nearest tsconfig, with the rule in `import_paths.py` |
| `memwatch_sample.py`, `memwatch_levels.py`, `memwatch_victims.py`, `memwatch_sessions.py`, `memwatch_ladder.py`, `memwatch_journal.py`, `memwatch_actions.py`, `memwatch_clerk.py` | the memory guard, in the order it works: look, level, who may go, which session is idle, the next step, what others killed, doing it, writing it down. The service is `../tools/memwatch.py` |
| `memwatch_state.py`, `oomguard_config.py`, `session_notices.py`, `limit_resume.py` | its state file and local settings; what background work did; when a stopped session may go on |
| `impeccable_engine.py` | the installed page detector; it never downloads |

## Traps

- `~` is a ceiling for the walk up to `.git`, not a repository: some machines have a stray `~/.git`.
- `turn_evidence.py`: Claude Code lists every file that changed while a shell command ran, and four of five were another session's work. A command that went to
  the background has no result in the transcript, and an exit code may belong to another step: unknown, not failed.
- `turn_env.room()`: two lock files can be one file under two names, and a process that locks both blocks itself.
- `prompt_text.py`: his long prompts wrap with an indent, so an indent alone does not make a line Claude's. `critical_words.py`: "what you have to do is" and
  "once X is done" are orders. After a change to either, run `scripts/prompt_replay.py`.
- `owner_word.py`: his answer to a form is a message of his, and the question before it is Claude's: it can say what "yes" means, never give the order. After a change replay real
  sessions: a word too wide opens a server, one too narrow stops his work with a question.
- `bans.py`: a verb pattern with a gap (`do .. deploy`, `make .. public`) swallows a "not", so whatever turns a verb into an order asks `ban_at` first. A new way to order something goes into
  `WAYS` in `../tests/test_bans.py`, which meets every ban word there.
- `on_hold.py`, `verb_use.doubted`: "ask" is no ban. It closes older orders, but a gate may put its question. A ban holds in its clause, a condition in the whole sentence ("wait for my yes, then deploy"). A new
  way to hold something back goes into `../tests/test_on_hold.py`, which meets it with every order; turn real orders of his into such sentences by lot to find the next one.
- `verb_use._ORDERS_TO`: "to deploy" is an order only behind the words listed there. They are the ones that stood in front of it in his prompts; a new one costs a question until it is in the list.
- `typed_text.py`: a gate that asks what he said reads this, never the raw message: a mail he pasted opened a deletion on production. The two tags of a paste carry the
  same random id, so only that closing tag ends it.
- `turns.py`: Claude Code writes the transcript a moment after a hook has started. A gate that asks what he said takes `turns.transcript(payload)`, not the path in the payload: with
  the real program and a fast answer his "deploy it" was missing, and so was his "don't deploy it yet". The call that is judged is written only after the hook, so waiting for it
  always takes the whole two seconds.
- `transcript_index.py`: what `turns._kind` leaves out must change nothing for `_messages` and `_turn`. After a change to one of the three run `INDEX_SESSIONS=5000` with
  `../tests/test_transcript_index.py`. A reader with another question reads the file itself (`lines_back`).
- `live_change.py`: what looks like a command may be a text, and the other way round (`ssh h 'bash -s' < x.sh`). `sudo`, `timeout`, `docker exec` and the like stand in front of the
  program, which is why it works on steps. A `python3 - <<'E'` that rewrites a source file may hold any statement as a text: `run_files.without_edits` takes it out, but only when
  it loads nothing beside the file and text parts of the standard library.
- The tables of harmful calls (`live_change.py`, `admin_tools.py`, `dangerous-bash-gate.py`) are never complete: three lists written before the first look had 19, 30 and 42 of 100 open. A new form goes into
  the table of its program, with the call that only reads beside it in the test, and then over the commands of the last days: each new pattern is right in the test and wrong somewhere in real work
  (`sys.path.insert(0, ..)` was read as an insert into a database).
- `databases.py` and the danger gate name prisma, drizzle-kit, sequelize and knex behind `NODE_RUN` and with `VERSION` of `shell_steps.py`: a new way to start a tool of a Node project goes there, and into
  `../tests/test_database_tools.py`, which meets each way with each tool. A hosting tool goes into `_HOST_TOOLS` of `package_runners.py`, which is stricter about the words in between: `vercel` alone
  deploys, and `pnpm add vercel` and `npm run vercel` (a script of the project) must not count.
- `package_runners.readings`: what a line in quotes runs is never put into the command. A `cd` or a variable in `npx -c '…'` would count for what stands behind it, and a deletion passed that way.
- `db_address.py`: an address that nothing explains is `UNKNOWN`. He is asked while he is there; an agent goes on, because it is nearly always a test database.
- `own_files.py`: "made itself" needs a proof from the transcript. A step that cannot be read for certain is judged as before.
- `shell_writes.py`: with patterns over the whole text two of three first stops were wrong, because a file that is only read, imported or checked stands beside the one that
  is written, and a scratch folder is made by the same command. So it reads step by step, and what it cannot tell passes.
- `model_clauses.py`, `model_orders.py`: a clause counts only when every word of it is in the lists of `model_words.py`. Do not add a pattern for a sentence that they leave to the lead: "docs on low effort"
  once put the whole session on `low`, and a wrong hit costs more than a line. A new word belongs in a list only when it can never be the thing he talks about.
- The rule in `model_mode.py` exists again in the mod (`modelcaps.ts`): change both, and `../tests/fixtures/model_cases.json`.
- `gate_state.py` takes no lock, so two calls at one moment may both be "first". What has to be counted goes through `platform.locked_update`.
- `platform.atomic_write` protects readers from half a file, not from a power cut.
- The memory guard judges by what a process really is: a number in a session entry may belong to another program after a restart, a pattern is compared with the program and its script
  only, and `seen` in an entry is no sign of work (the status line writes it every ten seconds).
- The loop of the guard never waits: a file, a notice or a call of systemd goes through `self.clerk.do(...)`. Only the mark of a session that is about to be stopped is
  written by the loop itself, because it has to be there before the signal.
- `memwatch_levels.level_of()`: free memory decides, pressure and swap only count while there is little of it. Replay `../tests/fixtures/memory-curves.json` before you change it.
- `importers.importers()` with `complete=False` means "unknown", never "nobody". A file it calls unused gets deleted, so a new way to load a file goes into
  `../tests/test_importers.py`, and a change is compared with TypeScript's own resolver over a large repository.
- `codesearch.py`: a searched repository can bring settings for the tools. `ast-grep` would load a program that its `sgconfig.yml` names, which is why it gets our
  empty `ast-grep.yml`; `--no-ignore-dot` keeps an `.ignore` file from hiding code.
- `index_symbols.py`: the engine says "success" for an index file it can never read again. Whether an index is there is asked of the file, not of the exit code.
