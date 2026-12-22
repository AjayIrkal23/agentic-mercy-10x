# Model routing (mechanism)

One truth: `hooks/model-policy.json`. The plan tier is detected at session start from the login
(`pro` / `max5` (Max) / `ultra` (ex-Max 20x; old `max20`) / `api`; `state/plan-tier.json`) and
picks a column; the agent's role picks the row.
On pro/max5/api Haiku 5.5 is the default worker (explore, docs, cleanup, verify; every executor on pro),
Sonnet executes on max5 and judges are Sonnet. On ultra Sonnet is the floor (explore, docs, cleanup)
and executors, tests, verify and judges run Opus. Escalation (retry marker, or no plan marker with
size >= L and risk >= 2) lifts executors one model within the ceiling: pro never Opus or Fable; max5
Opus only when my turn says "use opus"; Fable only on ultra when I say "use fable". A tier's ask-only
model (max5/api Opus, ultra Fable) needs that phrase for every role, even with an explicit `model`.
At 80 % of the 5-hour window or 90 % of the weekly one (verified Ultra has only that) every subagent
steps down a model (`state/usage-guard.json`) until it resets or drops under 70 % / 85 %.
`opus-guard`, `workflow-model-guard`, the generated `workflows/*.js` and the mercy mod enforce it.
My `/model`, my per-turn phrase and a per-project pin (`use opus for this project`, capped) always
win. Omit `model` on `Agent` calls. Matrix, state files, telemetry: `docs/MODEL-ROUTING.md`.
