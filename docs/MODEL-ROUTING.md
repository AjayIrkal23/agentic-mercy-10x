# Which model does the work

Opus leads, designs and judges, and the main session builds what fits into one go. Most agents run on Sonnet. A hook picks for every agent, and
your word wins.

Handing work over is no saving by itself: the same feature over server and client took the main session 7 minutes and $3.39, and with two Sonnet
agents and their reviews 16 minutes and $6.26, with the same result (one run each, 2026-12-22, list price). Both sides read the same code. Agents
pay off for work beside the main task, for wide reading, for a second pair of eyes and for packages that do not touch each other.

## What you can say

| You write | What happens | How long |
|---|---|---|
| "opus only", "strictly sonnet", "from now on fable", "sonnet only for today" | every agent runs on it, workflow agents and resumed ones included | this session, until you change it, also when you add "for this task" or a time; `/clear` and `/branch` take it along |
| "use opus for this project" | the same in this project: subfolders, worktrees and later sessions included | until "back to normal" there |
| "all agents on opus with extra effort in this project" | the same, and every agent there thinks at `xhigh`, whatever the plan; another level that the lead puts on a call or a workflow names counts (on Ultra only a higher one), and the main session keeps its own | until "back to normal in this project" |
| "use opus", "do it with sonnet" | every agent of this task | until you start another task, see below |
| "fable for the plan, opus for the rest", "tests can be sonnet", "docs on low effort" | nothing changes by itself. Claude gets a line, gives each part what you said, and tells you what holds then | this task, or as long as you say |
| "dont use sonnet", "never use haiku again" | only the work that would have run on that model moves: to the next stronger one, or down when there is none above it | this session, until you change it, for example with "sonnet is ok again" |
| "back to normal", "models as before" | the automatic choice again, and the usual effort | |
| "no more opus only", "dont use opus for everything", "use sonnet and opus smartly" | the automatic choice again; an effort you set stays | |
| "max effort", "use high effort now" | the main session and every agent that starts or is continued from then on think at that level | this session, until you change it |
| "turn off max effort", "normal effort", "remove max", "max can go" | the usual levels again, on Ultra `xhigh` | |

A new task starts with a longer request of its own. Up to twelve words, a sentence that opens with "also", a question, "continue" and "still not
fixed" belong to the task that is running. A sentence alone does not tell whether a longer request is another task: 20 of 27 models that the owner had
chosen for a task were dropped by a word about the same page. So a model for a task stays in doubt. Opus and Fable end with a longer request that comes
after an hour without a word from you, or twelve hours after you chose them; Sonnet and Haiku, which would hold critical work down, after ten minutes.
What you say while Claude is still at work, and "once these changes are done, deploy it", end nothing. A weaker model than the one you want for the
whole session ("use sonnet for this" under "opus only" or "dont use sonnet") ends with the first longer request. A new window and `/clear` start
without a model for a task.

