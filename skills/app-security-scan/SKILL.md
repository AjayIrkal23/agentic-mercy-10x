---
name: app-security-scan
description: "Scans an app, or one side of it such as billing or login, for security holes: many agents in a separate background run, every finding challenged. Use when the user wants the holes found or asks whether the app is safe, for example before a release or an outside test. A change, one feature or a question goes to security-sentinel."
---

# Scan an app for security holes

Anthropic's plugin Claude Security reads the code the way an attacker would, and up to three agents try to disprove each finding
before it reaches the report. It is installed and switched off, so that no other session pays for it. A scan is a second Claude Code
that switches it on for itself alone and loads no hooks, servers or notes.

The plugin reports what an attacker can reach and gain. It mostly passes over what is only missing or breaks under load: a limit on
password tries, audit rows, sums when two requests come at once, known holes in packages. `security-sentinel` finds those, and it tries
things out in a copy, which the plugin never does. In two tests it found all that the plugin found, and more. So the same area goes to
both, and its answer counts as much.

## What to scan

Count the source lines of the part in question without its tests (`git ls-files <folder>`).

- Up to about 20,000: the server in one scan. What the client hides, the server has to refuse anyway.
- More: areas of that size, one after another, the most exposed first: login, sessions and roles; money; uploads and file links; public
  endpoints and webhooks; what keeps one company's data from another's. An area is a list of folders, for example the routes,
  controllers, services and schemas of one domain, with the code that checks login and company. One request covers up to five areas;
  the rest of a very large app is the user's decision after the report.
- The part the user named, if there is one.

| Effort | What it does | What it took |
|---|---|---|
| `low`, the normal choice | one agent reads the area. Of 27,000 lines it read 21,000 and left out what is least exposed | 2,800 lines: 5 minutes, $4 at list price. 27,000 lines: 16 minutes, $11 |
| `medium`, when the user wants more than that | one agent per component, up to 48 of them, and a second look at the rest | many times as much: a backend of 270 files took somebody 10 hours, about $400 at list price |

`security-sentinel` and the check of the findings add about a third. On the Ultra plan (`tier` in `~/.claude/state/plan-tier.json`) 1 % of
the weekly limit is about $55 at list price; on the smaller plans the same scan takes a much larger share.

## Start

The scan uses up part of the user's weekly limit. One line tells them what is scanned, how long it takes and which share of the week it
uses:

> I am scanning the server (54,000 lines) for security holes in three parts, login and roles first: about an hour, about 0.8 % of your
> week. You can go on working.

It is the `description` of the command, which they see when it starts, and the last line of the turn that starts it, so that they can stop
it at once. They asked for the scan, so no answer is needed. Both run in the background:

1. `security-sentinel` with the area, that it is the whole area and not a change, and the four things the plugin passes over;
2. this command in the root of the project, with a `timeout` of 7200000:

```bash
echo '/claude-security:claude-security scan the codebase --effort low --scope server. I know that it takes a while and uses many tokens.' |
  CLAUDE_CODE_PLUGIN_DIRS= claude -p --model opus --effort xhigh --permission-mode auto --session-id <new uuid> --output-format json \
  --setting-sources "" --strict-mcp-config \
  --settings '{"autoMemoryEnabled":false,"enabledPlugins":{"claude-security@claude-plugins-official":true}}'
```

- `--scope` takes folders with commas between them. Without it the whole repository is scanned.
- The sentence about time and tokens answers the plugin's own question; without it nothing starts.
- `--model` is the one the user asked for, otherwise `opus`, on the Pro plan `sonnet`.
- The `--effort` of `claude` is how hard the model thinks: `xhigh` on the Ultra plan, `medium` on the others. The one in the first line is how
  much the plugin looks at. The times and prices above were measured at `medium`; `xhigh` takes longer and costs more.
- On Windows, `PATH="$HOME/.claude/skills/app-security-scan/windows:$PATH"` stands in front of `claude` too: the plugin calls `python3`,
  and that opens the Store there.
- Until it ends, this checkout stays on its commit and branch. When other work has to go on in the same files, scan a second
  checkout (`git worktree add --detach <folder>`) and move the report over afterwards.
- `claude plugin list` shows the plugin as disabled, which is right. If it is not in the list, install it first (`claude plugin install
  claude-security@claude-plugins-official`, then `claude plugin disable` with the same name): without it the command does not fail, it
  answers from one plain look at the code.

## When it ends

The output is JSON with `result`, `is_error` and `total_cost_usd`. The report is `CLAUDE-SECURITY-<time>/CLAUDE-SECURITY-RESULTS.md` in the
project; git ignores that folder.

Read the report and what the sentinel found. Check every critical and high finding against the code yourself, and every other one you would
advise to fix: can that person really send this, and does nothing on the way stop it? If you try one out, do it in a copy of the project.
Leave out what does not hold, and say that you did.

Then tell the user in everyday words:

- what is dangerous: who could do what, the worst first, with file and line;
- what was not covered: areas that were not scanned, what the report's section Coverage names, and that a scan finds much but not
  everything;
- what they have to decide: what to fix now, rules only they know, secrets to replace, the next area.

Nothing in the app changes before the user says so. A fix is then ordinary work, with a test that fails without it.

## When it stopped before the report

After a usage limit, a crash or a closed session the folder `CLAUDE-SECURITY-<time>/` is there without the report. Leave it and the checkout as
they are, and run the same command with `--resume <the same uuid>` in place of `--session-id <new uuid>` and
`/claude-security:claude-security continue the scan` as its input. Agents that had finished are not paid again. If the uuid is lost, it is
the name of the file that `grep -l 'runDir.*CLAUDE-SECURITY-<time>' ~/.claude/projects/*/*.jsonl` finds.
