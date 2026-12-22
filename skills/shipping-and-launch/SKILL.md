---
name: shipping-and-launch
description: "Deploying the owner's way: Coolify, what a push triggers, order of apps, environment names, migrations, proof that the new version runs, rollback, and CI. Use for \"push and deploy\", a release, a failed deploy, a server or domain change, a Dockerfile for deploy or a GitHub Actions file."
---
# Deploying

**Production changes only when he asked for exactly that in the running task; a new task needs a new word.** That covers a deploy, a push or merge to a branch that deploys by itself,
a setting, an environment value, a database, a domain, a cutover and a rollback. "Deploy to dev" is not a word for production. Reading
logs and status is always fine.

## Before

1. Read the project's `CLAUDE.md`, its deploy notes (`infra/`, `docs/RUNBOOK.md`, `deploy/`) and which branch feeds which environment.
   Several projects have no dev stage, and there **a push to `main` is a production deploy**. Coolify skips a push only when every commit
   in it carries `[skip ci]` or `[skip cd]`; one commit without it deploys.
2. The changed packages pass their own types, lint, tests and build. Build the image the way Coolify does: only that folder, with the
   lockfile, on the Node version the app sets.
3. What the new version needs is there first: new environment names (compare names, never print values), migrations, indexes, volumes, a
   domain. Variables that the frontend reads at build time need a new build, not a restart.
4. Know the way back: the commit or image that runs now, and whether the data change can be undone. A change that cannot be undone needs
   a fresh backup that was checked.

## Deploy

- With the project's own way first (its Coolify tools, API token or pipeline). Coolify API: `POST /api/v1/deploy?uuid=<app>`; add
  `&force=true` for the same commit again.
- A push starts every matching app at once and in no order. When the client needs a new endpoint, deploy one by one and wait for each to
  be healthy: backend, workers, web, phone.
- Expand first: the database accepts old and new code, then the code goes out, then the old part is removed in a later release.
- A failed build or a container that never becomes healthy leaves the old one running. So "deploy failed" is usually not an outage: say
  which it is.

## Proof

"Deployed" is true when all of these were seen: the deployment finished, the running commit is the new one, the health route answers 200,
the page he changed shows the change from outside (a new browser session, because the service worker may still serve the old one), and the log
since the start holds no new errors. Look again after a few minutes for restarts and memory. Give him the commit, the address and what you saw.

## When it goes wrong

Read the deployment log from the end upwards. Usual causes: a missing environment name, the wrong base folder or port, a health check
command that is not in the image, memory during the build, a file that exists only on the PC, a letter case that Linux takes seriously.
Going back is a change to production too: propose it with the exact step, unless he already said to roll back. Then find the cause.

## CI (GitHub Actions)

- Pin actions to a full commit SHA with the version in a comment; current majors are `checkout` 7, `setup-node` 7, `upload-artifact` 7.
  Versions of Node and Go come from `.nvmrc` and `go.mod`.
- `permissions: contents: read` on top, more only for the job that needs it. No `pull_request_target` with code from a fork, no shared
  cache in a release job, secrets only in the step that uses them.
- `npm ci`, never `npm install`. Same commands as on the PC, so a red job can be repeated there.
- `concurrency` cancels old runs of a branch, but not a running deploy.

## Going live for the first time

Domain and certificate, a health route, logs that survive a restart, backups with one restore tried, error messages without internals, rate
limit on login, only the needed ports open, robots and share pictures for a public page, the PWA bar for an app. Servers stay on India time.
