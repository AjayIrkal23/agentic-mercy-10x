# `templates/`

Files copied into other repositories; `~/.claude` itself never loads them.

| File | Role |
|------|------|
| `mcp/db-readonly.mcp.json` | read-only Supabase and MongoDB servers for one project; installed by `scripts/add-db-mcp.py` |
| `mcp/on-demand.mcp.json` | Reticle (looks into a running web app) and draw.io, for one project; same script, `--reticle` or `--drawio` |
| `CODEX.md.template` | starting point for a project's CODEX.md |
| `REVIEW.md` | what a review of that project reports and what it leaves out. Goes to the root of the repository with its `<...>` filled in; `/code-review` reads it from the default branch, so it counts once it is pushed |

- Exact package versions, at least seven days old. The Reticle version and the five Reticle skills belong together.
- Secrets only as `${VAR}`, never a value.
