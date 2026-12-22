# Workflows

Five saved workflows for work that is too large or too unclear for one session with a few agents. Say what you want ("plan and build the salary module",
"audit this repository") and Claude starts the right one; `/workflows` shows what is running. Smaller work needs none of them.

| Name | For | Arguments | You get |
|---|---|---|---|
| `spec` | a large or unclear feature, or a plan that has to be tested before it is built | `task` (your own words) or `document`, optional `notes, context, file, answers, run, root, rounds` (4) | specification and plan in one tested file, the decisions only you can make with their defaults, and a packages file for `build` |
| `build` | the packages file that `spec` or `migrate` leaves, or a plan with four or more independent packages | `packages_file`, optional `spec, run, root, notes, waves, max_parallel` | the built packages, a comparison with the specification, one review, one run of all checks with a measurement of the changed screens (text nobody can read, missing pictures), each followed by one round of fixes |
| `audit` | a whole repository | optional `task, root, surfaces, run, max_agents` (24), `lines` (4000 per piece) | `AUDIT.md`: ranked findings, checked where serious, and what was not read |
| `review` | a diff over about 1,500 changed lines | `task`, optional `base, paths, run, root, security` | `SANTA-REVIEW.md` and a verdict: `changes needed`, `incomplete` or `pass` |
| `migrate` | a port or a large move | `source, target`, optional `task, surfaces, run, max_agents, lines` | a decision for every file, by folder and kind for pictures, fonts and lock files, `PLAN.md`, and a packages file for `build`. It builds nothing |

For research over the web Claude Code has `/deep-research`; for a few sources the agent `researcher` is enough.

## From an idea to finished code

`spec` and `build` follow Google's Elephant-Goldfish model. Who worked on a plan reads what was meant, not what is written. So the one who knows the
project (the Elephant) writes, and agents who know nothing (the Goldfish) read.

1. **Write.** `planning-director` reads the code and writes one file: what was asked, how it will work, open decisions, and the plan in slices. When
   several ways are sensible, it compares them on one page first, and fresh readers look at that page.
2. **Read.** Eight fresh readers test the file at the same time. Seven come from the plugin `egm@egm`: is it simple, clear, sound, complete, honestly
   worded, buildable without a question, true to the code. The eighth gets only your words and the file and looks for requests that got lost.
3. **Correct.** The planner corrects the file. When it thinks that a reader is wrong, it has to give evidence, and the next readers check it. New
   readers start each round. It ends with a round in which nobody finds anything serious, after two rounds at the earliest and `rounds` at the latest.
   Serious means that building from the text as it stands would give you something wrong or missing. What is open at the end stands in the result, and
   small points of the last round go to the workers.
4. **Build.** `spec` cuts a plan with two or more slices into packages, and `build` gets them together with the specification. Slices that need each other
   are built one after the other.
5. **Compare.** A fresh reader compares the code with the specification: missing, built simpler, built differently, built and not described. The worker
   who owns the file finishes the code. Where the code is right, the planner corrects the specification, and the result shows what changed in it.

You see the open decisions once, each with the default the plan builds on. If your answer changes the plan, `spec` starts again with the same `run`
and your `answers`, corrects the file and lets it be read again.

Measured in December 2026 on small and middle-sized projects: `spec` takes 15 to 26 minutes, 25 to 38 agents and 8 to 12 dollars at list price. What
`build` does after the packages (comparison, review, last check, and the corrections after each) grows with the change: 4 minutes and about 1.20 dollars
for two small packages, about 20 minutes and 6 to 7.50 dollars for a whole feature. One feature with nine requests was built both ways. From a short
plan in one session it took 10 minutes and 3 dollars and met all nine, with two smaller gaps that the readers of `spec` found; with both workflows
it took an hour and 24 dollars. So `spec` pays when a wrong plan would cost hours. For something that is built in an hour, a short plan and one or two
readers are enough. All of this was measured before every agent thought at `xhigh` on the Ultra plan; expect more time and money there.

Without the plugin the same readers run with a short task of ours, and the result says so. The commands of the plugin (`/egm:egm-review` and the
others) stay available for typing; they stop for a question after every step. Its `egm-bootstrap`, which writes a README into every folder, is not used
here, because the `CLAUDE.md` of a folder already does that job.

## Results you can rely on

- Everything lands in a run folder, `<repository>/.claude/runs/<time>-<kind>/`, or the folder given as `run`. `.claude/runs/` keeps itself out of git. The
  document of `spec` lies in the repository itself, as `plan-YYYY-MM-DD-<slug>.md` or where `file` says.
- Starting the same workflow with the same `run` again does only what is left; `review` then reads the files that nobody has read yet and those that
  changed since. That is also the way on after a usage limit or a crash.
- `incomplete: true` means that something was not read, not checked or not built; `lost`, `not_read`, `later`, `open_points` and `silent_readers` say
  what. Silence is never counted as "fine".
- `audit` and `migrate` read what git tracks or would track, whatever its folder is called. What is no source text stands in `others.txt` of the run folder.
- `build` corrects only what it broke or left undone. It keeps the state from before its first package, with everything nobody had committed, and its last
  check runs a failing command there again. What was red or wrong before stands in `older_than_this_build_and_left_alone`, the worst first; it is
  repaired only when the build cannot work without it, and then named. Without that state nothing counts as older.
- A build starts from what lies there, with your uncommitted changes. Every worker and reader is told in which files of a package they are, so that nobody
  takes one for a deviation and undoes it.
- Somebody else may work in the same repository at the same time. A file that changed during a build and that no package and no worker names is left
  alone and listed in `changed_by_somebody_else_and_left_alone`. Neither list makes a build incomplete.
- `build` starts as many workers at once as free memory allows. `max_parallel` can only lower that.

## The packages file

`spec` and `migrate` write it. A list of packages:

```json
[{"id": "api", "title": "...", "goal": "...", "brief": "...", "owned_paths": ["server/src/orders"], "depends_on": [],
  "acceptance": ["npm --prefix server test -- tests/orders"], "risk": "low"}]
```

Two packages that own the same file are never built at the same time; one that goes on in the file of another depends on it. `acceptance` holds commands
that end and can fail. A dependency is built first. An entry without an `id`, or two with
the same, is an error. An entry without `owned_paths` is built alone, and the review reads every change for it.

## Models

A workflow names the agent, not the model. The model follows from the kind of work, the plan and what you asked for
([MODEL-ROUTING.md](MODEL-ROUTING.md)). Only the last check of the findings, the final audit report and a second try after a failure ask for the
strongest model themselves.

## A workflow of your own

For a one-time job Claude writes an inline script. Save one only when it comes back: put `<name>.js` into `workflows/`, or into `.claude/workflows/` of a
project, and add a scenario under `tests/fixtures/workflows/`. Traps: [`../workflows/CLAUDE.md`](../workflows/CLAUDE.md).
