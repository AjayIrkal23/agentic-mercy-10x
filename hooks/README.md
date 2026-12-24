# Hooks

Claude Code starts `dispatch.py <event>` (registered in `settings.template.json`). The dispatcher takes the links of that event from
`dispatch.config.json`, runs those whose tool and command fit, one after the other inside its own process, and prints one answer. So a tool call costs one
Python start, however many checks look at it.

## What a link may answer

| It prints | Effect |
|---|---|
| nothing | nothing |
| `permissionDecision: "deny"` and a reason | the call does not run, later links are skipped |
| `permissionDecision: "ask"` and a reason | kept until the later links ran, because a deny wins. Then the session waits for him at the screen, also when it bypasses permissions. The reasons of several gates stand in one question |
| `updatedInput` | the later links and the tool get the changed input |
| `additionalContext`, or plain text | joined and shown to the model |
| `systemMessage` | shown to the user; from a hook in the background only Claude gets it, with the next message |
| `decision: "block"` and a reason, at Stop and SubagentStop | Claude goes on; the reason says why |

## Adding one

1. A script in this folder with a function `main()`. It reads the payload as JSON from `sys.stdin`, prints one of the answers above and returns 0. It speaks
   only when it knows something the model cannot see: a fact, in one or two sentences, once.
2. A line in `dispatch.config.json`: `id`, `cmd`, and what keeps it from starting for nothing, `tools` (the whole tool name) and `command_re` (somewhere in the
   shell command). `near_config` starts it as well when a word of the command, read from the session's folder, leads into the configuration folder or to a settings
   file: a bare name inside that folder and a link with a name of its own say nothing as text. `async` is for work nobody waits for. `"fail": "closed"` denies the
   call when the link crashes; it is for checks of what has no undo. `opens` gives a gate the command once more for each line in quotes that it runs, `npx -c '…'` with
   `"npx"` and `bash -c '…'` too with `"npx|sh"`: every reading is judged for itself and the strictest answer counts. By hand a gate sees only the command as it stands.
3. For a new event or tool, an entry in `settings.template.json`.
4. A test in `tests/test_links.py`, which runs a link the way the dispatcher does.

By hand: `echo '{"tool_name": "Bash", "tool_input": {"command": "ls"}}' | python3 hooks/production-gate.py`

## What opens a gate

`dangerous-bash-gate.py` stops what is lost at once (`rm -rf`, DROP, volumes), `production-gate.py` every other change on another machine, in a database there or at
a hosting service. Both read the script files a command runs, and look into the project's `.env` for where `$DATABASE_URL` leads; only the host leaves that reader.
The first one also refuses to start a dev server or a watcher (`npm run dev`, `tsc -w`, `vitest` without `run`, `manage.py runserver`) until he asks for the start.
They open when the owner's own words ask for that kind of change (`lib/owner_word.py`). The order is the verb he gives to Claude: "delete user option is not coming in
production" deletes nothing (`lib/verb_use.py`). An order reaches what it names: "restart the worker" is no word for the database (`lib/order_scope.py`). "1 yes 2 no" is
read point by point (`lib/answers.py`).

| His words | Open |
|---|---|
| "deploy it", "release", "push it to prod" | a deploy and what goes with it: start and stop of that app, settings of the server, the app's `.env` to its own server |
| "restart the api" | a start or restart of that program |
| "update the env on the server", "install nginx there" | `change`: settings of a server or a hosting service |
| "run the backfill", "change it in the db" | `rows`: what stands in a database |
| "take it down", "stop the worker" | `stop` |
| "delete the old container", "drop that table" | `delete`, and stopping it |
| "move everything to the new server", "do the cutover", "I told the clients 30 minutes of downtime" | the whole operation: `release`, `change`, `rows` and `stop`, no deletion |
| "commit and push", "merge it to main", "deploy it", "go live" | a push that lands on `main`, `master`, `production`, `prod`, `live` or `release` (`commit-gate.py`), and a merge or a release at the code host. "Push to dev" and "commit it" do not. "Push to main" is no word for a deploy on a server |

**What he forbids opens nothing (`lib/bans.py`).** A verb counts only when no ban stands in front of it, inside it or behind it: "do not deploy it", "do everything without a deploy", "dont commit,
push or deploy", "deploy it, but not now". "Dont stop the app and delete the db" is no order either. "Dont wait, push it" and "dont touch the db just restart the api" stay orders. A bare "stop", "wait" or
"hold on" puts every older order on hold until he gives it again or says "continue"; "leave it" and "not now" do so too, unless they answer a question of Claude's about something else.

**What he holds back opens nothing either (`lib/on_hold.py`, `lib/verb_use.py`).** "Ask me before you deploy", "only after my ok", "deploy it tomorrow", "i dont think we should deploy", "why did you deploy it" and "deploy
mat karo" name the act and order nothing, and an older order does not count behind them. Where he wants to be asked, a gate puts its question. "Take a backup before you deploy" says how, and the order stands. "Tonight"
waits until six in the evening, and said at night it is now.

