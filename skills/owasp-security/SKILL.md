---
name: owasp-security
description: "Security checks for the owner's web apps: access and tenant rules, sessions and passwords, input, uploads, secrets, supply chain, features that call an AI model. Use when login, roles, permissions, user input, uploads, webhooks or payments change, or when he asks if something is safe."
---
# Security review

A finding is worth reporting when you can say who sends what, and what they get. Read the route, its hook, the service and the query
together: most real holes sit between two files that look fine alone. Scan the changed files with `semgrep_scan` (it takes absolute
paths and picks its rules itself), then look by hand for what a scanner cannot see.

## What a scanner misses, most common first

- **Access (A01).** Every read and write takes the company and the user from the verified session, never from the body, query or path. Ask
  for another company's id, for an object of a colleague, for an admin route as a normal user, and for the same data through export,
  search, socket, file link and AI assistant. Hiding a button is not a check. Before you report a missing check, look for a hook that
  covers the whole plugin or router.
- **State and money.** A request sent twice, two at once, a step skipped, a price or role sent by the client. Webhooks: check the
  signature on the raw body, accept each event once.
- **Failing open (A10).** An error in the permission check must refuse. No stack trace, SQL or driver text goes to the client, and login,
  reset and invite answer the same for known and unknown addresses.
- **Injection (A05).** SQL with parameters only. Mongo: a filter value must be a string or an id, not an object from the body
  (`{ "$ne": null }`). No user text in a shell, a path, a regex without a limit, or `dangerouslySetInnerHTML`.
- **Server-side requests.** A URL from the user: allow known hosts, refuse private addresses, also after a redirect.
- **Uploads.** Check the real type and the size on the server, store under a made-up name outside the web root or in private storage, and
  serve through short signed links.

## Sessions and passwords

- Passwords: 15 characters or more when the password is the only factor, 8 or more with a second factor; allow at least 64; refuse common
  and leaked ones; no rules about symbols and no forced change (ASVS 5.0, NIST SP 800-63B-4).
- Argon2id for new code (19 MiB, 2 passes, 1 lane). bcrypt with cost 10 or more is fine where it exists; it reads only the first 72 bytes.
- Cookies `HttpOnly`, `Secure`, `SameSite`, `__Host-` prefix. No tokens in `localStorage`. A cookie session needs CSRF protection on every
  request that changes something. Log out ends the session on the server.
- OAuth: always PKCE, no implicit or password grant, exact redirect addresses, refresh tokens that rotate.
- Rate limits on login, reset, code and invite, per account and per address; the try is counted before the password is checked, in storage
  all servers share.

## Secrets and supply chain

- No secrets in code, git, logs, error reports or a client bundle; every `VITE_` value is public. A secret that was in git is burnt: it
  has to be replaced, and that is his step.
- Lockfile committed, `npm ci`, new versions a few days old (`min-release-age`), install scripts only for packages named in
  `allowScripts`. `npm audit`, `pip-audit` and `govulncheck` say what is known; judge whether the code is reached.
- A cloned repository can carry hooks and agent files (`.claude/settings.json`, `CLAUDE.md`): read them before trusting them.
- CI rules are in `shipping-and-launch`.

## AI features

Text that a model reads is input, and what it writes is untrusted output. The ten risks and what to check for each:
`references/llm-and-agents.md`.

## Report

`severity | file:line | who does what and gets what | smallest fix`, with confirmed and suspected kept apart. Test with requests against a
development copy only, never against production. If nothing was found, say what was looked at.
