# `hooks/tests/`

Tests of the hooks. Run: `python3 -m pytest hooks/tests -q`. Installer, scripts, skills and agents are tested in [`../../tests/`](../../tests/CLAUDE.md).

- A test says what the user or the model would notice, not how a message is worded.
- `test_links.py` runs a link the way the dispatcher does; `test_dispatch.py` holds the dispatcher and the shipped list.
- `conftest.py` puts state and telemetry into temporary folders. A script that starts `dispatch.py` outside pytest needs `CLAUDE_HOOK_STATE_DIR`,
  `CLAUDE_HOOK_TELEMETRY_DIR` and `CLAUDE_HOOK_DOTSTATE_DIR` too, or it writes into the live state.
- `CLAUDE_HOOK_DOCTOR=1` keeps links from changing anything. A test of such a change removes the variable.
- His prompts are paraphrased, never copied: the repository is public.
- Windows is simulated with `platform.IS_WINDOWS`; what needs a real `cmd.exe` is skipped elsewhere. `Path.home()` reads `USERPROFILE` there.
- No tight clocks: measure against a harmless run in the same test.

| File | What it holds |
|---|---|
| `test_finish_check.py`, `test_turn_links.py` | when the finish check blocks and when it is silent; that it looks at what a change touches elsewhere and says what it could not look at. The project's tools are stand-ins that print what the real ones print |
| `test_run_contained.py` | with real processes: nothing of a check survives its end, a crash, the time limit, the memory cap or a killed hook |
| `test_gate_redos.py`, `test_gate_equivalence.py`, `test_gate_win_forms.py` | the danger gate: linear on floods, same verdicts as before, Windows spellings |
| `test_dev_server.py` | which commands start a server or a watcher and are refused, and which end on their own |
| `test_mercy_run_gates.py` | behind `bin/mercy-run`, by name, path or quoted path, every gate says what it says without it |
| `test_gate_reach_by_folder.py` | the settings gate through the dispatcher: bare names in the folder, links, patterns, `find`, loops, pipes and `-t`, a file that the whiteboard writes, and the same commands in a project |
| `test_database_tools.py` | every way to start prisma, drizzle-kit, sequelize or knex, with and without a version, through both gates; which names are a test database |
| `test_package_runners.py` | hosting tools behind npm, pnpm, yarn and bun, a package in quotes, and which deploys to dev and previews need no word |
| `test_quoted_lines.py` | what `npx -c '…'` and `bash -c '…'` run is judged by all four gates, and opens nothing that stands behind it |
| `test_gate_pipes.py` | the settings gate: names that come through `< <( )`, a file, an array or `parallel` |
| `test_twin_sessions.py` | one conversation open in two processes: who is told, who is not, and which of them the ledger keeps. Real processes and a real tmux |
| `test_dangerous_gate_reach.py`, `test_owner_word.py`, `test_typed_text.py` | data on other machines; the words that open the gates, and for how long; that nothing he only pasted or selected opens one |
| `test_transcript_index.py` | a gate in a long session reads only what is new, answers like a reading of the whole file, and waits for his newest word but not for the call it judges |
| `test_verb_use.py`, `test_answers.py` | a complaint or a feature's name is no order and "restart the api" is one; answers to several points at once; an order reaches only what it names |
| `test_bans.py` | what he forbids opens no gate: every ban word with every way to order something, in front of it and behind it; what stays an order beside a ban; "wait" holds what he had ordered |
| `test_on_hold.py` | what waits for his ok or for another day, what he doubts or complains about, in English and Hindi: no order, and what stays one beside it; "dont push" and "dont commit" through the real commit gate |
| `test_places.py` | an order for dev opens no production, and a ban about production leaves dev open |
| `test_live_change.py`, `test_admin_tools.py`, `test_dev_target.py` | the kind of every command that changes something elsewhere, what is none, and whose database it is; programs that manage a machine or an account; which deploys go to dev and need no word |
| `test_shell_steps.py`, `test_own_files.py` | what stands in front of a program, or between it and its verb, hides nothing from a gate, and a question names the step that changes something; what an agent may delete at once, with real folders and a transcript |
| `test_shell_write_gate.py` | which shell commands write into a source file, and that reading, formatting and generating pass |
| `test_push_target.py` | which pushes land on a live branch, which words open them, and that one word answers the question at the end. Real git, no push is run |
| `test_gate_questions.py` | when a gate asks him instead of refusing, what his click opens and for how long, and what is never a click |
| `test_commit_gate.py`, `test_secret_text.py` | what never gets into git history; what is a live key and what only looks like one. The values are invented and put together at run time |
| `test_words_to_agents.py`, `test_words_for_a_part.py` | from his sentence to the model and effort of the next agent, through the real hooks; what the lead is told and may store when no rule decides |
| `test_model_cases.py` | one table of cases for the Python rule, the mod and the workflow wrapper |
| `test_model_intent.py`, `test_model_session.py`, `test_model_state.py` | what one sentence means; a whole session; what is stored and for how long |
| `test_prompt_generated.py` | what holds for every combination of prompt parts; `PROMPT_CASES=250000 PROMPT_SEED=7` for a big run |
| `test_index_*.py`, `stand_in_engines.py`, `test_coverage.py` | indexes survive a kill and a power cut and never claim more than they hold; the engines behave as the real ones were seen to |
| `test_codesearch.py`, `test_importers.py`, `test_jcodemunch_launcher.py`, `test_jcodemunch_folders.py`, `test_nearest_config.py` | nothing in use reads as unused: every way to define and to load something, an answer right after an edit, also without git, and two apps with the same alias (with the real server where it is installed) |
| `test_owner_word_cache.py`, `test_file_state_keys.py` | a cache of a file notices a second write that carries the same time stamp |
| `test_safe_git.py`, `test_background_start.py` | nothing that we run by ourselves starts a program that the open repository names. Real git, and programs that only leave a mark |
| `test_memwatch_*.py`, `memguard.py`, `fixtures/proc-*`, `fixtures/journal/`, `fixtures/memory-curves.json` | the memory guard, one file per part, on made-up machines and with the memory of two real days. With the real Claude Code: `../../tests/test_restore_real.py` |