**An order for dev opens no production (`lib/places.py`).** "Push all the changes to dev" is no word for `main`, and "deploy to dev and dont deploy to prod" orders one of the two. An order that names no place reaches both.

**"Dont push" and "dont commit" hold for every push and every commit (`lib/git_bans.py`)**, to a dev branch and from the main session too, until he takes them back or the task is over. The refusal quotes him. Without such
a word a push to dev and a commit of the main session need none. "Dont commit the env file" is about a file.

**While he is there, a gate asks him instead of refusing.** For `release`, `change`, `rows`, `stop` and a push to a live branch he sees one line with what would happen
and where, and his click counts like his word: for that kind, until his next task (`owner_word.answer`). What he adds while Claude is still at it does not end it, except for a call that
names production. The line names the step that changes the live system, and the script that holds it (`lib/gate_words.py`). He is there when his last message is younger than eight minutes
(`turns.is_there`) and does not say that he leaves. When he is away, and for an agent or a `claude -p`, it is a refusal, or the work would stand still until he is back.
Deletions, also `docker rm`, secrets, money and messages are never a click: only his own words open them. After a "don't deploy yet" nobody asks him either.

**A refusal says how it opens:** finish everything else, then one question in the last line, with what would change and where ("Stop the old worker on web1? Say yes.").
His "yes" to it is enough, hours later too, and also when an agent has reported in between and Claude has written another text behind the question.

Only what he typed counts (`lib/typed_text.py`). A pasted text, a mail, a selection in the editor and a question that Claude quotes open nothing; "yes do it" beside
an offer that he pasted does, and so does an option of Claude's that he sends back with "do this". His answer to a form opens what the question and the option name.
The order in a `claude -p '..'` that Claude itself starts is no word of his either: `bin/claude` leaves a mark for it (`lib/turns.py`).

**His word holds until it is done.** Once it was carried out, his next order of other work closes it, a short one too: after "deploy it" and "make the button blue" the next deploy needs a new
word. How to work ("use 5 agents"), "check" and "give me the list" are no other work, except behind a deletion, a stop or a change of rows. Until it was carried out it holds for the running
task: "deploy it" from the morning is no word for the work of the afternoon. A question, "here, done" or "I am away, finish it" in
between ends nothing, except for deletions and secrets, which any longer message closes. An order outlives other work for a day when it says that it waits ("deploy it when you are
done"), when the call names dev, and when it is about a push to `main`. "Deploy to dev" opens nothing that names production. A dry run, a read and everything on this
machine need no words. A session may remove the containers it made itself, when the transcript shows that their `docker run` went well.

A push to `main` that he did not ask for is refused with the advice to finish the rest and to ask once at the end: "3 commits to main in shop, say push". His "push",
"yes" or "ok" opens it. Where the push lands is read from the line; git is asked about the current branch and the remote (`lib/push_target.py`). A remote that is a
folder on this computer, tags and every other branch are free.

One start or restart of something whose own name says dev or staging needs no word: `docker restart api-dev`, `docker compose -p shop-dev up -d`, `pm2 restart`,
`systemctl restart` or `fly deploy --app` with such a name, alone in the command or behind one `ssh`. `lib/dev_target.py` lists the complete forms. A chain, a file
name, a host, a folder, a variable or an id is no name and waits for his word, and so do rows, settings, stops and deletions. His "don't deploy yet" counts for dev too.
Behind a package runner (`pnpm sst deploy --stage dev`, `yarn netlify deploy`) a preview, a try and a deploy whose option names dev have no question either (`dev_target.stays_free`); the same
call without a runner or behind `npx` keeps the one it always had.

## The finish check

At Stop two things happen. `finish-check.py report` asks for the open items of the task list that was written in this turn. `finish-check.py run` works in the
background and wakes Claude only when something fails: the project's own linter, type check, tests, and semgrep on files about login, tokens or input. The type
check includes the packages that use a changed or deleted file, the tests are those beside the file and those that import it, twelve at most (`lib/turn_links.py`).
An error counts for this turn when it was first seen since the turn began and nobody else is changing that file. It runs one check at a time on the whole machine,
under a memory cap and a time limit, and only when that cap and 2 GB more are free. A type check also waits for the lock that a project's own heavy jobs hold;
files whose check found no room are looked at again at the next Stop. `run_contained.py` ends every process the check started. The same cause blocks once, and three
blocks are the most for one prompt; after that it is one line. What no check could look at (a language, a tool that is not installed, a test that needs a database)
is one line too, once for a session and reason, so that silence means checked.

It starts programs of the project, as `npm test` would, with three limits: only inside the folder the session was started in, only when the folder and the program
belong to the user, and without the keys and tokens of the environment. A database that the project's `.env` puts on another machine is replaced by an address where
nobody answers, so a test cannot change data there.

## Log

`telemetry/hook-fires-<day>.jsonl` has a row for each link that said something, failed, or took more than 200 ms, and for one silent run in fifty.
