---
name: tech-debt-audit
description: "Audit of a whole repository or a large area with a ranked, proven findings list: structure, duplicates, tests, types, speed, security, documents. Use for \"audit the codebase\", \"what is wrong or missing\", a health check, or before a big refactor. A single diff: santa-review."
license: MIT
---
# Auditing a repository

The result is a list he can act on: every finding has a place, a consequence and a price. Thirty findings that are true beat eighty that
sound true. (Adapted from ksimback/tech-debt-skill, MIT.)

## 1. Understand it first

Read the root `CLAUDE.md`, the manifests and the main documents. Find the entry points and the paths that matter to the business. Then the
numbers: size per folder, the largest files, and where the changes are:

```bash
git log --since="6 months ago" --name-only --format= | sort | uniq -c | sort -rn | head -40
```

(In PowerShell: the same `git log` piped to `Group-Object | Sort-Object Count -Descending`.) Large and often changed is where debt costs money.
jcodemunch gives `get_hotspots` for the packages it has indexed; cycles come from `npx madge --circular`, unused files and exports from
`npx knip`, and a name on such a list is proven with `check_delete_safe` or `codefind.py uses`.
Write a short picture of the real architecture. Where it contradicts the documents, that is a finding.

## 2. Look at

- **His structure rules:** logic in controllers, filtering in the client, types outside the types folder, files over 250 lines, the envelope.
- **Decay:** cycles, a layer that is skipped, one thing done three ways, near copies, abstractions with one user, dead code.
- **Wrong behaviour:** swallowed errors, partial writes, races, missing tenant or role checks, time zones.
- **Data and speed:** queries in loops, lists without limits, missing indexes, large bundles, listeners never removed.
- **Tests:** critical paths without one, tests that cannot fail, skipped and flaky ones.
- **Types and borders:** `any`, unchecked input, client and server types that drifted.
- **Dependencies and settings:** `npm audit`, `npx knip`, `npx madge --circular`; `pip-audit`, `ruff`, `vulture`; `govulncheck`,
  `golangci-lint`. A tool that is missing gets a line in the report, not an installation.
- **Documents:** what they claim and what is true.

In a large repository give each area to its own reader and merge the lists; the saved workflow `audit` does that.

## 3. Prove it

Open the code for every finding; a tool's list is a hint. Name `file:line` and what goes wrong for whom. Something that looks wrong may carry
weight: look at the callers and the history. What you could not settle goes to the open questions.

## 4. Report

`TECH_DEBT_AUDIT.md` in the repository root, or where he asked:

1. The state in ten lines at most, worst first.
2. How the system really works, one or two paragraphs.
3. Findings: `ID | area | file:line | severity | effort S/M/L | what goes wrong | what to do`.
4. The five that matter most, each with a sketch of the change.
5. Quick wins.
6. Looks bad but is fine, with the reason. This keeps the next person from "fixing" it.
7. Open questions, and what was not looked at.

Specific changes, not rewrites. If the file exists already, mark what is resolved and what is new. An audit changes no code.