The newest word wins: under "opus only", a "use sonnet for this" switches one task, then "opus only" is back. Pasted text, quotes, questions, the
models of your own products and prompts that Claude scheduled for itself are not your instructions, nor are the effort of people ("with max effort we
can finish it by friday"), the workers of your programs and opus as a sound format. A pin of a project falls only with clear words: "make it back to
normal" may be about your page.

The hook decides only the short orders that cannot be misread: every word of them has to be in its lists (`hooks/lib/model_words.py`), and they order one
model or one level for everything. A sentence with one other word in it changes nothing. When it names a model, a level or the usual way, Claude gets one
line about it and understands it better than any list. What Claude may do then:

- A `model` or an `effort` that you named in this task counts on a call, whatever else holds, a lower level too. The same goes for a workflow that Claude
  writes for the task, not for the saved ones.
- For more than single calls it stores what you meant: `scripts/model-mode.py set reviews=opus/max rest=sonnet --until task`, `… ban opus`, `… end`. That
  takes only what your own typed prompts of this task named, or your answer to a question. Agents are refused, and text from a file or a paste never counts.

The status line shows what holds, for example `agents: opus only, max effort` or `agents: no sonnet`, and behind the main model the level that goes
out. Claude Code's own small display on the right goes on to show the level of `/effort`. None of this changes the model of the main session; that is
`/model`.

About effort:

- On the Ultra plan every agent thinks at `xhigh`: `Explore`, the agents of workflows, those of projects and plugins, critical work and second tries, too.
  The owner chose that on 22 December 2026. Only your words go below it. A level that the lead puts on a call or a workflow script names can only
  raise it (`least_effort` in `hooks/model-policy.json`). The other plans keep the lower levels of the table.
- It costs more of the limit and takes longer than Anthropic's own advice, which is `medium` for daily work and a higher level where the gain is worth it.
- `/effort` counts as a word of yours, too. Pick another level after "max effort", and the words are over, also for the agents. `ultrathink` and
  a skill that you type change one turn and end nothing.
- `/effort max` does the same as "max effort". Any lower level you save is for the main session only; the agents keep the effort of the table below.
- An agent that is at work already finishes at the level it started with: Claude Code sends another level only with new words, not with the results of
  tools. Let the lead stop it and start it again when the level matters.
- Without the mercy mod, the words reach the agents but not the main session: use `/effort` there.
- "Set the effort to medium" counts once you have set an effort in this session. Before that Claude decides whether you mean your product.
- An effort for one part of the work ("max effort for the review") never reaches the session or the other agents.
- Claude Code saves an effort level per model version. After a new version comes out, look at the level in the status line once.

## What decides, first match wins

1. Your words, as above.
2. The `model` the lead put on the call. It has read the code. A model you do not want is replaced here, too.
3. Critical work: money, login and access, tenant separation, data migration or deletion, concurrency, cryptography, production data. Judged
   from the title, the first lines of the brief and the files it names. When your own words made the task critical, its reviews,
   verification and release count as critical too.
4. A failed attempt at the same thing: a verifier or reviewer said fail, block or changes needed, or you wrote "still same". The next agent for it
   runs on Opus.
5. The table below. An agent type that `hooks/model-policy.json` does not list, such as one of a project or a plugin, keeps the model and effort of
   its own file, unless points 1 to 4 name a model for it. On Ultra it thinks at `xhigh` like the others.
6. The usage guard: from 80 % of the 5-hour window or 90 % of the weekly one, automatic Opus choices, those of the lead included, run on Sonnet,
   until it resets or falls under 70 % / 85 %. It leaves your words, critical work and retries alone. Another account's reading does not count.
7. The plan's strongest model. On Pro that is Opus; Fable would cost credits there. Fable runs only when you name it.

| Work | Ultra | Max, team, API | Pro |
|---|---|---|---|
| building, research, media, verifying, everything else | Sonnet xhigh | Sonnet medium | Sonnet medium |
| design, plan | Opus xhigh | Opus medium | Opus medium |
| finding a bug | Opus xhigh | Opus medium | Sonnet medium |
| audit, security, release, the readers of `spec` | Sonnet xhigh | Sonnet medium | Sonnet medium |
| review | Sonnet xhigh | Sonnet medium | Sonnet low |
| looking around (`Explore`) | Sonnet xhigh | Haiku medium | Haiku medium |
| critical building, review, security, release | Opus xhigh | Opus high | Opus medium |
| after a failure | Opus xhigh | Opus medium | Opus medium |
| main session | Opus, your own `/effort` | Opus | Sonnet |

`hooks/model-policy.json` holds this table and is the place to change it.

## Where it happens

- `hooks/prompt_hook.py` reads your words and stores them (`hooks/lib/model_state.py`). `hooks/opus-guard.py` applies them to agents.
- With the mercy mod, `mods/mercy/hooks/features/model-caps.ts` covers workflow agents too, and skills that run in an agent of their own
  (`/santa-review`). It also reaches agents that run already: "use opus" and "dont use sonnet" count from their next request, an effort when they are
  continued. What you say about one thing ("for this page") leaves them alone. An effort that a workflow script names for an agent stays, on Ultra when
  it is above `xhigh`. The levels in our own workflows are for the smaller plans.
- Without the mod, `hooks/workflow-model-guard.py` writes the rules into the workflow script, also into saved workflows that it starts by name and
  into a script that runs a second time. It does not learn of a failed attempt inside a workflow, and a workflow that a plugin brings along keeps its own choice. An agent
  that runs or is resumed keeps the model it started with, and a skill that runs in an agent of its own the model and effort of that agent's file.
- A fork always keeps its parent's model. With the mod it follows the effort you set.
- The mod and the hooks follow the same rule and pass the same cases (`hooks/tests/fixtures/model_cases.json`), so change `hooks/lib/model_mode.py` and
  `mods/mercy/hooks/lib/modelcaps.ts` together.
- The plan is read from the login at session start (`hooks/lib/plan_tier.py`; it reads the plan's name, never a token).

## Looking at it

- `python3 scripts/model-mode.py` shows the pin, what you set in open sessions, the plan and the usage guard; `… opus xhigh` pins the project you are in.
- `python3 scripts/agent_costs.py --days 7` shows which model really answered, per day and agent, with tokens and list price.
- `hooks/.telemetry/<session>.model-routing.jsonl` holds what was asked for each agent, why, and what answered.
