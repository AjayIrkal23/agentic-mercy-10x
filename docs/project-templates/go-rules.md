# Rules template for a Go and React project

Project-specific content extracted from the global `~/.claude` skills on 2026-09-27
(WP-3). Global skills are now stack-neutral; drop the sections below into the
repo's own `.claude/` (as `CLAUDE.md` text, a `rules/*.md` file with
`paths:`, or a project skill) so they load only inside that repo.

## 1. Active stack (was: backend-standards-always-follow / architect-system-design)

The active backend stack is **Go (`app/server`, chi router)**; the
frontend is **Vite + React (`app/client`)**. Go-first examples apply; the
Node/Fastify variants in the global skills' `references/node-stack.md` do not.

Suggested `.claude/rules/stack.md`:

```markdown
---
paths: ["app/server/**", "app/client/**"]
---
Backend = Go/chi under app/server (internal/, cmd/). Frontend = Vite/React under
app/client. After a change: the tests of the package (`go test ./internal/<package>/...`),
then `make lint` (golangci-lint).
```

## 2. Documentation lifecycle (was: update-docs/references/go-udp-documentation-lifecycle.md)

**Authoritative checked-in source:** repo file `.claude/documentation-lifecycle.md`. If
this summary drifts, follow the repo file.

### Plan (required)

For non-trivial or multi-file work start with a short plan, then execute.
`AGENTS.md` + Phase A remain mandatory.

### Phase A — Read before implementing

1. Repo root **`AGENTS.md`** (mandatory first).
2. Full-stack touches: **`PROJECT_LINKAGES.md`**.
3. Backend: `app/server/server_docs/README.md`,
   `app/server/server_docs/07-agent-playbook/agent-reading-order.md`, then
   domain/routing docs (e.g. `server_docs/05-domains/*`).
4. Frontend: `app/client/frontend_docs/README.md`,
   `app/client/frontend_docs/08-agent-playbook/agent-reading-order.md`, then
   scope-specific layering/routing docs.

Pointers: `app/server/server_docs/01-overview/http-request-lifecycle.md`,
`app/client/frontend_docs/04-api/layering-and-backend-linkage.md`.

### Phase B — Update after code changes

- `app/server/server_docs/` when server contracts/routes/domain behavior drift.
- `app/client/frontend_docs/` when client routing/state/API layering drifts.
- `PROJECT_LINKAGES.md` when cross-layer paths or domains change.
- `app/server/internal/types/audit/actions.go` when audited routes change
  (taxonomy in `server_docs/05-domains/audit.md`).
- `AGENTS.md` only if verification commands or repo-wide rules change materially.
- `dead-code-and-change-audit` on touched surfaces; `fix-lint-format` where applicable.

### Handoff (before claiming done)

- `verification-loop` (evidence required).
- Skim `code-review-and-quality` on the diff; `debug-investigation` for regressions.
- Session summary: docs done/none; dead-code cleanup none/summary; bugs/regressions
  none vs listed.

## 3. Numbered handbook layout (was: codebase-intel-first/.../sample-doc-tree.md)

Illustrative `frontend_docs/` / `server_docs/` tree.

**Frontend read order:** `frontend_docs/README.md` →
`frontend_docs/08-agent-playbook/agent-reading-order.md` →
`frontend_docs/08-agent-playbook/task-routing-matrix.md`. Then by task:
routing/guards `02-routing/route-map.md`; state/query `03-state/redux-architecture.md`;
API integration `04-api/frontend-api-contracts.md`; domains `05-domains/<domain>.md`;
UI composition `06-components/component-patterns.md`; error/loading/empty
`07-operations/error-loading-empty-states.md`.

**Backend read order:** `server_docs/README.md` →
`server_docs/07-agent-playbook/agent-reading-order.md` →
`server_docs/07-agent-playbook/task-routing-matrix.md`. Then by task:
runtime `01-overview/runtime-entrypoints.md`; routing `02-routing/route-map.md`;
contracts `03-contracts/api-contracts-and-validation.md`; data
`04-data/models-and-relationships.md`; domains `05-domains/*.md`; ops/security
`06-operations/ops-security-observability.md`.

**Cross-layer contracts:** `frontend_docs/04-api/frontend-api-contracts.md` ↔
`server_docs/03-contracts/api-contracts-and-validation.md`.
