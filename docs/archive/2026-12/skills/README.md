# Skills retired or shortened in version 6.0.0 (December 2026)

Nothing here is loaded. Two kinds of folders: a **retired** skill lies here as it was; for a skill that **stays**, only its old reference files are
here, and its old text is in git (`git show v5.4.0:skills/<name>/SKILL.md`). Where the text of others is among them:
[`skills/THIRD-PARTY.md`](../../../../skills/THIRD-PARTY.md).

## Retired

Most were general advice that current models follow without being told, or copies of public skills that nobody had used.

| Skill | What was worth keeping went to |
|---|---|
| `agent-development`, `command-development` | the comments in `agents/`; Claude Code's own `plugin-authoring` |
| `animejs-motion` | `motion-dev`, which holds both of his engines: Motion for React, anime.js for SVG, standalone timelines and pages without React |
| `architect-system-design`, `spec-driven-development`, `to-prd`, `to-issues`, `idea-refine`, `plan-mode-gate`, `workflow-orchestrator` | `planning-and-task-breakdown`: the form of a plan, slices, proof per slice |
| `baseline-ui`, `design-taste-frontend`, `frontend-ui-engineering` | the measurable checks: `ui-floor-check`; where to look for ideas: `design-sources`; direction: `frontend-design:frontend-design` |
| `ci-cd-and-automation` | `shipping-and-launch` |
| `code-execution-standard`, `source-driven-development`, `context7-mcp`, `context-engineering`, `tool-and-doc-selection`, `using-agent-skills`, `skill-linkage-story` | `CLAUDE.md` |
| `code-simplification`, `doubt-driven-development`, `codebase-design` | `code-review-and-quality`, `santa-review` |
| `deprecation-and-migration` | `planning-and-task-breakdown`; databases: `postgres-patterns`, `mongoose-patterns` |
| `design`, `slides` | `higgsfield-brandkit`; decks: the Slides artifact or the `.pptx` skill |
| `domain-modeling` | `grill-with-docs` |
| `ensure-repo-docs` | `update-docs` |
| `eval-harness`, `triage`, `instincts`, `lean-ctx` | nothing; the tools behind the last two are gone too |
| `find-skills`, `verify-cli-run` | `verification-loop` ("run it on a copy and look at what it wrote") |
| `higgsfield-video-explainer` | `higgsfield-faceless-video`, its successor upstream |
| `higgsfield-websites` | nothing: he hosts on Coolify |
| `kokonutui` | `design-sources`: only when he names it, and how to fetch it |
| `ui-styling` | `shadcn`, `tailwind-design-system` |
| `resolving-merge-conflicts` | `git-workflow-and-versioning` |
| `tdd-auto-init` | `test-driven-development` |
| `openmontage` | renamed: `video` |

## Reference files of skills that stay

`code-review-and-quality`, `codebase-intel-first`, `dead-code-and-change-audit`, `debug-investigation`, `docker-compose`, `dox-doc-tree`,
`expo-react-native`, `fix-lint-format`, `git-workflow-and-versioning`, `golang-patterns`, `golang-testing`, `graphify`, `grill-with-docs`,
`mcp-usage-standards`, `motion-dev`, `owasp-security`, `performance-optimization`, `planning-and-task-breakdown`, `postgres-patterns`,
`react-hooks-patterns`, `shipping-and-launch`, `tailwind-design-system`, `tech-debt-audit`, `test-driven-development`, `update-docs`,
`verification-loop`, `vitest-rtl`, `webapp-testing`, `workflow-audit`.

The traps from them are in the shortened skills now. To bring a file back, move it to `skills/<name>/references/` and name it in the
`SKILL.md`; a file nobody names is never read.
